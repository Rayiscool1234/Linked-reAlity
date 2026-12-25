"""(19a) The SOUL picker in the character editor: the seven colours or a custom one (hue,
saturation and brightness bars), and a small box to try the SOUL in (WASD move it). (19.5) The arrow keys
pick the colour; after Z they move the SOUL in the box, until Z again.

    picker = SoulPicker(font, small, on_change=lambda value: ...)
    picker.set_value("cyan")        # or "#3fc8e0"
    picker.value                    # what's picked, as characters keep it (soulstates.clean)
    picker.ability = {...}          # (19f.2) the ability built for a colour of their own

A Menu widget (ui.Widget): it has a rect and draws and handles its own events.
"""
import colorsys
import time
from typing import Any

import pygame

import builtabilities as ba   # (19f.2)
import souldraw
import soulstates
from abilities import ABILITIES, SOUL_ABILITIES
from pad import pressed
from textbox import HEART
from ui import GREY, WHITE, YELLOW, Widget, fit_text, play_sound, wrap_text

WIDTH, HEIGHT = 820, 336   # (19f.2: room for a built ability's words)
SWATCH = 98
BIG = 6              # the swatches' hearts: 5 x 5 cells of this many pixels
BAR_W = 300
TRY = pygame.Rect(0, 0, 250, 150)   # the box to try it in (placed on the right)
TRY_SPEED = 160


def _big_heart(surface, cx, cy, colour):
    left, top = cx - 15, cy - 15
    for row, pattern in enumerate(HEART):
        for col, cell in enumerate(pattern):
            if cell == "X":
                surface.fill(colour, (left + col * BIG, top + row * BIG, BIG, BIG))


