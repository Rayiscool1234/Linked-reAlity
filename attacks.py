"""(20.5c) Marked rooms: players can attack each other there without asking. serious.SeriousFights has one of these.

A world marks its rooms ("attack" in a room: areas.py), a live edit can mark others or take a mark away, and the
server's rules ("serious": "rooms", "money", "gap", "help"; serverrules.py) can turn all of it off.

How an attack goes:
    1. Z on somebody close by > Attack. The server looks whether it may be (why_not), and who else is in it: both
       parties, as far as they're in the room, up to three on a side. Whoever is busy or safe stays out.
    2. "attacked" to each of their games, to the attacker's first (the others stand still while they're waited for, so a
       game that never answers mustn't get that far). They answer with "held", as before any serious fight: the character
       as it is, with the part of its money that's at risk (the rules' "money") already out of its bag. A game that can't,
       says why: a menu that's open protects for a while (seriousplay.MENU_TIME), a talk or a story as long as it lasts.
    3. The fight starts at once: always as one between two sides (partyfight.py), with companions in the places left,
       unless the server or somebody who's attacked doesn't want them.
    4. Until the first turn is over, others in the room can join the smaller side ("join"): they're in it from the next
       turn on, and watch until then.

Safe from being attacked: who came into the room less than SAFE_IN seconds ago, who lost or ran away less than
SAFE_LOST seconds ago, who's busy, who's in the attacker's party, and whoever's LV is lower than the attacker's by the
rules' "gap" (0: that doesn't count). Attacking somebody ends one's own safe time.

Messages from games ({"t": "fight", "do": ...}):
    attack {to} / join {to}      to: a player; join: the fight they're in, on their side
    watch {to} / unwatch         see a fight in this room
    held {table, ok, why, me, state, spot, money, crew}      money: what was taken out of the bag; crew: false for no
                                 companions
To games:
    rooms {rooms, money}         the rooms where players can attack each other now, and the part of the money at risk
    safe {left}                  nobody can attack them for that many seconds
    attacked {table, by, part, side}      side: "attack", "defend" or "help"
"""
import math
from typing import Any

import versions
from areas import attack_rooms, read as read_areas
from serious import MAX_SIDE, Fight, Table
from trades import NEAR_TILES

SAFE_IN = 10.0           # seconds nobody can attack somebody who has just come into the room
SAFE_LOST = 60.0         # ...or who has just lost, or run away
SAFE_AFTER = 10.0        # ...or who has just won
AGAIN = 3.0              # seconds between two tries of one player
HOLD_WAIT = 5.0          # seconds a game has to send its character
ROOMS_EVERY = 1.0        # seconds between two looks at which rooms are marked


class Attack(Table):
    """An attack that's about to begin: there's nothing to agree on, only characters to wait for."""
    attack = True

    def __init__(self, table_id, teams, now):
        super().__init__(table_id, teams)
        self.holding, self.started = True, now
        self.parts = {}          # player -> the money of theirs that's at risk
        self.asked = []          # whose games have been asked

    @property
    def big(self):
        return True              # (always a fight between two sides: others can join it)

    def item(self, player):
        return None

    def share(self, player):
        return self.parts.get(player, 0)

    @property
    def leads(self):
        """Without these there's no fight: who attacks, and who is attacked."""
        return [team[0] for team in self.teams if team]

    def drop(self, player):
        for team in self.teams:
            if player in team:
                team.remove(player)
        self.sides = self.teams[0] + self.teams[1]
        self.crews = tuple([(p, cid) for p, cid in crew if p is not player] for crew in self.crews)


class Help(Attack):
    """Somebody on their way into a fight that's going on. `side`: the team they'll be in (1 or 2)."""

    def __init__(self, table_id, player, fight, side, now):
        super().__init__(table_id, ([player], []), now)
        self.fight, self.side = fight, side


