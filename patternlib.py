"""Your bullet patterns (step 15a): where they're kept, and everything the pattern list and
the editor do with the files. patterns.py has the format; patterneditor.py is the editor.

    for place in places():            # "Yours" first, then your worlds, then the built-in ones
        entries = list_patterns(place)
    pattern_id, error, note = check_name("Slime rain", place, editing="slime_rain")
    save_pattern(place, pattern_id, data, old_id=None)
    duplicate(place, entry) / rename(place, entry, name) / delete(place, entry)
    users(place, pattern_id)          # "Kris uses this as an attack", "The slime attacks with this"
    export_pattern(place, entry)      # UserData/exports/<id>.json, or .zip with its images
    pending = prepare_pattern_import(path, place); pending.commit(keep_both=False)
    save_draft / load_draft / drop_draft   (unsaved work, kept every minute)
    report = analyse(data, place)     # most bullets at once, standing still, fairness warnings

Your own patterns live in UserData/patterns/<id>.json. World makers can also keep them in
one of their worlds (UserData/worlds/<world>/patterns/), where bullets can use the world's
images (bullets/<name>.png); the built-in worlds are read-only. A pattern's id (its file
name) comes from its name: "Slime rain" is slime_rain.json.
"""
import copy
import json
import math
import os
import re
import stat
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import importer
from bullets import CENTER, HIT_SCALE, MAX_BULLETS, SOUL_RADIUS, STEP, Wave
from characters import EXPORTS_DIR, list_characters, save_character
from paths import USER_DIR
OWN = "@"   # a character's own attacks are "@<pattern id>" (ownattacks.py)
from patterns import (BLUE, COLORS, FORMAT_VERSION, GAME_PATTERNS_DIR, MAX_FILE_BYTES, MAX_NAME, MAX_PATTERNS,
                      MAX_SPAWNER_NAME, NEWER_VERSION, ORANGE, PatternBook, needs_format_2, parse_pattern)

USER_PATTERNS_DIR = USER_DIR / "patterns"
DRAFTS_DIR = USER_PATTERNS_DIR / ".drafts"
MAX_IMAGE_BYTES = 1024 * 1024        # a bullet image in an imported .zip
MAX_ZIP_FILES = 40
MAX_ZIP_BYTES = 8 * 1024 * 1024
LATE = 0.8                           # spawners stop this long before the end, unless told otherwise
FAST = 400                           # pixels a second (at strength 1) that's hard to react to
CROWDED = 300                        # bullets at once: close to the MAX_BULLETS limit
FULL_BOX = 0.85                      # this much of the box with nowhere safe: "mostly full"
_SLUG = re.compile(r"[^a-z0-9]+")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

# Each spawner setting, written in this order, left out when it's the default
SPAWNER_KEYS = ("name", "start", "every", "times", "until", "from", "x", "y", "radius", "away", "count",
                "line", "gap", "aim", "spread", "jitter", "speed", "accel", "bounce", "life", "size", "kind",
                "color", "image", "shape", "hp", "makes", "platform", "width", "on_from", "on_until")   # (19a: the last 7)
DEFAULTS = {"start": 0.3, "every": None, "times": None, "until": None, "from": "top", "x": None, "y": None,
            "radius": 150, "away": 0, "count": 1, "line": False, "gap": 0, "aim": None, "spread": 0,
            "jitter": 0, "speed": 150, "accel": 0, "bounce": False, "life": 6, "size": 6, "kind": "normal",
            "color": "white", "image": None, "shape": "ball", "hp": 0, "makes": "bullet", "platform": "green",
            "width": 60, "on_from": None, "on_until": None}
ALWAYS = {"name", "start", "from", "speed", "size"}   # written even when they're the default
BULLET_ONLY = {"size", "kind", "color", "image", "shape", "hp"}           # (19a)
PLATFORM_ONLY = {"platform", "width", "on_from", "on_until"}


class PatternImportError(Exception):
    """An import was refused. The message says why, in words a player can act on."""


