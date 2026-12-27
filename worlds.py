"""Worlds: a manifest.json plus rooms made in Tiled.

Where worlds live
    Worlds/<any folder>/           worlds that ship with the game
    UserData/worlds/<any folder>/  worlds players add (one with the same id replaces a built-in)

Inside a world folder
    manifest.json      see read_manifest() for the fields
    rooms/<room>.tmj   one Tiled map per room; the file name is the room id
    music/<name>.ogg   optional; a room plays it through its "music" property
    anything else the maps point to (tilesets, images), as long as it's in the folder

How a room is built in Tiled (custom properties are set in Tiled's Properties panel)
    Tile layers         drawn under the player; bool "above" = true draws over the player
    Solid tiles         in the tileset, give a tile bool "solid" = true
    Collision layer     a tile layer with bool "collision" = true: every tile on it is solid
    Class "wall"        a rectangle the player can't walk through (objects with no class on
                        an object layer named "collision" count too)
    Class "spawn"       a point where the player can appear; its name is how warps find it.
                        Optional string "facing": down (default), up, left or right
    Class "warp"        a rectangle that moves the player: string "room" and string "spawn"
    Map property        string "music": a track name ("" = silence, unset = keep playing)
    Talking             any object with a string "text" or "dialogue" property can be
                        talked to (Z) - see dialogue.py. Optional "face" and "voice".
    Sprites (NPCs)      string "sprite": a look drawn standing on the object - a sheet
                        (sprites/<name>.png + .json, see sprites.py) or a plain PNG (or the
                        same in Assets/Sprites). Such objects are solid unless bool
                        "solid" = false; any object with "solid" = true is too. Sheets can
                        also have string "facing" and "animation", and bool "turn" = false
                        to stop them turning to face you (see overworld.Actor).
    Whole party         (20a) bool "party" = true on something that talks, or on a trigger: the
                        whole party in the room takes part (events.py's "party" step)
    Enemies             (19b) bool "enemy" = true on something whose talk starts a battle: it's
                        that battle's first enemy, so the battle's start transition slides it in
                        from where it stands (placed enemies have it already)
    Class "trigger"     a rectangle that runs string "script" when the player steps in;
                        bool "once" = true runs it only the first time
    Map property        string "on_enter": a script to run each time the room is entered
    Class "travel_door" (19f.3) a travel door (areas.py): Z lists the world's areas; string
                        "locked" and "lock_text" as a door's. You come out just below it
    Class "game_sign"   (19f.3) a sign where a game is started: string "game" = dodge, chairs
                        or hide, optional "flag" and "patterns" (placelib.py, games.py)
    Class "game_seat"   (19f.3) something to sit on; optional string "facing"
    Class "game_spot"   (19f.3) somewhere to hide in hide and seek
    Map property        string "area": the area the room is in, for travel doors
    Map property        string "world": "light" or "dark" (19g.1): walking in puts your look in its Light
                        World or Dark World form
    Map property        string "no_battles": battles that can't start here ("enemies, friendly,
                        story"; see areas.py)
    Map property        bool "attack" (20.5c): on: players can attack each other here (areas.py)
    Any object          string "if": a condition (see gamestate.py), e.g. "!gate_open", or
                        "!companion:dot" (20b) for who stands there until Dot comes along.
                        While it's false the object isn't there: not drawn, not solid,
                        can't be talked to, and a warp or trigger in it does nothing.
Scripts (dialogue/ or scripts/), items (items.json), stats (stats.json) and sounds
(sounds/) are explained in events.py, items.py, stats.py and World.sound(); (20b) companions
(companions/) in companions.py.

Things placed with the room editor (16c) are kept in placed/<room>.json and laid over the
map when the room loads (placelib.py): they become objects like the ones above. Worlds
with placed things say "format_version": 2, so copies older than 16c refuse them; worlds
with shops (16d, shops/ and shoplib.py) say 3, so copies older than 16d refuse them.

(18a) Rooms can also be made and painted in the game (Create > Maps, maplib.py): the same
Tiled files, so nothing above changes. Its invisible walls are a hidden tile layer named
"Solid" with "collision" = true.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pygame

import areas
from areas import show_mode
from assets import Checker, parse_rule
from battle import SPELLS, BattleBook
from companions import CompanionBook, own_words   # (20b)
from dialogue import DEFAULT_VOICE, DialogueBook
from events import Action, Page, ScriptReader, walk
from gamestate import ConditionError, GameState, compile_condition
from items import ItemBook
from paths import (BUILTIN_WORLDS_DIR, FACES_DIR, MUSIC_DIR, OBJECTS_DIR, SFX_DIR, SPRITES_DIR, VOICES_DIR,
                   WORLDS_DIR)
from sprites import SpriteError, load_image_sheet, load_sheet
from saves import write_json_atomic
from stats import StatRules
from textmarkup import parse as parse_markup
from transitions import DEFAULTS as TRANSITION_DEFAULTS, MOMENTS as TRANSITION_MOMENTS, TransitionBook
from tiled import (FLIP_D, FLIP_H, FLIP_V, GID_MASK, ObjectLayer, TiledError, TileLayer,
                   load_map, map_from_data)

FORMAT_VERSION = 3           # newest manifest format this game understands (2: placed things, 16c; 3: shops, 16d)
MAX_MANIFEST_BYTES = 64 * 1024
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_SIDE = 8192
MUSIC_EXTENSIONS = (".ogg", ".wav", ".mp3")
SOUND_EXTENSIONS = (".wav", ".ogg")
MAX_SMALL_IMAGE_BYTES = 4 * 1024 * 1024
MAX_SMALL_IMAGE_SIDE = 512       # portraits and character sprites
FACINGS = ("down", "up", "left", "right")

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class WorldError(Exception):
    """A world can't be used. The message says which file and why."""


@dataclass
class WorldInfo:
    id: str
    name: str
    author: str
    version: str
    description: str
    start_room: str
    start_spawn: str
    root: Path
    builtin: bool
    characters: object = None   # the "characters" rule, as written (see assets.py)
    battles: object = None      # the "battles" settings, as written (see battle.py)
    downloaded: str = ""        # (17a) a downloaded copy: the server it came from ("" otherwise)
    based_on: str = ""          # (17b) a duplicate: the name of the world it was made from
    transitions: object = None  # (19b) the "transitions" defaults, as written (see transitions.py)
    travel: str = "all"         # (19f.3) travel doors list "all" areas, or only "visited" ones by name
    own_companions: bool = True   # (20c) players may bring companions they made (companions.py)


