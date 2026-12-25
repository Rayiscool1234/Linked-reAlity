"""Making a character's look from pictures (17b fix 1), with poses, forms and battle
poses (17c): one sheet (a .png), or separate pictures in a .zip or a folder, or one of
your looks opened again with Edit. The result is an ordinary look (UserData/sprites/<id>.png
and .json, the format sprites.py reads), so the gallery, Make own, servers and exports
treat it like any other.

    composed = compose(read_pictures(path)[0])     # one sheet from separate pictures
    preset = preset_from_names(composed)           # what their names (and folders) fill in
    importer = LookImporter(font, small)
    error = importer.open(path, on_done, ask, sheet=composed.sheet, frame=composed.frame,
                          battle_grid=composed.battle_grid, preset=preset, notes=notes)
    error = importer.open(json_path, on_done, ask, look=json_path)        # Edit

What you click, per form (Normal, then up to MAX_FORMS of your own, any name):
    Walking, Standing, Running, Sitting     each with down, left, right and up
    Battle                                  ten poses facing right (sprites.BATTLE_POSES),
                                            and (17c fix 1) a "ready" picture for Fight,
                                            ACT, Magic and Item, on their own grid: a frame
                                            size and where it starts, or a picture added
                                            below the sheet
and on Normal, up to MAX_POSES poses of your own (any name): for every facing or four,
played once or repeating until you move. Standing is the first walking frame of each
facing unless you pick others; a missing right is left mirrored; a form's empty ones use
Normal's. Make Normal (17c fix 1) swaps a form with Normal. "Rows" fills walking from a
sheet laid out like the template (rows: down, left, right, up). "Drawn at 2x" (ticked by
itself when every pixel comes in 2x2 blocks) shows art drawn doubled at half size. The
background colour (the top-left pixel, or the first one inside the template's guide line)
can be removed, and the template's magenta guide lines (#ff00ff) always are. (17c fix 1)
The sheet opens at a size you can read; the wheel scrolls it, Ctrl+wheel or + and -
zoom. (18b) Draw opens the sprite maker (pixeleditor.py) on what's picked, every facing of
it: drawn frames go back on the sheet (new ones in empty spots, the sheet growing when
there are none; battle poses on a grid of their own, twice the frame size, when the look
has none), and Save makes the look as usual. A look drawn at 2x is drawn at its own size.
Closing the window with a drawing not saved keeps it as a draft (UserData/drafts/looks),
offered again by Edit or Draw a look.

Pictures from a .zip or folder: PNGs only, at most MAX_PICTURES, each at most
MAX_PICTURE_SIDE a side, MAX_UNPACKED bytes in all, and no more together than one sheet
can hold; a .zip is read with the same checks as every import (patternlib.safe_members),
and nothing in it is written anywhere: the only files made are the finished look's. What
fills things in (understand()):
    names           walk_down_2.png, sit_left.png, run_up_1.png; battle_fight_1.png and
                    battle_fight_ready.png (battle pictures get their own grid below,
                    standing at its bottom left); any other word, like wave_1.png, is a pose
    faces           (19f.1.5) face_happy.png is one of the look's own faces (lookfaces.py)
    folders         (17c fix 1) a folder inside makes a form with its name ("Dark
                    World/walk_down_1.png"); pictures at the top are Normal's. One folder
                    around everything is just packing, and a folder named like a kind
                    ("battle", "poses") only adds its word
    DELTARUNE's     (17c fix 1) spr_<name>d, l, r or u: walking down, left, right, up;
    own names       spr_<name>b_<pose>: battle poses (attack is Fight, defeat is Down,
                    attackready is Fight's ready picture...); other words are poses
                    (spr_krisb_pirouette, spr_krisr_kneel). "dark" in a name is the Dark
                    World: when there are both, those are Normal and the rest a "Light
                    World" form. spr_head<name> (the battle box's heads) is left out
"""
import io
import json
import os
import re
import sys
import time
from array import array
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import pygame

import patternlib
import pixellib
from editorkit import DARK, OK, RED, Hot, held_shift, tail
from importer import GIF
from lookfaces import put_in, read_faces, shared_in, sheet_part
from paths import SPRITES_DIR, USER_DIR, USER_SPRITES_DIR
from pixeleditor import Frame, PixelEditor, Track
from sheetimport import AREA, MAX_BYTES, MAX_FRAMES, MAX_SIDE, PANEL, SheetImporter, hex_of
from sprites import BATTLE_NAMES, BATTLE_POSES, MAX_FORM_NAME, MAX_FORMS, READY, READY_POSES
from ui import GREY, WHITE, YELLOW, fit_text, wrap_text

MAX_PICTURES = 1000         # (17c fix 1: was 64)
MAX_ZIP_FILES = 3000        # files in a .zip, pictures or not
MAX_PICTURE_SIDE = 512
MAX_UNPACKED = 32 * 1024 * 1024
MAX_AREA = MAX_SIDE * MAX_SIDE   # every picture's pixels together: what one sheet holds
MAX_FOLDER_DEPTH = 4
MAX_POSES = 32              # (17c fix 1: was 16)
MAX_POSE_NAME = 20
MAGENTA = (255, 0, 255)
FACINGS: Any = ("down", "left", "right", "up")
STANDARD = ("walk", "idle", "run", "sit")
GROUP_NAMES = {"walk": "Walking", "idle": "Standing", "run": "Running", "sit": "Sitting"}
NORMAL = "normal"
RESERVED = set(STANDARD) | {NORMAL, "battle", "form", "forms", "pose", "poses"}
READY_NAMES = tuple(action + READY for action in READY_POSES)   # (17c fix 1) "fight_ready"...
BATTLE_SLOTS = BATTLE_POSES + READY_NAMES
BATTLE_SHORT = {"idle": "Stand", "intro": "Intro", "fight": "Fight", "act": "ACT", "magic": "Magic",
                "item": "Item", "defend": "Defend", "hurt": "Hurt", "down": "Down", "victory": "Win",
                "fight_ready": "Fight", "act_ready": "ACT", "magic_ready": "Magic", "item_ready": "Item"}
BATTLE_ONCE = {"intro", "fight", "act", "magic", "item", "hurt"}   # (play once by default)
FPS = {"walk": 6, "idle": 2, "run": 8, "sit": 2}
LIST_ROWS = 6
ROW_H = 26
ZOOMS = (0.125, 0.25, 0.33, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8)   # (17c fix 1) Ctrl+wheel, + and -
READABLE: Any = 32    # the fewest pixels on screen a frame opens at (smaller sheets just fit)
WHEEL_STEP = 48  # pixels the wheel scrolls the sheet
TOO_MANY = f"That's more than {MAX_PICTURES} pictures (the most a look can be made from)."
TOO_LARGE = "Those pictures are too large together (the most is 32 MB)."
TOO_BIG = ("Those pictures are too big to line up into one sheet (up to 4096 pixels a side); make them "
           "smaller, or make the sheet yourself.")
NOT_GRID = ("This look has frames the importer can't show (made by hand or with another tool), "
            "so it can't be edited here.")
_DIGITS = re.compile(r"(\d+)")
_WORDS = re.compile(r"[a-z]+")
_SLUG = re.compile(r"[^a-z0-9]+")
BATTLE_WORDS = {"idle": "idle", "stand": "idle", "standing": "idle", "intro": "intro", "fight": "fight",
                "attack": "fight", "act": "act", "spare": "act", "magic": "magic", "spell": "magic",
                "item": "item", "defend": "defend", "guard": "defend", "hurt": "hurt", "down": "down",
                "defeat": "down", "ko": "down", "victory": "victory", "win": "victory"}
STD_WORDS = {"walk": "walk", "walking": "walk", "run": "run", "running": "run", "sit": "sit",
             "sitting": "sit", "idle": "idle", "stand": "idle", "standing": "idle"}
NOISE = {"frame", "frames", "sprite", "sprites", "png", "pose", "poses", "emote", "emotes", "misc",
         "extra", "extras", "overworld", "normal", "img", "image"}   # (not part of a pose's name)
WORD_FOLDERS = set(STD_WORDS) | set(BATTLE_WORDS) | NOISE | {"battle", "battles", "form", "forms"}
DARK_WORLD, LIGHT_WORLD = "Dark World", "Light World"
LOOK_DRAFTS = USER_DIR / "drafts" / "looks"   # (18b) drawings not saved when the window closed


class LookImportError(Exception):
    """Pictures that can't be made into a look (the message says why)."""


def natural_key(name):
    """Sorts the way people count: frame2 before frame10."""
    return [int(part) if part.isdigit() else part.lower() for part in _DIGITS.split(name)]


def slug(name, limit=MAX_POSE_NAME):
    return _SLUG.sub("_", name.lower()).strip("_")[:limit]


def unique_id(base, taken: Any, limit=MAX_POSE_NAME):
    """An id for a pose or form: base as a slug, numbered if it's taken or reserved."""
    base = slug(base, limit) or "pose"
    new, n = base, 2
    while new in taken or new in RESERVED:
        new, n = f"{base}_{n}", n + 1
    return new


# --- Reading separate pictures ---

def _folder_files(root):
    """[(name, path)] of the files in a folder and the folders inside it (names are
    paths from root, with /), clutter skipped."""
    out = []
    for here, folders, files in os.walk(str(root)):
        rel = Path(here).relative_to(root)
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f.lower() != "__macosx"
                            and len(rel.parts) < MAX_FOLDER_DEPTH)
        for name in sorted(files):
            if name.startswith(".") or name.lower() in ("thumbs.db", "desktop.ini"):
                continue
            out.append(((rel / name).as_posix(), Path(here) / name))
            if len(out) > MAX_ZIP_FILES:
                raise LookImportError(f"Too many files in that folder (the most is {MAX_ZIP_FILES}).")
    return out


def read_pictures(path):
    """[(name, Surface)] in counting order, and notes (what was left out). path: a .zip
    or a folder; a picture's name is its path inside it ("Dark World/walk_down_1.png").
    Raises LookImportError."""
    path = Path(path)
    total: Any
    found, notes, total = [], [], 0
    if path.is_dir():
        for name, file in _folder_files(path):
            suffix = file.suffix.lower()
            if suffix != ".png":
                notes.append(GIF if suffix == ".gif" else f"Left out {name} (only PNG pictures are used).")
                continue
            if len(found) >= MAX_PICTURES:
                raise LookImportError(TOO_MANY)
            size = file.stat().st_size
            if size > MAX_BYTES:
                raise LookImportError(f"{name} is too large (over 16 MB).")
            total += size
            if total > MAX_UNPACKED:
                raise LookImportError(TOO_LARGE)
            found.append((name, file.read_bytes()))
    elif path.suffix.lower() == ".zip":
        import zipfile
        try:
            with zipfile.ZipFile(path) as archive:
                for member, name, parts, suffix in patternlib.safe_members(archive, LookImportError,
                                                                           max_files=MAX_ZIP_FILES):
                    if suffix != ".png":
                        notes.append(GIF if suffix == ".gif" else f"Left out {name} (only PNG pictures are used).")
                        continue
                    if len(found) >= MAX_PICTURES:
                        raise LookImportError(TOO_MANY)
                    size: int = min(member.file_size, MAX_BYTES)
                    if total + size > MAX_UNPACKED:
                        raise LookImportError(TOO_LARGE)
                    data = patternlib.read_member(archive, member, min(MAX_BYTES, MAX_UNPACKED - total),
                                                  LookImportError)
                    total += len(data)
                    found.append((name, data))
        except zipfile.BadZipFile as err:
            raise LookImportError(f"That .zip file is damaged ({err}).") from None
    elif path.suffix.lower() == ".gif":
        raise LookImportError(GIF)
    else:
        raise LookImportError("A look is made from a .png, or a .zip or folder of PNG pictures.")
    if not found:
        raise LookImportError(next((n for n in notes if n == GIF), "There are no PNG pictures in it."))
    pictures, area = [], 0
    for name, data in sorted(found, key=lambda item: natural_key(item[0])):
        try:
            image = pygame.image.load(io.BytesIO(data), PurePosixPath(name).name)
        except (pygame.error, ValueError) as err:
            raise LookImportError(f"Couldn't read {name} ({err}).") from None
        w, h = image.get_size()
        if w > MAX_PICTURE_SIDE or h > MAX_PICTURE_SIDE:
            raise LookImportError(f"{name} is too big ({w}x{h}; up to {MAX_PICTURE_SIDE} pixels a side).")
        area += w * h
        if area > MAX_AREA:
            raise LookImportError(TOO_BIG)
        pictures.append((name, image))
    return pictures, list(dict.fromkeys(notes))


# --- What the names and folders say ---

_FACE_NAME = re.compile(r"(?:spr_)?(?:face|portrait)_(.+)", re.IGNORECASE)


