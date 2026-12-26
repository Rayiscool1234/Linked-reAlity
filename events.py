"""Scripts: what happens when you talk to something, step somewhere or enter a room.

A script is a list of steps, kept in a world's dialogue/ or scripts/ folder (any
.json file there; each file holds named scripts). A step is one of:

  "* Some text"                          a page of dialogue (see dialogue.py for pages,
  {"text": "...", "face": ..., ...}      faces, voices and choices)
  {"do": "<action>", ...}                an action, below
  {"if": <condition>, "then": [...], "else": [...]}     ("else" is optional)

Conditions are explained in gamestate.py ("met_pip", "!met_pip", "coins >= 5", "item:key"...).

Actions:
  {"do": "set",   "flag": "met_pip", "value": true}    value is optional (true)
  {"do": "add",   "flag": "coins", "amount": 5}         amount is optional (1); can be negative
  {"do": "stamp", "flag": "beaten_at"}                  remember the time now, in minutes, in a
                                                        flag (16c: placed enemies that come back)
  {"do": "give",  "item": "battery", "count": 1}        count is optional (1)
  {"do": "take",  "item": "battery", "count": 1}        takes nothing if there aren't enough
  {"do": "stat",  "stat": "money", "add": 25}           or "set": 10. Stats: lv, hp, max_hp,
                                                        at, df, exp, money (EXP can raise LV)
  {"do": "heal",  "amount": 10}                         amount is optional (all of it)
  {"do": "equip", "item": "sword"}                      wear a carried weapon or armor
  {"do": "save"}                                        save the game when the script ends
                                                        (the game also saves by itself when
                                                        you change rooms or leave)
  {"do": "warp",  "room": "hall", "spawn": "start"}     with the usual fade
  {"do": "sound", "name": "click"}                      sounds/<name> in the world, or the game's
  {"do": "music", "name": "sandbox"}                    "" stops the music
  {"do": "wait",  "seconds": 0.5}
  {"do": "turn",  "facing": "up", "who": "guide"}       face down/up/left/right; "who" is a
                                                        character in the room (by its Tiled
                                                        name) or "player" (the default)
  {"do": "animate", "animation": "wave", "who": "guide", "wait": true}
                                                        play an animation from their sheet
                                                        (sprites.py); "wait" pauses the script
                                                        until a non-looping one ends. A pose
                                                        like "sit" lasts until the player
                                                        walks; "idle" ends it
  {"do": "place", "x": 120, "y": 160, "facing": "down"}  move the player to a spot in this
                                                        room at once (seats, cutscenes)
  {"do": "goto",  "script": "other"}                    switch to another script for good
  {"do": "run",   "script": "other"}                    run another script, then carry on here
  {"do": "end"}                                         stop here
  {"do": "battle", "battle": "slimes"}                  a battle (battles/<name>.json), or
  {"do": "battle", "enemies": ["slime"]}                straight from enemies/<name>.json; the
      script waits, then runs "won", "spared", "fled" or "lost" (each a list of steps), if
      given, before carrying on. See battle.py.
  {"do": "shop",  "shop": "seam"}                       (16d) open one of the world's shops
                                                        (shops/<name>.json, see shoplib.py); the
                                                        script waits until you leave it.
                                                        "server": true for a server's own shop

  {"do": "travel"}                                      (19f.3) the list of areas, like a travel
                                                        door's (areas.py): picking one takes you
                                                        to its door; the script waits

  {"do": "game", "game": "t5"}                          (19f.3) a game sign's (games.py): it shows
                                                        who's in and the winners, and starts or
                                                        joins it. "seat" and "spot" likewise: sit
                                                        there, hide there (in hide and seek)

Cutscenes (19e). Spots are room pixels, [x, y], where feet stand:
  {"do": "move", "who": "guide", "to": [120, 96]}       walk someone (a character in the room,
      or "player", the default) to a spot, or "by": [dx, dy] from where they are, or along
      "path": [[x, y], ...] (up to 32 spots). At walking speed, "run": true for running
      speed, or over "seconds"; along a "curve" (tween.py: linear, in, out, in_out, back,
      bounce, elastic, steps); facing the way they go, then "facing" if given. "wait": true
      waits until they're there; several can walk at once. Online, everyone in the room
      sees a character walk; one that's walking already finishes first. A moved character
      stays where it ended until everyone has left the room (for good: a flag and "if")
  {"do": "camera", "to": [200, 120]}                    the camera pans to a spot, or
      "follow": "guide" follows someone, or "back": true comes back to you; over "seconds"
      (default 0.6), along a "curve" (default in_out); "wait": true waits for the pan. It
      comes back by itself when the script ends. Only you see it
  {"do": "fade",  "color": "black", "seconds": 0.5}     the screen fades to a colour and
      stays so, until {"do": "fade", "back": true}; it waits (unless "wait": false), and
      fades back by itself when the script ends. Colours: black, white, red, orange,
      yellow, green, cyan, blue, purple, pink, or "#rrggbb"
  {"do": "flash", "color": "white", "seconds": 0.3}     a flash that fades (at most 0.5
      seconds; flashes never come quicker than half a second apart)
  {"do": "shake", "strength": 6, "seconds": 0.4}        the screen shakes (1 to 20 pixels,
      0.1 to 2 seconds). With Settings > Animations off, shakes are a gentle nudge and
      flashes a soft fade
  {"do": "transition", "name": "circle"}                play a transition without going
      anywhere (Assets/Transitions or the world's own); the script carries on at its swap
      moment, while the screen is covered
  {"do": "effect", "effect": "sparkles", "on": "guide"}   one of the game's effects (sparkles,
      dust, smoke) once, on someone ("player" too), or "at": [x, y]
  {"do": "warp", ..., "transition": "circle"}           a warp can pick its transition
Parties (20a), online:
  {"do": "party"}                                       from here on, the whole party in this room is in
      it: they read along, choices are the party's (parties.py) and what the story remembers
      (set, add, stamp) counts for everyone; items and money go to the one whose game runs it.
      As a script's first step the leader's game runs it, whoever started it. Alone, it does
      nothing. "spots": [[x, y], ...] sends the others to spots of their own, in the order of the
      party ("facing" if given). A cutscene without spots shows only the one it's about
Companions (20b, companions.py):
  {"do": "recruit", "who": "susie"}                     she comes along, from where a character with
      her name stands here, if there is one ("back": what she comes back with, for this time)
  {"do": "dismiss", "who": "susie"}                     she leaves ("back" too)
  {"text": "* Hm.", "companion": "susie"}               a page she says, in her voice, with her face;
      skipped if she isn't there. "who" in the actions above can be her name too
The player can't walk while a script moves someone or the camera. Fades, flashes, shakes
and the camera only show for the player whose script it is.

A choice can say what happens next:
  {"text": "Yes", "then": [...steps...]}   run these, then carry on after the question
  {"text": "Talk", "next": "pip_chat"}      switch to another script
  {"text": "Bye"}                           end the script
  {"text": "Use key", "if": "item:key", ...}   only offered when the condition holds

Nothing in a script can run code: it's data the game reads, so worlds from other
people are safe to play.
"""
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any

