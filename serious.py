"""Serious fights between players (step 20.5a), run by the server: something is at stake, the HP
lost stays lost, and how it went is remembered. (Friendly battles are duel.py and battlerelay.py.)
(20.5b) Two players, or two sides of up to three: whoever is in a party fights with everyone of it who's in the
room, and companions take the places left. Those are run by partyfight.py; everything around them is here.

    fights = SeriousFights(server, data_dir)
    fights.on_message(player, m)    # {"t": "fight", "do": ...} from a game
    fights.entered(player)          # they're in the world: their fight may be waiting for them
    fights.leaving(player, game)    # they changed rooms, or left the game
    fights.tick()                   # every server tick: clocks that ran out
    fights.stopping()               # the server closes: everybody gets back what they staked

(20.5c) In marked rooms players can attack each other without asking (attacks.py); whoever was attacked can run.
Everyone else in a room can watch a fight there ("watch": Z on somebody in it).

Who may: the rules' "serious" (serverrules.py) is "agree" (the default: both have to say yes) or "off";
battles between players have to be on, and the room has to have them ("serious" in the room's battles,
areas.py). Everyone can turn requests off in their own settings.

How one goes:
    1. Somebody asks (Z on them, the Players screen, or /fight Name) and the other says yes.
    2. The stakes, a table like a trade's: one item from each side, both shown, and one amount of money
       that both put in. Any change takes back both confirms. Nothing at stake is fine too.
    3. Both have confirmed: "hold". Each game takes its stake out of the bag and sends its character as
       it is then. From here on the stakes are the server's: they're in fights.json until the fight is
       over, so even a crash can't lose them (they're given back when the server starts again).
    4. The fight (Fight below). The rules are duelrules.SeriousDuel. The games only show it: they say
       what was picked, how the timing bar was hit and which keys were pressed while dodging. The server
       plays the same attack (the same seed) with those keys, and decides what hit.
       (20.5b) Players' own attacks are fitted to the rules on the side first (ownattacks.Soon): heavy ones take seconds.
    5. At 0 HP, or giving up, the winner chooses. Spared: the other stays where they are with a little
       HP, and keeps their stake. Finished: they wake up where they last saved, and the winner has their
       stake. When both SPARE in the same turn it's a draw: the stakes go back, HP lost stays lost.

Leaving in the middle (or losing the connection) stops the clock: RETURN_TIME seconds to come back,
then it's a loss. The attack that was going on starts again. Nobody can use that to get out of one.

What's kept, in the server's data folder:
    fights.json    the stakes of the fights going on
    records.json   each character's record: won, lost, drawn, spared, finished (what they did as the
                   winner), gave_up, and (20.5c) ran; and who gave whom EXP today

(20.5b) Between two sides: everyone in them is asked, and all have to say yes. A side stakes one item, whoever's
it is, and one amount of money, shared by its players. Anybody can say no to companions at the stakes. What happens
to a loser's stake is what happens to them: only somebody who's finished loses their share, and the item if it was
theirs. The winners split the money; the item goes to whoever staked their side's, or its leader. Every player in it
needs "party_fights" (versions.py); without that, two players alone fight one on one, without companions.

Messages from games ({"t": "fight", "do": ...}):
    ask {to} / answer {request, yes, why}      as for trades (why: "nobody" or "busy")
    stake {item, money}      your item (an id, or None) and the money both put in
    confirm {on} / cancel
    crew {on}                (20.5b) with companions, or without
    held {table, ok, why, me, state, spot}     the answer to "hold": the character as it is now, and
                                               where they last saved: [room, x, y, facing]
    tell {data}              in the fight: {"k": "here" | "plan" | "bar" | "ready" | "keys" | "verdict"}
To games:
    sent {name} / refused {why} / declined {name, why} / gone {why} / asked {request, from} / dropped
                             (20.5b: asked's "sides": [[names], [names]] with "mate": whether you're on the asker's)
    waiting {names}          (20.5b) who hasn't answered yet
    open {table, with} / update {table, you, them, money, you_ok, them_ok, wait, holding} / note {text}
                             (20.5b: update's "party": {"mine", "theirs": [[name, confirmed], ...], "by": [who offered yours,
                             theirs], "share", "crew": [names, names], "crew_no": [who said no to them]})
    hold {table, give, get} / release {table} / closed {table, why}
    begin {fight, seat, with, you, them, stakes, state, resume}      seat: 1 or 2, their id in the fight
    data {data}              the same as a friendly battle's leader sends (duel.py), and "paused",
                             "verdict" (the winner picks) and "graze"
    over {how, winner, spared, changes, home, got, lost}     changes: duelrules.settle()
                             (20.5b: "party": true with "won", "out", "you", "spared", "finished", "got", "lost";
                             20.5c: "watch": true with "text", for who was watching or on their way into it)
    unwatch                  (20.5c) they can't watch any more
"""
import copy
import json
import math
import time
from typing import Any

import soulstates
import versions
from areas import NO_BATTLES
from bullets import STEP, Wave
from chat import Command
from duelrules import LITTLE, SeriousDuel, fight_exp, settle, side_from, usable_attacks
from gamestate import GameState
from ownattacks import MAX_OWN, OWN, Limits, Soon, fit_me, unpack
from partyduel import PartyDuel, companion_side, player_side   # (20.5b)
from saves import progress_from_dict, read_json, write_json_atomic
from trades import ASK_AGAIN, CONFIRM_WAIT, MAX_MONEY, REQUEST_TIME, SWAP_WAIT

MAX_ME = 64 * 1024        # a character's attacks and all (battlerelay.py's too)
MAX_SIDE = 3              # (20.5b) players and companions on one side
RETURN_TIME = 60.0        # seconds to come back
MAX_BREAKS = 5            # times one player's connection can go in a fight; after that it's a loss
QUIET = 9.0               # seconds without a word (a ping is answered every 5): their connection is gone
QUIET_KEYS = 3.0          # ...while dodging, when keys come all the time
OPEN_WAIT = 12.0          # seconds both games have to put the fight on the screen
READ_WAIT = 30.0          # seconds to read what happened and hit the timing bar
VERDICT_TIME = 30.0       # seconds the winner has to choose (then it's SPARE)
SLACK = 4.0               # seconds an attack may take longer than it is
AHEAD = 60                # steps of an attack a game may be ahead of the clock
MAX_RUNS = 240            # runs of keys in one message
MAX_WATCHERS = 12         # (20.5c) of one fight
BLANK = {"won": 0, "lost": 0, "drawn": 0, "spared": 0, "finished": 0, "gave_up": 0}


class Ask:
    """Somebody asked for a fight; everyone else in it has to say yes. sides: ([Player], [Player]), the asker's first."""

    def __init__(self, asker, sides, now):
        self.asker, self.sides, self.at = asker, sides, now
        self.waiting = [p for side in sides for p in side if p is not asker]

    @property
    def everyone(self):
        return self.sides[0] + self.sides[1]


class Table:
    """Two sides agreeing on what's at stake. teams: ([Player], [Player]); crews: their companions, ([(Player, id)], [...])."""
    attack = False               # (20.5c) True: nothing to agree on, somebody attacks (attacks.Attack),
    fight: Any = None            # ...or joins this one (attacks.Help)
    leads: Any = ()              # (an attack's: without these there's no fight)

    def __init__(self, table_id, teams, crews=((), ())):
        self.id = table_id
        self.teams = teams
        self.sides = teams[0] + teams[1]     # everyone
        self.crews = crews
        self.no_crew = []        # those who said no to companions
        self.items: Any = [None, None]       # each side's: (whose it is, the item)
        self.money = 0
        self.confirmed = set()
        self.wait_until = 0.0
        self.holding = False
        self.started = 0.0
        self.held = {}           # player -> (me, state, spot) as their game sent it
        self.preparing: Any = None           # ownattacks.Soon, once every game has answered

    @property
    def big(self):
        """More than two in it (without companions, if somebody doesn't want them)."""
        return len(self.sides) > 2 or bool(self.crew)

    @property
    def crew(self):
        return [] if self.no_crew else list(self.crews[0]) + list(self.crews[1])

    def team(self, player):
        return 0 if player in self.teams[0] else 1

    def others(self, player):
        return self.teams[1 - self.team(player)]

    def share(self, player):
        """Their part of the money: evenly, and what's left over for the first ones."""
        team = self.teams[self.team(player)]
        each, over = divmod(self.money, len(team))
        return each + (1 if team.index(player) < over else 0)

    def item(self, player):
        """The item they've staked, if their side's is theirs."""
        offer = self.items[self.team(player)]
        return offer[1] if offer is not None and offer[0] is player else None

    def stake(self, player):
        item = self.item(player)
        return {"items": [[item, 1]] if item else [], "money": self.share(player)}

    def prize(self, player):
        """The most they could win: what their bag has to have room for."""
        offer = self.items[1 - self.team(player)]
        mine = self.items[self.team(player)]
        takes = mine[0] if mine is not None else self.teams[self.team(player)][0]
        return {"items": [[offer[1], 1]] if offer is not None and player is takes else [], "money": self.money}