@dataclass
class Spawn:
    name: str
    x: float          # where the player's feet go
    y: float
    facing: str


@dataclass
class Warp:
    name: str
    rect: pygame.Rect
    room: str
    spawn: str
    obj: object = None     # the Tiled object, for its "if" condition


@dataclass
class Trigger:
    name: str
    rect: pygame.Rect
    script: str
    once: bool
    obj: object


# --- Finding worlds ---

def read_manifest(folder, builtin=False):
    """Read and check <folder>/manifest.json.

    {
        "format_version": 1,          required; worlds for a newer game are refused (2 once
                                      it has things placed with the room editor, 16c; 3
                                      once it has shops, 16d)
        "id": "sandbox",              required; letters, digits, _ and - only
        "name": "Sandbox",            required
        "start_room": "entrance",     required; a file in rooms/
        "start_spawn": "start",       optional, default "start"
        "author": "...", "version": "1.0", "description": "..."   optional
        "based_on": "Sandbox"         optional (17b): the world it's a duplicate of
        "characters": {...}           optional rules for looks and voices (see assets.py)
        "battles": {...}              optional: Game Over and respawning (see battle.py)
        "travel": "visited"           optional (19f.3): travel doors say "???" for areas you
                                      haven't been to ("all", the default: every area)
        "own_companions": false       optional (20c): players can't bring companions they made
                                      (Create > Companions has a switch for it)
    }
    """
    folder = Path(folder)
    path = folder / "manifest.json"
    where = f"{folder.name}/manifest.json"
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise WorldError(f"{where}: file is too large")
        data = json.loads(path.read_bytes())
    except OSError as err:
        raise WorldError(f"{where}: can't read it ({err})") from None
    except ValueError as err:
        raise WorldError(f"{where}: not valid JSON ({err})") from None
    if not isinstance(data, dict):
        raise WorldError(f"{where}: must be a JSON object")

    version = data.get("format_version")
    if type(version) is not int or version < 1:
        raise WorldError(f"{where}: 'format_version' must be a whole number (this game "
                         f"uses {FORMAT_VERSION})")
    if version > FORMAT_VERSION:
        raise WorldError(f"{where}: made for a newer version of the game (world format "
                         f"{version}, this game understands up to {FORMAT_VERSION})")

    def text(key, required=False, default="", limit=200):
        value = data.get(key, default)
        if required and key not in data:
            raise WorldError(f"{where}: '{key}' is missing")
        if not isinstance(value, str) or len(value) > limit:
            raise WorldError(f"{where}: '{key}' must be text of at most {limit} characters")
        return value

    def ident(key, required=False, default=""):
        value = text(key, required, default, limit=64)
        if not _ID.fullmatch(value):
            raise WorldError(f"{where}: '{key}' may only use letters, digits, _ and -, "
                             f"got {value!r}")
        return value

    return WorldInfo(
        id=ident("id", required=True),
        name=text("name", required=True, limit=100),
        author=text("author"),
        version=text("version", limit=32),
        description=text("description", limit=1000),
        start_room=ident("start_room", required=True),
        start_spawn=ident("start_spawn", default="start"),
        root=folder.resolve(),
        builtin=builtin,
        characters=data.get("characters"),
        battles=data.get("battles"),
        based_on=data["based_on"][:100] if isinstance(data.get("based_on"), str) else "",
        transitions=data.get("transitions"),
        travel=show_mode(data.get("travel")),
        own_companions=data.get("own_companions") is not False,   # (20c)
    )


def set_travel(root, mode):
    """(19f.3) The world's switch for travel doors, in its manifest.json. Raises OSError."""
    path = Path(root) / "manifest.json"
    data = json.loads(path.read_bytes())
    data.pop("travel", None)
    if show_mode(mode) != "all":
        data["travel"] = mode
    write_json_atomic(path, data)


def set_own_companions(root, on):
    """(20c) Whether players may bring companions they made, in the world's manifest.json. Raises OSError."""
    path = Path(root) / "manifest.json"
    data = json.loads(path.read_bytes())
    data.pop("own_companions", None)
    if not on:
        data["own_companions"] = False
    write_json_atomic(path, data)


def discover_worlds():
    """Scan both world folders. Returns ({id: WorldInfo}, [problem messages])."""
    worlds, problems = {}, []
    for base, builtin in ((BUILTIN_WORLDS_DIR, True), (WORLDS_DIR, False)):
        if not base.is_dir():
            continue
        found_here = {}
        folder: Path
        for folder in sorted(base.iterdir()):
            if (not folder.is_dir() or folder.name.startswith(".")  # .importing-... etc.
                    or not (folder / "manifest.json").is_file()):
                continue
            try:
                info = read_manifest(folder, builtin)
            except WorldError as err:
                problems.append(str(err))
                continue
            if info.id in found_here:
                problems.append(f"{folder.name}: world id '{info.id}' is already used by "
                                f"{found_here[info.id].name}; skipped")
                continue
            found_here[info.id] = folder
            worlds[info.id] = info  # user worlds come second, so they replace built-ins
    return worlds, problems


_pinned = {}   # (17a) world id -> (folder, server name): this exact copy, for now


def pin_world(world_id, folder, downloaded=""):
    """(17a) Until unpin_worlds(), open_world(world_id) opens this copy of the world (one
    downloaded from a server, say) instead of the one the Worlds menu would pick."""
    _pinned.clear()
    _pinned[world_id] = (Path(folder), downloaded)


def unpin_worlds():
    _pinned.clear()


def pinned(world_id):
    """(folder, server name) of the copy pinned for this id, or None."""
    return _pinned.get(world_id)


def open_world(world_id):
    """Find a world by id and return a World, or raise WorldError. (17a) A pinned copy wins."""
    if world_id in _pinned:
        folder, downloaded = _pinned[world_id]
        info = read_manifest(folder)
        if info.id != world_id:
            raise WorldError(f"The copy of '{world_id}' in {folder.name} is a different world.")
        info.downloaded = downloaded
        return World(info)
    worlds, problems = discover_worlds()
    if world_id not in worlds:
        known = ", ".join(sorted(worlds)) or "none"
        extra = f" ({len(problems)} folder(s) had problems)" if problems else ""
        raise WorldError(f"No world with id '{world_id}'. Worlds found: {known}{extra}")
    return World(worlds[world_id])


# --- A world and its rooms ---

