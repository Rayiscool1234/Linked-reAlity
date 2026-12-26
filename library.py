"""(18c) The library: things players made, shared through a master server, browsed and
got from the game (Create > Library). This file stands alone (no pygame), so the master
server can use it on its VM, and the game uses its checks too.

On the master server (master.py), with the "library" part of services.json:

    lib = Library(settings, config_folder)        # None-like when switched off: lib.enabled
    lib.seen(key, name)                           # a player said hello (their key and name)
    lib.listing(kind, search, sort, page, key)    # -> {"items", "total", "page", "pages"}
    token = lib.start_upload(key, offer); lib.add_piece(token, i, data); item = lib.finish(token)
    meta, blob = lib.get(item_id)                 # a whole item (.zip bytes), counted
    lib.mine(key); lib.delete(key, id); lib.report(key, id, reason)
    lib.reports(owner); lib.remove(owner, id, reason); lib.put_back(owner, id); lib.stop(owner, key, True)
    lib.backup(path)                              # everything in one .zip

Every refusal is a LibraryError with words for the player. What's kept about a player:
their key (player ID), the name they gave and when they uploaded: no IP addresses.

What can be shared (KINDS): looks, tilesets, stamps, room templates, voices, portrait sets,
patterns, transitions, (19f.2) SOULs with the ability built for them and (19g.2) packs of vessel parts, as the .zip files the game exports (with the .linked-reality.json label saying
which). check_item() looks inside one the way Import does: only pictures, sounds and data,
sizes, no paths that climb out, the label right. content_hash() is what tells two copies
of the same thing apart from a changed one (the label is left out).
"""
import base64
import hashlib
import io
import json
import os
import re
import secrets
import struct
import time
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from typing import Any

KINDS = ("look", "tileset", "stamp", "room", "voice", "portraits", "pattern", "transition", "soul", "parts",
         "companion")   # (19a: patterns; 19c: transitions; 19f.2: SOULs; 19g.2: vessel parts; 20c: companions)
NAMES = {"look": "Looks", "tileset": "Tilesets", "stamp": "Stamps", "room": "Rooms", "voice": "Voices",
         "portraits": "Portraits", "pattern": "Patterns", "transition": "Transitions", "soul": "SOULs",
         "parts": "Vessel parts", "companion": "Companions"}
LABEL = ".linked-reality.json"
DEFAULT_RULES = [
    "Share what you made yourself, what you have permission to share, or someone else's work with credit (see 2).",
    "Sprites taken from other games, like DELTARUNE, may be used and shared, but you must credit whoever made them, "
    "and you claim no ownership over them.",
    "Nothing sexual, hateful or cruel.",
    "Sharing something lets others use it and change it in Linked Reality, keeping the credit to whoever "
    "made it. Nobody may sell it.",
    "Deleting what you shared takes it out of the library; people who already got it keep their copy.",
    "This server keeps your player ID, the name you give and when you uploaded: no IP addresses.",
    "The server's owner can remove anything, and stop someone from uploading.",
]
DEFAULTS = {"enabled": False, "folder": "library", "owners": [], "contact": "", "rules": DEFAULT_RULES,
            "rules_version": 2, "max_total_mb": 2048, "max_item_kb": 1024, "max_items_per_player": 50,
            "uploads_per_day": 10, "hide_after_reports": 3, "blocked_words": [], "keep_removed_days": 30}
PAGE = 12
PIECE = 192 * 1024             # bytes of an item per message (base64 makes them about 256 KB)
MAX_PREVIEW = 16 * 1024
MAX_NAME, MAX_TAGS, MAX_TAG, MAX_DESCRIPTION, MAX_REASON = 40, 5, 20, 200, 200
MAX_MEMBERS = 300
MAX_UNPACKED = 16 * 1024 * 1024
MAX_MEMBER = 4 * 1024 * 1024
MAX_SIDE = 4096
UPLOAD_LIFE = 120.0            # seconds to send an upload's pieces
EXTENSIONS = {"look": {".json", ".png"}, "tileset": {".tsj", ".json", ".png"},
              "stamp": {".json", ".tsj", ".png"}, "room": {".tmj", ".tsj", ".png", ".json"},
              "voice": {".wav", ".ogg", ".json"}, "portraits": {".png", ".json"}, "pattern": {".json", ".png"},
              "transition": {".json", ".png", ".wav", ".ogg"}, "soul": {".json"}, "parts": {".json", ".png"},
              "companion": {".json", ".png", ".wav", ".ogg"}}
