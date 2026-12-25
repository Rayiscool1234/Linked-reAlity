"""The battle editor (step 16b): make and change a world's battles, see them, and fight them.

    editor = BattleEditor(font, small)
    editor.open(place, battle_id, data, ask=ask, on_exit=on_exit, saved=None, parties=[...],
                on_fight=..., pick_png=...)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt);  a file dropped on the window: editor.drop(path)

place: a battlelib place (one of your worlds). ask(question, [(label, action), ...]) shows a
question. on_exit(battle_id) runs when it closes (the id it was saved as, or None).
on_fight(model, you, invincible) starts a test battle; the game calls editor.back()
afterwards. parties: [(key, label)] for who "you" are in it. pick_png(): a PNG from a file
dialog, or None.

The screen: a top bar (name; Undo, Redo, Save, Back), a preview on the left laid out as the
battle screen lays it out (its background, you and its allies on the left, its enemies on
the right, its intro in the text box), under it who you are and Invincible for "Fight it
now", and notes on how the fight is likely to go; on the right the settings in tabs:
Enemies (1 to 3), Allies (up to 2) and Settings (intro, music, background, fleeing, Game
Over). A PNG dropped on the window becomes a background (backgrounds/ in the world).

Everything you change is kept in `model`, the battle's JSON as battle.py reads it;
battlelib.clean() tidies it for saving. The form itself is formeditor.FormEditor.
"""
import copy
import time
from typing import Any

import pygame

import battlelib as lib
from battle import MAX_ALLIES, MAX_ENEMIES, MAX_TEXT, SPELLS, BattleBook
from editorkit import DARK, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from paths import FONTS_DIR
from spritelib import SpriteLibrary
from transitions import DEFAULTS as DEFAULT_TRANSITIONS
from sprites import load_look, placeholder_sheet
from textmarkup import parse as parse_markup
from ui import GREY, WHITE, YELLOW, fit_text, wrap_text
from worlds import World, WorldError, read_manifest

TOP = pygame.Rect(0, 0, 1280, 50)
STAGE = pygame.Rect(0, 51, 766, 356)
SCENE = (1280, 380)                          # the battle screen's top part, drawn small in STAGE
BOX = pygame.Rect(14, 414, 738, 112)
STRIP_Y = 536
NOTES = pygame.Rect(14, 578, 738, 136)
PANEL = pygame.Rect(776, 56, 498, 658)
DRAFT_EVERY = 60.0
TABS = ("Enemies", "Allies", "Settings")
TAB_HELP = {"Enemies": "Who you fight: 1 to 3 of the world's enemies.",
            "Allies": "Up to 2 allies who fight beside you.",
            "Settings": "Its intro, music, background, whether you can run or get a Game Over, and how it starts and "
                        "ends."}
NUMBERS = {
    "ally_hp": ("HP", 1, 99999, 1, True, None, "The ally's HP (they're knocked down at 0, and get back up a little "
                                               "each turn)."),
    "ally_at": ("AT", -999, 9999, 1, True, None, "How hard the ally hits with FIGHT."),
    "ally_df": ("DF", -999, 9999, 1, True, None, "How much the ally shrugs off hits."),
}
NUMBER_START = {"ally_hp": 30, "ally_at": 8, "ally_df": 2}


class _Files:
    check_name, save, save_draft, drop_draft, clean = (staticmethod(lib.check_name), staticmethod(lib.save_battle),
                                                       staticmethod(lib.save_draft), staticmethod(lib.drop_draft),
                                                       staticmethod(lib.clean))


FILES = _Files()


