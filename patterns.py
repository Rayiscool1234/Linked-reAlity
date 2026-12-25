"""Bullet patterns (step 14a): what an enemy's attack looks like, as data. bullets.py plays
them; battle.py picks which one an enemy uses.

Patterns come from two places: the game's own, in Assets/Patterns/ (every world can use
them: rain, ring, aimed, sweep, bounce), and a world's patterns/ folder. A world's pattern
with the same name as one of the game's replaces it in that world.

    patterns/<id>.json
    {
        "version": 1,               the format it's written in (15a): a game too old for it
                                    says the attack needs a newer version instead of breaking
        "name": "Slime storm",      shown to world makers (default: the file's name)
        "duration": 6,              seconds the attack lasts (1 to 20)
        "box": [280, 200],          the bullet box's width and height (80-600 by 80-260)
        "target": "one",            who a hit hurts: "one" (a random member of the party) or
                                    "all" (everyone standing)
        "state": "red",             (19a, format 2) the SOUL's state for the whole attack: "red"
                                    (free), "blue", "green", "yellow", "magenta", "orange" or
                                    "cyan" (soulstates.py says what each does)
        "direction": "down",        (19a, format 2) which way blue's gravity pulls ("down", "up",
                                    "left", "right"); it also turns magenta's lines (across for
                                    down and up) and the way yellow shoots (away from it)
        "start": [0.5, 0.5],        (19a) where the SOUL starts, across and down the box
        "spawners": [ ... ]         what makes bullets (1 to 32), each one:
        {
            "name": "Drops",        what the pattern editor calls it (optional)
            "start": 0.3,           seconds into the attack it starts
            "every": 0.5,           seconds between shots; leave it out for a single shot
            "times": 10,            how many shots at most (default: until "until")
            "until": 5.2,           when it stops (default: 0.8 seconds before the end)
            "from": "top",          where bullets appear:
                                      "top", "bottom", "left", "right"  just outside that edge
                                      "edges"   just outside a random edge
                                      "point"   at "x", "y"
                                      "soul"    in a ring "radius" pixels around the soul
                                      "random"  anywhere inside the box ("away": not within
                                                that many pixels of the soul)
            "x": 0.5, "y": 0.2,     where, across the box (0 = left/top, 1 = right/bottom);
                                    on an edge, only the one along it counts (default: random)
            "radius": 150,          "soul": how far from it
            "away": 70,             "random": how close to the soul they may appear
            "count": 1,             bullets per shot
            "line": false,          on an edge: spread evenly along it (instead of at random)
            "gap": 0,               with "line" or "soul": that many bullets in a row are
                                    left out at a random spot, so there's a way through
            "aim": 90,              which way they go: degrees (0 right, 90 down, 180 left,
                                    270 up), or "soul" (at it, where it is now), "center",
                                    "random". Default: away from the edge they start on,
                                    "soul" for "soul" and "point", "random" for "random"
            "spread": 0,            degrees across a shot's bullets (a fan); with "soul" the
                                    ring is always all the way round
            "jitter": 0,            up to this many degrees off, at random
            "speed": 150,           pixels a second
            "accel": 0,             speeding up (or down, below 0), pixels a second, a second
            "bounce": false,        bounce off the box's walls
            "life": 6,              seconds before a bullet goes away (gone sooner when it
                                    leaves the box far behind)
            "size": 6,              its radius in pixels: what has to touch the soul (2 to 40)
            "kind": "normal",       "normal"; "blue": only hurts while you move; "orange":
                                    only hurts while you stand still
            "color": "white",       a name (white, red, yellow, green, cyan, purple, pink) or
                                    "#rrggbb"; blue and orange bullets keep their colours
            "image": "bone",        a world's bullets/<name>.png, drawn twice its size and
                                    centred (it still hits as a circle of "size")
            "shape": "ball",        (19a) "ball", or "arrow": drawn as an arrow pointing the way
                                    it goes (for green's shield)
            "hp": 0,                (19a, format 2) a yellow SOUL's shots it takes to break (0:
                                    it can't be shot)
            "makes": "bullet",      (19a, format 2) "bullet", "platform" (for the blue state) or
                                    "switch" (touch it, or shoot it while yellow, to turn the
                                    yellow platforms on or off). Platforms and switches move
                                    like bullets (from, aim, speed...) but never hurt
            "platform": "green",    a platform's colour, which says what it does to you: green
                                    carries you, red slides out from under you, blue is a jump
                                    pad, orange falls once you land, cyan holds you still a
                                    moment, magenta is sticky (no jumping), yellow only holds
                                    you while it's on
            "width": 60,            a platform's length in pixels (20 to 300)
            "on_from": 2, "on_until": 4    a yellow platform is on between these seconds (and
                                    switches turn it on and off too)
        }
    }

(19d) "effects": [ ... ] (up to 32): what happens on screen at set times, each one:
    {"at": 1.5, "do": "shake", "strength": 6, "time": 0.3}
                            the whole screen shakes, "strength" pixels (1 to 20) for "time"
                            seconds (0.1 to 2)
    {"at": 2, "do": "flash", "color": "white", "time": 0.2}
                            the screen flashes a colour (a name above, or "#rrggbb") and
                            fades in "time" seconds (0.05 to 0.5). Two flashes are at least
                            half a second apart (a closer one is left out), so it never strobes
    {"at": 3, "do": "effect", "effect": "sparkles", "x": 0.5, "y": 0.5}
                            one of the game's effects (effects.py: sparkles, dust, smoke) at
                            x, y across and down the box (0 to 1; a little outside is fine)
Older games leave "effects" out and play the rest, so they don't need a newer format.

Platforms count only in the blue state: you land on them from above and jump up through
them. A pattern that uses format 2's settings says "version": 2, so an older game says it
needs a newer version instead of playing it wrong.

"x", "y", "aim", "speed", "size" and "jitter" can also be [low, high]: a random value in
that range, the same on every computer (the attack's seed). An enemy's strength (from its
attack, or set in its file) makes bullets faster and shots more frequent: speed times
(0.73 + 0.27 x strength), the time between shots divided by (0.6 + 0.4 x strength).
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from paths import ASSETS_DIR
from soulstates import DIRECTIONS, STATES

GAME_PATTERNS_DIR = ASSETS_DIR / "Patterns"
FORMAT_VERSION = 2        # pattern files this game can read (newer ones are refused); 19a: 2
NEWER_VERSION = "This attack needs a newer version of the game"
MAX_NAME = 40             # a pattern's name
MAX_SPAWNER_NAME = 24
MAX_FILE_BYTES = 64 * 1024
MAX_PATTERNS = 200
MAX_SPAWNERS = 32
MAX_COUNT = 40
DEFAULT_BOX = (280, 200)
BOX_MIN, BOX_MAX = (80, 80), (600, 260)
ORIGINS = ("top", "bottom", "left", "right", "edges", "point", "soul", "random")
KINDS = ("normal", "blue", "orange")
MAKES = ("bullet", "platform", "switch")          # (19a)
PLATFORMS = ("green", "red", "blue", "orange", "cyan", "magenta", "yellow")
SHAPES = ("ball", "arrow")
MAX_HP = 20
MAX_EFFECTS = 32          # (19d)
EVENTS = ("shake", "flash", "effect")
SCREEN_EFFECTS = ("sparkles", "dust", "smoke")   # (effects.EFFECTS, without needing pygame here)
FLASH_GAP = 0.5           # (19d) flashes at least this far apart: never a strobe
WHITE = (255, 255, 255)
BLUE = (40, 170, 255)
ORANGE = (255, 160, 40)
COLORS = {"white": WHITE, "red": (255, 70, 70), "yellow": (255, 230, 60), "green": (90, 230, 90),
          "cyan": (80, 230, 230), "purple": (190, 110, 255), "pink": (255, 130, 200)}
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


@dataclass
class Spawner:
    name: str = ""
    start: float = 0.3
    every: float | None = None       # None: one shot
    times: int | None = None         # None: until `until`
    until: float | None = None       # None: 0.8 seconds before the attack ends
    origin: str = "top"
    x: object = None          # a number, (low, high), or None (random)
    y: object = None
    radius: float = 150.0
    away: float = 0.0
    count: int = 1
    line: bool = False
    gap: int = 0
    aim: object = None        # degrees, (low, high), "soul", "center", "random", or None (the default)
    spread: float = 0.0
    jitter: object = 0.0
    speed: object = 150.0
    accel: float = 0.0
    bounce: bool = False
    life: float = 6.0
    size: object = 6
    kind: str = "normal"
    color: tuple = WHITE
    image: str | None = None
    shape: str = "ball"       # (19a)
    hp: int = 0
    makes: str = "bullet"
    platform: str = "green"
    width: float = 60.0
    on_from: float | None = None
    on_until: float | None = None


@dataclass
class Pattern:
    id: str
    name: str
    duration: float = 6.0
    box: tuple = DEFAULT_BOX
    target: str = "one"
    spawners: list = field(default_factory=list)
    world: bool = False       # from the world (not the game's own)
    state: str = "red"        # (19a) the SOUL's state
    direction: str = "down"
    start: tuple = (0.5, 0.5)
    effects: list = field(default_factory=list)   # (19d) [{"at", "do", ...}] in time order


class PatternBook:
    """The patterns a world can use: the game's, then the world's (which win). Problems
    found in the world's files go in `problems`."""

    def __init__(self, world_root=None):
        self.problems = []
        self.patterns = {}
        game_problems = []
        self.patterns.update(load_folder(GAME_PATTERNS_DIR, game_problems))
        for problem in game_problems:
            print(f"[patterns] the game's {problem}")
        if world_root is not None:
            root = Path(world_root)
            self.patterns.update(load_folder(root / "patterns", self.problems, images=root / "bullets", world=True))

    def __contains__(self, pattern_id):
        return pattern_id in self.patterns

    def get(self, pattern_id):
        return self.patterns.get(pattern_id)

    def names(self):
        return sorted(self.patterns)


