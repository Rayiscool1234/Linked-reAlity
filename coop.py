"""Co-op battles in the game (step 14b). One battle screen for every battle: offline (or
without anyone joining) it's just the battle; online, players near you can join.

How a co-op battle runs: the battle lives in the game of whoever started it (the leader).
Everyone else in it (members) sees a copy that the leader keeps up to date, and does
the parts that are theirs on their own computer: picking their action, their FIGHT timing
bar, and dodging their own copy of each attack. The server (battlerelay.py) only passes
messages between them, so a battle costs it next to nothing.

    screen = CoopBattleScreen(font, small_font, panel, audio)
    screen.start(fight, world, ..., coop=Coop(send_coop, you, choose_time, sheet_for))   # leader
    screen.start_follower(state, world, ..., coop=...)                                  # member
    screen.receive(message)       # every "coop" message from the server while in a battle
    screen.leave()                # going to the title screen mid-battle

A turn, as the leader sees it: everyone picks at once (the leader picks for the world's
allies); when only one player is left to pick, a clock shows how long they have
(choose_time: then they DEFEND). The actions play out on the leader's game; each
member reads the lines and plays their own timing bar, and the leader waits for them
(WAIT_LIMIT at most). The enemies' attack goes out as patterns and a seed, so every copy
is the same; a member's hits hurt only them, the leader's hurt the leader or the world's
allies. Grazes from everyone fill the shared TP. Players at 0 HP are knocked down; the
battle is lost when everyone is.

Leader messages to members (data "k"): joining, choose, waiting, resolve, strike, talk,
hurt, parry, charge (19f.1), end; each with "state" (snapshot()). Members to the leader: plan,
bar, ready, hit, graze, done. Shared with everyone in it: soul (where your heart is).

Asking to join (16b.5): the leader is asked about everyone who wants to join, in a small
box in the battle's top-right corner (one at a time, oldest first): click, or Y to let
them in and N to decline; when they're on another version of the game (versions.py),
also R to refuse. It never pauses the battle. No answer in ASK_TIME seconds turns them
down ("Kris didn't answer."). A full party or a battle that's ending is refused without
asking. expire_asks() keeps the time even while the leader's battle is paused; draw_ask()
draws the box (the game calls it after the chat, so it's on top).
"""
import math
import time
from collections import namedtuple
from typing import Any

import pygame

from abilities import BOOSTS, KINDS, clean_buffs, clean_elements
import builtabilities as ba   # (19f.2)
from battle import SPELLS, BattleDef, BattleError, Fight, Member, apply_effect
from battlerelay import LEFT_REASON, MAX_PLAYERS
from battlescreen import BACK, PARRY_COLOUR, RESOLVED_POSES, TALK_TIME, BattleScreen, _fire, _move
import souldraw   # (19a)
import soulstates
from bullets import Wave
from companions import own_id, read_companion   # (20c)
from ui import DISABLED, GREY, WHITE, YELLOW, fit_text, wrap_text
from versions import note as version_note

WAIT_LIMIT = 30.0     # seconds the leader waits for someone's timing bar, or for them to read
SOUL_EVERY = 0.1      # seconds between telling the others where your heart is
GRAZE_EVERY = 0.3     # seconds between sending grazes
BULLETS_SLACK = 4.0   # seconds after an attack ends that the leader waits for the others
GHOST = (150, 60, 70)
CLOCK = pygame.Rect(1188, 444, 84, 46)
ASK_TIME = 20.0       # seconds the leader has to answer someone asking to join (16b.5)
ASK_KEYS = {pygame.K_y: "yes", pygame.K_n: "no", pygame.K_r: "refuse"}
ASK_RIGHT, ASK_TOP = 1264, 12   # the box's top-right corner on screen
ASK_WIDTH, ASK_GAP = 300, 24    # at most this wide (the biggest bullet box ends at x 940)

Coop = namedtuple("Coop", "net you choose_time sheet_for patterns version_of form_for companions chooser_for",
                  defaults=(None, None, None, None))
Coop.__doc__ = """net(action, **fields): sends a "coop" message (online.OnlineSession.send_coop);
you: your id on the server; choose_time: seconds to pick (the server's rules when the
battle started); sheet_for(pid, sprite): the look to draw a player (pid) or a world ally
(sprite) with; patterns: the world's patterns.PatternBook; version_of(pid): another
player's game version, or None (16b.5, optional); companions: the world's CompanionBook, and
chooser_for(pid): the id of the player who picks for that player's companions (20b)."""


