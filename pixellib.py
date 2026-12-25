"""(18b) The sprite maker's pictures, without pygame: a Canvas of RGBA pixels and what the
drawing tools do to it, colours and palettes, saved pens, and the packing drafts use.

    canvas = Canvas(20, 38)                         # see-through
    stamp(canvas, 4, 5, (255, 0, 0, 255), 3, "round", mirror="x")
    draw_line(canvas, (0, 0), (10, 4), colour, 1, "square")
    draw_rect(canvas, (2, 2), (8, 9), colour, 1, "square", filled=False)
    flood(canvas, 5, 5, colour)                     # the patch of the same colour
    part = canvas.region(2, 2, 4, 4); canvas.paste(part, 6, 6)
    text = pack(canvas); same = unpack(20, 38, text)

Colours are (r, g, b, a) tuples; CLEAR (alpha 0) is see-through, and every see-through
pixel counts as the same colour. Mirror: None, "x" (left and right), "y" (top and bottom)
or "xy" (all four), about the middle of the canvas.
"""
import base64
import colorsys
import re
import zlib
from typing import Any

MAX_SIDE = 128           # pixels a side (agreed: frames up to 128 x 128)
MAX_PEN = 32
MAX_PENS = 8             # saved pens
MAX_PALETTE = 32
SHAPES = ("square", "round")
MIRRORS = (None, "x", "y", "xy")
CLEAR = (0, 0, 0, 0)
DEFAULT_PALETTE = ("#000000", "#ffffff", "#5a5a5a", "#a8a8a8", "#e83b3b", "#f5a623", "#ffe14d", "#4caf50",
                   "#2b8c5f", "#3fa7ff", "#2b45d4", "#7b3fbf", "#ff7fd0", "#f2c79f", "#a0663c", "#5c3a21")
_HEX = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})")


