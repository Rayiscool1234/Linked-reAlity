"""The rules of a battle between two players (step 14c), without a screen: who hits how hard, what
abilities, the old spells, draws and giving up do. A friendly battle's rules run in the challenger's
game (duel.py); a serious fight's run on the server (20.5a, serious.py), so this needs no pygame.

    side = side_from(pid, me, patterns, allowed, own)     # what a player's game sent about them
    rules = Duel(side, other_side, allowed_spells=...)
    lines, attackers, ending = rules.resolve({pid: plan, ...})     # both have picked
    rules.hit(pid)        # a bullet hit them: the damage
    rules.snapshot()      # everything a game needs to show it
"""
import math
import random
from typing import Any

from abilities import ABILITIES, CHARGE_POWER, DEFAULT_ELEMENTS, KINDS, WEAKENED, Buffed, abilities_of, clean_elements
import builtabilities as ba   # (19f.2)
from battle import DEFEND_TP, GRAZE_TP, SPELLS, TP_MAX, Fight
from ownattacks import OWN, STRONGEST
import soulstates

STRENGTH_LOW, STRENGTH_HIGH = 0.4, STRONGEST
DEFAULT_ATTACKS = ("rain", "aimed")
DUEL_SPELLS = ("heal_prayer", "rude_buster", "ice_shock")
MAX_ATTACKS = 4


def take_kind(member, data):
    """(19f.1) What another player's game says their character is. An older game says nothing:
    they keep the old spells (kind None), which is all their screen knows."""
    if data.get("kind") in KINDS:
        member.kind = data["kind"]
        member.elements = clean_elements(data.get("elements"))
        member.built = ba.clean(data.get("built"))   # (19f.2: an older game says nothing)
        member.built_used = data.get("built_used") is True


def listed(value):
    """A list as it came from a game, or [] when it isn't one."""
    return value if isinstance(value, list) else []


class Side(Buffed):
    """One player in a battle between players."""

    def __init__(self, pid, name, hp, max_hp, at, df, lv=1, spells=(), attacks=(), own=None, kind=None,
                 soul="red", elements=DEFAULT_ELEMENTS):
        self.pid, self.name = pid, name
        self.own = own or {}   # "@id" -> patterns.Pattern: their own attacks (15b)
        self.max_hp = max(1, max_hp)
        self.hp = max(1, min(hp, self.max_hp))
        self.at, self.df, self.lv = at, df, lv
        self.spells = [s for s in spells if s in DUEL_SPELLS][:4]
        self.attacks = list(attacks)[:MAX_ATTACKS]
        self.tp = 0
        self.defending = False
        self.draw = False
        self.kind, self.soul, self.elements = kind, soul, tuple(elements)   # (19f.1; kind None: an older game)
        self.buffs = {}
        self.charging = False
        self.built = None         # (19f.2) the ability built for their SOUL, as builtabilities.clean() keeps it
        self.built_used = False

    def to_dict(self):
        return {"pid": self.pid, "name": self.name, "hp": self.hp, "max_hp": self.max_hp, "at": self.at,
                "df": self.df, "lv": self.lv, "spells": self.spells, "attacks": self.attacks, "tp": self.tp,
                "defending": self.defending, "buffs": dict(self.buffs), "charging": self.charging,
                **({"kind": self.kind, "soul": self.soul, "elements": list(self.elements)} if self.kind else {}),
                **({"built": self.built, "built_used": self.built_used} if self.built else {})}


def side_from(pid, me: Any, patterns=None, allowed=None, own=None):
    """A Side from what a player's game sent ("me": coop.joiner_stats plus "attacks"), or None.
    own: their own attacks, {"@id": Pattern} (ownattacks.unpack)."""
    if not isinstance(me, dict):
        return None
    try:
        name = str(me.get("name") or "?")[:20]
        hp, max_hp = int(me["hp"]), int(me["max_hp"])
        at, df, lv = int(me["at"]), int(me["df"]), int(me.get("lv", 1))
    except (KeyError, TypeError, ValueError):
        return None
    if not 0 < max_hp <= 999_999:
        return None
    spells = [s for s in listed(me.get("spells")) if isinstance(s, str)]
    side = Side(pid, name, max_hp, max_hp, at, df, lv, spells,
                usable_attacks(listed(me.get("attacks")), patterns, allowed, own), own)
    side.soul = soulstates.clean(me.get("soul"))
    take_kind(side, me)   # (19f.1)
    return side


