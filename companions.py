"""(20b) Companions: characters a world's story sends along with a player. They walk behind
them, join every battle, level up, wear equipment, and are saved with the player's progress.

A world has one file for each, companions/<id>.json:

{
    "name": "Susie",
    "sprite": "susie",                  how she looks (sprites/, or the game's own)
    "face": "susie", "voice": "susie",  for what she says (faces/, voices/)
    "start": {"lv": 1, "hp": 30, "at": 14, "df": 2, "weapon": "axe"},
    "per_level": {"hp": 4, "at": 3},    what each LV adds (left out: the world's stats.json)
    "spells": ["rude_buster"],          up to 4 of the game's own (battle.SPELLS), or:
    "kind": "monster", "elements": ["fire", "dark"],    abilities, like a player's (19f.1)
    "rogue": false,                     true: picks their own moves in battle
    "attacks": ["ring", "sweep"],       (20.5b) up to 4 patterns they attack with in fights between players: the
                                        game's or the world's (none: Rain and Aimed shots)
    "talk": ["* Hey.", {"if": "met_pip", "then": ["* Your robot friend is weird."]}],
                                        for Z on her: steps, or the name of a script
    "comments": [{"room": "hall", "text": "It's too quiet."},
                 {"room": ["pond", "forest"], "if": "!swam", "text": "Dare you to jump in.", "once": true}],
                                        said now and then, over her head
    "talks": [{"if": "met_pip", "pages": [{"text": "* Your robot friend is weird."}]},
              {"pages": [{"text": "* Hey.", "choices": [{"text": "Hey", "go": 1}]}, {"text": "* Hey."}]}],
                                        (20c) the same, as Create > Companions makes it instead of "talk":
                                        the first whose "if" is so. Pages are placelib.py's
    "back": "kept",                     what she comes back with after the story takes her away:
            "kept"       the LV she left with; what she wore goes back to the player when she leaves
            "as_left"    exactly as she left, wearing what she wore
            "caught_up"  like "kept", but at the player's LV if that's higher
    "twice": false                      true: two players in a party who both have her both show her
}

Only "name" and "sprite" are needed. In scripts (events.py):
    {"do": "recruit", "who": "susie"}   she comes along ("back" as above, for this time)
    {"do": "dismiss", "who": "susie"}   she leaves
    {"text": "* ...", "companion": "susie"}    she says it, if she's there (else it's skipped)
and "companion:susie" is a condition (gamestate.py): she's with the player.

Two walk and fight along (in a party: as many as there are places left, see parties.py); the
rest wait in reserve. A server's rules can turn companions off, and overrule "back" and "twice".

(20c) Players make their own too (companionlib.py keeps them in UserData/companions/, in files like
these) and bring them into worlds, where the world ("own_companions" in its manifest) and the server's
rules allow it. Theirs have ids that start with "@", so they're never a world's. They start as a new
player does there and grow like one; "better": {"hp": 2, "at": -1, "df": -1} is all their maker says
about that (BETTER up or down, never more up than down). They have abilities, not spells; their attacks can be
their player's own patterns too ("@spiral", ownattacks.py); what they
say has no conditions but "from_lv", and does nothing (no effects); their comments are for any room.
"{player}" in their words is the name of the player they're with.
On a server everyone gets one as wire() has it, with its look, voice and faces by their
fingerprints ("~<fingerprint>", "~<fingerprint>:<face>"), shared like characters' (sharing.py).

    book = CompanionBook(root)          # .get(id), .problems, iterates the Companions
    book.own["@pip"]                    # yours, in this game; book.theirs[(player's id, "@pip")]
    book.of(player_id, id)              # whichever that player's is
    crew = state.crew                   # a player's, made by GameState (a Crew)
    crew.recruit("susie");  crew.dismiss("susie");  crew.has("susie")
    crew.active(2)                      # the CompanionStates who come along, first first
    crew.waiting(2)                     # those in reserve
A CompanionState is a GameState of its own (stats, LV, what she wears) that shares the
player's bag, flags and money, so items and the C menu work on it as on the player's.

No pygame: the server uses it too.
"""
import json
import re
import unicodedata
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from abilities import KINDS, clean_elements
from gamestate import DEFAULT_START, MAX_LV, SLOTS, STAT_LIMIT, ConditionError, GameState, compile_condition

