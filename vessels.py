"""(19g.1) Vessels: characters put together from parts (vesselset.py) in the vessel maker
(vesselmaker.py, vesselsteps.py).

A vessel is what was picked:
    {"format": 1, "set": "starter", "race": "cat",
     "outfits": [{"hair": "spiky", "top": "t_shirt", "bottom": "trousers", "tail": "cat",
                  "extras": ["glasses"], "colors": {"skin": "#8a90a8", "hair": "#40445c", ...}},
                 {...}]}                              one outfit, or two: Light World's, then Dark World's
None is no hair, or no tail; everyone has a top and a bottom.
(19g.2) "set" can be a pack with a body of its own, and parts can come from packs (vesselpacks.py): those go
by "pack/part". The look then has "packs" (what they're called and whose they are) beside its recipe, and
"parts_by", whose work is on it.

    vessel = new(); other = random_vessel(rng); vessel = clean(data)     # always a whole, usable one
    image, data = bake(vessel, "Pip")            # an ordinary look (sprites.py): every pose, two forms for
                                                 # two outfits, and its own faces (lookfaces.py)
    look_id = save(vessel, "Pip")                # into UserData/sprites
    vessel_of(json_path)                         # what a look was made from, or None
    missing(json_path)                           # the packs it needs that you don't have: ["Hats, by Ray"]
    drawn_on(json_path)                          # its picture isn't what the maker made any more

The look is all that others need: it's worn, sent, exported and shared like any other. What it was
made from goes along in its .json ("vessel"), which only the maker reads, so it can be opened again.
"""
import copy
import hashlib
import json
import random
import re
import time
from pathlib import Path
from typing import Any

import pygame

import lookfaces
import vesselpacks
import vesselset
from paths import SPRITES_DIR, USER_DIR, USER_SPRITES_DIR
from vesselset import CATEGORIES, START_COLOURS, SetError

FORMAT = 1
KEY = "vessel"
LIGHT, DARK = "Light World", "Dark World"
DARK_ID = "dark_world"
NAMES = (LIGHT, DARK)
SHEET_WIDTH = 480
MAX_NAME = 30                  # (a look's: sprites.MAX_NAME)
DRAFT = USER_DIR / "drafts" / "vessel.json"
# What the maker's palettes offer
PALETTE = ("#f07a3a", "#d0483c", "#a04870", "#e8a0b0", "#e0b040", "#fff4d6", "#6fae5a", "#4a8a6a",
           "#3f8fb0", "#5aa0d8", "#3a4a7a", "#7a5ab0", "#b8a8c8", "#a86a3c", "#5a3a34", "#8a90a8",
           "#e8e4da", "#40404c")
HAIR_PALETTE = ("#3b2d5c", "#2a2430", "#5a3a34", "#8a5a34", "#c08a48", "#f0d080", "#d86a3a", "#a03a3a",
                "#e8e4da", "#8a90a8", "#40445c", "#4a6ac0", "#4a9a8a", "#7a5ab0", "#d078a8", "#6fae5a")
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_SLUG = re.compile(r"[^a-z0-9_]+")


# --- What was picked ---

def parts_for(vessel):
    """(19g.2) The set a vessel is made with, and the packs for it."""
    return vesselpacks.catalog(vessel.get("set") if isinstance(vessel, dict) and isinstance(vessel.get("set"), str) else "starter")


def new(parts=None):
    """The vessel the maker starts with."""
    parts = parts or vesselset.starter()
    start = parts.start
    return clean({"set": parts.id, "race": start["race"], "outfits": [
        {**{k: start.get(k) for k in ("hair", "top", "bottom", "tail")}, "extras": start.get("extras", []),
         "colors": dict(tones(parts, start["race"])[0])}]}, parts)


def tones(parts, race_id):
    """The colours a race comes in: [{"skin": ..., "fur": ..., "fur2": ...}]. fur is the skin's unless it says."""
    out = []
    for tone in parts.race(race_id).get("tones", ()) or ({"skin": START_COLOURS["skin"]},):
        out.append({"skin": tone["skin"], "fur": tone.get("fur", tone["skin"]),
                    "fur2": tone.get("fur2", START_COLOURS["fur2"])})
    return out


def _colour(value):
    return value.lower() if isinstance(value, str) and _COLOUR.fullmatch(value) else None


