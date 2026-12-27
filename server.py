"""The game server: runs one world for everyone connected to it.

Hosting from the game runs this in the background. On a computer of its own (no window
needed):

    python server.py --world sandbox
    python server.py --world sandbox --port 7777 --name "Ray's server" --max 16 --data server_data
    python server.py --world sandbox --master master.example.com --listed

It needs pygame installed (for reading worlds) but no screen. With --master it checks in
with a master server (master.py), which gives it a join code and, with --listed, puts it
on the public list; --upnp asks the router to open the port (see upnp.py).

The world must be installed there too (Worlds/ or UserData/worlds/). Progress is kept
in the data folder: progress/<player id>/<character id>.json.

What the server checks
    Joining:   the same protocol, the same world (by id and content hash), a valid
               character, and a signed challenge proving the player's identity
               (identity.py). Joining again with the same identity replaces the old
               connection (after a crash, say).
    Versions:  (16b.5) each player's game version (versions.py) is kept, logged when it
               differs from the server's and passed on in the roster. Another version is
               let in unless the rules turn other versions away; a message type the
               server doesn't know is ignored from a player on another version (it may
               be from a newer game) instead of dropping them.
    Moving:    rooms must exist; positions must be inside the room and no faster than
               running (a script's "place" is marked as a jump and only bounds-checked).
               A move that fails is answered with "correct", and the game snaps back.
    Saves:     cleaned through GameState before they're written.
    Traffic:   message size, message rate and the time to finish joining are limited.
    Sharing:   players' own looks, voices and portraits are uploaded once (the server
               asks for what it doesn't have), checked against their fingerprints,
               kept in <data>/content, and passed to players who ask (sharing.py).
    Chat:      who hears each line (nearby, the room, a whisper, everyone for OOC), its
               length and how fast players send; commands too (chat.py).
    Staff:     owners, admins and moderators by identity; mutes, kicks and bans (a
               banned player can't join), reports and the admin log, in staff.json,
               bans.json and so on in the data folder (moderation.py). The host of a
               game is its owner; for this command, list the owner's player id in
               staff.json ("owner": [...]) or pass --owner.
    Rules:     the host's rules (rules.json in the data folder, see serverrules.py):
               looks and voices are checked by fingerprint on joining (block, or a
               stand-in everyone sees); players must agree to the written rules before
               they can move; saves lose items that aren't allowed and keep stats in
               their limits. Changing the rules tells everyone online at once.
    Placing:   (16c.5) things placed in rooms while the server runs (liveplace.py): who
               may place what (the rules' "live" part), one editor per room, the
               admin log, reports, and each room's last saves in <data>/live/; (16d)
               the server's own shops in <data>/live/shops/.
    Shops:     (16d) players' own shops (/shop, playershops.py): who may open one (the
               rules' "shops" part), one customer at a time, and every sale checked and
               held by both games before it's finished; sales go in the admin log.
    Sharing:   (17a) players who don't have the world (or have another copy) download it
               from the server, on a connection of their own, file by file (worldshare.py).
    Trades:    (16e) two players swap items and money (trades.py): Z on someone or /trade,
               who may ask (the rules' "trades" part), both confirm, and the swap is held
               by both games before it's finished; trades go in the admin log.
    Fights:    (20.5a) serious fights between two players (serious.py): the server holds
               what's at stake (fights.json), plays the attacks itself to decide what
               hits, and keeps everybody's record (records.json).
Scripts still run in each player's game, but whatever a modified game gives itself is
cleaned out by the rules when it saves.
"""
import argparse
import json
import math
import os
import queue
import re
import secrets
import selectors
import signal
import socket
import threading
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")   # no pygame greeting in a server log

import identity
import soulstates   # (19a)
from abilities import clean_elements, clean_kind   # (19f.1)
import areas   # (19f.3)
import builtabilities   # (19f.2)
import people   # (19f.3)
from battlerelay import BattleRelay
from chat import ChatService
from moderation import Moderation
from assets import LOOK, PORTRAITS, VOICE, Checker, list_looks, list_voices, world_assets
from characters import MAX_BIO, MAX_NAME, clean_text
from gamestate import GameState
from games import Games   # (19f.3)
from companionrelay import CompanionRelay   # (20b)
from parties import Parties   # (20a)
from liveplace import LiveRooms
from playershops import PlayerShops
from serious import SeriousFights   # (20.5a)
from trades import Trades
from worldshare import WorldShare
from netproto import (DEFAULT_PORT, DISCOVER_MAGIC, DISCOVERY_PORT, FACINGS, JOIN_PREFIX, MAX_MESSAGE, PROTOCOL,
                      Connection, ProtocolError)
from rendezvous import MasterLink, master_address
from upnp import PortMapping
from versions import FEATURES, VERSION, clean as clean_version, has as version_has, note as version_note, \
    shown as shown_version
from saves import progress_from_dict, read_json, write_json_atomic
from serverrules import load_rules, parse_rules, save_rules
from sharing import OLD_LIMITS, ContentStore, Incoming, Outgoing, ShareError, in_parts
from world_library import file_list, list_hash
from worlds import WorldError, open_world

TICK = 1 / 15              # how often moves are sent on
PING_EVERY = 5.0
TIMEOUT = 30.0             # silence before a player is dropped
JOIN_TIMEOUT = 10.0        # time allowed to finish joining
RATE_WINDOW = 2.0
RATE_MESSAGES = 240        # per RATE_WINDOW
SAVE_EVERY = 0.25          # at most one save per this many seconds
RUN_SPEED = 150            # overworld.RUN_SPEED, the fastest a player moves
MOVE_SLACK = 24            # pixels of leeway for lag
EDGE = 8                   # pixels a position may be outside its room
DEFAULT_MAX_PLAYERS = 16
LINGER = 2.0               # seconds a closing connection is drained, so goodbyes arrive

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_NPC_PATH = 32          # (19e) spots in one cutscene move
MAX_ROOM_NPCS = 64         # characters remembered moved in one room
NPC_CURVES = ("linear", "in", "out", "in_out", "back", "bounce", "elastic", "steps")
_CHARACTER_ID = re.compile(r"[0-9a-f]{12}")
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")


class RoomInfo:
    """What the server needs to know about a room: its size (read straight from the .tmj,
    so the server never loads any images)."""

    def __init__(self, path):
        data = read_json(path, 16 * 1024 * 1024)
        self.width = int(data["width"]) * int(data["tilewidth"])
        self.tile = int(data["tilewidth"])     # how far chat carries is counted in tiles
        self.height = int(data["height"]) * int(data["tileheight"])

    def contains(self, x, y):
        return -EDGE <= x <= self.width + EDGE and -EDGE <= y <= self.height + EDGE


