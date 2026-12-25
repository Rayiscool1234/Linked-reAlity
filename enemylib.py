"""Enemies made in the game (step 16a): where they're kept, and everything the enemy list and
the enemy editor do with the files. battle.py has the format; enemyeditor.py is the editor.

    for place in places():            # your worlds (UserData/worlds), then the built-in ones
        entries = list_enemies(place)
    enemy_id, error = check_name("Big slime", place, editing="big_slime")
    save_enemy(place, enemy_id, data, old_id=None)
    duplicate(place, entry) / rename(place, entry, name) / delete(place, entry)
    users(place, enemy_id)            # "The battle Slimes uses it (battles/slimes.json)."
    export_enemy(place, entry)        # UserData/exports/<id>.zip, with what it needs
    pending = prepare_enemy_import(path, place); pending.commit(keep_both=False)
    save_draft / load_draft / drop_draft   (unsaved work, kept every minute)
    choices(place)                    # the world's sprites, items, patterns, sounds, music

Enemies belong to a world: <world>/enemies/<id>.json. Only your own worlds (UserData/worlds)
can be changed; the built-in ones are read-only, and Duplicate copies one of their enemies
into a world of yours. An enemy's id (its file name) comes from its name: "Big slime" is
big_slime.json. Changing a world's files changes its fingerprint, so friends need your
updated copy to join you in it (the editor says so before the first save).

An exported enemy is a .zip that holds what it needs: its <id>.json, its look
(sprites/<name>.png and .json), the world's patterns it attacks with (patterns/, with their
bullets/ images) and its sounds (sounds/, voices/). Its music isn't included (tracks are
big): the world it goes to needs a track of that name, or it plays the battle's. Importing
checks everything the way world imports do. A file that's already in the world under the
same name with different contents comes in under a new name ("slime_2"), and the enemy is
changed to use it.
"""
import copy
import json
import os
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import importer
import worldfiles as wf
from abilities import DAMAGE_ELEMENTS
from battle import MAX_ACTS, MAX_DROPS, MAX_FILE_BYTES, MAX_LINES, MAX_TEXT, BattleBook
from characters import EXPORTS_DIR
from items import ItemBook
from paths import ASSETS_DIR
from patternlib import Place
from patterns import PatternBook
from worldfiles import MUSIC_SUFFIXES, SOUND_SUFFIXES, pattern_place  # noqa: F401  (pattern_place: for the game)

MAX_NAME = 30
MAX_ENEMIES = 200
DRAFTS = wf.Drafts("enemies", "enemy")
DRAFTS_DIR = DRAFTS.folder
ZIP_FOLDERS = ("sprites", "patterns", "bullets", "sounds", "voices")
_ID = wf.ID_SHAPE

# What's saved, in this order; a value equal to its default is left out (except ALWAYS)
KEYS = ("name", "sprite", "scale", "hp", "attack", "defense", "exp", "money", "weak", "resists", "dark",
        "spare_at", "spareable", "tires", "attacks", "attack_order", "intro", "flavor", "lines", "low_hp", "check", "acts", "spared",
        "defeated", "drops", "sounds", "music")
DEFAULTS = {"scale": 3, "spare_at": 100, "spareable": True, "attack_order": "random", "dark": False, "tires": True}
ALWAYS = {"name", "hp", "attack", "defense", "exp", "money"}
NEW_ENEMY = {"name": "New enemy", "hp": 30, "attack": 5, "defense": 0, "exp": 5, "money": 5,
             "intro": "* A new enemy appears!", "flavor": ["* It's waiting to see what you do."],
             "acts": [{"name": "Talk", "text": "* You talk to it. It seems to calm down.", "mercy": 50}]}


class EnemyImportError(Exception):
    """An import was refused. The message says why, in words a player can act on."""


@dataclass
class Entry:
    """One enemy file in a world."""
    id: str
    name: str
    path: Path
    data: dict | None = None         # its JSON, or None if it couldn't be read
    problem: str = ""         # what's wrong with it (it may still load)
    usable: bool = True
    changed: float = 0.0
    hp: int = 0
    attacks: int = 0


def places():
    """Your worlds (UserData/worlds), then the built-in ones (read-only). Each place's
    folder is the world's enemies/; its key is the same as the world's pattern place."""
    return wf.places("enemies")


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def book(place):
    """The world's battle.BattleBook (its enemies, battles and patterns), read now."""
    return BattleBook(place.world_root)


# --- Listing ---

