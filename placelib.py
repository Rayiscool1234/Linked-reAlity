"""Things placed in rooms (step 16c): the room editor's layer over a room's Tiled map.

The room editor (roomeditor.py) saves one file per room, placed/<room>.json in the world,
and the game lays it over rooms/<room>.tmj when the room loads (worlds.World.room). The
Tiled map is never written to.

{
    "format": 1,
    "things": [ ... ],                 what's placed, below
    "room": {"music": "town",          optional: the room's music ("" for silence; left
             "enter": TALK,            out: the map's own), what happens on entering it, and
             "area": "Field",          (19f.3) the area it's in, for travel doors (areas.py)
             "world": "dark",          (19g.1) "light" or "dark": which outfit it puts people in
             "battles": {"enemies": false},   (19f.3) battles that can't start in it: "enemies"
                                       (they aren't there), "friendly", "story"
             "attack": true},          (20.5c) marked: players can attack each other here (areas.py)
    "tiled": {"12": {"hidden": true},  changes to things made in Tiled, by their object id:
              "14": {"x": 120, "y": 80, "sprite": "pip", "talk": {...}}}
                                       hidden, moved (the Tiled x and y), another look, other words
}

A thing is {"id": "t3", "kind": ..., "name": "Pip", "x": 120, "y": 96, "if": "met_pip", ...}.
(x, y) is where its feet stand (people, signs, chests, enemies, decorations, spawns), or a
rectangle's top-left corner with "w" and "h" (doors, triggers, walls). "if" is a condition
(gamestate.py): while it's false the thing isn't there ("!companion:dot": it's there until Dot
comes along, 20b). "name" is how scripts and the editor's list call it.

    person      "sprite" (a look), "facing", "solid" (default true) and TALK
    sign        TALK; "sprite" is optional (a sign drawn in the map needs none)
    chest       "item" and "count", and/or "money". "sprite" (default "chest": the world's
                own chest look if it has one, else the game's placeholder in Assets/Objects):
                its "closed" and "open" animations, or one picture for both. Each player
                opens it once
    door        a rectangle: "room" and "spawn" where it leads. "press": true to face it and
                press Z (otherwise you step on it); then "locked": a flag, and while it
                isn't set the door says "lock_text" (default "* It's locked."). (19e)
                "transition": the transition it plays (left out: the world's for warps)
    spawn       a point where players can appear: "facing"; doors find it by its "name"
    trigger     a rectangle you step on: TALK; "once": true for once per player
    enemy       "enemy" (one of the world's enemies) or "battle" (one of its battles);
                "sprite" (default the enemy's own look), "facing". Talking to it starts the
                battle; winning or sparing it makes it go away for that player, for good,
                or for "again" minutes
    wall        a rectangle that blocks the way
    decoration  "sprite", "solid" (default false), "layer": "under" or "over" the player
                (left out: by where it stands, like people)
    shop        (16d) a shopkeeper: "sprite", "facing", "solid" (default true), "shop" (one
                of the world's shops; with "server": true, one of the server's own, live
                only) and "intro": a page said before the shop opens (optional). Z opens it
    effect      (19d) one of the game's effects (effects.py), going on while you're in the
                room: "effect": "sparkles", "dust" or "smoke", at its x, y; "layer": "under"
                the players or "over" them (the default). Up to 16 a room. Tiled can make
                them too: a point object of class "effect" with the same properties
    travel      (19f.3) a travel door (areas.py): Z lists the world's areas that have one, and
                takes you to the one you pick. "sprite" (default "travel_door", the game's);
                "locked" and "lock_text" as a door's. You come out in front of it. Copies
                older than 19f.3 leave it out
    game        (19f.3) a sign where a game is started and joined (games.py): "game": "dodge",
                "chairs" or "hide"; "sprite" (default "game_sign"); "flag": what winning sets
                (left out: won_<game>); "patterns": attacks of the world's a dodge contest
                mixes in. Musical chairs uses the room's seats, hide and seek the sign's area
    seat        (19f.3) something to sit on (Z): "sprite" (default "stool"), "facing"
    spot        (19f.3) a place to hide in during hide and seek (Z gets in and out): "sprite"
                (default "bush")

(19d fix 1) A person, sign, chest, door, enemy or shopkeeper shows a bobbing Z over it when
you're close; "hint": false hides it (a secret). In Tiled, a "hint" property set to false.

TALK is "talk": {"pages": [...]} or "script": "<one of the world's scripts>":
    a page  {"text": "* Hi!", "face": "pip_happy", "voice": "low",
             "choices": [{"text": "Yes", "go": 2}, {"text": "No"}],
             "effects": [EFFECT, ...]}
    Pages follow on in order, unless a page has choices: "go" is the page a choice leads
    to (counted from 0; left out: the talk ends). A page's effects happen after it's read:
    {"do": "set", "flag": "x"}  {"do": "clear", "flag": "x"}  {"do": "give", "item": "key", "count": 1}
    {"do": "take", "item": "key", "count": 1}  {"do": "money", "amount": 10}  {"do": "heal"}
    {"do": "battle", "battle": "slimes"} or {"do": "battle", "enemy": "slime"}
    {"do": "warp", "room": "hall", "spawn": "start"}    (19e: and "transition": a name)
    (19e) cutscenes, each played in turn (a page waits for its moves, camera and fades):
    {"do": "move", "who": "pip", "x": 120, "y": 96}   ("who" left out: you; "run": true)
    {"do": "camera", "x": 200, "y": 120}  or "follow": "pip", or "back": true
    {"do": "fade", "color": "black"}  or "back": true      {"do": "flash", "color": "white"}
    {"do": "shake", "strength": 6}   {"do": "transition", "name": "circle"}
    {"do": "effect", "effect": "sparkles", "on": "pip"}   {"do": "wait", "seconds": 1}
    (20a) {"do": "party", "x": 80, "y": 120, "x2": 160, "y2": 120}   where the rest of a party
    stands (the second and third of them)
    (20b) {"do": "recruit", "who": "dot"}  {"do": "dismiss", "who": "dot"}   a companion joins or
    leaves (companions/dot.json). Up to 12 a page
(20b) "companion": "dot" in a page: Dot says it, if she's there; without her it's passed over.
(20a) "party": true beside "pages" makes the talk the whole party's (events.py's "party" step).

In the game, placed things become map objects like the ones made in Tiled (worlds.py) and
their talk becomes scripts (events.py) named "placed-<room>-<id>-<page>", added to the
world's dialogue. Worlds with placed things say "format_version": 2 in manifest.json, so
copies of the game older than 16c refuse them instead of showing half a world.
"""
import copy
import hashlib
import math
import re
import shutil
import time
from dataclasses import dataclass
from typing import Any

import worldfiles as wf
from areas import GAMES, TRAVEL_CLASS, battles_off, clean_area, clean_attack, clean_battles, clean_side, ref, spawn_name, with_battles
from events import ScriptReader
from tiled import MapObject, ObjectLayer

FORMAT = 1
WORLD_FORMAT = 2                 # the manifest's format_version once a world has placed things
KINDS = ("person", "sign", "chest", "door", "spawn", "trigger", "enemy", "wall", "decoration", "shop", "effect",
         "travel", "game", "seat", "spot")   # (19f.3)
HINT_KINDS = ("person", "sign", "chest", "door", "enemy", "shop", "travel", "game")   # (19d fix 1) Z can be pressed on them
KIND_NAMES = {"person": "Person", "sign": "Sign", "chest": "Chest", "door": "Door", "spawn": "Spawn point",
              "trigger": "Trigger", "enemy": "Enemy", "wall": "Wall", "decoration": "Decoration", "shop": "Shop",
              "effect": "Visual effect",   # (19d: effect; not a talk's effects)
              "travel": "Travel door", "game": "Game sign", "seat": "Seat", "spot": "Hiding spot"}
