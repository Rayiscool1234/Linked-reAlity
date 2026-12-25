"""Pieces the game's editors share (step 16a): the pattern editor (patterneditor.py), the
enemy editor (enemyeditor.py) and the sheet importer (sheetimport.py).

    class MyEditor(EditorParts): ...        # needs self.small, self.tiny, self.hot
    self.hot.append(Hot(rect, click, help, right))   # rebuilt every frame while drawing
    self._button(surface, rect, "Save", self.save, "Save it (Ctrl+S).")
    self._flash("Saved.", OK);  self._draw_flash(surface);  self._draw_help(surface)
    self._hover(dt)                          # each frame: the help tooltip's timing

    history = History(model)                 # undo and redo
    history.commit(model, merge="nudge");  model = history.undo() / history.redo()

Editors keep a list of clickable areas (Hot) that they rebuild every frame as they draw,
so hover compares areas by rectangle and help text, not identity. Areas that only explain
something (no click) still show their help, and never swallow a click meant for what's
under them.
"""
import copy
import time
from typing import Any

import pygame

from ui import HOVER_BG, WHITE, YELLOW, fit_text, wrap_text

HELP_DELAY = 0.6
HISTORY = 100
DARK = (90, 90, 90)
RED = (255, 110, 110)
WARN = (255, 200, 120)
OK = (130, 230, 130)


class Hot:
    """Something on screen the mouse can use."""
    __slots__ = ("rect", "click", "help", "right")

    def __init__(self, rect, click=None, tip="", right=None):
        rect = rect if isinstance(rect, pygame.Rect) else pygame.Rect(*[round(v) for v in rect])
        self.rect, self.click, self.help, self.right = rect, click, tip, right


class EditorParts:
    """Drawing and help for an editor. Set flash_area: the rect the flash shows at the top of."""
    flash_area = pygame.Rect(0, 50, 868, 424)
    flash_text: Any = None
    help_item: Any = None
    help_time = 0.0
    hot: list
    small: Any
    tiny: Any

    def _text(self, surface, text, pos, color=WHITE, font=None, center=False, right=False):
        font = font or self.small
        image = font.render(text, True, color)
        x, y = pos
        if center:
            x -= image.get_width() // 2
        elif right:
            x -= image.get_width()
        surface.blit(image, (x, y))
        return image.get_width()

    def _button(self, surface, rect, text, click, tip="", enabled=True, active=False, font=None):
        rect = pygame.Rect(rect)
        font = font or self.small
        hovered = enabled and rect.collidepoint(pygame.mouse.get_pos())
        if hovered:
            pygame.draw.rect(surface, HOVER_BG, rect, border_radius=4)
        color = YELLOW if (hovered or active) and enabled else WHITE if enabled else DARK
        image = font.render(fit_text(font, text, rect.width - 6), True, color)
        surface.blit(image, (rect.centerx - image.get_width() // 2, rect.centery - image.get_height() // 2))
        self.hot.append(Hot(rect, click if enabled else None, tip))

    def _width(self, text, font=None) -> int:
        return (font or self.small).size(text)[0]

    def _hot_at(self, pos) -> Any:
        for item in reversed(self.hot):
            if item.rect.collidepoint(pos):
                return item
        return None

    def _flash(self, text, color=WHITE):
        self.flash_text = (text, color, time.time() + 5.0)

    def _hover(self, dt):
        """Each frame: how long the mouse has been over the same help."""
        item = self._hot_at(pygame.mouse.get_pos())
        same = (item is not None and self.help_item is not None and item.help == self.help_item.help
                and tuple(item.rect) == tuple(self.help_item.rect))
        if item is not None and item.help and same:
            self.help_item = item
            self.help_time += dt
        else:
            self.help_item, self.help_time = item, 0.0

    def _draw_flash(self, surface):
        if self.flash_text is None:
            return
        text, color, until = self.flash_text
        if time.time() > until:
            self.flash_text = None
            return
        lines = wrap_text(self.small, text, min(760, self.flash_area.width - 40))
        height = len(lines) * 26 + 12
        rect = pygame.Rect(0, 0, max(self._width(line) for line in lines) + 24, height)
        rect.midtop = (self.flash_area.centerx, self.flash_area.top + 6)
        surface.fill((0, 0, 0), rect)
        pygame.draw.rect(surface, color, rect, width=2)
        for i, line in enumerate(lines):
            self._text(surface, line, (rect.centerx, rect.y + 6 + i * 26), color, center=True)

    def _draw_help(self, surface, dragging=False):
        item = self.help_item
        if item is None or not item.help or self.help_time < HELP_DELAY or dragging:
            return
        lines = []
        for paragraph in item.help.split("\n"):
            lines += wrap_text(self.tiny, paragraph, 330)
        width = max(self._width(line, self.tiny) for line in lines) + 20
        height = len(lines) * 19 + 14
        mx, my = pygame.mouse.get_pos()
        rect = pygame.Rect(mx + 14, my + 18, width, height)
        if rect.right > 1276:
            rect.right = mx - 8
        if rect.bottom > 716:
            rect.bottom = my - 10
        surface.fill((0, 0, 0), rect)
        pygame.draw.rect(surface, WHITE, rect, width=2)
        for i, line in enumerate(lines):
            self._text(surface, line, (rect.x + 10, rect.y + 7 + i * 19), WHITE, font=self.tiny)


class History:
    """Undo and redo over copies of a model. Steps of the same kind straight after each
    other (merge, within a second) count as one, like nudges or typing."""

    def __init__(self, model):
        self.steps, self.i, self.merge, self.merge_time = [copy.deepcopy(model)], 0, None, 0.0

    @property
    def can_undo(self):
        return self.i > 0

    @property
    def can_redo(self):
        return self.i < len(self.steps) - 1

    def commit(self, model, merge=None):
        same = merge is not None and merge == self.merge and time.time() - self.merge_time < 1.0
        if same:
            self.steps[self.i] = copy.deepcopy(model)
        elif model != self.steps[self.i]:
            self.steps = self.steps[:self.i + 1] + [copy.deepcopy(model)]
            self.steps = self.steps[-HISTORY:]
            self.i = len(self.steps) - 1
        self.merge, self.merge_time = merge, time.time()

    def undo(self):
        if self.can_undo:
            self.i -= 1
        self.merge = None
        return copy.deepcopy(self.steps[self.i])

    def redo(self):
        if self.can_redo:
            self.i += 1
        self.merge = None
        return copy.deepcopy(self.steps[self.i])


# --- Small helpers ---

def snap(value, step):
    return round(round(value / step) * step, 3)


def clamp(value, low, high):
    return max(low, min(high, value))


def num(value, whole):
    if whole:
        return int(round(value))
    value = round(value, 3)
    return int(value) if value == int(value) else value


def show(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def tail(font, text, width):
    """The end of a text that fits (while typing, the end is what matters)."""
    while text and font.size(text)[0] > width:
        text = text[1:]
    return text


def held_shift():
    return bool(pygame.key.get_mods() & getattr(pygame, "KMOD_SHIFT", 0))


def held_ctrl():
    return bool(pygame.key.get_mods() & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0)))
