"""(19g.2) Packs of vessel parts players made: hair, clothes, tails, extras and races for the vessel maker,
kept in UserData/vessels/<id>/ (set.json and a sheet per part), made in Create > Vessel parts and shared as
a file or through the library.

    {"format": 1, "id": "hats_3fa9c1", "name": "Hats", "credit": "Ray",
     "kind": "extra", "base": "starter",         for the body of this set, or "set": a body of its own
     "parts": {"hair": [{"id": "bun", "name": "Bun", "colors": ["#5a3a34", null, null, null]}], ...,
               "bottom": [{..., "skirt": true}],               hangs from the waist
               "extra": [{..., "layer": "head"}]},             where it goes: vesselset.EXTRA_LAYERS
     "races": [{"id": "fox", "name": "Fox", "kind": "monster", "tail": null, "tone": {"skin": ..., "fur": ..., "fur2": ...},
                "face": [colours], "ears": [colours]}],         null: it has no such drawing
     "body": [colours]}                                        a whole set's
"colors" are the ones it was drawn in, null where the drawing doesn't use that one. A sheet's name is its
category and its id (hair_bun.png); it's laid out as the starter set's are, and what isn't drawn in it the
game makes from the standing pictures (vesselrig.py).

    packs = list_packs()                          # [Pack]; .problem when it can't be used
    one = new_pack("Hats", "Ray"); save(one); delete(one); duplicate(one)
    part = add_part(one, "hair", "Bun"); put_frames(one, "hair", part, {(0, 0): canvas}); remove_part(...)
    parts = catalog(set_id)                       # that set with every pack for it, for the maker
    path = export_pack(one); blob = export_bytes(one); pending = prepare_import(path); one = pending.install()

Its id stays when it's shared, so a vessel made with it opens anywhere the pack is, and a newer version
takes the older one's place.
"""
import copy
import io
import json
import re
import secrets
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pygame

import vesselset
from importer import LABEL, label
from paths import USER_DIR
from pixellib import from_rgba, into_rgba
from vesselset import CATEGORIES, EXTRA_LAYERS, START_COLOURS, PartSet

PACKS_DIR = USER_DIR / "vessels"
EXPORTS = USER_DIR / "exports"
FORMAT = 1
MAX_PACKS, MAX_PARTS, MAX_RACES = 200, 60, 30        # (parts: in each category)
MAX_NAME, MAX_CREDIT = 40, 40
MAX_JSON = 256 * 1024
FRAME = (40, 56)                 # every pack's frames are the starter's size, its body on the same spot
KINDS = ("extra", "set")
TONE = ("skin", "fur", "fur2")
_ID = re.compile(r"[a-z0-9_]{1,60}")
_PART_ID = re.compile(r"[a-z0-9_]{1,40}")
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_SLUG = re.compile(r"[^a-z0-9]+")
_WINDOWS = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")


class PackError(Exception):
    """Why not, in words."""


@dataclass
class Pack:
    id: str
    name: str = ""
    credit: str = ""
    kind: str = "extra"
    base: str = "starter"
    parts: dict = field(default_factory=lambda: {c: [] for c in CATEGORIES})
    races: list = field(default_factory=list)
    body: list | None = None
    theirs: bool = False           # it came from someone else: the credit stays
    folder: Path | None = None
    problem: str = ""

    def of(self, category):
        return self.parts[category]

    def find(self, category, part_id):
        """One of its parts, by category ("face", "ears" and "race": a race) and id, or None."""
        if category == "body":
            return {"id": "body", "name": "Body", "colors": self.body} if self.body else None
        some = self.races if category in ("race", "face", "ears") else self.parts[category]
        return next((p for p in some if p["id"] == part_id), None)

    @property
    def count(self):
        return sum(len(v) for v in self.parts.values()) + len(self.races)

    @property
    def usable(self):
        return not self.problem and (self.count > 0 if self.kind == "extra" else bool(self.body))


# --- Reading and writing set.json ---

def _words(value, limit, default=""):
    return " ".join(str(value).split())[:limit] if isinstance(value, str) else default


def _colours(raw):
    """Four of them, None where there is none."""
    raw = raw if isinstance(raw, list) else []
    out = [c.lower() if isinstance(c, str) and _COLOUR.fullmatch(c) else None for c in raw[:4]]
    return out + [None] * (4 - len(out))


