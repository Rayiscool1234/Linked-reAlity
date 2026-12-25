"""(19g.1) The vessel maker's one screen: a character put together from parts (vessels.py), with
tabs for its race, hair, clothes, tail and extras, any colour for each, and the vessel walking
beside them. The first time goes step by step instead (vesselsteps.py).

    maker = VesselMaker(font, small)
    maker.open(vessel, "Pip", ask=ask, on_exit=..., on_save=..., save_word="Save", where="pip.json",
               new=True)
    each frame: maker.update(dt, keys); maker.draw(surface)
    events:     maker.handle_event(evt)

on_save(vessel, name) keeps it and gives back (words, whether that closes the maker); OSError: why
not. on_exit() runs when it closes.

(19g.2) Parts from packs (vesselpacks.py) are in the tabs after the game's own, and the Race tab has the
sets with a body of their own too. partseditor.py is the same screen for making parts.
"""
import colorsys
import copy
import re
import time
from typing import Any

import pygame

import vesselpacks
import vessels
import vesselset
from editorkit import DARK, OK, RED, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from paths import FONTS_DIR
from ui import GREY, WHITE, YELLOW, fit_text
from vesselset import SetError

TOP = pygame.Rect(0, 0, 1280, 50)
VIEW = pygame.Rect(14, 60, 748, 650)
PANEL = pygame.Rect(776, 56, 498, 658)
STAGE = pygame.Rect(VIEW.x, 104, 470, 520)
SIDES = pygame.Rect(STAGE.right + 14, 104, VIEW.right - STAGE.right - 14, 360)
FACES = pygame.Rect(SIDES.x, SIDES.bottom + 14, SIDES.width, 146)
FLOOR = (30, 28, 40)
TABS = ("Race", "Hair", "Top", "Bottom", "Tail", "Extras")
TAB_HELP = {"Race": "Who it is. It sets the ears, the face and the tail, and whether it's human or a monster.",
            "Hair": "Its hair, or none.", "Top": "What it wears on top.", "Bottom": "What it wears below, and its shoes.",
            "Tail": "Its tail, or none. Any race can have any tail.", "Extras": "As many as you like."}
CATEGORY = {"Hair": "hair", "Top": "top", "Bottom": "bottom", "Tail": "tail", "Extras": "extra"}
TURNS = ("down", "left", "up", "right")
TURN_WORDS = {"down": "Front", "left": "Left", "up": "Back", "right": "Right"}
POSE_WORDS = {"idle": "Standing", "walk": "Walking"}
TILE = (118, 122)
COLS = 4
HEAD = pygame.Rect(3, 5, 34, 32)          # what a head's tile shows of a frame
BODY = pygame.Rect(0, 11, 40, 42)         # ...and a body's
DRAFT_EVERY = 60.0
_HEX = re.compile(r"#?([0-9a-fA-F]{6})")


ORDINAL = {"1": "Its colour", "2": "Second colour", "3": "Third colour", "4": "Fourth colour"}


def _from(pack):
    """(19g.2) Where a part comes from, for its help."""
    return "" if pack is None else f"\nFrom {pack.name}" + (f", by {pack.credit}." if pack.credit else ".")


