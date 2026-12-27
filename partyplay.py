"""(20a) Your side of a party (the server's is parties.py): walking behind the leader, going
through doors with them, and the talks and cutscenes the whole party is in.

    play = PartyPlay(toast, small_font, free)       # main.py makes one
    play.attach(session, overworld) / play.detach() # into a world on a server, and out of it
    play.handle(message)                            # {"t": "party", ...} from the server
    play.update(dt)                                 # every frame on a server
    play.draw(screen)                               # over the text box: who wants what

    play.party, .me, .leads, .following, .mode      what the PARTY tab shows (charmenu.py)
    play.follow(on), play.send(action, ...)         what its buttons do
    play.gather(start)                              a battle: the party comes in at the start

The overworld has it as .party while you're in one, and asks it:
    walk(dt, keys)           behind the leader: True if it moved you (a walk key steps out)
    ask_leader(key, go)      something for the whole party: the leader's game runs it; go()
                             runs it here if they can't
    begin(args, done), step(name, args), page(...), script_ended()    a script running here

A shared talk runs in one game. The others get each page, choice and camera move as it
happens ({"k": ...} in parties.py's "step"):
    page {n, text, face, voice, choices}    close {}      the text box
    do {name, args}      the camera, a fade, a flash, a shake, a sound, music, an effect...
    flag {do, flag, value / amount}   once {key}          what the story remembers (applied at
                         once, if it's a flag the world's own scripts use)
    heal {amount}        spots {spots, facing}      alone {}    only the one running it is shown
What they show is checked like a world's own script (events.ScriptReader).

Choices: with the mode "leader" (Authoritative) whoever runs it picks, and sees beside each
choice who wants it. With "vote" (Democratic) everyone picks one, and the most votes win: once
all have, or VOTE_TIME after the first. A tie goes to the leader's.
"""
import math
import re
import time
from typing import Any

import pygame

from events import Page, ScriptReader, walk
from overworld import DOWN_KEYS, LEFT_KEYS, RIGHT_KEYS, RUN_SPEED, TEXTBOX_TOP_BELOW, UP_KEYS, WALK_SPEED, ZOOM
from sprites import FACINGS
from ui import first_word

SPACING = 24              # room pixels between two in the line
FASTEST = RUN_SPEED * 1.5  # catching up (running diagonally is this quick too)
TOO_FAR = 170             # further from the leader than this: straight to them
STILL = 0.12              # standing this long before the walking stops (the leader's steps come in jumps)
VOTE_TIME = 20.0
ANSWER_TIME = 1.5         # seconds to wait for the leader's game, or the server
GATHER_TIME = 1.0         # ...and for the party's games when a battle starts
VITALS_EVERY = 0.5
SHOWN = ("camera", "fade", "flash", "shake", "sound", "music", "effect", "transition", "turn", "animate")
CLOSES = ("move", "wait", "warp", "battle", "shop", "travel", "game", "camera", "fade", "transition")
YELLOW, WHITE, GREY = (255, 255, 0), (255, 255, 255), (150, 150, 150)
MODE_NAMES = {"leader": "Authoritative", "vote": "Democratic"}

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Watch:
    """A shared talk running in someone else's game. It takes the place of the overworld's
    ScriptRunner, so you stand still and the keys go to the text box."""

    def __init__(self, play, runs):
        self.play, self.runs = play, runs
        self.queue = []
        self.started = self.finished = self.moved_on = False

    def update(self, _dt):
        self.play.watch_on()

    def cancel(self):
        self.finished = True


