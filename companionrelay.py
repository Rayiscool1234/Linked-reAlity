"""(20b) Companions on a server: who has which walking behind them, what they say, and players
acting as them. The game's side is companionplay.py; the companions themselves, companions.py.

    relay = CompanionRelay(server)
    relay.on_message(player, m)     # {"t": "companion", "do": ...} from a game
    relay.left_room(player)         # they went to another room, or left the server
    relay.acted(player, who)        # the Acted they speak as (chat.py), or None
    relay.crews[player]             # what they have with them: [{id, lv, hp, max_hp, reserve}]

Each game works out where companions are from its players' own steps, so the server only says
who has whom ("crew" in a player's snapshot: [[id, how far behind], ...]).

From games ({"t": "companion", "do": ...}):
    mine {list}              everyone they have with them, reserve too (for the party screen)
    along {crew}             who's walking behind them now, and how many steps behind
    say {id, n}              theirs makes comment number n (its words are in the world)
    walk {owner, id, path, seconds, run, curve, facing} / home {owner, id}
                             a script walks one (theirs, or their party's), and it's over
    act {owner, id, on}      be someone's companion: speak and walk as them (yours, one lent to
                             you, or any if you're staff)
    move {x, y, facing, walking, running}      where the one you act as is
    lend {id, to, on}        let another player act as yours (/lend Name Player does the same)
To games:
    crew {id, crew}   say {owner, id, n}   walk {owner, id, ...}   home {owner, id}
    acting {owner, id, by, x, y, facing}       by: who acts as them now, or null
    moved {owner, id, x, y, facing, walking, running}
    lent {owner, id, on}     someone lets you act as theirs, or doesn't any more ("to": you let them)
    note {text}
The rules' "companions": {"on": false} turns them off.
"""
import math
import time
from typing import Any

from chat import Command
from companions import MAX_COMMENTS, MAX_WITH_YOU
from netproto import FACINGS

MAX_ALONG = 4
MAX_BEHIND = 8
MAX_PATH = 32
MOVE_SLACK = 24
RUN_SPEED = 150            # overworld.RUN_SPEED
STAFF = ("owner", "admin", "moderator")
CURVES = ("linear", "in", "out", "in_out", "back", "bounce", "elastic", "steps")


class Acted:
    """A companion someone is being: whose, which, and where it is."""

    def __init__(self, owner, who, actor, x, y, facing):
        self.owner, self.who, self.actor = owner, who, actor
        self.x, self.y, self.facing = x, y, facing
        self.moved_at = time.monotonic()

    @property
    def name(self):
        return self.who.name