class Player:
    def __init__(self, server, conn):
        self.server = server
        self.id = server.next_id()
        self.conn = conn
        self.outgoing = Outgoing(conn.send)   # (17c fix 1) content going to them in parts
        self.incoming = Incoming()            # (17c fix 1) and theirs arriving in parts
        self.told_big = False                 # (17c fix 1) told their version can't see some looks
        self.status = "new"        # new -> challenged -> joined
        self.connected_at = self.seen = time.monotonic()
        self.nonce = None
        self.public = None
        self.player_id = None
        self.character = None
        self.name = "?"
        self.look = {"name": "player", "fp": None}
        self.voice = "default"
        self.voice_fp = None
        self.portraits = None      # {"fp", "faces"} when they have (allowed) portraits
        self.own = {"look_fp": None, "voice_fp": None, "look": "player", "voice": "default",
                    "portraits": None}                 # what they'd wear without the rules
        self.wear = {"look": None, "voice": None}      # stand-ins worn here (None: their own)
        self.wanted = set()        # (kind, fp) of their own content the server asked for
        self.fetches = 0
        self.wear_reasons = []
        self.agreed = False
        self.room = None
        self.x = self.y = 0.0
        self.facing = "down"
        self.walking = self.running = False
        self.action = None
        self.flip = False         # (20.5a fix 3) that pose is mirrored
        self.form = None           # (17c) the form of their look they're in (sprites.py)
        self.moved_at = 0.0
        self.dirty = False
        self.last_save = 0.0
        self.recent = []           # times of recent messages, for the rate limit
        self.chat_times = []       # times of recent chat lines (chat.py)
        self.afk = None            # away (/afk): the reason ("" for none), or None
        self.last_msg_from = None  # who sent them a private message last (for /reply)
        self.crew = []             # (20b) companions behind them: [[id, how far behind], ...]
        self.battle = False        # in a battle (others see it on their name tag)
        self.editing = None        # (16c.5) the room they're editing live (name tag: "(editing)")
        self.shop = None           # (16d) their open shop's setup (name tag: "(shop)"), playershops.py
        self.shopping = None       # (16d) the Player whose shop they're in (name tag: "(shopping)")
        self.customer = None       # (16d) who's in their shop
        self.trading = None        # (16e) the trade they're in (name tag: "(trading)"), trades.py
        self.serious = None        # (20.5a) the stakes they're agreeing on, or the fight they're in (serious.py)
        self.lv = None             # (20.5c) as they last saved: who can be attacked goes by it (attacks.py; None: not known yet)
        self.purpose = "join"      # (17a) or "download": a connection only fetching the world
        self.download = None       # (17a) worldshare.Download
        self.version = None        # their game's version, as their hello said (16b.5)
        self.soul = "red"          # (19a) their SOUL colour (kept by the server when its rules lock it)
        self.built = None          # (19f.2) the ability built for their SOUL (kept with its colour when locked)
        self.spot = self.disguise = None   # (19f.3) hide and seek: the hiding spot they're in, or what they look like
        self.kind = None           # (19f.1) {"kind", "elements"}: what their character is (likewise)

    def snapshot(self):
        return {"id": self.id, "name": self.name, "look": self.look, "voice": self.voice,
                "voice_fp": self.voice_fp, "portraits": self.portraits, "x": self.x, "y": self.y,
                "facing": self.facing, "walking": self.walking, "running": self.running,
                "action": self.action, "form": self.form, **self._flipped(), "battle": self.battle, "editing": self.editing is not None,
                "shop": self.shop is not None, "shopping": self.shopping is not None,
                "trading": self.trading is not None, **self.server.games.show(self), **self.server.serious.status(self),
                **self.server.companions.shown(self)}   # (20b)

    def motion(self):
        return {"id": self.id, "x": self.x, "y": self.y, "facing": self.facing,
                "walking": self.walking, "running": self.running, "action": self.action, "form": self.form, **self._flipped()}

    def _flipped(self):
        return {"flip": True} if self.flip and self.action else {}


