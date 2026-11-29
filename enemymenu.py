"""The Create hub, and the lists of a world's enemies (step 16a), battles (step 16b),
rooms (step 16c), items and shops (step 16d).

    hub = CreateHub(panel, center, font, small, on_patterns=..., on_enemies=..., on_battles=..., on_close=...,
                    on_rooms=..., on_items=..., on_shops=...)
    hub.open();  hub.menu             (the game's list of menus gets it)

"* Create" on the title screen opens the hub: Patterns (the pattern list, patternmenu.py),
Enemies, Battles, Rooms, Items and Shops (below). Items (ItemList) live in one file,
items.json: Rename only changes the name players see (16d).

    screen = EnemyScreen(panel, center, font, small, on_edit=..., on_close=...)   # or BattleList
    screen.open();  screen.menus;  screen.back()  (Escape, in any of them)
    screen.drop(path)                 a .json or .zip dragged onto the window while it's open
    screen.ask(question, [(label, action), ...])   a question (its editor asks with it too)

Each is a ListScreen over a Kind: what it lists, and the library that does the work
(enemylib.py, battlelib.py, placelib.py). Rooms (RoomList) have no New, Export or Import:
a room starts as a Tiled map, and Duplicate copies one in the same world (16c). Renaming
an enemy, battle or room offers to change the placed things that use it too (16c). on_edit(place, id, data, saved) opens the editor (id None: a new
one; saved: what's saved, when `data` is a draft). on_close() goes back to the hub.

"Show" picks the world: yours (UserData/worlds) can be changed; the built-in ones can be
looked at, exported and duplicated into one of yours (with what they need). New starts from
a simple one or a copy of one in the same world, and nothing is written until the editor
saves it.
"""
import time

import pygame

import battlelib
import desktop
import enemylib
import itemlib
import placelib
import shoplib
from ui import GREY, WHITE, Button, Cycle, Label, ListBox, Menu, Row, TextBlock, TextField, wrap_text

ERROR = (255, 110, 110)
OK = (130, 230, 130)
WARN = (255, 200, 120)
WIDTH = 900
COMING = ()


class Kind:
    """What a list screen lists: enemies (enemylib) or battles (battlelib)."""

    def __init__(self, lib, title, noun, plural, simple, new, list_fn, sub, export, prepare, import_error, folder_note,
                 placed=None):
        self.lib, self.title, self.noun, self.plural = lib, title, noun, plural
        self.simple, self.new, self.list, self.sub = simple, new, list_fn, sub
        self.export, self.prepare, self.import_error, self.folder_note = export, prepare, import_error, folder_note
        self.placed = placed   # what placed things call it ("enemy", "battle", "room"), to rename them too


ENEMIES = Kind(enemylib, "Enemies", "enemy", "enemies", ("A simple enemy", "HP 30, one ACT, attacks with Rain"),
               lambda place: dict(enemylib.NEW_ENEMY, name=enemylib.free_name("New enemy", place)),
               enemylib.list_enemies,
               lambda e: f"{e.id}.json  -  HP {e.hp}, {e.attacks} attack{'s' if e.attacks != 1 else ''}",
               enemylib.export_enemy, enemylib.prepare_enemy_import, enemylib.EnemyImportError,
               "Battles and scripts there can use them.", placed="enemy")
BATTLES = Kind(battlelib, "Battles", "battle", "battles", ("A new battle", "The world's first enemy, nothing else"),
               battlelib.new_battle, battlelib.list_battles,
               lambda e: f"{e.id}.json  -  " + (", ".join(e.enemies) or "no enemies")
               + (f"; {e.allies} all{'y' if e.allies == 1 else 'ies'}" if e.allies else ""),
               battlelib.export_battle, battlelib.prepare_battle_import, battlelib.BattleImportError,
               "Scripts start them with {\"do\": \"battle\", \"battle\": ...}.", placed="battle")
