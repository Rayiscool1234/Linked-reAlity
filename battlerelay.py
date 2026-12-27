"""Co-op battles and battles between players on the server (steps 14b and 14c). A battle runs in the game of whoever started it
(the leader, coop.py); the server only introduces players and passes messages along, so
it never needs to know the rules of a fight.

    {"t": "coop", "do": ...}   from a player:
        open                 the leader started a battle: players nearby are invited
        gather               (20a) the leader is about to start one: their party's members in
                             the room are pulled in first, without anyone being asked
        join {with}          join the battle that player (`with`, an id) is in; "me" carries
                             your character for the leader: {name, hp, max_hp, at, df, spells, lv}
        answer {to, ok, reason}   the leader lets them in (or not: the party's full; since
                             16b.5 the leader is asked first, and the reason says if they
                             turned it down, refused or didn't answer)
        send {to?, data}     the leader to one member (to) or all of them
        tell {data}          a member to the leader
        share {data}         anyone in it to everyone else in it (where your soul is)
        end                  the leader: the battle is over (members were told already)
        leave                out of the battle (the leader leaving ends it for everyone)
        challenge {to, me}   (14c) challenge that player to a friendly battle, one on one
        accept {challenge, me} / decline {challenge, why}   the one challenged answers
                             (why: "versions" when they refused because you're on
                             different versions of the game, 16b.5)
        result {winner, how} the leader of a battle between players: how it ended (the
                             server tells the room: "Kris won a friendly battle against Susie!")
    and to a player:
        invite {battle, from}       someone near you is in a battle; join? (from: {id, name})
        gather {ids}                (20a, to the leader) whose join to wait for before it starts
        pull {battle, from}         (20a) someone in your party starts one: your game joins
        join {from, me}             (to the leader) someone wants to join
        answer {ok, reason, battle, from}   (to who asked) in, or not
        data {from, data}           what send / tell / share passed on
        left {id}                   (to the leader) a member left (or lost the connection)
        cancel {reason}             (to members) the leader left: the battle is off
        closed {battle}             (to those invited) that battle is over
        challenged {challenge, from}   someone challenges you (answer within CHALLENGE_TIME)
        duel {battle, opponent, lead, you}  a challenge was accepted: it starts (the challenger
                                    leads: opponent carries their character, "me"; you: your
                                    own "me" as the server passed it on)
        declined {by, why}          your challenge was turned down (why: as they said)
        refused {reason}            what you asked for can't happen (battles between players
                                    are off, they're busy, it expired...)

Players' own attacks (15b, ownattacks.py) travel in "me": when a challenge is accepted the
server fits both players' to the host's limits (or leaves them out when they're off) and
sends both versions to both games, so a modded game's attacks are scaled down.

A battle remembers whether co-op was allowed when it started: rule changes reach it once
it's over. Nobody can join a battle between players. Only players in the same room can join, and a battle takes MAX_PLAYERS.
"""
import json
import time
from typing import Any

from areas import NO_BATTLES
from ownattacks import Limits, Soon, fit_me

MAX_PLAYERS = 3                # players in one battle (world allies fill free spots)
MAX_DATA = 16 * 1024           # bytes of one message's data (JSON) at most
MAX_ME = 64 * 1024             # a character in a challenge (with their own attacks' patterns)
LEFT_REASON = "The one who started the battle left. Battle cancelled."
CHALLENGE_TIME = 60.0          # seconds a challenge waits for an answer


class Battle:
    def __init__(self, battle_id, leader, coop, duel=False):
        self.id = battle_id
        self.leader = leader
        self.members = []          # Players who joined (in the order they did)
        self.invited = set()       # Players told about it
        self.coop = coop
        self.duel = duel           # a battle between players (no one else joins)

    @property
    def everyone(self):
        return [self.leader] + self.members


