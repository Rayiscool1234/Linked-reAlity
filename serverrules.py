"""The rules a server sets: written rules players agree to, which looks and voices are
allowed, which of the world's items count there, and how its stats behave.

Kept in rules.json in the server's data folder (for a game hosted from the Host
screen: UserData/servers/<world id>/rules.json). The host edits them on the Rules screen;
the file can also be written by hand:

{
    "format": 1,
    "rules": ["Be kind to each other.", "No godmodding.", "Stay in character in IC chat."],
    "characters": null,              null: the world's own rule (its manifest.json), or
                                     a rule in the same format (see assets.py):
                                     {"looks": "approved", "approved_looks": [...], ...,
                                      "portraits": "any" | "approved" | "none"}
    "items": {"mode": "any"},        or {"mode": "only", "allowed": ["bandage", "stick"]}:
                                     other items of the world are taken away here
    "stats": {                       per stat: hidden (not shown in menus), off (stops
        "money": {"max": 500},       changing) and max (a cap). Stats: lv, exp, hp (max
        "KILLS": {"hidden": true, "off": true}   HP), at, df, money, and the world's
    },                               extra lines from stats.json by their label (KILLS)
    "battles": {                     battles here (battle.py); anything left out is as below
        "allowed": "all",            "all", "world" (only battles the world itself starts) or "off"
        "game_over": null,           true / false: losing is a Game Over or not; null: the world decides
        "rewards": true,             false: winning gives no EXP or money
        "old_spells": null,          (19f.1) true / false: players can use the spells from before
                                     SOUL abilities or not; null: the world decides (usually not)
        "spells": null,              null: any of those old spells; a list (maybe empty): only
                                     those (the world's allies and players alike)
        "off": [],                   (19f.1) SOUL abilities ("unleash", "parry"...) and monsters'
                                     elements ("fire"...) that don't work here (abilities.py)
        "built": {                   (19f.2) abilities players build for a SOUL of their own colour
            "on": true,              (builtabilities.py); false: they don't work here
            "most": 100,             the highest price that may be used, in % TP (10 to 100)
            "off": ["heal"],         parts that don't work here (the rest of an ability does)
            "duels": true,           false: not in battles between players
            "strong": false          true: ones over 100% TP may be used, at 100%
        },
        "coop": true,                false: nobody can join someone else's battle
        "choose_time": 30,           co-op: seconds to pick an action (10 to 300); who's
                                     still picking then DEFENDs
        "pvp": true,                 false: players can't challenge each other
        "attacks": null,             null: any of the game's and world's attacks (patterns) in
                                     battles between players; a list: only those
        "pvp_states": true,          (19a) false: in battles between players, attacks can't
                                     put the other player's SOUL in a state (it stays red)
        "own_attacks": {             (15b) players' own patterns as attacks: "on" (true), and
            "on": true,              limits, at the strongest a timing bar makes an attack:
            "bullets": 200,          most bullets on screen at once (10 to 400), top bullet
            "speed": 450,            speed (pixels a second, 100 to 1500) and longest attack
            "length": 10             (seconds, 2 to 20); attacks over them are scaled down
        }
    },                               (changes reach a battle going on once it's over)
    "other_versions": "let_in",      (16b.5) players on another version of the game:
                                     "let_in" (with a warning) or "turn_away" (only exactly
                                     this server's version joins, fixes included; players
                                     already on stay). Left out when it's "let_in"
    "share_world": false,            (17a) whether joiners who don't have the world may
                                     download it from the server; left out: true
    "live": {                        (16c.5) placing things in rooms while the server runs
        "placing": "staff",          "off", "staff" (owner, admins and moderators) or
                                     "everyone"; left out: "staff"
        "limit": 10,                 everyone: things each player may have placed (1 to 50)
        "rooms": null                everyone: null for every room, or a list of the rooms
    },                               players may place in. Left out while all are as above
    "shops": {"players": "everyone"},   (16d) who may open their own shop (/shop): "off",
                                     "staff" or "everyone"; left out: "everyone"
    "trades": "everyone",            (16e) who may ask for a trade: "off", "staff" (anyone
                                     may accept a staff member's) or "everyone"; left out:
                                     "everyone"
    "serious": {"mode": "agree",     (20.5a) serious fights (serious.py), where "pvp" is on too: "agree"
                                     (both have to say yes) or "off"; left out: "agree"
                "exp": "none",       EXP for winning one: "none", "finish" (only for finishing the other)
                                     or "win"; once a day for the same player. Left out: "none"
                "companions": true,  (20.5b) false: no companions in them
                "rooms": true,       (20.5c) rooms the world (or a live edit) marks: players can attack each other
                                     there without asking (attacks.py). false: nowhere here
                "money": 0,          ...the part of their money, in %, that somebody finished there loses (0 to 100)
                "gap": 5,            ...a player whose LV is this much lower can't be attacked. 0: anyone can
                "help": true},       ...others nearby can join the smaller side in the first turn
    "travel": true,                  (19f.3) false: travel doors don't open here
    "games": true,                   (19f.3) false: games at signs (games.py) can't be started here
    "parties": true,                 (20a) false: players can't make parties here (parties.py)
    "companions": {"on": true,       (20b) false: no companions here (companions.py)
                   "back": null,     what they come back with after leaving: "kept", "as_left",
                                     "caught_up", or null: the world decides
                   "twice": null,    two in a party with the same one: true (both show her),
                                     false (one does), or null: the world decides
                   "own": null},     (20c) companions players made themselves: true (they may
                                     come), false, or null: the world decides
    "people": {"susie": {"mode": "hide"}},   (19f.3) the world's characters players act as:
                                     "hide", or "aside" (gone while "player" is online);
                                     see people.py
    "soul_lock": false,              (19a) true: each player's SOUL colour is the one they first
                                     joined with (the server keeps it in souls.json)
    "kind_lock": false,              (19f.1) true: each player stays human, or a monster with the
                                     two elements, they first joined with (kept in kinds.json)
    "editing": true                  false: the Rules screen can't change them, only this file
}

Players must agree to the rules before they can move around, and again whenever they
change (the version is a fingerprint of everything except "editing" and
"other_versions", "live", "shops", "trades" and "serious", which aren't agreed to). With no rules set at all
there's nothing to agree to.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

import builtabilities   # (19f.2)
from companions import BACK as COMPANION_BACK   # (20b)
import people   # (19f.3)
from abilities import ELEMENTS, SOUL_ABILITIES
from assets import parse_rule
from saves import read_json, write_json_atomic

FORMAT = 1
CAN_TURN_OFF = ("unleash",) + tuple(SOUL_ABILITIES.values()) + ELEMENTS   # (19f.1) for "off"
OTHER_VERSIONS = ("let_in", "turn_away")   # (16b.5) players on another version of the game
LIVE_PLACING = ("off", "staff", "everyone")   # (16c.5) who may place things live
LIVE_LIMIT = 10                               # things each player may place (with "everyone")
LIVE_LIMITS = (1, 50)
PLAYER_SHOPS = ("off", "staff", "everyone")   # (16d) who may open their own shop
TRADES = ("off", "staff", "everyone")         # (16e) who may ask for a trade
SERIOUS = ("off", "agree")                    # (20.5a) how a serious fight starts
SERIOUS_EXP = ("none", "finish", "win")       # ...and what winning one gives
MAX_GAP = 99                                  # (20.5c) LVs
MAX_RULES = 50
MAX_RULE_TEXT = 200
MAX_APPROVED = 500            # fingerprints per kind (the rules travel to every player)
MAX_CAP = 999_999
STANDARD_STATS = ("lv", "exp", "hp", "at", "df", "money")
STAT_NAMES = {"lv": "LV", "exp": "EXP", "hp": "HP", "at": "AT", "df": "DF"}
_FLAG = re.compile(r"\{([A-Za-z0-9_-]{1,64})}")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass
class StatLimit:
    hidden: bool = False
    off: bool = False
    max: int | None = None

    @property
    def default(self):
        return not self.hidden and not self.off and self.max is None

    def to_dict(self):
        out = {}
        if self.hidden:
            out["hidden"] = True
        if self.off:
            out["off"] = True
        if self.max is not None:
            out["max"] = self.max
        return out

    def summary(self):
        parts = ["hidden" if self.hidden else "shown", "doesn't change" if self.off else "counts",
                 f"at most {self.max}" if self.max is not None else "no limit"]
        return ", ".join(parts)


CHOOSE_TIME = 30   # co-op: seconds to pick an action, unless the rules say otherwise
OWN_LIMITS = {"bullets": (200, 10, 400), "speed": (450, 100, 1500), "length": (10, 2, 20)}   # default, lowest, highest


@dataclass
class ServerRules:
    rules: list = field(default_factory=list)       # the written rules, numbered on screen
    characters: dict | None = None                         # None: the world's rule
    items_mode: str = "any"                         # "any" or "only"
    allowed_items: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)       # key -> StatLimit
    battles: str = "all"                            # "all", "world" or "off"
    game_over: bool | None = None                          # None: the world decides
    rewards: bool = True
    spells: list | None = None                             # None: any spell
    coop: bool = True                               # others can join your battle
    choose_time: int = 30                           # co-op: seconds to pick an action
    pvp: bool = True                                # players can challenge each other
    pvp_states: bool = True                         # (19a) attacks may set a SOUL's state between players
    attacks: list | None = None                            # None: any attack in battles between players
    own_attacks: bool = True                        # players' own patterns as attacks (15b)
    own_bullets: int = OWN_LIMITS["bullets"][0]     # ...their limits (ownattacks.py)
    own_speed: int = OWN_LIMITS["speed"][0]
    own_length: int = OWN_LIMITS["length"][0]
    other_versions: str = "let_in"                  # (16b.5) or "turn_away"
    share_world: bool = True                        # (17a) joiners may download the world
    live_placing: str = "staff"                     # (16c.5) "off", "staff" or "everyone"
    live_limit: int = LIVE_LIMIT                    # ...things per player, with "everyone"
    live_rooms: list | None = None                         # ...rooms players may place in (None: all)
    player_shops: str = "everyone"                  # (16d) "off", "staff" or "everyone"
    trades: str = "everyone"                        # (16e) "off", "staff" or "everyone"
    serious: str = "agree"                          # (20.5a) serious fights: "off" or "agree"
    serious_exp: str = "none"                       # ...EXP for winning one: "none", "finish" or "win"
    serious_crew: bool = True                       # (20.5b) ...companions in them
    serious_rooms: bool = True                      # (20.5c) ...in marked rooms, without asking (attacks.py)
    serious_money: int = 0                          # ...the part of their money somebody finished there loses, in %
    serious_gap: int = 5                            # ...safe there: a LV this much lower than who attacks (0: nobody)
    serious_help: bool = True                       # ...others can join the smaller side in the first turn
    travel: bool = True                             # (19f.3) travel doors work here
    games: bool = True                              # (19f.3) games can be started at their signs
    parties: bool = True                            # (20a) players can make parties
    companions: bool = True                         # (20b) they come along here
    companion_back: Any = None                      # ...what they come back with (companions.BACK; None: the world's)
    companion_twice: Any = None                     # ...the same one twice in a party (None: the world's)
    companion_own: Any = None                       # (20c) players' own may come too (None: the world decides)
    people: dict = field(default_factory=dict)      # (19f.3) characters who hide or step aside (people.py)
    soul_lock: bool = False                         # (19a) players keep the SOUL colour they joined with
    kind_lock: bool = False                         # (19f.1) players stay human or monster as they joined
    old_spells: bool | None = None                         # (19f.1) players' old spells work (None: the world decides)
    off: list = field(default_factory=list)         # (19f.1) abilities and elements that don't work here
    built: Any = field(default_factory=builtabilities.Rules)   # (19f.2) limits for built abilities
    editing: bool = True

    def to_dict(self):
        return {"format": FORMAT, "rules": list(self.rules), "characters": self.characters,
                "items": ({"mode": "any"} if self.items_mode == "any"
                          else {"mode": "only", "allowed": list(self.allowed_items)}),
                "stats": {k: v.to_dict() for k, v in self.stats.items() if not v.default},
                **({"battles": self.battle_dict()} if not self.battles_default else {}),
                **({"other_versions": self.other_versions} if self.other_versions != "let_in" else {}),
                **({"share_world": False} if not self.share_world else {}),
                **({"live": self.live_dict()} if not self.live_default else {}),
                **({"shops": {"players": self.player_shops}} if self.player_shops != "everyone" else {}),
                **({"trades": self.trades} if self.trades != "everyone" else {}),
                **({"serious": self.serious_dict()} if not self.serious_default else {}),   # (20.5a)
                **({"travel": False} if not self.travel else {}),
                **({"games": False} if not self.games else {}),
                **({"parties": False} if not self.parties else {}),
                **({"companions": {"on": self.companions, "back": self.companion_back, "twice": self.companion_twice,
                                     **({"own": self.companion_own} if self.companion_own is not None else {})}}   # (20c)
                   if (self.companions, self.companion_back, self.companion_twice, self.companion_own) != (True, None, None, None) else {}),
                **({"people": {k: dict(v) for k, v in self.people.items()}} if self.people else {}),
                **({"soul_lock": True} if self.soul_lock else {}),
                **({"kind_lock": True} if self.kind_lock else {}),
                "editing": self.editing}

    @property
    def live_default(self):
        return self.live_placing == "staff" and self.live_limit == LIVE_LIMIT and self.live_rooms is None

    def live_dict(self):
        return {"placing": self.live_placing, "limit": self.live_limit,
                "rooms": None if self.live_rooms is None else list(self.live_rooms)}

    @property
    def battles_default(self):
        return (self.battles == "all" and self.game_over is None and self.rewards and self.spells is None
                and self.coop and self.choose_time == CHOOSE_TIME and self.pvp and self.attacks is None
                and self.own_default and self.pvp_states and self.old_spells is None and not self.off
                and self.built.default)

    @property
    def own_default(self):
        return (self.own_attacks and self.own_bullets == OWN_LIMITS["bullets"][0]
                and self.own_speed == OWN_LIMITS["speed"][0] and self.own_length == OWN_LIMITS["length"][0])

    def battle_dict(self):
        out: dict = {"allowed": self.battles, "game_over": self.game_over, "rewards": self.rewards,
                     "spells": None if self.spells is None else list(self.spells)}
        if not self.coop:                  # (only when changed: older rules keep their version)
            out["coop"] = False
        if self.choose_time != CHOOSE_TIME:
            out["choose_time"] = self.choose_time
        if not self.pvp:
            out["pvp"] = False
        if self.attacks is not None:
            out["attacks"] = list(self.attacks)
        if not self.pvp_states:
            out["pvp_states"] = False
        if self.old_spells is not None:    # (19f.1)
            out["old_spells"] = self.old_spells
        if self.off:
            out["off"] = list(self.off)
        if not self.built.default:         # (19f.2)
            out["built"] = self.built.to_dict()
        if not self.own_default:
            out["own_attacks"] = {"on": self.own_attacks, "bullets": self.own_bullets, "speed": self.own_speed,
                                  "length": self.own_length}
        return out

    @property
    def serious_default(self):
        return (self.serious, self.serious_exp, self.serious_crew) == ("agree", "none", True) and self.marked == (True, 0, 5, True)

    @property
    def marked(self):
        """(20.5c) The rules for rooms where players can attack each other: (on, money in %, LVs, help)."""
        return self.serious_rooms, self.serious_money, self.serious_gap, self.serious_help

    def serious_dict(self):
        return {"mode": self.serious, "exp": self.serious_exp, **({} if self.serious_crew else {"companions": False}),
                **({} if self.serious_rooms else {"rooms": False}), **({"money": self.serious_money} if self.serious_money else {}),
                **({"gap": self.serious_gap} if self.serious_gap != 5 else {}), **({} if self.serious_help else {"help": False})}

    @property
    def version(self):
        """A fingerprint of the rules (changes whenever they do)."""
        data = self.to_dict()
        del data["editing"]
        data.pop("other_versions", None)   # (checked on joining, not agreed to)
        data.pop("live", None)             # (16c.5: who may place; nothing to agree to)
        data.pop("shops", None)            # (16d: who may open a shop; likewise)
        data.pop("trades", None)           # (16e: who may ask for a trade; likewise)
        data.pop("serious", None)          # (20.5a: both agree to each fight, 20.5c: and a marked room says so as you come in)
        data.pop("travel", None)           # (19f.3: travel doors; likewise)
        data.pop("games", None)            # (19f.3: games at signs; likewise)
        data.pop("parties", None)          # (20a: parties; likewise)
        data.pop("companions", None)       # (20b)
        data.pop("people", None)           # (19f.3: who steps aside; likewise)
        data.pop("share_world", None)      # (17a: sharing the world; likewise)
        text = json.dumps(data, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    @property
    def empty(self):
        """Nothing set: no written rules and no limits (nothing to agree to)."""
        return (not self.rules and self.characters is None and self.items_mode == "any"
                and all(v.default for v in self.stats.values()) and self.battles_default)

    def stat(self, key):
        return self.stats.get(key) or StatLimit()

    def character_rule(self, world):
        """The look and voice rule in force: this server's, or else the world's."""
        rule, _problems = parse_rule(self.characters if self.characters is not None
                                     else world.info.characters)
        return rule

    def limits(self, world, report=None):
        """A Limits for GameState (gamestate.py), or None when nothing is limited."""
        if self.items_mode == "any" and all(v.default for v in self.stats.values()) \
                and self.companions and self.companion_back is None and self.companion_own is None:   # (20b, 20c)
            return None
        return Limits(self, world, report)

    def copy(self):
        return parse_rules(self.to_dict())[0]


def stat_choices(world):
    """[(key, label)] of every stat a server can limit in this world."""
    rules = world.stat_rules()
    choices = [(k, STAT_NAMES.get(k, rules.money_name if k == "money" else k)) for k in STANDARD_STATS]
    seen = set()
    for line in rules.extra:
        if line.label not in seen and line.label not in STANDARD_STATS:
            seen.add(line.label)
            choices.append((line.label, line.label))
    return choices


def line_flags(world):
    """{extra line label: the flags its text shows} for the world's extra stat lines."""
    flags = {}
    for line in world.stat_rules().extra:
        flags.setdefault(line.label, set()).update(_FLAG.findall(line.text))
    return flags


