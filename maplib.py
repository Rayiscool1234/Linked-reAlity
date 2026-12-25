"""(18a) Maps made in the game: a room's tiles, layers and walls, the map's tilesets, new
rooms and room templates.

A map is one of your worlds. Its rooms are rooms/<room>.tmj and its tilesets are
tilesets/<name>.tsj with their pictures, all in Tiled's own format (worlds.py says what the
game reads from them), so a room made here opens in Tiled and the other way round. Tile
data is written as plain numbers (Tiled's CSV), or zlib-packed when a room is very big.

    doc = MapDoc.load(root, room_id)          a room's map, ready to change (raises MapError)
    with doc.change():                        one undo step: doc.set_gid(), stamp(), rect(),
        doc.stamp(layer, col, row, w, h, gids)    flood(), add_layer(), resize()...
    doc.goto(pos)                             undo or redo to a step (doc.pos is where it is)
    doc.save()                                rooms/<room>.tmj, and tilesets whose tiles changed
    make_room(place, name, (w, h), template)  a new room, written straight away
    add_png_tileset(root, png, 20, 20, name)  a picture cut into tiles, for the whole map
    bring_tileset(src_root, source, root)     a tileset from somewhere else, copied in

A room's layers: tile layers (bool "collision": every tile on it is solid; bool "above":
drawn over the player), groups and object layers (things made in Tiled, kept as they are).
New rooms get Floor, Walls (solid), Props and Above. Invisible walls (the Solid brush) are
a hidden tile layer named "Solid" with "collision", painted with the map's solid tileset
(tilesets/solid.tsj: one red tile, made the first time it's needed). A tile can also be
"always solid" (the tileset's bool "solid", like water); that belongs to the tileset, so it
holds in every room that uses it.

Keys: a tileset is known by its file, relative to the world ("tilesets/sandbox.tsj"), or,
for one kept inside the room's map, "room:<first tile ID>". A brush cell is (key, tile
number in that tileset, flip bits), or None for "leave it as it is".

(18b) Tilesets drawn in the sprite maker: add_blank_tileset() makes an empty one to draw
on, grow_tileset() records tiles added to one (its picture made taller), and a tileset's
palette is its string property "palette". A room whose tilesets' numbers would overlap
because one grew gets them spread out again when it's opened (and saved that way).

Room templates: a copy of any room. From the same map it's a full copy (with what's placed
in it); from another map (or an imported template .zip) its tiles, layers and walls come,
with the tilesets they use, and the rest (people, doors, spawn points, music) stays behind.
"""
import array
import base64
import copy
import json
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
import zlib
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import importer
import placelib
import tiled
import worldfiles as wf
from patternlib import open_zip, read_member, safe_members
from paths import USER_DIR
from tiled import GID_MASK, TiledError

TILE = 20                       # a new map's tile size, when it has no tilesets yet
DEFAULT_SIZE = (20, 12)         # a new room, in tiles
MAX_SIDE = 512                  # tiles, per side (tiled.MAX_MAP_TILES is 512 x 512)
MAX_LAYERS = 40
MAX_NAME = 30
NEW_LAYERS = (("Floor", {}), ("Walls", {"collision": True}), ("Props", {}), ("Above", {"above": True}))
SOLID_LAYER = "Solid"
SOLID_COLOR = (230, 60, 60, 120)
SOLID_EDGE = (255, 90, 90, 230)
_SOLID_NAME = re.compile(r"solid(_\d+x\d+)?(_\d+)?")
MAX_TSJ_BYTES = 1024 * 1024
MAX_TILESET_IMAGE_BYTES = 16 * 1024 * 1024
MAX_TILESET_SIDE = 8192
MAX_BUNDLE_BYTES = 48 * 1024 * 1024
MAX_BUNDLE_FILES = 120
PACK_ABOVE = 6 * 1024 * 1024    # a room's file bigger than this as plain numbers is packed (zlib)
TILED_VERSION = "1.11.2"        # what new files say they were saved with (Tiled checks "version")
FILE_VERSION = "1.10"
EXPORTS = USER_DIR / "exports"
MAP_DRAFTS = USER_DIR / "drafts" / "maps"
IMAGE_SUFFIXES = (".png",)
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class MapError(Exception):
    """A map can't be read, made or changed; the message says why."""


# --- Layers and tilesets in memory ---

class Layer:
    """One of the map's layers: its JSON (without the tiles or the layers inside it),
    `cells` (an array of tile IDs) for a tile layer, `children` for a group."""
    __slots__ = ("raw", "cells", "children")

    def __init__(self, raw, cells=None, children=None):
        self.raw, self.cells, self.children = raw, cells, children

    @property
    def kind(self):
        return self.raw.get("type")

    @property
    def name(self):
        return str(self.raw.get("name", ""))

    @property
    def visible(self):
        return self.raw.get("visible", True) is not False

    def prop(self, name):
        for item in self.raw.get("properties") or []:
            if isinstance(item, dict) and item.get("name") == name:
                return item.get("value")
        return None

    @property
    def is_solid_layer(self):
        return self.kind == "tilelayer" and self.name.lower() == SOLID_LAYER.lower() and self.prop("collision") is True


def set_prop(raw, name, value):
    """A custom property on a layer's (or map's) JSON: a bool, or None to take it away."""
    props = [p for p in raw.get("properties") or [] if not (isinstance(p, dict) and p.get("name") == name)]
    if value is not None:
        props.append({"name": name, "type": "bool" if isinstance(value, bool) else "string", "value": value})
    if props:
        raw["properties"] = props
    else:
        raw.pop("properties", None)


@dataclass
class TS:
    """A tileset the room uses."""
    firstgid: int
    key: str
    ts: Any                  # tiled.Tileset
    entry: dict                 # as in the map's "tilesets" list (inside the map: all of it)
    path: object = None         # the .tsj file; None when it's inside the map


@dataclass
class Brush:
    """What painting puts down: w x h cells in one or more parts (layer name or None for
    the layer being painted, and the cells, row by row: (key, tile, flips) or None)."""
    w: int
    h: int
    parts: list = field(default_factory=list)

    @classmethod
    def one(cls, key, local, flags=0):
        return cls(1, 1, [(None, [(key, local, flags)])])

    @property
    def single(self):
        """(key, tile) when it's one tile, else None."""
        if self.w == 1 and self.h == 1 and len(self.parts) == 1 and self.parts[0][1][0] is not None:
            return self.parts[0][1][0][:2]
        return None

    def keys(self):
        return sorted({cell[0] for _layer, cells in self.parts for cell in cells if cell is not None})


class Op:
    __slots__ = ("serial", "cells", "other")

    def __init__(self, serial, cells, other):
        self.serial, self.cells, self.other = serial, cells, other


_SERIAL = [0]


def _next_serial():
    _SERIAL[0] += 1
    return _SERIAL[0]


def key_of(path, root):
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def is_solid_tileset(key, ts):
    """The map's own tileset for invisible walls (made by ensure_solid_tileset)."""
    stem = PurePosixPath(key).stem
    return bool(_SOLID_NAME.fullmatch(stem)) and ts.tilecount == 1 and ts.tile_properties.get(0, {}).get("solid") is True


