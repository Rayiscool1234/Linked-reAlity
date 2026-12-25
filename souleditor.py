"""(19f.2) The SOUL builder: a colour of your own and the ability that goes with it
(builtabilities.py), with what it costs worked out as you go.

    editor = SoulEditor(font, small)
    editor.open(soullib.Soul(...), ask=ask, on_exit=..., on_save=..., on_try=..., who="Rae",
                save_word="Save", new=True)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt)

on_save(colour, ability) keeps it and gives back (words, whether that closes the builder);
soullib.SoulError or OSError: why not. on_try(colour, ability) starts a test battle, and
editor.back() shows the builder again afterwards. on_exit() runs when it closes.

The screen: a top bar, on the left the SOUL as others see it (its name, price and what it
does), what the battle says, a box to steer it in and how its price adds up, and on the right
the settings: Parts, Drawbacks and Look.
"""
import colorsys
import copy
import time
from typing import Any

import pygame

import builtabilities as ba
import effects
import soullib
import souldraw
import soulstates
from abilities import BUILT
from editorkit import DARK, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from paths import FONTS_DIR
from textbox import HEART
from ui import GREY, WHITE, YELLOW, fit_text, play_sound, wrap_text

TOP = pygame.Rect(0, 0, 1280, 50)
VIEW = pygame.Rect(14, 60, 748, 650)
PANEL = pygame.Rect(776, 56, 498, 658)
CARD = pygame.Rect(VIEW.x, 60, VIEW.width, 246)
SAYS = pygame.Rect(VIEW.x, 336, VIEW.width, 74)
TRY = pygame.Rect(VIEW.x + 4, 446, 300, 220)
SUMS = pygame.Rect(VIEW.x + 330, 422, VIEW.width - 330, 288)
TRY_SPEED = 160               # the SOUL's usual speed in the box (bullets.py's)
DRAFT_EVERY = 60.0
TABS = ("Parts", "Drawbacks", "Look")
TAB_HELP = {"Parts": "What it does. As many as you like: each one adds to the price.",
            "Drawbacks": "What it costs you besides TP. Each one makes it cheaper.",
            "Look": "Its colour, how it looks and sounds when it's used, and what the battle says."}
STEPS = {1: ba.STEP_NAMES[0], 2: ba.STEP_NAMES[1], 3: ba.STEP_NAMES[2]}
TURN_NAMES = {n: f"{n} turn{'s' if n != 1 else ''}" for n in range(1, ba.TURNS + 1)}
GAUGE = (255, 160, 64)        # the TP bar's orange


