"""(20.5b) A serious fight between two sides of up to three, as the server runs it: a party against another, or
players with their companions. serious.py has the asking, the stakes and what everybody has afterwards; the rules
are partyduel.py's. One on one without companions stays serious.Fight, which 20.5a's games know too.

    fight = PartyFight(outside, fight_id, fighters, duel, patterns, modes, choose_time, states, clock)

`fighters`: a serious.Fighter for every player, with .team (1 or 2) and .crew ([(seat, companion's id)]). modes: how
each side decides at the end, {team: "leader" or "vote"}; its leader is its first player.

What's different from one on one:
- Everyone picks for themselves and for their companions, in any order.
- Everybody who's attacked dodges at the same time, each in a box of their own with everything that's coming for them
  and their companions. The server plays every box from its player's keys.
- Somebody whose connection goes: the others fight on, and the missing one defends and stands still. When they were the
  last one there on their side, it waits, as one on one does. After RETURN_TIME seconds they're out of it.
- (20.5c) In an attack (`raid`: attacks.py) the side that was attacked can run, and whoever gets away is out of it at once.
  Until the first turn is over others can come to help the smaller side: expect(fighter, side), and they're in it from
  the next turn on.
- The winners choose for each player who lost, by their party's mode: the leader does, or everyone votes (a tie spares).

Messages, besides Fight's (every "data" has "state"):
    begin {party: true, seat, team, who: [{seat, team, name, id, owner, companion}], own: {seat: patterns}, stakes, state, mode}
    choose {left, seats: who's asked}    waiting {seats, left}
    resolve {lines, bars: [seat], hits, built: [[seat, target]], did: {seat: what}}
    attack {a, boxes: [{dodger, seed, hits: [[attacker, pattern, strength, target], ...]}]}
    soul {seat, x, y, c, f} (shared)    boxdone {seat}
    hurt {seat, damage, by}   parry {seat, damage, by}   shield {seat}
    charge {lines, hits}      gone {name, left}    back {name}   out {seat, why}
    coming {name, team, stakes}           (20.5c) somebody comes to help, from the next turn on; then:
    joined {who: [as in begin], own, stakes}      they get a "begin" of their own ("joined": true). stakes: [team 1's, team 2's];
                                          in a "resolve" too, when somebody ran
    paused {name, left}       verdict {how, winner (a team), lines, left, losers: [seat], pickers: [seat]}   votes {votes}
From games: here / plan {seat, plan} / bar {seat, accuracy} / ready / keys {a, runs} / verdict {spare: {seat: true or false}}
"""
import time
from typing import Any

import serious
import soulstates
from bullets import STEP, Wave
from serious import AHEAD, MAX_RUNS, READ_WAIT, SLACK, VERDICT_TIME, Fight

SOUL_EVERY = 0.1          # seconds between telling the others where somebody's heart is


class Box:
    """What one player dodges in this turn's attacks."""

    def __init__(self, seat, hits, wave, seed, now):
        self.seat, self.hits, self.wave, self.seed = seat, hits, wave, seed
        self.steps = 0
        self.began = self.keys_at = now
        self.told = 0.0           # when the others last heard where the heart is
        self.still = False        # nobody's there to dodge it: it goes on by itself
        self.done = wave is None


