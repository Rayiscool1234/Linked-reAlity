"""(18a fix 1) Your data (characters, saves, worlds, settings, your player key) in one
place for every version of the game: where it is, bringing it in from an older version's
folder, and a note when it was last used by a newer version. paths.py chooses the folder.

    where()                       (folder, words saying what it is)
    old_copies()                  [OldCopy] of older versions' UserData beside this game,
                                  newest first (only looked for when the data is shared)
    bring_in(source, fresh)       copy an old UserData (or a game folder holding one) in.
                                  fresh (the folder was new this start): everything comes,
                                  settings and player key too; otherwise only what isn't
                                  here yet (nothing here is replaced). The old folder is
                                  never changed. Returns a Brought.
    note_version(version)         records the newest version that used this data; returns
                                  words when that's newer than this copy, else None

Before 18a fix 1 each copy of the game kept UserData beside itself, so a new version
(unzipped into a new folder) started empty. Copies older than 18a fix 1 still do: they
never see the shared folder.
"""
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import paths
import versions

VERSION_FILE = "data_version.json"
MAX_LOOK = 200               # folders looked at beside the game
SEARCH_DIRS = None           # (for tests) folders to look in instead of beside the game
FRESH_ONLY = ("settings.json", VERSION_FILE, "crash.log")   # what a first start makes itself


@dataclass
class OldCopy:
    folder: Path             # the UserData folder
    name: str                # what to call it: its game folder's name
    when: float = 0.0        # when it was last used
    characters: int = 0


@dataclass
class Brought:
    copied: int = 0          # files copied in
    kept: int = 0            # files already here, left as they were
    characters: int = 0      # characters it had
    kept_key: bool = False   # your player key here was kept (the old one differs)
    names: list = field(default_factory=list)


def where():
    """(folder, what it is in words)."""
    kind = paths.DATA_KIND
    words = {"shared": "Every version of the game on this computer uses it.",
             "beside": "Kept beside this copy of the game (UserData). Only this copy uses it.",   # (as before 18a fix 1)
             "test": "A test copy: its own UserData.",
             "chosen": "The folder LINKED_REALITY_DATA names."}[kind]
    return paths.USER_DIR, words


def _userdata_of(folder):
    """The UserData folder a dropped or picked folder means: itself, or the one in it."""
    folder = Path(folder)
    if (folder / "UserData").is_dir():
        return folder / "UserData"
    return folder


def looks_like_data(folder):
    folder = Path(folder)
    return folder.is_dir() and ((folder / "settings.json").is_file() or (folder / "characters").is_dir())


def _last_used(folder: Any):
    newest = 0.0
    name: Any
    for name in ("settings.json", "identity.json"):
        path = folder / name
        if path.is_file():
            newest = max(newest, path.stat().st_mtime)
    sub: Any
    for sub in ("characters", "saves"):
        base = folder / sub
        if base.is_dir():
            for path in list(base.iterdir())[:500]:
                try:
                    newest = max(newest, path.stat().st_mtime)
                except OSError:
                    pass
    return newest


def _characters(folder):
    base = folder / "characters"
    return sum(1 for p in base.iterdir() if p.is_dir()) if base.is_dir() else 0


def old_copies():
    """Older versions' UserData folders beside this game (and one folder up, for a zip
    unzipped into a folder of its own), newest first."""
    if paths.DATA_KIND not in ("shared", "chosen") or paths.MAC_APP:
        return []
    here = paths.BASE_DIR.resolve()
    mine = paths.USER_DIR.resolve()
    roots = SEARCH_DIRS if SEARCH_DIRS is not None else [here.parent, here.parent.parent]
    found, seen = [], set()
    for root in roots:
        root = Path(root)
        try:
            children = sorted(p for p in root.iterdir() if p.is_dir())[:MAX_LOOK]
        except OSError:
            continue
        for child in children:
            candidates = [child]
            if child.name.lower().startswith("linked"):
                try:
                    candidates += sorted(p for p in child.iterdir() if p.is_dir())[:20]
                except OSError:
                    pass
            for game in candidates:
                data = game / "UserData"
                try:
                    if game.resolve() == here or not looks_like_data(data):
                        continue
                    key = data.resolve()
                except OSError:
                    continue
                if key == mine or key in seen or key.is_relative_to(mine):
                    continue
                seen.add(key)
                found.append(OldCopy(data, game.name, _last_used(data), _characters(data)))
    found.sort(key=lambda c: c.when, reverse=True)
    return found


def bring_in(source, fresh=False, into=None):
    """Copy an older version's data in. Raises ValueError (not data, or this very folder)
    or OSError."""
    into = Path(into or paths.USER_DIR)
    source = _userdata_of(source)
    if not looks_like_data(source):
        raise ValueError("That folder has no Linked Reality data in it (a UserData folder with "
                         "settings.json or characters/).")
    if source.resolve() == into.resolve() or source.resolve().is_relative_to(into.resolve()) \
            or into.resolve().is_relative_to(source.resolve()):
        raise ValueError("That's the folder your data is in already.")
    out = Brought(characters=_characters(source))
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        rel = Path(dirpath).relative_to(source)
        for name in filenames:
            src = Path(dirpath) / name
            if src.is_symlink() or not src.is_file():
                continue
            target = into / rel / name
            replace = fresh and (rel == Path(".") and name in FRESH_ONLY + ("identity.json",))
            if target.exists() and not replace:
                out.kept += 1
                if rel == Path(".") and name == "identity.json" and target.read_bytes() != src.read_bytes():
                    out.kept_key = True
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".part")
            shutil.copy2(src, temp)
            os.replace(temp, target)
            out.copied += 1
    return out


def note_version(version=None, folder=None):
    """Remember the newest version that used this data. Words to show when that's newer
    than this copy (some things made there may be missing here), else None."""
    version = version or versions.VERSION
    path = Path(folder or paths.USER_DIR) / VERSION_FILE
    newest = None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        newest = versions.clean(data.get("newest")) if isinstance(data, dict) else None
    except (OSError, ValueError):
        pass
    if newest is not None and versions.compare(newest, version) == 1:
        return (f"Your data was last used by Linked Reality {versions.shown(newest)}, and this is "
                f"{versions.shown(version)}. Things made with the newer one may be missing here, "
                "and saving them here could lose them.")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(json.dumps({"newest": version, "at": round(time.time())}) + "\n", encoding="utf-8")
        os.replace(temp, path)
    except OSError:
        pass
    return None
