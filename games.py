"""(19f.3) Games on a server: the dodge contest, musical chairs, and hide and seek. Someone
starts one at its sign (a placed "game", placelib.py), others join there, and after a
countdown the server runs it.

What games send ({"t": "game", "do": ...}):
    look {room, sign}         what the sign shows: who's in, and the scoreboard
    start / join / go / leave {room, sign}   start one, join it, begin before the countdown
                              ends (who started it), leave it
    at {x, y, lives}          dodge: where your heart is (0 to 1 in the box)
    out {secs}                dodge: your heart is gone, that many seconds in
    sit {seat}                chairs: onto that seat
    as {look}                 hide: look like an object (null: like yourself)
    spot {spot}               hide: into a hiding spot (null: out of it)
    check {}                  hide, a seeker: what's in front of you

What the server sends back:
    sign {...}                the answer to look (and again when it changes)
    lobby {game, room, sign, left, names, starter}    who's in before it starts
    off {why}                 it won't start, or you're not in it any more
    begin {game, in, players, ...}      it starts in "in" seconds. dodge: seed, picks, lives.
                              hide: seekers, hide_for, seek_for, props, rooms
    hearts {at}  gone {id, secs}                 dodge
    music {seats, round, still}  stop {}  seated {seat, id}  early {}  round {out, left, still}
                              chairs. still: how long you may stand still while the music
                              plays; in round: they're out because they did
    seek {left}  found {id, by}  nothing {}  hidden {spot, look}                      hide
    over {winners, results, how, last}   and to a winner: won {game, flag}. hide: how is
                              "found" (everyone was) or "time"; last: who hid the longest

The dodge contest plays in everyone's own game from one seed (contest.py); the server keeps
the order they went out in. In the other two the server decides everything: who got a
seat, who stood still for too long, and who was found. Hide and seek: whoever is still hidden
when the time is up wins; if everyone is found first, whoever counted wins, and with two or
more hiders so does the one who hid the longest (19f.3 fix 2). While hide and seek runs, hiders have no name tag, whoever is in a
spot isn't sent to anyone, and the roster doesn't say which room a hider is in.

Winners go on the sign's scoreboard (games.json in the data folder) and get its flag, for
stories. No HP is lost, and there's no money or items in it.
"""
import math
import random
import re
import time
from typing import Any

from saves import read_json, write_json_atomic
from versions import has as version_has

KINDS = ("dodge", "chairs", "hide")
NAMES = {"dodge": "Dodge contest", "chairs": "Musical chairs", "hide": "Hide and seek"}
FEWEST = {"dodge": 1, "chairs": 2, "hide": 2}
MOST = 16
SIGNUP = 20.0             # seconds to join before it starts by itself
READY = 3.0               # the countdown once it starts
NEAR_SIGN = 80            # pixels from the sign to start or join
LIVES = 3
HEARTS_EVERY = 0.125
LONGEST = 600.0           # a dodge contest ends by itself after this long
MUSIC = (6.0, 13.0)       # seconds the music plays
SIT_TIME = 8.0            # ...and to find a seat after it stops
SEATED = 1.0              # every seat's taken: this long until it says who's out
BETWEEN = 3.5             # between two rounds
NEAR_SEAT = 64
HUG = 34                  # closer than this to a seat while the music plays, for HUG_TIME...
HUG_TIME = 1.5
HUG_WAIT = 1.0            # ...and you have to wait this long when it stops
STILL = 3.0               # (19f.3 fix 2) standing still this long while the music plays: out
STILL_SLACK = 0.25        # ...and a bit more, for a step that's still on its way here
STILL_START = 1.0         # ...and to get going when the music starts
LAST_LOOK = 2.0           # one left: this long to read why the other one is out
HIDE_TIME = 30.0
SEEK_TIME = 240.0
CHECK_EVERY = 0.35
REACH = 30                # how far in front of a seeker a check finds someone
NEAR_SPOT = 44
PROPS = ("pot", "bush", "crate", "stool")   # what a hider can look like, besides the world's decorations
MAX_SCORES = 200
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Game:
    def __init__(self, sign, starter, now):
        self.sign, self.kind = sign, sign.game
        self.key = (sign.room, sign.id)
        self.starter = starter
        self.players = [starter]      # everyone who's in it, in the order they came
        self.phase = "signup"
        self.until = now + SIGNUP     # when the phase ends
        self.began = 0.0
        self.alive = []               # still playing (hide: still hidden)
        self.results = []             # (player id, name, seconds, player) in the order they went out
        self.hearts = {}
        self.sent = 0.0
        self.names = {}


