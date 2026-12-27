"""(20.5b) The rules of a serious fight between two sides, of up to three each: players and their companions. What
one on one has (duelrules.py), with somebody to pick for everything, and more:

    sides = [PartySide(1, "Kris", 40, 60, 10, 2, team=1, attacks=("rain",)), ...]     # seats 1 to 6
    rules = PartyDuel(sides, items=book, bags={1: {"pie": 2}}, allowed_spells=...)
    lines, attackers, ending = rules.resolve({seat: plan, ...})      # everybody has picked
    boxes = rules.boxes(attackers, accuracy)     # who dodges what: {the player's seat: [(attacker, pattern, strength, target)]}
    rules.strike(target, attacker)               # a bullet hit them: the damage (None: nobody's there to be hurt)
    rules.new_turn();  rules.snapshot_for(seat)

Plans, as games send them (a target is a seat; one that can't be is somebody else who fits):
    ["fight", attack, target]   ["check", target]   ["spell", id, target, "attack" or "defence"]
    ["item", id, target]        ["spare"]           ["giveup"]        ["defend"]
    ["run"]                     (20.5c) only for the side that was attacked (rules.runners): it can fail

- A side shares its TP, as a party does in every battle.
- At 0 HP you're down, and get back up slowly: a little HP every turn, as in ordinary battles. A side has lost once
  everyone in it is down at the same time, or when none of its players is in it any more.
- Giving up (or not coming back) takes one player out, with their companions. The others go on.
- (20.5c) Running takes them out too, but nobody has beaten them: RUN_FIRST of the time in the first turn, and RUN_MORE
  more often every turn after it.
- (20.5c) join(side): somebody comes to help, between two turns.
- It's a draw when every player who's standing, on both sides, offers one in the same turn.
- The side that acts first takes turns. Whoever falls before their turn doesn't act.
No pygame here: the server runs it (partyfight.py).
"""
import math
from typing import Any

import builtabilities as ba
from abilities import ABILITIES, BOOSTS, CHARGE_POWER, DEFAULT_ELEMENTS
from battle import DEFEND_TP, GRAZE_TP, SPELLS, TP_MAX, Fight
from duelrules import Duel, Side, side_from

DRAWN = 0.5             # Draw: the attack that's drawn does this much
RISE = 8                # somebody who's down gets a part of their HP back every turn: this many turns for all of it
RUN_FIRST, RUN_MORE = 0.3, 0.2      # (20.5c) how often running works in the first turn, and how much more every turn after it


class PartySide(Side):
    """Somebody in the fight. seat: who they are in it; owner: the seat of the player who picks and dodges for them
    (their own, for a player); companion: a companion's id, or None."""
    pot: Any = None          # [their side's TP], shared

    def __init__(self, seat, name, hp, max_hp, at, df, team=1, owner=None, companion=None, rogue=False, **more):
        super().__init__(seat, name, max_hp, max_hp, at, df, **more)
        self.hp = max(1, min(hp, self.max_hp))
        self.seat, self.team, self.owner = seat, team, owner or seat
        self.companion, self.rogue = companion, rogue
        self.out: Any = None         # "gave_up", "left" or (20.5c) "ran": not in it any more
        self.drawing = None          # Draw: the seat of the one whose attack they take this turn
        self.target = None           # Charge: who they hit back

    @property
    def tp(self):
        return self.pot[0] if self.pot is not None else 0

    @tp.setter
    def tp(self, value):
        if self.pot is not None:
            self.pot[0] = value

    @property
    def standing(self):
        return self.hp > 0 and not self.out

    def to_dict(self):
        out = dict(super().to_dict(), team=self.team, owner=self.owner)
        if self.companion is not None:
            out["companion"] = self.companion
        if self.rogue:
            out["rogue"] = True
        if self.out:
            out["out"] = self.out
        return out