class CoopBattleScreen(BattleScreen):
    members_by_key: dict
    queue: list
    after: Any
    phase: str
    wait_text: str
    ended: bool
    member: int
    plans: dict
    mode: str
    cursor: int
    commands: list
    bar: float
    ask_areas: list
    ask_rect: Any
    wait_until: Any

    def __init__(self, font, small, panel, audio=None, screen_size=(1280, 720)):
        super().__init__(font, small, panel, audio, screen_size)
        self.role = None

    # --- Starting ---

    def start(self, fight, world=None, on_end=None, game_over=False, rewards=True, spells=None,
              alert=None, lock=None, background=None, coop=None):
        """coop: a Coop when online (you're the leader: others can join), or None."""
        self._reset(coop, "leader" if coop is not None else None)
        if coop is not None:
            you = self._you_of(fight)
            if you is not None:
                you.pid = coop.you
            fight.party[:] = self._who_picks(fight.party)
        super().start(fight, world, on_end, game_over, rewards, spells, alert, lock, background)

    def start_follower(self, state, world, book, my_state, on_end=None, game_over=False, rewards=True,
                       spells=None, alert=None, lock=None, background=None, coop=None):
        """Join someone's battle: state is the leader's snapshot. book: your world's
        battle.BattleBook. Raises BattleError if your world doesn't have its enemies."""
        enemies = [book.enemy(e) for e in _list(state.get("enemies"))]
        if not enemies:
            raise BattleError("That battle has no enemies")
        battle = book.battles.get(state.get("battle")) or BattleDef(str(state.get("battle") or "coop"),
                                                                    list(state.get("enemies")))
        fight = Fight(battle, enemies, [], flee=state.get("flee") is not False, items=world.items() if world else None,
                      state=my_state)
        self._reset(coop, "follower")
        self.members_by_key = {}
        self.fight = fight
        self._apply(state)
        super().start(fight, world, on_end, game_over, rewards, spells, alert, lock, background)
        self.box.close()
        self.queue, self.after = [], None
        self.phase = "joining"
        self.wait_text = "* You'll join in at the start of the next turn."

    def _reset(self, coop, role):
        self.role = role
        self.coop = coop
        self.pending = []          # leader: players who joined, coming in next turn
        self.pending_crew = []     # leader: (20b) ...and the companions they bring
        self.remote_plans = {}     # leader: party index -> what a member picked (as sent)
        self.deadline = None       # leader: when choosing ends (time), with 2+ players
        self.ready = set()         # leader: members who have read the turn's lines
        self.bar_results = {}      # leader: party index -> their timing bar's accuracy
        self.dodgers = set()       # leader: members still dodging
        self.bullets_until = 0.0
        self.waiting_ids = []      # members: who's still picking (for the clock)
        self.clock_until = None    # members: when choosing ends (time)
        self.my_bars = []          # members: [(party index, the enemy to FIGHT this turn)]: you, and those you pick for
        self.graze_buffer = 0
        self.graze_timer = self.soul_timer = 0.0
        self.ghosts = {}           # player id -> (x, y, when): the others' hearts
        self.box_rect = None
        self.safe_text = ""        # (19f.1) why this attack isn't yours to dodge (someone used Draw)
        self.wait_text = ""
        self.ended = False
        self.friends = set()       # leader: (20a) the ids of their party, who come in without asking
        self.asks = []             # leader: who's asking to join, oldest first (16b.5):
        # {"pid", "me", "name", "version", "since"}
        self.ask_areas = []        # (rect, choice) of the box's answers, as last drawn
        self.ask_rect = None       # the box, as last drawn

    @staticmethod
    def _you_of(fight) -> Any:
        return next((m for m in fight.party if m.player and not m.remote), None)

    # --- The others in it ---

    @property
    def members(self):
        """Other players in this battle (leader: their characters in the party)."""
        return [m for m in self.fight.party if m.remote and m.player and not m.left]

    def _humans(self):
        return [m for m in self.fight.party if m.player and not m.down]

    # (20b) Companions: each belongs to a player, who dodges for them; who picks their actions is
    # chooser_for()'s to say (the party's mode). They take the places the players leave.

    def _who_picks(self, party):
        """Leader: who picks for each companion this turn (chooser: None is this game)."""
        here = {m.pid for m in party if m.player and not m.left}
        for m in party:
            if m.companion is not None and self.coop is not None:
                who = self.coop.chooser_for(m.companion[0]) if self.coop.chooser_for is not None else m.companion[0]
                m.chooser = who if who in here and who != self.coop.you else None
                m.away = m.companion[0] != self.coop.you
        return party

    def _picks_of(self, pid):
        """Leader: the party indexes another player picks for this turn: theirs, and their companions'."""
        return [i for i, m in enumerate(self.fight.party) if m.elsewhere and not m.down and not m.rogue
                and (m.pid if m.companion is None else m.chooser) == pid]

    def _mine(self):
        """The party indexes this game picks for (members)."""
        return [i for i, m in enumerate(self.fight.party) if not m.down and not m.rogue and not m.elsewhere]

    def _group(self, pid):
        """Whom a player dodges for: themselves and their companions (the leader: the world's allies too)."""
        lead = self.role == "leader" and pid == self.coop.you
        return [m for m in self.fight.party if (m.companion[0] == pid if m.companion is not None else
                                                m.pid == pid if m.player else lead)]

    def _member_of(self, pid) -> Any:
        return next((m for m in self.fight.party if m.pid == pid and m.player and m.remote), None)

    def _send(self, kind, to=None, **fields):
        """Leader: tell the members (or one) what happened, with the battle as it is now."""
        if self.role != "leader" or (not self.members and not self.pending and to is None):
            return
        data = dict({"k": kind, "state": snapshot(self.fight)}, **fields)
        if to is None:
            self.coop.net("send", data=data)
        else:
            self.coop.net("send", to=to, data=data)

    def _tell(self, kind, **fields):
        """Member: tell the leader."""
        if self.role == "follower" and not self.ended:
            self.coop.net("tell", data=dict({"k": kind}, **fields))

    def receive(self, message):
        """A "coop" message from the server while this battle is on."""
        if not self.active or self.role is None:
            return
        action = message.get("do")
        if action == "data" and isinstance(message.get("data"), dict):
            data = message["data"]
            if message.get("shared"):
                self._ghost(message.get("from"), data)
            elif self.role == "leader":
                self._from_member(message.get("from"), data)
            else:
                self._from_leader(data)
        elif self.role == "leader" and action == "join":
            self._on_join(message)
        elif self.role == "leader" and action == "left":
            self._on_left(message.get("id"))
        elif self.role == "follower" and action == "cancel" and not self.ended:
            self._end("cancelled")

    def leave(self):
        """You're going (to the title screen) in the middle of it."""
        if self.role is not None and not self.ended:
            self._close_asks("That battle is ending.")
            self.ended = True
            self.coop.net("leave")

    def _ghost(self, pid, data):
        if data.get("k") == "soul" and _number(data.get("x")) is not None and _number(data.get("y")) is not None:
            self.ghosts[pid] = (data["x"], data["y"], self.time, soulstates.clean(data.get("c")),   # (19a: their colour)
                                data.get("f") == 1)   # (19f.1: a monster's is upside down)
        else:
            self.ghosts.pop(pid, None)

    # --- Leader: people coming and going ---

    def _on_join(self, message):
        """Someone wants to join: refused at once if they can't, otherwise the leader is
        asked (16b.5; before, they were let in straight away)."""
        pid, me = message.get("from"), message.get("me")
        reason = self._join_refusal(pid, me)
        if reason is not None:
            self.coop.net("answer", to=pid, ok=False, reason=reason)
            return
        asking: Any = next((a for a in self.asks if a["pid"] == pid), None)
        if pid in self.friends:   # (20a: their game was a bit late: in at the next turn)
            self.asks.insert(0, {"pid": pid, "me": me, "name": "", "version": None, "since": time.monotonic()})
            self.answer_ask("yes")
            return
        if asking is not None:   # asked again: same question, their newest character
            asking["me"] = me
            return
        version = self.coop.version_of(pid) if self.coop.version_of is not None else None
        name = " ".join(str(me.get("name") or message.get("name") or "Someone").split())[:20] or "Someone"
        self.asks.append({"pid": pid, "me": me, "name": name, "version": version,
                          "since": time.monotonic() if not self.asks else None})

    def bring_in(self, pids):
        """(20a) Leader: the party members who are in it from the start get their copy of it."""
        for pid in pids:
            self._send("joining", to=pid)

    def _join_refusal(self, pid, me):
        """Why someone can't join right now, or None."""
        players = len([m for m in self.fight.party if m.player and not m.left]) + len(self.pending)
        if self.phase in ("shatter", "gameover", "done") or self.ended:
            return "That battle is ending."
        if players >= MAX_PLAYERS:
            return "That party is full."
        if joiner(pid, me) is None:
            return "Couldn't join (your character didn't come through)."
        return None

    def _leader_name(self):
        you = self._you_of(self.fight)
        return you.name if you is not None else "The leader"

    def answer_ask(self, choice):
        """The leader answers the first one asking: "yes", "no", "refuse" or "late"."""
        if not self.asks:
            return
        ask = self.asks.pop(0)
        if self.asks:
            self.asks[0]["since"] = time.monotonic()
        pid, me, leader = ask["pid"], ask["me"], self._leader_name()
        if choice == "yes":
            reason = self._join_refusal(pid, me)   # (the party may have filled up meanwhile)
        else:
            reason = {"no": f"{leader} turned down your request to join.",
                      "refuse": f"{leader} refused because you're on different versions.",
                      "late": f"{leader} didn't answer."}.get(choice, "That battle is ending.")
        self.coop.net("answer", to=pid, ok=reason is None, reason=reason)
        if reason is None:
            member: Any = joiner(pid, me)
            member.sheet = self.coop.sheet_for(pid, None)
            member.form = self.coop.form_for(pid) if self.coop.form_for else None   # (17c)
            self.pending.append(member)
            self.pending_crew += companions_from(pid, me, self.coop.companions, self.coop.sheet_for)   # (20b)
            self._send("joining", to=pid)
        if choice in ("yes", "no", "refuse"):
            self._sound("click")

    def _close_asks(self, reason):
        """Turn down everyone still asking (the battle is ending)."""
        for ask in self.asks:
            self.coop.net("answer", to=ask["pid"], ok=False, reason=reason)
        self.asks = []

    def expire_asks(self):
        """Called every frame (even while paused): no answer in ASK_TIME turns them down,
        and an ending battle turns everyone down."""
        if self.role != "leader" or not self.asks:
            return
        if self.ended or self.phase in ("shatter", "gameover", "done") or not self.active:
            self._close_asks("That battle is ending.")
        elif self.asks[0]["since"] is not None and time.monotonic() - self.asks[0]["since"] >= ASK_TIME:
            self.answer_ask("late")

    @staticmethod
    def _ask_choices(ask):
        other = version_note(ask["version"])
        return [("yes", "Y: Let in"), ("no", "N: Decline")] + ([("refuse", "R: Refuse")] if other else [])

    def _on_left(self, pid):
        self.pending = [j for j in self.pending if j.pid != pid]
        self.pending_crew = [c for c in self.pending_crew if c.companion[0] != pid]
        member = self._member_of(pid)
        if member is None:
            return
        picked = self._picks_of(pid)
        member.left = True
        for companion in self.fight.crew:   # (20b: theirs go with them; others they picked for DEFEND this turn)
            companion.left = companion.left or companion.companion[0] == pid
        for index in set(picked) | {self.fight.party.index(member)}:
            if self.fight.party[index].left:
                self.remote_plans.pop(index, None)
            else:
                self.remote_plans.setdefault(index, ["defend"])
            self.bar_results.setdefault(index, None)
        self.ready.add(pid)
        self.dodgers.discard(pid)
        self.ghosts.pop(pid, None)
        if self.phase in ("choose", "wait"):
            self._picked()
        elif self.phase == "bullets" and self.fight.outcome() == "lost":
            self._end("lost")

    def _tidy_party(self):
        """At the start of a turn: those who left go, those who joined come in (players
        first, then (20b) their companions; the world's allies fill what's left of MAX_PLAYERS places)."""
        party = [m for m in self.fight.party if not m.left]
        crew = [m for m in self.fight.crew if not m.left] + self.pending_crew
        players = [m for m in party if m.player] + self.pending
        allies = [m for m in party if not m.player and m.companion is None]
        self.pending, self.pending_crew, self.fight.crew = [], [], crew
        party = players + crew[:max(0, MAX_PLAYERS - len(players))]
        self.fight.party = self._who_picks(party + allies[:max(0, MAX_PLAYERS - len(party))])

    # --- Leader: choosing ---

    def _start_turn(self):
        if self.role is None:
            return super()._start_turn()
        if self.role != "leader":
            return None
        self._tidy_party()
        self.phase = "choose"
        self.plans, self.remote_plans = {}, {}
        self._new_turn_poses()   # (17c fix 1: Defend and ready poses end, as on your own)
        self.member = -1
        self.flavor = self.fight.flavor()
        humans = self._pickers()
        self.deadline = self.time + self.coop.choose_time if len(humans) > 1 else None
        self._send("choose", flavor=self.flavor, ids=[m.pid for m in humans],
                   left=self.coop.choose_time if self.deadline else None)
        self._next_member()
        return None

    def _pickers(self):
        """The players who pick something this turn (20b: someone who's down still picks for their companions)."""
        own = any(m.companion is not None and not m.elsewhere and not m.down and not m.rogue for m in self.fight.party)
        return [m for m in self.fight.party if m.player and not m.left
                and (not m.down or (own if not m.remote else self._picks_of(m.pid)))]

    def _next_member(self):
        if self.role == "follower":   # (20b: on to the next companion you pick for)
            later = [i for i in self._mine() if i > self.member]
            if later:
                self._pick_for(later[0])
            else:
                self.phase = "wait"
                self.wait_text = "* Waiting for the others...  (X: change your mind)"
            return None
        if self.role != "leader":
            return super()._next_member()
        party = self.fight.party
        self.member += 1
        while self.member < len(party) and (party[self.member].down or party[self.member].rogue
                                            or party[self.member].elsewhere):
            self.member += 1
        if self.member >= len(party):
            self.phase = "wait"
            self._picked()
            return None
        self._pick_for(self.member)
        return None

    def _pick_for(self, index):
        self.phase = "choose"
        self.member = index
        self.mode, self.cursor = "commands", 0
        self.commands = self._commands(self.fight.party[index])

    def _previous_member(self):
        was = self.member
        super()._previous_member()
        if self.role == "follower" and self.member != was:   # (20b)
            self._tell_plan(self.member, None)

    def _not_picked(self):
        """Players who haven't picked yet (the leader counts once its allies are done too)."""
        return [m for m in self._pickers()
                if (m.remote and any(i not in self.remote_plans for i in self._picks_of(m.pid)))
                or (not m.remote and self.phase != "wait")]

    def _picked(self):
        """Someone picked (or changed their mind): on when everyone has."""
        waiting = self._not_picked()
        if not waiting and self.phase == "wait":
            self.deadline = None
            self._resolve()
            return
        self._send("waiting", ids=[m.pid for m in waiting],
                   left=max(0.0, self.deadline - self.time) if self.deadline else None)

    def _time_up(self):
        """Out of time: whoever hasn't picked DEFENDs."""
        party = self.fight.party
        for index, member in enumerate(party):
            if member.down or member.rogue:
                continue
            if member.elsewhere:
                self.remote_plans.setdefault(index, ["defend"])
            elif index not in self.plans:
                self.plans[index] = ("defend",)
        self.phase = "wait"
        self.deadline = None
        self._resolve()

    def _resolve(self):
        if self.role == "leader":
            for index, raw in self.remote_plans.items():
                plan = decode_plan(raw, self.fight, self.fight.party[index], self.allowed)
                self.plans[index] = plan or ("defend",)
            self.phase = "resolving"
        super()._resolve()

    def _after_resolve(self, lines):
        if self.role == "leader":
            party = self.fight.party
            self.ready = set()
            self.bar_results = {}
            bars = [[m.pid, foe.index] if m.remote else [m.chooser, foe.index, party.index(m)]   # (20b: a companion's)
                    for m, foe in self.fighters if m.elsewhere]
            used = [[party[i].pid if party[i].remote else party[i].chooser, plan[1]] for i, plan in self.plans.items()
                    if plan[0] == "item" and party[i].elsewhere]
            effects = [[pid, [[kind, value] for kind, value in done]] for pid, done in self.fight.remote_effects]
            self.fight.remote_effects = []
            self._send("resolve", lines=lines, bars=bars, used=used, effects=effects,
                       poses=self.resolved_poses,   # (17c: older games ignore it)
                       hits=getattr(self, "spell_hits", []),   # (19d) spells' damage, for the numbers
                       pops=getattr(self, "spell_pops", []),   # (19f.1) WEAK!, RESIST, TIRED
                       built=getattr(self, "built_shown", []))   # (19f.2) who used a built ability, and on whom
        super()._after_resolve(lines)

    # --- Leader: the FIGHT bars, then the enemies ---

    def _start_fights(self):
        if self.role == "follower":
            if self.my_bars:   # (20b: a companion's next)
                self._follow_bar()
                return None
            self.phase = "wait"
            self.wait_text = "* Waiting for the others..."
            return None
        if self.role != "leader":
            return super()._start_fights()
        if self._check_end():
            return None
        self.fighters = [(m, foe) for m, foe in self.fighters if not m.left]
        if self.fighters and self.fighters[0][0].elsewhere:
            member, foe = self.fighters.pop(0)
            if foe.gone:
                left = self.fight.foes_left
                if not left:
                    return self._start_fights()
                foe = left[0]
            self.phase = "remote_bar"
            self.striker, self.target = member, foe
            self.bar, self.struck, self.bar_wait = 1.0, False, 0.0
            self.wait_until = self.time + WAIT_LIMIT
            self.wait_text = f"* Waiting for {member.name}'s attack..."
            return None
        if not self.fighters and self._unready():
            self.phase = "wait_ready"
            self.wait_until = self.time + WAIT_LIMIT
            self.wait_text = "* Waiting for the others..."
            return None
        super()._start_fights()
        return None

    def _unready(self):
        return {m.pid for m in self.members} - self.ready

    def _strike(self, accuracy):
        if self.role == "follower":
            self._tell("bar", accuracy=accuracy,
                       **({"i": self.fight.party.index(self.striker)} if self.striker.companion is not None else {}))
            self.struck = True
            self.bar_wait = 0.7
            self.defeat_line = None
            return
        foe = self.target
        before = foe.hp
        super()._strike(accuracy)
        if self.role == "leader":
            self._send("strike", member=self.fight.party.index(self.striker), foe=foe.index,
                       damage=before - foe.hp, line=self.defeat_line)

    def _enemy_turn(self):
        super()._enemy_turn()
        if self.role == "leader" and self.phase == "talk":
            self._send("talk", bubbles=[[foe.index, text] for foe, text in self.bubbles],
                       attacks=[[p.id, s, foe.index] for p, s, foe in self.next_attacks], seed=self.next_seed)

    def _start_bullets(self):
        if self.role is None:
            return super()._start_bullets()
        self.alert(False)
        self.phase = "bullets"
        self.bubbles = []
        wave = Wave(self.next_attacks, seed=self.next_seed)
        self.wave_began = self.time
        self.box_rect = wave.box
        group = self._group(self.coop.you)
        dodging = any(not m.down for m in group)
        self.safe_text = ""
        if dodging:   # (19f.1) Draw: only the one who drew it dodges
            mine = self.fight.faces(group, self.next_attacks)
            if self.next_attacks and not mine:
                dodging = False
                names = [m.name for m in self.fight.standing if m.drawing is not None]
                self.safe_text = f"{_names(names)} {'is' if len(names) == 1 else 'are'} drawing the attacks. You're safe."
            elif len(mine) != len(self.next_attacks):
                wave = Wave(mine, seed=self.next_seed)
                self.box_rect = wave.box
            self._ready_soul(wave)
        self.wave = wave if dodging else None
        if dodging:
            self.lock(True)
        if self.role == "leader":
            self.dodgers = {m.pid for m in self.members if any(not one.down for one in self._group(m.pid))}
            self.bullets_until = self.time + wave.duration + BULLETS_SLACK
        elif not dodging:
            self._tell("done")
        return None

    def _update_bullets(self, dt, keys):
        if self.role is None:
            return super()._update_bullets(dt, keys)
        wave = self.wave
        if wave is not None and not wave.done:
            hits, grazes = wave.update(dt, _move(keys), _fire(keys))
            self._share_soul(dt)
            if self.role == "leader":
                if grazes:
                    self.fight.graze(grazes)
                group = self._group(self.coop.you)
                for hit in hits:
                    hurt = self.fight.hit(hit.source, hit.target, among=group)
                    if self._parries():   # (19f.1)
                        self._end_bullets()
                        return None
                    self._hurt(hurt)
                    if self.fight.outcome() == "lost":
                        self._end("lost")
                        return None
            else:
                self.graze_buffer += grazes
                self.graze_timer += dt
                for hit in hits:
                    self._tell("hit", source=hit.source.index if hit.source is not None else None,
                               target=hit.target)
                if self.graze_buffer and (self.graze_timer >= GRAZE_EVERY or wave.done):
                    self._tell("graze", n=self.graze_buffer)
                    self.graze_buffer, self.graze_timer = 0, 0.0
            if wave.done:
                self.lock(False)
                self._share_soul(0, gone=True)
                if self.role == "follower":
                    if self.graze_buffer:
                        self._tell("graze", n=self.graze_buffer)
                        self.graze_buffer = 0
                    self._tell("done")
        if self.role == "leader" and (wave is None or wave.done) and \
                (not self.dodgers or self.time >= self.bullets_until):
            self.lock(False)
            self._end_bullets()
        return None

    def _share_soul(self, dt, gone=False):
        if not (self.members if self.role == "leader" else True):
            return
        self.soul_timer += dt
        if gone:
            self.coop.net("share", data={"k": "soul"})
        elif self.soul_timer >= SOUL_EVERY and self.wave is not None:
            self.soul_timer = 0.0
            soul = self.wave.soul
            self.coop.net("share", data={"k": "soul", "x": round(soul.x, 1), "y": round(soul.y, 1),
                                         "c": soulstates.clean(self.soul_fill),   # (19a: older games ignore "c")
                                         **({"f": 1} if self.soul_flip else {})})

    def _parries(self):
        """(19f.1) Leader: bullets that went back; the others see them too."""
        hits = [[self.fight.party.index(m), foe.index, damage] for m, foe, damage, _line in self.fight.parried]
        over = super()._parries()
        if hits:
            self._send("parry", hits=hits)
        return over

    def _charges(self):
        """(19f.1) Leader: everyone who used Charge hits; the others see it too."""
        lines = super()._charges()
        if lines:
            self._send("charge", lines=lines, hits=self.charge_hits)
        return lines

    def _hurt(self, hurt):
        """Leader: show who got hurt, and tell the others."""
        self._hurt_popups(hurt)
        if self.fight.blocked:   # (19f.2: a shield took it; the state that goes along says whose)
            self.fight.blocked = []
            self._send("shield")
        if hurt:
            self._send("hurt", hurt=[[self.fight.party.index(m), d] for m, d in hurt])

    def _end(self, outcome):
        if self.role == "leader" and not self.ended:
            self._close_asks("That battle is ending.")
            self.ended = True
            self._send("end", outcome=outcome)
            self.coop.net("end")
        if self.role == "follower":
            self.ended = True
            if outcome in ("cancelled", "too_late"):
                self.alert(False)
                self.lock(False)
                self.outcome = "cancelled"
                self.wave = None
                self._messages([LEFT_REASON if outcome == "cancelled" else
                                "* The battle ended before you could join in."], lambda: self._finish(None))
                return
        super()._end(outcome)

    # --- Leader: what members send ---

    def _from_member(self, pid, data):
        member = self._member_of(pid)
        kind = data.get("k")
        if member is None or member.left:
            return
        if kind == "plan":
            index = data.get("i", self.fight.party.index(member))   # (20b: "i": for a companion)
            if self.phase not in ("choose", "wait") or index not in self._picks_of(pid):
                return
            if data.get("plan") is None:
                self.remote_plans.pop(index, None)
            elif isinstance(data.get("plan"), list):
                self.remote_plans[index] = data["plan"]
            self._picked()
        elif kind == "bar":
            accuracy = _number(data.get("accuracy"))
            index = data.get("i", self.fight.party.index(member))
            if type(index) is int:
                self.bar_results[index] = None if accuracy is None else max(0.0, min(1.0, accuracy))
            self.ready.add(pid)
        elif kind == "ready":
            self.ready.add(pid)
        elif kind == "hit" and self.phase == "bullets":
            source = data.get("source")
            foe = self.fight.foes[source] if type(source) is int and 0 <= source < len(self.fight.foes) else None
            target = "all" if data.get("target") == "all" else "one"
            hurt = self.fight.hit(foe, target, among=self._group(pid))
            if self._parries():   # (19f.1: a bullet sent back beat the last one)
                self.lock(False)
                self._end_bullets()
                return
            self._hurt(hurt)
            if self.fight.outcome() == "lost":
                self._end("lost")
        elif kind == "graze" and self.phase == "bullets":
            count = data.get("n")
            if type(count) is int and 0 < count <= 60:
                self.fight.graze(count)
        elif kind == "done":
            self.dodgers.discard(pid)

    # --- Member: what the leader sends ---

    def _from_leader(self, data):
        kind = data.get("k")
        if isinstance(data.get("state"), dict) and kind != "joining":
            self._apply(data["state"])
        if self.ended:
            return
        if self.phase == "joining" and kind == "end":
            self._end("too_late")   # (it was over before your first turn)
            return
        if self.phase == "joining" and kind != "choose":
            return
        if kind == "choose":
            self._follow_choose(data)
        elif kind == "waiting":
            self.waiting_ids = _list(data.get("ids"))
            left = _number(data.get("left"))
            self.clock_until = self.time + left if left is not None else None
        elif kind == "resolve":
            self._follow_resolve(data)
        elif kind == "strike":
            self._follow_strike(data)
        elif kind == "talk":
            self._follow_talk(data)
        elif kind == "parry":   # (19f.1)
            for member, foe, damage in self._hits(data):
                self.set_pose(member, "fight")
                self.number_on_foe(foe, damage, member)
                self._pop(foe, "PARRY!", PARRY_COLOUR)
                self._react(foe)
                self._foe_sound(foe, "hurt")
        elif kind == "charge":
            self._cut_short()
            self.wave = None
            self.lock(False)
            for member, foe, damage in self._hits(data):
                self.set_pose(member, "fight")
                self.number_on_foe(foe, damage, member)
                self._react(foe)
                self._foe_sound(foe, "hurt")
            self.wait_text = "* Waiting for the others..."
            self._messages([line for line in _list(data.get("lines")) if isinstance(line, str)][:12], self._back_to_wait)
        elif kind == "hurt":
            for entry in _list(data.get("hurt")):
                if isinstance(entry, list) and len(entry) == 2 and type(entry[0]) is int \
                        and 0 <= entry[0] < len(self.fight.party):
                    self._hurt_popups([(self.fight.party[entry[0]], entry[1])])
        elif kind == "end":
            outcome = data.get("outcome")
            if outcome in ("won", "spared", "fled", "lost"):
                self._end(outcome)

    def _hits(self, data):
        """[(member, foe, damage)] from a message's "hits", checked."""
        out = []
        for entry in _list(data.get("hits"))[:8]:
            if isinstance(entry, list) and len(entry) == 3 and all(type(v) is int for v in entry) \
                    and 0 <= entry[0] < len(self.fight.party) and 0 <= entry[1] < len(self.fight.foes) and entry[2] > 0:
                out.append((self.fight.party[entry[0]], self.fight.foes[entry[1]], entry[2]))
        return out

    def _cut_short(self):
        """Whatever was showing makes way for what the leader says now."""
        self.box.close()
        self.queue, self.after = [], None

    def _follow_choose(self, data):
        self._cut_short()
        self._new_turn_poses()
        self.lock(False)
        self.alert(False)
        self.wave = None
        self.plans = {}
        self.flavor = data.get("flavor") if isinstance(data.get("flavor"), str) else ""
        self.waiting_ids = _list(data.get("ids"))
        left = _number(data.get("left"))
        self.clock_until = self.time + left if left is not None else None
        mine = self._mine()
        if not mine:
            self.phase = "wait"
            self.wait_text = "* You're knocked down. You'll get back up a little each turn."
            return
        self._pick_for(mine[0])

    def _tell_plan(self, index, plan):
        """Member: picked for someone (Z on the last choice), or (None) picking again."""
        self._tell("plan", plan=encode_plan(plan, self.fight) if plan is not None else None,
                   **({"i": index} if self.fight.party[index].companion is not None else {}))

    def _follow_resolve(self, data):
        self._cut_short()
        you = self._you()
        state = self.fight.state
        for entry in _list(data.get("used")):
            if isinstance(entry, list) and len(entry) == 2 and entry[0] == self.coop.you and state is not None:
                state.take(entry[1])
        self.my_bars = []
        for entry in _list(data.get("bars")):
            if isinstance(entry, list) and len(entry) in (2, 3) and entry[0] == self.coop.you \
                    and type(entry[1]) is int and 0 <= entry[1] < len(self.fight.foes):
                index = entry[2] if len(entry) == 3 else self.fight.party.index(you) if you is not None else None
                if type(index) is int and 0 <= index < len(self.fight.party):
                    self.my_bars.append((index, self.fight.foes[entry[1]]))
        lines = [line for line in _list(data.get("lines")) if isinstance(line, str)]
        for entry in _list(data.get("poses"))[:8]:   # (17c) what each of the party is doing
            if isinstance(entry, list) and len(entry) == 2 and type(entry[0]) is int \
                    and 0 <= entry[0] < len(self.fight.party) and entry[1] in RESOLVED_POSES:
                self.set_pose(self.fight.party[entry[0]], entry[1])
        for member, foe, damage in self._hits(data):   # (19d) spells' damage: the numbers, the flash
            self.number_on_foe(foe, damage, member)
            self._react(foe)
        for entry in _list(data.get("pops"))[:8]:   # (19f.1) WEAK!, RESIST, TIRED
            if isinstance(entry, list) and len(entry) == 3 and type(entry[0]) is int \
                    and 0 <= entry[0] < len(self.fight.foes) and type(entry[2]) is int and abs(entry[2]) <= 100:
                self.pop_on_foe(self.fight.foes[entry[0]], entry[1], entry[2])
        for entry in _list(data.get("built"))[:4]:   # (19f.2) what a built ability looks like
            if isinstance(entry, list) and len(entry) == 2 and type(entry[0]) is int \
                    and 0 <= entry[0] < len(self.fight.party) and self.fight.party[entry[0]].built:
                self.show_built_by(self.fight.party[entry[0]], entry[1])
        for entry in _list(data.get("effects")):   # (16a) your ACT's flags and items, in your game
            if isinstance(entry, list) and len(entry) == 2 and entry[0] == self.coop.you:
                for effect in _list(entry[1])[:4]:
                    if (isinstance(effect, list) and len(effect) == 2 and effect[0] in ("flag", "give", "take")
                            and isinstance(effect[1], str)):
                        lines += apply_effect(state, self.fight.items, effect[0], effect[1])
        self.clock_until = None
        self._messages(lines, self._follow_bar if you is not None else self._follow_ready)

    def _follow_bar(self):
        if not self.my_bars:
            self._follow_ready()
            return
        index, foe = self.my_bars.pop(0)
        if foe.gone:
            left = self.fight.foes_left
            if not left:
                self._follow_ready()
                return
            foe = left[0]
        self.phase = "fight"
        self.striker, self.target = self.fight.party[index], foe
        self.bar, self.struck, self.bar_wait = 0.0, False, 0.0
        self.defeat_line = None

    def _follow_ready(self):
        self._tell("ready")
        self.phase = "wait"
        self.wait_text = "* Waiting for the others..."

    def _follow_strike(self, data):
        member, foe_index, damage = data.get("member"), data.get("foe"), data.get("damage")
        if type(member) is int and 0 <= member < len(self.fight.party):   # (17c)
            self.set_pose(self.fight.party[member], "fight")
        if type(foe_index) is not int or not 0 <= foe_index < len(self.fight.foes):
            return
        foe = self.fight.foes[foe_index]
        striker = self.fight.party[member] if type(member) is int and 0 <= member < len(self.fight.party) else None
        if type(damage) is int and damage > 0:
            self.number_on_foe(foe, damage, striker)   # (19d: in the striker's SOUL colour)
            self._react(foe)
            self._foe_sound(foe, "defeated" if foe.defeated and foe.enemy.sounds.get("defeated") else "hurt")
        else:
            self.number_on_foe(foe, "MISS", striker)
        line = data.get("line")
        if isinstance(line, str) and line and self.phase == "wait":
            self._messages([line], self._back_to_wait)

    def _back_to_wait(self):
        self.phase = "wait"

    def _follow_talk(self, data):
        self._cut_short()
        foes = self.fight.foes
        self.bubbles = [(foes[i], text) for i, text in (e for e in _list(data.get("bubbles"))
                                                        if isinstance(e, list) and len(e) == 2)
                        if type(i) is int and 0 <= i < len(foes) and isinstance(text, str)]
        attacks = []
        for entry in _list(data.get("attacks")):
            if not (isinstance(entry, list) and len(entry) == 3):
                continue
            pattern = self.coop.patterns.get(entry[0]) if isinstance(entry[0], str) else None
            strength = _number(entry[1])
            index = entry[2]
            if pattern is not None and strength is not None and type(index) is int and 0 <= index < len(foes):
                attacks.append((pattern, strength, foes[index]))
        seed = data.get("seed")
        self.next_attacks = attacks
        self.next_seed = seed if type(seed) is int else 0
        self._voices()
        self.phase = "talk"
        self.talk = TALK_TIME
        self.alert(True)

    # --- Member: the battle as the leader says it is ---

    def _apply(self, state):
        """Make this copy match the leader's snapshot()."""
        coop = self.coop
        party = []
        for i, data in enumerate(_list(state.get("party"))):
            if not isinstance(data, dict):
                continue
            player = data.get("player") is True
            theirs: Any = data.get("companion")   # (20b)
            if player or not (isinstance(theirs, list) and len(theirs) == 2 and type(theirs[0]) is int and isinstance(theirs[1], str)):
                theirs = None
            key = ("player", data.get("pid")) if player else ("companion", *theirs) if theirs else ("ally", str(data.get("name")), i)
            member = self.members_by_key.get(key)
            if member is None:
                member = Member(str(data.get("name") or "?")[:20], 1, 1, 0, 0, player=player,
                                pid=data.get("pid") if player else None,
                                sprite=data.get("sprite") if isinstance(data.get("sprite"), str) else None)
                member.sheet = coop.sheet_for(member.pid, member.sprite)
                member.form = coop.form_for(member.pid) if coop.form_for and player else None   # (17c)
                self.members_by_key[key] = member
                member.companion = theirs
                if theirs:
                    self.fight.crew.append(member)
            member.remote = not (player and data.get("pid") == coop.you or theirs and data.get("chooser") == coop.you)
            member.rogue = data.get("rogue") is True
            for field in ("hp", "max_hp", "at", "df", "lv"):
                value = data.get(field)
                if type(value) is int:
                    setattr(member, field, max(1, value) if field == "max_hp" else value)
            member.spells = [s for s in _list(data.get("spells")) if s in SPELLS]
            member.defending = data.get("defending") is True
            member.left = data.get("left") is True
            if player and isinstance(data.get("soul"), str):   # (19d) their SOUL colour: their hits' numbers
                member.soul = soulstates.clean(data["soul"])
            take_kind(member, data)   # (19f.1)
            member.buffs = clean_buffs(data.get("buffs"))
            for field in ("drawing", "charging"):
                value = data.get(field)
                setattr(member, field, value if type(value) is int and 0 <= value < len(self.fight.foes) else None)
            party.append(member)
        self.fight.party = party
        self.fight.old_spells = state.get("old_spells") is True   # (19f.1; an older game says nothing)
        self.fight.off = frozenset(a for a in _list(state.get("off")) if isinstance(a, str))
        self.fight.built_rules = ba.rules_from(state.get("built_rules"))   # (19f.2)
        for foe, data in zip(self.fight.foes, _list(state.get("foes"))):
            if isinstance(data, dict):
                for field in ("hp", "mercy", "tiredness"):
                    if type(data.get(field)) is int:
                        setattr(foe, field, data[field])
                foe.spared = data.get("spared") is True
                foe.defeated = data.get("defeated") is True
                foe.buffs = clean_buffs(data.get("buffs"))   # (19f.2)
        if type(state.get("tp")) is int:
            self.fight.tp = state["tp"]
        if type(state.get("turn")) is int:
            self.fight.turn = state["turn"]

    # --- Keys ---

    def handle_event(self, evt):
        if self.role == "leader" and self.asks and self.active:   # (16b.5) someone's asking to join
            choices = [c for c, _label in self._ask_choices(self.asks[0])]
            if evt.type == pygame.KEYDOWN and ASK_KEYS.get(evt.key) in choices:
                self.answer_ask(ASK_KEYS[evt.key])
                return True
            if evt.type == pygame.MOUSEBUTTONDOWN and getattr(evt, "button", 1) == 1:
                choice = next((c for rect, c in self.ask_areas if rect.collidepoint(evt.pos)), None)
                if choice is not None:
                    self.answer_ask(choice)
                    return True
        if self.role is None or not self.active or evt.type != pygame.KEYDOWN:
            return super().handle_event(evt)
        phase = self.phase
        if phase == "wait" and evt.key in BACK:
            if self.role == "leader":
                self.phase = "choose"
                self.member = len(self.fight.party)
                self._previous_member()
                if self.member >= len(self.fight.party):
                    self.phase = "wait"
                else:
                    self._sound("hover")
                    self._picked()
            elif self.plans and not self.ended:
                mine = self._mine()
                if mine:
                    self.plans.pop(mine[-1], None)
                    self._drop_ready(self.fight.party[mine[-1]])
                    self._tell_plan(mine[-1], None)
                    self._pick_for(mine[-1])
            return True
        if phase in ("wait", "joining", "remote_bar", "wait_ready", "resolving"):
            return True
        return super().handle_event(evt)

    def _plan(self, plan):
        if self.role != "follower":
            return super()._plan(plan)
        self.show_ready(self.fight.party[self.member], plan[0])   # (17c fix 1)
        self.plans[self.member] = plan
        self._tell_plan(self.member, plan)
        self._next_member()
        return None

    # --- Every frame ---

    def update(self, dt, keys):
        super().update(dt, keys)
        self.expire_asks()
        if self.role != "leader" or not self.active:
            return
        phase = self.phase
        if phase in ("choose", "wait") and self.deadline is not None and self.time >= self.deadline:
            self._time_up()
        elif phase == "remote_bar":
            index = self.fight.party.index(self.striker)
            if index in self.bar_results or self.time >= self.wait_until:
                self.phase = "fight"
                self.bar = 1.0
                self._strike(self.bar_results.pop(index, None))
        elif phase == "wait_ready" and (not self._unready() or self.time >= self.wait_until):
            self.ready |= {m.pid for m in self.members}
            super()._start_fights()

    @property
    def shared(self):
        """Others are in this battle with you: it doesn't wait while you're in a menu."""
        return self.active and (self.role == "follower" or (self.role == "leader" and bool(self.members or self.pending)))

    @property
    def chat_free(self):
        return super().chat_free or (self.active and self.phase in ("wait", "joining"))

    # --- Drawing ---

    def draw(self, surface):
        super().draw(surface)
        if not self.active or self.role is None:
            return
        if self.phase in ("wait", "joining", "remote_bar", "wait_ready", "resolving"):
            rect = self.box.bottom_rect.move(0, self._ui_dy())   # (19d: it slides with the rest)
            surface.blit(self.menu_back, rect)
            text = self.wait_text or "* Waiting for the others..."
            if self.phase == "wait" and self.role == "leader":
                names = [m.name for m in self._not_picked()]
                text = f"* Waiting for {_names(names)}...  (X: change your mind)" if names else text
            elif self.phase == "wait" and self.role == "follower" and self.plans:
                names = [m.name for m in self.fight.party if m.pid in self.waiting_ids and m.remote]
                text = f"* Waiting for {_names(names)}...  (X: change your mind)" if names else text
            surface.blit(self.font.render(fit_text(self.font, text, rect.width - 80), True, WHITE),
                         (rect.x + 40, rect.y + 30))
        self._draw_clock(surface)

    def draw_ask(self, surface):
        """The box asking the leader about someone who wants to join (16b.5). The game
        draws it last, over the chat's hint in that corner, while it isn't paused. It's
        never wider than ASK_WIDTH, so it stays clear of the biggest bullet box."""
        self.ask_areas, self.ask_rect = [], None
        if self.role != "leader" or not self.asks or self.ended or self.phase in ("shatter", "gameover", "done"):
            return
        ask = self.asks[0]
        small = self.small
        inner = ASK_WIDTH - 32
        rows = [(line, WHITE) for line in wrap_text(small, f"{ask['name']} wants to join.", inner)]
        other = version_note(ask["version"])
        if other:   # "Older (16b or before)"
            kind, label = other.split(" version ", 1)
            rows.append((fit_text(small, f"{kind[0].upper()}{kind[1:]} {label}", inner), YELLOW))
        choices = self._ask_choices(ask)
        lines = [choices[:2]] + ([choices[2:]] if len(choices) > 2 else [])   # Y and N, then R
        line_h = small.get_height()
        widest: int = max([small.size(text)[0] for text, _c in rows]
                          + [sum(small.size(label)[0] for _c, label in line) + ASK_GAP * (len(line) - 1) for line in lines])
        width = widest + 32
        rect = pygame.Rect(ASK_RIGHT - width, ASK_TOP, width, line_h * (len(rows) + len(lines)) + 26)
        self.ask_rect = rect
        pygame.draw.rect(surface, (0, 0, 0), rect)
        pygame.draw.rect(surface, WHITE, rect, width=2)
        y = rect.y + 10
        for text, color in rows:
            surface.blit(small.render(text, True, color), (rect.x + 16, y))
            y += line_h
        y += 6
        mouse = pygame.mouse.get_pos()
        for line in lines:
            x = rect.x + 16
            for choice, label in line:
                w = small.size(label)[0]
                area = pygame.Rect(x - 4, y - 2, w + 8, line_h + 4)
                surface.blit(small.render(label, True, YELLOW if area.collidepoint(mouse) else WHITE), (x, y))
                self.ask_areas.append((area, choice))
                x += w + ASK_GAP
            y += line_h

    def _draw_bullets(self, surface, soul: Any = True):
        if self.wave is not None:
            super()._draw_bullets(surface, soul=False)
        elif self.box_rect is not None:
            left, top, width, height = self._drawn_box()   # (19d)
            pygame.draw.rect(surface, (0, 0, 0), (left, top, width, height))
            pygame.draw.rect(surface, DISABLED, (left - 4, top - 4, width + 8, height + 8), width=4)
            label = self.small.render(self.safe_text or "You're knocked down. The others are dodging.", True, GREY)
            surface.blit(label, label.get_rect(midtop=(left + width // 2, top + height + 14)))
        state = self.wave.state if self.wave is not None else None
        for pid, (x, y, when, *colour) in self.ghosts.items():
            if self.time - when < 0.6:   # (19a: in their colour, dimmed; the outline is the state)
                fill = tuple(round(c * 0.6) for c in soulstates.rgb(colour[0] if colour else "red"))
                flip = len(colour) > 1 and colour[1]
                who: Any = next((m for m in self.fight.party if m.pid == pid), None)   # (19f.2: how big theirs is)
                souldraw.draw_soul(surface, x, y, fill, outline=state, size=who.soul_size if who is not None else 1.0,
                                   flip=souldraw.soul_flip(self.wave, flip) if self.wave is not None else flip)
        soul = self.wave.soul if self.wave is not None else None
        if soul is not None and (soul.invincible <= 0 or int(soul.invincible * 12) % 2 == 0):
            souldraw.draw_soul(surface, soul.x, soul.y, self.soul_fill, outline=state, size=soul.size,
                               flip=souldraw.soul_flip(self.wave, self.soul_flip))   # (yours on top)

    def _draw_clock(self, surface):
        """The time left to pick, once only one player still hasn't."""
        if self.phase not in ("choose", "wait"):
            return
        if self.role == "leader":
            if self.deadline is None or len(self._not_picked()) != 1:
                return
            left = self.deadline - self.time
        else:
            if self.clock_until is None or len(self.waiting_ids) != 1:
                return
            left = self.clock_until - self.time
        draw_clock(surface, self.small, left)


def draw_clock(surface, small, left):
    """The little clock beside DEFEND: seconds `left` to pick (also for duel.py)."""
    seconds = max(0, math.ceil(left))
    color = YELLOW if seconds <= 5 else WHITE
    pygame.draw.rect(surface, (0, 0, 0), CLOCK)
    pygame.draw.rect(surface, color, CLOCK, width=2)
    center = (CLOCK.x + 22, CLOCK.centery)
    pygame.draw.circle(surface, color, center, 12, width=2)
    pygame.draw.line(surface, color, center, (center[0], center[1] - 8), 2)
    angle = math.tau * (1 - (left % 60) / 60) - math.pi / 2
    pygame.draw.line(surface, color, center,
                     (round(center[0] + math.cos(angle) * 7), round(center[1] + math.sin(angle) * 7)), 2)
    label = small.render(str(seconds), True, color)
    surface.blit(label, label.get_rect(midleft=(CLOCK.x + 42, CLOCK.centery)))


# --- What goes over the network ---

def snapshot(fight):
    """The battle as it is now, for the members' copies."""
    return {"battle": fight.battle.id, "enemies": [foe.enemy.id for foe in fight.foes], "flee": fight.flee_allowed,
            "tp": fight.tp, "turn": fight.turn, "old_spells": fight.old_spells, "off": sorted(fight.off),   # (19f.1)
            "built_rules": fight.built_rules.to_dict(),   # (19f.2)
            "party": [{"pid": m.pid, "name": m.name, "hp": m.hp, "max_hp": m.max_hp, "at": m.at, "df": m.df,
                       "lv": m.lv, "spells": list(m.spells), "player": m.player, "rogue": m.rogue,
                       "sprite": m.sprite, "defending": m.defending, "left": m.left,
                       "soul": getattr(m, "soul", None) if m.player else None,   # (19d)
                       **({"kind": m.kind, "elements": list(m.elements)} if m.kind else {}),   # (19f.1)
                       **({"built": m.built, "built_used": m.built_used} if m.built else {}),   # (19f.2)
                       **({"companion": m.companion, "chooser": m.chooser} if m.companion else {}),   # (20b)
                       "buffs": dict(m.buffs or {}), "drawing": m.drawing, "charging": m.charging} for m in fight.party],
            "foes": [{"hp": f.hp, "mercy": f.mercy, "spared": f.spared, "defeated": f.defeated,
                      "tiredness": f.tiredness, "buffs": dict(f.buffs or {})} for f in fight.foes]}   # (buffs: 19f.2)


def encode_plan(plan, fight):
    """A plan (battlescreen's tuples, with Foes and Members) as plain JSON."""
    kind = plan[0]
    if kind == "fight":
        return ["fight", plan[1].index]
    if kind == "act":
        foe, act = plan[1], plan[2]
        return ["act", foe.index, -1 if act is None else foe.enemy.acts.index(act)]
    if kind == "spell":
        target = plan[2]
        extra = list(plan[3:4])   # (19f.1: which stat Boost raises)
        if isinstance(target, Member):
            return ["spell", plan[1], "member", fight.party.index(target)] + extra
        return ["spell", plan[1], "foe", target.index] + extra
    if kind == "item":
        return ["item", plan[1], fight.party.index(plan[2])]
    if kind == "spare":
        return ["spare", plan[1].index]
    return [kind]


def decode_plan(raw, fight, member, allowed=None):
    """encode_plan's JSON back into a plan, checked; None if it doesn't make sense."""
    if not isinstance(raw, list) or not raw:
        return None
    kind = raw[0]

    def foe(i) -> Any:
        return fight.foes[i] if type(i) is int and 0 <= i < len(fight.foes) else None

    def ally(i):
        return fight.party[i] if type(i) is int and 0 <= i < len(fight.party) else None

    if kind in ("defend", "flee") and len(raw) == 1:
        return (kind,) if kind == "defend" or fight.flee_allowed else None
    if kind in ("fight", "spare") and len(raw) == 2 and foe(raw[1]) is not None:
        return kind, foe(raw[1])
    if kind == "act" and len(raw) == 3 and foe(raw[1]) is not None and type(raw[2]) is int:
        acts = foe(raw[1]).enemy.acts
        if raw[2] == -1:
            return "act", foe(raw[1]), None
        if 0 <= raw[2] < len(acts) and (member.player or member.companion is not None):
            return "act", foe(raw[1]), acts[raw[2]]
        return None
    if kind == "spell" and len(raw) in (4, 5) and isinstance(raw[1], str) and fight.spell(member, raw[1]) is not None \
            and (allowed is None or raw[1] in allowed or raw[1] in fight.own_abilities(member)):
        target = ally(raw[3]) if raw[2] == "member" else foe(raw[3]) if raw[2] == "foe" else None
        spell = fight.spell(member, raw[1])
        for_us = getattr(spell, "target", "ally" if spell.kind == "heal" else "foe") != "foe"
        if target is not None and for_us == isinstance(target, Member):
            stat = raw[4] if len(raw) == 5 and raw[4] in dict(BOOSTS) else None
            return ("spell", raw[1], target) + ((stat,) if stat else ())
        return None
    if kind == "item" and len(raw) == 3 and isinstance(raw[1], str) and ally(raw[2]) is not None:
        items = fight.items
        if items is not None and raw[1] in items:
            item = items.get(raw[1])
            if item.type == "consumable":
                return "item", raw[1], ally(raw[2])
    return None


def joiner_stats(state, name, spells=(), kind=None, elements=(), built=None):
    """What you send when asking to join: your character as it is now. kind, elements: what they
    are (19f.1; older games ignore them, and see your old spells)."""
    return {"name": name, "hp": state.stats["hp"], "max_hp": state.stats["max_hp"], "at": state.stat("at"),
            "df": state.stat("df"), "lv": state.stat("lv"), "spells": list(spells),
            **({"kind": kind, "elements": list(elements)} if kind else {}),
            **({"built": built} if built else {})}   # (19f.2: the ability built for their SOUL)


def take_kind(member, data):
    """(19f.1) What another player's game says their character is. An older game says nothing:
    they keep the old spells (kind None), which is all their screen knows."""
    if data.get("kind") in KINDS:
        member.kind = data["kind"]
        member.elements = clean_elements(data.get("elements"))
        member.built = ba.clean(data.get("built"))   # (19f.2: an older game says nothing)
        member.built_used = data.get("built_used") is True


def joiner(pid, me: Any):
    """A Member for someone joining (from what their game sent), or None."""
    if not isinstance(me, dict) or pid is None:
        return None
    try:
        name = str(me.get("name") or "?")[:20]
        hp, max_hp = int(me["hp"]), int(me["max_hp"])
        at, df, lv = int(me["at"]), int(me["df"]), int(me.get("lv", 1))
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < max_hp <= 999_999 and -999_999 <= at <= 999_999 and -999_999 <= df <= 999_999):
        return None
    spells = [s for s in _list(me.get("spells")) if s in SPELLS][:4]
    member = Member(name, max(1, min(hp, max_hp)), max_hp, at, df, spells, player=True, lv=max(1, lv),
                    pid=pid, remote=True)
    if isinstance(me.get("soul"), str):   # (19d) their SOUL colour (older games don't send it)
        member.soul = soulstates.clean(me["soul"])
    take_kind(member, me)   # (19f.1)
    return member


def companion_stats(companion):
    """(20b) What you send about a companion who comes along to someone's battle: as they are now
    (the rest is in the world's companions/)."""
    out = {"id": companion.id, "hp": companion.stats["hp"], "max_hp": companion.stats["max_hp"], "at": companion.stat("at"),
           "df": companion.stat("df"), "lv": companion.stat("lv")}
    if companion.who.own:   # (20c: one the player made: whoever's battle it is may not know it yet)
        out["who"] = {k: v for k, v in companion.who.wire().items() if k in ("name", "sprite", "kind", "elements", "rogue")}
    return out


def companion_member(who, owner, me: Any, sheet_for=None) -> Any:
    """(20b) A Member for a companion. who: the companions.Companion; owner: their player's id;
    me: companion_stats()."""
    member = joiner(owner, me)
    if member is None:
        return None
    member.name, member.player, member.pid, member.remote = who.name, False, None, False
    member.spells = [s for s in who.spells if s in SPELLS]
    member.rogue, member.sprite, member.companion = who.rogue, who.sprite, [owner, who.id]
    member.soul, member.kind = None, who.kind
    if who.elements:
        member.elements = tuple(who.elements)
    if sheet_for is not None:
        member.sheet = sheet_for(None, who.sprite)
    return member


def companions_from(pid, me, book: Any, sheet_for=None):
    """(20b) The Members for the companions someone joining brings."""
    out = []
    if book is None or not isinstance(me, dict):
        return out
    for item in _list(me.get("companions"))[:MAX_PLAYERS - 1]:
        cid = item.get("id") if isinstance(item, dict) else None
        who: Any = book.of(pid, cid)
        if who is None and own_id(cid):   # (20c)
            who = read_companion(item.get("who"), cid, [], "it")
        member = companion_member(who, pid, item, sheet_for) if who is not None else None
        if member is not None:
            out.append(member)
    return out


def _names(names):
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _list(value):
    return value if isinstance(value, list) else []


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None