FOLDER = "companions"
MAX_FILES = 64
MAX_FILE_BYTES = 64 * 1024
MAX_ATTACKS = 4           # (20.5b)
MAX_WITH_YOU = 12         # companions one player can have, reserve included
MAX_KEPT = 40             # entries in a save (those who left are remembered)
MAX_COMMENTS = 60
MAX_TALKS = 8             # (20c)
OWN = "@"                 # (20c) what the ids of players' own start with
MAX_OWN_TALKS = 4
MAX_OWN_PAGES = 12
MAX_OWN_COMMENTS = 12
MAX_OWN_BYTES = 24 * 1024   # ...as they're sent (wire())
BETTER = 2                # how much better or worse at something (each: a tenth of the HP, 1 AT or DF)
MAX_COMMENT = 120
MAX_NAME = 20
BACK = ("kept", "as_left", "caught_up")
BACK_NAMES = {"kept": "At the LV they left with", "as_left": "As they left", "caught_up": "At the player's LV"}

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHARED = re.compile(r"~[0-9a-f]{64}(:[A-Za-z0-9_-]{1,64})?")   # (20c) a look, voice or face by its fingerprint
_START = {"lv": (1, MAX_LV), "hp": (1, STAT_LIMIT), "at": (-STAT_LIMIT, STAT_LIMIT), "df": (-STAT_LIMIT, STAT_LIMIT)}


@dataclass
class Comment:
    text: str
    rooms: tuple = ()          # () = anywhere
    condition: Any = None      # compiled
    once: bool = False


@dataclass
class Talk:
    """(20c) What Z on them says, when its condition holds (a player's own: from an LV of theirs)."""
    pages: list
    condition: Any = None      # compiled
    from_lv: int = 1
    asked: Any = None          # the condition as it's written


@dataclass
class Companion:
    id: str
    name: str
    sprite: str
    face: Any = None
    voice: str = "default"
    start: dict = field(default_factory=dict)     # like stats.json's (max_hp for "hp")
    growth: Any = None                            # None: the world's
    spells: list = field(default_factory=list)
    kind: Any = None
    elements: tuple = ()
    rogue: bool = False
    talk: Any = None                              # a list of steps, or a script's name
    comments: list = field(default_factory=list)
    back: str = "kept"
    twice: bool = False
    talks: list = field(default_factory=list)     # (20c)
    better: dict = field(default_factory=dict)    # (20c) a player's own: {"max_hp": 2, "at": -1, "df": -1}
    base: str = ""                                # (20c) what the scripts of its talks start with
    attacks: list = field(default_factory=list)   # (20.5b) pattern ids; "@id": its player's own (a player's one only)

    def __post_init__(self):
        short = self.id if len(self.id) <= 40 else f"{self.id[:30]}-{zlib.crc32(self.id.encode()):x}"
        self.base = self.base or f"companion-{short}"

    @property
    def own(self):
        """(20c) Whether a player made it (not the world)."""
        return self.id.startswith(OWN)

    @property
    def script(self):
        """The name of the script Z on them runs, or None."""
        return self.talk if isinstance(self.talk, str) else f"companion-{self.id}" if self.talk else None

    def script_now(self, check, lv=1):
        """(20c) The script Z on them runs now: check(condition) says what holds, lv is theirs."""
        for n, talk in enumerate(self.talks):
            if lv >= talk.from_lv and (talk.condition is None or check(talk.condition)):
                return f"{self.base}-{n}-0"
        return self.script

    def shared(self):
        """(20c) {"look", "voice", "portraits": fingerprint} of what a player's own one wears (what it has)."""
        faces = [self.face] + [p.get("face") for t in self.talks for p in t.pages]
        found: Any = {"look": self.sprite, "voice": self.voice, "portraits": next((f for f in faces if f), None)}
        return {kind: name[1:65] for kind, name in found.items() if isinstance(name, str) and _SHARED.fullmatch(name)}

    def wire(self):
        """(20c) A player's own, as its game tells others about it (read_companion reads it back)."""
        out: dict = {"name": self.name, "sprite": self.sprite, "voice": self.voice, "better": {
            "hp" if k == "max_hp" else k: v for k, v in self.better.items()}}
        if self.face:
            out["face"] = self.face
        if self.kind:
            out["kind"], out["elements"] = self.kind, list(self.elements)
        if self.rogue:
            out["rogue"] = True
        if self.attacks:
            out["attacks"] = list(self.attacks)
        if self.talks:
            out["talks"] = [{"pages": t.pages, **({"from_lv": t.from_lv} if t.from_lv > 1 else {})} for t in self.talks]
        if self.comments:
            out["comments"] = [{"text": c.text, **({"once": True} if c.once else {})} for c in self.comments]
        return out


