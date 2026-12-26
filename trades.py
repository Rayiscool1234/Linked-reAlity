"""Trades between two players on a server (step 16e): one asks (Z on someone, or /trade and
their name), the other accepts, and both put items and money on the table. The server keeps
the table, and swaps what's on it once both have confirmed.

    trades = Trades(server)
    trades.on_message(player, m)    # {"t": "trade", "do": ...} from a game
    trades.leaving(player, game)    # they changed rooms or left: their trade (or request) ends
    trades.tick()                   # requests and swaps nobody answered run out

Who may: the rules' "trades" part (serverrules.py): "off", "staff" (only staff may ask for a
trade; anyone may accept one from staff) or "everyone" (the default). Players muted by staff
can't ask, but can accept. Key items can't be traded, nor items the rules don't allow; with
money turned off, only items.

The table. Each side offers up to MAX_LINES different things (with how many) and some money.
Any change by either side clears both confirms, and Confirm then waits CONFIRM_WAIT seconds,
so nothing can be swapped in at the last moment.

The swap, like a sale in a player's shop (playershops.py). Bags live in each player's own
game, so once both have confirmed:
    1. "hold": both games take out what they give, if they have it all, and check they can
       carry what they'll get; they answer "held" (or why not),
    2. "finish": both get the other's side and save straight away; or "release": what was
       held goes back, and the trade stays open with both confirms cleared, saying why.
A swap that isn't held within SWAP_WAIT seconds is released. Every trade goes in the admin
log. A modified game could still lie about its bag, as it can about a chest.

Messages from games ({"t": "trade", "do": ...}):
    ask {to}                 ask someone (a player id) to trade; /trade Name does the same
    answer {request, yes, why}   the asked game's answer (why: "nobody" if it takes no requests)
    offer {items: [[item, count], ...], money}    what you put on the table now (all of it)
    confirm {on}             Confirm pressed (on: true) or pressed again (false)
    cancel                   end the trade (or take back your request)
    held {trade, ok, why}    a game's answer to "hold" (why: "item", "money" or "full")
To games:
    sent {name} / refused {why} / declined {name, why} / gone {why}   (to the one who asked)
    asked {request, from: {id, name}} / dropped {request}           (to the one asked)
    open {trade, with: {id, name}}                                   (both)
    update {trade, you, them, you_ok, them_ok, wait}                 the table, for each side
    hold {trade, give, get} / finish {trade, get} / release {trade}   the swap
    done {trade, text}       it went through: what you gave and got
    closed {trade, why}      it ended without a swap (why: words, or "" if you ended it)
    note {trade, text}       something to tell them while it stays open
"""
import math
import time
from typing import Any

import versions
from chat import Command
from gamestate import MAX_ITEM_COUNT

REQUEST_TIME = 20.0     # seconds an answer to "trade?" is waited for
ASK_AGAIN = 30.0        # seconds after a decline before asking the same player again
NEAR_TILES = 3          # how close (in the room's tiles) to start a trade
CONFIRM_WAIT = 2.0      # seconds Confirm waits after any change
SWAP_WAIT = 10.0        # seconds both games have to hold a swap
MAX_LINES = 12          # different things on each side
MAX_MONEY = 999_999     # money on one side


class Request:
    def __init__(self, request_id, asker, asked):
        self.id, self.asker, self.asked = request_id, asker, asked
        self.at = time.monotonic()


class Trade:
    def __init__(self, trade_id, a, b):
        self.id = trade_id
        self.sides = (a, b)
        self.offers = {a: {"items": [], "money": 0}, b: {"items": [], "money": 0}}
        self.confirmed = set()
        self.wait_until = 0.0          # Confirm waits until then
        self.swapping = False
        self.held = set()
        self.started = 0.0

    def other(self, player):
        return self.sides[1] if player is self.sides[0] else self.sides[0]