class BattleEditor(FormEditor):
    flash_area = STAGE
    NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL = NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL
    TEXT_LIMIT = MAX_TEXT
    NOUN = "battle"
    ask: Any
    on_exit: Any
    on_fight: Any
    parties: list
    party: str
    invincible: bool
    history: Any
    scroll: dict
    time: float
    last_draft: float
    world: Any

    @property
    def battle_id(self):
        return self.item_id

    @battle_id.setter
    def battle_id(self, value):
        self.item_id = value

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}
        self.place = None
        self.pick_png = None
        self.library = SpriteLibrary(font, small)   # (16c: an ally's Library...)

    def _files(self) -> Any:
        return FILES

    # --- Opening and closing ---

    def open(self, place, battle_id, data, ask, on_exit, saved=None, parties=(("default", "Default (LV 1)"),),
             on_fight=None, pick_png=None):
        self.place, self.battle_id = place, battle_id
        self.ask, self.on_exit, self.on_fight, self.pick_png = ask, on_exit, on_fight, pick_png
        self.parties = list(parties) or [("default", "Default (LV 1)")]
        self.party = self.parties[0][0]
        self.invincible = False
        self.model = _normal(data, battle_id)
        self.saved = _normal(saved, battle_id) if saved is not None else \
            (copy.deepcopy(self.model) if battle_id else None)
        self.history = History(self.model)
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
        self._load_world()
        self.visible = True
        self._changed(commit=False)

    def _load_world(self):
        root = self.place.world_root
        try:
            self.world = World(read_manifest(root, self.place.read_only))
        except WorldError:
            self.world = None
        self.book = BattleBook(root)
        self.offer = lib.choices(self.place, self.book)
        state: Any = self.world.new_state() if self.world is not None else None
        self.you = ({"name": "You", "hp": state.stats["max_hp"], "at": state.stat("at"), "df": state.stat("df")}
                    if state is not None else {"name": "You", "hp": 20, "at": 10, "df": 10})
        self.world_game_over = self.book.settings.game_over
        self.backgrounds = {}

    def back(self):
        """After a test battle: as it was."""
        self.away = False
        self.visible = True
        self._load_world()
        self._changed(commit=False)

    def fight(self):
        self._stop_typing()
        if self.on_fight is None:
            return
        if not self.enemies:
            self._flash("Pick an enemy first (Enemies tab).", RED)
            return
        self.away = True
        self.visible = False
        self.on_fight(copy.deepcopy(self.model), self.party, self.invincible)

    # --- Changes ---

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)
        battle, problems = self.book.battle_from_data(self.battle_id or lib.slug(self.model.get("name", "")),
                                                      lib.clean(self.model))
        self.battle = battle
        self.problems = [p.replace("battle: ", "", 1) for p in problems]
        self.enemies = [self.book.enemies[e] for e in (battle.enemies if battle else []) if e in self.book.enemies]
        party = [self.you] + [{"name": a.name, "hp": a.hp, "at": a.at, "df": a.df} for a in (battle.party if battle else [])]
        self.notes = lib.balance(battle, self.enemies, party) if battle else [(True, "It has no enemies (pick 1 to 3).")]

    def undo(self):
        if self.history.can_undo:
            self.model = self.history.undo()
            self._changed(commit=False)

    def redo(self):
        if self.history.can_redo:
            self.model = self.history.redo()
            self._changed(commit=False)

    def _after_save(self):
        self.book = BattleBook(self.place.world_root)
        return (f" Still to fix: {self.problems[0]}", True) if self.problems else ("", False)

    # --- Backgrounds ---

    def drop(self, path):
        """A PNG dropped on the window becomes one of the world's backgrounds, and this one's
        (or, with the sprite library open, goes to its sheet importer)."""
        if self.library.visible:
            self.library.drop(path)
        elif str(path).lower().endswith(".png"):
            self._import_background(path)
        else:
            self._flash("Drop a PNG here to use it as the background.", GREY)

    def import_background(self):
        """Settings > Import a picture (a file dialog, if dialogs work)."""
        if self.pick_png is None:
            self._flash("Drag a PNG onto this window to use it as the background.", GREY)
            return
        path = self.pick_png()
        if path is not None:
            self._import_background(path)

    def _import_background(self, path):
        self._stop_typing()
        name, exists = lib.background_name(self.place, path)

        def go():
            try:
                lib.import_background(self.place, path, name)
            except ValueError as err:
                self._flash(str(err), RED)
                return
            self.backgrounds.pop(name, None)
            self._load_world()
            self._set(("background",), name)
            self._flash(f"Added backgrounds/{name}.png to {self.place.name} and set it as the background.", OK)
        if exists:
            self.ask(f"{self.place.name} already has a background called {name}. Replace it?",
                     [("Replace", go), ("Cancel", None)])
        else:
            go()

    def _background(self, name) -> Any:
        """A background, drawn the battle screen's size (None: the grid)."""
        if not name or self.world is None:
            return None
        if name not in self.backgrounds:
            path = self.world.root / "backgrounds" / f"{name}.png"
            try:
                image = pygame.transform.scale(pygame.image.load(str(path)), SCENE)
            except (pygame.error, OSError, FileNotFoundError):
                image = None
            self.backgrounds[name] = image
        return self.backgrounds[name]

    # --- Each frame, input ---

    def update(self, dt, keys):
        if self.library.visible:
            self.library.update(dt, keys)
            return
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            lib.save_draft(self.place, self.battle_id, self.model)
        self._hover(dt)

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
                if shift:
                    self.redo()
                else:
                    self.undo()
            elif ctrl and evt.key == pygame.K_y:
                self.redo()
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEWHEEL and PANEL.collidepoint(pygame.mouse.get_pos()):
            tab = TABS[self.tab]
            self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)

    # --- Drawing ---

    def draw(self, surface):
        if self.library.visible:
            self.library.draw(surface)
            return
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_stage(surface)
        self._draw_box(surface)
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
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Save", self.save, not self.place.read_only, "Save it (Ctrl+S)."),
                   ("Back", self.leave, True, "Back to the battle list (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",),
                       "The battle's name, for you (players never see it); its file name comes from it.",
                       limit=lib.MAX_NAME)
        where = f"{self.place.name}: battles/{self.battle_id}.json" if self.battle_id else \
            f"{self.place.name}: not saved yet"
        if self.dirty and self.battle_id:
            where += " (changed)"
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)

    def _draw_stage(self, surface):
        """The battle as the battle screen lays it out, drawn smaller."""
        scene = pygame.Surface(SCENE)
        background = self._background(self.model.get("background"))
        if background is not None:
            scene.blit(background, (0, 0))
        else:
            scene.fill((10, 4, 22))
            shift = int(self.time * 18) % 40
            for x in range(-40 + shift, SCENE[0], 40):
                scene.fill((48, 22, 72), (x, 0, 2, SCENE[1]))
            for y in range(-40 + shift, SCENE[1], 40):
                scene.fill((48, 22, 72), (0, y, SCENE[0], 2))
        party = [load_look("player")[0]] + [self._sheet(a.sprite) for a in (self.battle.party if self.battle else [])]
        for index, sheet in enumerate(party):   # (battlescreen.BattleScreen._member_spot)
            self._blit(scene, sheet or placeholder_sheet(), "right", 3, (230 - index * 30, 170 + index * 95))
        count = len(self.enemies)
        for index, enemy in enumerate(self.enemies):   # (battlescreen.BattleScreen._foe_spot)
            spot = (1030 + (index % 2) * 40, 200 - (count - 1) * 55 + index * 110)
            self._blit(scene, self._sheet(enemy.sprite) or placeholder_sheet(), "left", enemy.scale, spot)
        width = STAGE.width
        height = round(SCENE[1] * width / SCENE[0])
        small = pygame.transform.scale(scene, (width, height))
        top = STAGE.y + (STAGE.height - height) // 2
        surface.fill((0, 0, 0), STAGE)
        surface.blit(small, (STAGE.x, top))
        self.scene_rect = pygame.Rect(STAGE.x, top, width, height)
        label = "Preview" + ("" if background is not None or not self.model.get("background")
                             else f": background '{self.model['background']}' not found")
        self._text(surface, label, (STAGE.x + 10, STAGE.y + 8), GREY, font=self.tiny)
        names = ", ".join(e.name for e in self.enemies) or "no enemies yet"
        self._text(surface, fit_text(self.tiny, f"You{', ' + ', '.join(a.name for a in self.battle.party) if self.battle and self.battle.party else ''}"
                                     f"  vs  {names}", STAGE.width - 20),
                   (STAGE.x + 10, top + height + 8), GREY, font=self.tiny)

    def _sheet(self, name):
        return self.world.sheet(name)[0] if name and self.world is not None else None

    def _blit(self, scene, sheet, facing, scale, spot):
        frame = sheet.frame("idle", facing, self.time)
        image = pygame.transform.scale(frame.image, (frame.image.get_width() * scale, frame.image.get_height() * scale))
        ox, oy = frame.origin
        scene.blit(image, (spot[0] - ox * scale, spot[1] - oy * scale))

    def _draw_box(self, surface):
        pygame.draw.rect(surface, (0, 0, 0), BOX)
        pygame.draw.rect(surface, WHITE, BOX, width=3)
        text = self.shown[1] if self.shown is not None else self.model.get("intro")
        if not text:
            first = next((e.intro for e in self.enemies if e.intro), "")
            text = first or (f"* {self.enemies[0].name} draws near!" if self.enemies else "")
        lines = []
        for paragraph in _plain(text).split("\n"):
            lines += wrap_text(self.font, paragraph, BOX.width - 60)
        for i, line in enumerate(lines[:3]):
            self._text(surface, line, (BOX.x + 30, BOX.y + 12 + i * 32), WHITE, font=self.font)
        self.hot.append(Hot(BOX, None, "The text box shows the battle's intro (or its first enemy's, when it has "
                                       "none)."))

    def _draw_strip(self, surface):
        y = STRIP_Y
        w = self._text(surface, "You", (14, y + 2), GREY)
        tip = "Who you are in Fight it now: a default LV 1 character, or one of yours with their stats in this world."
        self.hot.append(Hot((14, y, w, 30), None, tip))
        keys = [k for k, _l in self.parties]
        self._cycle(surface, pygame.Rect(14 + w + 10, y, 300, 30), self.party, dict(self.parties),
                    lambda d: setattr(self, "party", keys[(keys.index(self.party) + d) % len(keys)]), tip)
        x = 14 + w + 10 + 300 + 18
        w = self._text(surface, "Invincible", (x, y + 2), GREY)
        tip = "On: bullets do no damage in Fight it now, so you can see every attack."
        self.hot.append(Hot((x, y, w, 30), None, tip))
        self._button(surface, (x + w + 8, y, 60, 30), "On" if self.invincible else "Off",
                     lambda: setattr(self, "invincible", not self.invincible), tip, active=self.invincible)
        self._button(surface, (NOTES.right - 168, y - 2, 168, 34), "Fight it now", self.fight,
                     "A real battle, as it is now, with its allies (nothing is saved). Back here afterwards.",
                     enabled=self.on_fight is not None)

    def _draw_notes(self, surface):
        lines = [(p, RED) for p in self.problems] + [(t, WARN if w else GREY) for w, t in self.notes]
        y = NOTES.y
        for text, color in lines:
            for line in wrap_text(self.tiny, text, NOTES.width - 10):
                if y + 19 > NOTES.bottom:
                    break
                self._text(surface, line, (NOTES.x, y), color, font=self.tiny)
                y += 19
        self.notes_shown = [t for t, _c in lines]

    # The tabs

    def _rows_enemies(self):
        rows = [self._header("Enemies", f"1 to {MAX_ENEMIES}, fought together")]
        enemies = self.model["enemies"]
        options = self.offer.enemies
        names = dict(options)
        for i, enemy_id in enumerate(enemies):
            def draw(surface, x, y, n=i):
                self._choice(surface, pygame.Rect(x, y, 300, 30), ("enemies", n), options,
                             "Which of the world's enemies (Create > Enemies makes them).")
                bx = x + 310
                for text, action, tip, enabled in (
                        ("Up", lambda: self._move_item(("enemies",), n, -1), "Move it up (it stands higher).", n > 0),
                        ("Down", lambda: self._move_item(("enemies",), n, 1), "Move it down.", n < len(enemies) - 1),
                        ("x", lambda: self._remove(("enemies",), n), "Take it out of the battle.", True)):
                    width = self._width(text) + 12
                    self._button(surface, (bx, y, width, 30), text, action, tip, enabled=enabled)
                    bx += width + 2
            rows.append((self.ROW, draw))
        missing = [e for e in enemies if e not in names]
        if missing:
            rows.append(self._note(f"Not in this world's enemies: {', '.join(missing)}.", RED))
        if not options:
            rows.append(self._note("This world has no enemies yet: make some in Create > Enemies."))
        else:
            rows.append(self._buttons_row([("Add an enemy", lambda: self._add(("enemies",), options[0][0], MAX_ENEMIES),
                                            f"Another enemy ({MAX_ENEMIES} at most). Several attack together, "
                                            "each a little gentler.", len(enemies) < MAX_ENEMIES)]))
        rows.append(self._note("Each enemy's look, attacks and words are set in Create > Enemies. The same enemy "
                               "can be in it more than once."))
        return rows

    def _ally_look_row(self, i, looks):
        """An ally's look: < one of the world's > and Library... (16c)."""
        path = ("party", i, "sprite")

        def draw(surface, x, y):
            tip = "How they look: one of the world's sprites."
            self._label(surface, x, y, "Look", tip)
            self._choice(surface, pygame.Rect(x + self.LABEL_W, y, self.PANEL.width - self.LABEL_W - 108, 30), path,
                         looks, tip)
            self._button(surface, (self.PANEL.right - 96, y, 90, 30), "Library...", lambda: self._open_library(path),
                         "Pick their look with moving previews: the world's, the game's, or one of yours (copied "
                         "into the world).", enabled=not self.place.read_only)
        return self.ROW, draw

    def _open_library(self, path):
        self._stop_typing()

        def picked(name):
            if not name:
                return
            self._load_world()   # (one of yours may have just been copied into the world)
            self._set(path, name)
            self._flash(f"The ally looks like {name} now.", OK)
        self.library.open(self.place.world_root, picked, current=self._get(path), ask=self.ask,
                          pick_png=self.pick_png, read_only=self.place.read_only)

    def _rows_allies(self):
        rows = [self._header("Allies", f"up to {MAX_ALLIES}, beside you")]
        allies = self.model["party"]
        looks = [(None, "None (a placeholder)")] + [(s, s) for s in self.offer.sprites]
        for i, _ally in enumerate(allies):
            def head(surface, x, y, n=i):
                self._text(surface, f"Ally {n + 1}", (x, y + 6), YELLOW)
                bx = x + PANEL.width - 156
                for text, action, tip, enabled in (
                        ("Up", lambda: self._move_item(("party",), n, -1), "Move them up.", n > 0),
                        ("Down", lambda: self._move_item(("party",), n, 1), "Move them down.", n < len(allies) - 1),
                        ("x", lambda: self._remove(("party",), n), "Take this ally out.", True)):
                    width = self._width(text) + 12
                    self._button(surface, (bx, y + 4, width, 30), text, action, tip, enabled=enabled)
                    bx += width + 2
            rows.append((self.ROW + 4, head))
            rows.append(self._text_row("Name", ("party", i, "name"), "The ally's name in the battle.", preview=None))
            rows.append(self._ally_look_row(i, looks))
            for key in ("hp", "at", "df"):
                rows.append(self._number_row(("party", i, key), f"ally_{key}"))

            def spells(surface, x, y, n=i):
                self._label(surface, x, y, "Spells", "The spells they can cast with MAGIC (TP comes from everyone's "
                                                     "grazes and DEFEND).")
                bx = x + self.LABEL_W
                chosen = self._get(("party", n, "spells")) or []
                for spell_id, spell in SPELLS.items():
                    width = self._width(spell.name) + 12
                    if bx + width > PANEL.right - 4:
                        bx, y = x + self.LABEL_W, y + 32
                    self._button(surface, (bx, y, width, 30), spell.name, lambda s=spell_id: self._toggle_spell(n, s),
                                 f"{spell.name}: {spell.description} ({spell.tp}% TP)", active=spell_id in chosen)
                    bx += width + 4
            rows.append((self.ROW + 32, spells))
            rows.append(self._toggle_row("On its own", ("party", i, "rogue"),
                                         "On: they attack by themselves each turn (like early Susie); off: you "
                                         "pick what they do.", default=False))
        rows.append(self._buttons_row([("Add an ally", lambda: self._add(("party",), dict(lib.NEW_ALLY), MAX_ALLIES),
                                        f"Someone to fight beside you ({MAX_ALLIES} at most).",
                                        len(allies) < MAX_ALLIES)]))
        if not allies:
            rows.append(self._note("No allies: you fight alone (in co-op, other players can join in)."))
        return rows

    def _toggle_spell(self, i, spell_id):
        spells = list(self._get(("party", i, "spells")) or [])
        if spell_id in spells:
            spells.remove(spell_id)
        else:
            spells.append(spell_id)
        self._set(("party", i, "spells"), spells or None)

    def _rows_settings(self):
        rows = [self._header("Settings"),
                self._text_row("Intro", ("intro",), "What it says when the battle starts. Left empty, it's the "
                                                    "first enemy's intro.")]
        music = [(None, "Its enemies' own")] + [(n, n + ("" if w else " (game)")) for n, w in self.offer.music]
        rows.append(self._choice_row("Music", ("music",), music, "The battle's music (the world's music/, or the "
                                                                 "game's). None: an enemy's own, else the game's battle music."))
        backgrounds = [(None, "None (the grid)")] + [(n, n) for n in self.offer.backgrounds]
        rows.append(self._choice_row("Background", ("background",), backgrounds,
                                     "A picture behind the battle (the world's backgrounds/), drawn 1280x380."))
        rows.append(self._buttons_row([("Import a picture...", self.import_background,
                                        "Add a PNG to the world's backgrounds/ and use it here. (You can also drag a "
                                        "PNG onto the window.)", not self.place.read_only)]))
        rows.append(self._toggle_row("Can run away", ("flee",), "Off: SPARE has no Flee in this battle.", default=True))
        for key, label, moment, tip in (   # (19b)
                ("start_transition", "Starts with", "battle_start", "How the screen changes as it starts: the party "
                                                                    "jumping in, the heart flashing, or any transition."),
                ("end_transition", "Ends with", "battle_end", "How the screen changes back to the room when it's over.")):
            world = self.world.transition_default(moment) if self.world is not None else DEFAULT_TRANSITIONS[moment]
            titles = dict(self.offer.transitions)
            options = [(None, f"The world's ({titles.get(world, world)})")] + list(self.offer.transitions)
            rows.append(self._choice_row(label, (key,), options, tip + " The world's: its manifest's \"transitions\"."))
        world = "Yes" if self.world_game_over else "No"
        options = [(None, f"The world's ({world})"), (True, "Yes: Game Over"), (False, "No: 'You lose'")]
        rows.append(self._choice_row("Game Over", ("game_over",), options,
                                     "Whether losing here is a Game Over (the heart shatters), or 'You lose' (some "
                                     "money and EXP, and you're back with a little HP). A server's rules come first."))
        return rows


def _normal(data, battle_id=None):
    """A battle's JSON ready to edit: a copy, with its name (from the file's, if it has
    none) and its lists there."""
    model: Any = copy.deepcopy(data) if isinstance(data, dict) else {}
    if not (isinstance(model.get("name"), str) and model["name"].strip()):
        model["name"] = battle_id.replace("_", " ").title() if battle_id else "New battle"
    model["enemies"] = [e for e in model.get("enemies") or [] if isinstance(e, str)]
    model["party"] = [a for a in model.get("party") or [] if isinstance(a, dict)]
    return model


def _plain(text):
    return "".join(g.char for g in parse_markup(text or "")[0])
