"""(19g.2) The vessel parts list: what Create > Vessel parts opens.

    screen = PartsScreen(panel, center, font, small, on_edit=..., on_close=...)
    screen.open(select=None, note=None)      your packs: New, Edit, Duplicate, Delete, Export, Import
    screen.menus, .visible, .back(), .drop(path), .ask(question, [(label, action), ...])

on_edit(pack, sheet) opens the editor (partseditor.py; sheet: a filled sheet to read into it at once).
on_library() opens the library's vessel parts, on_copied(old, new) runs after Duplicate (main.py: a copy of
someone else's keeps saying so).
"""
from typing import Any

import pygame

import desktop
import vesselpacks as lib
from importer import ImportKindError, recognise
from ui import GREY, WHITE, Button, Label, ListBox, Menu, Row, TextBlock, fit_text, list_tabs, start_tab, wrap_text

ERROR = (255, 110, 110)
OK = (130, 230, 130)
WIDTH = 900
WORDS = {"race": ("race", "races"), "hair": ("hairstyle", "hairstyles"), "top": ("top", "tops"), "bottom": ("bottom", "bottoms"),
         "tail": ("tail", "tails"), "extra": ("extra", "extras")}


def about(one):
    """What's in a pack, in words: "Ray  -  2 tops, 1 hat"."""
    counts = [("race", len(one.races))] + [(c, len(one.of(c))) for c in lib.CATEGORIES]
    words = ", ".join(f"{n} {WORDS[c][n != 1]}" for c, n in counts if n) or "nothing in it yet"
    if one.kind == "set":
        words = "A whole set: " + ("its own body, " if one.body else "its body isn't drawn yet, ") + words
    return (f"By {one.credit}  -  " if one.credit else "") + words


