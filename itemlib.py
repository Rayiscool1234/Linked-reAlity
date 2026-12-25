"""Items made in the game (step 16d): Create > Items lists a world's items.json and the
item editor (itemeditor.py) changes one item at a time. items.py has the format.

    for place in places():            # your worlds (UserData/worlds), then the built-in ones
        entries = list_items(place)
    item_id, error = check_name("Pond Berry", place)          # a new item's id: pond_berry
    save_item(place, item_id, data)   # replaces (or adds) that item in items.json
    duplicate(place, entry) / rename(place, entry, name) / delete(place, entry)
    users(place, item_id)             # "The shop Seam's Shop sells it (shops/seam.json)."
    save_draft / load_draft / drop_draft   (unsaved work, kept every minute)
    choices(place)                    # the world's scripts, for an item's "use"

All of a world's items live in one file, items.json; saving one item rewrites that file
with the others as they were (their order and anything this editor doesn't know about
are kept). An item's id is made from its name when it's first saved and never changes:
scripts, chests, shops, drops and characters' saved bags all find it by its id, so Rename
only changes the name players see. Only your own worlds (UserData/worlds) can be changed;
a built-in world's items can be looked at, and Duplicate copies one into a world of yours.
"""
import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import worldfiles as wf
from items import MAX_BONUS, MAX_DESCRIPTION, MAX_HEAL, MAX_ITEMS, MAX_NAME, MAX_WORTH, TYPES, read_item

FILE = "items.json"
MAX_FILE_BYTES = 256 * 1024
DRAFTS = wf.Drafts("items", "item")
TYPE_NAMES = {"item": "Item", "consumable": "Consumable", "weapon": "Weapon", "armor": "Armor", "key": "Key item"}
KEYS = ("name", "type", "description", "use", "at", "df", "heal", "worth")   # what's saved, in this order
NEW_ITEM = {"name": "New item", "type": "consumable", "description": "* A new item.", "heal": 10, "worth": 10}
_ID = wf.ID_SHAPE


@dataclass
class Entry:
    """One item in a world's items.json."""
    id: str
    name: str
    path: Path                 # the world's items.json
    data: dict | None = None          # its JSON
    problem: str = ""
    usable: bool = True
    type: str = "item"
    worth: int = 0
    heal: int = 0
    at: int = 0
    df: int = 0


def places():
    """Your worlds, then the built-in ones (read-only). A place's world_root has items.json."""
    return wf.places("items")


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def items_path(place):
    return place.world_root / FILE


def read_all(place):
    """The world's items.json as an ordered dict (empty when it has none). Raises ValueError
    when it can't be read, so nothing overwrites a file that's broken."""
    path = items_path(place)
    if not path.is_file():
        return {}
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("items.json is too large")
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ValueError(f"items.json can't be read ({err}); fix it by hand first") from None
    if not isinstance(data, dict):
        raise ValueError("items.json must be a JSON object of items; fix it by hand first")
    return data


# --- Listing ---

def list_items(place):
    """Every item in a world, in the file's order."""
    try:
        data = read_all(place)
    except ValueError as err:
        return [Entry("items", "items.json", items_path(place), None, str(err), False)]
    entries: list = []
    for item_id, raw in list(data.items())[:MAX_ITEMS]:
        item, problems = read_item(item_id, raw)
        if item is None:
            entries.append(Entry(str(item_id), str(item_id), items_path(place), None,
                                 problems[0].split(": ", 2)[-1] if problems else "Can't be used", False))
            continue
        entry = Entry(item_id, item.name, items_path(place), copy.deepcopy(raw), type=item.type, worth=item.worth,
                      heal=item.heal, at=item.at, df=item.df)
        if problems:
            entry.problem = problems[0].split(": ", 2)[-1]
        entries.append(entry)
    return entries


def summary(entry):
    """A line under an item's name in the list."""
    parts = [TYPE_NAMES.get(entry.type, entry.type)]
    if entry.type == "consumable" and entry.heal:
        parts.append(f"heals {entry.heal}")
    if entry.type in ("weapon", "armor"):
        parts += [f"AT {entry.at:+d}"] if entry.at else []
        parts += [f"DF {entry.df:+d}"] if entry.df else []
    if entry.type != "key":
        parts.append(f"worth {entry.worth}" if entry.worth else "no worth")
    return f"{entry.id}  -  " + ", ".join(parts)


