"""The master server: the public list of games, join codes, and introductions between a
player and a host so they can connect. Runs on your VM (no window, no pygame):

    python master.py                     # reads services.json from the current folder
    python master.py --config /opt/linked-reality/services.json

A host connects out to the master and keeps that connection open, so nobody has to open a
port on their router. What it does for each join:
    1. The master tells the player how to reach the host directly, if the host can be
       reached (the master checks by connecting to it, a "probe").
    2. If not, it introduces both sides and they connect to each other at the same moment
       through their routers ("hole punching").
    3. If that fails too, it gives both sides a token for the relay (relay.py).

Messages (netproto framing):
    host:   register {key, info, listed, port, rules} -> challenge {nonce} -> prove {signature}
            -> registered {code, you, direct}; then update {info, listed, port, recheck,
            rules (when they change)} every 30 s. The master sends it punch {session, peer} and relay {session, relay}.
    player: list -> servers {servers}          (public games only)
            find {code} -> found {info, code, rules}  (any game, listed or not)
            connect {code} -> route {session, info, direct, peer, you, relay}
            then punch -> punching, and relay -> relay {relay}
A game that stops checking in is dropped from the list after EXPIRE seconds. The master
never sees the game itself, only these introductions.
"""
import argparse
import ipaddress
import os
import queue
import secrets
import selectors
import socket
import threading
import time

import ed25519
from netproto import (MASTER_PREFIX, Connection, ProtocolError, decode, encode, join_code)
from relay import load_config, make_token, stop_on_signals

EXPIRE = 95.0             # seconds without news before a game is dropped
CLIENT_TIMEOUT = 30.0     # a player's connection, between messages
JOIN_TIMEOUT = 10.0       # to finish registering
SESSION_LIFE = 60.0
PROBE_TIMEOUT = 3.0
LIST_LIMIT = 200
RATE_WINDOW = 10.0
RATE_MESSAGES = 60
MAX_CONNECTIONS = 2048
_HEX64 = set("0123456789abcdef")


class Peer:
    def __init__(self, conn, address):
        self.conn = conn
        self.ip, self.port = address[0], address[1]
        self.kind = "new"          # new, registering, server, player, closing
        self.seen = self.arrived = time.monotonic()
        self.recent = []
        self.nonce = None
        self.offer = None          # what a registering server asked for
        self.record = None         # a server's listing
        self.session = None        # a player's join in progress


class Record:
    """A game the master knows about."""

    def __init__(self, peer, key, info, listed, port):
        self.peer = peer
        self.key = key
        self.code = join_code(key)
        self.info = info
        self.listed = listed
        self.port = port
        self.direct = None         # (host or None for "the master's own address", port)
        self.probing = False
        self.rules = None          # the host's rules, handed to players who look up its code


