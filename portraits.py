"""Portraits: a character's faces, one image per expression, shown in chat (step 11b)
beside speech bubbles and in the Deltarune-style box.

    faces = load_portraits(character.portraits_dir)    # None if there are none
    faces.names            # ["neutral", "happy", ...] in order
    faces.surface("happy") # a pygame Surface
    faces.fingerprint      # what server rules and sharing go by

A set is a folder of .png files, each named after its expression (neutral.png,
happy.png...). An optional order.json (["neutral", "happy", ...]) sets the order;
otherwise "neutral" (or "normal") comes first and the rest follow A-Z. The fingerprint
is made from the names and pixels, so re-saving a file doesn't change it.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field

import pygame

MAX_FACES = 64               # (19f.1.5: was 32; a look's forms can each have their own faces)
MAX_FACE_BYTES = 256 * 1024
MAX_FACE_SIZE = 512          # pixels, each way
SHARE_LIMIT = 256 * 1024     # bytes: bigger sets work for you but aren't sent to others
FIRST = ("neutral", "normal", "default")

_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass
class PortraitSet:
    folder: object
    names: list = field(default_factory=list)
    paths: dict = field(default_factory=dict)
    fingerprint: str | None = None
    problems: list = field(default_factory=list)   # faces left out, and why
    total_bytes: int = 0
    _surfaces: dict = field(default_factory=dict, repr=False)

    @property
    def shareable(self):
        return self.total_bytes <= SHARE_LIMIT

    def surface(self, name):
        """The face for an expression (the first one if there's no such expression)."""
        if name not in self.paths:
            name = self.names[0]
        if name not in self._surfaces:
            self._surfaces[name] = pygame.image.load(str(self.paths[name])).convert_alpha()
        return self._surfaces[name]

    def pick(self, name):
        """The expression to use: `name` if the set has it, else the first."""
        return name if name in self.paths else self.names[0]

    # (19f.1.5) A look's own faces can differ from form to form (lookfaces.LookFaces); a plain set's don't

    def for_form(self, form):
        return self

    def same(self, name, form):
        return self.pick(name)

    def label(self, name, full=False):
        """An expression's name, as shown."""
        return str(name).replace("_", " ")


def load_portraits(folder):
    """The portrait set in `folder`, or None if it has no usable faces."""
    if folder is None or not folder.is_dir():
        return None
    found = {}
    problems = []
    for path in sorted(folder.glob("*.png"), key=lambda p: p.name.lower()):
        if not _NAME.fullmatch(path.stem):
            problems.append(f"{path.name}: name it with letters, digits, - or _ only")
            continue
        if len(found) >= MAX_FACES:
            problems.append(f"only the first {MAX_FACES} faces are used")
            break
        found[path.stem] = path
    order = _order(folder, found, problems)
    faces = PortraitSet(folder)
    digest = hashlib.sha256(b"portraits1\0")
    for name in order:
        path = found[name]
        try:
            size = path.stat().st_size
            if size > MAX_FACE_BYTES:
                raise ValueError(f"larger than {MAX_FACE_BYTES >> 10} KB")
            image = pygame.image.load(str(path))
            w, h = image.get_size()
            if w > MAX_FACE_SIZE or h > MAX_FACE_SIZE:
                raise ValueError(f"{w}x{h} is bigger than {MAX_FACE_SIZE}x{MAX_FACE_SIZE}")
        except (OSError, ValueError, pygame.error) as err:
            problems.append(f"{path.name}: {err}")
            continue
        faces.names.append(name)
        faces.paths[name] = path
        faces.total_bytes += size
        digest.update(f"{name}\0{w}x{h}\0".encode())
        to_bytes = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
        digest.update(to_bytes(image, "RGBA"))
    if not faces.names:
        return None
    faces.fingerprint = digest.hexdigest()
    faces.problems = problems
    return faces


def _order(folder, found, problems):
    names = sorted(found, key=lambda n: (n.lower() not in FIRST, n.lower()))
    path = folder / "order.json"
    if not path.is_file():
        return names
    try:
        wanted = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(wanted, list):
            raise ValueError("it must be a list of names")
    except (OSError, ValueError) as err:
        problems.append(f"order.json couldn't be used ({err})")
        return names
    first = [n for n in dict.fromkeys(str(w) for w in wanted) if n in found]
    return first + [n for n in names if n not in first]