def map_tilesets(root):
    """([(key, tiled.Tileset)], problems): the map's tilesets (tilesets/*.tsj), by name."""
    out, problems = [], []
    folder = Path(root) / "tilesets"
    for path in sorted(folder.glob("*.tsj")) if folder.is_dir() else []:
        try:
            out.append((key_of(path, root), tiled.load_tileset(path, root)))
        except (TiledError, OSError, ValueError) as err:
            problems.append(str(err))
    return out, problems


# --- One room's map ---

class MapDoc:
    def __init__(self, root, room_id, data, read_only=False, solid=None):
        self.root = Path(root)
        self.room_id = room_id
        self.path = self.root / "rooms" / f"{room_id}.tmj"
        self.read_only = read_only
        try:
            tmap = tiled.map_from_data(data, self.path, self.root)
        except TiledError as err:
            raise MapError(str(err)) from None
        self.meta = {k: copy.deepcopy(v) for k, v in data.items() if k not in ("layers", "tilesets")}
        entries = {e.get("firstgid"): e for e in data.get("tilesets") or [] if isinstance(e, dict)}
        self.tilesets = []
        for ts in tmap.tilesets:
            entry = copy.deepcopy(entries[ts.firstgid])
            if "source" in entry:
                path = tiled.safe_path(self.root, self.path.parent, entry["source"], "")
                self.tilesets.append(TS(ts.firstgid, key_of(path, self.root), ts, entry, path))
            else:
                self.tilesets.append(TS(ts.firstgid, f"room:{ts.firstgid}", ts, entry, None))
        gids = [layer.gids for layer in tmap.layers if isinstance(layer, tiled.TileLayer)]
        gids.reverse()
        self.layers = self._read(data.get("layers") or [], gids)
        self.spread_tilesets()
        self.solid = copy.deepcopy(solid) if solid else {}    # key -> {tile: bool}: "always solid" changed here
        self.ops, self.pos = [], 0
        self.base = _next_serial()
        self.saved_mark = self.base
        self.building: Any = None
        self.depth = 0
        self.version = 0            # goes up when layers, tilesets or the size change
        self.touched = set()        # (col, row) of cells changed since take_touched()
        self.all_touched = True
        self.map_tilesets = []
        self.problems = []
        self.refresh_map_tilesets()

    @classmethod
    def load(cls, root, room_id, read_only=False):
        root = Path(root)
        path = root / "rooms" / f"{room_id}.tmj"
        try:
            data = tiled.load_json(path, f"rooms/{room_id}.tmj")
        except TiledError as err:
            raise MapError(str(err)) from None
        return cls(root, room_id, data, read_only)

    def _read(self, raws, gids):
        out = []
        for raw in raws:
            if not isinstance(raw, dict):
                continue
            kind = raw.get("type")
            if kind == "tilelayer":
                cells = array.array("I", gids.pop())
                out.append(Layer({k: copy.deepcopy(v) for k, v in raw.items()
                                  if k not in ("data", "encoding", "compression", "chunks")}, cells))
            elif kind == "group":
                out.append(Layer({k: copy.deepcopy(v) for k, v in raw.items() if k != "layers"}, None,
                                 self._read(raw.get("layers") or [], gids)))
            else:
                out.append(Layer(copy.deepcopy(raw)))
        return out

    def spread_tilesets(self):
        """(18b) A tileset that grew (tiles drawn onto it) can reach the next one's first
        tile ID: move the later ones up, and the tiles that use them."""
        order = sorted(self.tilesets, key=lambda t: t.firstgid)
        firsts, news, free = [t.firstgid for t in order], [], 1
        for t in order:
            news.append(max(t.firstgid, free))
            free = news[-1] + t.ts.tilecount
        if news == firsts:
            return

        def moved(gid):
            bare = gid & GID_MASK
            if not bare:
                return gid
            i = next((k for k in range(len(firsts) - 1, -1, -1) if firsts[k] <= bare), -1)
            if i < 0 or news[i] == firsts[i]:
                return gid
            return (bare - firsts[i] + news[i]) | (gid & ~GID_MASK & 0xFFFFFFFF)
        for layer in self.all_layers():
            if layer.cells is not None:
                layer.cells = array.array("I", (moved(g) for g in layer.cells))
        for _layer, obj in self.objects():
            if isinstance(obj.get("gid"), int):
                obj["gid"] = moved(obj["gid"])
        for t, new in zip(order, news):
            t.firstgid = t.ts.firstgid = t.entry["firstgid"] = new

    # --- What's there ---

    @property
    def width(self):
        return self.meta["width"]

    @property
    def height(self):
        return self.meta["height"]

    @property
    def tile_w(self):
        return self.meta["tilewidth"]

    @property
    def tile_h(self):
        return self.meta["tileheight"]

    @property
    def background(self):
        try:
            return tiled.read_color(self.meta.get("backgroundcolor"), "") or (0, 0, 0)
        except TiledError:
            return 0, 0, 0

    def refresh_map_tilesets(self):
        self.map_tilesets, self.problems = map_tilesets(self.root)

    def tileset(self, key) -> Any:
        """The tiled.Tileset for a key: the room's, or one of the map's."""
        found = next((t.ts for t in self.tilesets if t.key == key), None)
        if found is None:
            found = next((ts for k, ts in self.map_tilesets if k == key), None)
        return found

    def palette(self):
        """[(key, tiled.Tileset)] to paint with: the room's tilesets, then the map's others
        (not the solid one)."""
        out = [(t.key, t.ts) for t in self.tilesets if not is_solid_tileset(t.key, t.ts)]
        have = {k for k, _ts in out} | {t.key for t in self.tilesets}
        out += [(k, ts) for k, ts in self.map_tilesets if k not in have and not is_solid_tileset(k, ts)]
        return out

    def tileset_source(self, key):
        """(root, a .tsj path or the tileset's JSON, the folder its picture is relative to),
        for bring_tileset()."""
        inside: Any = next((t for t in self.tilesets if t.key == key and t.path is None), None)
        if inside is not None:
            entry = self._entry(inside)
            return self.root, entry, self.path.parent
        return self.root, self.root / key, None

    def cell_info(self, gid):
        """(key, tile, flips) for a tile ID, or None for nothing."""
        bare = gid & GID_MASK
        if not bare:
            return None
        found: Any = None
        for t in self.tilesets:
            if t.firstgid <= bare:
                found = t
        if found is None or bare - found.firstgid >= found.ts.tilecount:
            return None
        return found.key, bare - found.firstgid, gid & ~GID_MASK & 0xFFFFFFFF

    def solid_tile(self, key, local):
        """Is this tile "always solid"?"""
        changed = self.solid.get(key, {})
        if local in changed:
            return changed[local]
        ts = self.tileset(key)
        return ts is not None and ts.tile_properties.get(local, {}).get("solid") is True

    def all_layers(self, layers=None):
        for layer in self.layers if layers is None else layers:
            yield layer
            if layer.children is not None:
                yield from self.all_layers(layer.children)

    def tile_layers(self):
        """[(layer, label)] of the tile layers, top first (as Tiled lists them)."""
        out = []

        def walk(layers, prefix):
            for layer in layers:
                if layer.kind == "tilelayer":
                    out.append((layer, prefix + layer.name))
                elif layer.children is not None:
                    walk(layer.children, prefix + layer.name + "/")
        walk(self.layers, "")
        out.reverse()
        return out

    def draw_order(self):
        """[(layer, opacity, (dx, dy), shown in the game)] bottom to top: what's drawn under
        the player first, then what's over it (as the game does)."""
        below, above = [], []

        def walk(layers, visible, opacity, offset, inherited_above):
            for layer in layers:
                lv = visible and layer.visible
                lo = opacity * float(layer.raw.get("opacity", 1) or 0)
                off = (offset[0] + float(layer.raw.get("offsetx", 0) or 0),
                       offset[1] + float(layer.raw.get("offsety", 0) or 0))
                up = inherited_above if layer.prop("above") is None else layer.prop("above") is True
                if layer.kind == "tilelayer":
                    (above if up else below).append((layer, lo, off, lv))
                elif layer.children is not None:
                    walk(layer.children, lv, lo, off, up)
        walk(self.layers, True, 1.0, (0, 0), False)
        return below + above

    def solid_layer(self):
        return next((layer for layer in self.layers if layer.is_solid_layer), None)

    def parent_of(self, target, layers=None) -> Any:
        layers = self.layers if layers is None else layers
        for layer in layers:
            if layer is target:
                return layers
            if layer.children is not None:
                found = self.parent_of(target, layer.children)
                if found is not None:
                    return found
        return None

    def objects(self):
        """[(layer JSON, object JSON)] of every object made in Tiled."""
        out = []
        for layer in self.all_layers():
            if layer.kind == "objectgroup":
                out += [(layer.raw, obj) for obj in layer.raw.get("objects") or [] if isinstance(obj, dict)]
        return out

    # --- Changing it: everything inside change() is one undo step ---

    @contextmanager
    def change(self):
        self.begin()
        try:
            yield self
        except BaseException:
            self.abort()
            raise
        self.end()

    def begin(self):
        """Start one undo step (a stroke can take several moves of the mouse: begin(), the
        changes, then end(); or abort() to take them back)."""
        if self.building is None:
            self.building = {"cells": {}, "other": []}
            self.depth = 0
        self.depth += 1

    def end(self):
        """Finish the step. True if it changed anything."""
        if self.building is None:
            return False
        self.depth -= 1
        if self.depth > 0:
            return False
        built, self.building = self.building, None
        cells = [(arr, d) for arr, d in built["cells"].values() if any(o != n for o, n in d.values())]
        if cells or built["other"]:
            self.ops = self.ops[:self.pos] + [Op(_next_serial(), cells, built["other"])]
            self.pos += 1
            return True
        return False

    def abort(self):
        self.cancel()
        self.building = None
        self.depth = 0

    def cancel(self):
        """Take back what the change() under way did so far (Escape mid-stroke)."""
        built = self.building
        if built is None:
            return
        for arr, d in built["cells"].values():
            for i, (old, _new) in d.items():
                arr[i] = old
        for part in reversed(built["other"]):
            self._part(part, back=True)
        built["cells"].clear()
        built["other"].clear()
        self.all_touched = True

    def _check(self):
        if self.read_only:
            raise MapError("The built-in worlds are read-only.")
        if self.building is None:
            raise RuntimeError("changes go inside doc.change()")

    def set_gid(self, layer, col, row, gid):
        if not (0 <= col < self.width and 0 <= row < self.height) or layer.cells is None:
            return
        self._check()
        i = row * self.width + col
        arr = layer.cells
        old = arr[i]
        if old == gid:
            return
        entry = self.building["cells"].setdefault(id(arr), (arr, {}))[1]
        if i in entry:
            entry[i][1] = gid
        else:
            entry[i] = [old, gid]
        arr[i] = gid
        self.touched.add((col, row))

    def gid(self, layer, col, row):
        if layer.cells is None or not (0 <= col < self.width and 0 <= row < self.height):
            return 0
        return layer.cells[row * self.width + col]

    def gid_for(self, cell):
        """The tile ID for a brush cell (key, tile, flips) in this room, adding its tileset
        to the room's list if it isn't there yet (inside change()). None: can't."""
        if cell is None:
            return None
        key, local, flags = cell
        found = next((t for t in self.tilesets if t.key == key), None)
        if found is None:
            ts: Any = next((ts for k, ts in self.map_tilesets if k == key), None)
            if ts is None or key.startswith("room:"):
                return None
            self._check()
            if len(self.tilesets) >= tiled.MAX_TILESETS:
                raise MapError(f"A room can use up to {tiled.MAX_TILESETS} tilesets.")
            firstgid: Any = max((t.firstgid + t.ts.tilecount for t in self.tilesets), default=1)
            source = os.path.relpath(self.root / key, self.path.parent).replace(os.sep, "/")
            path = (self.root / key).resolve()
            found = TS(firstgid, key, tiled.Tileset(firstgid=firstgid, name=ts.name, tile_w=ts.tile_w,
                                                    tile_h=ts.tile_h, columns=ts.columns, tilecount=ts.tilecount,
                                                    margin=ts.margin, spacing=ts.spacing, image=ts.image,
                                                    tile_properties=ts.tile_properties),
                       {"firstgid": firstgid, "source": source}, path)
            self._structural(lambda: self.tilesets.append(found))
        if not 0 <= local < found.ts.tilecount:
            return None
        return (found.firstgid + local) | (flags & ~GID_MASK & 0xFFFFFFFF)

    def gids_for(self, cells):
        return [self.gid_for(cell) for cell in cells]

    def stamp(self, layer, col, row, w, h, gids):
        """Put w x h tile IDs (None: leave that cell) with their top-left at (col, row)."""
        for dy in range(h):
            for dx in range(w):
                gid = gids[dy * w + dx]
                if gid is not None:
                    self.set_gid(layer, col + dx, row + dy, gid)

    def rect(self, layer, c0, r0, c1, r1, w, h, gids, origin=None):
        """Fill the cells from (c0, r0) to (c1, r1) with the brush, repeated from origin."""
        ox, oy = origin or (min(c0, c1), min(r0, r1))
        top: int = max(0, min(r0, r1))
        bottom: int = max(r0, r1)
        left: int = max(0, min(c0, c1))
        right: int = max(c0, c1)
        for row in range(top, min(self.height, bottom + 1)):
            for col in range(left, min(self.width, right + 1)):
                gid = gids[((row - oy) % h) * w + (col - ox) % w]
                if gid is not None:
                    self.set_gid(layer, col, row, gid)

    def flood(self, layer, col, row, w, h, gids):
        """Fill the cells joined to (col, row) that have the same tile, with the brush."""
        if layer.cells is None or not (0 <= col < self.width and 0 <= row < self.height):
            return 0
        width, height, cells = self.width, self.height, layer.cells
        target = cells[row * width + col]
        seen = bytearray(width * height)
        todo = [row * width + col]
        seen[todo[0]] = 1
        count = 0
        while todo:
            i = todo.pop()
            c, r = i % width, i // width
            gid = gids[((r - row) % h) * w + (c - col) % w]
            if gid is not None:
                self.set_gid(layer, c, r, gid)
                count += 1
            for n, ok in ((i - 1, c > 0), (i + 1, c < width - 1), (i - width, r > 0), (i + width, r < height - 1)):
                if ok and not seen[n] and cells[n] == target:
                    seen[n] = 1
                    todo.append(n)
        return count

    # --- Layers, size, tilesets: kept whole for undo ---

    def _snap(self):
        return copy.deepcopy(self.meta), list(self.tilesets), self._snap_layers(self.layers)

    def _snap_layers(self, layers):
        return [(copy.deepcopy(line.raw), line.cells, None if line.children is None else self._snap_layers(line.children))
                for line in layers]

    def _restore(self, snap):
        meta, tilesets, layers = snap
        self.meta = copy.deepcopy(meta)
        self.tilesets = list(tilesets)
        self.layers = self._build(layers)

    def _build(self, snaps):
        return [Layer(copy.deepcopy(raw), cells, None if children is None else self._build(children))
                for raw, cells, children in snaps]

    def _structural(self, change):
        self._check()
        before = self._snap()
        change()
        self.building["other"].append(("state", before, self._snap()))
        self.version += 1
        self.all_touched = True

    def _part(self, part, back):
        if part[0] == "state":
            self._restore(part[1] if back else part[2])
            self.version += 1
        elif part[0] == "solid":
            _kind, key, local, old, new = part
            value = old if back else new
            changed = self.solid.setdefault(key, {})
            if value is None:
                changed.pop(local, None)
            else:
                changed[local] = value
            if not changed:
                self.solid.pop(key, None)

    def _next_layer_id(self):
        used = [line.raw.get("id") for line in self.all_layers() if isinstance(line.raw.get("id"), int)]
        layer_id = max([self.meta.get("nextlayerid") or 1] + [u + 1 for u in used])
        self.meta["nextlayerid"] = layer_id + 1
        return layer_id

    def _new_tile_layer(self, name, props=None, visible=True):
        raw = {"height": self.height, "id": self._next_layer_id(), "name": name, "opacity": 1,
               "type": "tilelayer", "visible": visible, "width": self.width, "x": 0, "y": 0}
        for prop, value in (props or {}).items():
            set_prop(raw, prop, value)
        return Layer(raw, array.array("I", bytes(4 * self.width * self.height)))

    def add_layer(self, name, above=None):
        """A new tile layer just over `above` (or at the top, under the Solid layer)."""
        if sum(1 for _l in self.all_layers()) >= MAX_LAYERS:
            raise MapError(f"A room can have up to {MAX_LAYERS} layers.")
        made = []

        def go():
            layer = self._new_tile_layer(name)
            parent = self.parent_of(above) if above is not None else None
            if parent is None:
                parent = self.layers
                solid = self.solid_layer()
                index = parent.index(solid) if solid is not None else len(parent)
            else:
                index = parent.index(above) + 1
            parent.insert(index, layer)
            made.append(layer)
        self._structural(go)
        return made[0]

    def rename_layer(self, layer, name):
        name = " ".join(str(name).split())[:MAX_NAME]
        if name and name != layer.name:
            self._structural(lambda: layer.raw.__setitem__("name", name))

    def set_visible(self, layer, visible):
        if layer.visible != visible:
            self._structural(lambda: layer.raw.__setitem__("visible", bool(visible)))

    def set_flag(self, layer, name, value):
        if (layer.prop(name) is True) != value:
            self._structural(lambda: set_prop(layer.raw, name, True if value else None))

    def remove_layer(self, layer):
        parent = self.parent_of(layer)
        if parent is not None:
            self._structural(lambda: parent.remove(layer))

    def move_layer(self, layer, up):
        """Up (drawn later) or down past the next tile layer or group beside it. False if it
        can't go further."""
        parent = self.parent_of(layer)
        if parent is None:
            return False
        index = parent.index(layer)
        step = 1 if up else -1
        other = index + step
        while 0 <= other < len(parent) and parent[other].kind not in ("tilelayer", "group"):
            other += step
        if not 0 <= other < len(parent):
            return False

        def go():
            parent.pop(index)
            parent.insert(other, layer)   # (past the other one, either way)
        self._structural(go)
        return True

    def ensure_solid_layer(self, solid_key):
        """The Solid layer (invisible walls), made at the top if there isn't one."""
        layer = self.solid_layer()
        if layer is not None:
            return layer
        if not any(k == solid_key for k, _ts in self.map_tilesets):
            self.refresh_map_tilesets()
        made = []

        def go():
            made.append(self._new_tile_layer(SOLID_LAYER, {"collision": True}, visible=False))
            made[0].raw["opacity"] = 0.6
            self.layers.append(made[0])
        self._structural(go)
        self.gid_for((solid_key, 0, 0))
        return made[0]

    def set_tile_solid(self, key, local, value):
        """Make a tile always solid (or not), in its tileset. (Kept as what it is, not as a
        change from the file: the file changes when it's saved.)"""
        self._check()
        old = self.solid_tile(key, local)
        if old != bool(value):
            part = ("solid", key, local, old, bool(value))
            self._part(part, back=False)
            self.building["other"].append(part)
            self.all_touched = True

    def resize(self, dx, dy, width, height, remove=(), move_in=()):
        """Make the room width x height tiles; what was at (col, row) is at (col + dx,
        row + dy) now, things made in Tiled too. remove / move_in: ids of those objects to
        take away, or to put back inside."""
        if not (1 <= width <= max(MAX_SIDE, self.width) and 1 <= height <= max(MAX_SIDE, self.height)) \
                or width * height > tiled.MAX_MAP_TILES:
            raise MapError(f"Rooms can be 1 to {MAX_SIDE} tiles a side.")
        tw, th = self.tile_w, self.tile_h
        remove, move_in = set(remove), set(move_in)

        def go():
            old_w, old_h = self.width, self.height
            for layer in self.all_layers():
                if layer.cells is not None:
                    new = array.array("I", bytes(4 * width * height))
                    c0, c1 = max(0, dx), min(width, old_w + dx)
                    for row in range(max(0, dy), min(height, old_h + dy)):
                        if c1 > c0:
                            o = (row - dy) * old_w - dx
                            new[row * width + c0:row * width + c1] = layer.cells[o + c0:o + c1]
                    layer.cells = new
                    layer.raw["width"], layer.raw["height"] = width, height
                elif layer.kind == "objectgroup":
                    kept = []
                    for obj in layer.raw.get("objects") or []:
                        if not isinstance(obj, dict) or obj.get("id") in remove:
                            continue
                        obj["x"] = _num(obj.get("x", 0)) + dx * tw
                        obj["y"] = _num(obj.get("y", 0)) + dy * th
                        if obj.get("id") in move_in:
                            _move_in(obj, width * tw, height * th)
                        kept.append(obj)
                    layer.raw["objects"] = kept
            self.meta["width"], self.meta["height"] = width, height
        self._structural(go)

    # --- Undo and redo ---

    def goto(self, pos):
        """Undo or redo until doc.pos is pos (as far as the steps kept allow)."""
        changed = False
        while self.pos > pos and self.ops[self.pos - 1] is not None:
            op = self.ops[self.pos - 1]
            for arr, d in op.cells:
                for i, (old, _new) in d.items():
                    arr[i] = old
            for part in reversed(op.other):
                self._part(part, back=True)
            self.pos -= 1
            changed = True
        while self.pos < pos and self.pos < len(self.ops):
            op = self.ops[self.pos]
            for part in op.other:
                self._part(part, back=False)
            for arr, d in op.cells:
                for i, (_old, new) in d.items():
                    arr[i] = new
            self.pos += 1
            changed = True
        if changed:
            self.all_touched = True

    def prune(self, pos):
        """Steps before pos can't be undone any more: let them go."""
        for i in range(min(pos, len(self.ops))):
            self.ops[i] = None

    @property
    def mark(self):
        return self.ops[self.pos - 1].serial if self.pos else self.base

    @property
    def dirty(self):
        return self.mark != self.saved_mark

    def take_touched(self):
        """(all, cells): what changed since the last call (for redrawing)."""
        out = (self.all_touched, self.touched)
        self.all_touched, self.touched = False, set()
        return out

    # --- Files ---

    def to_data(self, rows=False):
        """The map's JSON, as Tiled writes it. rows: tile data as tokens to lay out (save())."""
        tokens = {}

        def layer_json(layer):
            raw = copy.deepcopy(layer.raw)
            if layer.cells is not None:
                raw["width"], raw["height"] = self.width, self.height
                if rows:
                    token = f"@@LR-ROWS-{len(tokens)}@@"
                    tokens[token] = layer.cells
                    raw["data"] = token
                else:
                    raw["data"] = layer.cells.tolist()
            if layer.children is not None:
                raw["layers"] = [layer_json(child) for child in layer.children]
            return raw

        data = {}
        for key, value in self.meta.items():   # (in Tiled's order: layers after infinite, tilesets after tileheight)
            data[key] = copy.deepcopy(value)
            if key == "infinite":
                data["layers"] = None
            if key == "tileheight":
                data["tilesets"] = None
        data["layers"] = [layer_json(layer) for layer in self.layers]
        data["tilesets"] = [self._entry(t) for t in sorted(self.tilesets, key=lambda t: t.firstgid)]
        used = [line.raw.get("id") for line in self.all_layers() if isinstance(line.raw.get("id"), int)]
        data["nextlayerid"] = max([data.get("nextlayerid") or 1] + [u + 1 for u in used])
        return (data, tokens) if rows else data

    def _entry(self, t):
        entry = copy.deepcopy(t.entry)
        if t.path is None and self.solid.get(t.key):
            _apply_solid(entry, self.solid[t.key])
        return entry

    def tileset_overrides(self):
        """{a .tsj's resolved path: its JSON with this room's "always solid" changes}."""
        out = {}
        for key, changes in self.solid.items():
            if key.startswith("room:") or not changes:
                continue
            path = (self.root / key).resolve()
            data = wf.read_json(path, MAX_TSJ_BYTES)
            if isinstance(data, dict):
                _apply_solid(data, changes)
                out[path] = data
        return out

    def draft(self):
        return {"map": self.to_data(), "solid": {k: {str(i): v for i, v in d.items()} for k, d in self.solid.items()}}

    def save(self):
        """Write rooms/<room>.tmj (and the tilesets whose tiles were made solid or not).
        Raises MapError or OSError."""
        if self.read_only:
            raise MapError("The built-in worlds are read-only.")
        for path, data in self.tileset_overrides().items():
            write_text(path, dumps(data))
        data, tokens = self.to_data(rows=True)
        text = dumps(data, tokens, self.width)
        if len(text) > PACK_ABOVE:   # (very big: packed, as Tiled can write it too)
            text = dumps(data, {t: _packed(cells) for t, cells in tokens.items()}, self.width)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_text(self.path, text)
        self.saved_mark = self.mark


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    return int(number) if number == int(number) else number


