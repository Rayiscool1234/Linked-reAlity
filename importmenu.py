"""(17b) The question the one Import asks before putting a pattern, enemy, battle or shop
somewhere: "Into which world?" (or, for a pattern or a companion, "Yours, or one of your worlds?").

    where = ImportWhere(panel, center, font, small)
    where.ask(found, places, last_key, on_pick=lambda place: ..., on_cancel=lambda: ...)

places: where it may go (only your own worlds, and for a pattern or (20c) a companion "yours" first); the one
used last time comes first among the worlds. importer.py tells what the file is.
"""
from importer import NOUNS
from ui import GREY, WHITE, Button, Label, ListBox, Menu, Row, TextBlock

WIDTH = 820


class ImportWhere:
    def __init__(self, panel, center, font, small):
        self.font, self.small = font, small
        self.menu = Menu(panel, center, size=(900, None), spacing=10)
        self.title = Label("Import", font)
        self.question = Label("Into which world?", small, color=GREY)
        self.list = ListBox(font, small, WIDTH, rows=4, on_select=lambda i: None,
                            empty_text="No worlds of your own yet")
        self.note = TextBlock(small, WIDTH, lines=2, align="center")
        self.import_button = self.list.button = Button("Import", font, (0, 0), self.pick)
        self.menu.add(self.title)
        self.menu.add(self.question)
        self.menu.add(self.list)
        self.menu.add(self.note)
        self.menu.add(Row([self.import_button, Button("Cancel", font, (0, 0), self.cancel)], spacing=60),
                      space_before=4)
        self.places = []
        self.on_pick = self.on_cancel = None

    @property
    def visible(self):
        return self.menu.visible

    def ask(self, found, places, last_key, on_pick, on_cancel):
        """found: importer.Found; places: patternlib Places it may go into."""
        noun = NOUNS.get(found.kind, "it")
        self.title.set_text(f"Import {found.name}" if found.name else f"Import {noun}")
        yours = [p for p in places if p.key == "yours" and found.kind in ("pattern", "companion")]   # (20c: companions too)
        worlds = [p for p in places if p.is_world and p.key != "yours"]
        worlds.sort(key=lambda p: p.key != last_key)   # (the one used last time first; the rest as listed)
        self.places = yours + worlds
        if yours:
            self.question.set_text(f"{noun[0].upper()}{noun[1:]}. Yours, or one of your worlds?")
        else:
            self.question.set_text(f"{noun[0].upper()}{noun[1:]}. Into which world?")
        rows = []
        for place in self.places:
            if place in yours:
                rows.append(("Yours", "Your own patterns, for your characters' attacks" if found.kind == "pattern" else
                             "Your own companions, to bring into any world that takes them", WHITE))
            else:
                rows.append((place.name, "Used last time" if place.key == last_key else "One of your worlds", WHITE))
        self.list.set_items(rows, 0 if rows else None)
        if worlds or yours:
            self.note.set_text("It's checked first, and nothing is replaced without asking.", GREY)
        else:
            self.note.set_text("Built-in and downloaded worlds can't be changed. Duplicate one in Worlds "
                               "to make a world of your own, then import it again.", GREY)
        self.import_button.enabled = bool(rows)
        self.on_pick, self.on_cancel = on_pick, on_cancel
        self.menu.open()

    def pick(self):
        index = self.list.selected
        if index is None or index >= len(self.places):
            return
        place, action = self.places[index], self.on_pick
        self.on_pick = self.on_cancel = None
        self.menu.close()
        if action is not None:
            action(place)

    def cancel(self):
        action = self.on_cancel
        self.on_pick = self.on_cancel = None
        self.menu.close()
        if action is not None:
            action()