class World:
    def __init__(self, info):
        self.info = info
        self.root = info.root
        self._rooms = {}
        self._images = {}    # tileset image path -> Surface
        self._tiles = {}     # (image path, local id, flip bits) -> Surface
        self._small = {}     # (folder, name) -> Surface or None (portraits)
        self._sheets = {}    # sprite name -> (Sheet or None, problems)
        self._dialogue = None
        self._items = None
        self._stats = None
        self._companions: Any = None   # (20b)
        self._checker = None
        self._rule_problems = []
        self._battles = None
        self._transitions = None   # (19b)
        self.placed = {}     # room id -> a placed layer to use instead of placed/<room>.json
        # (the room editor's Walk around: what it has now, unsaved)
        self.live = {}       # (16c.5) room id -> the server's live layer, laid over the room too
        self.text_filter = None    # (16c.5) clean(text) for what live things say (the word filter)
        self.shared_look = None    # (16c.5) find(fingerprint) -> a shared look's .json, or None
        self.shared_files: Any = None   # (20c) find(kind, fingerprint) -> ...or a voice, or a folder of faces
        self._shops = None
        self.server_shops = {}     # (16d) shop id -> a server's own shop (live/shops/ there), checked
        self.maps = {}             # (18a) room id -> its map's JSON to use instead of rooms/<room>.tmj
        # (the room editor's unsaved tiles, for Walk around)
        self.tileset_data = {}     # (18a) a .tsj's resolved path -> its JSON (unsaved changes to it)
        self._atlas = None         # (19f.3) its areas and travel doors, read when they're asked for

    def forget_sheet(self, name):
        """Load a sprite sheet afresh next time (a look was changed, or copied in)."""
        self._sheets.pop(name, None)

    def forget_tiles(self, image):
        """Load a tileset's picture afresh next time (it was drawn on)."""
        self._images.pop(image, None)
        for k in [k for k in self._tiles if k[0] == image]:
            self._tiles.pop(k, None)

    def forget(self, room_id):
        """Load a room afresh next time (16c.5: its live layer changed)."""
        self._rooms.pop(room_id, None)
        self._atlas = None

    def atlas(self):
        """(19f.3) The world's areas and travel doors (areas.py), read once."""
        if self._atlas is None:
            self._atlas = areas.read(self.root, self.live, self.placed)
        return self._atlas

    def room_ids(self):
        rooms_dir = self.root / "rooms"
        if not rooms_dir.is_dir():
            return []
        return sorted(p.stem for p in rooms_dir.glob("*.tmj") if _ID.fullmatch(p.stem))

    def room(self, room_id):
        """Load a room (cached after the first time). Raises WorldError."""
        if room_id not in self._rooms:
            if not isinstance(room_id, str) or not _ID.fullmatch(room_id):
                raise WorldError(f"{self.info.name}: {room_id!r} is not a valid room id")
            path = self.root / "rooms" / f"{room_id}.tmj"
            if room_id not in self.maps and not path.is_file():
                raise WorldError(f"{self.info.name}: there is no room '{room_id}' "
                                 f"(expected rooms/{room_id}.tmj)")
            try:
                if room_id in self.maps:
                    tmap = map_from_data(self.maps[room_id], path, self.root, self.tileset_data)
                else:
                    tmap = load_map(path, self.root)
            except TiledError as err:
                raise WorldError(f"{self.info.name}: {err}") from None
            import placelib   # (here: it needs worlds' neighbours loaded first)
            if room_id in self.placed:
                layer, problems = placelib.check_layer(self.placed[room_id])
            else:
                layer, problems = placelib.load_layer(self.root, room_id)
            problems += placelib.apply(self, room_id, tmap, layer)
            if self.live.get(room_id):   # (16c.5) the server's live things, over all that
                live, live_problems = placelib.check_layer(self.live[room_id], f"live/{room_id}.json")
                problems += live_problems + placelib.apply(self, room_id, tmap, live, "live", self.text_filter)
            room = Room(self, room_id, tmap)
            room.problems += problems
            self._rooms[room_id] = room
        return self._rooms[room_id]

    def check(self):
        """Load every room and follow every warp. Returns a list of problems (empty = fine)."""
        problems: list = []
        rooms = {}
        for room_id in self.room_ids():
            try:
                rooms[room_id] = self.room(room_id)
            except WorldError as err:
                problems.append(str(err))

        start: Any = rooms.get(self.info.start_room)
        if start is None and self.info.start_room not in self.room_ids():
            problems.append(f"manifest.json: start_room '{self.info.start_room}' doesn't exist "
                            f"(expected rooms/{self.info.start_room}.tmj)")
        elif start is not None and self.info.start_spawn not in start.spawns:
            problems.append(f"manifest.json: room '{start.id}' has no spawn named "
                            f"'{self.info.start_spawn}'")

        for room in rooms.values():
            for warp in room.warps:
                target: Any = rooms.get(warp.room)
                if target is None:
                    problems.append(f"rooms/{room.id}.tmj: warp '{warp.name}' goes to room "
                                    f"'{warp.room}', which doesn't exist")
                elif warp.spawn not in target.spawns:
                    problems.append(f"rooms/{room.id}.tmj: warp '{warp.name}' goes to spawn "
                                    f"'{warp.spawn}', but room '{warp.room}' has no such spawn")

        book, items = self.dialogue(), self.items()
        problems += book.problems + items.problems + self.stat_rules().problems + self.battles().problems
        problems += self.companions().problems + self._check_companions()   # (20b)
        checker = self.checker()
        problems += [f"manifest.json: {p}" for p in self._rule_problems] + checker.problems()
        for name, steps in book.scripts.items():
            problems += self._check_script(f"script '{name}'", steps, rooms)
        problems += self._check_enemies()
        problems += self._check_shops()
        problems += self._check_transitions()
        for item in items.items.values():
            if item.use and book.get(item.use) is None:
                problems.append(f"items.json: '{item.id}' uses script '{item.use}', "
                                "which doesn't exist")
        for room in rooms.values():
            problems += room.problems
            where = f"rooms/{room.id}.tmj"
            if room.on_enter and book.get(room.on_enter) is None:
                problems.append(f"{where}: on_enter script '{room.on_enter}' doesn't exist")
            for trigger in room.triggers:
                if book.get(trigger.script) is None:
                    problems.append(f"{where}: trigger '{trigger.name}' runs script "
                                    f"'{trigger.script}', which doesn't exist")
            for obj in room.talkables:
                where = f"rooms/{room.id}.tmj: '{obj.name or obj.id}'"
                props = obj.properties
                if "dialogue" in props:
                    if not isinstance(props["dialogue"], str) or book.get(props["dialogue"]) is None:
                        problems.append(f"{where}: talks with dialogue {props['dialogue']!r}, "
                                        "which doesn't exist")
                elif "text" in props:
                    face = props.get("face") if isinstance(props.get("face"), str) else None
                    voice = props.get("voice", "default")
                    problems += self._check_page(where, props["text"], face,
                                                 voice if isinstance(voice, str) else "")
        return problems

    def _check_script(self, where, steps, rooms):
        """Problems with what a script points at: rooms, spawns, items, sounds, scripts."""
        problems, book, items = [], self.dialogue(), self.items()
        for step in walk(steps):
            if isinstance(step, Page):
                problems += self._check_page(where, step.text, step.face, step.voice)
                for choice in step.choices:
                    if choice.next and book.get(choice.next) is None:
                        problems.append(f"{where}: choice '{choice.label}' goes to "
                                        f"'{choice.next}', which doesn't exist")
            elif isinstance(step, Action):
                name, args = step.name, step.args
                if name == "warp":
                    room = rooms.get(args["room"])
                    if room is None:
                        problems.append(f"{where}: warps to room '{args['room']}', "
                                        "which doesn't exist")
                    elif args["spawn"] not in room.spawns:
                        problems.append(f"{where}: warps to spawn '{args['spawn']}', but room "
                                        f"'{args['room']}' has no such spawn")
                elif name in ("give", "take", "equip") and args["item"] not in items:
                    problems.append(f"{where}: item '{args['item']}' isn't in items.json")
                elif name == "equip" and not items.get(args["item"]).equippable:
                    problems.append(f"{where}: equips '{args['item']}', which isn't a weapon "
                                    "or armor")
                elif name == "sound" and self.sound(args["name"]) is None:
                    problems.append(f"{where}: sound '{args['name']}' not found "
                                    f"(sounds/{args['name']}.wav or .ogg)")
                elif name == "music" and args["name"] and not self._music_exists(args["name"]):
                    problems.append(f"{where}: music '{args['name']}' not found "
                                    f"(music/{args['name']}.ogg)")
                elif name in ("recruit", "dismiss") and args["who"] not in self.companions():   # (20b)
                    problems.append(f"{where}: {name}s '{args['who']}', but there's no companions/{args['who']}.json")
                elif name in ("goto", "run") and book.get(args["script"]) is None:
                    problems.append(f"{where}: {name} '{args['script']}', which doesn't exist")
                elif name == "battle":
                    battles = self.battles()
                    if "battle" in args and args["battle"] not in battles.battles:
                        problems.append(f"{where}: battle '{args['battle']}' doesn't exist "
                                        f"(battles/{args['battle']}.json)")
                    for enemy in args.get("enemies", []):
                        if enemy not in battles.enemies:
                            problems.append(f"{where}: enemy '{enemy}' doesn't exist (enemies/{enemy}.json)")
                elif name == "shop" and not args.get("server") and self.shops().get(args["shop"]) is None:
                    problems.append(f"{where}: shop '{args['shop']}' doesn't exist (shops/{args['shop']}.json)")
        return list(dict.fromkeys(problems))  # the same problem once, not once a page

    def _check_companions(self):
        """(20b) Problems with what companions point at: looks, faces, voices, weapons, scripts, rooms."""
        problems, items, rooms = [], self.items(), set(self.room_ids())
        for who in self.companions():
            where = f"companions/{who.id}.json"
            if self.sheet(who.sprite)[0] is None:
                problems.append(f"{where}: sprite '{who.sprite}' not found (sprites/{who.sprite}.png)")
            problems += self._check_page(where, "", who.face, who.voice)
            for slot in ("weapon", "armor"):
                item = who.start.get(slot)
                if item and (item not in items or items.get(item).type != slot):
                    problems.append(f"{where}: starts with '{item}', which isn't a{'n' if slot == 'armor' else ''} {slot} in items.json")
            if isinstance(who.talk, str) and self.dialogue().get(who.talk) is None:
                problems.append(f"{where}: script '{who.talk}' doesn't exist")
            problems += [f"{where}: spell '{s}' isn't one of the game's" for s in who.spells if s not in SPELLS]
            problems += [f"{where}: attack '{a}' isn't in patterns/, nor one of the game's"   # (20.5b)
                         for a in who.attacks if a not in self.battles().patterns]
            problems += [f"{where}: comments on room '{r}', which doesn't exist"
                         for r in sorted({r for c in who.comments for r in c.rooms} - rooms)]
        return problems

    def _check_enemies(self):
        """Problems with what enemies point at (16a): items they drop or ACTs give, their
        sounds, voice and music."""
        problems, items = [], self.items()
        for enemy in self.battles().enemies.values():
            where = f"enemies/{enemy.id}.json"
            for drop in enemy.drops:
                if drop.item not in items:
                    problems.append(f"{where}: drops '{drop.item}', which isn't in items.json")
            for act in enemy.acts:
                for kind, value in act.effects:
                    if kind in ("give", "take") and value not in items:
                        problems.append(f"{where}: act \"{act.name}\" {kind}s '{value}', which isn't in items.json")
            for key, name in enemy.sounds.items():
                found = self.voice(name) if key == "voice" else self.sound(name)
                if found is None:
                    folder = "voices" if key == "voice" else "sounds"
                    problems.append(f"{where}: {key} sound '{name}' not found ({folder}/{name}.wav or .ogg)")
            if enemy.music and not self._music_exists(enemy.music):
                problems.append(f"{where}: music '{enemy.music}' not found (music/{enemy.music}.ogg)")
        return problems

    def _check_transitions(self):
        """(19b) Problems with the manifest's "transitions", the battles' picks, and the world's
        own transitions/ (their files, and the sounds they play)."""
        problems: list = []
        book = self.transition_book()
        raw = self.info.transitions
        if raw is not None and not isinstance(raw, dict):
            problems.append("manifest.json: \"transitions\" must be an object (moment: transition name)")
        elif isinstance(raw, dict):
            for moment, name in raw.items():
                if moment not in TRANSITION_MOMENTS:
                    problems.append(f"manifest.json: \"transitions\" has '{moment}'; the moments are "
                                    f"{', '.join(TRANSITION_MOMENTS)}")
                elif not isinstance(name, str) or not _ID.fullmatch(name) or not book.has(name):
                    problems.append(f"manifest.json: the transition for {moment}, {name!r}, isn't there "
                                    f"(the game's {TRANSITION_DEFAULTS[moment]} is used)")
        for battle in self.battles().battles.values():
            for which in ("start_transition", "end_transition"):
                name = getattr(battle, which, None)
                if name and not book.has(name):
                    problems.append(f"battles/{battle.id}.json: {which} '{name}' isn't there "
                                    "(the world's is used)")
        folder = self.root / "transitions"
        if folder.is_dir():
            path: Path
            for path in sorted(folder.glob("*.json")):
                transition = book.get(path.stem)
                for sound in transition.sounds if transition is not None else ():
                    if self.sound(sound[1]) is None:
                        problems.append(f"transitions/{path.name}: sound '{sound[1]}' isn't in sounds/ "
                                        "or the game's")
        return problems + book.problems

    def _check_shops(self):
        """Problems with the world's shops (16d): their files, and the items, looks and sounds
        they point at."""
        book, items = self.shops(), self.items()
        problems = list(book.problems)
        for shop_id, shop in book.shops.items():
            where = f"shops/{shop_id}.json"
            for line in shop.get("sells", []) + shop.get("buy_prices", []):
                if line["item"] not in items:
                    problems.append(f"{where}: '{line['item']}' isn't in items.json")
            look = shop.get("look")
            if look and not look.startswith("~") and self.sheet(look)[0] is None:
                problems.append(f"{where}: the shopkeeper's look '{look}' isn't there (sprites/{look}.png)")
            if shop.get("background") and not (self.root / "backgrounds" / f"{shop['background']}.png").is_file():
                problems.append(f"{where}: background '{shop['background']}' not found "
                                f"(backgrounds/{shop['background']}.png)")
            if shop.get("music") and not self._music_exists(shop["music"]):
                problems.append(f"{where}: music '{shop['music']}' not found (music/{shop['music']}.ogg)")
            voice = shop.get("voice")
            if voice and voice != DEFAULT_VOICE and self.voice(voice) is None:
                problems.append(f"{where}: voice '{voice}' not found (voices/{voice}.wav or .ogg)")
        return problems

    def _check_page(self, where, text, face, voice):
        problems = [f"{where}: {warning}" for warning in parse_markup(text)[1]]
        if face and self.face(face) is None:
            problems.append(f"{where}: portrait '{face}' not found (faces/{face}.png)")
        # Only voices the world names itself; the game's default is the game's business
        if voice and voice != DEFAULT_VOICE and self.voice(voice) is None:
            problems.append(f"{where}: voice '{voice}' not found (voices/{voice}.wav or .ogg)")
        return problems

    # --- Dialogue, portraits, voices, sprites ---

    def dialogue(self):
        """The world's scripts (dialogue/*.json and scripts/*.json), loaded once."""
        if self._dialogue is None:
            self._dialogue = DialogueBook(self.root)
            for who in self.companions():   # (20c: made in Create > Companions)
                self.add_talks(who, self._dialogue.problems)
            for who in self.companions():   # (20b) what they say when they're talked to
                if isinstance(who.talk, list):
                    steps = ScriptReader(self._dialogue.problems).steps(who.talk, f"companions/{who.id}.json: \"talk\"")[0]
                    for step in walk(steps):
                        if isinstance(step, Page) and step.companion is None and step.face is None:
                            step.companion = who.id
                            step.voice = "" if step.voice == DEFAULT_VOICE else step.voice
                    self._dialogue.scripts[who.script] = steps
        return self._dialogue

    def add_talks(self, who, problems=None, player=""):
        """(20c) A companion's talks (companions.Talk) as scripts: <its base>-<talk>-<page>. Every page has
        a face and a voice of its own, or theirs. player: whose it is, for one a player made."""
        import placelib
        book: Any = self._dialogue
        if book is None:
            return   # (dialogue() adds the world's; players' own come after it's read)
        reader = ScriptReader([] if problems is None else problems)
        for n, talk in enumerate(who.talks):
            pages = [dict(page, **{} if page.get("companion") else
                          {"face": page.get("face") or who.face, "voice": page.get("voice", who.voice)}) for page in talk.pages]
            if who.own:
                pages = [dict(page, text=own_words(page["text"], player, markup=True),
                              choices=[dict(c, text=c["text"].replace("{player}", player)) for c in page.get("choices", ())]) for page in pages]
            for name, raw in placelib.talk_scripts(f"{who.base}-{n}", {"pages": pages}).items():
                book.scripts[name] = reader.steps(raw, f"companions/{who.id}.json: talk {n + 1}")[0]

    def items(self):
        """The world's items (items.json), loaded once."""
        if self._items is None:
            self._items = ItemBook(self.root)
        return self._items

    def shops(self):
        """(16d) The world's shops (shops/*.json), loaded once (shoplib.py)."""
        if self._shops is None:
            import shoplib
            self._shops = shoplib.ShopBook(self.root)
        return self._shops

    def shop(self, shop_id, server=False):
        """(16d) A shop by id: the world's, or (server) the server's own; None if missing."""
        return self.server_shops.get(shop_id) if server else self.shops().get(shop_id)

    def stat_rules(self):
        """How stats work here (stats.json), loaded once."""
        if self._stats is None:
            self._stats = StatRules.load(self.root, self.items())
            self._stats.companions = self.companions()   # (20b: a player's state makes theirs from it)
        return self._stats

    def companions(self) -> Any:
        """(20b) The world's companions (companions/*.json), loaded once (companions.py)."""
        if self._companions is None:
            self._companions = CompanionBook(self.root, getattr(self.info, "own_companions", True))
        return self._companions

    def battles(self):
        """The world's enemies and battles (enemies/, battles/, and the manifest's "battles"
        settings), loaded once (battle.py)."""
        if self._battles is None:
            self._battles = BattleBook(self.root, self.info.battles)
        return self._battles

    def transition_book(self):
        """(19b) The world's transitions/ and the game's own (transitions.py), loaded as they're asked for."""
        if self._transitions is None:
            self._transitions = TransitionBook(self.root)
        return self._transitions

    def transition_default(self, moment):
        """(19b) The name the manifest's "transitions" picks for a moment ("warp", "battle_start",
        "battle_end", "join"), or the game's default."""
        chosen = self.info.transitions.get(moment) if isinstance(self.info.transitions, dict) else None
        return chosen if isinstance(chosen, str) and _ID.fullmatch(chosen) else TRANSITION_DEFAULTS[moment]

    def transition(self, moment, name=None):
        """(19b) The Transition to play for a moment: `name` (a battle's own pick, say), else the
        world's default for it, else the game's. One that can't be used falls back (the
        book's problems and the console say why); None only if even the game's is missing."""
        book = self.transition_book()
        for choice in (name, self.transition_default(moment), TRANSITION_DEFAULTS[moment]):
            if choice:
                found = book.get(choice)
                if found is not None:
                    return found
        return None

    def checker(self):
        """What looks and voices are allowed here (the manifest's "characters" rule)."""
        if self._checker is None:
            rule, self._rule_problems = parse_rule(self.info.characters)
            self._checker = Checker(rule, self.root)
        return self._checker

    def new_state(self):
        """A fresh GameState for a character arriving here for the first time."""
        return GameState(self.stat_rules())

    def sound(self, name):
        """A sound effect's file: sounds/<name> in the world, else Assets/Audio/SFX."""
        return self._audio_file(name, ("sounds",), SFX_DIR, SOUND_EXTENSIONS)

    def music(self, name):
        """A track for play_music: the world's music/<name> file, or the name itself so
        the game's own Music folder is searched."""
        return self._audio_file(name, ("music",), None, MUSIC_EXTENSIONS) or name

    def _music_exists(self, name):
        return self._audio_file(name, ("music",), MUSIC_DIR, MUSIC_EXTENSIONS) is not None

    def has_music(self, name):
        """(19e fix 1) Is there a track by this name: the world's music/, or the game's?"""
        return self._music_exists(name)

    def _audio_file(self, name, folders, fallback, extensions):
        if not isinstance(name, str) or not _ID.fullmatch(name):
            return None
        bases = [self.root / f for f in folders] + ([fallback] if fallback else [])
        for base in bases:
            for ext in extensions:
                path = base / f"{name}{ext}"
                if path.is_file():
                    return path
        return None

    def face(self, name: Any):
        """A portrait: faces/<name>.png in the world, else Assets/Faces. None if missing.
        (20c) "~<fingerprint>:<name>": one of a shared set."""
        if isinstance(name, str) and name.startswith("~"):
            if name not in self._small:
                folder: Any = self._shared("portraits", name[:65])
                if folder is None or not _ID.fullmatch(name[66:]):
                    return None   # (not here yet)
                self._small[name] = self._load_small(folder / f"{name[66:]}.png", "a shared face")
            return self._small[name]
        return self._small_image("faces", FACES_DIR, name)

    def sheet(self, name):
        """A character's look (sprites.Sheet): sprites/<name>.json with its PNG, or a plain
        sprites/<name>.png, in the world, else in Assets/Sprites (then Assets/Objects, the
        game's looks for things in rooms, 16c). Returns (Sheet or None, problems)."""
        if name in self._sheets:
            return self._sheets[name]
        result = None, []
        if isinstance(name, str) and name.startswith("~"):   # (16c.5) a look shared by fingerprint
            path = self.shared_look(name[1:]) if self.shared_look is not None else None
            if path is None:   # (20c)
                path = self._shared("look", name)
            if path is None:
                return None, []   # (not here yet: asked for, and tried again when it comes)
            try:
                result = load_sheet(path)
            except SpriteError as err:
                result = None, [f"a shared look: {err}"]
            self._sheets[name] = result
            return result
        if isinstance(name, str) and _ID.fullmatch(name):
            for base in (self.root / "sprites", SPRITES_DIR, OBJECTS_DIR):
                try:
                    if (base / f"{name}.json").is_file():
                        result = load_sheet(base / f"{name}.json")
                    elif (base / f"{name}.png").is_file():
                        result = load_image_sheet(base / f"{name}.png"), []
                    else:
                        continue
                except SpriteError as err:
                    result = None, [f"sprites/{err}"]
                break
        self._sheets[name] = result
        return result

    def voice(self, name):
        """A voice blip's file: voices/<name> in the world, else Assets/Audio/Voices.
        (20c) "~<fingerprint>": a shared one."""
        if isinstance(name, str) and name.startswith("~"):
            return self._shared("voice", name)
        if not isinstance(name, str) or not _ID.fullmatch(name):
            return None
        for folder in (self.root / "voices", VOICES_DIR):
            for ext in SOUND_EXTENSIONS:
                path = folder / f"{name}{ext}"
                if path.is_file():
                    return path
        return None

    def _small_image(self, folder, fallback, name):
        key = (folder, name)
        if key in self._small:
            return self._small[key]
        image = None
        if isinstance(name, str) and _ID.fullmatch(name):
            for base in (self.root / folder, fallback):
                path = base / f"{name}.png"
                if path.is_file():
                    image = self._load_small(path, f"{self.info.name}: {folder}/{name}.png")
                    break
        self._small[key] = image
        return image

    @staticmethod
    def _load_small(path, where):
        try:
            if path.stat().st_size > MAX_SMALL_IMAGE_BYTES:
                raise ValueError("file is too large")
            loaded = pygame.image.load(str(path)).convert_alpha()
            if max(loaded.get_size()) > MAX_SMALL_IMAGE_SIDE:
                raise ValueError(f"larger than {MAX_SMALL_IMAGE_SIDE} pixels")
            return loaded
        except (pygame.error, OSError, ValueError) as err:
            print(f"[world] {where}: can't use it ({err})")
            return None

    def _shared(self, kind, name) -> Any:
        """(20c) The path of something shared by its fingerprint ("~<fingerprint>"), or None."""
        return self.shared_files(kind, name[1:]) if self.shared_files is not None else None

    def music_for(self, room):
        """What should play in a room: None = keep the current track, "" = silence,
        a Path to the world's own file, or a name for the game's Music folder."""
        name = room.properties.get("music")
        if name is None:
            return None
        if not isinstance(name, str) or (name and not _ID.fullmatch(name)):
            print(f"[world] rooms/{room.id}.tmj: music {name!r} isn't a plain track name")
            return None
        if name == "":
            return ""
        return self.music(name)

    # --- Tile images ---

    def tile_image(self, tileset, local_id, flags):
        key = (tileset.image, local_id, flags)
        image = self._tiles.get(key)
        if image is None:
            sheet = self.tile_sheet(tileset)
            image = sheet.subsurface(tileset.source_rect(local_id))
            if flags & FLIP_D:  # Tiled order: diagonal flip (transpose) first, then H, then V
                image = pygame.transform.flip(pygame.transform.rotate(image, 90), False, True)
            if flags & (FLIP_H | FLIP_V):
                image = pygame.transform.flip(image, bool(flags & FLIP_H), bool(flags & FLIP_V))
            self._tiles[key] = image
        return image

    def tile_sheet(self, tileset) -> Any:
        sheet = self._images.get(tileset.image)
        if sheet is not None:
            return sheet
        where = tileset.image.relative_to(self.root).as_posix()
        if tileset.image.stat().st_size > MAX_IMAGE_BYTES:
            raise WorldError(f"{self.info.name}: {where} is too large")
        try:
            sheet = pygame.image.load(str(tileset.image)).convert_alpha()
        except (pygame.error, OSError) as err:
            raise WorldError(f"{self.info.name}: can't load {where} ({err})") from None
        width, height = sheet.get_size()
        if max(width, height) > MAX_IMAGE_SIDE:
            raise WorldError(f"{self.info.name}: {where} is larger than "
                             f"{MAX_IMAGE_SIDE}x{MAX_IMAGE_SIDE}")
        x, y, w, h = tileset.source_rect(tileset.tilecount - 1)
        if x + w > width or y + h > height:
            raise WorldError(f"{self.info.name}: {where} is {width}x{height}, too small for "
                             f"{tileset.tilecount} tiles of {tileset.tile_w}x{tileset.tile_h} "
                             f"in {tileset.columns} columns")
        self._images[tileset.image] = sheet
        return sheet


