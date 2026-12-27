"""The enemy editor (step 16a): make and change a world's enemies, see them, and fight them.

    editor = EnemyEditor(font, small)
    editor.open(place, enemy_id, data, ask=ask, on_exit=on_exit, saved=None, parties=[...],
                on_fight=..., on_pattern=..., play=...)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt);  a file dropped on the window: editor.drop(path)

place: an enemylib place (one of your worlds). ask(question, [(label, action), ...]) shows a
question (the last choice is what Escape does). on_exit(enemy_id) runs when it closes (the
id it was saved as, or None). on_fight(model, party, invincible) starts a test battle, and
the game calls editor.back() afterwards. on_pattern("edit", pattern_id) / ("new", None)
opens the pattern editor; the game calls editor.back(pattern_id, added) when it's done.
play(path or name) plays a sound. parties: [(key, label)] to fight with.

The screen: a top bar (name; Undo, Redo, Save, Back), a live preview on the left (the enemy
at its size, animating, with the line being edited in its text box or bubble), under it
the party and Invincible for "Fight it now", and the balance notes; on the right the
settings in tabs: Stats (with drops), Look (with sounds and music), Attacks, Words and ACTs.
An attack's Preview plays it in the preview with your heart (arrow keys).

Everything you change is kept in `model`, the enemy's JSON as battle.py reads it;
enemylib.clean() tidies it for saving (leaving out what's the default).
"""
import copy
import math
import threading
import time
from typing import Any

import pygame

from abilities import DAMAGE_ELEMENTS, ELEMENT_COLOURS, ELEMENT_NAMES
from battle import MAX_ACTS, MAX_DROPS, MAX_EFFECTS, MAX_LINES, MAX_TEXT, BattleBook
from battlescreen import _fire, _move
import souldraw   # (19a)
from bullets import Wave
from editorkit import DARK, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from enemybalance import balance, bullet_peak, limit_warning, strength_of
from enemylib import MAX_NAME, check_name, choices, clean, save_draft, drop_draft, save_enemy, slug
from formeditor import FormEditor
from paths import FONTS_DIR
from sheetimport import SheetImporter
from spritelib import SpriteLibrary
from sprites import placeholder_sheet
from textmarkup import parse as parse_markup
from ui import GREY, WHITE, YELLOW, fit_text, wrap_text
from worlds import World, WorldError, read_manifest

# --- Where things are (the window is 1280x720) ---
TOP = pygame.Rect(0, 0, 1280, 50)
STAGE = pygame.Rect(0, 51, 766, 356)        # the battle preview
FEET = (300, 318)                           # where the enemy stands in it
BOX = pygame.Rect(14, 414, 738, 112)        # its text box
STRIP_Y = 536                               # party, Invincible, Fight it now
NOTES = pygame.Rect(14, 578, 738, 136)      # problems and balance notes
PANEL = pygame.Rect(776, 56, 498, 658)      # the tabs
TABS = ("Stats", "Look", "Attacks", "Words", "ACTs")
ROW = 36
TAB_HELP = {"Stats": "HP, AT, DF, rewards, elements, mercy and drops.", "Look": "Its sprite, size and animations; its sounds "
            "and music.", "Attacks": "The patterns it attacks with.", "Words": "What it and the battle say.",
            "ACTs": "What you can ACT on it, and what each does."}
LABEL_W = 170
DRAFT_EVERY = 60.0

ANIMATIONS = ("idle", "hurt", "spared", "defeated", "attack")
ORDERS = [("random", "Random"), ("order", "One after another"), ("hp", "By HP (last it can use)")]
EFFECT_KINDS = [("flag", "Set a flag"), ("give", "Give an item"), ("take", "Take an item"), ("heal", "Heal"),
                ("mercy", "Mercy for all")]
EFFECT_START = {"flag": "", "give": None, "take": None, "heal": 10, "mercy": 20}

# Numbers: label, lowest, highest, step, whole, word for "not set", help
NUMBERS = {
    "hp": ("HP", 1, 99999, 1, True, None, "How much damage it takes to defeat it."),
    "attack": ("AT", 0, 9999, 1, True, None,
               "How much HP a hit from its bullets takes (a little less with high DF). Its attacks also get faster "
               "and busier with it, unless an attack sets its own strength."),
    "defense": ("DF", -999, 9999, 1, True, None, "Taken off every hit it gets (a FIGHT always does at least 1)."),
    "exp": ("EXP", 0, 99999, 1, True, None, "EXP for defeating it (sparing it gives none)."),
    "money": ("Money", 0, 99999, 1, True, None, "Money for defeating or sparing it."),
    "spare_at": ("Mercy needed", 1, 100, 5, True, None,
                 "How much mercy (from ACTs) it needs before SPARE works (100 is all of it)."),
    "scale": ("Size", 1, 8, 1, True, None, "How many times bigger than its sprite it's drawn in battles."),
    "chance": ("Chance", 1, 100, 5, True, None, "The chance (%) it drops this when it's defeated."),
    "act_mercy": ("Mercy", -100, 100, 5, True, None, "Mercy this ACT gives (below 0 takes some away)."),
    "act_tired": ("TIRED", -100, 100, 5, True, None, "How much more TIRED this ACT makes it (at 100% its attacks are "
                  "weaker and Pacify spares it; below 0 wakes it up a little)."),
    "strength": ("Strength", 0.3, 4, 0.1, False, "auto",
                 "How strong this attack is: faster bullets, more often (1 is normal). 'auto' comes from its AT; "
                 "press - past the lowest to get 'auto' back."),
    "below": ("Only below", 1, 100, 5, True, "always",
              "Only once its HP is at or under this %. 'always': it can use it from the start. "
              "Press - past the lowest for 'always'."),
    "low_below": ("Below", 1, 99, 5, True, "off",
                  "At or under this % of its HP, the low-HP lines and flavor below take over from the usual ones. "
                  "'off': none. Press - past the lowest for 'off'."),
    "heal": ("HP", 1, 9999, 5, True, None, "How much it heals whoever ACTed."),
    "effect_mercy": ("Mercy", -100, 100, 5, True, None, "Mercy added to every enemy in the battle (below 0 takes some away)."),
}
NUMBER_START = {"strength": 1.0, "below": 50, "low_below": 30, "act_mercy": 0, "act_tired": 0, "chance": 30, "heal": 10,
                "effect_mercy": 20}