from gamestate import NUMBER_STATS, ConditionError, compile_condition

FACINGS = ("down", "up", "left", "right")
MAX_STEPS = 2000          # per script, including everything nested inside it
MAX_DEPTH = 32            # nested "if"s and "run"s
MAX_INSTANT_STEPS = 10000  # steps run without a pause, before we decide it's stuck
MAX_WAIT = 60.0
MAX_SPOTS = 3             # (20a) spots for the rest of a party in a cutscene
MAX_CHOICES = 4
MAX_CHOICE_CHARS = 40
DEFAULT_VOICE = "default"

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass
class Choice:
    label: str
    next: str | None = None              # script to switch to
    then: list | None = None             # steps to run, then carry on
    condition: object = None      # compiled condition; offered only when it holds


@dataclass
class Page:
    text: str
    face: str | None = None              # portrait name, or None for no portrait
    voice: str = DEFAULT_VOICE    # voice name, or "" for silence
    choices: list = field(default_factory=list)
    companion: str | None = None         # (20b) the companion who says it (skipped if they aren't there)


@dataclass
class Action:
    name: str
    args: dict


@dataclass
class If:
    condition: object
    then: list
    otherwise: list


# --- Reading scripts ---

# action name -> {argument: (kind, required)}
ACTIONS = {
    "set": {"flag": ("id", True), "value": ("value", False)},
    "add": {"flag": ("id", True), "amount": ("number", False)},
    "stamp": {"flag": ("id", True)},
    "give": {"item": ("id", True), "count": ("count", False)},
    "take": {"item": ("id", True), "count": ("count", False)},
    "stat": {"stat": ("stat", True), "add": ("number", False), "set": ("number", False)},
    "heal": {"amount": ("count", False)},
    "equip": {"item": ("id", True)},
    "save": {},
    "warp": {"room": ("id", True), "spawn": ("id", True), "transition": ("id", False)},
    "sound": {"name": ("id", True)},
    "music": {"name": ("id_or_empty", True)},
    "wait": {"seconds": ("seconds", True)},
    "turn": {"facing": ("facing", True), "who": ("id", False)},
    "animate": {"animation": ("id", True), "who": ("id", False), "wait": ("bool", False)},
    "place": {"x": ("number", True), "y": ("number", True), "facing": ("facing", False)},
    "goto": {"script": ("id", True)},
    "run": {"script": ("id", True)},
    "end": {},
    "battle": {"battle": ("id", False), "enemies": ("ids", False), "won": ("steps", False),
               "spared": ("steps", False), "fled": ("steps", False), "lost": ("steps", False)},
    "shop": {"shop": ("id", True), "server": ("bool", False)},   # (16d)
    "travel": {},   # (19f.3)
    "party": {"spots": ("spots", False), "facing": ("facing", False)},   # (20a)
    "recruit": {"who": ("id", True), "back": ("back", False)},   # (20b)
    "dismiss": {"who": ("id", True), "back": ("back", False)},
    "game": {"game": ("id", True)}, "seat": {"seat": ("id", True)}, "spot": {"spot": ("id", True)},
    # (19e) cutscenes
    "move": {"who": ("id", False), "to": ("point", False), "by": ("point", False), "path": ("path", False),
             "seconds": ("move_seconds", False), "run": ("bool", False), "curve": ("curve", False),
             "facing": ("facing", False), "wait": ("bool", False)},
    "camera": {"to": ("point", False), "follow": ("id", False), "back": ("bool", False),
               "seconds": ("move_seconds", False), "curve": ("curve", False), "wait": ("bool", False)},
    "fade": {"color": ("color", False), "back": ("bool", False), "seconds": ("move_seconds", False),
             "wait": ("bool", False)},
    "flash": {"color": ("color", False), "seconds": ("flash_seconds", False)},
    "shake": {"strength": ("strength", False), "seconds": ("shake_seconds", False)},
    "transition": {"name": ("id", True)},
    "effect": {"effect": ("effect", True), "on": ("id", False), "at": ("point", False)},
}
CURVES = ("linear", "in", "out", "in_out", "back", "bounce", "elastic", "steps")   # tween.CURVES
COLORS = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 40, 40), "orange": (255, 160, 64),
          "yellow": (255, 255, 0), "green": (60, 220, 90), "cyan": (60, 220, 255), "blue": (60, 110, 255),
          "purple": (170, 80, 255), "pink": (255, 120, 200)}   # (19e) fades and flashes
