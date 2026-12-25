"""Reaching games across the internet, through the master server (master.py).

For a host (used by server.py):
    link = MasterLink(server, ("master.example.com", 7780), key, listed=False)
    link.start() ... link.code, link.status_text() ... link.stop()
  keeps a connection to the master open (so the host's router lets answers back in),
  checks in every 30 s, and when a player wants in, punches through to them or meets
  them at the relay. Connections that arrive that way are handed to server.adopt().

For a player:
    ask = MasterQuery(("master.example.com", 7780), {"t": "list"})   # or find {code}
    ... ask.poll() until ask.done; ask.result or ask.error
    NetClient(..., dialer=InternetDialer(master, code))     # see netclient.py
  The dialer tries, in order: a direct connection (when the master could reach the
  host), hole punching (both sides connect to each other at once, from the same ports
  they used to reach the master), then the relay.

Hole punching works through many home routers but not all (mobile hotspots and some
ISPs block it); the relay always works and uses the master's owner's bandwidth.
"""
import select
import socket
import threading
import time
from typing import Any

from netproto import (MASTER_PORT, MASTER_PREFIX, Connection, ProtocolError, encode, join_code,
                      parse_address)

MASTER_TIMEOUT = 8.0     # to reach the master and hear back
DIRECT_TIMEOUT = 4.0
PUNCH_TIME = 6.0         # how long both sides keep trying to meet
RELAY_WAIT = 25.0        # for the other side to arrive at the relay
CHECK_IN_EVERY = 30.0
RETRY_AFTER = (5, 10, 20, 40, 60)   # seconds between tries to reach the master
MAX_HELPERS = 8          # punches and relay meetings a host runs at once


class ConnectError(Exception):
    """Couldn't get through; the message says why, for the player."""


def master_address(text):
    """The Master server setting -> (host, port), or None when it's empty. Raises ValueError."""
    if not text or not text.strip():
        return None
    return parse_address(text, default_port=MASTER_PORT)


def reusable_socket():
    """A socket whose local port another socket can share: hole punching connects out
    from the same port that already talked to the master."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    return sock


class Dropped(ConnectError):
    """(19.5) The connection went away before an answer came."""


MASTER_DOWN = "Couldn't reach the master server. It may be down; you can still join by address."


class Line:
    """Messages on one connection, waited for with a deadline (for helper threads)."""

    def __init__(self, sock, address=None):
        self.conn = Connection(sock, address)
        self.waiting = []

    def send(self, message):
        self.conn.send(message)
        end = time.monotonic() + 5
        while self.conn.wants_write and time.monotonic() < end:
            select.select([], [self.conn.sock], [], 0.2)
            self.conn.flush()

    def next(self, deadline, what="the master server"):
        """The next message. Raises ConnectError on refusal, closing or timeout."""
        message = self.wait(deadline, what)
        if message is None:
            raise ConnectError(f"{what[0].upper()}{what[1:]} didn't answer in time.")
        return message

    def wait(self, deadline, what="the master server") -> Any:
        """The next message, or None if none came by `deadline`."""
        while not self.waiting:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            if self.conn.closed:
                raise Dropped(self.conn.close_reason or f"Lost the connection to {what}.")
            try:
                select.select([self.conn.sock], [], [], min(left, 0.5))
            except (OSError, ValueError):
                raise Dropped(f"Lost the connection to {what}.") from None
            try:
                self.waiting += self.conn.receive()
            except ProtocolError:
                raise ConnectError(f"{what} sent something strange.") from None
        message = self.waiting.pop(0)
        if message["t"] in ("refuse", "bye"):
            raise ConnectError(str(message.get("reason", f"{what} said no."))[:300])
        return message

    def close(self):
        if not self.conn.closed:
            try:
                self.conn.sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            self.conn.close()


def open_master(address, reuse=False):
    """A Line to the master. reuse: bind first, so the port can be shared for punching."""
    host, port = address
    try:
        if reuse:
            sock = reusable_socket()
            sock.settimeout(MASTER_TIMEOUT)
            try:
                sock.bind(("0.0.0.0", 0))
                sock.connect((socket.gethostbyname(host), port))
            except OSError:
                sock.close()
                raise
        else:
            sock = socket.create_connection((host, port), timeout=MASTER_TIMEOUT)
    except socket.gaierror:
        raise ConnectError("Couldn't find the master server (no internet, or a wrong address "
                           "in Settings).") from None
    except OSError:
        raise ConnectError(MASTER_DOWN) from None
    return Line(sock, address)


def punch(local_port, peer, seconds=PUNCH_TIME, stop=None):
    """Keep connecting from local_port to peer until it works; the other side does the
    same at the same time. Returns the connected socket or None."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (stop and stop.is_set()):
        sock = reusable_socket()
        try:
            sock.bind(("0.0.0.0", local_port))
            sock.settimeout(max(0.05, min(1.0, end - time.monotonic())))
            sock.connect(tuple(peer))
            sock.settimeout(None)
            return sock
        except OSError:
            sock.close()
            time.sleep(0.05)
    return None