def _move_in(obj, width, height):
    w, h = max(0, _num(obj.get("width", 0))), max(0, _num(obj.get("height", 0)))
    top = obj["y"] - h if "gid" in obj else obj["y"]   # (tile objects stand on their bottom edge)
    x = min(max(obj["x"], 0), max(0, width - w))
    y = min(max(top, 0), max(0, height - h))
    obj["x"], obj["y"] = x, y + h if "gid" in obj else y


def object_box(obj):
    """(x, y, w, h) of an object made in Tiled, in room pixels."""
    w, h = max(0, _num(obj.get("width", 0))), max(0, _num(obj.get("height", 0)))
    x, y = _num(obj.get("x", 0)), _num(obj.get("y", 0))
    return x, y - h if "gid" in obj else y, w, h


def _apply_solid(tileset, changes):
    """Set or clear the bool "solid" of tiles in a tileset's JSON."""
    tiles = [t for t in tileset.get("tiles") or [] if isinstance(t, dict)]
    by_id = {t.get("id"): t for t in tiles}
    for local, value in changes.items():
        local = int(local)
        tile = by_id.get(local)
        if tile is None:
            if not value:
                continue
            tile = {"id": local}
            tiles.append(tile)
            by_id[local] = tile
        set_prop(tile, "solid", True if value else None)
        if set(tile) == {"id"}:
            tiles.remove(tile)
    tiles.sort(key=lambda t: t.get("id", 0))
    if tiles:
        tileset["tiles"] = tiles
    else:
        tileset.pop("tiles", None)


