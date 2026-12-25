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

(19g.2) Players' own parts come in packs (vesselpacks.py), which are put beside a set's own:
    both = parts.plus([(about, data, folder), ...])    # what vesselpacks.catalog() does
A pack's part only has to be drawn standing, from three sides: in every pose that isn't drawn, it follows
the body by itself (vesselrig.py, with the set's rig.json). A pack can be a whole set with a body of its
own, too: that has no rig, so there a part that isn't drawn in a pose is shown as it stands.
"""
import copy
import json
import re
from dataclasses import dataclass, field
from typing import Any

import pygame

from paths import ASSETS_DIR
from vesselrig import Rig

STARTER = ASSETS_DIR / "Vessels" / "starter"
MAX_SHEET = 4096
MIDDLE = 176              # the grey that is the colour itself
SHADOW, SHADOW_LINE = bytes((34, 30, 48, 255)), bytes((58, 52, 80, 255))
SEEN = 128                # a pixel more see-through than this isn't there
CATEGORIES = ("hair", "top", "bottom", "tail", "extra")
EXTRA_LAYERS = ("neck", "face", "head", "over", "body", "back")     # (19g.2: the last two)
# Back to front. From behind, the tail (and what's on the back) is over the clothes.
LAYERS = ("back", "tail", "body", "bottom", "top", "chest", "neck", "face", "hair", "extra_face", "extra_head", "ears", "over")
LAYERS_UP = ("body", "bottom", "top", "chest", "neck", "tail", "back", "face", "hair", "extra_face", "extra_head", "ears", "over")
_LAYER_OF = {"neck": "neck", "face": "extra_face", "head": "extra_head", "over": "over", "body": "chest", "back": "back"}
# (19g.2) How a part follows the body (vesselrig.py), and what a pack's parts call their four colours. Hair,
# tails, faces and ears share theirs with whoever wears them; None is the part's own ("pack/part.2"), so
# clothes start in the colours they were drawn in.
HOW = {"hair": "head", "face": "head", "ears": "head", "top": "body", "bottom": "legs", "tail": "back", "body": "body"}
EXTRA_HOW = {"neck": "neck", "body": "body", "back": "back"}          # (the others go with the head)
COLOUR_NAMES = {"hair": ("hair", None, None, None), "top": (None,) * 4, "bottom": (None,) * 4, "extra": (None,) * 4,
                "tail": ("fur", "fur2", None, None),
                "face": ("skin", "fur2", "face3", "face4"), "ears": ("fur", "fur2", "ears3", "ears4"),
                "body": ("skin", "fur2", "body3", "body4")}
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
    sheet: int = 0                     # (19g.2) which row of the sheets it's in


@dataclass
class Part:
    id: str
    name: str
    file: str
    colours: list                      # its first colour's name, its second's...
    layer: str
    folder: object = None
    how: str = "body"                  # (19g.2) how it follows the body: vesselrig.HOWS
    start: dict = field(default_factory=dict)         # a pack's: the colours it was made in, by name
    pack: object = None                # the pack it's from (it has .id, .name and .credit), or None
    drawn: Any = field(default=None, repr=False)     # (row, col) -> {(x, y): (r, g, b)}: what's in its sheet
    pixels: dict = field(default_factory=dict, repr=False)   # (row, col) -> {(channel, level) or (r, g, b): [spots]}


def used_colours(part):
    """The names of a part's colours: a pack's part has four, but only shows those its drawing uses."""
    return [c for c in part.colours if part.pack is None or c in part.start]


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


def meaning_of(r, g, b):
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
    def __init__(self, folder, set_id="starter", data=None):
        """data: a whole-set pack's, made by vesselpacks.py (None: the folder's set.json)."""
        self.folder, self.id = folder, set_id
        try:
            data = json.loads((folder / "set.json").read_bytes()) if data is None else data
            self.name = str(data["name"])[:40]
            self.credit = str(data.get("credit", ""))[:60]
            self.width, self.height = (int(v) for v in data["frame"])
            self.feet = tuple(int(v) for v in data["feet"])
            self.hitbox = [int(v) for v in data.get("hitbox", (12, 6))]
            self.rows = [Row(str(r["pose"]), str(r["facing"]), int(r["frames"]), int(r.get("sheet", i)))
                         for i, r in enumerate(data["rows"])]
            self.timing = data.get("timing", {})
            self.face_box = [int(v) for v in data["face"]]
            self.races: Any = [dict(r) for r in data["races"]]
            self.start = dict(data["start"])
            self.pack = data.get("pack")
            parts = data["parts"]
            self.body = self._own(Part("body", "Body", parts["body"][0]["file"], list(parts["body"][0]["colors"]), "body"))
            self.parts = {c: {p["id"]: self._own(self._part(p, c)) for p in parts.get(c, ())} for c in CATEGORIES}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as err:
            raise SetError(f"The part set in {folder.name} can't be read ({type(err).__name__}: {err}).") from None
        if not self.races or not self.rows or not (1 <= self.width <= 128 and 1 <= self.height <= 128):
            raise SetError(f"The part set in {folder.name} has no races, or its frames are the wrong size.")
        self.races_by_id = {r["id"]: r for r in self.races}
        self.race_parts = {(r["id"], k): self._own(Part(k, r["name"], r[k]["file"], list(r[k]["colors"]), k, how=HOW[k]))
                           for r in self.races for k in ("face", "ears") if r.get(k)}
        self.columns = max(r.frames for r in self.rows)
        self._rig = None

    def _own(self, part):
        part.folder, part.pack = self.folder, self.pack
        return part

    @staticmethod
    def _part(data, category):
        if not _ID.fullmatch(data["id"]):
            raise ValueError(f"part id {data['id']!r}")
        if category == "extra":
            layer = data.get("layer", "over")
            return Part(data["id"], data["name"], data["file"], [f"{data['id']}.{n + 1}" for n in range(int(data["colors"]))],
                        _LAYER_OF[layer], how=EXTRA_HOW.get(layer, "head"))
        return Part(data["id"], data["name"], data["file"], list(data["colors"]), category, how=data.get("how", HOW[category]))

    def plus(self, packs):
        """(19g.2) This set with players' packs beside its own parts: [Pack], as vesselpacks.py has them. A
        pack's parts and races go by "its id/their id"."""
        both = copy.copy(self)
        both.parts = {c: dict(self.parts[c]) for c in CATEGORIES}
        both.races, both.races_by_id, both.race_parts = list(self.races), dict(self.races_by_id), dict(self.race_parts)
        for pack in packs:
            for category in CATEGORIES:
                for one in pack.of(category):
                    part = pack_part(pack, category, one)
                    both.parts[category][part.id] = part
            for one in pack.races:
                race: Any = pack_race(pack, one)
                both.races.append(race)
                both.races_by_id[race["id"]] = race
                for key in ("face", "ears"):
                    if one.get(key):
                        both.race_parts[race["id"], key] = pack_part(pack, key, one)
        return both

    # --- What there is ---

    def race(self, race_id):
        return self.races_by_id.get(race_id) or self.races[0]

    def of(self, category):
        return list(self.parts[category].values())

    def row(self, pose, facing="down") -> Any:
        """The number of the row with this pose, or None."""
        return next((i for i, r in enumerate(self.rows) if r.pose == pose and r.facing == facing), None)

    def worn(self, race_id, outfit, up=False):
        """The parts an outfit is made of, back to front."""
        found = {"body": [self.body]}
        for key in ("face", "ears"):
            part = self.race_parts.get((self.race(race_id)["id"], key))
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
            order += [c for c in used_colours(part) if c not in order]
        return order

    # --- Pictures ---

    def _load(self, part):
        """What's in a part's sheet, frame by frame (once: it takes a moment)."""
        part.drawn, part.pixels = {}, {}
        path = part.folder / part.file
        if part.pack is not None and not path.is_file():         # (nothing's drawn yet)
            return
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
            top = about.sheet * h
            for y in range(max(0, min(h, high - top))):
                line = data[(top + y) * stride:(top + y + 1) * stride]
                for ink in _INK.finditer(line[3::4]):
                    for x in range(*ink.span()):
                        col, inside = divmod(x, w)
                        if line[x * 4 + 3] >= SEEN and col < about.frames:
                            part.drawn.setdefault((row, col), {})[inside, y] = tuple(line[x * 4:x * 4 + 3])

    @property
    def rig(self) -> Any:
        """(19g.2) How drawings follow the body, or None (a set of someone's own)."""
        if self._rig is None:
            self._rig = False
            try:
                about = json.loads((self.folder / "rig.json").read_bytes())
                image = pygame.image.load(str(self.folder / about["file"]))
                raw = (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(image, "RGBA")
                self._rig = Rig(raw, self.width, self.height, [(r.facing, r.frames) for r in self.rows], about)
            except FileNotFoundError:
                pass
            except (OSError, ValueError, KeyError, TypeError, IndexError, pygame.error) as err:
                print(f"[vessels] The poses in {self.folder}: {type(err).__name__}: {err}")
        return self._rig or None

    def spots(self, part, row: Any, col):
        """(19g.2) One frame of a part as {(x, y): (r, g, b)}, the colours as its sheet has them: what's
        drawn, or else the standing picture following the body."""
        if part.drawn is None:
            self._load(part)
        found = part.drawn.get((row, col))
        if found or part.pack is None:
            return found or {}
        about = self.rows[row]
        stand = self.row("idle", about.facing)
        standing = part.drawn.get((stand, 0), {})
        if not standing and part is self.body:                   # (a body that's only drawn from the front, say)
            standing = next((part.drawn[r, 0] for r in range(3) if (r, 0) in part.drawn), {})
        if row == stand or not standing and self.rig:
            return standing
        if self.rig:
            return self.rig.follow(part.how, standing, row, col)
        return (part.drawn.get((row, 0)) if about.pose != "walk" else None) or standing

    def by_hand(self, part, row, col):
        """(19g.2) Is this frame drawn, not made from the standing one?"""
        if part.drawn is None:
            self._load(part)
        return (row, col) in part.drawn

    def _inked(self, part, row, col):
        """One frame, sorted by what its colours mean."""
        if (row, col) not in part.pixels:
            sorted_out = {}
            for (x, y), colour in self.spots(part, row, col).items():
                sorted_out.setdefault(meaning_of(*colour), []).append((y * self.width + x) * 4)
            part.pixels[row, col] = sorted_out
        return part.pixels[row, col]

    def pixels(self, race_id, outfit, row, col, shadow=()):
        """One frame's RGBA bytes. shadow: layers that are only a shape in the dark (vesselsteps.py)."""
        out = bytearray(self.width * self.height * 4)
        colours = outfit["colors"]
        for part in self.worn(race_id, outfit, self.rows[row].facing == "up"):
            for meaning, spots in self._inked(part, row, col).items():
                if part.layer in shadow:
                    ink = SHADOW_LINE if len(meaning) == 3 else SHADOW
                elif len(meaning) == 3:
                    ink = bytes((*meaning, 255))
                else:
                    channel, level = meaning
                    name = part.colours[min(channel, len(part.colours) - 1)]
                    ink = bytes((*shade(rgb(colours.get(name) or part.start.get(name) or START_COLOURS.get(name, "#b0b0b0")), level), 255))
                for at in spots:
                    out[at:at + 4] = ink
        return bytes(out)

    def frame(self, race_id, outfit, row, col=0, shadow=()):
        return pygame.image.frombytes(self.pixels(race_id, outfit, row, col, shadow), (self.width, self.height), "RGBA")


def pack_part(pack, category: Any, one):
    """(19g.2) A Part from a pack's own list (vesselpacks.py). Its colours: up to four, None where the drawing
    doesn't use one."""
    part_id = f"{pack.id}/{one['id']}"
    colours = one[category] if category in ("face", "ears") else one["colors"]
    names = [name or f"{part_id}.{n + 1}" for n, name in enumerate(COLOUR_NAMES[category])]
    how: Any
    if category == "extra":
        layer, how = _LAYER_OF[one["layer"]], EXTRA_HOW.get(one["layer"], "head")
    else:
        layer, how = category, "skirt" if one.get("skirt") else HOW[category]
    return Part(part_id, one["name"], f"{category}_{one['id']}.png", list(names), layer, pack.folder, how,
                {n: c for n, c in zip(names, colours) if c}, pack)


def pack_race(pack, one):
    """(19g.2) A pack's race, as a set has them."""
    tail = one.get("tail")
    return {"id": f"{pack.id}/{one['id']}", "name": one["name"], "kind": one["kind"], "tail": tail, "words": {},
            "tones": [one["tone"]], "pack": pack}


# What a colour is until it's picked ("fur" is the skin's: vessels.clean sees to it).
START_COLOURS = {"skin": "#f2c6a0", "fur": "#f2c6a0", "fur2": "#efe2c4", "hair": "#3b2d5c", "hair2": "#d04a4a",
                 "top": "#f07a3a", "top2": "#fff4d6", "bottom": "#3a4a7a", "shoes": "#2a1e2e",
                 "glasses.1": "#e0b850", "glasses.2": "#d8f0f4", "scarf.1": "#d0483c", "scarf.2": "#fff4d6",
                 "cap.1": "#c84a3a", "cap.2": "#fff4d6", "bow.1": "#d04a4a", "bow.2": "#fff4d6"}
COLOUR_WORDS = {"skin": "Skin", "fur": "Ears and tail", "fur2": "Markings", "hair": "Hair", "hair2": "Hair band",
                "top": "Top", "top2": "Its trim", "bottom": "Bottom", "shoes": "Shoes",
                "face3": "Face", "face4": "Face: second", "ears3": "Ears: third", "ears4": "Ears: fourth",   # (19g.2: a pack's)
                "body3": "Body: third", "body4": "Body: fourth"}
FACE_COLOURS = ("skin", "fur", "fur2", "face3", "face4", "ears3", "ears4", "body3", "body4")

_starter = None


def starter():
    """The game's own set. Raises SetError."""
    global _starter
    if _starter is None:
        _starter = PartSet(STARTER)
    return _starter
