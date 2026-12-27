"""(20b) Companions in rooms: walking behind their player, talking, commenting, and being
acted by someone. What they are is in companions.py; the server's part, companionrelay.py.

    play = CompanionPlay(toast, small_font, idle)     # main.py makes one
    play.attach(overworld, session, party)            # into a world (session, party: online, or None)
    play.detach()
    play.handle(message)                              # {"t": "companion", ...} from the server
    play.draw(screen, busy)                           # their comments, and whose keys you have

The overworld has it as .companions and asks it:
    update(dt), arrived(), script_over()              every frame; in another room; a script ended
    walkers()                                         the Walkers in the room, yours and others'
    along()                                           your CompanionStates who come along now
    facing() / talk(walker)                           the one in front of you, and Z on them
    recruit(args), dismiss(args), here(id)            the scripts' steps
    drive(dt, keys)                                   while you act as one: True

(20c) The player's own (companionlib.py) come into a world with own_into(world), before their progress is
read; others' own are asked for when they're first seen ("who"), and what they wear comes like a character's.

Everyone's game works out where companions walk from where their player walked: `behind` steps of
SPACING along the way they came. In a party that's after the players in the line. A script can
walk one anywhere (they come back to the line when it ends), and whoever acts as one walks them.
"""
import math
import random
from typing import Any

import pygame

import ui
from assets import LOOK, VOICE, list_looks, list_voices, world_assets
from chatui import Bubbles
import companionlib   # (20c)
from companions import own_id, own_words, read_companion
from events import Page
from overworld import OPPOSITE, RUN_SPEED, WALK_SPEED, ZOOM, Actor, Player
from tiled import MapObject

PLACES = 2                 # who comes along on your own (in a party: what's left of 3 places)
SPACING = 24               # room pixels between two in the line (partyplay.SPACING)
FASTEST = RUN_SPEED * 1.5
ASK_EVERY = 5.0            # (20c) seconds before asking again about someone's own
TOO_FAR = 170              # further from their place than this: straight there
STILL = 0.12               # standing this long before the walking stops
TALK_REACH = 24            # how far in front of you Z finds one (they stand a step behind)
COMMENT_EVERY = (35.0, 80.0)
FIRST_COMMENT = (6.0, 16.0)   # ...after coming into a room
TELL_EVERY = 0.5           # seconds between telling the server how they are
MOVE_EVERY = 0.1
LONGEST_SCRIPT = 120.0
GLIDE = 48                 # an acted one further off than this: straight there


class Walker(Actor):
    """A companion in the room: an Actor a script can walk, turn and animate like anyone."""

    def __init__(self, key, who, sheet, x, y, facing):
        super().__init__(MapObject(-1, who.name, "", "point", float(x), float(y), 0, 0, 0, {}, "companion"), sheet)
        self.key, self.who = key, who
        self.facing = self.home = facing
        self.behind = 1
        self.still = 0.0
        self.scripted = False      # a script put them where they are
        self.mine = False          # ...running in this game
        self.walked_at = 0.0
        self.by: Any = None        # who acts as them now (a player's id)
        self.goal: Any = None      # ...and where that player says they are

    @property
    def x(self):
        return self.obj.x

    @property
    def y(self):
        return self.obj.y

    def put(self, x, y):
        self.obj.x, self.obj.y = x, y

    def walk_to(self, spot, dt, fastest=FASTEST):
        """Towards a spot, turning and walking as they go."""
        x0, y0 = self.x, self.y
        gap = math.dist((x0, y0), spot)
        step = fastest * dt
        if gap > TOO_FAR or gap <= step:
            self.put(*spot)
        else:
            self.put(x0 + (spot[0] - x0) * step / gap, y0 + (spot[1] - y0) * step / gap)
        dx, dy = self.x - x0, self.y - y0
        moved = math.hypot(dx, dy)
        if gap > TOO_FAR or moved < 0.05:
            self.still += dt
            self.walking = self.walking and self.still < STILL
            return
        if abs(dx) > abs(dy) * 1.2:
            self.facing = "right" if dx > 0 else "left"
        elif abs(dy) > abs(dx) * 1.2:
            self.facing = "down" if dy > 0 else "up"
        if not self.walking:
            self.time = 0.12   # (on a step, so it shows at once)
        self.walking, self.action, self.still = True, None, 0.0
        self.running = dt > 0 and moved > (WALK_SPEED + RUN_SPEED) / 2 * dt


