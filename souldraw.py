"""(19a) Drawing the SOUL and what's new in the bullet box, the same way everywhere (battles,
co-op, battles between players, the enemy and pattern editors, the SOUL picker).

    draw_soul(surface, x, y, fill, outline=None, flip=False)   x, y: its middle
    draw_under(surface, wave)        magenta's lines, platforms and switches (under bullets)
    draw_bullet(surface, bullet, image=None)
    draw_over(surface, wave, fill)   yellow's shots, the SOUL (blinking when hit), green's shield
    draw_hint(surface, font, wave, elapsed)   the line above the box when a state begins

The fill is the player's own colour; the outline is the state the attack put the SOUL in
(red while it's free). A red outline round a red SOUL isn't drawn: it looks as it always did.
"""
import math

import pygame

import soulstates
from bullets import PLATFORM_THICK, SHIELD_DIST, SHOT_R, SWITCH_R
from textbox import HEART

GREY = (130, 130, 130)
LINE = (150, 60, 160)
WHITE = (255, 255, 255)
SIZE = 3            # each of the heart's 5 x 5 cells, in pixels
RING = 2            # the outline's thickness

_shapes = {}


def _shape(flip):
    """(the heart's pixels, its outline's pixels) from its top-left, 15 x 15 (+ the ring)."""
    if flip not in _shapes:
        rows = list(reversed(HEART)) if flip else list(HEART)
        inside = {(c * SIZE + i, r * SIZE + j) for r, row in enumerate(rows) for c, cell in enumerate(row)
                  if cell == "X" for i in range(SIZE) for j in range(SIZE)}
        ring = {(x + dx, y + dy) for x, y in inside for dx in range(-RING, RING + 1) for dy in range(-RING, RING + 1)}
        _shapes[flip] = (sorted(inside), sorted(ring - inside))
    return _shapes[flip]


