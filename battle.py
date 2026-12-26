"""Battles (step 13): what a world's enemies and battles are, the spells, and the rules of
a fight. The battle screen (battlescreen.py) shows it; bullets.py does the dodging.
What players can do besides fighting (SOUL abilities, magic) is in abilities.py (19f.1).

A world's files (all optional):

    enemies/<id>.json      one enemy:
    {
        "name": "Slime",           what it's called (default: the file's name)
        "sprite": "slime",         its look: sprites/<name>.json in the world (as for NPCs),
                                   with animations idle, hurt, spared, defeated and attack
                                   (only idle is needed); none: a placeholder
        "scale": 3,                how much bigger it's drawn (1 to 8)
        "hp": 40, "attack": 5, "defense": 0,
        "exp": 6, "money": 10,     what defeating it gives (sparing gives the money only)
        "spare_at": 100,           mercy needed to spare it (1 to 100)
        "attacks": ["rain", "aimed", {"pattern": "slime_storm", "strength": 1.5, "below": 50}],
                                   the patterns it attacks with (patterns.py: the game's,
                                   or the world's patterns/ folder). "strength" makes one
                                   faster and busier (0.3 to 4; default from its attack);
                                   "below": only once its HP is at or under that % (1-100)
        "attack_order": "random",  which one each turn, from those it can use: "random",
                                   "order" (one after another, round and round) or "hp"
                                   (the last one listed it can use: list them easiest
                                   first, with "below" on the harder ones)
        "intro": "* A slime oozes up!",
        "flavor": ["* The slime jiggles."],     one shows each turn
        "lines": ["Blub.", "Glorp?"],           what it says before it attacks
        "check": "* SLIME - Wobbly but friendly.",   what ACT > Check says (it always has Check)
        "acts": [{"name": "Pat", "text": "* You pat it. It giggles.", "mercy": 40,
                  "effects": [{"flag": "patted_slime"}]}],
                                   up to 6. "effects" (optional, up to 4) happen too:
                                   {"flag": "x"} sets a flag (true), {"give": "item"} and
                                   {"take": "item"} give or take one of the world's items,
                                   {"heal": 10} heals whoever ACTed, {"mercy": 20} adds
                                   mercy to every enemy in the battle (-100 to 100).
                                   "tired": 30 (19f.1, -100 to 100) makes the enemy that much
                                   more TIRED
        "spared": "* The slime bounces away happily.",
        "defeated": "* The slime melted.",
        "spareable": true,         false: SPARE and Pacify never work on it (default true)
        "weak": ["fire"],          (19f.1) elements that do 1.5 times the damage to it, and
        "resists": ["ice"],        ones that do half (abilities.DAMAGE_ELEMENTS); default none
        "dark": false,             true: made of darkness, so Unleash does 1.5 times the damage
        "tires": true,             false: it never gets TIRED (Ramble gives mercy instead)
        "low_hp": {"below": 30, "lines": ["Blub..."], "flavor": ["* The slime is wobbly."]},
                                   at or under that % of its HP, these take the place of
                                   "lines" and "flavor" (either can be left out)
        "drops": [{"item": "slime_jelly", "chance": 30}],
                                   up to 6 of the world's items (items.json), each with a
                                   chance (1 to 100 %) of being dropped when it's defeated;
                                   sparing it drops nothing
        "sounds": {"hurt": "squish", "defeated": "pop", "voice": "slime"},
                                   its own sounds (the world's sounds/, or the game's) when
                                   it's hit and defeated, and a voice (voices/) for its
                                   lines; any can be left out (the game's hurt sound, none)
        "music": "slime_theme"     its battle music (the world's music/ or the game's), used
                                   when the battle doesn't set any
    }
    Every field is optional, so enemies from before step 16a load as they were.

    battles/<id>.json      a battle a script starts with {"do": "battle", "battle": "<id>"}:
    {
        "name": "Two slimes",              what the battle editor and lists call it (default: the
                                           file's name; players never see it)
        "enemies": ["slime", "slime"],     1 to 3
        "party": [{"name": "Pip", "sprite": "guide", "hp": 40, "at": 8, "df": 2,
                   "spells": ["heal_prayer"], "rogue": false}],   up to 2 allies from the world;
                                           you pick their actions, unless "rogue" (they fight
                                           on their own, like early Susie)
        "music": "battle",                 the world's music/<name> (or the game's); none: the
                                           first enemy's own, else the battle music (19e fix 1:
                                           the world's music/battle, or the game's built-in one)
        "background": "cave",              backgrounds/<name>.png in the world; none: a grid
        "flee": true,                      can you run away? (default yes)
        "game_over": null,                 true / false: whether losing is a Game Over here;
                                           null: the world's setting
        "intro": "* Two slimes block the way!",
        "start_transition": "undertale_start",   (19b) how the screen changes as it starts and
        "end_transition": "undertale_end"        ends (transitions.py); none: the world's
    }
    Or a script names enemies straight away: {"do": "battle", "enemies": ["slime"]}.

    manifest.json "battles": {"game_over": false, "respawn": "save", "revive_text": "..."}
        game_over   losing is a Game Over (the heart shatters; Respawn or Title Screen).
                    Off by default: "You lose" (10% of your money and EXP; back with a
                    quarter of your HP)
        respawn     "save": Respawn goes back to your last save. "revive": you get up
                    where you were, and revive_text says why

        old_spells  (19f.1) true: players can use the spells from before SOUL abilities too
                    (Characters > Spells: up to 4 of battle.SPELLS). Off by default

TIRED (19f.1): each enemy has a meter from 0 to 100% that Ramble and some ACTs fill; at a
quarter of its HP or less it's full at once. A TIRED enemy's attacks are weaker (slower,
fewer bullets), and Pacify spares it.

A server's rules come first (serverrules.py "battles"): they can turn battles off, decide
Game Over, turn rewards off and limit spells. Stats (and whether EXP and LV change) follow
the stat rules as everywhere else. Item drops are rewards too (none when rewards are off),
and what drops or an ACT gives goes through GameState, so a server's item rules apply.

Enemies and battles are made in the game's editors (Create > Enemies, step 16a, enemylib.py;
Create > Battles, step 16b, battlelib.py), which write this format.

Revisit later: ACTs that need a party member (X-Actions), ACTs with conditions, enemies that
change in other ways between turns (phases), and scripts that run on winning or sparing.
(Attacks were revisited in step 14a: patterns, strength, order and HP. Step 16a added ACT
effects, new lines at low HP, item drops, enemies that can't be spared, and an enemy's own
sounds and music. 19f.1 added elements, DARK enemies and TIRED.)
"""
import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from abilities import (ABILITIES, BOOSTS, CHARGE_POWER, DAMAGE_ELEMENTS, DEFAULT_ELEMENTS, ELEMENT_NAMES, GENTLER,
                       RAMBLE_MERCY, RAMBLE_TIRED, RESIST, TIRED_MAX, WEAK, WEAKENED, Buffed, abilities_of)
import builtabilities as ba   # (19f.2)
import soulstates
from patterns import PatternBook

MAX_FILE_BYTES = 64 * 1024
MAX_ENEMIES = 3
MAX_ALLIES = 2
MAX_SPELLS = 4
MAX_TEXT = 300
MAX_LINES = 20
MAX_ACTS = 6
MAX_EFFECTS = 4
MAX_DROPS = 6
EFFECTS = ("flag", "give", "take", "heal", "mercy")   # what an ACT's "effects" can do
SOUNDS = ("hurt", "defeated", "voice")
STAT_LIMIT = 999_999
TP_MAX = 100
DEFEND_TP = 16
GRAZE_TP = 4
FIGHT_TEXT_LIMIT = 30
LOW_TIRED = 0.25      # (19f.1) at this much of its HP or less, an enemy is TIRED
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class BattleError(Exception):
    """Why a battle couldn't start (for the player and the console)."""