def _part(raw, category: Any, taken):
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _PART_ID.fullmatch(raw["id"]) or raw["id"] in taken:
        return None
    taken.add(raw["id"])
    out = {"id": raw["id"], "name": _words(raw.get("name"), MAX_NAME) or raw["id"], "colors": _colours(raw.get("colors"))}
    if category == "bottom" and raw.get("skirt") is True:
        out["skirt"] = True
    if category == "extra":
        out["layer"] = raw["layer"] if raw.get("layer") in EXTRA_LAYERS else "over"
    if isinstance(raw.get("sheet"), str):
        out["sheet"] = raw["sheet"][:80]             # (the file it was drawn on: read again, it's this part)
    return out


def _race(raw, taken):
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _PART_ID.fullmatch(raw["id"]) or raw["id"] in taken:
        return None
    taken.add(raw["id"])
    tone: Any = raw.get("tone") if isinstance(raw.get("tone"), dict) else {}
    skin: Any = tone.get("skin") if isinstance(tone.get("skin"), str) and _COLOUR.fullmatch(tone["skin"]) else START_COLOURS["skin"]
    tail = raw.get("tail")
    out = {"id": raw["id"], "name": _words(raw.get("name"), MAX_NAME) or raw["id"],
           "kind": "human" if raw.get("kind") == "human" else "monster",
           "tail": tail if isinstance(tail, str) and len(tail) <= 110 else None,
           "tone": {"skin": skin.lower(), **{k: (tone[k].lower() if isinstance(tone.get(k), str) and _COLOUR.fullmatch(tone[k]) else d)
                                             for k, d in (("fur", skin.lower()), ("fur2", START_COLOURS["fur2"]))}}}
    for key in ("face", "ears"):
        out[key] = _colours(raw[key]) if isinstance(raw.get(key), list) else None
    if isinstance(raw.get("sheet"), str):
        out["sheet"] = raw["sheet"][:80]
    return out


def read_pack(data, folder=None):
    """A Pack from its JSON, whatever is in it: what isn't right is left out. Raises PackError."""
    if not isinstance(data, dict) or not isinstance(data.get("parts"), dict):
        raise PackError("It isn't a pack of vessel parts.")
    if type(data.get("format")) is int and data["format"] > FORMAT:
        raise PackError("It was made with a newer version of the game.")
    pack_id = data.get("id")
    if not isinstance(pack_id, str) or not _ID.fullmatch(pack_id) or pack_id == "starter" or _WINDOWS.fullmatch(pack_id):
        raise PackError("It isn't a pack of vessel parts.")
    one = Pack(pack_id, _words(data.get("name"), MAX_NAME) or "Parts", _words(data.get("credit"), MAX_CREDIT),
               "set" if data.get("kind") == "set" else "extra", theirs=data.get("theirs") is True, folder=folder)
    base: Any = data.get("base")
    one.base = base if isinstance(base, str) and _ID.fullmatch(base) and one.kind == "extra" and base != pack_id else "starter"
    for category in CATEGORIES:
        raw, taken = data["parts"].get(category), set()
        found = [_part(p, category, taken) for p in (raw[:MAX_PARTS] if isinstance(raw, list) else [])]
        one.parts[category] = [p for p in found if p]
    raw, taken = data.get("races"), set()
    one.races = [r for r in (_race(r, taken) for r in (raw[:MAX_RACES] if isinstance(raw, list) else [])) if r]
    if one.kind == "set" and isinstance(data.get("body"), list):
        one.body = _colours(data["body"])
    return one


def to_json(one: Any, shared=False):
    from versions import VERSION
    out = {"format": FORMAT, "id": one.id, "name": one.name, "credit": one.credit, "kind": one.kind, "made_with": VERSION}
    if one.kind == "extra":
        out["base"] = one.base
    if one.body:
        out["body"] = one.body
    out["parts"], out["races"] = one.parts, one.races
    if one.theirs and not shared:
        out["theirs"] = True
    return out


