"""Reusable pygame UI widgets.

Widget  base class: what a Menu needs from anything it holds
Label   plain text
Button  clickable text
Toggle  a button that flips between "Label: On" and "Label: Off"
Slider  a 0.0 - 1.0 slider with a label and a percentage readout
Panel   a bordered box that can be built at any size (9-slice or drawn in code)
Menu    a panel with widgets stacked down the middle; it sizes itself to fit
Toast   a short message at the bottom of the screen that fades away
TextBlock  wrapped text in a fixed-size box, each paragraph in its own colour
ListBox    a scrolling list of rows (title + smaller line) to pick from
Row        widgets side by side, e.g. a row of buttons
Column     widgets stacked, e.g. two options beside a picture
TextField  a box to type into (names, bios)
Cycle      a button that steps through a few options: "Voice: < low >"
KeyRepeat  (17b fix 1) holding Backspace keeps deleting, wherever you type
with_paste, clip_key  (19e fix 2) Ctrl+V, Ctrl+C and Ctrl+X, wherever you type
Glide      (19d fix 1) something that glides where it's put next: the SOUL heart that
           points at buttons (in every Menu, and the shop's and battle's lists)

(19d fix 1) ANIMATIONS (Settings > Animations, on to start): menus slide in and fade out,
the heart glides, messages slide in and fade, text boxes grow. Off, they all just appear.

Widgets play "hover" and "click" sounds through set_sound_player(). Until it
is called they are silent, so this file doesn't depend on audio.py.
"""
import math
import time
from typing import Any

import pygame

import desktop

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
YELLOW = (255, 255, 0)
GREY = (170, 170, 170)
DISABLED = (100, 100, 100)
HOVER_BG = (70, 70, 70)

ANIMATIONS: bool = True   # (19d fix 1) Settings > Animations

# The SOUL heart, 5 x 5 cells (textbox.py, the shop and battles use it too)
HEART = ("XX.XX",
         "XXXXX",
         "XXXXX",
         ".XXX.",
         "..X..")
HEART_RED = (255, 0, 0)


def draw_heart(surface, x, y, size=3, color=HEART_RED):
    """(19d fix 1) The heart with its top-left at (x, y): 5 x 5 cells of size pixels."""
    for row, pattern in enumerate(HEART):
        for col, cell in enumerate(pattern):
            if cell == "X":
                surface.fill(color, (x + col * size, y + row * size, size, size))


class Glide:
    """(19d fix 1) A cursor that glides to where it's put instead of jumping there.

        x, y = GLIDE.at("shop", x, y)   each frame it's drawn: where to draw it now

    Each key is its own cursor. One not drawn for a moment (GAP), or with ANIMATIONS off,
    starts where it's put."""

    SPEED = 22.0   # how quickly it closes the distance (per second, exponential)
    GAP = 0.3

    def __init__(self):
        self.spots = {}

    def at(self, key, x, y, now=None):
        now = time.perf_counter() if now is None else now
        spot: Any = self.spots.get(key)
        if spot is None or not ANIMATIONS or now - spot[2] > self.GAP:
            cx, cy = float(x), float(y)
        else:
            k = 1 - math.exp(-self.SPEED * max(0.0, now - spot[2]))
            cx, cy = spot[0] + (x - spot[0]) * k, spot[1] + (y - spot[1]) * k
            if abs(cx - x) < 0.5 and abs(cy - y) < 0.5:
                cx, cy = float(x), float(y)
        self.spots[key] = [cx, cy, now]
        return round(cx), round(cy)

    def forget(self, key):
        self.spots.pop(key, None)


GLIDE = Glide()

_sound_player: Any = None


def set_sound_player(play):
    """Give widgets a function that plays a sound by name, e.g. audio.play_sfx.

    None makes them silent again.
    """
    global _sound_player
    _sound_player = play


def play_sound(name):
    """Play a UI sound by name. Does nothing for name=None or with no player set."""
    if name and _sound_player:
        _sound_player(name)


def wrap_text(font_obj, text, max_width):
    """Split text into lines no wider than max_width. Words too long for a line are cut."""
    lines = []
    for paragraph in str(text).splitlines() or [""]:
        line = ""
        for word in paragraph.split(" "):
            while font_obj.size(word)[0] > max_width and len(word) > 1:
                cut = len(word) - 1  # a long word or path: split it where it fits
                while cut > 1 and font_obj.size(word[:cut])[0] > max_width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if line and font_obj.size(candidate)[0] > max_width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return lines


def fit_text(font_obj, text, max_width):
    """Shorten text with '...' so it fits in max_width."""
    if font_obj.size(text)[0] <= max_width:
        return text
    while text and font_obj.size(text + "...")[0] > max_width:
        text = text[:-1]
    return text.rstrip() + "..."


class Widget:
    """Base class for anything a Menu can hold.

    A Menu only needs a `rect` (size and position) plus these hooks.
    """

    def __init__(self):
        self.rect = pygame.Rect(0, 0, 0, 0)

    def set_center(self, center):
        self.rect.center = center

    def update(self, pos):
        """Called every frame with the mouse position."""

    def draw(self, surface):
        """Called every frame while the menu is visible."""

    def handle_event(self, evt):
        """Called for every pygame event while the menu is visible."""

    def reset(self):
        """Called when the menu closes: clear any hover or drag state."""