@dataclass
class Place:
    """Where patterns are kept: yours, or one world's patterns/ folder."""
    key: str                  # "yours", or "world:<id>"
    name: str                 # "Yours", or the world's name
    folder: Path              # the .json files
    images: Any = None       # the world's bullets/ folder (None: yours, which use circles)
    world_root: Path | None = None
    read_only: bool = False   # a built-in world

    @property
    def is_world(self):
        return self.world_root is not None


@dataclass
class Entry:
    """One pattern file in a place."""
    id: str
    name: str
    path: Path
    data: dict | None = None         # its JSON, or None if it couldn't be read
    problem: str = ""         # why it can't be used, or what's wrong with it
    usable: bool = True
    changed: float = 0.0
    spawners: int = 0
    duration: float = 0.0


def yours():
    return Place("yours", "Yours", USER_PATTERNS_DIR)


def places():
    """Yours, then your worlds (UserData/worlds), then the built-in worlds (read-only), then
    (17a) downloaded copies (read-only)."""
    from world_library import list_worlds
    out = [yours()]
    worlds = [e for e in list_worlds() if e.info is not None]
    for entry in sorted(worlds, key=lambda e: e.builtin):
        out.append(Place(f"world:{entry.info.id}", entry.info.name, entry.root / "patterns",
                         images=entry.root / "bullets", world_root=entry.root, read_only=entry.builtin))
    from downloads import list_downloads   # (17a) downloaded copies, to look at only
    for entry in list_downloads():
        out.append(Place(f"download:{entry.info.id}:{entry.hash[:16]}", f"{entry.info.name} (from {entry.server})",
                         entry.root / "patterns", images=entry.root / "bullets", world_root=entry.root,
                         read_only=True))
    return out


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def game_patterns():
    """{id: data} of the game's own patterns (for "Start from" and the name rules)."""
    out: dict = {}
    path: Path
    for path in sorted(GAME_PATTERNS_DIR.glob("*.json")):
        try:
            out[path.stem] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return out


def game_ids():
    return set(PatternBook().patterns)


# --- Listing ---

def list_patterns(place):
    """Every pattern file in a place, usable or not, sorted by name."""
    folder = place.folder
    if not folder.is_dir():
        return []
    entries = []
    path: Path
    for path in sorted(folder.glob("*.json"))[:MAX_PATTERNS]:
        if not _ID.fullmatch(path.stem):
            continue
        entry = Entry(path.stem, path.stem.replace("_", " ").title(), path)
        try:
            entry.changed = path.stat().st_mtime
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("the file is too large")
            entry.data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            entry.problem, entry.usable = f"Couldn't be read: {err}", False
            entries.append(entry)
            continue
        problems = []
        pattern = parse_pattern(path.stem, entry.data, problems, path.name, place.images)
        if pattern is None:
            entry.usable = False
        else:
            entry.name, entry.spawners, entry.duration = pattern.name, len(pattern.spawners), pattern.duration
        if problems:
            entry.problem = problems[0].replace(f"{path.name}: ", "", 1)
        entries.append(entry)
    entries.sort(key=lambda e: e.name.lower())
    return entries


# --- Names ---

def slug(name):
    """A pattern's id from its name: "Slime rain!" -> slime_rain."""
    return _SLUG.sub("_", name.lower()).strip("_")[:MAX_NAME] or "pattern"


def check_name(name, place, editing=None):
    """(id, error, note) for naming a pattern in a place. error: why it can't be used;
    note: something to know (a world's pattern replacing one of the game's)."""
    name = name.strip()
    if not name:
        return None, "Give the pattern a name.", ""
    if len(name) > MAX_NAME:
        return None, f"Names can be up to {MAX_NAME} letters.", ""
    pattern_id = slug(name)
    taken = {e.id: e for e in list_patterns(place)}
    if pattern_id in taken and pattern_id != editing:
        return None, f"{taken[pattern_id].name} already has that name (or one too like it). Pick another.", ""
    games = game_patterns()
    if pattern_id in games:
        game_name = games[pattern_id].get("name") or pattern_id.title()
        if not place.is_world:
            return None, f"The game has a pattern called {game_name}. Pick another name.", ""
        return pattern_id, "", f"This replaces the game's {game_name} in this world."
    return pattern_id, "", ""