class Server:
    stop_reason: str

    def __init__(self, world_id, port=DEFAULT_PORT, name="Linked Reality server", data_dir=None,
                 max_players=DEFAULT_MAX_PLAYERS, lan=True, host="0.0.0.0", log=print,
                 master=None, listed=False, upnp=False, owner=None):
        """Raises WorldError if the world can't be opened. master: (host, port) of a master
        server to check in with; listed: on its public list; upnp: ask the router to open
        the port. owner: the player id of whoever hosts it (staff.json can name more)."""
        self.world = open_world(world_id)
        files = file_list(self.world.root)   # (17a: shared file by file with joiners, worldshare.py)
        self.world_hash = list_hash(files)
        self.share = WorldShare(self)
        self.share.list_files(files)
        self.rooms = {}
        self._atlas = None   # (19f.3)
        self.npcs = {}   # (19e) room id -> {character name: [x, y, facing]}: where cutscenes left them
        for room_id in self.world.room_ids():
            try:
                self.rooms[room_id] = RoomInfo(self.world.root / "rooms" / f"{room_id}.tmj")
            except (OSError, ValueError, KeyError, TypeError) as err:
                log(f"[server] room {room_id} skipped: {err}")
        self.name = " ".join(clean_text(name, 40).split()) or "Linked Reality server"
        self.port = port
        self.host = host
        self.lan = lan
        self.max_players = max(1, int(max_players))
        self.data_dir = Path(data_dir) if data_dir else Path("server_data")
        self.log = log
        self.players = {}           # socket -> Player
        self.closing = {}           # socket -> (Connection, deadline): saying goodbye
        self._next_id = 0
        self.selector = None
        self.listener: Any = None
        self.discovery: Any = None
        self.stopping = False
        self.thread = None
        self.last_tick = self.last_ping = 0.0
        self.master, self.listed, self.upnp = master, listed, upnp
        self.link = None            # rendezvous.MasterLink, with a master
        self.router = None          # upnp.PortMapping, with upnp
        self.public_info = {}       # info() as of the last tick, for other threads
        self.adopted = queue.SimpleQueue()   # connections from punching or the relay
        self.commands = queue.SimpleQueue()  # rule changes from the host's game
        self.rules_path = self.data_dir / "rules.json"
        self.rules, problems = load_rules(self.rules_path, self.world)
        for problem in problems:
            log(f"[server] rules.json: {problem}")
        self._use_rules(self.rules)
        try:
            agreed = read_json(self.data_dir / "agreed.json", 4 * 1024 * 1024)
        except (OSError, ValueError):
            agreed = {}
        self.agreed = agreed if isinstance(agreed, dict) else {}   # player id -> rules version
        try:   # (19a) the SOUL colours kept for players, when the rules lock them
            souls = read_json(self.data_dir / "souls.json", 4 * 1024 * 1024)
        except (OSError, ValueError):
            souls = None
        self.souls = {k: soulstates.clean(v) for k, v in souls.items()} if isinstance(souls, dict) else {}
        try:   # (19f.2) the abilities that go with them
            built = read_json(self.data_dir / "soul_abilities.json", 16 * 1024 * 1024)
        except (OSError, ValueError):
            built = None
        self.souls_built = {k: builtabilities.clean(v) for k, v in built.items()} if isinstance(built, dict) else {}
        try:   # (19f.1) what players are, when the rules lock it
            kinds = read_json(self.data_dir / "kinds.json", 4 * 1024 * 1024)
        except (OSError, ValueError):
            kinds = None
        self.kinds = {k: _kind_of(v) for k, v in kinds.items()} if isinstance(kinds, dict) else {}
        self.content = ContentStore(self.data_dir / "content", 100 * 1024 * 1024)
        self.waiting = {}          # (kind, fp) -> players waiting for that content
        self.common = {a.fingerprint for a in list_looks() + list_voices() if a.source == "builtin"}
        self.common |= {a.fingerprint for kind in (LOOK, VOICE) for a in world_assets(self.world.root, kind)}
        self.chat = ChatService(self)
        self.mod = Moderation(self, self.data_dir, owner)
        self.coop = BattleRelay(self)
        self.live = LiveRooms(self, self.data_dir)   # (16c.5) things placed while it runs
        self.shops = PlayerShops(self)   # (16d) players' own shops (/shop)
        self.trades = Trades(self)       # (16e) trades between two players (/trade)
        self.games = Games(self, self.data_dir)   # (19f.3) games at signs
        self.companions = CompanionRelay(self)   # (20b)
        self.parties = Parties(self)   # (20a) players who stay together (/party)
        self.serious = SeriousFights(self, self.data_dir)   # (20.5a) fights with something at stake

    # --- Starting and stopping ---

    def start(self):
        """Open the port. Raises OSError with a readable message if it can't."""
        self.selector = selectors.DefaultSelector()
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":   # on Windows this would let two servers share a port
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((self.host, self.port))
        except OSError as err:
            listener.close()
            raise OSError(f"Port {self.port} can't be used ({err.strerror or err}). "
                          "Is another server running? Try another port.") from None
        listener.listen(16)
        listener.setblocking(False)
        self.port = listener.getsockname()[1]
        self.listener = listener
        self.selector.register(listener, selectors.EVENT_READ, "listener")
        if self.lan:
            self._open_discovery()
        self.log(f"[server] {self.name}: {self.world.info.name} on port {self.port}"
                 + (", visible on the LAN" if self.discovery else "") + f" (game version {VERSION})")
        if self.master:
            key = identity.load_identity(self.data_dir / "server_key.json")
            self.link = MasterLink(self, self.master, key, self.listed, self.log)
        self.public_info = self.info()
        if self.link is not None:
            self.link.start()
        if self.upnp:
            self.router = PortMapping(self.port, log=self.log)
            threading.Thread(target=self._open_router, name="upnp", daemon=True).start()

    def _open_router(self):
        if self.router.open() and self.link is not None:
            self.link.recheck()   # the master can try reaching us directly now

    def adopt(self, conn):
        """Take a player's connection made some other way (hole punching, the relay).
        Safe to call from any thread."""
        self.adopted.put(conn)

    def status_lines(self):
        """How others can reach this server, for the PARTY tab."""
        lines = []
        if self.link is not None:
            lines.append(self.link.status_text())
        if self.router is not None:
            lines.append(self.router.status_text())
        return lines

    def _open_discovery(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", DISCOVERY_PORT))
        except OSError as err:
            sock.close()
            self.log(f"[server] LAN discovery is off: port {DISCOVERY_PORT} is busy ({err}). "
                     "Players can still join by address.")
            return
        sock.setblocking(False)
        self.discovery = sock
        self.selector.register(sock, selectors.EVENT_READ, "discovery")

    def run_in_background(self):
        self.thread = threading.Thread(target=self.serve_forever, name="server", daemon=True)
        self.thread.start()

    def serve_forever(self):
        try:
            while not self.stopping:
                self.step(0.02)
        finally:
            self._shut_down()

    def stop(self, reason="The server was closed."):
        """Ask the server to stop; everyone gets `reason`. Waits for the background thread."""
        self.stop_reason = reason
        self.stopping = True
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=3)

    def _shut_down(self):
        reason = getattr(self, "stop_reason", "The server was closed.")
        if self.link is not None:
            self.link.stop()
        self.serious.stopping()   # (20.5a: what's at stake goes back)
        while not self.adopted.empty():
            self.adopted.get().close()
        for player in list(self.players.values()):
            player.conn.send({"t": "bye", "reason": reason})
            player.conn.flush()
            player.conn.close()
        self.players.clear()
        for sock in list(self.closing):
            self._finish_close(sock)
        for sock in (self.listener, self.discovery):
            if sock is not None:
                try:
                    self.selector.unregister(sock)
                except (KeyError, ValueError):
                    pass
                sock.close()
        self.listener = self.discovery = None
        if self.selector is not None:
            self.selector.close()
        if self.router is not None:
            self.router.close()
        self.log(f"[server] {self.name} stopped")

    # --- The loop ---

    def step(self, timeout=0.0):
        while not self.adopted.empty():
            self._adopt(self.adopted.get())
        while not self.commands.empty():
            self._set_rules(self.commands.get())
        for key, events in self.selector.select(timeout):
            if key.data == "listener":
                self._accept()
            elif key.data == "discovery":
                self._answer_discovery()
            elif key.data == "closing":
                self._drain(key.fileobj)
            else:
                player: Any = self.players.get(key.fileobj)
                if player is None:
                    continue
                if events & selectors.EVENT_READ:
                    self._read(player)
                if events & selectors.EVENT_WRITE and not player.conn.closed:
                    player.conn.flush()
        now = time.monotonic()
        for sock, (conn, deadline) in list(self.closing.items()):
            if now > deadline:
                self._finish_close(sock)
        if now - self.last_tick >= TICK:
            self.last_tick = now
            self._send_moves()
            self.shops.tick()   # (16d: sales nobody answered are called off)
            self.trades.tick()  # (16e: likewise trade requests and swaps)
            self.games.tick()   # (19f.3)
            self.parties.tick()   # (20a: invites nobody answered)
            self.serious.tick()   # (20.5a: turns and requests that ran out)
            self.coop.tick()   # (20.5b: friendly battles whose attacks are ready)
            self.public_info = self.info()
            if self.router is not None and self.router.due():
                threading.Thread(target=self.router.renew, name="upnp", daemon=True).start()
        if now - self.last_ping >= PING_EVERY:
            self.last_ping = now
            for player in list(self.players.values()):
                if player.status in ("joined", "download"):   # (17a: downloads are kept alive too)
                    player.conn.send({"t": "ping"})
        self.share.pump()   # (17a: world downloads, paced)
        for player in self.players.values():
            player.outgoing.expire(now)   # (17c fix 1)
        for player in list(self.players.values()):
            settled = player.status in ("joined", "download")
            limit = TIMEOUT if settled else JOIN_TIMEOUT
            if now - (player.seen if settled else player.connected_at) > limit:
                self._drop(player, "Timed out.")
            elif player.conn.closed:
                self._drop(player, None)
            else:
                self._watch(player)

    def next_id(self):
        self._next_id += 1
        return self._next_id

    def _watch(self, player):
        events = selectors.EVENT_READ | (selectors.EVENT_WRITE if player.conn.wants_write else 0)
        try:
            self.selector.modify(player.conn.sock, events)
        except (KeyError, ValueError, OSError):
            pass

    def _accept(self):
        while True:
            try:
                sock, address = self.listener.accept()
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return
            conn = Connection(sock, address)
            if len(self.players) >= self.max_players * 2 + 8:   # half-open connections too
                conn.send({"t": "refuse", "reason": "The server is busy. Try again soon."})
                conn.close()
                continue
            player = Player(self, conn)
            self.players[sock] = player
            self._register(sock)

    def _register(self, sock):
        """Watch a new connection. One that closed earlier in this step is still watched until
        the step ends, and the system may already have given its number to this one: let that
        player go first (otherwise the server would stop)."""
        stale = self.selector.get_map().get(sock.fileno())
        if stale is not None and stale.fileobj is not sock:
            old: Any = self.players.get(stale.fileobj)
            if old is not None:
                self._drop(old, None)
            else:
                self._finish_close(stale.fileobj)
        self.selector.register(sock, selectors.EVENT_READ)

    def _adopt(self, conn):
        if len(self.players) >= self.max_players * 2 + 8:
            conn.send({"t": "refuse", "reason": "The server is busy. Try again soon."})
            conn.close()
            return
        player = Player(self, conn)
        self.players[conn.sock] = player
        self._register(conn.sock)
        if conn.inbox:   # it may have said hello already
            self._read(player)

    def _answer_discovery(self):
        while True:
            try:
                data, address = self.discovery.recvfrom(512)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return
            if data.strip() == DISCOVER_MAGIC:
                reply = json.dumps(self.info()).encode("utf-8")
                try:
                    self.discovery.sendto(reply, address)
                except OSError:
                    pass

    def _read(self, player):
        try:
            messages = player.conn.receive()
        except ProtocolError as err:
            self._drop(player, f"Sent something the server couldn't read ({err}).")
            return
        now = time.monotonic()
        player.recent = [t for t in player.recent if now - t < RATE_WINDOW]
        player.recent += [now] * len(messages)
        if len(player.recent) > RATE_MESSAGES:
            self._drop(player, "Too many messages.")
            return
        for message in messages:
            if player.conn.closed or player.conn.sock not in self.players:
                return
            player.seen = now
            handler = getattr(self, f"_on_{message['t']}", None)
            if handler is None and player.status == "joined" and player.version != VERSION:
                continue   # (16b.5: a game of another version may send what this one doesn't know)
            if handler is None or (player.status != "joined"
                                   and message["t"] not in ("info", "rules", "hello", "prove", "bye",
                                                            "getworld", "want", "pong")):
                self._drop(player, f"Sent an unexpected message ({message['t'][:20]}).")
                return
            handler(player, message)

    def _drop(self, player, reason):
        """Disconnect a player (telling them why, if there's a reason)."""
        sock = player.conn.sock
        if self.players.get(sock) is not player:
            return
        if reason and not player.conn.closed:
            player.conn.send({"t": "bye", "reason": reason})
            player.conn.flush()
        del self.players[sock]
        try:
            self.selector.unregister(sock)
        except (KeyError, ValueError):
            pass
        self._linger(player.conn)
        for item in list(player.wanted):   # what others were waiting for won't come now
            player.wanted.discard(item)
            self._give_up_waiting(item)
        for waiters in self.waiting.values():
            if player in waiters:
                waiters.remove(player)
        self.share.leaving(player)   # (17a: a download, or its place in line)
        if player.status == "joined":
            self.shops.leaving(player, game=True)   # (16d: their shop closes; a customer leaves it)
            self.trades.leaving(player, game=True)  # (16e: their trade or request ends)
            self.serious.leaving(player, game=True)   # (20.5a: their fight waits a minute for them)
            self.games.leaving(player)              # (19f.3: nor are they in a game any more)
            self.parties.leaving(player)            # (20a: out of their party)
            self._leave_room(player)
            self.companions.leaving(player)   # (20b)
            self.log(f"[server] {player.name} left" + (f" ({reason})" if reason else ""))
            self._send_roster()
            self.chat.left(player)
            self.coop.left(player)
            self.live.left(player)

    def drop(self, player, reason):
        """Disconnect a player, telling them why (a kick or a ban)."""
        self._drop(player, reason)

    def _linger(self, conn):
        """Close gently: stop sending, and read (and ignore) whatever the other side still
        sends for a moment. Closing with unread data would reset the connection, and the
        goodbye we just sent could be lost before the other side reads it."""
        if conn.closed:
            return
        conn.flush()
        try:
            conn.sock.shutdown(socket.SHUT_WR)
            self.selector.register(conn.sock, selectors.EVENT_READ, "closing")
        except (OSError, ValueError, KeyError):
            conn.close()
            return
        self.closing[conn.sock] = (conn, time.monotonic() + LINGER)

    def _drain(self, sock):
        while True:
            try:
                data = sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                data = b""
            if not data:
                self._finish_close(sock)
                return

    def _finish_close(self, sock):
        conn, _deadline = self.closing.pop(sock, (None, 0))
        try:
            self.selector.unregister(sock)
        except (KeyError, ValueError):
            pass
        if conn is not None:
            conn.close()

    # --- Joining ---

    def info(self):
        joined = sum(1 for p in self.players.values() if p.status == "joined")
        return {"t": "info", "name": self.name, "protocol": PROTOCOL, "game": VERSION,
                "world": {"id": self.world.info.id, "name": self.world.info.name,
                          "version": self.world.info.version, "hash": self.world_hash},
                "players": joined, "max": self.max_players, "port": self.port,
                "rules": None if self.rules.empty else self.rules_version,
                "other_versions": self.rules.other_versions,
                "share": self.rules.share_world, "size": self.share.total,   # (17a)
                **({"key": self.link.key.public_hex, "code": self.link.code} if self.link else {})}

    def _on_info(self, player, _message):
        player.conn.send(self.info())
        player.conn.flush()
        self._drop(player, None)

    def _on_rules(self, player, _message):
        """Someone choosing a character asks for the rules (so the picker can show them)."""
        player.conn.send(self._rules_message())
        if player.status != "joined":
            player.conn.flush()
            self._drop(player, None)

    def _rules_message(self, **extra):
        return dict({"t": "rules", "rules": self.rules.to_dict(), "version": self.rules_version}, **extra)

    # --- Rules ---

    def update_rules(self, rules):
        """New rules from the host (any thread): saved, then in force for everyone."""
        self.commands.put(rules)

    def _use_rules(self, rules):
        self.rules = rules
        self.rules_version = rules.version
        self.checker = Checker(rules.character_rule(self.world), self.world.root)
        self.limits = rules.limits(self.world)

    def _set_rules(self, rules):
        try:
            save_rules(self.rules_path, rules)
        except OSError as err:
            self.log(f"[server] couldn't save the rules: {err}")
        self._use_rules(rules)
        self.public_info = self.info()
        if self.link is not None:
            self.link.rules_changed()
        self.log(f"[server] the rules changed ({len(rules.rules)} written rules)")
        self._send_roster()   # (19f.3: who steps aside)
        self.parties.rules_changed()   # (20a)
        self.companions.rules_changed()   # (20b)
        for player in [p for p in self.players.values() if p.status == "joined"]:
            status, reasons, wear = self._judge(player.own)
            if status == "blocked":
                self._drop(player, "The host changed the rules. " + " ".join(reasons))
                continue
            player.agreed = rules.empty or self.agreed.get(player.player_id) == self.rules_version
            player.conn.send(self._rules_message(agreed=player.agreed))
            if wear != player.wear:
                self._dress(player, wear)
                player.conn.send({"t": "wear", "look": player.look, "voice": player.voice,
                                  "portraits": player.portraits, "reasons": reasons})
                self._ask_for_content(player)
                for other in self._in_room(player.room) if player.room else []:
                    if other is not player:
                        other.conn.send({"t": "appear", "player": player.snapshot()})

    def rules_for_master(self):
        """The rules to give the master server (it hands them to players choosing a
        character), or None if they're too big for it to keep."""
        rules = self.rules.to_dict()
        return rules if len(json.dumps(rules)) <= 32 * 1024 else None

    def _judge(self, own):
        """(status, reasons, wear) for a character's look, voice and portraits under the rules."""
        checker = self.checker
        wear: dict = {"look": None, "voice": None, "portraits": True}
        if checker.open:
            return "ok", [], wear
        reasons = []
        look_ok = checker.allows_print(LOOK, own["look_fp"])
        voice_ok = checker.allows_print(VOICE, own["voice_fp"])
        if own["portraits"] and not checker.allows_print(PORTRAITS, own["portraits"]["fp"]):
            wear["portraits"] = False
        if not look_ok:
            reasons.append("Your look isn't allowed on this server.")
        if not voice_ok:
            reasons.append("Your voice isn't allowed on this server.")
        if not reasons:
            if not wear["portraits"]:
                return "stand_in", ["Your portraits aren't allowed here, so you show without them."], wear
            return "ok", [], wear
        if checker.rule.not_allowed == "block":
            return "blocked", reasons + ["Pick a character whose look and voice are allowed."], wear
        for ok, kind, key in ((look_ok, LOOK, "look"), (voice_ok, VOICE, "voice")):
            if not ok:
                asset = checker.stand_in(kind)
                wear[key] = asset.name if asset is not None else ("player" if kind == LOOK else "default")
                wear[f"{key}_fp"] = asset.fingerprint if asset is not None else None
                reasons.append(f"Here you wear {asset.title if asset else 'a stand-in'} instead."
                               if kind == LOOK else "Here you use a stand-in voice instead.")
        if not wear["portraits"]:
            reasons.append("Your portraits aren't allowed here, so you show without them.")
        return "stand_in", reasons, wear

    @staticmethod
    def _dress(player, wear):
        """Put on the stand-ins in `wear` (or the player's own look, voice and portraits)."""
        own = player.own
        player.wear = wear
        player.look = ({"name": wear["look"], "fp": wear.get("look_fp")} if wear["look"]
                       else {"name": own["look"], "fp": own["look_fp"]})
        player.voice = wear["voice"] or own["voice"]
        player.voice_fp = wear.get("voice_fp") if wear["voice"] else own["voice_fp"]
        player.portraits = own["portraits"] if wear.get("portraits", True) else None

    # --- Sharing looks, voices and portraits (sharing.py) ---

    def _worn_content(self, player):
        """(kind, fp) of the player's own things others will want to see or hear."""
        items = []
        if not player.wear["look"] and player.look.get("fp"):
            items.append((LOOK, player.look["fp"]))
        if not player.wear["voice"] and player.voice_fp:
            items.append((VOICE, player.voice_fp))
        if player.portraits:
            items.append((PORTRAITS, player.portraits["fp"]))
        return [(k, fp) for k, fp in items if fp not in self.common and self.content.find(k, fp) is None]

    def want_from(self, player, items):
        """(20c) Ask for things a companion they made wears, like for their own."""
        self._ask_for(player, [(k, fp) for k, fp in items if fp not in self.common and self.content.find(k, fp) is None])

    def _ask_for_content(self, player):
        self._ask_for(player, self._worn_content(player))

    @staticmethod
    def _ask_for(player, items):
        new = [item for item in items if item not in player.wanted]
        if new:
            player.wanted.update(new)
            player.conn.send({"t": "want", "items": [list(item) for item in new]})

    def _on_content(self, player, message):
        item = (message.get("kind"), message.get("fp"))
        if item not in player.wanted:
            return   # only what the server asked them for
        player.wanted.discard(item)
        try:
            self.content.add(message)
        except ShareError as err:
            self.log(f"[server] {player.name}'s {item[0]} couldn't be used: {err}")
            self._give_up_waiting(item)
            return
        for waiter in self.waiting.pop(item, []):
            if waiter.status == "joined" and not waiter.conn.closed:
                self._send_content(waiter, item)

    def _send_content(self, player, item):
        """(17c fix 1) Kept content to a player: in parts to a copy of 17c fix 1 or newer
        when it's bigger than one part; as one message to an older copy, when it's within
        what that takes (OLD_LIMITS), else not at all (they see the default), and they're
        told once why."""
        message = self.content.message(*item)
        if message is None:
            player.conn.send({"t": "missing", "kind": item[0], "fp": item[1]})
            return
        if version_has(player.version, "big_looks"):
            if in_parts(message):
                player.outgoing.add(message)
            else:
                player.conn.send(message)
            return
        size = sum(len(text) * 3 // 4 for text in message["files"].values())
        if size <= OLD_LIMITS[item[0]] + 1024 and len(json.dumps(message)) < MAX_MESSAGE - 1024:
            player.conn.send(message)
            return
        player.conn.send({"t": "missing", "kind": item[0], "fp": item[1]})
        if not player.told_big:
            player.told_big = True
            self.chat.tell(player, f"Some players here have looks that need {shown_version(FEATURES['big_looks'])} "
                           "or newer to see.")

    def _on_content_part(self, player, message):
        """(17c fix 1) Part of their own content the server asked for."""
        item = (message.get("kind"), message.get("fp"))
        if item not in player.wanted:
            return
        try:
            whole = player.incoming.add(message)
        except ShareError as err:
            self.log(f"[server] {player.name}'s {item[0]} came in a bad part: {err}")
            return
        player.conn.send({"t": "content_ok", "kind": item[0], "fp": item[1], "n": message.get("n")})
        if whole is not None:
            self._on_content(player, whole)

    @staticmethod
    def _on_content_ok(player, message):
        """(17c fix 1) They have a part of what's going to them in parts."""
        player.outgoing.ack(message.get("kind"), message.get("fp"), message.get("n"))

    def _on_fetch(self, player, message):
        item = (message.get("kind"), message.get("fp"))
        player.fetches += 1
        if player.fetches > 500 or not isinstance(item[1], str):
            return
        if self.content.find(*item) is not None:
            self.content.touch(*item)
            self._send_content(player, item)
        elif any(item in p.wanted for p in self.players.values() if p is not player):
            waiters = self.waiting.setdefault(item, [])
            if player not in waiters:
                waiters.append(player)
        else:
            player.conn.send({"t": "missing", "kind": item[0], "fp": item[1]})

    def _on_cant_share(self, player, message):
        """The player can't send something we asked for (too big to share, say)."""
        item = (message.get("kind"), message.get("fp"))
        if item in player.wanted:
            player.wanted.discard(item)
            self._give_up_waiting(item)

    def _give_up_waiting(self, item):
        if any(item in p.wanted for p in self.players.values()):
            return   # someone else may still send it
        for waiter in self.waiting.pop(item, []):
            if not waiter.conn.closed:
                waiter.conn.send({"t": "missing", "kind": item[0], "fp": item[1]})

    def _on_agree(self, player, message):
        if message.get("version") != self.rules_version:
            player.conn.send(self._rules_message(agreed=False))   # they changed meanwhile
            return
        player.agreed = True
        self.agreed[player.player_id] = self.rules_version
        try:
            write_json_atomic(self.data_dir / "agreed.json", self.agreed)
        except OSError as err:
            self.log(f"[server] couldn't note that {player.name} agreed: {err}")
        player.conn.send({"t": "agreed", "version": self.rules_version})

    def _on_hello(self, player, message):
        if player.status != "new":
            self._drop(player, "Said hello twice.")
            return
        problem = self._check_hello(message)
        if problem:
            self.refuse(player, problem)
            return
        character = message["character"]
        player.version = clean_version(message.get("game"))
        player.public = message["player"]
        player.player_id = identity.player_id(player.public)
        player.name = " ".join(clean_text(character["name"], MAX_NAME).split())
        look = character.get("look") if isinstance(character.get("look"), dict) else {}
        look_name = look.get("name") if isinstance(look.get("name"), str) and _ID.fullmatch(look["name"]) else "player"
        fp = look.get("fp") if isinstance(look.get("fp"), str) and _FINGERPRINT.fullmatch(look["fp"]) else None
        player.look = {"name": look_name, "fp": fp}
        voice = character.get("voice")
        player.voice = voice if isinstance(voice, str) and _ID.fullmatch(voice) else "default"
        voice_fp = character.get("voice_fp")
        voice_fp = voice_fp if isinstance(voice_fp, str) and _FINGERPRINT.fullmatch(voice_fp) else None
        portraits = character.get("portraits")
        if isinstance(portraits, dict) and isinstance(portraits.get("fp"), str) \
                and _FINGERPRINT.fullmatch(portraits["fp"]) and isinstance(portraits.get("faces"), list):
            faces = [f for f in portraits["faces"][:64] if isinstance(f, str) and _ID.fullmatch(f)]
            portraits = {"fp": portraits["fp"], "faces": faces} if faces else None
        else:
            portraits = None
        player.own = {"look_fp": fp, "voice_fp": voice_fp, "look": look_name, "voice": player.voice,
                      "portraits": portraits}
        player.soul = soulstates.clean(character.get("soul"))   # (19a)
        player.built = builtabilities.clean(character.get("built"))   # (19f.2)
        player.kind = _kind_of(character)   # (19f.1)
        status, reasons, wear = self._judge(player.own)
        if status == "blocked":
            self.refuse(player, " ".join(reasons))
            return
        self._dress(player, wear)
        player.wear_reasons = reasons
        player.character = {"id": character["id"], "name": player.name,
                            "bio": clean_text(character.get("bio", ""), MAX_BIO)
                            if isinstance(character.get("bio", ""), str) else ""}
        player.nonce = secrets.token_bytes(32)
        player.status = "challenged"
        player.conn.send({"t": "challenge", "nonce": player.nonce.hex()})

    def _kept_soul(self, player):
        """(19a) With "soul_lock" on: the SOUL colour the player first joined with (kept in
        souls.json), else None."""
        if not self.rules.soul_lock:
            return None
        if player.player_id not in self.souls:
            self.souls[player.player_id] = getattr(player, "soul", "red")
            if player.built:   # (19f.2: its ability is part of it)
                self.souls_built[player.player_id] = player.built
            try:
                write_json_atomic(self.data_dir / "souls.json", self.souls)
                if player.built:
                    write_json_atomic(self.data_dir / "soul_abilities.json", self.souls_built)
            except OSError as err:
                self.log(f"[server] couldn't keep {player.name}'s SOUL colour: {err}")
        player.soul = self.souls[player.player_id]
        player.built = self.souls_built.get(player.player_id)
        return player.soul

    def _kept_kind(self, player):
        """(19f.1) With "kind_lock" on: what the player first joined as, human or a monster with its
        elements (kept in kinds.json), else None."""
        if not self.rules.kind_lock:
            return None
        if player.player_id not in self.kinds:
            self.kinds[player.player_id] = player.kind or _kind_of({})
            try:
                write_json_atomic(self.data_dir / "kinds.json", self.kinds)
            except OSError as err:
                self.log(f"[server] couldn't keep what {player.name} is: {err}")
        player.kind = self.kinds[player.player_id]
        return player.kind

    def _check_hello(self, message):
        if message.get("protocol") != PROTOCOL:
            return (f"This server runs a different version of Linked Reality "
                    f"(server {VERSION}, yours {str(message.get('game'))[:12]}). Update so "
                    "you both match.")
        theirs = clean_version(message.get("game"))
        if self.rules.other_versions == "turn_away" and theirs != VERSION:
            return (f"{self.name} only lets in players on {shown_version(VERSION)}. "
                    f"You have {shown_version(theirs)}.")
        world = message.get("world") if isinstance(message.get("world"), dict) else {}
        info = self.world.info
        if world.get("id") != info.id:
            return f"This server runs the world {info.name} ({info.id}), not the one you picked."
        if world.get("hash") != self.world_hash:
            return (f"Your copy of {info.name} is different from the server's (theirs "
                    f"{self.world_hash[:10]}, yours {str(world.get('hash'))[:10]}). You both "
                    "need the same version of the world.")
        if not identity.valid_public(message.get("player")):
            return "Your identity is missing or broken."
        character = message.get("character")
        if not isinstance(character, dict) or not isinstance(character.get("id"), str) \
                or not _CHARACTER_ID.fullmatch(character["id"]):
            return "Your character is missing or broken."
        name = character.get("name")
        if not isinstance(name, str) or not 0 < len(" ".join(clean_text(name, MAX_NAME * 4).split())) <= MAX_NAME:
            return f"Character names must be 1 to {MAX_NAME} characters."
        if sum(1 for p in self.players.values() if p.status == "joined") >= self.max_players:
            return f"The server is full ({self.max_players} players)."
        return None

    def refuse(self, player, reason):
        player.conn.send({"t": "refuse", "reason": reason})
        player.conn.flush()
        self._drop(player, None)

    def _on_getworld(self, player, message):
        """(17a) Someone wants the world's files (worldshare.py): who are they?"""
        if player.status != "new":
            self._drop(player, "Asked for the world twice.")
            return
        theirs = clean_version(message.get("game"))
        if self.rules.other_versions == "turn_away" and theirs != VERSION:
            self.refuse(player, f"{self.name} only lets in players on {shown_version(VERSION)}. "
                        f"You have {shown_version(theirs)}.")
            return
        problem = self.share.getworld(player, message)
        if problem is None and not identity.valid_public(message.get("player")):
            problem = "Your identity is missing or broken."
        if problem:
            self.refuse(player, problem)
            return
        player.purpose = "download"
        player.version = theirs
        player.public = message["player"]
        player.player_id = identity.player_id(player.public)
        player.nonce = secrets.token_bytes(32)
        player.status = "challenged"
        player.conn.send({"t": "challenge", "nonce": player.nonce.hex()})

    def _on_want(self, player, message):
        """(17a) Which of the world's files they need."""
        self.share.want(player, message)

    def _on_prove(self, player, message):
        if player.status != "challenged":
            self._drop(player, "Proved who they were before saying hello.")
            return None
        signature = message.get("signature")
        if not isinstance(signature, str) or not identity.verify(
                player.public, JOIN_PREFIX + player.nonce, signature):
            self.refuse(player, "Your identity couldn't be checked.")
            return None
        if player.purpose == "download":   # (17a: banned players get nothing)
            refusal = self.mod.ban_note(player)
            if refusal:
                self.refuse(player, refusal)
                return None
            return self.share.proved(player)
        refusal = self.mod.refusal(player)
        if refusal:
            self.refuse(player, refusal)
            return None
        for other in list(self.players.values()):
            if other is not player and other.status == "joined" and other.public == player.public:
                self._drop(other, "You joined again from somewhere else.")
        player.status = "joined"
        player.seen = time.monotonic()
        player.agreed = self.rules.empty or self.agreed.get(player.player_id) == self.rules_version
        progress = self.load_progress(player)
        kept, kind = self._kept_soul(player), self._kept_kind(player)   # (19a, 19f.1)
        player.conn.send({"t": "welcome", "you": player.id, "server": self.info(),
                          **({"soul": kept, "built": player.built} if kept else {}),   # (built: 19f.2)
                          **({"kind": kind} if kind else {}),   # (19f.1)
                          "player_id": player.player_id, "progress": progress,
                          "players": self._roster(), "rules": self.rules.to_dict(),
                          "version": self.rules_version, "agreed": player.agreed,
                          "role": self.mod.role(player), "can": self.mod.permissions(player),
                          "wear": {"look": player.look if player.wear["look"] else None,
                                   "voice": player.voice if player.wear["voice"] else None,
                                   "portraits": player.portraits is not None,
                                   "reasons": player.wear_reasons}})
        self._ask_for_content(player)
        self.live.welcome(player)
        other = version_note(player.version)
        self.log(f"[server] {player.name} joined (player {player.player_id[:8]}"
                 + (f", on an {other}" if other and other[0] in "aeiou" else f", on a {other}" if other else "")
                 + ")")
        self._send_roster()
        self.chat.joined(player)
        self.live.joined(player)   # (16c.5: an older copy is told it can't show live things)
        return None

    # --- In the world ---

    def _on_enter(self, player, message):
        if not player.agreed:   # rules first (the game shows them; this stops a game that doesn't)
            return
        room_id = message.get("room")
        x, y = _number(message.get("x")), _number(message.get("y"))
        room: Any = self.rooms.get(room_id) if isinstance(room_id, str) else None
        if room is None or x is None or y is None or not room.contains(x, y):
            if player.room is None:
                self._drop(player, "Tried to enter a room this world doesn't have.")
                return
            self._correct(player)
            return
        if player.room is not None and room_id != player.room:
            self.shops.leaving(player)   # (16d: a shop doesn't follow you to another room)
            self.trades.leaving(player)  # (16e: nor a trade)
            self.serious.leaving(player)
        before = player.room
        self._leave_room(player)
        player.room = room_id
        player.x, player.y = x, y
        player.facing = message.get("facing") if message.get("facing") in FACINGS else "down"
        player.walking = player.running = False
        player.action = None
        player.moved_at = time.monotonic()
        self.games.entered(player)   # (19f.3: a game at a sign isn't played everywhere)
        others = [p for p in self._in_room(room_id) if p is not player and p.spot is None]   # (hiding: not told)
        player.conn.send({"t": "room", "room": room_id, "players": [p.snapshot() for p in others],
                          "npcs": self.npcs.get(room_id, {})})   # (19e: characters others' cutscenes moved)
        for other in [p for p in self._in_room(room_id) if p is not player]:
            other.conn.send({"t": "appear", "player": player.snapshot()})
        self._send_roster()
        self.parties.entered(player, before)   # (20a: those who follow them come too)
        self.serious.entered(player)   # (20.5a: back in a fight that waited for them)

    def _on_move(self, player, message):
        if player.room is None or not player.agreed:
            return
        x, y = _number(message.get("x")), _number(message.get("y"))
        room = self.rooms[player.room]
        now = time.monotonic()
        if x is None or y is None or not room.contains(x, y):
            self._correct(player)
            return
        if message.get("jump") is not True:
            elapsed = min(max(now - player.moved_at, 0.0), 1.0)
            if math.hypot(x - player.x, y - player.y) > RUN_SPEED * elapsed * 1.25 + MOVE_SLACK:
                self._correct(player)
                return
        if player.afk is not None and math.hypot(x - player.x, y - player.y) > 2:
            self.chat.back(player)   # walking about: not away any more
        player.x, player.y = x, y
        player.moved_at = now
        player.facing = message.get("facing") if message.get("facing") in FACINGS else player.facing
        player.walking = message.get("walking") is True
        player.running = message.get("running") is True
        action = message.get("action")
        player.action = action if isinstance(action, str) and _ID.fullmatch(action) else None
        player.flip = message.get("flip") is True
        form = message.get("form")   # (17c)
        player.form = form if isinstance(form, str) and _ID.fullmatch(form) else None
        player.dirty = True

    def _on_npc(self, player, message):
        """(19e) A player's cutscene walks a character: everyone else in the room sees it, and
        the server remembers where it ends until the room is empty."""
        if player.room is None or not player.agreed:
            return
        who, path = message.get("who"), message.get("path")
        room = self.rooms[player.room]
        if not (isinstance(who, str) and _ID.fullmatch(who)) or not isinstance(path, list) \
                or not 1 <= len(path) <= MAX_NPC_PATH:
            return
        spots = []
        for spot in path:
            if not (isinstance(spot, list) and len(spot) == 2):
                return
            x, y = _number(spot[0]), _number(spot[1])
            if x is None or y is None or not room.contains(x, y):
                return
            spots.append([round(x, 2), round(y, 2)])
        seconds = _number(message.get("seconds"))
        seconds = None if seconds is None else max(0.0, min(30.0, seconds))
        curve = message.get("curve") if message.get("curve") in NPC_CURVES else "linear"
        facing = message.get("facing") if message.get("facing") in FACINGS else None
        here = self.npcs.setdefault(player.room, {})
        if who not in here and len(here) >= MAX_ROOM_NPCS:
            return
        last = here.get(who)
        here[who] = spots[-1] + [facing or (last[2] if last else None)]
        move = {"t": "npc", "who": who, "path": spots, "seconds": seconds, "run": message.get("run") is True,
                "curve": curve, "facing": facing}
        for other in self._in_room(player.room):
            if other is not player:
                other.conn.send(move)

    @staticmethod
    def _correct(player):
        player.conn.send({"t": "correct", "room": player.room, "x": player.x, "y": player.y})
        player.moved_at = time.monotonic()

    def _on_save(self, player, message):
        now = time.monotonic()
        if now - player.last_save < SAVE_EVERY:
            player.conn.send({"t": "saved", "ok": False, "error": "Saving too often."})
            return
        player.last_save = now
        if self.serious.fighting(player):   # (20.5a: the server keeps it itself: their stake isn't in their bag)
            player.conn.send({"t": "saved", "ok": True})
            return
        try:
            progress = progress_from_dict(dict(message, format=1))
            if progress.room not in self.rooms:
                raise ValueError("that room isn't in this world")
            state = GameState.from_dict(progress.state, self.world.stat_rules())
            state.limit(self.limits)   # items that aren't allowed go, stats keep their limits
            player.lv = state.stats["lv"]   # (20.5c)
            state = state.to_dict()
            data = {"format": 1, "world": self.world.info.id, "saved_at": time.time(),
                    "play_time": round(progress.play_time, 1), "room": progress.room,
                    "x": progress.x, "y": progress.y, "facing": progress.facing,
                    "character": player.character, "state": state}
            write_json_atomic(self.progress_path(player.player_id, player.character["id"]), data)
        except (ValueError, OSError) as err:
            self.log(f"[server] couldn't save {player.name}: {err}")
            player.conn.send({"t": "saved", "ok": False, "error": f"The server couldn't save ({err})."})
            return
        player.conn.send({"t": "saved", "ok": True})

    def _on_chat(self, player, message):
        self.chat.on_chat(player, message)

    def _on_status(self, player, message):
        """In a battle or out of one (battles run in the player's own game)."""
        battle = message.get("battle") is True
        if battle != player.battle:
            player.battle = battle
            if battle:
                self.companions.battle(player)   # (20b)
            self.send_status(player)

    def send_status(self, player):
        """Everyone else in their room sees their name tag's note: (in battle), (editing),
        (16d) (shop), (shopping), (16e) (trading)."""
        message = {"t": "status", "id": player.id, "battle": player.battle, "editing": player.editing is not None,
                   "shop": player.shop is not None, "shopping": player.shopping is not None,
                   "trading": player.trading is not None, **self.games.show(player), **self.serious.status(player)}
        for other in self._in_room(player.room) if player.room else []:
            if other is not player:
                other.conn.send(message)

    def _on_fight(self, player, message):
        """(20.5a) Serious fights: asking, the stakes, and the fight itself (serious.py)."""
        self.serious.on_message(player, message)

    def _on_coop(self, player, message):
        """Co-op battles: who's in which, and passing their messages along (battlerelay.py)."""
        self.coop.on_message(player, message)

    def _on_mod(self, player, message):
        self.mod.on_message(player, message)

    def _on_live(self, player, message):
        """(16c.5) Placing things in rooms while the server runs (liveplace.py)."""
        if player.agreed:
            self.live.on_message(player, message)

    def _on_shop(self, player, message):
        """(16d) Players' own shops, and every sale in them (playershops.py)."""
        if player.agreed:
            self.shops.on_message(player, message)

    def _on_trade(self, player, message):
        """(16e) Trades between two players (trades.py)."""
        if player.agreed:
            self.trades.on_message(player, message)

    def _on_game(self, player, message):
        """(19f.3) Games at a sign: the dodge contest, musical chairs, hide and seek (games.py)."""
        if player.agreed and player.room is not None:
            self.games.on_message(player, message)

    def _on_companion(self, player, message):
        """(20b) Companions: who has whom, and acting as them (companionrelay.py)."""
        if player.agreed:
            self.companions.on_message(player, message)

    def _on_party(self, player, message):
        """(20a) Parties: invites, following, and the talks they share (parties.py)."""
        if player.agreed:
            self.parties.on_message(player, message)

    def hide_player(self, player):
        """(19f.3) They're in a hiding spot: the others in the room don't see them any more."""
        for other in self._in_room(player.room) if player.room else []:
            if other is not player:
                other.conn.send({"t": "vanish", "id": player.id})

    def show_player(self, player):
        for other in self._in_room(player.room) if player.room else []:
            if other is not player:
                other.conn.send({"t": "appear", "player": player.snapshot()})

    def _on_set_rules(self, player, message):
        """An admin changed the rules on the Rules screen."""
        if not self.mod.can(player, "rules"):
            return self.chat.reply(player, "Only the owner and admins can change the rules.")
        if not self.rules.editing:
            return self.chat.reply(player, "This server's rules can only be changed in its rules.json.")
        rules, problems = parse_rules(message.get("rules"), self.world)
        if problems:
            return self.chat.reply(player, "The rules weren't changed: " + "; ".join(problems[:3]))
        rules.editing = True
        self._set_rules(rules)
        self.mod.note_rules(player)
        return None

    @staticmethod
    def _on_ping(player, _message):
        player.conn.send({"t": "pong"})

    def _on_pong(self, player, _message):
        pass

    def _on_bye(self, player, _message):
        self._drop(player, None)

    # --- Helpers ---

    def _in_room(self, room_id):
        return [p for p in self.players.values() if p.status == "joined" and p.room == room_id]

    def _leave_room(self, player):
        if player.room is None:
            return
        self.companions.left_room(player)   # (20b: nobody acts as theirs any more, nor they as anyone's)
        for other in self._in_room(player.room):
            if other is not player:
                other.conn.send({"t": "vanish", "id": player.id})
        room_id, player.room = player.room, None
        if not self._in_room(room_id):
            self.npcs.pop(room_id, None)   # (19e) everyone has left: characters go home

    def _send_moves(self):
        rooms = {}
        for player in self.players.values():
            if player.dirty and player.room is not None and player.spot is None:
                rooms.setdefault(player.room, []).append(player)
                player.dirty = False
        for room_id, movers in rooms.items():
            for viewer in self._in_room(room_id):
                moves = [p.motion() for p in movers if p is not viewer]
                if moves:
                    viewer.conn.send({"t": "moves", "players": moves})

    def atlas(self):
        """(19f.3) The world's areas, and which rooms have no battles (areas.py), with the
        server's live layers; read again after one changes."""
        if self._atlas is None:
            self._atlas = areas.read(self.world.root, self.live.rooms)
        return self._atlas

    def _roster(self):
        # (19f.3: nobody's told which room a hider is in while hide and seek goes on)
        return [{"id": p.id, "name": p.name, "room": None if self.games.hiding(p) else p.room, "role": self.mod.role(p), "afk": p.afk,
                 "version": p.version, **self.serious.shown(p)} for p in self.players.values() if p.status == "joined"]

    def send_roster(self):
        self._send_roster()

    def _send_roster(self):
        roster = {"t": "roster", "players": self._roster(),
                  "gone": people.gone(self.rules.people, [p.player_id for p in self.players.values()   # (19f.3)
                                                          if p.status == "joined"])}
        for player in self.players.values():
            if player.status == "joined":
                player.conn.send(roster)

    def progress_path(self, player_id, character_id):
        return self.data_dir / "progress" / player_id / f"{character_id}.json"

    def load_progress(self, player):
        path = self.progress_path(player.player_id, player.character["id"])
        if not path.exists():
            return None
        try:
            data = read_json(path, 4 * 1024 * 1024)
            progress_from_dict(data)   # still valid?
            return {k: data[k] for k in ("room", "x", "y", "facing", "state", "play_time", "saved_at")
                    if k in data}
        except (OSError, ValueError) as err:
            self.log(f"[server] {player.name}'s progress couldn't be read ({err}); starting fresh")
            return None


def _kind_of(data):
    """(19f.1) {"kind", "elements"} as a player's game (or kinds.json) said, checked."""
    data = data if isinstance(data, dict) else {}
    return {"kind": clean_kind(data.get("kind")), "elements": list(clean_elements(data.get("elements")))}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run a Linked Reality server.")
    parser.add_argument("--world", required=True, help="the world's id, e.g. sandbox")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--name", default="Linked Reality server")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX_PLAYERS, dest="max_players")
    parser.add_argument("--data", default="server_data", help="where progress is kept")
    parser.add_argument("--no-lan", action="store_true", help="don't answer LAN discovery")
    parser.add_argument("--master", default="", help="a master server's address, to get a join code "
                        "(auto: the one the game uses by itself)")
    parser.add_argument("--listed", action="store_true", help="appear on the master's public list")
    parser.add_argument("--upnp", action="store_true",
                        help="ask the router to open the port (anyone can then try to connect)")
    parser.add_argument("--owner", default=None,
                        help="the owner's player id (Settings > Copy my player ID); staff.json can list more")
    args = parser.parse_args(argv)
    if args.master.strip().lower() == "auto":   # (19e fix 2)
        from masterfind import find_now
        try:
            args.master = find_now()
        except (OSError, ValueError) as err:
            print(f"Can't start: --master auto couldn't look the address up ({err})")
            return 1
        if not args.master:
            print("--master auto: there's no master server right now, so there's no join code.")
    try:
        master = master_address(args.master)
    except ValueError as err:
        print(f"Can't start: --master: {err}")
        return 1
    if args.listed and not master:
        print("Can't start: --listed needs --master")
        return 1
    try:
        if args.owner is not None and not re.fullmatch(r"[0-9a-f]{24}", args.owner.strip().lower()):
            print("Can't start: --owner must be a player id (24 letters and digits, from "
                  "Settings > Copy my player ID)")
            return 1
        server = Server(args.world, args.port, args.name, args.data, args.max_players,
                        lan=not args.no_lan, master=master, listed=args.listed, upnp=args.upnp,
                        owner=args.owner.strip().lower() if args.owner else None)
        server.start()
    except (WorldError, OSError) as err:
        print(f"Can't start: {err}")
        return 1
    print("Running. Press Ctrl+C to stop.")
    server.stop_reason = "The server was stopped."
    if hasattr(signal, "SIGTERM"):   # how systemd stops a service
        signal.signal(signal.SIGTERM, lambda _signum, _frame: setattr(server, "stopping", True))
    try:
        server.serve_forever()   # tells everyone and closes, however it ends
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
