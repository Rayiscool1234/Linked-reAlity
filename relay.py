"""The relay: passes a game's traffic between a host and a player who can't reach each
other directly. Runs on your VM next to the master (no window, no pygame):

    python relay.py                      # reads services.json from the current folder
    python relay.py --config /opt/linked-reality/services.json
    python relay.py --status             # this month's traffic, then exit

How it works: when hole punching fails, the master gives the host and the player the
same token. Both connect here and send {"t": "pair", "token", "role"}. Once both have
arrived, each gets {"t": "paired", "kb_per_s": the speed limit, 0 for none} and from then
on the relay just copies bytes between them (the game's own messages, which the relay
doesn't read).

Its budget (all in services.json, see Deploy/SETUP.md):
    monthly_cap_gb       traffic the relay may send each calendar month (UTC); 0: no cap
    stop_new_at_percent  past this much of the cap, new sessions are refused
    session_kb_per_s     the most one player's session may use, each way; 0: no limit
    host_kb_per_s        the most all of one host's sessions may use together; 0: no limit
At 100% of the cap, open sessions are closed too, so the cap is never passed by much.
Usage is kept in relay_usage.json beside services.json (written every minute and when
stopping). The secret shared with the master is in relay_secret.txt, made on first run.
"""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import selectors
import signal
import socket
import time
from pathlib import Path

from netproto import RELAY_PORT, Connection, ProtocolError

PAIR_TIMEOUT = 10.0       # to send the pair message after connecting
PARTNER_TIMEOUT = 20.0    # for the other side to arrive
IDLE_TIMEOUT = 120.0      # a session with no traffic at all (the game pings every 5 s)
SAVE_EVERY = 60.0
CHUNK = 64 * 1024
MAX_BUFFER = 256 * 1024   # bytes waiting for a slow receiver before reading stops
DEFAULTS = {
    "master": {"port": 7780, "relay_address": "", "relay_port": RELAY_PORT, "probe": True,
               "max_servers": 2000, "per_ip": 32},
    "relay": {"port": RELAY_PORT, "monthly_cap_gb": 800, "stop_new_at_percent": 95,
              "session_kb_per_s": 0, "host_kb_per_s": 0, "max_sessions": 400,
              "sessions_per_host": 32, "usage_file": "relay_usage.json"},
}


# --- Config and tokens (shared with master.py) ---

def load_config(path):
    """services.json, with defaults filled in for anything it leaves out. The secret the
    master and relay share is kept beside it in relay_secret.txt, made the first time
    (whichever starts first makes it; the other reads it), unless services.json sets one."""
    path = Path(path)
    data = {}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{path} must hold a JSON object")
    config = {"secret": data.get("secret") or _shared_secret(path.with_name("relay_secret.txt")),
              "folder": str(path.parent)}
    for section in ("master", "relay"):
        config[section] = dict(DEFAULTS[section], **(data.get(section) or {}))
    config["library"] = data.get("library") if isinstance(data.get("library"), dict) else None   # (18c)
    return config


def _shared_secret(path):
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(secrets.token_hex(32) + "\n")
        print(f"Made a new secret in {path} (the master and relay must share it).")
    except FileExistsError:
        pass
    for _ in range(50):   # another program may be writing it this very moment
        secret = path.read_text(encoding="utf-8").strip()
        if secret:
            return secret
        time.sleep(0.05)
    raise ValueError(f"{path} is empty")


def make_token(secret, session, host, lifetime=60):
    """A token letting both sides of `session` (a host, by its join code) meet here."""
    expires = int(time.time() + lifetime)
    body = f"{session}.{expires}.{host}"
    return f"{body}.{_sign(secret, body)}"


def check_token(secret, token):
    """(session, host) if `token` was made with `secret` and hasn't expired, else None."""
    if not isinstance(token, str) or len(token) > 200:
        return None
    parts = token.split(".")
    if len(parts) != 4:
        return None
    session, expires, host, signature = parts
    if not hmac.compare_digest(signature, _sign(secret, f"{session}.{expires}.{host}")):
        return None
    try:
        if int(expires) < time.time():
            return None
    except ValueError:
        return None
    return session, host


def _sign(secret, body):
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]


