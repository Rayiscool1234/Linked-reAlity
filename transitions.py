"""(19b) Transitions: what the screen does while one thing becomes another (a room changing,
a battle starting or ending, walking into a world).

    book = TransitionBook(world_root)          the world's transitions/ and the game's own
    book.names()                               every name that can be used, the world's first
    book.get("fade")                           a Transition, or None (book.problems says why)
    run = Run(transition, stage=None, on_swap=..., on_end=..., play=sound_player)
    every frame: run.update(dt), then (after the screen is drawn) run.draw(screen)
    run.done                                   True once it has finished (on_end has run)

A transition is a list of layers drawn over the screen, each changing over time. At its
swap moment the old screen becomes the new one (on_swap() makes the change), and it goes on
over the new screen until its length is up. Its first draw keeps a copy of the screen it
began on (the "screen" layer's picture). Run(..., from_swap=True) starts at the swap
moment, on black: walking into a world.

The game's own are Assets/Transitions/<name>.json; a world's transitions/<name>.json are
its own, and one with the same name as the game's is used instead of it. The format:

{
  "format": 1,
  "name": "Fade to black",                 what lists show (left out: from the file's name)
  "length": 0.5,                           seconds, from 0.05 to 5
  "swap": 0.25,                            when the old screen becomes the new one (0 to length)
  "layers": [LAYER, ...],                  drawn in order, the first at the back; up to 16
  "sounds": [{"at": 0.0, "sound": "intro_hit"}]   up to 8: the world's sounds/, else the game's
}

LAYER: {"kind": KIND, ...its own settings..., "keys": [KEY, ...]} (up to 64 keys)
  "shape"    a colour. "shape": "full" (the whole screen; the default), "rect", "circle",
             "stripes" or "diamonds". rect and circle: "hole": true fills everything but the
             shape. stripes: "count" (1-64, default 8) bands that fill from their "dir" side:
             "left" (the default), "right", "up" or "down". diamonds: "count" across.
             Both: "sweep" (0-1): how much later the bands or diamonds far along "dir" start
  "picture"  "picture": "star.png", from the world's transitions/ folder
  "screen"   the screen as it was when the transition started: slide it, zoom it, spin it,
             fade it or pixelate it away
  "party"    (battles only) everyone on your side, each at their own spot: where they stand
             in the room at move 0, their place in the battle at move 1. Those who aren't in
             the room come in from the left edge. "jump": how high (pixels) they arc on the
             way; "stagger": seconds each one waits after the one before
  "enemies"  (battles only) the enemy you walked into slides from where it stood; the others
             fade in at their places, as move goes from 0 to 1. "stagger" as for the party
  "soul"     (battles only) your SOUL, in your colour: on you in the room at move 0, at its
             "to" at move 1: "fight" (the FIGHT button, the default), "box" (the middle of
             the battle box) or "center" (the middle of the screen)
  "effect"   (19d) one of the game's effects (effects.py): "effect": "sparkles", "dust" or
             "smoke", at x, y, "scale" times its usual size. It starts at its first key; if
             its last key is later than one burst lasts, it keeps going until then
The party leaves afterimages behind as it moves (19d).

KEY: {"at": seconds, "ease": how it gets here from the key before (tween.CURVES; default
"linear"), "steps": hops for "steps", and any of these values}:
  x, y      the layer's middle, in pixels (the screen is 1280 x 720; its middle 640, 360)
  w, h      rect and circle: their size
  scale     picture and screen: how big (1 = as it is)
  alpha     0 = see-through .. 1 = solid (the default)
  color     "#rrggbb" (shapes; default black)
  angle     degrees (rect, picture, screen)
  fill      stripes and diamonds: 0 = nothing .. 1 = all covered (the default)
  pixel     screen: blocks this many pixels wide (1 = sharp; up to 64)
  move      party, enemies and soul: 0 = where they start .. 1 = where they end up
Each value goes from the last key that sets it to the next key that sets it, along that
next key's curve. Before the first key that sets it, it's that key's value; after the
last, the last's; with no key, the default.

Transitions come from other players, so this file is strict about their size and shape:
anything broken is left out and named in `problems`; one that can't be used at all
raises TransitionError (by name, the book just reports it and returns None).
"""
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pygame

