"""Every folder and file path the game uses, in one place.

Paths are anchored to this file's location, not the current working
directory, so the game behaves the same wherever it is launched from.
Keep this file next to main.py.

A release (release/build_release.py, made with PyInstaller) has no .py files: there
the folders are next to Linked Reality.exe instead.
"""
import sys
from pathlib import Path

if getattr(sys, "frozen", False):   # (a release: Assets, Fonts, Worlds and UserData sit beside the .exe)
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

# Everything the game writes lives under UserData/
USER_DIR = BASE_DIR / "UserData"
SETTINGS_FILE = USER_DIR / "settings.json"
SAVES_DIR = USER_DIR / "saves"      # player progress, per character and world
CHARACTERS_DIR = USER_DIR / "characters"  # who you play as
USER_SPRITES_DIR = USER_DIR / "sprites"    # your own looks (a .png + .json each)
USER_VOICES_DIR = USER_DIR / "voices"      # your own voices (.wav or .ogg)
WORLDS_DIR = USER_DIR / "worlds"    # imported community worlds


def ensure_user_dirs():
    """Create UserData/ and its subfolders if they are missing."""
    for folder in (USER_DIR, SAVES_DIR, WORLDS_DIR, CHARACTERS_DIR, USER_SPRITES_DIR,
                   USER_VOICES_DIR):
        folder.mkdir(parents=True, exist_ok=True)
