"""(19f.2) SOULs of your own: a colour and the ability you built for it (builtabilities.py),
kept in UserData/souls/<id>.json, made in Create > SOULs or on a character's SOUL page, and
shared as a file or through the library.

    {
        "format": 1,
        "soul": "#8040c0",               its colour
        "ability": {...}                 its ability; the SOUL goes by its name
    }

    souls = list_souls()                 # [Soul], by name; .problem when it can't be used
    one = save_soul(colour, ability, soul_id=None)   # None: a new one
    copy = duplicate(one); delete(one)
    path = export_soul(one)              # UserData/exports/<name>.json
    blob = export_bytes(one)             # the .zip the library takes
    one = install_soul(path)             # from a .json or a .zip, always as a new one
    save_draft(...) / load_draft() / drop_draft()    unsaved work (one at a time)

A character carries its own copy of the ability, so changing or deleting a SOUL here never
changes anyone who has it.
"""
import io
import json
import re
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import builtabilities as ba
import soulstates
from importer import LABEL, label
from paths import USER_DIR

SOULS_DIR = USER_DIR / "souls"
EXPORTS = USER_DIR / "exports"
DRAFT = SOULS_DIR / ".draft.json"
FORMAT = 1
MAX_SOULS = 500
MAX_BYTES = 64 * 1024
START_COLOUR = "#38c0c8"      # what a new one starts with
_ID = re.compile(r"[a-z0-9_-]{1,64}")
_SLUG = re.compile(r"[^a-z0-9]+")


class SoulError(Exception):
    """Why not, in words."""


@dataclass
class Soul:
    id: str
    colour: str = START_COLOUR
    ability: dict | None = None
    path: Path | None = None
    problem: str = ""

    @property
    def name(self):
        return self.ability["name"] if self.ability else self.id

    @property
    def credit(self):
        """Who made it first, when it came from someone else."""
        return (self.ability or {}).get("credit", "")


def own_colour(value) -> Any:
    """A colour of someone's own ("#rrggbb"), or None (one of the seven, or not a colour)."""
    colour = soulstates.clean(value)
    return colour if soulstates.is_custom(colour) else None


def read_soul(data, soul_id=""):
    """A Soul from its JSON. Raises SoulError."""
    if not isinstance(data, dict):
        raise SoulError("It isn't a SOUL.")
    if type(data.get("format")) is int and data["format"] > FORMAT:
        raise SoulError("It was made with a newer version of the game.")
    ability, colour = ba.clean(data.get("ability")), own_colour(data.get("soul"))
    if ability is None or colour is None:
        raise SoulError("It isn't a SOUL with an ability of its own.")
    return Soul(soul_id, colour, ability)


def to_json(colour, ability):
    return {"format": FORMAT, "soul": colour, "ability": ability}