# --- Spells (they belong to characters, so they're the game's, not a world's) ---

@dataclass
class Spell:
    id: str
    name: str
    tp: int            # % of the TP bar it costs
    kind: str          # "heal" (an ally), "damage" (an enemy) or "mercy" (an enemy)
    description: str


SPELLS = {
    "heal_prayer": Spell("heal_prayer", "Heal Prayer", 32, "heal", "Heals an ally by half their HP."),
    "rude_buster": Spell("rude_buster", "Rude Buster", 50, "damage", "A strong blast at one enemy."),
    "ice_shock": Spell("ice_shock", "Ice Shock", 16, "damage", "A quick, light hit on one enemy."),
    "pacify": Spell("pacify", "Pacify", 16, "mercy", "Spares an enemy with half its mercy, or low HP."),
}


# --- What worlds describe ---

@dataclass
class Act:
    name: str
    text: str
    mercy: int = 0
    effects: list = field(default_factory=list)   # [(kind, value)]: ("flag", "x"), ("heal", 10)...
    tired: int = 0                                # (19f.1) how much more TIRED it makes the enemy


@dataclass
class Drop:
    item: str
    chance: int               # % (1 to 100)


@dataclass
class LowHp:
    below: int                # % of its HP
    lines: list | None = None        # None: its usual ones
    flavor: list | None = None


@dataclass
class EnemyDef:
    id: str
    name: str
    hp: int = 30
    attack: int = 5
    defense: int = 0
    exp: int = 5
    money: int = 5
    spare_at: int = 100
    sprite: str | None = None
    scale: int = 3
    attacks: list = field(default_factory=list)   # EnemyAttack
    attack_order: str = "random"
    intro: str = ""
    flavor: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    check: str = ""
    acts: list = field(default_factory=list)      # Act, after Check
    spared: str = ""
    defeated: str = ""
    spareable: bool = True
    low_hp: Any = None                         # LowHp, or None
    drops: list = field(default_factory=list)     # Drop
    sounds: dict = field(default_factory=dict)    # "hurt" / "defeated" / "voice" -> name
    music: str | None = None
    weak: tuple = ()          # (19f.1) elements that do more to it...
    resists: tuple = ()       # ...and less
    dark: bool = False        # Unleash does more to it
    tires: bool = True        # False: it never gets TIRED

    def low(self, hp, max_hp):
        """Whether its low-HP lines and flavor are in use at this HP."""
        return self.low_hp is not None and 100 * hp <= self.low_hp.below * max(1, max_hp)


@dataclass
class EnemyAttack:
    pattern: object           # patterns.Pattern
    strength: float | None = None    # None: from the enemy's attack
    below: int | None = None         # only at or under this HP % (None: always)


@dataclass
class AllyDef:
    name: str
    sprite: str | None = None
    hp: int = 30
    at: int = 8
    df: int = 2
    spells: list = field(default_factory=list)
    rogue: bool = False


@dataclass
class BattleDef:
    id: str
    enemies: list                  # enemy ids
    party: list = field(default_factory=list)    # AllyDef
    music: str | None = None
    background: str | None = None
    flee: bool = True
    game_over: bool | None = None
    intro: str = ""
    name: str = ""
    start_transition: str | None = None   # (19b) a transition's name (transitions.py); None: the world's
    end_transition: str | None = None


@dataclass
class WorldBattles:
    """A world's battle settings (manifest.json "battles")."""
    game_over: bool = False
    respawn: str = "save"
    old_spells: bool = False       # (19f.1) players' spells from before SOUL abilities work here
    revive_text: str = "* Usually that would have been the end of you. Here, you just get back up."