def _packed(cells):
    return {"encoding": "base64", "compression": "zlib",
            "data": base64.b64encode(zlib.compress(cells.tobytes() if _little() else _swapped(cells))).decode("ascii")}


def _little():
    return array.array("I", [1]).tobytes()[0] == 1


def _swapped(cells):
    copy_ = array.array("I", cells)
    copy_.byteswap()
    return copy_.tobytes()


def dumps(data, tokens=None, width=1):
    """JSON laid out as Tiled writes it (one space indents), tile data a row per line."""
    text = json.dumps(data, indent=1, ensure_ascii=False)
    for token, cells in (tokens or {}).items():
        if isinstance(cells, dict):   # (packed: "data" plus how it's packed)
            inner = json.dumps(cells["data"])
            text = text.replace(f'"data": "{token}"', f'"compression": "zlib",\n   "data": {inner},\n'
                                f'   "encoding": "base64"')
            continue
        values = cells.tolist()
        lines = [",".join(str(v) for v in values[i:i + width]) for i in range(0, len(values), width)]
        text = text.replace(f'"{token}"', "[" + ",\n    ".join(lines) + "]")
    return text + "\n"


def write_text(path, text):
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


# --- New rooms and templates ---

def first_tileset(root):
    """(key, tiled.Tileset) of the map's first tileset (by name, not the solid one), or None."""
    tilesets, _problems = map_tilesets(root)
    return next(((k, ts) for k, ts in tilesets if not is_solid_tileset(k, ts)), None)


