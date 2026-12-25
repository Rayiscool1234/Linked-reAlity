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

(18c) The library (library.py), when services.json switches it on:
    library {protocol, game, player, name} -> challenge {nonce} -> prove {signature}
            -> library_welcome {rules, rules_version, contact, agreed, owner, stopped, you, limits}
    then: lib_list {kind, search, sort, page, ask} -> lib_items {items, total, page, pages, ask}
          lib_get {id} -> lib_item {item, pieces} and lib_piece {id, i, data} for each piece
          lib_upload {offer} -> lib_send {upload, piece}; lib_piece {upload, i, data}... -> lib_done {item}
          lib_mine -> lib_mine {items};  lib_delete {id} -> lib_deleted;  lib_report {id, reason} -> lib_reported
          lib_agree {version} -> lib_agreed;  owners: lib_reports -> lib_reports {items},
          lib_remove {id, reason}, lib_putback {id}, lib_stop {player, stopped} -> lib_owner_done {what}
    Anything refused: lib_error {what, reason} (the connection stays open).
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
from typing import Any

import base64

import ed25519
from library import KINDS as LIBRARY_KINDS, PIECE, Library, LibraryError
from netproto import (JOIN_PREFIX, MASTER_PREFIX, Connection, ProtocolError, decode, encode, join_code)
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
        self.library = Library(config.get("library"), config.get("folder", "."), log)   # (18c)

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
            peer: Any = self.peers.get(key.fileobj)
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
            elif peer.kind != "server" and now - peer.seen > (JOIN_TIMEOUT if peer.kind not in ("player", "library")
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
            self._close(peer)
            return
        now = time.monotonic()
        peer.recent = [t for t in peer.recent if now - t < RATE_WINDOW] + [now] * len(messages)
        if len(peer.recent) > RATE_MESSAGES:
            self._close(peer, "Too many messages.")
            return
        for message in messages:
            if peer.conn.closed or self.peers.get(peer.conn.sock) is not peer or peer.kind == "closing":
                return
            peer.seen = now
            handler = getattr(self, f"_on_{message['t']}", None)
            if handler is None:
                self._close(peer, "Sent an unexpected message.")
                return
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
        games: Any = [dict(r.info, code=r.code, direct=r.direct is not None)
                      for r in self.servers.values() if r.listed]
        games.sort(key=lambda g: (-g["players"], g["name"].lower()))
        peer.conn.send({"t": "servers", "servers": games[:LIST_LIMIT]})
        self._answered(peer)

    def _on_find(self, peer, message):
        record: Any = self.servers.get(str(message.get("code", ""))[:8].upper())
        if record is None:
            self._refuse(peer, _no_code(message.get("code")))
            return
        peer.conn.send({"t": "found", "code": record.code, "info": record.info, "rules": record.rules})
        self._answered(peer)

    def _on_connect(self, peer, message):
        if peer.kind != "new":
            self._close(peer, "Sent an unexpected message.")
            return
        record: Any = self.servers.get(str(message.get("code", ""))[:8].upper())
        if record is None:
            self._refuse(peer, _no_code(message.get("code")))
            return
        session = secrets.token_hex(8)
        self.sessions[session] = (record.code, peer, time.monotonic() + SESSION_LIFE)
        peer.kind, peer.session = "player", session
        server = record.peer
        peer.conn.send({"t": "route", "session": session, "code": record.code, "info": record.info,
                        "direct": list(record.direct) if record.direct else None,
                        "peer": [server.ip, server.port], "you": [peer.ip, peer.port],
                        "relay": bool(self.relay_port)})

    def _session(self, peer):
        entry: Any = self.sessions.get(peer.session)
        record = self.servers.get(entry[0]) if entry else None
        if record is None:
            self._refuse(peer, "That game has stopped, or this took too long. Try again.")
        return record

    def _on_punch(self, peer, _message):
        record: Any = self._session(peer) if peer.kind == "player" else None
        if record is None:
            if peer.kind != "player":
                self._close(peer)
            return
        record.peer.conn.send({"t": "punch", "session": peer.session, "peer": [peer.ip, peer.port]})
        peer.conn.send({"t": "punching"})

    def _on_relay(self, peer, _message):
        record: Any = self._session(peer) if peer.kind == "player" else None
        if record is None:
            if peer.kind != "player":
                self._close(peer)
            return
        if not self.relay_port:
            self._refuse(peer, "This master server has no relay.")
            return
        relay = {"host": self.relay_host, "port": self.relay_port,
                 "token": make_token(self.secret, peer.session, record.code.replace("-", ""))}
        record.peer.conn.send({"t": "relay", "session": peer.session, "relay": relay})
        peer.conn.send({"t": "relay", "relay": relay})

    # --- Hosts ---

    def _on_register(self, peer, message):
        if peer.kind != "new":
            self._close(peer, "Sent an unexpected message.")
            return
        key = message.get("key")
        info = _clean_info(message.get("info"))
        port = message.get("port")
        if not (isinstance(key, str) and len(key) == 64 and set(key) <= _HEX64):
            self._refuse(peer, "The server's key isn't valid.")
            return
        if info is None:
            self._refuse(peer, "The server's description isn't valid.")
            return
        if port is not None and (type(port) is not int or not 0 < port < 65536):
            self._refuse(peer, "The server's port isn't valid.")
            return
        if len(self.servers) >= self.max_servers and join_code(key) not in self.servers:
            self._refuse(peer, "The master server's list is full. Try again later.")
            return
        peer.kind = "registering"
        peer.nonce = secrets.token_bytes(32)
        peer.offer = (key, info, message.get("listed") is True, port, _clean_rules(message.get("rules")))
        peer.conn.send({"t": "challenge", "nonce": peer.nonce.hex()})

    def _on_prove(self, peer, message):
        if peer.kind == "library-proving":   # (18c)
            self._library_proved(peer, message)
            return
        if peer.kind != "registering":
            self._close(peer, "Sent an unexpected message.")
            return
        key, info, listed, port, rules = peer.offer
        try:
            proved = ed25519.verify(bytes.fromhex(key), MASTER_PREFIX + peer.nonce,
                                    bytes.fromhex(str(message.get("signature"))))
        except ValueError:
            proved = False
        if not proved:
            self._refuse(peer, "The server couldn't prove its key.")
            return
        record = Record(peer, key, info, listed, port)
        record.rules = rules
        old: Any = self.servers.get(record.code)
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
            self._close(peer, "Sent an unexpected message.")
            return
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

    @staticmethod
    def _on_ping(peer, _message):
        peer.conn.send({"t": "pong"})

    def _on_pong(self, peer, _message):
        pass

    def _on_bye(self, peer, _message):
        self._close(peer)

    # --- (18c) The library ---

    def _on_library(self, peer, message):
        if peer.kind != "new":
            self._close(peer, "Sent an unexpected message.")
            return
        if not self.library.enabled:
            self._refuse(peer, "This master server doesn't have a library.")
            return
        key = message.get("player")
        if not (isinstance(key, str) and len(key) == 64 and set(key) <= _HEX64):
            self._refuse(peer, "Your player ID isn't valid.")
            return
        peer.kind = "library-proving"
        peer.nonce = secrets.token_bytes(32)
        peer.offer = (key, str(message.get("name", ""))[:30])
        peer.conn.send({"t": "challenge", "nonce": peer.nonce.hex()})

    def _library_proved(self, peer, message):
        key, name = peer.offer
        try:
            proved = ed25519.verify(bytes.fromhex(key), JOIN_PREFIX + peer.nonce,
                                    bytes.fromhex(str(message.get("signature"))))
        except ValueError:
            proved = False
        if not proved:
            self._refuse(peer, "Your game couldn't prove your player ID.")
            return
        peer.kind, peer.library_key = "library", key
        self.library.seen(key, name)
        peer.conn.send(dict(self.library.welcome(key), t="library_welcome"))

    def _library_do(self, peer, message, action):
        if peer.kind != "library":
            self._close(peer, "Sent an unexpected message.")
            return
        try:
            action(peer.library_key)
        except LibraryError as err:
            peer.conn.send({"t": "lib_error", "what": message["t"], "reason": str(err)})

    def _on_lib_list(self, peer, message):
        def go(key):
            kind = message.get("kind") if message.get("kind") in LIBRARY_KINDS else None
            out = self.library.listing(kind, str(message.get("search", ""))[:60],
                                       "downloads" if message.get("sort") == "downloads" else "newest",
                                       message.get("page") if type(message.get("page")) is int else 0, key)
            peer.conn.send(dict(out, t="lib_items", ask=str(message.get("ask", ""))[:20]))
        self._library_do(peer, message, go)

    def _on_lib_get(self, peer, message):
        def go(key):
            item, blob = self.library.get(str(message.get("id", ""))[:12], key)
            count = max(1, -(-len(blob) // PIECE))
            peer.conn.send({"t": "lib_item", "item": self.library.public(item, key), "pieces": count, "size": len(blob)})
            for i in range(count):
                peer.conn.send({"t": "lib_piece", "id": item["id"], "i": i,
                                "data": base64.b64encode(blob[i * PIECE:(i + 1) * PIECE]).decode("ascii")})
        self._library_do(peer, message, go)

    def _on_lib_upload(self, peer, message):
        def go(key):
            offer = message.get("offer") if isinstance(message.get("offer"), dict) else {}
            token = self.library.start_upload(key, offer)
            peer.conn.send({"t": "lib_send", "upload": token, "piece": PIECE})
        self._library_do(peer, message, go)

    def _on_lib_piece(self, peer, message):
        def go(key):
            token = str(message.get("upload", ""))[:16]
            if self.library.add_piece(token, message.get("i"), message.get("data")):
                item = self.library.finish(token)
                peer.conn.send({"t": "lib_done", "item": self.library.public(item, key)})
        self._library_do(peer, message, go)

    def _on_lib_mine(self, peer, message):
        self._library_do(peer, message, lambda key: peer.conn.send({"t": "lib_mine", "items": self.library.mine(key)}))

    def _on_lib_delete(self, peer, message):
        def go(key):
            self.library.delete(key, str(message.get("id", ""))[:12])
            peer.conn.send({"t": "lib_deleted", "id": message.get("id")})
        self._library_do(peer, message, go)

    def _on_lib_report(self, peer, message):
        def go(key):
            self.library.report(key, str(message.get("id", ""))[:12], message.get("reason"))
            peer.conn.send({"t": "lib_reported", "id": message.get("id")})
        self._library_do(peer, message, go)

    def _on_lib_agree(self, peer, message):
        def go(key):
            self.library.agree(key, message.get("version"))
            peer.conn.send({"t": "lib_agreed"})
        self._library_do(peer, message, go)

    def _on_lib_reports(self, peer, message):
        self._library_do(peer, message,
                         lambda key: peer.conn.send({"t": "lib_reports", "items": self.library.reports(key)}))

    def _on_lib_remove(self, peer, message):
        def go(key):
            self.library.remove(key, str(message.get("id", ""))[:12], message.get("reason"))
            peer.conn.send({"t": "lib_owner_done", "what": "remove", "id": message.get("id")})
        self._library_do(peer, message, go)

    def _on_lib_putback(self, peer, message):
        def go(key):
            self.library.put_back(key, str(message.get("id", ""))[:12])
            peer.conn.send({"t": "lib_owner_done", "what": "putback", "id": message.get("id")})
        self._library_do(peer, message, go)

    def _on_lib_stop(self, peer, message):
        def go(key):
            self.library.stop(key, message.get("player"), message.get("stopped") is not False)
            peer.conn.send({"t": "lib_owner_done", "what": "stop", "player": message.get("player")})
        self._library_do(peer, message, go)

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
