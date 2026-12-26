"""What has happened in a world: story flags, items, stats and things that happen once.

    state = GameState(rules)           # rules: the world's stats.json (stats.py); optional
    state.set("met_pip", True);  state.add("coins", 5)
    state.give("battery");  state.count("battery") -> 1;  state.take("battery") -> True
    state.stat("hp");  state.change("money", add=25);  state.heal(8);  state.equip("sword")
    state.check(compile_condition("coins >= 5"))
    state.fill("You have {coins} coins and {item:battery} batteries.")

Conditions, used by scripts and by an object's "if" property in Tiled:
    "met_pip"              the flag is set (true, a number other than 0, or some text)
    "!met_pip"             it isn't
    "coins >= 5"           compare with  ==  !=  >  >=  <  <=  and a number, true/false or a word
    "item:battery"         you have at least one;  "item:battery >= 2" checks how many
    "stat:money >= 20"     a stat: lv, hp, max_hp, at, df, exp, money (at and df include
                           equipment), or weapon / armor ("stat:weapon == sword", "!stat:armor")
  and in script files, also:
    {"not": ...}   {"all": [...]}   {"any": [...]}   {"chance": 0.25}
    "companion:susie"      (20b) that companion is with you (companions.py)
A flag that was never set counts as 0 (false).

Text can show values: {coins} is a flag's value, {item:battery} how many you have,
{stat:hp} a stat ({stat:weapon} is the weapon's name), and {{ is a literal {.
Everything here can be saved with to_dict() and restored with from_dict(), which
step 8 (saves) will use.

Equipped weapons and armor are not in `items`: equipping one takes it out of the bag
and puts whatever it replaces back in, as in Undertale.

On a server with rules (serverrules.py), state.limit(limits) applies them: items that
aren't allowed are taken away and can't be picked up, stats that are "off" stop
changing, and capped stats and flags stay at or under their cap.
"""
import random
import re
from typing import Any

MAX_FLAGS = 2000
MAX_ITEMS = 500
MAX_ITEM_COUNT = 9999
MAX_TEXT_VALUE = 200
NUMBER_LIMIT = 1_000_000_000
STAT_LIMIT = 999_999
MAX_LV = 999

NUMBER_STATS = ("lv", "hp", "max_hp", "at", "df", "exp", "money")
SLOTS = ("weapon", "armor")
DEFAULT_START = {"lv": 1, "max_hp": 20, "at": 10, "df": 10, "exp": 0, "money": 0,
                 "weapon": None, "armor": None}

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CONDITION = re.compile(
    r"\s*(!)?\s*(item:|stat:|companion:)?([A-Za-z0-9_-]{1,64})\s*(?:(==|!=|>=|<=|>|<)\s*(\S(?:.*\S)?))?\s*")
_FILL = re.compile(r"\{\{|\{(item:|stat:)?([A-Za-z0-9_-]{1,64})}")


class _NoRules:
    """Used when a world has no stats.json: default stats, no levels, items give no bonuses."""
    start = DEFAULT_START
    levels = ()
    growth = {}

    @staticmethod
    def bonus(_item, _stat):
        return 0

    @staticmethod
    def slot(_item) -> Any:
        return None

    @staticmethod
    def name(item):
        return item


class _NoCrew:
    """(20b) The companions of someone in a world without any (or of a companion)."""
    here = ()
    members: dict = {}
    off = False

    def __bool__(self):
        return False

    @staticmethod
    def get(_cid) -> Any:
        return None

    has = recruit = dismiss = bring = to_reserve = get

    @staticmethod
    def active(_places) -> list:
        return []

    waiting = gain = active

    def heal(self):
        pass

    def limit(self, limits):
        pass

    def read(self, data):
        pass


class ConditionError(Exception):
    """A condition that can't be understood. The message says what's wrong."""


