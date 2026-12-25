"""Character assets: the looks and voices characters wear, their fingerprints, and the
rules a world (or, from step 10.5, a server) can set for them.

    looks, voices = list_looks(), list_voices()       # Asset objects, broken ones included
    checker = Checker(rule, world_root)
    verdict = checker.check(character)                # .status: "ok", "stand_in", "blocked"

Where they come from
    Looks:   UserData/sprites/ (yours) and Assets/Sprites/ (built in) - see sprites.py
    Voices:  UserData/voices/ (yours) and Assets/Audio/Voices/ (built in): .wav or .ogg
    One of yours with a built-in's name replaces it.

Fingerprints
    Each look and voice has a fingerprint: a SHA-256 of what it actually is. For a look,
    that's its JSON (key order and spacing don't matter) and the pixels of its image (not
    the file's bytes, so re-saving a PNG doesn't change it). For a .wav voice, the sound
    itself; for an .ogg, the file. Names can be faked, fingerprints can't, so rules use them.
    sprite_tool.py --fingerprint prints one, and the look gallery can copy it.

Rules, e.g. in a world's manifest.json:
    "characters": {
        "looks": "world",               "any" (default), "approved" or "world"
        "approved_looks": ["<64-character fingerprint>", ...],
        "voices": "any",                the same three choices
        "approved_voices": [...],
        "not_allowed": "stand_in",      or "block": what happens to a character whose look
                                        or voice isn't allowed
        "stand_in_look": "uniform",     worn instead (from the world's looks/ folder, or
        "stand_in_voice": "default"     a built-in); voices from voices/ or built-in
    }
"world" allows only the looks in the world's looks/ folder (or voices in voices/),
matched by fingerprint, so a copy of an allowed look counts too. A stand-in only applies
in that world; the character itself never changes.
Portraits (portraits.py) have their own setting: "portraits": "any" (default),
"approved" (with "approved_portraits") or "none". Portraits that aren't allowed are
simply not shown; they never stop anyone joining.

A character's own look, voice and portraits live in its folder (characters.py); the
character_look / character_voice / character_portraits functions find them. (19f.1.5) A
character without portraits of its own has the faces inside its look (lookfaces.py).
"""
import hashlib
import json
import re
import wave
from dataclasses import dataclass, field
from typing import Any

import pygame

from characters import OWN
from lookfaces import faces_of
from paths import SPRITES_DIR, USER_SPRITES_DIR, USER_VOICES_DIR, VOICES_DIR
from portraits import load_portraits
from sprites import SpriteError, load_sheet

LOOK: Any
LOOK, VOICE, PORTRAITS = "look", "voice", "portraits"
VOICE_EXTENSIONS = (".wav", ".ogg")
MAX_VOICE_BYTES = 2 * 1024 * 1024
MAX_ASSETS = 500
MAX_APPROVED = 5000
MODES = ("any", "approved", "world")
PORTRAIT_MODES = ("any", "approved", "none")
OUTCOMES = ("stand_in", "block")
RULE_KEYS = ("looks", "approved_looks", "voices", "approved_voices", "not_allowed",
             "stand_in_look", "stand_in_voice", "portraits", "approved_portraits")

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")


@dataclass
class Asset:
    kind: str                 # LOOK or VOICE
    name: str                 # the file name without its extension (what characters store)
    title: str                # what's shown
    source: str               # "builtin", "yours" or "world"
    path: object              # the .json (looks) or the sound file (voices)
    fingerprint: str | None = None
    problem: str | None = None       # why it can't be used, if it can't
    warnings: list = field(default_factory=list)   # small problems that don't stop it
    world: str | None = None         # (19f.1.5) a world's look: which world it's from (worldlooks.py)

    @property
    def usable(self):
        return self.problem is None

    @property
    def short(self):
        return self.fingerprint[:12] if self.fingerprint else "-"


SOURCE_NAMES = {"builtin": "Built-in", "yours": "Yours", "world": "This world's",
                "character": "Their own"}


# --- Fingerprints ---

_fingerprints = {}   # (path, mtime, size, ...) -> fingerprint