class CompanionBook:
    """A world's companions/. Mistakes are explained in `problems` and left out."""

    def __init__(self, root, own_ok=True):
        self.companions = {}
        self.problems = []
        self.own: dict = {}        # (20c) the player's own: "@id" -> Companion
        self.theirs: dict = {}     # (20c) other players' own: (player's id, "@id") -> Companion
        self.you: Any = None       # (20c) the player's id
        self.own_ok = own_ok       # (20c) whether the world takes players' own
        folder = Path(root) / FOLDER
        files = sorted(folder.glob("*.json")) if folder.is_dir() else []
        if len(files) > MAX_FILES:
            self.problems.append(f"more than {MAX_FILES} companions; the rest are ignored")
        for path in files[:MAX_FILES]:
            self._load(path)

    def __iter__(self):
        return iter(self.companions.values())

    def __len__(self):
        return len(self.companions)

    def __contains__(self, cid):
        return cid in self.companions

    def get(self, cid) -> Any:
        """The world's, or (20c) the player's own."""
        return self.companions.get(cid) or self.own.get(cid)

    def of(self, pid, cid) -> Any:
        """(20c) A player's companion: the world's, or one of their own."""
        if not isinstance(cid, str):
            return None
        return self.get(cid) if pid == self.you or cid in self.companions else self.theirs.get((pid, cid))

    def crew(self, state):
        return Crew(state, self)

    def _load(self, path):
        where = f"{FOLDER}/{path.name}"
        if not _ID.fullmatch(path.stem):
            self.problems.append(f"{where}: file names may only use letters, digits, _ and -")
            return
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                self.problems.append(f"{where}: file is too large")
                return
            raw = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            self.problems.append(f"{where}: not valid JSON ({err})")
            return
        found = read_companion(raw, path.stem, self.problems, where)
        if found is not None:
            self.companions[found.id] = found


