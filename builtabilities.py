"""(19f.2) Abilities people build themselves, for a SOUL of a colour of their own. Only what they
are and what they cost: no rules of a battle and no pygame (battle.py and duel.py play them
out, soulsmenu.py and souleditor.py make them, soullib.py keeps them).

An ability, as JSON (clean() checks it; unknown and repeated parts are left out):

    {
        "name": "Glimmer",
        "parts": [                       what it does, each part once, as many as fit
            {"part": "heal", "step": 1},                            step: 1 to 3, how strong
            {"part": "swift", "step": 1, "turns": 2, "all": true}   turns (1 to 3) for the ones that
        ],                               last; all: everyone on your side, or every enemy
        "drawbacks": ["hp"],             hp, hurt, once: each makes it cheaper
        "effect": "sparkles",            how it looks (EFFECTS) and sounds (SOUNDS)
        "sound": "intro_blip",
        "line": "{name} glows!",         what the battle says ({name}: who used it, {enemy})
        "words": "A small light."        its maker's own words about it
        "credit": "Rae #12ab"            who made it first, when it came from someone else
    }

The parts (PARTS), in four groups: your side's attack and defence and the enemies' (power, guard,
weaken, expose), healing (heal, regen), the SOUL in the box (swift, tiny, shield) and enemies
(damage, tired, mercy). The game works out its price, in % of the TP bar, from the parts: a
stronger step, more turns and reaching everyone cost more. Over 100 it's too powerful to use,
unless a server lets those through at 100.

    cost(ability)                    the price, however high
    built = make(ability, rules)     an abilities.Ability to use: its .tp, .target, .parts, and
                                     .reason, why it can't be used here ("" when it can)
    facts(ability)                   what it really does, in words
    STARTER                          what a SOUL of your own colour has before you build one

A server's limits (Rules; serverrules.py's "built"): no built abilities at all, a highest price,
parts that don't work there (an ability goes on without them, and without their price), none
in battles between players, and whether the ones over 100% may be used, at 100%.
"""
import math
from dataclasses import dataclass
from typing import Any

from abilities import BUILT, Ability

BUILT_ID = "built"            # its id among someone's abilities (abilities.abilities_of)
MAX_NAME, MAX_LINE, MAX_WORDS, MAX_CREDIT = 20, 70, 80, 40
TURNS = 3
FLOOR = 10                    # no ability is cheaper than this
TOO_MUCH = 100
EVERYONE = 1.7                # what reaching everyone does to a part's price
HP_SHARE = 0.2                # the "hp" drawback: this much of your max HP
HURT_TURNS = 2                # the "hurt" one: this turn and the next
STEP_NAMES = ("Weak", "Medium", "Strong")
LONGER = (1.0, 1.5, 1.9)      # a part's price for 1, 2 and 3 turns
HEAL_LONGER = (1.0, 1.9, 2.7)


@dataclass(frozen=True)
class Part:
    id: str
    name: str
    group: str
    foe: bool                 # for enemies (or for your side)
    lasts: bool               # goes on for 1 to 3 turns
    prices: tuple             # at each step, for one turn and one target
    help: str                 # what it does, for the builder
    after: bool = False       # it matters on your next turns: it lasts one turn more, counting this one


