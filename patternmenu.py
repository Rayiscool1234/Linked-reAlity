"""The pattern list (step 15a): what "* Patterns" on the title screen opens.

    screen = PatternScreen(panel, center, font, small, on_edit=..., on_close=...)
    screen.open()
    screen.menus           the game's list of menus gets these
    screen.back()          Escape, in any of them
    screen.drop(path)      a .json or .zip dragged onto the window while it's open
    screen.ask(question, [(label, action), ...])   a question (the editor asks with it too)

on_edit(place, pattern_id, data, saved) opens the editor (pattern_id None: a new pattern;
saved: what's saved, when `data` is a draft). on_close() goes back to the title screen.

"Show" picks whose patterns are listed: yours (UserData/patterns), or one of your worlds'
(UserData/worlds); the built-in worlds' can be looked at, duplicated into yours and
exported, but not changed. The game's own patterns aren't listed: New can start from them.
"""
import time
from typing import Any

import pygame

import desktop
import patternlib as lib
from ui import GREY, WHITE, Button, Cycle, Label, ListBox, Menu, Row, TextBlock, TextField, list_tabs, start_tab, wrap_text

ERROR = (255, 110, 110)
OK = (130, 230, 130)
WARN = (255, 200, 120)
WIDTH = 900


class PatternScreen:
    def __init__(self, panel, center, font, small, on_edit, on_close):
        self.font, self.small = font, small
        self.on_edit, self.on_close = on_edit, on_close
        self.places = [lib.yours()]
        self.place = self.places[0]
        self.entries = []
        self.selected = None
        self.pending = None   # an import waiting for Replace / Keep both
        self.after_prompt = None
        self.flow_cancel: Any = None   # New attack from the character editor: Back from "Start from" goes there

        self.menu = Menu(panel, center, size=(1000, None), padding=(40, 20), spacing=8)
        self.show = Cycle("Show", small, ["yours"], "yours", on_change=lambda key: self._show(key))
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.list = ListBox(font, small, WIDTH, rows=4, on_select=self._pick,
                            empty_text="No patterns here yet. New > Make one starts one.")
        self.new_button = Button("Make one", font, (0, 0), self.new)
        self.edit_button = Button("Edit", font, (0, 0), self.edit)
        self.duplicate_button = Button("Duplicate", font, (0, 0), self.duplicate)
        self.rename_button = Button("Rename", font, (0, 0), self.rename)
        self.delete_button = Button("Delete", font, (0, 0), self.delete)
        self.export_button = Button("Export", font, (0, 0), self.export)
        self.import_button = Button("Import", font, (0, 0), self.import_with_dialog)
        self.folder_button = Button("Folder", font, (0, 0), self.open_folder)
        self.on_library = None   # (19a) main.py: the library's Patterns tab
        self.library_button = Button("Library", font, (0, 0), lambda: self.on_library and self.on_library())
        self.menu.add(Label("Patterns", font, padding=4))
        self.menu.add(self.show)
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.list.button = self.edit_button
        self.tabs = list_tabs(small, "pattern", [self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                              [self.new_button, self.import_button], [self.export_button, self.library_button], [self.folder_button])   # (19.5)
        self.menu.add(self.tabs)
        self.menu.add(Button("Back", font, (0, 0), self.back))

        # New: what to start from
        self.start_menu = Menu(panel, center, size=(1000, None), spacing=10)
        self.start_list = ListBox(font, small, WIDTH, rows=5, on_select=lambda i: None)
        self.start_menu.add(Label("Start from", font))
        self.start_menu.add(Label("Change a copy of any pattern, or start with nothing", small, color=GREY))
        self.start_menu.add(self.start_list)
        self.start_list.button = Button("Start", font, (0, 0), self._start_new)
        self.start_menu.add(Row([self.start_list.button,
                                 Button("Back", font, (0, 0), self._back_to_list)], spacing=60))
        self.start_choices = []

        # Rename
        self.name_menu = Menu(panel, center, size=(860, None), spacing=12)
        self.name_title = Label("Rename", font)
        self.name_field = TextField(font, 640, lib.MAX_NAME, placeholder="Its name", on_enter=self._rename_done)
        self.name_note = TextBlock(small, 760, lines=3, align="center")
        self.name_menu.add(self.name_title)
        self.name_menu.add(self.name_field)
        self.name_menu.add(self.name_note)
        self.name_menu.add(Row([Button("OK", font, (0, 0), self._rename_done),
                                Button("Cancel", font, (0, 0), self._back_to_list)], spacing=60))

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
        return [self.menu, self.start_menu, self.name_menu, self.prompt]

    @property
    def visible(self):
        return any(m.visible for m in self.menus)

    def close(self):
        for m in self.menus:
            m.close()
        if self.name_field.has_focus:
            self.name_field.blur()

    # --- The list ---

    def open(self, select=None, note=None, place_key=None):
        self.places = lib.places()
        keys = [p.key for p in self.places]
        names = {p.key: p.name + (" (read-only)" if p.read_only else "") for p in self.places}
        key = place_key or self.place.key
        self.show.set_options(keys, key if key in keys else "yours", names)
        self.place = self.places[keys.index(self.show.value)]
        self._refresh(select, note)
        start_tab(self.tabs, bool(self.entries))   # (19.5)
        self._open(self.menu)

    def _open(self, menu):
        self.close()
        menu.open()

    def _show(self, key):
        self.place = next(p for p in self.places if p.key == key)
        self._refresh()
        start_tab(self.tabs, bool(self.entries))

    def _refresh(self, select=None, note=None):
        self.entries = lib.list_patterns(self.place)
        items = []
        for entry in self.entries:
            if not entry.usable:
                items.append((entry.name, entry.problem or "Can't be used", ERROR))
            else:
                plural = "s" if entry.spawners != 1 else ""
                sub = f"{entry.id}.json  -  {entry.spawners} spawner{plural}, {entry.duration:g} s"
                if entry.problem:
                    sub += f"  -  {entry.problem}"
                items.append((entry.name, sub, WARN if entry.problem else WHITE))
        index = next((i for i, e in enumerate(self.entries) if e.id == select), None)
        if index is None and self.selected is not None and self.selected < len(self.entries):
            index = self.selected
        if index is None and self.entries:
            index = 0
        self.selected = index
        self.list.set_items(items, index)
        if note is None:
            note = self._place_note()
        if isinstance(note, str):
            note = (note, GREY)
        self.note.set_text(*note)
        self._enable()

    def _place_note(self):
        place = self.place
        if place.read_only:
            return "A built-in world: its patterns can't be changed. Duplicate copies one into yours."
        if place.is_world:
            return (f"Patterns in {place.name} (its patterns/ folder). Its enemies can attack with them, and "
                    "bullets can use its images.")
        return "Your own patterns (UserData/patterns). New > Make one starts from the game's or yours."

    def _enable(self):
        entry = self.entry
        writable = not self.place.read_only
        self.new_button.enabled = self.import_button.enabled = writable
        self.edit_button.enabled = writable and entry is not None and entry.data is not None
        self.rename_button.enabled = writable and entry is not None and entry.usable
        self.delete_button.enabled = writable and entry is not None
        self.duplicate_button.enabled = self.export_button.enabled = entry is not None and entry.usable

    def _pick(self, index):
        self.selected = index
        self._enable()

    @property
    def entry(self) -> Any:
        if self.selected is None or self.selected >= len(self.entries):
            return None
        return self.entries[self.selected]

    def _back_to_list(self):
        if self.name_field.has_focus:
            self.name_field.blur()
        if self.flow_cancel is not None:
            cancel, self.flow_cancel = self.flow_cancel, None
            self.close()
            cancel()
            return
        self._open(self.menu)

    def back(self):
        """Escape or Back: one step back, or out to the title screen."""
        if self.prompt.visible:
            self._answer(self.prompt_choices[-1][1] if self.prompt_choices else None)
        elif self.start_menu.visible or self.name_menu.visible:
            self._back_to_list()
        else:
            self.close()
            self.on_close()

    # --- Questions ---

    def ask(self, question, choices, back=None):
        """Ask with up to three answers [(label, action or None)]; Escape picks the last.
        back: the menu to show again afterwards (None: none, e.g. over the editor)."""
        lines = max(1, min(7, len(wrap_text(self.font, question, self.prompt_text.rect.width))))
        self.prompt_text.max_lines = lines   # (as tall as the question)
        self.prompt_text.rect.height = lines * self.font.get_height()
        self.prompt_text.set_text(question)
        self.prompt_choices = list(choices)
        self.prompt_back = back
        self.prompt_row.widgets = [Button(label, self.font, (0, 0), lambda a=action: self._answer(a))
                                   for label, action in choices]
        self._open(self.prompt)

    def _answer(self, action):
        back, self.prompt_back = self.prompt_back, None
        self.prompt.close()
        if back is not None:
            self._open(back)
        if action is not None:
            action()

    # --- New ---

    def new(self):
        draft = lib.load_draft(self.place, None)
        if draft is not None:
            data, when = draft
            name = data.get("name") or "a new pattern"

            def start_new():
                lib.drop_draft(self.place, None)
                self._choose_start()
            self.ask(f"There's an unsaved new pattern, {name}, from {_when(when)}. Open it?", [
                ("Open it", lambda: self._edit(None, data)),
                ("Start new", start_new),
                ("Cancel", None)], back=self.menu)
            return
        self._choose_start()

    def new_attack(self, on_cancel, place_key="yours"):
        """The character editor's New attack: a new pattern of yours (what to start from first;
        Back runs on_cancel). The enemy editor's New pattern: one in its world (place_key)."""
        self.places = lib.places()
        self.place = next((p for p in self.places if p.key == place_key), self.places[0])
        self.flow_cancel = on_cancel
        self._choose_start()

    def _choose_start(self):
        choices = [("Nothing", "An empty pattern: click in the box to add spawners", None)]
        for pattern_id, data in lib.game_patterns().items():
            choices.append((data.get("name") or pattern_id.title(), f"The game's ({pattern_id})", data))
        sources = [lib.yours()] + ([self.place] if self.place.is_world else [])
        for place in sources:
            for entry in lib.list_patterns(place):
                if entry.usable:
                    whose = "Yours" if not place.is_world else place.name
                    choices.append((entry.name, f"{whose} ({entry.id}.json)", entry.data))
        self.start_choices = choices
        self.start_list.set_items([(title, sub, WHITE) for title, sub, _data in choices], 0)
        self._open(self.start_menu)

    def _start_new(self):
        index = self.start_list.selected
        if index is None:
            return
        title, _sub, data = self.start_choices[index]
        if data is None:
            data = {"name": "New pattern", "duration": 6, "box": [280, 200], "spawners": []}
            name = lib.free_name("New pattern", self.place)
        else:
            data = lib.clean(data, images=self.place.is_world)
            name = lib.free_name(f"{title} copy", self.place)
        data["name"] = name
        self._edit(None, data)

    # --- Edit ---

    def edit(self):
        entry = self.entry
        if entry is None or entry.data is None:
            return
        if not entry.usable and lib.NEWER_VERSION in entry.problem:
            self.note.set_text(entry.problem, ERROR)
            return
        draft = lib.load_draft(self.place, entry.id)
        if draft is not None:
            data, when = draft

            def saved_one():
                lib.drop_draft(self.place, entry.id)
                self._edit(entry.id, entry.data)
            self.ask(f"{entry.name} has unsaved changes from {_when(when)}. Open them?", [
                ("Open them", lambda: self._edit(entry.id, data, saved=entry.data)),
                ("Open the saved one", saved_one),
                ("Cancel", None)], back=self.menu)
            return
        self._edit(entry.id, entry.data)

    def _edit(self, pattern_id, data, saved=None):
        self.flow_cancel = None
        self.close()
        self.on_edit(self.place, pattern_id, data, saved)

    # --- Duplicate, rename, delete ---

    def duplicate(self):
        entry = self.entry
        if entry is None:
            return
        try:
            place, pattern_id, note = lib.duplicate(self.place, entry)
        except OSError as err:
            self.note.set_text(f"Couldn't copy it: {err}", ERROR)
            return
        where = "" if place.key == self.place.key else " (into yours)"
        self.open(select=pattern_id, place_key=place.key,
                  note=(f"Copied{where}." + (f" {note}" if note else ""), OK))

    def rename(self):
        entry = self.entry
        if entry is None:
            return
        self.name_title.set_text(f"Rename {entry.name}")
        self.name_field.set_text(entry.name)
        users = lib.users(self.place, entry.id)
        lines = [("Its file name changes with it.", GREY)]
        if users:
            lines.append((" ".join(users) + " Those files will need the new name.", WARN))
        self.name_note.set_lines(lines)
        self._open(self.name_menu)
        self.name_field.focus()

    def _rename_done(self):
        entry = self.entry
        name = self.name_field.text.strip()
        if entry is None:
            return
        if name == entry.name:
            self._back_to_list()
            return
        try:
            pattern_id, note = lib.rename(self.place, entry, name)
        except ValueError as err:
            self.name_note.set_text(str(err), ERROR)
            return
        except OSError as err:
            self.name_note.set_text(f"Couldn't rename it: {err}", ERROR)
            return
        self.name_field.blur()
        self._refresh(select=pattern_id, note=(f"Renamed to {name}." + (f" {note}" if note else ""), OK))
        self._open(self.menu)

    def delete(self):
        entry = self.entry
        if entry is None:
            return
        users = lib.users(self.place, entry.id)
        question = f"Delete {entry.name}?" + ("" if not users else " " + " ".join(users)) + " This can't be undone."

        def go():
            try:
                lib.delete(self.place, entry)
            except OSError as err:
                self._refresh(note=(f"Couldn't delete it: {err}", ERROR))
                return
            self.selected = None
            self._refresh(note=(f"Deleted {entry.name}.", GREY))
        self.ask(question, [("Delete", go), ("Cancel", None)], back=self.menu)

    # --- Export and import ---

    def export(self):
        entry = self.entry
        if entry is None:
            return
        try:
            path = lib.export_pattern(self.place, entry)
        except OSError as err:
            self.note.set_text(f"Couldn't export it: {err}", ERROR)
            return
        desktop.open_folder(path.parent)
        self.note.set_text(f"Exported to {path.name} (in UserData/exports). Send that file to share it.", OK)

    def open_folder(self):
        self.place.folder.mkdir(parents=True, exist_ok=True)
        desktop.open_folder(self.place.folder)

    def import_with_dialog(self):
        if not desktop.dialogs_available():
            self.note.set_text("Drag a pattern's .json (or .zip) onto this window to import it.", GREY)
            return
        was_fullscreen = pygame.display.is_fullscreen()
        if was_fullscreen:   # the dialog can open behind a fullscreen game
            pygame.display.toggle_fullscreen()
        try:
            path = desktop.pick_file("Choose a pattern (.json, or .zip with images)",
                                     [("Patterns", "*.json *.zip"), ("All files", "*.*")])
        finally:
            if was_fullscreen:
                pygame.display.toggle_fullscreen()
        if path is not None:
            self.import_from(path)

    def drop(self, path):
        """A file dragged onto the window while the list is open."""
        if self.prompt.visible or self.name_menu.visible:
            self.note.set_text("Finish what's open first, then drop it again.", GREY)
            return
        if not self.menu.visible:
            self._open(self.menu)
        self.import_from(path)

    def import_from(self, path):
        try:
            pending = lib.prepare_pattern_import(path, self.place)
        except lib.PatternImportError as err:
            print(f"[patterns] Import of {path} refused: {err}")
            self.note.set_text(f"Import failed: {err}", ERROR)
            return
        if pending.existing is None:
            self._finish_import(pending, keep_both=False)
            return
        self.pending = pending
        self.ask(f"You already have {pending.existing.name}. Replace it with the imported one, or keep both?", [
            ("Replace", lambda: self._finish_import(pending, keep_both=False)),
            ("Keep both", lambda: self._finish_import(pending, keep_both=True)),
            ("Cancel", lambda: self._refresh(note=("Import cancelled.", GREY)))], back=self.menu)

    def _finish_import(self, pending, keep_both):
        self.pending = None
        try:
            pattern_id = pending.commit(keep_both=keep_both)
        except OSError as err:
            self._refresh(note=(f"Import failed: {err}", ERROR))
            return
        if pending.place.key != self.place.key:
            self.open(select=pattern_id, place_key=pending.place.key)
        notes = " ".join(pending.notes)
        self._refresh(select=pattern_id, note=(f"Imported {pending.name}." + (f" {notes}" if notes else ""),
                                               OK if not notes else WARN))


def _when(stamp):
    return time.strftime("%d %b, %H:%M", time.localtime(stamp))
