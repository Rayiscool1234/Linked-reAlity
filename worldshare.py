"""(17a) A server sharing its world with players who don't have it (or have another copy),
file by file, so after a small change they only download what changed.

A download has its own connection, so a join can't time out while it runs:
    game:   {"t": "getworld", "protocol", "game", "player": public key, "world": {"id", "hash"}}
    server: {"t": "challenge", "nonce"}            (as when joining: proves who's asking,
    game:   {"t": "prove", "signature"}             so banned players get nothing)
    server: {"t": "worldfiles", "files": [[path, size, sha256], ...], "total", "hash",
             "relayed": bool}                      or {"t": "refuse", "reason"}
    game:   {"t": "want", "files": [path, ...]}    what it lacks (maybe nothing)
    server: {"t": "queue", "place": n}             n > 0: waiting in line (1 = next); 0: going
            {"t": "piece", "path", "at", "data": base64, "size"} ... {"t": "sent"}
The game checks every file against its SHA-256, and the whole against the world's
fingerprint, before it keeps anything (downloads.py).

    share = WorldShare(server)            # once the world is open
    share.getworld(player, message)       # from server._on_getworld, before the challenge
    share.proved(player)                  # once they've proved who they are
    share.want(player, message)
    share.pump()                          # every step of the server's loop
    share.leaving(player)                 # their connection went

At most MAX_ACTIVE downloads go at a time, each at most RATE bytes a second, so a host
playing in the same game doesn't stutter; the rest wait in line, told their place.
Through the relay (32 KB/s a player) at most RELAY_CAP bytes may be wanted.
"""
import base64
import time
from collections import deque

from netproto import PROTOCOL

MAX_ACTIVE = 2
RATE = 1024 * 1024              # bytes a second, each download
PIECE = 192 * 1024              # bytes of file in one message (256 KB once in base64)
BACKLOG = 2 * PIECE             # unsent bytes allowed to wait in a connection before more
RELAY_CAP = 10 * 1024 * 1024


class Download:
    def __init__(self, player, paths):
        self.player = player
        self.paths = paths          # left to send, in order
        self.handle = None
        self.at = 0                 # where in the current file
        self.window = time.monotonic()
        self.sent_in_window = 0


class WorldShare:
    def __init__(self, server):
        self.server = server
        self.files = None           # [(path, size, sha)] once listed
        self.by_path = {}
        self.total = 0
        self.waiting = deque()      # Downloads waiting their turn
        self.active = []

    def list_files(self, files):
        """The world's files (world_library.file_list), listed when the server opened it."""
        self.files = list(files)
        self.by_path = {path: (size, sha) for path, size, sha in self.files}
        self.total = sum(size for _path, size, _sha in self.files)

    # --- Asking ---

    def getworld(self, player, message):
        """None if this player may go on to prove who they are, else why not."""
        server = self.server
        if message.get("protocol") != PROTOCOL:
            return "This server runs a different version of Linked Reality."
        world = message.get("world") if isinstance(message.get("world"), dict) else {}
        if world.get("id") != server.world.info.id:
            return f"This server runs the world {server.world.info.name} ({server.world.info.id})."
        if not server.rules.share_world:
            return (f"{server.name} doesn't share its world. Get {server.world.info.name} from "
                    "whoever runs it, and import it from the Worlds menu.")
        if self.files is None:
            return "The server isn't ready to share its world yet."
        return None

    def proved(self, player):
        player.status = "download"
        player.seen = time.monotonic()
        relayed = bool(getattr(player.conn, "relayed", False))
        player.conn.send({"t": "worldfiles", "files": [list(f) for f in self.files], "total": self.total,
                          "hash": server_hash(self.server), "relayed": relayed})
        self.server.log(f"[world] {player.conn.address} is looking at the world's files")

    def want(self, player, message):
        if player.status != "download" or getattr(player, "download", None) is not None:
            return
        paths = message.get("files")
        if not isinstance(paths, list) or not all(isinstance(p, str) and p in self.by_path for p in paths) \
                or len(set(paths)) != len(paths):
            return self.server._refuse(player, "That isn't a list of the world's files.")
        size = sum(self.by_path[p][0] for p in paths)
        if getattr(player.conn, "relayed", False) and size > RELAY_CAP:
            return self.server._refuse(player, (
                f"Through the relay, worlds of up to {RELAY_CAP >> 20} MB can be downloaded, and this "
                f"needs {_mb(size)}. Get {self.server.world.info.name} from whoever runs it, and "
                "import it from the Worlds menu."))
        download = Download(player, list(paths))
        player.download = download
        if not paths:
            player.conn.send({"t": "sent"})
            return
        self.waiting.append(download)
        self._move_line()

    def _move_line(self):
        while self.waiting and len(self.active) < MAX_ACTIVE:
            download = self.waiting.popleft()
            self.active.append(download)
            download.window = time.monotonic()
            download.player.conn.send({"t": "queue", "place": 0})
            self.server.log(f"[world] sending {len(download.paths)} file(s) to {download.player.conn.address}")
        for place, download in enumerate(self.waiting, 1):
            download.player.conn.send({"t": "queue", "place": place})

    # --- Sending ---

    def pump(self):
        for download in list(self.active):
            conn = download.player.conn
            if conn.closed:
                self._finish(download)
                continue
            now = time.monotonic()
            if now - download.window >= 1.0:
                download.window, download.sent_in_window = now, 0
            try:
                while download.paths and len(conn.outbox) < BACKLOG and download.sent_in_window < RATE:
                    self._send_piece(download)
            except OSError as err:
                self.server.log(f"[world] couldn't read a world file to send ({err})")
                self._finish(download)
                self.server._refuse(download.player, "The server couldn't read one of its world's files.")
                continue
            if not download.paths:
                conn.send({"t": "sent"})
                self._finish(download)

    def _send_piece(self, download):
        path = download.paths[0]
        size = self.by_path[path][0]
        if download.handle is None:
            target = self.server.world.root.joinpath(*path.split("/"))
            download.handle = open(target, "rb")
            download.at = 0
        blob = download.handle.read(PIECE)
        download.player.conn.send({"t": "piece", "path": path, "at": download.at,
                                   "data": base64.b64encode(blob).decode("ascii"), "size": size})
        download.at += len(blob)
        download.sent_in_window += len(blob)
        if download.at >= size or not blob:
            download.handle.close()
            download.handle = None
            download.paths.pop(0)

    def _finish(self, download):
        if download.handle is not None:
            download.handle.close()
            download.handle = None
        if download in self.active:
            self.active.remove(download)
        self._move_line()

    def leaving(self, player):
        download = getattr(player, "download", None)
        if download is None:
            return
        if download in self.waiting:
            self.waiting.remove(download)
            self._move_line()
        else:
            self._finish(download)
        player.download = None


def server_hash(server):
    return server.world_hash


def _mb(size):
    return f"{size / (1024 * 1024):.1f} MB" if size >= 1024 * 1024 else f"{max(1, size // 1024)} KB"
