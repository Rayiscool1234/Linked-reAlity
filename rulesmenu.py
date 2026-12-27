"""The Rules screen: a server's rules in tabs (Rules, Looks and voices, Items, Stats,
Battles, and since 16c.5 Placing).

    screen = RulesScreen(panel, center, font, small_font)
    screen.open(rules, world, mode, title, ...)      # mode: "view", "agree" or "edit"
    screen.tick(dt) every frame while it's open (the "I agree" countdown)
    screen.menu goes in the game's list of menus

"view"  shows them (players: from the picker or the pause menu).
"agree" shows them with "I agree" (it works after AGREE_DELAY seconds) and "Leave".
"edit"  lets the host change them; Save hands a new ServerRules to on_save.

The Rules tab, when editing, also has "Players on other versions" (16b.5): let them in
with a warning, or turn them away. It's greyed out (saying why) when the server's version
doesn't have it (open(..., versions=False), for an admin on an older server).

The Placing tab (16c.5) says who may place things in rooms while the server runs: nobody,
staff (the default) or everyone, and for everyone how many things each and in which rooms.
open(..., placing=False) greys it out on a server whose version doesn't have it.

The People tab (19f.3) is for servers where players act as the world's own characters: each
can be shown, hidden, or step aside while the player who acts as them is online (people.py;
open(..., players=[(player id, name)]) says who can be picked). Travel doors are switched
there too.
"""
import math
from typing import Any

import pygame

from patterns import PatternBook
from assets import LOOK, PORTRAITS, VOICE, Asset, Checker, character_portraits, list_looks, list_voices
import builtabilities   # (19f.2)
from companions import BACK_NAMES   # (20b)
import people as people_lib   # (19f.3)
from abilities import ABILITIES, ELEMENT_NAMES, ELEMENTS, spell_for
from battle import SPELLS
from characters import list_characters
from serverrules import CAN_TURN_OFF, LIVE_PLACING, MAX_RULE_TEXT, MAX_RULES, OTHER_VERSIONS, StatLimit, stat_choices
from ui import (GREY, WHITE, YELLOW, Button, Columns, Cycle, Label, ListBox, Menu, Row, Tabs, TextBlock, TextField,
                Toggle, Widget, play_sound, wrap_text)
from versions import MISSING as VERSION_MISSING

TABS = ("Rules", "Looks", "Items", "Stats", "Battles", "Fights", "Magic", "Placing", "People")   # (Magic: 19f.1; People: 19f.3; Fights: 20.5a)
SERIOUS_NAMES = {"rooms": "Agreed, or marked rooms", "agree": "Only when both agree", "off": "Off"}   # (20.5a; 20.5c: "rooms")
MONEY_PARTS, LV_GAPS = (0, 5, 10, 25, 50, 100), (0, 1, 2, 3, 5, 10, 20)   # (20.5c)
SERIOUS_EXP_NAMES = {"none": "None", "finish": "For finishing", "win": "For any win"}
OLD_SPELL_NAMES = {None: "As the world says", True: "On", False: "Off"}
LIVE_NAMES = {"off": "Off", "staff": "Staff only", "everyone": "Everyone"}
LIVE_LIMITS = (1, 3, 5, 10, 20, 50)
BATTLE_NAMES = {"all": "Allowed", "world": "Only the world's", "off": "Off"}
GAME_OVER_NAMES = {None: "The world decides", True: "Yes", False: "No (\"You lose\")"}
SPELL_MODES = {"any": "Any spell", "only": "Only these"}
CHOOSE_TIMES = (15, 30, 60, 120)
ATTACK_MODES = {"any": "Any", "only": "Only these"}
OWN_BULLETS = (50, 100, 150, 200, 300, 400)       # players' own attacks' limits (15b)
OWN_SPEEDS = (250, 350, 450, 600, 800, 1000)
OWN_LENGTHS = (4, 6, 8, 10, 15, 20)
BUILT_MOST = (20, 30, 40, 50, 60, 70, 80, 90, 100)   # (19f.2) a built ability's highest price here
AGREE_DELAY = 5.0
BODY = (940, 390)
SIDE_BY_SIDE = 860        # (19.5) how wide two columns of settings are
NOT_ALLOWED_COLOR = (255, 140, 140)
MODE_NAMES = {"any": "Any", "approved": "Approved only", "world": "The world's own"}
PORTRAIT_NAMES = {"any": "Any", "approved": "Approved only", "none": "None"}
VERSION_NAMES = {"let_in": "Let in with a warning", "turn_away": "Turn away"}   # (16b.5)


