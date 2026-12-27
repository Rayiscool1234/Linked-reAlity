"""Loading, validating and saving UserData/settings.json.

Settings are a plain dict. Typical use:

    settings = load_settings()                  # once, at startup
    set_setting(settings, "fullscreen", True)   # change one value and save it

A missing, corrupt or unwritable file never crashes the game.
"""
import contextlib
import json
import math
import os

from paths import SETTINGS_FILE, ensure_user_dirs

SETTINGS_VERSION = 1

DEFAULTS = {
    "version": SETTINGS_VERSION,
    "master": 1.0,      # volumes run from 0.0 to 1.0
    "music": 0.7,
    "sfx": 0.8,
    "muted": False,
    "fullscreen": False,
    "dev_world": "",    # id of the world the hidden dev button loads ("" = none)
    "last_character": "",  # id of the character picked last time (picked first next time)
    "host_name": "",       # the Host screen remembers these
    "host_port": 7777,
    "show_on_lan": True,
    "join_address": "",    # the Join screen's last typed address
    "master_mode": "auto",     # (19e fix 2) the master server: "auto" (found by itself: masterfind.py), "own" or "off"
    "master_server": "",       # your own master server's address (join codes, the online list, the library)
    "master_found": "",        # (19e fix 2) the last address Automatic found, for when it can't look
    "list_publicly": False,
    "open_router_port": False,   # UPnP while hosting (turned on after a warning)
    "chat_boxes": False,   # show every IC chat line as a Deltarune-style box, not a bubble
    "chat_logs": False,    # keep a copy of chat in UserData/chatlogs/
    "word_filter": False,  # star out words on UserData/wordfilter.txt in chat (wordfilter.py)
    "party_invites": "everyone",   # (20a) who may invite you to a party: "everyone" or "nobody"
    "fight_requests": "everyone",   # (20.5a) who may challenge you to a serious fight: "everyone" or "nobody"
    "fight_crew": True,             # (20.5c) your companions fight along when you're attacked in a marked room
    "trade_requests": "everyone",   # (16e) who may ask you to trade: "everyone" or "nobody"
    "last_import_world": "",       # (17b) the world the one Import put something into last ("world:<id>")
    "pens": [],                    # (18b) the sprite maker's saved pens: [[size, "square" or "round"], ...]
    "library_name": "",            # (18c) the name you share things in the library under
    "soul_hints": True,            # (19a) a line above the bullet box saying what a SOUL state does
    "colour_numbers": True,        # (19d) damage numbers in the attacker's SOUL colour (white when off)
    "animations": True,            # (19d fix 1) menus slide and fade, the heart glides... (off: they just appear)
}

VOLUME_KEYS = ("master", "music", "sfx")


def load_settings():
    """Return the settings dict, creating or repairing the file as needed."""
    try:
        ensure_user_dirs()
    except OSError as err:
        print(f"[settings] Cannot create the UserData folder ({err}). "
              "Using defaults; nothing will be saved.")
        return dict(DEFAULTS)

    if not SETTINGS_FILE.exists():
        return _write_defaults()

    try:
        raw = SETTINGS_FILE.read_bytes()
    except OSError as err:
        print(f"[settings] Cannot read {SETTINGS_FILE.name} ({err}). "
              "Using defaults for this session.")
        return dict(DEFAULTS)

    try:
        loaded = json.loads(raw)  # bytes in, so a UTF-8 BOM (e.g. from Notepad) is fine
        if not isinstance(loaded, dict):
            raise ValueError("the top level must be a JSON object")
    except ValueError as err:  # bad JSON, bad encoding, or wrong top level
        print(f"[settings] {SETTINGS_FILE.name} is unreadable ({err}). "
              "Moving it to .bak and starting fresh.")
        _move_aside(SETTINGS_FILE)
        return _write_defaults()

    settings = _clean(loaded)
    if settings != loaded:  # keys were missing or invalid, so store a complete file
        save_settings(settings)
    return settings


def save_settings(settings):
    """Write settings to disk atomically. Returns True on success, never raises."""
    tmp_path = SETTINGS_FILE.with_name(f"{SETTINGS_FILE.name}.{os.getpid()}.tmp")
    try:
        ensure_user_dirs()
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=4, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        # Atomic swap: a crash can leave the old file or the new one, never half a file
        os.replace(tmp_path, SETTINGS_FILE)
        return True
    except (OSError, TypeError, ValueError) as err:
        print(f"[settings] Could not save {SETTINGS_FILE.name}: {err}")
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        return False


def set_setting(settings, key, value, save=True):
    """Change one setting and save, but only if the value actually changed.

    save=False changes it in memory only, for live previews such as a slider
    being dragged. Call save_settings() once the change is final.
    """
    if key not in DEFAULTS:
        raise KeyError(f"Unknown setting: {key!r}")
    value = _coerce(key, value)
    if settings.get(key) != value:
        settings[key] = value
        if save:
            save_settings(settings)


# --- Helpers (internal) ---
def _write_defaults():
    settings = dict(DEFAULTS)
    save_settings(settings)
    return settings


def _move_aside(path):
    """Rename a broken file to <name>.bak so nothing is lost (replaces an older .bak)."""
    backup = path.with_name(path.name + ".bak")
    try:
        os.replace(path, backup)
    except OSError as err:
        print(f"[settings] Could not back up {path.name}: {err}")


def _clean(loaded):
    """Layer loaded values over the defaults, replacing anything invalid.

    Keys this version doesn't know about are kept untouched.
    """
    cleaned = dict(loaded)
    for key, default in DEFAULTS.items():
        cleaned[key] = _coerce(key, loaded.get(key, default))
    # (19e fix 2) From before Automatic: an address that was typed in stays in use
    if "master_mode" not in loaded and cleaned["master_server"].strip():
        cleaned["master_mode"] = "own"
    # Future format changes: upgrade old files here, based on loaded.get("version")
    cleaned["version"] = SETTINGS_VERSION
    return cleaned


def _coerce(key, value):
    """Return value if it is valid for this setting, otherwise the default."""
    default = DEFAULTS[key]

    if isinstance(default, bool):
        return value if isinstance(value, bool) else default

    if key in ("trade_requests", "party_invites", "fight_requests"):
        return value if value in ("everyone", "nobody") else default
    if key == "master_mode":
        return value if value in ("auto", "own", "off") else default
    if key == "pens":   # (18b: a new list each time, so DEFAULTS' own is never changed)
        from pixellib import clean_pens
        return clean_pens(value)
    if isinstance(default, str):
        return value if isinstance(value, str) else default

    # Numbers. bool is a subclass of int, so rule it out first.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    if key in VOLUME_KEYS:
        return float(min(1.0, max(0.0, value)))
    return value