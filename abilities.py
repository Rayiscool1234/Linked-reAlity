"""(19f.1) What characters can do in battles: a human's SOUL abilities and Unleash, a monster's
magic. Only what they are, no rules and no pygame (battle.py and duel.py play them out,
battlescreen.py shows them).

Every character is a human or a monster (the character editor). Everyone has five buttons:

    human     FIGHT  ACT    ITEM  SPARE  DEFEND     the ACT list also has Unleash and the
                                                    ability of their SOUL's colour
    monster   FIGHT  MAGIC  ITEM  SPARE  DEFEND     MAGIC has their two spells, and an Action
                                                    that opens the enemy's ACTs (0% TP)

A monster has two different elements. The first gives "<Element> Buster" (50% TP), the second
"<Element> Shock" (32%); Heal gives Heal Prayer and Sleep gives Pacify instead, in either
place. An enemy can be weak to elements (1.5 times the damage) or resist them (half).

A SOUL of a custom colour has Unleash and the ability its owner built for it ("built",
19f.2: builtabilities.py has those).

    abilities_of("human", soul="cyan")               ["unleash", "parry"]
    abilities_of("monster", elements=("fire", "heal"))   ["fire_buster", "heal_prayer"]
    ABILITIES["parry"].tp, .kind, .target, .description

The four spells from before 19f.1 (battle.SPELLS) belong to the world's allies. Players can use
theirs again where a world (manifest "battles": {"old_spells": true}) or a server says so.
"""
from dataclasses import dataclass
from typing import Any

KINDS = ("human", "monster")
KIND_NAMES = {"human": "Human", "monster": "Monster"}
ELEMENTS = ("elec", "dark", "star", "fire", "ice", "light", "wind", "heal", "sleep")
DAMAGE_ELEMENTS = ELEMENTS[:7]      # the ones enemies can be weak to or resist
ELEMENT_NAMES = {"elec": "Elec", "dark": "Dark", "star": "Star", "fire": "Fire", "ice": "Ice",
                 "light": "Light", "wind": "Wind", "heal": "Heal", "sleep": "Sleep"}
ELEMENT_WORDS = {"elec": "lightning", "dark": "darkness", "star": "stars", "fire": "fire", "ice": "ice",
                 "light": "holy light", "wind": "wind"}   # "a strong blast of..."
ELEMENT_COLOURS = {"elec": (255, 235, 90), "dark": (190, 110, 255), "star": (255, 200, 120), "fire": (255, 120, 60),
                   "ice": (130, 215, 255), "light": (255, 255, 215), "wind": (150, 255, 180),
                   "heal": (110, 255, 110), "sleep": (110, 165, 255)}
DEFAULT_ELEMENTS = ("dark", "heal")
MONSTER_SOUL = "#ffffff"            # a monster's SOUL: white, and upside down
WEAK, RESIST = 1.5, 0.5             # what an element does to an enemy weak to it, or resisting it
SOUL_TP, UNLEASH_TP = 25, 80


@dataclass(frozen=True)
class Ability:
    id: str
    name: str
    tp: int               # % of the TP bar it costs
    kind: str             # what it does (battle.Fight.cast)
    target: str           # who it's for: "foe", "ally" (or yourself), or "none" (nobody to pick)
    description: str      # one line, under the list
    duel: str = ""        # the same, in a battle between players ("" = as usual)
    element: str | None = None   # what it hits with
    power: float = 0.0    # damage: this many times your AT
    colour: tuple | None = None  # its name's colour in the lists


def _soul(ability_id, name, colour, target, description, duel=""):
    return Ability(ability_id, name, SOUL_TP, ability_id, target, description, duel, colour=colour)


