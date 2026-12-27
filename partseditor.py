"""(19g.2) Making vessel parts: Create > Vessel parts > Edit. It's the vessel maker's screen (vesselmaker.py)
with a pack's own parts in its tabs, on somebody who wears the one you picked.

    editor = PartsEditor(font, small)
    editor.open(pack, ask=ask, on_exit=..., pick_png=..., show_folder=...)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt); editor.drop(path)

A part is drawn standing: from the front, the left and the back, in the sprite maker over the body (Draw), or
in any art program on a sheet the game saves (Save a sheet, Read a sheet: vesseldraw.py). The game puts it
in every other pose; Draw this pose does one by hand. Everything is saved as you go (vesselpacks.py).
"""
import copy
import re
from pathlib import Path
from typing import Any

import pygame

import vesseldraw
import vesselpacks
import vessels
import vesselset
from editorkit import DARK, OK, RED, WARN, held_ctrl
from partsmenu import sheet_name
from pixeleditor import Frame, PixelEditor, Track
from pixellib import Canvas
from ui import GREY, fit_text
from vesselmaker import BODY, CATEGORY, HEAD, SIDES, STAGE, TAB_HELP, TABS, TOP, VIEW, VesselMaker
from vesselset import COLOUR_NAMES, SetError

NOUNS = {"race": "race", "hair": "hair", "top": "top", "bottom": "bottom", "tail": "tail", "extra": "extra"}
WHERE = (("head", "On the head"), ("face", "On the face"), ("over", "Over everything"), ("neck", "Round the neck"),
         ("body", "On the body"), ("back", "On the back"))
FACE_WORDS = {"face": "Its face", "ears": "Ears, horns..."}
NOTE = "The first colours can be picked in the maker, with their shades. Any other stays as you draw it."
FIRST = "Saved as you go. "


