"""(18c) The game's side of what goes in the library: your own things of each kind, made
into the .zip that's shared (the same as Export makes), a small preview picture, and
where things you got came from (UserData/library.json), so an unchanged copy isn't shared
again as someone else's and a changed one says whose it's based on.

    for thing in things("look"): thing.name, thing.ref     # your looks (not built-in ones)
    blob = export_bytes(thing)                             # the .zip, as bytes
    png = preview(thing)                                   # a small picture (bytes) or None
    origin(thing)                                          # where it came from, or None
    remember(kind, ref, item, server)                      # just got it from the library
    got_version(item, server)                              # the version of it you got, or None

A thing's ref: a look's .json path; a tileset (world key, tileset key); a stamp's folder;
a room (world key, room id); a voice's file; a portrait set's folder; a pattern or (19c) a
transition (place key, id); (19f.2) a SOUL's id; (19g.2) a pack of vessel parts' folder; (20c) a
companion (place key, id).
"""
import io
import json
import re
import shutil
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pygame

import library
from importer import LABEL, label
from paths import USER_DIR, USER_SPRITES_DIR, USER_VOICES_DIR

ORIGINS = USER_DIR / "library.json"
DOWNLOADS = USER_DIR / "library" / "downloads"
PREVIEW_W, PREVIEW_H = 128, 96
VOICE_SUFFIXES = (".wav", ".ogg")
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{n}{i}" for n in ("COM", "LPT") for i in range(1, 10)}   # (Windows)


@dataclass
class Thing:
    kind: str
    ref: Any
    name: str
    where: Any = ""          # the world it's in, for tilesets and rooms

    @property
    def key(self):
        ref = self.ref
        if isinstance(ref, tuple):
            ref = "/".join(str(r) for r in ref)
        elif isinstance(ref, Path):
            ref = ref.stem if self.kind in ("look", "voice") else ref.name
        return f"{self.kind}:{ref}"

    @property
    def label(self):
        return f"{self.name} ({self.where})" if self.where else self.name


def _your_worlds():
    from placelib import places
    return [p for p in places() if p.is_world and not p.read_only]


def things(kind):
    """Your own things of a kind (built-in ones can't be shared)."""
    out: list = []
    if kind == "look":
        looks: Any = sorted(USER_SPRITES_DIR.glob("*.json")) if USER_SPRITES_DIR.is_dir() else []
        for path in looks:
            try:
                name = json.loads(path.read_bytes()).get("name") or path.stem
            except (OSError, ValueError, AttributeError):
                continue
            out.append(Thing("look", path, str(name)[:40]))
    elif kind == "voice":
        voices: Any = sorted(USER_VOICES_DIR.iterdir()) if USER_VOICES_DIR.is_dir() else []
        for path in voices:
            if path.suffix.lower() in VOICE_SUFFIXES:
                out.append(Thing("voice", path, path.stem))
    elif kind == "portraits":
        import portraitsets
        out: list = [Thing("portraits", one.folder, one.name) for one in portraitsets.list_sets() if one.faces]
    elif kind == "stamp":
        import stamplib
        out = [Thing("stamp", stamp.folder, stamp.name) for stamp in stamplib.list_stamps()[0]]
    elif kind == "tileset":
        import maplib
        for place in _your_worlds():
            for key, ts in maplib.map_tilesets(place.world_root)[0]:
                if not maplib.is_solid_tileset(key, ts):
                    out.append(Thing("tileset", (place.key, key), ts.name or key, place.name))
    elif kind == "room":
        for place in _your_worlds():
            folder = place.world_root / "rooms"
            rooms: Any = sorted(folder.glob("*.tmj")) if folder.is_dir() else []
            for path in rooms:
                out.append(Thing("room", (place.key, path.stem), path.stem, place.name))
    elif kind == "pattern":   # (19a) yours, and your worlds'
        import patternlib
        for place in patternlib.places():
            if place.read_only:
                continue
            for entry in patternlib.list_patterns(place):
                if entry.usable:
                    out.append(Thing("pattern", (place.key, entry.id), entry.name or entry.id,
                                     place.name if place.is_world else None))
    elif kind == "soul":   # (19f.2) ones that do something, and that can be used
        import builtabilities
        import soullib
        out = [Thing("soul", one.id, one.name) for one in soullib.list_souls()
               if not one.problem and 0 < builtabilities.cost(one.ability)]
    elif kind == "parts":   # (19g.2) packs of vessel parts with something in them
        import vesselpacks
        out = [Thing("parts", one.folder, one.name) for one in vesselpacks.list_packs() if one.usable]
    elif kind == "transition":   # (19c) your worlds' own (the game's are everyone's already)
        import transitionlib
        for place in transitionlib.writable_places():
            for entry in transitionlib.list_transitions(place, builtins=False):
                if entry.usable:
                    out.append(Thing("transition", (place.key, entry.id), entry.name or entry.id, place.name))
    elif kind == "companion":   # (20c) yours, and your worlds'
        import companionlib
        for place in companionlib.writable_places():
            for entry in companionlib.list_companions(place):
                if entry.usable:
                    out.append(Thing("companion", (place.key, entry.id), entry.name, None if companionlib.is_yours(place) else place.name))
    return sorted(out, key=lambda t: t.label.lower())