class BattleBook:
    """A world's enemies/ and battles/ files, checked. Problems go in `problems`."""

    def __init__(self, root, manifest=None):
        self.root = Path(root)
        self.problems = []
        self.enemies = {}
        self.battles = {}
        self.settings = self._settings(manifest)
        self.patterns = PatternBook(self.root)
        self.problems += self.patterns.problems
        for path in self._files("enemies"):
            enemy = self._enemy(path)
            if enemy is not None:
                self.enemies[enemy.id] = enemy
        for path in self._files("battles"):
            battle = self._battle(path)
            if battle is not None:
                self.battles[battle.id] = battle

    def battle_for(self, args):
        """The BattleDef a script's {"do": "battle"} asks for. Raises BattleError."""
        if "battle" in args:
            battle = self.battles.get(args["battle"])
            if battle is None:
                raise BattleError(f"There's no battle '{args['battle']}' (battles/{args['battle']}.json)")
            return battle
        enemies = list(args.get("enemies") or [])
        if not enemies:
            raise BattleError("A battle needs \"battle\" or \"enemies\"")
        return BattleDef("script", enemies[:MAX_ENEMIES])

    def enemy(self, enemy_id):
        enemy = self.enemies.get(enemy_id)
        if enemy is None:
            raise BattleError(f"There's no enemy '{enemy_id}' (enemies/{enemy_id}.json)")
        return enemy

    def battle_from_data(self, battle_id, data):
        """(BattleDef or None, problems) for a battle's JSON that isn't (or isn't yet) a file
        here: the battle editor's draft. Its problems don't join the book's."""
        kept, self.problems = self.problems, []
        try:
            battle = self._parse_battle(battle_id, data if isinstance(data, dict) else {}, "battle")
            return battle, self.problems
        finally:
            self.problems = kept

    def enemy_from_data(self, enemy_id, data):
        """(EnemyDef, problems) for an enemy's JSON that isn't (or isn't yet) a file here:
        the enemy editor's draft. Its problems don't join the book's."""
        kept, self.problems = self.problems, []
        try:
            enemy = self._parse_enemy(enemy_id, data if isinstance(data, dict) else {}, "enemy")
            return enemy, self.problems
        finally:
            self.problems = kept

    # --- Reading ---

    def _files(self, folder):
        base = self.root / folder
        if not base.is_dir():
            return []
        return [p for p in sorted(base.glob("*.json")) if _ID.fullmatch(p.stem)][:200]

    def _read(self, path):
        where = f"{path.parent.name}/{path.name}"
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("the file is too large")
            data = json.loads(path.read_bytes())
            if not isinstance(data, dict):
                raise ValueError("it must be a JSON object")
            return data, where
        except (OSError, ValueError) as err:
            self.problems.append(f"{where}: couldn't be read ({err})")
            return None, where

    def _settings(self, raw):
        settings = WorldBattles()
        if raw is None:
            return settings
        if not isinstance(raw, dict):
            self.problems.append("manifest.json: \"battles\" must be an object")
            return settings
        if "game_over" in raw:
            if isinstance(raw["game_over"], bool):
                settings.game_over = raw["game_over"]
            else:
                self.problems.append("manifest.json: battles \"game_over\" must be true or false")
        if "respawn" in raw:
            if raw["respawn"] in ("save", "revive"):
                settings.respawn = raw["respawn"]
            else:
                self.problems.append("manifest.json: battles \"respawn\" must be \"save\" or \"revive\"")
        if "old_spells" in raw:   # (19f.1)
            if isinstance(raw["old_spells"], bool):
                settings.old_spells = raw["old_spells"]
            else:
                self.problems.append("manifest.json: battles \"old_spells\" must be true or false")
        if isinstance(raw.get("revive_text"), str) and raw["revive_text"].strip():
            settings.revive_text = raw["revive_text"][:MAX_TEXT]
        return settings

    def _enemy(self, path):
        data, where = self._read(path)
        if data is None:
            return None
        return self._parse_enemy(path.stem, data, where)

    def _parse_enemy(self, enemy_id, data: Any, where):
        enemy = EnemyDef(enemy_id, _text(data.get("name"), 30) or enemy_id.replace("_", " ").title())
        key: Any
        for key, low, high in (("hp", 1, STAT_LIMIT), ("attack", 0, 9999), ("defense", -9999, 9999),
                               ("exp", 0, STAT_LIMIT), ("money", 0, STAT_LIMIT), ("spare_at", 1, 100),
                               ("scale", 1, 8)):
            if key in data:
                value = data[key]
                if type(value) is int and low <= value <= high:
                    setattr(enemy, key, value)
                else:
                    self.problems.append(f"{where}: \"{key}\" must be a whole number from {low} to {high}")
        if "sprite" in data:
            if isinstance(data["sprite"], str) and _ID.fullmatch(data["sprite"]):
                enemy.sprite = data["sprite"]
            else:
                self.problems.append(f"{where}: \"sprite\" must be a look's name")
        if "attacks" in data:
            enemy.attacks = self._attacks(data["attacks"], where)
        if not enemy.attacks:
            enemy.attacks = [EnemyAttack(self.patterns.get("rain"))] if "rain" in self.patterns else []
        if "attack_order" in data:
            if data["attack_order"] in ("random", "order", "hp"):
                enemy.attack_order = data["attack_order"]
            else:
                self.problems.append(f"{where}: \"attack_order\" must be \"random\", \"order\" or \"hp\"")
        if enemy.attacks and all(a.below is not None for a in enemy.attacks):
            self.problems.append(f"{where}: every attack has \"below\", so at full HP it has none (it uses the first)")
        for key in ("intro", "check", "spared", "defeated"):
            if key in data:
                setattr(enemy, key, self._string(data[key], where, key))
        for key in ("flavor", "lines"):
            if key in data:
                values: Any = data[key] if isinstance(data[key], list) else None
                if values is None or not all(isinstance(v, str) for v in values):
                    self.problems.append(f"{where}: \"{key}\" must be a list of texts")
                    values = []
                setattr(enemy, key, [v[:MAX_TEXT] for v in values][:MAX_LINES])
        acts = data.get("acts", [])
        if not isinstance(acts, list):
            self.problems.append(f"{where}: \"acts\" must be a list")
            acts = []
        for raw in acts[:MAX_ACTS]:
            if not isinstance(raw, dict) or not _text(raw.get("name"), 20) or not isinstance(raw.get("text"), str):
                self.problems.append(f"{where}: each act needs a \"name\" and a \"text\"")
                continue
            mercy = raw.get("mercy", 0)
            if type(mercy) is not int or not -100 <= mercy <= 100:
                self.problems.append(f"{where}: act \"{raw['name']}\" \"mercy\" must be from -100 to 100")
                mercy = 0
            tired = raw.get("tired", 0)   # (19f.1)
            if type(tired) is not int or not -100 <= tired <= 100:
                self.problems.append(f"{where}: act \"{raw['name']}\" \"tired\" must be from -100 to 100")
                tired = 0
            if _text(raw["name"], 20).lower() != "check":
                effects = self._effects(raw.get("effects"), where, _text(raw["name"], 20))
                enemy.acts.append(Act(_text(raw["name"], 20), raw["text"][:MAX_TEXT], mercy, effects, tired))
        if len(acts) > MAX_ACTS:
            self.problems.append(f"{where}: at most {MAX_ACTS} acts; the rest are ignored")
        if not enemy.check:
            enemy.check = f"* {enemy.name.upper()} - AT {enemy.attack} DF {enemy.defense}"
        for key in ("spareable", "dark", "tires"):   # (19f.1: dark, tires)
            if key in data:
                if isinstance(data[key], bool):
                    setattr(enemy, key, data[key])
                else:
                    self.problems.append(f"{where}: \"{key}\" must be true or false")
        for key in ("weak", "resists"):   # (19f.1)
            if data.get(key) is None:
                continue
            values = data[key] if isinstance(data[key], list) else [data[key]]
            for value in values:
                if value not in DAMAGE_ELEMENTS:
                    self.problems.append(f"{where}: \"{key}\" has {str(value)[:20]!r}, which isn't an element "
                                         f"({', '.join(DAMAGE_ELEMENTS)})")
            setattr(enemy, key, tuple(e for e in DAMAGE_ELEMENTS if e in values))
        both = [e for e in enemy.weak if e in enemy.resists]
        if both:
            self.problems.append(f"{where}: it can't be weak to {both[0]} and resist it too (it's weak to it)")
            enemy.resists = tuple(e for e in enemy.resists if e not in both)
        if data.get("low_hp") is not None:
            enemy.low_hp = self._low_hp(data["low_hp"], where)
        if "drops" in data:
            enemy.drops = self._drops(data["drops"], where)
        if data.get("sounds") is not None:
            raw = data["sounds"]
            if not isinstance(raw, dict):
                self.problems.append(f"{where}: \"sounds\" must be an object (hurt, defeated, voice)")
                raw = {}
            for key, value in raw.items():
                if key not in SOUNDS:
                    self.problems.append(f"{where}: sounds \"{key}\" isn't one it has ({', '.join(SOUNDS)})")
                elif isinstance(value, str) and _ID.fullmatch(value):
                    enemy.sounds[key] = value
                elif value is not None:
                    self.problems.append(f"{where}: sounds \"{key}\" must be a sound's name")
        if data.get("music") is not None:
            if isinstance(data["music"], str) and _ID.fullmatch(data["music"]):
                enemy.music = data["music"]
            else:
                self.problems.append(f"{where}: \"music\" must be a track's name")
        return enemy

    def _effects(self, raw, where, act):
        if raw is None:
            return []
        if not isinstance(raw, list):
            self.problems.append(f"{where}: act \"{act}\" \"effects\" must be a list")
            return []
        effects = []
        for entry in raw[:MAX_EFFECTS]:
            kind = next(iter(entry), None) if isinstance(entry, dict) and len(entry) == 1 else None
            value = entry.get(kind) if kind else None
            if kind in ("flag", "give", "take") and isinstance(value, str) and _ID.fullmatch(value):
                effects.append((kind, value))
            elif kind in ("heal", "mercy") and type(value) is int and \
                    (1 <= value <= STAT_LIMIT if kind == "heal" else -100 <= value <= 100 and value):
                effects.append((kind, value))
            else:
                self.problems.append(f"{where}: act \"{act}\" has an effect it can't use ({json.dumps(entry)[:60]}); "
                                     "each is one of {\"flag\": name}, {\"give\": item}, {\"take\": item}, "
                                     "{\"heal\": HP} or {\"mercy\": -100 to 100}")
        if len(raw) > MAX_EFFECTS:
            self.problems.append(f"{where}: act \"{act}\" has more than {MAX_EFFECTS} effects; the rest are left out")
        return effects

    def _low_hp(self, raw, where):
        below = raw.get("below") if isinstance(raw, dict) else None
        if type(below) is not int or not 1 <= below <= 99:
            self.problems.append(f"{where}: \"low_hp\" needs \"below\": a % of its HP from 1 to 99")
            return None
        low = LowHp(below)
        for key in ("lines", "flavor"):
            if raw.get(key) is not None:
                values: Any = raw[key] if isinstance(raw[key], list) else None
                if values is None or not all(isinstance(v, str) for v in values):
                    self.problems.append(f"{where}: low_hp \"{key}\" must be a list of texts")
                    continue
                setattr(low, key, [v[:MAX_TEXT] for v in values][:MAX_LINES] or None)
        return low

    def _drops(self, raw, where):
        if not isinstance(raw, list):
            self.problems.append(f"{where}: \"drops\" must be a list")
            return []
        drops = []
        for entry in raw[:MAX_DROPS]:
            item = entry.get("item") if isinstance(entry, dict) else None
            chance = entry.get("chance", 100) if isinstance(entry, dict) else None
            if not isinstance(item, str) or not _ID.fullmatch(item):
                self.problems.append(f"{where}: each drop needs an \"item\" (from items.json)")
            elif type(chance) is not int or not 1 <= chance <= 100:
                self.problems.append(f"{where}: drop '{item}' \"chance\" must be a whole number from 1 to 100")
            else:
                drops.append(Drop(item, chance))
        if len(raw) > MAX_DROPS:
            self.problems.append(f"{where}: at most {MAX_DROPS} drops; the rest are left out")
        return drops

    def _attacks(self, raw, where):
        if not isinstance(raw, list) or not raw:
            self.problems.append(f"{where}: \"attacks\" must list patterns")
            return []
        attacks = []
        entry: Any
        for entry in raw[:12]:
            if isinstance(entry, str):
                entry = {"pattern": entry}
            if not isinstance(entry, dict) or not isinstance(entry.get("pattern"), str):
                self.problems.append(f"{where}: each attack is a pattern's name, or {{\"pattern\": name, ...}}")
                continue
            name = entry["pattern"]
            if name not in self.patterns:
                self.problems.append(f"{where}: there's no pattern '{name}' (patterns/{name}.json, or the game's: "
                                     f"{', '.join(n for n in self.patterns.names() if not self.patterns.get(n).world)})")
                continue
            attack = EnemyAttack(self.patterns.get(name))
            if "strength" in entry:
                value = entry["strength"]
                if isinstance(value, (int, float)) and not isinstance(value, bool) and 0.3 <= value <= 4:
                    attack.strength = float(value)
                else:
                    self.problems.append(f"{where}: attack '{name}' \"strength\" must be from 0.3 to 4")
            if "below" in entry:
                value = entry["below"]
                if type(value) is int and 1 <= value <= 100:
                    attack.below = value
                else:
                    self.problems.append(f"{where}: attack '{name}' \"below\" must be a whole number from 1 to 100")
            attacks.append(attack)
        if len(raw) > 12:
            self.problems.append(f"{where}: at most 12 attacks; the rest are left out")
        return attacks

    def _battle(self, path):
        data, where = self._read(path)
        if data is None:
            return None
        return self._parse_battle(path.stem, data, where)

    def _parse_battle(self, battle_id, data: Any, where):
        enemies = data.get("enemies")
        if not isinstance(enemies, list) or not enemies or not all(isinstance(e, str) for e in enemies):
            self.problems.append(f"{where}: \"enemies\" must list 1 to {MAX_ENEMIES} enemies")
            return None
        if len(enemies) > MAX_ENEMIES:
            self.problems.append(f"{where}: at most {MAX_ENEMIES} enemies; the rest are left out")
        battle = BattleDef(battle_id, enemies[:MAX_ENEMIES])
        battle.name = _text(data.get("name"), 30) or battle_id.replace("_", " ").title()
        for enemy in battle.enemies:
            if enemy not in self.enemies:
                self.problems.append(f"{where}: enemy '{enemy}' doesn't exist (enemies/{enemy}.json)")
        party = data.get("party", [])
        if not isinstance(party, list):
            self.problems.append(f"{where}: \"party\" must be a list")
            party = []
        for raw in party[:MAX_ALLIES]:
            ally = self._ally(raw, where)
            if ally is not None:
                battle.party.append(ally)
        key: Any
        for key in ("music", "background", "start_transition", "end_transition"):
            if key in data and data[key] is not None:
                if isinstance(data[key], str) and _ID.fullmatch(data[key]):
                    setattr(battle, key, data[key])
                else:
                    self.problems.append(f"{where}: \"{key}\" must be a name")
        if "flee" in data:
            if isinstance(data["flee"], bool):
                battle.flee = data["flee"]
            else:
                self.problems.append(f"{where}: \"flee\" must be true or false")
        if data.get("game_over") is not None:
            if isinstance(data["game_over"], bool):
                battle.game_over = data["game_over"]
            else:
                self.problems.append(f"{where}: \"game_over\" must be true, false or null")
        if "intro" in data:
            battle.intro = self._string(data["intro"], where, "intro")
        if battle.background and not (self.root / "backgrounds" / f"{battle.background}.png").is_file():
            self.problems.append(f"{where}: background '{battle.background}' not found "
                                 f"(backgrounds/{battle.background}.png)")
        return battle

    def _ally(self, raw, where):
        if not isinstance(raw, dict) or not _text(raw.get("name"), 20):
            self.problems.append(f"{where}: each party member needs a \"name\"")
            return None
        ally = AllyDef(_text(raw["name"], 20))
        for key, low, high in (("hp", 1, STAT_LIMIT), ("at", -9999, 9999), ("df", -9999, 9999)):
            if key in raw:
                if type(raw[key]) is int and low <= raw[key] <= high:
                    setattr(ally, key, raw[key])
                else:
                    self.problems.append(f"{where}: {ally.name}'s \"{key}\" must be a whole number")
        if isinstance(raw.get("sprite"), str) and _ID.fullmatch(raw["sprite"]):
            ally.sprite = raw["sprite"]
        spells = raw.get("spells", [])
        if isinstance(spells, list):
            ally.spells = [s for s in spells if s in SPELLS][:MAX_SPELLS]
            if len(ally.spells) != len(spells[:MAX_SPELLS]):
                self.problems.append(f"{where}: {ally.name} has spells the game doesn't know "
                                     f"(known: {', '.join(SPELLS)})")
        ally.rogue = raw.get("rogue") is True
        return ally

    def _string(self, value, where, key):
        if isinstance(value, str):
            return value[:MAX_TEXT]
        self.problems.append(f"{where}: \"{key}\" must be text")
        return ""