def new_room_data(root, width, height):
    """An empty room: the map's first tileset, and the layers Floor, Walls, Props and Above."""
    first = first_tileset(root)
    tw, th = (first[1].tile_w, first[1].tile_h) if first else (TILE, TILE)
    layers = []
    for i, (name, props) in enumerate(NEW_LAYERS, start=1):
        raw = {"data": [0] * (width * height), "height": height, "id": i, "name": name, "opacity": 1,
               "type": "tilelayer", "visible": True, "width": width, "x": 0, "y": 0}
        for prop, value in props.items():
            set_prop(raw, prop, value)
        layers.append(raw)
    return {"compressionlevel": -1, "height": height, "infinite": False, "layers": layers,
            "nextlayerid": len(layers) + 1, "nextobjectid": 1, "orientation": "orthogonal",
            "renderorder": "right-down", "tiledversion": TILED_VERSION, "tileheight": th,
            "tilesets": [{"firstgid": 1, "source": "../" + first[0]}] if first else [],
            "tilewidth": tw, "type": "map", "version": FILE_VERSION, "width": width}


@dataclass
class Template:
    """A room to start a new one from."""
    root: object
    room_id: str
    place_name: str
    width: int = 0
    height: int = 0


def templates(places):
    """[Template] of every room in these places (each place's rooms, by name)."""
    out: list = []
    for place in places:
        root = place.world_root
        path: Path
        for path in sorted((root / "rooms").glob("*.tmj")):
            if not _ID.fullmatch(path.stem):
                continue
            data = wf.read_json(path, tiled.MAX_JSON_BYTES)
            if not isinstance(data, dict):
                continue
            out.append(Template(root, path.stem, place.name, data.get("width", 0), data.get("height", 0)))
    return out


