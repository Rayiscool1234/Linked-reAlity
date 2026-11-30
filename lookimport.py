"""(17b fix 1) Making a character's look from pictures: one sheet (a .png), or separate
pictures in a .zip or a folder. The result is an ordinary look (UserData/sprites/<id>.png
and .json, the format sprites.py reads), so the gallery, Make Own, servers and exports
treat it like any other.

    pictures, notes = read_pictures(path)          # a .zip or folder of PNGs (LookImportError: why not)
    sheet, frame, cells = compose(pictures)        # one sheet, a cell per picture
    preset = preset_from_names(cells)              # {"walk down": [(c, r), ...], ...} from the names
    importer = LookImporter(font, small)
    error = importer.open(path, on_done, ask, sheet=..., frame=..., preset=..., notes=...)

In the importer you set the frame size and click the frames of walking, standing (idle)
and sitting for each facing. "Rows" fills walking from a sheet laid out like the template
(rows: down, left, right, up). Idle is the first walking frame of each facing unless you
pick others; a missing right is left mirrored (sprites.py), and a missing facing falls back
to down. "Drawn at 2x" (ticked by itself when every pixel comes in 2x2 blocks) shows art
drawn doubled at half size. The background colour (the top-left pixel, or the first one
inside the template's guide line) can be removed, and the template's magenta guide lines
(#ff00ff) always are.

Pictures from a .zip or folder: PNGs only, at most MAX_PICTURES, each at most
MAX_PICTURE_SIDE a side, MAX_UNPACKED bytes in all; a .zip is read with the same checks as
every import (patternlib.safe_members), and nothing in it is written anywhere: the only
files made are the finished look's.
"""
import io
import json
import re
import sys
from array import array
from pathlib import Path, PurePosixPath

import pygame

import patternlib
from editorkit import DARK, OK, RED, Hot
from importer import GIF
from paths import SPRITES_DIR, USER_SPRITES_DIR
from sheetimport import AREA, MAX_BYTES, MAX_SIDE, PANEL, SheetImporter
from ui import GREY, WHITE, YELLOW, wrap_text

MAX_PICTURES = 64
MAX_PICTURE_SIDE = 512
MAX_UNPACKED = 32 * 1024 * 1024
MAGENTA = (255, 0, 255)
FACINGS = ("down", "left", "right", "up")
GROUPS = ("walk", "idle", "sit")
GROUP_NAMES = {"walk": "Walking", "idle": "Standing", "sit": "Sitting"}
SLOTS = tuple(f"{group} {facing}" for group in GROUPS for facing in FACINGS)
TOO_MANY = f"That's more than {MAX_PICTURES} pictures (the most a look can be made from)."
TOO_LARGE = "Those pictures are too large together (the most is 32 MB)."
_DIGITS = re.compile(r"(\d+)")
_WORDS = re.compile(r"[a-z]+")


class LookImportError(Exception):
    """Pictures that can't be made into a look (the message says why)."""


def natural_key(name):
    """Sorts the way people count: frame2 before frame10."""
    return [int(part) if part.isdigit() else part.lower() for part in _DIGITS.split(name)]


# --- Reading separate pictures ---

