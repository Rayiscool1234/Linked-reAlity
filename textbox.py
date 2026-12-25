"""A Deltarune-style text box: typed-out text, voice blips, portraits and choices.

    box = TextBox(font, panel)
    box.say("* Hello![pause] Want a tour?", face=surface, voice=play_blip,
            choices=["Sure", "No thanks"], on_done=lambda choice: ...)
    box.update(dt); box.handle_event(evt); box.draw(screen)    # every frame / event

on_done(choice) runs when the player moves past the page: choice is the index they
picked, or None for a page without choices. Text that doesn't fit in three lines is
split across extra pages automatically. Markup (colours, pauses...) is in textmarkup.py.

Controls, as in Deltarune: Z / Enter moves on once a page has finished typing,
X / Shift finishes it at once, arrow keys pick a choice. The mouse works too.

(19d) A box that wasn't showing grows open from its middle (OPEN_TIME) before the text
starts; the pages after it in the same talk don't. grow = False turns that off (battles).
"""
import math
import random
from typing import Any

import pygame

from textmarkup import parse
import ui   # (19d fix 1: ui.ANIMATIONS)
from ui import HEART, HEART_RED, WHITE, YELLOW, play_sound   # (19d fix 1: the heart lives in ui.py now)

CONFIRM_KEYS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
SKIP_KEYS = (pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT)