def same_world(a, b):
    return Path(a).resolve() == Path(b).resolve()


def check_size(width, height):
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise MapError(f"A room can be 1 to {MAX_SIDE} tiles a side.")


def make_room(place, name, size=DEFAULT_SIZE, template=None):
    """A new room in a world of yours, written straight away: empty (size in tiles), or a
    copy of a template (its own size). Returns its id. Raises MapError, OSError."""
    if place.read_only:
        raise MapError("Built-in worlds can't be changed.")
    room_id, error = placelib.check_name(name, place)
    if error:
        raise MapError(error)
    root = place.world_root
    if template is None:
        check_size(*size)
        data = new_room_data(root, *size)
    else:
        data = room_from_template(template.root, template.room_id, root)
    (root / "rooms").mkdir(parents=True, exist_ok=True)
    write_text(root / "rooms" / f"{room_id}.tmj", dumps(data))
    if template is not None and same_world(template.root, root):
        layer, _problems = placelib.load_layer(root, template.room_id)
        if not placelib.is_empty(layer):
            placelib.save_layer(place, room_id, layer)
    return room_id


def room_from_template(src_root, room_id, root):
    """A room's map JSON to copy into the world at root: all of it from the same world;
    from another, its tiles, layers and walls with the tilesets copied in."""
    src_root, root = Path(src_root), Path(root)
    path = src_root / "rooms" / f"{room_id}.tmj"
    try:
        tiled.load_map(path, src_root)   # (only a room the game can read)
        data = tiled.load_json(path, f"rooms/{room_id}.tmj")
    except TiledError as err:
        raise MapError(str(err)) from None
    data = copy.deepcopy(data)
    if same_world(src_root, root):
        return data
    entries = []
    for entry in sorted((e for e in data.get("tilesets") or [] if isinstance(e, dict)), key=lambda e: e["firstgid"]):
        if "source" in entry:
            source = tiled.safe_path(src_root, path.parent, entry["source"], "")
            key = bring_tileset(src_root, source, root)
        else:
            key = bring_tileset(src_root, entry, root, base_dir=path.parent)
        entries.append({"firstgid": entry["firstgid"], "source": "../" + key})
    data["tilesets"] = entries
    _keep_walls(data.get("layers") or [])
    if data.get("properties"):
        set_prop(data, "music", None)
        set_prop(data, "on_enter", None)
    return data


def _keep_walls(layers):
    """Only walls stay in object layers (a room from somewhere else: its people, doors and
    spawn points belong there)."""
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        if layer.get("type") == "group":
            _keep_walls(layer.get("layers") or [])
        elif layer.get("type") == "objectgroup":
            named_collision = str(layer.get("name", "")).split("/")[-1].lower() == "collision"
            layer["objects"] = [obj for obj in layer.get("objects") or [] if isinstance(obj, dict) and (
                str(obj.get("type") or obj.get("class") or "").lower() == "wall"
                or (named_collision and not (obj.get("type") or obj.get("class"))))]


# --- Tilesets ---

def _signature(data):
    keep = {k: v for k, v in data.items() if k not in ("image", "name", "tiledversion", "version", "firstgid",
                                                       "source", "imagewidth", "imageheight")}
    return json.dumps(keep, sort_keys=True)


def bring_tileset(src_root, source, root, base_dir=None):
    """Copy a tileset (a .tsj file in src_root, or one kept inside a map: its JSON with
    base_dir the map's folder) and its picture into root/tilesets, unless the same one is
    there already. Returns its key there ("tilesets/<name>.tsj"). Raises MapError, OSError."""
    src_root, root = Path(src_root), Path(root)
    if isinstance(source, dict):
        data = {k: copy.deepcopy(v) for k, v in source.items() if k not in ("firstgid", "source")}
        base, stem = Path(base_dir), str(source.get("name") or "tileset")
    else:
        source = Path(source)
        data = wf.read_json(source, MAX_TSJ_BYTES)
        if not isinstance(data, dict):
            raise MapError(f"{source.name} can't be read.")
        base, stem = source.parent, source.stem
    try:
        check = tiled.load_tileset(base / "_check.tsj", src_root, data) if "image" in data else None
    except TiledError as err:
        raise MapError(str(err)) from None
    if check is None:
        raise MapError(f"The tileset {stem} has no picture.")
    image = tiled.safe_path(src_root, base, data["image"], stem)
    suffix = image.suffix.lower() or ".png"
    blob = image.read_bytes()
    folder = root / "tilesets"
    name = wf.slug(stem, "tileset", 40)
    sig = _signature(data)
    for path in sorted(folder.glob("*.tsj")) if folder.is_dir() else []:   # (the same one is there already)
        there = wf.read_json(path, MAX_TSJ_BYTES)
        if isinstance(there, dict) and _signature(there) == sig and isinstance(there.get("image"), str):
            picture = (path.parent / there["image"]).resolve()
            if picture.is_file() and picture.is_relative_to(root.resolve()) and picture.read_bytes() == blob:
                return key_of(path, root)
    final, n = name, 2
    while (folder / f"{final}.tsj").exists() or (folder / f"{final}{suffix}").exists():
        final, n = f"{name}_{n}", n + 1
    data["image"] = f"{final}{suffix}"
    data["name"] = str(data.get("name") or final)[:MAX_NAME]
    data["type"] = "tileset"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{final}{suffix}").write_bytes(blob)
    write_text(folder / f"{final}.tsj", dumps(data))
    return f"tilesets/{final}.tsj"


