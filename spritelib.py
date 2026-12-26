"""The sprite library (step 16c): one place to pick a look for something in a world.

    library = SpriteLibrary(font, small)
    library.open(world_root, on_pick, current="slime", ask=ask, pick_png=pick_png, read_only=False,
                 share=None)
    each frame: library.update(dt, keys); library.draw(surface)
    events:     library.handle_event(evt);  a file dropped on the window: library.drop(path)

It shows every look with a moving preview, in three tabs: This world (its sprites/ folder),
The game (Assets/Sprites and Assets/Objects) and Yours (UserData/sprites, your characters'
own looks). Click one to pick it, then Use it (or double-click). One of yours is copied into
the world's sprites/ first, so friends get it with the world (under a new name, "pip_2", if
the world has a different look by that name). Import a sheet... makes a new look from a PNG
with the sheet importer (sheetimport.py), and comes back with it picked. on_pick(name) gets
the look's name, or None for Cancel.

The room editor (roomeditor.py) uses it for people, chests, enemies and decorations, the
enemy editor for an enemy's look, and the battle editor for allies.
"""
import filecmp
import shutil
import time
from typing import Any

import pygame

from editorkit import DARK, OK, RED, EditorParts, Hot
from paths import FONTS_DIR, OBJECTS_DIR, SPRITES_DIR, USER_SPRITES_DIR
from sheetimport import SheetImporter
from sprites import SpriteError, load_image_sheet, load_sheet
from ui import GREY, WHITE, YELLOW, fit_text

TOP = pygame.Rect(0, 0, 1280, 50)
GRID = pygame.Rect(20, 104, 1240, 540)
TILE = (140, 170)
GAP = 12
COLS = 8
TABS = (("world", "This world"), ("game", "The game"), ("yours", "Yours"))
OWN_TABS = (("world", "Companions'"), ("game", "The game"), ("yours", "Characters'"))   # (20c)
DOUBLE_CLICK = 0.4
_MAX_LOOKS = 300


class Look:
    __slots__ = ("name", "source", "path", "sheet", "problem")

    def __init__(self, name, source, path, sheet, problem):
        self.name, self.source, self.path, self.sheet, self.problem = name, source, path, sheet, problem


def looks_in(folder, source):
    """The looks in a folder: sheets (.json with a .png) and plain pictures (.png)."""
    out, seen = [], set()
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob("*.json"), key=lambda p: p.stem.lower())[:_MAX_LOOKS]:
        try:
            sheet, _warnings = load_sheet(path)
            out.append(Look(path.stem, source, path, sheet, None))
        except SpriteError as err:
            out.append(Look(path.stem, source, path, None, str(err)))
        seen.add(path.stem)
    for path in sorted(folder.glob("*.png"), key=lambda p: p.stem.lower())[:_MAX_LOOKS]:
        if path.stem in seen:
            continue
        try:
            out.append(Look(path.stem, source, path, load_image_sheet(path), None))
        except SpriteError as err:
            out.append(Look(path.stem, source, path, None, str(err)))
    return out