def _outfit(raw, parts, race_id):
    raw = raw if isinstance(raw, dict) else {}
    out = {c: raw.get(c) if raw.get(c) in parts.parts[c] else None for c in CATEGORIES if c != "extra"}
    extras = raw.get("extras") if isinstance(raw.get("extras"), list) else []
    for must in ("top", "bottom"):               # (always dressed)
        out[must] = out[must] or (parts.start.get(must) if parts.start.get(must) in parts.parts[must] else next(iter(parts.parts[must]), None))
    out["extras"] = [e for e in parts.parts["extra"] if e in extras]
    given: Any = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    colours: dict = {**START_COLOURS, **tones(parts, race_id)[0]}
    for part in parts.worn(race_id, out):        # (19g.2: a pack's part can have colours nothing else has)
        if part.pack is not None:
            colours.update({n: c for n, c in part.start.items() if n not in colours})
    for key in colours:
        colours[key] = _colour(given.get(key)) or colours[key]
    if _colour(given.get("skin")) and not _colour(given.get("fur")):
        colours["fur"] = colours["skin"]
    out["colors"] = colours
    return out


def clean(data, parts=None):
    """A whole vessel from anything: what isn't there or isn't right is as it starts."""
    data = data if isinstance(data, dict) else {}
    parts = parts or parts_for(data)
    race = parts.race(data.get("race"))["id"]
    outfits: Any = data.get("outfits") if isinstance(data.get("outfits"), list) else []
    return {"format": FORMAT, "set": parts.id, "race": race,
            "outfits": [_outfit(o, parts, race) for o in (outfits[:2] or [{}])]}


def fill_colours(vessel, parts):
    """(19g.2) Something from a pack was put on: its own colours start as it was drawn."""
    for outfit in vessel["outfits"]:
        for part in parts.worn(vessel["race"], outfit):
            for name, colour in part.start.items():
                outfit["colors"].setdefault(name, colour)


def set_race(vessel, race_id, parts=None):
    """Another race: it brings its tail and its colours, but not over what was picked by hand."""
    parts = parts or parts_for(vessel)
    old, new_race = parts.race(vessel["race"]), parts.race(race_id)
    first, before = tones(parts, race_id)[0], tones(parts, old["id"])
    for outfit in vessel["outfits"]:
        if outfit["tail"] == old.get("tail"):
            outfit["tail"] = new_race.get("tail")
        if any(all(outfit["colors"][k] == tone[k] for k in tone) for tone in before):
            outfit["colors"].update(first)
    vessel["race"] = new_race["id"]


def set_body(vessel, set_id, race_id):
    """(19g.2) Another set, with a body of its own: it's dressed anew in what that has. Returns its parts."""
    parts = vesselpacks.catalog(set_id)
    vessel["set"], vessel["race"] = parts.id, parts.race(race_id)["id"]
    for i, outfit in enumerate(vessel["outfits"]):
        colours = {**outfit["colors"], **tones(parts, vessel["race"])[0]}
        vessel["outfits"][i] = _outfit({**parts.start, "colors": colours}, parts, vessel["race"])
    return parts


def set_colour(outfit, name, colour):
    """A colour. The ears and tail go with the skin until they have their own."""
    if name == "skin" and outfit["colors"]["fur"] == outfit["colors"]["skin"]:
        outfit["colors"]["fur"] = colour
    outfit["colors"][name] = colour


def random_outfit(parts, race_id, rng=random):
    race = parts.race(race_id)

    def pick(category, none):
        return None if rng.random() < none or not parts.parts[category] else rng.choice(list(parts.parts[category]))
    outfit = {"hair": pick("hair", .08 if race["kind"] == "human" else .4), "top": pick("top", 0),
              "bottom": pick("bottom", 0),
              "tail": race.get("tail") if rng.random() < .85 else pick("tail", .5),
              "extras": [e for e in parts.parts["extra"] if rng.random() < min(.22, .88 / len(parts.parts["extra"]))]}
    colours = {name: rng.choice(PALETTE) for name in START_COLOURS}
    colours.update(rng.choice(tones(parts, race_id)), hair=rng.choice(HAIR_PALETTE))
    for part in parts.worn(race_id, outfit):     # (19g.2)
        colours.update({n: rng.choice(PALETTE) for n in part.start if n not in colours})
    outfit["colors"] = colours
    return outfit