class PartsEditor(VesselMaker):
    TABS = TABS
    TAB_HELP = {**TAB_HELP, "Body": "The body everything of this set goes on: standing, and two steps.",
                "Race": "Heads: a face over the bald head, and ears or horns over the hair."}
    NOUN = "pack"
    pack: Any
    ask: Any
    on_exit: Any
    pick_png: Any
    show_folder: Any
    scroll: dict
    picked: dict
    face: str
    mannequin: Any
    outfit: int
    turn: int
    pose: str
    slot: dict
    drag: Any
    bars: Any
    bar_rects: list
    time: float
    worn_cache: dict

    def __init__(self, font, small):
        super().__init__(font, small)
        self.painter = PixelEditor(font, small)

    # --- Opening and closing ---

    # noinspection PyMethodOverriding
    def open(self, pack, ask, on_exit, pick_png=None, show_folder=None):
        self.pack = pack
        self.ask, self.on_exit, self.pick_png, self.show_folder = ask, on_exit, pick_png, show_folder
        self.TABS = (("Body",) if pack.kind == "set" else ()) + TABS
        self.tab = 0 if pack.kind == "set" else next((i for i, t in enumerate(TABS) if self._some(t)), 1)
        self.scroll = {t: 0 for t in self.TABS}
        self.picked = {t: (self._some(t) or [{"id": None}])[0]["id"] for t in self.TABS}
        self.face = "ears"                # which drawing of a race: "face" or "ears"
        self.model: Any = {"name": pack.name, "by": pack.credit, "vessel": None, "part": None}
        self.mannequin = None             # who wears it (None: the plain one)
        self.typing = self.shown = None
        self.outfit, self.turn, self.pose = 0, 0, "walk"
        self.slot, self.drag, self.bars, self.bar_rects = {}, None, (0, 0, 0), []
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.pictures, self.bodies, self.worn_cache = {}, {}, {}
        self.visible = True
        self._dress()

    @property
    def dirty(self):
        return False                      # (saved as you go)

    def leave(self):
        self._stop_typing()
        self._exit()

    def keep_draft(self):
        """The window is closing: a drawing in the sprite maker is kept."""
        if self.visible and self.painter.visible and self.painter.dirty:
            self.painter.done()

    def _exit(self):
        self.close()
        self.on_exit(self.pack.id)

    # --- What's picked ---

    @property
    def tab_name(self) -> str:
        return self.TABS[self.tab]

    def _category(self, tab=None):
        tab = tab or self.tab_name
        return {"Body": "body", "Race": "race"}.get(tab) or CATEGORY[tab]

    def _some(self, tab):
        """The pack's own parts on a tab."""
        category = self._category(tab)
        return ([self.pack.find("body", "body")] if self.pack.body else []) if category == "body" else \
            self.pack.races if category == "race" else self.pack.of(category)

    @property
    def part(self) -> Any:
        """The picked part's dict, or None."""
        if self.tab_name == "Body":
            return self.pack.find("body", "body") or {"id": "body", "name": "Body", "colors": [None] * 4}
        return self.pack.find(self._category(), self.picked[self.tab_name])

    @property
    def key(self):
        """Which drawing is worked on: a category, "body", or a race's "face" or "ears"."""
        category = self._category()
        return self.face if category == "race" else category

    def _colours4(self, part: Any = None, key=None):
        """The colours a part is drawn in, all four."""
        key, part = key or self.key, part or self.part
        own = list((part[key] if key in ("face", "ears") else part["colors"]) or [None] * 4)
        if key in ("face", "ears"):
            own = [part["tone"].get(n) or c for n, c in zip(COLOUR_NAMES[key], own)]
        out = []
        for i, colour in enumerate(own):
            colour = colour or vesselpacks.DRAWN_IN[key][i]
            spare = [c for c in ("#5aa0d8", "#6fae5a", "#e8a0b0", "#b8a8c8") if c not in out and c not in own]
            out.append(colour if colour not in out else spare[0])
        return out

    def _dress(self):
        """Somebody wearing the picked part."""
        self.pictures, self.worn_cache = {}, {}
        some = [p["id"] for p in self._some(self.tab_name)]
        if self.picked[self.tab_name] not in some:
            self.picked[self.tab_name] = some[0] if some else None
        self.model.update(name=self.pack.name, by=self.pack.credit, part=self.part)
        try:
            parts = vesselpacks.beside(self.pack)
        except SetError as err:
            self._flash(str(err), RED)
            parts = vesselset.starter()
        self.parts = parts
        self.others = [] if self.pack.kind == "set" or self.pack.count else vesselpacks.whole_sets()   # (bodies it could be for)
        raw: Any = copy.deepcopy(self.mannequin) if self.mannequin and self.mannequin["set"] == parts.id else \
            {"set": parts.id, "race": parts.start["race"], "outfits": [{**parts.start, "colors": {}}]}
        outfit: Any
        outfit, category, part = raw["outfits"][0], self._category(), self.part
        if part is not None and category == "race":
            raw["race"] = f"{self.pack.id}/{part['id']}"
            outfit["colors"] = {**outfit.get("colors", {}), **part["tone"]}
            outfit["hair"], outfit["tail"] = None, part["tail"]
        elif part is not None and category != "body":
            worn = f"{self.pack.id}/{part['id']}"
            if category == "extra":
                outfit["extras"] = [worn]
            else:
                outfit[category], outfit["extras"] = worn, []
            made = parts.parts[category].get(worn)
            if made is not None:
                outfit["colors"] = {**outfit.get("colors", {}), **made.start}
        elif category == "body":
            outfit.update(hair=None, tail=None, extras=[])
            outfit["colors"] = {**outfit.get("colors", {}), **parts.body.start}
        self.model["vessel"] = vessels.clean(raw, parts)
        if category == "body":
            self.model["vessel"]["outfits"][0].update(top=None, bottom=None)
        self._sync()

    def _sync(self):
        """The colour bars show the picked colour."""
        colour = self._colour()
        if self.drag is None and colour and self._hex(self.bars) != colour:
            import colorsys
            self.bars = colorsys.rgb_to_hsv(*(v / 255 for v in vesselset.rgb(colour)))

    def _pick(self, part_id):
        self._stop_typing()
        self.picked[self.tab_name] = part_id
        self._dress()

    def _switch(self, index):
        self._stop_typing()
        self.tab, self.shown = index, None
        self._dress()

    # --- Changing it: everything is saved at once ---

    def _changed(self, commit=True, merge=None):
        """A box, a choice or a colour changed."""
        pack, part = self.pack, self.part
        pack.name = " ".join(str(self.model.get("name") or "").split())[:vesselpacks.MAX_NAME] or pack.name
        if not pack.theirs:
            pack.credit = " ".join(str(self.model.get("by") or "").split())[:vesselpacks.MAX_CREDIT]
        if part is not None and self.tab_name != "Body":
            part["name"] = " ".join(str(part.get("name") or "").split())[:vesselpacks.MAX_NAME] or part["id"]
        self._keep()
        self._dress()

    def _keep(self):
        try:
            vesselpacks.save(self.pack)
        except OSError as err:
            self._flash(f"Couldn't save: {err}", RED)

    def _do(self, work, *args):
        """Something with files: (what it gives, True), or (None, False) with why not on screen."""
        try:
            return work(*args), True
        except (OSError, vesselpacks.PackError) as err:
            self._flash(str(err), RED)
            return None, False

    def new_part(self):
        category = self._category()
        name = f"My {NOUNS[category]}" + (f" {len(self._some(self.tab_name)) + 1}" if self._some(self.tab_name) else "")
        made, good = self._do(vesselpacks.add_part, self.pack, category, name)
        if good:
            self._pick(made["id"])
            self.draw_standing()

    def copy_part(self):
        made, good = self._do(vesselpacks.copy_part, self.pack, self._category(), self.part["id"])
        if good:
            self._pick(made["id"])
            self._flash(f"Copied: this is {made['name']}.", OK)

    def delete_part(self):
        part, category = self.part, self._category()

        def go():
            if self._do(vesselpacks.remove_part, self.pack, category, part["id"])[1]:
                some = self._some(self.tab_name)
                self._pick(some[0]["id"] if some else None)
                self._flash(f"Deleted {part['name']}.", OK)
        self.ask(f"Delete {part['name']}? Looks made with it stay as they are. This can't be undone.", [("Delete", go), ("Cancel", None)])

    def from_game(self, category, part_id):
        """One of the game's own parts, as a start: its standing pictures (the poses follow by themselves)."""
        starter = vesselset.starter()
        race = category == "race"
        source = starter.race(part_id) if race else starter.parts[category][part_id]
        name = source["name"] if race else source.name
        layer = {"neck": "neck", "extra_face": "face", "extra_head": "head"}.get(getattr(source, "layer", ""), "over")
        made, good = self._do(lambda: vesselpacks.add_part(self.pack, category, f"My {name.lower()}", layer))
        if not good:
            return
        if race:
            made.update(kind=source["kind"], tail=source["tail"], tone=dict(vessels.tones(starter, part_id)[0]))
        elif source.how == "skirt":
            made["skirt"] = True
        for key in (("face", "ears") if race else (category,)):
            part = starter.race_parts.get((part_id, key)) if race else source
            if part is None:
                continue
            frames = {}
            for row in [starter.row("idle", f) for f in vesseldraw.FACINGS]:
                frames[row, 0] = self._canvas(starter, part, row, 0)
            if self.pack.kind == "set" and key in vesseldraw.WALKS:
                for row in [starter.row("walk", f) for f in vesseldraw.FACINGS]:
                    frames.update({(row, col): self._canvas(starter, part, row, col) for col in (0, 2)})
            wanted = [vesselset.START_COLOURS.get(n) for n in part.colours]
            if race:
                wanted = [made["tone"].get(n) for n in part.colours]
                frames = self._reordered(frames, part.colours, COLOUR_NAMES[key])
                wanted = [made["tone"].get(n) for n in COLOUR_NAMES[key]]
            self._do(lambda: vesselpacks.put_frames(self.pack, key, made["id"], frames, (wanted + [None] * 4)[:4]))
        self._pick(made["id"])
        self._flash(f"A copy of the game's {name.lower()}, to change. Draw opens it.", OK)

    def body_from_game(self):
        """A whole set's body, starting as the game's: standing and walking."""
        starter = vesselset.starter()
        frames: Any = {(row, 0): self._canvas(starter, starter.body, row, 0) for row in range(3)}
        for facing in vesseldraw.FACINGS:
            row = starter.row("walk", facing)
            frames.update({(row, col): self._canvas(starter, starter.body, row, col) for col in (0, 2)})
        if self._do(lambda: vesselpacks.put_frames(self.pack, "body", "body", frames, None))[1]:
            self._dress()
            self._flash("The game's body, to change. Draw opens it.", OK)

    @staticmethod
    def _canvas(parts, part, row, col):
        """A frame of a part as a Canvas, in the sheets' own colours."""
        out = Canvas(*vesselpacks.FRAME)
        for (x, y), colour in parts.spots(part, row, col).items():
            out.set(x, y, (*colour, 255))
        return out

    @staticmethod
    def _reordered(frames, names, wanted):
        """Frames whose colours are `names`, painted so that they mean the same in the order of `wanted`."""
        def change(colour):
            about = vesselset.meaning_of(*colour)
            if len(about) == 3:
                return colour
            return vesseldraw.paint(wanted.index(names[min(about[0], len(names) - 1)]), about[1])
        return vesseldraw.repaint(frames, change)

    # --- Drawing ---

    @staticmethod
    def _rows_of(pose):
        """The rows of the sheets with this pose: [(row, facing, frames)]."""
        return [(i, r.facing, r.frames) for i, r in enumerate(vesselset.starter().rows) if r.pose == pose]

    def draw_standing(self):
        """The sprite maker on its standing pictures (and the steps, when the body is the pack's own)."""
        steps = [("idle", 0)] + ([("walk", 0), ("walk", 2)] if self._walks() else [])
        starter = vesselset.starter()
        self._paint_on(f"{self.part['name']}: standing" + (" and walking" if len(steps) > 1 else ""),
                       {f: [(starter.row(pose, f), col) for pose, col in steps] for f in vesseldraw.FACINGS})

    def draw_pose(self):
        """...on the pose that's on the stage, starting from what the game made of it."""
        if self.pose == "idle" or self.pose == "walk" and self._walks():
            self.draw_standing()
            return
        words = self.pose.replace("_", " ")
        self._paint_on(f"{self.part['name']}: {words}", {f: [(row, col) for col in range(n)] for row, f, n in self._rows_of(self.pose)})

    def _walks(self):
        """Is it drawn in steps? (Only what's on a body of its own.)"""
        return self.pack.kind == "set" and self.key in vesseldraw.WALKS

    def _made(self) -> Any:
        """The picked drawing as a Part, or None."""
        category, part = self._category(), self.part
        if category == "body":
            return self.parts.body
        if category == "race":
            return self.parts.race_parts.get((f"{self.pack.id}/{part['id']}", self.face))
        return self.parts.parts[category].get(f"{self.pack.id}/{part['id']}")

    def _set_row(self, row):
        """A row of the sheets as this set numbers it, or None when it hasn't got that pose."""
        return next((i for i, r in enumerate(self.parts.rows) if r.sheet == row), None)

    def _paint_on(self, title, spots):
        self._stop_typing()
        colours, part, key = self._colours4(), self.part, self.key
        drawn = vesselpacks.frames_of(self.pack, key, part["id"])
        made, before, tracks = self._made(), [], []
        names = dict(zip(vesseldraw.FACINGS, vesseldraw.SIDES))
        for facing, some in spots.items():
            frames = []
            for row, col in some:
                raw = drawn.get((row, col))
                if raw is None and row > 2 and made is not None and self._set_row(row) is not None:       # (0 to 2: standing)
                    raw = self._canvas(self.parts, made, self._set_row(row), col)
                raw = raw or Canvas(*vesselpacks.FRAME)
                before.append(raw)
                frames.append(Frame.of(vesseldraw.in_colour(raw, colours), (row, col)))
            tracks.append(Track(facing, names[facing], frames))
        turn = {"right": "left"}.get(self._facing, self._facing)
        self.worn_cache = {}

        def done(editor):
            changed = {f.ref: f.canvas for t in editor.tracks for f in t.frames if f.changed}
            if changed:
                drawn.update(vesseldraw.from_colour(changed, colours, before))
                try:
                    vesselpacks.put_frames(self.pack, key, part["id"], drawn, colours)
                except OSError as err:
                    return f"Couldn't save: {err}"
            self._dress()
            return None

        def beneath(track, index):
            return self._bare(*spots[track][index])

        def worn(track, index, canvas):
            return self._worn(spots[track][index], vesseldraw.from_colour({0: canvas}, colours, before)[0], colours)
        error = self.painter.open(title, tracks, on_done=done, ask=self.ask, current=turn if turn in spots else None,
                                  fps=5, palette=vesseldraw.palette(colours), kind="part", can_add=False, can_delete=False,
                                  note=NOTE, pick_png=self.pick_png, under=beneath, worn=worn)
        if error:
            self._flash(error, RED)
            return
        self.painter.set_colour(tuple(vesselset.rgb(colours[0])) + (255,))

    @property
    def _facing(self):
        return ("down", "left", "up", "right")[self.turn]

    def _bare(self, row, col):
        """What a drawing goes over: the body, dressed when it's an extra."""
        key = ("bare", row, col)
        if key not in self.worn_cache:
            parts, mine = self.parts, self._set_row(row)
            if self.key == "body" or mine is None:        # (nothing yet: the game's body shows how big)
                parts, mine = vesselset.starter(), row
                outfit: dict = {"extras": [], "colors": {"skin": "#8a90a8"}}
                race = parts.start["race"]
            else:
                race = self.vessel["race"]
                outfit = dict(self.wearing)
                if self._category() == "extra":
                    outfit["extras"] = []
                else:
                    outfit = {**outfit, "hair": None, "top": None, "bottom": None, "tail": None, "extras": []}
                if self._category() == "race":
                    race = parts.start["race"]
            self.worn_cache[key] = parts.frame(race, outfit, mine, col)
        return self.worn_cache[key]

    def _worn(self, spot, canvas, colours):
        """Somebody with the drawing on as it is now."""
        key = ("worn", spot)
        data = bytes(canvas.data)
        if self.worn_cache.get(key, (None,))[0] != data:
            row, col = self._set_row(spot[0]), spot[1]
            made = self._made()
            if row is None or made is None and self._category() != "race":
                return None
            if made is None:                             # (a race's face or ears, not drawn before)
                made = vesselset.Part(self.face, "", "none.png", list(COLOUR_NAMES[self.face]), self.face, self.pack.folder, "head", {}, self.pack)
            part = copy.copy(made)
            part.start = {**dict(zip(part.colours, colours)), **made.start}
            part.drawn = {(row, col): {(i % canvas.w, i // canvas.w): tuple(data[i * 4:i * 4 + 3])
                                       for i in range(canvas.w * canvas.h) if data[i * 4 + 3]} or {(-1, 0): (1, 1, 0)}}
            part.pixels = {(row, col): {}} if canvas.is_empty() else {}
            parts = copy.copy(self.parts)
            parts.parts, parts.race_parts = {c: dict(v) for c, v in parts.parts.items()}, dict(parts.race_parts)
            if self._category() == "body":
                parts.body = part
            elif self._category() == "race":
                parts.race_parts[self.vessel["race"], self.face] = part
            else:
                parts.parts[self._category()][part.id] = part
            self.worn_cache[key] = data, parts.frame(self.vessel["race"], self.wearing, row, col)
        return self.worn_cache[key][1]

    def automatic(self):
        """The pose on the stage, as the game makes it again."""
        rows = {row for row, _f, _n in self._rows_of(self.pose)}
        frames = {k: c for k, c in vesselpacks.frames_of(self.pack, self.key, self.part["id"]).items() if k[0] not in rows}
        if self._do(lambda: vesselpacks.put_frames(self.pack, self.key, self.part["id"], frames))[1]:
            self._dress()
            self._flash("Back to how the game makes it." if self.pack.kind != "set" else "That pose is gone.", OK)

    def _by_hand(self):
        """Is the pose on the stage drawn?"""
        made = self._made() if self.part is not None else None
        return made is not None and any(self._set_row(row) is not None and self.parts.by_hand(made, self._set_row(row), col)
                                        for row, _f, n in self._rows_of(self.pose) for col in range(n))

    def recolour(self, to_change):
        """Its colours can be picked in the maker, or stay as they are."""
        colours, key, part = self._colours4(), self.key, self.part
        frames = vesselpacks.frames_of(self.pack, key, part["id"])
        plain = vesseldraw.as_drawn(frames, colours)
        made, now = (vesseldraw.changeable(plain) if to_change else (plain, [None] * 4))
        if self._do(lambda: vesselpacks.put_frames(self.pack, key, part["id"], made, now))[1]:
            if key in ("face", "ears"):
                part["tone"].update({n: c for n, c in zip(COLOUR_NAMES[key], now) if c and n in part["tone"]})
                self._keep()
            self._dress()
            count = sum(c is not None for c in now)
            self._flash(f"{count} colour{'s' * (count != 1)} can be picked in the maker now." if to_change else
                        "It stays in these colours now, whoever wears it.", OK)

    # --- Its colours ---

    def _slots(self):
        part, made = self.part, self._made() if self.part is not None else None
        if part is None:
            return []
        if self.tab_name == "Race":
            shown = self.parts.colours_of(self.vessel["race"], self.wearing)
            return [(n, vesselset.COLOUR_WORDS.get(n, n)) for n in vesselset.FACE_COLOURS if n in shown or n == "skin"]
        words = ("Its colour", "Second colour", "Third colour", "Fourth colour")
        return [(n, w) for n, w in zip(made.colours, words) if n in made.start] if made is not None else []

    def _write_colour(self, colour):
        """The picked colour, in the pack (saved by _keep)."""
        name, part = self._slot(), self.part
        if name is None or part is None:
            return
        self.wearing["colors"][name] = colour
        if self.tab_name == "Race":
            if name in part["tone"]:
                if name == "skin" and part["tone"]["fur"] == part["tone"]["skin"]:
                    part["tone"]["fur"] = self.wearing["colors"]["fur"] = colour
                part["tone"][name] = colour
            for key in ("face", "ears"):
                if part[key]:
                    part[key] = [colour if n == name and c else c for n, c in zip(COLOUR_NAMES[key], part[key])]
            return
        made = self._made()
        index = made.colours.index(name)
        some: Any = self.pack.body if self.tab_name == "Body" else part["colors"]
        some[index] = colour

    def set_colour(self, colour, merge=None):
        self._write_colour(colour)
        self._keep()
        self._dress()

    def _drag_to(self, pos):
        bar = self.bar_rects[self.drag]
        bars: list = list(self.bars)
        bars[self.drag] = min(1.0, max(0.0, (pos[0] - bar.x) / bar.width))
        self.bars = tuple(bars)
        self._write_colour(self._hex(self.bars))
        self.pictures = {}

    # --- Sheets for art programs ---

    def save_sheet(self):
        """A picture to draw on, with what's picked in each tab already on it."""
        kind = self.pack.kind
        drawings, colours, tags = {}, {}, []
        for tab in self.TABS:
            category = self._category(tab)
            part: Any = self.pack.find(category, self.picked[tab] if tab != "Body" else "body")
            for slot in (("face", "ears") if category == "race" else (category,)) if part else ():
                frames = vesselpacks.frames_of(self.pack, slot, part["id"])
                if frames:
                    drawings[slot], colours[slot] = frames, self._colours4(part, slot)
                    tags.append(part)
        folder = vesselpacks.EXPORTS
        stem = re.sub(r"[^A-Za-z0-9 _-]+", "", self.pack.name).strip() or "Vessel parts"
        name, n = f"{stem} sheet", 2
        while (folder / f"{name}.png").exists():
            name, n = f"{stem} sheet {n}", n + 1
        body = self.parts if self.pack.kind == "set" and self.pack.body else None
        try:
            folder.mkdir(parents=True, exist_ok=True)
            pygame.image.save(vesseldraw.guide(kind, drawings, colours, body), str(folder / f"{name}.png"))
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't save it: {err}", RED)
            return
        for part in tags:
            if "colors" not in part or part["id"] != "body":
                part["sheet"] = name
        self._keep()
        if self.show_folder is not None:
            self.show_folder(folder)
        self._flash(f"Saved {name}.png (in UserData/exports). Draw on it, save it as a .png, then Read a sheet.", OK)

    def pick_sheet(self):
        if self.pick_png is None:
            self._flash("Drag the sheet's .png onto this window.", GREY)
            return
        path = self.pick_png()
        if path is not None:
            self.read_sheet(path)

    def read_sheet(self, path):
        """The parts drawn on a sheet, into this pack: new ones, or the ones it was saved with."""
        path = Path(path)
        try:
            image = pygame.image.load(str(path))
            kind, found = vesseldraw.read_guide(image, self.parts if self.pack.kind == "set" and self.pack.body else None)
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't open that picture ({err}).", RED)
            return
        except ValueError:
            self._flash("That isn't one of the game's sheets. Save a sheet makes one: draw on it, and keep its size.", RED)
            return
        if kind == "set" and self.pack.kind != "set" and "body" in found:
            self._flash("That sheet has a body of its own: it goes in a whole set (New makes one).", RED)
            return
        if not found:
            self._flash("There's nothing drawn on that sheet yet.", WARN)
            return
        stem = path.stem[:80]
        nice = (sheet_name(path) or self.pack.name)[:28]
        slots = [s for s in ("body", "face", "ears", "hair", "top", "bottom", "tail", "extra", "extra2") if s in found]
        kinds = {("race" if s in ("face", "ears") else s) for s in slots}
        made, done = 0, {}
        for slot in slots:
            category = {"face": "race", "ears": "race", "extra2": "extra"}.get(slot, slot)
            key = slot if slot in ("face", "ears") else category
            tag = f"{stem} (2)" if slot == "extra2" else stem
            part: Any = {"id": "body"} if category == "body" else next(
                (p for p in (self.pack.races if category == "race" else self.pack.of(category)) if p.get("sheet") == tag), None)
            if part is None:
                name = nice if len(kinds) == 1 else NOUNS[category].capitalize()
                same = sum(re.fullmatch(re.escape(name) + r"( \d+)?", p["name"]) is not None for p in self._some(
                    next(t for t in self.TABS if self._category(t) == category)))
                name += f" {same + 1}" if same else ""
                part, good = self._do(vesselpacks.add_part, self.pack, category, name)
                if not good:
                    return
                part["sheet"] = tag
            spots = {vesseldraw.spot_of(f, s) for c, f, s, _r in vesseldraw.cells(kind) if c == slot}
            kept = {k: c for k, c in vesselpacks.frames_of(self.pack, key, part["id"]).items() if k not in spots}
            if kept:                       # (poses drawn by hand: in the colours they have now)
                kept = vesseldraw.as_drawn(kept, self._colours4(self.pack.find(category, part["id"]), key))
            frames, colours = vesseldraw.changeable({**kept, **found[slot]}, vesseldraw.FACE_ORDER if key == "face" else (0, 1, 2, 3))
            if not self._do(lambda: vesselpacks.put_frames(self.pack, key, part["id"], frames, colours))[1]:
                return
            if category == "race":
                part["tone"].update({n: c for n, c in zip(COLOUR_NAMES[key], colours) if c and n in part["tone"]})
                self.face = key
            made += 1
            done.setdefault(category, part["id"])
        self._keep()
        for i, tab in enumerate(self.TABS):               # (they're picked, and it stays on this tab if it can)
            if self._category(tab) in done:
                self.picked[tab] = done[self._category(tab)]
        if self._category() not in done:
            self.tab = next(i for i, t in enumerate(self.TABS) if self._category(t) in done)
        self._dress()
        words = "1 drawing" if made == 1 else f"{made} drawings"
        self._flash(f"Read {words} from {path.name}. Their colours can be picked in the maker; Keep as drawn stops that.", OK)

    def drop(self, path):
        if self.painter.visible:
            self.painter.drop(path)
        elif str(path).lower().endswith(".png"):
            self.read_sheet(path)
        else:
            self._flash("Drop a sheet here, a .png the game saved and you drew on.", GREY)

    # --- Each frame, input ---

    def update(self, dt, keys):
        if not self.visible:
            return
        if self.painter.visible:
            self.painter.update(dt, keys)
            return
        self.time += dt
        self._hover(dt)

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.painter.visible:
            self.painter.handle_event(evt)
            return
        if evt.type == pygame.KEYDOWN and self.typing is None:
            if evt.key == pygame.K_ESCAPE:
                self.leave()
            elif evt.key in (pygame.K_LEFT, pygame.K_RIGHT) and not held_ctrl():
                self._turn(1 if evt.key == pygame.K_LEFT else -1)
            return
        if evt.type == pygame.MOUSEBUTTONUP and evt.button == 1 and self.drag is not None:
            self.drag = None
            self._keep()
            self._dress()
            return
        super().handle_event(evt)

    def someone_else(self):
        if len(self.parts.races) > 1 or any(len(v) > 1 for v in self.parts.parts.values()):
            self.mannequin = vessels.random_vessel(parts=vesselset.starter() if self.parts.id == "starter" else self.parts)
            self._dress()

    # --- The panel ---

    def _rows_body(self):
        rows = [self._header("The body")]
        if not self.pack.body:
            rows.append(self._note("Everything in a whole set goes on its own body. Draw one, or start from the game's. A sheet for "
                                   "a whole set has room for the body, standing and in two steps."))
            rows.append(self._buttons_row([("Draw", self.draw_standing, "Draw it here, from nothing.", True),
                                           ("Start from the game's", self.body_from_game, "The game's body, standing and walking, to change.", True)]))
            return rows
        return rows + self._rows_drawing() + self._rows_colours()

    def _own_tiles(self, category):
        """The pack's own parts, and New."""
        choices = []
        for part in self._some(self.tab_name):
            def picture(its_part=part):
                return self._tile(category, f"{self.pack.id}/{its_part['id']}", its_part)
            choices.append((part["id"], part["name"], picture, part["id"] == self.picked[self.tab_name],
                            lambda p=part["id"]: self._pick(p), f"{part['name']}: click to work on it."))
        choices.append((None, "New", None, False, self.new_part, f"A new {NOUNS[category]}, from nothing."))
        return self._tiles(choices)

    def _tile(self, category: Any, part_id, part):
        """A part on somebody, small."""
        if ("tile", part_id) in self.worn_cache:
            return self.worn_cache["tile", part_id]
        trial = {"set": self.parts.id, "race": self.parts.start["race"], "outfits": [{**self.parts.start, "colors": {}}]}
        outfit: Any = trial["outfits"][0]
        if category == "race":
            trial["race"], outfit["hair"], outfit["tail"], outfit["colors"] = part_id, None, part.get("tail"), dict(part.get("tone", {}))
        else:
            outfit["colors"] = dict(self.parts.parts[category][part_id].start) if part_id in self.parts.parts[category] else {}
            if category == "extra":
                outfit["extras"] = [part_id]
            else:
                outfit[category] = part_id
        head = category in ("race", "hair") or category == "extra" and part.get("layer") not in ("body", "back")
        trial = vessels.clean(trial, self.parts)
        made = self.worn_cache["tile", part_id] = self._picture("idle", "left" if category == "tail" else "down", 3 if head else 2,
                                                                trial["outfits"][0], HEAD if head else BODY, (category, part_id), trial["race"])
        return made

    def _rows_game(self, category: Any):
        """The game's own parts, to start from."""
        starter, choices = vesselset.starter(), []
        for one in starter.races if category == "race" else starter.of(category):
            part_id, name = (one["id"], one["name"]) if category == "race" else (one.id, one.name)
            if category == "race" and part_id == "human":
                continue                                  # (it has no drawing of its own)

            def picture(its_part_id=part_id):
                spot = ("game", category, its_part_id)
                if spot not in self.bodies:
                    race = its_part_id if category == "race" else "human"
                    outfit: Any = {**starter.start, "colors": dict(vessels.tones(starter, race)[0])}
                    if category == "race":
                        outfit["hair"] = None
                    elif category == "extra":
                        outfit["extras"] = [its_part_id]
                    else:
                        outfit[category] = its_part_id
                    outfit = vessels.clean({"race": race, "outfits": [outfit]}, starter)["outfits"][0]
                    head = category in ("race", "hair", "extra")
                    box, zoom = (HEAD, 3) if head else (BODY, 2)
                    image = starter.frame(race, outfit, starter.row("idle", "left" if category == "tail" else "down")).subsurface(box)
                    self.bodies[spot] = pygame.transform.scale(image, (box.width * zoom, box.height * zoom))
                return self.bodies[spot]
            choices.append((part_id, name, picture, False, lambda p=part_id: self.from_game(category, p),
                            f"A copy of the game's {name.lower()} in this pack, to change."))
        return [self._header("Start from the game's")] + self._tiles(choices)

    def _rows_drawing(self):
        """Draw, this pose, and what its colours do."""
        hand, posed = self._by_hand(), not (self.pose == "idle" or self.pose == "walk" and self._walks())
        made: Any = self._made()
        drawn = bool(made) and bool(self.parts.spots(made, self.parts.row("idle"), 0) or self.parts.spots(made, self.parts.row("idle", "left"), 0)
                                    or self.parts.spots(made, self.parts.row("idle", "up"), 0))
        rows = [self._buttons_row([
            ("Draw", self.draw_standing, "Draw it from the front, the left and the back"
             + (", standing and in two steps." if self._walks() else ". The game puts it in every other pose."), True),
            ("Draw this pose", self.draw_pose, "Draw the pose on the left by hand, starting from how it is now.", drawn and posed),
            ("Automatic" if self.pack.kind != "set" else "Without it", self.automatic,
             "Throw away what's drawn of this pose" + (": the game makes it again." if self.pack.kind != "set" else "."), hand and posed)])]
        if drawn:
            gone = [words for f, words in zip(vesseldraw.FACINGS, ("the front", "the left", "the back"))
                    if not self.parts.by_hand(made, self.parts.row("idle", f), 0)]
            if gone:
                rows.append(self._note(f"Nothing's drawn from {' or '.join(gone)} yet." + (" That's fine for glasses, say." if self._category() == "extra" else "")))
            free = bool(made.start)
            rows.append(self._buttons_row([
                ("Keep as drawn", lambda: self.recolour(False), "Its colours can't be picked in the maker any more.", free),
                ("Find its colours", lambda: self.recolour(True), "The game finds up to four colours in it, with their shades, that "
                 "can be picked in the maker.", True)]))
        return rows

    def _rows_made(self, category):
        part = self.part
        rows = self._own_tiles(category)
        if part is not None:
            rows += [self._header(part["name"]), self._text_row("Name", ("part", "name"), "What it's called in the maker.", preview=None)]
            if category == "extra":
                rows.append(self._choice_row("Goes", ("part", "layer"), WHERE, "Where it goes, and what it moves with."))
            if category == "bottom":
                rows.append(self._choice_row("Moves", ("part", "skirt"), ((False, "With the legs"), (True, "Like a skirt")),
                                             "Trousers go with each leg. A skirt hangs from the waist, and bends over the legs when sitting.", False))
            if category == "race":
                tails = [(None, "None")] + [(p.id, p.name) for p in self.parts.of("tail")]
                rows.append(self._choice_row("Kind", ("part", "kind"), (("monster", "Monster"), ("human", "Human")),
                                             "What a character with it starts as."))
                rows.append(self._tail_row(tails))
                rows.append(self._buttons_row([(words, lambda k=k: self._pick_face(k), tip, True) for k, words, tip in (
                    ("ears", "Ears, horns...", "Work on what's over the hair: ears, horns, antlers, a crest."),
                    ("face", "Its face", "Work on what's under the hair: a snout, a beak, markings. The eyes are the body's."))], active=self.face))
            rows += self._rows_drawing()
            rows.append(self._buttons_row([("Copy", self.copy_part, "The same part once more, to change.", True),
                                           ("Delete", self.delete_part, "Take it out of the pack.", True)]))
            rows += self._rows_colours()
        return rows + self._rows_game(category)

    def _buttons_row(self, buttons, active=None):
        """active (a race's drawing): which of two is lit."""
        if active is None:
            return super()._buttons_row(buttons)

        def draw(surface, x, y):
            for (text, action, tip, enabled), key in zip(buttons, ("ears", "face")):
                width = self._width(text) + 18
                self._button(surface, (x, y, width, 30), text, action, tip, enabled=enabled, active=key == active)
                x += width + 8
        return self.ROW, draw

    def _pick_face(self, key):
        self.face = key
        self._dress()

    def _tail_row(self, tails):
        names, values = dict(tails), [v for v, _n in tails]

        def step(direction):
            at = values.index(self.part["tail"]) if self.part["tail"] in values else 0
            self.part["tail"] = values[(at + direction) % len(values)]
            self._keep()
            self._dress()

        def draw(surface, x, y):
            self._label(surface, x, y, "Tail", "The tail it starts with.")
            self._cycle(surface, pygame.Rect(x + self.LABEL_W, y, self.PANEL.width - self.LABEL_W - 12, 30),
                        self.part["tail"] if self.part["tail"] in values else None, names, step, "The tail it starts with.")
        return self.ROW, draw

    def _rows_race(self):
        return self._rows_made("race")

    def _rows_part(self, category):
        return self._rows_made(category)

    # --- Drawing the screen ---

    def draw(self, surface):
        if not self.visible:
            return
        if self.painter.visible:
            self.painter.draw(surface)
            return
        super().draw(surface)

    def _draw_top(self, surface):
        y, right = 9, 1274
        buttons = [("Save a sheet", self.save_sheet, "A picture to draw parts on in any art program, with what's picked here already on it."),
                   ("Read a sheet", self.pick_sheet, "The parts you drew on a sheet, into this pack. (Or drop it on this window.)"),
                   ("Someone else", self.someone_else, "See it on somebody else."),
                   ("Back", self.leave, FIRST + "(Escape)")]
        for text, action, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 250, 32), ("name",), "What the pack is called.", limit=vesselpacks.MAX_NAME)
        self._text(surface, "by", (270, y + 2), GREY)
        if self.pack.theirs and self.pack.credit:
            self._text(surface, fit_text(self.small, self.pack.credit, 220), (300, y + 2), GREY)
        else:
            self._text_box(surface, pygame.Rect(300, y - 1, 220, 32), ("by",), "Who made it: it's shown with the pack, and stays with what's "
                           "made with it.", limit=vesselpacks.MAX_CREDIT, kind="line")
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))

    def _draw_outfits(self, surface):
        words = "A whole set, with a body of its own." if self.pack.kind == "set" else "Parts for the game's body." \
            if self.pack.base == "starter" else f"Parts for the body of {self.parts.name}."
        self._text(surface, fit_text(self.small, words + " " + FIRST, VIEW.width), (VIEW.x, VIEW.y + 4), GREY)
        if self.others:
            names = {"starter": "The game's body", **{p.id: p.name for p in self.others}}
            values = list(names)

            def step(direction):
                self.pack.base = values[((values.index(self.pack.base) if self.pack.base in values else 0) + direction) % len(values)]
                self._keep()
                self._dress()
            self._cycle(surface, pygame.Rect(VIEW.right - 300, VIEW.y + 2, 300, 30), self.pack.base, names, step, "Whose body these parts are for.")

    def _poses(self):
        return list(dict.fromkeys(r.pose for r in vesselset.starter().rows))

    def _draw_stage(self, surface):
        super()._draw_stage(surface)
        if self.part is None:
            return
        has = self.parts.row(self.pose) is not None
        words = "Drawn by hand" if self._by_hand() else "Not drawn: shown standing" if not has else \
            "Standing pictures" if self.pose == "idle" else "Made by the game" if self.pack.kind != "set" else "As it stands"
        self._text(surface, words, (STAGE.x + 360, STAGE.bottom + 44), GREY, font=self.tiny, center=True)

    def _draw_sides(self, surface):
        super()._draw_sides(surface)
        if self.pack.kind == "set" and not self.pack.body and self.tab_name != "Body":
            self._text(surface, "Its body isn't drawn yet.", (SIDES.centerx, SIDES.y + 6), WARN, font=self.tiny, center=True)

    @property
    def name(self):
        return self.pack.name
