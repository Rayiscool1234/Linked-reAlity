"""Forms in the game's editors (step 16b): what the enemy editor (enemyeditor.py) and the
battle editor (battleeditor.py) share, so they look and work alike.

    class MyEditor(FormEditor):
        NUMBERS = {"hp": ("HP", 1, 99999, 1, True, None, "help...")}   # label, low, high, step,
                                                     # whole, word for "not set", help
        DEFAULTS, NUMBER_START, TABS, TAB_HELP, PANEL, LABEL_W, ROW = ...
        def _rows_stats(self): return [self._header("Stats"), self._number_row(("hp",), "hp")]
        def _changed(self, commit=True, merge=None): ...   # after every change (commit: undo step)

The model is the thing's JSON (a dict), edited by paths: ("acts", 0, "effects", 1, "heal").
Each tab is a list of rows (height, draw function), drawn as they fit, with the mouse wheel
scrolling. Numbers have - and + (Shift: bigger steps) and can be typed; texts are typed in
place (Enter keeps, Escape doesn't, Shift+Enter starts a new line); choices are < name >
(right-click goes back). Undo and redo keep copies of the model (editorkit.History).
"""
import copy
import re
import time
from typing import Any

import pygame

from editorkit import DARK, OK, RED, WARN, EditorParts, Hot, held_shift, tail
from ui import GREY, WHITE, YELLOW, clip_key, fit_text, play_sound, wrap_text

_FLAG = re.compile(r"[A-Za-z0-9_-]")


