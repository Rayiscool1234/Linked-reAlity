"""Battles made in the game (step 16b): where they're kept, and everything the battle list
and the battle editor do with the files. battle.py has the format; battleeditor.py is the
editor; worldfiles.py has what this shares with enemies (names, drafts, .zip checks).

    for place in places():            # your worlds (UserData/worlds), then the built-in ones
        entries = list_battles(place)
    battle_id, error = check_name("Two slimes", place, editing="two_slimes")
    save_battle(place, battle_id, data, old_id=None)
    duplicate(place, entry) / rename(place, entry, name) / delete(place, entry)
    users(place, battle_id)           # "The script 'cave' starts it (dialogue/cave.json)."
    export_battle(place, entry)       # UserData/exports/<id>.zip, with its enemies and what they need
    pending = prepare_battle_import(path, place); pending.commit(keep_both=False)
    name = import_background(place, png, name)   # a picture copied into backgrounds/
    save_draft / load_draft / drop_draft
    choices(place)                    # the world's enemies, sprites, backgrounds, music
    notes = balance(battle, enemies, party_stats)   # how the fight is likely to go

Battles belong to a world: <world>/battles/<id>.json, started by a script's
{"do": "battle", "battle": "<id>"}. An exported battle is a .zip with its <id>.json, its
enemies (enemies/), what they need (worldfiles.bundle_enemy), its allies' looks (sprites/)
and its background (backgrounds/); not its music. On import, an enemy that's already in
the world under the same name but different comes in as "slime_2", and the battle uses it.
"""
import copy
import json
import math
import os
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import importer
import worldfiles as wf
from transitions import TransitionBook
from battle import MAX_ALLIES, MAX_ENEMIES, MAX_FILE_BYTES, SPELLS, BattleBook
from characters import EXPORTS_DIR
from enemybalance import GOOD_TIMING
from paths import ASSETS_DIR
from patternlib import Place
from worldfiles import MUSIC_SUFFIXES

MAX_NAME = 30
MAX_BATTLES = 200
MAX_BACKGROUND_SIDE = 4096
DRAFTS = wf.Drafts("battles", "battle")
DRAFTS_DIR = DRAFTS.folder
_ID = wf.ID_SHAPE

# What's saved, in this order; a value equal to its default is left out (except ALWAYS)
KEYS = ("name", "enemies", "party", "music", "background", "flee", "game_over", "intro",
        "start_transition", "end_transition")   # (19b: how it starts and ends)
DEFAULTS = {"flee": True, "game_over": None}
ALLY_KEYS = ("name", "sprite", "hp", "at", "df", "spells", "rogue")
NEW_ALLY = {"name": "Ally", "hp": 30, "at": 8, "df": 2}


class BattleImportError(Exception):
    """An import was refused. The message says why, in words a player can act on."""


@dataclass
class Entry:
    """One battle file in a world."""
    id: str
    name: str
    path: Path
    data: dict | None = None
    problem: str = ""
    usable: bool = True
    changed: float = 0.0
    enemies: list = field(default_factory=list)   # their names
    allies: int = 0


def places():
    """Your worlds, then the built-in ones (read-only); each place's folder is battles/."""
    return wf.places("battles")


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def book(place):
    return BattleBook(place.world_root)


def new_battle(place):
    """A battle to start from: the world's first enemy (by name, as the editor lists them), a free name."""
    enemies = [enemy_id for enemy_id, _name in choices(place).enemies]
    return {"name": free_name("New battle", place), "enemies": enemies[:1], "intro": ""}


# --- Listing ---

