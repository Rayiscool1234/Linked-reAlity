"""The battle screen (step 13): what you see and press during a battle (battle.py has
the rules, bullets.py the dodging).

    screen = BattleScreen(font, small_font, panel, audio)
    screen.start(fight, world, on_end=..., game_over=False, rewards=True, spells=None,
                 alert=chat_alert, lock=chat_lock)
    every event: screen.handle_event(evt);  every frame: screen.update(dt, keys); screen.draw(surface)
    on_end(outcome, choice): outcome "won", "spared", "fled" or "lost"; choice after a Game
    Over: "respawn" or "title" (None otherwise). Stats are already changed by then.

A turn: each of your party picks an action (FIGHT, ACT for you, MAGIC, ITEM, SPARE, which
also holds Flee, and DEFEND), with arrow keys, Z or Enter to choose and X or Shift to go
back. Rogue allies act on their own. Then the actions happen: their lines, then every
FIGHT's timing bar (press Z as the line crosses the mark). The enemies say something,
chat shows a warning, and their attack starts: move the red soul with the arrow keys;
passing close to bullets fills TP.

(19d) Motion: a hit enemy flashes white and shakes, and its damage number pops out in the
SOUL colour of whoever hit it (COLOUR_NUMBERS, a Settings switch: white when it's off, or
for a hit that isn't from a player). Anyone on your side whose HP changes gets a number too
(red down, green up), and a hit flashes them and shakes their HP box; a hit on you of a
quarter of your max HP or more shakes the screen (only yours, in co-op). HP and TP bars slide
to their new values with a lighter strip for what was lost that catches up a moment later,
and the numbers count along; TP gained eases in (19e fix 1), quick at first and slowing as it
arrives, so the % counts up; the TP a spell would cost blinks while it's picked. The bullet
box grows or shrinks to each attack's size. The picked button nudges up. An attack's own
shakes, flashes and effects (patterns.py) play at their times. The party's boxes, the
buttons and the bottom panel slide up from below once the intro is over (hold_ui() while a
transition plays, show_ui() after it), and down again as the battle ends.
"""
import math
import random

import pygame

from battle import SPELLS, TP_MAX, give_drops, lose, win
import effects   # (19d)
import souldraw   # (19a)
import soulstates
from bullets import Wave
from sprites import READY, READY_POSES, placeholder_sheet
from textbox import HEART, HEART_RED, TextBox
from transitions import LEFT_EDGE
from tween import ease, lerp, lerp_colour
import ui   # (19d fix 1: ui.ANIMATIONS, ui.GLIDE)
from ui import DISABLED, GREY, WHITE, YELLOW, fit_text

CONFIRM = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER)
BACK = (pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT)
LEFT, RIGHT = (pygame.K_LEFT, pygame.K_a), (pygame.K_RIGHT, pygame.K_d)
UP, DOWN = (pygame.K_UP, pygame.K_w), (pygame.K_DOWN, pygame.K_s)
BAR = pygame.Rect(110, 560, 1060, 70)   # the FIGHT timing bar
BAR_TIME = 1.1                      # seconds for the line to cross the bar
TARGET_X = BAR.left + 60
TALK_TIME = 2.2
ORANGE = (255, 160, 64)
GREEN = (90, 230, 90)
RED = (255, 70, 70)
HP_BG = (120, 20, 20)
FACE_RIGHT = "right"
# (17c) Battle poses (sprites.BATTLE_POSES): which plan shows which, how long the ones that
# don't say (a repeating pose) last, and the ones held until they're cleared
POSE_OF_PLAN = {"act": "act", "spare": "act", "spell": "magic", "item": "item", "defend": "defend"}
POSE_TIMES = {"intro": 1.0, "fight": 0.6, "act": 0.8, "magic": 0.8, "item": 0.8, "hurt": 0.5}
# (17c fix 1) Ready poses ("fight_ready"...): held from choosing an action until it plays
# (FIGHT: until the strike), like DELTARUNE's; a look without one just stands, as before.
READY_OF_PLAN = {"fight": "fight", "act": "act", "check": "act", "spare": "act", "spell": "magic", "item": "item"}
HELD_POSES = ("defend", "victory") + tuple(action + READY for action in READY_POSES)
RESOLVED_POSES = set(POSE_OF_PLAN.values()) | {"fight" + READY}   # what co-op's resolve may say
MIN_POSE = 0.3
ARRIVE_TIME = 0.45                  # (19b) a player let into a co-op battle jumps in from the left
ARRIVE_JUMP = 60
COMMAND_W, COMMAND_GAP, COMMAND_Y = 168, 14, 442
# (19d) Motion
COLOUR_NUMBERS = True               # Settings: damage numbers in the attacker's SOUL colour (white when off)
FLASH_TIME = 0.28                   # a hit flashes white this long
SHAKE_TIME, FOE_SHAKE = 0.6, 6      # a hit enemy shakes side to side
BOX_SHAKE = (0.3, 5)                # an HP box when its owner is hit: seconds, pixels
BIG_HIT = 0.25                      # a hit of this much of your max HP shakes the screen
SCREEN_SHAKE = (0.35, 8)
LAG_WAIT = 0.35                     # the lighter strip waits this long before catching up
LAG_COLOUR = (255, 250, 190)        # what was just lost, on the HP bar
TP_LAG_COLOUR = (255, 220, 160)
BOX_TIME = 0.2                      # the bullet box growing or shrinking to its size
NUDGE, NUDGE_SPEED = 6, 90          # the picked button rises this many pixels (this fast)
UI_TIME = 0.33                      # the party's boxes and the buttons sliding up or down
UI_DROP = 340                       # how far below they start
TP_SLIDE = 110                      # the TP bar slides in from the left
TP_RISE = 5.0                       # (19e fix 1) TP gained eases in: the gap closes at this rate (per second)...
TP_RISE_MIN = 10.0                  # ...and never slower than this many % a second, so it always arrives
HEAL = (110, 255, 110)
PARTY_RED = (255, 80, 80)


