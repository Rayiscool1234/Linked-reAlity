"""(18c) Portrait sets of your own (Create > Portraits): a group of faces, one picture per
expression, kept in UserData/portraits/<id>/ (the faces as <expression>.png, their order
in order.json and the set's name in set.json), the same layout as a character's own
portraits folder (portraits.py reads both). A character picks a set and it's copied into
the character, so it travels to servers; a character's faces can be saved as a set.

    sets = list_sets()                         # [PortraitSet], by name
    one = new_set("Kris", [("neutral", png_bytes), ...])
    rename_set(one, "Kris (dark)"); delete_set(one)
    save_face(one, "happy", png_bytes); rename_face(one, "happy", "glad"); move_face(one, "glad", -1)
    remove_face(one, "glad")
    path = export_set(one)                     # a .zip with the label "portraits" (to share)
    one = install_set(zip_path)                # from a .zip (Import, the library)
    copy_to_character(one, character); from_faces(faces, "Susie")   # faces: a character's own, or a look's
    pictures = read_pictures(path)             # a folder, a .zip or one .png: [(name, bytes)]
"""
import io
import json
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from importer import LABEL, label
from paths import USER_DIR
from portraits import FIRST, MAX_FACE_BYTES, MAX_FACE_SIZE, MAX_FACES, load_portraits

SETS_DIR = USER_DIR / "portraits"
EXPORTS = USER_DIR / "exports"
MAX_NAME = 30
_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SLUG = re.compile(r"[^a-z0-9-]+")


class PortraitError(Exception):
    """Why not, in words."""


@dataclass
class PortraitSet:
    id: str
    name: str
    folder: Path
    faces: list = field(default_factory=list)   # expression names, in order

    @property
    def count(self):
        return len(self.faces)


def face_name(text):
    """An expression's name as a file name: letters, digits, - and _. (20.5a fix 3) A - stays: "no_hat-happy"
    is the face happy of a look's form no_hat (lookfaces.py)."""
    name = _SLUG.sub("_", str(text).strip().lower()).strip("_-")[:64]
    return name or "face"


def load_set(folder):
    folder = Path(folder)
    faces = load_portraits(folder)
    try:
        info = json.loads((folder / "set.json").read_text(encoding="utf-8"))
        name = str(info.get("name") or "").strip() if isinstance(info, dict) else ""
    except (OSError, ValueError):
        name = ""
    return PortraitSet(folder.name, name[:MAX_NAME] or folder.name.replace("_", " ").title(), folder,
                       list(faces.names) if faces else [])


def list_sets():
    if not SETS_DIR.is_dir():
        return []
    found: Any = sorted(SETS_DIR.iterdir())
    sets = [load_set(f) for f in found if f.is_dir() and _NAME.fullmatch(f.name)]
    return sorted(sets, key=lambda s: s.name.lower())


def _free_id(name):
    base = face_name(name)[:40] or "faces"
    final, n = base, 2
    while (SETS_DIR / final).exists():
        final, n = f"{base}_{n}", n + 1
    return final


def _write_info(one):
    (one.folder / "set.json").write_text(json.dumps({"name": one.name}) + "\n", encoding="utf-8")
    (one.folder / "order.json").write_text(json.dumps(one.faces) + "\n", encoding="utf-8")


