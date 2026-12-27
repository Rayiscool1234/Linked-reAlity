"""The character menu: your stats and items at a glance (C in a world, or Pause > Character).

    menu = CharacterMenu(font, small_font, panel, on_exit=..., on_close=..., on_settings=...)
    menu.overworld = overworld
    menu.open()                      # opens on SELF; open("config") opens another tab
    menu.handle_event(evt); menu.draw(screen)

Left: a card with your name, LV, HP and money, and the tabs SELF, ITEMS, PARTY and
CONFIG. Right: the open tab. SELF shows your stats and equipment (and any extra lines
the world's stats.json adds); ITEMS lists what you carry, with USE / EQUIP and DROP.
PARTY (20a, on a server) is the party screen: its members with LV, HP, room and FOLLOWING or
DETACHED, then everyone else online, and what can be done with whoever the heart is on.

Companions (20b): on SELF, left and right switch whose menu it is (yours, or a companion's:
their stats, what they wear, and whom ITEMS uses and equips things for). PARTY lists them too,
offline as well: those who come along under the players, then those in reserve.

Keys, as in Undertale: arrows or WASD move the heart, Z / Enter picks, X / Shift goes
back, C closes. The mouse works too: pointing moves the heart, clicking picks,
right-click goes back.

It has what a ui.Menu has (visible, open, close, update, draw, handle_event), so
main.py can keep it in its list of menus.
"""
from typing import Any

import pygame

from textbox import HEART, HEART_RED
from textmarkup import plain_text
from ui import DISABLED, GREY, WHITE, YELLOW, fit_line, fit_text, play_sound, wrap_text

TABS = ("SELF", "ITEMS", "PARTY", "CONFIG")
CONFIRM_KEYS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER)
BACK_KEYS = (pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT)
UP_KEYS, DOWN_KEYS = (pygame.K_UP, pygame.K_w), (pygame.K_DOWN, pygame.K_s)
LEFT_KEYS, RIGHT_KEYS = (pygame.K_LEFT, pygame.K_a), (pygame.K_RIGHT, pygame.K_d)
CLOSE_KEY = pygame.K_c

# Layout, for a 1280x720 screen
LEFT_X, TOP, BOTTOM = 112, 64, 656
LEFT_W, GAP = 300, 24
CARD_H = 196
RIGHT_X = LEFT_X + LEFT_W + GAP
RIGHT_W = 1280 - LEFT_X - RIGHT_X
TAB_GAP = 64
LINE = 40                  # SELF lines
ROW = 44                   # ITEMS rows
ITEM_ROWS = 7
SMALL_LINE = 28
OWN_ROW = ("own",)         # (20c) PARTY's row for the companions the player made
MEMBER_ROW, ONLINE_ROW, ONLINE_ROWS = 62, 30, 5   # (20a) PARTY: members, then the others online
STATUS_COLOR = YELLOW
HP_BAR = (112, 12)
HP_BACK, HP_FILL = (128, 0, 0), (255, 255, 0)

KIND_NAMES = {"item": "Item", "consumable": "Consumable", "weapon": "Weapon",
              "armor": "Armor", "key": "Key item"}

PARTY_TEXT = ("Playing offline, so multiplayer isn't active.\n\n"
              "To play with others, host or join a game from the title screen. "
              "Everyone online will show up here.")
CONTROLS = (("Z / Enter", "confirm, talk"), ("X / Shift", "go back; hold to run"),
            ("C", "open or close this menu"), ("Esc", "pause"),
            ("Arrows / WASD", "walk, move the heart"))