def look_fingerprint(json_path):
    """The look's fingerprint. Raises SpriteError if its files can't be read."""
    try:
        data = json.loads(json_path.read_bytes())
        image_name = data.get("image", json_path.stem + ".png") if isinstance(data, dict) else ""
        image_path = json_path.with_name(str(image_name))
        stamp = (str(json_path), json_path.stat().st_mtime, str(image_path), image_path.stat().st_mtime)
    except (OSError, ValueError) as err:
        raise SpriteError(f"{json_path.name}: can't be read ({err})") from None
    if stamp not in _fingerprints:
        try:
            image = pygame.image.load(str(image_path))
        except pygame.error as err:
            raise SpriteError(f"{image_path.name}: can't be loaded ({err})") from None
        digest = hashlib.sha256(b"look1\0")
        digest.update(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())
        w, h = image.get_size()
        digest.update(f"\0{w}x{h}\0".encode())
        digest.update(_pixels(image))
        _fingerprints[stamp] = digest.hexdigest()
    return _fingerprints[stamp]


def voice_fingerprint(path):
    """The voice's fingerprint. Raises OSError if the file can't be read."""
    stat = path.stat()
    stamp = (str(path), stat.st_mtime, stat.st_size)
    if stamp not in _fingerprints:
        if stat.st_size > MAX_VOICE_BYTES:
            raise OSError("the file is larger than 2 MB")
        digest = hashlib.sha256(b"voice1\0")
        try:
            if path.suffix.lower() != ".wav":
                raise wave.Error("not a wav")
            with wave.open(str(path), "rb") as sound:
                params = (sound.getnchannels(), sound.getsampwidth(), sound.getframerate())
                frames = sound.readframes(sound.getnframes())
            digest.update(f"wav{params}\0".encode() + frames)
        except (wave.Error, EOFError):
            digest.update(b"raw\0" + path.read_bytes())
        _fingerprints[stamp] = digest.hexdigest()
    return _fingerprints[stamp]


def _pixels(image):
    to_bytes = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
    return to_bytes(image, "RGBA")


# --- Catalogs ---

def list_looks():
    """Every look you can wear: yours first (A-Z), then built-in ones. Broken looks are
    included with `problem` set, so menus can say what's wrong."""
    return _merge(_looks_in(USER_SPRITES_DIR, "yours"), _looks_in(SPRITES_DIR, "builtin"))


def list_voices():
    return _merge(_voices_in(USER_VOICES_DIR, "yours"), _voices_in(VOICES_DIR, "builtin"))


def world_assets(root, kind):
    """A world's own looks (looks/ folder) or voices (voices/ folder)."""
    if root is None:
        return []
    if kind == LOOK:
        return _looks_in(root / "looks", "world")
    return _voices_in(root / "voices", "world")


def find(assets, name):
    return next((a for a in assets if a.name == name), None)


def _merge(yours, builtin):
    names = {a.name for a in yours}
    return yours + [a for a in builtin if a.name not in names]


def _looks_in(folder, source):
    if not folder.is_dir():
        return []
    return [look_asset(path, source)
            for path in sorted(folder.glob("*.json"), key=lambda p: p.stem.lower())[:MAX_ASSETS]
            if _ID.fullmatch(path.stem)]


def look_asset(path, source, name=None):
    """An Asset for the look whose .json is at `path` (problem set if it's broken)."""
    name = name or path.stem
    title = "Their own look" if name == OWN else name.replace("_", " ").title()
    asset = Asset(LOOK, name, title, source, path)
    try:
        sheet, asset.warnings = load_sheet(path)
        asset.title = sheet.name or asset.title
        asset.fingerprint = look_fingerprint(path)
    except SpriteError as err:
        asset.problem = str(err)
    return asset


def voice_asset(path, source, name=None):
    name = name or path.stem
    title = "Their own voice" if name == OWN else name.replace("_", " ").title()
    asset = Asset(VOICE, name, title, source, path)
    try:
        asset.fingerprint = voice_fingerprint(path)
    except OSError as err:
        asset.problem = f"{path.name}: can't be used ({err})"
    return asset


# --- A character's own ---

def character_look(character):
    """The look a character wears (its own, or one from the library); None if missing."""
    if character.sprite == OWN:
        path = character.own_look_file()
        return look_asset(path, "character", OWN) if path is not None else None
    return find(list_looks(), character.sprite)


def character_voice(character):
    if character.voice == OWN:
        path = character.own_voice_file()
        return voice_asset(path, "character", OWN) if path is not None else None
    return find(list_voices(), character.voice)


def character_portraits(character, limit=None):
    """The character's portrait set (portraits.PortraitSet), or None: its own faces, else (19f.1.5)
    the ones its look brings (lookfaces.py). limit: at most this many of a look's."""
    own = load_portraits(character.portraits_dir)
    if own is not None:
        return own
    look = character_look(character)
    return faces_of(look.path, limit) if look is not None and look.usable else None