import effects   # (19d)
import tween
from paths import ASSETS_DIR

BUILTIN_DIR = ASSETS_DIR / "Transitions"
FORMAT = 1
MOMENTS = ("warp", "battle_start", "battle_end", "join")
MOMENT_NAMES = {"warp": "Warps", "battle_start": "Battle start", "battle_end": "Battle end", "join": "Joining the world"}
DEFAULTS = {"warp": "fade", "battle_start": "deltarune_start", "battle_end": "deltarune_end", "join": "fade"}
KINDS = ("shape", "picture", "screen", "party", "enemies", "soul", "effect")   # (19d: effect)
SPECIAL = ("party", "enemies", "soul")      # only drawn in a battle's transitions
SHAPES = ("full", "rect", "circle", "stripes", "diamonds")
DIRS = ("left", "right", "up", "down")
TARGETS = ("fight", "box", "center")
PROPS = {   # name: (default, lowest, highest)
    "x": (640.0, -5000.0, 5000.0), "y": (360.0, -5000.0, 5000.0),
    "w": (1280.0, 0.0, 10000.0), "h": (720.0, 0.0, 10000.0),
    "scale": (1.0, 0.0, 20.0), "alpha": (1.0, 0.0, 1.0), "angle": (0.0, -3600.0, 3600.0),
    "fill": (1.0, 0.0, 1.0), "pixel": (1.0, 1.0, 64.0), "move": (0.0, -1.0, 2.0),
    "color": ((0, 0, 0), None, None),
}
MIN_LENGTH, MAX_LENGTH = 0.05, 5.0
MAX_LAYERS, MAX_KEYS, MAX_SOUNDS, MAX_PICTURES = 16, 64, 8, 32
MAX_COUNT = 64
MAX_JSON_BYTES = 256 * 1024
MAX_PICTURE_BYTES = 4 * 1024 * 1024
MAX_PICTURE_SIDE = 2048
LEFT_EDGE = -120            # where party members who aren't in the room start from
AFTERIMAGES = ((0.12, 0.12), (0.08, 0.22), (0.04, 0.35))   # (19d) (seconds behind, how solid)
CENTER = (640, 360)

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PICTURE = re.compile(r"[A-Za-z0-9_-]{1,64}\.png")
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


class TransitionError(Exception):
    """A transition can't be used. The message says which and why."""


@dataclass
class Layer:
    kind: str
    tracks: dict                        # value name -> [(at, value, ease, steps)] in time order
    shape: str = "full"
    hole: bool = False
    count: int = 8
    dir: str = "left"
    sweep: float = 0.0
    picture: str = ""
    jump: float = 0.0
    stagger: float = 0.0
    to: str = "fight"
    effect: str = "sparkles"            # (19d) an effect layer's effect
    starts: float = 0.0                 # its first key and its last
    ends: float = 0.0
    seed: int = 0

    def value(self, name, t):
        """A value at t seconds (see the module's doc)."""
        track: Any = self.tracks.get(name)
        if not track:
            return PROPS[name][0]
        if t <= track[0][0]:
            return track[0][1]
        for (at0, v0, _e0, _s0), (at1, v1, ease, steps) in zip(track, track[1:]):
            if at0 <= t < at1:
                k = tween.ease(ease, (t - at0) / (at1 - at0), steps) if at1 > at0 else 1.0
                return tween.lerp_colour(v0, v1, k) if name == "color" else tween.lerp(v0, v1, k)
        return track[-1][1]

    def values(self, t):
        return {name: self.value(name, t) for name in PROPS}


