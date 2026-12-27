"""(20a) Parties on a server: players who stay together. They walk in a line behind their
leader and go through doors with them, start battles together, share the talks and cutscenes a
world's maker marks for the whole party, and have a chat of their own.

    parties = Parties(server)
    parties.on_message(player, m)    # {"t": "party", "do": ...} from a game
    parties.entered(player, before)  # they came into a room (from the room `before`, or None)
    parties.leaving(player)          # they left the server: out of their party
    parties.tick()                   # invites nobody answered run out
    parties.of.get(player)           # the Party they're in, or None

A party is up to MAX_PARTY players. Whoever invites first leads; when the leader leaves,
whoever joined next does. A party down to one ends. Every other member is FOLLOWING (their own
game walks them behind the leader, and they go through doors with them) or DETACHED (walking by
themselves, staying when the leader changes rooms). Its mode is "leader" (Authoritative: the
leader picks in shared talks, seeing what the members want) or "vote" (Democratic: most votes).

From games ({"t": "party", "do": ...}):
    invite {to}              ask a player along (/party Name does the same)
    answer {invite, yes, why}   why: "nobody" if they take no invites, "busy"
    leave / kick {id} / lead {id} / mode {mode}    the last three: the leader only
    follow {on}              behind the leader, or walking by yourself
    vitals {lv, hp, max_hp}  yours, for the party screen
    slot {owner, id, on}     (20b, the leader) this companion comes along, or waits in reserve
To games:
    state {party}            the party as it is now ({leader, mode, members: [{id, name,
                             following, lv, hp, max_hp, crew}]}), or null: in none; (20b)
                             "slots": [[player, companion], ...] come along, in the places left
    asked {invite, from: {id, name}, party} / dropped {invite}
    sent {name} / declined {name, why} / refused {why} / note {text}
    come {room, x, y, facing}   the leader you follow went to another room: go there too

Shared talks. The game of the leader (or, if they aren't free, of whoever started it) runs the
script; the server says who's in it and passes along what they see (partyplay.py has it all):
    want {room, thing}       a member started one: could the leader's game run it?
        to the leader: want {from, room, thing};  their answer: take {to, ok}, passed on
    begin {}                 the one running it. To them: with {ids}; to the others: begin {from}
    step {data}              what happened, for the others (to them: step {from, data})
    vote {n, pick}           a choice someone wants (to everyone else in it: vote {from, n, pick})
    end {}                   it's over (to the others: end); gone {id} to the one running it
                             when someone in it left

The rules' "parties": false turns them off (serverrules.py); so does a game too old for them.
"""
import json
import time
from typing import Any

from chat import Command
from versions import has as version_has

MAX_PARTY = 3
INVITE_TIME = 60.0      # seconds an invite waits for an answer
ASK_AGAIN = 30.0        # seconds after a decline before asking the same player again
MAX_STEP = 8 * 1024     # bytes of one step of a shared talk (JSON) at most
MODES = ("leader", "vote")
MODE_NAMES = {"leader": "Authoritative", "vote": "Democratic"}


class Party:
    def __init__(self, leader):
        self.leader = leader
        self.members = [leader]     # Players, in the order they joined
        self.following = set()      # those behind the leader
        self.coming = set()         # those following who haven't come through the leader's last door yet
        self.mode = "leader"
        self.talk: Any = None       # a shared talk going on: (who runs it, [the others in it])
        self.picks = []             # (20b) companions the leader wants along, newest first: [(owner, id)]
        self.benched = set()        # (20b) ...and those they put in reserve

    def line(self):
        """Those who follow, in their order behind the leader."""
        return [p for p in self.members if p in self.following]