def _voices_in(folder, source):
    if not folder.is_dir():
        return []
    found, seen = [], set()
    for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if path.suffix.lower() not in VOICE_EXTENSIONS or not _ID.fullmatch(path.stem):
            continue
        if path.stem in seen or len(found) >= MAX_ASSETS:
            continue
        seen.add(path.stem)
        found.append(voice_asset(path, source))
    return found


# --- Rules ---

@dataclass
class AssetRule:
    looks: str = "any"
    approved_looks: frozenset = frozenset()
    voices: str = "any"
    approved_voices: frozenset = frozenset()
    not_allowed: str = "stand_in"
    stand_in_look: str = "player"
    stand_in_voice: str = "default"
    portraits: str = "any"
    approved_portraits: frozenset = frozenset()

    @property
    def open(self):
        return self.looks == "any" and self.voices == "any" and self.portraits == "any"


ANYTHING_GOES = AssetRule()


def parse_rule(raw, where="characters"):
    """(AssetRule, problems). A mistake falls back to the open default for that part."""
    if raw is None:
        return ANYTHING_GOES, []
    if not isinstance(raw, dict):
        return ANYTHING_GOES, [f"{where}: must be an object"]   # (what it can hold: the top of this file)
    problems = [f"{where}: unknown setting \"{key}\"" for key in raw if key not in RULE_KEYS]
    values = {}
    for kind in ("looks", "voices"):
        mode = raw.get(kind, "any")
        if mode not in MODES:
            problems.append(f"{where}: \"{kind}\" must be one of {', '.join(MODES)}")
            mode = "any"
        values[kind] = mode
        approved = raw.get(f"approved_{kind}", [])
        good = set()
        if not isinstance(approved, list):
            problems.append(f"{where}: \"approved_{kind}\" must be a list of fingerprints")
            approved = []
        for entry in approved[:MAX_APPROVED]:
            value = entry.lower() if isinstance(entry, str) else entry
            if isinstance(value, str) and _FINGERPRINT.fullmatch(value):
                good.add(value)
            else:
                problems.append(f"{where}: {str(entry)[:20]!r} in \"approved_{kind}\" isn't a "
                                "fingerprint (64 letters and digits, from the look gallery)")
        values[f"approved_{kind}"] = frozenset(good)
        if mode == "approved" and not good:
            problems.append(f"{where}: \"{kind}\" is \"approved\" but nothing is approved")
    mode = raw.get("portraits", "any")
    if mode not in PORTRAIT_MODES:
        problems.append(f"{where}: \"portraits\" must be one of {', '.join(PORTRAIT_MODES)}")
        mode = "any"
    values["portraits"] = mode
    approved = raw.get("approved_portraits", [])
    if not isinstance(approved, list):
        problems.append(f"{where}: \"approved_portraits\" must be a list of fingerprints")
        approved = []
    good = {e.lower() for e in approved[:MAX_APPROVED] if isinstance(e, str) and _FINGERPRINT.fullmatch(e.lower())}
    if len(good) < len(approved[:MAX_APPROVED]):
        problems.append(f"{where}: some of \"approved_portraits\" aren't fingerprints")
    values["approved_portraits"] = frozenset(good)
    outcome = raw.get("not_allowed", "stand_in")
    if outcome not in OUTCOMES:
        problems.append(f"{where}: \"not_allowed\" must be \"stand_in\" or \"block\"")
        outcome = "stand_in"
    values["not_allowed"] = outcome
    for key, default in (("stand_in_look", "player"), ("stand_in_voice", "default")):
        value = raw.get(key, default)
        if not isinstance(value, str) or not _ID.fullmatch(value):
            problems.append(f"{where}: \"{key}\" must be a look or voice name")
            value = default
        values[key] = value
    return AssetRule(**values), problems


@dataclass
class Verdict:
    status: str                  # "ok", "stand_in" or "blocked"
    look: Asset | None = None           # what to wear here (None: the character's own, as named)
    voice: Asset | None = None
    reasons: list = field(default_factory=list)
    portraits: object = None     # the portraits shown here (None: none)

    @property
    def message(self):
        return " ".join(self.reasons)


