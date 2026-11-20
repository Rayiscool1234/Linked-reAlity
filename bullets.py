"""Bullets for battles (steps 13 and 14a): the soul, the box it moves in, and the attacks,
played from pattern files (patterns.py has the format).

    wave = Wave([(pattern, strength, source)], seed=1234)
    each frame:  hits, grazes = wave.update(dt, (dx, dy))   # dx, dy: -1, 0 or 1 from the keys
    hits: [Hit(source, target)] (source: what you passed in, e.g. which enemy; target: the
    pattern's "one" or "all"); grazes: how many new ones
    wave.done when the attack is over;  wave.box, wave.soul, wave.bullets for drawing

Everything runs on a fixed timestep (STEP) with its own seeded random numbers, so the
same seed plays out the same way on every computer (co-op and battles between players
send a pattern and a seed, not every bullet). When several enemies attack at once, their
patterns play together in a box big enough for all of them, for as long as the longest.

A hit counts once, then the soul blinks and can't be hit for INVINCIBLE seconds. Bullets
hit a little inside what's drawn (HIT_SCALE of their size, step 15a), so near misses feel
fair. Passing close to a bullet without touching it is a graze, which builds TP. Blue bullets only hurt
while the soul moves, orange ones only while it stands still; harmless, they pass through.
"""
import math
import random
from collections import namedtuple

STEP = 1 / 60              # seconds per simulation step
SOUL_SPEED = 180           # pixels per second
SOUL_RADIUS = 5            # what bullets must touch
HIT_SCALE = 0.8            # bullets hit as a circle this much of their size (a little forgiving)
GRAZE_RADIUS = 24          # close enough to graze
INVINCIBLE = 1.0           # seconds after a hit
CENTER = (640, 210)        # the middle of the bullet box on screen
MAX_BULLETS = 400
EDGE_OUT = 12              # how far outside an edge bullets appear

Hit = namedtuple("Hit", "source target")


def hit_radius(bullet):
    """How close a bullet's centre must come to the soul's edge to hit it."""
    return bullet.r * HIT_SCALE


class Bullet:
    __slots__ = ("x", "y", "dx", "dy", "speed", "accel", "r", "bounces", "grazed", "life", "kind",
                 "color", "image", "source", "target")

    def __init__(self, x, y, angle, speed, r=6, accel=0.0, bounces=False, life=6.0, kind="normal",
                 color=(255, 255, 255), image=None, source=None, target="one"):
        self.x, self.y = x, y
        self.dx, self.dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        self.speed, self.accel, self.r = speed, accel, r
        self.bounces = bounces
        self.grazed = False
        self.life = life
        self.kind, self.color, self.image = kind, color, image
        self.source, self.target = source, target

    @property
    def vx(self):
        return self.dx * self.speed

    @property
    def vy(self):
        return self.dy * self.speed


class Soul:
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.invincible = 0.0
        self.moving = False