def _load(path):
    if path.stat().st_size > MAX_BYTES:
        raise SoulError("It's too big to be a SOUL.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise SoulError("It isn't data the game can read.") from None
    return read_soul(data, path.stem)


def list_souls():
    if not SOULS_DIR.is_dir():
        return []
    out = []
    path: Path
    for path in sorted(SOULS_DIR.glob("*.json"))[:MAX_SOULS]:
        if not _ID.fullmatch(path.stem):
            continue
        try:
            one = _load(path)
        except (SoulError, OSError) as err:
            one = Soul(path.stem, problem=str(err))
        one.path = path
        out.append(one)
    return sorted(out, key=lambda s: (bool(s.problem), s.name.lower(), s.id))


def load_soul(soul_id):
    """One of them, by id. Raises SoulError."""
    path = SOULS_DIR / f"{soul_id}.json"
    if not _ID.fullmatch(str(soul_id)) or not path.is_file():
        raise SoulError("That SOUL isn't there any more.")
    one = _load(path)
    one.path = path
    return one


def _free_id(name):
    stem = _SLUG.sub("_", name.lower()).strip("_")[:40] or "soul"
    if stem in ("con", "prn", "aux", "nul") or re.fullmatch(r"(com|lpt)[0-9]", stem):   # (Windows' own names)
        stem = "_" + stem
    found, n = stem, 2
    while (SOULS_DIR / f"{found}.json").exists():
        found, n = f"{stem}_{n}", n + 1
    return found


def _write(path: Any, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def save_soul(colour: Any, ability: Any, soul_id=None):
    """Save it (its file keeps its name when the SOUL's changes). Returns the Soul."""
    ability, colour = ba.clean(ability), own_colour(colour)
    if ability is None or colour is None:
        raise SoulError("It needs a colour of its own and an ability.")
    if soul_id is None and SOULS_DIR.is_dir() and len(list(SOULS_DIR.glob("*.json"))) >= MAX_SOULS:
        raise SoulError(f"You have {MAX_SOULS} SOULs already. Delete one first.")
    soul_id = soul_id or _free_id(ability["name"])
    one = Soul(soul_id, colour, ability, SOULS_DIR / f"{soul_id}.json")
    _write(one.path, to_json(one.colour, one.ability))
    return one


def free_name(name: str):
    """The name with a number behind it when one of yours has it already."""
    taken = {s.name.lower() for s in list_souls()}
    if name.lower() not in taken:
        return name
    name, n = re.sub(r" \d{1,3}$", "", name), 2   # ("Dawn 2" copied is "Dawn 3")
    while True:
        tail = f" {n}"
        found = name[:ba.MAX_NAME - len(tail)].rstrip() + tail
        if found.lower() not in taken:
            return found
        n += 1


def duplicate(one):
    return save_soul(one.colour, dict(one.ability, name=free_name(one.name)))


def delete(one):
    one.path.unlink(missing_ok=True)


# --- Sharing ---

def _file_stem(one):
    return _SLUG.sub("_", one.name.lower()).strip("_") or one.id


def export_soul(one, folder=EXPORTS):
    path = Path(folder) / f"{_file_stem(one)} soul.json"
    _write(path, to_json(one.colour, one.ability))
    return path


def export_bytes(one):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(LABEL, label("soul"))
        archive.writestr("soul.json", json.dumps(to_json(one.colour, one.ability), ensure_ascii=False) + "\n")
    return out.getvalue()


def install_soul(path, credit=""):
    """A SOUL from a .json (Export) or a .zip (the library), as a new one of yours. credit: who
    shared it, kept unless it says already who made it. Raises SoulError."""
    path = Path(path)
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                infos = [i for i in archive.infolist() if i.filename.lower().endswith(".json") and i.filename != LABEL]
                if len(infos) != 1 or infos[0].file_size > MAX_BYTES:
                    raise SoulError("There's no SOUL in that.")
                data = json.loads(archive.read(infos[0]).decode("utf-8"))
        elif path.stat().st_size > MAX_BYTES:
            raise SoulError("It's too big to be a SOUL.")
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise SoulError("It can't be read.") from None
    except OSError as err:
        raise SoulError(f"It can't be read ({err}).") from None
    one: Any = read_soul(data)
    return save_soul(one.colour, dict(one.ability, name=free_name(one.name), credit=one.credit or credit))


# --- Unsaved work ---

def save_draft(colour, ability, soul_id=None):
    data = dict(to_json(colour, ability), at=round(time.time()))
    if soul_id:
        data["id"] = soul_id
    _write(DRAFT, data)


def load_draft():
    """(Soul, when it was kept), or None. Its id is "" when it wasn't one of yours yet."""
    try:
        data = json.loads(DRAFT.read_text(encoding="utf-8"))
        one = read_soul(data)
    except (OSError, ValueError, SoulError):
        return None
    if isinstance(data.get("id"), str) and _ID.fullmatch(data["id"]) and (SOULS_DIR / f"{data['id']}.json").is_file():
        one.id = data["id"]
    when = data.get("at")
    return one, when if type(when) is int else 0


def drop_draft():
    try:
        DRAFT.unlink(missing_ok=True)
    except OSError:
        pass