class Master:
    def __init__(self, config, log=print):
        settings = config["master"]
        self.secret = config["secret"]
        self.port = int(settings["port"])
        self.relay_host = settings.get("relay_address") or None
        self.relay_port = int(settings.get("relay_port") or 0)
        self.probe = bool(settings.get("probe", True))
        self.max_servers = int(settings["max_servers"])
        self.per_ip = int(settings["per_ip"])
        self.log = log
        self.peers = {}            # sock -> Peer
        self.servers = {}          # code -> Record
        self.sessions = {}         # session -> (code, player Peer, expires)
        self.results = queue.SimpleQueue()   # probe results from helper threads
        self.selector = None
        self.listener = None
        self.stopping = False
        self.summary_at = time.monotonic()

    def start(self, host="0.0.0.0"):
        self.selector = selectors.DefaultSelector()
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":   # on Windows this would let two programs share the port
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((host, self.port))
        except OSError as err:
            listener.close()
            raise OSError(f"Port {self.port} can't be used ({err.strerror or err}).") from None
        listener.listen(128)
        listener.setblocking(False)
        self.port = listener.getsockname()[1]
        self.listener = listener
        self.selector.register(listener, selectors.EVENT_READ, "listener")
        relay = (f"relay at {self.relay_host or 'this address'}:{self.relay_port}"
                 if self.relay_port else "no relay")
        self.log(f"[master] listening on port {self.port}; {relay}")

    def serve_forever(self):
        try:
            while not self.stopping:
                self.step(0.1)
        finally:
            self.shut_down()

    def stop(self):
        self.stopping = True

    def shut_down(self):
        for peer in list(self.peers.values()):
            self._close(peer)
        if self.listener is not None:
            self.selector.unregister(self.listener)
            self.listener.close()
            self.listener = None
        self.log("[master] stopped")

    # --- The loop ---

    def step(self, timeout=0.0):
        for key, events in self.selector.select(timeout):
            if key.data == "listener":
                self._accept()
                continue
            peer = self.peers.get(key.fileobj)
            if peer is None:
                continue
            if events & selectors.EVENT_READ:
                self._read(peer)
            if events & selectors.EVENT_WRITE and not peer.conn.closed:
                peer.conn.flush()
        while True:
            try:
                record, direct = self.results.get_nowait()
            except queue.Empty:
                break
            self._probed(record, direct)
        now = time.monotonic()
        for peer in list(self.peers.values()):
            if peer.conn.closed:
                self._close(peer)
            elif peer.kind == "closing":   # an answer is still on its way out
                if not peer.conn.wants_write or now - peer.seen > 5:
                    self._close(peer)
                else:
                    self._watch(peer)
            elif peer.kind == "server" and now - peer.seen > EXPIRE:
                self._close(peer, "Gone quiet.")
            elif peer.kind != "server" and now - peer.seen > (JOIN_TIMEOUT if peer.kind != "player"
                                                              else CLIENT_TIMEOUT):
                self._close(peer)
            else:
                self._watch(peer)
        for session, (_code, _player, expires) in list(self.sessions.items()):
            if now > expires:
                del self.sessions[session]
        if now - self.summary_at > 3600:
            self.summary_at = now
            listed = sum(1 for r in self.servers.values() if r.listed)
            self.log(f"[master] {len(self.servers)} games ({listed} listed), {len(self.peers)} connections")

    def _watch(self, peer):
        events = selectors.EVENT_READ | (selectors.EVENT_WRITE if peer.conn.wants_write else 0)
        try:
            self.selector.modify(peer.conn.sock, events)
        except (KeyError, ValueError, OSError):
            pass

    def _accept(self):
        while True:
            try:
                sock, address = self.listener.accept()
            except (BlockingIOError, InterruptedError, OSError):
                return
            same_ip = sum(1 for p in self.peers.values() if p.ip == address[0])
            if len(self.peers) >= MAX_CONNECTIONS or same_ip >= self.per_ip:
                sock.close()
                continue
            peer = Peer(Connection(sock, address), address)
            self.peers[sock] = peer
            self.selector.register(sock, selectors.EVENT_READ)

    def _read(self, peer):
        try:
            messages = peer.conn.receive()
        except ProtocolError:
            return self._close(peer)
        now = time.monotonic()
        peer.recent = [t for t in peer.recent if now - t < RATE_WINDOW] + [now] * len(messages)
        if len(peer.recent) > RATE_MESSAGES:
            return self._close(peer, "Too many messages.")
        for message in messages:
            if peer.conn.closed or self.peers.get(peer.conn.sock) is not peer or peer.kind == "closing":
                return
            peer.seen = now
            handler = getattr(self, f"_on_{message['t']}", None)
            if handler is None:
                return self._close(peer, "Sent an unexpected message.")
            handler(peer, message)

    def _close(self, peer, reason=None):
        sock = peer.conn.sock
        if self.peers.pop(sock, None) is None:
            return
        if reason and not peer.conn.closed:
            peer.conn.send({"t": "bye", "reason": reason})
            peer.conn.flush()
        try:
            self.selector.unregister(sock)
        except (KeyError, ValueError):
            pass
        if not peer.conn.closed:
            try:
                peer.conn.sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        peer.conn.close()
        record = peer.record
        if record is not None and self.servers.get(record.code) is record:
            del self.servers[record.code]
            self.log(f"[master] {record.info['name']} ({record.code}) left")

    def _refuse(self, peer, reason):
        peer.conn.send({"t": "refuse", "reason": reason})
        self._answered(peer)

    def _answered(self, peer):
        """Hang up once the answer has gone out (closing now could cut a long one short)."""
        if peer.conn.wants_write:
            peer.kind, peer.seen = "closing", time.monotonic()
        else:
            self._close(peer)

    # --- Players ---

    def _on_list(self, peer, _message):
        games = [dict(r.info, code=r.code, direct=r.direct is not None)
                 for r in self.servers.values() if r.listed]
        games.sort(key=lambda g: (-g["players"], g["name"].lower()))
        peer.conn.send({"t": "servers", "servers": games[:LIST_LIMIT]})
        self._answered(peer)

    def _on_find(self, peer, message):
        record = self.servers.get(str(message.get("code", ""))[:8].upper())
        if record is None:
            return self._refuse(peer, _no_code(message.get("code")))
        peer.conn.send({"t": "found", "code": record.code, "info": record.info, "rules": record.rules})
        self._answered(peer)

    def _on_connect(self, peer, message):
        if peer.kind != "new":
            return self._close(peer, "Sent an unexpected message.")
        record = self.servers.get(str(message.get("code", ""))[:8].upper())
        if record is None:
            return self._refuse(peer, _no_code(message.get("code")))
        session = secrets.token_hex(8)
        self.sessions[session] = (record.code, peer, time.monotonic() + SESSION_LIFE)
        peer.kind, peer.session = "player", session
        server = record.peer
        peer.conn.send({"t": "route", "session": session, "code": record.code, "info": record.info,
                        "direct": list(record.direct) if record.direct else None,
                        "peer": [server.ip, server.port], "you": [peer.ip, peer.port],
                        "relay": bool(self.relay_port)})

    def _session(self, peer):
        entry = self.sessions.get(peer.session)
        record = self.servers.get(entry[0]) if entry else None
        if record is None:
            self._refuse(peer, "That game has stopped, or this took too long. Try again.")
        return record

    def _on_punch(self, peer, _message):
        record = self._session(peer) if peer.kind == "player" else None
        if record is None:
            return self._close(peer) if peer.kind != "player" else None
        record.peer.conn.send({"t": "punch", "session": peer.session, "peer": [peer.ip, peer.port]})
        peer.conn.send({"t": "punching"})

    def _on_relay(self, peer, _message):
        record = self._session(peer) if peer.kind == "player" else None
        if record is None:
            return self._close(peer) if peer.kind != "player" else None
        if not self.relay_port:
            return self._refuse(peer, "This master server has no relay.")
        relay = {"host": self.relay_host, "port": self.relay_port,
                 "token": make_token(self.secret, peer.session, record.code.replace("-", ""))}
        record.peer.conn.send({"t": "relay", "session": peer.session, "relay": relay})
        peer.conn.send({"t": "relay", "relay": relay})

    # --- Hosts ---

    def _on_register(self, peer, message):
        if peer.kind != "new":
            return self._close(peer, "Sent an unexpected message.")
        key = message.get("key")
        info = _clean_info(message.get("info"))
        port = message.get("port")
        if not (isinstance(key, str) and len(key) == 64 and set(key) <= _HEX64):
            return self._refuse(peer, "The server's key isn't valid.")
        if info is None:
            return self._refuse(peer, "The server's description isn't valid.")
        if port is not None and (type(port) is not int or not 0 < port < 65536):
            return self._refuse(peer, "The server's port isn't valid.")
        if len(self.servers) >= self.max_servers and join_code(key) not in self.servers:
            return self._refuse(peer, "The master server's list is full. Try again later.")
        peer.kind = "registering"
        peer.nonce = secrets.token_bytes(32)
        peer.offer = (key, info, message.get("listed") is True, port, _clean_rules(message.get("rules")))
        peer.conn.send({"t": "challenge", "nonce": peer.nonce.hex()})

    def _on_prove(self, peer, message):
        if peer.kind != "registering":
            return self._close(peer, "Sent an unexpected message.")
        key, info, listed, port, rules = peer.offer
        try:
            proved = ed25519.verify(bytes.fromhex(key), MASTER_PREFIX + peer.nonce,
                                    bytes.fromhex(str(message.get("signature"))))
        except ValueError:
            proved = False
        if not proved:
            return self._refuse(peer, "The server couldn't prove its key.")
        record = Record(peer, key, info, listed, port)
        record.rules = rules
        old = self.servers.get(record.code)
        if old is not None:   # the same server again (after a dropped connection)
            old.peer.record = None
            self._close(old.peer, "Replaced by a newer connection.")
        self.servers[record.code] = record
        peer.kind, peer.record = "server", record
        peer.conn.send({"t": "registered", "code": record.code, "you": [peer.ip, peer.port]})
        self.log(f"[master] {info['name']} ({record.code}) " + ("listed" if listed else "unlisted"))
        self._start_probe(record)

    def _on_update(self, peer, message):
        record = peer.record
        if peer.kind != "server" or record is None:
            return self._close(peer, "Sent an unexpected message.")
        info = _clean_info(message.get("info"))
        if info is not None:
            record.info = info
        if isinstance(message.get("listed"), bool):
            record.listed = message["listed"]
        if "rules" in message:
            record.rules = _clean_rules(message["rules"])
        port = message.get("port")
        if type(port) is int and 0 < port < 65536 and port != record.port:
            record.port = port
            message["recheck"] = True
        if message.get("recheck") is True:
            self._start_probe(record)

    def _on_ping(self, peer, _message):
        peer.conn.send({"t": "pong"})

    def _on_pong(self, peer, _message):
        pass

    def _on_bye(self, peer, _message):
        self._close(peer)

    # --- Can the host be reached directly? ---

    def _start_probe(self, record):
        if not self.probe or record.port is None or record.probing:
            return
        record.probing = True
        threading.Thread(target=self._probe, args=(record,), daemon=True).start()

    def _probe(self, record):
        """(helper thread) Connect to the host's game port and ask who it is."""
        direct = None
        try:
            with socket.create_connection((record.peer.ip, record.port), timeout=PROBE_TIMEOUT) as sock:
                sock.sendall(encode({"t": "info"}))
                sock.settimeout(PROBE_TIMEOUT)
                data = b""
                while len(data) < 4 or len(data) < 4 + int.from_bytes(data[:4], "big"):
                    chunk = sock.recv(65536)
                    if not chunk or len(data) > 65536:
                        break
                    data += chunk
                size = int.from_bytes(data[:4], "big")
                answer = decode(data[4:4 + size]) if len(data) >= 4 + size else {}
                if answer.get("key") == record.key:
                    host = None if _local(record.peer.ip) else record.peer.ip
                    direct = (host, record.port)
        except (OSError, ProtocolError, ValueError):
            pass
        self.results.put((record, direct))

    def _probed(self, record, direct):
        record.probing = False
        if self.servers.get(record.code) is not record:
            return
        if direct != record.direct:
            record.direct = direct
            record.peer.conn.send({"t": "reachable", "direct": direct is not None})