class Limits:
    """What GameState asks while the rules apply (see gamestate.GameState.limit)."""

    def __init__(self, rules, world, report=None):
        self.rules = rules
        self.items = world.items()
        self.report = report or (lambda _message: None)
        self.companions, self.companion_back = rules.companions, rules.companion_back   # (20b)
        self.companion_own = rules.companion_own   # (20c)
        self.flag_limits = {}
        for label, flags in line_flags(world).items():
            limit = rules.stat(label)
            for flag in flags:
                self.flag_limits[flag] = limit

    def item_allowed(self, item):
        return self.rules.items_mode == "any" or item in self.rules.allowed_items

    def item_name(self, item):
        return self.items.get(item).name if item in self.items else item

    def refused(self, item):
        self.report(f"{self.item_name(item)} isn't allowed on this server, so you can't keep it.")

    def stat_limit(self, name):
        """(off, max) for a number stat (max_hp counts as "hp"); current HP is never limited."""
        if name == "hp":
            return False, None
        limit = self.rules.stat("hp" if name == "max_hp" else name)
        return limit.off, limit.max

    def flag_limit(self, flag):
        limit: Any = self.flag_limits.get(flag)
        return (limit.off, limit.max) if limit is not None else (False, None)

    def hidden(self, key):
        return self.rules.stat(key).hidden