class Label(Widget):
    """Non-interactive text."""

    def __init__(self, text, font_obj, center=(0, 0), color=WHITE, padding=10):
        super().__init__()
        self.text = text
        self.font = font_obj
        self.color = color
        self.padding = padding

        self.text_surface = font_obj.render(text, True, color)
        self.text_rect = self.text_surface.get_rect(center=center)

        # Invisible rect (slightly bigger than text)
        self.rect = self.text_rect.inflate(padding * 2, padding * 2)

    def set_center(self, center):
        # Recompute text rect and collision rect when center changes
        self.text_rect = self.text_surface.get_rect(center=center)
        self.rect = self.text_rect.inflate(self.padding * 2, self.padding * 2)

    def set_text(self, text):
        """Change the text now, keeping it centred where it was."""
        self.text = text
        self._render(self.color)

    def _render(self, color):
        """Re-render the text in `color` and keep text_rect and rect in sync with it."""
        self.text_surface = self.font.render(self.text, True, color)
        self.text_rect = self.text_surface.get_rect(center=self.text_rect.center)
        self.rect = self.text_rect.inflate(self.padding * 2, self.padding * 2)

    def draw(self, surface):
        self._render(self.color)
        surface.blit(self.text_surface, self.text_rect)


# re-usable class for buttons.
class Button(Label):
    """Clickable text that highlights when the mouse is over it.

    hover_sound and click_sound are sound names; None makes that one silent.
    A disabled button (enabled = False) is greyed out and ignores the mouse.
    """

    def __init__(self, text, font_obj, center, callback,
                 text_color=WHITE, hover_color=YELLOW, padding=10,
                 hover_sound="hover", click_sound="click"):
        super().__init__(text, font_obj, center, text_color, padding)
        self.callback = callback
        self.hover_color = hover_color
        self.hover_sound = hover_sound
        self.click_sound = click_sound
        self.hovered = False
        self.enabled = True

    def update(self, pos):
        was_hovered = self.hovered
        self.hovered = self.enabled and self.rect.collidepoint(pos)
        if self.hovered and not was_hovered:  # only on arrival, not every frame
            play_sound(self.hover_sound)

    def draw(self, surface):
        if not self.enabled:
            self._render(DISABLED)
            surface.blit(self.text_surface, self.text_rect)
            return
        self._render(self.hover_color if self.hovered else self.color)

        # Optional hover background
        if self.hovered:
            pygame.draw.rect(
                surface,
                HOVER_BG,
                self.rect,
                border_radius=6
            )

        surface.blit(self.text_surface, self.text_rect)

    def handle_event(self, evt):
        if (self.enabled
                and evt.type == pygame.MOUSEBUTTONDOWN
                and evt.button == 1
                and self.rect.collidepoint(evt.pos)):
            self.callback()
            # After the callback, so it obeys what the click changed (e.g. Mute)
            play_sound(self.click_sound)

    def reset(self):
        self.hovered = False


class Toggle(Button):
    """A button that reads "Label: On" or "Label: Off" and flips when clicked.

    on_change(new_value) runs after each click. If the real state ends up different
    from what was asked for, call set_value() afterwards to correct the display.
    """

    def __init__(self, label, font_obj, value, on_change, **button_options):
        self.label = label
        self.value = bool(value)
        self.on_change = on_change
        super().__init__(self._caption(), font_obj, (0, 0), self._clicked, **button_options)

    def _caption(self):
        return f"{self.label}: {'On' if self.value else 'Off'}"

    def _clicked(self):
        self.set_value(not self.value)
        self.on_change(self.value)

    def set_value(self, value):
        self.value = bool(value)
        self.text = self._caption()


class Slider(Widget):
    """A horizontal 0.0 - 1.0 slider with a label and a percentage readout.

    on_change(value)  runs every time the value changes while dragging (live feedback).
    on_release(value) runs once when the mouse button is let go (a good time to save).
    step              size of each notch; it should divide 1.0 evenly (0.05, 0.1, 0.25 ...).
    release_sound     sound played after on_release, e.g. to hear a new effects volume.
    """

    TRACK_HEIGHT = 14
    HANDLE_WIDTH = 12
    HANDLE_HEIGHT = 30
    LABEL_GAP = 6
    OUTLINE = 2

    def __init__(self, label, font_obj, value, width=360, step=0.05,
                 on_change=None, on_release=None,
                 color=WHITE, hover_color=YELLOW,
                 hover_sound="hover", release_sound=None):
        super().__init__()
        self.label = label
        self.font = font_obj
        self.step = step
        self.on_change = on_change
        self.on_release = on_release
        self.color = color
        self.hover_color = hover_color
        self.hover_sound = hover_sound
        self.release_sound = release_sound

        self.value: Any = self.snap(value)
        self.hovered = False
        self.dragging = False

        height = font_obj.get_height() + self.LABEL_GAP + self.HANDLE_HEIGHT
        self.rect = pygame.Rect(0, 0, width, height)
        self.track = pygame.Rect(0, 0, 0, 0)
        self._update_track()

    def set_center(self, center):
        self.rect.center = center
        self._update_track()

    def update(self, pos):
        was_hovered = self.hovered
        self.hovered = self._grab_area().collidepoint(pos)
        if self.hovered and not was_hovered and not self.dragging:
            play_sound(self.hover_sound)

    def handle_event(self, evt):
        if (evt.type == pygame.MOUSEBUTTONDOWN
                and evt.button == 1
                and self._grab_area().collidepoint(evt.pos)):
            self.dragging = True
            self._set_from_x(evt.pos[0])
        elif evt.type == pygame.MOUSEMOTION and self.dragging:
            self._set_from_x(evt.pos[0])
        elif evt.type == pygame.MOUSEBUTTONUP and evt.button == 1 and self.dragging:
            self._finish_drag()

    def reset(self):
        self.hovered = False
        if self.dragging:  # the menu closed mid-drag, so keep what the player picked
            self._finish_drag()

    def draw(self, surface):
        color = self.hover_color if (self.hovered or self.dragging) else self.color

        # Label on the left, percentage on the right
        name = self.font.render(self.label, True, color)
        percent = self.font.render(f"{round(self.value * 100)}%", True, color)
        surface.blit(name, (self.rect.left, self.rect.top))
        surface.blit(percent, (self.rect.right - percent.get_width(), self.rect.top))

        # Track: outline, black inside, then the filled part up to the handle
        track = self.track
        handle_x = track.left + round(self.value * track.width)
        surface.fill(color, track.inflate(self.OUTLINE * 2, self.OUTLINE * 2))
        surface.fill(BLACK, track)
        surface.fill(color, (track.left, track.top, handle_x - track.left, track.height))

        # Handle, with a black rim so it stands out from the filled part
        handle = pygame.Rect(0, 0, self.HANDLE_WIDTH, self.HANDLE_HEIGHT)
        handle.center = (handle_x, track.centery)
        surface.fill(BLACK, handle.inflate(self.OUTLINE * 2, self.OUTLINE * 2))
        surface.fill(color, handle)

    def snap(self, value):
        value = min(1.0, max(0.0, float(value)))
        return min(1.0, round(round(value / self.step) * self.step, 4))

    def _update_track(self):
        half_handle = self.HANDLE_WIDTH // 2
        row_center = self.rect.bottom - self.HANDLE_HEIGHT // 2
        self.track = pygame.Rect(self.rect.left + half_handle,
                                 row_center - self.TRACK_HEIGHT // 2,
                                 self.rect.width - 2 * half_handle,
                                 self.TRACK_HEIGHT)

    def _grab_area(self):
        """Where a click starts a drag: the track, the handle's full size and a bit of slack."""
        return self.track.inflate(self.HANDLE_WIDTH, self.HANDLE_HEIGHT - self.TRACK_HEIGHT + 8)

    def _set_from_x(self, x):
        new_value = self.snap((x - self.track.left) / self.track.width)
        if new_value != self.value:
            self.value = new_value
            if self.on_change:
                self.on_change(self.value)

    def _finish_drag(self):
        self.dragging = False
        if self.on_release:
            self.on_release(self.value)
        play_sound(self.release_sound)