SORTS = ("newest", "downloads")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX24 = re.compile(r"[0-9a-f]{24}")   # a player ID, as Settings > Copy my player ID gives it
_ID = re.compile(r"[0-9a-f]{12}")
_SPACE = re.compile(r"\s+")


class LibraryError(Exception):
    """Why not, in words for the player."""


# --- Looking inside an item (the game uses these too) ---

MAX_MADE_BY = 40           # (19f.3) letters in the name of whoever made it


def credit(item, clean=lambda text: text, short=False):
    """(19f.3) Whose something is, in words: "by Ray #a3f9", or "Art by Temmie, shared by Ray
    #a3f9" when someone else made it. clean: the player's word filter."""
    author = item["author"]
    who = f"by {clean(author['name'])} #{author['code']}"
    if not item.get("made_by"):
        return who
    made = f"{'Made' if item.get('kind') in ('voice', 'pattern', 'transition', 'soul') else 'Art'} by {clean(item['made_by'])}"
    return made if short else f"{made}, shared {who}"


def content_hash(blob):
    """What the item is, apart from its label: two exports of the same thing match."""
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        parts = []
        for info in sorted(archive.infolist(), key=lambda i: i.filename):
            if info.is_dir() or info.filename == LABEL:
                continue
            parts.append(info.filename.encode("utf-8") + b"\0" + hashlib.sha256(archive.read(info)).digest())
    return hashlib.sha256(b"\n".join(parts)).hexdigest()


