"""(19f.3) A travel door's list: the world's areas, with how many players are in each.

    travel = TravelMenu(panel, center, font, small_font)
    travel.open(entries, on_pick, on_close)      # entries: areas.entries(...)
    travel.menu goes in the game's list of menus; travel.handle_key(key) for its keys

Click an area, or pick it with Up and Down and press Z or Enter. Ones you can't go to are
grey and say why. on_pick(entry) or on_close() is called once, when the list has gone.
"""
import pygame

from ui import GREY, WHITE, Button, Label, ListBox, Menu, play_sound

ROWS = 6


class TravelMenu:
    def __init__(self, panel, center, font, small):
        self.menu = Menu(panel, center, size=(720, None), padding=(40, 24), spacing=12)
        self.list = ListBox(font, small, 620, ROWS, on_select=self._clicked, empty_text="No travel doors in this world")
        self.menu.add(Label("Where to?", font))
        self.menu.add(self.list)
        self.menu.own_keys = True   # (19.5: handle_key below)
        self.menu.add(Label("Up and Down, then Z. Esc stays here.", small, color=GREY))
        self.menu.add(Button("Stay here", font, (0, 0), self.cancel))
        self.entries, self.on_pick, self.on_close = [], None, None

    @property
    def visible(self):
        return self.menu.visible

    def open(self, entries, on_pick, on_close):
        self.on_pick, self.on_close = on_pick, on_close
        self.refresh(entries, first=True)
        self.menu.open()

    def refresh(self, entries, first=False):
        """The list as it is now (players come and go while it's open)."""
        if not first and entries == self.entries:
            return
        area = None if first or self.list.selected is None else self.entries[self.list.selected].area
        self.entries = list(entries)
        pick = next((i for i, e in enumerate(self.entries) if e.area == area), None)
        if pick is None:
            pick = next((i for i, e in enumerate(self.entries) if not e.why), None)
        self.list.set_items([(e.title, e.note, GREY if e.why else WHITE) for e in self.entries], pick)

    def cancel(self):
        self._over(self.on_close)

    def _clicked(self, index):
        self._go(index)

    def _go(self, index):
        entry = self.entries[index]
        if not entry.why:
            self._over(self.on_pick, entry)

    def _over(self, callback, *args):
        if not self.visible:
            return
        self.menu.close()
        self.on_pick = self.on_close = None
        if callback is not None:
            callback(*args)

    def handle_key(self, key):
        """True if the key was used."""
        if key in (pygame.K_UP, pygame.K_DOWN, pygame.K_w, pygame.K_s) and self.entries:
            step = -1 if key in (pygame.K_UP, pygame.K_w) else 1
            at = self.list.selected if self.list.selected is not None else (-1 if step > 0 else 0)
            self.list.selected = (at + step) % len(self.entries)
            self.list.scroll_to(self.list.selected)
            play_sound("hover")
            return True
        if key in (pygame.K_z, pygame.K_RETURN) and self.list.selected is not None:
            play_sound("click")
            self._go(self.list.selected)
            return True
        return False
