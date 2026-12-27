"""The item editor (step 16d): make and change one of a world's items, and see how it shows.

    editor = ItemEditor(font, small)
    editor.open(place, item_id, data, ask=ask, on_exit=on_exit, saved=None)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt)

place: an itemlib place (one of your worlds, or a built-in one to look at). ask(question,
[(label, action), ...]) shows a question. on_exit(item_id) runs when it closes (the id it
was saved as, or None).

The screen: a top bar (the item's name; Undo, Redo, Save, Back), on the left how players
will see it (in their bag, with its description, and in a shop, with its price and what a
shop gives for it), and on the right its settings: what kind of item it is, its
description, healing or AT/DF, its worth, and the script it runs when used.

Everything you change is kept in `model`, the item's JSON as items.py reads it;
itemlib.clean() tidies it for saving. Saving rewrites items.json with the other items as
they were. The form itself is formeditor.FormEditor.
"""
import copy
import time
from typing import Any

import pygame

import itemlib as lib
from editorkit import DARK, RED, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from items import MAX_BONUS, MAX_DESCRIPTION, MAX_HEAL, MAX_NAME, MAX_WORTH, TYPES, read_item
from paths import FONTS_DIR
from textmarkup import parse as parse_markup
from ui import GREY, WHITE, YELLOW, fit_text, wrap_text

TOP = pygame.Rect(0, 0, 1280, 50)
VIEW = pygame.Rect(14, 60, 748, 650)
PANEL = pygame.Rect(776, 56, 498, 658)
DRAFT_EVERY = 60.0
TABS = ("Item",)
TAB_HELP = {"Item": "What kind of item it is, what it says, what it does and what it's worth."}
NUMBERS = {
    "heal": ("Heals", 0, MAX_HEAL, 1, True, None, "HP it restores when used (it's used up)."),
    "at": ("AT", -MAX_BONUS, MAX_BONUS, 1, True, None, "Added to AT while it's worn."),
    "df": ("DF", -MAX_BONUS, MAX_BONUS, 1, True, None, "Added to DF while it's worn."),
    "worth": ("Worth", 0, MAX_WORTH, 1, True, None, "What it's worth in money: shops sell it for this and buy it back "
                                                    "for half, unless a shop sets its own prices. 0: shops only sell it "
                                                    "at a price they set."),
}
KIND_HELP = {"item": "Using it runs its script (the script decides whether it's used up).",
             "consumable": "Used up when used: it heals, then runs its script if it has one.",
             "weapon": "Worn with EQUIP: its AT and DF are added to yours.",
             "armor": "Worn with EQUIP, in the armor slot: its DF and AT are added to yours.",
             "key": "Can't be dropped or sold, so a quest can't get stuck. Using it runs its script."}


class _Files:
    check_name, save, save_draft, drop_draft, clean = (staticmethod(lib.check_name), staticmethod(lib.save_item),
                                                       staticmethod(lib.save_draft), staticmethod(lib.drop_draft),
                                                       staticmethod(lib.clean))


FILES = _Files()


