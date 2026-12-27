"""The companion editor (20c): Create > Companions > New or Edit.

    editor = CompanionEditor(font, small, panel)
    editor.open(place, companion_id, data, ask=ask, on_exit=on_exit, saved=None, pick=pick)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt);  a file dropped on the window: editor.drop(path)

At the left, the companion walks behind someone, and says what's picked at the right: a page of
its talk in the text box, or a comment over its head. At the right, tabs. A world's companion has
Who (look, face, voice), Stats (what it starts with, what each LV adds), Battle (abilities or
spells, picking its own moves), Talk (what Z on it says: the first that fits the story, made with
the room editor's page rows), Comments, and Story (what it comes back with). One of the player's
own has Who, Battle (with what it's better and worse at), Talk and Comments: it starts and grows as
a new player does in every world, and only says things.

pick(kind) asks for a file: "face" (.png) or "voice" (.wav, .ogg), and returns its path or None;
"look" (.png) is for the look library's sheets. Saving is FormEditor's; companionlib.py has the files.
"""
import copy
import re
import time
from types import SimpleNamespace
from typing import Any

import pygame

import companionlib as lib
import placelib
import roomeditor
from abilities import ABILITIES, ELEMENT_NAMES, KIND_NAMES, abilities_of
from assets import PORTRAITS, VOICE
from chatui import Bubbles
from companions import BACK_NAMES, BETTER, MAX_ATTACKS, MAX_COMMENT, MAX_COMMENTS, MAX_NAME, MAX_OWN_COMMENTS, MAX_OWN_PAGES, MAX_OWN_TALKS, \
    MAX_TALKS, CompanionState, own_start, read_better
from editorkit import DARK, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from gamestate import DEFAULT_START, MAX_LV, STAT_LIMIT
from paths import FONTS_DIR
from roomeditor import RoomEditor
from spritelib import SpriteLibrary
from textbox import TextBox
from ui import GREY, WHITE, YELLOW, fit_text, wrap_text
from worlds import World, WorldError, WorldInfo, read_manifest

TOP = pygame.Rect(0, 0, 1280, 50)
VIEW = pygame.Rect(0, 51, 766, 431)
STRIP_Y = 494
NOTES = pygame.Rect(14, 540, 738, 174)
PANEL = pygame.Rect(776, 56, 498, 658)
WORLD_TABS = ("Who", "Stats", "Battle", "Talk", "Comments", "Story")
OWN_TABS = ("Who", "Battle", "Talk", "Comments")
TAB_HELP = {"Who": "The look, the face and the voice.",
            "Stats": "What it starts with, and what each LV adds.",
            "Battle": "What it can do in battles.",
            "Talk": "What it says when it's talked to (Z).",
            "Comments": "What it says by itself now and then, over its head.",
            "Story": "What happens when the story takes it away, and brings it back."}
LABEL_W = 150
ROW = 36
DRAFT_EVERY = 60.0
SCALE = 7                  # the look's size in the preview's picture (1280x720)
FACING_TIME = 2.6
TALK_EFFECTS = ("set", "clear", "give", "take", "money", "heal", "battle", "warp", "fade", "flash", "shake", "transition", "wait",
                "recruit", "dismiss")   # (a companion talks in any room, so nothing that needs a spot in one)
NUMBERS = {
    "lv": ("LV", 1, MAX_LV, 1, True, "auto", "The LV it joins at (auto: what a new player has)."),
    "hp": ("HP", 1, STAT_LIMIT, 1, True, "auto", "Its HP when it joins (auto: what a new player has)."),
    "at": ("AT", -STAT_LIMIT, STAT_LIMIT, 1, True, "auto", "Its AT when it joins (auto: what a new player has)."),
    "df": ("DF", -STAT_LIMIT, STAT_LIMIT, 1, True, "auto", "Its DF when it joins (auto: what a new player has)."),
    "more_hp": ("HP", 0, 9999, 1, True, None, "How much HP each LV adds."),
    "more_at": ("AT", 0, 9999, 1, True, None, "How much AT each LV adds."),
    "more_df": ("DF", 0, 9999, 1, True, None, "How much DF each LV adds."),
    "better_hp": ("HP", -BETTER, BETTER, 1, True, None, "A tenth more (or less) HP than a new player for each."),
    "better_at": ("AT", -BETTER, BETTER, 1, True, None, "1 more (or less) AT than a new player for each."),
    "better_df": ("DF", -BETTER, BETTER, 1, True, None, "1 more (or less) DF than a new player for each."),
    "from_lv": ("From LV", 1, MAX_LV, 1, True, None, "The companion's own LV this is said from. The highest that fits is said."),
    "count": roomeditor.NUMBERS["count"], "amount": roomeditor.NUMBERS["amount"],
    "strength": roomeditor.NUMBERS["strength"], "seconds": roomeditor.NUMBERS["seconds"],
}
NUMBER_START = {"lv": 1, "hp": 20, "at": 10, "df": 10, "count": 1, "amount": 10, "from_lv": 1}
_CONDITION = re.compile(r"[^A-Za-z0-9_!:-]")


