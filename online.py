"""Being in a world on a server: keeps the overworld and the server in step.

    session = OnlineSession(client, overworld, resolve_look, report)
    every frame:  session.update(dt);  if session.lost: ...back to the title
    session.save(progress);  session.leave()

It tells the server which room you're in and where you walk (a few times a second, and
at once when you stop, turn or a script moves you), and shows everyone else in your
room as the server reports them. Your progress is saved on the server. Chat lines are
kept for the game to show (take_chat) and sent with send_chat (chat.py, chatui.py).
Your staff role is in .role (can(permission) checks it); staff get .staff_info for the
Players screen, and send_mod / send_rules act on the server (moderation.py).
Versions (16b.5, versions.py): .server_version is the server's, version_of(id) another
player's (from the roster; None on servers older than 16b.5), and server_has(feature)
says whether the server's version has something.
Live placing (16c.5, liveplace.py): the server's live things, room by room, are in .live
and laid over the world's rooms (the overworld refreshes the room you're in once you're
free); .editing says who edits which room. send_live(action, ...) asks the server for
something; take_live() hands the game what came back (answers, /place's menu, /unstuck,
"someone took over your room", a room's saves) to act on.
"""
import re
import math
import time
from typing import Any

from assets import LOOK
from serverrules import parse_rules
from sharing import LIMITS, OLD_LIMITS, Incoming, Outgoing, ShareError, in_parts, size_text
from versions import FEATURES, clean as clean_version, has as version_has, shown as shown_version

