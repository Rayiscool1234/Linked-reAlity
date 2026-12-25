"""(17c) Sharing finished looks: a look's .png and .json, as a .zip (made with Export in
the look gallery, or by hand), a folder, or the .json dropped with its .png beside it.

    pending = prepare_look_import(path)     # LookShareError (why not), or a PendingLook
    pending.taken                           # True: you have a look with that name already
    look_id = install(pending, replace=True)        # or replace=False: Keep both (name_2)
    path = export_look(json_path)           # UserData/exports/<id>.zip

What comes in is checked the way the game checks any look (sprites.load_sheet: the frames,
the image's size) before anything lands in UserData/sprites, and a .zip is read with the
same checks as every import (patternlib.safe_members, read_member). A look named like a
built-in one comes in as <name>_yours, so it doesn't hide the built-in look.
"""
import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import importer
import patternlib
from characters import EXPORTS_DIR
from importer import is_look
from paths import SPRITES_DIR, USER_DIR, USER_SPRITES_DIR
from sprites import MAX_IMAGE_BYTES, MAX_JSON_BYTES, SpriteError, load_sheet

_ZIP_FILES = 40


class LookShareError(Exception):
    """A look that can't be imported or exported (the message says why)."""


@dataclass
class PendingLook:
    look_id: str          # the name it will have in your looks
    title: str            # its name, as shown
    data: bytes           # the .json, as it came (rewritten only when it named another image)
    image: bytes          # the .png
    warnings: list
    taken: bool           # you have a look with this name already


def _clean_id(stem):
    base = "".join(c if c.isalnum() or c in "_-" else "_" for c in stem.lower()).strip("_")[:58] or "look"
    if (SPRITES_DIR / f"{base}.json").exists():
        base = f"{base}_yours"
    return base


def prepare_look_import(path):
    """Read and check a shared look. Raises LookShareError."""
    path = Path(path)
    if path.is_dir():
        json_bytes, image_bytes, stem = _from_folder(path)
    elif path.suffix.lower() == ".zip":
        json_bytes, image_bytes, stem = _from_zip(path)
    elif path.suffix.lower() == ".json":
        json_bytes, image_bytes, stem = _from_json(path)
    else:
        raise LookShareError("A look comes as a .zip, a folder, or its .json with its .png beside it.")
    try:
        data = json.loads(json_bytes)
    except ValueError:
        raise LookShareError("The look's .json can't be read.") from None
    if not is_look(data):
        raise LookShareError("That .json isn't a look.")
    if "image" in data:   # (it'll sit beside its .json under the look's own name)
        data.pop("image")
        json_bytes = (json.dumps(data, indent=4) + "\n").encode("utf-8")
    look_id = _clean_id(stem)
    warnings = _check(look_id, json_bytes, image_bytes)
    title = data.get("name") if isinstance(data.get("name"), str) and data.get("name").strip() else \
        look_id.replace("_", " ").title()
    taken = (USER_SPRITES_DIR / f"{look_id}.json").exists() or (USER_SPRITES_DIR / f"{look_id}.png").exists()
    return PendingLook(look_id, title.strip()[:30], json_bytes, image_bytes, warnings, taken)


def _check(look_id, json_bytes, image_bytes):
    """The game's own checks, on a copy in a scratch folder. Returns its small problems."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=".look-check-", dir=USER_DIR))
    try:
        (scratch / f"{look_id}.json").write_bytes(json_bytes)
        (scratch / f"{look_id}.png").write_bytes(image_bytes)
        try:
            _sheet, warnings = load_sheet(scratch / f"{look_id}.json")
        except SpriteError as err:
            raise LookShareError(f"That look can't be used: {str(err).split(': ', 1)[-1]}") from None
        return warnings
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _image_name(json_bytes, stem):
    try:
        data = json.loads(json_bytes)
    except ValueError:
        raise LookShareError("The look's .json can't be read.") from None
    name = data.get("image", f"{stem}.png") if isinstance(data, dict) else f"{stem}.png"
    if not isinstance(name, str) or "/" in name or "\\" in name or not name.lower().endswith(".png"):
        raise LookShareError("The look's .json names a picture that isn't a .png beside it.")
    return name


def _from_json(path):
    if path.stat().st_size > MAX_JSON_BYTES:
        raise LookShareError("That look's .json is too large.")
    json_bytes = path.read_bytes()
    image = path.with_name(_image_name(json_bytes, path.stem))
    if not image.is_file():
        raise LookShareError(f"Its picture, {image.name}, isn't beside it. Put the .json and the .png together "
                             "(in a .zip or a folder) and import that.")
    if image.stat().st_size > MAX_IMAGE_BYTES:
        raise LookShareError("That look's picture is too large (over 16 MB).")
    return json_bytes, image.read_bytes(), path.stem


def _look_json_in(names, read):
    """The look's .json among names (at the top or one folder down): (name, bytes)."""
    found = []
    for name in names:
        if not name.lower().endswith(".json") or name.count("/") > 1:
            continue
        data = read(name, MAX_JSON_BYTES)
        try:
            if is_look(json.loads(data)):
                found.append((name, data))
        except ValueError:
            continue
    if not found:
        raise LookShareError("There's no look in it (a look is a .json and its .png).")
    if len(found) > 1:
        raise LookShareError("There's more than one look in it: share them one at a time.")
    return found[0]


