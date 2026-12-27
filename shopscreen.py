"""The shop screen (step 16d), laid out as in Deltarune: the shopkeeper on top, their words on
the bottom left and Buy, Sell, Talk and Exit on the bottom right, with your money.

    screen = ShopScreen(font, small, panel, audio)
    screen.open(view, on_close=lambda: ...)
    every event: screen.handle_event(evt);  every frame: screen.update(dt); screen.draw(surface)

A view is what the screen shows and asks: WorldShopView (one of the world's shops, or a
server's, run in your own game like a chest) or a player's shop (playershop.ShopView, where
every sale goes through the server). Views have:

    name, sheet (the shopkeeper's look), background (a Surface or None), voice() (a blip, or
    None), money_name, money_off (no money on this server), can_talk
    line(key)                       what the shopkeeper says (shoplib.LINES)
    money()                         your money
    offers() -> [Offer]             what it sells
    bag(kind) -> [Offer]            what you could sell of a kind ("items", "weapons", "armor"),
                                    with the shop's price (None: it won't buy it)
    have(item_id), item(item_id), worn(slot), stat(name)
    buy(item_id, count, price, done) / sell(item_id, count, price, done)
                                    done(line key or text) when it's over (at once, or when
                                    the server has answered)
    topics() -> [(name, first script, scripts)]; state (for talk)
    closed                          a reason when the shop went away (a player's), else None

Keys as in Deltarune: arrows move, Z or Enter picks, X or Shift goes back; left and right
pick how many. The mouse works too.
"""
from dataclasses import dataclass
from typing import Any

import pygame

import shoplib
from events import ScriptReader, ScriptRunner
from textbox import HEART, HEART_RED, TextBox
import ui   # (19d fix 1: ui.GLIDE)
from ui import DISABLED, GREY, WHITE, YELLOW, fit_text, play_sound, wrap_text

CONFIRM = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER)
BACK = (pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT)
UP, DOWN = (pygame.K_UP, pygame.K_w), (pygame.K_DOWN, pygame.K_s)
LEFT_KEYS, RIGHT_KEYS = (pygame.K_LEFT, pygame.K_a), (pygame.K_RIGHT, pygame.K_d)
SCENE = pygame.Rect(0, 0, 1280, 432)
LEFT = pygame.Rect(16, 444, 836, 262)
RIGHT = pygame.Rect(856, 444, 408, 262)
INFO = pygame.Rect(866, 28, 396, 380)
ROWS = 5                        # list rows shown at once
ROW_H = 40
MENU = ("Buy", "Sell", "Talk", "Exit")
SELL_KINDS = (("items", "Items"), ("weapons", "Weapons"), ("armor", "Armor"))
GREEN = (120, 230, 120)
RED = (255, 110, 110)


@dataclass
class Offer:
    item_id: str
    name: str
    price: int | None = None           # None: not for sale here (or it won't buy it)
    left: int | None = None            # how many more (None: as many as you like)
    enabled: bool = True
    why: str = ""               # why it's greyed out