class Games:
    def __init__(self, server, data_dir):
        self.server = server
        self.path = data_dir / "games.json"
        self.running = {}             # (room, sign id) -> Game
        self.of = {}                  # player -> their Game
        self.rng = random.Random()
        try:
            data = read_json(self.path, 4 * 1024 * 1024)
        except (OSError, ValueError):
            data = {}
        self.scores = data if isinstance(data, dict) else {}

    # --- Helping hands ---

    @staticmethod
    def _send(player, do, /, **more):
        player.conn.send(dict({"t": "game", "do": do}, **more))

    def _all(self, game, do, /, **more):
        for player in game.players:
            self._send(player, do, **more)

    def _sign(self, message):
        room, sign = message.get("room"), message.get("sign")
        return self.server.atlas().signs.get((room, sign)) if isinstance(room, str) and isinstance(sign, str) else None

    def _rooms(self, sign):
        """Where hide and seek is played: the sign's area, or just its room."""
        atlas = self.server.atlas()
        return atlas.rooms_in(atlas.of(sign.room)) or {sign.room}

    def playing(self, player):
        """"dodge", "chairs", "hide" or None: what a player is in the middle of."""
        game: Any = self.of.get(player)
        return game.kind if game is not None and game.phase != "signup" else None

    def hiding(self, player):
        game: Any = self.of.get(player)
        return game is not None and game.kind == "hide" and game.phase != "signup" and player in game.alive

    def _tell_around(self, game, text):
        """A line in the chat of everyone in the sign's area who isn't in the game."""
        rooms = self._rooms(game.sign)
        for player in self.server.players.values():
            if player.status == "joined" and player.agreed and player.room in rooms and player not in game.players:
                self.server.chat.tell(player, text)

    # --- Messages ---

    def on_message(self, player, message):
        do = message.get("do")
        if do in ("look", "start", "join", "go", "leave"):
            sign = self._sign(message)
            if do == "leave":
                self._leave(player, "You left the game.")
                return None
            if sign is None:
                self._send(player, "off", why="That game isn't there any more.")
                return None
            return getattr(self, "_" + do)(player, sign)
        game: Any = self.of.get(player)
        if game is None or game.phase == "signup":
            return None
        act = {"dodge": {"at": self._at, "out": self._out}, "chairs": {"sit": self._sit},
               "hide": {"as": self._as, "spot": self._spot, "check": self._check}}[game.kind].get(do)
        if act is not None:
            act(player, game, message)
        return None

    def _look(self, player, sign):
        game: Any = self.running.get((sign.room, sign.id))
        info: dict = {"game": sign.game, "room": sign.room, "sign": sign.id, "title": sign.name or NAMES[sign.game],
                      "scores": self.board(sign), "phase": game.phase if game is not None else None}
        if game is not None:
            info.update(names=[p.name for p in game.players], left=max(0.0, game.until - time.monotonic()),
                        starter=game.starter.id, joined=player in game.players)
        why = self._why_not(player, sign)
        if why:
            info["why"] = why
        self._send(player, "sign", **info)

    def _why_not(self, player, sign):
        if not self.server.rules.games:
            return "Games are off on this server."
        if sign.game == "chairs" and not self.server.atlas().seats.get(sign.room):
            return "There are no seats in this room yet."
        if player.room != sign.room or math.hypot(player.x - sign.x, player.y - sign.y) > NEAR_SIGN:
            return "Come closer to the sign."
        busy = self.server.trades.is_busy(player, you=True)
        return busy

    def _start(self, player, sign):
        why = self._why_not(player, sign)
        game = self.running.get((sign.room, sign.id))
        if game is not None:
            return self._join(player, sign)
        if player in self.of:
            why = "You're in another game already."
        if why:
            self._send(player, "off", why=why)
            return None
        game = Game(sign, player, time.monotonic())
        self.running[game.key] = self.of[player] = game
        self._lobby(game)
        area = self.server.atlas().door_area(sign.room)
        self._tell_around(game, f"{player.name} is starting {NAMES[sign.game].lower()} in {area}! "
                          f"Press Z on the sign to join ({SIGNUP:.0f} seconds).")
        return None

    def _join(self, player, sign):
        game: Any = self.running.get((sign.room, sign.id))
        if game is None:
            return self._start(player, sign)
        if player in game.players:
            self._lobby(game)
            return None
        why = "It has started already: wait for the next one." if game.phase != "signup" else \
            "You're in another game already." if player in self.of else \
            f"It's full ({MOST} players)." if len(game.players) >= MOST else self._why_not(player, sign)
        if why:
            self._send(player, "off", why=why)
            return None
        game.players.append(player)
        self.of[player] = game
        self._lobby(game)
        return None

    def _go(self, player, sign):
        game: Any = self.running.get((sign.room, sign.id))
        if game is not None and game.phase == "signup" and player is game.starter:
            if len(game.players) < FEWEST[game.kind]:
                self._send(player, "lobby", note="It takes two to play.", **self._lobby_info(game))
                return
            self._begin(game)
        return

    @staticmethod
    def _lobby_info(game):
        return {"game": game.kind, "room": game.sign.room, "sign": game.sign.id, "starter": game.starter.id,
                "left": max(0.0, game.until - time.monotonic()), "names": [p.name for p in game.players]}

    def _lobby(self, game):
        self._all(game, "lobby", **self._lobby_info(game))

    def _leave(self, player, why=None):
        """Out of whatever they're in (they left, or went where it isn't played)."""
        game = self.of.pop(player, None)
        if game is None:
            return
        self._show_again(player)
        if why:
            self._send(player, "off", why=why)
        if game.phase == "signup":
            game.players.remove(player)
            if not game.players:
                self._end(game)
            else:
                if game.starter is player:
                    game.starter = game.players[0]
                self._lobby(game)
            return
        self._gone(game, player, time.monotonic() - game.began)
        game.players.remove(player)
        if game.kind == "hide" and player in game.seekers:
            game.seekers.remove(player)
        if not game.players:
            self._end(game)
        self.server.send_status(player)

    def leaving(self, player):
        """They left the server."""
        self._leave(player)

    def entered(self, player):
        """They're in another room now."""
        game: Any = self.of.get(player)
        if game is None:
            return
        if game.kind == "hide" and player.room in self._rooms(game.sign):
            player.spot = None
            return
        self._leave(player, "You left the game." if game.phase == "signup" or game.kind != "hide" else
                    "You left the area, so you're out.")

    # --- Starting and ending ---

    def _begin(self, game):
        now = time.monotonic()
        game.phase, game.began = "ready", now + READY
        game.until = game.began
        game.alive = list(game.players)
        people = [{"id": p.id, "name": p.name, "soul": p.soul} for p in game.players]
        game.names = {p.id: p.name for p in game.players}
        more = {}
        if game.kind == "dodge":
            game.seed = self.rng.randrange(1, 2 ** 31)
            more = {"seed": game.seed, "picks": game.sign.patterns, "lives": LIVES}
        elif game.kind == "hide":
            count = 1 + len(game.players) // 7
            game.seekers = self.rng.sample(game.players, min(count, len(game.players) - 1))
            game.alive = [p for p in game.players if p not in game.seekers]
            game.counted, game.hiders = list(game.seekers), len(game.alive)
            game.checked = {}
            more = {"seekers": [p.id for p in game.seekers], "hide_for": HIDE_TIME, "seek_for": SEEK_TIME,
                    "props": list(PROPS), "rooms": sorted(self._rooms(game.sign))}
        else:
            game.round, game.taken, game.active, game.near = 0, {}, [], {}
        self._all(game, "begin", game=game.kind, players=people, room=game.sign.room, sign=game.sign.id,
                  **{"in": READY}, **more)
        for player in game.players:
            self.server.send_status(player)
        self.server.send_roster()

    def _win(self, game, winners, **more):
        """It's over: the scoreboard, the winners' flag, and everyone's told."""
        game.phase, game.until = "over", time.monotonic()
        board = self.scores.setdefault(f"{game.sign.room}/{game.sign.id}", {})
        results = [{"id": pid, "name": name, "t": round(t, 1)} for pid, name, t, _p in reversed(game.results)]
        for player in list(game.players):
            entry = board.setdefault(player.player_id, {"name": player.name, "wins": 0, "best": 0})
            entry["name"] = player.name
            lasted = next((r["t"] for r in results if r["id"] == player.id), 0)
            if game.kind == "dodge" and lasted > entry.get("best", 0):
                entry["best"] = lasted
            if player in winners and len(game.names) > 1:
                entry["wins"] = entry.get("wins", 0) + 1
        for pid in sorted(board, key=lambda p: (-board[p].get("wins", 0), -board[p].get("best", 0)))[MAX_SCORES:]:
            del board[pid]
        try:
            write_json_atomic(self.path, self.scores)
        except OSError as err:
            self.server.log(f"[games] couldn't save the scoreboard: {err}")
        names = [p.name for p in winners]
        self._all(game, "over", game=game.kind, results=results,
                  winners=[{"id": p.id, "name": p.name} for p in winners] if len(game.names) > 1 else [], **more)
        if len(game.names) > 1 and winners:
            for player in winners:
                self._send(player, "won", game=game.kind, flag=game.sign.flag or f"won_{game.kind}")
            self._tell_around(game, f"{' and '.join(names[:3])}{' and others' if len(names) > 3 else ''} won "
                              f"{NAMES[game.kind].lower()}!")
        self._end(game)

    def _end(self, game):
        self.running.pop(game.key, None)
        for player in list(game.players):
            self._show_again(player)
            if self.of.get(player) is game:
                del self.of[player]
        for player in game.players:
            self.server.send_status(player)
        game.phase = "over"
        self.server.send_roster()

    def board(self, sign, most=8):
        """The sign's scoreboard, best first: [{"name", "wins", "best"}]."""
        board = self.scores.get(f"{sign.room}/{sign.id}")
        rows = [e for e in board.values() if isinstance(e, dict) and (e.get("wins") or e.get("best"))] \
            if isinstance(board, dict) else []
        rows.sort(key=lambda e: (-e.get("wins", 0), -e.get("best", 0)))
        return [{"name": str(e.get("name", "?"))[:20], "wins": e.get("wins", 0), "best": e.get("best", 0)} for e in rows[:most]]

    def _gone(self, game, player, t):
        """Out of the game after t seconds (the last one left wins it)."""
        if player not in game.alive:
            return
        game.alive.remove(player)
        game.results.append((player.id, player.name, max(0.0, t), player))
        if game.kind == "dodge":
            self._all(game, "gone", id=player.id, secs=round(max(0.0, t), 2))

    # --- Every tick ---

    def tick(self):
        now = time.monotonic()
        for game in list(self.running.values()):
            if game.phase == "signup":
                if now >= game.until:
                    if len(game.players) >= FEWEST[game.kind]:
                        self._begin(game)
                    else:
                        self._all(game, "off", why="Nobody else came, so it didn't start.")
                        self._end(game)
            else:
                getattr(self, "_tick_" + game.kind)(game, now)

    # --- The dodge contest ---

    def _tick_dodge(self, game, now):
        if game.phase == "ready" and now >= game.began:
            game.phase = "on"
        if now - game.sent >= HEARTS_EVERY and game.hearts and game.phase == "on":
            game.sent = now
            self._all(game, "hearts", at=game.hearts)
        left = 1 if len(game.names) > 1 else 0
        if game.phase == "on" and now - game.began > LONGEST:
            self._win(game, list(game.alive))
            return
        if len(game.alive) <= left and game.phase in ("on", "ready"):
            game.phase, game.until = "last", now + 0.6   # (the last one's own end may be on its way)
        elif game.phase == "last" and now >= game.until:
            for player in list(game.alive):
                self._gone(game, player, now - game.began)
            order = sorted(game.results, key=lambda r: r[2])
            winner = order[-1][3] if order and order[-1][3] in game.players else None
            game.results = order
            self._win(game, [winner] if winner is not None else [])
        return

    @staticmethod
    def _at(player, game, message):
        x, y, lives = message.get("x"), message.get("y"), message.get("lives")
        if player in game.alive and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in (x, y)):
            game.hearts[str(player.id)] = [round(x, 3), round(y, 3), lives if lives in range(1, LIVES + 1) else 1]

    def _out(self, player, game, message):
        t, now = message.get("secs"), time.monotonic()
        lasted = now - game.began
        if isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t <= lasted + 1:
            lasted = float(t)
        game.hearts.pop(str(player.id), None)
        self._gone(game, player, lasted)

    # --- Musical chairs ---

    def _tick_chairs(self, game, now):
        seats = {s.id: s for s in self.server.atlas().seats.get(game.sign.room, ())}
        if not seats:
            self._all(game, "off", why="The seats are gone, so the game is over.")
            self._end(game)
            return
        if len(game.alive) <= 1:
            if game.alive and game.phase == "between" and now < game.until - BETWEEN + LAST_LOOK:
                return
            for player in list(game.alive):
                self._gone(game, player, now - game.began)
                self._win(game, [player])
                return
            self._end(game)
            return
        if game.phase in ("ready", "between") and now >= game.until:
            game.round += 1
            count = min(len(game.alive) - 1, len(seats))
            game.active = self.rng.sample(sorted(seats), count)
            game.taken, game.near = {}, {}
            game.phase, game.until = "music", now + self.rng.uniform(*MUSIC)
            game.stood = {p: (p.x, p.y, now + STILL_START) for p in game.alive if version_has(p.version, "chairs_timer")}
            self._all(game, "music", seats=game.active, round=game.round, alive=[p.id for p in game.alive], still=STILL)
        elif game.phase == "music":
            if self._stood_still(game, now):
                return
            for player in game.alive:   # (standing over a seat until it stops doesn't help)
                close = any(math.hypot(player.x - seats[s].x, player.y - seats[s].y) < HUG for s in game.active if s in seats)
                game.near[player] = (game.near.get(player) or now) if close else None
            if now >= game.until:
                game.phase, game.until, game.stopped = "stop", now + SIT_TIME, now
                game.slow = {p for p, since in game.near.items() if since is not None and now - since > HUG_TIME}
                self._all(game, "stop", slow=[p.id for p in game.slow])
        elif game.phase == "stop" and len(game.taken) >= len(game.active):
            game.phase, game.until = "seated", now + SEATED   # (a moment to see who got them)
        elif game.phase in ("stop", "seated") and now >= game.until:
            seated = set(game.taken.values())
            out = [p for p in game.alive if p not in seated] if seated else []
            for player in out:
                self._gone(game, player, now - game.began)
            game.phase, game.until = "between", now + BETWEEN
            self._all(game, "round", out=[p.id for p in out], left=len(game.alive))
        return

    def _stood_still(self, game, now):
        """Whoever hasn't taken a step for STILL seconds is out, and that ends the round (a
        game from before 19f.3 fix 2 shows no timer, so it doesn't count there)."""
        for player, (x, y, _since) in list(game.stood.items()):
            if (player.x, player.y) != (x, y):
                game.stood[player] = (player.x, player.y, now)
        stood = {p: now - since for p, (_x, _y, since) in game.stood.items() if p in game.alive}
        if not any(t >= STILL + STILL_SLACK for t in stood.values()):
            return False
        out = [p for p in game.alive if stood.get(p, 0) >= STILL + STILL_SLACK / 2]   # (both at once: both)
        if len(out) == len(game.alive):
            self._all(game, "off", why="Everyone stood still for too long, so nobody wins.")
            self._end(game)
            return True
        for player in out:
            self._gone(game, player, now - game.began)
        game.phase, game.until = "between", now + BETWEEN
        self._all(game, "round", out=[p.id for p in out], left=len(game.alive), still=True)
        return True

    def _sit(self, player, game, message):
        seat = message.get("seat")
        if player not in game.alive or player in game.taken.values():
            return
        now = time.monotonic()
        if game.phase != "stop" or (player in game.slow and now - game.stopped < HUG_WAIT):
            self._send(player, "early")
            return
        spot: Any = next((s for s in self.server.atlas().seats.get(game.sign.room, ()) if s.id == seat), None)
        if spot is None or seat not in game.active or seat in game.taken \
                or math.hypot(player.x - spot.x, player.y - spot.y) > NEAR_SEAT:
            self._send(player, "early", taken=seat in game.taken)
            return
        game.taken[seat] = player
        self._all(game, "seated", seat=seat, id=player.id)

    # --- Hide and seek ---

    def _tick_hide(self, game, now):
        if not game.alive or not game.seekers:
            # nobody seeking any more: everyone still hidden wins. Everyone found: whoever counted
            # does, and the last one hidden too if there were others to outlast
            last: Any
            winners, how, last = list(game.alive), "time", None
            if not winners and game.phase == "seeking":
                last = game.results[-1][3] if game.hiders > 1 and game.results[-1][3] in game.seekers else None
                winners = [p for p in game.counted if p in game.players] + ([last] if last is not None else [])
                how = "found"
            for player in list(game.alive):
                self._gone(game, player, now - game.began)
            self._win(game, winners, how=how, last=last.id if last is not None else None)
            return
        if game.phase == "ready" and now >= game.began:
            game.phase, game.until = "hiding", now + HIDE_TIME
        elif game.phase == "hiding" and now >= game.until:
            game.phase, game.until = "seeking", now + SEEK_TIME
            self._all(game, "seek", left=SEEK_TIME, hidden=len(game.alive))
        elif game.phase == "seeking" and now >= game.until:
            winners = list(game.alive)
            for player in winners:
                self._gone(game, player, now - game.began)
            self._win(game, winners, how="time")
            return
        return

    def _as(self, player, game, message):
        look = message.get("look")
        if player not in game.alive or player.spot is not None:
            return
        if look is not None and (not isinstance(look, str) or not _ID.fullmatch(look)
                                 or (look not in PROPS and look not in self.server.atlas().decorations)):
            return
        player.disguise = look
        self.server.send_status(player)
        self._send(player, "hidden", look=look, spot=None)

    def _spot(self, player, game, message):
        if player not in game.alive:
            return
        spot = message.get("spot")
        if spot is None:
            if player.spot is not None:
                player.spot = None
                self.server.show_player(player)
                self._send(player, "hidden", look=player.disguise, spot=None)
            return
        place: Any = next((s for s in self.server.atlas().spots.get(player.room, ()) if s.id == spot), None)
        if place is None or math.hypot(player.x - place.x, player.y - place.y) > NEAR_SPOT:
            return
        if any(p.spot == spot and p.room == player.room for p in game.alive if p is not player):
            self._send(player, "nothing", why="Somebody's in there already!")
            return
        player.disguise = None
        self.server.hide_player(player)
        player.spot = spot
        self._send(player, "hidden", look=None, spot=spot)

    def _check(self, player, game, _message):
        now = time.monotonic()
        if game.phase != "seeking" or player not in game.seekers or now - game.checked.get(player, 0) < CHECK_EVERY:
            return
        game.checked[player] = now
        dx, dy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}.get(player.facing, (0, 1))
        spots = {s.id: s for s in self.server.atlas().spots.get(player.room, ())}
        best = None
        for other in game.alive:
            if other.room != player.room:
                continue
            if other.spot is not None:
                place: Any = spots.get(other.spot)
                away = math.hypot(place.x - player.x, place.y - player.y) if place is not None else 0
                close = away <= NEAR_SPOT
            else:
                ahead = (other.x - player.x) * dx + (other.y - player.y) * dy
                aside = abs((other.x - player.x) * dy) + abs((other.y - player.y) * dx)
                away = math.hypot(other.x - player.x, other.y - player.y)
                close = away <= 14 or (-6 <= ahead <= REACH and aside <= 18)
            if close and (best is None or away < best[0]):
                best = (away, other)
        if best is None:
            self._send(player, "nothing")
            return
        found = best[1]
        self._show_again(found)
        self._gone(game, found, now - game.began)
        game.seekers.append(found)
        self._all(game, "found", id=found.id, name=found.name, by=player.id, left=len(game.alive))
        self.server.send_status(found)
        self.server.send_roster()

    def show(self, player):
        """What others see of a player, for the server's messages about them."""
        return {"playing": self.playing(player), "hiding": self.hiding(player), "disguise": player.disguise}

    def _show_again(self, player):
        """No longer hidden: out of a spot, and looking like themselves."""
        player.disguise = None
        if player.spot is not None:
            player.spot = None
            self.server.show_player(player)
