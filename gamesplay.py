"""(19f.3) Games at signs, on the player's side (the server's is games.py): the sign's menu,
the dodge contest's screen, and what musical chairs and hide and seek show and do in the
room.

    play = GamesPlay(panel, center, font, small, size, audio, hooks)
    play.open_sign(ref)              Z on a sign (the overworld's on_game)
    play.message(m)                  one of the server's {"t": "game"} messages
    play.event(evt)                  in the world: True if a game used the key
    play.update(dt)                  every frame in the world
    play.draw(screen)                over the room: countdowns, what to do now
    play.contest                     a dodge contest is on: main.py shows it instead of the room,
    play.contest_event(evt), play.contest_update(dt, keys), play.contest_draw(screen)
    play.reset()                     you left the server or the world
    play.menus                       go in the game's list of menus

hooks (main.py): session(), overworld(), soul() (your heart's colour), flip() (a monster's is
upside down), won(flag), close_menu(), toast(text), rejoin_music().

Without a server a dodge contest can be tried alone; the other games need other players.
"""
import math
import random
import time
from typing import Any

import pygame

import contest as contestlib
import souldraw
import soulstates
from overworld import DOWN_KEYS, LEFT_KEYS, RIGHT_KEYS, UP_KEYS, ZOOM
from patterns import PatternBook
from placelib import GAME_NAMES
from ui import GREY, WHITE, YELLOW, Button, Label, Menu, Row, TextBlock, fit_line, fit_text, short_name

ABOUT = {
    "dodge": "Everyone's heart is in one box and dodges the same bullets, faster and faster. Three hits and you're out; "
             "the last one left wins. No HP is lost.",
    "chairs": "Walk around while the music plays: stand still for 3 seconds and you're out. When it stops, press Z at a "
              "seat to jump on it: there's one too few, and whoever is left standing is out.",
    "hide": "One of you counts while the others hide: behind things, in hiding spots, or as an object. The seeker presses Z "
            "in front of someone to find them, and whoever is found seeks too. If everyone is found, the seeker wins; if not, "
            "whoever is still hidden does.",
}
Z_KEYS = (pygame.K_z, pygame.K_RETURN)
LOOK_KEY = pygame.K_q
NEAR = 46                 # pixels to a seat or a hiding spot for Z
SEND_EVERY = 0.125
RESULTS_FOR = 6.0
RED = (255, 90, 90)
GREEN = (120, 230, 140)
BOX_CENTER = (640, 356)