def free_name(name, place):
    """`name`, or "name 2", "name 3"... whichever is free in a place."""
    base = name.strip()[:MAX_NAME] or "New pattern"
    candidate, n = base, 2
    while check_name(candidate, place)[1] and n < 1000:
        suffix = f" {n}"
        candidate, n = base[:MAX_NAME - len(suffix)].rstrip() + suffix, n + 1
    return candidate


# --- Writing ---

def clean(data: Any, images=True) -> Any:
    """The JSON to save: the format version first, settings in order, defaults left out."""
    out: dict = {"version": 2 if needs_format_2(data) else 1,   # (19a: an older game can still play the rest)
                 "name": str(data.get("name", "")).strip()[:MAX_NAME] or "Pattern"}
    key: Any
    for key in ("duration", "box"):
        if key in data:
            out[key] = _tidy(data[key])
    if data.get("target", "one") != "one":
        out["target"] = data["target"]
    for key, default in (("state", "red"), ("direction", "down"), ("start", [0.5, 0.5])):   # (19a)
        if key in data and _tidy(data[key]) != default:
            out[key] = _tidy(data[key])
    spawners = []
    for raw in data.get("spawners") or []:
        if not isinstance(raw, dict):
            continue
        spawner = {}
        makes = raw.get("makes", "bullet")
        for key in SPAWNER_KEYS:
            if key not in raw:
                continue
            if makes != "bullet" and key in BULLET_ONLY or makes != "platform" and key in PLATFORM_ONLY:
                continue   # (19a: what that kind doesn't use)
            if key in ("on_from", "on_until") and raw.get("platform", "green") != "yellow":
                continue
            value = _tidy(raw[key])
            if key == "image" and (not images or not value):
                continue
            if key == "color" and raw.get("kind", "normal") != "normal":
                continue   # blue and orange keep their own colours
            if key not in ALWAYS and value == _tidy(DEFAULTS.get(key)):
                continue
            if key == "name":
                value = str(value).strip()[:MAX_SPAWNER_NAME]
                if not value:
                    continue
            spawner[key] = value
        spawners.append(spawner)
    out["spawners"] = spawners
    effects = clean_effects(data.get("effects"))   # (19d)
    if effects:
        out["effects"] = effects
    return out


EFFECT_KEYS = {"shake": ("strength", "time"), "flash": ("color", "time"), "effect": ("effect", "x", "y")}
EFFECT_DEFAULTS = {"strength": 6, "time": None, "color": "white", "x": 0.5, "y": 0.5}


def clean_effects(raw):
    """(19d) A pattern's effects to save: in time order, only what each kind uses."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("do") not in EFFECT_KEYS or not isinstance(item.get("at"), (int, float)):
            continue
        event = {"at": _tidy(float(item["at"])), "do": item["do"]}
        for key in EFFECT_KEYS[item["do"]]:
            if key in item and item[key] is not None and (key == "effect" or _tidy(item[key]) != EFFECT_DEFAULTS.get(key)):
                event[key] = _tidy(item[key])
        out.append(event)
    out.sort(key=lambda e: e["at"])
    return out


def _tidy(value):
    """Whole numbers as ints, the rest rounded: 150.0 -> 150, 0.30000000004 -> 0.3."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        value = round(value, 3)
        return int(value) if value == int(value) else value
    if isinstance(value, (list, tuple)):
        return [_tidy(v) for v in value]
    return value