class PartyFight(Fight):
    def __init__(self, outside, fight_id, fighters, duel, patterns, modes, choose_time=30, states=True, clock=time.monotonic):
        super().__init__(outside, fight_id, fighters, duel, patterns, choose_time, states, clock)
        self.modes = modes
        self.boxes: Any = {}      # the dodger's seat -> Box
        self.targets: Any = []    # [(attacker, pattern, target)] of this turn
        self.votes: Any = {}      # a winner's seat -> {a loser's seat: spared}
        self.crew_attacks: Any = {}
        self.coming: Any = []     # (20.5c) [(fighter, their PartySide)] who join when the next turn begins

    # --- (20.5c) Coming to help, and running ---

    def everyone(self):
        return super().everyone() + [f for f, _side in self.coming]

    def heads(self, team):
        """How many are on a side, companions too, and who's on their way."""
        return sum(not s.out for s in self.duel.team(team)) + sum(f.team == team for f, _side in self.coming)

    def stakes(self):
        """What each side has at stake now."""
        return [serious.together([f.stake for f in self.everyone() if f.team == team]) for team in (1, 2)]

    def next_seat(self):
        taken: Any = max(list(self.duel.order) + [f.seat for f, _side in self.coming])
        return taken + 1

    def expect(self, fighter, side):
        """Somebody comes to help: they watch until the next turn."""
        self.coming.append((fighter, side))
        self.outside.watching[fighter.player] = self
        self.watch(fighter.player, fighter.team, coming=True)
        self._both("coming", name=fighter.name, team=fighter.team, stakes=self.stakes())

    def _turn(self):
        if self.started and self.open:
            self.open = False
            self.outside.attacks.statuses(self)
        coming, self.coming = self.coming, []
        if self.started:
            self.duel.new_turn()
        self.started = True
        for fighter, side in coming:
            self._let_in(fighter, side)
        self._choose()

    def _let_in(self, fighter, side):
        self.outside.unwatch(fighter.player)
        self.duel.join(side, fighter.state.items)
        self.fighters[fighter.seat] = fighter
        who = [w for w in self.who() if w["seat"] == fighter.seat]
        self._both("joined", who=who, own={str(fighter.seat): fighter.me.get("own") or {}}, stakes=self.stakes())
        fighter.returning = fighter.new = True      # (it goes on: they're in it once their game shows it)
        fighter.away = self.clock()
        self.begin(fighter, joined=True)

    def left(self, player):
        for one in [c for c in self.coming if c[0].player is player]:   # (gone before they were in it)
            self.coming.remove(one)
            one[0].player = None
            self.outside.not_needed(self, one[0], "")
            return
        super().left(player)

    def _run_away(self):
        away = [f for f in self.everyone() if f.seat in self.fighters and self.side(f).out == "ran"]
        for fighter in away:
            self.outside.ran(self, fighter)
        return bool(away)

    # --- Who's there ---

    def side(self, fighter):
        return self.duel.sides[fighter.seat]

    def there(self, fighter):
        """Whether they can do their part now."""
        return fighter.player is not None and fighter.away is None and not self.side(fighter).out

    def on(self, team):
        """A side's players who are still in it, their connection there or not."""
        return [f for f in self.fighters.values() if f.team == team and not self.side(f).out]

    def other(self, seat):
        raise TypeError("there's more than one on the other side")

    def who(self):
        who = []
        for seat in self.duel.order:
            side = self.duel.sides[seat]
            owner = self.fighters[side.owner]
            who.append({"seat": seat, "team": side.team, "name": side.name, "owner": side.owner,
                        "id": owner.player.id if owner.player is not None else None,
                        **({"companion": side.companion} if side.companion is not None else {})})
        return who

    def begin(self, fighter, resume=False, joined=False):
        fighter.player.conn.send({
            "t": "fight", "do": "begin", "party": True, "fight": self.id, "seat": fighter.seat, "team": fighter.team, "resume": resume,
            "who": self.who(), **({"raid": True} if self.raid else {}), **({"joined": True} if joined else {}), "own": {str(f.seat): f.me.get("own") or {} for f in self.fighters.values()},
            "stakes": self.stakes()[::1 if fighter.team == 1 else -1], "mode": self.modes[fighter.team],
            "state": self.duel.snapshot_for(fighter.seat)})

    # --- A game's part ---

    def told(self, fighter, data):
        kind = data.get("k")
        if kind == "here":
            self._here(fighter)
        elif self.paused is not None or self.phase == "over" or fighter.away is not None:
            return
        elif kind == "plan" and self.phase == "choose":
            self._on_plan(fighter, data)
        elif kind == "bar" and self.phase == "lines":
            seat = data.get("seat")
            if type(seat) is int and seat in self.bars and seat not in self.accuracy and self.duel.sides[seat].owner == fighter.seat:
                self.accuracy[seat] = serious.accuracy(data.get("accuracy"))
        elif kind == "ready" and self.phase in ("lines", "charge"):
            self.ready.add(fighter.seat)
            self._all_read()
        elif kind == "keys" and self.phase == "attack":
            box: Any = self.boxes.get(fighter.seat)
            if box is not None and data.get("a") == self.count and not box.done and not box.still:
                box.keys_at = self.clock()
                self._dodge_in(box, data.get("runs"))
        elif kind == "verdict" and self.phase == "verdict":
            self._vote(fighter, data.get("spare"))

    def _here(self, fighter):
        self.here.add(fighter.seat)
        if fighter.returning:
            fighter.returning = False
            fighter.away = None
            if not self.side(fighter).out and not fighter.new:
                self._tell_others(fighter, "back", name=fighter.name)
            fighter.new = False
            self._maybe_go_on(fighter)
        elif self.phase == "opening" and self.here >= {f.seat for f in self.fighters.values() if f.away is None} and self.paused is None:
            self._turn()

    def _tell_others(self, fighter, kind, **fields):
        for other in self.fighters.values():
            if other is not fighter:
                self._send(other, kind, **fields)
        self._show(kind, **fields)

    def as_sides(self, kind, fields):
        return fields

    def watched_state(self):
        return self.duel.snapshot()

    # --- Choosing ---

    def _asked(self):
        """The players who pick something this turn, and whose game can."""
        return [f for f in self.fighters.values() if self.there(f) and self.duel.picks_for(f.seat)]

    def _choose(self):
        self.phase, self.plans = "choose", {}
        self.deadline = self.clock() + self.choose_time
        asked = [f.seat for f in self._asked()]
        self._both("choose", seats=asked, left=self.choose_time, rose=list(self.duel.rose))
        if not asked:   # (everyone who's there is down: the turn goes by)
            self._resolve()

    def _on_plan(self, fighter, data):
        seat = data.get("seat", fighter.seat)
        if seat not in self.duel.picks_for(fighter.seat):
            return
        plan = data.get("plan")
        if isinstance(plan, list) and len(plan) <= 4:
            self.plans[seat] = plan
        else:
            self.plans.pop(seat, None)
        self._picked()

    def _picked(self):
        waiting = [f.seat for f in self._asked() if any(seat not in self.plans for seat in self.duel.picks_for(f.seat))]
        if waiting:
            self._both("waiting", seats=waiting, left=max(0.0, round(self.deadline - self.clock(), 1)))
        else:
            self._resolve()

    def _resolve(self):
        lines, attackers, ending = self.duel.resolve(self.plans)
        self.targets = attackers
        self.bars = [seat for seat, _pattern, _target in attackers if not self.duel.sides[seat].rogue]
        shown = {"hits": [list(hit) for hit in self.duel.hits], "built": [list(b) for b in self.duel.built_shown],
                 "did": {str(seat): what for seat, what in self.duel.did.items()}}
        if self._run_away():   # (20.5c)
            shown["stakes"] = self.stakes()
        if ending:
            self._end(ending, lines, **shown)
            return
        self.ready, self.accuracy = set(), {}
        self.phase, self.deadline = "lines", self.clock() + READ_WAIT
        self._both("resolve", lines=lines, bars=self.bars, **shown)
        self._all_read()

    def _all_read(self):
        if self.ready >= {f.seat for f in self.fighters.values() if self.there(f)}:
            self._go_on()

    def _go_on(self):
        if self.phase == "charge" or not self.targets:
            if self.phase == "lines" and self._charges():
                return
            self._turn_over()
            return
        self._attack_all()

    def _charges(self):
        lines, hits = self.duel.release_charges()
        if not lines:
            return False
        self.phase, self.ready = "charge", set()
        self.deadline = self.clock() + READ_WAIT
        self._both("charge", lines=lines, hits=[list(hit) for hit in hits])
        self._all_read()
        return True

    # --- Everybody dodges ---

    def _pattern_of(self, seat, pattern_id):
        """A pattern of somebody's: their player's own (@id), the world's or the game's."""
        own = self.fighters[self.duel.sides[seat].owner].own
        found: Any = own.get(pattern_id) if isinstance(pattern_id, str) and pattern_id.startswith("@") else self.patterns.get(pattern_id)
        return found if found is not None else self.patterns.get("rain")

    def _attack_all(self):
        self.count += 1
        now = self.clock()
        self.phase, self.boxes = "attack", {}
        for seat, hits in self.duel.boxes(self.targets, self.accuracy).items():
            seed = self.duel.rng.randrange(1 << 30)
            self.boxes[seat] = Box(seat, hits, self._wave(seat, hits, seed), seed, now)
        self.targets = []
        self.deadline = now + max([box.wave.duration for box in self.boxes.values() if box.wave is not None], default=0) + SLACK
        self._both("attack", a=self.count, boxes=[{"dodger": box.seat, "seed": box.seed, "hits": [list(h) for h in box.hits]}
                                                  for box in self.boxes.values()])
        for box in self.boxes.values():
            box.still = not self.there(self.fighters[box.seat])
        self._boxes_over()

    def _wave(self, seat, hits, seed):
        attacks = [(self._pattern_of(attacker, pattern), strength, (attacker, target)) for attacker, pattern, strength, target in hits]
        attacks = [a for a in attacks if a[0] is not None]
        if not attacks:
            return None
        wave = Wave(attacks, seed=seed, states=self.states)
        wave.soul.quick, wave.soul.size = self.duel.sides[seat].soul_speed, self.duel.sides[seat].soul_size
        return wave

    def _dodge_in(self, box, runs):
        """The keys somebody's game played their box with: [[steps, dx, dy, fire], ...]. Played here too."""
        most = int((self.clock() - box.began) / STEP) + (0 if box.still else AHEAD)
        grazed = 0
        for run in (runs if isinstance(runs, list) else [])[:MAX_RUNS]:
            if not (isinstance(run, list) and len(run) == 4 and all(type(v) is int for v in run) and run[0] > 0):
                continue
            move = (max(-1, min(1, run[1])), max(-1, min(1, run[2])))
            for _step in range(min(run[0], most - box.steps)):
                if box.done:
                    break
                box.steps += 1
                hits, grazes = box.wave.run_to(box.wave.time + STEP, move, run[3] == 1)
                if grazes and self.duel.sides[box.seat].standing:
                    self.duel.graze(box.seat, grazes)
                    grazed += grazes
                for hit in hits:
                    self._hit(*hit.source)
                    if self.phase != "attack":   # (that was the last one)
                        return
                if box.wave.done or not any(self.duel.sides[target].standing for _a, _p, _s, target in box.hits):
                    box.done = True
        if grazed:
            self._both("graze")
        self._share_soul(box)
        if box.done:
            self._both("boxdone", seat=box.seat)
            self._boxes_over()

    def _share_soul(self, box):
        now = self.clock()
        if now - box.told < SOUL_EVERY and not box.done:
            return
        box.told = now
        side, soul = self.duel.sides[box.seat], box.wave.soul
        for fighter in self.fighters.values():
            if fighter.seat != box.seat and fighter.player is not None:
                fighter.player.conn.send({"t": "fight", "do": "data", "shared": True, "data": {
                    "k": "soul", "seat": box.seat, "x": round(soul.x, 1), "y": round(soul.y, 1), "c": soulstates.clean(side.soul),
                    **({"f": 1} if side.kind == "monster" else {})}})
        self._show_soul(box.seat, {"x": round(soul.x, 1), "y": round(soul.y, 1), "c": soulstates.clean(side.soul),   # (20.5c)
                                   "f": 1 if side.kind == "monster" else 0})

    def _hit(self, attacker, target):
        side = self.duel.sides[target]
        shields = (side.buffs or {}).get("shield", 0)
        damage = self.duel.strike(target, attacker)
        if damage is None:
            return
        if (side.buffs or {}).get("shield", 0) < shields:
            self._both("shield", seat=target)
        elif self.duel.parried is None:
            self._both("hurt", seat=target, damage=damage, by=attacker)
        else:
            back, damage = self.duel.parried
            self._both("parry", seat=back, damage=damage, by=target)
        ending = self.duel.ending()
        if ending:
            self._end(ending, [])

    def _boxes_over(self):
        if self.phase == "attack" and all(box.done for box in self.boxes.values()):
            self.boxes, self.phase = {}, "lines"
            if not self._charges():
                self._turn_over()

    # --- The end ---

    def _end(self, ending, lines, **shown):
        self.boxes, self.targets, self.paused, self.ending = {}, [], None, ending
        how, winner = ending
        for one in list(self.coming):   # (20.5c: too late to be in it)
            self.coming.remove(one)
            self.outside.not_needed(self, one[0], "It's over already.")
        if how in ("draw", "ran"):
            self.phase = "over"
            self._both("verdict", how=how, winner=winner, lines=lines, left=0, losers=[], pickers=[], **shown)
            self.outside.party_over(self, how, winner, {})
            return
        self.phase, self.votes = "verdict", {}
        self.deadline = self.clock() + VERDICT_TIME
        self._tell_verdict(lines, **shown)
        if not self._pickers():
            self._decided()

    def losers(self):
        return [f.seat for f in self.fighters.values() if f.team == 3 - self.ending[1] and not f.released]

    def _pickers(self):
        """Who chooses what happens to the others: the winners' leader (whoever's next, if they aren't there), or all of them."""
        there = [f for f in self.fighters.values() if f.team == self.ending[1] and self.there(f)]
        return [f.seat for f in (there if self.modes[self.ending[1]] == "vote" else there[:1])]

    def _tell_verdict(self, lines, only=None, **shown):
        for fighter in self.fighters.values() if only is None else (only,):
            self._send(fighter, "verdict", how=self.ending[0], winner=self.ending[1], lines=lines, losers=self.losers(),
                       pickers=self._pickers(), left=max(1.0, round(self.deadline - self.clock(), 1)), **shown)
        if only is None:
            self._show("verdict", how=self.ending[0], winner=self.ending[1], lines=lines, losers=self.losers(), pickers=self._pickers(),
                       left=max(1.0, round(self.deadline - self.clock(), 1)), **shown)

    def _now_showing(self) -> Any:
        left = max(1.0, round(self.deadline - self.clock(), 1))
        if self.paused is None and self.phase == "choose":
            return {"k": "choose", "seats": [f.seat for f in self._asked()], "left": left, "rose": []}
        if self.phase == "verdict":
            return {"k": "verdict", "how": self.ending[0], "winner": self.ending[1], "lines": [], "losers": self.losers(),
                    "pickers": self._pickers(), "left": left}
        return None

    def _vote(self, fighter, spare):
        if fighter.seat not in self._pickers() or not isinstance(spare, dict):
            return
        self.votes[fighter.seat] = {seat: spare.get(str(seat)) is not False for seat in self.losers()}
        if set(self._pickers()) <= set(self.votes):
            self._decided()
        else:
            self._both("votes", votes={str(seat): {str(k): v for k, v in vote.items()} for seat, vote in self.votes.items()})

    def _decided(self, spare=True):
        """Everybody who chooses has, or the time's up."""
        fates = {}
        for seat in self.losers():
            said = [vote[seat] for vote in self.votes.values()]
            fates[seat] = said.count(True) >= said.count(False)
        self.phase = "over"
        self.outside.party_over(self, self.ending[0], self.ending[1], fates)

    # --- Somebody's gone ---

    def _gone(self, fighter):
        if fighter.away is None:
            fighter.away = self.clock()
            fighter.breaks += 1
        if self.phase in ("verdict", "over") or self.side(fighter).out:
            if self.phase == "verdict":
                self._someone_less()
            return
        if fighter.breaks > serious.MAX_BREAKS:
            self._out(fighter)
            return
        left = max(0.0, round(serious.RETURN_TIME - (self.clock() - fighter.away), 1))
        if not any(self.there(f) for f in self.on(fighter.team)):   # (nobody to fight on: as one on one)
            if self.paused is None:
                self.paused = self.clock()
            self._both("paused", name=fighter.name, left=left)
            return
        self._tell_others(fighter, "gone", name=fighter.name, left=left)
        self._someone_less()

    def _someone_less(self):
        """The others go on without somebody: nothing waits for them."""
        if self.phase == "choose":
            self._picked()
        elif self.phase in ("lines", "charge"):
            self._all_read()
        elif self.phase == "attack":
            for box in self.boxes.values():
                box.still = box.still or not self.there(self.fighters[box.seat])
        elif self.phase == "verdict" and (not self._pickers() or set(self._pickers()) <= set(self.votes)):
            self._decided()
        elif self.phase == "opening" and self.here >= {f.seat for f in self.fighters.values() if f.away is None}:
            self._turn()

    def _out(self, fighter):
        """Not back in time: out of it, with their companions."""
        self.duel.take_out(fighter.seat, "left")
        ending = self.duel.ending()
        if ending:
            self._end(ending, [])
            return
        self._both("out", seat=fighter.seat, why="left")
        if self.paused is not None:
            if all(any(self.there(f) for f in self.on(team)) for team in (1, 2)):
                self._go_on_from_pause()
        else:
            self._someone_less()

    def _maybe_go_on(self, fighter: Any = None):
        """Somebody's back: they're in it again, from where it is now."""
        if fighter is None:
            return
        if self.phase == "verdict":
            self._tell_verdict([], only=fighter)
            return
        if self.paused is not None:
            if all(any(self.there(f) for f in self.on(team)) for team in (1, 2)):
                self._go_on_from_pause()
            return
        if self.phase == "choose":
            self._send(fighter, "choose", seats=[f.seat for f in self._asked()], left=max(1.0, round(self.deadline - self.clock(), 1)), rose=[])
        else:   # (they've missed what's going on: at the next turn)
            self.ready.add(fighter.seat)
            if self.phase in ("lines", "charge"):
                self._all_read()

    def _go_on_from_pause(self):
        """With whole clocks, from where it stopped."""
        self.paused = None
        if self.phase == "opening":
            self._turn()
        elif self.phase == "choose":
            self._choose()
        elif self.phase == "attack":   # (the boxes that weren't over yet, from their start)
            now, left = self.clock(), [box for box in self.boxes.values() if not box.done]
            self.count += 1
            self.boxes = {}
            for box in left:
                again = self.boxes[box.seat] = Box(box.seat, box.hits, self._wave(box.seat, box.hits, box.seed), box.seed, now)
                again.still = not self.there(self.fighters[box.seat])
            self.deadline = now + max([box.wave.duration for box in self.boxes.values() if box.wave is not None], default=0) + SLACK
            self._both("attack", a=self.count, boxes=[{"dodger": box.seat, "seed": box.seed, "hits": [list(h) for h in box.hits]}
                                                      for box in self.boxes.values()])
            self._boxes_over()
        else:
            self.deadline, self.ready = self.clock() + READ_WAIT, set()
            self._both("resolve", lines=[], bars=[s for s in self.bars if s not in self.accuracy and self.phase == "lines"],
                       hits=[], built=[], did={})

    def _quiet(self, fighter, now):
        if fighter.player is None:
            return True
        box: Any = self.boxes.get(fighter.seat) if self.phase == "attack" and self.paused is None else None
        if box is not None and not box.done and not box.still and now - max(box.keys_at, fighter.player.seen) > serious.QUIET_KEYS:
            return True
        return now - fighter.player.seen > serious.QUIET

    # --- The clocks ---

    def _dodging(self):
        return self.phase == "attack"

    def tick(self):
        now = self.clock()
        if self.phase == "over":
            return
        for fighter in self.fighters.values():
            if self.phase == "over":
                return
            if fighter.away is None and self._quiet(fighter, now):
                self._gone(fighter)
            elif fighter.away is not None and fighter.player is not None and not fighter.returning and now - fighter.player.seen < 1.0:
                fighter.away = None   # (it was only quiet)
                self._tell_others(fighter, "back", name=fighter.name)
                self._maybe_go_on(fighter)
            if self.phase in ("verdict", "over") or self.side(fighter).out:
                continue
            if fighter.away is not None and now - fighter.away > serious.RETURN_TIME:
                self._out(fighter)
        if self.paused is not None or self.phase == "over":
            return
        if self.phase == "attack":
            for box in [b for b in self.boxes.values() if b.still and not b.done]:
                self._dodge_in(box, [[int((now - box.began) / STEP) - box.steps, 0, 0, 0]])
                if not self._dodging():
                    return
        if now < self.deadline:
            return
        if self.phase == "opening":
            self._turn()
        elif self.phase == "choose":
            for seat in self.duel.order:
                self.plans.setdefault(seat, ["defend"])
            self._resolve()
        elif self.phase == "attack":   # (the rest of them, standing still)
            for box in [b for b in self.boxes.values() if not b.done]:
                box.began -= box.wave.duration + 1
                self._dodge_in(box, [[int(box.wave.duration / STEP) + 2, 0, 0, 0]])
                if not self._dodging():
                    return
        elif self.phase in ("lines", "charge"):
            self._go_on()
        elif self.phase == "verdict":
            self._decided()