def meet_at_relay(relay, master_host, role, seconds=RELAY_WAIT):
    """Connect to the relay with the master's token and wait to be paired. Returns a
    Connection (anything already sent by the other side is kept in it)."""
    host = relay.get("host") or master_host
    try:
        sock = socket.create_connection((host, int(relay["port"])), timeout=MASTER_TIMEOUT)
    except (OSError, ValueError, KeyError, TypeError):
        raise ConnectError("Couldn't reach the relay.") from None
    line = Line(sock, (host, relay.get("port")))
    line.send({"t": "pair", "token": relay.get("token"), "role": role})
    message: Any = line.next(time.monotonic() + seconds, "the relay")
    if message["t"] != "paired":
        line.close()
        raise ConnectError("The relay answered oddly.")
    speed = message.get("kb_per_s")   # (19f.3 fix 1; a relay from before doesn't say)
    if isinstance(speed, int) and not isinstance(speed, bool) and speed >= 0:
        line.conn.relay_kb = speed
    if line.waiting:   # the game's own messages arrived with it: put them back, unread
        line.conn.inbox[:0] = b"".join(encode(m) for m in line.waiting)
    return line.conn


class MasterQuery:
    """Ask the master one thing in the background ({"t": "list"} or {"t": "find", ...})."""

    def __init__(self, address, message):
        self.done = False
        self.result = None
        self.error = None
        threading.Thread(target=self._run, args=(address, message), daemon=True).start()

    def _run(self, address, message):
        line = None
        try:
            line = open_master(address)
            line.send(message)
            self.result = line.next(time.monotonic() + MASTER_TIMEOUT)
        except Dropped:
            self.error = MASTER_DOWN   # (it went down just as it was asked)
        except ConnectError as err:
            self.error = str(err)
        finally:
            if line is not None:
                line.close()
            self.done = True

    def poll(self):
        return self.done


class InternetDialer:
    """Gets a player a connection to the game with join code `code` (for NetClient)."""

    def __init__(self, master, code):
        self.master = master
        self.code = code
        self.stage = "Asking the master server..."
        self.route = None        # "direct", "punched" or "relay", once connected
        self.cancelled = threading.Event()

    def __call__(self):
        """(helper thread) Returns a connected netproto.Connection; raises ConnectError."""
        line = open_master(self.master, reuse=True)
        try:
            return self._dial(line)
        finally:
            line.close()

    def _dial(self, line):
        line.send({"t": "connect", "code": self.code})
        route = line.next(time.monotonic() + MASTER_TIMEOUT)
        if route["t"] != "route":
            raise ConnectError("The master server answered oddly.")
        name = str(route.get("info", {}).get("name", "the game"))[:40]
        direct = route.get("direct")
        if isinstance(direct, list) and len(direct) == 2:
            self.stage = f"Connecting to {name}..."
            host = direct[0] or self.master[0]
            try:
                sock = socket.create_connection((host, int(direct[1])), timeout=DIRECT_TIMEOUT)
                self.route = "direct"
                return Connection(sock, (host, direct[1]))
            except (OSError, ValueError):
                pass
        if self.cancelled.is_set():
            raise ConnectError("Cancelled.")
        self.stage = f"Getting through to {name}..."
        line.send({"t": "punch"})
        line.next(time.monotonic() + MASTER_TIMEOUT)
        local_port = line.conn.sock.getsockname()[1]
        sock = punch(local_port, route.get("peer") or ("0.0.0.0", 0), stop=self.cancelled)
        if sock is not None:
            self.route = "punched"
            return Connection(sock, tuple(route["peer"]))
        if self.cancelled.is_set():
            raise ConnectError("Cancelled.")
        if not route.get("relay"):
            raise ConnectError(f"Couldn't get through to {name}: its router blocked the connection "
                               "and the master server has no relay. Ask the host to open a port.")
        self.stage = f"Connecting to {name} through the relay..."
        line.send({"t": "relay"})
        answer = line.next(time.monotonic() + MASTER_TIMEOUT)
        if answer["t"] != "relay" or not isinstance(answer.get("relay"), dict):
            raise ConnectError("The master server answered oddly.")
        conn = meet_at_relay(answer["relay"], self.master[0], "player")
        self.route = "relay"
        return conn