EFFECT_NAMES = ("sparkles", "dust", "smoke")   # effects.EFFECTS (kept apart: no pygame here)
MAX_PATH = 32
MAX_SPOT = 100000
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


def color_rgb(value, default=(0, 0, 0)):
    """(19e) A colour name or "#rrggbb" as (r, g, b)."""
    if value in COLORS:
        return COLORS[value]
    if isinstance(value, str) and _HEX.fullmatch(value):
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    return default


OUTCOMES = ("won", "spared", "fled", "lost")


class ScriptReader:
    """Turns JSON steps into Page / Action / If objects, collecting readable problems."""

    def __init__(self, problems):
        self.problems = problems
        self.count = 0

    def steps(self, raw, where, face=None, voice=DEFAULT_VOICE, depth=0):
        """Returns (steps, face, voice): faces and voices carry on from page to page."""
        if depth > MAX_DEPTH:
            self.problems.append(f"{where}: nested too deeply")
            return [], face, voice
        if not isinstance(raw, list):
            self.problems.append(f"{where}: must be a list of steps")
            return [], face, voice
        out = []
        for number, item in enumerate(raw, 1):
            self.count += 1
            if self.count > MAX_STEPS:
                self.problems.append(f"{where}: more than {MAX_STEPS} steps; the rest are ignored")
                break
            at = f"{where} step {number}"
            if isinstance(item, str):
                item = {"text": item}
            if not isinstance(item, dict):
                self.problems.append(f"{at}: should be text, a page, an action or an \"if\"")
                continue
            kinds = [k for k in ("text", "do", "if") if k in item]
            if len(kinds) != 1:
                self.problems.append(f"{at}: needs exactly one of \"text\", \"do\" or \"if\"")
                continue
            if kinds[0] == "text":
                page, face, voice = self._page(item, at, face, voice, depth)
                if page:
                    out.append(page)
            elif kinds[0] == "do":
                action = self._action(item, at, face, voice, depth)
                if action:
                    out.append(action)
            else:
                branch = self._if(item, at, face, voice, depth)
                if branch:
                    out.append(branch)
        return out, face, voice

    def condition(self, raw, where):
        try:
            return compile_condition(raw)
        except ConditionError as err:
            self.problems.append(f"{where}: {err}")
            return None

    def _page(self, raw, at, face: Any, voice, depth):
        if not isinstance(raw["text"], str):
            self.problems.append(f"{at}: \"text\" must be text")
            return None, face, voice
        if "face" in raw:
            if raw["face"] is None or isinstance(raw["face"], str):
                face = raw["face"] or None
            else:
                self.problems.append(f"{at}: \"face\" must be a name or null")
        if "voice" in raw:
            if isinstance(raw["voice"], str):
                voice = raw["voice"]
            else:
                self.problems.append(f"{at}: \"voice\" must be a name, or \"\" for silence")
        if "companion" in raw:   # (20b: only this page is theirs)
            if not (isinstance(raw["companion"], str) and _ID.fullmatch(raw["companion"])):
                self.problems.append(f"{at}: \"companion\" must be the name of a file in companions/")
                return None, face, voice
            page = Page(raw["text"], raw.get("face") and face, voice if "voice" in raw else "", companion=raw["companion"])
        else:
            page = Page(raw["text"], face, voice)
        page.choices = self._choices(raw.get("choices"), at, face, voice, depth)
        return page, face, voice

    def _choices(self, raw, at, face, voice, depth):
        if raw is None:
            return []
        if not isinstance(raw, list):
            self.problems.append(f"{at}: \"choices\" must be a list")
            return []
        if len(raw) > MAX_CHOICES:
            self.problems.append(f"{at}: at most {MAX_CHOICES} choices; the rest are ignored")
        choices = []
        for choice in raw[:MAX_CHOICES]:
            if not isinstance(choice, dict) or not isinstance(choice.get("text"), str):
                self.problems.append(f"{at}: each choice needs \"text\"")
                continue
            label = choice["text"]
            if len(label) > MAX_CHOICE_CHARS:
                self.problems.append(f"{at}: choice \"{label[:20]}...\" is longer than "
                                     f"{MAX_CHOICE_CHARS} characters")
                label = label[:MAX_CHOICE_CHARS]
            item = Choice(label)
            target = choice.get("next")
            if target is not None:
                if isinstance(target, str) and _ID.fullmatch(target):
                    item.next = target
                else:
                    self.problems.append(f"{at}: a choice's \"next\" must be a script name")
            if "then" in choice:
                then: Any = self.steps(choice["then"], f"{at} choice '{label}'", face, voice, depth + 1)
                item.then = then[0]
            if item.next and item.then is not None:
                self.problems.append(f"{at}: choice '{label}' has both \"next\" and \"then\"; "
                                     "using \"then\"")
                item.next = None
            if "if" in choice:
                item.condition = self.condition(choice["if"], f"{at} choice '{label}'")
            choices.append(item)
        return choices

    def _action(self, raw, at, face=None, voice=DEFAULT_VOICE, depth=0):
        name = raw.get("do")
        spec = ACTIONS.get(name) if isinstance(name, str) else None
        if spec is None:
            self.problems.append(f"{at}: unknown action {name!r} (known: {', '.join(ACTIONS)})")
            return None
        args, ok = {}, True
        for key in raw:
            if key != "do" and key not in spec:
                self.problems.append(f"{at}: \"{name}\" doesn't use \"{key}\"")
        for key, (kind, required) in spec.items():
            if key not in raw:
                if required:
                    self.problems.append(f"{at}: \"{name}\" needs \"{key}\"")
                    ok = False
                continue
            if kind == "steps":   # a battle's outcomes: steps of their own
                args[key] = self.steps(raw[key], f"{at} {key}", face, voice, depth + 1)[0]
                continue
            value, error = _check_arg(kind, raw[key])
            if error:
                self.problems.append(f"{at}: \"{key}\" {error}")
                ok = False
            else:
                args[key] = value
        if name == "battle" and ok and ("battle" in args) == ("enemies" in args):
            self.problems.append(f"{at}: \"battle\" needs either \"battle\" or \"enemies\" (one of them)")
            ok = False
        if name == "stat" and ok and ("add" in args) == ("set" in args):
            self.problems.append(f"{at}: \"stat\" needs either \"add\" or \"set\" (one of them)")
            ok = False
        if name == "move" and ok and sum(k in args for k in ("to", "by", "path")) != 1:   # (19e)
            self.problems.append(f"{at}: \"move\" needs one of \"to\", \"by\" or \"path\"")
            ok = False
        if name == "camera" and ok and sum(k in args for k in ("to", "follow", "back")) != 1:
            self.problems.append(f"{at}: \"camera\" needs one of \"to\", \"follow\" or \"back\"")
            ok = False
        if name == "effect" and ok and "on" in args and "at" in args:
            self.problems.append(f"{at}: \"effect\" goes \"on\" someone or \"at\" a spot, not both")
            ok = False
        return Action(name, args) if ok else None

    def _if(self, raw, at, face, voice, depth):
        condition = self.condition(raw["if"], at)
        if "then" not in raw:
            self.problems.append(f"{at}: an \"if\" needs \"then\"")
            return None
        then = self.steps(raw["then"], f"{at} then", face, voice, depth + 1)[0]
        otherwise = self.steps(raw.get("else", []), f"{at} else", face, voice, depth + 1)[0]
        if condition is None:
            return None
        return If(condition, then, otherwise)