def load_folder(folder, problems, images=None, world=False):
    """{id: Pattern} from a folder of .json files; problems are added to `problems`."""
    folder = Path(folder)
    if not folder.is_dir():
        return {}
    out = {}
    for path in sorted(folder.glob("*.json"))[:MAX_PATTERNS]:
        if not _ID.fullmatch(path.stem):
            continue
        where = f"patterns/{path.name}"
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("the file is too large")
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            problems.append(f"{where}: couldn't be read ({err})")
            continue
        pattern = parse_pattern(path.stem, data, problems, where, images)
        if pattern is not None:
            pattern.world = world
            out[pattern.id] = pattern
    return out


def parse_pattern(pattern_id, data, problems, where="pattern", images=None):
    """A Pattern from its JSON (a dict), or None if it can't be used at all. What's wrong
    is added to `problems`; small mistakes fall back to the defaults."""
    if not isinstance(data, dict):
        problems.append(f"{where}: it must be a JSON object")
        return None
    version = data.get("version", 1)
    if type(version) is not int or version < 1:
        problems.append(f"{where}: \"version\" must be a whole number")
    elif version > FORMAT_VERSION:
        problems.append(f"{where}: {NEWER_VERSION} (it's written in format {version}; this game reads "
                        f"up to {FORMAT_VERSION})")
        return None
    pattern = Pattern(pattern_id, data["name"][:MAX_NAME] if isinstance(data.get("name"), str) and data["name"].strip()
                      else pattern_id.replace("_", " ").title())
    pattern.duration = _number(data, "duration", 1, 20, 6.0, problems, where)
    if "box" in data:
        box = data["box"]
        if (isinstance(box, list) and len(box) == 2 and all(_is_number(v) for v in box)
                and BOX_MIN[0] <= box[0] <= BOX_MAX[0] and BOX_MIN[1] <= box[1] <= BOX_MAX[1]):
            pattern.box = (int(box[0]), int(box[1]))
        else:
            problems.append(f"{where}: \"box\" must be [width, height], {BOX_MIN[0]}-{BOX_MAX[0]} by "
                            f"{BOX_MIN[1]}-{BOX_MAX[1]}")
    if "target" in data:
        if data["target"] in ("one", "all"):
            pattern.target = data["target"]
        else:
            problems.append(f"{where}: \"target\" must be \"one\" or \"all\"")
    if "state" in data:   # (19a)
        if data["state"] in STATES:
            pattern.state = data["state"]
        else:
            problems.append(f"{where}: \"state\" must be one of {', '.join(STATES)}")
    if "direction" in data:
        if data["direction"] in DIRECTIONS:
            pattern.direction = data["direction"]
        else:
            problems.append(f"{where}: \"direction\" must be one of {', '.join(DIRECTIONS)}")
    if "start" in data:
        start = data["start"]
        if isinstance(start, list) and len(start) == 2 and all(_is_number(v) and 0 <= v <= 1 for v in start):
            pattern.start = (float(start[0]), float(start[1]))
        else:
            problems.append(f"{where}: \"start\" must be [across, down], each from 0 to 1")
    if "effects" in data:   # (19d)
        pattern.effects = _effects(data["effects"], problems, where)
    spawners = data.get("spawners")
    if not isinstance(spawners, list) or not spawners:
        problems.append(f"{where}: \"spawners\" must list 1 to {MAX_SPAWNERS} spawners")
        return None
    if len(spawners) > MAX_SPAWNERS:
        problems.append(f"{where}: at most {MAX_SPAWNERS} spawners; the rest are left out")
    for i, raw in enumerate(spawners[:MAX_SPAWNERS], 1):
        spawner = _spawner(raw, problems, f"{where} spawner {i}", images)
        if spawner is not None:
            pattern.spawners.append(spawner)
    if not pattern.spawners:
        return None
    return pattern