def clock_text(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class GamesPlay:
    sign: Any
    lobby: Any
    game: Any
    phase: str
    until: float
    names: dict
    note: Any
    contest: Any
    results: Any
    seekers: set
    hidden: int
    look: Any
    spot: Any
    seats: list
    seated: bool
    taken: set
    alive: set
    still_for: float
    stood: Any
    leaving_at: float
    count_label: Any
    begins: float
    hearts: dict
    pops: list
    sent: float
    flash: float

    def __init__(self, panel, center, font, small, size, audio, hooks):
        self.font, self.small, self.size, self.audio, self.hooks = font, small, size, audio, hooks
        self.menu = Menu(panel, center, size=(860, None), padding=(40, 24), spacing=10)     # a sign
        self.looks = Menu(panel, center, min_size=(480, 0), padding=(40, 24), spacing=12)   # hide: as an object
        self.menus = [self.menu, self.looks]
        self.time = 0.0
        self.reset()

    def reset(self):
        """Nothing going on."""
        self.sign = None          # the sign whose menu is open: the server's last word on it
        self.lobby = None         # a game you've joined that hasn't started
        self.game = None          # the one that's on: "dodge", "chairs" or "hide"
        self.phase = ""
        self.until = 0.0          # when the phase ends (self.time)
        self.names = {}
        self.note = None          # (text, colour, until): a line in the middle
        self.contest = None
        self.results = None
        self.seekers, self.hidden, self.look, self.spot = set(), 0, None, None
        self.seats, self.seated, self.taken, self.alive = [], False, set(), set()
        self.still_for, self.stood = 0.0, (0, 0, 0.0)    # chairs: how long you may stand still, and since when you do
        self.leaving_at = -9.0
        self.free_room()

    def free_room(self):
        """The room and you as they usually are."""
        ow = self.hooks.overworld()
        if ow is not None:
            ow.held, ow.away, ow.playing = False, set(), False
            ow.player.mask, ow.player.in_spot = None, False

    # --- Small things ---

    @property
    def you(self):
        session = self.hooks.session()
        return session.you if session is not None else 0

    def send(self, do, **fields):
        session = self.hooks.session()
        if session is not None:
            session.send_game(do, **fields)

    def say(self, text, color=WHITE, seconds=3.0):
        self.note = (text, color, self.time + seconds)

    def sfx(self, name):
        self.audio.play_sfx(name)

    # --- The sign ---

    def open_sign(self, ref):
        ow, session = self.hooks.overworld(), self.hooks.session()
        obj: Any = next((o for o in ow.room.talkables if o.properties.get("ref") == ref), None)
        kind = obj.properties.get("game") if obj else None
        if kind not in GAME_NAMES:
            return
        if self.game is not None:
            return
        info = {"game": kind, "room": ow.room.id, "sign": ref, "title": obj.name or GAME_NAMES[kind], "scores": [], "phase": None}
        if session is None:
            info["why"] = "" if kind == "dodge" else "You need other players for this one: host or join a game."
            info["alone"] = kind == "dodge"
        elif not session.server_has("rp"):
            info["why"] = "This server's version doesn't have games at signs."
        else:
            info["waiting"] = True
            self.send("look", room=ow.room.id, sign=ref)
        self.show_sign(info)

    def show_sign(self, info):
        self.sign = info
        kind = info["game"]
        menu = self.menu
        menu.items = []
        title = str(info.get("title") or GAME_NAMES[kind])[:30]
        menu.add(Label(title, self.font))
        if title != GAME_NAMES[kind]:
            menu.add(Label(GAME_NAMES[kind], self.small, color=GREY, padding=2))
        text = TextBlock(self.small, 760, lines=4)
        text.set_lines([(ABOUT[kind], WHITE)])
        menu.add(text)
        scores = [s for s in info.get("scores") or [] if isinstance(s, dict)][:6]
        if scores:
            board = TextBlock(self.small, 600, lines=len(scores) + 1)
            lines = [("Winners", YELLOW)]
            for n, s in enumerate(scores):
                wins, best = s.get("wins", 0), s.get("best", 0)
                about = [f"{wins} win{'s' if wins != 1 else ''}"] if wins else []
                if best and kind == "dodge":
                    about.append(f"best {clock_text(best)}")
                lines.append((f"{n + 1}. {str(s.get('name', '?'))[:20]}  -  {', '.join(about)}", WHITE))
            board.set_lines(lines)
            menu.add(board)
        lobby = self.lobby if self.lobby is not None and self.lobby["sign"] == info["sign"] else None
        names = (lobby or info).get("names") or []
        self.count_label = None
        if info.get("phase") == "signup" or lobby is not None:
            self.count_label = Label(self._count_text(names), self.small, color=GREEN)
            menu.add(self.count_label)
        elif info.get("phase"):
            menu.add(Label(fit_line(self.small, "One is going on right now: " + ", ".join(names), names, 900), self.small, color=GREY))
        elif info.get("why"):
            menu.add(Label(info["why"], self.small, color=GREY))
        buttons = []
        where = {"room": info["room"], "sign": info["sign"]}
        if lobby is not None:
            if lobby.get("starter") == self.you:
                buttons.append(Button("Start now", self.font, (0, 0), lambda: self.send("go", **where)))
            buttons.append(Button("Leave it", self.font, (0, 0), lambda: self.send("leave", **where)))
        elif info.get("alone"):
            buttons.append(Button("Try it alone", self.font, (0, 0), self.practice))
        elif not info.get("why") and not info.get("waiting"):
            if info.get("phase") == "signup":
                buttons.append(Button("Join", self.font, (0, 0), lambda: self.send("join", **where)))
            elif not info.get("phase"):
                buttons.append(Button("Start one", self.font, (0, 0), lambda: self.send("start", **where)))
        buttons.append(Button("Close", self.font, (0, 0), self.hooks.close_menu))
        menu.add(Row(buttons, spacing=50), space_before=6)
        if menu.visible:
            menu.layout()
        else:
            self.hooks.close_menu()
            menu.open()

    def _count_text(self, names):
        left = math.ceil(max(0.0, self.until - self.time)) if self.lobby is not None else \
            math.ceil(max(0.0, self.sign.get("until", 0) - self.time)) if self.sign else 0
        names = [str(n)[:20] for n in names]
        return fit_line(self.small, f"Starts in {left}.  In: {', '.join(names)}", names, 1000)

    # --- What the server says ---

    def message(self, m):
        do = m.get("do")
        act = getattr(self, f"_on_{do}", None) if isinstance(do, str) and do.isidentifier() else None
        if act is not None:
            act(m)

    def _on_sign(self, m):
        if self.menu.visible and self.sign is not None and m.get("sign") == self.sign["sign"] and m.get("game") in GAME_NAMES:
            m = dict(m, until=self.time + (m.get("left") or 0))
            self.show_sign(m)

    def _on_lobby(self, m):
        if m.get("game") not in GAME_NAMES:
            return
        self.lobby = m
        self.until = self.time + float(m.get("left") or 0)
        if self.menu.visible and self.sign is not None:
            self.show_sign(dict(self.sign, why="", waiting=False))
        if m.get("note"):
            self.hooks.toast(str(m["note"])[:120])

    def _on_off(self, m):
        started, was = self.game is not None, self.lobby is not None
        self.lobby = None
        if started:
            self.stop()
        why = str(m.get("why") or "")[:160]
        if self.menu.visible and self.sign is not None:
            self.show_sign(dict(self.sign, why=why, phase=None, waiting=False))
        elif why or was:
            self.hooks.toast(why or "It won't start.")

    def _on_begin(self, m):
        game = m.get("game")
        if game not in GAME_NAMES:
            return
        if self.menu.visible:
            self.hooks.close_menu()
        self.lobby, self.sign, self.results = None, None, None
        self.free_room()
        self.game, self.phase = game, "ready"
        self.hooks.overworld().playing = game != "dodge"
        self.until = self.time + float(m.get("in") or 0)
        people = [p for p in m.get("players") or [] if isinstance(p, dict)]
        self.names = {p.get("id"): str(p.get("name", "?"))[:20] for p in people}
        self.alive = set(self.names)
        if game == "dodge":
            self.start_contest(int(m.get("seed") or 1), m.get("picks") or [], people, self.until - self.time)
        elif game == "chairs":
            self.say("Musical chairs! Keep walking while the music plays.", YELLOW, 4)
        else:
            self.seekers = set(m.get("seekers") or [])
            self.hide_for, self.seek_for = float(m.get("hide_for") or 30), float(m.get("seek_for") or 240)
            self.props = [p for p in m.get("props") or [] if isinstance(p, str)]
            self.hidden = len(self.names) - len(self.seekers)
            self.until += self.hide_for
            self.phase = "hiding"
            if self.you in self.seekers:
                self.hooks.overworld().held = True
            else:
                who = " and ".join(self.names.get(s, "?") for s in self.seekers)
                self.say(f"Hide! {who} {'is' if len(self.seekers) == 1 else 'are'} counting.", YELLOW, 5)

    def _on_over(self, m):
        """Who won."""
        winners = [w for w in m.get("winners") or [] if isinstance(w, dict)]
        mine = any(w.get("id") == self.you for w in winners)
        names = " and ".join(str(w.get("name", "?"))[:20] for w in winners[:3])
        if self.contest is not None:
            self.results = {"winners": winners, "mine": mine, "until": self.time + RESULTS_FOR,
                            "rows": [r for r in m.get("results") or [] if isinstance(r, dict)][:8]}
            return
        text = "You won!" if mine else f"{names} won!" if names else "It's over."
        last, how = m.get("last"), m.get("how") if winners else None
        if how == "found":     # (hide and seek: whoever counted won, and maybe who hid the longest)
            seekers = " and ".join(str(w.get("name", "?"))[:20] for w in winners if w.get("id") != last)
            longest = next((str(w.get("name", "?"))[:20] for w in winners if w.get("id") == last), None)
            if mine:
                text = "You won! You hid the longest." if last == self.you else "You won! Everyone's been found."
            elif seekers:
                text = f"{seekers} won: everyone's been found!" + (f" {longest} hid the longest and wins too." if longest else "")
            else:
                text = f"{longest} hid the longest and won!"
        elif how == "time":
            text = "You won! They didn't find you." if mine else f"{names} won: still hidden!"
        self.stop()
        self.say(text, YELLOW if mine else WHITE, 6)

    def _on_won(self, m):
        flag = m.get("flag")
        if isinstance(flag, str) and flag:
            self.hooks.won(flag)

    def stop(self):
        """Out of the game: back to the room as it was."""
        music, self.game = self.game == "chairs", None
        self.phase, self.contest, self.results = "", None, None
        self.seated, self.look, self.spot = False, None, None
        if self.looks.visible:
            self.hooks.close_menu()
        self.free_room()
        if music:
            self.hooks.rejoin_music()

    # --- The dodge contest ---

    def practice(self):
        self.hooks.close_menu()
        self.sign = None
        self.game, self.phase = "dodge", "ready"
        self.names, self.alive = {0: "You"}, {0}
        self.until = self.time + 2.5
        ow = self.hooks.overworld()
        self.start_contest(random.randrange(1, 2 ** 31), [], [{"id": 0, "name": "You"}], 2.5)
        ow.player.walking = False

    def start_contest(self, seed, picks, people, wait):
        book = PatternBook(self.hooks.overworld().world.root)
        found = [book.get(p) for p in picks if isinstance(p, str)]
        self.contest = contestlib.Contest(seed, [p for p in found if p is not None], center=BOX_CENTER)
        self.begins = time.perf_counter() + wait
        self.hearts = {p.get("id"): {"name": self.names.get(p.get("id"), "?"), "soul": p.get("soul") or "red", "at": None,
                                     "x": 0.5, "y": 0.5, "lives": contestlib.LIVES, "out": None}
                       for p in people}
        self.pops, self.sent, self.flash = [], 0.0, 0.0
        self.hooks.overworld().player.walking = False

    def _on_hearts(self, m):
        if self.contest is None or not isinstance(m.get("at"), dict):
            return
        for key, spot in m["at"].items():
            heart: Any = self.hearts.get(int(key)) if key.isdigit() else None
            if heart is not None and isinstance(spot, list) and len(spot) == 3:
                heart["at"], heart["lives"] = (float(spot[0]), float(spot[1])), int(spot[2])

    def _on_gone(self, m):
        contest: Any = self.contest
        heart: Any = self.hearts.get(m.get("id")) if contest else None
        if heart is None:
            return
        heart["out"], heart["lives"] = float(m.get("secs") or 0), 0
        self.alive.discard(m.get("id"))
        if m.get("id") != self.you:
            self.pops.append([*contest.spot(heart["x"], heart["y"]), heart["soul"], 0.0])
            self.sfx("break")

    def contest_event(self, evt):
        if evt.type != pygame.KEYDOWN:
            return
        if self.results is not None:
            if evt.key in Z_KEYS or evt.key == pygame.K_ESCAPE:
                self.stop()
        elif evt.key == pygame.K_ESCAPE:
            if self.time - self.leaving_at < 3 or self.hooks.session() is None:
                self.send("leave", room="", sign="")
                self.stop()
            else:
                self.leaving_at = self.time
                self.say("Press Esc again to leave the contest.", GREY, 3)

    def contest_update(self, dt, keys):
        c, now = self.contest, time.perf_counter()
        self.time = self.time + dt
        for pop in self.pops:
            pop[3] += dt
        self.pops = [p for p in self.pops if p[3] < 0.8]
        self.flash = max(0.0, self.flash - dt)
        if self.results is not None and self.time > self.results["until"]:
            self.stop()
            return
        if now < self.begins:
            return
        self.phase = "on"
        move = (any(keys[k] for k in RIGHT_KEYS) - any(keys[k] for k in LEFT_KEYS),
                any(keys[k] for k in DOWN_KEYS) - any(keys[k] for k in UP_KEYS))
        # Everyone's bullets keep the same time: a game that was held up catches up
        behind = min(0.5, now - self.begins - c.time)
        was_out = c.out
        while behind > 1 / 120:
            if c.update(min(behind, 1 / 30), move):
                self.sfx("hurt")
                self.flash = 0.25
            behind -= 1 / 30
        me: Any = self.hearts.get(self.you)
        if me is not None:
            me["x"], me["y"] = c.where()
            me["lives"] = max(0, c.lives)
        heart: Any
        for key, heart in self.hearts.items():   # (the others glide between what was sent)
            if key != self.you and heart["at"] is not None:
                k = min(1.0, dt * 12)
                heart["x"] += (heart["at"][0] - heart["x"]) * k
                heart["y"] += (heart["at"][1] - heart["y"]) * k
        if c.out and not was_out:
            self.sfx("break")
            self.pops.append([c.soul.x, c.soul.y, self.hooks.soul(), 0.0])
            if me is not None:
                me["out"] = c.time
            self.send("out", secs=round(c.time, 2))
            if self.hooks.session() is None:
                self.results = {"winners": [], "mine": False, "until": self.time + 60, "rows": [{"id": 0, "name": "You", "t": c.time}]}
        elif not c.out and self.time - self.sent >= SEND_EVERY and self.hooks.session() is not None:
            self.sent = self.time
            x, y = c.where()
            self.send("at", x=x, y=y, lives=max(1, c.lives))
        return

    def contest_draw(self, screen):
        c, now = self.contest, time.perf_counter()
        screen.fill((0, 0, 0))
        left, top, width, height = c.wave.box
        self._text(screen, "Dodge contest", (self.size[0] // 2, 34), WHITE, self.font)
        started = now >= self.begins
        self._text(screen, f"{clock_text(c.time)}   Round {c.round + 1}" if started else "Get ready!", (self.size[0] // 2, 74), YELLOW)
        pygame.draw.rect(screen, (0, 0, 0), (left, top, width, height))
        pygame.draw.rect(screen, RED if self.flash > 0 else WHITE, (left - 4, top - 4, width + 8, height + 8), width=4)
        old = screen.get_clip()
        screen.set_clip(pygame.Rect(left, top, width, height))
        faded = pygame.Surface((40, 40), pygame.SRCALPHA)
        for key, heart in self.hearts.items():   # everyone else's: faded, under the bullets
            if key == self.you or heart["out"] is not None or heart["at"] is None:
                continue
            faded.fill((0, 0, 0, 0))
            souldraw.draw_soul(faded, 20, 20, heart["soul"])
            faded.set_alpha(110)
            x, y = c.spot(heart["x"], heart["y"])
            screen.blit(faded, (round(x) - 20, round(y) - 20))
        for b in c.wave.bullets:
            souldraw.draw_bullet(screen, b)
        soul = c.soul
        if not c.out and (soul.invincible <= 0 or int(soul.invincible * 12) % 2 == 0):
            souldraw.draw_soul(screen, soul.x, soul.y, self.hooks.soul(), flip=self.hooks.flip())
        screen.set_clip(old)
        for x, y, colour, age in self.pops:
            rgb = soulstates.rgb(colour)
            for i in range(8):
                a, d = math.tau * i / 8 + 0.3, 60 * age
                r = max(1, round(4 * (1 - age / 0.8)))
                pygame.draw.rect(screen, rgb, (round(x + math.cos(a) * d) - r, round(y + math.sin(a) * d + 60 * age * age) - r, 2 * r, 2 * r))
        if not started:
            self._text(screen, str(math.ceil(self.begins - now)), (left + width // 2, top + height // 2 - 24), YELLOW, self.font)
        rows = sorted(self.hearts.items(), key=lambda one: (one[1]["out"] is not None, -(one[1]["out"] or 0), one[1]["name"].lower()))
        for n, (key, heart) in enumerate(rows[:12]):   # who's still in, with their lives
            y = top + n * 30
            out = heart["out"] is not None
            name = short_name(self.small, heart["name"], 170)
            self._text(screen, name, (left - 230, y), GREY if out else YELLOW if key == self.you else WHITE, left=True)
            if out:
                self._text(screen, clock_text(heart["out"]), (left - 40, y), GREY)
            else:
                for i in range(heart["lives"]):
                    souldraw.draw_soul(screen, left - 60 + i * 18, y + 13, heart["soul"], size=0.6)
        if self.results is not None:
            self._draw_results(screen)
        elif c.out:
            self._text(screen, f"You lasted {clock_text(c.time if self.hearts.get(self.you, {}).get('out') is None else self.hearts[self.you]['out'])}. "
                       "Watch the others!", (self.size[0] // 2, top + height + 24), WHITE)
        else:
            self._text(screen, "Move with the arrows or WASD. Blue: stay still. Orange: keep moving.", (self.size[0] // 2, top + height + 24), GREY)
        self._draw_note(screen, 640)

    def _draw_results(self, screen):
        r = self.results
        box = pygame.Rect(0, 0, 520, 130 + 30 * len(r["rows"]))
        box.center = (self.size[0] // 2, BOX_CENTER[1])
        pygame.draw.rect(screen, (0, 0, 0), box)
        pygame.draw.rect(screen, WHITE, box, width=4)
        winners = [str(w.get("name", "?"))[:20] for w in r["winners"][:3]]
        names = " and ".join(winners)
        alone = len(r["rows"]) == 1 and not r["winners"]
        title = "You won!" if r["mine"] else f"{names} won!" if names else \
            f"You lasted {clock_text(r['rows'][0].get('t') or 0)}!" if alone else "It's over."
        self._text(screen, fit_line(self.font, title, winners, box.width - 40), (box.centerx, box.y + 18), YELLOW, self.font)
        for n, row in enumerate([] if alone else r["rows"]):
            self._text(screen, f"{n + 1}. {str(row.get('name', '?'))[:20]}   {clock_text(row.get('t') or 0)}", (box.centerx, box.y + 66 + n * 30),
                       YELLOW if row.get("id") == self.you else WHITE)
        self._text(screen, "Z goes back", (box.centerx, box.bottom - 40), GREY)

    # --- Musical chairs ---

    def _on_music(self, m):
        ow = self.hooks.overworld()
        self.phase, self.seated, self.taken = "music", False, set()
        self.seats = [s for s in m.get("seats") or [] if isinstance(s, str)]
        self.alive = set(m.get("alive") or self.alive)
        self.still_for = min(60.0, max(0.0, float(m.get("still") or 0)))   # (0: a server from before 19f.3 fix 2)
        self.stood = (*ow.snapshot()[1:3], self.time + 0.3)
        every = {o.properties["ref"] for o in ow.room.talkables if o.cls == "game_seat" and "ref" in o.properties}
        ow.away, ow.held = every - set(self.seats), False
        if ow.player.action == "sit":
            ow.player.action = None
        self.hooks.rejoin_music(always=True)
        if self.you in self.alive:
            self.say(f"Round {m.get('round', 1)}: walk around!", WHITE, 2.5)

    def _on_stop(self, m):
        self.phase = "stop"
        self.audio.stop_music()
        if self.you in self.alive:
            slow = self.you in (m.get("slow") or [])
            self.say("Too close to a seat: wait a moment, then Z!" if slow else "SIT DOWN! (Z)", RED if slow else YELLOW, 2.5)

    def _on_seated(self, m):
        self.taken.add(m.get("seat"))
        ow = self.hooks.overworld()
        if m.get("id") == self.you:
            self.seated, ow.held = True, True
            ow.sit_on(m.get("seat"))
            self.sfx("click")
            self.say("You've got a seat!", GREEN, 2)

    def _on_early(self, m):
        if m.get("taken"):
            self.say("That one's taken!", RED, 1.2)

    def _on_round(self, m):
        out = set(m.get("out") or [])
        self.alive -= out
        self.phase = "between"
        ow, still = self.hooks.overworld(), bool(m.get("still"))
        if self.you in out:
            ow.held = False
            self.sfx("hurt")
            self.say("You stood still for too long: you're out!" if still else "No seat left: you're out!", RED, 4)
        elif out:
            self.say(f"{' and '.join(self.names.get(i, '?') for i in sorted(out))} "
                     f"{'stood still for too long and ' if still else ''}{'is' if len(out) == 1 else 'are'} out. "
                     f"{m.get('left', 0)} left.", WHITE, 3)

    @property
    def stopped(self):
        """Seconds you have left to take a step while the music plays, or None: you're
        walking, or it doesn't matter now. The server keeps its own time (games.py)."""
        if self.game != "chairs" or self.phase != "music" or not self.still_for or self.you not in self.alive:
            return None
        still = self.time - self.stood[2]
        return max(0.0, self.still_for - still) if still > 0.15 else None

    def use_seat(self, _seat):
        """Z on a seat, by itself: only the game says who may while it's on."""
        return self.game == "chairs" and self.you in self.alive

    def _nearest(self, refs, reach=NEAR):
        ow = self.hooks.overworld()
        best = None
        for ref in refs:
            spot = ow.thing_spot(ref)
            if spot is not None:
                away = math.hypot(spot[0] - ow.player.x, spot[1] - ow.player.y)
                if away <= reach and (best is None or away < best[0]):
                    best = (away, ref)
        return best[1] if best else None

    # --- Hide and seek ---

    def _on_seek(self, m):
        self.phase = "seeking"
        self.until = self.time + float(m.get("left") or 0)
        self.hidden = int(m.get("hidden") or self.hidden)
        if self.you in self.seekers:
            self.hooks.overworld().held = False
            self.say("Ready or not, here you come! Z looks in front of you.", YELLOW, 4)
        else:
            self.say("They're coming!", RED, 3)

    def _on_hidden(self, m):
        """You're in a spot, out of it, or look like something."""
        ow = self.hooks.overworld()
        self.spot, self.look = m.get("spot"), m.get("look")
        ow.player.in_spot = self.spot is not None
        ow.held = self.spot is not None
        ow.player.mask = ow.world.sheet(self.look)[0] if self.look else None
        ow.burst("dust", ow.player.x, ow.player.y)

    def _on_nothing(self, m):
        self.say(str(m.get("why") or "Nobody here.")[:80], GREY, 1.2)

    def _on_found(self, m):
        who, by = m.get("id"), m.get("by")
        self.seekers.add(who)
        self.hidden = int(m.get("left") or 0)
        self.sfx("hurt" if who == self.you else "click")
        if who == self.you:
            self.free_room()
            self.hooks.overworld().playing = True
            self.look = self.spot = None
            if self.looks.visible:
                self.hooks.close_menu()
            self.say(f"{self.names.get(by, 'Someone')} found you! Now you seek too.", RED, 5)
        else:
            self.say(f"{self.names.get(by, 'Someone')} found {self.names.get(who, 'someone')}! {self.hidden} still hidden.", WHITE, 4)

    def spots_here(self):
        ow = self.hooks.overworld()
        return [o.properties["ref"] for o in ow.room.talkables if o.cls == "game_spot" and "ref" in o.properties and ow.present(o)]

    def open_looks(self):
        """As an object: the game's own, and this room's decorations."""
        ow = self.hooks.overworld()
        found = list(self.props)
        for obj, _sheet in ow.room.npcs:
            look = obj.properties.get("sprite")
            if obj.layer == "placed" and not obj.properties.get("dialogue") and isinstance(look, str) and look not in found \
                    and not obj.properties.get("ref") and obj.cls == "":
                found.append(look)
        self.looks.items = []
        self.looks.add(Label("Look like...", self.font))
        buttons = [Button(name.replace("_", " ").title()[:16], self.font, (0, 0), lambda n=name: self.wear(n)) for name in found[:16]]
        buttons.append(Button("Yourself", self.font, (0, 0), lambda: self.wear(None), text_color=GREY))
        for i in range(0, len(buttons), 4):
            self.looks.add(Row(buttons[i:i + 4], spacing=30))
        self.looks.add(Label("Others see that, with no name over it. Stay still!", self.small, color=GREY))
        self.hooks.close_menu()
        self.looks.open()

    def wear(self, look):
        self.hooks.close_menu()
        self.send("as", look=look)

    # --- In the world ---

    def event(self, evt):
        """A key in the room while a game's on. True if it was used."""
        if evt.type != pygame.KEYDOWN or self.game not in ("chairs", "hide"):
            return False
        if self.game == "chairs":
            if evt.key in Z_KEYS and self.you in self.alive:
                if self.phase == "stop" and not self.seated:
                    seat = self._nearest([s for s in self.seats if s not in self.taken], reach=56)
                    if seat is not None:
                        self.send("sit", seat=seat)
                return True
            return False
        hiding = self.you not in self.seekers
        if evt.key in Z_KEYS:
            if not hiding:
                if self.phase == "seeking":
                    self.send("check")
            elif self.spot is not None:
                self.send("spot", spot=None)
            else:
                spot = self._nearest(self.spots_here(), reach=40)
                if spot is not None:
                    self.send("spot", spot=spot)
            return True
        if evt.key == LOOK_KEY and hiding and self.spot is None:
            self.open_looks()
            return True
        return False

    def update(self, dt):
        self.time += dt
        if self.game == "chairs" and self.phase == "music":
            at = self.hooks.overworld().snapshot()[1:3]
            if at != self.stood[:2]:
                self.stood = (*at, self.time)
        if self.menu.visible and getattr(self, "count_label", None) is not None and self.sign is not None:
            names = (self.lobby or self.sign).get("names") or []
            self.count_label.set_text(self._count_text(names))

    def _text(self, screen, text, at, color=WHITE, font=None, left=False):
        image = (font or self.small).render(text, True, color)
        x = at[0] if left else at[0] - image.get_width() // 2
        screen.blit(image, (round(x), round(at[1])))

    def _bar(self, screen, lines, y=14):
        """Lines at the top of the screen on a dark band."""
        height = 8 + 30 * len(lines)
        lines = [(fit_text(self.small, text, self.size[0] - 80), color) for text, color in lines]
        widest: int = max(self.small.size(text)[0] for text, _c in lines)
        width = widest + 40
        band = pygame.Surface((width, height), pygame.SRCALPHA)
        band.fill((0, 0, 0, 170))
        screen.blit(band, ((self.size[0] - width) // 2, y))
        for n, (text, color) in enumerate(lines):
            self._text(screen, text, (self.size[0] // 2, y + 5 + n * 30), color)

    def _draw_note(self, screen, y=150):
        if self.note is None:
            return
        text, color, until = self.note
        if self.time > until:
            self.note = None
            return
        width = self.font.size(text)[0] + 40
        band = pygame.Surface((min(width, self.size[0]), 52), pygame.SRCALPHA)
        band.fill((0, 0, 0, 190))
        screen.blit(band, ((self.size[0] - band.get_width()) // 2, y - 8))
        self._text(screen, fit_text(self.font, text, self.size[0] - 40), (self.size[0] // 2, y), color, self.font)

    def draw(self, screen):
        """Over the room."""
        left = max(0.0, self.until - self.time)
        if self.lobby is not None and not self.menu.visible:
            names = [str(n)[:20] for n in self.lobby.get("names") or []]
            words = f"{GAME_NAMES[self.lobby['game']]} starts in {math.ceil(left)}  -  {', '.join(names)}"
            self._bar(screen, [(fit_line(self.small, words, names, 900), GREEN)])
        elif self.game == "hide":
            self._draw_hide(screen, left)
        elif self.game == "chairs":
            words = {"ready": f"Musical chairs in {math.ceil(left)}", "music": "The music is playing: keep walking",
                     "stop": "Find a seat! (Z)", "between": "The next round is coming"}.get(self.phase, "")
            if self.you not in self.alive:
                words = "You're out: watch how it ends"
            left = self.stopped
            if left is not None:
                words = "Keep walking, or you're out!"
            self._bar(screen, [(f"{words}  -  {len(self.alive)} left", RED if left is not None else YELLOW if self.phase == "stop" else WHITE)])
            if left is not None:
                self._draw_stopped(screen, left)
        self._draw_note(screen)

    def _draw_stopped(self, screen, left):
        """The seconds you have left, over your head, and a line that runs out."""
        x, top = self.hooks.overworld().heads(self.you)[self.you]
        color = RED if left <= 1 else YELLOW
        box = pygame.Surface((56, 58), pygame.SRCALPHA)
        box.fill((0, 0, 0, 200))
        at = (round(x) - 28, max(64, round(top) - 60))   # (clear of the line at the top)
        screen.blit(box, at)
        self._text(screen, str(math.ceil(left)), (at[0] + 28, at[1] + 6), color, self.font)
        pygame.draw.rect(screen, color, (at[0] + 6, at[1] + 48, max(1, round(44 * left / self.still_for)), 4))

    def _draw_hide(self, screen, left):
        if self.you in self.seekers:
            if self.phase == "hiding":   # counting, with your eyes shut
                screen.fill((0, 0, 0))
                self._text(screen, "You're the seeker! Count while the others hide.", (self.size[0] // 2, 280), WHITE, self.font)
                self._text(screen, str(math.ceil(left)), (self.size[0] // 2, 340), YELLOW, self.font)
                return
            self._bar(screen, [(f"Seeking: {self.hidden} still hidden  -  {clock_text(left)}", YELLOW), ("Z: look in front of you", GREY)])
            return
        what = f"Hide! {math.ceil(left)}" if self.phase == "hiding" else f"Stay hidden  -  {clock_text(left)}"
        tip = "Z: out of the hiding spot" if self.spot is not None else \
            "Q: look like an object   Z: into a hiding spot" + ("   (you're in disguise)" if self.look else "")
        self._bar(screen, [(what, YELLOW if self.phase == "hiding" else WHITE), (tip, GREY)])
        if self.spot is None:   # a Z over the hiding spots near you
            ow = self.hooks.overworld()
            near = self._nearest(self.spots_here(), reach=40)
            if near is not None:
                x, y, _facing = ow.thing_spot(near)
                cam_x, cam_y = ow.camera
                self._text(screen, "[Z]", ((x - cam_x) * ZOOM, (y - 34 - cam_y) * ZOOM), YELLOW)
