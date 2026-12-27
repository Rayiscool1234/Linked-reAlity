"""Players' own attacks in battles between players (step 15b).

A character's Attacks can include your own patterns (UserData/patterns), written "@<id>" in
its attacks list so they never mix with a world's patterns of the same name. They travel
with the battle: when you challenge someone or accept, your game sends each one's pattern
with your character ("me": {..., "attacks": ["@spiral", "rain"], "own": {"spiral": {...}}}),
so the other player needs nothing downloaded.

The host decides whether they're allowed (rules: "own_attacks") and how far they can go:

    Limits(bullets=200, speed=450, length=10)   the most bullets on screen at once, the top
                                                speed of a bullet (pixels a second) and the
                                                longest attack (seconds)

Bullets and speed are measured at the strongest a timing bar can make an attack (STRONGEST),
by playing it. Your game greys out your own attacks that are over the limits (FIGHT says
why) and doesn't send them. The server fits every own attack to the limits before the battle
starts, so a modded game's "bullet galore" is scaled down, and sends both players' fitted
attacks to both games; each game fits them again with the same code (nothing changes if the
server did it), so everyone plays exactly the same pattern.

Fitting: the attack is cut to the longest allowed; bullets too fast are slowed (speed and
speed-up, together); then shots are thinned (fewer bullets per shot, or longer between shots)
until it fits. It also shows normal bullets coloured like blue or orange ones in white (so
nobody thinks they're safe) and leaves out bullet pictures (your own patterns use circles).

    pack(character_attacks, limits, allowed)  -> (attacks, own, blocked)   your game, to send
    fit_me(me, limits, allowed)               -> me, fitted               the server (and games)
    unpack(me, limits, allowed)               -> {"@id": Pattern}         each game, to play
"""
import copy
import json
import math
import threading
from dataclasses import dataclass
from typing import Any

from bullets import CENTER, MAX_BULLETS, STEP, Wave
from patterns import BLUE, COLORS, MAX_FILE_BYTES, MAX_SPAWNERS, ORANGE, parse_pattern

STRONGEST = 3.0          # the strongest a timing bar makes an attack (duelrules.STRENGTH_HIGH)
OWN = "@"                # own attacks in a character's attacks: "@<pattern id>"
MAX_OWN = 4
LOOKALIKE = 90           # a normal bullet's colour this close to blue or orange is shown white
OFF_REASON = "Players' own attacks are off on this server."
_TRIES = 12
_cache = {}


@dataclass(frozen=True)
class Limits:
    bullets: int = 200   # most bullets on screen at once
    speed: int = 450     # pixels a second
    length: int = 10     # seconds

    @classmethod
    def of(cls, rules):
        """The limits in a server's rules (serverrules.ServerRules)."""
        return cls(rules.own_bullets, rules.own_speed, rules.own_length)


@dataclass
class Measured:
    pattern: object      # patterns.Pattern
    bullets: int         # most on screen at once, at STRONGEST
    speed: float         # the fastest a bullet goes while it's on screen, at STRONGEST
    length: float


def lookalike(color):
    """"blue" or "orange" when a colour (r, g, b) looks like those bullets', else None."""
    for name, other in (("blue", BLUE), ("orange", ORANGE)):
        if math.dist(tuple(color)[:3], other) < LOOKALIKE:
            return name
    return None


def colour(value):
    """(r, g, b) of a pattern's "color": a name or "#rrggbb" (white otherwise)."""
    if isinstance(value, str):
        if value.lower() in COLORS:
            return COLORS[value.lower()]
        if len(value) == 7 and value.startswith("#"):
            try:
                return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
            except ValueError:
                pass
    return COLORS["white"]