@dataclass
class Transition:
    name: str                           # its file's name: how worlds and battles pick it
    title: str                          # what lists show
    length: float
    swap: float
    layers: list
    sounds: list                        # [(at, sound name)] in time order
    folder: Path | None = None                 # where its pictures are (a world's transitions/)
    builtin: bool = False
    problems: list = field(default_factory=list)
    _images: dict = field(default_factory=dict, repr=False)

    @property
    def special(self):
        """Does it show the party, the enemies or the SOUL (so it's meant for battles)?"""
        return any(layer.kind in SPECIAL for layer in self.layers)

    def forget_picture(self, name):
        """Load a picture afresh next time."""
        self._images.pop(name, None)

    def image(self, name):
        """A picture of its own (cached), or None (said once in the console) if it can't be used."""
        if name not in self._images:
            path = self.folder / name if self.folder is not None else None
            try:
                if path is None or not path.is_file():
                    raise OSError("not found")
                if path.stat().st_size > MAX_PICTURE_BYTES:
                    raise OSError(f"larger than {MAX_PICTURE_BYTES >> 20} MB")
                image = pygame.image.load(str(path))
                if max(image.get_size()) > MAX_PICTURE_SIDE:
                    raise OSError(f"larger than {MAX_PICTURE_SIDE} pixels a side")
                try:
                    image = image.convert_alpha()
                except pygame.error:
                    pass   # (no window yet: it's drawn as it is)
            except (OSError, pygame.error) as err:
                print(f"[transitions] {self.name}: picture {name} can't be used ({err})")
                image = None
            self._images[name] = image
        return self._images[name]


def parse(data, name, folder=None, builtin=False):
    """A Transition from its JSON. Raises TransitionError when it can't be used at all;
    smaller problems leave the broken part out and are listed in .problems."""
    where = f"transitions/{name}.json"
    if not isinstance(data, dict):
        raise TransitionError(f"{where}: must be a JSON object")
    version = data.get("format", FORMAT)
    if type(version) is not int or version < 1:
        raise TransitionError(f"{where}: \"format\" must be a whole number")
    if version > FORMAT:
        raise TransitionError(f"{where}: made for a newer version of the game (format {version})")
    problems = []
    length = _number(data.get("length"), None)
    if length is None or not MIN_LENGTH <= length <= MAX_LENGTH:
        raise TransitionError(f"{where}: \"length\" must be from {MIN_LENGTH} to {MAX_LENGTH:g} seconds")
    swap = _number(data.get("swap"), None)
    if swap is None:
        raise TransitionError(f"{where}: \"swap\" (when the old screen becomes the new one) must be a number")
    if not 0 <= swap <= length:
        problems.append(f"{where}: \"swap\" must be from 0 to its length; it's kept within it")
        swap = max(0.0, min(length, swap))
    title = data.get("name")
    title = " ".join(title.split())[:40] if isinstance(title, str) and title.strip() else name.replace("_", " ").capitalize()
    raw_layers = data.get("layers", [])
    if not isinstance(raw_layers, list):
        raise TransitionError(f"{where}: \"layers\" must be a list")
    if len(raw_layers) > MAX_LAYERS:
        problems.append(f"{where}: at most {MAX_LAYERS} layers; the rest are left out")
    layers, pictures = [], set()
    for i, raw in enumerate(raw_layers[:MAX_LAYERS]):
        layer = read_layer(raw, f"{where}: layer {i + 1}", length, folder, problems)
        if layer is not None:
            layer.seed = i   # (19d: two effect layers don't look the same)
        if layer is None:
            continue
        if layer.kind == "picture":
            pictures.add(layer.picture)
            if len(pictures) > MAX_PICTURES:
                problems.append(f"{where}: at most {MAX_PICTURES} pictures; layer {i + 1} is left out")
                pictures.discard(layer.picture)
                continue
        layers.append(layer)
    sounds = []
    raw_sounds = data.get("sounds", [])
    if not isinstance(raw_sounds, list):
        problems.append(f"{where}: \"sounds\" must be a list")
        raw_sounds = []
    if len(raw_sounds) > MAX_SOUNDS:
        problems.append(f"{where}: at most {MAX_SOUNDS} sounds; the rest are left out")
    for raw in raw_sounds[:MAX_SOUNDS]:
        at = _number(raw.get("at"), None) if isinstance(raw, dict) else None
        sound = raw.get("sound") if isinstance(raw, dict) else None
        if at is None or not isinstance(sound, str) or not _ID.fullmatch(sound):
            problems.append(f"{where}: a sound needs \"at\" (seconds) and \"sound\" (a sound's name)")
            continue
        sounds.append((max(0.0, min(length, at)), sound))
    sounds.sort(key=lambda s: s[0])
    return Transition(name, title, length, swap, layers, sounds, folder, builtin, problems)


