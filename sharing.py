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
"""
import base64
import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from assets import (LOOK, PORTRAITS, VOICE, list_looks, list_voices, look_fingerprint,
                    voice_fingerprint, world_assets)
from portraits import SHARE_LIMIT, load_portraits
from sprites import SpriteError, load_sheet

LIMITS = {LOOK: 256 * 1024, VOICE: 128 * 1024, PORTRAITS: SHARE_LIMIT}   # bytes of files
MAX_FILES = 40
_FILE = re.compile(r"[A-Za-z0-9_-]{1,64}\.(png|json|wav|ogg)")
_FP = re.compile(r"[0-9a-f]{64}")


class ShareError(Exception):
    """Content that can't be packed or doesn't check out."""


def pack(kind, path, fingerprint):
    """A content message for a look (.json path), voice (file) or portrait set (folder).
    Raises ShareError if it's too big to share."""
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
    if total > LIMITS[kind]:
        raise ShareError(f"it's {total >> 10} KB; only {LIMITS[kind] >> 10} KB can be shared")
    return {"t": "content", "kind": kind, "fp": fingerprint,
            "files": {name: base64.b64encode(data).decode("ascii") for name, data in files.items()}}


class Exchange:
    """A player's side of sharing (used by online.OnlineSession).

    own: {(kind, fp): path} - what this player can send when the server asks."""

    def __init__(self, store, world_root, own):
        self.store = store
        self.own = dict(own)
        self.known = {a.fingerprint for a in list_looks() + list_voices() if a.fingerprint}
        self.known |= {a.fingerprint for kind in (LOOK, VOICE) for a in world_assets(world_root, kind)
                       if a.fingerprint}
        self.asked = set()

    def have(self, kind, fingerprint):
        return (fingerprint in self.known or (kind, fingerprint) in self.own
                or self.store.find(kind, fingerprint) is not None)

    def pack_own(self, kind, fingerprint):
        """The content message for something of ours the server asked for, or None."""
        path = self.own.get((kind, fingerprint))
        if path is None:
            return None
        try:
            return pack(kind, path, fingerprint)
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
        entries, total = [], 0
        for kind in LIMITS:
            base = self.folder / kind
            if not base.is_dir():
                continue
            for folder in base.iterdir():
                size = sum(p.stat().st_size for p in folder.iterdir() if p.is_file())
                entries.append((folder.stat().st_mtime, size, folder))
                total += size
        for _mtime, size, folder in sorted(entries):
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