# --- A fight in progress ---

class Member(Buffed):
    """Someone on your side: you (the player) or an ally from the world. A player has a kind
    ("human" or "monster", 19f.1) and with it their abilities; one without (a world's ally, or a
    player on an older version) has the old spells."""

    def __init__(self, name, hp, max_hp, at, df, spells=(), sheet=None, player=False, rogue=False, lv=1,
                 pid=None, remote=False, sprite=None, kind=None, elements=DEFAULT_ELEMENTS):
        """pid: the player's id on the server (co-op); remote: another player's character,
        chosen for and dodged for on their own computer; sprite: an ally's look name."""
        self.name, self.hp, self.max_hp, self.at, self.df = name, hp, max(1, max_hp), at, df
        self.spells = [s for s in spells if s in SPELLS]
        self.sheet = sheet
        self.player = player
        self.rogue = rogue
        self.lv = lv
        self.pid = pid
        self.remote = remote
        self.sprite = sprite
        self.left = False         # a player who left the battle (out of it until it's tidied)
        self.form = None          # (17c) the form of their look they're in (its battle poses)
        self.defending = False
        self.soul = None          # (19d) a player's SOUL colour: the colour of their hits' numbers
        self.kind = kind          # (19f.1) "human", "monster" or None (the old spells)
        self.elements = tuple(elements)   # a monster's two
        self.buffs = {}           # what lasts a while on them: abilities.BUFF_TURNS
        self.built = None         # (19f.2) the ability built for a SOUL of their own colour (builtabilities.py)
        self.built_used = False   # ...and used already, when it works once per battle
        self.drawing = None       # Draw: the index of the only enemy that attacks (and only them)
        self.charging = None      # Charge: the index of the enemy they hit after its turn
        self.companion: Any = None   # (20b) [their player's id, companion's id]; None: not a companion
        self.chooser: Any = None  # (20b) the player who picks for a companion, in another game (None: this one)
        self.away = False         # (20b) a companion whose player is in another game

    @property
    def elsewhere(self):
        """(20b) Whether another game picks for them."""
        return self.remote or self.chooser is not None

    @property
    def down(self):
        return self.hp <= 0 or self.left


