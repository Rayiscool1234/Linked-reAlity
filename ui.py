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
Tabs       (19.5) widgets sorted into categories, one shown at a time (list_tabs: the ones every list has)
Lines, Columns  (19.5) buttons lined up with what they do beside them; settings side by side
KeyCursor  (19.5) the heart that arrow keys or a controller move through a menu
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


MAX_LABEL = 1180   # the widest a line in a menu gets: a little less than the screen
NOT_NAMES = ("the", "a", "an", "mr", "mrs", "ms", "dr")   # words that say nothing on their own


def first_word(name):
    """The first word of a name (without a "The" or "Mr." before it)."""
    words = str(name).split()
    if len(words) > 1 and words[0].lower().rstrip(".") in NOT_NAMES:
        words = words[1:]
    return words[0] if words else str(name)


def short_name(font_obj, name, max_width):
    """(20.5b fix 1) A name that fits in max_width: whole, or its first word, or that with '...'."""
    name = str(name)
    return name if font_obj.size(name)[0] <= max_width else fit_text(font_obj, first_word(name), max_width)


def fit_line(font_obj, text, names, max_width):
    """(20.5b fix 1) A line with names in it. When it's too long: their first words, then those with '...', and only
    then the line itself."""
    names = [n for n in dict.fromkeys(map(str, names)) if n and n in text]
    if not names or font_obj.size(text)[0] <= max_width:
        return fit_text(font_obj, text, max_width)
    for name in names:
        text = text.replace(name, first_word(name))
    words = [w for w in dict.fromkeys(map(first_word, names)) if text.count(w)]
    if font_obj.size(text)[0] > max_width:
        among: int = sum(text.count(w) for w in words)
        taken: int = sum(text.count(w) * font_obj.size(w)[0] for w in words)
        room = (max_width - font_obj.size(text)[0] + taken) // max(1, among)
        if room >= font_obj.size("Abc...")[0]:
            for word in words:
                text = text.replace(word, fit_text(font_obj, word, room))
    return fit_text(font_obj, text, max_width)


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

    # (19.5) With keys (see KeyCursor)

    def takes_keys(self):
        """The heart can go here."""
        return False

    def key_move(self, dx, dy):
        """An arrow key while the heart is here. True: it was for something in here; False: the heart moves on."""
        return False

    def key_press(self):
        """Z or Enter while the heart is here. False: nothing to press."""
        return False

    def key_enter(self, dy):
        """The heart came here, from above (dy 1), below (-1) or beside (0)."""

    def key_show(self):
        """Every frame the heart is here: look pointed at."""

    def heart_at(self):
        """Where the heart goes: its top-left."""
        return self.rect.left - 14, self.rect.centery - 7


