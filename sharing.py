"""Passing characters' looks, voices and portraits between players, so everyone sees
(and later hears) each other as they are, not as the default.

What travels is a "content" message: {"t": "content", "kind": "look" | "voice" |
"portraits", "fp": fingerprint, "files": {name: base64}}. Whoever receives one (the
server, and the players it passes it on to) unpacks it into a scratch folder and checks
that it really is what its fingerprint says before keeping it, so nothing can pretend
to be something else. Kept content lives in a cache folder (UserData/cache for players,
<data folder>/content for a server), one folder per fingerprint.

    message = pack(LOOK, asset_path)          # or VOICE / PORTRAITS (a folder)
    store = ContentStore(folder)
    store.add(message) -> fingerprint or raises ShareError
    store.find(kind, fp) -> path (look .json, voice file, portraits folder) or None
    store.message(kind, fp) -> the content message, to pass on

(17c fix 1) Looks can be up to 1 MB (LIMITS; they were 256 KB). Between copies of 17c fix 1
or newer (versions.has(..., "big_looks")), content bigger than one PIECE travels in parts:
{"t": "content_part", "kind", "fp", "n", "of", "data"}, the JSON of the content message
cut into PIECE characters, each answered with {"t": "content_ok", "kind", "fp", "n"}.
Only WINDOW parts are on their way at once (Outgoing), so moving and chat keep getting
through even over a slow relay; Incoming puts them back together. Copies before 17c fix 1
take content as one message, up to OLD_LIMITS: anything bigger isn't sent to them (one
message over netproto.MAX_MESSAGE would end their connection).
"""
import base64
import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

from assets import (LOOK, PORTRAITS, VOICE, list_looks, list_voices, look_fingerprint,
                    voice_fingerprint, world_assets)
from portraits import SHARE_LIMIT, load_portraits
from sprites import SpriteError, load_sheet

LIMITS = {LOOK: 1024 * 1024, VOICE: 128 * 1024, PORTRAITS: SHARE_LIMIT}   # bytes of files (17c fix 1: looks 1 MB)
OLD_LIMITS = {LOOK: 256 * 1024, VOICE: 128 * 1024, PORTRAITS: SHARE_LIMIT}   # what copies before 17c fix 1 take
MAX_FILES = 72   # (19f.1.5: was 40; portraits can be 64 faces)
PIECE = 16 * 1024        # (17c fix 1) characters in one content_part
WINDOW = 2               # parts on their way at once, each waiting for its content_ok
MAX_ASSEMBLING = 4       # contents arriving in parts at once, per connection
STALL = 60.0             # seconds without a content_ok before Outgoing gives up on one
_FILE = re.compile(r"[A-Za-z0-9_-]{1,64}\.(png|json|wav|ogg)")
_FP = re.compile(r"[0-9a-f]{64}")


class ShareError(Exception):
    """Content that can't be packed or doesn't check out."""


class TooBig(ShareError):
    """(17c fix 1) Content too big for the limit it was packed for; .size is its bytes."""

    def __init__(self, text, size):
        super().__init__(text)
        self.size = size


def size_text(size: float):
    """Bytes as people read them: "310 KB", "1.3 MB"."""
    return f"{size / (1024 * 1024):.1f} MB" if size >= 1024 * 1024 else f"{max(1, round(size / 1024))} KB"


def look_size(json_path):
    """(17c fix 1) The bytes a look takes to share (its .json and picture), or None."""
    try:
        path = Path(json_path)
        data = json.loads(path.read_bytes())
        image = data.get("image", path.stem + ".png") if isinstance(data, dict) else path.stem + ".png"
        return path.stat().st_size + path.with_name(image).stat().st_size
    except (OSError, ValueError):
        return None


