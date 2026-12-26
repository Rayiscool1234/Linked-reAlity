"""How a world's stats work, from stats.json in the world folder (optional):

{
    "start": {"lv": 1, "hp": 20, "at": 10, "df": 10, "money": 0,
              "weapon": "stick", "armor": null},
    "levels": [10, 30, 70, 120],
    "per_level": {"hp": 4, "at": 2, "df": 1},
    "money_name": "G",
    "extra": [
        {"label": "KILLS", "text": "{kills}"},
        {"label": "MERCY", "text": "{spared} spared", "if": "spared > 0"}
    ]
}

"start"        what a new character has here. "hp" is the maximum (you start full);
               "weapon"/"armor" are items from items.json, worn from the start.
               Anything left out keeps the game's default (LV 1, 20 HP, AT 10, DF 10).
"levels"       total EXP needed for LV 2, LV 3 and so on, smallest first. Leave it
               out and each LV needs double the one before (10, 20, 40, 80...: see
               DEFAULT_LEVELS); [] means LV only changes when a script sets it.
"per_level"    what each new LV adds to max HP, AT and DF (with the default levels and
               no per_level: +4 HP, +2 AT, +1 DF).
"money_name"   what money is called on screen ("G", "D$", "Gold"...).
"extra"        more lines for the SELF page of the character menu: a label, a text
               ({flag} shows a flag, as in dialogue) and an optional "if" condition.
               This is how a world adds things like a KILLS counter.

Everything is checked; mistakes are listed in `problems` and the default is used.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gamestate import DEFAULT_START, MAX_LV, STAT_LIMIT, ConditionError, compile_condition

MAX_FILE_BYTES = 64 * 1024
MAX_LEVELS = 200
MAX_EXTRA = 6
MAX_LABEL = 12
MAX_EXTRA_TEXT = 40
DEFAULT_MONEY_NAME = "G"
DEFAULT_LEVELS = [10 * 2 ** n for n in range(17)]       # 10, 20, 40 ... (EXP doubles each LV)
DEFAULT_GROWTH = {"max_hp": 4, "at": 2, "df": 1}

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_START_NUMBERS = {"lv": (1, MAX_LV), "hp": (1, STAT_LIMIT), "at": (-STAT_LIMIT, STAT_LIMIT),
                  "df": (-STAT_LIMIT, STAT_LIMIT), "exp": (0, STAT_LIMIT), "money": (0, STAT_LIMIT)}


@dataclass
class ExtraLine:
    label: str
    text: str
    condition: object = None     # compiled; the line shows only when it holds


class StatRules:
    """A world's stat rules. `items` is the world's ItemBook (for weapon and armor bonuses)."""

    def __init__(self, items=None):
        self.items = items
        self.companions: Any = None      # (20b) the world's companions.CompanionBook, set by worlds.py
        self.start = dict(DEFAULT_START)
        self.levels = list(DEFAULT_LEVELS)
        self.growth = dict(DEFAULT_GROWTH)
        self.money_name = DEFAULT_MONEY_NAME
        self.extra = []
        self.problems = []

    @classmethod
    def load(cls, root, items=None):
        rules = cls(items)
        path = Path(root) / "stats.json"
        if path.is_file():
            rules._load(path)
        return rules

    # --- What GameState asks ---

    def bonus(self, item_id, stat):
        if self.items is None or item_id not in self.items:
            return 0
        return getattr(self.items.get(item_id), stat, 0)

    def slot(self, item_id) -> Any:
        """'weapon' or 'armor' for equippable items, else None."""
        if self.items is None or item_id not in self.items:
            return None
        kind = self.items.get(item_id).type
        return kind if kind in ("weapon", "armor") else None

    def name(self, item_id):
        return self.items.get(item_id).name if self.items is not None else item_id

    # --- Reading stats.json ---

    def _load(self, path):
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                self.problems.append("stats.json: file is too large")
                return
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            self.problems.append(f"stats.json: not valid JSON ({err})")
            return
        if not isinstance(data, dict):
            self.problems.append("stats.json: must be a JSON object")
            return
        for key in data:
            if key not in ("start", "levels", "per_level", "money_name", "extra"):
                self.problems.append(f"stats.json: unknown setting \"{key}\"")
        self._read_start(data.get("start", {}))
        if "levels" in data:
            self._read_levels(data["levels"])
            self.growth = {}
        if "per_level" in data:
            self.growth = {}
            self._read_growth(data["per_level"])
        name = data.get("money_name", DEFAULT_MONEY_NAME)
        if isinstance(name, str) and 0 < len(name.strip()) <= 8:
            self.money_name = name.strip()
        else:
            self.problems.append("stats.json: \"money_name\" must be text of 1 to 8 characters")
        self._read_extra(data.get("extra", []))

    def _read_start(self, raw):
        if not isinstance(raw, dict):
            self.problems.append("stats.json: \"start\" must be an object")
            return
        for key, value in raw.items():
            at = f"stats.json: start \"{key}\""
            if key in _START_NUMBERS:
                low, high = _START_NUMBERS[key]
                if type(value) is int and low <= value <= high:
                    self.start["max_hp" if key == "hp" else key] = value
                else:
                    self.problems.append(f"{at} must be a whole number from {low} to {high}")
            elif key in ("weapon", "armor"):
                if value is None:
                    self.start[key] = None
                elif not isinstance(value, str) or not _ID.fullmatch(value):
                    self.problems.append(f"{at} must be an item id or null")
                elif self.items is not None and value not in self.items:
                    self.problems.append(f"{at}: item '{value}' isn't in items.json")
                elif self.items is not None and self.slot(value) != key:
                    self.problems.append(f"{at}: item '{value}' isn't a {key} "
                                         f"(give it \"type\": \"{key}\" in items.json)")
                else:
                    self.start[key] = value
            else:
                self.problems.append(f"stats.json: start has an unknown stat \"{key}\"")

    def _read_levels(self, raw):
        if not isinstance(raw, list):
            self.problems.append("stats.json: \"levels\" must be a list of EXP amounts")
            return
        levels = []
        for value in raw[:MAX_LEVELS]:
            if type(value) is not int or not 0 < value <= STAT_LIMIT:
                self.problems.append("stats.json: \"levels\" must hold whole numbers above 0")
                return
            if levels and value <= levels[-1]:
                self.problems.append("stats.json: \"levels\" must go up (each LV needs more EXP)")
                return
            levels.append(value)
        if len(raw) > MAX_LEVELS:
            self.problems.append(f"stats.json: at most {MAX_LEVELS} levels; the rest are ignored")
        self.levels = levels

    def _read_growth(self, raw):
        if not isinstance(raw, dict):
            self.problems.append("stats.json: \"per_level\" must be an object")
            return
        for key, value in raw.items():
            if key not in ("hp", "at", "df"):
                self.problems.append(f"stats.json: per_level \"{key}\" isn't hp, at or df")
            elif type(value) is not int or abs(value) > 9999:
                self.problems.append(f"stats.json: per_level \"{key}\" must be a whole number")
            else:
                self.growth["max_hp" if key == "hp" else key] = value

    def _read_extra(self, raw):
        if not isinstance(raw, list):
            self.problems.append("stats.json: \"extra\" must be a list of lines")
            return
        if len(raw) > MAX_EXTRA:
            self.problems.append(f"stats.json: at most {MAX_EXTRA} extra lines; "
                                 "the rest are ignored")
        for number, line in enumerate(raw[:MAX_EXTRA], 1):
            at = f"stats.json: extra line {number}"
            if not isinstance(line, dict) or not isinstance(line.get("label"), str) \
                    or not isinstance(line.get("text"), str):
                self.problems.append(f"{at} needs a \"label\" and a \"text\"")
                continue
            label, text = line["label"].strip(), line["text"]
            if not label or len(label) > MAX_LABEL:
                self.problems.append(f"{at}: the label must be 1 to {MAX_LABEL} characters")
                continue
            if len(text) > MAX_EXTRA_TEXT:
                self.problems.append(f"{at}: the text is longer than {MAX_EXTRA_TEXT} characters")
                text = text[:MAX_EXTRA_TEXT]
            condition = None
            if "if" in line:
                try:
                    condition = compile_condition(line["if"])
                except ConditionError as err:
                    self.problems.append(f"{at}: {err}")
                    continue
            self.extra.append(ExtraLine(label, text, condition))