def random_vessel(rng=random, parts=None):
    """Everything picked by chance (one outfit)."""
    parts = parts or vesselset.starter()
    race = rng.choice(parts.races)["id"]
    return clean({"set": parts.id, "race": race, "outfits": [random_outfit(parts, race, rng)]}, parts)


def kind_of(vessel, parts=None):
    """"human" or "monster": what a character with it starts as."""
    return (parts or parts_for(vessel)).race(vessel["race"]).get("kind", "monster")


def packs_of(vessel, parts=None):
    """(19g.2) The packs a vessel is made with: [Pack]."""
    parts, found = parts or parts_for(vessel), {}
    for outfit in vessel["outfits"]:
        for part in parts.worn(vessel["race"], outfit):
            if part.pack is not None:
                found[part.pack.id] = part.pack
    race = parts.race(vessel["race"]).get("pack")
    if race is not None:
        found[race.id] = race
    return list(found.values())


# --- As a look ---

def _trim(raw, w, h):
    """The box of what's drawn in a frame's bytes: (x, y, w, h), or None."""
    alpha = raw[3::4]
    lines = [alpha[y * w:(y + 1) * w] for y in range(h)]
    inked = [y for y, line in enumerate(lines) if any(line)]
    if not inked:
        return None
    left = min(len(line) - len(line.lstrip(b"\0")) for line in lines if any(line))
    right = max(len(line.rstrip(b"\0")) for line in lines)
    return left, inked[0], right - left, inked[-1] + 1 - inked[0]


def bake(vessel, name, parts=None, grid=False, drawn=None):
    """(its sheet, a Surface; its .json as a dict): the vessel as a look anyone can wear. grid: every
    picture the same size and in rows, for drawing on (lookimport.py wants that); else each as small as
    it can be, so name tags and previews sit close. drawn: faces to keep (drawn_faces)."""
    parts = parts or parts_for(vessel)
    w, h = parts.width, parts.height
    pictures, spots, numbers = [], [], {}        # each picture once
    forms, faces = [], {}
    cell: Any = None
    if grid:                                     # (one box that holds them all)
        boxes: Any = [_trim(parts.pixels(vessel["race"], outfit, row, col), w, h) for outfit in vessel["outfits"]
                      for row, about in enumerate(parts.rows) for col in range(about.frames)]
        boxes = [b for b in boxes if b]
        x: int = min(b[0] for b in boxes)
        y: int = min(b[1] for b in boxes)
        right: int = max(b[0] + b[2] for b in boxes)
        bottom: int = max(b[1] + b[3] for b in boxes)
        cell = (x, y, right - x, bottom - y)
    across = SHEET_WIDTH // cell[2] if grid else 0

    def add(raw):
        box = cell or _trim(raw, w, h) or (parts.feet[0], parts.feet[1], 1, 1)
        left, top, its_bw, its_bh = box
        its_cut = b"".join(raw[(top + i) * w * 4 + left * 4:(top + i) * w * 4 + (left + its_bw) * 4] for i in range(its_bh))
        key = (its_bw, its_bh, its_cut)
        if key not in numbers:
            numbers[key] = len(pictures)
            pictures.append(key)
        if grid:
            return list(divmod(numbers[key], across)[::-1])
        return {"frame": numbers[key], "origin": [max(0, parts.feet[0] - left), max(0, parts.feet[1] - top)]}

    for number, outfit in enumerate(vessel["outfits"]):
        animations = {}
        for row, about in enumerate(parts.rows):
            frames = [add(parts.pixels(vessel["race"], outfit, row, col)) for col in range(about.frames)]
            timing = parts.timing.get(about.pose, {})
            anim = animations.setdefault(about.pose, {k: timing[k] for k in ("fps", "loop") if k in timing})
            anim[about.facing] = [frames[i] for i in timing.get("order", range(len(frames)))]
        forms.append(animations)
        faces[None if number == 0 else DARK_ID] = face_pictures(vessel, number, parts)

    x = y = high = 0
    for bw, bh, _cut in pictures:                # packed in rows
        gap = 0 if grid else 1
        if x + bw > SHEET_WIDTH:
            x, y, high = 0, y + high + gap, 0
        spots.append([x, y, bw, bh])
        x, high = x + bw + gap, max(high, bh)
    width, height = SHEET_WIDTH, y + high
    sheet = bytearray(width * height * 4)
    for (bw, bh, cut), (px, py, _w, _h) in zip(pictures, spots):
        for i in range(bh):
            at = ((py + i) * width + px) * 4
            sheet[at:at + bw * 4] = cut[i * bw * 4:(i + 1) * bw * 4]
    image = pygame.image.frombytes(bytes(sheet), (width, height), "RGBA")
    data: dict = {"name": " ".join(str(name).split())[:MAX_NAME] or "Vessel", "hitbox": list(parts.hitbox)}
    data.update({"frame_size": list(cell[2:]), "origin": [parts.feet[0] - cell[0], parts.feet[1] - cell[1]]} if grid
                else {"frames": spots})
    data["animations"] = forms[0]
    if len(forms) > 1:
        data["normal_name"] = LIGHT
        data["forms"] = {DARK_ID: {"name": DARK, "animations": forms[1]}}
    made = {str(form or ""): {n: _print(face) for n, face in pictures_} for form, pictures_ in faces.items()}
    data, image = lookfaces.put_in(data, image, _with_drawn(faces, drawn or {}))
    data[KEY] = {**copy.deepcopy(vessel), "picture": _print(image), "faces": made}
    packs = packs_of(vessel, parts)
    if packs:                                    # (19g.2)
        data[KEY]["packs"] = [{"id": p.id, "name": p.name, "credit": p.credit} for p in packs]
        by = list(dict.fromkeys(p.credit for p in packs if p.theirs and p.credit))
        if by:
            data["parts_by"] = by
    return image, data