def _place(key):
    from placelib import find_place
    place = find_place(key)
    if place is None:
        raise library.LibraryError("That world isn't there any more.")
    return place


def _pattern(ref):
    """(place, entry) of one of your patterns."""
    import patternlib
    place = patternlib.find_place(ref[0])
    entry = next((e for e in patternlib.list_patterns(place) if e.id == ref[1]), None) if place else None
    if entry is None:
        raise library.LibraryError("That pattern isn't there any more.")
    return place, entry


def _transition(ref) -> Any:
    """(19c) (place, entry) of one of your worlds' transitions."""
    import transitionlib
    place = transitionlib.find_place(ref[0])
    entry: Any = next((e for e in transitionlib.list_transitions(place, builtins=False) if e.id == ref[1]), None) \
        if place else None
    if entry is None or entry.data is None:
        raise library.LibraryError("That transition isn't there any more.")
    return place, entry


def _companion(ref) -> Any:
    """(20c) (place, entry) of one of your companions, or of your worlds'."""
    import companionlib
    place: Any = next((p for p in companionlib.places() if p.key == ref[0]), None)
    entry: Any = next((e for e in companionlib.list_companions(place) if e.id == ref[1]), None) if place is not None else None
    if entry is None or entry.data is None:
        raise library.LibraryError("That companion isn't there any more.")
    return place, entry


def export_bytes(thing):
    """The thing as the .zip that's shared (what Export makes). Raises LibraryError."""
    kind, ref = thing.kind, thing.ref
    temp = Path(tempfile.mkdtemp(prefix="lr-share-"))
    try:
        if kind == "look":
            from lookshare import LookShareError, export_look
            try:
                path = export_look(Path(ref), folder=temp)
            except LookShareError as err:
                raise library.LibraryError(str(err)) from None
        elif kind == "tileset":
            import maplib
            place = _place(ref[0])
            path = maplib.export_tileset((place.world_root, place.world_root / ref[1], None), folder=temp)
        elif kind == "room":
            import maplib
            path = maplib.export_room(_place(ref[0]), ref[1], folder=temp)
        elif kind == "stamp":
            import stamplib
            path = stamplib.export_stamp(stamplib.load_stamp(Path(ref)), folder=temp)
        elif kind == "voice":
            path = temp / "voice.zip"
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(LABEL, label("voice"))
                archive.writestr(Path(ref).name, Path(ref).read_bytes())
        elif kind == "portraits":
            import portraitsets
            return portraitsets.export_bytes(portraitsets.load_set(Path(ref)))
        elif kind == "pattern":   # (19a) its .json, and in a world the bullet pictures it uses
            import patternlib
            place, entry = _pattern(ref)
            made = patternlib.export_pattern(place, entry, folder=temp)
            if made.suffix.lower() == ".zip":
                return made.read_bytes()
            path = temp / "pattern.zip"
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(LABEL, label("pattern"))
                archive.writestr(made.name, made.read_bytes())
        elif kind == "soul":   # (19f.2)
            import soullib
            try:
                return soullib.export_bytes(soullib.load_soul(ref))
            except soullib.SoulError as err:
                raise library.LibraryError(str(err)) from None
        elif kind == "parts":   # (19g.2)
            import vesselpacks
            try:
                return vesselpacks.export_bytes(vesselpacks.load_pack(Path(ref).name))
            except vesselpacks.PackError as err:
                raise library.LibraryError(str(err)) from None
        elif kind == "companion":   # (20c) its .json, look, faces and voices
            import companionlib
            return companionlib.export_bytes(*_companion(ref))
        elif kind == "transition":   # (19c) its .json, the pictures it uses and the world's sounds it plays
            import transitionlib
            return transitionlib.export_bytes(*_transition(ref))
        else:
            raise library.LibraryError("The library doesn't take that kind of thing.")
        return Path(path).read_bytes()
    except OSError as err:
        raise library.LibraryError(f"Couldn't make it ready to share ({err}).") from None
    except Exception as err:   # (MapError and the like from the exporters)
        if isinstance(err, library.LibraryError):
            raise
        raise library.LibraryError(str(err)) from None
    finally:
        shutil.rmtree(temp, ignore_errors=True)


