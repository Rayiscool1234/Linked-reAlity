"""Sprite sheets: how characters look and move.

A sheet is a PNG plus a JSON file with the same name (kris.png + kris.json). The JSON
says where each frame is and which frames make each animation:

{
    "name": "Kris",                    shown in the character editor (optional)
    "frame_size": [19, 38],            for sheets laid out on a grid (optional)
    "frames": [[0, 0, 19, 38], ...],   numbered rectangles [x, y, w, h], for packed or
                                       downloaded sheets (optional; sprite_tool.py makes it)
    "hitbox": [12, 6],                 the box at the feet that bumps into walls
    "origin": [9, 37],                 the point that stands on the ground (default: the
                                       middle of each frame's bottom edge)
    "scale": 1,                        0.25, 0.5, 1, 2, 3 or 4 (0.5 for sheets drawn at 2x)
    "transparent_color": "#00ff00",    a background colour to remove (optional)
    "animations": {
        "idle": {"down": [[0, 0]], "left": [[0, 1]], "up": [[0, 3]]},
        "walk": {"down": [[0, 0], [1, 0], [2, 0], [3, 0]], "left": [...], "up": [...],
                 "fps": 6},
        "sit":  {"down": [12], "left": [13], "up": [14]},
        "wave": {"frames": [20, 21, 22, 21], "fps": 8, "loop": false}
    }
}

A frame in an animation can be written as:
    [col, row]          a cell of the grid (needs "frame_size")
    [x, y, w, h]        a rectangle in the image
    5                   frame number 5 of "frames"
    {"frame": ..., "origin": [x, y], "flip": true}     with its own ground point, mirrored

An animation is either per facing ("down", "left", "right", "up") or one "frames" list
for every facing; "fps" (default 6) and "loop" (default true) are optional, and a plain
list is a looping animation for every facing. A missing "right" is "left" mirrored (and
the other way round); a missing "up" uses "down".

Every sheet needs "idle" or "walk" (each stands in for the other if missing). Other
names are free: "run" (used while running, if present), "sit", emotes, and later battle
poses. Scripts play them with {"do": "animate", ...} (see events.py).

The step-4 format still works: "frame_size", "directions" (the facing of each row) and
"frames": 4 (stand, step, stand, other step per row).

Where sheets come from
    Player looks:  UserData/sprites/ (your own) and Assets/Sprites/ (built in)
    NPCs:          a world's sprites/ folder, then Assets/Sprites/. A plain PNG with no
                   JSON is one still frame, as before.
"""
import json
import re
from dataclasses import dataclass

import pygame

from paths import SPRITES_DIR, USER_SPRITES_DIR
from ui import GREY, Widget

FACINGS = ("down", "left", "right", "up")
MIRROR = {"left": "right", "right": "left"}
DEFAULT_FPS = 6.0
SCALES = (0.25, 0.5, 1, 2, 3, 4)
MAX_JSON_BYTES = 256 * 1024
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_SIDE = 4096
MAX_ANIMATIONS = 64
MAX_FRAMES = 2000           # numbered frames in "frames"
MAX_ANIMATION_FRAMES = 128
MAX_NAME = 30

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_IMAGE_NAME = re.compile(r"[A-Za-z0-9 _.()-]{1,100}\.png", re.IGNORECASE)
_COLOR = re.compile(r"#?([0-9a-fA-F]{6})")


class SpriteError(Exception):
    """A sheet that can't be used at all. The message says why."""


@dataclass
class Frame:
    image: object             # pygame Surface
    origin: tuple             # the point inside the image that stands on the ground


class Animation:
    def __init__(self, frames, fps=DEFAULT_FPS, loop=True):
        self.frames = frames  # facing -> [Frame]
        self.fps = fps
        self.loop = loop

    def for_facing(self, facing):
        return self.frames.get(facing) or self.frames.get("down") or next(iter(self.frames.values()))

    @property
    def duration(self):
        """Seconds a non-looping animation takes (None for a looping one)."""
        if self.loop:
            return None
        return max(len(f) for f in self.frames.values()) / self.fps


