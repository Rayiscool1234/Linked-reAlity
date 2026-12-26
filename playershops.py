"""Players' own shops on a server (step 16d): /shop sets one up, others press Z on the
shopkeeper and shop in it. The server pairs a customer with a shopkeeper and runs every sale.

    shops = PlayerShops(server)
    shops.on_message(player, m)   # {"t": "shop", "do": ...} from a game
    shops.leaving(player, why)    # they changed rooms or left: their shop closes, their
                                  # customer (or shopkeeper) is told

Who may open one: the rules' "shops" part (serverrules.py): "off", "staff" or "everyone"
(the default). Money turned off by the rules means nothing is bought or sold. Items the
rules don't allow can't be in a shop.

A sale between two games. Bags live in each player's own game (the server only sees them
when they save), so every sale is:
    1. checked here (the line is there at that price, and not over its "at most"),
    2. "hold": both games take out what they give (the item, or the money) if they have it,
       and answer "held" (or say why not),
    3. "finish": both get what they're owed, and save straight away; or "cancel": what
       was held goes back. A sale that isn't held within SALE_WAIT seconds is cancelled.
It goes in the admin log. A modified game could still lie about its bag, as it can about
a chest (the rules clean saves either way).

Messages from games ({"t": "shop", "do": ...}):
    open {setup}         open (or change) your shop: {"greeting", "sells": [...], "buys": [...]}
                         (shoplib.check_setup)
    close                close it
    enter {seller}       go into someone's shop (Z on them)
    leave                leave the shop you're in
    buy {item, count, price} / sell {item, count, price}     (the customer)
    held {sale, ok, why} a game's answer to "hold"
To games:
    opened {setup} / closed {why} / refused {why}             (to the shopkeeper)
    menu {allowed, why, open, setup}                          /shop: open the setup screen
    entered {seller, name, setup} / busy {name} / refused {why}   (to a customer)
    setup {setup}        the shopkeeper changed it (to their customer)
    gone {why}           the shop closed under you (to the customer)
    customer {name} / customer_left {name}                    (to the shopkeeper)
    hold {sale, give: {item, count} | {money}}   / finish {sale, get: {...}} / cancel {sale}
    result {sale, result}    to the customer: "thanks", "sold", or words saying why not
    sold {text, money}       to the shopkeeper: what happened in their shop
"""
import time
from typing import Any

import shoplib
import versions
from chat import Command

SALE_WAIT = 10.0          # seconds both games have to hold a sale
MAX_COUNT = 99            # of one thing in one sale


class Sale:
    ref: Any

    def __init__(self, sale_id, kind, seller, customer, item, count, total):
        self.id, self.kind = sale_id, kind              # kind: "buy" (the customer buys) or "sell"
        self.seller, self.customer = seller, customer
        self.item, self.count, self.total = item, count, total
        self.held = set()                               # who has held their part
        self.started = time.monotonic()

    def giver_of_item(self):
        return self.seller if self.kind == "buy" else self.customer

    def payer(self):
        return self.customer if self.kind == "buy" else self.seller