def bring_into_world(root, look):
    """Copy one of your own looks into a world's sprites/ (its .png and .json). Returns the
    name it has there: the same, or "name_2" if the world has a different look by that name.
    Raises OSError."""
    folder = root / "sprites"
    folder.mkdir(parents=True, exist_ok=True)
    sources = [look.path] + ([look.path.with_suffix(".png")] if look.path.suffix == ".json" else [])
    name, n = look.name, 1
    while True:
        targets = [folder / f"{name}{src.suffix}" for src in sources]
        if not any(t.exists() for t in targets):
            break
        if all(t.exists() and filecmp.cmp(s, t, shallow=False) for s, t in zip(sources, targets)):
            return name   # (already there, the same)
        n += 1
        name = f"{look.name}_{n}"
    for src, target in zip(sources, targets):
        shutil.copyfile(src, target)
    if len(sources) == 2 and name != look.name:   # the .json names its picture by the look's name
        import json
        data = json.loads(targets[0].read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("image"):
            data["image"] = f"{name}.png"
            targets[0].write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    return name


class SpriteLibrary(EditorParts):
    flash_area = pygame.Rect(0, 50, 1280, 300)
    root: Any
    on_pick: Any
    ask: Any
    pick_png: Any
    read_only: bool
    share: Any
    own: bool = False      # (20c) for the player's own companions, not a world

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.importer = SheetImporter(font, small)
        self.visible = False
        self.hot = []
        self.looks = {}
        self.tab = "world"
        self.picked = None
        self.scroll = 0
        self.time = 0.0
        self.last_click = (None, 0.0)

    # --- Opening ---

    def open(self, world_root, on_pick, current=None, ask=None, pick_png=None, read_only=False, share=None, own=False):
        """own (20c): the folder is the player's own companions', so it isn't called a world. share(look) (16c.5, placing live on a server): one of your own looks is used by
        sharing it (its "~fingerprint" name, or None if it can't be), not copied into the
        world, whose files don't change there; read_only is on then too."""
        self.root, self.on_pick, self.ask, self.pick_png, self.read_only = world_root, on_pick, ask, pick_png, read_only
        self.share, self.own = share, own
        self._load()
        self.tab = "world"
        self.picked = None
        for tab, _label in TABS:
            found = next((look for look in self.looks[tab] if look.name == current), None)
            if found is not None:
                self.tab, self.picked = tab, found
                break
        self.scroll = 0
        self.visible = True
        self.flash_text = None

    def _load(self):
        self.looks = {"world": looks_in(self.root / "sprites", "world"),
                      "game": looks_in(SPRITES_DIR, "game") + looks_in(OBJECTS_DIR, "game"),
                      "yours": looks_in(USER_SPRITES_DIR, "yours")}
        self.world_names = {look.name for look in self.looks["world"]}   # (they win over the game's)

    def close(self):
        self.visible = False

    # --- Picking ---

    def use(self):
        look = self.picked
        if look is None:
            self._flash("Click a look first.", RED)
            return
        if look.sheet is None:
            self._flash(f"That look can't be used: {look.problem}", RED)
            return
        name = look.name
        if look.source == "yours" and self.share is not None:
            name = self.share(look)
            if name is None:
                self._flash("That look can't be shared (it may be too big).", RED)
                return
        elif look.source == "yours":
            if self.read_only:
                self._flash("This world is read-only, so your own looks can't be copied into it.", RED)
                return
            try:
                name = bring_into_world(self.root, look)
            except OSError as err:
                self._flash(f"Couldn't copy it into the world: {err}", RED)
                return
        self.close()
        self.on_pick(name)

    def cancel(self):
        self.close()
        self.on_pick(None)

    def import_sheet(self):
        if self.read_only:
            self._flash("This world is read-only.", RED)
            return
        if self.pick_png is None:
            self._flash("Drag a PNG onto this window to make a look from it.", GREY)
            return
        path = self.pick_png()
        if path is not None:
            self.drop(path)

    def drop(self, path):
        if self.importer.visible:
            self.importer.drop(path)
            return
        if not str(path).lower().endswith(".png"):
            self._flash("Drop a PNG here to make a look from it.", GREY)
            return
        error = self.importer.open(self.root, path, on_done=self._imported, ask=self.ask)
        if error:
            self._flash(error, RED)

    def _imported(self, name):
        self._load()
        if name:
            self.tab = "world"
            self.picked = next((look for look in self.looks["world"] if look.name == name), None)
            self._flash(f"Made the look {name}. Use it to pick it.", OK)

    # --- Each frame ---

    def update(self, dt, keys):
        if self.importer.visible:
            self.importer.update(dt, keys)
            return
        self.time += dt
        self._hover(dt)

    def handle_event(self, evt):
        if self.importer.visible:
            self.importer.handle_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            if evt.key == pygame.K_ESCAPE:
                self.cancel()
            elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.use()
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            item = self._hot_at(evt.pos)
            if item is not None and item.click is not None:
                item.click()
        elif evt.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, min(self._most(), self.scroll - evt.y * 60))

    def _most(self):
        rows = (len(self.looks.get(self.tab, [])) + COLS - 1) // COLS
        return max(0, rows * (TILE[1] + GAP) - GRID.height)

    def _click_look(self, look):
        last, when = self.last_click
        now = time.time()
        self.picked = look
        if last is look and now - when < DOUBLE_CLICK:
            self.use()
        self.last_click = (look, now)

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        if self.importer.visible:
            self.importer.draw(surface)
            return
        self.hot = []
        surface.fill((0, 0, 0))
        looks = self.looks.get(self.tab, [])
        for i, look in enumerate(looks):   # (first: the header covers what scrolls out of the grid)
            col, row = i % COLS, i // COLS
            rect = pygame.Rect(GRID.x + col * (TILE[0] + GAP), GRID.y + row * (TILE[1] + GAP) - self.scroll, *TILE)
            if rect.bottom < GRID.top or rect.top > GRID.bottom:
                continue
            self._draw_tile(surface, rect, look)
        surface.fill((0, 0, 0), (0, 0, 1280, GRID.top - 2))
        surface.fill((0, 0, 0), (0, GRID.bottom + 2, 1280, 720 - GRID.bottom - 2))
        self.hot = [h for h in self.hot if GRID.inflate(0, 4).colliderect(h.rect)
                    and GRID.top - 2 <= h.rect.centery <= GRID.bottom + 2]
        self._text(surface, "Pick a look", (12, 10), WHITE, font=self.font)
        right = 1274
        for text, action, tip, enabled in reversed([
                ("Import a sheet...", self.import_sheet, "Make a new look for this world from a PNG: set the frame "
                 "size, then click the frames of each animation. (You can also drag a PNG onto the window.)",
                 not self.read_only),
                ("Use it", self.use, "Use the look you picked (Enter, or double-click it).", self.picked is not None),
                ("Cancel", self.cancel, "Back without changing the look (Escape).", True)]):
            width = self._width(text) + 18
            self._button(surface, (right - width, 6, width, 36), text, action, tip, enabled=enabled)
            right -= width + 4
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        x = 20
        for tab, label in TABS if not self.own else OWN_TABS:
            count = len(self.looks.get(tab, []))
            text = f"{label} ({count})"
            width = self._width(text) + 24
            self._button(surface, (x, 60, width, 32), text, lambda t=tab: self._switch(t),
                         {"world": "The looks in this world's sprites/ folder." if not self.own else
                          "Looks the companions in Yours have.",
                          "game": "The game's own looks (everyone has them, so nothing is copied).",
                          "yours": "Your own looks (UserData/sprites). Using one copies it " + ("into the world."
                                                                                                    if not self.own else "for this companion.")}[tab],
                         active=tab == self.tab)
            if tab == self.tab:
                surface.fill(YELLOW, (x + 6, 92, width - 12, 2))
            x += width + 10
        if not looks:
            words = {"world": "This world has no looks of its own yet. Import a sheet makes one." if not self.own else
                     "None yet. Import a sheet makes one.",
                     "game": "The game's looks are missing.",
                     "yours": "You have no looks of your own (UserData/sprites)."}[self.tab]
            self._text(surface, words, (GRID.centerx, GRID.y + 40), GREY, center=True)
        picked = self.picked
        note = (f"Picked: {picked.name}" + ("" if picked.sheet is not None else f"  -  can't be used: {picked.problem}")
                if picked is not None else "Click a look to pick it.")
        self._text(surface, fit_text(self.small, note, 1240), (20, 660), WHITE if picked is not None else GREY)
        self._draw_flash(surface)
        self._draw_help(surface)

    def _switch(self, tab):
        self.tab = tab
        self.scroll = 0

    def _draw_tile(self, surface, rect, look):
        picked = look is self.picked
        hovered = rect.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(surface, YELLOW if picked else WHITE if hovered else DARK, rect, width=2, border_radius=4)
        area = pygame.Rect(rect.x + 8, rect.y + 8, rect.width - 16, rect.height - 44)
        if look.sheet is not None:
            frame = look.sheet.frame("idle" if look.sheet.has("idle") else "walk", "down", self.time)
            image = frame.image
            scale = max(1, min(4, int(min(area.width / max(1, image.get_width()), area.height / max(1, image.get_height())))))
            if scale > 1:
                image = pygame.transform.scale(image, (image.get_width() * scale, image.get_height() * scale))
            surface.blit(image, image.get_rect(center=area.center))
        else:
            self._text(surface, "Broken", (area.centerx, area.centery - 10), RED, center=True)
        shadowed = look.source == "game" and look.name in self.world_names
        name = fit_text(self.small, look.name, rect.width - 10)
        self._text(surface, name, (rect.centerx, rect.bottom - (44 if shadowed else 32)), YELLOW if picked else WHITE,
                   center=True)
        if shadowed:
            self._text(surface, "(the world's is used)", (rect.centerx, rect.bottom - 22), GREY, font=self.tiny, center=True)
        self.hot.append(Hot(rect, lambda line=look: self._click_look(line),
                            f"{look.name}" + ("" if look.sheet is not None else f": {look.problem}")
                            + (f" (This world has its own {look.name}, so that's the one it shows.)" if shadowed else "")))