class Foe(Buffed):
    """An enemy in this fight (Buffed, 19f.2: built abilities can weaken it for a while)."""

    def __init__(self, enemy, index):
        self.enemy = enemy
        self.index = index
        self.name = enemy.name
        self.hp = self.max_hp = enemy.hp
        self.mercy = 0
        self.spared = False
        self.defeated = False
        self.attacks_used = 0     # (for "attack_order": "order")
        self.tiredness = 0        # (19f.1) 0 to TIRED_MAX
        self.buffs = {}

    @property
    def gone(self):
        return self.spared or self.defeated

    @property
    def sparable(self):
        return self.enemy.spareable and self.mercy >= self.enemy.spare_at

    @property
    def low(self):
        """Whether its low-HP lines and flavor are in use."""
        return self.enemy.low(self.hp, self.max_hp)

    @property
    def tired(self):
        return self.tiredness >= TIRED_MAX

    def tire(self, amount):
        """(19f.1) More (or less) TIRED. True if that made it TIRED."""
        if not self.enemy.tires:
            return False
        was = self.tired
        self.tiredness = max(0, min(TIRED_MAX, self.tiredness + amount))
        return self.tired and not was

    def tire_if_low(self):
        if self.hp <= self.max_hp * LOW_TIRED:
            self.tire(TIRED_MAX)


