"""Player shops in your game (step 16d): the /shop setup screen, a shop seen as a customer,
and your side of each sale. The server's side is playershops.py.

    keeping = Keeping()                         your sales in progress, your shop's sales
    keeping.hold(state, sale, give) -> (ok, why) / finish(state, sale, get) / cancel(state, sale)
    view = PlayerShopView(send, seller, setup, left, world, state, sheet, ...)   for shopscreen.py
    setup = ShopSetup(font, small); setup.open(model, items, world, on_open, on_close, ...)

While a sale is held (your item or money taken out, waiting for the other game), the game
doesn't save, so a crash can't keep both halves: holding() says so. If the connection goes,
whatever was held goes back (give_back).

Your last shop is remembered for each server in UserData/shops.json, so /shop opens it ready
(a shop always starts closed).
"""
import copy
import json
from typing import Any

import pygame

import shoplib
from editorkit import OK, RED, History
from formeditor import FormEditor
from gamestate import MAX_ITEM_COUNT, MAX_ITEMS
from paths import FONTS_DIR, USER_DIR
from shopscreen import Offer
from ui import GREY, WHITE, YELLOW

SETUPS = USER_DIR / "shops.json"
MAX_SALES_SHOWN = 30


# --- Your side of a sale ---

class Keeping:
    def __init__(self):
        self.held = {}          # sale id -> ("item", item id, count) or ("money", amount);
        # (16e) ("trade", id) -> ("bundle", [[item, count], ...], money)
        self.open = False       # your shop is open (the server said so)
        self.setup = None       # what it sells and buys, as the server has it
        self.customer = None    # who's in it right now
        self.sales = []         # this session's sales, as words
        self.earned = 0         # money in (minus money out) this session

    @property
    def holding(self):
        return bool(self.held)

    def hold(self, state, sale, give):
        """Take out what this game gives for a sale. (ok, why)."""
        if not isinstance(give, dict):
            return False, "?"
        if "money" in give:
            amount = give["money"]
            if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
                return False, "?"
            if state.stat("money") < amount:
                return False, "money"
            state.change("money", add=-amount)
            self.held[sale] = ("money", amount)
            return True, ""
        item, count = give.get("item"), give.get("count")
        if not isinstance(item, str) or not isinstance(count, int) or isinstance(count, bool) or count <= 0:
            return False, "?"
        if not state.take(item, count):
            return False, "item"
        self.held[sale] = ("item", item, count)
        return True, ""

    def hold_bundle(self, state, key, give, get):
        """(16e) A trade: take out everything this game gives, if it has it all and can carry
        what it gets once that's gone. (ok, why): why is "item", "money", "full" or "?"."""
        give, get = _bundle(give), _bundle(get)
        if give is None or get is None:
            return False, "?"
        for item, count in give[0]:
            if state.count(item) < count:
                return False, "item"
        if state.stat("money") < give[1]:
            return False, "money"
        after: dict = dict(state.items)
        for item, count in give[0]:
            after[item] = after[item] - count
        kinds = sum(1 for count in after.values() if count > 0)
        for item, count in get[0]:
            if after.get(item, 0) <= 0:
                kinds += 1
            if after.get(item, 0) + count > MAX_ITEM_COUNT or kinds > MAX_ITEMS:
                return False, "full"
            if state.limits is not None and not state.limits.item_allowed(item):
                return False, "full"
        for item, count in give[0]:
            state.take(item, count)
        if give[1]:
            state.change("money", add=-give[1])
        self.held[key] = ("bundle", give[0], give[1])
        return True, ""

    def finish(self, state, sale, get):
        """The sale went through: this game gets its half. True if it was ours."""
        held = self.held.pop(sale, None)
        if held is None:
            return False
        if held[0] == "bundle":   # (16e: a trade)
            bundle: Any = _bundle(get) or ([], 0)
            for item, count in bundle[0]:
                state.give(item, count)
            if bundle[1]:
                state.change("money", add=bundle[1])
            return True
        if isinstance(get, dict) and isinstance(get.get("money"), int) and not isinstance(get["money"], bool):
            state.change("money", add=max(0, get["money"]))
        elif isinstance(get, dict) and isinstance(get.get("item"), str) and isinstance(get.get("count"), int):
            state.give(get["item"], max(1, min(MAX_ITEM_COUNT, get["count"])))
        return True

    def cancel(self, state, sale):
        """It didn't go through: what was held goes back."""
        held = self.held.pop(sale, None)
        if held is None:
            return
        if held[0] == "money":
            state.change("money", add=held[1])
        elif held[0] == "bundle":   # (16e: a trade)
            for item, count in held[1]:
                state.give(item, count)
            if held[2]:
                state.change("money", add=held[2])
        else:
            state.give(held[1], held[2])

    def give_back(self, state):
        for sale in list(self.held):
            self.cancel(state, sale)


