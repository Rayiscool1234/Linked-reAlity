"""(20c) Companions made in the game: where they're kept, and everything Create > Companions and its
editor (companioneditor.py) do with the files. companions.py has the format.

    for place in places():            # Yours, then your worlds, then the built-in ones
        entries = list_companions(place)
    save_companion(place, cid, data); duplicate; rename; delete; users
    export_companion(place, entry);  prepare_companion_import(path, place).commit(keep_both)
    choices(place)                    # the looks, faces, voices, items and rooms one can use
    from_character(place, character)  # one that looks and sounds like a character of yours
    set_allowed(place, on)            # whether players' own may come into a world
    own, files, problems = load_own()   # yours, ready to come along: see below

A world's are in <world>/companions/<id>.json and use its sprites/, faces/ and voices/. Yours
are the same: UserData/companions/ is laid out like a world, with companions/, sprites/,
faces/ and voices/ in it, so one can be exported from either and imported into the other
(what only a world's story can use is left out on the way to yours).

A companion's file keeps its name when the companion gets another one: scripts, placed things
and players' progress know it by that.

In the game, yours go by "@<id>", and what they wear by its fingerprint, for others and for you
("~<fingerprint>"): load_own() makes them so, and says which file each fingerprint is.
"""
import copy
import hashlib
import json
import os
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pygame

import importer
import patternlib
import placelib
import worldfiles as wf
from abilities import KINDS, clean_elements
from assets import LOOK, PORTRAITS, VOICE, character_look, character_portraits, character_voice, look_fingerprint, voice_fingerprint
from battle import SPELLS
from characters import EXPORTS_DIR
from companions import FOLDER, MAX_COMMENT, MAX_COMMENTS, MAX_FILE_BYTES, MAX_FILES, MAX_NAME, MAX_OWN_COMMENTS, \
    MAX_OWN_TALKS, MAX_TALKS, OWN, read_attacks, read_companion
from items import ItemBook
from patternlib import Place
from patterns import PatternBook
from paths import FACES_DIR, OBJECTS_DIR, SPRITES_DIR, USER_DIR, VOICES_DIR
from portraits import PortraitSet, load_portraits
from sharing import LIMITS, look_size, size_text
from sprites import SpriteError, load_sheet
from worlds import set_own_companions

OWN_ROOT = USER_DIR / "companions"
FACES_CACHE = USER_DIR / "cache" / "companion_faces"
YOURS = "yours"
DRAFTS = wf.Drafts("companions", "companion")
ZIP_FOLDERS = ("sprites", "faces", "voices")
_ID = wf.ID_SHAPE

KEYS = ("name", "sprite", "face", "voice", "start", "per_level", "better", "kind", "elements", "spells", "rogue", "attacks", "talk", "talks",
        "comments", "back", "twice")
ONLY_WORLDS = ("start", "per_level", "spells", "talk", "back", "twice")   # (what one of yours can't say)
DEFAULTS = {"voice": "default", "rogue": False, "twice": False, "back": "kept"}
NEW_COMPANION = {"name": "New companion", "sprite": "player", "kind": "human",
                 "talks": [{"pages": [{"text": "* Hello."}]}],
                 "comments": [{"text": "So this is where we are."}]}


class CompanionImportError(Exception):
    """An import was refused. The message says why, in words a player can act on."""


@dataclass
class Entry:
    """One companion's file."""
    id: str
    name: str
    path: Path
    data: dict | None = None         # its JSON, or None if it couldn't be read
    problem: str = ""
    usable: bool = True
    changed: float = 0.0
    talks: int = 0
    comments: int = 0
    kind: str = ""


def yours():
    return Place(YOURS, "Yours", OWN_ROOT / FOLDER, images=OWN_ROOT / "sprites", world_root=OWN_ROOT)


def is_yours(place):
    return place.key == YOURS


def places():
    """Yours, then your worlds (UserData/worlds), then the built-in ones (read-only)."""
    return [yours()] + wf.places(FOLDER)


def writable_places():
    return [p for p in places() if not p.read_only]


# --- Listing ---

