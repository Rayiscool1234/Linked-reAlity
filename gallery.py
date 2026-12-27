"""The look gallery's grid: every look as a tile you can pick.

    grid = LookGrid(font, small_font, on_select=..., on_choose=...)
    grid.set_looks(assets, selected="player_teal", badge=lambda asset: ("OK here", GREEN))

Each tile shows the look walking, its name, where it's from (Built-in / Yours) and, when
a world or server has a rule, a badge saying whether it's allowed there. Broken looks
get a tile too, so you can see that they exist and (below the grid) why they don't work.

Mouse: click a tile to select it, double-click to choose it, scroll with the wheel.
Keys: arrows move, Enter chooses.
"""
from typing import Any

import pygame

from assets import SOURCE_NAMES
from sprites import load_look_file
from ui import DISABLED, GREY, WHITE, YELLOW, Widget, fit_text, play_sound

BROKEN = (255, 110, 110)
DOUBLE_CLICK_FRAMES = 24


class LookGrid(Widget):
    def __init__(self, font_obj, small_font, cols=5, rows=2, tile=(146, 150), gap=10,
                 on_select=None, on_choose=None):
        super().__init__()
        self.font = font_obj
        self.small = small_font
        self.cols, self.rows = cols, rows
        self.tile_w, self.tile_h = tile
        self.gap = gap
        self.on_select = on_select
        self.on_choose = on_choose
        self.rect = pygame.Rect(0, 0, cols * self.tile_w + (cols - 1) * gap,
                                rows * self.tile_h + (rows - 1) * gap)
        self.assets = []
        self.sheets = {}
        self.badge = None
        self.selected = None
        self.hover = None
        self.scroll = 0          # first visible row
        self.frames = 0
        self.last_click: Any = (None, -99)
        self.choosing = True     # (19.5) False: there's nobody to choose for (Create > Looks)

    # --- Filling it ---

    def set_looks(self, assets, selected=None, badge=None):
        self.assets = list(assets)
        self.badge = badge
        self.sheets = {a.name: load_look_file(a.path)[0] for a in self.assets if a.usable}
        names = [a.name for a in self.assets]
        self.selected = names.index(selected) if selected in names else (0 if names else None)
        self.scroll = 0
        self._show_selected()

    @property
    def selected_asset(self):
        return self.assets[self.selected] if self.selected is not None else None

    def sheet(self, asset) -> Any:
        return self.sheets.get(asset.name) if asset is not None else None

    # --- Input ---

    def update(self, pos):
        self.frames += 1
        self.hover = self._index_at(pos)

    def handle_event(self, evt):
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            index = self._index_at(evt.pos)
            if index is None:
                return
            name, frame = self.last_click
            double = name == index and self.frames - frame <= DOUBLE_CLICK_FRAMES
            self.last_click = (index, self.frames)
            self._select(index)
            if double and self.on_choose and self.choosing:
                self.on_choose()
        elif evt.type == pygame.MOUSEWHEEL and self.rect.collidepoint(pygame.mouse.get_pos()):
            self.scroll = max(0, min(self._max_scroll(), self.scroll - evt.y))

    # --- With keys (19.5: ui.KeyCursor) ---

    def takes_keys(self):
        return bool(self.assets)

    def key_move(self, dx, dy):
        """To the look beside, above or below; past the edge, the heart leaves."""
        at = self.selected or 0
        new = at + dx + dy * self.cols
        if dy > 0 and new >= len(self.assets) and at // self.cols < (len(self.assets) - 1) // self.cols:
            new = len(self.assets) - 1   # (a shorter last row)
        if not 0 <= new < len(self.assets) or dx and new // self.cols != at // self.cols:
            return False
        self._select(new)
        return True

    def key_press(self):
        if not self.choosing:
            return False
        self.on_choose()
        play_sound("click")
        return True

    def heart_at(self):
        tile = self._tile_rect((self.selected or 0) - self.scroll * self.cols)
        return tile.left + 6, tile.top + 6

    def reset(self):
        self.hover = None

    def _select(self, index):
        if index != self.selected:
            self.selected = index
            play_sound("hover")
        self._show_selected()
        if self.on_select:
            self.on_select()

    def _show_selected(self):
        """Scroll so the selected tile is in view."""
        if self.selected is None:
            return
        row = self.selected // self.cols
        if row < self.scroll:
            self.scroll = row
        elif row >= self.scroll + self.rows:
            self.scroll = row - self.rows + 1

    def _max_scroll(self):
        total_rows = -(-len(self.assets) // self.cols)
        return max(0, total_rows - self.rows)

    def _tile_rect(self, slot):
        col, row = slot % self.cols, slot // self.cols
        return pygame.Rect(self.rect.x + col * (self.tile_w + self.gap),
                           self.rect.y + row * (self.tile_h + self.gap), self.tile_w, self.tile_h)

    def _index_at(self, pos):
        for slot in range(self.cols * self.rows):
            index = self.scroll * self.cols + slot
            if index < len(self.assets) and self._tile_rect(slot).collidepoint(pos):
                return index
        return None

    # --- Drawing ---

    def draw(self, surface):
        if not self.assets:
            text = self.font.render("No looks found", True, GREY)
            surface.blit(text, text.get_rect(center=self.rect.center))
            return
        time = self.frames / 60
        for slot in range(self.cols * self.rows):
            index = self.scroll * self.cols + slot
            if index >= len(self.assets):
                break
            self._draw_tile(surface, self._tile_rect(slot), self.assets[index], index, time)
        right = self.rect.right + 14
        if self.scroll > 0:
            _arrow(surface, right, self.rect.y + 6, up=True)
        if self.scroll < self._max_scroll():
            _arrow(surface, right, self.rect.bottom - 18, up=False)

    def _draw_tile(self, surface, rect, asset, index, time):
        border = YELLOW if index == self.selected else WHITE if index == self.hover else DISABLED
        surface.fill(border, rect)
        surface.fill((20, 20, 20), rect.inflate(-4 if index != self.selected else -6,
                                                -4 if index != self.selected else -6))
        picture = pygame.Rect(rect.x, rect.y + 4, rect.width, rect.height - 54)
        sheet = self.sheet(asset)
        if sheet is not None:
            frame = sheet.frame("walk", "down", time)
            w, h = frame.image.get_size()
            zoom = max(1, min(3, (picture.width - 12) // max(w, 1), (picture.height - 8) // max(h, 1)))
            if zoom == 1 and w * 2 <= picture.width - 4 and h * 2 <= picture.height:   # (19f.1.5: tall ones too)
                zoom = 2
            image = pygame.transform.scale(frame.image, (w * zoom, h * zoom))
            feet = (picture.centerx, picture.bottom - 2)
            surface.blit(image, (feet[0] - frame.origin[0] * zoom, feet[1] - frame.origin[1] * zoom))
        else:
            label = self.font.render("?", True, BROKEN)
            surface.blit(label, label.get_rect(center=picture.center))
        inner = rect.width - 10
        name = self.small.render(fit_text(self.small, asset.title, inner), True,
                                 WHITE if asset.usable else GREY)
        surface.blit(name, (rect.x + 5, rect.bottom - 48))
        badge = ("Broken", BROKEN) if not asset.usable else (self.badge(asset) if self.badge else None)
        if badge is None:
            badge = (asset.world or SOURCE_NAMES.get(asset.source, asset.source), GREY)   # (19f.1.5: which world's)
        tag = self.small.render(fit_text(self.small, badge[0], inner), True, badge[1])
        surface.blit(tag, (rect.x + 5, rect.bottom - 26))


def _arrow(surface, x, y, up, size=3):
    for row in range(4):
        width = (row if up else 3 - row) * 2 + 1
        surface.fill(GREY, (x - width * size // 2, y + row * size, width * size, size))


class PortraitStrip(Widget):
    """A row of faces to pick from (portraits.PortraitSet): click one, scroll with the
    wheel, and with keys=True the number keys 1-9 pick the first nine. on_pick(name)
    runs on each pick. Used in the character editor, and above the chat box (step 11b)."""

    BORDER = 3
    _mouse: Any

    def __init__(self, small_font, width=900, face=84, gap=10, on_pick=None, keys=False):
        super().__init__()
        self.small = small_font
        self.face = face
        self.gap = gap
        self.on_pick = on_pick
        self.keys = keys
        self.rect = pygame.Rect(0, 0, width, face + 2 * self.BORDER + 8)
        self.faces = None
        self.selected = None
        self.scroll = 0          # first face shown
        self.hover = None
        self._scaled = {}

    @property
    def visible_count(self):
        return max(1, (self.rect.width + self.gap) // (self.face + self.gap))

    def set_faces(self, faces, selected=None):
        self.faces = faces
        self._scaled = {}
        names = faces.names if faces is not None else []
        self.selected = selected if selected in names else (names[0] if names else None)
        self.scroll = 0
        self._show_selected()

    def _names(self):
        return self.faces.names if self.faces is not None else []

    def _show_selected(self):
        names = self._names()
        if self.selected in names:
            index = names.index(self.selected)
            if index < self.scroll:
                self.scroll = index
            elif index >= self.scroll + self.visible_count:
                self.scroll = index - self.visible_count + 1

    def pick(self, name):
        if name in self._names():
            self.selected = name
            self._show_selected()
            if self.on_pick:
                self.on_pick(name)

    def _index_at(self, pos):
        if not self.rect.collidepoint(pos):
            return None
        slot = (pos[0] - self.rect.left) // (self.face + self.gap)
        index = self.scroll + slot
        return index if index < len(self._names()) else None

    def update(self, pos):
        self.hover = self._index_at(pos)
        self._mouse = pos

    def handle_event(self, evt):
        names = self._names()
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            index = self._index_at(evt.pos)
            if index is not None:
                self.pick(names[index])
                play_sound("click")
        elif evt.type == pygame.MOUSEWHEEL and self.rect.collidepoint(getattr(self, "_mouse", (-1, -1))):
            top = max(0, len(names) - self.visible_count)
            self.scroll = min(max(0, self.scroll - evt.y), top)
        elif self.keys and evt.type == pygame.KEYDOWN and pygame.K_1 <= evt.key <= pygame.K_9:
            index = evt.key - pygame.K_1
            if index < len(names):
                self.pick(names[index])

    def takes_keys(self):   # (19.5: ui.KeyCursor)
        return bool(self._names())

    def key_move(self, dx, dy):
        names = self._names()
        new = (names.index(self.selected) if self.selected in names else 0) + dx
        if not dx or not 0 <= new < len(names):
            return False
        self.pick(names[new])
        play_sound("hover")
        return True

    def heart_at(self):
        names = self._names()
        slot = (names.index(self.selected) if self.selected in names else 0) - self.scroll
        return self.rect.left + slot * (self.face + self.gap) + 6, self.rect.top + 6

    def reset(self):
        self.hover = None

    def _face(self, name):
        if name not in self._scaled:
            image = self.faces.surface(name)
            w, h = image.get_size()
            factor = max(1, min(self.face // max(w, 1), self.face // max(h, 1)))
            if w * factor > self.face or h * factor > self.face:   # bigger than a slot: shrink
                scale = min(self.face / w, self.face / h)
                size = (max(1, int(w * scale)), max(1, int(h * scale)))
            else:
                size = (w * factor, h * factor)
            self._scaled[name] = pygame.transform.scale(image, size)
        return self._scaled[name]

    def draw(self, surface):
        names = self._names()
        if not names:
            text = self.small.render("No portraits", True, GREY)
            surface.blit(text, text.get_rect(center=self.rect.center))
            return
        x = self.rect.left
        for slot in range(self.visible_count):
            index = self.scroll + slot
            if index >= len(names):
                break
            name = names[index]
            box = pygame.Rect(x, self.rect.top, self.face + 2 * self.BORDER, self.face + 2 * self.BORDER)
            color = YELLOW if name == self.selected else (WHITE if index == self.hover else DISABLED)
            pygame.draw.rect(surface, (20, 20, 20), box)
            pygame.draw.rect(surface, color, box, width=self.BORDER if name == self.selected else 1)
            image = self._face(name)
            surface.blit(image, image.get_rect(center=box.center))
            if self.keys and index < 9:
                label = self.small.render(str(index + 1), True, GREY)
                surface.blit(label, (box.left + 4, box.top + 2))
            x += self.face + self.gap
        cy = self.rect.centery   # arrows when there are more faces either side
        if self.scroll > 0:
            left = self.rect.left - 8
            pygame.draw.polygon(surface, GREY, [(left, cy - 10), (left, cy + 10), (left - 10, cy)])
        if self.scroll + self.visible_count < len(names):
            right = self.rect.right + 8
            pygame.draw.polygon(surface, GREY, [(right, cy - 10), (right, cy + 10), (right + 10, cy)])


class FacePreview(Widget):
    """One face shown big, with its expression's name under it."""

    def __init__(self, small_font, size=(300, 300)):
        super().__init__()
        self.small = small_font
        self.box = pygame.Rect(0, 0, *size)
        self.rect = pygame.Rect(0, 0, size[0], size[1] + small_font.get_height() + 6)
        self.image = None
        self.name = ""

    def set_image(self, image, name):
        self.image, self.name = image, name

    def set_center(self, center):
        self.rect.center = center
        self.box.midtop = self.rect.midtop

    def draw(self, surface):
        pygame.draw.rect(surface, (20, 20, 20), self.box)
        pygame.draw.rect(surface, DISABLED, self.box, width=1)
        if self.image is not None:
            surface.blit(self.image, self.image.get_rect(center=self.box.center))
            label = self.small.render(fit_text(self.small, self.name, self.box.width + 80), True, GREY)
            surface.blit(label, label.get_rect(midtop=(self.box.centerx, self.box.bottom + 6)))