class TextBlock(Widget):
    """Wrapped text in a box of fixed size, so a menu's layout doesn't jump when it changes.

    set_lines([(text, colour), ...]) or set_text(text). Lines past the box are cut off.
    """

    def __init__(self, font_obj, width, lines, align="left"):
        super().__init__()
        self.font = font_obj
        self.align = align
        self.max_lines = lines
        self.rect = pygame.Rect(0, 0, width, lines * font_obj.get_height())
        self._rendered = []

    def set_text(self, text, color=WHITE):
        self.set_lines([(text, color)])

    def set_lines(self, paragraphs):
        lines = []
        for text, color in paragraphs:
            lines += [(line, color) for line in wrap_text(self.font, text, self.rect.width)]
        if len(lines) > self.max_lines:
            last_text, last_color = lines[self.max_lines - 1]
            lines = lines[:self.max_lines - 1] + [
                (fit_text(self.font, last_text + " ...", self.rect.width), last_color)]
        self._rendered = [self.font.render(text, True, color) for text, color in lines]

    def draw(self, surface):
        y = self.rect.top
        for line in self._rendered:
            if self.align == "center":
                x = self.rect.centerx - line.get_width() // 2
            else:
                x = self.rect.left
            surface.blit(line, (x, y))
            y += self.font.get_height()