# --- Reading and writing ---

def parse_rules(raw, world=None):
    """(ServerRules, problems). Anything wrong is left out and explained. With a world,
    items and stats are also checked against it."""
    if raw is None:
        return ServerRules(), []
    if not isinstance(raw, dict):
        return ServerRules(), ["rules: must be a JSON object"]
    problems = []
    result = ServerRules()
    written = raw.get("rules", [])
    if not isinstance(written, list):
        problems.append('"rules" must be a list of sentences')
        written = []
    for entry in written:
        text = " ".join(str(entry).split()) if isinstance(entry, (str, int, float)) else ""
        if not text:
            continue
        if len(result.rules) >= MAX_RULES:
            problems.append(f'"rules": only the first {MAX_RULES} are kept')
            break
        if len(text) > MAX_RULE_TEXT:
            problems.append(f'"rules": rule {len(result.rules) + 1} was cut to {MAX_RULE_TEXT} letters')
            text = text[:MAX_RULE_TEXT]
        result.rules.append(text)
    characters = raw.get("characters")
    if characters is not None:
        rule, rule_problems = parse_rule(characters, where='"characters"')
        problems += rule_problems
        if isinstance(characters, dict):
            clean = {"looks": rule.looks, "voices": rule.voices, "not_allowed": rule.not_allowed,
                     "stand_in_look": rule.stand_in_look, "stand_in_voice": rule.stand_in_voice}
            if rule.portraits != "any":
                clean["portraits"] = rule.portraits
            for kind in ("looks", "voices", "portraits"):
                approved = sorted(getattr(rule, f"approved_{kind}"))
                if len(approved) > MAX_APPROVED:
                    problems.append(f'"characters": only {MAX_APPROVED} approved {kind} are kept')
                    approved = approved[:MAX_APPROVED]
                if approved:
                    clean[f"approved_{kind}"] = approved
            result.characters = clean
    items = raw.get("items", {"mode": "any"})
    if not isinstance(items, dict) or items.get("mode", "any") not in ("any", "only"):
        problems.append('"items" must be {"mode": "any"} or {"mode": "only", "allowed": [...]}')
    else:
        result.items_mode = items.get("mode", "any")
        allowed = items.get("allowed", [])
        if not isinstance(allowed, list):
            problems.append('"items": "allowed" must be a list of item ids')
            allowed = []
        known: Any = world.items().items if world is not None else None
        item: Any
        for item in allowed[:2000]:
            if not isinstance(item, str) or not _ID.fullmatch(item):
                problems.append(f'"items": {str(item)[:30]!r} isn\'t an item id')
            elif known is not None and item not in known:
                problems.append(f'"items": this world has no item "{item}"')
            elif item not in result.allowed_items:
                result.allowed_items.append(item)
    stats = raw.get("stats", {})
    if not isinstance(stats, dict):
        problems.append('"stats" must be an object')
        stats = {}
    valid = {k for k, _ in stat_choices(world)} if world is not None else None
    for key, value in list(stats.items())[:100]:
        if not isinstance(key, str) or len(key) > 40:
            continue
        if valid is not None and key not in valid:
            problems.append(f'"stats": this world has no stat "{key}"')
            continue
        if not isinstance(value, dict):
            problems.append(f'"stats": "{key}" must be an object like {{"hidden": true}}')
            continue
        cap: Any = value.get("max")
        if cap is not None and (type(cap) is not int or not 0 <= cap <= MAX_CAP):
            problems.append(f'"stats": "{key}" max must be a whole number from 0 to {MAX_CAP}')
            cap = None
        limit = StatLimit(value.get("hidden") is True, value.get("off") is True, cap)
        if not limit.default:
            result.stats[key] = limit
    battles: Any = raw.get("battles", {})
    if not isinstance(battles, dict):
        problems.append('"battles" must be an object')
        battles = {}
    if battles.get("allowed", "all") in ("all", "world", "off"):
        result.battles = battles.get("allowed", "all")
    else:
        problems.append('"battles": "allowed" must be "all", "world" or "off"')
    if battles.get("game_over") is None or isinstance(battles.get("game_over"), bool):
        result.game_over = battles.get("game_over")
    else:
        problems.append('"battles": "game_over" must be true, false or null')
    result.rewards = battles.get("rewards", True) is not False
    spells = battles.get("spells")
    if spells is not None:
        if isinstance(spells, list) and all(isinstance(s, str) and _ID.fullmatch(s) for s in spells):
            result.spells = sorted(set(spells))[:50]
        else:
            problems.append('"battles": "spells" must be null or a list of spell names')
    result.coop = battles.get("coop", True) is not False
    choose_time = battles.get("choose_time", CHOOSE_TIME)
    if type(choose_time) is int and 10 <= choose_time <= 300:
        result.choose_time = choose_time
    else:
        problems.append('"battles": "choose_time" must be a whole number of seconds from 10 to 300')
    result.pvp = battles.get("pvp", True) is not False
    result.pvp_states = battles.get("pvp_states", True) is not False   # (19a)
    if battles.get("old_spells") is None or isinstance(battles.get("old_spells"), bool):   # (19f.1)
        result.old_spells = battles.get("old_spells")
    else:
        problems.append('"battles": "old_spells" must be true, false or null')
    off = battles.get("off", [])
    if isinstance(off, list) and all(isinstance(a, str) and _ID.fullmatch(a) for a in off):
        result.off = [a for a in CAN_TURN_OFF if a in off]
    else:
        problems.append('"battles": "off" must be a list of abilities and elements')
    result.built = builtabilities.rules_from(battles.get("built"), problems)   # (19f.2)
    attacks = battles.get("attacks")
    if attacks is not None:
        if isinstance(attacks, list) and all(isinstance(a, str) and _ID.fullmatch(a) for a in attacks):
            result.attacks = sorted(set(attacks))[:100]
        else:
            problems.append('"battles": "attacks" must be null or a list of pattern names')
    own = battles.get("own_attacks", {})
    if not isinstance(own, dict):
        problems.append('"battles": "own_attacks" must be an object')
        own = {}
    result.own_attacks = own.get("on", True) is not False
    for key, (default, low, high) in OWN_LIMITS.items():
        value = own.get(key, default)
        if type(value) is int and low <= value <= high:
            setattr(result, f"own_{key}", value)
        else:
            problems.append(f'"battles": "own_attacks": "{key}" must be a whole number from {low} to {high}')
    other = raw.get("other_versions", "let_in")
    if other in OTHER_VERSIONS:
        result.other_versions = other
    else:
        problems.append('"other_versions" must be "let_in" or "turn_away"')
    lock = raw.get("soul_lock", False)   # (19a)
    if isinstance(lock, bool):
        result.soul_lock = lock
    else:
        problems.append('"soul_lock" must be true or false')
    lock = raw.get("kind_lock", False)   # (19f.1)
    if isinstance(lock, bool):
        result.kind_lock = lock
    else:
        problems.append('"kind_lock" must be true or false')
    result.people = people.clean(raw.get("people"), problems)   # (19f.3)
    travel = raw.get("travel", True)   # (19f.3)
    if isinstance(travel, bool):
        result.travel = travel
    else:
        problems.append('"travel" must be true or false')
    games = raw.get("games", True)   # (19f.3)
    if isinstance(games, bool):
        result.games = games
    else:
        problems.append('"games" must be true or false')
    parties = raw.get("parties", True)   # (20a)
    if isinstance(parties, bool):
        result.parties = parties
    else:
        problems.append('"parties" must be true or false')
    companions = raw.get("companions", {})   # (20b)
    if isinstance(companions, dict):
        result.companions = companions.get("on", True) is not False
        if companions.get("back") in COMPANION_BACK:
            result.companion_back = companions["back"]
        elif companions.get("back") is not None:
            problems.append(f'"companions": "back" must be null or one of {", ".join(COMPANION_BACK)}')
        if companions.get("twice") is None or isinstance(companions.get("twice"), bool):
            result.companion_twice = companions.get("twice")
        else:
            problems.append('"companions": "twice" must be true, false or null')
        if companions.get("own") is None or isinstance(companions.get("own"), bool):   # (20c)
            result.companion_own = companions.get("own")
        else:
            problems.append('"companions": "own" must be true, false or null')
    else:
        problems.append('"companions" must be an object')
    share = raw.get("share_world", True)   # (17a)
    if isinstance(share, bool):
        result.share_world = share
    else:
        problems.append('"share_world" must be true or false')
    live = raw.get("live", {})
    if isinstance(live, dict):
        if live.get("placing", "staff") in LIVE_PLACING:
            result.live_placing = live.get("placing", "staff")
        else:
            problems.append('"live": "placing" must be "off", "staff" or "everyone"')
        limit = live.get("limit", LIVE_LIMIT)
        if type(limit) is int and LIVE_LIMITS[0] <= limit <= LIVE_LIMITS[1]:
            result.live_limit = limit
        else:
            problems.append(f'"live": "limit" must be a whole number from {LIVE_LIMITS[0]} to {LIVE_LIMITS[1]}')
        rooms = live.get("rooms")
        if rooms is not None:
            if isinstance(rooms, list) and all(isinstance(r, str) and _ID.fullmatch(r) for r in rooms):
                known = set(world.room_ids()) if world is not None else None
                result.live_rooms = [r for r in dict.fromkeys(rooms) if known is None or r in known][:500]
            else:
                problems.append('"live": "rooms" must be null or a list of room ids')
    else:
        problems.append('"live" must be an object')
    shops = raw.get("shops", {})   # (16d)
    if isinstance(shops, dict) and shops.get("players", "everyone") in PLAYER_SHOPS:
        result.player_shops = shops.get("players", "everyone")
    else:
        problems.append('"shops" must be {"players": "off", "staff" or "everyone"}')
    if raw.get("trades", "everyone") in TRADES:   # (16e)
        result.trades = raw.get("trades", "everyone")
    else:
        problems.append('"trades" must be "off", "staff" or "everyone"')
    serious: Any = raw.get("serious", {})   # (20.5a)
    if isinstance(serious, dict) and serious.get("mode", "agree") in SERIOUS and serious.get("exp", "none") in SERIOUS_EXP:
        result.serious, result.serious_exp = serious.get("mode", "agree"), serious.get("exp", "none")
        result.serious_crew = serious.get("companions", True) is not False   # (20.5b)
        result.serious_rooms, result.serious_help = serious.get("rooms", True) is not False, serious.get("help", True) is not False   # (20.5c)
        for key, most in (("money", 100), ("gap", MAX_GAP)):
            value = serious.get(key, getattr(result, f"serious_{key}"))
            if type(value) is int and 0 <= value <= most:
                setattr(result, f"serious_{key}", value)
            else:
                problems.append(f'"serious": "{key}" must be a whole number from 0 to {most}')
    else:
        problems.append('"serious" must be {"mode": "off" or "agree", "exp": "none", "finish" or "win"}')
    result.editing = raw.get("editing", True) is not False
    return result, problems


def load_rules(path, world=None):
    """(ServerRules, problems) from rules.json; a missing file means no rules."""
    if not path.exists():
        return ServerRules(), []
    try:
        raw = read_json(path, 1024 * 1024)
    except (OSError, ValueError) as err:
        return ServerRules(), [f"{path.name} couldn't be read ({err}); no rules are in force"]
    return parse_rules(raw, world)


def save_rules(path, rules):
    """Raises OSError."""
    write_json_atomic(path, rules.to_dict())
