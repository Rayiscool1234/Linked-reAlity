"""The trade screen (step 16e), over the world: what you give on the left, what they give on
the right, and below, your bag (or what's happening) and the menu: Add, Take back, Money,
Confirm and Cancel. The server keeps the table and does the swap (trades.py); this screen
shows it and sends your side.

    screen = TradeScreen(font, small, panel)
    screen.open(trade_id, name, world, state, send, money_off)   # send(action, **fields)
    screen.table(update) / screen.note(text) / screen.close()
    every event: screen.handle_event(evt) -> True if it used it; every frame: update(dt), draw(surface)

Keys as in the shop: arrows move, Z or Enter picks, X or Shift goes back (in the menu, X
cancels the trade). Picking how many: left and right by one, up and down by ten. Money:
the same, or type the amount. The mouse works too.
"""
from typing import Any

import pygame

from gamestate import MAX_ITEM_COUNT
from shopscreen import BACK, CONFIRM, DOWN, GREEN, LEFT_KEYS, RIGHT_KEYS, UP, _arrow, _heart
import ui   # (19d fix 1: ui.GLIDE)
from ui import DISABLED, GREY, WHITE, YELLOW, fit_line, fit_text, play_sound, wrap_text

MAX_LINES = 12              # different things on each side (trades.py checks it too)
MAX_MONEY = 999_999
YOURS = pygame.Rect(16, 64, 620, 282)     # (below the chat's corner hint)
THEIRS = pygame.Rect(644, 64, 620, 282)
BAG = pygame.Rect(16, 358, 836, 346)
MENU = pygame.Rect(856, 358, 408, 346)
ROWS = 6                     # bag rows shown at once
ROW_H = 40
KINDS = (("items", "Items", ("item", "consumable")), ("weapons", "Weapons", ("weapon",)),
         ("armor", "Armor", ("armor",)))
CHOICES = ("Add", "Take back", "Money", "Confirm", "Cancel")