def pack(kind, path, fingerprint, limits=None):
    """A content message for a look (.json path), voice (file) or portrait set (folder).
    Raises ShareError if it's too big to share (TooBig: for limits, LIMITS unless given)."""
    files = {}
    if kind == LOOK:
        data = json.loads(path.read_bytes())
        image = data.get("image", path.stem + ".png") if isinstance(data, dict) else ""
        files["look.json"] = path.read_bytes()
        # the image keeps its name if the look names it; otherwise it must be look.png
        image_name = image if "image" in data else "look.png"
        if not _FILE.fullmatch(image_name):
            raise ShareError("its image name can't be shared")
        files[image_name] = path.with_name(image).read_bytes()
    elif kind == VOICE:
        files[f"voice{path.suffix.lower()}"] = path.read_bytes()
    elif kind == PORTRAITS:
        faces = load_portraits(path)
        if faces is None:
            raise ShareError("there are no portraits")
        for name in faces.names:
            files[f"{name}.png"] = faces.paths[name].read_bytes()
        files["order.json"] = json.dumps(faces.names).encode()
    else:
        raise ShareError("unknown kind")
    total = sum(len(b) for b in files.values())
    limit = (limits or LIMITS)[kind]
    if total > limit:
        raise TooBig(f"it's {size_text(total)}; only {size_text(limit)} can be shared", total)
    return {"t": "content", "kind": kind, "fp": fingerprint,
            "files": {name: base64.b64encode(data).decode("ascii") for name, data in files.items()}}


class Exchange:
    """A player's side of sharing (used by online.OnlineSession).

    own: {(kind, fp): path} - what this player can send when the server asks."""

    def __init__(self, store, world_root, own):
        self.store = store
        self.own: Any = dict(own)
        self.known = {a.fingerprint for a in list_looks() + list_voices() if a.fingerprint}
        self.known |= {a.fingerprint for kind in (LOOK, VOICE) for a in world_assets(world_root, kind)
                       if a.fingerprint}
        self.asked = set()
        self.too_big = {}   # (17c fix 1) (kind, fp) -> bytes, of ours that couldn't be sent

    def have(self, kind, fingerprint):
        return (fingerprint in self.known or (kind, fingerprint) in self.own
                or self.store.find(kind, fingerprint) is not None)

    def pack_own(self, kind, fingerprint, limits=None):
        """The content message for something of ours the server asked for, or None.
        (17c fix 1) limits: what the server takes (LIMITS, or OLD_LIMITS for one older
        than 17c fix 1); when it's too big, None and the size is in .too_big[(kind, fp)]."""
        path: Any = self.own.get((kind, fingerprint))
        if path is None:
            return None
        try:
            return pack(kind, path, fingerprint, limits)
        except TooBig as err:
            self.too_big[(kind, fingerprint)] = err.size
            return None
        except (ShareError, OSError, ValueError):
            return None

    def to_fetch(self, player):
        """(kind, fp) of another player's things we don't have and haven't asked for."""
        items = []
        look = player.get("look") if isinstance(player.get("look"), dict) else {}
        portraits = player.get("portraits") if isinstance(player.get("portraits"), dict) else {}
        for kind, fingerprint in ((LOOK, look.get("fp")), (VOICE, player.get("voice_fp")),
                                  (PORTRAITS, portraits.get("fp"))):
            if (isinstance(fingerprint, str) and _FP.fullmatch(fingerprint)
                    and (kind, fingerprint) not in self.asked and not self.have(kind, fingerprint)):
                self.asked.add((kind, fingerprint))
                items.append((kind, fingerprint))
        return items