class PartyDuel(Duel):
    def __init__(self, sides, items=None, bags=None, **rules):
        a, b = sides[0], next(s for s in sides if s.team != sides[0].team)
        super().__init__(a, b, **rules)
        self.sides = {s.pid: s for s in sides}
        self.order = [s.pid for s in sides]
        self.pots = {1: [0], 2: [0]}
        for side in sides:
            side.pot = self.pots[side.team]
        self.items = items
        kept = {s.pid: dict((bags or {}).get(s.pid) or {}) for s in sides if s.companion is None}
        used: Any = {s.pid: {} for s in sides if s.companion is None}
        self.bags = {s.pid: kept[s.owner] for s in sides}      # (a companion uses what's in its player's bag)
        self.used = {s.pid: used[s.owner] for s in sides}
        self.rose = []        # [seat]: who got back up as this turn began
        self.did = {}         # seat -> what they did this turn ("fight", "act", "magic", "item", "defend", "spare")
        self.drawn = {}       # attacker's seat -> the seat that drew their attack this turn
        self.runners = None   # (20.5c) the side that was attacked without asking: only they can run

    def join(self, side, bag=None):
        """(20.5c) Another player on a side, from the next turn on."""
        last = max(i for i, pid in enumerate(self.order) if self.sides[pid].team == side.team)
        self.order.insert(last + 1, side.pid)
        self.sides[side.pid] = side
        side.pot = self.pots[side.team]
        self.bags[side.pid], self.used[side.pid] = dict(bag or {}), {}

    def run_chance(self):
        return round(min(1.0, RUN_FIRST + RUN_MORE * self.turn), 2)

    # --- Who's who ---

    def team(self, number):
        return [self.sides[pid] for pid in self.order if self.sides[pid].team == number]

    def standing(self, number):
        return [s for s in self.team(number) if s.standing]

    def players(self, number):
        """A side's players who are still in it, down or not."""
        return [s for s in self.team(number) if s.companion is None and not s.out]

    def others(self, side):
        return self.standing(3 - side.team)

    def other(self, pid):
        """Somebody on the other side (the rules for two ask for "the" other one)."""
        side = self.sides[pid]
        left: Any = self.others(side) or self.team(3 - side.team)
        return left[0]

    def _foe(self, side, seat) -> Any:
        """The one a plan is for, if they can be hit, or somebody who can."""
        left: Any = self.others(side)
        return next((s for s in left if s.pid == seat), None) or (self.rng.choice(left) if left else None)

    def _ally(self, side, seat):
        mine = [s for s in self.team(side.team) if not s.out]
        return next((s for s in mine if s.pid == seat), side)

    def picks_for(self, seat):
        """The seats a player picks for now: their own and their companions', those who are standing."""
        return [s.pid for s in self.sides.values() if s.owner == seat and s.standing and not s.rogue]

    # --- A turn ---

    def _acting(self):
        first = 1 if self.turn % 2 == 0 else 2
        return self.team(first) + self.team(3 - first)

    def resolve(self, plans):
        lines, attackers = [], []
        self.hits, self.built_shown, self.did, self.drawn = [], [], {}, {}
        for side in self.sides.values():
            side.draw, side.drawing = False, None
        for side in self._acting():
            if not side.standing:
                continue
            plan = self._rogue_plan(side) if side.rogue else plans.get(side.pid)
            plan = plan if isinstance(plan, list) and plan else ["defend"]
            kind, target = plan[0], (plan[2] if len(plan) > 2 else plan[1] if len(plan) > 1 else None)
            if kind == "fight" and len(plan) == 3 and plan[1] in side.attacks:
                self.did[side.pid] = "fight"
                attackers.append((side.pid, plan[1], target))
            elif kind == "check" and self._foe(side, target) is not None:
                other = self._foe(side, target)
                self.did[side.pid] = "act"
                lines.append(f"* {other.name.upper()} - LV {other.lv}  AT {other.at}  DF {other.df}  HP {max(0, other.hp)}/{other.max_hp}")
            elif kind == "spell" and len(plan) in (3, 4) and self.can_cast(side, plan[1]):
                self.did[side.pid] = "act" if side.kind == "human" and (plan[1] == ba.BUILT_ID or plan[1] in ABILITIES) else "magic"
                lines += self.cast_on(side, plan[1], target, plan[3] if len(plan) == 4 else None)
            elif kind == "item" and len(plan) == 3 and self.can_use(side, plan[1]):
                self.did[side.pid] = "item"
                lines += self._item_on(side, plan[1], self._ally(side, target))
            elif kind == "spare" and side.companion is None:
                self.did[side.pid] = "spare"
                side.draw = True
                lines.append(f"* {side.name} offers a draw.")
            elif kind == "giveup" and side.companion is None:
                self.take_out(side.pid, "gave_up")
                lines.append(f"* {side.name} gives up.")
            elif kind == "run" and side.companion is None and side.team == self.runners:   # (20.5c)
                self.did[side.pid] = "run"
                if self.rng.random() < self.run_chance():
                    self.take_out(side.pid, "ran")
                    lines.append(f"* {side.name} ran away!")
                else:
                    lines.append(f"* {side.name} tried to run, but couldn't get away.")
            else:
                self.did[side.pid] = "defend"
                side.defending = True
                side.tp = min(TP_MAX, side.tp + DEFEND_TP)
                lines.append(f"* {side.name} is defending.")
        if self._all_draw():
            return lines + ["* Everyone agrees to call it a draw."], [], ("draw", None)
        ending = self.ending()
        if ending:
            return lines, [], ending
        return lines, self._aimed(attackers), None

    def _rogue_plan(self, side):
        foes = self.others(side)
        return ["fight", self.rng.choice(side.attacks), self.rng.choice(foes).pid] if foes and side.attacks else ["defend"]

    def _all_draw(self):
        asked = [s for s in self.sides.values() if s.companion is None and s.standing]
        return bool(asked) and {s.team for s in asked} == {1, 2} and all(s.draw for s in asked)

    def _aimed(self, attackers):
        """Who really attacks whom, now that everybody has acted."""
        out = []
        for seat, pattern, target in attackers:
            side = self.sides[seat]
            if not side.standing:
                continue
            drawer: Any = next((s for s in self.others(side) if s.drawing == seat), None)
            if drawer is not None:
                self.drawn[seat] = drawer.pid
            hit = drawer or self._foe(side, target)
            if hit is not None:
                out.append((seat, pattern, hit.pid))
        return out

    def boxes(self, attackers, accuracy):
        """What each player has to dodge, for themselves and their companions: {seat: [(attacker, pattern id,
        strength, target)]}. Several at once are each a little gentler, as with enemies."""
        out: Any = {}
        for seat, pattern, target in attackers:
            strength = self.strength_of(seat, self.rng.uniform(0.3, 1.0) if self.sides[seat].rogue else accuracy.get(seat))
            out.setdefault(self.sides[target].owner, []).append((seat, pattern, strength, target))
        return {owner: [(a, p, round(s / math.sqrt(len(hits)), 4), t) for a, p, s, t in hits] for owner, hits in out.items()}

    # --- What they do to each other ---

    @staticmethod
    def _hurt(side: Any, damage):
        """Take HP off somebody: never further below 0 than half of what they have at most, so they can get back up."""
        side.hp = max(side.hp - damage, -(side.max_hp // 2))

    def strike(self, target, attacker):
        """A bullet of `attacker`'s hit `target`. The damage; 0 when it didn't hurt them (they parried it: then
        `parried` says what it did); None when they're down or gone already."""
        side, by = self.sides[target], self.sides[attacker]
        self.parried = None
        if not side.standing:
            return None
        if side.has("parry"):
            side.drop("parry")
            damage = by.taken(max(1, by.power - by.df // 5))
            if by.standing:
                self._hurt(by, damage)
            self.parried = (by.pid, damage)
            return 0
        if side.block():
            return 0
        damage = side.taken(max(1, round(by.power * by.weakening) - side.df // 5))
        if self.drawn.get(attacker) == target:
            damage = max(1, round(damage * DRAWN))
        self._hurt(side, damage)
        return damage

    def _hit_with(self, other, damage):
        damage = other.taken(max(1, round(damage)))
        self._hurt(other, damage)
        self.hits.append((other.pid, damage))
        return damage

    def cast_on(self, side, spell_id, target, stat=None):
        if spell_id == ba.BUILT_ID:
            return self._built_on(side, target)
        ability: Any = ABILITIES[spell_id] if spell_id in self.own_abilities(side) else None
        if ability is not None:
            return self._ability_on(side, ability, target, stat)
        spell = SPELLS[spell_id]
        side.tp -= spell.tp
        lines = [f"* {side.name} cast {spell.name.upper()}!"]
        if spell.kind == "heal":
            return lines + self._healed(self._ally(side, target), 0.5)
        other = self._foe(side, target)
        if other is None:
            return lines
        damage = self._hit_with(other, side.power * (2.6 if spell_id == "rude_buster" else 1.3) + 4 - other.df)
        return lines + [f"* {other.name} took {damage} damage."]

    @staticmethod
    def _healed(one: Any, share):
        before: int = max(0, one.hp)
        part: int = round(one.max_hp * share)
        healed: int = min(one.max_hp, before + max(1, part))
        one.hp = healed
        return [f"* {one.name} recovered {healed - before} HP."]

    def _ability_on(self, side, ability, target, stat):
        side.tp -= ability.tp
        name, kind = side.name, ability.kind
        if kind == "heal":
            return [f"* {name} cast {ability.name.upper()}!"] + self._healed(self._ally(side, target), 0.5)
        if kind == "courage":
            for one in self.standing(side.team):
                one.give("courage")
            return [f"* {name}'s Courage reached everyone! They take less damage for 3 turns." if len(self.standing(side.team)) > 1
                    else f"* {name}'s Courage! They take less damage for 3 turns."]
        if kind == "boost":
            one, stat = self._ally(side, target), stat if stat in dict(BOOSTS) else "attack"
            one.give(stat)
            whose = "their own" if one is side else f"{one.name}'s"
            return [f"* {name} raised {whose} {dict(BOOSTS)[stat].lower()} until the end of their next turn."]
        if kind in ("parry", "grace"):
            side.give(kind)
            return [f"* {name} is ready to parry the next bullet." if kind == "parry" else
                    f"* {name}'s SOUL feels light. It's faster for 3 turns."]
        other = self._foe(side, target)
        if other is None:
            return []
        if kind in ("damage", "unleash"):
            damage = self._hit_with(other, side.power * ability.power + 4 - (other.df if kind == "damage" else 0))
            return [f"* {name} cast {ability.name.upper()}!" if kind == "damage" else f"* {name}'s SOUL shone its power on {other.name}!",
                    f"* {other.name} took {damage} damage."]
        if kind in ("sleep", "ramble"):
            other.give("weakened")
            return [f"* {name} cast PACIFY! {other.name} feels drowsy." if kind == "sleep" else
                    f"* {name} rambled on and on at {other.name}.", f"* {other.name}'s next attack will be weaker."]
        if kind == "draw":
            side.drawing = other.pid
            return [f"* {name} drew {other.name}'s attention. An attack of theirs only goes for {name}, and does half the damage."]
        side.charging, side.target = True, other.pid   # (charge)
        return [f"* {name} is holding back, waiting for {other.name} to finish..."]

    def _built_on(self, side, target):
        """(19f.2) An ability built for a SOUL: every part of it, on whoever each is for."""
        built, other = self.built_of(side), self._foe(side, target)
        side.tp -= built.tp
        self.built_shown.append((side.pid, other.pid if other is not None else None))
        if "hp" in built.drawbacks:
            side.hp = max(1, side.hp - math.ceil(side.max_hp * ba.HP_SHARE))
        if "hurt" in built.drawbacks:
            side.give("hurt", ba.HURT_TURNS)
        side.built_used, said = True, []
        for part in built.parts:
            what, i, turns, every = ba.PARTS[part["part"]], part["step"] - 1, part.get("turns", 1), part.get("all", False)
            if not what.foe:
                who = self.standing(side.team) if every else [side]
                said += Fight.help_from(what, i, turns, who, "Everyone" if len(who) > 1 else who[0].name)
                continue
            for one in self.others(side) if every else [other] if other is not None and other.standing else []:
                if what.id == "damage":
                    said.append(f"{one.name} took {self._hit_with(one, side.power * ba.DAMAGE[i] + 4 - one.df)} damage.")
                elif what.id == "expose":
                    one.give_built("expose", i + 1, turns + 1)
                    said.append(f"{one.name}'s defence went down.")
                else:   # (weaken, and what TIRED and mercy do between players)
                    one.give_built("weaken", i + 1, turns if what.id == "weaken" else 1)
                    said.append(f"{one.name}'s attack went down.")
        return [ba.battle_line(built.data, side.name, other.name if other is not None else "everyone")] + ba.pages(list(dict.fromkeys(said)))

    def _item_on(self, side, item_id, target):
        bag, used = self.bags[side.pid], self.used[side.pid]
        bag[item_id] -= 1
        if bag[item_id] <= 0:
            del bag[item_id]
        used[item_id] = used.get(item_id, 0) + 1
        item = self.items.get(item_id)
        lines = [f"* {side.name} used the {item.name}." if target is side else f"* {side.name} used the {item.name} on {target.name}."]
        if item.heal:
            before = max(0, target.hp)
            target.hp = min(target.max_hp, before + item.heal)
            lines.append(f"* {target.name} recovered {target.hp - before} HP." if target.hp < target.max_hp else
                         f"* {target.name}'s HP was maxed out.")
        return lines

    def release_charges(self):
        """After the attacks: whoever used Charge hits. (lines, [(seat, damage)])."""
        lines, hits = [], []
        for side in self._acting():
            charging, side.charging = side.charging, False
            other = self._foe(side, side.target) if charging and side.standing else None
            if other is not None:
                damage = other.taken(max(1, round(side.power * CHARGE_POWER + 4 - other.df)))
                self._hurt(other, damage)
                hits.append((other.pid, damage))
                lines.append(f"* {side.name} struck back! {other.name} took {damage} damage.")
        return lines, hits

    def graze(self, pid, count):
        side = self.sides[pid]
        side.tp = min(TP_MAX, side.tp + GRAZE_TP * count)

    # --- Going on, and the end ---

    def take_out(self, seat, why):
        """A player isn't in it any more, nor are their companions."""
        for side in self.sides.values():
            if side.owner == seat and not side.out:
                side.out = why

    def ending(self):
        """None, ("draw", None) or (how, the side that won): how is "won", or why the last of the others went ("ran": all
        of them did, 20.5c, so nobody's beaten)."""
        lost = [t for t in (1, 2) if not self.standing(t) or not self.players(t)]
        if len(lost) == 2:
            return "draw", None
        if not lost:
            return None
        if self.players(lost[0]):
            return "won", 3 - lost[0]
        gone = [s.out for s in self.team(lost[0]) if s.companion is None]
        return next((why for why in ("gave_up", "left") if why in gone), "ran"), 3 - lost[0]

    def new_turn(self):
        self.turn += 1
        self.rose = []
        side: Any
        for side in self.sides.values():
            if side.out:
                continue
            side.defending = False
            side.regrow()
            side.tick()
            if side.hp <= 0:
                side.hp = min(side.max_hp, side.hp + max(1, side.max_hp // RISE))
                if side.hp > 0:
                    self.rose.append(side.pid)

    def snapshot(self):
        return {"sides": [self.sides[pid].to_dict() for pid in self.order], "turn": self.turn, "tp": [self.pots[1][0], self.pots[2][0]],
                "old_spells": self.old_spells, "off": sorted(self.off), "built_rules": self.built_rules.to_dict()}

    def snapshot_for(self, seat):
        """What one player's game is told: the fight, and only their own bag. (20.5c) And how often running works, if they can."""
        side: Any = self.sides.get(seat)
        run = {"run": self.run_chance()} if side is not None and side.team == self.runners else {}
        return dict(self.snapshot(), bag=dict(self.bags.get(seat) or {}), **run)


def companion_side(seat, team, owner, state, attacks):
    """A PartySide for a companion. state: its companions.CompanionState; attacks: the ids it can use here."""
    who = state.who
    return PartySide(seat, who.name, state.stats["hp"], state.stats["max_hp"], state.stat("at"), state.stat("df"), team=team, owner=owner,
                     companion=who.id, rogue=who.rogue, lv=state.stat("lv"), spells=who.spells, attacks=attacks, kind=who.kind,
                     elements=tuple(who.elements) or DEFAULT_ELEMENTS)


def player_side(seat, team, me, patterns=None, allowed=None, own=None) -> Any:
    """A PartySide for a player, from what their game sent about their character (duelrules.side_from), or None."""
    side: Any = side_from(seat, me, patterns, allowed, own)
    if side is None:
        return None
    out = PartySide(seat, side.name, side.max_hp, side.max_hp, side.at, side.df, team=team, lv=side.lv, spells=side.spells,
                    attacks=side.attacks, own=side.own, kind=side.kind, soul=side.soul, elements=side.elements)
    out.built, out.built_used = side.built, side.built_used
    return out