class Trades:
    def __init__(self, server):
        self.server = server
        self.requests = {}       # request id -> Request
        self.trades = {}         # trade id -> Trade
        self.next_id = 1
        self.declined = {}       # (asker's player id, asked's player id) -> when they were turned down
        server.chat.add(Command("trade", self._trade_command, "/trade Name",
                                "ask someone in the room to trade items and money", talk=False))

    @property
    def rules(self):
        return self.server.rules

    # --- Who may ---

    def why_not(self, player):
        """None if this player may ask for a trade, else why not."""
        return self._mode_why(player) or self.server.mod.mute_note(player)

    def _mode_why(self, player):
        mode = getattr(self.rules, "trades", "everyone")
        if mode == "off":
            return "Trades are turned off on this server."
        if mode == "staff" and self.server.mod.role(player) is None:
            return "Only staff can ask for trades on this server."
        return None

    def is_busy(self, player, you=False):
        """Why this player can't trade right now, or None. you: said to them ("You're...")."""
        who, are = ("You", "'re") if you else (player.name, " is")
        if player in getattr(self.server.coop, "of", {}) or player.battle:
            return f"{who}{are} in a battle right now."
        if player.editing is not None:
            return f"{who}{are} editing a room right now."
        if player.shopping is not None:
            return f"{who}{are} shopping right now."
        if player.customer is not None:
            return f"{who}{are} busy with a customer."
        if player.trading is not None:
            return f"{who}{are} trading right now."
        if player.serious is not None:   # (20.5a)
            return f"{who}{are} in a battle right now."
        if self.server.games.playing(player):   # (19f.3)
            return f"{who}{are} in a game right now."
        return None

    def _near(self, a, b):
        room: Any = self.server.rooms.get(a.room) if a.room else None
        if room is None or b.room != a.room:
            return False
        return math.hypot(a.x - b.x, a.y - b.y) <= NEAR_TILES * room.tile + 1

    def _player(self, pid) -> Any:
        return next((p for p in self.server.players.values() if p.id == pid and p.status == "joined"), None)

    def _items(self):
        return self.server.world.items()

    def _name(self, item_id):
        items = self._items()
        return items.items[item_id].name if item_id in items.items else item_id

    def _money_word(self):
        return self.server.world.stat_rules().money_name

    # --- Asking ---

    def _trade_command(self, player, rest, _face):
        if not rest:
            return self.server.chat.reply(player, "Type /trade and the name of someone in the room.")
        target, _left = self.server.chat.named(player, rest, self.server.chat.in_room(player))
        if target is None:
            return self.server.chat.reply(player, "No one in this room goes by that name.")
        self._ask(player, target)
        return None

    def on_message(self, player, message):
        action = message.get("do")
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None:
            handler(player, message)

    @staticmethod
    def _refuse(player, why):
        player.conn.send({"t": "trade", "do": "refused", "why": why})

    def _on_ask(self, player, message):
        target = self._player(message.get("to"))
        if target is None:
            self._refuse(player, "They've left.")
            return
        self._ask(player, target)

    def _ask(self, player, target):
        if not versions.has(player.version, "trades"):
            return self.server.chat.reply(player, "Your version of the game can't trade here.")
        why = self.why_not(player)
        if why is None and target is player:
            why = "That's you."
        if why is None and not target.agreed:
            why = f"{target.name} hasn't agreed to the rules yet."
        if why is None and not versions.has(target.version, "trades"):
            why = (f"{target.name}'s game can't trade: trades need "
                   f"{versions.shown(versions.FEATURES['trades'])} or newer.")
        if why is None:
            why = self.is_busy(player, you=True)
        if why is None:
            why = self.is_busy(target)
        if why is None and not self._near(player, target):
            why = f"Get closer to {target.name} first."
        if why is None and any(r.asker is player for r in self.requests.values()):
            why = "Wait for an answer to the trade you asked for."
        if why is None and any(r.asked is target or r.asker is target for r in self.requests.values()):
            why = f"{target.name} is answering someone else. Try again soon."
        if why is None:
            at: Any = self.declined.get((player.player_id, target.player_id))
            if at is not None and time.monotonic() - at < ASK_AGAIN:
                why = f"Wait a little before asking {target.name} again."
        if why is not None:
            self._refuse(player, why)
            return None
        request = Request(self.next_id, player, target)
        self.next_id += 1
        self.requests[request.id] = request
        target.conn.send({"t": "trade", "do": "asked", "request": request.id,
                          "from": {"id": player.id, "name": player.name}})
        player.conn.send({"t": "trade", "do": "sent", "name": target.name})
        return None

    def _on_answer(self, player, message):
        request: Any = self.requests.get(message.get("request"))
        if request is None or request.asked is not player:
            return
        del self.requests[request.id]
        asker = request.asker
        if message.get("yes") is not True:
            self.declined[(asker.player_id, player.player_id)] = time.monotonic()
            why = message.get("why")
            asker.conn.send({"t": "trade", "do": "declined", "name": player.name,
                             "why": why if why in ("nobody", "busy") else ""})
            return
        why = self.is_busy(asker) or self.is_busy(player)
        if why is None and asker.status != "joined":
            why = f"{asker.name} has left."
        if why is None and not self._near(asker, player):
            why = "You're too far apart now."
        if why is None:
            why = self._mode_why(asker)   # (the rules may have changed since they asked)
        if why is not None:
            for p in (asker, player):
                if p.status == "joined":
                    self._refuse(p, why)
            return
        trade = Trade(self.next_id, asker, player)
        self.next_id += 1
        self.trades[trade.id] = trade
        for p in trade.sides:
            p.trading = trade
            other = trade.other(p)
            p.conn.send({"t": "trade", "do": "open", "trade": trade.id, "with": {"id": other.id, "name": other.name}})
            self.server.send_status(p)
        self._send_table(trade)

    # --- The table ---

    def _check_offer(self, message):
        """(offer, None) or (None, why not)."""
        items, money = message.get("items"), message.get("money", 0)
        if not isinstance(items, list) or len(items) > MAX_LINES:
            return None, f"At most {MAX_LINES} different things."
        book = self._items()
        clean, seen = [], set()
        for entry in items:
            if not (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str)
                    and isinstance(entry[1], int) and not isinstance(entry[1], bool)
                    and 1 <= entry[1] <= MAX_ITEM_COUNT) or entry[0] in seen:
                return None, "That isn't something you can offer."
            item = book.items.get(entry[0])
            if item is None:
                return None, f"{entry[0]} isn't one of this world's items."
            if item.type == "key":
                return None, f"{item.name} is a key item: those can't be traded."
            if self.rules.items_mode == "only" and entry[0] not in self.rules.allowed_items:
                return None, f"{item.name} isn't allowed on this server."
            seen.add(entry[0])
            clean.append([entry[0], entry[1]])
        if not (isinstance(money, int) and not isinstance(money, bool) and 0 <= money <= MAX_MONEY):
            return None, "That isn't an amount of money you can offer."
        if money and self.rules.stat("money").off:
            return None, "Money isn't used on this server."
        return {"items": clean, "money": money}, None

    def _on_offer(self, player, message):
        trade = player.trading
        if trade is None:
            return
        if trade.swapping:
            self._note(player, trade, "Wait: the trade is going through.")
            self._send_table(trade, only=player)
            return
        offer, why = self._check_offer(message)
        if why is not None:
            self._note(player, trade, why)
            self._send_table(trade, only=player)
            return
        if offer == trade.offers[player]:
            return
        trade.offers[player] = offer
        trade.confirmed.clear()
        trade.wait_until = time.monotonic() + CONFIRM_WAIT
        self._send_table(trade)

    def _on_confirm(self, player, message):
        trade = player.trading
        if trade is None or trade.swapping:
            return
        if message.get("on") is not True:
            trade.confirmed.discard(player)
            self._send_table(trade)
            return
        if time.monotonic() < trade.wait_until:
            self._send_table(trade, only=player)   # (its "wait" greys Confirm again)
            return
        trade.confirmed.add(player)
        self._send_table(trade)
        if len(trade.confirmed) == 2:
            self._start_swap(trade)

    @staticmethod
    def _send_table(trade, only=None):
        wait = max(0.0, round(trade.wait_until - time.monotonic(), 2))
        for p in trade.sides if only is None else (only,):
            other = trade.other(p)
            p.conn.send({"t": "trade", "do": "update", "trade": trade.id, "you": trade.offers[p],
                         "them": trade.offers[other], "you_ok": p in trade.confirmed,
                         "them_ok": other in trade.confirmed, "wait": wait, "swapping": trade.swapping})

    @staticmethod
    def _note(player, trade, text):
        player.conn.send({"t": "trade", "do": "note", "trade": trade.id, "text": text})

    # --- The swap ---

    @staticmethod
    def _start_swap(trade):
        trade.swapping, trade.held, trade.started = True, set(), time.monotonic()
        for p in trade.sides:
            p.conn.send({"t": "trade", "do": "hold", "trade": trade.id, "give": trade.offers[p],
                         "get": trade.offers[trade.other(p)]})

    def _on_held(self, player, message):
        trade = player.trading
        if trade is None or not trade.swapping or message.get("trade") != trade.id:
            return
        if message.get("ok") is not True:
            why = {"money": f"{player.name} doesn't have that much money any more.",
                   "full": f"{player.name} can't carry all of that."}.get(
                message.get("why"), f"{player.name} doesn't have all of that any more.")
            self._release(trade, why)
            return
        trade.held.add(player)
        if len(trade.held) == 2:
            self._finish(trade)

    def _release(self, trade, why):
        """The swap didn't happen: what was held goes back, and the trade stays open."""
        trade.swapping = False
        trade.held = set()
        trade.confirmed.clear()
        trade.wait_until = time.monotonic() + CONFIRM_WAIT
        for p in trade.sides:
            if p.status == "joined":
                p.conn.send({"t": "trade", "do": "release", "trade": trade.id})
                self._note(p, trade, why)
        self._send_table(trade)

    def _what(self, offer):
        parts = [f"{count} {self._name(item)}" if count > 1 else self._name(item) for item, count in offer["items"]]
        if offer["money"]:
            parts.append(f"{offer['money']} {self._money_word()}")
        if not parts:
            return "nothing"
        return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]

    def _finish(self, trade):
        a, b = trade.sides
        for p in trade.sides:
            p.conn.send({"t": "trade", "do": "finish", "trade": trade.id, "get": trade.offers[trade.other(p)]})
        for p in trade.sides:
            gave, got = self._what(trade.offers[p]), self._what(trade.offers[trade.other(p)])
            p.conn.send({"t": "trade", "do": "done", "trade": trade.id,
                         "text": f"You gave {gave}. You got {got}."})
        self.server.mod.note_trade(a, b, f"{a.name} gave {self._what(trade.offers[a])}; "
                                   f"{b.name} gave {self._what(trade.offers[b])}.")
        self._end(trade)

    def _end(self, trade):
        self.trades.pop(trade.id, None)
        for p in trade.sides:
            if p.trading is trade:
                p.trading = None
                if p.status == "joined":
                    self.server.send_status(p)

    def _close(self, trade, ender, why_other, own_why=""):
        """It ends without a swap: whatever was held goes back. The one who ended it is told
        own_why (nothing if they pressed Cancel), the other why_other."""
        swapping = trade.swapping
        for p in trade.sides:
            if p.status != "joined":
                continue
            if swapping:
                p.conn.send({"t": "trade", "do": "release", "trade": trade.id})
            p.conn.send({"t": "trade", "do": "closed", "trade": trade.id, "why": own_why if p is ender else why_other})
        self._end(trade)

    def _on_cancel(self, player, _message):
        for request in [r for r in self.requests.values() if r.asker is player]:
            del self.requests[request.id]
            request.asked.conn.send({"t": "trade", "do": "dropped", "request": request.id})
        if player.trading is not None:
            self._close(player.trading, player, f"{player.name} cancelled the trade.")

    def tick(self):
        now = time.monotonic()
        for request in [r for r in self.requests.values() if now - r.at > REQUEST_TIME]:
            del self.requests[request.id]
            request.asked.conn.send({"t": "trade", "do": "dropped", "request": request.id})
            request.asker.conn.send({"t": "trade", "do": "gone", "why": f"{request.asked.name} didn't answer."})
        for trade in [t for t in self.trades.values() if t.swapping and now - t.started > SWAP_WAIT]:
            self._release(trade, "That took too long, so nothing changed hands.")

    # --- Leaving ---

    def leaving(self, player, game=False):
        """They changed rooms (or, game: left the game)."""
        where = "game" if game else "room"
        for request in [r for r in self.requests.values() if player in (r.asker, r.asked)]:
            del self.requests[request.id]
            if request.asker is player and request.asked.status == "joined":
                request.asked.conn.send({"t": "trade", "do": "dropped", "request": request.id})
            elif request.asked is player and request.asker.status == "joined":
                request.asker.conn.send({"t": "trade", "do": "gone", "why": f"{player.name} left the {where}."})
        if player.trading is not None:
            self._close(player.trading, player, f"{player.name} left the {where}, so the trade ended.",
                        f"You left the {where}, so the trade ended.")