class BattleScreen:
    def __init__(self, font, small, panel, audio=None, screen_size=(1280, 720)):
        self.font, self.small = font, small
        self.audio = audio
        self.size = screen_size
        self.box = TextBox(font, panel, screen_size)      # the lines along the bottom
        self.box.grow = False   # (19d: it's part of the battle's panel, not a box that opens)
        self.menu_back = panel.build(self.box.bottom_rect.size)
        self.active = False
        self.fight = None
        self.big = None

    # --- Starting ---

    soul_fill = "red"   # (19a) your SOUL's colour (main.py sets it from your character)

    def start(self, fight, world=None, on_end=None, game_over=False, rewards=True, spells=None,
              alert=None, lock=None, background=None):
        """spells: the spell ids a server allows (None: any). alert(on) / lock(on): tell chat
        an attack is coming / has started. background: a Surface, or None for the grid."""
        self.fight = fight
        self.wave_began = 0.0
        self.world = world
        self.on_end = on_end
        self.game_over = game_over
        self.rewards = rewards
        self.allowed = None if spells is None else set(spells)
        self.alert = alert or (lambda on: None)
        self.lock = lock or (lambda on: None)
        self.background = background
        self.active = True
        self.time = 0.0
        self.hurt = {}            # foe index -> seconds of the hurt pose left
        self.poses = {}           # (17c) id(member) -> (battle pose, started, until or None while held)
        self.resolved_poses = []  # (17c) [[party index, pose]] the last resolve set (co-op sends them)
        self.fade = {}            # foe index -> 0..1 (spared / defeated ones fade away)
        self.wave = None
        self.bullet_images = {}   # name -> Surface (a world's bullets/)
        self.bubbles = []
        self.flash = 0.0
        self.shards = []
        self.choice_index = 0
        self.outcome = None
        self.arrived = {id(m) for m in fight.party}   # (19b) who has been here: anyone new jumps in
        self.arrivals = {}        # (19b) id(member) -> when they started jumping in
        # (19d) Motion
        self.numbers = []         # effects.Number: damage and healing popping out
        self.flashes = {}         # ("foe", index) or ("member", id) -> when it was hit
        self.box_shakes = {}      # id(member) -> when their HP box started shaking
        self.screen_shake = None  # (when, seconds, pixels)
        self.screen_flash = None  # (when, seconds, colour): an attack's flash
        self.spots = []           # [kind, x, y, when, scale]: an attack's effects
        self.vanished = set()     # (19d fix 1) foes whose dust or sparkles have played
        self.tally = None         # (19d fix 1) (when, EXP, money, its name): counting up at a win
        self.last_hp = {id(m): m.hp for m in fight.party}
        self.bars = {}            # id(member) or "tp" -> [shown, lag, wait]
        self.nudges = {}          # command index -> how far up it is
        self.box_anim = None      # (when, from rect, to rect)
        self.last_box = None
        self.ui, self.ui_target = 0.0, 1.0   # the party's boxes and buttons: 0 below the screen, 1 up
        self.leaving = None       # (outcome's choice) while they slide away at the end
        you = self._you()
        if you is not None:
            you.soul = self.soul_fill   # (co-op tells the others, for the colour of your hits)
        for member in fight.party:
            self.set_pose(member, "intro")
        intro = fight.battle.intro or next((f.enemy.intro for f in fight.foes if f.enemy.intro), "") \
            or f"* {fight.foes[0].name} draws near!"
        self._messages([intro], self._start_turn)

    # --- Flow ---

    def _messages(self, lines, then):
        """Show lines one after another (Z moves on), then call then()."""
        self.phase = "messages"
        self.queue = [line for line in lines if line]
        self.after = then
        self._next_message()

    def _next_message(self, _choice=None):
        if not self.queue:
            self.box.close()
            after, self.after = self.after, None
            if after:
                after()
            return
        self.box.say(self.queue.pop(0), on_done=self._next_message)

    def _start_turn(self):
        self.phase = "choose"
        self.plans = {}
        self._new_turn_poses()
        self.member = -1
        self.flavor = self.fight.flavor()
        self._next_member()

    def _next_member(self):
        """On to the next party member who picks an action (rogue and fallen ones don't)."""
        party = self.fight.party
        self.member += 1
        while self.member < len(party) and (party[self.member].down or party[self.member].rogue
                                            or party[self.member].remote):
            self.member += 1
        if self.member >= len(party):
            self._resolve()
            return
        self.mode = "commands"
        self.cursor = 0
        self.commands = self._commands(party[self.member])

    def _previous_member(self):
        party = self.fight.party
        index = self.member - 1
        while index >= 0 and (party[index].down or party[index].rogue or party[index].remote):
            index -= 1
        if index < 0:
            return
        self.member = index
        self.plans.pop(index, None)
        self._drop_ready(party[index])
        self.mode = "commands"
        self.commands = self._commands(party[index])
        self.cursor = 0

    def _commands(self, member):
        fight = self.fight
        castable = [s for s in member.spells if self.allowed is None or s in self.allowed]
        commands = [("FIGHT", True)]
        if member.player:
            commands.append(("ACT", True))
        commands += [("MAGIC", bool(castable)), ("ITEM", bool(fight.usable_items())),
                     ("SPARE", True), ("DEFEND", True)]
        return commands

    def _resolve(self):
        """Everyone has chosen: Flee first, then the actions' lines, then the FIGHT bars."""
        fight, lines = self.fight, []
        if any(plan[0] == "flee" for plan in self.plans.values()):
            if fight.try_flee():
                self._end("fled")
                return
            lines.append("* You tried to run... but couldn't get away!")
        self.fighters = []
        self.resolved_poses = []
        self.spell_hits = []   # (19d) [party index, foe index, damage]: co-op shows the others
        for index, member in enumerate(fight.party):
            if member.down:
                continue
            plan = self.plans.get(index)
            pose = POSE_OF_PLAN.get(plan[0]) if plan else None
            if plan and plan[0] == "fight":   # (17c fix 1) ready until the strike
                pose = "fight" + READY
            if pose is not None and not member.rogue:
                self.set_pose(member, pose)
                self.resolved_poses.append([index, pose])
            if member.rogue:
                lines += fight.rogue_attack(member)
                continue
            plan = self.plans.get(index)
            if plan is None or plan[0] == "flee":
                continue
            kind = plan[0]
            if kind == "fight":
                self.fighters.append((member, plan[1]))
            elif kind == "act":
                foe, act = plan[1], plan[2]
                if not foe.gone:
                    lines += fight.act(member, foe, act)
            elif kind == "spell":
                spell_id, target = plan[1], plan[2]
                if fight.can_cast(member, spell_id, self.allowed) and not getattr(target, "gone", False):
                    before = getattr(target, "hp", None)
                    lines += fight.cast(member, spell_id, target)
                    if SPELLS[spell_id].kind != "heal":
                        self._react(target)
                        if before is not None and target.hp < before:   # (19d)
                            self.number_on_foe(target, before - target.hp, member)
                            self.spell_hits.append([index, target.index, before - target.hp])
                else:
                    lines.append(f"* {member.name} couldn't cast it.")
            elif kind == "item":
                lines += fight.use_item(member, plan[1], plan[2])
            elif kind == "spare":
                if not plan[1].gone:
                    lines += fight.spare(member, plan[1])
            elif kind == "defend":
                fight.defend(member)
                lines.append(f"* {member.name} is defending.")
        self._after_resolve(lines)

    def _after_resolve(self, lines):
        """The actions' lines, then the FIGHT bars (co-op also tells the others)."""
        self._messages(lines, self._start_fights)

    def _react(self, foe):
        self.flashes[("foe", foe.index)] = self.time   # (19d: a white flash)
        if foe.gone:
            self._vanish(foe)
            self.fade.setdefault(foe.index, 1.0)
        else:
            self.hurt[foe.index] = SHAKE_TIME

    def _start_fights(self):
        if self._check_end():
            return
        if not self.fighters:
            self._enemy_turn()
            return
        member, foe = self.fighters.pop(0)
        if foe.gone:   # an earlier action dealt with it: hit another, if any are left
            left = self.fight.foes_left
            if not left:
                self._start_fights()
                return
            foe = left[0]
        self.phase = "fight"
        self.striker, self.target = member, foe
        self.bar = 0.0
        self.struck = False
        self.bar_wait = 0.0

    def _strike(self, accuracy):
        fight, foe = self.fight, self.target
        self.set_pose(self.striker, "fight")
        damage = fight.fight_damage(self.striker, foe, accuracy)
        if damage <= 0:
            self.number_on_foe(foe, "MISS", None)
            line = None
        else:
            self.number_on_foe(foe, damage, self.striker)
            line = fight.strike(foe, damage)
            self._react(foe)
            self._foe_sound(foe, "defeated" if foe.defeated and foe.enemy.sounds.get("defeated") else "hurt")
        self.struck = True
        self.bar_wait = 0.7
        self.defeat_line = line

    def _enemy_turn(self):
        if self._check_end():
            return
        self.phase = "talk"
        self.talk = TALK_TIME
        self.bubbles = []
        rng = self.fight.rng
        for foe in self.fight.foes_left:
            lines = self.fight.talk_lines(foe)
            if lines:
                self.bubbles.append((foe, rng.choice(lines)))
        self._voices()
        self.next_attacks = self.fight.attacks()     # [(pattern, strength, foe)]
        self.next_seed = rng.randrange(1 << 30)
        self.alert(True)

    def _start_bullets(self):
        self.alert(False)
        self.lock(True)
        self.phase = "bullets"
        self.bubbles = []
        self.wave = Wave(self.next_attacks, seed=self.next_seed)
        self.wave_began = self.time

    def _end_bullets(self):
        self.lock(False)
        self.wave = None
        if self._check_end():
            return
        self.fight.new_turn()
        self._start_turn()

    def _check_end(self):
        outcome = self.fight.outcome()
        if outcome is None:
            return False
        self._end(outcome)
        return True

    def _end(self, outcome):
        self.alert(False)
        self.lock(False)
        self.outcome = outcome
        fight = self.fight
        state = fight.state
        player = self._you()
        if outcome == "lost" and self.game_over:
            self.phase = "shatter"
            self.shatter_time = 0.0
            soul = self.wave.soul if self.wave is not None else None
            self.heart_at = (soul.x, soul.y) if soul is not None else (640, 300)
            self.wave = None
            self._sound("break")
            return
        lines = []
        if outcome in ("won", "spared"):
            for member in fight.party:
                self.set_pose(member, "victory")
        if outcome == "lost":
            lines = lose(state) if state is not None else ["* You lose..."]
        else:
            if state is not None and player is not None:
                state.change("hp", set_to=max(1, player.hp))
            if outcome == "fled":
                lines = ["* You got away safely."]
            else:
                exp, money = fight.rewards()
                if outcome == "spared":
                    lines.append("* Everyone was spared.")
                if state is not None:
                    before = (state.stats["exp"], state.stats["money"])
                    lines += win(state, exp, money, self.rewards)
                    got = (state.stats["exp"] - before[0], state.stats["money"] - before[1])
                    if self.rewards and any(got):   # (19d fix 1) they count up above the box
                        self.tally = (self.time, got[0], got[1], getattr(state.rules, "money_name", "G"))
                    if self.rewards:
                        lines += give_drops(state, fight.items, fight.drops())
                else:
                    lines.append("* You won!")
        self.wave = None
        self._messages(lines, lambda: self._finish(None))

    def _you(self):
        """Your own character in the party (the others' are remote in co-op)."""
        return next((m for m in self.fight.party if m.player and not m.remote), None)

    def _finish(self, choice):
        """Over: the party's boxes slide away first (19d; not after a Game Over)."""
        if choice is None and self.ui > 0 and self.phase not in ("shatter", "gameover"):
            self.phase = "leaving"
            self.leaving = choice
            self.ui_target = 0.0
            self.box.close()
            return
        self._finish_now(choice)

    def _finish_now(self, choice):
        self.active = False
        self.phase = "done"
        if self.on_end:
            self.on_end(self.outcome, choice)

    # --- (19d) Motion ---

    def hold_ui(self):
        """Keep the party's boxes and the buttons below the screen (while the intro plays)."""
        self.ui, self.ui_target = 0.0, 0.0

    def show_ui(self, at_once=False):
        """Slide them up (the intro is over), or put them up at once."""
        self.ui_target = 1.0
        if at_once:
            self.ui = 1.0

    def _ui_dy(self):
        """How far below their places the party's boxes, buttons and bottom panel are now."""
        if self.ui >= 1:
            return 0
        return round(UI_DROP * (1 - ease("out", self.ui)))

    def _member_soul(self, member):
        """The SOUL colour of someone on your side (yours, or another player's in co-op), or None."""
        if member is None or not member.player:
            return None
        if member is self._you():
            return self.soul_fill
        return getattr(member, "soul", None)

    def _hit_colour(self, member):
        soul = self._member_soul(member)
        if not COLOUR_NUMBERS or soul is None:
            return WHITE
        return lerp_colour(soulstates.rgb(soul), WHITE, 0.25)   # (a little lighter, so dark ones read on black)

    def number_on_foe(self, foe, amount, attacker):
        """A number popping out of an enemy: damage in the attacker's colour, or MISS."""
        x, y = self._foe_spot(foe)
        y = self._free_y(x - 30, y - 50)
        if amount == "MISS":
            self.numbers.append(effects.Number("MISS", GREY, x - 30, y, self.time))
            return
        self.numbers.append(effects.Number(str(amount), self._hit_colour(attacker), x - 30, y, self.time))

    def _free_y(self, x, y):
        """Where a new number goes: above any still showing at the same spot, not on top of them."""
        busy = sum(1 for n in self.numbers if abs(n.x - x) < 30 and self.time - n.born < n.length - n.FADE)
        return y - 32 * busy

    def _watch_hp(self):
        """Anyone on your side whose HP changed: a number (red down, green up); a hit also
        flashes them and shakes their box, and a big one on you shakes the screen."""
        seen = {}
        for member in self.fight.party:
            key = id(member)
            seen[key] = member.hp
            before = self.last_hp.get(key)
            if before is None or before == member.hp:
                continue
            x, y = self._member_spot(member)
            change = member.hp - before
            self.numbers.append(effects.Number(str(abs(change)), HEAL if change > 0 else PARTY_RED,
                                               x, self._free_y(x, y - 70), self.time))
            if change < 0:
                self.flashes[("member", key)] = self.time
                self.box_shakes[key] = self.time
                if member is self._you() and -change >= member.max_hp * BIG_HIT:
                    self.screen_shake = (self.time,) + SCREEN_SHAKE
        self.last_hp = seen

    def _slide(self, key, target, top, dt, ease_up=False):
        """A bar's shown value and its lighter strip, moving toward `target`. With `ease_up` (TP), a
        gain eases in, quick at first and slowing as it arrives, so the bar and its % count up."""
        bar = self.bars.get(key)
        if bar is None:
            bar = self.bars[key] = [float(target), float(target), 0.0]
        shown, lag, wait = bar
        speed = max(30.0, top * 3.0)
        if shown > target:
            shown = max(target, shown - speed * dt)
            wait = LAG_WAIT
        elif shown < target:
            if ease_up:
                step = max((target - shown) * (1.0 - math.exp(-TP_RISE * dt)), TP_RISE_MIN * dt)
            else:
                step = speed * dt
            shown = min(target, shown + step)
        if lag <= shown:
            lag = shown
        elif wait > 0:
            wait -= dt
        else:
            lag = max(shown, lag - speed * 0.6 * dt)
        bar[:] = [shown, lag, wait]

    def _motion(self, dt):
        self._watch_hp()
        now = self.time
        self.numbers = [n for n in self.numbers if not n.over(now)]
        for member in self.fight.party:
            self._slide(id(member), max(0, member.hp), member.max_hp, dt)
        self._slide("tp", self.fight.tp, TP_MAX, dt, ease_up=True)   # (19e fix 1: gains count up)
        if not ui.ANIMATIONS:   # (19d fix 1) Settings > Animations off: no sliding or nudging
            self.ui = self.ui_target
            self.nudges.clear()
        if self.ui != self.ui_target:
            step = dt / UI_TIME
            self.ui = min(self.ui_target, self.ui + step) if self.ui < self.ui_target else max(self.ui_target, self.ui - step)
        if self.phase == "choose" and self.mode == "commands" and ui.ANIMATIONS:
            for i in range(len(self.commands)):
                target = -NUDGE if i == self.cursor else 0
                at = self.nudges.get(i, 0.0)
                move = NUDGE_SPEED * dt
                self.nudges[i] = max(target, at - move) if at > target else min(target, at + move)
        self.spots = [s for s in self.spots if not effects.done(s[0], now - s[3])]
        if self.screen_shake is not None and now - self.screen_shake[0] >= self.screen_shake[1]:
            self.screen_shake = None
        if self.screen_flash is not None and now - self.screen_flash[0] >= self.screen_flash[1]:
            self.screen_flash = None
        self._grow_box()

    def _attack_events(self, events):
        """An attack's shakes, flashes and effects (bullets.Wave.take_events) as they come."""
        for event in events:
            kind = event.get("do")
            if kind == "shake":
                self.screen_shake = (self.time, event.get("time", 0.3), event.get("strength", 6))
            elif kind == "flash":
                self.screen_flash = (self.time, event.get("time", 0.2), event.get("rgb", (255, 255, 255)))
            elif kind == "effect":
                self.spots.append([event.get("effect"), event.get("x", 640), event.get("y", 210), self.time,
                                   event.get("scale", effects.SCREEN)])

    def _vanish(self, foe):
        """(19d fix 1) A foe that's gone: a defeated one bursts into dust, a spared one into
        sparkles, as it fades away."""
        if foe.index in self.vanished:
            return
        self.vanished.add(foe.index)
        x, y = self._foe_spot(foe)
        kind = "sparkles" if foe.spared else "dust"
        self.spots.append([kind, x, y - 30, self.time, effects.SCREEN])
        self.spots.append([kind, x + (30 if foe.spared else -24), y - 70, self.time + 0.08, effects.SCREEN])

    def _box_target(self):
        """The bullet box's real place and size now, or None (no attack)."""
        if self.wave is not None:
            return pygame.Rect(self.wave.box)
        box = getattr(self, "box_rect", None)   # (co-op: someone knocked down watches the box)
        return pygame.Rect(box) if box is not None and self.phase == "bullets" else None

    def _grow_box(self):
        """(19d) A new attack's box: it grows (or shrinks) from the last one's size."""
        target = self._box_target()
        if target is None:
            if self.box_anim is not None:
                self.last_box = self.box_anim[2]
                self.box_anim = None
            return
        if self.box_anim is None or tuple(self.box_anim[2]) != tuple(target):
            start = self._drawn_box() if self.box_anim is not None else \
                self.last_box or pygame.Rect(target.centerx - 20, target.centery - 20, 40, 40)
            self.box_anim = (self.time, start, target)

    def _drawn_box(self):
        """(19d) The bullet box as it's drawn: growing or shrinking to the attack's size."""
        if self.box_anim is None:
            self._grow_box()   # (an attack that began this frame: it starts growing now, not next frame)
        if self.box_anim is None:
            return self._box_target() or pygame.Rect(0, 0, 0, 0)
        when, start, end = self.box_anim
        k = ease("out", (self.time - when) / BOX_TIME) if ui.ANIMATIONS else 1.0
        if k >= 1:
            return end
        return pygame.Rect(round(lerp(start.x, end.x, k)), round(lerp(start.y, end.y, k)),
                           round(lerp(start.width, end.width, k)), round(lerp(start.height, end.height, k)))

    # --- Choosing ---

    def handle_event(self, evt):
        """True if the battle used the event."""
        if not self.active or evt.type != pygame.KEYDOWN:
            return False
        key = evt.key
        phase = self.phase
        if phase == "messages":
            return self.box.handle_event(evt)
        if phase == "fight":
            if key in CONFIRM and not self.struck:
                self._strike(self._accuracy())
            return True
        if phase == "talk":
            if key in CONFIRM:
                self.talk = 0
            return True
        if phase == "gameover":
            if self.shatter_time >= 2.6:
                if key in LEFT + RIGHT + UP + DOWN:
                    self.choice_index = 1 - self.choice_index
                    self._sound("hover")
                elif key in CONFIRM:
                    self._sound("click")
                    self._finish(("respawn", "title")[self.choice_index])
            return True
        if phase != "choose":
            return phase in ("bullets", "shatter")
        if key in BACK:
            self._back()
        elif key in CONFIRM:
            self._confirm()
        elif key in LEFT + RIGHT + UP + DOWN:
            self._move(key)
        else:
            return False
        return True

    def _options(self):
        """[(label, detail, enabled)] for the list being picked from."""
        fight, member = self.fight, self.fight.party[self.member]
        mode = self.mode
        if mode in ("enemy", "act_enemy", "spare_target", "spell_enemy"):
            out = []
            for foe in fight.foes_left:
                detail = f"HP {math.ceil(100 * foe.hp / foe.max_hp)}%  MERCY {foe.mercy}%"
                out.append((foe.name, detail, True))
            return out
        if mode == "act":
            foe = self.picked_foe
            return [("Check", "", True)] + [(a.name, "", True) for a in foe.enemy.acts]
        if mode == "spell":
            return [(SPELLS[s].name, f"{SPELLS[s].tp}% TP",
                     fight.tp >= SPELLS[s].tp and (self.allowed is None or s in self.allowed))
                    for s in member.spells]
        if mode in ("ally", "item_target"):
            return [(m.name, f"HP {max(0, m.hp)}/{m.max_hp}", True) for m in fight.party]
        if mode == "item":
            return [(item.name, f"x{count}", True) for _id, item, count in fight.usable_items()]
        if mode == "mercy":
            names = [("Spare", "", True)]
            if fight.flee_allowed:
                names.append(("Flee", "", True))
            return names
        return []

    def _move(self, key):
        if self.mode == "commands":
            step = -1 if key in LEFT + UP else 1
            self.cursor = (self.cursor + step) % len(self.commands)
        else:
            options = self._options()
            if not options:
                return
            columns = 2 if self.mode in ("act", "spell", "item") else 1
            step = {**{k: -1 for k in LEFT}, **{k: 1 for k in RIGHT},
                    **{k: -columns for k in UP}, **{k: columns for k in DOWN}}.get(key, 0)
            if columns == 1:
                step = -1 if key in UP + LEFT else 1
            self.cursor = (self.cursor + step) % len(options)
        self._sound("hover")

    def _back(self):
        self._sound("hover")
        if self.mode == "commands":
            self._previous_member()
        elif self.mode in ("act", ):
            self.mode, self.cursor = "act_enemy", 0
        elif self.mode in ("spell_enemy", "ally"):
            self.mode, self.cursor = "spell", 0
        elif self.mode == "item_target":
            self.mode, self.cursor = "item", 0
        elif self.mode == "spare_target":
            self.mode, self.cursor = "mercy", 0
        else:
            self.mode, self.cursor = "commands", 0

    def _confirm(self):
        fight, member = self.fight, self.fight.party[self.member]
        if self.mode == "commands":
            name, enabled = self.commands[self.cursor]
            if not enabled:
                self._sound("hover")
                return
            self._sound("click")
            if name == "DEFEND":
                return self._plan(("defend",))
            self.mode = {"FIGHT": "enemy", "ACT": "act_enemy", "MAGIC": "spell", "ITEM": "item",
                         "SPARE": "mercy"}[name]
            self.cursor = 0
            if self.mode == "mercy" and not fight.flee_allowed:
                self.mode = "spare_target"
            return
        options = self._options()
        if not options or not options[self.cursor][2]:
            self._sound("hover")
            return
        self._sound("click")
        index = self.cursor
        foes = fight.foes_left
        if self.mode == "enemy":
            return self._plan(("fight", foes[index]))
        if self.mode == "act_enemy":
            self.picked_foe = foes[index]
            self.mode, self.cursor = "act", 0
            return
        if self.mode == "act":
            act = None if index == 0 else self.picked_foe.enemy.acts[index - 1]
            return self._plan(("act", self.picked_foe, act))
        if self.mode == "spell":
            self.picked_spell = member.spells[index]
            kind = SPELLS[self.picked_spell].kind
            self.mode, self.cursor = ("ally" if kind == "heal" else "spell_enemy"), 0
            return
        if self.mode == "ally":
            return self._plan(("spell", self.picked_spell, fight.party[index]))
        if self.mode == "spell_enemy":
            return self._plan(("spell", self.picked_spell, foes[index]))
        if self.mode == "item":
            self.picked_item = fight.usable_items()[index][0]
            if len(fight.party) == 1:
                return self._plan(("item", self.picked_item, member))
            self.mode, self.cursor = "item_target", 0
            return
        if self.mode == "item_target":
            return self._plan(("item", self.picked_item, fight.party[index]))
        if self.mode == "mercy":
            if index == 0:
                self.mode, self.cursor = "spare_target", 0
                return
            return self._plan(("flee",))
        if self.mode == "spare_target":
            return self._plan(("spare", foes[index]))

    def _plan(self, plan):
        self.show_ready(self.fight.party[self.member], plan[0])
        self.plans[self.member] = plan
        self._next_member()

    # --- Every frame ---

    def update(self, dt, keys):
        if not self.active:
            return
        self.time += dt
        self.box.update(dt)
        for member in self.fight.party:   # (19b) someone new (let into co-op): they jump in from the left
            if id(member) not in self.arrived:
                self.arrived.add(id(member))
                self.arrivals[id(member)] = self.time
                self._sound("intro_whoosh")
        self._motion(dt)
        for index in list(self.hurt):
            self.hurt[index] -= dt
            if self.hurt[index] <= 0:
                del self.hurt[index]
        for foe in self.fight.foes:
            if foe.gone:
                self._vanish(foe)   # (19d fix 1; co-op: gone in the leader's news)
                self.fade[foe.index] = max(0.0, self.fade.get(foe.index, 1.0) - dt * 1.2)
        phase = self.phase
        if phase == "fight":
            if self.struck:
                self.bar_wait -= dt
                if self.bar_wait <= 0:
                    self._after_strike()
            else:
                self.bar += dt / BAR_TIME
                if self.bar >= 1.0:
                    self._strike(None)   # too late: a miss
        elif phase == "talk":
            self.talk -= dt
            if self.talk <= 0:
                self._start_bullets()
        elif phase == "bullets":
            self._update_bullets(dt, keys)
            if self.wave is not None:
                self._attack_events(self.wave.take_events())
        elif phase == "leaving":   # (19d) the boxes slide away, then it's over
            if self.ui <= 0:
                self._finish_now(self.leaving)
        elif phase == "shatter":
            self.shatter_time += dt
            if self.shatter_time >= 0.6 and not self.shards:
                rng = random.Random(7)
                self.shards = [[self.heart_at[0], self.heart_at[1], rng.uniform(-160, 160), rng.uniform(-260, -80)]
                               for _ in range(6)]
            for shard in self.shards:
                shard[0] += shard[2] * dt
                shard[1] += shard[3] * dt
                shard[3] += 500 * dt
            if self.shatter_time >= 1.6:
                self.phase = "gameover"

        if self.phase == "gameover":
            self.shatter_time += dt

    def _update_bullets(self, dt, keys):
        move = _move(keys)
        hits, grazes = self.wave.update(dt, move, _fire(keys))
        if grazes:
            self.fight.graze(grazes)
        for hit in hits:
            hurt = self.fight.hit(hit.source, hit.target)
            self._hurt_popups(hurt)
            if self.fight.outcome() == "lost":
                self._end("lost")
                return
        if self.wave.done:
            self._end_bullets()

    def _hurt_popups(self, hurt):
        """Someone on your side was hit: their hurt pose and the sound (their number, flash
        and shaking box come from their HP changing: _watch_hp)."""
        for member, damage in hurt:
            self.set_pose(member, "hurt")
        if hurt:
            self._sound("hurt")

    def _after_strike(self):
        line = self.defeat_line
        self.defeat_line = None
        if line:
            self._messages([line], self._start_fights)
        else:
            self._start_fights()

    def _accuracy(self):
        """0 to 1: how close to the mark the line was when Z was pressed."""
        x = self._bar_x()
        return max(0.0, 1.0 - abs(x - TARGET_X) / 260)

    def _bar_x(self):
        return BAR.right - 20 - (BAR.width - 40) * min(1.0, self.bar)

    def _sound(self, name):
        if self.audio is not None:
            self.audio.play_sfx(name)

    def _foe_sound(self, foe, which):
        """An enemy's own "hurt" or "defeated" sound (the world's or the game's), or the
        game's hurt sound."""
        name = foe.enemy.sounds.get(which)
        path = self.world.sound(name) if name and self.world is not None else None
        self._sound(path or (name if name and which == "hurt" else "hurt"))

    def _voices(self):
        """Each enemy that speaks this turn says it in its own voice (if it has one)."""
        for foe, _text in self.bubbles:
            name = foe.enemy.sounds.get("voice")
            path = self.world.voice(name) if name and self.world is not None else None
            if path is not None:
                self._sound(path)

    # --- Drawing ---

    def draw(self, surface):
        if not self.active and self.phase != "done":
            return
        if self.phase in ("shatter", "gameover"):
            self._draw_game_over(surface)
            return
        self._draw_background(surface)
        self._draw_party(surface)
        self._draw_foes(surface)
        self._draw_tp(surface)
        phase = self.phase
        if phase == "bullets":
            self._draw_bullets(surface)
        if phase == "talk":
            self._draw_bubbles(surface)
        dy = self._ui_dy()   # (19d) the party's boxes, the buttons and the bottom panel slide
        layer = surface
        if dy:
            layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
            layer.fill((0, 0, 0, 0))
        self._draw_status(layer)
        if phase == "choose":
            self._draw_menu(layer)
        elif phase == "fight":
            self._draw_bar(layer)
        elif phase == "messages":
            self.box.draw(layer)
        if dy and dy < surface.get_height():
            surface.blit(layer, (0, dy))
        now = self.time
        for kind, x, y, when, scale in self.spots:
            if now >= when:
                effects.draw(surface, kind, x, y, now - when, scale=scale)
        if self.tally is not None and phase == "messages":
            self._draw_tally(surface, dy)
        for number in self.numbers:
            number.draw(surface, self.font, now)
        self._draw_screen_motion(surface)

    TALLY_TIME = 0.8

    def _draw_tally(self, surface, dy):
        """(19d fix 1) What you won, counting up from 0 just above the text box."""
        when, exp, money, name = self.tally
        k = 1.0 if not ui.ANIMATIONS else ease("out", min(1.0, max(0.0, (self.time - when) / self.TALLY_TIME)))
        parts = [f"+{round(exp * k)} EXP"] if exp else []
        if money:
            parts.append(f"+{round(money * k)} {name}")
        image = self.font.render("   ".join(parts), True, YELLOW)
        pop = 1.0 if k >= 1 or not ui.ANIMATIONS else 0.0
        box = self.box.rect
        x = box.right - 20 - image.get_width()
        y = box.top - 8 - image.get_height() + dy - round(6 * (1 - min(1.0, (self.time - when) / 0.15)))
        backing = pygame.Rect(x - 12, y - 4, image.get_width() + 24, image.get_height() + 8)
        surface.fill((0, 0, 0), backing)
        pygame.draw.rect(surface, WHITE if pop else GREY, backing, width=2)
        surface.blit(image, (x, y))

    def _draw_screen_motion(self, surface):
        """(19d) An attack's flash over everything, and the whole screen shaking."""
        now = self.time
        if self.screen_flash is not None:
            when, length, colour = self.screen_flash
            t = now - when
            if 0 <= t < length:
                veil = pygame.Surface(surface.get_size())
                veil.fill(colour)
                veil.set_alpha(round(effects.flash_alpha(170) * (1 - t / length)))   # (19e: soft with Animations off)
                surface.blit(veil, (0, 0))
            elif t >= length:
                self.screen_flash = None
        if self.screen_shake is not None:
            when, length, strength = self.screen_shake
            strength, length = effects.gentle_shake(strength, length)   # (19e: a nudge with Animations off)
            t = now - when
            if t >= length:
                self.screen_shake = None
            else:
                dx, dy = effects.shake2(t, length, strength)
                if dx or dy:
                    copy = surface.copy()
                    surface.fill((0, 0, 0))
                    surface.blit(copy, (dx, dy))

    def _draw_background(self, surface):
        if self.background is not None:
            surface.blit(self.background, (0, 0))
            return
        surface.fill((10, 4, 22))
        shift = int(self.time * 18) % 40
        for x in range(-40 + shift, self.size[0], 40):
            surface.fill((48, 22, 72), (x, 0, 2, 380))
        for y in range(-40 + shift, 380, 40):
            surface.fill((48, 22, 72), (0, y, self.size[0], 2))
        surface.fill((0, 0, 0), (0, 380, self.size[0], self.size[1] - 380))

    # --- (17c) Battle poses: what each of your side is doing ---

    def set_pose(self, member, pose):
        """Show a battle pose for a while (Defend and Victory: until they're cleared)."""
        sheet = member.sheet or placeholder_sheet()
        form = getattr(member, "form", None)
        if pose in HELD_POSES:
            until = None
        else:
            length = sheet.battle_duration(pose, form)
            if length is None and pose not in sheet.battle_names(form):
                if pose == "intro":
                    return   # (no intro: they just stand there)
            until = self.time + max(MIN_POSE, length if length is not None else POSE_TIMES.get(pose, 0.6))
        self.poses[id(member)] = (pose, self.time, until)

    def _clear_held(self, pose):
        for key, (name, _start, until) in list(self.poses.items()):
            if name == pose and until is None:
                del self.poses[key]

    def _new_turn_poses(self):
        """A new turn: Defend and (17c fix 1) ready poses end."""
        for key, (name, _start, until) in list(self.poses.items()):
            if until is None and (name == "defend" or name.endswith(READY)):
                del self.poses[key]

    def show_ready(self, member, kind):
        """(17c fix 1) Someone chose an action (a plan's kind): its ready pose, held until it plays."""
        action = READY_OF_PLAN.get(kind)
        if action is not None and member is not None and not getattr(member, "down", False):
            self.set_pose(member, action + READY)

    def _drop_ready(self, member):
        """(17c fix 1) They changed their mind: no ready pose."""
        pose = self.poses.get(id(member))
        if pose is not None and pose[0].endswith(READY):
            del self.poses[id(member)]

    def member_pose(self, member):
        """(pose, seconds into it) for a member of your side now."""
        if member.down:
            return "down", 0.0
        pose, start, until = self.poses.get(id(member), ("idle", 0.0, None))
        if until is not None and self.time >= until:
            return "idle", self.time
        return pose, self.time - start if pose != "idle" else self.time

    def _member_frame(self, member):
        sheet = member.sheet or placeholder_sheet()
        pose, t = self.member_pose(member)
        return sheet.battle_frame(pose, t, getattr(member, "form", None), FACE_RIGHT)

    def _member_spot(self, member):
        index = self.fight.party.index(member)
        return 230 - index * 30, 170 + index * 95

    # --- (19b) Where things are, for a battle's transition (transitions.Stage) ---

    def member_spot(self, member):
        """A member's feet on screen."""
        return self._member_spot(member)

    def member_frame(self, member):
        """A member's picture now (a sprites frame: .image, .origin), drawn at 3x."""
        return self._member_frame(member)

    def foe_spot(self, foe):
        return self._foe_spot(foe)

    def foe_frame(self, foe):
        """An enemy standing (a sprites frame), drawn at its enemy's scale."""
        return self._foe_frame(foe, self._foe_sheet(foe), "idle")

    def fight_heart_spot(self):
        """The middle of the heart on the FIGHT button, as your first turn shows it."""
        you = self._you() or (self.fight.party[0] if self.fight.party else None)
        count = len(self._commands(you)) if you is not None else 1
        total = count * COMMAND_W + (count - 1) * COMMAND_GAP
        return (self.size[0] - total) // 2 + 17, COMMAND_Y + 24

    # --- For chat (chatui.Chat.enter_battle) ---

    @property
    def chat_free(self):
        """Whether chat boxes may take the place of the flavor line: only on the main
        command row (not in a list, the battle's own lines, the timing bar or an attack)."""
        return self.active and self.phase == "choose" and self.mode == "commands"

    def heads(self, you):
        """{player id: (x, y)}: the top of each player's sprite here, for chat bubbles
        (you, and in co-op the others in the battle)."""
        heads = {}
        for member in self.fight.party if self.active else ():
            if member.player and not member.left and (not member.remote or member.pid is not None):
                x, y = self._member_spot(member)
                heads[member.pid if member.remote else you] = (x, y - self._member_frame(member).origin[1] * 3 - 4)
        return heads

    def _foe_spot(self, foe):
        count = len(self.fight.foes)
        top = 200 - (count - 1) * 55
        return 1030 + (foe.index % 2) * 40, top + foe.index * 110

    def _draw_party(self, surface):
        for member in self.fight.party:
            x, y = self._member_spot(member)
            arrived = self.arrivals.get(id(member))
            trail = []
            if arrived is not None:   # (19b) jumping in from the left
                p = (self.time - arrived) / ARRIVE_TIME
                if p >= 1:
                    del self.arrivals[id(member)]
                else:
                    home = (x, y)
                    x, y = _arc(home, p)
                    trail = [_arc(home, p - lag) for lag in (0.08, 0.16, 0.24) if p - lag > 0]   # (19d: afterimages)
            frame = self._member_frame(member)   # (17c: its battle pose, or standing facing right)
            image = pygame.transform.scale(frame.image, (frame.image.get_width() * 3, frame.image.get_height() * 3))
            if member.down:
                image.set_alpha(110)
            ox, oy = frame.origin
            if trail:
                effects.afterimages(surface, image, [(tx - ox * 3, ty - oy * 3) for tx, ty in trail])
            surface.blit(image, (x - ox * 3, y - oy * 3))
            self._draw_flash(surface, ("member", id(member)), image, (x - ox * 3, y - oy * 3))

    def _draw_foes(self, surface):
        for foe in self.fight.foes:
            fade = self.fade.get(foe.index, 1.0) if foe.gone else 1.0
            if fade <= 0:
                continue
            sheet = self._foe_sheet(foe)
            animation = ("spared" if foe.spared else "defeated" if foe.defeated
                         else "hurt" if foe.index in self.hurt
                         else "attack" if self.phase in ("talk", "bullets") else "idle")
            frame = self._foe_frame(foe, sheet, animation)
            scale = foe.enemy.scale
            image = pygame.transform.scale(frame.image, (frame.image.get_width() * scale,
                                                         frame.image.get_height() * scale))
            x, y = self._foe_spot(foe)
            if foe.index in self.hurt:   # (19d: shaking side to side, dying down)
                x += effects.shake(SHAKE_TIME - self.hurt[foe.index], SHAKE_TIME,
                                   effects.gentle_shake(FOE_SHAKE, SHAKE_TIME)[0])
            if foe.gone:
                image.set_alpha(round(255 * fade))
                x += round((1 - fade) * (60 if foe.spared else 0))
            ox, oy = frame.origin
            surface.blit(image, (x - ox * scale, y - oy * scale))
            if fade >= 1:
                self._draw_flash(surface, ("foe", foe.index), image, (x - ox * scale, y - oy * scale))

    def _draw_flash(self, surface, key, image, spot):
        """(19d) Someone just hit: white all over, fading."""
        when = self.flashes.get(key)
        if when is None:
            return
        t = self.time - when
        if t >= FLASH_TIME or t < 0:
            del self.flashes[key]
            return
        glow = effects.white(image)
        glow.set_alpha(round(230 * (1 - t / FLASH_TIME)))
        surface.blit(glow, spot)

    def _foe_frame(self, foe, sheet, animation):
        if not sheet.has(animation):
            animation = "idle"
        return sheet.frame(animation, "left", self.time)

    def _foe_sheet(self, foe):
        if not hasattr(foe, "sheet"):
            sheet = None
            if self.world is not None and foe.enemy.sprite:
                sheet, _problems = self.world.sheet(foe.enemy.sprite)
            foe.sheet = sheet or placeholder_sheet()
        return foe.sheet

    def _draw_tp(self, surface):
        slide = round(TP_SLIDE * (1 - ease("out", self.ui))) if self.ui < 1 else 0   # (19d: in from the left)
        rect = pygame.Rect(30 - slide, 70, 26, 290)
        pygame.draw.rect(surface, (0, 0, 0), rect)
        pygame.draw.rect(surface, WHITE, rect, width=2)
        inner = rect.height - 4
        shown, lag, _wait = self.bars.get("tp") or (self.fight.tp, self.fight.tp, 0)
        height = lambda value: round(inner * max(0, min(TP_MAX, value)) / TP_MAX)
        if lag > shown:   # (19d) what was just spent, catching up
            surface.fill(TP_LAG_COLOUR, (rect.x + 2, rect.bottom - 2 - height(lag), rect.width - 4, height(lag)))
        filled = height(shown)
        if filled:
            surface.fill(ORANGE, (rect.x + 2, rect.bottom - 2 - filled, rect.width - 4, filled))
        cost = self._tp_cost()
        if cost and cost <= self.fight.tp and (self.time % 0.5) < 0.25:   # (19d) what the picked spell would cost
            top, bottom = height(self.fight.tp), height(self.fight.tp - cost)
            surface.fill(WHITE, (rect.x + 2, rect.bottom - 2 - top, rect.width - 4, max(1, top - bottom)))
        label = self.small.render("TP", True, WHITE)
        surface.blit(label, label.get_rect(midbottom=(rect.centerx, rect.top - 4)))
        value = round(shown)
        value = self.small.render(f"{value}%", True, ORANGE if value < TP_MAX else YELLOW)
        surface.blit(value, value.get_rect(midtop=(rect.centerx + 10, rect.bottom + 4)))

    def _tp_cost(self):
        """(19d) The TP of the spell being picked, or 0."""
        if self.phase != "choose" or getattr(self, "mode", None) != "spell":
            return 0
        member = self.fight.party[self.member] if 0 <= getattr(self, "member", -1) < len(self.fight.party) else None
        if member is None or not 0 <= self.cursor < len(member.spells):
            return 0
        return SPELLS[member.spells[self.cursor]].tp

    def _draw_status(self, surface):
        party = self.fight.party
        width = 300
        start = (self.size[0] - (width * len(party) + 16 * (len(party) - 1))) // 2
        for i, member in enumerate(party):
            rect = pygame.Rect(start + i * (width + 16), 386, width, 46)
            shaking = self.box_shakes.get(id(member))   # (19d) its owner was just hit
            if shaking is not None:
                if self.time - shaking >= BOX_SHAKE[0]:
                    del self.box_shakes[id(member)]
                else:
                    rect.x += effects.shake(self.time - shaking, BOX_SHAKE[0],
                                            effects.gentle_shake(BOX_SHAKE[1], BOX_SHAKE[0])[0])
            active = self.phase == "choose" and i == self.member
            pygame.draw.rect(surface, (0, 0, 0), rect)
            pygame.draw.rect(surface, YELLOW if active else GREY, rect, width=2)
            name = self.small.render(member.name, True, YELLOW if active else WHITE)
            surface.blit(name, (rect.x + 10, rect.y + 8))
            bar = pygame.Rect(rect.x + 130, rect.y + 12, 90, 20)
            surface.fill(HP_BG, bar)
            shown, lag, _wait = self.bars.get(id(member)) or (max(0, member.hp), max(0, member.hp), 0)
            width_of = lambda value: round(bar.width * max(0, min(member.max_hp, value)) / member.max_hp)
            if lag > shown:   # (19d) what was just lost, catching up a moment later
                surface.fill(LAG_COLOUR, (bar.x, bar.y, width_of(lag), bar.height))
            surface.fill((255, 255, 0) if not member.down else RED, (bar.x, bar.y, width_of(shown), bar.height))
            text = "DOWN" if member.down else f"{round(shown)}/{member.max_hp}"
            value = self.small.render(text, True, RED if member.down else WHITE)
            surface.blit(value, (bar.right + 8, rect.y + 8))

    def _draw_menu(self, surface):
        rect = self.box.bottom_rect
        surface.blit(self.menu_back, rect)
        if self.mode == "commands":
            self._draw_commands(surface)
            text = fit_text(self.font, self.flavor, rect.width - 80)
            surface.blit(self.font.render(text, True, WHITE), (rect.x + 40, rect.y + 30))
            return
        options = self._options()
        columns = 2 if self.mode in ("act", "spell", "item") else 1
        col_w = (rect.width - 120) // columns
        for i, (label, detail, enabled) in enumerate(options[:12]):
            col, row = (i % columns, i // columns) if columns == 2 else (0, i)
            x = rect.x + 70 + col * col_w
            y = rect.y + 26 + row * (self.font.get_height() + 6)
            color = WHITE if enabled else DISABLED
            surface.blit(self.font.render(label, True, color), (x, y))
            if detail:
                d = self.small.render(detail, True, GREY if enabled else DISABLED)
                surface.blit(d, (x + (col_w - 40 if columns == 2 else 400) - d.get_width(), y + 6))
            if i == self.cursor:   # (19d fix 1: it glides from one to the next)
                _heart(surface, *ui.GLIDE.at((id(self), "list", self.mode), x - 34, y + 8))
        if self.mode in ("enemy", "act_enemy", "spare_target", "spell_enemy"):
            for i, foe in enumerate(self.fight.foes_left[:len(options)]):
                y = rect.y + 26 + i * (self.font.get_height() + 6)
                if foe.sparable:   # sparable names show yellow, as in Deltarune
                    surface.blit(self.font.render(foe.name, True, YELLOW), (rect.x + 70, y))
        if self.mode == "spell" and self.cursor < len(self.fight.party[self.member].spells):
            spell = SPELLS[self.fight.party[self.member].spells[self.cursor]]
            note = self.small.render(spell.description, True, GREY)
            surface.blit(note, (rect.x + 70, rect.bottom - 40))

    def _draw_commands(self, surface):
        width, gap = COMMAND_W, COMMAND_GAP
        total = len(self.commands) * width + (len(self.commands) - 1) * gap
        x = (self.size[0] - total) // 2
        for i, (name, enabled) in enumerate(self.commands):
            rect = pygame.Rect(x + i * (width + gap), COMMAND_Y + round(self.nudges.get(i, 0)), width, 48)   # (19d: picked: up)
            selected = i == self.cursor
            color = ORANGE if selected and enabled else (WHITE if enabled else DISABLED)
            pygame.draw.rect(surface, (0, 0, 0), rect)
            pygame.draw.rect(surface, color, rect, width=3 if selected else 2)
            label = self.font.render(name, True, color)
            surface.blit(label, label.get_rect(center=(rect.centerx + (8 if selected else 0), rect.centery)))
            if selected:   # (19d fix 1: it glides from button to button)
                _heart(surface, *ui.GLIDE.at((id(self), "commands"), rect.x + 10, rect.centery - 7))

    def _draw_bar(self, surface):
        rect = self.box.bottom_rect
        surface.blit(self.menu_back, rect)
        who = self.small.render(f"{self.striker.name} attacks {self.target.name}: press Z on the mark",
                                True, GREY)
        surface.blit(who, (BAR.x, BAR.y - 40))
        pygame.draw.rect(surface, (0, 0, 0), BAR)
        pygame.draw.rect(surface, WHITE, BAR, width=2)
        surface.fill((60, 60, 60), (BAR.x + 40, BAR.y + 8, BAR.width - 80, BAR.height - 16))
        surface.fill(GREEN, (TARGET_X - 6, BAR.y + 4, 12, BAR.height - 8))
        if not self.struck:
            x = round(self._bar_x())
            surface.fill(WHITE, (x - 3, BAR.y - 6, 6, BAR.height + 12))

    def _draw_bubbles(self, surface):
        for foe, text in self.bubbles:
            x, y = self._foe_spot(foe)
            label = self.small.render(text, True, (0, 0, 0))
            rect = label.get_rect(midright=(x - 70, y - 80)).inflate(24, 16)
            pygame.draw.rect(surface, WHITE, rect)
            pygame.draw.polygon(surface, WHITE, [(rect.right - 2, rect.centery - 8), (rect.right - 2, rect.centery + 8),
                                                 (rect.right + 16, rect.centery)])
            surface.blit(label, label.get_rect(center=rect.center))

    def _draw_bullets(self, surface, soul=True):
        left, top, width, height = self._drawn_box()   # (19d: growing or shrinking to the attack's size)
        pygame.draw.rect(surface, (0, 0, 0), (left, top, width, height))
        pygame.draw.rect(surface, WHITE, (left - 4, top - 4, width + 8, height + 8), width=4)
        souldraw.draw_under(surface, self.wave)   # (19a)
        for b in self.wave.bullets:
            if left - b.r <= b.x <= left + width + b.r and top - b.r <= b.y <= top + height + b.r:
                souldraw.draw_bullet(surface, b, self._bullet_image(b.image) if b.image else None)
        souldraw.draw_over(surface, self.wave, self.soul_fill, soul=soul)
        souldraw.draw_hint(surface, self.small, self.wave, self.time - getattr(self, "wave_began", 0.0))

    def _bullet_image(self, name):
        """A world's bullets/<name>.png, twice its size (None if it can't be loaded)."""
        cache = self.bullet_images
        if name not in cache:
            cache[name] = None
            if self.world is not None:
                try:
                    image = pygame.image.load(str(self.world.root / "bullets" / f"{name}.png"))
                    cache[name] = pygame.transform.scale(image, (image.get_width() * 2, image.get_height() * 2))
                except (pygame.error, OSError) as err:
                    print(f"[battle] bullet image {name}: {err}")
        return cache[name]

    def _draw_game_over(self, surface):
        surface.fill((0, 0, 0))
        x, y = self.heart_at
        t = self.shatter_time
        if self.phase == "shatter":
            colour = soulstates.rgb(self.soul_fill)   # (19a: your SOUL's colour)
            if t < 0.6:
                _heart(surface, round(x) - 7, round(y) - 7, color=colour)
            else:
                for shard in self.shards:
                    surface.fill(colour, (round(shard[0]), round(shard[1]), 5, 5))
                if t < 0.9:   # the broken heart, a moment before it falls apart
                    _heart(surface, round(x) - 11, round(y) - 7, left_only=True, color=colour)
                    _heart(surface, round(x) - 3, round(y) - 7, right_only=True, color=colour)
            return
        if self.big is None:
            self.big = pygame.transform.scale(self.font.render("GAME OVER", True, WHITE),
                                              (self.font.size("GAME OVER")[0] * 3, self.font.get_height() * 3))
        alpha = min(255, round(255 * max(0.0, t - 1.6)))
        title = self.big.copy()
        title.set_alpha(alpha)
        surface.blit(title, title.get_rect(center=(self.size[0] // 2, 230)))
        if t >= 2.6:
            for i, label in enumerate(("Respawn", "Title Screen")):
                selected = i == self.choice_index
                text = self.font.render(label, True, YELLOW if selected else WHITE)
                rect = text.get_rect(center=(self.size[0] // 2 + (i * 2 - 1) * 200, 460))
                surface.blit(text, rect)
                if selected:
                    _heart(surface, *ui.GLIDE.at((id(self), "gameover"), rect.x - 32, rect.centery - 7))


def _arc(home, p):
    """(19b) Where someone jumping in from the left is, p (0..1) of the way."""
    k = ease("out", max(0.0, min(1.0, p)))
    return round(lerp(LEFT_EDGE, home[0], k)), round(home[1] - ARRIVE_JUMP * 4 * k * (1 - k))


def _held(keys, group):
    return 1 if any(keys[k] for k in group) else 0


def _move(keys):
    """(dx, dy) for the soul from the arrow keys (or WASD)."""
    return (_held(keys, RIGHT) - _held(keys, LEFT), _held(keys, DOWN) - _held(keys, UP))


def _fire(keys):
    """(19a) Z (or Enter) held: a yellow SOUL shoots."""
    return bool(_held(keys, CONFIRM))


def _heart(surface, x, y, size=3, left_only=False, right_only=False, color=HEART_RED):
    for row, pattern in enumerate(HEART):
        for col, cell in enumerate(pattern):
            if cell != "X" or (left_only and col > 2) or (right_only and col < 2):
                continue
            surface.fill(color, (x + col * size, y + row * size, size, size))
