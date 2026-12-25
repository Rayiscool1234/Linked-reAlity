"""The pattern editor (step 15a): make and change bullet patterns, see them play, test them.

    editor = PatternEditor(font, small)
    editor.open(place, pattern_id, data, ask=ask, on_exit=on_exit)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt)

ask(question, [(label, action), ...]) shows a question (the last choice is what Escape
does); on_exit(pattern_id) runs when the editor closes (the id it was saved as, or None).

The screen: a top bar (name, length, box size, who a hit hurts; Undo, Redo, Test, Save,
Back), the bullet box at its real size (top left), the selected spawner's settings
(right), and a timeline along the bottom with a row per spawner. The box shows the attack
at the timeline's marker, played at strength 1 with the heart standing still (drag it to
see how aimed bullets react; 19a: where it's left is where the SOUL starts, in tests and
battles). Space tests it for real, with your heart. (19a) With no spawner picked, the panel
sets the SOUL's state, which way it pulls, and Reset puts the start back in the middle; a
spawner can make platforms and switches instead of bullets.

(19d) The Effects row, above the spawners, holds the attack's shakes, flashes and effects
(sparkles, dust, smoke) at their times: click it to add one there (a shake; the panel
changes what it is), drag one to move it, right-click to remove it. They show in the box as
you scrub and test, as in a battle.

Everything you change is kept in `model`, the pattern's JSON as patterns.py reads it;
patternlib.py saves it (leaving out what's the default).
"""
import copy
import math
import threading
import time
from typing import Any

import pygame

from battlescreen import _fire, _move
import effects   # (19d)
import souldraw   # (19a)
from bullets import EDGE_OUT, HIT_SCALE, SOUL_RADIUS, STEP, WALL, Wave
from soulstates import DIRECTIONS, STATES
from editorkit import EditorParts, Hot, clamp, held_shift, num, show, snap, tail
from patternlib import (DEFAULTS, LATE, analyse, check_name, clean, color_value, drop_draft, save_draft,
                        save_pattern)
from patterns import (BOX_MAX, BOX_MIN, COLORS, FLASH_GAP, KINDS, MAKES, MAX_EFFECTS, MAX_HP, MAX_NAME,
                      MAX_SPAWNER_NAME, MAX_SPAWNERS, ORIGINS, PLATFORMS, SHAPES, parse_pattern)
from paths import FONTS_DIR
from ui import GREY, WHITE, YELLOW, clip_key, fit_text, play_sound, wrap_text

# --- Where things are (the window is 1280x720) ---
TOP = pygame.Rect(0, 0, 1280, 50)
AREA = pygame.Rect(0, 50, 868, 424)          # around the bullet box
BOX_CENTER = (434, 238)
STATUS_Y = 446
PANEL = pygame.Rect(876, 56, 398, 412)       # the selected spawner's settings
TIMELINE = pygame.Rect(0, 476, 1280, 244)
LABELS = pygame.Rect(8, 532, 172, 132)       # spawner names
TRACK = pygame.Rect(188, 480, 1076, 186)     # the ruler and the rows
RULER_H = 24
FX_TOP, FX_H = 505, 25                       # (19d) the Effects row
ROW_TOP = 532
ROW_H = 33
ROWS = 4
BAR_Y = 678                                  # the timeline's buttons

DARK = (90, 90, 90)
DIM = (45, 45, 45)
RED = (255, 110, 110)
WARN = (255, 200, 120)
OK = (130, 230, 130)
SHADE = (28, 28, 28)
OUTSIDE = (110, 110, 110)    # bullets outside the box (not drawn in battles)

SNAP_TIME = 0.05
SNAP_EVERY = 0.25            # scrubbing keeps a copy of the attack every this many seconds
DRAFT_EVERY = 60.0
HELP_DELAY = 0.6
HISTORY = 100

ORIGIN_NAMES = {"top": "Top", "bottom": "Bottom", "left": "Left", "right": "Right", "edges": "Any edge",
                "point": "A point", "soul": "Round heart", "random": "Anywhere"}
AIM_NAMES = {None: "Default", "soul": "The heart", "center": "The middle", "random": "Random", "angle": "An angle"}
KIND_NAMES = {"normal": "Normal", "blue": "Blue", "orange": "Orange"}
TARGET_NAMES = {"one": "one", "all": "everyone"}
STATE_NAMES = {"red": "Red (free)", "blue": "Blue (gravity)", "green": "Green (shield)", "yellow": "Yellow (shoots)",
               "magenta": "Magenta (lines)", "orange": "Orange (can't stop)", "cyan": "Cyan (hops)"}   # (19a)
DIRECTION_NAMES = {"down": "Down", "up": "Up", "left": "Left", "right": "Right"}
MAKES_NAMES = {"bullet": "Bullets", "platform": "Platforms", "switch": "Switches"}
PLATFORM_NAMES = {"green": "Green (carries you)", "red": "Red (slides away)", "blue": "Blue (jump pad)",
                  "orange": "Orange (falls)", "cyan": "Cyan (holds you)", "magenta": "Magenta (sticky)",
                  "yellow": "Yellow (switched)"}
SHAPE_NAMES = {"ball": "Ball", "arrow": "Arrow"}
EDGES = ("top", "bottom", "left", "right")

# Numbers: label, lowest, highest, step, can be "random between", word for "not set", whole numbers, help
NUMBERS = {
    "duration": ("Length", 1, 20, 0.5, False, None, False,
                 "How long the attack lasts, in seconds (1 to 20). You can also drag the end of the timeline."),
    "box_w": ("Box", BOX_MIN[0], BOX_MAX[0], 10, False, None, True,
              "The bullet box's width in pixels. You can also drag the handles on the box's edges."),
    "box_h": ("by", BOX_MIN[1], BOX_MAX[1], 10, False, None, True,
              "The bullet box's height in pixels. You can also drag the handles on the box's edges."),
    "start": ("Start", 0, 20, SNAP_TIME, False, None, False,
              "Seconds into the attack it starts shooting. You can also drag its bar on the timeline."),
    "every": ("Every", 0.05, 20, SNAP_TIME, False, "once", False,
              "Seconds between shots at strength 1 (stronger enemies shoot more often). 'once': a single shot."),
    "times": ("Shots", 1, 1000, 1, False, "no limit", True,
              "How many shots at most. 'no limit': it keeps shooting until it stops."),
    "until": ("Stop", 0, 20, SNAP_TIME, False, "auto", False,
              "When it stops shooting. 'auto' is 0.8 seconds before the attack ends, so the last bullets "
              "have time to cross the box."),
    "x": ("Across", 0, 1, 0.05, True, "random", False,
          "Where across the box: 0 is the left side, 1 the right. 'random' picks a new spot each shot. "
          "You can also drag its marker in the box."),
    "y": ("Down", 0, 1, 0.05, True, "random", False,
          "Where down the box: 0 is the top, 1 the bottom. 'random' picks a new spot each shot. "
          "You can also drag its marker in the box."),
    "radius": ("Distance", 10, 600, 10, False, None, False, "How far from the heart the ring of bullets appears."),
    "away": ("Keep away", 0, 300, 10, False, None, False,
             "Bullets never appear closer to the heart than this many pixels."),
    "count": ("Bullets", 1, 40, 1, False, None, True, "How many bullets each shot makes (1 to 40)."),
    "gap": ("Gap", 0, 39, 1, False, None, True,
            "How many bullets in a row are left out at a random spot, so there's a way through."),
    "aim": ("Angle", -720, 720, 5, True, None, False, "Which way they go: 0 right, 90 down, 180 left, 270 up."),
    "spread": ("Spread", 0, 360, 5, False, None, False, "Degrees across one shot's bullets, like a fan."),
    "jitter": ("Wobble", 0, 180, 1, True, None, False, "Up to this many degrees off course, at random."),
    "speed": ("Speed", 0, 1500, 10, True, None, False,
              "Pixels a second at strength 1 (stronger enemies' bullets are faster)."),
    "accel": ("Speed-up", -1500, 1500, 10, False, None, False,
              "How much faster they get every second (below 0 slows them down)."),
    "life": ("Lasts", 0.1, 20, 0.1, False, None, False,
             "Seconds before a bullet goes away (sooner when it leaves the box far behind)."),
    "size": ("Size", 2, 40, 1, True, None, False,
             "A bullet's radius in pixels. Bullets hit a little inside what's drawn, so near misses feel fair."),
    "strength": ("Strength", 0.3, 4, 0.1, False, None, False,
                 "How strong the enemy is: faster bullets, more often. 1 is normal; changing it starts again."),
    "width": ("Length", 20, 300, 5, False, None, False, "How long the platform is, in pixels."),   # (19a)
    "on_from": ("On from", 0, 20, SNAP_TIME, False, "never", False,
                "When the yellow platform comes on (switches turn it on and off too). 'never': only switches do."),
    "on_until": ("On until", 0, 20, SNAP_TIME, False, "the end", False, "When the yellow platform goes off again."),
    "hp": ("Breaks after", 0, MAX_HP, 1, False, None, True,
           "Shots a yellow SOUL needs to break this bullet (0: it can't be shot)."),
    # (19d) the picked effect's
    "fx_at": ("At", 0, 20, SNAP_TIME, False, None, False, "When it happens, in seconds. You can also drag it on the "
                                                          "Effects row."),
    "fx_strength": ("Strength", 1, 20, 1, False, None, True, "How far the screen shakes, in pixels."),
    "fx_time": ("Lasts", 0.05, 2, 0.05, False, None, False, "How long it lasts, in seconds (a flash fades in at "
                                                            "most half a second)."),
    "fx_x": ("Across", -0.5, 1.5, 0.05, False, None, False, "Where across the box: 0 is the left side, 1 the right."),
    "fx_y": ("Down", -0.5, 1.5, 0.05, False, None, False, "Where down the box: 0 is the top, 1 the bottom."),
}
FX_KINDS = {"shake": "Shake", "flash": "Flash", "effect": "Effect"}
FX_DEFAULTS = {"strength": 6, "time": 0.3, "color": "white", "x": 0.5, "y": 0.5, "effect": "sparkles"}
FX_TIME = {"shake": 0.3, "flash": 0.2}
CHOICES = {
    "from": ("From", "Where bullets appear: just outside an edge, at a point in the box, in a ring round the "
                     "heart, or anywhere in the box."),
    "aim_mode": ("Aim", "Which way they go. Default: away from the edge they start on, at the heart from a "
                        "point, inward from round the heart, random from anywhere."),
    "kind": ("Kind", "Normal bullets always hurt. Blue ones only hurt while you move; orange ones only while "
                     "you stand still."),
    "color": ("Colour", "What colour normal bullets are. Blue and orange bullets keep their own colours."),
    "image": ("Image", "A picture from the world's bullets/ folder, drawn twice its size. It still hits as a "
                       "circle of its size."),
    "target": ("Hits", "Who a hit hurts: one member of the party at random, or everyone standing."),
    "state": ("SOUL", "The SOUL's state for the whole attack. Red is free; blue falls and jumps; green turns a "
                      "shield; yellow shoots (Z); magenta moves along lines; orange can't stop; cyan hops. The "
                      "outline shows it."),   # (19a)
    "direction": ("Pulls", "Which way: blue's gravity pulls, magenta's lines run (across for down and up), and "
                           "yellow shoots (away from it)."),
    "makes": ("Makes", "What this spawner makes: bullets, platforms (to stand on in the blue state) or switches "
                       "(touch or shoot them to turn the yellow platforms on and off)."),
    "platform": ("Platform", "What the platform does when you stand on it."),
    "shape": ("Shape", "A ball, or an arrow pointing the way it goes (for green's shield)."),
    "fx_do": ("What", "A shake (the whole screen), a flash (a colour over the screen that fades) or one of the "
                      "game's effects in the box."),
    "fx_effect": ("Effect", "Sparkles, a dust puff or smoke."),
    "fx_color": ("Colour", "The flash's colour."),
}
TOGGLES = {
    "line": ("In a line", "Spread the bullets evenly along the edge, instead of at random spots."),
    "bounce": ("Bounce", "Bullets bounce off the box's walls instead of leaving."),
    "invincible": ("Invincible", "Off: a hit makes you blink for a second, like in a battle. On: you never "
                                 "blink, and every bullet that touches you counts."),
}


