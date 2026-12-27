"""(20.5a) What's at stake in a serious fight, agreed on before it begins: the trade screen (tradescreen.py)
with one item from each side, and one amount of money that both put in. The server keeps the table
(serious.py); this screen shows it and sends what's picked.

    screen = StakesScreen(font, small, panel)
    screen.open_stakes(table_id, me, name, world, state, send, money_off)
    screen.table(update) / screen.note(text) / screen.close(), and the rest as the trade screen

(20.5b) Between two sides, each side's box lists its players (and who has confirmed) and its companions. The item can be
anybody's, and the money is shared by a side's players. Companions can be switched off by anyone.
"""
from typing import Any

from shopscreen import GREEN
from ui import DISABLED, GREY, WHITE, YELLOW, fit_line, play_sound, short_name, wrap_text
from tradescreen import BAG, YOURS, TradeScreen

ABOUT = ("Whoever wins can spare the other (everyone keeps their stake) or finish them (the winner gets both). "
         "Lost HP stays lost, and items used up are gone.")
ABOUT_SIDES = ("The winners choose for each player: spared, they keep their stake; finished, they lose it. The winners split the "
               "money, and an item goes to whoever staked their side's. Lost HP stays lost, companions' too.")


class StakesScreen(TradeScreen):
    choices = ("Item", "Money", "No stake", "Fight", "Cancel")
    ALL = ("Item", "Money", "No stake", "Companions", "Fight", "Cancel")
    me: str
    sides: Any = None         # (20.5b) the update's "party", or None: one on one

    def open_stakes(self, table_id, me, name, world, state, send, money_off=False):
        self.me, self.sides, self.choices = me, None, StakesScreen.choices
        self.open(table_id, name, world, state, send, money_off)
        self.words = f"* What's at stake against {name}?"

    def table(self, update):
        """The server's table, as the trade screen knows them: an item on each side, and the money on both."""
        money = update.get("money")

        def side(item):
            return {"items": [[item, 1]] if isinstance(item, str) else [], "money": money}
        self._table_of_sides(update.get("party"))
        super().table(dict(update, you=side(update.get("you")), them=side(update.get("them")), swapping=update.get("holding")))
        if self.swapping:
            self.words = "* Here it comes..."

    def _table_of_sides(self, party):
        if not isinstance(party, dict):
            return
        before, self.sides = self.sides, party
        with_crew = any(party.get("crew") or [])
        picked = self.choices[self.index] if self.mode == "menu" and self.index < len(self.choices) else None
        self.choices = self.ALL if with_crew else StakesScreen.choices
        if picked in self.choices:
            self.index = self.choices.index(picked)
        no: Any = party.get("crew_no") or []
        if before is not None and no != (before.get("crew_no") or []):
            self.words = f"* No companions: {no[0]} doesn't want them." if no else "* With companions."

    # --- What's picked ---

    def _bag_rows(self):
        """One of a thing is enough, and it takes the place of what was picked before."""
        return [(item_id, label, 1, self._allowed(item_id)) for item_id, label, _free, _enabled in super()._bag_rows()
                if not self._offered(item_id)]

    def _choice_enabled(self, choice):
        if choice == "Item":
            choice = "Add"
        elif choice == "No stake":
            choice = "Take back"
        elif choice == "Companions":
            return not self.swapping
        elif choice == "Fight":
            choice = "Confirm"
        return super()._choice_enabled(choice)

    def _choice_label(self, choice):
        if choice == "Companions":
            return "Companions: No" if self.sides is not None and self.sides.get("no") else "Companions: Yes"
        return "Wait" if choice == "Fight" and self.you_ok else choice

    def _send_offer(self):
        items = self.mine["items"]
        self.theirs = dict(self.theirs, money=self.mine["money"])
        self.send("stake", item=items[0][0] if items else None, money=self.mine["money"])

    def _add(self, item_id, count):
        self.mine = {"items": [[item_id, 1]], "money": self.mine["money"]}
        self._send_offer()

    def _after_add(self):
        self._to_menu()

    def _do(self, choice):
        if choice == "Item":
            super()._do("Add")
        elif choice == "No stake":
            self.mine = {"items": [], "money": 0}
            self._send_offer()
        elif choice == "Companions":
            self.send("crew", on=bool(self.sides is not None and self.sides.get("no")))
        elif choice == "Fight":
            super()._do("Confirm")
        else:
            super()._do(choice)

    def _pick(self):
        if self.mode == "menu" and self.choices[self.index] == "Fight" and not self._choice_enabled("Fight"):
            play_sound("click")
            self.words = "* (Wait a moment: something just changed.)"
            return
        super()._pick()

    # --- Drawing ---

    def _titles(self):
        return f"{self.me} stakes", f"{self.name} stakes"

    def _have(self):
        each = "Both put this in." if self.sides is None else "Each side puts this in, shared by its players."
        return f"In the bag: {self._money(self.state.stat('money'))}. {each}"

    def _money_most(self):
        """(20.5b) A side can stake more than one of its players has: it's shared."""
        shared = len(self.sides.get("mine") or [1]) if self.sides is not None else 1
        return min(999_999, super()._money_most() * shared)

    def _draw_side(self, surface, rect, title, offer, ok):
        if self.sides is None:
            super()._draw_side(surface, rect, title, offer, ok)
            return
        ours = rect is YOURS
        people = self.sides.get("mine" if ours else "theirs") or []
        crew: Any = (self.sides.get("crew") or [[], []])[0 if ours else 1]
        by: Any = (self.sides.get("by") or [None, None])[0 if ours else 1]
        surface.blit(self.side_back, rect)
        first = str(people[0][0]) if people else "?"
        surface.blit(self.font.render(fit_line(self.font, f"{first}'s side", (first,), rect.width - 60), True, YELLOW), (rect.x + 30, rect.y + 22))
        x, y = rect.x + 30, rect.y + 66
        for name, sure in people:
            surface.blit(self.small.render(short_name(self.small, name, 180), True, WHITE), (x, y))
            surface.blit(self.small.render("Confirmed" if sure else "Not yet", True, GREEN if sure else GREY), (x + 190, y))
            y += 26
        off = bool(self.sides.get("crew_no"))
        for name in crew:
            surface.blit(self.small.render(short_name(self.small, name, 180), True, DISABLED if off else GREY), (x, y))
            surface.blit(self.small.render("stays out" if off else "companion", True, DISABLED if off else GREY), (x + 190, y))
            y += 26
        x = rect.x + 350
        surface.blit(self.small.render("At stake", True, GREY), (x, rect.y + 66))
        lines = [(self._name(item_id), WHITE) for item_id, _count in offer["items"]]
        if lines and by:
            lines.append((f"({by}'s)", GREY))
        if offer["money"]:
            lines.append((self._money(offer["money"]), WHITE))
            if len(people) > 1:
                lines.append((f"({self._money(self.sides.get('share') or 0)} from {self.me})" if ours else f"(shared by {len(people)})", GREY))
        for i, (text, colour) in enumerate(lines or [("Nothing yet", GREY)]):
            surface.blit(self.small.render(fit_line(self.small, text, (by or self.me, self.me), rect.right - x - 26), True, colour), (x, rect.y + 92 + i * 26))

    def _draw_words(self, surface):
        super()._draw_words(surface)
        if self.mode == "money":
            return
        lines = wrap_text(self.small, ABOUT if self.sides is None else ABOUT_SIDES, BAG.width - 60)
        y = BAG.bottom - 26 - len(lines) * 24
        for line in lines:
            surface.blit(self.small.render(line, True, GREY), (BAG.x + 30, y))
            y += 24
