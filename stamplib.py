"""(18a) Stamps: an area of tiles saved as one. They're yours (not a world's), so they can
be used in any map: using one copies the tilesets it needs into that map when they aren't
there already.

UserData/stamps/<id>/stamp.json, with copies of the tilesets it uses in tilesets/:
    {"format": 1, "name": "Little house", "w": 3, "h": 2,
     "tilesets": ["tilesets/house.tsj"],                  its tilesets, in its own folder
     "parts": [{"layer": "Walls", "cells": [[0, 5, 0], 0, ...]}]}
A part is the tiles for one layer (its name, or null for whichever layer is being painted);
its cells go row by row: [which of its tilesets, the tile in it, flip bits], or 0 for
"leave that cell as it is".

    stamps, problems = list_stamps()
    stamp = save_stamp("Little house", brush, doc.tileset_source)    a brush, saved
    brush = brush_of(stamp, world_root)                               ready to paint with
    rename_stamp(stamp, name);  delete_stamp(stamp)
    export_stamp(stamp) -> UserData/exports/<id> stamp.zip;  import_stamp(path) -> Stamp
"""
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import maplib
import tiled
import worldfiles as wf
from maplib import Brush, MapError
from paths import USER_DIR
from tiled import TiledError

STAMPS_DIR = USER_DIR / "stamps"
FORMAT = 1
MAX_SIDE = 64          # tiles, per side
MAX_PARTS = 12
MAX_TILESETS = 16
MAX_NAME = 30
FLIPS = 0xE0000000


@dataclass
class Stamp:
    id: str
    name: str
    w: int
    h: int
    tilesets: list               # its tilesets' paths in its folder ("tilesets/house.tsj")
    parts: list                  # [(layer name or None, [None or (tileset index, tile, flips)])]
    folder: Any = field(default=None)


def check(data, where="stamp.json"):
    """A stamp's JSON, checked: (name, w, h, tilesets, parts). Raises MapError."""
    if not isinstance(data, dict):
        raise MapError(f"{where} isn't a stamp.")
    if isinstance(data.get("format"), int) and data["format"] > FORMAT:
        raise MapError(f"{where} was made by a newer version of the game.")
    name = data.get("name")
    w, h = data.get("w"), data.get("h")
    if not isinstance(name, str) or not name.strip():
        raise MapError(f"{where} has no name.")
    if type(w) is not int or type(h) is not int or not (1 <= w <= MAX_SIDE and 1 <= h <= MAX_SIDE):
        raise MapError(f"{where}: a stamp is 1 to {MAX_SIDE} tiles a side.")
    tilesets = data.get("tilesets")
    if not isinstance(tilesets, list) or len(tilesets) > MAX_TILESETS or not all(
            isinstance(t, str) and len(PurePosixPath(t).parts) == 2 and PurePosixPath(t).parts[0] == "tilesets"
            and t.endswith(".tsj") for t in tilesets):
        raise MapError(f"{where}: its tilesets must be files in its tilesets/ folder.")
    raw_parts = data.get("parts")
    if not isinstance(raw_parts, list) or not 1 <= len(raw_parts) <= MAX_PARTS:
        raise MapError(f"{where}: a stamp has 1 to {MAX_PARTS} parts.")
    parts = []
    for part in raw_parts:
        layer = part.get("layer") if isinstance(part, dict) else None
        cells = part.get("cells") if isinstance(part, dict) else None
        if (layer is not None and not (isinstance(layer, str) and 0 < len(layer) <= MAX_NAME)) \
                or not isinstance(cells, list) or len(cells) != w * h:
            raise MapError(f"{where}: a part needs {w * h} cells.")
        out = []
        for cell in cells:
            if cell == 0 or cell is None:
                out.append(None)
            elif (isinstance(cell, list) and len(cell) == 3 and all(type(v) is int for v in cell)
                  and 0 <= cell[0] < len(tilesets) and 0 <= cell[1] < 1_000_000 and not cell[2] & ~FLIPS):
                out.append(tuple(cell))
            else:
                raise MapError(f"{where}: a cell isn't a tile.")
        parts.append((layer, out))
    return " ".join(name.split())[:MAX_NAME], w, h, list(tilesets), parts


def load_stamp(folder):
    folder = Path(folder)
    data = wf.read_json(folder / "stamp.json", maplib.MAX_TSJ_BYTES)
    name, w, h, tilesets, parts = check(data, f"stamps/{folder.name}/stamp.json")
    return Stamp(folder.name, name, w, h, tilesets, parts, folder)