class GameState:
    def __init__(self, rules=None):
        """rules: a world's stat rules (stats.StatRules); None = the defaults."""
        self.rules = rules if rules is not None else _NoRules()
        self.limits = None    # a server's rules (serverrules.Limits), set by limit()
        self.flags = {}
        self.items = {}       # item id -> count, in the order they were first picked up
        self.once = set()     # triggers that have already run ("room:object")
        start = self.rules.start
        self.stats: Any = {name: start.get(name, DEFAULT_START[name])
                           for name in NUMBER_STATS if name != "hp"}
        self.stats["hp"] = self.stats["max_hp"]
        self.equipped: dict = {slot: None for slot in SLOTS}
        for slot in SLOTS:
            item: Any = start.get(slot)
            if item and self.rules.slot(item) == slot:
                self.equipped[slot] = item
        book = getattr(self.rules, "companions", None)
        self.crew: Any = book.crew(self) if book is not None else _NoCrew()   # (20b: companions.py)

    # --- Flags ---

    def get(self, flag):
        return self.flags.get(flag, 0)

    def set(self, flag, value: Any = True):
        if not _ID.fullmatch(str(flag)):
            return
        if flag not in self.flags and len(self.flags) >= MAX_FLAGS:
            return
        value = _clean_value(value)
        if self.limits is not None:
            off, cap = self.limits.flag_limit(flag)
            if off:
                return
            if cap is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
                value = min(value, cap)
        self.flags[flag] = value

    def add(self, flag, amount=1):
        current = self.get(flag)
        if isinstance(current, bool) or not isinstance(current, (int, float)):
            current = 0
        self.set(flag, current + amount)

    # --- Items ---

    def count(self, item):
        return self.items.get(item, 0)

    def give(self, item, count=1):
        if not _ID.fullmatch(str(item)) or count <= 0:
            return
        if self.limits is not None and not self.limits.item_allowed(item):
            self.limits.refused(item)
            return
        if item not in self.items and len(self.items) >= MAX_ITEMS:
            return
        self.items[item] = min(self.count(item) + int(count), MAX_ITEM_COUNT)

    def take(self, item, count=1):
        """Remove items. Returns False (and takes nothing) if there aren't enough."""
        if count <= 0 or self.count(item) < count:
            return False
        left = self.count(item) - int(count)
        if left:
            self.items[item] = left
        else:
            del self.items[item]
        return True

    # --- Stats and equipment ---

    def stat(self, name):
        """A stat's value as the player sees it: AT and DF include equipment bonuses.
        "weapon" and "armor" give the equipped item's id, or "" if none."""
        if name in SLOTS:
            return self.equipped[name] or ""
        value = self.stats.get(name, 0)
        if name in ("at", "df"):
            value += self.bonus(name)
        return value

    def bonus(self, name):
        """How much AT or DF the equipped weapon and armor add."""
        return sum(self.rules.bonus(item, name) for item in self.equipped.values() if item)

    def change(self, name, add=None, set_to=None):
        """Change a number stat (add to it, or set it), keeping it in range.
        EXP that crosses the next level raises LV (see stats.json "levels")."""
        if name not in NUMBER_STATS:
            return
        off, cap = self.limits.stat_limit(name) if self.limits is not None else (False, None)
        if off:
            return
        value = self.stats[name] if set_to is None else set_to
        if add is not None:
            value += add
        if not isinstance(value, (int, float)) or value != value:
            return
        low, high = {"lv": (1, MAX_LV), "max_hp": (1, STAT_LIMIT), "hp": (0, self.stats["max_hp"]),
                     "at": (-STAT_LIMIT, STAT_LIMIT), "df": (-STAT_LIMIT, STAT_LIMIT)
                     }.get(name, (0, STAT_LIMIT))
        if cap is not None:
            high = max(low, min(high, cap))
        self.stats[name] = int(max(low, min(high, value)))
        if name == "max_hp":
            self.stats["hp"] = min(self.stats["hp"], self.stats["max_hp"])
        elif name == "exp":
            self._level_up()

    def heal(self, amount=None):
        """Restore HP (all of it if amount is None). Returns how much was restored."""
        before: Any = self.stats["hp"]
        self.change("hp", set_to=self.stats["max_hp"] if amount is None else before + amount)
        return self.stats["hp"] - before

    def next_level(self):
        """EXP still needed for the next LV, or None at the top level (or with no levels)."""
        lv: Any
        levels, lv = self.rules.levels, self.stats["lv"]
        if lv - 1 < len(levels):
            return max(0, levels[lv - 1] - self.stats["exp"])
        return None

    def _level_up(self):
        levels, growth = self.rules.levels, self.rules.growth
        top: Any = MAX_LV
        if self.limits is not None:
            off, cap = self.limits.stat_limit("lv")
            top = self.stats["lv"] if off else min(MAX_LV, cap if cap is not None else MAX_LV)
        while (self.stats["lv"] - 1 < len(levels) and self.stats["lv"] < top
               and self.stats["exp"] >= levels[self.stats["lv"] - 1]):
            self.stats["lv"] += 1
            for name in ("max_hp", "at", "df"):
                if growth.get(name):
                    self.change(name, add=growth[name])
            if growth.get("max_hp", 0) > 0:
                self.change("hp", add=growth["max_hp"])

    def equip(self, item):
        """Wear a weapon or armor from the bag. What it replaces goes back in the bag.
        Returns True if it worked (the item is carried, and is a weapon or armor)."""
        slot = self.rules.slot(item)
        if slot is None or not self.take(item):
            return False
        old = self.equipped[slot]
        self.equipped[slot] = item
        if old:
            self.give(old)
        return True

    def limit(self, limits):
        """Apply a server's rules (serverrules.Limits; None lifts them). What's already
        here is brought in line: items that aren't allowed are taken away (and reported),
        and stats and flags over a cap come down to it."""
        self.limits = limits
        if limits is None:
            return
        for slot in SLOTS:
            item = self.equipped[slot]
            if item and not limits.item_allowed(item):
                self.equipped[slot] = None
                limits.refused(item)
        for item in list(self.items):
            if not limits.item_allowed(item):
                del self.items[item]
                limits.refused(item)
        for name in ("lv", "exp", "max_hp", "at", "df", "money"):
            _off, cap = limits.stat_limit(name)
            if cap is not None and self.stats[name] > cap:
                self.stats[name] = max(1 if name in ("lv", "max_hp") else cap, cap)
        self.stats["hp"] = min(self.stats["hp"], self.stats["max_hp"])
        for flag, value in list(self.flags.items()):
            _off, cap = limits.flag_limit(flag)
            if cap is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
                self.flags[flag] = min(value, cap)
        self.crew.limit(limits)   # (20b)

    # --- Conditions and text ---

    def check(self, condition):
        """True if a compiled condition (see compile_condition) holds. None counts as true."""
        return True if condition is None else bool(condition(self))

    def fill(self, text):
        """Put flag values and item counts into text: {coins}, {item:battery}, {{ for {."""
        def value(match):
            if match.group(0) == "{{":
                return "{"
            prefix, name = match.group(1), match.group(2)
            if prefix == "item:":
                return str(self.count(name))
            if prefix == "stat:":
                if name in SLOTS:
                    return self.rules.name(self.equipped[name]) if self.equipped[name] else ""
                return str(self.stat(name)) if name in NUMBER_STATS else match.group(0)
            v = self.get(name)
            if isinstance(v, bool):
                return "true" if v else "false"
            if isinstance(v, float) and v.is_integer():
                return str(int(v))
            return str(v)
        return _FILL.sub(value, str(text))

    # --- Saving ---

    def to_dict(self):
        return {"flags": dict(self.flags), "items": dict(self.items), "once": sorted(self.once),
                "stats": dict(self.stats), "equipped": dict(self.equipped),
                **({"companions": self.crew.to_list()} if self.crew else {})}   # (20b)

    @classmethod
    def from_dict(cls, data, rules=None):
        """Rebuild from to_dict() output. Anything invalid is skipped, never trusted."""
        state = cls(rules)
        data = data if isinstance(data, dict) else {}
        flags: Any = data.get("flags") if isinstance(data.get("flags"), dict) else {}
        value: Any
        for name, value in list(flags.items())[:MAX_FLAGS]:
            if isinstance(value, (bool, int, float, str)):
                state.set(name, value)
        items: Any = data.get("items") if isinstance(data.get("items"), dict) else {}
        for name, count in list(items.items())[:MAX_ITEMS]:
            if type(count) is int:
                state.give(name, count)
        once: Any = data.get("once") if isinstance(data.get("once"), list) else []
        state.once = {x for x in once[:10000] if isinstance(x, str) and len(x) <= 200}
        stats: Any = data.get("stats") if isinstance(data.get("stats"), dict) else {}
        for name in ("lv", "max_hp", "at", "df", "money", "hp"):  # hp after max_hp
            if type(stats.get(name)) is int:
                state.change(name, set_to=stats[name])
        if type(stats.get("exp")) is int:  # set directly: LV was saved as it was
            state.stats["exp"] = max(0, min(STAT_LIMIT, stats["exp"]))
        equipped: Any = data.get("equipped") if isinstance(data.get("equipped"), dict) else {}
        slot: Any
        for slot in SLOTS:
            if slot in equipped:
                item: Any = equipped[slot]
                ok = item is None or (isinstance(item, str) and _ID.fullmatch(item)
                                      and state.rules.slot(item) == slot)
                if ok:
                    state.equipped[slot] = item
        state.crew.read(data.get("companions"))   # (20b)
        return state


