"""(19f.3) The world's own characters on a server where players act as them.

The server's rules can say, for each of the world's characters: Show (the default), Hide, or
Step aside (gone while the player who acts as them is online; staff say who that is).
Scenery and anyone the staff didn't pick stay as they are.

    "people": {"susie": {"mode": "hide"},
               "ralsei": {"mode": "aside", "player": "<player id>", "name": "Sam"}}

A character is something with a look and a name, in any room; its name (key()) is what the
rules go by, so one entry covers it everywhere.

    listed(root)              # [Character(key, name, rooms, talks)] the world has
    clean(raw, problems)      # the rules' "people", checked
    gone(people, online)      # the keys that aren't there now (online: player ids)

No pygame: the server uses it too.
"""
import re
from dataclasses import dataclass, field
from typing import Any

import areas

MODES = ("show", "hide", "aside")
MODE_NAMES = {"show": "Show", "hide": "Hide", "aside": "Step aside"}
MAX_PEOPLE = 200
GAME_CLASSES = tuple(areas.GAME_CLASSES)
_PLAYER_ID = re.compile(r"[0-9a-f]{24}")


def key(name):
    """What the rules call a character: its name in small letters, "" if it has none."""
    return " ".join(name.split()).lower()[:64] if isinstance(name, str) else ""


@dataclass
class Character:
    key: str
    name: str
    rooms: set = field(default_factory=set)
    talks: bool = False


def listed(root):
    """The characters a world has, those that talk first, A to Z."""
    found = {}

    def add(name, room, talks):
        k = key(name)
        if k:
            who = found.setdefault(k, Character(k, " ".join(name.split())[:64]))
            who.rooms.add(room)
            who.talks = who.talks or talks
    rooms_dir = root / "rooms"
    path: Any
    for path in sorted(rooms_dir.glob("*.tmj")) if rooms_dir.is_dir() else ():
        data = areas.read_json(path) or {}
        for obj in areas.all_objects(data.get("layers")):
            props = areas.properties_of(obj)
            if isinstance(props.get("sprite"), str) and str(obj.get("type") or obj.get("class") or "").lower() not in GAME_CLASSES + (areas.TRAVEL_CLASS,):
                add(obj.get("name"), path.stem, "dialogue" in props or "text" in props)
        placed = areas.read_json(root / "placed" / f"{path.stem}.json") or {}
        for thing in placed.get("things") or () if isinstance(placed.get("things"), list) else ():
            if isinstance(thing, dict) and thing.get("kind") in ("person", "shop"):
                add(thing.get("name") or thing.get("id"), path.stem, True)
    return sorted(found.values(), key=lambda c: (not c.talks, c.key))


def clean(raw, problems):
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append('"people" must be an object')
        return {}
    out = {}
    for name, entry in list(raw.items())[:MAX_PEOPLE]:
        k = key(name)
        mode = entry.get("mode") if isinstance(entry, dict) else None
        if not k or mode not in MODES:
            problems.append(f'"people": {str(name)[:30]!r} needs a "mode": "show", "hide" or "aside"')
            continue
        if mode == "show":
            continue
        out[k] = {"mode": mode}
        if mode == "aside":
            if isinstance(entry.get("player"), str) and _PLAYER_ID.fullmatch(entry["player"]):
                out[k]["player"] = entry["player"]
                out[k]["name"] = " ".join(str(entry.get("name") or "?").split())[:30]
    return out


def gone(people, online):
    """The characters who aren't there now, given who's online."""
    online = set(online)
    return sorted(k for k, entry in people.items()
                  if entry["mode"] == "hide" or (entry["mode"] == "aside" and entry.get("player") in online))


def says(entry):
    """What the rules screen says about one."""
    if not entry or entry["mode"] == "show":
        return "Shown"
    if entry["mode"] == "hide":
        return "Hidden"
    return f"Steps aside while {entry['name']} is online" if entry.get("player") else "Steps aside, but nobody plays them yet"
