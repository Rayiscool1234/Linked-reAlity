"""Live placing on a server (step 16c.5): things staff place in the world while it runs
(and players too, if the host allows it), kept by the server and laid over the world's
rooms for everyone. The world's files and fingerprint never change, so nobody downloads
anything to see them.

    live = LiveRooms(server, data_folder)
    live.welcome(player)         # each room's live things, sent to a player who joined
    live.on_message(player, m)   # {"t": "live", "do": ...} from a game
    live.left(player)            # they left: the room they were editing is free again
    live.remove_all(staff, pid, name)   # everything one player placed (the Players screen)

Kept in the server's data folder:
    live/<room>.json             what's placed live in a room, in the format of a world's
                                 placed/<room>.json (placelib.py), each thing with "by" (who
                                 placed it: their player id), "by_name" and "at" (a time).
                                 A host can copy them into a world (Create > Rooms).
    live/history/<room>/<n>.json the room's last HISTORY saves: {"at", "by", "by_name",
                                 "what", "layer"}, so the owner and admins can put it back.
    live/shops/<id>.json         (16d) the server's own shops (shoplib.py's format): staff
                                 make them from a shopkeeper's settings, and shopkeepers
                                 placed live can open them ("server": true)

Who may do what (the rules' "live" part, serverrules.py):
    "off"       nobody places or changes things; staff can still remove them
    "staff"     the owner, admins and moderators place every kind, edit whole rooms
                ("Edit this room") and change, move or remove anything
    "everyone"  players too, in the rooms the rules allow, up to the rules' limit each:
                people, signs and decorations that only say words (no effects, no scripts),
                looking like the world's or the game's looks, or their own character; they
                change, move and remove only their own (one /place every PLACE_WAIT seconds)
Only the owner and admins put a room back as one of its saves; moderators remove things.
One person edits a room at a time (staff can take it over); meanwhile nobody else changes
it. Every change goes in the admin log; a report about a placed thing reaches the staff.
Item and stat rules still apply to what staff-placed things give (when the game saves).

Messages from a game ({"t": "live", "do": ...}):
    edit {room, take}            start editing a room in the room editor (take: take it over)
    done {room}                  stop editing it
    save {room, layer}           the room editor's whole layer (while editing it)
    place {room, thing}          one new thing (/place)
    change {room, id, thing}     one thing changed (F > Edit)
    move {room, id, x, y}        (F > Move)
    remove {room, id}            (F > Remove)
    removeall {player}           everything a player placed (staff)
    history {room}               the room's saves (owner and admins)
    restore {room, at}           put the room back as the save made at that time
    report {room, id, reason}
    saveshop {id, shop}          (16d) a server shop, new or changed (staff)
To games:
    {"do": "layer", "room", "layer"}                a room's live things (everyone, at once)
    {"do": "editing", "rooms": {room: name}}        who is editing which room
    {"do": "answer", "for", "ok", "error", "room"}  how an action went (to who sent it)
    {"do": "history", "room", "saves": [...]}       {"at", "by_name", "what"}, newest first
    {"do": "taken", "room", "by"}                   someone took over the room you were editing
    {"do": "place_menu", "kinds", "staff"}          /place: what you may place here
    {"do": "unstuck"}                               /unstuck: back to your room's spawn point
    {"do": "shops", "shops": {id: shop}}            (16d) the server's own shops (everyone)
"""
import json
import re
import time
from typing import Any

import placelib
import shoplib
import versions
from assets import LOOK
from chat import Command
from saves import read_json, write_json_atomic

HISTORY = 20                  # saves kept of each room
PLACE_WAIT = 5.0              # seconds between a player's /place (staff don't wait)
UNSTUCK_WAIT = 60.0           # seconds between /unstuck
MAX_LAYER_BYTES = 200 * 1024  # a room's live things, as sent to everyone
PLAYER_KINDS = ("person", "sign", "decoration")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PID = re.compile(r"[0-9a-f]{24}")