def usable_attacks(attacks, patterns=None, allowed=None, own=None):
    """The attacks a player can use here: theirs that exist and are allowed, or the defaults.
    Own attacks ("@id") count when they came with the battle (own); the host's list of
    allowed attacks is for the game's and the world's patterns."""
    def ok(name):
        if isinstance(name, str) and name.startswith(OWN):
            return own is not None and name in own
        return isinstance(name, str) and (patterns is None or name in patterns) and (allowed is None or name in allowed)
    chosen = [a for a in attacks if ok(a)][:MAX_ATTACKS]
    if not chosen:
        chosen = [a for a in DEFAULT_ATTACKS if ok(a)] or ([sorted(allowed)[0]] if allowed else ["rain"])
    return chosen


class Duel:
    """The rules of a battle between two players (the challenger's game runs it)."""

    def __init__(self, a, b, seed=None, allowed_spells=None, old_spells=False, off=(), built_rules=None):
        """old_spells: players' old spells work too; off: abilities and elements the server
        turned off (19f.1); built_rules: its limits for built ones (19f.2)."""
        self.old_spells, self.off = old_spells, frozenset(off)
        self.built_rules = built_rules or ba.Rules()
        self.built_shown = []     # [pid]: who used a built ability this turn (what it looks like shows)
        self.hits = []        # [(pid, damage)] of the last turn's spells and abilities
        self.parried = None   # (pid, damage): a bullet that went back, from the last hit()
        self.sides = {a.pid: a, b.pid: b}
        self.order = [a.pid, b.pid]       # the challenger first
        self.rng = random.Random(seed)
        self.allowed_spells = None if allowed_spells is None else set(allowed_spells)
        self.turn = 0
        self.items: Any = None    # (20.5a) the world's items, what's in each one's bag, and what was used up:
        self.bags: Any = {}       # only a serious fight has them
        self.used: Any = {}

    def other(self, pid):
        return self.sides[self.order[1] if pid == self.order[0] else self.order[0]]

    def resolve(self, plans):
        """Everyone's picked. Returns (lines, attackers [(pid, pattern)], ending or None);
        ending is ("won", winner pid), ("gave_up", winner pid) or ("draw", None)."""
        lines, attackers, gave_up = [], [], None
        self.hits, self.built_shown = [], []
        for side in self.sides.values():
            side.draw = False
        for pid in self.order:
            side, other = self.sides[pid], self.other(pid)
            plan = plans.get(pid) or ["defend"]
            kind = plan[0] if isinstance(plan, list) and plan else "defend"
            if kind == "fight" and len(plan) == 2 and plan[1] in side.attacks:
                attackers.append((pid, plan[1]))
            elif kind == "check":
                lines.append(f"* {other.name.upper()} - LV {other.lv}  AT {other.at}  DF {other.df}  "
                             f"HP {max(0, other.hp)}/{other.max_hp}")
            elif kind == "spell" and len(plan) == 2 and self.can_cast(side, plan[1]):
                lines += self.cast(side, plan[1])
            elif kind == "item" and len(plan) == 2 and self.can_use(side, plan[1]):   # (20.5a: serious fights)
                lines += self.use_item(side, plan[1])
            elif kind == "spare":
                side.draw = True
                lines.append(f"* {side.name} offers a draw.")
            elif kind == "giveup":
                gave_up = pid
                lines.append(f"* {side.name} gives up.")
            else:
                side.defending = True
                side.tp = min(TP_MAX, side.tp + DEFEND_TP)
                lines.append(f"* {side.name} is defending.")
        if gave_up is not None:
            return lines, [], ("gave_up", self.other(gave_up).pid)
        if all(s.draw for s in self.sides.values()):
            return lines + ["* You both agree to call it a draw."], [], ("draw", None)
        ending = self.ending()
        if ending:
            return lines, [], ending
        if self.turn % 2:
            attackers.reverse()   # (whose attack comes first takes turns)
        return lines, attackers, None

    def own_abilities(self, side):
        """(19f.1) The ids of what a side's kind can do, less what the server turned off."""
        ids = abilities_of(side.kind, side.soul, side.elements, self.built_of(side) is not None)
        return [a for a in ids if a not in self.off and (a == ba.BUILT_ID or ABILITIES[a].element not in self.off)]

    def built_of(self, side) -> Any:
        """(19f.2) The ability built for a side's SOUL, as it is between players here, or None."""
        if side.built is None or side.kind != "human" or not soulstates.is_custom(side.soul):
            return None
        return ba.make(side.built, self.built_rules, soulstates.rgb(side.soul), duel=True)

    def can_cast(self, side, spell_id):
        if not isinstance(spell_id, str):
            return False
        if spell_id in self.own_abilities(side):
            if spell_id == ba.BUILT_ID:
                built = self.built_of(side)
                return not Fight.why_not(side, built) and side.tp >= built.tp
            return side.tp >= ABILITIES[spell_id].tp
        spell = SPELLS.get(spell_id)
        return (spell is not None and spell_id in side.spells and side.tp >= spell.tp
                and (side.kind is None or self.old_spells)
                and (self.allowed_spells is None or spell_id in self.allowed_spells))

    def _built(self, side):
        """(19f.2) A built ability between players: healing and the like on yourself, the rest on them."""
        built, other = self.built_of(side), self.other(side.pid)
        side.tp -= built.tp
        self.built_shown.append(side.pid)
        if "hp" in built.drawbacks:
            side.hp = max(1, side.hp - math.ceil(side.max_hp * ba.HP_SHARE))
        if "hurt" in built.drawbacks:
            side.give("hurt", ba.HURT_TURNS)
        side.built_used, said = True, []
        for part in built.parts:
            what, i, turns = ba.PARTS[part["part"]], part["step"] - 1, part.get("turns", 1)
            if not what.foe:
                said += Fight.help_from(what, i, turns, [side], side.name)
            elif what.id == "damage":
                damage = other.taken(max(1, round(side.power * ba.DAMAGE[i] + 4 - other.df)))
                other.hp -= damage
                self.hits.append((other.pid, damage))
                said.append(f"{other.name} took {damage} damage.")
            elif what.id == "expose":
                other.give_built("expose", i + 1, turns + 1)
                said.append(f"{other.name}'s defence went down.")
            else:   # (weaken, and what TIRED and mercy do between players)
                other.give_built("weaken", i + 1, turns if what.id == "weaken" else 1)
                said.append(f"{other.name}'s attack went down.")
        return [ba.battle_line(built.data, side.name, other.name)] + ba.pages(list(dict.fromkeys(said)))

    def _ability(self, side, ability):
        """(19f.1) What a SOUL ability, Unleash or a monster's magic does between players."""
        side.tp -= ability.tp
        name, other, kind = side.name, self.other(side.pid), ability.kind
        if kind in ("damage", "unleash"):
            df = other.df if kind == "damage" else 0
            damage = other.taken(max(1, round(side.power * ability.power + 4 - df)))
            other.hp -= damage
            self.hits.append((other.pid, damage))
            return [f"* {name} cast {ability.name.upper()}!" if kind == "damage" else
                    f"* {name}'s SOUL shone its power on {other.name}!", f"* {other.name} took {damage} damage."]
        if kind == "heal":
            before = side.hp
            healed: int = min(side.max_hp, side.hp + max(1, side.max_hp // 2))
            side.hp = healed
            return [f"* {name} cast {ability.name.upper()}!", f"* {name} recovered {healed - before} HP."]
        if kind in ("sleep", "ramble"):
            other.give("weakened")
            return [f"* {name} cast PACIFY! {other.name} feels drowsy." if kind == "sleep" else
                    f"* {name} rambled on and on at {other.name}.", f"* {other.name}'s next attack will be weaker."]
        if kind == "draw":
            side.give("halved")
            return [f"* {name} is ready to take it. The next attack does half the damage to them."]
        if kind == "boost":
            side.give("attack")
            return [f"* {name} raised their own attack until the end of their next turn."]
        if kind == "charge":
            side.charging = True
            return [f"* {name} is holding back, waiting for the right moment..."]
        side.give(kind)   # courage, parry, grace
        return [{"courage": f"* {name}'s Courage! They take less damage for 3 turns.",
                 "parry": f"* {name} is ready to parry the next bullet.",
                 "grace": f"* {name}'s SOUL feels light. It's faster for 3 turns."}[kind]]

    def release_charges(self):
        """(19f.1) After the turn's attacks: whoever used Charge hits. (lines, [(pid, damage)])."""
        lines, hits = [], []
        for pid in self.order:
            side, other = self.sides[pid], self.other(pid)
            charging, side.charging = side.charging, False
            if charging and side.hp > 0:
                damage = other.taken(max(1, round(side.power * CHARGE_POWER + 4 - other.df)))
                other.hp -= damage
                hits.append((other.pid, damage))
                lines.append(f"* {side.name} struck back! {other.name} took {damage} damage.")
        return lines, hits

    def can_use(self, side, item_id):
        """(20.5a) Whether an item from their bag can be used now: only in a serious fight, which has the bags."""
        if not isinstance(item_id, str) or self.items is None or item_id not in self.items:
            return False
        return self.items.get(item_id).type == "consumable" and self.bags[side.pid].get(item_id, 0) > 0

    def use_item(self, side, item_id):
        bag, used = self.bags[side.pid], self.used[side.pid]
        bag[item_id] -= 1
        if bag[item_id] <= 0:
            del bag[item_id]
        used[item_id] = used.get(item_id, 0) + 1
        item = self.items.get(item_id)
        lines = [f"* {side.name} used the {item.name}."]
        if item.heal:
            before = max(0, side.hp)
            side.hp = min(side.max_hp, before + item.heal)
            lines.append(f"* {side.name} recovered {side.hp - before} HP." if side.hp < side.max_hp else
                         f"* {side.name}'s HP was maxed out.")
        return lines

    def cast(self, side, spell_id):
        if spell_id in self.own_abilities(side):   # (19f.1)
            return self._built(side) if spell_id == ba.BUILT_ID else self._ability(side, ABILITIES[spell_id])
        spell = SPELLS[spell_id]
        side.tp -= spell.tp
        lines = [f"* {side.name} cast {spell.name.upper()}!"]
        if spell.kind == "heal":
            before = side.hp
            healed: int = min(side.max_hp, side.hp + max(1, side.max_hp // 2))
            side.hp = healed
            lines.append(f"* {side.name} recovered {healed - before} HP.")
        else:
            other = self.other(side.pid)
            power = 2.6 if spell_id == "rude_buster" else 1.3
            damage = other.taken(max(1, round(side.power * power + 4 - other.df)))
            other.hp -= damage
            self.hits.append((other.pid, damage))
            lines.append(f"* {other.name} took {damage} damage.")
        return lines

    @staticmethod
    def strength(accuracy):
        """How hard a FIGHT's attack is, from its timing bar (None: a miss, the weakest)."""
        if accuracy is None:
            return STRENGTH_LOW
        return STRENGTH_LOW + (STRENGTH_HIGH - STRENGTH_LOW) * max(0.0, min(1.0, accuracy))

    def hit(self, defender_pid):
        """A bullet hit the defender. Returns the damage; 0 when they parried it (19f.1): then
        `parried` says what it did to the attacker."""
        defender, attacker = self.sides[defender_pid], self.other(defender_pid)
        self.parried = None
        if defender.has("parry"):
            defender.drop("parry")
            damage = attacker.taken(max(1, attacker.power - attacker.df // 5))
            attacker.hp -= damage
            self.parried = (attacker.pid, damage)
            return 0
        if defender.block():   # (19f.2) their shield took it
            return 0
        damage = defender.taken(max(1, round(attacker.power * attacker.weakening) - defender.df // 5))
        defender.hp -= damage
        return damage

    def strength_of(self, attacker_pid, accuracy):
        """strength(), and weaker if the other one rambled at them (19f.1)."""
        side = self.sides[attacker_pid]
        strength = self.strength(accuracy)
        if side.has("weakened"):
            side.drop("weakened")
            strength *= WEAKENED
        return strength

    def attack_over(self, attacker_pid):
        self.other(attacker_pid).drop("halved")   # (19f.1: Draw was for this one)

    def graze(self, pid, count):
        side = self.sides[pid]
        side.tp = min(TP_MAX, side.tp + GRAZE_TP * count)

    def ending(self):
        down = [s for s in self.sides.values() if s.hp <= 0]
        if not down:
            return None
        if len(down) == 2:
            return "draw", None
        return "won", self.other(down[0].pid).pid

    def new_turn(self):
        self.turn += 1
        for side in self.sides.values():
            side.defending = False
            side.regrow()   # (19f.2)
            side.tick()   # (19f.1)

    def snapshot(self):
        return {"sides": [self.sides[pid].to_dict() for pid in self.order], "turn": self.turn,
                "old_spells": self.old_spells, "off": sorted(self.off),   # (19f.1)
                "built_rules": self.built_rules.to_dict()}   # (19f.2)


class SeriousDuel(Duel):
    """(20.5a) A serious fight's rules: a friendly battle's, with the HP each really has, and what
    can be used from their bags (bags: {pid: {item id: how many}}), which is used up for real."""

    def __init__(self, a, b, items=None, bags=None, **rules):
        super().__init__(a, b, **rules)
        self.items = items
        self.bags = {pid: dict((bags or {}).get(pid) or {}) for pid in self.order}
        self.used = {pid: {} for pid in self.order}   # {item id: how many went}

    def snapshot_for(self, pid):
        """What one player's game is told: the battle, and only their own bag."""
        return dict(self.snapshot(), bag=dict(self.bags[pid]) if pid in self.bags else {})


# --- (20.5a) What a serious fight leaves behind ---

LITTLE = 0.25            # of their max HP: what somebody spared at 0 HP has left


def settle(state, changes: Any):
    """A serious fight is over: its changes to one player's character (a GameState), in their own game
    and in the server's copy of it. changes: {"hp": n, "used": {item: n}, "give": [[item, n], ...],
    "money": n, "exp": n}; an "hp" of None is all of it. (20.5b) "crew": {companion's id: their HP}, those who were in
    it; then EXP is theirs too. The lines to show about it."""
    changes = changes if isinstance(changes, dict) else {}
    used: Any = changes.get("used") if isinstance(changes.get("used"), dict) else {}
    for item, count in used.items():
        if type(count) is int and count > 0:
            state.take(item, min(count, state.count(item)))
    for entry in listed(changes.get("give")):
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str) and type(entry[1]) is int:
            state.give(entry[0], entry[1])
    money: Any
    exp: Any
    hp: Any
    money, exp, hp = changes.get("money"), changes.get("exp"), changes.get("hp")
    if type(money) is int and money > 0:
        state.change("money", add=money)
    lines, before = [], (state.stats["exp"], state.stats["lv"])
    rested = "hp" in changes and changes["hp"] is None
    if type(hp) is int:
        state.change("hp", set_to=max(1, hp))
    if type(exp) is int and exp > 0:
        state.change("exp", add=exp)
        if state.stats["exp"] > before[0]:
            lines.append(f"* Got {state.stats['exp'] - before[0]} EXP.")
        if state.stats["lv"] > before[1]:
            lines.append(f"* Your LV increased to {state.stats['lv']}.")
    if rested:
        state.heal()
    crew: Any = changes.get("crew") if isinstance(changes.get("crew"), dict) else None
    if crew is not None:   # (20.5b)
        if rested:
            state.crew.heal()
        for cid, left in crew.items():
            companion = state.crew.get(cid)
            if companion is not None and type(left) is int:
                companion.change("hp", set_to=max(1, left))
        if type(exp) is int and exp > 0:
            lines += state.crew.gain(exp)
    return lines


def fight_exp(levels, lv):
    """EXP for winning a serious fight against somebody of this LV: a fifth of what that LV took."""
    if not levels:
        return 0
    top = min(max(lv, 2) - 2, len(levels) - 1)
    return max(1, (levels[top] - (levels[top - 1] if top > 0 else 0)) // 5)
