"""What the editors for a world's files share (step 16b): enemylib.py (enemies/) and
battlelib.py (battles/), and the ones to come (rooms, shops).

    places("battles")                 your worlds (UserData/worlds), then the built-in ones
    slug("Two slimes") -> "two_slimes"
    check_name(name, place, editing, noun="battle", names=...) -> (id, error)
    free_name(name, place, check)     "name", or "name 2"...
    write_json(path, data);  read_json(path)
    drafts = Drafts("battles", "battle");  drafts.save(place, id, data) / load / drop
    stem, raw, files = read_zip(path, error, noun="battle")    a .zip, checked
    keep, renamed, notes = fit_files(place, files)             incoming files into a world
    bundle_enemy(root, data)          what an enemy needs from its world, for a .zip

A world's files belong to it: <world>/<folder>/<id>.json. Only your own worlds can be
changed; the built-in ones are read-only. An id (file name) comes from the name: "Two
slimes" is two_slimes.json. Drafts are kept in UserData/drafts/<folder>/, outside the
world, so they don't change its fingerprint.

Exported .zip files hold the thing's .json at the top, and what it needs in folders named
as in a world: sprites/ (a look's .png and .json), patterns/, bullets/, sounds/, voices/,
backgrounds/, enemies/ and (20c) faces/. Importing checks everything the way world imports do
(patternlib.safe_members). A file already in the world under the same name but with
different contents comes in under a new name ("slime_2"), and whatever uses it is changed
to match; a look's .json and .png count as one. Music isn't included (tracks are big).
"""
import json
import os
import re
import time
from pathlib import PurePosixPath
from typing import Any

from battle import MAX_FILE_BYTES
from paths import ASSETS_DIR, USER_DIR
from patternlib import Place, open_zip, read_member, safe_members
from patternlib import places as pattern_places

SOUND_SUFFIXES = (".wav", ".ogg")
MUSIC_SUFFIXES = (".ogg", ".wav", ".mp3")
MAX_ZIP_FILES = 120
MAX_PART_BYTES = 2 * 1024 * 1024       # one image or sound in an imported .zip
MAX_BACKGROUND_BYTES = 8 * 1024 * 1024
MAX_ZIP_BYTES = 48 * 1024 * 1024
FOLDERS = {"sprites": (".png", ".json"), "patterns": (".json",), "bullets": (".png",),
           "sounds": SOUND_SUFFIXES, "voices": SOUND_SUFFIXES, "backgrounds": (".png",), "enemies": (".json",),
           "transitions": (".png",),   # (19c: a transition's pictures)
           "faces": (".png",)}         # (20c: a companion's)
_SLUG = re.compile(r"[^a-z0-9]+")
ID_SHAPE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def is_yes(value):
    """Exactly true in a file: a 1 or "true" isn't."""
    return isinstance(value, bool) and value


def places(folder):
    """Your worlds (UserData/worlds), then the built-in ones (read-only). Each place's
    folder is the world's <folder>/; its key is the same as the world's pattern place."""
    out = []
    for place in pattern_places():
        if place.is_world:
            out.append(Place(place.key, place.name, place.world_root / folder, images=place.world_root / "sprites",
                             world_root=place.world_root, read_only=place.read_only))
    out.sort(key=lambda p: p.read_only)
    return out


def pattern_place(place):
    """The pattern place for the same world (for the pattern editor)."""
    return next((p for p in pattern_places() if p.key == place.key), None)


# --- Names ---

def slug(name, default="thing", limit=30):
    return _SLUG.sub("_", name.lower()).strip("_")[:limit] or default


def check_name(name, place, editing=None, noun="enemy", names=None, limit=30):
    """(id, error) for naming something in a world. names(place) -> {id: name} of what's
    there, for the message. error: why the name can't be used."""
    name = " ".join(name.split())
    if not name:
        return None, f"Give the {noun} a name."
    if len(name) > limit:
        return None, f"Names can be up to {limit} letters."
    thing_id = slug(name, noun, limit)
    if thing_id != editing and (place.folder / f"{thing_id}.json").is_file():
        taken = (names(place) if names else {}).get(thing_id, thing_id)
        return None, f"{taken} already has that name (or one too like it). Pick another."
    return thing_id, ""