def read_companion(raw, cid, problems, where) -> Any:
    """A Companion from its JSON, checked, or None (said why in problems)."""
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be a JSON object")
        return None
    name = " ".join(raw["name"].split())[:MAX_NAME] if isinstance(raw.get("name"), str) else ""
    sprite = raw.get("sprite")
    if cid.startswith(OWN):   # (20c)
        return _read_own(raw, cid, name, problems, where)
    if not name or not (isinstance(sprite, str) and _ID.fullmatch(sprite)):
        problems.append(f"{where}: needs a \"name\" and a \"sprite\"")
        return None
    out = Companion(cid, name, sprite)
    for key in ("face", "voice"):
        value = raw.get(key)
        if isinstance(value, str) and (_ID.fullmatch(value) or value == ""):
            setattr(out, key, value or (None if key == "face" else ""))
        elif value is not None:
            problems.append(f"{where}: \"{key}\" must be a name")
    out.start = _read_start(raw.get("start"), problems, where)
    growth = raw.get("per_level")
    if isinstance(growth, dict):
        out.growth = {}
        for key, value in growth.items():
            if key in ("hp", "at", "df") and type(value) is int and 0 <= value <= STAT_LIMIT:
                out.growth["max_hp" if key == "hp" else key] = value
            else:
                problems.append(f"{where}: \"per_level\" takes \"hp\", \"at\" and \"df\", whole numbers from 0")
    elif growth is not None:
        problems.append(f"{where}: \"per_level\" must be an object")
    _read_battle(raw, out, problems, where)
    talk = raw.get("talk")
    if isinstance(talk, list) or (isinstance(talk, str) and _ID.fullmatch(talk)):
        out.talk = talk or None
    elif talk is not None:
        problems.append(f"{where}: \"talk\" must be a list of steps, or a script's name")
    out.talks = _read_talks(raw.get("talks"), problems, where)   # (20c)
    out.comments = _read_comments(raw.get("comments"), problems, where)
    if raw.get("back") in BACK:
        out.back = raw["back"]
    elif raw.get("back") is not None:
        problems.append(f"{where}: \"back\" must be one of {', '.join(BACK)}")
    out.twice = raw.get("twice") is True
    return out


def _read_talks(raw, problems, where):
    """(20c) The talks Create > Companions makes."""
    out: list = []
    if raw is None:
        return out
    if not isinstance(raw, list):
        problems.append(f"{where}: \"talks\" must be a list")
        return out
    import placelib   # (here: it needs this one's neighbours loaded first)
    for number, item in enumerate(raw[:MAX_TALKS], 1):
        at = f"{where}: talk {number}"
        pages = placelib.check_talk({"talk": item}, at, problems).get("talk", {}).get("pages")
        if not pages:
            problems.append(f"{at} has nothing to say")
            continue
        talk = Talk(pages)
        if item.get("if"):
            try:
                talk.condition, talk.asked = compile_condition(item["if"]), item["if"]
            except ConditionError as err:
                problems.append(f"{at}: {err}")
                continue
        out.append(talk)
    return out


def own_id(cid):
    """(20c) Whether this is an id one of a player's own can have."""
    return isinstance(cid, str) and cid.startswith(OWN) and bool(_ID.fullmatch(cid[1:]))


def _plain(text, limit, lines=False):
    """A player's words without characters that can't be seen, cut to length."""
    text = "".join(c if unicodedata.category(c)[0] != "C" or lines and c == "\n" else " " for c in text[:limit * 2])
    return text[:limit] if lines else " ".join(text.split())[:limit]


def own_words(text, player, markup=False):
    """(20c) What one of a player's own says, ready for GameState.fill(): {player} is its player's name,
    and nothing else in brackets means anything (a world's flags are its own). markup: for the text box."""
    name = player.replace("{", "{{")
    return (name.replace("[", "[[") if markup else name).join(part.replace("{", "{{") for part in text.split("{player}"))


