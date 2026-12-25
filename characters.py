"""Your characters: who you play as. This is the part that goes with you everywhere -
name, bio, look, voice and portraits. What a character has done in each world is in saves.py.

    characters, problems = list_characters()
    kris = new_character("Kris", bio="Quiet.")   # then save_character(kris)
    delete_character(kris)                       # its saves go too

Each character is a folder, so it can be zipped and shared as one thing:

UserData/characters/Kris (3fa9c21b)/
    character.json       {"format": 2, "id": "3fa9c21b07de", "name": "Kris", "bio": "Quiet.",
                          "sprite": "player", "voice": "default", "portrait": "neutral",
                          "created": ..., "last_played": ...}
    look.json + its .png     the character's own look (optional; "sprite": ":own")
    voice.wav or voice.ogg   its own voice (optional; "voice": ":own")
    portraits/               its portraits: one .png per expression (optional)

The id is random and never changes, so a character can be renamed (folder and all)
without losing their saves. "sprite" is a look from the library (sprites.py: UserData/
sprites or Assets/Sprites) or ":own"; "voice" likewise. "portrait" is the expression
they usually wear (portraits.py). Characters from before step 11a (a single .json in
UserData/characters) are moved into folders the first time the list is read.
"""
import json
import os
import re
import secrets
import shutil
import stat
import time
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import importer
import soulstates
from abilities import DEFAULT_ELEMENTS, clean_elements, clean_kind
import builtabilities   # (19f.2)
from paths import CHARACTERS_DIR, SAVES_DIR, USER_VOICES_DIR, VOICES_DIR
from saves import read_json, write_json_atomic

FORMAT = 2
MAX_CHARACTERS = 40
MAX_NAME = 20
MAX_BIO = 200
MAX_FILE_BYTES = 64 * 1024
DEFAULT_SPRITE = "player"
DEFAULT_VOICE = "default"
OWN = ":own"            # "sprite"/"voice": the one in the character's own folder
FILE: Any = "character.json"

_ID = re.compile(r"[0-9a-f]{12}")
_ASSET = re.compile(r"[A-Za-z0-9_-]{1,64}")
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)
SHARED_EXTENSIONS = {".json", ".png", ".wav", ".ogg", ".txt"}
MAX_IMPORT_FILES = 100
MAX_IMPORT_FILE = 4 * 1024 * 1024
MAX_IMPORT_TOTAL = 16 * 1024 * 1024
EXPORTS_DIR = CHARACTERS_DIR.parent / "exports"


class CharacterImportError(Exception):
    """Why a character couldn't be imported (for the player to read)."""


@dataclass
class Character:
    id: str
    name: str
    bio: str = ""
    sprite: str = DEFAULT_SPRITE
    voice: str = DEFAULT_VOICE
    created: float = 0.0
    last_played: float = 0.0
    portrait: str = ""          # the usual expression ("" = the first one)
    spells: list = field(default_factory=list)   # spells they know (battle.SPELLS), up to 4
    attacks: list = field(default_factory=list)  # patterns they attack with in battles between players, up to 4
    # ("rain": the game's or the world's; "@spiral": your own)
    folder: Path | None = None         # where it lives (None until saved)
    soul: str = "red"           # (19a) the SOUL's colour: one of soulstates.NAMES, or "#rrggbb"
    kind: str = "human"         # (19f.1) "human" or "monster" (abilities.py): what they can do in battles
    elements: tuple = DEFAULT_ELEMENTS   # a monster's two elements (kept while they're human)
    built: dict | None = None          # (19f.2) the ability built for a SOUL of their own colour (builtabilities.py;
    # kept while it's one of the seven), or None: the starter

    def to_dict(self):
        return {"format": FORMAT, "id": self.id, "name": self.name, "bio": self.bio,
                "sprite": self.sprite, "voice": self.voice, "portrait": self.portrait,
                "spells": list(self.spells), "attacks": list(self.attacks), "created": self.created, "last_played": self.last_played,
                "soul": self.soul, "kind": self.kind, "elements": list(self.elements),
                **({"built": self.built} if self.built else {})}

    @property
    def portraits_dir(self):
        return self.folder / "portraits" if self.folder is not None else None

    def own_look_file(self):
        """The character's own look (its .json), or None."""
        path = self.folder / "look.json" if self.folder is not None else None
        return path if path is not None and path.is_file() else None

    def own_voice_file(self):
        if self.folder is None:
            return None
        return next((self.folder / f"voice{ext}" for ext in (".wav", ".ogg")
                     if (self.folder / f"voice{ext}").is_file()), None)