ROOM_EFFECTS = ("sparkles", "dust", "smoke")   # (19d) effects.EFFECTS (the server reads these files too)
MAX_ROOM_EFFECTS = 16
RECT_KINDS = ("door", "trigger", "wall")
TALKERS = ("person", "sign", "trigger")
FACINGS = ("down", "left", "right", "up")
LAYERS = ("under", "over")
EFFECTS = ("set", "clear", "give", "take", "money", "heal", "battle", "warp",
           "move", "camera", "fade", "flash", "shake", "transition", "effect", "wait", "party",   # (19e: cutscenes; 20a: party)
           "recruit", "dismiss")   # (20b: companions)
CUTSCENE_COLORS = ("black", "white", "red", "orange", "yellow", "green", "cyan", "blue", "purple", "pink")
CUTSCENE_EFFECTS = ("sparkles", "dust", "smoke")
MAX_WAIT = 10
MAX_THINGS = 200
MAX_PAGES = 20
MAX_CHOICES = 4
MAX_EFFECTS = 12   # (19e: 6 before)
MAX_TEXT = 300
MAX_CHOICE_TEXT = 40
MAX_NAME = 30
MAX_SIDE = 20000                 # room pixels: nothing is placed further out than this
MAX_COUNT = 99
MAX_MONEY = 999_999
MAX_AGAIN = 24 * 60              # minutes
LOCKED = "* It's locked."
CHEST_LOOK = "chest"             # Assets/Objects/chest (a placeholder, like the voices)
TRAVEL_LOOK = "travel_door"      # (19f.3) Assets/Objects/travel_door
GAME_LOOKS = {"game": "game_sign", "seat": "stool", "spot": "bush"}   # (19f.3) in Assets/Objects too
GAME_NAMES = {"dodge": "Dodge contest", "chairs": "Musical chairs", "hide": "Hide and seek"}
MAX_PICKS = 8                    # a dodge contest's attacks of the world's own
SIGN_BOX = (16, 16)
POINT_BOX = (14, 8)
MAX_NAME_ID = 64
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
FLAG_TEXT = re.compile(r"!?(companion:)?[A-Za-z0-9_-]{1,64}")   # (companion: 20b)
_SHARED_LOOK = re.compile(r"~[0-9a-f]{64}")   # (16c.5) a look shared by fingerprint, not in the world
_PLAYER_ID = re.compile(r"[0-9a-f]{24}")
_PLACED_KEY = re.compile(r"p:[A-Za-z0-9_-]{1,64}")   # (16c.5) the live layer's changes to a world's placed thing


def look_name(value):
    """A look a placed thing may use: a name (the world's or the game's), or (16c.5, live
    things) "~" and a shared look's fingerprint."""
    return isinstance(value, str) and bool(_ID.fullmatch(value) or _SHARED_LOOK.fullmatch(value))


_NEXT_OBJECT_ID = 1_000_000      # placed things' object ids start here (Tiled's are smaller)

DRAFTS = wf.Drafts("rooms", "room")


def empty() -> Any:
    return {"format": FORMAT, "things": [], "room": {}, "tiled": {}}


# --- Checking a layer (files can come from other people) ---

def check_layer(raw, where="placed"):
    """(layer, problems): a placed file, cleaned. Anything wrong is left out and said."""
    problems = []
    layer = empty()
    if not isinstance(raw, dict):
        return layer, [f"{where}: must be a JSON object"]
    if isinstance(raw.get("format"), int) and raw["format"] > FORMAT:
        return layer, [f"{where}: made by a newer version of the game (format {raw['format']})"]
    things = raw.get("things", [])
    if not isinstance(things, list):
        problems.append(f"{where}: \"things\" must be a list")
        things = []
    seen = set()
    for n, raw_thing in enumerate(things[:MAX_THINGS]):
        thing = _check_thing(raw_thing, f"{where}: thing {n + 1}", problems)
        if thing is None:
            continue
        if thing["id"] in seen:
            problems.append(f"{where}: two things have the id {thing['id']}; the second is left out")
            continue
        if thing["kind"] == "effect" and sum(t["kind"] == "effect" for t in layer["things"]) >= MAX_ROOM_EFFECTS:
            problems.append(f"{where}: at most {MAX_ROOM_EFFECTS} effects in a room; the rest are left out")
            continue
        seen.add(thing["id"])
        layer["things"].append(thing)
    if len(things) > MAX_THINGS:
        problems.append(f"{where}: only the first {MAX_THINGS} things are kept")
    room = raw.get("room", {})
    if isinstance(room, dict):
        if "music" in room:
            music = room["music"]
            if isinstance(music, str) and (music == "" or _ID.fullmatch(music)):
                layer["room"]["music"] = music
            else:
                problems.append(f"{where}: the room's music must be a track name")
        if "enter" in room:
            talk = check_talk(room["enter"], f"{where}: on entering", problems)
            if talk:
                layer["room"]["enter"] = talk
        if "area" in room:   # (19f.3; "" takes a map's own area away)
            layer["room"]["area"] = clean_area(room["area"])
        if "world" in room:   # (19g.1; "" takes a map's own away)
            layer["room"]["world"] = clean_side(room["world"]) or ""
        battles = clean_battles(room.get("battles"))   # (19f.3)
        if battles:
            layer["room"]["battles"] = battles
        if clean_attack(room.get("attack")) is not None:   # (20.5c)
            layer["room"]["attack"] = room["attack"]
    tiled = raw.get("tiled", {})
    if isinstance(tiled, dict):
        for key, change in list(tiled.items())[:MAX_THINGS]:
            if not (isinstance(key, str) and (key.isdigit() or _PLACED_KEY.fullmatch(key))
                    and isinstance(change, dict)):
                continue
            cleaned = {}
            if wf.is_yes(change.get("hidden")):
                cleaned["hidden"] = True
            x, y = to_number(change.get("x")), to_number(change.get("y"))
            if x is not None and y is not None:
                cleaned["x"], cleaned["y"] = x, y
            if look_name(change.get("sprite")):
                cleaned["sprite"] = change["sprite"]
            if "talk" in change:
                talk = check_talk(change["talk"], f"{where}: Tiled object {key}", problems)
                if talk:
                    cleaned["talk"] = talk
            if cleaned:
                layer["tiled"][key] = cleaned
    return layer, problems