def compile_condition(raw):
    """Turn a condition (string or JSON object) into a function of GameState.
    Raises ConditionError with a readable reason if it can't be understood."""
    if isinstance(raw, bool):
        return lambda state, v=raw: v
    if isinstance(raw, str):
        return _compile_text(raw)
    if isinstance(raw, dict) and len(raw) == 1:
        (key, value), = raw.items()
        if key == "not":
            inner = compile_condition(value)
            return lambda state: not inner(state)
        if key in ("all", "any"):
            if not isinstance(value, list) or not value:
                raise ConditionError(f'"{key}" needs a list of conditions')
            parts = [compile_condition(v) for v in value]
            combine = all if key == "all" else any
            return lambda state: combine(p(state) for p in parts)
        if key == "chance":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ConditionError('"chance" must be a number from 0 to 1')
            return lambda state: random.random() < value
    raise ConditionError(f"{raw!r} isn't a condition. Use text like \"met_pip\", "
                         "\"!met_pip\", \"coins >= 5\" or \"item:key\", or "
                         "{\"not\"|\"all\"|\"any\"|\"chance\": ...}")


def _compile_text(text):
    match = _CONDITION.fullmatch(text)
    if not match:
        raise ConditionError(f"{text!r} isn't a condition (try \"flag\", \"!flag\", "
                             "\"flag >= 3\" or \"item:name\")")
    raw_value: Any
    negate, prefix, name, op, raw_value = match.groups()
    if prefix == "stat:" and name not in NUMBER_STATS + SLOTS:
        raise ConditionError(f"{text!r}: there's no stat '{name}' (stats: "
                             f"{', '.join(NUMBER_STATS + SLOTS)})")
    value = None
    if raw_value is not None and raw_value[0] in "<>=!":
        raise ConditionError(f"{text!r} isn't a condition (try \"flag\", \"!flag\", "
                             "\"flag >= 3\" or \"item:name\")")
    if op is not None:
        value = _parse_value(raw_value)
        if op not in ("==", "!=") and (isinstance(value, (bool, str)) or name in SLOTS and prefix):
            raise ConditionError(f"{text!r}: {op} needs a number to compare with")

    def test(state):
        if prefix == "item:":
            current = state.count(name)
        elif prefix == "stat:":
            current = state.stat(name)
        elif prefix == "companion:":   # (20b)
            current = state.crew.has(name) is True
        else:
            current = state.get(name)
        if op is None:
            result = current > 0 if prefix == "item:" else _truthy(current)
        else:
            result = _compare(current, op, value)
        return not result if negate else result
    return test


def _parse_value(text: Any):
    lowered = text.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    try:
        number = float(text)
    except ValueError:
        return text.strip("\"'")
    if number != number or abs(number) == float("inf"):
        return text
    return int(number) if number.is_integer() else number


def _compare(current, op, value):
    if op in ("==", "!="):
        if isinstance(value, bool) or isinstance(current, bool):
            equal = _truthy(current) == _truthy(value)
        elif isinstance(value, (int, float)) and isinstance(current, (int, float)):
            equal = current == value
        else:
            equal = str(current) == str(value)
        return equal if op == "==" else not equal
    if isinstance(current, bool) or not isinstance(current, (int, float)):
        return False
    return {">": current > value, ">=": current >= value,
            "<": current < value, "<=": current <= value}[op]


def _truthy(value):
    if isinstance(value, str):
        return value != ""
    return bool(value)


def _clean_value(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value != value or abs(value) == float("inf"):
            return 0
        value = max(-NUMBER_LIMIT, min(NUMBER_LIMIT, value))
        return int(value) if float(value).is_integer() else value
    return str(value)[:MAX_TEXT_VALUE]