def list_enemies(place, battles=None):
    """Every enemy file in a world, usable or not, sorted by name."""
    folder = place.folder
    if not folder.is_dir():
        return []
    battles = battles or book(place)
    entries = []
    path: Path
    for path in sorted(folder.glob("*.json"))[:MAX_ENEMIES]:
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
        enemy, problems = battles.enemy_from_data(path.stem, entry.data)
        entry.name, entry.hp, entry.attacks = enemy.name, enemy.hp, len(enemy.attacks)
        if problems:
            entry.problem = problems[0].replace("enemy: ", "", 1)
        entries.append(entry)
    entries.sort(key=lambda e: e.name.lower())
    return entries


# --- Names ---

def slug(name):
    """An enemy's id from its name: "Big slime!" -> big_slime."""
    return wf.slug(name, "enemy", MAX_NAME)


def check_name(name, place, editing=None):
    """(id, error) for naming an enemy in a world. error: why the name can't be used."""
    return wf.check_name(name, place, editing, "enemy", lambda p: {e.id: e.name for e in list_enemies(p)}, MAX_NAME)


def free_name(name, place):
    """`name`, or "name 2", "name 3"... whichever is free in a world."""
    return wf.free_name(name, place, check_name, "New enemy", MAX_NAME)


# --- Writing ---

def clean(data):
    """The JSON to save: settings in order, defaults and empty ones left out."""
    data = data if isinstance(data, dict) else {}
    out = {}
    key: Any
    for key in KEYS:
        if key not in data:
            continue
        value = data[key]
        if key == "attacks":
            value = _clean_attacks(value)
        elif key == "acts":
            value = _clean_acts(value)
        elif key == "drops":
            value = [{"item": d["item"], "chance": d.get("chance", 100)} for d in value or []
                     if isinstance(d, dict) and d.get("item")][:MAX_DROPS]
        elif key == "low_hp":
            value = _clean_low(value)
        elif key == "sounds":
            value = {k: v for k, v in (value or {}).items() if v} if isinstance(value, dict) else None
        elif key in ("flavor", "lines"):
            value = [str(v)[:MAX_TEXT] for v in value or [] if str(v).strip()][:MAX_LINES]
        elif key in ("weak", "resists"):   # (19f.1)
            value = [e for e in DAMAGE_ELEMENTS if e in (value if isinstance(value, list) else [])]
        elif isinstance(value, str):
            value = value.strip() if key in ("name", "sprite", "music") else value
            if key == "name":
                value = " ".join(value.split())[:MAX_NAME] or "Enemy"
        if key not in ALWAYS:
            if value in (None, "", [], {}) or (key in DEFAULTS and value == DEFAULTS[key]):
                continue
        out[key] = value
    out.setdefault("name", "Enemy")
    return out


def _clean_attacks(value):
    out = []
    for attack in value or []:
        if isinstance(attack, str):
            attack = {"pattern": attack}
        if not isinstance(attack, dict) or not attack.get("pattern"):
            continue
        entry: dict = {"pattern": attack["pattern"]}
        if attack.get("strength") is not None:
            entry["strength"] = round(float(attack["strength"]), 2)
        if attack.get("below") is not None:
            entry["below"] = int(attack["below"])
        out.append(entry["pattern"] if len(entry) == 1 else entry)
    return out


def _clean_acts(value):
    out = []
    for act in (value or [])[:MAX_ACTS]:
        if not isinstance(act, dict):
            continue
        entry: dict = {"name": " ".join(str(act.get("name", "")).split())[:20] or "Act", "text": str(act.get("text", ""))}
        if act.get("mercy"):
            entry["mercy"] = int(act["mercy"])
        if act.get("tired"):   # (19f.1)
            entry["tired"] = int(act["tired"])
        effects = [e for e in act.get("effects") or [] if isinstance(e, dict) and len(e) == 1
                   and next(iter(e.values())) not in (None, "", 0)]
        if effects:
            entry["effects"] = effects
        out.append(entry)
    return out


def _clean_low(value):
    if not isinstance(value, dict) or value.get("below") is None:
        return None
    out: dict = {"below": int(value["below"])}
    for key in ("lines", "flavor"):
        lines = [str(v)[:MAX_TEXT] for v in value.get(key) or [] if str(v).strip()][:MAX_LINES]
        if lines:
            out[key] = lines
    return out if len(out) > 1 else None


