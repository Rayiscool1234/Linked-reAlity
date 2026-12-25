"""Progress: where each character is and what they've done, one file per world.

    progress = load_progress(character_id, world_id)   # None if they've never been there
    write_progress(character_id, world_id, progress)

UserData/saves/<character id>/<world id>.json
{
    "format": 1, "world": "sandbox", "world_version": "1.0",
    "saved_at": 1794989300.0, "play_time": 754.2,
    "room": "vault", "x": 150.0, "y": 92.0, "facing": "up",
    "state": { ...GameState.to_dict(): flags, items, stats, equipment... }
}
Files are written atomically (a crash leaves the old save or the new one, never half
of one). A save that can't be read is renamed to <world>.json.bak and reported, and
the character starts that world fresh; nothing in a save is trusted without checking.

Online (step 10), the server keeps this progress instead of your own computer.
"""
import contextlib
import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

from paths import SAVES_DIR

FORMAT = 1
MAX_FILE_BYTES = 2 * 1024 * 1024
FACINGS = ("down", "up", "left", "right")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class SaveError(Exception):
    """A save couldn't be read or written. The message says what happened."""


@dataclass
class Progress:
    room: str
    x: float
    y: float
    facing: str = "down"
    state: dict = field(default_factory=dict)
    play_time: float = 0.0
    saved_at: float = 0.0
    world_version: str = ""

    @property
    def lv(self):
        """The LV in this save, for menus (without loading the whole state)."""
        stats: Any = self.state.get("stats") if isinstance(self.state.get("stats"), dict) else {}
        lv = stats.get("lv")
        return lv if type(lv) is int and lv >= 1 else 1


def save_path(character_id, world_id):
    if not _ID.fullmatch(str(character_id)) or not _ID.fullmatch(str(world_id)):
        raise SaveError("bad character or world id")
    return SAVES_DIR / character_id / f"{world_id}.json"


def load_progress(character_id, world_id, repair=True):
    """The character's progress in a world, or None if they've never saved there.
    Raises SaveError if the file is unreadable; with repair=True (when actually
    playing) it's moved to .bak first, so the world can start fresh."""
    path = save_path(character_id, world_id)
    if not path.exists():
        return None
    try:
        data = read_json(path, MAX_FILE_BYTES)
        return progress_from_dict(data)
    except (OSError, ValueError) as err:
        if not repair:
            raise SaveError(f"The save couldn't be read ({err})") from None
        backup = path.with_name(path.name + ".bak")
        with contextlib.suppress(OSError):
            os.replace(path, backup)
        raise SaveError(f"The save couldn't be read ({err}). It was kept as {backup.name} "
                        "and this world starts fresh.") from None


def write_progress(character_id, world_id, progress, world_version=""):
    """Save progress. Raises SaveError if it can't be written."""
    progress.saved_at = time.time()
    data = {"format": FORMAT, "world": world_id, "world_version": world_version,
            "saved_at": progress.saved_at, "play_time": round(progress.play_time, 1),
            "room": progress.room, "x": progress.x, "y": progress.y, "facing": progress.facing,
            "state": progress.state}
    try:
        write_json_atomic(save_path(character_id, world_id), data)
    except (OSError, TypeError, ValueError) as err:
        raise SaveError(f"Couldn't save ({err})") from None


def progress_from_dict(data):
    """A Progress from saved data (a file, or a server's message). Raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("it isn't a JSON object")
    if type(data.get("format")) is not int or data["format"] > FORMAT:
        raise ValueError("it was made by a newer version of the game")
    room = data.get("room")
    if not isinstance(room, str) or not _ID.fullmatch(room):
        raise ValueError("it has no valid room")
    x: Any
    y: Any
    x, y = data.get("x"), data.get("y")
    for value in (x, y):
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or abs(value) > 1_000_000:
            raise ValueError("it has no valid position")
    state = data.get("state")
    if not isinstance(state, dict):
        raise ValueError("it has no game state")
    facing: Any = data.get("facing") if data.get("facing") in FACINGS else "down"
    play_time = data.get("play_time")
    if isinstance(play_time, bool) or not isinstance(play_time, (int, float)) \
            or not math.isfinite(play_time) or play_time < 0:
        play_time = 0.0
    saved_at = data.get("saved_at")
    if isinstance(saved_at, bool) or not isinstance(saved_at, (int, float)) or not math.isfinite(saved_at):
        saved_at = 0.0
    version: Any = data.get("world_version") if isinstance(data.get("world_version"), str) else ""
    return Progress(room, float(x), float(y), facing, state, float(play_time), float(saved_at),
                    version[:40])


# --- JSON files, safely ---

def read_json(path, max_bytes):
    """Read a JSON file. Raises OSError or ValueError (bad JSON, too big)."""
    if path.stat().st_size > max_bytes:
        raise ValueError("the file is too large")
    return json.loads(path.read_bytes())  # bytes in, so a UTF-8 BOM is fine


def write_json_atomic(path, data):
    """Write JSON so a crash leaves either the old file or the new one. Raises OSError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        with contextlib.suppress(OSError):
            tmp_path.unlink()


def time_ago(timestamp, now=None):
    """'just now', '5 min ago', '3 hours ago', '2 days ago'..."""
    seconds = (now if now is not None else time.time()) - timestamp
    if timestamp <= 0:
        return "never"
    if seconds < 60:
        return "just now"
    for size, unit in ((86400 * 365, "year"), (86400 * 30, "month"), (86400, "day"),
                       (3600, "hour"), (60, "min")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'s' if count > 1 and unit != 'min' else ''} ago"
    return "just now"


def play_time_text(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d} min"