def list_companions(place):
    """Every companion file there, usable or not, sorted by name."""
    entries = []
    path: Path
    paths: list = sorted(place.folder.glob("*.json"))[:MAX_FILES] if place.folder.is_dir() else []
    for path in paths:
        if not _ID.fullmatch(path.stem):
            continue
        entry = Entry(path.stem, path.stem.replace("_", " ").title(), path)
        try:
            entry.changed = path.stat().st_mtime
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("the file is too large")
            entry.data = json.loads(path.read_bytes())
            if not isinstance(entry.data, dict):
                raise ValueError("it must be a JSON object")
        except (OSError, ValueError) as err:
            entry.problem, entry.usable, entry.data = f"Couldn't be read: {err}", False, None
            entries.append(entry)
            continue
        problems: list = []
        who = check(place, entry.data, path.stem, problems)
        if who is not None:
            entry.name, entry.kind = who.name, who.kind or ""
            entry.talks, entry.comments = len(who.talks) + bool(who.talk), len(who.comments)
        if problems:
            entry.problem = problems[0]
        entries.append(entry)
    entries.sort(key=lambda e: e.name.lower())
    return entries


def check(place, data, cid, problems) -> Any:
    """The companions.Companion a file makes there, or None; what's wrong with it goes in problems."""
    found: list = []
    who = read_companion(data, OWN + cid if is_yours(place) else cid, found, "it")
    problems += [p.removeprefix("it: ").removeprefix("it ")[:1].upper() + p.removeprefix("it: ").removeprefix("it ")[1:] for p in found]
    if who is None:
        return None
    root = place.world_root
    if look_file(root, who.sprite) is None:
        problems.append(f"Its look, {who.sprite}, isn't there.")
    elif is_yours(place) and look_file(root, who.sprite).suffix != ".json":
        problems.append("Its look is a plain picture: pick one that walks (Create > Looks makes them).")
    elif is_yours(place) and (look_size(look_file(root, who.sprite)) or 0) > LIMITS[LOOK]:
        problems.append(f"Its look is over {size_text(LIMITS[LOOK])}: other players on a server won't see it.")
    for face in sorted(faces_used(who)):
        if face_file(root, face) is None:
            problems.append(f"Its face {face} isn't there.")
    if who.voice not in ("", "default") and voice_file(root, who.voice) is None:
        problems.append(f"Its voice, {who.voice}, isn't there.")
    return who


def faces_used(who):
    """The faces a companion shows: its own, and those of what it says."""
    return {f for f in [who.face] + [p.get("face") for t in who.talks for p in t.pages] if f}


def look_file(root, name) -> Any:
    """A look's file: the world's (or yours), or the game's. None if there isn't one."""
    if not isinstance(name, str) or not _ID.fullmatch(name):
        return None
    return next((folder / f"{name}{suffix}" for folder in (root / "sprites", SPRITES_DIR, OBJECTS_DIR)
                 for suffix in (".json", ".png") if (folder / f"{name}{suffix}").is_file()), None)


def face_file(root, name) -> Any:
    return next((f / f"{name}.png" for f in (root / "faces", FACES_DIR) if (f / f"{name}.png").is_file()), None)


def voice_file(root, name) -> Any:
    return next((f / f"{name}{suffix}" for f in (root / "voices", VOICES_DIR) for suffix in wf.SOUND_SUFFIXES
                 if (f / f"{name}{suffix}").is_file()), None)


# --- Names ---

def slug(name):
    return wf.slug(name, "companion", MAX_NAME)


def check_name(name, place, editing=None):
    """(id, error) for naming a companion. One that has a file keeps it (its id never changes)."""
    if editing is None:
        return wf.check_name(name, place, None, "companion", lambda p: {e.id: e.name for e in list_companions(p)}, MAX_NAME)
    name = " ".join(name.split())
    if not name:
        return None, "Give the companion a name."
    if len(name) > MAX_NAME:
        return None, f"Names can be up to {MAX_NAME} letters."
    return editing, ""


def free_name(name, place):
    return wf.free_name(name, place, check_name, "New companion", MAX_NAME)


# --- Writing ---