class ContentStore:
    def __init__(self, folder, max_bytes=200 * 1024 * 1024):
        self.folder = Path(folder)
        self.max_bytes = max_bytes

    def find(self, kind, fingerprint):
        """The kept content's path (look .json, voice file or portraits folder), or None."""
        if kind not in LIMITS or not isinstance(fingerprint, str) or not _FP.fullmatch(fingerprint):
            return None
        folder = self.folder / kind / fingerprint
        if not folder.is_dir():
            return None
        if kind == LOOK:
            path = folder / "look.json"
        elif kind == VOICE:
            path = next((folder / f"voice{e}" for e in (".wav", ".ogg") if (folder / f"voice{e}").is_file()), None)
        else:
            path = folder
        return path if path is not None and path.exists() else None

    def message(self, kind, fingerprint):
        path = self.find(kind, fingerprint)
        if path is None:
            return None
        folder = path if kind == PORTRAITS else path.parent
        files = {p.name: base64.b64encode(p.read_bytes()).decode("ascii")
                 for p in sorted(folder.iterdir()) if p.is_file() and _FILE.fullmatch(p.name)}
        return {"t": "content", "kind": kind, "fp": fingerprint, "files": files}

    def add(self, message):
        """Check and keep a content message. Returns its fingerprint; raises ShareError."""
        kind, fingerprint, files = message.get("kind"), message.get("fp"), message.get("files")
        if kind not in LIMITS:
            raise ShareError("unknown kind of content")
        if not isinstance(fingerprint, str) or not _FP.fullmatch(fingerprint):
            raise ShareError("no valid fingerprint")
        if self.find(kind, fingerprint) is not None:
            return fingerprint
        if not isinstance(files, dict) or not 0 < len(files) <= MAX_FILES:
            raise ShareError("no files, or too many")
        decoded, total = {}, 0
        for name, text in files.items():
            if not isinstance(name, str) or not _FILE.fullmatch(name) or not isinstance(text, str):
                raise ShareError("a file name isn't allowed")
            if len(text) > LIMITS[kind] * 4 // 3 + 8:
                raise ShareError("too large")
            try:
                data = base64.b64decode(text, validate=True)
            except ValueError:
                raise ShareError("a file isn't valid base64") from None
            total += len(data)
            if total > LIMITS[kind] + 4096:
                raise ShareError("too large")
            decoded[name] = data
        scratch = self.folder / f".checking-{secrets.token_hex(4)}"
        scratch.mkdir(parents=True)
        try:
            for name, data in decoded.items():
                (scratch / name).write_bytes(data)
            actual = _fingerprint(kind, scratch)
            if actual != fingerprint:
                raise ShareError("it isn't what its fingerprint says")
            target = self.folder / kind / fingerprint
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(scratch, target)
            except OSError:
                if not target.is_dir():
                    raise
        finally:
            if scratch.exists():
                shutil.rmtree(scratch, ignore_errors=True)
        self._trim()
        return fingerprint

    def _trim(self):
        """Keep the cache under max_bytes, forgetting what was used longest ago."""
        entries: list = []
        total = 0
        for kind in LIMITS:
            base = self.folder / kind
            if not base.is_dir():
                continue
            for folder in base.iterdir():
                size = sum(p.stat().st_size for p in folder.iterdir() if p.is_file())
                entries.append((folder.stat().st_mtime, size, folder))
                total += size
        entries.sort()
        for _mtime, size, folder in entries:
            if total <= self.max_bytes:
                break
            shutil.rmtree(folder, ignore_errors=True)
            total -= size

    def touch(self, kind, fingerprint):
        path = self.find(kind, fingerprint)
        if path is not None:
            folder = path if kind == PORTRAITS else path.parent
            now = time.time()
            os.utime(folder, (now, now))


def _fingerprint(kind, folder):
    """The fingerprint of unpacked content, or raises ShareError if it doesn't load."""
    try:
        if kind == LOOK:
            path = folder / "look.json"
            if not path.is_file():
                raise ShareError("no look.json")
            load_sheet(path)          # it must be a working look
            return look_fingerprint(path)
        if kind == VOICE:
            voices = [p for p in folder.iterdir() if p.name in ("voice.wav", "voice.ogg")]
            if len(voices) != 1:
                raise ShareError("no voice file")
            return voice_fingerprint(voices[0])
        faces = load_portraits(folder)
        if faces is None:
            raise ShareError("no usable portraits")
        if faces.problems:
            raise ShareError(f"a portrait can't be used ({faces.problems[0]})")
        return faces.fingerprint
    except (SpriteError, OSError, ValueError) as err:
        raise ShareError(f"it doesn't load ({err})") from None


# --- (17c fix 1) Content in parts ---