class ShopScreen:
    on_close: Any
    time: float
    money_shown: Any
    mode: str
    index: int
    top: int
    kind: Any
    count: int
    picked: Any
    right_text: str
    right_color: Any
    waiting: bool
    runner: Any
    leaving: bool
    closed_shown: bool
    offers: list
    bags: dict
    topics: list

    def __init__(self, font, small, panel, audio=None, screen_size=(1280, 720)):
        self.font, self.small = font, small
        self.audio = audio
        self.box = TextBox(font, panel, screen_size)
        self.box.bottom_rect = self.box.top_rect = self.box.rect = LEFT.copy()
        self.box.background = panel.build(LEFT.size)
        self.left_back = self.box.background
        self.right_back = panel.build(RIGHT.size)
        self.info_back = panel.build(INFO.size)
        self.active = False
        self.view: Any = None

    # --- Opening and closing ---

    def open(self, view, on_close=None):
        self.view = view
        self.on_close = on_close
        self.active = True
        self.time = 0.0
        self.money_shown = None     # (19d fix 1) the money as shown: it counts to what you have
        self.mode = "menu"
        self.index = 0              # the cursor in the current list
        self.top = 0                # the first list row shown
        self.kind = None            # selling: "items", "weapons" or "armor"
        self.count = 1
        self.picked = None          # the Offer being bought or sold
        self.right_text = ""
        self.right_color = WHITE
        self.waiting = False
        self.runner = None
        self.leaving = False
        self.closed_shown = False
        self.say_text(view.line("greeting"))

    def close(self):
        """Leave at once (the game is going elsewhere)."""
        self.active = False
        self.box.close()
        self.runner = None

    def _leave(self):
        self.active = False
        self.box.close()
        if self.on_close:
            self.on_close()

    def say_text(self, text, done=None):
        voice = self.view.voice
        self.box.say(text or " ", voice=voice, on_done=done)

    # --- Lists ---

    def _rows(self):
        """[(label, right text, enabled)] of the list on the left, Exit last."""
        view = self.view
        mode = {"buy_count": "buy", "sell_count": "sell"}.get(self.mode, self.mode)
        if mode == "buy":
            rows = [(o.name, "SOLD OUT" if o.left == 0 else self._money(o.price) if o.price else "--", o.enabled)
                    for o in self.offers]
        elif mode == "sell_kind":
            rows = [(f"Sell {label}", "", bool(self.bags[kind])) for kind, label in SELL_KINDS]
        elif mode == "sell":
            rows = [(o.name + (f" x{view.have(o.item_id)}" if view.have(o.item_id) > 1 else ""),
                     self._money(o.price) if o.price else "--", o.enabled) for o in self.offers]
        elif mode == "talk":
            rows = [(name, "", True) for name, _first, _scripts in self.topics]
        else:
            return []
        return rows + [("Exit", "", True)]

    def _count_money(self, dt):
        """(19d fix 1) Buying or selling: the money shown counts down or up to what you have
        (in about half a second)."""
        have = self.view.money()
        if self.money_shown is None or not ui.ANIMATIONS:
            self.money_shown = float(have)
            return
        gap = have - self.money_shown
        if gap:
            step = max(abs(gap) * 6.0, 40.0) * dt
            self.money_shown = float(have) if abs(gap) <= step else self.money_shown + (step if gap > 0 else -step)

    def _money(self, amount):
        name = self.view.money_name
        return f"{amount}{name}" if len(name) <= 2 else f"{amount} {name}"

    def enter_mode(self, mode: Any, text=None):
        self.mode, self.index, self.top = mode, 0, 0
        view = self.view
        if mode == "menu":
            self.right_text = ""
            if text is not None:
                self.say_text(text)
        elif mode == "buy":
            self.offers = view.offers()
            self.right_text, self.right_color = text or view.line("buy"), WHITE
        elif mode == "sell_kind":
            self.bags = {kind: view.bag(kind) for kind, _label in SELL_KINDS}
            self.right_text, self.right_color = text or view.line("sell"), WHITE
            self.index = next((i for i, (kind, _l) in enumerate(SELL_KINDS) if self.bags[kind]), len(SELL_KINDS))
        elif mode == "sell":
            self.offers = view.bag(self.kind)
            self.right_text, self.right_color = text or view.line("sell"), WHITE
        elif mode == "talk":
            self.topics = view.topics()
            self.right_text, self.right_color = view.line("talk"), WHITE
        if mode != "menu":
            self.box.close()

    def _pick_menu(self, index):
        view = self.view
        choice = MENU[index]
        if choice == "Exit":
            self.leaving = True
            self.mode = "bye"
            self.say_text(view.line("bye"), done=lambda _c: self._leave())
            return
        if choice in ("Buy", "Sell") and view.money_off:
            self.say_text("* (Money isn't used on this server, so nothing can be bought or sold here.)")
            return
        if choice == "Buy":
            self.enter_mode("buy")
        elif choice == "Sell":
            if not view.sells_back:
                self.say_text(view.line("refuse"))
                return
            self.enter_mode("sell_kind")
        elif choice == "Talk":
            if not view.can_talk or not view.topics():
                self.say_text("* (There's nothing to talk about.)")
                return
            self.enter_mode("talk")

    def _pick_row(self, index):
        rows = self._rows()
        if index >= len(rows) - 1:   # Exit
            if self.mode == "sell":
                self.enter_mode("sell_kind")
            else:
                self.enter_mode("menu", self.view.line("menu"))
            return
        view = self.view
        if self.mode == "buy":
            offer = self.offers[index]
            if offer.left == 0:
                self.tell_text(view.line("sold_out"))
            elif not offer.enabled or not offer.price:
                self.tell_text(offer.why or "* (It isn't for sale.)", GREY)
            else:
                self.picked, self.count = offer, 1
                self.mode = "buy_count"
        elif self.mode == "sell_kind":
            kind = SELL_KINDS[index][0]
            if not self.bags[kind]:
                self.tell_text(f"* (You have no {SELL_KINDS[index][1].lower()} to sell.)", GREY)
                return
            self.kind = kind
            self.enter_mode("sell")
        elif self.mode == "sell":
            offer = self.offers[index]
            if offer.price is None or not offer.enabled:
                self.tell_text(offer.why or view.line("refuse"))
            else:
                self.picked, self.count = offer, 1
                self.mode = "sell_count"
        elif self.mode == "talk":
            self._talk(self.topics[index])

    def _most(self) -> Any:
        """How many of the picked thing can be bought or sold at once."""
        view, offer = self.view, self.picked
        if self.mode == "buy_count":
            most = view.money() // max(1, offer.price)
            if offer.left is not None:
                most = min(most, offer.left)
            return max(1, min(most, 99))
        most = view.have(offer.item_id)
        if offer.left is not None:
            most = min(most, offer.left)
        return max(1, min(most, 99))

    def _confirm_count(self):
        view, offer, count = self.view, self.picked, self.count
        total = offer.price * count
        back = "buy" if self.mode == "buy_count" else "sell"
        if self.mode == "buy_count" and view.money() < total:
            self.mode = back
            self.tell_text(view.line("poor"), RED)
            return
        self.waiting = True

        def done(result):
            self.waiting = False
            if not self.active:
                return
            index, top = self.index, self.top
            self.enter_mode(back)
            self.index, self.top = min(index, len(self._rows()) - 1), top
            if result in shoplib.LINES:
                good = result in ("thanks", "sold")
                self.tell_text(view.line(result), GREEN if good else RED if result in ("poor", "sold_out") else WHITE)
                if good:
                    play_sound("click")
            elif result:
                self.tell_text(result, RED)
        if self.mode == "buy_count":
            view.buy(offer.item_id, count, offer.price, done)
        else:
            view.sell(offer.item_id, count, offer.price, done)
        if self.waiting:
            self.right_text, self.right_color = "* ...", GREY

    def tell_text(self, text, color=WHITE):
        self.right_text, self.right_color = text, color

    # --- Talking ---

    def _talk(self, topic):
        name, first, scripts = topic
        problems = []
        reader = ScriptReader(problems)
        book = {script: reader.steps(raw, f"talk {name}")[0] for script, raw in scripts.items()}
        context = _TalkContext(self, book)
        self.mode = "talking"
        self.runner = ScriptRunner(context, book.get(first, []), on_end=self._talk_done)
        self.runner.start()

    def _talk_done(self):
        self.runner = None
        if self.active:
            self.enter_mode("talk")

    # --- Every frame, input ---

    def update(self, dt, _keys=None):
        if not self.active:
            return
        self.time += dt
        self.box.update(dt)
        self._count_money(dt)
        if self.runner is not None:
            self.runner.update(dt)
        view = self.view
        if getattr(view, "closed", None) and not self.closed_shown and not self.leaving:
            self.closed_shown = True
            self.runner = None
            self.waiting = False
            self.mode = "bye"
            self.leaving = True
            self.say_text(view.closed, done=lambda _c: self._leave())
        refreshed = getattr(view, "refreshed", False)
        if refreshed and self.mode in ("buy", "sell", "buy_count", "sell_count"):   # (a player changed prices)
            view.refreshed = False
            back = "buy" if self.mode in ("buy", "buy_count") else "sell"
            index, top = self.index, self.top
            self.enter_mode(back, "* (The prices just changed. Have another look.)")
            self.index, self.top = min(index, len(self._rows()) - 1), top

    def handle_event(self, evt):
        """Returns True if the shop used the event."""
        if not self.active:
            return False
        if self.mode in ("talking", "bye"):
            return self.box.handle_event(evt)
        if self.waiting:
            return evt.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN)
        if evt.type == pygame.KEYDOWN:
            return self._key(evt.key)
        if evt.type == pygame.MOUSEMOTION:
            hit: Any = self._hit(evt.pos)
            if hit is not None and hit != self.index:
                self.index = hit
                play_sound("hover")
            return hit is not None
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            hit = self._hit(evt.pos)
            if hit is not None:
                self.index = hit
                return self._key(pygame.K_z)
            if self.mode in ("buy_count", "sell_count"):
                return self._key(pygame.K_z)
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 3:
            return self._key(pygame.K_x)
        if evt.type == pygame.MOUSEWHEEL and self.mode in ("buy", "sell", "talk"):
            self._move(-evt.y)
            return True
        return False

    def _key(self, key):
        if self.mode == "menu":
            if key in UP:
                self.index = (self.index - 1) % len(MENU)
            elif key in DOWN:
                self.index = (self.index + 1) % len(MENU)
            elif key in CONFIRM:
                self._pick_menu(self.index)
                play_sound("click")
                return True
            elif key in BACK:
                if self.box.active and self.box.typing:   # (X shows the words at once, as in a text box)
                    self.box.finish_page()
                else:
                    self.index = len(MENU) - 1
                return True
            else:
                return False
            play_sound("hover")
            return True
        if self.mode in ("buy_count", "sell_count"):
            most = self._most()
            if key in LEFT_KEYS:
                self.count = most if self.count <= 1 else self.count - 1
            elif key in RIGHT_KEYS:
                self.count = 1 if self.count >= most else self.count + 1
            elif key in UP:
                self.count = min(most, self.count + 10)
            elif key in DOWN:
                self.count = max(1, self.count - 10)
            elif key in CONFIRM:
                self._confirm_count()
                play_sound("click")
                return True
            elif key in BACK:
                self.mode = "buy" if self.mode == "buy_count" else "sell"
                return True
            else:
                return False
            play_sound("hover")
            return True
        if self.mode in ("buy", "sell_kind", "sell", "talk"):
            if key in UP:
                self._move(-1)
            elif key in DOWN:
                self._move(1)
            elif key in CONFIRM:
                self._pick_row(self.index)
                play_sound("click")
                return True
            elif key in BACK:
                if self.mode == "sell":
                    self.enter_mode("sell_kind")
                else:
                    self.enter_mode("menu", self.view.line("menu"))
                return True
            else:
                return False
            play_sound("hover")
            return True
        return False

    def _move(self, step):
        rows = len(self._rows())
        if not rows:
            return
        self.index = (self.index + step) % rows
        if self.index < self.top:
            self.top = self.index
        elif self.index >= self.top + ROWS:
            self.top = self.index - ROWS + 1

    def _hit(self, pos):
        """The list row (or menu choice) under the mouse, or None."""
        x, y = pos
        if self.mode == "menu" and RIGHT.collidepoint(pos):
            index = (y - RIGHT.y - 26) // 44
            return index if 0 <= index < len(MENU) else None
        if self.mode in ("buy", "sell_kind", "sell", "talk") and LEFT.collidepoint(pos):
            row = (y - LEFT.y - 26) // ROW_H
            index = self.top + row
            return index if 0 <= row < ROWS and index < len(self._rows()) else None
        return None

    # --- Drawing ---

    def draw(self, surface):
        if not self.active:
            return
        view = self.view
        self._draw_scene(surface)
        surface.blit(self.right_back, RIGHT)
        if self.mode in ("menu", "talking", "bye") or self.box.active:
            surface.blit(self.left_back, LEFT)
            self.box.draw(surface)
        else:
            surface.blit(self.left_back, LEFT)
            self._draw_list(surface)
        if self.mode in ("menu", "bye"):
            self._draw_menu(surface)
        elif self.mode == "talking":
            self._draw_words(surface, view.line("talk"), WHITE)
        elif self.mode in ("buy_count", "sell_count"):
            self._draw_count(surface)
        else:
            self._draw_words(surface, self.right_text, self.right_color)
        shown = view.money() if self.money_shown is None else round(self.money_shown)
        money = self.small.render("Money off" if view.money_off else self._money(shown), True,
                                  WHITE if shown == view.money() or view.money_off else YELLOW)
        surface.blit(money, (RIGHT.right - 30 - money.get_width(), RIGHT.bottom - 30 - money.get_height()))
        if self.mode in ("buy", "sell", "buy_count", "sell_count"):
            self._draw_info(surface)

    def _draw_scene(self, surface):
        view = self.view
        if view.background is not None:
            surface.blit(view.background, SCENE)
        else:
            surface.fill((12, 8, 24), SCENE)
            for x in range(0, SCENE.width, 64):
                surface.fill((24, 16, 44), (x, SCENE.bottom - 120, 32, 120))
        sheet = view.sheet
        if sheet is not None:
            frame = sheet.frame("idle", "down", self.time)
            w, h = frame.image.get_size()
            scale = max(1, min(8, int(300 / max(1, h))))
            image = pygame.transform.scale(frame.image, (w * scale, h * scale))
            ox, oy = frame.origin
            surface.blit(image, (520 - ox * scale, 412 - oy * scale))

    def _draw_menu(self, surface):
        view = self.view
        for i, choice in enumerate(MENU):
            enabled = not (choice in ("Buy", "Sell") and view.money_off) and \
                not (choice == "Talk" and not (view.can_talk and view.topics()))
            if choice == "Sell" and not view.sells_back:
                enabled = False
            selected = i == self.index and self.mode == "menu"
            color = YELLOW if selected else WHITE if enabled else DISABLED
            y = RIGHT.y + 26 + i * 44
            surface.blit(self.font.render(choice, True, color), (RIGHT.x + 70, y))
            if selected:   # (19d fix 1: it glides)
                _heart(surface, *ui.GLIDE.at((id(self), "menu"), RIGHT.x + 34, y + 8))

    def _draw_words(self, surface, text, color):
        y = RIGHT.y + 24
        for paragraph in (text or "").split("\n"):
            for line in wrap_text(self.small, paragraph, RIGHT.width - 50):
                if y > RIGHT.bottom - 80:
                    return
                surface.blit(self.small.render(line, True, color), (RIGHT.x + 26, y))
                y += 30

    def _draw_list(self, surface):
        rows = self._rows()
        for row in range(ROWS):
            index = self.top + row
            if index >= len(rows):
                break
            label, right, enabled = rows[index]
            selected = index == self.index
            color = YELLOW if selected else WHITE if enabled else DISABLED
            y = LEFT.y + 26 + row * ROW_H
            image: Any = self.font.render(right, True, color) if right else None
            room = LEFT.width - 110 - (image.get_width() + 16 if image is not None else 0)
            surface.blit(self.font.render(fit_text(self.font, label, min(520, room)), True, color), (LEFT.x + 70, y))
            if image is not None:
                surface.blit(image, (LEFT.right - 40 - image.get_width(), y))
            if selected:
                _heart(surface, *ui.GLIDE.at((id(self), "list", self.mode), LEFT.x + 34, y + 8))
        if self.top > 0:
            _arrow(surface, LEFT.centerx, LEFT.y + 14, up=True)
        if self.top + ROWS < len(rows):
            _arrow(surface, LEFT.centerx, LEFT.bottom - 14, up=False)

    def _draw_count(self, surface):
        offer, view = self.picked, self.view
        verb = "Buy" if self.mode == "buy_count" else "Sell"
        surface.blit(self.small.render(fit_text(self.small, f"{verb} {offer.name}", RIGHT.width - 50), True, WHITE),
                     (RIGHT.x + 26, RIGHT.y + 24))
        count = self.font.render(f"<  {self.count}  >", True, YELLOW)
        surface.blit(count, (RIGHT.centerx - count.get_width() // 2, RIGHT.y + 70))
        total = offer.price * self.count
        words = f"for {self._money(total)}" if self.mode == "buy_count" else f"for {self._money(total)}"
        color = RED if self.mode == "buy_count" and total > view.money() else WHITE
        image = self.small.render(words, True, color)
        surface.blit(image, (RIGHT.centerx - image.get_width() // 2, RIGHT.y + 118))
        hint = self.small.render("Z: yes   X: back", True, GREY)
        surface.blit(hint, (RIGHT.centerx - hint.get_width() // 2, RIGHT.y + 156))

    def _draw_info(self, surface):
        """About the item under the cursor: what it is, what it does, how many you have."""
        if self.mode in ("buy_count", "sell_count"):
            offer = self.picked
        else:
            rows = self.offers
            if self.index >= len(rows):
                return
            offer = rows[self.index]
        view = self.view
        item = view.item(offer.item_id)
        surface.blit(self.info_back, INFO)
        x, y = INFO.x + 24, INFO.y + 20
        surface.blit(self.font.render(fit_text(self.font, item.name, INFO.width - 48), True, YELLOW), (x, y))
        y += 44
        lines: list = []
        if item.type == "consumable" and item.heal:
            lines.append((f"Heals {item.heal} HP", GREEN))
        if item.equippable:
            slot = item.type
            worn = view.worn(slot)
            old: Any = view.item(worn) if worn else None
            for stat in ("at", "df"):
                now = view.stat(stat)
                after = now - (getattr(old, stat) if old else 0) + getattr(item, stat)
                if after != now or getattr(item, stat):
                    color = GREEN if after > now else RED if after < now else WHITE
                    lines.append((f"{stat.upper()}  {now} -> {after}", color))
            lines.append((f"Wearing: {old.name}" if old else f"No {slot} worn", GREY))
        if item.type == "key":
            lines.append(("A key item", GREY))
        for text, color in lines:
            surface.blit(self.small.render(fit_text(self.small, text, INFO.width - 48), True, color), (x, y))
            y += 30
        y += 6
        from textmarkup import parse
        description = "".join(g.char for g in parse(item.description or "")[0])
        for paragraph in description.split("\n"):
            for line in wrap_text(self.small, paragraph, INFO.width - 48):
                if y > INFO.bottom - 70:
                    break
                surface.blit(self.small.render(line, True, WHITE), (x, y))
                y += 28
        have = view.have(offer.item_id)
        left = "" if offer.left is None else f"   Left: {offer.left}"
        surface.blit(self.small.render(fit_text(self.small, f"You have {have}{left}", INFO.width - 48), True, GREY), (x, INFO.bottom - 44))


class _TalkContext:
    """What a topic's script can do while the shop is open (events.ScriptRunner): words in
    the shop's box, and flags, items, money and healing in your game."""

    def __init__(self, screen, book):
        self.screen = screen
        self.book = book
        self.state = screen.view.state

    def say(self, page, labels, done):
        face = None
        view = self.screen.view
        voice = view.voice if page.voice else None
        self.screen.box.say(self.state.fill(page.text), face=face, voice=voice, choices=labels, on_done=done)

    def script(self, name):
        return self.book.get(name)

    @staticmethod
    def report(message):
        print(f"[shop] {message}")

    def save(self):
        pass

    def sound(self, name):
        pass

    def music(self, name):
        pass

    def turn(self, *args):
        pass

    @staticmethod
    def animate(*_args):
        return 0

    def place(self, *args):
        pass

    @staticmethod
    def warp(_room, _spawn, done):
        done()

    @staticmethod
    def battle(_args, done):
        done(None)


# --- One of a world's shops (or a server's), run in your own game ---

class WorldShopView:
    """A world or server shop as a character sees it. Buying and selling happen at once in
    `state`, as chests do (online, the server's rules clean saves the usual way)."""

    can_talk = True
    closed = None
    refreshed = False

    def __init__(self, shop_id, shop, world, state, audio=None, money_off=False, server=False, now=None):
        self.shop_id, self.shop, self.world, self.state = shop_id, shop, world, state
        self.prefix = "sshop" if server else "shop"
        self.flag_id = shoplib.unique_flag(shop_id)
        self.items = world.items()
        self.money_name = world.stat_rules().money_name
        self.money_off = money_off
        self.name = shop["name"]
        self.sheet = world.sheet(shop.get("look") or "player")[0]
        self.background = _background(world, shop.get("background"))
        self.now = now
        voice = shop.get("voice", "default")
        path = world.voice(voice) if voice else None
        self.voice = (lambda: audio.play_sfx(path)) if path and audio is not None else None
        self.sells_back = shop.get("buys", "everything") != "nothing"

    def line(self, key):
        return shoplib.line(self.shop, key)

    def money(self):
        return self.state.stat("money")

    def item(self, item_id):
        return self.items.get(item_id)

    def have(self, item_id):
        return self.state.count(item_id)

    def worn(self, slot):
        return self.state.equipped.get(slot)

    def stat(self, name):
        return self.state.stat(name)

    def _allowed(self, item_id):
        limits = self.state.limits
        return limits is None or limits.item_allowed(item_id)

    def offers(self):
        out = []
        for line_ in self.shop.get("sells", []):
            item = self.items.get(line_["item"])
            price = shoplib.sell_price(line_, self.items)
            left = shoplib.stock_left(self.flag_id, self.shop, line_, self.state, self.now, self.prefix)
            offer = Offer(line_["item"], item.name, price or None, left)
            if not self._allowed(line_["item"]):
                offer.enabled, offer.why = False, f"* ({item.name} isn't allowed on this server.)"
            elif not price:
                offer.enabled, offer.why = False, "* (It has no price, so it isn't for sale.)"
            out.append(offer)
        return out

    def bag(self, kind):
        kinds = {"items": ("item", "consumable"), "weapons": ("weapon",), "armor": ("armor",)}[kind]
        out: list = []
        for item_id, count in self.state.items.items():
            item = self.items.get(item_id)
            if count <= 0 or item.type not in kinds:
                continue
            price = shoplib.buy_price(self.shop, item_id, self.items)
            out.append(Offer(item_id, item.name, price, None, price is not None,
                             "" if price is not None else self.line("refuse")))
        return out

    def topics(self):
        from gamestate import compile_condition, ConditionError
        out = []
        for n, topic in enumerate(self.shop.get("talk", [])):
            if topic.get("if"):
                try:
                    if not self.state.check(compile_condition(topic["if"])):
                        continue
                except ConditionError:
                    continue
            scripts, first = shoplib.talk_scripts(self.flag_id, n, topic)
            out.append((topic["name"], first, scripts))
        return out

    def _fits(self, item_id, count):
        from gamestate import MAX_ITEM_COUNT, MAX_ITEMS
        if item_id not in self.state.items and len(self.state.items) >= MAX_ITEMS:
            return False
        return self.state.count(item_id) + count <= MAX_ITEM_COUNT

    def buy(self, item_id, count, _price, done):
        line_ = next((line for line in self.shop.get("sells", []) if line["item"] == item_id), None)
        if line_ is None or not self._allowed(item_id):
            done("* (That isn't for sale.)")
            return
        price = shoplib.sell_price(line_, self.items)
        left = shoplib.stock_left(self.flag_id, self.shop, line_, self.state, self.now, self.prefix)
        if left is not None and count > left:
            done("sold_out")
            return
        if self.money() < price * count:
            done("poor")
            return
        if not self._fits(item_id, count):
            done("* (You can't carry any more of those.)")
            return
        self.state.change("money", add=-price * count)
        self.state.give(item_id, count)
        shoplib.note_bought(self.flag_id, self.shop, line_, self.state, count, self.now, self.prefix)
        done("thanks")

    def sell(self, item_id, count, _price, done):
        price = shoplib.buy_price(self.shop, item_id, self.items)
        if price is None:
            done("refuse")
            return
        if not self.state.take(item_id, count):
            done("* (You don't have that many.)")
            return
        self.state.change("money", add=price * count)
        done("sold")


def _background(world, name):
    if not name:
        return None
    try:
        image = pygame.image.load(str(world.root / "backgrounds" / f"{name}.png"))
        return pygame.transform.scale(image, SCENE.size)
    except (pygame.error, OSError, FileNotFoundError):
        return None


def _heart(surface, x, y, size=3):
    for row, pattern in enumerate(HEART):
        for col, cell in enumerate(pattern):
            if cell == "X":
                surface.fill(HEART_RED, (x + col * size, y + row * size, size, size))


def _arrow(surface, x, y, up=True):
    points = [(x - 8, y + 4), (x + 8, y + 4), (x, y - 4)] if up else [(x - 8, y - 4), (x + 8, y - 4), (x, y + 4)]
    pygame.draw.polygon(surface, WHITE, points)
