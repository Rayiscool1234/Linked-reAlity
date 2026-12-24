"""(19g.1) A set of vessel parts: the body, faces, hair, clothes, tails and extras a vessel is put
together from, drawn in grey so each part can be any colour.

    parts = starter()                               # Assets/Vessels/starter
    parts.race("cat")["name"]; parts.of("hair")     # what there is: dicts from its set.json
    parts.frame(outfit, row, col)                   # one picture, as a Surface (vessels.py: outfits)
    parts.rows                                      # [Row(pose, facing, frames)], as in the sheets

A set is a folder with set.json and a sheet (.png) per part. Every sheet has the same layout: a
row per pose and facing ("rows"), its frames side by side, each "frame" big, and the feet at "feet"
in it. Parts are laid on each other (LAYERS), so each is drawn where it is on the body.

What the colours in a sheet mean:
    greys           the part's first colour: 176 is the colour itself, darker its shade, lighter its light
    pure reds       its second colour, the same way (176, 0, 0 is the colour itself)
    pure blues      its third
    pure greens     its fourth
    anything else   stays as it's drawn (the outline)
"colors" in set.json says what those are: "skin", "hair", "top"... A colour with the same name is
shared by every part that has it (the face is the skin's colour). An extra's are its own: "colors" is
how many it has.
"""
import json
import re
from dataclasses import dataclass, field

import pygame

from paths import ASSETS_DIR

STARTER = ASSETS_DIR / "Vessels" / "starter"
MAX_SHEET = 4096
MIDDLE = 176              # the grey that is the colour itself
SHADOW, SHADOW_LINE = bytes((34, 30, 48, 255)), bytes((58, 52, 80, 255))
SEEN = 128                # a pixel more see-through than this isn't there
CATEGORIES = ("hair", "top", "bottom", "tail", "extra")
EXTRA_LAYERS = ("neck", "face", "head", "over")
# Back to front. From behind, the tail is over the clothes.
LAYERS = ("tail", "body", "bottom", "top", "neck", "face", "hair", "extra_face", "extra_head", "ears", "over")
LAYERS_UP = ("body", "bottom", "top", "neck", "tail", "face", "hair", "extra_face", "extra_head", "ears", "over")
_LAYER_OF = {"neck": "neck", "face": "extra_face", "head": "extra_head", "over": "over"}
_ID = re.compile(r"[a-z0-9_]{1,40}")
_COLOUR = re.compile(r"#[0-9a-f]{6}")
_INK = re.compile(rb"[^\0]+")


class SetError(Exception):
    """A set that can't be used. The message says why."""


@dataclass
class Row:
    pose: str
    facing: str
    frames: int


@dataclass
class Part:
    id: str
    name: str
    file: str
    colours: list                      # its first colour's name, its second's...
    layer: str
    pixels: dict = field(default=None, repr=False)    # (row, col) -> {(channel, level) or (r, g, b): [spots]}


def rgb(colour):
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def shade(colour, level):
    """A colour (r, g, b) as a grey (0 to 255) draws it: MIDDLE is the colour itself, darker greys a
    warmer shade of it, lighter ones mix in white."""
    if level == MIDDLE:
        return colour
    if level > MIDDLE:
        t = .75 * (level - MIDDLE) / (255 - MIDDLE)
        return tuple(min(255, round(v + (255 - v) * t)) for v in colour)
    f = level / MIDDLE
    warm = min(1.0, (1 - f) * 4)
    return tuple(min(255, round(v * f * (1 + w * warm))) for v, w in zip(colour, (.04, -.04, .0133)))


def _meaning(r, g, b):
    """What a sheet's pixel stands for: (which colour, how dark), or itself."""
    if r == g == b:
        return 0, r
    if not g and not b:
        return 1, r
    if not r and not g:
        return 2, b
    if not r and not b:
        return 3, g
    return r, g, b