ABILITIES = {a.id: a for a in (
    Ability("unleash", "Unleash", UNLEASH_TP, "unleash", "foe",
            "A huge blast of your SOUL's light. DARK enemies take even more; nothing resists it.",
            "A huge blast of your SOUL's light. DF doesn't help against it.", power=3.8, colour=(255, 255, 255)),
    _soul("courage", "Courage", (255, 70, 70), "none", "Everyone on your side takes a third less damage for 3 turns.",
          "You take a third less damage for 3 turns."),
    _soul("charge", "Charge", (255, 170, 40), "foe", "Hits the enemy right after its turn.",
          "Hits them after this turn's attacks."),
    _soul("draw", "Draw", (255, 230, 60), "foe", "Only this enemy attacks, and only you. If it's alone, its attack "
          "is gentler.", "Their next attack does half the damage to you."),
    _soul("boost", "Boost", (70, 220, 70), "ally", "Raises an ally's attack or defence until the end of their next turn.",
          "Raises your attack until the end of your next turn."),
    _soul("parry", "Parry", (90, 235, 255), "none", "The first bullet that hits you this turn goes back to the enemy.",
          "The first bullet that hits you this turn goes back to them."),
    _soul("grace", "Grace", (100, 140, 255), "none", "Your SOUL moves faster in the box for 3 turns."),
    _soul("ramble", "Ramble", (235, 110, 240), "foe", "Talk its ear off: +50% TIRED (or +20% mercy, if it never tires).",
          "Talk their ear off: their next attack is weaker."),
)}
for _element in DAMAGE_ELEMENTS:
    _name = ELEMENT_NAMES[_element]
    for _form, _tp, _power, _words in (("Buster", 50, 2.6, "A strong blast"), ("Shock", 32, 1.8, "A quick hit")):
        _id = f"{_element}_{_form.lower()}"
        _of = f"{_words} of {ELEMENT_WORDS[_element]}"
        ABILITIES[_id] = Ability(_id, f"{_name} {_form}", _tp, "damage", "foe", f"{_of} at one enemy.", f"{_of}.",
                                 _element, _power, ELEMENT_COLOURS[_element])
ABILITIES["heal_prayer"] = Ability("heal_prayer", "Heal Prayer", 32, "heal", "ally", "Heals an ally by half their HP.",
                                   "Heals you by half your HP.", "heal", colour=ELEMENT_COLOURS["heal"])
ABILITIES["pacify"] = Ability("pacify", "Pacify", 16, "sleep", "foe", "Spares a TIRED enemy (its name is blue).",
                              "A lullaby: their next attack is weaker.", "sleep", colour=ELEMENT_COLOURS["sleep"])

SOUL_ABILITIES = {"red": "courage", "orange": "charge", "yellow": "draw", "green": "boost", "cyan": "parry",
                  "blue": "grace", "magenta": "ramble"}   # a human's, by their SOUL's colour
BOOSTS = (("attack", "Attack"), ("defence", "Defence"))   # what Boost can raise


def clean_kind(value):
    """"human" or "monster"; anything else (characters from before 19f.1) is a human."""
    return value if value in KINDS else "human"


def clean_elements(value):
    """A monster's two elements, always two different ones."""
    out = []
    for element in value if isinstance(value, (list, tuple)) else ():
        if isinstance(element, str) and element in ELEMENTS and element not in out:
            out.append(element)
    for element in DEFAULT_ELEMENTS + ELEMENTS:
        if len(out) >= 2:
            break
        if element not in out:
            out.append(element)
    return tuple(out[:2])


def spell_for(element, first):
    """The id of the spell an element gives in the first or second place."""
    if element == "heal":
        return "heal_prayer"
    if element == "sleep":
        return "pacify"
    return f"{element}_{'buster' if first else 'shock'}"


def abilities_of(kind, soul="red", elements=DEFAULT_ELEMENTS, built=False):
    """The ids of what a character can do. soul: a SOUL colour (soulstates). built: a custom one
    has an ability built for it (19f.2; its id is "built")."""
    if kind == "monster":
        first, second = clean_elements(elements)
        return [spell_for(first, True), spell_for(second, False)]
    if kind == "human":
        own = SOUL_ABILITIES.get(soul) or ("built" if built else None)
        return ["unleash"] + ([own] if own else [])
    return []


def words_for(kind, elements=DEFAULT_ELEMENTS):
    """How a character's kind is shown: "Human", or "Monster (Fire, Heal)"."""
    if kind == "monster":
        return f"Monster ({', '.join(ELEMENT_NAMES[e] for e in clean_elements(elements))})"
    return "Human"


def action_name(name):
    """A monster's Action in the MAGIC list, named after them as in DELTARUNE: "N-Action"."""
    first = next((c for c in str(name) if c.isalnum()), "")
    return f"{first.upper()}-Action" if first else "Action"


# --- What lasts a while on someone: "courage", "grace", "attack", "defence", "parry"... ---

BUFF_TURNS = {"courage": 3, "grace": 3, "attack": 2, "defence": 2, "parry": 1, "weakened": 9, "halved": 9}
LASTING = ("weakened", "halved")   # (between players) until the next attack, not for so many turns
# (19f.2) The lasting parts of built abilities, at their three strengths: "power1" to "power3"...
BUILT = {"power": (1.25, 1.5, 1.8),    # your AT, this many times
         "guard": (0.8, 0.65, 0.5),    # the damage you take
         "weaken": (0.8, 0.65, 0.5),   # an enemy's (or a player's) attack
         "expose": (1.2, 1.35, 1.5),   # the damage an enemy takes
         "regen": (0.08, 0.14, 0.2),   # of max HP, at the end of each turn
         "swift": (1.2, 1.4, 1.6),     # the SOUL's speed
         "tiny": (0.8, 0.65, 0.5)}     # the SOUL's size
