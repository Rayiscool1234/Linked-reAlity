"""The items a world has, from items.json in the world folder:

{
    "battery": {"name": "Battery", "description": "* A spare battery.", "use": "use_battery"},
    "old_key": {"name": "Old Key", "type": "key", "description": "* It opens something."},
    "berry":   {"name": "Pond Berry", "type": "consumable", "heal": 8},
    "sword":   {"name": "Practice Sword", "type": "weapon", "at": 3},
    "scarf":   {"name": "Patched Scarf", "type": "armor", "df": 2, "worth": 30}
}
"name" is what the player sees; "description" shows in the character menu (markup
works). "worth" (16d) is what it's worth in money: shops sell it at that and buy it back
for half, unless a shop sets its own prices (shoplib.py); key items have none. Create >
Items edits this file in the game (itemlib.py, itemeditor.py). "type" says what kind of
item it is:

    "item"         (the default) USE runs its "use" script, if it has one. A use script
                   decides for itself whether the item gets used up ({"do": "take"}).
    "consumable"   used up when used: USE takes one, restores "heal" HP if it has it,
                   then runs its "use" script, or says "* You used the ..." if it has none
    "weapon"       EQUIP wears it; "at" (and "df") are added to your stats
    "armor"        the same, for the armor slot ("df", and "at")
    "key"          like "item", but it can't be dropped, so a quest can't get stuck
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 256 * 1024
MAX_ITEMS = 500
MAX_NAME = 30
MAX_DESCRIPTION = 300
MAX_BONUS = 9999
MAX_HEAL = 99999
MAX_WORTH = 999_999          # (16d) the most an item can be worth (the money limit)
TYPES = ("item", "consumable", "weapon", "armor", "key")

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass
class Item:
    id: str
    name: str
    description: str = ""
    use: str | None = None
    type: str = "item"
    at: int = 0           # weapons and armor: added to AT / DF while worn
    df: int = 0
    heal: int = 0         # consumables: HP restored when used
    worth: int = 0        # (16d) what it's worth in money (0: nothing; shops may still price it)

    @property
    def equippable(self):
        return self.type in ("weapon", "armor")

    @property
    def droppable(self):
        return self.type != "key"


class ItemBook:
    def __init__(self, root):
        self.items = {}
        self.problems = []
        path = Path(root) / "items.json"
        if path.is_file():
            self._load(path)

    def get(self, item_id):
        """The item's details. Items missing from items.json still work, named by their id."""
        return self.items.get(item_id) or Item(item_id, item_id)

    def __contains__(self, item_id):
        return item_id in self.items

    def _load(self, path):
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                self.problems.append("items.json: file is too large")
                return
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            self.problems.append(f"items.json: not valid JSON ({err})")
            return
        if not isinstance(data, dict):
            self.problems.append("items.json: must be a JSON object of items")
            return
        for item_id, raw in list(data.items())[:MAX_ITEMS]:
            item, problems = read_item(item_id, raw)
            self.problems += problems
            if item is not None:
                self.items[item_id] = item


def read_item(item_id, raw):
    """(Item or None, problems) for one entry of items.json (16d: the item editor checks
    one at a time with it too)."""
    at = f"items.json: '{item_id}'"
    if not isinstance(item_id, str) or not _ID.fullmatch(item_id):
        return None, [f"{at}: item ids may only use letters, digits, _ and -"]
    if not isinstance(raw, dict):
        return None, [f"{at}: must be an object with a \"name\""]
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        return None, [f"{at}: needs a \"name\""]
    problems = []
    description = raw.get("description", "")
    if not isinstance(description, str):
        problems.append(f"{at}: \"description\" must be text")
        description = ""
    use: Any = raw.get("use")
    if use is not None and not (isinstance(use, str) and _ID.fullmatch(use)):
        problems.append(f"{at}: \"use\" must be a script name")
        use = None
    item = Item(item_id, name[:MAX_NAME], description[:MAX_DESCRIPTION], use)
    _read_kind(item, raw, at, problems)
    return item, problems


def _read_kind(item, raw, at, problems):
    kind = raw.get("type", "item")
    if kind not in TYPES:
        problems.append(f"{at}: \"type\" must be one of {', '.join(TYPES)}")
        kind = "item"
    item.type = kind
    for key, limit, allowed in (("at", MAX_BONUS, ("weapon", "armor")),
                                ("df", MAX_BONUS, ("weapon", "armor")),
                                ("heal", MAX_HEAL, ("consumable",))):
        if key not in raw:
            continue
        value = raw[key]
        if kind not in allowed:
            problems.append(f"{at}: \"{key}\" only works on "
                            f"{' and '.join(a + 's' for a in allowed)}")
        elif type(value) is not int or abs(value) > limit or (key == "heal" and value < 0):
            problems.append(f"{at}: \"{key}\" must be a whole number"
                            + (" of 0 or more" if key == "heal" else ""))
        else:
            setattr(item, key, value)
    if "worth" in raw:   # (16d)
        value = raw["worth"]
        if kind == "key":
            problems.append(f"{at}: key items can't be sold, so \"worth\" is ignored")
        elif type(value) is not int or not 0 <= value <= MAX_WORTH:
            problems.append(f"{at}: \"worth\" must be a whole number from 0 to {MAX_WORTH}")
        else:
            item.worth = value
    if item.equippable and item.use:
        problems.append(f"{at}: weapons and armor are equipped, not used, "
                        "so \"use\" is ignored")
        item.use = None