def save_pattern(place, pattern_id, data, old_id=None):
    """Write <id>.json in a place (replacing it), and remove the old file after a rename.
    Returns the path; raises OSError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.folder.mkdir(parents=True, exist_ok=True)
    target = place.folder / f"{pattern_id}.json"
    _write_json(target, clean(data, images=place.is_world))
    if old_id and old_id != pattern_id:
        old = place.folder / f"{old_id}.json"
        if old.is_file():
            old.unlink()
        drop_draft(place, old_id)
    drop_draft(place, pattern_id)
    return target


def _write_json(target, data):
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    os.replace(temp, target)


def duplicate(place, entry):
    """A copy of a pattern with a free name: in the same place, or in yours when the place is
    read-only. Returns (place it went to, new id, note)."""
    target = yours() if place.read_only else place
    data = copy.deepcopy(entry.data)
    name = free_name(f"{entry.name} copy", target)
    data["name"] = name
    pattern_id = check_name(name, target)[0]
    note = ""
    if not target.is_world and _uses_images(data):
        note = "Bullet images only work in a world's patterns, so the copy uses circles."
    save_pattern(target, pattern_id, data)
    return target, pattern_id, note


def rename(place, entry, name):
    """Give a pattern a new name (and file name). Returns (new id, note); raises ValueError
    with the reason when the name can't be used. Your characters attacking with one of your
    own patterns follow it to its new name."""
    pattern_id, error, note = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = name.strip()
    save_pattern(place, pattern_id, data, old_id=entry.id)
    if not place.is_world and pattern_id != entry.id:
        characters, _problems = list_characters()
        for character in characters:
            if OWN + entry.id in character.attacks:
                character.attacks = [OWN + pattern_id if a == OWN + entry.id else a for a in character.attacks]
                save_character(character)
                note = (note + " " if note else "") + f"{character.name}'s attacks follow it."
    return pattern_id, note


def delete(place, entry):
    """Delete a pattern, its draft, and take it off the characters that attack with it."""
    entry.path.unlink(missing_ok=True)
    drop_draft(place, entry.id)
    if not place.is_world:
        characters, _problems = list_characters()
        for character in characters:
            if OWN + entry.id in character.attacks:
                character.attacks = [a for a in character.attacks if a != OWN + entry.id]
                save_character(character)


def users(place, pattern_id):
    """Who uses a pattern, in words: characters (your own patterns) or the world's enemies."""
    out: list = []
    if not place.is_world:
        characters, _problems = list_characters()
        for character in characters:
            if OWN + pattern_id in character.attacks:
                left = [a for a in character.attacks if a != OWN + pattern_id]
                out.append(f"{character.name} uses this as an attack" +
                           ("." if left else f"; without it, {character.name} goes back to the default attacks."))
        return out
    path: Path
    for path in sorted((place.world_root / "enemies").glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        attacks = data.get("attacks") if isinstance(data, dict) else None
        if not isinstance(attacks, list):
            continue
        names = [a if isinstance(a, str) else a.get("pattern") if isinstance(a, dict) else None for a in attacks]
        if pattern_id in names:
            who: Any = data.get("name") if isinstance(data.get("name"), str) else path.stem.replace("_", " ").title()
            out.append(f"The {who.lower() if who.istitle() else who} attacks with this (enemies/{path.name}).")
    return out


def _uses_images(data):
    return any(isinstance(s, dict) and s.get("image") for s in data.get("spawners") or [])


# --- Export and import ---

def export_pattern(place, entry, folder=EXPORTS_DIR):
    """UserData/exports/<id>.json, or <id>.zip with the bullet images a world's pattern uses.
    Returns the path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    data = clean(entry.data, images=place.is_world)
    images = sorted({s["image"] for s in data["spawners"] if s.get("image")}) if place.is_world else []
    if not images:
        target = folder / f"{entry.id}.json"
        _write_json(target, data)
        return target
    target = folder / f"{entry.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("pattern"))   # (17b: what it is)
        archive.writestr(f"{entry.id}.json", json.dumps(data, indent=4) + "\n")
        for name in images:
            path = place.images / f"{name}.png"
            if path.is_file():
                archive.write(path, f"bullets/{name}.png")
    os.replace(temp, target)
    return target


@dataclass
class PendingPattern:
    """A pattern that has been checked, waiting for commit() (or nothing, to cancel)."""
    place: Place
    id: str
    data: dict
    images: dict = field(default_factory=dict)   # name -> PNG bytes (for a world)
    existing: Entry | None = None                       # one of yours with the same id
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.data.get("name") or self.id

    def commit(self, keep_both=False):
        """Save it: replacing the one with the same name, or (keep_both) under a free name.
        Returns its id."""
        data: Any = copy.deepcopy(self.data)
        pattern_id = self.id
        if keep_both or (self.existing is None and check_name(self.name, self.place)[1]):
            data["name"] = free_name(self.name, self.place)
            pattern_id = check_name(data["name"], self.place)[0]
        if self.images:
            folder: Any = self.place.images
            folder.mkdir(parents=True, exist_ok=True)
            replacing = self.existing is not None and not keep_both
            renamed = {}
            for name, blob in self.images.items():
                final, n = name, 2   # a different image already called that: a new name, unless replacing
                while (not replacing and (folder / f"{final}.png").is_file()
                       and (folder / f"{final}.png").read_bytes() != blob):
                    final, n = f"{name}_{n}", n + 1
                (folder / f"{final}.png").write_bytes(blob)
                renamed[name] = final
            for spawner in data.get("spawners") or []:
                if isinstance(spawner, dict) and spawner.get("image") in renamed:
                    spawner["image"] = renamed[spawner["image"]]
        save_pattern(self.place, pattern_id, data)
        return pattern_id


def prepare_pattern_import(source, place):
    """Check a pattern's .json (or a .zip with its images) for importing into `place`.
    Returns a PendingPattern; raises PatternImportError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        place = yours()
    suffix = source.suffix.lower()
    if source.is_dir() or suffix not in (".json", ".zip"):
        raise PatternImportError("Patterns are imported from a .json file (or a .zip with its images).")
    images = {}
    if suffix == ".json":
        try:
            if source.stat().st_size > MAX_FILE_BYTES:
                raise PatternImportError(f"That file is too large for a pattern (over {MAX_FILE_BYTES >> 10} KB).")
            raw = source.read_bytes()
        except OSError as err:
            raise PatternImportError(f"Couldn't read it ({err}).") from None
        stem = source.stem
    else:
        stem, raw, images = _read_zip(source)
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise PatternImportError(f"It isn't a pattern file (the JSON is broken: {err}).") from None
    if not isinstance(data, dict) or not isinstance(data.get("spawners"), list):
        raise PatternImportError("It isn't a pattern file (no \"spawners\" in it).")
    version = data.get("version", 1)
    if type(version) is int and version > FORMAT_VERSION:
        raise PatternImportError(f"{NEWER_VERSION}.")
    notes: list = []
    if not place.is_world and _uses_images(data):
        for spawner in data["spawners"]:
            if isinstance(spawner, dict):
                spawner.pop("image", None)
        notes.append("Bullet images only work in a world's patterns, so it uses circles here.")
        images = {}
    elif place.is_world:
        wanted = {s.get("image") for s in data["spawners"] if isinstance(s, dict) and s.get("image")}
        images = {name: blob for name, blob in images.items() if name in wanted}
        missing: Any = [n for n in wanted if n not in images and not (place.images / f"{n}.png").is_file()]
        for spawner in data["spawners"]:
            if isinstance(spawner, dict) and spawner.get("image") in missing:
                spawner.pop("image")
        if missing:
            notes.append(f"Image{'s' if len(missing) > 1 else ''} {', '.join(sorted(missing))} wasn't in the "
                         "file, so those bullets are circles.")
    problems = []
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        data["name"] = stem.replace("_", " ").title()[:MAX_NAME]
    with tempfile.TemporaryDirectory() as folder:   # the images it will have, for the check
        if place.is_world:
            for spawner in data["spawners"]:
                name = spawner.get("image") if isinstance(spawner, dict) else None
                if isinstance(name, str) and _ID.fullmatch(name):
                    Path(folder, f"{name}.png").write_bytes(b"")
        pattern = parse_pattern("import", data, problems, "it", folder if place.is_world else None)
    if pattern is None:
        raise PatternImportError("It can't be used: " + "; ".join(p.replace("it: ", "", 1) for p in problems[:2]))
    notes += [p.replace("it: ", "", 1) for p in problems[:3]]
    data["name"] = data["name"].strip()[:MAX_NAME]
    pattern_id, error, note = check_name(data["name"], place)
    existing: Any = None
    if error:
        existing = next((e for e in list_patterns(place) if e.id == slug(data["name"])), None)
        pattern_id = slug(data["name"])
        if existing is None:   # one of the game's names: it gets a free one when saved
            notes.append(error.replace(" Pick another name.", ", so this one gets another name."))
    elif note:
        notes.append(note)
    return PendingPattern(place, pattern_id, data, images, existing, notes)


def _read_zip(source):
    """(stem, json bytes, {image name: png bytes}) from a pattern's .zip, refusing anything
    unsafe the way world imports do."""
    archive = open_zip(source)
    with archive:
        found, images, total = [], {}, 0
        for member, name, parts, suffix in safe_members(archive):
            if suffix == ".json":
                found.append(member)
            elif suffix == ".png" and len(parts) >= 2 and parts[-2] == "bullets":
                stem = PurePosixPath(name).stem
                if not _ID.fullmatch(stem):
                    raise PatternImportError(f"'{name}': image names can only use letters, numbers, - and _.")
                blob = _read_member(archive, member, MAX_IMAGE_BYTES)
                total += len(blob)
                if total > MAX_ZIP_BYTES:
                    raise PatternImportError(f"The images are too large together (over {MAX_ZIP_BYTES >> 20} MB).")
                if not blob.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise PatternImportError(f"'{name}' isn't a PNG image.")
                images[stem] = blob
            elif suffix not in (".txt", ".md", ".png"):
                raise PatternImportError(f"A pattern's .zip can only hold its .json and bullets/ images, not '{name}'.")
        if len(found) != 1:
            raise PatternImportError("The .zip must hold exactly one pattern (.json file)." if found
                                     else "There's no pattern (.json file) in that .zip.")
        raw = _read_member(archive, found[0], MAX_FILE_BYTES)
        return PurePosixPath(found[0].filename).stem, raw, images


def open_zip(source, error=PatternImportError):
    try:
        return zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError) as err:
        raise error(f"That .zip file is damaged ({err}).") from None


