"""The character menu: your stats and items at a glance (C in a world, or Pause > Character).

    menu = CharacterMenu(font, small_font, panel, on_exit=..., on_close=..., on_settings=...)
    menu.overworld = overworld
    menu.open()                      # opens on SELF; open("config") opens another tab
    menu.handle_event(evt); menu.draw(screen)

Left: a card with your name, LV, HP and money, and the tabs SELF, ITEMS, PARTY and
CONFIG. Right: the open tab. SELF shows your stats and equipment (and any extra lines
the world's stats.json adds); ITEMS lists what you carry, with USE / EQUIP and DROP.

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
from ui import DISABLED, GREY, WHITE, YELLOW, fit_text, play_sound, wrap_text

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
STATUS_COLOR = YELLOW
HP_BAR = (112, 12)
HP_BACK, HP_FILL = (128, 0, 0), (255, 255, 0)

KIND_NAMES = {"item": "Item", "consumable": "Consumable", "weapon": "Weapon",
              "armor": "Armor", "key": "Key item"}

PARTY_TEXT = ("You're playing offline, so multiplayer isn't active.\n\n"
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
        self.session = None    # online.OnlineSession when on a server: PARTY lists who's on
        self.visible = False

        self.card_rect = pygame.Rect(LEFT_X, TOP, LEFT_W, CARD_H)
        self.tabs_rect = pygame.Rect(LEFT_X, TOP + CARD_H + GAP, LEFT_W, BOTTOM - TOP - CARD_H - GAP)
        self.right_rect = pygame.Rect(RIGHT_X, TOP, RIGHT_W, BOTTOM - TOP)
        self.edge = panel.edge
        self.backgrounds = [(panel.build(r.size), r)
                            for r in (self.card_rect, self.tabs_rect, self.right_rect)]

        self.tab = 0
        self.focus = "tabs"    # "tabs", "items", "actions" or "config"
        self.item_ids = []
        self.item_index = 0
        self.scroll = 0
        self.action = 0        # 0 = USE / EQUIP, 1 = DROP
        self.drop_armed = None
        self.status = None     # (text, colour) shown instead of the item's description

    # --- What main.py calls ---

    def open(self, tab="self"):
        self.tab = TABS.index(tab.upper()) if tab.upper() in TABS else 0
        self.focus = "config" if TABS[self.tab] == "CONFIG" else "tabs"
        self.item_index = self.scroll = self.action = 0
        self.drop_armed = self.status = None
        self.refresh()
        self.visible = True

    def close(self):
        self.visible = False

    def update(self, _pos):
        pass  # the heart only follows the mouse when it moves (see handle_event)

    def back(self):
        """X / Escape: one step back; at the top, leave the menu."""
        self.drop_armed = None
        if self.focus == "actions":
            self.focus = "items"
        elif self.focus in ("items", "config"):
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

    # --- Items ---

    @property
    def state(self):
        return self.overworld.state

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
            if self.overworld.use_item(item.id) and self.on_close:
                self.on_close()   # its script or message plays out in the world
        elif label == "EQUIP":
            self.drop_armed = None
            if self.state.equip(item.id):
                self.status = (f"You equipped the {item.name}.", STATUS_COLOR)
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
        if name == "ITEMS":
            for row in range(min(ITEM_ROWS, len(self.item_ids) - self.scroll)):
                if self._item_rect(row).collidepoint(pos):
                    return "item", self.scroll + row
            if self.item_ids:
                for i in range(2):
                    if self._action_rect(i).collidepoint(pos):
                        return "action", i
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
        elif kind == "item":
            if index != self.item_index:
                self.item_index = index
                self._selection_changed()
            self.focus, self.action = "actions", 0
            play_sound("click")
        elif kind == "action":
            self.focus, self.action = "actions", index
            self.do_action(index)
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

    def _content_x(self):
        return self.right_rect.x + self.edge + 28

    def _item_rect(self, row):
        y = self.right_rect.y + self.edge + 20 + row * ROW
        return pygame.Rect(self._content_x(), y, self.right_rect.width - 2 * self.edge - 56, ROW)

    def _action_rect(self, i):
        y = self.right_rect.bottom - self.edge - 52
        return pygame.Rect(self._content_x() + i * 240, y, 200, 44)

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

    def _text(self, surface, text, pos, color=WHITE, small=False, max_width=None):
        font_obj = self.small if small else self.font
        if max_width is not None:
            text = fit_text(font_obj, text, max_width)
        image = font_obj.render(text, True, color)
        surface.blit(image, pos)
        return image.get_width()

    def _draw_card(self, surface):
        state, rules = self.state, self.overworld.world.stat_rules()
        x = self.card_rect.x + self.edge + 22
        y = self.card_rect.y + self.edge + 12
        inner = self.card_rect.width - 2 * self.edge - 44
        self._text(surface, self.name, (x, y), max_width=inner)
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
        self._text(surface, f'"{self.name}"', (x, y), max_width=width)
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
        for line in rules.extra:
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
            self._text(surface, "You aren't carrying anything.", (x + 36, self._item_rect(0).y + 6),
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

    def _draw_party(self, surface):
        x, y = self._content_x(), self.right_rect.y + self.edge + 16
        width = self.right_rect.right - self.edge - 28 - x
        self._text(surface, "PARTY", (x, y))
        y += 56
        if self.session is not None:
            self._draw_online(surface, x, y, width)
            return
        self._text(surface, f"* {self.name}  (you)", (x, y), max_width=width)
        y += LINE + 20
        for line in wrap_text(self.small, PARTY_TEXT, width):
            self._text(surface, line, (x, y), GREY, small=True)
            y += SMALL_LINE

    def _draw_online(self, surface, x, y, width):
        """Who's on the server, and where (parties themselves come later)."""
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
                                 YELLOW if you else WHITE, max_width=width - 200)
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


def _draw_arrow(surface, x, y, up, size=3):
    """A small grey triangle meaning "more this way"."""
    for row in range(4):
        width = (row if up else 3 - row) * 2 + 1
        surface.fill(GREY, (x - width * size // 2, y + row * size, width * size, size))
