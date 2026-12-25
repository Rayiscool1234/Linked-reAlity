"""The player's world library: list, fingerprint, import and delete worlds.

    entries = list_worlds()                  # every world folder, including broken ones
    fingerprint = content_hash(entry.root)   # same files = same hash, on any computer

    pending = prepare_import(path)           # a folder or .zip; checked and copied aside
    if pending.conflict: ...ask the player...
    info = pending.commit()                  # or pending.cancel()

    delete_world(entry)                      # imported worlds only

    (17b) path, left_out = export_world(entry)          # UserData/exports/<id>.zip, to send by hand
    info, left_out = duplicate_world(entry, "My Sandbox", taken)   # a new world of yours

Imported worlds go to UserData/worlds/<id>/. Nothing touches that folder until an
import has been fully checked, so a bad file can't leave half a world behind.
Worlds come from other people, so imports are strict about what they may contain.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import importer
from characters import EXPORTS_DIR
from paths import BUILTIN_WORLDS_DIR, WORLDS_DIR
from worlds import World, WorldError, WorldInfo, read_manifest

# What a world may contain
ALLOWED_EXTENSIONS = {
    ".json", ".tmj", ".tsj",                 # manifest, rooms, tilesets
    ".tmx", ".tsx", ".tiled-project",        # Tiled source files (kept, not loaded)
    ".png",                                  # images
    ".ogg", ".wav", ".mp3",                  # music and sounds
    ".txt", ".md",                           # readme, credits, licence
}
MAX_FILES = 5000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_PATH_CHARS = 200

# Clutter that operating systems and tools leave behind; skipped, never an error
JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini", "__macosx"}

STAGING_PREFIX = ".importing-"
RETIRED_PREFIX = ".replaced-"
HASH_VERSION = b"linked-reality-world-v1\0"

_WINDOWS_RESERVED = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)
_BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')


class WorldImportError(Exception):
    """An import was refused. The message says why, in words a player can act on."""


@dataclass
class WorldEntry:
    """One folder in a world location, usable or not."""
    root: Path
    builtin: bool
    info: WorldInfo | None = None        # None when the manifest is broken
    error: str = ""               # why it can't be used, when info is None
    replaces_builtin: bool = False

    @property
    def name(self):
        return self.info.name if self.info else self.root.name


# --- Listing ---

def list_worlds():
    """Every world folder: usable worlds the way the game picks them (an imported world
    replaces a built-in one with the same id), plus broken folders so they can be fixed
    or deleted. Sorted by name."""
    entries, builtin_ids, user_ids = [], set(), set()
    for base, builtin in ((BUILTIN_WORLDS_DIR, True), (WORLDS_DIR, False)):
        if not base.is_dir():
            continue
        folder: Path
        for folder in sorted(base.iterdir()):
            if not folder.is_dir() or folder.name.startswith(".") \
                    or not (folder / "manifest.json").is_file():
                continue
            try:
                info = read_manifest(folder, builtin)
            except WorldError as err:
                entries.append(WorldEntry(folder.resolve(), builtin, error=str(err)))
                continue
            seen = builtin_ids if builtin else user_ids
            if info.id in seen:
                entries.append(WorldEntry(folder.resolve(), builtin, error=(
                    f"Another world folder already uses the id '{info.id}', so this one is "
                    "ignored. Delete one of them.")))
                continue
            seen.add(info.id)
            entries.append(WorldEntry(info.root, builtin, info))

    # A built-in world replaced by an imported one isn't playable, so it isn't listed
    entries: list = [e for e in entries
                     if not (e.builtin and e.info and e.info.id in user_ids)]
    for e in entries:
        if not e.builtin and e.info and e.info.id in builtin_ids:
            e.replaces_builtin = True
    entries.sort(key=lambda e: (e.info is None, e.name.lower()))
    return entries


# --- Content hash ---

_hash_cache = {}   # root -> (the files' names, sizes and times, their file_list[, its hash])
_SHA = re.compile(r"[0-9a-f]{64}")


def content_hash(root):
    """A SHA-256 fingerprint of everything in a world folder (names and bytes).

    Two copies with the same files give the same hash on any computer, so a host and
    the players joining can check they have the same world. Clutter files are ignored.
    """
    root = Path(root).resolve()
    listed = file_list(root)
    cached: Any = _hash_cache[root]
    if len(cached) == 3 and cached[1] is listed:   # (file_list kept what it saw of it just now)
        return cached[2]
    result = list_hash(listed)
    _hash_cache[root] = (cached[0], listed, result)
    return result


def file_list(root):
    """(17a) [(relative path, size, SHA-256 of its bytes as hex)] of every file that counts,
    sorted: what content_hash is made from, and what a server offers joiners file by file."""
    root = Path(root).resolve()
    files = sorted(_walk_folder(root, strict=False), key=lambda each: each[0])
    signature = tuple((rel, size, path.stat().st_mtime_ns) for rel, path, size in files)
    cached: Any = _hash_cache.get(root)
    if cached and cached[0] == signature:
        return cached[1]
    listed = []   # (17a: content_hash keeps the whole world's hash beside it)
    for rel, path, size in files:
        file_digest = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                file_digest.update(chunk)
        listed.append((rel, size, file_digest.hexdigest()))
    _hash_cache[root] = (signature, listed)
    return listed


def list_hash(files):
    """(17a) The fingerprint of a file_list (the same as content_hash of its folder)."""
    digest = hashlib.sha256(HASH_VERSION)
    for rel, size, sha in files:
        digest.update(rel.encode("utf-8") + b"\0" + size.to_bytes(8, "little") + bytes.fromhex(sha))
    return digest.hexdigest()


def check_file_list(files):
    """(17a) A world's file list as a server announced it [(path, size, sha)], checked as
    strictly as an import before anything is written: allowed types, sizes and names, no
    "." or ".." parts, no two paths that only differ in capitals (Windows can't keep both).
    Raises WorldImportError."""
    seen = set()
    for rel, size, sha in files:
        parts = rel.split("/")
        if rel.startswith("/") or any(part in ("", ".", "..") for part in parts) or "\\" in rel:
            raise WorldImportError(f"'{rel[:60]}' isn't a safe file name.")
        if not _SHA.fullmatch(sha) or size < 0:
            raise WorldImportError(f"'{rel[:60]}' was described oddly.")
        if rel.lower() in seen:
            raise WorldImportError(f"Two files are called '{rel[:60]}' (only the capitals differ).")
        seen.add(rel.lower())
    _check_contents([(rel, None, size) for rel, size, _sha in files])
    if not any(rel == "manifest.json" for rel, _size, _sha in files):
        raise WorldImportError("It has no manifest.json at the top.")


# --- Importing ---

@dataclass
class PendingImport:
    """A world that has been checked and copied aside, waiting for commit() or cancel()."""
    info: WorldInfo
    staging: Path
    existing: Any = None        # an imported world with the same id
    replaces_builtin: bool = False     # a built-in world with the same id
    problems: list = field(default_factory=list)   # from World.check(); not fatal
    skipped: int = 0                   # clutter files left out

    @property
    def conflict(self):
        """True when importing would replace something, so the player should confirm."""
        return self.existing is not None or self.replaces_builtin

    def commit(self):
        """Move the world into UserData/worlds, replacing an existing copy. Returns its info."""
        if not self.staging.is_dir():
            raise WorldImportError("This import was already finished or cancelled.")
        retired: Any = None
        old: Any = self.existing
        if old:
            retired = WORLDS_DIR / f"{RETIRED_PREFIX}{secrets.token_hex(4)}"
            os.replace(old.root, retired)
        target = _free_folder_name(self.info.id)
        try:
            os.replace(self.staging, target)
        except OSError as err:
            if retired is not None:  # put the old copy back
                os.replace(retired, old.root)
            raise WorldImportError(f"Couldn't move the world into place ({err}).") from None
        if retired is not None:
            _remove_tree(retired)
        return read_manifest(target)

    def cancel(self):
        _remove_tree(self.staging)


def prepare_import(source):
    """Check a world folder or .zip and copy it aside. Raises WorldImportError.

    The copy stays out of the game's sight until commit(), so cancelling or failing
    leaves the library exactly as it was.
    """
    source = Path(source)
    if not source.exists():
        raise WorldImportError(f"Couldn't find {source}.")
    source = source.resolve()
    worlds_dir = WORLDS_DIR.resolve()
    if source == worlds_dir or worlds_dir in source.parents:
        raise WorldImportError("That world is already in your worlds folder.")

    archive = None
    if source.is_dir():
        files, skipped = _list_folder(source)
        opener = _folder_opener()
    elif source.suffix.lower() == ".zip" and zipfile.is_zipfile(source):
        files, skipped, archive = _list_zip(source)
        opener = _zip_opener(archive)
    else:
        raise WorldImportError("Choose a world folder or a .zip file of one.")

    try:
        prefix = _find_world_root(files)
        files = [(rel[len(prefix):], src, size) for rel, src, size in files
                 if rel.startswith(prefix)]
        _check_contents(files)

        WORLDS_DIR.mkdir(parents=True, exist_ok=True)
        staging = WORLDS_DIR / f"{STAGING_PREFIX}{secrets.token_hex(4)}"
        staging.mkdir()
        try:
            _copy_files(files, opener, staging)
            try:
                info = read_manifest(staging)
            except WorldError as err:
                raise WorldImportError(str(err).replace(f"{staging.name}/", "")) from None
            problems = World(info).check()
        except BaseException:
            _remove_tree(staging)
            raise
    finally:
        if archive is not None:
            archive.close()

    entries = list_worlds()
    existing: Any = next((e for e in entries if not e.builtin and e.info and e.info.id == info.id),
                         None)
    replaces_builtin = any(f.is_dir() and (f / "manifest.json").is_file()
                           and _manifest_id(f) == info.id
                           for f in (BUILTIN_WORLDS_DIR.iterdir()
                                     if BUILTIN_WORLDS_DIR.is_dir() else []))
    return PendingImport(info, staging, existing, replaces_builtin, problems, skipped)


def delete_world(entry):
    """Delete an imported world folder. Built-in worlds can't be deleted."""
    root = Path(entry.root).resolve()
    if entry.builtin or WORLDS_DIR.resolve() not in root.parents:
        raise WorldImportError("Only imported worlds can be deleted.")
    _remove_tree(root)
    _hash_cache.pop(root, None)


def cleanup_leftovers():
    """Remove half-finished imports left by a crash. Call once at startup."""
    if not WORLDS_DIR.is_dir():
        return
    for folder in WORLDS_DIR.iterdir():
        if folder.is_dir() and folder.name.startswith((STAGING_PREFIX, RETIRED_PREFIX)):
            _remove_tree(folder)


# --- Reading sources ---

def _list_folder(root):
    files = list(_walk_folder(root, strict=True))
    skipped = sum(1 for _ in _walk_junk(root))
    return files, skipped


def _walk_folder(root, strict):
    """Yield (relative posix path, absolute path, size) for every file that counts.
    strict=True refuses links (they could point anywhere on the computer)."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        for name in list(dirnames):
            sub = here / name
            if _is_junk(name):
                dirnames.remove(name)
            elif sub.is_symlink() or _is_junction(sub):
                if strict:
                    raise WorldImportError(f"'{_rel(sub, root)}' is a shortcut/link to another "
                                           "folder. Worlds can't contain links.")
                dirnames.remove(name)
        for name in filenames:
            path = here / name
            if _is_junk(name):
                continue
            if path.is_symlink():
                if strict:
                    raise WorldImportError(f"'{_rel(path, root)}' is a link to another file. "
                                           "Worlds can't contain links.")
                continue
            yield _rel(path, root), path, path.stat().st_size


def _walk_junk(root):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            if _is_junk(name):
                yield name


def _list_zip(path):
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as err:
        raise WorldImportError(f"That .zip file is damaged ({err}).") from None
    files, skipped, seen = [], 0, {}
    for member in archive.infolist():
        name = member.filename.replace("\\", "/")
        parts = [p for p in name.split("/") if p not in ("", ".")]
        # Escape attempts are refused outright, before anything else (even clutter rules)
        if name.startswith("/") or (len(name) > 1 and name[1] == ":") or ".." in parts:
            archive.close()
            raise WorldImportError(f"'{name}' in the .zip tries to write outside the world "
                                   "folder. This file isn't safe to import.")
        if any(_is_junk(p) for p in parts):
            skipped += 1
            continue
        if member.is_dir():
            continue
        if member.flag_bits & 0x1:
            archive.close()
            raise WorldImportError("The .zip is password-protected. Zip the world without a password.")
        if stat.S_ISLNK(member.external_attr >> 16):
            archive.close()
            raise WorldImportError(f"'{name}' in the .zip is a link. Worlds can't contain links.")
        rel = "/".join(parts)
        key = rel.lower()
        if key in seen:
            archive.close()
            raise WorldImportError(f"The .zip has two files named '{rel}' (differing only in "
                                   "upper/lower case). Rename one of them.")
        seen[key] = True
        files.append((rel, member, member.file_size))
    return files, skipped, archive


def _folder_opener():
    return lambda src: open(src, "rb")


def _zip_opener(archive):
    return lambda member: archive.open(member)


def _find_world_root(files):
    """The folder that holds manifest.json: the top, or one folder down (a zipped folder)."""
    manifests = [rel for rel, _, _ in files
                 if PurePosixPath(rel).name == "manifest.json" and rel.count("/") <= 1]
    top = [m for m in manifests if "/" not in m]
    if top:
        return ""
    if len(manifests) == 1:
        return manifests[0][: -len("manifest.json")]
    if not manifests:
        raise WorldImportError("No manifest.json found. Pick the world's own folder (the one "
                               "with manifest.json and rooms/ in it), or a .zip of it.")
    raise WorldImportError("This contains several worlds (more than one manifest.json). "
                           "Import them one at a time.")


def _check_contents(files):
    if not files:
        raise WorldImportError("The world folder is empty.")
    if len(files) > MAX_FILES:
        raise WorldImportError(f"Too many files ({len(files)}; the limit is {MAX_FILES}).")
    total = 0
    bad_types = []
    for rel, _, size in files:
        parts = rel.split("/")
        if len(rel) > MAX_PATH_CHARS:
            raise WorldImportError(f"The path '{rel[:60]}...' is too long.")
        for part in parts:
            if _BAD_CHARS.search(part) or _WINDOWS_RESERVED.fullmatch(part) \
                    or part.endswith((" ", ".")):
                raise WorldImportError(f"'{rel}' has a name Windows can't store. Rename it.")
        if PurePosixPath(rel).suffix.lower() not in ALLOWED_EXTENSIONS:
            bad_types.append(rel)
        if size > MAX_FILE_BYTES:
            raise WorldImportError(f"'{rel}' is too large (limit {MAX_FILE_BYTES >> 20} MB a file).")
        total += size
    if bad_types:
        listed = ", ".join(bad_types[:5]) + (f" and {len(bad_types) - 5} more"
                                             if len(bad_types) > 5 else "")
        raise WorldImportError(f"Worlds can only contain maps, images, sounds and text. "
                               f"Not allowed: {listed}")
    if total > MAX_TOTAL_BYTES:
        raise WorldImportError(f"The world is too large ({total >> 20} MB; the limit is "
                               f"{MAX_TOTAL_BYTES >> 20} MB).")


def _copy_files(files, opener, staging):
    """Copy every file, counting real bytes: a .zip can lie about its sizes."""
    total = 0
    for rel, src, size in files:
        target = staging.joinpath(*rel.split("/"))
        if staging.resolve() not in target.resolve().parents:
            raise WorldImportError(f"'{rel}' tries to write outside the world folder.")
        target.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        try:
            with opener(src) as fin, open(target, "wb") as fout:
                while chunk := fin.read(1 << 20):
                    written += len(chunk)
                    total += len(chunk)
                    if written > max(size, 0) or written > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                        raise WorldImportError(f"'{rel}' unpacks to more data than it claims. "
                                               "This file isn't safe to import.")
                    fout.write(chunk)
        except (OSError, zipfile.BadZipFile, EOFError) as err:
            raise WorldImportError(f"Couldn't read '{rel}' ({err}).") from None


# --- Exporting and duplicating (17b) ---

MAX_WORLD_NAME = 40
STORED = (".png", ".ogg", ".mp3")   # already packed: stored as they are in a .zip


def _world_files(root):
    """([(rel, path, size)] of what a world can hold, [rel] of what it can't (left out))."""
    files = sorted(_walk_folder(Path(root), strict=False), key=lambda f: f[0])
    keep = [f for f in files if PurePosixPath(f[0]).suffix.lower() in ALLOWED_EXTENSIONS]
    return keep, [f[0] for f in files if f not in keep]


def export_world(entry, folder=None):
    """UserData/exports/<id>.zip: the whole world in a folder of its own (with the label
    saying it's a world), as Worlds > Import .zip takes it. Returns (path, left out): the
    files a world can't hold aren't put in. Raises WorldImportError when it couldn't be
    imported elsewhere (too large, names Windows can't store), or OSError."""
    folder = EXPORTS_DIR if folder is None else Path(folder)
    keep, left_out = _world_files(entry.root)
    if not any(rel == "manifest.json" for rel, _, _ in keep):
        raise WorldImportError("It has no manifest.json.")
    _check_contents(keep)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{entry.info.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(importer.LABEL, importer.label("world"))
            for rel, path, _size in keep:
                stored = PurePosixPath(rel).suffix.lower() in STORED
                archive.write(path, f"{entry.info.id}/{rel}",
                              compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return target, left_out


def check_world_name(name, entries):
    """Why a duplicate can't have that name ("" when it can). entries: the worlds listed."""
    name = " ".join(str(name).split())
    if not name:
        return "Give the world a name."
    if len(name) > MAX_WORLD_NAME:
        return f"World names can be up to {MAX_WORLD_NAME} letters."
    for entry in entries:
        if entry.info is not None and entry.info.name.lower() == name.lower() and not entry.info.downloaded:
            return f"There's already a world called {entry.info.name}. Pick another name."
    return ""


def free_world_id(name, taken):
    """An id from the name (letters, digits and _) that no world has: taken holds the ids
    of the worlds listed (yours, built-in and downloaded)."""
    taken = {t.lower() for t in taken}
    if BUILTIN_WORLDS_DIR.is_dir():
        taken |= {(_manifest_id(f) or "").lower() for f in BUILTIN_WORLDS_DIR.iterdir() if f.is_dir()}
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "world"
    candidate, n = base, 2
    while candidate in taken or (WORLDS_DIR / candidate).exists():
        candidate, n = f"{base}_{n}", n + 1
    return candidate


def duplicate_world(entry, name, taken=(), entries=()):
    """A copy of a world (built-in, downloaded or yours) as a new world of yours in
    UserData/worlds, with its own id from the name (so its saves start fresh) and
    "based_on" in its manifest. Returns (its WorldInfo, files left out). Raises
    WorldImportError (why not) or OSError."""
    name = " ".join(str(name).split())
    error = check_world_name(name, entries)
    if error:
        raise WorldImportError(error)
    keep, left_out = _world_files(entry.root)
    if not any(rel == "manifest.json" for rel, _, _ in keep):
        raise WorldImportError("It has no manifest.json.")
    world_id = free_world_id(name, taken)
    WORLDS_DIR.mkdir(parents=True, exist_ok=True)
    staging = WORLDS_DIR / f"{STAGING_PREFIX}{secrets.token_hex(4)}"
    staging.mkdir()
    try:
        for rel, path, _size in keep:
            target = staging.joinpath(*rel.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        manifest_path = staging / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        out = {}
        for key, value in manifest.items():
            out[key] = value
            if key == "name":
                out["based_on"] = entry.info.name
        out.update(id=world_id, name=name, based_on=entry.info.name)
        manifest_path.write_text(json.dumps(out, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
        read_manifest(staging)
        final = _free_folder_name(world_id)
        os.replace(staging, final)
    except BaseException:
        _remove_tree(staging)
        raise
    return read_manifest(final), left_out


# --- Helpers ---

def _free_folder_name(world_id):
    """UserData/worlds/<id>, or <id>-2, -3... if a folder of that name is in the way."""
    candidate, n = WORLDS_DIR / world_id, 2
    while candidate.exists():
        candidate, n = WORLDS_DIR / f"{world_id}-{n}", n + 1
    return candidate


def _manifest_id(folder):
    try:
        return read_manifest(folder).id
    except WorldError:
        return None


def _remove_tree(path):
    def make_writable(func, target, _exc):  # Windows refuses to delete read-only files
        os.chmod(target, stat.S_IWRITE)
        func(target)
    if Path(path).exists():
        shutil.rmtree(path, onexc=make_writable)


def _is_junk(name):
    if name in (".", ".."):
        return False  # not clutter: path tricks, handled (refused) elsewhere
    return name.lower() in JUNK_NAMES or name.startswith(".")


def _is_junction(path):
    isjunction = getattr(os.path, "isjunction", None)  # Windows directory junctions
    return bool(isjunction and isjunction(path))


def _rel(path, root):
    return Path(path).relative_to(root).as_posix()