class Wave:
    def __init__(self, attacks, seed=0, center=CENTER, duration=None):
        """attacks: [(patterns.Pattern, strength, source)]; strength roughly 0.3 to 4."""
        self.rng = random.Random(seed)
        width = max((p.box[0] for p, _s, _src in attacks), default=280)
        height = max((p.box[1] for p, _s, _src in attacks), default=200)
        self.box = (round(center[0] - width / 2), round(center[1] - height / 2), width, height)
        left, top = self.box[0], self.box[1]
        self.soul = Soul(left + width / 2, top + height / 2)
        self.bullets = []
        self.time = 0.0
        self.duration = duration or max((p.duration for p, _s, _src in attacks), default=6.0)
        self.spare = 0.0   # time not yet simulated
        self.ghost = False  # the pattern editor's preview: bullets pass through the soul
        self.runs = [_Run(self, pattern, spawner, max(0.3, min(4.0, float(strength))), source)
                     for pattern, strength, source in attacks for spawner in pattern.spawners]

    @property
    def done(self):
        return self.time >= self.duration

    def update(self, dt, move):
        """Run the attack for dt seconds with the soul moving in `move` (dx, dy).
        Returns (hits, grazes): [Hit] and how many new grazes."""
        hits, grazes = [], 0
        self.spare += min(dt, 0.25)
        while self.spare >= STEP and not self.done:
            self.spare -= STEP
            h, g = self._step(move)
            hits += h
            grazes += g
        return hits, grazes

    def _step(self, move):
        self.time += STEP
        soul = self.soul
        left, top, width, height = self.box
        dx, dy = move
        if dx and dy:
            dx, dy = dx * 0.7071, dy * 0.7071
        before = (soul.x, soul.y)
        soul.x = min(max(soul.x + dx * SOUL_SPEED * STEP, left + 8), left + width - 8)
        soul.y = min(max(soul.y + dy * SOUL_SPEED * STEP, top + 8), top + height - 8)
        soul.moving = (soul.x, soul.y) != before
        soul.invincible = max(0.0, soul.invincible - STEP)
        for run in self.runs:
            run.step(self.time)
        hits, grazes = [], 0
        kept = []
        for b in self.bullets:
            if b.accel:
                b.speed = max(0.0, b.speed + b.accel * STEP)
            b.x += b.dx * b.speed * STEP
            b.y += b.dy * b.speed * STEP
            b.life -= STEP
            if b.bounces:
                if not left + b.r <= b.x <= left + width - b.r:
                    b.dx = -b.dx
                    b.x = min(max(b.x, left + b.r), left + width - b.r)
                if not top + b.r <= b.y <= top + height - b.r:
                    b.dy = -b.dy
                    b.y = min(max(b.y, top + b.r), top + height - b.r)
            distance = math.hypot(b.x - soul.x, b.y - soul.y) if not self.ghost else 1e9
            harmful = b.kind == "normal" or (b.kind == "blue") == soul.moving
            if distance <= b.r * HIT_SCALE + SOUL_RADIUS and harmful:
                if soul.invincible <= 0:
                    soul.invincible = INVINCIBLE
                    hits.append(Hit(b.source, b.target))
                continue   # a bullet that touches the soul is used up
            if distance <= b.r + GRAZE_RADIUS and not b.grazed and soul.invincible <= 0:
                b.grazed = True
                grazes += 1
            if b.life > 0 and left - 200 < b.x < left + width + 200 and top - 200 < b.y < top + height + 200:
                kept.append(b)
        self.bullets = kept
        return hits, grazes

    def run_to(self, t, move=(0, 0)):
        """Simulate (in whole steps) until `t` seconds in, or the end. Returns (hits, grazes)."""
        hits, grazes = [], 0
        while self.time + STEP / 2 < t and not self.done:
            h, g = self._step(move)
            hits += h
            grazes += g
        return hits, grazes

    def snapshot(self):
        """Everything that changes as it plays, to come back to with restore() (the editor
        jumps around an attack this way)."""
        soul = self.soul
        return (self.time, self.spare, self.rng.getstate(), (soul.x, soul.y, soul.invincible, soul.moving),
                [tuple(getattr(b, name) for name in Bullet.__slots__) for b in self.bullets],
                [(run.next, run.shots, run.finished) for run in self.runs])

    def restore(self, snap):
        self.time, self.spare, state, soul, bullets, runs = snap
        self.rng.setstate(state)
        self.soul.x, self.soul.y, self.soul.invincible, self.soul.moving = soul
        self.bullets = []
        for values in bullets:
            b = Bullet.__new__(Bullet)
            for name, value in zip(Bullet.__slots__, values):
                setattr(b, name, value)
            self.bullets.append(b)
        for run, (when, shots, finished) in zip(self.runs, runs):
            run.next, run.shots, run.finished = when, shots, finished

    def add(self, bullet):
        if len(self.bullets) < MAX_BULLETS:
            self.bullets.append(bullet)

    def inside(self, x, y):
        left, top, width, height = self.box
        return left <= x <= left + width and top <= y <= top + height