def draw_soul(surface, x, y, fill="red", outline=None, flip=False, size=1.0):
    """The SOUL with its middle at (x, y). fill: a colour (a soulstates name, "#rrggbb" or an
    RGB tuple); outline: the state's colour name, or None for none. size: next to usual (19f.2)."""
    if size != 1.0:
        whole = pygame.Surface((21, 21), pygame.SRCALPHA)
        draw_soul(whole, 10, 10, fill, outline, flip)
        side = max(7, round(21 * size))
        surface.blit(pygame.transform.scale(whole, (side, side)), (round(x) - side // 2, round(y) - side // 2))
        return
    fill_rgb = fill if isinstance(fill, tuple) else soulstates.rgb(fill)
    inside, ring = _shape(flip)
    left, top = round(x) - 7, round(y) - 7
    if outline is not None:
        ring_rgb = soulstates.rgb(outline)
        if ring_rgb != fill_rgb:
            for px, py in ring:
                surface.fill(ring_rgb, (left + px, top + py, 1, 1))
    for row in range(5):   # (cell by cell: far fewer fills than pixel by pixel)
        pattern = HEART[4 - row] if flip else HEART[row]
        for col, cell in enumerate(pattern):
            if cell == "X":
                surface.fill(fill_rgb, (left + col * SIZE, top + row * SIZE, SIZE, SIZE))


def platform_rect(wave, p):
    vertical = wave.direction in ("down", "up")
    w, h = (p.w, PLATFORM_THICK) if vertical else (PLATFORM_THICK, p.w)
    return pygame.Rect(round(p.x - w / 2), round(p.y - h / 2), round(w), round(h))


def draw_under(surface, wave):
    left, top, width, height = wave.box
    across = wave.direction in ("down", "up")
    for at in wave.lines:
        if across:
            pygame.draw.line(surface, LINE, (left, round(at)), (left + width - 1, round(at)))
        else:
            pygame.draw.line(surface, LINE, (round(at), top), (round(at), top + height - 1))
    box = pygame.Rect(left, top, width, height)
    for p in wave.platforms:
        whole = platform_rect(wave, p)
        rect = whole.clip(box)   # (only what's inside the box shows, as with bullets)
        if rect.width <= 0 or rect.height <= 0:
            continue
        colour = soulstates.COLOURS.get(p.kind, WHITE)
        if wave.is_solid(p):
            surface.fill(colour, rect)
        else:   # a yellow one that's off, or one falling: just its outline
            pygame.draw.rect(surface, colour, rect, width=1)
    for w in wave.switches:
        x: int = round(w.x)
        y: int = round(w.y)
        rect = pygame.Rect(x - SWITCH_R, y - SWITCH_R, 2 * SWITCH_R, 2 * SWITCH_R)
        if not box.contains(rect):
            continue
        pygame.draw.rect(surface, soulstates.COLOURS["yellow"] if wave.flag else GREY, rect, width=3)
        surface.fill(soulstates.COLOURS["yellow"] if wave.flag else GREY, rect.inflate(-10, -10))


def draw_bullet(surface, b, image=None):
    x, y = round(b.x), round(b.y)
    if image is not None:
        surface.blit(image, image.get_rect(center=(x, y)))
    elif getattr(b, "shape", "ball") == "arrow":
        r = max(4, round(b.r * 1.6))
        ax, ay = b.dx, b.dy
        tip = (x + ax * r, y + ay * r)
        back = (x - ax * r, y - ay * r)
        side = (-ay * r * 0.6, ax * r * 0.6)
        pygame.draw.line(surface, b.color, back, tip, max(2, round(b.r / 2)))
        pygame.draw.polygon(surface, b.color, [tip, (x + side[0], y + side[1]), (x - side[0], y - side[1])])
    else:
        pygame.draw.circle(surface, b.color, (x, y), round(b.r))
    if getattr(b, "hp", 0) > 0:   # bullets that break: a dark middle
        pygame.draw.circle(surface, (0, 0, 0), (x, y), max(1, round(b.r / 2)))


def draw_over(surface, wave, fill="red", soul=True, flip=False):
    """flip: a monster's SOUL, upside down (19f.1); a yellow state turns it the way it shoots."""
    for shot in wave.shots:
        surface.fill(soulstates.COLOURS["yellow"], (round(shot[0]) - SHOT_R + 1, round(shot[1]) - 6, 2 * SHOT_R - 2, 12)
                     if abs(shot[3]) else (round(shot[0]) - 6, round(shot[1]) - SHOT_R + 1, 12, 2 * SHOT_R - 2))
    s = wave.soul
    if wave.state == "green":
        angle = {"up": -90, "down": 90, "left": 180, "right": 0}[s.facing]
        cx = s.x + math.cos(math.radians(angle)) * SHIELD_DIST
        cy = s.y + math.sin(math.radians(angle)) * SHIELD_DIST
        px, py = -math.sin(math.radians(angle)) * 13, math.cos(math.radians(angle)) * 13
        pygame.draw.line(surface, soulstates.COLOURS["green"], (cx - px, cy - py), (cx + px, cy + py), 4)
    if soul and (s.invincible <= 0 or int(s.invincible * 12) % 2 == 0):
        draw_soul(surface, s.x, s.y, fill, outline=wave.state, flip=soul_flip(wave, flip), size=s.size)


def soul_flip(wave, monster=False):
    """Whether the SOUL is drawn upside down in this attack."""
    return wave.direction == "down" if wave.state == "yellow" else monster


def draw_hint(surface, font, wave, elapsed):
    """The line above the box for the first seconds of a state (Settings can turn it off)."""
    if not soulstates.SHOW_HINTS or not wave.hint or elapsed > soulstates.HINT_TIME:
        return
    left, top, width, _height = wave.box
    colour = soulstates.COLOURS.get(wave.state, WHITE)
    colour = tuple(round(c + (255 - c) * 0.45) for c in colour)   # (lighter: easy to read on any background)
    image = font.render(wave.hint, True, colour)
    if elapsed > soulstates.HINT_TIME - 0.5:
        image.set_alpha(round(255 * (soulstates.HINT_TIME - elapsed) / 0.5))
    surface.blit(image, image.get_rect(midbottom=(left + width // 2, top - 10)))