class PartsScreen:
    def __init__(self, panel, center, font, small, on_edit, on_close):
        self.font, self.small = font, small
        self.on_edit, self.on_close = on_edit, on_close
        self.on_library = self.on_copied = None
        self.author = lambda: ""             # who a new pack is by, to start with
        self.packs = []
        self.selected = None

        self.menu = Menu(panel, center, size=(1000, None), padding=(40, 20), spacing=8)
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.list = ListBox(font, small, WIDTH, rows=4, on_select=self._pick, empty_text="No packs yet. New > Make one starts one.")
        self.new_button = Button("Make one", font, (0, 0), self.new)
        self.edit_button = Button("Edit", font, (0, 0), self.edit)
        self.duplicate_button = Button("Duplicate", font, (0, 0), self.duplicate)
        self.delete_button = Button("Delete", font, (0, 0), self.delete)
        self.export_button = Button("Export", font, (0, 0), self.export)
        self.import_button = Button("Import", font, (0, 0), self.import_with_dialog)
        self.folder_button = Button("Folder", font, (0, 0), self.open_folder)
        self.library_button = Button("Library", font, (0, 0), lambda: self.on_library and self.on_library())
        self.menu.add(Label("Vessel parts", font, padding=4))
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.list.button = self.edit_button
        self.tabs = list_tabs(small, "pack", [self.edit_button, self.duplicate_button, self.delete_button],
                              [self.new_button, self.import_button], [self.export_button, self.library_button], [self.folder_button])   # (19.5)
        self.menu.add(self.tabs)
        self.menu.add(Button("Back", font, (0, 0), self.back))

        # A question with up to three answers
        self.prompt = Menu(panel, center, min_size=(700, 0))
        self.prompt_text = TextBlock(font, 820, lines=3, align="center")
        self.prompt_row = Row([], spacing=40)
        self.prompt.add(self.prompt_text)
        self.prompt.add(self.prompt_row, space_before=8)
        self.prompt.cursor.start_last = True   # (19.5: on the one that does nothing)
        self.prompt_choices = []
        self.prompt_back: Any = None

    @property
    def menus(self):
        return [self.menu, self.prompt]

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
        self._refresh(select, note)
        start_tab(self.tabs, bool(self.packs))   # (19.5)
        self._open(self.menu)

    def _refresh(self, select=None, note=None):
        self.packs = lib.list_packs()
        items = [(one.name, one.problem, ERROR) if one.problem else (one.name, fit_text(self.small, about(one), WIDTH - 30), WHITE)
                 for one in self.packs]
        index = next((i for i, p in enumerate(self.packs) if p.id == select), None)
        if index is None and self.packs:
            index = min(self.selected or 0, len(self.packs) - 1)
        self.selected = index
        self.list.set_items(items, index)
        if note is None:
            note = ("Hair, clothes, tails and more for the vessel maker, in packs. Everyone sees a vessel made with "
                    "them; only changing it needs the pack.", GREY)
        self.note.set_text(*((note, GREY) if isinstance(note, str) else note))
        self._enable()

    def _enable(self):
        one: Any = self.pack
        fine = bool(one) and not one.problem
        self.edit_button.enabled = self.duplicate_button.enabled = fine
        self.export_button.enabled = fine and one.usable
        self.delete_button.enabled = one is not None

    def _pick(self, index):
        self.selected = index
        self._enable()

    @property
    def pack(self) -> Any:
        if self.selected is None or self.selected >= len(self.packs):
            return None
        return self.packs[self.selected]

    def back(self):
        """Escape or Back: one step back, or out."""
        if self.prompt.visible:
            self._answer(self.prompt_choices[-1][1] if self.prompt_choices else None)
        else:
            self.close()
            self.on_close()

    # --- Questions ---

    def ask(self, question, choices, back=None):
        """Ask with up to three answers [(label, action or None)]; Escape picks the last.
        back: the menu to show again afterwards (None: none, e.g. over the editor)."""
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
        self.ask("Parts for the game's body, like a hat or a jacket? Or a whole set, with a body of your own?", [
            ("Parts", lambda: self._new("extra")), ("A whole set", lambda: self._new("set")), ("Cancel", None)], back=self.menu)

    def _new(self, kind, name=None, sheet=None):
        try:
            one = lib.new_pack(lib.free_name(name or ("My parts" if kind == "extra" else "My set")), self.author(), kind)
        except (lib.PackError, OSError) as err:
            self.note.set_text(f"Couldn't make it: {err}", ERROR)
            return
        self.close()
        self.on_edit(one, sheet)

    def edit(self):
        one = self.pack
        if one is not None and not one.problem:
            self.close()
            self.on_edit(one, None)

    def duplicate(self):
        one = self.pack
        if one is None or one.problem:
            return
        try:
            made = lib.duplicate(one)
        except (lib.PackError, OSError) as err:
            self.note.set_text(f"Couldn't copy it: {err}", ERROR)
            return
        if self.on_copied is not None:
            self.on_copied(one, made)
        self._refresh(select=made.id, note=(f"Copied as {made.name}.", OK))

    def delete(self):
        one = self.pack
        if one is None:
            return

        def go():
            try:
                lib.delete(one)
            except OSError as err:
                self._refresh(note=(f"Couldn't delete it: {err}", ERROR))
                return
            self._refresh(note=(f"Deleted {one.name}.", GREY))
        self.ask(f"Delete {one.name}? Vessels made with it stay as they are, but can't be changed part by part any more. "
                 "This can't be undone.", [("Delete", go), ("Cancel", None)], back=self.menu)

    # --- Export and import ---

    def export(self):
        one = self.pack
        if one is None or one.problem:
            return
        try:
            path = lib.export_pack(one)
        except (lib.PackError, OSError) as err:
            self.note.set_text(f"Couldn't export it: {err}", ERROR)
            return
        desktop.open_folder(path.parent)
        self.note.set_text(f"Exported to {path.name} (in UserData/exports). Send that file to share it.", OK)

    @staticmethod
    def open_folder():
        lib.PACKS_DIR.mkdir(parents=True, exist_ok=True)
        desktop.open_folder(lib.PACKS_DIR)

    def import_with_dialog(self):
        if not desktop.dialogs_available():
            self.note.set_text("Drag a pack's .zip, or a sheet you drew on, onto this window to import it.", GREY)
            return
        was_fullscreen = pygame.display.is_fullscreen()
        if was_fullscreen:   # the dialog can open behind a fullscreen game
            pygame.display.toggle_fullscreen()
        try:
            path = desktop.pick_file("Choose a pack (.zip) or a sheet (.png)", [("Packs and sheets", "*.zip *.png"), ("All files", "*.*")])
        finally:
            if was_fullscreen:
                pygame.display.toggle_fullscreen()
        if path is not None:
            self.import_from(path)

    def drop(self, path):
        """A file dragged onto the window while the list is open."""
        if not self.prompt.visible:
            self.import_from(path)

    def import_from(self, path):
        """A pack (asking before it takes the place of one of yours), or a filled sheet as a new pack."""
        kind = sheet_kind(path)
        if kind is not None:
            self._new(kind, sheet_name(path), path)
            return
        try:
            if recognise(path).kind != "parts":
                raise lib.PackError("That isn't a pack of vessel parts (Create > Import takes everything else).")
            pending = lib.prepare_import(path)
        except (lib.PackError, ImportKindError, OSError) as err:
            print(f"[vessels] Import of {path} refused: {err}")
            self.note.set_text(f"Import failed: {err}", ERROR)
            return
        self.bring_in(pending)

    def bring_in(self, pending, done=None):
        """Install a pack that's been looked at. done(pack): afterwards, in place of showing it in the list."""
        def go(replace=True):
            try:
                one = pending.install(replace)
            except (lib.PackError, OSError) as err:
                self._refresh(note=(f"Import failed: {err}", ERROR))
                return
            if done is not None:
                done(one)
            else:
                self.open(select=one.id, note=(f"Imported {one.name}: its parts are in the vessel maker.", OK))
        if pending.taken is None:
            go()
        elif pending.same:
            if done is not None:
                done(pending.taken)
            else:
                self._refresh(select=pending.taken.id, note=(f"You have {pending.taken.name} already, exactly like this.", GREY))
        else:
            self.ask(f"You have {pending.taken.name} already. Put this version in its place, or keep both?", [
                ("Replace", go), ("Keep both", lambda: go(False)), ("Cancel", None)], back=self.menu if done is None else None)


def sheet_kind(path):
    """Which of the game's sheets a picture is ("extra", "set"), or None."""
    import vesseldraw
    if not str(path).lower().endswith(".png"):
        return None
    try:
        found = vesseldraw.is_guide(pygame.image.load(str(path)))
    except (OSError, pygame.error):
        return None
    return found[0] if found else None


def sheet_name(path):
    """What to call a pack made from a sheet: its file's name, without "sheet"."""
    import re
    from pathlib import Path
    return re.sub(r"\s*(vessel )?(parts |blank )?sheet( \d+)?$", "", Path(path).stem, flags=re.I).strip()[:lib.MAX_NAME] or None