def check_item(kind: Any, blob, max_bytes=1024 * 1024):
    """Look inside an item's .zip the way Import does. Returns its content_hash().
    Raises LibraryError."""
    if kind not in KINDS:
        raise LibraryError("The library doesn't take that kind of thing.")
    if len(blob) > max_bytes:
        raise LibraryError(f"That's {len(blob) // 1024} KB: the most is {max_bytes // 1024} KB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except (zipfile.BadZipFile, ValueError):
        raise LibraryError("That isn't a .zip the game made.") from None
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > MAX_MEMBERS:
            raise LibraryError("That has too many files in it.")
        total, counts, label = 0, {}, None
        for info in infos:
            name = info.filename
            path = PurePosixPath(name)
            if "\\" in name or name.startswith("/") or ".." in path.parts or ":" in name or not path.parts:
                raise LibraryError(f"{name[:40]}: a file in a place it can't be.")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise LibraryError(f"{name[:40]}: a link, not a file.")
            if any(p.startswith(".") for p in path.parts) and name != LABEL or "__MACOSX" in path.parts:
                raise LibraryError(f"{name[:40]}: a hidden file.")
            if info.file_size > MAX_MEMBER:
                raise LibraryError(f"{name[:40]} is too big.")
            total += info.file_size
            if total > MAX_UNPACKED:
                raise LibraryError("That's too big once unpacked.")
            if name == LABEL:
                label = info
                continue
            suffix = path.suffix.lower()
            if suffix not in EXTENSIONS[kind]:
                raise LibraryError(f"{name[:40]}: {NAMES[kind].lower()} can't have {suffix or 'files like that'} in them.")
            counts[suffix] = counts.get(suffix, 0) + 1
            try:
                data = archive.read(info)
            except (zipfile.BadZipFile, RuntimeError, OSError, zlib.error):
                raise LibraryError(f"{name[:40]} can't be read.") from None
            if len(data) != info.file_size:
                raise LibraryError(f"{name[:40]} isn't what it says it is.")
            _check_file(name, suffix, data)
        if label is None:
            raise LibraryError("That isn't something the game exported (its label is missing).")
        try:
            said = json.loads(archive.read(label).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise LibraryError("Its label can't be read.") from None
        if not isinstance(said, dict) or said.get("kind") != kind:
            raise LibraryError(f"That isn't {_noun(kind)} (its label says {str(said.get('kind') if isinstance(said, dict) else '?')[:20]}).")
    if kind == "look" and (counts.get(".json") != 1 or counts.get(".png") != 1):
        raise LibraryError("A look is one .json and one .png.")
    if kind == "voice" and counts.get(".wav", 0) + counts.get(".ogg", 0) != 1:
        raise LibraryError("A voice is one .wav or .ogg.")
    if kind == "portraits" and not 1 <= counts.get(".png", 0) <= 32:
        raise LibraryError("A portrait set is 1 to 32 faces (.png).")
    if kind == "tileset" and not counts.get(".png"):
        raise LibraryError("A tileset needs its picture.")
    if kind == "pattern" and (counts.get(".json") != 1 or counts.get(".png", 0) > 32):
        raise LibraryError("A pattern is one .json (and the bullet pictures it uses).")
    if kind == "transition" and (counts.get(".json") != 1 or counts.get(".png", 0) > 32
                                 or counts.get(".wav", 0) + counts.get(".ogg", 0) > 8):
        raise LibraryError("A transition is one .json (and the pictures and sounds it uses).")
    if kind == "soul" and counts.get(".json") != 1:   # (19f.2)
        raise LibraryError("A SOUL is one .json.")
    if kind == "parts" and (counts.get(".json") != 1 or not counts.get(".png") or "set.json" not in {i.filename for i in infos}):   # (19g.2)
        raise LibraryError("A pack of vessel parts is a set.json and its pictures.")
    if kind == "companion" and (sum("/" not in i.filename and i.filename != LABEL for i in infos) != 1 or not 1 <= counts.get(".json", 0) <= 2
                                or counts.get(".png", 0) > 64 or counts.get(".wav", 0) + counts.get(".ogg", 0) > 16):   # (20c)
        raise LibraryError("A companion is one .json (and its look, faces and voices).")
    return content_hash(blob)


def _check_file(name, suffix, data):
    if suffix == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR" or len(data) < 24:
            raise LibraryError(f"{name[:40]} isn't a PNG picture.")
        w, h = struct.unpack(">II", data[16:24])
        if not (1 <= w <= MAX_SIDE and 1 <= h <= MAX_SIDE):
            raise LibraryError(f"{name[:40]} is {w}x{h}: up to {MAX_SIDE} a side.")
    elif suffix in (".json", ".tsj", ".tmj"):
        try:
            json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise LibraryError(f"{name[:40]} isn't data the game can read.") from None
    elif suffix == ".wav":
        if not (data[:4] == b"RIFF" and data[8:12] == b"WAVE"):
            raise LibraryError(f"{name[:40]} isn't a .wav sound.")
    elif suffix == ".ogg":
        if not data.startswith(b"OggS"):
            raise LibraryError(f"{name[:40]} isn't an .ogg sound.")


def check_preview(data):
    """A preview picture: a small PNG, or None."""
    if not data:
        return None
    if len(data) > MAX_PREVIEW:
        raise LibraryError("The preview picture is too big.")
    _check_file("preview", ".png", data)
    return data


def _noun(kind):
    return {"look": "a look", "tileset": "a tileset", "stamp": "a stamp", "room": "a room template",
            "voice": "a voice", "portraits": "a portrait set", "pattern": "a bullet pattern",
            "transition": "a transition", "soul": "a SOUL", "parts": "a pack of vessel parts", "companion": "a companion"}[kind]


def player_id_of(key):
    """The player ID the game shows for a key (identity.player_id: the first 24 of its sha256)."""
    try:
        return hashlib.sha256(bytes.fromhex(key)).hexdigest()[:24]
    except (TypeError, ValueError):
        return ""


def code_of(key):
    """The short code shown after a name, so two people never look the same."""
    return key[:4]


def clean_text(value, limit):
    return _SPACE.sub(" ", str(value or "")).strip()[:limit]


def clean_tags(raw):
    tags = []
    for tag in raw if isinstance(raw, list) else str(raw or "").replace(",", " ").split():
        tag = clean_text(tag, MAX_TAG).lower()
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:MAX_TAGS]


# --- The library itself (on the master server) ---

class Library:
    def __init__(self, settings, base_folder: Any = ".", log: Any = print):
        self.settings: Any = dict(DEFAULTS, **(settings or {}))
        self.enabled = bool(settings) and self.settings.get("enabled") is True
        self.owners = {k.strip().lower() for k in self.settings.get("owners") or [] if isinstance(k, str)
                       and (_HEX64.fullmatch(k.strip().lower()) or _HEX24.fullmatch(k.strip().lower()))}
        folder = Path(self.settings.get("folder") or "library")
        self.folder = folder if folder.is_absolute() else Path(base_folder) / folder
        self.log = log
        self.items, self.players = {}, {}
        self.uploads = {}          # token -> a pending upload
        if self.enabled:
            (self.folder / "items").mkdir(parents=True, exist_ok=True)
            (self.folder / "previews").mkdir(parents=True, exist_ok=True)
            self.items = _read(self.folder / "index.json")
            self.players = _read(self.folder / "players.json")
            log(f"Library: on, {len(self.items)} item(s) in {self.folder}, "
                f"{len(self.owners)} owner(s)" + ("" if self.owners else " (add your player ID to library.owners)"))

    # --- Settings ---

    @property
    def rules(self):
        rules = self.settings.get("rules")
        return [str(r) for r in rules] if isinstance(rules, list) and rules else list(DEFAULT_RULES)

    @property
    def rules_version(self) -> Any:
        version = self.settings.get("rules_version")
        return version if type(version) is int else 1

    def is_owner(self, key):
        """Listed in "owners", by player ID (what the game's Settings > Copy my player ID gives)
        or by the whole key."""
        return key in self.owners or player_id_of(key) in self.owners

    def welcome(self, key):
        """What the game is told when it says hello."""
        player = self.players.get(key, {})
        return {"rules": self.rules, "rules_version": self.rules_version, "contact": clean_text(self.settings.get("contact"), 120),
                "agreed": player.get("agreed") == self.rules_version, "owner": self.is_owner(key),
                "stopped": bool(player.get("stopped")), "you": {"name": player.get("name", ""), "code": code_of(key)},
                "limits": {"item_kb": self._max_item() // 1024, "items": self._max_items(), "per_day": self._per_day()},
                "kinds": list(KINDS), "credit": True}   # (credit: 19f.3, "made_by")

    def _max_item(self):
        return int(self.settings.get("max_item_kb") or 1024) * 1024

    def _max_items(self):
        return int(self.settings.get("max_items_per_player") or 50)

    def _per_day(self):
        return int(self.settings.get("uploads_per_day") or 10)

    def seen(self, key, name):
        player = self.players.setdefault(key, {})
        name = clean_text(name, 30)
        if name and player.get("name") != name:
            player["name"] = name
            self._save_players()

    def agree(self, key, version: Any):
        if version != self.rules_version:
            raise LibraryError("The rules have changed: read them again.")
        self.players.setdefault(key, {})["agreed"] = version
        self._save_players()

    # --- What players see ---

    def public(self, item, key=None):
        out = {k: item.get(k) for k in ("id", "kind", "name", "tags", "description", "made_with", "size", "downloads",
                                        "created", "updated", "version", "based_on")}
        out["made_by"] = item.get("made_by") or ""   # (19f.3: whose work it is, when it isn't the uploader's)
        author = item["author"]
        out["author"] = {"name": self.players.get(author, {}).get("name") or item.get("author_name") or "someone",
                         "code": code_of(author), "owner": self.is_owner(author)}
        out["mine"] = author == key
        out["hash"] = item.get("hash")
        preview = self.folder / "previews" / f"{item['id']}.png"
        if item.get("preview") and preview.is_file():
            out["preview"] = base64.b64encode(preview.read_bytes()).decode("ascii")
        return out

    def listing(self, kind=None, search="", sort="newest", page=0, key=None):
        words = clean_text(search, 60).lower().split()
        found = [i for i in self.items.values() if not i.get("removed") and not i.get("hidden")
                 and (kind is None or i["kind"] == kind)]
        if words:
            found = [i for i in found if all(w in self._words(i) for w in words)]
        if sort == "downloads":
            found.sort(key=lambda i: (-i.get("downloads", 0), -i.get("updated", 0)))
        else:
            found.sort(key=lambda i: -i.get("updated", 0))
        pages = max(1, -(-len(found) // PAGE))
        page = max(0, min(int(page or 0), pages - 1))
        return {"items": [self.public(i, key) for i in found[page * PAGE:(page + 1) * PAGE]], "total": len(found),
                "page": page, "pages": pages}

    def _words(self, item):
        author = self.players.get(item["author"], {}).get("name", "")
        return " ".join([item["name"], item.get("description", ""), author, item.get("made_by") or ""] + list(item.get("tags", []))).lower()

    def find(self, item_id) -> Any:
        item: Any = self.items.get(str(item_id))
        if item is None or item.get("removed"):
            raise LibraryError("That isn't in the library any more.")
        return item

    def get(self, item_id, key=None):
        """(the item, its .zip bytes); counts a download (not your own)."""
        item = self.find(item_id)
        if item.get("hidden") and not self.is_owner(key) and key != item["author"]:
            raise LibraryError("That's being checked after reports, so it can't be got right now.")
        try:
            blob = (self.folder / "items" / f"{item['id']}.zip").read_bytes()
        except OSError:
            raise LibraryError("That item's file is missing on the server.") from None
        if key != item["author"]:
            item["downloads"] = item.get("downloads", 0) + 1
            self._save_items()
        return item, blob

    def mine(self, key):
        keep = float(self.settings.get("keep_removed_days") or 30) * 86400
        now = time.time()
        out = []
        for item in sorted(self.items.values(), key=lambda i: -i.get("updated", 0)):
            if item["author"] != key:
                continue
            removed = item.get("removed")
            if removed and now - removed.get("at", 0) > keep:
                continue
            entry = self.public(item, key)
            entry["hidden"] = bool(item.get("hidden"))
            entry["removed"] = removed
            out.append(entry)
        return out

    # --- Uploading ---

    def start_upload(self, key, offer):
        """offer: {kind, name, tags, description, made_with, size, hash, replaces, based_on,
        preview (base64), agree, author_name}. Returns a token to send the pieces with."""
        if clean_text(offer.get("author_name"), 30):
            self.seen(key, offer["author_name"])
        player = self.players.setdefault(key, {})
        if player.get("stopped"):
            raise LibraryError("This server's owner has stopped you from uploading. "
                               + (f"Ask them: {self.settings.get('contact')}" if self.settings.get("contact") else ""))
        if offer.get("agree") == self.rules_version:
            player["agreed"] = self.rules_version
        if player.get("agreed") != self.rules_version:
            raise LibraryError("Read and agree to the library's rules first.")
        kind = offer.get("kind")
        if kind not in KINDS:
            raise LibraryError("The library doesn't take that kind of thing.")
        name = clean_text(offer.get("name"), MAX_NAME)
        if not name:
            raise LibraryError("Give it a name.")
        description = clean_text(offer.get("description"), MAX_DESCRIPTION)
        tags = clean_tags(offer.get("tags"))
        made_by = clean_text(offer.get("made_by"), MAX_MADE_BY)   # (19f.3) "" : the uploader made it
        if offer.get("made") is False and not made_by:
            raise LibraryError("Say who made it: it's shown with what you share.")
        blocked = [w for w in self.settings.get("blocked_words") or [] if isinstance(w, str) and w.strip()]
        text = " ".join([name, description, made_by] + tags).lower()
        if any(w.lower() in text for w in blocked):
            raise LibraryError("The name, tags or description have a word this library doesn't allow.")
        size = offer.get("size")
        if type(size) is not int or not 0 < size <= self._max_item():
            raise LibraryError(f"Things in this library can be up to {self._max_item() // 1024} KB.")
        digest = str(offer.get("hash", ""))
        if not _HEX64.fullmatch(digest):
            raise LibraryError("That upload isn't complete.")
        replaces = offer.get("replaces")
        if replaces is not None:
            old: Any = self.items.get(str(replaces))
            if old is None or old["author"] != key or old.get("removed"):
                raise LibraryError("You can only update things you shared yourself.")
            if old["kind"] != kind:
                raise LibraryError("An update has to be the same kind of thing.")
        same: Any = next((i for i in self.items.values() if i.get("hash") == digest and not i.get("removed")), None)
        if same is not None:
            if same["author"] == key:
                raise LibraryError(f"You've shared this already (as {same['name']}).")
            who = self.players.get(same["author"], {}).get("name") or "someone"
            raise LibraryError(f"That's already in the library, by {who} #{code_of(same['author'])}.")
        if replaces is None and sum(1 for i in self.items.values() if i["author"] == key and not i.get("removed")) \
                >= self._max_items():
            raise LibraryError(f"You've shared {self._max_items()} things: delete one to share another.")
        now = time.time()
        recent = [t for t in player.get("uploads", []) if now - t < 86400]
        if len(recent) >= self._per_day():
            raise LibraryError(f"That's {self._per_day()} uploads today: try again tomorrow.")
        total = sum(i.get("size", 0) for i in self.items.values() if not i.get("removed"))
        if total + size > int(self.settings.get("max_total_mb") or 2048) * 1024 * 1024:
            raise LibraryError("The library is full right now.")
        try:
            preview = check_preview(base64.b64decode(str(offer.get("preview") or ""), validate=True))
        except (ValueError, TypeError):
            raise LibraryError("The preview picture can't be read.") from None
        based_on = offer.get("based_on")
        if isinstance(based_on, dict):
            based_on = {"id": str(based_on.get("id", ""))[:12], "name": clean_text(based_on.get("name"), 30),
                        "code": str(based_on.get("code", ""))[:4]}
            source = self.items.get(based_on["id"]) or {}
            made_by = source.get("made_by") or made_by   # (19f.3: the credit stays with changed copies)
        else:
            based_on = None
        for token, pending in list(self.uploads.items()):
            if pending["key"] == key or time.monotonic() > pending["until"]:
                del self.uploads[token]
        token = secrets.token_hex(8)
        self.uploads[token] = {"key": key, "kind": kind, "name": name, "description": description, "tags": tags,
                               "made_with": clean_text(offer.get("made_with"), 12), "size": size, "hash": digest,
                               "replaces": replaces, "based_on": based_on, "made_by": made_by, "preview": preview, "pieces": {},
                               "count": -(-size // PIECE), "until": time.monotonic() + UPLOAD_LIFE}
        return token

    def add_piece(self, token, index, data):
        pending: Any = self.uploads.get(token)
        if pending is None or time.monotonic() > pending["until"]:
            self.uploads.pop(token, None)
            raise LibraryError("That upload took too long. Try again.")
        if type(index) is not int or not 0 <= index < pending["count"]:
            raise LibraryError("That upload went wrong. Try again.")
        try:
            piece = base64.b64decode(str(data), validate=True)
        except ValueError:
            raise LibraryError("That upload went wrong. Try again.") from None
        if len(piece) > PIECE:
            raise LibraryError("That upload went wrong. Try again.")
        pending["pieces"][index] = piece
        return len(pending["pieces"]) == pending["count"]

    def finish(self, token):
        pending = self.uploads.pop(token, None)
        if pending is None or len(pending["pieces"]) != pending["count"]:
            raise LibraryError("That upload isn't complete. Try again.")
        blob = b"".join(pending["pieces"][i] for i in range(pending["count"]))
        if len(blob) != pending["size"]:
            raise LibraryError("That upload went wrong (its size). Try again.")
        digest = check_item(pending["kind"], blob, self._max_item())
        if digest != pending["hash"]:
            raise LibraryError("That upload went wrong (it changed on the way). Try again.")
        key, now = pending["key"], time.time()
        old: Any = self.items.get(str(pending["replaces"])) if pending["replaces"] else None
        item_id = old["id"] if old else self._new_id()
        item: dict = dict(old or {"id": item_id, "author": key, "created": now, "downloads": 0, "version": 0, "reports": []})
        item.update({k: pending[k] for k in ("kind", "name", "description", "tags", "made_with", "size", "hash", "made_by")})
        item.update({"updated": now, "version": item.get("version", 0) + 1, "preview": pending["preview"] is not None,
                     "based_on": pending["based_on"] if not old else old.get("based_on")})
        _write_bytes(self.folder / "items" / f"{item_id}.zip", blob)
        preview_path = self.folder / "previews" / f"{item_id}.png"
        if pending["preview"] is not None:
            _write_bytes(preview_path, pending["preview"])
        else:
            preview_path.unlink(missing_ok=True)
        self.items[item_id] = item
        player = self.players.setdefault(key, {})
        player["uploads"] = [t for t in player.get("uploads", []) if now - t < 86400] + [now]
        self._save_items()
        self._save_players()
        self.log(f"[library] {player.get('name') or 'someone'} #{code_of(key)} "
                 f"{'updated' if old else 'shared'} {item['name']} ({item['kind']}, {item['size'] // 1024} KB)")
        return item

    def _new_id(self):
        while True:
            item_id = secrets.token_hex(6)
            if item_id not in self.items:
                return item_id

    # --- Deleting, reporting, and the owner's tools ---

    def delete(self, key, item_id):
        item = self.find(item_id)
        if item["author"] != key:
            raise LibraryError("You can only delete things you shared.")
        self._drop_files(item_id)
        del self.items[item_id]
        self._save_items()
        self.log(f"[library] {item['name']} deleted by its author")

    def report(self, key, item_id, reason):
        item = self.find(item_id)
        reason = clean_text(reason, MAX_REASON)
        if not reason:
            raise LibraryError("Say what's wrong with it.")
        if item["author"] == key:
            raise LibraryError("That's yours: delete it instead.")
        reports = item.setdefault("reports", [])
        if any(r["by"] == key for r in reports):
            raise LibraryError("You've reported that already.")
        reports.append({"by": key, "reason": reason, "at": time.time()})
        if len({r["by"] for r in reports}) >= int(self.settings.get("hide_after_reports") or 3):
            item["hidden"] = True
        self._save_items()

    def _owner(self, key):
        if not self.is_owner(key):
            raise LibraryError("Only this server's owner can do that.")

    def reports(self, key):
        self._owner(key)
        out = []
        for item in sorted(self.items.values(), key=lambda i: -len(i.get("reports", []))):
            if item.get("removed") or not (item.get("reports") or item.get("hidden")):
                continue
            entry = self.public(item, key)
            entry["hidden"] = bool(item.get("hidden"))
            entry["author_key"] = item["author"]
            entry["stopped"] = bool(self.players.get(item["author"], {}).get("stopped"))
            entry["reports"] = [{"reason": r["reason"], "at": r["at"],
                                 "by": f"{self.players.get(r['by'], {}).get('name') or 'someone'} #{code_of(r['by'])}"}
                                for r in item.get("reports", [])]
            out.append(entry)
        return out

    def remove(self, key, item_id, reason):
        self._owner(key)
        item = self.find(item_id)
        reason = clean_text(reason, MAX_REASON) or "It broke the library's rules."
        self._drop_files(item_id)
        item["removed"] = {"reason": reason, "at": time.time()}
        item.pop("hidden", None)
        self._save_items()
        self._note(f"removed {item['name']} ({item['kind']}, {item['id']}) by "
                   f"{self.players.get(item['author'], {}).get('name') or 'someone'} #{code_of(item['author'])}: {reason}")

    def put_back(self, key, item_id):
        self._owner(key)
        item = self.find(item_id)
        item["reports"], item["hidden"] = [], False
        self._save_items()
        self._note(f"put back {item['name']} ({item['id']}) after reports")

    def stop(self, key, player_key, stopped=True):
        self._owner(key)
        if not isinstance(player_key, str) or not _HEX64.fullmatch(player_key):
            raise LibraryError("That isn't a player.")
        self.players.setdefault(player_key, {})["stopped"] = bool(stopped)
        self._save_players()
        self._note(f"{'stopped' if stopped else 'let'} {self.players[player_key].get('name') or 'someone'} "
                   f"#{code_of(player_key)} {'from uploading' if stopped else 'upload again'}")

    def _drop_files(self, item_id):
        for path in (self.folder / "items" / f"{item_id}.zip", self.folder / "previews" / f"{item_id}.png"):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _note(self, text):
        """The owner's log of removals and the like (library/log.txt)."""
        line = time.strftime("%Y-%m-%d %H:%M ") + text
        self.log(f"[library] {line}")
        try:
            with open(self.folder / "log.txt", "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    # --- Keeping it ---

    def _save_items(self):
        _write_json(self.folder / "index.json", self.items)

    def _save_players(self):
        _write_json(self.folder / "players.json", self.players)

    def backup(self, target):
        """Everything (the list, the players, the items, the previews, the log) in one .zip."""
        target = Path(target)
        temp = target.with_name(target.name + ".part")
        count = 0
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(self.folder.rglob("*")):
                if path.is_file() and not path.name.endswith(".part"):
                    archive.write(path, path.relative_to(self.folder).as_posix())
                    count += 1
        os.replace(temp, target)
        return count


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_bytes(path, data):
    temp = path.with_name(path.name + ".part")
    temp.write_bytes(data)
    os.replace(temp, path)


def _write_json(path, data):
    _write_bytes(path, (json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))


def backup_main(argv=None):
    """python library.py --backup library-backup.zip [--config services.json]"""
    import argparse
    parser = argparse.ArgumentParser(description="Copy the library into one .zip (a backup).")
    parser.add_argument("--backup", required=True, help="the .zip to write")
    parser.add_argument("--config", default="services.json")
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.config).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        print(f"Can't read {args.config}: {err}")
        return 1
    settings = data.get("library") if isinstance(data, dict) else None
    lib = Library(settings, Path(args.config).resolve().parent, log=lambda *_: None)
    if not lib.enabled:
        print("The library is switched off in services.json, so there's nothing to back up.")
        return 1
    count = lib.backup(args.backup)
    print(f"Backed up {count} files from {lib.folder} into {args.backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(backup_main())
