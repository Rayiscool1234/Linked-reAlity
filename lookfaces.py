"""(19f.1.5) A look's own faces: portraits kept inside the look itself (its .json and .png), so
a character has them as soon as it wears the look, wherever the look came from (yours, the
library, a world, another player). Nothing to import on the side.

In the look's .json:
    "portraits": {"neutral": [x, y, w, h], "happy": [...], ...}    where each face is in the .png,
                                                                   in the order they're shown
    "sheet_size": [320, 480]                                       how big the sheet above the faces
                                                                   is (Edit only shows that part)
and a form ("forms", sprites.py) can have a "portraits" of its own, or another form's ("portraits":
"no_hat"); one without shows Normal's.
Copies before 19f.1.5 ignore all of it: they see the look as it is, without faces.

    faces = faces_of(json_path)          # a LookFaces (portraits.PortraitSet), or None
    faces.names                          # every form's, in one list: "happy", "no_hat-happy"
    faces.for_form("no_hat").names       # only that form's (what you pick from while in it)
    faces.same("happy", "no_hat")        # "no_hat-happy": the same face in another form
    faces.label("no_hat-happy")          # "happy";  label(name, full=True) -> "No Hat: happy"
    count_in(json_path)                  # how many, without loading any
    read_faces(json_path)                # {form id or None: [(name, Surface)]}
    write_faces(json_path, faces)        # puts them in (replacing the ones it had)
    by_form(portrait_set, form_ids)      # a plain set's faces sorted the same way

One name list for all the forms is what goes online: a face is "no_hat-happy" there, an ordinary
portrait set to every other copy of the game (sharing.py). The set's files are written to
UserData/cache/faces the first time they're needed, and again whenever the look changes.
"""
import copy
import hashlib
import json
import os
import re
import secrets
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pygame

from paths import USER_DIR
from portraits import MAX_FACES, PortraitSet, load_portraits

KEY, SHEET = "portraits", "sheet_size"
BETWEEN: Any = "-"                 # between a form's id and a face's name
CACHE = USER_DIR / "cache" / "faces"
KEEP = 60                     # sets kept in the cache
PER_ROW_WIDTH = 1024          # how wide the rows of faces are in the .png, at most
_FACE = re.compile(r"[A-Za-z0-9_]{1,40}")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass
class LookFaces(PortraitSet):
    """A look's faces: a portrait set that knows which form each face belongs to."""
    by_form: dict = field(default_factory=dict)     # form id (None: Normal) -> [names]
    titles: dict = field(default_factory=dict)      # form id -> its name, as shown
    shared: dict = field(default_factory=dict)      # form id -> the form whose faces it shows

    def for_form(self, form):
        form = self.shared.get(form, form)
        names = self.by_form.get(form) or self.by_form.get(None) or self.names
        if names == self.names:
            return self
        view = copy.copy(self)   # (the same pictures and fingerprint: only fewer to pick from)
        view.names = list(names)
        return view

    def _split(self, name):
        for form in self.by_form:
            if form is not None and str(name).startswith(form + BETWEEN) and name in self.by_form[form]:
                return form, name[len(form) + 1:]
        return None, name

    def label(self, name, full=False):
        form, plain = self._split(name)
        plain = str(plain).replace("_", " ")
        return f"{self.titles.get(form, form)}: {plain}" if full and form is not None else plain

    def same(self, name, form):
        """The face with the same name in `form` (or that form's first)."""
        there = self.for_form(form).names
        if name in there:
            return name
        plain = self._split(name)[1] if name else None
        return next((n for n in there if self._split(n)[1] == plain), there[0])


def faces_in(data, size=None):
    """({form id or None: {name: rect}}, problems) from a look's .json. size: the .png's."""
    found, problems = {}, []

    def take(its_form, its_raw, where):
        if its_raw is None or (its_form is not None and isinstance(its_raw, str)):   # (a form that shows another's: shared_in())
            return
        if not isinstance(its_raw, dict):
            problems.append(f"{where}\"portraits\" must be an object of faces")
            return
        good = {}
        for name, rect in list(its_raw.items())[:MAX_FACES]:
            if not isinstance(name, str) or not _FACE.fullmatch(name):
                problems.append(f"{where}face {str(name)[:20]!r}: names may only use letters, digits and _")
            elif not (isinstance(rect, list) and len(rect) == 4 and all(type(v) is int and v >= 0 for v in rect)
                      and rect[2] > 0 and rect[3] > 0):
                problems.append(f"{where}face '{name}' must be [x, y, w, h]")
            elif size is not None and (rect[0] + rect[2] > size[0] or rect[1] + rect[3] > size[1]):
                problems.append(f"{where}face '{name}' is outside the image")
            else:
                good[name] = tuple(rect)
        if good:
            found[its_form] = good
    if isinstance(data, dict):
        take(None, data.get(KEY), "")
        forms = data.get("forms")
        for form, raw in (forms.items() if isinstance(forms, dict) else ()):
            if isinstance(raw, dict) and isinstance(form, str) and _ID.fullmatch(form):
                take(form, raw.get(KEY), f"form {form!r}: ")
    return found, problems