def _check_arg(kind, value):
    """Returns (cleaned value, error message or None)."""
    if kind in ("id", "id_or_empty"):
        if isinstance(value, str) and (_ID.fullmatch(value) or (kind == "id_or_empty" and value == "")):
            return value, None
        return None, "must be a name (letters, digits, _ and -)"
    if kind == "ids":
        if isinstance(value, list) and 1 <= len(value) <= 3 and all(isinstance(v, str) and _ID.fullmatch(v) for v in value):
            return list(value), None
        return None, "must be a list of 1 to 3 names"
    if kind == "facing":
        return (value, None) if value in FACINGS else (None, f"must be one of {', '.join(FACINGS)}")
    if kind == "point":   # (19e) [x, y]
        return _point(value)
    if kind == "path":
        if not isinstance(value, list) or not 1 <= len(value) <= MAX_PATH:
            return None, f"must be a list of 1 to {MAX_PATH} spots, each [x, y]"
        spots = [_point(v) for v in value]
        bad = next((error for _spot, error in spots if error), None)
        return (None, bad) if bad else ([spot for spot, _e in spots], None)
    if kind == "back":   # (20b) companions.BACK
        return (value, None) if value in ("kept", "as_left", "caught_up") else (
            None, 'must be "kept", "as_left" or "caught_up"')
    if kind == "spots":   # (20a) where the rest of the party stands
        spots, error = _check_arg("path", value)
        return (spots[:MAX_SPOTS], None) if not error else (None, error)
    if kind == "curve":
        return (value, None) if value in CURVES else (None, f"must be one of {', '.join(CURVES)}")
    if kind == "color":
        return (value, None) if value in COLORS or (isinstance(value, str) and _HEX.fullmatch(value)) else \
            (None, f"must be one of {', '.join(COLORS)}, or \"#rrggbb\"")
    if kind == "effect":
        return (value, None) if value in EFFECT_NAMES else (None, f"must be one of {', '.join(EFFECT_NAMES)}")
    if kind == "bool":
        return (value, None) if isinstance(value, bool) else (None, "must be true or false")
    if kind == "stat":
        return (value, None) if value in NUMBER_STATS else \
            (None, f"must be one of {', '.join(NUMBER_STATS)}")
    if kind == "value":
        if isinstance(value, (bool, str)) or (isinstance(value, (int, float)) and math.isfinite(value)):
            return value, None
        return None, "must be true/false, a number or text"
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None, "must be a number"
    if kind == "count":
        return (int(value), None) if value >= 1 and float(value).is_integer() else \
            (None, "must be a whole number, 1 or more")
    if kind == "seconds":
        return (float(value), None) if 0 <= value <= MAX_WAIT else \
            (None, f"must be from 0 to {MAX_WAIT:g} seconds")
    for name, low, high, unit in (("move_seconds", 0, 30, " seconds"), ("flash_seconds", 0.05, 0.5, " seconds"),
                                  ("shake_seconds", 0.1, 2, " seconds"), ("strength", 1, 20, " pixels")):
        if kind == name:   # (19e)
            return (float(value), None) if low <= value <= high else (None, f"must be from {low:g} to {high:g}{unit}")
    return value, None  # "number"


