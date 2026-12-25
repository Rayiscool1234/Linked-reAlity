"""Dialogue text markup: colours, pauses, typing speed and effects inside a line.

    * Hi![pause] This word is [red]red[/red], this one [shake]shakes[/shake].

Tags (upper or lower case):
    [red] [yellow] [blue] [green] [orange] [purple] [pink] [grey] [white]   colour
    [#ff8800]                 any colour
    [shake] [wave]            shaky or wavy letters
    [speed 2] [speed 0.5]     type 2x faster / half as fast
    [instant]                 appear all at once instead of typing
    [/red] [/shake] ...       end that tag;  [/] ends the most recent one
    [pause] [pause 0.8]       wait before the next letter (seconds; default 0.3, max 5)
    [[                        a literal [
A line break in the text starts a new line. Anything that isn't a known tag is
shown exactly as written and reported in `warnings`, so world checks can flag it.
Short pauses after . ! ? and , happen on their own, like in Deltarune.

parse(text) -> (glyphs, warnings). Each Glyph knows its letter, colour, effects and
how long the typewriter waits before showing it. Nothing here needs pygame.
"""
import re
from dataclasses import dataclass
from typing import Any

WHITE = (255, 255, 255)
COLORS = {
    "white": WHITE, "red": (255, 70, 70), "yellow": (255, 255, 0), "blue": (80, 150, 255),
    "green": (90, 230, 90), "orange": (255, 160, 64), "purple": (190, 110, 255),
    "pink": (255, 130, 200), "grey": (160, 160, 160), "gray": (160, 160, 160),
}
CHARS_PER_SECOND = 30           # Deltarune types one letter per frame at 30 fps
DEFAULT_PAUSE = 0.3
MAX_PAUSE = 5.0
MIN_SPEED, MAX_SPEED = 0.1, 10.0
SENTENCE_PAUSE = 0.2            # after . ! ? (when a space or line break follows)
COMMA_PAUSE = 0.08
MAX_TEXT = 4000                 # characters per page of dialogue

_TAG = re.compile(r"\[([^\[\]\n]{0,40})]")
_HEX = re.compile(r"#([0-9a-fA-F]{6})")


@dataclass
class Glyph:
    char: str
    color: tuple = WHITE
    shake: bool = False
    wave: bool = False
    delay: float = 0.0          # seconds the typewriter waits before showing this letter


def parse(text, base_color=WHITE):
    """Turn marked-up text into glyphs. Never raises: bad tags become plain text."""
    warnings = []
    text = str(text)
    if len(text) > MAX_TEXT:
        warnings.append(f"text is longer than {MAX_TEXT} characters; the rest was cut")
        text = text[:MAX_TEXT]

    glyphs = []
    stack = []                  # open tags: (name, kind, value)
    pending_pause = 0.0
    i = 0

    def state():
        color, speed, shake, wave, instant = base_color, 1.0, False, False, False
        for _name, kind, value in stack:
            if kind == "color":
                color = value
            elif kind == "speed":
                speed = value
            elif kind == "shake":
                shake = True
            elif kind == "wave":
                wave = True
            elif kind == "instant":
                instant = True
        return color, speed, shake, wave, instant

    def add(its_char):
        nonlocal pending_pause
        color, speed, shake, wave, instant = state()
        if its_char == "\n" or instant:
            delay = pending_pause
        else:
            delay = pending_pause + 1.0 / (CHARS_PER_SECOND * speed)
        pending_pause = 0.0
        glyphs.append(Glyph(its_char, color, shake, wave, delay))

    while i < len(text):
        if text.startswith("[[", i):
            add("[")
            i += 2
            continue
        match: Any = _TAG.match(text, i) if text[i] == "[" else None
        if not match:
            add(text[i])
            i += 1
            continue
        raw = match.group(1).strip()
        result = _apply_tag(raw, stack)
        if result is None:  # unknown or malformed: show it as written
            warnings.append(f"unknown tag [{raw}] (shown as plain text)")
            for char in match.group(0):
                add(char)
        elif isinstance(result, float):
            pending_pause += result
        i = match.end()

    _add_punctuation_pauses(glyphs)
    return glyphs, warnings


def plain_text(text):
    """The text with all markup removed (for logs, previews and width checks)."""
    glyphs, _ = parse(text)
    return "".join(g.char for g in glyphs)


def _apply_tag(raw, stack):
    """Change the open-tag stack for one tag. Returns True, a pause length, or None if unknown."""
    lower = raw.lower()
    if lower.startswith("/"):
        name = lower[1:].strip()
        for index in range(len(stack) - 1, -1, -1):
            if not name or stack[index][0] == name:
                del stack[index]
                return True
        return True  # closing something that isn't open: harmless, ignore

    parts = lower.split()
    if not parts:
        return None
    name, args = parts[0], parts[1:]
    if name in COLORS and not args:
        stack.append((name, "color", COLORS[name]))
        return True
    hex_match = _HEX.fullmatch(name)
    if hex_match and not args:
        value = hex_match.group(1)
        stack.append((name, "color", tuple(int(value[k:k + 2], 16) for k in (0, 2, 4))))
        return True
    if name in ("shake", "wave", "instant") and not args:
        stack.append((name, name, True))
        return True
    if name == "speed" and len(args) == 1:
        number = _number(args[0])
        if number is None:
            return None
        stack.append((name, "speed", min(max(number, MIN_SPEED), MAX_SPEED)))
        return True
    if name == "pause" and len(args) <= 1:
        number = DEFAULT_PAUSE if not args else _number(args[0])
        if number is None:
            return None
        return float(min(max(number, 0.0), MAX_PAUSE))
    return None


def _number(text):
    try:
        value = float(text)
    except ValueError:
        return None
    return value if value == value and abs(value) != float("inf") else None


def _add_punctuation_pauses(glyphs):
    for index in range(len(glyphs) - 1):
        nxt = glyphs[index + 1]
        if nxt.char not in " \n" or nxt.delay == 0 and nxt.char != "\n":
            continue  # only before a space/line break, and not inside [instant] text
        char = glyphs[index].char
        if char in ".!?":
            nxt.delay += SENTENCE_PAUSE
        elif char == ",":
            nxt.delay += COMMA_PAUSE
