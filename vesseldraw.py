"""(19g.2) Drawing vessel parts: the sheet to draw on in any art program, and what a drawing's colours mean.

    sheet = guide("extra", {"hair": {(0, 0): canvas}})     # a Surface: the body, faintly, and room to draw on it
    kind, found = read_guide(surface)                      # what was drawn: {"hair": {(row, col): Canvas}}
    canvases, colours = changeable(canvases)               # its colours can be picked in the maker
    canvases = as_drawn(canvases, colours)                 # ...or stay what they are
    shown = in_colour(canvas, colours); raw = from_colour(shown, colours)     (the sprite maker's side)

There are two sheets: "extra" has a place for each kind of part, seen from the front, the side (facing left)
and the back; "set" is for a body of your own, and there the body, tops and bottoms have two steps too. The
game reads a filled one by its place, at its own size or made 2, 3... times bigger: whatever differs from the
faint body is the drawing. A sheet is known by the coloured dots in its corner.

In a part's own sheet a grey pixel is its first colour, pure red its second, blue its third and green its
fourth, each from dark to light (vesselset.py). Nobody has to know: drawings are made in real colours, and
changeable() finds up to four of them with their shades.
"""
import colorsys
from typing import Any

import pygame

import vesselset
from pixellib import Canvas
from vesselset import MIDDLE, SEEN, rgb, shade

CELL = (40, 56)
GAP = 4
SHADES = (MIDDLE, 132, 216, 95)            # the shades a part's colour comes in: itself, its shade, its light, deep
OUTLINE = (26, 20, 36)
FACINGS = ("down", "left", "up")
SIDES = ("Front", "Left", "Back")
NAMES = {"body": "Body", "face": "Face", "ears": "Ears, horns...", "hair": "Hair", "top": "Top", "bottom": "Bottom, shoes",
         "tail": "Tail", "extra": "Extra", "extra2": "Another extra"}
WALKS = ("body", "top", "bottom")          # what has steps of its own on the sheet for a whole set
FILL, LINE = (198, 214, 228), (150, 172, 192)       # the faint body
DOTS = {"extra": ((250, 60, 60), (60, 250, 60), (60, 60, 250), (250, 250, 60)),
        "set": ((250, 60, 60), (60, 60, 250), (60, 250, 60), (250, 60, 250))}
NEAR = 10                                  # how much an art program may change a colour by saving it
DARK: Any = 60                                  # anything darker is an outline, and stays
_LAYOUTS: Any = {"extra": ((("hair", 0, 0), ("top", 1, 0), ("face", 0, 1), ("bottom", 1, 1), ("ears", 0, 2), ("tail", 1, 2),
                            ("extra", 0, 3), ("extra2", 1, 3)), 2, 4),
                 "set": ((("body", 0, 0), ("top", 0, 1), ("bottom", 0, 2), ("face", 0, 3), ("ears", 1, 3), ("hair", 2, 3),
                          ("tail", 0, 4), ("extra", 1, 4), ("extra2", 2, 4)), 3, 5)}
_BLOCK = (3 * (CELL[0] + GAP) + 10, CELL[1] + 26)
_TOP, _LEFT, _KEY = 48, 10, 44


# --- The sheet ---

def size_of(kind):
    _slots, across, down = _LAYOUTS[kind]
    return _LEFT * 2 + across * _BLOCK[0], _TOP + down * _BLOCK[1] + _KEY


def cells(kind):
    """[(slot, facing, step (0 standing, 1, 2), rect)] of a sheet."""
    out = []
    for slot, across, down in _LAYOUTS[kind][0]:
        steps = 3 if kind == "set" and slot in WALKS else 1
        for i, facing in enumerate(FACINGS):
            for step in range(steps):
                x = _LEFT + across * _BLOCK[0] + (i * steps + step) * (CELL[0] + GAP) + (i * 10 if steps > 1 else 0)
                out.append((slot, facing, step, pygame.Rect(x, _TOP + down * _BLOCK[1] + 22, *CELL)))
    return out


def spot_of(facing, step):
    """Where a cell goes in a part's own sheet: (row, col)."""
    starter = vesselset.starter()
    return (starter.row("idle", facing), 0) if step == 0 else (starter.row("walk", facing), 0 if step == 1 else 2)


_ghosts = {}


def _ghost(body, facing, step):
    """The faint body in a cell: {(x, y): colour}. body: a (PartSet, its body) to draw for, or None."""
    parts = body or vesselset.starter()
    key = (id(parts), facing, step)
    if key not in _ghosts:
        starter = vesselset.starter()
        pose, col = ("idle", 0) if step == 0 else ("walk", 0 if step == 1 else 2)
        row = parts.row(pose, facing)
        drawn = parts.spots(parts.body, row, col) if row is not None else {}
        if not drawn:
            drawn = starter.spots(starter.body, starter.row(pose, facing), col)
        _ghosts[key] = {q: LINE if max(c) < DARK else FILL for q, c in drawn.items()}
    return _ghosts[key]