SEND_EVERY = 0.1   # seconds between position updates while moving
LEAVE_WAIT = 2.0   # seconds to wait, when leaving, for the server to confirm the last save
RETRY_SAVE = 0.3   # a save the server found too soon after the last is sent again after this
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class OnlineSession:
    def __init__(self, client, overworld, resolve_look, report=print, server=None, exchange=None,
                 on_content=None):
        """client: a joined netclient.NetClient. resolve_look(look) -> sprites.Sheet for
        another player's {"name", "fp"}. server: the Server, when you're the host.

        The server's rules (serverrules.py) are in .rules; when they change, needs_agree
        turns on and the game shows them (agree() answers). Items and stats follow them
        at once.

        exchange: a sharing.Exchange, to send our own look, voice and portraits when the
        server asks, and fetch other players' ones we don't have. on_content(kind, fp)
        runs when something new arrives (so its look can be shown)."""
        self.client = client
        self.overworld = overworld
        self.resolve_look = resolve_look
        self.report = report
        self.server = server
        welcome = client.welcome
        self.you = welcome.get("you")
        self.server_info = welcome.get("server") or {}
        self.roster = list(welcome.get("players") or [])
        self.room_sent = None
        self.sent = None
        self.since_send = 0.0
        self.lost = None      # why the connection ended, once it has
        self.exchange = exchange
        self.outgoing = Outgoing(client.send)   # (17c fix 1) our content going in parts
        self.incoming = Incoming()              # (17c fix 1) others' arriving in parts
        self.too_big_told = set()               # (17c fix 1) (kind, fp) we've said can't be sent
        self.on_content = on_content
        self.looks = {}       # other players' looks, by id (to show them once they arrive)
        self.portraits = {}   # other players' portraits ({"fp", "faces"}), by id
        self.chat = []        # chat messages for the game to show (take_chat)
        self.coop = []        # co-op battle messages (take_coop; battlerelay.py has them all)
        wear = welcome.get("wear") if isinstance(welcome.get("wear"), dict) else {}
        self.portraits_ok = wear.get("portraits") is True   # others may see your portraits
        self.role = welcome.get("role") if welcome.get("role") in ("owner", "admin", "moderator") else None
        self.permissions = {str(p) for p in _list(welcome.get("can"))}
        self.staff_info = None     # the latest lists for staff (moderation.Moderation.staff_info)
        self.staff_changed = 0     # counts staff_info arrivals (the Players screen refreshes)
        self.sent_rules = None     # the version of rules this admin sent (agreed to already)
        self.rules, _problems = parse_rules(welcome.get("rules"), overworld.world)
        self.version = welcome.get("version")
        self.needs_agree = False   # new rules to agree to (the game shows them when it can)
        self.rules_note = None     # why they're shown ("The rules have changed." ...)
        overworld.state.limit(self.rules.limits(overworld.world, report))
        self.live = {}        # (16c.5) room id -> the server's live layer there
        self.editing = {}     # (16c.5) room id -> the name of who's editing it
        self.live_events = []  # (16c.5) for the game: answers, /place, /unstuck, taken, history
        self.shop_events = []  # (16d) player shops: for the game (playershop.py; the server's is playershops.py)
        self.game_events = []    # (19f.3) games at signs: for gamesplay.py (the server's is games.py)
        self.party_events = []   # (20a) parties: for the game (partyplay.py; the server's is parties.py)
        self.companion_events = []   # (20b) for companionplay.py (the server's is companionrelay.py)
        self.lent = set()        # (20b) companions others let you act as: (their player's id, companion's id)
        self.given = set()       # (20b) ...and yours that others may act as: (that player's id, companion's id)
        self.companion_looks: set = set()   # (20c) the looks of companions the player made
        self.speaking_as = None  # (20b) [their player's id, companion's id] while you act as one
        self.trade_events = []   # (16e) trades: for the game (tradescreen.py; the server's is trades.py)
        self.fight_events = []   # (20.5a) serious fights: for seriousplay.py (the server's is serious.py)
        world = overworld.world
        world.live = self.live
        world.shared_look = self.look_shared
        self.server_shops = {}   # (16d) the server's own shops, checked (kept the same dict: the world shares it)
        world.server_shops = self.server_shops
        self.unconfirmed = 0  # saves sent that the server hasn't answered yet
        self.last_save = None  # the latest progress sent, to send again if it was too soon
        self.retry_at = None

    @property
    def server_version(self):
        return clean_version(self.server_info.get("game"))

    def server_has(self, feature):
        return version_has(self.server_version, feature)

    def version_of(self, player_id):
        """Another player's game version, or None (an older server doesn't say)."""
        entry = next((p for p in self.roster if isinstance(p, dict) and p.get("id") == player_id), None)
        return clean_version(entry.get("version")) if entry is not None else None

    @property
    def others_online(self):
        return [p for p in self.roster if p.get("id") != self.you]

    def status_lines(self):
        """How others reach this server, for the PARTY tab: the host's join code and
        router port, or (joined by code) the code to pass on."""
        if self.server is not None:
            return self.server.status_lines()
        code = self.server_info.get("code")
        return [f"Join code {code}"] if isinstance(code, str) and len(code) <= 8 else []

    def update(self, dt):
        if self.lost:
            return
        for message in self.client.poll():
            self._handle(message)
        if not self.client.active:
            self.lost = self.client.error or "Lost the connection to the server."
            return
        ow = self.overworld
        if getattr(ow, "on_npc_move", None) is None and self.server_has("cutscenes"):
            ow.on_npc_move = self._send_npc   # (19e: others see characters our cutscenes walk)
        self._send_position(dt)
        self._retry_save()
        self.outgoing.expire()

    def _retry_save(self):
        if self.retry_at is not None and time.monotonic() >= self.retry_at:
            self.retry_at = None
            self.save(self.last_save)

    def _send_position(self, dt):
        ow, p = self.overworld, self.overworld.player
        room, x, y, facing = ow.snapshot()
        if room != self.room_sent or ow.unasked:   # (20.5b fix 2: out of a room and back in at once, too)
            self.client.send({"t": "enter", "room": room, "x": x, "y": y, "facing": facing})
            self.room_sent, ow.unasked = room, False
            self.sent = (x, y, facing, False, False, None, None, False)
            ow.jumped = False
            return
        self.since_send += dt
        flip = bool(p.action and p.flip)   # (20.5a fix 3: older servers leave it out)
        motion = (x, y, facing, p.walking, p.running, p.action, p.form, flip)
        if motion == self.sent:
            return
        stopped = self.sent is not None and self.sent[3] and not p.walking
        turned = self.sent is not None and self.sent[2] != facing
        if self.since_send >= SEND_EVERY or ow.jumped or stopped or turned:
            self.client.send({"t": "move", "x": x, "y": y, "facing": facing, "walking": p.walking,
                              "running": p.running, "action": p.action, "form": p.form, "jump": ow.jumped,
                              **({"flip": True} if flip else {})})
            ow.jumped = False
            self.sent = motion
            self.since_send = 0.0

    def _handle(self, message):
        kind, ow = message["t"], self.overworld
        if kind == "room":
            if message.get("room") == ow.room.id:
                players = [data for data in _list(message.get("players")) if isinstance(data, dict)]
                for data in players:
                    self._learn(data)
                ow.set_others([(data, self.resolve_look(data.get("look"))) for data in players])
                npcs = message.get("npcs")   # (19e) characters others' cutscenes left somewhere
                if isinstance(npcs, dict) and hasattr(ow, "place_npcs"):
                    ow.place_npcs({k: v for k, v in npcs.items() if isinstance(k, str) and _spot(v)})
        elif kind == "npc":   # (19e) another player's cutscene walks a character here
            path = message.get("path")
            if isinstance(message.get("who"), str) and isinstance(path, list) and path \
                    and all(_spot(p) for p in path) and hasattr(ow, "npc_moved"):
                seconds = message.get("seconds")
                ow.npc_moved(message["who"], [(float(p[0]), float(p[1])) for p in path[:32]],
                             seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else None,
                             message.get("run") is True, message.get("curve") if isinstance(message.get("curve"), str)
                             else "linear", message.get("facing"))
        elif kind == "appear":
            data = message.get("player")
            if isinstance(data, dict):
                self._learn(data)
                ow.add_other(data, self.resolve_look(data.get("look")))
        elif kind == "vanish":
            ow.remove_other(message.get("id"))
        elif kind == "coop":
            self.coop.append(message)   # (co-op battles: main.py and coop.py deal with them)
        elif kind == "status":
            other = ow.others.get(message.get("id"))
            if other is not None:
                other.fight = message.get("fight") if message.get("fight") in ("on", "help") else None   # (20.5c)
                other.battle = message.get("battle") is True or other.fight is not None
                other.editing = message.get("editing") is True
                other.shop = message.get("shop") is True          # (16d)
                other.shopping = message.get("shopping") is True
                other.trading = message.get("trading") is True    # (16e)
                other.apply_game(message)   # (19f.3)
                ow.dress(other)
        elif kind == "live":
            self._on_live(message)
        elif kind == "shop":
            self.shop_events.append(message)
        elif kind == "trade":   # (16e)
            self.trade_events.append(message)
        elif kind == "fight":   # (20.5a)
            self.fight_events.append(message)
        elif kind == "party":   # (20a)
            self.party_events.append(message)
        elif kind == "companion":   # (20b)
            self._on_companion(message)
        elif kind == "game":   # (19f.3) games at signs (gamesplay.py)
            self.game_events.append(message)
        elif kind == "moves":
            for data in _list(message.get("players")):
                if isinstance(data, dict):
                    ow.move_other(data)
        elif kind == "correct":
            x, y = message.get("x"), message.get("y")
            if message.get("room") == ow.room.id and isinstance(x, (int, float)) and isinstance(y, (int, float)):
                ow.player.x, ow.player.y = float(x), float(y)
                self.sent = None
        elif kind == "roster":
            self.roster = [p for p in _list(message.get("players")) if isinstance(p, dict)]
            ow.gone = {k for k in _list(message.get("gone")) if isinstance(k, str)}   # (19f.3: stepped aside)
        elif kind == "rules":
            self.rules, _problems = parse_rules(message.get("rules"), ow.world)
            self.version = message.get("version")
            ow.state.limit(self.rules.limits(ow.world, self.report))
            if message.get("agreed") is False:
                if self.server is not None or self.version == self.sent_rules:   # you wrote them
                    self.agree()
                else:
                    self.needs_agree = True
                    self.rules_note = "The rules have changed. Read them, then agree to keep playing."
        elif kind in ("chat", "chat_history"):
            self.chat = (self.chat + [message])[-200:]
        elif kind == "role":
            self.role = message.get("role") if message.get("role") in ("owner", "admin", "moderator") else None
            self.permissions = {str(p) for p in _list(message.get("can"))}
            if self.role is None:
                self.staff_info = None
            self.staff_changed += 1
        elif kind == "staff_info":
            self.staff_info = message
            self.staff_changed += 1
        elif kind == "wear":
            self.portraits_ok = isinstance(message.get("portraits"), dict)
            if isinstance(message.get("look"), dict):
                ow.player.sprite = self.resolve_look(message["look"])
            reasons = message.get("reasons")
            if isinstance(reasons, list) and reasons:
                self.report(" ".join(str(r) for r in reasons)[:300])
        elif kind == "want" and self.exchange is not None:   # the server lacks our own things
            big = self.server_has("big_looks")   # (17c fix 1) takes 1 MB looks, in parts
            for item in _list(message.get("items")):
                if isinstance(item, list) and len(item) == 2:
                    content = self.exchange.pack_own(item[0], item[1], LIMITS if big else OLD_LIMITS)
                    if content is None:
                        self.client.send({"t": "cant_share", "kind": item[0], "fp": item[1]})
                        self._too_big(tuple(item), big)
                    elif big and in_parts(content):
                        self.outgoing.add(content)
                    else:
                        self.client.send(content)
        elif kind == "content" and self.exchange is not None:
            self._content(message)
        elif kind == "content_part" and self.exchange is not None:   # (17c fix 1)
            item = (message.get("kind"), message.get("fp"))
            if item not in self.exchange.asked:
                return
            try:
                whole = self.incoming.add(message)
            except ShareError:
                return
            self.client.send({"t": "content_ok", "kind": item[0], "fp": item[1], "n": message.get("n")})
            if whole is not None:
                self._content(whole)
        elif kind == "content_ok":
            self.outgoing.ack(message.get("kind"), message.get("fp"), message.get("n"))
        elif kind == "saved":
            self.unconfirmed = max(0, self.unconfirmed - 1)
            error = str(message.get("error", "The server couldn't save."))
            if message.get("ok"):
                return
            if "too often" in error:   # saved twice in a moment: send the newest again soon
                if self.retry_at is None:
                    self.retry_at = time.monotonic() + RETRY_SAVE
            else:
                self.report(error[:200])

    def _on_companion(self, message):
        """(20b) Who walks behind whom, who lent you theirs; the rest is companionplay.py's."""
        action, who = message.get("do"), message.get("id")
        if action == "crew":
            other = self.overworld.others.get(who)
            if other is not None:
                other.apply_crew(message)
        elif action == "lent":
            by_you = message.get("owner") == self.you
            which, pid = (self.given, message.get("to")) if by_you else (self.lent, message.get("owner"))
            if type(pid) is int:
                (which.add if message.get("on") is True else which.discard)((pid, str(who)))
        else:
            self.companion_events = (self.companion_events + [message])[-200:]

    def _content(self, message):
        """Another player's look, voice or portraits came: kept, and shown."""
        ow = self.overworld
        try:
            fingerprint = self.exchange.store.add(message)
        except ShareError:
            return
        if self.on_content is not None:
            self.on_content(message.get("kind"), fingerprint)
        if message.get("kind") == "look":
            self._look_arrived(fingerprint)
            for player_id, look in self.looks.items():
                if isinstance(look, dict) and look.get("fp") == fingerprint and player_id in ow.others:
                    ow.others[player_id].sheet = self.resolve_look(look)

    def _too_big(self, item, big):
        """(17c fix 1) Our look couldn't be sent: say why, once."""
        size = self.exchange.too_big.get(item)
        if item[0] != LOOK or size is None or item in self.too_big_told:
            return
        self.too_big_told.add(item)
        if item[1] in self.companion_looks:   # (20c)
            self.report(f"A companion's look is {size_text(size)}; only {size_text(LIMITS[LOOK] if big else OLD_LIMITS[LOOK])} can be "
                        "sent to other players, so they don't see it.")
            return
        if not big and size <= LIMITS[LOOK]:
            self.report(f"This server runs {shown_version(self.server_version)}. Looks over "
                        f"{size_text(OLD_LIMITS[LOOK])} need {shown_version(FEATURES['big_looks'])} or newer on "
                        "the server, so other players see you as the Default look.")
        else:
            self.report(f"Your look is {size_text(size)}; only {size_text(LIMITS[LOOK])} can be sent to other "
                        "players, so they see you as the Default look.")

    # --- Live placing (16c.5) ---

    def _on_live(self, message):
        action, ow = message.get("do"), self.overworld
        if action == "layer":
            room_id, layer = message.get("room"), message.get("layer")
            if not isinstance(room_id, str) or not isinstance(layer, dict):
                return
            if layer.get("things") or layer.get("tiled") or layer.get("room"):
                self.live[room_id] = layer
            else:
                self.live.pop(room_id, None)
            ow.world.forget(room_id)
            if ow.room is not None and ow.room.id == room_id:
                ow.refresh_wanted = True
            self._fetch_looks(layer)
            self.live_events.append(message)
        elif action == "editing":
            rooms = message.get("rooms")
            self.editing = {str(k): str(v)[:40] for k, v in rooms.items()} if isinstance(rooms, dict) else {}
        elif action == "shops":   # (16d) the server's own shops
            shops = message.get("shops")
            if isinstance(shops, dict):
                import shoplib
                checked = {k: shoplib.check_shop(v)[0] for k, v in list(shops.items())[:shoplib.MAX_SHOPS]
                           if isinstance(k, str) and _ID.fullmatch(k)}
                self.server_shops.clear()
                self.server_shops.update(checked)
                self.live_events.append({"do": "shops"})
        elif action in ("answer", "place_menu", "unstuck", "taken", "history"):
            self.live_events.append(message)

    def _fetch_looks(self, layer):
        """Ask for the shared looks a room's live things wear that we don't have yet."""
        if self.exchange is None:
            return
        looks = [t.get("sprite") for t in layer.get("things", []) if isinstance(t, dict)]
        looks += [c.get("sprite") for c in (layer.get("tiled") or {}).values() if isinstance(c, dict)]
        for look in looks:
            if isinstance(look, str) and look.startswith("~") and len(look) == 65:
                fingerprint = look[1:]
                if not self.exchange.have(LOOK, fingerprint) and (LOOK, fingerprint) not in self.exchange.asked:
                    self.exchange.asked.add((LOOK, fingerprint))
                    self.client.send({"t": "fetch", "kind": LOOK, "fp": fingerprint})

    def fetch_worn(self, worn):
        """(20c) Ask for what a companion someone made wears, if it isn't here: worn is Companion.shared()."""
        if self.exchange is not None:
            wanted = {"look": {"fp": worn.get("look")}, "voice_fp": worn.get("voice"), "portraits": {"fp": worn.get("portraits")}}
            for kind, fingerprint in self.exchange.to_fetch(wanted):
                self.client.send({"t": "fetch", "kind": kind, "fp": fingerprint})

    def look_shared(self, fingerprint):
        """A shared look's .json (ours, or one the server passed on), or None."""
        if self.exchange is None:
            return None
        return self.exchange.own.get((LOOK, fingerprint)) or self.exchange.store.find(LOOK, fingerprint)

    def _look_arrived(self, fingerprint):
        """A look a live thing wears came: show it."""
        ow, wanted = self.overworld, "~" + fingerprint
        for room_id, layer in self.live.items():
            if any(isinstance(t, dict) and t.get("sprite") == wanted for t in layer.get("things", [])):
                ow.world.forget_sheet(wanted)
                ow.world.forget(room_id)
                if ow.room is not None and ow.room.id == room_id:
                    ow.refresh_wanted = True

    def share_look(self, path, fingerprint):
        """One of your own looks, used on something you place: the server may ask for it."""
        if self.exchange is not None:
            self.exchange.own[(LOOK, fingerprint)] = path

    def _send_npc(self, who, path, seconds, run, curve, facing):
        """(19e) Tell the server our cutscene walks a character, so everyone in the room sees it."""
        self.client.send({"t": "npc", "who": who, "path": [[round(x, 2), round(y, 2)] for x, y in path],
                          "seconds": seconds, "run": bool(run), "curve": curve, "facing": facing})

    def send_live(self, action, **fields):
        """Ask the server something about live placing (liveplace.py lists the actions)."""
        self.client.send(dict(fields, t="live", do=action))

    def take_live(self):
        events, self.live_events = self.live_events, []
        return events

    def send_shop(self, action, **fields):
        """(16d) Tell the server something about player shops (playershops.py lists the actions)."""
        self.client.send(dict(fields, t="shop", do=action))

    def take_shop(self):
        events, self.shop_events = self.shop_events, []
        return events

    def send_trade(self, action, **fields):
        """(16e) Tell the server something about a trade (trades.py lists the actions)."""
        self.client.send(dict(fields, t="trade", do=action))

    def take_trade(self):
        events, self.trade_events = self.trade_events, []
        return events

    def send_fight(self, action, **fields):
        """(20.5a) Tell the server something about a serious fight (serious.py lists the actions)."""
        self.client.send(dict(fields, t="fight", do=action))

    def take_fights(self):
        events, self.fight_events = self.fight_events, []
        return events

    def send_game(self, action, **fields):
        """(19f.3) Tell the server something about a game at a sign (games.py lists the actions)."""
        self.client.send(dict(fields, t="game", do=action))

    def take_games(self):
        events, self.game_events = self.game_events, []
        return events

    def send_party(self, action, **fields):
        """(20a) Tell the server something about your party (parties.py lists the actions)."""
        self.client.send(dict(fields, t="party", do=action))

    def take_party(self):
        events, self.party_events = self.party_events, []
        return events

    def send_companion(self, action, **fields):
        """(20b) Tell the server something about companions (companionrelay.py lists the actions)."""
        self.client.send(dict(fields, t="companion", do=action))

    def take_companions(self):
        events, self.companion_events = self.companion_events, []
        return events

    @property
    def key(self):
        """(16d) This server, for remembering things about it: its name and world."""
        world: Any = self.server_info.get("world") if isinstance(self.server_info.get("world"), dict) else {}
        return f"{self.server_info.get('name', '?')}|{world.get('id', '?')}"

    def _learn(self, data):
        """Note another player's look and portraits; ask for any we don't have yet."""
        self.looks[data.get("id")] = data.get("look")
        self.portraits[data.get("id")] = data.get("portraits")
        if self.exchange is not None:
            for kind, fingerprint in self.exchange.to_fetch(data):
                self.client.send({"t": "fetch", "kind": kind, "fp": fingerprint})

    def send_chat(self, text, ooc=False, face=None):
        """A line typed into the chat box, as typed (the server works out what it is)."""
        message = {"t": "chat", "text": text, "ooc": bool(ooc), "face": face}
        if self.speaking_as is not None:   # (20b)
            message["as"] = self.speaking_as
        self.client.send(message)

    def send_status(self, battle):
        """Tell the server (and so the room) you're in a battle, or out of it."""
        self.client.send({"t": "status", "battle": bool(battle)})

    def send_coop(self, action, **fields):
        """A co-op battle message (battlerelay.py): open, join, answer, send, tell, share, end, leave."""
        self.client.send(dict({"t": "coop", "do": action}, **fields))

    def take_coop(self):
        messages, self.coop = self.coop, []
        return messages

    def can(self, permission):
        return permission in self.permissions

    def send_mod(self, action, **fields):
        """A staff action or a report, from the Players screen (moderation.py)."""
        self.client.send(dict(fields, t="mod", action=action))

    def send_rules(self, rules):
        """New rules from an admin's Rules screen (a serverrules.ServerRules)."""
        self.client.send({"t": "set_rules", "rules": rules.to_dict()})
        self.sent_rules = rules.version

    def take_chat(self):
        """The chat messages that came since the last call."""
        messages, self.chat = self.chat, []
        return messages

    def agree(self):
        """Agree to the rules now in force; you can move again."""
        self.client.send({"t": "agree", "version": self.version})
        self.needs_agree = False
        self.room_sent = None   # say where you are again (moves were ignored meanwhile)

    def save(self, progress):
        """Send a saves.Progress to the server."""
        self.client.send({"t": "save", "room": progress.room, "x": progress.x, "y": progress.y,
                          "facing": progress.facing, "state": progress.state,
                          "play_time": round(progress.play_time, 1)})
        self.last_save = progress
        self.unconfirmed += 1

    def leave(self):
        """Hang up, after (briefly) waiting for the server to confirm the last save."""
        end = time.monotonic() + LEAVE_WAIT
        while ((self.unconfirmed or self.retry_at is not None) and self.client.active
               and time.monotonic() < end):
            for message in self.client.poll():
                self._handle(message)
            self._retry_save()
            time.sleep(0.01)
        self.client.close(say_bye=True)


def _spot(value):
    """(19e) [x, y] (and maybe a facing) from the server."""
    return isinstance(value, (list, tuple)) and len(value) >= 2 and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value[:2])


def _list(value):
    return value if isinstance(value, list) else []