def _read_own(raw, cid, name, problems, where) -> Any:
    """(20c) One a player made: what they may say about it, and nothing that belongs to a world."""
    name = _plain(name, MAX_NAME)
    if not name or not _is_asset(raw.get("sprite")):
        problems.append(f"{where}: needs a \"name\" and a \"sprite\"")
        return None
    out = Companion(cid, name, raw["sprite"])
    out.face = raw["face"] if _is_asset(raw.get("face")) else None
    out.voice = raw["voice"] if _is_asset(raw.get("voice")) or raw.get("voice") == "" else "default"
    out.better = read_better(raw.get("better"))
    if raw.get("kind") in KINDS:
        out.kind, out.elements = raw["kind"], tuple(clean_elements(raw.get("elements")))
    out.rogue = raw.get("rogue") is True
    out.attacks = read_attacks(raw.get("attacks"), own=True)
    for item in raw["talks"][:MAX_OWN_TALKS] if isinstance(raw.get("talks"), list) else ():
        pages = _own_pages(item.get("pages")) if isinstance(item, dict) else []
        if pages:
            lv = item.get("from_lv")
            out.talks.append(Talk(pages, from_lv=lv if type(lv) is int and 1 <= lv <= MAX_LV else 1))
    out.talks.sort(key=lambda t: -t.from_lv)   # (the latest that fits comes first)
    for item in raw["comments"][:MAX_OWN_COMMENTS] if isinstance(raw.get("comments"), list) else ():
        text = item.get("text") if isinstance(item, dict) else item
        if isinstance(text, str) and text.strip():
            out.comments.append(Comment(_plain(text, MAX_COMMENT), once=isinstance(item, dict) and item.get("once") is True))
    return out


def _is_asset(value):
    return isinstance(value, str) and bool(_ID.fullmatch(value) or _SHARED.fullmatch(value))


def _own_pages(raw):
    """What one of a player's own says: words, faces and choices, and nothing that happens."""
    import placelib
    out = []
    raw = raw[:MAX_OWN_PAGES] if isinstance(raw, list) else []
    for page in raw:
        text = page.get("text") if isinstance(page, dict) else None
        if not isinstance(text, str):
            continue
        one: dict = {"text": _plain(text, placelib.MAX_TEXT, lines=True)}
        if _is_asset(page.get("face")):
            one["face"] = page["face"]
        if page.get("voice") == "":
            one["voice"] = ""
        choices = []
        for choice in page["choices"][:placelib.MAX_CHOICES] if isinstance(page.get("choices"), list) else ():
            if isinstance(choice, dict) and isinstance(choice.get("text"), str):
                go = choice.get("go")
                choices.append({"text": _plain(choice["text"], placelib.MAX_CHOICE_TEXT) or "...",
                                **({"go": go} if type(go) is int and 0 <= go < len(raw) else {})})
        if choices:
            one["choices"] = choices
        out.append(one)
    return out