def measure(data):
    """Play an attack at STRONGEST (bullets passing through a heart in the middle) and see
    how many bullets there are at once and how fast they go. None if it can't be used."""
    key = json.dumps(data, sort_keys=True, default=str)
    if key in _cache:
        return _cache[key]
    problems = []
    pattern = parse_pattern("own", data, problems, "own", None)
    result = None
    if pattern is not None:
        wave = Wave([(pattern, STRONGEST, None)], seed=1, center=CENTER)
        wave.ghost = True
        most, fastest = 0, 0.0
        while not wave.done:
            wave.run_to(wave.time + STEP)
            if len(wave.bullets) > most:
                most = len(wave.bullets)
            for b in wave.bullets:
                if b.speed > fastest:
                    fastest = b.speed
        result = Measured(pattern, most, round(fastest, 1), pattern.duration)
    if len(_cache) > 256:
        _cache.clear()
    _cache[key] = result
    return result


def over(data, limits):
    """Why an attack can't be used under these limits ([] if it can)."""
    m = measure(data)
    if m is None:
        return ["It can't be played (the pattern has mistakes)."]
    reasons = []
    if m.length > limits.length:
        reasons.append(f"It's {m.length:g} seconds long (here: at most {limits.length}).")
    if m.bullets > limits.bullets:
        reasons.append(f"Up to {m.bullets} bullets at once at full strength (here: at most {limits.bullets}).")
    if m.speed > limits.speed:
        reasons.append(f"Bullets reach {m.speed:.0f} a second at full strength (here: at most {limits.speed}).")
    return reasons


def fit(data: Any, limits):
    """(the attack scaled down to fit the limits, what changed), or (None, why) when it can't
    be used at all. The same data and limits always give the same result, and fitting a
    fitted attack changes nothing."""
    if not isinstance(data, dict) or len(json.dumps(data, default=str)) > MAX_FILE_BYTES:
        return None, ["not a pattern"]
    data: Any = copy.deepcopy(data)
    changed = []
    spawners = [copy.deepcopy(s) for s in data.get("spawners") or [] if isinstance(s, dict)][:MAX_SPAWNERS]
    data["spawners"] = spawners   # (each its own copy, even if the same one was listed twice)
    for s in spawners:
        if "image" in s:
            del s["image"]
            _note(changed, "pictures")
        if s.get("kind", "normal") == "normal" and "color" in s and lookalike(colour(s["color"])):
            s["color"] = "white"
            _note(changed, "colour")
    if measure(data) is None:
        return None, ["mistakes"]
    duration = data.get("duration", 6)
    if isinstance(duration, (int, float)) and duration > limits.length:
        data["duration"] = limits.length
        _note(changed, "length")
    for _try in range(_TRIES):
        m = measure(data)
        if m is None:
            return None, ["mistakes"]
        if m.speed <= limits.speed and m.bullets <= limits.bullets:
            return data, changed
        if m.speed > limits.speed:
            _slow(spawners, limits.speed / m.speed * 0.97)
            _note(changed, "speed")
        if m.bullets > limits.bullets:   # (at the cap, there would have been more: thin harder)
            _thin(spawners, limits.bullets / m.bullets * (0.5 if m.bullets >= MAX_BULLETS else 0.9))
            _note(changed, "bullets")
    while len(spawners) > 1:   # still too much: leave out spawners from the end
        spawners.pop()
        _note(changed, "spawners")
        m = measure(data)
        if m is not None and m.bullets <= limits.bullets and m.speed <= limits.speed:
            return data, changed
    return None, ["too much even scaled down"]


def _note(changed, what):
    if what not in changed:
        changed.append(what)


def _slow(spawners, factor):
    for s in spawners:
        speed = s.get("speed", 150)
        if isinstance(speed, list):
            s["speed"] = [math.floor(v * factor) for v in speed if isinstance(v, (int, float))][:2] or 150
        elif isinstance(speed, (int, float)):
            s["speed"] = math.floor(speed * factor)
        accel = s.get("accel")
        if isinstance(accel, (int, float)) and accel:
            s["accel"] = math.floor(accel * factor) if accel > 0 else accel