ROOMS = Kind(placelib, "Rooms", "room", "rooms", None, None, placelib.list_rooms,
             lambda e: f"rooms/{e.id}.tmj  -  " + (f"{e.things} placed" if e.things else "nothing placed yet")
             + ("; the start room" if e.start else ""),
             None, None, None, "Draw a room's floor and walls in Tiled; place everything else here.", placed="room")
ITEMS = Kind(itemlib, "Items", "item", "items", ("A simple item", "A consumable that heals 10 HP, worth 10"),
             itemlib.new_item, itemlib.list_items, itemlib.summary, None, None, None,
             "Shops, chests, enemies and scripts there use them.")
SHOPS = Kind(shoplib, "Shops", "shop", "shops", ("A simple shop", "Sells the world's first items, buys anything"),
             shoplib.new_shop, shoplib.list_shops, shoplib.summary,
             shoplib.export_shop, shoplib.prepare_shop_import, shoplib.ShopImportError,   # (17b)
             "Shopkeepers placed in rooms (Create > Rooms) and scripts open them.", placed="shop")


class CreateHub:
    def __init__(self, panel, center, font, small, on_patterns, on_enemies, on_battles, on_close, on_rooms=None,
                 on_items=None, on_shops=None, on_import=None):
        self.on_close = on_close
        self.menu = Menu(panel, center, size=(640, None), spacing=8)
        self.menu.add(Label("Create", font))
        self.menu.add(Label("Make things for your worlds", small, color=GREY))
        self.patterns_button = Button("Patterns", font, (0, 0), on_patterns)
        self.enemies_button = Button("Enemies", font, (0, 0), on_enemies)
        self.battles_button = Button("Battles", font, (0, 0), on_battles)
        self.rooms_button = Button("Rooms", font, (0, 0), on_rooms or (lambda: None))   # (16c)
        self.items_button = Button("Items", font, (0, 0), on_items or (lambda: None))   # (16d)
        self.shops_button = Button("Shops", font, (0, 0), on_shops or (lambda: None))
        self.menu.add(self.patterns_button, space_before=6)
        self.menu.add(self.enemies_button)
        self.menu.add(self.battles_button)
        self.menu.add(self.rooms_button)
        self.menu.add(self.items_button)
        self.menu.add(self.shops_button)
        self.coming = []
        for name, step in COMING:
            button = Button(name, font, (0, 0), lambda: None)
            button.enabled = False
            self.coming.append(button)
            self.menu.add(Row([button, Label(f"Coming in {step}", small, color=GREY)], spacing=24))
        self.import_button = Button("Import", font, (0, 0), on_import or (lambda: None))   # (17b: anything)
        self.menu.add(Label("Import takes anything made in Linked Reality", small, color=GREY), space_before=10)
        self.menu.add(Row([self.import_button, Button("Back", font, (0, 0), self.back)], spacing=60))

    @property
    def visible(self):
        return self.menu.visible

    def open(self):
        self.menu.open()

    def back(self):
        self.menu.close()
        self.on_close()