def free_name(name, place, check, default="New", limit=30):
    """`name`, or "name 2", "name 3"... whichever check(name, place) allows."""
    base = " ".join(name.split())[:limit] or default
    candidate, n = base, 2
    while check(candidate, place)[1] and n < 1000:
        suffix = f" {n}"
        candidate, n = base[:limit - len(suffix)].rstrip() + suffix, n + 1
    return candidate


# --- Files ---

def write_json(target, data):
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    os.replace(temp, target)


def read_json(path, limit=4 * 1024 * 1024):
    try:
        if path.stat().st_size > limit:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def audio_names(world_folder, game_folder, suffixes):
    """[(name, the world's?)] of the sounds (or tracks) a world can use: its own first."""
    found: dict = {}
    for folder, world in ((world_folder, True), (game_folder, False)):
        if folder.is_dir():
            path: Any
            for path in sorted(folder.iterdir()):
                if path.suffix.lower() in suffixes and ID_SHAPE.fullmatch(path.stem) and path.stem not in found:
                    found[path.stem] = world
    return sorted(found.items(), key=lambda kv: (not kv[1], kv[0]))


def has_music(root, name):
    return any((folder / f"{name}{s}").is_file() for folder in (root / "music", ASSETS_DIR / "Audio" / "Music")
               for s in MUSIC_SUFFIXES)