class FormEditor(EditorParts):
    NUMBERS = {}
    DEFAULTS = {}
    NUMBER_START = {}
    TABS = ()
    TAB_HELP = {}
    PANEL = pygame.Rect(776, 56, 498, 658)
    LABEL_W = 170
    ROW = 36
    TEXT_LIMIT = 300
    LIST_LIMIT = 20
    tab = 0
    typing: Any = None
    shown = None

    NOUN = "thing"
    NO_FACE, NO_VOICE = "No face", "The default voice"   # (20c) what a page of talk without its own has
    SAVED_AS = "Saved as {id}.json."   # (16d: items say where else they're kept)
    item_id = None          # its file's id (None: not saved yet)
    saved: Any = None            # the model as saved (None: never saved)
    world_warned = False    # told about the world's fingerprint already
    visible = False
    away = False            # handed over to another screen for now
    model: dict
    ask: Any
    history: Any
    on_exit: Any
    place: Any
    scroll: Any

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)

    # --- Saving, leaving, drafts (the subclass gives its files: check_name, save, save_draft,
    #     drop_draft, clean, as enemylib and battlelib have them) ---

    def _files(self) -> Any:
        raise NotImplementedError

    def _before_leave(self) -> bool:
        """Something to stop before leaving (a preview)? True: that was all."""
        return False

    def _after_save(self):
        """(words to add to "Saved as ...", whether they're a warning)."""
        return "", False

    def _older_note(self):
        """(16d) Words for the first save's question when saving makes older copies refuse the world."""
        return ""

    def close(self):
        self._stop_typing(commit=False)
        self.visible = False

    @property
    def name(self):
        return self.model.get("name") or f"this {self.NOUN}"

    @property
    def dirty(self):
        first = self.saved if self.saved is not None else self.history.steps[0]
        clean = self._files().clean
        return clean(self.model) != clean(first)

    def leave(self):
        """Back (or Escape): ask about saving if anything changed, then close."""
        self._stop_typing()
        if self._before_leave():
            return
        if not self.dirty:
            self._exit()
            return
        self.ask(f"Save changes to {self.name}?", [
            ("Save", lambda: self.save(then=self._exit)),
            ("Don't save", self._discard),
            ("Cancel", None)])

    def keep_draft(self):
        """Keep unsaved work as a draft (the window is closing)."""
        if (self.visible or self.away) and self.dirty:
            self._files().save_draft(self.place, self.item_id, self.model)

    def _discard(self):
        self._files().drop_draft(self.place, self.item_id)
        self._exit()

    def _exit(self):
        self.close()
        self.on_exit(self.item_id)

    def save(self, then=None):
        self._stop_typing()
        self._before_leave()
        files = self._files()
        if self.place.read_only:
            self._flash("The built-in worlds are read-only.", RED)
            return
        item_id, error = files.check_name(self.model.get("name", ""), self.place, editing=self.item_id)
        if error:
            self._flash(error, RED)
            return
        if not self.world_warned:
            def go_on():
                self.world_warned = True
                self.save(then)
            self.ask(f"Saving changes {self.place.name}'s fingerprint, so friends need your updated copy "
                     f"of the world to join your games in it.{self._older_note()} Save?",
                     [("Save", go_on), ("Cancel", None)])
            return
        try:
            files.save(self.place, item_id, self.model, old_id=self.item_id)
        except OSError as err:
            self._flash(f"Couldn't save: {err}", RED)
            return
        if self.item_id is None:
            files.drop_draft(self.place, None)
        self.item_id = item_id
        self.saved = copy.deepcopy(self.model)
        more, warning = self._after_save()
        self._flash(self.SAVED_AS.format(id=item_id) + more, WARN if warning else OK)
        if then:
            then()

    def undo(self):
        if self.history.can_undo:
            self.model = self.history.undo()
            self._changed(commit=False)

    def redo(self):
        if self.history.can_redo:
            self.model = self.history.redo()
            self._changed(commit=False)

    def _get(self, path, default=None) -> Any:
        value = self.model
        for key in path:
            if isinstance(value, dict):
                value = value.get(key)
            elif isinstance(value, list) and isinstance(key, int) and 0 <= key < len(value):
                value = value[key]
            else:
                return default
            if value is None:
                return default
        return value

    def _set(self, path, value, commit=True, merge=None):
        target = self.model
        for i, key in enumerate(path[:-1]):
            nxt = target.get(key) if isinstance(target, dict) else target[key]
            if nxt is None:
                nxt = [] if isinstance(path[i + 1], int) else {}
                target[key] = nxt
            target = nxt
        last = path[-1]
        if isinstance(target, dict):
            if value is None:
                target.pop(last, None)
            else:
                target[last] = value
        else:
            target[last] = value
        self._changed(commit, merge)

    def _add(self, path, value, limit):
        items: Any = self._get(path)
        if items is None:
            self._set(path, [], commit=False)
            items = self._get(path)
        if len(items) >= limit:
            self._flash(f"Up to {limit}.", RED)
            return None
        items.append(value)
        self._changed()
        return len(items) - 1

    def _remove(self, path, index):
        items = self._get(path)
        if items is not None and 0 <= index < len(items):
            items.pop(index)
            if self.typing is not None:
                self.typing = None
                pygame.key.stop_text_input()
            self._changed()

    def _move_item(self, path, index, step):
        items = self._get(path)
        other = index + step
        if items is not None and 0 <= other < len(items):
            items[index], items[other] = items[other], items[index]
            self._changed()

    # --- Numbers ---

    def _value(self, path, spec_key):
        """A number as shown: its value, or what it is when it isn't set (None for "auto"...)."""
        value = self._get(path)
        if value is None and self.NUMBERS[spec_key][5] is None:
            label, low, high = self.NUMBERS[spec_key][:3]
            value = self.DEFAULTS.get(path[-1]) if len(path) == 1 else self.NUMBER_START.get(spec_key, _clamp(0, low, high))
        return value

    def _step(self, path, spec_key, direction):
        label, low, high, step, whole, none_word, _help = self.NUMBERS[spec_key]
        step *= 10 if held_shift() else 1
        value = self._value(path, spec_key)
        if value is None:   # "auto", "always", "off": the first press gives a number
            if direction > 0:
                self._set(path, self.NUMBER_START.get(spec_key, low), merge=("num", path))
            return
        new = value + direction * step
        if none_word and new < low - 1e-9:
            self._set(path, None, merge=("num", path))
            return
        self._set(path, _round(_clamp(new, low, high), whole), merge=("num", path))

    # --- Typing into a box ---

    def _start_typing(self, path, kind="text", limit=None, preview=None, spec=None):
        limit = limit or self.TEXT_LIMIT
        self._stop_typing()
        value = self._value(path, spec) if kind == "number" else self._get(path)
        text = "" if value is None else (f"{value:g}" if isinstance(value, float) else str(value))
        self.typing = {"path": path, "kind": kind, "text": text, "fresh": True, "limit": limit,
                       "preview": preview, "spec": spec}
        if preview:
            self.shown = (preview, text)
        pygame.key.start_text_input()

    def _stop_typing(self, commit=True):
        typing, self.typing = self.typing, None
        if typing is None:
            return
        pygame.key.stop_text_input()
        if not commit:
            return
        path, text = typing["path"], typing["text"]
        if typing["kind"] == "number":
            label, low, high, _step, whole, none_word, _help = self.NUMBERS[typing["spec"]]
            if not text.strip():
                if none_word:
                    self._set(path, None)
                return
            try:
                number = float(text)
            except ValueError:
                self._flash(f"'{text}' isn't a number.", RED)
                return
            number = _round(_clamp(number, low, high), whole)
            if number != self._get(path):
                self._set(path, number)
            return
        if path == ("name",):
            text = " ".join(text.split())
            if not text:
                return
        if text != (self._get(path) or ""):
            self._set(path, text if text or len(path) > 1 else None)

    def _type_event(self, evt):
        typing = self.typing
        if evt.type == pygame.TEXTINPUT:
            text = evt.text
            if typing["kind"] == "text" and typing["path"] != ("name",):
                text = getattr(evt, "lines", text)   # (19e fix 2: pasted, with its line breaks)
            if typing["kind"] == "number":
                text = "".join(c for c in text if c in "0123456789.-")
                if typing["fresh"]:
                    typing["text"] = ""
            elif typing["kind"] == "flag":
                text = "".join(c for c in text.replace(" ", "_") if _FLAG.fullmatch(c))
            typing["fresh"] = False
            typing["text"] = (typing["text"] + text)[:typing["limit"]]
        elif evt.type == pygame.KEYDOWN:
            typing["text"] = clip_key(evt, typing["text"])   # (19e fix 2)
            if evt.key == pygame.K_BACKSPACE:
                typing["text"] = typing["text"][:-1]
                typing["fresh"] = False
            elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and held_shift() and typing["kind"] == "text" \
                    and typing["path"] != ("name",):
                typing["text"] = (typing["text"] + "\n")[:typing["limit"]]   # (Shift+Enter: a new line)
                typing["fresh"] = False
            elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
                self._stop_typing()
            elif evt.key == pygame.K_ESCAPE:
                self._stop_typing(commit=False)
                return
        if typing.get("preview") and self.typing is typing:
            self.shown = (typing["preview"], typing["text"])

    # --- Attack previews ---

    def _press(self, pos, button):
        item = self._hot_at(pos)
        action: Any = None if item is None else item.right if button == 3 else item.click
        if action is not None:
            action()
            play_sound("click")

    # --- Drawing ---

    def _draw_panel(self, surface):
        x, y = self.PANEL.x, self.PANEL.y
        widths = [self._width(tab) for tab in self.TABS]
        gap = (self.PANEL.width - sum(widths)) // len(self.TABS)
        for i, tab in enumerate(self.TABS):
            rect = pygame.Rect(x, y, widths[i] + gap - 2, 32)
            self._button(surface, rect, tab, lambda n=i: self._switch(n), self.TAB_HELP[tab], active=i == self.tab)
            if i == self.tab:
                surface.fill(YELLOW, (rect.x + 6, rect.bottom, rect.width - 12, 2))
            x += widths[i] + gap
        rows = getattr(self, f"_rows_{self.TABS[self.tab].lower()}")()
        top, bottom = self.PANEL.y + 44, self.PANEL.bottom
        total = sum(h for h, _f in rows)
        tab = self.TABS[self.tab]
        most = max(0, total - (bottom - top))
        self.scroll[tab] = min(self.scroll[tab], most)
        row_y = top - self.scroll[tab]
        for height, draw in rows:
            if row_y >= top - 2 and row_y + height <= bottom + 2:
                draw(surface, self.PANEL.x + 4, row_y)
            row_y += height
        if most:
            track = bottom - top
            thumb = max(20, track * track // total)
            at = top + (track - thumb) * self.scroll[tab] // most
            surface.fill(DARK, (self.PANEL.right - 3, at, 3, thumb))

    def _switch(self, index):
        self._stop_typing()
        self.tab = index
        self.shown = None

    def _header(self, text, note=None):
        def draw(surface, x, y):
            self._text(surface, text, (x, y + 8), YELLOW)
            if note:
                self._text(surface, note, (x + self._width(text) + 12, y + 14), GREY, font=self.tiny)
        return 40, draw

    def _note(self, text, color=GREY):
        lines = wrap_text(self.tiny, text, self.PANEL.width - 16)

        def draw(surface, x, y):
            for i, line in enumerate(lines):
                self._text(surface, line, (x, y + 2 + i * 19), color, font=self.tiny)
        return len(lines) * 19 + 8, draw

    def _label(self, surface, x, y, text, tip):
        w = self._text(surface, text, (x, y + 2), GREY)
        self.hot.append(Hot((x, y, max(w, 1), 30), None, tip))

    def _number_row(self, path, spec_key, label=None):
        def draw(surface, x, y):
            spec = self.NUMBERS[spec_key]
            self._label(surface, x, y, label or spec[0], spec[6])
            self._number(surface, x + self.LABEL_W, y, path, spec_key)
        return self.ROW, draw

    def _number(self, surface, x, y, path, spec_key, width=72, suffix=""):
        label, low, high, step, whole, none_word, tip = self.NUMBERS[spec_key]
        value = self._value(path, spec_key)
        minus = pygame.Rect(x, y + 3, 22, 24)
        box = pygame.Rect(minus.right + 3, y, width, 30)
        plus = pygame.Rect(box.right + 3, y + 3, 22, 24)
        mouse = pygame.mouse.get_pos()
        for rect, sign in ((minus, -1), (plus, 1)):
            color = YELLOW if rect.collidepoint(mouse) else GREY
            pygame.draw.rect(surface, color, rect, width=1)
            cx, cy = rect.center
            surface.fill(color, (cx - 5, cy - 1, 10, 2))
            if sign > 0:
                surface.fill(color, (cx - 1, cy - 5, 2, 10))
            self.hot.append(Hot(rect, lambda s=sign: self._step(path, spec_key, s), tip + " (Shift: bigger steps.)"))
        typing: Any = self.typing if self.typing is not None and self.typing["path"] == path else None
        pygame.draw.rect(surface, YELLOW if typing else WHITE if box.collidepoint(mouse) else DARK, box, width=1)
        text = typing["text"] if typing else (none_word if value is None else
                                              f"{value:g}" if isinstance(value, float) else str(value))
        text += "" if typing or value is None else suffix
        image = self.small.render(fit_text(self.small, text, box.width - 4), True, YELLOW if typing else WHITE)
        surface.blit(image, (box.centerx - image.get_width() // 2, box.centery - image.get_height() // 2))
        if typing and int(time.time() * 2) % 2 == 0:
            surface.fill(YELLOW, (box.centerx + image.get_width() // 2 + 2, box.y + 6, 2, box.height - 12))
        self.hot.append(Hot(box, lambda: self._start_typing(path, "number", 8, spec=spec_key),
                            tip + " Click to type a number."))
        return plus.right

    def _text_box(self, surface, rect, path, tip, limit=None, preview=None, kind="text"):
        limit = limit or self.TEXT_LIMIT
        typing: Any = self.typing if self.typing is not None and self.typing["path"] == path else None
        hovered = rect.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(surface, YELLOW if typing else WHITE if hovered else DARK, rect, width=2)
        value = self._get(path)
        text = typing["text"] if typing else str(value or "")
        flat = text.replace("\n", " / ")
        shown = tail(self.small, flat, rect.width - 20) if typing else fit_text(self.small, flat, rect.width - 14)
        if not text and not typing:
            shown, color = "(empty)", DARK
        else:
            color = WHITE
        image = self.small.render(shown, True, color)
        surface.blit(image, (rect.x + 8, rect.centery - image.get_height() // 2))
        if typing and int(time.time() * 2) % 2 == 0:
            surface.fill(WHITE, (rect.x + 10 + image.get_width(), rect.y + 7, 3, rect.height - 14))

        def click():
            self._start_typing(path, kind, limit, preview)
        lines = " Shift+Enter starts a new line." if kind == "text" and path != ("name",) else ""
        self.hot.append(Hot(rect, click, tip + " Click to change it." + lines))
        return rect.right

    def _text_row(self, label, path, tip, preview="box"):
        def draw(surface, x, y):
            self._label(surface, x, y, label, tip)
            self._text_box(surface, pygame.Rect(x + self.LABEL_W - 40, y, self.PANEL.width - self.LABEL_W + 30, 30), path, tip,
                           preview=preview)
        return self.ROW, draw

    def _cycle(self, surface, rect, value, names, step, tip, enabled=True):
        hovered = enabled and rect.collidepoint(pygame.mouse.get_pos())
        color = YELLOW if hovered else WHITE if enabled else DARK
        self._text(surface, "<", (rect.x + 2, rect.y + 2), GREY)
        self._text(surface, ">", (rect.right - 2, rect.y + 2), GREY, right=True)
        shown = fit_text(self.small, names.get(value, str(value)), rect.width - 44)
        self._text(surface, shown, (rect.centerx, rect.y + 2), color, center=True)
        self.hot.append(Hot(rect, (lambda: step(1)) if enabled else None, tip + " (Right-click goes back.)",
                            right=(lambda: step(-1)) if enabled else None))

    def _choice_row(self, label, path, options, tip, default=None, width=None):
        """A < value > row over [(value, name)]."""
        def draw(surface, x, y):
            self._label(surface, x, y, label, tip)
            self._choice(surface, pygame.Rect(x + self.LABEL_W, y, width or self.PANEL.width - self.LABEL_W - 12, 30), path,
                         options, tip, default)
        return self.ROW, draw

    def _choice(self, surface, rect, path, options, tip, default=None):
        values = [v for v, _n in options]
        value = self._get(path, default)
        names = dict(options)

        def step(direction):
            index = values.index(value) if value in values else -1
            self._set(path, values[(index + direction) % len(values)])
        self._cycle(surface, rect, value, names, step, tip, enabled=bool(values))

    def _toggle_row(self, label, path, tip, default=True):
        def draw(surface, x, y):
            self._label(surface, x, y, label, tip)
            value = bool(self._get(path, default))
            self._button(surface, (x + self.LABEL_W, y, 64, 30), "On" if value else "Off",
                         lambda: self._set(path, not value), tip, active=value)
        return self.ROW, draw

    def _buttons_row(self, buttons):
        """[(text, action, help, enabled)] in a row."""
        def draw(surface, x, y):
            for text, action, tip, enabled in buttons:
                width = self._width(text) + 18
                self._button(surface, (x, y, width, 30), text, action, tip, enabled=enabled)
                x += width + 8
        return self.ROW, draw

    def _list_rows(self, label, path, tip, preview, add_text):
        rows = [self._header(label)]
        items = self._get(path) or []
        for i in range(len(items)):
            def draw(surface, x, y, n=i):
                self._text_box(surface, pygame.Rect(x, y, self.PANEL.width - 50, 30), path + (n,), tip, preview=preview)
                self._button(surface, (x + self.PANEL.width - 44, y, 30, 30), "x", lambda: self._remove(path, n),
                             "Remove this line.")
            rows.append((self.ROW, draw))

        def add():
            index = self._add(path, "", self.LIST_LIMIT)
            if index is not None:
                self._start_typing(path + (index,), preview=preview)
        rows.append(self._buttons_row([(add_text, add, f"Add a line ({self.LIST_LIMIT} at most).", len(items) < self.LIST_LIMIT)]))
        return rows

    # Stats


def _clamp(value, low, high):
    return max(low, min(high, value))


def _round(value, whole):
    return int(round(value)) if whole else round(float(value), 2)
