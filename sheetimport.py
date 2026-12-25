"""The sheet importer (step 16a): make a look (a sprite sheet) for a world from a PNG.

    importer = SheetImporter(font, small)
    error = importer.open(world_root, png_path, on_done=on_done, ask=ask)   # None, or why not
    each frame: importer.update(dt, keys); importer.draw(surface); events: importer.handle_event(evt)

You set the size of one frame (the PNG is cut into a grid of them), pick an animation on the
right and click its frames in the order they play (click one again to take it out). Save
writes sprites/<name>.png (a copy of the PNG) and sprites/<name>.json in the world, in the
format sprites.py reads:

    {"name": "Slime", "frame_size": [32, 24], "transparent_color": "#00ff00",
     "animations": {"idle": {"frames": [[0, 0], [1, 0]], "fps": 3}, "hurt": {...}}}

Each animation is the same for every facing, and only idle is needed. The background
colour (the top-left pixel, when it isn't see-through) can be removed. on_done(name) runs
afterwards: the look's name, or None if nothing was made. The enemy editor uses it (Look >
Import a sheet); NPCs will too (step 16c).
"""
import json
import re
import shutil
import time
from typing import Any

import pygame

from editorkit import DARK, RED, EditorParts, Hot, held_shift, tail
from paths import FONTS_DIR
from ui import GREY, WHITE, YELLOW, clip_key, fit_text, wrap_text

TOP = pygame.Rect(0, 0, 1280, 50)
AREA = pygame.Rect(0, 51, 880, 669)
PANEL = pygame.Rect(888, 56, 386, 660)
ANIMATIONS = ("idle", "hurt", "spared", "defeated", "attack")
MAX_BYTES = 16 * 1024 * 1024
MAX_SIDE = 4096
MAX_FRAMES = 64
_SLUG = re.compile(r"[^a-z0-9]+")


def hex_of(color):
    """(r, g, b) as "#rrggbb"."""
    return "#" + bytes(color[:3]).hex()