class SoulPicker(Widget):
    def __init__(self, font, small, on_change=None):
        super().__init__()
        self.font, self.small = font, small
        self.on_change = on_change or (lambda value: None)
        self.rect = pygame.Rect(0, 0, WIDTH, HEIGHT)
        self.value = "red"
        self.ability = ba.clean(ba.STARTER)
        self.custom = (0.55, 0.7, 0.9)   # hue, saturation, brightness of the custom colour
        self.mouse = (-1, -1)
        self.drag = None
        self.soul = [TRY.width / 2, TRY.height / 2]
        self.last = time.time()
        self.trying = False              # (19.5) the arrow keys move the SOUL in the box
        self.line = 0                    # (19.5) what the arrow keys change: 0 the colours, 1 to 3 the bars

    # --- The value ---

    def set_value(self, value):
        self.value = soulstates.clean(value)
        if soulstates.is_custom(self.value):
            r, g, b = soulstates.rgb(self.value)
            self.custom = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        self.soul = [TRY.width / 2, TRY.height / 2]

    def _pick(self, value):
        self.value = soulstates.clean(value)
        self.on_change(self.value)

    def _custom_hex(self):
        r, g, b = colorsys.hsv_to_rgb(*self.custom)
        return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"

    # --- Where things are ---

    def _swatch(self, i):
        return pygame.Rect(self.rect.x + 4 + i * (SWATCH + 4), self.rect.y, SWATCH, 92)

    def _bar(self, i):
        return pygame.Rect(self.rect.x + 120, self.rect.y + 124 + i * 40, BAR_W, 14)

    def _try_box(self):
        box = TRY.copy()
        box.topright = (self.rect.right - 10, self.rect.y + 110)
        return box

    # --- Events ---

    def update(self, pos):
        self.mouse = pos
        now = time.time()
        dt, self.last = min(0.05, now - self.last), now
        try:
            keys = pressed()
        except pygame.error:
            return
        arrows = self.trying   # (19.5)
        dx = (keys[pygame.K_d] or arrows and keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or arrows and keys[pygame.K_LEFT])
        dy = (keys[pygame.K_s] or arrows and keys[pygame.K_DOWN]) - (keys[pygame.K_w] or arrows and keys[pygame.K_UP])
        box = self._try_box()
        self.soul[0] = min(max(self.soul[0] + dx * TRY_SPEED * dt, 9), box.width - 9)
        self.soul[1] = min(max(self.soul[1] + dy * TRY_SPEED * dt, 9), box.height - 9)

    def handle_event(self, evt):
        if evt.type == pygame.MOUSEBUTTONDOWN and getattr(evt, "button", 1) == 1:
            for i, name in enumerate(soulstates.NAMES + ("custom",)):
                if self._swatch(i).collidepoint(evt.pos):
                    self._pick(self._custom_hex() if name == "custom" else name)
                    return
            if soulstates.is_custom(self.value):
                for i in range(3):
                    if self._bar(i).inflate(0, 16).collidepoint(evt.pos):
                        self.drag = i
                        self._drag_to(evt.pos)
                        return
        elif evt.type == pygame.MOUSEMOTION and self.drag is not None:
            self._drag_to(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP and self.drag is not None:
            self._drag_to(evt.pos)
            self.drag = None

    def _drag_to(self, pos):
        bar = self._bar(self.drag)
        amount = min(1.0, max(0.0, (pos[0] - bar.x) / bar.width))
        values = list(self.custom)
        values[self.drag] = amount
        self.custom = tuple(values)
        self._pick(self._custom_hex())

    def reset(self):
        self.drag, self.trying, self.line = None, False, 0

    # --- With keys (19.5: ui.KeyCursor) ---

    def takes_keys(self):
        return True

    def key_move(self, dx, dy):
        """Left and Right: the next colour, or a colour of your own's bar. Up and Down: between them."""
        if self.trying:
            return True
        lines = 4 if soulstates.is_custom(self.value) else 1
        if dy:
            new = self.line + dy
            if not 0 <= new < lines:
                return False
            self.line = new
        elif self.line:
            values = list(self.custom)
            values[self.line - 1] = min(1.0, max(0.0, values[self.line - 1] + dx * 0.05))
            self.custom = tuple(values)
            self._pick(self._custom_hex())
        else:
            names = soulstates.NAMES + ("custom",)
            at = len(names) - 1 if soulstates.is_custom(self.value) else names.index(self.value)
            name = names[(at + dx) % len(names)]
            self._pick(self._custom_hex() if name == "custom" else name)
        play_sound("hover")
        return True

    def key_press(self):
        """Z: try the SOUL in the box, until Z again."""
        self.trying = not self.trying
        play_sound("click")
        return True

    def key_enter(self, dy):
        self.line = 3 if dy < 0 and soulstates.is_custom(self.value) else 0

    def heart_at(self):
        if self.trying:
            box = self._try_box()
            return box.left - 24, box.centery - 7
        if self.line:
            bar = self._bar(self.line - 1)
            return self.rect.x - 8, bar.centery - 7
        names = soulstates.NAMES + ("custom",)
        swatch = self._swatch(len(names) - 1 if soulstates.is_custom(self.value) else names.index(self.value))
        return swatch.left + 4, swatch.top + 4

    # --- Drawing ---

    def draw(self, surface):
        custom = soulstates.is_custom(self.value)
        names: Any = soulstates.NAMES + ("custom",)
        for i, name in enumerate(names):
            rect = self._swatch(i)
            chosen = (name == "custom" and custom) or name == self.value
            hovered = rect.collidepoint(self.mouse)
            if chosen or hovered:
                pygame.draw.rect(surface, YELLOW if chosen else GREY, rect, width=2)
            colour = soulstates.rgb(self._custom_hex() if name == "custom" else name)
            _big_heart(surface, rect.centerx, rect.y + 34, colour)
            label = self.small.render("Custom" if name == "custom" else str(name).title(), True, YELLOW if chosen else WHITE)
            surface.blit(label, label.get_rect(midtop=(rect.centerx, rect.y + 62)))
        x, y = self.rect.x + 10, self.rect.y + 104
        if custom:
            for i, (word, colours) in enumerate((("Hue", None), ("Colour", None), ("Light", None))):
                bar = self._bar(i)
                surface.blit(self.small.render(word, True, GREY), (x, bar.y - 6))
                for px in range(0, bar.width, 4):   # the bar: what each spot would give
                    values = list(self.custom)
                    values[i] = px / bar.width
                    r, g, b = colorsys.hsv_to_rgb(*values)
                    surface.fill((round(r * 255), round(g * 255), round(b * 255)), (bar.x + px, bar.y, 4, bar.height))
                at = bar.x + round(self.custom[i] * bar.width)
                surface.fill(WHITE, (at - 2, bar.y - 4, 4, bar.height + 8))
            price = ba.cost(self.ability)   # (19f.2: the one built for it)
            title = f"{self.ability['name']} ({price}% TP{', too powerful' if price > ba.TOO_MUCH else ''})"
            surface.blit(self.small.render(title, True, WHITE), (x, self.rect.y + 236))
            facts = ba.facts(self.ability) or "It doesn't do anything yet."
            lines = wrap_text(self.small, facts, 530)[:1]   # (beside the box's hint, then under both)
            lines += wrap_text(self.small, facts[len(lines[0]):].strip(), WIDTH - 20)
            if len(lines) > 3:
                lines = lines[:2] + [fit_text(self.small, " ".join(lines[2:]), WIDTH - 20)]
            for i, line in enumerate(lines):
                surface.blit(self.small.render(line, True, GREY), (x, self.rect.y + 262 + i * 24))
        else:
            trait = soulstates.TRAITS[self.value]
            ability = ABILITIES[SOUL_ABILITIES[self.value]]   # (19f.1: what it can do in a battle)
            room = self._try_box().x - x - 20
            lines = [(f"{self.value.title()}: {trait}.", WHITE), (f"{ability.name} ({ability.tp}% TP)", ability.colour)]
            lines += [(line, GREY) for line in wrap_text(self.small, ability.description, room)[:3]]
            for i, (line, colour) in enumerate(lines):
                surface.blit(self.small.render(line, True, colour), (x, y + 8 + i * 28))
        box = self._try_box()
        surface.fill((0, 0, 0), box)
        pygame.draw.rect(surface, WHITE, box.inflate(6, 6), width=3)
        souldraw.draw_soul(surface, box.x + self.soul[0], box.y + self.soul[1], self.value, outline="red")
        hint = self.small.render("Arrow keys; Z stops" if self.trying else "Try it: WASD, or Z", True, GREY)
        surface.blit(hint, hint.get_rect(midtop=(box.centerx, box.bottom + 6)))