FACES = (("neutral", "idle", 0), ("happy", "laugh", 0), ("sad", "sad", 0))


def face_pictures(vessel, number, parts=None):
    """[(name, Surface)]: its head as it looks at you, for when it talks."""
    parts = parts or parts_for(vessel)
    x, y, w, h = parts.face_box
    out = []
    for name, pose, col in FACES:
        row = parts.row(pose)
        if row is None:
            continue
        drop = 3 if pose == "sad" else 0         # (the head hangs that much)
        frame = parts.frame(vessel["race"], {**vessel["outfits"][number], "tail": None}, row, col)
        face = pygame.Surface((w, h), pygame.SRCALPHA)
        face.blit(frame, (-x, -y - drop))
        out.append((name, face))
    return out


def drawn_faces(json_path):
    """(20.5a fix 3) {form id or None: [(name, Surface)]}: a vessel's faces that somebody drew, or added: all but
    the ones the maker made. They stay when its parts change."""
    vessel, found = vessel_of(json_path), lookfaces.read_faces(json_path)
    if vessel is None or not found:
        return {}
    made = _look_data(json_path).get(KEY, {}).get("faces")
    if not isinstance(made, dict):               # (made before 20.5a fix 3: what the maker makes of it now)
        try:
            parts = parts_for(vessel)
            outfits: Any = vessel["outfits"]
            made = {str(form or ""): {n: _print(face) for n, face in face_pictures(vessel, number, parts)}
                    for number, form in enumerate((None, DARK_ID)[:len(outfits)])}
        except (OSError, ValueError, KeyError, IndexError, pygame.error):
            made = {}
    out = {}
    for form, faces in found.items():
        its: Any = made.get(str(form or ""))
        its = its if isinstance(its, dict) else {}
        ours = [name for name, _pose, _col in FACES]
        kept = [(name, face) for name, face in faces if (its.get(name) != _print(face) if its else name not in ours)]
        if kept:
            out[form] = kept
    return out


def _with_drawn(faces, drawn):
    """The maker's faces with the drawn ones in their places, and the added ones after them."""
    out = {}
    for form, pictures in faces.items():
        kept = dict(drawn.get(form, ()))
        out[form] = [(name, kept.pop(name, face)) for name, face in pictures] + list(kept.items())
    return out


def picture_is_ours(json_path):
    """(20.5a fix 3) After its faces were changed: the picture still counts as the maker's (drawn_on)."""
    data = _look_data(json_path)
    json_path = Path(json_path)
    image = pygame.image.load(str(json_path.with_name(str(data.get("image", json_path.stem + ".png")))))
    data[KEY]["picture"] = _print(image)
    temp = json_path.with_name(json_path.name + ".tmp")
    temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    temp.replace(json_path)