def read_layer(raw: Any, where, length, folder, problems):
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object")
        return None
    kind: Any = raw.get("kind")
    if kind not in KINDS:
        problems.append(f"{where}: \"kind\" must be one of {', '.join(KINDS)}; it's left out")
        return None
    layer = Layer(kind, {})
    if kind == "shape":
        layer.shape = raw.get("shape", "full")
        if layer.shape not in SHAPES:
            problems.append(f"{where}: \"shape\" must be one of {', '.join(SHAPES)}; it's a full screen instead")
            layer.shape = "full"
        layer.hole = raw.get("hole") is True and layer.shape in ("rect", "circle")
        layer.count = _whole(raw.get("count"), 8, 1, MAX_COUNT)
        layer.dir = raw["dir"] if raw.get("dir") in DIRS else "left"
        layer.sweep = max(0.0, min(1.0, _number(raw.get("sweep"), 0.0)))
    elif kind == "picture":
        picture = raw.get("picture")
        if not isinstance(picture, str) or not _PICTURE.fullmatch(picture):
            problems.append(f"{where}: \"picture\" must be a .png file's name (letters, digits, - and _); it's left out")
            return None
        if folder is None or not (Path(folder) / picture).is_file():
            problems.append(f"{where}: picture {picture} isn't in transitions/; it's left out")
            return None
        layer.picture = picture
    elif kind in ("party", "enemies"):
        layer.jump = max(0.0, min(400.0, _number(raw.get("jump"), 0.0))) if kind == "party" else 0.0
        layer.stagger = max(0.0, min(1.0, _number(raw.get("stagger"), 0.0)))
    elif kind == "soul":
        layer.to = raw["to"] if raw.get("to") in TARGETS else "fight"
    elif kind == "effect":   # (19d)
        if raw.get("effect") not in effects.EFFECTS:
            problems.append(f"{where}: \"effect\" must be one of {', '.join(effects.EFFECTS)}; it's left out")
            return None
        layer.effect = raw["effect"]
    keys = raw.get("keys", [])
    if not isinstance(keys, list):
        problems.append(f"{where}: \"keys\" must be a list")
        keys = []
    if len(keys) > MAX_KEYS:
        problems.append(f"{where}: at most {MAX_KEYS} keys; the rest are left out")
    found = []
    for raw_key in keys[:MAX_KEYS]:
        at = _number(raw_key.get("at"), None) if isinstance(raw_key, dict) else None
        if at is None:
            problems.append(f"{where}: a key needs \"at\" (seconds)")
            continue
        found.append((max(0.0, min(length, at)), raw_key))
    found.sort(key=lambda k: k[0])   # (stable: keys at the same time stay in their order)
    if found:   # (19d: an effect plays from its first key to its last)
        layer.starts, layer.ends = found[0][0], found[-1][0]
    for at, raw_key in found:
        curve = raw_key.get("ease", "linear")
        if curve not in tween.CURVES:
            problems.append(f"{where}: \"ease\" must be one of {', '.join(tween.CURVES)}; linear is used")
            curve = "linear"
        steps = _whole(raw_key.get("steps"), tween.STEPS, 1, tween.MAX_STEPS)
        for name, (_default, low, high) in PROPS.items():
            if name not in raw_key:
                continue
            value = raw_key[name]
            if name == "color":
                if not isinstance(value, str) or not _COLOUR.fullmatch(value):
                    problems.append(f"{where}: \"color\" must be \"#rrggbb\"")
                    continue
                value = tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
            else:
                number = _number(value, None)
                if number is None:
                    problems.append(f"{where}: \"{name}\" must be a number")
                    continue
                value = max(low, min(high, number))
            layer.tracks.setdefault(name, []).append((at, value, curve, steps))
    return layer