def list_battles(place, battles=None):
    """Every battle file in a world, usable or not, sorted by name."""
    folder = place.folder
    if not folder.is_dir():
        return []
    battles = battles or book(place)
    entries = []
    path: Path
    for path in sorted(folder.glob("*.json"))[:MAX_BATTLES]:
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
        battle, problems = battles.battle_from_data(path.stem, entry.data)
        if battle is None:
            entry.usable = False
        else:
            entry.name = battle.name
            entry.enemies = [battles.enemies[e].name if e in battles.enemies else e for e in battle.enemies]
            entry.allies = len(battle.party)
        if problems:
            entry.problem = problems[0].replace("battle: ", "", 1)
        entries.append(entry)
    entries.sort(key=lambda e: e.name.lower())
    return entries


# --- Names ---

def slug(name):
    return wf.slug(name, "battle", MAX_NAME)


def check_name(name, place, editing=None):
    """(id, error) for naming a battle in a world. error: why the name can't be used."""
    return wf.check_name(name, place, editing, "battle", lambda p: {e.id: e.name for e in list_battles(p)}, MAX_NAME)


def free_name(name, place):
    return wf.free_name(name, place, check_name, "New battle", MAX_NAME)


# --- Writing ---

def clean(data):
    """The JSON to save: settings in order, defaults and empty ones left out."""
    data = data if isinstance(data, dict) else {}
    out = {}
    for key in KEYS:
        if key not in data:
            continue
        value = data[key]
        if key == "name":
            value = " ".join(str(value).split())[:MAX_NAME] or "Battle"
        elif key == "enemies":
            value = [e for e in value or [] if isinstance(e, str) and e][:MAX_ENEMIES]
        elif key == "party":
            value = [_clean_ally(a) for a in (value or [])[:MAX_ALLIES] if isinstance(a, dict)]
        elif key == "intro":
            value = str(value or "")
        if key not in ("name", "enemies"):
            if value in (None, "", [], {}) or (key in DEFAULTS and value == DEFAULTS[key]):
                continue
        out[key] = value
    out.setdefault("name", "Battle")
    out.setdefault("enemies", [])
    return out


def _clean_ally(ally):
    out = {}
    for key in ALLY_KEYS:
        value = ally.get(key)
        if key == "name":
            value = " ".join(str(value or "").split())[:20] or "Ally"
        elif key == "spells":
            value = [s for s in value or [] if s in SPELLS]
        if key not in ("name", "hp", "at", "df") and value in (None, "", [], False):
            continue
        if value is not None:
            out[key] = value
    return out


def save_battle(place, battle_id, data, old_id=None):
    """Write <id>.json in a world (replacing it), and remove the old file after a rename.
    Returns the path; raises OSError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.folder.mkdir(parents=True, exist_ok=True)
    target = place.folder / f"{battle_id}.json"
    wf.write_json(target, clean(data))
    if old_id and old_id != battle_id:
        old = place.folder / f"{old_id}.json"
        if old.is_file():
            old.unlink()
        drop_draft(place, old_id)
    drop_draft(place, battle_id)
    return target


def writable_places():
    return [p for p in places() if not p.read_only]


def duplicate(place, entry, target: Any = None):
    """A copy of a battle with a free name: in the same world, or (from a built-in world)
    in `target`, one of yours, bringing along its enemies, looks and background. Returns
    (place it went to, new id, note). Raises ValueError when there's nowhere to put it."""
    if not place.read_only:
        data = copy.deepcopy(entry.data)
        data["name"] = free_name(f"{entry.name} copy", place)
        battle_id = check_name(data["name"], place)[0]
        save_battle(place, battle_id, data)
        return place, battle_id, ""
    target = target or next(iter(writable_places()), None)
    if target is None:
        raise ValueError("Built-in worlds can't be changed, and you have no world of your own to copy it into. "
                         "Import one in Worlds first.")
    pending = _pending(target, entry.id, copy.deepcopy(entry.data), bundle(place, entry.data), [])
    battle_id = pending.commit(keep_both=True)
    return target, battle_id, f"Copied into {target.name}" + (" with its enemies, looks and background."
                                                              if pending.files else ".")


