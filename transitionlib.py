"""(19c) A world's transitions as files: what Create > Transitions and the transition maker
work with (transitions.py reads and plays them).

    places()                                  your worlds, then the built-in ones (read-only)
    list_transitions(place)                   the world's own, then the game's (Entry.builtin)
    new_transition(place)                     a simple fade to start from, with a free name
    clean(data)                               the JSON to save: in order, tidy, defaults left out
    check_name(name, place, editing) / free_name(name, place) / slug(name)
    save_transition(place, id, data, old_id)  transitions/<id>.json
    duplicate(place, entry)                   Copy: one of yours (the game's too), with a free name
    rename(place, entry, name) / delete(place, entry) / users(place, id)
    export_transition(place, entry)           UserData/exports/<id>.zip, with its pictures and sounds
    prepare_transition_import(path, place)    a .zip or .json, checked: .commit(keep_both)
    defaults(place) / set_default(place, moment, name)    the manifest's "transitions"
    pictures(place) / import_picture(place, path)         the world's transitions/*.png
    sounds(place)                             [(name, the world's?)] for the sound row

A world's transitions are transitions/<id>.json, with the pictures they use beside them.
One named like one of the game's (fade, deltarune_start...) is used in that world instead
of the game's. The game's own (Assets/Transitions) are listed too, read-only: Copy makes
one of yours to change. Renaming one changes the manifest's picks and the battles that use
it, so nothing is left pointing at the old name; deleting one clears the manifest's picks
(the game's are used again). Drafts of unsaved work are kept outside the world, in
UserData/drafts/transitions (worldfiles.Drafts).

An exported .zip holds the label (importer.LABEL, kind "transition"), <id>.json, and in
folders as in a world the pictures it uses (transitions/) and any of the world's own
sounds it plays (sounds/). The library shares the same .zip.
"""
import copy
import json
import os
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import importer
import transitions as trans
import worldfiles as wf
from characters import EXPORTS_DIR
from paths import ASSETS_DIR
from patternlib import Place

MAX_NAME = 30
MAX_TRANSITIONS = 200
DRAFTS = wf.Drafts("transitions", "transition")
_ID = wf.ID_SHAPE
SFX_DIR = ASSETS_DIR / "Audio" / "SFX"
SOUND_SUFFIXES = (".wav", ".ogg")
KIND_NAMES = {"shape": "Colour", "picture": "Picture", "screen": "Screen", "party": "Party", "enemies": "Enemies",
              "soul": "SOUL", "effect": "Effect"}   # (19d: effect)
SHAPE_NAMES = {"full": "Full screen", "rect": "Rectangle", "circle": "Circle", "stripes": "Stripes",
               "diamonds": "Diamonds"}
# Each layer option, saved only where it means something
OPTIONS = {"shape": ("shape", "hole", "count", "dir", "sweep"), "picture": ("picture",), "screen": (),
           "party": ("jump", "stagger"), "enemies": ("stagger",), "soul": ("to",), "effect": ("effect",)}
OPTION_DEFAULTS = {"shape": "full", "hole": False, "count": 8, "dir": "left", "sweep": 0, "jump": 0, "stagger": 0,
                   "to": "fight"}


def values_for(layer):
    """The values a layer's keys can set (in the order the maker shows them)."""
    kind = layer.get("kind")
    if kind == "shape":
        shape = layer.get("shape", "full")
        if shape == "full":
            return "alpha", "color"
        if shape == "rect":
            return "x", "y", "w", "h", "angle", "alpha", "color"
        if shape == "circle":
            return "x", "y", "w", "h", "alpha", "color"
        return "fill", "alpha", "color"
    if kind == "picture":
        return "x", "y", "scale", "angle", "alpha"
    if kind == "screen":
        return "x", "y", "scale", "angle", "pixel", "alpha"
    if kind == "effect":   # (19d)
        return "x", "y", "scale", "alpha"
    return "move", "alpha"


class TransitionImportError(Exception):
    """An import was refused. The message says why, in words a player can act on."""


@dataclass
class Entry:
    """One transition: a world's own file, or one of the game's."""
    id: str
    name: str
    path: Path
    data: dict | None = None
    problem: str = ""
    usable: bool = True
    builtin: bool = False
    replaced: bool = False        # the game's one, but the world has its own of that name
    changed: float = 0.0
    length: float = 0.0
    special: bool = False         # moves the party, enemies or SOUL (meant for battles)


