"""(17b) One Import for everything: what a dropped or picked file is, by what's inside it.

    found = recognise(path)   # Found(kind, name) or raises ImportKindError (why not)
    kind: "world", "character", "pattern", "enemy", "battle", "shop", "look" (a finished
          look, 17c) or "pictures" (pictures to make a look from, 17b fix 1)

Exports from 17b on carry a small hidden label at the top of their .zip, LABEL, saying
what's inside: {"kind": "enemy", "game": "17b"}. Every importer skips hidden files, so
older copies of the game ignore it. Files without one are recognised by their shape, with
the checks each Import screen already makes, in this order (none of them overlap):
    a folder or .zip with manifest.json (at the top or one folder down)   a world
    a .zip with character.json (at the top or one folder down)            a character
    the one main .json (a .json file, or the only .json at the top of a .zip):
        "spawners"                                       a pattern
        (19c) "layers" with "length" and "swap"           a transition
        a list of "enemies"                              a battle
        "buys" as a word, or "sells" or "buy_prices"     a shop (checked before enemies:
                                                         a shop has a name, as an enemy can)
        "hp", "attacks" or "acts"                        an enemy
(17c) a look: a .json in the sprite format ("animations", and "frame_size" or "frames"),
    on its own, or the only .json at the top (or in the one folder inside) of a folder
    or .zip                                                                   a look
(17b fix 1) pictures, when none of the above is there:
    a .png, or a folder or .zip with PNGs and no .json   pictures for a new look
    a .gif                                               "Save each frame as a PNG"
(18a) maps: a .zip with rooms/<room>.tmj (and its tilesets/)             a room template
    a .zip with only tilesets/ (a .tsj and its picture)                     a tileset
    a .zip with stamp.json at the top (made with a stamp's Export)          a stamp
(19f.2) a .json with a SOUL's colour and its ability, or a .zip labelled so         a SOUL
(19g.2) a .zip labelled so, or a folder with a pack's set.json          a pack of vessel parts
(20c) a .json with a "sprite" and what it says, or how it grows         a companion
Anything else: "This isn't something Linked Reality can import."
"""
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

LABEL = ".linked-reality.json"
KINDS = ("world", "character", "pattern", "enemy", "battle", "shop", "look", "room", "tileset", "stamp",
         "voice", "portraits", "transition", "soul", "parts", "companion")   # (18c: a voice and a portrait set, shared from Create or the library)
NOUNS = {"world": "a world", "character": "a character", "pattern": "a bullet pattern", "enemy": "an enemy",
         "battle": "a battle", "shop": "a shop", "look": "a look", "pictures": "pictures for a look",
         "room": "a room template", "tileset": "a tileset", "stamp": "a stamp", "voice": "a voice",
         "portraits": "a portrait set", "transition": "a transition", "soul": "a SOUL",
         "parts": "a pack of vessel parts", "companion": "a companion"}   # (20c)
MAX_JSON = 2 * 1024 * 1024   # bytes of a main .json read to tell what it is
NOT_KNOWN = "This isn't something Linked Reality can import."
GIF = ("That's a GIF: the game can only read its first frame. Save each frame as a PNG, "
       "put them in a .zip or a folder, and import that.")   # (17b fix 1)


class ImportKindError(Exception):
    """What a file is can't be told (or it can't be read)."""


@dataclass
class Found:
    kind: str
    name: str = ""          # its name, when it says


def label(kind):
    """The label's bytes, for an export's .zip."""
    from versions import VERSION
    return (json.dumps({"kind": kind, "game": VERSION}) + "\n").encode("utf-8")


def recognise(path):
    path = Path(path)
    if path.is_dir():
        if _manifest_in(path):
            return Found("world", _manifest_name(path))
        if (path / "character.json").is_file() or any((sub / "character.json").is_file()
                                                      for sub in path.iterdir() if sub.is_dir()):
            raise ImportKindError("Characters come as a .zip (made with Export). Zip the folder first.")
        if (path / "set.json").is_file():   # (19g.2)
            try:
                if (path / "set.json").stat().st_size <= MAX_JSON:
                    return _by_shape(json.loads((path / "set.json").read_bytes()))
            except (OSError, ValueError):
                pass
        look = _look_in_folder(path)
        if look is not None:
            return Found("look", look)
        return _pictures(_folder_files(path), path.name)
    if not path.is_file():
        raise ImportKindError(f"Couldn't find {path.name}.")
    suffix = path.suffix.lower()
    if path.name.lower() == "manifest.json":
        raise ImportKindError("That's a world's manifest.json: drop the world's folder (or a .zip of it) instead.")
    if path.name.lower() == "character.json":
        raise ImportKindError("Characters come as a .zip (made with Export in the character picker).")
    if suffix == ".json":
        try:
            if path.stat().st_size > MAX_JSON:
                raise ImportKindError(NOT_KNOWN)
            data = json.loads(path.read_bytes())
        except (OSError, ValueError):
            raise ImportKindError(NOT_KNOWN + " (It isn't a JSON file the game can read.)") from None
        return _by_shape(data)
    if suffix == ".png":   # (17b fix 1: a sheet for a new look)
        return Found("pictures", path.stem)
    if suffix == ".gif":
        raise ImportKindError(GIF)
    if suffix != ".zip" or not zipfile.is_zipfile(path):
        raise ImportKindError(NOT_KNOWN)
    try:
        with zipfile.ZipFile(path) as archive:
            return _in_zip(archive)
    except (zipfile.BadZipFile, OSError) as err:
        raise ImportKindError(f"That .zip file is damaged ({err}).") from None


