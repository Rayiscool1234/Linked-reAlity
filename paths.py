"""Every folder and file path the game uses, in one place.

Paths are anchored to this file's location, not the current working
directory, so the game behaves the same wherever it is launched from.
Keep this file next to main.py.

A release (release/build_release.py, made with PyInstaller) has no .py files: there
the folders are next to Linked Reality.exe instead (on a Mac, inside Linked Reality.app).

(18a fix 1) Where your data is kept (USER_DIR), so every version of the game finds it:
    a test copy (THIS_IS_A_TEST_COPY beside the game)   its own UserData/, always (the
                                                        tests delete it as they run)
    a UserData folder beside the game                   that one, as before 18a fix 1
                                                        (your own folders, or one copied in)
    otherwise                                           one folder for the whole computer:
        Windows  %APPDATA%\\Linked Reality
        Mac      ~/Library/Application Support/Linked Reality
        Linux    ~/.local/share/linked-reality (or $XDG_DATA_HOME/linked-reality)
The environment variable LINKED_REALITY_DATA picks another folder (in a test copy, only
one inside the copy). DATA_KIND says which it is: "test", "beside", "shared" or "chosen";
DATA_FRESH is True when the folder didn't exist before this start.
"""
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    if sys.platform == "darwin":   # (18a fix 1: a Mac app keeps the game's files inside itself)
        BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:   # (a release: Assets, Fonts, Worlds and UserData sit beside the .exe)
        BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

# Files that ship with the game
ASSETS_DIR = BASE_DIR / "Assets"
FONTS_DIR = BASE_DIR / "Fonts"
MUSIC_DIR = ASSETS_DIR / "Audio" / "Music"
SFX_DIR = ASSETS_DIR / "Audio" / "SFX"
VOICES_DIR = ASSETS_DIR / "Audio" / "Voices"   # text blips for dialogue
FACES_DIR = ASSETS_DIR / "Faces"               # dialogue portraits any world can use
SPRITES_DIR = ASSETS_DIR / "Sprites"
OBJECTS_DIR = ASSETS_DIR / "Objects"   # the game's looks for things in rooms (16c: the chest)
BUILTIN_WORLDS_DIR = BASE_DIR / "Worlds"   # worlds that ship with the game

TEST_MARK = "THIS_IS_A_TEST_COPY"
BESIDE_DIR = BASE_DIR / "UserData"      # UserData beside the game (always, before 18a fix 1)
MAC_APP = getattr(sys, "frozen", False) and sys.platform == "darwin"


def shared_data_dir(platform=None, environ=None, home=None):
    """The one folder for the whole computer that every version uses."""
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    home = Path(home) if home is not None else Path.home()
    if platform == "win32":
        base = Path(environ["APPDATA"]) if environ.get("APPDATA") else home / "AppData" / "Roaming"
        return base / "Linked Reality"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Linked Reality"
    base = Path(environ["XDG_DATA_HOME"]) if environ.get("XDG_DATA_HOME") else home / ".local" / "share"
    return base / "linked-reality"


def choose_data_dir(base_dir=BASE_DIR, environ=None, platform=None, home=None, mac_app=MAC_APP):
    """(folder, kind): where this copy of the game keeps your data (see the top of this file)."""
    environ = os.environ if environ is None else environ
    base_dir = Path(base_dir)
    beside = base_dir / "UserData"
    test_copy = (base_dir / TEST_MARK).exists()
    chosen = environ.get("LINKED_REALITY_DATA")
    if chosen:
        chosen = Path(chosen).expanduser().resolve()
        if not test_copy or chosen.is_relative_to(base_dir.resolve()):
            return chosen, "chosen"
    if test_copy:
        return beside, "test"
    if beside.is_dir() and not mac_app:
        return beside, "beside"
    return shared_data_dir(platform, environ, home), "shared"


USER_DIR, DATA_KIND = choose_data_dir()
DATA_FRESH = not USER_DIR.exists()

# Everything the game writes lives under USER_DIR
SETTINGS_FILE = USER_DIR / "settings.json"
SAVES_DIR = USER_DIR / "saves"      # player progress, per character and world
CHARACTERS_DIR = USER_DIR / "characters"  # who you play as
USER_SPRITES_DIR = USER_DIR / "sprites"    # your own looks (a .png + .json each)
USER_VOICES_DIR = USER_DIR / "voices"      # your own voices (.wav or .ogg)
USER_MUSIC_DIR = USER_DIR / "music"        # (19f.1.6) your own menu.ogg, battle.ogg... instead of the game's
WORLDS_DIR = USER_DIR / "worlds"    # imported community worlds


def ensure_user_dirs():
    """Create UserData/ and its subfolders if they are missing."""
    for folder in (USER_DIR, SAVES_DIR, WORLDS_DIR, CHARACTERS_DIR, USER_SPRITES_DIR,
                   USER_VOICES_DIR, USER_MUSIC_DIR):
        folder.mkdir(parents=True, exist_ok=True)