# --- Names ---

def slug(name):
    return wf.slug(name, "item", 64)


def check_name(name, place, editing=None):
    """(id, error) for naming an item. A new item's id comes from its name; an item being
    edited keeps its id (editing) whatever it's called."""
    name = " ".join(str(name).split())
    if not name:
        return None, "Give the item a name."
    if len(name) > MAX_NAME:
        return None, f"Item names can be up to {MAX_NAME} letters."
    try:
        data = read_all(place)
    except ValueError as err:
        return None, str(err)
    for other_id, raw in data.items():
        if other_id != editing and isinstance(raw, dict) and isinstance(raw.get("name"), str) \
                and " ".join(raw["name"].split()).lower() == name.lower():
            return None, f"The item {other_id} is already called {' '.join(raw['name'].split())}. Pick another name."
    if editing is not None:
        return editing, ""
    item_id = slug(name)
    if item_id in data:
        return None, f"{data[item_id].get('name', item_id) if isinstance(data[item_id], dict) else item_id} " \
                     "already has that name (or one too like it). Pick another."
    if len(data) >= MAX_ITEMS:
        return None, f"A world can have up to {MAX_ITEMS} items."
    return item_id, ""


def free_name(name, place):
    return wf.free_name(name, place, check_name, "New item", MAX_NAME)


# --- Writing ---

def clean(data):
    """An item's JSON to save: its settings in order, only those its kind uses, defaults left
    out; anything else that was in it (from another tool) is kept after them."""
    data = data if isinstance(data, dict) else {}
    kind = data.get("type") if data.get("type") in TYPES else "item"
    out: dict = {"name": " ".join(str(data.get("name") or "Item").split())[:MAX_NAME] or "Item"}
    if kind != "item":
        out["type"] = kind
    description = data.get("description")
    if isinstance(description, str) and description.strip():
        out["description"] = description[:MAX_DESCRIPTION]
    use = data.get("use")
    if kind not in ("weapon", "armor") and isinstance(use, str) and _ID.fullmatch(use):
        out["use"] = use
    numbers = {"at": (("weapon", "armor"), -MAX_BONUS, MAX_BONUS), "df": (("weapon", "armor"), -MAX_BONUS, MAX_BONUS),
               "heal": (("consumable",), 0, MAX_HEAL), "worth": (("item", "consumable", "weapon", "armor"), 0, MAX_WORTH)}
    for key, (kinds, low, high) in numbers.items():
        value = data.get(key)
        if kind in kinds and isinstance(value, (int, float)) and not isinstance(value, bool) and value:
            out[key] = int(max(low, min(high, round(value))))
    for key, value in data.items():   # (keys this editor doesn't know about stay)
        if key not in KEYS and key not in out:
            out[key] = value
    return out


def write_items(place, data):
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.world_root.mkdir(parents=True, exist_ok=True)
    wf.write_json(items_path(place), data)


def save_item(place, item_id, data, **_old):
    """Replace (or add, at the end) one item in items.json, keeping the rest as it was.
    Returns the path; raises OSError (and ValueError when items.json is broken)."""
    try:
        items = read_all(place)
    except ValueError as err:
        raise OSError(str(err)) from None
    items[item_id] = clean(data)
    write_items(place, items)
    drop_draft(place, item_id)
    return items_path(place)


def writable_places():
    return [p for p in places() if not p.read_only]


def duplicate(place, entry, target: Any = None):
    """A copy of an item with a free name, in the same world, or (from a built-in world)
    in `target`, one of yours. Returns (place, new id, note). Raises ValueError when there's
    nowhere to put it."""
    note = ""
    if place.read_only:
        target = target or next(iter(writable_places()), None)
        if target is None:
            raise ValueError("Built-in worlds can't be changed, and you have no world of your own to copy it into. "
                             "Import one in Worlds first.")
        name = entry.name if not check_name(entry.name, target)[1] else free_name(f"{entry.name} copy", target)
        if entry.data and entry.data.get("use"):
            note = f" Its use script, {entry.data['use']}, isn't copied: {target.name} needs one of that name."
        place_to: Any
        place_to, note = target, f"Copied into {target.name}." + note
    else:
        place_to, name = place, free_name(f"{entry.name} copy", place)
    data = copy.deepcopy(entry.data)
    data["name"] = name
    item_id, error = check_name(name, place_to)
    if error:
        raise ValueError(error)
    save_item(place_to, item_id, data)
    return place_to, item_id, note