class ListScreen:
    """A world's enemies or battles (kind), with New, Edit, Duplicate, Rename, Delete, Export and Import."""

    def __init__(self, panel, center, font, small, kind, on_edit, on_close):
        self.kind = kind
        lib = kind.lib
        self.font, self.small = font, small
        self.on_edit, self.on_close = on_edit, on_close
        self.places = []
        self.place = None
        self.entries = []
        self.selected = None
        self.pending = None

        self.menu = Menu(panel, center, size=(1000, None), spacing=10)
        self.show = Cycle("Show", small, ["none"], "none", on_change=lambda key: self._show(key))
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.list = ListBox(font, small, WIDTH, rows=4, on_select=self._pick,
                            empty_text=f"No {kind.plural} here yet. New makes one.")
        self.new_button = Button("New", font, (0, 0), self.new)
        self.edit_button = Button("Edit", font, (0, 0), self.edit)
        self.duplicate_button = Button("Duplicate", font, (0, 0), self.duplicate)
        self.rename_button = Button("Rename", font, (0, 0), self.rename)
        self.delete_button = Button("Delete", font, (0, 0), self.delete)
        self.export_button = Button("Export", font, (0, 0), self.export)
        self.import_button = Button("Import", font, (0, 0), self.import_with_dialog)
        self.folder_button = Button("Folder", font, (0, 0), self.open_folder)
        self.menu.add(Label(kind.title, font))
        self.menu.add(self.show)
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.menu.add(Row([self.new_button, self.edit_button, self.duplicate_button, self.rename_button,
                           self.delete_button], spacing=34), space_before=4)
        self.menu.add(Row([self.export_button, self.import_button, self.folder_button,
                           Button("Back", font, (0, 0), self.back)], spacing=34))

        # New: what to start from
        self.start_menu = Menu(panel, center, size=(1000, None), spacing=10)
        self.start_list = ListBox(font, small, WIDTH, rows=5, on_select=lambda i: None)
        self.start_menu.add(Label("Start from", font))
        self.start_menu.add(Label(f"Change a copy of a{'n' if kind.noun[0] in 'aeiou' else ''} {kind.noun}, or start "
                                  "with a new one", small, color=GREY))
        self.start_menu.add(self.start_list)
        self.start_menu.add(Row([Button("Start", font, (0, 0), self._start_new),
                                 Button("Back", font, (0, 0), self._back_to_list)], spacing=60))
        self.start_choices = []

        # Rename
        self.name_menu = Menu(panel, center, size=(860, None), spacing=12)
        self.name_title = Label("Rename", font)
        self.name_field = TextField(font, 640, lib.MAX_NAME, placeholder="Its name", on_enter=self._rename_done)
        self.name_note = TextBlock(small, 760, lines=4, align="center")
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
        self.prompt_choices = []
        self.prompt_back = None
        self.last_question = ""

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
        self.places = self.kind.lib.places()
        keys = [p.key for p in self.places]
        names = {p.key: p.name + (" (read-only)" if p.read_only else "") for p in self.places}
        key = place_key or (self.place.key if self.place is not None else None)
        if key not in keys:
            key = keys[0] if keys else None
        if key is None:
            self.place = None
            self.show.set_options(["none"], "none", {"none": "No worlds"})
        else:
            self.show.set_options(keys, key, names)
            self.place = self.places[keys.index(key)]
        self._refresh(select, note)
        self._open(self.menu)

    def _open(self, menu):
        self.close()
        menu.open()

    def _show(self, key):
        self.place = next((p for p in self.places if p.key == key), None)
        self.selected = None
        self._refresh()

    def _refresh(self, select=None, note=None):
        self.entries = self.kind.list(self.place) if self.place is not None else []
        items = []
        for entry in self.entries:
            if not entry.usable:
                items.append((entry.name, entry.problem or "Can't be used", ERROR))
            else:
                sub = self.kind.sub(entry)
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
        if place is None:
            return f"There are no worlds to make {self.kind.plural} for. Import one in Worlds first."
        if place.read_only:
            return (f"A built-in world: its {self.kind.plural} can't be changed. Duplicate copies one into a world "
                    "of yours, with what it needs.")
        return f"{self.kind.title} in {place.name} (its {self.kind.plural}/ folder). {self.kind.folder_note}"

    def _enable(self):
        entry = self.entry
        writable = self.place is not None and not self.place.read_only
        self.new_button.enabled = self.import_button.enabled = writable
        self.edit_button.enabled = writable and entry is not None and entry.data is not None
        self.rename_button.enabled = writable and entry is not None and entry.data is not None
        self.delete_button.enabled = writable and entry is not None
        self.duplicate_button.enabled = self.export_button.enabled = entry is not None and entry.data is not None
        self.folder_button.enabled = self.place is not None

    def _pick(self, index):
        self.selected = index
        self._enable()

    @property
    def entry(self):
        if self.selected is None or self.selected >= len(self.entries):
            return None
        return self.entries[self.selected]

    def _back_to_list(self):
        if self.name_field.has_focus:
            self.name_field.blur()
        self._open(self.menu)

    def back(self):
        """Escape or Back: one step back, or out to the hub."""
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
        self.prompt_text.max_lines = lines
        self.prompt_text.rect.height = lines * self.font.get_height()
        self.prompt_text.set_text(question)
        self.last_question = question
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
        draft = self.kind.lib.load_draft(self.place, None)
        if draft is not None:
            data, when = draft
            name = data.get("name") or f"a new {self.kind.noun}"
            self.ask(f"There's an unsaved new {self.kind.noun}, {name}, from {_when(when)}. Open it?", [
                ("Open it", lambda: self._edit(None, data)),
                ("Start new", lambda: (self.kind.lib.drop_draft(self.place, None), self._choose_start())),
                ("Cancel", None)], back=self.menu)
            return
        self._choose_start()

    def _choose_start(self):
        choices = [self.kind.simple + (None,)]
        for entry in self.kind.list(self.place):
            if entry.data is not None:
                choices.append((entry.name, f"A copy of {entry.id}.json", entry))
        self.start_choices = choices
        self.start_list.set_items([(title, sub, WHITE) for title, sub, _d in choices], 0)
        self._open(self.start_menu)

    def _start_new(self):
        index = self.start_list.selected
        if index is None:
            return
        title, _sub, entry = self.start_choices[index]
        if entry is None:
            data = self.kind.new(self.place)
        else:
            data = self.kind.lib.clean(entry.data)
            data["name"] = self.kind.lib.free_name(f"{title} copy", self.place)
        self._edit(None, data)

    # --- Edit ---

    def edit(self):
        entry = self.entry
        if entry is None or entry.data is None:
            return
        draft = self.kind.lib.load_draft(self.place, entry.id)
        if draft is not None:
            data, when = draft
            self.ask(f"{entry.name} has unsaved changes from {_when(when)}. Open them?", [
                ("Open them", lambda: self._edit(entry.id, data, saved=entry.data)),
                ("Open the saved one", lambda: (self.kind.lib.drop_draft(self.place, entry.id), self._edit(entry.id, entry.data))),
                ("Cancel", None)], back=self.menu)
            return
        self._edit(entry.id, entry.data)

    def _edit(self, enemy_id, data, saved=None):
        self.close()
        self.on_edit(self.place, enemy_id, data, saved)

    # --- Duplicate, rename, delete ---

    def duplicate(self):
        entry = self.entry
        if entry is None:
            return
        try:
            place, enemy_id, note = self.kind.lib.duplicate(self.place, entry)
        except (OSError, ValueError) as err:
            self.note.set_text(f"Couldn't copy it: {err}", ERROR)
            return
        self.open(select=enemy_id, place_key=place.key, note=((note or "Copied.") , OK))

    def rename(self):
        entry = self.entry
        if entry is None:
            return
        self.name_title.set_text(f"Rename {entry.name}")
        self.name_field.set_text(entry.name)
        users = self.kind.lib.users(self.place, entry.id)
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
            enemy_id = self.kind.lib.rename(self.place, entry, name)
        except ValueError as err:
            self.name_note.set_text(str(err), ERROR)
            return
        except OSError as err:
            self.name_note.set_text(f"Couldn't rename it: {err}", ERROR)
            return
        self.name_field.blur()
        users = self.kind.lib.users(self.place, entry.id)
        note = f"Renamed to {name}." + (" " + " ".join(users) + " Those files still use its old name."
                                        if users else "")
        self._refresh(select=enemy_id, note=(note, WARN if users else OK))
        self._open(self.menu)
        placed = placelib.placed_users(self.place.world_root, self.kind.placed, entry.id) if self.kind.placed else []
        if placed and enemy_id != entry.id:   # (16c) placed things are the editor's own: offer to change them
            def change():
                try:
                    count = placelib.rename_refs(self.place, self.kind.placed, entry.id, enemy_id)
                except OSError as err:
                    self._refresh(select=enemy_id, note=(f"Couldn't change them: {err}", ERROR))
                    return
                rest = [u for u in self.kind.lib.users(self.place, entry.id) if "placed/" not in u]
                self._refresh(select=enemy_id, note=(f"Renamed to {name}; {count} placed thing{'s' if count != 1 else ''} "
                                                     "changed too." + (" " + " ".join(rest) + " Those files still use "
                                                                       "its old name." if rest else ""),
                                                     WARN if rest else OK))
            self.ask(f"Renamed to {name}. " + " ".join(placed) + " Change those placed things to the new name too?",
                     [("Change them", change), ("Leave them", None)], back=self.menu)

    def delete(self):
        entry = self.entry
        if entry is None:
            return
        users = self.kind.lib.users(self.place, entry.id)
        question = f"Delete {entry.name}?" + ("" if not users else " " + " ".join(users)) + " This can't be undone."

        def go():
            try:
                self.kind.lib.delete(self.place, entry)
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
            path = self.kind.export(self.place, entry)
        except OSError as err:
            self.note.set_text(f"Couldn't export it: {err}", ERROR)
            return
        desktop.open_folder(path.parent)
        music = " (its music isn't included)" if (entry.data or {}).get("music") else ""
        what = "its items and what it needs" if self.kind is SHOPS else "what it needs"   # (17b)
        self.note.set_text(f"Exported to {path.name} (in UserData/exports), with {what}{music}. "
                           "Send that file to share it.", OK)

    def open_folder(self):
        if self.place is None:
            return
        self.place.folder.mkdir(parents=True, exist_ok=True)
        desktop.open_folder(self.place.folder)

    def import_with_dialog(self):
        if not desktop.dialogs_available():
            self.note.set_text(f"Drag a{'n' if self.kind.noun[0] in 'aeiou' else ''} {self.kind.noun}'s .zip "
                               "(or .json) onto this window to import it.", GREY)
            return
        was_fullscreen = pygame.display.is_fullscreen()
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
        try:
            path = desktop.pick_file(f"Choose a{'n' if self.kind.noun[0] in 'aeiou' else ''} {self.kind.noun} "
                                     "(.zip, or .json)", [(self.kind.title, "*.zip *.json"), ("All files", "*.*")])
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
        if self.place is None or self.place.read_only:
            self.note.set_text("Pick one of your worlds in Show first: built-in worlds can't be changed.", ERROR)
            return
        try:
            pending = self.kind.prepare(path, self.place)
        except self.kind.import_error as err:
            print(f"[{self.kind.plural}] Import of {path} refused: {err}")
            self.note.set_text(f"Import failed: {err}", ERROR)
            return
        if pending.existing is None:
            self._finish_import(pending, keep_both=False)
            return
        self.pending = pending
        self.ask(f"{self.place.name} already has {pending.existing.name}. Replace it with the imported one, "
                 "or keep both?", [
                     ("Replace", lambda: self._finish_import(pending, keep_both=False)),
                     ("Keep both", lambda: self._finish_import(pending, keep_both=True)),
                     ("Cancel", lambda: self._refresh(note=("Import cancelled.", GREY)))], back=self.menu)

    def _finish_import(self, pending, keep_both):
        self.pending = None
        try:
            enemy_id = pending.commit(keep_both=keep_both)
        except OSError as err:
            self._refresh(note=(f"Import failed: {err}", ERROR))
            return
        notes = " ".join(pending.notes)
        self._refresh(select=enemy_id, note=(f"Imported {pending.name}." + (f" {notes}" if notes else ""),
                                             OK if not notes else WARN))