def copy_own_look(character, json_path):
    """Give a character its own copy of a look (its .json and .png, in the character's folder),
    keeping the look's fingerprint. Raises OSError or ValueError."""
    json_path = Path(json_path)
    raw = json_path.read_bytes()
    data = json.loads(raw)
    image = data.get("image", json_path.stem + ".png") if isinstance(data, dict) else ""
    picture = json_path.with_name(str(image)).read_bytes()
    character.folder.mkdir(parents=True, exist_ok=True)
    for old in character.folder.glob("look.*"):
        if old.is_file():
            old.unlink()
    (character.folder / (image if "image" in data else "look.png")).write_bytes(picture)
    (character.folder / "look.json").write_bytes(raw)


def list_characters():
    """(characters, problems): every readable character, most recently played first."""
    characters, problems = [], []
    if not CHARACTERS_DIR.is_dir():
        return characters, problems
    problems += _move_old_files()
    seen = set()
    folder: Path
    for folder in sorted(p for p in CHARACTERS_DIR.iterdir() if p.is_dir()
                         and not p.name.startswith("."))[:MAX_CHARACTERS * 2]:
        path = folder / FILE
        if not path.is_file():
            continue
        try:
            character = _from_dict(read_json(path, MAX_FILE_BYTES))
        except (OSError, ValueError) as err:
            problems.append(f"characters/{folder.name} couldn't be read ({err}), so it's skipped")
            continue
        if character.id in seen:
            problems.append(f"characters/{folder.name} is a copy of another character (same id), "
                            "so it's skipped")
            continue
        seen.add(character.id)
        character.folder = folder
        characters.append(character)
    characters.sort(key=lambda c: (c.last_played, c.created), reverse=True)
    return characters, problems


def new_character(name, bio="", sprite=DEFAULT_SPRITE, voice=DEFAULT_VOICE):
    """A new character (not saved yet). The name should come from check_name()."""
    return Character(secrets.token_hex(6), name, clean_text(bio, MAX_BIO), sprite, voice,
                     created=time.time())


def folder_name(character):
    """'Kris (3fa9c21b)': readable, and two Krises don't clash."""
    name = _UNSAFE.sub("_", character.name).strip().rstrip(".") or "Character"
    if _RESERVED.fullmatch(name):
        name = "_" + name
    return f"{name} ({character.id[:8]})"


def save_character(character):
    """Write the character's file (making its folder, or renaming it after a new name).
    Raises OSError if it can't."""
    if not _ID.fullmatch(character.id):
        raise OSError("bad character id")
    wanted = CHARACTERS_DIR / folder_name(character)
    if character.folder is None:
        folder = wanted if not wanted.exists() else CHARACTERS_DIR / f"{wanted.name} {secrets.token_hex(2)}"
        folder.mkdir(parents=True, exist_ok=True)
        character.folder = folder
    elif character.folder.name != wanted.name and not wanted.exists():
        try:   # renamed: the folder follows (if Windows allows it right now)
            os.replace(character.folder, wanted)
            character.folder = wanted
        except OSError:
            pass
    write_json_atomic(character.folder / FILE, character.to_dict())


def delete_character(character):
    """Delete a character (its folder) and every save they have. Raises OSError if it can't."""
    if not _ID.fullmatch(character.id):
        raise OSError("bad character id")
    saves = SAVES_DIR / character.id
    if saves.is_dir() and saves.resolve().parent == SAVES_DIR.resolve():
        shutil.rmtree(saves)
    folder = character.folder
    if folder is not None and folder.is_dir() and folder.resolve().parent == CHARACTERS_DIR.resolve():
        remove_tree(folder)


def remove_tree(path):
    def make_writable(func, target, _exc):   # Windows refuses to delete read-only files
        os.chmod(target, stat.S_IWRITE)
        func(target)
    shutil.rmtree(path, onexc=make_writable)