def _fits(v: Any):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= MAX_SPOT


def _point(value: Any):
    """(19e) [x, y]: (the spot as a tuple of floats, None) or (None, why not)."""
    spot: Any = value if isinstance(value, (list, tuple)) and len(value) == 2 else ()
    if spot and all(_fits(v) for v in spot):
        x, y = spot
        return (float(x), float(y)), None
    return None, "must be a spot: [x, y]"


def walk(steps):
    """Every step inside a script, including those in ifs and choices (for checking)."""
    for step in steps:
        yield step
        if isinstance(step, If):
            yield from walk(step.then)
            yield from walk(step.otherwise)
        elif isinstance(step, Page):
            for choice in step.choices:
                if choice.then:
                    yield from walk(choice.then)
        elif isinstance(step, Action) and step.name == "battle":
            for outcome in OUTCOMES:
                yield from walk(step.args.get(outcome, []))


# --- Running scripts ---

def is_party(steps):
    """(20a) Whether a script is for the whole party from its first step."""
    return bool(steps) and isinstance(steps[0], Action) and steps[0].name == "party"


class ScriptRunner:
    """Plays a script, one step at a time, through `context`, which provides:

        context.state                      the GameState
        context.say(page, labels, done)    show a page; done(choice index or None) later
        context.script(name)               another script's steps, or None
        context.warp(room, spawn, done)    move the player; done() after the fade
        context.sound(name), context.music(name), context.turn(facing[, who]), context.save()
        context.animate(who, animation) -> seconds it lasts;  context.place(x, y, facing)
        context.report(message)            tell the player something went wrong
        context.battle(args, done)         a battle; done(outcome) when it's over ("won",
                                           "spared", "fled", "lost", or None if it didn't happen)
        context.shop(args, done)           (16d) a shop; done() once you've left it
        (19e, each optional: a context without one skips that action)
        context.do_move(args, done)        someone walks; done() once they're there
        context.do_camera(args, done)      the camera pans; done() once it's there
        context.do_fade(args, done)        the screen fades; done() once it has
        context.do_flash(args), context.do_shake(args), context.do_effect(args)
        context.do_transition(name, done)  a transition plays; done() at its swap moment
        context.script_over()              the script ended: the camera and fades come back
        context.do_party(args, done)       (20a) from here on it's the whole party's; done() once they're in
        context.party_step(name, args)     (20a) an action is about to happen (the party's games show it too)

    on_end runs when the script is over. Call update(dt) every frame (for "wait").
    """

    def __init__(self, context, steps, on_end=None):
        self.context = context
        self.stack = [[list(steps), 0]]
        self.on_end = on_end
        self.finished = False
        self.waiting = None       # seconds left of a "wait"
        self._offered = []        # the choices on screen right now

    def start(self):
        self._run()

    def update(self, dt):
        if self.waiting is not None and not self.finished:
            self.waiting -= dt
            if self.waiting <= 0:
                self.waiting = None
                self._run()

    def _run_on(self):
        if not self.finished:
            self._run()

    def _run(self):
        steps_run = 0
        while not self.finished:
            if not self.stack:
                self._finish()
                return
            frame: Any = self.stack[-1]
            steps: Any
            index: Any
            steps, index = frame
            if index >= len(steps):
                self.stack.pop()
                continue
            frame[1] += 1
            steps_run += 1
            if steps_run > MAX_INSTANT_STEPS:
                self.context.report("A script went round in circles without stopping, "
                                    "so it was ended")
                self._finish()
                return
            step = steps[index]
            if isinstance(step, Page):
                if step.companion and not self._companion_here(step.companion):   # (20b)
                    continue
                self._show(step)
                return
            if isinstance(step, If):
                branch = step.then if self.context.state.check(step.condition) else step.otherwise
                if branch and not self._push(branch):
                    return
                continue
            if not self._do(step):
                return  # waiting for something (a pause, a warp), or finished

    def _companion_here(self, who):
        here = getattr(self.context, "companion_here", None)
        return here is not None and here(who)

    def _do(self, action):
        """Run one action. Returns False when the script must wait or has ended."""
        name, args, state, context = action.name, action.args, self.context.state, self.context
        shared = getattr(context, "party_step", None)   # (20a: the rest of the party sees it too)
        if shared is not None:
            shared(name, args)
        if name == "set":
            state.set(args["flag"], args.get("value", True))
        elif name == "add":
            state.add(args["flag"], args.get("amount", 1))
        elif name == "stamp":
            state.set(args["flag"], int(time.time() // 60))
        elif name == "give":
            state.give(args["item"], args.get("count", 1))
        elif name == "take":
            state.take(args["item"], args.get("count", 1))
        elif name == "stat":
            state.change(args["stat"], add=args.get("add"), set_to=args.get("set"))
        elif name == "heal":
            state.heal(args.get("amount"))
            for companion in state.crew.here:   # (20b)
                companion.heal(args.get("amount"))
        elif name == "equip":
            state.equip(args["item"])
        elif name == "save":
            context.save()
        elif name == "sound":
            context.sound(args["name"])
        elif name == "music":
            context.music(args["name"])
        elif name == "turn":
            if "who" in args:
                context.turn(args["facing"], args["who"])
            else:
                context.turn(args["facing"])
        elif name == "animate":
            seconds = context.animate(args.get("who", "player"), args["animation"])
            if args.get("wait") and seconds:
                self.waiting = seconds
                return False
        elif name == "place":
            context.place(args["x"], args["y"], args.get("facing"))
        elif name == "wait":
            self.waiting = args["seconds"]
            return False
        elif name == "warp":
            if args.get("transition"):   # (19e)
                context.warp(args["room"], args["spawn"], self._run, transition=args["transition"])
            else:
                context.warp(args["room"], args["spawn"], self._run)
            return False
        elif name in ("move", "camera", "fade"):   # (19e)
            act = getattr(context, "do_" + name, None)
            if act is None:
                return True
            waits = args.get("wait", name == "fade")
            act(args, self._resume if waits else None)
            return not waits
        elif name in ("flash", "shake", "effect"):
            act = getattr(context, "do_" + name, None)
            if act is not None:
                act(args)
        elif name == "transition":
            act = getattr(context, "do_transition", None)
            if act is None:
                return True
            act(args["name"], self._resume)
            return False
        elif name in ("goto", "run"):
            target = context.script(args["script"])
            if target is None:
                context.report(f"Script '{args['script']}' doesn't exist")
                self._finish()
                return False
            if name == "goto":
                self.stack = []
            return self._push(target)
        elif name == "battle":
            context.battle(args, lambda outcome: self._after_battle(args, outcome))
            return False
        elif name == "shop":
            shop = getattr(context, "shop", None)
            if shop is None:
                return True
            shop(args, self._run_on)
            return False
        elif name == "travel":   # (19f.3)
            travel = getattr(context, "travel", None)
            if travel is None:
                return True
            travel(self._resume)
            return False
        elif name == "party":   # (20a)
            act = getattr(context, "do_party", None)
            if act is None:
                return True
            act(args, self._resume)
            return False
        elif name in ("recruit", "dismiss"):   # (20b)
            act = getattr(context, "do_" + name, None)
            if act is not None:
                act(args)
            else:
                getattr(state.crew, name)(args["who"], args.get("back"))
        elif name in ("game", "seat", "spot"):   # (19f.3)
            use = getattr(context, "use_" + name, None)
            if use is not None:
                use(args[name])
        elif name == "end":
            self.stack = []
        return True

    def _resume(self):
        """(19e) Something the script waited for is over (a move, the camera, a fade, a
        transition's swap): carry on, unless it ended meanwhile."""
        if not self.finished:
            self._run()

    def _after_battle(self, args, outcome):
        if self.finished:
            return
        branch = args.get(outcome) if outcome in OUTCOMES else None
        if branch and not self._push(branch):
            return
        self._run()

    def cancel(self):
        """Stop without carrying on (after a Game Over: the world goes back to a save)."""
        self.finished = True
        self.stack = []

    def _push(self, steps):
        if len(self.stack) >= MAX_DEPTH:
            self.context.report("Scripts ran inside each other too deeply, so this one was ended")
            self._finish()
            return False
        self.stack.append([list(steps), 0])
        return True

    def _show(self, page):
        self._offered = [c for c in page.choices if self.context.state.check(c.condition)]
        self.context.say(page, [c.label for c in self._offered], self._after_page)

    def _after_page(self, index):
        if index is not None and 0 <= index < len(self._offered):
            choice = self._offered[index]
            if choice.then is not None:
                if not self._push(choice.then):
                    return
            elif choice.next:
                target = self.context.script(choice.next)
                if target is None:
                    self.context.report(f"Script '{choice.next}' doesn't exist")
                    self._finish()
                    return
                self.stack = [[list(target), 0]]
            else:
                self.stack = []
        self._offered = []
        self._run()

    def _finish(self):
        if self.finished:
            return
        self.finished = True
        self.stack = []
        over = getattr(self.context, "script_over", None)   # (19e: the camera and fades come back)
        if over is not None:
            over()
        if self.on_end:
            self.on_end()
