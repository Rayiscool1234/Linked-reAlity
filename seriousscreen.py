"""(20.5a) A serious fight on your screen: a battle between players (duel.py) that the server runs
(serious.py). It looks darker and redder, ITEM works, and the winner chooses what happens to the other.

    screen = SeriousScreen(font, small_font, panel, audio, size)
    screen.start_fight(begin, words, world, on_end=..., net=..., ...)   # the server's "begin" message
    screen.receive({"do": "data", "data": {...}})                       # what the server says goes on
    screen.finish(outcome, lines, finished)                             # it's over: what everybody has now

The server only believes keys: while dodging, this screen sends which were pressed, step by step, and
the server plays the same attack with them. What hit comes back as "hurt".
"""
from types import SimpleNamespace
from typing import Any

import pygame

from battlescreen import CONFIRM, LEFT, RIGHT, BattleScreen, _fire, _heart, _move
from bullets import STEP
from coop import draw_clock
from duel import DuelScreen
from duelrules import listed
import ui   # (ui.GLIDE)
from ui import GREY, WHITE, YELLOW, fit_text

KEYS_EVERY = 0.05        # seconds between two messages of keys
VERDICTS = ("SPARE", "FINISH")
RED = (255, 90, 90)


class SeriousScreen(DuelScreen):
    INTRO = "* A serious fight against {}!"
    bag: Any = None
    stakes = ("nothing", "nothing")
    runs: list
    attack_n = 0
    keys_wait = 0.0
    away_until: Any = None        # somebody's connection is gone: how long it waits for them
    verdict_until: Any = None
    picked = 0                    # SPARE or FINISH
    fell = False                  # finished: the heart breaks before it's over

    def start_fight(self, begin, stakes, world, **options):
        """begin: the server's message; stakes: (yours, theirs) in words; options: start_duel()'s."""
        them: Any = begin.get("with") if isinstance(begin.get("with"), dict) else {}
        self.bag, self.runs, self.attack_n, self.keys_wait = None, [], 0, 0.0
        self.away_until = self.verdict_until = None
        self.picked, self.fell, self.stakes = 0, False, stakes
        self.start_duel(begin.get("seat"), them.get("seat"), begin.get("state") or {}, world, lead=False, **options)

    # --- The copy, as the server says ---

    def _apply(self, state):
        super()._apply(state)
        if isinstance(state.get("bag"), dict):
            self.bag = SimpleNamespace(items={k: n for k, n in state["bag"].items() if type(n) is int and n > 0})
        self.fight.state = self.bag
        self.fight.items = self.world.items() if self.world is not None else None

    def _commands(self, member):
        return BattleScreen._commands(self, member)   # (a friendly battle's leaves ITEM out)

    def _plan(self, plan):
        super()._plan(["item", plan[1]] if isinstance(plan, tuple) and plan[0] == "item" else plan)

    # --- Dodging: the keys go to the server ---

    def _attack(self, attacker, pattern_id, strength, seed):
        self.runs, self.keys_wait = [], 0.0
        super()._attack(attacker, pattern_id, strength, seed)

    def _update_bullets(self, dt, keys):
        wave = self.wave
        if wave is None or self.watching:
            super()._update_bullets(dt, keys)
            return
        if wave.done:
            return
        (dx, dy), fire, before = _move(keys), 1 if _fire(keys) else 0, wave.time
        wave.update(dt, (dx, dy), bool(fire))
        steps = round((wave.time - before) / STEP)
        if steps > 0:
            if self.runs and self.runs[-1][1:] == [dx, dy, fire]:
                self.runs[-1][0] += steps
            else:
                self.runs.append([steps, dx, dy, fire])
        self.keys_wait += dt
        if self.runs and (self.keys_wait >= KEYS_EVERY or wave.done):
            self._tell("keys", a=self.attack_n, runs=self.runs)
            self.runs, self.keys_wait = [], 0.0
        if wave.done:
            self.lock(False)

    def _charge_read(self):
        super()._charge_read()
        self._tell("ready")

    # --- What only a serious fight has ---

    def receive(self, message):
        data: Any = message.get("data") if isinstance(message.get("data"), dict) else {}
        kind = data.get("k")
        if not self.active or self.ended or message.get("shared"):
            super().receive(message)
            return
        if kind == "attack":
            self.attack_n = data.get("a")
        if kind not in ("graze", "hurt", "parry", "shield", "waiting"):
            self.away_until = None
        super().receive(message)
        left = data.get("left") if isinstance(data.get("left"), (int, float)) else 0
        if kind == "paused":
            self._stand_by()
            self.away_until = self.time + left
        elif kind == "verdict":
            self._verdict(data.get("how"), data.get("winner"), [t for t in listed(data.get("lines")) if isinstance(t, str)], left)

    def _stand_by(self):
        self._cut_short()
        self.choosing = False
        self.plans, self.clock_until = {}, None
        self.phase, self.wait_text = "wait", "* ..."

    def _verdict(self, how: Any, winner, lines, left):
        self._stand_by()
        name = self.fight.foes[0].name
        if how == "left":
            lines = lines + [f"* {name} didn't come back in time." if winner == self.you else "* That took too long to come back."]
        if how == "draw":
            self.wait_text = "* It's a draw."
            self._messages(lines, lambda: setattr(self, "phase", "wait"))
            return
        self.verdict_until = self.time + left
        if winner == self.you:
            self.picked = 0
            self.set_pose(self.fight.party[0], "victory")
            self._messages(lines + (["* " + name + " can't fight any more."] if how == "won" else []), lambda: setattr(self, "phase", "verdict"))
        else:
            self.foe_pose = "victory"
            self.wait_text = f"* It's up to {name} now..."
            self._messages(lines + (["* You can't fight any more."] if how == "won" else []), lambda: setattr(self, "phase", "wait"))

    def finish(self, outcome: Any, lines, finished=False):
        """The server's last word. outcome: "won", "lost" or "draw"; finished: whoever lost was."""
        if self.wave is not None or self.phase != "messages":
            self._stand_by()
        self.ended, self.away_until, self.verdict_until = True, None, None
        self.result = self.outcome = outcome
        self.fell = finished and outcome == "lost"
        if finished and outcome == "won":   # (they go up in dust)
            self.fight.foes[0].defeated = True
            self._sound("hurt")
        self._messages(list(lines), self._break if self.fell else lambda: self._finish(None))

    def _break(self):
        """The loser's heart breaks (and there's no Game Over: they wake up somewhere else)."""
        x, y = self._member_spot(self.fight.party[0])
        self.phase, self.shatter_time, self.shards, self.heart_at = "shatter", 0.0, [], (x, y - 40)
        self._sound("break")

    def handle_event(self, evt):
        if self.active and self.phase == "verdict" and evt.type == pygame.KEYDOWN:
            if evt.key in LEFT + RIGHT:
                self.picked = 1 - self.picked
                self._sound("hover")
            elif evt.key in CONFIRM:
                self._sound("click")
                self._tell("verdict", spare=self.picked == 0)
                self.phase, self.wait_text = "wait", "* ..."
            return True
        return super().handle_event(evt)

    def update(self, dt, keys):
        super().update(dt, keys)
        if self.active and self.fell and self.phase == "gameover":
            self._finish(None)
        elif self.active and self.phase == "wait" and self.away_until is not None:
            left = max(0, round(self.away_until - self.time))
            self.wait_text = f"* {self.fight.foes[0].name} is gone. Waiting for them... {left}"

    def _finish(self, choice):
        if self.fell and self.phase == "gameover":   # (nothing left on the screen to slide away)
            self._finish_now(choice)
            return
        super()._finish(choice)

    # --- Drawing ---

    def _foe_frame(self, foe, sheet, animation):
        """Down, once they can't fight any more."""
        if foe.hp <= 0:
            return sheet.battle_frame("down", self.time, self.foe_form, facing="left")
        return super()._foe_frame(foe, sheet, animation)

    def _draw_background(self, surface):
        if self.background is not None:
            super()._draw_background(surface)
            return
        surface.fill((20, 2, 6))
        shift = int(self.time * 26) % 40
        for x in range(-40 + shift, self.size[0], 40):
            surface.fill((82, 16, 26), (x, 0, 2, 380))
        for y in range(-40 + shift, 380, 40):
            surface.fill((82, 16, 26), (0, y, self.size[0], 2))
        surface.fill((0, 0, 0), (0, 380, self.size[0], self.size[1] - 380))

    def _draw_status(self, surface):
        super()._draw_status(surface)
        if any(words != "nothing" for words in self.stakes):   # (over each one's HP)
            for i, words in enumerate(self.stakes):
                text = self.small.render(fit_text(self.small, f"Stake: {words}", 296), True, GREY)
                x = (self.size[0] - 616) // 2 + i * 316
                back = pygame.Rect(x, 360, text.get_width() + 8, 24)
                surface.fill((0, 0, 0), back)
                surface.blit(text, (x + 4, 361))

    def draw(self, surface):
        super().draw(surface)
        if self.active and self.phase == "verdict":
            self._draw_verdict(surface)
        if self.active and self.phase in ("verdict", "wait") and self.verdict_until is not None and not self.ended:
            draw_clock(surface, self.small, self.verdict_until - self.time)

    def _draw_verdict(self, surface):
        rect = self.box.bottom_rect.move(0, self._ui_dy())
        surface.blit(self.menu_back, rect)
        name = self.fight.foes[0].name
        surface.blit(self.font.render(fit_text(self.font, f"* What happens to {name}?", rect.width - 80), True, WHITE), (rect.x + 40, rect.y + 26))
        for i, word in enumerate(VERDICTS):
            image = self.font.render(word, True, (YELLOW if i == 0 else RED) if i == self.picked else WHITE)
            x = rect.x + rect.width * (1 + 2 * i) // 4 - image.get_width() // 2
            surface.blit(image, (x, rect.y + 78))
            if i == self.picked:
                _heart(surface, *ui.GLIDE.at((id(self), "verdict"), x - 34, rect.y + 86))
        theirs = "" if self.stakes[1] == "nothing" else f" Their stake is lost: {self.stakes[1]}."
        about = (f"{name} stays here with a little HP." + ("" if self.stakes == ("nothing", "nothing") else " Everyone keeps their stake.")
                 if self.picked == 0 else f"{name} wakes up where they last saved.{theirs}")
        surface.blit(self.small.render(fit_text(self.small, about, rect.width - 80), True, GREY), (rect.x + 40, rect.bottom - 44))