class Drafts:
    """Unsaved work, kept in UserData/drafts/<folder>/ (outside the world)."""

    def __init__(self, folder, key):
        self.folder = USER_DIR / "drafts" / folder
        self.key = key          # the JSON key the data is kept under

    def path(self, place, thing_id):
        return self.folder / f"{place.key.replace(':', '-')}__{thing_id or '.new'}.json"

    def save(self, place, thing_id, data):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            write_json(self.path(place, thing_id), {"saved": time.time(), self.key: data})
        except OSError as err:
            print(f"[{self.folder.name}] couldn't keep a draft: {err}")

    def load(self, place, thing_id):
        """(data, when) of a draft newer than the saved file, or None."""
        try:
            draft = json.loads(self.path(place, thing_id).read_text(encoding="utf-8"))
            data, when = draft[self.key], float(draft["saved"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        saved: Any = place.folder / f"{thing_id}.json" if thing_id else None
        if not isinstance(data, dict) or (saved is not None and saved.is_file() and saved.stat().st_mtime >= when):
            return None
        return data, when

    def drop(self, place, thing_id):
        try:
            self.path(place, thing_id).unlink(missing_ok=True)
        except OSError:
            pass


# --- What an enemy needs from its world (for a .zip) ---

def bundle_enemy(root, data, files=None):
    """{path in the .zip: bytes}: an enemy's look, the world's patterns it uses (with their
    bullet images) and its sounds."""
    files = {} if files is None else files
    sprite = data.get("sprite") if isinstance(data.get("sprite"), str) else None
    if sprite:
        bundle_look(root, sprite, files)
    for attack in data.get("attacks") or []:
        name = attack if isinstance(attack, str) else attack.get("pattern") if isinstance(attack, dict) else None
        path: Any = root / "patterns" / f"{name}.json" if isinstance(name, str) and ID_SHAPE.fullmatch(name) else None
        if path is not None and path.is_file():
            files[f"patterns/{name}.json"] = path.read_bytes()
            for spawner in (read_json(path) or {}).get("spawners") or []:
                image = spawner.get("image") if isinstance(spawner, dict) else None
                if isinstance(image, str) and ID_SHAPE.fullmatch(image) and (root / "bullets" / f"{image}.png").is_file():
                    files[f"bullets/{image}.png"] = (root / "bullets" / f"{image}.png").read_bytes()
    sounds = data.get("sounds") if isinstance(data.get("sounds"), dict) else {}
    for key, name in sounds.items():
        folder = "voices" if key == "voice" else "sounds"
        for suffix in SOUND_SUFFIXES:
            path = root / folder / f"{name}{suffix}" if isinstance(name, str) and ID_SHAPE.fullmatch(name) else None
            if path is not None and path.is_file():
                files[f"{folder}/{name}{suffix}"] = path.read_bytes()
                break
    return files


def bundle_look(root, sprite, files):
    """A world's look (sprites/<name>.json and its .png, or a plain .png), under its own name."""
    if not (isinstance(sprite, str) and ID_SHAPE.fullmatch(sprite)):
        return
    sheet = root / "sprites" / f"{sprite}.json"
    if sheet.is_file():
        data = read_json(sheet) or {}
        image = data.get("image", f"{sprite}.png")
        if isinstance(image, str) and "/" not in image and (root / "sprites" / image).is_file():
            files[f"sprites/{sprite}.png"] = (root / "sprites" / image).read_bytes()
            if "image" in data:   # (it goes under the look's own name)
                data.pop("image")
                files[f"sprites/{sprite}.json"] = (json.dumps(data, indent=4) + "\n").encode()
        files.setdefault(f"sprites/{sprite}.json", sheet.read_bytes())
    elif (root / "sprites" / f"{sprite}.png").is_file():
        files[f"sprites/{sprite}.png"] = (root / "sprites" / f"{sprite}.png").read_bytes()


# --- Importing ---

def read_zip(source, error, noun, folders=None):
    """(stem, the top .json's bytes, {path in the world: bytes}) from a .zip, refusing
    anything unsafe the way world imports do. folders: which of FOLDERS it may hold."""
    folders = folders or tuple(FOLDERS)
    archive = open_zip(source, error)
    with archive:
        found, files, total = [], {}, 0
        for member, name, parts, suffix in safe_members(archive, error, MAX_ZIP_FILES):
            if len(parts) == 1 and suffix == ".json":
                found.append(member)
                continue
            if suffix in (".txt", ".md"):
                continue
            if len(parts) != 2 or parts[0] not in folders or suffix not in FOLDERS[parts[0]]:
                listed = ", ".join(f + "/" for f in folders[:-1]) + " and " + folders[-1] + "/"
                raise error(f"A{'n' if noun[0] in 'aeiou' else ''} {noun}'s .zip can only hold its .json, and "
                            f"{listed} files, not '{name}'.")
            stem = PurePosixPath(name).stem
            if not ID_SHAPE.fullmatch(stem):
                raise error(f"'{name}': file names can only use letters, numbers, - and _.")
            limit = MAX_FILE_BYTES if suffix == ".json" else \
                MAX_BACKGROUND_BYTES if parts[0] == "backgrounds" else MAX_PART_BYTES
            blob = read_member(archive, member, limit, error)
            total += len(blob)
            if total > MAX_ZIP_BYTES:
                raise error(f"What's in the .zip is too large together (over {MAX_ZIP_BYTES >> 20} MB).")
            if suffix == ".png" and not blob.startswith(b"\x89PNG\r\n\x1a\n"):
                raise error(f"'{name}' isn't a PNG image.")
            if suffix == ".json":
                try:
                    if not isinstance(json.loads(blob), dict):
                        raise ValueError("not an object")
                except ValueError:
                    raise error(f"'{name}' isn't a JSON file the game can read.") from None
            files[f"{parts[0]}/{parts[1]}"] = blob
        if len(found) != 1:
            raise error(f"The .zip must hold exactly one {noun} (one .json file outside the folders)."
                        if found else f"There's no {noun} (.json file) in that .zip.")
        raw = read_member(archive, found[0], MAX_FILE_BYTES, error)
        return PurePosixPath(found[0].filename).stem, raw, files


def fit_files(place, files):
    """Fit incoming files into a world: (keep, renamed, notes). keep: {path: bytes} to write
    (only what's new or different); renamed: {(folder, name): new name} where something
    different already had the name. Enemies that come along are fitted last, once the
    files they use have their final names."""
    root = place.world_root
    keep, renamed = {}, {}
    _fit(root, {k: v for k, v in files.items() if not k.startswith("enemies/")}, keep, renamed)
    enemies = {}
    for rel, blob in files.items():
        if rel.startswith("enemies/"):
            data = json.loads(blob)
            rename_enemy_refs(data, renamed)
            enemies[rel] = (json.dumps(data, indent=4) + "\n").encode()
    rename_pattern_images(keep, renamed)
    _fit(root, enemies, keep, renamed)
    notes = [f"{folder}/{old} was already in {place.name} (a different one), so it came in as {new}."
             for (folder, old), new in sorted(renamed.items())]
    return keep, renamed, notes


def _fit(root, files, keep, renamed):
    units = {}   # (folder, name) -> {suffix: bytes}: a look's .json and .png go together
    for rel, blob in files.items():
        folder, name = rel.split("/", 1)
        stem, suffix = os.path.splitext(name)
        units.setdefault((folder, stem), {})[suffix] = blob
    for (folder, name), parts in sorted(units.items()):
        parts = {sfx: _own_image(folder, sfx, blob, parts) for sfx, blob in parts.items()}
        final, n, same = name, 2, False
        while any((root / folder / f"{final}{sfx}").exists() for sfx in FOLDERS[folder]):
            same = all((root / folder / f"{final}{sfx}").is_file()
                       and _same(root / folder / f"{final}{sfx}", blob) for sfx, blob in parts.items())
            if same:
                break   # (already there, the same: from an earlier import, perhaps under a new name)
            final, n = f"{name}_{n}", n + 1
        if final != name:
            renamed[(folder, name)] = final
        if not same:
            for sfx, blob in parts.items():
                keep[f"{folder}/{final}{sfx}"] = blob


def _same(path, blob):
    data = path.read_bytes()
    if data == blob:
        return True
    if path.suffix == ".json":   # (the same JSON, written differently: line endings, spacing)
        try:
            return json.loads(data) == json.loads(blob)
        except ValueError:
            return False
    return False


def _own_image(folder, sfx, blob, parts):
    """A look's .json that comes with its .png uses it under the look's own name."""
    if folder == "sprites" and sfx == ".json" and ".png" in parts:
        sheet = json.loads(blob)
        if "image" in sheet:
            sheet.pop("image")
            return (json.dumps(sheet, indent=4) + "\n").encode()
    return blob


def rename_enemy_refs(data, renamed):
    """Point an enemy at files that came in under new names."""
    if ("sprites", data.get("sprite")) in renamed:
        data["sprite"] = renamed[("sprites", data["sprite"])]
    for i, attack in enumerate(data.get("attacks") or []):
        name = attack if isinstance(attack, str) else attack.get("pattern") if isinstance(attack, dict) else None
        if ("patterns", name) in renamed:
            new = renamed[("patterns", name)]
            data["attacks"][i] = new if isinstance(attack, str) else dict(attack, pattern=new)
    sounds = data.get("sounds") if isinstance(data.get("sounds"), dict) else {}
    for key, name in list(sounds.items()):
        folder = "voices" if key == "voice" else "sounds"
        if (folder, name) in renamed:
            sounds[key] = renamed[(folder, name)]


def rename_pattern_images(files, renamed):
    """Point the patterns that come along at bullet images that came in under new names."""
    images = {old: new for (folder, old), new in renamed.items() if folder == "bullets"}
    if not images:
        return
    for rel in list(files):
        if rel.startswith("patterns/"):
            pattern = json.loads(files[rel])
            for spawner in pattern.get("spawners") or []:
                if isinstance(spawner, dict) and spawner.get("image") in images:
                    spawner["image"] = images[spawner["image"]]
            files[rel] = (json.dumps(pattern, indent=4) + "\n").encode()


def starts_battle(value, test, depth=0):
    """Whether a script (any JSON) has a {"do": "battle", ...} step that test(step) accepts."""
    if depth > 40:
        return False
    if isinstance(value, dict):
        if value.get("do") == "battle" and test(value):
            return True
        return any(starts_battle(v, test, depth + 1) for v in value.values())
    if isinstance(value, list):
        return any(starts_battle(v, test, depth + 1) for v in value)
    return False


def scripts_using(root: Any, test, words="starts it"):
    """In words, the scripts in a world (dialogue/, scripts/) with a battle step test() accepts."""
    out: list = []
    folder: Any
    for folder in ("dialogue", "scripts"):
        path: Any
        for path in sorted((root / folder).glob("*.json")):
            data = read_json(path)
            if not isinstance(data, dict):
                continue
            for script, steps in data.items():
                if starts_battle(steps, test):
                    out.append(f"The script '{script}' {words} ({folder}/{path.name}).")
    return out