def _number(value, default):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return float(value)


def _whole(value, default, low, high):
    return max(low, min(high, value)) if type(value) is int else default


def load(path, builtin=False):
    """A Transition from a file. Raises TransitionError."""
    path = Path(path)
    name = path.stem
    try:
        if path.stat().st_size > MAX_JSON_BYTES:
            raise TransitionError(f"transitions/{path.name}: file is too large")
        data = json.loads(path.read_bytes())
    except OSError as err:
        raise TransitionError(f"transitions/{path.name}: can't read it ({err})") from None
    except ValueError as err:
        raise TransitionError(f"transitions/{path.name}: not valid JSON ({err})") from None
    return parse(data, name, path.parent, builtin)


class TransitionBook:
    """The transitions a world can use: its own (transitions/) and the game's. Loaded when first asked for."""

    def __init__(self, root=None, builtin_dir=BUILTIN_DIR):
        self.root = Path(root) if root is not None else None
        self.builtin_dir = Path(builtin_dir)
        self.problems = []
        self._cache = {}
        self._said = set()

    def _paths(self):
        """{name: (path, built in?)}: the world's own replace the game's of the same name."""
        found: dict = {}
        for folder, builtin in ((self.builtin_dir, True), (self.root / "transitions" if self.root else None, False)):
            if folder is None or not folder.is_dir():
                continue
            path: Path
            for path in sorted(folder.glob("*.json")):
                if _ID.fullmatch(path.stem):
                    found[path.stem] = (path, builtin)
        return found

    def names(self):
        """Every transition's name: the world's own first, then the game's (each sorted)."""
        paths = self._paths()
        return sorted(paths, key=lambda n: (paths[n][1], n))

    def has(self, name):
        return isinstance(name, str) and name in self._paths()

    def get(self, name) -> Any:
        if not isinstance(name, str) or not _ID.fullmatch(name):
            return None
        if name not in self._cache:
            entry: Any = self._paths().get(name)
            transition = None
            if entry is not None:
                try:
                    transition = load(*entry)
                    for problem in transition.problems:
                        self._say(problem)
                except TransitionError as err:
                    self._say(str(err))
            self._cache[name] = transition
        return self._cache[name]

    def title(self, name):
        transition = self.get(name)
        return transition.title if transition is not None else name

    def _say(self, problem):
        if problem not in self._said:
            self._said.add(problem)
            self.problems.append(problem)
            print(f"[transitions] {problem}")


# --- Battles: who and what the special layers show ---

@dataclass
class Piece:
    """Someone or something a battle's transition moves: its picture (unscaled, `origin` at
    its feet), where it ends up (`to`, its feet on screen, at `to_scale`) and where it starts
    (`start`, None: from the left edge for the party, fading in for enemies)."""
    image: object
    origin: tuple
    to: tuple
    to_scale: float = 3.0
    start: tuple | None = None
    start_scale: float | None = None


@dataclass
class Stage:
    party: list = field(default_factory=list)       # Piece, in the battle's order
    foes: list = field(default_factory=list)        # Piece
    soul_colour: object = "red"
    soul_flip: bool = False                         # (19f.1) a monster's SOUL is upside down
    soul_start: tuple | None = None                        # your middle in the room (None: your battle spot)
    soul_targets: dict = field(default_factory=dict)   # "fight", "box", "center" -> (x, y)


