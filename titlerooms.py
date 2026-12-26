"""(20.5a fix 1) The title screen's right side: a slow look round the rooms that come with the
game, fading from one to the next.

    rooms = TitleRooms(picture)     picture: Assets/Menus/Main_Menu.png, already loaded
    rooms.update(dt)                each frame of the title screen
    rooms.draw(screen)              over the picture. False when there's nothing to show

Only the rooms in STOPS are shown, from the Worlds folder beside the game (never from an
imported world of the same name), with their own people in them and nobody else. A room is
opened when its turn comes. One that's missing or broken is left out, and with none left the
picture stays as it is.

The rooms go from the white line on (line_x), which is drawn again here: one straight line, so
the slanted one meets it in a clean corner. With Settings > Animations off it's a still picture.
"""
import math
from typing import Any

import pygame

from overworld import Overworld
from paths import BUILTIN_WORLDS_DIR
from worlds import World, WorldError, read_manifest
import ui

SCREEN = (1280, 720)
LINE = 6                 # how thick the white line is
STRIP = (560, 22)        # the part of the picture drawn again over the rooms: from x, how wide
LEFT = 573               # the rooms start here (the picture's strip covers the rest of the slant)
VIEW = (SCREEN[0] - LEFT, SCREEN[1])
HOLD, FADE = 15.0, 1.6   # seconds a room is there on its own, and fading into the next
STILL = 0.35             # how far along the first room is in the still picture
ZOOM = 3                 # at least (a small room is zoomed in until it fills the space)
# Where it goes: (world, room, the middle of the view from here, to here)
STOPS = (("sandbox", "entrance", (165, 175), (345, 200)),
         ("sandbox", "hall", (400, 100), (590, 100)),
         ("dresscode", "lobby", (60, 68), (140, 72)),
         ("sandbox", "entrance", (390, 120), (215, 125)),
         ("sandbox", "closet", (165, 74), (80, 86)),
         ("sandbox", "vault", (60, 72), (140, 68)))


def line_x(y):
    """Where the upright white line starts, at this height (it leans a little)."""
    return round(567 + 8 * y / (SCREEN[1] - 1))


def shadowed(font, text, colour=(238, 238, 238), shadow=(0, 0, 0)):
    """The words in a light colour with a dark edge, readable over any room."""
    light, dark = font.render(text, True, colour), font.render(text, True, shadow)
    label = pygame.Surface((light.get_width() + 4, light.get_height() + 4), pygame.SRCALPHA)
    for spot in ((0, 2), (4, 2), (2, 0), (2, 4), (0, 0), (4, 0), (0, 4), (4, 4)):
        label.blit(dark, spot)
    label.blit(light, (2, 2))
    return label


class _Quiet:
    """Stands in for the sound: looking at a room doesn't start its music."""
    def __getattr__(self, name):
        return lambda *args, **more: None


class Stop:
    """One room, looked at from one point to another."""

    def __init__(self, world, room_id, start, end):
        self.stage = Overworld(world, _Quiet(), report=lambda text: None)
        self.stage.arrive(world.room(room_id), 0, 0, "down")
        self.stage.hidden = {"player"}
        self.stage.clock = 0.0
        room = self.stage.room
        self.zoom: Any = max(ZOOM, math.ceil(VIEW[0] / room.width), math.ceil(VIEW[1] / room.height))
        self.size = VIEW[0] / self.zoom, VIEW[1] / self.zoom   # in the room's pixels
        self.start, self.end = self._corner(start), self._corner(end)
        self.view = pygame.Surface((math.ceil(self.size[0]) + 1, math.ceil(self.size[1]) + 1))

    def _corner(self, middle):
        room = self.stage.room
        return tuple(max(0.0, min(at - size / 2, limit - size))
                     for at, size, limit in zip(middle, self.size, (room.width, room.height)))

    def update(self, dt):
        self.stage.clock += dt
        for actor in self.stage.actors.values():
            actor.time += dt

    def draw(self, target, along):
        """Onto `target` (as big as VIEW), this far along (0 to 1). It moves by the screen's
        pixels, not the room's, so it glides."""
        x, y = (a + (b - a) * max(0.0, min(along, 1.0)) for a, b in zip(self.start, self.end))
        self.stage.camera = left, top = math.floor(x), math.floor(y)
        self.stage.draw_room(self.view)
        width, height = self.view.get_size()
        big = pygame.transform.scale(self.view, (width * self.zoom, height * self.zoom))
        target.blit(big, (-math.floor((x - left) * self.zoom), -math.floor((y - top) * self.zoom)))