def _print(image):
    data = (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(image, "RGBA")
    return hashlib.sha256(data).hexdigest()[:16]


# --- In UserData/sprites ---

def _look_data(json_path):
    try:
        data = json.loads(Path(json_path).read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def vessel_of(json_path):
    """What a look was made from in the maker, or None."""
    raw = _look_data(json_path).get(KEY)
    try:
        return clean(raw) if isinstance(raw, dict) else None
    except SetError as err:
        print(f"[vessels] {err}")
        return None


def missing(json_path):
    """(19g.2) The packs a vessel was made with that you don't have (any more): ["Hats, by Ray"]."""
    raw = _look_data(json_path).get(KEY)
    packs: Any = raw.get("packs") if isinstance(raw, dict) and isinstance(raw.get("packs"), list) else []
    have = {p.id for p in vesselpacks.list_packs() if p.usable}
    out = []
    for one in packs[:20]:
        if isinstance(one, dict) and isinstance(one.get("id"), str) and one["id"] not in have:
            name, credit = (" ".join(str(one.get(k) or "").split())[:40] for k in ("name", "credit"))
            out.append((name or "a pack") + (f", by {credit}" if credit else ""))
    return out


def drawn_on(json_path):
    """Whether its picture has been changed since the maker made it (the sprite maker, or by hand)."""
    data = _look_data(json_path)
    try:
        image = pygame.image.load(str(Path(json_path).with_name(str(data.get("image", Path(json_path).stem + ".png")))))
    except (OSError, pygame.error):
        return False
    return data.get(KEY, {}).get("picture") != _print(image)


def free_id(name):
    """A file name for a new look called this."""
    stem = _SLUG.sub("_", name.lower()).strip("_")[:50] or "vessel"
    if re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", stem):      # (Windows' own names)
        stem = "_" + stem

    def taken(one):
        return any((folder / f"{one}{ext}").exists() for folder in (USER_SPRITES_DIR, SPRITES_DIR) for ext in (".json", ".png"))
    found, n = stem, 2
    while taken(found):
        found, n = f"{stem}_{n}", n + 1
    return found


def save(vessel, name, look_id=None, parts=None):
    """Make it one of your looks (look_id: in place of that one). Returns its id. Raises OSError.
    Faces drawn or added since stay (20.5a fix 3)."""
    look_id = look_id or free_id(name)
    USER_SPRITES_DIR.mkdir(parents=True, exist_ok=True)
    json_path = USER_SPRITES_DIR / f"{look_id}.json"
    image, data = bake(vessel, name, parts, drawn=drawn_faces(json_path))
    old = _look_data(json_path)
    data.update({k: old[k] for k in ("palette",) if k in old})
    try:
        lookfaces.save_look(json_path, USER_SPRITES_DIR / f"{look_id}.png", data, image)
    except pygame.error as err:
        raise OSError(str(err)) from None
    return look_id


def for_drawing(json_path):
    """The .json of a copy of a vessel's look that the look editor can draw on (UserData/cache): the same
    pictures, in a grid. A look that was drawn on is in one already. Raises OSError."""
    vessel = vessel_of(json_path)
    if vessel is None or drawn_on(json_path):
        return json_path
    image, data = bake(vessel, _look_data(json_path).get("name", ""), grid=True, drawn=drawn_faces(json_path))
    data[KEY]["picture"] = "drawn"               # (what's saved from there isn't the maker's any more)
    folder = USER_DIR / "cache" / "vessels"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{Path(json_path).stem}.json"
    try:
        lookfaces.save_look(out, out.with_suffix(".png"), data, image)
    except pygame.error as err:
        raise OSError(str(err)) from None
    return out


# --- Unsaved work, kept when the window closes ---

def save_draft(vessel, name, look_id=None):
    try:
        DRAFT.parent.mkdir(parents=True, exist_ok=True)
        temp = DRAFT.with_name(DRAFT.name + ".tmp")
        temp.write_text(json.dumps({"vessel": vessel, "name": name, "look": look_id, "saved": time.time()}) + "\n", encoding="utf-8")
        temp.replace(DRAFT)
    except OSError as err:
        print(f"[vessels] Couldn't keep the unsaved vessel: {err}")


def find_draft(look_id=None):
    """(vessel, name, when) of unsaved work on this look (None: on a new one), or None."""
    data = _look_data(DRAFT)
    if not isinstance(data.get("vessel"), dict) or data.get("look") != look_id:
        return None
    when = data.get("saved")
    return clean(data["vessel"]), str(data.get("name") or "")[:MAX_NAME], when if isinstance(when, (int, float)) else 0


def drop_draft():
    try:
        DRAFT.unlink(missing_ok=True)
    except OSError:
        pass