def _in_zip(archive):
    names = [i.filename.replace("\\", "/") for i in archive.infolist() if not i.is_dir()]
    if LABEL in names:
        try:
            info = json.loads(_read(archive, LABEL, 4096))
            kind: Any = info.get("kind") if isinstance(info, dict) else None
        except ValueError:
            kind = None
        if kind in KINDS:
            return Found(kind, _zip_name(archive, names, kind))
    visible = [n for n in names if not any(p.startswith(".") or p.lower() == "__macosx" for p in n.split("/"))]
    if any(PurePosixPath(n).name == "manifest.json" and n.count("/") <= 1 for n in visible):
        return Found("world", _zip_name(archive, visible, "world"))
    if any(PurePosixPath(n).name == "character.json" and n.count("/") <= 1 for n in visible):
        return Found("character", _zip_name(archive, visible, "character"))
    maps = _map_kind(visible)   # (18a)
    if maps is not None:
        return Found(maps, _zip_name(archive, visible, maps))
    top = [n for n in visible if "/" not in n and n.lower().endswith(".json")]
    candidates = top   # (17c) a look: its one .json, at the top or in the one folder inside
    if not top:
        folders = {n.split("/")[0] for n in visible if n.count("/") == 1}
        if len(folders) == 1:
            candidates = [n for n in visible if n.count("/") == 1 and n.lower().endswith(".json")]
    if len(candidates) == 1:
        try:
            data: Any = json.loads(_read(archive, candidates[0], MAX_JSON))
        except ValueError:
            data = None
        if is_look(data):
            return Found("look", _look_name(data, candidates[0]))
    if not any(n.lower().endswith(".json") for n in visible):   # (17b fix 1: pictures for a look)
        return _pictures(visible, PurePosixPath(archive.filename or "look").stem)
    if len(top) != 1:
        raise ImportKindError(NOT_KNOWN)
    try:
        data = json.loads(_read(archive, top[0], MAX_JSON))
    except ValueError:
        raise ImportKindError(NOT_KNOWN + " (Its .json can't be read.)") from None
    return _by_shape(data)