# --- Previews ---

def _png_bytes(surface):
    out = io.BytesIO()
    pygame.image.save(surface, out, "preview.png")
    return out.getvalue()


def _fit(surface, w=PREVIEW_W, h=PREVIEW_H):
    sw, sh = surface.get_size()
    scale = min(w / sw, h / sh)
    scale = int(scale) if scale >= 1 else scale
    size = (max(1, int(sw * scale)), max(1, int(sh * scale)))
    return pygame.transform.scale(surface, size)


def preview(thing):
    """A small picture of the thing (PNG bytes, under 16 KB), or None."""
    # noinspection PyBroadException
    try:
        surface = _preview_surface(thing)
    except Exception:   # (a preview is never worth stopping a share for)
        return None
    if surface is None:
        return None
    data = _png_bytes(_fit(surface))
    while len(data) > library.MAX_PREVIEW and surface.get_width() > 8:
        surface = pygame.transform.scale(surface, (surface.get_width() // 2, max(1, surface.get_height() // 2)))
        data = _png_bytes(surface)
    return data if len(data) <= library.MAX_PREVIEW else None


def _pattern_picture(place, entry):
    """(19a) A pattern halfway through, at strength 1: its box, bullets, platforms, the SOUL."""
    import souldraw
    from bullets import Wave
    from patterns import parse_pattern
    pattern = parse_pattern(entry.id, entry.data, [], "pattern", place.images if place.is_world else None)
    if pattern is None:
        return None
    width, height = pattern.box
    wave = Wave([(pattern, 1.0, None)], seed=1, center=(width // 2 + 4, height // 2 + 4))
    wave.ghost = True
    wave.run_to(pattern.duration / 2)
    surface = pygame.Surface((width + 8, height + 8))
    surface.fill((255, 255, 255))
    surface.fill((0, 0, 0), (4, 4, width, height))
    souldraw.draw_under(surface, wave)
    for b in wave.bullets:
        if 4 - b.r <= b.x <= width + 4 + b.r and 4 - b.r <= b.y <= height + 4 + b.r:
            souldraw.draw_bullet(surface, b)
    souldraw.draw_over(surface, wave)
    return surface


def transition_picture(transition, size=(320, 180)):
    """(19c) A transition partway (just before its swap), over two plain screens."""
    from transitions import Run, Stage
    t = max(0.0, transition.swap - min(0.05, transition.swap / 4))
    if transition.swap <= 0:
        t = min(transition.length, transition.length * 0.4)
    full = pygame.Surface((1280, 720))
    full.fill((40, 44, 90) if t < transition.swap else (40, 90, 60))
    for i in range(0, 1280, 160):   # (stripes, so sliding and spinning show)
        full.fill((60, 66, 120) if t < transition.swap else (60, 120, 84), (i, 0, 80, 720))
    run = Run(transition, Stage(), size=(1280, 720))
    run.old = full.copy()
    run.swapped, run.time = True, t
    run.draw(full)
    return pygame.transform.scale(full, size)


def soul_words(thing):
    """(19f.2) What a SOUL's ability costs and does: what sharing one says about it, until you do."""
    import builtabilities
    import soullib
    try:
        ability = soullib.load_soul(thing.ref).ability
    except (soullib.SoulError, OSError):
        return ""
    return f"{builtabilities.cost(ability)}% TP. {builtabilities.facts(ability)}"


def made_by(thing):
    """(19g.2) Whose work something says it is, when it isn't yours: a pack of someone else's vessel parts, or a
    look made with them ("" when it doesn't say)."""
    # noinspection PyBroadException
    try:
        if thing.kind == "parts":
            import vesselpacks
            one = vesselpacks.load_pack(Path(thing.ref).name)
            return one.credit if one.theirs else ""
        if thing.kind == "look":
            names = json.loads(Path(thing.ref).read_bytes()).get("parts_by")
            return ", ".join(str(n) for n in names if isinstance(n, str))[:library.MAX_MADE_BY] if isinstance(names, list) else ""
    except Exception:   # (it only fills in a box you can change)
        pass
    return ""


def _parts_picture(one):
    """(19g.2) A pack: up to four of its parts, worn."""
    import vesselpacks
    import vessels
    parts = vesselpacks.beside(one)
    shown = [(c, f"{one.id}/{p['id']}") for c in ("hair", "top", "extra", "bottom", "tail") for p in one.of(c)]
    shown = [("race", f"{one.id}/{r['id']}") for r in one.races] + shown
    if one.kind == "set":
        shown = shown or [("race", parts.start["race"])]
    picks = shown[:4]
    strip = pygame.Surface((26 * len(picks) + 4, 48), pygame.SRCALPHA)
    for i, (category, part_id) in enumerate(picks):
        vessel = {"set": parts.id, "race": parts.start["race"], "outfits": [{**parts.start, "colors": {}}]}
        outfit: Any = vessel["outfits"][0]
        if category == "race":
            vessel["race"], outfit["colors"] = part_id, dict(vessels.tones(parts, part_id)[0])
            outfit["tail"], outfit["hair"] = parts.race(part_id).get("tail"), None
        elif category == "extra":
            outfit["extras"] = [part_id]
        else:
            outfit[category] = part_id
        if category != "race":
            outfit["colors"] = dict(parts.parts[category][part_id].start)
        vessel = vessels.clean(vessel, parts)
        strip.blit(parts.frame(vessel["race"], vessel["outfits"][0], parts.row("idle", "left" if category == "tail" else "down")),
                   (i * 26 - 5, -6))
    return strip


def _heart(colour, cell=12):
    """(19f.2) A SOUL's picture: its heart, in its colour."""
    from textbox import HEART
    import soulstates
    surface = pygame.Surface((cell * 7, cell * 7), pygame.SRCALPHA)
    for row, pattern in enumerate(HEART):
        for col, dot in enumerate(pattern):
            if dot == "X":
                surface.fill(soulstates.rgb(colour), ((col + 1) * cell, (row + 1) * cell, cell, cell))
    return surface


def _companion_look(ref):
    """(20c) The file of a companion's look."""
    import companionlib
    place, entry = _companion(ref)
    return companionlib.look_file(place.world_root, entry.data["sprite"])


def _preview_surface(thing):
    kind, ref = thing.kind, thing.ref
    if kind == "soul":   # (19f.2)
        import soullib
        return _heart(soullib.load_soul(ref).colour)
    if kind == "parts":   # (19g.2)
        import vesselpacks
        return _parts_picture(vesselpacks.load_pack(Path(ref).name))
    if kind == "transition":   # (19c)
        import transitions
        place, entry = _transition(ref)
        return transition_picture(transitions.parse(entry.data, entry.id, entry.path.parent))
    if kind == "pattern":   # (19a)
        return _pattern_picture(*_pattern(ref))
    if kind == "look" or kind == "companion":
        import sprites
        path = Path(ref) if kind == "look" else _companion_look(ref)
        if path.suffix == ".png":
            return pygame.image.load(str(path))
        sheet, _problems = sprites.load_sheet(path)
        name = "idle" if sheet.has("idle") else "walk"
        frame = sheet.frame(name, "down", 0)
        return getattr(frame, "image", frame)   # (a Frame: its picture)
    if kind == "tileset":
        import tiled
        place = _place(ref[0])
        ts = tiled.load_tileset(place.world_root / ref[1], place.world_root)
        picture = pygame.image.load(str(ts.image))
        return picture.subsurface((0, 0, min(picture.get_width(), ts.tile_w * 8),
                                   min(picture.get_height(), ts.tile_h * 4))).copy()
    if kind == "portraits":
        import portraitsets
        one = portraitsets.load_set(Path(ref))
        faces = [pygame.image.load(str(one.folder / f"{f}.png")) for f in one.faces[:4]]
        size = 48
        strip = pygame.Surface((size * len(faces), size), pygame.SRCALPHA)
        for i, face in enumerate(faces):
            fitted = _fit(face, size, size)
            strip.blit(fitted, (i * size + (size - fitted.get_width()) // 2, (size - fitted.get_height()) // 2))
        return strip
    return None


# --- Where things came from ---

def _origins():
    try:
        data = json.loads(ORIGINS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data):
    ORIGINS.parent.mkdir(parents=True, exist_ok=True)
    temp = ORIGINS.with_name(ORIGINS.name + ".tmp")
    temp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    temp.replace(ORIGINS)


def remember(thing, item, server):
    """Just got `item` from the library as `thing`: where it came from, and what it was then."""
    data = _origins()
    try:
        made = library.content_hash(export_bytes(thing))
    except library.LibraryError:
        made = None
    data[thing.key] = {"server": server, "id": item["id"], "name": item["name"], "version": item.get("version", 1),
                       "author": item["author"]["name"], "code": item["author"]["code"], "hash": made,
                       "made_by": item.get("made_by") or "",   # (19f.3: whose work it is: kept with every copy)
                       "at": round(time.time())}
    data.setdefault("got", {})
    data["got"][f"{server}|{item['id']}"] = item.get("version", 1)
    _save(data)


def copy_origin(kind, old, new):
    """(19f.2) A copy of something from the library: it came from there too."""
    data = _origins()
    found = data.get(Thing(kind, old, "").key)
    if isinstance(found, dict):
        data[Thing(kind, new, "").key] = dict(found)
        _save(data)


def origin(thing):
    found = _origins().get(thing.key)
    return found if isinstance(found, dict) else None


def got_version(item, server):
    """The version of this item you got from this server, or None."""
    got = _origins().get("got")
    return got.get(f"{server}|{item['id']}") if isinstance(got, dict) else None


def newer_game(made_with):
    """Was it made with a newer version of the game than this one?"""
    import versions
    return versions.compare(made_with, versions.VERSION) == 1 if made_with else False


def safe_stem(text, default="voice"):
    """A file name (without its ending) that works everywhere: letters, digits, - and _."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", str(text)).strip("_")[:40] or default
    return "_" + stem if stem.upper() in _RESERVED else stem


def install_voice(path):
    """A voice's .zip (from the library or Export) into your voices (Keep both: name_2).
    Returns its file."""
    with zipfile.ZipFile(path) as archive:
        member = next((n for n in archive.namelist() if n.lower().endswith(VOICE_SUFFIXES) and "/" not in n), None)
        if member is None:
            raise library.LibraryError("There's no voice (.wav or .ogg) in that.")
        data = archive.read(member)
    stem, suffix = Path(member).stem, Path(member).suffix.lower()
    stem = safe_stem(stem)
    USER_VOICES_DIR.mkdir(parents=True, exist_ok=True)
    final, n = stem, 2
    while any((USER_VOICES_DIR / f"{final}{s}").exists() for s in VOICE_SUFFIXES):
        final, n = f"{stem}_{n}", n + 1
    target = USER_VOICES_DIR / f"{final}{suffix}"
    target.write_bytes(data)
    return target


def thing_for(kind, ref):
    return Thing(kind, ref, "")