class SheetImporter(EditorParts):
    flash_area = AREA
    SAVE_HELP = "Make the look in this world (Ctrl+S)."   # (17b fix 1: the look importer says its own)
    FILES_AT = "sprites/"
    world_root: Any
    source: Any
    image: pygame.Surface
    on_done: Any
    ask: Any
    animations: list
    current: str
    frames: dict
    fps: dict
    frame_w: int
    frame_h: int
    background: Any
    remove_background: bool
    name: str
    typing: Any
    time: float

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.visible = False
        self.hot = []

    def open(self, world_root, png_path, on_done, ask, animations=ANIMATIONS, name=None):
        """Start with a PNG. Returns None, or why it can't be used (nothing opens then)."""
        from pathlib import Path
        source = Path(png_path)
        try:
            if source.suffix.lower() != ".png":
                return "A look is made from a .png file."
            if source.stat().st_size > MAX_BYTES:
                return "That image is too large (over 16 MB)."
            image = pygame.image.load(str(source))
        except (OSError, pygame.error) as err:
            return f"Couldn't open that image ({err})."
        w, h = image.get_size()
        if w > MAX_SIDE or h > MAX_SIDE:
            return f"That image is too big ({w}x{h}; up to {MAX_SIDE} pixels a side)."
        self.world_root, self.source, self.image = Path(world_root), source, image
        self.on_done, self.ask = on_done, ask
        self.animations = list(animations)
        self.current = self.animations[0]
        self.frames = {a: [] for a in self.animations}
        self.fps = {a: 6 for a in self.animations}
        guess = h if w % h == 0 and h <= 256 else min(64, h)
        self.frame_w, self.frame_h = (guess, guess) if w % guess == 0 else (min(64, w), min(64, h))
        corner = image.get_at((0, 0))
        self.background = tuple(corner[:3]) if len(corner) < 4 or corner[3] >= 255 else None
        self.remove_background = self.background is not None
        self.name = name or source.stem.replace("_", " ").replace("-", " ").title()[:30]
        self.typing = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self._fit()
        self.visible = True
        return None

    def close(self, made=None):
        self._stop_typing(commit=False)
        self.visible = False
        if self.on_done:
            self.on_done(made)

    @property
    def cols(self):
        return max(1, self.image.get_width() // self.frame_w)

    @property
    def rows(self):
        return max(1, self.image.get_height() // self.frame_h)

    @property
    def look_id(self):
        return _SLUG.sub("_", self.name.lower()).strip("_")[:64] or "look"

    def _fit(self):
        w, h = self.image.get_size()
        zoom = min((AREA.width - 40) / w, (AREA.height - 40) / h, 8.0)
        self.zoom = max(1, int(zoom)) if zoom >= 1 else zoom
        self.shown = pygame.transform.scale(self.image, (max(1, round(w * self.zoom)), max(1, round(h * self.zoom))))
        self.origin = (AREA.centerx - self.shown.get_width() // 2, AREA.centery - self.shown.get_height() // 2)

    def _set_size(self, axis, direction):
        step = 8 if held_shift() else 1
        w, h = self.image.get_size()
        if axis == "w":
            self.frame_w = max(4, min(w, self.frame_w + direction * step))
        else:
            self.frame_h = max(4, min(h, self.frame_h + direction * step))
        # frames that are now off the grid go
        for name in self.animations:
            self.frames[name] = [(c, r) for c, r in self.frames[name] if c < self.cols and r < self.rows]

    def toggle(self, cell):
        frames = self.frames[self.current]
        if cell in frames:
            frames.remove(cell)
        elif len(frames) < MAX_FRAMES:
            frames.append(cell)

    @property
    def dirty(self):
        return any(self.frames.values())

    def leave(self):
        self._stop_typing()
        if not self.dirty:
            self.close(None)
            return
        self.ask("Leave without making the look?", [("Leave", lambda: self.close(None)), ("Cancel", None)])

    def save(self):
        self._stop_typing()
        if not self.frames["idle"]:
            self._flash("Pick at least one frame for idle (click it on the sheet).", RED)
            return
        if not self.name.strip():
            self._flash("Give the look a name.", RED)
            return
        look = self.look_id
        folder = self.world_root / "sprites"
        if (folder / f"{look}.json").exists() or (folder / f"{look}.png").exists():
            self.ask(f"The world already has a look called {look}. Replace it?",
                     [("Replace", self._write), ("Cancel", None)])
            return
        self._write()

    def _write(self):
        look = self.look_id
        folder = self.world_root / "sprites"
        data: dict = {"name": self.name.strip(), "frame_size": [self.frame_w, self.frame_h]}
        if self.remove_background and self.background is not None:
            data["transparent_color"] = hex_of(self.background)
        data["animations"] = {name: {"frames": [[c, r] for c, r in self.frames[name]], "fps": self.fps[name]}
                              for name in self.animations if self.frames[name]}
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if self.source.resolve() != (folder / f"{look}.png").resolve():
                shutil.copyfile(self.source, folder / f"{look}.png")
            temp = folder / f"{look}.json.tmp"
            temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
            temp.replace(folder / f"{look}.json")
        except OSError as err:
            self._flash(f"Couldn't save it: {err}", RED)
            return
        self.close(look)

    # --- Typing the name ---

    def _start_typing(self):
        self.typing = {"text": self.name}
        pygame.key.start_text_input()

    def _stop_typing(self, commit=True):
        typing, self.typing = self.typing, None
        if typing is None:
            return
        pygame.key.stop_text_input()
        if commit and typing["text"].strip():
            self.name = " ".join(typing["text"].split())[:30]

    # --- Each frame, input ---

    def update(self, dt, keys):
        if self.visible:
            self.time += dt
            self._hover(dt)

    def drop(self, path):
        self._flash("Finish this look first (Save or Cancel), then drop the next one.", GREY)

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self.typing["text"] = clip_key(evt, self.typing["text"])   # (19e fix 2)
            if evt.type == pygame.TEXTINPUT:
                self.typing["text"] = (self.typing["text"] + evt.text)[:30]
            elif evt.key == pygame.K_BACKSPACE:
                self.typing["text"] = self.typing["text"][:-1]
            elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
                self._stop_typing()
            elif evt.key == pygame.K_ESCAPE:
                self._stop_typing(commit=False)
            return
        if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
            self.leave()
        elif evt.type == pygame.KEYDOWN and evt.key == pygame.K_s and \
                pygame.key.get_mods() & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0)):
            self.save()
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            if self.typing is not None:
                self._stop_typing()
            item = self._hot_at(evt.pos)
            if item is not None and item.click is not None:
                item.click()
            elif self._cell_at(evt.pos) is not None:
                self.toggle(self._cell_at(evt.pos))

    def _cell_at(self, pos):
        x, y = (pos[0] - self.origin[0]) / self.zoom, (pos[1] - self.origin[1]) / self.zoom
        if x < 0 or y < 0:
            return None
        cell = (int(x // self.frame_w), int(y // self.frame_h))
        return cell if cell[0] < self.cols and cell[1] < self.rows else None

    def cell_center(self, cell):
        """Where a frame is on screen (for tests)."""
        c, r = cell
        return (round(self.origin[0] + (c + 0.5) * self.frame_w * self.zoom),
                round(self.origin[1] + (r + 0.5) * self.frame_h * self.zoom))

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_sheet(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 5, TOP.bottom), (PANEL.left - 5, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    def _draw_top(self, surface):
        y = 9
        rect = pygame.Rect(8, y - 1, 250, 32)
        typing = self.typing is not None
        pygame.draw.rect(surface, YELLOW if typing else WHITE if rect.collidepoint(pygame.mouse.get_pos()) else DARK,
                         rect, width=2)
        text = self.typing["text"] if typing else self.name
        shown = tail(self.small, text, rect.width - 20) if typing else fit_text(self.small, text, rect.width - 14)
        image = self.small.render(shown, True, WHITE)
        surface.blit(image, (rect.x + 8, rect.centery - image.get_height() // 2))
        if typing and int(time.time() * 2) % 2 == 0:
            surface.fill(WHITE, (rect.x + 10 + image.get_width(), rect.y + 7, 3, rect.height - 14))
        self.hot.append(Hot(rect, self._start_typing, f"The look's name (its files: {self.FILES_AT}{self.look_id}.png "
                            "and .json). Click to change it."))
        x = rect.right + 14
        for axis, label in (("w", "Frame"), ("h", "by")):
            w = self._text(surface, label, (x, y + 2), GREY)
            x += w + 6
            for sign in (-1, 1):
                r = pygame.Rect(x, y + 3, 22, 24)
                self._button(surface, r, "-" if sign < 0 else "+", lambda a=axis, s=sign: self._set_size(a, s),
                             "The size of one frame in pixels: the image is cut into a grid of them. "
                             "(Shift: steps of 8.)")
                if sign < 0:
                    value = self.frame_w if axis == "w" else self.frame_h
                    self._text(surface, str(value), (x + 48, y + 2), WHITE, center=True)
                    x += 74
            x += 30
        label = "Remove background"
        w = self._text(surface, label, (x, y + 2), GREY)
        tip = (f"Remove the background colour (the top-left pixel, {hex_of(self.background)})."
               if self.background else "The image's background is already see-through.")
        self.hot.append(Hot((x, y, w, 30), None, tip))
        self._button(surface, (x + w + 6, y, 56, 30), "On" if self.remove_background else "Off",
                     lambda: setattr(self, "remove_background", not self.remove_background), tip,
                     enabled=self.background is not None, active=self.remove_background)
        right = 1274
        for text, action, tip in reversed([("Cancel", self.leave, "Back without making it (Escape)."),
                                           ("Save", self.save, self.SAVE_HELP)]):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip)
            right -= width + 2

    def _draw_sheet(self, surface):
        surface.fill((24, 24, 30), AREA)
        ox, oy = self.origin
        surface.blit(self.shown, (ox, oy))
        cw, ch = self.frame_w * self.zoom, self.frame_h * self.zoom
        width, height = self.cols * cw, self.rows * ch
        for c in range(self.cols + 1):
            surface.fill(DARK, (round(ox + c * cw), oy, 1, round(height)))
        for r in range(self.rows + 1):
            surface.fill(DARK, (ox, round(oy + r * ch), round(width), 1))
        for name in self.animations:
            for n, (c, r) in enumerate(self.frames[name]):
                rect = pygame.Rect(round(ox + c * cw), round(oy + r * ch), max(2, round(cw)), max(2, round(ch)))
                mine = name == self.current
                pygame.draw.rect(surface, YELLOW if mine else GREY, rect, width=2 if mine else 1)
                label = str(n + 1) if mine else self._label(name)
                self._text(surface, label, (rect.x + 4, rect.y + 2), YELLOW if mine else GREY, font=self.tiny)
        cell = self._cell_at(pygame.mouse.get_pos())
        if cell is not None:
            c, r = cell
            pygame.draw.rect(surface, WHITE, (round(ox + c * cw), round(oy + r * ch), round(cw), round(ch)), width=1)
        self.hot.append(Hot(AREA, None, f"Click the frames of {self.current} in the order they play; click one "
                            "again to take it out."))

    def _draw_panel(self, surface):
        x, y = PANEL.x, PANEL.y
        self._text(surface, "Animations", (x, y), YELLOW)
        y += 36
        for name in self.animations:
            count = len(self.frames[name])
            text = f"{name.title()}  ({count} frame{'s' if count != 1 else ''})" if count else \
                f"{name.title()}" + ("  (needed)" if name == "idle" else "")
            self._button(surface, (x, y, PANEL.width - 10, 32), text, lambda n=name: setattr(self, "current", n),
                         f"Pick the frames of {name}." + (" Every look needs idle." if name == "idle" else
                                                          " Battles show idle when it's missing."),
                         active=name == self.current)
            y += 36
        y += 6
        w = self._text(surface, "Speed", (x, y + 2), GREY)
        tip = "Frames a second for this animation."
        self.hot.append(Hot((x, y, w, 30), None, tip))
        bx = x + w + 12
        self._button(surface, (bx, y + 3, 22, 24), "-", lambda: self._fps(-1), tip)
        self._text(surface, f"{self.fps[self.current]} fps", (bx + 70, y + 2), WHITE, center=True)
        self._button(surface, (bx + 118, y + 3, 22, 24), "+", lambda: self._fps(1), tip)
        self._button(surface, (PANEL.right - 92, y, 84, 30), "Clear", lambda: self.frames[self.current].clear(),
                     f"Take every frame out of {self.current}.", enabled=bool(self.frames[self.current]))
        y += 44
        box = pygame.Rect(x, y, PANEL.width - 10, 200)
        surface.fill((10, 4, 22), box)
        pygame.draw.rect(surface, DARK, box, width=1)
        frames = self.frames[self.current] or self.frames["idle"]
        if frames:
            index = int(self.time * self.fps[self.current]) % len(frames)
            image = self._frame(frames[index])
            scale = max(1, min(6, int(min((box.width - 20) / image.get_width(), (box.height - 20) / image.get_height()))))
            big = pygame.transform.scale(image, (image.get_width() * scale, image.get_height() * scale))
            surface.blit(big, (box.centerx - big.get_width() // 2, box.bottom - 10 - big.get_height()))
        else:
            self._text(surface, "Its frames play here", (box.centerx, box.centery - 10), GREY, center=True)
        y = box.bottom + 10
        notes = ["Click a frame on the sheet to add it to the animation picked above; click it again to take it out. "
                 "Numbers show the order they play in."]
        if self.image.get_width() % self.frame_w or self.image.get_height() % self.frame_h:
            notes.append(f"The image ({self.image.get_width()}x{self.image.get_height()}) isn't a whole number of "
                         "frames: check the frame size.")
        for text in notes:
            for line in wrap_text(self.tiny, text, PANEL.width - 12):
                self._text(surface, line, (x, y), GREY, font=self.tiny)
                y += 19
            y += 6

    @staticmethod
    def _label(name):
        """How another animation's frames are marked on the sheet."""
        return name[0].upper()

    def _fps(self, direction):
        self.fps[self.current] = max(1, min(30, self.fps[self.current] + direction))

    def _frame(self, cell):
        c, r = cell
        image = self.image.subsurface((c * self.frame_w, r * self.frame_h, self.frame_w, self.frame_h)).copy()
        if self.remove_background and self.background is not None:
            image.set_colorkey(self.background)
        return image
