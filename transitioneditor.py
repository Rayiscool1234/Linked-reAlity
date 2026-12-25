"""(19c) The transition maker: make and change a world's transitions (transitions.py says
what one is), see them play between the world's rooms and battles, and try them for real.

    editor = TransitionEditor(font, small, previewer, audio)
    editor.open(place, transition_id, data, ask=ask, on_exit=on_exit, saved=None, pick_png=None)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt);  a PNG dropped on the window: editor.drop(path)

The screen: a top bar (name; Undo, Redo, Try it, Save, Back); the preview (the screen as
it'll look, a little smaller) with Play, the time, and what it goes between (From, To);
the timeline under it, the layers down its left; on the right the settings, in tabs:
Transition (name, length, swap, the layers and sounds), Layer (the picked layer's own
settings) and Key (the picked key's values and curve).

On the timeline: click the ruler (or drag along it) to move through it; drag the yellow
swap marker; click a layer's row to add a key there (holding what the layer shows at that
moment), drag a key along its row, right-click it to remove it. The sound row works the
same way. Dragging in the preview moves the picked layer's spot (at the picked key, or a
new one). Space plays, Ctrl+Z and Ctrl+Y undo and redo, Ctrl+S saves, Delete removes the
picked key, Escape goes back. Try it plays it once on the whole screen, as in the game.

The model is the transition's JSON (transitionlib.clean() tidies it for saving), edited by
paths, like the other editors (formeditor.FormEditor).
"""
import copy
import time
from typing import Any

import pygame

import effects   # (19d)
import transitionlib as lib
import transitions as trans
import tween
from editorkit import DARK, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from paths import FONTS_DIR
from ui import GREY, HOVER_BG, WHITE, YELLOW, fit_text, wrap_text
from worlds import World, WorldError, read_manifest

TOP = pygame.Rect(0, 0, 1280, 50)
PREVIEW = pygame.Rect(10, 58, 768, 432)
SCALE = PREVIEW.width / 1280
CONTROLS_Y = 496
TIMELINE = pygame.Rect(10, 532, 768, 182)
NAMES_W = 124
RULER_H = 20
ROW_H = 22
TRACK = pygame.Rect(TIMELINE.x + NAMES_W, TIMELINE.y, TIMELINE.width - NAMES_W - 6, TIMELINE.height)
PANEL = pygame.Rect(792, 56, 482, 658)
TABS = ("Transition", "Layer", "Key")
TAB_HELP = {"Transition": "Its name, how long it lasts, when the screens swap, its layers and sounds.",
            "Layer": "The picked layer's own settings.",
            "Key": "The picked key: when it is, how the layer gets there, and what it changes."}
SNAP = 0.01
NEAR = 7            # pixels from a key or marker that count as on it
DRAFT_EVERY = 60.0
VALUE_HELP = {
    "x": "Across, in pixels from the left (the screen is 1280 wide; its middle is 640).",
    "y": "Down, in pixels from the top (720 tall; the middle is 360).",
    "w": "Width in pixels.", "h": "Height in pixels.",
    "scale": "How big (1: as it is; 2: twice).",
    "alpha": "How solid: 0 is see-through, 1 solid.",
    "angle": "Turned, in degrees.",
    "fill": "How full each stripe or diamond is: 0 none, 1 covered.",
    "pixel": "Blocks this many pixels wide (1: sharp).",
    "move": "0: where they start (you in the room); 1: where they end up (the battle).",
    "color": "Its colour, as #rrggbb.",
}
VALUE_LABELS = {"x": "Across", "y": "Down", "w": "Width", "h": "Height", "scale": "Size", "alpha": "Solid",
                "angle": "Turn", "fill": "Fill", "pixel": "Pixels", "move": "Move", "color": "Colour"}
STEP = {"x": 10, "y": 10, "w": 20, "h": 20, "scale": 0.1, "alpha": 0.1, "angle": 15, "fill": 0.1, "pixel": 1,
        "move": 0.1}
NUMBERS: dict = {
    "length": ("Length", trans.MIN_LENGTH, trans.MAX_LENGTH, 0.05, False, None,
               f"How long it lasts, in seconds (up to {trans.MAX_LENGTH:g}). A battle waits for its intro to end."),
    "swap": ("Swap", 0, trans.MAX_LENGTH, 0.05, False, None,
             "When the old screen becomes the new one: the room changes, or the battle appears. "
             "Drag the yellow marker on the timeline too."),
    "at": ("Time", 0, trans.MAX_LENGTH, 0.05, False, None, "When this key is, in seconds from the start."),
    "steps": ("Hops", 1, 64, 1, True, None, "How many hops Steps makes on the way to this key."),
    "count": ("Count", 1, trans.MAX_COUNT, 1, True, None, "How many stripes or diamonds across."),
    "sweep": ("Sweep", 0, 1, 0.05, False, None, "How much later the far ones start (0: all together)."),
    "jump": ("Jump", 0, 400, 10, True, None, "How high they arc on the way, in pixels."),
    "stagger": ("Stagger", 0, 1, 0.02, False, None, "Seconds each one waits after the one before."),
    "sound_at": ("At", 0, trans.MAX_LENGTH, 0.05, False, None, "When it plays."),
}
for _name, (_default, _low, _high) in trans.PROPS.items():
    if _name != "color":
        NUMBERS[_name] = (VALUE_LABELS[_name], _low, _high, STEP[_name], _name == "pixel", "-", VALUE_HELP[_name])