PARTS = {p.id: p for p in (
    Part("power", "Attack up", "Stats", False, True, (12, 20, 30), "Raises AT, for attacks and other abilities, on the next turns.", True),
    Part("guard", "Defence up", "Stats", False, True, (6, 9, 14), "Takes less damage from every hit."),
    Part("weaken", "Enemy attack down", "Stats", True, True, (6, 10, 15), "The enemy's hits do less damage."),
    Part("expose", "Enemy defence down", "Stats", True, True, (8, 13, 20), "Everything that hits the enemy does more, this turn and the next ones.", True),
    Part("heal", "Heal", "Healing", False, False, (16, 26, 40), "Gives HP back right away."),
    Part("regen", "Heal over time", "Healing", False, True, (7, 11, 16), "Gives a little HP back at the end of each turn."),
    Part("swift", "Faster SOUL", "SOUL", False, True, (8, 13, 18), "The SOUL moves faster in the box."),
    Part("tiny", "Smaller SOUL", "SOUL", False, True, (8, 13, 20), "The SOUL is smaller in the box, so it's easier to dodge."),
    Part("shield", "Shield", "SOUL", False, False, (12, 20, 27), "The first hits of this turn do nothing."),
    Part("damage", "Damage", "Enemies", True, False, (18, 33, 55), "Hits right away. No enemy is weak to it or resists it."),
    Part("tired", "TIRED", "Enemies", True, False, (13, 25, 38), "Fills the TIRED bar. Between players: their attacks are weaker this turn."),
    Part("mercy", "Mercy", "Enemies", True, False, (10, 18, 28), "Gives mercy. Between players: their attacks are weaker this turn."),
)}
GROUPS = ("Stats", "Healing", "SOUL", "Enemies")
DAMAGE = (1.0, 1.8, 2.8)      # this many times your AT
HEAL = (0.25, 0.4, 0.6)       # of someone's max HP
TIRED = (25, 50, 75)
MERCY = (15, 30, 45)
SHIELD = (1, 2, 3)            # hits

DRAWBACKS: Any = {                 # id: (name, what it does, what it does to the price)
    "hp": ("Costs HP", f"Using it takes {round(HP_SHARE * 100)}% of your max HP (you need more than that).", 0.75),
    "hurt": ("Takes more damage", "You take 50% more damage until the end of your next turn.", 0.8),
    "once": ("Once per battle", "It works once in each battle.", 0.65),
}
EFFECTS = {"none": "None", "sparkles": "Sparkles", "dust": "Dust", "smoke": "Smoke", "flash": "A flash", "shake": "A shake"}
SOUNDS = {"none": "None", "intro_hit": "Hit", "intro_whoosh": "Whoosh", "intro_blip": "Blip", "intro_fly": "Fly by",
          "hurt": "Ouch", "break": "Shatter", "click": "Click"}
STARTER = {"name": "Glimmer", "parts": [{"part": "heal", "step": 1}, {"part": "swift", "step": 1, "turns": 1}],
           "drawbacks": [], "effect": "sparkles", "sound": "intro_blip", "line": "", "words": ""}


# --- Checking one ---

def _words(value: Any, limit, keep=()):
    """One line of plain text: no markup, nothing the text box would read as its own."""
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    for i, word in enumerate(keep):   # ({name} and {enemy} are let through)
        value = value.replace(word, chr(1 + i))
    value = "".join(c for c in value if c not in "[]{}\\" and (c.isprintable() or c in "\x01\x02"))
    value = " ".join(value.split())
    for i, word in enumerate(keep):
        value = value.replace(chr(1 + i), word)
    return value[:limit].rstrip()


def clean(value: Any):
    """An ability as it's kept, from a file, another player or a server: checked, its parts in
    order. None if it isn't one."""
    if not isinstance(value, dict):
        return None
    found = {}
    parts: Any = value.get("parts") if isinstance(value.get("parts"), list) else []
    for raw in parts:
        part = PARTS.get(raw["part"]) if isinstance(raw, dict) and isinstance(raw.get("part"), str) else None
        if part is None or part.id in found:
            continue
        out = {"part": part.id, "step": _whole(raw.get("step"), 1, 3)}
        if part.lasts:
            out["turns"] = _whole(raw.get("turns"), 1, TURNS)
        if isinstance(raw.get("all"), bool) and raw["all"]:
            out["all"] = True
        found[part.id] = out
    drawbacks: Any = value.get("drawbacks") if isinstance(value.get("drawbacks"), list) else []
    effect, sound, credit = value.get("effect"), value.get("sound"), _words(value.get("credit"), MAX_CREDIT)
    return {"name": _words(value.get("name"), MAX_NAME) or "Ability",
            "parts": [found[p] for p in PARTS if p in found],
            "drawbacks": [d for d in DRAWBACKS if d in drawbacks],
            "effect": effect if isinstance(effect, str) and effect in EFFECTS else "none",
            "sound": sound if isinstance(sound, str) and sound in SOUNDS else "none",
            "line": _words(value.get("line"), MAX_LINE, ("{name}", "{enemy}")),
            "words": _words(value.get("words"), MAX_WORDS),
            **({"credit": credit} if credit else {})}