def rename(place, entry, name):
    """A new name (and file name). Scripts that start it aren't changed: users() says
    which they are. Returns the new id; raises ValueError with the reason."""
    battle_id, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = " ".join(name.split())
    save_battle(place, battle_id, data, old_id=entry.id)
    return battle_id


def delete(place, entry):
    entry.path.unlink(missing_ok=True)
    drop_draft(place, entry.id)


def users(place, battle_id):
    """The scripts in its world that start a battle, and (16c) the placed things that do,
    in words."""
    import placelib   # (placelib needs this module's neighbours first)
    return wf.scripts_using(place.world_root, lambda step: step.get("battle") == battle_id) + \
        placelib.placed_users(place.world_root, "battle", battle_id)


# --- What a world offers the editor ---

@dataclass
class Choices:
    enemies: list = field(default_factory=list)       # [(id, name)]
    sprites: list = field(default_factory=list)       # look names
    backgrounds: list = field(default_factory=list)   # names in backgrounds/
    music: list = field(default_factory=list)         # [(name, the world's?)]
    transitions: list = field(default_factory=list)   # (19b) [(name, title)]: the world's own, then the game's


def choices(place, battles=None):
    root = place.world_root
    battles = battles or book(place)
    out = Choices()
    out.enemies = sorted(((e.id, e.name) for e in battles.enemies.values()), key=lambda e: e[1].lower())
    sprites = root / "sprites"
    if sprites.is_dir():
        names = {p.stem for p in sprites.glob("*.json")} | {p.stem for p in sprites.glob("*.png")}
        out.sprites = sorted(n for n in names if _ID.fullmatch(n))
    if (root / "backgrounds").is_dir():
        out.backgrounds = sorted(p.stem for p in (root / "backgrounds").glob("*.png") if _ID.fullmatch(p.stem))
    out.music = wf.audio_names(root / "music", ASSETS_DIR / "Audio" / "Music", MUSIC_SUFFIXES)
    transitions = TransitionBook(root)
    out.transitions = [(name, transitions.title(name)) for name in transitions.names()]
    return out


def import_background(place, source, name=None):
    """Copy a PNG into the world's backgrounds/ as <name>.png (replacing one of that name).
    Returns its name; raises ValueError saying why it can't be used."""
    import pygame
    source = Path(source)
    if place.read_only:
        raise ValueError("Built-in worlds can't be changed.")
    if source.suffix.lower() != ".png":
        raise ValueError("A background is a .png picture.")
    try:
        if source.stat().st_size > wf.MAX_BACKGROUND_BYTES:
            raise ValueError(f"That picture is too large (over {wf.MAX_BACKGROUND_BYTES >> 20} MB).")
        if not source.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
            raise ValueError("That file isn't a PNG picture.")
        w, h = pygame.image.load(str(source)).get_size()
    except (OSError, pygame.error) as err:
        raise ValueError(f"Couldn't open that picture ({err}).") from None
    if w > MAX_BACKGROUND_SIDE or h > MAX_BACKGROUND_SIDE:
        raise ValueError(f"That picture is too big ({w}x{h}; up to {MAX_BACKGROUND_SIDE} pixels a side).")
    name = wf.slug(name or source.stem, "background", 64)
    folder = place.world_root / "backgrounds"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{name}.png"
    if source.resolve() != target.resolve():
        target.write_bytes(source.read_bytes())
    return name


def background_name(place, source):
    """The name a picture would come in as, and whether the world has one of that name."""
    name = wf.slug(Path(source).stem, "background", 64)
    return name, (place.world_root / "backgrounds" / f"{name}.png").is_file()


# --- How it's likely to go (the editor's notes; they never stop you saving) ---