HURT = 1.5                 # the "hurt" drawback: the damage you take
BUFF_TURNS.update({f"{name}{step}": 1 for name in BUILT for step in (1, 2, 3)}, shield=1, hurt=2)   # (shield: hits, not turns)
BUFF_WORDS = {"courage": "Courage", "grace": "Grace", "attack": "Attack up", "defence": "Defence up",
              "parry": "Parry", "weakened": "Weaker", "halved": "Draw"}
ATTACK_UP = 1.5            # Boost: your AT, this many times
DEFENCE_UP = 0.6           # Boost: the damage you take
COURAGE = 2 / 3            # Courage: the damage everyone takes
GRACE = 1.4                # Grace: the SOUL's speed
WEAKENED = 0.6             # Ramble and Pacify between players, and a TIRED enemy: an attack's strength
GENTLER = 0.65             # Draw on an enemy that's alone: its attack's strength
CHARGE_POWER = 1.6
RAMBLE_TIRED, RAMBLE_MERCY = 50, 20
TIRED_MAX = 100


class Buffed:
    """Someone things can last a while on (battle.Member, duelrules.Side). Needs .at and
    .defending."""
    buffs: Any = None
    hp: Any
    at: Any
    max_hp: Any
    defending: Any

    def give(self, buff, turns=None):
        if self.buffs is None:
            self.buffs = {}
        self.buffs[buff] = BUFF_TURNS[buff] if turns is None else turns

    def give_built(self, name, step, turns):
        """(19f.2) A lasting part of a built ability. A weaker one doesn't take a stronger one's place."""
        for other in (1, 2, 3):
            if self.has(f"{name}{other}"):
                if other > step:
                    return
                self.drop(f"{name}{other}")
        self.give(f"{name}{step}", turns)

    def best(self, name):
        """(19f.2) What a built ability's part does to them now: its factor (BUILT), or None."""
        return next((BUILT[name][step - 1] for step in (3, 2, 1) if self.has(f"{name}{step}")), None)

    def block(self):
        """(19f.2) A shield takes this hit. True if there was one."""
        if not self.has("shield"):
            return False
        self.buffs["shield"] -= 1
        if self.buffs["shield"] <= 0:
            self.drop("shield")
        return True

    def has(self, buff):
        return bool(self.buffs) and self.buffs.get(buff, 0) > 0

    def drop(self, buff):
        if self.buffs:
            self.buffs.pop(buff, None)

    def tick(self):
        """A turn is over: everything has one turn less left (and a shield is gone)."""
        self.buffs = {k: n - 1 for k, n in (self.buffs or {}).items() if n > 1 and k != "shield"}

    @property
    def power(self):
        """AT as it is right now (Boost raises it, and so can a built ability: the most counts)."""
        up = max(ATTACK_UP if self.has("attack") else 1.0, self.best("power") or 1.0)
        return round(self.at * up) if up != 1.0 else self.at

    @property
    def soul_speed(self):
        return max(GRACE if self.has("grace") else 1.0, self.best("swift") or 1.0)

    @property
    def soul_size(self):
        return self.best("tiny") or 1.0

    @property
    def weakening(self):
        """(19f.2) What a built ability does to the damage of their attacks."""
        return self.best("weaken") or 1.0

    @property
    def opening(self):
        """(19f.2) ...and to the damage they take, when they're the enemy."""
        return self.best("expose") or 1.0

    def regrow(self):
        """(19f.2) At the end of a turn: what a built ability's healing gives back. The HP gained."""
        share, before = self.best("regen"), self.hp
        if share is None or self.hp <= 0:
            return 0
        self.hp = min(self.max_hp, self.hp + max(1, round(self.max_hp * share)))
        return self.hp - before

    def taken(self, damage: Any):
        """What's left of a hit's damage after DEFEND, Courage and Boost (at least 1)."""
        if self.defending:
            damage = max(1, damage // 2)
        times: Any
        for buff, times in (("courage", COURAGE), ("defence", DEFENCE_UP), ("halved", 0.5)):
            if self.has(buff):
                damage = max(1, round(damage * times))
        for times in (self.best("guard"), self.best("expose"), HURT if self.has("hurt") else None):   # (19f.2)
            if times is not None:
                damage = max(1, round(damage * times))
        return damage


def clean_buffs(value):
    """Buffs as another player's game sent them, checked: {name: turns left}."""
    if not isinstance(value, dict):
        return {}
    return {k: n for k, n in value.items() if k in BUFF_TURNS and type(n) is int and 0 < n <= 9}