def _check_thing(raw, where, problems):
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        problems.append(f"{where}: needs a \"kind\" ({', '.join(KINDS)})")
        return None
    kind = raw["kind"]
    if not isinstance(raw.get("id"), str) or not _ID.fullmatch(raw["id"]):
        problems.append(f"{where}: needs an \"id\" (letters, digits, _ and -)")
        return None
    x, y = to_number(raw.get("x")), to_number(raw.get("y"))
    if x is None or y is None:
        problems.append(f"{where}: needs numbers \"x\" and \"y\"")
        return None
    thing: Any = {"id": raw["id"], "kind": kind, "x": x, "y": y}
    name = raw.get("name")
    if isinstance(name, str) and " ".join(name.split()):
        thing["name"] = " ".join(name.split())[:MAX_NAME]
    if "if" in raw:
        cond = raw["if"]
        if isinstance(cond, str) and FLAG_TEXT.fullmatch(cond.strip()):
            thing["if"] = cond.strip()
        elif cond not in (None, ""):
            problems.append(f"{where}: \"if\" must be a flag, or ! and a flag")
    if kind in RECT_KINDS:
        w, h = to_number(raw.get("w")), to_number(raw.get("h"))
        thing["w"] = min(MAX_SIDE, max(4, w if w is not None else 16))
        thing["h"] = min(MAX_SIDE, max(4, h if h is not None else 16))
    if look_name(raw.get("sprite")):
        thing["sprite"] = raw["sprite"]
    if isinstance(raw.get("by"), str) and _PLAYER_ID.fullmatch(raw["by"]):   # (16c.5) who placed it, live
        thing["by"] = raw["by"]
        by_name = raw.get("by_name")
        thing["by_name"] = " ".join(by_name.split())[:MAX_NAME] if isinstance(by_name, str) else "?"
        if isinstance(raw.get("at"), (int, float)) and not isinstance(raw.get("at"), bool):
            thing["at"] = int(raw["at"])
    if kind == "game":   # (19f.3)
        thing["game"] = raw.get("game") if raw.get("game") in GAMES else "dodge"
        if isinstance(raw.get("flag"), str) and _ID.fullmatch(raw["flag"]):
            thing["flag"] = raw["flag"]
        if isinstance(raw.get("patterns"), list) and thing["game"] == "dodge":
            picks = [p for p in raw["patterns"] if isinstance(p, str) and _ID.fullmatch(p)][:MAX_PICKS]
            if picks:
                thing["patterns"] = picks
    if kind in ("person", "enemy", "spawn", "shop", "seat"):
        thing["facing"] = raw.get("facing") if raw.get("facing") in FACINGS else "down"
    if kind in ("person", "decoration", "shop") and isinstance(raw.get("solid"), bool):
        thing["solid"] = raw["solid"]
    if kind == "shop":   # (16d)
        if isinstance(raw.get("shop"), str) and _ID.fullmatch(raw["shop"]):
            thing["shop"] = raw["shop"]
            if wf.is_yes(raw.get("server")):
                thing["server"] = True
        intro = raw.get("intro")
        if isinstance(intro, str) and intro.strip():
            thing["intro"] = intro[:MAX_TEXT]
    if kind == "decoration" and raw.get("layer") in LAYERS:
        thing["layer"] = raw["layer"]
    if kind in HINT_KINDS and raw.get("hint") is False:   # (19d fix 1) no bobbing Z over it (a secret)
        thing["hint"] = False
    if kind == "effect":   # (19d)
        if raw.get("effect") not in ROOM_EFFECTS:
            problems.append(f"{where}: \"effect\" must be one of {', '.join(ROOM_EFFECTS)}")
            return None
        thing["effect"] = raw["effect"]
        if raw.get("layer") == "under":
            thing["layer"] = "under"
    if kind in TALKERS:
        talk = check_talk({k: raw[k] for k in ("talk", "script") if k in raw}, where, problems)
        if talk:
            thing.update(talk)
    if kind == "trigger" and raw.get("once") is True:
        thing["once"] = True
    if kind == "chest":
        if isinstance(raw.get("item"), str) and _ID.fullmatch(raw["item"]):
            thing["item"] = raw["item"]
            thing["count"] = _count(raw.get("count"), 1, MAX_COUNT)
        money = raw.get("money")
        if isinstance(money, int) and not isinstance(money, bool) and 0 < money <= MAX_MONEY:
            thing["money"] = money
        refill = raw.get("refill")   # (16c.5) minutes until it's full again (left out: never)
        if isinstance(refill, int) and not isinstance(refill, bool) and 0 < refill <= MAX_AGAIN:
            thing["refill"] = refill
    if kind == "door":
        for key in ("room", "spawn"):
            if isinstance(raw.get(key), str) and _ID.fullmatch(raw[key]):
                thing[key] = raw[key]
        if isinstance(raw.get("transition"), str) and _ID.fullmatch(raw["transition"]):   # (19e)
            thing["transition"] = raw["transition"]
        if wf.is_yes(raw.get("press")):
            thing["press"] = True
            if isinstance(raw.get("locked"), str) and _ID.fullmatch(raw["locked"]):
                thing["locked"] = raw["locked"]
                text = raw.get("lock_text")
                if isinstance(text, str) and text.strip():
                    thing["lock_text"] = text.strip()[:MAX_TEXT]
    if kind == "travel" and isinstance(raw.get("locked"), str) and _ID.fullmatch(raw["locked"]):   # (19f.3)
        thing["locked"] = raw["locked"]
        text = raw.get("lock_text")
        if isinstance(text, str) and text.strip():
            thing["lock_text"] = text.strip()[:MAX_TEXT]
    if kind == "spawn" and "name" not in thing:
        thing["name"] = thing["id"]
    if kind == "spawn" and not _ID.fullmatch(thing["name"]):
        problems.append(f"{where}: a spawn point's name must be letters, digits, _ and -")
        thing["name"] = thing["id"]
    if kind == "enemy":
        if isinstance(raw.get("battle"), str) and _ID.fullmatch(raw["battle"]):
            thing["battle"] = raw["battle"]
        elif isinstance(raw.get("enemy"), str) and _ID.fullmatch(raw["enemy"]):
            thing["enemy"] = raw["enemy"]
        again = raw.get("again")
        if isinstance(again, int) and not isinstance(again, bool) and 0 < again <= MAX_AGAIN:
            thing["again"] = again
    return thing


def check_talk(raw, where, problems):
    """{"talk": {...}} or {"script": name} (or {} when there's nothing to say)."""
    if not isinstance(raw, dict):
        return {}
    if isinstance(raw.get("script"), str) and _ID.fullmatch(raw["script"]):
        return {"script": raw["script"]}
    talk = raw.get("talk", raw if "pages" in raw else None)
    if not isinstance(talk, dict) or not isinstance(talk.get("pages"), list):
        return {}
    pages = []
    for n, page in enumerate(talk["pages"][:MAX_PAGES]):
        at = f"{where} page {n + 1}"
        if not isinstance(page, dict):
            problems.append(f"{at}: must be an object with \"text\"")
            continue
        text = page.get("text")
        cleaned: dict = {"text": text[:MAX_TEXT] if isinstance(text, str) else ""}
        if isinstance(page.get("face"), str) and _ID.fullmatch(page["face"]):
            cleaned["face"] = page["face"]
        if isinstance(page.get("voice"), str) and (page["voice"] == "" or _ID.fullmatch(page["voice"])):
            cleaned["voice"] = page["voice"]
        if isinstance(page.get("companion"), str) and _ID.fullmatch(page["companion"]):   # (20b)
            cleaned["companion"] = page["companion"]
        choices = []
        for choice in (page.get("choices") or [])[:MAX_CHOICES] if isinstance(page.get("choices"), list) else []:
            if isinstance(choice, dict) and isinstance(choice.get("text"), str):
                c: dict = {"text": " ".join(choice["text"].split())[:MAX_CHOICE_TEXT] or "..."}
                go = choice.get("go")
                if isinstance(go, int) and not isinstance(go, bool) and 0 <= go < MAX_PAGES:
                    c["go"] = go
                choices.append(c)
        if choices:
            cleaned["choices"] = choices
        effects = [e for e in (_check_effect(e) for e in (page.get("effects") or [])[:MAX_EFFECTS]
                               if isinstance(page.get("effects"), list)) if e]
        if effects:
            cleaned["effects"] = effects
        pages.append(cleaned)
    party = {"party": True} if wf.is_yes(talk.get("party")) else {}   # (20a)
    return {"talk": {"pages": pages, **party}} if pages else {}