DEFAULTS = {"hp": 30, "attack": 5, "defense": 0, "exp": 5, "money": 5, "spare_at": 100, "scale": 3,
            "spareable": True, "attack_order": "random"}
TEXTS = {
    "name": "The enemy's name, as battles show it (its file name comes from it). Click to change it.",
    "intro": "What the battle says when it starts (unless the battle has its own intro).",
    "check": "What ACT > Check says. Left empty, it shows its name, AT and DF.",
    "spared": "What's said when it's spared.",
    "defeated": "What's said when it's defeated.",
    "flavor": "One of these shows each turn, under the commands (Deltarune's grey line).",
    "lines": "What it says in a bubble before it attacks (one each turn, at random).",
    "low_lines": "Its lines once its HP is low.",
    "low_flavor": "The flavor once its HP is low.",
    "act_name": "The ACT's name in the ACT list (Check is always there too).",
    "act_text": "What's said when you do it.",
    "flag": "The flag it sets (true), for scripts to check: letters, numbers, - and _.",
}


class _Files:
    """What the form editor saves with (enemylib)."""
    check_name, save, save_draft, drop_draft, clean = (staticmethod(check_name), staticmethod(save_enemy),
                                                       staticmethod(save_draft), staticmethod(drop_draft),
                                                       staticmethod(clean))


FILES = _Files()