def take_faces(pictures):
    """(19f.1.5) (the other pictures, the faces among them): "face_happy.png" is the look's face
    "happy", in a form's folder ("Dark World/face_happy.png") that form's. The faces are
    {folder name or None: [(name, Surface)]}; form_faces() gives them to the forms."""
    rest, faces = [], {}
    for name, picture in pictures:
        path = PurePosixPath(name)
        match = _FACE_NAME.fullmatch(path.stem)
        if match is None:
            rest.append((name, picture))
            continue
        folder = path.parent.name or None
        face = re.sub(r"[^a-z0-9_]+", "_", match.group(1).lower()).strip("_")[:40] or "face"
        taken = {n for n, _p in faces.get(folder, [])}
        final, n = face, 2
        while final in taken:
            final, n = f"{face}_{n}", n + 1
        faces.setdefault(folder, []).append((final, picture))
    return (rest, faces) if rest else (pictures, {})   # (nothing but faces: not a look)


def form_faces(faces, forms):
    """Faces by form id: take_faces()'s folders matched with the forms' names ([{"id", "name"}]); any
    other folder's are Normal's."""
    ids = {f["name"].lower(): f["id"] for f in forms}
    out = {}
    for folder, pictures in faces.items():
        out.setdefault(ids.get(str(folder).lower()), []).extend(pictures)
    return out


@dataclass
class Meaning:
    kind: str                 # "std" (walking...), "battle" (a pose, or a ready one), "pose", or "out"
    name: str                 # the group, battle pose, pose name, or (out) why it's left out
    facing: str | None = None        # down, left, right, up, or None
    form: str | None = None          # the form's name; None: Normal
    dark: bool = False        # (DELTARUNE's names) "dark" in it


@dataclass
class Reading:
    meanings: dict            # picture name -> Meaning, or None when it says nothing (frame3.png)
    forms: list               # the forms' names, in order
    normal_name: str | None = None   # what Normal is, when the names say ("Dark World")
    notes: list = field(default_factory=list)
    character: str | None = None     # the DELTARUNE character whose names were read ("kris")


def _words(name):
    return [w for w in _WORDS.findall(PurePosixPath(name).stem.lower())]


def _plain(words: Any):
    """What ordinary words say (walk down 2, battle fight, wave), or None."""
    facing: Any = next((f for f in FACINGS if f in words), None)
    if "battle" in words or "battles" in words:
        ready = "ready" in words or any(w.endswith("ready") and w[:-5] in BATTLE_WORDS for w in words)
        found = [w[:-5] if w.endswith("ready") and w[:-5] in BATTLE_WORDS else w for w in words]
        pose = next((BATTLE_WORDS[w] for w in found if w in BATTLE_WORDS), "idle")
        if ready and pose in READY_POSES:
            pose += READY
        return Meaning("battle", pose)
    for group in ("sit", "run", "idle", "walk"):
        if any(STD_WORDS.get(w) == group for w in words):
            return Meaning("std", group, facing)
    if facing:
        return Meaning("std", "walk", facing)
    rest = [w for w in words if w not in FACINGS and w not in NOISE]
    return Meaning("pose", "_".join(rest)[:MAX_POSE_NAME], facing) if rest else None


def facing_of(name):
    """The facing a picture's name says ("walk_down_2.png": down), or None."""
    words = _words(name)
    return next((f for f in FACINGS if f in words), None)


def kind_of(name):
    """What a picture's name says it is: ("battle", pose), ("std", group) or ("pose", name),
    or None when it says nothing (frame3.png). (Its words only: understand() reads folders
    and DELTARUNE's names too.)"""
    meaning = _plain(_words(name))
    return None if meaning is None else (meaning.kind, meaning.name)


def _character(stems) -> Any:
    """The DELTARUNE character whose names these are ("kris" for spr_krisd_0, spr_krisb_act_3),
    or None: the name most of them share before a facing letter (d, l, r, u) or b."""
    counts, tokens = Counter(), set()
    for stem in stems:
        parts = stem.split("_")
        if len(parts) < 2 or parts[0] != "spr" or not parts[1].isalpha():
            continue
        token = parts[1]
        tokens.add(token)
        counts[token] += 1
        if len(token) > 2 and token[-1] in "dlrub":
            counts[token[:-1]] += 1
    if not counts:
        return None
    best = max(counts, key=lambda name: (counts[name], -len(name)))
    return best if any(best + letter in tokens for letter in "dlrub") else None


def _deltarune(stem, character):
    """What one of DELTARUNE's own names says (spr_krisd_dark_2: walking down in the Dark
    World), or None when it isn't one of that character's."""
    parts = stem.split("_")
    if len(parts) < 2 or parts[0] != "spr":
        return None
    token = parts[1]
    rest = [w for p in parts[2:] for w in _WORDS.findall(p)]
    dark = "dark" in rest
    rest = [w for w in rest if w not in ("dark", "light")]
    if token in (f"head{character}", f"{character}head"):
        return Meaning("out", "head")
    if token == character + "b":
        word = "".join(rest)
        if not word:
            return Meaning("battle", "idle", dark=dark)
        if word.endswith("ready") and BATTLE_WORDS.get(word[:-5]) in READY_POSES:
            return Meaning("battle", BATTLE_WORDS[word[:-5]] + READY, dark=dark)
        if word in BATTLE_WORDS:
            return Meaning("battle", BATTLE_WORDS[word], dark=dark)
        return Meaning("pose", "_".join(rest)[:MAX_POSE_NAME], dark=dark)
    if len(token) == len(character) + 1 and token.startswith(character) and token[-1] in "dlru":
        facing = {"d": "down", "l": "left", "r": "right", "u": "up"}[token[-1]]
        if not rest:
            return Meaning("std", "walk", facing, dark=dark)
        if rest[0] in STD_WORDS:
            return Meaning("std", STD_WORDS[rest[0]], facing, dark=dark)
        return Meaning("pose", "_".join(rest)[:MAX_POSE_NAME], facing, dark=dark)
    if token == character:
        if not rest:
            return None
        if rest[0] in STD_WORDS:
            return Meaning("std", STD_WORDS[rest[0]], dark=dark)
        return Meaning("pose", "_".join(rest)[:MAX_POSE_NAME], dark=dark)
    return None


def understand(names):
    """What a set of pictures' names and folders say (Reading)."""
    paths = [PurePosixPath(n) for n in names]
    skip = 0   # folders around everything are just packing
    while paths and all(len(p.parts) > skip + 1 for p in paths) and len({p.parts[skip] for p in paths}) == 1:
        skip += 1
    stems = [p.stem.lower() for p in paths]
    character = _character(stems)
    meanings, forms, notes = {}, [], []
    for name, path, stem in zip(names, paths, stems):
        folders = path.parts[skip:-1]
        form, words = None, []
        if folders:
            top = " ".join(folders[0].split())
            if slug(top, 40) in WORD_FOLDERS or slug(top, 40) in RESERVED or not slug(top):
                words += _WORDS.findall(top.lower())
            else:
                form = top[:MAX_FORM_NAME]
            for middle in folders[1:]:
                words += _WORDS.findall(middle.lower())
        meaning = _deltarune(stem, character) if character else None
        if meaning is None:
            meaning = _plain(words + _words(name))
        elif meaning.kind != "out" and "battle" in words and meaning.kind == "pose":
            meaning = _plain(words + _words(name)) or meaning
        if meaning is not None and form is not None and meaning.kind in ("std", "battle"):
            meaning.form = form
            if form not in forms:
                forms.append(form)
        meanings[name] = meaning
    normal_name: Any = None
    if character:
        std: Any = [m for m in meanings.values() if m is not None and m.kind == "std" and m.form is None]
        dark, light = any(m.dark for m in std), any(not m.dark for m in std)
        if dark:
            normal_name = DARK_WORLD
        if dark and light:
            m: Any
            for m in std:
                if not m.dark:
                    m.form = LIGHT_WORLD
            forms.append(LIGHT_WORLD)
        notes.append(f"Read DELTARUNE's picture names for {character.title()}"
                     + (": the Dark World pictures are Normal and the Light World ones a form (Make Normal "
                        "swaps them)." if dark and light else "."))
        heads: Any = sorted(n for n, m in meanings.items() if m is not None and m.kind == "out")
        if heads:
            notes.append(f"Left out {len(heads)} head picture{'s' if len(heads) != 1 else ''} "
                         f"({PurePosixPath(heads[0]).name}, the battle box's heads): the game has nowhere to "
                         "show them yet.")
    if len(forms) > MAX_FORMS:
        extra = forms[MAX_FORMS:]
        forms = forms[:MAX_FORMS]
        for name, meaning in meanings.items():
            if meaning is not None and meaning.form in extra:
                meanings[name] = Meaning("out", "form")
        notes.append(f"Left out the folder{'s' if len(extra) != 1 else ''} {', '.join(extra)} "
                     f"(a look can have up to {MAX_FORMS} forms).")
    return Reading(meanings, forms, normal_name, notes, character)


# --- Lining them up into one sheet ---

@dataclass
class Composed:
    sheet: object
    frame: tuple                          # the main grid's (w, h)
    cells: dict                           # name -> (col, row) on the main grid
    battle_grid: tuple | None = None             # (w, h, x, y) of the battle pictures' grid, if any
    battle_cells: dict = field(default_factory=dict)
    reading: Reading | None = None               # (17c fix 1) what the names and folders say


def _rows(groups, across):
    return [group[i:i + across] for group in groups for i in range(0, len(group), across)]


