"""Reads maps made in the Tiled editor (https://www.mapeditor.org), saved as JSON.

    tiled_map = load_map(world_root / "rooms" / "hall.tmj", world_root)
    tiled_map = map_from_data(data, path, world_root)    (18a) a map already read (unsaved)
    tileset = load_tileset(world_root / "tilesets" / "a.tsj", world_root)

Supports orthogonal, fixed-size maps (.tmj) with tilesets embedded or saved as
.tsj files, tile layers (CSV, or base64 plain/zlib/gzip), object layers, group
layers, flipped tiles and custom properties.

Maps can come from other players, so this file is strict: every path must stay
inside the world's folder, sizes are capped, and anything malformed raises a
TiledError naming the file and the problem instead of crashing the game.
This module only reads data; nothing here touches pygame.
"""
import base64
import json
import math
import zlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

# Limits for files we didn't make ourselves
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_MAP_TILES = 512 * 512           # width * height of one map
MAX_TILE_SIZE = 256                 # pixels, per side
MAX_TILESETS = 64

# The top bits of a tile ID say how the tile is flipped
FLIP_H = 0x80000000
FLIP_V = 0x40000000
FLIP_D = 0x20000000                 # diagonal: swap x and y (with H/V, makes rotations)
ROTATE_HEX = 0x10000000             # hexagonal maps only; ignored
GID_MASK = 0x0FFFFFFF


class TiledError(Exception):
    """A map or tileset can't be used. The message says which file and why."""


@dataclass
class Tileset:
    firstgid: int
    name: str
    tile_w: int
    tile_h: int
    columns: int
    tilecount: int
    margin: int
    spacing: int
    image: Path                     # checked to be inside the world folder
    tile_properties: dict = field(default_factory=dict)  # local tile id -> {name: value}

    def source_rect(self, local_id):
        """Where tile `local_id` sits in the tileset image, as (x, y, w, h)."""
        col, row = local_id % self.columns, local_id // self.columns
        return (self.margin + col * (self.tile_w + self.spacing),
                self.margin + row * (self.tile_h + self.spacing),
                self.tile_w, self.tile_h)


@dataclass
class TileLayer:
    name: str
    width: int
    height: int
    gids: list                      # width*height raw tile IDs (flip bits included), 0 = empty
    visible: bool = True            # hidden layers aren't drawn, but still count for collision
    opacity: float = 1.0
    offset: tuple = (0, 0)
    properties: dict = field(default_factory=dict)


@dataclass
class MapObject:
    id: int
    name: str
    cls: str                        # the object's Class (called Type in older Tiled)
    shape: str                      # rect, point, ellipse, polygon, polyline, tile or text
    x: float
    y: float
    width: float
    height: float
    rotation: float
    properties: dict = field(default_factory=dict)
    layer: str = ""


@dataclass
class ObjectLayer:
    name: str
    objects: list
    visible: bool = True            # objects are used either way; this only mirrors Tiled
    properties: dict = field(default_factory=dict)


@dataclass
class TiledMap:
    path: Path
    width: int                      # in tiles
    height: int
    tile_w: int
    tile_h: int
    background: tuple | None = None        # (r, g, b) or None
    properties: dict = field(default_factory=dict)
    layers: list = field(default_factory=list)     # TileLayer / ObjectLayer, bottom to top
    tilesets: list = field(default_factory=list)   # sorted by firstgid

    def tileset_for(self, gid) -> Any:
        """The tileset a tile ID (flip bits removed) belongs to, or None."""
        found: Any = None
        for ts in self.tilesets:
            if ts.firstgid <= gid:
                found = ts
            else:
                break
        if found is not None and gid - found.firstgid < found.tilecount:
            return found
        return None

    def tile_properties(self, gid):
        ts = self.tileset_for(gid & GID_MASK)
        if ts is None:
            return {}
        return ts.tile_properties.get((gid & GID_MASK) - ts.firstgid, {})


def load_map(path, root):
    """Read a .tmj map. `root` is the world folder that every file must stay inside."""
    path, root = Path(path), Path(root)
    return map_from_data(load_json(path, _display(path, root)), path, root)