def _load(folder):
    path = folder / "set.json"
    if path.stat().st_size > MAX_JSON:
        raise PackError("Its set.json is too big.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise PackError("Its set.json can't be read.") from None
    one = read_pack(data, folder)
    one.id = folder.name if _ID.fullmatch(folder.name) else one.id     # (the folder's name is what counts)
    return one


def list_packs():
    """Your packs, by name; the ones that can't be used last."""
    out: list = []
    if PACKS_DIR.is_dir():
        folder: Path
        for folder in sorted(PACKS_DIR.iterdir())[:MAX_PACKS * 2]:
            if not folder.is_dir() or not (folder / "set.json").is_file() or folder.name.startswith("."):
                continue
            try:
                out.append(_load(folder))
            except (PackError, OSError) as err:
                out.append(Pack(folder.name, folder.name, folder=folder, problem=str(err)))
    return sorted(out, key=lambda p: (bool(p.problem), p.name.lower(), p.id))


def load_pack(pack_id):
    folder = PACKS_DIR / str(pack_id)
    if not _ID.fullmatch(str(pack_id)) or not (folder / "set.json").is_file():
        raise PackError("That pack isn't there any more.")
    return _load(folder)


def _slug(name, default="parts", limit=30):
    stem = _SLUG.sub("_", name.lower()).strip("_")[:limit].strip("_") or default
    return "_" + stem if _WINDOWS.fullmatch(stem) else stem


def _new_id(name):
    """An id nobody else's pack has: the name and a few letters by chance."""
    while True:
        found = f"{_slug(name)}_{secrets.token_hex(3)}"
        if not (PACKS_DIR / found).exists():
            return found


def save(one):
    """Keep its set.json. Raises OSError."""
    one.folder = PACKS_DIR / one.id
    one.folder.mkdir(parents=True, exist_ok=True)
    temp = one.folder / "set.json.tmp"
    temp.write_text(json.dumps(to_json(one), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(one.folder / "set.json")
    refresh()
    return one


def new_pack(name, credit="", kind="extra", base="starter"):
    if len(list_packs()) >= MAX_PACKS:
        raise PackError(f"You have {MAX_PACKS} packs already. Delete one first.")
    name = _words(name, MAX_NAME) or "My parts"
    return save(Pack(_new_id(name), name, _words(credit, MAX_CREDIT), kind if kind in KINDS else "extra", base if kind == "extra" else "starter"))


def free_name(name):
    """The name with a number behind it when one of yours has it already."""
    taken = {p.name.lower() for p in list_packs()}
    if name.lower() not in taken:
        return name
    name, n = re.sub(r" \d{1,3}$", "", name), 2
    while f"{name[:MAX_NAME - 4]} {n}".lower() in taken:
        n += 1
    return f"{name[:MAX_NAME - 4]} {n}"


def duplicate(one):
    """A copy to change, under an id of its own. Whose it was stays."""
    made = copy.deepcopy(one)
    made.name = free_name(one.name)
    made.id, made.folder = _new_id(made.name), None
    for some in made.parts.values():
        for part in some:
            part.pop("sheet", None)
    save(made)
    for path in one.folder.glob("*.png"):
        shutil.copyfile(path, made.folder / path.name)
    old, new = f"{one.id}/", f"{made.id}/"
    for race in made.races:                      # (its races have its own tails)
        if race["tail"] and race["tail"].startswith(old):
            race["tail"] = new + race["tail"][len(old):]
    return save(made)


def delete(one):
    if one.folder is not None and one.folder.parent == PACKS_DIR:
        shutil.rmtree(one.folder)
    refresh()


# --- Its parts ---

def sheet_path(one, category, part_id):
    """category: one of CATEGORIES, "face", "ears" (a race's) or "body"."""
    return one.folder / ("body.png" if category == "body" else f"{category}_{part_id}.png")


def add_part(one, category: Any, name, layer="head") -> Any:
    """A new part (category "race": a race) with nothing drawn yet. Returns its dict."""
    some = one.races if category == "race" else one.parts[category]
    if len(some) >= (MAX_RACES if category == "race" else MAX_PARTS):
        raise PackError("A pack can't have more of those.")
    name = _words(name, MAX_NAME) or "Part"
    stem, taken = _slug(name, "part"), {p["id"] for p in some}
    found, n = stem, 2
    while found in taken:
        found, n = f"{stem}_{n}", n + 1
    if category == "race":
        made = _race({"id": found, "name": name}, set())
    else:
        made = _part({"id": found, "name": name, "layer": layer}, category, set())
    some.append(made)
    save(one)
    return made


def remove_part(one, category: Any, part_id):
    some = one.races if category == "race" else one.parts[category]
    some[:] = [p for p in some if p["id"] != part_id]
    for key in (("face", "ears") if category == "race" else (category,)):
        sheet_path(one, key, part_id).unlink(missing_ok=True)
    save(one)


def copy_part(one, category: Any, part_id):
    """The same part once more, to change."""
    some = one.races if category == "race" else one.parts[category]
    old = one.find(category, part_id)
    made = add_part(one, category, re.sub(r" \d{1,3}$", "", old["name"])[:MAX_NAME - 4] + f" {len(some) + 1}")
    made.update({k: copy.deepcopy(v) for k, v in old.items() if k not in ("id", "name", "sheet")})
    for key in (("face", "ears") if category == "race" else (category,)):
        if sheet_path(one, key, part_id).is_file():
            shutil.copyfile(sheet_path(one, key, part_id), sheet_path(one, key, made["id"]))
    save(one)
    return made


def frames_of(one, category, part_id):
    """What's drawn of a part, by hand: {(row, col): Canvas}, in the sheets' own rows and colours."""
    return sheet_frames(sheet_path(one, category, part_id))


def sheet_frames(path):
    if not path.is_file():
        return {}
    try:
        image = pygame.image.load(str(path))
    except (OSError, pygame.error):
        return {}
    return image_frames(image)


def image_frames(image):
    wide, high = image.get_size()
    if wide > vesselset.MAX_SHEET or high > vesselset.MAX_SHEET:
        return {}
    raw = (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(image, "RGBA")
    w, h = FRAME
    out = {}
    for row in range(min(high // h, len(vesselset.starter().rows))):
        for col in range(min(wide // w, vesselset.starter().rows[row].frames)):
            found = from_rgba(raw, wide, (col * w, row * h, w, h))
            if not found.is_empty():
                out[row, col] = found
    return out


def put_frames(one, category: Any, part_id, frames, colours=None):
    """Keep a part's drawings (all of them: a frame that isn't here isn't drawn). colours: the four it's
    made in; those the drawing doesn't use are left out. Raises OSError."""
    frames = {k: c for k, c in frames.items() if not c.is_empty()}
    path = sheet_path(one, category, part_id)
    part = one.find(category, part_id)
    before = (part or {}).get(category if category in ("face", "ears") else "colors") or [None] * 4
    colours = list(colours or before)
    if frames:
        w, h = FRAME
        last_col: int = max(col for _r, col in frames)
        last_row: int = max(row for row, _c in frames)
        wide, high = w * (last_col + 1), h * (last_row + 1)
        raw = bytearray(wide * high * 4)
        for (row, col), canvas in frames.items():
            into_rgba(raw, wide, canvas, col * w, row * h)
        one.folder.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp.png")
        try:
            pygame.image.save(pygame.image.frombytes(bytes(raw), (wide, high), "RGBA"), str(temp))
        except pygame.error as err:
            raise OSError(str(err)) from None
        temp.replace(path)
    else:
        path.unlink(missing_ok=True)
    used = channels(frames.values())
    kept = [(colours[n] or before[n] or DRAWN_IN[category][n]) if n in used else None for n in range(4)]
    if category == "body":
        one.body = kept if frames else None
    elif category in ("face", "ears"):
        part[category] = kept if frames else None
    else:
        part["colors"] = kept
    save(one)


# What a part's four colours are until its maker picks others
_OWN = ("#e0b040", "#fff4d6", "#5aa0d8", "#6fae5a")
DRAWN_IN = {"hair": ("#3b2d5c", "#d04a4a", "#5aa0d8", "#6fae5a"), "top": ("#f07a3a", "#fff4d6", "#5aa0d8", "#6fae5a"),
            "bottom": ("#3a4a7a", "#2a1e2e", "#fff4d6", "#6fae5a"), "tail": ("#c98f5e", "#efe2c4", "#5aa0d8", "#6fae5a"),
            "face": ("#f2c6a0", "#efe2c4", "#5aa0d8", "#6fae5a"), "ears": ("#c98f5e", "#efe2c4", "#5aa0d8", "#6fae5a"),
            "body": ("#f2c6a0", "#efe2c4", "#5aa0d8", "#6fae5a"), "extra": _OWN}


def channels(canvases):
    """Which of its four colours a drawing uses: {0, 1...}."""
    used = set()
    for canvas in canvases:
        for i in {bytes(canvas.data[i:i + 4]) for i in range(0, len(canvas.data), 4)}:
            if i[3] >= vesselset.SEEN:
                about = vesselset.meaning_of(*i[:3])
                if len(about) == 2:
                    used.add(about[0])
    return used


# --- For the vessel maker: a set with the packs for it ---

_made = {}


def refresh():
    """Something about the packs changed: read them again when they're next asked for."""
    _made.clear()


def as_set(one):
    """A whole-set pack as a PartSet: its body, in the poses that are drawn. Raises SetError."""
    starter = vesselset.starter()
    body = sheet_frames(sheet_path(one, "body", "body"))
    rows = []
    for i, row in enumerate(starter.rows):
        cols = (0, 2) if row.pose == "walk" else (0,)
        if row.pose == "idle" or any((i, col) in body for col in cols):
            rows.append({"pose": row.pose, "facing": row.facing, "frames": row.frames, "sheet": i})
    face = list(starter.face_box)                # (as far over the top of the head as the game's own)
    if (0, 0) in body:
        front = body[0, 0]
        ink = [(i % front.w, i // front.w) for i in range(front.w * front.h) if front.data[i * 4 + 3]]
        left, right, top = min(x for x, _y in ink), max(x for x, _y in ink), min(y for _x, y in ink)
        face[0] = max(0, min(FRAME[0] - face[2], (left + right + 1) // 2 - face[2] // 2))
        face[1] = max(0, min(FRAME[1] - face[3], top - 7))
    first = {c: next((f"{one.id}/{p['id']}" for p in one.of(c)), None) for c in ("top", "bottom", "hair")}
    race = {"id": "someone", "name": one.name, "kind": "monster", "tail": None, "words": {},
            "tones": [{"skin": (one.body or DRAWN_IN["body"])[0] or START_COLOURS["skin"], "fur2": (one.body or DRAWN_IN["body"])[1] or START_COLOURS["fur2"]}]}
    data = {"name": one.name, "credit": one.credit, "frame": FRAME, "feet": starter.feet, "hitbox": starter.hitbox,
            "face": face, "rows": rows, "timing": starter.timing, "races": [race], "pack": one,
            "start": {"race": "someone", "tail": None, "extras": [], **first},
            "parts": {"body": [{"file": "body.png", "colors": vesselset.COLOUR_NAMES["body"]}]}}
    made = PartSet(one.folder, one.id, data)
    made.body.start = {n: c for n, c in zip(made.body.colours, one.body or ()) if c}
    if one.races:
        made = made.plus([one])
        made.races = [r for r in made.races if r["id"] != "someone"]
        made.races_by_id.pop("someone")
        made.start["race"] = made.races[0]["id"]
        return made
    return made.plus([one])


def catalog(set_id="starter"):
    """The set with every pack for it beside its own parts (the starter set when it isn't there). Raises
    SetError when the game's own can't be read."""
    if set_id not in _made:
        packs = [p for p in list_packs() if p.usable]

        def extra(base):
            return [p for p in packs if p.kind == "extra" and p.base == base]
        whole: Any = next((p for p in packs if p.kind == "set" and p.id == set_id), None)
        if whole is None:
            if set_id not in (None, "starter"):
                return catalog()
            _made[set_id] = vesselset.starter().plus(extra("starter"))
        else:
            _made[set_id] = as_set(whole).plus(extra(set_id))
    return _made[set_id]


def whole_sets():
    """The packs that are sets with a body of their own."""
    return [p for p in list_packs() if p.kind == "set" and p.usable]


def beside(one):
    """A pack with nothing else: the set it's for and its own parts (what its editor shows). Raises SetError."""
    if one.kind == "set":
        return as_set(one)
    if one.base != "starter":
        base: Any = next((p for p in whole_sets() if p.id == one.base), None)
        if base is not None:
            return as_set(base).plus([one])
    return vesselset.starter().plus([one])


# --- Sharing ---

def _files(one: Any):
    """The sheets that belong to it, by name."""
    found = [sheet_path(one, c, p["id"]) for c in CATEGORIES for p in one.of(c)]
    found += [sheet_path(one, k, r["id"]) for r in one.races for k in ("face", "ears") if r[k]]
    if one.body:
        found.append(sheet_path(one, "body", "body"))
    return [p for p in found if p.is_file()]


def export_bytes(one):
    """The .zip that's shared. Raises PackError, OSError."""
    if not one.usable:
        raise PackError("There's nothing in that pack yet." if one.kind == "extra" else "Its body isn't drawn yet.")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(LABEL, label("parts"))
        archive.writestr("set.json", json.dumps(to_json(one, shared=True), ensure_ascii=False) + "\n")
        for path in _files(one):
            archive.writestr(path.name, path.read_bytes())
    return out.getvalue()


def export_pack(one, folder=EXPORTS):
    blob = export_bytes(one)
    Path(folder).mkdir(parents=True, exist_ok=True)
    path = Path(folder) / f"{_slug(one.name)} vessel parts.zip"
    path.write_bytes(blob)
    return path


@dataclass
class Pending:
    """A pack that's been looked at and can be brought in."""
    pack: Pack
    sheets: dict               # name -> bytes
    taken: Pack | None = None         # the one of yours it would take the place of
    same: bool = False         # ...and that's exactly this one

    def install(self, replace=True):
        """Bring it in. replace: in place of yours with the same id (vessels made with it get the new
        drawings when they're changed); else as another one. Raises OSError."""
        one = copy.deepcopy(self.pack)
        if self.taken is not None and not replace:
            old, one.id = one.id, _new_id(one.name)
            one.name = free_name(one.name)
            for race in one.races:
                if race["tail"] and race["tail"].startswith(f"{old}/"):
                    race["tail"] = one.id + race["tail"][len(old):]
        folder = PACKS_DIR / one.id
        temp = PACKS_DIR / f".{one.id}.new"
        shutil.rmtree(temp, ignore_errors=True)
        temp.mkdir(parents=True)
        for name, data in self.sheets.items():
            (temp / name).write_bytes(data)
        (temp / "set.json").write_text(json.dumps(to_json(one), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        if folder.exists():
            shutil.rmtree(folder)
        temp.replace(folder)
        refresh()
        return load_pack(one.id)


def prepare_import(path, theirs=True, credit=""):
    """Look inside a pack's .zip (Export's, or the library's) or its folder. theirs: someone else made it, so
    its credit stays; credit: whose it is, unless it says so itself. Raises PackError."""
    import library
    path = Path(path)
    names: dict = {}
    try:
        if path.is_dir():
            names = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".json") and p.stat().st_size < 4 * 1024 * 1024}
        else:
            blob = path.read_bytes()
            library.check_item("parts", blob, max_bytes=16 * 1024 * 1024)
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                names = {i.filename: archive.read(i) for i in archive.infolist() if "/" not in i.filename and not i.is_dir()}
    except library.LibraryError as err:
        raise PackError(str(err)) from None
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as err:
        raise PackError(f"It can't be read ({err}).") from None
    if "set.json" not in names or len(names["set.json"]) > MAX_JSON:
        raise PackError("It isn't a pack of vessel parts.")
    try:
        data = json.loads(names["set.json"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise PackError("Its set.json can't be read.") from None
    one = read_pack(data, PACKS_DIR / str(data.get("id") if isinstance(data, dict) else ""))
    one.theirs, one.credit = bool(theirs), one.credit or _words(credit, MAX_CREDIT)
    wanted = {f"{c}_{p['id']}.png" for c in CATEGORIES for p in one.of(c)} \
        | {f"{k}_{r['id']}.png" for r in one.races for k in ("face", "ears") if r[k]} | ({"body.png"} if one.body else set())
    sheets = {n: d for n, d in names.items() if n in wanted}
    for name, data in sheets.items():
        try:
            pygame.image.load(io.BytesIO(data), name)
        except (OSError, pygame.error):
            raise PackError(f"{name} can't be read.") from None
    if not one.usable:
        raise PackError("There's nothing in it the game can use.")
    pending = Pending(one, sheets)
    try:
        pending.taken = load_pack(one.id)
    except (PackError, OSError):
        return pending
    mine = {p.name: p.read_bytes() for p in _files(pending.taken)}
    pending.same = mine == sheets and to_json(pending.taken, True) == to_json(one, True)
    return pending
