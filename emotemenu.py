"""The pose menu (E in a world, step 12): the poses your look has, like sit or wave, to
play without typing a command. Click one or press its number; E or Esc closes it.

    poses = EmoteMenu(panel, center, font, small_font, on_pick=play_pose)
    poses.open(["sit", "wave"])        # pose_names(sheet) gives a look's poses
    poses.menu goes in the game's list of menus; poses.handle_key(key) for its keys

A pose lasts until it ends by itself or you walk (others online see it too). In chat,
/sit and such do the same.
"""
import pygame

from ui import GREY, Button, Label, Menu, Row

NOT_POSES = ("idle", "walk", "run")
PER_ROW = 4
MAX_SHOWN = 12


def pose_names(sheet):
    """The poses a look (sprites.Sheet) has: its animations other than idle, walk and run."""
    return [name for name in sheet.animations if name not in NOT_POSES][:MAX_SHOWN]


class EmoteMenu:
    def __init__(self, panel, center, font, small, on_pick):
        self.font, self.small = font, small
        self.on_pick = on_pick
        self.menu = Menu(panel, center, min_size=(420, 0), padding=(40, 24), spacing=12)
        self.names = []

    @property
    def visible(self):
        return self.menu.visible

    def open(self, names):
        self.names = list(names)[:MAX_SHOWN]
        menu = self.menu
        menu.items = []
        menu.add(Label("Poses", self.font))
        buttons = [Button(f"{i + 1} {name.replace('_', ' ').title()}", self.font, (0, 0),
                          lambda n=name: self.pick(n)) for i, name in enumerate(self.names)]
        for start in range(0, len(buttons), PER_ROW):
            menu.add(Row(buttons[start:start + PER_ROW], spacing=30))
        menu.add(Label("A number picks one. E or Esc closes this.", self.small, color=GREY), space_before=4)
        menu.open()

    def close(self):
        self.menu.close()

    def pick(self, name):
        self.close()
        self.on_pick(name)

    def handle_key(self, key):
        """Number keys pick, E closes. True if the key was used."""
        if key == pygame.K_e:
            self.close()
            return True
        if pygame.K_1 <= key <= pygame.K_9 and key - pygame.K_1 < len(self.names):
            self.pick(self.names[key - pygame.K_1])
            return True
        return False