def clean(data):
    """The JSON to save: settings in order, defaults and empty ones left out."""
    data = data if isinstance(data, dict) else {}
    out = {}
    key: Any
    for key in KEYS:
        value = data.get(key)
        if key == "name":
            value = " ".join(str(value or "").split())[:MAX_NAME] or "Companion"
        elif key == "start" and isinstance(value, dict):
            value = {k: v for k, v in value.items() if v is not None}
        elif key == "better" and isinstance(value, dict):
            value = {k: v for k, v in value.items() if v}
        elif key == "elements":
            value = list(clean_elements(value)) if data.get("kind") == "monster" else None
        elif key == "spells":
            value = [s for s in dict.fromkeys(value or []) if s][:4]
        elif key == "attacks":   # (20.5b)
            value = read_attacks(value, own=True)
        elif key == "talks":
            value = [t for t in (_clean_talk(t) for t in value or []) if t][:MAX_TALKS]
        elif key == "comments":
            value = [c for c in (_clean_comment(c) for c in value or []) if c][:MAX_COMMENTS]
        if key == "per_level" and isinstance(value, dict):   # (an empty one: they never grow)
            out[key] = value
        elif value not in (None, "", [], {}, DEFAULTS.get(key)) or key == "voice" and value == "":
            out[key] = value
    return out


def _clean_talk(talk):
    if not isinstance(talk, dict):
        return None
    pages = placelib.check_talk({"talk": talk}, "", []).get("talk", {}).get("pages")
    if not pages or not any(p["text"].strip() or p.get("choices") or p.get("effects") for p in pages):
        return None
    out: dict = {}
    if isinstance(talk.get("if"), str) and talk["if"].strip():
        out["if"] = talk["if"].strip()
    if type(talk.get("from_lv")) is int and talk["from_lv"] > 1:
        out["from_lv"] = talk["from_lv"]
    return dict(out, pages=pages)


def _clean_comment(comment):
    comment = {"text": comment} if isinstance(comment, str) else comment
    if not isinstance(comment, dict) or not isinstance(comment.get("text"), str) or not comment["text"].strip():
        return None
    out: dict = {"text": " ".join(comment["text"].split())[:MAX_COMMENT]}
    where: Any = comment.get("room")
    where = where if isinstance(where, list) else [where]
    rooms = list(dict.fromkeys(r for r in where if isinstance(r, str) and r))
    if rooms:
        out["room"] = rooms[0] if len(rooms) == 1 else rooms
    if isinstance(comment.get("if"), str) and comment["if"].strip():
        out["if"] = comment["if"].strip()
    if wf.is_yes(comment.get("once")):
        out["once"] = True
    return out


def fit(place, data):
    """A companion's JSON as it belongs there: one of yours says nothing only a world's story can use,
    and a world's has stats of its own instead of what it's better at."""
    data = copy.deepcopy(data)
    if not is_yours(place):
        data.pop("better", None)
        if isinstance(data.get("attacks"), list):   # (20.5b: a player's own patterns aren't in a world)
            data["attacks"] = [a for a in data["attacks"] if isinstance(a, str) and not a.startswith(OWN)]
        for talk in data.get("talks") or []:
            if isinstance(talk, dict):
                talk.pop("from_lv", None)
        return data
    for key in ONLY_WORLDS:
        data.pop(key, None)
    data.setdefault("kind", "human")
    talks = []
    for talk in data.get("talks") or []:
        if isinstance(talk, dict) and not talk.get("if"):   # (its conditions are that world's)
            pages = _own_pages(talk.get("pages") or [])
            if pages:
                talks.append({**({"from_lv": talk["from_lv"]} if talk.get("from_lv") else {}), "pages": pages})
    data["talks"] = talks[:MAX_OWN_TALKS]
    comments = [c for c in (_clean_comment(c) for c in data.get("comments") or []) if c and not c.get("if") and not c.get("room")]
    data["comments"] = comments[:MAX_OWN_COMMENTS]
    return data


def _own_pages(pages):
    """What one of yours can say of a talk: its own pages, with choices still going where they went."""
    kept = [(n, p) for n, p in enumerate(pages) if isinstance(p, dict) and not p.get("companion")]
    moved = {n: i for i, (n, _p) in enumerate(kept)}
    out = []
    for _n, page in kept:
        page = {k: v for k, v in page.items() if k in ("text", "face", "choices") or k == "voice" and v == ""}
        if page.get("choices"):
            page["choices"] = [{**{k: v for k, v in c.items() if k != "go"}, **({"go": moved[c["go"]]} if c.get("go") in moved else {})}
                               for c in page["choices"] if isinstance(c, dict)]
        out.append(page)
    return out