class Attacks:
    def __init__(self, fights):
        self.fights, self.server, self.clock = fights, fights.server, fights.clock
        self.atlas = read_areas(self.server.world.root)     # (without the live layers: those change)
        self.rooms = set()                                  # where players can attack each other now
        self.looked = -math.inf
        self.told: Any = {}       # player -> what their game last heard about the rooms
        self.safe: Any = {}       # player -> (until when, why)
        self.tried: Any = {}      # player -> when they last attacked
        self._look()

    # --- Where ---

    def _look(self):
        rules = self.server.rules
        on = rules.pvp and rules.battles != "off" and rules.serious != "off" and rules.serious_rooms
        before, self.rooms = self.rooms, attack_rooms(self.atlas, self.server.live.rooms) if on else set()
        self.looked = self.clock()
        for player in self.server.players.values():   # (whoever is in one as it's marked has a moment, too)
            if player.status == "joined" and player.room in self.rooms and player.room not in before:
                self.make_safe(player, SAFE_IN, "has just come in")

    @property
    def part(self):
        """The part of everybody's money that's at risk (none where the server doesn't use money)."""
        return 0 if self.server.rules.stat("money").off else self.server.rules.serious_money

    def tell_rooms(self):
        """Every game knows which rooms these are: it says so on the way in, and warns those who don't want serious fights."""
        now = sorted(self.rooms), self.part
        for player in self.server.players.values():
            if player.status == "joined" and self.told.get(player) != now and versions.has(player.version, "marked_rooms"):
                self.told[player] = now
                self.fights.say(player, "rooms", rooms=now[0], money=now[1])

    # --- Who's safe ---

    def lv(self, player) -> Any:
        """Their LV as the server last saw it."""
        if player.lv is None:
            saved: Any = self.server.load_progress(player) if player.character is not None else None
            stats: Any = ((saved or {}).get("state") or {}).get("stats") if isinstance((saved or {}).get("state"), dict) else None
            lv = stats.get("lv") if isinstance(stats, dict) else None
            player.lv = lv if type(lv) is int else 1
        return player.lv

    def make_safe(self, player, seconds, why):
        """Nobody can attack them for a while (never shorter than it was going to be)."""
        until = self.clock() + seconds
        if self.safe.get(player, (0.0, ""))[0] < until:
            self.safe[player] = until, why
        self.tell_safe(player)

    def tell_safe(self, player):
        if player.room in self.rooms and versions.has(player.version, "marked_rooms"):
            self.fights.say(player, "safe", left=round(self.left(player), 1))

    def left(self, player):
        return max(0.0, self.safe.get(player, (0.0, ""))[0] - self.clock())

    def _too_low(self, lv, against):
        """Whether an LV is too much lower than another to be attacked."""
        gap = self.server.rules.serious_gap
        return 0 < gap <= against - lv

    def _why_safe(self, target):
        left = self.left(target)
        if left <= 0:
            return None
        return f"{target.name} {self.safe[target][1]}: nobody can attack them for {math.ceil(left)} more second{'s' if left > 1 else ''}."

    def _why_low(self, target, lv, against):
        return f"{target.name} is LV {lv}, and that's too far below LV {against} to attack them." if self._too_low(lv, against) else None

    # --- Attacking ---

    def why_not(self, player, target):
        """Why `player` can't attack `target` now, said to them, or None."""
        fights, busy = self.fights, self.server.trades.is_busy
        why = fights.why_not(player.room)
        if why is None and player.room not in self.rooms:
            why = "Players can't attack each other in this room."
        why = why or self.server.mod.mute_note(player)
        if why is None and target is player:
            why = "Nobody can fight themselves."
        for one in (player, target):
            if why is None and not versions.has(one.version, "marked_rooms"):
                why = f"{one.name}'s game doesn't have attacks: they need {versions.shown(versions.FEATURES['marked_rooms'])} or newer."
        if why is None and not target.agreed:
            why = f"{target.name} hasn't agreed to the rules yet."
        why = why or busy(player, you=True) or busy(target)
        if why is None and target.room != player.room:
            why = f"{target.name} has to be in the same room."
        if why is None and not self._near(player, target):
            why = f"{target.name} is too far away."
        party = self.server.parties.of.get(player)
        if why is None and party is not None and target in party.members:
            why = "You're in the same party."
        why = why or self._why_safe(target) or self._why_low(target, self.lv(target), self.lv(player))
        if why is None and self.clock() - self.tried.get(player, -math.inf) < AGAIN:
            why = "Wait a moment before attacking again."
        return why

    def _near(self, a, b):
        room: Any = self.server.rooms.get(a.room)
        return room is not None and math.hypot(a.x - b.x, a.y - b.y) <= NEAR_TILES * room.tile + 1

    def _mates(self, player):
        """Who fights along: everyone of their party who's in the room, can, and isn't safe."""
        party = self.server.parties.of.get(player)
        return [p for p in (party.members if party is not None else ()) if p is not player and p.room == player.room and p.status == "joined"
                and p.agreed and versions.has(p.version, "marked_rooms") and not self.server.trades.is_busy(p) and self.left(p) <= 0]

    def on_attack(self, player, message):
        target: Any = self.fights.player_of(message.get("to"))
        if target is None:
            self.fights.say(player, "refused", why="They've left.")
            return
        why = self.why_not(player, target)
        if why is not None:
            self.fights.say(player, "refused", why=why)
            return
        # (somebody far stronger than who's attacked can't come along, nor is somebody far weaker pulled into it)
        ours = [player] + [p for p in self._mates(player) if not self._too_low(self.lv(target), self.lv(p))][:MAX_SIDE - 1]
        most = max(self.lv(p) for p in ours)
        theirs = [target] + [p for p in self._mates(target) if not self._too_low(self.lv(p), most)][:MAX_SIDE - 1]
        self.tried[player] = self.clock()
        if self.safe.pop(player, None) is not None:
            self.tell_safe(player)
        table = Attack(self.fights.new_id(), (ours, theirs), self.clock())
        self.fights.tables[table.id] = table
        self._hold(table, [player])

    def _hold(self, table, players):
        """These games send their characters now."""
        for p in players:
            self.fights.unwatch(p)
            self.fights.drop_asks(p)
            p.serious = table
            table.asked.append(p)
        table.started = self.clock()
        for p in players:
            side = "help" if isinstance(table, Help) else ("attack", "defend")[table.team(p)]
            self.fights.say(p, "attacked", table=table.id, by=table.sides[0].name, part=self.part, side=side)

    def _hold_others(self, table):
        """The attacker's game has answered: now everybody else's, if they can still be in it."""
        target = table.teams[1][0]
        why = self.server.trades.is_busy(target)
        if why is None and (target.room != table.sides[0].room or target.status != "joined"):
            why = f"{target.name} has to be in the same room."
        if why is not None:
            self.fights.close(table, None, why)
            return
        for p in table.sides[1:]:
            if p is not target and (self.server.trades.is_busy(p) or p.room != target.room or p.status != "joined"):
                table.drop(p)
        self._hold(table, table.sides[1:])

    def on_held(self, player, table, message):
        """A game has answered: its character, or why not."""
        me, raw, money = message.get("me"), message.get("state"), message.get("money", 0)
        state: Any = self.fights.state_of(player, raw) if message.get("ok") is True and isinstance(me, dict) and isinstance(raw, dict) else None
        if state is None or type(money) is not int or money < 0:
            self._cant(table, player, {"menu": f"{player.name} has a menu open.", "busy": f"{player.name} is busy right now."}.get(
                message.get("why"), f"{player.name}'s character couldn't be used in a fight."))
            return
        player.lv = state.stats["lv"]
        # (what their game took out of the bag has to be the part that's at risk)
        if money != part_of(money + state.stats["money"], self.part):
            self._cant(table, player, "Something went wrong. Try again.")
            return
        if message.get("crew") is False and (isinstance(table, Help) or player in table.teams[1]):
            table.no_crew.append(player)
        table.parts[player] = money
        table.held[player] = me, raw, message.get("spot")
        if not isinstance(table, Help) and len(table.asked) == 1:
            self._hold_others(table)
        else:
            self._all_held(table)

    def _cant(self, table, player, why):
        """Somebody can't be in it: without them, or not at all."""
        if isinstance(table, Help) or player in table.leads:
            self.fights.close(table, player, why, why if player is table.sides[0] else "")   # (who's attacked isn't told)
            return
        self.out(table, player)

    def out(self, table, player):
        """A friend isn't in it: the others begin without them."""
        table.drop(player)
        table.held.pop(player, None)
        player.serious = None
        self.fights.say(player, "release", table=table.id)
        self.fights.say(player, "closed", table=table.id, why="")
        self._all_held(table)

    def _all_held(self, table):
        if table.preparing is not None or any(p not in table.held for p in table.sides):
            return
        if not isinstance(table, Help):   # (as they are now, not as they last saved)
            most = max(self.lv(p) for p in table.teams[0])
            why = self._why_low(table.teams[1][0], self.lv(table.teams[1][0]), most)
            if why is not None:
                self.fights.close(table, None, why)
                return
            if not table.no_crew:
                table.crews = self.fights.crew_of(table.teams[0]), self.fights.crew_of(table.teams[1])
        self.fights.prepare(table)

    def check(self, table):
        """Not every game has answered in time: whoever isn't needed stays out, or there's no fight."""
        if self.clock() - table.started <= HOLD_WAIT:
            return
        for player in [p for p in table.asked if p in table.sides and p not in table.held]:
            if self.fights.tables.get(table.id) is not table or table.preparing is not None:
                return
            self._cant(table, player, f"{player.name}'s game didn't answer.")

    # --- Helping ---

    def smaller(self, fight) -> Any:
        """The side of a fight that others can join now, or None."""
        if not fight.raid or not fight.open or fight.phase in ("verdict", "over") or not self.server.rules.serious_help:
            return None
        coming = [t.side for t in self.fights.tables.values() if isinstance(t, Help) and t.fight is fight]
        count = {team: fight.heads(team) + coming.count(team) for team in (1, 2)}
        return None if count[1] == count[2] else 1 if count[1] < count[2] else 2

    def on_join(self, player, message):
        target: Any = self.fights.player_of(message.get("to"))
        fight: Any = getattr(target, "serious", None)
        why = self._why_not_join(player, target, fight)
        if why is not None:
            self.fights.say(player, "refused", why=why)
            return
        self.safe.pop(player, None)
        table = Help(self.fights.new_id(), player, fight, self.smaller(fight), self.clock())
        self.fights.tables[table.id] = table
        self._hold(table, [player])

    def _why_not_join(self, player, target, fight: Any):
        if not isinstance(fight, Fight) or target.room != player.room:
            return "They aren't in a fight here."
        if not fight.raid or not self.server.rules.serious_help:
            return "Nobody can join that fight."
        team = self.smaller(fight)
        if team is None:
            return "It's too late to join: the first turn is over." if not fight.open else "Both sides are as big as each other now."
        if not versions.has(player.version, "marked_rooms"):
            return "Your version of the game can't join it."
        party = self.server.parties.of.get(player)
        if party is not None and any(f.player in party.members for f in fight.everyone() if f.team != team):
            return "Somebody of your party is on the other side."
        them = max([self.lv(f.player) for f in fight.everyone() if f.team == 2 and f.player is not None], default=1)
        if team == 1 and self._too_low(them, self.lv(player)):
            return f"LV {self.lv(player)} is too far above theirs to help against them."
        return self.server.trades.is_busy(player, you=True)

    def join(self, table, ready):
        """Their character is here, and their attacks are fitted: they're in it from the next turn on."""
        fights, player = self.fights, table.sides[0]
        fight: Any = table.fight
        if ready is None or player.serious is not table:
            fights.close(table, None, "Something went wrong. Try again.")
            return
        if fight.phase in ("verdict", "over") or not fight.on(table.side) or fight.heads(table.side) >= MAX_SIDE:
            fights.close(table, None, "It's too late to join that fight.")
            return
        fighter: Any = fights.fighter_of(fight.next_seat(), player, table, *ready[player])
        side: Any = getattr(fighter, "me", None) and fights.party_side(fighter, table.side)
        if not side:
            fights.close(table, None, f"{player.name}'s character couldn't be used in a fight.")
            return
        fights.tables.pop(table.id, None)
        fighter.team = table.side
        player.serious = fight
        fight.expect(fighter, side)
        fights.keep_stakes()
        fights.write(fighter, fighter.state, here=True)
        self.statuses(fight)
        fights.announce(player, f"{player.name} is coming to help {_first(fight, table.side)}!")

    def statuses(self, fight):
        """Who can be helped has changed: the room's games know from the name tags."""
        for f in fight.everyone():
            if f.player is not None and f.player.serious is fight:
                self.server.send_status(f.player)

    # --- Coming, going and the clocks ---

    def entered(self, player):
        self.tell_rooms()
        self.make_safe(player, SAFE_IN, "has just come in")

    def gone(self, player):
        for kept in (self.told, self.safe, self.tried):
            kept.pop(player, None)

    def after(self, player, lost):
        """Out of a serious fight."""
        self.make_safe(player, SAFE_LOST if lost else SAFE_AFTER, "has just been in a fight")

    def tick(self):
        now = self.clock()
        if now - self.looked >= ROOMS_EVERY:
            self._look()
            self.tell_rooms()


def part_of(money, percent):
    """How much of somebody's money is at risk."""
    return max(0, money) * percent // 100


def _first(fight, team):
    """The player a side is called after."""
    return next((f.name for f in fight.fighters.values() if f.team == team and not fight.side(f).out), "them")