def map_from_data(data, path, root, tilesets=None):
    """(18a) A map from its JSON, already read (the room editor's unsaved tiles), as if it
    were the file at `path`. tilesets: {a .tsj's resolved path: its JSON} to use instead
    of the files (unsaved changes to them)."""
    path, root = Path(path), Path(root)
    name = _display(path, root)
    if not isinstance(data, dict):
        raise TiledError(f"{name}: not a Tiled file")
    if data.get("type", "map") != "map":
        raise TiledError(f"{name}: not a Tiled map (type is {data.get('type')!r})")

    if data.get("orientation", "orthogonal") != "orthogonal":
        raise TiledError(f"{name}: only orthogonal maps are supported, "
                         f"this one is {data.get('orientation')!r}")
    if data.get("infinite"):
        raise TiledError(f"{name}: infinite maps aren't supported. In Tiled, untick "
                         "Map > Map Properties > Infinite and save again.")

    width = _int(data, "width", name, 1, 100_000)
    height = _int(data, "height", name, 1, 100_000)
    if width * height > MAX_MAP_TILES:
        raise TiledError(f"{name}: {width}x{height} tiles is too big "
                         f"(limit is {MAX_MAP_TILES} tiles in total)")

    tmap = TiledMap(
        path=path, width=width, height=height,
        tile_w=_int(data, "tilewidth", name, 1, MAX_TILE_SIZE),
        tile_h=_int(data, "tileheight", name, 1, MAX_TILE_SIZE),
        background=read_color(data.get("backgroundcolor"), name),
        properties=_properties(data.get("properties"), name),
    )

    overrides = tilesets or {}
    tilesets = data.get("tilesets", [])
    if not isinstance(tilesets, list) or len(tilesets) > MAX_TILESETS:
        raise TiledError(f"{name}: 'tilesets' must be a list of at most {MAX_TILESETS}")
    for entry in tilesets:
        tmap.tilesets.append(_load_tileset(entry, path, root, name, overrides))
    tmap.tilesets.sort(key=lambda ts: ts.firstgid)

    _read_layers(data.get("layers", []), tmap, name, visible=True, opacity=1.0,
                 offset=(0, 0), inherited={}, prefix="")
    return tmap


# --- Tilesets ---

def load_tileset(path, root, data=None):
    """(18a) One tileset file (.tsj) on its own, as a Tileset whose first tile ID is 1.
    data: its JSON, already read (unsaved changes), instead of the file's."""
    path = Path(path)
    return _load_tileset({"firstgid": 1, "source": path.name}, path, Path(root), _display(path, Path(root)),
                         {path.resolve(): data} if data is not None else None)


def _load_tileset(entry, map_path, root, map_name, overrides=None):
    if not isinstance(entry, dict):
        raise TiledError(f"{map_name}: a tileset entry is not an object")
    firstgid = _int(entry, "firstgid", map_name, 1, GID_MASK)

    if "source" in entry:  # external tileset file
        ts_path = safe_path(root, map_path.parent, entry["source"], map_name)
        ts_name = _display(ts_path, root)
        if ts_path.suffix.lower() != ".tsj":
            raise TiledError(f"{ts_name}: tilesets must be saved as JSON (.tsj). In Tiled, "
                             "open the tileset and use File > Save As... > JSON tileset")
        data = (overrides or {}).get(ts_path)
        if not isinstance(data, dict):
            data = load_json(ts_path, ts_name)
        base_dir = ts_path.parent
    else:
        data, ts_name, base_dir = entry, map_name, map_path.parent

    if "image" not in data:
        raise TiledError(f"{ts_name}: tilesets made of separate images aren't supported yet; "
                         "use one image for the whole tileset")

    tile_w = _int(data, "tilewidth", ts_name, 1, MAX_TILE_SIZE)
    tile_h = _int(data, "tileheight", ts_name, 1, MAX_TILE_SIZE)
    columns = _int(data, "columns", ts_name, 1, 4096)
    tilecount = _int(data, "tilecount", ts_name, 1, 1_000_000)
    margin = _int(data, "margin", ts_name, 0, 1024, default=0)
    spacing = _int(data, "spacing", ts_name, 0, 1024, default=0)
    image = safe_path(root, base_dir, data["image"], ts_name)
    if not image.is_file():
        raise TiledError(f"{ts_name}: tileset image not found: {_display(image, root)}")

    tile_properties = {}
    for tile in data.get("tiles", []) or []:
        if not isinstance(tile, dict) or not isinstance(tile.get("id"), int):
            raise TiledError(f"{ts_name}: a tile entry has no numeric 'id'")
        props = _properties(tile.get("properties"), ts_name)
        tile_type = tile.get("type") or tile.get("class")
        if tile_type:
            props.setdefault("class", tile_type)
        if props:
            tile_properties[tile["id"]] = props

    return Tileset(firstgid=firstgid, name=str(data.get("name", "")), tile_w=tile_w,
                   tile_h=tile_h, columns=columns, tilecount=tilecount, margin=margin,
                   spacing=spacing, image=image, tile_properties=tile_properties)