def _folder_files(path):
    """The names of a folder's files (and of the one folder inside it, if it has no files)."""
    files = [p.name for p in path.iterdir() if p.is_file() and not p.name.startswith(".")]
    subs = [p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if not files and len(subs) == 1:
        files = [p.name for p in subs[0].iterdir() if p.is_file() and not p.name.startswith(".")]
    return files


def is_look(data):
    """(17c) Whether a .json's contents are a look (the sprite format, sprites.py)."""
    return isinstance(data, dict) and isinstance(data.get("animations"), dict) \
        and ("frame_size" in data or "frames" in data or "directions" in data)


def _look_name(data, name):
    title = data.get("name")
    return title.strip()[:60] if isinstance(title, str) and title.strip() else PurePosixPath(name).stem


def _look_in_folder(path):
    """(17c) A look's name when a folder (or the one folder inside it) holds a look's .json."""
    files = [p for p in path.iterdir() if p.is_file() and p.suffix.lower() == ".json" and not p.name.startswith(".")]
    subs = [p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if not files and len(subs) == 1:
        files = [p for p in subs[0].iterdir() if p.is_file() and p.suffix.lower() == ".json"]
    if len(files) != 1:
        return None
    try:
        if files[0].stat().st_size <= MAX_JSON:
            data = json.loads(files[0].read_bytes())
            if is_look(data):
                return _look_name(data, files[0].name)
    except (OSError, ValueError):
        pass
    return None


def _pictures(names, name):
    """(17b fix 1) A look, when there are PNGs; a GIF's message when there are only GIFs."""
    suffixes = [PurePosixPath(n).suffix.lower() for n in names]
    if ".png" in suffixes:
        return Found("pictures", name)
    raise ImportKindError(GIF if ".gif" in suffixes else NOT_KNOWN)


def _read(archive, name, limit):
    """A member's bytes, counting what really comes out (a .zip can lie about sizes).
    Raises ValueError when it's larger than limit or can't be read."""
    member: Any = next((i for i in archive.infolist() if i.filename.replace("\\", "/") == name), None)
    if member is None or member.flag_bits & 0x1:
        raise ValueError("not there, or password-protected")
    out = bytearray()
    try:
        with archive.open(member) as f:
            while chunk := f.read(64 * 1024):
                out += chunk
                if len(out) > limit:
                    raise ValueError("too large")
    except (OSError, zipfile.BadZipFile, EOFError, RuntimeError, NotImplementedError) as err:
        raise ValueError(str(err)) from None
    return bytes(out)


def is_companion(data):
    """(20c) Whether a file's JSON is a companion's (companions.py): a name and a look, and what only they have."""
    return isinstance(data, dict) and isinstance(data.get("name"), str) and isinstance(data.get("sprite"), str) \
        and not any(k in data for k in ("hp", "attacks", "acts", "spawners", "sells", "buys")) \
        and any(k in data for k in ("talk", "talks", "comments", "start", "better", "per_level", "rogue", "spells", "kind"))


def _by_shape(data):
    if not isinstance(data, dict):
        raise ImportKindError(NOT_KNOWN)
    if is_look(data):   # (17c)
        return Found("look", _look_name(data, ""))
    name: Any = data.get("name") if isinstance(data.get("name"), str) else ""
    if isinstance(data.get("ability"), dict) and isinstance(data.get("soul"), str):   # (19f.2)
        name = data["ability"].get("name")
        return Found("soul", name if isinstance(name, str) else "")
    if isinstance(data.get("parts"), dict) and data.get("kind") in ("extra", "set"):   # (19g.2)
        return Found("parts", name)
    if isinstance(data.get("spawners"), list):
        return Found("pattern", name)
    if isinstance(data.get("layers"), list) and "length" in data and "swap" in data:   # (19c)
        return Found("transition", name)
    if isinstance(data.get("enemies"), list):
        return Found("battle", name)
    if isinstance(data.get("buys"), str) or isinstance(data.get("sells"), list) or "buy_prices" in data:
        return Found("shop", name)
    if any(key in data for key in ("hp", "attacks", "acts")):
        return Found("enemy", name)
    if is_companion(data):   # (20c)
        return Found("companion", name)
    raise ImportKindError(NOT_KNOWN)


def _map_kind(names):
    """(18a) "room", "tileset" or "stamp" from what's in a .zip, or None."""
    lower = [n.lower() for n in names]
    if "stamp.json" in lower and all(n == "stamp.json" or n.startswith("tilesets/") for n in lower):
        return "stamp"
    if any(n.startswith("rooms/") and n.endswith(".tmj") and n.count("/") == 1 for n in lower) \
            and all(n.startswith(("rooms/", "tilesets/")) for n in lower):
        return "room"
    if any(n.startswith("tilesets/") and n.endswith(".tsj") for n in lower) and all(n.startswith("tilesets/")
                                                                                    for n in lower):
        return "tileset"
    return None


def _zip_name(archive, names, kind):
    """The name inside, when it's easy to find (for the question about where it goes)."""
    if kind in ("room", "tileset"):   # (18a: the file's name)
        suffix = ".tmj" if kind == "room" else ".tsj"
        return next((PurePosixPath(n).stem for n in names if n.lower().endswith(suffix)), "")
    if kind == "stamp":
        names = [n for n in names if n.lower() == "stamp.json"]
    try:
        if kind in ("world", "character"):
            target = "manifest.json" if kind == "world" else "character.json"
            member = next(n for n in names if PurePosixPath(n).name == target and n.count("/") <= 1
                          and not any(p.startswith(".") or p.lower() == "__macosx" for p in n.split("/")))
        else:
            member = next(n for n in names if "/" not in n and n.lower().endswith(".json") and not n.startswith("."))
        data = json.loads(_read(archive, member, MAX_JSON))
        return str(data.get("name") or "")[:60] if isinstance(data, dict) else ""
    except (StopIteration, ValueError):
        return ""


def _manifest_in(folder):
    if (folder / "manifest.json").is_file():
        return True
    return any((sub / "manifest.json").is_file() for sub in folder.iterdir() if sub.is_dir())


def _manifest_name(folder):
    for path in [folder / "manifest.json"] + [sub / "manifest.json" for sub in folder.iterdir() if sub.is_dir()]:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return str(data.get("name") or "")[:60] if isinstance(data, dict) else ""
            except (OSError, ValueError):
                return ""
    return ""