def balance(battle, enemies, party):
    """[(warning?, text)]. enemies: its EnemyDefs; party: [{"name", "hp", "at", "df"}], you first
    (at LV 1, or the character picked), then its allies."""
    notes = []
    if not enemies:
        return [(True, "It has no enemies (pick 1 to 3).")]
    turns = 0
    for enemy in enemies:
        damage = sum(max(1, round(max(1, m["at"] - enemy.defense) * (0.5 + 1.7 * GOOD_TIMING)) + 1) for m in party)
        turns += math.ceil(enemy.hp / damage)
    who = "you" if len(party) == 1 else f"you and {len(party) - 1} all{'y' if len(party) == 2 else 'ies'}"
    long_fight = turns > 25
    notes.append((long_fight, f"About {turns} turn{'s' if turns != 1 else ''} to defeat {'it' if len(enemies) == 1 else 'them all'} "
                  f"({who}, FIGHT with good timing)." + (" That's a long fight." if long_fight else "")))
    if len(enemies) > 1:
        notes.append((False, f"{len(enemies)} enemies attack together, each a little gentler "
                      f"(their strength divided by {math.sqrt(len(enemies)):.1f})."))
    you = party[0]
    hardest: int = max(e.attack for e in enemies)
    hit = max(1, hardest - you["df"] // 5)
    notes.append((hit * 3 >= you["hp"], f"The hardest hit takes {hit} of your {you['hp']} HP."
                  + (" Three hits and you're down." if hit * 3 >= you["hp"] else "")))
    if len(enemies) > 1:   # (19a) attacks that set different SOUL states can't play together
        kinds = {(str(getattr(a.pattern, "state", "red")), str(getattr(a.pattern, "direction", "down")))
                 for e in enemies for a in e.attacks if a.pattern is not None}
        if len(kinds) > 1 and any(state != "red" for state, _d in kinds):
            notes.append((True, "Their attacks put the SOUL in different states: when they attack together, "
                                "the SOUL is just red (free) for that turn."))
    if not any(e.spareable for e in enemies) and not battle.flee:
        notes.append((True, "None of them can be spared and you can't run: the only way out is to win."))
    elif all(e.spareable and not any(a.mercy > 0 or any(k == "mercy" for k, _v in a.effects) for a in e.acts)
             for e in enemies):
        notes.append((False, "No ACT gives mercy: they can only be spared with Pacify."))
    return notes


# --- Export and import ---

def bundle(place, data):
    """{path in the .zip: bytes}: its enemies, what they need, its allies' looks and its background."""
    root, files = place.world_root, {}
    for enemy_id in dict.fromkeys(data.get("enemies") or []):
        path: Any = root / "enemies" / f"{enemy_id}.json" if isinstance(enemy_id, str) and _ID.fullmatch(enemy_id) else None
        if path is not None and path.is_file():
            files[f"enemies/{enemy_id}.json"] = path.read_bytes()
            wf.bundle_enemy(root, wf.read_json(path) or {}, files)
    for ally in data.get("party") or []:
        if isinstance(ally, dict):
            wf.bundle_look(root, ally.get("sprite"), files)
    background = data.get("background")
    if isinstance(background, str) and _ID.fullmatch(background) and (root / "backgrounds" / f"{background}.png").is_file():
        files[f"backgrounds/{background}.png"] = (root / "backgrounds" / f"{background}.png").read_bytes()
    return files


def export_battle(place, entry, folder=EXPORTS_DIR):
    """UserData/exports/<id>.zip: the battle and what it needs from its world. Returns the
    path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    data = clean(entry.data)
    target = folder / f"{entry.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("battle"))   # (17b: what it is)
        archive.writestr(f"{entry.id}.json", json.dumps(data, indent=4) + "\n")
        for name, blob in sorted(bundle(place, data).items()):
            archive.writestr(name, blob)
    os.replace(temp, target)
    return target


@dataclass
class PendingBattle:
    """A battle that has been checked, waiting for commit() (or nothing, to cancel)."""
    place: Place
    id: str
    data: dict
    files: dict = field(default_factory=dict)      # path in the world -> bytes (new or changed only)
    renamed: dict = field(default_factory=dict)
    existing: Entry | None = None
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.data.get("name") or self.id

    def commit(self, keep_both=False):
        data = copy.deepcopy(self.data)
        battle_id = self.id
        if keep_both or (self.existing is None and check_name(self.name, self.place)[1]):
            data["name"] = free_name(self.name, self.place)
            battle_id = check_name(data["name"], self.place)[0]
        root = self.place.world_root
        for rel, blob in self.files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        save_battle(self.place, battle_id, data)
        return battle_id


def prepare_battle_import(source, place):
    """Check a battle's .json (or a .zip with what it needs) for importing into a world of
    yours. Returns a PendingBattle; raises BattleImportError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        raise BattleImportError("Built-in worlds can't be changed: pick one of your worlds in Show first.")
    suffix = source.suffix.lower()
    if source.is_dir() or suffix not in (".json", ".zip"):
        raise BattleImportError("Battles are imported from a .zip file (or a .json).")
    files = {}
    if suffix == ".json":
        try:
            if source.stat().st_size > MAX_FILE_BYTES:
                raise BattleImportError(f"That file is too large for a battle (over {MAX_FILE_BYTES >> 10} KB).")
            raw = source.read_bytes()
        except OSError as err:
            raise BattleImportError(f"Couldn't read it ({err}).") from None
        stem = source.stem
    else:
        stem, raw, files = wf.read_zip(source, BattleImportError, "battle")
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise BattleImportError(f"It isn't a battle file (the JSON is broken: {err}).") from None
    if not isinstance(data, dict) or not isinstance(data.get("enemies"), list):
        hint = (" (It's an enemy: import it in Enemies.)" if isinstance(data, dict) and ("hp" in data or "acts" in data)
                else " (It's a bullet pattern: import it in Patterns.)" if isinstance(data, dict) and "spawners" in data
                else "")
        raise BattleImportError("It isn't a battle file (no \"enemies\" in it)." + hint)
    if not _ID.fullmatch(stem):
        stem = slug(stem)
    return _pending(place, stem, data, files, [])


def _pending(place, stem, data, files, notes):
    data = copy.deepcopy(data)
    keep, renamed, fitted = wf.fit_files(place, files)
    notes += fitted
    data["enemies"] = [renamed.get(("enemies", e), e) for e in data.get("enemies") or []]
    for ally in data.get("party") or []:
        if isinstance(ally, dict) and ("sprites", ally.get("sprite")) in renamed:
            ally["sprite"] = renamed[("sprites", ally["sprite"])]
    if ("backgrounds", data.get("background")) in renamed:
        data["background"] = renamed[("backgrounds", data["background"])]
    root = place.world_root
    have = {p.stem for p in (root / "enemies").glob("*.json")} | {Path(r).stem for r in keep if r.startswith("enemies/")}
    missing = [e for e in data["enemies"] if e not in have]
    if missing:
        notes.append(f"{place.name} has no enemy {', '.join(missing)} (enemies/): fix that before it's used.")
    if data.get("music") and not wf.has_music(root, data["music"]):
        notes.append(f"Its music, {data['music']}, isn't in {place.name}, so its enemies' own or the battle music "
                     "plays instead.")
    if not (isinstance(data.get("name"), str) and data["name"].strip()):
        data["name"] = stem.replace("_", " ").title()
    data["name"] = " ".join(data["name"].split())[:MAX_NAME]
    battle_id, error = check_name(data["name"], place)
    existing: Any = None
    if error:
        battle_id = slug(data["name"])
        existing = next((e for e in list_battles(place) if e.id == battle_id), None)
    return PendingBattle(place, battle_id, data, keep, renamed, existing, notes)


# --- Drafts (outside the world's folder: worldfiles.Drafts) ---

def save_draft(place, battle_id, data):
    DRAFTS.save(place, battle_id, data)


def load_draft(place, battle_id):
    return DRAFTS.load(place, battle_id)


def drop_draft(place, battle_id):
    DRAFTS.drop(place, battle_id)