def compose(pictures, columns=8):
    """One sheet from separate pictures: every cell the size of the largest picture.
    Pictures whose names (or folders) say what they are get rows of their own: Normal's
    walking down, left, right, up first (like the template), then the rest of standing,
    running and sitting, each form's, and poses; the rest follow, `columns` to a row. Each
    stands at the bottom centre of its cell. Battle pictures go below on a grid of their own
    size, standing at the bottom left (as DELTARUNE's line up). Rows get longer when the
    sheet would be taller than MAX_SIDE. LookImportError if it can't fit."""
    reading = understand([n for n, _ in pictures])
    meaning = reading.meanings
    battle = [(n, i) for n, i in pictures if meaning[n] is not None and meaning[n].kind == "battle"]
    main = [(n, i) for n, i in pictures if meaning[n] is None or meaning[n].kind in ("std", "pose")]
    parts = []   # (groups, cell w, cell h, standard across, bottom left)
    if main:
        cw = max(image.get_width() for _, image in main)
        ch = max(image.get_height() for _, image in main)
        groups = []
        for form in [None] + reading.forms:
            for group in STANDARD:
                for facing in FACINGS:
                    groups.append([(n, i) for n, i in main if meaning[n] is not None and meaning[n].kind == "std"
                                   and meaning[n].form == form and meaning[n].name == group
                                   and (meaning[n].facing or "down") == facing])
        poses = list(dict.fromkeys(meaning[n].name for n, _ in main if meaning[n] is not None
                                   and meaning[n].kind == "pose"))
        for pose in poses:
            for facing in FACINGS + (None,):
                groups.append([(n, i) for n, i in main if meaning[n] is not None and meaning[n].kind == "pose"
                               and meaning[n].name == pose and meaning[n].facing == facing])
        rest = [(n, i) for n, i in main if meaning[n] is None]
        parts.append(([g for g in groups if g], cw, ch, 16, False, rest, columns))
    if battle:
        bw = max(image.get_width() for _, image in battle)
        bh = max(image.get_height() for _, image in battle)
        groups = [[(n, i) for n, i in battle if meaning[n].form == form and meaning[n].name == pose]
                  for form in [None] + reading.forms for pose in BATTLE_SLOTS]
        parts.append(([g for g in groups if g], bw, bh, 10, True, [], columns))
    for level in range(8):   # longer rows until it fits; then everything packed close
        layouts = []
        for groups, cw, ch, standard, left, rest, step in parts:
            widest = max(1, MAX_SIDE // cw)
            across = min(widest, standard * (level + 1)) if level < 7 else widest
            rows = _rows(groups, across) if level < 7 else _rows([sum(groups, [])], across)
            rows += _rows([rest], min(step * (level + 1), across) if level < 7 else across)
            layouts.append((rows, cw, ch, left))
        if sum(len(rows) * ch for rows, cw, ch, left in layouts) <= MAX_SIDE:
            break
    else:
        raise LookImportError(TOO_BIG)
    width = max(len(max(rows, key=len)) * cw for rows, cw, ch, left in layouts if rows)
    height = sum(len(rows) * ch for rows, cw, ch, left in layouts)
    if width > MAX_SIDE or height > MAX_SIDE:
        raise LookImportError(TOO_BIG)
    sheet = pygame.Surface((width, height), pygame.SRCALPHA)
    battle_grid: Any
    cells, battle_cells, battle_grid, frame, top = {}, {}, None, (0, 0), 0
    for rows, cw, ch, left in layouts:
        for r, row in enumerate(rows):
            for c, (name, image) in enumerate(row):
                x = c * cw + (0 if left else (cw - image.get_width()) // 2)
                sheet.blit(image, (x, top + r * ch + ch - image.get_height()))
                (battle_cells if left else cells)[name] = (c, r)
        if left:
            battle_grid = (cw, ch, 0, top)
        else:
            frame = (cw, ch)
        top += len(rows) * ch
    if not main:
        frame = battle_grid[:2]
    return Composed(sheet, frame, cells, battle_grid, battle_cells, reading)


def preset_from_names(composed):
    """What the pictures' names (and folders) fill in: {"frames": {slot: [cells]}, "poses":
    [ids], and (17c fix 1) "pose_names" {id: name}, "every" {id: one set for every facing},
    "forms" [{"id", "name"}], "normal_name" and "notes"}."""
    reading = composed.reading or understand(list(composed.cells) + list(composed.battle_cells))
    meaning = reading.meanings
    form_ids, forms = {None: NORMAL}, []
    for name in reading.forms:
        key = unique_id(name, {f["id"] for f in forms}, MAX_FORM_NAME)
        form_ids[name] = key
        forms.append({"id": key, "name": name})
    frames, poses, names, facings, left_out = {}, [], {}, {}, []
    for picture in sorted(composed.cells, key=natural_key):
        m: Any = meaning.get(picture)
        if m is not None and m.kind == "pose":
            if m.name not in names and len(poses) < MAX_POSES:
                key = unique_id(m.name, set(poses))
                poses.append(key)
                names[m.name] = key
            elif m.name not in names and m.name not in left_out:
                left_out.append(m.name)
            if m.name in names:
                facings.setdefault(names[m.name], set()).add(m.facing)
    every = {key: len(used - {None}) <= 1 for key, used in facings.items()}
    for picture in sorted(composed.cells, key=natural_key):
        m = meaning.get(picture)
        if m is None:
            continue
        if m.kind == "pose":
            if m.name not in names:
                continue
            key = names[m.name]
            slot = slot_key(NORMAL, "pose", key, "all" if every[key] else (m.facing or "down"))
        else:
            slot = slot_key(form_ids[m.form], "std", m.name, m.facing or "down")
        frames.setdefault(slot, []).append(composed.cells[picture])
    for picture in sorted(composed.battle_cells, key=natural_key):
        m = meaning[picture]
        frames.setdefault(slot_key(form_ids[m.form], "battle", m.name, "right"), []).append(
            composed.battle_cells[picture])
    notes = list(reading.notes)
    if left_out:
        notes.append(f"Left out the pose{'s' if len(left_out) != 1 else ''} {', '.join(left_out)} "
                     f"(a look can have up to {MAX_POSES}).")
    once = {}   # DELTARUNE's own Defend and Victory play once and hold their last frame
    if reading.character:
        once = {(form_ids[m.form], "battle", m.name): {"fps": None, "loop": False}
                for m in meaning.values() if m and m.kind == "battle" and m.name in ("defend", "victory")}
    return {"frames": frames, "poses": poses,
            "pose_names": {key: name.replace("_", " ").title()[:MAX_POSE_NAME] for name, key in names.items()},
            "every": every, "forms": forms, "normal_name": reading.normal_name, "notes": notes,
            "settings": once}


def slot_key(form, kind, name, facing):
    return f"{form}/{kind}/{name}/{facing}"


def split_slot(slot):
    form, kind, name, facing = slot.split("/")
    return form, kind, name, facing


def battle_label(pose):
    """A battle pose's name on screen ("Fight", and (17c fix 1) "Fight ready")."""
    if pose.endswith(READY):
        return f"{BATTLE_NAMES[pose[:-len(READY)]]} ready"
    return BATTLE_NAMES[pose]


# --- Pixels ---

def _key(colour):
    r, g, b = colour[:3]
    return int.from_bytes(bytes((r, g, b, 255)), sys.byteorder)


def cleaned(surface, colours):
    """A copy with every pixel of those colours (fully opaque) made see-through."""
    keys = {_key(c) for c in colours if c is not None}
    w, h = surface.get_size()
    pixels = array("I")
    pixels.frombytes(pygame.image.tobytes(surface, "RGBA"))
    if keys:
        for i, value in enumerate(pixels):
            if value in keys:
                pixels[i] = 0
    return pygame.image.frombytes(pixels.tobytes(), (w, h), "RGBA")


def looks_doubled(surface):
    """Whether every pixel comes in identical 2x2 blocks (art drawn at 2x)."""
    w, h = surface.get_size()
    if w < 4 or h < 4 or w % 2 or h % 2:
        return False
    half = pygame.transform.scale(surface, (w // 2, h // 2))
    back = pygame.transform.scale(half, (w, h))
    return pygame.image.tobytes(back, "RGBA") == pygame.image.tobytes(surface, "RGBA")


def is_empty(surface, rect):
    """Whether a frame of a (cleaned) sheet is all see-through."""
    data = pygame.image.tobytes(surface.subsurface(rect), "RGBA")
    return not any(data[3::4])


def visible_rect(surface, rect):
    """(17c fix 1) The part of a frame that isn't see-through (inside the frame), or None;
    and where its feet are: (Rect, x of the middle of its lowest rows)."""
    iw, ih = surface.get_size()
    rect = pygame.Rect(rect).clip(pygame.Rect(0, 0, iw, ih))
    if rect.width <= 0 or rect.height <= 0:
        return None
    w, h = rect.size
    alpha = pygame.image.tobytes(surface.subsurface(rect), "RGBA")[3::4]
    rows = [y for y in range(h) if any(alpha[y * w:(y + 1) * w])]
    if not rows:
        return None
    cols = [x for x in range(w) if any(alpha[y * w + x] for y in rows)]
    feet = [x for y in range(max(rows) - 2, max(rows) + 1) for x in range(w) if alpha[y * w + x]]
    box = pygame.Rect(min(cols), min(rows), max(cols) - min(cols) + 1, max(rows) - min(rows) + 1)
    return box, (min(feet) + max(feet) + 1) / 2


def guess_frame(w, h):
    """A frame size for a sheet: 4 across, and the number of rows that makes a frame
    about as tall as the template's (19:10), like the template and the Default look."""
    if w % 4:
        return None
    fw = w // 4
    rows = [n for n in range(1, 9) if h % n == 0]
    if not rows:
        return None
    n = min(rows, key=lambda n: abs(h / n / fw - 1.9))
    return fw, h // n


# --- Reading a look of yours back (Edit) ---

def read_look(json_path):
    """(17c) A look's .json as the importer's state: a dict for LookImporter.open(look=...).
    Raises LookImportError (NOT_GRID when its frames aren't all [col, row] cells)."""
    try:
        data: Any = json.loads(Path(json_path).read_bytes())
    except (OSError, ValueError) as err:
        raise LookImportError(f"Couldn't read that look ({err}).") from None
    if not isinstance(data, dict) or not _pair(data.get("frame_size")) or not isinstance(data.get("animations"), dict):
        raise LookImportError(NOT_GRID)
    if "directions" in data or "frames" in data:
        raise LookImportError(NOT_GRID)
    state: Any = {"name": data.get("name") if isinstance(data.get("name"), str) else "", "frames": {}, "settings": {},
                  "poses": [], "forms": [], "frame": tuple(data["frame_size"]), "half": data.get("scale") == 0.5,
                  "battle_grid": None, "keep": {k: v for k, v in data.items()
                                                if k in ("hitbox", "origin", "transparent_color", "palette",
                                                         "vessel", "parts_by")}}   # (19g.1: what a vessel is made of stays with it; 19g.2: and whose it is)
    if data.get("scale", 1) not in (1, 0.5):
        raise LookImportError(NOT_GRID)
    if isinstance(data.get("normal_name"), str):   # (19f.1.5)
        state["normal_name"] = " ".join(data["normal_name"].split())[:MAX_FORM_NAME]
    state["shared_faces"] = shared_in(data)
    state["form_poses"] = {}   # (19f.1.5) form id -> its own poses, kept as they are ("dance": {...})

    def take(form, kind: Any, its_name, its_raw):
        if not isinstance(its_raw, dict):
            its_raw = {"frames": its_raw}
        state["settings"][(form, kind, its_name)] = {"fps": its_raw.get("fps"), "loop": its_raw.get("loop", True) is not False}
        if "frames" in its_raw:
            facings = {"all" if kind != "battle" else "right": its_raw["frames"]}
        else:
            facings = {f: its_raw[f] for f in FACINGS if f in its_raw}
        for facing, refs in facings.items():
            if not isinstance(refs, list) or not all(_pair(ref) for ref in refs):
                raise LookImportError(NOT_GRID)
            if kind == "std" and facing == "all":
                for f in FACINGS:
                    state["frames"][slot_key(form, kind, its_name, f)] = [tuple(r) for r in refs]
            else:
                state["frames"][slot_key(form, kind, its_name, facing)] = [tuple(r) for r in refs]
        return "frames" in its_raw

    for name, raw in data["animations"].items():
        if name in STANDARD:
            take(NORMAL, "std", name, raw)
        elif len(state["poses"]) < MAX_POSES and isinstance(name, str):
            every = take(NORMAL, "pose", name, raw)
            state["poses"].append({"id": name, "name": name.replace("_", " ").title(), "every": every})
    battle: Any = data.get("battle")
    if isinstance(battle, dict):
        size = _pair(battle.get("frame_size")) or state["frame"]
        offset = _pair(battle.get("offset")) or (0, 0)
        state["battle_grid"] = (size[0], size[1], offset[0], offset[1])
        for pose, raw in (battle.get("animations") or {}).items():
            if pose in BATTLE_POSES:
                take(NORMAL, "battle", pose, raw)
        for action, raw in (battle.get("ready") or {}).items():   # (17c fix 1)
            if action in READY_POSES:
                take(NORMAL, "battle", action + READY, raw)
    for key, raw in list((data.get("forms") or {}).items())[:MAX_FORMS]:
        if not isinstance(raw, dict):
            continue
        state["forms"].append({"id": key, "name": str(raw.get("name") or key)[:MAX_FORM_NAME]})
        for name, anim in (raw.get("animations") or {}).items():
            if name in STANDARD:
                take(key, "std", name, anim)
            else:
                state["form_poses"].setdefault(key, {})[name] = anim
        for pose, anim in (raw.get("battle") or {}).items():
            if pose in BATTLE_POSES:
                take(key, "battle", pose, anim)
        for action, anim in (raw.get("ready") or {}).items():
            if action in READY_POSES:
                take(key, "battle", action + READY, anim)
    return state


def _pair(value: Any) -> Any:
    return value if (isinstance(value, list) and len(value) == 2
                     and all(type(v) is int and v >= 0 for v in value)) else None


# --- The importer ---

class LookImporter(SheetImporter):
    SAVE_HELP = "Make the look: it goes in your looks (UserData/sprites), ready to Choose (Ctrl+S)."
    FILES_AT = "UserData/sprites/"
    folder: Any
    world_root: Any
    source: Any
    original: pygame.Surface
    on_done: Any
    ask: Any
    pick: Any
    editing: Any
    first_name: Any
    keep: dict
    faces: dict
    form_poses: dict
    shared_faces: dict
    frames: dict
    settings: dict
    poses: list
    forms: list
    frame_w: int
    frame_h: int
    battle: Any
    doubled: bool
    half: bool
    notes: list
    normal_name: Any
    name: str
    form: str
    group: Any
    facing: str
    pose: str
    list_scroll: int
    animations: list
    typing: Any
    time: float
    _drawing: dict
    _remove: bool
    zoom: float
    scroll: list

    def __init__(self, font, small):
        super().__init__(font, small)
        self.pixel = PixelEditor(font, small)   # (18b) Draw
        self.drawn = False

    # noinspection PyMethodOverriding
    def open(self, source, on_done, ask, sheet=None, frame=None, preset=None, notes=(), folder=None,
             battle_grid=None, look=None, pick=None, editing=None, faces=None):
        """source: the picture (or the .zip or folder the sheet was made from). look: a
        look's .json to edit (17c). pick(): a picture from a file dialog, or None (for
        "Add a picture"; None: no button). editing: (18b) the look's id when look is a
        draft of it. faces: (19f.1.5) the look's own faces, by form id (form_faces()).
        Returns None, or why it can't be used."""
        source = Path(source)
        state: Any = None
        if look is not None:
            try:
                state = read_look(look)
            except LookImportError as err:
                return str(err)
            source = Path(look).with_suffix(".png")
            sheet = None
            if source.is_file():   # (19f.1.5: only the sheet; the faces under it are kept aside)
                try:
                    sheet = sheet_part(look, pygame.image.load(str(source)))
                except pygame.error:
                    sheet = None
        if sheet is None:
            try:
                if source.suffix.lower() == ".gif":
                    return GIF
                if source.suffix.lower() != ".png":
                    return "A look is made from a .png, or a .zip or folder of PNG pictures."
                if source.stat().st_size > MAX_BYTES:
                    return "That image is too large (over 16 MB)."
                sheet = pygame.image.load(str(source))
            except (OSError, pygame.error) as err:
                return f"Couldn't open that image ({err})."
        w, h = sheet.get_size()
        if w > MAX_SIDE or h > MAX_SIDE:
            return f"That image is too big ({w}x{h}; up to {MAX_SIDE} pixels a side)."
        self.folder = Path(folder) if folder is not None else USER_SPRITES_DIR
        self.world_root, self.source, self.original = self.folder.parent, source, sheet.copy()
        self.on_done, self.ask, self.pick = on_done, ask, pick
        self.editing = editing if editing is not None else Path(look).stem if look is not None else None
        if self.editing == "new":
            self.editing = None
        self.first_name = None
        self.keep = state["keep"] if state else {}
        self.faces = {}        # (19f.1.5) the look's own faces: {form id or None: [(name, Surface)]}
        self.form_poses = dict(state["form_poses"]) if state else {}   # (19f.1.5) and the forms' own poses
        self.shared_faces = dict(state["shared_faces"]) if state else {}   # (19f.1.5) form id -> whose faces it shows
        if look is not None:
            kept: Any = self.folder / f"{self.editing}.json" if self.editing else None   # (a draft has no faces: the look does)
            self.faces = read_faces(kept if kept is not None and kept.is_file() else look)
        elif faces:
            self.faces = {form: list(pictures) for form, pictures in faces.items()}
        self.drawn = look is not None and Path(look).parent == LOOK_DRAFTS   # (a draft: not saved yet)
        self.pixel.close()
        self._find_background()
        self._clean()
        self.frames = {}
        self.settings = {}
        self.poses = []      # [{"id", "name", "every"}]
        self.forms = []      # [{"id", "name"}]
        self.frame_w, self.frame_h = frame or guess_frame(w, h) or (min(64, w), min(64, h))
        self.battle = battle_grid   # (w, h, x, y) or None: the battle poses' grid
        self.doubled = looks_doubled(self.original)
        self.half = self.doubled
        self.notes = list(notes)
        self.normal_name = None   # (17c fix 1) what Normal is, when the names said ("Dark World")
        self.name = (source.stem.replace("_", " ").replace("-", " ").title()[:30]).strip() or "My Look"
        if state:
            self.frames = dict(state["frames"])
            self.settings = dict(state["settings"])
            self.poses = list(state["poses"])
            self.forms = list(state["forms"])
            self.frame_w, self.frame_h = state["frame"]
            self.battle = state["battle_grid"]
            self.half = state["half"]
            self.normal_name = state.get("normal_name") or None
            self.name = state["name"] or self.name
            self.first_name = self.name.strip()
        if preset:
            names, every = preset.get("pose_names", {}), preset.get("every", {})
            for key in preset.get("poses", [])[:MAX_POSES]:
                self.poses.append({"id": key, "name": names.get(key, key.replace("_", " ").title())[:MAX_POSE_NAME],
                                   "every": every.get(key, True)})
            self.forms += [dict(f) for f in preset.get("forms", [])][:MAX_FORMS - len(self.forms)]
            self.normal_name = preset.get("normal_name")
            for slot, cells in preset.get("frames", {}).items():
                self.frames[slot] = list(cells)
            for key, setting in preset.get("settings", {}).items():
                self.settings[tuple(key)] = dict(setting)
        self.form = NORMAL
        self.group = ("std", "walk")
        self.facing = "down"
        self.pose = "idle"   # the battle pose picked
        self.list_scroll = 0
        self.animations = []
        self.typing = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self._fit(reset=True)
        self.visible = True
        return None

    # --- (18b) Draw: the sprite maker on what's picked ---

    def update(self, dt, keys):
        if self.pixel.visible:
            self.pixel.update(dt, keys)
            return
        super().update(dt, keys)

    def draw(self, surface):
        if self.pixel.visible:
            self.pixel.draw(surface)
            return
        super().draw(surface)

    def close(self, made=None):
        self.pixel.close()
        drop_look_draft(self.draft_key)   # (made, or left without saving: either way, no draft)
        super().close(made)

    @property
    def draft_key(self):
        return self.editing or "new"

    def keep_draft(self):
        """The window is closing: a drawing not saved is kept (offered again next time)."""
        if not self.visible:
            return
        if self.pixel.visible:
            self._apply_drawing(self.pixel, self._drawing)
        if self.drawn:
            save_look_draft(self.draft_key, self.image, self.data())

    def _drawing_slots(self):
        """[(track name, label, slot)] for what's picked: every facing of it."""
        kind, name = self.group
        if kind == "battle":
            return [("right", BATTLE_SHORT[self.pose], slot_key(self.form, "battle", self.pose, "right"))]
        if kind == "pose" and self._pose(name)["every"]:
            return [("all", "Every facing", slot_key(NORMAL, "pose", name, "all"))]
        form = NORMAL if kind == "pose" else self.form
        return [(f, f.title(), slot_key(form, kind, name, f)) for f in FACINGS]

    def draw_frames(self):
        """Open the sprite maker on what's picked (every facing of it)."""
        self._stop_typing()
        battle = self.on_battle
        new_grid = None
        if battle and self.battle in (None, (self.frame_w, self.frame_h, 0, 0)) and \
                not any(split_slot(s)[1] == "battle" and c for s, c in self.frames.items()):   # (no battle poses yet)
            limit = pixellib.MAX_SIDE * (2 if self.half else 1)   # (agreed: a battle grid of its own, twice the size)
            new_grid = (min(limit, self.frame_w * 2), min(limit, self.frame_h * 2))
        gw, gh = new_grid or self._grid(battle)[:2]
        size = (gw // 2, gh // 2) if self.half else (gw, gh)
        if max(size) > pixellib.MAX_SIDE:
            self._flash(f"These frames are {size[0]}x{size[1]}: too big to draw on here (up to "
                        f"{pixellib.MAX_SIDE}x{pixellib.MAX_SIDE}).", RED)
            return
        raw, width = self._rgba(self.image), self.image.get_width()
        tracks = []
        for name, label, slot in self._drawing_slots():
            frames = []
            for cell in self.frames.get(slot, []):
                rect = self._cell_rect(cell, battle)
                canvas = pixellib.from_rgba(raw, width, (rect.x, rect.y, rect.w, rect.h)) \
                    if rect.right <= width and rect.bottom <= self.image.get_height() else pixellib.Canvas(rect.w, rect.h)
                frames.append(Frame.of(canvas.halved() if self.half else canvas, tuple(cell)))
            tracks.append(Track(name, label, frames))
        current = self.facing if self.facing in [t.name for t in tracks] else tracks[0].name
        form, kind, key = self.animation_key
        what = (BATTLE_SHORT[self.pose] + " (battle)" if battle else self._pose(key)["name"] if kind == "pose"
                else GROUP_NAMES[key])
        title = f"Drawing {what}" + (f": {self.form_name}" if self.form != NORMAL and kind != "pose" else "") + \
            f" ({self.name.strip() or 'your look'})"
        self._drawing = {"battle": battle, "new_grid": new_grid, "slots": {n: s for n, _l, s in self._drawing_slots()},
                         "rows": {f: i for i, f in enumerate(FACINGS)} if self.group == ("std", "walk") else {}}
        note = "Drawn at 2x: you draw at its own size." if self.half else None
        error = self.pixel.open(title, tracks, on_done=lambda editor: self._apply_drawing(editor, self._drawing),
                                ask=self.ask, current=current, fps=self._fps_of(form, kind, key),
                                palette=self.keep.get("palette"), kind="look", max_frames=MAX_FRAMES, note=note,
                                pick_png=self.pick, size=size)
        if error:
            self._flash(error, RED)

    @staticmethod
    def _rgba(surface):
        """A picture's pixels as RGBA bytes."""
        return bytearray(_tobytes(surface))

    def _apply_drawing(self, editor, plan):
        """Put the drawing on the sheet. Returns None, or why it can't (nothing changes then)."""
        new_grid: Any
        battle, new_grid = plan["battle"], plan["new_grid"]
        width, height = self.original.get_size()
        raw = self._rgba(self.original)
        clean = self._rgba(self.image)
        clean_w = self.image.get_width()
        grid = self._grid(battle)
        use_new = bool(new_grid) and any(f.ref is None for t in editor.tracks for f in t.frames)
        if use_new:
            grid = (new_grid[0], new_grid[1], 0, height)   # (below everything on the sheet)
        ours = set(plan["slots"].values())
        taken = []
        for slot, cells in self.frames.items():
            if slot in ours:
                continue
            on_battle = split_slot(slot)[1] == "battle"
            taken += [self._cell_rect(c, on_battle) for c in cells]
        for track in editor.tracks:
            taken += [self._cell_rect(f.ref, battle) for f in track.frames if f.ref is not None]
        out = {}
        for track in editor.tracks:
            if all(f.ref is None and f.canvas.is_empty() for f in track.frames) and not track.removed:
                continue   # (a facing opened but not drawn: it stays as it was, e.g. right mirroring left)
            cells = []
            for frame in track.frames:
                cell = frame.ref
                if cell is None:
                    found = _free_cell(grid, taken, width, height, clean, clean_w, self.image.get_height(),
                                       plan.get("rows", {}).get(track.name))   # (walking: the template's rows)
                    if found is None:
                        gw, gh, gx, gy = grid
                        rows = max(0, (height - gy) // gh)
                        new_w, new_h = max(width, gx + gw), gy + (rows + 1) * gh
                        if max(new_w, new_h) > MAX_SIDE:
                            return (f"The sheet would be too big ({new_w}x{new_h}; up to {MAX_SIDE} pixels a "
                                    "side): fewer frames, or smaller ones.")
                        raw = _grown(raw, width, height, new_w, new_h)
                        width, height = new_w, new_h
                        found = (0, rows)
                    cell = found
                    taken.append(pygame.Rect(grid[2] + cell[0] * grid[0], grid[3] + cell[1] * grid[1], grid[0], grid[1]))
                if frame.changed:
                    canvas = frame.canvas.doubled() if self.half else frame.canvas
                    gw, gh, gx, gy = grid if frame.ref is None else self._grid(battle)
                    pixellib.into_rgba(raw, width, self._kept_colours(canvas), gx + cell[0] * gw, gy + cell[1] * gh)
                cells.append(tuple(cell))
            out[plan["slots"][track.name]] = cells
        if use_new:
            self.battle = grid
        self.original = pygame.image.frombytes(bytes(raw), (width, height), "RGBA")
        for slot, cells in out.items():
            if cells:
                self.frames[slot] = cells
            else:
                self.frames.pop(slot, None)
        if editor.palette_changed or "palette" in self.keep:
            self.keep["palette"] = list(editor.palette)
        self._clean()
        self.drawn = True
        self._fit()
        self._flash("Drawn. Save makes the look (Ctrl+S).", OK)
        return None

    def _kept_colours(self, canvas):
        """The drawing, with any pixel the sheet would make see-through (its background
        colour, the template's magenta) changed by one shade so it stays."""
        gone = {MAGENTA} | ({tuple(self.background)} if self._remove and self.background else set())
        out: Any = None
        data = canvas.data
        for i in range(0, len(data), 4):
            if data[i + 3] and (data[i], data[i + 1], data[i + 2]) in gone:
                if out is None:
                    out = canvas.copy()
                g = data[i + 1]
                out.data[i + 1] = g + 1 if g < 255 else g - 1
        return out or canvas

    # --- What's picked ---

    @property
    def current(self):
        kind, name = self.group
        if kind == "battle":
            return slot_key(self.form, "battle", self.pose, "right")
        if kind == "pose" and self._pose(name)["every"]:
            return slot_key(NORMAL, "pose", name, "all")
        return slot_key(NORMAL if kind == "pose" else self.form, kind, name, self.facing)

    @current.setter
    def current(self, slot):   # (tests and the old name: "walk down" works too)
        if "/" not in slot:
            group, facing = slot.split()
            slot = slot_key(self.form, "std", group, facing)
        form, kind, name, facing = split_slot(slot)
        self.form, self.group = form, (kind, name)
        if kind == "battle":
            self.pose = name
        elif facing != "all":
            self.facing = facing

    def _pose(self, pose_id):
        return next(p for p in self.poses if p["id"] == pose_id)

    def _setting(self, form, kind, name):
        key = (form, kind, name)
        if key not in self.settings:
            self.settings[key] = {"fps": None, "loop": None}
        return self.settings[key]

    def _fps_of(self, form, kind, name):
        fps = self.settings.get((form, kind, name), {}).get("fps")
        return fps or (FPS.get(name, 6) if kind == "std" else 6)

    def _loop_of(self, form, kind, name):
        loop = self.settings.get((form, kind, name), {}).get("loop")
        if loop is None:
            return not (kind == "battle" and name in BATTLE_ONCE)
        return loop

    @property
    def animation_key(self):
        """(form, kind, name) of what's picked."""
        kind, name = self.group
        if kind == "battle":
            return self.form, "battle", self.pose
        return NORMAL if kind == "pose" else self.form, kind, name

    # --- Grids: the sheet's, and the battle poses' ---

    @property
    def on_battle(self):
        return self.group[0] == "battle"

    def _grid(self, battle=None):
        battle = self.on_battle if battle is None else battle
        if battle and self.battle is not None:
            return self.battle
        if battle:
            return self.frame_w, self.frame_h, 0, 0
        return self.frame_w, self.frame_h, 0, 0

    @property
    def cols(self):
        w, h, x, y = self._grid()
        return max(1, (self.image.get_width() - x) // w)

    @property
    def rows(self):
        w, h, x, y = self._grid()
        return max(1, (self.image.get_height() - y) // h)

    def _cell_rect(self, cell, battle=None):
        w, h, x, y = self._grid(battle)
        return pygame.Rect(x + cell[0] * w, y + cell[1] * h, w, h)

    def _cell_at(self, pos):
        if not AREA.collidepoint(pos):
            return None
        w, h, gx, gy = self._grid()
        x = (pos[0] - self.origin[0]) / self.zoom - gx
        y = (pos[1] - self.origin[1]) / self.zoom - gy
        if x < 0 or y < 0:
            return None
        cell = (int(x // w), int(y // h))
        return cell if cell[0] < self.cols and cell[1] < self.rows else None

    def cell_center(self, cell):
        """Where a frame is on screen (for tests)."""
        rect = self._cell_rect(cell)
        return round(self.origin[0] + rect.centerx * self.zoom), round(self.origin[1] + rect.centery * self.zoom)

    def _frame(self, cell, battle=None):
        rect = self._cell_rect(cell, battle)
        iw, ih = self.image.get_size()
        x, y = max(0, rect.x), max(0, rect.y)
        w, h = min(rect.right, iw) - x, min(rect.bottom, ih) - y
        if w <= 0 or h <= 0:
            return pygame.Surface((1, 1), pygame.SRCALPHA)
        return self.image.subsurface((x, y, w, h)).copy()

    def _set_size(self, axis, direction):
        step = 8 if held_shift() else 1
        iw, ih = self.image.get_size()
        if self.on_battle:
            w, h, x, y = self._grid()
            if axis == "w":
                w = max(4, min(iw, w + direction * step))
            else:
                h = max(4, min(ih, h + direction * step))
            self.battle = (w, h, x, y)
        elif axis == "w":
            self.frame_w = max(4, min(iw, self.frame_w + direction * step))
        else:
            self.frame_h = max(4, min(ih, self.frame_h + direction * step))
        self._trim()

    def _set_offset(self, axis, direction):
        step = 8 if held_shift() else 1
        w, h, x, y = self._grid(True)
        iw, ih = self.image.get_size()
        if axis == "x":
            x = max(0, min(iw - 1, x + direction * step))
        else:
            y = max(0, min(ih - 1, y + direction * step))
        self.battle = (w, h, x, y)
        self._trim()

    def _trim(self):
        """Frames that are now off their grid go."""
        for slot in list(self.frames):
            battle = split_slot(slot)[1] == "battle"
            w, h, x, y = self._grid(battle)
            cols = max(1, (self.image.get_width() - x) // w)
            rows = max(1, (self.image.get_height() - y) // h)
            self.frames[slot] = [(c, r) for c, r in self.frames[slot] if c < cols and r < rows]

    def toggle(self, cell):
        frames = self.frames.setdefault(self.current, [])
        if cell in frames:
            frames.remove(cell)
        elif len(frames) < MAX_FRAMES:
            frames.append(cell)

    # --- The picture: background, magenta, pictures added below ---

    def _find_background(self):
        w, h = self.original.get_size()
        corner = next((c for c in (self.original.get_at((i, i)) for i in range(min(w, h, 4)))
                       if tuple(c[:3]) != MAGENTA), (0, 0, 0, 0))   # (past the template's guide line)
        self.background = tuple(corner[:3]) if len(corner) < 4 or corner[3] >= 255 else None
        self._remove = self.background is not None

    @property
    def remove_background(self):
        return self._remove

    @remove_background.setter
    def remove_background(self, value):
        self._remove = bool(value)
        self._clean()
        self._fit()

    def _clean(self):
        self.image = cleaned(self.original, [MAGENTA] + ([self.background] if self._remove else []))
        self._version = getattr(self, "_version", 0) + 1   # (the zoomed picture is made again)

    def add_picture(self, path):
        """Put a picture below the sheet (for battle poses, which then use its grid)."""
        try:
            path = Path(path)
            if path.suffix.lower() != ".png" or path.stat().st_size > MAX_BYTES:
                self._flash("Add a .png (up to 16 MB) below the sheet.", RED)
                return
            picture = pygame.image.load(str(path))
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't open that picture ({err}).", RED)
            return
        w, h = self.original.get_size()
        pw, ph = picture.get_size()
        if max(w, pw) > MAX_SIDE or h + ph > MAX_SIDE:
            self._flash(f"The sheet would be too big ({max(w, pw)}x{h + ph}; up to {MAX_SIDE} pixels a side).", RED)
            return
        sheet = pygame.Surface((max(w, pw), h + ph), pygame.SRCALPHA)
        sheet.blit(self.original, (0, 0))
        corner = picture.get_at((0, 0))
        if self._remove and self.background and len(corner) >= 4 and corner[3] >= 255 \
                and tuple(corner[:3]) != self.background:
            picture = cleaned(picture, [tuple(corner[:3])])   # (its own background goes too)
        sheet.blit(picture, (0, h))
        self.original = sheet
        self._clean()
        guess = guess_frame(pw, ph) if not (pw % 5 == 0 and ph % 2 == 0) else (pw // 5, ph // 2)
        bw, bh = guess or (min(pw, 64), min(ph, 64))
        self.battle = (bw, bh, 0, h)
        self.group = ("battle", None)
        self._fit()
        self._show(pygame.Rect(0, h, pw, ph))
        self._flash(f"{path.name} is below the sheet: click its battle poses. (Its frame size is a guess: "
                    "change it above.)", OK)

    def drop(self, path):
        if self.pixel.visible:   # (18b: a picture to trace)
            self.pixel.drop(path)
        elif Path(path).suffix.lower() == ".png":
            self.add_picture(path)
        else:
            self._flash("Finish this look first (Save or Cancel), then drop the next one.", GREY)

    # --- (17c fix 1) Zoom and scroll ---

    @staticmethod
    def _view():
        """Where the sheet is shown: the sheet area, leaving room above for messages."""
        return pygame.Rect(AREA.x + 20, AREA.centery + 30 - (AREA.height - 110) // 2, AREA.width - 40,
                           AREA.height - 110)

    def _fit(self, reset=False):
        """reset: the whole sheet if its frames are big enough to see that way (whole
        times bigger, like the sheet importer), else zoomed until they're READABLE, from
        the top. Otherwise the zoom stays, and the sheet is kept in view."""
        w, h = self.image.get_size()
        view = self._view()
        if reset or not hasattr(self, "zoom"):
            fit = min(view.width / w, view.height / h, 8.0)
            zoom: Any = max(1, int(fit)) if fit >= 1 else fit
            cell: Any = min(self.frame_w, self.frame_h)
            if zoom * cell < READABLE:
                want = READABLE / cell
                zoom = next((z for z in ZOOMS if z >= want - 1e-9), ZOOMS[-1])
            self.zoom = zoom
            self.scroll = [0, 0]
        self._place()

    def _place(self):
        w, h = self.image.get_size()
        view, z = self._view(), self.zoom
        sw, sh = w * z, h * z
        self.scroll = [max(0, min(max(0, sw - view.width), self.scroll[0])),
                       max(0, min(max(0, sh - view.height), self.scroll[1]))]
        x = view.centerx - sw // 2 if sw <= view.width else view.x - self.scroll[0]
        y = view.centery - sh // 2 if sh <= view.height else view.y - self.scroll[1]
        self.origin = (round(x), round(y))

    def zoom_by(self, step, at=None):
        """One zoom step in (step > 0) or out, keeping the point at `at` (the mouse) still."""
        old = self.zoom
        new = (next((z for z in ZOOMS if z > old + 1e-9), ZOOMS[-1]) if step > 0 else
               next((z for z in reversed(ZOOMS) if z < old - 1e-9), ZOOMS[0]))
        if new == old:
            return
        view = self._view()
        at = at or view.center
        px, py = (at[0] - self.origin[0]) / old, (at[1] - self.origin[1]) / old
        self.zoom = new
        self.scroll = [view.x - (at[0] - px * new), view.y - (at[1] - py * new)]
        self._place()

    def scroll_by(self, dx, dy):
        self.scroll = [self.scroll[0] + dx, self.scroll[1] + dy]
        self._place()

    def _show(self, rect):
        """Scroll so a part of the sheet (in its pixels) is in view, if it isn't."""
        view, z = self._view(), self.zoom
        screen = pygame.Rect(round(self.origin[0] + rect.x * z), round(self.origin[1] + rect.y * z),
                             max(1, round(rect.w * z)), max(1, round(rect.h * z)))
        if view.contains(screen):
            return
        if screen.left < view.left or screen.right > view.right:
            self.scroll[0] = rect.x * z - max(0, (view.width - screen.width) // 2)
        if screen.top < view.top or screen.bottom > view.bottom:
            self.scroll[1] = rect.y * z - max(0, (view.height - screen.height) // 2)
        self._place()

    def _show_current(self):
        """Scroll to the frames of what's picked (or the battle grid, for battle poses)."""
        cells: Any = self.frames.get(self.current)
        if cells:
            self._show(self._cell_rect(cells[0]))
        elif self.on_battle and self.battle is not None:
            self._show(self._cell_rect((0, 0), True))

    # --- Names: the look's, a pose's, a form's ---

    @property
    def look_id(self):
        base = slug(self.name, 58) or "look"
        if self.editing and (base == self.editing or self.name.strip() == self.first_name):
            return self.editing   # (19g.1: "pip_2" called Pip stays itself, not the other Pip)
        if (SPRITES_DIR / f"{base}.json").exists() or (SPRITES_DIR / f"{base}.png").exists():
            base = f"{base}_yours"   # (a built-in look has that name: yours is kept apart)
        return base

    def _start_typing(self, target="name"):
        text = self.name if target == "name" else self._target_name(target)
        self.typing = {"text": text, "target": target}
        pygame.key.start_text_input()

    def _target_name(self, target):
        kind, key = target.split(":", 1)
        items = self.poses if kind == "pose" else self.forms
        return next(i["name"] for i in items if i["id"] == key)

    def _stop_typing(self, commit=True):
        typing, self.typing = self.typing, None
        if typing is None:
            return
        pygame.key.stop_text_input()
        text = " ".join(typing["text"].split())
        target = typing.get("target", "name")
        if target == "name":
            if commit and text:
                self.name = text[:30]
            return
        kind, key = target.split(":", 1)
        if commit and text:
            self._rename(kind, key, text)

    def _rename(self, kind: Any, key, text):
        limit = MAX_POSE_NAME if kind == "pose" else MAX_FORM_NAME
        text = text[:limit]
        new = slug(text, limit)
        items = self.poses if kind == "pose" else self.forms
        taken = {i["id"] for i in items if i["id"] != key}
        if not new or new in RESERVED or new in taken:
            self._flash(f"'{text}' can't be used: {', '.join(sorted(RESERVED))} are taken, and names must differ.", RED)
            return
        item = next(i for i in items if i["id"] == key)
        item["name"] = text
        if new != key:
            item["id"] = new
            for slot in list(self.frames):
                form, k, name, facing = split_slot(slot)
                if kind == "pose" and k == "pose" and name == key:
                    self.frames[slot_key(form, k, new, facing)] = self.frames.pop(slot)
                elif kind == "form" and form == key:
                    self.frames[slot_key(new, k, name, facing)] = self.frames.pop(slot)
            for old in list(self.settings):
                form, k, name = old
                if kind == "pose" and k == "pose" and name == key:
                    self.settings[(form, k, new)] = self.settings.pop(old)
                elif kind == "form" and form == key:
                    self.settings[(new, k, name)] = self.settings.pop(old)
            if kind == "pose" and self.group == ("pose", key):
                self.group = ("pose", new)
            if kind == "form" and self.form == key:
                self.form = new

    @staticmethod
    def _unique(base, taken: Any):
        base = slug(base) or "pose"
        new, n = base, 2
        while new in taken or new in RESERVED:
            new, n = f"{base}_{n}", n + 1
        return new

    def _new_pose(self, name=None, typing=True):
        if len(self.poses) >= MAX_POSES:
            self._flash(f"A look can have up to {MAX_POSES} poses.", RED)
            return
        name = name or f"Pose {len(self.poses) + 1}"
        key = self._unique(name, {p["id"] for p in self.poses})
        self.poses.append({"id": key, "name": name.replace("_", " ").title()[:MAX_POSE_NAME], "every": True})
        self.form, self.group = NORMAL, ("pose", key)
        self._scroll_to_selected()
        if typing:
            self._start_typing(f"pose:{key}")

    def _remove_pose(self, key):
        def go():
            self.poses = [p for p in self.poses if p["id"] != key]
            for slot in list(self.frames):
                if split_slot(slot)[1:3] == ("pose", key):
                    del self.frames[slot]
            self.group = ("std", "walk")
        self.ask(f"Remove the pose {self._pose(key)['name']} and its frames?", [("Remove", go), ("Cancel", None)])

    def _new_form(self):
        if len(self.forms) >= MAX_FORMS:
            self._flash(f"A look can have up to {MAX_FORMS} forms.", RED)
            return
        name = f"Form {len(self.forms) + 1}"
        key = self._unique(name, {f["id"] for f in self.forms})
        self.forms.append({"id": key, "name": name})
        self.form, self.group, self.list_scroll = key, ("std", "walk"), 0
        self._start_typing(f"form:{key}")

    def _remove_form(self, key):
        def go():
            self.forms = [f for f in self.forms if f["id"] != key]
            self.faces.pop(key, None)        # (19f.1.5)
            self.form_poses.pop(key, None)
            for slot in list(self.frames):
                if split_slot(slot)[0] == key:
                    del self.frames[slot]
            self.form, self.group = NORMAL, ("std", "walk")
        name = next(f["name"] for f in self.forms if f["id"] == key)
        self.ask(f"Remove the form {name} and its frames?", [("Remove", go), ("Cancel", None)])

    def _cycle_form(self, step):
        order = [NORMAL] + [f["id"] for f in self.forms]
        self.form = order[(order.index(self.form) + step) % len(order)]
        if self.group[0] == "pose" and self.form != NORMAL:
            self.group = ("std", "walk")
        self.list_scroll = 0
        self._show_current()

    def _make_normal(self, key):
        """(17c fix 1) A form becomes Normal, and Normal a form: walking, standing, running,
        sitting and battle poses swap over (your own poses are the whole look's, so they
        stay). The old Normal keeps the name the pictures gave it ("Dark World"), or is
        named now."""
        if self.form_poses.get(key):   # (19f.1.5: Normal's poses are the whole look's, so they can't swap)
            self._flash("This form has poses of its own, so it can't become Normal here.", RED)
            return
        promoted = next(f for f in self.forms if f["id"] == key)
        others = {f["id"] for f in self.forms if f["id"] != key}
        old_name = self.normal_name
        new_id = unique_id(old_name or f"Form {len(self.forms)}", others, MAX_FORM_NAME)
        swapped = {}
        for slot, cells in self.frames.items():
            form, kind, name, facing = split_slot(slot)
            if kind != "pose" and form in (key, NORMAL):
                slot = slot_key(NORMAL if form == key else new_id, kind, name, facing)
            swapped[slot] = cells
        self.frames = swapped
        settings = {}
        for (form, kind, name), value in self.settings.items():
            if kind != "pose" and form in (key, NORMAL):
                form = NORMAL if form == key else new_id
            settings[(form, kind, name)] = value
        self.settings = settings
        old, new = self.faces.pop(None, None), self.faces.pop(key, None)   # (19f.1.5: the faces swap too)
        self.faces.update({form: faces for form, faces in ((None, new), (new_id, old)) if faces})
        self.normal_name = promoted["name"]
        promoted["id"], promoted["name"] = new_id, (old_name or f"Form {len(self.forms)}")[:MAX_FORM_NAME]
        self.form = NORMAL
        if self.group[0] != "pose":
            self.group = ("std", "walk")
        self.list_scroll = 0
        self._flash(f"{self.normal_name} is Normal now, and {promoted['name']} a form."
                    + ("" if old_name else " Name it: type, then Enter."), OK)
        if not old_name:
            self.form = new_id
            self._start_typing(f"form:{new_id}")

    @property
    def form_name(self):
        return "Normal" if self.form == NORMAL else next(f["name"] for f in self.forms if f["id"] == self.form)

    # --- Filling and saving ---

    def fill_rows(self):
        """Walking from the rows, like the template: down, left, right, up (empty frames skipped)."""
        filled = 0
        for row, facing in enumerate(FACINGS):
            if row >= self.rows:
                break
            cells = [(c, row) for c in range(self.cols)
                     if not is_empty(self.image, self._cell_rect((c, row), False))]
            self.frames[slot_key(self.form, "std", "walk", facing)] = cells
            filled += bool(cells)
        self._flash(f"Walking filled from {filled} row{'s' if filled != 1 else ''}." if filled else
                    "The rows are empty: check the frame size.", OK if filled else RED)

    def fill_battle(self):
        """One frame for each battle pose, in the template's order (5 across), skipping empty ones."""
        filled = 0
        for i, pose in enumerate(BATTLE_POSES):
            cell = (i % 5, i // 5)
            rect = self._cell_rect(cell, True)
            if rect.right > self.image.get_width() or rect.bottom > self.image.get_height() or \
                    is_empty(self.image, rect):
                continue
            self.frames[slot_key(self.form, "battle", pose, "right")] = [cell]
            filled += 1
        self._flash(f"{filled} battle pose{'s' if filled != 1 else ''} filled in order." if filled else
                    "Those frames are empty: check the battle frame size and where it starts.",
                    OK if filled else RED)

    def _cells(self, form, kind, name, facing):
        return self.frames.get(slot_key(form, kind, name, facing), [])

    def _std(self, form):
        """A form's (or Normal's) walking, standing, running and sitting, as the .json has them."""
        out = {}
        for group in STANDARD:
            facings = {f: [list(c) for c in self._cells(form, "std", group, f)] for f in FACINGS}
            if group == "idle":   # (standing: the first walking frame of each facing unless picked)
                for f in FACINGS:
                    walk = self._cells(form, "std", "walk", f)
                    if not facings[f] and walk:
                        facings[f] = [list(walk[0])]
            facings = {f: frames for f, frames in facings.items() if frames}
            if facings:
                out[group] = dict(facings, fps=self._fps_of(form, "std", group))
                if not self._loop_of(form, "std", group):
                    out[group]["loop"] = False
        return out

    def _battle_poses(self, form, ready=False):
        """A form's (or Normal's) battle poses as the .json has them; ready=True: (17c fix
        1) its ready ones, named by their action ("fight")."""
        out = {}
        for pose in (READY_NAMES if ready else BATTLE_POSES):
            cells = self._cells(form, "battle", pose, "right")
            if cells:
                key = pose[:-len(READY)] if ready else pose
                out[key] = {"frames": [list(c) for c in cells], "fps": self._fps_of(form, "battle", pose)}
                if not self._loop_of(form, "battle", pose):
                    out[key]["loop"] = False
        return out

    def _hitbox(self):
        """(17c fix 1) When the frames are much bigger than the character (a wide pose made
        every cell wide), the box at the feet from the character itself (standing facing
        down), so it isn't wider than they are. None: the usual one does."""
        cells = self._cells(NORMAL, "std", "idle", "down") or self._cells(NORMAL, "std", "walk", "down")
        if not cells:
            return None
        found = visible_rect(self.image, self._cell_rect(cells[0], False))
        if found is None:
            return None
        body = found[0]
        usual: Any = (max(2, round(self.frame_w * 0.6)), max(2, round(self.frame_h * 0.2)))   # (sprites.py's)
        width = max(2, round(body.width * 0.8)) if usual[0] > body.width else usual[0]
        height = max(2, round(body.height * 0.2)) if self.frame_h > body.height * 1.67 else usual[1]
        return None if (width, height) == usual else [width, height]

    def _battle_origin(self):
        """(17c fix 1) Where battle frames stand: under the feet of the first Standing battle
        frame (DELTARUNE's battle pictures stand at the left of their frames), when that
        isn't the middle. None: the middle of the bottom."""
        cells: Any = next((self._cells(f, "battle", pose, "right") for f in [NORMAL] + [f["id"] for f in self.forms]
                           for pose in BATTLE_POSES if self._cells(f, "battle", pose, "right")), None)
        if not cells:
            return None
        w, h, _x, _y = self._grid(True)
        found = visible_rect(self.image, self._cell_rect(cells[0], True))
        if found is None or abs(found[1] - w / 2) <= 1:
            return None
        return [round(found[1]), h]

    def data(self):
        """The look's .json as it would be written."""
        out: dict = {"name": self.name.strip(), "frame_size": [self.frame_w, self.frame_h]}
        if self.half:
            out["scale"] = 0.5
        out.update(self.keep)
        animations = self._std(NORMAL)
        for pose in self.poses:
            key = pose["id"]
            if pose["every"]:
                cells = self._cells(NORMAL, "pose", key, "all")
                anim: Any = {"frames": [list(c) for c in cells]} if cells else None
            else:
                facings = {f: [list(c) for c in self._cells(NORMAL, "pose", key, f)] for f in FACINGS}
                facings = {f: v for f, v in facings.items() if v}
                anim = dict(facings) if facings else None
            if anim:
                anim["fps"] = self._fps_of(NORMAL, "pose", key)
                if not self._loop_of(NORMAL, "pose", key):
                    anim["loop"] = False
                animations[key] = anim
        out["animations"] = animations
        if "hitbox" not in out:
            hitbox = self._hitbox()
            if hitbox:
                out["hitbox"] = hitbox
        battle, ready = self._battle_poses(NORMAL), self._battle_poses(NORMAL, ready=True)
        forms = {}
        for form in self.forms:
            own = {"name": form["name"], "animations": self._std(form["id"])}
            poses, own_ready = self._battle_poses(form["id"]), self._battle_poses(form["id"], ready=True)
            if poses:
                own["battle"] = poses
            if own_ready:
                own["ready"] = own_ready   # (17c fix 1; older copies ignore it)
            for pose, anim in self.form_poses.get(form["id"], {}).items():   # (19f.1.5)
                own["animations"].setdefault(pose, anim)
            if own["animations"] or poses or own_ready:
                forms[form["id"]] = own
        if battle or ready or any("battle" in f or "ready" in f for f in forms.values()):
            w, h, x, y = self._grid(True)
            block: dict = {"frame_size": [w, h]}
            if (x, y) != (0, 0):
                block["offset"] = [x, y]
            origin = self._battle_origin()
            if origin:
                block["origin"] = origin   # (17c fix 1; older copies ignore it)
            block["animations"] = battle
            if ready:
                block["ready"] = ready
            out["battle"] = block
        if forms:
            out["forms"] = forms
            if self.normal_name:
                out["normal_name"] = self.normal_name   # (19f.1.5; older copies ignore it)
        return out

    def save(self):
        self._stop_typing()
        if not any(self._cells(NORMAL, "std", g, f) for g in ("walk", "idle") for f in FACINGS):
            self._flash("Pick at least one frame of walking or standing for Normal (click it on the sheet).", RED)
            return
        if not self.name.strip():
            self._flash("Give the look a name.", RED)
            return
        look = self.look_id
        if look != self.editing and ((self.folder / f"{look}.json").exists() or (self.folder / f"{look}.png").exists()):
            self.ask(f"You already have a look called {look}. Replace it?",
                     [("Replace", self._write), ("Cancel", None)])
            return
        self._write()

    def _write(self):
        look = self.look_id
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            data = self.data()
            data, image = put_in(data, self.image, self.faces)   # (19f.1.5: its faces go back under the sheet)
            for form, of in self.shared_faces.items():
                if self.faces.get(of) and not self.faces.get(form) and {form, of} <= set(data.get("forms", {})):
                    data["forms"][form]["portraits"] = of
            temp = self.folder / f"{look}.png.tmp"
            with open(temp, "wb") as file:   # (a file, so it's a PNG whatever the name ends with)
                pygame.image.save(image, file, f"{look}.png")
            temp.replace(self.folder / f"{look}.png")
            temp = self.folder / f"{look}.json.tmp"
            temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
            temp.replace(self.folder / f"{look}.json")
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't save it: {err}", RED)
            return
        self.close(look)

    def leave(self):
        self._stop_typing()
        if not any(self.frames.values()):
            self.close(None)
            return
        what = "Leave without saving your changes?" if self.editing else "Leave without making the look?"
        self.ask(what, [("Leave", lambda: self.close(None)), ("Cancel", None)])

    # --- Keys and the mouse ---

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.pixel.visible:   # (18b)
            self.pixel.handle_event(evt)
            return
        if evt.type == getattr(pygame, "MOUSEWHEEL", -1) and self.typing is None:
            pos = pygame.mouse.get_pos()
            up = int(round(getattr(evt, "precise_y", evt.y) or evt.y))
            if self._list_rect().collidepoint(pos):
                self.list_scroll = max(0, min(self._list_max(), self.list_scroll - up))
            elif AREA.collidepoint(pos):   # (17c fix 1) the sheet
                mods = pygame.key.get_mods()
                if mods & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0)):
                    if up:
                        self.zoom_by(up, pos)
                elif mods & pygame.KMOD_SHIFT:
                    self.scroll_by(-up * WHEEL_STEP, 0)
                else:
                    self.scroll_by(int(getattr(evt, "x", 0) or 0) * WHEEL_STEP, -up * WHEEL_STEP)
            return
        if evt.type == pygame.KEYDOWN and self.typing is None:
            if evt.key in (getattr(pygame, "K_EQUALS", -1), getattr(pygame, "K_PLUS", -1),
                           getattr(pygame, "K_KP_PLUS", -1)):
                self.zoom_by(1)
                return
            if evt.key in (getattr(pygame, "K_MINUS", -1), getattr(pygame, "K_KP_MINUS", -1)):
                self.zoom_by(-1)
                return
        super().handle_event(evt)

    # --- Drawing ---

    def _draw_top(self, surface):
        y = 9
        rect = pygame.Rect(8, y - 1, 250, 32)
        typing: Any = self.typing if self.typing is not None and self.typing.get("target", "name") == "name" else None
        pygame.draw.rect(surface, YELLOW if typing else WHITE if rect.collidepoint(pygame.mouse.get_pos()) else DARK,
                         rect, width=2)
        text = typing["text"] if typing else self.name
        shown = tail(self.small, text, rect.width - 20) if typing else fit_text(self.small, text, rect.width - 14)
        image = self.small.render(shown, True, WHITE)
        surface.blit(image, (rect.x + 8, rect.centery - image.get_height() // 2))
        if typing and int(self.time * 2) % 2 == 0:
            surface.fill(WHITE, (rect.x + 10 + image.get_width(), rect.y + 7, 3, rect.height - 14))
        self.hot.append(Hot(rect, self._start_typing, f"The look's name (its files: {self.FILES_AT}{self.look_id}.png "
                            "and .json). Click to change it."))
        x = rect.right + 14
        w, h, _gx, _gy = self._grid()
        battle = self.on_battle
        for axis, label in (("w", "Battle frame" if battle else "Frame"), ("h", "by")):
            tw = self._text(surface, label, (x, y + 2), YELLOW if battle and axis == "w" else GREY)
            x += tw + 6
            for sign in (-1, 1):
                r = pygame.Rect(x, y + 3, 22, 24)
                self._button(surface, r, "-" if sign < 0 else "+", lambda a=axis, s=sign: self._set_size(a, s),
                             ("The size of one battle frame (battle poses have their own grid). " if battle else
                              "The size of one frame in pixels: the image is cut into a grid of them. ")
                             + "(Shift: steps of 8.)")
                if sign < 0:
                    self._text(surface, str(w if axis == "w" else h), (x + 48, y + 2), WHITE, center=True)
                    x += 74
            x += 24
        label = "Remove background"
        tw = self._text(surface, label, (x, y + 2), GREY)
        tip = (f"Remove the background colour ({hex_of(self.background)})."
               if self.background else "The image's background is already see-through.")
        self.hot.append(Hot((x, y, tw, 30), None, tip))
        self._button(surface, (x + tw + 6, y, 56, 30), "On" if self.remove_background else "Off",
                     lambda: setattr(self, "remove_background", not self.remove_background), tip,
                     enabled=self.background is not None, active=self.remove_background)
        right = 1274
        for text, action, tip in reversed([("Cancel", self.leave, "Back without saving (Escape)."),
                                           ("Save", self.save, self.SAVE_HELP)]):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip)
            right -= width + 2

    def _draw_sheet(self, surface):
        """(17c fix 1: zoomed and scrolled, so only the part in view is drawn, on a canvas
        the size of the sheet area.)"""
        if getattr(self, "_canvas", None) is None:
            self._canvas = pygame.Surface(AREA.size)
            self._shown_key = None
        canvas, z = self._canvas, self.zoom
        canvas.fill((24, 24, 30))
        ox, oy = self.origin[0] - AREA.x, self.origin[1] - AREA.y
        iw, ih = self.image.get_size()
        x0, y0 = max(0, int(-ox / z)), max(0, int(-oy / z))
        x1, y1 = min(iw, int((AREA.width - ox) / z) + 1), min(ih, int((AREA.height - oy) / z) + 1)
        if x1 > x0 and y1 > y0:
            key = (z, x0, y0, x1, y1, self._version)
            if self._shown_key != key:
                part = self.image.subsurface((x0, y0, x1 - x0, y1 - y0))
                self._shown = pygame.transform.scale(part, (max(1, round((x1 - x0) * z)), max(1, round((y1 - y0) * z))))
                self._shown_key = key
            canvas.blit(self._shown, (round(ox + x0 * z), round(oy + y0 * z)))
        battle = self.on_battle
        w, h, gx, gy = self._grid()
        cw, ch = w * z, h * z
        left, top = ox + gx * z, oy + gy * z
        width, height = self.cols * cw, self.rows * ch
        first_c, first_r = max(0, int(-left // cw)), max(0, int(-top // ch))
        for c in range(first_c, min(self.cols, first_c + int(AREA.width // cw) + 2) + 1):
            canvas.fill(DARK, (round(left + c * cw), round(max(0, top)), 1, round(min(height, AREA.height))))
        for r in range(first_r, min(self.rows, first_r + int(AREA.height // ch) + 2) + 1):
            canvas.fill(DARK, (round(max(0, left)), round(top + r * ch), round(min(width, AREA.width)), 1))
        current = self.current
        view = canvas.get_rect()
        for slot, cells in self.frames.items():
            form, kind, name, facing = split_slot(slot)
            if (kind == "battle") != battle or form != self.form:
                continue
            mine = slot == current
            for n, cell in enumerate(cells):
                rect = self._cell_rect(cell)
                screen = pygame.Rect(round(ox + rect.x * z), round(oy + rect.y * z), max(2, round(rect.w * z)),
                                     max(2, round(rect.h * z)))
                if not view.colliderect(screen):
                    continue
                pygame.draw.rect(canvas, YELLOW if mine else GREY, screen, width=2 if mine else 1)
                if mine:
                    self._text(canvas, str(n + 1), (screen.right - 4, screen.y + 2), YELLOW, font=self.tiny, right=True)
                elif screen.width >= 18:
                    self._text(canvas, self._mark(kind, name, facing), (screen.x + 3, screen.y + 2), GREY, font=self.tiny)
        cell = self._cell_at(pygame.mouse.get_pos())
        if cell is not None:
            rect = self._cell_rect(cell)
            pygame.draw.rect(canvas, WHITE, (round(ox + rect.x * z), round(oy + rect.y * z), round(rect.w * z),
                                             round(rect.h * z)), width=1)
        hint = f"Zoom {round(z * 100)}%   Wheel: scroll   Ctrl+wheel, + and -: zoom"
        canvas.fill((24, 24, 30), (0, AREA.height - 22, self.tiny.size(hint)[0] + 12, 22))
        self._text(canvas, hint, (6, AREA.height - 20), GREY, font=self.tiny)
        surface.blit(canvas, AREA.topleft)
        self.hot.append(Hot(AREA, None, f"Click the frames of {self._what()} in the order they play; click one "
                            "again to take it out. The wheel scrolls the sheet; Ctrl+wheel (or + and -) "
                            "zooms."))

    @staticmethod
    def _mark(kind, name, facing):
        if kind == "battle":
            return BATTLE_SHORT[name][:2] + ("r" if name.endswith(READY) else "")
        if kind == "pose":
            return name[:2].title() + ("" if facing == "all" else facing[0])
        return name[0].upper() + facing[0]

    def _what(self):
        kind, name = self.group
        form = "" if self.form == NORMAL or kind == "pose" else f" ({self.form_name})"
        if kind == "battle":
            return f"the battle pose {battle_label(self.pose)}{form}"
        if kind == "pose":
            pose = self._pose(name)
            return f"the pose {pose['name']}" + ("" if pose["every"] else f" facing {self.facing}")
        return f"{GROUP_NAMES[name].lower()} facing {self.facing}{form}"

    # the list of what this form has: Walking, Standing, Running, Sitting, Battle, then poses
    def _entries(self):
        entries = [("std", g) for g in STANDARD] + [("battle", None)]
        if self.form == NORMAL:
            entries += [("pose", p["id"]) for p in self.poses] + [("add", None)]
        return entries

    @staticmethod
    def _list_rect():
        return pygame.Rect(PANEL.x, PANEL.y + 72, PANEL.width - 10, LIST_ROWS * ROW_H)

    def _list_max(self):
        return max(0, len(self._entries()) - LIST_ROWS)

    def _scroll_to_selected(self):
        entries = self._entries()
        if self.group in entries:
            index = entries.index(self.group)
            if index < self.list_scroll:
                self.list_scroll = index
            elif index >= self.list_scroll + LIST_ROWS:
                self.list_scroll = index - LIST_ROWS + 1

    def _count(self, kind: Any, name):
        form = NORMAL if kind == "pose" else self.form
        if kind == "battle":
            return sum(bool(self._cells(form, "battle", p, "right")) for p in BATTLE_SLOTS)
        return sum(len(cells) for slot, cells in self.frames.items()
                   if split_slot(slot)[:3] == (form, kind, name))

    def _draw_panel(self, surface):
        x, y = PANEL.x, PANEL.y
        width = PANEL.width - 10
        # the form
        self._text(surface, "Form", (x, y + 4), GREY)
        tip = ("Forms are other ways your look can look (an outfit, a transformation), picked in the E "
               "menu. Empty ones use Normal's.")
        self.hot.append(Hot((x, y, 50, 30), None, tip))
        self._button(surface, (x + 56, y + 3, 22, 24), "<", lambda: self._cycle_form(-1), tip,
                     enabled=bool(self.forms))
        typing: Any = self.typing if self.typing is not None and self.typing.get("target") == f"form:{self.form}" else None
        name = typing["text"] if typing else self.form_name
        box = pygame.Rect(x + 82, y, width - 82 - 30, 30)
        pygame.draw.rect(surface, YELLOW if typing else DARK, box, width=1 if not typing else 2)
        self._text(surface, tail(self.small, name, box.width - 12) if typing else fit_text(self.small, name, box.width - 12),
                   (box.x + 6, box.y + 2), YELLOW if self.form != NORMAL else WHITE)
        if self.form != NORMAL:
            self.hot.append(Hot(box, lambda: self._start_typing(f"form:{self.form}"), "Click to rename this form."))
        elif self.normal_name:
            self.hot.append(Hot(box, None, f"Normal: the {self.normal_name} pictures. Make Normal on a form swaps "
                                "them."))
        self._button(surface, (box.right + 4, y + 3, 22, 24), ">", lambda: self._cycle_form(1), tip,
                     enabled=bool(self.forms))
        y += 34   # (17c fix 1: a row of their own, with Make Normal)
        third = width // 3
        self._button(surface, (x, y, third - 4, 30), "+ Add a form", self._new_form, f"Add a form (up to {MAX_FORMS}).",
                     enabled=len(self.forms) < MAX_FORMS, font=self.tiny)
        self._button(surface, (x + third, y, third - 4, 30), "Make Normal", lambda: self._make_normal(self.form),
                     "Make this form Normal (how you look unless you pick a form), and Normal a form: walking, "
                     "standing, running, sitting and battle poses swap.", enabled=self.form != NORMAL, font=self.tiny)
        self._button(surface, (x + 2 * third, y, width - 2 * third, 30), "Remove",
                     lambda: self._remove_form(self.form), "Remove this form.", enabled=self.form != NORMAL,
                     font=self.tiny)
        # the list
        rect = self._list_rect()
        surface.fill((10, 4, 22), rect)
        pygame.draw.rect(surface, DARK, rect, width=1)
        entries = self._entries()
        for i, entry in enumerate(entries[self.list_scroll:self.list_scroll + LIST_ROWS]):
            row = pygame.Rect(rect.x + 1, rect.y + 1 + i * ROW_H, rect.width - 2, ROW_H - 1)
            kind, key = entry
            picked = entry == self.group
            if picked:
                surface.fill((60, 40, 90), row)
            if kind == "add":
                label, count, tip = "+ Add a pose", None, (f"A pose of your own (wave, dance...), played from the "
                                                           f"E menu or with /name in chat. Up to {MAX_POSES}.")
                click = self._new_pose
                enabled = len(self.poses) < MAX_POSES
            else:
                if kind == "battle":
                    label, tip = "Battle poses", "How you look in battles, facing right (each pose is optional)."
                elif kind == "std":
                    label = GROUP_NAMES[key] + ("" if key in ("walk", "idle") else "  (optional)")
                    tip = {"walk": "Walking: Rows fills it from a sheet like the template.",
                           "idle": "Standing still: walking's first frame of each facing unless you pick others.",
                           "run": "Running (holding X or Shift); walking, faster, if you pick none.",
                           "sit": "Sitting: the Sit pose in the E menu and on seats."}[key]
                else:
                    pose = self._pose(key)
                    typing: Any = self.typing if self.typing is not None and self.typing.get("target") == f"pose:{key}" else None
                    label = typing["text"] if typing else f"Pose: {pose['name']}"
                    tip = "Your own pose. Click it to pick its frames; Rename or Remove it below."
                count = self._count(kind, key)

                def click(e=entry):
                    self._pick_group(e)
                enabled = True
            color = YELLOW if picked else (WHITE if enabled else DARK)
            self._text(surface, fit_text(self.small, label, row.width - 60),
                       (row.x + 6, row.y), color)
            if count:
                self._text(surface, str(count), (row.right - 8, row.y + 2), GREY, font=self.tiny, right=True)
            self.hot.append(Hot(row, click if enabled else None, tip))
        if len(entries) > LIST_ROWS:
            self._text(surface, f"{self.list_scroll + 1}-{min(len(entries), self.list_scroll + LIST_ROWS)} of "
                       f"{len(entries)} (scroll)", (rect.right, rect.bottom + 2), GREY, font=self.tiny, right=True)
        y = rect.bottom + 22
        y = self._draw_details(surface, x, y, width)
        # speed, clear, 2x
        form, kind, name = self.animation_key
        fps: float = self._fps_of(form, kind, name)
        tw = self._text(surface, "Speed", (x, y + 2), GREY)
        tip = "Frames a second for what's picked."
        self.hot.append(Hot((x, y, tw, 30), None, tip))
        bx = x + tw + 10
        self._button(surface, (bx, y + 3, 22, 24), "-", lambda: self._fps(-1), tip)
        self._text(surface, f"{fps:g} fps", (bx + 62, y + 2), WHITE, center=True)
        self._button(surface, (bx + 104, y + 3, 22, 24), "+", lambda: self._fps(1), tip)
        self._button(surface, (PANEL.right - 84, y, 76, 30), "Clear", lambda: self.frames.pop(self.current, None),
                     "Take every frame out of what's picked.", enabled=bool(self.frames.get(self.current)))
        self._button(surface, (PANEL.right - 164, y, 76, 30), "Draw", self.draw_frames,
                     "Draw what's picked, every facing of it, pixel by pixel (the sprite maker). New frames go "
                     "in empty spots on the sheet.", active=not any(self.frames.values()))
        y += 36
        tw = self._text(surface, "Drawn at 2x", (x, y + 2), GREY)
        tip = ("For art drawn doubled (every pixel a 2x2 block): shows it at half size, like everyone else."
               + (" This sheet looks drawn that way." if self.doubled else ""))
        self.hot.append(Hot((x, y, tw, 30), None, tip))
        self._button(surface, (x + tw + 10, y, 56, 30), "On" if self.half else "Off",
                     lambda: setattr(self, "half", not self.half), tip, active=self.half)
        if self.doubled:
            self._text(surface, "(it looks doubled)", (x + tw + 76, y + 4), GREY, font=self.tiny)
        y += 38
        # the preview
        box = pygame.Rect(x, y, width, 100)
        surface.fill((10, 4, 22), box)
        pygame.draw.rect(surface, DARK, box, width=1)
        frames = self.frames.get(self.current) or []
        if frames:
            anim_loop = self._loop_of(form, kind, name)
            index = int(self.time * fps)
            index = index % len(frames) if anim_loop else min(index % (len(frames) + 4), len(frames) - 1)
            image = self._frame(frames[index])
            if self.half:
                image = pygame.transform.scale(image, (max(1, image.get_width() // 2), max(1, image.get_height() // 2)))
            scale = max(1, min(6, int(min((box.width - 20) / image.get_width(), (box.height - 12) / image.get_height()))))
            big = pygame.transform.scale(image, (image.get_width() * scale, image.get_height() * scale))
            surface.blit(big, (box.centerx - big.get_width() // 2, box.bottom - 6 - big.get_height()))
        else:
            self._text(surface, "Its frames play here", (box.centerx, box.centery - 10), GREY, center=True)
        y = box.bottom + 6
        notes = [] if any(self.frames.values()) else \
            ["Pick something in the list, then click its frames on the sheet; click one again to take it out."]
        gw, gh, gx, gy = self._grid()
        iw, ih = self.image.get_size()
        if self.on_battle:
            uneven = (ih - gy) % gh
        else:   # (17c fix 1: a battle grid below may be wider than the rest)
            below = self.battle[3] if self.battle is not None and self.battle[3] > 0 else ih
            uneven = (iw % gw if below == ih else 0) or below % gh
        if uneven:
            notes.append("The image isn't a whole number of frames: check the frame size.")
        notes += self.notes[:4]
        for text in notes:
            for line in wrap_text(self.tiny, text, PANEL.width - 12):
                if y > PANEL.bottom - 16:
                    break
                self._text(surface, line, (x, y), GREY, font=self.tiny)
                y += 17
            y += 3

    def _pick_group(self, entry):
        self._stop_typing()
        self.group = entry
        if entry[0] == "battle" and self.battle is None:
            self.battle = (self.frame_w, self.frame_h, 0, 0)
        self._show_current()

    def _pick_facing(self, facing):
        self.facing = facing
        self._show_current()

    def _pick_pose(self, pose):
        self.pose = pose
        self._show_current()

    def _fps(self, direction):
        form, kind, name = self.animation_key
        setting = self._setting(form, kind, name)
        setting["fps"] = max(1, min(30, self._fps_of(form, kind, name) + direction))

    def _toggle_loop(self):
        form, kind, name = self.animation_key
        self._setting(form, kind, name)["loop"] = not self._loop_of(form, kind, name)

    def _toggle_every(self, key):
        pose = self._pose(key)
        pose["every"] = not pose["every"]

    def _draw_details(self, surface, x, y, width):
        kind, name = self.group
        if kind == "battle":
            per_row, cell_w = 5, width // 5
            for i, pose in enumerate(BATTLE_POSES):
                count = len(self._cells(self.form, "battle", pose, "right"))
                rect = (x + (i % per_row) * cell_w, y + (i // per_row) * 34, cell_w - 4, 30)
                self._button(surface, rect, BATTLE_SHORT[pose] + (f" {count}" if count else ""),
                             lambda p=pose: self._pick_pose(p), _BATTLE_HELP[pose], active=pose == self.pose,
                             font=self.tiny)
            y += 68
            tw = self._text(surface, "Ready", (x, y + 6), GREY, font=self.tiny)   # (17c fix 1)
            tip = ("A ready picture (optional): held from choosing the action until it plays, like "
                   "DELTARUNE's. Without one you stand.")
            self.hot.append(Hot((x, y, tw, 30), None, tip))
            ready_w = (width - tw - 8) // len(READY_NAMES)
            for i, pose in enumerate(READY_NAMES):
                count = len(self._cells(self.form, "battle", pose, "right"))
                rect = (x + tw + 8 + i * ready_w, y, ready_w - 4, 30)
                self._button(surface, rect, BATTLE_SHORT[pose] + (f" {count}" if count else ""),
                             lambda p=pose: self._pick_pose(p), _BATTLE_HELP[pose], active=pose == self.pose,
                             font=self.tiny)
            y += 38
            w, h, gx, gy = self._grid(True)
            tw = self._text(surface, "Starts at", (x, y + 2), GREY)
            tip = "Where the battle poses' grid starts on the sheet, in pixels (Shift: steps of 8)."
            self.hot.append(Hot((x, y, tw, 30), None, tip))
            bx = x + tw + 8
            for axis, value in (("x", gx), ("y", gy)):
                lw = self._text(surface, axis, (bx, y + 2), GREY)
                bx += lw + 4
                self._button(surface, (bx, y + 3, 22, 24), "-", lambda a=axis: self._set_offset(a, -1), tip)
                self._text(surface, str(value), (bx + 44, y + 2), WHITE, center=True)
                self._button(surface, (bx + 66, y + 3, 22, 24), "+", lambda a=axis: self._set_offset(a, 1), tip)
                bx += 96
            y += 34
            loop = self._loop_of(self.form, "battle", self.pose)
            half = width // 2
            self._button(surface, (x, y, half - 4, 30), "Repeats" if loop else "Plays once", self._toggle_loop,
                         "Whether this pose repeats or plays once and holds its last frame.")
            self._button(surface, (x + half, y, half - 4, 30), "Fill in order", self.fill_battle,
                         "One frame for each pose, in the battle template's order: Stand, Intro, Fight, ACT, "
                         "Magic, then Item, Defend, Hurt, Down, Win (empty frames are skipped).")
            y += 34
            if self.pick is not None:
                self._button(surface, (x, y, width - 4, 30), "Add a picture below...", self._add_picked,
                             "Put a picture of battle poses below the sheet, like battle_template.png (or drop "
                             "a .png on this window).")
                y += 34
            return y + 6
        if kind == "pose":
            pose = self._pose(name)
            half = width // 2
            self._button(surface, (x, y, half - 4, 30), "Every facing" if pose["every"] else "Four facings",
                         lambda: self._toggle_every(name),
                         "Every facing: one set of frames whichever way you face. Four facings: its own frames "
                         "for down, left, right and up (right mirrors left if it's empty).")
            loop = self._loop_of(NORMAL, "pose", name)
            self._button(surface, (x + half, y, half - 4, 30), "Repeats" if loop else "Plays once", self._toggle_loop,
                         "Repeats until you move (like sitting), or plays once and holds its last frame (like a "
                         "wave).")
            y += 34
            self._button(surface, (x, y, half - 4, 30), "Rename", lambda: self._start_typing(f"pose:{name}"),
                         "Rename this pose (its name in the E menu and /name in chat).")
            self._button(surface, (x + half, y, half - 4, 30), "Remove", lambda: self._remove_pose(name),
                         "Remove this pose and its frames.")
            y += 36
            if pose["every"]:
                return y + 2
        cell_w = width // 4
        form = NORMAL if kind == "pose" else self.form
        for i, facing in enumerate(FACINGS):
            count = len(self._cells(form, kind, name, facing))
            tip = f"Facing {facing}: click its frames in the order they play." + \
                (" Left and right fill in for each other (mirrored)." if facing in ("left", "right") else "")
            self._button(surface, (x + i * cell_w, y, cell_w - 4, 30), f"{facing.title()}{f' {count}' if count else ''}",
                         lambda f=facing: self._pick_facing(f), tip, active=facing == self.facing)
        y += 36
        if kind == "std" and name == "walk":
            self._button(surface, (x, y, width, 30), "Rows: down, left, right, up", self.fill_rows,
                         "Fill walking from the sheet's rows, like the template: down, left, right, up, "
                         "each row left to right (empty frames are skipped).")
            y += 36
        return y + 2

    def _add_picked(self):
        path = self.pick() if self.pick is not None else None
        if path:
            self.add_picture(path)


_BATTLE_HELP = {
    "idle": "Standing in a battle (the whole battle, repeating). Every pose you leave empty uses this one.",
    "intro": "When the battle starts (once), like drawing your weapon.",
    "fight": "When you attack (FIGHT).",
    "act": "When you ACT, and when you Spare.",
    "magic": "When you cast a spell.",
    "item": "When you use an item.",
    "defend": "While you defend (until your next turn).",
    "hurt": "When you're hit.",
    "down": "While your HP is 0.",
    "victory": "When the battle is won (held until it ends).",
    "fight_ready": "Held from choosing FIGHT until you strike (through the attack bar). Optional.",
    "act_ready": "Held from choosing ACT or Spare until it happens. Optional.",
    "magic_ready": "Held from choosing a spell until it's cast. Optional.",
    "item_ready": "Held from choosing an item until it's used. Optional.",
}


# --- (18b) Helpers for Draw ---

def _tobytes(surface):
    return (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(surface, "RGBA")


def _free_cell(grid, taken, width, height, clean, clean_w, clean_h, row=None):
    """An empty spot on a grid: not used by any frame, and see-through on the sheet (in that
    row first, when there's one). None: none."""
    gw, gh, gx, gy = grid
    cols, rows = max(0, (width - gx) // gw), max(0, (height - gy) // gh)
    order = ([row] if row is not None and row < rows else []) + [r for r in range(rows) if r != row]
    for r in order:
        for c in range(cols):
            rect = pygame.Rect(gx + c * gw, gy + r * gh, gw, gh)
            if any(rect.colliderect(t) for t in taken):
                continue
            if rect.right <= clean_w and rect.bottom <= clean_h and \
                    not pixellib.from_rgba(clean, clean_w, (rect.x, rect.y, gw, gh)).is_empty():
                continue
            return c, r
    return None


def _grown(raw, width, height, new_w, new_h):
    out = bytearray(new_w * new_h * 4)
    for y in range(height):
        out[y * new_w * 4:y * new_w * 4 + width * 4] = raw[y * width * 4:(y + 1) * width * 4]
    return out


def _draft_paths(key):
    return LOOK_DRAFTS / f"{key}.json", LOOK_DRAFTS / f"{key}.png"


def save_look_draft(key, image, data):
    """(18b) A look being drawn, kept when the window closes (a look's .json and .png)."""
    json_path, png_path = _draft_paths(key)
    try:
        LOOK_DRAFTS.mkdir(parents=True, exist_ok=True)
        temp = png_path.with_name(png_path.name + ".tmp")
        with open(temp, "wb") as file:
            pygame.image.save(image, file, png_path.name)
        temp.replace(png_path)
        temp = json_path.with_name(json_path.name + ".tmp")
        temp.write_text(json.dumps(dict(data, draft_saved=time.time()), indent=4) + "\n", encoding="utf-8")
        temp.replace(json_path)
    except (OSError, pygame.error) as err:
        print(f"[looks] couldn't keep a draft: {err}")


def find_look_draft(key, look_json=None):
    """(json path, when) of a drawing not saved, newer than the look (look_json), or None."""
    json_path, png_path = _draft_paths(key)
    try:
        when = json.loads(json_path.read_bytes()).get("draft_saved")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(when, (int, float)) or not png_path.is_file():
        return None
    try:
        if look_json is not None and Path(look_json).stat().st_mtime >= when:
            return None
    except OSError:
        pass
    return json_path, when


def drop_look_draft(key):
    for path in _draft_paths(key):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