# --- Layers ---

def _read_layers(layers, tmap, name, visible, opacity, offset, inherited, prefix):
    # Layers hidden with Tiled's eye icon are still read: collision and objects shouldn't
    # vanish because someone hid a layer while editing. Only drawing skips them.
    if not isinstance(layers, list):
        raise TiledError(f"{name}: 'layers' must be a list")
    for layer in layers:
        if not isinstance(layer, dict):
            raise TiledError(f"{name}: a layer is not an object")
        kind = layer.get("type")
        lname = prefix + str(layer.get("name", ""))
        lvisible = visible and bool(layer.get("visible", True))
        props = {**inherited, **_properties(layer.get("properties"), name)}
        lopacity = opacity * _float(layer, "opacity", 1.0, name)
        loffset = (offset[0] + _float(layer, "offsetx", 0, name),
                   offset[1] + _float(layer, "offsety", 0, name))

        if kind == "tilelayer":
            tmap.layers.append(TileLayer(
                name=lname, width=tmap.width, height=tmap.height,
                gids=_layer_data(layer, tmap, f"{name} layer '{lname}'"),
                visible=lvisible, opacity=lopacity, offset=loffset, properties=props))
        elif kind == "objectgroup":
            raw_objects = layer.get("objects", [])
            if not isinstance(raw_objects, list):
                raise TiledError(f"{name}: layer '{lname}' objects must be a list")
            objects = [_read_object(obj, f"{name} layer '{lname}'", lname)
                       for obj in raw_objects]
            tmap.layers.append(ObjectLayer(name=lname, objects=objects,
                                           visible=lvisible, properties=props))
        elif kind == "group":
            _read_layers(layer.get("layers", []), tmap, name, lvisible, lopacity, loffset,
                         props, prefix=lname + "/")
        elif kind == "imagelayer":
            print(f"[tiled] {name}: image layer '{lname}' skipped (not supported yet)")
        else:
            raise TiledError(f"{name}: layer '{lname}' has unknown type {kind!r}")


def _layer_data(layer, tmap, where):
    if "chunks" in layer:
        raise TiledError(f"{where}: chunked (infinite) layers aren't supported")
    if layer.get("width", tmap.width) != tmap.width or layer.get("height", tmap.height) != tmap.height:
        raise TiledError(f"{where}: layer size differs from the map size")

    data = layer.get("data")
    expected = tmap.width * tmap.height
    if layer.get("encoding", "csv") == "base64":
        if not isinstance(data, str):
            raise TiledError(f"{where}: base64 data must be a string")
        try:
            raw = base64.b64decode(data, validate=True)
            compression = layer.get("compression", "")
            if compression == "zlib":
                raw = _bounded_decompress(zlib.decompressobj(), raw, expected * 4)
            elif compression == "gzip":
                raw = _bounded_decompress(zlib.decompressobj(16 + zlib.MAX_WBITS), raw, expected * 4)
            elif compression:
                raise TiledError(f"{where}: {compression!r} compression isn't supported; "
                                 "use zlib, gzip or CSV")
        except (ValueError, zlib.error) as err:
            raise TiledError(f"{where}: tile data is damaged ({err})") from None
        if len(raw) != expected * 4:
            raise TiledError(f"{where}: has {len(raw) // 4} tiles, expected {expected}")
        gids = [int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw), 4)]
    else:
        if not isinstance(data, list):
            raise TiledError(f"{where}: tile data must be a list")
        if len(data) != expected:
            raise TiledError(f"{where}: has {len(data)} tiles, expected {expected}")
        if not all(type(g) is int and 0 <= g <= 0xFFFFFFFF for g in data):
            raise TiledError(f"{where}: tile data contains something that isn't a tile ID")
        gids = data

    for i, gid in enumerate(gids):
        bare = gid & GID_MASK
        if bare and tmap.tileset_for(bare) is None:
            raise TiledError(f"{where}: tile at column {i % tmap.width}, row {i // tmap.width} "
                             f"uses tile ID {bare}, which no tileset contains")
    return gids


