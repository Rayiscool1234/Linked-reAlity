"""(17a) Worlds downloaded from servers: where they're kept, finding a copy that matches a
server's world, and downloading one (the server's side is worldshare.py).

Each downloaded copy is a folder of its own, never one of your worlds:
    UserData/downloads/<world id>/<first 16 of its fingerprint>/        the world's files
    UserData/downloads/<world id>/<first 16 of its fingerprint>.json    {"hash", "server", "name",
                                                                         "at", "used"}
    UserData/downloads/<world id>/<first 16 of its fingerprint>.part/   while downloading; what's
                                                                         finished stays, to resume
The game opens a copy as that exact copy (worlds.pin_world), so your own world with the same id
is never touched. KEEP copies of each world are kept (the most recently used); older ones go.

    found = find_copy(world_id, fingerprint)    # (folder, "Den's server" or "") or None
    entries = list_downloads()                  # for the Worlds menu and the host menu
    delete_copy(entry)

    fetch = WorldDownload(client, world_id, fingerprint, server_name, world_name)
    every frame: fetch.poll()   (fetch.state: "connecting", "asking", "waiting", "downloading",
                                 "done", "failed" (fetch.error), "cancelled")
    once "asking": fetch.need (bytes), fetch.reused; then fetch.start() or fetch.cancel()
    once "done": fetch.root is the new copy
"""
import base64
import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paths import BUILTIN_WORLDS_DIR, USER_DIR, WORLDS_DIR
from world_library import (WorldImportError, _check_contents, _list_folder, _remove_tree, check_file_list,
                           content_hash, file_list, list_hash)
from worlds import WorldError, read_manifest

DOWNLOADS_DIR = USER_DIR / "downloads"
KEEP = 3
SPARE_BYTES = 50 * 1024 * 1024   # room left over on the disk after a download
RELAY_SPEED = 30 * 1024          # bytes a second, through a relay that doesn't say its limit (before 19f.3 fix 1)
DIRECT_SPEED = 1024 * 1024       # (the server sends at most this; worldshare.RATE)


@dataclass
class DownloadEntry:
    """A downloaded copy, for the Worlds menu."""
    root: Path
    info: Any           # worlds.WorldInfo
    hash: str
    server: str
    used: float

    @property
    def name(self):
        return self.info.name


def _short(world_hash):
    return world_hash[:16]


def _meta_path(folder):
    return folder.with_name(folder.name + ".json")


def _read_meta(folder):
    try:
        data = json.loads(_meta_path(folder).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def list_downloads(world_id=None):
    """Every complete downloaded copy (of one world, if given), most recently used first."""
    out: list = []
    if not DOWNLOADS_DIR.is_dir():
        return out
    world_folder: Path
    for world_folder in sorted(DOWNLOADS_DIR.iterdir()):
        if not world_folder.is_dir() or (world_id is not None and world_folder.name != world_id):
            continue
        folder: Path
        for folder in sorted(world_folder.iterdir()):
            if not folder.is_dir() or folder.name.endswith(".part") or not (folder / "manifest.json").is_file():
                continue
            meta = _read_meta(folder)
            if meta is None or not isinstance(meta.get("hash"), str):
                continue
            try:
                info = read_manifest(folder)
            except WorldError:
                continue
            info.downloaded = str(meta.get("server") or "a server")
            out.append(DownloadEntry(folder.resolve(), info, meta["hash"], info.downloaded,
                                     float(meta.get("used") or meta.get("at") or 0)))
    out.sort(key=lambda e: e.used, reverse=True)
    return out


def _copies(world_id):
    """[(folder, server name or "")] of every copy of this world you have: your own, the
    built-in one, then the downloaded ones (most recently used first)."""
    out: list = []
    for base in (WORLDS_DIR, BUILTIN_WORLDS_DIR):
        if not base.is_dir():
            continue
        folder: Path
        for folder in sorted(base.iterdir()):
            if folder.is_dir() and not folder.name.startswith(".") and (folder / "manifest.json").is_file():
                try:
                    if read_manifest(folder).id == world_id:
                        out.append((folder.resolve(), ""))
                except WorldError:
                    continue
    out += [(e.root, e.server) for e in list_downloads(world_id)]
    return out


def find_copy(world_id, world_hash):
    """(folder, server name or "") of a copy whose contents match the fingerprint, or None."""
    for folder, server in _copies(world_id):
        try:
            if content_hash(folder) == world_hash:
                return folder, server
        except OSError:
            continue
    return None


def touch(folder):
    """A downloaded copy was used now (copies kept are the most recently used)."""
    folder = Path(folder)
    meta = _read_meta(folder)
    if meta is not None and DOWNLOADS_DIR.resolve() in folder.resolve().parents:
        meta["used"] = round(time.time())
        _write_meta(folder, meta)


def _write_meta(folder, meta):
    path = _meta_path(folder)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(meta, indent=4) + "\n", encoding="utf-8")
    os.replace(temp, path)