def shared_in(data):
    """{form id: the form whose faces it shows} ("portraits": "no_hat")."""
    forms = data.get("forms") if isinstance(data, dict) else None
    if not isinstance(forms, dict):
        return {}
    return {form: raw[KEY] for form, raw in forms.items() if isinstance(raw, dict) and isinstance(raw.get(KEY), str)
            and isinstance(forms.get(raw[KEY]), dict) and isinstance(forms[raw[KEY]].get(KEY), dict)}


def _data_and_image(json_path):
    json_path = Path(json_path)
    data = json.loads(json_path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("not a look")
    return data, json_path.with_name(str(data.get("image", json_path.stem + ".png")))


def count_in(json_path):
    """How many faces a look has (0 if it can't be read)."""
    try:
        return sum(len(faces) for faces in faces_in(_data_and_image(json_path)[0])[0].values())
    except (OSError, ValueError):
        return 0


def read_faces(json_path):
    """{form id or None: [(name, Surface)]}: the look's faces as pictures ({} if none, or it can't be read)."""
    try:
        data, image_path = _data_and_image(json_path)
        if not faces_in(data)[0]:
            return {}
        image = pygame.image.load(str(image_path))
    except (OSError, ValueError, pygame.error):
        return {}
    found, _problems = faces_in(data, image.get_size())
    return {form: [(name, image.subsurface(rect).copy()) for name, rect in faces.items()] for form, faces in found.items()}


def sheet_part(json_path, image):
    """A look's picture without the faces under it (for editing)."""
    try:
        data = _data_and_image(json_path)[0]
    except (OSError, ValueError):
        return image
    size = data.get(SHEET)
    w, h = image.get_size()
    if faces_in(data)[0] and isinstance(size, list) and len(size) == 2 and all(type(v) is int for v in size) \
            and 0 < size[0] <= w and 0 < size[1] <= h:
        return image.subsurface((0, 0, size[0], size[1])).copy()
    return image


def join_name(form, name):
    return name if form is None else f"{form}{BETWEEN}{name}"[:64]


def by_form(faces, form_ids: list[str]):
    """{form or None: [(name, Surface)]} from a portrait set: "no_hat-happy" is the face "happy" of the
    form no_hat, if the look has that form (else it's a face of Normal's)."""
    out = {}
    for name in faces.names:
        form = next((f for f in sorted(form_ids, key=len, reverse=True) if name.startswith(f + BETWEEN)), None)
        plain = re.sub(r"[^A-Za-z0-9_]", "_", name[len(form) + 1:] if form is not None else name)[:40] or "face"
        taken = {n for n, _s in out.get(form, [])}
        final, n = plain, 2
        while final in taken:
            final, n = f"{plain}_{n}", n + 1
        out.setdefault(form, []).append((final, faces.surface(name)))
    return out


def put_in(data, image, faces):
    """(the look's .json data, its picture) with these faces under the sheet, instead of any it had.
    faces: {form id or None: [(name, Surface)]}; a form the look doesn't have is left out. A form that
    shows another's faces goes on doing so, unless it's given its own."""
    data = json.loads(json.dumps(data))
    shared = {form: of for form, of in shared_in(data).items() if faces.get(of) and not faces.get(form)}
    forms = data.get("forms") if isinstance(data.get("forms"), dict) else {}
    data.pop(KEY, None)
    data.pop(SHEET, None)
    for form in forms.values():
        if isinstance(form, dict):
            form.pop(KEY, None)
    todo = [(form, name, picture) for form, pictures in faces.items() if form is None or form in forms
            for name, picture in pictures][:MAX_FACES]
    if not todo:
        return data, image
    w, h = image.get_size()
    wide: int = max(w, min(PER_ROW_WIDTH, sum(p.get_width() for _f, _n, p in todo)), max(p.get_width() for _f, _n, p in todo))
    row: int
    x, y, row, spots = 0, h, 0, []
    for form, name, picture in todo:
        pw, ph = picture.get_size()
        if x + pw > wide:
            x, y, row = 0, y + row, 0
        spots.append((form, name, picture, [x, y, pw, ph]))
        x, row = x + pw, max(row, ph)
    out = pygame.Surface((wide, y + row), pygame.SRCALPHA)
    _copy(image, out, (0, 0))
    for form, name, picture, rect in spots:
        _copy(picture, out, rect[:2])
        (data if form is None else forms[form]).setdefault(KEY, {})[name] = rect
    for form, of in shared.items():
        if isinstance(forms[of].get(KEY), dict):
            forms[form][KEY] = of
    data[SHEET] = [w, h]
    return data, out


def _copy(source, target, at):
    """Copy a picture as it is, see-through pixels included."""
    try:
        source = source.convert_alpha()
    except pygame.error:
        pass   # (no window yet)
    target.blit(source, at)


def write_faces(json_path, faces):
    """Put these faces in a look (replacing any it had). Returns how many it has now."""
    data, image_path = _data_and_image(json_path)
    json_path = Path(json_path)
    data, image = put_in(data, sheet_part(json_path, pygame.image.load(str(image_path))), faces)
    save_look(json_path, image_path, data, image)
    return count_in(json_path)


def save_look(json_path, image_path, data, image):
    temp = image_path.with_name(image_path.name + ".tmp")
    with open(temp, "wb") as file:
        pygame.image.save(image, file, image_path.name)
    os.replace(temp, image_path)
    temp = json_path.with_name(json_path.name + ".tmp")
    temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    os.replace(temp, json_path)


# --- As a portrait set (chat, the character editor, servers) ---

_prints = {}   # (path, times, limit) -> the cache folder's name


def faces_of(json_path, limit=None):
    """The look's faces as a portrait set (LookFaces), or None. limit: at most this many, every form
    getting its share (servers before 19f.1.5 take 32)."""
    try:
        data, image_path = _data_and_image(json_path)
        found, _problems = faces_in(data)
        if not found:
            return None
        stamp = (str(json_path), Path(json_path).stat().st_mtime_ns, image_path.stat().st_mtime_ns, limit)
        if stamp not in _prints:
            digest = hashlib.sha256(f"faces1 {limit}\0".encode() + Path(json_path).read_bytes() + b"\0" + image_path.read_bytes())
            _prints[stamp] = digest.hexdigest()[:32]
        folder = CACHE / _prints[stamp]
        if not (folder / "order.json").is_file():
            _unpack(json_path, folder, limit)
        faces = load_portraits(folder)
    except (OSError, ValueError, pygame.error) as err:
        print(f"[looks] {json_path}: its faces couldn't be read ({err})")
        return None
    if faces is None:
        return None
    raw_forms: Any = data.get("forms") if isinstance(data.get("forms"), dict) else {}
    titles = {key: str(raw.get("name") or key) for key, raw in raw_forms.items() if isinstance(raw, dict)}
    there = set(faces.names)
    names = {form: [n for n in (join_name(form, name) for name in rects) if n in there] for form, rects in found.items()}
    return LookFaces(faces.folder, faces.names, faces.paths, faces.fingerprint, faces.problems, faces.total_bytes,
                     by_form={form: n for form, n in names.items() if n}, titles=titles, shared=shared_in(data))


def _share(faces, limit):
    """At most `limit` faces, as many of each form's as fit fairly."""
    if limit is None or sum(len(f) for f in faces.values()) <= limit:
        return faces
    keep = {form: 0 for form in faces}
    while sum(keep.values()) < limit:
        for form in keep:
            if keep[form] < len(faces[form]) and sum(keep.values()) < limit:
                keep[form] += 1
    return {form: faces[form][:n] for form, n in keep.items() if n}


def _unpack(json_path, folder, limit):
    faces = _share(read_faces(json_path), limit if limit is not None else MAX_FACES)
    scratch = CACHE / f".making-{secrets.token_hex(4)}"
    scratch.mkdir(parents=True)
    try:
        order = []
        for form, pictures in faces.items():
            for name, picture in pictures:
                full = join_name(form, name)
                pygame.image.save(picture, str(scratch / f"{full}.png"))
                order.append(full)
        (scratch / "order.json").write_text(json.dumps(order) + "\n", encoding="utf-8")
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
        os.replace(scratch, folder)
    finally:
        if scratch.exists():
            shutil.rmtree(scratch, ignore_errors=True)
    kept = sorted((f for f in CACHE.iterdir() if f.is_dir() and not f.name.startswith(".")), key=lambda f: f.stat().st_mtime)
    for old in kept[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)