class PlayerShops:
    def __init__(self, server):
        self.server = server
        self.sales = {}           # sale id -> Sale
        self.next_sale = 1
        self.counts = {}          # (seller player id, side, item) -> how many sold or bought this session
        server.chat.add(Command("shop", self._shop_command, "/shop", "set up your own shop: what you sell and "
                                                                     "buy (if the server lets you)", talk=False))

    @property
    def rules(self):
        return self.server.rules

    # --- Who may ---

    def why_not(self, player):
        """None if this player may open a shop, else why not."""
        mode = getattr(self.rules, "player_shops", "everyone")
        if mode == "off":
            return "Player shops are turned off on this server."
        if mode == "staff" and self.server.mod.role(player) is None:
            return "Only staff can open shops on this server."
        if self.rules.stat("money").off:
            return "Money isn't used on this server, so nothing can be bought or sold."
        return None

    def _item_problem(self, item_id):
        items = self.server.world.items()
        if item_id not in items.items:
            return f"{item_id} isn't one of this world's items."
        if items.items[item_id].type == "key":
            return f"{items.items[item_id].name} is a key item: those can't be sold or bought."
        if self.rules.items_mode == "only" and item_id not in self.rules.allowed_items:
            return f"{items.items[item_id].name} isn't allowed on this server."
        return None

    def _name(self, item_id):
        items = self.server.world.items()
        return items.items[item_id].name if item_id in items.items else item_id

    def _money(self, amount):
        name = self.server.world.stat_rules().money_name
        return f"{amount} {name}"

    def _player(self, pid) -> Any:
        return next((p for p in self.server.players.values() if p.id == pid and p.status == "joined"), None)

    # --- Messages ---

    def _shop_command(self, player, _rest, _face):
        """/shop: the setup screen (the game remembers your last shop)."""
        if not versions.has(player.version, "shops"):
            return self.server.chat.reply(player, "Your version of the game can't have a shop here.")
        why = self.why_not(player)
        player.conn.send({"t": "shop", "do": "menu", "allowed": why is None, "why": why,
                          "open": player.shop is not None, "setup": player.shop})
        return None

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None:
            handler(player, message)

    def _on_open(self, player, message):
        why = self.why_not(player)
        if why is None and player.editing is not None:
            why = "Finish editing the room first."
        if why is None and player.shopping is not None:
            why = "Leave the shop you're in first."
        setup, problems = shoplib.check_setup(message.get("setup"))
        if why is None:
            for line in setup["sells"] + setup["buys"]:
                why = self._item_problem(line["item"])
                if why:
                    break
        if why is None and problems:
            why = problems[0]
        if why is None and not (setup["sells"] or setup["buys"]):
            why = "Add something to sell or buy first."
        if why is not None:
            return player.conn.send({"t": "shop", "do": "refused", "why": why})
        first = player.shop is None
        player.shop = setup
        player.conn.send({"t": "shop", "do": "opened", "setup": setup})
        if first:
            self.server.send_status(player)
            self.server.mod.note_live(player, f"opened a shop in {player.room}")
        if player.customer is not None:
            player.customer.conn.send({"t": "shop", "do": "setup", "setup": setup})
        return None

    def _on_close(self, player, _message):
        self.close(player, f"{player.name} closed their shop.", "Your shop is closed.")

    def close(self, player, why, own_why):
        """Close a player's shop: their customer is told why, and so are they (own_why)."""
        if player.shop is None:
            return
        customer = player.customer
        if customer is not None:
            self._part(customer, player, why)
        player.shop = None
        player.conn.send({"t": "shop", "do": "closed", "why": own_why})
        self.server.send_status(player)

    def _part(self, customer, seller, why=None):
        """A customer and a shopkeeper go their ways (sales between them are cancelled)."""
        for sale in [s for s in self.sales.values() if s.customer is customer and s.seller is seller]:
            self._cancel(sale, why or "")
        customer.shopping = None
        seller.customer = None
        if why is not None:
            customer.conn.send({"t": "shop", "do": "gone", "why": why})
        else:
            seller.conn.send({"t": "shop", "do": "customer_left", "name": customer.name})
        self.server.send_status(customer)

    def _on_enter(self, player, message):
        seller: Any = self._player(message.get("seller"))
        why = None
        if not seller or seller.shop is None:
            why = "Their shop isn't open."
        elif seller is player:
            why = "That's your own shop."
        elif seller.room != player.room or player.room is None:
            why = f"You need to be in the same room as {seller.name}."
        elif player.shopping is not None or player.editing is not None or getattr(player, "trading", None) is not None:
            why = "You're busy right now."
        elif getattr(seller, "trading", None) is not None:   # (16e)
            why = f"{seller.name} is trading right now."
        elif getattr(player, "serious", None) is not None or getattr(seller, "serious", None) is not None:   # (20.5a)
            why = "There's a serious fight to finish first."
        elif self.rules.stat("money").off:
            why = "Money isn't used on this server, so nothing can be bought or sold."
        if why is not None:
            return player.conn.send({"t": "shop", "do": "refused", "why": why})
        if seller.customer is not None:
            return player.conn.send({"t": "shop", "do": "busy", "name": seller.name})
        seller.customer, player.shopping = player, seller
        player.conn.send({"t": "shop", "do": "entered", "seller": seller.id, "name": seller.name,
                          "setup": seller.shop, "left": self._left_of(seller)})
        seller.conn.send({"t": "shop", "do": "customer", "name": player.name})
        self.server.send_status(player)
        return None

    def _on_leave(self, player, _message):
        seller = player.shopping
        if seller is not None:
            self._part(player, seller)

    def _left_of(self, seller: Any):
        """{"sells": {item: left}, "buys": {item: left}} for lines with "at most"."""
        out = {"sells": {}, "buys": {}}
        for side in ("sells", "buys"):
            for line in seller.shop.get(side, []):
                if line.get("most"):
                    done = self.counts.get((seller.player_id, side, line["item"]), 0)
                    out[side][line["item"]] = max(0, line["most"] - done)
        return out

    # --- A sale ---

    def _on_buy(self, player, message):
        self._start(player, message, "buy")

    def _on_sell(self, player, message):
        self._start(player, message, "sell")

    def _start(self, customer, message, kind: Any):
        seller = customer.shopping
        sale_id_hint = message.get("ref")
        if seller is None or seller.shop is None:
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": "The shop closed."})
        side = "sells" if kind == "buy" else "buys"
        count: Any
        item, count, price = message.get("item"), message.get("count"), message.get("price")
        line: Any = next((line for line in seller.shop[side] if line["item"] == item), None)
        if any(s.customer is customer for s in self.sales.values()):
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": "* (One at a time.)"})
        if line is None:
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint,
                                       "result": f"* ({seller.name} doesn't {'sell' if kind == 'buy' else 'buy'} that.)"})
        if price != line["price"]:
            customer.conn.send({"t": "shop", "do": "setup", "setup": seller.shop, "left": self._left_of(seller)})
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": "changed"})
        if not (isinstance(count, int) and not isinstance(count, bool) and 1 <= count <= MAX_COUNT):
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": "* (How many?)"})
        left: Any = self._left_of(seller)[side].get(item)
        if left is not None and count > left:
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": "sold_out"})
        problem = self._item_problem(item) or self.why_not(seller)
        if problem:
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": f"* ({problem})"})
        total = line["price"] * count
        if total > shoplib.MAX_PRICE:
            return customer.conn.send({"t": "shop", "do": "result", "ref": sale_id_hint, "result": "* (That's too much at once.)"})
        sale = Sale(self.next_sale, kind, seller, customer, item, count, total)
        sale.ref = sale_id_hint
        self.next_sale += 1
        self.sales[sale.id] = sale
        giver, payer = sale.giver_of_item(), sale.payer()
        giver.conn.send({"t": "shop", "do": "hold", "sale": sale.id, "give": {"item": item, "count": count}})
        payer.conn.send({"t": "shop", "do": "hold", "sale": sale.id, "give": {"money": total}})
        return None

    def _on_held(self, player, message):
        sale: Any = self.sales.get(message.get("sale"))
        if sale is None or player not in (sale.seller, sale.customer):
            return
        if message.get("ok") is not True:
            if player is sale.giver_of_item():
                why = "sold_out" if sale.kind == "buy" else "* (You don't have that many.)"
            else:
                why = "poor" if sale.kind == "buy" else f"* ({sale.seller.name} can't afford that right now.)"
            self._cancel(sale, why)
            return
        sale.held.add(player)
        if len(sale.held) == 2:
            self._finish(sale)

    def _finish(self, sale):
        del self.sales[sale.id]
        giver, payer = sale.giver_of_item(), sale.payer()
        giver.conn.send({"t": "shop", "do": "finish", "sale": sale.id, "get": {"money": sale.total}})
        payer.conn.send({"t": "shop", "do": "finish", "sale": sale.id, "get": {"item": sale.item, "count": sale.count}})
        side = "sells" if sale.kind == "buy" else "buys"
        key = (sale.seller.player_id, side, sale.item)
        self.counts[key] = self.counts.get(key, 0) + sale.count
        name = self._name(sale.item)
        what = f"{sale.count} {name}" if sale.count > 1 else name
        if sale.kind == "buy":
            text = f"{sale.customer.name} bought {what} for {self._money(sale.total)}."
            result = "thanks"
        else:
            text = f"{sale.customer.name} sold you {what} for {self._money(sale.total)}."
            result = "sold"
        sale.seller.conn.send({"t": "shop", "do": "sold", "text": text,
                               "money": sale.total if sale.kind == "buy" else -sale.total})
        sale.customer.conn.send({"t": "shop", "do": "result", "ref": getattr(sale, "ref", None), "result": result,
                                 "left": self._left_of(sale.seller)})
        self.server.mod.note_sale(sale.seller, sale.customer, text)

    def _cancel(self, sale, why):
        self.sales.pop(sale.id, None)
        for player in (sale.seller, sale.customer):
            if player.status == "joined":
                player.conn.send({"t": "shop", "do": "cancel", "sale": sale.id})
        if why and sale.customer.status == "joined":
            sale.customer.conn.send({"t": "shop", "do": "result", "ref": getattr(sale, "ref", None), "result": why})

    def tick(self):
        """Sales nobody answered for SALE_WAIT seconds are cancelled."""
        now = time.monotonic()
        for sale in [s for s in self.sales.values() if now - s.started > SALE_WAIT]:
            self._cancel(sale, "* (That took too long, so nothing changed hands.)")

    # --- Leaving ---

    def leaving(self, player, game=False):
        """They changed rooms (or, game: left the game)."""
        if player.shopping is not None:
            self._part(player, player.shopping)
        if player.shop is not None:
            self.close(player, f"{player.name} left the {'game' if game else 'room'}, so their shop closed.",
                       "You left the room, so your shop closed.")
        for sale in [s for s in self.sales.values() if player in (s.seller, s.customer)]:
            self._cancel(sale, "")