def guide(kind: Any, drawings=None, colours=None, body=None):
    """The sheet as a Surface. drawings: {slot: {(row, col): Canvas}} already on it, in the parts' own greys;
    colours: {slot: [four]}. body: the PartSet it's for, when that isn't the starter set."""
    from paths import FONTS_DIR
    _ghosts.clear()
    small = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
    surface = pygame.Surface(size_of(kind), pygame.SRCALPHA)
    ink, faint = (70, 70, 90), (140, 140, 160)

    def write(text, left, top, its_colour=ink):
        surface.blit(small.render(text, False, its_colour), (left, top))
    for i, dot in enumerate(DOTS[kind]):
        surface.fill((*dot, 255), (i, 0, 1, 1))
    write("Linked Reality: vessel parts" if kind == "extra" else "Linked Reality: a whole set of vessel parts", _LEFT, 4)
    write("Draw over the body: front, left, back" if kind == "extra" else "Front, left, back. The first three rows: standing and two steps", _LEFT, 20, faint)
    placed = cells(kind)
    for slot, across, down in _LAYOUTS[kind][0]:
        x, y = _LEFT + across * _BLOCK[0], _TOP + down * _BLOCK[1]
        write(NAMES[slot], x, y)
    for slot, facing, step, rect in placed:
        pygame.draw.rect(surface, (*faint, 255), rect.inflate(2, 2), width=1)
        for (x, y), colour in _ghost(body, facing, step).items():
            surface.fill((*colour, 255), (rect.x + x, rect.y + y, 1, 1))
        canvas = (drawings or {}).get(slot, {}).get(spot_of(facing, step))
        if canvas is not None:
            shown = in_colour(canvas, (colours or {}).get(slot))
            surface.blit(pygame.image.frombytes(bytes(shown.data), CELL, "RGBA"), rect.topleft)
    y, x = surface.get_height() - _KEY + 6, _LEFT
    for level in sorted(SHADES):
        surface.fill((*shade((240, 122, 58), level), 255), (x, y + 2, 12, 12))
        x += 12
    write("One colour and its shades", x + 6, y - 2, faint)
    surface.fill((*OUTLINE, 255), (_LEFT, y + 20, 12, 12))
    write("The outline", _LEFT + 18, y + 16, faint)
    return surface