def _check_effect(raw):
    if not isinstance(raw, dict) or raw.get("do") not in EFFECTS:
        return None
    do = raw["do"]
    out = {"do": do}
    if do in ("set", "clear"):
        if not (isinstance(raw.get("flag"), str) and _ID.fullmatch(raw["flag"])):
            return None
        out["flag"] = raw["flag"]
    elif do in ("give", "take"):
        if not (isinstance(raw.get("item"), str) and _ID.fullmatch(raw["item"])):
            return None
        out["item"] = raw["item"]
        out["count"] = _count(raw.get("count"), 1, MAX_COUNT)
    elif do == "money":
        amount = raw.get("amount")
        if not isinstance(amount, int) or isinstance(amount, bool) or not -MAX_MONEY <= amount <= MAX_MONEY:
            return None
        out["amount"] = amount
    elif do == "battle":
        if isinstance(raw.get("battle"), str) and _ID.fullmatch(raw["battle"]):
            out["battle"] = raw["battle"]
        elif isinstance(raw.get("enemy"), str) and _ID.fullmatch(raw["enemy"]):
            out["enemy"] = raw["enemy"]
        else:
            return None
    elif do == "warp":
        if not all(isinstance(raw.get(k), str) and _ID.fullmatch(raw[k]) for k in ("room", "spawn")):
            return None
        out["room"], out["spawn"] = raw["room"], raw["spawn"]
        if isinstance(raw.get("transition"), str) and _ID.fullmatch(raw["transition"]):   # (19e)
            out["transition"] = raw["transition"]
    elif do == "move":   # (19e) someone walks to a spot
        x, y = to_number(raw.get("x")), to_number(raw.get("y"))
        if x is None or y is None:
            return None
        out.update(who=_who(raw.get("who")), x=x, y=y)
        if wf.is_yes(raw.get("run")):
            out["run"] = True
    elif do == "camera":
        if wf.is_yes(raw.get("back")):
            out["back"] = True
        elif isinstance(raw.get("follow"), str) and _ID.fullmatch(raw["follow"]):
            out["follow"] = raw["follow"]
        else:
            x, y = to_number(raw.get("x")), to_number(raw.get("y"))
            if x is None or y is None:
                return None
            out.update(x=x, y=y)
    elif do == "fade":
        if wf.is_yes(raw.get("back")):
            out["back"] = True
        else:
            out["color"] = raw.get("color") if raw.get("color") in CUTSCENE_COLORS else "black"
    elif do == "flash":
        out["color"] = raw.get("color") if raw.get("color") in CUTSCENE_COLORS else "white"
    elif do == "shake":
        out["strength"] = _count(raw.get("strength"), 1, 20) if raw.get("strength") is not None else 6
    elif do == "transition":
        if not (isinstance(raw.get("name"), str) and _ID.fullmatch(raw["name"])):
            return None
        out["name"] = raw["name"]
    elif do == "effect":
        out["effect"] = raw.get("effect") if raw.get("effect") in CUTSCENE_EFFECTS else "sparkles"
        out["on"] = _who(raw.get("on"))
    elif do in ("recruit", "dismiss"):   # (20b)
        if not (isinstance(raw.get("who"), str) and _ID.fullmatch(raw["who"])):
            return None
        out["who"] = raw["who"]
    elif do == "party":   # (20a) spots for the others of a party
        spots = {k: to_number(raw.get(k)) for k in ("x", "y", "x2", "y2")}
        if any(v is None for v in spots.values()):
            return None
        out.update(spots)
    elif do == "wait":
        seconds = raw.get("seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 < seconds <= MAX_WAIT:
            return None
        out["seconds"] = round(float(seconds), 2)
    return out


def _who(value):
    """(19e) Who a page's move or effect is for: "player" (you) or a character's name."""
    return value if isinstance(value, str) and _ID.fullmatch(value) else "player"


def to_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    value = max(-MAX_SIDE, min(MAX_SIDE, value))
    return int(value) if float(value).is_integer() else round(value, 2)


def _count(value, low, high):
    return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else low


def clean(layer):
    """The layer as it's saved (the room editor compares these to know what changed)."""
    layer, _problems = check_layer(layer if isinstance(layer, dict) else {})
    out = {"format": FORMAT, "things": layer["things"]}
    if layer["room"]:
        out["room"] = layer["room"]
    if layer["tiled"]:
        out["tiled"] = layer["tiled"]
    return out


def is_empty(layer):
    layer = clean(layer)
    return not layer["things"] and "room" not in layer and "tiled" not in layer


# --- Files ---

def places():
    """Your worlds, then the built-in ones (read-only); each place's folder is rooms/."""
    return wf.places("rooms")


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def layer_path(root, room_id):
    return root / "placed" / f"{room_id}.json"


def load_layer(root, room_id):
    """(layer, problems) for a room; an empty layer if there's no file."""
    path = layer_path(root, room_id)
    if not path.is_file():
        return empty(), []
    raw = wf.read_json(path)
    if raw is None:
        return empty(), [f"placed/{room_id}.json couldn't be read"]
    return check_layer(raw, f"placed/{room_id}.json")


def save_layer(place, room_id, layer, **_old):
    """Write placed/<room>.json (or remove it when nothing's left), and mark the world as
    needing this version of the game. Raises OSError."""
    root = place.world_root
    data = clean(layer)
    path = layer_path(root, room_id)
    if is_empty(data):
        if path.exists():
            path.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        wf.write_json(path, data)
        raise_world_format(root)
    drop_draft(place, room_id)


def server_live_path(root, room_id) -> Any:
    """(16c.5) Where your own server (hosted from the game) keeps a room's live things for
    this world: UserData/servers/<world id>/live/<room>.json. None if the world can't be read."""
    from paths import USER_DIR
    from worlds import WorldError, read_manifest
    try:
        world_id = read_manifest(root).id
    except WorldError:
        return None
    return USER_DIR / "servers" / world_id / "live" / f"{room_id}.json"


def merge_live(place, room_id, live: Any):
    """(16c.5) "Copy into my world": a room's live things (from your server) added to the
    world's placed/<room>.json, with new ids and without who placed them; their changes to
    the world's own things are made in the world's file too. Returns how many things were
    copied. Raises OSError."""
    from worlds import World, read_manifest
    live: Any = check_layer(live)[0]
    layer: Any = load_layer(place.world_root, room_id)[0]
    world = World(read_manifest(place.world_root))
    copied = 0
    shops = {}   # (16d) a server shop's id -> its copy among the world's shops
    thing: Any
    for thing in live["things"]:
        if len(layer["things"]) >= MAX_THINGS:
            break
        new: dict = {k: v for k, v in copy.deepcopy(thing).items() if k not in ("by", "by_name", "at")}
        new["id"] = next_id(layer)
        if new["kind"] == "shop" and new.pop("server", False) and new.get("shop"):
            new["shop"] = shops.get(new["shop"]) or _bring_shop(place, room_id, new["shop"], shops)
        layer["things"].append(new)
        copied += 1
    for key, change in live["tiled"].items():
        if key.isdigit():
            layer["tiled"].setdefault(key, {}).update(copy.deepcopy(change))
            continue
        thing = next((t for t in layer["things"] if t["id"] == key[2:]), None)
        if thing is None:
            continue
        if change.get("hidden"):
            layer["things"].remove(thing)
            continue
        if "sprite" in change:
            thing["sprite"] = change["sprite"]
        if "talk" in change and thing["kind"] in TALKERS:
            for k in ("talk", "script"):
                thing.pop(k, None)
            thing.update(copy.deepcopy(change["talk"]))
        if "x" in change:   # (the change moved its map object: its top-left corner)
            if thing["kind"] in RECT_KINDS or thing["kind"] == "spawn":
                thing["x"], thing["y"] = change["x"], change["y"]
            else:
                sprite = thing.get("sprite") or {"person": "player", "chest": CHEST_LOOK}.get(thing["kind"])
                sheet: Any = world.sheet(sprite)[0] if sprite else None
                w, h = sheet.hitbox if sheet is not None else SIGN_BOX
                thing["x"], thing["y"] = to_number(change["x"] + max(4, w) / 2), to_number(change["y"] + max(4, h))
    layer["room"].update(copy.deepcopy(live["room"]))
    save_layer(place, room_id, layer)
    return copied


def _bring_shop(place, room_id, shop_id, shops):
    """(16d) Copy one of your server's own shops into the world (a free name); its new id."""
    import shoplib
    live_path = server_live_path(place.world_root, room_id)
    raw = wf.read_json(live_path.parent / "shops" / f"{shop_id}.json") if live_path is not None else None
    if not isinstance(raw, dict):
        shops[shop_id] = shop_id
        return shop_id
    shop = shoplib.check_shop(raw)[0]
    shop_place = shoplib.find_place(place.key)
    shop["name"] = shoplib.free_name(shop["name"], shop_place)
    new_id = shoplib.check_name(shop["name"], shop_place)[0]
    shoplib.save_shop(shop_place, new_id, shop)
    shops[shop_id] = new_id
    return new_id


def raise_world_format(root):
    """manifest.json says format_version 2 (worlds with placed things). Raises OSError."""
    path = root / "manifest.json"
    manifest = wf.read_json(path)
    if isinstance(manifest, dict) and manifest.get("format_version", 1) < WORLD_FORMAT:
        manifest["format_version"] = WORLD_FORMAT
        wf.write_json(path, manifest)


def save_draft(place, room_id, layer):
    DRAFTS.save(place, room_id, layer)


def load_draft(place, room_id) -> Any:
    """(layer, when) of unsaved work newer than placed/<room>.json, or None."""
    draft = DRAFTS.load(place, room_id)
    saved = layer_path(place.world_root, room_id)
    if draft is not None and saved.is_file() and saved.stat().st_mtime >= draft[1]:
        return None
    return draft


def drop_draft(place, room_id):
    DRAFTS.drop(place, room_id)


# --- The room list (Create > Rooms) ---

@dataclass
class RoomEntry:
    id: str
    name: str
    path: object
    data: dict | None = None          # the placed layer (an empty one if nothing's placed yet)
    usable: bool = True
    problem: str | None = None
    start: bool = False        # the world's start room
    things: int = 0


def list_rooms(place):
    root = place.world_root
    manifest = wf.read_json(root / "manifest.json") or {}
    start = manifest.get("start_room") if isinstance(manifest, dict) else None
    out: list = []
    path: Any
    for path in sorted((root / "rooms").glob("*.tmj")):
        if not _ID.fullmatch(path.stem):
            continue
        layer, problems = load_layer(root, path.stem)
        out.append(RoomEntry(path.stem, path.stem, path, layer, True, problems[0] if problems else None,
                             path.stem == start, len(layer["things"])))
    return out


def check_name(name, place, editing=None):
    """(room id, problem): a room's name is its file name."""
    room_id = slug(name)
    if not room_id:
        return None, "Give it a name (letters and digits)."
    if room_id != editing and (place.world_root / "rooms" / f"{room_id}.tmj").exists():
        return None, f"There's already a room called {room_id}."
    return room_id, None


def slug(name):
    return wf.slug(name, default="", limit=MAX_NAME)


def free_name(name, place):
    base = slug(name) or "room"
    n, candidate = 2, f"{base}_2"
    while (place.world_root / "rooms" / f"{candidate}.tmj").exists():
        n += 1
        candidate = f"{base}_{n}"
    return candidate


def duplicate(place, entry):
    """Copy a room (its map and what's placed in it) under a free name, in the same world.
    Returns (place, new id, note). Raises ValueError for a built-in world, OSError."""
    if place.read_only:
        raise ValueError("Rooms in a built-in world can't be copied (their tilesets would have to come along). "
                         "Import the world into Worlds to change its rooms.")
    root = place.world_root
    new_id = free_name(entry.id, place)
    shutil.copyfile(root / "rooms" / f"{entry.id}.tmj", root / "rooms" / f"{new_id}.tmj")
    source = layer_path(root, entry.id)
    if source.is_file():
        layer, _problems = load_layer(root, entry.id)
        save_layer(place, new_id, layer)
    return place, new_id, f"Copied as {new_id}."


def rename(place, entry, name):
    """Rename a room: its map, its placed file and draft, and the start room in
    manifest.json. Doors, scripts and maps that lead there aren't changed (users() says
    which; rename_refs() changes the placed ones). Raises ValueError, OSError."""
    room_id, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    if room_id == entry.id:
        return room_id
    root = place.world_root
    (root / "rooms" / f"{entry.id}.tmj").rename(root / "rooms" / f"{room_id}.tmj")
    old = layer_path(root, entry.id)
    if old.exists():
        old.rename(layer_path(root, room_id))
    draft = load_draft(place, entry.id)
    if draft is not None:
        save_draft(place, room_id, draft[0])
        drop_draft(place, entry.id)
    manifest = wf.read_json(root / "manifest.json")
    if isinstance(manifest, dict) and manifest.get("start_room") == entry.id:
        manifest["start_room"] = room_id
        wf.write_json(root / "manifest.json", manifest)
    return room_id


def delete(place, entry):
    """Delete a room's map and placed file. Raises ValueError for the start room."""
    if entry.start:
        raise ValueError(f"{entry.id} is the world's start room, so it can't be deleted.")
    root = place.world_root
    (root / "rooms" / f"{entry.id}.tmj").unlink(missing_ok=True)
    layer_path(root, entry.id).unlink(missing_ok=True)
    drop_draft(place, entry.id)


# --- Who uses what (Rename and Delete warn about it) ---

def _layers(root):
    """(room id, layer) for every placed file in a world."""
    path: Any
    for path in sorted((root / "placed").glob("*.json")):
        if _ID.fullmatch(path.stem):
            yield path.stem, load_layer(root, path.stem)[0]


def _talks(layer):
    """Every TALK in a layer, with the thing it belongs to (None for the room's own)."""
    for thing in layer["things"]:
        if "talk" in thing:
            yield thing, thing["talk"]
    if "enter" in layer["room"] and "talk" in layer["room"]["enter"]:
        yield None, layer["room"]["enter"]["talk"]
    for key, change in layer["tiled"].items():
        if "talk" in change and "talk" in change["talk"]:
            yield None, change["talk"]["talk"]


def _effects(talk):
    for page in talk.get("pages", []):
        yield from page.get("effects", [])


def thing_label(thing):
    return f"{KIND_NAMES[thing['kind']].lower()} {thing.get('name') or thing['id']}"


def placed_users(root, kind: Any, name):
    """In words, the placed things in a world that use an enemy, a battle or a room
    (kind: "enemy", "battle" or "room"; 16d: "item" for chests and talk that gives or
    takes it, "shop" for shopkeepers)."""
    out = []
    layer: Any
    for room_id, layer in _layers(root):
        count = 0
        for thing in layer["things"]:
            if kind in ("enemy", "battle") and thing["kind"] == "enemy" and thing.get(kind) == name:
                count += 1
            elif kind == "room" and thing["kind"] == "door" and thing.get("room") == name:
                count += 1
            elif kind == "item" and thing["kind"] == "chest" and thing.get("item") == name:
                count += 1
            elif kind == "shop" and thing["kind"] == "shop" and thing.get("shop") == name and not thing.get("server"):
                count += 1
        for _thing, talk in _talks(layer):
            for effect in _effects(talk):
                if kind in ("enemy", "battle") and effect["do"] == "battle" and effect.get(kind) == name:
                    count += 1
                elif kind == "room" and effect["do"] == "warp" and effect.get("room") == name:
                    count += 1
                elif kind == "item" and effect["do"] in ("give", "take") and effect.get("item") == name:
                    count += 1
        if count:
            out.append(f"{count} placed thing{'s' if count != 1 else ''} in the room {room_id} "
                       f"{'use' if count != 1 else 'uses'} it (placed/{room_id}.json).")
    return out


def rename_refs(place, kind: Any, old, new):
    """Point the placed things in a world at a renamed enemy, battle or room. Returns how
    many were changed. Raises OSError."""
    root = place.world_root
    changed = 0
    layer: Any
    for room_id, layer in list(_layers(root)):
        before = changed
        for thing in layer["things"]:
            if kind in ("enemy", "battle") and thing["kind"] == "enemy" and thing.get(kind) == old:
                thing[kind] = new
                changed += 1
            elif kind == "room" and thing["kind"] == "door" and thing.get("room") == old:
                thing["room"] = new
                changed += 1
            elif kind == "shop" and thing["kind"] == "shop" and thing.get("shop") == old and not thing.get("server"):
                thing["shop"] = new   # (16d)
                changed += 1
        for _thing, talk in _talks(layer):
            for effect in _effects(talk):
                if kind in ("enemy", "battle") and effect["do"] == "battle" and effect.get(kind) == old:
                    effect[kind] = new
                    changed += 1
                elif kind == "room" and effect["do"] == "warp" and effect.get("room") == old:
                    effect["room"] = new
                    changed += 1
        if changed != before:
            wf.write_json(layer_path(root, room_id), clean(layer))
    return changed


def users(place, room_id):
    """(The room list calls it users.)"""
    return room_users(place, room_id)


def room_users(place, room_id):
    """In words: what leads to a room (placed doors, Tiled warps, scripts)."""
    root = place.world_root
    out: list = [u for u in placed_users(root, "room", room_id)]
    path: Any
    for path in sorted((root / "rooms").glob("*.tmj")):
        if path.stem == room_id:
            continue
        data = wf.read_json(path, 8 * 1024 * 1024)
        if _map_leads_to(data, room_id):
            out.append(f"The map {path.stem} has a door there (rooms/{path.name}).")
    for folder in ("dialogue", "scripts"):
        for path in sorted((root / folder).glob("*.json")):
            data = wf.read_json(path)
            if isinstance(data, dict):
                for script, steps in data.items():
                    if _warps_to(steps, room_id):
                        out.append(f"The script '{script}' goes there ({folder}/{path.name}).")
    return out


def _map_leads_to(data, room_id, depth=0):
    if depth > 8 or not isinstance(data, dict):
        return False
    for layer in data.get("layers") or []:
        if not isinstance(layer, dict):
            continue
        if layer.get("type") == "group" and _map_leads_to(layer, room_id, depth + 1):
            return True
        for obj in layer.get("objects") or []:
            props = obj.get("properties") if isinstance(obj, dict) else None
            if isinstance(props, list) and any(isinstance(p, dict) and p.get("name") == "room" and p.get("value") == room_id
                                               for p in props):
                return True
    return False


def _warps_to(value, room_id, depth=0):
    if depth > 40:
        return False
    if isinstance(value, dict):
        if value.get("do") == "warp" and value.get("room") == room_id:
            return True
        return any(_warps_to(v, room_id, depth + 1) for v in value.values())
    if isinstance(value, list):
        return any(_warps_to(v, room_id, depth + 1) for v in value)
    return False


# --- In the game: laying a layer over a room's map ---

def script_name(room_id, thing_id, page=None, source="placed"):
    """A generated script's name: placed-<room>-<id>[-page] (16c.5: live-... for the
    server's live layer)."""
    base = f"{source}-{room_id}-{thing_id}"
    if len(base) > MAX_NAME_ID - 4:
        base = f"{source}-" + hashlib.sha1(f"{room_id}/{thing_id}".encode()).hexdigest()[:16]
    return base if page is None else f"{base}-{page}"


def flag_name(room_id, thing_id, source="placed"):
    """The flag a chest or an enemy keeps per character: placed_<room>_<id> (live_...)."""
    base = f"{source}_{room_id}_{thing_id}"
    if len(base) > MAX_NAME_ID:
        base = f"{source}_" + hashlib.sha1(f"{room_id}/{thing_id}".encode()).hexdigest()[:16]
    return base


def effect_steps(effect):
    """A page effect as script steps (events.py)."""
    do = effect["do"]
    if do == "set":
        return [{"do": "set", "flag": effect["flag"]}]
    if do == "clear":
        return [{"do": "set", "flag": effect["flag"], "value": False}]
    if do in ("give", "take"):
        return [{"do": do, "item": effect["item"], "count": effect.get("count", 1)}]
    if do == "money":
        return [{"do": "stat", "stat": "money", "add": effect["amount"]}]
    if do == "heal":
        return [{"do": "heal"}]
    if do == "battle":
        return [{"do": "battle", "battle": effect["battle"]} if "battle" in effect
                else {"do": "battle", "enemies": [effect["enemy"]]}]
    if do == "warp":
        step = {"do": "warp", "room": effect["room"], "spawn": effect["spawn"]}
        if effect.get("transition"):
            step["transition"] = effect["transition"]
        return [step]
    if do == "move":   # (19e) pages wait for each move, so a cutscene plays in order
        step = {"do": "move", "who": effect.get("who", "player"), "to": [effect["x"], effect["y"]], "wait": True}
        if effect.get("run"):
            step["run"] = True
        return [step]
    if do == "camera":
        if effect.get("back"):
            return [{"do": "camera", "back": True, "wait": True}]
        if effect.get("follow"):
            return [{"do": "camera", "follow": effect["follow"], "wait": True}]
        return [{"do": "camera", "to": [effect["x"], effect["y"]], "wait": True}]
    if do == "fade":
        return [{"do": "fade", "back": True}] if effect.get("back") else [{"do": "fade", "color": effect["color"]}]
    if do == "flash":
        return [{"do": "flash", "color": effect["color"]}]
    if do == "shake":
        return [{"do": "shake", "strength": effect["strength"]}]
    if do == "transition":
        return [{"do": "transition", "name": effect["name"]}]
    if do == "effect":
        return [{"do": "effect", "effect": effect["effect"], "on": effect.get("on", "player")}]
    if do == "wait":
        return [{"do": "wait", "seconds": effect["seconds"]}]
    if do in ("recruit", "dismiss"):   # (20b)
        return [{"do": do, "who": effect["who"]}]
    if do == "party":   # (20a)
        return [{"do": "party", "spots": [[effect["x"], effect["y"]], [effect["x2"], effect["y2"]]]}]
    return []


def talk_scripts(base, talk):
    """{script name: raw steps} for a TALK's pages (the first is `base`-0)."""
    pages = talk.get("pages", [])
    out = {}
    for n, page in enumerate(pages):
        effects = [step for e in page.get("effects", []) for step in effect_steps(e)]
        shown: Any = {"text": page.get("text") or " "}
        if page.get("face"):
            shown["face"] = page["face"]
        if "voice" in page:
            shown["voice"] = page["voice"]
        if page.get("companion"):   # (20b)
            shown["companion"] = page["companion"]
        if page.get("choices"):
            shown["choices"] = []
            for choice in page["choices"]:
                go = choice.get("go")
                then = list(effects) + ([{"do": "goto", "script": f"{base}-{go}"}] if go is not None and go < len(pages) else [])
                shown["choices"].append({"text": choice["text"], "then": then} if then else {"text": choice["text"]})
            out[f"{base}-{n}"] = [shown]
        else:
            after = [{"do": "goto", "script": f"{base}-{n + 1}"}] if n + 1 < len(pages) else []
            out[f"{base}-{n}"] = [shown] + effects + after
    if talk.get("party") and out:   # (20a)
        out[f"{base}-0"].insert(0, {"do": "party"})
    return out


def apply(world, room_id, tmap, layer, source="placed", cleaned=None):
    """Lay a room's placed layer over its freshly loaded map (worlds.World.room calls
    this): Tiled things hidden, moved or changed, the room's music and entering, and the
    placed things as map objects. Their scripts go into the world's dialogue. Returns
    problems (World.check reports them).

    (16c.5) source "live" lays a server's live layer over that, the same way: its objects
    go in an object layer named "live", its scripts and flags start live-/live_, and its
    "tiled" changes reach the world's placed things too (keys "p:<id>"). clean(text), if
    given, is used on everything the things say (a player's word filter)."""
    problems = []
    where = f"{source}/{room_id}.json"
    if cleaned is not None:
        layer = _cleaned(layer, cleaned)
    book = world.dialogue()
    reader = ScriptReader(problems)

    def add_scripts(scripts, its_label):
        for its_name, raw in scripts.items():
            steps, _face, _voice = reader.steps(raw, f"{where}: {its_label}")
            book.scripts[its_name] = steps

    def talk_for(owner_id, talk, its_label):
        """The script a TALK runs (a world script's name, or the first page's)."""
        if "script" in talk:
            if book.get(talk["script"]) is None:
                problems.append(f"{where}: {its_label} runs the script '{talk['script']}', which doesn't exist")
            return talk["script"]
        if "talk" in talk and talk["talk"].get("pages"):
            base = script_name(room_id, owner_id, source=source)
            add_scripts(talk_scripts(base, talk["talk"]), its_label)
            return f"{base}-0"
        return None

    for tl in tmap.layers:
        if not isinstance(tl, ObjectLayer):
            continue
        if tl.name == source:
            continue
        kept = []
        for obj in tl.objects:
            thing_id = obj.properties.get("thing") if tl.name == "placed" else None
            change = layer["tiled"].get(f"p:{thing_id}" if thing_id else str(obj.id))
            if change is None:
                kept.append(obj)
                continue
            if change.get("hidden"):
                continue
            if "x" in change:
                obj.x, obj.y = change["x"], change["y"]
            if "sprite" in change:
                obj.properties["sprite"] = change["sprite"]
            if "talk" in change:
                name = talk_for(f"p{thing_id}" if thing_id else f"tiled{obj.id}", change["talk"],
                                f"{'placed thing' if thing_id else 'Tiled object'} {obj.name or obj.id}")
                if name:
                    obj.properties.pop("text", None)
                    obj.properties["dialogue"] = name
            kept.append(obj)
        tl.objects = kept

    room = layer["room"]
    if "music" in room:
        tmap.properties["music"] = room["music"]
    if "enter" in room:
        name = talk_for("enter", room["enter"], "entering the room")
        if name:
            tmap.properties["on_enter"] = name
    if "area" in room:   # (19f.3)
        tmap.properties["area"] = room["area"]
    if "world" in room:   # (19g.1)
        tmap.properties["world"] = room["world"]
    if room.get("battles"):
        tmap.properties["no_battles"] = with_battles(battles_off(tmap.properties.get("no_battles")), room["battles"])
    if "attack" in room:   # (20.5c)
        tmap.properties["attack"] = room["attack"]

    objects = []
    first = _NEXT_OBJECT_ID if source == "placed" else _NEXT_OBJECT_ID * 2
    for n, thing in enumerate(layer["things"]):
        label = thing_label(thing)
        made = _objects(world, room_id, thing, first + n * 2, talk_for, problems, label, where, source)
        for obj in made:
            obj.properties["thing"] = thing["id"]   # (16c.5: the live layer can change it by its id)
        objects += made
    tmap.layers.append(ObjectLayer(source, objects))
    return problems


def _cleaned(layer, cleaned):
    """A copy of a layer with clean() run over what its things say (16c.5)."""
    layer = copy.deepcopy(layer)

    def talk(holder):
        for page in ((holder or {}).get("talk") or {}).get("pages", []):
            page["text"] = cleaned(page.get("text", ""))
            for choice in page.get("choices", []):
                choice["text"] = cleaned(choice.get("text", ""))
    for thing in layer.get("things", []):
        talk(thing)
        for key in ("name", "lock_text", "intro"):
            if isinstance(thing.get(key), str):
                thing[key] = cleaned(thing[key])
    for change in layer.get("tiled", {}).values():
        talk(change.get("talk"))
    talk(layer.get("room", {}).get("enter"))
    return layer


def _look_box(world, sprite, problems, where, label):
    sheet, sheet_problems = world.sheet(sprite)
    if sheet is None:
        problems.append(f"{where}: {label}'s look {sprite!r} isn't there (sprites/{sprite}.png)"
                        if not sheet_problems else f"{where}: {label}: {sheet_problems[0]}")
        return None, POINT_BOX
    w, h = sheet.hitbox
    return sheet, (max(4, w), max(4, h))


def _feet_object(object_id, name, cls, x, y, box, props, source="placed"):
    w, h = box
    return MapObject(object_id, name, cls, "rect", x - w / 2, y - h, w, h, 0, props, source)


def _objects(world, room_id, thing: Any, object_id, talk_for, problems, label, where, source="placed"):
    """The map objects for one placed thing (a chest is two: closed and open)."""
    kind, x, y = thing["kind"], thing["x"], thing["y"]
    name = thing.get("name") or thing["id"]
    props = {}
    if thing.get("if"):
        props["if"] = thing["if"]
    if thing.get("hint") is False:   # (19d fix 1)
        props["hint"] = False

    def rect(cls, p):
        return [MapObject(object_id, f"{source}-{thing['id']}", cls, "rect", x, y, thing["w"], thing["h"], 0, p, source)]

    def feet(oid, p):
        return [_feet_object(oid, name, "", x, y, box, p, source)]
    if kind == "wall":
        return rect("wall", props)
    if kind == "effect":   # (19d) a point the room draws its effect at
        props.update(effect=thing["effect"], layer=thing.get("layer", "over"))
        return [MapObject(object_id, name, "effect", "point", x, y, 0, 0, 0, props, source)]
    if kind == "spawn":
        return [MapObject(object_id, thing["name"], "spawn", "point", x, y, 0, 0, 0,
                          dict(props, facing=thing.get("facing", "down")), source)]
    if kind == "door":
        if not thing.get("room") or not thing.get("spawn"):
            problems.append(f"{where}: {label} doesn't lead anywhere yet (pick a room and spawn point)")
            return []
        through = {"transition": thing["transition"]} if thing.get("transition") else {}   # (19e)
        if not thing.get("press"):
            return rect("warp", dict(props, room=thing["room"], spawn=thing["spawn"], **through))
        warp = dict({"do": "warp", "room": thing["room"], "spawn": thing["spawn"]}, **through)
        steps = [warp] if not thing.get("locked") else \
            [{"if": thing["locked"], "then": [warp], "else": [thing.get("lock_text") or LOCKED]}]
        script = script_name(room_id, thing["id"], "door", source)
        world.dialogue().scripts[script] = ScriptReader(problems).steps(steps, f"{where}: {label}")[0]
        return rect("", dict(props, dialogue=script))
    if kind == "trigger":
        script = talk_for(thing["id"], thing, label)
        if script is None:
            problems.append(f"{where}: {label} doesn't do anything yet (give it something to say)")
            return []
        trig = rect("trigger", dict(props, script=script, once=thing.get("once", False)))
        trig[0].name = f"{source}-{thing['id']}"   # (its "once" is kept by this name)
        return trig
    if kind in ("person", "sign"):
        sprite = thing.get("sprite") or ("player" if kind == "person" else None)
        box = SIGN_BOX
        if sprite:
            props["sprite"] = sprite
            _sheet, box = _look_box(world, sprite, problems, where, label)
        if kind == "person":
            props["facing"] = thing.get("facing", "down")
            props["solid"] = thing.get("solid", True)
        else:
            props["solid"] = bool(sprite)
        script = talk_for(thing["id"], thing, label)
        if script:
            props["dialogue"] = script
        return feet(object_id, props)
    if kind == "shop":   # (16d) a shopkeeper: Z says the intro (if any), then opens the shop
        sprite = thing.get("sprite") or "player"
        _sheet, box = _look_box(world, sprite, problems, where, label)
        props.update(sprite=sprite, facing=thing.get("facing", "down"), solid=thing.get("solid", True))
        shop_id = thing.get("shop")
        if not shop_id:
            problems.append(f"{where}: {label} has no shop yet (pick one)")
            return feet(object_id, props)
        if not thing.get("server") and world.shops().get(shop_id) is None:
            problems.append(f"{where}: {label} opens the shop '{shop_id}', which isn't there (shops/{shop_id}.json)")
        steps = ([{"text": thing["intro"]}] if thing.get("intro") else []) + \
            [dict({"do": "shop", "shop": shop_id}, **({"server": True} if thing.get("server") else {}))]
        script = script_name(room_id, thing["id"], "shop", source)
        world.dialogue().scripts[script] = ScriptReader(problems).steps(steps, f"{where}: {label}")[0]
        props["dialogue"] = script
        return feet(object_id, props)
    if kind == "travel":   # (19f.3; worlds.Room adds its script and the spot you come out at)
        sprite = thing.get("sprite") or TRAVEL_LOOK
        _sheet, box = _look_box(world, sprite, problems, where, label)
        props.update(sprite=sprite, solid=True, travel_spawn=spawn_name(thing["id"], source))
        key: Any
        for key in ("locked", "lock_text"):
            if thing.get(key):
                props[key] = thing[key]
        return [_feet_object(object_id, name, TRAVEL_CLASS, x, y, box, props, source)]
    if kind in GAME_LOOKS:   # (19f.3; worlds.Room adds what Z does)
        sprite = thing.get("sprite") or GAME_LOOKS[kind]
        _sheet, box = _look_box(world, sprite, problems, where, label)
        props.update(sprite=sprite, solid=True, ref=ref(thing["id"], source))
        for key in ("game", "facing"):
            if key in thing:
                props[key] = thing[key]
        return [_feet_object(object_id, name, f"game_{kind}" if kind != "game" else "game_sign", x, y, box, props, source)]
    if kind == "decoration":
        sprite = thing.get("sprite")
        if not sprite:
            problems.append(f"{where}: {label} has no look yet")
            return []
        _sheet, box = _look_box(world, sprite, problems, where, label)
        props.update(sprite=sprite, solid=thing.get("solid", False))
        if thing.get("layer"):
            props["layer"] = thing["layer"]
        return feet(object_id, props)
    if kind == "chest":
        sprite = thing.get("sprite") or CHEST_LOOK
        sheet, box = _look_box(world, sprite, problems, where, label)
        flag = flag_name(room_id, thing["id"], source)
        refill = thing.get("refill")   # (16c.5) full again after this many minutes
        got = []
        items = world.items().items
        if thing.get("item"):
            item = items.get(thing["item"])
            if item is None:
                problems.append(f"{where}: {label} holds the item '{thing['item']}', which this world doesn't have")
            got.append({"do": "give", "item": thing["item"], "count": thing.get("count", 1)})
            words = (item.name if item is not None else thing["item"])
            got.append(f"* (You got the {words}.)" if thing.get("count", 1) == 1
                       else f"* (You got {thing['count']} {words}.)")
        if thing.get("money"):
            got.insert(0, {"do": "stat", "stat": "money", "add": thing["money"]})
            got.append(f"* (You got {thing['money']} money.)")
        if not got:
            got = ["* (It's empty.)"]
        open_script = script_name(room_id, thing["id"], "open", source)
        empty_script = script_name(room_id, thing["id"], "empty", source)
        reader = ScriptReader(problems)
        mark = {"do": "stamp", "flag": flag} if refill else {"do": "set", "flag": flag}
        world.dialogue().scripts[open_script] = reader.steps([mark] + got, f"{where}: {label}")[0]
        world.dialogue().scripts[empty_script] = reader.steps(["* (It's empty.)"], f"{where}: {label}")[0]
        closed = {"all": [c for c in (thing.get("if"), "!" + flag) if c]}
        opened = {"all": [c for c in (thing.get("if"), flag) if c]}
        base = dict(sprite=sprite, solid=True, facing="down")
        if thing.get("hint") is False:   # (19d fix 1)
            base["hint"] = False
        closed_props, open_props = dict(base, dialogue=open_script, chest="closed"), dict(base, dialogue=empty_script)
        if refill:   # (open while it's "gone", closed once it's back: worlds.Room.active)
            closed_props["again_flag"] = open_props["again_flag"] = flag
            closed_props["again"] = open_props["again"] = refill
            open_props["while_gone"] = True
            if thing.get("if"):
                closed_props["if"] = open_props["if"] = thing["if"]
        else:
            closed_props["if"], open_props["if"] = closed, opened
        if sheet is not None and sheet.has("closed"):
            closed_props["animation"] = "closed"
        if sheet is not None and sheet.has("open"):
            open_props["animation"] = "open"
        return feet(object_id, closed_props) + feet(object_id + 1, open_props)
    if kind == "enemy":
        book = world.battles()
        start = None
        sprite = thing.get("sprite")
        if thing.get("battle"):
            battle = book.battles.get(thing["battle"])
            if battle is None:
                problems.append(f"{where}: {label} starts the battle '{thing['battle']}', which isn't there")
            else:
                start = {"do": "battle", "battle": thing["battle"]}
                if not sprite and battle.enemies:
                    sprite = _enemy_sprite(book, battle.enemies[0])
        elif thing.get("enemy"):
            if thing["enemy"] not in book.enemies:
                problems.append(f"{where}: {label} is the enemy '{thing['enemy']}', which isn't there")
            else:
                start = {"do": "battle", "enemies": [thing["enemy"]]}
                sprite = sprite or _enemy_sprite(book, thing["enemy"])
        else:
            problems.append(f"{where}: {label} has no enemy or battle yet")
        sprite = sprite or "player"
        _sheet, box = _look_box(world, sprite, problems, where, label)
        flag = flag_name(room_id, thing["id"], source)
        props.update(sprite=sprite, facing=thing.get("facing", "down"), solid=True,
                     enemy=True)   # (19b: it's the enemy its battle starts with: the intro slides it in)
        if start is not None:
            mark = [{"do": "stamp", "flag": flag}] if thing.get("again") else [{"do": "set", "flag": flag}]
            script = script_name(room_id, thing["id"], "battle", source)
            world.dialogue().scripts[script] = ScriptReader(problems).steps(
                [dict(start, won=mark, spared=mark)], f"{where}: {label}")[0]
            props["dialogue"] = script
        if thing.get("again"):
            props["again_flag"], props["again"] = flag, thing["again"]
        else:
            props["if"] = {"all": [c for c in (thing.get("if"), "!" + flag) if c]}
        return feet(object_id, props)
    return []


def _enemy_sprite(book, enemy_id):
    enemy = book.enemies.get(enemy_id)
    return enemy.sprite if enemy is not None and enemy.sprite else None


def back_yet(obj, state, now=None):
    """A placed enemy that comes back after some minutes: is it back? (worlds.Room.active)"""
    flag = obj.properties.get("again_flag")
    if not flag:
        return True
    beaten = state.flags.get(flag)
    if isinstance(beaten, bool) or not isinstance(beaten, (int, float)):
        return True
    minutes = obj.properties.get("again", 0)
    now = (time.time() if now is None else now) // 60
    return now - beaten >= minutes


# --- What a world offers the editor ---

def unique_id(layer):
    """(16c.5) An id no thing has had (from the time), for live things: a removed chest's
    "opened" flag doesn't carry over to a new one with its id."""
    used = {t["id"] for t in layer.get("things", [])}
    base = f"L{int(time.time() * 1000):x}"
    thing_id, n = base, 1
    while thing_id in used:
        n += 1
        thing_id = f"{base}{n}"
    return thing_id


def next_id(layer):
    used = {t["id"] for t in layer.get("things", [])}
    n = 1
    while f"t{n}" in used:
        n += 1
    return f"t{n}"


def new_thing(kind: Any, layer, x, y, tile=16):
    """A new thing of a kind at (x, y), with what it needs to work."""
    thing = {"id": next_id(layer), "kind": kind, "x": x, "y": y}
    count = sum(1 for t in layer.get("things", []) if t["kind"] == kind) + 1
    thing["name"] = f"{KIND_NAMES[kind]} {count}" if kind != "spawn" else f"spawn_{count}"
    if kind in RECT_KINDS:
        thing["x"], thing["y"] = x - tile, y - tile
        thing["w"], thing["h"] = tile * 2, tile * 2
    if kind == "person":
        thing.update(sprite="player", facing="down", talk={"pages": [{"text": "* Hello!"}]})
    elif kind == "sign":
        thing["talk"] = {"pages": [{"text": "* (It says something.)"}]}
    elif kind == "trigger":
        thing["talk"] = {"pages": [{"text": "* Something happens."}]}
    elif kind in ("enemy", "spawn"):
        thing["facing"] = "down"
    elif kind == "shop":   # (16d: the shop itself is picked by the editor)
        thing.update(sprite="player", facing="down")
    elif kind == "effect":   # (19d)
        thing["effect"] = "sparkles"
    elif kind == "game":   # (19f.3)
        thing["game"] = "dodge"
    elif kind == "seat":
        thing["facing"] = "down"
    return thing
