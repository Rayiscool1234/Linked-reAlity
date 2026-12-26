"""(20.5a) Your game's side of a serious fight (the server's is serious.py): being asked, what's at stake,
the fight on the screen, and what everybody has afterwards.

    play = SeriousPlay(screen, stakes, host)     # seriousscreen.SeriousScreen, stakesscreen.StakesScreen
    play.ask(player_id)                          # Z on somebody, or the Players screen
    play.update(session)                         # every frame on a server
    play.leaving()                               # out of the world: nothing's left open

`host` is what main.py lends it: overworld(), time(), toast(text, bad=False), hush(), question(text, yes, no, words),
drop_question(), name(), takes() (the setting), can_be_asked(), free(), can_show(resume), fighter(), keeping(),
show(begin, stakes, here), after(spot), go_home(spot).

The stake leaves the bag when the server says "hold" (playershop.Keeping holds it, as for a trade), and is
the server's once the fight begins. What comes back, or is won, is in the "over" message: settle()."""
from typing import Any

from characters import clean_text
from duelrules import settle

ASK_TIME = 20.0        # seconds a request waits for an answer (the server's too)


class SeriousPlay:
    def __init__(self, screen, stakes, host):
        self.screen, self.stakes, self.host = screen, stakes, host
        self.session: Any = None
        self.asking: Any = None     # {"request", "name", "at", "shown"}: somebody asked for a fight
        self.table = None           # the id of the stakes being agreed on
        self.holding = None         # the key of what Keeping holds for it
        self.queue: Any = []        # what came before the fight could be shown

    @property
    def busy(self):
        return self.table is not None or bool(self.queue) or self.screen.active

    def leaving(self):
        self.stakes.close()
        self.screen.active = False
        self.asking = self.table = self.holding = self.session = None
        self.queue = []

    def ask(self, player_id):
        if self.session is not None:
            self.session.send_fight("ask", to=player_id)

    # --- Every frame ---

    def update(self, session):
        self.session = session
        for message in session.take_fights():
            self._handle(message)
        while self.queue:
            first = self.queue[0]
            if first.get("do") == "begin" and not self.host.can_show(first.get("resume") is True):
                break
            self.queue.pop(0)
            self._show(first)
        self._offer()

    def _handle(self, message):
        action = message.get("do")
        if action in ("begin", "data", "over"):
            self.queue.append(message)
            return
        handler = getattr(self, f"_on_{action}", None) if isinstance(action, str) and action.isalpha() else None
        if handler is not None:
            handler(message)

    # --- Being asked ---

    def _on_asked(self, message):
        sender: Any = message.get("from") if isinstance(message.get("from"), dict) else {}
        why = "nobody" if not self.host.takes() else "busy" if self.asking is not None or self.busy or not self.host.can_be_asked() else None
        if why is not None:
            self.session.send_fight("answer", request=message.get("request"), yes=False, why=why)
            return
        self.asking = {"request": message.get("request"), "name": _name(sender.get("name")), "at": self.host.time(), "shown": False}

    def _on_dropped(self, message):
        if self.asking is not None and self.asking["request"] == message.get("request"):
            self._drop_ask()

    def _drop_ask(self):
        shown, self.asking = self.asking["shown"], None
        if shown:
            self.host.drop_question()

    def _offer(self):
        """The question, once nothing else is on the screen."""
        ask = self.asking
        if ask is None:
            return
        if self.host.time() - ask["at"] > ASK_TIME or self.busy:
            self._drop_ask()
            return
        if ask["shown"] or not self.host.free():
            return
        ask["shown"] = True

        def answer(yes):
            self.asking = None
            self.session.send_fight("answer", request=ask["request"], yes=yes)
        self.host.question(f"{ask['name']} challenges you to a serious fight! Lost HP stays lost, and something can be at stake.",
                           lambda: answer(True), lambda: answer(False), ("Accept", "Decline"))

    def _on_sent(self, message):
        self.host.toast(f"Asked {_name(message.get('name'))} for a serious fight.")

    def _on_refused(self, message):
        self.host.toast(_words(message.get("why")) or "That can't happen right now.", True)

    def _on_gone(self, message):
        self._on_refused(message)

    def _on_declined(self, message):
        name = _name(message.get("name"))
        self.host.toast({"nobody": f"{name} isn't taking serious fights.", "busy": f"{name} is busy right now."}.get(
            message.get("why"), f"{name} doesn't want a serious fight right now."))

    # --- The stakes ---

    def _on_open(self, message):
        overworld = self.host.overworld()
        if overworld is None or not self.host.can_be_asked():
            self.session.send_fight("cancel")
            return
        if self.asking is not None:
            self._drop_ask()
        other: Any = message.get("with") if isinstance(message.get("with"), dict) else {}
        self.host.drop_question()
        self.host.hush()
        self.table = message.get("table")
        self.stakes.open_stakes(self.table, self.host.name(), _name(other.get("name")), overworld.world, overworld.state,
                                self.session.send_fight, money_off=self.session.rules.stat("money").off)

    def _on_update(self, message):
        if self.stakes.visible and message.get("table") == self.table:
            self.stakes.table(message)

    def _on_note(self, message):
        if self.stakes.visible and message.get("table") == self.table:
            self.stakes.note(_words(message.get("text")))

    def _on_hold(self, message):
        overworld = self.host.overworld()
        if overworld is None or message.get("table") != self.table:
            return
        key = ("fight", self.table)
        ok, why = self.host.keeping().hold_bundle(overworld.state, key, message.get("give"), message.get("get"))
        self.holding = key if ok else None
        self.session.send_fight("held", table=self.table, ok=ok, why=why,
                                **({"me": self.host.fighter(), "state": overworld.state.to_dict(), "spot": overworld.save_spot} if ok else {}))

    def _on_release(self, _message):
        overworld, key = self.host.overworld(), self.holding
        self.holding = None
        if overworld is not None and key is not None:
            self.host.keeping().cancel(overworld.state, key)

    def _on_closed(self, message):
        if message.get("table") != self.table:
            return
        self.table = None
        self.stakes.close()
        why = _words(message.get("why"))
        if why:
            self.host.toast(why, True)

    # --- The fight ---

    def _show(self, message):
        action = message["do"]
        if action == "begin":
            if self.holding is not None:   # (the stake is the server's now)
                self.host.keeping().held.pop(self.holding, None)
            self.table = self.holding = None
            self.stakes.close()
            raw: Any = message.get("stakes") if isinstance(message.get("stakes"), list) else []
            stakes = (raw + [None, None])[:2]
            self.host.hush()
            self.host.show(message, (self._what(stakes[0]), self._what(stakes[1])), lambda: self.session.send_fight("tell", data={"k": "here"}))
        elif action == "data":
            self.screen.receive(message)
        else:
            self._over(message)

    def _what(self, stake):
        """A stake in words: "Scarf and 50 G", or "nothing"."""
        stake = stake if isinstance(stake, dict) else {}
        world = self.host.overworld().world
        item, money, name = stake.get("item"), stake.get("money"), world.stat_rules().money_name
        parts = [world.items().get(item).name] if isinstance(item, str) else []
        if type(money) is int and money > 0:
            parts.append(f"{money}{name}" if len(name) <= 2 else f"{money} {name}")
        return " and ".join(parts) or "nothing"

    def _over(self, message):
        """What everybody has now: into the bag, and onto the screen."""
        overworld = self.host.overworld()
        if overworld is None:
            return
        got = settle(overworld.state, message.get("changes"))
        how, spared, showing = message.get("how"), message.get("spared") is True, self.screen.active and not self.screen.ended
        won = how != "draw" and message.get("winner") == self.screen.you if showing else message.get("home") is None
        name = self.screen.fight.foes[0].name if showing else "They"
        mine, theirs = self._what(message.get("stake")), self._what(message.get("theirs"))
        nothing = mine == theirs == "nothing"
        if how == "draw":
            outcome, lines = "draw", ["* It's a draw."]
        elif won:
            outcome = "won"
            lines = [f"* You spared {name}." if spared else f"* You finished {name}."]
            if not spared and theirs != "nothing":
                lines.append(f"* You got what was at stake: {theirs}.")
        else:
            outcome = "lost"
            lines = [f"* {name} spared you." if spared else f"* {name} finished you."]
            if not spared and mine != "nothing":
                lines.append(f"* {name} takes what was at stake: {mine}.")
        if (how == "draw" or spared) and not nothing:
            lines.append("* Everyone keeps their stake.")
        home = message.get("home") if isinstance(message.get("home"), dict) else None
        if showing:
            self.screen.finish(outcome, lines + got, finished=not spared and how != "draw")
            self.host.after(home)
        else:   # (it ended before it could be shown)
            self.host.toast({"draw": "The serious fight was a draw.", "won": "The serious fight is over."}.get(
                outcome, "The serious fight was lost in the meantime."))
            if home is not None:
                self.host.go_home(home)


def _name(value):
    return clean_text(str(value or "They"), 20)


def _words(value):
    return clean_text(str(value or ""), 200)
