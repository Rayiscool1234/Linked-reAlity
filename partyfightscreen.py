"""(20.5b) A serious fight between two sides of up to three on your screen; the server runs it (partyfight.py). Yours is
on the left, theirs on the right, and everyone's HP is in one row below, the same way round.

    screen = PartyFightScreen(font, small_font, panel, audio, size)
    screen.start_fight(begin, words, world, on_end=..., net=..., ...)     # the server's "begin" message
    screen.receive({"do": "data", "data": {...}})                         # what the server says goes on
    screen.finish(outcome, lines, finished)                               # it's over: what everybody has now

You pick for yourself and for your companions, one after the other. An attack is dodged by everyone it's for at the same
time: you see your own box, with what's coming for your companions in it too. With nothing to dodge, or once you're
done, you watch somebody else's. The server only believes keys (seriousscreen.py says how).

(20.5c) Whoever was attacked in a marked room can run (SPARE > Run away). Somebody who comes to help is put on everyone's
screen as a turn begins. And others can watch: they see one side as if it were theirs, pick nothing, and X ends it
(watcher; begin's "watch"). Who's about to come and help watches until then (coming).
"""
import math
from types import SimpleNamespace
from typing import Any

import pygame

import builtabilities as ba
import effects
import soulstates
import souldraw
import ui   # (ui.GLIDE)
from abilities import clean_buffs
from battle import BattleDef, EnemyDef, Fight, Foe, Member
from battlescreen import (BACK, BOX_SHAKE, BOXES_Y, CONFIRM, HP_BG, LAG_COLOUR, LEFT, PARRY_COLOUR, RED as DOWN_RED, RIGHT, UNDER_W, BattleScreen,
                          _fire, _heart, _move, plan_look)
from bullets import STEP, Wave
from coop import draw_clock
from duelrules import DUEL_SPELLS, STRENGTH_LOW, listed, take_kind
from ownattacks import OWN
from seriousscreen import KEYS_EVERY, RED, VERDICTS
from sprites import placeholder_sheet
from ui import GREY, WHITE, YELLOW, fit_line, fit_text, short_name, wrap_text

BOX_W, GAP, MIDDLE = 176, 6, 28      # everyone's HP boxes, and the space between the sides
NEWS_TIME = 5.0
FOE_STEP = 6.0       # (20.5c) how quickly the other side moves up for somebody who joins it


class PartyFoe(Foe):
    """Somebody on the other side. They're never beaten for good while it goes on: only down, or out of it."""
    seat = 0
    form: Any = None
    out: Any = None
    companion: Any = None
    kind: Any = None

    @property
    def down(self):
        return self.hp <= 0 or bool(self.out)


class Sides(Fight):
    """The fight as this screen knows it: the server decides what happens."""

    @property
    def foes_left(self):
        return [f for f in self.foes if not f.down]

    def outcome(self):
        return None


def names_of(names):
    names = [n for n in names if n]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