def _local(ip):
    """A loopback address means the host runs on the master's own machine: players then
    use the master's address to reach it."""
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def _no_code(code):
    return (f"No game has the code {str(code)[:12]} right now. Check the code, or ask the "
            "host whether they're still hosting.")


def _clean_rules(rules):
    """A host's rules, kept as they are (players' games check them) if they're small."""
    if not isinstance(rules, dict):
        return None
    try:
        return rules if len(encode(rules)) <= 32 * 1024 + 4 else None
    except (TypeError, ValueError):
        return None


def _clean_info(info):
    """A host's description, checked and cut to size, or None."""
    if not isinstance(info, dict) or not isinstance(info.get("world"), dict):
        return None
    world = info["world"]
    try:
        clean = {"name": " ".join(str(info["name"]).split())[:40] or "A server",
                 "protocol": int(info["protocol"]), "game": str(info.get("game", ""))[:12],
                 "players": max(0, int(info["players"])), "max": max(1, int(info["max"])),
                 "world": {"id": str(world["id"])[:64], "name": str(world.get("name", "?"))[:60],
                           "hash": str(world.get("hash", ""))[:64]}}
    except (KeyError, TypeError, ValueError):
        return None
    if info.get("other_versions") == "turn_away":   # (16b.5: the list greys it out for other versions)
        clean["other_versions"] = "turn_away"
    return clean


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the Linked Reality master server.")
    parser.add_argument("--config", default="services.json")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as err:
        print(f"Can't read {args.config}: {err}")
        return 1
    master = Master(config)
    try:
        master.start()
    except OSError as err:
        print(f"Can't start: {err}")
        return 1
    stop_on_signals(master)
    master.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