class Canvas:
    """A picture: w x h pixels, 4 bytes each (RGBA), rows top first."""
    __slots__ = ("w", "h", "data")

    def __init__(self, w, h, data=None):
        self.w, self.h = int(w), int(h)
        size = self.w * self.h * 4
        if data is None:
            self.data = bytearray(size)
        else:
            if len(data) != size:
                raise ValueError(f"{len(data)} bytes for {w}x{h}")
            self.data = bytearray(data)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Canvas) and (self.w, self.h) == (other.w, other.h) and self.data == other.data

    def copy(self):
        return Canvas(self.w, self.h, self.data)

    def inside(self, x, y):
        return 0 <= x < self.w and 0 <= y < self.h

    def get(self, x, y):
        i = (y * self.w + x) * 4
        return tuple(self.data[i:i + 4])

    def set(self, x, y, colour):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 4
            self.data[i:i + 4] = bytes(colour if colour[3] else CLEAR)

    def is_empty(self):
        return not any(self.data[3::4])

    def clear(self):
        self.data[:] = bytes(len(self.data))

    def region(self, x: Any, y, w, h):
        """A copy of part of it (what's outside is see-through)."""
        out = Canvas(w, h)
        for row in range(h):
            sy = y + row
            if not 0 <= sy < self.h:
                continue
            x0: Any
            x0, x1 = max(x, 0), min(x + w, self.w)
            if x1 <= x0:
                continue
            src = (sy * self.w + x0) * 4
            dst = (row * w + (x0 - x)) * 4
            out.data[dst:dst + (x1 - x0) * 4] = self.data[src:src + (x1 - x0) * 4]
        return out

    def paste(self, src, x: Any, y, over=False):
        """src's pixels at (x, y). over: its see-through pixels leave these as they are."""
        for row in range(src.h):
            ty = y + row
            if not 0 <= ty < self.h:
                continue
            x0: Any
            x0, x1 = max(x, 0), min(x + src.w, self.w)
            if x1 <= x0:
                continue
            s = (row * src.w + (x0 - x)) * 4
            d = (ty * self.w + x0) * 4
            if not over:
                self.data[d:d + (x1 - x0) * 4] = src.data[s:s + (x1 - x0) * 4]
                continue
            for k in range(x1 - x0):
                if src.data[s + k * 4 + 3]:
                    self.data[d + k * 4:d + k * 4 + 4] = src.data[s + k * 4:s + k * 4 + 4]

    def clear_rect(self, x, y, w, h):
        self.paste(Canvas(w, h), x, y)

    def flipped(self, horizontal=True):
        out = Canvas(self.w, self.h)
        for y in range(self.h):
            for x in range(self.w):
                tx, ty = (self.w - 1 - x, y) if horizontal else (x, self.h - 1 - y)
                i, j = (y * self.w + x) * 4, (ty * self.w + tx) * 4
                out.data[j:j + 4] = self.data[i:i + 4]
        return out

    def halved(self):
        """Every other pixel (art drawn at 2x, shown at its own size)."""
        out = Canvas(max(1, self.w // 2), max(1, self.h // 2))
        for y in range(out.h):
            for x in range(out.w):
                out.set(x, y, self.get(x * 2, y * 2))
        return out

    def doubled(self):
        out = Canvas(self.w * 2, self.h * 2)
        for y in range(self.h):
            row = bytearray()
            for x in range(self.w):
                i = (y * self.w + x) * 4
                row += self.data[i:i + 4] * 2
            for k in (0, 1):
                d = ((y * 2 + k) * out.w) * 4
                out.data[d:d + len(row)] = row
        return out


def from_rgba(raw, width, rect):
    """A Canvas from part of a picture's RGBA bytes (width: the picture's): rect (x, y, w, h)."""
    x, y, w, h = rect
    out = Canvas(w, h)
    for row in range(h):
        s = ((y + row) * width + x) * 4
        out.data[row * w * 4:(row + 1) * w * 4] = raw[s:s + w * 4]
    return out


def into_rgba(raw, width, canvas, x: Any, y):
    """Write a Canvas into a picture's RGBA bytes (a bytearray) at (x, y)."""
    height = len(raw) // (width * 4)
    for row in range(canvas.h):
        ty = y + row
        if not 0 <= ty < height:
            continue
        x1: Any
        x0: Any
        x0, x1 = max(x, 0), min(x + canvas.w, width)
        if x1 <= x0:
            continue
        s = (row * canvas.w + (x0 - x)) * 4
        d = (ty * width + x0) * 4
        raw[d:d + (x1 - x0) * 4] = canvas.data[s:s + (x1 - x0) * 4]


# --- Pens and the tools ---

def pen_offsets(size, shape):
    """The pixels a pen covers, around the one under the mouse."""
    size = max(1, min(MAX_PEN, int(size)))
    centre = (size - 1) / 2
    reach = (size / 2 - 0.25) ** 2
    out = []
    for j in range(size):
        for i in range(size):
            if shape == "round" and size > 2 and (i - centre) ** 2 + (j - centre) ** 2 > reach:
                continue
            out.append((i - size // 2, j - size // 2))
    return out


def mirrored(canvas, x, y, mirror):
    """(x, y) and where the mirror puts it too."""
    points = [(x, y)]
    if mirror in ("x", "xy"):
        points.append((canvas.w - 1 - x, y))
    if mirror in ("y", "xy"):
        points += [(px, canvas.h - 1 - py) for px, py in list(points)]
    return list(dict.fromkeys(points))


def stamp(canvas, x, y, colour, size=1, shape="square", mirror=None):
    for px, py in mirrored(canvas, x, y, mirror):
        for dx, dy in pen_offsets(size, shape):
            canvas.set(px + dx, py + dy, colour)


def line_points(a, b):
    """Every pixel from a to b (Bresenham)."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    out = []
    while True:
        out.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return out
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def draw_line(canvas, a, b, colour, size=1, shape="square", mirror=None):
    for x, y in line_points(a, b):
        stamp(canvas, x, y, colour, size, shape, mirror)


def rect_points(a, b, filled=False):
    x0: int
    x1: int
    x0, x1 = sorted((a[0], b[0]))
    y0: int
    y1: int
    y0, y1 = sorted((a[1], b[1]))
    if filled:
        return [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
    out = [(x, y) for x in range(x0, x1 + 1) for y in (y0, y1)]
    out += [(x, y) for y in range(y0 + 1, y1) for x in (x0, x1)]
    return list(dict.fromkeys(out))


def draw_rect(canvas, a, b, colour, size=1, shape="square", filled=False, mirror=None):
    for x, y in rect_points(a, b, filled):
        if filled:
            for px, py in mirrored(canvas, x, y, mirror):
                canvas.set(px, py, colour)
        else:
            stamp(canvas, x, y, colour, size, shape, mirror)


def _same(a, b):
    return a == b or (a[3] == 0 and b[3] == 0)


def flood(canvas, x, y, colour, mirror=None):
    """Fill the patch of the same colour as (x, y) (touching sides, not corners)."""
    for px, py in mirrored(canvas, x, y, mirror):
        if not canvas.inside(px, py):
            continue
        target = canvas.get(px, py)
        if _same(target, colour if colour[3] else CLEAR):
            continue
        w, h = canvas.w, canvas.h
        seen = bytearray(w * h)
        stack = [(px, py)]
        while stack:
            cx, cy = stack.pop()
            k = cy * w + cx
            if seen[k]:
                continue
            seen[k] = 1
            if not _same(canvas.get(cx, cy), target):
                continue
            canvas.set(cx, cy, colour)
            if cx > 0:
                stack.append((cx - 1, cy))
            if cx < w - 1:
                stack.append((cx + 1, cy))
            if cy > 0:
                stack.append((cx, cy - 1))
            if cy < h - 1:
                stack.append((cx, cy + 1))


# --- Colours, palettes and saved pens ---

def to_hex(colour):
    return "#%02x%02x%02x" % tuple(colour[:3])


def from_hex(text):
    """(r, g, b, 255), or None if it isn't a colour like #ff8800 or #f80."""
    found = _HEX.fullmatch(str(text).strip())
    if not found:
        return None
    digits = found.group(1)
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def to_hsv(colour):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in colour[:3]))
    return h, s, v


def from_hsv(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(min(max(h, 0.0), 1.0), min(max(s, 0.0), 1.0), min(max(v, 0.0), 1.0))
    return round(r * 255), round(g * 255), round(b * 255), 255


def clean_palette(raw):
    """A palette as a list of "#rrggbb" (one of each, at most MAX_PALETTE), or the default
    when there's none."""
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    if not isinstance(raw, (list, tuple)):
        return list(DEFAULT_PALETTE)
    out = []
    for item in raw:
        colour = from_hex(item) if isinstance(item, str) else None
        if colour is not None and to_hex(colour) not in out:
            out.append(to_hex(colour))
        if len(out) >= MAX_PALETTE:
            break
    return out or list(DEFAULT_PALETTE)


def clean_pens(raw):
    """Saved pens as [[size, shape], ...]: at most MAX_PENS, one of each."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not (isinstance(item, (list, tuple)) and len(item) == 2):
            continue
        size, shape = item
        if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_PEN or shape not in SHAPES:
            continue
        if [size, shape] not in out:
            out.append([size, shape])
        if len(out) >= MAX_PENS:
            break
    return out


# --- Drafts ---

def pack(canvas):
    return base64.b64encode(zlib.compress(bytes(canvas.data))).decode("ascii")


def unpack(w, h, text):
    """A Canvas from pack(); raises ValueError if it isn't one."""
    try:
        unzip = zlib.decompressobj()
        raw = unzip.decompress(base64.b64decode(text.encode("ascii"), validate=True), w * h * 4 + 1)
    except (zlib.error, ValueError, AttributeError) as err:
        raise ValueError(f"not a packed picture ({err})") from None
    if unzip.unconsumed_tail or len(raw) != w * h * 4:
        raise ValueError("not a packed picture of that size")
    return Canvas(w, h, raw)