class TextBox:
    LINES = 3                 # lines of text per page, as in Deltarune
    HEIGHT = 200
    MARGIN = 64               # gap to the screen's left/right edges
    EDGE = 20                 # gap to the top/bottom edge
    PAD_X, PAD_Y = 40, 30
    FACE_AREA = 170           # width kept for a portrait
    OPEN_TIME = 0.12          # (19d) seconds to grow open from the middle
    BLIP_GAP = 0.05           # shortest time between two voice blips
    face: Any
    voice: Any
    choices: list
    on_done: Any
    on_pick: Any
    locked: bool
    text_x: int
    chunks: list
    shown: int
    last_blip: float
    selected: int

    def __init__(self, font_obj, panel, screen_size=(1280, 720)):
        self.font = font_obj
        self.line_h = font_obj.get_height() + 4
        width, height = screen_size
        size = (width - 2 * self.MARGIN, self.HEIGHT)
        self.bottom_rect = pygame.Rect(self.MARGIN, height - self.EDGE - self.HEIGHT, *size)
        self.top_rect = pygame.Rect(self.MARGIN, self.EDGE, *size)
        self.rect = self.bottom_rect
        self.background = panel.build(size)
        self.active = False
        self.time = 0.0
        self.grow = True          # (19d)
        self.opening = None       # seconds since it started growing open (None: open)
        self.ended_at = -1.0      # when the last page ended (a page straight after doesn't grow)
        self.warnings = []
        self._glyphs = {}     # (char, colour) -> rendered letter
        self._widths = {}
        self._reset_page()

    # --- Showing a page ---

    def say(self, text, face=None, voice=None, choices=(), on_done=None, top=False, on_pick=None, locked=False):
        """Show a page of text. face: a Surface or None; voice: a function that plays
        one blip, or None for silence; choices: up to 4 short strings. (20a) on_pick(index):
        picking a choice calls it and the page stays (a vote; choose() ends it); locked: Z
        doesn't move past the page (someone else does)."""
        if self.grow and ui.ANIMATIONS and not self.active and self.time - self.ended_at > 0.05:
            self.opening = 0.0   # (19d: it wasn't showing: grow open first)
        self._reset_page()
        self.rect = self.top_rect if top else self.bottom_rect
        self.face = self._scale_face(face) if face is not None else None
        self.voice = voice
        self.choices = [str(c) for c in choices][:4]
        self.on_done = on_done
        self.on_pick, self.locked = on_pick, locked

        glyphs, self.warnings = parse(text)
        self.text_x = self.PAD_X + (self.FACE_AREA if self.face else 0)
        width = self.rect.width - self.text_x - self.PAD_X
        lines = self._wrap(glyphs, width)
        rows = self._place_choices(width) if self.choices else 0

        chunks = [lines[i:i + self.LINES] for i in range(0, len(lines), self.LINES)] or [[]]
        keep = self.LINES - rows
        if rows and len(chunks[-1]) > keep:  # leave room under the text for the choices
            last = chunks.pop()
            chunks += [last[:-keep], last[-keep:]] if keep else [last, []]
        self.chunks = chunks
        self.active = True
        self._start_chunk(0)

    @property
    def typing(self):
        return self.active and self.shown < len(self.sequence)

    @property
    def choosing(self):
        return (self.active and not self.typing and bool(self.choices)
                and self.chunk == len(self.chunks) - 1)

    def finish_page(self):
        """Show the rest of this page at once (the X key)."""
        self.shown = len(self.sequence)

    def confirm(self):
        """The Z key: move on once the page has finished typing."""
        if not self.active or self.typing:
            return
        if self.choosing:
            self._pick(self.selected)
        elif self.chunk < len(self.chunks) - 1:
            self._start_chunk(self.chunk + 1)
        elif not self.locked:
            self._end(None)

    def _pick(self, index):
        if self.on_pick is not None:   # (20a: a vote)
            play_sound("click")
            self.on_pick(index)
        elif not self.locked:
            self._end(index)

    def choose(self, index):
        """(20a) The vote is over: on with this choice."""
        if self.active:
            self._end(index)

    def close(self):
        """Take the box away without calling on_done (e.g. leaving the world)."""
        self.active = False
        self.on_done = None
        self.opening = None
        self.ended_at = -1.0

    # --- Every frame ---

    def update(self, dt):
        self.time += dt
        if self.opening is not None:   # (19d) growing open: the text waits
            self.opening += dt
            if self.opening < self.OPEN_TIME:
                return
            self.opening = None
        if not self.typing:
            return
        self.timer += dt
        while self.shown < len(self.sequence) and self.timer >= self.sequence[self.shown][0].delay:
            glyph = self.sequence[self.shown][0]
            self.timer -= glyph.delay
            self.shown += 1
            if self.voice and glyph.char.isalnum() and self.time - self.last_blip >= self.BLIP_GAP:
                self.last_blip = self.time
                self.voice()

    def handle_event(self, evt):
        """Returns True if the text box used the event."""
        if not self.active:
            return False
        if evt.type == pygame.KEYDOWN:
            if evt.key in CONFIRM_KEYS:
                self.confirm()
            elif evt.key in SKIP_KEYS:
                self.finish_page()
            elif self.choosing and evt.key in (pygame.K_LEFT, pygame.K_UP):
                self._move_choice(-1)
            elif self.choosing and evt.key in (pygame.K_RIGHT, pygame.K_DOWN):
                self._move_choice(1)
            else:
                return False
            return True
        if evt.type == pygame.MOUSEMOTION and self.choosing:
            index: Any = self._choice_at(evt.pos)
            if index is not None and index != self.selected:
                self.selected = index
                play_sound("hover")
            return True
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            if self.choosing:
                index = self._choice_at(evt.pos)
                if index is not None:
                    self.selected = index
                    self._pick(index)
            elif self.typing:
                self.finish_page()
            else:
                self.confirm()
            return True
        return False

    def draw(self, surface):
        if not self.active:
            return
        if self.opening is not None:   # (19d) growing open from the middle
            k = max(0.05, min(1.0, self.opening / self.OPEN_TIME))
            height = max(2, round(self.rect.height * (1 - (1 - k) ** 2)))
            grown = pygame.transform.scale(self.background, (self.rect.width, height))
            surface.blit(grown, (self.rect.x, self.rect.centery - height // 2))
            return
        surface.blit(self.background, self.rect)
        if self.face is not None:
            fx = self.rect.x + self.PAD_X // 2 + (self.FACE_AREA - self.face.get_width()) // 2
            fy = self.rect.centery - self.face.get_height() // 2
            surface.blit(self.face, (fx, fy))

        shake_rng = random.Random(int(self.time * 20))  # jitter changes 20 times a second
        for index in range(self.shown):
            glyph, x, line = self.sequence[index]
            if glyph.char in " \n":
                continue
            dx = dy = 0
            if glyph.shake:
                dx, dy = shake_rng.randint(-1, 1) * 2, shake_rng.randint(-1, 1) * 2
            if glyph.wave:
                dy += round(math.sin(self.time * 8 + index * 0.6) * 3)
            surface.blit(self._glyph(glyph.char, glyph.color),
                         (self.rect.x + self.text_x + x + dx,
                          self.rect.y + self.PAD_Y + line * self.line_h + dy))

        if self.choosing:
            for k, (text, (cx, cy)) in enumerate(zip(self.choices, self.choice_spots)):
                color = YELLOW if k == self.selected else WHITE
                label = self.font.render(text, True, color)
                surface.blit(label, (self.rect.x + cx, self.rect.y + cy))
                if k == self.selected:
                    self._draw_heart(surface, self.rect.x + cx - 30,
                                     self.rect.y + cy + (label.get_height() - 15) // 2)
        elif not self.typing and (self.time % 0.8) < 0.5 and not (self.locked and self.chunk == len(self.chunks) - 1):
            # the blinking "more" arrow
            self._draw_arrow(surface, self.rect.right - self.PAD_X, self.rect.bottom - 26)

    # --- Inner workings ---

    def _reset_page(self):
        self.chunks, self.chunk = [[]], 0
        self.sequence, self.shown, self.timer = [], 0, 0.0
        self.choices, self.choice_spots, self.selected = [], [], 0
        self.face = self.voice = self.on_done = None
        self.on_pick, self.locked = None, False   # (20a)
        self.text_x = self.PAD_X
        self.last_blip = -1.0

    def _start_chunk(self, index):
        self.chunk = index
        self.sequence = [(glyph, x, line) for line, items in enumerate(self.chunks[index])
                         for glyph, x in items]
        self.shown, self.timer, self.selected = 0, 0.0, 0

    def _end(self, choice):
        if choice is not None:
            play_sound("click")
        callback, self.on_done = self.on_done, None
        self.active = False
        self.ended_at = self.time
        if callback:
            callback(choice)  # may call say() again for the next page

    def _move_choice(self, step):
        self.selected = (self.selected + step) % len(self.choices)
        play_sound("hover")

    def _width(self, char):
        if char not in self._widths:
            self._widths[char] = self.font.size(char)[0]
        return self._widths[char]

    def _glyph(self, char, color):
        key = (char, color)
        if key not in self._glyphs:
            self._glyphs[key] = self.font.render(char, True, color)
        return self._glyphs[key]

    def _wrap(self, glyphs, width):
        """Lay glyphs out in lines no wider than `width`. Lines starting with "* " wrap
        with their continuation lines indented under the text, as in Deltarune."""
        lines, carried = [], 0.0
        source, current = [], []
        for glyph in glyphs:  # split on line breaks; a break's pause moves to the next letter
            if glyph.char == "\n":
                source.append(current)
                current = []
                carried += glyph.delay
                continue
            if carried:
                glyph.delay += carried
                carried = 0.0
            current.append(glyph)
        source.append(current)

        for paragraph in source:
            text = "".join(g.char for g in paragraph)
            indent = self._width("*") + self._width(" ") if text.startswith("* ") else 0
            words, word = [], []
            for glyph in paragraph:
                word.append(glyph)
                if glyph.char == " ":
                    words.append(word)
                    word = []
            if word:
                words.append(word)

            line, x = [], 0
            for word in words:
                word_w = sum(self._width(g.char) for g in word if g.char != " ")
                if line and x + word_w > width:
                    lines.append(line)
                    line, x = [], indent
                    while word and word[0].char == " ":
                        word = word[1:]
                for glyph in word:
                    w = self._width(glyph.char)
                    if x + w > width and line and glyph.char != " ":  # a word longer than a line
                        lines.append(line)
                        line, x = [], indent
                    line.append((glyph, x))
                    x += w
            lines.append(line)
        return lines

    def _place_choices(self, width):
        """Work out where each choice goes; returns how many text lines they need (1 or 2)."""
        n = len(self.choices)
        widths = [self.font.size(c)[0] + 40 for c in self.choices]  # 40: room for the heart
        rows = 1 if sum(widths) <= width or n <= 1 else 2
        per_row = math.ceil(n / rows)
        bottom_line = self.LINES - rows
        self.choice_spots = []
        for k in range(n):
            row, col = divmod(k, per_row)
            slot = width / per_row
            x = self.text_x + 40 + int(col * slot)
            y = self.PAD_Y + (bottom_line + row) * self.line_h
            self.choice_spots.append((x, y))
        return rows

    def _choice_at(self, pos):
        for k, (text, (cx, cy)) in enumerate(zip(self.choices, self.choice_spots)):
            w, h = self.font.size(text)
            area = pygame.Rect(self.rect.x + cx - 34, self.rect.y + cy - 4, w + 44, h + 8)
            if area.collidepoint(pos):
                return k
        return None

    def _scale_face(self, face):
        w, h = face.get_size()
        limit_w, limit_h = self.FACE_AREA - 20, self.HEIGHT - 40
        scale = max(1, min(limit_w // max(w, 1), limit_h // max(h, 1)))
        if w * scale > limit_w or h * scale > limit_h:  # too big even at 1x: shrink to fit
            ratio = min(limit_w / w, limit_h / h)
            return pygame.transform.scale(face, (max(1, int(w * ratio)), max(1, int(h * ratio))))
        return pygame.transform.scale(face, (w * scale, h * scale)) if scale > 1 else face

    @staticmethod
    def _draw_heart(surface, x, y, size=3):
        for row, pattern in enumerate(HEART):
            for col, cell in enumerate(pattern):
                if cell == "X":
                    surface.fill(HEART_RED, (x + col * size, y + row * size, size, size))

    @staticmethod
    def _draw_arrow(surface, x, y):
        for row in range(6):  # a small downward triangle
            surface.fill(WHITE, (x - 6 + row, y + row, 12 - 2 * row, 1))