class CompanionRelay:
    def __init__(self, server):
        self.server = server
        self.book = server.world.companions()
        self.crews: Any = {}      # Player -> [{id, lv, hp, max_hp, reserve}]
        self.acting: Any = {}     # (owner, id) -> Acted
        self.lent: Any = {}       # (owner, id) -> {Players who may act as them}
        server.chat.add(Command("lend", self._lend_command, "/lend Name Player", "let someone act as a companion; /lend Name off to stop",
                                talk=False, allowed=lambda player: bool(self.crews.get(player))))

    @staticmethod
    def _send(player, action, **fields):
        player.conn.send(dict({"t": "companion", "do": action}, **fields))

    def _tell_room(self, player, action, also=False, **fields):
        for other in self._in(player.room):
            if also or other is not player:
                self._send(other, action, **fields)

    def _in(self, room_id):
        return [p for p in self.server.players.values() if p.status == "joined" and p.room == room_id and room_id is not None]

    def _known(self, cid):
        return isinstance(cid, str) and cid in self.book

    def _player(self, pid) -> Any:
        return next((p for p in self.server.players.values() if p.id == pid and p.status == "joined"), None)

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None and (self.server.rules.companions or action in ("mine", "along")):
            handler(player, message)

    # --- Who has whom ---

    def _on_mine(self, player, message):
        crew = []
        for item in message["list"][:MAX_WITH_YOU] if isinstance(message.get("list"), list) else ():
            if isinstance(item, dict) and self._known(item.get("id")) and item["id"] not in [c["id"] for c in crew]:
                crew.append({"id": item["id"], "reserve": item.get("reserve") is True,
                             **{k: item[k] if type(item.get(k)) is int and 0 <= item[k] <= 999_999 else 0 for k in ("lv", "hp", "max_hp")}})
        if crew != self.crews.get(player, []):
            self.crews[player] = crew
            self.server.parties.crew_changed(player)

    def has(self, player, cid):
        return any(c["id"] == cid for c in self.crews.get(player, ()))

    def _on_along(self, player, message):
        crew = []
        for item in message["crew"][:MAX_ALONG] if isinstance(message.get("crew"), list) else ():
            if isinstance(item, list) and len(item) == 2 and self._known(item[0]) and self.has(player, item[0]) \
                    and type(item[1]) is int and 1 <= item[1] <= MAX_BEHIND:
                crew.append(item)
        if not self.server.rules.companions:
            crew = []
        if crew != player.crew:
            player.crew = crew
            for owner, cid in list(self.acting):
                if owner is player and cid not in [c[0] for c in crew]:
                    self._stop((owner, cid))
            self._tell_room(player, "crew", id=player.id, crew=crew)

    def _on_say(self, player, message):
        n = message.get("n")
        if self._along(player, message.get("id")) and type(n) is int and 0 <= n < MAX_COMMENTS:
            self._tell_room(player, "say", owner=player.id, id=message["id"], n=n)

    @staticmethod
    def _along(player, cid):
        return any(c[0] == cid for c in player.crew)

    def _on_walk(self, player, message):
        """A script in their game walks a companion of theirs."""
        path = message.get("path")
        room = self.server.rooms.get(player.room)
        owner = self._walked(player, message)
        if room is None or owner is None or not isinstance(path, list) or not 1 <= len(path) <= MAX_PATH:
            return
        for spot in path:
            if not (isinstance(spot, list) and len(spot) == 2 and all(_is_number(v) for v in spot) and room.contains(*spot)):
                return
        seconds = message.get("seconds")
        self._tell_room(player, "walk", owner=owner.id, id=message["id"], path=path,
                        seconds=max(0.0, min(30.0, seconds)) if _is_number(seconds) else None, run=message.get("run") is True,
                        curve=message.get("curve") if message.get("curve") in CURVES else "linear",
                        facing=message.get("facing") if message.get("facing") in FACINGS else None)

    def _on_home(self, player, message):
        owner = self._walked(player, message)
        if owner is not None:
            self._tell_room(player, "home", owner=owner.id, id=message["id"])

    def _walked(self, player, message) -> Any:
        """Whose companion a script in this player's game walks: theirs, or someone's in their party."""
        owner = self._player(message.get("owner", player.id))
        if owner is None or owner.room != player.room or not self._along(owner, message.get("id")):
            return None
        party = self.server.parties.of.get(player)
        return owner if owner is player or party is not None and owner in party.members else None

    # --- Being one ---

    def _may(self, player, owner, cid):
        return owner is player or player in self.lent.get((owner, cid), ()) or self.server.mod.role(player) in STAFF

    def _on_act(self, player, message):
        cid = message.get("id")
        owner: Any = self._player(message.get("owner"))
        if message.get("on") is not True:
            for key, acted in list(self.acting.items()):
                if acted.actor is player:
                    self._stop(key)
            return
        if owner is None or owner.room != player.room or not self._along(owner, cid):
            self._send(player, "note", text="That companion isn't here.")
            return
        why = None
        if not player.agreed:
            why = "Agree to the server's rules first."
        elif not self._may(player, owner, cid):
            why = f"{owner.name} hasn't lent {self.book.get(cid).name}. They can, with Z on another player, or /lend."
        elif (owner, cid) in self.acting:
            why = f"{self.acting[(owner, cid)].actor.name} is {self.book.get(cid).name} right now."
        elif player.battle or owner.battle:
            why = "Not during a battle."
        if why:
            self._send(player, "note", text=why)
            return
        self._on_act(player, {"on": False})
        acted = self.acting[(owner, cid)] = Acted(owner, self.book.get(cid), player, owner.x, owner.y, owner.facing)
        x, y = message.get("x"), message.get("y")
        if _is_number(x) and _is_number(y) and math.hypot(x - owner.x, y - owner.y) < 400 \
                and self.server.rooms[owner.room].contains(x, y):
            acted.x, acted.y = x, y
        self._say_acting((owner, cid), player.id, acted)
        self.server.log(f"[server] {player.name} acts as {owner.name}'s {acted.name}")

    def _say_acting(self, key, by, acted):
        owner, cid = key
        for other in set(self._in(owner.room)) | {owner, acted.actor}:
            if other.status == "joined" and not other.conn.closed:
                self._send(other, "acting", owner=owner.id, id=cid, by=by, x=acted.x, y=acted.y, facing=acted.facing)

    def _stop(self, key):
        acted = self.acting.pop(key, None)
        if acted is not None:
            self._say_acting(key, None, acted)

    def _on_move(self, player, message):
        key: Any = next((k for k, acted in self.acting.items() if acted.actor is player), None)
        if key is None:
            return
        acted, owner = self.acting[key], key[0]
        x, y, now = message.get("x"), message.get("y"), time.monotonic()
        room = self.server.rooms.get(owner.room)
        if room is None or not _is_number(x) or not _is_number(y) or not room.contains(x, y):
            return
        if math.hypot(x - acted.x, y - acted.y) > RUN_SPEED * min(1.0, now - acted.moved_at) * 1.5 + MOVE_SLACK:
            return
        acted.x, acted.y, acted.moved_at = x, y, now
        acted.facing = message["facing"] if message.get("facing") in FACINGS else acted.facing
        self._tell_room(player, "moved", owner=owner.id, id=key[1], x=x, y=y, facing=acted.facing,
                        walking=message.get("walking") is True, running=message.get("running") is True)

    def acted(self, player, who) -> Any:
        """The Acted a player speaks as: who = [owner's id, companion's id] as their game sent it."""
        if not (isinstance(who, list) and len(who) == 2):
            return None
        return next((acted for (owner, cid), acted in self.acting.items()
                     if acted.actor is player and owner.id == who[0] and cid == who[1]), None)

    # --- Lending ---

    def _on_lend(self, player, message):
        other, cid = self._player(message.get("to")), message.get("id")
        if other is None or other is player or not self._known(cid) or not self.has(player, cid):
            return
        self._lend(player, cid, other, message.get("on") is True)

    def _lend(self, player, cid, other, on):
        may, name = self.lent.setdefault((player, cid), set()), self.book.get(cid).name
        if on == (other in may):
            return
        if on:
            may.add(other)
        else:
            may.discard(other)
            if (player, cid) in self.acting and self.acting[(player, cid)].actor is other and not self._may(other, player, cid):
                self._stop((player, cid))
        self._send(other, "lent", owner=player.id, id=cid, on=on)
        self._send(player, "lent", owner=player.id, id=cid, to=other.id, on=on)
        self._send(other, "note", text=f"{player.name} {'lets' if on else 'no longer lets'} {other.name} act as {name}."
                   + (" It's on their row in the PARTY tab, and Z on them." if on else ""))
        self._send(player, "note", text=f"{other.name} {'can' if on else 'can' + chr(39) + 't'} act as {name}{'' if on else ' any more'}.")

    def _lend_command(self, player, rest, _face):
        reply = self.server.chat.reply
        mine = [self.book.get(c["id"]) for c in self.crews.get(player, ())]
        who = max((c for c in mine if rest.lower().startswith(c.name.lower())), key=lambda c: len(c.name), default=None)
        if who is None:
            reply(player, "Type /lend, a companion's name and a player's: " + ", ".join(c.name for c in mine))
            return
        name = rest[len(who.name):].strip()
        if name.lower() == "off":
            for other in list(self.lent.get((player, who.id), ())):
                self._lend(player, who.id, other, False)
            return
        other, _rest = self.server.chat.named(player, name, [p for p in self.server.players.values()
                                                             if p.status == "joined" and p is not player])
        if other is None:
            reply(player, "No one here goes by that name.")
        else:
            self._lend(player, who.id, other, True)

    # --- Coming and going ---

    def shown(self, player):
        """What a player's snapshot says about their companions: who's behind them, and who's being one."""
        acting = [[cid, acted.actor.id, acted.x, acted.y, acted.facing] for (owner, cid), acted in self.acting.items() if owner is player]
        return {**({"crew": player.crew} if player.crew else {}), **({"acting": acting} if acting else {})}

    def left_room(self, player):
        for key, acted in list(self.acting.items()):
            if player in (key[0], acted.actor):
                self._stop(key)

    def leaving(self, player):
        self.left_room(player)
        self.crews.pop(player, None)
        for key in list(self.lent):
            if key[0] is player:
                for other in self.lent.pop(key):
                    if other.status == "joined" and not other.conn.closed:
                        self._send(other, "lent", owner=player.id, id=key[1], on=False)
            else:
                self.lent[key].discard(player)

    def battle(self, player):
        """They're in a battle: no acting meanwhile."""
        self.left_room(player)

    def rules_changed(self):
        if not self.server.rules.companions:
            for key in list(self.acting):
                self._stop(key)
            for player in self.server.players.values():
                if player.crew:
                    player.crew = []
                    self._tell_room(player, "crew", id=player.id, crew=[])


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