def _whole(value, low, high):
    return max(low, min(high, value)) if type(value) is int else low


# --- What it costs ---

def part_cost(part):
    """One part's share of the price (before drawbacks), not rounded."""
    what = PARTS[part["part"]]
    price = what.prices[part["step"] - 1]
    if what.lasts:
        price *= (HEAL_LONGER if what.id == "regen" else LONGER)[part.get("turns", 1) - 1]
    return price * (EVERYONE if part.get("all") else 1.0)


def cost(ability, off=()):
    """The price in % of the TP bar, however high (0: it does nothing). off: parts left out."""
    total = sum(part_cost(p) for p in ability["parts"] if p["part"] not in off)
    if not total:
        return 0
    for drawback in ability["drawbacks"]:
        total *= DRAWBACKS[drawback][2]
    return max(FLOOR, math.floor(total + 0.5))


# --- A server's limits ---

@dataclass
class Rules:
    on: bool = True           # built abilities work here at all
    most: int = TOO_MUCH      # the highest price that may be used
    off: tuple = ()           # parts that don't work here
    duels: bool = True        # they work in battles between players
    strong: bool = False      # ones over 100% may be used, at 100%

    @property
    def default(self):
        return self == Rules()

    def to_dict(self):
        """Only what's changed (serverrules.py keeps it this way)."""
        out = {}
        for key, usual in (("on", True), ("most", TOO_MUCH), ("off", ()), ("duels", True), ("strong", False)):
            value = getattr(self, key)
            if value != usual:
                out[key] = list(value) if key == "off" else value
        return out


def rules_from(value, problems=None):
    """Rules from JSON; what can't be read is as usual (and said in problems)."""
    rules, say = Rules(), (problems.append if problems is not None else lambda words: None)
    if value is None:
        return rules
    if not isinstance(value, dict):
        say('"battles": "built" must be an object')
        return rules
    for key in ("on", "duels", "strong"):
        if isinstance(value.get(key, getattr(rules, key)), bool):
            setattr(rules, key, value.get(key, getattr(rules, key)))
        else:
            say(f'"battles": "built": "{key}" must be true or false')
    most = value.get("most", TOO_MUCH)
    if type(most) is int and FLOOR <= most <= TOO_MUCH:
        rules.most = most
    else:
        say(f'"battles": "built": "most" must be a whole number from {FLOOR} to {TOO_MUCH}')
    off = value.get("off", [])
    if isinstance(off, list) and all(isinstance(p, str) for p in off):
        rules.off = tuple(p for p in PARTS if p in off)
    else:
        say('"battles": "built": "off" must be a list of parts')
    return rules


# --- One to use ---

@dataclass(frozen=True, eq=False)
class Built(Ability):
    data: dict | None = None         # as clean() keeps it
    parts: tuple = ()         # its parts that work here, in the order they happen
    drawbacks: tuple = ()
    reason: str = ""          # why it can't be used here
    words: str = ""           # its maker's own
    effect: str = "none"
    sound: str = "none"


def make(ability, rules=None, colour=(255, 255, 255), duel=False):
    """The Ability it is where these rules hold, or None where built ones don't work at all."""
    rules = rules or Rules()
    if ability is None or not rules.on or (duel and not rules.duels):
        return None
    parts = tuple(p for p in ability["parts"] if p["part"] not in rules.off)
    price, reason = cost(ability, rules.off), ""
    if not parts:
        reason = "What it does is turned off here." if ability["parts"] else "It doesn't do anything yet."
    elif price > TOO_MUCH and not rules.strong:
        reason = f"Too powerful: {price}% TP. The most is {TOO_MUCH}%."
    price = min(price, TOO_MUCH)
    if not reason and price > rules.most:
        reason = f"It costs {price}% TP, and the most here is {rules.most}%."
    here = dict(ability, parts=list(parts))
    aimed = any(PARTS[p["part"]].foe and not p.get("all") for p in parts)
    parts = tuple(sorted(parts, key=lambda p: p["part"] != "damage"))   # (its hit comes first: nothing else in it helps that)
    return Built(BUILT_ID, ability["name"], price, BUILT_ID, "foe" if aimed else "none", facts(here, duel), facts(here, True),
                 colour=colour, data=ability, parts=parts, drawbacks=tuple(ability["drawbacks"]), reason=reason,
                 words=ability["words"], effect=ability["effect"], sound=ability["sound"])