class EnemyScreen(ListScreen):
    def __init__(self, panel, center, font, small, on_edit, on_close):
        super().__init__(panel, center, font, small, ENEMIES, on_edit, on_close)


class BattleList(ListScreen):
    def __init__(self, panel, center, font, small, on_edit, on_close):
        super().__init__(panel, center, font, small, BATTLES, on_edit, on_close)


class RoomList(ListScreen):
    """Create > Rooms (16c): Edit, Duplicate, Rename and Delete; no New, Export or Import.
    (16c.5) "From your server" copies what's placed live in a room on your own server
    (hosted from the game) into the world; hosting() says whether you're hosting now."""

    def __init__(self, panel, center, font, small, on_edit, on_close):
        super().__init__(panel, center, font, small, ROOMS, on_edit, on_close)
        self.list.empty_text = "This world has no rooms (rooms/*.tmj)."
        self.hosting = lambda: False
        self.from_server_button = Button("From your server", small, (0, 0), self.from_server)
        self.menu.items = [item for item in self.menu.items if not isinstance(item[0], Row)]
        self.menu.add(Row([self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                          spacing=34), space_before=4)
        self.menu.add(Row([self.folder_button, self.from_server_button, Button("Back", font, (0, 0), self.back)],
                          spacing=34))

    def _place_note(self):
        place = self.place
        if place is not None and place.read_only:
            return "A built-in world: its rooms can only be looked at. Import the world into Worlds to change them."
        return super()._place_note()

    def _enable(self):
        super()._enable()
        writable = self.place is not None and not self.place.read_only
        entry = self.entry
        self.edit_button.enabled = entry is not None   # (a built-in world's rooms open to look at)
        self.duplicate_button.enabled = writable and entry is not None
        self.from_server_button.enabled = writable and entry is not None and self._live_file() is not None

    def _live_file(self):
        """(16c.5) The selected room's live things on your server, if there are any."""
        entry = self.entry
        if entry is None or self.place is None:
            return None
        path = placelib.server_live_path(self.place.world_root, entry.id)
        return path if path is not None and path.is_file() else None

    def from_server(self):
        """(16c.5) Copy what's placed live in this room on your server into the world."""
        entry, path = self.entry, self._live_file()
        if entry is None or path is None:
            return
        if self.hosting():
            self._refresh(select=entry.id, note=("Stop hosting first: your server is using these things now.", ERROR))
            return
        try:
            live = placelib.wf.read_json(path)
        except (OSError, ValueError) as err:
            self._refresh(select=entry.id, note=(f"Couldn't read them: {err}", ERROR))
            return
        layer = placelib.check_layer(live)[0]
        count = len(layer["things"])

        def copy_in():
            try:
                copied = placelib.merge_live(self.place, entry.id, layer)
            except OSError as err:
                self._refresh(select=entry.id, note=(f"Couldn't copy them: {err}", ERROR))
                return
            self._refresh(select=entry.id, note=(f"Copied {copied} thing{'s' if copied != 1 else ''} into the "
                                                 f"world's placed/{entry.id}.json.", OK))

            def clear():
                try:
                    path.unlink()
                except OSError as err:
                    self._refresh(select=entry.id, note=(f"Couldn't remove them from the server: {err}", ERROR))
                    return
                self._refresh(select=entry.id, note=("Copied into the world and removed from your server.", OK))
            self.ask("Remove them from your server now that the world has them? (Otherwise they show twice "
                     "when you host it.)", [("Remove them", clear), ("Keep them", None)], back=self.menu)
        self.ask(f"Copy the {count} thing{'s' if count != 1 else ''} placed live in {entry.id} on your server "
                 f"(and its changes to the world's own things) into {self.place.name}? It changes the world's "
                 "fingerprint, so friends need your updated copy.",
                 [("Copy them", copy_in), ("Cancel", None)], back=self.menu)

    def edit(self):
        entry = self.entry
        if entry is not None and self.place is not None and self.place.read_only:
            self._edit(entry.id, entry.data)
            return
        super().edit()

    def drop(self, path):
        self.note.set_text("Rooms can't be imported here: put a Tiled map (.tmj) in the world's rooms/ folder "
                           "(Folder opens it).", GREY)

    def delete(self):
        entry = self.entry
        if entry is not None and entry.start:
            self._refresh(note=(f"{entry.id} is the world's start room, so it can't be deleted.", ERROR))
            return
        super().delete()


class ItemList(ListScreen):
    """Create > Items (16d): a world's items.json, one item at a time. No Export or Import;
    Rename only changes the name players see (the id stays, so nothing else needs changing)."""

    def __init__(self, panel, center, font, small, on_edit, on_close):
        super().__init__(panel, center, font, small, ITEMS, on_edit, on_close)
        self.list.empty_text = "No items here yet. New makes one."
        self.menu.items = [item for item in self.menu.items if not isinstance(item[0], Row)]
        self.menu.add(Row([self.new_button, self.edit_button, self.duplicate_button, self.rename_button,
                           self.delete_button], spacing=34), space_before=4)
        self.menu.add(Row([self.folder_button, Button("Back", self.font, (0, 0), self.back)], spacing=34))

    def _place_note(self):
        place = self.place
        if place is None:
            return "There are no worlds to make items for. Import one in Worlds first."
        if place.read_only:
            return ("A built-in world: its items can only be looked at (Edit). Duplicate copies one into a world of "
                    "yours.")
        return f"Items in {place.name} (its items.json). {self.kind.folder_note}"

    def _enable(self):
        super()._enable()
        entry = self.entry
        self.edit_button.enabled = entry is not None and entry.data is not None   # (a built-in world's: to look at)

    def edit(self):
        entry = self.entry
        if entry is not None and self.place is not None and self.place.read_only and entry.data is not None:
            self._edit(entry.id, entry.data)
            return
        super().edit()

    def rename(self):
        entry = self.entry
        if entry is None:
            return
        self.name_title.set_text(f"Rename {entry.name}")
        self.name_field.set_text(entry.name)
        self.name_note.set_lines([(f"Only the name players see changes. Its id, {entry.id}, stays, so the shops, "
                                   "chests, scripts and saved bags that have it still do.", GREY)])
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
            item_id = self.kind.lib.rename(self.place, entry, name)
        except ValueError as err:
            self.name_note.set_text(str(err), ERROR)
            return
        except OSError as err:
            self.name_note.set_text(f"Couldn't rename it: {err}", ERROR)
            return
        self.name_field.blur()
        self._refresh(select=item_id, note=(f"Renamed to {name}.", OK))
        self._open(self.menu)

    def open_folder(self):
        """The world's own folder, where items.json is (the place's folder isn't used)."""
        if self.place is not None and self.place.world_root.is_dir():
            desktop.open_folder(self.place.world_root)

    def drop(self, path):
        self.note.set_text("Items are made here with New (or by hand in the world's items.json).", GREY)


class ShopList(ListScreen):
    """Create > Shops (16d): a world's shops/ folder. (17b) Export makes a .zip with the
    items it sells and buys; Import brings one in (shoplib.py)."""

    def __init__(self, panel, center, font, small, on_edit, on_close):
        super().__init__(panel, center, font, small, SHOPS, on_edit, on_close)

    def _enable(self):
        super()._enable()
        entry = self.entry
        self.edit_button.enabled = entry is not None and entry.data is not None   # (a built-in world's: to look at)

    def edit(self):
        entry = self.entry
        if entry is not None and self.place is not None and self.place.read_only and entry.data is not None:
            self._edit(entry.id, entry.data)
            return
        super().edit()


def _when(stamp):
    return time.strftime("%d %b, %H:%M", time.localtime(stamp))
