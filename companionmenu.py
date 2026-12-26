"""(20c) Create > Companions: the list (a ListScreen, enemymenu.py) of the player's own companions and
of each world's, and the list C > PARTY opens to bring one of them along.

    screen = CompanionList(panel, center, font, small, on_edit=..., on_close=..., characters=...)
    bring = BringList(panel, center, font, small, on_close=...)
    bring.open(crew, on_change)        # crew: a companions.Crew; on_change(member, came) after each

characters() gives the player's characters, to start one from (its name, look, voice and faces).
A world has a switch here: whether players may bring companions they made into it.
"""
from typing import Any

import companionlib
from abilities import words_for
from companions import MAX_WITH_YOU
from enemymenu import ERROR, OK, WARN, Kind, ListScreen
from ui import GREY, WHITE, YELLOW, Button, Label, ListBox, Menu, Row, TextBlock, list_tabs


def _summary(entry):
    talks = f"{entry.talks} talk{'s' if entry.talks != 1 else ''}"
    comments = f"{entry.comments} comment{'s' if entry.comments != 1 else ''}"
    return f"{entry.id}.json  -  {talks}, {comments}"


COMPANIONS = Kind(companionlib, "Companions", "companion", "companions", ("A simple companion", "The default look, says hello"),
                  companionlib.new_companion, companionlib.list_companions, _summary,
                  companionlib.export_companion, companionlib.prepare_companion_import, companionlib.CompanionImportError,
                  "A page's effect Someone joins (Create > Maps) or a script sends them along.")


class CompanionList(ListScreen):
    on_library: Any = None      # opens Create > Library on companions

    def __init__(self, panel, center, font, small, on_edit, on_close, characters=lambda: []):
        self.allow_button = Button("Allowed", font, (0, 0), self.switch_allowed)
        self.library_button = Button("Library", font, (0, 0), self.open_library)
        self.characters = characters
        super().__init__(panel, center, font, small, COMPANIONS, on_edit, on_close)

    def _tabs(self):
        return list_tabs(self.small, "companion", [self.edit_button, self.duplicate_button, self.rename_button, self.delete_button],
                         [self.new_button, self.import_button], [self.export_button, self.library_button], [self.folder_button],
                         extra=[("Players' own", "Whether players may bring companions they made into this world", [self.allow_button])])

    def open_library(self):
        if self.on_library is not None:
            self.on_library()

    def _place_note(self):
        place = self.place
        if place is not None and companionlib.is_yours(place):
            return ("They come along from C > PARTY, into any world that takes them, starting at LV 1 in each and "
                    "growing there.")
        if place is not None and place.read_only:
            return "A built-in world: its companions can only be looked at (Edit). Duplicate copies one into a world of yours."
        return super()._place_note()

    def _enable(self):
        super()._enable()
        entry = self.entry
        place: Any = self.place
        self.edit_button.enabled = entry is not None and entry.data is not None   # (a built-in world's: to look at)
        self.allow_button.enabled = place is not None and not place.read_only and not companionlib.is_yours(place)
        yes = place is None or companionlib.allowed(place)
        self.allow_button.set_text("Allowed" if yes else "Not allowed")

    def switch_allowed(self):
        on = not companionlib.allowed(self.place)
        try:
            companionlib.set_allowed(self.place, on)
        except (OSError, ValueError) as err:
            self.note.set_text(f"Couldn't change it: {err}", ERROR)
            return
        self._enable()
        self.note.set_text(f"Players {'may' if on else 'can' + chr(39) + 't'} bring their own companions into {self.place.name} now. "
                           "(A server can say otherwise.)", OK if on else WARN)

    def edit(self):
        entry = self.entry
        if entry is not None and self.place is not None and self.place.read_only and entry.data is not None:
            self._edit(entry.id, entry.data)
            return
        super().edit()

    def _choose_start(self):
        super()._choose_start()
        people = [(c.name, "Looks and sounds like this character", c) for c in self.characters()]
        self.start_choices[1:1] = people
        self.start_list.set_items([(title, sub, WHITE) for title, sub, _d in self.start_choices], 0)

    def _start_new(self):
        index = self.start_list.selected
        picked: Any = self.start_choices[index][2] if index is not None else None
        if picked is None or isinstance(picked, companionlib.Entry):
            super()._start_new()
            return
        try:
            data = companionlib.from_character(self.place, picked)
        except (OSError, ValueError) as err:
            self._back_to_list()
            self.note.set_text(f"Couldn't copy {picked.name}'s look: {err}", ERROR)
            return
        self._edit(None, data)

    def rename(self):
        entry = self.entry
        if entry is None:
            return
        self.name_title.set_text(f"Rename {entry.name}")
        self.name_field.set_text(entry.name)
        self.name_note.set_lines([(f"Only the name changes. Its file stays {entry.id}.json, so scripts, placed things and players' "
                                   "progress still know it.", GREY)])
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
            cid = companionlib.rename(self.place, entry, name)
        except (OSError, ValueError) as err:
            self.name_note.set_text(str(err), ERROR)
            return
        self.name_field.blur()
        self._refresh(select=cid, note=(f"Renamed to {name}.", OK))
        self._open(self.menu)