def _thin(spawners, factor):
    for s in spawners:
        count = s.get("count", 1)
        if isinstance(count, int) and count > 1:
            s["count"] = max(1, math.floor(count * factor))
            if isinstance(s.get("gap"), int) and s["gap"] >= s["count"]:
                s["gap"] = max(0, s["count"] - 1)
        elif isinstance(s.get("every"), (int, float)) and s["every"]:
            s["every"] = min(20, math.ceil(s["every"] / factor * 100) / 100)
        elif isinstance(s.get("life"), (int, float)):
            s["life"] = max(0.1, math.floor(s["life"] * factor * 10) / 10)


# --- Characters' attacks ---

def own_ids(attacks):
    """The own patterns in a character's attacks (their ids, without the @)."""
    return [a[1:] for a in attacks if isinstance(a, str) and a.startswith(OWN)]


def pack(attacks, limits, allowed, folder):
    """What your game sends for your character's attacks: (attacks, own, blocked).
    attacks: the ids to offer (own ones over the limits, or not allowed here, left out);
    own: {id: pattern JSON}; blocked: [(name, reason)] for FIGHT to show greyed out."""
    out, own, blocked = [], {}, []
    for attack in attacks:
        if not isinstance(attack, str):
            continue
        if not attack.startswith(OWN):
            out.append(attack)
            continue
        pattern_id = attack[1:]
        path = folder / f"{pattern_id}.json"
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue   # deleted since: it just isn't there
        name = data.get("name") if isinstance(data, dict) and isinstance(data.get("name"), str) else pattern_id
        if not allowed:
            blocked.append((name, OFF_REASON))
            continue
        reasons = over(data, limits)
        if reasons:
            blocked.append((name, " ".join(reasons)))
            continue
        out.append(attack)
        own[pattern_id] = data
    return out, own, blocked


def fit_me(me, limits, allowed):
    """A player's "me" with their own attacks fitted to the limits (or left out when they
    aren't allowed, or can't be used). The server does this; each game does it again."""
    if not isinstance(me, dict):
        return me
    me = dict(me)
    raw: Any = me.get("own") if isinstance(me.get("own"), dict) else {}
    attacks = [a for a in me.get("attacks") or [] if isinstance(a, str)] if isinstance(me.get("attacks"), list) else []
    fitted = {}
    if allowed:
        pattern_id: Any
        for pattern_id in own_ids(attacks):
            if pattern_id in raw and pattern_id not in fitted and len(fitted) < MAX_OWN:
                data, _changed = fit(raw[pattern_id], limits)
                if data is not None:
                    fitted[pattern_id] = data
    me["own"] = fitted
    me["attacks"] = [a for a in attacks if not a.startswith(OWN) or a[1:] in fitted]
    return me


class Soon:
    """(20.5b) Fitting on the side: a server can't stop for the seconds that heavy attacks take. work() makes the
    result; it's there once .done (None if it went wrong)."""

    def __init__(self, work):
        self.result: Any = None
        self.done = False
        self.work = work
        threading.Thread(target=self._run, name="attacks", daemon=True).start()

    def _run(self):
        try:
            self.result = self.work()
        finally:
            self.done = True


def fitted_already(me):
    """(20.5b) {"@id": Pattern} from attacks the server has fitted, for a fight the server plays itself: they're only
    read here, not measured again (that would hold up the game as the fight begins)."""
    raw: Any = me.get("own") if isinstance(me, dict) and isinstance(me.get("own"), dict) else {}
    out = {}
    for pattern_id, data in raw.items():
        pattern = parse_pattern("own", data, [], "own", None) if isinstance(data, dict) else None
        if pattern is not None:
            pattern.id = OWN + pattern_id
            out[OWN + pattern_id] = pattern
    return out


def unpack(me, limits, allowed):
    """{"@id": patterns.Pattern} of a player's own attacks, ready to play."""
    me = fit_me(me, limits, allowed)
    out = {}
    for pattern_id, data in (me.get("own") or {}).items():
        m = measure(data)
        if m is not None:
            m.pattern.id = OWN + pattern_id
            out[OWN + pattern_id] = m.pattern
    return out