def rename(place, entry, name):
    """Change the name players see. The id stays, so everything that uses the item still
    finds it. Returns the id; raises ValueError when the name can't be used."""
    item_id, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = " ".join(name.split())
    save_item(place, entry.id, data)
    return entry.id


def delete(place, entry):
    try:
        items = read_all(place)
    except ValueError as err:
        raise OSError(str(err)) from None
    if entry.id in items:
        del items[entry.id]
        write_items(place, items)
    drop_draft(place, entry.id)


# --- What uses an item ---

def users(place, item_id):
    """In words: the shops, placed things, enemies, scripts and stats.json that use an item."""
    root = place.world_root
    out: list = []
    import shoplib   # (16d: shops sell and buy items)
    out += shoplib.item_users(root, item_id)
    import placelib
    out += placelib.placed_users(root, "item", item_id)
    path: Path
    for path in sorted((root / "enemies").glob("*.json")):
        data = wf.read_json(path)
        if not isinstance(data, dict):
            continue
        drops = any(isinstance(d, dict) and d.get("item") == item_id for d in data.get("drops") or []
                    if isinstance(data.get("drops"), list))
        acts = any(isinstance(e, dict) and item_id in (e.get("give"), e.get("take"))
                   for act in (data.get("acts") or []) if isinstance(act, dict)
                   for e in (act.get("effects") or []) if isinstance(act.get("effects"), list))
        if drops or acts:
            name = data.get("name") if isinstance(data.get("name"), str) else path.stem
            out.append(f"The enemy {name} {'drops' if drops else 'gives or takes'} it (enemies/{path.name}).")
    stats = wf.read_json(root / "stats.json")
    if isinstance(stats, dict) and isinstance(stats.get("start"), dict) \
            and item_id in (stats["start"].get("weapon"), stats["start"].get("armor")):
        out.append("New characters start out wearing it (stats.json).")
    mention = re.compile(rf"item:{re.escape(item_id)}(?![A-Za-z0-9_-])")
    for folder in ("dialogue", "scripts"):
        for path in sorted((root / folder).glob("*.json")):
            data = wf.read_json(path)
            if not isinstance(data, dict):
                continue
            for script, steps in data.items():
                if _script_uses(steps, item_id, mention):
                    out.append(f"The script '{script}' uses it ({folder}/{path.name}).")
    return out


def _script_uses(value, item_id, mention, depth=0):
    if depth > 40:
        return False
    if isinstance(value, dict):
        if value.get("do") in ("give", "take", "equip") and value.get("item") == item_id:
            return True
        return any(_script_uses(v, item_id, mention, depth + 1) for v in value.values())
    if isinstance(value, list):
        return any(_script_uses(v, item_id, mention, depth + 1) for v in value)
    return isinstance(value, str) and bool(mention.search(value))


# --- What a world offers the editor ---

def choices(place):
    """The world's script names (for "use"), sorted."""
    from dialogue import DialogueBook
    # noinspection PyBroadException
    try:
        book = DialogueBook(place.world_root)
    except Exception:   # (a broken script file shouldn't stop the editor)
        return []
    return sorted(name for name in book.scripts if _ID.fullmatch(name) and not name.startswith(("placed-", "live-")))


def new_item(place):
    return dict(NEW_ITEM, name=free_name("New item", place))


# --- Drafts (unsaved work, in case the game closes) ---

def save_draft(place, item_id, data):
    DRAFTS.save(place, item_id, data)


def load_draft(place, item_id):
    """(data, when) of a draft newer than items.json, or None."""
    try:
        draft = json.loads(DRAFTS.path(place, item_id).read_text(encoding="utf-8"))
        data, when = draft[DRAFTS.key], float(draft["saved"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    path = items_path(place)
    if not isinstance(data, dict) or (item_id is not None and path.is_file() and path.stat().st_mtime >= when):
        return None
    return data, when


def drop_draft(place, item_id):
    DRAFTS.drop(place, item_id)