def make_stage(view, room, actor=None, room_zoom=3, size=(1280, 720)):
    """(19c: shared by the game and the maker) Who and what a battle's transition moves, and
    what to hide in the room meanwhile: (Stage, hidden). view: the battle screen (its party,
    foes and spots); room: the overworld (where everyone stands); actor: the room's
    character you walked into, if it's the battle's first enemy (it slides in from there).
    The party goes from where each stands in the room (you, and other players there) to
    their battle spots (those who aren't there: from the left edge); your SOUL from you to
    its button."""
    middle = (size[0] // 2, size[1] // 2)
    from bullets import CENTER as BOX_CENTER
    stage = Stage(soul_colour=view.soul_fill, soul_flip=getattr(view, "soul_flip", False), soul_start=room.player_middle(),
                  soul_targets={"fight": view.fight_heart_spot(), "box": BOX_CENTER, "center": middle})
    hidden: set = {"player"}
    for member in view.fight.party:
        frame = view.member_frame(member)
        start: Any = None
        if member.player and not member.remote:
            start = room.player_spot()
        elif member.player and member.pid is not None:
            start = room.other_spot(member.pid)
            if start is not None:
                hidden.add(("other", member.pid))
        elif member.companion is not None:   # (20b)
            start = room.companion_spot(tuple(member.companion))
            if start is not None:
                hidden.add(("companion", *member.companion))
        stage.party.append(Piece(frame.image, frame.origin, view.member_spot(member), 3, start, room_zoom))
    if actor is not None:
        hidden.add(id(actor.obj))
    for foe in view.fight.foes:
        frame = view.foe_frame(foe)
        start = room.actor_spot(actor) if actor is not None and foe.index == 0 else None
        stage.foes.append(Piece(frame.image, frame.origin, view.foe_spot(foe), foe.enemy.scale, start, room_zoom))
    return stage, hidden


class Run:
    """One transition playing. on_swap() and on_end() are called from update()."""

    def __init__(self, transition, stage=None, on_swap=None, on_end=None, play=None, from_swap=False,
                 size=(1280, 720)):
        self.transition = transition
        self.stage = stage
        self.on_swap, self.on_end, self.play = on_swap, on_end, play
        self.size = size
        self.time = transition.swap if from_swap else 0.0
        self.swapped = from_swap
        self.done = False
        self.old = pygame.Surface(size) if from_swap else None   # (black: nothing came before)
        self.sounds = [s for s in transition.sounds if not from_swap or s[0] >= transition.swap]
        self._plain = None
        self._canvas = None

    def update(self, dt):
        if self.done:
            return
        self.time += max(0.0, dt)
        t = self.transition
        while self.sounds and self.sounds[0][0] <= self.time:
            _at, sound = self.sounds.pop(0)
            if self.play is not None:
                self.play(sound)
        if not self.swapped and self.time >= t.swap:
            self.time = t.swap   # (exactly there: a long frame doesn't skip the new screen's start)
            self.swapped = True
            if self.on_swap is not None:
                self.on_swap()
        if self.swapped and self.time >= t.length and not self.done:
            self.finish()

    def finish(self):
        """Stop now (on_end still runs once; the swap first, if it hadn't come yet)."""
        if self.done:
            return
        if not self.swapped:
            self.swapped = True
            if self.on_swap is not None:
                self.on_swap()
        self.done = True
        if self.on_end is not None:
            self.on_end()

    def draw(self, surface):
        if self.done:
            return
        if self.old is None and not self.swapped:
            self.old = surface.copy()   # the screen it starts from, as it was drawn
        for layer in self.transition.layers:
            if layer.kind in SPECIAL and self.stage is None:
                continue
            values = layer.values(self.time)
            if values["alpha"] <= 0.002 and layer.kind not in SPECIAL:
                continue
            draw = getattr(self, "_draw_" + layer.kind)
            draw(surface, layer, values)

    # --- Layers ---

    def _plain_surface(self):
        if self._plain is None or self._plain.get_size() != self.size:
            self._plain = pygame.Surface(self.size)
        return self._plain

    def _canvas_surface(self):
        if self._canvas is None or self._canvas.get_size() != self.size:
            self._canvas = pygame.Surface(self.size, pygame.SRCALPHA)
        return self._canvas

    def _draw_shape(self, surface, layer, v):
        alpha, colour = v["alpha"], tuple(v["color"])
        if layer.shape == "full":
            if alpha >= 0.998:
                surface.fill(colour)
                return
            cover = self._plain_surface()
            cover.fill(colour)
            _blit_alpha(surface, cover, (0, 0), alpha)
            return
        canvas = self._canvas_surface()
        solid = colour + (255,)
        if layer.hole:
            canvas.fill(solid)
            paint = (0, 0, 0, 0)
        else:
            canvas.fill((0, 0, 0, 0))
            paint = solid
        x, y, w, h = v["x"], v["y"], v["w"], v["h"]
        if layer.shape == "rect":
            if w >= 0.5 and h >= 0.5:
                pygame.draw.polygon(canvas, paint, _corners(x, y, w, h, v["angle"]))
        elif layer.shape == "circle":
            if w >= 0.5 and h >= 0.5:
                pygame.draw.ellipse(canvas, paint, pygame.Rect(round(x - w / 2), round(y - h / 2),
                                                               max(1, round(w)), max(1, round(h))))
        elif layer.shape == "stripes":
            self._stripes(canvas, layer, v["fill"], paint)
        else:
            self._diamonds(canvas, layer, v["fill"], paint)
        _blit_alpha(surface, canvas, (0, 0), alpha)

    def _stripes(self, canvas, layer, fill, paint):
        width, height = self.size
        n = layer.count
        across = layer.dir in ("left", "right")     # bands side by side, filling sideways
        band = (width if across else height) / n
        for k in range(n):
            order = k if layer.dir in ("left", "up") else n - 1 - k
            local = _swept(fill, layer.sweep, order / (n - 1) if n > 1 else 0.0)
            size = band * local
            if size <= 0:
                continue
            start = k * band if layer.dir in ("left", "up") else (k + 1) * band - size
            if across:
                rect = pygame.Rect(math.floor(start), 0, math.ceil(size) + 1, height)
            else:
                rect = pygame.Rect(0, math.floor(start), width, math.ceil(size) + 1)
            canvas.fill(paint, rect)

    def _diamonds(self, canvas, layer, fill, paint):
        width, height = self.size
        cell = width / layer.count
        cols, rows = layer.count, math.ceil(height / cell) + 1
        for row in range(rows):
            for col in range(cols):
                if layer.dir in ("left", "right"):
                    pos = col / (cols - 1) if cols > 1 else 0.0
                else:
                    pos = row / (rows - 1) if rows > 1 else 0.0
                if layer.dir in ("right", "down"):
                    pos = 1 - pos
                half = cell * _swept(fill, layer.sweep, pos)
                if half <= 0.3:
                    continue
                cx, cy = (col + 0.5) * cell, (row + 0.5) * cell
                pygame.draw.polygon(canvas, paint, [(cx, cy - half), (cx + half, cy), (cx, cy + half), (cx - half, cy)])

    def _draw_picture(self, surface, layer, v):
        image = self.transition.image(layer.picture)
        if image is None:
            return
        image = _scaled(image, v["scale"])
        if image is None:
            return
        if abs(v["angle"]) % 360 > 0.01:
            image = pygame.transform.rotate(image, v["angle"])
        _blit_alpha(surface, image, (round(v["x"] - image.get_width() / 2), round(v["y"] - image.get_height() / 2)),
                    v["alpha"])

    def _draw_screen(self, surface, _layer, v):
        image = self.old
        if image is None:
            return
        block: Any = max(1, min(64, round(v["pixel"])))
        if block > 1:
            w: Any
            h: Any
            w, h = image.get_size()
            image = pygame.transform.scale(pygame.transform.scale(image, (max(1, w // block), max(1, h // block))), (w, h))
        image = _scaled(image, v["scale"])
        if image is None:
            return
        if abs(v["angle"]) % 360 > 0.01:
            image = pygame.transform.rotate(image, v["angle"])
        _blit_alpha(surface, image, (round(v["x"] - image.get_width() / 2), round(v["y"] - image.get_height() / 2)),
                    v["alpha"])

    def _draw_party(self, surface, layer, _v):
        for i, piece in enumerate(self.stage.party):
            t = self.time - i * layer.stagger
            start = piece.start if piece.start is not None else (LEFT_EDGE, piece.to[1])
            move, alpha = layer.value("move", t), layer.value("alpha", t)
            for lag, strength in AFTERIMAGES:   # (19d) where they just were, fading
                before = layer.value("move", t - lag)
                if abs(before - move) > 0.02:
                    self._piece(surface, piece, start, before, alpha * strength, layer.jump)
            self._piece(surface, piece, start, move, alpha, layer.jump)

    def _draw_effect(self, surface, layer, v):
        """(19d) One of the game's effects, from its first key (for as long as its keys go on)."""
        t = self.time - layer.starts
        if t < 0:
            return
        loop = layer.ends - layer.starts > effects.LENGTH[layer.effect]
        if (loop and self.time > layer.ends) or (not loop and effects.done(layer.effect, t)):
            return
        effects.draw(surface, layer.effect, v["x"], v["y"], t, loop=loop, scale=effects.SCREEN * v["scale"],
                     alpha=v["alpha"], seed=layer.seed)

    def _draw_enemies(self, surface, layer, _v):
        for i, piece in enumerate(self.stage.foes):
            t = self.time - i * layer.stagger
            move, alpha = layer.value("move", t), layer.value("alpha", t)
            if piece.start is None:
                self._piece(surface, piece, piece.to, 1.0, alpha * max(0.0, min(1.0, move)), 0.0)
            else:
                self._piece(surface, piece, piece.start, move, alpha, 0.0)

    @staticmethod
    def _piece(surface, piece, start, move, alpha, jump):
        if alpha <= 0.002 or piece.image is None:
            return
        x = tween.lerp(start[0], piece.to[0], move)
        y = tween.lerp(start[1], piece.to[1], move)
        if 0 < move < 1:
            y -= jump * 4 * move * (1 - move)
        from_scale = piece.start_scale if piece.start_scale is not None else piece.to_scale
        scale = tween.lerp(from_scale, piece.to_scale, max(0.0, min(1.0, move)))
        image = _scaled(piece.image, scale)
        if image is None:
            return
        ox, oy = piece.origin
        _blit_alpha(surface, image, (round(x - ox * scale), round(y - oy * scale)), alpha)

    def _draw_soul(self, surface, layer, v):
        alpha = v["alpha"]
        if alpha <= 0.002:
            return
        stage = self.stage
        start = stage.soul_start
        if start is None:
            start = stage.party[0].to if stage.party else CENTER
        end = stage.soul_targets.get(layer.to) or stage.soul_targets.get("center") or CENTER
        move = v["move"]
        x, y = tween.lerp(start[0], end[0], move), tween.lerp(start[1], end[1], move)
        import souldraw   # (here: souldraw needs the bullets, which nothing else here does)
        if alpha >= 0.998:
            souldraw.draw_soul(surface, x, y, stage.soul_colour, flip=stage.soul_flip)
            return
        canvas = pygame.Surface((24, 24), pygame.SRCALPHA)
        souldraw.draw_soul(canvas, 12, 12, stage.soul_colour, flip=stage.soul_flip)
        _blit_alpha(surface, canvas, (round(x) - 12, round(y) - 12), alpha)


def _swept(fill, sweep, pos):
    """How full one band or diamond is (0..1) when the whole is `fill`, for one `pos` (0..1)
    along the way: with sweep, the far ones start later (and all are full at fill 1)."""
    return max(0.0, min(1.0, fill * (1 + sweep) - sweep * pos))


def _corners(x, y, w, h, angle):
    a = math.radians(-angle)
    c, s = math.cos(a), math.sin(a)
    out = []
    for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        out.append((x + dx * c - dy * s, y + dx * s + dy * c))
    return out


def _scaled(image, scale):
    if abs(scale - 1.0) < 0.001:
        return image
    w, h = image.get_size()
    size = (round(w * scale), round(h * scale))
    if size[0] < 1 or size[1] < 1:
        return None
    return pygame.transform.scale(image, size)


def _blit_alpha(surface, image, pos, alpha):
    if alpha >= 0.998:
        surface.blit(image, pos)
        return
    old = image.get_alpha()
    image.set_alpha(round(255 * max(0.0, alpha)))
    surface.blit(image, pos)
    image.set_alpha(old)