def _bundle(raw):
    """(16e) {"items": [[item, count], ...], "money": n} as ([(item, count)], money), or None."""
    if not isinstance(raw, dict) or not isinstance(raw.get("items", []), list):
        return None
    items = {}
    for entry in raw.get("items", []):
        if not (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str)
                and isinstance(entry[1], int) and not isinstance(entry[1], bool) and 0 < entry[1] <= MAX_ITEM_COUNT):
            return None
        items[entry[0]] = items.get(entry[0], 0) + entry[1]
    money = raw.get("money", 0)
    if not isinstance(money, int) or isinstance(money, bool) or money < 0:
        return None
    return list(items.items()), money


# --- A player's shop, as a customer sees it ---

class PlayerShopView:
    """For shopscreen.ShopScreen. Every sale goes through the server; the screen waits for it."""

    can_talk = False
    setup: dict
    left: dict
    sells_back: bool

    def __init__(self, send, seller_id, seller_name, setup, left, world, state, sheet, voice=None):
        self.send, self.seller_id, self.seller_name = send, seller_id, seller_name
        self.world, self.state = world, state
        self.items = world.items()
        self.money_name = world.stat_rules().money_name
        self.money_off = False
        self.name = f"{seller_name}'s shop"
        self.sheet = sheet
        self.background = None
        self.voice = voice
        self.closed = None          # why the shop closed under you
        self.refreshed = False      # the prices changed
        self.pending = {}           # ref -> done(result)
        self.next_ref = 1
        self.set_setup(setup, left)

    def set_setup(self, setup, left=None):
        self.setup = shoplib.check_setup(setup)[0]
        self.left = left if isinstance(left, dict) else {"sells": {}, "buys": {}}
        self.sells_back = bool(self.setup["buys"])

    def update_setup(self, setup, left=None):
        self.set_setup(setup, left)
        self.refreshed = True

    def line(self, key: Any):
        if key == "greeting" and self.setup.get("greeting"):
            return self.setup["greeting"] if self.setup["greeting"].startswith("*") else "* " + self.setup["greeting"]
        if key == "greeting":
            return f"* Welcome to {self.seller_name}'s shop!"
        if key == "refuse":
            return f"* ({self.seller_name} doesn't buy that.)"
        return shoplib.LINES[key][1]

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

    @staticmethod
    def topics():
        return []

    def _allowed(self, item_id):
        limits = self.state.limits
        return limits is None or limits.item_allowed(item_id)

    def _left(self, side, item_id):
        value = (self.left.get(side) or {}).get(item_id)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def offers(self):
        out = []
        for line in self.setup["sells"]:
            item = self.items.get(line["item"])
            offer = Offer(line["item"], item.name, line["price"], self._left("sells", line["item"]))
            if not self._allowed(line["item"]):
                offer.enabled, offer.why = False, f"* ({item.name} isn't allowed on this server.)"
            out.append(offer)
        return out

    def bag(self, kind):
        kinds = {"items": ("item", "consumable"), "weapons": ("weapon",), "armor": ("armor",)}[kind]
        prices = {line["item"]: line["price"] for line in self.setup["buys"]}
        out: list = []
        for item_id, count in self.state.items.items():
            item = self.items.get(item_id)
            if count <= 0 or item.type not in kinds:
                continue
            price = prices.get(item_id)
            out.append(Offer(item_id, item.name, price, self._left("buys", item_id), price is not None,
                             "" if price is not None else self.line("refuse")))
        return out

    def buy(self, item_id, count, price, done):
        if item_id not in self.state.items and len(self.state.items) >= MAX_ITEMS or \
                self.state.count(item_id) + count > MAX_ITEM_COUNT:
            done("* (You can't carry any more of those.)")
            return
        self._ask("buy", item_id, count, price, done)

    def sell(self, item_id, count, price, done):
        self._ask("sell", item_id, count, price, done)

    def _ask(self, action, item_id, count, price, done):
        ref = self.next_ref
        self.next_ref += 1
        self.pending[ref] = done
        self.send(action, item=item_id, count=count, price=price, ref=ref)

    def result(self, ref, result, left=None):
        """The server's word on a sale."""
        if isinstance(left, dict):
            self.left = left
        done = self.pending.pop(ref, None)
        if done is None:
            return
        if result == "changed":
            done("* (The price just changed. Have another look.)")
            self.refreshed = True
        else:
            done(result if isinstance(result, str) else "* (Something went wrong.)")

    def gone(self, why):
        for done in list(self.pending.values()):
            done("")
        self.pending = {}
        self.closed = why or f"* ({self.seller_name}'s shop closed.)"
        if not self.closed.startswith("*"):
            self.closed = f"* ({self.closed})"


# --- /shop: setting up your own shop ---