def write_json(path, data):
    temp = Path(str(path) + ".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


# --- Traffic ---

class Usage:
    """Bytes sent this calendar month (UTC), kept in a file across restarts."""

    def __init__(self, path, cap_bytes: float, stop_new_fraction):
        self.path = Path(path)
        self.cap = cap_bytes
        self.stop_new = cap_bytes * stop_new_fraction   # (cap 0: never)
        self.month = _month()
        self.bytes_out = 0
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if data.get("month") == self.month:
                    self.bytes_out = int(data.get("bytes_out", 0))
            except (OSError, ValueError, TypeError, AttributeError):
                pass

    def add(self, count):
        month = _month()
        if month != self.month:
            self.month, self.bytes_out = month, 0
        self.bytes_out += count

    @property
    def fraction(self):
        return self.bytes_out / self.cap if self.cap else 0.0

    @property
    def full(self):
        """Whether new sessions are refused until next month."""
        return self.cap > 0 and self.bytes_out >= self.stop_new

    def save(self):
        try:
            write_json(self.path, {"month": self.month, "bytes_out": self.bytes_out,
                                   "cap_bytes": self.cap})
        except OSError as err:
            print(f"[relay] couldn't save usage: {err}")

    def text(self):
        if not self.cap:
            return f"{self.month}: {self.bytes_out / 1e9:.2f} GB (no monthly cap)"
        return (f"{self.month}: {self.bytes_out / 1e9:.2f} GB of {self.cap / 1e9:.0f} GB "
                f"({self.fraction * 100:.1f}%)")


def _month():
    return time.strftime("%Y-%m", time.gmtime())


class Bucket:
    """Allows `rate` bytes a second, in bursts of up to a second's worth (0: no limit)."""

    def __init__(self, rate):
        self.rate = rate
        self.tokens = rate or CHUNK
        self.at = time.monotonic()

    def available(self, now):
        if not self.rate:
            return CHUNK
        self.tokens = min(self.rate, self.tokens + (now - self.at) * self.rate)
        self.at = now
        return int(self.tokens)

    def take(self, count):
        if self.rate:
            self.tokens -= count


# --- The relay ---

class Waiting:
    """A connection that hasn't been paired yet."""

    def __init__(self, conn, ip):
        self.conn = conn
        self.ip = ip
        self.arrived = time.monotonic()
        self.session = self.host = self.role = None


class Side:
    def __init__(self, sock, ip):
        self.sock = sock
        self.ip = ip
        self.outbox = bytearray()   # bytes for this side
        self.closed = False


class Pipe:
    def __init__(self, relay, session, host, host_side, player_side):
        self.session, self.host = session, host
        self.sides = (host_side, player_side)
        self.buckets = (Bucket(relay.session_rate), Bucket(relay.session_rate))
        self.started = self.active = time.monotonic()
        self.bytes = 0

    def other(self, side):
        return self.sides[1] if side is self.sides[0] else self.sides[0]


class Relay:
    def __init__(self, config, log=print):
        settings = config["relay"]
        self.secret = config["secret"]
        self.port = int(settings["port"])
        self.session_rate = max(0, int(settings["session_kb_per_s"] * 1024))   # (0: no limit)
        self.host_rate = max(0, int(settings["host_kb_per_s"] * 1024))
        self.max_sessions = int(settings["max_sessions"])
        self.per_host = int(settings["sessions_per_host"])
        usage_file = Path(config.get("folder", ".")) / settings["usage_file"]   # (absolute stays so)
        self.usage = Usage(usage_file, max(0, int(settings["monthly_cap_gb"] * 1e9)),
                           settings["stop_new_at_percent"] / 100)
        self.log = log
        self.selector = None
        self.listener = None
        self.waiting = {}      # sock -> Waiting
        self.pending = {}      # session -> {"host": Waiting, "player": Waiting}
        self.pipes = {}        # sock -> (Pipe, Side)
        self.interest = {}     # sock -> the events the selector watches for it
        self.host_buckets = {}
        self.stopping = False
        self.saved_at = time.monotonic()
        self.warned_full = False

    def start(self, host="0.0.0.0"):
        self.selector = selectors.DefaultSelector()
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((host, self.port))
        except OSError as err:
            listener.close()
            raise OSError(f"Port {self.port} can't be used ({err.strerror or err}).") from None
        listener.listen(64)
        listener.setblocking(False)
        self.port = listener.getsockname()[1]
        self.listener = listener
        self.selector.register(listener, selectors.EVENT_READ, "listener")
        self.log(f"[relay] listening on port {self.port}; {self.usage.text()}")

    def serve_forever(self):
        try:
            while not self.stopping:
                self.step(0.05)
        finally:
            self.shut_down()

    def stop(self):
        self.stopping = True

    def shut_down(self):
        for sock in list(self.waiting) + list(self.pipes):
            self._close_sock(sock)
        if self.listener is not None:
            self.listener.close()
            self.listener = None
        self.usage.save()
        self.log(f"[relay] stopped; {self.usage.text()}")

    @property
    def sessions(self):
        return len({id(pipe) for pipe, _side in self.pipes.values()})

    # --- The loop ---

    def step(self, timeout=0.0):
        self._set_interest()
        for key, events in self.selector.select(timeout):
            if key.data == "listener":
                self._accept()
            elif key.fileobj in self.waiting:
                self._read_waiting(self.waiting[key.fileobj])
            elif key.fileobj in self.pipes:
                pipe, side = self.pipes[key.fileobj]
                if events & selectors.EVENT_WRITE:
                    self._write(pipe, side)
                if events & selectors.EVENT_READ and key.fileobj in self.pipes:
                    self._read(pipe, side)
        now = time.monotonic()
        for sock, entry in list(self.waiting.items()):
            limit = PARTNER_TIMEOUT if entry.session else PAIR_TIMEOUT
            if now - entry.arrived > limit:
                self._refuse(entry, "The other side didn't arrive at the relay in time.")
        for sock, (pipe, side) in list(self.pipes.items()):
            if now - pipe.active > IDLE_TIMEOUT:
                self._end(pipe, "idle")
        if self.usage.fraction >= 1.0 and self.pipes:
            self.log("[relay] the monthly cap is used up: closing every session")
            for pipe, _side in list(self.pipes.values()):
                self._end(pipe, "cap reached")
        if now - self.saved_at > SAVE_EVERY:
            self.saved_at = now
            self.usage.save()

    def _set_interest(self):
        """Read only while the speed limits allow and the receiver keeps up."""
        now = time.monotonic()
        for host, bucket in self.host_buckets.items():
            bucket.available(now)
        for sock, (pipe, side) in list(self.pipes.items()):
            index = pipe.sides.index(side)
            other = pipe.other(side)
            events = 0
            allowance = min(pipe.buckets[index].available(now),
                            int(self.host_buckets[pipe.host].tokens))
            if allowance > 0 and len(other.outbox) < MAX_BUFFER:
                events |= selectors.EVENT_READ
            if side.outbox:
                events |= selectors.EVENT_WRITE
            self._watch(sock, events)

    def _watch(self, sock, events):
        """Listen for `events` on sock (0: not at all, for now)."""
        current = self.interest.get(sock, 0)
        if events == current:
            return
        if current and events:
            self.selector.modify(sock, events)
        elif events:
            self.selector.register(sock, events)
        else:
            self.selector.unregister(sock)
        self.interest[sock] = events

    def _accept(self):
        while True:
            try:
                sock, address = self.listener.accept()
            except (BlockingIOError, InterruptedError, OSError):
                return
            ip = address[0]
            same_ip = sum(1 for w in self.waiting.values() if w.ip == ip)
            if len(self.waiting) >= 512 or same_ip >= 32:
                sock.close()
                continue
            entry = Waiting(Connection(sock, address), ip)
            self.waiting[sock] = entry
            self._watch(sock, selectors.EVENT_READ)

    def _read_waiting(self, entry):
        try:
            messages = entry.conn.receive()
        except ProtocolError:
            messages, entry.conn.closed = [], True
        if entry.conn.closed:
            self._forget(entry)
            return
        if not messages or entry.session:
            return
        message = messages[0]
        checked = check_token(self.secret, message.get("token")) if message.get("t") == "pair" else None
        role = message.get("role")
        if checked is None or role not in ("host", "player"):
            self._refuse(entry, "The relay didn't accept this connection (a bad or old token).")
            return
        session, host = checked
        if self.usage.full:
            if not self.warned_full:
                self.warned_full = True
                self.log(f"[relay] refusing new sessions: {self.usage.text()}")
            self._refuse(entry, "The relay has used its traffic for this month, so it can't "
                                "take new games until the 1st. Ask the host to open a port.")
            return
        if self.sessions >= self.max_sessions:
            self._refuse(entry, "The relay is full right now. Try again in a while.")
            return
        if sum(1 for pipe, _s in self.pipes.values() if pipe.host == host) // 2 >= self.per_host:
            self._refuse(entry, "This game already has as many relayed players as allowed.")
            return
        slot = self.pending.setdefault(session, {})
        if role in slot:
            self._refuse(entry, "Someone already used this token.")
            return
        entry.session, entry.host, entry.role = session, host, role
        entry.arrived = time.monotonic()
        slot[role] = entry
        if len(slot) == 2:
            self._pair(slot["host"], slot["player"])

    def _pair(self, host_entry, player_entry):
        del self.pending[host_entry.session]
        sides = []
        limits = [rate for rate in (self.session_rate, self.host_rate) if rate]
        speed = max(1, min(limits) // 1024) if limits else 0
        for entry in (host_entry, player_entry):
            del self.waiting[entry.conn.sock]
            entry.conn.send({"t": "paired", "kb_per_s": speed})
            side = Side(entry.conn.sock, entry.ip)
            side.outbox += entry.conn.outbox
            sides.append((entry, side))
        pipe = Pipe(self, host_entry.session, host_entry.host, sides[0][1], sides[1][1])
        self.host_buckets.setdefault(pipe.host, Bucket(self.host_rate))
        for entry, side in sides:
            pipe.other(side).outbox += entry.conn.inbox   # anything sent right after pairing
            self.pipes[side.sock] = (pipe, side)
            self._watch(side.sock, selectors.EVENT_READ | selectors.EVENT_WRITE)
        self.log(f"[relay] paired a player with {pipe.host} ({self.sessions} sessions)")

    def _read(self, pipe, side):
        now = time.monotonic()
        index = pipe.sides.index(side)
        host_bucket = self.host_buckets[pipe.host]
        allowance = min(CHUNK, pipe.buckets[index].available(now), int(host_bucket.tokens))
        if allowance <= 0:
            return
        try:
            data = side.sock.recv(allowance)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            data = b""
        if not data:
            self._end(pipe, "closed")
            return
        pipe.buckets[index].take(len(data))
        host_bucket.take(len(data))
        pipe.active = now
        other = pipe.other(side)
        other.outbox += data
        self._write(pipe, other)

    def _write(self, pipe, side):
        while side.outbox:
            try:
                sent = side.sock.send(side.outbox)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                self._end(pipe, "closed")
                return
            if sent == 0:
                return
            del side.outbox[:sent]
            self.usage.add(sent)
            pipe.bytes += sent

    def _end(self, pipe, why):
        for side in pipe.sides:
            if side.sock in self.pipes:
                del self.pipes[side.sock]
                if side.outbox:   # pass on what's left (a goodbye, say) if it goes at once
                    try:
                        side.sock.setblocking(False)
                        sent = side.sock.send(side.outbox)
                        self.usage.add(sent)
                    except OSError:
                        pass
                self._close_sock(side.sock)
        if not any(p is not pipe and p.host == pipe.host for p, _s in self.pipes.values()):
            self.host_buckets.pop(pipe.host, None)
        seconds: float = time.monotonic() - pipe.started
        self.log(f"[relay] a session with {pipe.host} ended ({why}) after {seconds:.0f} s, "
                 f"{float(pipe.bytes) / 1024:.0f} KB")

    def _refuse(self, entry, reason):
        entry.conn.send({"t": "refuse", "reason": reason})
        entry.conn.flush()
        self._forget(entry)

    def _forget(self, entry):
        self.waiting.pop(entry.conn.sock, None)
        if entry.session and self.pending.get(entry.session, {}).get(entry.role) is entry:
            del self.pending[entry.session][entry.role]
            if not self.pending[entry.session]:
                del self.pending[entry.session]
        self._close_sock(entry.conn.sock)

    def _close_sock(self, sock):
        self.waiting.pop(sock, None)
        self.pipes.pop(sock, None)
        if self.interest.pop(sock, 0):
            try:
                self.selector.unregister(sock)
            except (KeyError, ValueError):
                pass
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()


def stop_on_signals(service):
    """systemd stops services with SIGTERM; Ctrl+C sends SIGINT. Both stop cleanly."""
    def handler(_signum, _frame):
        service.stop()
    for name in ("SIGTERM", "SIGINT"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the Linked Reality relay.")
    parser.add_argument("--config", default="services.json")
    parser.add_argument("--status", action="store_true", help="show this month's traffic and exit")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as err:
        print(f"Can't read {args.config}: {err}")
        return 1
    relay = Relay(config)
    if args.status:
        print(relay.usage.text())
        return 0
    try:
        relay.start()
    except OSError as err:
        print(f"Can't start: {err}")
        return 1
    stop_on_signals(relay)
    relay.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