def _move_old_files():
    """Characters saved before step 11a were one .json each: give each its folder."""
    problems: list = []
    path: Path
    for path in sorted(CHARACTERS_DIR.glob("*.json")):
        try:
            character = _from_dict(read_json(path, MAX_FILE_BYTES), path.stem)
            save_character(character)
            path.unlink()
        except (OSError, ValueError) as err:
            problems.append(f"characters/{path.name} couldn't be moved into a folder ({err})")
    return problems


def mark_played(character):
    """Note that the character was just played (they move to the top of the list)."""
    character.last_played = time.time()
    try:
        save_character(character)
    except OSError as err:
        print(f"[characters] Couldn't update {character.name}: {err}")


def check_name(name, characters, editing=None):
    """(clean name, problem or None). Names must be 1-20 characters and not already
    used by another of your characters (ignoring case)."""
    name = " ".join(clean_text(name, MAX_NAME * 4).split())
    if not name:
        return name, "Your character needs a name."
    if len(name) > MAX_NAME:
        return name, f"Names can be up to {MAX_NAME} characters."
    for other in characters:
        if other is not editing and other.id != getattr(editing, "id", None) \
                and other.name.casefold() == name.casefold():
            return name, f"You already have a character called {other.name}."
    return name, None


def clean_text(text, limit):
    """Drop control characters (keeping line breaks out of everything) and cut to length."""
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in str(text))
    return text.strip()[:limit]


def available_voices():
    """Voice names: yours (UserData/voices) and built-in ones, "default" first."""
    names = {p.stem for folder in (USER_VOICES_DIR, VOICES_DIR) if folder.is_dir()
             for p in folder.glob("*.*")
             if p.suffix.lower() in (".wav", ".ogg") and _ASSET.fullmatch(p.stem)}
    return sorted(names, key=lambda n: (n != DEFAULT_VOICE, n)) or [DEFAULT_VOICE]


def _from_dict(data, file_id=None):
    """A Character from character.json (or an old <id>.json, whose name must match)."""
    if not isinstance(data, dict):
        raise ValueError("it isn't a JSON object")
    if type(data.get("format")) is not int or data["format"] > FORMAT:
        raise ValueError("it was made by a newer version of the game")
    character_id = data.get("id")
    if not isinstance(character_id, str) or not _ID.fullmatch(character_id):
        raise ValueError("it has no valid id")
    if file_id is not None and character_id != file_id:
        raise ValueError("its id doesn't match its file name")
    name = data.get("name")
    if not isinstance(name, str) or not " ".join(clean_text(name, MAX_NAME).split()):
        raise ValueError("it has no name")
    character = Character(character_id, " ".join(clean_text(name, MAX_NAME).split()))
    if isinstance(data.get("bio"), str):
        character.bio = clean_text(data["bio"], MAX_BIO)
    for key in ("sprite", "voice"):
        value = data.get(key)
        if isinstance(value, str) and (_ASSET.fullmatch(value) or value == OWN):
            setattr(character, key, value)
    if isinstance(data.get("portrait"), str) and _ASSET.fullmatch(data["portrait"]):
        character.portrait = data["portrait"]
    character.soul = soulstates.clean(data.get("soul"))   # (19a; older characters: red)
    character.kind = clean_kind(data.get("kind"))         # (19f.1; older characters: human)
    character.elements = clean_elements(data.get("elements"))
    character.built = builtabilities.clean(data.get("built"))   # (19f.2)
    if isinstance(data.get("spells"), list):
        character.spells = [s for s in data["spells"] if isinstance(s, str) and _ASSET.fullmatch(s)][:4]
    if isinstance(data.get("attacks"), list):
        character.attacks = [a for a in data["attacks"] if isinstance(a, str)   # ("@id": one of your own patterns)
                             and _ASSET.fullmatch(a[1:] if a.startswith("@") else a)][:4]
    for key in ("created", "last_played"):
        value = data.get(key)
        if not isinstance(value, bool) and isinstance(value, (int, float)) and 0 <= value < 1e11:
            setattr(character, key, float(value))
    return character


# --- Export and import ---