def _spawner(raw, problems, where, images):
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object")
        return None
    s = Spawner()
    if isinstance(raw.get("name"), str):
        s.name = raw["name"].strip()[:MAX_SPAWNER_NAME]
    s.start = _number(raw, "start", 0, 20, s.start, problems, where)
    if "every" in raw:
        s.every = _number(raw, "every", 0.05, 20, None, problems, where)
    if "times" in raw:
        times = raw["times"]
        if type(times) is int and 1 <= times <= 1000:
            s.times = times
        else:
            problems.append(f"{where}: \"times\" must be a whole number from 1 to 1000")
    if "until" in raw:
        s.until = _number(raw, "until", 0, 20, None, problems, where)
    if "from" in raw:
        if raw["from"] in ORIGINS:
            s.origin = raw["from"]
        else:
            problems.append(f"{where}: \"from\" must be one of {', '.join(ORIGINS)}")
    s.x = _maybe_range(raw, "x", -1, 2, None, problems, where)
    s.y = _maybe_range(raw, "y", -1, 2, None, problems, where)
    s.radius = _number(raw, "radius", 10, 600, s.radius, problems, where)
    s.away = _number(raw, "away", 0, 300, s.away, problems, where)
    if "count" in raw:
        if type(raw["count"]) is int and 1 <= raw["count"] <= MAX_COUNT:
            s.count = raw["count"]
        else:
            problems.append(f"{where}: \"count\" must be a whole number from 1 to {MAX_COUNT}")
    s.line = _flag(raw, "line", problems, where)
    s.bounce = _flag(raw, "bounce", problems, where)
    if "gap" in raw:
        if type(raw["gap"]) is int and 0 <= raw["gap"] < max(1, s.count):
            s.gap = raw["gap"]
        else:
            problems.append(f"{where}: \"gap\" must be a whole number below \"count\"")
    if "aim" in raw:
        aim = raw["aim"]
        if aim in ("soul", "center", "random"):
            s.aim = aim
        else:
            s.aim = _maybe_range(raw, "aim", -720, 720, None, problems, where,
                                 also='"soul", "center", "random", ')
    s.spread = _number(raw, "spread", 0, 360, s.spread, problems, where)
    s.jitter = _maybe_range(raw, "jitter", 0, 180, 0.0, problems, where)
    s.speed = _maybe_range(raw, "speed", 0, 1500, s.speed, problems, where)
    s.accel = _number(raw, "accel", -1500, 1500, s.accel, problems, where)
    s.life = _number(raw, "life", 0.1, 20, s.life, problems, where)
    s.size = _maybe_range(raw, "size", 2, 40, s.size, problems, where)
    if "kind" in raw:
        if raw["kind"] in KINDS:
            s.kind = raw["kind"]
        else:
            problems.append(f"{where}: \"kind\" must be \"normal\", \"blue\" or \"orange\"")
    if "color" in raw:
        color = raw["color"]
        if isinstance(color, str) and color.lower() in COLORS:
            s.color = COLORS[color.lower()]
        elif isinstance(color, str) and _HEX.fullmatch(color):
            s.color = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        else:
            problems.append(f"{where}: \"color\" must be a colour's name ({', '.join(COLORS)}) or \"#rrggbb\"")
    if s.kind == "blue":
        s.color = BLUE
    elif s.kind == "orange":
        s.color = ORANGE
    if "image" in raw:
        image = raw["image"]
        if not isinstance(image, str) or not _ID.fullmatch(image):
            problems.append(f"{where}: \"image\" must be a name (bullets/<name>.png)")
        elif images is None:
            problems.append(f"{where}: \"image\" only works in a world's patterns")
        elif not (Path(images) / f"{image}.png").is_file():
            problems.append(f"{where}: image '{image}' not found (bullets/{image}.png)")
        else:
            s.image = image
    if "shape" in raw:   # (19a)
        if raw["shape"] in SHAPES:
            s.shape = raw["shape"]
        else:
            problems.append(f"{where}: \"shape\" must be \"ball\" or \"arrow\"")
    if "hp" in raw:
        if type(raw["hp"]) is int and 0 <= raw["hp"] <= MAX_HP:
            s.hp = raw["hp"]
        else:
            problems.append(f"{where}: \"hp\" must be a whole number from 0 to {MAX_HP}")
    if "makes" in raw:
        if raw["makes"] in MAKES:
            s.makes = raw["makes"]
        else:
            problems.append(f"{where}: \"makes\" must be \"bullet\", \"platform\" or \"switch\"")
    if "platform" in raw:
        if raw["platform"] in PLATFORMS:
            s.platform = raw["platform"]
        else:
            problems.append(f"{where}: \"platform\" must be one of {', '.join(PLATFORMS)}")
    s.width = _number(raw, "width", 20, 300, s.width, problems, where)
    if "on_from" in raw:
        s.on_from = _number(raw, "on_from", 0, 20, None, problems, where)
    if "on_until" in raw:
        s.on_until = _number(raw, "on_until", 0, 20, None, problems, where)
    if s.until is not None and s.until < s.start:
        problems.append(f"{where}: \"until\" comes before \"start\", so it never shoots")
    return s