def safe_members(archive, error=PatternImportError, max_files=MAX_ZIP_FILES):
    """(member, name, parts, suffix) for each file in a .zip, refusing anything unsafe the
    way world imports do (paths outside its folder, links, passwords, too many files) and
    skipping clutter (hidden files, __MACOSX). Also used for enemies (enemylib.py)."""
    members = [m for m in archive.infolist() if not m.is_dir()]
    if len(members) > max_files:
        raise error(f"Too many files in the .zip (the most is {max_files}).")
    for member in members:
        name = member.filename.replace("\\", "/")
        parts = [p for p in name.split("/") if p not in ("", ".")]
        if name.startswith("/") or (len(name) > 1 and name[1] == ":") or ".." in parts:
            raise error(f"'{name}' in the .zip tries to write outside its folder. "
                        "This file isn't safe to import.")
        if any(p.startswith(".") or p.lower() in ("__macosx", "thumbs.db", "desktop.ini") for p in parts):
            continue
        if member.flag_bits & 0x1:
            raise error("The .zip is password-protected. Zip it without a password.")
        if stat.S_ISLNK(member.external_attr >> 16):
            raise error(f"'{name}' in the .zip is a link, which isn't allowed.")
        yield member, name, parts, PurePosixPath(name).suffix.lower()