class VesselMaker(FormEditor):
    flash_area = pygame.Rect(VIEW.x, 100, VIEW.width, 300)   # (under the outfits)
    TABS, TAB_HELP, PANEL = TABS, TAB_HELP, PANEL
    NOUN = "vessel"
    ROW = 34
    ask: Any
    on_exit: Any
    on_save: Any
    save_word: str
    where: str
    parts: Any
    others: list
    history: Any
    unsaved: bool
    look: Any
    scroll: dict
    outfit: int
    turn: int
    pose: str
    slot: dict
    drag: Any
    bars: Any
    bar_rects: list
    time: float
    last_draft: float

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}
        self.pictures = {}
        self.bodies = {}                  # (19g.2) the other sets' races, as tiles

    # --- Opening and closing ---

    def open(self, vessel, name, ask, on_exit, on_save, save_word="Save", where="", new=False, draft=False, saved=None):
        """new: it isn't one of your looks yet. draft: `vessel` is unsaved work; saved: (vessel, name)
        as it's kept, then."""
        vesselpacks.refresh()             # (19g.2: what's in the packs now)
        self.ask, self.on_exit, self.on_save = ask, on_exit, on_save
        self.save_word, self.where = save_word, where
        self.model = {"name": name, "vessel": vessels.clean(vessel)}
        self.parts = vessels.parts_for(self.vessel)
        self.others = [p for p in ["starter", *(p.id for p in vesselpacks.whole_sets())]]   # (the bodies there are)
        self.saved = None if new else {"name": saved[1], "vessel": saved[0]} if saved else copy.deepcopy(self.model)
        self.history = History(self.model)
        self.unsaved = draft
        self.look = None                  # the id it's kept under, for the draft (main.py sets it)
        self.tab = 0
        self.scroll = {t: 0 for t in self.TABS}
        self.typing = self.shown = None
        self.outfit = 0                   # which one you're dressing
        self.bodies = {}
        self.turn, self.pose = 0, "walk"
        self.slot = {}                    # tab -> the colour being changed
        self.drag, self.bars, self.bar_rects = None, (0, 0, 0), []
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.visible = True
        self._changed(commit=False)

    @property
    def vessel(self):
        return self.model["vessel"]

    @property
    def wearing(self):
        """The outfit being dressed."""
        return self.vessel["outfits"][self.outfit]

    def _changed(self, commit=True, merge=None):
        if self.parts.id != self.vessel["set"]:       # (19g.2: undone, to another body)
            self.parts = vessels.parts_for(self.vessel)
        vessels.fill_colours(self.vessel, self.parts)
        if commit:
            self.history.commit(self.model, merge)
        self.outfit = min(self.outfit, len(self.vessel["outfits"]) - 1)
        self.pictures = {}
        colour = self._colour()
        if self.drag is None and colour and self._hex(self.bars) != colour:
            self.bars = colorsys.rgb_to_hsv(*(v / 255 for v in vesselset.rgb(colour)))

    @property
    def dirty(self):
        if self.saved is None and self.unsaved:
            return True
        return self.model != (self.saved if self.saved is not None else self.history.steps[0])

    def leave(self):
        self._stop_typing()
        if not self.dirty:
            self._exit()
            return
        self.ask(f"{'Save' if self.save_word == 'Save' else 'Keep'} {self.name}?", [
            (self.save_word, lambda: self.save(then=self._exit)), ("Don't save", self._discard), ("Cancel", None)])

    def keep_draft(self):
        """Keep unsaved work (the window is closing)."""
        if self.visible and self.dirty:
            vessels.save_draft(self.vessel, self.model["name"], self.look)

    def _discard(self):
        vessels.drop_draft()
        self._exit()

    def _exit(self):
        self.close()
        self.on_exit()

    def save(self, then=None):
        self._stop_typing()
        if not self.model["name"].strip():
            self._flash("Give it a name first.", RED)
            return
        try:
            words, closes = self.on_save(copy.deepcopy(self.vessel), self.model["name"].strip())
        except OSError as err:
            self._flash(f"Couldn't save: {err}", RED)
            return
        vessels.drop_draft()
        self.saved, self.unsaved = copy.deepcopy(self.model), False
        if then or closes:
            (then or self._exit)()
            return
        self._flash(words, OK)

    # --- Changing it ---

    def set_race(self, race_id):
        vessels.set_race(self.vessel, race_id, self.parts)
        self._changed()

    def set_body(self, set_id, race_id):
        """(19g.2) A race of another set."""
        self.parts = vessels.set_body(self.vessel, set_id, race_id)
        self._changed()
        self._flash("Another body, with its own hair and clothes. (Ctrl+Z brings back what it wore.)", OK)

    def as_made(self, start):
        """(19g.2) A pack's part in the colours it was drawn in."""
        self.wearing["colors"].update(start)
        self._changed()

    def wear(self, category, part_id):
        if category == "extra":
            worn = self.wearing["extras"]
            self.wearing["extras"] = [e for e in self.parts.parts["extra"] if (e in worn) != (e == part_id)]
        else:
            self.wearing[category] = part_id
        self._changed()

    def set_colour(self, colour, merge=None):
        name = self._slot()
        if name is not None:
            vessels.set_colour(self.wearing, name, colour)
            self._changed(merge=merge)

    def set_tone(self, tone):
        self.wearing["colors"].update(tone)
        self._changed()

    def randomize(self):
        vessels.set_race(self.vessel, vessels.random.choice(self.parts.races)["id"], self.parts)
        self.vessel["outfits"][self.outfit] = vessels.random_outfit(self.parts, self.vessel["race"])
        self._changed()

    def add_outfit(self):
        """A Dark World outfit: it starts as the first one."""
        self.vessel["outfits"].append(copy.deepcopy(self.vessel["outfits"][0]))
        self.outfit = 1
        self._changed()
        self._flash("It has two outfits now. Rooms marked Light World or Dark World change it by themselves.", OK)

    def remove_outfit(self):
        self.vessel["outfits"].pop(self.outfit)
        self._changed()
        self._flash("It has one outfit now, for everywhere. (Ctrl+Z brings the other back.)", OK)

    def _pick_outfit(self, number):
        self.outfit = number
        self._changed(commit=False)

    # --- Its colours ---

    def _slots(self):
        """The colours the open tab changes: [(name, words)]."""
        tab, race = self.TABS[self.tab], self.parts.race(self.vessel["race"])
        words = {**vesselset.COLOUR_WORDS, **race.get("words", {})}
        shown = self.parts.colours_of(self.vessel["race"], self.wearing)
        if tab == "Race":
            names = [n for n in vesselset.FACE_COLOURS if n in shown]
        elif tab == "Extras":
            return [(c, part.name + ("" if n == 0 else ": trim" if n == 1 else f": {ORDINAL[c[-1:]].lower()}")) for part in self.parts.of("extra")
                    if part.id in self.wearing["extras"] for n, c in enumerate(vesselset.used_colours(part))]
        else:
            part = self.parts.parts[CATEGORY[tab]].get(self.wearing[CATEGORY[tab]])
            names = vesselset.used_colours(part) if part is not None else []
            if part is not None and part.pack is not None:           # (19g.2: nobody's said what they're for)
                words = {n: ORDINAL[str(i + 1)] for i, n in enumerate(part.colours)}
        return [(n, words.get(n, n)) for n in names]

    def _slot(self) -> Any:
        names = [n for n, _w in self._slots()]
        picked = self.slot.get(self.tab)
        return picked if picked in names else names[0] if names else None

    def _colour(self):
        name = self._slot()
        return self.wearing["colors"].get(name) if name else None

    def _pick_slot(self, name):
        self.slot[self.tab] = name
        self._changed(commit=False)

    def _switch(self, index):
        super()._switch(index)
        self._changed(commit=False)

    @staticmethod
    def _hex(bars):
        return "#" + "".join(f"{round(v * 255):02x}" for v in colorsys.hsv_to_rgb(*bars))

    def _drag_to(self, pos):
        bar = self.bar_rects[self.drag]
        bars: list = list(self.bars)
        bars[self.drag] = min(1.0, max(0.0, (pos[0] - bar.x) / bar.width))
        self.bars = tuple(bars)
        vessels.set_colour(self.wearing, self._slot(), self._hex(self.bars))
        self._changed(commit=False)

    def _stop_typing(self, commit=True):
        typing = self.typing
        if typing is not None and typing["path"] == ("hex",):       # (a colour, typed)
            self.typing = None
            pygame.key.stop_text_input()
            found = _HEX.fullmatch(typing["text"].strip())
            if commit and found:
                self.set_colour("#" + found.group(1).lower())
            elif commit:
                self._flash("A colour is six letters and digits, like #f07a3a.", RED)
            return
        super()._stop_typing(commit)

    def _get(self, path, default=None) -> Any:
        return self._colour() if path == ("hex",) else super()._get(path, default)

    # --- Each frame, input ---

    def update(self, dt, keys):
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            vessels.save_draft(self.vessel, self.model["name"], self.look)
        self._hover(dt)

    def handle_event(self, evt):
        if not self.visible:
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
            elif evt.key in (pygame.K_LEFT, pygame.K_RIGHT):
                self._turn(1 if evt.key == pygame.K_LEFT else -1)
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            if evt.button == 1:
                for i, bar in enumerate(self.bar_rects):
                    if bar.inflate(0, 14).collidepoint(evt.pos):
                        self.drag = i
                        self._drag_to(evt.pos)
                        return
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEMOTION and self.drag is not None:
            self._drag_to(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP and evt.button == 1 and self.drag is not None:
            self.drag = None
            self._changed()
        elif evt.type == pygame.MOUSEWHEEL and PANEL.collidepoint(pygame.mouse.get_pos()) and self.drag is None:
            tab = self.TABS[self.tab]
            self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)

    def _turn(self, step):
        self.turn = (self.turn + step) % len(TURNS)

    # --- Pictures of it ---

    def _picture(self, pose, facing: Any, zoom, outfit=None, crop=None, key=None, race=None, tick=None):
        """The vessel (or as it would be: outfit, race, with a key) in a pose, this big."""
        look = "left" if facing == "right" else facing
        row = self.parts.row(pose, look)
        if row is None:
            row = self.parts.row(pose, "down")
        if row is None:                                  # (19g.2: a set that hasn't got this pose)
            row = self.parts.row("idle", look)
        about, timing = self.parts.rows[row], self.parts.timing.get(pose, {})
        order = timing.get("order", range(about.frames))
        col = order[int((self.time if tick is None else tick) * timing.get("fps", 6)) % len(order)]
        spot = (key or self.outfit, row, col, facing == "right", zoom, crop is not None)
        if spot not in self.pictures:
            image = self.parts.frame(race or self.vessel["race"], outfit or self.wearing, row, col)
            if facing == "right":
                image = pygame.transform.flip(image, True, False)
            if crop is not None:
                image = image.subsurface(crop)
            w, h = image.get_size()
            self.pictures[spot] = pygame.transform.scale(image, (w * zoom, h * zoom))
        return self.pictures[spot]

    # --- The panel's rows ---

    def _tiles(self, choices):
        """Rows of tiles: [(key, name, picture function, picked, click, help)]."""
        rows = []
        for start in range(0, len(choices), COLS):
            def draw(surface, x, y, some=choices[start:start + COLS]):
                for i, (_key, name, picture, picked, click, tip) in enumerate(some):
                    rect = pygame.Rect(x + i * (TILE[0] + 4), y, *TILE)
                    hovered = rect.collidepoint(pygame.mouse.get_pos())
                    surface.fill(FLOOR if picked or hovered else (18, 18, 22), rect)
                    pygame.draw.rect(surface, YELLOW if picked else WHITE if hovered else DARK, rect, width=2 if picked else 1)
                    if picture is not None:
                        image = picture()
                        surface.blit(image, image.get_rect(midbottom=(rect.centerx, rect.bottom - 24)))
                    self._text(surface, fit_text(self.small, name, rect.width - 6), (rect.centerx, rect.bottom - 26),
                               YELLOW if picked else WHITE, center=True)
                    self.hot.append(Hot(rect, click, tip))
            rows.append((TILE[1] + 4, draw))
        return rows

    def _rows_race(self):
        choices = []
        for race in self.parts.races:
            def picture(its_race=race):
                trial = {"race": self.vessel["race"], "outfits": [copy.deepcopy(self.wearing)]}
                vessels.set_race(trial, its_race["id"], self.parts)
                box, zoom = (HEAD, 3) if self.parts.pack is None else (BODY, 2)       # (19g.2: a body of its own is all shown)
                return self._picture("idle", "down", zoom, trial["outfits"][0], box, ("race", its_race["id"]), its_race["id"])
            choices.append((race["id"], race["name"], picture, race["id"] == self.vessel["race"],
                            lambda r=race["id"]: self.set_race(r),
                            f"{race['name']}: {'human' if race.get('kind') == 'human' else 'a monster'}. "
                            "What you wear stays on." + (" Both outfits change." if len(self.vessel["outfits"]) > 1 else "") + _from(race.get("pack"))))
        rows = self._tiles(choices)
        for set_id in self.others:                       # (19g.2)
            if set_id != self.parts.id:
                rows += self._rows_other_body(set_id)
        tones = vessels.tones(self.parts, self.vessel["race"])

        def draw(surface, x, y):
            for i, tone in enumerate(tones):
                rect = pygame.Rect(x + i * 42, y + 2, 36, 26)
                picked = all(self.wearing["colors"][k] == v for k, v in tone.items() if k != "fur2" or "fur2" in shown)
                surface.fill(vesselset.rgb(tone["skin"]), rect)
                surface.fill(vesselset.rgb(tone["fur2" if "fur2" in shown else "fur"]), (rect.x + 24, rect.y, 12, 26))
                pygame.draw.rect(surface, YELLOW if picked else WHITE if rect.collidepoint(pygame.mouse.get_pos()) else DARK,
                                 rect.inflate(4, 4), width=2 if picked else 1)
                self.hot.append(Hot(rect, lambda t=tone: self.set_tone(t), "The colours it comes in, all at once."))
        shown = self.parts.colours_of(self.vessel["race"], self.wearing)
        return rows + [self._header("Comes in"), (34, draw)] + self._rows_colours()

    def _rows_other_body(self, set_id):
        """(19g.2) The races of a set with another body."""
        try:
            parts = vesselpacks.catalog(set_id)
        except SetError as err:
            return [self._note(str(err), RED)]
        choices = []
        for race in parts.races:
            def picture(its_race=race):
                spot = ("body", set_id, its_race["id"])
                if spot not in self.bodies:
                    trial = {"set": set_id, "race": its_race["id"], "outfits": [{"colors": {}}]}
                    vessels.set_body(trial, set_id, its_race["id"])
                    box, zoom = (HEAD, 3) if parts.pack is None else (BODY, 2)
                    image = parts.frame(its_race["id"], trial["outfits"][0], parts.row("idle")).subsurface(box)
                    self.bodies[spot] = pygame.transform.scale(image, (box.width * zoom, box.height * zoom))
                return self.bodies[spot]
            choices.append((race["id"], race["name"], picture, False, lambda r=race["id"]: self.set_body(set_id, r),
                            f"{race['name']}, with a body, hair and clothes of its own." + _from(parts.pack)))
        return [self._header("The game's own" if set_id == "starter" else parts.name)] + self._tiles(choices)

    def _rows_part(self, category: Any):
        choices = []
        if category in ("hair", "tail"):
            choices.append((None, "None", None, self.wearing[category] is None, lambda: self.wear(category, None),
                            f"No {category}."))
        for part in self.parts.of(category):
            extra = category == "extra"
            picked = part.id in self.wearing["extras"] if extra else self.wearing[category] == part.id

            def picture(its_part=part):
                trial = copy.deepcopy(self.wearing)
                if extra:
                    trial["extras"] = [its_part.id]
                else:
                    trial[category] = its_part.id
                head = category == "hair" or category == "extra" and its_part.layer not in ("chest", "back")
                facing = "left" if category == "tail" else "down"
                return self._picture("idle", facing, 3 if head else 2, trial, HEAD if head else BODY, (category, its_part.id))
            choices.append((part.id, part.name, picture, picked, lambda p=part.id: self.wear(category, p),
                            f"{part.name}." + (" Click again to take it off." if extra and picked else "") + _from(part.pack)))
        return self._tiles(choices) + self._rows_colours()

    def _rows_hair(self):
        return self._rows_part("hair")

    def _rows_top(self):
        return self._rows_part("top")

    def _rows_bottom(self):
        return self._rows_part("bottom")

    def _rows_tail(self):
        return self._rows_part("tail")

    def _rows_extras(self):
        return self._rows_part("extra")

    def _rows_colours(self):
        self.bar_rects = []
        slots, picked = self._slots(), self._slot()
        if not slots:
            return []
        rows = [self._header("Colours")]
        made = {n: c for part in self.parts.worn(self.vessel["race"], self.wearing) if part.pack is not None
                for n, c in part.start.items() if n in dict(slots)}
        if made and self.TABS[self.tab] != "Race" and any(self.wearing["colors"].get(n) != c for n, c in made.items()):   # (19g.2)
            rows.append(self._buttons_row([("As it was drawn", lambda: self.as_made(made), "The colours its maker gave it.", True)]))
        for start in range(0, len(slots), 2):
            def chips(surface, x, y, first=start):
                for nth, (name, words) in enumerate(slots[first:first + 2]):
                    rect = pygame.Rect(x + nth * 244, y + 1, 238, 28)
                    on = name == picked
                    pygame.draw.rect(surface, YELLOW if on else WHITE if rect.collidepoint(pygame.mouse.get_pos()) else DARK,
                                     rect, width=2 if on else 1)
                    surface.fill(vesselset.rgb(self.wearing["colors"].get(name, "#b0b0b0")), (rect.x + 5, rect.y + 5, 34, 18))
                    self._text(surface, fit_text(self.small, words, 184), (rect.x + 47, rect.y + 1), YELLOW if on else WHITE)
                    self.hot.append(Hot(rect, lambda n=name: self._pick_slot(n), f"{words}: click to change its colour."))
            rows.append((32, chips))

        palette = vessels.HAIR_PALETTE if picked == "hair" else vessels.PALETTE

        def swatches(surface, x, y):
            for n, colour in enumerate(palette):
                rect = pygame.Rect(x + n * 27, y + 4, 24, 24)
                surface.fill(vesselset.rgb(colour), rect)
                on = colour == self._colour()
                if on or rect.collidepoint(pygame.mouse.get_pos()):
                    pygame.draw.rect(surface, YELLOW if on else WHITE, rect.inflate(4, 4), width=2)
                self.hot.append(Hot(rect, lambda c=colour: self.set_colour(c), "This colour."))
        rows.append((36, swatches))
        for i, word in enumerate(("Hue", "Colour", "Light")):
            def bar_row(surface, x, y, n=i, its_word=word):
                self._text(surface, its_word, (x, y), GREY)
                bar = pygame.Rect(x + 78, y + 8, 300, 14)
                if len(self.bar_rects) == n:
                    self.bar_rects.append(bar)
                for px in range(0, bar.width, 4):                 # (what each spot would give)
                    values: list = list(self.bars)
                    values[n] = px / bar.width
                    surface.fill(vesselset.rgb(self._hex(values)), (bar.x + px, bar.y, 4, bar.height))
                at = bar.x + round(self.bars[n] * bar.width)
                surface.fill(WHITE, (at - 2, bar.y - 4, 4, bar.height + 8))
                self.hot.append(Hot(bar.inflate(0, 14), None, "Drag to mix any colour."))
                if n == 0:
                    self._text_box(surface, pygame.Rect(bar.right + 14, y, 96, 30), ("hex",), "The colour as a code.", limit=7, kind="hex")
            rows.append((30, bar_row))
        return rows

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_panel(surface)
        if len(self.bar_rects) < 3:       # (scrolled partly out: no dragging what isn't there)
            self.bar_rects = []
        surface.fill((0, 0, 0), TOP)
        self._draw_top(surface)
        self._draw_outfits(surface)
        self._draw_stage(surface)
        self._draw_sides(surface)
        self._draw_flash(surface)
        self._draw_help(surface, dragging=self.drag is not None)

    def _draw_top(self, surface):
        y, right = 9, 1274
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Random", self.randomize, True, "Somebody new, by chance. (Ctrl+Z takes you back.)"),
                   (self.save_word, self.save, True, "Keep it (Ctrl+S)."),
                   ("Back", self.leave, True, "Back (Escape).")]
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",), "Its name. The look goes by it.", limit=vessels.MAX_NAME)
        where = self.where + (" (changed)" if self.dirty and self.saved is not None else "")
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))

    def _draw_outfits(self, surface):
        x, y = VIEW.x, VIEW.y
        if len(self.vessel["outfits"]) == 1:
            width = self._width("Add a Dark World outfit") + 22
            self._button(surface, (x, y, width, 34), "Add a Dark World outfit", self.add_outfit,
                         "Dress it a second time. What it wears now is its Light World outfit, then. In the game, rooms marked "
                         "Light World or Dark World change it as you walk in, and the E menu and /form do it by hand.")
            return
        for i, name in enumerate(vessels.NAMES):
            width = self._width(name) + 26
            self._button(surface, (x, y, width, 34), name, lambda n=i: self._pick_outfit(n), f"Dress it for the {name}.",
                         active=i == self.outfit)
            if i == self.outfit:
                surface.fill(YELLOW, (x + 6, y + 34, width - 12, 2))
            x += width + 8
        width = self._width("Remove") + 22
        self._button(surface, (VIEW.right - width, y, width, 34), "Remove", self.remove_outfit,
                     f"Take the {vessels.NAMES[self.outfit]} outfit away. The other one is for everywhere, then.")

    def _draw_stage(self, surface):
        pygame.draw.rect(surface, FLOOR, STAGE)
        facing = TURNS[self.turn]
        zoom = 8
        image = self._picture(self.pose, facing, zoom)
        feet = (STAGE.centerx, STAGE.bottom - 36)
        pygame.draw.ellipse(surface, (20, 18, 28), (feet[0] - 80, feet[1] - 14, 160, 28))
        surface.blit(image, (feet[0] - (self.parts.width / 2) * zoom, feet[1] - self.parts.feet[1] * zoom))
        y = STAGE.bottom + 10
        names = {f: TURN_WORDS[f] for f in TURNS}
        self._cycle(surface, pygame.Rect(STAGE.x, y, 220, 30), facing, names, lambda s: self._turn(s),
                    "Turn it round (Left and Right do too).")
        poses = self._poses()
        words = {p: POSE_WORDS.get(p, p.replace("_", " ").capitalize()) for p in poses}

        def step(direction):
            self.pose = poses[((poses.index(self.pose) if self.pose in poses else 0) + direction) % len(poses)]
        self._cycle(surface, pygame.Rect(STAGE.x + 250, y, 220, 30), self.pose, words, step, "See its poses. They all come with it.")

    def _poses(self):
        return list(dict.fromkeys(r.pose for r in self.parts.rows))

    def _draw_sides(self, surface):
        pygame.draw.rect(surface, (18, 18, 22), SIDES)
        for i, facing in enumerate(TURNS):
            cx = SIDES.x + SIDES.width * (1 + 2 * (i % 2)) // 4
            bottom = SIDES.y + (i // 2 + 1) * SIDES.height // 2 - 8
            image = self._picture("walk", facing, 3)
            surface.blit(image, (cx - image.get_width() // 2, bottom - self.parts.feet[1] * 3))
        pygame.draw.rect(surface, (18, 18, 22), FACES)
        self._text(surface, "When it talks", (FACES.x + 10, FACES.y + 4), GREY)
        key = ("faces", self.outfit)
        if key not in self.pictures:
            self.pictures[key] = [pygame.transform.scale(p, (p.get_width() * 3, p.get_height() * 3))
                                  for _n, p in vessels.face_pictures(self.vessel, self.outfit, self.parts)]
        for i, face in enumerate(self.pictures[key]):
            surface.blit(face, (FACES.x + 14 + i * 82, FACES.y + 50))

    @property
    def name(self):
        return self.model.get("name") or "this vessel"