class Fight:
    """The numbers of a battle. The screen asks it what happens; it never draws."""

    def __init__(self, battle, enemies, party, flee=True, seed=None, items=None, state=None):
        """party: [Member], you first. enemies: [EnemyDef]. items: the world's ItemBook and
        state: your GameState (for ITEM)."""
        self.battle = battle
        self.foes = [Foe(e, i) for i, e in enumerate(enemies)]
        self.party = party
        self.flee_allowed = flee
        self.rng = random.Random(seed)
        self.items = items
        self.crew = []            # (20b) every companion who came: those there's room for are in the party
        self.state = state
        self.tp = 0
        self.flee_tries = 0
        self.turn = 0
        self.invincible = False     # the enemy editor's test battle: hits do no damage
        self.practice = False       # (19f.2) the SOUL builder's: the TP bar is full every turn
        self.remote_effects = []    # co-op leader: [(player id, [(kind, value)])] for others' games
        self.old_spells = False     # (19f.1) players' old spells work too (the world's or server's say)
        self.off = frozenset()      # abilities and elements a server turned off
        self.built_rules = ba.Rules()   # (19f.2) a server's limits for built abilities
        self.between_players = False    # a copy of a battle between players (duel.py)
        self.pops = []              # [(foe, "weak" / "resist" / "tired" / "mercy", amount)]: words to pop up
        self.parried = []           # [(member, foe, damage, line or None)]: hits that went back
        self.blocked = []           # (19f.2) [member]: whose shields took a hit (co-op tells the others)

    # --- Who's still in it ---

    @property
    def foes_left(self):
        return [f for f in self.foes if not f.gone]

    @property
    def standing(self):
        return [m for m in self.party if not m.down]

    def outcome(self):
        """None while it goes on; "won", "spared" or "lost" once it's over."""
        if not self.standing:
            return "lost"
        if not self.foes_left:
            return "won" if any(f.defeated for f in self.foes) else "spared"
        return None

    # --- Your side's actions; each returns the lines to show ---

    def fight_damage(self, member, foe, accuracy):
        """Damage for a FIGHT with the timing bar's accuracy (0 to 1; None = missed)."""
        if accuracy is None:
            return 0
        base = max(1, member.power - foe.enemy.defense)
        return self.opened(foe, max(1, round(base * (0.5 + 1.7 * max(0.0, min(1.0, accuracy))) + self.rng.randint(0, 2))))

    @staticmethod
    def opened(foe, damage):
        """(19f.2) What a hit does to an enemy whose defence is down."""
        return max(1, round(damage * foe.opening)) if foe.opening != 1.0 else damage

    @staticmethod
    def strike(foe, damage):
        """Hurt an enemy. Returns the line to show if it's defeated, else None."""
        foe.hp = max(0, foe.hp - damage)
        foe.tire_if_low()   # (19f.1)
        if foe.hp == 0 and not foe.gone:
            foe.defeated = True
            return foe.enemy.defeated or f"* {foe.name} was defeated."
        return None

    def act(self, member, foe, act):
        """ACT on an enemy: its text, mercy, and its effects."""
        if act is None:   # Check
            return [foe.enemy.check] + weakness_lines(foe.enemy)
        was = foe.sparable
        foe.mercy = max(0, min(100, foe.mercy + act.mercy))
        lines = [act.text]
        lines += self.effects(member, act.effects)
        lines += self._tire(foe, act.tired)
        if foe.sparable and not was:
            lines.append(f"* {foe.name} looks like it doesn't want to fight any more.")
        return lines

    def effects(self, member, effects):
        """An ACT's effects. Healing and mercy happen in the fight; flags and items in the
        acting player's GameState (another player's, in co-op, in their own game: they wait
        in remote_effects). Returns the lines to show."""
        lines, theirs = [], []
        for kind, value in effects:
            if kind == "heal":
                before = max(member.hp, 0)
                member.hp = min(member.max_hp, before + value)
                if member.hp > before:
                    lines.append(f"* {member.name} recovered {member.hp - before} HP.")
            elif kind == "mercy":
                for other in self.foes_left:
                    other.mercy = max(0, min(100, other.mercy + value))
            elif member.remote or member.away:
                theirs.append((kind, value))
            elif member.player or member.companion is not None:
                lines += apply_effect(self.state, self.items, kind, value)
        pid = member.pid if member.companion is None else member.companion[0]   # (20b: a companion's are their player's)
        if theirs and pid is not None:
            self.remote_effects.append((pid, theirs))
        return lines

    @staticmethod
    def spare(member, foe):
        if foe.sparable:
            foe.spared = True
            return [f"* {member.name} spared {foe.name}.", foe.enemy.spared or f"* {foe.name} left peacefully."]
        if not foe.enemy.spareable:
            return [f"* {member.name} spared {foe.name}.", f"* But {foe.name} can't be spared."]
        return [f"* {member.name} spared {foe.name}.", "* But its name wasn't [yellow]YELLOW[/yellow]..."]

    # --- Spells and abilities ---

    def own_abilities(self, member):
        """(19f.1) The ids of a player's SOUL ability and Unleash, or a monster's magic, less what
        the server turned off."""
        if not member.player and member.companion is None:
            return []
        ids = abilities_of(member.kind, member.soul or "red", member.elements, self.built_of(member) is not None)
        return [a for a in ids if a not in self.off and (a == ba.BUILT_ID or ABILITIES[a].element not in self.off)]

    def built_of(self, member):
        """(19f.2) The ability a player built for their SOUL, as it works here (builtabilities.Built), or
        None: only a human's SOUL of a colour of its own has one."""
        if member.built is None or member.kind != "human" or not soulstates.is_custom(member.soul or "red"):
            return None
        return ba.make(member.built, self.built_rules, soulstates.rgb(member.soul), self.between_players)

    def old_ones(self, member, allowed=None):
        """The ids of the old spells someone can use: a world's ally, a player on an older
        version, or anyone where the world or server lets players use them. allowed: the
        server's list of them (None: any)."""
        if member.kind is not None and not self.old_spells:
            return []
        own = self.own_abilities(member)
        return [s for s in member.spells if s not in own and (allowed is None or s in allowed)]

    def spell(self, member, spell_id) -> Any:
        """The Ability or Spell this member knows by that id, or None."""
        if spell_id in self.own_abilities(member):
            return self.built_of(member) if spell_id == ba.BUILT_ID else ABILITIES[spell_id]
        return SPELLS.get(spell_id) if spell_id in self.old_ones(member) else None

    def can_cast(self, member, spell_id: Any, allowed: Any = None):
        spell = self.spell(member, spell_id)
        if spell_id == ba.BUILT_ID and self.why_not(member, spell):
            return False
        return (spell is not None and self.tp >= spell.tp
                and (allowed is None or spell_id in allowed or spell_id in self.own_abilities(member)))

    @staticmethod
    def why_not(member, built):
        """(19f.2) Why someone can't use their built ability now, besides its TP ("" if they can)."""
        if built is None:
            return "It doesn't work here."
        if built.reason:
            return built.reason
        if "once" in built.drawbacks and member.built_used:
            return "It works once per battle, and you've used it."
        if "hp" in built.drawbacks and member.hp <= math.ceil(member.max_hp * ba.HP_SHARE):
            return "It costs HP, and you don't have enough."
        return ""

    def cast(self, member, spell_id, target, extra=None):
        """target: a Member (for allies), a Foe, or None (for nobody in particular). extra: which
        stat Boost raises (abilities.BOOSTS)."""
        spell: Any = self.spell(member, spell_id) or ABILITIES.get(spell_id) or SPELLS[spell_id]
        self.tp = max(0, self.tp - spell.tp)
        if spell_id == ba.BUILT_ID:
            return self._built(member, spell, target)
        if spell.id in ABILITIES and spell is ABILITIES[spell.id]:
            return self._ability(member, spell, target, extra)
        lines = [f"* {member.name} cast {spell.name.upper()}!"]
        if spell.kind == "heal":
            amount = max(1, target.max_hp // 2)
            before = target.hp
            target.hp = min(target.max_hp, max(target.hp, 0) + amount)
            lines.append(f"* {target.name} recovered {target.hp - max(before, 0)} HP.")
        elif spell.kind == "damage":
            power = 2.6 if spell_id == "rude_buster" else 1.3
            damage = self.opened(target, max(1, round(member.power * power + 4 - target.enemy.defense)))
            lines.append(f"* {target.name} took {damage} damage.")
            defeated = self.strike(target, damage)
            if defeated:
                lines.append(defeated)
        elif spell.kind == "mercy":
            lines.append(self._asleep(target, target.tired or target.mercy >= 50 or target.hp <= target.max_hp // 4))
        return lines

    @staticmethod
    def _asleep(target, sleepy):
        """Pacify: spares an enemy that's sleepy enough (or sparable anyway). Its line."""
        if not target.enemy.spareable:
            return f"* But {target.name} can't be spared."
        if target.sparable or sleepy:
            target.spared = True
            return f"* {target.name} fell asleep, and was spared."
        return f"* But {target.name} wasn't sleepy enough..."

    def _tire(self, foe, amount):
        """(19f.1) Someone made an enemy more (or less) TIRED: the lines to show."""
        if not amount or foe.gone or not foe.enemy.tires or (foe.tired and amount > 0):
            return []
        self.pops.append((foe, "tired", amount))
        if foe.tire(amount):
            return [f"* {foe.name} became [blue]TIRED[/blue]!"]
        return []

    def element_damage(self, foe, element, damage):
        """(19f.1) What an element's damage becomes against an enemy: more if it's weak to it,
        less if it resists it (a word pops up)."""
        if element in foe.enemy.weak or (element == "unleash" and foe.enemy.dark):
            self.pops.append((foe, "weak", 0))
            return max(1, round(damage * WEAK))
        if element in foe.enemy.resists:
            self.pops.append((foe, "resist", 0))
            return max(1, round(damage * RESIST))
        return damage

    def _ability(self, member, ability, target, extra):
        """(19f.1) A SOUL ability, Unleash or a monster's magic: the lines to show."""
        name, kind = member.name, ability.kind
        if kind in ("damage", "unleash"):
            lines = [f"* {name} cast {ability.name.upper()}!"] if kind == "damage" else \
                [f"* {name}'s SOUL shone its power on {target.name}!"]
            defense = target.enemy.defense if kind == "damage" else 0
            damage = max(1, round(member.power * ability.power + 4 - defense))
            damage = self.opened(target, self.element_damage(target, ability.element or kind, damage))
            lines.append(f"* {target.name} took {damage} damage.")
            defeated = self.strike(target, damage)
            return lines + ([defeated] if defeated else [])
        if kind == "heal":
            before = max(target.hp, 0)
            target.hp = min(target.max_hp, before + max(1, target.max_hp // 2))
            return [f"* {name} cast {ability.name.upper()}!", f"* {target.name} recovered {target.hp - before} HP."]
        if kind == "sleep":
            return [f"* {name} cast {ability.name.upper()}!", self._asleep(target, target.tired)]
        if kind == "courage":
            for other in self.standing:
                other.give("courage")
            return [f"* {name}'s Courage reached everyone! They take less damage for 3 turns."]
        if kind == "parry":
            member.give("parry")
            return [f"* {name} is ready to parry the next bullet."]
        if kind == "grace":
            member.give("grace")
            return [f"* {name}'s SOUL feels light. It's faster for 3 turns."]
        if kind == "charge":
            member.charging = target.index
            return [f"* {name} is holding back, waiting for {target.name} to finish..."]
        if kind == "draw":
            member.drawing = target.index
            if len(self.foes_left) == 1:
                return [f"* {name} drew {target.name}'s attention. Its attack will be gentler."]
            return [f"* {name} drew everyone's attention! Only {target.name} attacks, and only {name}."]
        if kind == "boost":
            stat = extra if extra in dict(BOOSTS) else "attack"
            target.give(stat)
            whose = "their own" if target is member else f"{target.name}'s"
            return [f"* {name} raised {whose} {dict(BOOSTS)[stat].lower()} until the end of their next turn."]
        if kind == "ramble":
            lines = [f"* {name} rambled on and on at {target.name}."]
            if target.enemy.tires:
                return lines + (self._tire(target, RAMBLE_TIRED) or
                                ([] if target.tired else [f"* {target.name} is starting to look sleepy."]))
            was = target.sparable
            target.mercy = max(0, min(100, target.mercy + RAMBLE_MERCY))
            self.pops.append((target, "mercy", RAMBLE_MERCY))
            lines.append(f"* {target.name} never gets tired, but it enjoyed the chat.")
            if target.sparable and not was:
                lines.append(f"* {target.name} looks like it doesn't want to fight any more.")
            return lines
        return []

    def _built(self, member, built, target):
        """(19f.2) An ability someone built: every part of it, on whoever each is for. The lines to show."""
        enemy = target if isinstance(target, Foe) else None
        lines = [ba.battle_line(built.data, member.name, enemy.name if enemy is not None else "everyone")]
        said, lost = [], []
        if "hp" in built.drawbacks:
            member.hp = max(1, member.hp - math.ceil(member.max_hp * ba.HP_SHARE))
        if "hurt" in built.drawbacks:
            member.give("hurt", ba.HURT_TURNS)
        member.built_used = True
        for part in built.parts:
            what, i, turns, every = ba.PARTS[part["part"]], part["step"] - 1, part.get("turns", 1), part.get("all", False)
            if not what.foe:
                who = self.standing if every else [member]
                name = "Everyone" if len(who) > 1 else who[0].name
                said += self.help_from(what, i, turns, who, name)
                continue
            foes = list(self.foes_left) if every else [enemy] if enemy is not None and not enemy.gone else []
            for foe in foes:
                said += self._harm(member, what, i, turns, foe, lost)
        return lines + ba.pages(said) + lost

    @staticmethod
    def help_from(what, i, turns, who, name):
        """One of a built ability's parts for your side. What to say about it."""
        if what.id == "heal":
            got = 0
            for one in who:
                before: Any = max(one.hp, 0)
                one.hp = min(one.max_hp, before + max(1, round(one.max_hp * ba.HEAL[i])))
                got += one.hp - before
            return [f"{name} recovered HP." if name == "Everyone" else f"{name} recovered {got} HP."]
        if what.id == "shield":
            for one in who:
                one.give("shield", ba.SHIELD[i])
            return [f"{name} has a shield."]
        for one in who:
            one.give_built(what.id, i + 1, turns + (1 if what.after else 0))
        their = "Everyone's" if name == "Everyone" else f"{name}'s"
        return [{"power": f"{their} attack went up.", "guard": f"{their} defence went up.",
                 "regen": f"{name} will heal a little each turn.", "swift": f"{their} SOUL feels light.",
                 "tiny": f"{their} SOUL shrank."}[what.id]]

    def _harm(self, member, what, i, turns, foe, lost):
        """One of a built ability's parts for one enemy. What to say; lost: the lines of the ones it beat."""
        if foe.gone:
            return []
        if what.id == "damage":
            damage = self.opened(foe, max(1, round(member.power * ba.DAMAGE[i] + 4 - foe.enemy.defense)))
            beaten = self.strike(foe, damage)
            if beaten:
                lost.append(beaten)
            return [f"{foe.name} took {damage} damage."]
        if what.id == "tired":
            if not foe.enemy.tires:
                return [f"{foe.name} never gets tired."]
            return [line[2:] for line in self._tire(foe, ba.TIRED[i])] or [f"{foe.name} looks sleepier."]
        if what.id == "mercy":
            was = foe.sparable
            foe.mercy = max(0, min(100, foe.mercy + ba.MERCY[i]))
            self.pops.append((foe, "mercy", ba.MERCY[i]))
            return [f"{foe.name} doesn't want to fight any more."] if foe.sparable and not was else []
        foe.give_built(what.id, i + 1, turns + (1 if what.after else 0))
        return [f"{foe.name}'s {'attack' if what.id == 'weaken' else 'defence'} went down."]

    def release_charges(self):
        """(19f.1) After the enemies' turn: everyone who used Charge hits. Returns
        [(member, foe, damage, [lines])]."""
        out = []
        for member in self.party:
            index, member.charging = member.charging, None
            if index is None or member.down or not self.foes_left:
                continue
            foe = self.foes[index] if not self.foes[index].gone else self.foes_left[0]
            damage = self.opened(foe, max(1, round(member.power * CHARGE_POWER + 4 - foe.enemy.defense)))
            defeated = self.strike(foe, damage)
            out.append((member, foe, damage, [f"* {member.name} struck back! {foe.name} took {damage} damage."]
                        + ([defeated] if defeated else [])))
        return out

    def usable_items(self, planned=()):
        """[(item id, Item, count)] that can be used in a battle (consumables that heal). planned:
        (20b) the items others will use this turn, picked before."""
        if self.items is None or self.state is None:
            return []
        out = []
        for item_id, count in self.state.items.items():
            item: Any = self.items.get(item_id) if item_id in self.items else None
            count -= list(planned).count(item_id)
            if item is not None and item.type == "consumable" and count > 0:
                out.append((item_id, item, count))
        return out

    def use_item(self, member, item_id, target):
        item = self.items.get(item_id)
        if not member.elsewhere and not self.state.take(item_id):
            return [f"* There's no {item.name} left."]
        lines = [f"* {member.name} used the {item.name}."]
        # (another player's item: their own game takes it from their bag)
        if item.heal:
            before = max(target.hp, 0)
            target.hp = min(target.max_hp, before + item.heal)
            lines.append(f"* {target.name} recovered {target.hp - before} HP."
                         if target.hp < target.max_hp else f"* {target.name}'s HP was maxed out.")
        return lines

    def defend(self, member):
        member.defending = True
        self.tp = min(TP_MAX, self.tp + DEFEND_TP)

    def flee_chance(self):
        """How likely running away works: the stronger the enemies are next to your party,
        the less likely. Each failed try makes the next a little easier."""
        if not self.flee_allowed:
            return 0.0
        ours = sum(m.at + m.df + m.max_hp / 4 for m in self.standing) or 1
        theirs = sum(f.enemy.attack * 3 + f.enemy.defense + f.hp / 4 for f in self.foes_left) or 1
        return max(0.05, min(0.95, 1.3 * ours / (ours + theirs) + 0.1 * self.flee_tries))

    def try_flee(self):
        if self.rng.random() < self.flee_chance():
            return True
        self.flee_tries += 1
        return False

    def rogue_attack(self, member):
        """What a rogue ally does on its own: hit a random enemy."""
        foes = self.foes_left
        if not foes:
            return []
        foe = self.rng.choice(foes)
        damage = self.fight_damage(member, foe, self.rng.uniform(0.3, 1.0))
        lines = [f"* {member.name} attacked {foe.name} on their own! {damage} damage."]
        defeated = self.strike(foe, damage)
        return lines + ([defeated] if defeated else [])

    # --- The enemies' turn ---

    def attacks(self):
        """[(patterns.Pattern, strength, foe)] for this turn: one from each enemy still here
        (bullets.Wave plays them together)."""
        out: list = []
        crowd = max(1, len(self.foes_left)) ** 0.5   # (several at once: each a little gentler)
        drawn = {m.drawing for m in self.standing if m.drawing is not None}   # (19f.1) Draw: only these attack
        for foe in self.foes_left:
            if drawn and foe.index not in drawn:
                continue
            attack = self.choose_attack(foe)
            if attack is None:
                continue
            strength = attack.strength if attack.strength is not None else 0.6 + foe.enemy.attack / 8
            if foe.tired:   # (19f.1)
                strength *= WEAKENED
            if drawn and len(self.foes_left) == 1:
                strength *= GENTLER
            out.append((attack.pattern, strength / crowd, foe))
        return out

    def faces(self, group, attacks):
        """(19f.1) Which of this turn's attacks the box of these members has: all of them, unless
        someone used Draw: then the one they drew is theirs alone."""
        drawing = {m.drawing for m in group if m.drawing is not None and not m.down}
        if drawing:
            return [a for a in attacks if a[2].index in drawing]
        if any(m.drawing is not None for m in self.standing):
            return []
        return attacks

    def choose_attack(self, foe) -> Any:
        """The EnemyAttack a foe uses this turn, by its "attack_order"."""
        attacks = foe.enemy.attacks
        if not attacks:
            return None
        percent = 100 * foe.hp / max(1, foe.max_hp)
        usable = [a for a in attacks if a.below is None or percent <= a.below] or attacks[:1]
        order = foe.enemy.attack_order
        if order == "hp":
            return usable[-1]
        if order == "order":
            attack = usable[foe.attacks_used % len(usable)]
            foe.attacks_used += 1
            return attack
        return self.rng.choice(usable)

    def hit(self, source=None, target="one", among=None):
        """A bullet hit. source: the Foe whose attack it was (its attack sets the damage;
        None: the strongest one here); target: "one" (a random member standing) or "all".
        among: who the soul that was hit dodges for (co-op: each player for themselves;
        None: everyone). Returns [(member, damage)]; a parried hit (19f.1) hurts nobody here: it's
        in `parried`."""
        standing = [m for m in (self.party if among is None else among) if not m.down]
        if not standing or (source is not None and source.gone):
            return []
        drawing = [m for m in standing if m.drawing is not None]   # (19f.1) Draw: only them
        if not drawing and any(m.drawing is not None for m in self.standing):
            return []
        standing = drawing or standing
        parrying: Any = next((m for m in standing if m.has("parry")), None)
        if parrying is not None and self.foes_left:
            parrying.drop("parry")
            foe = source or max(self.foes_left, key=lambda f: f.enemy.attack)
            damage = self.opened(foe, max(1, round(parrying.power * 1.2) + foe.enemy.attack))
            self.parried.append((parrying, foe, damage, self.strike(foe, damage)))
            return []
        members = standing if target == "all" else [self.rng.choice(standing)]
        power: Any = source.enemy.attack * source.weakening if source is not None else \
            max((f.enemy.attack * f.weakening for f in self.foes_left), default=1)   # (19f.2: it can be weakened)
        out = []
        for member in members:
            if member.block():   # (19f.2) their shield took it
                self.blocked.append(member)
                continue
            damage = member.taken(max(1, round(power) - member.df // 5))   # (19f.1: DEFEND, Courage, Boost)
            if self.invincible:
                damage = 0
            member.hp -= damage
            out.append((member, damage))
        return out

    def graze(self, count=1):
        self.tp = min(TP_MAX, self.tp + GRAZE_TP * count)

    def new_turn(self):
        """Before you choose again: guards drop, and the fallen get back up a little."""
        self.turn += 1
        if self.practice:
            self.tp = TP_MAX
        for foe in self.foes:
            foe.tick()   # (19f.2)
        for member in self.party:
            member.defending = False
            member.regrow()   # (19f.2)
            member.tick()   # (19f.1)
            member.drawing = member.charging = None
            if member.down:
                healed: int = min(member.max_hp, member.hp + max(1, member.max_hp // 8))
                member.hp = healed
                if healed > 0:
                    member.hp = max(member.hp, 1)

    def flavor(self):
        lines = [line for f in self.foes_left
                 for line in ((f.enemy.low_hp.flavor if f.low else None) or f.enemy.flavor)]
        return self.rng.choice(lines) if lines else f"* {self.foes_left[0].name} is in the way." \
            if self.foes_left else ""

    @staticmethod
    def talk_lines(foe):
        """What a foe can say before it attacks (its low-HP lines once it's low)."""
        return (foe.enemy.low_hp.lines if foe.low else None) or foe.enemy.lines

    def drops(self):
        """Roll each defeated enemy's drops (spared ones drop nothing): [item id]."""
        out = []
        for foe in self.foes:
            if foe.defeated:
                out += [d.item for d in foe.enemy.drops if self.rng.random() * 100 < d.chance]
        return out

    def rewards(self):
        """(EXP, money) earned: EXP for each enemy defeated, money for each defeated or spared."""
        exp = sum(f.enemy.exp for f in self.foes if f.defeated)
        money = sum(f.enemy.money for f in self.foes if f.gone)
        return exp, money


def weakness_lines(enemy):
    """(19f.1) What Check adds about an enemy's elements."""
    parts = []
    if enemy.weak:
        parts.append(f"Weak to {_and([ELEMENT_NAMES[e] for e in enemy.weak])}.")
    if enemy.resists:
        parts.append(f"Resists {_and([ELEMENT_NAMES[e] for e in enemy.resists])}.")
    lines = [f"* {' '.join(parts)}"] if parts else []
    if enemy.dark:
        lines.append("* It's made of darkness. A SOUL's light hurts it more.")
    return lines


def _and(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


# --- After a battle: what it does to your stats ---

def apply_effect(state, items, kind, value):
    """An ACT's flag or item effect on a GameState (whose rules, a server's too, decide
    what's allowed). Returns the lines to show."""
    if state is None:
        return []
    name = items.get(value).name if items is not None and value in items else value.replace("_", " ")
    if kind == "flag":
        state.set(value, True)
    elif kind == "give":
        before = state.count(value)
        state.give(value)
        if state.count(value) > before:
            return [f"* You got the {name}."]
    elif kind == "take" and state.take(value):
        return [f"* You handed over the {name}."]
    return []


def give_drops(state, items, dropped):
    """Put what enemies dropped in your bag. Returns the lines to show."""
    lines = []
    for item_id in dropped:
        if state is None or items is None or item_id not in items:
            continue
        before = state.count(item_id)
        state.give(item_id)
        if state.count(item_id) > before:
            lines.append(f"* You found the {items.get(item_id).name}.")
    return lines


def win(state, exp, money, rewards=True):
    """Give the rewards. Returns the lines to show (with a level up if there is one).
    What a server's stat rules stop (EXP off, a money cap) simply isn't given."""
    if not rewards:
        return ["* You won!"]
    lv, before_exp, before_money = state.stat("lv"), state.stats["exp"], state.stats["money"]
    state.change("exp", add=exp)
    state.change("money", add=money)
    name = getattr(state.rules, "money_name", "G")
    lines = [f"* You won! Got {state.stats['exp'] - before_exp} EXP and "
             f"{state.stats['money'] - before_money} {name}."]
    if state.stat("lv") > lv:
        lines.append(f"* Your LV increased to {state.stat('lv')}.")
    return lines


def lose(state):
    """"You lose": 10% of your money and EXP (rounded down; never below 0, nor taking
    your LV away), and you're back with a quarter of your max HP (rounded down, at
    least 1). Returns the lines to show."""
    levels, lv = list(state.rules.levels), state.stats["lv"]
    floor = levels[lv - 2] if 2 <= lv <= len(levels) + 1 else 0
    before_money, before_exp = state.stats["money"], state.stats["exp"]
    state.change("money", add=-(before_money // 10))
    state.change("exp", set_to=max(floor, before_exp - before_exp // 10, 0) if before_exp >= floor else before_exp)
    state.change("hp", set_to=max(1, state.stats["max_hp"] // 4))
    name = getattr(state.rules, "money_name", "G")
    return ["* You lose...", f"* You dropped {before_money - state.stats['money']} {name} and lost "
            f"{before_exp - state.stats['exp']} EXP."]


def _text(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""
