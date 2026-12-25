"""The game's side of the network: asking a server about itself, joining it, and finding
servers on the local network.

    ask = NetClient(host, port, "info")             # poll() until ask.info or ask.error
    client = NetClient(host, port, "join", hello=..., identity=me)
    fetch = NetClient(host, port, "download", hello={"world", "game", "player"}, identity=me)
        # (17a) the world's files: .welcome is the server's file list (worldshare.py)
    lib = NetClient(master_host, master_port, "library", hello={"game", "player", "name"}, identity=me)
        # (18c) the master server's library: .welcome is its library_welcome (libraryclient.py)
    while not (client.welcome or client.error):
        client.poll()
    ... every frame: for message in client.poll(): ...;  client.send({...})

    finder = LanFinder();  finder.poll() every frame;  finder.servers

For a game across the internet, pass dialer=rendezvous.InternetDialer(master, code): it
finds the way in (directly, by hole punching or through the relay) instead.

Connecting happens in a helper thread (looking up a name and connecting can take a few
seconds, and the window shouldn't freeze); everything after that is non-blocking and
runs in the game's own loop.
"""
import json
import socket
import threading
import time
from typing import Any

from netproto import (DISCOVER_MAGIC, DISCOVERY_PORT, JOIN_PREFIX, PROTOCOL, Connection,
                      ProtocolError)

CONNECT_TIMEOUT = 6.0
ANSWER_TIMEOUT = 10.0      # time for the server to answer, once connected
LAN_ASK_EVERY = 2.0
LAN_FORGET_AFTER = 7.0


class NetClient:
    def __init__(self, host, port, purpose="join", hello=None, identity=None, dialer=None):
        """purpose "info": ask about the server, then hang up ("rules": ask for its rules,
        which land in .info). "download" (17a): fetch its world (downloads.py). "join": join it with
        `hello` (the hello message's fields) proving who you are with `identity`.
        dialer: something that returns a connected netproto.Connection (or raises
        rendezvous.ConnectError), used instead of connecting to host:port."""
        self.host, self.port = host, port
        self.purpose = purpose
        self.hello = hello or {}
        self.identity = identity
        self.status = "connecting"     # connecting, waiting, joined, done, failed, closed
        self.error = None
        self.info = None
        self.welcome = None
        self.conn = None
        self.started = time.monotonic()
        self._just_joined = False
        self.dialer = dialer
        self.backlog = []           # messages that came before the game was ready for them
        self._socket = None
        self._ready = None          # a Connection from the dialer
        self._connect_error = None
        threading.Thread(target=self._connect, name="connect", daemon=True).start()

    @property
    def stage(self):
        """What's happening, while connecting through the internet (None otherwise)."""
        return getattr(self.dialer, "stage", None) if self.status == "connecting" else None

    @property
    def route(self):
        """How the connection was made: "direct", "punched", "relay" (None: by address)."""
        return getattr(self.dialer, "route", None)

    def _connect(self):
        if self.dialer is not None:
            from rendezvous import ConnectError
            try:
                ready = self.dialer()
            except ConnectError as err:
                self._connect_error = str(err)
                return
            if self.status == "connecting":
                self._ready = ready
            else:   # given up on meanwhile
                ready.close()
            return
        try:
            self._socket = socket.create_connection((self.host, self.port), timeout=CONNECT_TIMEOUT)
        except socket.gaierror:
            self._connect_error = f"Couldn't find {self.host}. Check the address."
        except (socket.timeout, TimeoutError):
            self._connect_error = (f"{self.host}:{self.port} didn't answer. Is the server "
                                   "running, and is the port open?")
        except ConnectionRefusedError:
            self._connect_error = (f"{self.host}:{self.port} refused the connection. No server "
                                   "is running there.")
        except OSError as err:
            self._connect_error = f"Couldn't connect to {self.host}:{self.port} ({err})."

    @property
    def active(self):
        return self.status in ("connecting", "waiting", "joined")

    def poll(self):
        """Do whatever networking is waiting. Returns the messages for the game (only
        once joined; joining itself is handled here). Messages that arrive together
        with the welcome are kept for the next poll, when the game is ready for them."""
        held, self.backlog = self.backlog, []
        out = self._poll()
        if self.status == "joined" and self._just_joined:
            self._just_joined = False
            self.backlog = held + out
            return []
        return held + out

    def _poll(self):
        if self.status == "connecting":
            if self._connect_error:
                self._fail(self._connect_error)
            elif self._socket is not None or self._ready is not None:
                self.conn = self._ready or Connection(self._socket, (self.host, self.port))
                self.status = "waiting"
                self.started = time.monotonic()
                if self.purpose in ("info", "rules"):
                    self.conn.send({"t": self.purpose})
                elif self.purpose == "download":   # (17a)
                    self.conn.send(dict(self.hello, t="getworld", protocol=PROTOCOL))
                elif self.purpose == "library":   # (18c)
                    self.conn.send(dict(self.hello, t="library", protocol=PROTOCOL))
                else:
                    self.conn.send(dict(self.hello, t="hello", protocol=PROTOCOL))
            return []
        if self.status not in ("waiting", "joined"):
            return []
        try:
            messages = self.conn.receive()
        except ProtocolError as err:
            self._fail(f"The server sent something strange ({err}).")
            return []
        self.conn.flush()
        out = []
        for message in messages:
            kind = message["t"]
            if kind == "refuse":
                self._fail(str(message.get("reason", "The server said no."))[:300])
                return []
            if kind == "bye":
                self._fail(str(message.get("reason", "The server closed the connection."))[:300],
                           "closed")
                return out
            if self.status == "waiting":
                self._joining(message)
            elif kind == "ping":
                self.conn.send({"t": "pong"})
            else:
                out.append(message)
        if self.status == "waiting" and time.monotonic() - self.started > ANSWER_TIMEOUT:
            self._fail("The server didn't answer in time.")
        elif self.conn.closed and self.status in ("waiting", "joined"):
            self._fail("Lost the connection to the server.", "closed")
        return out

    def _joining(self, message):
        kind = message["t"]
        if self.purpose in ("info", "rules") and kind == self.purpose:
            self.info = message
            self.status = "done"
            self.conn.close()
        elif self.purpose in ("join", "download", "library") and kind == "challenge":
            try:
                nonce: Any = bytes.fromhex(str(message.get("nonce")))
            except ValueError:
                self._fail("The server sent a broken challenge.")
                return
            self.conn.send({"t": "prove", "signature": self.identity.sign(JOIN_PREFIX + nonce)})
        elif (self.purpose == "join" and kind == "welcome") or (self.purpose == "download" and kind == "worldfiles") \
                or (self.purpose == "library" and kind == "library_welcome"):
            self.welcome = message
            self.status = "joined"
            self._just_joined = True
        else:
            self._fail(f"The server answered oddly ({kind[:20]}).")

    def send(self, message):
        if self.status == "joined":
            self.conn.send(message)

    def close(self, say_bye=True):
        if self.conn is not None and not self.conn.closed:
            try:
                self.conn.receive()   # read what's waiting, so closing doesn't reset the line
            except ProtocolError:
                pass
            if say_bye and self.status == "joined":
                self.conn.send({"t": "bye"})
                self.conn.flush()
            try:
                self.conn.sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            self.conn.close()
        if self.status in ("connecting", "waiting", "joined"):
            self.status = "closed"
        if self.dialer is not None and hasattr(self.dialer, "cancelled"):
            self.dialer.cancelled.set()
        if self._socket is not None and self.conn is None:
            self._socket.close()

    def _fail(self, error, status="failed"):
        self.error = error
        self.status = status
        if self.conn is not None:
            self.conn.close()
        elif self._socket is not None:
            self._socket.close()