class ItemEditor(FormEditor):
    flash_area = VIEW
    NUMBERS, TABS, TAB_HELP, PANEL = NUMBERS, TABS, TAB_HELP, PANEL
    DEFAULTS = {"heal": 0, "at": 0, "df": 0, "worth": 0}   # (what an unset number shows)
    TEXT_LIMIT = MAX_DESCRIPTION
    NOUN = "item"
    SAVED_AS = "Saved as {id} in items.json."
    ask: Any
    on_exit: Any
    history: Any
    scroll: dict
    time: float
    last_draft: float
    scripts: list

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}
        self.place = None
        self.money_name = "G"

    @property
    def dirty(self):
        """(A built-in world's is only looked at: leaving never asks about saving it.)"""
        return not self.place.read_only and super().dirty

    def _files(self) -> Any:
        return FILES

    # --- Opening and closing ---

    def open(self, place, item_id, data, ask, on_exit, saved=None):
        self.place, self.item_id = place, item_id
        self.ask, self.on_exit = ask, on_exit
        self.model = _normal(data)
        self.saved = _normal(saved) if saved is not None else (copy.deepcopy(self.model) if item_id else None)
        self.history = History(self.model)
        self.tab = 0
        self.scroll = {t: 0 for t in TABS}
        self.typing = None
        self.shown = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.world_warned = False
        self.away = False
        self.scripts = lib.choices(place)
        self.money_name = _money_name(place.world_root)
        self.visible = True
        self._changed(commit=False)

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)
        cleaned = lib.clean(self.model)
        self.item, problems = read_item(self.item_id or lib.slug(cleaned["name"]), cleaned)
        self.problems = [p.split(": ", 2)[-1] for p in problems]
        if self.model.get("use") and self.model["use"] not in self.scripts:
            self.problems.append(f"Its script, {self.model['use']}, isn't in this world.")

    def _set_kind(self, kind: Any):
        """A new kind keeps what still makes sense (worth, description) and starts the rest."""
        self.model["type"] = kind
        if kind in ("weapon", "armor") and not (self.model.get("at") or self.model.get("df")):
            self.model["at" if kind == "weapon" else "df"] = 1
        if kind == "consumable" and not self.model.get("heal"):
            self.model["heal"] = 10
        self._changed()

    # --- Each frame, input ---

    def update(self, dt, _keys):
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        if self.dirty and now - self.last_draft >= DRAFT_EVERY and not self.place.read_only:
            self.last_draft = now
            lib.save_draft(self.place, self.item_id, self.model)
        self._hover(dt)

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            ctrl, shift = held_ctrl(), held_shift()
            if evt.key == pygame.K_ESCAPE:
                self.leave()
            elif ctrl and evt.key == pygame.K_s:
                self.save()
            elif ctrl and evt.key == pygame.K_z:
                self.redo() if shift else self.undo()
            elif ctrl and evt.key == pygame.K_y:
                self.redo()
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEWHEEL and PANEL.collidepoint(pygame.mouse.get_pos()):
            self.scroll["Item"] = max(0, self.scroll["Item"] - evt.y * self.ROW)

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_view(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 5, TOP.bottom), (PANEL.left - 5, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    def _draw_top(self, surface):
        y = 9
        writable = not self.place.read_only
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Save", self.save, writable, "Save it into the world's items.json (Ctrl+S)."),
                   ("Back", self.leave, True, "Back to the item list (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",),
                       "The item's name, as players see it (up to 30 letters).", limit=MAX_NAME)
        where = (f"{self.place.name}: items.json, {self.item_id}" if self.item_id else f"{self.place.name}: not saved yet")
        if self.place.read_only:
            where += " (a built-in world: look only)"
        elif self.dirty and self.item_id:
            where += " (changed)"
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)

    def _draw_view(self, surface):
        """How players will see it: in their bag, and in a shop."""
        item = self.item
        x, y = VIEW.x + 10, VIEW.y + 6
        self._text(surface, "In your bag", (x, y), GREY, font=self.tiny)
        box = pygame.Rect(VIEW.x, y + 22, VIEW.width, 220)
        _frame(surface, box)
        name = item.name if item is not None else self.model.get("name", "")
        self._text(surface, fit_text(self.font, name, box.width - 60), (box.x + 30, box.y + 18), YELLOW, font=self.font)
        kind_line = lib.TYPE_NAMES.get(item.type if item else "item", "Item")
        if item is not None and item.type == "consumable" and item.heal:
            kind_line += f" - heals {item.heal} HP"
        elif item is not None and item.equippable:
            bonus = [f"AT {item.at:+d}"] * bool(item.at) + [f"DF {item.df:+d}"] * bool(item.df)
            kind_line += " - " + (", ".join(bonus) or "no bonus")
        self._text(surface, kind_line, (box.x + 30, box.y + 58), GREY)
        description = _plain(self.shown[1] if self.shown is not None else self.model.get("description", "")) \
            or "(No description.)"
        line_y = box.y + 92
        for paragraph in description.split("\n"):
            for line in wrap_text(self.font, paragraph, box.width - 60):
                if line_y + 32 > box.bottom - 6:
                    break
                self._text(surface, line, (box.x + 30, line_y), WHITE, font=self.font)
                line_y += 32
        self.hot.append(Hot(box, None, "How it shows in the character menu's ITEM list (its description as the "
                                       "text box shows it)."))

        y = box.bottom + 18
        self._text(surface, "In a shop", (x, y), GREY, font=self.tiny)
        shop = pygame.Rect(VIEW.x, y + 22, VIEW.width, 140)
        _frame(surface, shop)
        worth = item.worth if item is not None else 0
        money = self.money_name
        if item is not None and item.type == "key":
            lines = [("Key items can't be bought back by shops or sold by players.", GREY),
                     ("A shop can still sell one, at a price it sets.", GREY)]
        elif worth:
            lines = [(f"Sells for {worth} {money}", WHITE),
                     (f"A shop gives {worth // 2} {money} for it (half), unless it sets its own price.", GREY)]
        else:
            lines = [("No worth: shops only sell it at a price they set,", GREY),
                     ("and only buy it if they set a buy price.", GREY)]
        price = self._width(f"{worth}{money}", self.font) + 16 if worth else 0
        self._text(surface, fit_text(self.font, name, min(380, shop.width - 60 - price)), (shop.x + 30, shop.y + 20), WHITE, font=self.font)
        if worth and (item is None or item.type != "key"):
            self._text(surface, f"{worth}{money}", (shop.right - 30, shop.y + 20), WHITE, font=self.font, right=True)
        for i, (text, color) in enumerate(lines):
            self._text(surface, fit_text(self.small, text, shop.width - 60), (shop.x + 30, shop.y + 66 + i * 28), color)

        y = shop.bottom + 16
        notes = [(p, RED) for p in self.problems]
        if not notes:
            notes = [(KIND_HELP.get(item.type if item else "item", ""), GREY)]
            if self.model.get("use") and item is not None and not item.equippable:
                notes.append((f"Using it runs the script {self.model['use']}.", GREY))
        for text, color in notes:
            for line in wrap_text(self.tiny, text, VIEW.width - 10):
                if y + 19 > VIEW.bottom:
                    break
                self._text(surface, line, (VIEW.x + 4, y), color, font=self.tiny)
                y += 19

    # --- The tab ---

    def _rows_item(self):
        kind: Any = self.model.get("type") if self.model.get("type") in TYPES else "item"
        rows: list = [self._header("Item", self.item_id or "new")]

        def draw_kind(surface, x, y):
            tip = "What kind of item it is. " + KIND_HELP[kind]
            self._label(surface, x, y, "Kind", tip)
            names = dict(lib.TYPE_NAMES)

            def step(direction):
                self._set_kind(TYPES[(TYPES.index(kind) + direction) % len(TYPES)])
            self._cycle(surface, pygame.Rect(x + self.LABEL_W, y, PANEL.width - self.LABEL_W - 12, 30), kind, names,
                        step, tip, enabled=not self.place.read_only)
        rows.append((self.ROW, draw_kind))
        rows.append(self._text_row("Says", ("description",), "Its description in the character menu (markup works; "
                                   "start with * as the game's do)."))
        if kind == "consumable":
            rows.append(self._number_row(("heal",), "heal"))
        if kind in ("weapon", "armor"):
            rows.append(self._number_row(("at",), "at"))
            rows.append(self._number_row(("df",), "df"))
        if kind != "key":
            rows.append(self._number_row(("worth",), "worth"))
        if kind not in ("weapon", "armor"):
            scripts = [(None, "None")] + [(s, s) for s in self.scripts]
            if self.model.get("use") and self.model["use"] not in self.scripts:
                scripts.append((self.model["use"], f"{self.model['use']} (missing)"))
            rows.append(self._choice_row("When used", ("use",), scripts,
                                         "A script of the world's that runs when it's used (dialogue/ or scripts/)."
                                         + (" A consumable heals first." if kind == "consumable" else "")))
            if not self.scripts:
                rows.append(self._note("This world has no scripts yet, so using it only does what its kind does."))
        rows.append(self._note(KIND_HELP[kind]))
        if self.item_id:
            rows.append(self._note(f"Its id is {self.item_id}: scripts, chests, shops and saved bags find it by that, "
                                   "so changing its name changes nothing else."))
        else:
            rows.append(self._note("Its id comes from its name when it's first saved, and stays the same after that."))
        return rows


def _normal(data):
    model = copy.deepcopy(data) if isinstance(data, dict) else {}
    if not (isinstance(model.get("name"), str) and model["name"].strip()):
        model["name"] = "New item"
    if model.get("type") not in TYPES:
        model["type"] = "item"
    return model


def _money_name(root):
    from stats import StatRules
    from items import ItemBook
    # noinspection PyBroadException
    try:
        return StatRules.load(root, ItemBook(root)).money_name
    except Exception:
        return "G"


def _frame(surface, rect):
    pygame.draw.rect(surface, (0, 0, 0), rect)
    pygame.draw.rect(surface, WHITE, rect, width=3)


def _plain(text):
    return "".join(g.char for g in parse_markup(text or "")[0])