class PatternEditor(EditorParts):
    clipboard = None   # a copied spawner (kept while the game runs)
    flash_area = AREA
    pattern_id: Any
    ask: Any
    on_exit: Any
    saved: Any
    history: list
    hist_i: int
    merge: Any
    selected: Any
    picked_fx: Any
    more: bool
    panel_scroll: int
    row_top: int
    seed: int
    scrub: float
    fitted: bool
    pps: float
    t0: float
    testing: bool
    test: Any
    typing: Any
    drag: Any
    report: Any
    analysis_due: float
    analysis: Any
    last_draft: float
    world_warned: bool
    images: list
    sim: Any
    merge_time: Any
    problems: Any

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.visible = False
        self.place = None
        self.model = {"spawners": []}
        self.hot = []
        self.image_cache = {}
        self.strength: Any = 1.0
        self.invincible = False
        self.show_hits = False

    # --- Opening and closing ---

    def open(self, place, pattern_id, data, ask, on_exit, saved=None):
        """Edit `data` (a pattern's JSON) from `place`. pattern_id: its file's id, or None for a
        new one. saved: what's saved now, when `data` is a draft being brought back."""
        self.place, self.pattern_id = place, pattern_id
        self.ask, self.on_exit = ask, on_exit
        self.model = _normal(data)
        self.saved = _normal(saved) if saved is not None else (copy.deepcopy(self.model) if pattern_id else None)
        self.history, self.hist_i, self.merge = [copy.deepcopy(self.model)], 0, None
        self.selected = 0 if self.model["spawners"] else None
        self.picked_fx = None     # (19d) the picked effect (an index into model["effects"]), or None
        self.more = False
        self.panel_scroll = 0
        self.row_top = 0
        self.seed = 1
        self.scrub = 0.0
        self.fitted = True
        self.pps, self.t0 = 1.0, 0.0     # pixels a second, the time at the timeline's left
        self.testing = False
        self.test = None
        self.typing = None
        self.drag = None
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.report, self.analysis_due, self.analysis = None, 0.0, None
        self.last_draft = time.time()
        self.world_warned = False
        self.image_cache = {}
        self.images = sorted(p.stem for p in place.images.glob("*.png")) if place.images and place.images.is_dir() else []
        self.visible = True
        self._fit()
        self._changed(commit=False)

    def close(self):
        self._stop_typing(commit=False)
        self.visible = False
        self.drag = None

    @property
    def name(self):
        return self.model.get("name") or "this pattern"

    @property
    def dirty(self):
        if self.saved is None:   # never saved: anything in it counts
            return bool(self.model["spawners"]) or self.model.get("name") != self.history[0].get("name")
        return clean(self.model) != clean(self.saved)

    def leave(self):
        """Back (or Escape): stop a test, or ask about saving, then close."""
        self._stop_typing()
        if self.testing:
            self._stop_test()
            return
        if not self.dirty:
            self._exit()
            return
        self.ask(f"Save changes to {self.name}?", [
            ("Save", lambda: self.save(then=self._exit)),
            ("Don't save", self._discard),
            ("Cancel", None)])

    def keep_draft(self):
        """Keep unsaved work as a draft (the window is closing)."""
        if self.visible and self.dirty:
            save_draft(self.place, self.pattern_id, self.model)

    def _discard(self):
        drop_draft(self.place, self.pattern_id)
        self._exit()

    def _exit(self):
        self.close()
        self.on_exit(self.pattern_id)

    def save(self, then=None):
        self._stop_typing()
        if self.testing:
            self._stop_test()
        if self.place.read_only:
            self._flash("The built-in worlds are read-only.", RED)
            return
        if not self.model["spawners"]:
            self._flash("Add a spawner first: click in the box.", RED)
            return
        problems = []
        if parse_pattern("p", self.model, problems, "pattern", self.place.images) is None:
            self._flash(_plain(problems[0]) if problems else "It can't be saved like this.", RED)
            return
        pattern_id, error, note = check_name(self.model.get("name", ""), self.place, editing=self.pattern_id)
        if error:
            self._flash(error, RED)
            return
        if self.place.is_world and not self.world_warned:
            def go_on():
                self.world_warned = True
                self.save(then)
            self.ask(f"Saving changes {self.place.name}'s fingerprint, so friends need your updated copy "
                     "of the world to join your games in it. Save?", [("Save", go_on), ("Cancel", None)])
            return
        try:
            save_pattern(self.place, pattern_id, self.model, old_id=self.pattern_id)
        except OSError as err:
            self._flash(f"Couldn't save: {err}", RED)
            return
        if self.pattern_id is None:
            drop_draft(self.place, None)
        self.pattern_id = pattern_id
        self.saved = copy.deepcopy(self.model)
        self._flash(f"Saved as {pattern_id}.json." + (f" {note}" if note else ""), OK)
        if then:
            then()

    # --- Changes, undo and redo ---

    def _changed(self, commit=True, merge=None):
        """Call after changing the model. commit: a step that Undo goes back over (merge: steps
        of the same kind straight after each other count as one, like nudges)."""
        model = self.model
        if commit:
            same = merge is not None and merge == self.merge and time.time() - self.merge_time < 1.0
            if same:
                self.history[self.hist_i] = copy.deepcopy(model)
            elif model != self.history[self.hist_i]:
                self.history = self.history[:self.hist_i + 1] + [copy.deepcopy(model)]
                self.history = self.history[-HISTORY:]
                self.hist_i = len(self.history) - 1
            self.merge, self.merge_time = merge, time.time()
        problems = []
        self.pattern = parse_pattern("p", model, problems, "pattern", self.place.images)
        self.problems = [_plain(p) for p in problems]
        if self.selected is not None and self.selected >= len(model["spawners"]):
            self.selected = len(model["spawners"]) - 1 if model["spawners"] else None
        if self.picked_fx is not None and self.picked_fx >= len(model.get("effects") or []):
            self.picked_fx = None   # (19d: undone)
        if self.fitted:
            self._fit()
        self.sim = None
        self.analysis_due = time.time() + 0.3

    def undo(self):
        if self.hist_i > 0:
            self.hist_i -= 1
            self.model = copy.deepcopy(self.history[self.hist_i])
            self.merge = None
            self._changed(commit=False)

    def redo(self):
        if self.hist_i < len(self.history) - 1:
            self.hist_i += 1
            self.model = copy.deepcopy(self.history[self.hist_i])
            self.merge = None
            self._changed(commit=False)

    # --- Spawners ---

    @property
    def spawner(self) -> Any:
        if self.selected is None or self.selected >= len(self.model["spawners"]):
            return None
        return self.model["spawners"][self.selected]

    def select(self, index):
        self._stop_typing()
        self.selected = index
        self.picked_fx = None
        self.panel_scroll = 0
        if index is not None:
            if index < self.row_top:
                self.row_top = index
            elif index >= self.row_top + ROWS:
                self.row_top = index - ROWS + 1

    def add_spawner(self, spawner, at=None):
        spawners = self.model["spawners"]
        if len(spawners) >= MAX_SPAWNERS:
            self._flash(f"A pattern can have up to {MAX_SPAWNERS} spawners.", RED)
            return False
        spawner = copy.deepcopy(spawner)
        spawner["name"] = self._free_spawner_name(spawner.get("name"))
        index = len(spawners) if at is None else at
        spawners.insert(index, spawner)
        self.select(index)
        self._changed()
        return True

    def _free_spawner_name(self, wanted):
        taken = {s.get("name") for s in self.model["spawners"]}
        if wanted and wanted not in taken:
            return wanted[:MAX_SPAWNER_NAME]
        n = 1
        base = (wanted or "Spawner").rstrip("0123456789 ") or "Spawner"
        while f"{base} {n}"[:MAX_SPAWNER_NAME] in taken:
            n += 1
        return f"{base} {n}"[:MAX_SPAWNER_NAME]

    def delete_spawner(self):
        if self.spawner is None:
            return
        del self.model["spawners"][self.selected]
        if not self.model["spawners"]:
            self.selected = None
        self._changed()

    def copy_spawner(self):
        if self.spawner is not None:
            PatternEditor.clipboard = copy.deepcopy(self.spawner)
            self._flash(f"Copied {self.spawner.get('name', 'the spawner')}. Ctrl+V pastes it.", OK)

    def paste_spawner(self):
        if PatternEditor.clipboard is None:
            self._flash("Nothing copied yet: pick a spawner and press Ctrl+C.", GREY)
            return
        spawner: Any = copy.deepcopy(PatternEditor.clipboard)
        if not self.place.is_world:
            spawner.pop("image", None)
        spawner["name"] = f"{spawner.get('name', 'Spawner')} copy"
        self.add_spawner(spawner, None if self.selected is None else self.selected + 1)

    def duplicate_spawner(self):
        if self.spawner is not None:
            spawner: Any = copy.deepcopy(self.spawner)
            spawner["name"] = f"{spawner.get('name', 'Spawner')} copy"
            self.add_spawner(spawner, self.selected + 1)

    def shuffle(self):
        self.seed = (self.seed * 7919 + 13) % 100003
        self.sim = None
        self._flash("A different seed: random values come out differently.", GREY)

    # --- (19d) Effects: shakes, flashes and effects at set times ---

    @property
    def fx(self) -> Any:
        effects_ = self.model.get("effects") or []
        return effects_[self.picked_fx] if self.picked_fx is not None and self.picked_fx < len(effects_) else None

    def pick_fx(self, index):
        self._stop_typing()
        self.picked_fx = index
        self.selected = None
        self.panel_scroll = 0

    def add_fx(self, at):
        effects_ = self.model.setdefault("effects", [])
        if len(effects_) >= MAX_EFFECTS:
            self._flash(f"A pattern can have up to {MAX_EFFECTS} effects.", RED)
            return None
        effects_.append({"at": round(_clamp(at, 0, self._get(("p", "duration"))), 3), "do": "shake"})
        self.pick_fx(len(effects_) - 1)
        self._changed()
        return self.picked_fx

    def delete_fx(self, index=None):
        index = self.picked_fx if index is None else index
        effects_ = self.model.get("effects") or []
        if index is None or not 0 <= index < len(effects_):
            return
        effects_.pop(index)
        if not effects_:
            self.model.pop("effects", None)
        self.picked_fx = None
        self._changed()

    def _fx_x(self, fx):
        return self._x(fx.get("at", 0))

    def _fx_now(self, t):
        """What the attack's effects show at t: ((dx, dy) shaking, (colour, alpha) or None, [effects])."""
        shake, flash, spots = (0, 0), None, []
        if self.pattern is None:
            return shake, flash, spots
        box = self._box()
        for event in self.pattern.effects:
            dt = t - event["at"]
            if dt < 0:
                continue
            if event["do"] == "shake" and dt < event["time"]:
                strength, length = effects.gentle_shake(event["strength"], event["time"])   # (19e)
                shake = effects.shake2(dt, length, strength)
            elif event["do"] == "flash" and dt < event["time"]:
                flash = (event["rgb"], 1 - dt / event["time"])
            elif event["do"] == "effect" and not effects.done(event["effect"], dt):
                spots.append((event["effect"], box.left + box.width * event["x"], box.top + box.height * event["y"], dt))
        return shake, flash, spots

    # --- Values ---

    def _get(self, address) -> Any:
        where, key = address
        if where == "p":
            if key == "box_w":
                return self.model.get("box", [280, 200])[0]
            if key == "box_h":
                return self.model.get("box", [280, 200])[1]
            return self.model.get(key, {"duration": 6, "target": "one", "state": "red", "direction": "down"}.get(key))
        if where == "t":
            return getattr(self, key)
        if where == "e":   # (19d) the picked effect
            fx = self.fx
            name = key[3:]
            if fx is None:
                return None
            if name == "time":
                return fx.get("time", FX_TIME.get(fx.get("do"), 0.3))
            return fx.get(name, FX_DEFAULTS.get(name))
        spawner = self.spawner
        if key == "aim_mode":
            aim = spawner.get("aim")
            return "angle" if aim is not None and not isinstance(aim, str) else aim
        return spawner.get(key, DEFAULTS.get(key))

    def _set(self, address, value, commit=True):
        where, key = address
        if where == "t":
            setattr(self, key, value)
            if key == "strength" and self.testing:
                self._start_test()
            return
        if where == "e":   # (19d)
            fx = self.fx
            if fx is not None:
                name = key[3:]
                if name == "do" and value != fx.get("do"):
                    at = fx.get("at", 0)
                    fx.clear()
                    fx.update({"at": at, "do": value})
                    if value == "effect":
                        fx["effect"] = "sparkles"
                elif value is None:
                    fx.pop(name, None)
                else:
                    fx[name] = value
            self._changed(commit)
            return
        if where == "p":
            if key in ("box_w", "box_h"):
                box = list(self.model.get("box", [280, 200]))
                box[0 if key == "box_w" else 1] = int(value)
                self.model["box"] = box
            elif key in ("state", "direction") and value == {"state": "red", "direction": "down"}[key]:
                self.model.pop(key, None)   # (19a: the usual, left out)
            else:
                self.model[key] = value
        else:
            spawner = self.spawner
            if key == "makes":   # (19a) start a platform or switch from sensible settings
                self._make(spawner, value)
                self._changed(commit)
                return
            if key == "aim_mode":
                if value == "angle":
                    if not isinstance(spawner.get("aim"), (int, float, list)):
                        spawner["aim"] = 90
                elif value is None:
                    spawner.pop("aim", None)
                else:
                    spawner["aim"] = value
            elif value is None:
                spawner.pop(key, None)
            else:
                spawner[key] = value
            if key == "kind" and value != "normal":
                spawner.pop("color", None)
            if key == "every" and value is None:
                spawner.pop("times", None)
                spawner.pop("until", None)
            count = spawner.get("count", 1)
            if spawner.get("gap", 0) >= count:
                spawner["gap"] = max(0, count - 1)
                if not spawner["gap"]:
                    spawner.pop("gap")
        self._changed(commit)

    def _step_number(self, address, part, direction, big=False):
        spec: Any = NUMBERS[address[1]]
        low: Any
        low, high, step = spec[1], spec[2], spec[3] * (10 if big else 1)
        value = self._get(address)
        none_word, whole = spec[5], spec[6]
        if value is None:   # "once", "no limit", "auto": start from a sensible number
            start = {"every": 0.5, "times": 1, "until": max(0.0, self._get(("p", "duration")) - LATE), "on_from": 1.0,
                     "on_until": max(0.0, self._get(("p", "duration")) - 1)}.get(address[1], 0.5)
            self._set(address, _num(start, whole))
            return
        if isinstance(value, list):
            values = list(value)
            values[part] = _clamp(_snap(values[part] + direction * step, spec[3]), low, high)
            if values[0] > values[1]:
                values[1 - part] = values[part]
            self._set(address, [_num(v, whole) for v in values], commit=True)
            return
        new = _snap(value + direction * step, spec[3])
        if none_word and address[1] in ("every", "times") and new < low - 1e-9:
            self._set(address, None)
            return
        self._set(address, _num(_clamp(new, low, high), whole))

    @staticmethod
    def _make(spawner, makes):
        """(19a) A spawner becomes a bullet, platform or switch maker, with settings that suit it."""
        for key in ("size", "kind", "color", "image", "shape", "hp", "platform", "width", "on_from", "on_until",
                    "count", "line", "gap", "spread", "jitter"):
            spawner.pop(key, None)
        if makes == "bullet":
            spawner.pop("makes", None)
            spawner.update(speed=150, size=6, every=spawner.get("every") or 0.5)
            spawner.pop("life", None)
            return
        spawner["makes"] = makes
        spawner.update({"speed": 0, "life": 20})
        spawner.pop("every", None)
        spawner.pop("times", None)
        spawner.pop("until", None)
        spawner.pop("aim", None)
        spawner["from"] = "point"   # (in the box, where you can stand on it or touch it)
        spawner["x"] = spawner.get("x") if isinstance(spawner.get("x"), (int, float)) else 0.5
        spawner["y"] = spawner.get("y") if isinstance(spawner.get("y"), (int, float)) else 0.7
        if makes == "platform":
            spawner.update(platform="green", width=60)

    def _cycle_mode(self, address):
        """The ~ switch: one value, random between two, or (where there is one) its 'not set' word."""
        spec: Any = NUMBERS[address[1]]
        value = self._get(address)
        ranged, none_word, whole = spec[4], spec[5], spec[6]
        modes = (["one", "range"] if ranged else ["one"]) + (["none"] if none_word else [])
        mode = "none" if value is None else "range" if isinstance(value, list) else "one"
        nxt = modes[(modes.index(mode) + 1) % len(modes)]
        if nxt == "none":
            self._set(address, None)
        elif nxt == "range":
            base: Any = value if value is not None else 0.5
            width: Any = max(spec[3] * 4, abs(base) * 0.25)
            self._set(address, [_num(_clamp(_snap(base - width / 2, spec[3]), spec[1], spec[2]), whole),
                                _num(_clamp(_snap(base + width / 2, spec[3]), spec[1], spec[2]), whole)])
        else:
            if value is None:
                self._step_number(address, 0, 0)
            else:
                self._set(address, _num((value[0] + value[1]) / 2, whole) if isinstance(value, list) else value)

    def _choose(self, address, options: Any, direction):
        value = self._get(address)
        index = options.index(value) if value in options else 0
        self._set(address, options[(index + direction) % len(options)])

    # --- Typing into a box ---

    def _start_typing(self, address, part=None, kind="number"):
        self._stop_typing()
        value = self._get(address)
        if kind == "text":
            text = str(value or "")
        elif isinstance(value, list):
            text = _show(value[part])
        else:
            text = "" if value is None else _show(value)
        self.typing = {"address": address, "part": part, "kind": kind, "text": text, "fresh": True}
        pygame.key.start_text_input()

    def _stop_typing(self, commit=True):
        typing, self.typing = self.typing, None
        if typing is None:
            return
        pygame.key.stop_text_input()
        if not commit:
            return
        address, text = typing["address"], typing["text"].strip()
        if typing["kind"] == "text":
            limit = MAX_NAME if address == ("p", "name") else MAX_SPAWNER_NAME
            if text and text != self._get(address):
                self._set(address, text[:limit])
            return
        spec = NUMBERS[address[1]]
        if not text:
            if spec[5]:
                self._set(address, None)
            return
        try:
            number = float(text)
        except ValueError:
            self._flash(f"'{text}' isn't a number.", RED)
            return
        number = _num(_clamp(number, spec[1], spec[2]), spec[6])
        value = self._get(address)
        if isinstance(value, list):
            values = list(value)
            values[typing["part"]] = number
            values.sort()
            number = values
        if number != value:
            self._set(address, number)

    def _type_event(self, evt):
        typing = self.typing
        if evt.type == pygame.TEXTINPUT:
            allowed = evt.text if typing["kind"] == "text" else "".join(c for c in evt.text if c in "0123456789.-")
            if typing["fresh"] and typing["kind"] == "number":
                typing["text"] = ""   # typing replaces the number that was there
            typing["fresh"] = False
            limit = MAX_NAME if typing["address"] == ("p", "name") else MAX_SPAWNER_NAME if typing["kind"] == "text" else 8
            typing["text"] = (typing["text"] + allowed)[:limit]
        elif evt.type == pygame.KEYDOWN:
            typing["text"] = clip_key(evt, typing["text"])   # (19e fix 2)
            if evt.key == pygame.K_BACKSPACE:
                typing["text"] = typing["text"][:-1]
                typing["fresh"] = False
            elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
                self._stop_typing()
            elif evt.key == pygame.K_ESCAPE:
                self._stop_typing(commit=False)

    # --- Testing (Space) ---

    def start_test(self):
        self._stop_typing()
        if self.pattern is None:
            self._flash("Add a spawner first: click in the box." if not self.model["spawners"]
                        else (self.problems[0] if self.problems else "It can't play like this."), RED)
            return
        self.testing = True
        self._start_test()

    def _start_test(self):
        wave = Wave([(self.pattern, self.strength, None)], seed=self.seed + int(time.time() * 1000) % 9973,
                    center=BOX_CENTER)
        self.test = {"wave": wave, "hits": 0, "grazes": 0, "done": False}

    def _stop_test(self):
        self.testing = False
        self.test = None

    # --- Each frame ---

    def update(self, dt, keys):
        if not self.visible:
            return
        now = time.time()
        if self.testing and self.test and not self.test["done"]:
            wave = self.test["wave"]
            hits, grazes = wave.update(dt, _move(keys), _fire(keys))
            self.test["hits"] += len(hits)
            self.test["grazes"] += grazes
            if self.invincible:
                wave.soul.invincible = 0.0
            if wave.done:
                self.test["done"] = True
                self._flash(f"Done: hit {self.test['hits']} time{'s' if self.test['hits'] != 1 else ''}, "
                            f"{self.test['grazes']} graze{'s' if self.test['grazes'] != 1 else ''}. "
                            "Space plays it again.", WHITE)
        elif not self.testing:
            self._show_time(self.scrub, budget=0.012)
        if self.analysis_due and now >= self.analysis_due:
            self._analyse()
        if self.analysis is not None and self.analysis[1] is not None:
            self.report = self.analysis[1]
            self.analysis = None
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            save_draft(self.place, self.pattern_id, self.model)
        self._hover(dt)

    def _analyse(self):
        self.analysis_due = 0.0
        data, place = copy.deepcopy(self.model), self.place
        job: Any = [None, None]
        self.analysis = job

        def work():
            try:
                job[1] = analyse(data, place)
            except Exception as err:   # a broken pattern must never take the editor down
                print(f"[patterns] couldn't check the pattern: {err}")
        job[0] = threading.Thread(target=work, name="pattern-check", daemon=True)
        job[0].start()

    def wait_analysis(self):
        """(Tests) Finish checking the pattern now."""
        if self.analysis_due:
            self._analyse()
        if self.analysis is not None:
            self.analysis[0].join()
            self.report = self.analysis[1]
            self.analysis = None

    # --- The attack at the marker (scrubbing) ---

    def _new_sim(self):
        if self.pattern is None:
            return None
        wave = Wave([(self.pattern, 1.0, None)], seed=self.seed, center=BOX_CENTER)
        wave.ghost = True   # (19a: the SOUL starts where the pattern says, and stays there)
        self.snaps = {0: (0.0, wave.snapshot())}
        return wave

    def _show_time(self, t: Any, budget=None):
        """Bring the preview to `t` seconds. budget: seconds to spend this frame (it catches up
        over the next frames). Returns True once it's there."""
        if self.sim is None:
            self.sim = self._new_sim()
        wave = self.sim
        if wave is None:
            return True
        t = min(t, wave.duration)
        if wave.time > t + STEP / 2:
            best = max(k for k, (when, snapped) in self.snaps.items() if when <= t + 1e-9)
            wave.restore(self.snaps[best][1])
        began = time.perf_counter()
        while wave.time + STEP / 2 < t and not wave.done:
            wave.run_to(wave.time + STEP)
            k = int((wave.time + 1e-9) // SNAP_EVERY)
            if k not in self.snaps:
                self.snaps[k] = (wave.time, wave.snapshot())
            if budget is not None and time.perf_counter() - began > budget:
                return False
        return True

    # --- The timeline's scale ---

    def _fit(self):
        self.fitted = True
        self.pps = TRACK.width / (self._get(("p", "duration")) + 0.4)
        self.t0 = 0.0

    def _x(self, t):
        return TRACK.x + (t - self.t0) * self.pps

    def _t(self, x):
        return self.t0 + (x - TRACK.x) / self.pps

    def _zoom(self, steps, around_x):
        fit = TRACK.width / (self._get(("p", "duration")) + 0.4)
        t = self._t(around_x)
        self.pps = _clamp(self.pps * (1.25 ** steps), fit, 800)
        self.fitted = abs(self.pps - fit) < 1e-6
        self.t0 = t - (around_x - TRACK.x) / self.pps
        self._pan(0)

    def _pan(self, seconds):
        visible: Any = TRACK.width / self.pps
        end: Any = self._get(("p", "duration")) + 0.4
        self.t0 = _clamp(self.t0 + seconds, 0, max(0.0, end - visible))

    # --- Input ---

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            self._key(evt)
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            if self.drag is not None:   # (the button went up outside the window)
                self._drop()
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEMOTION and self.drag is not None:
            self._drag_to(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP and evt.button == 1 and self.drag is not None:
            self._drag_to(evt.pos)
            self._drop()
        elif evt.type == pygame.MOUSEWHEEL:
            self._wheel(evt.y, pygame.mouse.get_pos())

    def _key(self, evt):
        key = evt.key
        mods = pygame.key.get_mods()
        ctrl = mods & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0))
        shift = mods & getattr(pygame, "KMOD_SHIFT", 0)
        if key == pygame.K_ESCAPE:
            if self.drag is not None:
                self._drop()
            elif self.testing:
                self._stop_test()
            else:
                self.leave()
            return
        if key == pygame.K_SPACE:
            if self.testing and self.test and not self.test["done"]:
                self._stop_test()
            else:
                self.start_test()
            return
        if ctrl and key == pygame.K_s:
            self.save()
            return
        if self.testing:
            return   # the arrow keys move the heart
        if ctrl and key == pygame.K_z:
            if shift:
                self.redo()
            else:
                self.undo()
        elif ctrl and key == pygame.K_y:
            self.redo()
        elif ctrl and key == pygame.K_c:
            self.copy_spawner()
        elif ctrl and key == pygame.K_v:
            self.paste_spawner()
        elif ctrl and key == pygame.K_d:
            self.duplicate_spawner()
        elif key == pygame.K_DELETE:
            if self.fx is not None:
                self.delete_fx()
            else:
                self.delete_spawner()
        elif key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            self._nudge(key, big=shift)

    def _nudge(self, key, big: Any = False):
        spawner = self.spawner
        if spawner is None:
            return
        dx = (key == pygame.K_RIGHT) - (key == pygame.K_LEFT)
        dy = (key == pygame.K_DOWN) - (key == pygame.K_UP)
        step = 0.05 if big else 0.01
        origin = spawner.get("from", "top")
        moved = False
        for axis, d, ok in (("x", dx, origin in ("top", "bottom", "point")), ("y", dy, origin in ("left", "right", "point"))):
            value = spawner.get(axis)
            if not d or not ok or value is None or spawner.get("line"):
                continue
            if isinstance(value, list):
                shift = _clamp(d * step, -min(value), 1 - max(value))
                spawner[axis] = [round(v + shift, 3) for v in value]
            else:
                spawner[axis] = round(_clamp(value + d * step, 0, 1), 3)
            moved = True
        if not moved and dx:   # nothing to move in the box: move it in time
            spawner["start"] = round(_clamp(spawner.get("start", 0.3) + dx * SNAP_TIME, 0, 20), 3)
            if "until" in spawner:
                spawner["until"] = round(_clamp(spawner["until"] + dx * SNAP_TIME, 0, 20), 3)
            moved = True
        if moved:
            self._changed(merge="nudge")

    def _press(self, pos, button: Any):
        item = self._hot_at(pos)
        action: Any = None if item is None else item.right if button == 3 else item.click
        if action is not None:
            action()
            play_sound("click")
            return
        if item is not None and not (AREA.collidepoint(pos) or TRACK.collidepoint(pos)):
            return   # (only explains something)
        if button == 3 and not self.testing and TRACK.collidepoint(pos) and FX_TOP <= pos[1] < FX_TOP + FX_H:
            near = self._fx_near(pos[0])   # (19d) right-click an effect: it's gone
            if near is not None:
                self.delete_fx(near)
            return
        if button != 1:
            return
        if self.testing:
            return
        if AREA.collidepoint(pos):
            self._press_box(pos)
        elif TRACK.collidepoint(pos):
            self._press_track(pos)
        elif LABELS.collidepoint(pos):
            index = self.row_top + (pos[1] - ROW_TOP) // ROW_H
            self.select(index if 0 <= index < len(self.model["spawners"]) else None)

    def _wheel(self, amount, pos):
        if PANEL.collidepoint(pos):
            self.panel_scroll = max(0, self.panel_scroll - amount * 30)
        elif LABELS.collidepoint(pos):
            most = max(0, len(self.model["spawners"]) - ROWS)
            self.row_top = int(_clamp(self.row_top - amount, 0, most))
        elif TRACK.collidepoint(pos) and not self.testing:
            if pygame.key.get_mods() & getattr(pygame, "KMOD_SHIFT", 0):
                self._pan(-amount * TRACK.width / self.pps * 0.15)
            else:
                self._zoom(amount, pos[0])

    # --- The box: the heart, markers, resizing, adding spawners ---

    def _box(self):
        width, height = self._get(("p", "box_w")), self._get(("p", "box_h"))
        return pygame.Rect(round(BOX_CENTER[0] - width / 2), round(BOX_CENTER[1] - height / 2), width, height)

    @property
    def heart(self):
        """Where the heart stands, from the box's middle (19a: the pattern's "start")."""
        box = self._box()
        sx, sy = self.model.get("start") or (0.5, 0.5)
        return (sx - 0.5) * box.width, (sy - 0.5) * box.height

    def _heart_pos(self):
        box = self._box()
        hx, hy = self.heart
        return (min(max(BOX_CENTER[0] + hx, box.left + WALL), box.right - WALL),
                min(max(BOX_CENTER[1] + hy, box.top + WALL), box.bottom - WALL))

    def reset_start(self):
        """(19a) The SOUL starts in the middle again."""
        if "start" in self.model:
            del self.model["start"]
            self._changed()

    def _handles(self):
        box = self._box()
        return {"w": pygame.Rect(box.right - 3, box.centery - 9, 14, 18),
                "h": pygame.Rect(box.centerx - 9, box.bottom - 3, 18, 14),
                "both": pygame.Rect(box.right - 3, box.bottom - 3, 14, 14)}

    def _markers(self, index):
        """[(axis, x, y)] for a spawner's draggable markers: its point, or its place on an edge."""
        spawner = self.model["spawners"][index]
        box = self._box()
        origin = spawner.get("from", "top")
        out = []
        if spawner.get("line"):
            return out
        x, y = spawner.get("x"), spawner.get("y")

        def mid(v):
            return (v[0] + v[1]) / 2 if isinstance(v, list) else v
        if origin == "point":
            out.append(("xy", box.left + box.width * mid(x if x is not None else 0.5),
                        box.top + box.height * mid(y if y is not None else 0.0)))
        elif origin in ("top", "bottom") and x is not None:
            out.append(("x", box.left + box.width * mid(x),
                        box.top - EDGE_OUT if origin == "top" else box.bottom + EDGE_OUT))
        elif origin in ("left", "right") and y is not None:
            out.append(("y", box.left - EDGE_OUT if origin == "left" else box.right + EDGE_OUT,
                        box.top + box.height * mid(y)))
        return out

    def _press_box(self, pos):
        mx, my = pos
        for kind, rect in self._handles().items():
            if rect.collidepoint(pos):
                self._begin_drag({"what": "resize", "axis": kind})
                return
        hx, hy = self._heart_pos()
        if math.hypot(mx - hx, my - hy) <= 11:
            self._begin_drag({"what": "heart", "from": self.heart, "start": pos})
            return
        order = list(range(len(self.model["spawners"])))
        if self.selected is not None:
            order.remove(self.selected)
            order.insert(0, self.selected)
        for index in order:
            for axis, x, y in self._markers(index):
                if math.hypot(mx - x, my - y) <= 9:
                    self.select(index)
                    self._begin_drag({"what": "marker", "index": index, "axis": axis})
                    return
        box = self._box()
        start = round(_clamp(_snap(self.scrub, SNAP_TIME), 0, max(0.0, self._get(("p", "duration")) - 1)), 3)
        if box.collidepoint(pos):
            rx, ry = round((mx - box.left) / box.width, 2), round((my - box.top) / box.height, 2)
            if self.add_spawner({"start": start, "every": 0.6, "from": "point", "x": rx, "y": ry, "aim": "soul",
                                 "speed": 150, "size": 6}):
                self._begin_drag({"what": "marker", "index": self.selected, "axis": "xy"})
            return
        band = 30
        side = None
        if box.left <= mx < box.right and box.top - band <= my < box.top:
            side = "top"
        elif box.left <= mx < box.right and box.bottom <= my < box.bottom + band:
            side = "bottom"
        elif box.top <= my < box.bottom and box.left - band <= mx < box.left:
            side = "left"
        elif box.top <= my < box.bottom and box.right <= mx < box.right + band:
            side = "right"
        if side is not None:
            axis = "x" if side in ("top", "bottom") else "y"
            where = (mx - box.left) / box.width if axis == "x" else (my - box.top) / box.height
            if self.add_spawner({"start": start, "every": 0.5, "from": side, axis: round(where, 2),
                                 "speed": 150, "size": 6}):
                self._begin_drag({"what": "marker", "index": self.selected, "axis": axis})
            return
        self.select(None)

    # --- The timeline: the marker, the length, spawners' bars ---

    def _shots(self, spawner):
        """When a spawner shoots, at strength 1."""
        duration = self._get(("p", "duration"))
        start = spawner.get("start", 0.3)
        every, times = spawner.get("every"), spawner.get("times")
        until = spawner.get("until")
        if until is None:
            until = duration - LATE
        out, t = [], start
        while t <= until + 1e-9 and t < duration and len(out) < 2000 and (times is None or len(out) < times):
            out.append(t)
            if not every:
                break
            t += every
        return out

    def _bar(self, index):
        """(x where it starts, x where its last shot is) on the timeline."""
        spawner = self.model["spawners"][index]
        shots = self._shots(spawner)
        start = spawner.get("start", 0.3)
        end = shots[-1] if shots else start
        return self._x(start), self._x(end)

    def _fx_near(self, mx):
        """(19d) The effect on the Effects row nearest mx (within a few pixels), or None."""
        best = None
        for i, fx in enumerate(self.model.get("effects") or []):
            d = abs(self._fx_x(fx) - mx)
            if d <= 7 and (best is None or d < best[0]):
                best = (d, i)
        return best[1] if best else None

    def _press_track(self, pos):
        mx, my = pos
        duration = self._get(("p", "duration"))
        if FX_TOP <= my < FX_TOP + FX_H:   # (19d) the Effects row
            near = self._fx_near(mx)
            if near is None:
                near = self.add_fx(_snap(self._t(mx), SNAP_TIME))
            else:
                self.pick_fx(near)
            if near is not None:
                self._begin_drag({"what": "fx", "index": near})
            return
        if my < ROW_TOP:   # the ruler
            if abs(mx - self._x(duration)) <= 7:
                self._begin_drag({"what": "length"})
            else:
                self._begin_drag({"what": "scrub"})
                self._drag_to(pos)
            return
        index = self.row_top + (my - ROW_TOP) // ROW_H
        spawners = self.model["spawners"]
        if 0 <= index < len(spawners) and index < self.row_top + ROWS:
            x0, x1 = self._bar(index)
            spawner = spawners[index]
            part = None
            if spawner.get("every"):
                if abs(mx - x0) <= 6:
                    part = "start"
                elif abs(mx - x1) <= 6:
                    part = "times" if spawner.get("times") else "until"
                elif x0 < mx < x1:
                    part = "move"
            elif abs(mx - x0) <= 8:
                part = "move"
            if part is not None:
                self.select(index)
                self._begin_drag({"what": "bar", "index": index, "part": part, "t": self._t(mx),
                                  "start": spawner.get("start", 0.3), "until": spawner.get("until")})
                return
        self._begin_drag({"what": "scrub"})
        self._drag_to(pos)

    # --- Dragging ---

    def _begin_drag(self, drag):
        self.drag = drag

    def _drag_to(self, pos):
        drag = self.drag
        if drag is None:
            return
        mx, my = pos
        what = drag["what"]
        if what == "scrub":
            self.scrub = round(_clamp(self._t(mx), 0, self._get(("p", "duration"))), 3)
            return
        if what == "fx":   # (19d) an effect moved along its row
            fx: Any = (self.model.get("effects") or [None] * (drag["index"] + 1))[drag["index"]]
            if fx is not None:
                fx["at"] = round(_clamp(_snap(self._t(mx), SNAP_TIME), 0, self._get(("p", "duration"))), 3)
                self.scrub = fx["at"]
                self._changed(commit=False)
            return
        if what == "strength":
            spec: Any = NUMBERS["strength"]
            track = self.strength_track
            value = spec[1] + (mx - track.x) / track.width * (spec[2] - spec[1])
            self.strength = _clamp(_snap(value, spec[3]), spec[1], spec[2])
            return
        if what == "heart":
            sx, sy = drag["start"]
            fx, fy = drag["from"]
            box = self._box()
            hx = _clamp(fx + mx - sx, -box.width / 2 + WALL, box.width / 2 - WALL)
            hy = _clamp(fy + my - sy, -box.height / 2 + WALL, box.height / 2 - WALL)
            self.model["start"] = [round(0.5 + hx / box.width, 3), round(0.5 + hy / box.height, 3)]   # (19a: saved)
            if self.model["start"] == [0.5, 0.5]:
                del self.model["start"]
            self._changed(commit=False)
            return
        if what == "resize":
            box = list(self.model.get("box", [280, 200]))
            if drag["axis"] in ("w", "both"):
                box[0] = int(_clamp(_snap(2 * abs(mx - BOX_CENTER[0]), 10), BOX_MIN[0], BOX_MAX[0]))
            if drag["axis"] in ("h", "both"):
                box[1] = int(_clamp(_snap(2 * abs(my - BOX_CENTER[1]), 10), BOX_MIN[1], BOX_MAX[1]))
            self.model["box"] = box
            self._changed(commit=False)
            return
        if what == "length":
            self.model["duration"] = _num(_clamp(_snap(self._t(mx), 0.1), 1, 20), False)
            fitted = self.fitted
            self.fitted = False   # (the view stays put while dragging)
            self._changed(commit=False)
            self.fitted = fitted
            return
        if what == "marker":
            spawner = self.model["spawners"][drag["index"]]
            box = self._box()
            for axis, coord, low, size in (("x", mx, box.left, box.width), ("y", my, box.top, box.height)):
                if axis not in drag["axis"] and drag["axis"] != "xy":
                    continue
                where = round(_clamp((coord - low) / size, 0, 1), 2)
                value = spawner.get(axis)
                if isinstance(value, list):
                    half = (value[1] - value[0]) / 2
                    where = _clamp(where, half, 1 - half)
                    spawner[axis] = [round(where - half, 2), round(where + half, 2)]
                else:
                    spawner[axis] = where
            self._changed(commit=False)
            return
        if what == "bar":
            spawner: Any = self.model["spawners"][drag["index"]]
            delta = _snap(self._t(mx) - drag["t"], SNAP_TIME)
            part = drag["part"]
            if part in ("start", "move"):
                start = round(_clamp(drag["start"] + delta, 0, 20), 3)
                if part == "move" and drag["until"] is not None:
                    start = round(_clamp(start, 0, 20 - (drag["until"] - drag["start"])), 3)
                    spawner["until"] = round(drag["until"] + (start - drag["start"]), 3)
                spawner["start"] = start
            elif part == "until":
                spawner["until"] = round(_clamp(_snap(self._t(mx), SNAP_TIME), spawner.get("start", 0.3), 20), 3)
            elif part == "times":
                every = spawner["every"]
                spawner["times"] = int(_clamp((self._t(mx) - spawner.get("start", 0.3)) // every + 1, 1, 1000))
            self._changed(commit=False)

    def _drop(self):
        drag, self.drag = self.drag, None
        if drag["what"] == "scrub":
            return
        if drag["what"] == "strength":
            if self.testing:
                self._start_test()   # (a new strength starts it again)
            return
        if drag["what"] == "length" and self.fitted:
            self._fit()
        self._changed()
        if drag["what"] == "bar":
            spawner = self.model["spawners"][drag["index"]]
            shots = self._shots(spawner)
            duration = self._get(("p", "duration"))
            stop = spawner.get("until", duration - LATE)
            if spawner.get("every") and stop > duration - LATE + 1e-6:
                self._flash(f"Past the shaded part: in a battle, bullets shot in the last {LATE:g} seconds end "
                            "with the attack almost at once.", WARN)
            elif not shots:
                self._flash("It doesn't shoot at all now (it starts after it stops).", WARN)

    # --- Messages ---

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_box(surface)
        self._draw_status(surface)
        self._draw_panel(surface)
        self._draw_timeline(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 6, TOP.bottom), (PANEL.left - 6, TIMELINE.top - 4))
        pygame.draw.line(surface, DARK, (0, TIMELINE.top - 2), (1279, TIMELINE.top - 2))
        self._draw_flash(surface)
        self._draw_help(surface, dragging=self.drag is not None)

    # The top bar

    def _draw_top(self, surface):
        y = 9
        buttons = [("Undo", self.undo, self.hist_i > 0 and not self.testing, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.hist_i < len(self.history) - 1 and not self.testing, "Redo (Ctrl+Y)."),
                   ("Stop" if self.testing else "Test", self._stop_test if self.testing else self.start_test, True,
                    "Play it now with your heart (Space). Arrow keys move."),
                   ("Save", self.save, not self.place.read_only, "Save it (Ctrl+S)."),
                   ("Back", self.leave, True, "Back to the pattern list (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 14
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled,
                         active=text == "Stop")
            right -= width + 2
        x = self._text_box(surface, pygame.Rect(8, y - 1, 196, 32), ("p", "name"),
                           "The pattern's name (its file name comes from it). Click to change it.")
        x = self._number(surface, x + 12, y, ("p", "duration"), label=True, width=40, suffix="s")
        x = self._number(surface, x + 12, y, ("p", "box_w"), label=True, width=52)
        x = self._number(surface, x + 4, y, ("p", "box_h"), label=True, width=52)
        label = self._text(surface, CHOICES["target"][0], (x + 12, y + 2), GREY)
        self.hot.append(Hot((x + 12, y, label, 30), None, CHOICES["target"][1]))
        x += 12 + label + 6
        self._choice(surface, x, y, max(80, min(150, right - 8 - x)), ("p", "target"), ["one", "all"], TARGET_NAMES)

    def _text_box(self, surface, rect, address, tip):
        typing: Any = self.typing if self.typing is not None and self.typing["address"] == address else None
        hovered = rect.collidepoint(pygame.mouse.get_pos())
        border = YELLOW if typing else WHITE if hovered else DARK
        pygame.draw.rect(surface, border, rect, width=2)
        text = typing["text"] if typing else str(self._get(address) or "")
        image = self.small.render(_tail(self.small, text, rect.width - 20) if typing else fit_text(self.small, text, rect.width - 14),
                                  True, WHITE)
        surface.blit(image, (rect.x + 8, rect.centery - image.get_height() // 2))
        if typing and int(time.time() * 2) % 2 == 0:
            surface.fill(WHITE, (rect.x + 10 + image.get_width(), rect.y + 7, 3, rect.height - 14))
        self.hot.append(Hot(rect, lambda: self._start_typing(address, kind="text"), tip))
        return rect.right

    def _number(self, surface, x, y, address, label=False, width=56, suffix="", label_w=None):
        """A number with - and + (and the ~ switch where it can be random). Returns where it ends."""
        spec = NUMBERS[address[1]]
        tip: Any = spec[7]
        if label:
            w = self._text(surface, spec[0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, w, 30), None, tip))
            x += (label_w or w) + 8
        value = self._get(address)
        if spec[4] or spec[5]:
            rect = pygame.Rect(x, y + 3, 22, 24)
            color = YELLOW if rect.collidepoint(pygame.mouse.get_pos()) else GREY
            pygame.draw.rect(surface, color, rect, width=1)
            pygame.draw.line(surface, color, (x + 5, y + 11), (x + 16, y + 11))   # two arrows: "switch"
            pygame.draw.polygon(surface, color, [(x + 16, y + 8), (x + 19, y + 11), (x + 16, y + 14)])
            pygame.draw.line(surface, color, (x + 6, y + 19), (x + 17, y + 19))
            pygame.draw.polygon(surface, color, [(x + 6, y + 16), (x + 3, y + 19), (x + 6, y + 22)])
            modes = ["one value"] + (["random between two"] if spec[4] else []) + ([f"'{spec[5]}'"] if spec[5] else [])
            self.hot.append(Hot(rect, lambda: self._cycle_mode(address),
                                f"Switch: {', '.join(modes[:-1])} or {modes[-1]}. " + tip))
            x += 26
        if value is None:
            self._text(surface, spec[5], (x + 4, y + 2), WHITE)
            return x + 4 + self._width(spec[5])
        parts = value if isinstance(value, list) else [value]
        for part, v in enumerate(parts):
            if part:
                x += self._text(surface, "to", (x + 3, y + 7), GREY, font=self.tiny) + 5
            x = self._number_part(surface, x, y, address, part if len(parts) > 1 else None, v,
                                  width if len(parts) == 1 else 64, tip, narrow=len(parts) > 1)
        if suffix:
            x += self._text(surface, suffix, (x + 2, y + 2), GREY) + 2
        return x

    def _number_part(self, surface, x, y, address, part, value, width, tip, narrow=False):
        side = 14 if narrow else 20
        minus = pygame.Rect(x, y + 3, side, 24)
        box = pygame.Rect(minus.right + 2, y, width, 30)
        plus = pygame.Rect(box.right + 2, y + 3, side, 24)
        mouse = pygame.mouse.get_pos()
        for rect, sign in ((minus, -1), (plus, 1)):
            color = YELLOW if rect.collidepoint(mouse) else GREY
            pygame.draw.rect(surface, color, rect, width=1)
            cx, cy = rect.center
            arm = 3 if narrow else 5
            surface.fill(color, (cx - arm, cy - 1, 2 * arm, 2))
            if sign > 0:
                surface.fill(color, (cx - 1, cy - arm, 2, 2 * arm))
            p = part or 0
            self.hot.append(Hot(rect, lambda s=sign, q=p: self._step_number(address, q, s,
                                                                            _held_shift()),
                                tip + " (Shift: bigger steps.)"))
        typing: Any = (self.typing if self.typing is not None and self.typing["address"] == address
                       and (self.typing["part"] == part or part is None) else None)
        hovered = box.collidepoint(mouse)
        pygame.draw.rect(surface, YELLOW if typing else WHITE if hovered else DARK, box, width=1)
        text = typing["text"] if typing else _show(value)
        image = self.small.render(fit_text(self.small, text, box.width - 2), True, YELLOW if typing else WHITE)
        surface.blit(image, (box.centerx - image.get_width() // 2, box.centery - image.get_height() // 2))
        if typing and int(time.time() * 2) % 2 == 0:
            surface.fill(YELLOW, (box.centerx + image.get_width() // 2 + 2, box.y + 6, 2, box.height - 12))
        self.hot.append(Hot(box, lambda: self._start_typing(address, part), tip + " Click to type a number."))
        return plus.right

    def _choice(self, surface, x, y, width, address, options, names, label=False, label_w=None, swatch=False):
        key = address[1]
        tip = CHOICES[key][1]
        if label:
            w = self._text(surface, CHOICES[key][0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, w, 30), None, tip))
            x += (label_w or w) + 8
        value = self._get(address)
        rect = pygame.Rect(x, y, width, 30)
        hovered = rect.collidepoint(pygame.mouse.get_pos())
        color = YELLOW if hovered else WHITE
        self._text(surface, "<", (rect.x + 2, y + 2), GREY)
        self._text(surface, ">", (rect.right - 2, y + 2), GREY, right=True)
        name = names.get(value, str(value))
        shown = fit_text(self.small, name, rect.width - 48 - (20 if swatch else 0))
        w = self._width(shown)
        cx = rect.centerx + (10 if swatch else 0)
        self._text(surface, shown, (cx, y + 2), color, center=True)
        if swatch:
            surface.fill(color_value(value), (cx - w // 2 - 22, y + 8, 14, 14))
        self.hot.append(Hot(rect, lambda: self._choose(address, options, 1), tip + " (Right-click goes back.)",
                            right=lambda: self._choose(address, options, -1)))
        return rect.right

    def _toggle(self, surface, x, y, address, label=False, label_w=None):
        key = address[1]
        tip = TOGGLES[key][1]
        if label:
            w = self._text(surface, TOGGLES[key][0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, w, 30), None, tip))
            x += (label_w or w) + 8
        value = bool(self._get(address))
        self._button(surface, (x, y, 64, 30), "On" if value else "Off", lambda: self._set(address, not value), tip,
                     active=value)
        return x + 64

    # The box

    def _draw_box(self, surface):
        self._draw_box_inner(surface)
        t = self.test["wave"].time if self.testing and self.test else self.scrub   # (19d) the attack's effects
        shake, flash, spots = self._fx_now(t)
        for kind, x, y, age in spots:
            effects.draw(surface, kind, x, y, age)
        if flash is not None:
            veil = pygame.Surface(AREA.size)
            veil.fill(flash[0])
            veil.set_alpha(round(effects.flash_alpha(170) * flash[1]))
            surface.blit(veil, AREA.topleft)
        if shake != (0, 0):
            area = surface.subsurface(AREA).copy()
            surface.fill((0, 0, 0), AREA)
            surface.blit(area, (AREA.x + shake[0], AREA.y + shake[1]))

    def _draw_box_inner(self, surface):
        box = self._box()
        wave = self.test["wave"] if self.testing and self.test else self.sim
        pygame.draw.rect(surface, WHITE, box.inflate(8, 8), width=4)
        if wave is not None:
            souldraw.draw_under(surface, wave)   # (19a)
            for b in wave.bullets:
                x, y = round(b.x), round(b.y)
                inside = box.left - b.r <= b.x <= box.right + b.r and box.top - b.r <= b.y <= box.bottom + b.r
                if not inside:
                    if self.testing or not AREA.inflate(-4, -4).collidepoint((x, y)):
                        continue
                    pygame.draw.circle(surface, OUTSIDE, (x, y), max(2, round(b.r)), width=1)
                    continue
                souldraw.draw_bullet(surface, b, self._image(b.image) if b.image else None)
                if self.show_hits:
                    pygame.draw.circle(surface, YELLOW, (x, y), max(1, round(b.r * HIT_SCALE)), width=1)
        if self.testing and self.test:
            soul = self.test["wave"].soul
            souldraw.draw_over(surface, self.test["wave"])   # (19a)
            souldraw.draw_hint(surface, self.tiny, self.test["wave"], self.test["wave"].time)
            if self.show_hits:
                pygame.draw.circle(surface, YELLOW, (round(soul.x), round(soul.y)), SOUL_RADIUS, width=1)
            return
        self._draw_markers(surface, box)
        hx, hy = (self.sim.soul.x, self.sim.soul.y) if self.sim is not None else self._heart_pos()
        state = self._get(("p", "state"))
        souldraw.draw_soul(surface, hx, hy, "red", outline=state, flip=state == "yellow"
                           and self._get(("p", "direction")) == "down")
        if self.show_hits:
            pygame.draw.circle(surface, YELLOW, (round(hx), round(hy)), SOUL_RADIUS, width=1)
        self.hot.append(Hot((hx - 11, hy - 11, 22, 22), None,
                            "Your heart. Drag it to where the SOUL starts (in tests and battles too), and to see how "
                            "bullets aimed at it react (it stands still here)."))
        mouse = pygame.mouse.get_pos()
        for kind, rect in self._handles().items():
            surface.fill(YELLOW if rect.collidepoint(mouse) or (self.drag or {}).get("axis") == kind
                         and (self.drag or {}).get("what") == "resize" else GREY, rect)
            self.hot.append(Hot(rect, None, "Drag to resize the box (it grows from the middle)."))
        if not self.model["spawners"]:
            self._text(surface, "Click in the box (or just outside an edge) to add a spawner", (BOX_CENTER[0], box.bottom + 18),
                       GREY, center=True)

    def _draw_markers(self, surface, box):
        for index in range(len(self.model["spawners"])):
            selected = index == self.selected
            color = YELLOW if selected else DARK
            for axis, x, y in self._markers(index):
                x, y = round(x), round(y)
                if axis == "xy":
                    pygame.draw.rect(surface, color, (x - 5, y - 5, 11, 11), width=2)
                else:
                    points = {"top": [(x - 6, y - 6), (x + 6, y - 6), (x, y + 2)],
                              "bottom": [(x - 6, y + 6), (x + 6, y + 6), (x, y - 2)],
                              "left": [(x - 6, y - 6), (x - 6, y + 6), (x + 2, y)],
                              "right": [(x + 6, y - 6), (x + 6, y + 6), (x - 2, y)]}
                    pygame.draw.polygon(surface, color, points[self.model["spawners"][index].get("from", "top")])
        spawner = self.spawner
        if spawner is None:
            return
        origin = spawner.get("from", "top")
        edges = EDGES if origin == "edges" else (origin,) if origin in EDGES else ()
        for edge in edges:
            line = {"top": ((box.left, box.top - 8), (box.right, box.top - 8)),
                    "bottom": ((box.left, box.bottom + 7), (box.right, box.bottom + 7)),
                    "left": ((box.left - 8, box.top), (box.left - 8, box.bottom)),
                    "right": ((box.right + 7, box.top), (box.right + 7, box.bottom))}[edge]
            pygame.draw.line(surface, YELLOW, line[0], line[1], 2)
        hx, hy = self._heart_pos()
        if origin == "soul":
            pygame.draw.circle(surface, YELLOW, (round(hx), round(hy)), round(spawner.get("radius", 150)), width=1)
        if origin == "random":
            pygame.draw.rect(surface, YELLOW, box.inflate(-24, -24), width=1)
            if spawner.get("away"):
                pygame.draw.circle(surface, YELLOW, (round(hx), round(hy)), round(spawner["away"]), width=1)
        aim = spawner.get("aim")
        if isinstance(aim, (int, float, list)):
            angles = aim if isinstance(aim, list) else [aim]
            markers = self._markers(self.selected)
            ox, oy = (markers[0][1], markers[0][2]) if markers else {
                "top": (box.centerx, box.top - EDGE_OUT), "bottom": (box.centerx, box.bottom + EDGE_OUT),
                "left": (box.left - EDGE_OUT, box.centery), "right": (box.right + EDGE_OUT, box.centery)}.get(
                origin, (box.centerx, box.centery))
            for angle in angles:
                ex, ey = ox + math.cos(math.radians(angle)) * 40, oy + math.sin(math.radians(angle)) * 40
                pygame.draw.line(surface, YELLOW, (round(ox), round(oy)), (round(ex), round(ey)), 2)
                pygame.draw.circle(surface, YELLOW, (round(ex), round(ey)), 3)

    def _image(self, name):
        if name not in self.image_cache:
            self.image_cache[name] = None
            if self.place.images is not None:
                try:
                    image = pygame.image.load(str(self.place.images / f"{name}.png"))
                    self.image_cache[name] = pygame.transform.scale(image, (image.get_width() * 2, image.get_height() * 2))
                except (pygame.error, OSError) as err:
                    print(f"[patterns] bullet image {name}: {err}")
        return self.image_cache[name]

    def _draw_status(self, surface):
        y = STATUS_Y
        x = 12
        if self.testing and self.test:
            wave = self.test["wave"]
            x += self._text(surface, f"{wave.time:4.1f} / {wave.duration:g} s", (x, y)) + 22
            x += self._text(surface, f"Hits {self.test['hits']}", (x, y)) + 22
            x += self._text(surface, f"Grazes {self.test['grazes']}", (x, y)) + 22
            x += self._text(surface, f"Strength {self.strength:g}", (x, y), GREY) + 20
        else:
            shown = self.sim.time if self.sim is not None else self.scrub
            x += self._text(surface, f"{shown:4.2f} / {self._get(('p', 'duration')):g} s", (x, y)) + 20
            now = len(self.sim.bullets) if self.sim is not None else 0
            x += self._text(surface, f"Bullets {now}", (x, y)) + 20
            most = "..." if self.report is None or self.analysis_due or self.analysis else str(self.report.peak)
            w = self._text(surface, f"Most {most}", (x, y), GREY)
            self.hot.append(Hot((x, y, w, 26), None, "The most bullets on screen at once, at strength 1 (the "
                                                     "limit is 400; any more are left out)."))
            x += w + 20
        warnings = self._warnings() if not self.testing else []
        if warnings:
            text = f"! {len(warnings)}"
            w = self._width(text)
            rect = pygame.Rect(x, y - 2, w + 8, 28)
            self._text(surface, text, (rect.x + 4, y), WARN)
            self.hot.append(Hot(rect, lambda: self.select(None), f"{len(warnings)} warning{'s' if len(warnings) > 1 else ''} "
                                "(they never stop you saving):\n" + "\n".join(warnings) + "\n(Click to list them.)"))
        right = AREA.right - 10
        for text, action, tip, active in (
                ("Shuffle", self.shuffle, "Try another seed, to see other versions of the random values.", False),
                ("Hit areas", lambda: setattr(self, "show_hits", not self.show_hits),
                 "Show what really hits: bullets hit a little inside what's drawn (and pictures hit as a "
                 "circle of their size).", self.show_hits)):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 4, width, 32), text, action, tip, active=active)
            right -= width + 6

    def _warnings(self):
        out = list(self.problems)
        if self.report is not None:
            names = [s.get("name") or f"Spawner {i + 1}" for i, s in enumerate(self.model["spawners"])]
            for index, text in self.report.warnings:
                out.append(f"{names[index]}: {text}" if index is not None and index < len(names) else text)
        return out

    # The settings panel

    def _draw_panel(self, surface):
        x, y = PANEL.x + 8, PANEL.y
        if self.testing:
            self._draw_test_panel(surface, x, y)
            return
        if self.fx is not None:   # (19d)
            self._draw_fx_panel(surface, x, y)
            return
        spawner = self.spawner
        if spawner is None:
            self._draw_overview(surface, x, y)
            return
        count = len(self.model["spawners"])
        self._text(surface, f"Spawner {self.selected + 1} of {count}", (x, y), GREY, font=self.tiny)
        self._text_box(surface, pygame.Rect(x, y + 18, PANEL.width - 16, 32), ("s", "name"),
                       "This spawner's name, shown on the timeline. Click to change it.")
        rows = self._rows(spawner)
        label_w = self._label_w()
        top = y + 58
        bottom = PANEL.bottom
        heights: Any = [row[-1] if row[0] == "text" else 32 for row in rows]
        total = sum(heights)
        most = max(0, total - (bottom - top))
        self.panel_scroll = min(self.panel_scroll, most)
        row_y: Any = top - self.panel_scroll
        height: Any
        for row, height in zip(rows, heights):
            if row_y >= top - 2 and row_y + height <= bottom + 2:
                self._draw_row(surface, x, row_y, row, label_w)
            row_y += height
        if most:
            track = bottom - top
            thumb = max(20, track * track // total)
            at = top + (track - thumb) * self.panel_scroll // most
            surface.fill(DARK, (PANEL.right - 4, at, 3, thumb))

    def _draw_fx_panel(self, surface, x, y):
        """(19d) The picked effect: what it is, when, and its settings."""
        fx = self.fx
        count = len(self.model.get("effects") or [])
        self._text(surface, f"Effect {self.picked_fx + 1} of {count}", (x, y), GREY, font=self.tiny)
        self._text(surface, FX_KINDS.get(fx.get("do"), "?"), (x, y + 20))
        label_w = self._label_w()
        rows = [("choice", "fx_do", list(FX_KINDS), FX_KINDS), ("number", "fx_at")]
        if fx.get("do") == "shake":
            rows += [("number", "fx_strength"), ("number", "fx_time")]
        elif fx.get("do") == "flash":
            colors = list(COLORS)
            current = fx.get("color", "white")
            if current not in colors:
                colors.append(current)
            rows += [("choice", "fx_color", colors, {c: c.title() if not c.startswith("#") else c for c in colors}),
                     ("number", "fx_time")]
        else:
            rows += [("choice", "fx_effect", list(effects.NAMES), effects.NAMES), ("number", "fx_x"), ("number", "fx_y")]
        row_y = y + 58
        for row in rows:
            self._draw_row(surface, x, row_y, row, label_w)
            row_y += 34
        notes = {"shake": "The whole screen shakes, dying down.",
                 "flash": f"A colour over the screen that fades. Flashes are at least {FLASH_GAP:g} seconds apart, "
                          "so it never strobes.",
                 "effect": "Drag it in time on the Effects row; it plays where it's set in the box."}
        lines = [notes.get(fx.get("do"), "")] + [p for p in self.problems if "flash" in p]
        for text in lines:
            for line in wrap_text(self.tiny, text, PANEL.width - 24):
                self._text(surface, line, (x, row_y + 4), WARN if text in self.problems else GREY, font=self.tiny)
                row_y += 19
        self._button(surface, (x, PANEL.bottom - 36, 110, 30), "Remove", self.delete_fx,
                     "Remove this effect (Delete, or right-click it on the timeline).")

    def _label_w(self):
        if not hasattr(self, "label_w"):
            labels = [NUMBERS[k][0] for k in NUMBERS] + [c[0] for c in CHOICES.values()] + [t[0] for t in TOGGLES.values()]
            self.label_w = min(124, max(self._width(t) for t in labels) + 10)
        return self.label_w

    def _rows(self, spawner):
        origin = spawner.get("from", "top")
        count = spawner.get("count", 1)
        line = bool(spawner.get("line"))
        makes = spawner.get("makes", "bullet")
        rows: list = [("choice", "makes", list(MAKES), MAKES_NAMES)]   # (19a)
        if makes != "bullet":
            return rows + self._thing_rows(spawner, makes)
        rows.append(("choice", "from", list(ORIGINS), ORIGIN_NAMES))
        if origin in ("top", "bottom", "point") and not line:
            rows.append(("number", "x"))
        if origin in ("left", "right", "point") and not line:
            rows.append(("number", "y"))
        if origin == "soul":
            rows.append(("number", "radius"))
        if origin == "random":
            rows.append(("number", "away"))
        rows.append(("choice", "aim_mode", [None, "soul", "center", "random", "angle"], AIM_NAMES))
        aim = spawner.get("aim")
        if aim is not None and not isinstance(aim, str):
            rows.append(("number", "aim"))
        rows.append(("number", "count"))
        if origin in EDGES + ("edges",):
            rows.append(("toggle", "line"))
        if count > 1 and (line or origin == "soul"):
            rows.append(("number", "gap"))
        if count > 1 and not line and origin != "soul":
            rows.append(("number", "spread"))
        rows.append(("number", "speed"))
        rows.append(("number", "every"))
        if spawner.get("every"):
            rows.append(("number", "times"))
        rows.append(("number", "start"))
        if spawner.get("every"):
            rows.append(("number", "until"))
        rows.append(("choice", "kind", list(KINDS), KIND_NAMES))
        if spawner.get("kind", "normal") == "normal":
            colors = list(COLORS)
            current = spawner.get("color", "white")
            if current not in colors:
                colors.append(current)
            rows.append(("choice", "color", colors, {c: c.title() if not c.startswith("#") else c for c in colors}))
        rows.append(("number", "size"))
        rows.append(("choice", "shape", list(SHAPES), SHAPE_NAMES))   # (19a)
        if self._get(("p", "state")) == "yellow" or spawner.get("hp"):
            rows.append(("number", "hp"))
        rows.append(("more",))
        if self.more:
            rows += [("number", "accel"), ("number", "jitter"), ("toggle", "bounce"), ("number", "life")]
            if self.place.is_world:
                rows.append(("choice", "image", [None] + self.images,
                             {None: "None", **{n: n for n in self.images}}))
            else:
                rows.append(("text", "Images: only in a world's patterns (yours use circles).", GREY, 30))
        warnings = []
        if self.report is not None:
            warnings = [text for index, text in self.report.warnings if index == self.selected]
        for text in warnings:
            lines = wrap_text(self.tiny, "! " + text, PANEL.width - 24)
            rows.append(("text", "\n".join(lines), WARN, 6 + 18 * len(lines)))
        return rows

    def _thing_rows(self, spawner, makes):
        """(19a) A platform's or switch's settings: where, which way and how fast it moves, when."""
        origin = spawner.get("from", "point")
        rows: list = [("choice", "from", ["point"] + list(EDGES), ORIGIN_NAMES)]
        if origin in ("top", "bottom", "point"):
            rows.append(("number", "x"))
        if origin in ("left", "right", "point"):
            rows.append(("number", "y"))
        if makes == "platform":
            rows.append(("choice", "platform", list(PLATFORMS), PLATFORM_NAMES))
            rows.append(("number", "width"))
            if spawner.get("platform", "green") == "yellow":
                rows += [("number", "on_from"), ("number", "on_until")]
        rows.append(("choice", "aim_mode", [None, "center", "angle"], AIM_NAMES))
        aim = spawner.get("aim")
        if aim is not None and not isinstance(aim, str):
            rows.append(("number", "aim"))
        rows += [("number", "speed"), ("number", "start"), ("number", "every")]
        if spawner.get("every"):
            rows += [("number", "times"), ("number", "until")]
        rows.append(("more",))
        if self.more:
            rows += [("number", "accel"), ("toggle", "bounce"), ("number", "life")]
        if self.report is not None:
            for index, text in self.report.warnings:
                if index == self.selected:
                    lines = wrap_text(self.tiny, "! " + text, PANEL.width - 24)
                    rows.append(("text", "\n".join(lines), WARN, 6 + 18 * len(lines)))
        return rows

    def _draw_row(self, surface, x, y, row, label_w):
        kind = row[0]
        address: Any = (("e" if row[1].startswith("fx_") else "s"), row[1]) if kind not in ("more", "text") else None
        if kind == "number":
            spec = NUMBERS[row[1]]
            self._text(surface, spec[0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, label_w, 30), None, spec[7]))
            self._number(surface, x + label_w, y, address, width=86 if not spec[4] else 70)
        elif kind == "choice":
            self._text(surface, CHOICES[row[1]][0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, label_w, 30), None, CHOICES[row[1]][1]))
            self._choice(surface, x + label_w, y, PANEL.right - 12 - x - label_w, address, row[2], row[3],
                         swatch=row[1] in ("color", "fx_color"))
        elif kind == "toggle":
            self._text(surface, TOGGLES[row[1]][0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, label_w, 30), None, TOGGLES[row[1]][1]))
            self._toggle(surface, x + label_w, y, address)
        elif kind == "more":
            text = "Fewer settings" if self.more else "More settings"
            self._button(surface, (x, y, self._width(text) + 20, 30), text,
                         lambda: setattr(self, "more", not self.more),
                         "Speed-up, wobble, bouncing, how long bullets last" + (" and images." if self.place.is_world else "."))
        else:
            for i, line in enumerate(row[1].split("\n")):
                self._text(surface, line, (x, y + 2 + i * 18), row[2], font=self.tiny)

    def _draw_overview(self, surface, x, y):
        self._text(surface, "The pattern", (x, y))
        where = "Yours" if not self.place.is_world else f"In {self.place.name}"
        self._text(surface, where, (PANEL.right - 10, y + 4), GREY, font=self.tiny, right=True)
        y = self._draw_soul_settings(surface, x, y + 32) - 34   # (19a)
        lines = [("Click in the box (or just outside an edge) to add a spawner, or pick one on the timeline.", GREY)]
        count = len(self.model["spawners"])
        lines.append((f"Spawners: {count} (up to {MAX_SPAWNERS})", WHITE))
        if self.report is not None and not self.analysis_due and self.analysis is None:
            lines.append((f"Most bullets at once: {self.report.peak} (strength 1)", WHITE))
            hits = self.report.still_hits
            lines.append((f"Standing still where it starts: hit {hits} time{'s' if hits != 1 else ''}"
                          + (" (too easy?)" if hits == 0 and count else ""), WHITE))
        else:
            lines.append(("Checking...", GREY))
        for text in self.problems:
            lines.append(("x " + text, RED))
        names = [s.get("name") or f"Spawner {i + 1}" for i, s in enumerate(self.model["spawners"])]
        if self.report is not None:
            for index, text in self.report.warnings:
                who = f"{names[index]}: " if index is not None and index < len(names) else ""
                lines.append(("! " + who + text, WARN))
        lines.append(("Keys: Space test, Ctrl+Z / Ctrl+Y undo and redo, Ctrl+C / V / D copy, paste, duplicate, "
                      "Delete, Ctrl+S save, arrows nudge.", GREY))
        wrapped = [(wrap_text(self.tiny, text, PANEL.width - 24), color) for text, color in lines]
        total = sum(len(w) * 19 + 5 for w, _color in wrapped)
        self.panel_scroll = min(self.panel_scroll, max(0, total - (PANEL.bottom - y - 34)))
        row_y = y + 34 - self.panel_scroll
        for parts, color in wrapped:
            for line in parts:
                if y + 30 <= row_y <= PANEL.bottom - 18:
                    self._text(surface, line, (x, row_y), color, font=self.tiny)
                row_y += 19
            row_y += 5

    def _draw_soul_settings(self, surface, x, y):
        """(19a) The SOUL's state, which way it pulls, and where it starts. Returns where it ends."""
        label_w = self._label_w()
        width = PANEL.right - 12 - x - label_w
        self._text(surface, CHOICES["state"][0], (x, y + 2), GREY)
        self.hot.append(Hot((x, y, label_w, 30), None, CHOICES["state"][1]))
        self._choice(surface, x + label_w, y, width, ("p", "state"), list(STATES), STATE_NAMES)
        y += 34
        if self._get(("p", "state")) in ("blue", "magenta", "yellow"):
            self._text(surface, CHOICES["direction"][0], (x, y + 2), GREY)
            self.hot.append(Hot((x, y, label_w, 30), None, CHOICES["direction"][1]))
            self._choice(surface, x + label_w, y, width, ("p", "direction"), list(DIRECTIONS), DIRECTION_NAMES)
            y += 34
        start = self.model.get("start")
        words = "Starts in the middle" if not start else f"Starts at {start[0]:g}, {start[1]:g}"
        self._text(surface, words, (x, y + 4), GREY, font=self.tiny)
        self.hot.append(Hot((x, y, 220, 30), None, "Where the SOUL starts, in tests and battles: drag the heart in "
                                                   "the box. Reset puts it back in the middle."))
        self._button(surface, (PANEL.right - 92, y, 80, 30), "Reset", self.reset_start,
                     "The SOUL starts in the middle again.", enabled=start is not None)
        return y + 40

    def _draw_test_panel(self, surface, x, y):
        self._text(surface, "Testing", (x, y))
        self._slider(surface, x, y + 40)
        self._toggle(surface, x, y + 76, ("t", "invincible"), label=True, label_w=self._label_w())
        test = self.test or {}
        lines = [f"Hits: {test.get('hits', 0)}", f"Grazes: {test.get('grazes', 0)}"]
        for i, text in enumerate(lines):
            self._text(surface, text, (x, y + 124 + i * 30))
        tip = ("Arrow keys (or WASD) move your heart. Space stops (or plays it again once it's over). "
               "Escape goes back to editing.")
        for i, line in enumerate(wrap_text(self.tiny, tip, PANEL.width - 24)):
            self._text(surface, line, (x, y + 200 + i * 19), GREY, font=self.tiny)

    def _slider(self, surface, x, y):
        """The test's strength: drag along it (0.3 to 4; 1 is normal)."""
        low: Any
        high: Any
        label, low, high, step, tip = NUMBERS["strength"][0], NUMBERS["strength"][1], NUMBERS["strength"][2], \
            NUMBERS["strength"][3], NUMBERS["strength"][7]
        self._text(surface, label, (x, y + 2), GREY)
        track = pygame.Rect(x + self._label_w(), y + 13, 170, 4)
        self.strength_track = track
        surface.fill(DARK, track)
        one = track.x + (1 - low) / (high - low) * track.width
        surface.fill(GREY, (round(one) - 1, track.y - 6, 2, 16))   # where "normal" is
        at = track.x + (self.strength - low) / (high - low) * track.width
        handle = pygame.Rect(round(at) - 5, y + 4, 10, 22)
        hovered = track.inflate(16, 24).collidepoint(pygame.mouse.get_pos())
        surface.fill(YELLOW if hovered or (self.drag or {}).get("what") == "strength" else WHITE, handle)
        self._text(surface, f"{self.strength:.1f}", (track.right + 14, y + 2))

        def begin():
            self._begin_drag({"what": "strength"})
            self._drag_to(pygame.mouse.get_pos())
        self.hot.append(Hot(track.inflate(16, 24), begin, tip))

    # The timeline

    def _draw_timeline(self, surface):
        duration = self._get(("p", "duration"))
        spawners = self.model["spawners"]
        top, bottom = TRACK.y, ROW_TOP + ROWS * ROW_H
        x_end = self._x(duration)
        late = self._x(duration - LATE)
        clip_l, clip_r = TRACK.left, TRACK.right
        if late < clip_r:   # the last 0.8 seconds, shaded
            left = max(clip_l, late)
            surface.fill(SHADE, (round(left), ROW_TOP, round(min(clip_r, x_end) - left), ROWS * ROW_H))
            for hx in range(int(left) - ROWS * ROW_H, int(min(clip_r, x_end)), 12):   # hatched
                x_a, x_b = max(hx, left), min(hx + ROWS * ROW_H, min(clip_r, x_end))
                if x_b > x_a:
                    pygame.draw.line(surface, (52, 52, 52), (x_a, ROW_TOP + ROWS * ROW_H - 1 - (x_a - hx)),
                                     (x_b, ROW_TOP + ROWS * ROW_H - 1 - (x_b - hx)))
        if x_end < clip_r:
            surface.fill((14, 14, 14), (round(x_end), ROW_TOP, round(clip_r - x_end), ROWS * ROW_H))
        self.hot.append(Hot((max(clip_l, late), ROW_TOP, max(1, min(clip_r, x_end) - max(clip_l, late)), 8), None,
                            f"The last {LATE:g} seconds: spawners stop here unless told otherwise, so their bullets "
                            "have time to cross the box before the attack ends."))
        # the ruler
        pygame.draw.line(surface, DARK, (clip_l, top + RULER_H - 1), (clip_r, top + RULER_H - 1))
        step = next(s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10) if s * self.pps >= 46)
        t = math.ceil(self.t0 / step) * step
        while self._x(t) <= clip_r and t <= 20:
            x = round(self._x(t))
            pygame.draw.line(surface, GREY, (x, top + 14), (x, top + RULER_H - 1))
            self._text(surface, f"{t:g}", (x + 3, top), GREY, font=self.tiny)
            for r in range(ROWS):
                surface.fill((22, 22, 22), (x, ROW_TOP + r * ROW_H + 2, 1, ROW_H - 4))
            t = round(t + step, 6)
        self.hot.append(Hot((clip_l, top, TRACK.width, RULER_H), None,
                            "Click or drag here to see the attack at that moment (at strength 1). The mouse "
                            "wheel zooms; Shift + wheel scrolls."))
        if clip_l <= x_end <= clip_r:
            pygame.draw.line(surface, WHITE, (x_end, top), (x_end, bottom), 2)
            handle = pygame.Rect(round(x_end) - 6, top + 2, 12, RULER_H - 4)
            surface.fill(YELLOW if (self.drag or {}).get("what") == "length" else WHITE, handle)
            self.hot.append(Hot(handle.inflate(4, 0), None, "The end of the attack: drag it to change its length."))
        self._draw_fx_row(surface)   # (19d)
        # rows
        for r in range(ROWS):
            index = self.row_top + r
            y = ROW_TOP + r * ROW_H
            pygame.draw.line(surface, DIM, (LABELS.left, y + ROW_H - 1), (clip_r, y + ROW_H - 1))
            if index >= len(spawners):
                continue
            spawner = spawners[index]
            selected = index == self.selected
            if selected:
                surface.fill((40, 40, 20), (LABELS.left, y + 1, LABELS.width, ROW_H - 2))
                surface.fill(YELLOW, (LABELS.left, y + 1, 4, ROW_H - 2))
            name = spawner.get("name") or f"Spawner {index + 1}"
            self._text(surface, fit_text(self.small, f"{index + 1}. {name}", LABELS.width - 14), (LABELS.left + 10, y + 7),
                       YELLOW if selected else WHITE)
            self.hot.append(Hot((LABELS.left, y, LABELS.width, ROW_H), lambda i=index: self.select(i),
                                "Click to pick this spawner. The mouse wheel scrolls the list."))
            self._draw_bar(surface, spawner, y, selected)
        # the marker
        now = self.test["wave"].time if self.testing and self.test else self.scrub
        mx = self._x(now)
        if clip_l <= mx <= clip_r:
            pygame.draw.line(surface, YELLOW, (round(mx), top), (round(mx), bottom), 2)
            pygame.draw.polygon(surface, YELLOW, [(mx - 6, top), (mx + 6, top), (mx, top + 8)])
        # below the rows
        y = BAR_Y
        if len(spawners) > ROWS:
            self._text(surface, f"{self.row_top + 1}-{min(len(spawners), self.row_top + ROWS)} of {len(spawners)}",
                       (LABELS.left + 4, y + 6), GREY, font=self.tiny)
        x = TRACK.left
        enabled = not self.testing
        for text, action, tip, on in (
                ("+ Spawner", self._add_from_button, "Add a spawner at the marker (or click in the box).", enabled),
                ("Duplicate", self.duplicate_spawner, "Copy the picked spawner (Ctrl+D).", enabled and self.spawner is not None),
                ("Delete", self.delete_spawner, "Remove the picked spawner (Delete).", enabled and self.spawner is not None),
                ("Fit", self._fit, "Fit the whole attack in the timeline.", enabled and not self.fitted)):
            width = self._width(text) + 20
            self._button(surface, (x, y, width, 32), text, action, tip, enabled=on)
            x += width + 6
        self._text(surface, "Timeline at strength 1", (TRACK.right, y + 8), DARK, font=self.tiny, right=True)

    def _draw_fx_row(self, surface):
        """(19d) The Effects row: a mark for each shake, flash and effect at its time."""
        clip_l, clip_r = TRACK.left, TRACK.right
        row = pygame.Rect(LABELS.left, FX_TOP, clip_r - LABELS.left, FX_H)
        surface.fill((20, 20, 26), row)
        picked_row = self.fx is not None
        self._text(surface, "Effects", (LABELS.left + 10, FX_TOP + 3), YELLOW if picked_row else GREY, font=self.tiny)
        self.hot.append(Hot((LABELS.left, FX_TOP, LABELS.width, FX_H), None,
                            "Shakes, flashes and effects at set times. Click the row to add one."))   # (19d)
        cy = FX_TOP + FX_H // 2
        for i, fx in enumerate(self.model.get("effects") or []):
            x = round(self._fx_x(fx))
            if not clip_l - 8 <= x <= clip_r + 8:
                continue
            colour = YELLOW if i == self.picked_fx else WHITE
            if fx.get("do") == "shake":
                points = [(x - 7, cy), (x - 4, cy - 6), (x - 1, cy + 6), (x + 2, cy - 6), (x + 5, cy + 6), (x + 7, cy)]
                for a, b in zip(points, points[1:]):
                    pygame.draw.line(surface, colour, a, b, 2)
            elif fx.get("do") == "flash":
                surface.fill(color_value(fx.get("color", "white")), (x - 5, cy - 5, 10, 10))
                pygame.draw.rect(surface, colour, (x - 6, cy - 6, 12, 12), width=1)
            else:
                pygame.draw.line(surface, colour, (x - 6, cy), (x + 6, cy), 2)
                pygame.draw.line(surface, colour, (x, cy - 6), (x, cy + 6), 2)
                pygame.draw.line(surface, colour, (x - 3, cy - 3), (x + 3, cy + 3))
                pygame.draw.line(surface, colour, (x - 3, cy + 3), (x + 3, cy - 3))
        self.hot.append(Hot((clip_l, FX_TOP, TRACK.width, FX_H), None,
                            "Click to add a shake here (the panel changes it to a flash or an effect); drag one to "
                            "move it; right-click one to remove it."))

    def _add_from_button(self):
        start = round(_clamp(_snap(self.scrub, SNAP_TIME), 0, max(0.0, self._get(("p", "duration")) - 1)), 3)
        self.add_spawner({"start": start, "every": 0.5, "from": "top", "speed": 150, "size": 6})

    def _draw_bar(self, surface, spawner, y, selected):
        shots = self._shots(spawner)
        start = spawner.get("start", 0.3)
        x0 = self._x(start)
        cy = y + ROW_H // 2
        color = YELLOW if selected else GREY
        clip_l, clip_r = TRACK.left, TRACK.right
        tip = ("Drag the middle to move it in time, its left end to change when it starts, its right end "
               "to change when it stops (or how many shots, if it has a set number).")
        if not spawner.get("every"):
            if clip_l <= x0 <= clip_r:
                pygame.draw.polygon(surface, color if shots else RED, [(x0, cy - 9), (x0 + 7, cy), (x0, cy + 9), (x0 - 7, cy)],
                                    0 if shots else 1)
                self.hot.append(Hot((x0 - 8, cy - 10, 16, 20), None, "One shot. Drag it to change when."))
            return
        x1 = self._x(shots[-1]) if shots else x0
        left, right = max(clip_l, x0), min(clip_r, x1)
        if right >= left:
            rect = pygame.Rect(round(left), cy - 9, max(2, round(right - left)), 18)
            surface.fill((36, 36, 36), rect)
            pygame.draw.rect(surface, color if shots else RED, rect, width=1)
            last = -99
            for t in shots:
                tx = round(self._x(t))
                if clip_l <= tx <= clip_r and tx - last >= 3:
                    pygame.draw.line(surface, WHITE if selected else (150, 150, 150), (tx, cy - 6), (tx, cy + 6))
                    last = tx
            if spawner.get("until") is not None and clip_l <= x1 <= clip_r:
                surface.fill(color, (round(x1) - 1, cy - 12, 3, 24))
            self.hot.append(Hot(rect.inflate(12, 4), None, tip))

# --- Helpers ---


def _normal(data):
    """A pattern's JSON ready to edit: a copy, with spawners named."""
    model: Any = copy.deepcopy(data) if isinstance(data, dict) else {}
    spawners = [s for s in model.get("spawners") or [] if isinstance(s, dict)]
    taken = set()
    for i, spawner in enumerate(spawners):
        name = spawner.get("name") if isinstance(spawner.get("name"), str) and spawner["name"].strip() else None
        n = i + 1
        while name is None or name in taken:
            name, n = f"Spawner {n}", n + 1
        spawner["name"] = name[:MAX_SPAWNER_NAME]
        taken.add(spawner["name"])
    model["spawners"] = spawners
    fx = [e for e in model.get("effects") or [] if isinstance(e, dict) and e.get("do") in FX_KINDS
          and isinstance(e.get("at"), (int, float)) and not isinstance(e.get("at"), bool)]   # (19d)
    if fx:
        model["effects"] = fx[:MAX_EFFECTS]
    else:
        model.pop("effects", None)
    model.setdefault("name", "New pattern")
    model.setdefault("duration", 6)
    model.setdefault("box", [280, 200])
    return model


def _plain(problem):
    for prefix in ("pattern: ", "pattern "):
        if problem.startswith(prefix):
            return problem[len(prefix):]
    return problem


_snap, _clamp, _num, _show, _tail, _held_shift = snap, clamp, num, show, tail, held_shift   # (editorkit.py)