class Parties:
    def __init__(self, server):
        self.server = server
        self.of: Any = {}       # Player -> Party
        self.invites: Any = {}  # invite id -> (who asked, who's asked, when)
        self.declined = {}      # (asker's player id, asked's) -> when
        self.vitals = {}        # Player -> (lv, hp, max_hp)
        self.kept: Any = {}     # (20.5b) who left in the middle of a serious fight: (player's id, character's id) -> (their Party, led it)
        self.next_id = 1
        for command in (
                Command("party", self._party_command, "/party Name", "invite someone to the party; also /party leave, "
                        "/party kick Name, /party lead Name", talk=False, allowed=self._allowed),
                Command("p", self._chat, "/p text", "to the party only", allowed=self._allowed),
                Command("follow", self._follow_command, "/follow", "walk behind the party's leader; /follow off to stop",
                        talk=False, allowed=self._allowed)):
            server.chat.add(command)

    def _allowed(self, _player):
        return self.server.rules.parties

    @staticmethod
    def _send(player, action, **fields):
        player.conn.send(dict({"t": "party", "do": action}, **fields))

    def _refuse(self, player, why):
        self._send(player, "refused", why=why)

    def _player(self, pid) -> Any:
        return next((p for p in self.server.players.values() if p.id == pid and p.status == "joined"), None)

    # --- What games ask ---

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None:
            handler(player, message)

    def _on_invite(self, player, message):
        target = self._player(message.get("to"))
        if target is None:
            self._refuse(player, "There's no one like that here.")
        else:
            self.invite(player, target)

    def invite(self, player, target):
        party = self.of.get(player)
        now = time.monotonic()
        why = None
        if not self.server.rules.parties:
            why = "Parties are off on this server."
        elif target is player:
            why = "A party needs someone else too."
        elif party is not None and party.leader is not player:
            why = f"Only the leader ({party.leader.name}) can invite."
        elif party is not None and target in party.members:
            why = f"{target.name} is in the party already."
        elif party is not None and len(party.members) >= MAX_PARTY:
            why = f"The party is full ({MAX_PARTY} players)."
        elif target in self.of:
            why = f"{target.name} is in another party."
        elif not target.agreed:
            why = f"{target.name} hasn't agreed to the rules yet."
        elif not version_has(target.version, "parties"):
            why = f"{target.name}'s version of the game doesn't have parties."
        elif self.server.mod.mute_note(player):
            why = self.server.mod.mute_note(player)
        elif any(a is player and b is target for a, b, _when in self.invites.values()):
            why = f"{target.name} has been asked already."
        elif now - self.declined.get((player.player_id, target.player_id), -ASK_AGAIN) < ASK_AGAIN:
            why = f"{target.name} just said no. Ask again a bit later."
        if why:
            self._refuse(player, why)
            return
        invite_id, self.next_id = self.next_id, self.next_id + 1
        self.invites[invite_id] = (player, target, now)
        self._send(target, "asked", invite=invite_id, **{"from": {"id": player.id, "name": player.name}},
                   party=[p.name for p in party.members] if party is not None else [player.name])
        self._send(player, "sent", name=target.name)

    def _on_answer(self, player, message):
        invite = self.invites.get(message.get("invite"))
        if invite is None or invite[1] is not player:
            self._refuse(player, "That invite isn't there any more.")
            return
        del self.invites[message["invite"]]
        asker = invite[0]
        if message.get("yes") is not True:
            why = message.get("why") if message.get("why") in ("nobody", "busy") else None
            if why is None:
                self.declined[(asker.player_id, player.player_id)] = time.monotonic()
            self._send(asker, "declined", name=player.name, why=why)
            return
        party = self.of.get(asker)
        why = None
        if asker.status != "joined" or asker.conn.closed:
            why = f"{asker.name} isn't here any more."
        elif player in self.of:
            why = "Already in a party."
        elif not self.server.rules.parties:
            why = "Parties are off on this server."
        elif party is not None and (party.leader is not asker or len(party.members) >= MAX_PARTY):
            why = "That party is full." if party.leader is asker else f"{asker.name} doesn't lead that party any more."
        if why:
            self._refuse(player, why)
            return
        if party is None:
            party = self.of[asker] = Party(asker)
        party.members.append(player)
        self.of[player] = party
        if player.room is not None and player.room == asker.room:
            party.following.add(player)
        self._note(party, f"{player.name} joined the party.")
        self._changed(party)

    def _on_leave(self, player, _message=None):
        party = self.of.get(player)
        if party is not None:
            self._out(party, player, f"{player.name} left the party.", "Out of the party.")

    def _led(self, player) -> Any:
        """The party this player leads, or None (and they're told)."""
        party = self.of.get(player)
        if party is None:
            self._refuse(player, "Not in a party.")
        elif party.leader is not player:
            self._refuse(player, f"Only the leader ({party.leader.name}) can do that.")
        else:
            return party
        return None

    def _on_kick(self, player, message):
        party = self._led(player)
        target: Any = next((p for p in party.members if p.id == message.get("id") and p is not player), None) if party else None
        if target is not None:
            self._out(party, target, f"{target.name} was taken out of the party.",
                      f"Taken out of the party by {player.name}.")

    def _on_lead(self, player, message):
        party = self._led(player)
        target: Any = next((p for p in party.members if p.id == message.get("id") and p is not player), None) if party else None
        if target is not None:
            self._new_leader(party, target)
            self._changed(party)

    def _on_mode(self, player, message):
        party = self._led(player)
        if party is not None and message.get("mode") in MODES and message["mode"] != party.mode:
            party.mode = message["mode"]
            self._note(party, f"The party is {MODE_NAMES[party.mode]} now: "
                       + ("everyone votes on choices." if party.mode == "vote" else "the leader picks."))
            self._changed(party)

    def _on_follow(self, player, message):
        party = self.of.get(player)
        if party is None:
            self._refuse(player, "Not in a party.")
        elif message.get("on") is not True:
            party.coming.discard(player)
            if player in party.following:
                party.following.discard(player)
                self._changed(party)
        elif party.leader is player:
            self._refuse(player, "The leader can't follow: the others walk behind them.")
        elif player.room != party.leader.room or player.room is None:
            where = str(party.leader.room or "another room").replace("_", " ").title()
            self._refuse(player, f"{party.leader.name} is somewhere else ({where}).")
        elif player not in party.following:
            party.following.add(player)
            self._changed(party)

    def _on_slot(self, player, message):
        """(20b) The leader says which companions take the places left."""
        party = self._led(player)
        owner = next((p for p in party.members if p.id == message.get("owner")), None) if party else None
        cid = message.get("id")
        if owner is None or not self.server.companions.has(owner, cid):
            return
        key = (owner, cid)
        party.picks = [k for k in party.picks if k != key]
        party.benched.discard(key)
        if message.get("on") is True:
            party.picks.insert(0, key)
        else:
            party.benched.add(key)
        self._changed(party)

    def slots(self, party):
        """(20b) [(player, companion's id)] who come along: the leader's picks first, then the
        leader's own, then the others', while there's room. The same one twice only if the
        world (or the server's rules) shows both."""
        crews, who, rules = self.server.companions.crews, self.server.companions.who, self.server.rules
        if not rules.companions:
            return []
        order = [k for k in party.picks if k[0] in party.members]
        for player in [party.leader] + [p for p in party.members if p is not party.leader]:
            order += [(player, c["id"]) for c in crews.get(player, ()) if not c["reserve"] and (player, c["id"]) not in order]
        out = []
        for player, cid in order:
            if not self.server.companions.has(player, cid):
                continue
            its = who(player, cid)   # (20c: two players' own are never the same one)
            twice = its.own or (rules.companion_twice if rules.companion_twice is not None else its.twice)
            if (player, cid) in party.benched \
                    or (not twice and cid in [c for _p, c in out]):
                continue
            out.append((player, cid))
        return out[:max(0, MAX_PARTY - len(party.members))]

    def crew_changed(self, player):
        """(20b) A player's companions changed: the party screen, and who comes along."""
        if player in self.of:
            self._changed(self.of[player])

    def _on_vitals(self, player, message):
        values = tuple(message.get(k) for k in ("lv", "hp", "max_hp"))
        if all(type(v) is int and -999_999 <= v <= 999_999 for v in values) and self.vitals.get(player) != values:
            self.vitals[player] = values
            if player in self.of:
                self._changed(self.of[player])

    # --- Commands ---

    def _party_command(self, player, rest, _face):
        reply = self.server.chat.reply
        word, _, name = rest.partition(" ")
        word, party = word.lower(), self.of.get(player)
        if not rest:
            if party is None:
                reply(player, "Not in a party. Type /party and a name to invite someone.")
            else:
                reply(player, f"The party ({MODE_NAMES[party.mode]}): " + ", ".join(
                    p.name + (" (leads)" if p is party.leader else " (following)" if p in party.following else " (detached)")
                    for p in party.members))
        elif word == "leave" and not name:
            if party is None:
                reply(player, "Not in a party.")
            self._on_leave(player)
        elif word in ("vote", "democratic", "authoritative") and not name:
            self._on_mode(player, {"mode": "leader" if word == "authoritative" else "vote"})
        elif word in ("kick", "lead") and name:
            target, _rest = self.server.chat.named(player, name, party.members if party is not None else [])
            if target is None:
                reply(player, "No one in the party goes by that name." if party is not None else "Not in a party.")
            else:
                getattr(self, f"_on_{word}")(player, {"id": target.id})
        else:
            joined = [p for p in self.server.players.values() if p.status == "joined"]
            target, _rest = self.server.chat.named(player, rest, joined)
            if target is None:
                reply(player, "No one here goes by that name.")
            else:
                self.invite(player, target)

    def _follow_command(self, player, rest, _face):
        self._on_follow(player, {"on": rest.strip().lower() != "off"})

    def _chat(self, player, rest, _face):
        """/p: a line only the party gets."""
        chat, party = self.server.chat, self.of.get(player)
        if party is None:
            chat.reply(player, "Not in a party.")
        elif not rest:
            chat.reply(player, "Type /p and then what to say to the party.")
        else:
            chat.send_to(chat.line("party", player, text=rest), party.members)

    # --- The party changing ---

    def _note(self, party, text, skip=None):
        for member in party.members:
            if member is not skip:
                self._send(member, "note", text=text)

    def _changed(self, party):
        """Everyone in it gets the party as it is now."""
        line = party.line()
        members = []
        for p in party.members:
            lv, hp, max_hp = self.vitals.get(p, (1, 0, 0))
            members.append({"id": p.id, "name": p.name, "following": p in party.following,
                            "place": line.index(p) + 1 if p in line else 0, "lv": lv, "hp": hp, "max_hp": max_hp,
                            "crew": self.server.companions.crews.get(p, [])})   # (20b)
        state = {"leader": party.leader.id, "mode": party.mode, "members": members,
                 "slots": [[p.id, cid] for p, cid in self.slots(party)]}   # (20b)
        for member in party.members:
            self._send(member, "state", party=state)

    def _new_leader(self, party, leader):
        party.leader = leader
        party.following.discard(leader)
        party.following = {p for p in party.following if p.room == leader.room}
        party.coming.clear()
        for member in party.members:
            self._send(member, "note", text=f"{leader.name} leads the party now.")

    def _out(self, party, player, others_text, own_text):
        if party.talk is not None:
            self._out_of_talk(party, player)
        self.server.serious.left_party(player)   # (20.5b: a fight they were agreeing on together)
        party.members.remove(player)
        party.following.discard(player)
        party.coming.discard(player)
        self.of.pop(player, None)
        if player.status == "joined" and not player.conn.closed:
            self._send(player, "state", party=None)
            self._send(player, "note", text=own_text)
        self._note(party, others_text)
        if len(party.members) < 2:
            for member in party.members:
                self.of.pop(member, None)
                self._send(member, "state", party=None)
                self._send(member, "note", text="The party is over.")
            return
        if party.leader is player:
            self._new_leader(party, party.members[0])
        self._changed(party)

    # --- The world around them ---

    def entered(self, player, before):
        """They came into a room: those who follow them go there too."""
        party = self.of.get(player)
        if party is None:
            return
        leader = party.leader
        if leader is player:
            for member in party.line():
                if member.room == player.room:
                    party.coming.discard(member)
                elif member.room is None or (member.room != before and before is not None and member not in party.coming):
                    party.following.discard(member)   # (they weren't with them)
                else:
                    self._come(party, member)
        elif player in party.following:
            if player.room == leader.room:
                party.coming.discard(player)
            elif player in party.coming:   # (the leader has gone through another door meanwhile)
                self._come(party, player)
            else:
                party.following.discard(player)
        if party.talk is not None and party.talk[0] is player:   # a shared cutscene goes somewhere: everyone in it does
            for member in party.talk[1]:
                if member.room != player.room and member not in party.following:
                    self._come(party, member, player)
        self._changed(party)

    def _come(self, party, member, to=None):
        to = to or party.leader
        if to is party.leader:
            party.coming.add(member)
        self._send(member, "come", room=to.room, x=to.x, y=to.y, facing=to.facing)

    def with_leader(self, player):
        """The other party members in a player's room, free to join in something."""
        party = self.of.get(player)
        if party is None or player.room is None:
            return []
        return [p for p in party.members if p is not player and p.room == player.room and self.free(p)]

    def free(self, player):
        return player.agreed and not player.battle and player not in self.server.coop.of and all(
            getattr(player, key) is None for key in ("editing", "shop", "shopping", "trading", "spot", "serious")) \
            and not self.server.games.playing(player)

    # (20.5b) Serious fights

    def keep_place(self, player):
        """Their connection went in the middle of a serious fight: when they're back in it, they're back in the party."""
        party = self.of.get(player)
        if party is not None:
            self.kept[(player.player_id, player.character["id"])] = party, party.leader is player, [p for p in party.members if p is not player]

    def back_again(self, player):
        """They're back in their fight. Their party may be over by now, when it was the two of them."""
        party, led, mates = self.kept.pop((player.player_id, player.character["id"]), (None, False, []))
        if party is None or player in self.of or not self.server.rules.parties:
            return
        there = [p for p in party.members if self.of.get(p) is party]
        if not there:
            mates = [p for p in mates if p.status == "joined" and p not in self.of]
            if not mates:
                return
            mode, party = party.mode, Party(mates[0])
            party.mode, party.members = mode, list(mates)
            for mate in mates:
                self.of[mate] = party
        elif len(there) >= MAX_PARTY:
            return
        party.members.append(player)
        self.of[player] = party
        if led:
            party.leader = player
        party.following = {p for p in party.members if p is not party.leader and p.room is not None and p.room == party.leader.room}
        self._note(party, f"{player.name} is back in the party.", skip=player)
        self._changed(party)

    def sent_home(self, player):
        """They were finished in a serious fight, and wake up where they last saved: nobody follows them there, and
        nobody is waiting for them behind another door."""
        party = self.of.get(player)
        if party is None:
            return
        if party.leader is player:
            party.following.clear()
            party.coming.clear()
        else:
            party.following.discard(player)
            party.coming.discard(player)
        self._changed(party)

    def leaving(self, player):
        for key, (asker, asked, _when) in list(self.invites.items()):
            if player in (asker, asked):
                del self.invites[key]
                if asked is not player:
                    self._send(asked, "dropped", invite=key)
        party = self.of.get(player)
        if party is not None:
            self._out(party, player, f"{player.name} left the party.", "")
        self.vitals.pop(player, None)

    def rules_changed(self):
        """Parties were turned off: they end."""
        if self.server.rules.parties:
            for party in set(self.of.values()):
                self._changed(party)   # (20b: companions may have been turned off, or on)
            return
        for party in set(self.of.values()):
            for member in party.members:
                self._out_of_talk(party, member)
                self._send(member, "state", party=None)
                self._send(member, "note", text="Parties were turned off on this server.")
        self.of.clear()
        for key, (_asker, asked, _when) in self.invites.items():
            self._send(asked, "dropped", invite=key)
        self.invites.clear()

    def tick(self):
        now = time.monotonic()
        for key, (asker, asked, when) in list(self.invites.items()):
            if now - when > INVITE_TIME:
                del self.invites[key]
                self._send(asked, "dropped", invite=key)
                self._send(asker, "declined", name=asked.name, why="time")
        self.declined = {k: t for k, t in self.declined.items() if now - t < ASK_AGAIN}

    # --- Shared talks (partyplay.py) ---

    def _on_want(self, player, message):
        """A member started a talk for the whole party: the leader's game may run it."""
        party = self.of.get(player)
        room, thing = message.get("room"), message.get("thing")
        if party is None or not isinstance(thing, str) or len(thing) > 100:
            return
        leader = party.leader
        if leader is player or party.talk is not None or room != player.room or leader not in self.with_leader(player):
            self._send(player, "take", ok=False)
            return
        self._send(leader, "want", room=room, thing=thing, **{"from": player.id})

    def _on_take(self, player, message):
        party = self.of.get(player)
        if party is not None and party.leader is player:
            asker: Any = next((p for p in party.members if p.id == message.get("to")), None)
            if asker is not None:
                self._send(asker, "take", ok=message.get("ok") is True)

    def _on_begin(self, player, _message):
        party = self.of.get(player)
        others = []
        if party is not None:
            if party.talk is not None and party.talk[0] is player:
                self._on_end(player, None)
            if party.talk is None:
                # (those who follow are on their way here when a room's own talk starts as the leader comes in)
                others = [p for p in party.members if p is not player and self.free(p) and (
                    p.room == player.room or (party.leader is player and p in party.following))]
        if others:
            party.talk = (player, others)
            for other in others:
                self._send(other, "begin", **{"from": player.id})
        self._send(player, "with", ids=[p.id for p in others])

    def _talk(self, player) -> Any:
        """(the one running it, the others) of the shared talk this player is in, or None."""
        party = self.of.get(player)
        if party is None or party.talk is None or (player is not party.talk[0] and player not in party.talk[1]):
            return None
        return party.talk

    def _on_step(self, player, message):
        talk, data = self._talk(player), message.get("data")
        if talk is None or talk[0] is not player or not isinstance(data, dict):
            return
        try:
            if len(json.dumps(data)) > MAX_STEP:
                return
        except (TypeError, ValueError):
            return
        for other in talk[1]:
            self._send(other, "step", data=data, **{"from": player.id})

    def _on_vote(self, player, message):
        talk = self._talk(player)
        n, pick = message.get("n"), message.get("pick")
        if talk is None or type(n) is not int or not (pick is None or type(pick) is int and 0 <= pick < 8):
            return
        for other in [talk[0]] + talk[1]:
            if other is not player:
                self._send(other, "vote", n=n, pick=pick, **{"from": player.id})

    def _on_end(self, player, _message):
        party = self.of.get(player)
        if party is not None and party.talk is not None and party.talk[0] is player:
            for other in party.talk[1]:
                self._send(other, "end")
            party.talk = None

    def _out_of_talk(self, party, player):
        if party.talk is None:
            return
        runs, others = party.talk
        if runs is player:
            self._on_end(player, None)
        elif player in others:
            others.remove(player)
            self._send(player, "end")
            self._send(runs, "gone", id=player.id)
