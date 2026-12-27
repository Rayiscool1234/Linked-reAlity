"""The pose menu (E in a world, step 12): the poses your look has, like sit or wave, to
play without typing a command, and (17c) its forms. Click one or press its number; E or
Esc closes it. (20.5a fix 3) Flip mirrors your poses until it's off again; F does that too, here or
while you're in one. (17c fix 1) A look can have up to 32 poses of its own: past PAGE they go
on more pages (Left and Right, or the arrows at the bottom).

    poses = EmoteMenu(panel, center, font, small_font, on_pick=play_pose, on_form=pick_form, on_flip=flip_poses)
    poses.open(["sit", "wave"], forms=[("dark", "Dark World")], form=None, normal_name="Normal")
                                       # pose_names(sheet, form) and sheet.form_names() give them
    poses.menu goes in the game's list of menus; poses.handle_key(key) for its keys

A pose lasts until it ends by itself or you walk (others online see it too). In chat,
/sit and such do the same. A form (Normal first) lasts until you pick another or leave the
world; /form name in chat does the same.
"""
import pygame

from ui import GREY, YELLOW, Button, Label, Menu, Row, Toggle

PER_ROW = 4
MAX_SHOWN = 40   # (17c: was 12; 17c fix 1: sit and 32 of your own, on pages)
PAGE = 16


def pose_names(sheet, form=None):
    """The poses a look (sprites.Sheet) has: its animations other than idle, walk and run.
    (19f.1.5: in a form with poses of its own, those.)"""
    return sheet.pose_names(form)[:MAX_SHOWN]


class EmoteMenu:
    def __init__(self, panel, center, font, small, on_pick, on_form=None, on_flip=None):
        self.font, self.small = font, small
        self.on_pick = on_pick
        self.on_form = on_form or (lambda form: None)
        self.on_flip = on_flip or (lambda flip: None)
        self.flip = Toggle("Flip", small, False, lambda value: self.on_flip(value))   # (20.5a fix 3)
        self.menu = Menu(panel, center, min_size=(420, 0), padding=(40, 24), spacing=12)
        self.names = []
        self.page = 0
        self.forms, self.form = (), None
        self.normal_name = "Normal"

    @property
    def visible(self):
        return self.menu.visible

    @property
    def pages(self):
        return max(1, -(-len(self.names) // PAGE))

    @property
    def shown(self):
        """The poses on the page that's open."""
        return self.names[self.page * PAGE:(self.page + 1) * PAGE]

    def open(self, names, forms=(), form=None, page=0, normal_name=None):
        if normal_name is not None:   # (19f.1.5: a look can name its Normal)
            self.normal_name = normal_name
        self.names = list(names)[:MAX_SHOWN]
        self.forms, self.form = tuple(forms), form
        self.page = max(0, min(page, self.pages - 1))
        menu = self.menu
        menu.items = []
        if self.names:
            title = "Poses" if self.pages == 1 else f"Poses  ({self.page + 1} of {self.pages})"
            menu.add(Label(title, self.font))
        buttons = [Button(f"{i + 1} {name.replace('_', ' ').title()}" if i < 9 else name.replace('_', ' ').title(),
                          self.font, (0, 0), lambda n=name: self.pick(n)) for i, name in enumerate(self.shown)]
        for start in range(0, len(buttons), PER_ROW):
            menu.add(Row(buttons[start:start + PER_ROW], spacing=30))
        if self.pages > 1:   # (17c fix 1)
            menu.add(Row([Button("< Back", self.small, (0, 0), lambda: self.turn(-1)),
                          Button("More >", self.small, (0, 0), lambda: self.turn(1))], spacing=40))
        if self.names:
            menu.add(self.flip, space_before=4)
        if forms:   # (17c) Normal first; the one you're in is yellow
            menu.add(Label("Forms", self.small, color=GREY) if self.names else Label("Forms", self.font),
                     space_before=8 if self.names else 0)
            choices = [(None, self.normal_name)] + list(forms)
            buttons = [Button(name, self.font, (0, 0), lambda k=key: self.pick_form(k),
                              text_color=YELLOW if key == form else (255, 255, 255)) for key, name in choices]
            for start in range(0, len(buttons), PER_ROW):
                menu.add(Row(buttons[start:start + PER_ROW], spacing=30))
        hint = "A number picks a pose, or the arrow keys and Z. F flips it. E or Esc closes this." if self.names else "E or Esc closes this."
        if self.pages > 1:
            hint = "A number picks a pose; Page Up and Down, the other page. F flips it. E or Esc closes this."
        menu.add(Label(hint, self.small, color=GREY), space_before=4)
        menu.open()

    def turn(self, step):
        """(17c fix 1) The next (or previous) page of poses."""
        if self.pages > 1:
            self.open(self.names, self.forms, self.form, (self.page + step) % self.pages)

    def pick_form(self, form):
        self.close()
        self.on_form(form)

    def close(self):
        self.menu.close()

    def pick(self, name):
        self.close()
        self.on_pick(name)

    def handle_key(self, key):
        """Number keys pick, F flips, E closes. True if the key was used."""
        if key == pygame.K_e:
            self.close()
            return True
        if key == pygame.K_f and self.names:   # (20.5a fix 3)
            self.flip.set_value(not self.flip.value)
            self.on_flip(self.flip.value)
            return True
        if pygame.K_1 <= key <= pygame.K_9 and key - pygame.K_1 < len(self.shown):
            self.pick(self.shown[key - pygame.K_1])
            return True
        if self.pages > 1 and (key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN)   # (19.5: Left and Right, until the heart is out)
                               or key in (pygame.K_LEFT, pygame.K_RIGHT) and self.menu.cursor.at is None):
            self.turn(-1 if key in (pygame.K_LEFT, pygame.K_PAGEUP) else 1)
            return True
        return False