def delete_copy(entry):
    """Delete a downloaded copy (saves are kept: they belong to the world, not the copy)."""
    root = Path(entry.root).resolve()
    if DOWNLOADS_DIR.resolve() not in root.parents:
        raise OSError("That isn't a downloaded world.")
    _remove_tree(root)
    try:
        _meta_path(root).unlink()
    except FileNotFoundError:
        pass


def prune(world_id, keep_root=None):
    """Keep the KEEP most recently used copies of this world (and keep_root)."""
    entries = list_downloads(world_id)
    kept = 0
    for entry in entries:
        if keep_root is not None and entry.root == Path(keep_root).resolve():
            continue
        kept += 1
        if kept >= KEEP:   # (keep_root counts as one of them)
            delete_copy(entry)


def about(size, relayed, relay_kb=None):
    """"about 2 minutes": roughly how long size bytes take. relay_kb: the relay's limit in
    KB a second (0: none; None: it didn't say)."""
    speed = DIRECT_SPEED
    if relayed and relay_kb is None:
        speed = RELAY_SPEED
    elif relayed and relay_kb:
        speed = min(DIRECT_SPEED, relay_kb * 1024)
    seconds = size / speed
    if seconds < 10:
        return "a few seconds"
    if seconds < 90:
        return f"about {max(10, round(seconds / 10) * 10)} seconds"
    return f"about {round(seconds / 60)} minutes"


def size_text(size: float):
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{max(1, round(size / 1024))} KB" if size else "nothing"


# --- Downloading ---