def _raw(surface):
    return (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(surface, "RGBA")


def _close(a, b):
    return all(abs(p - q) <= NEAR for p, q in zip(a, b))


def is_guide(surface):
    """(which sheet this is, how many times bigger it's been made), or None."""
    wide, high = surface.get_size()
    for kind, dots in DOTS.items():
        w, h = size_of(kind)
        if wide % w or high % h or wide // w != high // h or wide // w > 16:
            continue
        k = wide // w
        if all(_close(tuple(surface.get_at((i * k + k // 2, k // 2)))[:3], dot) for i, dot in enumerate(dots)):
            return kind, k
    return None


def read_guide(surface, body=None):
    """(kind, {slot: {(row, col): Canvas}}): what's been drawn on a sheet, in its real colours. body: as
    guide() had it. Raises ValueError when it isn't one."""
    known = is_guide(surface)
    if known is None:
        raise ValueError("not a sheet")
    kind, k = known
    raw, stride = _raw(surface), surface.get_width() * 4
    out = {}
    _ghosts.clear()
    for slot, facing, step, rect in cells(kind):
        ghosts = [_ghost(None, facing, step)] + ([_ghost(body, facing, step)] if body is not None else [])
        canvas = Canvas(*CELL)
        for y in range(CELL[1]):
            at = ((rect.y + y) * k + k // 2) * stride
            for x in range(CELL[0]):
                i = at + ((rect.x + x) * k + k // 2) * 4
                r, g, b, a = raw[i:i + 4]
                if a < SEEN or any((x, y) in one and _close(one[x, y], (r, g, b)) for one in ghosts):
                    continue
                canvas.set(x, y, (r, g, b, 255))
        if not canvas.is_empty():
            out.setdefault(slot, {})[spot_of(facing, step)] = canvas
    return kind, out


# --- Colours ---

def _pixels(canvases):
    """{(r, g, b): how many} over all of them."""
    count = {}
    for canvas in canvases:
        data = canvas.data
        for i in range(0, len(data), 4):
            if data[i + 3] >= SEEN:
                colour = (data[i], data[i + 1], data[i + 2])
                count[colour] = count.get(colour, 0) + 1
    return count


def repaint(canvases, change):
    """The same drawings with every colour changed: change(colour) -> colour."""
    known, out = {}, {}
    for key, canvas in canvases.items():
        made = out[key] = Canvas(canvas.w, canvas.h)
        data = canvas.data
        for i in range(0, len(data), 4):
            if data[i + 3] >= SEEN:
                colour = (data[i], data[i + 1], data[i + 2])
                if colour not in known:
                    known[colour] = bytes((*change(colour), 255))
                made.data[i:i + 4] = known[colour]
    return out


def paint(channel, level):
    """How a sheet says "this colour, this dark"."""
    return [(level, level, level), (level, 0, 0), (0, 0, level), (0, level, 0)][channel]


def _light(colour):
    return .299 * colour[0] + .587 * colour[1] + .114 * colour[2]


def _keep(colour):
    """A colour that stays as it's drawn: a hair's breadth away when it means one of the part's own."""
    r, g, b = colour
    if len(vesselset.meaning_of(r, g, b)) == 3:
        return colour
    if r == g == b:
        return (r, g, b - 1) if r else (1, 1, 0)
    r, g, b = max(1, r), max(1, g), max(1, b)
    return (r, g, b) if not r == g == b else (1, 1, 0)


def _family(colour):
    """What a colour is like: (its hue, 0 to 1, or None for a grey, how strong)."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in colour))
    return (None if s < .12 or v < .1 else h), s


FACE_ORDER = (2, 3, 1)                     # a face off a sheet has colours of its own, not the skin's


def changeable(canvases, order=(0, 1, 2, 3)):
    """Find up to four colours in a drawing, each with its shades: (the drawings as sheets have them, [four
    colours, None where there are fewer]). Outlines, and what doesn't fit in four, stay as drawn. order: which
    of the part's colours the most seen one becomes, and the next..."""
    count = _pixels(canvases.values())
    inked = {c: n for c, n in count.items() if max(c) >= DARK}
    if sum(inked.values()) * 4 < sum(count.values()):              # (nearly all dark: that's its colour, then)
        inked = {c: n for c, n in count.items() if any(v >= DARK // 3 for v in c)}
    families = []                                                  # [[hue, {colour: how many}]]
    for colour in sorted(inked, key=lambda c: (-inked[c], c)):
        hue, _strong = _family(colour)
        for one in families:
            apart: float = 0.0 if hue is None or one[0] is None else abs(hue - one[0])
            if (hue is None) == (one[0] is None) and (apart <= .055 or 1 - apart <= .055):
                one[1][colour] = inked[colour]
                break
        else:
            families.append([hue, {colour: inked[colour]}])
    families.sort(key=lambda each: -sum(each[1].values()))
    colours, change = [None] * 4, {}
    for channel, (_hue, members) in zip(order, families):
        middle = max(members, key=lambda c: (members[c], c))
        colours[channel] = "#%02x%02x%02x" % middle
        shades = [(level, shade(middle, level)) for level in range(40, 256)]
        for colour in members:
            level = MIDDLE if colour == middle else min(
                shades, key=lambda s: sum((a - b) ** 2 for a, b in zip(s[1], colour)) + 2 * (_light(s[1]) - _light(colour)) ** 2)[0]
            change[colour] = paint(channel, level)
    return repaint(canvases, lambda c: change.get(c) or _keep(c)), colours


def as_drawn(canvases, colours):
    """The drawings in the colours they have now, for good."""
    return repaint(canvases, lambda c: _keep(_shown(c, colours)))


def _shown(colour, colours):
    about = vesselset.meaning_of(*colour)
    if len(about) == 3:
        return colour
    base = (colours or [None] * 4)[about[0]]
    return shade(rgb(base), about[1]) if base else colour


def in_colour(canvas, colours):
    """A sheet's frame in real colours."""
    return repaint({0: canvas}, lambda c: _shown(c, colours))[0]


def palette(colours):
    """What the sprite maker offers for a part drawn in these four colours (none missing): each one's shades,
    dark to light, then the outline and white."""
    out = []
    for colour in colours:
        out += ["#%02x%02x%02x" % shade(rgb(colour), level) for level in sorted(SHADES)]
    return list(dict.fromkeys(out + ["#%02x%02x%02x" % OUTLINE, "#fffffe"]))


def from_colour(canvases, colours, before=()):
    """Drawings from the sprite maker back as sheets have them: a shade of one of the four colours is that
    colour, anything else stays. before: the frames as they were, whose own shades are known too."""
    known = {}
    levels = [set(SHADES) for _ in range(4)]
    for r, g, b in _pixels(before):
        about = vesselset.meaning_of(r, g, b)
        if len(about) == 2:
            levels[about[0]].add(about[1])
    for channel in (3, 2, 1, 0):                      # (the first colour wins when two are the same)
        if colours[channel]:
            for level in sorted(levels[channel], key=lambda v: v in SHADES):
                known[shade(rgb(colours[channel]), level)] = paint(channel, level)
    return repaint(canvases, lambda c: known.get(c) or _keep(c))