def png_size(blob):
    """(width, height) of a PNG's bytes. Raises MapError if it isn't one."""
    if not blob.startswith(b"\x89PNG\r\n\x1a\n") or blob[12:16] != b"IHDR" or len(blob) < 24:
        raise MapError("That isn't a PNG picture.")
    return struct.unpack(">II", blob[16:24])


def read_png(path):
    """A PNG's bytes, checked. Raises MapError."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_TILESET_IMAGE_BYTES:
            raise MapError(f"{path.name} is too large (over {MAX_TILESET_IMAGE_BYTES >> 20} MB).")
        blob = path.read_bytes()
    except OSError as err:
        raise MapError(f"Couldn't read {path.name} ({err}).") from None
    width, height = png_size(blob)
    if max(width, height) > MAX_TILESET_SIDE:
        raise MapError(f"{path.name} is {width}x{height}; tileset pictures can be up to "
                       f"{MAX_TILESET_SIDE} a side.")
    return blob


def tileset_json(name, image, width, height, tile_w, tile_h):
    columns, rows = width // tile_w, height // tile_h
    if columns < 1 or rows < 1:
        raise MapError(f"The picture is {width}x{height}: too small for tiles of {tile_w}x{tile_h}.")
    return {"columns": columns, "image": image, "imageheight": height, "imagewidth": width, "margin": 0,
            "name": name, "spacing": 0, "tilecount": columns * rows, "tiledversion": TILED_VERSION,
            "tileheight": tile_h, "tilewidth": tile_w, "type": "tileset", "version": FILE_VERSION}


def free_tileset_name(root, name):
    folder = Path(root) / "tilesets"
    base = wf.slug(name, "tileset", 40)
    final, n = base, 2
    while (folder / f"{final}.tsj").exists() or (folder / f"{final}.png").exists():
        final, n = f"{base}_{n}", n + 1
    return final


def add_png_tileset(root, png, tile_w, tile_h, name):
    """A picture cut into tiles, as a new tileset of the map (written straight away).
    Returns its key. Raises MapError, OSError."""
    if not (1 <= tile_w <= tiled.MAX_TILE_SIZE and 1 <= tile_h <= tiled.MAX_TILE_SIZE):
        raise MapError(f"Tiles can be 1 to {tiled.MAX_TILE_SIZE} pixels a side.")
    blob = read_png(png)
    width, height = png_size(blob)
    final = free_tileset_name(root, name)
    data = tileset_json(" ".join(str(name).split())[:MAX_NAME] or final, f"{final}.png", width, height, tile_w, tile_h)
    folder = Path(root) / "tilesets"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{final}.png").write_bytes(blob)
    write_text(folder / f"{final}.tsj", dumps(data))
    return f"tilesets/{final}.tsj"


def add_blank_tileset(root, tile_w, tile_h, name, columns=8, rows=4):
    """(18b) An empty tileset to draw on (columns x rows see-through tiles). Returns its key."""
    if not (1 <= tile_w <= tiled.MAX_TILE_SIZE and 1 <= tile_h <= tiled.MAX_TILE_SIZE):
        raise MapError(f"Tiles can be 1 to {tiled.MAX_TILE_SIZE} pixels a side.")
    final = free_tileset_name(root, name)
    width, height = tile_w * columns, tile_h * rows
    data = tileset_json(" ".join(str(name).split())[:MAX_NAME] or final, f"{final}.png", width, height, tile_w, tile_h)
    folder = Path(root) / "tilesets"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{final}.png").write_bytes(_png(width, height, lambda x, y: (0, 0, 0, 0)))
    write_text(folder / f"{final}.tsj", dumps(data))
    return f"tilesets/{final}.tsj"


def grow_tileset(root, key, tilecount, width, height):
    """(18b) Tiles were added to a tileset (its picture is now width x height)."""
    path = Path(root) / key
    data = wf.read_json(path, MAX_TSJ_BYTES)
    if not isinstance(data, dict):
        raise MapError(f"{key} can't be read.")
    data["tilecount"], data["imagewidth"], data["imageheight"] = int(tilecount), int(width), int(height)
    write_text(path, dumps(data))


def tileset_palette(root, key):
    """(18b) The colours saved with a tileset (its "palette" property), or None."""
    if key.startswith("room:"):
        return None
    data = wf.read_json(Path(root) / key, MAX_TSJ_BYTES)
    for prop in (data.get("properties") or []) if isinstance(data, dict) else []:
        if isinstance(prop, dict) and prop.get("name") == "palette" and isinstance(prop.get("value"), str):
            return prop["value"].split()
    return None


def set_tileset_palette(root, key, palette):
    if key.startswith("room:"):
        return
    path = Path(root) / key
    data = wf.read_json(path, MAX_TSJ_BYTES)
    if not isinstance(data, dict):
        raise MapError(f"{key} can't be read.")
    set_prop(data, "palette", " ".join(palette))
    write_text(path, dumps(data))


def _png(width, height, pixel):
    """A small RGBA PNG: pixel(x, y) -> (r, g, b, a)."""
    raw = b"".join(b"\x00" + bytes(c for x in range(width) for c in pixel(x, y)) for y in range(height))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def ensure_solid_tileset(root, tile_w, tile_h):
    """The map's tileset for invisible walls (one red tile, "solid"), made if it isn't
    there. Returns its key."""
    root = Path(root)
    folder = root / "tilesets"
    bases = ["solid"] if (tile_w, tile_h) == (TILE, TILE) else []
    bases.append(f"solid_{tile_w}x{tile_h}")
    for base in bases:
        for n in range(1, 20):
            name = base if n == 1 else f"{base}_{n}"
            path = folder / f"{name}.tsj"
            if not path.exists() and not (folder / f"{name}.png").exists():
                def pixel(x, y):
                    edge = x in (0, tile_w - 1) or y in (0, tile_h - 1) or x == y or x == tile_w - 1 - y
                    return SOLID_EDGE if edge else SOLID_COLOR
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"{name}.png").write_bytes(_png(tile_w, tile_h, pixel))
                data = tileset_json(name, f"{name}.png", tile_w, tile_h, tile_w, tile_h)
                data["tiles"] = [{"id": 0, "properties": [{"name": "solid", "type": "bool", "value": True}]}]
                write_text(path, dumps(data))
                return key_of(path, root)
            try:
                ts = tiled.load_tileset(path, root)
            except (TiledError, OSError):
                continue
            if is_solid_tileset(key_of(path, root), ts) and (ts.tile_w, ts.tile_h) == (tile_w, tile_h):
                return key_of(path, root)
    raise MapError("Couldn't make the tileset for invisible walls (tilesets/solid.tsj).")


# --- The Maps list ---

def room_count(place):
    folder = place.world_root / "rooms"
    return sum(1 for p in folder.glob("*.tmj") if _ID.fullmatch(p.stem)) if folder.is_dir() else 0


# --- Drafts: unsaved tiles, kept outside the world ---

def _draft_path(place, room_id):
    return MAP_DRAFTS / f"{place.key.replace(':', '-')}__{room_id}.json"


def save_draft(place, room_id, doc):
    try:
        MAP_DRAFTS.mkdir(parents=True, exist_ok=True)
        wf.write_json(_draft_path(place, room_id), {"saved": time.time(), "draft": doc.draft()})
    except OSError as err:
        print(f"[maps] couldn't keep a draft: {err}")


def load_draft(place, room_id):
    """(draft, when) of unsaved tiles newer than the room's file, or None."""
    path = _draft_path(place, room_id)
    raw = wf.read_json(path, 64 * 1024 * 1024)
    if not isinstance(raw, dict) or not isinstance(raw.get("draft"), dict):
        return None
    when = raw.get("saved")
    room = place.world_root / "rooms" / f"{room_id}.tmj"
    if not isinstance(when, (int, float)) or (room.is_file() and room.stat().st_mtime >= when):
        return None
    return raw["draft"], when