def save_companion(place, cid, data, old_id=None):
    """Write <id>.json (replacing it). Returns the path; raises OSError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.folder.mkdir(parents=True, exist_ok=True)
    target = place.folder / f"{cid}.json"
    wf.write_json(target, clean(fit(place, data)))
    drop_draft(place, old_id)
    drop_draft(place, cid)
    return target


def new_companion(place):
    data = dict(copy.deepcopy(NEW_COMPANION), name=free_name("New companion", place))
    return fit(place, data)


def duplicate(place, entry, target: Any = None):
    """A copy with a free name: in the same place, or (from a built-in world) in `target`, one of
    yours, with its look, faces and voice. Returns (place it went to, new id, note)."""
    if not place.read_only:
        data = copy.deepcopy(entry.data)
        data["name"] = free_name(f"{entry.name} copy", place)
        cid = check_name(data["name"], place)[0]
        save_companion(place, cid, data)
        return place, cid, ""
    target = target or next((p for p in writable_places() if not is_yours(p)), None) or yours()
    pending = _pending(target, entry.id, entry.data, bundle(place.world_root, entry.data))
    cid = pending.commit(keep_both=True)
    return target, cid, ("Copied into Yours" if is_yours(target) else f"Copied into {target.name}") + \
        (" with its look, faces and voice." if pending.files else ".")


def rename(place, entry, name):
    """Another name. Its file keeps its own, so everything that uses it still does."""
    cid, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = " ".join(name.split())
    save_companion(place, cid, data)
    return cid


def delete(place, entry):
    entry.path.unlink(missing_ok=True)
    drop_draft(place, entry.id)


def users(place, cid):
    """The scripts and placed things in its world that use a companion, in words."""
    if is_yours(place):
        return []
    out, root = [], place.world_root
    for folder, what in (("dialogue", "The script file"), ("scripts", "The script file"), ("placed", "The room")):
        path: Path
        for path in sorted((root / folder).glob("*.json")):
            if _mentions(wf.read_json(path), cid):
                out.append(f"{what} {path.stem} uses them ({folder}/{path.name}).")
    return out


def _mentions(value, cid, depth=0):
    if depth > 40:
        return False
    if isinstance(value, dict):
        if value.get("companion") == cid or value.get("do") in ("recruit", "dismiss") and value.get("who") == cid:
            return True
        return any(_mentions(v, cid, depth + 1) for v in value.values())
    if isinstance(value, list):
        return any(_mentions(v, cid, depth + 1) for v in value)
    return isinstance(value, str) and value.strip().lstrip("!") == f"companion:{cid}"


# --- What one can use ---

@dataclass
class Choices:
    sprites: list = field(default_factory=list)    # look names: the world's (or yours), then the game's
    faces: list = field(default_factory=list)
    voices: list = field(default_factory=list)
    weapons: list = field(default_factory=list)    # [(id, name)]
    armors: list = field(default_factory=list)
    rooms: list = field(default_factory=list)      # room ids
    scripts: list = field(default_factory=list)
    spells: list = field(default_factory=list)     # [(id, name)]
    attacks: list = field(default_factory=list)    # (20.5b) the same, of patterns


def _names(folder, suffixes):
    return sorted({p.stem for p in folder.iterdir() if p.suffix.lower() in suffixes and _ID.fullmatch(p.stem)}) \
        if folder.is_dir() else []


def choices(place):
    """What a companion there can use."""
    root, out = place.world_root, Choices()
    own = _names(root / "sprites", (".json",) if is_yours(place) else (".json", ".png"))
    out.sprites = own + [n for n in _names(SPRITES_DIR, (".json",)) if n not in own]
    out.faces = list(dict.fromkeys(_names(root / "faces", (".png",)) + _names(FACES_DIR, (".png",))))
    out.voices = [n for n, _world in wf.audio_names(root / "voices", VOICES_DIR, wf.SOUND_SUFFIXES) if n != "default"]
    book = PatternBook(None if is_yours(place) else root)   # (20.5b)
    out.attacks = [(p, book.get(p).name) for p in book.names()]
    if is_yours(place):
        out.attacks += [(OWN + e.id, f"{e.name} (yours)") for e in patternlib.list_patterns(patternlib.yours()) if e.usable]
        return out
    items = ItemBook(root).items
    out.weapons = [(i, item.name) for i, item in items.items() if item.type == "weapon"]
    out.armors = [(i, item.name) for i, item in items.items() if item.type == "armor"]
    out.rooms = [p for p in _names(root / "rooms", (".tmj",))]
    out.spells = [(s, spell.name) for s, spell in SPELLS.items()]
    return out


def bring_in(place, kind, source):
    """Copy a face (.png) or a voice (.wav, .ogg) next to the companions there. Returns the name it
    has (a free one if there's another by it). Raises ValueError."""
    face = kind == str(PORTRAITS)
    folder = place.world_root / ("faces" if face else "voices")
    source = Path(source)
    suffixes = (".png",) if face else wf.SOUND_SUFFIXES
    if source.suffix.lower() not in suffixes:
        raise ValueError("A face is a .png picture." if face else "A voice is a .wav or .ogg sound.")
    try:
        if source.stat().st_size > (256 * 1024 if face else 128 * 1024):
            raise ValueError("That face is too big (256 KB at most)." if face else "That voice is too big (128 KB at most).")
        if face and max(pygame.image.load(str(source)).get_size()) > 512:
            raise ValueError("A face can be 512x512 at most.")
        name = wf.slug(source.stem, "face" if face else "voice", 40)
        return _copy_in(folder, name, source.suffix.lower(), source.read_bytes())
    except (OSError, pygame.error) as err:
        raise ValueError(f"It couldn't be read ({err}).") from None


def _copy_in(folder, name, suffix, blob):
    folder.mkdir(parents=True, exist_ok=True)
    final, n = name, 2
    while (folder / f"{final}{suffix}").exists() and (folder / f"{final}{suffix}").read_bytes() != blob:
        final, n = f"{name}_{n}", n + 1
    (folder / f"{final}{suffix}").write_bytes(blob)
    return final


def from_character(place, character):
    """A new companion like a character of yours: its name, look, voice, faces and kind (copied
    there). Returns its JSON; raises ValueError or OSError."""
    data = new_companion(place)
    data["name"] = free_name(character.name, place)
    name = wf.slug(character.name, "look", MAX_NAME)
    look = character_look(character)
    if look is not None and look.usable:
        if look.source == "builtin":
            data["sprite"] = look.path.stem
        else:
            sheet = json.loads(look.path.read_bytes())
            picture = look.path.with_name(sheet.pop("image", look.path.stem + ".png")).read_bytes()
            folder, final, n = place.world_root / "sprites", name, 2
            text = (json.dumps(sheet, indent=4) + "\n").encode()
            while (folder / f"{final}.png").exists() and ((folder / f"{final}.png").read_bytes() != picture
                                                          or not (folder / f"{final}.json").is_file()
                                                          or (folder / f"{final}.json").read_bytes() != text):
                final, n = f"{name}_{n}", n + 1
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{final}.png").write_bytes(picture)
            (folder / f"{final}.json").write_bytes(text)
            data["sprite"] = final
    voice = character_voice(character)
    if voice is not None and voice.usable:
        data["voice"] = voice.path.stem if voice.source == "builtin" else \
            _copy_in(place.world_root / "voices", name, voice.path.suffix.lower(), voice.path.read_bytes())
    faces: Any = character_portraits(character)
    if faces is None:
        faces = PortraitSet(None)   # (none)
    for i, face in enumerate(faces.names[:12]):
        folder = place.world_root / "faces"
        folder.mkdir(parents=True, exist_ok=True)
        temp = folder / ".new.png"
        pygame.image.save(faces.surface(face), str(temp))
        blob = temp.read_bytes()
        temp.unlink()
        got = _copy_in(folder, f"{name}_{wf.slug(face, 'face')}"[:40], ".png", blob)
        if i == 0:
            data["face"] = got
    data["kind"] = character.kind if character.kind in KINDS else "human"
    if data["kind"] == "monster":
        data["elements"] = list(clean_elements(character.elements))
    attacks = [a for a in character.attacks if is_yours(place) or not a.startswith(OWN)]   # (20.5b)
    if attacks:
        data["attacks"] = attacks
    return data


def set_allowed(place, on):
    """Whether players may bring companions they made into a world of yours. Raises OSError or ValueError."""
    if place.read_only or is_yours(place):
        raise OSError("that can't be changed there")
    set_own_companions(place.world_root, on)


def allowed(place):
    manifest = wf.read_json(place.world_root / "manifest.json")
    return not (isinstance(manifest, dict) and manifest.get("own_companions") is False)


# --- Yours, in the game ---

def load_own():
    """Yours, ready to come along: ({"@id": companions.Companion}, {(kind, fingerprint): its file},
    [what's wrong with the ones left out])."""
    out, files, problems = {}, {}, []
    place = yours()
    for entry in list_companions(place):
        if entry.data is None:
            continue
        try:
            who, its = _ready(place, entry)
        except (ValueError, OSError, SpriteError) as err:
            problems.append(f"{entry.name}: {err}")
            continue
        out[who.id] = who
        files.update(its)
    return out, files, problems


def _ready(place, entry) -> Any:
    """One of yours with what it wears by its fingerprint, and the files those are."""
    who = read_companion(entry.data, OWN + entry.id, [], "it")
    if who is None:
        raise ValueError("it has no name, or no look")
    root, files = place.world_root, {}
    look = look_file(root, who.sprite)
    if look is None or look.suffix != ".json":
        raise ValueError("it has no look that walks")
    load_sheet(look)
    mark = look_fingerprint(look)
    files[(LOOK, mark)], who.sprite = look, "~" + mark
    if who.voice not in ("", "default"):
        voice = voice_file(root, who.voice)
        who.voice = "default"
        if voice is not None:
            mark = voice_fingerprint(voice)
            files[(VOICE, mark)], who.voice = voice, "~" + mark
    names = sorted(f for f in faces_used(who) if face_file(root, f) is not None)
    faces: Any = _face_set(entry.id, {f: face_file(root, f).read_bytes() for f in names}) if names else None
    if faces is not None:
        files[(PORTRAITS, faces.fingerprint)] = faces.folder
    known = {f: f"~{faces.fingerprint}:{f}" for f in faces.names} if faces is not None else {}
    who.face = known.get(who.face)
    for talk in who.talks:
        for page in talk.pages:
            if page.get("face") in known:
                page["face"] = known[page["face"]]
            else:
                page.pop("face", None)
    return who, files


def _face_set(cid, blobs):
    """The faces one uses as a set of their own (a folder in the cache), to share like a character's."""
    digest = hashlib.sha256()
    for name in sorted(blobs):
        digest.update(name.encode() + b"\0" + blobs[name])
    folder = FACES_CACHE / f"{cid}-{digest.hexdigest()[:16]}"
    if not folder.is_dir():
        for old in FACES_CACHE.glob(f"{cid}-*") if FACES_CACHE.is_dir() else ():
            shutil.rmtree(old, ignore_errors=True)
        folder.mkdir(parents=True, exist_ok=True)
        for name, blob in blobs.items():
            (folder / f"{name}.png").write_bytes(blob)
    return load_portraits(folder)


# --- Export and import ---

def bundle(root, data):
    """{path in the .zip: bytes}: what a companion uses from there."""
    files: dict = {}
    wf.bundle_look(root, data.get("sprite"), files)
    faces, voices = {data.get("face")}, {data.get("voice")}
    for page in _pages(data):
        faces.add(page.get("face"))
        voices.add(page.get("voice"))
    for folder, names, suffixes in (("faces", faces, (".png",)), ("voices", voices, wf.SOUND_SUFFIXES)):
        for name in names:
            for suffix in suffixes if isinstance(name, str) and _ID.fullmatch(name) else ():
                path = root / folder / f"{name}{suffix}"
                if path.is_file():
                    files[f"{folder}/{path.name}"] = path.read_bytes()
                    break
    return files


def _pages(data):
    return [p for t in data.get("talks") or [] if isinstance(t, dict) for p in t.get("pages") or [] if isinstance(p, dict)]


def export_bytes(place, entry):
    """The .zip of a companion with what it uses, as bytes (for the library too)."""
    import io
    out, data = io.BytesIO(), clean(entry.data)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("companion"))
        archive.writestr(f"{entry.id}.json", json.dumps(data, indent=4) + "\n")
        for name, blob in sorted(bundle(place.world_root, data).items()):
            archive.writestr(name, blob)
    return out.getvalue()