class CompanionPlay:
    ow: Any                    # the Overworld, or None
    session: Any
    party: Any                 # partyplay.PartyPlay
    present: dict              # (player's id, companion's id) -> Walker
    trails: dict               # player's id -> [spots they walked over, oldest first]
    acting: Any                # the Walker you act as, or None
    body: Any                  # a Player with their look, to walk them by your keys
    said: set                  # comments made in this room: (id, number)
    comment_at: float
    told_mine: Any
    told_along: Any
    told_at: float
    told_own: dict             # (20c) "@id" -> the LV the server heard with it
    levels: dict               # (20c) others' own: (player's id, "@id") -> their LV
    asked: dict                # (20c) ...and when they were asked for
    rules_seen: Any
    moved_at: float
    moved: Any

    def __init__(self, toast, small_font, idle=lambda: True):
        """toast: a ui.Toast. idle(): nothing is going on (so one can say something)."""
        self.toast, self.small, self.idle = toast, small_font, idle
        self.bubbles = Bubbles(small_font)
        self.time = 0.0
        self.files: dict = {}     # (20c) (kind, fingerprint) -> the file, for what the player's own wear
        self.player_name = ""         # ...what they call the player
        self.game_files: Any = None   # ...and for the game's and the world's looks and voices
        self._forget()

    def _forget(self):
        self.ow = self.session = self.party = self.acting = self.body = None
        self.present, self.trails, self.said = {}, {}, set()
        self.comment_at = self.told_at = self.moved_at = 0.0
        self.told_mine = self.told_along = self.moved = None
        self.told_own, self.levels, self.asked, self.rules_seen = {}, {}, {}, None   # (20c)
        self.bubbles.clear()

    def attach(self, overworld, session=None, party=None):
        self.detach()
        self.ow, self.session, self.party = overworld, session, party
        self.told_mine, self.told_along = [], []
        book, crew = overworld.world.companions(), overworld.state.crew
        book.you = self.you   # (20c)
        if session is not None:
            self.rules_seen = session.rules
            session.companion_looks = {fingerprint for kind, fingerprint in self.files if kind == LOOK}
            if session.exchange is not None:
                session.exchange.own.update(self.files)
            if book.own and not session.server_has("own_companions"):
                crew.refused.update(book.own)
        overworld.companions = self
        self.arrived()
        if session is not None and overworld.state.crew and not self.online:
            self.toast.show("This server's version has no companions. They wait until it's updated.")

    def detach(self):
        if self.ow is not None:
            self.ow.companions = None
        self._forget()

    @property
    def online(self):
        return self.session is not None and self.session.server_has("companions")

    @property
    def you(self) -> Any:
        return self.session.you if self.session is not None else 0

    # --- (20c) The player's own, and others' ---

    def own_into(self, world, player=""):
        """The player's own companions, into a world's book (before their progress there is read). player: the
        name their words use."""
        own, self.files, problems = companionlib.load_own()
        for problem in problems:
            print(f"[companions] {problem}")
        book = world.companions()
        book.own, self.player_name = own, player
        self.game_files = None
        world.shared_files = lambda kind, fp: self._shared_file(world, kind, fp)
        world.dialogue()
        for n, who in enumerate(own.values()):
            who.base = f"own-{n}"
            world.add_talks(who, player=player)

    def _shared_file(self, world, kind, fingerprint) -> Any:
        """The file of a look, voice or set of faces by its fingerprint: the player's own companions', one the
        server passed on, or one the game or the world has. None if it isn't here (yet)."""
        found = self.files.get((kind, fingerprint))
        exchange = self.session.exchange if self.session is not None else None
        if found is None and exchange is not None:
            found = exchange.own.get((kind, fingerprint)) or exchange.store.find(kind, fingerprint)
        if found is None:
            if self.game_files is None:
                known = list_looks() + list_voices() + world_assets(world.root, LOOK) + world_assets(world.root, VOICE)
                self.game_files = {(a.kind, a.fingerprint): a.path for a in known if a.usable}
            found = self.game_files.get((kind, fingerprint))
        return found

    def takes_own(self):
        """Whether the player's own may come here (and there are any): the PARTY tab's row for them."""
        crew = self.ow.state.crew if self.ow is not None else None
        return bool(crew is not None and crew.book.own and crew.own_ok and not crew.off
                    and (self.session is None or self.session.server_has("own_companions")))

    def own_changed(self, member, came):
        """One of the player's own came along, or went home."""
        if came and member not in self.along() and self.party is not None and self.party.party is not None:
            self.toast.show(f"{member.name} is here. The party's leader picks who comes along.")
        elif came and member not in self.along():
            self.toast.show(f"{member.name} is here, and waits in reserve.")
        else:
            self.toast.show(f"{member.name} came along." if came else f"{member.name} went home.")
        self.ow.save_wanted = True

    def who(self, pid, cid) -> Any:
        """A player's companion; one they made that isn't known yet is asked for."""
        found = self.ow.world.companions().of(pid, cid)
        if found is None and own_id(cid) and self.online and self.time >= self.asked.get((pid, cid), 0.0):
            self.asked[(pid, cid)] = self.time + ASK_EVERY
            self.session.send_companion("who", owner=pid, id=cid)
        return found

    def _learn(self, message):
        """The server tells about one that someone made."""
        pid, cid = message.get("owner"), message.get("id")
        if type(pid) is not int or pid == self.you or not own_id(cid):
            return
        who = read_companion(message.get("it"), cid, [], "it")
        if who is None:
            return
        world = self.ow.world
        self._clean(who, world.text_filter)
        who.base = f"own-p{pid}-{cid[1:]}"[:50]
        world.companions().theirs[(pid, cid)] = who
        world.dialogue()
        world.add_talks(who, player=self._player(pid))
        lv = message.get("lv")
        self.levels[(pid, cid)] = lv if type(lv) is int else 1
        self.session.fetch_worn(who.shared())
        if (pid, cid) in self.present and self.acting is not self.present[(pid, cid)]:
            del self.present[(pid, cid)]   # (it may look different now)

    @staticmethod
    def _clean(who, words):
        """Their words through the player's word filter."""
        if words is None:
            return
        who.name = words(who.name)
        for page in (p for t in who.talks for p in t.pages):
            page["text"] = words(page["text"])
            for choice in page.get("choices", ()):
                choice["text"] = words(choice["text"])
        for comment in who.comments:
            comment.text = words(comment.text)

    # --- Who's there ---

    def walkers(self):
        return self.present.values()

    def along(self):
        """Your CompanionStates who come along now, first first."""
        crew = self.ow.state.crew if self.ow is not None else None
        if not crew or crew.off or (self.session is not None and not self.online):
            return []
        party = self.party.party if self.party is not None else None
        if party is not None:   # (the leader picks, and the server says)
            mine = [crew.get(cid) for pid, cid in party.get("slots", ()) if pid == self.you]
            return [m for m in mine if m is not None]
        return crew.active(PLACES)

    def _shown(self):
        """{(player's id, companion's id): how far behind that player}, for everyone in the room."""
        ow, out = self.ow, {}
        if not ow.playing and not ow.player.in_spot and ow.player.mask is None:
            tail = self._tail()
            for k, member in enumerate(self.along()):
                out[(self.you, member.id)] = tail + k + 1
        for other in ow.others.values():
            if not other.hiding and not other.playing:
                for cid, behind in other.crew:
                    out[(other.id, cid)] = behind
        return out

    def _tail(self):
        """How many players, and others' companions, walk between you and your companions."""
        party = self.party.party if self.party is not None else None
        if party is None:
            return 0
        line = {m["id"]: m["place"] for m in party["members"] if m["following"]}
        leader, you = party["leader"], self.you
        if you != leader and you not in line:
            return 0
        behind_you = len(line) - line.get(you, 0)
        first = next((k for k, (pid, _cid) in enumerate(party.get("slots", ())) if pid == you), 0)
        return behind_you + sum(1 for pid, _cid in party.get("slots", ())[:first] if pid == leader or pid in line)

    def _sync(self):
        """Those who came are here, and those who went aren't."""
        ow, shown = self.ow, self._shown()
        for key in [k for k in self.present if k not in shown]:
            if self.acting is self.present[key]:
                self._stop_acting()
            del self.present[key]
        for key, behind in shown.items():
            walker = self.present.get(key)
            if walker is None:
                who: Any = self.who(*key)
                if who is None:
                    continue
                sheet = ow.world.sheet(who.sprite)[0]
                if sheet is None:
                    continue
                x, y, facing = self._owner(key[0])
                walker = self.present[key] = Walker(key, who, sheet, x, y, facing)
            walker.behind = behind

    def _owner(self, pid) -> Any:
        """(x, y, facing) of a player as they're shown, or None."""
        if pid == self.you:
            p = self.ow.player
            return p.x, p.y, p.facing
        other = self.ow.others.get(pid)
        return (other.draw_x, other.draw_y, other.facing) if other is not None else None

    def arrived(self, same=False):
        """In another room: everyone starts from where their player stands. same: somewhere else in this one, so only
        your own do; the others', and whoever is acted as, stay as they are (20.5b fix 2)."""
        if not same:
            self._stop_acting()
        self.present = {key: w for key, w in self.present.items() if same and (key[0] != self.you or w.by is not None)}
        self.trails = {pid: trail for pid, trail in self.trails.items() if same and pid != self.you}
        self.said = set()
        self.comment_at = self.time + random.uniform(*FIRST_COMMENT)
        self.bubbles.clear()

    # --- Every frame ---

    def update(self, dt):
        self.time += dt
        self._sync()
        self._tell()
        for pid in {key[0] for key in self.present}:
            self._trail(pid)
        moving = {id(m.who) for m in self.ow.movers if m.who != "player"}
        for walker in list(self.present.values()):
            walker.time += dt
            if walker.action:
                length = walker.sheet.duration(walker.action)
                if length is not None and walker.time >= length:
                    walker.play(walker.base)
            if id(walker) in moving:
                walker.scripted = True
            elif walker is self.acting:
                pass
            elif walker.scripted:   # (standing where it left them; if its game never says it's over, back they go)
                if not walker.mine and self.time > walker.walked_at + LONGEST_SCRIPT:
                    walker.scripted = False
            elif walker.by is not None:
                self._glide(walker, dt)
            else:
                walker.walk_to(self._place(walker), dt)
        self.bubbles.update(dt)
        if self.ow.runner is not None:
            self.bubbles.clear()   # (a talk is on)
        self._comment()

    def _trail(self, pid):
        x, y, _facing = self._owner(pid)
        trail = self.trails.setdefault(pid, [])
        if trail and math.dist(trail[-1], (x, y)) > TOO_FAR:
            trail.clear()
        if not trail or math.dist(trail[-1], (x, y)) > 0.4:
            trail.append((x, y))
        furthest: int = max(w.behind for k, w in self.present.items() if k[0] == pid)
        most = SPACING * furthest + 40
        length = 0.0
        for i in range(len(trail) - 1, 0, -1):
            length += math.dist(trail[i], trail[i - 1])
            if length > most:
                del trail[:i - 1]
                break

    def _place(self, walker):
        """Their spot in the line: so many steps back along the way their player came."""
        trail, left = self.trails[walker.key[0]], SPACING * walker.behind
        for i in range(len(trail) - 1, 0, -1):
            (ax, ay), (bx, by) = trail[i], trail[i - 1]
            length = math.dist(trail[i], trail[i - 1])
            if length >= left > 0:
                return ax + (bx - ax) * left / length, ay + (by - ay) * left / length
            left -= length
        here = walker.x, walker.y   # (their player hasn't walked that far yet: near enough is fine)
        return here if math.dist(here, trail[-1]) <= SPACING * walker.behind else trail[0]

    @staticmethod
    def _glide(walker, dt):
        x, y, facing, walking, running = walker.goal
        gap = math.dist((walker.x, walker.y), (x, y))
        if gap > GLIDE:
            walker.put(x, y)
        else:
            step = min(gap, max(RUN_SPEED * 1.2, gap * 8) * dt)
            if gap > 0:
                walker.put(walker.x + (x - walker.x) * step / gap, walker.y + (y - walker.y) * step / gap)
        walker.facing, walker.walking, walker.running = facing, walking or gap > 1, running
        if walker.walking:
            walker.action = None

    def _tell(self):
        """The server hears who you have with you, and who walks behind you."""
        if not self.online or self.time < self.told_at or self.session.needs_agree:   # (it doesn't listen until then)
            return
        crew = self.ow.state.crew
        if self.session.rules is not self.rules_seen:   # (20c: what they took before, they may not now)
            self.rules_seen, self.told_own, self.told_mine = self.session.rules, {}, None
            if self.session.server_has("own_companions"):
                crew.refused.clear()
        for member in crew.here:
            if member.who.own and self.told_own.get(member.id) != member.stat("lv"):
                self.told_own[member.id] = member.stat("lv")
                self.session.send_companion("own", id=member.id, it=member.who.wire(), lv=int(member.stat("lv")))
        mine = [{"id": m.id, "lv": int(m.stat("lv")), "hp": int(m.stats["hp"]), "max_hp": int(m.stats["max_hp"]), "reserve": m.reserve}
                for m in crew.here]
        if mine != self.told_mine:
            self.told_mine, self.told_at = mine, self.time + TELL_EVERY
            self.session.send_companion("mine", list=mine)
        along = [[key[1], walker.behind] for key, walker in self.present.items() if key[0] == self.you]
        if along != self.told_along:
            self.told_along = along
            self.session.send_companion("along", crew=along)

    # --- Talking ---

    def facing_one(self) -> Any:
        """The companion right in front of you (yours, or someone else's), or None."""
        p = self.ow.player
        left, top, right, bottom = p.box()
        reach = {"down": (left, bottom, right, bottom + TALK_REACH), "up": (left, top - TALK_REACH, right, top),
                 "left": (left - TALK_REACH, top, left, bottom), "right": (right, top, right + TALK_REACH, bottom)}[p.facing]
        best = None
        for walker in self.present.values():
            w, h = walker.sheet.hitbox
            if walker.x - w / 2 < reach[2] and reach[0] < walker.x + w / 2 and walker.y - h < reach[3] and reach[1] < walker.y:
                gap = math.dist((p.x, p.y), (walker.x, walker.y))
                if best is None or gap < best[0]:
                    best = (gap, walker)
        return best[1] if best is not None else None

    def script_of(self, walker):
        member: Any = self.ow.state.crew.get(walker.key[1]) if walker.key[0] == self.you else None
        lv = member.stat("lv") if member is not None else self.levels.get(walker.key, 1)
        script = walker.who.script_now(self.ow.state.check, lv)   # (20c)
        return self.ow.world.dialogue().get(script) if script else None

    def talk(self, walker):
        """Z on one: what they say (companions/<id>.json's "talks" or "talk"). False if it's nothing."""
        steps = self.script_of(walker)
        if not steps or walker.by is not None:
            return False
        if walker.turns:
            walker.facing = OPPOSITE[self.ow.player.facing]
        self.ow.talking_to = walker
        self.ow.run(steps)
        return True

    def here(self, cid):
        """Whether that companion is in the room with you: yours, someone's in your party, or
        the one you're talking to."""
        party = self.party.party if self.party is not None else None
        ids = {self.you} | ({m["id"] for m in party["members"]} if party is not None else set())
        return any(key[1] == cid and (key[0] in ids or walker is self.ow.talking_to) for key, walker in self.present.items())

    def named(self, name) -> Any:
        """The companion a script means by that name (or their file's): yours first."""
        found = [w for w in self.present.values() if name in (w.who.name, w.who.id)]
        return next((w for w in found if w.key[0] == self.you), found[0] if found else None)

    # --- Scripts ---

    def recruit(self, args):
        """A script's {"do": "recruit"}: they come along, from where they stood in the room."""
        ow = self.ow
        who = ow.world.companions().get(args["who"])
        stood: Any = ow.standing_as(who.id, who.name) if who is not None else None   # (before they're theirs)
        member = ow.state.crew.recruit(args["who"], args.get("back"))
        if member is None:
            return
        self._sync()
        walker: Any = self.present.get((self.you, member.id))
        if walker is not None and stood is not None:
            walker.put(*stood[:2])
            walker.facing = stood[2]
        if self.along() and member not in self.along():
            self.toast.show(f"{member.name} joined, and waits in reserve.")
        else:
            self.toast.show(f"{member.name} joined.")
        ow.save_wanted = True

    def dismiss(self, args):
        member = self.ow.state.crew.dismiss(args["who"], args.get("back"))
        if member is not None:
            self.toast.show(f"{member.name} left.")
            self.ow.save_wanted = True

    def told_walk(self, walker, path, args):
        """A script here walks one: everyone in the room sees it."""
        walker.scripted = walker.mine = True
        if self.online:
            self.session.send_companion("walk", owner=walker.key[0], id=walker.key[1], path=[[round(x, 2), round(y, 2)] for x, y in path],
                                        seconds=args.get("seconds"), run=args.get("run", False), curve=args.get("curve", "linear"),
                                        facing=args.get("facing"))

    def script_over(self):
        """The script ended: back to the line."""
        for walker in self.present.values():
            if walker.scripted and walker.mine:
                walker.scripted = walker.mine = False
                if self.online:
                    self.session.send_companion("home", owner=walker.key[0], id=walker.key[1])

    def take_spots(self, spots, facing):
        """A cutscene's spots for the party (events.py's "party") that no player takes: the
        companions' (each game walks its own player's). Returns how many seconds the longest walk is."""
        longest = 0.0
        party = self.party.party if self.party is not None else None
        line = [tuple(s) for s in party.get("slots", ())] if party is not None else [(self.you, m.id) for m in self.along()]
        for key, spot in zip([k for k in line if k in self.present], spots):
            walker = self.present[key]
            longest = max(longest, math.dist((walker.x, walker.y), spot) / WALK_SPEED)
            if key[0] == self.you:
                self.ow.do_move({"who": walker, "to": tuple(spot), "facing": facing})
        return longest

    # --- Comments ---

    def _comment(self):
        """Now and then, one of yours says something about where you are."""
        if self.time < self.comment_at:
            return
        ow = self.ow
        if not self.idle() or ow.busy or ow.cutscene_busy():
            self.comment_at = self.time + 3
            return
        self.comment_at = self.time + random.uniform(*COMMENT_EVERY)
        choices = []
        for member in self.along():
            walker: Any = self.present.get((self.you, member.id))
            if walker is None or walker.by is not None:
                continue
            for n, comment in enumerate(member.who.comments):
                if (not comment.rooms or ow.room.id in comment.rooms) and (member.id, n) not in self.said \
                        and n not in member.said and ow.state.check(comment.condition):
                    choices.append((member, n, comment))
        if not choices:
            return
        here = [c for c in choices if c[2].rooms] or choices   # (about this room, if there's something)
        member, n, comment = random.choice(here)
        self.said.add((member.id, n))
        if comment.once:
            member.said.add(n)
            ow.save_wanted = True
        self._say((self.you, member.id), comment.text)
        if self.online:
            self.session.send_companion("say", id=member.id, n=n)

    def _say(self, key, text):
        if own_id(key[1]):   # (20c)
            text = own_words(text, self._player(key[0]))
        self.bubbles.add(key, self.ow.state.fill(text), "say")

    def _player(self, pid):
        """(20c) A player's name, as their companions say it."""
        if pid == self.you:
            return self.player_name
        roster = self.session.roster if self.session is not None else []
        return next((str(p.get("name", "")) for p in roster if p.get("id") == pid), "")[:20]

    # --- Being one ---

    def may_act(self, pid, cid):
        """Whether you could act as this companion: it's yours, or lent to you (the server has the last word)."""
        return self.online and (pid == self.you or (pid, cid) in self.session.lent or bool(self.session.role))

    def acts(self, key):
        """Whether you are this companion now."""
        return self.acting is not None and self.acting.key == key

    def could_act(self, key):
        """Whether you could be this one now: here, nobody's, and yours to be."""
        walker: Any = self.present.get(key)
        return walker is not None and walker.by is None and self.may_act(*key)

    def choices_about(self, other):
        """What Z on another player can do about companions: [(label, what it does), ...]."""
        if not self.online or self.ow is None or self.ow.state.crew.off:
            return []
        out = []
        for cid, _behind in other.crew:
            who = self.who(other.id, cid)
            if who is not None and self.could_act((other.id, cid)):
                out.append((f"Act as {who.name}", lambda key=(other.id, cid): self.act_as(key)))
        for member in self.along():
            lent = (other.id, member.id) in self.session.given
            out.append((f"Take {member.name} back" if lent else f"Let {other.name} act as {member.name}",
                        lambda its=member.id, on=not lent: self.session.send_companion("lend", id=its, to=other.id, on=on)))
        return out

    def bring(self, pid, cid, on):
        """The party screen's BRING ALONG and TO RESERVE. In a party the leader says, for anyone's."""
        crew = self.ow.state.crew
        if self.party is not None and self.party.party is not None:
            self.party.send("slot", owner=pid, id=cid, on=on)
        elif on:
            crew.bring(cid)
        else:
            crew.to_reserve(cid)
        self.ow.save_wanted = True

    def rows(self):
        """What the party screen lists: [{key, name, lv, hp, max_hp, along, whose}], those who come along first."""
        crew, party = self.ow.state.crew, self.party.party if self.party is not None else None
        if crew.off or (self.session is not None and not self.online):
            return []
        if party is None:
            along = [m.id for m in crew.active(PLACES)]
            out = [{"key": (self.you, m.id), "name": m.name, "lv": m.stat("lv"), "hp": m.stat("hp"), "max_hp": m.stat("max_hp"),
                    "along": m.id in along, "whose": ""} for m in crew.here]
        else:
            slots = [tuple(s) for s in party.get("slots", ())]
            known = [(m, c, self.who(m["id"], c["id"])) for m in party["members"] for c in m.get("crew", ())]
            out = [{"key": (m["id"], c["id"]), "name": who.name, "lv": c["lv"], "hp": c["hp"], "max_hp": c["max_hp"],
                    "along": (m["id"], c["id"]) in slots, "whose": m["name"]} for m, c, who in known if who is not None]
        return [r for r in out if r["along"]] + [r for r in out if not r["along"]]

    def may_bring(self):
        """Whether you say who comes along: on your own, or as the party's leader."""
        return self.party is None or self.party.party is None or self.party.leads

    def act_as(self, key):
        """Ask to be this companion, or (None) to stop."""
        if key is None:
            self.session.send_companion("act", on=False)
            self._stop_acting()
            return
        walker: Any = self.present.get(key)
        if walker is not None:
            self.session.send_companion("act", owner=key[0], id=key[1], on=True, x=round(walker.x, 2), y=round(walker.y, 2))

    def _start_acting(self, walker):
        self.acting = walker
        self.body = Player(walker.sheet)
        self.body.x, self.body.y, self.body.facing = walker.x, walker.y, walker.facing
        self.ow.player.walking = False
        self.session.speaking_as = list(walker.key)
        self.moved = None

    def _stop_acting(self):
        if self.acting is not None:
            self.acting.by = None
            self.acting = self.body = None
            if self.session is not None:
                self.session.speaking_as = None

    def drive(self, dt, keys):
        """Your keys walk the companion you act as. True if there is one."""
        walker, ow, body = self.acting, self.ow, self.body
        if walker is None:
            return False
        you, ow.player = ow.player, body   # (they walk as a player does: walls and all)
        try:
            ow.walk_body(dt, keys)
        finally:
            ow.player = you
        walker.put(body.x, body.y)
        if body.walking and not walker.walking:
            walker.time = 0.12
        walker.facing, walker.walking, walker.running = body.facing, body.walking, body.running
        if body.walking:
            walker.action = None
        now = round(body.x, 2), round(body.y, 2), body.facing, body.walking, body.running
        if now != self.moved and self.time >= self.moved_at:
            self.moved, self.moved_at = now, self.time + MOVE_EVERY
            self.session.send_companion("move", x=now[0], y=now[1], facing=now[2], walking=now[3], running=now[4])
        return True

    # --- From the server ---

    def said_by(self, page):
        """A page with the face and voice of the companion who says it (unless it has its own)."""
        who: Any = self.ow.world.companions().get(page.companion) if page.companion else None
        if who is None:
            return page
        return Page(page.text, page.face or who.face, page.voice or who.voice, page.choices)

    def handle(self, message):
        action, ow = message.get("do"), self.ow
        key = message.get("owner"), message.get("id")
        if ow is None:
            return
        if action == "note":
            self.toast.show(str(message.get("text") or "")[:200])
            return
        if action == "own":   # (20c)
            self._learn(message)
            return
        if action == "refused":
            if ow.state.crew.has(message.get("id")) and message.get("text"):
                self.toast.show(str(message["text"])[:200])
            ow.state.crew.refused.add(message.get("id"))
            return
        self._sync()
        walker: Any = self.present.get(key) if type(key[0]) is int and isinstance(key[1], str) else None
        if walker is None:
            return
        if action == "say":
            n, comments = message.get("n"), walker.who.comments
            if type(n) is int and 0 <= n < len(comments):
                self._say(key, comments[n].text)
        elif action == "walk":
            path = message.get("path")
            if isinstance(path, list) and path and all(isinstance(p, list) and len(p) == 2 and all(map(_is_number, p)) for p in path[:32]):
                walker.scripted, walker.mine, walker.walked_at = True, False, self.time
                ow.walk_actor(walker, [(float(x), float(y)) for x, y in path[:32]], message)
        elif action == "home":
            walker.scripted = walker.mine = False
        elif action == "acting":
            self._acting(walker, message.get("by"), message.get("x"), message.get("y"), message.get("facing"))
        elif action == "moved" and walker.by is not None and _is_number(message.get("x")) and _is_number(message.get("y")):
            walker.goal = (float(message["x"]), float(message["y"]), message.get("facing") if message.get("facing") in OPPOSITE else "down",
                           message.get("walking") is True, message.get("running") is True)

    def _acting(self, walker, by, x, y, facing):
        if by is None:
            if walker is self.acting:
                self._stop_acting()
            walker.by = None
            return
        walker.by, walker.scripted = by, False
        walker.goal = (float(x) if _is_number(x) else walker.x, float(y) if _is_number(y) else walker.y,
                       facing if facing in OPPOSITE else walker.facing, False, False)
        if by == self.you:
            self._start_acting(walker)

    def others_acting(self, pid, entries):
        """Someone came into view (or you did): which of their companions are being acted."""
        self._sync()
        for entry in entries if isinstance(entries, list) else ():
            if isinstance(entry, list) and len(entry) == 5 and (pid, entry[0]) in self.present:
                self._acting(self.present[(pid, entry[0])], *entry[1:])

    # --- Drawing ---

    def heads(self):
        """Where their heads are on screen, for bubbles: {key: (x, y)}."""
        cam_x, cam_y = self.ow.camera
        return {key: ((round(w.x) - cam_x) * ZOOM, (round(w.y) - w.frame().origin[1] - cam_y) * ZOOM - 4)
                for key, w in self.present.items() if ("companion",) + key not in self.ow.unseen}

    def draw(self, screen):
        if self.ow is None:
            return
        self.bubbles.draw(screen, self.heads(), self.ow.name_tags())
        if self.acting is not None:
            text = self.small.render(f"Acting as {self.acting.who.name}   Esc: stop", True, (255, 255, 255))
            rect = text.get_rect(midtop=(screen.get_width() // 2, 14))
            pygame.draw.rect(screen, (0, 0, 0), rect.inflate(24, 12))
            pygame.draw.rect(screen, ui.YELLOW, rect.inflate(24, 12), width=2)
            screen.blit(text, rect)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