def _read_member(archive, member, limit, error=PatternImportError):
    """A file's bytes, counting what really comes out (a .zip can lie about sizes)."""
    out = bytearray()
    try:
        with archive.open(member) as f:
            while chunk := f.read(64 * 1024):
                out += chunk
                if len(out) > limit:
                    raise error(f"'{member.filename}' is too large (over {limit >> 10} KB).")
    except (OSError, zipfile.BadZipFile, EOFError) as err:
        raise error(f"Couldn't read '{member.filename}' ({err}).") from None
    return bytes(out)


read_member = _read_member


# --- Drafts (unsaved work, in case the game closes) ---

def _draft_path(place, pattern_id):
    key = place.key.replace(":", "-")
    return DRAFTS_DIR / f"{key}__{pattern_id or '.new'}.json"


def save_draft(place, pattern_id, data):
    """Keep unsaved work. pattern_id None: a pattern that hasn't been saved yet."""
    try:
        DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
        _write_json(_draft_path(place, pattern_id), {"saved": time.time(), "pattern": data})
    except OSError as err:
        print(f"[patterns] couldn't keep a draft: {err}")


def load_draft(place, pattern_id):
    """(data, when) of a draft newer than the saved file, or None."""
    path = _draft_path(place, pattern_id)
    try:
        draft = json.loads(path.read_text(encoding="utf-8"))
        data, when = draft["pattern"], float(draft["saved"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    saved: Any = place.folder / f"{pattern_id}.json" if pattern_id else None
    if not isinstance(data, dict) or (saved is not None and saved.is_file() and saved.stat().st_mtime >= when):
        return None
    return data, when


def drop_draft(place, pattern_id):
    try:
        _draft_path(place, pattern_id).unlink(missing_ok=True)
    except OSError:
        pass


# --- How an attack plays (the editor's numbers and fairness warnings) ---

@dataclass
class Report:
    peak: int = 0                 # most bullets at once (strength 1)
    peak_time: float = 0.0
    still_hits: int = 0           # a heart that never moves from the middle: times hit
    warnings: list = field(default_factory=list)   # (spawner index or None, text)
    problems: list = field(default_factory=list)   # what's wrong in the file


def analyse(data, place=None, seed=1):
    """Play the attack at strength 1 with a heart that stays in the middle, and look for
    what makes it unfair. Warnings never stop you saving."""
    report = Report()
    problems = []
    images = place.images if place is not None and place.is_world else None
    pattern = parse_pattern("editing", data, problems, "pattern", images)
    report.problems = [p.replace("pattern: ", "", 1).replace("pattern ", "", 1) for p in problems]
    if pattern is None:
        return report
    for i, s in enumerate(pattern.spawners):
        report.warnings += [(i, text) for text in spawner_warnings(s, pattern)]
    wave = Wave([(pattern, 1.0, None)], seed=seed, center=CENTER)
    full_at = None
    next_look = 0.25
    while not wave.done:
        hits, _grazes = wave.run_to(wave.time + STEP)
        report.still_hits += len(hits)
        if len(wave.bullets) > report.peak:
            report.peak, report.peak_time = len(wave.bullets), wave.time
        if wave.time >= next_look:
            next_look += 0.25
            if full_at is None and _covered(wave) >= FULL_BOX:
                full_at = wave.time
    if full_at is not None:
        report.warnings.append((None, f"At {full_at:.1f} s the box is mostly full: almost nowhere is safe."))
    if report.peak >= MAX_BULLETS:
        report.warnings.append((None, f"It reaches the {MAX_BULLETS}-bullet limit: any more are left out."))
    elif report.peak >= CROWDED:
        report.warnings.append((None, f"Up to {report.peak} bullets at once: close to the {MAX_BULLETS} limit "
                                "(any more are left out)."))
    return report


def spawner_warnings(s, pattern):
    """What looks unfair (or surprising) about one spawner, without playing it."""
    out = []
    size = s.size[1] if isinstance(s.size, tuple) else s.size
    hit = size * HIT_SCALE + SOUL_RADIUS
    speed = s.speed[1] if isinstance(s.speed, tuple) else s.speed
    if speed > FAST:
        out.append(f"Very fast bullets ({speed:g} a second) are hard to react to.")
    passable = s.kind != "normal"   # blue: stand still to pass; orange: keep moving through
    if not passable and s.origin == "soul" and s.count > 1 and not s.gap and 2 * math.pi * s.radius / s.count < 2 * hit + 6:
        out.append("A full ring with no way through: give it a gap.")
    if (not passable and s.origin in ("top", "bottom", "left", "right", "edges") and s.line and s.count > 1
            and not s.gap):
        span: Any = pattern.box[0] if s.origin in ("top", "bottom") else pattern.box[1]
        if s.origin == "edges":
            span = min(pattern.box)
        if span / s.count - 2 * size * HIT_SCALE < 2 * SOUL_RADIUS + 4:
            out.append("A wall with no way through: give it a gap or fewer bullets.")
    if s.origin == "soul" and s.radius < 40 + size:
        out.append("Bullets appear right next to the heart, with no time to react.")
    if s.origin == "random" and s.away < 24 + size:
        out.append("Bullets can appear right on the heart: raise \"Keep away\".")
    if s.kind == "normal" and s.image is None:
        for name, other in (("blue", BLUE), ("orange", ORANGE)):
            if math.dist(s.color, other) < 90:
                out.append(f"Normal bullets coloured like {name} ones: players may think they're safe "
                           "(as an attack in battles between players, they're shown white).")
    until = s.until if s.until is not None else pattern.duration - LATE
    if s.every and until > pattern.duration - LATE + 1e-6:
        out.append(f"It shoots in the last {LATE:g} seconds: in a battle those bullets end with the attack "
                   "almost at once.")
    if s.until is not None and s.until < s.start:
        out.append("It stops before it starts, so it never shoots.")
    if s.start >= pattern.duration:
        out.append("It starts after the attack has ended, so it never shoots.")
    state = getattr(pattern, "state", "red")   # (19a)
    makes = getattr(s, "makes", "bullet")
    if makes == "platform" and state != "blue":
        out.append("Platforms only count when the SOUL is blue (the pattern's SOUL setting).")
    if makes == "platform" and s.platform == "yellow" and s.on_from is None \
            and not any(getattr(o, "makes", "bullet") == "switch" for o in pattern.spawners):
        out.append("This yellow platform is never on: give it a time to be on, or add a switch.")
    if makes == "switch" and not any(getattr(o, "makes", "bullet") == "platform" and o.platform == "yellow"
                                     for o in pattern.spawners):
        out.append("A switch turns yellow platforms on and off, and this pattern has none.")
    if makes == "bullet" and getattr(s, "hp", 0) and state != "yellow":
        out.append("Bullets that break only matter when the SOUL is yellow (it shoots).")
    return out


def _covered(wave):
    """How much of the box the heart can't be in right now without being hit (0 to 1)."""
    left, top, width, height = wave.box
    cell = 8
    x0, y0 = left + 8, top + 8
    cols, rows = max(1, int((width - 16) // cell)), max(1, int((height - 16) // cell))
    hurt = set()
    for b in wave.bullets:
        reach = b.r * HIT_SCALE + SOUL_RADIUS
        c0, c1 = int((b.x - reach - x0) // cell), int((b.x + reach - x0) // cell)
        r0, r1 = int((b.y - reach - y0) // cell), int((b.y + reach - y0) // cell)
        for c in range(max(c0, 0), min(c1, cols - 1) + 1):
            cx = x0 + (c + 0.5) * cell
            for r in range(max(r0, 0), min(r1, rows - 1) + 1):
                if math.hypot(cx - b.x, y0 + (r + 0.5) * cell - b.y) <= reach:
                    hurt.add((c, r))
    return len(hurt) / (cols * rows)


def color_value(name_or_hex):
    """A colour as (r, g, b), from a name or "#rrggbb" (white if it's neither)."""
    if isinstance(name_or_hex, str):
        if name_or_hex.lower() in COLORS:
            return COLORS[name_or_hex.lower()]
        if re.fullmatch(r"#[0-9a-fA-F]{6}", name_or_hex):
            return tuple(int(name_or_hex[i:i + 2], 16) for i in (1, 3, 5))
    return COLORS["white"]
