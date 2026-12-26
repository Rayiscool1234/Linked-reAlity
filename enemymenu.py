"""The Create hub, and the lists of a world's enemies (step 16a), battles (step 16b),
rooms (step 16c), items and shops (step 16d), and (18a) the maps.

    hub = CreateHub(panel, center, font, small, on_patterns=..., on_enemies=..., on_battles=..., on_close=...,
                    on_rooms=..., on_items=..., on_shops=...)
    hub.open();  hub.menu             (the game's list of menus gets it)

"* Create" on the title screen opens the hub: Patterns (the pattern list, patternmenu.py),
Enemies, Battles, Rooms, Items and Shops (below). Items (ItemList) live in one file,
items.json: Rename only changes the name players see (16d).

(18a) Create > Maps (MapList) lists the maps: a map is a world (yours, or a built-in one to
look at), "Sandbox (4 rooms)". Open shows its rooms (RoomList, for that map only), with New
room (a name and a size, empty or from a template: a copy of any room), Export (a room as a
template .zip) and Import (one, as a new room). The room editor's Tiles tab paints them.

    screen = EnemyScreen(panel, center, font, small, on_edit=..., on_close=...)   # or BattleList
    screen.open();  screen.menus;  screen.back()  (Escape, in any of them)
    screen.drop(path)                 a .json or .zip dragged onto the window while it's open
    screen.ask(question, [(label, action), ...])   a question (its editor asks with it too)

Each is a ListScreen over a Kind: what it lists, and the library that does the work
(enemylib.py, battlelib.py, placelib.py). Rooms (RoomList) had no New, Export or Import
before 18a: a room started as a Tiled map, and Duplicate copies one in the same world (16c). Renaming
an enemy, battle or room offers to change the placed things that use it too (16c). on_edit(place, id, data, saved) opens the editor (id None: a new
one; saved: what's saved, when `data` is a draft). on_close() goes back to the hub.

"Show" picks the world: yours (UserData/worlds) can be changed; the built-in ones can be
looked at, exported and duplicated into one of yours (with what they need). New starts from
a simple one or a copy of one in the same world, and nothing is written until the editor
saves it.
"""
import time
from typing import Any

import pygame

import battlelib
import desktop
import enemylib
import itemlib
import maplib
import placelib
import shoplib
from ui import GREY, WHITE, Button, Cycle, Label, Lines, ListBox, Menu, Row, Tabs, TextBlock, TextField, list_tabs, start_tab, wrap_text

ERROR = (255, 110, 110)
OK = (130, 230, 130)
WARN = (255, 200, 120)
WIDTH = 900
COMING: tuple = ()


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
             None, None, None, "Paint a room on its Tiles tab (or in Tiled); place everything else in it here.",
             placed="room")
ITEMS = Kind(itemlib, "Items", "item", "items", ("A simple item", "A consumable that heals 10 HP, worth 10"),
             itemlib.new_item, itemlib.list_items, itemlib.summary, None, None, None,
             "Shops, chests, enemies and scripts there use them.")
SHOPS = Kind(shoplib, "Shops", "shop", "shops", ("A simple shop", "Sells the world's first items, buys anything"),
             shoplib.new_shop, shoplib.list_shops, shoplib.summary,
             shoplib.export_shop, shoplib.prepare_shop_import, shoplib.ShopImportError,   # (17b)
             "Shopkeepers placed in rooms (Create > Rooms) and scripts open them.", placed="shop")


