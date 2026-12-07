"""(19a) The SOUL: its colour, and the states an attack can put it in. No pygame here.

A character's SOUL colour is one of the seven ("red", "orange", "yellow", "green", "cyan",
"blue", "magenta") or a custom "#rrggbb". The colour is who you are (what your SOUL is filled
with); it changes nothing in the bullet box. Only an attack does that: a pattern can put the
SOUL in one of the seven states for the whole attack, and the outline shows which (red while
it's free):

    red      free: move any way
    blue     gravity: falls (down, up, left or right, as the pattern says); jump away from it
    green    shield: can't move; the arrow keys turn a shield that blocks bullets
    yellow   shooting: Z shoots (up, or as the pattern says); some bullets break
    magenta  lines: only along the lines across the box; the other arrows change line
    orange   bravery: never stops; it keeps going the last way pressed, bouncing off walls
    cyan     patience: moves one short hop per key press

UNDERTALE's five plus orange and cyan. Monsters' SOULs (white, upside down) come with races
in 19b; until then every character counts as human.
"""
import re

COLOURS = {"red": (255, 0, 0), "orange": (255, 160, 0), "yellow": (255, 230, 0), "green": (0, 200, 0),
           "cyan": (60, 230, 255), "blue": (0, 70, 255), "magenta": (215, 60, 220)}
NAMES = ("red", "orange", "yellow", "green", "cyan", "blue", "magenta")
TRAITS = {"red": "Determination", "orange": "Bravery", "yellow": "Justice", "green": "Kindness",
          "cyan": "Patience", "blue": "Integrity", "magenta": "Perseverance"}
STATES = NAMES                     # the states an attack can set (red: free, the usual)
DIRECTIONS = ("down", "up", "left", "right")
VECTORS = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}
HINTS = {
    "blue": "Blue: gravity pulls you. Press {jump} to jump (hold it to go higher).",
    "green": "Green: you can't move. The arrow keys turn your shield to block.",
    "yellow": "Yellow: press Z to shoot.",
    "magenta": "Magenta: you can only move along the lines. {switch} change line.",
    "orange": "Orange: you can't stop moving.",
    "cyan": "Cyan: each key press is one short hop.",
}
HINT_TIME = 2.0                    # seconds the line above the box shows
DEFAULT = "red"
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
JUMP_KEY = {"down": "Up", "up": "Down", "left": "Right", "right": "Left"}

SHOW_HINTS = True                  # Settings: the line above the box when a state begins


def clean(value):
    """A SOUL colour as saved: one of the seven names, or "#rrggbb" in lower case. Anything
    else is the usual red."""
    if isinstance(value, str):
        if value in COLOURS:
            return value
        if _HEX.fullmatch(value):
            return value.lower()
    return DEFAULT


def rgb(value):
    """(r, g, b) of a SOUL colour (a name or "#rrggbb")."""
    value = clean(value)
    if value in COLOURS:
        return COLOURS[value]
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def hex_of(value):
    r, g, b = rgb(value)
    return f"#{r:02x}{g:02x}{b:02x}"


def name_of(value):
    """How a colour is shown: "Cyan", or "Custom #3fc8e0"."""
    value = clean(value)
    return value.title() if value in COLOURS else f"Custom {value}"


def is_custom(value):
    return clean(value) not in COLOURS


def hint(state, direction="down"):
    """The line shown above the box when a state begins ("" for red)."""
    text = HINTS.get(state, "")
    if not text:
        return ""
    switch = "Up and Down" if direction in ("down", "up") else "Left and Right"
    return text.format(jump=JUMP_KEY.get(direction, "Up"), switch=switch)
