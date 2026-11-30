"""(17b) One Import for everything: what a dropped or picked file is, by what's inside it.

    found = recognise(path)   # Found(kind, name) or raises ImportKindError (why not)
    kind: "world", "character", "pattern", "enemy", "battle" or "shop"

Exports from 17b on carry a small hidden label at the top of their .zip, LABEL, saying
what's inside: {"kind": "enemy", "game": "17b"}. Every importer skips hidden files, so
older copies of the game ignore it. Files without one are recognised by their shape, with
the checks each Import screen already makes, in this order (none of them overlap):
    a folder or .zip with manifest.json (at the top or one folder down)   a world
    a .zip with character.json (at the top or one folder down)            a character
    the one main .json (a .json file, or the only .json at the top of a .zip):
        "spawners"                                       a pattern
        a list of "enemies"                              a battle
        "buys" as a word, or "sells" or "buy_prices"     a shop (checked before enemies:
                                                         a shop has a name, as an enemy can)
        "hp", "attacks" or "acts"                        an enemy
Anything else: "This isn't something Linked Reality can import."
"""
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

LABEL = ".linked-reality.json"
KINDS = ("world", "character", "pattern", "enemy", "battle", "shop")
NOUNS = {"world": "a world", "character": "a character", "pattern": "a bullet pattern", "enemy": "an enemy",
         "battle": "a battle", "shop": "a shop"}
MAX_JSON = 2 * 1024 * 1024   # bytes of a main .json read to tell what it is
NOT_KNOWN = "This isn't something Linked Reality can import."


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
        raise ImportKindError(NOT_KNOWN)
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
            kind = info.get("kind") if isinstance(info, dict) else None
        except ValueError:
            kind = None
        if kind in KINDS:
            return Found(kind, _zip_name(archive, names, kind))
    visible = [n for n in names if not any(p.startswith(".") or p.lower() == "__macosx" for p in n.split("/"))]
    if any(PurePosixPath(n).name == "manifest.json" and n.count("/") <= 1 for n in visible):
        return Found("world", _zip_name(archive, visible, "world"))
    if any(PurePosixPath(n).name == "character.json" and n.count("/") <= 1 for n in visible):
        return Found("character", _zip_name(archive, visible, "character"))
    top = [n for n in visible if "/" not in n and n.lower().endswith(".json")]
    if len(top) != 1:
        raise ImportKindError(NOT_KNOWN)
    try:
        data = json.loads(_read(archive, top[0], MAX_JSON))
    except ValueError:
        raise ImportKindError(NOT_KNOWN + " (Its .json can't be read.)") from None
    return _by_shape(data)


def _read(archive, name, limit):
    """A member's bytes, counting what really comes out (a .zip can lie about sizes).
    Raises ValueError when it's larger than limit or can't be read."""
    member = next((i for i in archive.infolist() if i.filename.replace("\\", "/") == name), None)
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


def _by_shape(data):
    if not isinstance(data, dict):
        raise ImportKindError(NOT_KNOWN)
    name = data.get("name") if isinstance(data.get("name"), str) else ""
    if isinstance(data.get("spawners"), list):
        return Found("pattern", name)
    if isinstance(data.get("enemies"), list):
        return Found("battle", name)
    if isinstance(data.get("buys"), str) or isinstance(data.get("sells"), list) or "buy_prices" in data:
        return Found("shop", name)
    if any(key in data for key in ("hp", "attacks", "acts")):
        return Found("enemy", name)
    raise ImportKindError(NOT_KNOWN)


def _zip_name(archive, names, kind):
    """The name inside, when it's easy to find (for the question about where it goes)."""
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