class PartyFightScreen(BattleScreen):
    MERCY_BARS = False
    GRID = ((20, 2, 6), (82, 16, 26), 26)     # (a serious fight's: seriousscreen.py)
    states = True
    seat: int
    team: int
    net: Any
    own: dict                # "@id" patterns by their player's seat
    blocked: list
    patterns: Any
    stakes: Any = ("nothing", "nothing")
    bag: Any = None
    ended: bool
    result: Any
    choose_time: Any
    mode_of: Any             # how the party decides: "leader" or "vote"
    queue: list
    after: Any
    wait_text: str
    asked: list              # who still has to pick
    choosing: bool
    clock_until: Any
    my_bars: list
    aims: dict
    boxes: dict              # this turn's attacks: the dodger's seat -> the server's box
    done: set
    watched: Any
    count: Any
    began: float
    runs: list
    keys_wait: float
    hearts: Any              # seat -> (x, y, when, colour, upside down)
    news: Any
    away_until: Any
    away_name: str
    losers: list
    fates: dict
    votes: dict
    asking: int
    picked: int
    verdict_until: Any
    fell: bool
    watcher = False          # (20.5c)
    coming = False
    run: Any = None          # how often running works now (0 to 1), if you can
    look_for: Any = None
    fit: Any = None          # fit(patterns) -> {"@id": Pattern}, for somebody who comes later
    stake_words: Any = None  # stake_words(what a side has at stake) -> words, for when that changes
    foe_at: dict             # id(foe) -> where they are, on their way to another place

    def __init__(self, font, small, panel, audio=None, screen_size=(1280, 720)):
        super().__init__(font, small, panel, audio, screen_size)
        self.at: Any = {}         # seat -> their Member or PartyFoe
        self.ended = True
        self.watching = False
        self.foe_at = {}

    # --- Starting ---

    def start_fight(self, begin, stakes, world, on_end=None, net=None, choose_time=30, patterns=None, look_for=None, alert=None,
                    lock=None, spells=None, own=None, blocked=None, fit=None, stake_words=None):
        """look_for(entry of "who") -> (Sheet or None, form). own: {seat: {"@id": Pattern}}. blocked: as in duel.py."""
        self.watcher, self.coming = begin.get("watch") is True, begin.get("coming") is True   # (20.5c)
        self.run, self.fit, self.foe_at, self.stake_words = None, fit, {}, stake_words
        self.seat, self.team, self.stakes = begin.get("seat"), begin.get("team"), stakes
        self.net = net or (lambda action, **fields: None)
        self.own, self.blocked, self.patterns = own or {}, list(blocked or []), patterns
        self.choose_time, self.mode_of = choose_time, begin.get("mode")
        self.look_for = look_for or (lambda _who: (None, None))
        party, foes, self.at = [], [], {}
        self._take_in(listed(begin.get("who")), party, foes)
        them = names_of([f.name for f in foes if f.companion is None])
        intro = f"* A serious fight against {names_of([f.name for f in foes])}!"
        if self.watcher:
            intro = f"* {names_of([m.name for m in party if m.player])} against {them}!"
        elif begin.get("raid") is True:
            intro = f"* {them} attack{'s' if sum(f.companion is None for f in foes) == 1 else ''}!" if self.team == 2 else f"* An attack on {them}!"
        fight = Sides(BattleDef("party", [f.enemy.id for f in foes], intro=intro), [f.enemy for f in foes], party, flee=False)
        fight.foes = foes
        self.bag, self.runs, self.keys_wait, self.count = SimpleNamespace(items={}) if self.watcher else None, [], 0.0, 0
        self.boxes, self.done, self.watched = {}, set(), None
        self.began = 0.0
        self.hearts = {}
        self.watching = False
        self.asked, self.clock_until = [], None
        self.choosing = False
        self.my_bars, self.aims = [], {}
        self.news = ("", 0.0)
        self.away_until = self.verdict_until = None
        self.away_name = ""
        self.losers, self.fates, self.asking, self.picked, self.votes = [], {}, 0, 0, {}
        self.fell, self.ended, self.result = False, False, None
        self.wait_text = intro
        super().start(fight, world, on_end=on_end, game_over=False, rewards=False, spells=spells, alert=alert, lock=lock)
        self.box.close()
        self.queue, self.after, self.phase = [], None, "wait"
        for foe in foes:
            self.set_pose(foe, "intro")
        self._apply(begin.get("state") or {})
        self.last_hp = {id(m): m.hp for m in party}
        self.bars = {}

    def _take_in(self, who, party, foes):
        """The server's entries as people on the screen, added to a side each."""
        for entry in who:
            if not isinstance(entry, dict) or type(entry.get("seat")) is not int:
                continue
            sheet, form = self.look_for(entry)
            name, mine = str(entry.get("name") or "?")[:20], entry.get("owner") == self.seat
            if entry.get("team") == self.team:
                one: Any = Member(name, 1, 1, 0, 0, sheet=sheet, player=entry.get("companion") is None, pid=entry.get("id"),
                                  remote=entry.get("companion") is None and not mine)
                if entry.get("companion") is not None:
                    one.companion, one.pid = [entry.get("id"), entry["companion"]], None
                    one.chooser = None if mine else entry.get("id") or -1
                party.append(one)
            else:
                one = PartyFoe(EnemyDef(f"seat{entry['seat']}", name, scale=3, tires=False), len(foes))
                one.sheet, one.companion = sheet or placeholder_sheet(), entry.get("companion")
                foes.append(one)
            one.seat, one.owner, one.form, one.out = entry["seat"], entry.get("owner"), form, None
            self.at[entry["seat"]] = one

    def _joined(self, data):
        """(20.5c) Somebody came to help, as this turn begins."""
        new = [e for e in listed(data.get("who")) if isinstance(e, dict) and e.get("seat") not in self.at]
        raw = data.get("own") if isinstance(data.get("own"), dict) else {}
        for seat, patterns in raw.items():
            if str(seat).isdigit() and self.fit is not None:
                self.own[int(seat)] = self.fit(patterns)
        party, foes = self.fight.party, self.fight.foes
        self._take_in(new, party, foes)
        self._apply(data.get("state") if isinstance(data.get("state"), dict) else {})
        for entry in new:
            one: Any = self.at.get(entry.get("seat"))
            if isinstance(one, Member):
                self.last_hp[id(one)] = one.hp
                self.arrivals[id(one)] = self.time
        self._news(f"{names_of([str(e.get('name') or '?')[:20] for e in new])} joins the fight!")

    def _apply(self, state):
        fight = self.fight
        fight.old_spells = state.get("old_spells") is True
        fight.off = frozenset(a for a in listed(state.get("off")) if isinstance(a, str))
        fight.built_rules, fight.between_players = ba.rules_from(state.get("built_rules")), True
        tp = listed(state.get("tp"))
        if len(tp) == 2 and type(tp[self.team - 1]) is int:
            fight.tp = tp[self.team - 1]
        for data in listed(state.get("sides")):
            one: Any = self.at.get(data.get("pid")) if isinstance(data, dict) else None
            if one is None:
                continue
            for key in ("hp", "max_hp", "at", "df", "lv"):
                if type(data.get(key)) is int:
                    setattr(one, key, data[key])
            take_kind(one, data)
            one.buffs = clean_buffs(data.get("buffs"))
            one.charging = 0 if data.get("charging") is True else None
            one.out = data.get("out") if data.get("out") in ("gave_up", "left", "ran") else None
            one.rogue = data.get("rogue") is True
            one.attacks = [a for a in listed(data.get("attacks")) if isinstance(a, str)]
            if isinstance(one, Member):
                one.spells = [s for s in listed(data.get("spells")) if s in DUEL_SPELLS]
                one.defending = data.get("defending") is True
                one.soul, one.left = soulstates.clean(data.get("soul")), bool(one.out)
            else:
                one.enemy.attack, one.enemy.defense = one.at, one.df
                one.spared = one.spared or bool(one.out)      # (they fade away)
        self.run = state["run"] if _is_number(state.get("run")) and not self.watcher else None   # (20.5c)
        if isinstance(state.get("bag"), dict):
            self.bag = SimpleNamespace(items={k: n for k, n in state["bag"].items() if type(n) is int and n > 0})
        fight.state, fight.items = self.bag, self.world.items() if self.world is not None else None

    def _tell(self, kind, **fields):
        if not self.ended and not self.watcher:
            self.net("tell", data=dict({"k": kind}, **fields))

    def _me(self):
        return self.at[self.seat]

    # --- Choosing: you, then your companions ---

    def _start_turn(self):
        pass   # (the server says when)

    def _mine(self):
        """The indexes in the party that are picked for here, and can act."""
        return [i for i, m in enumerate(self.fight.party) if m.owner == self.seat and not m.down and not m.rogue]

    def _choose(self, data):
        self._cut_short()
        self._new_turn_poses()
        self.plans, self.chosen, self.aims, self.choosing = {}, {}, {}, True
        up = names_of([self.at[s].name for s in listed(data.get("rose")) if s in self.at])
        foes = [f.name for f in self.fight.foes_left]
        self.flavor = f"* {up} got back up!" if up else f"* {names_of(foes)} square{'s' if len(foes) == 1 else ''} up."
        self.asked = listed(data.get("seats"))
        self._clock(data)
        self.member = -1
        self._next_member()

    def _clock(self, data):
        left = data.get("left")
        self.clock_until = self.time + left if isinstance(left, (int, float)) and not isinstance(left, bool) else None

    def _next_member(self):
        later = [i for i in self._mine() if i > self.member and i not in self.plans]
        if not later:
            self.phase, self.wait_text = "wait", "* ..."
            return
        self.phase, self.member = "choose", later[0]
        self.mode, self.cursor = "commands", 0
        self.commands = self._commands(self.fight.party[self.member])

    def _previous_member(self):
        was = self.member
        super()._previous_member()
        if self.member != was:
            self._tell("plan", seat=self.fight.party[self.member].seat, plan=None)

    def _back_to_picking(self):
        """X while waiting: the last pick is taken back."""
        index = max(self.plans)
        if any(plan[0] == "giveup" for plan in self.plans.values()):   # (that picked for everyone of yours)
            index = self.fight.party.index(self._me())
        for i in [i for i in self.plans if i >= index]:
            del self.plans[i]
            self._drop_ready(self.fight.party[i])
            self._tell("plan", seat=self.fight.party[i].seat, plan=None)
        self.phase, self.member = "choose", index
        self.commands = self._commands(self.fight.party[index])
        self.mode, self.cursor = "commands", self._came_from()

    def _commands(self, member):
        """A companion can't offer a draw or give up: that's up to its player."""
        return [(name, ok and (name != "SPARE" or member.player)) for name, ok in super()._commands(member)]

    def _describe(self, spell):
        if isinstance(spell, ba.Built):
            return super()._describe(spell)
        duel = getattr(spell, "duel", "") if spell.kind not in ("courage", "charge", "boost", "heal") else ""   # (those are for a side)
        return "Their next attack goes for the one who drew it, and does half the damage." if spell.kind == "draw" else duel or spell.description

    def _pattern(self, attacker, pattern_id):
        found: Any = None
        if isinstance(pattern_id, str) and pattern_id.startswith(OWN):
            found = self.own.get(getattr(self.at.get(attacker), "owner", None), {}).get(pattern_id)
        elif self.patterns is not None:
            found = self.patterns.get(pattern_id)
        return found

    def _options(self):
        if self.mode == "attack":
            member, out = self.fight.party[self.member], []
            for attack in member.attacks:
                pattern = self._pattern(member.seat, attack)
                out.append((pattern.name if pattern is not None else attack, "yours" if attack.startswith(OWN) else "", True))
            return out + ([(name, "can't use here", False) for name, _reason in self.blocked] if member is self._me() else [])
        if self.mode == "mercy":
            return [("Offer a draw", "", True), ("Give up", "", True)] + (
                [("Run away", f"{round(self.run * 100)}%", True)] if self.run is not None else [])   # (20.5c)
        return super()._options()

    def _confirm(self):
        member = self.fight.party[self.member]
        if self.mode == "enemy" and self.fight.foes_left:
            self._sound("click")
            self.aims[member.seat] = self.fight.foes_left[self.cursor]
            self.mode, self.cursor = "attack", 0
            return None
        if self.mode == "attack":
            if self.cursor < len(member.attacks):
                self._sound("click")
                self._plan(["fight", member.attacks[self.cursor], self.aims[member.seat].seat])
            else:
                self._sound("hover")
            return None
        if self.mode == "mercy":
            self._sound("click")
            self._plan([("spare", "giveup", "run")[self.cursor]])
            return None
        if self.mode == "commands" and self.commands[self.cursor] == ("SPARE", True):
            self.chosen[self.member] = self.cursor
            self._sound("click")
            self.mode, self.cursor = "mercy", 0
            return None
        return super()._confirm()

    def _back(self):
        if self.mode == "attack":
            self._sound("hover")
            self.mode, self.cursor = "enemy", 0
            return
        super()._back()

    def _plan(self, plan):
        member = self.fight.party[self.member]
        self.show_ready(member, plan_look(plan, member))
        self.plans[self.member] = plan
        self._tell("plan", seat=member.seat, plan=self._as_sent(plan))
        if plan[0] == "giveup":   # (your companions go with you)
            for i in self._mine():
                if i not in self.plans:
                    self.plans[i] = ("defend",)
                    self._tell("plan", seat=self.fight.party[i].seat, plan=["defend"])
        self._next_member()

    @staticmethod
    def _as_sent(plan):
        """A pick from the menus (battlescreen's tuples, with people in them) as the server takes it."""
        if isinstance(plan, list):
            return plan
        if plan[0] == "act":
            return ["check", plan[1].seat]
        if plan[0] in ("spell", "item"):
            return [plan[0], plan[1], plan[2].seat] + list(plan[3:4])
        return [plan[0]]

    def _blocked_picked(self):
        return self.mode == "attack" and self.phase == "choose" and self.cursor >= len(self.fight.party[self.member].attacks)

    def _buttons_stay(self):
        return not self._blocked_picked()

    def _draw_menu(self, surface):
        super()._draw_menu(surface)
        if self._blocked_picked():
            _name, reason = self.blocked[self.cursor - len(self.fight.party[self.member].attacks)]
            rect, line_h = self.box.bottom_rect, self.small.get_height() + 2
            lines = wrap_text(self.small, reason, rect.width - 60)[:2]
            back = pygame.Rect(rect.x, rect.y - 12 - len(lines) * line_h, rect.width, len(lines) * line_h + 8)
            surface.fill((0, 0, 0), back)
            for i, line in enumerate(lines):
                surface.blit(self.small.render(line, True, GREY), (rect.x + 30, back.y + 4 + i * line_h))

    # --- What happened, and the timing bars ---

    def _cut_short(self):
        self.box.close()
        self.queue, self.after = [], None
        self.wave, self.watched, self.watching = None, None, False
        self.lock(False)
        self.alert(False)

    def _resolved(self, data):
        self._cut_short()
        self.choosing, self.clock_until = False, None
        for seat, what in (data["did"].items() if isinstance(data.get("did"), dict) else ()):
            one: Any = self.at.get(int(seat)) if str(seat).isdigit() else None
            pose = {"fight": "fight_ready", "act": "act", "magic": "magic", "item": "item", "defend": "defend", "spare": "act"}.get(what)
            if one is not None and pose is not None and not one.down:
                self.set_pose(one, pose)
        self._show_built(listed(data.get("built")))
        self._show_hits(data)
        self.my_bars = [s for s in listed(data.get("bars")) if s in self.at and self.at[s].owner == self.seat]
        self._messages(_lines(data), self._start_fights)

    def _show_built(self, shown):
        """What a built ability looks and sounds like, on whoever it's for."""
        for entry in shown[:6]:
            user = self.at.get(entry[0]) if isinstance(entry, list) and len(entry) == 2 else None
            built = ba.clean(getattr(user, "built", None))
            if built is None:
                continue
            ours = [m for m in self.fight.party if not m.down] if isinstance(user, Member) else self.fight.foes_left
            theirs: Any = self.fight.foes_left if isinstance(user, Member) else [m for m in self.fight.party if not m.down]
            on = []
            for part in built["parts"]:
                foe = ba.PARTS[part["part"]].foe
                on += (theirs if foe else ours) if part.get("all") else [self.at.get(entry[1])] if foe else [user]
            self.show_built(built, [one for one in on if one is not None] or [user])

    def _show_hits(self, data):
        for hit in listed(data.get("hits"))[:8]:
            foe = self.at.get(hit[0]) if isinstance(hit, list) and len(hit) == 2 and type(hit[1]) is int else None
            if isinstance(foe, PartyFoe):   # (your side's numbers come from their HP changing)
                self.number_on_foe(foe, hit[1], None)
                self._react(foe)
                self._sound("hurt")

    def _start_fights(self):
        """Your timing bars, one after the other; then the server hears that you're ready."""
        if self.my_bars:
            self.striker = self.at[self.my_bars.pop(0)]
            aim: Any = self.aims.get(self.striker.seat)
            self.target = aim if aim is not None and not aim.down else next(iter(self.fight.foes_left), self.fight.foes[0])
            self.phase, self.bar, self.struck, self.bar_wait, self.defeat_line = "fight", 0.0, False, 0.0, None
            return
        self.phase, self.wait_text = "wait", "* ..."
        self._tell("ready")

    def _strike(self, accuracy):
        self.set_pose(self.striker, "fight")
        self.struck, self.bar_wait, self.defeat_line = True, 0.7, None
        x, y = self._foe_spot(self.target)
        self.numbers.append(effects.Number("GREAT!" if (accuracy or 0) > 0.8 else "OK" if accuracy else "MISS",
                                           WHITE if accuracy else GREY, x - 30, y - 50, self.time))
        self._tell("bar", seat=self.striker.seat, accuracy=accuracy)

    # --- Everyone dodges at once ---

    def _attack_all(self, data):
        self._cut_short()
        self.choosing, self.clock_until = False, None
        self.count, self.began = data.get("a"), self.time
        self.runs, self.keys_wait, self.hearts = [], 0.0, {}
        self.boxes = {box["dodger"]: box for box in listed(data.get("boxes"))
                      if isinstance(box, dict) and box.get("dodger") in self.at and isinstance(box.get("hits"), list)}
        self.done = set()
        for box in self.boxes.values():
            for hit in box["hits"]:
                attacker: Any = self.at.get(hit[0]) if isinstance(hit, list) and len(hit) == 4 else None
                if attacker is not None and attacker.owner != self.seat:
                    self.set_pose(attacker, "fight")
        if self.seat in self.boxes:
            self.wave, self.watching, self.phase = self._wave_of(self.boxes[self.seat]), False, "bullets"
            self.wave_began = self.time
            self._ready_soul(self.wave)
            self.lock(True)
            if self.wave is None:
                self._mine_over()
        else:
            self._watch_next()

    def _wave_of(self, box) -> Any:
        attacks = []
        for hit in box["hits"]:
            if isinstance(hit, list) and len(hit) == 4:
                attacker, pattern_id, strength, target = hit
                pattern = self._pattern(attacker, pattern_id) or (self.patterns.get("rain") if self.patterns is not None else None)
                if pattern is not None:
                    attacks.append((pattern, strength if isinstance(strength, (int, float)) else STRENGTH_LOW, (attacker, target)))
        return Wave(attacks, seed=box["seed"] if type(box.get("seed")) is int else 0, states=self.states) if attacks else None

    def _mine_over(self):
        """Your own box is over: the others may still be dodging."""
        self.lock(False)
        self.done.add(self.seat)
        self._watch_next()

    def _watch_next(self):
        """Somebody else's box: one you attacked first, then your side's."""
        def first(dodger):
            hits = self.boxes[dodger]["hits"]
            return not any(self.at.get(h[0]) is not None and self.at[h[0]].owner == self.seat for h in hits), isinstance(self.at[dodger], PartyFoe)
        left = sorted((s for s in self.boxes if s != self.seat and s not in self.done), key=first)
        self.wave, self.watched, self.watching = None, None, False
        for seat in left:
            wave = self._wave_of(self.boxes[seat])
            if wave is None:
                continue
            wave.ghost = True
            wave.run_to(self.time - self.began)
            if not wave.done:
                self.wave, self.watched, self.watching, self.phase = wave, seat, True, "bullets"
                self.wave_began = self.time - wave.time
                return
        self.phase, self.wait_text = "wait", "* ..."

    def _targets_of(self, seat):
        return [self.at[h[3]] for h in self.boxes[seat]["hits"] if isinstance(h, list) and len(h) == 4 and h[3] in self.at]

    def _update_bullets(self, dt, keys):
        wave: Any = self.wave
        if wave is None:
            return
        if self.watching:
            heart: Any = self.hearts.get(self.watched)
            if heart is not None:
                wave.soul.x, wave.soul.y = heart[0], heart[1]
            wave.update(dt, (0, 0))
            if wave.done or self.watched in self.done:
                self._watch_next()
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
            self._tell("keys", a=self.count, runs=self.runs)
            self.runs, self.keys_wait = [], 0.0
        if wave.done or self.seat in self.done:
            self._mine_over()

    # --- Who's hurt ---

    def _hurt(self, seat, damage, by):
        one = self.at.get(seat)
        if isinstance(one, PartyFoe):
            self.number_on_foe(one, damage, self.at.get(by) if isinstance(self.at.get(by), Member) else None)
            self._react(one)
            self.set_pose(one, "hurt")
        elif one is not None:
            self.set_pose(one, "hurt")
        self._sound("hurt")

    def _parried(self, seat, damage, by):
        """A bullet that went back to whoever sent it (seat)."""
        self._hurt(seat, damage, by)
        if self.at.get(by) is not None and not self.at[by].down:
            self.set_pose(self.at[by], "fight")
        one = self.at.get(seat)
        if isinstance(one, PartyFoe):
            self._pop(one, "PARRY!", PARRY_COLOUR)

    def _foe_frame(self, foe, sheet, animation):
        pose, t = self.member_pose(foe)
        return sheet.battle_frame(pose, t, foe.form, facing="left")

    # --- The end ---

    def _stand_by(self):
        self._cut_short()
        self.choosing = False
        self.plans, self.clock_until = {}, None
        self.phase, self.wait_text = "wait", "* ..."
        self.aside_until = 0.0

    def _verdict(self, data):
        self._stand_by()
        self.away_until = None
        self._show_hits(data)
        lines, how, winner = _lines(data), data.get("how"), data.get("winner")
        if how in ("draw", "ran"):
            self._messages(lines, lambda: setattr(self, "phase", "wait"))
            return
        self.losers = [s for s in listed(data.get("losers")) if s in self.at]
        self._clock(data)
        self.verdict_until, self.clock_until = self.clock_until, None
        pickers = [s for s in listed(data.get("pickers")) if s in self.at]
        won = winner == self.team
        for one in self.fight.party if won else self.fight.foes:
            if not one.down:
                self.set_pose(one, "victory")
        them = names_of([self.at[s].name for s in self.losers])
        if self.watcher:   # (20.5c)
            lines = lines + ([f"* {them} can't fight any more."] if how == "won" else [f"* {them} didn't come back in time."] if how == "left" else [])
        elif how == "won":
            lines = lines + [f"* {them} can't fight any more." if won else "* Your side can't fight any more."]
        elif how == "left":
            lines = lines + [f"* {them} didn't come back in time." if won else "* That took too long to come back."]
        if won and self.seat in pickers and self.losers:
            self.fates, self.asking, self.picked, self.votes = {}, 0, 0, {}
            self._messages(lines, lambda: setattr(self, "phase", "verdict"))
            return
        self.wait_text = f"* It's up to {names_of([self.at[s].name for s in pickers]) or 'the others'} now..."
        self._messages(lines, lambda: setattr(self, "phase", "wait"))

    def _decide(self):
        """SPARE or FINISH, for one after the other."""
        self.fates[self.losers[self.asking]] = self.picked == 0
        self._sound("click")
        self.asking += 1
        self.picked = 0
        if self.asking >= len(self.losers):
            self._tell("verdict", spare={str(s): fate for s, fate in self.fates.items()})
            self.phase, self.wait_text = "wait", "* Waiting for the others to choose..." if self.mode_of == "vote" else "* ..."

    def finish(self, outcome: Any, lines, finished=()):
        """The server's last word. outcome: "won", "lost" or "draw"; finished: the names of those who were."""
        if self.wave is not None or self.phase != "messages":
            self._stand_by()
        self.ended, self.away_until, self.verdict_until = True, None, None
        self.result = self.outcome = outcome
        self.fell = outcome == "lost" and self._me().name in finished
        for foe in self.fight.foes:
            if outcome == "won" and self.at.get(foe.owner) is not None and self.at[foe.owner].name in finished:
                foe.spared, foe.defeated = False, True      # (up in dust, companions too)
        self._messages(list(lines), self._break if self.fell else lambda: self._finish(None))

    def watch_over(self, text):
        """(20.5c) The fight you watched is over."""
        if self.wave is not None or self.phase != "messages":
            self._stand_by()
        self.ended, self.away_until, self.verdict_until, self.coming = True, None, None, False
        self.result = self.outcome = "draw"
        self._messages([f"* {text}"] if text else [], lambda: self._finish(None))

    def stop_watching(self, told=False):
        """Back to the room, at once. told: the server knows."""
        if not self.active or not self.watcher:
            return
        if not told:
            self.net("unwatch")
        self.lock(False)
        self.alert(False)
        self.ended, self.outcome = True, "watched"
        self._finish_now(None)

    def _break(self):
        x, y = self._member_spot(self._me())
        self.phase, self.shatter_time, self.shards, self.heart_at = "shatter", 0.0, [], (x, y - 40)
        self._sound("break")

    def _finish(self, choice):
        if self.fell and self.phase == "gameover":
            self._finish_now(choice)
            return
        super()._finish(choice)

    def leave(self):
        if self.active and not self.ended:
            self.ended = True
            self.net("unwatch" if self.watcher else "leave")

    @property
    def shared(self):
        return self.active

    @property
    def chat_free(self):
        return self.watcher or super().chat_free or (self.active and self.phase == "wait" and not self.box.active)

    # --- The server ---

    def receive(self, message):
        data: Any = message.get("data") if isinstance(message.get("data"), dict) else {}
        kind = data.get("k")
        if not self.active or message.get("do") != "data" or self.ended:
            return
        if message.get("shared"):
            if kind == "soul" and _is_number(data.get("x")) and _is_number(data.get("y")):
                self.hearts[data.get("seat")] = (data["x"], data["y"], self.time, soulstates.clean(data.get("c")), data.get("f") == 1)
            return
        if isinstance(data.get("state"), dict):
            self._apply(data["state"])
        if len(listed(data.get("stakes"))) == 2 and self.stake_words is not None:   # (20.5c: somebody came, or ran)
            words = [self.stake_words(stake) for stake in data["stakes"]]
            self.stakes = tuple(words if self.team == 1 else words[::-1])
        if kind in ("choose", "resolve", "charge", "attack"):
            self.away_until = None
        seat, damage, by = data.get("seat"), data.get("damage"), data.get("by")
        if kind == "choose":
            self._choose(data)
        elif kind == "waiting":
            self.asked = listed(data.get("seats"))
            self._clock(data)
        elif kind == "resolve":
            self._resolved(data)
        elif kind == "charge":
            self._cut_short()
            self._show_hits(data)
            self.my_bars = []
            self._messages(_lines(data), self._start_fights)
        elif kind == "attack":
            self._attack_all(data)
        elif kind == "boxdone":
            self.done.add(seat)
        elif kind == "hurt" and type(damage) is int:
            self._hurt(seat, damage, by)
        elif kind == "parry" and type(damage) is int:
            self._parried(seat, damage, by)
        elif kind == "gone":
            left = data.get("left")
            self._news(f"{data.get('name')}'s connection is gone. They have {round(left) if _is_number(left) else 0} seconds to come back.")
        elif kind == "back":
            self._news(f"{data.get('name')} is back.")
        elif kind == "out" and self.at.get(seat) is not None:
            self._news(f"{self.at[seat].name} is out of the fight.")
        elif kind == "paused":
            self._stand_by()
            self.away_name = str(data.get("name") or "They")[:20]
            self.away_until = self.time + (data["left"] if _is_number(data.get("left")) else 0)
        elif kind == "verdict":
            self._verdict(data)
        elif kind == "votes" and isinstance(data.get("votes"), dict):
            self.votes = data["votes"]
        elif kind == "joined":   # (20.5c)
            self._joined(data)
        elif kind == "coming":
            self._news(f"{data.get('name')} is coming to help!")

    def _news(self, text):
        self.news = (str(text)[:120], self.time)

    # --- Keys and time ---

    def handle_event(self, evt):
        if self.active and evt.type == pygame.KEYDOWN and not self.ended:
            if self.watcher and evt.key in BACK:   # (20.5c: who's coming to help is in it already)
                if not self.coming:
                    self.stop_watching()
                return True
            if self.phase == "verdict":
                if evt.key in LEFT + RIGHT:
                    self.picked = 1 - self.picked
                    self._sound("hover")
                elif evt.key in CONFIRM:
                    self._decide()
                elif evt.key in BACK and self.asking > 0:
                    self.asking -= 1
                    self.picked = 0 if self.fates.pop(self.losers[self.asking], True) else 1
                    self._sound("hover")
                return True
            if self.phase == "wait":
                if evt.key in BACK and self.plans and self.choosing:
                    self._back_to_picking()
                    self._sound("hover")
                return True
        return super().handle_event(evt)

    def update(self, dt, keys):
        super().update(dt, keys)
        if self.active and self.fell and self.phase == "gameover":
            self._finish(None)
        elif self.active and self.phase == "wait" and self.away_until is not None:
            left = max(0, round(self.away_until - self.time))
            self.wait_text = f"* {self.away_name} is gone. Waiting for them... {left}"
        elif self.active and self.phase == "wait" and self.choosing:
            slow = names_of([self.at[s].name for s in self.asked if s in self.at and s != self.seat])
            if self.watcher:   # (20.5c)
                self.wait_text = f"* Waiting for {slow}..." if slow else "* ..."
                return
            down = "" if self.plans else "You're down. " if self._me().hp <= 0 and not self._me().out else ""
            self.wait_text = f"* {down}Waiting for {slow}..." if slow else f"* {down}..."
            if self.plans:
                self.wait_text += "  (X: change your mind)"

    # --- Drawing ---

    def draw(self, surface):
        super().draw(surface)
        if not self.active or self.phase in ("shatter", "gameover"):
            return
        dy = self._ui_dy()
        if self.phase == "wait":
            rect = self.box.bottom_rect.move(0, dy)
            surface.blit(self.menu_back, rect)
            surface.blit(self.font.render(fit_line(self.font, self.wait_text or "* ...", self._names_here(), rect.width - 80), True, WHITE), (rect.x + 40, rect.y + 30))
        elif self.phase == "verdict":
            self._draw_verdict(surface, dy)
        if self.phase in ("choose", "wait") and self.clock_until is not None and len(self.asked) == 1:
            draw_clock(surface, self.small, self.clock_until - self.time, dy)
        if self.phase in ("verdict", "wait") and self.verdict_until is not None and not self.ended:
            draw_clock(surface, self.small, self.verdict_until - self.time, dy)
        if self.watcher and not self.ended:   # (20.5c)
            self._draw_watching(surface)
        text, when = self.news
        if text and self.time - when < NEWS_TIME:
            image = self.small.render(fit_line(self.small, text, self._names_here(), UNDER_W), True, YELLOW)
            back = image.get_rect(midtop=(self.size[0] // 2, 14)).inflate(20, 10)
            surface.fill((0, 0, 0), back)
            surface.blit(image, (back.x + 10, back.y + 5))

    def _draw_watching(self, surface):
        words = "In it from the next turn" if self.coming else "Watching  (X: stop)"
        image = self.small.render(words, True, GREY)
        surface.fill((0, 0, 0), (24, 10, image.get_width() + 12, image.get_height() + 6))
        surface.blit(image, (30, 13))

    def _foe_spot(self, foe):
        at: Any = self.foe_at.get(id(foe))
        return (round(at[0]), round(at[1])) if at is not None else super()._foe_spot(foe)

    def _motion(self, dt):
        super()._motion(dt)
        for foe in self.fight.foes:   # (20.5c: to their places, when somebody comes to help them)
            x, y = super()._foe_spot(foe)
            at: Any = self.foe_at.get(id(foe))
            k = 1.0 if at is None or not ui.ANIMATIONS else 1.0 - math.exp(-FOE_STEP * dt)
            self.foe_at[id(foe)] = (x, y) if at is None else (at[0] + (x - at[0]) * k, at[1] + (y - at[1]) * k)
        for foe in self.fight.foes:
            self._slide(id(foe), max(0, foe.hp), foe.max_hp, dt)

    def _draw_status(self, surface):
        """Everyone's HP in one row: your side, then theirs, with what each has at stake above."""
        party, foes = self.fight.party, self.fight.foes
        total = (len(party) + len(foes)) * BOX_W + (len(party) + len(foes) - 2) * GAP + MIDDLE
        x = left = (self.size[0] - total) // 2
        for i, one in enumerate(list(party) + list(foes)):
            self._draw_box(surface, pygame.Rect(x, BOXES_Y, BOX_W, 46), one, self.phase == "choose" and i == self.member)
            x += BOX_W + (MIDDLE if i == len(party) - 1 else GAP)
        if any(words != "nothing" for words in self.stakes):
            for i, words in enumerate(self.stakes):
                image = self.small.render(fit_text(self.small, f"Stake: {words}", total // 2 - 20), True, GREY)
                back = pygame.Rect(left if i == 0 else left + total - image.get_width() - 8, BOXES_Y - 28, image.get_width() + 8, 26)
                surface.fill((0, 0, 0), back)
                surface.blit(image, (back.x + 4, back.y))

    def _draw_box(self, surface, rect, who, active):
        when: Any = self.box_shakes.get(id(who))
        if when is not None:
            if self.time - when >= BOX_SHAKE[0]:
                del self.box_shakes[id(who)]
            else:
                rect = rect.move(effects.shake(self.time - when, BOX_SHAKE[0], effects.gentle_shake(BOX_SHAKE[1], BOX_SHAKE[0])[0]), 0)
        pygame.draw.rect(surface, (0, 0, 0), rect)
        pygame.draw.rect(surface, YELLOW if active else GREY, rect, width=2)
        shown, lag, _wait = self.bars.get(id(who)) or (max(0, who.hp), max(0, who.hp), 0)
        words = "OUT" if who.out else "DOWN" if who.hp <= 0 else f"{round(shown)}/{who.max_hp}"
        value = self.small.render(words, True, DOWN_RED if who.down else WHITE)
        surface.blit(value, (rect.right - 8 - value.get_width(), rect.y + 3))
        name = short_name(self.small, who.name, rect.width - 24 - value.get_width())
        surface.blit(self.small.render(name, True, YELLOW if active else GREY if who.out else WHITE), (rect.x + 8, rect.y + 3))
        bar = pygame.Rect(rect.x + 8, rect.y + 28, rect.width - 16, 10)
        surface.fill(HP_BG, bar)

        def width_of(v: float):
            return round(bar.width * max(0.0, min(float(who.max_hp), v)) / max(1, who.max_hp))
        if lag > shown:
            surface.fill(LAG_COLOUR, (bar.x, bar.y, width_of(lag), bar.height))
        surface.fill((255, 255, 0), (bar.x, bar.y, width_of(shown), bar.height))
        self._draw_buffs(surface, rect, who)

    def _draw_bullets(self, surface, soul=True):
        if self.wave is None:
            return None
        left, top, width, height = self.wave.box
        if not self.watching:
            super()._draw_bullets(surface, soul)
            others = [t.name for t in self._targets_of(self.seat) if t is not self._me()]
            if others:
                mine = [self._me().name] if self._me() in self._targets_of(self.seat) else []
                self._under_box(surface, f"Dodging for {names_of(mine + list(dict.fromkeys(others)))}")
            return None
        pygame.draw.rect(surface, (0, 0, 0), (left, top, width, height))
        pygame.draw.rect(surface, WHITE, (left - 4, top - 4, width + 8, height + 8), width=4)
        souldraw.draw_under(surface, self.wave)
        for b in self.wave.bullets:
            if left - b.r <= b.x <= left + width + b.r and top - b.r <= b.y <= top + height + b.r:
                souldraw.draw_bullet(surface, b, self._bullet_image(b.image) if b.image else None)
        heart: Any = self.hearts.get(self.watched)
        who = self.at[self.watched]
        if heart is not None:
            souldraw.draw_soul(surface, heart[0], heart[1], heart[3], outline=self.wave.state, size=who.soul_size,
                               flip=souldraw.soul_flip(self.wave, heart[4]))
        self._under_box(surface, f"{who.name} is dodging!")
        return None

    def _under_box(self, surface, words):
        left, top, width, height = self.wave.box
        label = self.small.render(fit_line(self.small, words, self._names_here(), UNDER_W), True, GREY)
        surface.blit(label, label.get_rect(midtop=(left + width // 2, top + height + 14)))

    def _draw_verdict(self, surface, dy):
        rect = self.box.bottom_rect.move(0, dy)
        surface.blit(self.menu_back, rect)
        seat = self.losers[min(self.asking, len(self.losers) - 1)]
        name, many = self.at[seat].name, len(self.losers) > 1
        surface.blit(self.font.render(fit_line(self.font, f"* What happens to {name}?", (name,), rect.width - 220), True, WHITE), (rect.x + 40, rect.y + 22))
        if many:
            count = self.small.render(f"{self.asking + 1} of {len(self.losers)}", True, GREY)
            surface.blit(count, (rect.right - 40 - count.get_width(), rect.y + 30))
        for i, word in enumerate(VERDICTS):
            image = self.font.render(word, True, (YELLOW if i == 0 else RED) if i == self.picked else WHITE)
            x = rect.x + rect.width * (1 + 2 * i) // 4 - image.get_width() // 2
            surface.blit(image, (x, rect.y + 70))
            if i == self.picked:
                _heart(surface, *ui.GLIDE.at((id(self), "verdict"), x - 34, rect.y + 78))
        said = [f"{self.at[int(s)].name}: {VERDICTS[0 if vote[str(seat)] else 1]}" for s, vote in self.votes.items()
                if str(s).isdigit() and int(s) in self.at and int(s) != self.seat and isinstance(vote, dict) and str(seat) in vote]
        lines = [f"{name} stays here with a little HP, and keeps their stake." if self.picked == 0 else
                 f"{name} wakes up where they last saved. What they put at stake is lost."] + ([", ".join(said)] if said else [])
        for i, line in enumerate(lines):
            surface.blit(self.small.render(fit_line(self.small, line, self._names_here(), rect.width - 80), True, GREY), (rect.x + 40, rect.bottom - 44 - 24 * (len(lines) - 1 - i)))


def _lines(data):
    return [line for line in listed(data.get("lines")) if isinstance(line, str)][:12]


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)