NUMBER_START = {name: default for name, (default, _l, _h) in trans.PROPS.items() if name != "color"}
NUMBER_START.update(count=8, sweep=0, jump=0, stagger=0, steps=tween.STEPS)
DEFAULTS = {"length": 0.5, "swap": 0.25}
NEW_LAYERS = {   # what Add layer starts each kind with
    "shape": {"kind": "shape", "shape": "full", "keys": [{"at": 0, "alpha": 0, "color": "#000000"}, {"at": 0.25, "alpha": 1}]},
    "picture": {"kind": "picture", "keys": [{"at": 0, "x": 640, "y": 360}]},
    "screen": {"kind": "screen", "keys": [{"at": 0, "pixel": 1}, {"at": 0.25, "pixel": 16}]},
    "party": {"kind": "party", "jump": 60, "stagger": 0.07, "keys": [{"at": 0, "move": 0}, {"at": 0.4, "move": 1, "ease": "out"}]},
    "enemies": {"kind": "enemies", "keys": [{"at": 0, "move": 0}, {"at": 0.4, "move": 1, "ease": "out"}]},
    "soul": {"kind": "soul", "keys": [{"at": 0, "move": 0}, {"at": 0.4, "move": 1, "ease": "in_out"}]},
    "effect": {"kind": "effect", "effect": "sparkles", "keys": [{"at": 0, "x": 640, "y": 360}]},   # (19d)
}
SWATCHES = (("#000000", "Black"), ("#ffffff", "White"), ("#ff0000", "Red"), ("#3c3cff", "Blue"))


class _Files:
    check_name, save, save_draft, drop_draft, clean = (staticmethod(lib.check_name), staticmethod(lib.save_transition),
                                                       staticmethod(lib.save_draft), staticmethod(lib.drop_draft),
                                                       staticmethod(lib.clean))


FILES = _Files()


