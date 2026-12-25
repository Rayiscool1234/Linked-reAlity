"""How the game talks over the network: messages, and the connections that carry them.

Every message is a JSON object with a "t" saying what it is, sent as a 4-byte length
followed by the JSON (UTF-8). Messages bigger than MAX_MESSAGE close the connection.

Joining (game -> server, server -> game):
    info                      -> info {name, game, world, players, max, other_versions, ...}
                                 (just asking)
    hello {protocol, game, player, world, character}
                              -> challenge {nonce}  or  refuse {reason}
    "game" is each side's version (versions.py, 16b.5): another version is let in with a
    warning, unless the host turns other versions away ("other_versions": "turn_away").
    "protocol" only changes when two copies can't talk at all; then they're refused.
    (This file stands alone: the master and relay run with only it, ed25519.py and their own.)
    prove {signature}         -> welcome {you, server, progress, players}  or  refuse
In the world:
    enter {room, x, y, facing}            -> room {players}; others get appear / vanish
    move {x, y, facing, walking, running, action, jump}   -> others get moves
                                          (a move the server doesn't accept -> correct)
    save {room, x, y, facing, state, play_time}           -> saved {ok, error}
    status {battle}                       -> others in the room get status {id, battle}
    coop {do, ...}                        co-op battles: invites, joining, and the battle's
                                          own messages passed along (battlerelay.py)
    chat {text, ooc, face}                -> chat {kind, from, text, ...} to those who hear it
                                          (see chat.py; chat_history {lines} after welcome)
    ping / pong, bye {reason}; the server also sends roster {players} when people
    come and go.
LAN discovery: a UDP packet DISCOVER_MAGIC to DISCOVERY_PORT is answered with the info.
Across the internet: see master.py (the list, join codes, introductions), relay.py and
rendezvous.py. The master and relay use these same messages over their own ports.

Nothing is encrypted yet, so don't send anything secret. Your identity's secret key is
never sent; you only sign a random challenge (see identity.py).
"""
import hashlib
import json
import socket
import struct
from typing import Any

PROTOCOL = 1      # changes only when copies can't talk at all; the version is in versions.py
DEFAULT_PORT = 7777
DISCOVERY_PORT = 7778
DISCOVER_MAGIC: bytes = b"LRFIND1"
MASTER_PORT = 7780
RELAY_PORT = 7781
MASTER_PREFIX = b"linked-reality master 1:"   # what a server signs to register with the master
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no I, O, 0 or 1 (easy to mix up)
JOIN_PREFIX = b"linked-reality join 1:"   # what a player signs, before the nonce
MAX_MESSAGE = 512 * 1024   # room for a shared look or portrait set (sharing.py)
MAX_OUTBOX = 4 * 1024 * 1024
FACINGS = ("down", "left", "right", "up")
_HEADER = struct.Struct(">I")


class ProtocolError(Exception):
    """The other side sent something that isn't a valid message."""


def encode(message):
    data = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_MESSAGE:
        raise ValueError(f"message too large ({len(data)} bytes)")
    return _HEADER.pack(len(data)) + data


def decode(data):
    try:
        message = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ProtocolError("a message wasn't valid JSON") from None
    if not isinstance(message, dict) or not isinstance(message.get("t"), str):
        raise ProtocolError("a message had no type")
    return message


class Connection:
    """A non-blocking TCP socket that sends and receives whole messages."""
    relay_kb: Any
    relayed: Any

    def __init__(self, sock, address=None):
        sock.setblocking(False)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock = sock
        self.address = address
        self.inbox = bytearray()
        self.outbox = bytearray()
        self.closed = False
        self.close_reason = None
        self.send_error = None   # sending failed; what already arrived can still be read
        self.bytes_in = 0
        self.bytes_out = 0

    def send(self, message):
        if self.closed or self.send_error:
            return
        self.outbox += encode(message)
        if len(self.outbox) > MAX_OUTBOX:
            self.close("the other side isn't reading")
            return
        self.flush()

    def flush(self):
        while self.outbox and not self.closed:
            try:
                sent = self.sock.send(self.outbox)
            except (BlockingIOError, InterruptedError):
                return
            except OSError as err:
                # Don't close yet: the other side may have said why (a "bye") before
                # hanging up, and that's still waiting to be read.
                self.send_error = f"connection lost ({err})"
                self.outbox.clear()
                return
            if sent == 0:
                return
            self.bytes_out += sent
            del self.outbox[:sent]

    def receive(self):
        """Every complete message waiting. Raises ProtocolError for garbage; a closed
        connection just returns what was complete and sets `closed`."""
        while not self.closed:
            try:
                chunk = self.sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                break
            except OSError as err:
                self.close(self.send_error or f"connection lost ({err})")
                break
            if not chunk:
                self.close("the other side closed the connection")
                break
            self.bytes_in += len(chunk)
            self.inbox += chunk
            if len(self.inbox) > MAX_MESSAGE + _HEADER.size + 65536:
                break   # handle what's here first; the rest waits for the next call
        messages = []
        while len(self.inbox) >= _HEADER.size:
            (size,) = _HEADER.unpack_from(self.inbox)
            if size > MAX_MESSAGE:
                raise ProtocolError(f"a message was too large ({size} bytes)")
            if len(self.inbox) < _HEADER.size + size:
                break
            data = bytes(self.inbox[_HEADER.size:_HEADER.size + size])
            del self.inbox[:_HEADER.size + size]
            messages.append(decode(data))
        return messages

    @property
    def wants_write(self):
        return bool(self.outbox) and not self.closed

    def close(self, reason=None):
        if not self.closed:
            self.closed = True
            self.close_reason = reason
            try:
                self.sock.close()
            except OSError:
                pass


def parse_address(text, default_port=DEFAULT_PORT):
    """'192.168.1.20:7777', 'example.com' or '[::1]:7777' -> (host, port). Raises ValueError."""
    text = text.strip()
    if not text:
        raise ValueError("Type an address, like 192.168.1.20 or 192.168.1.20:7777")
    port = default_port
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        if rest.startswith(":"):
            port = rest[1:]
    elif text.count(":") == 1:
        host, port = text.split(":")
    else:
        host = text
    try:
        port = int(port)
    except ValueError:
        raise ValueError(f"'{port}' isn't a port number") from None
    if not 1 <= port <= 65535:
        raise ValueError("Ports go from 1 to 65535")
    if not host or len(host) > 253 or any(c.isspace() for c in host) or "/" in host:
        raise ValueError(f"'{host}' isn't an address")
    return host, port


def join_code(public_hex):
    """A server's join code (like K7Q-2MX), made from its key so it stays the same."""
    number = int.from_bytes(hashlib.sha256(b"join code:" + bytes.fromhex(public_hex)).digest()[:4], "big")
    letters = "".join(CODE_ALPHABET[(number >> (5 * i)) & 31] for i in range(6))
    return f"{letters[:3]}-{letters[3:]}"


def normalize_code(text):
    """'k7q-2mx' or 'K7Q2MX' -> 'K7Q-2MX'; None if it isn't a join code. Without the dash
    it must have a digit, so a short computer name like 'kitchen' isn't taken for one."""
    raw = text.strip().upper()
    plain = raw.replace("-", "")
    if len(plain) != 6 or any(c not in CODE_ALPHABET for c in plain):
        return None
    if raw != f"{plain[:3]}-{plain[3:]}" and not any(c.isdigit() for c in plain):
        return None
    return f"{plain[:3]}-{plain[3:]}"


def lan_address():
    """This computer's address on the local network, for showing to friends."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))   # no packet is sent; it just picks a route
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()
