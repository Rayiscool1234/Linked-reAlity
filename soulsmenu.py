"""(19f.2) The SOULs list: what Create > SOULs opens, and picking one for a character.

    screen = SoulsScreen(panel, center, font, small, on_edit=..., on_close=...)
    screen.open(select=None, note=None)      your SOULs: New, Edit, Duplicate, Delete, Export, Import
    screen.pick(on_pick, on_cancel)          the same list, to pick one from (a character's SOUL page)
    screen.menus, .visible, .back(), .drop(path), .ask(question, [(label, action), ...])

on_edit(soul, new, saved, draft) opens the builder: new: it isn't kept yet; saved: as it's
kept, when `soul` is unsaved work. on_library() opens the library's SOULs. on_copied(old, new)
runs after Duplicate (main.py: a copy of someone else's keeps saying so).
"""
import copy
import time
from typing import Any

import pygame

import builtabilities as ba
import desktop
import soullib as lib
import soulstates
from ui import GREY, Button, Label, ListBox, Menu, Row, TextBlock, fit_text, list_tabs, start_tab, wrap_text

ERROR = (255, 110, 110)
OK = (130, 230, 130)
WARN = (255, 200, 120)
WIDTH = 900


def bright(colour):
    """A colour's RGB, light enough to read on black."""
    rgb = soulstates.rgb(colour)
    top: Any = max(rgb)
    if top >= 150:
        return rgb
    return tuple(min(255, round(c * 150 / top) if top else 150) for c in rgb)


