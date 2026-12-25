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

(19a) The SOUL can be put in a state for the attack (patterns.py's "state"; soulstates.py
says what each does): its movement is worked out here, step by step like the bullets, from
the keys (and Z, for yellow's shots: wave.update(dt, move, fire)). Platforms and switches
are made by spawners too, and move like bullets; platforms only count in the blue state.
When enemies attacking together would set different states, the SOUL is red (free) for
that turn (wave.clash). The SOUL starts where the first pattern says ("start").

A hit counts once, then the soul blinks and can't be hit for INVINCIBLE seconds. Bullets
hit a little inside what's drawn (HIT_SCALE of their size, step 15a), so near misses feel
fair. Passing close to a bullet without touching it is a graze, which builds TP. Blue bullets only hurt
while the soul moves, orange ones only while it stands still; harmless, they pass through.
"""
import math
import random
from collections import namedtuple
from typing import Any

from soulstates import VECTORS, hint as state_hint

STEP = 1 / 60              # seconds per simulation step
SOUL_SPEED = 180           # pixels per second
SOUL_RADIUS = 5            # what bullets must touch
HIT_SCALE = 0.8            # bullets hit as a circle this much of their size (a little forgiving)
GRAZE_RADIUS = 24          # close enough to graze
INVINCIBLE = 1.0           # seconds after a hit
CENTER = (640, 210)        # the middle of the bullet box on screen
MAX_BULLETS = 400
EDGE_OUT = 12              # how far outside an edge bullets appear
WALL = 8                   # the soul's centre stays this far inside the box
# (19a) The states
GRAVITY = 900              # blue: pixels a second, a second
JUMP_SPEED = 380           # blue: a jump's start (held longer, it goes higher)
JUMP_CUT = 0.35            # letting go while rising keeps this much of the speed
FALL_MAX = 420
PAD_SPEED = 480            # a blue platform (jump pad) throws you this fast
SOUL_HALF = 7              # from the soul's middle to its bottom (what lands)
PLATFORM_THICK = 8
FREEZE = 0.5               # a cyan platform holds you still this long
ORANGE_DELAY = 0.15        # an orange platform starts falling this long after you land
HOP = 36                   # cyan: one hop's length
HOP_TIME = 0.09
HOP_STEPS = max(1, round(HOP_TIME / (1 / 60)))   # (a hop takes whole steps)
LINE_GAP = 40              # magenta: space between lines
SHOT_SPEED = 520           # yellow's shots
SHOT_EVERY = 0.2
MAX_SHOTS = 3
SHOT_R = 3
SHIELD_DIST = 22           # green: the shield's distance from the soul
SHIELD_ARC = 55            # degrees either side of where it faces
SWITCH_R = 10

Hit = namedtuple("Hit", "source target")


def hit_radius(bullet):
    """How close a bullet's centre must come to the soul's edge to hit it."""
    return bullet.r * HIT_SCALE


class Bullet:
    __slots__ = ("x", "y", "dx", "dy", "speed", "accel", "r", "bounces", "grazed", "life", "kind",
                 "color", "image", "source", "target", "hp", "shape")

    def __init__(self, x, y, angle, speed, r=6, accel=0.0, bounces=False, life=6.0, kind="normal",
                 color=(255, 255, 255), image=None, source=None, target="one", hp=0, shape="ball"):
        self.x, self.y = x, y
        self.dx, self.dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        self.speed, self.accel, self.r = speed, accel, r
        self.bounces = bounces
        self.grazed = False
        self.life = life
        self.kind, self.color, self.image = kind, color, image
        self.source, self.target = source, target
        self.hp, self.shape = hp, shape   # (19a)

    @property
    def vx(self):
        return self.dx * self.speed

    @property
    def vy(self):
        return self.dy * self.speed


class Platform:
    """(19a) Something to stand on in the blue state: it moves like a bullet, never hurts."""
    __slots__ = ("x", "y", "dx", "dy", "speed", "accel", "w", "bounces", "life", "kind", "on_from", "on_until",
                 "fall", "fall_in")

    def __init__(self, x, y, angle, speed, w=60.0, accel=0.0, bounces=False, life=6.0, kind="green",
                 on_from=None, on_until=None):
        self.x, self.y = x, y
        self.dx, self.dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        self.speed, self.accel, self.w = speed, accel, w
        self.bounces, self.life, self.kind = bounces, life, kind
        self.on_from, self.on_until = on_from, on_until
        self.fall = None       # orange: falling (its speed) once you've landed on it
        self.fall_in = None    # orange: seconds until it falls


class Switch:
    """(19a) Touch it (or shoot it, yellow) to turn the yellow platforms on or off."""
    __slots__ = ("x", "y", "dx", "dy", "speed", "life")

    def __init__(self, x, y, angle=0.0, speed=0.0, life=6.0):
        self.x, self.y = x, y
        self.dx, self.dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        self.speed, self.life = speed, life


SOUL_FIELDS = ("x", "y", "invincible", "moving", "v", "ground", "frozen", "facing", "line", "go", "hop",
               "jumping", "cool", "touching")


class Soul:
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.invincible = 0.0
        self.moving = False
        self.v = 0.0            # (19a) blue: speed along the gravity (+ falls)
        self.ground = None      # blue: None (in the air), "floor" or a Platform
        self.frozen = 0.0       # blue: a cyan platform holding it
        self.facing = "up"      # green: where the shield is
        self.line = 0           # magenta: which line
        self.go = None          # orange: (dx, dy) it keeps going
        self.hop = None         # cyan: (dx, dy, seconds left) of a hop
        self.jumping = False    # blue: rising from a jump with the key held
        self.cool = 0.0         # yellow: until the next shot
        self.quick = 1.0        # (19f.1) how much faster it moves than usual (Grace)
        self.size = 1.0         # (19f.2) how big it is, next to usual (a built ability can shrink it)
        self.touching = ()      # switches it's on (so each touch counts once)


class Wave:
    def __init__(self, attacks, seed=0, center=CENTER, duration=None, states=True):
        """attacks: [(patterns.Pattern, strength, source)]; strength roughly 0.3 to 4.
        states: False plays every attack with a free (red) SOUL (a server's rule, in battles
        between players)."""
        self.rng = random.Random(seed)
        width: Any = max((p.box[0] for p, _s, _src in attacks), default=280)
        height: Any = max((p.box[1] for p, _s, _src in attacks), default=200)
        self.box: Any = (round(center[0] - width / 2), round(center[1] - height / 2), width, height)
        left: Any
        top: Any
        left, top = self.box[0], self.box[1]
        pairs = {(str(getattr(p, "state", "red")), str(getattr(p, "direction", "down"))) for p, _s, _src in attacks}
        self.clash = len(pairs) > 1   # (19a) enemies together with different states: red
        self.state, self.direction = next(iter(pairs)) if len(pairs) == 1 and states else ("red", "down")
        self.hint = state_hint(self.state, self.direction)
        sx, sy = getattr(attacks[0][0], "start", (0.5, 0.5)) if attacks else (0.5, 0.5)
        self.soul: Any = Soul(min(max(left + width * sx, left + WALL), left + width - WALL),
                              min(max(top + height * sy, top + WALL), top + height - WALL))
        self.lines = self._lines() if self.state == "magenta" else []
        if self.lines:
            self._snap_to_line(nearest=True)
        self.platforms, self.switches, self.shots = [], [], []
        self.flag = False       # the switches' doing (yellow platforms)
        self.blocks = 0         # green: bullets the shield stopped
        self.prev_move, self.prev_fire = (0, 0), False
        self.bullets = []
        self.time: Any = 0.0
        self.duration: Any = duration or max((p.duration for p, _s, _src in attacks), default=6.0)
        self.spare = 0.0   # time not yet simulated
        self.ghost = False  # the pattern editor's preview: bullets pass through the soul
        self.runs = [_Run(self, pattern, spawner, max(0.3, min(4.0, float(strength))), source)
                     for pattern, strength, source in attacks for spawner in pattern.spawners]
        # (19d) the attacks' shakes, flashes and effects, in time order (take_events() hands them out)
        self.events = sorted((dict(event) for pattern, _s, _src in attacks for event in getattr(pattern, "effects", [])),
                             key=lambda e: e["at"])
        for event in self.events:
            if event["do"] == "effect":   # (where on screen: across and down the box)
                event["x"] = left + width * event["x"]
                event["y"] = top + height * event["y"]
        self.told = 0

    def take_events(self):
        """(19d) The shakes, flashes and effects whose time has come since the last call."""
        out = []
        while self.told < len(self.events) and self.events[self.told]["at"] <= self.time + 1e-9:
            out.append(self.events[self.told])
            self.told += 1
        return out

    def events_at(self, t, within):
        """(19d) The events that happened in the `within` seconds up to t (the pattern editor
        shows them while scrubbing)."""
        return [e for e in self.events if t - within <= e["at"] <= t + 1e-9]

    @property
    def done(self):
        return self.time >= self.duration

    def update(self, dt, move, fire=False):
        """Run the attack for dt seconds with the soul moving in `move` (dx, dy); fire: Z held
        (yellow shoots). Returns (hits, grazes): [Hit] and how many new grazes."""
        hits, grazes = [], 0
        self.spare += min(dt, 0.25)
        while self.spare >= STEP and not self.done:
            self.spare -= STEP
            h, g = self._step(move, fire)
            hits += h
            grazes += g
        return hits, grazes

    def _step(self, move, fire=False):
        self.time += STEP
        soul = self.soul
        left, top, width, height = self.box
        before = (soul.x, soul.y)
        if not self.ghost:
            self._move_soul(move, fire)
        self.prev_move, self.prev_fire = tuple(move), bool(fire)
        soul.moving = (soul.x, soul.y) != before
        soul.invincible = max(0.0, soul.invincible - STEP)
        for run in self.runs:
            run.step(self.time)
        self._step_things()
        hits, grazes = [], 0
        kept = []
        shield = self.state == "green" and not self.ghost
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
            if shield and distance <= SHIELD_DIST + b.r and self._shielded(b):
                self.blocks += 1
                continue   # (19a) the shield stopped it
            harmful = b.kind == "normal" or (b.kind == "blue") == soul.moving
            if distance <= b.r * HIT_SCALE + SOUL_RADIUS * soul.size and harmful:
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
        if self.shots:
            self._step_shots()
        return hits, grazes

    def run_to(self, t, move=(0, 0), fire=False):
        """Simulate (in whole steps) until `t` seconds in, or the end. Returns (hits, grazes)."""
        hits, grazes = [], 0
        while self.time + STEP / 2 < t and not self.done:
            h, g = self._step(move, fire)
            hits += h
            grazes += g
        return hits, grazes

    def snapshot(self):
        """Everything that changes as it plays, to come back to with restore() (the editor
        jumps around an attack this way)."""
        soul = self.soul
        souls = tuple(self.platforms.index(soul.ground) if isinstance(soul.ground, Platform) else soul.ground
                      if name == "ground" else getattr(soul, name) for name in SOUL_FIELDS)
        return (self.time, self.spare, self.rng.getstate(), souls,
                [tuple(getattr(b, name) for name in Bullet.__slots__) for b in self.bullets],
                [(run.next, run.shots, run.finished) for run in self.runs],
                [tuple(getattr(p, name) for name in Platform.__slots__) for p in self.platforms],
                [tuple(getattr(w, name) for name in Switch.__slots__) for w in self.switches],
                [tuple(shot) for shot in self.shots], self.flag, self.blocks, self.prev_move, self.prev_fire)

    def restore(self, snap):
        (self.time, self.spare, state, souls, bullets, runs, platforms, switches, shots, self.flag, self.blocks,
         self.prev_move, self.prev_fire) = snap
        self.rng.setstate(state)
        self.bullets = [_rebuilt(Bullet, values) for values in bullets]
        self.platforms = [_rebuilt(Platform, values) for values in platforms]
        self.switches = [_rebuilt(Switch, values) for values in switches]
        self.shots = [list(shot) for shot in shots]
        for name, value in zip(SOUL_FIELDS, souls):
            if name == "ground" and isinstance(value, int) and not isinstance(value, bool):
                value = self.platforms[value] if value < len(self.platforms) else None
            setattr(self.soul, name, value)
        for run, (when, shots, finished) in zip(self.runs, runs):
            run.next, run.shots, run.finished = when, shots, finished

    def add(self, bullet):
        if len(self.bullets) < MAX_BULLETS:
            self.bullets.append(bullet)

    def add_platform(self, platform):
        if len(self.platforms) < 64:
            self.platforms.append(platform)

    def add_switch(self, switch):
        if len(self.switches) < 16:
            self.switches.append(switch)

    # --- (19a) The SOUL's states ---

    def _lines(self):
        """Magenta: where the lines are (y for lines across, x for lines down the box)."""
        left, top, width, height = self.box
        across = self.direction in ("down", "up")
        low, size = (top, height) if across else (left, width)
        count = max(1, int((size - 2 * WALL) // LINE_GAP) + 1)
        used = (count - 1) * LINE_GAP
        first = low + (size - used) / 2
        return [first + i * LINE_GAP for i in range(count)]

    def _snap_to_line(self, nearest=False):
        soul = self.soul
        across = self.direction in ("down", "up")
        if nearest:
            at = soul.y if across else soul.x
            soul.line = min(range(len(self.lines)), key=lambda i: abs(self.lines[i] - at))
        soul.line = max(0, min(len(self.lines) - 1, soul.line))
        if across:
            soul.y = self.lines[soul.line]
        else:
            soul.x = self.lines[soul.line]

    def _clamp(self, soul):
        left, top, width, height = self.box
        soul.x = min(max(soul.x, left + WALL), left + width - WALL)
        soul.y = min(max(soul.y, top + WALL), top + height - WALL)

    def _move_soul(self, move, fire):
        soul, state = self.soul, self.state
        dx, dy = move
        pdx, pdy = self.prev_move
        press = (dx if dx and dx != pdx else 0, dy if dy and dy != pdy else 0)   # keys just pressed
        if state in ("red", "yellow"):
            mx, my = (dx * 0.7071, dy * 0.7071) if dx and dy else (dx, dy)
            soul.x += mx * SOUL_SPEED * soul.quick * STEP
            soul.y += my * SOUL_SPEED * soul.quick * STEP
            self._clamp(soul)
            if state == "yellow":
                self._shoot(fire)
        elif state == "green":
            if press != (0, 0) or (dx or dy):
                pick = press if press != (0, 0) else (dx, dy)
                soul.facing = ("right" if pick[0] > 0 else "left") if pick[0] else ("down" if pick[1] > 0 else "up")
        elif state == "magenta":
            across = self.direction in ("down", "up")
            along, switch = (dx, press[1]) if across else (dy, press[0])
            if switch:
                soul.line += switch
                self._snap_to_line()
            if across:
                soul.x += along * SOUL_SPEED * soul.quick * STEP
            else:
                soul.y += along * SOUL_SPEED * soul.quick * STEP
            self._clamp(soul)
        elif state == "orange":
            if dx or dy:
                soul.go = (dx * 0.7071, dy * 0.7071) if dx and dy else (float(dx), float(dy))
            if soul.go:
                gx, gy = soul.go
                left: Any
                left, top, width, height = self.box
                nx, ny = soul.x + gx * SOUL_SPEED * soul.quick * STEP, soul.y + gy * SOUL_SPEED * soul.quick * STEP
                if not left + WALL <= nx <= left + width - WALL:
                    gx = -gx   # it never stops: it bounces off the walls
                if not top + WALL <= ny <= top + height - WALL:
                    gy = -gy
                soul.go = (gx, gy)
                soul.x, soul.y = nx, ny
                self._clamp(soul)
        elif state == "cyan":
            if soul.hop is None and press != (0, 0):
                hx, hy = press
                if hx and hy:
                    hx, hy = hx * 0.7071, hy * 0.7071
                soul.hop = (hx, hy, HOP_STEPS)
            if soul.hop is not None:
                hx, hy, left = soul.hop
                soul.x += hx * HOP / HOP_STEPS
                soul.y += hy * HOP / HOP_STEPS
                soul.hop = (hx, hy, left - 1) if left > 1 else None
                self._clamp(soul)
        elif state == "blue":
            self._fall(dx, dy)
        self._touch_switches()

    def _axes(self):
        """Blue: (vertical gravity?, sign: +1 when it pulls towards larger x or y)."""
        gx, gy = VECTORS[self.direction]
        return gy != 0, gy if gy else gx

    def _fall(self, dx, dy):
        soul = self.soul
        vertical, sign = self._axes()
        left, top, width, height = self.box
        along_in = dx if vertical else dy
        toward = dy if vertical else dx
        jump = toward != 0 and toward == -sign
        on = soul.ground if isinstance(soul.ground, Platform) else None
        if soul.frozen > 0:
            soul.frozen = max(0.0, soul.frozen - STEP)
            along_in, jump = 0, False
        if on is not None and on.kind == "magenta":
            jump = False   # sticky: walk off it to jump
        if on is not None and on.kind == "green":   # carried along
            soul.x += on.dx * on.speed * STEP
            soul.y += on.dy * on.speed * STEP
        if vertical:
            soul.x = min(max(soul.x + along_in * SOUL_SPEED * soul.quick * STEP, left + WALL), left + width - WALL)
        else:
            soul.y = min(max(soul.y + along_in * SOUL_SPEED * soul.quick * STEP, top + WALL), top + height - WALL)
        if on is not None:
            if self._holds(on, soul):
                self._stand_on(on)
            else:
                soul.ground = None
        if soul.ground is not None and jump:
            soul.v, soul.ground, soul.jumping = -JUMP_SPEED, None, True
        if soul.ground is not None:
            return
        if soul.jumping and (not jump or soul.v >= 0):
            if soul.v < 0 and not jump:
                soul.v *= JUMP_CUT
            soul.jumping = False
        soul.v = min(FALL_MAX, soul.v + GRAVITY * STEP)
        perp = soul.y if vertical else soul.x
        new = perp + sign * soul.v * STEP
        floor = (top + height - WALL if sign > 0 else top + WALL) if vertical else \
            (left + width - WALL if sign > 0 else left + WALL)
        ceiling = (top + WALL if sign > 0 else top + height - WALL) if vertical else \
            (left + WALL if sign > 0 else left + width - WALL)
        landed = None
        if soul.v > 0:
            best = None
            for p in self.platforms:
                if not self.is_solid(p) or not self._over(p, soul):
                    continue
                surface = self._surface(p)
                if sign * (perp - surface) <= 1e-6 and sign * (new - surface) >= 0:
                    if best is None or sign * (surface - perp) < sign * (best[0] - perp):
                        best = (surface, p)
            if best is not None:
                new, landed = best
        if sign * (new - floor) >= 0:
            new, landed, soul.v = floor, landed or "floor", 0.0
        if sign * (new - ceiling) <= 0:
            new, soul.v = ceiling, max(soul.v, 0.0)
        if vertical:
            soul.y = new
        else:
            soul.x = new
        if landed is not None:
            soul.v, soul.ground, soul.jumping = 0.0, landed, False
            if isinstance(landed, Platform):
                self._landed(landed)

    def _surface(self, p):
        """Where the soul's middle rests on a platform (along the gravity)."""
        vertical, sign = self._axes()
        centre = p.y if vertical else p.x
        return centre - sign * (PLATFORM_THICK / 2 + SOUL_HALF)

    def _over(self, p, soul):
        vertical, _sign = self._axes()
        along, centre = (soul.x, p.x) if vertical else (soul.y, p.y)
        return abs(along - centre) <= p.w / 2 + 3

    def _holds(self, p, soul):
        return p in self.platforms and self.is_solid(p) and self._over(p, soul)

    def _stand_on(self, p):
        vertical, _sign = self._axes()
        if vertical:
            self.soul.y = self._surface(p)
        else:
            self.soul.x = self._surface(p)

    def is_solid(self, p):
        if p.fall is not None:
            return False
        if p.kind != "yellow":
            return True
        window = p.on_from is not None and self.time >= p.on_from and (p.on_until is None or self.time < p.on_until)
        return window != self.flag

    def _landed(self, p):
        soul = self.soul
        if p.kind == "blue":
            soul.v, soul.ground, soul.jumping = -PAD_SPEED, None, False
        elif p.kind == "orange" and p.fall_in is None:
            p.fall_in = ORANGE_DELAY
        elif p.kind == "cyan":
            soul.frozen = FREEZE

    def _shielded(self, b):
        soul = self.soul
        facing = {"up": -90.0, "down": 90.0, "left": 180.0, "right": 0.0}[soul.facing]
        angle = math.degrees(math.atan2(b.y - soul.y, b.x - soul.x))
        return abs((angle - facing + 180) % 360 - 180) <= SHIELD_ARC

    def _shoot(self, fire):
        soul = self.soul
        soul.cool = max(0.0, soul.cool - STEP)
        if fire and soul.cool <= 0 and len(self.shots) < MAX_SHOTS:
            gx, gy = VECTORS[self.direction]
            self.shots.append([soul.x, soul.y, -gx, -gy])
            soul.cool = SHOT_EVERY

    def _step_shots(self):
        left, top, width, height = self.box
        kept = []
        for shot in self.shots:
            shot[0] += shot[2] * SHOT_SPEED * STEP
            shot[1] += shot[3] * SHOT_SPEED * STEP
            used = False
            for b in self.bullets:
                if b.hp > 0 and math.hypot(b.x - shot[0], b.y - shot[1]) <= b.r + SHOT_R:
                    b.hp -= 1
                    if b.hp <= 0:
                        self.bullets.remove(b)
                    used = True
                    break
            if not used:
                for w in self.switches:
                    if math.hypot(w.x - shot[0], w.y - shot[1]) <= SWITCH_R + SHOT_R:
                        self.flag = not self.flag
                        used = True
                        break
            if not used and left - 10 <= shot[0] <= left + width + 10 and top - 10 <= shot[1] <= top + height + 10:
                kept.append(shot)
        self.shots = kept

    def _touch_switches(self):
        soul = self.soul
        now = tuple(i for i, w in enumerate(self.switches)
                    if math.hypot(w.x - soul.x, w.y - soul.y) <= SWITCH_R + SOUL_RADIUS)
        for i in now:
            if i not in soul.touching:
                self.flag = not self.flag
        soul.touching = now

    def _step_things(self):
        """Platforms and switches: they move like bullets."""
        left, top, width, height = self.box
        gx, gy = VECTORS[self.direction]
        kept = []
        for p in self.platforms:
            if p.fall_in is not None and p.fall is None:
                p.fall_in -= STEP
                if p.fall_in <= 0:
                    p.fall = 0.0
            if p.fall is not None:
                p.fall = min(FALL_MAX, p.fall + GRAVITY * STEP)
                p.x += gx * p.fall * STEP
                p.y += gy * p.fall * STEP
            if p.accel:
                p.speed = max(0.0, p.speed + p.accel * STEP)
            p.x += p.dx * p.speed * STEP
            p.y += p.dy * p.speed * STEP
            p.life -= STEP
            if p.bounces:
                half = p.w / 2 if gy else PLATFORM_THICK / 2
                tall = PLATFORM_THICK / 2 if gy else p.w / 2
                if not left + half <= p.x <= left + width - half:
                    p.dx = -p.dx
                    p.x = min(max(p.x, left + half), left + width - half)
                if not top + tall <= p.y <= top + height - tall:
                    p.dy = -p.dy
                    p.y = min(max(p.y, top + tall), top + height - tall)
            if p.life > 0 and left - 400 < p.x < left + width + 400 and top - 400 < p.y < top + height + 400:
                kept.append(p)
        if len(kept) != len(self.platforms) and isinstance(self.soul.ground, Platform) and self.soul.ground not in kept:
            self.soul.ground = None
        self.platforms = kept
        switches = []
        for w in self.switches:
            w.x += w.dx * w.speed * STEP
            w.y += w.dy * w.speed * STEP
            w.life -= STEP
            if w.life > 0:
                switches.append(w)
        self.switches = switches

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
        thing = getattr(s, "makes", "bullet") != "bullet"
        for i, (x, y, default_aim) in enumerate(spots):
            if thing and s.aim is None and default_aim is None:
                angle = 0.0   # (19a: a platform or switch at a point goes right, if it moves at all)
            else:
                angle = self._aim(x, y, default_aim)
            if fan:
                angle += -s.spread / 2 + s.spread * i / (s.count - 1)
            jitter = self._value(s.jitter, 0.0)
            if jitter:
                angle += rng.uniform(-jitter, jitter)
            speed = self._value(s.speed, 150.0) * self.speed_scale
            size = self._value(s.size, 6)
            makes = getattr(s, "makes", "bullet")
            if makes == "platform":   # (19a)
                wave.add_platform(Platform(x, y, angle, speed, w=s.width, accel=s.accel * self.speed_scale,
                                           bounces=s.bounce, life=s.life, kind=s.platform, on_from=s.on_from,
                                           on_until=s.on_until))
            elif makes == "switch":
                wave.add_switch(Switch(x, y, angle, speed, life=s.life))
            else:
                wave.add(Bullet(x, y, angle, speed, r=size, accel=s.accel * self.speed_scale, bounces=s.bounce,
                                life=s.life, kind=s.kind, color=s.color, image=s.image,
                                source=self.source, target=self.target, hp=getattr(s, "hp", 0),
                                shape=getattr(s, "shape", "ball")))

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


def _rebuilt(cls, values):
    thing = cls.__new__(cls)
    for name, value in zip(cls.__slots__, values):
        setattr(thing, name, value)
    return thing