class EnemyEditor(FormEditor):
    flash_area = STAGE
    NUMBERS, DEFAULTS, NUMBER_START, TABS, TAB_HELP = NUMBERS, DEFAULTS, NUMBER_START, TABS, TAB_HELP
    PANEL, LABEL_W, ROW, TEXT_LIMIT, LIST_LIMIT = PANEL, LABEL_W, ROW, MAX_TEXT, MAX_LINES
    ask: Any
    on_exit: Any
    on_fight: Any
    on_pattern: Any
    play: Any
    parties: list
    party: str
    invincible: bool
    history: Any
    scroll: dict
    animation: str
    anim_time: float
    preview: Any
    last_draft: float
    peaks: dict
    peak_job: Any
    add_pattern: Any
    world: Any

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.visible = False
        self.away = False           # in the pattern editor, or a test battle: come back with back()
        self.hot = []
        self.importer = SheetImporter(font, small)
        self.library = SpriteLibrary(font, small)   # (16c: Look > Library...)
        self.model = {}
        self.place = None

    # --- Opening and closing ---

    def open(self, place, enemy_id, data, ask, on_exit, saved=None, parties=(("default", "Default (LV 1)"),),
             on_fight=None, on_pattern=None, play=None):
        """Edit `data` (an enemy's JSON) in `place`. enemy_id: its file's id, or None for a new
        one. saved: what's saved now, when `data` is a draft being brought back."""
        self.place, self.enemy_id = place, enemy_id
        self.ask, self.on_exit = ask, on_exit
        self.on_fight, self.on_pattern, self.play = on_fight, on_pattern, play or (lambda _sound: None)
        self.parties = list(parties) or [("default", "Default (LV 1)")]
        self.party = self.parties[0][0]
        self.invincible = False
        self.model = _normal(data)
        self.saved = _normal(saved) if saved is not None else (copy.deepcopy(self.model) if enemy_id else None)
        self.history = History(self.model)
        self.tab = 0
        self.scroll = {t: 0 for t in TABS}
        self.typing = None
        self.shown = None             # ("box" or "bubble", text): the line in the preview
        self.animation = "idle"
        self.anim_time = 0.0
        self.preview = None           # an attack playing: {"wave", "hits", "name"}
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.world_warned = False
        self.peaks, self.peak_job = {}, None
        self.add_pattern = None
        self.away = False
        self._load_world()
        self.visible = True
        self._changed(commit=False)

    def _load_world(self):
        """What the world has: its sprites, items, patterns, sounds (read again after the
        pattern editor or the sheet importer changed it)."""
        root = self.place.world_root
        try:
            self.world = World(read_manifest(root, self.place.read_only))
        except WorldError:
            self.world = None
        self.book = BattleBook(root)
        self.offer = choices(self.place)
        state: Any = self.world.new_state() if self.world is not None else None
        self.start = ({"at": state.stat("at"), "df": state.stat("df"), "max_hp": state.stats["max_hp"]}
                      if state is not None else {"at": 10, "df": 10, "max_hp": 20})
        patterns = [p[0] for p in self.offer.patterns]
        if self.add_pattern not in patterns:
            self.add_pattern = patterns[0] if patterns else None

    def close(self):
        self._stop_typing(commit=False)
        self.visible = False
        self.preview = None

    @property
    def enemy_id(self):
        return self.item_id

    @enemy_id.setter
    def enemy_id(self, value):
        self.item_id = value
    NOUN = "enemy"

    def _files(self) -> Any:
        return FILES

    def _before_leave(self):
        if self.preview is not None:   # (Back or Escape stops a preview first)
            self._stop_preview()
            return True
        return False

    def _after_save(self):
        self.book = BattleBook(self.place.world_root)
        problems = self.problems
        return f" Still to fix: {problems[0]}" if problems else "", bool(problems)

    # --- Coming back from the pattern editor or a test battle ---

    def back(self, pattern_id=None, added=False):
        """The game calls this after a test battle, or after the pattern editor (pattern_id:
        what was saved; added: a New pattern, which goes straight into its attacks)."""
        self.away = False
        self.visible = True
        self._load_world()
        if added and pattern_id:
            if len(self.model["attacks"]) >= 12:
                self._flash("It has 12 attacks already: remove one, then add the new pattern.", RED)
            else:
                self.model["attacks"].append({"pattern": pattern_id})
                self._changed()
                self._flash(f"Added {self._pattern_name(pattern_id)} to its attacks.", OK)
        else:
            self._changed(commit=False)
        self.peaks = {}

    def fight(self):
        self._stop_typing()
        self.preview = None
        if self.on_fight is None:
            return
        self.away = True
        self.visible = False
        self.on_fight(copy.deepcopy(self.model), self.party, self.invincible)

    def _pattern(self, action, pattern_id=None):
        self._stop_typing()
        self.preview = None
        if self.on_pattern is None:
            return
        self.away = True
        self.visible = False
        self.on_pattern(action, pattern_id)

    # --- Changes, undo and redo ---

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)
        enemy, problems = self.book.enemy_from_data(self.enemy_id or slug(self.model.get("name", "")),
                                                    clean(self.model))   # (what would be saved)
        self.enemy = enemy
        self.problems = [p.replace("enemy: ", "", 1) for p in problems]
        self.notes = balance(enemy, self.book.enemies.values(), self.start)
        self.sheet = None
        if self.world is not None and enemy.sprite:
            self.sheet = self.world.sheet(enemy.sprite)[0]
        self._want_peaks()

    def _play_attack(self, index):
        self._stop_typing()
        attack: Any = self.enemy.attacks[index] if index < len(self.enemy.attacks) else None
        if attack is None:
            self._flash("That attack can't play: its pattern isn't there.", RED)
            return
        strength = strength_of(self.enemy, attack)
        wave = Wave([(attack.pattern, strength, None)], seed=int(time.time() * 1000) % 9973,
                    center=(STAGE.centerx, STAGE.centery + 8))
        self.preview = {"wave": wave, "hits": 0, "name": attack.pattern.name, "strength": strength}
        self.animation = "attack"

    def _stop_preview(self):
        self.preview = None
        self.animation = "idle"

    # --- Each frame ---

    def update(self, dt, keys):
        if self.library.visible:
            self.library.update(dt, keys)
            return
        if self.importer.visible:
            self.importer.update(dt, keys)
            return
        if not self.visible:
            return
        self.anim_time += dt
        if self.preview is not None:
            wave = self.preview["wave"]
            hits, _grazes = wave.update(dt, _move(keys), _fire(keys))
            self.preview["hits"] += len(hits)
            if wave.done:
                hits = self.preview["hits"]
                self._flash(f"{self.preview['name']}: hit {hits} time{'s' if hits != 1 else ''}. "
                            "Preview plays it again.", WHITE)
                self.preview = None
                self.animation = "idle"
        now = time.time()
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            save_draft(self.place, self.enemy_id, self.model)
        self._hover(dt)

    def _want_peaks(self):
        """Work out (in the background) how many bullets each attack reaches at once."""
        job = self.peak_job
        if job is not None and job.is_alive():
            return   # (it looks again when it's done)
        wanted = []
        for attack in self.enemy.attacks:
            key = (attack.pattern.id, round(strength_of(self.enemy, attack), 2))
            if key not in self.peaks and key not in [k for k, _p in wanted]:
                wanted.append((key, attack.pattern))
        if not wanted:
            return

        def work():
            for its_key, pattern in wanted:
                if its_key not in self.peaks:
                    self.peaks[its_key] = bullet_peak(pattern, its_key[1])
            self.peak_job = None
            self._want_peaks()
        thread = threading.Thread(target=work, daemon=True)
        self.peak_job = thread
        thread.start()

    def wait_peaks(self, seconds=20.0):
        """(For tests) wait until the bullet counts are worked out."""
        end = time.time() + seconds
        while time.time() < end:
            job = self.peak_job
            if job is None or not job.is_alive():
                if all((a.pattern.id, round(strength_of(self.enemy, a), 2)) in self.peaks for a in self.enemy.attacks):
                    return True
                self._want_peaks()
                time.sleep(0.01)
                continue
            job.join(0.05)
        return False

    # --- Input ---

    def drop(self, path):
        """A file dragged onto the window: a PNG opens the sheet importer."""
        if self.library.visible:
            self.library.drop(path)
        elif self.importer.visible:
            self.importer.drop(path)
        elif str(path).lower().endswith(".png"):
            self._open_importer(path)
        else:
            self._flash("Drop a PNG here to make a look from it (Look > Import a sheet).", GREY)

    def import_sheet(self, pick=None):
        """Look > Import a sheet: choose a PNG (pick() is desktop.pick_file, if dialogs work)."""
        if pick is None:
            self._flash("Drag a PNG onto this window to make a look from it.", GREY)
            return
        path = pick()
        if path is not None:
            self._open_importer(path)

    def open_library(self):
        """Look > Library... (16c): pick a look in the sprite library."""
        self._stop_typing()
        self.preview = None

        def picked(name):
            if not name:
                return
            self._load_world()   # (one of yours may have just been copied into the world)
            if self.world is not None:
                self.world.forget_sheet(name)
            self._set(("sprite",), name)
            self._flash(f"{self.name} looks like {name} now.", OK)
        self.library.open(self.place.world_root, picked, current=self.model.get("sprite"), ask=self.ask,
                          pick_png=self.pick_png, read_only=self.place.read_only)

    def _open_importer(self, path):
        self._stop_typing()
        self.preview = None
        error = self.importer.open(self.place.world_root, path, on_done=self._sheet_done, ask=self.ask)
        if error:
            self._flash(error, RED)

    def _sheet_done(self, name):
        self._load_world()
        if self.world is not None:
            self.world.forget_sheet(name)
        if name:
            self._set(("sprite",), name)
            self._flash(f"Made the look {name} (sprites/{name}.png and .json) and gave it to {self.name}.", OK)
        else:
            self._changed(commit=False)

    def handle_event(self, evt):
        if self.library.visible:
            self.library.handle_event(evt)
            return
        if self.importer.visible:
            self.importer.handle_event(evt)
            return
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
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEWHEEL:
            if PANEL.collidepoint(pygame.mouse.get_pos()):
                tab = TABS[self.tab]
                self.scroll[tab] = max(0, self.scroll[tab] - evt.y * ROW)

    def _key(self, evt):
        key = evt.key
        ctrl, shift = held_ctrl(), held_shift()
        if key == pygame.K_ESCAPE:
            self.leave()
        elif self.preview is not None:
            if key == pygame.K_SPACE:
                self._stop_preview()
        elif ctrl and key == pygame.K_s:
            self.save()
        elif ctrl and key == pygame.K_z:
            self.redo() if shift else self.undo()
        elif ctrl and key == pygame.K_y:
            self.redo()

    def draw(self, surface):
        if self.library.visible:
            self.library.draw(surface)
            return
        if self.importer.visible:
            self.importer.draw(surface)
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
                   ("Back", self.leave, True, "Back to the enemy list (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",), TEXTS["name"], limit=MAX_NAME)
        where = f"{self.place.name}: enemies/{self.enemy_id}.json" if self.enemy_id else \
            f"{self.place.name}: not saved yet"
        if self.dirty and self.enemy_id:
            where += " (changed)"
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)

    # The preview

    def _draw_stage(self, surface):
        surface.fill((10, 4, 22), STAGE)
        shift = int(self.anim_time * 18) % 40
        for x in range(STAGE.left - 40 + shift, STAGE.right, 40):
            if x >= STAGE.left:
                surface.fill((48, 22, 72), (x, STAGE.top, 2, STAGE.height))
        for y in range(STAGE.top - 40 + shift, STAGE.bottom, 40):
            if y >= STAGE.top:
                surface.fill((48, 22, 72), (STAGE.left, y, STAGE.width, 2))
        if self.preview is not None:
            self._draw_preview_attack(surface)
            return
        sheet = self.sheet or placeholder_sheet()
        animation = self.animation if sheet.has(self.animation) else "idle"
        frame = sheet.frame(animation, "left", self.anim_time)
        scale = self.enemy.scale
        image = pygame.transform.scale(frame.image, (frame.image.get_width() * scale, frame.image.get_height() * scale))
        x, y = FEET
        if animation == "hurt":
            x += round(math.sin(self.anim_time * 60) * 4)
        ox, oy = frame.origin
        surface.blit(image, (x - ox * scale, y - oy * scale))
        label = f"Preview: {self.animation}" + ("" if sheet.has(self.animation) else " (missing: shows idle)")
        if self.sheet is None:
            label = "No look: a placeholder (Look tab)" if not self.enemy.sprite else \
                f"The look '{self.enemy.sprite}' can't be shown (Look tab)"
        self._text(surface, fit_text(self.tiny, label, STAGE.width - 20), (STAGE.x + 10, STAGE.y + 8), GREY, font=self.tiny)
        if self.shown is not None and self.shown[0] == "bubble":
            self._draw_bubble(surface, self.shown[1], (x + round(image.get_width() * 0.35) + 20,
                                                       y - image.get_height() + 10))

    def _draw_bubble(self, surface, text, at):
        lines = wrap_text(self.small, _plain(text) or " ", 260)[:3]
        width = max(self._width(line) for line in lines) + 24
        rect = pygame.Rect(at[0], at[1] - 10, width, len(lines) * 26 + 14)
        if rect.right > STAGE.right - 8:
            rect.right = STAGE.right - 8
        rect.top = max(STAGE.top + 28, rect.top)
        pygame.draw.rect(surface, WHITE, rect)
        pygame.draw.polygon(surface, WHITE, [(rect.left + 2, rect.centery - 8), (rect.left + 2, rect.centery + 8),
                                             (rect.left - 16, rect.centery)])
        for i, line in enumerate(lines):
            self._text(surface, line, (rect.x + 12, rect.y + 7 + i * 26), (0, 0, 0))

    def _draw_preview_attack(self, surface):
        wave = self.preview["wave"]
        left, top, width, height = wave.box
        pygame.draw.rect(surface, (0, 0, 0), (left, top, width, height))
        pygame.draw.rect(surface, WHITE, (left - 4, top - 4, width + 8, height + 8), width=4)
        souldraw.draw_under(surface, wave)   # (19a)
        for b in wave.bullets:
            if left - b.r <= b.x <= left + width + b.r and top - b.r <= b.y <= top + height + b.r:
                souldraw.draw_bullet(surface, b)
        souldraw.draw_over(surface, wave)
        words = f" at strength {self.preview['strength']:.1f}: arrow keys move, Space or Escape stops. Hits: {self.preview['hits']}"
        name = fit_text(self.tiny, self.preview["name"], STAGE.width - 20 - self._width(words, self.tiny))
        self._text(surface, name + words, (STAGE.x + 10, STAGE.y + 8), GREY, font=self.tiny)

    def _draw_box(self, surface):
        pygame.draw.rect(surface, (0, 0, 0), BOX)
        pygame.draw.rect(surface, WHITE, BOX, width=3)
        shown: Any = self.shown
        text = shown[1] if shown and shown[0] == "box" else None
        if text is None:
            text = self.model.get("intro") or next(iter(self.model.get("flavor") or []), "") or \
                f"* {self.enemy.name} draws near!"
        lines = []
        for paragraph in _plain(text).split("\n"):
            lines += wrap_text(self.font, paragraph, BOX.width - 60)
        for i, line in enumerate(lines[:3]):
            self._text(surface, line, (BOX.x + 30, BOX.y + 12 + i * 32), WHITE, font=self.font)
        self.hot.append(Hot(BOX, None, "The text box shows the line you're editing (Words and ACTs tabs)."))

    def _draw_strip(self, surface):
        y = STRIP_Y
        w = self._text(surface, "Party", (14, y + 2), GREY)
        self.hot.append(Hot((14, y, w, 30), None, "Who fights it in Fight it now: a default LV 1 character, or one "
                                                  "of yours with their stats in this world."))
        keys = [k for k, _l in self.parties]
        names = dict(self.parties)
        self._cycle(surface, pygame.Rect(14 + w + 10, y, 300, 30), self.party, names,
                    lambda d: setattr(self, "party", keys[(keys.index(self.party) + d) % len(keys)]),
                    "Who fights it in Fight it now.")
        x = 14 + w + 10 + 300 + 18
        w = self._text(surface, "Invincible", (x, y + 2), GREY)
        tip = "On: its bullets do no damage in Fight it now, so you can see every attack."
        self.hot.append(Hot((x, y, w, 30), None, tip))
        self._button(surface, (x + w + 8, y, 60, 30), "On" if self.invincible else "Off",
                     lambda: setattr(self, "invincible", not self.invincible), tip, active=self.invincible)
        self._button(surface, (NOTES.right - 168, y - 2, 168, 34), "Fight it now", self.fight,
                     "A real battle with it as it is now (nothing is saved). Back here afterwards.",
                     enabled=self.on_fight is not None)

    def _draw_notes(self, surface):
        lines = [(p, RED) for p in self.problems]
        for warning, text in self.notes:
            lines.append((text, WARN if warning else GREY))
        for attack in self.enemy.attacks:
            key = (attack.pattern.id, round(strength_of(self.enemy, attack), 2))
            if key in self.peaks:
                text = limit_warning(attack.pattern.name, key[1], self.peaks[key])
                if text:
                    lines.append((text, WARN))
        y = NOTES.y
        shown = 0
        for text, color in lines:
            for line in wrap_text(self.tiny, text, NOTES.width - 10):
                if y + 19 > NOTES.bottom:
                    break
                self._text(surface, line, (NOTES.x, y), color, font=self.tiny)
                y += 19
            shown += 1
        self.notes_shown = [t for t, _c in lines]

    # The tabs

    def _rows_stats(self):
        rows = [self._header("Stats")]
        rows += [self._number_row((key,), key) for key in ("hp", "attack", "defense", "exp", "money")]
        rows.append(self._header("Elements", "of monsters' magic"))   # (19f.1)
        rows += [self._elements_row(DAMAGE_ELEMENTS[:4]), self._elements_row(DAMAGE_ELEMENTS[4:])]
        rows.append(self._toggle_row("DARK enemy", ("dark",), "On: it's made of darkness, and Unleash (a human's SOUL shining its power) does "
                                     "1.5 times the damage to it.", default=False))
        rows.append(self._header("Mercy"))
        rows.append(self._toggle_row("Can be spared", ("spareable",),
                                     "Off: SPARE and Pacify never work on it, so it has to be defeated (or run from)."))
        if self._get(("spareable",), True):
            rows.append(self._number_row(("spare_at",), "spare_at"))
        rows.append(self._toggle_row("Gets TIRED", ("tires",),   # (19f.1)
                                     "Ramble, some ACTs and low HP make it TIRED: its attacks get weaker, and Pacify "
                                     "spares it. Off: it never does (Ramble gives it mercy instead)."))
        rows.append(self._header("Drops", "when it's defeated"))
        items = self.offer.items
        names = dict(items)
        drops = self.model.get("drops") or []
        for i, drop in enumerate(drops):
            def draw(surface, x, y, n=i):
                self._choice(surface, pygame.Rect(x, y, 238, 30), ("drops", n, "item"), items,
                             "Which of the world's items it drops.")
                self._number(surface, x + 248, y, ("drops", n, "chance"), "chance", width=56, suffix="%")
                self._button(surface, (x + PANEL.width - 44, y, 30, 30), "x", lambda: self._remove(("drops",), n),
                             "Remove this drop.")
            rows.append((ROW, draw))
        if not items:
            rows.append(self._note("This world has no items (items.json), so there's nothing to drop."))
        else:
            rows.append(self._buttons_row([("Add a drop", lambda: self._add(("drops",), {"item": items[0][0], "chance": 30},
                                                                            MAX_DROPS),
                                            f"Something it can drop ({MAX_DROPS} at most). Sparing it drops nothing.",
                                            len(drops) < MAX_DROPS)]))
        missing = [d.get("item") for d in drops if d.get("item") not in names]
        if missing:
            rows.append(self._note(f"Not in this world's items: {', '.join(map(str, missing))}.", RED))
        return rows

    def _elements_row(self, elements):
        """(19f.1) Chips: a click goes from normal to weak (x1.5) to resists (x0.5) and back."""
        def draw(surface, x, y):
            for i, element in enumerate(elements):   # (an element is weak, resisted or neither)
                state = ("weak" if element in (self._get(("weak",)) or []) else
                         "resists" if element in (self._get(("resists",)) or []) else None)
                rect = pygame.Rect(x + i * 120, y, 114, 30)
                hovered = rect.collidepoint(pygame.mouse.get_pos())
                pygame.draw.rect(surface, WHITE if state == "weak" else GREY if state else DARK, rect,
                                 width=2 if state else 1)
                words = ELEMENT_NAMES[element] + {"weak": " x1.5", "resists": " x0.5", None: ""}[state]
                colour = ELEMENT_COLOURS[element] if state == "weak" else GREY if state else WHITE
                self._text(surface, words, (rect.centerx, y + 2), YELLOW if hovered else colour, center=True)
                self.hot.append(Hot(rect, lambda e=element: self._next_element(e),
                                    f"{ELEMENT_NAMES[element]}: how much {ELEMENT_NAMES[element]} magic does to it. Click: "
                                    "weak to it (1.5 times the damage), resists it (half), or neither.",
                                    right=lambda e=element: self._next_element(e, -1)))
        return ROW, draw

    def _next_element(self, element, direction=1):
        weak, resists = list(self._get(("weak",)) or []), list(self._get(("resists",)) or [])
        states = [None, "weak", "resists"]
        now = "weak" if element in weak else "resists" if element in resists else None
        new = states[(states.index(now) + direction) % 3]
        lists = {"weak": [e for e in weak if e != element], "resists": [e for e in resists if e != element]}
        if new:
            lists[new].append(element)
        for key, value in lists.items():
            self._set((key,), [e for e in DAMAGE_ELEMENTS if e in value] or None, commit=key == "resists")

    # Look

    def _rows_look(self):
        rows = [self._header("Look")]
        sprites = [(None, "None (a placeholder)")] + [(s, s) for s in self.offer.sprites]
        rows.append(self._choice_row("Sprite", ("sprite",), sprites,
                                     "Its look: one of the world's sprites (sprites/). Import a sheet makes a new one."))
        rows.append(self._number_row(("scale",), "scale"))
        sheet = self.sheet

        def animations(surface, x, y):
            for i, name in enumerate(ANIMATIONS):
                have = sheet is not None and sheet.has(name)
                width = self._width(name.title()) + 16
                rect = (x, y, width, 30)
                x += width + 6
                self._button(surface, rect, name.title(), lambda n=name: self._show_animation(n),
                             f"Show {name}." + ("" if have else " It hasn't got one: battles show idle."),
                             active=self.animation == name)
                if not have:
                    surface.fill(RED if name == "idle" else DARK, (rect[0] + 6, y + 28, width - 12, 2))
        rows.append((ROW, animations))
        if sheet is not None:
            missing = [a for a in ANIMATIONS[1:] if not sheet.has(a)]
            if missing:
                rows.append(self._note(f"No {', '.join(missing)}: battles show idle for those (marked grey)."))
        rows.append(self._buttons_row([("Library...", self.open_library,
                                        "Pick its look with moving previews: the world's, the game's, or one of "
                                        "yours (copied into the world).", not self.place.read_only),
                                       ("Import a sheet...", lambda: self.import_sheet(self.pick_png),
                                        "Make a look from a PNG: set the frame size, then click the frames of "
                                        "each animation. (You can also drag a PNG onto the window.)", True)]))
        rows.append(self._header("Sounds"))
        sounds = [(None, "The game's")] + [(n, n + ("" if w else " (game)")) for n, w in self.offer.sounds]
        silent = [(None, "None")] + [(n, n + ("" if w else " (game)")) for n, w in self.offer.sounds]
        voices = [(None, "None")] + [(n, n + ("" if w else " (game)")) for n, w in self.offer.voices]
        for key, label, options, tip in (
                ("hurt", "Hurt", sounds, "The sound when it's hit (the world's sounds/, or the game's)."),
                ("defeated", "Defeated", silent, "The sound when it's defeated."),
                ("voice", "Voice", voices, "Its voice, when it says its lines (the world's voices/, or the game's).")):
            def draw(surface, x, y, its_key=key, its_label=label, its_options=options, its_tip=tip):
                self._label(surface, x, y, its_label, its_tip)
                self._choice(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 78, 30), ("sounds", its_key),
                             its_options, its_tip)
                self._button(surface, (x + PANEL.width - 70, y, 58, 30), "Play", lambda: self._play_sound(its_key),
                             "Play it.")
            rows.append((ROW, draw))
        music = [(None, "The battle's")] + [(n, n + ("" if w else " (game)")) for n, w in self.offer.music]
        rows.append(self._header("Music"))
        rows.append(self._choice_row("Battle music", ("music",), music,
                                     "Its own battle music, used when the battle doesn't set any (the world's "
                                     "music/, or the game's)."))
        return rows

    pick_png = None   # set by the game: () -> a PNG's path, or None (a file dialog)

    def _show_animation(self, name):
        self.animation = name
        self.anim_time = 0.0
        self.preview = None

    def _play_sound(self, key):
        name = self._get(("sounds", key))
        if self.world is None:
            return
        if key == "voice":
            path = self.world.voice(name) if name else None
        else:
            path = self.world.sound(name) if name else ("hurt" if key == "hurt" else None)
        if path is None:
            self._flash("No sound." if not name else f"'{name}' isn't there.", GREY)
            return
        self.play(path)

    # Attacks

    def _pattern_name(self, pattern_id):
        return next((name for pid, name, _w in self.offer.patterns if pid == pattern_id), pattern_id)

    def _rows_attacks(self):
        rows = [self._header("Attacks", "one each turn"),
                self._choice_row("Order", ("attack_order",), ORDERS,
                                 "Which one it uses each turn, from those it can: at random, one after another "
                                 "(round and round), or by HP (the last one listed it can use: list the "
                                 "easiest first, with 'Only below' on harder ones).", default="random", )]
        attacks = self.model["attacks"]
        world = {pid for pid, _n, w in self.offer.patterns if w}
        known = {pid for pid, _n, _w in self.offer.patterns}
        for i, attack in enumerate(attacks):
            pattern_id = attack.get("pattern")

            def head(surface, x, y, n=i, its_pattern_id=pattern_id):
                name = self._pattern_name(its_pattern_id)
                color = WHITE if its_pattern_id in known else RED
                self._text(surface, fit_text(self.small, f"{n + 1}. {name}", 140), (x, y + 2), color)
                bx = x + 146
                editable = its_pattern_id in world and not self.place.read_only
                for text, action, tip, enabled in (
                        ("Preview", lambda: self._play_attack(self._attack_index(n)),
                         "Play it here with your heart (arrow keys), at the strength a battle gives it.",
                         its_pattern_id in known),
                        ("Edit", lambda: self._pattern("edit", its_pattern_id),
                         "Edit this pattern in the pattern editor, then come back here." if editable else
                         "The game's own patterns can't be changed: New pattern starts from a copy of one.", editable),
                        ("Up", lambda: self._move_item(("attacks",), n, -1), "Move it up the list.", n > 0),
                        ("Down", lambda: self._move_item(("attacks",), n, 1), "Move it down the list.",
                         n < len(attacks) - 1),
                        ("x", lambda: self._remove(("attacks",), n), "Remove this attack.", True)):
                    width = self._width(text) + 12
                    self._button(surface, (bx, y, width, 30), text, action, tip, enabled=enabled)
                    bx += width + 2
            rows.append((ROW, head))

            def settings(surface, x, y, n=i):
                x += 20
                for label, key, width, suffix in (("Strength", "strength", 64, ""), ("Below", "below", 96, "%")):
                    self._label(surface, x, y, label, NUMBERS[key][6])
                    x = self._number(surface, x + self._width(label) + 8, y, ("attacks", n, key), key, width=width,
                                     suffix=suffix) + 16
            rows.append((ROW + 4, settings))
        if not attacks:
            rows.append(self._note("No attacks: it attacks with Rain."))
        options = [(pid, name + ("" if w else " (game)")) for pid, name, w in self.offer.patterns]

        def add(surface, x, y):
            names = dict(options)
            values = [v for v, _n in options]

            def step(direction):
                if values:
                    index = values.index(self.add_pattern) if self.add_pattern in values else -1
                    self.add_pattern = values[(index + direction) % len(values)]
            self._cycle(surface, pygame.Rect(x, y, 340, 30), self.add_pattern, names, step,
                        "A pattern to add: the game's, or the world's (patterns/).")
            self._button(surface, (x + 350, y, 60, 30), "Add", self._add_attack, "Add it to its attacks (12 at most).",
                         enabled=self.add_pattern is not None and len(attacks) < 12)
        rows.append((ROW, add))
        rows.append(self._buttons_row([("New pattern", lambda: self._pattern("new"),
                                        "Make a new pattern for this world in the pattern editor; once it's saved, "
                                        "it's one of these attacks.", not self.place.read_only and len(attacks) < 12)]))
        return rows

    def _attack_index(self, model_index):
        """The parsed attack for a model row (rows whose pattern is missing are left out)."""
        known = {pid for pid, _n, _w in self.offer.patterns}
        return sum(1 for a in self.model["attacks"][:model_index] if a.get("pattern") in known)

    def _add_attack(self):
        if self.add_pattern is not None:
            self._add(("attacks",), {"pattern": self.add_pattern}, 12)

    # Words

    def _rows_words(self):
        rows = [self._header("Words"),
                self._text_row("Intro", ("intro",), TEXTS["intro"]),
                self._text_row("Check", ("check",), TEXTS["check"]),
                self._text_row("Spared", ("spared",), TEXTS["spared"]),
                self._text_row("Defeated", ("defeated",), TEXTS["defeated"])]
        rows += self._list_rows("Flavor", ("flavor",), TEXTS["flavor"], "box", "Add flavor")
        rows += self._list_rows("Battle lines", ("lines",), TEXTS["lines"], "bubble", "Add a line")
        rows.append(self._header("At low HP"))
        rows.append(self._number_row(("low_hp", "below"), "low_below"))
        if self._get(("low_hp", "below")) is not None:
            rows += self._list_rows("Low-HP lines", ("low_hp", "lines"), TEXTS["low_lines"], "bubble", "Add a line")
            rows += self._list_rows("Low-HP flavor", ("low_hp", "flavor"), TEXTS["low_flavor"], "box", "Add flavor")
        return rows

    # ACTs

    def _rows_acts(self):
        rows = [self._header("ACTs", "Check is always there (its words: Words tab)")]
        acts = self.model["acts"]
        items = self.offer.items
        for i, act in enumerate(acts):
            def head(surface, x, y, n=i):
                self._text(surface, f"ACT {n + 1}", (x, y + 6), YELLOW)
                bx = x + PANEL.width - 156
                for text, action, tip, enabled in (("Up", lambda: self._move_item(("acts",), n, -1), "Move it up.", n > 0),
                                                   ("Down", lambda: self._move_item(("acts",), n, 1), "Move it down.",
                                                    n < len(acts) - 1),
                                                   ("x", lambda: self._remove(("acts",), n), "Remove this ACT.", True)):
                    width = self._width(text) + 12
                    self._button(surface, (bx, y + 4, width, 30), text, action, tip, enabled=enabled)
                    bx += width + 2
            rows.append((ROW + 4, head))
            rows.append(self._text_row("Name", ("acts", i, "name"), TEXTS["act_name"], preview=None))
            rows.append(self._text_row("Text", ("acts", i, "text"), TEXTS["act_text"]))

            def gives(surface, x, y, n=i):   # (19f.1: both on one row)
                for key, spec in (("mercy", "act_mercy"), ("tired", "act_tired")):
                    self._label(surface, x, y, NUMBERS[spec][0], NUMBERS[spec][6])
                    x = self._number(surface, x + 82, y, ("acts", n, key), spec, width=64, suffix="%") + 24
            rows.append((ROW, gives))
            effects = act.get("effects") or []
            for j, effect in enumerate(effects):
                kind = next(iter(effect), "flag")

                def draw(surface, x, y, n=i, m=j, its_kind=kind):
                    self._effect(surface, x, y, n, m, its_kind, items)
                rows.append((ROW, draw))
            rows.append(self._buttons_row([("Add an effect", lambda n=i: self._add(("acts", n, "effects"), {"flag": ""},
                                                                                   MAX_EFFECTS),
                                            "Something else it does: set a flag, give or take an item, heal whoever "
                                            f"ACTed, or add mercy to every enemy ({MAX_EFFECTS} at most).",
                                            len(effects) < MAX_EFFECTS)]))
        rows.append(self._buttons_row([("Add an ACT", self._add_act, f"Another ACT ({MAX_ACTS} at most).",
                                        len(acts) < MAX_ACTS)]))
        return rows

    def _add_act(self):
        index = self._add(("acts",), {"name": "New act", "text": "* You did something.", "mercy": 20}, MAX_ACTS)
        if index is not None:
            self._start_typing(("acts", index, "name"), limit=20)

    def _effect(self, surface, x, y, i, j, kind, items):
        path = ("acts", i, "effects", j)
        kinds = [k for k, _n in EFFECT_KINDS]

        def step(direction):
            new = kinds[(kinds.index(kind) + direction) % len(kinds)]
            start = EFFECT_START[new]
            if new in ("give", "take"):
                start = items[0][0] if items else ""
            self._set(path, {new: start})
        self._cycle(surface, pygame.Rect(x + 20, y, 190, 30), kind, dict(EFFECT_KINDS), step,
                    "What it does: set a flag (for scripts), give or take one of the world's items, heal whoever "
                    "ACTed, or add mercy to every enemy in the battle.")
        vx = x + 218
        if kind == "flag":
            self._text_box(surface, pygame.Rect(vx, y, PANEL.width - 270, 30), path + ("flag",), TEXTS["flag"],
                           limit=64, kind="flag")
        elif kind in ("give", "take"):
            self._choice(surface, pygame.Rect(vx, y, PANEL.width - 270, 30), path + (kind,), items,
                         "Which of the world's items.")
        else:
            self._number(surface, vx, y, path + (kind,), "heal" if kind == "heal" else "effect_mercy", width=60)
        self._button(surface, (x + PANEL.width - 44, y, 30, 30), "x", lambda: self._remove(("acts", i, "effects"), j),
                     "Remove this effect.")


# --- Helpers ---

def _normal(data):
    """An enemy's JSON ready to edit: a copy, with its lists there and attacks as objects."""
    model: Any = copy.deepcopy(data) if isinstance(data, dict) else {}
    model.setdefault("name", "New enemy")
    for key, value in DEFAULTS.items():
        if key in ("hp", "attack", "defense", "exp", "money"):
            model.setdefault(key, value)
    attacks = []
    for attack in model.get("attacks") or []:
        if isinstance(attack, str):
            attacks.append({"pattern": attack})
        elif isinstance(attack, dict) and isinstance(attack.get("pattern"), str):
            attacks.append(attack)
    model["attacks"] = attacks
    model["acts"] = [a for a in model.get("acts") or [] if isinstance(a, dict)]
    for key in ("flavor", "lines", "drops"):
        model[key] = list(model.get(key) or [])
    if not isinstance(model.get("sounds"), dict):
        model.pop("sounds", None)
    return model


def _plain(text):
    """Text without its markup tags (the preview shows the words)."""
    return "".join(g.char for g in parse_markup(text or "")[0])