class Stack(Widget):
    """A fixed-size area with widgets stacked from its top, so tabs of different lengths
    don't move the tab bar around."""

    def __init__(self, size, spacing=8):
        super().__init__()
        self.rect = pygame.Rect(0, 0, *size)
        self.spacing = spacing
        self.widgets = []

    def set_widgets(self, widgets):
        self.widgets = widgets
        self.set_center(self.rect.center)

    def set_center(self, center):
        self.rect.center = center
        y = self.rect.top
        for widget in self.widgets:
            if hasattr(widget, "measure"):
                widget.measure()
            widget.set_center((self.rect.centerx, y + widget.rect.height // 2))
            y += widget.rect.height + self.spacing

    def update(self, pos):
        for widget in self.widgets:
            widget.update(pos)

    def draw(self, surface):
        for widget in self.widgets:
            widget.draw(surface)

    def handle_event(self, evt):
        for widget in list(self.widgets):
            widget.handle_event(evt)

    def reset(self):
        for widget in self.widgets:
            widget.reset()


class RuleList(Widget):
    """The written rules, numbered and wrapped; the mouse wheel scrolls. With on_select,
    clicking a rule picks it (for editing)."""

    PAD = 10
    number_w: int
    total: int

    def __init__(self, font_obj, width, height, on_select=None):
        super().__init__()
        self.font = font_obj
        self.rect = pygame.Rect(0, 0, width, height)
        self.on_select = on_select
        self.rules = []
        self.selected: Any = None
        self.scroll = 0
        self.blocks = []        # (top, height, [lines]) per rule
        self._mouse = (-1, -1)

    def set_rules(self, rules, selected=None):
        self.rules = list(rules)
        self.selected = selected if selected is not None and 0 <= selected < len(self.rules) else None
        line_h = self.font.get_height()
        number_w = self.font.size(f"{max(len(self.rules), 1)}. ")[0]
        self.number_w = number_w
        self.blocks, y = [], 0
        for rule in self.rules:
            lines = wrap_text(self.font, rule, self.rect.width - 2 * self.PAD - number_w - 14)
            height = len(lines) * line_h + 10
            self.blocks.append((y, height, lines))
            y += height
        self.total = y
        self.scroll = min(self.scroll, self._max_scroll())
        if self.selected is not None:
            top, height, _ = self.blocks[self.selected]
            if top < self.scroll:
                self.scroll = top
            elif top + height > self.scroll + self.rect.height:
                self.scroll = top + height - self.rect.height

    def _max_scroll(self):
        return max(0, getattr(self, "total", 0) - self.rect.height + 2 * self.PAD)

    def update(self, pos):
        self._mouse = pos

    def handle_event(self, evt):
        if evt.type == pygame.MOUSEWHEEL and self.rect.collidepoint(self._mouse):
            self.scroll = min(max(0, self.scroll - evt.y * 40), self._max_scroll())
        elif (evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1 and self.on_select
              and self.rect.collidepoint(evt.pos)):
            y = evt.pos[1] - self.rect.top - self.PAD + self.scroll
            for i, (top, height, _lines) in enumerate(self.blocks):
                if top <= y < top + height:
                    self.selected = i
                    self.on_select(i)
                    play_sound("click")
                    break

    def takes_keys(self):   # (19.5: ui.KeyCursor; reading them, the arrows scroll)
        return bool(self.rules) and (self.on_select is not None or self._max_scroll() > 0)

    def key_move(self, dx, dy):
        if not dy:
            return False
        if self.on_select is None:
            new = min(max(0, self.scroll + dy * 40), self._max_scroll())
            moved, self.scroll = new != self.scroll, new
            return moved
        new = 0 if self.selected is None else self.selected + dy
        if not 0 <= new < len(self.rules):
            return False
        self.set_rules(self.rules, new)
        self.on_select(new)
        play_sound("hover")
        return True

    def heart_at(self):
        top, height, _lines = self.blocks[self.selected] if self.selected is not None else (0, 0, ())
        return self.rect.left - 20, self.rect.top + (max(8, min(self.rect.height - 8, top + height // 2 - self.scroll))
                                                     if height else self.rect.height // 2) - 7

    def draw(self, surface):
        w, h = self.rect.size
        canvas = pygame.Surface((w, h), pygame.SRCALPHA)
        line_h = self.font.get_height()
        if not self.rules:
            text = self.font.render("No written rules.", True, GREY)
            canvas.blit(text, ((w - text.get_width()) // 2, (h - text.get_height()) // 2))
        for i, (top, height, lines) in enumerate(self.blocks):
            y = top + self.PAD - self.scroll
            if y + height < 0 or y > h:
                continue
            chosen = i == self.selected
            if chosen:
                canvas.fill((60, 60, 60), (0, y - 4, w, height))
                canvas.fill(YELLOW, (0, y - 4, 4, height))
            color = YELLOW if chosen else WHITE
            canvas.blit(self.font.render(f"{i + 1}.", True, GREY), (self.PAD + 4, y))
            for n, line in enumerate(lines):
                canvas.blit(self.font.render(line, True, color), (self.PAD + 14 + self.number_w, y + n * line_h))
        if self._max_scroll() > 0:
            track = h - 8
            thumb = max(24, track * h // max(1, self.total + 2 * self.PAD))
            top = 4 + (track - thumb) * self.scroll // self._max_scroll()
            canvas.fill(GREY, (w - 10, top, 5, thumb))
        pygame.draw.rect(canvas, WHITE, canvas.get_rect(), width=2)
        surface.blit(canvas, self.rect)


class RulesScreen:
    versions_ok: bool
    live_ok: bool
    shops_ok: bool
    trades_ok: bool
    magic_ok: bool
    people_ok: bool
    parties_ok: bool
    companions_ok: bool
    own_ok: bool
    serious_ok: bool
    marked_ok: bool
    players: list
    cast: Any
    person: Any
    built_ok: bool
    share_ok: bool
    character_note: Any
    base_note: str
    unknown_prints: Any

    def __init__(self, panel, center, font, small):
        self.font, self.small = font, small
        self.menu = Menu(panel, center, size=(1040, None), padding=(40, 20), spacing=8)
        self.mode = "view"
        self.tab = 0
        self.rules = None
        self.world = None
        self.waited = 0.0
        self.dirty = False
        self.warned = False
        self.callbacks = {}
        self.title = Label("Rules", font)
        self.note = TextBlock(small, 940, lines=2, align="center")
        self.body = Stack(BODY)
        self.tabs = Tabs(small, BODY[0] + 28, [(name, None, self.body) for name in TABS],   # (19.5: the same tabs as every menu)
                         on_change=lambda name: self.show_tab(TABS.index(name)))
        self.tab_buttons = self.tabs.heads
        self.agree_button = Button("I agree", font, (0, 0), self._agree)
        self.leave_button = Button("Leave", font, (0, 0), lambda: self._call("on_leave"))
        self.save_button = Button("Save", font, (0, 0), self._save)
        self.back_button = Button("Back", font, (0, 0), self.back)
        self.footer = Row([self.back_button], spacing=60)
        for widget in (self.title, self.note, self.tabs, self.footer):
            self.menu.add(widget)
        self._build_widgets()

    # --- Opening and closing ---

    @property
    def visible(self):
        return self.menu.visible

    def open(self, rules, world, mode="view", title="Rules", note=None, character_note=None,
             editable=True, versions=True, placing=True, shops=True, trades=True, share=True, magic=True, built=True,
             people=True, parties=True, companions=True, own_companions=True, serious=True, marked=True, players=(), **callbacks):
        """callbacks: on_back(), on_agree(), on_leave(), on_save(rules) as the mode needs
        (on_save returns a problem to show, or None); live: what to say after saving.
        versions: False when the server's version has no rule for other versions."""
        self.rules = rules.copy()
        self.versions_ok = versions
        self.live_ok = placing
        self.shops_ok = shops   # (16d) False: the server's version has no player shops
        self.trades_ok = trades   # (16e) False: ...nor trades
        self.magic_ok = magic     # (19f.1) False: ...nor SOUL abilities
        self.people_ok = people   # (19f.3) False: ...nor the People tab
        self.parties_ok = parties   # (20a) False: ...nor parties
        self.companions_ok = companions   # (20b) False: ...nor companions
        self.own_ok = own_companions      # (20c) ...nor players' own
        self.serious_ok = serious         # (20.5a) False: ...nor serious fights
        self.marked_ok = marked           # (20.5c) False: ...nor marked rooms
        self.players = list(players)   # (19f.3) [(player id, name)] who can act as someone
        self.cast = None               # (19f.3) the world's characters, once the tab asks
        self.person = None             # (19f.3) the picked one's key
        self.built_ok = built     # (19f.2) False: ...nor limits for the ones players build
        self.share_ok = share and versions   # (17a) False: ...nor sharing its world (older than 16b.5 can't either)
        self.world = world
        self.mode = mode if mode != "edit" or editable else "view"
        self.callbacks = callbacks
        self.character_note = character_note
        self.waited = 0.0
        self.dirty = self.warned = False
        self.title.set_text(title)
        notes = [note] if note else []
        if mode == "edit" and not editable:
            notes.append("Editing is turned off for this server (\"editing\": false in rules.json).")
        self.base_note = " ".join(notes)
        self.note.set_lines([(self.base_note, GREY)] if self.base_note else [])
        self.footer.widgets = {"view": [self.back_button], "agree": [self.agree_button, self.leave_button],
                               "edit": [self.save_button, self.back_button]}[self.mode]
        self._refresh_agree()
        self.menu.open()
        self.show_tab(0)

    def close(self):
        self.menu.close()
        for field in (self.rule_field, self.max_field):
            field.blur()

    def back(self):
        """Back (or Escape). Agreeing can't be skipped; unsaved edits ask once."""
        if self.mode == "agree":
            return
        if self.mode == "edit" and self.dirty and not self.warned:
            self.warned = True
            self._say("Some changes aren't saved. Press Back again to drop them.", YELLOW)
            return
        self.close()
        self._call("on_back")

    def tick(self, dt):
        if self.visible and self.mode == "agree" and self.waited < AGREE_DELAY:
            self.waited += dt
            self._refresh_agree()

    def _refresh_agree(self):
        left = AGREE_DELAY - self.waited
        self.agree_button.enabled = left <= 0
        self.agree_button.set_text("I agree" if left <= 0 else f"I agree ({math.ceil(left)})")

    def _agree(self):
        if self.waited >= AGREE_DELAY:
            self.close()
            self._call("on_agree")

    def _save(self):
        self._apply_rule_field_if_new()
        problem = self._call("on_save", self.rules.copy())   # None when it worked
        if problem:
            self._say(problem, NOT_ALLOWED_COLOR)
        else:
            self.dirty = self.warned = False
            self._say("Saved." if self.callbacks.get("live") is None else self.callbacks["live"], WHITE)
            self.show_tab(self.tab)

    def _call(self, name, *args):
        callback: Any = self.callbacks.get(name)
        return callback(*args) if callback else None

    def _say(self, text, color=GREY):
        lines = [(self.base_note, GREY)] if self.base_note else []
        self.note.set_lines(lines + [(text, color)])

    def _changed(self):
        self.dirty, self.warned = True, False
        self.note.set_lines([(self.base_note, GREY)] if self.base_note else [])
        self.body.set_center(self.body.rect.center)   # a choice's new text can be wider

    # --- Tabs ---

    def show_tab(self, index):
        self.tab = index
        self.tabs.show(TABS[index])
        editing = self.mode == "edit"
        builder = (self._rules_tab, self._looks_tab, self._items_tab, self._stats_tab, self._battles_tab,
                   self._fights_tab, self._magic_tab, self._placing_tab, self._people_tab)[index]
        self.body.set_widgets(builder(editing))
        self.menu.layout()

    def _build_widgets(self):
        f, s = self.font, self.small
        # Rules
        self.rule_list = RuleList(s, BODY[0], BODY[1])
        self.rule_edit_list = RuleList(s, BODY[0], 180, on_select=self._pick_rule)   # (230 before 16b.5)
        self.rule_field = TextField(s, BODY[0], MAX_RULE_TEXT, lines=2, placeholder="Write a rule...",
                                    on_enter=self._add_rule)
        self.rule_buttons = Row([Button("Add", f, (0, 0), self._add_rule),
                                 Button("Change", f, (0, 0), self._change_rule),
                                 Button("Remove", f, (0, 0), self._remove_rule),
                                 Button("Up", f, (0, 0), lambda: self._move_rule(-1)),
                                 Button("Down", f, (0, 0), lambda: self._move_rule(1))], spacing=34)
        self.versions_mode = Cycle("Players on other versions", s, list(OTHER_VERSIONS), "let_in",
                                   self._set_versions, VERSION_NAMES, padding=4)
        self.versions_note = Label("Players on other versions: " + VERSION_MISSING[0].lower() + VERSION_MISSING[1:],
                                   s, color=GREY, padding=4)
        self.versions_ok = True
        self.share_mode = Cycle("Share the world", s, ["yes", "no"], "yes", self._set_share,
                                {"yes": "Yes", "no": "No"}, padding=4)   # (17a)
        # Placing (16c.5)
        self.live_text = TextBlock(s, BODY[0], lines=6)
        self.live_mode = Cycle("Placing things in rooms", s, list(LIVE_PLACING), "staff", self._set_live,
                               LIVE_NAMES, padding=4)
        self.live_limit = Cycle("Things each player may have placed", s, list(LIVE_LIMITS), 10, self._set_live,
                                {n: str(n) for n in LIVE_LIMITS}, padding=4)
        self.live_rooms_mode = Cycle("Rooms players may place in", s, ["all", "only"], "all", self._set_live_rooms,
                                     {"all": "Every room", "only": "Only these"}, padding=4)
        self.live_room_list = ListBox(f, s, BODY[0], rows=3, on_select=self._toggle_live_room,
                                      empty_text="This world has no rooms", toggles=True)
        # Serious fights (20.5a)
        self.serious_text = TextBlock(s, BODY[0], lines=15)
        self.serious_note = TextBlock(s, BODY[0], lines=11)   # (20.5c: under what the owner can change)
        self.serious_mode = Cycle("Serious fights", s, list(SERIOUS_NAMES), "agree", self._set_serious, SERIOUS_NAMES, padding=4)
        self.serious_exp = Cycle("EXP for the winner", s, list(SERIOUS_EXP_NAMES), "none", self._set_serious, SERIOUS_EXP_NAMES, padding=4)
        self.serious_crew = Toggle("Companions in them", s, True, self._set_serious, padding=4)   # (20.5b)
        self.serious_money = Cycle("Money lost when finished", s, list(MONEY_PARTS), 0, self._set_serious, padding=4)   # (20.5c)
        self.serious_gap = Cycle("Safe when their LV is lower by", s, list(LV_GAPS), 5, self._set_serious, padding=4)
        self.serious_help = Toggle("Others can help the smaller side", s, True, self._set_serious, padding=4)
        # Companions (20b): on the People tab
        self.companions_mode = Cycle("Companions", s, [True, False], True, self._set_companions, {True: "On", False: "Off"}, padding=4)
        self.companion_twice = Cycle("Same one", s, [None, False, True], None, self._set_companions,
                                     {None: "World decides", False: "One shows", True: "Both show"}, padding=4)
        self.companion_back = Cycle("Coming back", s, [None, *BACK_NAMES], None, self._set_companions,
                                    {None: "World decides", "kept": "LV kept", "as_left": "As they left", "caught_up": "Player's LV"},
                                    padding=4)
        self.companion_own = Cycle("Players' own", s, [None, True, False], None, self._set_companions,   # (20c)
                                   {None: "World decides", True: "Allowed", False: "Not allowed"}, padding=4)
        # People (19f.3)
        self.people_text = TextBlock(s, BODY[0], lines=2)
        self.people_words = TextBlock(s, BODY[0], lines=5)   # (20b) for players
        self.travel_mode = Cycle("Travel doors", s, [True, False], True, self._set_travel, {True: "On", False: "Off"}, padding=4)
        self.games_mode = Cycle("Games at signs", s, [True, False], True, self._set_games, {True: "On", False: "Off"}, padding=4)
        self.parties_mode = Cycle("Parties", s, [True, False], True, self._set_parties, {True: "On", False: "Off"}, padding=4)   # (20a)
        self.people_list = ListBox(s, s, BODY[0], rows=3, on_select=self._pick_person,
                                   empty_text="This world has no characters with a name and a look")
        self.person_mode = Cycle("They", s, list(people_lib.MODES), "show", self._set_person,
                                 {"show": "are shown", "hide": "are hidden", "aside": "step aside"}, padding=4)
        self.person_player = Cycle("Played by", s, [None], None, self._set_person_player, {None: "Nobody yet"}, padding=4)
        # Looks & Voices
        self.looks_text = TextBlock(s, BODY[0], lines=12)
        self.use_world = Toggle("Use the world's own rules", s, True, self._toggle_world_rule)
        self.look_mode = Cycle("Looks", s, list(MODE_NAMES), "any", self._set_character, MODE_NAMES, padding=4)
        self.voice_mode = Cycle("Voices", s, list(MODE_NAMES), "any", self._set_character, MODE_NAMES, padding=4)
        self.outcome = Cycle("If not allowed", s, ["stand_in", "block"], "stand_in", self._set_character,
                             {"stand_in": "Wear a stand-in", "block": "Can't join"}, padding=4)
        self.stand_look = Cycle("Stand-in look", s, ["player"], "player", self._set_character, padding=4)
        self.stand_voice = Cycle("Stand-in voice", s, ["default"], "default", self._set_character, padding=4)
        self.portrait_mode = Cycle("Portraits", s, list(PORTRAIT_NAMES), "any", self._set_character,
                                   PORTRAIT_NAMES, padding=4)
        self.approving = Cycle("Approved", s, [LOOK, VOICE, PORTRAITS], LOOK,
                               lambda _v: self._refresh_approvals(),
                               {LOOK: "looks (click to approve)", VOICE: "voices (click to approve)",
                                PORTRAITS: "portraits (click to approve)"})
        self.approval_list = ListBox(f, s, BODY[0], rows=2, on_select=self._toggle_approval,
                                     empty_text="No looks or voices to approve", toggles=True)
        # Items
        self.items_mode = Cycle("Items", s, ["any", "only"], "any", self._set_items_mode,
                                {"any": "Every item counts", "only": "Only the allowed ones"})
        self.items_text = Label("", s, color=GREY)
        self.item_list = ListBox(f, s, BODY[0], rows=3, on_select=self._toggle_item,
                                 empty_text="This world has no items", toggles=True)
        self.shops_mode = Cycle("Player shops (/shop)", s, list(LIVE_NAMES), "everyone", self._set_shops,
                                LIVE_NAMES, padding=4)   # (16d)
        self.shops_text = Label("", s, color=GREY)
        self.trades_mode = Cycle("Trades", s, list(LIVE_NAMES), "everyone", self._set_trades,
                                 LIVE_NAMES, padding=4)   # (16e)
        self.trades_text = Label("", s, color=GREY)
        # Stats
        self.stats_text = Label("", s, color=GREY)
        self.stat_list = ListBox(f, s, BODY[0], rows=3, on_select=self._pick_stat)
        self.stat_shown = Toggle("Shown in menus", s, True, self._set_stat_flags)
        self.stat_counts = Toggle("Changes", s, True, self._set_stat_flags)
        self.max_field = TextField(s, 140, 6, placeholder="none", on_enter=self._set_stat_max)
        # Battles
        self.battle_text = TextBlock(s, BODY[0], lines=12)
        self.battle_mode = Cycle("Battles", s, list(BATTLE_NAMES), "all", self._set_battles, BATTLE_NAMES, padding=4)
        self.game_over_mode = Cycle("Game Over", s, [None, True, False], None, self._set_battles, GAME_OVER_NAMES, padding=4)
        self.rewards_toggle = Toggle("EXP and money for winning", s, True, self._set_battles, padding=4)
        self.spell_mode = Cycle("Spells", s, list(SPELL_MODES), "any", self._set_battles, SPELL_MODES, padding=4)
        self.spell_list = ListBox(s, s, BODY[0], rows=2, on_select=self._toggle_spell, toggles=True)
        self.coop_toggle = Toggle("Co-op (others can join)", s, True, self._set_battles, padding=4)
        self.pvp_toggle = Toggle("Battles between players", s, True, self._set_battles, padding=4)
        self.pvp_states_toggle = Toggle("SOUL states between players", s, True, self._set_battles, padding=4)   # (19a)
        self.soul_lock_toggle = Toggle("Keep SOUL colours", s, False, self._set_battles, padding=4)
        # Magic (19f.1)
        self.magic_ok = True
        self.magic_text = TextBlock(s, BODY[0], lines=9)
        self.old_spells_mode = Cycle("Players' old spells", s, [None, True, False], None, self._set_magic,
                                     OLD_SPELL_NAMES, padding=4)
        self.kind_lock_toggle = Toggle("Stay human or monster", s, False, self._set_magic, padding=4)
        self.magic_note = TextBlock(s, BODY[0], lines=1)
        self.magic_list = ListBox(s, s, BODY[0], rows=3, on_select=self._toggle_magic, toggles=True)
        self.built_ok = True   # (19f.2) abilities players build for a SOUL of their own colour
        self.built_toggle = Toggle("Built abilities", s, True, self._set_magic, padding=4)
        self.built_duels_toggle = Toggle("Also between players", s, True, self._set_magic, padding=4)
        self.built_most = Cycle("Highest cost", s, list(BUILT_MOST), 100, self._set_magic, {n: f"{n}% TP" for n in range(101)}, padding=4)
        self.built_strong = Toggle("Over 100% works at 100%", s, False, self._set_magic, padding=4)
        self.attack_mode = Cycle("Attacks", s, list(ATTACK_MODES), "any", self._set_battles, ATTACK_MODES, padding=4)
        self.choose_time = Cycle("Time to choose", s, list(CHOOSE_TIMES), 30, self._set_battles,
                                 {t: f"{t} s" for t in CHOOSE_TIMES}, padding=4)
        self.own_toggle = Toggle("Own attacks", s, True, self._set_battles, padding=4)
        self.own_bullets = Cycle("Bullets", s, list(OWN_BULLETS), 200, self._set_battles, padding=4)
        self.own_speed = Cycle("Speed", s, list(OWN_SPEEDS), 450, self._set_battles, padding=4)
        self.own_length = Cycle("Length", s, list(OWN_LENGTHS), 10, self._set_battles,
                                {n: f"{n} s" for n in OWN_LENGTHS}, padding=4)
        self.stat_max_row = Row([Label("At most", s), self.max_field,
                                 Button("Set", s, (0, 0), self._set_stat_max),
                                 Button("No limit", s, (0, 0), self._clear_stat_max)], spacing=18)

    # --- Rules tab ---

    def _rules_tab(self, editing):
        if not editing:
            self.rule_list.set_rules(self.rules.rules)
            return [self.rule_list]
        self.rule_edit_list.set_rules(self.rules.rules, self.rule_edit_list.selected)
        self.versions_mode.set_value(self.rules.other_versions)
        versions = self.versions_mode if self.versions_ok else self.versions_note   # (greyed out, saying why)
        if not self.share_ok:   # (an older server can't share its world: no row)
            return [self.rule_edit_list, self.rule_field, self.rule_buttons, versions]
        self.share_mode.set_value("yes" if self.rules.share_world else "no")
        return [self.rule_edit_list, self.rule_field, self.rule_buttons,
                Row([versions, self.share_mode], spacing=30)]   # (17a: sharing the world with joiners beside it)

    def _set_versions(self, value):
        self.rules.other_versions = value
        self._changed()

    def _set_share(self, value):
        self.rules.share_world = value == "yes"
        self._changed()

    # --- Placing (16c.5) ---

    def _placing_tab(self, editing):
        rules = self.rules
        words = {"off": "Nobody can place things in rooms here. What's placed stays, and staff can remove it.",
                 "staff": "The owner, admins and moderators can place anything in rooms (/place), edit a whole "
                          "room (Pause > Edit this room), and change or remove things (F).",
                 "everyone": "Staff can place anything. Players can place people, signs and decorations that "
                             f"only say words: up to {rules.live_limit} each"
                             + (" in any room." if rules.live_rooms is None else
                                f", in {len(rules.live_rooms)} room{'s' if len(rules.live_rooms) != 1 else ''}.")}
        self.live_text.set_lines([(words[rules.live_placing], GREY)]
                                 + ([("This server's version doesn't have placing.", GREY)] if not self.live_ok else []))
        if not editing or not self.live_ok:
            return [self.live_text]
        self.live_mode.set_value(rules.live_placing)
        widgets: list = [self.live_text, self.live_mode]
        if rules.live_placing == "everyone":
            self.live_limit.set_value(rules.live_limit if rules.live_limit in LIVE_LIMITS else 10)
            self.live_rooms_mode.set_value("all" if rules.live_rooms is None else "only")
            widgets += [self.live_limit, self.live_rooms_mode]
            if rules.live_rooms is not None:
                self._refresh_live_rooms()
                widgets.append(self.live_room_list)
        return widgets

    def _people_tab(self, editing):
        """(19f.3) The world's characters, and whether they're here, and travel doors."""
        rules = self.rules
        if not self.people_ok:
            self.people_text.set_lines([("This server's version doesn't have this.", GREY)])
            return [self.people_text]
        if self.cast is None:
            self.cast = people_lib.listed(self.world.root)
        cast = [c for c in self.cast if editing or c.key in rules.people]
        cast.sort(key=lambda c: c.key not in rules.people)   # (the ones that differ first; else as they come)
        self.shown_cast = cast

        def rooms(c):
            return f"in {len(c.rooms)} room{'s' if len(c.rooms) != 1 else ''}"
        self.people_list.set_items([(c.name, f"{people_lib.says(rules.people.get(c.key))}  -  {rooms(c)}",
                                     YELLOW if c.key in rules.people else WHITE) for c in cast],
                                   next((i for i, c in enumerate(cast) if c.key == self.person), None))
        if not editing:
            lines = [(f"Travel doors are {'on' if rules.travel else 'off'} here, and games at signs are "
                      f"{'on' if rules.games else 'off'}."
                      + (f" Players {'can' if rules.parties else 'can' + chr(39) + 't'} make parties." if self.parties_ok else ""), GREY),
                     *([(f"Companions: {self._companion_words()}.", GREY)] if self.companions_ok else []),   # (20b)
                     ("These characters are hidden, or step aside while a player acts as them:" if cast
                      else "Every character of the world is here.", GREY)]
            self.people_words.set_lines(lines)
            return [self.people_words] + ([self.people_list] if cast else [])
        self.travel_mode.set_value(rules.travel)
        picked: Any = next((c for c in cast if c.key == self.person), None)
        self.people_text.set_lines([("When players act as the world's characters: someone who steps aside is gone while "
                                     "their player is online. Hiding someone can stop a story that needs them.", GREY)])
        self.games_mode.set_value(rules.games)
        self.parties_mode.set_value(rules.parties)
        switches = [self.travel_mode, self.games_mode] + ([self.parties_mode] if self.parties_ok else []) \
            + ([self.companions_mode] if self.companions_ok else [])   # (20b)
        self.companions_mode.set_value(rules.companions)   # (20b)
        self.companion_twice.set_value(rules.companion_twice)
        self.companion_back.set_value(rules.companion_back)
        self.companion_own.set_value(rules.companion_own)
        self.companion_twice.enabled = self.companion_back.enabled = self.companion_own.enabled = rules.companions
        widgets = [Row(switches, spacing=40)]
        if self.companions_ok:
            widgets.append(Row([self.companion_twice, self.companion_back] + ([self.companion_own] if self.own_ok else []), spacing=24))
        widgets += [self.people_text, self.people_list]
        if picked is None:
            return widgets + [Label("Click a character to change them.", self.small, color=GREY, padding=4)]
        entry = rules.people.get(picked.key, {"mode": "show"})
        self.person_mode.set_value(entry["mode"])
        row = [self.person_mode]
        if entry["mode"] == "aside":
            players = dict(self.players)
            if entry.get("player"):
                players.setdefault(entry["player"], entry["name"])
            self.person_player.set_options([None] + list(players), entry.get("player"), {None: "Nobody yet", **players})
            row.append(self.person_player)
        return widgets + [Row(row, spacing=40)]

    def set_players(self, players):
        """(19f.3) Who can act as a character, once that's known (or someone came)."""
        if list(players) != self.players:
            self.players = list(players)
            if TABS[self.tab] == "People":
                self.show_tab(self.tab)

    def _pick_person(self, index):
        self.person = self.shown_cast[index].key
        self.show_tab(self.tab)

    def _set_travel(self, value):
        self.rules.travel = value
        self._changed()

    def _set_games(self, value):
        self.rules.games = value
        self._changed()

    def _set_companions(self, _value=None):
        """(20b) Companions: whether they come along, the same one twice in a party, what one comes back with."""
        self.rules.companions = self.companions_mode.value
        self.rules.companion_twice, self.rules.companion_back = self.companion_twice.value, self.companion_back.value
        self.rules.companion_own = self.companion_own.value   # (20c)
        self.companion_twice.enabled = self.companion_back.enabled = self.companion_own.enabled = self.rules.companions
        self._changed()

    def _set_parties(self, value):
        self.rules.parties = value
        self._changed()

    def _set_person(self, mode):
        if mode == "show":
            self.rules.people.pop(self.person, None)
        elif len(self.rules.people) < people_lib.MAX_PEOPLE or self.person in self.rules.people:
            self.rules.people[self.person] = {"mode": mode}
        self._changed()
        self.show_tab(self.tab)

    def _set_person_player(self, player):
        entry = {"mode": "aside"}
        if player is not None:
            name = dict(self.players).get(player) or self.rules.people.get(self.person, {}).get("name") or "?"
            entry.update(player=player, name=name)
        self.rules.people[self.person] = entry
        self._changed()
        self.show_tab(self.tab)

    def _set_live(self, _value):
        self.rules.live_placing = self.live_mode.value
        if self.live_limit.value in LIVE_LIMITS:
            self.rules.live_limit = self.live_limit.value
        self._changed()
        self.show_tab(self.tab)

    def _set_live_rooms(self, value):
        self.rules.live_rooms = None if value == "all" else list(self.world.room_ids())
        self._changed()
        self.show_tab(self.tab)

    def _refresh_live_rooms(self):
        self.live_room_ids = list(self.world.room_ids())
        allowed = set(self.rules.live_rooms or [])
        self.live_room_list.set_items([(r, "Players may place here" if r in allowed else "Not for players",
                                        WHITE if r in allowed else NOT_ALLOWED_COLOR) for r in self.live_room_ids],
                                      self.live_room_list.selected)

    def _toggle_live_room(self, index):
        if self.mode != "edit" or self.rules.live_rooms is None:
            return
        room = self.live_room_ids[index]
        if room in self.rules.live_rooms:
            self.rules.live_rooms.remove(room)
        else:
            self.rules.live_rooms.append(room)
        self._changed()
        self._refresh_live_rooms()

    def _pick_rule(self, index):
        self.rule_field.set_text(self.rules.rules[index])

    def _field_text(self) -> Any:
        return " ".join(self.rule_field.text.split())[:MAX_RULE_TEXT]

    def _add_rule(self):
        text = self._field_text()
        if not text:
            self._say("Write the rule in the box first.", YELLOW)
            return
        if len(self.rules.rules) >= MAX_RULES:
            self._say(f"That's the most rules a server can have ({MAX_RULES}).", YELLOW)
            return
        self.rules.rules.append(text)
        self.rule_field.set_text("")
        self._changed()
        self.rule_edit_list.set_rules(self.rules.rules, len(self.rules.rules) - 1)

    def _apply_rule_field_if_new(self):
        """Typed a rule and pressed Save without Add: keep it rather than lose it."""
        text = self._field_text()
        selected = self.rule_edit_list.selected
        if text and (selected is None or self.rules.rules[selected] != text) and text not in self.rules.rules:
            if len(self.rules.rules) < MAX_RULES:
                self.rules.rules.append(text)
                self.rule_field.set_text("")

    def _change_rule(self):
        index, text = self.rule_edit_list.selected, self._field_text()
        if index is None or not text:
            self._say("Pick a rule, change its words in the box, then press Change.", YELLOW)
            return
        self.rules.rules[index] = text
        self._changed()
        self.rule_edit_list.set_rules(self.rules.rules, index)

    def _remove_rule(self):
        index = self.rule_edit_list.selected
        if index is None:
            self._say("Pick the rule to remove first.", YELLOW)
            return
        del self.rules.rules[index]
        self.rule_field.set_text("")
        self._changed()
        left = len(self.rules.rules)
        self.rule_edit_list.set_rules(self.rules.rules, min(index, left - 1) if left else None)

    def _move_rule(self, step):
        index = self.rule_edit_list.selected
        if index is None or not 0 <= index + step < len(self.rules.rules):
            return
        rules = self.rules.rules
        rules[index], rules[index + step] = rules[index + step], rules[index]
        self._changed()
        self.rule_edit_list.set_rules(rules, index + step)

    # --- Looks & Voices tab ---

    def _checker(self):
        return Checker(self.rules.character_rule(self.world), self.world.root)

    def _looks_tab(self, editing):
        if not editing:
            self.looks_text.set_lines(self._describe_looks())
            return [self.looks_text]
        raw = self.rules.characters
        self.use_world.set_value(raw is None)
        rule = self.rules.character_rule(self.world)
        checker = self._checker()
        looks = {a.name: a.title for a in [a for a in list_looks() if a.source == "builtin"] + checker.world_looks
                 if a.usable}
        voices = {a.name: a.title for a in [a for a in list_voices() if a.source == "builtin"] + checker.world_voices
                  if a.usable}
        look_names, voice_names = sorted(looks), sorted(voices)
        self.look_mode.set_value(rule.looks)
        self.voice_mode.set_value(rule.voices)
        self.portrait_mode.set_value(rule.portraits)
        self.outcome.set_value(rule.not_allowed)
        self.stand_look.set_options(look_names or ["player"], rule.stand_in_look, looks)
        self.stand_voice.set_options(voice_names or ["default"], rule.stand_in_voice, voices)
        for widget in (self.look_mode, self.voice_mode, self.outcome, self.stand_look, self.stand_voice,
                       self.portrait_mode, self.approving):
            widget.enabled = raw is not None
        self._refresh_approvals()
        return [self.use_world, Columns([("What players can wear", [self.look_mode, self.voice_mode, self.portrait_mode]),
                                         ("When it isn't allowed", [self.outcome, self.stand_look, self.stand_voice])],
                                        self.small, SIDE_BY_SIDE), self.approving, self.approval_list]   # (19.5: in two columns)

    def _describe_looks(self):
        rule = self.rules.character_rule(self.world)
        checker = self._checker()
        lines = [("Set by the world (it has no server rules of its own)." if self.rules.characters is None
                  else "Set by this server.", GREY)]
        for kind, mode in ((LOOK, rule.looks), (VOICE, rule.voices)):
            noun = "look" if kind == LOOK else "voice"
            if mode == "any":
                lines.append((f"{noun.title()}s: any {noun} is fine.", WHITE))
            elif mode == "world":
                own = checker.world_looks if kind == LOOK else checker.world_voices
                names = ", ".join(a.title for a in own if a.usable) or "none"
                lines.append((f"{noun.title()}s: only the world's own ({names}).", WHITE))
            else:
                approved = rule.approved_looks if kind == LOOK else rule.approved_voices
                mine = [a.title for a in (list_looks() if kind == LOOK else list_voices())
                        if a.fingerprint in approved]
                have = f" On this PC: {', '.join(mine)}." if mine else " None of them is on this PC."
                count = f"{len(approved)} approved {noun}" + ("" if len(approved) == 1 else "s")
                lines.append((f"{noun.title()}s: only {count}.{have}", WHITE))
        if rule.portraits == "none":
            lines.append(("Portraits: none are shown here.", WHITE))
        elif rule.portraits == "approved":
            lines.append((f"Portraits: only {len(rule.approved_portraits)} approved set"
                          f"{'' if len(rule.approved_portraits) == 1 else 's'}; others aren't shown.", WHITE))
        if rule.open:
            lines.append(("Nothing is limited.", GREY))
        elif rule.not_allowed == "block":
            lines.append(("A character with one that isn't allowed can't join.", WHITE))
        else:
            look = checker.stand_in(LOOK)
            lines.append((f"A character with one that isn't allowed wears {look.title if look else 'a stand-in'} "
                          f"and uses the {rule.stand_in_voice} voice here instead.", WHITE))
        if self.character_note:
            lines.append((self.character_note, YELLOW))
        return lines

    def _set_character(self, _value=None):
        if self.rules.characters is None:
            return
        raw = dict(self.rules.characters)
        raw.update(looks=self.look_mode.value, voices=self.voice_mode.value,
                   not_allowed=self.outcome.value, stand_in_look=self.stand_look.value,
                   stand_in_voice=self.stand_voice.value, portraits=self.portrait_mode.value)
        self.rules.characters = raw
        self._changed()
        self._refresh_approvals()

    def _toggle_world_rule(self, use_world):
        if use_world:
            self.rules.characters = None
        else:   # start from the world's rule, so nothing changes until the host changes it
            rule = self.rules.character_rule(self.world)
            self.rules.characters = {"looks": rule.looks, "voices": rule.voices,
                                     "not_allowed": rule.not_allowed, "stand_in_look": rule.stand_in_look,
                                     "stand_in_voice": rule.stand_in_voice,
                                     "approved_looks": sorted(rule.approved_looks),
                                     "approved_voices": sorted(rule.approved_voices),
                                     "portraits": rule.portraits,
                                     "approved_portraits": sorted(rule.approved_portraits)}
        self._changed()
        self.show_tab(1)

    def _approval_assets(self):
        kind = self.approving.value
        if kind == PORTRAITS:   # your characters' portrait sets
            sets = []
            for character in list_characters()[0]:
                faces = character_portraits(character)
                if faces is not None and faces.fingerprint not in {a.fingerprint for a in sets}:
                    sets.append(Asset(PORTRAITS, character.id, f"{character.name}'s portraits",
                                      "character", faces.folder, faces.fingerprint))
            return sets
        checker = self._checker()
        mine = list_looks() if kind == LOOK else list_voices()
        own = checker.world_looks if kind == LOOK else checker.world_voices
        seen, assets = set(), []
        for asset in own + mine:
            if asset.usable and asset.fingerprint not in seen:
                seen.add(asset.fingerprint)
                assets.append(asset)
        return assets

    def _refresh_approvals(self):
        raw = self.rules.characters or {}
        kind = self.approving.value
        approved = set(raw.get(_approved_key(kind), []))
        self.approval_assets = self._approval_assets()
        rows = [(a.title, ("Approved" if a.fingerprint in approved else "Not approved") + f"  -  {a.short}",
                 WHITE if a.fingerprint in approved else GREY) for a in self.approval_assets]
        known = {a.fingerprint for a in self.approval_assets}
        self.unknown_prints = sorted(approved - known)
        rows += [("Something that isn't on this PC", f"Approved  -  {fp[:12]} (click to remove)", WHITE)
                 for fp in self.unknown_prints]
        self.approval_list.empty_text = ("Turn off \"Use the world's own rules\" to set others here"
                                         if self.rules.characters is None else "Nothing to approve")
        self.approval_list.set_items(rows if self.rules.characters is not None else [])

    def _toggle_approval(self, index):
        if self.rules.characters is None:
            return
        key = _approved_key(self.approving.value)
        approved = set(self.rules.characters.get(key, []))
        if index < len(self.approval_assets):
            fingerprint = self.approval_assets[index].fingerprint
        else:
            fingerprint = self.unknown_prints[index - len(self.approval_assets)]
        approved ^= {fingerprint}
        self.rules.characters = dict(self.rules.characters, **{key: sorted(approved)})
        self._changed()
        self._refresh_approvals()

    # --- Items tab ---

    def _items_tab(self, editing):
        self._refresh_items()
        shops = self.rules.player_shops   # (16d) who may open their own shop
        trades = self.rules.trades        # (16e) who may ask for a trade
        if editing:
            self.items_mode.set_value(self.rules.items_mode)
            if self.shops_ok:
                self.shops_mode.set_value(shops)
            else:
                self.shops_text.set_text("Player shops: this server's version doesn't have them.")
            if self.trades_ok:
                self.trades_mode.set_value(trades)
            else:
                self.trades_text.set_text("Trades: this server's version doesn't have them.")
            both = Row([self.shops_mode if self.shops_ok else self.shops_text,
                        self.trades_mode if self.trades_ok else self.trades_text], spacing=50)   # (16d, 16e)
            return [self.items_mode, self.item_list, both]
        self.shops_text.set_text({"off": "Players can't open shops here.", "staff": "Only staff can open shops here.",
                                  "everyone": "Anyone can open a shop here (/shop)."}[shops])
        self.trades_text.set_text({"off": "Trades are off here.", "staff": "Only staff can ask for trades here.",
                                   "everyone": "Anyone can trade here (/trade)."}[trades])
        return [self.items_text, self.item_list, Row([self.shops_text, self.trades_text], spacing=50)]

    def _set_shops(self, value):
        self.rules.player_shops = value
        self._changed()

    def _set_trades(self, value):
        self.rules.trades = value
        self._changed()

    def _refresh_items(self):
        book = self.world.items()
        self.item_ids = list(book.items)
        everything = self.rules.items_mode == "any"
        self.items_text.set_text("Every item in this world counts here." if everything
                                 else "Only the allowed items count here; others are taken away.")
        rows = []
        for item_id in self.item_ids:
            item = book.get(item_id)
            allowed = everything or item_id in self.rules.allowed_items
            rows.append((item.name, ("Allowed" if allowed else "Not allowed here") + f"  -  {item.type}",
                         WHITE if allowed else NOT_ALLOWED_COLOR))
        self.item_list.set_items(rows)

    def _set_items_mode(self, mode):
        self.rules.items_mode = mode
        if mode == "only" and not self.rules.allowed_items:
            self.rules.allowed_items = list(self.world.items().items)   # start with all allowed
        self._changed()
        self._refresh_items()

    def _toggle_item(self, index):
        if self.mode != "edit":
            return
        item_id = self.item_ids[index]
        if self.rules.items_mode == "any":   # the first click switches to "only the allowed ones"
            self.rules.items_mode = "only"
            self.rules.allowed_items = [i for i in self.item_ids if i != item_id]
            self.items_mode.set_value("only")
        elif item_id in self.rules.allowed_items:
            self.rules.allowed_items.remove(item_id)
        else:
            self.rules.allowed_items.append(item_id)
        self._changed()
        self._refresh_items()

    # --- Stats tab ---

    def _stats_tab(self, editing):
        self.stat_keys = stat_choices(self.world)
        self._refresh_stats()
        if not editing:
            self.stats_text.set_text("How this server treats each stat.")
            return [self.stats_text, self.stat_list]
        self._pick_stat(self.stat_list.selected if self.stat_list.selected is not None else 0)
        return [self.stat_list, Row([self.stat_shown, self.stat_counts], spacing=40), self.stat_max_row]

    def _refresh_stats(self):
        rows = [(label, self.rules.stat(key).summary(), WHITE if self.rules.stat(key).default else YELLOW)
                for key, label in self.stat_keys]
        self.stat_list.set_items(rows, self.stat_list.selected)

    def _pick_stat(self, index):
        if index is None or index >= len(self.stat_keys):
            return
        self.stat_list.selected = index
        limit = self.rules.stat(self.stat_keys[index][0])
        self.stat_shown.set_value(not limit.hidden)
        self.stat_counts.set_value(not limit.off)
        self.max_field.set_text("" if limit.max is None else str(limit.max))

    def _update_stat(self, **changes):
        index = self.stat_list.selected
        if index is None:
            return
        key = self.stat_keys[index][0]
        old = self.rules.stat(key)
        limit = StatLimit(changes.get("hidden", old.hidden), changes.get("off", old.off), changes.get("max", old.max))
        if limit.default:
            self.rules.stats.pop(key, None)
        else:
            self.rules.stats[key] = limit
        self._changed()
        self._refresh_stats()

    def _set_stat_flags(self, _value=None):
        self._update_stat(hidden=not self.stat_shown.value, off=not self.stat_counts.value)

    def _set_stat_max(self):
        text = self.max_field.text.strip()
        if not text:
            self._clear_stat_max()
            return
        if not text.isdigit() or int(text) > 999_999:
            self._say("The limit must be a whole number from 0 to 999999.", YELLOW)
            return
        self._update_stat(max=int(text))

    def _clear_stat_max(self):
        self.max_field.set_text("")
        self._update_stat(max=None)

    # --- Battles tab ---

    def _battles_tab(self, editing):
        rules = self.rules
        if not editing:
            spells = ("any spell" if rules.spells is None else
                      ", ".join(SPELLS[s].name for s in rules.spells if s in SPELLS) or "no spells")
            self.battle_text.set_lines([
                (f"Battles: {BATTLE_NAMES[rules.battles]}.", WHITE),
                (f"Losing a battle: {'a Game Over' if rules.game_over else 'You lose (no Game Over)' if rules.game_over is False else 'as the world decides'}.", WHITE),
                (f"Winning gives {'EXP and money' if rules.rewards else 'nothing'}.", WHITE),
                (f"Old spells (and the world's allies' spells): {spells}.", WHITE),
                (f"Co-op: {'others nearby can join a battle' if rules.coop else 'off'}; "
                 f"{rules.choose_time} seconds to choose.", WHITE),
                (f"Battles between players: {'on (they always need Accept)' if rules.pvp else 'off'}; the game's "
                 f"and world's attacks: {'any' if rules.attacks is None else ', '.join(rules.attacks) or 'none'}.", WHITE),
                (f"SOUL states in battles between players: {'on' if rules.pvp_states else 'off (always red)'}; "
                 f"SOUL colours: {'kept as players first joined' if rules.soul_lock else 'players choose'}.", WHITE),
                (f"Players' own attacks: off." if not rules.own_attacks else
                 f"Players' own attacks: on, at full strength at most {rules.own_bullets} bullets at once, "
                 f"{rules.own_speed} pixels a second, {rules.own_length} seconds long (bigger ones are scaled down).",
                 WHITE),
                ("EXP and LV also follow the Stats tab (a stat that doesn't change stays put).", GREY)])
            return [self.battle_text]
        self.battle_mode.set_value(rules.battles)
        self.game_over_mode.set_value(rules.game_over)
        self.rewards_toggle.set_value(rules.rewards)
        self.spell_mode.set_value("any" if rules.spells is None else "only")
        self.coop_toggle.set_value(rules.coop)
        self.pvp_toggle.set_value(rules.pvp)
        self.pvp_states_toggle.set_value(rules.pvp_states)   # (19a)
        self.soul_lock_toggle.set_value(rules.soul_lock)
        self.attack_mode.set_value("any" if rules.attacks is None else "only")
        times = sorted(set(CHOOSE_TIMES) | {rules.choose_time})
        self.choose_time.set_options(times, rules.choose_time, {t: f"{t} s" for t in times})
        self.own_toggle.set_value(rules.own_attacks)
        for cycle, choices, value, unit in ((self.own_bullets, OWN_BULLETS, rules.own_bullets, ""),
                                            (self.own_speed, OWN_SPEEDS, rules.own_speed, ""),
                                            (self.own_length, OWN_LENGTHS, rules.own_length, " s")):
            options = sorted(set(choices) | {value})   # (one written by hand in rules.json stays)
            cycle.set_options(options, value, {n: f"{n}{unit}" for n in options})
            cycle.enabled = rules.own_attacks
        self._refresh_spells()
        return [Columns([("Every battle", [self.battle_mode, self.game_over_mode, self.rewards_toggle, self.coop_toggle,   # (19.5: in two columns)
                                           self.choose_time, self.spell_mode, self.soul_lock_toggle]),
                         ("Between players", [self.pvp_toggle, self.pvp_states_toggle, self.attack_mode,   # (19a: states)
                                              self.own_toggle, self.own_bullets, self.own_speed, self.own_length])],
                        self.small, SIDE_BY_SIDE), self.spell_list]

    # --- (20.5a) Fights tab: serious fights ---

    def _fights_tab(self, editing):
        rules = self.rules
        if not self.serious_ok:
            self.serious_text.set_lines([("This server's version doesn't have serious fights.", GREY)])
            return [self.serious_text]
        off = rules.serious == "off" or not rules.pvp or rules.battles == "off"
        marked = rules.serious_rooms and self.marked_ok   # (20.5c)
        words = [("A serious fight has something at stake: an item from each side, and money both put in.", WHITE),
                 ("Lost HP stays lost. The winner spares the other, or finishes them and gets both stakes.", WHITE),
                 ("Whoever is in a party fights with everyone of it in the room"
                  + (", and companions take the places left." if rules.serious_crew and rules.companions else "."), WHITE)]
        if off:
            words = [("Serious fights are off on this server." if rules.serious == "off" else
                      "There are none while battles between players are off (the Battles tab).", WHITE)]
        if editing:
            modes = [m for m in SERIOUS_NAMES if m != "rooms" or self.marked_ok]
            self.serious_mode.set_options(modes, "rooms" if marked and rules.serious == "agree" else rules.serious, SERIOUS_NAMES)
            self.serious_exp.set_value(rules.serious_exp)
            self.serious_exp.enabled = rules.serious != "off"
            self.serious_crew.set_value(rules.serious_crew)
            self.serious_crew.enabled = rules.serious != "off" and rules.companions
            rows = [Row([self.serious_mode, self.serious_exp], spacing=50), self.serious_crew]
            hint = "A room can turn them off for itself (the room editor's Room tab)."
            if marked and rules.serious == "agree":   # (20.5c)
                money, gaps = sorted({*MONEY_PARTS, rules.serious_money}), sorted({*LV_GAPS, rules.serious_gap})
                self.serious_money.set_options(money, rules.serious_money, {n: f"{n}%" if n else "None" for n in money})
                self.serious_gap.set_options(gaps, rules.serious_gap, {n: str(n) if n else "Nobody is" for n in gaps})
                self.serious_help.set_value(rules.serious_help)
                rows = [rows[0], Row([self.serious_crew, self.serious_help], spacing=50), Row([self.serious_money, self.serious_gap], spacing=50)]
                words, hint = words[1:], "Rooms are marked, or turn fights off, in the room editor (the Room tab)."
                if not off:
                    words += [(line, WHITE) for line in marked_words(rules)]
            self.serious_note.set_lines(words + [(hint, GREY)])
            return rows + [self.serious_note]
        if not off:
            if marked:   # (20.5c)
                words += [("They begin when everyone in them says yes, or at once in a marked room.", WHITE)] + [
                    (line, WHITE) for line in marked_words(rules)]
            else:
                words += [("They only begin when everyone in them says yes.", WHITE)]
            words += [
                      ({"none": "Winning gives no EXP.", "finish": "Finishing someone gives EXP, once a day for the same player.",
                        "win": "Winning gives EXP, once a day for the same player."}[rules.serious_exp if rules.rewards else "none"], WHITE)]
        self.serious_text.set_lines(words)
        return [self.serious_text]

    def _set_serious(self, _value=None):
        mode = self.serious_mode.value
        if self.rules.serious == "agree" and self.rules.serious_rooms and mode == "rooms":   # (20.5c: they're on the screen)
            self.rules.serious_money, self.rules.serious_gap = self.serious_money.value, self.serious_gap.value
            self.rules.serious_help = self.serious_help.value
        self.rules.serious, self.rules.serious_exp = "off" if mode == "off" else "agree", self.serious_exp.value
        if mode != "off" and self.marked_ok:
            self.rules.serious_rooms = mode == "rooms"
        self.rules.serious_crew = self.serious_crew.value
        self._changed()
        self.show_tab(self.tab)

    def _companion_words(self):
        """(20b) The rules for companions, in a line."""
        rules = self.rules
        if not rules.companions:
            return "off"
        twice = {None: "", True: "; the same one can be in a party twice", False: "; the same one is in a party once"}[rules.companion_twice]
        back = f"; coming back: {BACK_NAMES[rules.companion_back].lower().replace(' lv', ' LV')}" if rules.companion_back else ""
        own = {None: "", True: "; players' own are allowed", False: "; no players' own"}[rules.companion_own]   # (20c)
        return "they come along" + twice + back + own

    # --- (19f.1) Magic tab: SOUL abilities, monsters' magic, the old spells ---

    def _magic_tab(self, editing):
        rules = self.rules
        if not self.magic_ok:
            self.magic_text.set_lines([("This server's version has no rules for SOUL abilities and monsters' magic: they all work.", GREY)])
            return [self.magic_text]
        if not editing:
            off = [_magic_name(a) for a in rules.off]
            spells = {None: "as the world decides (usually off)", True: "on", False: "off"}[rules.old_spells]
            self.magic_text.set_lines([
                ("Humans have Unleash and their SOUL's ability, monsters the magic of their two elements.", WHITE),
                (f"Turned off here: {', '.join(off)}." if off else "All of them work here.", WHITE),
                (f"Players' old spells (Heal Prayer, Rude Buster, Ice Shock, Pacify): "
                 f"{spells}.", WHITE),
                ("Players stay human or monster, with their elements, as they first joined." if rules.kind_lock else
                 "Players can change between human and monster (but not during a battle).", WHITE)]
                + [(words, WHITE) for words in self._built_words()])
            return [self.magic_text]
        self.old_spells_mode.set_value(rules.old_spells)
        self.kind_lock_toggle.set_value(rules.kind_lock)
        self.magic_note.set_lines([("Click an ability, an element or a part of built ones to turn it off or on.", GREY)])
        columns = [("Players", [self.old_spells_mode, self.kind_lock_toggle])]   # (19.5: in two columns)
        if self.built_ok:   # (19f.2)
            built = rules.built
            self.built_toggle.set_value(built.on)
            self.built_duels_toggle.set_value(built.duels)
            self.built_most.set_options(sorted({*BUILT_MOST, built.most}), built.most)
            self.built_strong.set_value(built.strong)
            self.built_duels_toggle.enabled = self.built_most.enabled = self.built_strong.enabled = built.on
            columns.append(("Abilities they build", [self.built_toggle, self.built_duels_toggle, self.built_most, self.built_strong]))
        self._refresh_magic()
        return [Columns(columns, self.small, SIDE_BY_SIDE), self.magic_note, self.magic_list]

    def _built_words(self):
        """(19f.2) A server's limits for abilities players built, in words."""
        if not self.built_ok:
            return ["This server's version doesn't know abilities players build: they don't travel through it."]
        built = self.rules.built
        if not built.on:
            return ["Abilities players built for their SOUL don't work here."]
        words = f"Abilities players built for their SOUL work here, up to {built.most}% TP"
        words += (" (over 100% they work at 100%)" if built.strong else "") + ("." if built.duels else ", but not between players.")
        off = [builtabilities.PARTS[p].name for p in built.off]
        return [words] + ([f"Parts of them that don't: {', '.join(off)}."] if off else [])

    def _set_magic(self, _value=None):
        self.rules.old_spells = self.old_spells_mode.value
        self.rules.kind_lock = self.kind_lock_toggle.value
        built = self.rules.built   # (19f.2)
        built.on, built.duels = self.built_toggle.value, self.built_duels_toggle.value
        built.most, built.strong = self.built_most.value, self.built_strong.value
        self.built_duels_toggle.enabled = self.built_most.enabled = self.built_strong.enabled = built.on
        self._changed()

    def _refresh_magic(self):
        rows = []
        for ability_id in CAN_TURN_OFF:
            ok = ability_id not in self.rules.off
            if ability_id in ELEMENTS:
                words = " and ".join(dict.fromkeys(ABILITIES[spell_for(ability_id, first)].name for first in (True, False)))
            else:
                words = ABILITIES[ability_id].description
            rows.append((_magic_name(ability_id), ("On" if ok else "Off here") + f"  -  {words}",
                         WHITE if ok else NOT_ALLOWED_COLOR))
        for part in builtabilities.PARTS.values() if self.built_ok else ():   # (19f.2)
            ok = part.id not in self.rules.built.off
            rows.append((f"Built: {part.name}", ("On" if ok else "Off here") + f"  -  {part.help}", WHITE if ok else NOT_ALLOWED_COLOR))
        self.magic_list.set_items(rows)

    def _toggle_magic(self, index):
        if self.mode != "edit":
            return
        if index >= len(CAN_TURN_OFF):   # (19f.2: a part of the ones players build)
            part_id, built = list(builtabilities.PARTS)[index - len(CAN_TURN_OFF)], self.rules.built
            built.off = tuple(p for p in builtabilities.PARTS if (p in built.off) != (p == part_id))
            self._changed()
            self._refresh_magic()
            return
        ability_id = CAN_TURN_OFF[index]
        off = set(self.rules.off) ^ {ability_id}
        self.rules.off = [a for a in CAN_TURN_OFF if a in off]
        self._changed()
        self._refresh_magic()

    def _set_battles(self, _value=None):
        rules = self.rules
        rules.battles = self.battle_mode.value
        rules.game_over = self.game_over_mode.value
        rules.rewards = self.rewards_toggle.value
        rules.coop = self.coop_toggle.value
        rules.choose_time = self.choose_time.value
        rules.pvp = self.pvp_toggle.value
        rules.pvp_states = self.pvp_states_toggle.value   # (19a)
        rules.soul_lock = self.soul_lock_toggle.value
        rules.own_attacks = self.own_toggle.value
        rules.own_bullets, rules.own_speed = self.own_bullets.value, self.own_speed.value
        rules.own_length = self.own_length.value
        for cycle in (self.own_bullets, self.own_speed, self.own_length):
            cycle.enabled = rules.own_attacks
        if self.spell_mode.value == "any":
            rules.spells = None
        elif rules.spells is None:
            rules.spells = sorted(SPELLS)   # start from all of them
        if self.attack_mode.value == "any":
            rules.attacks = None
        elif rules.attacks is None:
            rules.attacks = self._pattern_ids()
        self._changed()
        self._refresh_spells()

    def _pattern_ids(self):
        """The attacks there are: the game's patterns and the world's."""
        book = self.world.battles().patterns if self.world is not None else PatternBook()
        return book.names()

    def _refresh_spells(self):
        """The list under Spells and Attacks: each spell, then each attack (battles between players)."""
        self.spell_ids = list(SPELLS)
        self.attack_ids = self._pattern_ids()
        allowed = self.rules.spells
        rows = []
        for spell_id in self.spell_ids:
            ok = allowed is None or spell_id in allowed
            rows.append((SPELLS[spell_id].name, ("Allowed" if ok else "Not allowed here") + f"  -  {SPELLS[spell_id].tp}% TP",
                         WHITE if ok else NOT_ALLOWED_COLOR))
        attacks = self.rules.attacks
        for attack_id in self.attack_ids:
            ok = attacks is None or attack_id in attacks
            rows.append((f"Attack: {attack_id}", ("Allowed" if ok else "Not allowed here") + "  -  battles between players",
                         WHITE if ok else NOT_ALLOWED_COLOR))
        self.spell_list.set_items(rows)

    def _toggle_spell(self, index):
        if self.mode != "edit":
            return
        if index >= len(self.spell_ids):
            attack_id = self.attack_ids[index - len(self.spell_ids)]
            if self.rules.attacks is None:   # the first click switches to "only these"
                self.rules.attacks = [a for a in self.attack_ids if a != attack_id]
                self.attack_mode.set_value("only")
            elif attack_id in self.rules.attacks:
                self.rules.attacks.remove(attack_id)
            else:
                self.rules.attacks = sorted(self.rules.attacks + [attack_id])
            self._changed()
            self._refresh_spells()
            return
        spell_id = self.spell_ids[index]
        if self.rules.spells is None:   # the first click switches to "only these"
            self.rules.spells = [s for s in self.spell_ids if s != spell_id]
            self.spell_mode.set_value("only")
        elif spell_id in self.rules.spells:
            self.rules.spells.remove(spell_id)
        else:
            self.rules.spells = sorted(self.rules.spells + [spell_id])
        self._changed()
        self._refresh_spells()


def marked_words(rules):
    """(20.5c) What goes for rooms where players can attack each other, in lines."""
    gap = rules.serious_gap
    return ["In a marked room anyone can be attacked without being asked. The room says so on the way in.",
            "Safe there: who just came in or just lost, who's busy" + (
                f", and who's {gap} LV{'s' if gap > 1 else ''} or more below the attacker." if gap else "."),
            "Whoever is attacked can run: it can fail, and gets likelier every turn."
            + (" Others nearby can join the smaller side in the first turn." if rules.serious_help else "")] + (
                [f"Nothing is agreed on there: somebody who's finished loses {rules.serious_money}% of their money."] if rules.serious_money else [])


def _magic_name(ability_id):
    """(19f.1) An ability, or an element, as the Magic tab names it."""
    return f"Monsters' {ELEMENT_NAMES[ability_id]}" if ability_id in ELEMENTS else ABILITIES[ability_id].name


def _approved_key(kind):
    return {LOOK: "approved_looks", VOICE: "approved_voices", PORTRAITS: "approved_portraits"}[kind]