class ListBox(Widget):
    """A scrolling list of rows to pick from: a title with a smaller grey line under it.

    `rows` is how many rows show at once; the box sizes itself to fit them.
    set_items([(title, subtitle, title_colour), ...], selected=index)
    on_select(index) runs when a row is clicked. The mouse wheel scrolls.
    """

    PAD = 8
    SELECTED_BG = (60, 60, 60)
    HOVER_BG = (32, 32, 32)

    def __init__(self, font_obj, small_font, width, rows, on_select=None,
                 empty_text="Nothing here"):
        super().__init__()
        self.font = font_obj
        self.small = small_font
        self.row_h = font_obj.get_height() + small_font.get_height() + self.PAD * 2
        self.rect = pygame.Rect(0, 0, width, self.row_h * rows)
        self.on_select = on_select
        self.empty_text = empty_text
        self.items = []
        self.selected = None
        self.hover = None
        self.scroll = 0
        self._mouse = (-1, -1)

    def set_items(self, items, selected=None):
        self.items = list(items)
        valid = selected is not None and 0 <= selected < len(self.items)
        self.selected = selected if valid else None
        self.hover = None
        self._clamp_scroll()
        if self.selected is not None:
            self.scroll_to(self.selected)

    def scroll_to(self, index):
        top = index * self.row_h
        if top < self.scroll:
            self.scroll = top
        elif top + self.row_h > self.scroll + self.rect.height:
            self.scroll = top + self.row_h - self.rect.height
        self._clamp_scroll()

    def update(self, pos):
        self._mouse = pos
        was = self.hover
        self.hover = self._row_at(pos)
        if self.hover is not None and self.hover != was:
            play_sound("hover")

    def handle_event(self, evt):
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            index = self._row_at(evt.pos)
            if index is not None:
                self.selected = index
                if self.on_select:
                    self.on_select(index)
                play_sound("click")
        elif evt.type == pygame.MOUSEWHEEL and self.rect.collidepoint(self._mouse):
            self.scroll -= evt.y * self.row_h
            self._clamp_scroll()

    def reset(self):
        self.hover = None

    def draw(self, surface):
        w, h = self.rect.size
        canvas = pygame.Surface((w, h), pygame.SRCALPHA)
        if not self.items:
            text = self.small.render(self.empty_text, True, GREY)
            canvas.blit(text, ((w - text.get_width()) // 2, (h - text.get_height()) // 2))
        scrollable = self._max_scroll() > 0
        text_w = w - self.PAD * 2 - (14 if scrollable else 0)
        first = self.scroll // self.row_h
        last = min(len(self.items), (self.scroll + h) // self.row_h + 1)
        for i in range(first, last):
            title, subtitle, color = self.items[i]
            y = i * self.row_h - self.scroll
            if i == self.selected:
                canvas.fill(self.SELECTED_BG, (0, y, w, self.row_h))
                canvas.fill(YELLOW, (0, y, 4, self.row_h))
                if color == WHITE:
                    color = YELLOW
            elif i == self.hover:
                canvas.fill(self.HOVER_BG, (0, y, w, self.row_h))
            canvas.blit(self.font.render(fit_text(self.font, title, text_w), True, color),
                        (self.PAD + 6, y + self.PAD))
            canvas.blit(self.small.render(fit_text(self.small, subtitle, text_w), True, GREY),
                        (self.PAD + 6, y + self.PAD + self.font.get_height()))
        if scrollable:
            track = h - 8
            thumb = max(24, track * h // (len(self.items) * self.row_h))
            top = 4 + (track - thumb) * self.scroll // self._max_scroll()
            canvas.fill(GREY, (w - 10, top, 5, thumb))
        pygame.draw.rect(canvas, WHITE, canvas.get_rect(), width=2)
        surface.blit(canvas, self.rect)

    def _row_at(self, pos):
        if not self.rect.collidepoint(pos):
            return None
        index = (pos[1] - self.rect.top + self.scroll) // self.row_h
        return index if 0 <= index < len(self.items) else None

    def _max_scroll(self):
        return max(0, len(self.items) * self.row_h - self.rect.height)

    def _clamp_scroll(self):
        self.scroll = min(max(self.scroll, 0), self._max_scroll())


class Row(Widget):
    """Widgets placed side by side and centred as a group, e.g. a row of buttons."""

    def __init__(self, widgets, spacing=28):
        super().__init__()
        self.widgets = widgets
        self.spacing = spacing
        self.measure()

    def measure(self):
        """Size to fit the widgets as they are now (a button's text can change)."""
        widgets = self.widgets
        width = sum(w.rect.width for w in widgets) + self.spacing * max(len(widgets) - 1, 0)
        height: int = max((w.rect.height for w in widgets), default=0)
        self.rect = pygame.Rect(self.rect.x, self.rect.y, width, height)

    def set_center(self, center):
        self.measure()
        self.rect.center = center
        x = self.rect.left
        for widget in self.widgets:
            widget.set_center((x + widget.rect.width // 2, self.rect.centery))
            x += widget.rect.width + self.spacing

    def update(self, pos):
        for widget in self.widgets:
            widget.update(pos)

    def draw(self, surface):
        for widget in self.widgets:
            widget.draw(surface)

    def handle_event(self, evt):
        for widget in self.widgets:
            widget.handle_event(evt)

    def reset(self):
        for widget in self.widgets:
            widget.reset()


class Column(Row):
    """Widgets stacked top to bottom, centred on one line, e.g. options beside a picture."""

    def __init__(self, widgets, spacing=10):
        super().__init__(widgets, spacing)

    def measure(self):
        widgets = self.widgets
        width: int = max((w.rect.width for w in widgets), default=0)
        height = sum(w.rect.height for w in widgets) + self.spacing * max(len(widgets) - 1, 0)
        self.rect = pygame.Rect(self.rect.x, self.rect.y, width, height)

    def set_center(self, center):
        self.measure()
        self.rect.center = center
        y = self.rect.top
        for widget in self.widgets:
            widget.set_center((self.rect.centerx, y + widget.rect.height // 2))
            y += widget.rect.height + self.spacing


class TextField(Widget):
    """A box to type into. Click it, or call focus(), then type; Backspace deletes
    (Ctrl+Backspace a whole word) and Enter or Tab calls on_enter. Only one field
    takes typing at a time. With lines > 1 the text wraps, like a bio.
    (19e fix 2) Ctrl+V pastes, Ctrl+C copies what's in the box and Ctrl+X takes it out.

    Characters the font can't draw are left out, so nothing shows up as empty boxes.
    """
    focused = None        # the field being typed into, if any
    PAD = 10
    _last_event = None    # so one key press can't act on two fields (Tab moves focus)

    def __init__(self, font_obj, width, max_chars, lines=1, placeholder="", on_enter=None):
        super().__init__()
        self.font = font_obj
        self.max_chars = max_chars
        self.lines = lines
        self.placeholder = placeholder
        self.on_enter = on_enter
        self.text = ""
        self.line_h = font_obj.get_height() + 2
        self.rect = pygame.Rect(0, 0, width, lines * self.line_h + 2 * self.PAD)
        self.hovered = False
        self.frames = 0       # for the blinking caret

    @property
    def has_focus(self):
        return TextField.focused is self

    def set_text(self, text):
        self.text = "".join(ch for ch in str(text) if self._drawable(ch))[:self.max_chars]

    def focus(self):
        TextField.focused = self
        self.frames = 0
        pygame.key.start_text_input()

    def blur(self):
        if TextField.focused is self:
            TextField.focused = None
            pygame.key.stop_text_input()

    def update(self, pos):
        self.hovered = self.rect.collidepoint(pos)
        self.frames += 1

    def handle_event(self, evt):
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            if self.rect.collidepoint(evt.pos):
                if not self.has_focus:
                    self.focus()
                    play_sound("click")
            return
        if not self.has_focus or evt is TextField._last_event:
            return
        TextField._last_event = evt
        if evt.type == pygame.TEXTINPUT:
            added = "".join(ch for ch in evt.text if self._drawable(ch))
            self.text = (self.text + added)[:self.max_chars]
            self.frames = 0
        elif evt.type == pygame.KEYDOWN:
            self.text = clip_key(evt, self.text)   # (19e fix 2)
            if evt.key == pygame.K_BACKSPACE and self.text:
                if pygame.key.get_mods() & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0)):   # (18a fix 1: Cmd on a Mac)
                    trimmed = self.text.rstrip()
                    cut = trimmed.rfind(" ") + 1
                    self.text = trimmed[:cut]
                else:
                    self.text = self.text[:-1]
                self.frames = 0
            elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB) and self.on_enter:
                self.on_enter()

    def reset(self):
        self.hovered = False
        self.blur()

    def draw(self, surface):
        border = YELLOW if self.has_focus else (WHITE if self.hovered else GREY)
        surface.fill(border, self.rect)
        surface.fill((20, 20, 20), self.rect.inflate(-4, -4))
        inner = self.rect.width - 2 * self.PAD
        x, y = self.rect.x + self.PAD, self.rect.y + self.PAD
        if not self.text and not self.has_focus:
            surface.blit(self.font.render(fit_text(self.font, self.placeholder, inner), True, DISABLED),
                         (x, y))
            return
        if self.lines == 1:
            shown = [self._tail(self.text, inner - 12)]
        else:
            shown = wrap_text(self.font, self.text, inner - 12)[-self.lines:]
        for row, line in enumerate(shown):
            surface.blit(self.font.render(line, True, WHITE), (x, y + row * self.line_h))
        if self.has_focus and (self.frames // 30) % 2 == 0:
            last = shown[-1] if shown else ""
            caret_x = x + (self.font.size(last)[0] if last else 0) + 2
            caret_y = y + (len(shown) - 1) * self.line_h
            surface.fill(WHITE, (caret_x, caret_y + 2, 3, self.font.get_height() - 4))

    def _tail(self, text, width):
        """The end of the text, as much as fits (single-line fields scroll left)."""
        while text and self.font.size(text)[0] > width:
            text = text[1:]
        return text

    def _drawable(self, ch):
        if not ch.isprintable():
            return False
        metrics = self.font.metrics(ch)
        return bool(metrics) and metrics[0] is not None


class Cycle(Button):
    """A button that steps through options and reads "Label: < Option >".
    Click for the next option, right-click for the one before; on_change(value) runs
    after each step. `names` maps options to what's shown (optional). `refresh`, if
    given, returns fresh (options, names) before each step, e.g. files that can change."""

    def __init__(self, label, font_obj, options, value, on_change=None, names=None,
                 refresh=None, **button_options):
        self.label = label
        self.options = list(options) or [value]
        self.names = names or {}
        self.on_change = on_change
        self.refresh = refresh
        self.value = value if value in self.options else self.options[0]
        super().__init__(self._caption(), font_obj, (0, 0), lambda: self.step(1), **button_options)

    def _caption(self):
        name = self.names.get(self.value, str(self.value))
        return f"{self.label}: < {name} >" if len(self.options) > 1 else f"{self.label}: {name}"

    def set_options(self, options, value, names=None):
        self.options = list(options) or [value]
        if names is not None:
            self.names = names
        self.set_value(value)

    def set_value(self, value):
        self.value = value if value in self.options else self.options[0]
        self.text = self._caption()

    def step(self, direction):
        if self.refresh is not None:
            options, names = self.refresh()
            self.set_options(options, self.value, names)
        if len(self.options) < 2:
            return
        index = (self.options.index(self.value) + direction) % len(self.options)
        self.set_value(self.options[index])
        if self.on_change:
            self.on_change(self.value)

    def handle_event(self, evt):
        if (self.enabled and evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 3
                and self.rect.collidepoint(evt.pos)):
            self.step(-1)
            play_sound(self.click_sound)
            return
        super().handle_event(evt)


class Panel:
    """A bordered box that can be built at any size.

    Panel.procedural()                          crisp border drawn in code, no art needed
    Panel.from_image(image, slice_px, scale=1)  9-slice built from your own PNG

    A 9-slice cuts the image into 9 pieces. The 4 corners stay crisp, the 4 edges
    stretch along their length and the middle stretches to fill. `slice_px` is how
    thick the border is in the image (pixels from the edge to where the plain fill
    starts) and `scale` multiplies the border on screen (2 = double size). Scaling is
    nearest-neighbour, so pixel art stays sharp.
    """

    def __init__(self, image=None, slice_px: Any = 0, scale=1,
                 border=6, border_color=WHITE, fill_color=BLACK):
        self.image = image
        self.slice_px = slice_px
        self.scale = scale
        self.border = border
        self.border_color = border_color
        self.fill_color = fill_color

        if image is None:
            self.edge = border
        else:
            if not (isinstance(slice_px, int) and isinstance(scale, int)
                    and slice_px >= 1 and scale >= 1):
                raise ValueError("slice_px and scale must be whole numbers, 1 or more")
            width, height = image.get_size()
            if slice_px * 2 >= width or slice_px * 2 >= height:
                raise ValueError(f"slice_px={slice_px} is too big for a {width}x{height} image")
            self.edge = slice_px * scale  # border thickness on screen

        # Smallest panel that still has room for both borders and a pixel of middle
        self.min_size = (self.edge * 2 + 1, self.edge * 2 + 1)

    @classmethod
    def procedural(cls, border=6, border_color=WHITE, fill_color=BLACK):
        return cls(border=border, border_color=border_color, fill_color=fill_color)

    @classmethod
    def from_image(cls, image, slice_px, scale=1):
        return cls(image, slice_px, scale)

    def build(self, size):
        """Return a new Surface of `size` (never smaller than min_size) with the border drawn."""
        width = max(size[0], self.min_size[0])
        height = max(size[1], self.min_size[1])
        surface = pygame.Surface((width, height), pygame.SRCALPHA)
        if self.image is None:
            self._draw_procedural(surface)
        else:
            self._draw_sliced(surface)
        return surface

    def _draw_procedural(self, surface):
        width, height = surface.get_size()
        b = self.border
        surface.fill(self.border_color)
        surface.fill(self.fill_color, (b, b, width - 2 * b, height - 2 * b))

    def _draw_sliced(self, surface):
        width, height = surface.get_size()
        src_w, src_h = self.image.get_size()
        cut, edge = self.slice_px, self.edge

        # Column and row boundaries: in the image, and on the finished panel
        src_x = (0, cut, src_w - cut, src_w)
        src_y = (0, cut, src_h - cut, src_h)
        dst_x = (0, edge, width - edge, width)
        dst_y = (0, edge, height - edge, height)

        for row in range(3):
            for col in range(3):
                src = pygame.Rect(src_x[col], src_y[row],
                                  src_x[col + 1] - src_x[col], src_y[row + 1] - src_y[row])
                dst = pygame.Rect(dst_x[col], dst_y[row],
                                  dst_x[col + 1] - dst_x[col], dst_y[row + 1] - dst_y[row])
                piece = self.image.subsurface(src)
                if src.size != dst.size:
                    piece = pygame.transform.scale(piece, dst.size)  # nearest-neighbour
                surface.blit(piece, dst.topleft)


# Menu overlay and widgets
class Menu:
    """A panel with widgets stacked down its middle.

    The panel sizes itself to fit its widgets plus padding, and is never smaller than
    `min_size`. Pass size=(width, height) to fix it instead; either value can be None
    to keep that one automatic.

    (19d) slide_next = True: the next open() slides it down into place from further above
    (the pause menu, when the game is paused).
    (19d fix 1) Every menu slides down into place and fades in as it opens, and fades out
    as it closes (drawn as it was, taking no clicks); opacity() says how much of it shows,
    for the dimming behind it. A small heart glides to the button the mouse is over.
    With ANIMATIONS off it all just appears and goes.
    """

    SLIDE_TIME, SLIDE_FROM, PAUSE_FROM = 0.18, 40, 90
    FADE_OUT = 0.14

    def __init__(self, panel, center, size=None, min_size=(0, 0),
                 padding=(40, 32), spacing=12):
        self.panel = panel
        self.center = center
        self.slide_next = False
        self.slid = None          # (19d) when it started sliding in (perf_counter), while it does
        self.drop = 0             # how far above its place it is now
        self.slide_from = 0       # (19d fix 1) how far above it started
        self.ghost = None         # (19d fix 1) (when it closed, a picture of it, where): fading out
        self.size = size or (None, None)
        self.min_size = min_size
        self.padding: Any = padding
        self.spacing = spacing

        self.visible = False
        self.items = []  # (widget, space_before) pairs, top to bottom
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.bg_surface = None
        self.layout()

    def add(self, widget, space_before=0):
        """Add a widget below the others. `space_before` adds extra gap above it."""
        self.items.append((widget, space_before))
        self.layout()

    def layout(self):
        """Measure the widgets, size and centre the panel, then stack the widgets down it."""
        pad_x, pad_y = self.padding
        widgets = [widget for widget, _ in self.items]
        content_w: Any = max((w.rect.width for w in widgets), default=0)
        content_h = (sum(w.rect.height for w in widgets)
                     + sum(extra for _, extra in self.items)
                     + self.spacing * max(len(widgets) - 1, 0))

        width = self.size[0] or max(content_w + 2 * pad_x, self.min_size[0])
        height = self.size[1] or max(content_h + 2 * pad_y, self.min_size[1])
        self.rect = pygame.Rect(0, 0,
                                max(width, self.panel.min_size[0]),
                                max(height, self.panel.min_size[1]))
        self.rect.center = (self.center[0], self.center[1] - self.drop)

        # The panel art is cached: rebuilt only when the size actually changed
        if self.bg_surface is None or self.bg_surface.get_size() != self.rect.size:
            self.bg_surface = self.panel.build(self.rect.size)

        y = self.rect.centery - content_h // 2
        for widget, extra in self.items:
            y += extra
            widget.set_center((self.rect.centerx, y + widget.rect.height // 2))
            y += widget.rect.height + self.spacing

    def open(self):
        self.ghost = None
        if ANIMATIONS:   # (19d; 19d fix 1: every menu)
            self.slide_from = self.PAUSE_FROM if self.slide_next else self.SLIDE_FROM
            self.slid, self.drop = time.perf_counter(), self.slide_from
        else:
            self.slid, self.drop = None, 0
        self.slide_next = False
        self.layout()  # widget sizes may have changed since the last time
        self.visible = True

    def close(self):
        if self.visible and ANIMATIONS:   # (19d fix 1) it fades out as it was
            try:
                self.ghost = (time.perf_counter(), self._picture(), self.rect.copy())
            except (pygame.error, ValueError):
                self.ghost = None
        self.visible = False
        self.slid, self.drop = None, 0
        for widget, _ in self.items:
            widget.reset()

    def _sliding(self):
        """(19d) Move it a little further into place."""
        if self.slid is None:
            return
        k = min(1.0, (time.perf_counter() - self.slid) / self.SLIDE_TIME)
        drop = round(self.slide_from * (1 - k) ** 3)
        if k >= 1:
            self.slid, drop = None, 0
        if drop != self.drop:
            self.drop = drop
            self.layout()

    def opacity(self):
        """(19d fix 1) How much of it shows, 0 to 1: fading in as it opens, out as it closes."""
        now = time.perf_counter()
        if self.visible:
            if self.slid is None:
                return 1.0
            return min(1.0, (now - self.slid) / self.SLIDE_TIME)
        if self.ghost is not None:
            left = 1.0 - (now - self.ghost[0]) / self.FADE_OUT
            if left > 0:
                return left
            self.ghost = None
        return 0.0

    def showing(self):
        """(19d fix 1) Open, or still fading out."""
        return self.visible or self.opacity() > 0

    def _picture(self):
        """(19d fix 1) The menu as it's drawn now, on a see-through surface of its size."""
        layer = pygame.Surface((self.rect.right + 1, self.rect.bottom + 1), pygame.SRCALPHA)
        self._draw_contents(layer)
        return layer.subsurface(self.rect.clip(layer.get_rect())).copy()

    def _draw_contents(self, surface):
        surface.blit(self.bg_surface, self.rect)
        for widget, _ in self.items:
            widget.draw(surface)

    def _pointed(self):
        """(19d fix 1) The button the mouse is over, if any (in rows and columns too)."""
        stack = [widget for widget, _ in self.items]
        while stack:
            widget = stack.pop(0)
            if isinstance(widget, Row):
                stack[:0] = list(widget.widgets)
            elif isinstance(widget, Button) and widget.hovered and widget.enabled and self._shows(widget):
                return widget
        return None

    def _shows(self, widget):
        return True

    def _draw_heart(self, surface):
        """(19d fix 1) A small heart beside the button the mouse is over, gliding between them."""
        widget = self._pointed()
        if widget is None:
            return
        x, y = GLIDE.at(("menu", id(self)), widget.rect.left - 14, widget.rect.centery - 7)
        draw_heart(surface, x, y)

    def toggle(self):
        if self.visible:
            self.close()
        else:
            self.open()

    def update(self, pos):
        if not self.visible:
            return
        for widget, _ in self.items:
            widget.update(pos)

    def draw(self, surface):
        if not self.visible:
            shown = self.opacity()
            if shown > 0 and self.ghost is not None:   # (19d fix 1) fading out
                _when, picture, where = self.ghost
                picture.set_alpha(round(255 * shown))
                surface.blit(picture, where.move(0, round(-12 * (1 - shown))))
            return
        self._sliding()
        shown = self.opacity()
        if shown >= 1:
            self._draw_contents(surface)
        else:   # (19d fix 1) fading in
            picture = self._picture()
            picture.set_alpha(round(255 * shown))
            surface.blit(picture, self.rect)
        self._draw_heart(surface)

    def handle_event(self, evt):
        if not self.visible:
            return
        for widget, _ in self.items:
            widget.handle_event(evt)


class ScrollMenu(Menu):
    """(18c) A Menu of a fixed height whose widgets scroll when they don't all fit: the
    mouse wheel over it, or Up and Down (when nothing is being typed). Widgets out of
    view aren't drawn and don't take clicks; "more" shows there's more above or below."""

    STEP = 48
    most: int

    def __init__(self, panel, center, size, small, padding=(40, 46), spacing=12):
        self.scroll = 0
        self.small = small
        super().__init__(panel, center, size=size, padding=padding, spacing=spacing)

    def _inner(self):
        """Where widgets show: inside the padding, which keeps room for "more above/below"."""
        pad_x, pad_y = self.padding
        return self.rect.inflate(-2 * pad_x + 20, -2 * pad_y + 8)

    def layout(self):
        pad_x, pad_y = self.padding
        widgets = [widget for widget, _ in self.items]
        content_h = (sum(w.rect.height for w in widgets) + sum(extra for _, extra in self.items)
                     + self.spacing * max(len(widgets) - 1, 0))
        width = self.size[0] or max(max((w.rect.width for w in widgets), default=0) + 2 * pad_x, self.min_size[0])
        least_w, least_h = self.panel.min_size
        self.rect = pygame.Rect(0, 0, max(width, least_w), max(self.size[1] or 0, least_h))
        self.rect.center = (self.center[0], self.center[1] - getattr(self, "drop", 0))   # (19d fix 1: sliding in)
        if self.bg_surface is None or self.bg_surface.get_size() != self.rect.size:
            self.bg_surface = self.panel.build(self.rect.size)
        self.most = max(0, content_h - (self.rect.height - 2 * pad_y))
        self.scroll = max(0, min(self.scroll, self.most))
        y = self.rect.top + pad_y - self.scroll
        for widget, extra in self.items:
            y += extra
            widget.set_center((self.rect.centerx, y + widget.rect.height // 2))
            y += widget.rect.height + self.spacing

    def shown(self, widget):
        inner = self._inner()
        return widget.rect.top >= inner.top - 4 and widget.rect.bottom <= inner.bottom + 4

    def scroll_by(self, amount):
        self.scroll = max(0, min(self.most, self.scroll + amount))
        self.layout()

    def scroll_to(self, widget):
        """Scroll so a widget is in view."""
        inner = self._inner()
        if widget.rect.top < inner.top:
            self.scroll_by(widget.rect.top - inner.top)
        elif widget.rect.bottom > inner.bottom:
            self.scroll_by(widget.rect.bottom - inner.bottom)

    def open(self):
        self.scroll = 0
        super().open()

    def update(self, pos):
        if not self.visible:
            return
        for widget, _ in self.items:
            widget.update(pos if self.shown(widget) else (-1, -1))

    def _shows(self, widget):
        return self.shown(widget)

    def _draw_contents(self, surface):
        surface.blit(self.bg_surface, self.rect)
        for widget, _ in self.items:
            if self.shown(widget):
                widget.draw(surface)
        if self.scroll > 0:
            image = self.small.render("more above (scroll)", True, GREY)
            surface.blit(image, (self.rect.centerx - image.get_width() // 2, self.rect.top + 16))
        if self.scroll < self.most:
            image = self.small.render("more below (scroll)", True, GREY)
            surface.blit(image, (self.rect.centerx - image.get_width() // 2, self.rect.bottom - 16 - image.get_height()))

    def handle_event(self, evt):
        if not self.visible:
            return
        if evt.type == getattr(pygame, "MOUSEWHEEL", -1):
            if self.rect.collidepoint(pygame.mouse.get_pos()):
                self.scroll_by(-int(round(getattr(evt, "precise_y", evt.y) or evt.y)) * self.STEP)
            return
        if evt.type == pygame.KEYDOWN and TextField.focused is None and evt.key in (pygame.K_UP, pygame.K_DOWN):
            self.scroll_by(self.STEP if evt.key == pygame.K_DOWN else -self.STEP)
            return
        pos = getattr(evt, "pos", None)
        for widget, _ in self.items:
            if pos is not None and not self.shown(widget):
                continue
            widget.handle_event(evt)


class Toast:
    """A message at the bottom of the screen that fades out after a few seconds.

    toast.show("Something happened")   then update(dt) and draw(surface) every frame.
    Long messages wrap onto more lines.
    """

    IN_TIME = 0.2      # (19d fix 1) it slides up and fades in, then slides down as it fades out
    RISE = 18

    def __init__(self, font_obj, duration=4.0, max_width=1160):
        self.font = font_obj
        self.duration = duration
        self.max_width = max_width
        self.time_left = 0.0
        self.lines = []
        self.color = WHITE
        self.lift = 0         # pixels to keep clear at the bottom (the chat box, when open)

    def show(self, text, color=WHITE):
        self.lines = self._wrap(str(text))
        self.color = color
        self.time_left = self.duration

    def update(self, dt):
        self.time_left = max(0.0, self.time_left - dt)

    def draw(self, surface):
        if self.time_left <= 0 or not self.lines:
            return
        rendered = [self.font.render(line, True, self.color) for line in self.lines]
        line_h = self.font.get_height()
        widest: int = max(r.get_width() for r in rendered)
        box = pygame.Rect(0, 0, widest + 32, line_h * len(rendered) + 20)
        box.midbottom = (surface.get_width() // 2, surface.get_height() - 24 - self.lift)
        shown = min(1.0, self.time_left / 0.5)   # fade over the last 0.5s
        if ANIMATIONS:   # (19d fix 1) in from below, and back down as it goes
            into = min(1.0, (self.duration - self.time_left) / self.IN_TIME)
            shown = min(shown, into)
            box.y += round(self.RISE * (1 - min(into, min(1.0, self.time_left / 0.5))) ** 2)
        elif self.time_left < 0.5:
            shown = 1.0 if self.time_left > 0 else 0.0

        card = pygame.Surface(box.size)
        card.fill(BLACK)
        pygame.draw.rect(card, self.color, card.get_rect(), width=2)
        for i, r in enumerate(rendered):
            card.blit(r, ((box.width - r.get_width()) // 2, 10 + i * line_h))
        card.set_alpha(round(255 * shown))
        surface.blit(card, box)

    def _wrap(self, text):
        return wrap_text(self.font, text, self.max_width)[:6]  # longer belongs in the console


MAX_PASTE = 20000   # (letters: each box keeps only what fits in it anyway)


def _with_ctrl(evt):
    """Ctrl (Cmd on a Mac) held for this key press. Not with Alt: AltGr is Ctrl+Alt, and types letters."""
    mods = getattr(evt, "mod", None)
    if mods is None:
        mods = pygame.key.get_mods()
    return bool(mods & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0))) and not mods & getattr(pygame, "KMOD_ALT", 0)


def with_paste(events):
    """(19e fix 2) Ctrl+V pastes, wherever you type: right after the key press, the clipboard's
    text comes in as if it had been typed. Every box takes typing already, with its own limits
    and letters, so they all get it from this one place. A box is one line, so line breaks
    become spaces; evt.lines still has them, for the texts that can have more lines.

        for event in with_paste(repeat.feed(pygame.event.get(), dt)): ...
    """
    out = []
    for evt in events:
        out.append(evt)
        if evt.type != pygame.KEYDOWN or getattr(evt, "key", None) != pygame.K_v or not _with_ctrl(evt):
            continue
        text = desktop.paste_text()[:MAX_PASTE].replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        text = "".join(ch for ch in text.replace("\t", " ") if ch == "\n" or ch.isprintable())
        if text:
            out.append(pygame.event.Event(pygame.TEXTINPUT, text=" ".join(text.split("\n")), lines=text, pasted=True))
    return out


def clip_key(evt, text):
    """(19e fix 2) For a key press in a box you're typing into: Ctrl+C copies the box's text and
    Ctrl+X takes it out (and copies it). Returns what the box holds after it."""
    if evt.type != pygame.KEYDOWN or evt.key not in (pygame.K_c, pygame.K_x) or not text or not _with_ctrl(evt):
        return text
    if not desktop.copy_text(text):   # (then nothing is taken out: it would be lost)
        return text
    play_sound("hover")
    return "" if evt.key == pygame.K_x else text


class KeyRepeat:
    """(17b fix 1) Holding a key repeats it, the way typing works everywhere else: after
    DELAY seconds it's pressed again RATE times a second until it's let go. Only KEYS
    repeat (Backspace), so a held Enter, Escape or Z still acts once. Every place you type
    handles Backspace already, so repeated presses reach them all.

        repeat = KeyRepeat()
        for event in repeat.feed(pygame.event.get(), dt): ...
    """
    DELAY = 0.45
    RATE = 20

    def __init__(self, keys=None):
        self.keys = tuple(keys) if keys is not None else (pygame.K_BACKSPACE,)
        self.held = {}        # key -> seconds until its next repeat

    def feed(self, events, dt):
        """This frame's events, plus a repeated press for each key held long enough."""
        events = list(events)
        for evt in events:
            if evt.type == pygame.KEYDOWN and getattr(evt, "key", None) in self.keys:
                self.held[evt.key] = self.DELAY
            elif evt.type == getattr(pygame, "KEYUP", -1) and getattr(evt, "key", None) in self.held:
                del self.held[evt.key]
            elif evt.type == getattr(pygame, "WINDOWFOCUSLOST", -1):
                self.held.clear()
        if not self.held:
            return events
        try:
            pressed = pygame.key.get_pressed()
        except pygame.error:
            pressed = None
        for key in list(self.held):
            if pressed is not None and not pressed[key]:   # (let go without a KEYUP: the window lost it)
                del self.held[key]
                continue
            left = self.held[key] - dt
            while left <= 0:
                events.append(pygame.event.Event(pygame.KEYDOWN, key=key, mod=pygame.key.get_mods(),
                                                 unicode="\b" if key == pygame.K_BACKSPACE else "", scancode=0))
                left += 1 / self.RATE
            self.held[key] = left
        return events