def read_pictures(path):
    """[(name, Surface)] in counting order, and notes (what was left out). path: a .zip
    or a folder. Raises LookImportError."""
    path = Path(path)
    found, notes, total = [], [], 0
    if path.is_dir():
        files = sorted(p for p in path.iterdir() if p.is_file() and not p.name.startswith("."))
        if not any(p.suffix.lower() == ".png" for p in files):
            subs = [p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")]
            if len(subs) == 1:
                files = sorted(p for p in subs[0].iterdir() if p.is_file() and not p.name.startswith("."))
        for file in files:
            suffix = file.suffix.lower()
            if suffix != ".png":
                notes.append(GIF if suffix == ".gif" else f"Left out {file.name} (only PNG pictures are used).")
                continue
            if len(found) >= MAX_PICTURES:
                raise LookImportError(TOO_MANY)
            size = file.stat().st_size
            if size > MAX_BYTES:
                raise LookImportError(f"{file.name} is too large (over 16 MB).")
            total += size
            if total > MAX_UNPACKED:
                raise LookImportError(TOO_LARGE)
            found.append((file.name, file.read_bytes()))
    elif path.suffix.lower() == ".zip":
        import zipfile
        try:
            with zipfile.ZipFile(path) as archive:
                for member, name, parts, suffix in patternlib.safe_members(archive, LookImportError,
                                                                          max_files=MAX_PICTURES * 3):
                    if suffix != ".png":
                        notes.append(GIF if suffix == ".gif" else f"Left out {name} (only PNG pictures are used).")
                        continue
                    if len(found) >= MAX_PICTURES:
                        raise LookImportError(TOO_MANY)
                    if total + min(member.file_size, MAX_BYTES) > MAX_UNPACKED:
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
    pictures = []
    for name, data in sorted(found, key=lambda item: natural_key(item[0])):
        try:
            image = pygame.image.load(io.BytesIO(data), name)
        except (pygame.error, ValueError) as err:
            raise LookImportError(f"Couldn't read {name} ({err}).") from None
        w, h = image.get_size()
        if w > MAX_PICTURE_SIDE or h > MAX_PICTURE_SIDE:
            raise LookImportError(f"{name} is too big ({w}x{h}; up to {MAX_PICTURE_SIDE} pixels a side).")
        pictures.append((name, image))
    return pictures, list(dict.fromkeys(notes))


def facing_of(name):
    """The facing a picture's name says ("walk_down_2.png": down), or None."""
    words = _WORDS.findall(PurePosixPath(name).stem.lower())
    return next((f for f in FACINGS if f in words), None)


def group_of(name):
    words = _WORDS.findall(PurePosixPath(name).stem.lower())
    return "sit" if "sit" in words else "idle" if ("idle" in words or "stand" in words) else "walk"


def compose(pictures, columns=8):
    """One sheet from separate pictures: every cell the size of the largest picture, each
    picture standing at the bottom centre of its cell. Pictures whose names say a facing
    get a row per facing (down, left, right, up, like the template); the rest follow,
    `columns` to a row. Returns (sheet, (w, h), {name: (col, row)}); LookImportError if
    the sheet would be too big."""
    cw = max(image.get_width() for _, image in pictures)
    ch = max(image.get_height() for _, image in pictures)
    across = max(1, min(16, MAX_SIDE // cw))
    rows = []
    for facing in FACINGS:
        for group in GROUPS:
            row = [(n, i) for n, i in pictures if facing_of(n) == facing and group_of(n) == group]
            rows += [row[i:i + across] for i in range(0, len(row), across)]
    rest = [(n, i) for n, i in pictures if facing_of(n) is None]
    step = min(columns, across)
    rows += [rest[i:i + step] for i in range(0, len(rest), step)]
    width = max(len(row) for row in rows)
    if ch * len(rows) > MAX_SIDE:
        raise LookImportError(f"Those pictures are too big to line up into one sheet ({cw}x{ch} each); "
                              "make them smaller, or make the sheet yourself.")
    sheet = pygame.Surface((cw * width, ch * len(rows)), pygame.SRCALPHA)
    cells = {}
    for r, row in enumerate(rows):
        for c, (name, image) in enumerate(row):
            sheet.blit(image, (c * cw + (cw - image.get_width()) // 2, r * ch + ch - image.get_height()))
            cells[name] = (c, r)
    return sheet, (cw, ch), cells


def preset_from_names(cells):
    """{slot: [(col, row)...]} for pictures whose names say a facing, in counting order."""
    preset = {}
    for name in sorted(cells, key=natural_key):
        facing = facing_of(name)
        if facing is not None:
            preset.setdefault(f"{group_of(name)} {facing}", []).append(cells[name])
    return preset


# --- Pixels ---

def _key(colour):
    r, g, b = colour[:3]
    value = bytes((r, g, b, 255))
    return int.from_bytes(value, sys.byteorder)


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


# --- The importer ---

class LookImporter(SheetImporter):
    SAVE_HELP = "Make the look: it goes in your looks (UserData/sprites), ready to Choose (Ctrl+S)."
    FILES_AT = "UserData/sprites/"

    def open(self, source, on_done, ask, sheet=None, frame=None, preset=None, notes=(), folder=None):
        """source: the picture (or the .zip or folder the sheet was made from). Returns
        None, or why it can't be used (nothing opens then)."""
        source = Path(source)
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
        self.on_done, self.ask = on_done, ask
        corner = next((c for c in (sheet.get_at((i, i)) for i in range(min(w, h, 4)))
                       if tuple(c[:3]) != MAGENTA), (0, 0, 0, 0))   # (past the template's guide line)
        self.background = tuple(corner[:3]) if len(corner) < 4 or corner[3] >= 255 else None
        self._remove = self.background is not None
        self._clean()
        self.animations = list(SLOTS)
        self.current = "walk down"
        self.frames = {slot: list((preset or {}).get(slot, [])) for slot in SLOTS}
        self.fps = {slot: 6 for slot in SLOTS}
        self.group_fps = {"walk": 6, "idle": 2, "sit": 2}
        self.frame_w, self.frame_h = frame or guess_frame(w, h) or (min(64, w), min(64, h))
        self.doubled = looks_doubled(self.original)
        self.half = self.doubled
        self.notes = list(notes)
        self.name = (source.stem.replace("_", " ").replace("-", " ").title()[:30]).strip() or "My Look"
        self.typing = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self._fit()
        self.visible = True
        return None

    # (the background switch in the top bar sets this; the sheet shown follows)
    @property
    def remove_background(self):
        return self._remove

    @remove_background.setter
    def remove_background(self, value):
        self._remove = bool(value)
        self._clean()
        self._fit()

    def _fit(self):
        """Like the sheet importer's, leaving room above the sheet for messages."""
        w, h = self.image.get_size()
        zoom = min((AREA.width - 40) / w, (AREA.height - 110) / h, 8.0)
        self.zoom = max(1, int(zoom)) if zoom >= 1 else zoom
        self.shown = pygame.transform.scale(self.image, (max(1, round(w * self.zoom)), max(1, round(h * self.zoom))))
        self.origin = (AREA.centerx - self.shown.get_width() // 2,
                       AREA.centery + 30 - self.shown.get_height() // 2)

    def _clean(self):
        self.image = cleaned(self.original, [MAGENTA] + ([self.background] if self._remove else []))

    @property
    def look_id(self):
        base = re.sub(r"[^a-z0-9]+", "_", self.name.lower()).strip("_")[:58] or "look"
        if (SPRITES_DIR / f"{base}.json").exists() or (SPRITES_DIR / f"{base}.png").exists():
            base = f"{base}_yours"   # (a built-in look has that name: yours is kept apart)
        return base

    @property
    def group(self):
        return self.current.split()[0]

    def _label(self, slot):
        group, facing = slot.split()
        return group[0].upper() + facing[0]

    def _fps(self, direction):
        self.group_fps[self.group] = max(1, min(30, self.group_fps[self.group] + direction))

    def fill_rows(self):
        """Walking from the rows, like the template: down, left, right, up (empty frames skipped)."""
        filled = 0
        for row, facing in enumerate(FACINGS):
            if row >= self.rows:
                break
            cells = [(c, row) for c in range(self.cols)
                     if not is_empty(self.image, (c * self.frame_w, row * self.frame_h, self.frame_w, self.frame_h))]
            self.frames[f"walk {facing}"] = cells
            filled += bool(cells)
        self._flash(f"Walking filled from {filled} row{'s' if filled != 1 else ''}." if filled else
                    "The rows are empty: check the frame size.", OK if filled else RED)

    def save(self):
        self._stop_typing()
        if not any(self.frames[f"{g} {f}"] for g in ("walk", "idle") for f in FACINGS):
            self._flash("Pick at least one frame of walking or standing (click it on the sheet).", RED)
            return
        if not self.name.strip():
            self._flash("Give the look a name.", RED)
            return
        look = self.look_id
        if (self.folder / f"{look}.json").exists() or (self.folder / f"{look}.png").exists():
            self.ask(f"You already have a look called {look}. Replace it?",
                     [("Replace", self._write), ("Cancel", None)])
            return
        self._write()

    def data(self):
        """The look's .json as it would be written."""
        out = {"name": self.name.strip(), "frame_size": [self.frame_w, self.frame_h]}
        if self.half:
            out["scale"] = 0.5
        animations = {}
        for group in GROUPS:
            facings = {f: [[c, r] for c, r in self.frames[f"{group} {f}"]] for f in FACINGS}
            if group == "idle":   # (idle: the first walking frame of each facing unless picked)
                for f in FACINGS:
                    walk = self.frames[f"walk {f}"]
                    if not facings[f] and walk:
                        facings[f] = [list(walk[0])]
            facings = {f: frames for f, frames in facings.items() if frames}
            if facings:
                animations[group] = dict(facings, fps=self.group_fps[group])
        out["animations"] = animations
        return out

    def _write(self):
        look = self.look_id
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temp = self.folder / f"{look}.png.tmp"
            with open(temp, "wb") as file:   # (a file, so it's a PNG whatever the name ends with)
                pygame.image.save(self.image, file, f"{look}.png")
            temp.replace(self.folder / f"{look}.png")
            temp = self.folder / f"{look}.json.tmp"
            temp.write_text(json.dumps(self.data(), indent=4) + "\n", encoding="utf-8")
            temp.replace(self.folder / f"{look}.json")
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't save it: {err}", RED)
            return
        self.close(look)

    def drop(self, path):
        self._flash("Finish this look first (Save or Cancel), then drop the next one.", GREY)

    # --- Drawing the panel: walking, standing and sitting, each facing ---

    def _draw_panel(self, surface):
        x, y = PANEL.x, PANEL.y
        self._text(surface, "Click its frames", (x, y), YELLOW)
        y += 30
        width = (PANEL.width - 10) // 4
        for group in GROUPS:
            note = {"walk": "  (Right is optional: it mirrors Left)"}.get(group, "  (optional)")
            self._text(surface, GROUP_NAMES[group] + note, (x, y), GREY, font=self.tiny)
            y += 20
            for i, facing in enumerate(FACINGS):
                slot = f"{group} {facing}"
                count = len(self.frames[slot])
                rect = (x + i * width, y, width - 4, 30)
                help = (f"{GROUP_NAMES[group]} facing {facing}: click its frames in the order they play."
                        + (" Standing uses walking's first frame if you pick none." if group == "idle" else "")
                        + (" Left and right fill in for each other (mirrored)." if facing in ("left", "right") else ""))
                self._button(surface, rect, f"{facing.title()}{f' {count}' if count else ''}",
                             lambda s=slot: setattr(self, "current", s), help, active=slot == self.current)
            y += 38
        self._button(surface, (x, y, PANEL.width - 10, 30), "Rows: down, left, right, up", self.fill_rows,
                     "Fill walking from the sheet's rows, like the template: down, left, right, up, "
                     "each row left to right (empty frames are skipped).")
        y += 40
        w = self._text(surface, "Speed", (x, y + 2), GREY)
        help = f"Frames a second for {GROUP_NAMES[self.group].lower()}."
        self.hot.append(Hot((x, y, w, 30), None, help))
        bx = x + w + 12
        self._button(surface, (bx, y + 3, 22, 24), "-", lambda: self._fps(-1), help)
        self._text(surface, f"{self.group_fps[self.group]} fps", (bx + 70, y + 2), WHITE, center=True)
        self._button(surface, (bx + 118, y + 3, 22, 24), "+", lambda: self._fps(1), help)
        self._button(surface, (PANEL.right - 92, y, 84, 30), "Clear", lambda: self.frames[self.current].clear(),
                     f"Take every frame out of {self.current}.", enabled=bool(self.frames[self.current]))
        y += 40
        w = self._text(surface, "Drawn at 2x", (x, y + 2), GREY)
        help = ("For art drawn doubled (every pixel a 2x2 block): shows it at half size, like everyone else."
                + (" This sheet looks drawn that way." if self.doubled else ""))
        self.hot.append(Hot((x, y, w, 30), None, help))
        self._button(surface, (x + w + 10, y, 56, 30), "On" if self.half else "Off",
                     lambda: setattr(self, "half", not self.half), help, active=self.half)
        if self.doubled:
            self._text(surface, "(it looks doubled)", (x + w + 76, y + 4), GREY, font=self.tiny)
        y += 40
        box = pygame.Rect(x, y, PANEL.width - 10, 150)
        surface.fill((10, 4, 22), box)
        pygame.draw.rect(surface, DARK, box, width=1)
        frames = self.frames[self.current] or self._shown_frames()
        if frames:
            index = int(self.time * self.group_fps[self.group]) % len(frames)
            image = self._frame(frames[index])
            if self.half:
                image = pygame.transform.scale(image, (max(1, image.get_width() // 2), max(1, image.get_height() // 2)))
            scale = max(1, min(6, int(min((box.width - 20) / image.get_width(), (box.height - 20) / image.get_height()))))
            big = pygame.transform.scale(image, (image.get_width() * scale, image.get_height() * scale))
            surface.blit(big, (box.centerx - big.get_width() // 2, box.bottom - 10 - big.get_height()))
        else:
            self._text(surface, "Its frames play here", (box.centerx, box.centery - 10), GREY, center=True)
        y = box.bottom + 8
        notes = ["Pick a facing above, then click its frames on the sheet; click one again to take it out."]
        if self.image.get_width() % self.frame_w or self.image.get_height() % self.frame_h:
            notes.append(f"The image ({self.image.get_width()}x{self.image.get_height()}) isn't a whole number of "
                         "frames: check the frame size.")
        notes += self.notes[:2]
        for text in notes:
            for line in wrap_text(self.tiny, text, PANEL.width - 12):
                if y > PANEL.bottom - 18:
                    break
                self._text(surface, line, (x, y), GREY, font=self.tiny)
                y += 18
            y += 4

    def _shown_frames(self):
        group = self.group
        return self.frames[f"{group} down"] or self.frames["walk down"]

    def _frame(self, cell):
        c, r = cell
        return self.image.subsurface((c * self.frame_w, r * self.frame_h, self.frame_w, self.frame_h)).copy()