class BattleRelay:
    def __init__(self, server):
        self.server = server
        self.battles = {}          # battle id -> Battle
        self.of = {}               # Player -> Battle they're in
        self.challenges = {}       # challenge id -> (challenger, challenged, their "me", when)
        self.next_id = 1
        self.preparing = []        # (20.5b) friendly battles whose own attacks are being fitted: [(Soon, Battle)]

    # --- Messages ---

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None:
            handler(player, message)

    def _new_battle(self, player):
        self._leave(player, None)
        rules = self.server.rules
        battle = Battle(self.next_id, player, coop=rules.coop and rules.battles != "off")
        self.next_id += 1
        self.battles[battle.id] = battle
        self.of[player] = battle
        return battle

    def _gather(self, player, _message):
        """(20a) Before a battle's intro: the party members here come in at the start."""
        battle = self._new_battle(player)
        pulled = self.server.parties.with_leader(player)[:MAX_PLAYERS - 1] if battle.coop else []
        player.conn.send({"t": "coop", "do": "gather", "ids": [p.id for p in pulled]})
        for other in pulled:
            other.conn.send({"t": "coop", "do": "pull", "battle": battle.id,
                             "from": {"id": player.id, "name": player.name}})

    def _open(self, player, _message):
        battle: Any = self.of.get(player)
        if battle is None or battle.leader is not player or battle.duel or battle.invited:
            battle = self._new_battle(player)   # (20a: unless it gathered the party already)
        if not battle.coop:
            return
        for other in self.server.chat.near(player):
            if other is not player and other not in self.of and other.agreed and getattr(other, "editing", None) is None \
                    and getattr(other, "shopping", None) is None \
                    and getattr(other, "trading", None) is None \
                    and getattr(other, "serious", None) is None:   # (16d, 16e, 20.5a: nor someone shopping, trading or fighting)
                battle.invited.add(other)
                other.conn.send({"t": "coop", "do": "invite", "battle": battle.id,
                                 "from": {"id": player.id, "name": player.name}})

    def _join(self, player, message):
        target = message.get("with")
        battle: Any = next((b for b in self.battles.values() if any(p.id == target for p in b.everyone)), None)
        if not battle and isinstance(message.get("battle"), int):
            battle = self.battles.get(message["battle"])
        refusal = None
        if any(p.id == target and getattr(p, "serious", None) is not None for p in self.server.players.values()):   # (20.5a)
            refusal = "That's a serious fight between two players: nobody else can join."
        elif not battle:
            refusal = "That battle is already over."
        elif battle.duel:
            refusal = "That's a battle between two players: nobody else can join."
        elif not battle.coop:
            refusal = "Co-op battles are off on this server."
        elif player in self.of:
            refusal = "You're in a battle already."
        elif player.room is None or player.room != battle.leader.room:
            refusal = "You need to be in the same room to join."
        elif len(battle.everyone) >= MAX_PLAYERS:
            refusal = "That party is full."
        elif not isinstance(message.get("me"), dict) or not _small(message["me"]):
            refusal = "Couldn't join (your character didn't come through)."
        if refusal:
            player.conn.send({"t": "coop", "do": "answer", "ok": False, "reason": refusal})
            return
        battle.leader.conn.send({"t": "coop", "do": "join", "from": player.id, "name": player.name,
                                 "me": message["me"]})

    def _answer(self, player, message):
        battle: Any = self.of.get(player)
        if battle is None or battle.leader is not player:
            return
        joiner = self._player(message.get("to"))
        if joiner is None:
            return
        ok = message.get("ok") is True and joiner not in self.of and len(battle.everyone) < MAX_PLAYERS
        reason = message.get("reason") if isinstance(message.get("reason"), str) else "They couldn't take you."
        if ok:
            battle.members.append(joiner)
            self.of[joiner] = battle
        joiner.conn.send({"t": "coop", "do": "answer", "ok": ok, "reason": None if ok else reason[:200],
                          "battle": battle.id, "from": {"id": player.id, "name": player.name}})

    def _send(self, player, message):
        battle: Any = self.of.get(player)
        data = message.get("data")
        if battle is None or battle.leader is not player or not isinstance(data, dict) or not _small(data):
            return
        to = message.get("to")
        for member in battle.members:
            if to is None or member.id == to:
                member.conn.send({"t": "coop", "do": "data", "from": player.id, "data": data})

    def _tell(self, player, message):
        battle: Any = self.of.get(player)
        data = message.get("data")
        if battle is None or battle.leader is player or not isinstance(data, dict) or not _small(data):
            return
        battle.leader.conn.send({"t": "coop", "do": "data", "from": player.id, "data": data})

    def _share(self, player, message):
        battle: Any = self.of.get(player)
        data = message.get("data")
        if battle is None or not isinstance(data, dict) or not _small(data, 512):
            return
        for other in battle.everyone:
            if other is not player:
                other.conn.send({"t": "coop", "do": "data", "from": player.id, "data": data, "shared": True})

    def _end(self, player, _message):
        self.ended(player)

    # --- Battles between players (14c) ---

    def _challenge(self, player, message):
        rules = self.server.rules
        target: Any = self._player(message.get("to"))
        refusal = None
        if not rules.pvp or rules.battles == "off":
            refusal = "Battles between players are off on this server."
        elif player.room is not None and "friendly" in self.server.atlas().no_battles.get(player.room, ()):
            refusal = NO_BATTLES["friendly"]   # (19f.3)
        elif not target or target is player:
            refusal = "There's no one like that to challenge."
        elif player in self.of:
            refusal = "You're in a battle already."
        elif target in self.of:
            refusal = f"{target.name} is in a battle right now."
        elif getattr(target, "editing", None) is not None:   # (16c.5)
            refusal = f"{target.name} is editing a room right now."
        elif getattr(target, "shopping", None) is not None:   # (16d)
            refusal = f"{target.name} is shopping right now."
        elif getattr(target, "trading", None) is not None:   # (16e)
            refusal = f"{target.name} is trading right now."
        elif getattr(target, "serious", None) is not None or getattr(player, "serious", None) is not None:   # (20.5a)
            refusal = "There's a serious fight to finish first."
        elif self.server.games.playing(player) or self.server.games.playing(target):   # (19f.3)
            refusal = "You're in a game right now." if self.server.games.playing(player) else f"{target.name} is in a game right now."
        elif player.room is None or target.room != player.room:
            refusal = f"You need to be in the same room as {target.name}."
        elif not target.agreed:
            refusal = f"{target.name} hasn't agreed to the rules yet."
        elif not isinstance(message.get("me"), dict) or not _small(message["me"], MAX_ME):
            refusal = "Couldn't challenge (your character didn't come through)."
        elif any(c[0] is player and c[1] is target for c in self.challenges.values()):
            refusal = f"You've challenged {target.name} already. Wait for an answer."
        if refusal:
            player.conn.send({"t": "coop", "do": "refused", "reason": refusal})
            return
        challenge_id = self.next_id
        self.next_id += 1
        self.challenges[challenge_id] = (player, target, message["me"], self.server_time())
        target.conn.send({"t": "coop", "do": "challenged", "challenge": challenge_id,
                          "from": {"id": player.id, "name": player.name}})
        player.conn.send({"t": "coop", "do": "challenge_sent", "to": {"id": target.id, "name": target.name}})

    def _accept(self, player, message):
        challenge = self.challenges.pop(message.get("challenge"), None)
        refusal = None
        challenger: Any = None
        their: Any = None
        if challenge is None or challenge[1] is not player:
            refusal = "That challenge isn't there any more."
        else:
            challenger, _target, their, when = challenge
            if self.server_time() - when > CHALLENGE_TIME:
                refusal = "That challenge has expired."
            elif challenger.status != "joined" or challenger.conn.closed:
                refusal = f"{challenger.name} isn't here any more."
            elif challenger in self.of or player in self.of or getattr(challenger, "serious", None) is not None \
                    or getattr(player, "serious", None) is not None:   # (20.5a)
                refusal = "One of you is in a battle already."
            elif not self.server.rules.pvp or self.server.rules.battles == "off":
                refusal = "Battles between players are off on this server."
            elif not isinstance(message.get("me"), dict) or not _small(message["me"], MAX_ME):
                refusal = "Couldn't accept (your character didn't come through)."
        if refusal:
            player.conn.send({"t": "coop", "do": "refused", "reason": refusal})
            return
        battle = Battle(self.next_id, challenger, coop=False, duel=True)
        self.next_id += 1
        battle.members.append(player)
        self.battles[battle.id] = battle
        self.of[challenger] = self.of[player] = battle
        rules = self.server.rules   # own attacks: fitted to the host's limits, once, for both
        limits = Limits.of(rules)
        mine, allowed = message["me"], rules.own_attacks

        def fitted():
            return fit_me(their, limits, allowed), fit_me(mine, limits, allowed)
        if isinstance(their, dict) and their.get("own") or mine.get("own"):   # (20.5b: on the side, it can take a while)
            self.preparing.append((Soon(fitted), battle))
        else:
            self._begin_duel(battle, *fitted())

    def tick(self):
        """(20.5b) Every server tick: friendly battles that are ready."""
        for entry in [e for e in self.preparing if e[0].done]:
            self.preparing.remove(entry)
            soon, battle = entry
            if self.battles.get(battle.id) is not battle or not battle.members:
                continue   # (somebody left in the meantime)
            if soon.result is None:
                self.left(battle.leader)
                continue
            self._begin_duel(battle, *soon.result)

    @staticmethod
    def _begin_duel(battle, their, mine):
        challenger, player = battle.leader, battle.members[0]
        challenger.conn.send({"t": "coop", "do": "duel", "battle": battle.id, "lead": True, "you": their,
                              "opponent": {"id": player.id, "name": player.name, "me": mine}})
        player.conn.send({"t": "coop", "do": "duel", "battle": battle.id, "lead": False, "you": mine,
                          "opponent": {"id": challenger.id, "name": challenger.name, "me": their}})

    def _decline(self, player, message):
        challenge: Any = self.challenges.get(message.get("challenge"))
        if challenge is None or challenge[1] is not player:
            return
        del self.challenges[message["challenge"]]
        why = {"why": "versions"} if message.get("why") == "versions" else {}
        challenge[0].conn.send(dict({"t": "coop", "do": "declined", "by": player.name}, **why))

    def _result(self, player, message):
        battle: Any = self.of.get(player)
        if battle is None or not battle.duel or battle.leader is not player or not battle.members:
            return
        other = battle.members[0]
        winner = message.get("winner")
        how = message.get("how")
        if how == "draw":
            text = f"{player.name} and {other.name} called their friendly battle a draw."
        elif winner in (player.id, other.id):
            won, lost = (player, other) if winner == player.id else (other, player)
            text = (f"{lost.name} gave up a friendly battle against {won.name}." if how == "gave_up"
                    else f"{won.name} won a friendly battle against {lost.name}!")
        else:
            return
        self._announce(player, text)

    def _announce(self, player, text):
        chat = self.server.chat
        chat.send_to(chat.line("system", text=text), chat.in_room(player))

    @staticmethod
    def server_time():
        return time.monotonic()

    def _leave(self, player, _message):
        self.left(player)

    # --- Someone going ---

    def left(self, player):
        """Out of their battle: leaving it, the game, or the server."""
        for key, challenge in list(self.challenges.items()):
            if player in challenge[:2]:
                del self.challenges[key]
        battle = self.of.pop(player, None)
        if battle is None:
            return
        if battle.duel:
            other: Any = next((p for p in battle.everyone if p is not player), None)
            if other is not None and other.status == "joined":
                self._announce(other, f"{player.name} left their friendly battle with {other.name}.")
        if battle.leader is player:
            for member in battle.members:
                self.of.pop(member, None)
                member.conn.send({"t": "coop", "do": "cancel", "reason": LEFT_REASON})
            self._close(battle)
            return
        if player in battle.members:
            battle.members.remove(player)
            battle.leader.conn.send({"t": "coop", "do": "left", "id": player.id})

    def ended(self, player):
        """The leader's battle is over (it told its members already)."""
        battle: Any = self.of.get(player)
        if battle is not None and battle.leader is player:
            for member in battle.members:
                self.of.pop(member, None)
            self.of.pop(player, None)
            self._close(battle)

    def _close(self, battle):
        self.battles.pop(battle.id, None)
        for other in battle.invited:
            if other.status == "joined" and other not in battle.members:
                other.conn.send({"t": "coop", "do": "closed", "battle": battle.id})

    def _player(self, player_id) -> Any:
        return next((p for p in self.server.players.values() if p.id == player_id and p.status == "joined"), None)


def _small(data, limit=MAX_DATA):
    try:
        return len(json.dumps(data)) <= limit
    except (TypeError, ValueError):
        return False