class BringList:
    """C > PARTY > Bring one along: the player's own companions, here or at home."""

    def __init__(self, panel, center, font, small, on_close):
        self.on_close = on_close
        self.crew: Any = None
        self.on_change: Any = None
        self.shown: list = []
        self.menu = Menu(panel, center, size=(860, None), spacing=10)
        self.menu.add(Label("Your companions", font))
        self.note = TextBlock(small, 760, lines=2, align="center")
        self.menu.add(self.note)
        self.list = ListBox(font, small, 760, rows=5, on_select=lambda _i: self._enable(),
                            empty_text="None yet. Create > Companions makes them (in Yours).")
        self.menu.add(self.list)
        self.bring_button = Button("Bring along", font, (0, 0), self.switch)
        self.list.button = self.bring_button
        self.menu.add(Row([self.bring_button, Button("Back", font, (0, 0), self.back)], spacing=60))

    @property
    def visible(self):
        return self.menu.visible

    def open(self, crew, on_change):
        self.crew, self.on_change = crew, on_change
        self.refresh()
        self.menu.open()

    def close(self):
        self.menu.close()

    def back(self):
        self.close()
        self.on_close()

    def refresh(self, note=None):
        crew = self.crew
        self.shown = sorted(crew.book.own.values(), key=lambda w: w.name.lower())
        items = []
        for who in self.shown:
            member = crew.members.get(who.id)
            here = crew.has(who.id)
            grown = f"LV {member.stat('lv')} in this world" if member is not None else "new to this world"
            kind = f"{words_for(who.kind, who.elements)}, " if who.kind else ""
            items.append((who.name, f"{'Here' if here else 'At home'}  -  {kind}{grown}", YELLOW if here else WHITE))
        keep = self.list.selected
        self.list.set_items(items, keep if keep is not None and keep < len(items) else 0 if items else None)
        self.note.set_text(*(note or ("They start at LV 1 in each world and grow there. Those there's no place for wait in reserve.", GREY)))
        self._enable()

    @property
    def picked(self) -> Any:
        index = self.list.selected
        return self.shown[index] if index is not None and index < len(self.shown) else None

    def _enable(self):
        who = self.picked
        self.bring_button.enabled = who is not None
        self.bring_button.set_text("Send home" if who is not None and self.crew.has(who.id) else "Bring along")

    def switch(self):
        """The picked one comes along, or goes home."""
        who, crew = self.picked, self.crew
        if who is None:
            return
        came = not crew.has(who.id)
        member = crew.recruit(who.id) if came else crew.dismiss(who.id)
        if member is None:
            why = f"{len(crew.here)} came along already: {MAX_WITH_YOU} at most." if len(crew.here) >= MAX_WITH_YOU else \
                f"{who.name} can't come here."
            self.refresh((why, WARN))
            return
        self.on_change(member, came)
        self.refresh()