def _from_folder(path):
    files = [p for p in path.iterdir() if p.is_file() and not p.name.startswith(".")]
    subs = [p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")]
    names = {p.name: p for p in files}
    if not any(n.lower().endswith(".json") for n in names) and len(subs) == 1:
        names = {f"{subs[0].name}/{p.name}": p for p in subs[0].iterdir() if p.is_file()
                 and not p.name.startswith(".")}

    def read(its_name, limit):
        file = names[its_name]
        if file.stat().st_size > limit:
            raise LookShareError(f"{file.name} is too large.")
        return file.read_bytes()
    name, json_bytes = _look_json_in(list(names), read)
    folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""
    stem = PurePosixPath(name).stem
    image = folder + _image_name(json_bytes, stem)
    if image not in names:
        raise LookShareError(f"Its picture, {PurePosixPath(image).name}, isn't beside its .json.")
    return json_bytes, read(image, MAX_IMAGE_BYTES), stem


def _from_zip(path):
    try:
        with zipfile.ZipFile(path) as archive:
            members = {name: member for member, name, parts, suffix
                       in patternlib.safe_members(archive, LookShareError, max_files=_ZIP_FILES)}

            def read(name, limit):
                return patternlib.read_member(archive, members[name], limit, LookShareError)
            name, json_bytes = _look_json_in(list(members), read)
            folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""
            stem = PurePosixPath(name).stem
            image = folder + _image_name(json_bytes, stem)
            if image not in members:
                raise LookShareError(f"Its picture, {PurePosixPath(image).name}, isn't in the .zip beside its .json.")
            return json_bytes, read(image, MAX_IMAGE_BYTES), stem
    except zipfile.BadZipFile as err:
        raise LookShareError(f"That .zip file is damaged ({err}).") from None


def install(pending, replace):
    """Put it in your looks. replace=False when the name's taken: Keep both (name_2...).
    Returns the look's name. Raises OSError."""
    look_id = pending.look_id
    if pending.taken and not replace:
        n = 2
        while (USER_SPRITES_DIR / f"{look_id}_{n}.json").exists() or (USER_SPRITES_DIR / f"{look_id}_{n}.png").exists():
            n += 1
        look_id = f"{look_id}_{n}"
    USER_SPRITES_DIR.mkdir(parents=True, exist_ok=True)
    for suffix, data in ((".png", pending.image), (".json", pending.data)):   # (the .json last: it's what's listed)
        temp = USER_SPRITES_DIR / f"{look_id}{suffix}.tmp"
        temp.write_bytes(data)
        temp.replace(USER_SPRITES_DIR / f"{look_id}{suffix}")
    return look_id


def export_look(json_path, folder=EXPORTS_DIR):
    """One of your looks as a .zip to send (with the label the one Import knows it by).
    Returns the .zip's path. Raises LookShareError or OSError."""
    json_path = Path(json_path)
    json_bytes = json_path.read_bytes()
    image = json_path.with_name(_image_name(json_bytes, json_path.stem))
    if not image.is_file():
        raise LookShareError(f"Its picture, {image.name}, is missing.")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{json_path.stem}.zip"
    part = out.with_name(out.name + ".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("look"))
        archive.writestr(json_path.name, json_bytes)
        archive.writestr(image.name, image.read_bytes())
    part.replace(out)
    return out
