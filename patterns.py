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
            "image": "bone"         a world's bullets/<name>.png, drawn twice its size and
                                    centred (it still hits as a circle of "size")
        }
    }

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

GAME_PATTERNS_DIR = ASSETS_DIR / "Patterns"
FORMAT_VERSION = 1        # pattern files this game can read (newer ones are refused)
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
    every: float = None       # None: one shot
    times: int = None         # None: until `until`
    until: float = None       # None: 0.8 seconds before the attack ends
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
    image: str = None


@dataclass
class Pattern:
    id: str
    name: str
    duration: float = 6.0
    box: tuple = DEFAULT_BOX
    target: str = "one"
    spawners: list = field(default_factory=list)
    world: bool = False       # from the world (not the game's own)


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
    pattern = Pattern(pattern_id, data.get("name")[:MAX_NAME] if isinstance(data.get("name"), str) and data["name"].strip()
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
    if s.until is not None and s.until < s.start:
        problems.append(f"{where}: \"until\" comes before \"start\", so it never shoots")
    return s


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
        return (float(value[0]), float(value[1]))
    problems.append(f"{where}: \"{key}\" must be {also}a number from {low} to {high}, or [low, high]")
    return default


def _flag(raw, key, problems, where):
    if key not in raw:
        return False
    if isinstance(raw[key], bool):
        return raw[key]
    problems.append(f"{where}: \"{key}\" must be true or false")
    return False
