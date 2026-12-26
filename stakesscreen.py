"""(20.5a) What's at stake in a serious fight, agreed on before it begins: the trade screen (tradescreen.py)
with one item from each side, and one amount of money that both put in. The server keeps the table
(serious.py); this screen shows it and sends what's picked.

    screen = StakesScreen(font, small, panel)
    screen.open_stakes(table_id, me, name, world, state, send, money_off)
    screen.table(update) / screen.note(text) / screen.close(), and the rest as the trade screen
"""
from ui import GREY, play_sound, wrap_text
from tradescreen import BAG, TradeScreen

ABOUT = ("Whoever wins can spare the other (everyone keeps their stake) or finish them (the winner gets both). "
         "Lost HP stays lost, and items used up are gone.")


class StakesScreen(TradeScreen):
    choices = ("Item", "Money", "No stake", "Fight", "Cancel")
    me: str

    def open_stakes(self, table_id, me, name, world, state, send, money_off=False):
        self.me = me
        self.open(table_id, name, world, state, send, money_off)
        self.words = f"* What's at stake against {name}?"

    def table(self, update):
        """The server's table, as the trade screen knows them: an item on each side, and the money on both."""
        money = update.get("money")

        def side(item):
            return {"items": [[item, 1]] if isinstance(item, str) else [], "money": money}
        super().table(dict(update, you=side(update.get("you")), them=side(update.get("them")), swapping=update.get("holding")))
        if self.swapping:
            self.words = "* Here it comes..."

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
        elif choice == "Fight":
            choice = "Confirm"
        return super()._choice_enabled(choice)

    def _choice_label(self, choice):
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
        return f"In the bag: {self._money(self.state.stat('money'))}. Both put this in."

    def _draw_words(self, surface):
        super()._draw_words(surface)
        if self.mode == "money":
            return
        lines = wrap_text(self.small, ABOUT, BAG.width - 60)
        y = BAG.bottom - 26 - len(lines) * 24
        for line in lines:
            surface.blit(self.small.render(line, True, GREY), (BAG.x + 30, y))
            y += 24