class _Run:
    """One spawner of one pattern, playing: when it shoots next, and how."""

    def __init__(self, wave, pattern, spawner, strength, source):
        self.wave, self.s, self.source, self.target = wave, spawner, source, pattern.target
        self.speed_scale = 0.73 + 0.27 * strength
        self.every = spawner.every / (0.6 + 0.4 * strength) if spawner.every else None
        self.until = spawner.until if spawner.until is not None else pattern.duration - 0.8
        self.next = spawner.start
        self.shots = 0
        self.finished = False

    def step(self, t):
        s = self.s
        if self.finished or t < self.next:
            return
        if t > self.until + 1e-9:
            self.finished = True
            return
        self.fire()
        self.shots += 1
        if self.every is None or (s.times is not None and self.shots >= s.times):
            self.finished = True
        else:
            self.next = t + self.every

    def _value(self, value, default=None):
        if value is None:
            return default
        if isinstance(value, tuple):
            return self.wave.rng.uniform(value[0], value[1])
        return value

    def fire(self):
        s, wave, rng = self.s, self.wave, self.wave.rng
        left, top, width, height = wave.box
        soul = wave.soul
        origin = s.origin
        if origin == "edges":
            origin = rng.choice(("top", "bottom", "left", "right"))
        count = s.count
        spots = []   # (x, y, default aim)
        if origin in ("top", "bottom", "left", "right"):
            along_x = origin in ("top", "bottom")
            fixed = {"top": top - EDGE_OUT, "bottom": top + height + EDGE_OUT,
                     "left": left - EDGE_OUT, "right": left + width + EDGE_OUT}[origin]
            aim = {"top": 90.0, "bottom": 270.0, "left": 0.0, "right": 180.0}[origin]
            span = (left, width) if along_x else (top, height)
            if s.line:
                count = max(count, 1)
                positions = [span[0] + (span[1] * (i + 0.5) / count) for i in range(count)]
                skipped = self._gap(count)
                positions = [p for i, p in enumerate(positions) if i not in skipped]
            else:
                pick = s.x if along_x else s.y
                positions = [span[0] + span[1] * self._value(pick, rng.random()) for _ in range(count)]
                if count > 1 and pick is not None and not isinstance(pick, tuple):
                    positions = [positions[0]] * count   # a fan from one place
            for p in positions:
                spots.append(((p, fixed) if along_x else (fixed, p)) + (aim,))
        elif origin == "point":
            x = left + width * self._value(s.x, 0.5)
            y = top + height * self._value(s.y, 0.0)
            spots = [(x, y, None)] * count
        elif origin == "soul":
            turn = rng.random() * 360
            skipped = self._gap(count)
            for i in range(count):
                if i in skipped:
                    continue
                angle = math.radians(turn + 360 * i / count)
                x, y = soul.x + math.cos(angle) * s.radius, soul.y + math.sin(angle) * s.radius
                spots.append((x, y, (math.degrees(angle) + 180) % 360))
        else:   # random
            for _ in range(count):
                x = y = 0.0
                for _try in range(8):   # keep clear of the soul if asked
                    x = left + 12 + rng.random() * (width - 24)
                    y = top + 12 + rng.random() * (height - 24)
                    if math.hypot(x - soul.x, y - soul.y) >= s.away:
                        break
                spots.append((x, y, None))
        fan = s.count > 1 and s.spread > 0 and origin not in ("soul",) and not s.line
        for i, (x, y, default_aim) in enumerate(spots):
            angle = self._aim(x, y, default_aim)
            if fan:
                angle += -s.spread / 2 + s.spread * i / (s.count - 1)
            jitter = self._value(s.jitter, 0.0)
            if jitter:
                angle += rng.uniform(-jitter, jitter)
            speed = self._value(s.speed, 150.0) * self.speed_scale
            size = self._value(s.size, 6)
            wave.add(Bullet(x, y, angle, speed, r=size, accel=s.accel * self.speed_scale, bounces=s.bounce,
                            life=s.life, kind=s.kind, color=s.color, image=s.image,
                            source=self.source, target=self.target))

    def _aim(self, x, y, default):
        aim, rng, soul = self.s.aim, self.wave.rng, self.wave.soul
        if aim is None:
            if default is not None:
                return default
            aim = "soul" if self.s.origin == "point" else "random"
        if aim == "soul":
            return math.degrees(math.atan2(soul.y - y, soul.x - x))
        if aim == "center":
            left, top, width, height = self.wave.box
            return math.degrees(math.atan2(top + height / 2 - y, left + width / 2 - x))
        if aim == "random":
            return rng.random() * 360
        return self._value(aim, 90.0)

    def _gap(self, count):
        """Which of `count` bullets in a row are left out (a way through)."""
        gap = self.s.gap
        if not gap or gap >= count:
            return set()
        first = self.wave.rng.randrange(count - gap + 1) if count - gap > 1 else 0
        return set(range(first, first + gap))
