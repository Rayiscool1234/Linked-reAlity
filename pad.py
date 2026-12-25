"""(19.5) Game controllers. A controller plays the game by pressing the same keys a keyboard would, so
everything that takes keys takes a controller too: walking, battles, talking, shops and every menu.

    pad = Pad()                                    # finds the ones plugged in, and ones plugged in later
    events = pad.feed(pygame.event.get())          # this frame's events, with the keys a controller pressed
    keys = pressed()                               # pygame.key.get_pressed(), with what a controller holds

A is Z, B is X (run, back), X is Shift, Y is C (your character's menu), Start is Escape and Back is E (poses).
The left stick and the D-pad are the arrow keys; the shoulder buttons are Page Up and Page Down (the category
beside this one, in menus). Typing still needs a keyboard, and the editors a mouse.

SDL knows how each make of controller is laid out, so A is always the lower button. If this pygame can't use
controllers at all, everything works as before without them.
"""
import pygame

try:
    from pygame._sdl2 import controller
except ImportError:
    controller = None

PRESS, RELEASE = 0.55, 0.4      # how far the stick goes to count as pressed, and back to count as let go
BUTTONS = {"A": pygame.K_z, "B": pygame.K_x, "X": pygame.K_LSHIFT, "Y": pygame.K_c, "START": pygame.K_ESCAPE, "BACK": pygame.K_e,
           "LEFTSHOULDER": pygame.K_PAGEUP, "RIGHTSHOULDER": pygame.K_PAGEDOWN,
           "DPAD_UP": pygame.K_UP, "DPAD_DOWN": pygame.K_DOWN, "DPAD_LEFT": pygame.K_LEFT, "DPAD_RIGHT": pygame.K_RIGHT}
STICK = {"LEFTX": (pygame.K_LEFT, pygame.K_RIGHT), "LEFTY": (pygame.K_UP, pygame.K_DOWN)}
held: dict = {}                 # key -> how many buttons and sticks hold it now


class _Pressed:
    """get_pressed(), with a controller's keys held too."""

    def __init__(self, keys):
        self.keys = keys

    def __getitem__(self, key):
        return held.get(key, 0) > 0 or self.keys[key]


def pressed():
    """What's held now, on the keyboard or a controller."""
    keys = pygame.key.get_pressed()
    return _Pressed(keys) if held else keys


def _constant(name):
    """pygame's number for something controllers do, or -1 when it has none."""
    return getattr(pygame, name, -1)


class Pad:
    def __init__(self):
        self.open = {}            # its id -> the controller (kept, or it stops talking)
        self.sticks = {}          # (its id, "LEFTX") -> the key it holds, or None
        self.down = set()         # (its id, key) of the buttons held
        self.buttons = {_constant(f"CONTROLLER_BUTTON_{name}"): key for name, key in BUTTONS.items()}
        self.axes = {_constant(f"CONTROLLER_AXIS_{name}"): name for name in STICK}
        held.clear()
        if controller is None:
            return
        try:
            controller.init()
            for index in range(controller.get_count()):
                self._plugged_in(index)
        except (pygame.error, RuntimeError) as err:
            print(f"[pad] Controllers can't be used: {err}")

    def _plugged_in(self, index):
        try:
            if controller is None or not controller.is_controller(index):
                return
            one = controller.Controller(index)
            self.open[one.id] = one
        except (pygame.error, RuntimeError) as err:
            print(f"[pad] A controller couldn't be opened: {err}")

    def feed(self, events):
        """The events, with a key press or release after each one of a controller's."""
        out = []
        for evt in events:
            out.append(evt)
            if evt.type == _constant("CONTROLLERBUTTONDOWN"):
                self._button(evt.instance_id, self.buttons.get(evt.button), True, out)
            elif evt.type == _constant("CONTROLLERBUTTONUP"):
                self._button(evt.instance_id, self.buttons.get(evt.button), False, out)
            elif evt.type == _constant("CONTROLLERAXISMOTION"):
                self._stick(evt.instance_id, self.axes.get(evt.axis), evt.value / 32768, out)
            elif evt.type == _constant("CONTROLLERDEVICEADDED"):
                self._plugged_in(evt.device_index)
            elif evt.type == _constant("CONTROLLERDEVICEREMOVED"):
                self._unplugged(evt.instance_id, out)
        return out

    def _button(self, who, key, down, out):
        if key is None or ((who, key) in self.down) == down:
            return
        (self.down.add if down else self.down.discard)((who, key))
        self._hold(key, down, out)

    def _stick(self, who, axis, value, out):
        if axis is None:
            return
        was = self.sticks.get((who, axis))
        low, high = STICK[axis]
        if value <= -PRESS or was == low and value <= -RELEASE:
            now = low
        elif value >= PRESS or was == high and value >= RELEASE:
            now = high
        else:
            now = None
        if now != was:
            self.sticks[(who, axis)] = now
            if was is not None:
                self._hold(was, False, out)
            if now is not None:
                self._hold(now, True, out)

    def _unplugged(self, who, out):
        """Everything it held is let go."""
        self.open.pop(who, None)
        for one, key in [d for d in self.down if d[0] == who]:
            self._button(one, key, False, out)
        for one, axis in [s for s in self.sticks if s[0] == who]:
            self._stick(one, axis, 0.0, out)

    @staticmethod
    def _hold(key, down, out):
        """The key goes down with the first thing that holds it, and up with the last."""
        count = held.get(key, 0) + (1 if down else -1)
        if count > 0:
            held[key] = count
        else:
            held.pop(key, None)
        if count == (1 if down else 0):
            out.append(pygame.event.Event(pygame.KEYDOWN if down else pygame.KEYUP, key=key, mod=0, unicode="", scancode=0, pad=True))