class TransitionEditor(FormEditor):
    flash_area = PREVIEW
    NUMBERS, NUMBER_START, DEFAULTS, TABS, TAB_HELP, PANEL = NUMBERS, NUMBER_START, DEFAULTS, TABS, TAB_HELP, PANEL
    LABEL_W = 120
    NOUN = "transition"
    TEXT_LIMIT = 40
    ask: Any
    on_exit: Any
    history: Any
    scroll: dict
    last_draft: float
    layer: Any
    key: Any
    sound: Any
    t: float
    playing: bool
    trying: Any
    drag: Any
    row_scroll: int
    preview_cache: Any
    world: Any
    scenes: list
    scene_names: dict
    from_scene: str
    to_scene: str
    run: Any

    @property
    def transition_id(self):
        return self.item_id

    @transition_id.setter
    def transition_id(self, value):
        self.item_id = value

    def __init__(self, font, small, previewer, audio=None):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.previewer = previewer
        self.audio = audio
        self.hot = []
        self.model = {}
        self.place = None
        self.pick_png = None
        self.visible = False

    def _files(self) -> Any:
        return FILES

    # --- Opening ---

    def open(self, place, transition_id, data, ask, on_exit, saved=None, pick_png=None):
        self.place, self.transition_id = place, transition_id
        self.ask, self.on_exit, self.pick_png = ask, on_exit, pick_png
        self.model = lib.clean(data)
        self.saved = lib.clean(saved) if saved is not None else (copy.deepcopy(self.model) if transition_id else None)
        self.history = History(self.model)
        self.tab = 0
        self.scroll = {t: 0 for t in TABS}
        self.typing = None
        self.shown = None
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.world_warned = False
        self.away = False
        self.layer = 0 if self.model["layers"] else None
        self.key = None
        self.sound = None
        self.t = 0.0
        self.playing = False
        self.trying = None
        self.drag = None
        self.row_scroll = 0
        self.preview_cache = None
        self.world = None
        try:
            self.world = World(read_manifest(place.world_root, place.read_only))
        except WorldError as err:
            print(f"[transitions] {err}")
        self.scenes = self.previewer.scenes(self.world) if self.world is not None else []
        self._read_files()
        self.scene_names = dict(self.scenes)
        self.visible = True
        self._changed(commit=False)
        pair = self.previewer.default_pair(self.world, self.transition.special if self.transition else False) \
            if self.world is not None else (None, None)
        self.from_scene, self.to_scene = pair

    # --- Changes ---

    def _changed(self, commit=True, merge=None):
        model = self.model
        for layer in model.get("layers") or []:
            for key in layer.get("keys") or []:
                colour = key.get("color")
                if colour == "":
                    del key["color"]   # (typed away: it doesn't change here)
                elif isinstance(colour, str):
                    colour = colour.strip().lower()
                    key["color"] = colour if colour.startswith("#") else "#" + colour
        length = model.get("length") if isinstance(model.get("length"), (int, float)) else 0.5
        if isinstance(model.get("swap"), (int, float)) and model["swap"] > length:
            model["swap"] = length
        for item in [k for layer in model.get("layers") or [] for k in layer.get("keys") or []] + \
                list(model.get("sounds") or []):
            if isinstance(item.get("at"), (int, float)) and item["at"] > length:
                item["at"] = length   # (a shorter length: nothing is left past the end)
        if commit:
            self.history.commit(self.model, merge)
        try:
            self.transition = trans.parse(lib.clean(self.model), self.transition_id or "new", self.place.folder)
            self.problems = [p.split(": ", 1)[1] if ": " in p else p for p in self.transition.problems]
        except trans.TransitionError as err:
            self.transition = None
            self.problems = [str(err).split(": ", 1)[-1]]
        layers = model.get("layers") or []
        if self.layer is not None and self.layer >= len(layers):
            self.layer = len(layers) - 1 if layers else None
        keys = self._keys()
        if self.key is not None and self.key >= len(keys):
            self.key = None
        if self.sound is not None and self.sound >= len(model.get("sounds") or []):
            self.sound = None
        self.t = min(self.t, self.length)
        self.preview_cache = None
        self.run = trans.Run(self.transition) if self.transition is not None else None

    @property
    def length(self):
        return self.transition.length if self.transition is not None else float(self.model.get("length") or 0.5)

    @property
    def swap(self):
        return self.transition.swap if self.transition is not None else float(self.model.get("swap") or 0)

    def _layer_model(self, index=None) -> Any:
        index = self.layer if index is None else index
        layers = self.model.get("layers") or []
        return layers[index] if index is not None and 0 <= index < len(layers) else None

    def _keys(self, index=None):
        layer = self._layer_model(index)
        return layer.get("keys") or [] if layer is not None else []

    def _read_files(self):
        """What the panel offers from the world's folders (read when they can change, not each frame)."""
        self.picture_list = lib.pictures(self.place)
        self.sound_options = [(n, n + ("" if world else " (game)")) for n, world in lib.sounds(self.place)]
        self.used_for = [trans.MOMENT_NAMES[m].lower() for m, n in lib.defaults(self.place).items()
                         if n == self.transition_id] if self.transition_id else []

    def _after_save(self):
        self._read_files()
        self.previewer.forget()
        return (f" Still to fix: {self.problems[0]}", True) if self.problems else ("", False)

    # --- Layers, keys, sounds ---

    def add_layer(self, kind: Any):
        layers = self.model.setdefault("layers", [])
        if len(layers) >= trans.MAX_LAYERS:
            self._flash(f"Up to {trans.MAX_LAYERS} layers.", RED)
            return
        layer = copy.deepcopy(NEW_LAYERS[kind])
        if kind == "picture" and self.picture_list:
            layer["picture"] = self.picture_list[0]
        layers.append(layer)
        self.layer, self.key, self.tab = len(layers) - 1, None, 1
        self._changed()
        if kind == "picture" and "picture" not in layer:
            self._flash("Import picture (on the Layer tab) or drop a PNG on the window to give it one.", WARN)

    def pick_layer(self, index):
        self._stop_typing()
        self.layer, self.key, self.sound = index, None, None
        self.tab = 1

    def move_this_layer(self, index, by):
        self.pick_layer(index)
        self.move_layer(by)

    def move_layer(self, step):
        layers = self.model.get("layers") or []
        i = self.layer
        if i is None or not 0 <= i + step < len(layers):
            return
        layers[i], layers[i + step] = layers[i + step], layers[i]
        self.layer = i + step
        self._changed()

    def duplicate_layer(self):
        layers = self.model.get("layers") or []
        if self.layer is None or len(layers) >= trans.MAX_LAYERS:
            return
        layers.insert(self.layer + 1, copy.deepcopy(layers[self.layer]))
        self.layer += 1
        self.key = None
        self._changed()

    def remove_layer(self, index=None):
        index = self.layer if index is None else index
        layers = self.model.get("layers") or []
        if index is None or not 0 <= index < len(layers):
            return
        layers.pop(index)
        self.layer = min(index, len(layers) - 1) if layers else None
        self.key = None
        self._changed()

    def set_kind(self, kind: Any):
        """A layer of another kind: its keys keep their times, and the values that kind uses."""
        layer = self._layer_model()
        if layer is None or layer.get("kind") == kind:
            return
        keep = set(lib.values_for({"kind": kind, "shape": layer.get("shape", "full")}))
        new: dict = {"kind": kind, "keys": [{k: v for k, v in key.items() if k in keep or k in ("at", "ease", "steps")}
                                            for key in layer.get("keys") or []]}
        for option in lib.OPTIONS[kind]:
            if option in layer:
                new[option] = layer[option]
        if kind == "picture" and "picture" not in new and self.picture_list:
            new["picture"] = self.picture_list[0]
        if kind == "effect" and new.get("effect") not in effects.EFFECTS:
            new["effect"] = "sparkles"
        self.model["layers"][self.layer] = new
        self.key = None
        self._changed()

    def add_key(self, index, at, values=None):
        """A key at `at` on a layer, holding what it shows then (or `values`). Returns its index."""
        layer = self._layer_model(index)
        if layer is None:
            return None
        keys = layer.setdefault("keys", [])
        if len(keys) >= trans.MAX_KEYS:
            self._flash(f"Up to {trans.MAX_KEYS} keys a layer.", RED)
            return None
        key = {"at": round(max(0.0, min(self.length, at)), 3)}
        if values is None:
            values = {}
            parsed = self._parsed_layer(index)
            tracked = [name for name in lib.values_for(layer) if any(name in k for k in keys)]
            if not tracked:
                tracked = ["move"] if layer.get("kind") in trans.SPECIAL else ["alpha"]
            for name in tracked:
                value = parsed.value(name, at) if parsed is not None else trans.PROPS[name][0]
                values[name] = "#%02x%02x%02x" % tuple(value) if name == "color" else round(float(value), 3)
        key.update(values)
        keys.append(key)
        self.layer, self.key, self.sound = index, len(keys) - 1, None
        self.tab = 2
        self.t = key["at"]   # (the preview shows what it holds)
        self._changed()
        return self.key

    def remove_key(self, index=None, key=None):
        index = self.layer if index is None else index
        key = self.key if key is None else key
        keys = self._keys(index)
        if key is None or not 0 <= key < len(keys):
            return
        keys.pop(key)
        if index == self.layer:
            self.key = None
        self._changed()

    def add_sound(self, at=None):
        sounds = self.model.setdefault("sounds", [])
        if len(sounds) >= trans.MAX_SOUNDS:
            self._flash(f"Up to {trans.MAX_SOUNDS} sounds.", RED)
            return
        options = self.sound_options
        name = next((n for n, _w in options if n.startswith("intro_")), options[0][0] if options else "click")
        sounds.append({"at": round(self.t if at is None else at, 3), "sound": name})
        self.sound = len(sounds) - 1
        self.tab = 0
        self._changed()

    def remove_sound(self, index):
        sounds = self.model.get("sounds") or []
        if 0 <= index < len(sounds):
            sounds.pop(index)
            self.sound = None
            self._changed()

    def _parsed_layer(self, index) -> Any:
        """The layer's keys as transitions.py reads them (for its values at a moment), or None."""
        layer = self._layer_model(index)
        if layer is None:
            return None
        raw: Any = copy.deepcopy(layer)
        if raw.get("kind") == "picture":
            raw["kind"] = "screen"   # (the same keys: no picture needed to read them)
        return trans.read_layer(raw, "", self.length, None, [])

    # --- Pictures ---

    def drop(self, path):
        if str(path).lower().endswith(".png"):
            self._import_picture(path)
        else:
            self._flash("Drop a PNG here to use it in a picture layer.", GREY)

    def import_picture(self):
        if self.pick_png is None:
            self._flash("Drag a PNG onto this window to add it.", GREY)
            return
        path = self.pick_png()
        if path is not None:
            self._import_picture(path)

    def _import_picture(self, path):
        self._stop_typing()
        if self.place.read_only:
            self._flash("Built-in worlds can't be changed.", RED)
            return
        name, exists = lib.picture_name(self.place, path)

        def go():
            try:
                lib.import_picture(self.place, path, name)
            except ValueError as err:
                self._flash(str(err), RED)
                return
            layer: Any = self._layer_model()
            if layer is None or layer.get("kind") != "picture":
                self.add_layer("picture")
                layer = self._layer_model()
            layer["picture"] = name
            self._read_files()
            if self.transition is not None:
                self.transition.forget_picture(name)
            self._changed()
            self._flash(f"Added transitions/{name} to {self.place.name}.", OK)
        if exists:
            self.ask(f"{self.place.name} already has a transition picture called {name}. Replace it?",
                     [("Replace", go), ("Cancel", None)])
        else:
            go()

    # --- Playing ---

    def play(self):
        self._stop_typing()
        if self.playing:
            self.playing = False
            return
        if self.t >= self.length - 1e-6:
            self.t = 0.0
        self.playing = True

    def try_it(self):
        """Play it once on the whole screen, as the game does."""
        self._stop_typing()
        if self.transition is None:
            self._flash(f"It can't play yet: {self.problems[0] if self.problems else 'something is wrong'}", RED)
            return
        self.playing = False
        old, new, stage, _note = self._screens()
        run = trans.Run(self.transition, stage, play=self._sound)
        run.old = old
        self.trying = {"run": run, "old": old, "new": new}

    def _sound(self, name):
        path = self.world.sound(name) if self.world is not None else None
        if path is not None and self.audio is not None:
            self.audio.play_sfx(path)

    def _screens(self):
        if self.world is None or not self.from_scene or not self.to_scene:
            blank = pygame.Surface((1280, 720))
            return blank, blank, None, "This world can't be read."
        special = self.transition.special if self.transition is not None else False
        return self.previewer.render(self.world, self.from_scene, self.to_scene, special)

    def set_scene(self, which, step):
        keys = [k for k, _l in self.scenes]
        if not keys:
            return
        current = getattr(self, which)
        index = keys.index(current) if current in keys else -1
        setattr(self, which, keys[(index + step) % len(keys)])
        self.preview_cache = None

    # --- Each frame, input ---

    def update(self, dt, _keys):
        if not self.visible:
            return
        if self.trying is not None:
            run = self.trying["run"]
            run.update(dt)
            if run.done:
                self.trying = None
            return
        if self.playing:
            before = self.t
            self.t = min(self.length, self.t + dt)
            if self.transition is not None:
                for at, sound in self.transition.sounds:
                    if before <= at < self.t or (at == 0 and before == 0 and self.t > 0):
                        self._sound(sound)
            self.preview_cache = None
            if self.t >= self.length:
                self.playing = False
        now = time.time()
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            lib.save_draft(self.place, self.transition_id, self.model)
        self._hover(dt)

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.trying is not None:
            if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
                self.trying["run"].finish()
                self.trying = None
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            ctrl, shift = held_ctrl(), held_shift()
            if evt.key == pygame.K_ESCAPE:
                self.leave()
            elif ctrl and evt.key == pygame.K_s:
                self.save()
            elif ctrl and evt.key == pygame.K_z:
                self.redo() if shift else self.undo()
            elif ctrl and evt.key == pygame.K_y:
                self.redo()
            elif evt.key == pygame.K_SPACE:
                self.play()
            elif evt.key == pygame.K_DELETE:
                if self.key is not None:
                    self.remove_key()
                elif self.sound is not None:
                    self.remove_sound(self.sound)
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            if not self._press_timeline(evt.pos, evt.button) and not self._press_preview(evt.pos, evt.button):
                self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEMOTION and self.drag is not None:
            self._drag_to(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP and self.drag is not None:
            self._drag_to(evt.pos)
            self.drag = None
        elif evt.type == pygame.MOUSEWHEEL:
            mouse = pygame.mouse.get_pos()
            if PANEL.collidepoint(mouse):
                tab = TABS[self.tab]
                self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)
            elif TIMELINE.collidepoint(mouse):
                rows = len(self.model.get("layers") or [])
                self.row_scroll = max(0, min(max(0, rows - self._rows_shown() + 1), self.row_scroll - evt.y))

    # --- The timeline ---

    def _x_of(self, t):
        return TRACK.x + (t / self.length) * TRACK.width if self.length > 0 else TRACK.x

    def _t_of(self, x):
        t = (x - TRACK.x) / TRACK.width * self.length
        return round(max(0.0, min(self.length, round(t / SNAP) * SNAP)), 3)

    @staticmethod
    def _rows_shown():
        return (TIMELINE.height - RULER_H) // ROW_H - 1   # (the sound row takes one)

    @staticmethod
    def _row_rect(row):
        """Row 0 is the sounds; row i (1...) the layer shown there."""
        return pygame.Rect(TIMELINE.x, TIMELINE.y + RULER_H + row * ROW_H, TIMELINE.width, ROW_H)

    def _shown_layers(self):
        layers = self.model.get("layers") or []
        first = min(self.row_scroll, max(0, len(layers) - 1))
        return list(range(first, min(len(layers), first + self._rows_shown())))

    def _press_timeline(self, pos, button):
        if not TIMELINE.collidepoint(pos):
            return False
        x, y = pos
        ruler = pygame.Rect(TIMELINE.x, TIMELINE.y, TIMELINE.width, RULER_H)
        if ruler.collidepoint(pos):
            if abs(x - self._x_of(self.swap)) <= NEAR and button == 1:
                self.drag = {"what": "swap"}
            elif x >= TRACK.x and button == 1:
                self.drag = {"what": "scrub"}
                self._drag_to(pos)
            return True
        sound_row = self._row_rect(0)
        if sound_row.collidepoint(pos):
            if x < TRACK.x:
                self.tab = 0
                return True
            sounds = self.model.get("sounds") or []
            near = next((i for i, s in enumerate(sounds) if abs(self._x_of(float(s.get("at", 0))) - x) <= NEAR), None)
            if near is not None:
                if button == 3:
                    self.remove_sound(near)
                else:
                    self.sound, self.tab = near, 0
                    self.drag = {"what": "sound", "index": near}
            elif button == 1:
                self.add_sound(self._t_of(x))
            return True
        for row, index in enumerate(self._shown_layers(), start=1):
            if not self._row_rect(row).collidepoint(pos):
                continue
            if x < TRACK.x:
                if button == 1:
                    self.pick_layer(index)
                return True
            keys = self._keys(index)
            near = next((k for k, key in enumerate(keys) if abs(self._x_of(float(key.get("at", 0))) - x) <= NEAR), None)
            if near is not None:
                if button == 3:
                    self.remove_key(index, near)
                else:
                    self.layer, self.sound = index, None
                    self._pick_key(near)
                    self.drag = {"what": "key", "layer": index, "key": near}
            elif button == 1:
                self.add_key(index, self._t_of(x))
            return True
        return True

    def _press_preview(self, pos, button):
        if not PREVIEW.collidepoint(pos) or button != 1:
            return False
        layer = self._layer_model()
        if layer is None or "x" not in lib.values_for(layer):
            return False
        keys = self._keys()
        if self.key is None or self.key >= len(keys) or abs(float(keys[self.key].get("at", 0)) - self.t) > SNAP / 2:
            # (the key where the time is, else a new one there)
            self.key = next((k for k, key in enumerate(keys) if abs(float(key.get("at", 0)) - self.t) <= SNAP / 2), None)
        self.drag = {"what": "spot"}
        self._drag_to(pos)
        return True

    def _drag_to(self, pos):
        drag = self.drag
        if drag is None:
            return
        what = drag["what"]
        if what == "scrub":
            self.t = self._t_of(pos[0])
            self.playing = False
            self.preview_cache = None
        elif what == "swap":
            self.model["swap"] = self._t_of(pos[0])
            self._changed(merge="swap")
        elif what == "key":
            keys: Any = self._keys(drag["layer"])
            if drag["key"] < len(keys):
                keys[drag["key"]]["at"] = self._t_of(pos[0])
                self.t = keys[drag["key"]]["at"]
                self._changed(merge=("key", drag["layer"], drag["key"]))
        elif what == "sound":
            sounds: Any = self.model.get("sounds") or []
            if drag["index"] < len(sounds):
                sounds[drag["index"]]["at"] = self._t_of(pos[0])
                self._changed(merge=("sound", drag["index"]))
        elif what == "spot":
            x = round((min(max(pos[0], PREVIEW.left), PREVIEW.right) - PREVIEW.x) / SCALE)
            y = round((min(max(pos[1], PREVIEW.top), PREVIEW.bottom) - PREVIEW.y) / SCALE)
            keys = self._keys()
            key: Any = keys[self.key] if self.key is not None and self.key < len(keys) else None
            if key is None:
                self.add_key(self.layer, self.t, {"x": x, "y": y})
            else:
                key["x"], key["y"] = x, y
                self._changed(merge=("spot", self.layer, self.key))

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        if self.trying is not None:
            self._draw_trying(surface)
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_preview(surface)
        self._draw_controls(surface)
        self._draw_timeline(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 6, TOP.bottom), (PANEL.left - 6, 719))
        self._draw_flash(surface)
        self._draw_help(surface, dragging=self.drag is not None)

    def _compose(self, t):
        """The whole screen (1280 x 720) at t seconds, as the game would show it."""
        old, new, stage, _note = self._screens()
        frame = (old if t < self.swap else new).copy()
        if self.transition is not None:
            run = self.run
            run.stage, run.old, run.swapped, run.time = stage, old, True, t
            run.draw(frame)
        return frame

    def _draw_preview(self, surface):
        if self.preview_cache is None or self.preview_cache[0] != (self.t, self.from_scene, self.to_scene):
            frame = self._compose(self.t)
            self.preview_cache = ((self.t, self.from_scene, self.to_scene),
                                  pygame.transform.scale(frame, PREVIEW.size))
        surface.blit(self.preview_cache[1], PREVIEW.topleft)
        pygame.draw.rect(surface, DARK, PREVIEW.inflate(2, 2), width=1)
        layer = self._layer_model()
        if layer is not None and "x" in lib.values_for(layer):
            parsed = self._parsed_layer(self.layer)
            if parsed is not None:
                cx = PREVIEW.x + parsed.value("x", self.t) * SCALE
                cy = PREVIEW.y + parsed.value("y", self.t) * SCALE
                if PREVIEW.collidepoint(cx, cy):
                    pygame.draw.line(surface, YELLOW, (cx - 7, cy), (cx + 7, cy))
                    pygame.draw.line(surface, YELLOW, (cx, cy - 7), (cx, cy + 7))
            self.hot.append(Hot(PREVIEW, None, "Drag here to move the picked layer's spot (at the picked key, "
                                               "or at a new key where the time is)."))

    def _draw_controls(self, surface):
        y = CONTROLS_Y
        self._button(surface, (10, y, 74, 30), "Pause" if self.playing else "Play", self.play,
                     "Play it in the preview (Space).", active=self.playing)
        self._text(surface, f"{self.t:.2f}/{self.length:.2f}s", (90, y + 7), GREY, font=self.tiny)
        names = self.scene_names
        for which, label, x, right, tip in (
                ("from_scene", "From", 212, 494, "What's on screen before the swap."),
                ("to_scene", "To", 504, PREVIEW.right, "What's on screen after it. Between a room and a battle, the "
                                                       "party, enemies and SOUL layers show.")):
            width = self._text(surface, label, (x, y + 7), GREY, font=self.tiny)
            rect = pygame.Rect(x + width + 4, y, right - x - width - 4, 30)
            self._cycle(surface, rect, getattr(self, which), names,
                        lambda step, w=which: self.set_scene(w, step), tip)
        note = self._screens()[3] if self.world is not None else ""
        if note:
            lines = wrap_text(self.tiny, note, PREVIEW.width - 16)[:3]
            box = pygame.Rect(PREVIEW.x + 1, PREVIEW.bottom - 8 - 19 * len(lines), PREVIEW.width - 2, 19 * len(lines) + 7)
            surface.fill((0, 0, 0), box)
            for i, line in enumerate(lines):
                self._text(surface, line, (box.x + 8, box.y + 3 + i * 19), WARN, font=self.tiny)

    def _draw_timeline(self, surface):
        pygame.draw.rect(surface, DARK, TIMELINE, width=1)
        ruler = pygame.Rect(TIMELINE.x, TIMELINE.y, TIMELINE.width, RULER_H)
        surface.fill((24, 24, 30), ruler)
        length = self.length
        step = 0.1 if length <= 1.5 else 0.25 if length <= 3 else 0.5
        tick, n = 0.0, 0
        while tick <= length + 1e-9 and n < 200:
            x = round(self._x_of(tick))
            major = abs(tick / (step * 2) - round(tick / (step * 2))) < 1e-6
            surface.fill(GREY if major else DARK, (x, ruler.bottom - (8 if major else 4), 1, 8 if major else 4))
            if major:
                self._text(surface, f"{tick:g}", (x + 2, ruler.y + 1), GREY, font=self.tiny)
            tick, n = round(tick + step, 4), n + 1
        self.hot.append(Hot(pygame.Rect(TRACK.x, ruler.y, TRACK.width, RULER_H), None,
                            "Click or drag here to move through it. The yellow marker is the swap: drag it."))
        swap_x = round(self._x_of(self.swap))
        pygame.draw.polygon(surface, YELLOW, [(swap_x - 6, ruler.y), (swap_x + 6, ruler.y), (swap_x, ruler.y + 9)])
        surface.fill(YELLOW, (swap_x, ruler.bottom, 1, TIMELINE.bottom - ruler.bottom))
        # The sound row
        row = self._row_rect(0)
        surface.fill((16, 16, 22), row)
        self._text(surface, "Sounds", (row.x + 6, row.y + 2), YELLOW if self.tab == 0 and self.sound is not None else GREY,
                   font=self.tiny)
        for i, sound in enumerate(self.model.get("sounds") or []):
            x = round(self._x_of(float(sound.get("at", 0))))
            color = YELLOW if i == self.sound else (120, 200, 255)
            pygame.draw.circle(surface, color, (x, row.centery), 5)
        self.hot.append(Hot(pygame.Rect(TRACK.x, row.y, TRACK.width, ROW_H), None,
                            "Sounds: click to add one here, drag one to move it, right-click to remove it."))
        # The layers
        layers = self.model.get("layers") or []
        for r, index in enumerate(self._shown_layers(), start=1):
            rect = self._row_rect(r)
            picked = index == self.layer
            if picked:
                surface.fill((34, 30, 12), rect)
            layer = layers[index]
            name = lib.KIND_NAMES.get(layer.get("kind"), "?")
            if layer.get("kind") == "shape":
                name = lib.SHAPE_NAMES.get(layer.get("shape", "full"), name)
            if layer.get("kind") == "picture" and layer.get("picture"):
                name = layer["picture"][:-4]
            self._text(surface, fit_text(self.tiny, f"{index + 1} {name}", NAMES_W - 8), (rect.x + 6, rect.y + 2),
                       YELLOW if picked else WHITE, font=self.tiny)
            self.hot.append(Hot(pygame.Rect(rect.x, rect.y, NAMES_W, ROW_H), None, "Click to pick this layer."))
            keys = layer.get("keys") or []
            points = sorted(float(k.get("at", 0)) for k in keys)
            if len(points) > 1:
                pygame.draw.line(surface, DARK, (self._x_of(points[0]), rect.centery), (self._x_of(points[-1]), rect.centery))
            for k, key in enumerate(keys):
                x = round(self._x_of(float(key.get("at", 0))))
                color = YELLOW if picked and k == self.key else WHITE if picked else GREY
                pygame.draw.polygon(surface, color, [(x, rect.y + 4), (x + 5, rect.centery), (x, rect.bottom - 4),
                                                     (x - 5, rect.centery)])
            self.hot.append(Hot(pygame.Rect(TRACK.x, rect.y, TRACK.width, ROW_H), None,
                                "Click to add a key here (it holds what the layer shows then); drag a key to move "
                                "it; right-click one to remove it."))
        if not layers:
            self._text(surface, "No layers yet: add one on the Transition tab.", (TRACK.x + 8, self._row_rect(1).y + 2),
                       GREY, font=self.tiny)
        hidden = len(layers) - len(self._shown_layers())
        if hidden > 0:
            self._text(surface, f"{hidden} more (scroll)", (TIMELINE.x + 6, TIMELINE.bottom - 18), GREY, font=self.tiny)
        play_x = round(self._x_of(self.t))
        surface.fill(WHITE, (play_x, TIMELINE.y, 1, TIMELINE.height))

    def _draw_top(self, surface):
        y = 9
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Try it", self.try_it, self.transition is not None, "Play it once on the whole screen, as in the "
                                                                        "game (Escape stops it)."),
                   ("Save", self.save, not self.place.read_only, "Save it (Ctrl+S)."),
                   ("Back", self.leave, True, "Back to the list (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",),
                       "Its name, as lists show it; its file name comes from it.", limit=lib.MAX_NAME)
        where = f"{self.place.name}: transitions/{self.transition_id}.json" if self.transition_id else \
            f"{self.place.name}: not saved yet"
        if self.dirty and self.transition_id:
            where += " (changed)"
        self._text(surface, fit_text(self.small, where, right - 330), (322, y + 2), GREY)

    def _draw_trying(self, surface):
        trying = self.trying
        run = trying["run"]
        frame = (trying["old"] if run.time < run.transition.swap else trying["new"])
        surface.blit(frame, (0, 0))
        run.draw(surface)

    # --- The panel's tabs ---

    def _rows_transition(self):
        rows = [self._header("Transition"),
                self._number_row(("length",), "length"),
                self._number_row(("swap",), "swap")]
        if self.used_for:
            rows.append(self._note(f"{self.place.name} uses it for {', '.join(self.used_for)}.", OK))
        rows.append(self._header("Layers", "drawn in this order, the first at the back"))
        layers = self.model.get("layers") or []
        for i, layer in enumerate(layers):
            def draw(surface, x, y, n=i, its_layer=layer):
                name = lib.KIND_NAMES.get(its_layer.get("kind"), "?")
                if its_layer.get("kind") == "shape":
                    name += ": " + lib.SHAPE_NAMES.get(its_layer.get("shape", "full"), "")
                elif its_layer.get("kind") == "picture":
                    name += ": " + (its_layer.get("picture") or "(none)")
                keys = len(its_layer.get("keys") or [])
                self._button(surface, (x, y, self.PANEL.width - 116, 30), f"{n + 1}. {name} ({keys} key{'s' if keys != 1 else ''})",
                             lambda: self.pick_layer(n), "Pick this layer.", active=n == self.layer)
                bx = x + self.PANEL.width - 110
                self._arrow(surface, (bx, y, 30, 30), True, lambda: self.move_this_layer(n, -1),
                            "Draw it further back (up the list).", n > 0)
                self._arrow(surface, (bx + 32, y, 30, 30), False, lambda: self.move_this_layer(n, 1),
                            "Draw it further forward (down the list).", n < len(layers) - 1)
                self._button(surface, (bx + 64, y, 30, 30), "x", lambda: self.remove_layer(n), "Remove this layer.")
            rows.append((self.ROW, draw))
        full = len(layers) >= trans.MAX_LAYERS
        rows.append(self._buttons_row([
            ("+ Colour", lambda: self.add_layer("shape"), "A colour: the whole screen, a shape, a hole, stripes or "
             "diamonds.", not full),
            ("+ Picture", lambda: self.add_layer("picture"), "One of the world's transition pictures.", not full),
            ("+ Screen", lambda: self.add_layer("screen"), "The screen it started on: slide, zoom, spin, fade or "
             "pixelate it.", not full),
            ("+ Effect", lambda: self.add_layer("effect"), "One of the game's effects: sparkles, a dust puff or "
             "smoke, from its first key.", not full)]))   # (19d)
        rows.append(self._buttons_row([
            ("+ Party", lambda: self.add_layer("party"), "(Battles) everyone on your side, from where they stand "
             "to their battle spots.", not full),
            ("+ Enemies", lambda: self.add_layer("enemies"), "(Battles) the enemies: the one you walked into slides "
             "in, the others fade in.", not full),
            ("+ SOUL", lambda: self.add_layer("soul"), "(Battles) your SOUL, from you to a spot such as FIGHT.",
             not full)]))
        rows.append(self._header("Sounds"))
        options = self.sound_options
        for i, sound in enumerate(self.model.get("sounds") or []):
            def draw(surface, x, y, n=i):
                end = self._number(surface, x, y, ("sounds", n, "at"), "sound_at", width=56)
                rect = pygame.Rect(end + 8, y, self.PANEL.width - (end - x) - 56, 30)
                self._choice(surface, rect, ("sounds", n, "sound"), options, "The sound: the world's sounds/, or the "
                                                                             "game's.")
                self._button(surface, (x + self.PANEL.width - 42, y, 30, 30), "x", lambda: self.remove_sound(n),
                             "Remove this sound.")
                if n == self.sound:
                    surface.fill(YELLOW, (x - 4, y + 4, 2, 22))
            rows.append((self.ROW, draw))
        rows.append(self._buttons_row([("+ Sound", lambda: self.add_sound(), "A sound where the time is now.",
                                        len(self.model.get("sounds") or []) < trans.MAX_SOUNDS)]))
        if self.problems:
            rows.append(self._note("To fix: " + "; ".join(self.problems[:3]), RED))
        return rows

    def _rows_layer(self):
        layer = self._layer_model()
        if layer is None:
            return [self._header("Layer"), self._note("Pick a layer (on the timeline's left, or the Transition tab), "
                                                      "or add one there.")]
        i = self.layer
        rows = [self._header(f"Layer {i + 1}: {lib.KIND_NAMES.get(layer.get('kind'), '?')}")]
        kinds = [(k, lib.KIND_NAMES[k]) for k in trans.KINDS]
        rows.append(self._kind_row(kinds))
        kind = layer.get("kind")
        path = ("layers", i)
        if kind == "shape":
            rows.append(self._choice_row("Shape", path + ("shape",), list(lib.SHAPE_NAMES.items()),
                                         "The whole screen, a rectangle, a circle (or oval), stripes or diamonds.",
                                         default="full"))
            shape = layer.get("shape", "full")
            if shape in ("rect", "circle"):
                rows.append(self._toggle_row("Hole", path + ("hole",), "On: everything but the shape is covered (a "
                                             "closing circle, say).", default=False))
            if shape in ("stripes", "diamonds"):
                rows.append(self._number_row(path + ("count",), "count"))
                rows.append(self._choice_row("From", path + ("dir",), [(d, d.capitalize()) for d in trans.DIRS],
                                             "Which side they fill from (and, with Sweep, start from).", default="left"))
                rows.append(self._number_row(path + ("sweep",), "sweep"))
        elif kind == "picture":
            pictures = [(p, p) for p in self.picture_list]
            rows.append(self._choice_row("Picture", path + ("picture",), pictures or [(None, "(none yet)")],
                                         "One of the world's transition pictures (transitions/)."))
            rows.append(self._buttons_row([("Import picture...", self.import_picture,
                                            "Add a PNG to the world's transitions/ and use it here. (You can also drag "
                                            "a PNG onto the window.)", not self.place.read_only)]))
        elif kind in ("party", "enemies"):
            if kind == "party":
                rows.append(self._number_row(path + ("jump",), "jump"))
            rows.append(self._number_row(path + ("stagger",), "stagger"))
        elif kind == "soul":
            rows.append(self._choice_row("To", path + ("to",), [("fight", "FIGHT"), ("box", "The box"),
                                                                ("center", "The middle")],
                                         "Where it goes at move 1.", default="fight"))
        elif kind == "effect":   # (19d)
            rows.append(self._choice_row("Effect", path + ("effect",), list(effects.NAMES.items()),
                                         "Which effect: " + " ".join(effects.HELP.values()), default="sparkles"))
            rows.append(self._note("It plays from its first key. If its last key is later than one burst lasts, "
                                   "it keeps going until then. Its keys move it, size it and fade it."))
        if kind in trans.SPECIAL:
            rows.append(self._note("Shows only in a battle's transitions: as a battle starts it goes from the room "
                                   "(move 0) to the battle (move 1); as one ends, back."))
        rows.append(self._header("Keys", "click one to change it"))
        for k, key in enumerate(layer.get("keys") or []):
            def draw(surface, x, y, k=k, its_key=key):
                values = ", ".join(f"{VALUE_LABELS.get(n, n).lower()} {_shown(its_key[n])}" for n in lib.values_for(layer)
                                   if n in its_key)
                self._button(surface, (x, y, self.PANEL.width - 50, 30),
                             fit_text(self.small, f"{float(its_key.get('at', 0)):.2f}s: {values or 'nothing'}", self.PANEL.width - 60),
                             lambda: self._pick_key(k), "Pick this key.", active=k == self.key)
                self._button(surface, (x + self.PANEL.width - 44, y, 30, 30), "x", lambda: self.remove_key(i, k),
                             "Remove this key.")
            rows.append((self.ROW, draw))
        rows.append(self._buttons_row([("+ Key here", lambda: self.add_key(i, self.t), "A key where the time is now.",
                                        True)]))
        rows.append(self._buttons_row([("Duplicate", self.duplicate_layer, "Another layer just like this one.",
                                        len(self.model.get("layers") or []) < trans.MAX_LAYERS),
                                       ("Remove layer", self.remove_layer, "Remove this layer.", True)]))
        return rows

    def _arrow(self, surface, rect, up, action, its_tip, enabled):
        rect = pygame.Rect(rect)
        hovered = enabled and rect.collidepoint(pygame.mouse.get_pos())
        if hovered:
            pygame.draw.rect(surface, HOVER_BG, rect, border_radius=4)
        self.hot.append(Hot(rect, action if enabled else None, its_tip))
        color = YELLOW if hovered else WHITE if enabled else DARK
        cx, cy = rect.center
        tip, base = (cy - 5, cy + 4) if up else (cy + 5, cy - 4)
        pygame.draw.polygon(surface, color, [(cx, tip), (cx + 7, base), (cx - 7, base)])

    def _kind_row(self, kinds):
        def draw(surface, x, y):
            self._label(surface, x, y, "Kind", "What the layer is. Changing it keeps its keys' times.")
            values = [k for k, _n in kinds]
            current = self._layer_model().get("kind")

            def step(direction):
                index = values.index(current) if current in values else -1
                self.set_kind(values[(index + direction) % len(values)])
            self._cycle(surface, pygame.Rect(x + self.LABEL_W, y, self.PANEL.width - self.LABEL_W - 12, 30), current,
                        dict(kinds), step, "What the layer is.")
        return self.ROW, draw

    def _pick_key(self, k):
        self._stop_typing()
        self.key = k
        keys = self._keys()
        if k < len(keys):
            self.t = min(self.length, float(keys[k].get("at", 0)))
            self.preview_cache = None
        self.tab = 2

    def _rows_key(self):
        layer = self._layer_model()
        keys = self._keys()
        if layer is None or self.key is None or self.key >= len(keys):
            return [self._header("Key"), self._note("Pick a key: click one on the timeline (or on the Layer tab). "
                                                    "Clicking a layer's row where there's none adds one.")]
        path = ("layers", self.layer, "keys", self.key)
        key = keys[self.key]
        rows = [self._header(f"Key at {float(key.get('at', 0)):.2f}s", f"layer {self.layer + 1}"),
                self._number_row(path + ("at",), "at")]
        curves = [(c, tween.NAMES[c]) for c in tween.CURVES]
        rows.append(self._choice_row("Curve", path + ("ease",), curves,
                                     "How it gets here from the key before: steady, easing in or out, going past and "
                                     "back, bouncing, wobbling, or in hops.", default="linear"))
        if key.get("ease") == "steps":
            rows.append(self._number_row(path + ("steps",), "steps"))
        rows.append(self._header("What it changes", "- : it doesn't change here"))
        for name in lib.values_for(layer):
            if name == "color":
                rows.append(self._colour_row(path))
            else:
                rows.append(self._value_row(path, name))
        rows.append(self._buttons_row([("Remove key", self.remove_key, "Remove this key (Delete).", True)]))
        return rows

    def _value_row(self, path, name):
        def draw(surface, x, y):
            spec = self.NUMBERS[name]
            self._label(surface, x, y, spec[0], spec[6])
            end = self._number(surface, x + self.LABEL_W, y, path + (name,), name)
            if self._get(path + (name,)) is not None:
                self._button(surface, (end + 6, y, self._width("Clear") + 18, 30), "Clear",
                             lambda: self._set(path + (name,), None), "Don't change it at this key.")
        return self.ROW, draw

    def _colour_row(self, path):
        def draw(surface, x, y):
            self._label(surface, x, y, "Colour", VALUE_HELP["color"])
            value = self._get(path + ("color",))
            box = pygame.Rect(x + self.LABEL_W, y, 112, 30)
            self._text_box(surface, box, path + ("color",), VALUE_HELP["color"] + " Type it, or pick one beside it.",
                           limit=7, kind="text")
            bx = box.right + 6
            for code, label in SWATCHES:
                rect = pygame.Rect(bx, y + 3, 24, 24)
                surface.fill(tuple(int(code[i:i + 2], 16) for i in (1, 3, 5)), rect)
                pygame.draw.rect(surface, YELLOW if value == code else DARK, rect, width=2)
                self.hot.append(Hot(rect, lambda c=code: self._set(path + ("color",), c), f"{label}."))
                bx += 28
            if value is not None:
                self._button(surface, (bx + 4, y, self._width("Clear") + 18, 30), "Clear",
                             lambda: self._set(path + ("color",), None), "Don't change it at this key.")
        return self.ROW, draw


def _shown(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)