class PartSet:
    def __init__(self, folder, set_id="starter"):
        self.folder, self.id = folder, set_id
        try:
            data = json.loads((folder / "set.json").read_bytes())
            self.name = str(data["name"])[:40]
            self.credit = str(data.get("credit", ""))[:60]
            self.width, self.height = (int(v) for v in data["frame"])
            self.feet = tuple(int(v) for v in data["feet"])
            self.hitbox = [int(v) for v in data.get("hitbox", (12, 6))]
            self.rows = [Row(str(r["pose"]), str(r["facing"]), int(r["frames"])) for r in data["rows"]]
            self.timing = data.get("timing", {})
            self.face_box = [int(v) for v in data["face"]]
            self.races = [dict(r) for r in data["races"]]
            self.start = dict(data["start"])
            parts = data["parts"]
            self.body = Part("body", "Body", parts["body"][0]["file"], list(parts["body"][0]["colors"]), "body")
            self.parts = {c: {p["id"]: self._part(p, c) for p in parts.get(c, ())} for c in CATEGORIES}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as err:
            raise SetError(f"The part set in {folder.name} can't be read ({type(err).__name__}: {err}).") from None
        if not self.races or not self.rows or not (1 <= self.width <= 128 and 1 <= self.height <= 128):
            raise SetError(f"The part set in {folder.name} has no races, or its frames are the wrong size.")
        self._race = {r["id"]: r for r in self.races}
        self._race_parts = {(r["id"], k): Part(k, r["name"], r[k]["file"], list(r[k]["colors"]), k)
                            for r in self.races for k in ("face", "ears") if r.get(k)}
        self.columns = max(r.frames for r in self.rows)

    @staticmethod
    def _part(data, category):
        if not _ID.fullmatch(data["id"]):
            raise ValueError(f"part id {data['id']!r}")
        if category == "extra":
            return Part(data["id"], data["name"], data["file"],
                        [f"{data['id']}.{n + 1}" for n in range(int(data["colors"]))],
                        _LAYER_OF[data.get("layer", "over")])
        return Part(data["id"], data["name"], data["file"], list(data["colors"]), category)

    # --- What there is ---

    def race(self, race_id):
        return self._race.get(race_id) or self.races[0]

    def of(self, category):
        return list(self.parts[category].values())

    def row(self, pose, facing="down"):
        """The number of the row with this pose, or None."""
        return next((i for i, r in enumerate(self.rows) if r.pose == pose and r.facing == facing), None)

    def worn(self, race_id, outfit, up=False):
        """The parts an outfit is made of, back to front."""
        found = {"body": [self.body]}
        for key in ("face", "ears"):
            part = self._race_parts.get((self.race(race_id)["id"], key))
            if part is not None:
                found[key] = [part]
        for category in ("hair", "top", "bottom", "tail"):
            part = self.parts[category].get(outfit.get(category))
            if part is not None:
                found[category] = [part]
        for one in outfit.get("extras", ()):
            part = self.parts["extra"].get(one)
            if part is not None:
                found.setdefault(part.layer, []).append(part)
        return [part for layer in (LAYERS_UP if up else LAYERS) for part in found.get(layer, ())]

    def colours_of(self, race_id, outfit):
        """The names of the colours this outfit shows, in the order its parts have them."""
        order = []
        for part in self.worn(race_id, outfit):
            order += [c for c in part.colours if c not in order]
        return order

    # --- Pictures ---

    def _load(self, part):
        """Where each part's pixels are, frame by frame (once: it takes a moment)."""
        path = self.folder / part.file
        part.pixels = {}
        try:
            image = pygame.image.load(str(path))
        except (OSError, pygame.error) as err:
            print(f"[vessels] {path}: {err}")
            return
        wide, high = image.get_size()
        if wide > MAX_SHEET or high > MAX_SHEET:
            print(f"[vessels] {path}: too big")
            return
        data = (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(image, "RGBA")
        w, h, stride = self.width, self.height, wide * 4
        for row, about in enumerate(self.rows):
            for y in range(min(h, high - row * h)):
                line = data[(row * h + y) * stride:(row * h + y + 1) * stride]
                for ink in _INK.finditer(line[3::4]):
                    for x in range(*ink.span()):
                        col, inside = divmod(x, w)
                        r, g, b, a = line[x * 4:x * 4 + 4]
                        if a >= SEEN and col < about.frames:
                            part.pixels.setdefault((row, col), {}).setdefault(_meaning(r, g, b), []).append((y * w + inside) * 4)

    def pixels(self, race_id, outfit, row, col, shadow=()):
        """One frame's RGBA bytes. shadow: layers that are only a shape in the dark (vesselsteps.py)."""
        out = bytearray(self.width * self.height * 4)
        colours = outfit["colors"]
        for part in self.worn(race_id, outfit, self.rows[row].facing == "up"):
            if part.pixels is None:
                self._load(part)
            for meaning, spots in part.pixels.get((row, col), {}).items():
                if part.layer in shadow:
                    ink = SHADOW_LINE if len(meaning) == 3 else SHADOW
                elif len(meaning) == 3:
                    ink = bytes((*meaning, 255))
                else:
                    channel, level = meaning
                    name = part.colours[min(channel, len(part.colours) - 1)]
                    ink = bytes((*shade(rgb(colours.get(name) or START_COLOURS.get(name, "#b0b0b0")), level), 255))
                for at in spots:
                    out[at:at + 4] = ink
        return bytes(out)

    def frame(self, race_id, outfit, row, col=0, shadow=()):
        return pygame.image.frombytes(self.pixels(race_id, outfit, row, col, shadow), (self.width, self.height), "RGBA")


# What a colour is until it's picked ("fur" is the skin's: vessels.clean sees to it).
START_COLOURS = {"skin": "#f2c6a0", "fur": "#f2c6a0", "fur2": "#efe2c4", "hair": "#3b2d5c", "hair2": "#d04a4a",
                 "top": "#f07a3a", "top2": "#fff4d6", "bottom": "#3a4a7a", "shoes": "#2a1e2e",
                 "glasses.1": "#e0b850", "glasses.2": "#d8f0f4", "scarf.1": "#d0483c", "scarf.2": "#fff4d6",
                 "cap.1": "#c84a3a", "cap.2": "#fff4d6", "bow.1": "#d04a4a", "bow.2": "#fff4d6"}
COLOUR_WORDS = {"skin": "Skin", "fur": "Ears and tail", "fur2": "Markings", "hair": "Hair", "hair2": "Hair band",
                "top": "Top", "top2": "Its trim", "bottom": "Bottom", "shoes": "Shoes"}

_starter = None


def starter():
    """The game's own set. Raises SetError."""
    global _starter
    if _starter is None:
        _starter = PartSet(STARTER)
    return _starter
