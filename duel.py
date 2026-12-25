"""Battles between players (step 14c): friendly, one on one. Someone challenges you (from the
Players screen, or by walking up and pressing Z); you Accept or Decline. Nothing is won or
lost: HP is back to what it was afterwards, and the server tells the room how it went.

A turn: both pick at once (the clock shows when only one hasn't; choose_time, then they
DEFEND).
    FIGHT    pick one of your attacks (the character editor's Attacks), then the timing
             bar: the better the hit, the harder the attack (strength STRENGTH_LOW to
             STRENGTH_HIGH). Your opponent dodges it while you watch their heart. Your own
             patterns can be attacks too (15b, ownattacks.py): they come with the battle,
             fitted to the host's limits; any over them show greyed out, saying why
    ACT      Check: what they're like. Humans: Unleash and their SOUL's ability (19f.1,
             abilities.py), which cost TP; the ones made for enemies do something else here:
             Ramble (and a monster's Pacify) weakens their next attack, Draw halves the damage
             the next one does to you, Boost raises your own attack. A SOUL of your own colour
             has the ability built for it (19f.2, builtabilities.py), where the server lets those
             into battles between players
    MAGIC    monsters: their two spells, and their Action (Check). The old spells (Heal Prayer
             heals you; Rude Buster and Ice Shock hurt them) only where they're allowed
    SPARE    offer a draw (it's a draw when you both do in the same turn), or give up
    DEFEND   take half the damage this turn, and TP
ITEM is off: friendly battles don't use up what's in your bag. TP is your own: grazing your
opponent's bullets fills it. Hits hurt by the attacker's AT, less the defender's DF / 5.
At 0 HP you've lost.

The challenger's game runs the battle (like co-op's leader, coop.py); the other's game
shows a copy and does its own parts (picking, its timing bar, dodging). The server passes
the messages on (battlerelay.py): leader -> other: start, choose, waiting, resolve, attack,
hurt, parry, charge (19f.1), end (each with "state"); other -> leader: plan, bar, ready, hit,
graze, done; both:
soul (where your heart is, so the attacker can watch).
"""
import math
import random
from typing import Any

import pygame

from abilities import ABILITIES, CHARGE_POWER, DEFAULT_ELEMENTS, WEAKENED, Buffed, abilities_of, clean_buffs
import builtabilities as ba   # (19f.2)
from battle import DEFEND_TP, GRAZE_TP, SPELLS, TP_MAX, BattleDef, EnemyDef, Fight, Member
from battlescreen import (BACK, BOX_SHAKE, LAG_COLOUR, PARRY_COLOUR, BattleScreen, _fire, _move,
                          plan_look)
import effects   # (19d)
import souldraw   # (19a)
import soulstates
from sprites import placeholder_sheet
from bullets import Wave
from coop import WAIT_LIMIT, draw_clock, take_kind
from ownattacks import OWN, STRONGEST
from ui import GREY, WHITE, fit_text, wrap_text

STRENGTH_LOW, STRENGTH_HIGH = 0.4, STRONGEST
DEFAULT_ATTACKS = ("rain", "aimed")
DUEL_SPELLS = ("heal_prayer", "rude_buster", "ice_shock")
MAX_ATTACKS = 4
SOUL_EVERY = 0.05
SLACK = 4.0
HP_NOTE = "* A friendly battle: your HP is back to what it was."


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
    spells = [s for s in _list(me.get("spells")) if isinstance(s, str)]
    side = Side(pid, name, max_hp, max_hp, at, df, lv, spells,
                usable_attacks(_list(me.get("attacks")), patterns, allowed, own), own)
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