def parts_of(message):
    """The parts a content message travels in: its JSON, cut into PIECE characters."""
    blob = json.dumps({"kind": message.get("kind"), "fp": message.get("fp"), "files": message.get("files")},
                      separators=(",", ":"))
    return [blob[i:i + PIECE] for i in range(0, len(blob), PIECE)] or [""]


def in_parts(message):
    """Whether a content message is bigger than one PIECE (so it goes in parts)."""
    return len(parts_of(message)) > 1


class Outgoing:
    """Content going out in parts on one connection: one content after another, WINDOW
    parts at a time, each waiting for the other side's content_ok. send: the
    connection's send."""

    def __init__(self, send):
        self.send = send
        self.queue = []   # [{"key": (kind, fp), "parts", "next", "acked", "at"}]

    @property
    def busy(self):
        return bool(self.queue)

    def add(self, message):
        key = (message.get("kind"), message.get("fp"))
        if any(item["key"] == key for item in self.queue):
            return
        self.queue.append({"key": key, "parts": parts_of(message), "next": 0, "acked": 0, "at": time.monotonic()})
        self.pump()

    def pump(self):
        if not self.queue:
            return
        item = self.queue[0]
        kind, fingerprint = item["key"]
        while item["next"] < len(item["parts"]) and item["next"] - item["acked"] < WINDOW:
            n = item["next"]
            self.send({"t": "content_part", "kind": kind, "fp": fingerprint, "n": n, "of": len(item["parts"]),
                       "data": item["parts"][n]})
            item["next"] += 1
            item["at"] = time.monotonic()

    def ack(self, kind, fingerprint, n):
        """The other side has part n."""
        if not self.queue or self.queue[0]["key"] != (kind, fingerprint) or type(n) is not int:
            return
        item = self.queue[0]
        if item["acked"] <= n < item["next"]:
            item["acked"] = n + 1
            item["at"] = time.monotonic()
        if item["acked"] >= len(item["parts"]):
            self.queue.pop(0)
        self.pump()

    def expire(self, now=None):
        """Give up on content the other side stopped answering for (STALL seconds)."""
        now = time.monotonic() if now is None else now
        if self.queue and now - self.queue[0]["at"] > STALL:
            self.queue.pop(0)
            self.pump()


class Incoming:
    """Content arriving in parts, put back together. add(part) -> the whole content
    message once its last part is in, else None; raises ShareError for a part that
    can't be right."""

    def __init__(self):
        self.parts = {}   # (kind, fp) -> {"of", "got": {n: text}, "size", "at"}

    def add(self, message):
        kind, fingerprint, n, of, data = (message.get("kind"), message.get("fp"), message.get("n"),
                                          message.get("of"), message.get("data"))
        if kind not in LIMITS or not isinstance(fingerprint, str) or not _FP.fullmatch(fingerprint):
            raise ShareError("a part of something unknown")
        most = (LIMITS[kind] * 4 // 3 + MAX_FILES * 128 + 1024) // PIECE + 1
        if type(of) is not int or not 1 <= of <= most or type(n) is not int or not 0 <= n < of \
                or not isinstance(data, str) or len(data) > PIECE:
            raise ShareError("a part that doesn't fit")
        key = (kind, fingerprint)
        entry: Any = self.parts.get(key)
        if entry is None or entry["of"] != of:
            while len(self.parts) >= MAX_ASSEMBLING:
                del self.parts[min(self.parts, key=lambda k: self.parts[k]["at"])]
            entry = self.parts[key] = {"of": of, "got": {}, "at": time.monotonic()}
        entry["got"][n] = data
        entry["at"] = time.monotonic()
        if len(entry["got"]) < of:
            return None
        del self.parts[key]
        try:
            whole = json.loads("".join(entry["got"][i] for i in range(of)))
        except ValueError:
            raise ShareError("its parts don't make valid content") from None
        if not isinstance(whole, dict) or whole.get("kind") != kind or whole.get("fp") != fingerprint:
            raise ShareError("its parts don't make what they said")
        return {"t": "content", "kind": kind, "fp": fingerprint, "files": whole.get("files")}