def drop_draft(place, room_id):
    try:
        _draft_path(place, room_id).unlink(missing_ok=True)
    except OSError:
        pass


def doc_from_draft(place, room_id, draft):
    """A MapDoc from a draft (as save_draft kept it), or None if it can't be used."""
    if not isinstance(draft.get("map"), dict):
        return None
    solid = {}
    for key, changes in (draft.get("solid") or {}).items():
        if isinstance(changes, dict):
            solid[str(key)] = {int(i): bool(v) for i, v in changes.items() if str(i).isdigit()}
    try:
        doc = MapDoc(place.world_root, room_id, draft["map"], place.read_only, solid)
    except (MapError, KeyError, TypeError, ValueError):
        return None
    doc.saved_mark = None   # (it isn't what's saved)
    return doc


# --- Exporting and importing room templates and tilesets (.zip) ---

def zip_up(target, files, kind):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label(kind))
        for name in sorted(files):
            archive.writestr(name, files[name])
    os.replace(temp, target)
    return target


def _folder_files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(Path(folder).rglob("*")) if p.is_file()}


def export_room(place, room_id, folder=EXPORTS):
    """UserData/exports/<room> room.zip: the room as a template (its tiles, layers and walls,
    with its tilesets). Returns the path. Raises MapError, OSError."""
    temp = Path(tempfile.mkdtemp(prefix="lr-room-"))
    try:
        data = room_from_template(place.world_root, room_id, temp)
        (temp / "rooms").mkdir(parents=True, exist_ok=True)
        write_text(temp / "rooms" / f"{room_id}.tmj", dumps(data))
        return zip_up(Path(folder) / f"{room_id} room.zip", _folder_files(temp), "room")
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def export_tileset(source, folder=EXPORTS):
    """UserData/exports/<name> tileset.zip: a tileset with its picture. source: (root, the
    .tsj or its JSON, base folder), as MapDoc.tileset_source() gives it."""
    root, tileset, base = source
    temp = Path(tempfile.mkdtemp(prefix="lr-tileset-"))
    try:
        new_key = bring_tileset(root, tileset, temp, base_dir=base)
        return zip_up(Path(folder) / f"{PurePosixPath(new_key).stem} tileset.zip", _folder_files(temp), "tileset")
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def read_bundle(source, noun, rooms=False, extra=()):
    """Unpack an exported room template or tileset (or stamp: extra top files) into a new
    folder, checked the way world imports are. Returns the folder (the caller removes it).
    Raises MapError."""
    archive = open_zip(source, MapError)
    temp = Path(tempfile.mkdtemp(prefix="lr-import-"))
    try:
        total, maps = 0, 0
        with archive:
            for member, name, parts, suffix in safe_members(archive, MapError, MAX_BUNDLE_FILES):
                if name == importer.LABEL or suffix in (".txt", ".md"):
                    continue
                stem = PurePosixPath(name).stem
                if len(parts) == 1 and parts[0] in extra:
                    limit = MAX_TSJ_BYTES
                elif len(parts) == 2 and parts[0] == "tilesets" and suffix in (".tsj",) + IMAGE_SUFFIXES:
                    limit = MAX_TSJ_BYTES if suffix == ".tsj" else MAX_TILESET_IMAGE_BYTES
                elif rooms and len(parts) == 2 and parts[0] == "rooms" and suffix == ".tmj":
                    limit, maps = tiled.MAX_JSON_BYTES, maps + 1
                else:
                    raise MapError(f"A{'n' if noun[0] in 'aeiou' else ''} {noun}'s .zip can only hold "
                                   + ("rooms/ (one .tmj) and " if rooms else "") + f"tilesets/, not '{name}'.")
                if not _ID.fullmatch(stem):
                    raise MapError(f"'{name}': file names can only use letters, numbers, - and _.")
                blob = read_member(archive, member, limit, MapError)
                total += len(blob)
                if total > MAX_BUNDLE_BYTES:
                    raise MapError(f"What's in the .zip is too large together (over {MAX_BUNDLE_BYTES >> 20} MB).")
                if suffix == ".png":
                    png_size(blob)
                target = temp.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(blob)
        if rooms and maps != 1:
            raise MapError(f"A room template's .zip holds one room (rooms/<room>.tmj); this one has {maps}.")
        return temp
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def import_room(place, source):
    """A room template's .zip, as a new room in a world of yours (a free name). Returns
    (room id, note). Raises MapError, OSError."""
    if place.read_only:
        raise MapError("Built-in worlds can't be changed: pick one of your worlds.")
    temp = read_bundle(source, "room template", rooms=True)
    try:
        src_id = next((temp / "rooms").glob("*.tmj")).stem
        name = src_id
        if (place.world_root / "rooms" / f"{src_id}.tmj").exists():
            name = placelib.free_name(src_id, place)
        room_id = make_room(place, name, template=Template(temp, src_id, "the template"))
        note = f"It came in as {room_id} ({src_id} was taken)." if room_id != src_id else ""
        return room_id, note
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def import_tileset(root, source):
    """An exported tileset's .zip, into the map at root. Returns its key."""
    temp = read_bundle(source, "tileset")
    try:
        found = sorted((temp / "tilesets").glob("*.tsj")) if (temp / "tilesets").is_dir() else []
        if len(found) != 1:
            raise MapError(f"A tileset's .zip holds one tileset (tilesets/<name>.tsj); this one has {len(found)}.")
        return bring_tileset(temp, found[0], root)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