class WorldDownload:
    def __init__(self, client, world_id, world_hash, server_name, world_name):
        self.client = client
        self.world_id, self.world_hash = world_id, world_hash
        self.server_name, self.world_name = server_name, world_name
        self.state = "connecting"
        self.error = None
        self.files = []            # [(path, size, sha)] the server's
        self.need = 0              # bytes to download
        self.reused = 0            # bytes found on this computer
        self.done_bytes = 0
        self.place = 0             # in line, while waiting
        self.relayed = False
        self.relay_kb = None       # the relay's speed limit, if it said (about())
        self.root = None
        self.started = None
        self._wanted = []          # paths, in the order they come
        self._file = None          # (path, handle, sha, written, size)
        self.part = DOWNLOADS_DIR / world_id / (_short(world_hash) + ".part")
        self.final = DOWNLOADS_DIR / world_id / _short(world_hash)

    # --- Before asking ---

    def poll(self):
        if self.state in ("done", "failed", "cancelled"):
            return
        client = self.client
        messages = client.poll()
        if self.state == "connecting":
            if client.status == "joined":
                self._got_list(client.welcome)
            elif not client.active:
                self._fail(client.error or "The server didn't answer.")
            return
        for message in messages:
            if self.state in ("done", "failed", "cancelled"):
                return
            kind = message.get("t")
            if kind == "queue":
                place = message.get("place")
                self.place = place if isinstance(place, int) and place > 0 else 0
                if self.state == "waiting" and self.place == 0:
                    self.state = "downloading"
                    self.started = time.monotonic()
            elif kind == "piece":
                self._piece(message)
            elif kind == "sent":
                self._finish()
        if self.state not in ("done", "failed", "cancelled") and not client.active:
            self._fail(client.error or "Lost the connection to the server.")

    def _got_list(self, message):
        raw = message.get("files")
        try:
            if not isinstance(raw, list):
                raise WorldImportError("The server's list of files is broken.")
            files = []
            for entry in raw:
                if not (isinstance(entry, list) and len(entry) == 3 and isinstance(entry[0], str)
                        and isinstance(entry[1], int) and not isinstance(entry[1], bool) and isinstance(entry[2], str)):
                    raise WorldImportError("The server's list of files is broken.")
                files.append((entry[0], entry[1], entry[2]))
            check_file_list(files)
            if list_hash(files) != self.world_hash:
                raise WorldImportError("The server's files don't match the world it runs.")
        except WorldImportError as err:
            self._fail(f"The server's world can't be downloaded: {err}")
            return
        self.files = files
        self.relayed = message.get("relayed") is True
        self.relay_kb = getattr(self.client.conn, "relay_kb", None)
        try:
            self._prepare()
        except OSError as err:
            self._fail(f"Couldn't get the download folder ready ({err}).")
            return
        self.state = "asking"

    def _prepare(self):
        """What's already here: finished files of an earlier try, and files with the same
        contents in other copies of this world (copied, not downloaded)."""
        self.part.mkdir(parents=True, exist_ok=True)
        for stray in self.part.rglob("*.download"):
            stray.unlink()
        done = self._done()
        have = {}
        for folder, _server in _copies(self.world_id):
            try:
                for rel, size, sha in file_list(folder):
                    have.setdefault(sha, folder.joinpath(*rel.split("/")))
            except OSError:
                continue
        wanted, need, reused = [], 0, 0
        for rel, size, sha in self.files:
            target = self._target(rel)
            if done.get(rel) == sha and target.is_file() and target.stat().st_size == size:
                reused += size
                continue
            source: Any = have.get(sha)
            if source is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                if _sha(target) == sha:
                    done[rel] = sha
                    reused += size
                    continue
            wanted.append(rel)
            need += size
        self._save_done(done)
        self._wanted, self.need, self.reused = wanted, need, reused

    def room_problem(self):
        """Why there isn't room on the disk for it, or None."""
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(DOWNLOADS_DIR).free
        if free < self.need + SPARE_BYTES:
            return (f"There isn't room for it: it needs {size_text(self.need)} and only "
                    f"{size_text(max(0, free - SPARE_BYTES))} is free (keeping a little spare).")
        return None

    def start(self):
        self.client.send({"t": "want", "files": list(self._wanted)})
        self.state = "waiting"

    def cancel(self):
        if self._file is not None:
            self._file[1].close()
            self._file = None
        self.client.close()
        self.state = "cancelled"

    # --- Arriving ---

    def _target(self, rel):
        target = self.part.joinpath(*rel.split("/"))
        if self.part.resolve() not in target.resolve().parents:
            raise OSError(f"'{rel}' would be outside the download folder.")
        return target

    def _piece(self, message):
        if self.state == "waiting":
            self.state = "downloading"
            self.started = self.started or time.monotonic()
        path, at, data = message.get("path"), message.get("at"), message.get("data")
        if self._file is None:
            if not self._wanted or path != self._wanted[0]:
                self._fail("The server sent a file it wasn't asked for.")
                return
            size, sha = next((s, h) for p, s, h in self.files if p == path)
            target = self._target(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            self._file = [path, open(target.with_name(target.name + ".download"), "wb"), sha, 0, size]
        piece: Any = self._file
        name, handle, sha, written, size = piece
        if path != name or at != written or not isinstance(data, str):
            self._fail("The server sent the world's pieces out of order.")
            return
        try:
            blob = base64.b64decode(data, validate=True)
        except ValueError:
            self._fail("The server sent a broken piece of the world.")
            return
        if written + len(blob) > size:
            self._fail("The server sent more of a file than it said it had.")
            return
        handle.write(blob)
        self._file[3] = written + len(blob)
        self.done_bytes += len(blob)
        if self._file[3] >= size:
            handle.close()
            self._file = None
            target = self._target(name)
            temp = target.with_name(target.name + ".download")
            if _sha(temp) != sha:
                temp.unlink()
                self._fail(f"'{name}' arrived damaged. Try again.")
                return
            os.replace(temp, target)
            self._wanted.pop(0)
            done = self._done()
            done[name] = sha
            self._save_done(done)

    def _finish(self):
        if self._wanted:
            self._fail("The server stopped before sending everything. Try again.")
            return
        self.client.close()
        try:
            for leftover in self._extra_files():
                leftover.unlink()
            (self.part / ".done.json").unlink(missing_ok=True)
            files, _skipped = _list_folder(self.part)   # (strict: no links, nothing odd)
            _check_contents(files)
            if content_hash(self.part) != self.world_hash:
                raise WorldImportError("what arrived doesn't match the server's world")
            info = read_manifest(self.part)
            if info.id != self.world_id:
                raise WorldImportError("it's a different world from the one the server runs")
        except (WorldImportError, WorldError, OSError) as err:
            self._fail(f"The downloaded world didn't check out ({err}). Nothing was kept.", wipe=True)
            return
        if self.final.exists():
            _remove_tree(self.final)
        os.replace(self.part, self.final)
        now = round(time.time())
        _write_meta(self.final, {"hash": self.world_hash, "server": self.server_name, "name": self.world_name,
                                 "at": now, "used": now})
        self.root = self.final.resolve()
        prune(self.world_id, keep_root=self.root)
        self.state = "done"

    def _extra_files(self):
        """Files in the folder the server's list doesn't have (from an earlier try of a
        different world, say)."""
        listed = {rel for rel, _size, digest in self.files}
        out = []
        for path in self.part.rglob("*"):
            if path.is_file() and path.name != ".done.json":
                rel = path.relative_to(self.part).as_posix()
                if rel not in listed:
                    out.append(path)
        return out

    def _done(self):
        try:
            data = json.loads((self.part / ".done.json").read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} \
                if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_done(self, done):
        path = self.part / ".done.json"
        temp = path.with_name(".done.json.tmp")
        temp.write_text(json.dumps(done), encoding="utf-8")
        os.replace(temp, path)

    def _fail(self, error, wipe=False):
        if self._file is not None:
            self._file[1].close()
            self._file = None
        self.client.close()
        self.error = error
        self.state = "failed"
        if wipe and self.part.exists():
            _remove_tree(self.part)

    # --- Showing it ---

    @property
    def progress(self):
        return 1.0 if not self.need else min(1.0, self.done_bytes / self.need)

    def time_left(self):
        """"about a minute left", once it's going."""
        if self.state != "downloading" or not self.started or self.done_bytes < 32 * 1024:
            return ""
        spent = time.monotonic() - self.started
        left = (self.need - self.done_bytes) / max(1.0, self.done_bytes / max(spent, 0.1))
        if left < 10:
            return "a few seconds left"
        if left < 90:
            return f"about {max(10, round(left / 10) * 10)} seconds left"
        return f"about {round(left / 60)} minutes left"


def _sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