class LiveRooms:
    def __init__(self, server, data_dir):
        self.server = server
        self.folder = data_dir / "live"
        self.rooms = {}            # room id -> live layer (placelib format)
        self.editing = {}          # room id -> the Player editing it
        self.last_place = {}       # player id -> time of their last /place
        self.last_unstuck = {}     # player id -> time of their last /unstuck
        self.shops = {}            # (16d) shop id -> the server's own shop
        self._load()
        self._load_shops()
        for command in (
                Command("place", self._place_command, "/place", "place something where you stand (if the "
                        "server lets you)", talk=False),
                Command("unstuck", self._unstuck_command, "/unstuck",
                        "stuck? back to the spawn point you came in by (once a minute)", talk=False)):
            server.chat.add(command)

    @property
    def rules(self):
        return self.server.rules

    def _load(self):
        if not self.folder.is_dir():
            return
        rooms = set(self.server.world.room_ids())
        path: Any
        for path in sorted(self.folder.glob("*.json")):
            if not _ID.fullmatch(path.stem):
                continue
            try:
                raw = read_json(path, 4 * 1024 * 1024)
            except (OSError, ValueError) as err:
                self.server.log(f"[live] {path.name} couldn't be read: {err}")
                continue
            layer, problems = placelib.check_layer(raw, f"live/{path.name}")
            for problem in problems[:5]:
                self.server.log(f"[live] {problem}")
            if not placelib.is_empty(layer):
                self.rooms[path.stem] = layer
                if path.stem not in rooms:
                    self.server.log(f"[live] live/{path.name}: this world has no room '{path.stem}' now; "
                                    "its things are kept but not shown")

    def _load_shops(self):
        folder = self.folder / "shops"
        if not folder.is_dir():
            return
        path: Any
        for path in sorted(folder.glob("*.json"))[:shoplib.MAX_SHOPS]:
            if not _ID.fullmatch(path.stem):
                continue
            try:
                raw = read_json(path, shoplib.MAX_FILE_BYTES)
            except (OSError, ValueError) as err:
                self.server.log(f"[live] shops/{path.name} couldn't be read: {err}")
                continue
            shop, problems = shoplib.check_shop(raw, f"live/shops/{path.name}")
            for problem in problems[:3]:
                self.server.log(f"[live] {problem}")
            self.shops[path.stem] = shop

    # --- What everyone gets ---

    def welcome(self, player):
        """Each room's live things, and who's editing what (after the welcome)."""
        if self.shops:
            player.conn.send({"t": "live", "do": "shops", "shops": self.shops})
        for room_id, layer in self.rooms.items():
            player.conn.send({"t": "live", "do": "layer", "room": room_id, "layer": placelib.clean(layer)})
        if self.editing:
            player.conn.send(self._editing_message())

    def joined(self, player):
        """A copy older than 16c.5 can't show live things: tell it so in chat (which every
        version shows), once it has joined."""
        if versions.has(player.version, "live_placing"):
            return
        if any(layer["things"] or layer["room"] or layer["tiled"] for layer in self.rooms.values()):
            self.server.chat.reply(player, "Things have been placed in this server's rooms that your version of "
                                   f"the game can't show. They need {versions.shown(versions.FEATURES['live_placing'])} "
                                   "or newer, so some rooms may look different for you.")

    def _broadcast(self, room_id):
        layer = placelib.clean(self.rooms.get(room_id) or placelib.empty())
        message = {"t": "live", "do": "layer", "room": room_id, "layer": layer}
        for player in self._joined():
            player.conn.send(message)

    def _editing_message(self):
        return {"t": "live", "do": "editing", "rooms": {r: p.name for r, p in self.editing.items()}}

    def _send_editing(self):
        message = self._editing_message()
        for player in self._joined():
            player.conn.send(message)

    def _joined(self):
        return [p for p in self.server.players.values() if p.status == "joined"]

    # --- Who may do what ---

    def _staff(self, player):
        return self.server.mod.role(player) is not None

    def _restorer(self, player):
        return self.server.mod.role(player) in ("owner", "admin")

    def _may_place(self, player, room_id):
        """None if this player may place things in that room, else why not."""
        mode = self.rules.live_placing
        if mode == "off":
            return "Placing things is turned off on this server."
        if self._staff(player):
            return None
        if mode != "everyone":
            return "Only staff can place things on this server."
        rooms = self.rules.live_rooms
        if rooms is not None and room_id not in rooms:
            return "Players can't place things in this room here."
        return None

    def _locked(self, player, room_id):
        """Why this room can't be changed by them right now (someone else is editing it)."""
        editor: Any = self.editing.get(room_id)
        if editor is not None and editor is not player:
            return f"{editor.name} is editing this room. Try again when they're done."
        return None

    @staticmethod
    def _own(player, thing):
        return thing.get("by") == player.player_id

    # --- Messages ---

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is None:
            return
        room_id = message.get("room")
        if action not in ("removeall", "saveshop") and not (isinstance(room_id, str) and room_id in self.server.rooms):
            if action != "done":
                self._answer(player, action, "That room isn't in this world.")
            return
        handler(player, message, room_id)

    @staticmethod
    def _answer(player, action, error=None, room=None, **extra):
        player.conn.send(dict({"t": "live", "do": "answer", "for": action, "ok": error is None,
                               "error": error, "room": room}, **extra))

    def _on_edit(self, player, message, room_id):
        problem = None if self._staff(player) else "Only staff can edit a whole room."
        problem = problem or (self._may_place(player, room_id) if self.rules.live_placing == "off" else None)
        editor: Any = self.editing.get(room_id)
        if problem is None and editor and editor is not player:
            if message.get("take") is not True:
                self._answer(player, "edit", f"{editor.name} is editing this room.", room_id, busy=editor.name)
                return
            editor.conn.send({"t": "live", "do": "taken", "room": room_id, "by": player.name})
            self.server.mod.note_live(player, f"took over editing the room {room_id} from {editor.name}")
            self._stop_editing(editor)
        if problem:
            self._answer(player, "edit", problem, room_id)
            return
        self._stop_editing(player)   # (one room at a time)
        self.editing[room_id] = player
        player.editing = room_id
        self._send_editing()
        self._set_status(player)
        self._answer(player, "edit", None, room_id)

    def _on_done(self, player, _message, room_id):
        if self.editing.get(room_id) is player:
            self._stop_editing(player)

    def _stop_editing(self, player):
        for room_id, editor in list(self.editing.items()):
            if editor is player:
                del self.editing[room_id]
        if getattr(player, "editing", None) is not None:
            player.editing = None
            self._set_status(player)
            self._send_editing()

    def _set_status(self, player):
        """Everyone in their room sees "(editing)" on their name tag (like "(in battle)")."""
        self.server.send_status(player)

    def left(self, player):
        self._stop_editing(player)

    def _on_save(self, player, message, room_id):
        if not self._staff(player):
            self._answer(player, "save", "Only staff can edit a whole room.", room_id)
            return
        if self.rules.live_placing == "off":
            self._answer(player, "save", "Placing things is turned off on this server.", room_id)
            return
        if self.editing.get(room_id) is not player:
            self._answer(player, "save", "You aren't editing this room any more (someone may have "
                         "taken it over). Open Edit this room again.", room_id)
            return
        layer, problems = placelib.check_layer(message.get("layer"), "your room")
        if len(layer["things"]) > placelib.MAX_THINGS:
            self._answer(player, "save", f"A room can have up to {placelib.MAX_THINGS} live things.", room_id)
            return
        old = {t["id"]: t for t in (self.rooms.get(room_id) or placelib.empty())["things"]}
        now = int(time.time())
        for thing in layer["things"]:   # (who placed it is the server's to say)
            before: Any = old.get(thing["id"])
            for key in ("by", "by_name", "at"):
                thing.pop(key, None)
            if before is not None and "by" in before:
                thing.update(by=before["by"], by_name=before["by_name"], at=before.get("at", now))
            else:
                thing.update(by=player.player_id, by_name=player.name, at=now)
        error = self._store(player, room_id, layer, "edited the room")
        note = f"{len(problems)} thing(s) couldn't be kept: {problems[0]}" if problems else None
        self._answer(player, "save", error, room_id, note=note)

    def _on_place(self, player, message, room_id):
        problem = self._may_place(player, room_id) or self._locked(player, room_id)
        thing, why = self._thing(player, message.get("thing"))
        problem = problem or why
        now = time.monotonic()
        if problem is None and not self._staff(player):
            last: Any = self.last_place.get(player.player_id)
            if last is not None and now - last < PLACE_WAIT:
                problem = f"Wait a moment: one /place every {PLACE_WAIT:g} seconds."
            elif self._count(player.player_id) >= self.rules.live_limit:
                problem = (f"You've placed {self.rules.live_limit} things already, the most here. "
                           "Remove one first (walk up to it and press F).")
        layer = self.rooms.get(room_id) or placelib.empty()
        if problem is None and len(layer["things"]) >= placelib.MAX_THINGS:
            problem = f"This room has {placelib.MAX_THINGS} live things already, the most a room can have."
        if problem:
            self._answer(player, "place", problem, room_id)
            return
        thing["id"] = new_id(layer)
        thing.update(by=player.player_id, by_name=player.name, at=int(time.time()))
        layer = dict(layer, things=layer["things"] + [thing])
        error = self._store(player, room_id, layer, f"placed {_a(placelib.KIND_NAMES[thing['kind']].lower())}"
                            + (f" ({thing['name']})" if thing.get("name") else ""))
        if error is None:
            self.last_place[player.player_id] = now
        self._answer(player, "place", error, room_id, id=thing["id"])

    def _on_change(self, player, message, room_id):
        layer, index, problem = self._find(player, room_id, message.get("id"), "change")
        if problem:
            self._answer(player, "change", problem, room_id)
            return
        old = layer["things"][index]
        thing, why = self._thing(player, message.get("thing"), kind=old["kind"])
        if why:
            self._answer(player, "change", why, room_id)
            return
        thing.update(id=old["id"], by=old.get("by", player.player_id), by_name=old.get("by_name", player.name),
                     at=old.get("at", int(time.time())))
        things = list(layer["things"])
        things[index] = thing
        error = self._store(player, room_id, dict(layer, things=things), f"changed {_label(old)}")
        self._answer(player, "change", error, room_id)

    def _on_move(self, player, message, room_id):
        layer, index, problem = self._find(player, room_id, message.get("id"), "move")
        x, y = placelib.to_number(message.get("x")), placelib.to_number(message.get("y"))
        room = self.server.rooms[room_id]
        if problem is None and (x is None or y is None or not room.contains(x, y)):
            problem = "That spot isn't in the room."
        if problem:
            self._answer(player, "move", problem, room_id)
            return
        thing = dict(layer["things"][index], x=x, y=y)
        things = list(layer["things"])
        things[index] = thing
        error = self._store(player, room_id, dict(layer, things=things), f"moved {_label(thing)}")
        self._answer(player, "move", error, room_id)

    def _on_remove(self, player, message, room_id):
        layer, index, problem = self._find(player, room_id, message.get("id"), "remove")
        if problem:
            self._answer(player, "remove", problem, room_id)
            return
        thing = layer["things"][index]
        things = [t for n, t in enumerate(layer["things"]) if n != index]
        whose = "" if self._own(player, thing) else f" (placed by {thing.get('by_name', '?')})"
        error = self._store(player, room_id, dict(layer, things=things), f"removed {_label(thing)}{whose}")
        self._answer(player, "remove", error, room_id)

    def _on_saveshop(self, player, message, _room_id):
        """(16d) Staff make or change one of the server's own shops."""
        shop_id = message.get("id")
        if not self._staff(player):
            self._answer(player, "saveshop", "Only staff can make the server's shops.")
            return
        if self.rules.live_placing == "off":
            self._answer(player, "saveshop", "Placing things is turned off on this server.")
            return
        if not (isinstance(shop_id, str) and _ID.fullmatch(shop_id)):
            self._answer(player, "saveshop", "That shop's name can't be used.")
            return
        if shop_id not in self.shops and len(self.shops) >= shoplib.MAX_SHOPS:
            self._answer(player, "saveshop", f"The server has {shoplib.MAX_SHOPS} shops already.")
            return
        shop, _problems = shoplib.check_shop(message.get("shop"), "shop")
        if len(json.dumps(shop)) > shoplib.MAX_FILE_BYTES:
            self._answer(player, "saveshop", "That shop is too big. Make its words shorter.")
            return
        try:
            write_json_atomic(self.folder / "shops" / f"{shop_id}.json", shop)
        except OSError as err:
            self.server.log(f"[live] couldn't save shops/{shop_id}.json: {err}")
            self._answer(player, "saveshop", f"The server couldn't save it ({err}).")
            return
        new = shop_id not in self.shops
        self.shops[shop_id] = shop
        self.server.mod.note_live(player, f"{'made' if new else 'changed'} the server shop {shop['name']}")
        for other in self._joined():
            other.conn.send({"t": "live", "do": "shops", "shops": self.shops})
        self._answer(player, "saveshop", None, shop=shop_id)

    def _find(self, player, room_id, thing_id, action: Any):
        """(layer, index of the thing, problem) for changing one thing."""
        layer = self.rooms.get(room_id) or placelib.empty()
        index = next((n for n, t in enumerate(layer["things"]) if t["id"] == thing_id), None)
        if index is None:
            return layer, None, "That isn't there any more."
        thing = layer["things"][index]
        if not self._staff(player) and not self._own(player, thing):
            return layer, index, f"Only staff can {action} things someone else placed."
        if action != "remove" and self.rules.live_placing == "off":
            return layer, index, "Placing things is turned off on this server."
        if action != "remove" and not self._staff(player) and self._may_place(player, room_id):
            return layer, index, self._may_place(player, room_id)
        return layer, index, self._locked(player, room_id)

    def _thing(self, player, raw, kind=None):
        """(a checked thing, problem): one thing from /place or F > Edit, as this player may
        place it."""
        if not isinstance(raw, dict):
            return None, "That thing is missing."
        raw = dict(raw, id="x")
        if kind is not None:
            raw["kind"] = kind
        if not self._staff(player):
            raw.pop("script", None)   # (players' things only say words)
        layer, problems = placelib.check_layer({"format": 1, "things": [raw]}, "it")
        if not layer["things"]:
            return None, problems[0].split(": ", 1)[-1] if problems else "That thing can't be placed."
        thing = layer["things"][0]
        for key in ("by", "by_name", "at"):
            thing.pop(key, None)
        if thing["kind"] == "shop" and thing.get("shop"):   # (16d: a shopkeeper opens a shop that's there)
            if thing.get("server") and thing["shop"] not in self.shops:
                return None, "That server shop isn't there (make it with New server shop)."
            if not thing.get("server") and self.server.world.shops().get(thing["shop"]) is None:
                return None, "That shop isn't in this world."
        if self._staff(player):
            return thing, None
        if thing["kind"] not in PLAYER_KINDS:
            return None, "Players can place people, signs and decorations."
        for page in (thing.get("talk") or {}).get("pages", []):
            page.pop("effects", None)
            page.pop("companion", None)   # (20b: nor someone's companion's words)
        sprite = thing.get("sprite")
        if sprite and sprite.startswith("~") and sprite[1:] != player.own.get("look_fp"):
            return None, "Players' things can look like the world's looks, the game's, or your own character."
        return thing, None

    def _count(self, pid):
        return sum(1 for layer in self.rooms.values() for t in layer["things"] if t.get("by") == pid)

    def _store(self, player, room_id, layer, what):
        """Keep a room's new live things, note it, and tell everyone. Returns a problem or None."""
        layer = placelib.clean(layer)
        if len(json.dumps(layer)) > MAX_LAYER_BYTES:
            return "That's more than a room's live things can hold. Make the words shorter, or place less."
        try:
            self._write(room_id, layer, player, what)
        except OSError as err:
            self.server.log(f"[live] couldn't save live/{room_id}.json: {err}")
            return f"The server couldn't save it ({err})."
        checked, _problems = placelib.check_layer(layer)
        if placelib.is_empty(checked):
            self.rooms.pop(room_id, None)
        else:
            self.rooms[room_id] = checked
        self.server._atlas = None   # (19f.3: travel doors, areas and a room's battles are read again)
        self.server.mod.note_live(player, f"{what} in {room_id}")
        self._want_looks(player, checked)
        self._broadcast(room_id)
        return None

    def _want_looks(self, player, layer):
        """Shared looks ("~fingerprint") the server doesn't have yet: asked from whoever
        placed them (games that want them wait for them, as for players' own looks)."""
        if player is None:
            return
        looks = {t.get("sprite") for t in layer["things"]} | {c.get("sprite") for c in layer["tiled"].values()}
        items = [(LOOK, look[1:]) for look in looks if isinstance(look, str) and look.startswith("~")]
        new = [item for item in items if self.server.content.find(*item) is None
               and item[1] not in self.server.common and item not in player.wanted]
        if new:
            player.wanted.update(new)
            player.conn.send({"t": "want", "items": [list(item) for item in new]})

    def _write(self, room_id, layer, player, what):
        path = self.folder / f"{room_id}.json"
        if placelib.is_empty(layer):
            if path.exists():
                path.unlink()
        else:
            write_json_atomic(path, layer)
        history = self.folder / "history" / room_id
        history.mkdir(parents=True, exist_ok=True)
        stamp = time.time()
        entry = {"at": stamp, "by": player.player_id if player else None,
                 "by_name": player.name if player else "the server", "what": what, "layer": layer}
        write_json_atomic(history / f"{int(stamp * 1000)}.json", entry)
        saves = sorted(history.glob("*.json"))
        old: Any
        for old in saves[:-HISTORY]:
            try:
                old.unlink()
            except OSError:
                pass

    def _saves(self, room_id):
        """[(path, entry)] of a room's saves, newest first."""
        out = []
        for path in sorted((self.folder / "history" / room_id).glob("*.json"), reverse=True):
            try:
                entry = read_json(path, 4 * 1024 * 1024)
            except (OSError, ValueError):
                continue
            if isinstance(entry, dict) and isinstance(entry.get("at"), (int, float)):
                out.append((path, entry))
        return out

    def _on_history(self, player, _message, room_id):
        if not self._restorer(player):
            self._answer(player, "history", "Only the owner and admins can put a room back.", room_id)
            return
        saves = [{"at": e["at"], "by_name": str(e.get("by_name", "?"))[:40], "what": str(e.get("what", ""))[:120]}
                 for _p, e in self._saves(room_id)]
        player.conn.send({"t": "live", "do": "history", "room": room_id, "saves": saves})

    def _on_restore(self, player, message, room_id):
        if not self._restorer(player):
            self._answer(player, "restore", "Only the owner and admins can put a room back.", room_id)
            return
        problem = self._locked(player, room_id)
        if problem:
            self._answer(player, "restore", problem, room_id)
            return
        at = message.get("at")
        entry: Any = next((e for _p, e in self._saves(room_id) if e["at"] == at), None)
        if entry is None:
            self._answer(player, "restore", "That save isn't there any more.", room_id)
            return
        layer, _problems = placelib.check_layer(entry.get("layer"))
        when = time.strftime("%d %b %H:%M", time.localtime(at))
        error = self._store(player, room_id, layer, f"put the room back as it was on {when}")
        self._answer(player, "restore", error, room_id)

    def _on_report(self, player, message, room_id):
        layer = self.rooms.get(room_id) or placelib.empty()
        thing = next((t for t in layer["things"] if t["id"] == message.get("id")), None)
        if thing is None:
            self._answer(player, "report", "That isn't there any more.", room_id)
            return
        reason = message.get("reason")
        reason = " ".join(reason.split())[:200] if isinstance(reason, str) else ""
        text = self.server.mod.report_placed(player, thing, room_id, reason)
        self._answer(player, "report", None, room_id, note=text)

    def _on_removeall(self, player, message, _room_id):
        pid = message.get("player")
        if not self._staff(player) or not (isinstance(pid, str) and _PID.fullmatch(pid)):
            self._answer(player, "removeall", "Only staff can do that.")
            return
        count = self.remove_all(player, pid)
        self._answer(player, "removeall", None, note=f"Removed {count} placed thing{'s' if count != 1 else ''}.")

    def remove_all(self, staff, pid):
        """Remove everything one player placed, in every room. Returns how many."""
        count = 0
        for room_id in list(self.rooms):
            layer = self.rooms[room_id]
            theirs = [t for t in layer["things"] if t.get("by") == pid]
            if not theirs:
                continue
            name = theirs[0].get("by_name", "?")
            count += len(theirs)
            kept = dict(layer, things=[t for t in layer["things"] if t.get("by") != pid])
            self._store(staff, room_id, kept, f"removed everything {name} placed ({len(theirs)})")
        return count

    def placed_by(self, pid):
        return self._count(pid)

    # --- Chat commands ---

    def _place_command(self, player, _rest, _face):
        if player.room is None:
            return None
        problem = self._may_place(player, player.room) or self._locked(player, player.room)
        if problem:
            return self.server.chat.reply(player, problem)
        staff = self._staff(player)
        kinds = list(placelib.KINDS) if staff else list(PLAYER_KINDS)
        player.conn.send({"t": "live", "do": "place_menu", "room": player.room, "kinds": kinds, "staff": staff})
        return None

    def _unstuck_command(self, player, _rest, _face):
        now: Any = time.monotonic()
        last: Any = self.last_unstuck.get(player.player_id)
        if player.battle:
            return self.server.chat.reply(player, "Not in a battle.")
        if last is not None and now - last < UNSTUCK_WAIT:
            return self.server.chat.reply(player, f"Once a minute: try again in {int(UNSTUCK_WAIT - (now - last)) + 1} s.")
        self.last_unstuck[player.player_id] = now
        player.conn.send({"t": "live", "do": "unstuck"})
        return None


def new_id(layer):
    """An id no thing in the room has had (placelib.unique_id)."""
    return placelib.unique_id(layer)


def _label(thing):
    kind = placelib.KIND_NAMES.get(thing.get("kind"), "thing").lower()
    return f"{_a(kind)}" + (f" ({thing['name']})" if thing.get("name") else "")


def _a(noun):
    return ("an " if noun[:1] in "aeiou" else "a ") + noun
