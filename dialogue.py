"""What signs and characters say, and the script files behind it.

Short lines go straight on an object in Tiled, as custom properties:
    string "text"     what it says; a blank line starts a new page
    string "face"     optional portrait (faces/<name>.png in the world, or Assets/Faces)
    string "voice"    optional voice blip (voices/<name>.wav/.ogg, or Assets/Audio/Voices);
                      "default" if not set, "" for silence
Anything longer, with choices, or that does things, is a script: the object gets a
string "dialogue" property naming one. Scripts live in the world's dialogue/ or
scripts/ folder (either works; any .json file, each holding named scripts):

dialogue/<any name>.json
{
    "guide_hello": [
        {"face": "guide", "voice": "guide", "text": "* Oh! A visitor!"},
        "* A page can also be plain text.",
        {"do": "give", "item": "battery"},
        {"text": "* Want the tour?", "choices": [
            {"text": "Sure!", "next": "guide_tour"},
            {"text": "Later"}
        ]}
    ],
    "guide_tour": ["* ..."]
}
A page keeps the face and voice of the page before it unless it sets its own
("face": null removes the portrait). Actions, "if" and choices are explained in
events.py. Up to 4 choices a page.
"""
import json
import re
from pathlib import Path

from events import DEFAULT_VOICE, Page, ScriptReader

SCRIPT_FOLDERS = ("dialogue", "scripts")
MAX_FILES = 64
MAX_FILE_BYTES = 1024 * 1024

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def pages_from_text(text, face=None, voice=DEFAULT_VOICE):
    """An object's "text" property as pages: a blank line starts a new page."""
    chunks = re.split(r"\n[ \t]*\n", str(text).replace("\r\n", "\n"))
    return [Page(chunk.strip("\n"), face, voice) for chunk in chunks if chunk.strip()]


class DialogueBook:
    """Every script in a world's dialogue/ and scripts/ folders. Bad entries are
    skipped and described in `problems`, so one typo doesn't break the whole world."""

    def __init__(self, root):
        self.scripts = {}
        self.problems = []
        files = []
        for folder in SCRIPT_FOLDERS:
            path = Path(root) / folder
            if path.is_dir():
                files += sorted(path.glob("*.json"))
        if len(files) > MAX_FILES:
            self.problems.append(f"more than {MAX_FILES} script files; the rest are ignored")
            files = files[:MAX_FILES]
        for path in files:
            self._load(path)

    @property
    def conversations(self):
        return self.scripts  # the name step 6 used

    def get(self, name):
        return self.scripts.get(name)

    def _load(self, path):
        where = f"{path.parent.name}/{path.name}"
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                self.problems.append(f"{where}: file is too large")
                return
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            self.problems.append(f"{where}: not valid JSON ({err})")
            return
        if not isinstance(data, dict):
            self.problems.append(f"{where}: must be a JSON object of named scripts")
            return
        for name, raw in data.items():
            at = f"{where}: '{name}'"
            if not _ID.fullmatch(name):
                self.problems.append(f"{at}: script names may only use letters, digits, _ and -")
            elif name in self.scripts:
                self.problems.append(f"{at}: another file already has a script with this name")
            elif not isinstance(raw, list) or not raw:
                self.problems.append(f"{at}: must be a list of steps")
            else:
                steps = ScriptReader(self.problems).steps(raw, at)[0]
                if steps:
                    self.scripts[name] = steps