def _effects(raw, problems, where):
    """(19d) The pattern's shakes, flashes and effects, in time order."""
    if not isinstance(raw, list):
        problems.append(f"{where}: \"effects\" must be a list")
        return []
    if len(raw) > MAX_EFFECTS:
        problems.append(f"{where}: at most {MAX_EFFECTS} effects; the rest are left out")
    out = []
    for i, item in enumerate(raw[:MAX_EFFECTS], 1):
        at = f"{where} effect {i}"
        if not isinstance(item, dict) or item.get("do") not in EVENTS:
            problems.append(f"{at}: needs \"do\": {', '.join(EVENTS)}")
            continue
        event = {"do": item["do"], "at": _number(item, "at", 0, 20, None, problems, at)}
        if event["at"] is None:
            problems.append(f"{at}: needs \"at\", when it happens (seconds)")
            continue
        if item["do"] == "shake":
            event["strength"] = _number(item, "strength", 1, 20, 6.0, problems, at)
            event["time"] = _number(item, "time", 0.1, 2, 0.3, problems, at)
        elif item["do"] == "flash":
            event["time"] = _number(item, "time", 0.05, 0.5, 0.2, problems, at)
            color = item.get("color", "white")
            if isinstance(color, str) and color.lower() in COLORS:
                event["color"] = color.lower()
                event["rgb"] = COLORS[color.lower()]
            elif isinstance(color, str) and _HEX.fullmatch(color):
                event["color"] = color.lower()
                event["rgb"] = tuple(int(color[k:k + 2], 16) for k in (1, 3, 5))
            else:
                problems.append(f"{at}: \"color\" must be a colour's name ({', '.join(COLORS)}) or \"#rrggbb\"")
                event["color"], event["rgb"] = "white", WHITE
        else:
            if item.get("effect") not in SCREEN_EFFECTS:
                problems.append(f"{at}: \"effect\" must be one of {', '.join(SCREEN_EFFECTS)}")
                continue
            event["effect"] = item["effect"]
            event["x"] = _number(item, "x", -0.5, 1.5, 0.5, problems, at)
            event["y"] = _number(item, "y", -0.5, 1.5, 0.5, problems, at)
        out.append(event)
    out.sort(key=lambda e: e["at"])
    kept, last_flash = [], None
    for event in out:
        if event["do"] == "flash":
            if last_flash is not None and event["at"] - last_flash < FLASH_GAP:
                problems.append(f"{where}: the flash at {event['at']:g}s is left out: flashes must be at least "
                                f"{FLASH_GAP:g} seconds apart, so it never strobes")
                continue
            last_flash = event["at"]
        kept.append(event)
    return kept