def places():
    """Your worlds, then the built-in ones (read-only); each place's folder is transitions/."""
    return wf.places("transitions")


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def _entry(path, builtin):
    entry = Entry(path.stem, path.stem.replace("_", " ").capitalize(), path, builtin=builtin)
    try:
        entry.changed = path.stat().st_mtime
        if path.stat().st_size > trans.MAX_JSON_BYTES:
            raise ValueError("the file is too large")
        entry.data = json.loads(path.read_bytes())
        transition = trans.parse(entry.data, path.stem, path.parent, builtin)
    except (OSError, ValueError) as err:
        entry.problem, entry.usable, entry.data = f"Couldn't be read: {err}", False, None
        return entry
    except trans.TransitionError as err:
        entry.problem, entry.usable = str(err).replace(f"transitions/{path.stem}.json: ", ""), False
        return entry
    entry.name, entry.length, entry.special = transition.title, transition.length, transition.special
    if transition.problems:
        entry.problem = transition.problems[0].replace(f"transitions/{path.stem}.json: ", "")
    return entry


def list_transitions(place, builtins=True):
    """The world's own (sorted by name), then the game's (in the game's order)."""
    own: list = []
    if place is not None and place.folder.is_dir():
        path: Path
        for path in sorted(place.folder.glob("*.json"))[:MAX_TRANSITIONS]:
            if _ID.fullmatch(path.stem):
                own.append(_entry(path, False))
    own.sort(key=lambda e: e.name.lower())
    if not builtins:
        return own
    mine = {e.id for e in own}
    game = []
    for path in sorted(trans.BUILTIN_DIR.glob("*.json")):
        if _ID.fullmatch(path.stem):
            entry = _entry(path, True)
            entry.replaced = entry.id in mine
            game.append(entry)
    return own + game


def new_transition(place):
    """A simple fade to start from, with a free name."""
    return {"format": trans.FORMAT, "name": free_name("New transition", place), "length": 0.5, "swap": 0.25,
            "layers": [{"kind": "shape", "shape": "full",
                        "keys": [{"at": 0, "alpha": 0, "color": "#000000"}, {"at": 0.25, "alpha": 1},
                                 {"at": 0.5, "alpha": 0}]}]}


# --- Names ---

def slug(name):
    return wf.slug(name, "transition", MAX_NAME)


def check_name(name, place, editing=None):
    """(id, error) for naming a transition in a world."""
    return wf.check_name(name, place, editing, "transition",
                         lambda p: {e.id: e.name for e in list_transitions(p, builtins=False)}, MAX_NAME)


def free_name(name, place):
    return wf.free_name(name, place, check_name, "New transition", MAX_NAME)


# --- Writing ---

def _num(value, digits=3):
    value = round(float(value), digits)
    return int(value) if value == int(value) else value


def clean(data):
    """The JSON to save: format, name, length, swap, layers (each with only the settings
    its kind uses, and its keys in time order), sounds in time order."""
    data = data if isinstance(data, dict) else {}
    out: dict = {"format": trans.FORMAT, "name": " ".join(str(data.get("name") or "Transition").split())[:MAX_NAME] or "Transition"}
    length = data.get("length")
    length = float(length) if isinstance(length, (int, float)) and not isinstance(length, bool) else 0.5
    length = max(trans.MIN_LENGTH, min(trans.MAX_LENGTH, length))
    swap = data.get("swap")
    swap = float(swap) if isinstance(swap, (int, float)) and not isinstance(swap, bool) else length / 2
    out["length"], out["swap"] = _num(length), _num(max(0.0, min(length, swap)))
    layers = []
    for raw in (data.get("layers") or [])[:trans.MAX_LAYERS]:
        if not isinstance(raw, dict) or raw.get("kind") not in trans.KINDS:
            continue
        layer = {"kind": raw["kind"]}
        for option in OPTIONS[raw["kind"]]:
            value = raw.get(option)
            if value is None or value == OPTION_DEFAULTS.get(option):
                continue
            if option == "hole" and raw.get("shape") not in ("rect", "circle"):
                continue
            if option in ("count", "dir", "sweep") and raw.get("shape") not in ("stripes", "diamonds"):
                continue
            layer[option] = _num(value) if isinstance(value, float) else value
        if raw["kind"] == "picture" and "picture" not in layer and isinstance(raw.get("picture"), str):
            layer["picture"] = raw["picture"]
        keys = []
        for key in raw.get("keys") or []:
            if not isinstance(key, dict) or not isinstance(key.get("at"), (int, float)) or isinstance(key.get("at"), bool):
                continue
            clean_key = {"at": _num(max(0.0, min(length, float(key["at"]))))}
            ease = key.get("ease", "linear")
            if ease in trans.tween.CURVES and ease != "linear":
                clean_key["ease"] = ease
                if ease == "steps" and isinstance(key.get("steps"), int) and key["steps"] != trans.tween.STEPS:
                    clean_key["steps"] = key["steps"]
            for name in trans.PROPS:
                if name in key and key[name] is not None:
                    value = key[name]
                    clean_key[name] = value if name == "color" else _num(value) if isinstance(value, (int, float)) else value
            keys.append(clean_key)
        keys.sort(key=lambda k: k["at"])
        layer["keys"] = keys[:trans.MAX_KEYS]
        layers.append(layer)
    out["layers"] = layers
    heard = []
    for raw in (data.get("sounds") or [])[:trans.MAX_SOUNDS]:
        if isinstance(raw, dict) and isinstance(raw.get("sound"), str) and isinstance(raw.get("at"), (int, float)):
            heard.append({"at": _num(max(0.0, min(length, float(raw["at"])))), "sound": raw["sound"]})
    heard.sort(key=lambda s: s["at"])
    if heard:
        out["sounds"] = heard
    return out