def load_setup(key):
    """Your last shop on a server (key), or an empty one."""
    try:
        data = json.loads(SETUPS.read_text(encoding="utf-8"))
        setup = data.get(key) if isinstance(data, dict) else None
    except (OSError, ValueError):
        setup = None
    return shoplib.check_setup(setup)[0]


def keep_setup(key, setup):
    try:
        data = json.loads(SETUPS.read_text(encoding="utf-8")) if SETUPS.is_file() else {}
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[key] = shoplib.check_setup(setup)[0]
    if len(data) > 50:   # (only the latest servers' shops are kept)
        for old in list(data)[:-50]:
            del data[old]
    try:
        SETUPS.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETUPS.with_name(SETUPS.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=4), encoding="utf-8")
        tmp.replace(SETUPS)
    except OSError as err:
        print(f"[shops] couldn't remember your shop: {err}")


class ShopSetup(FormEditor):
    """The /shop screen, over the world: what you sell (from your bag) and buy, for how much,
    your greeting, Open / Close, and this session's sales."""

    PANEL = pygame.Rect(306, 120, 668, 540)
    TABS = ("Sell", "Buy", "Shop")
    TAB_HELP = {"Sell": "What you sell, from your bag, for how much each.",
                "Buy": "What you'll buy from others, for how much each (paid from your money).",
                "Shop": "Your greeting, opening and closing, and what you've sold."}
    NUMBERS = {
        "price": ("Price", 1, shoplib.MAX_PRICE, 1, True, None, "What one costs."),
        "most": ("At most", 1, 9999, 1, True, "all", "The most you'll sell (or buy) of it while the shop is open "
                                                     "(all: no limit)."),
    }
    NUMBER_START = {"price": 10, "most": 1}
    LABEL_W = 150
    ROW = 36
    TEXT_LIMIT = shoplib.MAX_GREETING
    NOUN = "shop"
    flash_area = pygame.Rect(306, 80, 668, 40)
    world: Any
    state: Any
    keeping: Any
    items: Any
    money_name: str
    on_open: Any
    on_close: Any
    allowed: bool
    why: Any
    history: Any
    scroll: dict
    waiting: bool

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}
        self.visible = False

    def _files(self) -> Any:
        return SimpleFiles

    @property
    def dirty(self):
        return False

    def open(self, model, world, state, keeping, on_open, on_close, allowed=True, why=None):
        self.model = shoplib.check_setup(model)[0]
        self.world, self.state, self.keeping = world, state, keeping
        self.items = world.items()
        self.money_name = world.stat_rules().money_name
        self.on_open, self.on_close = on_open, on_close
        self.allowed, self.why = allowed, why
        self.history = History(self.model)
        self.tab = 0
        self.scroll = {t: 0 for t in self.TABS}
        self.typing = None
        self.shown = None
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.waiting = False
        self.visible = True

    def close(self):
        self._stop_typing(commit=False)
        self.visible = False

    def leave(self):
        self._stop_typing()
        self.close()

    def answer(self, opened, why=None):
        """The server's word on Open (or Update)."""
        self.waiting = False
        if opened:
            self.close()
        else:
            self._flash(why or "The server said no.", RED)

    def _apply(self):
        self._stop_typing()
        problems = self._problems()
        if problems:
            self._flash(problems[0], RED)
            return
        self.waiting = True
        self.on_open(copy.deepcopy(self.model))

    def _problems(self):
        if not self.allowed:
            return [self.why or "You can't open a shop here."]
        if not (self.model["sells"] or self.model["buys"]):
            return ["Add something to sell or buy first."]
        for line in self.model["sells"]:
            if self.state.count(line["item"]) <= 0:
                return [f"You don't have any {self.items.get(line['item']).name} to sell."]
        return []

    # --- Input ---

    def update(self, dt, _keys=None):
        if self.visible:
            self._hover(dt)

    def handle_event(self, evt):
        """Returns True: the screen takes every key and click while it's open."""
        if not self.visible:
            return False
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return True
        if evt.type == pygame.KEYDOWN:
            if evt.key == pygame.K_ESCAPE:
                self.leave()
            return True
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            self._press(evt.pos, evt.button)
            return True
        if evt.type == pygame.MOUSEWHEEL and self.PANEL.collidepoint(pygame.mouse.get_pos()):
            tab = self.TABS[self.tab]
            self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)
            return True
        return evt.type in (pygame.KEYUP, pygame.TEXTINPUT, pygame.MOUSEBUTTONUP)

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        frame = pygame.Rect(self.PANEL.x - 16, self.PANEL.y - 70, self.PANEL.width + 32, self.PANEL.height + 86)
        pygame.draw.rect(surface, (0, 0, 0), frame)
        pygame.draw.rect(surface, WHITE, frame, width=3)
        keeping = self.keeping
        title = "Your shop" + (" (open)" if keeping.open else "")
        self._text(surface, title, (frame.x + 20, frame.y + 14), YELLOW, font=self.font)
        x = frame.right - 16
        buttons = [("Back", self.leave, True, "Back to the world (Escape). An open shop stays open.")]
        if keeping.open:
            buttons.insert(0, ("Close shop", self._close, not self.waiting, "Close your shop (a customer is told)."))
            buttons.insert(0, ("Update", self._apply, not self.waiting and self.allowed,
                               "Send these prices to your open shop (a customer sees them at once)."))
        else:
            buttons.insert(0, ("Open shop", self._apply, not self.waiting and self.allowed,
                               "Open it: others press Z on you to shop. You keep playing."))
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 18
            self._button(surface, (x - width, frame.y + 14, width, 34), text, action, tip, enabled=enabled)
            x -= width + 6
        self._draw_panel(surface)
        self._draw_flash(surface)
        self._draw_help(surface)

    def _close(self):
        self.waiting = True
        self.on_close()

    def _bag_items(self, current=None):
        out = []
        for item_id, count in self.state.items.items():
            item = self.items.get(item_id)
            if count > 0 and item.type != "key":
                out.append((item_id, f"{item.name} ({count})"))
        if current and current not in dict(out):
            out.append((current, f"{self.items.get(current).name} (0)"))
        return out

    def _world_items(self):
        limits = self.state.limits
        return [(i.id, i.name) for i in self.items.items.values()
                if i.type != "key" and (limits is None or limits.item_allowed(i.id))]

    def _lines(self, side, options_for, add_text, empty):
        rows = []
        lines = self.model[side]
        if lines:
            def head(surface, x, y):
                for label, at in (("Item", 0), ("Price", 316), ("At most", 438)):
                    self._text(surface, label, (x + at, y + 8), GREY, font=self.tiny)
            rows.append((26, head))
        for i in range(len(lines)):
            def draw(surface, x, y, n=i):
                its_options = options_for(lines[n].get("item"))
                self._choice(surface, pygame.Rect(x, y, 310, 30), (side, n, "item"), its_options, "Which item.")
                right = self._number(surface, x + 316, y, (side, n, "price"), "price", width=70)
                self._number(surface, right + 10, y, (side, n, "most"), "most", width=60)
                self._button(surface, (self.PANEL.right - 36, y, 30, 30), "x", lambda: self._remove((side,), n),
                             "Take it off the list.")
            rows.append((self.ROW, draw))
        options = options_for(None)
        unused = [i for i, _n in options if i not in {line.get("item") for line in lines}]
        rows.append(self._buttons_row([(add_text, lambda: self._add((side,), {"item": unused[0], "price": 10},
                                                                    shoplib.MAX_PLAYER_LINES),
                                        f"Up to {shoplib.MAX_PLAYER_LINES}.",
                                        bool(unused) and len(lines) < shoplib.MAX_PLAYER_LINES)]))
        if not options:
            rows.append(self._note(empty))
        return rows

    def _rows_sell(self):
        rows = [self._header("You sell", "from your bag")]
        rows += self._lines("sells", self._bag_items, "Add something to sell",
                            "You have nothing to sell (key items can't be sold).")
        rows.append(self._note("Your things stay in your bag until someone buys them: if you use one, it shows as "
                               "sold out."))
        return rows

    def _rows_buy(self):
        rows = [self._header("You buy", "paid from your money")]
        rows += self._lines("buys", lambda current: self._world_items(), "Add something to buy",
                            "This world has no items you could buy.")
        rows.append(self._note(f"You pay from your money ({self.state.stat('money')} {self.money_name} now): if you "
                               "can't cover it, the customer is told."))
        return rows

    def _rows_shop(self):
        rows = [self._header("Your shop"),
                self._text_row("Greeting", ("greeting",), "What your shop says when someone comes in.",
                               preview=None)]
        keeping = self.keeping
        if not self.allowed:
            rows.append(self._note(self.why or "You can't open a shop here.", RED))
        elif keeping.open:
            who = f" {keeping.customer} is in it now." if keeping.customer else ""
            rows.append(self._note("It's open: others press Z on you to shop. You keep playing; leaving the room "
                                   "closes it." + who, OK))
        else:
            rows.append(self._note("It's closed. Open shop opens it: others press Z on you to shop.", GREY))
        rows.append(self._header("Sold this time", f"{keeping.earned:+d} {self.money_name}" if keeping.sales else None))
        if not keeping.sales:
            rows.append(self._note("Nothing yet."))
        for text in keeping.sales[-MAX_SALES_SHOWN:][::-1]:
            rows.append(self._note(text, WHITE))
        return rows


class SimpleFiles:
    """(The setup isn't a file: nothing to clean or keep as a draft.)"""

    @staticmethod
    def clean(data):
        return data