def _check_picture(name, data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
        raise PortraitError(f"{name}: faces are .png pictures.")
    if len(data) > MAX_FACE_BYTES:
        raise PortraitError(f"{name} is larger than {MAX_FACE_BYTES >> 10} KB.")
    w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if w > MAX_FACE_SIZE or h > MAX_FACE_SIZE or w < 1 or h < 1:
        raise PortraitError(f"{name} is {w}x{h}: faces can be up to {MAX_FACE_SIZE}x{MAX_FACE_SIZE}.")


def new_set(name, pictures):
    """A new set from [(expression, png bytes)]. Raises PortraitError."""
    name = " ".join(str(name).split())[:MAX_NAME] or "My faces"
    if not pictures:
        raise PortraitError("A set needs at least one face.")
    if len(pictures) > MAX_FACES:
        raise PortraitError(f"A set can have up to {MAX_FACES} faces.")
    faces = []
    for face, data in pictures:
        _check_picture(face, data)
        face = face_name(face)
        while face in faces:
            face = face_name(f"{face}_2")
        faces.append(face)
    SETS_DIR.mkdir(parents=True, exist_ok=True)
    folder = SETS_DIR / _free_id(name)
    folder.mkdir()
    for face, (_old, data) in zip(faces, pictures):
        (folder / f"{face}.png").write_bytes(data)
    one = PortraitSet(folder.name, name, folder, faces)
    _write_info(one)
    return load_set(folder)


def rename_set(one, name):
    one.name = " ".join(str(name).split())[:MAX_NAME] or one.name
    _write_info(one)


def delete_set(one):
    shutil.rmtree(one.folder)


def save_face(one, face, data):
    """A face drawn or brought in (png bytes): replaces one with that name, or is added."""
    _check_picture(face, data)
    if face not in one.faces:
        face = face_name(face)
    if face not in one.faces:
        if len(one.faces) >= MAX_FACES:
            raise PortraitError(f"A set can have up to {MAX_FACES} faces.")
        one.faces.append(face)
    (one.folder / f"{face}.png").write_bytes(data)
    _write_info(one)
    return face


def rename_face(one, old, new):
    new = face_name(new)
    if new == old:
        return old
    if new in one.faces:
        raise PortraitError(f"The set has a face called {new} already.")
    (one.folder / f"{old}.png").rename(one.folder / f"{new}.png")
    one.faces[one.faces.index(old)] = new
    _write_info(one)
    return new


def move_face(one, face, step):
    i = one.faces.index(face)
    j = max(0, min(len(one.faces) - 1, i + step))
    one.faces.insert(j, one.faces.pop(i))
    _write_info(one)


def remove_face(one, face):
    if len(one.faces) <= 1:
        raise PortraitError("A set needs at least one face: delete the set instead.")
    (one.folder / f"{face}.png").unlink(missing_ok=True)
    one.faces.remove(face)
    _write_info(one)


# --- Bringing faces in, and sharing ---

def read_pictures(path):
    """[(expression, png bytes)] from a folder of .png faces, a .zip of them, or one .png."""
    path = Path(path)
    found = []
    if path.is_dir():
        for p in sorted(path.iterdir(), key=lambda q: q.name.lower()):
            if p.suffix.lower() == ".png" and p.is_file():
                if p.stat().st_size > MAX_FACE_BYTES:
                    raise PortraitError(f"{p.name} is larger than {MAX_FACE_BYTES >> 10} KB.")
                found.append((p.stem, p.read_bytes()))
    elif path.suffix.lower() == ".png":
        found.append((path.stem, path.read_bytes()))
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = [i for i in archive.infolist() if not i.is_dir() and i.filename.lower().endswith(".png")
                     and not any(part.startswith(".") or part == "__MACOSX" for part in PurePosixPath(i.filename).parts)]
            for info in sorted(names, key=lambda i: i.filename.lower())[:MAX_FACES + 1]:
                if info.file_size > MAX_FACE_BYTES:
                    raise PortraitError(f"{info.filename} is larger than {MAX_FACE_BYTES >> 10} KB.")
                found.append((PurePosixPath(info.filename).stem, archive.read(info)))
    else:
        raise PortraitError("Faces come as .png pictures: a folder of them, a .zip, or one.")
    if not found:
        raise PortraitError("There are no .png faces there.")
    found.sort(key=lambda f: (f[0].lower() not in FIRST, f[0].lower()))   # (as characters' faces: neutral first)
    if len(found) > MAX_FACES:
        raise PortraitError(f"That's more than {MAX_FACES} faces.")
    return found


def export_bytes(one):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(LABEL, label("portraits"))
        archive.writestr("set.json", json.dumps({"name": one.name}) + "\n")
        archive.writestr("order.json", json.dumps(one.faces) + "\n")
        for face in one.faces:
            archive.writestr(f"{face}.png", (one.folder / f"{face}.png").read_bytes())
    return out.getvalue()


def export_set(one, folder=EXPORTS):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{one.id} faces.zip"
    target.write_bytes(export_bytes(one))
    return target


def install_set(path):
    """A portrait set's .zip (made with Export, or from the library), as a new set of yours."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = {i.filename: i for i in archive.infolist() if not i.is_dir()}
            name, order = "", []
            if "set.json" in names:
                info = json.loads(archive.read(names["set.json"]).decode("utf-8"))
                name = str(info.get("name", "")) if isinstance(info, dict) else ""
            if "order.json" in names:
                order = json.loads(archive.read(names["order.json"]).decode("utf-8"))
                order = [str(o) for o in order] if isinstance(order, list) else []
    except (zipfile.BadZipFile, OSError, ValueError, UnicodeDecodeError) as err:
        raise PortraitError(f"That .zip can't be read ({err}).") from None
    pictures = read_pictures(path)
    by_name = dict(pictures)
    ordered = [(n, by_name[n]) for n in order if n in by_name] + [(n, d) for n, d in pictures if n not in order]
    return new_set(name or Path(path).stem, ordered)


def copy_to_character(one, character):
    """The set's faces become the character's own (replacing the faces it had)."""
    target = character.portraits_dir
    target.mkdir(parents=True, exist_ok=True)
    for old in target.glob("*.png"):
        old.unlink()
    for face in one.faces:
        shutil.copy2(one.folder / f"{face}.png", target / f"{face}.png")
    (target / "order.json").write_text(json.dumps(one.faces) + "\n", encoding="utf-8")


def clear_character(character):
    """(19f.1.5) The character's own faces go (their look's show again, if it has any)."""
    folder = character.portraits_dir
    if folder is None or not folder.is_dir():
        return
    for old in list(folder.glob("*.png")) + [folder / "order.json"]:
        if old.is_file():
            old.unlink()


def from_faces(faces, name):
    """A new set with these faces (portraits.PortraitSet: a character's own, or, 20.5a fix 3, the ones a look
    brings)."""
    if faces is None:
        raise PortraitError("There are no faces to save.")
    return new_set(name, [(n, Path(faces.paths[n]).read_bytes()) for n in faces.names])