class DuelScreen(BattleScreen):
    """A battle between players, on your screen: you on the left, them on the right."""
    MERCY_BARS = False
    states = True   # (19a) attacks may set the SOUL's state (a server's rule can turn it off)
    you: Any
    opponent_id: Any
    own: dict
    blocked: list
    net: Any
    lead: bool
    duel: Any
    choose_time: int
    patterns: Any
    sheet_for: Any
    foe_form: Any
    foe_pose: Any
    plans_in: dict
    ready: set
    accuracy: dict
    queue_attacks: list
    deadline: Any
    waiting_ids: list
    clock_until: Any
    ghost: Any
    watching: bool
    defender_done: bool
    soul_timer: float
    attack_until: float
    ended: bool
    wait_text: str
    result: Any
    attacker: Any
    started: bool
    choosing: bool
    ready_since: Any
    last_hp: dict
    bars: dict
    queue: list
    after: Any
    phase: str
    outcome: Any
    plans: dict
    mode: str
    cursor: int

    def start_duel(self, you, opponent, state, world=None, on_end=None, net=None, lead=False, duel=None,
                   choose_time=30, patterns=None, sheet_for=None, alert=None, lock=None, spells=None,
                   own=None, blocked=None, form_for=None):
        """you, opponent: player ids; state: the leader's Duel.snapshot(). lead: you challenged
        (duel: the Duel, run here). net(action, **fields): coop messages. sheet_for(pid).
        own: {pid: {"@id": Pattern}}, both players' own attacks; blocked: [(name, reason)],
        your own attacks that can't be used here (shown greyed out in FIGHT). form_for(pid):
        the form each player is in (17c: battle poses)."""
        self.you, self.opponent_id = you, opponent
        self.own = own or {}
        self.blocked = list(blocked or [])
        self.net = net or (lambda action, **fields: None)
        self.lead, self.duel = lead, duel
        self.choose_time = choose_time
        self.patterns = patterns
        self.sheet_for = sheet_for or (lambda pid: None)
        sides: Any = {d.get("pid"): d for d in _list(state.get("sides")) if isinstance(d, dict)}
        me, them = sides.get(you, {}), sides.get(opponent, {})
        member = Member(str(me.get("name", "You")), 1, 1, 0, 0, sheet=self.sheet_for(you), player=True, pid=you)
        form_for = form_for or (lambda pid: None)
        member.form = form_for(you)
        self.foe_form, self.foe_pose = form_for(opponent), None   # (17c) how the opponent is drawn
        enemy = EnemyDef("opponent", str(them.get("name", "?")), scale=3, tires=False)
        fight = Fight(BattleDef("duel", ["opponent"], intro=f"* {enemy.name} wants a friendly battle!"),
                      [enemy], [member], flee=False, items=None, state=None)
        fight.foes[0].sheet = self.sheet_for(opponent) or placeholder_sheet()
        self.plans_in = {}         # leader: pid -> plan
        self.ready = set()
        self.accuracy = {}
        self.queue_attacks = []
        self.deadline = None
        self.waiting_ids = []
        self.clock_until = None
        self.ghost = None          # (x, y, when): the opponent's heart, while you watch
        self.watching = False
        self.defender_done = False
        self.soul_timer = 0.0
        self.attack_until = 0.0
        self.ended = False
        self.wait_text = ""
        self.result = None
        self.attacker = None       # leader: whose attack is going on (19f.1)
        self.started = False       # leader: the first turn has begun
        self.choosing = False      # picks can still change
        self.ready_since = None    # leader: when it was ready for the attacks (the other may be slow)
        super().start(fight, world, on_end=on_end, game_over=False, rewards=False,
                      spells=None if spells is None else [s for s in spells], alert=alert, lock=lock)
        self.fight = fight
        self._apply(state)
        self.last_hp = {id(m): m.hp for m in fight.party}   # (19d: the real HP isn't a change)
        self.bars = {}
        if not lead:
            self.box.close()
            self.queue, self.after = [], None
            self.phase = "wait"
            self.wait_text = f"* {enemy.name} wants a friendly battle!"

    # --- The copy, as the leader says ---

    def _apply(self, state):
        fight = self.fight
        fight.old_spells = state.get("old_spells") is True   # (19f.1; an older game says nothing)
        fight.off = frozenset(a for a in _list(state.get("off")) if isinstance(a, str))
        fight.built_rules, fight.between_players = ba.rules_from(state.get("built_rules")), True   # (19f.2)
        for data in _list(state.get("sides")):
            if not isinstance(data, dict):
                continue
            if data.get("pid") == self.you:
                m = fight.party[0]
                m.name = str(data.get("name", m.name))[:20]
                for key in ("hp", "max_hp", "at", "df", "lv"):
                    if type(data.get(key)) is int:
                        setattr(m, key, data[key])
                m.spells = [s for s in _list(data.get("spells")) if s in DUEL_SPELLS]
                m.defending = data.get("defending") is True
                take_kind(m, data)   # (19f.1)
                m.buffs = clean_buffs(data.get("buffs"))
                m.charging = 0 if data.get("charging") is True else None
                self.my_attacks = [a for a in _list(data.get("attacks")) if isinstance(a, str)]
                if type(data.get("tp")) is int:
                    fight.tp = data["tp"]
            elif data.get("pid") == self.opponent_id:
                foe = fight.foes[0]
                for key in ("hp", "max_hp"):
                    if type(data.get(key)) is int:
                        setattr(foe, key, data[key])
                foe.hp = max(0, foe.hp)
                take_kind(foe, data)   # (19f.2: what their built ability looks like)
                foe.buffs = clean_buffs(data.get("buffs"))   # (19f.1: the signs on their box)
                foe.charging = 0 if data.get("charging") is True else None
                enemy = foe.enemy
                enemy.name = foe.name = str(data.get("name", foe.name))[:20]
                enemy.attack, enemy.defense = data.get("at", 0), data.get("df", 0)
                enemy.check = (f"* {foe.name.upper()} - LV {data.get('lv', 1)}  AT {enemy.attack}  "
                               f"DF {enemy.defense}  HP {foe.hp}/{foe.max_hp}")

    def _send(self, kind, **fields):
        if self.lead:
            self.net("send", data=dict({"k": kind, "state": self.duel.snapshot()}, **fields))

    def _tell(self, kind, **fields):
        if not self.lead and not self.ended:
            self.net("tell", data=dict({"k": kind}, **fields))

    # --- Choosing ---

    def _start_turn(self):
        if not self.lead:
            return
        if self.started:
            self.duel.new_turn()
        self.started = True
        self.ready_since = None
        self._sync()
        self.plans_in = {}
        self.deadline = self.time + self.choose_time
        self._send("choose", ids=list(self.duel.order), left=self.choose_time)
        self._choose()

    def _choose(self):
        self._cut_short()
        self._new_turn_poses()   # (17c fix 1)
        self.phase = "choose"
        self.plans = {}
        self.choosing = True
        self.member = 0
        self.mode = "commands"
        self.cursor = 0
        self.flavor = f"* {self.fight.foes[0].name} squares up."
        self.commands = self._commands(self.fight.party[0])

    def _cut_short(self):
        self.box.close()
        self.queue, self.after = [], None
        self.wave = None
        self.watching = False
        self.lock(False)
        self.alert(False)

    def _sync(self):
        """Leader: its own copy matches the Duel."""
        self._apply(self.duel.snapshot())

    def _commands(self, member):
        return [(name, ok and name != "ITEM") for name, ok in super()._commands(member)]

    def _describe(self, spell):
        if isinstance(spell, ba.Built):   # (19f.2)
            return super()._describe(spell)
        return getattr(spell, "duel", "") or spell.description

    def _pattern(self, attacker, pattern_id):
        """The pattern of an attack: the attacker's own (@id), or the world's / the game's."""
        if isinstance(pattern_id, str) and pattern_id.startswith(OWN):
            return self.own.get(attacker, {}).get(pattern_id)
        return self.patterns.get(pattern_id) if self.patterns is not None else None

    def _options(self):
        if self.mode == "attack":
            out = []
            for attack in self.my_attacks:
                pattern = self._pattern(self.you, attack)
                out.append((pattern.name if pattern is not None else attack,
                            "yours" if attack.startswith(OWN) else "", True))
            return out + [(name, "can't use here", False) for name, _reason in self.blocked]
        if self.mode == "mercy":
            return [("Offer a draw", "", True), ("Give up", "", True)]
        return super()._options()

    def _confirm(self):
        if self.mode == "enemy":
            self._sound("click")
            self.mode, self.cursor = "attack", 0
            return None
        if self.mode == "attack":
            if self.cursor < len(self.my_attacks):
                self._sound("click")
                self._plan(["fight", self.my_attacks[self.cursor]])
                return None
            self._sound("hover")   # (greyed out: over this server's limits, or own attacks are off)
            return None
        if self.mode == "mercy":
            self._sound("click")
            self._plan(["spare"] if self.cursor == 0 else ["giveup"])
            return None
        if self.mode == "commands" and self.commands[self.cursor][0] == "SPARE":
            self._sound("click")
            self.mode, self.cursor = "mercy", 0
            return None
        return super()._confirm()

    def _draw_menu(self, surface):
        super()._draw_menu(surface)
        if self.mode == "attack" and self.phase == "choose" and self.cursor >= len(self.my_attacks):
            _name, reason = self.blocked[self.cursor - len(self.my_attacks)]
            rect = self.box.bottom_rect   # (why, just above the menu, so it never covers a row)
            lines = wrap_text(self.small, reason, rect.width - 60)[:2]
            line_h = self.small.get_height() + 2
            back = pygame.Rect(rect.x, rect.y - 12 - len(lines) * line_h, rect.width, len(lines) * line_h + 8)
            surface.fill((0, 0, 0), back)
            for i, line in enumerate(lines):
                surface.blit(self.small.render(line, True, GREY), (rect.x + 30, back.y + 4 + i * line_h))

    def _back(self):
        if self.mode == "attack":
            self._sound("hover")
            self.mode, self.cursor = "enemy", 0
            return
        super()._back()

    def _plan(self, plan):
        """A pick, from the menus (battlescreen's tuples) or straight as JSON (lists)."""
        look = plan_look(plan, self.fight.party[0])   # (19f.1)
        if isinstance(plan, tuple):
            kind = plan[0]
            plan = (["check"] if kind == "act" else ["spell", plan[1]] if kind == "spell" else [kind])
        self.show_ready(self.fight.party[0], look)   # (17c fix 1)
        self.plans = {0: plan}
        self.phase = "wait"
        self.wait_text = f"* Waiting for {self.fight.foes[0].name}...  (X: change your mind)"
        if self.lead:
            self.plans_in[self.you] = plan
            self._picked()
        else:
            self._tell("plan", plan=plan)

    def _picked(self):
        waiting = [pid for pid in self.duel.order if pid not in self.plans_in]
        if not waiting:
            self._resolve_turn()
            return
        self._send("waiting", ids=waiting, left=max(0.0, self.deadline - self.time) if self.deadline else None)

    def _resolve_turn(self):
        self.deadline = None
        lines, attackers, ending = self.duel.resolve(self.plans_in)
        self._sync()
        if ending:
            self._finish_duel(ending, lines)
            return
        self.queue_attacks = attackers
        self.ready, self.accuracy = set(), {}
        bars = [pid for pid, _p in attackers]
        hits = [list(hit) for hit in self.duel.hits]
        built = list(self.duel.built_shown)   # (19f.2)
        self._send("resolve", lines=lines, bars=bars, hits=hits, built=built)
        self._show_built(built)
        self._read(lines, bars)
        self._show_hits(hits)

    def _show_built(self, pids):
        """(19f.2) What a built ability looks and sounds like, on whoever it's for."""
        me, foe = self.fight.party[0], self.fight.foes[0]
        for pid in pids[:2]:
            user = me if pid == self.you else foe if pid == self.opponent_id else None
            built = ba.clean(getattr(user, "built", None))
            if built is not None:
                theirs = any(ba.PARTS[p["part"]].foe for p in built["parts"])
                self.show_built(built, [foe if (user is me) == theirs else me])

    def _show_hits(self, hits):
        """(19f.1) What spells and abilities did to them: a number (yours comes from your HP)."""
        for pid, damage in hits:
            if pid == self.opponent_id:
                self.number_on_foe(self.fight.foes[0], damage, self.fight.party[0])
                self._react(self.fight.foes[0])
                self._sound("hurt")

    # --- Lines, then the bars ---

    def _read(self, lines, bars):
        self._cut_short()
        self.choosing = False
        self.my_bar = self.you in bars
        self._messages(lines, self._after_lines)

    def _after_lines(self):
        if self.my_bar:
            self.phase = "fight"
            self.striker, self.target = self.fight.party[0], self.fight.foes[0]
            self.bar, self.struck, self.bar_wait = 0.0, False, 0.0
            self.defeat_line = None
            return
        self._ready(None)

    def _strike(self, accuracy):
        self.set_pose(self.fight.party[0], "fight")   # (17c)
        self.struck = True
        self.bar_wait = 0.7
        self.defeat_line = None
        x, y = self._foe_spot(self.fight.foes[0])
        self.numbers.append(effects.Number("GREAT!" if (accuracy or 0) > 0.8 else "OK" if accuracy else "MISS",
                                           WHITE if accuracy else GREY, x - 30, y - 50, self.time))   # (19d)
        self.my_accuracy = accuracy

    def _start_fights(self):   # (after the bar)
        self._ready(getattr(self, "my_accuracy", None), bar=True)

    def _ready(self, accuracy, bar=False):
        self.phase = "wait"
        self.wait_text = "* ..."
        if self.lead:
            self.ready.add(self.you)
            self.ready_since = self.time
            if bar:
                self.accuracy[self.you] = accuracy
            self._maybe_attack()
        else:
            if bar:
                self._tell("bar", accuracy=accuracy)
            else:
                self._tell("ready")

    def _maybe_attack(self):
        if self.lead and self.phase == "wait" and set(self.duel.order) <= self.ready and not self.watching \
                and self.wave is None:
            self._next_attack()

    # --- Attacks: one dodges, the other watches ---

    def _next_attack(self):
        if not self.queue_attacks:
            if not self.duel.ending():   # (19f.1) Charge hits now
                lines, hits = self.duel.release_charges()
                if lines:
                    self._sync()
                    hits = [list(hit) for hit in hits]
                    self._send("charge", lines=lines, hits=hits)
                    self._show_hits(hits)
                    self._messages(lines, self._turn_over)
                    return
            self._turn_over()
            return
        attacker, pattern = self.queue_attacks.pop(0)
        self.attacker = attacker
        strength = self.duel.strength_of(attacker, self.accuracy.get(attacker))
        self._sync()
        seed = self.duel.rng.randrange(1 << 30)
        self._send("attack", attacker=attacker, pattern=pattern, strength=strength, seed=seed)
        self._attack(attacker, pattern, strength, seed)

    def _turn_over(self):
        if self.ended:
            return
        ending = self.duel.ending()
        if ending:
            self._finish_duel(ending, [])
        else:
            self._start_turn()

    def _attack(self, attacker, pattern_id, strength, seed):
        self._cut_short()
        self.choosing = False
        self.ready_since = None
        pattern = self._pattern(attacker, pattern_id)
        if pattern is None:
            pattern = self.patterns.get("rain") if self.patterns is not None else None
        self.wave = Wave([(pattern, strength, None)], seed=seed, states=self.states) if pattern is not None else None
        self.wave_began = self.time
        self.watching = attacker == self.you
        if self.wave is not None and self.watching:
            self.wave.ghost = True   # (19a) their SOUL moves on their screen: it's only shown here
        elif self.wave is not None:
            self._ready_soul(self.wave)   # (19f.1)
        self.defender_done = False
        self.ghost = None
        self.phase = "bullets"
        self.attack_until = self.time + (self.wave.duration if self.wave else 0) + SLACK
        if not self.watching:
            self.lock(True)
        name = self.fight.party[0].name if self.watching else self.fight.foes[0].name
        self.wait_text = f"* {name} attacks!"

    def _update_bullets(self, dt, keys):
        wave = self.wave
        if wave is None:
            self._attack_over()
            return
        if self.watching:
            if self.ghost is not None:
                wave.soul.x, wave.soul.y = self.ghost[0], self.ghost[1]
            if not wave.done:
                wave.update(dt, (0, 0))
            if (wave.done and self.defender_done) or self.time >= self.attack_until:
                self._attack_over()
            return
        if wave.done:
            return
        hits, grazes = wave.update(dt, _move(keys), _fire(keys))
        self.soul_timer += dt
        if self.soul_timer >= SOUL_EVERY:
            self.soul_timer = 0.0
            self.net("share", data={"k": "soul", "x": round(wave.soul.x, 1), "y": round(wave.soul.y, 1),
                                    "c": soulstates.clean(self.soul_fill),   # (19a: older games ignore "c")
                                    **({"f": 1} if self.soul_flip else {})})   # (19f.1: a monster's)
        if self.lead:
            if grazes:
                self.duel.graze(self.you, grazes)
            for _hit in hits:
                self._was_hit(self.you)
                if self.duel.ending():
                    self._finish_duel(self.duel.ending(), [])
                    return
            if grazes or hits:
                self._sync()
        else:
            if grazes:
                self._tell("graze", n=grazes)
            for _hit in hits:
                self._tell("hit")
        if wave.done:
            self.lock(False)
            if self.lead:
                self._attack_over()
            else:
                self._tell("done")

    def _attack_over(self):
        """Leader: this attack is done; on to the next (or a new turn)."""
        if not self.lead:
            return
        if self.attacker is not None:
            self.duel.attack_over(self.attacker)
            self.attacker = None
        self.wave = None
        self.watching = False
        self.phase = "wait"
        self._next_attack()

    def _was_hit(self, pid):
        """Leader: a bullet hit someone; or they parried it (19f.1)."""
        shields = (self.duel.sides[pid].buffs or {}).get("shield", 0)
        damage = self.duel.hit(pid)
        if (self.duel.sides[pid].buffs or {}).get("shield", 0) < shields:   # (19f.2: a shield took it)
            self._sync()
            self._send("shield", pid=pid)
            return
        if self.duel.parried is None:
            self._hurt(pid, damage)
            return
        back, damage = self.duel.parried
        self._sync()
        self._parried(back, damage)
        self._send("parry", pid=back, damage=damage)

    def _parried(self, pid, damage):
        """A bullet that went back to whoever sent it (pid)."""
        if pid == self.you:
            self.set_pose(self.fight.party[0], "hurt")
        else:
            self.set_pose(self.fight.party[0], "fight")
            self.number_on_foe(self.fight.foes[0], damage, self.fight.party[0])
            self._pop(self.fight.foes[0], "PARRY!", PARRY_COLOUR)
            self._react(self.fight.foes[0])
        self._sound("hurt")

    def _hurt(self, pid, damage):
        """Show damage on whoever took it (and tell the other game)."""
        if pid == self.you:
            self.set_pose(self.fight.party[0], "hurt")   # (17c; 19d: your number comes from your HP changing)
        else:
            self.number_on_foe(self.fight.foes[0], damage, self.fight.party[0])   # (19d: in your SOUL's colour)
            self._react(self.fight.foes[0])
        self._sound("hurt")
        if self.lead:
            self._send("hurt", pid=pid, damage=damage)

    # --- The end ---

    def _finish_duel(self, ending, lines):
        how, winner = ending
        if self.lead and not self.ended:
            self._send("end", how=how, winner=winner, lines=lines)
            self.net("result", how=how, winner=winner)
            self.net("end")
        self._show_end(how, winner, lines)

    def _show_end(self, how, winner, lines=()):
        self.ended = True
        self.choosing = False
        self._cut_short()
        if how == "draw":
            outcome, words = "draw", "* It's a draw."
        elif winner == self.you:
            outcome, words = "won", "* You won!"
            self.set_pose(self.fight.party[0], "victory")   # (17c)
        else:
            outcome, words = "lost", "* You lost..."
            self.foe_pose = "victory"
        self.result = outcome
        self.outcome = outcome
        self._messages(list(lines) + [words, HP_NOTE], lambda: self._finish(None))

    def _foe_frame(self, foe, sheet, animation):
        """(17c) The opponent in their battle poses, facing left (standing, if their look has none)."""
        pose = "hurt" if foe.index in self.hurt else (self.foe_pose or "idle")
        return sheet.battle_frame(pose, self.time, getattr(self, "foe_form", None), facing="left")

    def leave(self):
        if self.active and not self.ended:
            self.ended = True
            self.net("leave")

    @property
    def shared(self):
        return self.active

    @property
    def chat_free(self):
        return super().chat_free or (self.active and self.phase == "wait" and not self.box.active)

    # --- Messages from the server ---

    def receive(self, message):
        if not self.active:
            return
        action = message.get("do")
        data: Any = message.get("data") if isinstance(message.get("data"), dict) else {}
        if action == "data" and message.get("shared"):
            if data.get("k") == "soul" and _number(data.get("x")) is not None and _number(data.get("y")) is not None:
                self.ghost = (data["x"], data["y"], self.time, soulstates.clean(data.get("c")), data.get("f") == 1)
            return
        if action in ("cancel", "left") and not self.ended:
            name = self.fight.foes[0].name
            self.result = self.outcome = "won"
            self.ended = True
            self._cut_short()
            self._messages([f"* {name} left the battle.", "* You win!", HP_NOTE], lambda: self._finish(None))
            return
        if action != "data" or self.ended:
            return
        kind = data.get("k")
        if self.lead:
            self._from_opponent(message.get("from"), kind, data)
            return
        if isinstance(data.get("state"), dict):
            self._apply(data["state"])
        if kind == "choose":
            self.waiting_ids = _list(data.get("ids"))
            left = _number(data.get("left"))
            self.clock_until = self.time + left if left is not None else None
            self._choose()
        elif kind == "waiting":
            self.waiting_ids = _list(data.get("ids"))
            left = _number(data.get("left"))
            self.clock_until = self.time + left if left is not None else None
        elif kind == "resolve":
            self.clock_until = None
            self._read([line for line in _list(data.get("lines")) if isinstance(line, str)], _list(data.get("bars")))
            self._show_built(_list(data.get("built")))   # (19f.2)
            self._show_hits(_hits(data))
        elif kind == "charge":   # (19f.1)
            self._cut_short()
            self._show_hits(_hits(data))
            self.wait_text = "* ..."
            self._messages([line for line in _list(data.get("lines")) if isinstance(line, str)][:4],
                           lambda: setattr(self, "phase", "wait"))
        elif kind == "parry":
            if type(data.get("damage")) is int:
                self._parried(data.get("pid"), data["damage"])
        elif kind == "attack":
            strength = _number(data.get("strength")) or STRENGTH_LOW
            seed = data.get("seed") if type(data.get("seed")) is int else 0
            self._attack(data.get("attacker"), data.get("pattern"), strength, seed)
        elif kind == "hurt":
            if type(data.get("damage")) is int:
                self._hurt(data.get("pid"), data["damage"])
        elif kind == "end":
            self._show_end(data.get("how"), data.get("winner"),
                           [line for line in _list(data.get("lines")) if isinstance(line, str)])

    def _from_opponent(self, pid, kind: Any, data):
        if pid != self.opponent_id:
            return
        if kind == "plan":
            if self.phase in ("choose", "wait") and self.deadline is not None:
                if isinstance(data.get("plan"), list):
                    self.plans_in[pid] = data["plan"]
                else:
                    self.plans_in.pop(pid, None)
                self._picked()
        elif kind == "bar":
            accuracy = _number(data.get("accuracy"))
            self.accuracy[pid] = None if accuracy is None else max(0.0, min(1.0, accuracy))
            self.ready.add(pid)
            self._maybe_attack()
        elif kind == "ready":
            self.ready.add(pid)
            self._maybe_attack()
        elif kind == "hit" and self.watching and self.wave is not None:
            self._was_hit(pid)
            self._sync()
            if self.duel.ending():
                self._finish_duel(self.duel.ending(), [])
        elif kind == "graze" and type(data.get("n")) is int and 0 < data["n"] <= 60:
            self.duel.graze(pid, data["n"])
            self._sync()
        elif kind == "done":
            self.defender_done = True

    # --- Keys and time ---

    def handle_event(self, evt):
        if not self.active or evt.type != pygame.KEYDOWN:
            return super().handle_event(evt)
        if self.phase == "wait":
            if evt.key in BACK and self.plans and self.choosing and not self.ended:
                self.plans = {}
                if self.lead:
                    self.plans_in.pop(self.you, None)
                    self._picked()
                else:
                    self._tell("plan", plan=None)
                self.phase = "choose"
                self.mode, self.cursor = "commands", 0
                self._sound("hover")
            return True
        return super().handle_event(evt)

    def update(self, dt, keys):
        super().update(dt, keys)
        if not self.active or not self.lead:
            return
        if self.phase in ("choose", "wait") and self.deadline is not None and self.time >= self.deadline:
            for pid in self.duel.order:
                self.plans_in.setdefault(pid, ["defend"])
            self._resolve_turn()
        elif self.phase == "wait" and self.ready_since is not None and self.time - self.ready_since > WAIT_LIMIT:
            self.ready |= set(self.duel.order)
            self._maybe_attack()

    # --- Drawing ---

    def draw(self, surface):
        super().draw(surface)
        if not self.active:
            return
        if self.phase == "wait":
            rect = self.box.bottom_rect.move(0, self._ui_dy())   # (19d: it slides with the rest)
            surface.blit(self.menu_back, rect)
            surface.blit(self.font.render(fit_text(self.font, self.wait_text or "* ...", rect.width - 80), True, WHITE),
                         (rect.x + 40, rect.y + 30))
        if self.phase in ("choose", "wait"):
            if self.lead and self.deadline is not None and len(self.plans_in) == 1:
                draw_clock(surface, self.small, self.deadline - self.time)
            elif not self.lead and self.clock_until is not None and len(self.waiting_ids) == 1:
                draw_clock(surface, self.small, self.clock_until - self.time)

    def _motion(self, dt):
        super()._motion(dt)
        foe = self.fight.foes[0]
        self._slide("foe", max(0, foe.hp), foe.max_hp, dt)   # (19d: their bar slides too)

    def _draw_status(self, surface):
        """Your HP and theirs (19d: sliding, with what was just lost catching up)."""
        me, foe = self.fight.party[0], self.fight.foes[0]
        width = 300
        start = (self.size[0] - (width * 2 + 16)) // 2
        for i, (key, name, hp, max_hp, active) in enumerate(((id(me), me.name, me.hp, me.max_hp, self.phase == "choose"),
                                                             ("foe", foe.name, foe.hp, foe.max_hp, False))):
            rect = pygame.Rect(start + i * (width + 16), 386, width, 46)
            if key in self.box_shakes:
                if self.time - self.box_shakes[key] >= BOX_SHAKE[0]:
                    del self.box_shakes[key]
                else:
                    rect.x += effects.shake(self.time - self.box_shakes[key], BOX_SHAKE[0],
                                            effects.gentle_shake(BOX_SHAKE[1], BOX_SHAKE[0])[0])   # (19e)
            pygame.draw.rect(surface, (0, 0, 0), rect)
            pygame.draw.rect(surface, (255, 255, 0) if active else GREY, rect, width=2)
            surface.blit(self.small.render(name, True, (255, 255, 0) if active else WHITE), (rect.x + 10, rect.y + 8))
            bar = pygame.Rect(rect.x + 130, rect.y + 12, 90, 20)
            surface.fill((120, 20, 20), bar)
            shown, lag, _wait = self.bars.get(key) or (max(0, hp), max(0, hp), 0)

            def width_of(value: float):
                return round(bar.width * max(0.0, min(float(max_hp), value)) / max(1, max_hp))
            if lag > shown:
                surface.fill(LAG_COLOUR, (bar.x, bar.y, width_of(lag), bar.height))
            surface.fill((255, 255, 0), (bar.x, bar.y, width_of(shown), bar.height))
            surface.blit(self.small.render(f"{max(0, round(shown))}/{max_hp}", True, WHITE), (bar.right + 8, rect.y + 8))
            self._draw_buffs(surface, rect, me if i == 0 else foe)   # (19f.1)

    def _draw_bullets(self, surface, soul=True):
        if self.wave is None:
            return None
        if not self.watching:
            return super()._draw_bullets(surface)
        left, top, width, height = self.wave.box
        pygame.draw.rect(surface, (0, 0, 0), (left, top, width, height))
        pygame.draw.rect(surface, WHITE, (left - 4, top - 4, width + 8, height + 8), width=4)
        souldraw.draw_under(surface, self.wave)   # (19a)
        for b in self.wave.bullets:
            if left - b.r <= b.x <= left + width + b.r and top - b.r <= b.y <= top + height + b.r:
                souldraw.draw_bullet(surface, b)
        if self.ghost is not None:   # (19a: their SOUL, in their colour, with the state's outline)
            souldraw.draw_soul(surface, self.ghost[0], self.ghost[1], self.ghost[3] if len(self.ghost) > 3 else "red",
                               outline=self.wave.state, size=self.fight.foes[0].soul_size,   # (19f.2)
                               flip=souldraw.soul_flip(self.wave, len(self.ghost) > 4 and self.ghost[4]))
        label = self.small.render(f"{self.fight.foes[0].name} is dodging your attack!", True, GREY)
        surface.blit(label, label.get_rect(midtop=(left + width // 2, top + height + 14)))
        return None


def _list(value):
    return value if isinstance(value, list) else []


def _hits(data):
    """[(pid, damage)] from a message's "hits", checked."""
    return [(h[0], h[1]) for h in _list(data.get("hits"))[:4] if isinstance(h, list) and len(h) == 2 and type(h[1]) is int]


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None
