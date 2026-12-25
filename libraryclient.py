"""(18c) Talking to the master server's library (master.py, library.py) from the game.

    lib = LibraryClient(("example.org", 7780), identity, "Ray", version="18c")
    each frame: for event in lib.poll(): ...     # messages from the library, plus:
        {"t": "ready", "welcome": {...}}            # connected (the rules, you, owner...)
        {"t": "failed", "reason": "..."}            # couldn't connect (or lost it)
        {"t": "got", "item": {...}, "blob": b"..."}  # a whole item, downloaded
        {"t": "progress", "what": "upload" or "get", "done": n, "of": m}
    lib.send({"t": "lib_list", ...})    # waits for the connection if it isn't open yet
    lib.get(item_id);  lib.upload(offer, blob);  lib.close()

The connection is opened when something's asked and kept open with a ping every 10
seconds while the library is open (the master hangs up after 30 quiet seconds); if it
drops, the next request opens it again.
"""
import base64
import time
from typing import Any

from netclient import NetClient

PING_EVERY = 10.0


class LibraryClient:
    def __init__(self, address, identity, name, version):
        self.address, self.identity, self.name, self.version = address, identity, name, version
        self.client = None
        self.welcome = None
        self.waiting = []           # messages to send once connected
        self.pieces = {}            # item id -> {"item", "count", "parts"}
        self.upload_blob = None
        self.last_sent = 0.0

    @property
    def ready(self):
        return self.client is not None and self.client.status == "joined"

    def _open(self):
        host, port = self.address
        self.client = NetClient(host, port, "library", hello={"game": self.version, "player": self.identity.public_hex,
                                                              "name": self.name}, identity=self.identity)

    def send(self, message):
        if self.ready:
            self.client.send(message)
            self.last_sent = time.monotonic()
            return
        self.waiting.append(message)
        if self.client is None or not self.client.active:
            self._open()

    def get(self, item_id):
        self.send({"t": "lib_get", "id": item_id})

    def upload(self, offer, blob):
        self.upload_blob = blob
        self.send({"t": "lib_upload", "offer": offer})

    def poll(self):
        if self.client is None:
            return []
        was_ready = self.ready
        messages = self.client.poll()
        events = []
        if not was_ready and self.ready:
            self.welcome = self.client.welcome
            events.append({"t": "ready", "welcome": self.welcome})
            waiting, self.waiting = self.waiting, []
            for message in waiting:
                self.client.send(message)
            self.last_sent = time.monotonic()
        if self.client.status in ("failed", "closed") and (self.waiting or not was_ready):
            if self.client.error:
                events.append({"t": "failed", "reason": self.client.error})
            self.waiting = []
            self.client = None
            return events
        for message in messages:
            kind = message.get("t")
            if kind == "lib_item":
                item = message.get("item") or {}
                self.pieces[item.get("id")] = {"item": item, "count": int(message.get("pieces") or 1), "parts": {}}
                events.append({"t": "progress", "what": "get", "done": 0, "of": self.pieces[item.get("id")]["count"]})
            elif kind == "lib_piece" and message.get("id") in self.pieces:
                entry = self.pieces[message["id"]]
                try:
                    entry["parts"][int(message.get("i"))] = base64.b64decode(str(message.get("data")), validate=True)
                except (TypeError, ValueError):
                    continue
                events.append({"t": "progress", "what": "get", "done": len(entry["parts"]), "of": entry["count"]})
                if len(entry["parts"]) == entry["count"]:
                    del self.pieces[message["id"]]
                    blob: Any = b"".join(entry["parts"].get(i, b"") for i in range(entry["count"]))
                    events.append({"t": "got", "item": entry["item"], "blob": blob})
            elif kind == "lib_send" and self.upload_blob is not None:
                blob, self.upload_blob = self.upload_blob, None
                size = int(message.get("piece") or 1)
                count = max(1, -(-len(blob) // size))
                for i in range(count):
                    self.client.send({"t": "lib_piece", "upload": message.get("upload"), "i": i,
                                      "data": base64.b64encode(blob[i * size:(i + 1) * size]).decode("ascii")})
                self.last_sent = time.monotonic()
                events.append({"t": "progress", "what": "upload", "done": count, "of": count})
            else:
                if kind == "lib_error" and message.get("what") == "lib_upload":
                    self.upload_blob = None
                events.append(message)
        if self.ready and time.monotonic() - self.last_sent > PING_EVERY:
            self.client.send({"t": "ping"})
            self.last_sent = time.monotonic()
        if self.client is not None and self.client.status in ("failed", "closed"):
            if self.client.error and was_ready:
                events.append({"t": "failed", "reason": self.client.error})
            self.client = None
        return events

    def close(self):
        if self.client is not None:
            self.client.close()
            self.client = None
        self.waiting, self.pieces, self.upload_blob = [], {}, None