def read_better(raw):
    """(20c) What a player's own is better and worse at, as Companion.better has it: each up to
    BETTER, and never more better than worse (what's over isn't counted)."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key in ("hp", "at", "df"):
        value = raw.get(key)
        out["max_hp" if key == "hp" else key] = max(-BETTER, min(BETTER, value)) if type(value) is int else 0
    while sum(out.values()) > 0:
        most = max(out, key=lambda k: out[k])
        out[most] -= 1
    return {k: v for k, v in out.items() if v}


def own_start(better, start: Any, growth: Any):
    """(20c) (start, growth) of a player's own in a world: a new player's there, better and worse."""
    first: dict = {**DEFAULT_START, **start}
    more: Any = dict(growth)
    for key, points in better.items():
        if key == "max_hp":
            first[key] = max(1, round(first[key] * (1 + points / 10)))
            more[key] = max(0, round(more.get(key, 0) * (1 + points / 10)))
        else:
            first[key] += points
    return first, more


def _read_start(raw, problems, where):
    out = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        problems.append(f"{where}: \"start\" must be an object")
        return out
    for key, value in raw.items():
        if key in _START and type(value) is int and _START[key][0] <= value <= _START[key][1]:
            out["max_hp" if key == "hp" else key] = value
        elif key in SLOTS and (value is None or isinstance(value, str) and _ID.fullmatch(value)):
            out[key] = value
        else:
            problems.append(f"{where}: \"start\": \"{key}\" isn't right")
    return out


def _read_battle(raw, out, problems, where):
    """Spells, or a kind and elements with their abilities (19f.1)."""
    spells = raw.get("spells")
    if isinstance(spells, list):
        out.spells = [s for s in spells if isinstance(s, str) and _ID.fullmatch(s)][:4]
    elif spells is not None:
        problems.append(f"{where}: \"spells\" must be a list")
    if raw.get("kind") in KINDS:
        out.kind = raw["kind"]
        out.elements = tuple(clean_elements(raw.get("elements")))
    elif raw.get("kind") is not None:
        problems.append(f"{where}: \"kind\" must be {' or '.join(KINDS)}")
    out.rogue = raw.get("rogue") is True
    out.attacks = read_attacks(raw.get("attacks"))
    if raw.get("attacks") is not None and not isinstance(raw["attacks"], list):
        problems.append(f"{where}: \"attacks\" must be a list of patterns")


def read_attacks(raw, own=False):
    """(20.5b) The ids of the patterns one attacks with. own: "@id" is fine too (its player's own patterns)."""
    return [a for a in dict.fromkeys(a for a in (raw if isinstance(raw, list) else []) if isinstance(a, str))
            if _ID.fullmatch(a.removeprefix(OWN) if own else a)][:MAX_ATTACKS]


def _read_comments(raw, problems, where):
    out: list = []
    if raw is None:
        return out
    if not isinstance(raw, list):
        problems.append(f"{where}: \"comments\" must be a list")
        return out
    for number, item in enumerate(raw[:MAX_COMMENTS], 1):
        at = f"{where}: comment {number}"
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            problems.append(f"{at} needs \"text\"")
            continue
        rooms = item.get("room", [])
        rooms = [rooms] if isinstance(rooms, str) else rooms
        if not isinstance(rooms, list) or not all(isinstance(r, str) for r in rooms):
            problems.append(f"{at}: \"room\" must be a room, or a list of them")
            continue
        comment = Comment(" ".join(item["text"].split())[:MAX_COMMENT], tuple(rooms[:50]), once=item.get("once") is True)
        if "if" in item:
            try:
                comment.condition = compile_condition(item["if"])
            except ConditionError as err:
                problems.append(f"{at}: {err}")
                continue
        out.append(comment)
    return out


# --- A player's companions ---

class _Rules:
    """The world's stat rules with a companion's own start and growth."""

    def __init__(self, rules, who):
        self.rules = rules
        self.start = dict(DEFAULT_START, **{k: v for k, v in rules.start.items() if k not in SLOTS + ("exp", "money")})
        self.start.update(who.start)
        self.levels = rules.levels
        self.growth = who.growth if who.growth is not None else rules.growth
        if who.own:   # (20c)
            self.start, self.growth = own_start(who.better, self.start, rules.growth)
        self.money_name = getattr(rules, "money_name", "G")
        self.extra = ()
        lv: Any = self.start.get("lv", 1)
        if 2 <= lv <= len(self.levels) + 1:
            self.start["exp"] = self.levels[lv - 2]   # (what it takes to be there)

    def bonus(self, item, stat):
        return self.rules.bonus(item, stat)

    def slot(self, item):
        return self.rules.slot(item)

    def name(self, item):
        return self.rules.name(item)


class CompanionState(GameState):
    """One companion of a player's: her own stats and equipment, with the player's bag, flags
    and money."""

    def __init__(self, owner, who):
        self.owner = owner
        self.who = who             # the Companion
        self.here = True           # with the player (False: she left, and is remembered)
        self.reserve = False       # waiting in reserve, by the player's choice
        self.said = set()          # comments with "once" that she's made (their numbers)
        self.back = None           # what she comes back with, if the script said when she left
        super().__init__(_Rules(owner.rules, who))

    @property
    def id(self):
        return self.who.id

    @property
    def name(self):
        return self.who.name

    # (what's the player's)
    @property
    def items(self):
        return self.owner.items

    @items.setter
    def items(self, value):
        pass

    @property
    def flags(self):
        return self.owner.flags

    @flags.setter
    def flags(self, value):
        pass

    @property
    def once(self):
        return self.owner.once

    @once.setter
    def once(self, value):
        pass

    def stat(self, name):
        return self.owner.stat(name) if name == "money" else super().stat(name)

    def change(self, name, add=None, set_to=None):
        if name == "money":
            self.owner.change(name, add, set_to)
        else:
            super().change(name, add, set_to)

    def limit(self, limits):
        """A server's rules on what she wears, and her stats."""
        self.limits = limits
        if limits is None:
            return
        for slot in SLOTS:
            item: Any = self.equipped[slot]
            if item and not limits.item_allowed(item):
                self.equipped[slot] = None
                limits.refused(item)
        for name in ("lv", "exp", "max_hp", "at", "df"):
            _off, cap = limits.stat_limit(name)
            if cap is not None and self.stats[name] > cap:
                self.stats[name] = max(1 if name in ("lv", "max_hp") else cap, cap)
        self.stats["hp"] = min(self.stats["hp"], self.stats["max_hp"])

    def raise_to(self, lv):
        """Up to an LV at once, growing as if by EXP."""
        levels = self.rules.levels
        while self.stats["lv"] < min(lv, MAX_LV):
            before = self.stats["lv"]
            if before - 1 < len(levels):
                self.change("exp", set_to=max(self.stats["exp"], levels[before - 1]))
            if self.stats["lv"] == before:   # (past the last level, or a server's cap)
                break

    def take_off(self):
        """What she wears goes to the player's bag."""
        for slot in SLOTS:
            item: Any = self.equipped[slot]
            if item:
                self.equipped[slot] = None
                self.owner.give(item)

    def to_dict(self):
        return {"id": self.id, "here": self.here, "reserve": self.reserve, "said": sorted(self.said),
                **({"back": self.back} if self.back else {}),
                "stats": {k: v for k, v in self.stats.items() if k != "money"}, "equipped": dict(self.equipped)}

    def read(self, data):
        """What to_dict() saved. Anything invalid is skipped."""
        self.here = data.get("here") is not False
        self.reserve = data.get("reserve") is True
        said = data.get("said")
        self.said = {n for n in said if type(n) is int and 0 <= n < MAX_COMMENTS} if isinstance(said, list) else set()
        self.back = data.get("back") if data.get("back") in BACK else None
        saved: Any = data.get("stats") if isinstance(data.get("stats"), dict) else {}
        for name in ("lv", "max_hp", "at", "df", "hp"):
            if type(saved.get(name)) is int:
                self.change(name, set_to=saved[name])
        if type(saved.get("exp")) is int:
            self.stats["exp"] = max(0, min(STAT_LIMIT, saved["exp"]))
        worn: Any = data.get("equipped") if isinstance(data.get("equipped"), dict) else {}
        for slot in SLOTS:
            if slot in worn:
                item = worn[slot]
                if item is None or (isinstance(item, str) and _ID.fullmatch(item) and self.rules.slot(item) == slot):
                    self.equipped[slot] = item


class Crew:
    """Every companion of a player's, in the order they came (and those who left)."""

    def __init__(self, state, book):
        self.state, self.book = state, book
        self.members = {}         # id -> CompanionState
        self.refused = set()      # (20c) the player's own that a server doesn't take
        self.lost = []            # saved ones this world has no file for (kept as they are)

    def __bool__(self):
        return bool(self.members or self.lost)

    def get(self, cid) -> Any:
        """The CompanionState of someone who's with the player, or None."""
        member: Any = self.members.get(cid)
        return member if member is not None and self._is_here(member) else None

    def _is_here(self, member):
        return member.here and (not member.who.own or self.own_ok and member.id not in self.refused)

    def has(self, cid):
        return self.get(cid) is not None

    @property
    def here(self):
        """Everyone with the player, first first."""
        return [m for m in self.members.values() if self._is_here(m)]

    def active(self, places):
        """Those who come along, when there's room for this many."""
        return [m for m in self.here if not m.reserve][:max(0, places)]

    def waiting(self, places):
        along = self.active(places)
        return [m for m in self.here if m not in along]

    @property
    def _limits(self):
        return self.state.limits

    @property
    def off(self):
        """Whether the server's rules have no companions."""
        return self._limits is not None and not getattr(self._limits, "companions", True)

    @property
    def own_ok(self):
        """(20c) Whether players' own may come: the server's rules say, or else the world."""
        ruled = getattr(self._limits, "companion_own", None) if self._limits is not None else None
        return self.book.own_ok if ruled is None else ruled

    def _back(self, member):
        if member.who.own:   # (20c)
            return "kept"
        ruled = getattr(self._limits, "companion_back", None) if self._limits is not None else None
        return ruled or member.back or member.who.back

    def recruit(self, cid, back=None):
        """They come along. Returns the CompanionState, or None (there's no one like that, they're
        here already, or there are too many)."""
        who = self.book.get(cid)
        if who is None or self.has(cid) or len(self.here) >= MAX_WITH_YOU or who.own and (not self.own_ok or cid in self.refused):
            return None
        member: Any = self.members.pop(cid, None)
        hp = member.stats["hp"] if member is not None and who.own else None
        if member is None:
            member = CompanionState(self.state, who)
            kept = next((item for item in self.lost if item.get("id") == cid), None)
            if kept is not None:   # (20c: its file came back)
                self.lost.remove(kept)
                member.read(kept)
                member.here, hp = True, member.stats["hp"]
            member.limit(self._limits)
        else:
            if back in BACK:
                member.back = back
            if self._back(member) == "caught_up":
                member.raise_to(self.state.stat("lv"))
            member.here, member.reserve, member.back = True, False, None
        if hp is None:   # (20c: going home and back doesn't heal a player's own)
            member.heal()
        self.members[cid] = member   # (last in line)
        return member

    def dismiss(self, cid, back=None):
        """They leave. Returns the CompanionState, or None if they weren't here."""
        member = self.get(cid)
        if member is None:
            return None
        member.back = back if back in BACK else None
        if self._back(member) != "as_left":
            member.take_off()
        member.here = member.reserve = False
        if len(self.members) > MAX_KEPT:
            gone = next(k for k, m in self.members.items() if not m.here)
            del self.members[gone]
        return member

    def bring(self, cid):
        """Out of reserve, and first in line."""
        member = self.get(cid)
        if member is not None:
            member.reserve = False
            self.members = {cid: member, **{k: m for k, m in self.members.items() if k != cid}}

    def to_reserve(self, cid):
        member = self.get(cid)
        if member is not None:
            member.reserve = True

    def heal(self):
        for member in self.here:
            member.heal()

    def gain(self, exp):
        """EXP for everyone who's with the player. Returns the lines of those whose LV went up."""
        lines = []
        for member in self.here:
            before = member.stat("lv")
            member.change("exp", add=exp)
            if member.stat("lv") > before:
                lines.append(f"* {member.name}'s LV increased to {member.stat('lv')}.")
        return lines

    def limit(self, limits):
        for member in self.members.values():
            member.limit(limits)

    def to_list(self):
        return [m.to_dict() for m in self.members.values()] + self.lost

    def read(self, data):
        for item in data[:MAX_KEPT] if isinstance(data, list) else ():
            cid = item.get("id") if isinstance(item, dict) else None
            if not isinstance(cid, str) or not _ID.fullmatch(cid.removeprefix(OWN)) or cid in self.members:
                continue
            who = self.book.get(cid)
            if who is None:
                if len(json.dumps(item)) <= 2000:
                    self.lost.append(item)   # (their file may come back)
                continue
            member = CompanionState(self.state, who)
            member.read(item)
            self.members[cid] = member
