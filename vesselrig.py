"""(19g.2) How a vessel part follows the body: a part drawn on the starter body standing (from the
front, the side and the back) put in every other pose by the game, so nobody has to draw a jacket
62 times. vesselset.py asks for a frame that isn't drawn; one that is drawn by hand always wins.

    rig = Rig(raw, width, height, rows, about)      # rig.png's bytes, and "rig" in the set's set.json
    rig.follow("body", standing, row, col)          # {(x, y): (r, g, b)} for that frame

How a part moves (HOWS):
    head    with the head, leaning along with it (hair, faces, ears, hats, glasses)
    neck    with the head, but it doesn't lean (scarves)
    back    with the body, in one piece (tails, wings, capes)
    body    with the body, and what's on an arm goes with the arm (tops, belts, gloves)
    legs    what's on a leg goes with the leg (bottoms)
    skirt   hangs from the waist while standing, and bends over the legs when sitting; shoes go with the feet

rig.png is laid out as the sheets are. Each pixel of the body says where it is in the standing picture
from the same side: red its x, green its y, and blue which part of the body it is (TORSO...), plus 128 in the
shade (the far arm and leg) or 64 when it's lit and wasn't standing (a raised arm). "rig" says how far the head, body, arms and legs moved in each frame.
"""
from typing import Any

TORSO, ARMS, LEGS, FEET, HEAD = 1, (2, 3), (4, 5), (6, 7), 8
HOWS = ("head", "neck", "back", "body", "legs", "skirt")
_LIMB = {2: "arm0", 3: "arm1", 4: "leg0", 5: "leg1", 6: "leg0", 7: "leg1"}
MIDDLE: Any = 176              # (vesselset.py)
FAR = .75                 # how much darker the far arm and leg are


def _shade(colour):
    return tuple(round(v * FAR) for v in colour)


def _light(colour):
    """A sleeve that hung in the shade, raised: the part's colours only (a colour that stays as it's drawn, stays)."""
    top: Any = max(colour)
    if top >= MIDDLE or sum(v == top for v in colour) + sum(v == 0 for v in colour) < 3:
        return colour
    return tuple(min(MIDDLE, round(v / FAR)) for v in colour)


class Rig:
    def __init__(self, raw, width, height, rows, about):
        """rows: [(facing, frames)] in the sheets' order; the first three are standing."""
        self.w, self.h, self.rows, self.moves, self.top = width, height, rows, about["moves"], int(about["top"])
        self.knee = int(about["knee"])
        self.stands = {facing: i for i, (facing, _frames) in reversed(list(enumerate(rows)))}
        self.spots = {}                          # (row, col) -> {(x, y): (source x, source y, kind, 128: in the shade, 64: lit)}
        stride = max(frames for _f, frames in rows) * width
        for row, (_facing, frames) in enumerate(rows):
            if len(self.moves[row]) != frames:
                raise ValueError("rig")
            for col in range(frames):
                found = self.spots[row, col] = {}
                for y in range(height):
                    start = ((row * height + y) * stride + col * width) * 4
                    line = raw[start:start + width * 4]
                    for x in range(width):
                        if line[x * 4 + 3]:
                            sx, sy, kind = line[x * 4:x * 4 + 3]
                            found[x, y] = (sx, sy, kind & 63, kind & 192)
        self._near = {}

    def _owner(self, stand, kinds):
        """Which part of the standing body every spot of the frame is nearest to."""
        key = (stand, kinds)
        if key not in self._near:
            near = {q: v[2] for q, v in self.spots[stand, 0].items() if v[2] in kinds}
            edge: list = sorted(near)
            while edge:
                after = []
                for x, y in edge:
                    for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                        if q not in near and 0 <= q[0] < self.w and 0 <= q[1] < self.h:
                            near[q] = near[x, y]
                            after.append(q)
                edge = after
            self._near[key] = near
        return self._near[key]

    def follow(self, how: Any, standing, row, col):
        """The standing drawing {(x, y): colour} as it is in this frame."""
        moved, stand = self.moves[row][col], self.stands[self.rows[row][0]]
        if row == stand:
            return dict(standing)
        if how in ("head", "neck"):
            dx, dy, lean = moved["head"]
            out = {}
            for (x, y), colour in standing.items():
                inside = y - self.top
                more = 0 if how == "neck" or not lean else (2 if inside < 3 else 1 if inside < 8 else 0) * lean
                out[x + dx + more, y + dy] = colour
            return self._inside(out)
        bx, by = moved["body"]
        if how == "back":
            return self._inside({(x + bx, y + by): colour for (x, y), colour in standing.items()})
        here, there = self.spots[row, col], self.spots[stand, 0]
        out = {}
        if how == "body":
            kinds = (TORSO, *ARMS)
        else:
            kinds = (TORSO, *LEGS, *FEET)
        owner = self._owner(stand, kinds)
        hangs: Any = how == "skirt" and moved.get("skirt")
        for (x, y), colour in standing.items():       # what stands out from the body, or lies over the rest of it
            about = there.get((x, y))
            mine = owner.get((x, y), TORSO)
            if hangs and mine not in FEET:
                q = (x + hangs[0], y + hangs[1])
                if here.get(q, (0, 0, 0))[2] not in (TORSO, *ARMS, HEAD):
                    out[q] = colour
            elif about is None or about[2] not in kinds:
                step = (bx, by) if mine == TORSO else moved.get(_LIMB[mine])
                if step is not None:
                    out[x + step[0], y + step[1]] = colour
        # (sitting, a skirt that ends above the knee leaves the shins bare)
        short = how == "skirt" and not any(y > self.knee + 3 and owner.get((x, y)) not in FEET for x, y in standing)
        for q, (sx, sy, kind, light) in here.items():
            if kind in kinds and not (hangs and kind in LEGS) and not (short and kind in LEGS and sy >= self.knee):
                colour = standing.get((sx, sy))
                if colour is not None:
                    out[q] = _shade(colour) if light == 128 else _light(colour) if light else colour
        return self._inside(out)

    def _inside(self, out):
        return {q: c for q, c in out.items() if 0 <= q[0] < self.w and 0 <= q[1] < self.h}