class LanFinder:
    """Finds servers on the local network (and this computer) by asking every couple of
    seconds. `servers` is a list of info dicts, each with "address" (host, port) added."""

    def __init__(self):
        self.found = {}       # (host, port) -> (info, last seen)
        self.last_ask = 0.0
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.setblocking(False)

    def poll(self):
        now = time.monotonic()
        if now - self.last_ask >= LAN_ASK_EVERY:
            self.last_ask = now
            for target in ("255.255.255.255", "127.0.0.1"):
                try:
                    self.sock.sendto(DISCOVER_MAGIC, (target, DISCOVERY_PORT))
                except OSError:
                    pass   # no network at all; asking this computer may still work
        while True:
            try:
                data, (host, _port) = self.sock.recvfrom(4096)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            try:
                info = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            port = info.get("port") if isinstance(info, dict) else None
            if info.get("t") != "info" or type(port) is not int or not 0 < port < 65536:
                continue
            self.found[(host, port)] = (info, now)
        for key in [k for k, (_, seen) in self.found.items() if now - seen > LAN_FORGET_AFTER]:
            del self.found[key]

    @property
    def servers(self):
        """One entry per server: a server on this computer answers both the broadcast (from
        its network address) and 127.0.0.1, so the network address is kept."""
        best = {}
        for key, (info, _seen) in self.found.items():
            world = info.get("world") if isinstance(info.get("world"), dict) else {}
            same = (info.get("name"), key[1], world.get("hash"))
            if same not in best or best[same]["address"][0] == "127.0.0.1":
                best[same] = dict(info, address=key)
        return sorted(best.values(), key=lambda s: (str(s.get("name", "")).lower(), s["address"]))

    def close(self):
        self.sock.close()