def needs_format_2(data):
    """(19a) Does this pattern's JSON use what an older game can't play (a state, a direction,
    platforms, switches, bullets that can be shot)? Then it's saved as "version": 2."""
    if not isinstance(data, dict):
        return False
    if data.get("state", "red") != "red" or data.get("direction", "down") != "down":
        return True
    return any(isinstance(s, dict) and (s.get("makes", "bullet") != "bullet" or s.get("hp", 0))
               for s in data.get("spawners") or [])


# --- Reading values ---

def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number(raw, key, low, high, default, problems, where):
    if key not in raw:
        return default
    value = raw[key]
    if _is_number(value) and low <= value <= high:
        return float(value)
    problems.append(f"{where}: \"{key}\" must be a number from {low} to {high}")
    return default


def _maybe_range(raw, key, low, high, default, problems, where, also=""):
    """A number, or [low, high] for a random one in between."""
    if key not in raw:
        return default
    value = raw[key]
    if _is_number(value) and low <= value <= high:
        return float(value)
    if (isinstance(value, list) and len(value) == 2 and all(_is_number(v) and low <= v <= high for v in value)
            and value[0] <= value[1]):
        return float(value[0]), float(value[1])
    problems.append(f"{where}: \"{key}\" must be {also}a number from {low} to {high}, or [low, high]")
    return default


def _flag(raw, key, problems, where):
    if key not in raw:
        return False
    if isinstance(raw[key], bool):
        return raw[key]
    problems.append(f"{where}: \"{key}\" must be true or false")
    return False