class CreateHub:
    """* Create: what you make, in three categories (19.5): for your worlds, for your characters, and the library."""

    def __init__(self, panel, center, font, small, on_patterns, on_enemies, on_battles, on_close, on_rooms=None,
                 on_items=None, on_shops=None, on_import=None, on_looks=None, on_voices=None, on_portraits=None,
                 on_library=None, on_transitions=None, on_souls=None, on_parts=None, on_companions=None):
        self.on_close = on_close

        def nothing():
            return None
        self.menu = Menu(panel, center, size=(920, None), spacing=10)
        self.menu.add(Label("Create", font))
        self.menu.add(Label("Make things, keep them, share them", small, color=GREY))
        self.maps_button = self.rooms_button = Button("Maps", font, (0, 0), on_rooms or nothing)   # (16c; 18a: the maps)
        self.enemies_button = Button("Enemies", font, (0, 0), on_enemies)
        self.battles_button = Button("Battles", font, (0, 0), on_battles)
        self.transitions_button = Button("Transitions", font, (0, 0), on_transitions or nothing)   # (19c)
        self.patterns_button = Button("Patterns", font, (0, 0), on_patterns)
        self.items_button = Button("Items", font, (0, 0), on_items or nothing)   # (16d)
        self.shops_button = Button("Shops", font, (0, 0), on_shops or nothing)
        self.looks_button = Button("Looks", font, (0, 0), on_looks or nothing)   # (18c)
        self.voices_button = Button("Voices", font, (0, 0), on_voices or nothing)
        self.portraits_button = Button("Portraits", font, (0, 0), on_portraits or nothing)
        self.souls_button = Button("SOULs", font, (0, 0), on_souls or nothing)   # (19f.2)
        self.parts_button = Button("Vessel parts", font, (0, 0), on_parts or nothing)   # (19g.2)
        self.companions_button = Button("Companions", font, (0, 0), on_companions or nothing)   # (20c)
        self.library_button = Button("Library", font, (0, 0), on_library or nothing)
        self.import_button = Button("Import", font, (0, 0), on_import or nothing)   # (17b: anything)
        self.tabs = Tabs(small, 820, [   # (19.5: three categories, instead of one long column)
            ("Worlds", None, Lines([
                (self.maps_button, "Rooms, and everything in them"),
                (self.enemies_button, "Who players fight, and what they say"),
                (self.battles_button, "Which enemies fight together"),
                (self.patterns_button, "The bullets they fire"),
                (self.items_button, "What players carry, wear and use"),
                (self.shops_button, "Who sells what, for how much"),
                (self.transitions_button, "What plays between rooms, and into battles")], small, 720)),
            ("Characters", None, Lines([
                (self.looks_button, "How they look, and every way they move"),
                (self.parts_button, "Hair, clothes and races for looks"),
                (self.voices_button, "The sound of their words"),
                (self.portraits_button, "Faces beside what they say"),
                (self.souls_button, "Colours, and abilities to build"),
                (self.companions_button, "Who comes along, in a world's story or anywhere")], small, 720)),
            ("Library", None, Lines([
                (self.library_button, "What players share with each other"),
                (self.import_button, "Anything made in Linked Reality, from a file")], small, 720, spacing=10))])
        self.menu.add(self.tabs)
        self.coming = []
        name: Any
        for name, step in COMING:
            button = Button(name, font, (0, 0), lambda: None)
            button.enabled = False
            self.coming.append(button)
            self.menu.add(Row([button, Label(f"Coming in {step}", small, color=GREY)], spacing=24))
        self.menu.add(Button("Back", font, (0, 0), self.back))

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
        self.empty_text = ""      # (19.5) what an empty list says, in a world that can be changed
        self.selected = None
        self.pending = None

        self.menu = Menu(panel, center, size=(1000, None), padding=(40, 20), spacing=8)
        self.show = Cycle("Show", small, ["none"], "none", on_change=lambda key: self._show(key))
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.list = ListBox(font, small, WIDTH, rows=4, on_select=self._pick,
                            empty_text=f"No {kind.plural} here yet. New > Make one starts one.")
        self.new_button = Button("Make one", font, (0, 0), self.new)
        self.edit_button = Button("Edit", font, (0, 0), self.edit)
        self.duplicate_button = Button("Duplicate", font, (0, 0), self.duplicate)
        self.rename_button = Button("Rename", font, (0, 0), self.rename)
        self.delete_button = Button("Delete", font, (0, 0), self.delete)
        self.export_button = Button("Export", font, (0, 0), self.export)
        self.import_button = Button("Import", font, (0, 0), self.import_with_dialog)
        self.folder_button = Button("Folder", font, (0, 0), self.open_folder)
        self.menu.add(Label(kind.title, font, padding=4))
        self.menu.add(self.show)
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.list.button = self.edit_button
        self.tabs = self._tabs()   # (19.5)
        self.menu.add(self.tabs)
        self.menu.add(Button("Back", font, (0, 0), self.back))

        # New: what to start from
        self.start_menu = Menu(panel, center, size=(1000, None), spacing=10)
        self.start_list = ListBox(font, small, WIDTH, rows=5, on_select=lambda i: None)
        self.start_menu.add(Label("Start from", font))
        self.start_menu.add(Label(f"Change a copy of a{'n' if kind.noun[0] in 'aeiou' else ''} {kind.noun}, or start "
                                  "with a new one", small, color=GREY))
        self.start_menu.add(self.start_list)
        self.start_list.button = Button("Start", font, (0, 0), self._start_new)
        self.start_menu.add(Row([self.start_list.button,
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
        self.prompt.cursor.start_last = True   # (19.5: on the one that does nothing)
        self.prompt_choices = []
        self.prompt_back: Any = None
        self.last_question = ""

    def _tabs(self):
        """(19.5) The buttons, in the categories every list has."""
        return list_tabs(self.small, self.kind.noun, [self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                         [self.new_button, self.import_button], [self.export_button], [self.folder_button])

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
        start_tab(self.tabs, bool(self.entries))   # (19.5)
        self._open(self.menu)

    def _open(self, menu):
        self.close()
        menu.open()

    def _show(self, key):
        self.place = next((p for p in self.places if p.key == key), None)
        self.selected = None
        self._refresh()
        start_tab(self.tabs, bool(self.entries))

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
        self.empty_text = self.empty_text or self.list.empty_text
        read_only = self.place is not None and self.place.read_only
        self.list.empty_text = f"No {self.kind.plural} in this world." if read_only else self.empty_text   # (19.5)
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
    def entry(self) -> Any:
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

            def start_new():
                self.kind.lib.drop_draft(self.place, None)
                self._choose_start()
            self.ask(f"There's an unsaved new {self.kind.noun}, {name}, from {_when(when)}. Open it?", [
                ("Open it", lambda: self._edit(None, data)),
                ("Start new", start_new),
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

            def saved_one():
                self.kind.lib.drop_draft(self.place, entry.id)
                self._edit(entry.id, entry.data)
            self.ask(f"{entry.name} has unsaved changes from {_when(when)}. Open them?", [
                ("Open them", lambda: self._edit(entry.id, data, saved=entry.data)),
                ("Open the saved one", saved_one),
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
        self.open(select=enemy_id, place_key=place.key, note=((note or "Copied."), OK))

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
                except OSError as why:
                    self._refresh(select=enemy_id, note=(f"Couldn't change them: {why}", ERROR))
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


class MapList:
    """(18a) Create > Maps: the maps (worlds) to make rooms in: yours, then the built-in ones
    (to look at, and to start rooms from). Open shows a map's rooms."""

    def __init__(self, panel, center, font, small, on_open, on_close):
        self.font, self.small = font, small
        self.on_open, self.on_close = on_open, on_close
        self.places = []
        self.menu = Menu(panel, center, size=(1000, None), spacing=10)
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.list = ListBox(font, small, WIDTH, rows=5, on_select=lambda i: None,
                            empty_text="No worlds yet. Import or duplicate one in Worlds.")
        self.open_button = Button("Open", font, (0, 0), self.open_map)
        self.folder_button = Button("Folder", font, (0, 0), self.open_folder)
        self.menu.add(Label("Maps", font))
        self.menu.add(Label("A map is a world: open one to make its rooms and paint them", small, color=GREY))
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.list.button = self.open_button
        self.menu.add(Row([self.open_button, self.folder_button, Button("Back", font, (0, 0), self.back)], spacing=60),
                      space_before=4)

    @property
    def menus(self):
        return [self.menu]

    @property
    def visible(self):
        return self.menu.visible

    def open(self, select=None, note=None):
        self.places = placelib.places()
        rows = []
        for place in self.places:
            count = maplib.room_count(place)
            title = f"{place.name} ({count} room{'s' if count != 1 else ''})"
            sub = ("Built-in: its rooms can be looked at, and copied to start new ones" if place.read_only
                   else f"Yours (UserData/worlds/{place.world_root.name})")
            rows.append((title, sub, WHITE))
        index = next((i for i, p in enumerate(self.places) if p.key == select), 0 if rows else None)
        self.list.set_items(rows, index)
        if isinstance(note, str):
            note = (note, GREY)
        has_own = any(not p.read_only for p in self.places)
        self.note.set_text(*(note or ("Open a map to make its rooms." if has_own else
                                      "Built-in maps can only be looked at. Duplicate one in Worlds to make a map "
                                      "of your own.", GREY)))
        self.open_button.enabled = self.folder_button.enabled = bool(rows)
        self.menu.open()

    @property
    def place(self) -> Any:
        index = self.list.selected
        return self.places[index] if index is not None and index < len(self.places) else None

    def open_map(self):
        place = self.place
        if place is not None:
            self.menu.close()
            self.on_open(place)

    def open_folder(self):
        place = self.place
        if place is not None:
            desktop.open_folder(place.world_root)

    def close(self):
        self.menu.close()

    def back(self):
        self.menu.close()
        self.on_close()


class RoomList(ListScreen):
    """Create > Maps > a map's rooms (16c; 18a: one map's): New room, Edit, Duplicate,
    Rename, Delete, Export (a room template) and Import (one, as a new room).
    (16c.5) "From the server" copies what's placed live in a room on your own server
    (hosted from the game) into the world; hosting() says whether you're hosting now."""

    def __init__(self, panel, center, font, small, on_edit, on_close):
        self.from_server_button = Button("From the server", font, (0, 0), self.from_server)
        super().__init__(panel, center, font, small, ROOMS, on_edit, on_close)
        self.list.empty_text = "This map has no rooms yet. New > New room makes one."
        self.hosting: Any = lambda: False
        self.new_room = None    # (18a) the room just made: the editor opens on its Tiles tab
        self.new_button.set_text("New room")
        self.title = Label("Rooms", font, padding=4)
        self.menu.items = []
        self.menu.add(self.title)
        self.menu.add(self.note)
        self.menu.add(self.list)
        self.menu.add(self.tabs)
        self.menu.add(Button("Back", font, (0, 0), self.back))

        # (18a) New room: a name, a size, and what to start from
        self.make_menu = Menu(panel, center, size=(1000, None), spacing=8)
        self.make_title = Label("New room", font)
        self.make_name = TextField(font, 520, placelib.MAX_NAME, placeholder="Its name",
                                   on_enter=lambda: self.make_w.focus())
        self.make_w = TextField(font, 110, 3, placeholder=str(maplib.DEFAULT_SIZE[0]),
                                on_enter=lambda: self.make_h.focus())
        self.make_h = TextField(font, 110, 3, placeholder=str(maplib.DEFAULT_SIZE[1]), on_enter=self.make_room)
        self.make_start = ListBox(font, small, WIDTH, rows=3, on_select=lambda i: self._make_note())
        self.make_note = TextBlock(small, WIDTH, lines=2, align="center")
        self.make_menu.add(self.make_title)
        self.make_menu.add(self.make_name)
        self.make_menu.add(Row([Label("Size", small, color=GREY), self.make_w, Label("x", font), self.make_h,
                                Label(f"tiles (up to {maplib.MAX_SIDE})", small, color=GREY)], spacing=14))
        self.make_menu.add(Label("Start from", small, color=GREY), space_before=4)
        self.make_menu.add(self.make_start)
        self.make_menu.add(self.make_note)
        self.make_menu.add(Row([Button("Make it", font, (0, 0), self.make_room),
                                Button("Cancel", font, (0, 0), self._back_to_list)], spacing=60))
        self.templates = []

    def _tabs(self):
        return list_tabs(self.small, "room", [self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                         [self.new_button, self.import_button, self.from_server_button], [self.export_button], [self.folder_button],
                         words={"New": "Make a room, or bring one in: from a file, or from the hosted server"})

    @property
    def menus(self):
        return super().menus + [self.make_menu]

    def close(self):
        super().close()
        for field in (self.make_name, self.make_w, self.make_h):
            if field.has_focus:
                field.blur()

    def open(self, select=None, note=None, place_key=None):
        super().open(select=select, note=note, place_key=place_key)
        self._title()

    def _show(self, key):
        super()._show(key)
        self._title()

    def _title(self):
        self.title.set_text(f"Rooms in {self.place.name}" if self.place is not None else "Rooms")
        self.menu.layout()

    def _back_to_list(self):
        for field in (self.make_name, self.make_w, self.make_h):
            if field.has_focus:
                field.blur()
        super()._back_to_list()

    def back(self):
        if self.make_menu.visible:
            self._back_to_list()
            return
        super().back()

    def _place_note(self):
        place = self.place
        if place is not None and place.read_only:
            return ("A built-in map: its rooms can be looked at, and copied to start new rooms in your own maps "
                    "(New room there).")
        if place is None:
            return "There are no maps to make rooms in. Import or duplicate a world in Worlds first."
        return f"Rooms in {place.name} (its rooms/ folder). New > New room makes one; its Tiles tab paints it."

    def _enable(self):
        super()._enable()
        writable = self.place is not None and not self.place.read_only
        entry = self.entry
        self.edit_button.enabled = entry is not None   # (a built-in world's rooms open to look at)
        self.duplicate_button.enabled = writable and entry is not None
        self.export_button.enabled = entry is not None
        self.from_server_button.enabled = writable and entry is not None and self._live_file() is not None

    # --- (18a) New room ---

    def new(self):
        if self.place is None or self.place.read_only:
            self._refresh(note=("Built-in maps can't be changed. Duplicate the world in Worlds to make rooms in "
                                "a map of your own.", ERROR))
            return
        root = self.place.world_root
        name = "room" if not (root / "rooms" / "room.tmj").exists() else placelib.free_name("room", self.place)
        self.make_title.set_text(f"New room in {self.place.name}")
        self.make_name.set_text(name)
        self.make_w.set_text("")
        self.make_h.set_text("")
        self.templates = maplib.templates(placelib.places())
        first = maplib.first_tileset(root)
        rows = [("Empty", "Floor, Walls (solid), Props and Above" + (f", with the tileset {first[1].name or first[0]}"
                                                                     if first else "; add a tileset on its Tiles tab"),
                 WHITE)]
        for t in self.templates:
            same = maplib.same_world(t.root, root)
            rows.append((f"{t.place_name}: {t.room_id}", f"{t.width}x{t.height} tiles; " +
                         ("a copy, with what's placed in it" if same else
                          "its tiles, layers and walls (its tilesets are copied in)"), WHITE))
        self.make_start.set_items(rows, 0)
        self._make_note()
        self._open(self.make_menu)
        self.make_name.focus()

    def _make_note(self):
        index = self.make_start.selected
        text = ("The size is in tiles. It can be changed later by dragging an edge of the room."
                if not index else "A copy keeps its own size (drag an edge of the room later to change it).")
        self.make_note.set_text(text, GREY)

    def make_room(self):
        index = self.make_start.selected or 0
        sizes = []
        for field, default in ((self.make_w, maplib.DEFAULT_SIZE[0]), (self.make_h, maplib.DEFAULT_SIZE[1])):
            text = field.text.strip()
            if not text:
                sizes.append(default)
            elif text.isdigit():
                sizes.append(int(text))
            else:
                self.make_note.set_text(f"'{text}' isn't a number of tiles.", ERROR)
                return
        template = self.templates[index - 1] if index else None
        try:
            room_id = maplib.make_room(self.place, self.make_name.text, tuple(sizes), template)
        except (maplib.MapError, OSError) as err:
            self.make_note.set_text(str(err), ERROR)
            return
        for field in (self.make_name, self.make_w, self.make_h):
            if field.has_focus:
                field.blur()
        self._refresh(select=room_id, note=(f"Made the room {room_id}.", OK))
        self.new_room = room_id
        self._edit(room_id, placelib.load_layer(self.place.world_root, room_id)[0])

    # --- (18a) Export and import: room templates ---

    def export(self):
        entry = self.entry
        if entry is None:
            return
        try:
            path = maplib.export_room(self.place, entry.id)
        except (maplib.MapError, OSError) as err:
            self.note.set_text(f"Couldn't export it: {err}", ERROR)
            return
        desktop.open_folder(path.parent)
        self.note.set_text(f"Exported {entry.id} as a room template: {path.name} (in UserData/exports), with its "
                           "tilesets. Its tiles, layers and walls go; what's placed in it doesn't.", OK)

    def import_from(self, path):
        if self.place is None or self.place.read_only:
            self.note.set_text("Pick one of your maps first: built-in maps can't be changed.", ERROR)
            return
        try:
            room_id, note = maplib.import_room(self.place, path)
        except (maplib.MapError, OSError) as err:
            print(f"[rooms] Import of {path} refused: {err}")
            self.note.set_text(f"Import failed: {err}", ERROR)
            return
        self._refresh(select=room_id, note=(f"Imported the room template as {room_id}." + (f" {note}" if note else ""),
                                            OK))

    def import_with_dialog(self):
        if not desktop.dialogs_available():
            self.note.set_text("Drag a room template's .zip onto this window to import it.", GREY)
            return
        was_fullscreen = pygame.display.is_fullscreen()
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
        try:
            path = desktop.pick_file("Choose a room template (.zip)", [("Room templates", "*.zip"),
                                                                       ("All files", "*.*")])
        finally:
            if was_fullscreen:
                pygame.display.toggle_fullscreen()
        if path is not None:
            self.import_from(path)

    def edit(self):   # (18a: unsaved tiles count too)
        entry = self.entry
        if entry is None:
            return
        if self.place is not None and self.place.read_only:
            self._edit(entry.id, entry.data)
            return
        draft = placelib.load_draft(self.place, entry.id)
        tiles = maplib.load_draft(self.place, entry.id)
        if draft is None and tiles is None:
            self._edit(entry.id, entry.data)
            return
        when = max(d[1] for d in (draft, tiles) if d is not None)
        data = draft[0] if draft is not None else entry.data

        def saved_one():
            placelib.drop_draft(self.place, entry.id)
            maplib.drop_draft(self.place, entry.id)
            self._edit(entry.id, entry.data)
        self.ask(f"{entry.name} has unsaved changes from {_when(when)}. Open them?", [
            ("Open them", lambda: self._edit(entry.id, data, saved=entry.data)),
            ("Open the saved one", saved_one), ("Cancel", None)], back=self.menu)

    def _live_file(self) -> Any:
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
            self._refresh(select=entry.id, note=("Stop hosting first: the server is using these things now.", ERROR))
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
            except OSError as why:
                self._refresh(select=entry.id, note=(f"Couldn't copy them: {why}", ERROR))
                return
            self._refresh(select=entry.id, note=(f"Copied {copied} thing{'s' if copied != 1 else ''} into the "
                                                 f"world's placed/{entry.id}.json.", OK))

            def clear():
                try:
                    path.unlink()
                except OSError as problem:
                    self._refresh(select=entry.id, note=(f"Couldn't remove them from the server: {problem}", ERROR))
                    return
                self._refresh(select=entry.id, note=("Copied into the world and removed from the server.", OK))
            self.ask("Remove them from the server now that the world has them? (Otherwise they show twice "
                     "when it's hosted.)", [("Remove them", clear), ("Keep them", None)], back=self.menu)
        self.ask(f"Copy the {count} thing{'s' if count != 1 else ''} placed live in {entry.id} on the hosted server "
                 f"(and its changes to the world's own things) into {self.place.name}? It changes the world's "
                 "fingerprint, so friends need the updated copy.",
                 [("Copy them", copy_in), ("Cancel", None)], back=self.menu)

    def drop(self, path):
        if self.prompt.visible or self.name_menu.visible or self.make_menu.visible:
            self.note.set_text("Finish what's open first, then drop it again.", GREY)
            return
        if str(path).lower().endswith(".tmj"):   # (a Tiled map on its own: it needs its tilesets)
            self.note.set_text("A Tiled map on its own can't come in (its tilesets would be missing): put it in the "
                               "map's rooms/ folder (Folder opens it), or import a room template's .zip.", GREY)
            return
        super().drop(path)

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
        self.list.empty_text = "No items here yet. New > Make one starts one."

    def _tabs(self):
        return list_tabs(self.small, "item", [self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                         [self.new_button], files=[self.folder_button], words={"New": "Make one, from nothing or from another"})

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