class TradeScreen:
    me = ""                 # (the stakes screen shows both names)
    trade_id: int
    name: str
    world: Any
    state: Any
    send: Any
    items: Any
    money_name: str
    money_off: bool
    mine: dict
    theirs: dict
    you_ok: bool
    them_ok: bool
    swapping: bool
    wait: float
    words: str
    mode: str
    index: int
    top: int
    kind: int
    picked: Any
    count: int
    typed: str
    choices = CHOICES           # (20.5a: stakesscreen.py has its own, and its own words)

    def __init__(self, font, small, panel):
        self.font, self.small = font, small
        self.side_back = panel.build(YOURS.size)
        self.bag_back = panel.build(BAG.size)
        self.menu_back = panel.build(MENU.size)
        self.dim = pygame.Surface((1280, 720), pygame.SRCALPHA)
        self.dim.fill((0, 0, 0, 150))
        self.visible = False
        self.hot = []

    # --- Opening, the server's word ---

    def open(self, trade_id, name, world, state, send, money_off=False):
        self.trade_id, self.name = trade_id, name
        self.world, self.state, self.send = world, state, send
        self.items = world.items()
        self.money_name = world.stat_rules().money_name
        self.money_off = money_off
        self.mine = {"items": [], "money": 0}
        self.theirs = {"items": [], "money": 0}
        self.you_ok = self.them_ok = self.swapping = False
        self.wait = 0.0               # seconds until Confirm can be pressed
        self.words = f"* What will you give {name}?"
        self.mode = "menu"
        self.index = 0
        self.top = 0
        self.kind = 0                 # KINDS index while adding
        self.picked = None            # the item id being added
        self.count = 1
        self.typed = ""               # money as typed
        self.visible = True

    def close(self):
        self.visible = False

    def table(self, update):
        """The server's table (an "update" message)."""
        you, them = update.get("you"), update.get("them")
        if isinstance(you, dict):
            self.mine = _offer(you)
        if isinstance(them, dict):
            changed = _offer(them) != self.theirs
            self.theirs = _offer(them)
            if changed and self.mode == "menu" and not self.swapping:
                self.words = f"* {self.name} changed their side."
        was_ok = self.them_ok
        self.you_ok, self.them_ok = update.get("you_ok") is True, update.get("them_ok") is True
        self.swapping = update.get("swapping") is True
        wait = update.get("wait")
        self.wait = float(wait) if isinstance(wait, (int, float)) and not isinstance(wait, bool) else 0.0
        if self.them_ok and not was_ok and not self.you_ok:
            self.words = f"* {self.name} has confirmed."
        if self.swapping:
            self.words = "* Trading..."
        if self.mode in ("take",):
            self.index = min(self.index, max(0, len(self._take_rows()) - 1))

    def note(self, text):
        self.words = text if text.startswith("*") else f"* ({text})"

    # --- What's what ---

    def _item(self, item_id):
        return self.items.get(item_id)

    def _name(self, item_id):
        item = self._item(item_id)
        return item.name if item is not None else item_id

    def _offered(self, item_id):
        return next((count for i, count in self.mine["items"] if i == item_id), 0)

    def _allowed(self, item_id):
        limits = self.state.limits
        return limits is None or limits.item_allowed(item_id)

    def _bag_rows(self):
        """[(item id, label, how many you can still add, enabled)] of the kind being added."""
        _key, _label, types = KINDS[self.kind]
        rows = []
        for item_id, count in self.state.items.items():
            item = self._item(item_id)
            if count <= 0 or item is None or item.type not in types:
                continue
            free = count - self._offered(item_id)
            enabled = free > 0 and self._allowed(item_id) and (
                self._offered(item_id) > 0 or len(self.mine["items"]) < MAX_LINES)
            rows.append((item_id, item.name + (f" x{free}" if free != 1 else ""), free, enabled))
        return rows

    def _take_rows(self):
        rows = [(item_id, self._line(item_id, count)) for item_id, count in self.mine["items"]]
        if self.mine["money"]:
            rows.append(("$money", self._money(self.mine["money"])))
        return rows

    def _line(self, item_id, count):
        return self._name(item_id) + (f" x{count}" if count > 1 else "")

    def _money(self, amount):
        return f"{amount}{self.money_name}" if len(self.money_name) <= 2 else f"{amount} {self.money_name}"

    def _choice_enabled(self, choice):
        if self.swapping:
            return choice == "Cancel"
        if choice == "Add":
            return any(row[3] for kind in range(len(KINDS)) for row in self._rows_of(kind))
        if choice == "Take back":
            return bool(self._take_rows())
        if choice == "Money":
            return not self.money_off and self.state.stat("money") > 0 or bool(self.mine["money"])
        if choice == "Confirm":
            return self.you_ok or self.wait <= 0
        return True

    def _rows_of(self, kind):
        keep = self.kind
        self.kind = kind
        rows = self._bag_rows()
        self.kind = keep
        return rows

    def _choice_label(self, choice):
        return "Unconfirm" if choice == "Confirm" and self.you_ok else choice

    # --- Changing your side ---

    def _send_offer(self):
        self.send("offer", items=[list(line) for line in self.mine["items"]], money=self.mine["money"])

    def _add(self, item_id, count):
        items = [list(line) for line in self.mine["items"]]
        line = next((line for line in items if line[0] == item_id), None)
        if line is not None:
            line[1] = min(MAX_ITEM_COUNT, line[1] + count)
        else:
            items.append([item_id, count])
        self.mine = {"items": items, "money": self.mine["money"]}
        self._send_offer()

    def _take(self, key):
        if key == "$money":
            self.mine = {"items": self.mine["items"], "money": 0}
        else:
            self.mine = {"items": [line for line in self.mine["items"] if line[0] != key], "money": self.mine["money"]}
        self._send_offer()

    def _set_money(self, amount):
        self.mine = {"items": self.mine["items"], "money": amount}
        self._send_offer()

    # --- Keys and the mouse ---

    def update(self, dt):
        if self.wait > 0:
            self.wait = max(0.0, self.wait - dt)

    def handle_event(self, evt):
        if not self.visible:
            return False
        if evt.type == pygame.MOUSEMOTION:
            for rect, mode, index, _action in self.hot:
                if rect.collidepoint(evt.pos) and mode == self.mode and index is not None and self.mode != "count":
                    self.index = index
            return False
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            for rect, mode, index, action in self.hot:
                if rect.collidepoint(evt.pos):
                    if mode == self.mode and index is not None:
                        self.index = index
                    action()
                    return True
            return False
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 3:
            self._back()
            return True
        if evt.type == pygame.TEXTINPUT and self.mode == "money" and getattr(evt, "pasted", False):   # (19e fix 2)
            digits = "".join(ch for ch in evt.text if ch in "0123456789")[:12]
            if digits:
                self.typed = str(min(self._money_most(), int(digits))).lstrip("0")
            return True
        if evt.type != pygame.KEYDOWN:
            return False
        key = evt.key
        if self.mode == "money" and self._type_money(evt):
            return True
        if key in UP:
            self._move(-1)
        elif key in DOWN:
            self._move(1)
        elif key in LEFT_KEYS:
            self._sideways(-1)
        elif key in RIGHT_KEYS:
            self._sideways(1)
        elif key in CONFIRM:
            self._pick()
        elif key in BACK:
            self._back()
        else:
            return False
        return True

    def _rows_now(self):
        if self.mode == "menu":
            return list(self.choices)
        if self.mode == "bag":
            return self._bag_rows()
        if self.mode == "take":
            return self._take_rows()
        return []

    def _move(self, step):
        if self.mode == "count":
            self._change_count(-10 * step)
            return
        if self.mode == "money":
            self._change_money(-10 * step)
            return
        rows = self._rows_now()
        if not rows:
            return
        self.index = (self.index + step) % len(rows)
        if self.index < self.top:
            self.top = self.index
        elif self.index >= self.top + ROWS:
            self.top = self.index - ROWS + 1
        play_sound("hover")

    def _sideways(self, step):
        if self.mode == "bag":
            self.kind = (self.kind + step) % len(KINDS)
            self.index = self.top = 0
            play_sound("hover")
        elif self.mode == "count":
            self._change_count(step)
        elif self.mode == "money":
            self._change_money(step)

    def _change_count(self, step):
        most = self._most()
        self.count = max(1, min(most, self.count + step))
        play_sound("hover")

    def _most(self):
        row: Any = next((r for r in self._bag_rows() if r[0] == self.picked), None)
        return max(1, row[2]) if row else 1

    def _money_most(self):
        return max(0, min(MAX_MONEY, self.state.stat("money")))

    def _change_money(self, step):
        current = int(self.typed or 0)
        self.typed = str(max(0, min(self._money_most(), current + step)))
        play_sound("hover")

    def _type_money(self, evt):
        if evt.key == pygame.K_BACKSPACE:
            self.typed = self.typed[:-1]
            return True
        char = getattr(evt, "unicode", "") or ""
        if len(char) == 1 and char.isdigit():
            typed = (self.typed + char).lstrip("0")
            if int(typed or 0) <= self._money_most():
                self.typed = typed
            else:
                self.typed = str(self._money_most())
            return True
        return False

    def _pick(self):
        if self.mode == "menu":
            choice = self.choices[self.index]
            if not self._choice_enabled(choice):
                play_sound("click")
                if choice == "Confirm":
                    self.words = "* (Wait a moment: something just changed.)"
                return
            play_sound("click")
            self._do(choice)
        elif self.mode == "bag":
            rows = self._bag_rows()
            if not rows or not rows[self.index][3]:
                play_sound("click")
                if rows and not self._allowed(rows[self.index][0]):
                    self.words = f"* ({rows[self.index][1].split(' x')[0]} isn't allowed on this server.)"
                elif rows and len(self.mine["items"]) >= MAX_LINES:
                    self.words = f"* (At most {MAX_LINES} different things.)"
                return
            self.picked, self.count = rows[self.index][0], 1
            if rows[self.index][2] == 1:
                self._add(self.picked, 1)
                self._after_add()
            else:
                self.mode = "count"
            play_sound("click")
        elif self.mode == "count":
            self._add(self.picked, self.count)
            play_sound("click")
            self._after_add()
        elif self.mode == "take":
            rows = self._take_rows()
            if rows:
                self._take(rows[self.index][0])
                play_sound("click")
            if not self._take_rows():
                self._to_menu()
            else:
                self.index = min(self.index, len(self._take_rows()) - 1)
        elif self.mode == "money":
            self._set_money(int(self.typed or 0))
            play_sound("click")
            self._to_menu()

    def _after_add(self):
        self.mode = "bag"
        rows = self._bag_rows()
        self.index = min(self.index, max(0, len(rows) - 1))

    def _do(self, choice):
        if choice == "Add":
            self.mode, self.index, self.top = "bag", 0, 0
            self.kind = next((k for k in range(len(KINDS)) if any(r[3] for r in self._rows_of(k))), 0)
        elif choice == "Take back":
            self.mode, self.index, self.top = "take", 0, 0
        elif choice == "Money":
            self.mode = "money"
            self.typed = str(self.mine["money"] or "")
        elif choice == "Confirm":
            self.send("confirm", on=not self.you_ok)
            self.words = (f"* Waiting for {self.name} to confirm..." if not self.you_ok and not self.them_ok
                          else self.words)
        elif choice == "Cancel":
            self.send("cancel")
            self.close()

    def _to_menu(self):
        self.mode, self.top = "menu", 0
        self.index = 0

    def _back(self):
        if self.mode == "menu":
            play_sound("click")
            self._do("Cancel")
        elif self.mode == "count":
            self.mode = "bag"
            play_sound("hover")
        else:
            self._to_menu()
            play_sound("hover")

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.blit(self.dim, (0, 0))
        yours, theirs = self._titles()
        self._draw_side(surface, YOURS, yours, self.mine, self.you_ok)
        self._draw_side(surface, THEIRS, theirs, self.theirs, self.them_ok)
        surface.blit(self.bag_back, BAG)
        surface.blit(self.menu_back, MENU)
        if self.mode in ("bag", "count"):
            self._draw_bag(surface)
        elif self.mode == "take":
            self._draw_take(surface)
        else:
            self._draw_words(surface)
        self._draw_menu(surface)

    def _titles(self):
        return "You give", f"{self.name} gives"

    def _have(self):
        """The words beside an amount of money being picked."""
        return f"You have {self._money(self.state.stat('money'))}."

    def _draw_side(self, surface, rect, title, offer, ok):
        surface.blit(self.side_back, rect)
        status = self.small.render("Confirmed" if ok else "Not confirmed yet", True, GREEN if ok else GREY)
        surface.blit(status, (rect.right - 30 - status.get_width(), rect.y + 30))
        surface.blit(self.font.render(fit_line(self.font, title, (self.me, self.name), rect.width - 90 - status.get_width()), True, YELLOW),
                     (rect.x + 30, rect.y + 22))
        lines = [self._line(item_id, count) for item_id, count in offer["items"]]
        if offer["money"]:
            lines.append(self._money(offer["money"]))
        if not lines:
            surface.blit(self.small.render("Nothing yet", True, GREY), (rect.x + 30, rect.y + 70))
        half = (len(lines) + 1) // 2 if len(lines) > 7 else len(lines)
        for i, text in enumerate(lines):
            col, row = (0, i) if i < half else (1, i - half)
            x = rect.x + 30 + col * (rect.width // 2 - 10)
            width = rect.width - 60 if half == len(lines) else rect.width // 2 - 40
            surface.blit(self.small.render(fit_text(self.small, text, width), True, WHITE), (x, rect.y + 70 + row * 28))

    def _draw_words(self, surface):
        y = BAG.y + 26
        for paragraph in self.words.split("\n"):
            for line in wrap_text(self.font, paragraph, BAG.width - 60):
                surface.blit(self.font.render(line, True, WHITE), (BAG.x + 30, y))
                y += 40
        if self.mode == "money":
            self._draw_money(surface)

    def _draw_money(self, surface):
        image = self.font.render(f"<  {self.typed or '0'}  >", True, YELLOW)
        surface.blit(image, (BAG.centerx - image.get_width() // 2, BAG.y + 150))
        hint = self.small.render(fit_text(self.small, f"{self._have()}   Left/right: 1   Up/down: 10   or type it", BAG.width - 40), True, GREY)
        surface.blit(hint, (BAG.centerx - hint.get_width() // 2, BAG.y + 210))
        hint = self.small.render("Z: put it in   X: back", True, GREY)
        surface.blit(hint, (BAG.centerx - hint.get_width() // 2, BAG.y + 246))

    def _draw_bag(self, surface):
        x = BAG.x + 70
        for k, (_key, label, _types) in enumerate(KINDS):
            color = YELLOW if k == self.kind else WHITE
            image = self.small.render(label, True, color)
            surface.blit(image, (x, BAG.y + 22))
            rect = pygame.Rect(x - 6, BAG.y + 16, image.get_width() + 12, 34)
            self.hot.append((rect, "bag", None, lambda each=k: self._pick_kind(each)))
            x += image.get_width() + 40
        hint = self.small.render("< >", True, GREY)
        surface.blit(hint, (BAG.right - 40 - hint.get_width(), BAG.y + 22))
        rows = self._bag_rows()
        if not rows:
            surface.blit(self.small.render(f"No {KINDS[self.kind][1].lower()} in your bag.", True, GREY),
                         (BAG.x + 70, BAG.y + 70))
        for r in range(ROWS):
            index = self.top + r
            if index >= len(rows):
                break
            item_id, label, _free, enabled = rows[index]
            selected = index == self.index
            color = YELLOW if selected else WHITE if enabled else DISABLED
            y = BAG.y + 66 + r * ROW_H
            surface.blit(self.font.render(fit_text(self.font, label, BAG.width - 140), True, color), (BAG.x + 70, y))
            if selected and self.mode == "bag":
                _heart(surface, *ui.GLIDE.at((id(self), "bag"), BAG.x + 34, y + 8))
            self.hot.append((pygame.Rect(BAG.x + 30, y - 4, BAG.width - 60, ROW_H), "bag", index,
                             lambda: self._pick_in("bag")))
        if self.top > 0:
            _arrow(surface, BAG.centerx, BAG.y + 58, up=True)
        if self.top + ROWS < len(rows):
            _arrow(surface, BAG.centerx, BAG.bottom - 16, up=False)
        if self.mode == "count":
            self._draw_count(surface)

    def _pick_kind(self, k):
        if self.mode == "bag":
            self.kind, self.index, self.top = k, 0, 0

    def _draw_count(self, surface):
        box = pygame.Rect(BAG.right - 330, BAG.y + 70, 300, 150)
        surface.fill((0, 0, 0), box)
        pygame.draw.rect(surface, WHITE, box, 2)
        name = self.small.render(fit_text(self.small, self._name(self.picked), box.width - 30), True, WHITE)
        surface.blit(name, (box.centerx - name.get_width() // 2, box.y + 14))
        count = self.font.render(f"<  {self.count}  >", True, YELLOW)
        surface.blit(count, (box.centerx - count.get_width() // 2, box.y + 54))
        hint = self.small.render("Z: put in   X: back", True, GREY)
        surface.blit(hint, (box.centerx - hint.get_width() // 2, box.y + 108))

    def _draw_take(self, surface):
        surface.blit(self.small.render("Take back which?", True, GREY), (BAG.x + 70, BAG.y + 22))
        rows = self._take_rows()
        for r in range(ROWS):
            index = self.top + r
            if index >= len(rows):
                break
            selected = index == self.index
            y = BAG.y + 66 + r * ROW_H
            surface.blit(self.font.render(fit_text(self.font, rows[index][1], BAG.width - 140), True,
                                          YELLOW if selected else WHITE), (BAG.x + 70, y))
            if selected:
                _heart(surface, *ui.GLIDE.at((id(self), "bag"), BAG.x + 34, y + 8))
            self.hot.append((pygame.Rect(BAG.x + 30, y - 4, BAG.width - 60, ROW_H), "take", index,
                             lambda: self._pick_in("take")))
        if self.top > 0:
            _arrow(surface, BAG.centerx, BAG.y + 58, up=True)
        if self.top + ROWS < len(rows):
            _arrow(surface, BAG.centerx, BAG.bottom - 16, up=False)

    def _draw_menu(self, surface):
        for i, choice in enumerate(self.choices):
            enabled = self._choice_enabled(choice)
            selected = i == self.index and self.mode == "menu"
            color = YELLOW if selected else WHITE if enabled else DISABLED
            y = MENU.y + 26 + i * 44
            surface.blit(self.font.render(fit_text(self.font, self._choice_label(choice), MENU.width - 100), True, color), (MENU.x + 70, y))
            if selected:
                _heart(surface, *ui.GLIDE.at((id(self), "menu"), MENU.x + 34, y + 8))
            self.hot.append((pygame.Rect(MENU.x + 30, y - 4, MENU.width - 60, 44), "menu", i,
                             lambda n=i: self._click_menu(n)))
        money = self.small.render("Money off" if self.money_off else self._money(self.state.stat("money")), True, WHITE)
        surface.blit(money, (MENU.right - 30 - money.get_width(), MENU.bottom - 30 - money.get_height()))

    def _click_menu(self, i):
        if self.mode != "menu":
            self._to_menu()
        self.index = i
        self._pick()

    def _pick_in(self, mode):
        if self.mode == mode:
            self._pick()


def _offer(raw):
    """An offer as the server sent it, checked."""
    items = []
    for entry in raw.get("items") or []:
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str) and \
                isinstance(entry[1], int) and not isinstance(entry[1], bool) and entry[1] > 0:
            items.append([entry[0][:64], min(MAX_ITEM_COUNT, entry[1])])
    money = raw.get("money")
    money = money if isinstance(money, int) and not isinstance(money, bool) and money > 0 else 0
    return {"items": items[:MAX_LINES], "money": min(MAX_MONEY, money)}
