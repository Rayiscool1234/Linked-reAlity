"""(19f.3) The dodge contest: the same bullets for everyone, faster and faster, and the last
one standing wins.

    contest = Contest(seed, picks)        # picks: patterns of the world's to mix in (optional)
    hit = contest.update(dt, move)        # True when your heart was hit; .lives counts down
    contest.time, .round, .wave, .soul    # for drawing; .out once your lives are gone
    fair(pattern)                         # whether a pattern can be in a contest

Every game makes the same attacks from the same seed, so nothing but the seed has to be
sent. That only works for attacks that never look at the SOUL (aimed at it, in a ring round
it, or keeping away from it), as everyone's is somewhere else: those aren't used. An attack
lasts ROUND seconds and is stronger than the one before; after LAST_NEW rounds only the
speed still grows, until nobody is left.
"""
import random

from bullets import CENTER, WALL, Wave
from patterns import parse_pattern

ROUND = 7.0
LIVES = 3
BOX = (320, 230)
LAST_NEW = 10


def fair(pattern):
    """No spawner that depends on where the SOUL is, and a SOUL that moves freely."""
    return pattern.state == "red" and bool(pattern.spawners) and all(
        s.origin != "soul" and s.aim != "soul" and not (s.origin == "random" and s.away) and
        not (s.origin == "point" and s.aim is None) and s.makes == "bullet" for s in pattern.spawners)


def strength(number):
    """How strong round `number` (0, 1, ...) is (bullets.py: 0.3 to 4)."""
    return min(4.0, 0.8 + 0.3 * number)


def make_attack(seed, number, picks=()):
    """The pattern of round `number`: the game's own mix, or now and then one of the picks."""
    rng = random.Random(seed * 1009 + number * 7919)
    if picks and number % 2 == 1:
        return picks[rng.randrange(len(picks))]
    late = 1 + max(0, number - LAST_NEW) * 0.12        # (past the strongest: only faster)
    kinds = ["rain", "walls", "streams", "fans", "bounce"] + (["blue", "orange"] if number >= 2 else [])
    chosen = [rng.choice(kinds)]
    if number >= 3:
        chosen.append(rng.choice([k for k in ("rain", "streams", "fans", "bounce") if k != chosen[0]]))
    spawners = []
    share = 1.0 if len(chosen) == 1 else 1.55          # two at once: each a bit thinner
    for kind in chosen:
        side = rng.choice(("top", "bottom", "left", "right"))
        across = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}[side]
        if kind == "rain":
            spawners += [{"from": side, "every": 0.30 * share, "speed": [120 * late, 175 * late], "jitter": 10, "size": 6},
                         {"from": across, "every": 0.75 * share, "start": 1.2, "speed": 130 * late, "size": 7}]
        elif kind == "walls":
            spawners.append({"from": side, "every": 1.5 * share, "line": True, "count": 13, "gap": 3, "speed": 105 * late, "size": 7})
        elif kind == "streams":
            one, two = ("left", "right") if rng.random() < 0.5 else ("top", "bottom")
            spawners += [{"from": one, "every": 0.42 * share, "speed": 150 * late, "size": 6, "color": "cyan"},
                         {"from": two, "every": 0.42 * share, "start": 0.5, "speed": 150 * late, "size": 6, "color": "yellow"}]
        elif kind == "fans":
            for x, y, start in rng.sample([(0.0, 0.0, 0.3), (1.0, 0.0, 0.8), (0.0, 1.0, 0.3), (1.0, 1.0, 0.8)], 2):
                aim = {(0.0, 0.0): 45, (1.0, 0.0): 135, (1.0, 1.0): 225, (0.0, 1.0): 315}[(x, y)]
                spawners.append({"from": "point", "x": x, "y": y, "aim": aim, "count": 7, "spread": 84, "jitter": 6,
                                 "every": 1.35 * share, "start": start, "speed": 135 * late, "size": 6, "color": "pink"})
        elif kind == "bounce":
            spawners.append({"from": side, "every": 0.95 * share, "times": 6, "jitter": 35, "speed": 135 * late, "bounce": True,
                             "size": 8, "color": "purple", "life": 5})
        else:   # blue: keep still as it passes; orange: keep moving
            spawners.append({"from": side, "every": 2.3, "start": 0.6, "line": True, "count": 15, "speed": 125 * late, "size": 8,
                             "kind": kind})
    problems = []
    pattern = parse_pattern(f"round{number}", {"version": 1, "name": f"Round {number + 1}", "duration": ROUND, "box": list(BOX),
                                               "spawners": spawners}, problems)
    assert pattern is not None and not problems, problems
    return pattern


class Contest:
    def __init__(self, seed, picks=(), lives=LIVES, center=CENTER):
        self.seed, self.center = seed, center
        self.picks = [p for p in picks if fair(p)]
        self.lives, self.out = lives, False
        self.round, self.time = 0, 0.0
        self.wave = None
        self._next(0)

    @property
    def soul(self):
        return self.wave.soul

    def _next(self, number):
        old = self.wave
        self.round = number
        pattern = make_attack(self.seed, number, self.picks)
        self.wave = Wave([(pattern, strength(number), None)], seed=self.seed * 31 + number, center=self.center, duration=ROUND)
        self.wave.ghost = self.out
        if old is not None:   # (your heart stays where it was, and keeps blinking)
            left, top, width, height = self.wave.box
            soul = self.wave.soul
            soul.x = min(max(old.soul.x, left + WALL), left + width - WALL)
            soul.y = min(max(old.soul.y, top + WALL), top + height - WALL)
            soul.invincible = old.soul.invincible

    def update(self, dt, move):
        """Play on for dt seconds. True if your heart was hit."""
        hits, _grazes = self.wave.update(dt, (0, 0) if self.out else move)
        self.time = self.round * ROUND + self.wave.time
        hit = bool(hits) and not self.out
        if hit:
            self.lives -= 1
            if self.lives <= 0:
                self.out, self.wave.ghost = True, True   # (you can watch the others go on)
        if self.wave.done:
            self._next(self.round + 1)
        return hit

    def where(self):
        """Your heart's place in the box, 0 to 1 across and down (what the others are sent)."""
        left, top, width, height = self.wave.box
        return round((self.soul.x - left) / width, 3), round((self.soul.y - top) / height, 3)

    def spot(self, x, y):
        """Where somebody else's heart is on this screen."""
        left, top, width, height = self.wave.box
        return left + width * x, top + height * y