def export_companion(place, entry, folder=EXPORTS_DIR):
    """UserData/exports/<id>.zip. Returns the path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{entry.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(export_bytes(place, entry))
    os.replace(temp, target)
    return target


@dataclass
class PendingCompanion:
    """A companion that has been checked, waiting for commit() (or nothing, to cancel)."""
    place: Place
    id: str
    data: dict
    files: dict = field(default_factory=dict)
    renamed: dict = field(default_factory=dict)
    existing: Entry | None = None
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.data.get("name") or self.id

    def commit(self, keep_both=False):
        """Save it: replacing the one with the same file name, or (keep_both) under a free name."""
        data, cid = copy.deepcopy(self.data), self.id
        if keep_both or self.existing is None and (self.place.folder / f"{cid}.json").exists():
            data["name"] = free_name(self.name, self.place)
            cid = check_name(data["name"], self.place)[0]
        for rel, blob in self.files.items():
            path = self.place.world_root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        save_companion(self.place, cid, data)
        return cid


def prepare_companion_import(source, place):
    """Check a companion's .json (or a .zip with what it uses) for importing. Returns a
    PendingCompanion; raises CompanionImportError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        raise CompanionImportError("Built-in worlds can't be changed: pick Yours or one of your worlds in Show first.")
    suffix, files = source.suffix.lower(), {}
    if source.is_dir() or suffix not in (".json", ".zip"):
        raise CompanionImportError("Companions are imported from a .json file (or a .zip with what they use).")
    if suffix == ".json":
        try:
            if source.stat().st_size > MAX_FILE_BYTES:
                raise CompanionImportError(f"That file is too large for a companion (over {MAX_FILE_BYTES >> 10} KB).")
            raw = source.read_bytes()
        except OSError as err:
            raise CompanionImportError(f"Couldn't read it ({err}).") from None
        stem = source.stem
    else:
        stem, raw, files = wf.read_zip(source, CompanionImportError, "companion", ZIP_FOLDERS)
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise CompanionImportError(f"It isn't a companion's file (the JSON is broken: {err}).") from None
    if not importer.is_companion(data):
        raise CompanionImportError("It isn't a companion's file.")
    return _pending(place, stem if _ID.fullmatch(stem) else slug(stem), data, files)


