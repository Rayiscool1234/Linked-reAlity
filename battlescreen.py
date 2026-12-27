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
box grows or shrinks to each attack's size. The picked button nudges up; while a list is open the
buttons stay above it, dimmed, and X goes back to the one it's from (20.5a fix 1). An attack's own
shakes, flashes and effects (patterns.py) play at their times. The party's boxes, the
buttons and the bottom panel slide up from below once the intro is over (hold_ui() while a
transition plays, show_ui() after it), and down again as the battle ends. On the enemies' turn they go
down until only the boxes show, at the bottom edge, and come back up for yours (20.5a fix 1).
"""
import math
import random
from typing import Any

import pygame

from abilities import ABILITIES, BOOSTS, LASTING, action_name
import builtabilities as ba   # (19f.2)
from battle import SPELLS, TP_MAX, Foe, give_drops, lose, win
import effects   # (19d)
import souldraw   # (19a)
import soulstates
from bullets import Wave
from sprites import READY, READY_POSES, placeholder_sheet
from textbox import HEART, HEART_RED, TextBox
from transitions import LEFT_EDGE
from tween import ease, lerp, lerp_colour
import ui   # (19d fix 1: ui.ANIMATIONS, ui.GLIDE)
from ui import DISABLED, GREY, WHITE, YELLOW, fit_line, fit_text, short_name, wrap_text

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
# (19f.1) An enemy's bars in the lists, and TIRED's blue
FOE_LISTS = ("enemy", "act_enemy", "spare_target", "spell_enemy")
FOE_HP, MERCY_BG = (60, 200, 80), (90, 70, 20)
TIRED_COLOUR, TIRED_BG = (80, 165, 255), (20, 40, 80)
PARRY_COLOUR = (90, 235, 255)
# What's lasting on someone, as signs on their box (7 x 7 dots): the colour, and the shape
SIGNS = {
    "courage": (ABILITIES["courage"].colour, ("XXXXXXX", "X..X..X", "X..X..X", "XXXXXXX", "X..X..X", ".X.X.X.", "..XXX..")),
    "defence": (ABILITIES["boost"].colour, ("XXXXXXX", "XXXXXXX", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX..", "...X...")),
    "attack": (ABILITIES["boost"].colour, ("...X...", "..XXX..", ".XXXXX.", "XXXXXXX", "..XXX..", "..XXX..", "..XXX..")),
    "grace": (ABILITIES["grace"].colour, ("X..X...", "XX.XX..", ".XX.XX.", "..XX.XX", ".XX.XX.", "XX.XX..", "X..X...")),
    "parry": (ABILITIES["parry"].colour, ("..XXX..", ".X...X.", "X......", "X...X..", "X...XX.", ".X..XXX", "..XXXX.")),
    "charge": (ABILITIES["charge"].colour, ("....XX.", "...XX..", "..XX...", ".XXXXX.", "...XX..", "..XX...", ".XX....")),
    "draw": (ABILITIES["draw"].colour, ("..XXX..", ".X...X.", "X..X..X", "X.XXX.X", "X..X..X", ".X...X.", "..XXX..")),
    "halved": (ABILITIES["draw"].colour, ("..XXX..", ".X...X.", "X..X..X", "X.XXX.X", "X..X..X", ".X...X.", "..XXX..")),
    "weakened": (TIRED_COLOUR, ("XXXXXXX", "....XX.", "...XX..", "..XX...", ".XX....", "XX.....", "XXXXXXX")),
    # (19f.2) what built abilities leave
    "shield": ((170, 220, 255), ("XXXXXXX", "X.....X", "X..X..X", "X.XXX.X", "X..X..X", ".X...X.", "..XXX..")),
    "hurt": ((255, 90, 90), ("X.....X", ".X...X.", "..X.X..", "...X...", "..X.X..", ".X...X.", "X.....X")),
}
for _name, _colour, _shape in (("power", (255, 170, 60), SIGNS["attack"][1]), ("guard", (120, 200, 255), SIGNS["defence"][1]),
                               ("weaken", (190, 140, 255), SIGNS["attack"][1][::-1]), ("swift", (100, 140, 255), SIGNS["grace"][1]),
                               ("expose", (255, 120, 120), ("XXX.XXX", "XX.XXXX", "XXX.XXX", "XX.XXXX", ".XX.XX.", "..X.X..", "...X...")),
                               ("regen", (110, 255, 110), ("..XXX..", "..XXX..", "XXXXXXX", "XXXXXXX", "XXXXXXX", "..XXX..", "..XXX..")),
                               ("tiny", (255, 130, 220), (".......", ".......", "..X.X..", "..XXX..", "...X...", ".......", "......."))):
    SIGNS.update({f"{_name}{_step}": (_colour, _shape) for _step in (1, 2, 3)})
SHIELD_COLOUR = SIGNS["shield"][0]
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
# (20.5a fix 1) Where people stand in a battle (their feet): the top, the middle and the bottom on the left. The
# enemies stand opposite them, as in a mirror. One stands in the middle, two at the top and the bottom.
PLACES = ((230, 150), (200, 250), (170, 350))
TAKEN = {1: (1,), 2: (0, 2), 3: (0, 1, 2)}
SCREEN_WIDTH = 1280
MOVE_UP = 9.0                       # how quickly they go to their new place when somebody joins or leaves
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
DIM, DIM_OFF, DIM_ORANGE = (110, 110, 110), (55, 55, 55), (185, 115, 50)   # (20.5a fix 1) buttons above an open list
BOX_TIME = 0.2                      # the bullet box growing or shrinking to its size
NUDGE, NUDGE_SPEED = 6, 90          # the picked button rises this many pixels (this fast)
UI_TIME = 0.33                      # the party's boxes and the buttons sliding up or down
UI_DROP = 340                       # how far below they start
# (20.5a fix 1) The enemies' turn: the party's boxes go down to the bottom edge, and the buttons and the text box
# with them, out of sight. All in one piece, and back up for yours
ASIDE = ("talk", "bullets")
BETWEEN = ("wait", "wait_ready", "remote_bar", "resolving", "joining")   # they stay as they are in these, a moment
ASIDE_TIME, ASIDE_DROP, ASIDE_WAIT = 0.4, 274, 0.6
BOXES_Y = 386                       # the party's boxes, up
BUBBLE_W = 520                      # the longest line of what an enemy says
UNDER_W = 700                       # ...and of what stands under the bullet box
PANEL_TOP = 340                     # nothing that slides is drawn above this
TP_SLIDE = 110                      # the TP bar slides in from the left
TP_RISE = 5.0                       # (19e fix 1) TP gained eases in: the gap closes at this rate (per second)...
TP_RISE_MIN = 10.0                  # ...and never slower than this many % a second, so it always arrives
HEAL = (110, 255, 110)
PARTY_RED = (255, 80, 80)


class BattleScreen:
    plans: dict
    member: int
    wave_began: float
    world: Any
    on_end: Any
    game_over: bool
    rewards: bool
    allowed: Any
    alert: Any
    lock: Any
    background: Any
    time: float
    hurt: dict
    poses: dict
    resolved_poses: list
    fade: dict
    wave: Any
    bullet_images: dict
    bubbles: list
    flash: float
    shards: list
    choice_index: int
    outcome: Any
    arrived: set
    arrivals: dict
    chosen: dict
    numbers: list
    flashes: dict
    box_shakes: dict
    screen_shake: Any
    screen_flash: Any
    spots: list
    vanished: set
    tally: Any
    last_hp: dict
    last_shields: dict
    bars: dict
    nudges: dict
    box_anim: Any
    last_box: Any
    ui: float
    ui_target: float
    leaving: Any
    talk: float
    phase: str
    picked_foe: Any
    picked_ally: Any
    picked_item: Any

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
    standing: Any = None
    layer: Any = None    # what slides, when it isn't in its place
    aside: float
    aside_until: float
    ground: Any = None   # (20.5a fix 1) (a world's background, what's drawn below it)
    GRID = ((10, 4, 22), (48, 22, 72), 18)   # with no background: its colours, and how fast it moves

    @property
    def soul_flip(self):
        """(19f.1) A monster's SOUL is upside down."""
        you: Any = self._you() if self.fight is not None else None
        return you is not None and you.kind == "monster"

    def start(self, fight, world=None, on_end=None, game_over=False, rewards=True, spells=None,
              alert=None, lock=None, background=None):
        """spells: the spell ids a server allows (None: any). alert(on) / lock(on): tell chat
        an attack is coming / has started. background: a Surface, or None for the grid."""
        self.fight = fight
        self.plans, self.member = {}, -1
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
        self.standing = {}        # (20.5a fix 1) id(member) -> where they stand right now
        self.chosen = {}          # (20.5a fix 1) member's index -> the button they picked last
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
        self.last_shields = {}   # (19f.2)
        self.bars = {}            # id(member) or "tp" -> [shown, lag, wait]
        self.nudges = {}          # command index -> how far up it is
        self.box_anim = None      # (when, from rect, to rect)
        self.last_box = None
        self.ui, self.ui_target = 0.0, 1.0   # the party's boxes and buttons: 0 below the screen, 1 up
        self.aside, self.aside_until = 0.0, 0.0   # (20.5a fix 1) 1: down at the bottom edge, for the enemies' turn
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
        words = getattr(self.world, "text_filter", None)
        if words is not None and any(getattr(one, "built", None) for one in list(self.fight.party) + list(self.fight.foes)):
            self.queue = [words(line) for line in self.queue]   # (19f.2: a built ability says what its maker wrote)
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
        self.chosen = {}
        self.flavor = self.fight.flavor()
        self._next_member()

    def _next_member(self):
        """On to the next party member who picks an action (rogue and fallen ones don't)."""
        party = self.fight.party
        self.member += 1
        while self.member < len(party) and (party[self.member].down or party[self.member].rogue
                                            or party[self.member].elsewhere):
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
        while index >= 0 and (party[index].down or party[index].rogue or party[index].elsewhere):
            index -= 1
        if index < 0:
            return
        self.member = index
        self.plans.pop(index, None)
        self._drop_ready(party[index])
        self.mode = "commands"
        self.commands = self._commands(party[index])
        self.cursor = self._came_from()

    def _commands(self, member):
        fight = self.fight
        old = fight.old_ones(member, self.allowed)
        commands = [("FIGHT", True)]
        if member.kind == "monster":   # (19f.1) MAGIC has their Action too, so it's always there
            commands.append(("MAGIC", True))
        elif member.kind == "human":
            commands.append(("ACT", True))
            if old:   # (only where the world or the server lets players use the old spells)
                commands.append(("MAGIC", True))
        else:
            if member.player:
                commands.append(("ACT", True))
            commands.append(("MAGIC", bool(old)))
        return commands + [("ITEM", bool(self._items())), ("SPARE", True), ("DEFEND", True)]

    def _items(self):
        """What can be used now: the bag, less what's been picked this turn for others (20b)."""
        return self.fight.usable_items([plan[1] for index, plan in self.plans.items() if plan[0] == "item" and index != self.member])

    def _spell_ids(self, member):
        """What the MAGIC list has: "action" first for a monster (their way to the enemy's
        ACTs), then their magic and the old spells they can use."""
        if member.kind == "monster":
            return ["action"] + self.fight.own_abilities(member) + self.fight.old_ones(member)
        if member.kind == "human":
            return self.fight.old_ones(member)
        return list(member.spells)

    def _act_ids(self, member):
        """(19f.1) What the ACT list has below the enemy's own ACTs: a human's abilities."""
        return self.fight.own_abilities(member) if member.kind == "human" else []

    def _picked_id(self):
        """The spell or ability the cursor is on ("action" too), or None."""
        if self.phase != "choose" or not 0 <= getattr(self, "member", -1) < len(self.fight.party):
            return None
        member, mode = self.fight.party[self.member], getattr(self, "mode", None)
        if mode == "spell":
            ids = self._spell_ids(member)
        elif mode == "act":
            ids = [None] * (1 + len(self._act_names())) + self._act_ids(member)
        else:
            return None
        return ids[self.cursor] if 0 <= self.cursor < len(ids) else None

    def _act_names(self):
        return [a.name for a in self.picked_foe.enemy.acts]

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
        self.spell_pops = []   # (19f.1) [foe index, what, amount]: WEAK!, RESIST, TIRED
        self.built_shown = []  # (19f.2) [party index, foe index or None]: who used a built ability
        for index, member in enumerate(fight.party):
            if member.down:
                continue
            plan: Any = self.plans.get(index)
            pose = POSE_OF_PLAN.get(plan_look(plan, member)) if plan else None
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
                    self._show_pops()
            elif kind == "spell":
                spell_id, target = plan[1], plan[2]
                if fight.can_cast(member, spell_id, self.allowed) and not getattr(target, "gone", False):
                    before: Any = target.hp if isinstance(target, Foe) else None
                    if spell_id == ba.BUILT_ID:   # (19f.2)
                        lines += self._use_built(index, member, target)
                        continue
                    colour = getattr(fight.spell(member, spell_id), "colour", None) if member.kind == "monster" else None
                    lines += fight.cast(member, spell_id, target, *plan[3:4])
                    if before is not None:
                        if target.hp < before or target.gone:
                            self._react(target)
                        if target.hp < before:   # (19d; 19f.1: a monster's magic in its element's colour)
                            self.number_on_foe(target, before - target.hp, member, colour)
                            self.spell_hits.append([index, target.index, before - target.hp])
                    self._show_pops()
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

    def _use_built(self, index, member, target):
        """(19f.2) A built ability: it may hit every enemy, so each one's HP is looked at. Its lines."""
        fight = self.fight
        before = {foe.index: (foe.hp, foe.gone) for foe in fight.foes}
        lines = fight.cast(member, ba.BUILT_ID, target)
        for foe in fight.foes:
            hp, gone = before[foe.index]
            if foe.hp < hp or foe.gone != gone:
                self._react(foe)
            if foe.hp < hp:
                self.number_on_foe(foe, hp - foe.hp, member)
                self.spell_hits.append([index, foe.index, hp - foe.hp])
        self._show_pops()
        self.built_shown.append([index, target.index if isinstance(target, Foe) else None])
        self.show_built_by(member, self.built_shown[-1][1])
        return lines

    def show_built_by(self, member, foe_index):
        """(19f.2) What a member's built ability looks and sounds like, on everyone it's for."""
        built = ba.clean(member.built)
        if built is None:
            return
        fight, on = self.fight, []
        for part in built["parts"]:
            if not ba.PARTS[part["part"]].foe:
                on += fight.standing if part.get("all") else [member]
            elif part.get("all"):
                on += fight.foes
            elif type(foe_index) is int and 0 <= foe_index < len(fight.foes):
                on.append(fight.foes[foe_index])
        foes = [one for one in on if isinstance(one, Foe)]
        self.show_built(built, foes or on or [member])

    def show_built(self, built, on):
        """(19f.2) An ability's effect and sound. on: the Foes or Members it shows on."""
        kind = built["effect"]
        if kind == "flash":
            self.screen_flash = (self.time, 0.25, (255, 255, 255))
        elif kind == "shake":
            self.screen_shake = (self.time, 0.35, 7)
        elif kind != "none":
            for i, one in enumerate(dict.fromkeys(on)):
                x, y = self._foe_spot(one) if isinstance(one, Foe) else self._member_spot(one)
                self.spots.append([kind, x, y - 45, self.time + i * 0.08, effects.SCREEN])
        if built["sound"] != "none":
            self._sound(built["sound"])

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
        self.wave = Wave(self.fight.faces(self.fight.party, self.next_attacks), seed=self.next_seed)
        self._ready_soul(self.wave)
        self.wave_began = self.time

    def _ready_soul(self, wave):
        """(19f.1) Your SOUL in this attack: Grace makes it faster."""
        you = self._you()
        if wave is not None and you is not None:
            wave.soul.quick = you.soul_speed
            wave.soul.size = you.soul_size   # (19f.2)

    def _end_bullets(self):
        self.lock(False)
        self.wave = None
        if self._check_end():
            return
        lines = self._charges()
        if lines:
            self._messages(lines, self._next_turn)
        else:
            self._next_turn()

    def _next_turn(self):
        if self._check_end():
            return
        self.fight.new_turn()
        self._start_turn()

    def _charges(self):
        """(19f.1) Everyone who used Charge hits now: the lines to show."""
        lines, self.charge_hits = [], []   # (charge_hits: [party index, foe index, damage], for co-op)
        for member, foe, damage, said in self.fight.release_charges():
            self.set_pose(member, "fight")
            self.number_on_foe(foe, damage, member)
            self._react(foe)
            self._foe_sound(foe, "defeated" if foe.defeated and foe.enemy.sounds.get("defeated") else "hurt")
            self.charge_hits.append([self.fight.party.index(member), foe.index, damage])
            lines += said
        return lines

    def _parries(self):
        """(19f.1) Bullets that went back: their numbers. True if that ended the battle."""
        parried, self.fight.parried = self.fight.parried, []
        for member, foe, damage, _line in parried:
            self.set_pose(member, "fight")
            self.number_on_foe(foe, damage, member)
            self._pop(foe, "PARRY!", PARRY_COLOUR)
            self._react(foe)
            self._foe_sound(foe, "defeated" if foe.defeated and foe.enemy.sounds.get("defeated") else "hurt")
        return bool(parried) and self.fight.outcome() is not None

    def _show_pops(self):
        """(19f.1) The words the rules want popping up over enemies."""
        pops, self.fight.pops = self.fight.pops, []
        for foe, what, amount in pops:
            self.spell_pops.append([foe.index, what, amount])
            self.pop_on_foe(foe, what, amount)

    def pop_on_foe(self, foe, what, amount=0):
        if what in ("weak", "resist"):
            self._pop(foe, "WEAK!" if what == "weak" else "RESIST", YELLOW if what == "weak" else GREY)
        elif what in ("tired", "mercy"):
            self._pop(foe, f"{amount:+d}% {what.upper()}", TIRED_COLOUR if what == "tired" else YELLOW)

    def _pop(self, foe, word, colour):
        x, y = self._foe_spot(foe)
        x -= 30
        self.numbers.append(effects.Number(word, colour, x, self._free_y(x, y - 50), self.time, drift=0))

    def _check_end(self):
        outcome = self.fight.outcome()
        if outcome is None:
            return False
        self._end(outcome)
        return True

    def _end(self, outcome: Any):
        self.alert(False)
        self.lock(False)
        self.outcome = outcome
        fight = self.fight
        state = fight.state
        player = self._you()
        if outcome == "lost" and self.game_over:
            self.phase = "shatter"
            self.shatter_time = 0.0
            soul: Any = self.wave.soul if self.wave is not None else None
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
            for _member, companion in self._own_crew():   # (20b)
                companion.change("hp", set_to=max(1, companion.stats["max_hp"] // 4))
        else:
            if state is not None and player is not None:
                state.change("hp", set_to=max(1, player.hp))
            for member, companion in self._own_crew():   # (20b)
                companion.change("hp", set_to=max(1, member.hp))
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
                        lines += state.crew.gain(exp)   # (20b)
                        lines += give_drops(state, fight.items, fight.drops())
                else:
                    lines.append("* You won!")
        self.wave = None
        self._messages(lines, lambda: self._finish(None))

    def _you(self) -> Any:
        """Your own character in the party (the others' are remote in co-op)."""
        return next((m for m in self.fight.party if m.player and not m.remote), None)

    def _own_crew(self):
        """(20b) [(their Member here, their CompanionState)]: your companions who were in it."""
        you = self._you()
        crew: Any = getattr(self.fight.state, "crew", None)
        if you is None or not crew:
            return []
        pairs = [(m, crew.get(m.companion[1])) for m in self.fight.crew if m.companion[0] == (you.pid or 0)]
        return [(m, companion) for m, companion in pairs if companion is not None]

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
        dy = round(ASIDE_DROP * ease("in_out", self.aside)) if self.aside > 0 else 0
        if self.ui >= 1:
            return dy
        return dy + round(UI_DROP * (1 - ease("out", self.ui)))

    def bottom_space(self):
        """(20.5a fix 1) Pixels to keep messages above, at the bottom of the screen: the party's boxes, while down."""
        if not self.active or self.aside <= 0 or self.phase in ("shatter", "gameover"):
            return 0
        return round((self.size[1] - BOXES_Y - ASIDE_DROP - 16) * ease("in_out", self.aside))

    def _step_aside(self, dt):
        """(20.5a fix 1) Down for the enemies' turn, up for yours. A short wait between two attacks (another player's
        game has to answer) changes nothing."""
        if self.phase in ASIDE:
            self.aside_until = self.time + ASIDE_WAIT
        elif self.phase not in BETWEEN:
            self.aside_until = 0.0
        to = 1.0 if self.time < self.aside_until else 0.0
        if not ui.ANIMATIONS:
            self.aside = to
        elif self.aside != to:
            step = dt / ASIDE_TIME
            self.aside = min(to, self.aside + step) if self.aside < to else max(to, self.aside - step)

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

    def number_on_foe(self, foe, amount, attacker, colour=None):
        """A number popping out of an enemy: damage in the attacker's colour (or `colour`), or MISS."""
        x, y = self._foe_spot(foe)
        y = self._free_y(x - 30, y - 50)
        if amount == "MISS":
            self.numbers.append(effects.Number("MISS", GREY, x - 30, y, self.time))
            return
        if colour is None or not COLOUR_NUMBERS:
            colour = self._hit_colour(attacker)
        self.numbers.append(effects.Number(str(amount), colour, x - 30, y, self.time))

    def _free_y(self, x, y):
        """Where a new number goes: above any still showing at the same spot, not on top of them."""
        busy = sum(1 for n in self.numbers if abs(n.x - x) < 90 and 0 <= y - n.y < 95 and self.time - n.born < n.length - n.FADE)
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
        shields = {}
        for one in list(self.fight.party) + list(self.fight.foes):   # (19f.2) a shield that took a hit
            key = id(one)
            shields[key] = (getattr(one, "buffs", None) or {}).get("shield", 0)
            if self.phase == "bullets" and shields[key] < self.last_shields.get(key, 0):
                x, y = self._foe_spot(one) if isinstance(one, Foe) else self._member_spot(one)
                self.numbers.append(effects.Number("BLOCKED", SHIELD_COLOUR, x - 20, self._free_y(x - 20, y - 70), self.time, drift=0))
                self._sound("intro_blip")
        self.last_shields = shields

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
        self._take_places(dt)
        self._step_aside(dt)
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
                if foe.tiredness:
                    detail += f"  TIRED {foe.tiredness}%"
                out.append((foe.name, detail, True))   # (drawn as bars: _draw_foe_bars)
            return out
        if mode == "act":
            return ([("Check", "", True)] + [(name, "", True) for name in self._act_names()]
                    + [self._spell_option(member, a) for a in self._act_ids(member)])
        if mode == "spell":
            return [self._spell_option(member, s) for s in self._spell_ids(member)]
        if mode == "boost":
            return [(name, "", True) for _stat, name in BOOSTS]
        if mode in ("ally", "item_target"):
            return [(m.name, f"HP {max(0, m.hp)}/{m.max_hp}", True) for m in fight.party]
        if mode == "item":
            return [(item.name, f"x{count}", True) for _id, item, count in self._items()]
        if mode == "mercy":
            names = [("Spare", "", True)]
            if fight.flee_allowed:
                names.append(("Flee", "", True))
            return names
        return []

    def _spell_option(self, member, spell_id):
        """(label, detail, enabled) for a spell or ability in a list."""
        if spell_id == "action":
            return action_name(member.name), "", True
        spell = self.fight.spell(member, spell_id) or SPELLS[spell_id]
        if spell_id == ba.BUILT_ID and self.fight.why_not(member, spell):   # (19f.2: the line below says why)
            used = "once" in spell.drawbacks and member.built_used and not spell.reason
            return spell.name, "used" if used else "", False
        return spell.name, f"{spell.tp}% TP", self.fight.can_cast(member, spell_id, self.allowed)

    def _cells(self, count):
        """Where each option of the list goes: [(column, row)], and how many columns there are.
        ACTs, spells and items are in two columns (three when there are more than fit), a
        human's abilities on a row of their own below the enemy's ACTs (19f.1)."""
        if self.mode not in ("act", "spell", "item"):
            return [(0, i) for i in range(count)], 1
        below = len(self._act_ids(self.fight.party[self.member])) if self.mode == "act" else 0
        above = count - below
        columns = 3 if self.mode == "act" and above > (4 if below else 6) else 2
        cells = [(i % columns, i // columns) for i in range(above)]
        first = math.ceil(above / columns)
        return cells + [(i % columns, first + i // columns) for i in range(below)], columns

    def _step(self, key, count):
        """The option an arrow key leads to: Left and Right go through them in order, Up and Down
        to the row above or below (the nearest in it)."""
        cells, columns = self._cells(count)
        if columns == 1 or key in LEFT + RIGHT:
            return (self.cursor + (-1 if key in UP + LEFT else 1)) % count
        column, row = cells[self.cursor]
        last: int = max(r for _c, r in cells)
        rows = last + 1
        row = (row + (-1 if key in UP else 1)) % rows
        there = [i for i, cell in enumerate(cells) if cell[1] == row]
        return min(there, key=lambda i: (abs(cells[i][0] - column), i))

    def _move(self, key):
        if self.mode == "commands":
            step = -1 if key in LEFT + UP else 1
            self.cursor = (self.cursor + step) % len(self.commands)
        else:
            options = self._options()
            if not options:
                return
            self.cursor = self._step(key, len(options))
        self._sound("hover")

    def _back(self):
        self._sound("hover")
        if self.mode == "commands":
            self._previous_member()
        elif self.mode in ("act", ):
            self.mode, self.cursor = "act_enemy", 0
        elif self.mode == "act_enemy" and self.fight.party[self.member].kind == "monster":
            self.mode, self.cursor = "spell", 0   # (19f.1: their Action is in MAGIC)
        elif self.mode == "boost" and len(self.fight.party) > 1:
            self.mode, self.cursor = "ally", 0
        elif self.mode in ("spell_enemy", "ally", "boost"):
            if self.fight.party[self.member].kind == "human" and self.picked_spell in self._act_ids(
                    self.fight.party[self.member]):
                self.mode, self.cursor = "act", 0
            else:
                self.mode, self.cursor = "spell", 0
        elif self.mode == "item_target":
            self.mode, self.cursor = "item", 0
        elif self.mode == "spare_target":
            self.mode, self.cursor = "mercy", 0
        else:
            self.mode, self.cursor = "commands", self._came_from()

    def _came_from(self):
        """(20.5a fix 1) The button this member picked last this turn: X goes back to it."""
        return min(self.chosen.get(self.member, 0), len(self.commands) - 1)

    def _confirm(self):
        fight, member = self.fight, self.fight.party[self.member]
        if self.mode == "commands":
            self.chosen[self.member] = self.cursor
            name, enabled = self.commands[self.cursor]
            if not enabled:
                self._sound("hover")
                return None
            self._sound("click")
            if name == "DEFEND":
                return self._plan(("defend",))
            self.mode = {"FIGHT": "enemy", "ACT": "act_enemy", "MAGIC": "spell", "ITEM": "item",
                         "SPARE": "mercy"}[name]
            self.cursor = 0
            if self.mode == "mercy" and not fight.flee_allowed:
                self.mode = "spare_target"
            return None
        options = self._options()
        if not options or not options[self.cursor][2]:
            self._sound("hover")
            return None
        self._sound("click")
        index = self.cursor
        foes = fight.foes_left
        if self.mode == "enemy":
            return self._plan(("fight", foes[index]))
        if self.mode == "act_enemy":
            self.picked_foe = foes[index]
            self.mode, self.cursor = "act", 0
            return None
        if self.mode == "act":
            acts = self.picked_foe.enemy.acts
            if index > len(acts):   # (19f.1) one of a human's abilities
                self._pick_spell(member, self._act_ids(member)[index - 1 - len(acts)], self.picked_foe)
                return None
            act = None if index == 0 else acts[index - 1]
            return self._plan(("act", self.picked_foe, act))
        if self.mode == "spell":
            spell_id = self._spell_ids(member)[index]
            if spell_id == "action":   # (19f.1) a monster's way to the enemy's ACTs
                self.mode, self.cursor = "act_enemy", 0
                return None
            self._pick_spell(member, spell_id)
            return None
        if self.mode == "ally":
            self.picked_ally = fight.party[index]
            if getattr(fight.spell(member, self.picked_spell), "kind", None) == "boost":
                self.mode, self.cursor = "boost", 0
                return None
            return self._plan(("spell", self.picked_spell, fight.party[index]))
        if self.mode == "boost":
            return self._plan(("spell", self.picked_spell, self.picked_ally, BOOSTS[index][0]))
        if self.mode == "spell_enemy":
            return self._plan(("spell", self.picked_spell, foes[index]))
        if self.mode == "item":
            self.picked_item = self._items()[index][0]
            if len(fight.party) == 1:
                return self._plan(("item", self.picked_item, member))
            self.mode, self.cursor = "item_target", 0
            return None
        if self.mode == "item_target":
            return self._plan(("item", self.picked_item, fight.party[index]))
        if self.mode == "mercy":
            if index == 0:
                self.mode, self.cursor = "spare_target", 0
                return None
            return self._plan(("flee",))
        if self.mode == "spare_target":
            return self._plan(("spare", foes[index]))
        return None

    def _pick_spell(self, member, spell_id, foe=None):
        """A spell or ability was picked: on to who it's for, unless that's clear (foe: the
        enemy already picked, for the ones in the ACT list)."""
        self.picked_spell = spell_id
        spell = self.fight.spell(member, spell_id) or SPELLS[spell_id]
        target = getattr(spell, "target", "ally" if spell.kind == "heal" else "foe")
        if target == "none":
            return self._plan(("spell", spell_id, member))
        if target == "foe" and foe is not None:
            return self._plan(("spell", spell_id, foe))
        if spell.kind == "boost" and len(self.fight.party) == 1:   # (alone: your own attack)
            return self._plan(("spell", spell_id, member, "attack"))
        self.mode, self.cursor = ("ally" if target == "ally" else "spell_enemy"), 0
        return None

    def _plan(self, plan):
        self.show_ready(self.fight.party[self.member], plan_look(plan, self.fight.party[self.member]))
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
            if self._parries():   # (19f.1: a bullet sent back beat the last one)
                self._end_bullets()
                return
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
        height = surface.get_height() - PANEL_TOP
        if dy:
            if self.layer is None or self.layer.get_size() != surface.get_size():
                self.layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
            layer = self.layer
            layer.fill((0, 0, 0, 0), (0, PANEL_TOP, surface.get_width(), height))
        self._draw_status(layer)
        if phase == "choose":
            self._draw_menu(layer)
        elif phase == "fight":
            self._draw_bar(layer)
        elif phase == "messages":
            self.box.draw(layer)
        elif phase in ASIDE and self.aside < 1:   # (the text box, empty, on its way down)
            layer.blit(self.menu_back, self.box.bottom_rect)
        if 0 < dy < height:
            surface.blit(layer, (0, PANEL_TOP + dy), (0, PANEL_TOP, surface.get_width(), height - dy))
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
            top = self.background.get_height()
            if top < self.size[1]:
                if self.ground is None or self.ground[0] is not self.background:
                    self.ground = self.background, ground_below(self.background, (self.size[0], self.size[1] - top))
                surface.blit(self.ground[1], (0, top))
            return
        back, lines, speed = self.GRID
        surface.fill(back)
        shift = int(self.time * speed) % 40
        for x in range(-40 + shift, self.size[0], 40):
            surface.fill(lines, (x, 0, 2, self.size[1]))
        for y in range(-40 + shift, self.size[1], 40):
            surface.fill(lines, (0, y, self.size[0], 2))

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
        pose: Any = self.poses.get(id(member))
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
        at: Any = (self.standing or {}).get(id(member))   # (on their way to another place, when somebody joined or left)
        return (round(at[0]), round(at[1])) if at is not None else self._member_place(member)

    def _member_place(self, member):
        return stand_at(self.fight.party.index(member), len(self.fight.party))

    def _take_places(self, dt):
        """(20.5a fix 1) Everyone on your side goes to their place: at once as they come in, and walking there when
        the party gets bigger or smaller."""
        before, self.standing = self.standing or {}, {}
        for member in self.fight.party:
            to = self._member_place(member)
            at: Any = before.get(id(member))
            if at is None or not ui.ANIMATIONS or math.dist(at, to) < 0.6:
                self.standing[id(member)] = to
            else:
                k = 1.0 - math.exp(-MOVE_UP * dt)
                self.standing[id(member)] = (at[0] + (to[0] - at[0]) * k, at[1] + (to[1] - at[1]) * k)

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
        you: Any = self._you() or (self.fight.party[0] if self.fight.party else None)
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
        return stand_at(foe.index, len(self.fight.foes), foe=True)

    def _draw_party(self, surface):
        for member in self.fight.party:
            x, y = self._member_spot(member)
            arrived: Any = self.arrivals.get(id(member))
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
            if getattr(foe, "down", False) and not foe.gone:   # (20.5b: as on your own side)
                image.set_alpha(110)
            if foe.gone:
                image.set_alpha(round(255 * fade))
                x += round((1 - fade) * (60 if foe.spared else 0))
            ox, oy = frame.origin
            surface.blit(image, (x - ox * scale, y - oy * scale))
            if fade >= 1:
                self._draw_flash(surface, ("foe", foe.index), image, (x - ox * scale, y - oy * scale))
                if foe.buffs and not self.fight.between_players:   # (19f.2) what's lasting on it, below its feet
                    signs = sum(k in SIGNS for k in foe.buffs)
                    self._draw_buffs(surface, pygame.Rect(x - 100, y + 16, 108 + signs * 12, 1), foe)

    def _draw_flash(self, surface, key, image, spot):
        """(19d) Someone just hit: white all over, fading."""
        when: Any = self.flashes.get(key)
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

        def height(v):
            return round(inner * max(0, min(TP_MAX, v)) / TP_MAX)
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
        spell_id = self._picked_id()
        if spell_id is None or spell_id == "action":
            return 0
        return (self.fight.spell(self.fight.party[self.member], spell_id) or SPELLS[spell_id]).tp

    def _draw_status(self, surface):
        party = self.fight.party
        width = 300
        start = (self.size[0] - (width * len(party) + 16 * (len(party) - 1))) // 2
        for i, member in enumerate(party):
            rect = pygame.Rect(start + i * (width + 16), BOXES_Y, width, 46)
            shaking: Any = self.box_shakes.get(id(member))   # (19d) its owner was just hit
            if shaking is not None:
                if self.time - shaking >= BOX_SHAKE[0]:
                    del self.box_shakes[id(member)]
                else:
                    rect.x += effects.shake(self.time - shaking, BOX_SHAKE[0],
                                            effects.gentle_shake(BOX_SHAKE[1], BOX_SHAKE[0])[0])
            active = self.phase == "choose" and i == self.member
            pygame.draw.rect(surface, (0, 0, 0), rect)
            pygame.draw.rect(surface, YELLOW if active else GREY, rect, width=2)
            self._draw_hp(surface, rect, member.name, id(member), member.hp, member.max_hp, YELLOW if active else WHITE, member.down)
            self._draw_buffs(surface, rect, member)

    def _names_here(self):
        """Everyone's names, for lines that have to be shorter."""
        return [m.name for m in self.fight.party] + [f.name for f in self.fight.foes]

    def _draw_hp(self, surface, rect, name, key, hp, max_hp, colour, down=False):
        """What's in somebody's box: their name, shortened when it's long, then the bar, which gives way to big numbers."""
        room = self.small.size(f"{max_hp}/{max_hp}")[0]
        bar = pygame.Rect(rect.x + 130, rect.y + 12, max(16, min(90, rect.width - 148 - room)), 20)
        surface.blit(self.small.render(short_name(self.small, name, bar.x - rect.x - 18), True, colour), (rect.x + 10, rect.y + 8))
        surface.fill(HP_BG, bar)
        shown, lag, _wait = self.bars.get(key) or (max(0, hp), max(0, hp), 0)

        def width_of(v: float):
            return round(bar.width * max(0.0, min(float(max_hp), v)) / max(1, max_hp))
        if lag > shown:   # (19d) what was just lost, catching up a moment later
            surface.fill(LAG_COLOUR, (bar.x, bar.y, width_of(lag), bar.height))
        surface.fill((255, 255, 0) if not down else RED, (bar.x, bar.y, width_of(shown), bar.height))
        text = fit_text(self.small, "DOWN" if down else f"{max(0, round(shown))}/{max_hp}", rect.right - bar.right - 16)
        surface.blit(self.small.render(text, True, RED if down else WHITE), (bar.right + 8, rect.y + 8))

    @staticmethod
    def _draw_buffs(surface, rect, who):
        """(19f.1) Little signs on the top edge of someone's box: what's lasting on them. A dot
        beside one for each turn it has left after this one."""
        x = rect.right - 8
        signs = [(k, n) for k, n in (getattr(who, "buffs", None) or {}).items() if k in SIGNS]
        if getattr(who, "charging", None) is not None:
            signs.append(("charge", 1))
        if getattr(who, "drawing", None) is not None:
            signs.append(("draw", 1))
        for name, turns in signs:
            colour, pattern = SIGNS[name]
            turns = 1 if name in LASTING else turns
            width = 7 * 2 + (4 if turns > 1 else 0)
            x -= width + 6
            surface.fill((0, 0, 0), (x - 3, rect.y - 9, width + 6, 20))
            for row, line in enumerate(pattern):
                for col, cell in enumerate(line):
                    if cell == "X":
                        surface.fill(colour, (x + col * 2, rect.y - 6 + row * 2, 2, 2))
            for dot in range(turns - 1):
                surface.fill(colour, (x + 16, rect.y + 4 - dot * 5, 3, 3))

    def _draw_menu(self, surface):
        rect = self.box.bottom_rect
        surface.blit(self.menu_back, rect)
        if self.mode == "commands":
            self._draw_commands(surface)
            text = fit_line(self.font, self.flavor, self._names_here(), rect.width - 80)
            surface.blit(self.font.render(text, True, WHITE), (rect.x + 40, rect.y + 30))
            return
        if self._buttons_stay():
            self._draw_commands(surface, away=True)
        options = self._options()
        cells, columns = self._cells(len(options))
        col_w = (rect.width - 120) // columns
        row_h, top = self.font.get_height() + 6, rect.y + 26
        last: int = max((r for _c, r in cells[:12]), default=0)
        if last > 2:   # (19f.1) four rows, and a line below them
            row_h, top = min(row_h, 36), rect.y + 14
        colours = self._option_colours(options)
        foes = self.fight.foes_left if self.mode in FOE_LISTS else []
        for i, (label, detail, enabled) in enumerate(options[:12]):
            col, row = cells[i]
            x = rect.x + 70 + col * col_w
            y = top + row * row_h
            if i < len(foes):
                self._draw_foe_name(surface, foes[i], x, y)
                self._draw_foe_bars(surface, foes[i], x + 330, y)
            else:
                d: Any = self.small.render(detail, True, GREY if enabled else DISABLED) if detail else None
                room = col_w - 48 if columns > 1 else 400 if d is not None else rect.width - 110
                label = fit_text(self.font, label, room - (d.get_width() + 8 if d is not None else 0))   # (19f.2: a name of your own can be long)
                surface.blit(self.font.render(label, True, colours[i] if enabled else DISABLED), (x, y))
                if d is not None:
                    surface.blit(d, (x + (col_w - 40 if columns > 1 else 400) - d.get_width(), y + 6))
            if i == self.cursor:   # (19d fix 1: it glides from one to the next)
                _heart(surface, *ui.GLIDE.at((id(self), "list", self.mode), x - 34, y + 8))
        words = self._note()
        if words:   # (19f.2: a built ability's can be long: two lines, where there's room)
            room = last <= 2
            said = wrap_text(self.small, words, rect.width - 110)
            if len(said) > (2 if room else 1):
                said = said[:1] + [" ".join(said[1:])] if room else [" ".join(said)]
            for i, line in enumerate(said):
                surface.blit(self.small.render(fit_text(self.small, line, rect.width - 110), True, GREY),
                             (rect.x + 70, rect.bottom - 40 - (len(said) - 1 - i) * 22))

    def _option_colours(self, options):
        """The colour of each option's name: white, a human's abilities in their SOUL's colour and a
        monster's magic in its element's (19f.1)."""
        member = self.fight.party[self.member]
        if self.mode == "spell" and member.kind == "monster":
            ids = self._spell_ids(member)
        elif self.mode == "act":
            below = self._act_ids(member)
            ids = [None] * (len(options) - len(below)) + below
        else:
            return [WHITE] * len(options)
        spells = [self.fight.spell(member, s) if s else None for s in ids]
        return [getattr(s, "colour", None) or WHITE for s in spells] + [WHITE] * (len(options) - len(ids))

    def _note(self):
        """The line under a list: what the picked spell or ability does."""
        spell_id = self._picked_id()
        if spell_id is None:
            return ""
        if spell_id == "action":
            return "Do one of an enemy's ACTs."
        spell = self.fight.spell(self.fight.party[self.member], spell_id) or SPELLS[spell_id]
        return self._describe(spell)

    def _describe(self, spell):
        if isinstance(spell, ba.Built):   # (19f.2)
            return self.fight.why_not(self.fight.party[self.member], spell) or self._built_words(spell)
        return spell.description

    @staticmethod
    def _built_words(built):
        """What it really does, then its maker's own words (when there's room)."""
        return f"{built.description} {built.words}" if built.words else built.description

    def _draw_foe_name(self, surface, foe, x, y):
        """An enemy's name in a list: yellow when it can be spared, blue when it's TIRED (19f.1), half
        and half when it's both, as in DELTARUNE."""
        colour = YELLOW if foe.sparable else TIRED_COLOUR if foe.tired else WHITE
        shown = short_name(self.font, foe.name, 310)
        name = self.font.render(shown, True, colour)
        surface.blit(name, (x, y))
        if foe.sparable and foe.tired:
            half = name.get_width() // 2
            blue = self.font.render(shown, True, TIRED_COLOUR)
            surface.blit(blue, (x + half, y), (half, 0, blue.get_width() - half, blue.get_height()))

    MERCY_BARS = True

    def _draw_foe_bars(self, surface, foe, x, y):
        """(19f.1) An enemy's HP and mercy in a list, as bars, with the sliver above its HP that
        fills up as it gets TIRED (none until it starts to: 20.5a fix 1)."""
        percent = math.ceil(100 * foe.hp / foe.max_hp)
        for i, (word, value, colour, back) in enumerate((("HP", percent, FOE_HP, HP_BG),
                                                         ("MERCY", foe.mercy, YELLOW, MERCY_BG))
                                                        [:2 if self.MERCY_BARS else 1]):
            label = self.small.render(word, True, GREY)
            left = x + i * 260
            surface.blit(label, (left, y + 6))
            bar = pygame.Rect(left + (40 if i == 0 else 78), y + 8, 150, 20)
            surface.fill(back, bar)
            surface.fill(colour, (bar.x, bar.y, round(bar.width * max(0, min(100, value)) / 100), bar.height))
            text = self.small.render(f"{value}%", True, (0, 0, 0) if value >= 50 else WHITE)
            surface.blit(text, text.get_rect(center=(bar.centerx, bar.centery)))
            if i == 0 and foe.enemy.tires and foe.tiredness > 0:
                sliver = pygame.Rect(bar.x, bar.y - 7, bar.width, 4)
                surface.fill(TIRED_BG, sliver)
                surface.fill(TIRED_COLOUR, (sliver.x, sliver.y, round(sliver.width * foe.tiredness / 100), sliver.height))

    @staticmethod
    def _buttons_stay():
        """(20.5a fix 1) While a list is open: are the buttons still above it, dimmed?"""
        return True

    def _draw_commands(self, surface, away=False):
        """The buttons. `away`: a list is open, so they're dimmed, and the one it's from keeps some of its colour."""
        width, gap = COMMAND_W, COMMAND_GAP
        picked = self._came_from() if away else self.cursor
        total = len(self.commands) * width + (len(self.commands) - 1) * gap
        x = (self.size[0] - total) // 2
        for i, (name, enabled) in enumerate(self.commands):
            up: float = self.nudges.get(i, 0)
            rect = pygame.Rect(x + i * (width + gap), COMMAND_Y + round(up), width, 48)   # (19d: picked: up)
            selected = i == picked
            if away:
                color = DIM_ORANGE if selected else DIM if enabled else DIM_OFF
            else:
                color = ORANGE if selected and enabled else (WHITE if enabled else DISABLED)
            pygame.draw.rect(surface, (0, 0, 0), rect)
            pygame.draw.rect(surface, color, rect, width=3 if selected else 2)
            label = self.font.render(name, True, color)
            surface.blit(label, label.get_rect(center=(rect.centerx + (8 if selected else 0), rect.centery)))
            if selected and not away:   # (19d fix 1: it glides from button to button)
                _heart(surface, *ui.GLIDE.at((id(self), "commands"), rect.x + 10, rect.centery - 7))

    def _draw_bar(self, surface):
        rect = self.box.bottom_rect
        surface.blit(self.menu_back, rect)
        who = self.small.render(fit_line(self.small, f"{self.striker.name} attacks {self.target.name}: press Z on the mark",
                                         (self.striker.name, self.target.name), BAR.width), True, GREY)
        surface.blit(who, (BAR.x, BAR.y - 40))
        pygame.draw.rect(surface, (0, 0, 0), BAR)
        pygame.draw.rect(surface, WHITE, BAR, width=2)
        surface.fill((60, 60, 60), (BAR.x + 40, BAR.y + 8, BAR.width - 80, BAR.height - 16))
        surface.fill(GREEN, (TARGET_X - 6, BAR.y + 4, 12, BAR.height - 8))
        if not self.struck:
            x = round(self._bar_x())
            surface.fill(WHITE, (x - 3, BAR.y - 6, 6, BAR.height + 12))

    def _draw_bubbles(self, surface):
        below = 0
        for foe, text in self.bubbles:   # (20.5b fix 1: a long one takes more lines, and starts under the one before)
            x, y = self._foe_spot(foe)
            lines = wrap_text(self.small, text, BUBBLE_W)
            line_h = self.small.get_height()
            widest: int = max(self.small.size(line)[0] for line in lines)
            rect = pygame.Rect(0, 0, widest + 24, line_h * len(lines) + 16)
            rect.midright = (x - 58, y - 80)
            rect.top = max(rect.top, below, 8)
            below = rect.bottom + 6
            at = max(rect.top + 10, min(rect.bottom - 10, y - 80))
            pygame.draw.rect(surface, WHITE, rect)
            pygame.draw.polygon(surface, WHITE, [(rect.right - 2, at - 8), (rect.right - 2, at + 8), (rect.right + 16, at)])
            for i, line in enumerate(lines):
                surface.blit(self.small.render(line, True, (0, 0, 0)), (rect.x + 12, rect.y + 8 + i * line_h))

    def _draw_bullets(self, surface, soul=True):
        left, top, width, height = self._drawn_box()   # (19d: growing or shrinking to the attack's size)
        pygame.draw.rect(surface, (0, 0, 0), (left, top, width, height))
        pygame.draw.rect(surface, WHITE, (left - 4, top - 4, width + 8, height + 8), width=4)
        souldraw.draw_under(surface, self.wave)   # (19a)
        for b in self.wave.bullets:
            if left - b.r <= b.x <= left + width + b.r and top - b.r <= b.y <= top + height + b.r:
                souldraw.draw_bullet(surface, b, self._bullet_image(b.image) if b.image else None)
        souldraw.draw_over(surface, self.wave, self.soul_fill, soul=soul, flip=self.soul_flip)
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
                _heart(surface, round(x) - 7, round(y) - 7, color=colour, flip=self.soul_flip)
            else:
                for shard in self.shards:
                    surface.fill(colour, (round(shard[0]), round(shard[1]), 5, 5))
                if t < 0.9:   # the broken heart, a moment before it falls apart
                    _heart(surface, round(x) - 11, round(y) - 7, left_only=True, color=colour, flip=self.soul_flip)
                    _heart(surface, round(x) - 3, round(y) - 7, right_only=True, color=colour, flip=self.soul_flip)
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


def ground_below(picture, size):
    """(20.5a fix 1) What's under a world's own background, which only covers the top: the colours along its bottom
    edge, going on downwards and getting darker."""
    wide, high = picture.get_size()
    edge = pygame.transform.scale(picture.subsurface((0, high - 6, wide, 6)), (wide, 1))
    colours = [edge.get_at((x, 0))[:3] for x in range(0, wide, max(1, wide // 160))]
    soft, reach = [], 6   # (each as the average of those around it, so it isn't stripes)
    for i in range(len(colours)):
        near = colours[max(0, i - reach):i + reach + 1]
        soft.append(tuple(sum(c[part] for c in near) / len(near) for part in range(3)))
    small = pygame.Surface((len(soft), max(1, size[1] // 10)))
    for y in range(small.get_height()):
        light = 0.75 - 0.5 * y / small.get_height()
        for x, colour in enumerate(soft):
            small.fill(tuple(round(c * light) for c in colour), (x, y, 1, 1))
    return pygame.transform.scale(small, size)


def stand_at(index, count, foe=False):
    """(20.5a fix 1) Where somebody stands in a battle (their feet): the `index`th of `count` on their side."""
    taken = TAKEN[max(1, min(count, len(PLACES)))]
    x, y = PLACES[taken[max(0, min(index, len(taken) - 1))]]
    return (SCREEN_WIDTH - x if foe else x), y


def _arc(home, p):
    """(19b) Where someone jumping in from the left is, p (0..1) of the way."""
    k = ease("out", max(0.0, min(1.0, p)))
    return round(lerp(LEFT_EDGE, home[0], k)), round(home[1] - ARRIVE_JUMP * 4 * k * (1 - k))


def _held(keys, group):
    return 1 if any(keys[k] for k in group) else 0


def _move(keys):
    """(dx, dy) for the soul from the arrow keys (or WASD)."""
    return _held(keys, RIGHT) - _held(keys, LEFT), _held(keys, DOWN) - _held(keys, UP)


def _fire(keys):
    """(19a) Z (or Enter) held: a yellow SOUL shoots."""
    return bool(_held(keys, CONFIRM))


def plan_look(plan, member):
    """(19f.1) The kind of a plan as its pose goes: a human's abilities are ACTs, not magic."""
    if plan[0] == "spell" and getattr(member, "kind", None) == "human" and (plan[1] == ba.BUILT_ID or (
            ABILITIES.get(plan[1]) is not None and ABILITIES[plan[1]].element is None)):
        return "act"
    return plan[0]


def _heart(surface, x, y, size=3, left_only=False, right_only=False, color=HEART_RED, flip=False):
    for row, pattern in enumerate(reversed(HEART) if flip else HEART):
        for col, cell in enumerate(pattern):
            if cell != "X" or (left_only and col > 2) or (right_only and col < 2):
                continue
            surface.fill(color, (x + col * size, y + row * size, size, size))