class Checker:
    """Answers "may this look / voice / character be used here?" for one rule."""

    def __init__(self, rule=ANYTHING_GOES, world_root=None):
        self.rule = rule
        self.root = world_root
        self.world_looks = world_assets(world_root, LOOK)
        self.world_voices = world_assets(world_root, VOICE)

    @property
    def open(self):
        return self.rule.open

    def allows(self, asset):
        """Is this look or voice allowed? (A missing or broken one isn't, unless anything goes.)"""
        if asset is None:
            return False
        looks = asset.kind == LOOK
        mode = self.rule.looks if looks else self.rule.voices
        if mode == "any":
            return True
        if asset.fingerprint is None or asset.problem:
            return False
        return self.allows_print(asset.kind, asset.fingerprint)

    def allows_print(self, kind, fingerprint):
        """Is the look, voice or portrait set with this fingerprint allowed? (What a
        server checks: it only knows the fingerprint a player sends.)"""
        if kind == PORTRAITS:
            mode = self.rule.portraits
            return mode == "any" or (mode == "approved" and fingerprint in self.rule.approved_portraits)
        looks = kind == LOOK
        mode = self.rule.looks if looks else self.rule.voices
        if mode == "any":
            return True
        if not isinstance(fingerprint, str):
            return False
        if mode == "approved":
            return fingerprint in (self.rule.approved_looks if looks else self.rule.approved_voices)
        own = self.world_looks if looks else self.world_voices
        return any(a.fingerprint == fingerprint and a.usable for a in own)

    def stand_in(self, kind: Any):
        """The asset worn instead: the world's own first, then a built-in one."""
        name = self.rule.stand_in_look if kind == LOOK else self.rule.stand_in_voice
        own = self.world_looks if kind == LOOK else self.world_voices
        builtin = [a for a in (list_looks() if kind == LOOK else list_voices())
                   if a.source == "builtin"]
        asset: Any = find(own, name) or find(builtin, name)
        return asset if asset is not None and asset.usable else None

    def problems(self):
        """Mistakes in the rule that only show with the world's files (for World.check)."""
        problems = []
        for kind, label in ((LOOK, "look"), (VOICE, "voice")):
            mode = self.rule.looks if kind == LOOK else self.rule.voices
            own: Any = self.world_looks if kind == LOOK else self.world_voices
            folder = "looks" if kind == LOOK else "voices"
            if mode == "world" and not any(a.usable for a in own):
                problems.append(f"characters: \"{label}s\" is \"world\" but {folder}/ has no "
                                f"usable {label}s")
            if kind == LOOK or mode == "world":   # voices/ also holds the world's NPC voices
                problems += [f"{folder}/{a.path.name}: {a.problem}" for a in own if a.problem]
            if mode != "any" and self.rule.not_allowed == "stand_in" and self.stand_in(kind) is None:
                name = self.rule.stand_in_look if kind == LOOK else self.rule.stand_in_voice
                problems.append(f"characters: the stand-in {label} '{name}' isn't in {folder}/ "
                                "or built in")
        return problems

    def check(self, character):
        """Verdict for a character (characters.Character)."""
        look: Any = character_look(character)
        voice: Any = character_voice(character)
        portraits: Any = character_portraits(character) if hasattr(character, "portraits_dir") else None
        if self.open:
            return Verdict("ok", look, voice, portraits=portraits)
        reasons = []
        look_ok, voice_ok = self.allows(look), self.allows(voice)
        if not look_ok:
            reasons.append(f"The look {_title(look, character.sprite)} isn't allowed here.")
        if not voice_ok:
            reasons.append(f"The voice {_title(voice, character.voice)} isn't allowed here.")
        if portraits is not None and not self.allows_print(PORTRAITS, portraits.fingerprint):
            reasons.append("Their portraits aren't allowed here, so they show without them.")
            portraits = None
        if not look_ok or not voice_ok:
            if self.rule.not_allowed == "block":
                return Verdict("blocked", look, voice, reasons, portraits)
        elif not reasons:
            return Verdict("ok", look, voice, portraits=portraits)
        else:   # only the portraits: they just aren't shown
            return Verdict("stand_in", look, voice, reasons, portraits)
        if not look_ok:
            look = self.stand_in(LOOK)
            reasons.append(f"Here they wear {_title(look, 'a stand-in')} instead.")
        if not voice_ok:
            voice = self.stand_in(VOICE)
            reasons.append(f"Here they use the {_title(voice, 'stand-in')} voice instead.")
        return Verdict("stand_in", look, voice, reasons, portraits)


def _title(asset, fallback):
    return asset.title if asset is not None else f"'{fallback}'"
