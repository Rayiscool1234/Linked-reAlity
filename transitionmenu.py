"""(19c) Create > Transitions: a world's transitions, and which it uses when.

    screen = TransitionList(panel, center, font, small, on_edit=..., on_close=...)
    screen.open(); screen.menus; screen.back(); screen.drop(path); screen.ask(question, choices)
    screen.on_library = ...     main.py: the library's Transitions tab

Like the other lists (enemymenu.ListScreen): Show picks the world; the list has the world's
own transitions, then the game's ten (read-only: Copy makes one of yours, in this world).
New, Edit, Copy, Rename, Delete, Export, Import, Folder and Library work as they do for
battles. Use for picks the world's transition for warps, a battle's start and end, and
walking into the world (manifest.json's "transitions"; a battle can still pick its own in
the battle editor): its own screen, a < choice > for each.
"""
import transitionlib
import transitions as trans
from enemymenu import ERROR, OK, WARN, Kind, ListScreen
from ui import GREY, Button, Cycle, Label, Menu, TextBlock, list_tabs

TRANSITIONS = Kind(transitionlib, "Transitions", "transition", "transitions",
                   ("A simple fade", "Black, in and out, in half a second"),
                   transitionlib.new_transition, transitionlib.list_transitions,
                   lambda e: (("The game's" + ("; this world's own of that name is used instead" if e.replaced else ""))
                              if e.builtin else f"transitions/{e.id}.json")
                   + (f"  -  {e.length:g}s" if e.length else "") + ("  -  for battles" if e.special else ""),
                   transitionlib.export_transition, transitionlib.prepare_transition_import,
                   transitionlib.TransitionImportError,
                   "Use for picks which the world plays when.")


class TransitionList(ListScreen):
    def __init__(self, panel, center, font, small, on_edit, on_close):
        self.on_library = None
        self.library_button = Button("Library", font, (0, 0), lambda: self.on_library and self.on_library())
        self.use_button = Button("Use for", font, (0, 0), self.open_uses)
        super().__init__(panel, center, font, small, TRANSITIONS, on_edit, on_close)
        self.duplicate_button.set_text("Copy")

        # Use for: which the world uses when
        self.uses_menu = Menu(panel, center, size=(1000, None), spacing=12)
        self.uses_title = Label("Use for", font)
        self.uses_menu.add(self.uses_title)
        self.uses_menu.add(Label("Which transition the world plays when (right-click goes back one)", small,
                                 color=GREY))
        self.uses = {}
        for moment in trans.MOMENTS:
            self.uses[moment] = Cycle(trans.MOMENT_NAMES[moment], font, [trans.DEFAULTS[moment]], trans.DEFAULTS[moment],
                                      on_change=lambda name, m=moment: self._use(m, name))
            self.uses_menu.add(self.uses[moment])
        self.uses_note = TextBlock(small, 900, lines=2, align="center")
        self.uses_menu.add(self.uses_note, space_before=4)
        self.uses_menu.add(Button("Back", font, (0, 0), self._back_to_list), space_before=4)

    def _tabs(self):
        return list_tabs(self.small, "transition", [self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                         [self.new_button, self.import_button], [self.export_button, self.library_button], [self.folder_button],
                         extra=[("This world", "Which transition it plays when", [self.use_button])])   # (19.5)

    @property
    def menus(self):
        return super().menus + [self.uses_menu]

    def back(self):
        if self.uses_menu.visible:
            self._back_to_list()
            self._refresh()
            return
        super().back()

    # --- Use for ---

    def open_uses(self):
        if self.place is None:
            return
        self.uses_title.set_text(f"What {self.place.name} uses")
        self._refresh_uses()
        self.uses_note.set_text("A battle can pick its own (Create > Battles: Starts with, Ends with)."
                                + (" A built-in world: what it uses can't be changed." if self.place.read_only else ""),
                                GREY)
        self._open(self.uses_menu)

    def _refresh_uses(self):
        place = self.place
        names, usable = {}, []
        for entry in transitionlib.list_transitions(place) if place is not None else []:
            if entry.usable and entry.id not in names:
                names[entry.id] = entry.name
                usable.append(entry.id)
        for moment, cycle in self.uses.items():
            picked = transitionlib.chosen(place, moment) if place is not None else trans.DEFAULTS[moment]
            options = usable if picked in usable else usable + [picked]
            shown = dict(names)
            if picked not in names:
                shown[picked] = f"{picked} (missing: the game's is used)"
            cycle.set_options(options or [picked], picked, shown)
            cycle.enabled = place is not None and not place.read_only
        self.uses_menu.layout()

    def _use(self, moment, name):
        try:
            transitionlib.set_default(self.place, moment, name)
        except (OSError, ValueError) as err:
            self.uses_note.set_text(f"Couldn't change it: {err}", ERROR)
            self._refresh_uses()
            return
        self.uses_menu.layout()
        self.uses_note.set_text(f"{self.place.name} uses {self.uses[moment].names.get(name, name)} for "
                                f"{trans.MOMENT_NAMES[moment].lower()}.", OK)

    # --- The game's are read-only ---

    def _enable(self):
        super()._enable()
        entry = self.entry
        writable = self.place is not None and not self.place.read_only
        builtin = entry is not None and entry.builtin
        self.edit_button.enabled = writable and entry is not None and entry.data is not None and not builtin
        self.rename_button.enabled = writable and entry is not None and entry.data is not None and not builtin
        self.delete_button.enabled = writable and entry is not None and not builtin
        self.duplicate_button.enabled = entry is not None and entry.data is not None
        self.use_button.enabled = self.place is not None
        self.library_button.enabled = True

    def _pick(self, index):
        super()._pick(index)
        entry = self.entry
        if entry is not None and entry.builtin:
            self.note.set_text(f"{entry.name} is one of the game's: Copy makes one of yours to change.", GREY)

    def edit(self):
        entry = self.entry
        if entry is not None and entry.builtin:
            self.note.set_text("The game's transitions can't be changed: Copy makes one of yours.", WARN)
            return
        super().edit()

    def delete(self):
        entry = self.entry
        if entry is not None and entry.builtin:
            return
        super().delete()