def _bounded_decompress(decomp, raw, limit):
    """Decompress, refusing anything that unpacks to more than `limit` bytes."""
    out = decomp.decompress(raw, limit + 1)
    if len(out) > limit or decomp.unconsumed_tail:
        raise ValueError("unpacks to more data than the map needs")
    return out


def _read_object(obj, where, layer_name):
    if not isinstance(obj, dict):
        raise TiledError(f"{where}: an object is not a JSON object")
    if obj.get("point"):
        shape = "point"
    elif obj.get("ellipse"):
        shape = "ellipse"
    elif "polygon" in obj:
        shape = "polygon"
    elif "polyline" in obj:
        shape = "polyline"
    elif "gid" in obj:
        shape = "tile"
    elif "text" in obj:
        shape = "text"
    else:
        shape = "rect"
    try:
        x, y = float(obj.get("x", 0)), float(obj.get("y", 0))
        w, h = float(obj.get("width", 0)), float(obj.get("height", 0))
        rotation = float(obj.get("rotation", 0))
        obj_id = int(obj.get("id", 0))
    except (TypeError, ValueError):
        raise TiledError(f"{where}: object {obj.get('id')!r} has a non-numeric id, "
                         "position or size") from None
    if not all(math.isfinite(v) for v in (x, y, w, h, rotation)):
        raise TiledError(f"{where}: object {obj_id} has an impossible position or size")
    if shape == "tile":
        y -= h  # tile objects are anchored at their bottom-left corner
    return MapObject(id=obj_id, name=str(obj.get("name", "")),
                     cls=str(obj.get("type") or obj.get("class") or ""), shape=shape,
                     x=x, y=y, width=w, height=h, rotation=rotation,
                     properties=_properties(obj.get("properties"), where), layer=layer_name)


# --- Helpers ---

def _properties(raw, where):
    """Tiled's [{"name", "type", "value"}] list as a plain {name: value} dict."""
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise TiledError(f"{where}: 'properties' must be a list")
    props = {}
    for p in raw:
        if not isinstance(p, dict) or "name" not in p:
            raise TiledError(f"{where}: a custom property has no name")
        value = p.get("value")
        if p.get("type") == "color":
            value = read_color(value, where)
        props[str(p["name"])] = value
    return props


def read_color(value, where):
    """'#rrggbb' or '#aarrggbb' -> (r, g, b). Empty -> None."""
    if not value:
        return None
    text = str(value).lstrip("#")
    try:
        if len(text) == 8:
            text = text[2:]  # drop alpha
        if len(text) != 6:
            raise ValueError
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        raise TiledError(f"{where}: {value!r} is not a colour") from None


def _float(data, key, default, where):
    try:
        value = float(data.get(key, default))
    except (TypeError, ValueError):
        value = math.nan
    if not math.isfinite(value):
        raise TiledError(f"{where}: '{key}' must be a number, got {data.get(key)!r}")
    return value


def _int(data, key, where, low, high, default=None):
    value = data.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise TiledError(f"{where}: '{key}' must be a whole number from {low} to {high}, "
                         f"got {value!r}")
    return value


def load_json(path, name):
    if not path.is_file():
        raise TiledError(f"{name}: file not found")
    if path.stat().st_size > MAX_JSON_BYTES:
        raise TiledError(f"{name}: file is too large (limit {MAX_JSON_BYTES // (1024 * 1024)} MB)")
    try:
        data = json.loads(path.read_bytes())
    except ValueError as err:
        raise TiledError(f"{name}: not valid JSON ({err}). Save it from Tiled as JSON "
                         "(.tmj), not XML (.tmx)") from None
    if not isinstance(data, dict):
        raise TiledError(f"{name}: not a Tiled file")
    return data


def safe_path(root, base_dir, relative, where):
    """Resolve a path written in a map file, refusing anything outside the world folder."""
    if not isinstance(relative, str) or not relative.strip():
        raise TiledError(f"{where}: empty or invalid file path")
    if (PurePosixPath(relative).is_absolute() or PureWindowsPath(relative).anchor
            or "://" in relative):
        raise TiledError(f"{where}: file paths must be relative to the world folder, "
                         f"not absolute: {relative!r}")
    resolved = (base_dir / relative.replace("\\", "/")).resolve()
    if not resolved.is_relative_to(Path(root).resolve()):
        raise TiledError(f"{where}: {relative!r} points outside the world folder")
    return resolved


def _display(path, root):
    """A path relative to the world folder, for error messages."""
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).name
