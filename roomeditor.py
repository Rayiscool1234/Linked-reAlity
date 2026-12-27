"""The room editor (step 16c): place people, signs, chests, doors, spawn points, triggers,
enemies, walls and decorations in a world's rooms, and change what was made in Tiled.

    editor = RoomEditor(font, small)
    editor.open(place, room_id, data, ask=ask, on_exit=on_exit, saved=None, parties=[...],
                on_walk=..., pick_png=...)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt);  a file dropped on the window: editor.drop(path)

place: a placelib place (one of your worlds; a built-in one can only be looked at). data:
the room's placed layer (placelib.py has the format). ask(question, [(label, action)...])
shows a question. on_exit(room_id) runs when it closes. on_walk(layer, party, start) plays
the room as it is now ("Walk around"); the game calls editor.back() afterwards. parties:
[(key, label)] for who you walk as. pick_png(): a PNG from a file dialog, or None.

The screen: a top bar (the room; Undo, Redo, Walk around, Save, Back); the room on the
left, drawn as in the game, with what's placed in it (drag to move, the corner of a door,
trigger or wall to resize it; things snap to the room's tiles, Shift places them freely;
the mouse wheel scrolls, Ctrl+wheel zooms, dragging empty floor or the right button moves
the view); under it a bar to add things; on the right three tabs: Thing (what's picked),
Talk (what it says: pages, choices, effects) and Room (its music, what happens on entering
it, and a list of everything in it). Things made in Tiled show with a lock: they can be
hidden, moved, and have their look and words changed (placed/<room>.json keeps that; the
Tiles tab, 18a, is what changes the map file itself).
Keys: Delete removes (or hides) what's picked, Ctrl+D copies it, the arrow keys nudge it
(Shift: a tile), Ctrl+Z / Ctrl+Y undo and redo, Ctrl+S saves, Escape goes back.

(18a) A fourth tab, Tiles, paints the room itself: its tiles, layers and walls, its size,
with the map's tilesets and your stamps (tilestab.py; the map is maplib.MapDoc). Save
writes rooms/<room>.tmj too then, in Tiled's format. Undo and redo go through the tiles
and the placed things together (RoomHistory). Not on a server (live mode).

Everything you change is kept in `model`, the placed layer; placelib.clean() tidies it for
saving into placed/<room>.json. The panel is a formeditor.FormEditor.

(16c.5) Live mode: open(..., live=link) edits a server's live things in the room instead
(liveplace.py); nothing is written to the world. The link (main.py makes it) has
    room_id, staff, restorer   who you are there (restorer: owner or admin)
    only, new                  one thing only (/place, F > Edit): its id, and whether it's new
    save(layer) / place(thing) / change(id, thing)   send it; the answer comes back through
                               editor.live_answer(message)
    history() / restore(at)    the room's saves (they come back through live_history(saves))
    share(path) -> "~fp"       one of your own looks, shared with the server
    own_look                   your character's look, for players' things (a name or "~fp")
    shared_look(fp) -> path    to show shared looks
    server_shops               (16d) the server's own shops {id: shop}; edit_shop(id or None,
                               done(id)) opens the shop editor on one (None: a new one)
Players (not staff) get one thing at a time: people, signs and decorations that only say
words. Things placed by someone else show who placed them. The world's own things (made
in Tiled, or placed in its files: keys "p:<id>") can be hidden or changed, as in 16c.
"""
import copy
import re
import time
from types import SimpleNamespace
from typing import Any

import pygame

import effects   # (19d)
import contest   # (19f.3)
import maplib
import placelib as lib
import worldfiles as wf
from areas import BATTLE_NAMES, MAX_AREA, SIDES, battles_off, clean_area, clean_attack, clean_side, with_battles
from editorkit import DARK, HISTORY, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from overworld import _object_box
from patterns import PatternBook
from pixeleditor import PixelEditor
from paths import FONTS_DIR, MUSIC_DIR, VOICES_DIR
from spritelib import SpriteLibrary
from tiled import ObjectLayer
from tilestab import TilesTab
from ui import GREY, WHITE, YELLOW, fit_text
from worlds import World, WorldError, read_manifest, set_travel

TOP = pygame.Rect(0, 0, 1280, 50)
VIEW = pygame.Rect(0, 51, 766, 590)
BAR = pygame.Rect(0, 645, 766, 75)
PANEL = pygame.Rect(776, 56, 498, 658)
TABS = ("Thing", "Talk", "Room", "Tiles")
TAB_HELP = {"Thing": "What you picked in the room: where it is, how it looks, what it does.",
            "Talk": "What it says when you talk to it (or step on it): pages, choices and what they do.",
            "Room": "The room's music, what happens when you come in, and everything in it.",
            "Tiles": "Paint the room itself: its tiles, layers and walls, and its size."}   # (18a)
LABEL_W = 150
ROW = 36
ZOOMS = (1, 2, 3, 4)
DRAFT_EVERY = 60.0
AGAIN = (None, 1, 5, 10, 30, 60, 240)
MORE_KINDS = ("travel", "game", "seat", "spot")   # (19f.3) on the bar's second row
COLORS = {"door": (90, 150, 255), "trigger": (190, 110, 255), "wall": (255, 90, 90), "spawn": (120, 230, 140),
          "effect": (255, 230, 120)}   # (19d)
NUMBERS = {
    "count": ("How many", 1, lib.MAX_COUNT, 1, True, None, "How many of the item."),
    "money": ("Money", 1, lib.MAX_MONEY, 5, True, "none", "Money in it (none: only the item)."),
    "amount": ("Money", -lib.MAX_MONEY, lib.MAX_MONEY, 5, True, None, "Money given (or taken, below 0)."),
    "x": ("X", -lib.MAX_SIDE, lib.MAX_SIDE, 1, True, None, "Across the room, in room pixels."),
    "y": ("Y", -lib.MAX_SIDE, lib.MAX_SIDE, 1, True, None, "Down the room, in room pixels."),
    "w": ("Width", 4, lib.MAX_SIDE, 1, True, None, "Its width, in room pixels."),
    "h": ("Height", 4, lib.MAX_SIDE, 1, True, None, "Its height, in room pixels."),
    "strength": ("Strength", 1, 20, 1, True, None, "How far the screen shakes, in pixels."),   # (19e)
    "seconds": ("Seconds", 0.25, lib.MAX_WAIT, 0.25, False, None, "How long to wait, in seconds."),
}
NUMBER_START = {"money": 10, "count": 1, "amount": 10}
EFFECT_NAMES = {"set": "Set a flag", "clear": "Clear a flag", "give": "Give an item", "take": "Take an item",
                "money": "Money", "heal": "Heal", "battle": "Start a battle", "warp": "Go to a room",
                # (19e) cutscenes
                "move": "Walk", "camera": "Camera", "fade": "Fade", "flash": "Flash", "shake": "Shake",
                "transition": "Transition", "effect": "Sparkles etc.", "wait": "Wait",
                "party": "Party stands",   # (20a)
                "recruit": "Someone joins", "dismiss": "Someone leaves"}   # (20b)
COLOR_NAMES = {c: c.title() for c in lib.CUTSCENE_COLORS}
FACING_NAMES = {"down": "Down", "left": "Left", "right": "Right", "up": "Up"}
_CONDITION = re.compile(r"[^A-Za-z0-9_!:-]")   # (: for companion:dot, 20b)


def _unsigned(layer):
    """A layer without who placed what (16c.5), to compare what's here with the server's."""
    out = lib.clean(layer)
    out["things"] = [{k: v for k, v in t.items() if k not in ("by", "by_name", "at")} for t in out["things"]]
    return out


def _a(noun):
    return ("an " if noun[0] in "aeiou" else "a ") + noun


def _padlock(surface, x, y, color=(170, 170, 190)):
    """A tiny padlock: this was made in Tiled."""
    pygame.draw.rect(surface, color, (x + 1, y, 5, 4), width=1)
    surface.fill(color, (x, y + 3, 7, 5))
    surface.fill((40, 40, 50), (x + 3, y + 5, 1, 2))


class _Files:
    @staticmethod
    def check_name(_name, _place, editing=None):
        return editing, None

    save, save_draft, clean = staticmethod(lib.save_layer), staticmethod(lib.save_draft), staticmethod(lib.clean)

    @staticmethod
    def drop_draft(place, room_id):   # (18a: the tiles' draft too)
        lib.drop_draft(place, room_id)
        maplib.drop_draft(place, room_id)


FILES = _Files()


class _LiveFiles(_Files):
    """(16c.5) Live mode: nothing is kept on this computer (the server keeps it)."""

    @staticmethod
    def save_draft(*_args):
        pass

    @staticmethod
    def drop_draft(place, room_id):
        pass


LIVE_FILES = _LiveFiles()
PLAYER_KINDS = ("person", "sign", "decoration")


class Offer:
    """What the world has to pick from."""

    def __init__(self, world, room_id):
        self.items = sorted(((i.id, i.name) for i in world.items().items.values()), key=lambda p: p[1].lower())
        book = world.battles()
        self.enemies = sorted(book.enemies)
        self.battles = sorted(book.battles)
        self.rooms = world.room_ids()
        self.companions = sorted(((c.id, c.name) for c in world.companions()), key=lambda p: p[1].lower())   # (20b)
        self.scripts = sorted(n for n in world.dialogue().scripts if not n.startswith("placed-"))
        self.shops = sorted(((k, v["name"]) for k, v in world.shops().shops.items()), key=lambda p: p[1].lower())
        root = world.root
        self.faces = sorted({p.stem for p in (root / "faces").glob("*.png")})
        self.voices = [n for n, _w in wf.audio_names(root / "voices", VOICES_DIR, wf.SOUND_SUFFIXES)]
        self.tracks = [n for n, _w in wf.audio_names(root / "music", MUSIC_DIR, wf.MUSIC_SUFFIXES)]
        # noinspection PyBroadException
        try:   # (19e) transitions for doors and pages: the world's own, then the game's
            self.transitions = world.transition_book().names()
        except Exception:   # (a world whose transitions can't be read still edits)
            self.transitions = []
        own = PatternBook(root)   # (19f.3) attacks a dodge contest can mix in: the world's, if they're fair
        self.own_patterns = sorted(n for n in own.names() if own.get(n).world and contest.fair(own.get(n)))
        self.spawns = {}
        for other in self.rooms:
            names = []
            try:
                names = list(world.room(other).spawns)
            except WorldError:
                pass
            self.spawns[other] = names
        self.room_id = room_id

    def spawns_of(self, room_id, model):
        names = list(self.spawns.get(room_id, []))
        if room_id == self.room_id:   # (this room's: as they are in the editor now)
            names = [n for n in names if not any(t["kind"] == "spawn" and t.get("name") == n for t in model["things"])]
            names += [t.get("name") for t in model["things"] if t["kind"] == "spawn" and t.get("name")]
        return sorted(set(names))


class RoomHistory(History):
    """(18a) Undo and redo over the placed things and the room's tiles together: each step
    also keeps how far along the map's own steps (maplib.MapDoc) it was."""

    def __init__(self, model, doc):
        super().__init__(model)
        self.doc = doc
        self.marks = [doc.pos]

    def commit(self, model, merge=None):
        same = merge is not None and merge == self.merge and time.time() - self.merge_time < 1.0
        pos = self.doc.pos
        if same and pos == self.marks[self.i]:
            self.steps[self.i] = copy.deepcopy(model)
        elif model != self.steps[self.i] or pos != self.marks[self.i]:
            self.steps = self.steps[:self.i + 1] + [copy.deepcopy(model)]
            self.marks = self.marks[:self.i + 1] + [pos]
            if len(self.steps) > HISTORY:
                self.steps, self.marks = self.steps[-HISTORY:], self.marks[-HISTORY:]
                self.doc.prune(self.marks[0])
            self.i = len(self.steps) - 1
        self.merge, self.merge_time = merge, time.time()

    def undo(self):
        model = super().undo()
        self.doc.goto(self.marks[self.i])
        return model

    def redo(self):
        model = super().redo()
        self.doc.goto(self.marks[self.i])
        return model