class Fighter:
    """One side of a fight. `player` is None while they're gone."""

    def __init__(self, seat, player, me, state, stake, own):
        self.seat, self.player = seat, player
        self.player_id, self.character = player.player_id, dict(player.character)
        self.name = player.name
        self.me, self.state, self.stake, self.own = me, state, stake, own
        self.home = None         # where they last saved before the fight: {"room", "x", "y", "facing"}
        self.away = None         # since when they've been gone (or quiet)
        self.breaks = 0
        self.returning = False   # back, but their game hasn't shown the fight yet
        self.team = seat         # (20.5b) which side they're on, and their companions in it: [(seat, id)]
        self.crew: list = []
        self.released = False    # (20.5c) they ran: the fight goes on without them
        self.new = False         # ...they've joined it, and their game hasn't shown it yet

    @property
    def key(self):
        return self.player_id, self.character["id"]


class Fight:
    """One fight, as the server runs it. `outside`: the SeriousFights it belongs to."""

    def __init__(self, outside, fight_id, fighters, duel, patterns, choose_time=30, states=True, clock=time.monotonic):
        self.outside, self.id = outside, fight_id
        self.fighters = {f.seat: f for f in fighters}
        self.duel, self.patterns = duel, patterns
        self.choose_time, self.states, self.clock = choose_time, states, clock
        self.phase = "opening"
        self.deadline = clock() + OPEN_WAIT
        self.here = set()
        self.plans, self.ready, self.accuracy, self.bars, self.queue = {}, set(), {}, [], []
        self.started = False     # the first turn has begun
        self.attack: Any = None  # {"n", "attacker", "pattern", "strength"} of the attack going on
        self.count = 0           # attacks so far: a game's keys say which one they're for
        self.wave: Any = None
        self.steps = 0
        self.began = self.keys_at = 0.0
        self.paused = None       # when it stopped, while somebody's gone
        self.ending: Any = None
        self.raid = False        # (20.5c) an attack in a marked room (attacks.py), and whether others can still join it
        self.open = False
        self.watchers: list = []   # the players who watch

    def other(self, seat):
        return self.fighters[2 if seat == 1 else 1]

    # --- Talking to the games ---

    def _send(self, fighter, kind, **fields):
        if fighter.player is not None:
            data = dict({"k": kind, "state": self.duel.snapshot_for(fighter.seat)}, **fields)
            fighter.player.conn.send({"t": "fight", "do": "data", "data": data})

    def _both(self, kind, **fields):
        for fighter in self.fighters.values():
            self._send(fighter, kind, **fields)
        self._show(kind, **fields)

    def heads(self, team):
        """(20.5c) How many are on a side."""
        return sum(f.team == team for f in self.fighters.values())

    def everyone(self):
        """(20.5c) The players in it, without those who ran away."""
        return [f for f in self.fighters.values() if not f.released]

    # --- (20.5c) For those who watch ---

    def _show(self, kind, **fields):
        """What goes on, to whoever watches. They have the screen for two sides, so one on one is told as that."""
        if self.watchers:
            data = dict({"k": kind, "state": self.watched_state()}, **self.as_sides(kind, fields))
            for player in self.watchers:
                player.conn.send({"t": "fight", "do": "data", "data": data})

    def _show_soul(self, seat, soul):
        for player in self.watchers:
            player.conn.send({"t": "fight", "do": "data", "shared": True, "data": dict(soul, k="soul", seat=seat)})

    def watched_state(self):
        state = self.duel.snapshot()
        return dict(state, sides=[dict(side, team=side["pid"], owner=side["pid"]) for side in state["sides"]],
                    tp=[side["tp"] for side in state["sides"]])

    def as_sides(self, kind, fields):
        """A message of one on one as a fight between two sides would say it."""
        if kind == "attack":
            dodger, attacker = self.other(fields["attacker"]).seat, fields["attacker"]
            return {"a": fields["a"], "boxes": [{"dodger": dodger, "seed": fields["seed"],
                                                "hits": [[attacker, fields["pattern"], fields["strength"], dodger]]}]}
        out = {k: v for k, v in fields.items() if k not in ("ids", "pid", "built")}
        if "ids" in fields:
            out["seats"] = fields["ids"]
        if "pid" in fields:
            out.update(seat=fields["pid"], by=self.other(fields["pid"]).seat)
        if "built" in fields:
            out["built"] = [[seat, self.other(seat).seat] for seat in fields["built"]]
        if kind == "verdict" and fields.get("winner") is not None:
            out.update(losers=[self.other(fields["winner"]).seat], pickers=[fields["winner"]])
        return out

    def who(self):
        return [{"seat": f.seat, "team": f.seat, "name": f.name, "owner": f.seat, "id": f.player.id if f.player is not None else None}
                for f in self.fighters.values()]

    def watch(self, player, team, coming=False):
        """Put it on somebody's screen who isn't in it. team: the side they see on the left; coming: they'll be on it soon."""
        if player not in self.watchers:
            self.watchers.append(player)
        stakes = [together([f.stake for f in self.everyone() if f.team == t]) for t in (team, 3 - team)]
        player.conn.send({
            "t": "fight", "do": "begin", "party": True, "watch": True, "fight": self.id, "seat": None, "team": team, "resume": False,
            "who": self.who(), "own": {str(f.seat): f.me.get("own") or {} for f in self.fighters.values()}, "stakes": stakes,
            "mode": "leader", "state": self.watched_state(), **({"coming": True} if coming else {})})
        now = self._now_showing()
        if now is not None:
            data = dict({"state": self.watched_state()}, **now)
            player.conn.send({"t": "fight", "do": "data", "data": data})

    def _now_showing(self) -> Any:
        """What somebody who starts watching has missed, if it still goes on."""
        left = max(1.0, round(self.deadline - self.clock(), 1))
        if self.paused is None and self.phase == "choose":
            return {"k": "choose", "seats": [seat for seat in self.duel.order if seat not in self.plans], "left": left, "rose": []}
        if self.phase == "verdict":
            fields = {"how": self.ending[0], "winner": self.ending[1], "lines": [], "left": left}
            return dict({"k": "verdict"}, **self.as_sides("verdict", fields))
        return None

    def begin(self, fighter, resume=False):
        """Put the fight on their screen."""
        other = self.other(fighter.seat)
        fighter.player.conn.send({
            "t": "fight", "do": "begin", "fight": self.id, "seat": fighter.seat, "resume": resume,
            "with": {"seat": other.seat, "id": other.player.id if other.player is not None else None, "name": other.name},
            "you": _shown(fighter.me), "them": _shown(other.me), "stakes": [fighter.stake, other.stake],
            "state": self.duel.snapshot_for(fighter.seat)})

    # --- A game's part ---

    def told(self, fighter, data):
        kind = data.get("k")
        if kind == "here":
            self._here(fighter)
            return
        if self.paused is not None or self.phase == "over":
            return
        if kind == "plan" and self.phase == "choose":
            if isinstance(data.get("plan"), list) and len(data["plan"]) <= 3:
                self.plans[fighter.seat] = data["plan"]
            else:
                self.plans.pop(fighter.seat, None)
            self._picked()
        elif kind in ("bar", "ready") and self.phase in ("lines", "charge"):
            if kind == "bar" and fighter.seat in self.bars and fighter.seat not in self.accuracy:
                self.accuracy[fighter.seat] = accuracy(data.get("accuracy"))
            self.ready.add(fighter.seat)
            if len(self.ready) == 2:
                self._go_on()
        elif kind == "keys" and self.phase == "attack" and fighter.seat != self.attack["attacker"]:
            if data.get("a") == self.attack["n"]:
                self.keys_at = self.clock()
                self._dodge(data.get("runs"))
        elif kind == "verdict" and self.phase == "verdict" and fighter.seat == self.ending[1]:
            self._decided(data.get("spare") is not False)

    def _here(self, fighter):
        self.here.add(fighter.seat)
        if fighter.returning:
            fighter.returning = False
            fighter.away = None
            self._maybe_go_on()
        elif self.phase == "opening" and len(self.here) == 2 and self.paused is None:
            self._turn()

    # --- A turn ---

    def _turn(self):
        if self.started:
            self.duel.new_turn()
        self.started = True
        self._choose()

    def _choose(self):
        self.phase, self.plans = "choose", {}
        self.deadline = self.clock() + self.choose_time
        self._both("choose", ids=[1, 2], left=self.choose_time)

    def _picked(self):
        waiting = [seat for seat in self.duel.order if seat not in self.plans]
        if waiting:
            self._both("waiting", ids=waiting, left=max(0.0, round(self.deadline - self.clock(), 1)))
        else:
            self._resolve()

    def _resolve(self):
        lines, attackers, ending = self.duel.resolve(self.plans)
        if ending:
            self._end(ending, lines)
            return
        self.queue = attackers
        self.ready, self.accuracy = set(), {}
        self.bars = [seat for seat, _pattern in attackers]
        self.phase, self.deadline = "lines", self.clock() + READ_WAIT
        self._both("resolve", lines=lines, bars=self.bars, hits=[list(hit) for hit in self.duel.hits],
                   built=list(self.duel.built_shown))

    def _go_on(self):
        """Everyone has read it (or had the time): the next attack, or a new turn."""
        if self.phase == "charge":
            self._turn_over()
            return
        if self.queue:
            seat, pattern = self.queue.pop(0)
            self._start_attack(seat, pattern, self.duel.strength_of(seat, self.accuracy.get(seat)))
            return
        lines, hits = self.duel.release_charges()
        if lines:
            self.phase, self.ready = "charge", set()
            self.deadline = self.clock() + READ_WAIT
            self._both("charge", lines=lines, hits=[list(hit) for hit in hits])
            return
        self._turn_over()

    def _turn_over(self):
        ending = self.duel.ending()
        if ending:
            self._end(ending, [])
        else:
            self._turn()

    # --- An attack ---

    def _pattern(self, seat, pattern_id):
        if isinstance(pattern_id, str) and pattern_id.startswith(OWN):
            pattern = self.fighters[seat].own.get(pattern_id)
        else:
            pattern = self.patterns.get(pattern_id)
        return pattern if pattern is not None else self.patterns.get("rain")

    def _start_attack(self, seat, pattern_id, strength):
        self.count += 1
        seed = self.duel.rng.randrange(1 << 30)
        self.attack = {"n": self.count, "attacker": seat, "pattern": pattern_id, "strength": strength}
        pattern = self._pattern(seat, pattern_id)
        self.phase = "attack"
        self.steps = 0
        self.wave = Wave([(pattern, strength, None)], seed=seed, states=self.states) if pattern is not None else None
        self.began = self.keys_at = self.clock()
        if self.wave is None:
            self._attack_over()
            return
        dodger = self.duel.sides[self.other(seat).seat]
        self.wave.soul.quick, self.wave.soul.size = dodger.soul_speed, dodger.soul_size
        self.deadline = self.clock() + self.wave.duration + SLACK
        self._both("attack", a=self.count, attacker=seat, pattern=pattern_id, strength=strength, seed=seed)

    def _dodge(self, runs):
        """The keys their game played the attack with: [[steps, dx, dy, fire], ...]. Played here too."""
        seat = self.other(self.attack["attacker"]).seat
        most = int((self.clock() - self.began) / STEP) + AHEAD
        grazed = 0
        for run in (runs if isinstance(runs, list) else [])[:MAX_RUNS]:
            if not (isinstance(run, list) and len(run) == 4 and all(type(v) is int for v in run) and run[0] > 0):
                continue
            move = (max(-1, min(1, run[1])), max(-1, min(1, run[2])))
            for _step in range(min(run[0], most - self.steps)):
                if self.wave.done:
                    break
                self.steps += 1
                hits, grazes = self.wave.run_to(self.wave.time + STEP, move, run[3] == 1)
                if grazes:
                    self.duel.graze(seat, grazes)
                    grazed += grazes
                for _hit in hits:
                    self._was_hit(seat)
                    if self.duel.ending():
                        self._end(self.duel.ending(), [])
                        return
        if grazed:
            self._both("graze")
        soul = self.wave.soul
        watcher = self.other(seat)
        if watcher.player is not None:
            side = self.duel.sides[seat]
            watcher.player.conn.send({"t": "fight", "do": "data", "shared": True, "data": {
                "k": "soul", "x": round(soul.x, 1), "y": round(soul.y, 1), "c": soulstates.clean(side.soul),
                **({"f": 1} if side.kind == "monster" else {})}})
        self._show_soul(seat, {"x": round(soul.x, 1), "y": round(soul.y, 1), "c": soulstates.clean(self.duel.sides[seat].soul),
                               "f": 1 if self.duel.sides[seat].kind == "monster" else 0})
        if self.wave.done:
            self._attack_over()

    def _was_hit(self, seat):
        shields = (self.duel.sides[seat].buffs or {}).get("shield", 0)
        damage = self.duel.hit(seat)
        if (self.duel.sides[seat].buffs or {}).get("shield", 0) < shields:
            self._both("shield", pid=seat)
        elif self.duel.parried is None:
            self._both("hurt", pid=seat, damage=damage)
        else:
            back, damage = self.duel.parried
            self._both("parry", pid=back, damage=damage)

    def _attack_over(self):
        self.duel.attack_over(self.attack["attacker"])
        self.wave = None
        self.attack = None
        self.phase = "lines"
        self._go_on()

    # --- The end ---

    def _end(self, ending, lines):
        """ending: ("won" / "gave_up" / "left", winner) or ("draw", None)."""
        self.wave = self.attack = None
        self.paused = None
        self.ending = ending
        if ending[0] == "draw":
            self.phase = "over"
            self._both("verdict", how="draw", winner=None, lines=lines, left=0)
            self.outside.over(self, "draw", None, None)
            return
        self.phase = "verdict"
        self.deadline = self.clock() + VERDICT_TIME
        self._both("verdict", how=ending[0], winner=ending[1], lines=lines, left=VERDICT_TIME)

    def _decided(self, spare):
        how, winner = self.ending
        self.phase = "over"
        self.outside.over(self, how, winner, spare)

    # --- Somebody's gone ---

    def left(self, player):
        """Their game is off the server."""
        for fighter in self.fighters.values():
            if fighter.player is player:
                fighter.player = None
                fighter.returning = False
                self._gone(fighter)

    def back(self, player):
        """They're on again (the same player with the same character)."""
        fighter: Any = next((f for f in self.everyone() if f.key == (player.player_id, player.character["id"])), None)
        if fighter is None or self.phase == "over":
            return False
        fighter.player = player
        fighter.returning = True
        self.begin(fighter, resume=True)
        return True

    def _gone(self, fighter):
        if fighter.away is None:
            fighter.away = self.clock()
            fighter.breaks += 1
        if self.phase in ("verdict", "over"):   # (nothing to wait for: the winner's clock runs on)
            return
        if self.paused is None:
            self.paused = self.clock()
        if fighter.breaks > MAX_BREAKS:
            self._end(("left", self.other(fighter.seat).seat), [])
            return
        other = self.other(fighter.seat)
        left = max(0.0, round(RETURN_TIME - (self.clock() - fighter.away), 1))
        self._send(other, "paused", name=fighter.name, left=left)
        self._show("paused", name=fighter.name, left=left)

    def _maybe_go_on(self):
        """Back from a pause once nobody's missing: from where it was, with whole clocks."""
        if self.phase == "verdict":
            for fighter in self.fighters.values():
                self._send(fighter, "verdict", how=self.ending[0], winner=self.ending[1], lines=[],
                           left=max(1.0, round(self.deadline - self.clock(), 1)))
            return
        if self.paused is None or any(f.away is not None for f in self.fighters.values()):
            return
        self.paused = None
        if self.phase == "opening":
            self._turn()
        elif self.phase == "choose":
            self._choose()
        elif self.phase == "attack":   # (the same attack, from its start)
            attack = self.attack
            self._start_attack(attack["attacker"], attack["pattern"], attack["strength"])
        else:   # (the bars that weren't hit yet)
            self.deadline = self.clock() + READ_WAIT
            self.ready = set()
            self._both("resolve", lines=[], bars=[s for s in self.bars if s not in self.accuracy and self.phase == "lines"
                                                  and any(s == seat for seat, _p in self.queue)], hits=[], built=[])

    def _quiet(self, fighter, now):
        """Whether their connection seems to be gone (the server may only find out later)."""
        if fighter.player is None:
            return True
        dodging = self.phase == "attack" and fighter.seat != self.attack["attacker"] and self.paused is None
        if dodging and now - max(self.keys_at, fighter.player.seen) > QUIET_KEYS:
            return True
        return now - fighter.player.seen > QUIET

    def tick(self):
        now = self.clock()
        if self.phase == "over":
            return
        for fighter in self.fighters.values():
            if fighter.away is None and self._quiet(fighter, now):
                self._gone(fighter)
            elif fighter.away is not None and fighter.player is not None and not fighter.returning \
                    and now - fighter.player.seen < 1.0:   # (it was only quiet)
                fighter.away = None
                self._maybe_go_on()
            if self.phase in ("verdict", "over"):
                break
            if fighter.away is not None and now - fighter.away > RETURN_TIME:
                self._end(("left", self.other(fighter.seat).seat), [])
                break
        if self.paused is not None or now < self.deadline or self.phase == "over":
            return
        if self.phase == "opening":
            self._turn()
        elif self.phase == "choose":
            for seat in self.duel.order:
                self.plans.setdefault(seat, ["defend"])
            self._resolve()
        elif self.phase == "attack":   # (the rest of it, standing still)
            self.began -= self.wave.duration + 1
            self._dodge([[int(self.wave.duration / STEP) + 2, 0, 0, 0]])
        elif self.phase in ("lines", "charge"):
            self._go_on()
        elif self.phase == "verdict":
            self._decided(True)