def save_enemy(place, enemy_id, data, old_id=None):
    """Write <id>.json in a world (replacing it), and remove the old file after a rename.
    Returns the path; raises OSError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.folder.mkdir(parents=True, exist_ok=True)
    target = place.folder / f"{enemy_id}.json"
    wf.write_json(target, clean(data))
    if old_id and old_id != enemy_id:
        old = place.folder / f"{old_id}.json"
        if old.is_file():
            old.unlink()
        drop_draft(place, old_id)
    drop_draft(place, enemy_id)
    return target


def writable_places():
    return [p for p in places() if not p.read_only]


def duplicate(place, entry, target: Any = None):
    """A copy of an enemy with a free name: in the same world, or (from a built-in world)
    in `target`, one of yours, bringing along its look, patterns and sounds. Returns
    (place it went to, new id, note). Raises ValueError when there's nowhere to put it."""
    if not place.read_only:
        data = copy.deepcopy(entry.data)
        data["name"] = free_name(f"{entry.name} copy", place)
        enemy_id = check_name(data["name"], place)[0]
        save_enemy(place, enemy_id, data)
        return place, enemy_id, ""
    target = target or next(iter(writable_places()), None)
    if target is None:
        raise ValueError("Built-in worlds can't be changed, and you have no world of your own to copy it into. "
                         "Import one in Worlds first.")
    pending = _pending(target, entry.id, copy.deepcopy(entry.data), wf.bundle_enemy(place.world_root, entry.data), [])
    enemy_id = pending.commit(keep_both=True)
    note = f"Copied into {target.name}" + (" with its look, patterns and sounds." if pending.files else ".")
    return target, enemy_id, note


def rename(place, entry, name):
    """Give an enemy a new name (and file name). Returns the new id; raises ValueError with
    the reason when the name can't be used. Battles and scripts that use it aren't
    changed: users() says which they are."""
    enemy_id, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = " ".join(name.split())
    save_enemy(place, enemy_id, data, old_id=entry.id)
    return enemy_id


def delete(place, entry):
    entry.path.unlink(missing_ok=True)
    drop_draft(place, entry.id)


def users(place, enemy_id):
    """The battles, scripts and (16c) placed things in its world that use an enemy, in words."""
    out: list = []
    root = place.world_root
    path: Path
    for path in sorted((root / "battles").glob("*.json")):
        data = wf.read_json(path)
        if isinstance(data, dict) and isinstance(data.get("enemies"), list) and enemy_id in data["enemies"]:
            name = data.get("name") if isinstance(data.get("name"), str) and data["name"].strip() else \
                path.stem.replace("_", " ").title()
            out.append(f"The battle {name} uses it (battles/{path.name}).")
    out += wf.scripts_using(root, lambda step: isinstance(step.get("enemies"), list) and enemy_id in step["enemies"],
                            "starts a battle with it")
    import placelib   # (16c: placed enemies, and talk that starts a battle with it)
    return out + placelib.placed_users(root, "enemy", enemy_id)


# --- What a world offers the editor ---

@dataclass
class Choices:
    sprites: list = field(default_factory=list)    # look names (sprites/*.json, or a plain .png)
    items: list = field(default_factory=list)      # [(id, name)]
    patterns: list = field(default_factory=list)   # [(id, name, the world's?)]
    sounds: list = field(default_factory=list)     # [(name, the world's?)]
    voices: list = field(default_factory=list)
    music: list = field(default_factory=list)


def choices(place):
    """What a world's enemies can use: its sprites, items and patterns, and the sounds,
    voices and music of the world and the game."""
    root = place.world_root
    out = Choices()
    sprites = root / "sprites"
    if sprites.is_dir():
        names = {p.stem for p in sprites.glob("*.json")} | {p.stem for p in sprites.glob("*.png")}
        out.sprites = sorted(n for n in names if _ID.fullmatch(n))
    items = ItemBook(root)
    out.items = [(item_id, item.name) for item_id, item in items.items.items()]
    patterns = PatternBook(root)
    out.patterns = [(pid, patterns.get(pid).name, patterns.get(pid).world) for pid in patterns.names()]
    out.sounds = wf.audio_names(root / "sounds", ASSETS_DIR / "Audio" / "SFX", SOUND_SUFFIXES)
    out.voices = wf.audio_names(root / "voices", ASSETS_DIR / "Audio" / "Voices", SOUND_SUFFIXES)
    out.music = wf.audio_names(root / "music", ASSETS_DIR / "Audio" / "Music", MUSIC_SUFFIXES)
    return out


# --- Export and import ---