class RoomEditor(TilesTab, FormEditor):
    flash_area = VIEW
    VIEW_AREA, BAR_AREA = VIEW, BAR
    NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL, LABEL_W, ROW = NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL, LABEL_W, ROW
    TEXT_LIMIT = lib.MAX_TEXT
    NOUN = "room"
    TALK_EFFECTS = lib.EFFECTS   # (16d: the shop editor borrows the page rows, with fewer effects)
    live: Any
    layer_name: str
    only: Any
    staff: bool
    waiting: Any
    restoring: bool
    history_saves: Any
    ask: Any
    on_exit: Any
    on_walk: Any
    pick_png: Any
    parties: list
    party: str
    scroll: dict
    time: float
    last_draft: float
    zoom: int
    view_x: float
    view_y: float
    history: Any
    world_format: int
    press_pos: Any
    on_library: Any

    @property
    def room_id(self):
        return self.item_id

    @room_id.setter
    def room_id(self, value):
        self.item_id = value

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = lib.empty()
        self.place = None
        self.library = SpriteLibrary(font, small)
        self.pixel = PixelEditor(font, small)   # (18b) Draw on a tile
        self.selected = None
        self.drag: Any = None
        self.areas = []
        self.more_kinds = False   # (19f.3) the bar shows the second row of kinds

    def _files(self) -> Any:
        return LIVE_FILES if self.live is not None else FILES

    @property
    def name(self):
        if self.only is not None:
            thing = self.thing_by_id(self.only)
            return (thing.get("name") or lib.KIND_NAMES[thing["kind"]]) if thing else "it"
        return f"the room {self.room_id}"

    def thing_by_id(self, thing_id) -> Any:
        return next((t for t in self.model["things"] if t["id"] == thing_id), None)

    # --- Opening and closing ---

    def open(self, place, room_id, data, ask, on_exit, saved=None, parties=(("default", "Default (LV 1)"),),
             on_walk=None, pick_png=None, live: Any = None):
        self.place, self.room_id = place, room_id
        self.live = live
        self.layer_name = "live" if live is not None else "placed"
        self.only = live.only if live is not None else None
        self.staff = live.staff if live is not None else True
        self.TABS = TABS[:2] if self.only is not None else TABS[:3] if live is not None else TABS
        self.waiting = None        # (16c.5) an answer from the server we're waiting for: (then,)
        self.restoring = False     # (16c.5) a room put back: take the server's layer when it comes
        self.history_saves = None  # (16c.5) the room's saves, once asked for
        self.ask, self.on_exit, self.on_walk, self.pick_png = ask, on_exit, on_walk, pick_png
        self.parties = list(parties) or [("default", "Default (LV 1)")]
        self.party = self.parties[0][0]
        self.model = lib.check_layer(data)[0]
        self.saved = lib.check_layer(saved)[0] if saved is not None else copy.deepcopy(self.model)
        self.doc = None
        self.tab = 0
        self.scroll = {t: 0 for t in TABS}
        self.typing = None
        self.shown = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.world_warned = False
        self.away = False
        self.selected = None
        self.drag = None
        self.zoom = 2
        self.view_x = self.view_y = 0
        self._load_world()
        draft = None
        if live is None and saved is not None:   # (18a: opened with its unsaved changes: the tiles' too)
            found = maplib.load_draft(place, room_id)
            draft = maplib.doc_from_draft(place, room_id, found[0]) if found is not None else None
        try:
            self._tiles_open(draft)
        except maplib.MapError as err:
            raise WorldError(str(err)) from None
        self.history = RoomHistory(self.model, self.doc)
        self._fit()
        self.visible = True
        if self.only is not None:   # (16c.5: one thing: picked, and in view)
            thing = self.thing_by_id(self.only)
            if thing is not None and self.live.new:
                self._defaults(thing)
                self.saved = copy.deepcopy(self.model)
                self.history = RoomHistory(self.model, self.doc)
            self.selected = self._only_sel()
            if self.selected is not None:
                self._pick(self.selected)
        self._changed(commit=False)

    def _load_world(self):
        root = self.place.world_root
        self.world = World(read_manifest(root, self.place.read_only))
        if self.live is not None:   # (16c.5: the room as the world has it, without the live things)
            self.world.live = {self.room_id: lib.empty()}
            self.world.shared_look = self.live.shared_look
        else:
            self.world.placed = {self.room_id: lib.empty()}   # (the map as drawn in Tiled, nothing placed)
        self.room = self.world.room(self.room_id)
        self.tiled = [obj for layer in self.room.tmap.layers if isinstance(layer, ObjectLayer)
                      and layer.name != self.layer_name for obj in layer.objects]
        self.map_off = battles_off(self.room.properties.get("no_battles"))   # (19f.3)
        self.map_attack = clean_attack(self.room.properties.get("attack")) is True   # (20.5c)
        self.map_side = clean_side(self.room.properties.get("world"))   # (19g.1)
        self.map_area = clean_area(self.room.properties.get("area"))   # (19f.3) what the map itself says
        self.offer = Offer(self.world, self.room_id)
        manifest = wf.read_json(root / "manifest.json") or {}
        self.world_format = manifest.get("format_version", 1) if isinstance(manifest, dict) else 1

    def _fit(self, whole=False):
        """The room at 2x (whole: the biggest zoom that shows all of it), its middle in the view."""
        fits = [z for z in ZOOMS if self.room.width * z <= VIEW.width and self.room.height * z <= VIEW.height]
        self.zoom = (fits[-1] if fits else 1) if whole else max(2, fits[-1] if fits else 2)
        self.view_x = (self.room.width * self.zoom - VIEW.width) // 2
        self.view_y = (self.room.height * self.zoom - VIEW.height) // 2
        self._clamp_view()

    def back(self):
        """After Walk around: as it was."""
        self.away = False
        self.visible = True
        self._changed(commit=False)

    def close(self):
        self.library.close()
        if self.tdrag is not None:
            self._t_cancel()
        super().close()

    @property
    def dirty(self):
        """(18a) Changed: what's placed, or the tiles."""
        return super().dirty or (self.doc is not None and self.live is None and self.doc.dirty)

    def keep_draft(self):
        super().keep_draft()
        if (self.visible or self.away) and self.live is None and self.doc is not None and self.doc.dirty:
            maplib.save_draft(self.place, self.room_id, self.doc)   # (18a: the tiles too)
        if self.pixel.visible:
            self.keep_tile_draft()   # (18b: tiles being drawn)

    # --- The model ---

    def _changed(self, commit=True, merge=None):
        for thing in self.model["things"]:   # (an emptied "only when" means always)
            if thing.get("if") in ("", "!"):
                thing.pop("if")
        if commit:
            self.history.commit(self.model, merge)
        sel = self.selected
        if sel and sel[0] == "placed" and sel[1] >= len(self.model["things"]):
            self.selected = None
        if sel and sel[0] == "tiled" and not any(o.id == sel[1] for o in self.tiled):
            self.selected = None
        self._sync_tiles()

    def undo(self):
        self.drag = None
        if self.tdrag is not None:
            self._t_cancel()
        super().undo()

    def redo(self):
        self.drag = None
        if self.tdrag is not None:
            self._t_cancel()
        super().redo()

    @property
    def thing(self) -> Any:
        sel = self.selected
        return self.model["things"][sel[1]] if sel and sel[0] == "placed" else None

    def _tkey(self, obj):
        """The key of a change to one of the world's own things: its Tiled id, or (16c.5,
        live) "p:" and the id of something placed in the world's files."""
        if self.live is not None and obj.layer == "placed" and "thing" in obj.properties:
            return f"p:{obj.properties['thing']}"
        return str(obj.id)

    def save(self, then=None):
        self._stop_typing()
        if self.live is not None:
            self._save_live(then)
            return
        if self.place.read_only:
            self._flash("The built-in worlds are read-only.", RED)
            return
        if not self.world_warned:
            def go_on():
                self.world_warned = True
                self.save(then)
            older = "" if self.world_format >= lib.WORLD_FORMAT or lib.is_empty(self.model) else \
                " Copies of the game older than 16c won't open it any more (they can't show placed things)."
            self.ask(f"Saving changes {self.place.name}'s fingerprint, so friends need your updated copy of the world "
                     f"to join your games in it.{older} Save?", [("Save", go_on), ("Cancel", None)])
            return
        tiles = self.doc.dirty
        try:
            if tiles:   # (18a: the room's map, and tilesets whose tiles were made solid or not)
                self.doc.save()
                maplib.drop_draft(self.place, self.room_id)
            lib.save_layer(self.place, self.room_id, self.model)
        except (OSError, maplib.MapError) as err:
            self._flash(f"Couldn't save: {err}", RED)
            return
        self.world_format = max(self.world_format, lib.WORLD_FORMAT if not lib.is_empty(self.model) else 1)
        self.saved = copy.deepcopy(self.model)
        problems = self._problems()
        where = f"rooms/{self.room_id}.tmj and placed/{self.room_id}.json" if tiles else f"placed/{self.room_id}.json"
        self._flash(f"Saved ({where})." + (f" {len(problems)} thing(s) to fix: {problems[0]}"
                                           if problems else ""), WARN if problems else OK)
        if then:
            then()

    def _save_live(self, then):
        """(16c.5) Send it to the server; live_answer() says how it went."""
        if self.waiting is not None:
            self._flash("Still waiting for the server...", GREY)
            return
        live = self.live
        if self.only is not None:
            thing = self.thing_by_id(self.only)
            if thing is None:
                return
            sent = {k: v for k, v in thing.items() if k not in ("id", "by", "by_name", "at")}
            if live.new:
                live.place(sent)
            else:
                live.change(self.only, sent)
        else:
            live.save(lib.clean(self.model))
        self.waiting = (then,)
        self._flash("Sending it to the server...", GREY)

    def live_answer(self, message):
        """(16c.5) The server's answer to what was sent."""
        if self.waiting is None:
            return
        (then,), self.waiting = self.waiting, None
        if message.get("for") == "restore":
            self.restoring = False
            self._flash("The room was put back." if message.get("ok") else str(message.get("error"))[:200],
                        OK if message.get("ok") else RED)
            return
        if not message.get("ok"):
            self._flash(str(message.get("error") or "The server said no.")[:200], RED)
            return
        self.saved = copy.deepcopy(self.model)
        if self.only is not None:
            self._exit()   # (one thing: placed or changed, back to the world)
            return
        note = message.get("note")
        self._flash("Saved on the server." + (f" {note}" if note else ""), WARN if note else OK)
        if then:
            then()

    def live_history(self, saves):
        """(16c.5) The room's saves came: they're listed on the Room tab."""
        self.history_saves = [s for s in saves if isinstance(s, dict) and isinstance(s.get("at"), (int, float))]
        self._switch(2)

    def reload(self, layer, force=False):
        """(16c.5) The server's live things in this room changed (a save of ours, or the room
        put back): take them, unless there are changes here that aren't sent (force: anyway)."""
        layer = lib.check_layer(layer)[0]
        if _unsigned(layer) == _unsigned(self.model):   # (ours, back with who placed what)
            self.model.clear()
            self.model.update(layer)
            self.saved = copy.deepcopy(layer)
            return
        if self.dirty and not force and not self.restoring:
            return
        self.restoring = False
        self.model = layer
        self.saved = copy.deepcopy(layer)
        self.history = History(self.model)
        self.selected = None
        self._changed(commit=False)

    def _problems(self):
        """What the game would say about this room's placed things."""
        try:
            world = World(read_manifest(self.place.world_root, self.place.read_only))
            world.placed = {self.room_id: copy.deepcopy(self.model)}
            world.maps, world.tileset_data = self.unsaved_map()   # (18a: the tiles as they are here)
            room = world.room(self.room_id)
        except WorldError as err:
            return [str(err)]
        out = [p.split(": ", 1)[-1] for p in room.problems if "placed/" in p]
        for thing in self.model["things"]:   # (where doors lead: the world check does it for the whole world)
            leads = [thing] if thing["kind"] == "door" and thing.get("room") else []
            leads += [e for page in (thing.get("talk") or {}).get("pages", []) for e in page.get("effects", [])
                      if e["do"] == "warp"]
            for lead in leads:
                if lead["room"] not in self.offer.rooms:
                    out.append(f"{lib.thing_label(thing)} leads to the room '{lead['room']}', which isn't there")
                elif lead.get("spawn") not in self.offer.spawns_of(lead["room"], self.model):
                    out.append(f"{lib.thing_label(thing)} leads to the spawn point '{lead.get('spawn')}', which "
                               f"{lead['room']} doesn't have")
        return out

    # --- Adding, copying, removing ---

    def add(self, kind):
        if self.place.read_only:
            self._flash("The built-in worlds are read-only.", RED)
            return
        if len(self.model["things"]) >= lib.MAX_THINGS:
            self._flash(f"A room can have up to {lib.MAX_THINGS} placed things.", RED)
            return
        if kind == "effect" and sum(t["kind"] == "effect" for t in self.model["things"]) >= lib.MAX_ROOM_EFFECTS:
            self._flash(f"A room can have up to {lib.MAX_ROOM_EFFECTS} effects.", RED)   # (19d)
            return
        cx = (self.view_x + VIEW.width / 2) / self.zoom
        cy = (self.view_y + VIEW.height / 2) / self.zoom
        cx, cy = max(0, min(self.room.width, cx)), max(0, min(self.room.height, cy))
        x, y = self._snap_feet(cx, cy) if kind not in lib.RECT_KINDS else self._snap_point(cx, cy)
        thing = lib.new_thing(kind, self.model, x, y, self.room.tile_w)
        if self.live is not None:
            thing["id"] = lib.unique_id(self.model)   # (16c.5: live ids are never reused)
        for _try in range(12):   # (beside what's there already, not on top of it)
            if not any(abs(t["x"] - thing["x"]) < 1 and abs(t["y"] - thing["y"]) < 1 for t in self.model["things"]):
                break
            thing["x"] += self.room.tile_w * (3 if kind in lib.RECT_KINDS else 1)
        self._defaults(thing)
        self.model["things"].append(thing)
        self._changed()
        self.selected = ("placed", len(self.model["things"]) - 1)
        self._switch(0)
        self._flash(f"Added {_a(lib.KIND_NAMES[kind].lower())}. Drag it where it goes.", OK)

    def _defaults(self, thing):
        """A new thing's first settings from what the world has (a door's room, an enemy...)."""
        kind = thing["kind"]
        if kind == "door" and self.offer.rooms and not thing.get("room"):
            other = next((r for r in self.offer.rooms if r != self.room_id), self.offer.rooms[0])
            thing["room"] = other
            spawns = self.offer.spawns_of(other, self.model)
            if spawns:
                thing["spawn"] = spawns[0]
        if kind == "enemy" and self.offer.enemies and not (thing.get("enemy") or thing.get("battle")):
            thing["enemy"] = self.offer.enemies[0]
        if kind == "decoration" and not thing.get("sprite"):
            thing["sprite"] = "player"
        if kind == "shop" and not thing.get("shop"):   # (16d)
            if self.offer.shops:
                thing["shop"] = self.offer.shops[0][0]
            elif self.live is not None and getattr(self.live, "server_shops", None):
                thing["shop"], thing["server"] = sorted(self.live.server_shops)[0], True

    def duplicate(self):
        thing = self.thing
        if thing is None or self.place.read_only or self.only is not None:
            return
        copy_: Any = copy.deepcopy(thing)
        copy_["id"] = lib.unique_id(self.model) if self.live is not None else lib.next_id(self.model)
        for key in ("by", "by_name", "at"):
            copy_.pop(key, None)
        copy_["x"] += self.room.tile_w
        if copy_["kind"] == "spawn":
            copy_["name"] = f"{thing['name']}_2"
        self.model["things"].append(copy_)
        self._changed()
        self.selected = ("placed", len(self.model["things"]) - 1)

    def remove(self):
        sel = self.selected
        if not sel or self.place.read_only or self.only is not None:
            return
        if sel[0] == "placed":
            self.model["things"].pop(sel[1])
            self.selected = None
            self._changed()
        elif sel[0] == "tiled":
            key = self._tkey(self._tiled(sel[1]))
            change = self.model["tiled"].setdefault(key, {})
            change["hidden"] = not change.get("hidden")
            if not change["hidden"]:
                change.pop("hidden")
            if not change:
                self.model["tiled"].pop(key)
            self._changed()

    # --- Walk around ---

    def walk(self):
        if self.on_walk is None:
            return
        self._stop_typing()
        start = None
        thing = self.thing
        if thing is not None and thing["kind"] == "spawn":
            start = (thing["x"], thing["y"], thing.get("facing", "down"))
        self.away = True
        self.visible = False
        self.on_walk(copy.deepcopy(self.model), self.party, start)

    # --- Each frame ---

    def update(self, dt, keys):
        if self.pixel.visible:   # (18b)
            self.pixel.update(dt, keys)
            return
        if self.library.visible:
            self.library.update(dt, keys)
            return
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        if self.dirty and now - self.last_draft >= DRAFT_EVERY and not self.place.read_only:
            self.last_draft = now
            if super().dirty:
                lib.save_draft(self.place, self.room_id, self.model)
            if self.live is None and self.doc.dirty:   # (18a)
                maplib.save_draft(self.place, self.room_id, self.doc)
        self._hover(dt)

    def drop(self, path):
        if self.pixel.visible:   # (18b: a picture to trace)
            self.pixel.drop(path)
        elif self.library.visible:
            self.library.drop(path)
        elif self._tiles_on() and self.tiles_drop(path):   # (18a: a picture for a tileset, a stamp's .zip...)
            return
        else:
            self._flash("To make a look from a PNG, pick a Look's Library... and drop it there."
                        + (" (On the Tiles tab, a PNG becomes a tileset.)" if self.live is None else ""), GREY)

    def handle_event(self, evt):
        if self.pixel.visible:   # (18b)
            self.pixel.handle_event(evt)
            return
        if self.library.visible:
            self.library.handle_event(evt)
            return
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            self._key(evt)
        elif evt.type == pygame.MOUSEBUTTONDOWN:
            if self.typing is not None:
                self._stop_typing()
            self.press_pos = evt.pos
            if self.tdrag is not None:   # (18a: another button in the middle of a stroke: it ends)
                self._t_release(evt.pos)
            if VIEW.collidepoint(evt.pos) and evt.button in (1, 2, 3):
                if evt.button == 1 and self._hot_at(evt.pos) is not None and not self._in_view_hot(evt.pos):
                    self._press(evt.pos, 1)
                elif self._tiles_on():
                    self._t_view_press(evt.pos, evt.button)
                else:
                    self._view_press(evt.pos, evt.button)
            elif evt.button == 2 and self._tiles_on():
                self._tiles_panel_middle(evt.pos)
            elif evt.button in (1, 3):
                self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEMOTION:
            if self.tdrag is not None:
                self._t_motion(evt.pos)
            else:
                self._view_motion(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP:
            if self.tdrag is not None:
                self._t_release(evt.pos)
            else:
                self._view_release()
        elif evt.type == pygame.MOUSEWHEEL:
            mouse = pygame.mouse.get_pos()
            if PANEL.collidepoint(mouse) and self._tiles_on() and self._tiles_wheel(mouse, evt):
                return
            if VIEW.collidepoint(mouse):
                if held_ctrl():
                    self._zoom_at(mouse, 1 if evt.y > 0 else -1)
                elif held_shift():
                    self.view_x -= evt.y * 40
                else:
                    self.view_y -= evt.y * 40
                self._clamp_view()
            elif PANEL.collidepoint(mouse):
                tab = TABS[self.tab]
                self.scroll[tab] = max(0, self.scroll[tab] - evt.y * ROW)

    def _type_event(self, evt):
        super()._type_event(evt)
        typing = self.typing
        if typing is not None and typing["kind"] == "condition":   # a flag, maybe with a ! first
            text = _CONDITION.sub("", typing["text"].replace(" ", "_"))
            typing["text"] = text[:1] + text[1:].replace("!", "")

    def _key(self, evt):
        ctrl, shift = held_ctrl(), held_shift()
        key = evt.key
        if key == pygame.K_ESCAPE and self.tdrag is not None:   # (18a: a stroke, a rectangle, an edge: put back)
            self._t_cancel()
            return
        if key == pygame.K_ESCAPE and self._tiles_on() and self.adding is not None:
            self.adding = None
            return
        if self._tiles_on() and not ctrl and self._tiles_key(key):
            return
        if key == pygame.K_ESCAPE:
            drag, self.drag = self.drag, None
            if drag is not None and drag["mode"] in ("move", "resize"):   # (Escape mid-drag: put it back)
                if drag["mode"] == "move":
                    self._place(drag["sel"], *drag["from"])
                else:
                    thing = self.model["things"][drag["sel"][1]]
                    thing["w"], thing["h"] = drag["size"]
                return
            self.leave()
        elif ctrl and key == pygame.K_s:
            self.save()
        elif ctrl and key == pygame.K_z:
            if shift:
                self.redo()
            else:
                self.undo()
        elif ctrl and key == pygame.K_y:
            self.redo()
        elif ctrl and key == pygame.K_d and not self._tiles_on():
            self.duplicate()
        elif key == pygame.K_DELETE and not self._tiles_on():
            self.remove()
        elif key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            dx = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1}.get(key, 0)
            dy = {pygame.K_UP: -1, pygame.K_DOWN: 1}.get(key, 0)
            if self.selected is not None and not self.place.read_only and not self._tiles_on():
                step = self.room.tile_w if shift else 1
                x, y = self._position(self.selected)
                self._place(self.selected, x + dx * step, y + dy * (self.room.tile_h if shift else 1))
                self._changed(merge="nudge")
            else:
                self.view_x += dx * 40
                self.view_y += dy * 40
                self._clamp_view()

    # --- The view: positions, snapping, dragging ---

    def _to_room(self, pos):
        return (pos[0] - VIEW.x + self.view_x) / self.zoom, (pos[1] - VIEW.y + self.view_y) / self.zoom

    def _to_screen(self, x, y):
        return VIEW.x + x * self.zoom - self.view_x, VIEW.y + y * self.zoom - self.view_y

    def _clamp_view(self):
        width, height = self.room.width * self.zoom, self.room.height * self.zoom
        self.view_x = max(min(0, (width - VIEW.width) // 2) if width < VIEW.width else 0,
                          min(self.view_x, max(0, width - VIEW.width)))
        self.view_y = max(min(0, (height - VIEW.height) // 2) if height < VIEW.height else 0,
                          min(self.view_y, max(0, height - VIEW.height)))
        if width < VIEW.width:
            self.view_x = -(VIEW.width - width) // 2
        if height < VIEW.height:
            self.view_y = -(VIEW.height - height) // 2

    def zoom_by(self, step):
        self._zoom_at(VIEW.center, step)

    def _zoom_at(self, pos, step):
        index = ZOOMS.index(self.zoom) if self.zoom in ZOOMS else 1
        new = ZOOMS[max(0, min(len(ZOOMS) - 1, index + step))]
        if new == self.zoom:
            return
        rx, ry = self._to_room(pos)
        self.zoom = new
        self.view_x = rx * new - (pos[0] - VIEW.x)
        self.view_y = ry * new - (pos[1] - VIEW.y)
        self._clamp_view()

    def _snap_feet(self, x, y):
        """Feet in the middle of a tile's bottom edge (Shift: where they are)."""
        if held_shift():
            return round(x), round(y)
        tw, th = self.room.tile_w, self.room.tile_h
        return int(x // tw) * tw + tw // 2, (int(y // th) + 1) * th

    def _snap_point(self, x, y):
        if held_shift():
            return round(x), round(y)
        tw, th = self.room.tile_w, self.room.tile_h
        return round(x / tw) * tw, round(y / th) * th

    def _position(self, sel):
        if sel[0] == "placed":
            thing = self.model["things"][sel[1]]
            return thing["x"], thing["y"]
        if sel[0] == "tiled":
            obj = self._tiled(sel[1])
            change = self.model["tiled"].get(self._tkey(obj), {})
            return change.get("x", obj.x), change.get("y", obj.y)
        return 0, 0

    def _place(self, sel, x, y):
        if sel[0] == "placed":
            thing = self.model["things"][sel[1]]
            thing["x"], thing["y"] = lib.to_number(x), lib.to_number(y)
        elif sel[0] == "tiled":
            obj = self._tiled(sel[1])
            key = self._tkey(obj)
            change = self.model["tiled"].setdefault(key, {})
            if (x, y) == (obj.x, obj.y):
                change.pop("x", None)
                change.pop("y", None)
                if not change:
                    self.model["tiled"].pop(key)
            else:
                change["x"], change["y"] = lib.to_number(x), lib.to_number(y)

    def _tiled(self, object_id):
        return next(o for o in self.tiled if o.id == object_id)

    def _in_view_hot(self, pos):
        """Whether the hot area under the mouse belongs to the room itself (not a button over it)."""
        item = self._hot_at(pos)
        return item is not None and item.click is None

    def _view_press(self, pos, button):
        if button in (2, 3):
            self.drag = {"mode": "pan", "start": pos, "view": (self.view_x, self.view_y)}
            return
        hit = self._area_at(pos)
        if hit is None:
            self.selected = self._only_sel()
            self.drag = {"mode": "pan", "start": pos, "view": (self.view_x, self.view_y)}
            return
        sel, handle = hit
        self.selected = sel
        if self.tab == 2 or (self.tab == 1 and self._talk_base() is None):   # (what it is, unless it talks)
            self._switch(0)
        if self.place.read_only:
            return
        self.drag = {"mode": "resize" if handle else "move", "start": pos, "sel": sel,
                     "from": self._position(sel), "moved": False,
                     "size": (self.thing["w"], self.thing["h"]) if handle else None}

    def _view_motion(self, pos):
        drag = self.drag
        if drag is None:
            return
        dx, dy = pos[0] - drag["start"][0], pos[1] - drag["start"][1]
        if drag["mode"] == "pan":
            self.view_x = drag["view"][0] - dx
            self.view_y = drag["view"][1] - dy
            self._clamp_view()
            return
        if not drag["moved"] and abs(dx) + abs(dy) < 3:
            return
        drag["moved"] = True
        sel = drag["sel"]
        fx, fy = drag["from"]
        rx, ry = fx + dx / self.zoom, fy + dy / self.zoom
        if drag["mode"] == "resize":
            thing = self.model["things"][sel[1]]
            w, h = drag["size"]
            right, bottom = self._snap_point(fx + w + dx / self.zoom, fy + h + dy / self.zoom)
            thing["w"] = max(4, lib.to_number(right - fx))
            thing["h"] = max(4, lib.to_number(bottom - fy))
            return
        if sel[0] == "placed" and self.model["things"][sel[1]]["kind"] not in lib.RECT_KINDS + ("spawn",):
            x, y = self._snap_feet(rx, ry)
        elif sel[0] == "placed":
            x, y = self._snap_point(rx, ry)
        else:
            x, y = (round(rx), round(ry)) if held_shift() else self._snap_point(rx, ry)
        self._place(sel, x, y)

    def _view_release(self):
        drag, self.drag = self.drag, None
        if drag is not None and drag["mode"] in ("move", "resize") and drag["moved"]:
            self._changed()

    def _area_at(self, pos):
        only = self._only_sel()
        for rect, sel, handle in reversed(self.areas):
            if rect.collidepoint(pos) and (only is None or sel == only):
                return sel, handle
        return None

    def _only_sel(self):
        """(16c.5) One-thing mode: the selection it's locked to (None otherwise)."""
        if self.only is None:
            return None
        index = next((n for n, t in enumerate(self.model["things"]) if t["id"] == self.only), None)
        return ("placed", index) if index is not None else None

    # --- Drawing ---

    def draw(self, surface):
        if self.pixel.visible:   # (18b)
            self.pixel.draw(surface)
            return
        if self.library.visible:
            self.library.draw(surface)
            return
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_view(surface)
        for rect in ((0, 0, 1280, VIEW.top), (0, VIEW.bottom, 1280, 720 - VIEW.bottom),   # (what spills out of
                     (VIEW.right, VIEW.top, 1280 - VIEW.right, VIEW.height)):              # the view: covered)
            surface.fill((0, 0, 0), rect)
        pygame.draw.rect(surface, DARK, VIEW, width=1)
        self._draw_bar(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 5, TOP.bottom), (PANEL.left - 5, 719))
        self._draw_flash(surface)
        self._draw_help(surface, dragging=self.drag is not None or self.tdrag is not None)

    def _draw_top(self, surface):
        y = 9
        live = self.live
        buttons: list = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                         ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y).")]
        if live is not None and self.only is None and live.restorer:
            buttons.append(("History", live.history, self.waiting is None,
                            "This room's last saves on the server: put it back as one of them."))
        if self.only is None:
            buttons.append(("Walk around", self.walk, self.on_walk is not None,
                            "Play this room as it is now, with nothing saved" + (" or sent: only you see it"
                                                                                 if live else ", offline")
                            + ". If a spawn point is picked you start there. Escape comes back here."))
        save_words = "Place it" if live is not None and self.only is not None and live.new else "Save"
        buttons += [(save_words, self.save, not self.place.read_only and self.waiting is None,
                     ("Send it to the server: everyone sees it at once" if live else "Save it") + " (Ctrl+S)."),
                    ("Back", self.leave, True, ("Back to the world" if live else "Back to the room list")
                     + " (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        where = f"{self.place.name}: rooms/{self.room_id}" + (" (changed)" if self.dirty else "") + \
            (" - read-only" if self.place.read_only else "")
        title = f"Room {self.room_id}"
        if live is not None:
            where = f"Live on the server: {self.room_id}" + (" (changed)" if self.dirty else "")
            title = self.name[:1].upper() + self.name[1:] if self.only is not None else f"Editing {self.room_id}"
        self._text(surface, fit_text(self.font, title, 300), (10, y - 2), WHITE, font=self.font)
        self._text(surface, fit_text(self.small, where, right - 320), (310, y + 4), GREY)

    def _draw_view(self, surface):
        self.areas = []
        surface.fill((12, 12, 18), VIEW)
        self._draw_tiles_view(surface)   # (18a: drawn in pieces, from the map as it is in the editor)
        tiles = self._tiles_on()
        if self.show_things or not tiles:
            for obj in self.tiled:
                self._draw_tiled(surface, obj)
            for rects in (True, False):   # (doors, triggers and walls under what stands in the room)
                for i, thing in enumerate(self.model["things"]):
                    if (thing["kind"] in lib.RECT_KINDS) == rects:
                        self._draw_thing(surface, i, thing)
        if tiles:
            self._draw_tiles_over(surface)
        if self.place.read_only:
            self._text(surface, "A built-in world: look only.", (VIEW.x + 8, VIEW.bottom - 26), GREY, font=self.tiny)
        if tiles:
            self.hot.append(Hot(VIEW, None, "The room: paint here with the tool picked under it. Right-click picks "
                                            "up a tile (drag: an area; Shift: every layer). Drag an edge of the room "
                                            "to change its size. The middle button or the wheel moves the view; "
                                            "Ctrl+wheel zooms."))
        else:
            self.hot.append(Hot(VIEW, None, "The room. Click something to pick it; drag it to move it (Shift: freely). "
                                            "Drag the floor or use the right button to move the view; Ctrl+wheel zooms."))

    def _sheet(self, name):
        return self.world.sheet(name)[0] if name else None

    def _blit_look(self, surface, sheet, x, y, facing="down", animation="idle", alpha=None):
        """A look standing with its feet at room (x, y). Returns its screen rect."""
        if sheet is None:
            sx, sy = self._to_screen(x, y)
            rect = pygame.Rect(round(sx - 6 * self.zoom), round(sy - 14 * self.zoom), 12 * self.zoom, 14 * self.zoom)
            pygame.draw.rect(surface, RED, rect, width=2)
            return rect
        frame = sheet.frame(animation if sheet.has(animation) else "idle", facing, self.time)
        image = frame.image
        if self.zoom != 1:
            image = pygame.transform.scale(image, (image.get_width() * self.zoom, image.get_height() * self.zoom))
        if alpha is not None:
            image = image.copy()
            image.set_alpha(alpha)
        sx, sy = self._to_screen(x - frame.origin[0], y - frame.origin[1])
        surface.blit(image, (round(sx), round(sy)))
        return pygame.Rect(round(sx), round(sy), image.get_width(), image.get_height())

    def _screen_rect(self, x, y, w, h):
        sx, sy = self._to_screen(x, y)
        return pygame.Rect(round(sx), round(sy), max(1, round(w * self.zoom)), max(1, round(h * self.zoom)))

    def _draw_thing(self, surface, i, thing):
        kind = thing["kind"]
        sel = ("placed", i)
        picked = self.selected == sel
        x, y = thing["x"], thing["y"]
        if kind in lib.RECT_KINDS:
            rect = self._screen_rect(x, y, thing["w"], thing["h"])
            color = COLORS[kind]
            shade = pygame.Surface(rect.size, pygame.SRCALPHA)
            shade.fill((*color, 60))
            surface.blit(shade, rect)
            missing = self.missing(thing)
            pygame.draw.rect(surface, YELLOW if picked else RED if missing else color, rect, width=2)
            self._text(surface, fit_text(self.tiny, thing.get("name") or kind, max(8, rect.width - 6)),
                       (rect.x + 3, rect.y + 2), WHITE, font=self.tiny)
            if missing:
                self._text(surface, "!", (rect.right - 9, rect.y + 1), RED, font=self.tiny)
            handle = pygame.Rect(rect.right - 8, rect.bottom - 8, 10, 10)
            self.areas.append((rect, sel, False))
            if picked:
                surface.fill(YELLOW, handle)
                self.areas.append((handle.inflate(4, 4), sel, True))
            return
        if kind == "effect":   # (19d) the effect itself, going on, and a box to pick it by
            sx, sy = self._to_screen(x, y)
            effects.draw(surface, thing.get("effect", "sparkles"), sx, sy, self.time, loop=True, scale=self.zoom,
                         seed=sum(map(ord, thing["id"])))
            r = max(6, 4 * self.zoom)
            rect = pygame.Rect(round(sx - r), round(sy - r), 2 * r, 2 * r)
            pygame.draw.rect(surface, YELLOW if picked else COLORS["effect"], rect, width=1)
            self._text(surface, effects.NAMES.get(thing.get("effect"), "?"), (rect.right + 3, rect.y - 2),
                       COLORS["effect"], font=self.tiny)
            self.areas.append((rect, sel, False))
            return
        if kind == "spawn":
            sx, sy = self._to_screen(x, y)
            r = max(5, 3 * self.zoom)
            points = {"down": [(sx - r, sy - r), (sx + r, sy - r), (sx, sy + r)],
                      "up": [(sx - r, sy + r), (sx + r, sy + r), (sx, sy - r)],
                      "left": [(sx + r, sy - r), (sx + r, sy + r), (sx - r, sy)],
                      "right": [(sx - r, sy - r), (sx - r, sy + r), (sx + r, sy)]}[thing.get("facing", "down")]
            pygame.draw.polygon(surface, YELLOW if picked else COLORS["spawn"], points)
            self._text(surface, thing.get("name", ""), (sx + r + 3, sy - 8), COLORS["spawn"], font=self.tiny)
            rect = pygame.Rect(round(sx - r - 3), round(sy - r - 3), 2 * r + 6, 2 * r + 6)
            self.areas.append((rect, sel, False))
            if picked:
                pygame.draw.rect(surface, YELLOW, rect, width=1)
            return
        sprite = thing.get("sprite")
        if kind == "enemy" and not sprite:
            sprite = self._enemy_look(thing)
        if kind == "chest" and not sprite:
            sprite = lib.CHEST_LOOK
        if not sprite:   # (19f.3)
            sprite = {"travel": lib.TRAVEL_LOOK, **lib.GAME_LOOKS}.get(kind)
        if kind in ("person", "shop") and not sprite:
            sprite = "player"
        if kind == "sign" and not sprite:
            rect = self._screen_rect(x - lib.SIGN_BOX[0] / 2, y - lib.SIGN_BOX[1], *lib.SIGN_BOX)
            pygame.draw.rect(surface, (230, 200, 120), rect, width=2)
            self._text(surface, "!", (rect.centerx, rect.centery - 9), (230, 200, 120), center=True)
        else:
            animation = "closed" if kind == "chest" else "idle"
            rect = self._blit_look(surface, self._sheet(sprite), x, y, thing.get("facing", "down"), animation)
        if thing.get("if"):
            self._text(surface, "?", (rect.right - 2, rect.y - 4), WARN, font=self.tiny)
        if self.missing(thing):
            pygame.draw.rect(surface, RED, rect.inflate(2, 2), width=1)
            self._text(surface, "!", (rect.x - 8, rect.y - 4), RED, font=self.tiny)
        if picked:
            pygame.draw.rect(surface, YELLOW, rect.inflate(4, 4), width=2)
        self.areas.append((rect, sel, False))

    def missing(self, thing):
        """What a placed thing uses that isn't in the world (an enemy, a battle, a room, a spawn
        point, an item, a look, a script), in words, or None."""
        kind = thing["kind"]
        if kind == "enemy":
            if "battle" in thing and thing["battle"] not in self.offer.battles:
                return f"the battle '{thing['battle']}' isn't in the world"
            if "enemy" in thing and thing["enemy"] not in self.offer.enemies:
                return f"the enemy '{thing['enemy']}' isn't in the world"
        if kind == "door" and thing.get("room"):
            if thing["room"] not in self.offer.rooms:
                return f"the room '{thing['room']}' isn't in the world"
            if thing.get("spawn") not in self.offer.spawns_of(thing["room"], self.model):
                return f"{thing['room']} has no spawn point '{thing.get('spawn')}'"
        if kind == "chest" and thing.get("item") and thing["item"] not in dict(self.offer.items):
            return f"the item '{thing['item']}' isn't in the world"
        if kind == "shop" and thing.get("shop"):   # (16d)
            if thing.get("server"):
                if thing["shop"] not in (getattr(self.live, "server_shops", None) or {}):
                    return f"the server shop '{thing['shop']}' isn't on the server"
            elif thing["shop"] not in dict(self.offer.shops):
                return f"the shop '{thing['shop']}' isn't in the world"
        if thing.get("sprite") and self._sheet(thing["sprite"]) is None:
            return f"the look '{thing['sprite']}' isn't there"
        if thing.get("script") and thing["script"] not in self.offer.scripts:
            return f"the script '{thing['script']}' isn't in the world"
        return None

    def _enemy_look(self, thing):
        book = self.world.battles()
        enemy_id = thing.get("enemy")
        if thing.get("battle") in book.battles and book.battles[thing["battle"]].enemies:
            enemy_id = book.battles[thing["battle"]].enemies[0]
        enemy = book.enemies.get(enemy_id)
        return enemy.sprite if enemy is not None and enemy.sprite else "player"

    def _draw_tiled(self, surface, obj):
        sel = ("tiled", obj.id)
        if self.only is not None:   # (one thing: the rest is just shown)
            sel = None
        change = self.model["tiled"].get(self._tkey(obj), {})
        hidden = change.get("hidden")
        x, y = change.get("x", obj.x), change.get("y", obj.y)
        moved = SimpleNamespace(x=x, y=y, width=obj.width, height=obj.height)
        left, top, right, bottom = _object_box(moved, point_size=12)
        sprite = change.get("sprite", obj.properties.get("sprite"))
        sheet = self._sheet(sprite) if sprite else None
        if sheet is not None:
            fx = (left + right) / 2 if obj.width > 0 else x
            fy = bottom if obj.height > 0 else y
            rect = self._blit_look(surface, sheet, fx, fy, obj.properties.get("facing", "down")
                                   if obj.properties.get("facing") in lib.FACINGS else "down",
                                   alpha=80 if hidden else None)
        else:
            rect = self._screen_rect(left, top, right - left, bottom - top)
            if obj.cls.lower() in ("wall", "warp", "trigger", "spawn") or "text" in obj.properties \
                    or "dialogue" in obj.properties or obj.layer.split("/")[-1].lower() == "collision":
                pygame.draw.rect(surface, (110, 110, 130) if not hidden else (60, 60, 60), rect, width=1)
            else:
                return   # (decoration-only objects: nothing to pick)
        picked = self.selected == sel
        _padlock(surface, rect.x + 2, rect.y + 2)   # (made in Tiled)
        if hidden:
            pygame.draw.line(surface, RED, rect.topleft, rect.bottomright, 2)
            pygame.draw.line(surface, RED, rect.topright, rect.bottomleft, 2)
        if picked:
            pygame.draw.rect(surface, YELLOW, rect.inflate(4, 4), width=2)
        if sel is not None:
            self.areas.append((rect, sel, False))

    def _draw_bar(self, surface):
        if self._tiles_on():   # (18a: the tools)
            self._draw_tiles_bar(surface)
            return
        if self.only is not None:   # (16c.5: one thing; zoom only)
            self._draw_zoom(surface, BAR.right - 230, BAR.y + 40)
            self._text(surface, "Drag it where it goes, then press " + ("Place it." if self.live.new else "Save."),
                       (BAR.x + 6, BAR.y + 8), GREY)
            return
        x, y = BAR.x + 6, BAR.y + 4
        self._text(surface, "Add:", (x, y + 4), GREY)
        x += self._width("Add:") + 8
        more = [k for k in lib.KINDS if k in MORE_KINDS]   # (19f.3: a second row of kinds)
        for kind in more if self.more_kinds else [k for k in lib.KINDS if k not in MORE_KINDS]:
            label = {"spawn": "Spawn", "decoration": "Decor", "effect": "Effect"}.get(kind, lib.KIND_NAMES[kind])
            width = self._width(label, self.tiny) + 12
            self._button(surface, (x, y, width, 28), label, lambda k=kind: self.add(kind=k),
                         f"Add {_a(lib.KIND_NAMES[kind].lower())} in the middle of the view.", enabled=not self.place.read_only,
                         font=self.tiny)
            x += width + 4

        def turn():
            self.more_kinds = not self.more_kinds
        label = "< Back" if self.more_kinds else "More >"
        self._button(surface, (x, y, self._width(label, self.tiny) + 12, 28), label, turn,
                     "The other things you can add" + ("." if self.more_kinds else ": " + ", ".join(
                         lib.KIND_NAMES[k].lower() + "s" for k in more) + "."), font=self.tiny)
        y = BAR.y + 40
        self._text(surface, "Walk as:", (BAR.x + 6, y + 2), GREY)
        x = BAR.x + 6 + self._width("Walk as:") + 6
        names = dict(self.parties)

        def step(direction):
            keys = [k for k, _l in self.parties]
            self.party = keys[(keys.index(self.party) + direction) % len(keys)]
        self._cycle(surface, pygame.Rect(x, y, 300, 28), self.party, names, step,
                    "Who you are when you Walk around: Default (a new LV 1 character), or one of yours (a copy).")
        self._draw_zoom(surface, BAR.right - 230, y)

    def _draw_zoom(self, surface, x, y):
        self._text(surface, f"Zoom {self.zoom}x", (x, y + 4), GREY, font=self.tiny)
        x += 70
        for text, step in (("-", -1), ("+", 1)):
            self._button(surface, (x, y, 28, 28), text, lambda s=step: self.zoom_by(s), "Zoom out or in (Ctrl+wheel).")
            x += 32
        self._button(surface, (x, y, 40, 28), "Fit", lambda: self._fit(whole=True), "Show the whole room.",
                     font=self.tiny)

    # --- The panel: Thing ---

    def _rows_thing(self):
        sel = self.selected
        if sel is None:
            return [self._header("Nothing picked"),
                    self._note("Click something in the room, or add something with the bar under the room."),
                    self._note("The Room tab lists everything in this room.")]
        if sel[0] == "tiled":
            return self._rows_tiled(sel[1])
        if sel[0] == "room":
            return [self._header("Entering the room"), self._note("What happens when you come in: see the Talk tab.")]
        i = sel[1]
        thing = self.model["things"][i]
        kind = thing["kind"]
        path = ("things", i)
        rows = [self._header(lib.KIND_NAMES[kind], f"placed ({thing['id']})" if self.live is None else "live")]
        if thing.get("by_name"):   # (16c.5: who placed it, on a server)
            when = time.strftime("%d %b %H:%M", time.localtime(thing["at"])) if thing.get("at") else ""
            rows.append(self._note(f"Placed by {thing['by_name']}" + (f" on {when}" if when else "") + "."))
        missing = self.missing(thing)
        if missing:
            rows.append(self._note(f"Missing: {missing}, so it won't work as it should in the game"
                                   + (" (an enemy without one does nothing)." if kind == "enemy" else ".")
                                   + " Pick another below.", RED))
        if kind == "spawn":
            rows.append(self._flag_row("Name", path + ("name",), "Its name: doors and scripts find it by it "
                                       "(letters, digits, _ and -)."))
        else:
            rows.append(self._words_row("Name", path + ("name",), "What the editor calls it.", lib.MAX_NAME))
        rows.append(self._xy_row(path, kind in lib.RECT_KINDS))
        if kind in lib.RECT_KINDS:
            rows.append(self._wh_row(path))
        if kind in ("person", "enemy", "spawn", "shop", "seat"):
            rows.append(self._choice_row("Facing", path + ("facing",), list(FACING_NAMES.items()),
                                         "Which way it faces.", default="down"))
        if kind in lib.HINT_KINDS:   # (19d fix 1)
            rows.append(self._toggle_row("Z when near", path + ("hint",), "A bobbing Z shows over it when you're "
                                         "close. Off hides it, for a secret.", default=True))
        if kind == "person":
            rows.append(self._look_row(path + ("sprite",), "player", "Its look."))
            rows.append(self._toggle_row("Solid", path + ("solid",), "Whether you bump into it.", default=True))
            rows.append(self._note("What it says is on the Talk tab."))
        elif kind == "sign":
            rows.append(self._look_row(path + ("sprite",), None, "A look for the sign (none: it's drawn in the map)."))
            rows.append(self._note("What it says is on the Talk tab."))
        elif kind == "chest":
            items = [(None, "Nothing")] + self.offer.items
            rows.append(self._choice_row("Item", path + ("item",), items, "The item in it (the world's items.json)."))
            if thing.get("item"):
                rows.append(self._number_row(path + ("count",), "count"))
            rows.append(self._number_row(path + ("money",), "money"))
            rows.append(self._look_row(path + ("sprite",), lib.CHEST_LOOK, "Its look: one with \"closed\" and \"open\" "
                                       "animations, or one picture for both."))
            rows.append(self._choice_row("Refills", path + ("refill",),
                                         [(a, "Never" if a is None else f"After {a} min" if a < 60 else f"After {a // 60} h")
                                          for a in AGAIN],
                                         "Once opened, it's empty for that character: for good, or until some "
                                         "minutes have passed."))   # (16c.5)
            rows.append(self._note("Each character can open it once" + (", then again when it refills."
                                                                        if thing.get("refill") else ".")))
        elif kind == "door":
            rows += self._door_rows(path, thing)
        elif kind == "trigger":
            rows.append(self._toggle_row("Once", path + ("once",), "Only the first time each player steps on it.",
                                         default=False))
            rows.append(self._note("What happens is on the Talk tab."))
        elif kind == "enemy":
            rows += self._enemy_rows(path, thing)
        elif kind == "decoration":
            rows.append(self._look_row(path + ("sprite",), None, "Its look."))
            rows.append(self._toggle_row("Solid", path + ("solid",), "Whether you bump into it.", default=False))
            rows.append(self._choice_row("Drawn", path + ("layer",), [(None, "By where it stands"), ("under", "Under the player"),
                                                                      ("over", "Over the player")],
                                         "Whether it's drawn behind or in front of the player."))
        elif kind == "wall":
            rows.append(self._note("You can't walk through it. Drag its corner to make it bigger."))
        elif kind == "effect":   # (19d)
            rows.append(self._choice_row("Effect", path + ("effect",), list(effects.NAMES.items()),
                                         "Which effect: " + " ".join(effects.HELP.values())))
            rows.append(self._choice_row("Drawn", path + ("layer",), [(None, "Over the players"),
                                                                      ("under", "Under the players")],
                                         "Whether it's drawn over or under the players."))
            rows.append(self._note(f"It goes on for as long as you're in the room, for everyone (up to "
                                   f"{lib.MAX_ROOM_EFFECTS} effects a room)."))
        elif kind == "shop":
            rows += self._shop_rows(path, thing)
        elif kind == "travel":
            rows += self._travel_rows(path, thing)
        elif kind in lib.GAME_LOOKS:   # (19f.3)
            rows += self._game_rows(path, thing)
        if kind != "spawn":
            rows.append(self._condition_row(path))
        if self.only is not None:   # (16c.5: one thing: removing is F > Remove, in the world)
            return rows
        rows.append(self._buttons_row([("Copy", self.duplicate, "Make a copy next to it (Ctrl+D).", not self.place.read_only),
                                       ("Remove", self.remove, "Take it out of the room (Delete).", not self.place.read_only)]))
        return rows

    def _xy_row(self, path, rect):
        def draw(surface, x, y):
            self._label(surface, x, y, "Top-left" if rect else "Where", "Where it is in the room, in room pixels "
                        "(drag it in the room, or type).")
            right = self._number(surface, x + LABEL_W - 20, y, path + ("x",), "x", width=60)
            self._number(surface, right + 10, y, path + ("y",), "y", width=60)
        return ROW, draw

    def _wh_row(self, path):
        def draw(surface, x, y):
            self._label(surface, x, y, "Size", "Its width and height (or drag its corner).")
            right = self._number(surface, x + LABEL_W - 20, y, path + ("w",), "w", width=60)
            self._number(surface, right + 10, y, path + ("h",), "h", width=60)
        return ROW, draw

    def _words_row(self, label, path, tip, limit):
        def draw(surface, x, y):
            self._label(surface, x, y, label, tip)
            self._text_box(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), path, tip, limit=limit)
        return ROW, draw

    def _flag_row(self, label, path, tip, kind="flag"):
        def draw(surface, x, y):
            self._label(surface, x, y, label, tip)
            self._text_box(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), path, tip,
                           limit=64, kind=kind)
        return ROW, draw

    def _condition_row(self, path):
        return self._flag_row("Only when", path + ("if",), "A flag: it's only there while the flag is set. Start with ! "
                              "for while it isn't (!gate_open). Empty: always there."
                              + (" !companion:" + self.offer.companions[0][0] + " is until " + self.offer.companions[0][1]
                                 + " comes along." if self.offer.companions else ""), kind="condition")   # (20b)

    def _look_row(self, path, default, tip):
        def draw(surface, x, y):
            self._label(surface, x, y, "Look", tip)
            value = self._get(path)
            shown = value or ({None: "None", "player": "player (the game's)", lib.CHEST_LOOK: "the chest (the game's)"}
                              .get(default, default) if default is not False else "Its own")
            self._text(surface, fit_text(self.small, shown, PANEL.width - LABEL_W - 170), (x + LABEL_W, y + 2),
                       WHITE if value else GREY)
            if self.live is not None and not self.staff and self.live.own_look:
                self._button(surface, (PANEL.right - 236, y, 66, 30), "Mine", lambda: self._set(path, self.live.own_look),
                             "Your character's own look.", font=self.tiny)
            self._button(surface, (PANEL.right - 166, y, 126, 30), "Library...", lambda: self._open_library(path, value),
                         "Pick a look: the world's, the game's or one of yours, with moving previews. "
                         + ("Yours are shared with the server (players may only use their own character's)."
                            if self.live is not None else "Importing a sheet from a PNG is in there too."),
                         enabled=not self.place.read_only)
            self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._set(path, None),
                         "Back to " + ("none." if default is None else "its own look."),
                         enabled=value is not None and not self.place.read_only)
        return ROW, draw

    def _open_library(self, path, current):
        self._stop_typing()

        def picked(name):
            if name:
                self.world.forget_sheet(name)
                self._set(path, name)
        live = self.live
        share = None
        if live is not None:   # (16c.5: the world's files don't change; your own looks are shared instead)
            def share(look):
                return live.share(look.path)
        self.library.open(self.place.world_root, picked, current=current, ask=self.ask, pick_png=self.pick_png,
                          read_only=self.place.read_only or live is not None, share=share)

    def _door_rows(self, path, thing):
        rows = []
        rooms = [(r, r) for r in self.offer.rooms]
        rows.append(self._choice_row("Leads to", path + ("room",), rooms, "The room it takes you to."))
        spawns = [(s, s) for s in self.offer.spawns_of(thing.get("room"), self.model)]
        if thing.get("room") and not spawns:
            rows.append(self._note(f"The room {thing['room']} has no spawn points yet. Add one there.", WARN))
        else:
            rows.append(self._choice_row("Spawn point", path + ("spawn",), spawns, "Where you come out in that room."))
        rows.append(self._choice_row("How", path + ("press",), [(None, "Step on it"), (True, "Face it and press Z")],
                                     "Whether walking onto it takes you, or facing it and pressing Z."))
        rows.append(self._choice_row("Transition", path + ("transition",),   # (19e)
                                     [(None, "The world's for doors")] + [(t, t) for t in self.offer.transitions],
                                     "What the screen does as you go through (Create > Transitions makes your own)."))
        if thing.get("press"):
            rows.append(self._flag_row("Locked until", path + ("locked",), "A flag: the door is locked until it's set "
                                       "(empty: never locked)."))
            if thing.get("locked"):
                rows.append(self._words_row("Locked says", path + ("lock_text",), "What it says while it's locked.",
                                            lib.MAX_TEXT))
        return rows

    def _travel_rows(self, path, thing):
        """(19f.3) A travel door: its look, its lock, and which areas the world's doors list."""
        rows = [self._look_row(path + ("sprite",), lib.TRAVEL_LOOK, "Its look (an animated one can keep moving)."),
                self._flag_row("Locked until", path + ("locked",), "A flag: until it's set, the door doesn't open, "
                               "and nobody without it can come out here either (empty: never locked).")]
        if thing.get("locked"):
            rows.append(self._words_row("Locked says", path + ("lock_text",), "What it says while it's locked.", lib.MAX_TEXT))
        area = self.model["room"].get("area", self.map_area)
        rows.append(self._note(f"Z lists every area that has a travel door. Its own area is {area}." if area else
                               "Z lists every area that has a travel door. This room is in no area yet (Room tab > Area), "
                               "so the door goes by the room's name.", GREY if area else WARN))
        if self.live is None:
            rows.append(self._travel_switch())
        return rows

    def _game_rows(self, path, thing):
        """(19f.3) A game's sign, a seat, or a hiding spot."""
        kind = thing["kind"]
        rows = [self._look_row(path + ("sprite",), lib.GAME_LOOKS[kind], "Its look.")]
        if kind == "seat":
            return rows + [self._note("Press Z to sit on it, any time. Musical chairs uses all the seats in the sign's room "
                                      "(it takes one away each round).")]
        if kind == "spot":
            return rows + [self._note("In hide and seek, press Z to get in and out of it. A seeker presses Z on it to look "
                                      "inside. The rest of the time it's just there.")]
        rows.insert(0, self._choice_row("Game", path + ("game",), list(lib.GAME_NAMES.items()), "Which game starts here."))
        rows.append(self._flag_row("Winning sets", path + ("flag",), "A flag the winner gets, for stories "
                                   f"(empty: won_{thing['game']})."))
        things = self.model["things"]
        if thing["game"] == "chairs":
            seats = sum(t["kind"] == "seat" for t in things)
            rows.append(self._note(f"It uses the seats in this room: {seats} so far. With 5 players, 4 are used in the first "
                                   "round." if seats else "It needs seats in this room: add some with the bar (More > Seat).",
                                   GREY if seats else WARN))
        elif thing["game"] == "hide":
            area = clean_area(self.model["room"].get("area", self.map_area))
            rows.append(self._note(f"It's played in the whole area: {area}." if area else "It's played in this room only, as it "
                                   "has no area (Room tab > Area)."))
            rows.append(self._note("Players hide behind things, in hiding spots, or as an object (a pot, a bush, or one of this "
                                   "world's decorations)."))
        else:
            rows.append(self._note("Everyone dodges the same bullets, faster and faster. The last one left wins."))
            fits = [p for p in self.offer.own_patterns]
            if fits:
                rows.append(self._note("Attacks of this world's to mix in (ones that don't aim at the SOUL):"))
            for name in fits[:12]:
                def draw(surface, x, y, its_name=name):
                    picks = thing.get("patterns") or []

                    def turn():
                        new = [p for p in picks if p != its_name] if its_name in picks else (picks + [its_name])[:lib.MAX_PICKS]
                        self._set(path + ("patterns",), new or None)
                    self._button(surface, (x + 20, y, 300, 28), its_name, turn, "In or out.", active=its_name in picks,
                                 enabled=not self.place.read_only)
                rows.append((30, draw))
        return rows

    def _travel_switch(self):
        names = {"all": "Every area", "visited": "Only visited (others \"???\")"}
        tip = "Which areas travel doors name, for the whole world. Saved straight away."

        def step(_direction):
            info = self.world.info
            mode = "visited" if info.travel == "all" else "all"
            try:
                set_travel(self.place.world_root, mode)
            except (OSError, ValueError) as err:
                self._flash(f"Couldn't change it: {err}", RED)
                return
            info.travel = mode
            self._flash("Saved for the whole world.", OK)

        def draw(surface, x, y):
            self._label(surface, x, y, "List shows", tip)
            self._cycle(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), self.world.info.travel, names,
                        step, tip, enabled=not self.place.read_only)
        return ROW, draw

    def _enemy_rows(self, path, thing):
        rows = []
        mode = "battle" if "battle" in thing else "enemy"

        def set_mode(_direction):
            if mode == "enemy" and self.offer.battles:
                thing.pop("enemy", None)
                thing["battle"] = self.offer.battles[0]
            elif mode == "battle" and self.offer.enemies:
                thing.pop("battle", None)
                thing["enemy"] = self.offer.enemies[0]
            self._changed()

        def draw_mode(surface, x, y):
            self._label(surface, x, y, "Starts", "One enemy (a battle with just it), or one of the world's battles.")
            self._cycle(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), mode,
                        {"enemy": "One enemy", "battle": "A battle"}, set_mode, "What talking to it starts.")
        rows.append((ROW, draw_mode))
        if mode == "battle":
            rows.append(self._choice_row("Battle", path + ("battle",), [(b, b) for b in self.offer.battles],
                                         "Which battle (the world's battles/)."))
        else:
            rows.append(self._choice_row("Enemy", path + ("enemy",), [(e, e) for e in self.offer.enemies],
                                         "Which enemy (the world's enemies/)."))
        rows.append(self._look_row(path + ("sprite",), False, "Its look in the room (none: the enemy's own)."))
        rows.append(self._choice_row("Comes back", path + ("again",),
                                     [(a, "Never" if a is None else f"After {a} min" if a < 60 else f"After {a // 60} h")
                                      for a in AGAIN],
                                     "After you win or spare it, it's gone for you: for good, or until some minutes "
                                     "have passed."))
        return rows

    def _shop_rows(self, path, thing):
        """(16d) A shopkeeper: their look, which shop, and what they say first."""
        rows = [self._look_row(path + ("sprite",), "player", "The shopkeeper's look in the room (the shop screen "
                                                             "shows the shop's own)."),
                self._toggle_row("Solid", path + ("solid",), "Whether you bump into them.", default=True)]
        server_shops = (getattr(self.live, "server_shops", None) or {}) if self.live is not None else {}
        options: Any = [((shop_id, False), f"{name}") for shop_id, name in self.offer.shops]
        options += [((shop_id, True), f"{shop['name']} (the server's)") for shop_id, shop in
                    sorted(server_shops.items(), key=lambda kv: kv[1]["name"].lower())]
        value: Any = (thing.get("shop"), bool(thing.get("server")))
        names: Any = dict(options)
        if thing.get("shop") and value not in names:
            names[value] = f"{thing['shop']} (missing)"

        def step(direction):
            keys = [k for k, _n in options]
            if not keys:
                return
            index = keys.index(value) if value in keys else -1
            shop_id, server = keys[(index + direction) % len(keys)]
            thing["shop"] = shop_id
            if server:
                thing["server"] = True
            else:
                thing.pop("server", None)
            self._changed()

        def draw(surface, x, y):
            tip = "Which shop Z opens: one of the world's (Create > Shops)" + (
                ", or one of the server's own." if self.live is not None else ".")
            self._label(surface, x, y, "Shop", tip)
            self._cycle(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), value, names, step, tip,
                        enabled=bool(options) and not self.place.read_only)
        rows.append((ROW, draw))
        if self.live is not None and self.staff and getattr(self.live, "edit_shop", None) is not None:
            def edited(shop_id):
                if shop_id:
                    thing["shop"], thing["server"] = shop_id, True
                    self._changed()
            rows.append(self._buttons_row([
                ("New server shop", lambda: self.live.edit_shop(None, edited),
                 "Make a shop kept on the server (the world's files don't change).", True),
                ("Edit this shop", lambda: self.live.edit_shop(thing["shop"], edited),
                 "Change the server's shop this shopkeeper opens (the world's shops are changed in Create > Shops).",
                 bool(thing.get("server") and thing.get("shop") in server_shops))]))
        rows.append(self._words_row("Says first", path + ("intro",), "A page they say before the shop opens (empty: "
                                    "the shop opens at once).", lib.MAX_TEXT))
        if not options:
            rows.append(self._note("This world has no shops yet: make one in Create > Shops"
                                   + (", or a server shop with New server shop." if self.live is not None else "."), WARN))
        else:
            rows.append(self._note("Talking to them opens the shop. What it sells, buys and says is set in "
                                   + ("Create > Shops (or Edit this shop, for a server's)." if self.live is not None
                                      else "Create > Shops.")))
        return rows

    def _rows_tiled(self, object_id):
        obj = self._tiled(object_id)
        key = self._tkey(obj)
        change = self.model["tiled"].get(key, {})
        rows = [self._header(f"Made in Tiled: {obj.name or obj.cls or 'object'}", f"object {obj.id}"),
                self._note("It's in the room's Tiled map, so it can't be removed here: you can hide it, move it, "
                           "or change its look and words.")]

        def draw_hidden(surface, x, y):
            self._label(surface, x, y, "Hidden", "Hidden things aren't in the game (the map file isn't changed).")
            hidden = bool(change.get("hidden"))
            self._button(surface, (x + LABEL_W, y, 64, 30), "On" if hidden else "Off", self.remove,
                         "Hide it, or show it again (Delete).", active=hidden, enabled=not self.place.read_only)
        rows.append((ROW, draw_hidden))
        if "x" in change:

            def put_back():
                self._place(("tiled", object_id), obj.x, obj.y)
                self._changed()
            rows.append(self._buttons_row([("Put it back", put_back, "Back where Tiled put it.", not self.place.read_only)]))
        if "sprite" in obj.properties:
            rows.append(self._look_row(("tiled", key, "sprite"), obj.properties["sprite"],
                                       "Another look for it (x: back to its own)."))
        if "text" in obj.properties or "dialogue" in obj.properties:
            def draw_words(surface, x, y):
                own = "talk" not in change
                self._label(surface, x, y, "Words", "What it says: its own (from Tiled), or new words made here.")
                self._cycle(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30),
                            "own" if own else "new", {"own": "Its own (from Tiled)", "new": "New words (Talk tab)"},
                            lambda d: self._tiled_words(obj, own), "Whether it says its own words or new ones.",
                            enabled=not self.place.read_only)
            rows.append((ROW, draw_words))
        return rows

    def _tiled_words(self, obj, own):
        key = self._tkey(obj)
        change = self.model["tiled"].setdefault(key, {})
        if own:
            text = obj.properties.get("text") if isinstance(obj.properties.get("text"), str) else "* ..."
            change["talk"] = {"talk": {"pages": [{"text": text[:lib.MAX_TEXT]}]}}
            self._changed()
            self._switch(1)
        else:
            change.pop("talk", None)
            if not change:
                self.model["tiled"].pop(key)
            self._changed()

    # --- The panel: Talk ---

    def _talk_base(self):
        """(the dict path that holds "talk" or "script", what it's called), or None."""
        sel = self.selected
        if sel is None:
            return None
        if sel[0] == "room":
            return ("room", "enter"), "Entering the room"
        if sel[0] == "tiled":
            obj = self._tiled(sel[1])
            if "talk" in self.model["tiled"].get(self._tkey(obj), {}):
                return ("tiled", self._tkey(obj), "talk"), obj.name or "It"
            return None
        thing = self.model["things"][sel[1]]
        if thing["kind"] in lib.TALKERS:
            return ("things", sel[1]), thing.get("name") or lib.KIND_NAMES[thing["kind"]]
        return None

    def _rows_talk(self):
        found = self._talk_base()
        if found is None:
            sel = self.selected
            words = "Pick a person, sign or trigger to change what it says." if sel is None or sel[0] != "tiled" else \
                "To change what it says, pick New words on the Thing tab."
            thing = self.thing
            if thing is not None and thing["kind"] == "chest":
                words = "A chest says what you got (or that it's empty) by itself."
            elif thing is not None and thing["kind"] == "enemy":
                words = "Talking to an enemy starts its battle."
            elif thing is not None and thing["kind"] == "door":
                words = "A door you press Z on says its locked line (Thing tab) while it's locked."
            elif thing is not None and thing["kind"] == "shop":
                words = "A shopkeeper says their Says first page (Thing tab), then opens the shop; the shop's own " \
                        "words are set with the shop."
            if self.only is not None:
                return [self._header("Talk"), self._note(words if thing is not None and thing["kind"] == "shop"
                                                         else "A decoration doesn't say anything.")]
            return [self._header("Talk"), self._note(words),
                    self._buttons_row([("What happens when you come in", self._pick_enter,
                                        "Edit what happens when a player enters this room.", True)])]
        base, title = found
        holder = self._get(base) or {}
        rows = [self._header(f"{title} says" if base[0] != "room" else title)]
        mode = "script" if "script" in holder else "pages"

        def set_mode(_direction):
            target = self._get(base)
            if mode == "pages":
                if not self.offer.scripts:
                    self._flash("This world has no scripts of its own to use.", RED)
                    return
                target.pop("talk", None)
                target["script"] = self.offer.scripts[0]
            else:
                target.pop("script", None)
                target["talk"] = {"pages": [{"text": "* ..."}]}
            self._changed()

        def draw_mode(surface, x, y):
            self._label(surface, x, y, "Made of", "Pages made here, or one of the world's own scripts (dialogue/).")
            self._cycle(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), mode,
                        {"pages": "Pages made here", "script": "One of the world's scripts"}, set_mode,
                        "Pages are easiest; a script can do anything a world's scripts can.",
                        enabled=not self.place.read_only)
        if self.staff:   # (16c.5: players' things only say words)
            rows.append((ROW, draw_mode))
        if mode == "script":
            rows.append(self._choice_row("Script", base + ("script",), [(s, s) for s in self.offer.scripts],
                                         "Which of the world's scripts it runs."))
            return rows
        if self.staff:   # (20a)
            rows.append(self._toggle_row("Whole party", base + ("talk", "party"), "On: everyone in the party who's in the room "
                                         "takes part. They read along and have a say in the choices, and what the story "
                                         "remembers counts for all of them (items and money go to the leader).", default=False))
        pages = self._get(base + ("talk", "pages")) or []
        for n in range(len(pages)):
            rows += self.page_rows(base + ("talk", "pages"), n, len(pages))
        rows.append(self._buttons_row([("Add a page", lambda: self._add_page(base), f"Another page ({lib.MAX_PAGES} at most).",
                                        len(pages) < lib.MAX_PAGES and not self.place.read_only)]))
        return rows

    def _pick_enter(self):
        if "enter" not in self.model["room"] and not self.place.read_only:
            self.model["room"]["enter"] = {"talk": {"pages": [{"text": "* ..."}]}}
            self._changed()
        self.selected = ("room",)
        self._switch(1)

    def _add_page(self, base):
        self._add(base + ("talk", "pages"), {"text": "* ..."}, lib.MAX_PAGES)

    def page_rows(self, pages_path, n, count):
        path = pages_path + (n,)
        page = self._get(path)
        rows = []

        def head(surface, x, y):
            self._text(surface, f"Page {n + 1}", (x, y + 4), YELLOW)
            bx = PANEL.right - 150
            for its_text, action, tip, enabled in (("Up", lambda: self.move_page(pages_path, n, -1), "Move it up.", n > 0),
                                                   ("Down", lambda: self.move_page(pages_path, n, 1), "Move it down.", n + 1 < count),
                                                   ("x", lambda: self._remove(pages_path, n), "Remove this page.", count > 1)):
                width = self._width(its_text) + 14
                self._button(surface, (bx, y, width, 28), its_text, action, tip,
                             enabled=enabled and not self.place.read_only)
                bx += width + 4
        rows.append((ROW, head))

        def text(surface, x, y):
            self._text_box(surface, pygame.Rect(x, y, PANEL.width - 16, 30), path + ("text",),
                           "What's said. Start with * as in Deltarune; Shift+Enter starts a new line.", limit=lib.MAX_TEXT)
        rows.append((ROW, text))
        faces = [(None, self.NO_FACE)] + [(f, f) for f in self.offer.faces]
        voices = [(None, self.NO_VOICE), ("", "Silent")] + [(v, v) for v in self.offer.voices]

        def face_voice(surface, x, y):
            half = (PANEL.width - 24) // 2
            self._choice(surface, pygame.Rect(x, y, half, 30), path + ("face",), faces, "The portrait shown (faces/).")
            self._choice(surface, pygame.Rect(x + half + 8, y, half, 30), path + ("voice",), voices,
                         "The voice its letters make (voices/).")
        rows.append((ROW, face_voice))
        if self.offer.companions and self.staff or page.get("companion"):   # (20b)
            rows.append(self._choice_row("Said by", path + ("companion",), [(None, "The one talked to")] + self.offer.companions,
                                         "A companion can say it, with their own face and voice. When they aren't there, the "
                                         "page is passed over (what happens after it still does)."))
        choices = page.get("choices") or []
        targets = [(None, "Ends")] + [(k, f"Page {k + 1}") for k in range(count)]
        for c in range(len(choices)):
            def choice(surface, x, y, char=c):
                self._text(surface, ">", (x + 4, y + 2), GREY)
                self._text_box(surface, pygame.Rect(x + 20, y, PANEL.width - 220, 30), path + ("choices", char, "text"),
                               "A choice the player can pick.", limit=lib.MAX_CHOICE_TEXT)
                self._choice(surface, pygame.Rect(PANEL.right - 190, y, 150, 30), path + ("choices", char, "go"), targets,
                             "Where picking it goes: another page, or the talk ends.")
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(path + ("choices",), char),
                             "Remove this choice.", enabled=not self.place.read_only)
            rows.append((ROW, choice))
        doing = page.get("effects") or []
        for e in range(len(doing)):
            rows.append(self.effect_row(path + ("effects",), e))
        add = []
        if len(choices) < lib.MAX_CHOICES:
            add.append(("Add a choice", lambda: self._add(path + ("choices",), {"text": "Yes" if not choices else "No"},
                                                          lib.MAX_CHOICES),
                        "A choice for the player (up to 4). Each can go to a page or end the talk.",
                        not self.place.read_only))
        if len(doing) < lib.MAX_EFFECTS and self.staff:
            add.append(("Add an effect", lambda: self._add(path + ("effects",), {"do": "set", "flag": "flag"}, lib.MAX_EFFECTS),
                        "Something that happens after the page is read, in turn: a flag, an item, money, healing, "
                        "a battle, going to a room, or a cutscene: someone walking, the camera, a fade, a "
                        f"flash, a shake, a transition, sparkles, a wait (up to {lib.MAX_EFFECTS}).",   # (19e)
                        not self.place.read_only))
        if add:
            rows.append(self._buttons_row(add))
        if not choices and n + 1 < count:
            rows.append(self._note("Then it goes on to the next page."))
        return rows

    def move_page(self, pages_path, n, step):
        pages = self._get(pages_path)
        other = n + step
        if not (0 <= other < len(pages)):
            return
        pages[n], pages[other] = pages[other], pages[n]
        for page in pages:   # (choices keep going to the same pages)
            for choice in page.get("choices") or []:
                if choice.get("go") == n:
                    choice["go"] = other
                elif choice.get("go") == other:
                    choice["go"] = n
        self._changed()

    def effect_row(self, effects_path, e):
        path = effects_path + (e,)
        effect = self._get(path)
        do = effect["do"]

        def set_kind(direction):
            kinds = [k for k in self.TALK_EFFECTS if self.offer.companions or k not in ("recruit", "dismiss") or k == do]
            new = kinds[(kinds.index(do) + direction) % len(kinds)]
            fresh = {"do": new}
            if new in ("set", "clear"):
                fresh["flag"] = effect.get("flag", "flag")
            elif new in ("give", "take"):
                fresh.update(item=self.offer.items[0][0] if self.offer.items else "item", count=1)
            elif new == "money":
                fresh["amount"] = 10
            elif new == "battle":
                if self.offer.battles:
                    fresh["battle"] = self.offer.battles[0]
                elif self.offer.enemies:
                    fresh["enemy"] = self.offer.enemies[0]
                else:
                    fresh["battle"] = "battle"
            elif new == "warp":
                room = self.offer.rooms[0] if self.offer.rooms else self.room_id
                spawns = self.offer.spawns_of(room, self.model)
                fresh.update(room=room, spawn=spawns[0] if spawns else "start")
            elif new in ("move", "camera"):   # (19e) a spot near where the thing stands
                fresh.update(x=round(self.model["things"][self.selected[1]]["x"]) if self.selected and
                             self.selected[0] == "placed" else 100,
                             y=round(self.model["things"][self.selected[1]]["y"]) if self.selected and
                             self.selected[0] == "placed" else 100)
                if new == "move":
                    fresh["who"] = "player"
            elif new == "fade":
                fresh["color"] = "black"
            elif new == "flash":
                fresh["color"] = "white"
            elif new == "shake":
                fresh["strength"] = 6
            elif new == "transition":
                fresh["name"] = self.offer.transitions[0] if self.offer.transitions else "fade"
            elif new == "effect":
                fresh.update(effect="sparkles", on="player")
            elif new == "wait":
                fresh["seconds"] = 1.0
            elif new in ("recruit", "dismiss"):   # (20b)
                fresh["who"] = effect["who"] if do in ("recruit", "dismiss") else self.offer.companions[0][0]
            elif new == "party":   # (20a) on both sides of where the thing stands
                thing = self.model["things"][self.selected[1]] if self.selected and self.selected[0] == "placed" else {}
                x, y = round(thing.get("x", 100)), round(thing.get("y", 100))
                fresh.update(x=max(0, x - 30), y=y + 20, x2=x + 30, y2=y + 20)
            self._set(path, fresh)

        def draw(surface, x, y):
            self._cycle(surface, pygame.Rect(x, y, 190, 30), do, EFFECT_NAMES, set_kind, "What happens after the page.",
                        enabled=not self.place.read_only)
            ax = x + 196
            width = PANEL.right - 40 - ax
            if do in ("set", "clear"):
                self._text_box(surface, pygame.Rect(ax, y, width, 30), path + ("flag",), "The flag's name.", limit=64,
                               kind="flag")
            elif do in ("give", "take"):
                self._choice(surface, pygame.Rect(ax, y, width - 110, 30), path + ("item",), self.offer.items,
                             "Which item.")
                self._number(surface, PANEL.right - 150, y, path + ("count",), "count", width=40)
            elif do == "money":
                self._number(surface, ax, y, path + ("amount",), "amount", width=80)
            elif do == "battle":
                options = [(("battle", b), f"Battle {b}") for b in self.offer.battles] + \
                    [(("enemy", n), f"Enemy {n}") for n in self.offer.enemies]
                current = ("battle", effect["battle"]) if "battle" in effect else ("enemy", effect.get("enemy"))

                def step(direction):
                    keys = [k for k, _n in options]
                    if not keys:
                        return
                    new = keys[(keys.index(current) + direction) % len(keys)] if current in keys else keys[0]
                    self._set(path, {"do": "battle", new[0]: new[1]})
                self._cycle(surface, pygame.Rect(ax, y, width, 30), current, dict(options), step,
                            "Which battle (or one enemy).", enabled=bool(options))
            elif do == "warp":
                half = width // 2 - 2
                self._choice(surface, pygame.Rect(ax, y, half, 30), path + ("room",), [(r, r) for r in self.offer.rooms],
                             "The room.")
                spawns = [(s, s) for s in self.offer.spawns_of(effect.get("room"), self.model)]
                self._choice(surface, pygame.Rect(ax + half + 4, y, half, 30), path + ("spawn",), spawns,
                             "Where you come out.")
            elif do in ("recruit", "dismiss"):   # (20b)
                self._choice(surface, pygame.Rect(ax, y, width, 30), path + ("who",), self.offer.companions,
                             "The companion who comes along with the player, or leaves (companions/).")
            elif do in ("move", "camera", "fade", "flash", "shake", "transition", "effect", "wait", "party"):   # (19e, 20a)
                self._draw_cutscene_effect(surface, ax, y, width, path, effect)
            else:
                self._text(surface, "all HP", (ax, y + 2), GREY)
            self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(effects_path, e),
                         "Remove this effect.", enabled=not self.place.read_only)
        two_lines = do in ("move", "party") or (do == "camera" and not effect.get("back") and "follow" not in effect)   # (19e)
        return ROW * 2 if two_lines else ROW, draw

    def _people(self):
        """(19e) Who a page's move, camera or effect can be for: you, then the room's characters."""
        names = [t.get("name") or t["id"] for t in self.model["things"]
                 if t["kind"] in ("person", "shop", "enemy", "decoration")]
        names += [o.name for o in self.tiled if o.name and "sprite" in o.properties]
        return [("player", "You")] + [(n, n) for n in dict.fromkeys(names)] \
            + [(cid, name) for cid, name in self.offer.companions if cid not in names]   # (20b)

    def _spot_fields(self, surface, ax, y, path, word, which=""):
        """(19e) A spot in the room, x and y, on its own line under an effect. which: "2" for a second one."""
        self._text(surface, word, (ax - 40, y + 4), GREY)
        self._number(surface, ax, y, path + ("x" + which,), "x", width=56)
        self._number(surface, ax + 116, y, path + ("y" + which,), "y", width=56)

    def _draw_cutscene_effect(self, surface, ax, y, width, path, effect):
        """(19e) The fields of a page's cutscene action, after its kind."""
        do = effect["do"]
        if do == "move":   # (two lines: who, then the spot)
            self._choice(surface, pygame.Rect(ax, y, width, 30), path + ("who",), self._people(),
                         "Who walks there (at walking speed; the page waits for them).", default="player")
            self._spot_fields(surface, ax, y + ROW, path, "To")
        elif do == "camera":
            mode = "back" if effect.get("back") else "follow" if "follow" in effect else "spot"

            def step(direction):
                modes = ["spot", "follow", "back"]
                new = modes[(modes.index(mode) + direction) % len(modes)]
                fresh: dict = {"do": "camera"}
                if new == "spot":
                    fresh.update(x=100, y=100)
                elif new == "follow":
                    fresh["follow"] = (self._people()[1:] or [("player", "")])[0][0]
                else:
                    fresh["back"] = True
                self._set(path, fresh)
            self._cycle(surface, pygame.Rect(ax, y, 120, 30), mode, {"spot": "A spot", "follow": "Follow",
                                                                     "back": "Back to you"}, step,
                        "Where the camera goes: a spot, following someone, or back to you (the page waits for it). "
                        "It comes back to you by itself when the talk ends.", enabled=not self.place.read_only)
            if mode == "spot":
                self._spot_fields(surface, ax, y + ROW, path, "At")
            elif mode == "follow":
                self._choice(surface, pygame.Rect(ax + 124, y, width - 124, 30), path + ("follow",), self._people()[1:],
                             "Who it follows.")
        elif do == "fade":
            options = [("back", "Back from it")] + [(c, f"To {n.lower()}") for c, n in COLOR_NAMES.items()]
            current = "back" if effect.get("back") else effect.get("color", "black")

            def step(direction):
                keys = [k for k, _n in options]
                new = keys[(keys.index(current) + direction) % len(keys)] if current in keys else keys[0]
                self._set(path, {"do": "fade", "back": True} if new == "back" else {"do": "fade", "color": new})
            self._cycle(surface, pygame.Rect(ax, y, width, 30), current, dict(options), step,
                        "The screen fades to a colour and stays so (pages can still be read over it), until a "
                        "fade back; it fades back by itself when the talk ends.", enabled=not self.place.read_only)
        elif do == "flash":
            self._choice(surface, pygame.Rect(ax, y, width, 30), path + ("color",), list(COLOR_NAMES.items()),
                         "The flash's colour (flashes never come quicker than half a second apart).", default="white")
        elif do == "shake":
            self._number(surface, ax, y, path + ("strength",), "strength", width=60)
        elif do == "transition":
            self._choice(surface, pygame.Rect(ax, y, width, 30), path + ("name",),
                         [(t, t) for t in self.offer.transitions], "A transition played where you are: the next "
                         "page or action comes while the screen is covered.")
        elif do == "effect":
            half = width // 2 - 2
            self._choice(surface, pygame.Rect(ax, y, half, 30), path + ("effect",), list(effects.NAMES.items()),
                         "Which effect.", default="sparkles")
            self._choice(surface, pygame.Rect(ax + half + 4, y, half, 30), path + ("on",), self._people(),
                         "Who it plays on.", default="player")
        elif do == "wait":
            self._number(surface, ax, y, path + ("seconds",), "seconds", width=60)
        elif do == "party":   # (20a) where the leader's two companions in it go
            self._spot_fields(surface, ax + 44, y, path, "2nd")
            self._spot_fields(surface, ax + 44, y + ROW, path, "3rd", which="2")

    # --- The panel: Room ---

    def _rows_room(self):
        rows = [self._header("The room", f"{self.room.cols}x{self.room.rows} tiles")]
        if self.history_saves is not None:   # (16c.5: History, on a server)
            rows += self._history_rows()
        music = [(None, "The map's own"), ("", "Silence")] + [(t, t) for t in self.offer.tracks]
        rows.append(self._choice_row("Music", ("room", "music"), music, "What plays in this room."))
        rows.append(self._words_row("Area", ("room", "area"), "The part of the world this room belongs to (Field, Castle "
                                    "Town). Rooms with the same area are one place for travel doors and games.", MAX_AREA))
        counts = {}
        for room, area in self.world.atlas().areas.items():   # (19f.3: as saved)
            if area and room != self.room_id:
                counts[area] = counts.get(area, 0) + 1
        if self.map_area and "area" not in self.model["room"]:
            rows.append(self._note(f"The map says it's in {self.map_area}."))
        if counts:
            rows.append(self._note("Areas so far: " + ", ".join(f"{a} ({n} room{'s' if n != 1 else ''})" for a, n in
                                                                sorted(counts.items(), key=lambda p: p[0].lower())) + "."))
        options = [(None, f"The map's own ({SIDES[self.map_side]})"), ("", "Neither")] if self.map_side else [(None, "Neither")]
        rows.append(self._choice_row("World", ("room", "world"), options + list(SIDES.items()),   # (19g.1)
                                     "Light World or Dark World: walking in from the other one puts people in that outfit, if "
                                     "their look has one. (Vessels can: the vessel maker. So can any look with a form of that name.)"))
        rows.append(self._header("Battles here", "the server's rules still come first"))   # (19f.3)
        for kind, tip in (("enemies", "Enemies and random battles. Off: the room's enemies aren't there."),
                          ("friendly", "Whether players can challenge each other in this room."),
                          ("serious", "Fights with something at stake. Off by itself where friendly battles are off."),   # (20.5a)
                          ("story", "Battles a story or a script starts here.")):
            on = kind not in with_battles(self.map_off, {k: v for k, v in (self.model["room"].get("battles") or {}).items() if k != kind})
            rows.append(self._toggle_row(BATTLE_NAMES[kind], ("room", "battles", kind), tip, default=on))
        rows.append(self._toggle_row("Attacks", ("room", "attack"), "On: players can attack each other here without asking, and "   # (20.5c)
                                     "lost HP stays lost. They're told as they come in. The server's rules can turn it off.", default=self.map_attack))
        off = with_battles(self.map_off, self.model["room"].get("battles") or {})
        if self.model["room"].get("attack", self.map_attack) and "serious" in off:
            rows.append(self._note("Nobody can attack here while Serious is off."))
        has_enter = "enter" in self.model["room"]

        def no_enter():
            self.model["room"].pop("enter", None)
            self._changed()

        def draw_enter(surface, x, y):
            self._label(surface, x, y, "Coming in", "What happens when a player enters the room.")
            text = "Edit it" if has_enter else "Add something"
            width = self._width(text) + 18
            self._button(surface, (x + LABEL_W, y, width, 30), text, self._pick_enter,
                         "Pages (or a script) that run when you come in; edited on the Talk tab.",
                         enabled=has_enter or not self.place.read_only)
            if has_enter:
                self._button(surface, (x + LABEL_W + width + 8, y, self._width("Remove") + 18, 30), "Remove",
                             no_enter,
                             "Nothing happens when you come in.", enabled=not self.place.read_only)
        rows.append((ROW, draw_enter))
        rows.append(self._header("In this room", f"{len(self.model['things'])} placed"))
        for i, thing in enumerate(self.model["things"]):
            def draw(surface, x, y, n=i, its_thing=thing):
                label = f"{lib.KIND_NAMES[its_thing['kind']]}: {its_thing.get('name') or its_thing['id']}"
                self._button(surface, (x, y, PANEL.width - 16, 30), label, lambda: self._pick(("placed", n)),
                             "Pick it.", active=self.selected == ("placed", n))
            rows.append((32, draw))
        listed = [o for o in self.tiled if o.cls.lower() in ("spawn", "warp", "trigger") or "sprite" in o.properties
                  or "text" in o.properties or "dialogue" in o.properties]
        if listed:
            rows.append(self._header("Made in Tiled"))
        for obj in listed:
            def draw(surface, x, y, its_obj=obj):
                hidden = self.model["tiled"].get(self._tkey(its_obj), {}).get("hidden")
                label = f"{its_obj.cls or 'object'}: {its_obj.name or its_obj.id}" + (" (hidden)" if hidden else "")
                self._button(surface, (x, y, PANEL.width - 16, 30), label, lambda: self._pick(("tiled", its_obj.id)),
                             "Pick it (it's in the Tiled map).", active=self.selected == ("tiled", its_obj.id))
            rows.append((32, draw))
        return rows

    def _history_rows(self):
        rows = [self._header("Saved versions", "newest first")]
        if not self.history_saves:
            return rows + [self._note("No saves yet.")]
        rows.append(self._note("Pick one to put the room back as it was then, for everyone. It's noted in the "
                               "admin log; anyone left standing in something is moved out of it."))
        for save in self.history_saves:
            when = time.strftime("%d %b %H:%M", time.localtime(save["at"]))
            label = f"{when}  {save.get('by_name', '?')}: {save.get('what', '')}"

            def draw(surface, x, y, its_save=save, its_label=label, its_when=when):
                self._button(surface, (x, y, PANEL.width - 16, 30), fit_text(self.tiny, its_label, PANEL.width - 40),
                             lambda: self._ask_restore(its_save, its_when), "Put the room back as it was after this.",
                             font=self.tiny, enabled=self.waiting is None)
            rows.append((32, draw))
        rows.append(self._buttons_row([("Hide the list", lambda: setattr(self, "history_saves", None), "", True)]))
        return rows

    def _ask_restore(self, save, when):
        def go():
            self.live.restore(save["at"])
            self.waiting = (None,)
            self.restoring = True
            self._flash("Putting the room back...", GREY)
        changes = " The changes here that aren't saved are dropped." if self.dirty else ""
        self.ask(f"Put {self.room_id} back as it was on {when} ({save.get('by_name', '?')}: {save.get('what', '')}), "
                 f"for everyone?{changes}", [("Put it back", go), ("Cancel", None)])

    def show_tiles(self):
        """The Tiles tab, with the whole room in view."""
        self._switch(self.TABS.index("Tiles"))
        self._fit(whole=True)

    def pick(self, sel):
        """Pick something in the room, as a click on it does."""
        self._pick(sel)

    def _pick(self, sel):
        self.selected = sel
        x, y = self._position(sel)
        sx, sy = self._to_screen(x, y)
        if not VIEW.inflate(-40, -40).collidepoint(sx, sy):
            self.view_x = x * self.zoom - VIEW.width // 2
            self.view_y = y * self.zoom - VIEW.height // 2
            self._clamp_view()
        self._switch(0)