class SeriousFights:
    def __init__(self, server, data_dir, clock=time.monotonic):
        self.server, self.clock = server, clock
        self.stakes_path, self.records_path = data_dir / "fights.json", data_dir / "records.json"
        self.requests: Any = {}   # request id -> (asker, asked, when)
        self.declined: Any = {}   # (asker's player id, asked's) -> when they were turned down
        self.tables: Any = {}
        self.fights: Any = {}
        self.next_id = 1
        raw = _read(self.records_path)
        raw = raw if isinstance(raw, dict) else {}
        self.records = {k: _record(v) for k, v in (raw.get("characters") or {}).items() if isinstance(v, dict)} \
            if isinstance(raw.get("characters"), dict) else {}
        self.today: Any = raw.get("exp") if isinstance(raw.get("exp"), dict) else {}   # {"day": ..., "pairs": [[winner, loser]]}
        server.chat.add(Command("fight", self._fight_command, "/fight Name",
                                "ask someone in the room for a serious fight", talk=False))
        server.chat.add(Command("record", self._record_command, "/record Name",
                                "how someone's serious fights went (or, without a name, your own)", talk=False))
        self._recover()
        self.watching: Any = {}   # (20.5c) player -> the fight they watch
        from attacks import Attacks   # (here: it needs this one's Fight and Table)
        self.attacks = Attacks(self)

    # --- Who may ---

    @property
    def rules(self):
        return self.server.rules

    def why_not(self, room):
        """Why there can't be a serious fight in this room now, or None."""
        rules = self.rules
        if not rules.pvp or rules.battles == "off":
            return "Battles between players are off on this server."
        if rules.serious == "off":
            return "Serious fights are off on this server."
        if room is None or "serious" in self.server.atlas().no_battles.get(room, ()):
            return NO_BATTLES["serious"]
        return None

    def _why(self, asker, target):
        """...between these two, said to the one asking."""
        busy = self.server.trades.is_busy
        why = self.why_not(asker.room) or self.server.mod.mute_note(asker)
        if why is None and target is asker:
            why = "Nobody can fight themselves."
        if why is None and not versions.has(target.version, "serious"):
            why = (f"{target.name}'s game doesn't have serious fights: they need "
                   f"{versions.shown(versions.FEATURES['serious'])} or newer.")
        if why is None and not target.agreed:
            why = f"{target.name} hasn't agreed to the rules yet."
        why = why or busy(asker, you=True) or busy(target)
        if why is None and target.room != asker.room:
            why = f"{target.name} has to be in the same room."
        return why

    def player_of(self, pid) -> Any:
        return next((p for p in self.server.players.values() if p.id == pid and p.status == "joined"), None)

    def new_id(self):
        self.next_id += 1
        return self.next_id - 1

    @staticmethod
    def say(player, action, **fields):
        if player.status == "joined":
            player.conn.send(dict({"t": "fight", "do": action}, **fields))

    # --- Asking ---

    def _fight_command(self, player, rest, _face):
        if not rest:
            return self.server.chat.reply(player, "Type /fight and the name of someone in the room.")
        target, _left = self.server.chat.named(player, rest, self.server.chat.in_room(player))
        if target is None:
            return self.server.chat.reply(player, "No one in this room goes by that name.")
        if not versions.has(player.version, "serious"):
            return self.server.chat.reply(player, "Your version of the game doesn't have serious fights.")
        self._ask(player, target)
        return None

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None:
            handler(player, message)

    def _on_attack(self, player, message):   # (20.5c)
        self.attacks.on_attack(player, message)

    def _on_join(self, player, message):
        self.attacks.on_join(player, message)

    # --- (20.5c) Watching ---

    def _on_watch(self, player, message):
        target: Any = self.player_of(message.get("to"))
        fight: Any = getattr(target, "serious", None)
        if not isinstance(fight, Fight) or fight.phase == "over" or target.room != player.room:
            why = "They aren't in a fight here."
        elif not versions.has(player.version, "marked_rooms"):
            why = "Your version of the game can't watch fights."
        elif len(fight.watchers) >= MAX_WATCHERS and player not in fight.watchers:
            why = "There are too many watching it already."
        else:
            why = self.server.trades.is_busy(player, you=True)
        if why is not None:
            self.say(player, "refused", why=why)
            return
        self.unwatch(player)
        self.watching[player] = fight
        fight.watch(player, next(f.team for f in fight.everyone() if f.player is target))

    def _on_unwatch(self, player, _message):
        self.unwatch(player)

    def unwatch(self, player, tell=False):
        fight = self.watching.pop(player, None)
        if fight is not None and player in fight.watchers:
            fight.watchers.remove(player)
            if tell:
                self.say(player, "unwatch")

    def _end_watch(self, fight, text):
        for player in list(fight.watchers):
            self.unwatch(player)
            self.say(player, "over", party=True, watch=True, fight=fight.id, text=text)

    def status(self, player):
        """For their name tag: {"fight": "help"} while others can join their side, {"fight": "on"} in any other fight."""
        fight = player.serious
        if not isinstance(fight, Fight):
            return {}
        team = next((f.team for f in fight.everyone() if f.player is player), None)
        return {"fight": "help" if team is not None and self.attacks.smaller(fight) == team else "on"}

    def drop_asks(self, player):
        """They're in a fight now: what they asked, or were asked, is off."""
        for key, ask in list(self.requests.items()):
            if player in ask.everyone:
                del self.requests[key]
                for p in ask.everyone:
                    if p is not ask.asker:
                        self.say(p, "dropped", request=key)
                    if p is not player:
                        self.say(p, "gone", why=f"{player.name} is in a fight now.")

    def _on_ask(self, player, message):
        target = self.player_of(message.get("to"))
        if target is None:
            self.say(player, "refused", why="They've left.")
            return
        self._ask(player, target)

    # (20.5b) Who'd be in it

    def _side_of(self, player, against):
        """Everyone who fights with a player: their party's members in this room, its leader first. (Two of one party
        fight each other alone.)"""
        party = self.server.parties.of.get(player)
        if party is None or against in party.members:
            return [player]
        here = [p for p in party.members if p.room == player.room and p.status == "joined"]
        return sorted(here, key=lambda p: p is not party.leader)

    def crew_of(self, side):
        """[(Player, companion's id)] who come along with a side, in the places its players leave."""
        party, crews = self.server.parties.of.get(side[0]), self.server.companions.crews
        if not (self.rules.companions and self.rules.serious_crew):
            return []
        if party is not None:
            along = [(p, cid) for p, cid in self.server.parties.slots(party) if p in side]
        else:
            along = [(side[0], c["id"]) for c in crews.get(side[0], ()) if not c["reserve"]]
        return along[:MAX_SIDE - len(side)]

    def _why_all(self, asker, sides):
        """Why the fight can't be between these, said to the one asking, or None."""
        target = sides[1][0]
        why = None if asker.status == "joined" else f"{asker.name} has left."
        for p in sides[0] + sides[1]:
            why = why or (None if p is asker else self._why(asker, p))
        if why is None and len(sides[0] + sides[1]) > 2:
            old: Any = next((p for p in sides[0] + sides[1] if not versions.has(p.version, "party_fights")), None)
            if old is not None:
                needs = versions.shown(versions.FEATURES["party_fights"])
                why = f"{old.name}'s game doesn't have fights between parties: they need {needs} or newer."
        if why is None and any(p.room != target.room for p in sides[0] + sides[1]):
            why = "Everyone has to be in the same room."
        return why

    def _ask(self, player, target):
        sides = self._side_of(player, target), self._side_of(target, player)
        why = self._why(player, target) or self._why_all(player, sides)
        if why is None and any(ask.asker is player for ask in self.requests.values()):
            why = "There's a request waiting for an answer already."
        if why is None:
            busy = next((p for p in sides[0] + sides[1] if any(p in ask.everyone for ask in self.requests.values())), None)
            if busy is not None:
                why = f"{busy.name} is answering someone else. Try again soon."
        at: Any = self.declined.get((player.player_id, target.player_id))
        if why is None and at is not None and self.clock() - at < ASK_AGAIN:
            why = f"Wait a little before asking {target.name} again."
        if why is not None:
            self.say(player, "refused", why=why)
            return
        request = self.new_id()
        ask = self.requests[request] = Ask(player, sides, self.clock())
        names = {"sides": [[p.name for p in side] for side in sides]} if len(ask.everyone) > 2 else {}
        for p in list(ask.waiting):
            self.say(p, "asked", request=request, **{"from": {"id": player.id, "name": player.name}},
                      **(dict(names, mate=p in sides[0]) if names else {}))
        self.say(player, "sent", name=" and ".join(p.name for p in sides[1]))

    def _on_answer(self, player, message):
        key: Any = message.get("request")
        ask: Any = self.requests.get(key) if type(key) is int else None
        if ask is None or player not in ask.waiting:
            return
        if message.get("yes") is not True:
            del self.requests[key]
            if player in ask.sides[1]:
                self.declined[(ask.asker.player_id, ask.sides[1][0].player_id)] = self.clock()
                self.declined[(ask.asker.player_id, player.player_id)] = self.clock()
            why = message.get("why")
            self.say(ask.asker, "declined", name=player.name, why=why if why in ("nobody", "busy") else "")
            for p in ask.everyone:
                if p is not player and p is not ask.asker:
                    self.say(p, "dropped", request=key)
                    self.say(p, "gone", why=f"{player.name} said no, so there's no fight.")
            return
        ask.waiting.remove(player)
        if ask.waiting:
            for p in ask.everyone:
                if p not in ask.waiting:
                    self.say(p, "waiting", names=[w.name for w in ask.waiting])
            return
        del self.requests[key]
        why = self._why_all(ask.asker, ask.sides)
        if why is not None:
            for p in ask.everyone:
                self.say(p, "refused", why=why)
            return
        self._open(ask.sides)

    def _open(self, sides):
        fits = all(versions.has(p.version, "party_fights") for p in sides[0] + sides[1])
        table = Table(self.new_id(), sides, (self.crew_of(sides[0]), self.crew_of(sides[1])) if fits else ((), ()))
        self.tables[table.id] = table
        for p in table.sides:
            p.serious = table
            others = table.others(p)
            self.say(p, "open", table=table.id, **{"with": {"id": others[0].id, "name": " and ".join(o.name for o in others)}})
            self.server.send_status(p)
        self._send_table(table)

    # --- The stakes ---

    def _check(self, message):
        """(item, money) as a game asked for them, or why not, as text."""
        item, money = message.get("item"), message.get("money", 0)
        if not (type(money) is int and 0 <= money <= MAX_MONEY):
            return "That isn't an amount of money."
        if money and self.rules.stat("money").off:
            return "Money isn't used on this server."
        if item is None:
            return None, money
        book = self.server.world.items()
        if not isinstance(item, str) or item not in book:
            return "That isn't one of this world's items."
        if book.get(item).type == "key":
            return f"{book.get(item).name} is a key item: it can't be at stake."
        if self.rules.items_mode == "only" and item not in self.rules.allowed_items:
            return f"{book.get(item).name} isn't allowed on this server."
        return item, money

    def _on_stake(self, player, message):
        table = player.serious
        if not isinstance(table, Table) or table.attack:
            return
        wanted = "Wait: the fight is about to begin." if table.holding else self._check(message)
        if isinstance(wanted, str):
            self.say(player, "note", table=table.id, text=wanted)
            self._send_table(table, only=player)
            return
        item, money = wanted
        team = table.team(player)
        offer: Any = table.items[team]
        if item is None:
            offer = None
        elif offer is None or offer[1] != item:   # (the same one: a friend's, with the money changed)
            offer = (player, item)
        if (offer, money) == (table.items[team], table.money):
            return
        table.items[team], table.money = offer, money
        self._unconfirm(table)

    def _on_crew(self, player, message):
        """(20.5b) With companions, or without: anybody's no is enough."""
        table = player.serious
        if not isinstance(table, Table) or table.holding or not (table.crews[0] or table.crews[1]):   # (an attack always holds)
            return
        if message.get("on") is True and player in table.no_crew:
            table.no_crew.remove(player)
        elif message.get("on") is False and player not in table.no_crew:
            table.no_crew.append(player)
        else:
            return
        self._unconfirm(table)

    def _unconfirm(self, table):
        table.confirmed.clear()
        table.wait_until = self.clock() + CONFIRM_WAIT
        self._send_table(table)

    def _on_confirm(self, player, message):
        table = player.serious
        if not isinstance(table, Table) or table.holding:
            return
        if message.get("on") is not True:
            table.confirmed.discard(player)
        elif self.clock() < table.wait_until:
            self._send_table(table, only=player)
            return
        else:
            table.confirmed.add(player)
        if len(table.confirmed) == len(table.sides):
            table.holding, table.held, table.started = True, {}, self.clock()
        self._send_table(table)
        if table.holding:
            for p in table.sides:
                self.say(p, "hold", table=table.id, give=table.stake(p), get=table.prize(p))

    def _send_table(self, table, only=None):
        wait = max(0.0, round(table.wait_until - self.clock(), 2))
        for p in table.sides if only is None else (only,):
            team = table.team(p)
            mine, theirs = table.items[team], table.items[1 - team]
            more = {} if len(table.sides) == 2 and not (table.crews[0] or table.crews[1]) else {"party": {
                "mine": [[m.name, m in table.confirmed] for m in table.teams[team]],
                "theirs": [[m.name, m in table.confirmed] for m in table.teams[1 - team]],
                "by": [offer[0].name if offer is not None else None for offer in (mine, theirs)], "share": table.share(p),
                "crew": [[self._companion_name(*c) for c in table.crews[t]] for t in (team, 1 - team)],
                "crew_no": [m.name for m in table.no_crew], "no": p in table.no_crew}}
            self.say(p, "update", table=table.id, you=mine[1] if mine else None, them=theirs[1] if theirs else None, money=table.money,
                      you_ok=p in table.confirmed, them_ok=all(o in table.confirmed for o in table.others(p)), wait=wait,
                      holding=table.holding, **more)

    def _companion_name(self, player, cid):
        who = self.server.companions.who(player, cid)
        return who.name if who is not None else "?"

    def _on_held(self, player, message):
        table = player.serious
        if not isinstance(table, Table) or not table.holding or message.get("table") != table.id or table.preparing is not None:
            return
        if table.attack and player in table.held:
            return
        if table.attack:   # (20.5c)
            big = message.get("me") is not None and not _small(message["me"])
            self.attacks.on_held(player, table, {} if big else message)
            return
        me: Any = message.get("me")
        state: Any = message.get("state")
        if message.get("ok") is not True or not isinstance(me, dict) or not _small(me) or not isinstance(state, dict):
            why = {"money": f"{player.name} doesn't have that much money.",
                   "full": f"{player.name} couldn't carry more if they won."}.get(
                message.get("why"), f"{player.name} doesn't have that item any more.")
            self._release(table, why)
            return
        table.held[player] = (me, state, message.get("spot"))
        if len(table.held) == len(table.sides):
            self.prepare(table)

    def _release(self, table, why):
        """It doesn't begin yet: the stakes go back into the bags, and the table stays."""
        if table.attack:   # (20.5c: there's no table to go back to)
            self.close(table, None, why)
            return
        table.holding, table.held, table.preparing = False, {}, None
        for p in table.sides:
            self.say(p, "release", table=table.id)
            self.say(p, "note", table=table.id, text=why)
        self._unconfirm(table)

    def _on_cancel(self, player, _message):
        self._drop_requests(player, "")
        if isinstance(player.serious, Table) and not player.serious.attack:   # (20.5c: nobody can call off an attack)
            self.close(player.serious, player, f"{player.name} called off the fight.")

    def _drop_requests(self, player, where):
        for key, ask in list(self.requests.items()):
            if ask.asker is not player and not (player in ask.everyone and where):
                continue
            del self.requests[key]
            for p in ask.everyone:
                if p is not player and p is not ask.asker:
                    self.say(p, "dropped", request=key)
                if p is not player and ask.asker is not player:
                    self.say(p, "gone", why=f"{player.name} left the {where}.")

    def close(self, table, ender, why, own=""):
        self.tables.pop(table.id, None)
        for p in table.sides if not table.attack else [p for p in table.sides if p.serious is table]:   # (20.5c: only whose games know)
            if table.holding:
                self.say(p, "release", table=table.id)
            self.say(p, "closed", table=table.id, why=own if p is ender else why)
            if p.serious is table:
                p.serious = None
                if p.status == "joined":
                    self.server.send_status(p)

    # --- The fight begins ---

    def prepare(self, table):
        """Everybody's stake is out of their bag: the fighters, as the rules let them be. Own attacks take a while to
        fit (seconds, when they're heavy), so with any the server does it on the side."""
        rules = self.rules
        limits, allowed = Limits.of(rules), rules.own_attacks
        given = {p: table.held[p][0] for p in table.sides}

        def work():
            out = {}
            for p, me in given.items():
                raw: Any = me.get("own") if isinstance(me.get("own"), dict) else {}
                fitted = fit_me(me, limits, allowed)
                own = unpack(fitted, limits, allowed)
                wanted = [a for a in (me.get("crew_attacks") if isinstance(me.get("crew_attacks"), list) else [])[:8] if isinstance(a, str)]
                for i in range(0, len(wanted), MAX_OWN):   # (20.5b: their companions')
                    more = fit_me({"attacks": wanted[i:i + MAX_OWN], "own": raw}, limits, allowed)
                    fitted["own"].update(more["own"])
                    own.update(unpack(more, limits, allowed))
                fitted.pop("crew_attacks", None)
                out[p] = fitted, own
            return out
        if any(me.get("own") for me in given.values()):
            table.preparing = Soon(work)
        else:
            self._start(table, work())

    def _start(self, table, ready):
        """ready: {player: (what their game said about them, their own patterns)} from prepare()."""
        table.preparing = None
        if table.fight is not None:   # (20.5c: into one that's going on)
            self.attacks.join(table, ready)
            return
        fighters = []
        if ready is None or any(p.serious is not table for p in table.sides):
            self._release(table, "Something went wrong. Try again.")
            return
        for seat, p in enumerate(table.sides, 1):
            fighter = self.fighter_of(seat, p, table, *ready[p])
            if fighter is None:
                self._release(table, f"{p.name}'s character couldn't be used in a fight.")
                return
            fighter.team = table.team(p) + 1
            fighters.append(fighter)
        make = self._party_fight if table.big else self._one_on_one
        fight = make(table, fighters)
        if isinstance(fight, str):
            self._release(table, f"{fight}'s character couldn't be used in a fight.")
            return
        self.tables.pop(table.id, None)
        self.fights[fight.id] = fight
        for f in fighters:
            f.player.serious = fight
        if table.attack:   # (20.5c)
            fight.raid, fight.open, fight.duel.runners = True, self.rules.serious_help, 2
        self.keep_stakes()
        for f in fighters:   # (what their game saved before has the stake in it: this hasn't)
            self.write(f, f.state, here=True)
        for f in fighters:
            fight.begin(f)
        ours, theirs = (_names([f.name for f in fighters if f.team == team]) for team in (1, 2))
        if table.attack:
            self.attacks.statuses(fight)
            one, side = len(table.teams[0]) == 1, self.attacks.smaller(fight)
            self.announce(fighters[0].player, f"{ours} attack{'s' if one else ''} {theirs}!" + (
                f" Z on {ours if side == 1 else theirs} to help." if side is not None else ""))
            return
        self.announce(fighters[0].player, f"{ours} and {theirs} begin a serious fight!" if len(fighters) == 2 else
                       f"{ours} against {theirs}: a serious fight begins!")

    def _how(self):
        """What both kinds of fight need from the rules: (the attacks allowed, what the duel is made with)."""
        rules, book = self.rules, self.server.world.battles()
        old = rules.old_spells if rules.old_spells is not None else book.settings.old_spells
        return None if rules.attacks is None else set(rules.attacks), {
            "items": self.server.world.items(), "allowed_spells": rules.spells, "old_spells": old, "off": rules.off, "built_rules": rules.built}

    def _one_on_one(self, _table, fighters) -> Any:
        book = self.server.world.battles()
        allowed, how = self._how()
        sides = []
        for f in fighters:
            side: Any = side_from(f.seat, f.me, book.patterns, allowed, f.own)
            if side is None:
                return f.name
            side.hp = max(1, min(side.max_hp, f.state.stats["hp"]))   # (as it is, not healed for it)
            sides.append(side)
        duel = SeriousDuel(sides[0], sides[1], bags={f.seat: f.state.items for f in fighters}, **how)
        return Fight(self, self.new_id(), fighters, duel, book.patterns, self.rules.choose_time, self.rules.pvp_states, self.clock)

    def _party_fight(self, table, fighters) -> Any:
        """(20.5b) Two sides, or the name of somebody whose character can't be used."""
        from partyfight import PartyFight   # (here: it needs this one's Fight)
        book, seat = self.server.world.battles(), len(fighters)
        allowed, how = self._how()
        sides, by = [], {f.player: f for f in fighters}
        for f in fighters:
            side = self.party_side(f, f.team)
            if side is None:
                return f.name
            sides.append(side)
        for player, cid in table.crew:
            f = by[player]
            state = f.state.crew.get(cid)
            if state is None:   # (gone in the meantime)
                continue
            seat += 1
            attacks = usable_attacks([a for a in state.who.attacks if not a.startswith(OWN) or a in f.own], book.patterns, allowed, f.own)
            sides.append(companion_side(seat, f.team, f.seat, state, attacks))
            f.crew.append((seat, cid))
        sides.sort(key=lambda one: one.team)
        duel = PartyDuel(sides, bags={f.seat: f.state.items for f in fighters}, **how)
        parties = self.server.parties.of
        modes = {t: parties[table.teams[t - 1][0]].mode if len(table.teams[t - 1]) > 1 and table.teams[t - 1][0] in parties else "leader"
                 for t in (1, 2)}
        return PartyFight(self, self.new_id(), fighters, duel, book.patterns, modes, self.rules.choose_time, self.rules.pvp_states, self.clock)

    def party_side(self, f, team) -> Any:
        """A player as they're in a fight between two sides, with the HP they have, or None."""
        allowed, _more = self._how()
        side = player_side(f.seat, team, f.me, self.server.world.battles().patterns, allowed, f.own)
        if side is not None:
            side.hp = max(1, min(side.max_hp, f.state.stats["hp"]))
        return side

    def state_of(self, player, raw):
        """A character's state as their game sent it, or None. (20.5b) With the companions they made themselves, which
        aren't in the world: this server knows them from their game (companionrelay.py)."""
        rules = self.server.world.stat_rules()
        own = {cid: who for (owner, cid), who in self.server.companions.own.items() if owner is player}
        if own:
            rules = copy.copy(rules)
            rules.companions = copy.copy(rules.companions)
            rules.companions.own, rules.companions.you = own, player.id
        try:
            state = GameState.from_dict(raw, rules)
            state.limit(self.server.limits)
        except (TypeError, ValueError, KeyError, AttributeError):
            return None
        return state

    def fighter_of(self, seat, player, table, me, own):
        _me, raw, spot = table.held[player]
        rules = self.rules
        state: Any = self.state_of(player, raw)
        if state is None:
            return None
        me = dict(me, name=player.name, hp=state.stats["hp"], max_hp=state.stats["max_hp"], at=state.stat("at"),
                  df=state.stat("df"), lv=state.stat("lv"))
        if rules.soul_lock and player.player_id in self.server.souls:   # (what the server keeps for them counts)
            me["soul"], me["built"] = self.server.souls[player.player_id], self.server.souls_built.get(player.player_id)
        if rules.kind_lock and player.player_id in self.server.kinds:
            me.update(self.server.kinds[player.player_id])
        stake = {"item": table.item(player), "money": table.share(player)}
        fighter = Fighter(seat, player, me, state, stake, own)
        fighter.home = self._spot(spot)
        saved: Any = self.server.load_progress(player) if fighter.home is None else None
        if saved is not None:   # (their game didn't say: what the server kept last)
            fighter.home = {key: saved[key] for key in ("room", "x", "y", "facing") if key in saved}
        return fighter

    def _spot(self, raw):
        """Where a game says they last saved, checked: {"room", "x", "y", "facing"}, or None."""
        if not isinstance(raw, list) or len(raw) != 4 or not isinstance(raw[0], str):
            return None
        room = self.server.rooms.get(raw[0])
        try:
            spot = progress_from_dict({"format": 1, "room": raw[0], "x": raw[1], "y": raw[2], "facing": raw[3], "state": {}})
        except ValueError:
            return None
        if room is None or not room.contains(spot.x, spot.y):
            return None
        return {"room": spot.room, "x": spot.x, "y": spot.y, "facing": spot.facing}

    @staticmethod
    def _on_tell(player, message):
        fight = player.serious
        data = message.get("data")
        if isinstance(fight, Fight) and isinstance(data, dict):
            fighter: Any = next((f for f in fight.fighters.values() if f.player is player), None)
            if fighter is not None:
                fight.told(fighter, data)

    @staticmethod
    def fighting(player):
        """Whether they're in a fight: what their game saves then doesn't count (their stake is here)."""
        return isinstance(player.serious, Fight)

    # --- It's over ---

    def over(self, fight, how: Any, winner, spared):
        """Everybody gets what's theirs now, whether they're on or not."""
        self.fights.pop(fight.id, None)
        self._find(fight)
        duel, results = fight.duel, {}
        for f in fight.fighters.values():
            side, other = duel.sides[f.seat], fight.other(f.seat)
            little = max(1, round(side.max_hp * LITTLE))
            lost = how != "draw" and f.seat != winner
            gone = lost and not spared   # (finished: back where they last saved, as good as new)
            stakes = [] if gone else [f.stake]
            if how != "draw" and not lost and not spared:
                stakes.append(other.stake)
            changes: Any = {"hp": None if gone else side.hp if side.hp > 0 else little, "used": dict(duel.used[f.seat]),
                            "give": [[s["item"], 1] for s in stakes if s["item"]], "money": sum(s["money"] for s in stakes)}
            if how != "draw" and not lost:
                exp = self._exp(f, other, spared)
                if exp:
                    changes["exp"] = exp
            settle(f.state, changes)
            results[f.seat] = (changes, gone)
            self._note_record(f, how, lost, spared)
        self._keep_records()
        for f in fight.fighters.values():
            changes, gone = results[f.seat]
            self.write(f, f.state, home=gone)
            if f.player is not None:
                f.player.serious = None
                if gone:
                    self.server.parties.sent_home(f.player)   # (20.5b: nobody goes along with them)
                other = fight.other(f.seat)
                self.say(f.player, "over", fight=fight.id, how=how, winner=winner, spared=spared, changes=changes,
                          home=(f.home or {}) if gone else None, stake=f.stake, theirs=other.stake)
                self.server.send_status(f.player)
                self.attacks.after(f.player, how != "draw" and f.seat != winner)   # (20.5c)
        self.keep_stakes()
        self._tell_room(fight, how, winner, spared)
        self.server.send_roster()   # (the records in it)

    def party_over(self, fight, how: Any, winner, fates):
        """(20.5b) The same for two sides. winner: a team, or None; fates: {a loser's seat: whether they're spared}."""
        self.fights.pop(fight.id, None)
        self._find(fight)
        duel, results = fight.duel, {}
        fighters = {f.seat: f for f in fight.everyone() if f.seat in fight.fighters}   # (20.5c: who ran has theirs already)
        side = {seat: duel.sides[seat] for seat in fighters}
        finished = [f for f in fighters.values() if fates.get(f.seat) is False]
        winners = [f for f in fighters.values() if f.team == winner and not side[f.seat].out] if how not in ("draw", "ran") else []
        won: Any = {f.seat: {"item": None, "money": 0} for f in fighters.values()}
        if winners:
            pot = sum(f.stake["money"] for f in finished)
            for i, f in enumerate(winners):
                won[f.seat]["money"] = pot // len(winners) + (1 if i < pot % len(winners) else 0)
            takes = next((f for f in winners if f.stake["item"]), winners[0])
            won[takes.seat]["item"] = next((f.stake["item"] for f in finished if f.stake["item"]), None)
        spared_names = [f.name for f in fighters.values() if fates.get(f.seat) is True]
        for f in fighters.values():
            one, out = side[f.seat], side[f.seat].out
            gone, lost = f in finished, how not in ("draw", "ran") and f.team != winner
            stakes = ([] if gone else [f.stake]) + [won[f.seat]]
            crew = {cid: _left_with(duel.sides[seat]) for seat, cid in f.crew}
            changes: Any = {"hp": None if gone else _left_with(one), "used": dict(duel.used[f.seat]),
                            "give": [[s["item"], 1] for s in stakes if s["item"]], "money": sum(s["money"] for s in stakes),
                            "crew": {cid: None if gone else hp for cid, hp in crew.items()}}
            if f in winners:
                exp = sum(self._exp(f, other, fates[other.seat]) for other in fighters.values() if other.seat in fates)
                if exp:
                    changes["exp"] = exp
            settle(f.state, changes)
            results[f.seat] = changes, gone
            if how != "ran" or out:   # (20.5c: when they all got away, nobody has won)
                self._note_party_record(f, how, lost, out, len(spared_names), len(finished))
        self._keep_records()
        for f in fighters.values():
            changes, gone = results[f.seat]
            self.write(f, f.state, home=gone)
            if f.player is None:
                continue
            f.player.serious = None
            self.attacks.after(f.player, how not in ("draw", "ran") and f.team != winner or bool(side[f.seat].out))   # (20.5c)
            if gone:
                self.server.parties.sent_home(f.player)
            self.say(f.player, "over", party=True, fight=fight.id, how=how, won=f in winners, out=side[f.seat].out,
                      mine=how != "draw" and f.team == winner, you=None if f.seat not in fates else "spared" if fates[f.seat] else "finished",
                      spared=spared_names, finished=[x.name for x in finished], changes=changes, home=(f.home or {}) if gone else None,
                      got=won[f.seat], stake=f.stake)
            self.server.send_status(f.player)
        self.keep_stakes()
        self._tell_party_room(fight, how, winner, spared_names, [f.name for f in finished])
        self.server.send_roster()

    def ran(self, fight, f):
        """(20.5c) Somebody got away from an attack: with the HP they have left, and all that's theirs. The others go on."""
        changes = {"hp": _left_with(fight.duel.sides[f.seat]), "used": dict(fight.duel.used[f.seat]),
                   "crew": {cid: _left_with(fight.duel.sides[seat]) for seat, cid in f.crew}}
        self._let_out(fight, f, changes, how="ran")
        record = self.records.setdefault("/".join(f.key), dict(BLANK))
        record["name"], record["ran"] = f.name, record.get("ran", 0) + 1
        self._keep_records()
        self.server.send_roster()

    def _let_out(self, fight, f, changes, **more):
        """One player is out of a fight that isn't over, with their stake."""
        changes = dict(changes, give=[[f.stake["item"], 1]] if f.stake["item"] else [], money=f.stake["money"])
        settle(f.state, changes)
        self.write(f, f.state)
        player, f.player, f.released, f.away = f.player, None, True, self.clock()
        if player is not None:
            player.serious = None
            self.say(player, "over", party=True, fight=fight.id, changes=changes, home=None, stake=f.stake, **more)
            self.server.send_status(player)
            self.attacks.after(player, "how" in more)
        self.keep_stakes()

    def not_needed(self, fight, f, text):
        """(20.5c) Somebody was on their way into a fight, and it's over (or they've gone): they get back what they brought."""
        if f.player is not None:
            self.unwatch(f.player)
        self._let_out(fight, f, {}, watch=True, text=text)

    def _find(self, fight):
        """On again, but not in the world yet: they have what was kept without the stake."""
        for f in fight.fighters.values():
            if f.player is None and not f.released:
                f.player = next((p for p in self.server.players.values() if p.status == "joined" and p.character is not None
                                 and (p.player_id, p.character["id"]) == f.key), None)

    def _tell_party_room(self, fight, how, winner, spared, finished):
        ours, theirs = (_names([f.name for f in fight.fighters.values() if f.team == t]) for t in (1, 2))
        if how == "draw":
            text = f"The serious fight between {ours} and {theirs} ends in a draw."
        elif how == "ran":   # (20.5c)
            text = f"{theirs if winner == 1 else ours} got away from {ours if winner == 1 else theirs}."
        else:
            text = f"{ours if winner == 1 else theirs} won the serious fight against {theirs if winner == 1 else ours}." + (
                f" Spared: {_names(spared)}." if spared else "") + (f" Finished: {_names(finished)}." if finished else "")
            ran = [f.name for f in fight.fighters.values() if f.released]   # (20.5c)
            text += f" {_names(ran)} got away." if ran else ""
        somebody: Any = next((f.player for f in fight.fighters.values() if f.player is not None), None)
        if somebody is not None:
            self.announce(somebody, text)
        self._end_watch(fight, text)
        a, b = fight.fighters[1], next(f for f in fight.fighters.values() if f.team == 2)
        self.server.mod.note_fight(a, b, f"{text} At stake: " + ", ".join(
            f"{self._what(together([f.stake for f in fight.fighters.values() if f.team == t]))} ({names})"
            for t, names in ((1, ours), (2, theirs))) + ".")

    def _note_party_record(self, f, how, lost, out, spared, finished):
        """Each player's own record. Somebody who gave up or didn't come back has lost, however their side did."""
        record = self.records.setdefault("/".join(f.key), dict(BLANK))
        record["name"] = f.name
        if out or lost:
            record["lost"] += 1
            record["gave_up"] += 1 if out else 0
        elif how == "draw":
            record["drawn"] += 1
        else:
            record["won"] += 1
            record["spared"] += spared
            record["finished"] += finished

    def _exp(self, f, loser, spared):
        """EXP for winning, if the rules give any: once a day for the same player."""
        mode = self.rules.serious_exp
        if mode == "none" or (mode == "finish" and spared) or not self.rules.rewards:
            return 0
        day = time.strftime("%Y-%m-%d")
        if self.today.get("day") != day:
            self.today = {"day": day, "pairs": []}
        pair = [f.player_id, loser.player_id]
        if pair in self.today["pairs"]:
            return 0
        self.today["pairs"].append(pair)
        return fight_exp(self.server.world.stat_rules().levels, loser.state.stats["lv"])

    def _tell_room(self, fight, how, winner, spared):
        a, b = fight.fighters[1], fight.fighters[2]
        if how == "draw":
            text = f"The serious fight between {a.name} and {b.name} ends in a draw."
        else:
            won, lost = fight.fighters[winner], fight.other(winner)
            text = {"gave_up": f"{lost.name} gave up. ", "left": f"{lost.name} left the fight. "}.get(how, "") + (
                f"{won.name} won the fight, and spared {lost.name}." if spared else
                f"{won.name} won the fight, and finished {lost.name}.")
        somebody: Any = next((f.player for f in fight.fighters.values() if f.player is not None), None)
        if somebody is not None:
            self.announce(somebody, text)
        self._end_watch(fight, text)   # (20.5c)
        self.server.mod.note_fight(a, b, f"{text} At stake: {self._what(a.stake)} ({a.name}), {self._what(b.stake)} ({b.name}).")

    def _what(self, stake):
        parts = [self.server.world.items().get(stake["item"]).name] if stake["item"] else []
        if stake["money"]:
            parts.append(f"{stake['money']} {self.server.world.stat_rules().money_name}")
        return " and ".join(parts) or "nothing"

    def announce(self, player, text):
        chat = self.server.chat
        chat.send_to(chat.line("system", text=text), chat.in_room(player))

    # --- What's kept ---

    def write(self, f, state, here=False, home=False):
        """A fighter's progress on the server: their character as it is now. here: where they stand;
        home: where they last saved before the fight (their game knows better, if they never had)."""
        path = self.server.progress_path(f.player_id, f.character["id"])
        try:
            data = read_json(path, 4 * 1024 * 1024) if path.exists() else {}
            if here:
                data.update(room=f.player.room, x=f.player.x, y=f.player.y, facing=f.player.facing)
            elif home:
                data.update(f.home or {})
            data.update(format=1, world=self.server.world.info.id, saved_at=time.time(), character=f.character,
                        state=state.to_dict())
            data.setdefault("play_time", 0.0)
            progress_from_dict(data)
            write_json_atomic(path, data)
        except (OSError, ValueError) as err:
            self.server.log(f"[server] couldn't keep how {f.name}'s fight went: {err}")

    def keep_stakes(self):
        out = [{"sides": [{"player": f.player_id, "character": f.character["id"], "name": f.name, "stake": f.stake}
                          for f in fight.everyone()]} for fight in self.fights.values()]
        try:
            write_json_atomic(self.stakes_path, out)
        except OSError as err:
            self.server.log(f"[server] couldn't keep what's at stake: {err}")

    def _recover(self):
        """Fights that were going on when the server went down: the stakes go back."""
        left = _read(self.stakes_path)
        for fight in left if isinstance(left, list) else []:
            for side in fight.get("sides") or [] if isinstance(fight, dict) else []:
                self._return_stake(side)
        if left:
            self.keep_stakes()

    def _return_stake(self, side):
        player_id, character, stake = side.get("player"), side.get("character"), side.get("stake")
        if not (isinstance(player_id, str) and player_id.isalnum() and isinstance(character, str)
                and character.replace("-", "").replace("_", "").isalnum() and isinstance(stake, dict)):
            return
        path = self.server.progress_path(player_id, character)
        try:
            data = read_json(path, 4 * 1024 * 1024)
            state = GameState.from_dict(data.get("state"), self.server.world.stat_rules())
            settle(state, {"give": [[stake["item"], 1]] if stake.get("item") else [], "money": stake.get("money")})
            data["state"] = state.to_dict()
            write_json_atomic(path, data)
            self.server.log(f"[server] {side.get('name')} got back what they had at stake (the fight was cut short)")
        except (OSError, ValueError) as err:
            self.server.log(f"[server] {side.get('name')}'s stake couldn't be given back: {err}")

    def stopping(self):
        """The server closes: every fight is called off, and the stakes go back."""
        fights, self.fights = self.fights, {}
        for fight in fights.values():
            fight.phase = "over"
            for f in fight.everyone():
                self._return_stake({"player": f.player_id, "character": f.character["id"], "name": f.name, "stake": f.stake})
        for table in list(self.tables.values()):
            self.close(table, None, "The server is closing.")
        if fights:
            self.keep_stakes()

    # --- The record ---

    def _note_record(self, f, how, lost, spared):
        record = self.records.setdefault("/".join(f.key), dict(BLANK))
        record["name"] = f.name
        if how == "draw":
            record["drawn"] += 1
            return
        record["lost" if lost else "won"] += 1
        if lost and how in ("gave_up", "left"):
            record["gave_up"] += 1
        elif not lost:
            record["spared" if spared else "finished"] += 1

    def _keep_records(self):
        try:
            write_json_atomic(self.records_path, {"characters": self.records, "exp": self.today})
        except OSError as err:
            self.server.log(f"[server] couldn't keep the records: {err}")

    def record_of(self, player):
        """Their record, or None if they've never been in a serious fight here."""
        if player.character is None:
            return None
        return self.records.get(f"{player.player_id}/{player.character['id']}")

    def shown(self, player):
        """...for the list of who's on: {"record": [won, lost, drawn, spared, finished, gave up]}, and (20.5c) "ran", how
        often they ran away (on its own: older games know the six)."""
        record = self.record_of(player)
        return {"record": [record[key] for key in BLANK], **({"ran": record["ran"]} if record.get("ran") else {})} if record else {}

    def _record_command(self, player, rest, _face):
        target = player
        if rest:
            joined = [p for p in self.server.players.values() if p.status == "joined"]
            target, _left = self.server.chat.named(player, rest, joined)
            if target is None:
                return self.server.chat.reply(player, "Nobody on this server goes by that name.")
        record: Any = self.record_of(target)
        return self.server.chat.reply(player, f"{target.name}: {words(record)}")

    # --- Coming and going ---

    def entered(self, player):
        """In the world: is a fight waiting for them?"""
        self.attacks.entered(player)   # (20.5c)
        if player.serious is None and player.character is not None:
            for fight in self.fights.values():
                if any(f.player is None and f.key == (player.player_id, player.character["id"]) for f in fight.everyone()):
                    player.serious = fight
                    fight.back(player)
                    self.server.parties.back_again(player)   # (20.5b)
                    return

    def leaving(self, player, game=False):
        where = "game" if game else "room"
        self._drop_requests(player, where)
        self.unwatch(player, tell=not game)   # (20.5c)
        if game:
            self.attacks.gone(player)
        if isinstance(player.serious, Table) and player.serious.attack and player not in player.serious.leads:
            self.attacks.out(player.serious, player)   # (20.5c: a friend of theirs: the others can do without)
        elif isinstance(player.serious, Table):
            self.close(player.serious, player, f"{player.name} left the {where}, so there's no fight.",
                        "" if game else "The fight was called off: that's another room.")
        elif game and isinstance(player.serious, Fight):
            self.server.parties.keep_place(player)   # (20.5b)
            fight, player.serious = player.serious, None
            fight.left(player)

    def left_party(self, player):
        """(20.5b) Somebody isn't in their party any more: a fight it was agreeing on is off (one that has begun isn't)."""
        table = player.serious
        for key, ask in list(self.requests.items()):
            if player in ask.everyone and len(ask.sides[0 if player in ask.sides[0] else 1]) > 1:
                del self.requests[key]
                for p in ask.everyone:
                    self.say(p, "dropped", request=key)
                    self.say(p, "gone", why=f"{player.name} left the party, so there's no fight.")
        if isinstance(table, Table) and not table.attack and len(table.teams[table.team(player)]) > 1:
            self.close(table, None, f"{player.name} left the party, so there's no fight.")

    def tick(self):
        now = self.clock()
        for key, ask in list(self.requests.items()):
            if now - ask.at > REQUEST_TIME:
                del self.requests[key]
                for p in ask.waiting:
                    self.say(p, "dropped", request=key)
                for p in ask.everyone:
                    if p not in ask.waiting:
                        self.say(p, "gone", why=f"{_names([w.name for w in ask.waiting])} didn't answer.")
        for table in list(self.tables.values()):
            if table.preparing is not None:
                if table.preparing.done:
                    self._start(table, table.preparing.result)
            elif table.attack:   # (20.5c)
                self.attacks.check(table)
            elif table.holding and now - table.started > SWAP_WAIT:
                self._release(table, "That took too long. Try again.")
        for fight in list(self.fights.values()):
            fight.tick()
        self.attacks.tick()