class PartyPlay:
    party: Any                # the party as the server has it, or None
    trail: Any                # spots from you to the leader, or None: start over
    still: float
    come: Any                 # (room, x, y, facing) the leader went to
    stepped_out: float
    vitals: Any
    vitals_at: float
    wanting: Any              # [go, until]: waiting for the leader's game
    starting: Any             # [args, done, until]: waiting to hear who's in the talk
    sharing: Any              # the ids in the talk this game runs, or None
    timers: list              # [seconds left, what then]
    page_open: bool
    spotted: bool
    is_alone: bool
    once: Any                 # the trigger that set this script off, if it's a one-time one
    watch: Any                # the Watch of someone else's talk, or None
    n: int                    # the page on screen
    labels: list
    votes: dict
    vote_until: Any
    gathering: Any            # a battle waiting for the party's games

    def __init__(self, toast, small_font, free=lambda: True):
        """toast: a ui.Toast. free(): could a talk start in this game right now?"""
        self.toast, self.small, self.free = toast, small_font, free
        self.session: Any = None
        self.ow: Any = None
        self.time = 0.0
        self.told_out = False     # said once how to follow again
        self._forget()

    def _forget(self):
        self.party = self.trail = self.come = self.vitals = None
        self.still = self.vitals_at = 0.0
        self.stepped_out = -10.0
        self.wanting = self.starting = self.sharing = self.gathering = None
        self.timers = []
        self.page_open = self.spotted = self.is_alone = False
        self.once = self.watch = None
        self.n = 0
        self.labels, self.votes, self.vote_until = [], {}, None

    # --- What main.py calls ---

    def attach(self, session, overworld):
        self._forget()
        self.session, self.ow = session, overworld

    def detach(self):
        if self.ow is not None:
            self.ow.party = None
            self.ow.unseen = set()
        self._forget()
        self.session = self.ow = None

    @property
    def me(self) -> Any:
        return self._member(self.session.you) if self.party is not None else None

    def _member(self, pid) -> Any:
        return next((m for m in self.party["members"] if m["id"] == pid), None) if self.party is not None else None

    @property
    def leads(self):
        return self.party is not None and self.party["leader"] == self.session.you

    @property
    def following(self):
        me = self.me
        return me is not None and me["following"] and not self.leads

    @property
    def mode(self):
        return self.party["mode"] if self.party is not None else "leader"

    def name(self, pid):
        member = self._member(pid)
        return member["name"] if member is not None else "?"

    def send(self, action, **fields):
        if self.session is not None:
            self.session.send_party(action, **fields)

    def follow(self, on):
        self.stepped_out = -10.0 if on else self.time
        self.trail = None
        if not on and self.me is not None:
            self.me["following"] = False
            self.ow.leave_line()
        self.send("follow", on=bool(on))

    def handle(self, message):
        action = message.get("do")
        if action == "state":
            self._state(message.get("party"))
        elif action in ("note", "refused"):
            self.toast.show(str(message.get("text") or message.get("why") or "")[:200])
        elif action == "come" and self.party is not None:
            spot = message.get("x"), message.get("y")
            if isinstance(message.get("room"), str) and all(_is_number(v) for v in spot):
                self.come = (message["room"], float(spot[0]), float(spot[1]),
                             message.get("facing") if message.get("facing") in FACINGS else "down")
        elif action == "want":
            can = message.get("room") == self.ow.room.id and self.free() and self.watch is None \
                and self.ow.talk_for_party(message.get("thing"))
            self.send("take", to=message.get("from"), ok=bool(can))
        elif action == "take" and self.wanting is not None:
            go, self.wanting = self.wanting[0], None
            if message.get("ok") is not True:
                go()
        elif action == "with" and self.starting is not None:
            args, done, _until = self.starting
            self.starting = None
            self._with([i for i in message.get("ids") or [] if type(i) is int], args, done)
        elif action == "begin":
            self.wanting = None
            self.watch = Watch(self, message.get("from"))
        elif action == "step" and self.watch is not None and isinstance(message.get("data"), dict):
            self._hear(message["data"])
        elif action == "vote":
            self._voted(message.get("from"), message.get("n"), message.get("pick"))
        elif action == "end" and self.watch is not None:
            self.watch.queue.append({"k": "end"})
        elif action == "gone" and self.sharing is not None:
            self.sharing = [i for i in self.sharing if i != message.get("id")]
            self.votes.pop(message.get("id"), None)

    def _state(self, party):
        """The party as the server has it, or None."""
        checked: Any = None
        if isinstance(party, dict) and isinstance(party.get("members"), list):
            members = [{"id": m["id"], "name": str(m.get("name") or "?")[:20], "following": m.get("following") is True,
                        "place": m["place"] if type(m.get("place")) is int else 0,
                        **{k: m[k] if type(m.get(k)) is int else 0 for k in ("lv", "hp", "max_hp")},
                        "crew": [{"id": c["id"], "reserve": c.get("reserve") is True,   # (20b) their companions
                                  **{k: c[k] if type(c.get(k)) is int else 0 for k in ("lv", "hp", "max_hp")}}
                                 for c in (m["crew"][:12] if isinstance(m.get("crew"), list) else ())
                                 if isinstance(c, dict) and isinstance(c.get("id"), str)]}
                       for m in party["members"][:8] if isinstance(m, dict) and type(m.get("id")) is int]
            if any(m["id"] == self.session.you for m in members):
                checked = {"leader": party.get("leader"), "mode": "vote" if party.get("mode") == "vote" else "leader",
                           "members": members,   # (20b: "slots": the companions who come along)
                           "slots": [s for s in (party["slots"][:8] if isinstance(party.get("slots"), list) else ())
                                     if isinstance(s, list) and len(s) == 2 and type(s[0]) is int and isinstance(s[1], str)]}
        was = self.following, self.party["leader"] if self.party is not None else None
        self.party = checked
        if checked is None:
            self.come = self.wanting = None
            self.vitals = None
            if self.sharing is None and self.watch is None and self.starting is None:
                self.ow.party = None
                self.ow.unseen = set()
            return
        self.ow.party = self
        if self.time - self.stepped_out < 1.0 and self.me is not None:
            self.me["following"] = False   # (this was on its way when you stepped out)
        if was != (self.following, checked["leader"]):
            self.trail = None
        if was[0] and not self.following and self.watch is None:
            self.come = None   # (20.5b: out of the line, so not through its door either)

    def update(self, dt):
        """Every frame on a server, also while a menu is open or a battle is on."""
        self.time += dt
        if self.session is None or self.ow is None:
            return
        self._send_vitals()
        for timer in list(self.timers):
            timer[0] -= dt
            if timer[0] <= 0:
                self.timers.remove(timer)
                timer[1]()
        if self.wanting is not None and self.time > self.wanting[1]:
            go, self.wanting = self.wanting[0], None
            go()
        if self.starting is not None and self.time > self.starting[2]:
            args, done, _until = self.starting
            self.starting = None
            self._with([], args, done)
        if self.vote_until is not None and self.time >= self.vote_until:
            self._count(late=True)
        if self.gathering is not None and self.time > self.gathering["until"]:
            self._gathered()
        self._go_along()
        watch, ow = self.watch, self.ow
        if watch is not None and not watch.started and not ow.busy and ow.hop is None and not self._elsewhere():
            watch.started = True
            ow.player.walking = False
            ow.runner = watch
            self._look_at(watch.runs)
        if watch is not None and watch.started and ow.runner is not watch:   # (a Game Over stopped it)
            self._watch_over()

    def _send_vitals(self):
        if self.party is None or self.time < self.vitals_at:
            return
        state = self.ow.state
        now = tuple(int(state.stat(k)) if k == "lv" else int(state.stats[k]) for k in ("lv", "hp", "max_hp"))
        if now != self.vitals:
            self.vitals, self.vitals_at = now, self.time + VITALS_EVERY
            self.send("vitals", lv=now[0], hp=now[1], max_hp=now[2])

    # --- Walking behind the leader ---

    def _elsewhere(self):
        """On the way to another room, or about to be."""
        return self.come is not None or self.ow.transition is not None

    def comes_along(self):
        """Whether you came into this room behind the leader (so what it does as you come in is theirs)."""
        return self.following or (self.watch is not None and self.watch.started)

    def arrived(self):
        """In another room now."""
        self.trail = None
        if self.watch is not None:
            self.watch.moved_on = True

    def _go_along(self):
        """Through the door the leader (or a shared cutscene) went through, once you can."""
        ow = self.ow
        if self.come is None or ow.transition is not None or not self.free_to_go():
            return
        room, x, y, facing = self.come
        self.come = None
        if room == ow.room.id:
            return
        if self.following and self.watch is None and ow.on_door is not None \
                and ow.on_door(room, lambda: ow.go_to(room, x, y, facing), lambda: self.follow(False)):   # (20.5c)
            return
        if self.following or self.watch is not None:
            ow.go_to(room, x, y, facing)

    def free_to_go(self):
        ow = self.ow
        return (ow.runner is None or ow.runner is self.watch) and not ow.queue and ow.hop is None and self.free()

    def walk(self, dt, keys):
        """In the line: a step behind the leader. Returns True if you're in it."""
        if self.wanting is not None:   # (waiting for the leader's game: a moment)
            self.ow.player.walking = False
            return True
        if not self.following:
            return False
        ow = self.ow
        if any(keys[k] for group in (LEFT_KEYS, RIGHT_KEYS, UP_KEYS, DOWN_KEYS) for k in group):
            self.follow(False)
            if not self.told_out:
                self.told_out = True
                self.toast.show("Out of the line. Follow in the PARTY tab, or /follow, goes back in.")
            return False
        leader = ow.others.get(self.party["leader"])
        if leader is not None and leader.sheet is not None:
            self._trail_on(leader, dt)
        else:
            ow.player.walking = False
        return True

    def _trail_on(self, leader, dt):
        p, there = self.ow.player, (leader.draw_x, leader.draw_y)
        end = self.trail[-1] if self.trail else (p.x, p.y)
        if math.dist(end, there) > TOO_FAR:   # (they're far off, or were moved there at once)
            self.ow.burst("dust", p.x, p.y, "under")
            p.x, p.y = there
            self.ow.jumped = True
            self.trail = [there]
        elif not self.trail:
            self.trail = [(p.x, p.y), there]
        elif math.dist(end, there) > 0.4:
            self.trail.append(there)
        trail = self.trail
        me = self.me
        behind = SPACING * max(1, me["place"] if me is not None else 1)
        left = sum(math.dist(a, b) for a, b in zip(trail, trail[1:])) - behind
        step = min(left, FASTEST * dt)
        if step > 0.05:
            x0, y0 = p.x, p.y
            while step > 0 and len(trail) > 1:
                (ax, ay), (bx, by) = trail[0], trail[1]
                length = math.dist(trail[0], trail[1])
                if length <= step:
                    step -= length
                    trail.pop(0)
                else:
                    trail[0] = (ax + (bx - ax) * step / length, ay + (by - ay) * step / length)
                    step = 0
            p.x, p.y = trail[0]
            dx, dy = p.x - x0, p.y - y0
            if abs(dx) > abs(dy) * 1.2:
                p.facing = "right" if dx > 0 else "left"
            elif abs(dy) > abs(dx) * 1.2:
                p.facing = "down" if dy > 0 else "up"
            p.running = math.hypot(dx, dy) > (WALK_SPEED + RUN_SPEED) / 2 * dt if dt > 0 else False
            p.walking, p.action = True, None
            self.still = 0.0
        else:
            self.still += dt
            p.walking = p.walking and self.still < STILL
        p.anim = p.anim + dt * (1.5 if p.running else 1.0) if p.walking else 0.0

    # --- Talks for everyone: starting one ---

    def ask_leader(self, key, go):
        """Something for the whole party was started here. True: the leader's game was asked to
        run it (go() runs it here if it can't); False: run it here."""
        if self.leads or self.party is None or self.sharing or self.wanting is not None:
            return self.wanting is not None
        leader = self.ow.others.get(self.party["leader"])
        if leader is None or leader.battle or leader.playing:
            return False
        self.wanting = [go, self.time + ANSWER_TIME]
        self.send("want", room=self.ow.room.id, thing=key)
        return True

    def begin(self, args, done):
        """A script's "party" step."""
        if self.sharing is None and self.party is not None:
            self.starting = [args, done, self.time + ANSWER_TIME]
            self.send("begin")
        else:
            self._spots(args, done)

    def _with(self, ids, args, done):
        self.sharing = ids
        self.page_open = False
        if self.once is not None:
            self._share("once", key=self.once)
        self._spots(args, done)

    def _spots(self, args, done):
        spots = args.get("spots")
        if not spots:
            done()
            return
        self.spotted = True
        self.is_alone = False
        self.ow.unseen = set()
        self._share("spots", spots=[list(s) for s in spots], facing=args.get("facing"), ids=self.sharing or [])
        walks = [math.dist((self.ow.others[pid].x, self.ow.others[pid].y), spot) / WALK_SPEED
                 for pid, spot in zip(self.sharing or [], spots) if pid in self.ow.others]
        if self.ow.companions is not None:   # (20b: what's left over is the companions')
            walks.append(self.ow.companions.take_spots([tuple(s) for s in spots[len(self.sharing or []):]], args.get("facing")))
        if walks:
            self.timers.append([min(4.0, max(walks) + 0.3), done])
        else:
            done()

    # --- ...and running it here ---

    def _share(self, kind, **data):
        if self.sharing:
            self.send("step", data=dict(data, k=kind))

    def step(self, name: str, args: dict):
        """The script is about to do this: the others see it, and what the story remembers is theirs too."""
        if name in ("move", "camera") and not self.spotted and not self.is_alone and self.party is not None:
            self.is_alone = True   # (a cutscene with no spots for the party shows only who it's about)
            self.ow.unseen = {("other", m["id"]) for m in self.party["members"] if m["id"] != self.session.you}
            self._share("alone")
        if not self.sharing:
            return
        action: Any = name
        if name in CLOSES and self.page_open:
            self.page_open = False
            self._share("close")
        if name in ("set", "add", "stamp"):
            self._share("flag", do=name, flag=args["flag"], value=args.get("value", True), amount=args.get("amount", 1))
        elif action == "heal":
            self._share("heal", amount=args.get("amount"))
        elif name in SHOWN and args.get("who") != "player" and args.get("name") != "":
            if action == "effect" and "at" not in args and args.get("on") in (None, "player"):
                x, y = self.ow.player.x, self.ow.player.y - self.ow.player.sprite.size[1] / 2
                args = {"effect": args["effect"], "at": [round(x), round(y)]}
            self._share("do", name=name, args={k: v for k, v in args.items() if k != "wait"})

    def page(self, page, text, labels, done):
        """A page is about to show. Returns (its text, what's called when it's done with, more for TextBox.say)."""
        if not self.sharing:
            return text, done, {}
        self._new_page(labels)
        self.page_open = True
        self._share("page", n=self.n, text=text[:2000], face=page.face, voice=page.voice, choices=labels)
        if not labels:
            return text, done, {}

        def picked(index):
            self.labels, self.votes, self.vote_until = [], {}, None
            done(index)
        return text, picked, {"on_pick": self.pick} if self.mode == "vote" else {}

    def script_ended(self):
        """The script running here is over."""
        if self.sharing is not None:
            self.send("end")
        self.sharing = self.starting = self.once = None
        self.timers = []
        self.page_open = self.spotted = self.is_alone = False
        self.labels, self.votes, self.vote_until = [], {}, None
        self.trail = None
        self.ow.unseen = set()
        if self.party is None:
            self.ow.party = None

    # --- Choices ---

    def _new_page(self, labels):
        self.n += 1
        self.labels, self.votes, self.vote_until = list(labels), {}, None

    @property
    def talkers(self):
        """The ids of everyone in the talk on screen."""
        if self.watch is not None:
            return [m["id"] for m in self.party["members"]] if self.party is not None else []
        return [self.session.you] + list(self.sharing or [])

    def pick(self, index):
        """You want this choice (again: you don't any more)."""
        you = self.session.you
        if self.votes.get(you) == index:
            self.votes.pop(you)
            index = None
        else:
            self.votes[you] = index
        self.send("vote", n=self.n, pick=index)
        self._count()

    def _voted(self, pid, n, pick):
        if n != self.n or pid not in self.talkers or not self.labels:
            return
        if type(pick) is int and 0 <= pick < len(self.labels):
            self.votes[pid] = pick
        else:
            self.votes.pop(pid, None)
        self._count()

    def _count(self, late=False):
        """A vote: over once everyone has picked, or the time is up."""
        if self.mode != "vote" or not self.labels:
            return
        if not self.votes:
            self.vote_until = None
        elif self.vote_until is None:
            self.vote_until = self.time + VOTE_TIME
        if self.watch is not None or not self.votes or (not late and len(self.votes) < len(self.talkers)):
            return
        most = [list(self.votes.values()).count(k) for k in range(len(self.labels))]
        best = [k for k, count in enumerate(most) if count == max(most)]
        leader = self.votes.get(self.party["leader"]) if self.party is not None else None
        own = self.votes.get(self.session.you)
        winner = leader if leader in best else own if own in best else best[0]
        self.ow.textbox.choose(winner)

    # --- Someone else's talk ---

    def _hear(self, data):
        """A step of it. What the story remembers counts straight away; the rest waits its turn."""
        kind, state = data.get("k"), self.ow.state
        if kind == "flag":
            flag, value, amount = data.get("flag"), data.get("value"), data.get("amount")
            if not isinstance(flag, str) or (data.get("do"), flag) not in self._story():
                return
            if data["do"] == "set" and isinstance(value, (bool, int, float, str)):
                state.set(flag, value)
            elif data["do"] == "add" and _is_number(amount):
                state.add(flag, amount)
            elif data["do"] == "stamp":
                state.set(flag, int(time.time() // 60))
            self.ow.save_wanted = True
        elif kind == "once":
            key = data.get("key")
            if key in {f"{self.ow.room.id}:{t.name}" for t in self.ow.room.triggers if t.once}:
                state.once.add(key)
        elif kind == "heal":
            amount = data.get("amount")
            state.heal(amount if type(amount) is int and amount > 0 else None)
        else:
            self.watch.queue.append(data)

    def _story(self):
        """(what, flag) of everything the world's own scripts remember."""
        return {(step.name, step.args["flag"]) for steps in self.ow.world.dialogue().scripts.values() for step in walk(steps)
                if getattr(step, "name", None) in ("set", "add", "stamp")}

    def _look_at(self, pid):
        self.ow.do_camera({"other": pid, "seconds": 0.5})

    def watch_on(self):
        """The overworld's turn for it: what has come since."""
        watch = self.watch
        if watch is None:
            return
        if watch.moved_on and watch.runs in self.ow.others:
            watch.moved_on = False
            self._look_at(watch.runs)
        while watch.queue and not self._elsewhere():
            data = watch.queue.pop(0)
            kind = data.get("k")
            if kind == "page":
                if not any(d.get("k") in ("page", "close", "end") for d in watch.queue):   # (behind: only the newest)
                    self._show(data)
            elif kind == "close":
                self._close_box()
            elif kind == "do":
                self._do(data)
            elif kind == "alone":
                self.ow.unseen = {"player"} | {("other", m["id"]) for m in (self.party or {"members": []})["members"]
                                               if m["id"] not in (watch.runs, self.session.you)}
            elif kind == "spots":
                self._take_spot(data)
            elif kind == "end":
                self._watch_over()
                return

    def _close_box(self):
        self.labels, self.votes, self.vote_until = [], {}, None
        if self.ow.textbox is not None:
            self.ow.textbox.close()

    def _watch_over(self):
        watch, self.watch = self.watch, None
        ow = self.ow
        self._close_box()
        if ow.runner is watch:
            ow.runner = None
            ow.script_over()
        ow.unseen = set()
        ow.save_wanted = True
        self.trail = None
        if self.party is None:
            ow.party = None

    def _show(self, data):
        ow, box = self.ow, self.ow.textbox
        text, n, choices = data.get("text"), data.get("n"), data.get("choices")
        if box is None or not isinstance(text, str) or type(n) is not int:
            return
        face = data.get("face") if isinstance(data.get("face"), str) and _ID.fullmatch(data["face"]) else None
        voice = data.get("voice") if isinstance(data.get("voice"), str) and _ID.fullmatch(data["voice"]) else ""
        labels = [str(c)[:60] for c in choices[:4]] if isinstance(choices, list) else []
        self._new_page(labels)
        self.n = n
        page = Page(text[:2000], face, voice)
        path = ow.world.voice(page.voice) if page.voice else None
        box.say(page.text, face=ow.world.face(page.face) if page.face else None,
                voice=(lambda: ow.audio.play_sfx(path)) if path else None, choices=labels, on_pick=self.pick, locked=True,
                top=(ow.player.y - ow.camera[1]) * ZOOM > TEXTBOX_TOP_BELOW)

    def _do(self, data):
        name, args, ow = data.get("name"), data.get("args"), self.ow
        if name not in SHOWN or not isinstance(args, dict):
            return
        if name == "camera" and (args.get("back") or args.get("follow") == "player"):
            self._look_at(self.watch.runs)
            return
        steps = ScriptReader([]).steps([dict(args, do=name)], "party")[0]   # (checked, like a world's own)
        if not steps:
            return
        args = steps[0].args
        if name in ("camera", "fade", "flash", "shake", "effect"):
            getattr(ow, "do_" + name)(args)
        elif name == "transition":
            ow.do_transition(args["name"], lambda: None)
        elif name in ("sound", "music"):
            getattr(ow, name)(args["name"])
        elif name == "turn" and args.get("who"):
            ow.turn(args["facing"], args["who"])
        elif name == "animate" and args.get("who"):
            ow.animate(args["who"], args["animation"])

    def _take_spot(self, data):
        """A cutscene made for a party: to your own spot."""
        self.ow.unseen = set()
        ids, spots = data.get("ids"), data.get("spots")
        you = self.session.you
        if not isinstance(ids, list) or not isinstance(spots, list):
            return
        if self.ow.companions is not None:   # (20b)
            left = [tuple(s) for s in spots[len(ids):8] if isinstance(s, list) and len(s) == 2 and all(_is_number(v) for v in s)]
            self.ow.companions.take_spots(left, data.get("facing") if data.get("facing") in FACINGS else None)
        if you not in ids or ids.index(you) >= len(spots):
            return
        spot = spots[ids.index(you)]
        if isinstance(spot, list) and len(spot) == 2 and all(_is_number(v) for v in spot):
            self.ow.do_move({"who": "player", "to": tuple(spot),
                             "facing": data.get("facing") if data.get("facing") in FACINGS else None})

    # --- Battles: the party comes in at the start ---

    def gather(self, start):
        """A battle is about to start here. True: start(joins) is called once the party's games
        have answered ([(id, their character), ...]); False: nobody's here to wait for."""
        if self.party is None or self.gathering is not None or not self.session.rules.coop:
            return False
        here = [m for m in self.party["members"] if m["id"] in self.ow.others and not self.ow.others[m["id"]].battle]
        if not here:
            return False
        self.gathering = {"ids": None, "joins": [], "until": self.time + GATHER_TIME, "start": start}
        self.session.send_coop("gather")
        return True

    def gather_message(self, message):
        """A "coop" message while gathering. True if it was for that."""
        waiting = self.gathering
        if waiting is None or message.get("do") not in ("gather", "join"):
            return False
        if message["do"] == "gather":
            waiting["ids"] = list(message.get("ids") or [])
        elif isinstance(message.get("me"), dict):
            waiting["joins"].append((message.get("from"), message["me"]))
        if waiting["ids"] is not None and len(waiting["joins"]) >= len(waiting["ids"]):
            self._gathered()
        return True

    def _gathered(self):
        waiting, self.gathering = self.gathering, None
        waiting["start"](waiting["joins"])

    # --- What the party thinks, over the text box ---

    def draw(self, screen):
        box = self.ow.textbox if self.ow is not None else None
        if box is None or not box.active or box.opening is not None or not (self.sharing or self.watch):
            return
        runs = self.name(self.watch.runs) if self.watch is not None else ""
        if not self.labels:
            words = f"With {runs}" if runs else ""
        elif self.mode == "vote":
            left = "" if self.vote_until is None else f"  -  {max(0, math.ceil(self.vote_until - self.time))} s"
            words = f"Vote: {len(self.votes)} of {len(self.talkers)}{left}"
        else:
            words = f"{runs} picks" if runs else ""
        if words:
            label = self.small.render(words, True, WHITE)
            rect = label.get_rect(right=box.rect.right - 24)
            rect.bottom = box.rect.top - 8 if box.rect.top > 60 else box.rect.bottom + 8 + rect.height
            pygame.draw.rect(screen, (0, 0, 0), rect.inflate(20, 10))
            pygame.draw.rect(screen, WHITE, rect.inflate(20, 10), width=2)
            screen.blit(label, rect)
        if not box.choosing:
            return
        for k, (cx, cy) in enumerate(box.choice_spots):
            who = [pid for pid in self.talkers if self.votes.get(pid) == k]
            if who:
                self._draw_wants(screen, box, k, cx, cy, who)

    def _draw_wants(self, screen, box, k, cx, cy, who):
        """The names of those who want a choice, beside it (just their first letters if there's no room)."""
        x = box.rect.x + cx + box.font.size(box.choices[k])[0] + 14
        same_row = [sx for sx, sy in box.choice_spots if sy == cy and sx > cx]
        end = box.rect.x + min(same_row) - 40 if same_row else box.rect.right - 24
        names = [self.name(pid) for pid in who]
        text = ", ".join(names)
        if self.small.size(text)[0] > end - x:   # (20.5b fix 1: their first words, if that's enough)
            text = ", ".join(first_word(n) for n in names)
        if self.small.size(text)[0] > end - x:
            text = " ".join(n[:1] for n in names)
        label = self.small.render(text, True, YELLOW)
        screen.blit(label, (x, box.rect.y + cy + (box.font.get_height() - label.get_height()) // 2))


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