# --- Words ---

def _percent(share):
    return f"{round(share * 100)}%"


def _turns(part):
    n = part.get("turns", 1)
    return f"for {n} turn{'s' if n != 1 else ''}"


def part_words(part, duel=False):
    """What a part does, in a few words."""
    kind, i, every = part["part"], part["step"] - 1, part.get("all", False) and not duel
    you, your = ("everyone", "everyone's") if every else ("you", "your")
    foe, foes = ("every enemy", "every enemy's") if every else ("them", "their") if duel else ("an enemy", "an enemy's")
    if kind == "power":
        return f"{your} attack +{_percent(BUILT['power'][i] - 1)} {_turns(part)}"
    if kind == "guard":
        return f"{you} take{'s' if every else ''} {_percent(1 - BUILT['guard'][i])} less damage {_turns(part)}"
    if kind == "weaken":
        return f"{foes} hits do {_percent(1 - BUILT['weaken'][i])} less {_turns(part)}"
    if kind == "expose":
        return f"{foe} take{'' if duel and not every else 's'} {_percent(BUILT['expose'][i] - 1)} more damage {_turns(part)}" \
            if not duel else f"they take {_percent(BUILT['expose'][i] - 1)} more damage {_turns(part)}"
    if kind == "heal":
        return f"heals {you} by {_percent(HEAL[i])} of {'their' if every else 'your'} HP"
    if kind == "regen":
        when = "at the end of this turn" if part.get("turns", 1) == 1 else f"each turn {_turns(part)}"
        return f"heals {you} by {_percent(BUILT['regen'][i])} {when}"
    if kind == "swift":
        return f"{your} SOUL is {_percent(BUILT['swift'][i] - 1)} faster {_turns(part)}"
    if kind == "tiny":
        return f"{your} SOUL is {_percent(1 - BUILT['tiny'][i])} smaller {_turns(part)}"
    if kind == "shield":
        hits = SHIELD[i]
        return f"the first {'hit' if hits == 1 else f'{hits} hits'} on {you} do{'es' if hits == 1 else ''} nothing this turn"
    if kind == "damage":
        return f"{('a light', 'a strong', 'a huge')[i]} hit on {foe}"
    if duel:   # (tired, mercy: nothing like them between players)
        return f"their hits do {_percent(1 - BUILT['weaken'][i])} less this turn"
    if kind == "tired":
        return f"{foe} gets +{TIRED[i]}% TIRED"
    return f"{foe} gets +{MERCY[i]}% mercy"


def facts(ability, duel=False):
    """What it really does: "Heals you by 25% of your HP. Your SOUL is 20% faster for 1 turn.\""""
    said = list(dict.fromkeys(part_words(p, duel) for p in ability["parts"]))
    if "hp" in ability["drawbacks"]:
        said.append(f"it costs {_percent(HP_SHARE)} of your HP")
    if "hurt" in ability["drawbacks"]:
        said.append("you take 50% more damage until your next turn ends")
    if "once" in ability["drawbacks"]:
        said.append("once per battle")
    return " ".join(s[0].upper() + s[1:] + "." for s in said)


def battle_line(ability, name, enemy):
    """What the battle says as it's used."""
    line = ability["line"].replace("{name}", name).replace("{enemy}", enemy)
    return "* " + (line or f"{name} used {ability['name']}!")


def pages(sentences, limit=95):
    """Short sentences put together into as few lines of the text box as they fit in."""
    out = []
    for sentence in sentences:
        if out and len(out[-1]) + 1 + len(sentence) <= limit:
            out[-1] += " " + sentence
        else:
            out.append(sentence)
    return ["* " + page for page in out]
