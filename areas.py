"""(19f.3) Areas: named groups of a world's rooms, and the travel doors between them.

A room says which area it's in: "area" in its placed file's "room" (the room editor's Room
tab), or a string "area" map property in Tiled. Rooms that say nothing are in no area.

A travel door is a placed thing (kind "travel", placelib.py) or a Tiled object of class
"travel_door". Z on it lists the world's areas that have one; you come out at that area's own
door. In a room with no area, the door goes by the room's name.

    atlas = read(root, live)          # live: {room id: the server's live layer} (optional)
    atlas.of("field")                 # the room's area, or ""
    atlas.rooms_in("Field")           # {"field", "field_cave"}
    atlas.doors                       # [Door(area, room, spawn, locked, condition)]
    entries(atlas, state, here, ...)  # what the travel door's list shows

Which areas the list names is the world's choice: manifest.json "travel": "all" (the
default) or "visited" (the others are "???" until you've been there). Being somewhere sets
the flag been_<area> (been_flag), whichever way the world chose.

A room also says which battles can start in it: "battles" in its placed file's "room"
({"enemies": false, "friendly": false, "serious": false, "story": false}; what's left out is
as the map says), or a string "no_battles" map property in Tiled ("enemies, friendly"). All are
on unless they're turned off; a server's rules still come first. (20.5a) Where friendly battles
are off, so are serious fights, unless the room says {"serious": true}.
(20.5c) A room can be marked: {"attack": true} in its "room", or a bool "attack" map property in Tiled. Players can
attack each other there without asking (attacks.py), where serious fights are on and the server's rules allow it.

(19f.3) What games are played with is read here too, for the server (games.py): signs
(kind "game"), seats ("seat") and hiding spots ("spot"), placed, or Tiled objects of class
"game_sign", "game_seat" and "game_spot"; each goes by ref(id, source): "t5", "live-L18f" or "map-42".

No pygame here: the server reads areas and rooms' battles too.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Any

MAX_AREA = 30                    # letters in an area's name
MAX_ROOM_BYTES = 16 * 1024 * 1024
SHOWS = ("all", "visited")       # manifest "travel"
BATTLES: Any = ("enemies", "friendly", "serious", "story")   # what a room can turn off (serious: 20.5a)
BATTLE_NAMES = {"enemies": "Enemies", "friendly": "Friendly", "serious": "Serious", "story": "Story"}
NO_BATTLES = {"enemies": "There are no enemies here.", "friendly": "There are no friendly battles in this room.",
              "serious": "There are no serious fights in this room.",
              "story": "There are no battles in this room."}
GAMES = ("dodge", "chairs", "hide")                # (19f.3) what a sign can start (games.py)
GAME_CLASSES = {"game_sign": "game", "game_seat": "seat", "game_spot": "spot"}   # Tiled class -> placed kind
GAME_KINDS = tuple(GAME_CLASSES.values())
TRAVEL_CLASS = "travel_door"
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_NOT_ID = re.compile(r"[^a-z0-9]+")


def clean_area(value):
    """An area's name as it's kept: one line, at most MAX_AREA letters ("" if it isn't one)."""
    return " ".join(value.split())[:MAX_AREA].strip() if isinstance(value, str) else ""


SIDES = {"light": "Light World", "dark": "Dark World"}


def clean_side(value):
    """(19g.1) Which world a room is in: "light", "dark" or None (neither). A room says so with "world" in
    its placed file's "room" (the room editor's Room tab), or a string "world" map property in Tiled
    ("light" or "Dark World"). Walking into one puts your look in its form of that name (overworld.py)."""
    word = str(value).strip().lower().removesuffix(" world") if isinstance(value, str) else ""
    return word if word in SIDES else None


def been_flag(area):
    """The flag that remembers a character has been in an area."""
    return "been_" + (_NOT_ID.sub("_", area.lower()).strip("_") or "area")[:59]


def spawn_name(thing_id, source="placed"):
    """The spawn point in front of a travel door (Tiled's: source "map", its object id)."""
    name = f"travel-{thing_id}" if source == "placed" else f"travel-{source}-{thing_id}"
    return name[:64]


def battles_off(text):
    """The battles a "no_battles" map property turns off, as a set (or the set placelib worked out)."""
    if isinstance(text, set):
        return set(text)
    words = re.split(r"[^a-z]+", text.lower()) if isinstance(text, str) else ()
    off = set(BATTLES) if "all" in words else {kind for kind in BATTLES if kind in words}
    return off | {"serious"} if "friendly" in off else off   # (20.5a: a room without friendly battles has no serious ones)


def clean_battles(raw):
    """A placed layer's "battles", checked: {kind: True or False}."""
    return {kind: raw[kind] for kind in BATTLES if isinstance(raw.get(kind), bool)} if isinstance(raw, dict) else {}


def with_battles(off: Any, change):
    """The set of battles that are off, after a layer's "battles" on top of it. (20.5a) Serious fights
    go with friendly battles, unless the layer says something about them too."""
    if "friendly" in change and "serious" not in change:
        change = dict(change, serious=change["friendly"])
    return {kind for kind in BATTLES if not change.get(kind, kind not in off)}


def clean_attack(value):
    """(20.5c) Whether a room is marked as one where players can attack each other: True, False, or None (it doesn't say)."""
    return value if isinstance(value, bool) else None


def ref(thing_id, source="placed"):
    """What a sign, a seat or a hiding spot is called in its room, wherever it was made."""
    return (f"{thing_id}" if source == "placed" else f"{source}-{thing_id}")[:64]


def show_mode(manifest_value):
    return manifest_value if manifest_value in SHOWS else "all"


@dataclass
class Door:
    area: str
    room: str
    spawn: str
    locked: str = ""             # a flag: locked until it's set
    condition: object = None     # its "if": only there while it holds


@dataclass
class Sign:
    """Where a game is started, joined and its winners are listed."""
    room: str
    id: str
    x: float
    y: float
    game: str
    name: str = ""
    flag: str = ""               # what winning sets ("" : won_<game>)
    patterns: list = field(default_factory=list)   # dodge: attacks of the world's to mix in


@dataclass
class Spot:
    """A seat, or a place to hide in."""
    id: str
    x: float
    y: float
    facing: str = "down"


@dataclass
class Atlas:
    areas: dict = field(default_factory=dict)   # room id -> its area ("" for none)
    doors: list = field(default_factory=list)
    no_battles: dict = field(default_factory=dict)   # room id -> the battles that are off there
    marked: set = field(default_factory=set)         # (20.5c) the rooms that say players can attack each other there
    signs: dict = field(default_factory=dict)        # (room id, sign id) -> Sign
    seats: dict = field(default_factory=dict)        # room id -> [Spot]
    spots: dict = field(default_factory=dict)        # room id -> [Spot]
    decorations: set = field(default_factory=set)    # looks of the world's decorations (hiders can wear them)

    def of(self, room_id):
        return self.areas.get(room_id, "")

    def rooms_in(self, area):
        return {room for room, name in self.areas.items() if name == area} if area else set()

    def names(self):
        """Every area's name, A to Z."""
        return sorted({a for a in self.areas.values() if a}, key=str.lower)

    def door_area(self, room_id):
        """What a travel door in this room calls the place."""
        return self.of(room_id) or room_title(room_id)


def room_title(room_id):
    return " ".join(room_id.replace("_", " ").replace("-", " ").split()).title()[:MAX_AREA] or room_id


def read(root, live=None, placed_now=None):
    """The world's areas and travel doors, from its files (rooms/, placed/, or placed_now:
    {room id: its layer}, the room editor's unsaved ones) and a server's live layers. A file that can't be read is left out."""
    atlas, found = Atlas(), []
    rooms_dir = root / "rooms"
    path: Any
    for path in sorted(rooms_dir.glob("*.tmj")) if rooms_dir.is_dir() else ():
        room = path.stem
        if not _ID.fullmatch(room):
            continue
        data = read_json(path)
        if data is None:
            continue
        placed = (placed_now or {}).get(room) or read_json(root / "placed" / f"{room}.json") or {}
        above = (live or {}).get(room) or {}
        area = clean_area(properties_of(data).get("area"))
        off = battles_off(properties_of(data).get("no_battles"))
        attack = clean_attack(properties_of(data).get("attack"))
        hidden = set()
        for layer in (placed, above):
            about: Any = layer.get("room") if isinstance(layer.get("room"), dict) else {}
            if "area" in about:
                area = clean_area(about["area"])
            off = with_battles(off, clean_battles(about.get("battles")))
            attack = clean_attack(about.get("attack")) if clean_attack(about.get("attack")) is not None else attack
            for key, change in (layer.get("tiled") or {}).items() if isinstance(layer.get("tiled"), dict) else ():
                if isinstance(change, dict) and change.get("hidden") is True:
                    hidden.add(key)
        atlas.areas[room] = area
        if off:
            atlas.no_battles[room] = off
        if attack:
            atlas.marked.add(room)
        for obj in all_objects(data.get("layers")):
            cls = str(obj.get("type") or obj.get("class") or "").lower()
            if cls in GAME_CLASSES and str(obj.get("id")) not in hidden:
                props = properties_of(obj)
                x, y = (_number(obj.get(k)) for k in ("x", "y"))
                w, h = (_number(obj.get(k)) for k in ("width", "height"))
                _game_thing(atlas, room, GAME_CLASSES[cls], ref(obj.get("id"), "map"), x + w / 2, y + h,
                            dict(props, name=obj.get("name"), patterns=str(props.get("patterns") or "").replace(",", " ").split()))
            if str(obj.get("type") or obj.get("class") or "").lower() == TRAVEL_CLASS and str(obj.get("id")) not in hidden:
                props = properties_of(obj)
                found.append((room, spawn_name(obj.get("id"), "map"), props.get("locked"), props.get("if")))
        for source, layer in (("placed", placed), ("live", above)):
            for thing in layer.get("things") or () if isinstance(layer.get("things"), list) else ():
                if isinstance(thing, dict) and not (source == "placed" and f"p:{thing.get('id')}" in hidden):
                    if thing.get("kind") in GAME_KINDS and isinstance(thing.get("id"), str):
                        _game_thing(atlas, room, thing["kind"], ref(thing["id"], source), _number(thing.get("x")),
                                    _number(thing.get("y")), thing)
                    elif thing.get("kind") == "decoration" and isinstance(thing.get("sprite"), str) \
                            and _ID.fullmatch(thing["sprite"]):
                        atlas.decorations.add(thing["sprite"])
                if isinstance(thing, dict) and thing.get("kind") == "travel" and isinstance(thing.get("id"), str) \
                        and not (source == "placed" and f"p:{thing['id']}" in hidden):
                    found.append((room, spawn_name(thing["id"], source), thing.get("locked"), thing.get("if")))
    for room, spawn, locked, condition in found:
        atlas.doors.append(Door(atlas.door_area(room), room, spawn,
                                locked if isinstance(locked, str) and _ID.fullmatch(locked) else "", condition))
    return atlas


def attack_rooms(atlas, live=None):
    """(20.5c) The rooms where players can attack each other: marked, and with serious fights on. live: a server's live
    layers, on top of an atlas read without them."""
    marked, off = set(atlas.marked), {room: "serious" in kinds for room, kinds in atlas.no_battles.items()}
    for room, layer in (live or {}).items():
        about: Any = layer.get("room") if isinstance(layer.get("room"), dict) else {}
        said = clean_attack(about.get("attack"))
        if said is not None and room in atlas.areas:
            (marked.add if said else marked.discard)(room)
        if about.get("battles"):
            off[room] = "serious" in with_battles(atlas.no_battles.get(room, set()), clean_battles(about["battles"]))
    return {room for room in marked if not off.get(room)}


@dataclass
class Entry:
    """One line of a travel door's list."""
    area: str
    room: str = ""
    spawn: str = ""
    why: str = ""                # why it can't be picked ("" if it can): "here", "locked" or "unknown"
    players: int | None = None          # how many are there (None: not online)

    @property
    def title(self):
        return "???" if self.why == "unknown" else self.area

    @property
    def note(self):
        if self.why == "unknown":
            return "You haven't been there yet"
        count = "" if self.players is None else f"{self.players} player{'' if self.players == 1 else 's'}"
        return {"here": "You're here", "locked": "Locked"}.get(self.why, "") + \
            (f"  -  {count}" if self.why and count else count) or "Go there"


def entries(atlas, state, here, mode="all", rooms=None, check=None):
    """[Entry] for every area with a travel door that's there, A to Z ("???" ones last).
    here: the room you're in; rooms: each online player's room (None: not online);
    check(condition): whether a door's "if" holds."""
    seen, out = set(), []
    current = atlas.door_area(here)
    counts: Any = None
    if rooms is not None:
        counts = {}
        for room in rooms:
            if isinstance(room, str):
                name = atlas.door_area(room)
                counts[name] = counts.get(name, 0) + 1
    for door in atlas.doors:
        if door.condition is not None and check is not None and not check(door.condition):
            continue
        entry: Any = next((e for e in out if e.area == door.area), None)
        shut = bool(door.locked) and not state.get(door.locked)
        if entry is not None:
            if entry.why == "locked" and not shut:   # (an area with two doors: the open one)
                entry.room, entry.spawn, entry.why = door.room, door.spawn, ""
            continue
        why = "locked" if shut else ""
        if door.area == current:
            why = "here"
        elif mode == "visited" and not state.get(been_flag(door.area)):
            why = "unknown"
        out.append(Entry(door.area, door.room, door.spawn, why,
                         counts.get(door.area, 0) if counts is not None and why != "unknown" else None))
        seen.add(door.area)
    return sorted(out, key=lambda e: (e.why == "unknown", e.area.lower()))


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _game_thing(atlas, room, kind, thing_id, x, y, props: Any):
    """A sign, a seat or a hiding spot into the atlas."""
    if kind == "game":
        game = props.get("game")
        if game not in GAMES:
            return
        flag, patterns = props.get("flag"), props.get("patterns")
        name = " ".join(props["name"].split())[:MAX_AREA] if isinstance(props.get("name"), str) else ""
        atlas.signs[(room, thing_id)] = Sign(room, thing_id, x, y, game, name,
                                             flag if isinstance(flag, str) and _ID.fullmatch(flag) else "",
                                             [p for p in patterns if isinstance(p, str) and _ID.fullmatch(p)][:8]
                                             if isinstance(patterns, list) else [])
    else:
        facing = props.get("facing") if props.get("facing") in ("down", "up", "left", "right") else "down"
        (atlas.seats if kind == "seat" else atlas.spots).setdefault(room, []).append(Spot(thing_id, x, y, facing))


def read_json(path) -> Any:
    try:
        if path.stat().st_size > MAX_ROOM_BYTES:
            return None
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def properties_of(data) -> dict:
    props = data.get("properties")
    return {p.get("name"): p.get("value") for p in props if isinstance(p, dict)} if isinstance(props, list) else {}


def all_objects(layers: Any, depth=0):
    if not isinstance(layers, list) or depth > 8:
        return
    layer: Any
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        for obj in layer.get("objects") or () if isinstance(layer.get("objects"), list) else ():
            if isinstance(obj, dict):
                yield obj
        yield from all_objects(layer.get("layers"), depth + 1)
