"""(19b) Tweens: a number that moves from A to B over some time, along a curve.

    ease("out", 0.5)                          0.875: how far along a curve is, at 0..1 of the way
    lerp(10, 20, 0.5)                         15.0
    lerp_colour((0, 0, 0), (255, 255, 255), 0.5)

    tweens = Tweens()
    tweens.to(menu, "y", 120, time=0.3, curve="back")        menu.y glides to 120
    tweens.to(bar, "shown", 42, time=0.5, curve="out", then=done, delay=0.1)
    every frame: tweens.update(dt)            (then() runs once it arrives)
    tweens.busy(menu)                         is anything still moving it?
    tweens.cancel(menu)                       stop (where it is now); cancel(menu, "y") for one

The curves (CURVES), which give a move its feel:
    linear    steady, the same speed all the way
    in        starts slow, ends fast
    out       starts fast, settles at the end (most things that arrive)
    in_out    slow at both ends (camera pans, walking in cutscenes)
    back      goes a little past the end and settles back (things popping in)
    bounce    bounces against the end, like a dropped ball
    elastic   wobbles around the end like a spring, then settles
    steps     jumps in a few even hops instead of gliding (pixel art, blinking);
              ease("steps", t, steps=3) for 3 hops (STEPS by default)

Nothing here draws or needs pygame, so it's used by transitions.py, the battle screen
and (19d) effects alike.
"""
import math

CURVES = ("linear", "in", "out", "in_out", "back", "bounce", "elastic", "steps")
NAMES = {"linear": "Linear", "in": "Ease in", "out": "Ease out", "in_out": "Ease in-out", "back": "Back",
         "bounce": "Bounce", "elastic": "Elastic", "steps": "Steps"}
STEPS = 4
MAX_STEPS = 64
_BACK = 1.70158


def ease(curve, t, steps=STEPS):
    """How far along (usually 0..1; back and elastic go a little past 1 on the way) a move
    on `curve` is when t (0..1) of its time has passed. An unknown curve is linear."""
    t = 0.0 if t <= 0 else 1.0 if t >= 1 else float(t)
    if curve == "in":
        return t * t * t
    if curve == "out":
        u = 1 - t
        return 1 - u * u * u
    if curve == "in_out":
        return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2
    if curve == "back":
        u = t - 1
        return 1 + (_BACK + 1) * u * u * u + _BACK * u * u
    if curve == "bounce":
        return _bounce(t)
    if curve == "elastic":
        if t in (0.0, 1.0):
            return t
        return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi / 3)) + 1
    if curve == "steps":
        n = max(1, min(MAX_STEPS, int(steps)))
        return math.floor(t * n + 1e-9) / n if t < 1 else 1.0
    return t


def _bounce(t):
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_colour(a, b, t):
    """Between two (r, g, b) colours; each part kept to 0..255."""
    return tuple(max(0, min(255, round(lerp(x, y, t)))) for x, y in zip(a, b))


class _Move:
    __slots__ = ("target", "attr", "start", "end", "time", "curve", "then", "delay", "elapsed", "steps")

    def __init__(self, target, attr, end, time, curve, then, delay, steps):
        self.target, self.attr, self.end = target, attr, end
        self.start = None              # read when it starts moving (after any delay)
        self.time, self.curve, self.then = max(0.0, float(time)), curve, then
        self.delay, self.elapsed, self.steps = max(0.0, float(delay)), 0.0, steps


class Tweens:
    """Moves numbers (attributes, or keys of a dict) over time. One move per (thing, name):
    a new one replaces the old one, starting from wherever it has got to."""

    def __init__(self):
        self.moves = []

    def to(self, target, attr, value, time=0.3, curve="out", then=None, delay=0.0, steps=STEPS):
        self.cancel(target, attr)
        move = _Move(target, attr, value, time, curve, then, delay, steps)
        self.moves.append(move)
        if move.time <= 0 and move.delay <= 0:
            self.update(0.0)
        return move

    def update(self, dt):
        dt = max(0.0, float(dt))
        finished = []
        for move in list(self.moves):
            if move.delay > 0:
                move.delay -= dt
                if move.delay > 0:
                    continue
                spare, move.delay = -move.delay, 0.0
            else:
                spare = dt
            if move.start is None:
                move.start = _get(move.target, move.attr)
            move.elapsed += spare
            done = move.time <= 0 or move.elapsed >= move.time
            t = 1.0 if done else move.elapsed / move.time
            _set(move.target, move.attr, move.end if done else
                 lerp(move.start, move.end, ease(move.curve, t, move.steps)))
            if done:
                self.moves.remove(move)
                finished.append(move)
        for move in finished:
            if move.then is not None:
                move.then()

    def busy(self, target=None, attr=None):
        return any((target is None or m.target is target) and (attr is None or m.attr == attr) for m in self.moves)

    def cancel(self, target, attr=None):
        self.moves = [m for m in self.moves if not (m.target is target and (attr is None or m.attr == attr))]

    def clear(self):
        self.moves = []


def _get(target, attr):
    return target[attr] if isinstance(target, dict) else getattr(target, attr)


def _set(target, attr, value):
    if isinstance(target, dict):
        target[attr] = value
    else:
        setattr(target, attr, value)