def export_character(character, folder=EXPORTS_DIR):
    """Zip the character's folder (name, bio, its own look, voice and portraits) to
    <folder>/<Name (id)>.zip. Returns the path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{folder_name(character)}.zip"
    temp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("character"))   # (17b: what it is)
        path: Path
        for path in sorted(character.folder.rglob("*")):
            rel = path.relative_to(character.folder).as_posix()
            if path.is_file() and path.suffix.lower() in SHARED_EXTENSIONS and not any(
                    part.startswith(".") for part in rel.split("/")):
                archive.write(path, f"{folder_name(character)}/{rel}")
    os.replace(temp, target)
    return target


@dataclass
class PendingCharacter:
    """A character that has been checked and copied aside, waiting for commit() or cancel()."""
    character: Character
    staging: Path
    existing: Any = None     # one you already have with the same id
    changed: float = 0.0           # when the imported one was last changed
    existing_changed: float = 0.0

    def commit(self, keep_both=False):
        """Put it in place. keep_both: as a separate character with a new id (no progress);
        otherwise it replaces the existing one (keeping its progress). Returns it."""
        if not self.staging.is_dir():
            raise CharacterImportError("This import was already finished or cancelled.")
        character = self.character
        others, _ = list_characters()
        if self.existing is not None and not keep_both:
            others = [c for c in others if c.id != character.id]
        elif keep_both or any(c.id == character.id for c in others):
            character.id = secrets.token_hex(6)
            character.created = time.time()
            character.last_played = 0.0
        if self.existing is None or keep_both:
            if len(others) >= MAX_CHARACTERS:
                raise CharacterImportError(f"You already have {MAX_CHARACTERS} characters, the most "
                                           "there can be. Delete one first.")
        character.name = _free_name(character.name, others)
        retired: Any = None
        old: Any = self.existing
        if not keep_both and old and old.folder is not None:
            retired = CHARACTERS_DIR / f".replaced-{secrets.token_hex(4)}"
            os.replace(old.folder, retired)
        character.folder = self.staging
        try:
            save_character(character)      # writes character.json, renames the folder into place
            if character.folder == self.staging:   # (the rename can't happen inside save if taken)
                target = CHARACTERS_DIR / folder_name(character)
                if target.exists():
                    target = CHARACTERS_DIR / f"{target.name} {secrets.token_hex(2)}"
                os.replace(self.staging, target)
                character.folder = target
        except OSError as err:
            if retired is not None:
                os.replace(retired, old.folder)
            raise CharacterImportError(f"Couldn't put the character in place ({err}).") from None
        if retired is not None:
            remove_tree(retired)
        return character

    def cancel(self):
        if self.staging.is_dir():
            remove_tree(self.staging)


def prepare_character_import(source):
    """Check a character's .zip (or folder) and copy it aside. Raises CharacterImportError.
    Characters come from other people, so only their own kind of files are let in."""
    source = Path(source)
    if not source.exists():
        raise CharacterImportError(f"Couldn't find {source}.")
    archive = None
    try:
        if source.is_dir():
            files: Any = [(p.relative_to(source).as_posix(), p, p.stat().st_size, p.stat().st_mtime)
                          for p in source.rglob("*") if p.is_file()]
            opener = _open_file
        elif source.suffix.lower() == ".zip" and zipfile.is_zipfile(source):
            archive = zipfile.ZipFile(source)
            files = _zip_members(archive)
            opener = archive.open
        else:
            raise CharacterImportError("Choose a character's .zip file (made with Export).")
        files = [f for f in files if not any(part.startswith(".") or part.lower() in
                                             ("thumbs.db", "desktop.ini", "__macosx")
                                             for part in f[0].split("/"))]
        tops = [rel for rel, *_ in files if PurePosixPath(rel).name == FILE and rel.count("/") <= 1]
        if len(tops) != 1:
            raise CharacterImportError("That isn't a character: it needs exactly one character.json "
                                       "(at the top, or in one folder).")
        prefix = tops[0][:-len(FILE)]
        files = [(rel[len(prefix):], src, size, mtime) for rel, src, size, mtime in files
                 if rel.startswith(prefix)]
        _check_files(files)
        CHARACTERS_DIR.mkdir(parents=True, exist_ok=True)
        staging = CHARACTERS_DIR / f".importing-{secrets.token_hex(4)}"
        staging.mkdir()
        try:
            total = 0
            for rel, src, size, _mtime in files:
                target = staging.joinpath(*rel.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                written = 0
                with opener(src) as fin, open(target, "wb") as fout:
                    while chunk := fin.read(1 << 16):
                        written += len(chunk)
                        total += len(chunk)
                        if written > size or written > MAX_IMPORT_FILE or total > MAX_IMPORT_TOTAL:
                            raise CharacterImportError(f"'{rel}' unpacks to more than it claims. "
                                                       "This file isn't safe to import.")
                        fout.write(chunk)
            try:
                character = _from_dict(read_json(staging / FILE, MAX_FILE_BYTES))
            except (OSError, ValueError) as err:
                raise CharacterImportError(f"Its character.json can't be read ({err}).") from None
        except BaseException:
            remove_tree(staging)
            raise
    except (OSError, zipfile.BadZipFile) as err:
        raise CharacterImportError(f"Couldn't read it ({err}).") from None
    finally:
        if archive is not None:
            archive.close()
    changed = max([character.last_played, character.created]
                  + [mtime for rel, _s, _z, mtime in files if rel == FILE])
    existing: Any = next((c for c in list_characters()[0] if c.id == character.id), None)
    existing_changed: Any = 0.0
    if existing is not None:
        existing_changed = max(existing.last_played, existing.created,
                               (existing.folder / FILE).stat().st_mtime)
    return PendingCharacter(character, staging, existing, changed, existing_changed)


def _open_file(path):
    return open(path, "rb")


def _zip_members(archive):
    files = []
    for member in archive.infolist():
        name = member.filename.replace("\\", "/")
        parts = [p for p in name.split("/") if p not in ("", ".")]
        if name.startswith("/") or (len(name) > 1 and name[1] == ":") or ".." in parts:
            raise CharacterImportError(f"'{name}' in the .zip tries to write outside the character's "
                                       "folder. This file isn't safe to import.")
        if member.is_dir():
            continue
        if member.flag_bits & 0x1:
            raise CharacterImportError("The .zip is password-protected.")
        if stat.S_ISLNK(member.external_attr >> 16):
            raise CharacterImportError(f"'{name}' in the .zip is a link, which isn't allowed.")
        files.append(("/".join(parts), member, member.file_size,
                      time.mktime(member.date_time + (0, 0, -1))))
    return files


def _check_files(files):
    if len(files) > MAX_IMPORT_FILES:
        raise CharacterImportError(f"Too many files ({len(files)}; a character can have {MAX_IMPORT_FILES}).")
    total, seen = 0, set()
    for rel, _src, size, _mtime in files:
        if rel.lower() in seen:
            raise CharacterImportError(f"Two files are called '{rel}'.")
        seen.add(rel.lower())
        for part in rel.split("/"):
            if _UNSAFE.search(part) or _RESERVED.fullmatch(part) or part.endswith((" ", ".")) or len(part) > 100:
                raise CharacterImportError(f"'{rel}' has a name Windows can't store.")
        if PurePosixPath(rel).suffix.lower() not in SHARED_EXTENSIONS:
            raise CharacterImportError(f"'{rel}' isn't allowed: characters can only hold .json, .png, "
                                       ".wav, .ogg and .txt files.")
        if size > MAX_IMPORT_FILE:
            raise CharacterImportError(f"'{rel}' is too large (over {MAX_IMPORT_FILE >> 20} MB).")
        total += size
    if total > MAX_IMPORT_TOTAL:
        raise CharacterImportError(f"The character is too large (over {MAX_IMPORT_TOTAL >> 20} MB).")


def _free_name(name, others):
    """`name`, or "name (2)", "(3)"... if one of the others already has it."""
    taken = {c.name.casefold() for c in others}
    if name.casefold() not in taken:
        return name
    n = 2
    while True:
        suffix = f" ({n})"
        candidate = name[:MAX_NAME - len(suffix)] + suffix
        if candidate.casefold() not in taken:
            return candidate
        n += 1