def words(record):
    """A record in words: "3 won, 1 lost, 1 drawn (2 spared, 1 finished)." """
    if not record:
        return "no serious fights yet."
    get = record.get
    text = f"{get('won', 0)} won, {get('lost', 0)} lost"
    if get("drawn"):
        text += f", {get('drawn')} drawn"
    more = [f"{get(key)} {name}" for key, name in (("spared", "spared"), ("finished", "finished"), ("gave_up", "given up"))
            if get(key)]
    ran = f", ran away {get('ran')} time{'s' if get('ran') > 1 else ''}" if get("ran") else ""   # (20.5c)
    return text + (f" ({', '.join(more)})" if more else "") + ran + "."


def shown_record(entry):
    """The words for somebody on the list of who's on (their "record" there), or ""."""
    raw = entry.get("record") if isinstance(entry, dict) else None
    if not isinstance(raw, list) or len(raw) != len(BLANK) or not all(type(n) is int for n in raw):
        return ""
    ran = entry.get("ran")   # (20.5c)
    return words(dict(zip(BLANK, raw), ran=ran if type(ran) is int and ran > 0 else 0))


def _record(raw):
    out: Any = {key: raw[key] if type(raw.get(key)) is int and raw[key] >= 0 else 0 for key in BLANK}
    if type(raw.get("ran")) is int and raw["ran"] > 0:   # (20.5c)
        out["ran"] = raw["ran"]
    out["name"] = str(raw.get("name") or "?")[:40]
    return out


def _read(path):
    """What's in one of the server's files, or None."""
    try:
        return read_json(path, 16 * 1024 * 1024)
    except (OSError, ValueError):
        return None


def _shown(me):
    """What both games need of a fighter to play the attacks: the patterns."""
    return {"attacks": me.get("attacks"), "own": me.get("own")}


def _left_with(side):
    """(20.5b) The HP somebody has after a fight: a little, if they were down."""
    return side.hp if side.hp > 0 else max(1, round(side.max_hp * LITTLE))


def _names(names):
    names = list(names)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def together(stakes):
    """(20.5b) What a whole side has at stake."""
    return {"item": next((s["item"] for s in stakes if s["item"]), None), "money": sum(s["money"] for s in stakes)}


def accuracy(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return max(0.0, min(1.0, float(value)))


def _small(data):
    try:
        return len(json.dumps(data)) <= MAX_ME
    except (TypeError, ValueError):
        return False