def save_transition(place: Any, transition_id, data, old_id=None):
    """Write transitions/<id>.json in a world (replacing it), and after a rename remove the
    old file and move the world's references along. Returns the path; raises OSError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.folder.mkdir(parents=True, exist_ok=True)
    target = place.folder / f"{transition_id}.json"
    wf.write_json(target, clean(data))
    if old_id and old_id != transition_id:
        old = place.folder / f"{old_id}.json"
        if old.is_file():
            old.unlink()
        drop_draft(place, old_id)
        _move_refs(place, old_id, transition_id)
    drop_draft(place, transition_id)
    return target


def writable_places():
    return [p for p in places() if not p.read_only]


def duplicate(place, entry, target: Any = None):
    """Copy: one of yours with a free name. From the game's own or one of your worlds: into
    that world (a built-in world's goes to `target`, or your first world), with the pictures
    and sounds it uses. Returns (place it went to, new id, note). Raises ValueError when
    there's nowhere to put it."""
    if place.read_only or entry.data is None:
        target = target or next(iter(writable_places()), None)
        if not target:
            raise ValueError("Built-in worlds can't be changed, and you have no world of your own to copy it into. "
                             "Import one in Worlds first.")
    else:
        target = place
    data = clean(entry.data)
    data["name"] = free_name(f"{entry.name} copy", target)
    if target is place and not entry.builtin:
        transition_id = check_name(data["name"], target)[0]
        save_transition(target, transition_id, data)
        return target, transition_id, ""
    pending = _pending(target, data, bundle(place if not entry.builtin else None, entry), [])
    pending.data["name"] = data["name"]
    transition_id = pending.commit(keep_both=True)
    moved = " with its pictures and sounds" if pending.files else ""
    into: Any = target
    where = "" if into is place else f" into {into.name}"
    return target, transition_id, f"Copied{where}{moved}."


def rename(place, entry, name):
    """A new name (and file name); the manifest's picks and the battles that use it follow.
    Returns the new id; raises ValueError with the reason."""
    if entry.builtin:
        raise ValueError("The game's transitions can't be renamed. Copy makes one of yours.")
    transition_id, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = " ".join(name.split())
    save_transition(place, transition_id, data, old_id=entry.id)
    return transition_id


def delete(place, entry):
    """Delete a world's own (its pictures stay: others may use them). The manifest's picks
    of it are cleared, so the game's are used again."""
    if entry.builtin:
        raise OSError("the game's transitions can't be deleted")
    entry.path.unlink(missing_ok=True)
    drop_draft(place, entry.id)
    if not (place.folder / f"{entry.id}.json").exists():
        for moment, name in defaults(place).items():
            if name == entry.id:
                set_default(place, moment, None)


def users(place, transition_id):
    """What in its world uses it, in words: the manifest's picks and the battles."""
    out: list = []
    for moment, name in defaults(place).items():
        if name == transition_id:
            out.append(f"The world uses it for {trans.MOMENT_NAMES[moment].lower()} (manifest.json).")
    path: Path
    for path in sorted((place.world_root / "battles").glob("*.json")):
        data = wf.read_json(path)
        if isinstance(data, dict):
            which = [w for w in ("start_transition", "end_transition") if data.get(w) == transition_id]
            if which:
                how = " and ends" if len(which) == 2 else ""
                verb = "starts" if which[0] == "start_transition" else "ends"
                out.append(f"The battle {data.get('name') or path.stem} {verb}{how} with it (battles/{path.name}).")
    return out


def _move_refs(place, old_id, new_id):
    """After a rename: the manifest's picks and the battles that named it, now by its new name."""
    for moment, name in defaults(place).items():
        if name == old_id:
            set_default(place, moment, new_id)
    for path in sorted((place.world_root / "battles").glob("*.json")):
        data = wf.read_json(path)
        if isinstance(data, dict) and old_id in (data.get("start_transition"), data.get("end_transition")):
            for which in ("start_transition", "end_transition"):
                if data.get(which) == old_id:
                    data[which] = new_id
            wf.write_json(path, data)


# --- The manifest's picks ---

def defaults(place):
    """{moment: name} as the world's manifest.json picks them (moments it doesn't pick: left out)."""
    data = wf.read_json(place.world_root / "manifest.json") if place is not None else None
    picks = data.get("transitions") if isinstance(data, dict) else None
    if not isinstance(picks, dict):
        return {}
    return {m: n for m, n in picks.items() if m in trans.MOMENTS and isinstance(n, str) and _ID.fullmatch(n)}


def chosen(place, moment):
    """The name used for a moment in this world (its pick, else the game's default)."""
    return defaults(place).get(moment) or trans.DEFAULTS[moment]


def set_default(place, moment, name):
    """Pick a transition for a moment in the world's manifest.json (None, or the game's
    default: the pick is removed). Raises OSError, ValueError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    if moment not in trans.MOMENTS:
        raise ValueError(f"no moment called {moment}")
    path = place.world_root / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    picks = data.get("transitions") if isinstance(data.get("transitions"), dict) else {}
    if name is None or name == trans.DEFAULTS[moment]:
        picks.pop(moment, None)
    else:
        picks[moment] = name
    if picks:
        data["transitions"] = picks
    else:
        data.pop("transitions", None)
    wf.write_json(path, data)


# --- Pictures and sounds ---

def pictures(place):
    """The world's transition pictures (transitions/*.png), by file name."""
    folder: Any = place.folder if place is not None else None
    if folder is None or not folder.is_dir():
        return []
    return sorted(p.name for p in folder.glob("*.png") if _ID.fullmatch(p.stem))


def picture_name(place, source):
    """(the name a PNG would come in as, whether one of that name is there already)."""
    stem = wf.slug(Path(source).stem, "picture", 60)
    return f"{stem}.png", (place.folder / f"{stem}.png").exists()


def import_picture(place, source, name=None):
    """Copy a PNG into the world's transitions/ (replacing one of the same name). Returns its
    file name; raises ValueError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        raise ValueError("Built-in worlds can't be changed.")
    if source.suffix.lower() != ".png":
        raise ValueError("A transition's picture is a .png.")
    try:
        blob = source.read_bytes()
    except OSError as err:
        raise ValueError(f"Couldn't read it ({err}).") from None
    if len(blob) > trans.MAX_PICTURE_BYTES:
        raise ValueError(f"That picture is too large (over {trans.MAX_PICTURE_BYTES >> 20} MB).")
    if not blob.startswith(b"\x89PNG\r\n\x1a\n") or blob[12:16] != b"IHDR":
        raise ValueError("That file isn't a PNG picture.")
    w, h = struct.unpack(">II", blob[16:24])
    if not (1 <= w <= trans.MAX_PICTURE_SIDE and 1 <= h <= trans.MAX_PICTURE_SIDE):
        raise ValueError(f"That picture is {w}x{h}: up to {trans.MAX_PICTURE_SIDE} pixels a side.")
    if len(pictures(place)) >= trans.MAX_PICTURES * 4 and not (place.folder / (name or "")).exists():
        raise ValueError("This world has plenty of transition pictures already.")
    name = name or picture_name(place, source)[0]
    place.folder.mkdir(parents=True, exist_ok=True)
    temp = place.folder / (name + ".tmp")
    temp.write_bytes(blob)
    os.replace(temp, place.folder / name)
    return name


def sounds(place):
    """[(name, the world's?)]: what the sound row can play, the world's own first."""
    root: Any = place.world_root if place is not None else None
    return wf.audio_names(root / "sounds" if root else Path("/nonexistent"), SFX_DIR, SOUND_SUFFIXES)


# --- Export and import ---

def bundle(place, entry):
    """{path in the .zip: bytes}: the pictures it uses and the world's own sounds it plays
    (the game's sounds are everywhere already). place None: one of the game's."""
    files = {}
    data = entry.data or {}
    folder = entry.path.parent
    for layer in data.get("layers") or []:
        picture = layer.get("picture") if isinstance(layer, dict) else None
        if isinstance(picture, str) and (folder / picture).is_file() and _ID.fullmatch(Path(picture).stem):
            files[f"transitions/{picture}"] = (folder / picture).read_bytes()
    if place is not None:
        for raw in data.get("sounds") or []:
            name = raw.get("sound") if isinstance(raw, dict) else None
            if isinstance(name, str) and _ID.fullmatch(name):
                for suffix in SOUND_SUFFIXES:
                    path = place.world_root / "sounds" / f"{name}{suffix}"
                    if path.is_file():
                        files[f"sounds/{name}{suffix}"] = path.read_bytes()
                        break
    return files


def export_bytes(place, entry):
    """The .zip as bytes (Export, and the library)."""
    import io
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("transition"))
        archive.writestr(f"{entry.id}.json", json.dumps(clean(entry.data), indent=4) + "\n")
        for name, blob in sorted(bundle(None if entry.builtin else place, entry).items()):
            archive.writestr(name, blob)
    return out.getvalue()


def export_transition(place, entry, folder=EXPORTS_DIR):
    """UserData/exports/<id>.zip. Returns the path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{entry.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(export_bytes(place, entry))
    os.replace(temp, target)
    return target


@dataclass
class PendingTransition:
    """A transition that has been checked, waiting for commit() (or nothing, to cancel)."""
    place: Place
    id: str
    data: dict
    files: dict = field(default_factory=dict)      # path in the world -> bytes (new or changed only)
    renamed: dict = field(default_factory=dict)
    existing: Entry | None = None
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.data.get("name") or self.id

    def commit(self, keep_both=False):
        data = copy.deepcopy(self.data)
        transition_id = self.id
        if keep_both or (self.existing is None and check_name(self.name, self.place)[1]):
            data["name"] = free_name(self.name, self.place)
            transition_id = check_name(data["name"], self.place)[0]
        root = self.place.world_root
        for rel, blob in self.files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        save_transition(self.place, transition_id, data)
        return transition_id


def prepare_transition_import(source, place):
    """Check a transition's .zip (or .json) for importing into a world of yours. Returns a
    PendingTransition; raises TransitionImportError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        raise TransitionImportError("Built-in worlds can't be changed: pick one of your worlds first.")
    suffix = source.suffix.lower()
    if source.is_dir() or suffix not in (".json", ".zip"):
        raise TransitionImportError("Transitions are imported from a .zip file (or a .json).")
    files = {}
    if suffix == ".json":
        try:
            if source.stat().st_size > trans.MAX_JSON_BYTES:
                raise TransitionImportError("That file is too large for a transition.")
            raw = source.read_bytes()
        except OSError as err:
            raise TransitionImportError(f"Couldn't read it ({err}).") from None
    else:
        _stem, raw, files = wf.read_zip(source, TransitionImportError, "transition", folders=("transitions", "sounds"))
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise TransitionImportError(f"It isn't a transition (the JSON is broken: {err}).") from None
    if not isinstance(data, dict) or not isinstance(data.get("layers"), list):
        raise TransitionImportError("It isn't a transition (no \"layers\" in it).")
    try:
        trans.parse(data, "import")
    except trans.TransitionError as err:
        raise TransitionImportError(str(err).replace("transitions/import.json: ", "It can't be used: ")) from None
    return _pending(place, data, files, [])


def _pending(place: Any, data: Any, files, notes):
    data = clean(data)
    keep, renamed, fitted = wf.fit_files(place, files)
    notes += fitted
    layer: Any
    for layer in data["layers"]:
        picture = layer.get("picture")
        if isinstance(picture, str) and ("transitions", Path(picture).stem) in renamed:
            layer["picture"] = renamed[("transitions", Path(picture).stem)] + ".png"
    sound: Any
    for sound in data.get("sounds") or []:
        if ("sounds", sound["sound"]) in renamed:
            sound["sound"] = renamed[("sounds", sound["sound"])]
    missing = [layer["picture"] for layer in data["layers"] if layer["kind"] == "picture"
               and not (place.folder / layer.get("picture", "")).is_file()
               and f"transitions/{layer.get('picture')}" not in keep]
    if missing:
        notes.append(f"{place.name} has no {', '.join(missing)} in transitions/: those layers won't show.")
    transition_id, error = check_name(data["name"], place)
    existing: Any = None
    if error:
        transition_id = slug(data["name"])
        existing = next((e for e in list_transitions(place, builtins=False) if e.id == transition_id), None)
    return PendingTransition(place, transition_id, data, keep, renamed, existing, notes)


# --- Drafts (outside the world's folder) ---

def save_draft(place, transition_id, data):
    DRAFTS.save(place, transition_id, data)


def load_draft(place, transition_id):
    return DRAFTS.load(place, transition_id)


def drop_draft(place, transition_id):
    DRAFTS.drop(place, transition_id)