def _pending(place, stem, data, files):
    """Fit incoming files in (renaming clashes) and check the companion there."""
    data, notes = copy.deepcopy(data), []
    if is_yours(place) and (data.get("talk") or any(isinstance(t, dict) and t.get("if") for t in data.get("talks") or [])
                            or any(isinstance(c, dict) and (c.get("if") or c.get("room")) for c in data.get("comments") or [])):
        notes.append("What it says for its world's story stayed behind.")
    data = clean(fit(place, data))
    if not any(rel.startswith("sprites/") for rel in files) and look_file(place.world_root, data.get("sprite")) is None:
        notes.append(f"Its look, {data.get('sprite')}, isn't there: pick another.")
    keep, renamed, fitted = wf.fit_files(place, files)
    for key, folder in (("sprite", "sprites"), ("face", "faces"), ("voice", "voices")):
        if (folder, data.get(key)) in renamed:
            data[key] = renamed[(folder, data[key])]
    for page in _pages(data):
        for key, folder in (("face", "faces"), ("voice", "voices")):
            if (folder, page.get(key)) in renamed:
                page[key] = renamed[(folder, page[key])]
    notes += fitted
    problems: list = []
    read_companion(data, OWN + stem if is_yours(place) else stem, problems, "it")
    notes += [p.removeprefix("it: ") for p in problems[:3]]
    if not is_yours(place):
        items = ItemBook(place.world_root).items
        start: Any = data.get("start")
        worn = [start.get(slot) for slot in ("weapon", "armor")] if isinstance(start, dict) else []
        notes += [f"It starts with {item}, which isn't in {place.name}." for item in worn if item and item not in items]
    existing: Any = next((e for e in list_companions(place) if e.id == stem), None)
    return PendingCompanion(place, stem, data, keep, renamed, existing, notes)


# --- Drafts ---

def save_draft(place, cid, data):
    DRAFTS.save(place, cid, data)


def load_draft(place, cid):
    return DRAFTS.load(place, cid)


def drop_draft(place, cid):
    DRAFTS.drop(place, cid)