class CharacterMenu:
    def __init__(self, font_obj, small_font, panel, on_exit=None, on_close=None,
                 on_settings=None):
        """on_exit: X at the top level (go back to wherever the menu was opened from).
        on_close: C, or an item being used (close everything). on_settings: CONFIG >
        Settings."""
        self.font = font_obj
        self.small = small_font
        self.on_exit = on_exit
        self.on_close = on_close
        self.on_settings = on_settings
        self.overworld = None
        self.name = "Player"   # the character's name (main.py sets it)
        self.session: Any = None    # online.OnlineSession when on a server: PARTY lists who's on
        self.play: Any = None       # (20a) partyplay.PartyPlay, and invite_why(id): why someone can't be
        self.invite_why: Any = lambda _pid: None   # invited, or None (main.py sets both)
        self.crew_play: Any = None  # (20b) companionplay.CompanionPlay (main.py sets it)
        self.on_own: Any = None     # (20c) opens the list of companions the player made
        self.who: Any = None        # (20b) the companion whose menu this is, or None: yours
        self.visible = False

        self.card_rect = pygame.Rect(LEFT_X, TOP, LEFT_W, CARD_H)
        self.tabs_rect = pygame.Rect(LEFT_X, TOP + CARD_H + GAP, LEFT_W, BOTTOM - TOP - CARD_H - GAP)
        self.right_rect = pygame.Rect(RIGHT_X, TOP, RIGHT_W, BOTTOM - TOP)
        self.edge = panel.edge
        self.backgrounds = [(panel.build(r.size), r)
                            for r in (self.card_rect, self.tabs_rect, self.right_rect)]

        self.tab = 0
        self.focus = "tabs"    # "tabs", "items", "actions", "config", "party" or "partyact"
        self.pick = None       # (20a) PARTY: the id the heart is on
        self.party_action = self.party_scroll = 0
        self.party_armed = None   # (20a) (id, action) that asks once more
        self.item_ids = []
        self.item_index = 0
        self.scroll = 0
        self.online_y = 0      # (20a) where PARTY's "Others online" starts
        self.action = 0        # 0 = USE / EQUIP, 1 = DROP
        self.drop_armed = None
        self.status = None     # (text, colour) shown instead of the item's description

    # --- What main.py calls ---

    def open(self, tab="self"):
        self.tab = TABS.index(tab.upper()) if tab.upper() in TABS else 0
        self.focus = "config" if TABS[self.tab] == "CONFIG" else "tabs"
        self.item_index = self.scroll = self.action = 0
        self.drop_armed = self.status = None
        self.pick = self.party_armed = None
        self.party_action = self.party_scroll = 0
        self.who = None
        self.refresh()
        self.visible = True

    def close(self):
        self.visible = False

    def update(self, _pos):
        pass  # the heart only follows the mouse when it moves (see handle_event)

    def back(self):
        """X / Escape: one step back; at the top, leave the menu."""
        self.drop_armed = None
        self.party_armed = None
        if self.focus == "actions":
            self.focus = "items"
        elif self.focus == "partyact":
            self.focus = "party"
        elif self.focus in ("items", "config", "party"):
            self.focus = "tabs"
        elif self.on_exit:
            self.on_exit()

    def handle_event(self, evt):
        if not self.visible or self.overworld is None:
            return
        if evt.type == pygame.KEYDOWN:
            self._key(evt.key)
        elif evt.type == pygame.MOUSEMOTION:
            self._point(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            self._click(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 3:
            self.back()
            play_sound("click")
        elif evt.type == pygame.MOUSEWHEEL and self.focus in ("items", "actions", "tabs") \
                and TABS[self.tab] == "ITEMS" and self.item_ids:
            self._move_item(-evt.y)
        elif evt.type == pygame.MOUSEWHEEL and TABS[self.tab] == "PARTY" and self.has_screen:
            self._move_pick(-evt.y)

    # --- The party (20a) ---

    @property
    def has_parties(self):
        return self.session is not None and self.play is not None and self.session.server_has("parties") \
            and self.session.rules.parties

    @property
    def has_screen(self):
        """(20b) Whether PARTY is the party screen: on a server with parties, or with companions."""
        return self.has_parties or bool(self._crew_rows()) or self._takes_own()

    @property
    def you(self) -> Any:
        return self.session.you if self.session is not None else 0

    @property
    def party(self) -> Any:
        return self.play.party if self.play is not None and self.session is not None else None

    def _takes_own(self):
        """(20c) Whether companions the player made can come along here."""
        play = self.crew_play
        return play is not None and play.ow is self.overworld and play.ow is not None and play.takes_own()

    def _crew_rows(self):
        """(20b) companionplay's rows(), by key: (their player's id, companion's id)."""
        play = self.crew_play
        return {row["key"]: row for row in play.rows()} if play is not None and play.ow is self.overworld and play.ow is not None else {}

    def party_rows(self):
        """What PARTY lists: the ids of the party's members ("you" without a party), and then everyone
        else online. (20b) A companion is a pair: those who come along are after the members, those
        in reserve before the others."""
        party, crew = self.party, self._crew_rows()
        players = [m["id"] for m in party["members"]] if party is not None else [self.you]
        roster = self.session.roster if self.has_parties else []
        return players + [k for k, row in crew.items() if row["along"]], \
            [k for k, row in crew.items() if not row["along"]] + ([OWN_ROW] if self._takes_own() else []) + [p["id"] for p in roster if p.get("id") not in players]

    def picked(self) -> Any:
        """The id the heart is on (the first if it's gone)."""
        members, others = self.party_rows()
        if self.pick not in members + others:
            self.pick, self.party_action, self.party_armed = self.you, 0, None
        return self.pick

    def _companion_actions(self, key):
        """(20b) Bringing a companion along or not, and being them."""
        play, row = self.crew_play, self._crew_rows()[key]
        out: list = []
        if play.may_bring():
            out.append(("TO RESERVE" if row["along"] else "BRING ALONG", True, lambda: play.bring(key[0], key[1], not row["along"])))
        if play.acts(key):
            out.append(("STOP ACTING", True, lambda: play.act_as(None)))
        elif play.could_act(key):
            out.append(("ACT AS", True, lambda: self._act_as(key)))
        return out

    def _act_as(self, key):
        self.crew_play.act_as(key)
        if self.on_close:
            self.on_close()

    def _companion_note(self, key):
        play, row = self.crew_play, self._crew_rows()[key]
        whose = f"{row['whose']}'s companion. " if row["whose"] else ""
        if not play.may_bring():
            return whose + ("Comes along." if row["along"] else "In reserve.") + " The leader picks who comes along."
        return whose + ("Walks along, and is in every battle." if row["along"] else "Waits in reserve. BRING ALONG takes a place that's left.")

    def party_actions(self):
        """[(label, enabled, what it does)] for who the heart is on: two at most."""
        play, pid = self.play, self.picked()
        if pid == OWN_ROW:   # (20c)
            return [("OPEN", self.on_own is not None, self.on_own)]
        if isinstance(pid, tuple):   # (20b)
            return self._companion_actions(pid)
        party, you = self.party, self.you
        if party is None and pid == you:
            return []
        members = self.party_rows()[0]
        if pid not in members:
            return [("INVITE", self.invite_why(pid) is None, lambda: play.send("invite", to=pid))]
        leave = ("LEAVE?" if self.party_armed == (pid, "leave") else "LEAVE", True,
                 lambda: self._sure(pid, "leave", lambda: play.send("leave")))
        if pid == you and play.leads:
            other = "vote" if play.mode == "leader" else "leader"
            return [("LET ALL VOTE" if other == "vote" else "LEADER PICKS", True, lambda: play.send("mode", mode=other)), leave]
        if pid == you:
            return [("DETACH", True, lambda: play.follow(False)) if play.following else
                    ("FOLLOW", True, lambda: play.follow(True)), leave]
        if not play.leads:
            return []
        return [("MAKE LEADER?" if self.party_armed == (pid, "lead") else "MAKE LEADER", True,
                 lambda: self._sure(pid, "lead", lambda: play.send("lead", id=pid))),
                ("REMOVE?" if self.party_armed == (pid, "kick") else "REMOVE", True,
                 lambda: self._sure(pid, "kick", lambda: play.send("kick", id=pid)))]

    def _sure(self, pid, action, do):
        if self.party_armed == (pid, action):
            self.party_armed = None
            do()
        else:
            self.party_armed = (pid, action)

    def party_note(self):
        """A line about who the heart is on."""
        play, pid = self.play, self.picked()
        if pid == OWN_ROW:   # (20c)
            return "Bring one along, or send one home."
        if isinstance(pid, tuple):   # (20b)
            return self._companion_note(pid)
        party: Any = self.party
        you = self.you
        if self.party_armed is not None and self.party_armed[0] == pid:
            return {"leave": "Pick LEAVE again to leave the party.", "lead": "Pick it again to hand over the lead.",
                    "kick": "Pick REMOVE again to do it."}[self.party_armed[1]]
        if party is None and pid == you:
            others = [p for p in self.party_rows()[1] if not isinstance(p, tuple)]
            if not self.has_parties:   # (20b: only here for the companions)
                return "Up to two companions come along."
            return "Not in a party. Pick someone online to invite them." if others else "Nobody else is online yet."
        if pid not in self.party_rows()[0]:
            why = self.invite_why(pid)
            return f"Can't be invited: {why}." if why else "Invites them to a party." if party is None else "Invites them along."
        if pid == you and play.leads:
            return "Democratic: everyone votes on choices." if play.mode == "vote" else \
                "Authoritative: the leader picks, seeing what the others want."
        if pid == you:
            return "In the line behind the leader. A walk key steps out." if play.following else \
                "Walking freely. FOLLOW goes behind the leader."
        return "Leads the party." if party is not None and party["leader"] == pid else ""

    def _move_pick(self, step):
        members, others = self.party_rows()
        rows = members + others
        new = max(0, min(len(rows) - 1, rows.index(self.picked()) + step))
        if rows[new] != self.pick:
            self._pick_row(rows[new])
            play_sound("hover")

    def _pick_row(self, pid):
        self.pick, self.party_action, self.party_armed = pid, 0, None
        others = self.party_rows()[1]
        if pid in others:
            at = others.index(pid)
            self.party_scroll = max(at - ONLINE_ROWS + 1, min(self.party_scroll, at))

    def _do_party_action(self):
        actions = self.party_actions()
        if self.party_action < len(actions):
            _label, enabled, do = actions[self.party_action]
            play_sound("click" if enabled else "hover")
            if enabled:
                do()

    # --- Items ---

    @property
    def state(self) -> Any:
        """Whose menu it is: yours, or (20b) the companion's picked on SELF."""
        companion = self.overworld.state.crew.get(self.who) if self.who is not None else None
        return companion if companion is not None else self.overworld.state

    @property
    def companion(self) -> Any:
        """(20b) The CompanionState this is the menu of, or None."""
        state = self.state
        return state if state is not self.overworld.state else None

    def _switch(self, step):
        """(20b) Left and right on SELF: the next one's menu."""
        crew = self.overworld.state.crew
        people = [None] + ([m.id for m in crew.here] if not crew.off else [])
        if len(people) > 1:
            at = people.index(self.who) if self.who in people else 0
            self.who = people[(at + step) % len(people)]
            self.status = self.drop_armed = None
            play_sound("hover")

    def refresh(self):
        """Re-read the bag (after using, equipping or dropping something)."""
        if self.overworld is None:
            return
        self.item_ids = list(self.state.items)
        self.item_index = min(self.item_index, max(len(self.item_ids) - 1, 0))
        self._scroll_to(self.item_index)
        if not self.item_ids and self.focus in ("items", "actions"):
            self.focus = "tabs"

    def selected_item(self) -> Any:
        if not self.item_ids:
            return None
        return self.overworld.world.items().get(self.item_ids[self.item_index])

    def actions(self):
        """[(label, enabled), (label, enabled)] for the selected item."""
        item = self.selected_item()
        if item is None:
            return [("USE", False), ("DROP", False)]
        if item.equippable:
            first = ("EQUIP", True)
        else:
            first = ("USE", self.overworld.can_use(item.id))
        return [first, ("DROP?" if self.drop_armed == item.id else "DROP", item.droppable)]

    def do_action(self, index):
        item = self.selected_item()
        label, enabled = self.actions()[index]
        if item is None or not enabled:
            play_sound("hover")
            return
        play_sound("click")
        if label == "USE":
            self.drop_armed = None
            if self.overworld.use_item(item.id, self.companion) and self.on_close:
                self.on_close()   # its script or message plays out in the world
        elif label == "EQUIP":
            self.drop_armed = None
            if self.state.equip(item.id):
                self.status = (f"Equipped the {item.name}." if self.companion is None else
                               f"{self.companion.name} equipped the {item.name}.", STATUS_COLOR)
                self.overworld.save_wanted = True
                self.focus = "items"
                self.refresh()
        elif self.drop_armed != item.id:
            self.drop_armed = item.id
            self.status = (f"Throw away the {item.name}? Pick DROP again to do it.", STATUS_COLOR)
        else:
            self.drop_armed = None
            self.state.take(item.id)
            self.status = (f"The {item.name} was thrown away.", STATUS_COLOR)
            if self.state.count(item.id) == 0:
                self.focus = "items"
            self.refresh()

    def _move_item(self, step):
        if not self.item_ids:
            return
        new = max(0, min(len(self.item_ids) - 1, self.item_index + step))
        if new != self.item_index:
            self.item_index = new
            self._scroll_to(new)
            self._selection_changed()
            play_sound("hover")

    def _scroll_to(self, index):
        if index < self.scroll:
            self.scroll = index
        elif index >= self.scroll + ITEM_ROWS:
            self.scroll = index - ITEM_ROWS + 1
        self.scroll = max(0, min(self.scroll, max(len(self.item_ids) - ITEM_ROWS, 0)))

    def _selection_changed(self):
        self.drop_armed = None
        self.status = None
        self.action = 0

    # --- Keys ---

    def _key(self, key):
        if key == CLOSE_KEY:
            play_sound("click")
            if self.on_close:
                self.on_close()
            return
        if key in BACK_KEYS:
            play_sound("click")
            self.back()
            return
        confirm = key in CONFIRM_KEYS
        if self.focus == "tabs":
            if key in UP_KEYS or key in DOWN_KEYS:
                self._set_tab((self.tab + (-1 if key in UP_KEYS else 1)) % len(TABS))
            elif TABS[self.tab] == "SELF" and (key in LEFT_KEYS or key in RIGHT_KEYS):   # (20b)
                self._switch(-1 if key in LEFT_KEYS else 1)
            elif confirm or key in RIGHT_KEYS:
                self._enter_tab()
        elif self.focus == "items":
            if key in UP_KEYS:
                self._move_item(-1)
            elif key in DOWN_KEYS:
                self._move_item(1)
            elif key in LEFT_KEYS:
                self.focus = "tabs"
                play_sound("hover")
            elif confirm or key in RIGHT_KEYS:
                self.focus, self.action = "actions", 0
                play_sound("click")
        elif self.focus == "actions":
            if key in LEFT_KEYS or key in RIGHT_KEYS:
                self.action = 1 - self.action
                if self.drop_armed and self.action == 0:
                    self.drop_armed, self.status = None, None
                play_sound("hover")
            elif confirm:
                self.do_action(self.action)
        elif self.focus == "party":   # (20a)
            if key in UP_KEYS or key in DOWN_KEYS:
                self._move_pick(-1 if key in UP_KEYS else 1)
            elif key in LEFT_KEYS:
                self.focus = "tabs"
                play_sound("hover")
            elif (confirm or key in RIGHT_KEYS) and self.party_actions():
                self.focus, self.party_action = "partyact", 0
                play_sound("click")
        elif self.focus == "partyact":
            count = len(self.party_actions())
            if key in LEFT_KEYS or key in RIGHT_KEYS:
                self.party_action = max(0, min(count - 1, self.party_action + (1 if key in RIGHT_KEYS else -1)))
                self.party_armed = None
                play_sound("hover")
            elif key in UP_KEYS or key in DOWN_KEYS or not count:
                self.focus = "party"
                self._move_pick(-1 if key in UP_KEYS else 1 if key in DOWN_KEYS else 0)
            elif confirm:
                self._do_party_action()
        elif self.focus == "config":
            if confirm:
                play_sound("click")
                if self.on_settings:
                    self.on_settings()
            elif key in LEFT_KEYS:
                self.focus = "tabs"
                play_sound("hover")

    def _set_tab(self, index):
        if index != self.tab:
            self.tab = index
            self.status = self.drop_armed = None
            play_sound("hover")

    def _enter_tab(self):
        name = TABS[self.tab]
        if name == "ITEMS" and self.item_ids:
            self.focus = "items"
            play_sound("click")
        elif name == "PARTY" and self.has_screen:   # (20a)
            self.focus = "party"
            self.picked()
            play_sound("click")
        elif name == "CONFIG":
            self.focus = "config"
            play_sound("click")

    # --- Mouse ---

    def _hit(self, pos):
        """What's under the mouse: ("tab", i), ("item", i), ("action", i), ("config", 0)."""
        for i in range(len(TABS)):
            if self._tab_rect(i).collidepoint(pos):
                return "tab", i
        name = TABS[self.tab]
        if name == "SELF" and self.overworld.state.crew.here:   # (20b)
            for i in range(2):
                if self._switch_rect(i).collidepoint(pos):
                    return "switch", i
        if name == "ITEMS":
            for row in range(min(ITEM_ROWS, len(self.item_ids) - self.scroll)):
                if self._item_rect(row).collidepoint(pos):
                    return "item", self.scroll + row
            if self.item_ids:
                for i in range(2):
                    if self._action_rect(i).collidepoint(pos):
                        return "action", i
        elif name == "PARTY" and self.has_screen:   # (20a)
            for pid, rect in self._party_rects():
                if rect.collidepoint(pos):
                    return "party", pid
            for i in range(len(self.party_actions())):
                if self._party_action_rect(i).collidepoint(pos):
                    return "partyact", i
        elif name == "CONFIG" and self._config_rect().collidepoint(pos):
            return "config", 0
        return None

    def _point(self, pos):
        hit = self._hit(pos)
        if hit is None:
            return
        kind, index = hit
        if kind == "tab":
            if self.focus != "tabs" or index != self.tab:
                self.focus = "tabs"
                self._set_tab(index)
        elif kind == "item" and (self.focus != "items" or index != self.item_index):
            self.focus = "items"
            if index != self.item_index:
                self.item_index = index
                self._selection_changed()
            play_sound("hover")
        elif kind == "action" and (self.focus != "actions" or index != self.action):
            self.focus, self.action = "actions", index
            play_sound("hover")
        elif kind == "party" and (self.focus != "party" or index != self.pick):   # (20a)
            self.focus = "party"
            if index != self.pick:
                self._pick_row(index)
            play_sound("hover")
        elif kind == "partyact" and (self.focus != "partyact" or index != self.party_action):
            self.focus, self.party_action, self.party_armed = "partyact", index, None
            play_sound("hover")
        elif kind == "config" and self.focus != "config":
            self.focus = "config"
            play_sound("hover")

    def _click(self, pos):
        hit = self._hit(pos)
        if hit is None:
            return
        kind, index = hit
        if kind == "tab":
            self.focus = "tabs"
            self._set_tab(index)
            play_sound("click")
        elif kind == "switch":   # (20b)
            self._switch(1 if index else -1)
        elif kind == "item":
            if index != self.item_index:
                self.item_index = index
                self._selection_changed()
            self.focus, self.action = "actions", 0
            play_sound("click")
        elif kind == "action":
            self.focus, self.action = "actions", index
            self.do_action(index)
        elif kind == "party":   # (20a)
            if index != self.pick:
                self._pick_row(index)
            self.focus, self.party_action = "partyact" if self.party_actions() else "party", 0
            play_sound("click")
        elif kind == "partyact":
            self.focus, self.party_action = "partyact", index
            self._do_party_action()
        elif kind == "config":
            self.focus = "config"
            play_sound("click")
            if self.on_settings:
                self.on_settings()

    # --- Where things are ---

    def _tab_rect(self, i):
        x = self.tabs_rect.x + self.edge
        y = self.tabs_rect.y + self.edge + 24 + i * TAB_GAP
        return pygame.Rect(x, y - 8, self.tabs_rect.width - 2 * self.edge, TAB_GAP - 8)

    def _switch_rect(self, i):
        """(20b) SELF's two arrows, at its top right."""
        return pygame.Rect(self.right_rect.right - self.edge - 28 - 76 + i * 42, self.right_rect.y + self.edge + 16, 34, 34)

    def _content_x(self):
        return self.right_rect.x + self.edge + 28

    def _item_rect(self, row):
        y = self.right_rect.y + self.edge + 20 + row * ROW
        return pygame.Rect(self._content_x(), y, self.right_rect.width - 2 * self.edge - 56, ROW)

    def _action_rect(self, i):
        y = self.right_rect.bottom - self.edge - 52
        return pygame.Rect(self._content_x() + i * 240, y, 200, 44)

    def _party_rects(self):
        """(20a) [(id, its row)] as PARTY shows them now."""
        members, others = self.party_rows()
        width = self.right_rect.width - 2 * self.edge - 56
        x, y = self._content_x(), self.right_rect.y + self.edge + 68
        rects = []
        for pid in members:
            rects.append((pid, pygame.Rect(x, y, width, MEMBER_ROW)))
            y += MEMBER_ROW
        self.online_y = y + 6
        self.party_scroll = max(0, min(self.party_scroll, len(others) - ONLINE_ROWS))
        for i, pid in enumerate(others[self.party_scroll:self.party_scroll + ONLINE_ROWS]):
            rects.append((pid, pygame.Rect(x, self.online_y + 32 + i * ONLINE_ROW, width, ONLINE_ROW)))
        return rects

    def _party_action_rect(self, i):
        y = self.right_rect.bottom - self.edge - 52
        return pygame.Rect(self._content_x() + i * 320, y, 300, 44)

    def _config_rect(self):
        return pygame.Rect(self._content_x(), self.right_rect.y + self.edge + 84, 300, 44)

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible or self.overworld is None:
            return
        for background, rect in self.backgrounds:
            surface.blit(background, rect)
        self._draw_card(surface)
        self._draw_tabs(surface)
        {"SELF": self._draw_self, "ITEMS": self._draw_items, "PARTY": self._draw_party,
         "CONFIG": self._draw_config}[TABS[self.tab]](surface)

    def _text(self, surface, text, pos, color=WHITE, small=False, max_width=None, names=()):
        """names: whose names are in the text (only their first words, when it's too long)."""
        font_obj = self.small if small else self.font
        if max_width is not None:
            text = fit_line(font_obj, text, names, max_width)
        image = font_obj.render(text, True, color)
        surface.blit(image, pos)
        return image.get_width()

    @property
    def shown_name(self):
        return self.companion.name if self.companion is not None else self.name

    def _draw_card(self, surface):
        state, rules = self.state, self.overworld.world.stat_rules()
        x = self.card_rect.x + self.edge + 22
        y = self.card_rect.y + self.edge + 12
        inner = self.card_rect.width - 2 * self.edge - 44
        self._text(surface, self.shown_name, (x, y), max_width=inner, names=[self.shown_name])
        y += 50
        hidden = state.limits.hidden if state.limits is not None else (lambda _key: False)
        rows = (("LV", str(state.stat("lv")), "lv"),
                ("HP", f"{state.stat('hp')}/{state.stat('max_hp')}", "hp"),
                (rules.money_name, str(state.stat("money")), "money"))
        hp_y = None
        for label, value, key in rows:
            if hidden(key):   # a server can hide stats (serverrules.py)
                continue
            if key == "hp":
                hp_y = y
            self._text(surface, label, (x, y), small=True, max_width=60)
            self._text(surface, value, (x + 64, y), small=True, max_width=inner - 64)
            y += SMALL_LINE
        # A small Deltarune-style HP bar beside the HP numbers
        bar_x = x + 64 + self.small.size(f"{state.stat('hp')}/{state.stat('max_hp')}")[0] + 14
        bar_w = min(HP_BAR[0], self.card_rect.right - self.edge - 16 - bar_x)
        if bar_w > 20 and hp_y is not None:
            bar_y = hp_y + (self.small.get_height() - HP_BAR[1]) // 2
            surface.fill(HP_BACK, (bar_x, bar_y, bar_w, HP_BAR[1]))
            filled = round(bar_w * state.stat("hp") / max(state.stat("max_hp"), 1))
            if filled:
                surface.fill(HP_FILL, (bar_x, bar_y, filled, HP_BAR[1]))

    def _draw_tabs(self, surface):
        for i, name in enumerate(TABS):
            rect = self._tab_rect(i)
            if i == self.tab and self.focus != "tabs":
                color = YELLOW      # the open tab, while the heart is in the panel
            else:
                color = WHITE
            self._text(surface, name, (rect.x + 64, rect.y + 8), color)
            if i == self.tab and self.focus == "tabs":
                _draw_heart(surface, rect.x + 28, rect.y + 8 + (self.font.get_height() - 20) // 2)

    def _draw_self(self, surface):
        state, rules = self.state, self.overworld.world.stat_rules()
        limits = state.limits   # a server can hide some stats (serverrules.py)
        hidden = limits.hidden if limits is not None else (lambda _key: False)
        x, y = self._content_x(), self.right_rect.y + self.edge + 16
        col2 = x + 340
        width = self.right_rect.right - self.edge - 28 - x
        crew, companion = self.overworld.state.crew, self.companion
        self._text(surface, f'"{self.shown_name}"', (x, y), max_width=width - 330 if crew.here else width, names=[self.shown_name])
        if crew.here and not crew.off:   # (20b) whose it is, and the arrows to switch
            for i in range(2):
                rect = self._switch_rect(i)
                _draw_side_arrow(surface, rect, bool(i), YELLOW if rect.collidepoint(pygame.mouse.get_pos()) else WHITE)
            if companion is not None:
                word = "In reserve" if (self.you, companion.id) in self.party_rows()[1] else "Companion"
                self._text(surface, word, (self._switch_rect(0).x - 16 - self.small.size(word)[0], y + 6), GREY, small=True)
        y += 56
        if not hidden("lv"):
            self._text(surface, f"LV {state.stat('lv')}", (x, y))
        y += LINE
        if not hidden("hp"):
            self._text(surface, f"HP {state.stat('hp')} / {state.stat('max_hp')}", (x, y))
        y += LINE + 16
        for name, right_label, right_value in (("AT", "EXP", state.stat("exp")),
                                               ("DF", "NEXT", state.next_level())):
            bonus = state.bonus(name.lower())
            text = f"{name} {state.stat(name.lower())}"
            if bonus:
                text += f" ({bonus:+d})"
            if not hidden(name.lower()):
                self._text(surface, text, (x, y))
            if right_value is not None and not hidden("exp") and not (right_label == "NEXT" and hidden("lv")):
                self._text(surface, f"{right_label}: {right_value}", (col2, y))
            y += LINE
        y += 16
        for label, slot in (("WEAPON", "weapon"), ("ARMOR", "armor")):
            item = state.equipped[slot]
            value = self.overworld.world.items().get(item).name if item else "(none)"
            shown = self._text(surface, f"{label}: ", (x, y))
            self._text(surface, value, (x + shown, y), WHITE if item else GREY,
                       max_width=width - shown)
            y += LINE
        y += 16
        cells = [] if hidden("money") else [(rules.money_name, str(state.stat("money")))]
        for line in rules.extra if companion is None else ():
            if state.check(line.condition) and not hidden(line.label):
                cells.append((line.label, plain_text(state.fill(line.text))))
        for i, (label, value) in enumerate(cells):
            cx = x if i % 2 == 0 else col2
            cy = y + (i // 2) * LINE
            self._text(surface, f"{label}: {value}", (cx, cy),
                       max_width=(col2 - x - 20) if i % 2 == 0 else (x + width - col2))

    def _draw_items(self, surface):
        x = self._content_x()
        right = self.right_rect.right - self.edge - 28
        if not self.item_ids:
            self._text(surface, "Nothing here yet.", (x + 36, self._item_rect(0).y + 6),
                       GREY)
            return
        items, state = self.overworld.world.items(), self.state
        for row in range(min(ITEM_ROWS, len(self.item_ids) - self.scroll)):
            index = self.scroll + row
            rect = self._item_rect(row)
            item_id = self.item_ids[index]
            count = state.count(item_id)
            ty = rect.y + (ROW - self.font.get_height()) // 2
            count_text = f"x{count}" if count > 1 else ""
            count_w = self.small.size(count_text)[0] if count_text else 0
            chosen = index == self.item_index and self.focus == "actions"
            self._text(surface, items.get(item_id).name, (x + 36, ty), YELLOW if chosen else WHITE,
                       max_width=right - x - 36 - count_w - 16)
            if count_text:
                self._text(surface, count_text, (right - count_w, ty + 6), GREY, small=True)
            if index == self.item_index and self.focus == "items":
                _draw_heart(surface, x, ty + (self.font.get_height() - 20) // 2)
        # More above / below
        list_bottom = self._item_rect(ITEM_ROWS - 1).bottom
        if self.scroll > 0:  # in the margin right of the list
            _draw_arrow(surface, right + 14, self._item_rect(0).y + 14, up=True)
        if self.scroll + ITEM_ROWS < len(self.item_ids):
            _draw_arrow(surface, right + 14, list_bottom - 26, up=False)

        # The selected item: what it is, its description, and what you can do with it
        item = self.selected_item()
        y = list_bottom + 14
        surface.fill(DISABLED, (x, y, right - x, 2))
        y += 12
        if self.status:
            for line in wrap_text(self.small, self.status[0], right - x)[:4]:
                self._text(surface, line, (x, y), self.status[1], small=True)
                y += SMALL_LINE
        else:
            self._text(surface, _kind_line(item), (x, y), GREY, small=True, max_width=right - x)
            y += SMALL_LINE
            description = plain_text(state.fill(item.description)) or "(No description.)"
            for line in wrap_text(self.small, description, right - x)[:3]:
                self._text(surface, line, (x, y), small=True)
                y += SMALL_LINE
        for i, (label, enabled) in enumerate(self.actions()):
            rect = self._action_rect(i)
            ty = rect.y + (rect.height - self.font.get_height()) // 2
            self._text(surface, label, (rect.x + 36, ty), WHITE if enabled else DISABLED)
            if self.focus == "actions" and i == self.action:
                _draw_heart(surface, rect.x, ty + (self.font.get_height() - 20) // 2)
        if self.companion is not None:   # (20b)
            word = fit_line(self.small, f"For {self.companion.name}", [self.companion.name], right - self._action_rect(1).right - 10)
            self._text(surface, word, (right - self.small.size(word)[0], self._action_rect(0).y + 10), YELLOW, small=True)

    def _draw_party(self, surface):
        x, y = self._content_x(), self.right_rect.y + self.edge + 16
        width = self.right_rect.right - self.edge - 28 - x
        self._text(surface, "PARTY", (x, y))
        y += 56
        if self.has_screen:
            self._draw_party_screen(surface, x, width)
            return
        if self.session is not None:
            self._draw_online(surface, x, y, width)
            return
        self._text(surface, f"* {self.name}  (you)", (x, y), max_width=width, names=[self.name])
        y += LINE + 20
        for line in wrap_text(self.small, PARTY_TEXT, width):
            self._text(surface, line, (x, y), GREY, small=True)
            y += SMALL_LINE

    def _draw_party_screen(self, surface, x, width):
        """(20a) The party's members, everyone else online, and what can be done."""
        play, party = self.play, self.party
        session: Any = self.session
        you, pick, crew = self.you, self.picked(), self._crew_rows()
        roster = session.roster if session is not None else []
        rooms = {p.get("id"): str(p.get("room") or "").replace("_", " ").title() for p in roster}
        names = {p.get("id"): str(p.get("name", "?")) for p in roster}
        right = x + width
        heading = {"vote": "Democratic", "leader": "Authoritative"}[play.mode] if party is not None else \
            " - ".join([str(session.server_info.get("name", ""))] + session.status_lines()[:1]) if session is not None else "Playing offline"
        shown = fit_text(self.small, heading, width - 180)
        self._text(surface, shown, (right - self.small.size(shown)[0], self.right_rect.y + self.edge + 24), GREY, small=True)
        members, others = self.party_rows()
        heart = self.focus in ("party", "partyact")
        for pid, rect in self._party_rects():
            color = YELLOW if heart and pid == pick else WHITE
            if heart and pid == pick and self.focus == "party":
                _draw_heart(surface, rect.x, rect.y + 10 if pid in members else rect.y + 5)
            if pid == OWN_ROW:   # (20c)
                self._text(surface, "Your companions...", (rect.x + 36, rect.y), color, small=True)
            elif pid in crew:   # (20b)
                self._draw_companion(surface, crew[pid], rect, color, big=pid in members)
            elif pid in members:
                self._draw_member(surface, pid, rect, color, party, names, rooms)
            else:
                self._text(surface, names.get(pid, "?"), (rect.x + 36, rect.y), color, small=True, max_width=300, names=[names.get(pid, "?")])
                self._text(surface, rooms.get(pid) or "Somewhere", (rect.x + 360, rect.y), GREY, small=True, max_width=width - 360)
        reserve = len([k for k in others if k in crew])   # (20b)
        strangers = len([k for k in others if not isinstance(k, tuple)])
        online = f"Others online: {strangers}" if strangers else "Nobody else is online."
        words = ([f"In reserve: {reserve}"] if reserve else []) + ([online] if self.has_parties else [])
        self._text(surface, "    ".join(words), (x, self.online_y), GREY, small=True)
        if len(others) > ONLINE_ROWS:
            top = self.online_y + 32
            if self.party_scroll > 0:
                _draw_arrow(surface, right - 6, top + 4, up=True)
            if self.party_scroll < len(others) - ONLINE_ROWS:
                _draw_arrow(surface, right - 6, top + ONLINE_ROWS * ONLINE_ROW - 16, up=False)
        y = self._party_action_rect(0).y
        surface.fill(DISABLED, (x, y - 44, width, 2))
        self._text(surface, self.party_note(), (x, y - 34), YELLOW if self.party_armed else GREY, small=True, max_width=width)
        if party is None and pick != you and not isinstance(pick, tuple) and not self._known(pick):
            return
        for i, (label, enabled, _do) in enumerate(self.party_actions()):
            rect = self._party_action_rect(i)
            ty = rect.y + (rect.height - self.font.get_height()) // 2
            self._text(surface, label, (rect.x + 36, ty), WHITE if enabled else DISABLED, max_width=rect.width - 36)
            if self.focus == "partyact" and i == self.party_action:
                _draw_heart(surface, rect.x, ty + (self.font.get_height() - 20) // 2)

    def _known(self, pid):
        """Whether the server says which version another player has."""
        return self.session is not None and self.session.version_of(pid) is not None

    def _draw_companion(self, surface, row, rect, color, big):
        """(20b) A companion's row: like a player's when they come along, a line when they're in reserve."""
        both = [row["name"], row["whose"] or "Companion"]
        whose = f"{row['whose']}'s companion" if row["whose"] else "Companion"
        if not big:
            self._text(surface, row["name"], (rect.x + 36, rect.y), color, small=True, max_width=300, names=both)
            self._text(surface, f"{whose}, LV {row['lv']}", (rect.x + 360, rect.y), GREY, small=True, max_width=rect.width - 360, names=both)
            return
        used = self._text(surface, row["name"], (rect.x + 36, rect.y), color, max_width=300, names=both)
        self._text(surface, whose, (rect.x + 36 + used + 12, rect.y + 6), GREY, small=True, max_width=rect.width - used - 60, names=both)
        self._draw_vitals(surface, row, rect.x + 36, rect.y + 34)

    def _draw_vitals(self, surface, member, x, y):
        """LV, HP and its bar; returns how wide."""
        hidden = self.state.limits.hidden if self.state.limits is not None else (lambda _key: False)
        parts = [] if hidden("lv") else [f"LV {member['lv']}"]
        if member["max_hp"] > 0 and not hidden("hp"):
            parts.append(f"HP {member['hp']}/{member['max_hp']}")
        used = self._text(surface, "   ".join(parts), (x, y), small=True)
        if member["max_hp"] > 0 and not hidden("hp"):
            bar = pygame.Rect(x + used + 14, y + (self.small.get_height() - HP_BAR[1]) // 2, 90, HP_BAR[1])
            surface.fill(HP_BACK, bar)
            surface.fill(HP_FILL, (bar.x, bar.y, round(bar.width * max(0, min(1, member["hp"] / member["max_hp"]))), bar.height))
            used += 104
        return used

    def _draw_member(self, surface, pid, rect, color, party: Any, names, rooms):
        you = self.you
        member: Any = next((m for m in party["members"] if m["id"] == pid), None) if party is not None else None
        leads = party is not None and party["leader"] == pid
        role = "  LEADS" if leads else ""
        name = names.get(pid) or (member["name"] if member else self.name)
        used = self._text(surface, name, (rect.x + 36, rect.y), color, max_width=300, names=[name])
        if pid == you or role:
            self._text(surface, ("(you)" if pid == you else "") + role, (rect.x + 36 + used + 12, rect.y + 6), GREY, small=True)
        x, y = rect.x + 36, rect.y + 34
        if member is None and self.session is None:   # (20b: offline, with companions)
            state = self.overworld.state
            self._draw_vitals(surface, {k: state.stat(k) for k in ("lv", "hp", "max_hp")}, x, y)
            return
        if member is None:
            self._text(surface, rooms.get(pid) or "", (x, y), GREY, small=True, max_width=rect.width - 40)
            return
        if not leads:
            word = "FOLLOWING" if member["following"] else "DETACHED"
            self._text(surface, word, (rect.right - self.small.size(word)[0], rect.y + 6),
                       YELLOW if member["following"] else GREY, small=True)
        used = self._draw_vitals(surface, member, x, y)
        self._text(surface, rooms.get(pid) or "", (max(x + used + 20, rect.x + 360), y), GREY, small=True,
                   max_width=rect.right - max(x + used + 20, rect.x + 360))

    def _draw_online(self, surface, x, y, width):
        """Who's on the server, and where (a server without parties: older, or its rules say so)."""
        session = self.session
        server = str(session.server_info.get("name", "this server"))
        roster = session.roster
        self._text(surface, f"On {server}: {len(roster)} player{'s' if len(roster) != 1 else ''}",
                   (x, y), GREY, small=True, max_width=width)
        y += SMALL_LINE
        for line in session.status_lines()[:2]:   # the join code, the router port
            self._text(surface, line, (x, y), GREY, small=True, max_width=width)
            y += SMALL_LINE
        y += 12
        shown = roster[:8]
        for entry in shown:
            name = str(entry.get("name", "?"))
            you = entry.get("id") == session.you
            room = str(entry.get("room") or "arriving").replace("_", " ").title()
            label_w = self._text(surface, f"* {name}" + ("  (you)" if you else ""), (x, y),
                                 YELLOW if you else WHITE, max_width=width - 200, names=[name])
            self._text(surface, room, (x + max(label_w + 24, 360), y + 6), GREY, small=True,
                       max_width=width - max(label_w + 24, 360))
            y += LINE
        if len(roster) > len(shown):
            self._text(surface, f"...and {len(roster) - len(shown)} more", (x, y), GREY, small=True)

    def _draw_config(self, surface):
        x, y = self._content_x(), self.right_rect.y + self.edge + 16
        self._text(surface, "CONFIG", (x, y))
        rect = self._config_rect()
        ty = rect.y + (rect.height - self.font.get_height()) // 2
        self._text(surface, "Settings", (rect.x + 36, ty))
        if self.focus == "config":
            _draw_heart(surface, rect.x, ty + (self.font.get_height() - 20) // 2)
        self._text(surface, "Volume, mute and fullscreen.", (rect.x + 36, rect.bottom + 2), GREY,
                   small=True)
        y = rect.bottom + 64
        self._text(surface, "Controls", (x, y))
        y += 48
        for keys, what in CONTROLS:
            self._text(surface, keys, (x, y), YELLOW, small=True)
            self._text(surface, what, (x + 210, y), small=True)
            y += SMALL_LINE + 4


def _kind_line(item):
    kind = KIND_NAMES.get(item.type, "Item")
    parts = [kind]
    if item.equippable:
        parts += [f"{name} {value:+d}" for name, value in (("AT", item.at), ("DF", item.df)) if value]
    elif item.type == "consumable" and item.heal:
        parts.append(f"restores {item.heal} HP")
    elif item.type == "key":
        parts.append("can't be thrown away")
    return "  -  ".join(parts)


def _draw_heart(surface, x, y, size=4):
    for row, pattern in enumerate(HEART):
        for col, cell in enumerate(pattern):
            if cell == "X":
                surface.fill(HEART_RED, (x + col * size, y + row * size, size, size))


def _draw_side_arrow(surface, rect, right, color, size=4):
    """(20b) A triangle pointing left or right, in the middle of rect."""
    for col in range(4):
        height = (3 - col if right else col) * 2 + 1
        surface.fill(color, (rect.centerx - 8 + col * size, rect.centery - height * size // 2, size, height * size))


def _draw_arrow(surface, x, y, up, size=3):
    """A small grey triangle meaning "more this way"."""
    for row in range(4):
        width = (row if up else 3 - row) * 2 + 1
        surface.fill(GREY, (x - width * size // 2, y + row * size, width * size, size))