class _Files:
    """companionlib's, for the place it's in (one of the player's own says less than a world's)."""

    def __init__(self, place):
        self.place = place
        self.check_name, self.save = lib.check_name, lib.save_companion
        self.save_draft, self.drop_draft = lib.save_draft, lib.drop_draft

    def clean(self, data):
        return lib.clean(lib.fit(self.place, data))


class CompanionEditor(FormEditor):
    flash_area = VIEW
    NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL, LABEL_W, ROW = NUMBERS, NUMBER_START, WORLD_TABS, TAB_HELP, PANEL, LABEL_W, ROW
    TEXT_LIMIT = placelib.MAX_TEXT
    NOUN = "companion"
    NO_FACE, NO_VOICE = "Its own face", "Its own voice"
    TALK_EFFECTS = TALK_EFFECTS
    room_id = None
    selected = None
    # (the talk pages are made with the room editor's rows)
    page_rows: Any = RoomEditor.page_rows
    move_page: Any = RoomEditor.move_page
    effect_row: Any = RoomEditor.effect_row
    _draw_cutscene_effect: Any = getattr(RoomEditor, "_draw_cutscene_effect")
    staff: bool            # (effects, and other companions' words: a world's can have them)
    yours: bool
    ask: Any
    on_exit: Any
    pick: Any
    scroll: dict
    time: float
    last_draft: float
    world: Any
    offer: Any
    choices: Any
    files: Any
    who: Any
    problems: list
    page_at: tuple         # the talk and page the preview says
    comment_at: int
    at_lv: int
    said: Any

    def __init__(self, font, small, panel):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}
        self.place = None
        self.scene = pygame.Surface((1280, 720))
        self.box = TextBox(font, panel)
        self.box.grow = False
        self.bubbles = Bubbles(font)
        self.library = SpriteLibrary(font, small)

    @property
    def dirty(self):
        """(A built-in world's is only looked at: leaving never asks about saving it.)"""
        return not self.place.read_only and super().dirty

    def _files(self) -> Any:
        return self.files

    # --- Opening and closing ---

    def open(self, place, companion_id, data, ask, on_exit, saved=None, pick=None):
        self.place, self.item_id = place, companion_id
        self.ask, self.on_exit, self.pick = ask, on_exit, pick
        self.yours = lib.is_yours(place)
        self.staff = not self.yours
        self.TABS = OWN_TABS if self.yours else WORLD_TABS
        self.files = _Files(place)
        self.model = _normal(place, data)
        self.saved = _normal(place, saved) if saved is not None else (copy.deepcopy(self.model) if companion_id else None)
        self.history = History(self.model)
        self.tab = 0
        self.scroll = {t: 0 for t in self.TABS}
        self.typing = None
        self.shown = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.world_warned = self.yours   # (one of the player's own isn't part of a world)
        self.page_at, self.comment_at, self.at_lv = (0, 0), 0, 1
        self.said = None
        self._load_world()
        self.visible = True
        self._changed(commit=False)

    def _load_world(self):
        root = self.place.world_root
        try:
            self.world = World(read_manifest(root, self.place.read_only)) if not self.yours else \
                World(WorldInfo("yours", "Yours", "", "", "", "", "", root, False))
        except WorldError:
            self.world = None
        self.choices = lib.choices(self.place)
        if self.world is not None and not self.yours:
            self.offer = roomeditor.Offer(self.world, None)
        else:
            self.offer = SimpleNamespace(items=[], enemies=[], battles=[], rooms=[], companions=[], scripts=[], transitions=[],
                                         voices=[], faces=[], spawns_of=lambda room, model: [])
        self.offer.faces = self.choices.faces

    @staticmethod
    def _people():
        return [("player", "The player")]

    # --- Changes ---

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)
        self.problems = []
        data = self.files.clean(self.model)
        self.who = lib.check(self.place, data, self.item_id or "new", self.problems)
        if self.yours:
            self.problems.extend(["Better at more than it's worse at: the game takes the most of it back."]
                                 if sum(self.model["better"].values()) > 0 else [])
        elif self.world is not None:
            self.problems += self._pointing()
        if self.world is not None:
            for name in {self.model.get("sprite"), "player"}:
                self.world.forget_sheet(name)

    def _pointing(self):
        """What a world's companion points at that isn't in the world."""
        items, rooms, out = self.world.items(), set(self.offer.rooms), []
        start: Any = self.model["start"]
        for slot in ("weapon", "armor"):
            item = start.get(slot)
            if item and (item not in items or items.get(item).type != slot):
                out.append(f"It starts with {item}, which isn't a{'n' if slot == 'armor' else ''} {slot} in Create > Items.")
        for comment in self.model["comments"]:
            out += [f"It comments on the room {r}, which isn't there." for r in comment["room"] if r and r not in rooms]
        if self.model.get("talk") and isinstance(self.model["talk"], str) and self.model["talk"] not in self.offer.scripts:
            out.append(f"The script {self.model['talk']} isn't there.")
        return list(dict.fromkeys(out))

    def _switch(self, index):
        super()._switch(index)
        self.said = None

    def _step(self, path, spec_key, direction):
        if path[0] == "better" and direction > 0 and sum(self.model["better"].values()) >= 0:
            self._flash("Make it worse at something first: better and worse even out.", WARN)
            return
        super()._step(path, spec_key, direction)

    def _start_typing(self, path, kind="text", limit=None, preview=None, spec=None):
        super()._start_typing(path, kind, limit, preview, spec)
        if path[0] == "talks" and len(path) >= 4 and path[2] == "pages":
            self.page_at = path[1], path[3]
        elif path[0] == "comments":
            self.comment_at = path[1]

    def _type_event(self, evt):
        super()._type_event(evt)
        typing = self.typing
        if typing is not None and typing["kind"] == "condition":   # (a flag, maybe with ! first)
            text = _CONDITION.sub("", typing["text"].replace(" ", "_"))
            typing["text"] = text[:1] + text[1:].replace("!", "")

    # --- Each frame, input ---

    def update(self, dt, keys):
        if self.library.visible:
            self.library.update(dt, keys)
            return
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        self.bubbles.update(dt)
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            lib.save_draft(self.place, self.item_id, self.files.clean(self.model))
        self._hover(dt)

    def keep_draft(self):
        """Keep unsaved work as a draft (the window is closing)."""
        if self.visible and self.dirty:
            lib.save_draft(self.place, self.item_id, self.files.clean(self.model))

    def handle_event(self, evt):
        if self.library.visible:
            self.library.handle_event(evt)
            return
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
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEWHEEL and PANEL.collidepoint(pygame.mouse.get_pos()):
            tab = self.TABS[self.tab]
            self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)

    def drop(self, path):
        """A picture is a face, a sound is a voice."""
        if self.library.visible:
            self.library.drop(path)
        elif self.place.read_only:
            self._flash("The built-in worlds are read-only.", RED)
        else:
            self._bring_in(PORTRAITS if str(path).lower().endswith(".png") else VOICE, path)

    def _import(self, kind):
        path = self.pick("face" if kind == PORTRAITS else "voice") if self.pick is not None else None
        if path is not None:
            self._bring_in(kind, path)
        elif self.pick is None:
            self._flash("Drag a PNG onto this window for a face, or a WAV or OGG for a voice.", GREY)

    def _bring_in(self, kind, path):
        self._stop_typing()
        try:
            name = lib.bring_in(self.place, kind, path)
        except ValueError as err:
            self._flash(str(err), RED)
            return
        self._load_world()
        key, folder = ("face", "faces") if kind == PORTRAITS else ("voice", "voices")
        self._set((key,), name)
        self._flash(f"Added {folder}/{name} to {self.place.name}, and picked it.", OK)

    def _open_library(self):
        self._stop_typing()

        def picked(name):
            if name:
                self._load_world()
                self._set(("sprite",), name)
        self.library.open(self.place.world_root, picked, current=self.model.get("sprite"), ask=self.ask,
                          pick_png=(lambda: self.pick("look")) if self.pick is not None else None, read_only=self.place.read_only,
                          own=self.yours)

    # --- Drawing ---

    def draw(self, surface):
        if self.library.visible:
            self.library.draw(surface)
            return
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_view(surface)
        self._draw_strip(surface)
        self._draw_notes(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 5, TOP.bottom), (PANEL.left - 5, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    def _draw_top(self, surface):
        y = 9
        writable = not self.place.read_only
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Save", self.save, writable, "Save it (Ctrl+S)."),
                   ("Back", self.leave, True, "Back (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",),
                       "The companion's name. Its file keeps the name it's first saved with.", limit=MAX_NAME)
        folder = "Yours" if self.yours else self.place.name
        where = f"{folder}: companions/{self.item_id}.json" if self.item_id else f"{folder}: not saved yet"
        if self.place.read_only:
            where += " (a built-in world: look only)"
        elif self.dirty and self.item_id:
            where += " (changed)"
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)

    # --- The preview ---

    def _draw_view(self, surface):
        scene, tab = self.scene, self.TABS[self.tab]
        scene.fill((18, 14, 30))
        floor = 470
        scene.fill((34, 28, 52), (0, floor - 90, 1280, 720))
        pygame.draw.line(scene, (70, 60, 100), (0, floor - 90), (1280, floor - 90), 3)
        facing = ("right", "down", "left", "up")[int(self.time / FACING_TIME) % 4]
        ahead = {"right": (190, 0), "down": (0, 40), "left": (-190, 0), "up": (0, -40)}[facing]
        feet = (640 - ahead[0] // 2, floor - ahead[1] // 2)
        ghost = ("player", feet[0] + ahead[0], feet[1] + ahead[1], 90)   # (the player it follows)
        it = (self.model.get("sprite"), *feet, 255)
        head = feet[1] - 40 * SCALE
        for name, x, y, alpha in (ghost, it) if ahead[1] < 0 else (it, ghost):   # (who's nearer covers the other)
            sheet: Any = self.world.sheet(name)[0] if self.world is not None and name else None
            if sheet is None:
                continue
            frame = sheet.frame("walk" if sheet.has("walk") else "idle", facing, self.time)
            image = pygame.transform.scale(frame.image, (frame.image.get_width() * SCALE, frame.image.get_height() * SCALE))
            if alpha < 255:
                image = image.copy()
                image.set_alpha(alpha)
            else:
                head = y - frame.origin[1] * SCALE
            scene.blit(image, (x - frame.origin[0] * SCALE, y - frame.origin[1] * SCALE))
        if tab == "Talk":
            self._say_page()
            self.box.draw(scene)
        elif tab == "Comments":
            self._say_comment()
            self.bubbles.draw(scene, {"it": (feet[0], max(90, head))})
        surface.blit(pygame.transform.scale(scene, VIEW.size), VIEW)
        self._text(surface, "Preview", (VIEW.x + 8, VIEW.y + 4), GREY, font=self.tiny)
        self.hot.append(Hot(VIEW, None, "It walks behind its player, and says what's picked at the right (Talk and Comments)."))

    def _typed(self, path, value):
        """What's being typed there now, or its value."""
        return self.typing["text"] if self.typing is not None and self.typing["path"] == path else value

    def _say_page(self):
        t, n = self.page_at
        pages = self._get(("talks", t, "pages")) or self._get(("talks", 0, "pages")) or []
        page = pages[n] if n < len(pages) else pages[0] if pages else None
        if page is None:
            if self.box.active:
                self.box.close()
            self.said = None
            return
        text = self._typed(("talks", t, "pages", n, "text"), page.get("text")) or " "
        other = self._said_by(page)
        face = page.get("face") or (other.face if other is not None else self.model.get("face"))
        labels = [str(c.get("text") or "...") for c in page.get("choices") or []]
        now = text, face, tuple(labels)
        if now != self.said:
            self.said = now
            self.box.say(text, face=self.world.face(face) if self.world is not None and face else None, choices=labels)
            self.box.finish_page()

    def _said_by(self, page) -> Any:
        return self.world.companions().get(page["companion"]) if self.world is not None and page.get("companion") else None

    def _say_comment(self):
        comments = self.model["comments"]
        if not comments:
            self.bubbles.clear()
            self.said = None
            return
        n = min(self.comment_at, len(comments) - 1)
        text = " ".join(str(self._typed(("comments", n, "text"), comments[n].get("text")) or "").split()) or "..."
        if text != self.said or not self.bubbles.items:
            new = text != self.said
            self.said = text
            self.bubbles.clear()
            self.bubbles.add("it", text, "say")
            if not new:   # (it stays: only a new one pops in)
                self.bubbles.items["it"][2] = self.bubbles.items["it"][3] - self.bubbles.POP_TIME

    def _draw_strip(self, surface):
        y = STRIP_Y
        if self.yours:
            self._text(surface, fit_text(self.small, self._stat_words(), VIEW.right - 28), (14, y + 2), WHITE)
            return
        w = self._text(surface, "At LV", (14, y + 2), GREY)
        tip = "The stats it has at an LV (grown by EXP), without what it wears."
        self.hot.append(Hot((14, y, w, 30), None, tip))
        lv: Any = self.at_lv

        def step(direction):
            self.at_lv = max(1, min(MAX_LV, self.at_lv + direction * (5 if held_shift() else 1)))
        x = 14 + w + 10
        self._cycle(surface, pygame.Rect(x, y, 90, 30), lv, {lv: str(lv)}, step, tip + " (Shift: 5 at a time.)")
        self._text(surface, fit_text(self.small, self._stat_words(), VIEW.right - x - 120), (x + 106, y + 2), WHITE)

    def _stat_words(self):
        if self.who is None or self.world is None:
            return ""
        if self.yours:
            better = read_better(self.model["better"])
            start, _growth = own_start(better, DEFAULT_START, {})
            words = f"HP {start['max_hp']}   AT {start['at']}   DF {start['df']}"
            return words + "   (where a new player has " + f"{DEFAULT_START['max_hp']}, {DEFAULT_START['at']} and {DEFAULT_START['df']})"
        member = CompanionState(self.world.new_state(), self.who)
        first: Any = member.stat("lv")
        if self.at_lv > first:
            member.raise_to(self.at_lv)
        lv = member.stat("lv")
        return f"HP {member.stats['max_hp']}   AT {member.stats['at']}   DF {member.stats['df']}" + \
            (f"   (it joins at LV {first})" if self.at_lv < first else f"   (LV {lv} is the highest here)" if lv < self.at_lv else "")

    def _draw_notes(self, surface):
        lines = [(p, RED) for p in self.problems]
        if not lines:
            talks, comments = len(self.model["talks"]) + bool(self.model.get("talk")), len(self.model["comments"])
            lines = [(f"{talks} talk{'s' if talks != 1 else ''} and {comments} comment{'s' if comments != 1 else ''}.", GREY)]
            if self.yours:
                lines.append(("It's brought along from C > PARTY, in any world that takes players' own. It starts there as a new "
                              "player does, and grows there.", GREY))
            else:
                cid = self.item_id or lib.slug(self.model.get("name", ""))
                lines.append((f"It comes along when someone's page in Create > Maps has the effect Someone joins, or from a script "
                              f"with {{\"do\": \"recruit\", \"who\": \"{cid}\"}}.", GREY))
        y = NOTES.y
        for text, color in lines:
            for line in wrap_text(self.tiny, text, NOTES.width - 10):
                if y + 19 > NOTES.bottom:
                    break
                self._text(surface, line, (NOTES.x, y), color, font=self.tiny)
                y += 19

    # --- Tabs ---

    def _rows_who(self):
        rows = [self._header("Looks and sounds")]
        writable = not self.place.read_only

        def look(surface, x, y):
            tip = "How it looks, in rooms and in battles."
            self._label(surface, x, y, "Look", tip)
            self._choice(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 146, 30), ("sprite",),
                         [(s, s) for s in self.choices.sprites], tip)
            self._button(surface, (PANEL.right - 132, y, 126, 30), "Library...", self._open_library,
                         "Pick a look with moving previews: the ones here, the game's, or a character's (copied here).",
                         enabled=writable)
        rows.append((ROW, look))
        rows.append(self._choice_row("Face", ("face",), [(None, "No face")] + [(f, f) for f in self.choices.faces],
                                     "The portrait beside what it says. A page can show another."))
        rows.append(self._choice_row("Voice", ("voice",), [(None, "The default voice"), ("", "Silent")] + [(v, v) for v in self.choices.voices],
                                     "The voice its letters make."))
        rows.append(self._buttons_row([
            ("Import a face...", lambda: self._import(PORTRAITS), "A PNG for a face (or drag one onto the window). Every face "
             "here can be picked for a page.", writable),
            ("Import a voice...", lambda: self._import(VOICE), "A WAV or OGG blip (or drag one onto the window).", writable)]))
        if self.yours:
            rows.append(self._note("Others on a server see and hear it like a character: its look, faces and voice are shared when "
                                   "it comes along."))
        return rows

    def _rows_stats(self):
        rows = [self._header("Starts with")]
        rows += [self._number_row(("start", key), key) for key in ("lv", "hp", "at", "df")]
        for slot, options in (("weapon", self.choices.weapons), ("armor", self.choices.armors)):
            rows.append(self._choice_row(slot.title(), ("start", slot), [(None, "Nothing")] + options, f"The {slot} it joins with."))
        own = isinstance(self.model.get("per_level"), dict)
        rows.append(self._header("Each LV adds"))

        def growth(surface, x, y):
            tip = "What it gains when its LV goes up: what players gain in this world, or amounts of its own."
            self._label(surface, x, y, "Grows", tip)
            self._cycle(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), own, {False: "As players do", True: "Its own way"},
                        lambda _d: self._set(("per_level",), None if own else self._usual_growth()), tip)
        rows.append((ROW, growth))
        if own:
            rows += [self._number_row(("per_level", key), f"more_{key}") for key in ("hp", "at", "df")]
        rows.append(self._note("Its LV goes up with the EXP its player's battles give. The levels are the world's (stats.json)."))
        return rows

    def _usual_growth(self):
        growth: Any = self.world.stat_rules().growth if self.world is not None else {}
        return {"hp": int(growth.get("max_hp", 0)), "at": int(growth.get("at", 0)), "df": int(growth.get("df", 0))}

    def _rows_battle(self):
        rows = []
        if self.yours:
            rows.append(self._header("Better and worse at", "than a new player"))
            rows += [self._number_row(("better", key), f"better_{key}") for key in ("hp", "at", "df")]
            rows.append(self._note("They even out: to be better at something, it's worse at something else."))
        rows.append(self._header("Abilities"))
        kinds = ([] if self.yours else [(None, "None: spells below")]) + list(KIND_NAMES.items())
        rows.append(self._choice_row("It's a", ("kind",), kinds, "Humans have the abilities of a SOUL, monsters have magic of two elements, "
                                                                "like characters."))
        kind = self.model.get("kind")
        if kind == "monster":
            for i, label in enumerate(("Element", "Second one")):
                def element(surface, x, y, at=i, its=label):
                    tip = "What its magic is made of. The first gives the stronger spell."
                    self._label(surface, x, y, its, tip)
                    options = [(e, n) for e, n in ELEMENT_NAMES.items() if e != self.model["elements"][1 - at]]
                    self._choice(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), ("elements", at), options, tip)
                rows.append((ROW, element))
        if kind:
            names = [ABILITIES[a].name for a in abilities_of(kind, "red", tuple(self.model["elements"])) if a in ABILITIES]
            rows.append(self._note("In battles: " + ", ".join(names) + "."))
        rows.append(self._toggle_row("Own moves", ("rogue",), "On: it picks its own moves in battles. Off: whoever plays it picks them.",
                                     default=False))
        rows += self._rows_attacks()
        if self.yours:
            return rows
        spells = self.model["spells"]
        rows.append(self._header("Spells", "up to 4 of the game's own"))
        for i in range(len(spells)):
            def spell(surface, x, y, n=i):
                options = [(s, name) for s, name in self.choices.spells if s == spells[n] or s not in spells]
                self._choice(surface, pygame.Rect(x, y, PANEL.width - 56, 30), ("spells", n), options, "Which spell.")
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(("spells",), n), "Take it away.",
                             enabled=not self.place.read_only)
            rows.append((ROW, spell))
        left = [s for s, _n in self.choices.spells if s not in spells]
        rows.append(self._buttons_row([("Add a spell", lambda: self._add(("spells",), left[0], 4), "A spell it can use (4 at most).",
                                        bool(left) and len(spells) < 4 and not self.place.read_only)]))
        return rows

    def _rows_attacks(self):
        """(20.5b) What it attacks with when players fight each other: patterns, dodged like any player's."""
        attacks, writable = self.model["attacks"], not self.place.read_only
        rows = [self._header("Attacks", "in fights between players, up to 4")]
        for i in range(len(attacks)):
            def attack(surface, x, y, n=i):
                options = [(a, name) for a, name in self.choices.attacks if a == attacks[n] or a not in attacks]
                if attacks[n] not in [a for a, _name in self.choices.attacks]:
                    options.insert(0, (attacks[n], f"{attacks[n].removeprefix('@')} (gone)"))
                self._choice(surface, pygame.Rect(x, y, PANEL.width - 56, 30), ("attacks", n), options, "Which bullets the other side dodges.")
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(("attacks",), n), "Take it away.",
                             enabled=writable)
            rows.append((ROW, attack))
        left = [a for a, _name in self.choices.attacks if a not in attacks]
        rows.append(self._buttons_row([("Add an attack", lambda: self._add(("attacks",), left[0], MAX_ATTACKS),
                                        "The bullets the other side dodges when it picks FIGHT.",
                                        bool(left) and len(attacks) < MAX_ATTACKS and writable)]))
        if not attacks:
            rows.append(self._note("With none picked, it has Rain and Aimed shots."))
        return rows

    def _rows_talk(self):
        most, pages_most = (MAX_OWN_TALKS, MAX_OWN_PAGES) if self.yours else (MAX_TALKS, placelib.MAX_PAGES)
        rows = [self._header("Talk", "Z on it: the first that fits is said")]
        if self.yours:
            rows = [self._header("Talk", "Z on it")]
        script, writable = self.model.get("talk"), not self.place.read_only
        talks = self.model["talks"]
        for t in range(len(talks)):
            def head(surface, x, y, which=t):
                self._text(surface, f"Talk {which + 1}", (x, y + 6), YELLOW)
                bx = PANEL.right - 156 if not self.yours else PANEL.right - 36
                buttons = [("Up", lambda: self._move_item(("talks",), which, -1), "Try it before the one above.", which > 0),
                           ("Down", lambda: self._move_item(("talks",), which, 1), "Try it after the one below.", which < len(talks) - 1),
                           ("x", lambda: self._remove(("talks",), which), "Remove this talk.", True)]
                for text, action, tip, enabled in buttons[2:] if self.yours else buttons:   # (an own one's LVs say which is first)
                    width = self._width(text) + 12
                    self._button(surface, (bx, y + 4, width, 30), text, action, tip, enabled=enabled and writable)
                    bx += width + 2
            rows.append((ROW + 4, head))
            if self.yours:
                rows.append(self._number_row(("talks", t, "from_lv"), "from_lv"))
            else:
                rows.append(self._condition_row(("talks", t, "if"), "It's said while this is so: a flag (! in front: while it isn't "
                                                                    "set). Empty: always."))
            pages = self._get(("talks", t, "pages")) or []
            for n in range(len(pages)):
                rows += self.page_rows(("talks", t, "pages"), n, len(pages))
            rows.append(self._buttons_row([("Add a page", lambda which=t: self._add(("talks", which, "pages"), {"text": "* ..."}, pages_most),
                                            "Another page in this talk.", len(pages) < pages_most and writable)]))
        rows.append(self._buttons_row([("Add a talk", lambda: self._add(("talks",), {"pages": [{"text": "* ..."}]}, most),
                                        f"Something else to say, at another time ({most} at most).", len(talks) < most and writable)]))
        if script:
            what = f"the script {script}" if isinstance(script, str) else "lines written by hand in its file"
            rows.append(self._note(f"When no talk here fits, it runs {what}."))
            rows.append(self._buttons_row([("Leave that out", lambda: self._set(("talk",), None),
                                            "Only the talks made here are said then.", writable)]))
        if self.staff:
            rows.append(self._note("What a page does (its effects) can change the story: a flag set here can be another talk's Only when."))
        return rows

    def _condition_row(self, path, tip):
        def draw(surface, x, y):
            self._label(surface, x, y, "Only when", tip)
            self._text_box(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), path, tip, limit=75, kind="condition")
        return ROW, draw

    def _rows_comments(self):
        most = MAX_OWN_COMMENTS if self.yours else MAX_COMMENTS
        rows = [self._header("Comments", "said now and then, over its head")]
        comments, writable = self.model["comments"], not self.place.read_only
        rooms = [("", "Any room")] + [(r, r) for r in self.offer.rooms]
        for c in range(len(comments)):
            def text(surface, x, y, n=c):
                self._text_box(surface, pygame.Rect(x, y, PANEL.width - 116, 30), ("comments", n, "text"), "What it says, in one line.",
                               limit=MAX_COMMENT)
                self._button(surface, (PANEL.right - 104, y, 64, 30), "Once", lambda: self._set(("comments", n, "once"),
                                                                                               not self._get(("comments", n, "once"))),
                             "On: it says this once and never again.", active=bool(self._get(("comments", n, "once"))), enabled=writable)
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(("comments",), n), "Remove it.",
                             enabled=writable)
            rows.append((ROW, text))
            if self.yours:
                continue
            where = comments[c]["room"]
            for r in range(len(where)):
                def room(surface, x, y, n=c, k=r):
                    self._label(surface, x + 20, y, "In" if k == 0 else "or in", "Where it says this.")
                    self._choice(surface, pygame.Rect(x + 80, y, 230, 30), ("comments", n, "room", k), rooms if k == 0 else rooms[1:],
                                 "The room it says this in.")
                    if k == len(self._get(("comments", n, "room"))) - 1 and self._get(("comments", n, "room", k)):
                        self._button(surface, (x + 316, y, 30, 30), "+", lambda: self._add(("comments", n, "room"), self.offer.rooms[0], 8),
                                     "Another room it says this in.", enabled=writable and bool(self.offer.rooms))
                    if k > 0:
                        self._button(surface, (x + 350, y, 30, 30), "x", lambda: self._remove(("comments", n, "room"), k),
                                     "Not in this room.", enabled=writable)
                rows.append((ROW, room))
            rows.append(self._condition_row(("comments", c, "if"), "It's only said while this is so: a flag (! in front: while it "
                                                                   "isn't set), or item:lamp. Empty: always."))
        rows.append(self._buttons_row([("Add a comment", self._new_comment, f"Something it says by itself ({most} at most).",
                                        len(comments) < most and writable)]))
        rows.append(self._note("Comments about a room come first there." if not self.yours else
                               "{player} becomes the name of the player it's with, in talks too."))
        return rows

    def _new_comment(self):
        index = self._add(("comments",), {"text": "", "room": [""]}, MAX_OWN_COMMENTS if self.yours else MAX_COMMENTS)
        if index is not None:
            self._start_typing(("comments", index, "text"), limit=MAX_COMMENT)

    def _rows_story(self):
        return [self._header("Leaving and coming back"),
                self._choice_row("Comes back", ("back",), list(BACK_NAMES.items()), "What it has when the story brings it back (a script "
                                 "can say otherwise, and so can a server).", default="kept"),
                self._note("What it wears goes back to the player when it leaves, except with As they left."),
                self._header("In a party"),
                self._toggle_row("Twice", ("twice",), "On: when two players in a party both have it, both show theirs. Off: one does "
                                 "(a server can say otherwise).", default=False),
                self._note("Players' progress knows a companion by its file's name, so giving it another name here is safe.")]


def _normal(place, data):
    """A companion's JSON ready to edit: checked, with its lists there."""
    out = lib.clean(lib.fit(place, data if isinstance(data, dict) else {}))
    out.setdefault("sprite", "player")
    for key, empty in (("start", {}), ("better", {}), ("spells", []), ("attacks", []), ("talks", []), ("comments", [])):
        out.setdefault(key, empty)
    out["elements"] = list(lib.clean_elements(out.get("elements")))
    for comment in out["comments"]:
        rooms = comment.get("room")
        comment["room"] = [rooms] if isinstance(rooms, str) else rooms or [""]
    return out