def list_stamps():
    """([Stamp] by name, problems)."""
    out, problems = [], []
    folder: Path
    for folder in sorted(STAMPS_DIR.iterdir()) if STAMPS_DIR.is_dir() else []:
        if folder.is_dir() and (folder / "stamp.json").is_file():
            try:
                out.append(load_stamp(folder))
            except MapError as err:
                problems.append(str(err))
    out.sort(key=lambda s: s.name.lower())
    return out, problems


def tilesets_of(stamp):
    """[tiled.Tileset or None] of a stamp's tilesets (for drawing it)."""
    out = []
    for key in stamp.tilesets:
        try:
            out.append(tiled.load_tileset(stamp.folder / key, stamp.folder))
        except (TiledError, OSError):
            out.append(None)
    return out


def _free_id(name):
    base = wf.slug(name, "stamp", MAX_NAME)
    final, n = base, 2
    while (STAMPS_DIR / final).exists():
        final, n = f"{base}_{n}", n + 1
    return final


def _write(stamp):
    data = {"format": FORMAT, "name": stamp.name, "w": stamp.w, "h": stamp.h, "tilesets": stamp.tilesets,
            "parts": [{"layer": layer, "cells": [list(c) if c is not None else 0 for c in cells]}
                      for layer, cells in stamp.parts]}
    wf.write_json(stamp.folder / "stamp.json", data)


def save_stamp(name, brush, source_of):
    """Save a brush as a stamp. source_of(key) -> (root, a .tsj path or a tileset's JSON,
    the folder its picture is relative to) for each tileset it uses. Raises MapError, OSError."""
    name = " ".join(str(name).split())[:MAX_NAME] or "Stamp"
    if not (1 <= brush.w <= MAX_SIDE and 1 <= brush.h <= MAX_SIDE):
        raise MapError(f"A stamp can be up to {MAX_SIDE}x{MAX_SIDE} tiles.")
    keys = brush.keys()
    if not keys:
        raise MapError("There's nothing in it to save.")
    if len(keys) > MAX_TILESETS:
        raise MapError(f"A stamp can use up to {MAX_TILESETS} tilesets.")
    folder = STAMPS_DIR / _free_id(name)
    folder.mkdir(parents=True)
    try:
        index = {}
        tilesets = []
        for key in keys:
            root, source, base = source_of(key)
            tilesets.append(maplib.bring_tileset(root, source, folder, base_dir=base))
            index[key] = len(tilesets) - 1
        parts = [(layer, [None if c is None else (index[c[0]], c[1], c[2]) for c in cells])
                 for layer, cells in brush.parts[:MAX_PARTS]]
        stamp = Stamp(folder.name, name, brush.w, brush.h, tilesets, parts, folder)
        _write(stamp)
        return stamp
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def brush_of(stamp, root):
    """A stamp as a brush for the map at root, its tilesets copied in if they aren't there."""
    keys = [maplib.bring_tileset(stamp.folder, stamp.folder / key, root) for key in stamp.tilesets]
    return Brush(stamp.w, stamp.h, [(layer, [None if c is None else (keys[c[0]], c[1], c[2]) for c in cells])
                                    for layer, cells in stamp.parts])


def rename_stamp(stamp, name):
    name = " ".join(str(name).split())[:MAX_NAME]
    if name and name != stamp.name:
        stamp.name = name
        _write(stamp)


def delete_stamp(stamp):
    shutil.rmtree(stamp.folder)


def export_stamp(stamp, folder=maplib.EXPORTS):
    """UserData/exports/<id> stamp.zip: the stamp with its tilesets."""
    found: Any = sorted(stamp.folder.rglob("*"))
    files = {p.relative_to(stamp.folder).as_posix(): p.read_bytes() for p in found if p.is_file()}
    return maplib.zip_up(Path(folder) / f"{stamp.id} stamp.zip", files, "stamp")


def import_stamp(source):
    """A stamp's .zip (made with Export), into your stamps. Returns the Stamp."""
    temp = maplib.read_bundle(source, "stamp", extra=("stamp.json",))
    try:
        if not (temp / "stamp.json").is_file():
            raise MapError("There's no stamp (stamp.json) in that .zip.")
        found = load_stamp(temp)
        for key, ts in zip(found.tilesets, tilesets_of(found)):
            if ts is None:
                raise MapError(f"Its tileset {key} can't be used.")
        target = STAMPS_DIR / _free_id(found.name)
        STAMPS_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copytree(temp, target)
        return load_stamp(target)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def is_stamp(data):
    """A stamp's JSON (for the one Import)."""
    return isinstance(data, dict) and isinstance(data.get("parts"), list) and "w" in data and "h" in data \
        and isinstance(data.get("tilesets"), list)


def name_in(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    return str(data.get("name") or "")[:60] if isinstance(data, dict) else ""