def export_enemy(place, entry, folder=EXPORTS_DIR):
    """UserData/exports/<id>.zip: the enemy and what it needs from its world. Returns the
    path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    data = clean(entry.data)
    target = folder / f"{entry.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("enemy"))   # (17b: what it is)
        archive.writestr(f"{entry.id}.json", json.dumps(data, indent=4) + "\n")
        files: dict[str, bytes] = wf.bundle_enemy(place.world_root, data)
        for name in sorted(files):
            archive.writestr(name, files[name])
    os.replace(temp, target)
    return target


@dataclass
class PendingEnemy:
    """An enemy that has been checked, waiting for commit() (or nothing, to cancel)."""
    place: Place
    id: str
    data: dict
    files: dict = field(default_factory=dict)      # path in the world -> bytes (only new or changed)
    renamed: dict = field(default_factory=dict)    # (folder, old name) -> new name
    existing: Entry | None = None                         # one in the world with the same id
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.data.get("name") or self.id

    def commit(self, keep_both=False):
        """Save it: replacing the one with the same name, or (keep_both) under a free name.
        Returns its id."""
        data = copy.deepcopy(self.data)
        enemy_id = self.id
        if keep_both or (self.existing is None and check_name(self.name, self.place)[1]):
            data["name"] = free_name(self.name, self.place)
            enemy_id = check_name(data["name"], self.place)[0]
        root = self.place.world_root
        for rel, blob in self.files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        save_enemy(self.place, enemy_id, data)
        return enemy_id


def prepare_enemy_import(source, place):
    """Check an enemy's .json (or a .zip with what it needs) for importing into a world of
    yours. Returns a PendingEnemy; raises EnemyImportError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        raise EnemyImportError("Built-in worlds can't be changed: pick one of your worlds in Show first.")
    suffix = source.suffix.lower()
    if source.is_dir() or suffix not in (".json", ".zip"):
        raise EnemyImportError("Enemies are imported from a .json file (or a .zip with what it needs).")
    files = {}
    if suffix == ".json":
        try:
            if source.stat().st_size > MAX_FILE_BYTES:
                raise EnemyImportError(f"That file is too large for an enemy (over {MAX_FILE_BYTES >> 10} KB).")
            raw = source.read_bytes()
        except OSError as err:
            raise EnemyImportError(f"Couldn't read it ({err}).") from None
        stem = source.stem
    else:
        stem, raw, files = wf.read_zip(source, EnemyImportError, "enemy", ZIP_FOLDERS)
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise EnemyImportError(f"It isn't an enemy file (the JSON is broken: {err}).") from None
    if not isinstance(data, dict) or "spawners" in data or not any(k in data for k in ("hp", "attacks", "acts", "name")):
        raise EnemyImportError("It isn't an enemy file." + (" (It's a bullet pattern: import it in Patterns.)"
                                                            if isinstance(data, dict) and "spawners" in data else ""))
    if not any(k in data for k in ("hp", "attacks", "acts")) and (
            isinstance(data.get("buys"), str) or isinstance(data.get("sells"), list) or "buy_prices" in data):
        raise EnemyImportError("It isn't an enemy file. (It's a shop: import it in Shops.)")   # (17b)
    if not _ID.fullmatch(stem):
        stem = slug(stem)
    return _pending(place, stem, data, files, [])


def _pending(place, stem, data, files, notes):
    """Fit incoming files into a world (renaming clashes) and check the enemy there."""
    root = place.world_root
    data = copy.deepcopy(data)
    keep, renamed, fitted = wf.fit_files(place, files)
    wf.rename_enemy_refs(data, renamed)
    notes += fitted
    with tempfile.TemporaryDirectory() as temp:   # (checked with the world's patterns, and those it brings)
        temp = Path(temp)
        if (root / "patterns").is_dir():
            shutil.copytree(root / "patterns", temp / "patterns")
        for rel, blob in keep.items():
            if rel.startswith("patterns/"):
                (temp / "patterns").mkdir(exist_ok=True)
                (temp / rel).write_bytes(blob)
        enemy, problems = BattleBook(temp).enemy_from_data(stem, data)
    if not (isinstance(data.get("name"), str) and data["name"].strip()):
        data["name"] = enemy.name
    data["name"] = " ".join(data["name"].split())[:MAX_NAME]
    notes += [p.replace("enemy: ", "", 1) for p in problems[:3]]
    if data.get("music") and not wf.has_music(root, data["music"]):
        notes.append(f"Its music, {data['music']}, isn't in {place.name}, so it plays the battle's.")
    enemy_id, error = check_name(data["name"], place)
    existing: Any = None
    if error:
        enemy_id = slug(data["name"])
        existing = next((e for e in list_enemies(place) if e.id == enemy_id), None)
    return PendingEnemy(place, enemy_id, data, keep, renamed, existing, notes)


# --- Drafts (unsaved work, in case the game closes) ---
# (outside the world's folder, so they don't change its fingerprint: worldfiles.Drafts)

def save_draft(place, enemy_id, data):
    """Keep unsaved work. enemy_id None: an enemy that hasn't been saved yet."""
    DRAFTS.save(place, enemy_id, data)


def load_draft(place, enemy_id):
    """(data, when) of a draft newer than the saved file, or None."""
    return DRAFTS.load(place, enemy_id)


def drop_draft(place, enemy_id):
    DRAFTS.drop(place, enemy_id)