class SoulEditor(FormEditor):
    flash_area = VIEW
    TABS, TAB_HELP, PANEL = TABS, TAB_HELP, PANEL
    TEXT_LIMIT = ba.MAX_WORDS
    LABEL_W = 130
    NOUN = "SOUL"
    ask: Any
    on_exit: Any
    on_save: Any
    on_try: Any
    who: str
    save_word: str
    where: str
    soul_id: str
    history: Any
    unsaved: bool
    drafted: bool
    kept: dict
    scroll: dict
    time: float
    last_draft: float
    drag: Any
    soul: list
    show: Any

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}

    # --- Opening and closing ---

    def open(self, soul, ask, on_exit, on_save, on_try=None, who="Kris", save_word="Save", where="", new=False,
             saved=None, draft=False):
        """draft: `soul` is unsaved work; saved: the Soul as it's kept, then. new: it isn't kept
        anywhere yet."""
        self.ask, self.on_exit, self.on_save, self.on_try = ask, on_exit, on_save, on_try
        self.who, self.save_word, self.where = who, save_word, where
        self.soul_id = soul.id
        self.model = dict(copy.deepcopy(soul.ability), soul=soul.colour)
        self.saved = None if new else dict(copy.deepcopy(saved.ability), soul=saved.colour) if saved is not None \
            else copy.deepcopy(self.model)
        self.history = History(self.model)
        self.unsaved = draft         # it was opened from unsaved work
        self.drafted = draft         # there's unsaved work of this one on the disk
        self.kept = {}               # a part that's switched off and on again is as it was
        self.tab = 0
        self.scroll = {t: 0 for t in TABS}
        self.typing = self.shown = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.drag = None
        self.soul = [TRY.width / 2, TRY.height / 2]
        self.show = None             # when the effect was last played
        self.away = False
        self.visible = True
        self._changed(commit=False)

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)
        self.ability = ba.clean(self.model)
        self.price = ba.cost(self.ability)
        r, g, b = soulstates.rgb(self.model["soul"])
        hsv = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if self.drag is None and self._hex(getattr(self, "bars", (0, 0, 0))) != self.model["soul"]:
            self.bars = hsv          # (a grey keeps the hue its bar was at)

    @property
    def dirty(self):
        if self.saved is None and self.unsaved:
            return True   # (unsaved work, opened again: it's still not kept)
        first = self.saved if self.saved is not None else self.history.steps[0]
        return self._kept(self.model) != self._kept(first)

    @staticmethod
    def _kept(model):
        return ba.clean(model), model["soul"]

    def leave(self):
        self._stop_typing()
        if not self.dirty:
            self._exit()
            return
        self.ask(f"{'Save' if self.save_word == 'Save' else 'Keep the'} changes to {self.name}?", [
            (self.save_word, lambda: self.save(then=self._exit)), ("Don't save", self._discard), ("Cancel", None)])

    def keep_draft(self):
        """Keep unsaved work (the window is closing)."""
        if (self.visible or self.away) and self.dirty:
            self._draft()

    def _draft(self):
        try:
            soullib.save_draft(self.model["soul"], self.ability, self.soul_id)
            self.drafted = True
        except OSError as err:
            print(f"[souls] Couldn't keep the unsaved SOUL: {err}")

    def _discard(self):
        self._drop_draft()
        self._exit()

    def _drop_draft(self):
        if self.drafted:
            soullib.drop_draft()
            self.drafted = False

    def _exit(self):
        self.close()
        self.on_exit()

    def save(self, then=None):
        self._stop_typing()
        try:
            words, closes = self.on_save(self.model["soul"], copy.deepcopy(self.ability))
        except (soullib.SoulError, OSError) as err:
            self._flash(f"Couldn't save: {err}", RED)
            return
        self._drop_draft()
        self.saved = copy.deepcopy(self.model)
        if then or closes:
            (then or self._exit)()
            return
        if self.price > ba.TOO_MUCH:
            self._flash(f"{words} It's too powerful to use yet, though: {self.price}% TP.", WARN)
        elif not self.ability["parts"]:
            self._flash(f"{words} It doesn't do anything yet.", WARN)
        else:
            self._flash(words, OK)

    def try_it(self):
        self._stop_typing()
        built = ba.make(self.ability, ba.Rules(strong=True))
        if built.reason:
            self._flash("It doesn't do anything yet: pick a part first.", WARN)
            return
        self.visible, self.away = False, True
        self.on_try(self.model["soul"], copy.deepcopy(self.ability))

    def back(self):
        """From the test battle."""
        self.visible, self.away = True, False

    # --- Its parts ---

    def _part(self, part_id) -> Any:
        return next((p for p in self.model["parts"] if p["part"] == part_id), None)

    def _toggle_part(self, part_id):
        part = self._part(part_id)
        if part is not None:
            self.kept[part_id] = part
            self.model["parts"] = [p for p in self.model["parts"] if p is not part]
        else:
            new = dict(self.kept.get(part_id) or {"part": part_id, "step": 1})
            if ba.PARTS[part_id].lasts:
                new.setdefault("turns", 1)
            self.model["parts"].append(new)
            self.model["parts"].sort(key=lambda p: list(ba.PARTS).index(p["part"]))
        self._changed()

    def _set_part(self, part_id, key, value):
        part = self._part(part_id)
        if part is None:
            return
        if key == "all" and not value:
            part.pop("all", None)
        else:
            part[key] = value
        self._changed()

    def _toggle_drawback(self, drawback):
        have = self.model["drawbacks"]
        self.model["drawbacks"] = [d for d in ba.DRAWBACKS if (d in have) != (d == drawback)]
        self._changed()

    # --- Each frame, input ---

    def update(self, dt, keys):
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        if self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            self._draft()
        self._hover(dt)
        if self.typing is None and not held_ctrl():
            x = (keys[pygame.K_RIGHT] or keys[pygame.K_d]) - (keys[pygame.K_LEFT] or keys[pygame.K_a])
            y = (keys[pygame.K_DOWN] or keys[pygame.K_s]) - (keys[pygame.K_UP] or keys[pygame.K_w])
            speed, edge = TRY_SPEED * self._in_box("swift"), 8 * self._in_box("tiny")
            self.soul[0] = min(max(self.soul[0] + x * speed * dt, edge), TRY.width - edge)
            self.soul[1] = min(max(self.soul[1] + y * speed * dt, edge), TRY.height - edge)

    def _in_box(self, part_id):
        part = self._part(part_id)
        return BUILT[part_id][part["step"] - 1] if part else 1.0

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
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            if evt.button == 1 and TABS[self.tab] == "Look":
                for i, bar in enumerate(self._bar_rects()):
                    if bar.inflate(0, 14).collidepoint(evt.pos):
                        self.drag = i
                        self._drag_to(evt.pos)
                        return
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEMOTION and self.drag is not None:
            self._drag_to(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP and self.drag is not None:
            self._drag_to(evt.pos)
            self.drag = None
            self._changed()
        elif evt.type == pygame.MOUSEWHEEL and PANEL.collidepoint(pygame.mouse.get_pos()) and self.drag is None:
            tab = TABS[self.tab]
            self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)

    # --- Its colour ---

    def _bar_rects(self):
        top = PANEL.y + 44 + 40 - self.scroll["Look"]
        return [pygame.Rect(PANEL.x + 90, top + 12 + i * self.ROW, 380, 14) for i in range(3)]

    @staticmethod
    def _hex(bars):
        r, g, b = colorsys.hsv_to_rgb(*bars)
        return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"

    def _drag_to(self, pos):
        bar = self._bar_rects()[self.drag]
        bars = list(self.bars)
        bars[self.drag] = min(1.0, max(0.0, (pos[0] - bar.x) / bar.width))
        self.bars = tuple(bars)
        self.model["soul"] = self._hex(self.bars)
        self._changed(commit=False)

    # --- The panel's rows ---

    def _rows_parts(self):
        rows, group = [], None
        for part in ba.PARTS.values():
            if part.group != group:
                group = part.group
                rows.append(self._header(group, {"SOUL": "in the box, while you dodge", "Enemies": "right away"}.get(group)))
            rows.append(self._part_row(part))
            if self._part(part.id) is not None:
                rows.append(self._settings_row(part))
        return rows

    def _part_row(self, part):
        def draw(surface, x, y):
            have = self._part(part.id)
            rect = pygame.Rect(x, y, PANEL.width - 16, 30)
            box = pygame.Rect(x + 2, y + 6, 18, 18)
            hovered = rect.collidepoint(pygame.mouse.get_pos())
            colour = YELLOW if hovered else WHITE if have else GREY
            pygame.draw.rect(surface, colour, box, width=2)
            if have:
                surface.fill(YELLOW, box.inflate(-8, -8))
            self._text(surface, part.name, (x + 30, y + 2), colour)
            if have:
                self._text(surface, f"{round(ba.part_cost(have))}%", (rect.right - 4, y + 2), GAUGE, right=True)
            self.hot.append(Hot(rect, lambda: self._toggle_part(part.id), part.help))
        return self.ROW - 2, draw

    def _settings_row(self, part):
        def draw(surface, x, y):
            have = self._part(part.id)
            if have is None:   # (just switched off)
                return

            def cycle(rect, key, its_names, value, tip):
                values = list(its_names)

                def step(direction):
                    self._set_part(part.id, key, values[(values.index(value) + direction) % len(values)])
                self._cycle(surface, rect, value, its_names, step, tip)
            cycle(pygame.Rect(x + 28, y, 124, 30), "step", STEPS, have["step"], "How strong it is.")
            if part.lasts:
                more = " It works from your next turn." if part.id == "power" else ""
                cycle(pygame.Rect(x + 168, y, 124, 30), "turns", TURN_NAMES, have.get("turns", 1), "How long it goes on." + more)
            names = {False: "One enemy", True: "Every enemy"} if part.foe else {False: "You", True: "Everyone"}
            cycle(pygame.Rect(x + 308, y, 172, 30), "all", names, bool(have.get("all")),
                  "The enemy you pick, or every one of them." if part.foe else "Just you, or your whole side.")
        return self.ROW, draw

    def _rows_drawbacks(self):
        rows = [self._header("Drawbacks", "each one makes it cheaper")]
        for drawback, (name, does, share) in ba.DRAWBACKS.items():
            def draw(surface, x, y, its_drawback=drawback, its_name=name, its_does=does, its_share=share):
                have = its_drawback in self.model["drawbacks"]
                rect = pygame.Rect(x, y, PANEL.width - 16, 30)
                box = pygame.Rect(x + 2, y + 6, 18, 18)
                colour = YELLOW if rect.collidepoint(pygame.mouse.get_pos()) else WHITE if have else GREY
                pygame.draw.rect(surface, colour, box, width=2)
                if have:
                    surface.fill(YELLOW, box.inflate(-8, -8))
                self._text(surface, its_name, (x + 30, y + 2), colour)
                self._text(surface, f"{round((1 - its_share) * 100)}% off", (rect.right - 4, y + 2), OK if have else GREY, right=True)
                self.hot.append(Hot(rect, lambda: self._toggle_drawback(its_drawback), its_does))
            rows += [(self.ROW - 4, draw), self._note(does)]
        rows.append(self._note(f"No ability costs less than {ba.FLOOR}% TP, whatever it costs you."))
        return rows

    def _rows_look(self):
        rows = [self._header("Colour", self.model["soul"])]
        for i, word in enumerate(("Hue", "Colour", "Light")):
            def draw(surface, x, y, n=i, its_word=word):
                self._text(surface, its_word, (x, y + 2), GREY)
                bar = self._bar_rects()[n]
                for px in range(0, bar.width, 4):   # (the bar: what each spot would give)
                    values = list(self.bars)
                    values[n] = px / bar.width
                    surface.fill(soulstates.rgb(self._hex(values)), (bar.x + px, bar.y, 4, bar.height))
                at = bar.x + round(self.bars[n] * bar.width)
                surface.fill(WHITE, (at - 2, bar.y - 4, 4, bar.height + 8))
                self.hot.append(Hot(bar.inflate(0, 14), None, "Drag to change the colour."))
            rows.append((self.ROW, draw))
        rows.append(self._header("When it's used"))

        def pick(key, names, tip):
            def draw_it(surface, x, y):
                values = list(names)

                def step(direction):
                    value = values[(values.index(self.model[key]) + direction) % len(values)]
                    self._set((key,), value)
                    self.play(key)
                self._label(surface, x, y, key.title(), tip)
                self._cycle(surface, pygame.Rect(x + self.LABEL_W, y, 230, 30), self.model[key], names, step, tip)
                self._button(surface, (x + self.LABEL_W + 246, y, 70, 30), "Play", lambda: self.play(key), "See or hear it.",
                             enabled=self.model[key] != "none")
            return self.ROW, draw_it
        rows.append(pick("effect", ba.EFFECTS, "What it looks like, on whoever it's for."))
        rows.append(pick("sound", ba.SOUNDS, "What it sounds like."))
        rows.append(self._header("What the battle says"))

        def line(surface, x, y):
            self._text_box(surface, pygame.Rect(x, y, PANEL.width - 16, 30), ("line",),
                           "What the battle says when it's used. {name} is who used it, {enemy} the enemy.", limit=ba.MAX_LINE)
        rows += [(self.ROW, line), self._note("Write {name} for who used it and {enemy} for the enemy. Empty: the game's own words."),
                 self._header("Your own words about it")]

        def words(surface, x, y):
            self._text_box(surface, pygame.Rect(x, y, PANEL.width - 16, 30), ("words",),
                           "Shown with it in battles, after what it really does.", limit=ba.MAX_WORDS)
        rows += [(self.ROW, words), self._note("Shown with it, after what it really does.")]
        if self.ability.get("credit"):
            rows.append(self._note(f"First made by {self.ability['credit']}. That stays with it, whatever you change."))
        return rows

    def play(self, key):
        """See its effect or hear its sound."""
        if key == "sound":
            if self.model["sound"] != "none":
                play_sound(self.model["sound"])
        else:
            self.show = self.time

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_card(surface)
        self._draw_says(surface)
        self._draw_try(surface)
        self._draw_sums(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 5, TOP.bottom), (PANEL.left - 5, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    def _draw_top(self, surface):
        y, right = 9, 1274
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Try it", self.try_it, self.on_try is not None, "Use it in a test battle. Nothing is kept."),
                   (self.save_word, self.save, True, "Keep it (Ctrl+S)."),
                   ("Back", self.leave, True, "Back (Escape).")]
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",), "The ability's name. The SOUL goes by it too.",
                       limit=ba.MAX_NAME)
        where = self.where + (" (changed)" if self.dirty and self.saved is not None else "")
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)

    def _draw_card(self, surface):
        colour = soulstates.rgb(self.model["soul"])
        _frame(surface, CARD)
        cell, left, top = 14, CARD.x + 34, CARD.y + 40
        for row, pattern in enumerate(HEART):
            for col, dot in enumerate(pattern):
                if dot == "X":
                    surface.fill(colour, (left + col * cell, top + row * cell, cell, cell))
        x, y, room = CARD.x + 140, CARD.y + 14, CARD.width - 160
        self._text(surface, fit_text(self.font, self.ability["name"], room - 130), (x, y), colour if any(c > 90 for c in colour) else WHITE,
                   font=self.font)
        over = self.price > ba.TOO_MUCH
        self._text(surface, f"{self.price}% TP", (x + room, y + 2), RED if over else GAUGE, font=self.font, right=True)
        bar = pygame.Rect(x, y + 40, room, 10)
        surface.fill((60, 20, 20), bar)
        share = min(1.0, self.price / ba.TOO_MUCH)
        surface.fill(RED if over else GAUGE, (bar.x, bar.y, round(bar.width * share), bar.height))
        y += 58
        if over:
            self._text(surface, f"Too powerful to use: the most is {ba.TOO_MUCH}%. A server can let it be used at {ba.TOO_MUCH}%.",
                       (x, y), RED, font=self.tiny)
            y += 22
        facts = ba.facts(self.ability) or "Pick what it does on the right."
        own = self.ability["words"]
        spare = CARD.bottom - 10 - y - (22 * min(2, len(wrap_text(self.tiny, own, room))) if own else 0)
        font, step = self.small, 26
        if len(wrap_text(font, facts, room)) * step > spare:
            font, step = self.tiny, 19
        lines = wrap_text(font, facts, room)
        most = max(1, spare // step)
        if len(lines) > most:
            lines = lines[:most - 1] + [fit_text(font, " ".join(lines[most - 1:]), room)]
        for line in lines:
            self._text(surface, line, (x, y), WHITE, font=font)
            y += step
        for line in wrap_text(self.tiny, own, room)[:2] if own else []:
            self._text(surface, line, (x, y + 4), GREY, font=self.tiny)
            y += 20
        self.hot.append(Hot(CARD, None, "The SOUL's name, its price in TP and what it really does: this is what others see."))
        if self.show is not None:
            self._draw_effect(surface, left + 35, top + 35, self.time - self.show)

    def _draw_effect(self, surface, x, y, t):
        kind = self.model["effect"]
        if kind == "flash":
            if t < 0.25:
                veil = pygame.Surface(CARD.size)
                veil.fill(WHITE)
                veil.set_alpha(round(effects.flash_alpha(170) * (1 - t / 0.25)))
                surface.blit(veil, CARD)
        elif kind == "shake":
            if t < 0.35:
                strength, length = effects.gentle_shake(7, 0.35)
                dx, dy = effects.shake2(t, length, strength)
                part = surface.subsurface(CARD).copy()
                surface.fill((0, 0, 0), CARD)
                surface.blit(part, (CARD.x + dx, CARD.y + dy))
        elif kind != "none" and not effects.done(kind, t):
            effects.draw(surface, kind, x, y, t, scale=effects.SCREEN)

    def _draw_says(self, surface):
        self._text(surface, "What the battle says", (SAYS.x, SAYS.y - 22), GREY, font=self.tiny)
        _frame(surface, SAYS)
        line = ba.battle_line(self.ability, self.who, "the enemy")
        font = self.font if self._width(line, self.font) <= SAYS.width - 40 else self.small
        for i, words in enumerate(wrap_text(font, line, SAYS.width - 40)[:2]):
            self._text(surface, words, (SAYS.x + 20, SAYS.y + (20 if font is self.font else 10) + i * 26), WHITE, font=font)

    def _draw_try(self, surface):
        self._text(surface, "Its SOUL in the box: arrow keys", (TRY.x, TRY.y - 24), GREY, font=self.tiny)
        pygame.draw.rect(surface, WHITE, TRY.inflate(6, 6), width=3)
        souldraw.draw_soul(surface, TRY.x + self.soul[0], TRY.y + self.soul[1], self.model["soul"], outline="red",
                           size=self._in_box("tiny"))
        self.hot.append(Hot(TRY, None, "How fast and how big your SOUL is while it works."))

    def _draw_sums(self, surface):
        """How the price adds up."""
        x, y, right = SUMS.x, SUMS.y, SUMS.right - 6
        self._text(surface, "What it costs", (x, y), GREY, font=self.tiny)
        y += 24
        if not self.ability["parts"]:
            self._text(surface, "Nothing yet.", (x, y), GREY, font=self.tiny)
            return
        for part in self.ability["parts"]:
            what = ba.PARTS[part["part"]]
            more = [STEPS[part["step"]].lower()] + ([TURN_NAMES[part["turns"]]] if what.lasts else []) \
                + (["every enemy" if what.foe else "everyone"] if part.get("all") else [])
            self._text(surface, f"{what.name} ({', '.join(more)})", (x, y), WHITE, font=self.tiny)
            self._text(surface, f"{round(ba.part_cost(part))}%", (right, y), WHITE, font=self.tiny, right=True)
            y += 16
        for drawback in self.ability["drawbacks"]:
            name, _does, share = ba.DRAWBACKS[drawback]
            self._text(surface, name, (x, y), OK, font=self.tiny)
            self._text(surface, f"{round((1 - share) * 100)}% off", (right, y), OK, font=self.tiny, right=True)
            y += 16
        pygame.draw.line(surface, DARK, (x, y + 4), (right, y + 4))
        self._text(surface, "In all", (x, y + 8), GAUGE, font=self.tiny)
        self._text(surface, f"{self.price}% TP", (right, y + 8), RED if self.price > ba.TOO_MUCH else GAUGE, font=self.tiny, right=True)


def _frame(surface, rect):
    surface.fill((0, 0, 0), rect)
    pygame.draw.rect(surface, WHITE, rect, width=3)