class TitleRooms:
    def __init__(self, picture, stops=STOPS, worlds=BUILTIN_WORLDS_DIR):
        self.stops = list(stops)
        self.folder = worlds
        self.worlds = {}          # name -> World
        self.now = self.next = None   # the Stops being shown
        self.index = -1           # which of self.stops `now` is
        self.time = 0.0           # how long `now` has been there
        self.still = None         # the still picture, once drawn
        self.view, self.over = pygame.Surface(VIEW), pygame.Surface(VIEW)
        self.strip = self._line(picture)

    @staticmethod
    def _line(picture):
        left, width = STRIP
        strip = pygame.Surface((width, SCREEN[1]), pygame.SRCALPHA)
        strip.blit(picture, (0, 0), (left, 0, width, SCREEN[1]))
        for y in range(SCREEN[1]):
            x = line_x(y) - left
            strip.fill(strip.get_at((x - 2, y)), (x - 1, y, 1, 1))   # (the picture's own edge is a little ragged)
            strip.fill((0, 0, 0, 0), (x, y, width - x, 1))
            strip.fill((255, 255, 255, 255), (x, y, LINE, 1))
        return strip

    def _open(self, index):
        """The Stop there, or the first one after it that opens: (index, Stop), or (-1, None)."""
        while self.stops:
            index %= len(self.stops)
            name, room_id, start, end = self.stops[index]
            try:
                if name not in self.worlds:
                    self.worlds[name] = World(read_manifest(self.folder / name, builtin=True))
                return index, Stop(self.worlds[name], room_id, start, end)
            except (WorldError, OSError, ValueError, KeyError, TypeError, pygame.error) as err:
                print(f"[title] The room '{room_id}' of '{name}' can't be shown: {err}")
                del self.stops[index]
        return -1, None

    def update(self, dt):
        if self.now is None and self.stops:
            self.index, self.now = self._open(0)
            self.time = FADE   # (the first one is simply there)
        if self.now is None or not ui.ANIMATIONS:
            return
        self.still = None
        self.time += dt
        self.now.update(dt)
        if self.next is not None:
            self.next.update(dt)
        if self.time < FADE + HOLD:
            return
        if self.next is None:
            if self.stops:   # (with one room left, it fades back to where it began)
                self.index, self.next = self._open(self.index + 1)
            if self.next is None:   # (not one opens any more: the last one stays)
                self.time = FADE + HOLD
        elif self.time >= FADE + HOLD + FADE:
            self.now, self.next, self.time = self.next, None, self.time - FADE - HOLD

    def draw(self, surface):
        if self.now is None:
            return False
        if not ui.ANIMATIONS:
            if self.still is None:
                self.still = pygame.Surface(VIEW)
                self.now.draw(self.still, STILL)
            surface.blit(self.still, (LEFT, 0))
        else:
            whole = FADE + HOLD + FADE
            self.now.draw(self.view, self.time / whole)
            surface.blit(self.view, (LEFT, 0))
            if self.next is not None:
                fading = self.time - FADE - HOLD
                self.next.draw(self.over, fading / whole)
                self.over.set_alpha(round(255 * max(0.0, min(fading / FADE, 1.0))))
                surface.blit(self.over, (LEFT, 0))
        surface.blit(self.strip, (STRIP[0], 0))
        return True