class KeyCursor:
    """(19.5) The heart the arrow keys (or a controller: pad.py) move between a menu's buttons, boxes and
    lists. WASD work too, except where you type. Z, Enter or Space presses what it's on; Page Up and Page Down
    go to the category beside this one. A menu shows it once keys are used, and hides it when the mouse moves.

        cursor = KeyCursor(lambda: widgets)    # the widgets now; ones with .widgets of their own are looked into
        cursor.opened(); used = cursor.key(evt); pos = cursor.mouse(pos); cursor.draw(surface)

    What a widget does with keys is its own: takes_keys(), key_move(), key_press(), key_show(), heart_at()."""
    in_use = False            # keys were used last, not the mouse
    mouse_was: Any = None     # where the mouse was then: moving it from there takes over
    ARROWS = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}
    LETTERS = {pygame.K_a: (-1, 0), pygame.K_d: (1, 0), pygame.K_w: (0, -1), pygame.K_s: (0, 1)}
    PRESS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
    PAGES = {pygame.K_PAGEUP: -1, pygame.K_PAGEDOWN: 1}

    def __init__(self, widgets, letters=True, start_last=False):
        self.widgets = widgets
        self.letters = letters          # False: WASD are for something else here
        self.start_last = start_last    # True: starts on the last button (No, Cancel)
        self.at: Any = None             # the widget it's on
        self.was: Any = None            # ...and where that was, in case it goes

    def everything(self):
        """Every widget that shows, the ones in rows, columns and tabs too."""
        found, stack = [], list(self.widgets())
        while stack:
            widget = stack.pop(0)
            found.append(widget)
            stack[:0] = list(getattr(widget, "widgets", None) or [])
        return found

    def spots(self):
        """Where it can go, in reading order."""
        return [widget for widget in self.everything() if widget.takes_keys()]

    def start(self) -> Any:
        """Where it starts: a list if there is one, else the first button or box that isn't a category's name."""
        spots = self.spots()
        if self.start_last and spots:
            return spots[-1]
        plain = [w for w in spots if not isinstance(w, TabName)]
        return next((w for w in plain if isinstance(w, ListBox) or hasattr(w, "sheets")), (plain or spots or [None])[0])

    def here(self) -> Any:
        """The widget it's on now: the box you're typing in, or the nearest one if its own went away."""
        spots = self.spots()
        if TextField.focused in spots:
            self.at = TextField.focused
        elif self.at is not None and self.at not in spots:
            x, y = (self.was or self.at.rect).center
            self.at = min(spots, key=lambda w: abs(w.rect.centerx - x) + 3 * abs(w.rect.centery - y), default=None)
        if self.at is not None:
            self.was = self.at.rect.copy()
        return self.at

    def opened(self):
        """The menu opened: it's at the start, if keys are what's being used, or where it was left in a menu
        without a list."""
        start = self.start() if KeyCursor.in_use else None
        if start is None or self.start_last or not isinstance(start, Button) or self.at not in self.spots():
            self.at = start

    @staticmethod
    def mouse(pos):
        """What the widgets see of the mouse: nothing, while keys are used."""
        if KeyCursor.in_use and pos != KeyCursor.mouse_was:
            KeyCursor.in_use = False
        return (-9999, -9999) if KeyCursor.in_use else pos

    def show(self):
        """After the widgets' update(): the one it's on looks pointed at."""
        if KeyCursor.in_use and self.here() is not None:
            self.at.key_show()

    def draw(self, surface, key):
        """The heart. True if it was drawn."""
        if not KeyCursor.in_use or self.here() is None:
            return False
        x, y = GLIDE.at(key, *self.at.heart_at())
        draw_heart(surface, x, y)
        return True

    # --- Keys ---

    def key(self, evt):
        """True if the key was for it."""
        if evt.type == pygame.MOUSEBUTTONDOWN:
            KeyCursor.in_use = False
        if evt.type != pygame.KEYDOWN:
            return False
        key, typing = evt.key, TextField.focused is not None
        way = self.ARROWS.get(key) or (self.LETTERS.get(key) if self.letters and not typing and not _with_ctrl(evt) else None)
        if key in self.PAGES:
            return self._turn_page(self.PAGES[key])
        if typing and (way is None or way[0]):
            return False
        if way is None and key not in self.PRESS:
            return False
        fresh = not KeyCursor.in_use
        KeyCursor.in_use, KeyCursor.mouse_was = True, pygame.mouse.get_pos()
        if self.here() is None or fresh and not typing:   # (keys after the mouse: from what it pointed at)
            pointed = next((w for w in self.spots() if getattr(w, "hovered", False)), None)
            self.at = pointed or self.at or self.start()
            if self.here() is None:
                return False
            if isinstance(self.at, Button):   # (the first press only shows where you are)
                play_sound("hover")
                return True
        if way:
            self.move(*way)
        else:
            self.press()
        return True

    def move(self, dx, dy, leave=False):
        """An arrow. leave: out of what it's on, wherever in it the heart is."""
        at = self.here()
        if not leave and at.key_move(dx, dy):
            return
        spots = [w for w in self.spots() if w is not at]
        to: Any = self._beside(at, spots, dx) if dx else self._above_or_below(at, spots, dy)
        if to is None:
            if dx and isinstance(at, Cycle):   # (nothing beside it: the arrows it shows)
                at.step(dx)
                play_sound(at.click_sound)
            return
        if TextField.focused is at:
            at.blur()
        self.at = to
        to.key_enter(dy)
        play_sound("hover")
        if isinstance(to, TabName) and not to.current:
            to.callback()

    def press(self):
        at = self.here()
        if not at.key_press():
            self.move(0, 1, leave=True)   # (a list you've picked from: on to what to do with it)

    def _turn_page(self, step):
        tabs: Any = next((w for w in self.everything() if isinstance(w, Tabs)), None)
        if tabs is None:
            return False
        KeyCursor.in_use, KeyCursor.mouse_was = True, pygame.mouse.get_pos()
        if TextField.focused is not None:
            TextField.focused.blur()
        tabs.heads[(tabs.index + step) % len(tabs.heads)].callback()
        self.at = next((w for w in KeyCursor(lambda: [tabs.pages[tabs.index]]).spots()), tabs.heads[tabs.index])
        self.was = self.at.rect.copy()
        play_sound("click")
        return True

    @staticmethod
    def _beside(at, spots, dx):
        """The nearest one on the same line."""
        r = at.rect
        line = [w for w in spots if w.rect.top < r.bottom - 4 and w.rect.bottom > r.top + 4 and (w.rect.centerx - r.centerx) * dx > 0]
        return min(line, key=lambda w: abs(w.rect.centerx - r.centerx) + abs(w.rect.centery - r.centery), default=None)

    @staticmethod
    def _above_or_below(at, spots, dy):
        """The one straight above or below: the closest line that way, then the closest on it. Past the end, round again."""
        r = at.rect
        others = [w for w in spots if not (w.rect.top < r.bottom - 4 and w.rect.bottom > r.top + 4)]
        that_way = [w for w in others if (w.rect.centery - r.centery) * dy > 0]
        if not others:
            return None
        if that_way:
            first = min(that_way, key=lambda w: (w.rect.top - r.bottom) if dy > 0 else (r.top - w.rect.bottom))
        else:
            first = min(others, key=lambda w: w.rect.centery * dy)
        near = first.rect.height // 2
        line = [w for w in that_way or others if abs(w.rect.centery - first.rect.centery) <= max(6, min(w.rect.height // 2, near))]
        current = next((w for w in line if isinstance(w, TabName) and w.current), None)   # (into the names: the category that's open)
        return current or min(line, key=lambda w: min(abs(w.rect.centerx - r.centerx), abs(w.rect.left - r.left)))


class Label(Widget):
    """Non-interactive text."""

    def __init__(self, text, font_obj, center=(0, 0), color=WHITE, padding=10):
        super().__init__()
        self.text = text
        self.font = font_obj
        self.color = color
        self.padding = padding
        self.most = MAX_LABEL   # how wide the text may get (a Row that's too wide makes it less)

        self.text_surface = font_obj.render(fit_text(font_obj, text, self.most), True, color)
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
        self.text_surface = self.font.render(fit_text(self.font, self.text, self.most), True, color)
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

    def takes_keys(self):
        return self.enabled

    def key_press(self):
        self.callback()
        play_sound(self.click_sound)
        return True

    def key_show(self):
        self.hovered = self.enabled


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

    def takes_keys(self):
        return True

    def key_move(self, dx, dy):
        new_value = self.snap(self.value + dx * self.step)
        if dx and new_value != self.value:
            self.value = new_value
            if self.on_change:
                self.on_change(self.value)
            self._finish_drag()   # (saved at once: there's no letting go)
        return bool(dx)

    def key_show(self):
        self.hovered = True

    def heart_at(self):
        return self.rect.left - 22, self.track.centery - 7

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
    (19.5) With keys, Up and Down pick a row and Z presses `button`, if it has one. A list whose clicks do
    something (toggles=True: they switch a row on or off) has a row the heart is on, and Z clicks it.
    """

    PAD = 8
    SELECTED_BG = (60, 60, 60)
    HOVER_BG = (32, 32, 32)

    def __init__(self, font_obj, small_font, width, rows, on_select=None,
                 empty_text="Nothing here", button=None, toggles=False):
        super().__init__()
        self.button: Any = button
        self.toggles = toggles
        self.row: Any = 0      # (a list that toggles) where the heart is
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

    def _key_row(self) -> Any:
        """The row keys are on."""
        if not self.items:
            return None
        return min(self.row, len(self.items) - 1) if self.toggles else self.selected

    def takes_keys(self):
        return bool(self.items)

    def key_move(self, dx, dy):
        row = self._key_row()
        new = 0 if row is None else row + dy
        if not dy or not 0 <= new < len(self.items):
            return False
        self._key_pick(new)
        play_sound("hover")
        return True

    def _key_pick(self, row):
        self.scroll_to(row)
        if self.toggles:
            self.row = row
            return
        self.selected = row
        if self.on_select:
            self.on_select(row)

    def key_press(self):
        if self.toggles:
            self.on_select(self._key_row())
        elif self.button is not None and self.button.enabled and self.selected is not None:
            self.button.callback()
        else:
            return False
        play_sound("click")
        return True

    def key_enter(self, dy):
        if self.toggles and dy:
            self._key_pick(0 if dy > 0 else len(self.items) - 1)
        elif self._key_row() is None:
            self._key_pick(0)

    def key_show(self):
        self.hover = self._key_row()

    def heart_at(self):
        y = (self._key_row() or 0) * self.row_h - self.scroll + self.row_h // 2
        return self.rect.left - 20, self.rect.top + max(8, min(self.rect.height - 8, y)) - 7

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
        self._share_width()
        width = sum(w.rect.width for w in widgets) + self.spacing * max(len(widgets) - 1, 0)
        height: int = max((w.rect.height for w in widgets), default=0)
        self.rect = pygame.Rect(self.rect.x, self.rect.y, width, height)

    def _share_width(self):
        """(20.5b fix 1) When it would be wider than the screen, the longest words in it are cut, all to the same width."""
        labels = [w for w in self.widgets if isinstance(w, Label)]
        whole = {id(w): w.font.size(w.text)[0] + 2 * w.padding for w in labels}
        rest = MAX_LABEL - self.spacing * max(len(self.widgets) - 1, 0) - sum(w.rect.width for w in self.widgets if id(w) not in whole)
        most, left = MAX_LABEL, len(labels)
        if sum(whole.values()) > rest:
            for width in sorted(whole.values()):   # (short ones stay as they are; the others share what's left)
                if width * left > rest:
                    most = max(40, rest // left)
                    break
                rest, left = rest - width, left - 1
        for label in labels:
            its_most = MAX_LABEL if whole[id(label)] <= most else most - 2 * label.padding
            if label.most != its_most:
                label.most = its_most
                label.set_text(label.text)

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


class Lines(Row):
    """(19.5) Rows of (widget, words): the widgets line up at the left, and what each does stands beside it in grey."""
    GAP = 26

    def __init__(self, rows, small, width, spacing=0):
        self.width = width
        self.lefts = [widget for widget, _words in rows]
        self.words = [Label(words, small, color=GREY, padding=0) for _widget, words in rows]
        super().__init__([part for pair in zip(self.lefts, self.words) for part in pair], spacing)

    def measure(self):
        height = sum(w.rect.height for w in self.lefts) + self.spacing * max(len(self.lefts) - 1, 0)
        self.rect = pygame.Rect(self.rect.x, self.rect.y, self.width, height)

    def set_center(self, center):
        self.measure()
        self.rect.center = center
        self._place()

    def _place(self):
        """Every row in its place, whatever the buttons say now ("On" is narrower than "Off")."""
        widest: int = max((w.rect.width for w in self.lefts), default=0)
        column = widest + self.GAP
        y = self.rect.top
        for widget, words in zip(self.lefts, self.words):
            middle = y + widget.rect.height // 2
            widget.set_center((self.rect.left + widget.rect.width // 2, middle))
            words.set_center((self.rect.left + column + words.rect.width // 2, middle))
            y += widget.rect.height + self.spacing

    def draw(self, surface):
        for widget in self.lefts:
            if isinstance(widget, Label):
                widget.set_text(widget.text)
        self._place()
        super().draw(surface)


class Columns(Row):
    """(19.5) Settings side by side: columns of [(heading or None, [widgets])], every widget lined up at its column's left."""

    def __init__(self, columns, small, width, spacing=0):
        self.width = width
        self.columns = [([Label(heading, small, color=YELLOW, padding=4)] if heading else []) + list(widgets) for heading, widgets in columns]
        super().__init__([widget for column in self.columns for widget in column], spacing)

    def measure(self):
        height: int = max(sum(w.rect.height for w in c) + self.spacing * (len(c) - 1) for c in self.columns)
        self.rect = pygame.Rect(self.rect.x, self.rect.y, self.width, height)

    def set_center(self, center):
        self.measure()
        self.rect.center = center
        self._place()

    def _place(self):
        for i, column in enumerate(self.columns):
            x, y = self.rect.left + i * self.width // len(self.columns), self.rect.top
            for widget in column:
                widget.set_center((x + widget.rect.width // 2, y + widget.rect.height // 2))
                y += widget.rect.height + self.spacing

    def draw(self, surface):
        for widget in self.widgets:
            if isinstance(widget, Label):
                widget.set_text(widget.text)
        self._place()
        super().draw(surface)


class TabName(Button):
    """(19.5) A category's name at the top of Tabs."""

    def __init__(self, text, font_obj, callback):
        super().__init__(text, font_obj, (0, 0), callback)
        self.current = False

    def _render(self, color):
        super()._render(color)
        self.rect = pygame.Rect(0, 0, self.text_rect.width + 2 * Tabs.NAME_PAD, Tabs.NAME_HEIGHT)
        self.rect.center = self.text_rect.center

    def set_center(self, center):
        self.text_rect = self.text_surface.get_rect(center=center)
        self.rect = pygame.Rect(0, 0, self.text_rect.width + 2 * Tabs.NAME_PAD, Tabs.NAME_HEIGHT)
        self.rect.center = center

    def heart_at(self):
        return self.rect.left + 1, self.rect.centery - 7

    def draw(self, surface):
        self._render(YELLOW if self.current else WHITE if self.hovered else GREY)
        surface.blit(self.text_surface, self.text_rect)


class Tabs(Row):
    """(19.5) A menu's widgets sorted into categories, one shown at a time: their names in a line, and
    under them a box with the picked one's words and widgets. The box is as high as the highest, so the
    menu doesn't jump about.

    pages: [(name, words, widget or [buttons])]; words can be None. show(name) goes to one (so does a click
    on it); `name` is the one that shows. on_change(name) runs after a click. Widgets of the others aren't
    drawn and take no clicks; everything() has them all."""
    NAME_PAD, NAME_HEIGHT, BOX_PAD, EDGE = 21, 34, 12, 2

    def __init__(self, small, width, pages, on_change=None, line=GREY):
        self.width = width
        self.line = line
        self.on_change = on_change
        self.names = [name for name, _words, _widget in pages]
        self.words = [Label(words, small, color=GREY, padding=4) if words else None for _name, words, _widget in pages]
        self.pages = [widget if isinstance(widget, Widget) else Row(widget, spacing=24) for _name, _words, widget in pages]
        self.heads = [TabName(name, small, lambda name=name: self._clicked(name)) for name in self.names]
        self.index = 0
        super().__init__([])

    @property
    def name(self):
        return self.names[self.index]

    @property
    def widgets(self):
        """What shows now: the names, and the picked category's words and widgets."""
        words = self.words[self.index]
        return [*self.heads, *([words] if words is not None else []), self.pages[self.index]]

    @widgets.setter
    def widgets(self, _none):
        """(Row sets it; there's nothing to keep.)"""

    def everything(self):
        """Every category's widgets, shown or not: [(name, widget)]."""
        return list(zip(self.names, self.pages))

    def _clicked(self, name):
        self.show(name)
        if self.on_change is not None:
            self.on_change(name)

    def show(self, name):
        index = self.names.index(name)
        if index != self.index:
            self.pages[self.index].reset()
            self.index = index
        self.set_center(self.rect.center)

    def _tall(self, index):
        words = self.words[index]
        return self.pages[index].rect.height + (words.rect.height if words is not None else 0)

    def measure(self):
        for page in self.pages:
            if isinstance(page, Row):
                page.measure()
        tallest: int = max(self._tall(i) for i in range(len(self.pages)))
        self.rect = pygame.Rect(self.rect.x, self.rect.y, self.width, self.NAME_HEIGHT + 2 * self.BOX_PAD + tallest)

    @property
    def box(self):
        return pygame.Rect(self.rect.left, self.rect.top + self.NAME_HEIGHT, self.rect.width, self.rect.height - self.NAME_HEIGHT)

    def set_center(self, center):
        self.measure()
        self.rect.center = center
        x = self.rect.centerx - sum(h.rect.width for h in self.heads) // 2
        for i, head in enumerate(self.heads):
            head.current = i == self.index
            head.set_center((x + head.rect.width // 2, self.rect.top + self.NAME_HEIGHT // 2))
            x += head.rect.width
        box = self.box
        for i, page in enumerate(self.pages):
            y = box.centery - self._tall(i) // 2
            words = self.words[i]
            if words is not None:
                words.set_center((box.centerx, y + words.rect.height // 2))
                y += words.rect.height
            page.set_center((box.centerx, y + page.rect.height // 2))

    def draw(self, surface):
        box, head, e = self.box, self.heads[self.index].rect, self.EDGE
        for line in ((box.left, box.top, box.width, e), (box.left, box.bottom - e, box.width, e),
                     (box.left, box.top, e, box.height), (box.right - e, box.top, e, box.height),
                     (head.left, head.top, head.width, e), (head.left, head.top, e, head.height + e),
                     (head.right - e, head.top, e, head.height + e)):
            surface.fill(self.line, line)
        surface.fill(BLACK, (head.left + e, box.top, head.width - 2 * e, e))   # (the picked one's name opens into the box)
        super().draw(surface)

    def reset(self):
        for widget in (*self.heads, *self.pages):
            widget.reset()


def list_tabs(small, what, this=(), new=(), share=(), files=(), width=900, words=None, extra=()):
    """(19.5) The categories every list has, always in this order: This `what` (what you do with the picked
    one), New, Share and Files. A category with no buttons is left out. `words` changes a category's line:
    {"New": "..."}; `extra`: [(name, words, buttons)] of a list's own, after the first."""
    words = {"This": "Change, copy or remove the picked one", "New": "Make one, or bring one in from a file",
             "Share": "Save the picked one as a file" + (", or see what others shared" if len(share) > 1 else ", to send"),
             "Files": "Where they're kept on this computer", **(words or {})}
    pages = [(f"This {what}", words["This"], list(this)), *extra, ("New", words["New"], list(new)),
             ("Share", words["Share"], list(share)), ("Files", words["Files"], list(files))]
    return Tabs(small, width, [page for page in pages if page[2]])


def start_tab(tabs, any_there):
    """(19.5) The category a list opens on: what to do with the picked one, or New when there's nothing yet."""
    tabs.show(tabs.names[0] if any_there or "New" not in tabs.names else "New")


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
        self.by_key = False   # (19.5) Z just started the typing: that z isn't text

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
        if self.frames > 1:
            self.by_key = False

    def takes_keys(self):
        return True

    def key_press(self):
        self.focus()
        self.by_key = True
        play_sound("click")
        return True

    def key_show(self):
        self.hovered = True

    def heart_at(self):
        return self.rect.left - 20, self.rect.centery - 7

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
        if evt.type == pygame.TEXTINPUT and self.by_key:
            return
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
        self.cursor = KeyCursor(lambda: [widget for widget, _ in self.items])   # (19.5)
        self.own_keys = False    # (19.5) True: its keys are looked after somewhere else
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
        self.cursor.opened()   # (19.5)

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
        return next((w for w in self.cursor.spots() if isinstance(w, Button) and w.hovered), None)

    def _draw_heart(self, surface):
        """(19d fix 1) A small heart beside the button the mouse is over, gliding between them.
        (19.5: or where the keys have it.)"""
        if not self.own_keys and self.cursor.draw(surface, ("menu", id(self))):
            return
        widget = self._pointed()
        if widget is not None:
            draw_heart(surface, *GLIDE.at(("menu", id(self)), *widget.heart_at()))

    def toggle(self):
        if self.visible:
            self.close()
        else:
            self.open()

    def update(self, pos):
        if not self.visible:
            return
        if not self.own_keys:
            pos = self.cursor.mouse(pos)   # (19.5)
        for widget, _ in self.items:
            widget.update(pos)
        if not self.own_keys:
            self.cursor.show()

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
        if not self.visible or not self.own_keys and self.cursor.key(evt):   # (19.5)
            return
        for widget, _ in self.items:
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
    (19.5) feed(..., arrows=True) repeats the arrow keys too, a little slower: while a menu is open.

        repeat = KeyRepeat()
        for event in repeat.feed(pygame.event.get(), dt): ...
    """
    DELAY = 0.45
    RATE = 20
    ARROW_RATE = 9
    ARROWS = tuple(KeyCursor.ARROWS)

    def __init__(self, keys=None):
        self.keys = tuple(keys) if keys is not None else (pygame.K_BACKSPACE,)
        self.held = {}        # key -> seconds until its next repeat

    def feed(self, events, dt, arrows=False, pressed: Any = None):
        """This frame's events, plus a repeated press for each key held long enough. pressed: what's held now,
        when a controller holds some (pad.py)."""
        events = list(events)
        keys = self.keys + (self.ARROWS if arrows else ())
        self.held = {key: left for key, left in self.held.items() if key in keys}
        for evt in events:
            if evt.type == pygame.KEYDOWN and getattr(evt, "key", None) in keys:
                self.held[evt.key] = self.DELAY
            elif evt.type == getattr(pygame, "KEYUP", -1) and getattr(evt, "key", None) in self.held:
                del self.held[evt.key]
            elif evt.type == getattr(pygame, "WINDOWFOCUSLOST", -1):
                self.held.clear()
        if not self.held:
            return events
        try:
            pressed = pressed or pygame.key.get_pressed()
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
                left += 1 / (self.ARROW_RATE if key in self.ARROWS else self.RATE)
            self.held[key] = left
        return events