class Room:
    """One room, ready to play: drawable layers, collision, spawns and warps."""

    def __init__(self, world, room_id, tmap):
        self.world = world
        self.id = room_id
        self.cols, self.rows = tmap.width, tmap.height
        self.tile_w, self.tile_h = tmap.tile_w, tmap.tile_h
        self.width = tmap.width * tmap.tile_w      # in art pixels
        self.height = tmap.height * tmap.tile_h
        self.background = tmap.background or (0, 0, 0)
        self.properties = tmap.properties
        self.tmap = tmap
        where = f"{world.info.name}: rooms/{room_id}.tmj"

        self.below, self.above = [], []            # TileLayers to draw
        self.solid = bytearray(self.cols * self.rows)
        self.walls = []                            # pygame.Rects from wall objects
        self.wall_objects = []                     # (16c.5) the wall objects themselves (F finds them)
        self.object_walls = []                     # (object, Rect): solid things with an "if"
        self.spawns, self.warps, self.objects = {}, [], []
        self.talkables = []                        # objects with "text" or "dialogue"
        self.npcs = []                             # (object, sprite Surface) to draw
        self.effects = []                          # (19d) (object, effect, layer): effects going on here
        self.triggers = []
        self.conditions = {}                       # id(object) -> its compiled "if"
        self.problems = []                         # for World.check()
        self.no_battles = areas.battles_off(tmap.properties.get("no_battles"))   # (19f.3)
        on_enter = tmap.properties.get("on_enter")
        self.on_enter = on_enter if isinstance(on_enter, str) and on_enter else None

        for layer in tmap.layers:
            if isinstance(layer, TileLayer):
                self._add_tile_layer(layer)
            elif isinstance(layer, ObjectLayer):
                for obj in layer.objects:
                    self._add_object(obj, layer, where)

        # The largest tile, so drawing can include tiles that stick out of their cell
        self._overhang_cols = max((ts.tile_w - 1) // self.tile_w for ts in tmap.tilesets) \
            if tmap.tilesets else 0
        self._overhang_rows = max((ts.tile_h - 1) // self.tile_h for ts in tmap.tilesets) \
            if tmap.tilesets else 0

        # Load every tileset image now, so a broken one fails here, not mid-game
        for ts in tmap.tilesets:
            world.tile_sheet(ts)

    def _add_tile_layer(self, layer):
        if layer.visible and layer.opacity > 0:
            (self.above if layer.properties.get("above") is True else self.below).append(layer)
        all_solid = layer.properties.get("collision") is True
        for i, gid in enumerate(layer.gids):
            if gid and (all_solid or self.tmap.tile_properties(gid).get("solid") is True):
                self.solid[i] = 1

    def _add_object(self, obj, layer, where):
        cls = obj.cls.lower()
        if not cls and layer.name.split("/")[-1].lower() == "collision":
            cls = "wall"
        label = f"{where}: {cls or 'object'} '{obj.name or obj.id}'"
        if "if" in obj.properties:
            try:
                self.conditions[id(obj)] = compile_condition(obj.properties["if"])
            except ConditionError as err:
                self.problems.append(f"{label}: \"if\" {err}")

        if cls == "wall":
            if obj.shape not in ("rect", "ellipse") or obj.rotation:
                print(f"[world] {label}: only unrotated rectangles can be walls; skipped")
                return
            self.walls.append(_rect(obj))
            self.wall_objects.append(obj)
        elif cls == "spawn":
            if not obj.name:
                print(f"[world] {label}: spawns need a name; skipped")
                return
            facing = obj.properties.get("facing", "down")
            if facing not in FACINGS:
                print(f"[world] {label}: facing {facing!r} isn't one of {', '.join(FACINGS)}")
                facing = "down"
            if obj.name in self.spawns:
                print(f"[world] {label}: there's already a spawn with this name; skipped")
                return
            x, y = obj.x + obj.width / 2, obj.y + obj.height / 2
            self.spawns[obj.name] = Spawn(obj.name, x, y, facing)
        elif cls == "warp":
            room, spawn = obj.properties.get("room"), obj.properties.get("spawn")
            if obj.shape != "rect" or obj.rotation or obj.width <= 0 or obj.height <= 0:
                print(f"[world] {label}: warps must be unrotated rectangles; skipped")
            elif not isinstance(room, str) or not isinstance(spawn, str) or not room or not spawn:
                print(f"[world] {label}: warps need string properties 'room' and 'spawn'; skipped")
            else:
                self.warps.append(Warp(obj.name or str(obj.id), _rect(obj), room, spawn, obj))
                pick = obj.properties.get("transition")   # (19e) the warp's own transition
                if pick is not None and not (isinstance(pick, str) and self.world.transition_book().has(pick)):
                    self.problems.append(f"{label}: transition {pick!r} isn't one of the world's or the "
                                         "game's; the world's for warps plays instead")
        elif cls == areas.TRAVEL_CLASS:   # (19f.3)
            self._add_travel(obj, label)
        elif cls in areas.GAME_CLASSES:   # (19f.3) a game's sign, a seat, a hiding spot
            thing, does = obj.properties.setdefault("ref", areas.ref(obj.id, "map")), areas.GAME_CLASSES[cls]
            if does == "game" and obj.properties.get("game") not in areas.GAMES:
                self.problems.append(f"{label}: \"game\" must be one of {', '.join(areas.GAMES)}")
                return
            name = f"{cls}-{self.id}-{obj.layer}-{obj.id}"[:64]
            self.world.dialogue().scripts[name] = ScriptReader(self.problems).steps([{"do": does, does: thing}], label)[0]
            obj.properties["dialogue"] = name
            if does != "game":
                obj.properties.setdefault("hint", False)   # (no Z over every chair; hide and seek shows its own)
            self._add_thing(obj, label)
        elif cls == "effect":   # (19d) one of the game's effects, at a point, while you're here
            effect, placed = obj.properties.get("effect"), _placed()
            if effect not in placed.ROOM_EFFECTS:
                self.problems.append(f"{label}: \"effect\" must be one of {', '.join(placed.ROOM_EFFECTS)}")
            elif len(self.effects) >= placed.MAX_ROOM_EFFECTS:
                self.problems.append(f"{label}: a room has at most {placed.MAX_ROOM_EFFECTS} effects; it's left out")
            else:
                layer_name = "under" if obj.properties.get("layer") == "under" else "over"
                self.effects.append((obj, effect, layer_name))
        elif cls == "trigger":
            script = obj.properties.get("script")
            if obj.shape != "rect" or obj.rotation or obj.width <= 0 or obj.height <= 0:
                self.problems.append(f"{label}: triggers must be unrotated rectangles")
            elif not isinstance(script, str) or not script:
                self.problems.append(f"{label}: triggers need a string property 'script'")
            else:
                self.triggers.append(Trigger(obj.name or str(obj.id), _rect(obj), script,
                                             obj.properties.get("once") is True, obj))
        else:
            self._add_thing(obj, label)

    def _add_travel(self, obj, label):
        """(19f.3) A travel door: its Z opens the list, and there's a spot to come out at in
        front of it."""
        props = obj.properties
        locked, text = props.get("locked"), props.get("lock_text")
        steps = [{"do": "travel"}]
        if isinstance(locked, str) and locked:
            steps = [{"if": locked, "then": steps, "else": [text if isinstance(text, str) and text else "* It's locked."]}]
        name = f"travel-{self.id}-{obj.layer}-{obj.id}"[:64]
        self.world.dialogue().scripts[name] = ScriptReader(self.problems).steps(steps, label)[0]
        props["dialogue"] = name
        spawn = props.get("travel_spawn") or areas.spawn_name(obj.id, "map")
        self.spawns.setdefault(spawn, Spawn(spawn, obj.x + obj.width / 2, obj.y + obj.height + 10, "down"))
        self._add_thing(obj, label)

    def active(self, obj, state):
        """Is this object here right now? (Its "if" condition holds, or it has none; a
        placed enemy that comes back after some minutes is back.)"""
        if self.no_battles and "enemies" in self.no_battles and obj.properties.get("enemy") is True:
            return False   # (19f.3: a room without enemies)
        if not state.check(self.conditions.get(id(obj))):
            return False
        if "again_flag" not in obj.properties:
            return True
        back = _placed().back_yet(obj, state)
        return not back if obj.properties.get("while_gone") else back   # (16c.5: an open chest that refills)

    def _add_thing(self, obj, label):
        """Signs, characters and anything else: what it says, looks like and blocks."""
        self.objects.append(obj)
        props = obj.properties
        if "text" in props or "dialogue" in props:
            self.talkables.append(obj)
        sprite_name = props.get("sprite")
        if sprite_name is not None:
            sheet, problems = self.world.sheet(sprite_name)
            self.problems += [f"{label}: {problem}" for problem in problems]
            if sheet is None and not problems:
                self.problems.append(f"{label}: sprite {sprite_name!r} not found "
                                     f"(sprites/{sprite_name}.png)")
            elif sheet is not None:
                self.npcs.append((obj, sheet))   # (object, sprites.Sheet) to draw
        solid = props.get("solid", sprite_name is not None)
        if solid is True:
            if obj.shape in ("rect", "ellipse", "tile") and not obj.rotation \
                    and obj.width > 0 and obj.height > 0:
                self.object_walls.append((obj, _rect(obj)))
            else:
                self.problems.append(f"{label}: only unrotated rectangles can be solid")

    # --- Collision ---

    def blocked(self, left, top, right, bottom, is_present=None):
        """Solid rectangles touching the box (in art pixels), as (l, t, r, b) tuples.
        is_present(obj) says whether a solid object is there right now (default: yes)."""
        hits = []
        c0 = max(int(left // self.tile_w), 0)
        c1 = min(int((right - 1e-9) // self.tile_w), self.cols - 1)
        r0 = max(int(top // self.tile_h), 0)
        r1 = min(int((bottom - 1e-9) // self.tile_h), self.rows - 1)
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                if self.solid[row * self.cols + col]:
                    x, y = col * self.tile_w, row * self.tile_h
                    hits.append((x, y, x + self.tile_w, y + self.tile_h))
        walls = self.walls + [rect for obj, rect in self.object_walls
                              if is_present is None or is_present(obj)]
        for wall in walls:
            if wall.left < right and left < wall.right and wall.top < bottom and top < wall.bottom:
                hits.append((wall.left, wall.top, wall.right, wall.bottom))
        return hits

    # --- Drawing ---

    def draw(self, surface, cam_x, cam_y, above=False):
        """Draw the layers under (or over) the player. cam is the view's top-left in the room."""
        view_w, view_h = surface.get_size()
        c0 = max(cam_x // self.tile_w - self._overhang_cols, 0)
        c1 = min((cam_x + view_w) // self.tile_w + 1, self.cols)
        r0 = max(cam_y // self.tile_h, 0)
        r1 = min((cam_y + view_h) // self.tile_h + 1 + self._overhang_rows, self.rows)

        for layer in (self.above if above else self.below):
            target = surface
            if layer.opacity < 1:
                target = pygame.Surface((view_w, view_h), pygame.SRCALPHA)
            ox = round(layer.offset[0]) - cam_x
            oy = round(layer.offset[1]) - cam_y
            gids = layer.gids
            for row in range(r0, r1):
                base = row * self.cols
                cell_bottom = (row + 1) * self.tile_h + oy
                for col in range(c0, c1):
                    gid = gids[base + col]
                    if not gid:
                        continue
                    bare = gid & GID_MASK
                    ts = self.tmap.tileset_for(bare)
                    image = self.world.tile_image(ts, bare - ts.firstgid, gid & ~GID_MASK)
                    target.blit(image, (col * self.tile_w + ox, cell_bottom - image.get_height()))
            if target is not surface:
                target.set_alpha(round(layer.opacity * 255))
                surface.blit(target, (0, 0))


def _rect(obj):
    return pygame.Rect(round(obj.x), round(obj.y), round(obj.width), round(obj.height))


def _placed():
    import placelib
    return placelib