class Sheet:
    def __init__(self, name, animations, hitbox, turns=True):
        self.name = name
        self.animations = animations
        self.hitbox = hitbox
        self.turns = turns    # has frames for more than one facing (NPCs face you)

    def has(self, animation):
        return animation in self.animations

    def frame(self, animation, facing, time):
        anim = self.animations.get(animation) or self.animations["idle"]
        frames = anim.for_facing(facing)
        index = int(time * anim.fps)
        index = index % len(frames) if anim.loop else min(index, len(frames) - 1)
        return frames[index]

    def duration(self, animation):
        anim = self.animations.get(animation)
        return anim.duration if anim else None

    @property
    def size(self):
        return self.frame("idle", "down", 0).image.get_size()


def still_sheet(image, name=""):
    """A sheet with one frame for everything (a PNG with no JSON)."""
    w, h = image.get_size()
    frame = Frame(image, (w // 2, h))
    idle = Animation({"down": [frame]})
    return Sheet(name, {"idle": idle, "walk": idle}, (max(2, w - 4), max(2, h // 5)), turns=False)


def placeholder_sheet():
    """A plain box, used when a look can't be loaded."""
    box = pygame.Surface((14, 28))
    box.fill((255, 255, 255))
    box.fill((200, 40, 40), (2, 2, 10, 24))
    return still_sheet(box, "(missing)")


# --- Loading ---

_cache = {}   # (path, mtime of json, mtime of png) -> (Sheet, problems)


def load_sheet(json_path):
    """Load a sheet from its JSON file. Returns (Sheet, problems). Raises SpriteError."""
    try:
        stamp = (str(json_path), json_path.stat().st_mtime)
    except OSError as err:
        raise SpriteError(f"{json_path.name}: can't be read ({err})") from None
    if stamp in _cache:
        return _cache[stamp]
    result = _Reader(json_path).read()
    if len(_cache) > 200:
        _cache.clear()
    _cache[stamp] = result
    return result


def load_image_sheet(png_path, name=""):
    """A plain PNG as a one-frame sheet. Raises SpriteError."""
    return still_sheet(_load_image(png_path), name)


def list_looks():
    """(looks, problems): every sheet a character can wear, as {name: display name}.
    Your own (UserData/sprites) come first; one with a built-in's name replaces it."""
    looks, problems = {}, []
    for folder in (USER_SPRITES_DIR, SPRITES_DIR):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json"))[:500]:
            if not _ID.fullmatch(path.stem) or path.stem in looks:
                continue
            try:
                sheet, sheet_problems = load_sheet(path)
            except SpriteError as err:
                problems.append(f"{folder.name}/{err}")
                continue
            problems += [f"{folder.name}/{p}" for p in sheet_problems]
            looks[path.stem] = sheet.name or path.stem.replace("_", " ").title()
    return looks, problems


def load_look_file(json_path):
    """A look from a particular file (e.g. a world's stand-in). Returns (Sheet, problems);
    a box if it can't be used."""
    try:
        return load_sheet(json_path)
    except SpriteError as err:
        return placeholder_sheet(), [str(err)]


def load_look(name):
    """The sheet for a look, or a placeholder box if it can't be used. Returns
    (Sheet, problems)."""
    if isinstance(name, str) and _ID.fullmatch(name):
        for folder in (USER_SPRITES_DIR, SPRITES_DIR):
            path = folder / f"{name}.json"
            if path.is_file():
                try:
                    return load_sheet(path)
                except SpriteError as err:
                    return placeholder_sheet(), [f"Look '{name}': {err}"]
    return placeholder_sheet(), [f"Look '{name}' wasn't found, so you're a box for now"]


class _Reader:
    def __init__(self, json_path):
        self.path = json_path
        self.where = json_path.name
        self.problems = []

    def problem(self, text):
        self.problems.append(f"{self.where}: {text}")

    def read(self):
        try:
            if self.path.stat().st_size > MAX_JSON_BYTES:
                raise SpriteError(f"{self.where}: file is too large")
            data = json.loads(self.path.read_bytes())
        except (OSError, ValueError) as err:
            raise SpriteError(f"{self.where}: not valid JSON ({err})") from None
        if not isinstance(data, dict):
            raise SpriteError(f"{self.where}: must be a JSON object")
        if "directions" in data and type(data.get("frames")) is int:
            data = self._upgrade(data)

        image_name = data.get("image", self.path.stem + ".png")
        if not isinstance(image_name, str) or not _IMAGE_NAME.fullmatch(image_name):
            raise SpriteError(f"{self.where}: \"image\" must be a .png file name next to it")
        image = _load_image(self.path.with_name(image_name))
        self.image = image
        self.key = None
        if "transparent_color" in data:
            match = _COLOR.fullmatch(str(data["transparent_color"]))
            if match:
                self.key = tuple(int(match.group(1)[i:i + 2], 16) for i in (0, 2, 4))
            else:
                self.problem("\"transparent_color\" must look like \"#00ff00\"")
        self.scale = data.get("scale", 1)
        if self.scale not in SCALES or isinstance(self.scale, bool):
            self.problem(f"\"scale\" must be one of {', '.join(str(s) for s in SCALES)}")
            self.scale = 1
        self.grid = self._pair(data, "frame_size", minimum=1)
        self.origin = self._pair(data, "origin", minimum=0)
        self.numbered = self._numbered(data.get("frames", []))
        self.cut = {}
        self.directional = False   # some animation has frames for particular facings

        raw_animations = data.get("animations")
        if not isinstance(raw_animations, dict) or not raw_animations:
            raise SpriteError(f"{self.where}: needs \"animations\" (at least \"idle\" or \"walk\")")
        animations = {}
        for name, raw in list(raw_animations.items())[:MAX_ANIMATIONS]:
            if not isinstance(name, str) or not _ID.fullmatch(name):
                self.problem(f"animation {name!r}: names may only use letters, digits, _ and -")
                continue
            animation = self._animation(name, raw)
            if animation is not None:
                animations[name] = animation
        if len(raw_animations) > MAX_ANIMATIONS:
            self.problem(f"more than {MAX_ANIMATIONS} animations; the rest are ignored")
        if "idle" not in animations and "walk" not in animations:
            reason = f" - {self.problems[0].split(': ', 1)[1]}" if self.problems else ""
            raise SpriteError(f"{self.where}: needs a working \"idle\" or \"walk\" animation"
                              + reason)
        if "idle" not in animations:   # the first frame of walking, standing still
            walk = animations["walk"]
            animations["idle"] = Animation({f: frames[:1] for f, frames in walk.frames.items()})
        animations.setdefault("walk", animations["idle"])

        base = animations["idle"].for_facing("down")[0].image.get_size()
        hitbox = self._pair(data, "hitbox", minimum=1)
        if hitbox is None:
            hitbox = (max(2, round(base[0] * 0.6)), max(2, round(base[1] * 0.2)))
        else:
            hitbox = (max(1, round(hitbox[0] * self.scale)), max(1, round(hitbox[1] * self.scale)))
        name = data.get("name", "")
        if not isinstance(name, str):
            self.problem("\"name\" must be text")
            name = ""
        return Sheet(name.strip()[:MAX_NAME], animations, hitbox, self.directional), self.problems

    def _upgrade(self, data):
        """The step-4 format: one row per facing, `frames` frames per row."""
        directions, count = data.get("directions"), data.get("frames")
        if not isinstance(directions, list) or not 0 < count <= 64:
            raise SpriteError(f"{self.where}: \"directions\" must be a list and \"frames\" 1-64")
        walk, idle = {}, {}
        for row, facing in enumerate(directions):
            if facing in FACINGS:
                walk[facing] = [[col, row] for col in range(count)]
                idle[facing] = [[0, row]]
        new = {k: v for k, v in data.items() if k not in ("directions", "frames")}
        new["animations"] = {"idle": idle, "walk": dict(walk, fps=1 / 0.15)}
        return new

    def _pair(self, data, key, minimum):
        if key not in data:
            return None
        value = data[key]
        if (isinstance(value, list) and len(value) == 2
                and all(type(v) is int and minimum <= v <= MAX_IMAGE_SIDE for v in value)):
            return tuple(value)
        self.problem(f"\"{key}\" must be two whole numbers, like [16, 28]")
        return None

    def _numbered(self, raw):
        if not isinstance(raw, list):
            self.problem("\"frames\" must be a list of [x, y, w, h] rectangles")
            return []
        rects = []
        for number, rect in enumerate(raw[:MAX_FRAMES]):
            rects.append(self._rect(rect, f"frame {number}"))
        return rects

    def _rect(self, rect, label):
        if not (isinstance(rect, list) and len(rect) == 4 and all(type(v) is int for v in rect)):
            self.problem(f"{label} must be [x, y, w, h]")
            return None
        x, y, w, h = rect
        iw, ih = self.image.get_size()
        if w < 1 or h < 1 or x < 0 or y < 0 or x + w > iw or y + h > ih:
            self.problem(f"{label} {rect} is outside the {iw}x{ih} image")
            return None
        return tuple(rect)

    def _animation(self, name, raw):
        at = f"animation '{name}'"
        if isinstance(raw, list):
            raw = {"frames": raw}
        if not isinstance(raw, dict):
            self.problem(f"{at} must be a list of frames or an object")
            return None
        fps = raw.get("fps", DEFAULT_FPS)
        if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not 0.1 <= fps <= 60:
            self.problem(f"{at}: \"fps\" must be a number from 0.1 to 60")
            fps = DEFAULT_FPS
        loop = raw.get("loop", True)
        if not isinstance(loop, bool):
            self.problem(f"{at}: \"loop\" must be true or false")
            loop = True
        for key in raw:
            if key not in FACINGS + ("frames", "fps", "loop"):
                self.problem(f"{at}: unknown setting \"{key}\"")
        frames = {}
        if "frames" in raw:
            built = self._frames(raw["frames"], at)
            if built:
                frames = {facing: built for facing in FACINGS}
        else:
            for facing in FACINGS:
                if facing in raw:
                    built = self._frames(raw[facing], f"{at} ({facing})")
                    if built:
                        frames[facing] = built
            self.directional = self.directional or len(frames) > 1
            for facing, other in MIRROR.items():
                if facing not in frames and other in frames:
                    frames[facing] = [_mirrored(f) for f in frames[other]]
        if not frames:
            self.problem(f"{at} has no usable frames, so it's skipped")
            return None
        return Animation(frames, float(fps), loop)

    def _frames(self, raw, at):
        if not isinstance(raw, list) or not raw:
            self.problem(f"{at} must be a list of frames")
            return []
        if len(raw) > MAX_ANIMATION_FRAMES:
            self.problem(f"{at}: more than {MAX_ANIMATION_FRAMES} frames; the rest are ignored")
        frames = []
        for number, ref in enumerate(raw[:MAX_ANIMATION_FRAMES], 1):
            frame = self._frame(ref, f"{at} frame {number}")
            if frame is not None:
                frames.append(frame)
        return frames

    def _frame(self, ref, at):
        origin, flip = None, False
        if isinstance(ref, dict):
            if "origin" in ref:
                origin = self._pair(ref, "origin", minimum=0)
            flip = ref.get("flip", False) is True
            ref = ref.get("frame")
        if type(ref) is int:
            if not 0 <= ref < len(self.numbered) or self.numbered[ref] is None:
                self.problem(f"{at}: there's no usable frame number {ref}")
                return None
            rect = self.numbered[ref]
        elif isinstance(ref, list) and len(ref) == 2 and all(type(v) is int for v in ref):
            if self.grid is None:
                self.problem(f"{at}: [col, row] needs \"frame_size\"")
                return None
            w, h = self.grid
            rect = self._rect([ref[0] * w, ref[1] * h, w, h], f"{at} {ref}")
        elif isinstance(ref, list) and len(ref) == 4:
            rect = self._rect(ref, at)
        else:
            self.problem(f"{at}: {ref!r} isn't a frame (use [col, row], [x, y, w, h] or a number)")
            return None
        if rect is None:
            return None
        image = self._cut(rect)
        w, h = rect[2], rect[3]
        ox, oy = origin or self.origin or (w // 2, h)
        if self.scale != 1:
            image = pygame.transform.scale(image, (max(1, round(w * self.scale)),
                                                   max(1, round(h * self.scale))))
            ox, oy = round(ox * self.scale), round(oy * self.scale)
        frame = Frame(image, (ox, oy))
        return _mirrored(frame) if flip else frame

    def _cut(self, rect):
        if rect not in self.cut:
            piece = self.image.subsurface(rect).copy()
            if self.key is not None:
                # A colour key only works on a surface without its own alpha, so go
                # through a plain one (see-through pixels become the key colour too)
                plain = pygame.Surface(piece.get_size())
                plain.fill(self.key)
                plain.blit(piece, (0, 0))
                plain.set_colorkey(self.key)
                clear = pygame.Surface(piece.get_size(), pygame.SRCALPHA)
                clear.blit(plain, (0, 0))
                piece = clear
            self.cut[rect] = piece
        return self.cut[rect]


def _mirrored(frame):
    w = frame.image.get_width()
    return Frame(pygame.transform.flip(frame.image, True, False), (w - frame.origin[0], frame.origin[1]))


def _load_image(path):
    try:
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise SpriteError(f"{path.name}: image file is too large")
        image = pygame.image.load(str(path))
    except (OSError, pygame.error) as err:
        raise SpriteError(f"{path.name}: can't be loaded ({err})") from None
    if max(image.get_size()) > MAX_IMAGE_SIDE:
        raise SpriteError(f"{path.name}: images can be at most {MAX_IMAGE_SIDE} pixels across")
    try:
        return image.convert_alpha()
    except pygame.error:
        return image   # no window yet (e.g. sprite_tool.py)


# --- A preview for menus ---

class SpritePreview(Widget):
    """Shows a sheet walking, turning to each facing in turn (for the character editor)."""
    TURN_EVERY = 1.2   # seconds per facing
    ORDER = ("down", "left", "up", "right")

    def __init__(self, size=(130, 130), zoom=4):
        super().__init__()
        self.rect = pygame.Rect(0, 0, *size)
        self.zoom = zoom
        self.sheet = None
        self.time = 0.0

    def set_sheet(self, sheet):
        self.sheet = sheet
        self.time = 0.0

    def update(self, pos):
        self.time += 1 / 60

    def draw(self, surface):
        surface.fill(GREY, self.rect)
        surface.fill((20, 20, 20), self.rect.inflate(-4, -4))
        if self.sheet is None:
            return
        facing = self.ORDER[int(self.time / self.TURN_EVERY) % len(self.ORDER)]
        frame = self.sheet.frame("walk", facing, self.time)
        w, h = frame.image.get_size()
        zoom = max(1, min(self.zoom, (self.rect.width - 16) // max(w, 1),
                          (self.rect.height - 16) // max(h, 1)))
        image = pygame.transform.scale(frame.image, (w * zoom, h * zoom))
        feet = (self.rect.centerx, self.rect.bottom - 10)
        surface.blit(image, (feet[0] - frame.origin[0] * zoom, feet[1] - frame.origin[1] * zoom))