class MasterLink:
    """A host's connection to the master (runs in its own thread)."""

    def __init__(self, server, address, key, listed=False, log=print):
        self.server = server
        self.address = address
        self.key = key
        self.listed = listed
        self.log = log
        self.code = None
        self.status = "connecting"     # connecting, online, offline
        self.problem = None
        self.direct = None             # can players reach this server directly?
        self.stop_event = threading.Event()
        self.recheck_wanted = False
        self.rules_wanted = False
        self.helpers = threading.BoundedSemaphore(MAX_HELPERS)
        self.line = None
        self.thread = None

    def start(self):
        self.code = join_code(self.key.public_hex)
        self.thread = threading.Thread(target=self._run, name="master-link", daemon=True)
        self.thread.start()

    def stop(self):
        """Leave the master's list (it notices the connection closing)."""
        self.stop_event.set()
        line = self.line
        if line is not None:
            try:
                line.conn.sock.shutdown(socket.SHUT_RDWR)   # wakes the link's thread
            except OSError:
                pass
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=2)

    def rules_changed(self):
        """Send the master the new rules (players choosing a character see them)."""
        self.rules_wanted = True

    def recheck(self):
        """Ask the master to try reaching us directly again (e.g. after opening a port)."""
        self.recheck_wanted = True

    def status_text(self):
        where = "listed publicly" if self.listed else "unlisted"
        if self.status == "online":
            return f"Join code {self.code} ({where})"
        if self.status == "connecting":
            return f"Join code {self.code} (reaching the master server...)"
        return f"Master server: {self.problem or 'not reachable'}. Retrying."

    # --- (its thread) ---

    def _run(self):
        attempt = 0
        while not self.stop_event.is_set():
            try:
                self._session()
                attempt = 0
            except ConnectError as err:
                if self.stop_event.is_set():
                    break
                self.status, self.problem = "offline", str(err)
                if attempt == 0:
                    self.log(f"[server] master server: {err}")
            if self.stop_event.wait(RETRY_AFTER[min(attempt, len(RETRY_AFTER) - 1)]):
                break
            attempt += 1

    def _session(self):
        line = open_master(self.address, reuse=True)
        self.line = line
        try:
            info = dict(self.server.public_info)
            line.send({"t": "register", "key": self.key.public_hex, "info": info,
                       "listed": self.listed, "port": self.server.port,
                       "rules": self.server.rules_for_master()})
            challenge: Any = line.next(time.monotonic() + MASTER_TIMEOUT)
            if challenge["t"] != "challenge":
                raise ConnectError("the master server answered oddly")
            nonce: Any = bytes.fromhex(str(challenge.get("nonce")))
            line.send({"t": "prove", "signature": self.key.sign(MASTER_PREFIX + nonce)})
            registered: Any = line.next(time.monotonic() + MASTER_TIMEOUT)
            if registered["t"] != "registered":
                raise ConnectError("the master server answered oddly")
            self.status, self.problem = "online", None
            self.log(f"[server] on the master server as {self.code}")
            local_port = line.conn.sock.getsockname()[1]
            checked_in = time.monotonic()
            while not self.stop_event.is_set():
                message = line.wait(time.monotonic() + 1.0)
                if message is not None:
                    self._handle(message, local_port)
                if (time.monotonic() - checked_in >= CHECK_IN_EVERY or self.recheck_wanted
                        or self.rules_wanted):
                    update = {"t": "update", "info": dict(self.server.public_info),
                              "listed": self.listed, "recheck": self.recheck_wanted}
                    if self.rules_wanted:
                        update["rules"] = self.server.rules_for_master()
                    line.send(update)
                    self.recheck_wanted = self.rules_wanted = False
                    checked_in = time.monotonic()
        except ValueError:
            raise ConnectError("the master server sent a broken challenge") from None
        finally:
            self.line = None
            line.close()
            if self.status == "online" and not self.stop_event.is_set():
                self.status, self.problem = "offline", "lost the connection"

    def _handle(self, message, local_port):
        kind = message["t"]
        if kind == "ping":
            self.line.send({"t": "pong"})
        elif kind == "reachable":
            self.direct = message.get("direct") is True
        elif kind in ("punch", "relay") and self.helpers.acquire(blocking=False):
            target = self._punch if kind == "punch" else self._relay
            threading.Thread(target=target, args=(message, local_port), daemon=True).start()

    def _punch(self, message, local_port):
        try:
            peer = message.get("peer")
            if isinstance(peer, list) and len(peer) == 2:
                sock = punch(local_port, (str(peer[0]), int(peer[1])), stop=self.stop_event)
                if sock is not None:
                    self.server.adopt(Connection(sock, tuple(peer)))
        except (OSError, ValueError, TypeError):
            pass
        finally:
            self.helpers.release()

    def _relay(self, message, _local_port):
        try:
            relay = message.get("relay")
            if isinstance(relay, dict):
                conn = meet_at_relay(relay, self.address[0], "host")
                conn.relayed = True   # (17a: said to who downloads the world, for "about how long")
                self.server.adopt(conn)
        except ConnectError:
            pass
        finally:
            self.helpers.release()
