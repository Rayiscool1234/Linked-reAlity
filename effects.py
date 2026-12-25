"""(19d) Effects: the game's built-in sparkles, dust puffs and smoke, and the little motions
battles use (white flashes, shakes, bouncing numbers, afterimages).

A spot effect is worked out from the time alone, so the same time always looks the same:
scrubbing a pattern or a transition back and forth shows exactly what plays, and everyone
online sees the same thing.

    effects.draw(surface, "sparkles", x, y, t)                one burst, t seconds in
    effects.draw(surface, "smoke", x, y, t, loop=True)        never ends (a room's chimney)
    effects.draw(surface, "dust", x, y, t, scale=3, alpha=0.5, seed=7)
    effects.done("dust", t)                                   a burst is over
    effects.LENGTH["sparkles"]                                how long a burst lasts

scale is how big a pixel is: 1 in a room (which the game zooms 3x), 3 on the screen
(battles, patterns, transitions). seed makes copies of the same effect differ (a room's
effects each have their own).

The battle helpers:
    white(image)                  a copy of a picture, white all over (its see-through
                                  parts stay see-through): blit it over the picture to flash it
    shake(t, length, strength)    how far to move something being shaken, t seconds in
                                  (side to side; shake2 also moves up and down)
    Number("12", colour, x, y)    a damage number that pops out, bounces once and fades:
                                  number.draw(surface, font, now); number.over(now)
    afterimages(surface, image, spots)   fading copies of a picture where it just was
"""
import math
from typing import Any

import pygame

NAMES = {"sparkles": "Sparkles", "dust": "Dust puff", "smoke": "Smoke"}
EFFECTS = tuple(NAMES)
HELP = {"sparkles": "A few twinkling stars (a save point, something magic).",
        "dust": "A puff of dust kicked up (landing, a step, something hitting the ground).",
        "smoke": "Grey smoke rising and spreading (a chimney, something burning out)."}
SCREEN = 3            # the scale for effects drawn on the screen (a room's pixels are 3x)
MAX_PARTICLES = 40

# --- Spot effects ---

# Each effect: how many particles a burst has, how often a looping one makes another, how
# long one lives, and how it's drawn.
_KIND = {
    "sparkles": {"burst": 6, "every": 0.18, "life": 0.7, "spread": 0.3},
    "dust": {"burst": 10, "every": 0.1, "life": 0.5, "spread": 0.06},
    "smoke": {"burst": 6, "every": 0.25, "life": 1.3, "spread": 0.3},
}
LENGTH = {kind: round(spec["spread"] + spec["life"], 3) for kind, spec in _KIND.items()}   # seconds a burst lasts
SPARKLE = ((255, 255, 255), (255, 240, 140), (255, 255, 200))
DUST = ((205, 190, 160), (170, 155, 130), (225, 215, 190))
SMOKE = ((150, 150, 150), (120, 120, 125), (180, 180, 180))
_cache = {}