class SoulsScreen:
    on_pick: Any

    def __init__(self, panel, center, font, small, on_edit, on_close):
        self.font, self.small = font, small
        self.on_edit, self.on_close = on_edit, on_close
        self.on_library = self.on_copied = None
        self.souls = []
        self.selected = None
        self.on_pick = self.on_cancel = None

        self.menu = Menu(panel, center, size=(1000, None), padding=(40, 20), spacing=8)
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.list = ListBox(font, small, WIDTH, rows=4, on_select=self._pick, empty_text="No SOULs here yet. New > Make one starts one.")
        self.new_button = Button("Make one", font, (0, 0), self.new)
        self.edit_button = Button("Edit", font, (0, 0), self.edit)
        self.duplicate_button = Button("Duplicate", font, (0, 0), self.duplicate)
        self.delete_button = Button("Delete", font, (0, 0), self.delete)
        self.export_button = Button("Export", font, (0, 0), self.export)
        self.import_button = Button("Import", font, (0, 0), self.import_with_dialog)
        self.folder_button = Button("Folder", font, (0, 0), self.open_folder)
        self.library_button = Button("Library", font, (0, 0), lambda: self.on_library and self.on_library())
        self.menu.add(Label("SOULs", font, padding=4))
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.list.button = self.edit_button
        self.tabs = list_tabs(small, "SOUL", [self.edit_button, self.duplicate_button, self.delete_button],
                              [self.new_button, self.import_button], [self.export_button, self.library_button], [self.folder_button])   # (19.5)
        self.menu.add(self.tabs)
        self.menu.add(Button("Back", font, (0, 0), self.back))

        # Picking one for a character
        self.pick_menu = Menu(panel, center, size=(1000, None), spacing=10)
        self.pick_note = TextBlock(small, WIDTH, lines=3, align="center")
        self.pick_list = ListBox(font, small, WIDTH, rows=4, on_select=self._pick,
                                 empty_text="None yet. Build one here, or in Create > SOULs.")
        self.use_button = Button("Use it", font, (0, 0), self._use)
        self.pick_list.button = self.use_button
        self.pick_menu.add(Label("My SOULs", font))
        self.pick_menu.add(self.pick_note)
        self.pick_menu.add(self.pick_list)
        self.pick_menu.add(Row([self.use_button, Button("Back", font, (0, 0), self.back)], spacing=60), space_before=4)

        # A question with up to three answers
        self.prompt = Menu(panel, center, min_size=(700, 0))
        self.prompt_text = TextBlock(font, 760, lines=3, align="center")
        self.prompt_row = Row([], spacing=50)
        self.prompt.add(self.prompt_text)
        self.prompt.add(self.prompt_row, space_before=8)
        self.prompt.cursor.start_last = True   # (19.5: on the one that does nothing)
        self.prompt_choices = []
        self.prompt_back: Any = None

    @property
    def menus(self):
        return [self.menu, self.pick_menu, self.prompt]

    @property
    def visible(self):
        return any(m.visible for m in self.menus)

    def close(self):
        for m in self.menus:
            m.close()

    def _open(self, menu):
        self.close()
        menu.open()

    # --- The list ---

    def open(self, select=None, note=None):
        self.on_pick = self.on_cancel = None
        self._refresh(select, note)
        start_tab(self.tabs, bool(self.souls))   # (19.5)
        self._open(self.menu)
        found = lib.load_draft()
        if found is not None:
            draft, when = found
            saved = next((s for s in self.souls if s.id == draft.id), None) if draft.id else None
            self.ask(f"There's an unsaved SOUL, {draft.name}, from {_when(when)}. Open it?", [
                ("Open it", lambda: self._edit(draft, new=saved is None, saved=saved, draft=True)),
                ("Throw it away", lib.drop_draft),
                ("Later", None)], back=self.menu)

    def _refresh(self, select=None, note=None):
        self.souls = lib.list_souls()
        items = [(one.name, one.problem, ERROR) if one.problem else (one.name, self._about(one), bright(one.colour))
                 for one in self.souls]
        index = next((i for i, s in enumerate(self.souls) if s.id == select), None)
        if index is None and self.souls:
            index = min(self.selected or 0, len(self.souls) - 1)
        self.selected = index
        for box in (self.list, self.pick_list):
            box.set_items(items, index)
        if note is None:
            note = ("A SOUL here is a colour of your own and the ability you built for it. A character's SOUL page "
                    "can use any of them.", GREY)
        self.note.set_text(*((note, GREY) if isinstance(note, str) else note))
        self._enable()

    def _about(self, one):
        price = ba.cost(one.ability)
        words = f"{price}% TP" + (" (too powerful)" if price > ba.TOO_MUCH else "")
        words += "  -  " + (ba.facts(one.ability) or "Does nothing yet.")
        if one.credit:
            words = f"By {one.credit}  -  " + words
        return fit_text(self.small, words, WIDTH - 30)

    def _enable(self):
        one: Any = self.soul
        usable = bool(one) and not one.problem
        self.edit_button.enabled = self.duplicate_button.enabled = self.export_button.enabled = usable
        self.delete_button.enabled = one is not None
        self.use_button.enabled = usable
        if self.on_pick is not None:
            words = "Pick one: this character gets a copy, so changing it later here doesn't change them."
            if usable:
                words = ba.facts(one.ability) + (f" {one.ability['words']}" if one.ability["words"] else "")
            self.pick_note.set_text(words, GREY)

    def _pick(self, index):
        self.selected = index
        self._enable()

    @property
    def soul(self) -> Any:
        if self.selected is None or self.selected >= len(self.souls):
            return None
        return self.souls[self.selected]

    def back(self):
        """Escape or Back: one step back, or out."""
        if self.prompt.visible:
            self._answer(self.prompt_choices[-1][1] if self.prompt_choices else None)
        elif self.pick_menu.visible:
            cancel = self.on_cancel
            self.close()
            if cancel is not None:
                cancel()
        else:
            self.close()
            self.on_close()

    # --- For a character ---

    def pick(self, on_pick, on_cancel):
        self.on_pick, self.on_cancel = on_pick, on_cancel
        self._refresh()
        self._open(self.pick_menu)

    def _use(self):
        one, go = self.soul, self.on_pick
        if one is None or one.problem or go is None:
            return
        self.close()
        go(one)

    # --- Questions ---

    def ask(self, question, choices, back=None):
        """Ask with up to three answers [(label, action or None)]; Escape picks the last.
        back: the menu to show again afterwards (None: none, e.g. over the builder)."""
        lines = max(1, min(7, len(wrap_text(self.font, question, self.prompt_text.rect.width))))
        self.prompt_text.max_lines = lines
        self.prompt_text.rect.height = lines * self.font.get_height()
        self.prompt_text.set_text(question)
        self.prompt_choices = list(choices)
        self.prompt_back = back
        self.prompt_row.widgets = [Button(label, self.font, (0, 0), lambda a=action: self._answer(a)) for label, action in choices]
        self._open(self.prompt)

    def _answer(self, action):
        back, self.prompt_back = self.prompt_back, None
        self.prompt.close()
        if back is not None:
            self._open(back)
        if action is not None:
            action()

    # --- New, Edit, Duplicate, Delete ---

    def new(self):
        ability = dict(ba.clean(ba.STARTER), name=lib.free_name("New SOUL"))
        self._edit(lib.Soul("", lib.START_COLOUR, ability), new=True)

    def edit(self):
        one = self.soul
        if one is not None and not one.problem:
            self._edit(one)

    def _edit(self, one, new=False, saved=None, draft=False):
        self.close()
        self.on_edit(copy.deepcopy(one), new, saved, draft)

    def duplicate(self):
        one = self.soul
        if one is None or one.problem:
            return
        try:
            made = lib.duplicate(one)
        except (lib.SoulError, OSError) as err:
            self.note.set_text(f"Couldn't copy it: {err}", ERROR)
            return
        if self.on_copied is not None:
            self.on_copied(one, made)
        self._refresh(select=made.id, note=(f"Copied as {made.name}.", OK))

    def delete(self):
        one = self.soul
        if one is None:
            return

        def go():
            try:
                lib.delete(one)
            except OSError as err:
                self._refresh(note=(f"Couldn't delete it: {err}", ERROR))
                return
            self._refresh(note=(f"Deleted {one.name}.", GREY))
        self.ask(f"Delete {one.name}? Characters who have it keep theirs. This can't be undone.",
                 [("Delete", go), ("Cancel", None)], back=self.menu)

    # --- Export and import ---

    def export(self):
        one = self.soul
        if one is None or one.problem:
            return
        try:
            path = lib.export_soul(one)
        except OSError as err:
            self.note.set_text(f"Couldn't export it: {err}", ERROR)
            return
        desktop.open_folder(path.parent)
        self.note.set_text(f"Exported to {path.name} (in UserData/exports). Send that file to share it.", OK)

    @staticmethod
    def open_folder():
        lib.SOULS_DIR.mkdir(parents=True, exist_ok=True)
        desktop.open_folder(lib.SOULS_DIR)

    def import_with_dialog(self):
        if not desktop.dialogs_available():
            self.note.set_text("Drag a SOUL's .json (or .zip) onto this window to import it.", GREY)
            return
        was_fullscreen = pygame.display.is_fullscreen()
        if was_fullscreen:   # the dialog can open behind a fullscreen game
            pygame.display.toggle_fullscreen()
        try:
            path = desktop.pick_file("Choose a SOUL (.json or .zip)", [("SOULs", "*.json *.zip"), ("All files", "*.*")])
        finally:
            if was_fullscreen:
                pygame.display.toggle_fullscreen()
        if path is not None:
            self.import_from(path)

    def drop(self, path):
        """A file dragged onto the window while the list is open."""
        if self.prompt.visible:
            return
        if self.pick_menu.visible:
            self.pick_note.set_text("SOULs are imported in Create > SOULs.", GREY)
            return
        self.import_from(path)

    def import_from(self, path):
        try:
            one = lib.install_soul(path)
        except (lib.SoulError, OSError) as err:
            print(f"[souls] Import of {path} refused: {err}")
            self.note.set_text(f"Import failed: {err}", ERROR)
            return
        self._refresh(select=one.id, note=(f"Imported {one.name}.", OK))


def _when(stamp):
    return time.strftime("%d %b, %H:%M", time.localtime(stamp))