def _hash(*values):
    """A number in 0..1 that's always the same for the same values (no random state)."""
    n = 2166136261
    for value in values:
        n = ((n ^ (int(value) & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
    n ^= n >> 13
    n = (n * 1274126177) & 0xFFFFFFFF
    return (n ^ (n >> 16)) / 0xFFFFFFFF


def done(kind, t):
    """Is a burst of this effect over, t seconds in?"""
    return t >= LENGTH.get(kind, 1.0)


def particles(kind, t, loop=False, seed=0):
    """[(i, age 0..1, r1, r2, r3)] for the particles alive t seconds in: i counts them, the r's
    are fixed random numbers of each. A burst's are born over its first moments; a loop's,
    one every so often, forever."""
    spec: Any = _KIND.get(kind)
    if spec is None or t < 0:
        return []
    life = spec["life"]
    out = []
    if loop:
        every = spec["every"]
        last = int(t // every)
        first = max(0, int((t - life) // every))
        for i in range(first, last + 1):
            born = i * every + _hash(seed, i, 9) * every * 0.5
            age = (t - born) / life
            if 0 <= age < 1:
                out.append((i, age, _hash(seed, i, 1), _hash(seed, i, 2), _hash(seed, i, 3)))
        return out[-MAX_PARTICLES:]
    for i in range(spec["burst"]):
        born = _hash(seed, i, 9) * spec["spread"]
        age = (t - born) / life
        if 0 <= age < 1:
            out.append((i, age, _hash(seed, i, 1), _hash(seed, i, 2), _hash(seed, i, 3)))
    return out


def draw(surface, kind, x, y, t, loop=False, scale=SCREEN, alpha=1.0, seed=0):
    """Draw an effect at (x, y), t seconds after it started."""
    if alpha <= 0:
        return
    scale = max(0.25, float(scale))
    for i, age, r1, r2, r3 in particles(kind, t, loop, seed):
        if kind == "sparkles":
            _sparkle(surface, x, y, age, r1, r2, r3, scale, alpha)
        elif kind == "dust":
            _dust(surface, x, y, age, r1, r2, r3, scale, alpha)
        elif kind == "smoke":
            _smoke(surface, x, y, age, r1, r2, r3, scale, alpha)


def _blit(surface, image, x, y, alpha):
    if alpha < 1:
        image.set_alpha(max(0, min(255, round(255 * alpha))))
    else:
        image.set_alpha(None)
    surface.blit(image, (round(x - image.get_width() / 2), round(y - image.get_height() / 2)))


def _sparkle(surface, x, y, age, r1, r2, r3, scale, alpha):
    # A four-pointed star that grows, twinkles and shrinks, spread around the spot, drifting up
    angle, dist = r1 * 2 * math.pi, 3 + r2 * 9
    px = x + math.cos(angle) * dist * scale
    py = y + math.sin(angle) * dist * scale * 0.7 - age * 6 * scale
    size = math.sin(age * math.pi)            # 0 -> 1 -> 0
    arm = max(1, round((1 + 2 * r3) * size))
    colour = SPARKLE[int(r3 * len(SPARKLE)) % len(SPARKLE)]
    image = _star(arm, colour, scale)
    _blit(surface, image, px, py, alpha * min(1.0, size * 1.6))


def _star(arm, colour, scale):
    key = ("star", arm, colour, scale)
    if key not in _cache:
        px: Any = max(1, round(scale))
        n = arm * 2 + 1
        image = pygame.Surface((n * px, n * px), pygame.SRCALPHA)
        image.fill((0, 0, 0, 0))
        k: Any
        for k in range(n):
            image.fill(colour, (k * px, arm * px, px, px))
            image.fill(colour, (arm * px, k * px, px, px))
        _cache[key] = image
    return _cache[key]


def _dust(surface, x, y, age, r1, r2, r3, scale, alpha):
    # Little round puffs thrown out sideways along the ground, rising a bit, growing, slowing and fading
    side = -1 if r1 < 0.5 else 1
    reach = 5 + r2 * 12
    travel = reach * (1 - (1 - age) ** 2)
    px = x + side * (1 + travel) * scale
    py = y - (math.sin(age * math.pi) * (1 + r3 * 3) + age * 2) * scale
    radius = 1 + round(age * 1.4 + r3 * 0.6)
    colour = DUST[int(r2 * len(DUST)) % len(DUST)]
    _blit(surface, _puff(radius, colour, scale), px, py, alpha * (1 - age) ** 0.7)


def _square(size, colour, scale):
    key = ("square", size, colour, scale)
    if key not in _cache:
        px = max(1, round(scale))
        image = pygame.Surface((size * px, size * px), pygame.SRCALPHA)
        image.fill(colour)
        _cache[key] = image
    return _cache[key]


def _smoke(surface, x, y, age, r1, r2, r3, scale, alpha):
    # Puffs that rise, drift, grow and fade
    px = x + (r1 - 0.5) * 6 * scale + math.sin(age * 3 + r2 * 6) * 2 * scale
    py = y - age * (12 + r2 * 8) * scale
    radius = max(1, round((2 + age * 4 + r3 * 2)))
    colour = SMOKE[int(r3 * len(SMOKE)) % len(SMOKE)]
    _blit(surface, _puff(radius, colour, scale), px, py, alpha * 0.8 * (1 - age) * min(1.0, age * 6))


def _puff(radius, colour, scale):
    key = ("puff", radius, colour, scale)
    if key not in _cache:
        px: Any = max(1, round(scale))
        n = radius * 2 + 1
        image = pygame.Surface((n * px, n * px), pygame.SRCALPHA)
        image.fill((0, 0, 0, 0))
        row: Any
        for row in range(n):   # (a blocky circle, in the game's pixels)
            dy = row - radius
            half: Any = int(math.sqrt(max(0, radius * radius - dy * dy)) + 0.4)
            image.fill(colour, ((radius - half) * px, row * px, (half * 2 + 1) * px, px))
        _cache[key] = image
    return _cache[key]


# --- Battle motion ---

def white(image):
    """A copy of `image`, white all over: blit it (set_alpha for how much) to flash it."""
    out = image.copy()
    out.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
    return out


GENTLE_STRENGTH, GENTLE_TIME, GENTLE_FLASH = 2, 0.15, 0.35   # (19e) Settings > Animations off


def gentle_shake(strength, seconds):
    """(19e) A shake as it's played: with Settings > Animations off, a short gentle nudge."""
    import ui
    if ui.ANIMATIONS:
        return strength, seconds
    return min(strength, GENTLE_STRENGTH), min(seconds, GENTLE_TIME)


def flash_alpha(alpha):
    """(19e) How solid a flash starts: with Animations off, a soft one."""
    import ui
    return alpha if ui.ANIMATIONS else round(alpha * GENTLE_FLASH)


def shake(t, length, strength, speed=38.0, phase=0.0):
    """Side to side: how many pixels across, t seconds into a shake of that length (it dies
    down to nothing)."""
    if t < 0 or t >= length or length <= 0:
        return 0
    return round(math.sin(t * speed * 2 * math.pi / 3 + phase) * strength * (1 - t / length))


def shake2(t, length, strength):
    """Every way: (across, down) pixels, t seconds into a shake."""
    return shake(t, length, strength), shake(t, length, strength * 0.7, speed=31.0, phase=1.3)


class Number:
    """A number that pops out of something, lands, bounces once and fades away."""
    RISE, FALL = 0.14, 0.2          # up, then down onto where it rests
    BOUNCE = 0.18                   # one small bounce
    HOLD, FADE = 0.45, 0.35         # resting, then fading out
    HEIGHT, LIFT, DRIFT = 34, 22, 26

    def __init__(self, text, colour, x, y, born, drift=1):
        self.text, self.colour = str(text), colour
        self.x, self.y = x, y
        self.born = born
        self.drift = drift

    @property
    def length(self):
        return self.RISE + self.FALL + self.BOUNCE + self.HOLD + self.FADE

    def over(self, now):
        return now - self.born >= self.length

    def spot(self, now):
        """(x, y, alpha 0..1) now."""
        t = now - self.born
        rest = self.y - self.LIFT
        if t < self.RISE:
            k = t / self.RISE
            y = self.y - self.HEIGHT * (1 - (1 - k) ** 2)
        elif t < self.RISE + self.FALL:
            k = (t - self.RISE) / self.FALL
            y = self.y - self.HEIGHT + (self.HEIGHT - self.LIFT) * k * k
        elif t < self.RISE + self.FALL + self.BOUNCE:
            k = (t - self.RISE - self.FALL) / self.BOUNCE
            y = rest - 8 * 4 * k * (1 - k)
        else:
            y = rest
        moving = min(1.0, t / (self.RISE + self.FALL))
        x = self.x + self.drift * self.DRIFT * (1 - (1 - moving) ** 2)
        fade_from = self.length - self.FADE
        alpha = 1.0 if t < fade_from else max(0.0, 1 - (t - fade_from) / self.FADE)
        return x, y, alpha

    def draw(self, surface, font, now):
        x, y, alpha = self.spot(now)
        if alpha <= 0:
            return
        label = font.render(self.text, True, self.colour)
        shadow = font.render(self.text, True, (0, 0, 0))
        if alpha < 1:
            label.set_alpha(round(255 * alpha))
            shadow.set_alpha(round(255 * alpha))
        rect = label.get_rect(center=(round(x), round(y)))
        surface.blit(shadow, rect.move(2, 2))
        surface.blit(label, rect)


def afterimages(surface, image, spots, strength=0.45):
    """Fading copies of `image` at each (x, y) top-left in spots, the newest first."""
    for k, (x, y) in enumerate(spots):
        alpha = strength * (1 - k / max(1, len(spots)))
        if alpha <= 0:
            continue
        ghost = image.copy()
        ghost.set_alpha(round(255 * alpha))
        surface.blit(ghost, (round(x), round(y)))
