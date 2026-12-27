"""The overworld: walking around a world's rooms.

    overworld = Overworld(world, audio, report=toast.show)   # starts in the world's start room
    overworld.update(dt, pygame.key.get_pressed())          # every frame, unless paused
    overworld.draw(screen)

Rooms are drawn at their real pixel size into a small view, then scaled up by ZOOM
with no smoothing, so pixel art stays sharp and nothing is ever half a pixel off.
Controls: arrow keys or WASD to walk, hold Shift or X to run, Z or Enter to talk to
whatever you're facing (pass overworld.handle_event every event while not paused).

Scripts (events.py) run here: talking, triggers, a room's on_enter and items' "use".
While one runs, the player can't move. `state` holds the flags and items.

Saving: `save_wanted` turns True when a room is entered or a script says
{"do": "save"}; main.py saves once nothing is going on (see `busy`) using snapshot().
Overworld(..., start=progress) carries on from a save instead of the start room.
"""
import math
from typing import Any

import pygame

import effects   # (19d)
import people   # (19f.3)
import ui   # (19d fix 1: ui.ANIMATIONS)
from areas import NO_BATTLES, been_flag, clean_area, clean_side
from dialogue import DEFAULT_VOICE, pages_from_text
from events import CURVES, Action, Page, ScriptRunner, color_rgb, is_party
from tween import ease, lerp
from sprites import FACINGS, load_look, load_look_file
from transitions import Run
from worlds import WorldError

ZOOM = 3                 # 1280x720 shows 427x240 room pixels (240 tall, like Deltarune)
WALK_SPEED = 90          # room pixels per second
RUN_SPEED = 150
MAX_STEP = 1 / 20        # longest frame time used for movement, so a hitch can't skip walls
FADE_TIME = 0.25         # seconds to fade out, and again to fade in, when changing rooms (the
# game's "fade" transition; 19b: a world can pick another, transitions.py)
FRAME_TIME = 0.15        # seconds per walking frame (running is 1.5x faster)

LEFT_KEYS = (pygame.K_LEFT, pygame.K_a)
RIGHT_KEYS = (pygame.K_RIGHT, pygame.K_d)
UP_KEYS = (pygame.K_UP, pygame.K_w)
DOWN_KEYS = (pygame.K_DOWN, pygame.K_s)
RUN_KEYS = (pygame.K_LSHIFT, pygame.K_RSHIFT, pygame.K_x)
TALK_KEYS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER)
REACH = 14               # how far in front of the player you can talk to things (room px)
HINT_REACH = 20          # (19d fix 1) how close you are for the bobbing Z to show (room px, any side)
FLASH_GAP = 0.5          # (19e) a script's flashes never come quicker than this
Z_KEY = ("XXXXX",        # the Z it shows, 5 x 5 cells
         "...X.",
         "..X..",
         ".X...",
         "XXXXX")
TEXTBOX_TOP_BELOW = 470  # player's feet lower than this on screen -> text box goes on top
OPPOSITE = {"down": "up", "up": "down", "left": "right", "right": "left"}


SEAT_FRONT = 7             # (19f.3) sitting on a seat: your feet are this far in front of its own
HOP_TIME, HOP_HEIGHT = 0.24, 10


class Player:
    """The player: where they stand and how they look (a sprites.Sheet). `anim` is the
    walking animation's clock; `action` a pose or emote a script started ("sit"), which
    lasts until it ends by itself or the player walks."""

    def __init__(self, sheet):
        self.sprite = sheet
        self.x = self.y = 0.0     # feet position in room pixels
        self.facing = "down"
        self.walking = False
        self.running = False
        self.anim = 0.0
        self.idle_time = 0.0
        self.action = None
        self.action_time = 0.0
        self.flip = False         # (20.5a fix 3) the pose is mirrored (F, or Flip in the E menu)
        self.form = None          # (17c) the form you've picked (None: Normal)
        self.lift = 0.0           # (19f.3) pixels off the ground (jumping onto a seat)
        self.mask = None          # (19f.3) hide and seek: the Sheet of what you look like instead
        self.in_spot = False      # (19f.3) ...or in a hiding spot: not drawn at all

    def box(self, x=None, y=None):
        """Hitbox (left, top, right, bottom) with the feet at (x, y)."""
        x = self.x if x is None else x
        y = self.y if y is None else y
        w, h = self.sprite.hitbox
        return x - w / 2, y - h, x + w / 2, y

    def frame(self):
        """The sprites.Frame to draw now (an image and the point that stands on the ground)."""
        if self.mask is not None:
            return self.mask.frame("idle", "down", 0)
        form = self.form
        if self.action:
            frame = self.sprite.frame(self.action, self.facing, self.action_time, form)
            return frame.flipped() if self.flip else frame
        if self.walking:
            name = "run" if self.running and self.sprite.has("run", form) else "walk"
            return self.sprite.frame(name, self.facing, self.anim, form)
        return self.sprite.frame("idle", self.facing, self.idle_time, form)


class Actor:
    """A character in the room drawn from a sheet (an object with a "sprite"). Its Tiled
    properties: string "facing" (down/up/left/right), string "animation" (what it does
    when nothing else is going on, default "idle") and bool "turn" (false = doesn't turn
    to face you when you talk to it)."""

    def __init__(self, obj, sheet):
        props = obj.properties
        self.obj = obj
        self.sheet = sheet
        self.home = props.get("facing") if props.get("facing") in FACINGS else "down"
        self.facing = self.home
        base = props.get("animation")
        self.base = base if isinstance(base, str) and sheet.has(base) else "idle"
        self.action = None
        self.time = 0.0
        self.turns = sheet.turns and props.get("turn", True) is not False
        self.walking = self.running = False   # (19e) a script walking them somewhere

    def frame(self):
        if self.walking and not self.action:   # (19e)
            name = "run" if self.running and self.sheet.has("run") else "walk"
            if self.sheet.has(name):
                return self.sheet.frame(name, self.facing, self.time * (1.5 if self.running else 1.0))
        return self.sheet.frame(self.action or self.base, self.facing, self.time)

    def play(self, animation):
        self.action = None if animation == self.base else animation
        self.time = 0.0


class RemotePlayer:
    """Another player in this room, as the server last described them. They glide from
    where they're drawn to where they are, so updates a few times a second look smooth."""
    SNAP = 48   # further than this (a teleport), jump straight there

    def __init__(self, data, sheet):
        self.id = data.get("id")
        self.name = str(data.get("name", "?"))[:20]
        self.sheet = sheet
        self.x = self.y = 0.0
        self.facing = "down"
        self.walking = self.running = False
        self.action = None
        self.flip = False         # (20.5a fix 3) that pose is mirrored
        self.form = None          # (17c) the form they're in, as their game said
        self.battle = False       # in a battle (shown on the name tag)
        self.fight = None         # (20.5c) ...a serious one: "on", or "help" while others can join their side
        self.editing = False      # (16c.5) editing a room live (shown on the name tag too)
        self.shop = False         # (16d) their shop is open ("(shop)"), or they're in someone's
        self.shopping = False
        self.trading = False      # (16e) in a trade ("(trading)")
        self.crew = []            # (20b) companions behind them: [[id, how far behind], ...]
        self.playing = None       # (19f.3) "dodge", "chairs" or "hide" ("(playing)")
        self.hiding = False       # (19f.3) hiding, in hide and seek: no name tag, no Z
        self.disguise = None      # (19f.3) ...as an object: its look's name
        self.mask = None          # that look's Sheet (Overworld finds it)
        self.anim = self.action_time = self.idle_time = 0.0
        self.apply(data)
        self.draw_x, self.draw_y = self.x, self.y

    def apply(self, data: Any):
        key: Any
        for key in ("x", "y"):
            value = data.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                setattr(self, key, float(value))
        if data.get("facing") in FACINGS:
            self.facing = data["facing"]
        self.walking = data.get("walking") is True
        self.running = data.get("running") is True
        action = data.get("action") if isinstance(data.get("action"), str) else None
        if action != self.action:
            self.action, self.action_time = action, 0.0
        self.flip = data.get("flip") is True   # (20.5a fix 3) their pose is mirrored
        self.form = data.get("form") if isinstance(data.get("form"), str) else None   # (17c)
        if "battle" in data:
            self.fight = data.get("fight") if data.get("fight") in ("on", "help") else None   # (20.5c)
            self.battle = data["battle"] is True or self.fight is not None
        if "editing" in data:
            self.editing = data["editing"] is True
        for key in ("shop", "shopping", "trading"):   # (16d, 16e)
            if key in data:
                setattr(self, key, data[key] is True)
        self.apply_game(data)
        self.apply_crew(data)

    def apply_crew(self, data):
        """(20b) Who walks behind them."""
        if isinstance(data.get("crew"), list):
            self.crew = [c for c in data["crew"][:4] if isinstance(c, list) and len(c) == 2 and isinstance(c[0], str)
                         and type(c[1]) is int and 1 <= c[1] <= 8]

    def apply_game(self, data):
        """(19f.3) What a game at a sign makes of them."""
        if "playing" in data:
            self.playing = data["playing"] if isinstance(data["playing"], str) else None
        if "hiding" in data:
            self.hiding = data["hiding"] is True
        if "disguise" in data:
            self.disguise = data["disguise"] if isinstance(data["disguise"], str) else None

    def update(self, dt):
        dx, dy = self.x - self.draw_x, self.y - self.draw_y
        distance = math.hypot(dx, dy)
        step = max(RUN_SPEED * 1.2, distance * 8) * dt
        if distance > self.SNAP or distance <= step:
            self.draw_x, self.draw_y = self.x, self.y
        else:
            self.draw_x += dx / distance * step
            self.draw_y += dy / distance * step
        moving = self.walking or distance > 1
        self.anim = self.anim + dt * (1.5 if self.running else 1.0) if moving else 0.0
        self.idle_time += dt
        self.action_time += dt

    def frame(self):
        if self.disguise and self.mask is not None:   # (19f.3)
            return self.mask.frame("idle", "down", 0)
        form = self.form if self.form in self.sheet.forms else None   # (17c)
        if self.action and self.sheet.has(self.action, form):   # (19f.1.5: a form's own poses too)
            frame = self.sheet.frame(self.action, self.facing, self.action_time, form)
            return frame.flipped() if self.flip else frame
        if self.walking:
            name = "run" if self.running and self.sheet.has("run", form) else "walk"
            return self.sheet.frame(name, self.facing, self.anim + 1 / self.sheet.animations["walk"].fps, form)
        return self.sheet.frame("idle", self.facing, self.idle_time, form)


class Overworld:
    def __init__(self, world, audio, report=print, screen_size=(1280, 720), textbox=None,
                 state=None, start=None, sprite="player", name_font=None):
        """Start in the world's start room. Raises WorldError if that can't load.
        Without a textbox, nothing can be talked to (and script pages are skipped).
        `state` is a GameState to continue from (a save); a fresh one if None.
        `start` is where to carry on: anything with room, x, y and facing (a saves.Progress).
        If that spot is gone or inside a wall, the world's start is used instead.
        `sprite` is the player's look: a name (sprites.py: UserData/sprites, Assets/Sprites)
        or the path of a look's .json. `name_font` draws other players' name tags."""
        self.world = world
        self.audio = audio
        self.report = report
        self.textbox = textbox
        self.state = state if state is not None else world.new_state()
        self.runner = None        # the ScriptRunner running now, if any
        self.queue = []           # scripts waiting to run (e.g. a room's on_enter)
        self.after_warp: Any = None    # a script waiting for its warp's transition to finish
        self.trigger_lock = set()
        self.save_wanted = False  # a good moment to save has come (see main.py)
        self.save_spot = None     # (20.5a) where they came into the room, or a script last saved: a serious fight
        #                           that finishes them ends there
        if textbox is not None:
            textbox.close()
        self.view = pygame.Surface((math.ceil(screen_size[0] / ZOOM),
                                    math.ceil(screen_size[1] / ZOOM)))
        self.screen_size = screen_size
        # a look's name, or the path of a particular look's .json (a world's stand-in)
        sheet, problems = load_look(sprite) if isinstance(sprite, str) else load_look_file(sprite)
        for problem in problems:
            print(f"[sprites] {problem}")
            report(problem)
        self.player = Player(sheet)
        self.actors = {}          # id(object) -> Actor, for the room's characters
        self.talking_to = None    # the Actor turned to face the player, if any
        self.talked = None        # (19b) the Actor whose script is running (an enemy you walked into)
        self.hidden = set()       # (19b) not drawn while a battle's transition shows them: "player",
        # id(obj) for the room's characters, ("other", id) for other players
        self.others = {}          # other players in this room (online), by their id
        self.unasked = True       # (20.5b fix 2) online: the server still has to be asked who's in this room
        self.on_battle = None     # on_battle(args, done): starts a script's battle (main.py)
        self.on_shop = None       # (16d) on_shop(args, done): opens a script's shop (main.py)
        self.on_game = self.on_spot = None   # (19f.3) on_game(sign), on_spot(spot): gamesplay.py
        self.on_seat = None       # (19f.3) on_seat(seat) -> True if a game used it (musical chairs)
        self.playing = False      # (19f.3) in the middle of a game: Z is the game's, so no Z over anything
        self.held = False         # (19f.3) you can't walk right now (a game says so)
        self.away = set()         # (19f.3) things (their "ref") a game has taken out of the room
        self.hop = None           # (19f.3) a jump onto a seat: [time, from, to, after]
        self.gone = set()         # (19f.3) characters who aren't here on this server (people.key)
        self.on_travel = None     # (19f.3) on_travel(done): a travel door's list (main.py)
        self.on_join = None       # on_join(other): Z on another player who's in a battle (co-op)
        self.on_door: Any = None  # (20.5c) on_door(room id, go, stay=None): True if it asks before a door is gone through
        self.on_player = None     # on_player(other): Z on another player who isn't (a challenge)
        self.name_font = name_font
        self.jumped = False       # a script moved the player at once (online: not a cheat)
        self.room: Any = None
        self.camera: Any = (0, 0)
        self.transition = None    # (19b) a transitions.Run: changing rooms, or walking into the world
        self.pending: Any = None       # the warp waiting for its transition's swap
        self.warp_lock = set()    # warps the player is standing in and must leave first
        self.side = None          # (19g.1) the world you're in, by the rooms' marks: "light", "dark" or None
        self.arrived = None       # (16c.5) the spawn point the player came into this room by
        self.refresh_wanted = False   # (16c.5) the room's live things changed: refresh once free
        self.carrying = None      # (16c.5) F > Move: (sheet or None, size) shown where it'll go
        self.bursts = []          # (19d fix 1) [effect, x, y, when, "under"/"over"]: one-off effects in the room
        self.ran = False          # (19d fix 1) you were running last step (dust when you start)
        self.others_ran = {}      # the same for other players
        self.movers = []          # (19e) Movers: people walking for a script (or another player's, online)
        self.moved = {}           # (19e) id(obj) -> (obj, home x, home y): characters moved in this room
        self.npc_spots = {}       # (19e) name -> (x, y, facing): where they ended (kept through live changes)
        self.cam = None           # (19e) the cutscene camera (a dict), or None: on you
        self.fade_fx = None       # (19e) [rgb, level from, level to, start, seconds, done]
        self.flash_fx = None      # (19e) (rgb, start, seconds)
        self.shake_fx = None      # (19e) (strength, start, seconds)
        self.last_flash = -10.0
        self.later = []           # (20b) [[seconds left, what to call], ...]
        self.party: Any = None    # (20a) partyplay.PartyPlay while in a party (online)
        self.companions: Any = None   # (20b) companionplay.CompanionPlay
        self.unseen = set()       # (20a) party members a cutscene doesn't show: like `hidden`
        self.on_npc_move = None   # (19e) online: on_npc_move(name, path, seconds, run, curve, facing)
        if start is None or not self.resume(start):
            self.enter(world.info.start_room, world.info.start_spawn)
        self._play(world.transition("join"), from_swap=True)   # (19b: coming in from black, as it starts)

    # --- Rooms ---

    def enter(self, room_id, spawn_name):
        """Put the player in a room at a spawn point. Raises WorldError."""
        room = self.world.room(room_id)
        spawn = room.spawns.get(spawn_name)
        if spawn is None:
            raise WorldError(f"room '{room_id}' has no spawn named '{spawn_name}'")
        self.arrive(room, spawn.x, spawn.y, spawn.facing)
        self.arrived = spawn_name

    def resume(self, start):
        """Carry on from a saved spot. False if it can't be used (the room or the spot
        is gone, e.g. the world was updated); the reason is reported."""
        try:
            room = self.world.room(start.room)
        except WorldError:
            self.report(f"Your saved room '{start.room}' isn't in this world any more, "
                        "so you're back at the start (with everything you had)")
            return False
        left, top, right, bottom = self.player.box(start.x, start.y)
        inside = 0 <= left and 0 <= top and right <= room.width and bottom <= room.height
        if not inside or room.blocked(left, top, right, bottom, lambda obj: room.active(obj, self.state)):
            self.report("Your saved spot is blocked now, so you're back at the start "
                        "(with everything you had)")
            return False
        self.arrive(room, start.x, start.y, start.facing)
        self.arrived = None
        return True

    def leave_line(self):
        """(20a) Out of the party's line: a door or trigger underfoot has to be left first."""
        self.warp_lock = {id(w) for w in self._touching_warps()}
        self.trigger_lock = {id(t) for t in self._touching_triggers()}

    def go_to(self, room_id, x, y, facing):
        """(20a) To a spot in another room, with the world's warp transition: behind the party's leader."""
        self._start_warp(_SpotWarp(room_id, x, y, facing))

    def snapshot(self):
        """(room id, x, y, facing): where the player is, for saving."""
        p = self.player
        return self.room.id, round(p.x, 2), round(p.y, 2), p.facing

    def arrive(self, room, x, y, facing):
        """Put down in a room: another one, or somewhere else in the same one (a door within it, back at the last save).
        In the same one the server isn't asked who's there again, so everyone stays as they are (20.5b fix 2)."""
        same = self.room is not None and self.room.id == room.id
        moved = dict(self.npc_spots) if same and self.on_npc_move is not None else {}   # (online: where others' cutscenes left them)
        self._put_back_moved()   # (19e) characters walked about in the room you're leaving go home
        self.movers = []
        self.cam = None
        self.npc_spots = {}
        self.room = room
        self.player.x, self.player.y = float(x), float(y)
        self.player.facing = facing if facing in FACINGS else "down"
        self.player.walking = False
        self.player.action = None
        self.save_wanted = True
        self.save_spot = self.snapshot()
        area = clean_area(room.properties.get("area"))   # (19f.3) travel doors know you've been here
        if area and not self.state.get(been_flag(area)):
            self.state.set(been_flag(area), True)
        self._dress(room)
        self.actors = {id(obj): Actor(obj, sheet) for obj, sheet in room.npcs}
        self.talking_to = None
        self.place_npcs(moved)
        if same:
            self.jumped = True    # (online: however far it is, it's not a cheat)
        else:
            self.others, self.unasked = {}, True   # the server sends who's in the new room
        if self.party is not None:
            self.party.arrived()   # (20a)
        if self.companions is not None:
            self.companions.arrived(same)   # (20b)
        # Arriving on top of a warp or trigger mustn't set it off: leave it first
        self.warp_lock = {id(w) for w in self._touching_warps()}
        self.trigger_lock = {id(t) for t in self._touching_triggers()}
        if room.on_enter:
            self._queue_script(room.on_enter, "on_enter")
        music = self.world.music_for(room)
        if music == "":
            self.audio.stop_music()
        elif music is not None:
            self.audio.play_music(music)
        self._update_camera()

    def _dress(self, room):
        """(19g.1) Coming into the Light World or the Dark World: your look's outfit for it, if it has one.
        Only on the way from one to the other, so a form you pick by hand stays until then."""
        side = clean_side(room.properties.get("world"))
        if side is None or side == self.side:
            return
        self.side = side
        found, form = self.player.sprite.side_form(side, self.player.form)
        if found:
            self.set_form(form)

    def _start_warp(self, warp, transition=None):
        """Go through a warp: the world's warp transition (or `transition`, a name), with the
        room changing at its swap moment."""
        self.pending = warp
        self.player.walking = False
        self._play(self.world.transition("warp", transition), on_swap=self._do_warp, on_end=self._warp_done)

    def _play(self, transition, on_swap=None, on_end=None, from_swap=False):
        """(19b) Play a transition over the room (straight through, if there's none to play)."""
        if transition is None:
            if on_swap is not None:
                on_swap()
            if on_end is not None:
                on_end()
            return

        def ended():
            self.transition = None
            if on_end is not None:
                on_end()
        self.transition = Run(transition, on_swap=on_swap, on_end=ended, play=self._transition_sound,
                              from_swap=from_swap, size=self.screen_size)

    def _transition_sound(self, name):
        path = self.world.sound(name)
        play = getattr(self.audio, "play_sfx", None)
        if path is not None and play is not None:
            play(path)

    def _do_warp(self):
        warp, self.pending = self.pending, None
        if warp is None:
            return
        try:
            if isinstance(warp, _SpotWarp):   # (20a)
                self.arrive(self.world.room(warp.room), warp.x, warp.y, warp.facing)
                self.arrived = None
            else:
                self.enter(warp.room, warp.spawn)
        except WorldError as err:
            self.report(f"Warp '{warp.name}' failed: {err}")
            print(f"[overworld] Warp '{warp.name}' in '{self.room.id}' failed: {err}")
            self.warp_lock = {id(w) for w in self._touching_warps()}

    def _warp_done(self):
        done, self.after_warp = self.after_warp, None
        if done:
            done()  # a script that warped carries on now

    # --- Talking and scripts ---

    @property
    def busy(self):
        """True while a script, a room change or a waiting script is in progress."""
        return self.runner is not None or self.transition is not None or bool(self.queue)

    def present(self, obj):
        """Is this object here right now? (See the "if" property in worlds.py; 19f.3: a
        character the server's rules hide, or whose player is online, isn't.)"""
        if self.away and obj.properties.get("ref") in self.away:
            return False
        if self.gone and "sprite" in obj.properties and obj.layer != "live" and people.key(obj.name) in self.gone:
            return False
        return self.room.active(obj, self.state)

    def handle_event(self, evt):
        """Keys and clicks while in the world. Returns True if something used it."""
        if self.runner is not None:
            return self.textbox.handle_event(evt) if self.textbox is not None else False
        if self.companions is not None and self.companions.acting is not None:   # (20b: only walking and words)
            return False
        if (evt.type == pygame.KEYDOWN and evt.key in TALK_KEYS
                and self.textbox is not None and not self.busy):
            other = self.facing_player()
            if other is not None and other.battle and self.on_join is not None:
                return self.on_join(other) is not False
            if other is not None and not other.battle and self.on_player is not None:
                return self.on_player(other) is not False   # (14c: a challenge)
            target = self.facing_object()
            if target is not None:
                return self.talk_to(target)
            if self.companions is not None:   # (20b)
                walker = self.companions.facing_one()
                if walker is not None:
                    return self.companions.talk(walker)
        return False

    def run(self, steps):
        """Start a script now (the steps of one, from world.dialogue().get(name))."""
        self.player.walking = False
        self.runner = ScriptRunner(self, steps, on_end=self._script_done)
        self.runner.start()

    def can_use(self, item_id):
        item = self.world.items().get(item_id)
        return self.state.count(item_id) > 0 and (item.type == "consumable" or bool(item.use))

    def use_item(self, item_id, who: Any = None):
        """Use a carried item (see items.py for what each type does). Its script or
        message plays out in the world. who: (20b) the companion (a CompanionState) it's for;
        None: you. Returns True if something happened."""
        item = self.world.items().get(item_id)
        if not self.can_use(item_id):
            return False
        steps = self.world.dialogue().get(item.use) if item.use else None
        if item.use and steps is None:
            self.report(f"Item '{item.name}' uses script '{item.use}', which doesn't exist")
            return False
        if item.type == "consumable":
            self.state.take(item_id)
            state = who if who is not None else self.state
            healed = state.heal(item.heal) if item.heal else 0
            if steps is None:
                name = item.name.replace("[", "[[").replace("{", "{{")
                text = f"* You used the {name}." if who is None else f"* {who.name} used the {name}."
                if item.heal:
                    full = state.stat("hp") >= state.stat("max_hp")
                    whose, one = ("Your", "You") if who is None else (f"{who.name}'s", who.name)
                    text += (f"\n* {whose} HP was maxed out." if full
                             else f"\n* {one} recovered {healed} HP!")
                steps = [Page(text)]
        self.queue.append(steps)
        return True

    def _queue_script(self, name, why):
        steps = self.world.dialogue().get(name)
        if steps is None:
            self.report(f"Room '{self.room.id}' {why} script '{name}' doesn't exist")
        elif self.party is not None and is_party(steps) and self.party.comes_along():
            return   # (20a: the leader's game runs it, for everyone)
        else:
            self.queue.append(steps)

    def _script_done(self):
        self.runner = None
        if self.party is not None:
            self.party.script_ended()   # (20a)
        self.talked = None
        if self.talking_to is not None:
            self.talking_to.facing = self.talking_to.home   # back to what it was doing
            self.talking_to = None

    def facing_object(self) -> Any:
        """The talkable object right in front of the player, or None."""
        left, top, right, bottom = self.player.box()
        reach = {"down": (left, bottom, right, bottom + REACH),
                 "up": (left, top - REACH, right, top),
                 "left": (left - REACH, top, left, bottom),
                 "right": (right, top, right + REACH, bottom)}[self.player.facing]
        px, py = (left + right) / 2, (top + bottom) / 2
        best, best_distance = None, None
        for obj in self.room.talkables:
            if not self.present(obj):
                continue
            ol, ot, orr, ob = _object_box(obj)
            if ol < reach[2] and reach[0] < orr and ot < reach[3] and reach[1] < ob:
                distance = abs((ol + orr) / 2 - px) + abs((ot + ob) / 2 - py)
                if best is None or distance < best_distance:
                    best, best_distance = obj, distance
        return best

    def facing_player(self) -> Any:
        """Another player right in front of you, or None."""
        left, top, right, bottom = self.player.box()
        reach = {"down": (left, bottom, right, bottom + REACH),
                 "up": (left, top - REACH, right, top),
                 "left": (left - REACH, top, left, bottom),
                 "right": (right, top, right + REACH, bottom)}[self.player.facing]
        for other in self.others.values():
            if other.hiding:   # (19f.3: it's just a pot...)
                continue
            w, h = other.sheet.hitbox if other.sheet is not None else (12, 12)
            ol, ot, orr, ob = other.x - w / 2, other.y - h, other.x + w / 2, other.y
            if ol < reach[2] and reach[0] < orr and ot < reach[3] and reach[1] < ob:
                return other
        return None

    def talk_to(self, obj):
        """Run the object's script or text. Returns True if there was something to say."""
        steps = self._steps_for(obj)
        if not steps:
            return False
        if self.party is not None and is_party(steps) \
                and self.party.ask_leader(thing_key(obj), lambda: self._talk_now(obj, steps)):
            return True   # (20a: the leader's game runs it, unless they can't)
        return self._talk_now(obj, steps)

    def _talk_now(self, obj, steps, turn=True):
        """Its script or text, in this game. turn: a character turns to the player."""
        if obj.properties.get("chest") == "closed":   # (19d fix 1) sparkles as it opens
            left, top, right, _bottom = _object_box(obj)
            self.burst("sparkles", (left + right) / 2, top + 4, "over")
        actor: Any = self.actors.get(id(obj))
        if actor is not None and actor.turns and turn:
            actor.facing = OPPOSITE[self.player.facing]   # look at the player
            self.talking_to = actor
        self.talked = actor   # (19b: before run(), which may start a battle straight away)
        self.run(steps)
        return True

    def talk_for_party(self, key):
        """(20a) A party member started a talk for everyone, and asks this game to run it.
        Returns False if it can't (the leader is busy, or it isn't there for them)."""
        if self.busy or self.textbox is None or self.hop is not None:
            return False
        for obj in self.room.talkables:
            if thing_key(obj) == key and self.present(obj):
                steps = self._steps_for(obj)
                return bool(steps) and is_party(steps) and self._talk_now(obj, steps, turn=False)
        for trigger in self.room.triggers:
            if thing_key(trigger.obj) == key and self.present(trigger.obj):
                return self._set_off(trigger)
        return False

    def _steps_for(self, obj):
        """What something says or does when it's talked to. (20a: "party": true makes it the
        whole party's, like a script that starts with that step.)"""
        steps: Any = self._own_steps_for(obj)
        if steps and obj.properties.get("party") is True and not is_party(steps):
            return [Action("party", {})] + list(steps)
        return steps

    def _own_steps_for(self, obj):
        props = obj.properties
        if "dialogue" in props:
            steps = self.world.dialogue().get(props["dialogue"])
            if not steps:
                self.report(f"'{obj.name or obj.id}' should run dialogue "
                            f"{props['dialogue']!r}, which doesn't exist")
            return steps
        text = props.get("text")
        if not isinstance(text, str):
            return None
        face = props.get("face") if isinstance(props.get("face"), str) else None
        voice = props.get("voice", DEFAULT_VOICE)
        return pages_from_text(text, face, voice if isinstance(voice, str) else "")

    # --- What scripts can do (the ScriptRunner's context) ---

    def script(self, name):
        """Another script's steps, for goto / run / a choice's "next"."""
        return self.world.dialogue().get(name)

    def say(self, page, labels, done):
        if self.textbox is None:
            done(None)
            return
        if self.companions is not None:
            page = self.companions.said_by(page)   # (20b)
        face = self.world.face(page.face) if page.face else None
        voice_path = self.world.voice(page.voice) if page.voice else None
        voice = (lambda: self.audio.play_sfx(voice_path)) if voice_path else None
        feet_on_screen = (self.player.y - self.camera[1]) * ZOOM
        text, more = self.state.fill(page.text), {}
        if self.party is not None:   # (20a: the party reads along, and may have a say)
            text, done, more = self.party.page(page, text, labels, done)
        self.textbox.say(text, face=face, voice=voice, choices=labels,
                         on_done=done, top=feet_on_screen > TEXTBOX_TOP_BELOW, **more)

    def do_recruit(self, args):
        """(20b) A script's {"do": "recruit"}: a companion comes along (companionplay.py)."""
        if self.companions is not None:
            self.companions.recruit(args)
        else:
            self.state.crew.recruit(args["who"], args.get("back"))

    def do_dismiss(self, args):
        if self.companions is not None:
            self.companions.dismiss(args)
        else:
            self.state.crew.dismiss(args["who"], args.get("back"))

    def companion_here(self, cid):
        """(20b) Whether a companion can say a page: they're in the room with you."""
        return self.companions is not None and self.companions.here(cid)

    def standing_as(self, *names) -> Any:
        """(20b) (x, y, facing) of the character with one of these names in this room, or None."""
        actor: Any = next((a for a in self.actors.values() if a.obj.name in names and self.present(a.obj)), None)
        return self._spot_of(actor) + (actor.facing,) if actor is not None else None

    def do_party(self, args, done):
        """(20a) A script's {"do": "party"}: from here on it's the whole party's."""
        if self.party is not None:
            self.party.begin(args, done)
        elif args.get("spots") and self.companions is not None:   # (20b: on your own, they're your companions')
            self.after(self.companions.take_spots(args["spots"], args.get("facing")), done)
        else:
            done()

    def after(self, seconds, done):
        """(20b) Call done() so many seconds from now (at once for 0)."""
        if seconds <= 0:
            done()
        else:
            self.later.append([seconds + 0.1, done])

    def party_step(self, name, args):
        """(20a) A script is about to do something: the rest of the party sees it too."""
        if self.party is not None:
            self.party.step(name, args)

    def battle(self, args, done):
        """A script's {"do": "battle"}: the game shows it; done(outcome) when it's over."""
        self.player.walking = False
        foe = self.talked is not None and self.talked.obj.properties.get("enemy") is True
        if "story" in self.room.no_battles and not foe:   # (19f.3; enemies that are off aren't here at all)
            self.report(NO_BATTLES["story"])
            done(None)
            return
        if self.on_battle is None:
            self.report("Battles can't start here")
            done(None)
            return
        self.on_battle(args, done)

    def shop(self, args, done):
        """(16d) A script's {"do": "shop"}: the game shows it; done() once you've left."""
        self.player.walking = False
        if self.on_shop is None:
            self.report("Shops can't open here")
            done()
            return
        self.on_shop(args, done)

    def travel(self, done):
        """(19f.3) A script's {"do": "travel"}: the game lists the areas; done() once you've
        picked and arrived, or closed it."""
        self.player.walking = False
        if self.on_travel is None:
            self.report("Travel doors don't work here")
            done()
            return
        self.on_travel(done)

    def use_game(self, sign):
        """(19f.3) Z on a game's sign: main.py shows it."""
        if self.on_game is not None:
            self.on_game(sign)

    def use_seat(self, seat):
        """(19f.3) Z on a seat: sit there (unless musical chairs decides who may)."""
        if self.on_seat is None or not self.on_seat(seat):
            self.sit_on(seat)

    def use_spot(self, spot):
        if self.on_spot is None or not self.on_spot(spot):
            self.report("A good place to hide... during hide and seek.")

    def thing_spot(self, ref):
        """(19f.3) (x, y, facing) of a seat, a sign or a hiding spot in this room, or None."""
        for obj in self.room.objects + self.room.talkables:
            if obj.properties.get("ref") == ref:
                facing = obj.properties.get("facing")
                return obj.x + obj.width / 2, obj.y + obj.height, facing if facing in FACINGS else "down"
        return None

    def sit_on(self, seat, after=None):
        """(19f.3) Jump onto a seat and sit there until you walk."""
        spot = self.thing_spot(seat)
        if spot is None:
            return False
        p = self.player
        p.walking, p.action, p.facing = False, None, spot[2]
        self.hop = [0.0, (p.x, p.y), (spot[0], spot[1] + SEAT_FRONT), after]
        return True

    def _tick_hop(self, dt):
        self.hop[0] += dt
        k = min(1.0, self.hop[0] / HOP_TIME)
        (x0, y0), (x1, y1) = self.hop[1], self.hop[2]
        p = self.player
        p.x, p.y, p.lift = lerp(x0, x1, k), lerp(y0, y1, k), math.sin(k * math.pi) * HOP_HEIGHT
        self.jumped = True
        if k >= 1:
            after, self.hop, p.lift = self.hop[3], None, 0.0
            self.animate("player", "sit")
            self.warp_lock = {id(w) for w in self._touching_warps()}
            self.trigger_lock = {id(t) for t in self._touching_triggers()}
            if after is not None:
                after()

    def stop_scripts(self):
        """End whatever script is running, without it carrying on (after a Game Over)."""
        if self.runner is not None:
            self.runner.cancel()
        self.runner = None
        self.queue = []
        self.after_warp = None
        if self.textbox is not None:
            self.textbox.close()
        self.talking_to = None
        if self.party is not None:
            self.party.script_ended()   # (20a)
        self.movers = [m for m in self.movers if not m.local]   # (19e)
        self.cam = self.fade_fx = self.flash_fx = self.shake_fx = None

    def warp(self, room_id, spawn, done, transition=None):
        try:
            room = self.world.room(room_id)
            if spawn not in room.spawns:
                raise WorldError(f"room '{room_id}' has no spawn named '{spawn}'")
        except WorldError as err:
            self.report(f"A script's warp failed: {err}")
            done()
            return
        self.after_warp = done
        self._start_warp(_ScriptWarp(room_id, spawn), transition)   # (19e: a script's warp can pick one)

    def sound(self, name):
        path = self.world.sound(name)
        if path is None:
            self.report(f"Sound '{name}' not found")
        else:
            self.audio.play_sfx(path)

    def music(self, name):
        if name == "":
            self.audio.stop_music()
        else:
            self.audio.play_music(self.world.music(name))

    def save(self):
        self.save_wanted = True  # main.py saves as soon as the script is over
        self.save_spot = self.snapshot()

    def turn(self, facing, who=None):
        if who in (None, "player"):
            self.player.facing = facing
            return
        actor = self._actor(who)
        if actor is not None:
            actor.facing = actor.home = facing   # a script's turn sticks

    def animate(self, who, animation):
        """Play an animation on the player or a character here. Returns how many seconds
        it lasts (0 for a looping one, or one the sheet doesn't have)."""
        if who in (None, "player"):
            p = self.player
            if animation == "idle" or not p.sprite.has(animation, p.form):
                p.action = None   # a look without that pose simply stands there
                return 0
            p.action, p.action_time, p.flip = animation, 0.0, False   # (a story's pose is as it's drawn)
            return p.sprite.duration(animation, p.form) or 0
        actor = self._actor(who)
        if actor is None:
            return 0
        if not actor.sheet.has(animation):
            self.report(f"'{who}' has no animation called '{animation}'")
            return 0
        actor.play(animation)
        return actor.sheet.duration(animation) or 0

    def set_form(self, form):
        """(17c) Look like one of your look's forms (None: Normal). False if it hasn't got it."""
        if form is not None and form not in self.player.sprite.forms:
            return False
        self.player.form = form
        if self.player.action and self.player.action not in self.player.sprite.pose_names(form):
            self.player.action = None   # (19f.1.5: a pose the new form hasn't got)
        return True

    def place(self, x, y, facing=None):
        """Move the player to a spot in this room at once (for cutscenes and seats)."""
        p = self.player
        p.x = max(0.0, min(float(self.room.width), float(x)))
        p.y = max(0.0, min(float(self.room.height), float(y)))
        if facing in FACINGS:
            p.facing = facing
        p.walking = False
        self.jumped = True
        self.warp_lock = {id(w) for w in self._touching_warps()}
        self.trigger_lock = {id(t) for t in self._touching_triggers()}
        self._update_camera()

    def _actor(self, name) -> Any:
        for actor in self.actors.values():
            if actor.obj.name == name and self.present(actor.obj):
                return actor
        walker = self.companions.named(name) if self.companions is not None else None   # (20b)
        if walker is not None:
            return walker
        if people.key(name) in self.gone:   # (19f.3: not a mistake in the world)
            return None
        self.report(f"There's no one called '{name}' in this room")
        return None

    # --- Update ---

    def update(self, dt, keys):
        dt = max(0.0, dt)
        if self.refresh_wanted and not self.busy:
            self.refresh_room()
        self._animate(dt)
        if self.transition is not None:
            self.transition.update(dt)
            if self.transition is not None:
                return  # no walking while the screen changes
        if self.runner is not None:
            if self.textbox is not None:
                self.textbox.update(dt)
            self.runner.update(dt)
            self.player.walking = False  # no walking while a script runs
            self.player.anim = 0.0
            return
        if self.queue:
            self.run(self.queue.pop(0))
            return
        if self.cutscene_busy():   # (19e) a script's moves or camera: you wait for them
            self.player.walking = False
            self._update_camera()
            return
        step = min(dt, MAX_STEP)
        if self.companions is not None and self.companions.drive(step, keys):   # (20b: you act as one)
            self.player.walking = False
            self._update_camera()
            return
        if self.party is not None and self.hop is None and not self.held and self.party.walk(dt, keys):
            self._update_camera()   # (20a: behind the leader; doors and triggers are the leader's)
            return
        self._move(step, keys)
        self._check_warps()
        self._check_triggers()
        self._update_camera()

    def _animate(self, dt):
        """Animation clocks run even during scripts, so cutscenes can animate."""
        self.clock = getattr(self, "clock", 0.0) + dt   # (19d: the room's effects)
        self._walk_movers(dt)   # (19e)
        for wait in list(self.later):   # (20b)
            wait[0] -= dt
            if wait[0] <= 0:
                self.later.remove(wait)
                wait[1]()
        self._tick_screen_fx()
        if self.cam is not None:
            self._update_camera()
        p = self.player
        if p.action:
            p.action_time += dt
            length = p.sprite.duration(p.action)
            if length is not None and p.action_time >= length:
                p.action = None
        if not p.walking:
            p.idle_time += dt
        self.animate_others(dt)
        for actor in self.actors.values():
            actor.time += dt
            if actor.action:
                length = actor.sheet.duration(actor.action)
                if length is not None and actor.time >= length:
                    actor.play(actor.base)

    def animate_others(self, dt):
        """Other players (online) move on even while your game is paused."""
        for other in self.others.values():
            other.update(dt)
            running = other.running and other.walking   # (19d fix 1) dust when they start running
            if running and not self.others_ran.get(other.id):
                self.burst("dust", other.draw_x, other.draw_y, "under")
            self.others_ran[other.id] = running
        if self.companions is not None:
            self.companions.update(dt)   # (20b: once everyone has moved)

    # --- (19d fix 1) One-off effects, and the Z over what you can talk to ---

    def burst(self, effect, x, y, layer="over"):
        """An effect once, at (x, y) in the room (a chest's sparkles, dust as someone starts running)."""
        if effects.done(effect, 0) or len(self.bursts) >= 24:
            return
        self.bursts.append([effect, x, y, getattr(self, "clock", 0.0), layer])

    def hint_target(self) -> Any:
        """What the bobbing Z is over: something you can press Z on (a person, a sign, a chest,
        a shopkeeper) that you're close to, unless it hides its Z ("hint": false, for secrets).
        The one in front of you first, else the nearest close one. None while something
        else is going on."""
        if self.playing or self.runner is not None or self.transition is not None or self.textbox is None or self.busy \
                or self.cutscene_busy() or (self.companions is not None and self.companions.acting is not None):
            return None
        facing = self.facing_object()
        if facing is not None and self._hint_shown(facing):
            return facing
        if facing is None and self.companions is not None:   # (20b)
            walker = self.companions.facing_one()
            if walker is not None and walker.by is None and self.companions.script_of(walker):
                return walker.obj
        left, top, right, bottom = self.player.box()
        best = None
        for obj in self.room.talkables:
            if not self.present(obj) or not self._hint_shown(obj):
                continue
            ol, ot, orr, ob = _object_box(obj)
            gap_x, gap_y = max(ol - right, left - orr, 0), max(ot - bottom, top - ob, 0)
            if gap_x <= HINT_REACH and gap_y <= HINT_REACH:
                distance = gap_x + gap_y
                if best is None or distance < best[0]:
                    best = (distance, obj)
        return best[1] if best else None

    def _hint_shown(self, obj):
        return obj.properties.get("hint") is not False and self._steps_for_quietly(obj)

    def _steps_for_quietly(self, obj):
        props = obj.properties
        return ("dialogue" in props and bool(self.world.dialogue().get(props["dialogue"]))) or \
            isinstance(props.get("text"), str)

    def _draw_hint(self, screen):
        obj = self.hint_target()
        if obj is None:
            return
        cam_x, cam_y = self.camera
        top: Any
        left, top, right, bottom = _object_box(obj, point_size=0)
        actor: Any = self.actors.get(id(obj))
        if obj.layer == "companion":   # (20b)
            actor = next(w for w in self.companions.walkers() if w.obj is obj)
        if actor is not None:   # over the top of its picture, not its feet
            top = min(top, bottom - actor.frame().origin[1])
        bob = round(3 * math.sin(getattr(self, "clock", 0.0) * 5)) if ui.ANIMATIONS else 0
        x, y = round(((left + right) / 2 - cam_x) * ZOOM), round((top - cam_y) * ZOOM) - 8 + bob
        box = pygame.Rect(0, 0, 27, 27)
        box.midbottom = (x, y)
        pygame.draw.rect(screen, (0, 0, 0), box, border_radius=4)
        pygame.draw.rect(screen, (255, 255, 255), box, width=2, border_radius=4)
        for row, pattern in enumerate(Z_KEY):
            for col, cell in enumerate(pattern):
                if cell == "X":
                    screen.fill((255, 255, 255), (box.x + 6 + col * 3, box.y + 6 + row * 3, 3, 3))

    def _move(self, dt, keys):
        p = self.player
        if self.hop is not None:   # (19f.3)
            self._tick_hop(dt)
            return
        if self.held:
            p.walking, p.anim = False, 0.0
            return
        dx = any(keys[k] for k in RIGHT_KEYS) - any(keys[k] for k in LEFT_KEYS)
        dy = any(keys[k] for k in DOWN_KEYS) - any(keys[k] for k in UP_KEYS)
        running = any(keys[k] for k in RUN_KEYS)

        p.walking = bool(dx or dy)
        p.running = running
        if running and p.walking and not self.ran:   # (19d fix 1) a puff of dust as you start running
            self.burst("dust", p.x, p.y, "under")
        self.ran = running and p.walking
        if not p.walking:
            p.anim = 0.0
            return
        p.action = None  # walking ends a pose (standing up from a seat)
        if p.anim == 0.0:
            # start on a step frame, so the first press looks responsive
            walk = p.sprite.animations["walk"]
            p.anim = 1 / walk.fps if walk else FRAME_TIME
        p.anim += dt * (1.5 if running and not p.sprite.has("run", p.form) else 1.0)

        # Facing: keep the current one while it's still one of the held directions
        horizontal = "right" if dx > 0 else "left" if dx < 0 else None
        vertical = "down" if dy > 0 else "up" if dy < 0 else None
        if p.facing not in (horizontal, vertical):
            p.facing = vertical or horizontal

        # Like Undertale, each axis moves at full speed, so diagonals are a bit faster
        distance = (RUN_SPEED if running else WALK_SPEED) * dt
        if dx:
            p.x = self._slide(p.x, p.y, dx * distance, 0)
        if dy:
            p.y = self._slide(p.x, p.y, 0, dy * distance)

    def walk_body(self, dt, keys):
        """(20b) One step of whoever .player is now (companionplay.py lends it a companion)."""
        hop, held, self.hop, self.held = self.hop, self.held, None, False
        self._move(dt, keys)
        self.hop, self.held = hop, held

    def _slide(self, x, y, dx, dy):
        """Move along one axis, stopping flush against anything solid. Returns the new x or y."""
        p, room = self.player, self.room
        hw, hh = p.sprite.hitbox[0] / 2, p.sprite.hitbox[1]
        nx, ny = x + dx, y + dy
        # Check the whole stretch travelled, then only what lies ahead: something the
        # player already overlaps (say, a spawn placed inside a wall) never traps them
        old_l, old_t, old_r, old_b = x - hw, y - hh, x + hw, y
        swept = room.blocked(min(old_l, nx - hw), min(old_t, ny - hh),
                             max(old_r, nx + hw), max(old_b, ny), self.present)
        for line, t, r, b in swept:
            if dx > 0 and line >= old_r:
                nx = min(nx, line - hw)
            elif dx < 0 and r <= old_l:
                nx = max(nx, r + hw)
            elif dy > 0 and t >= old_b:
                ny = min(ny, t)
            elif dy < 0 and b <= old_t:
                ny = max(ny, b + hh)
        # The room's edges are walls too
        nx = min(max(nx, hw), room.width - hw)
        ny = min(max(ny, hh), room.height)
        return nx if dx else ny

    def _touching_warps(self):
        return [w for w in self.room.warps
                if self._touching(w.rect) and (w.obj is None or self.present(w.obj))]

    def _touching_triggers(self):
        return [t for t in self.room.triggers if self._touching(t.rect) and self.present(t.obj)]

    def _touching(self, rect):
        left, top, right, bottom = self.player.box()
        return rect.left < right and left < rect.right and rect.top < bottom and top < rect.bottom

    def _trigger_steps(self, trigger):
        steps = self.world.dialogue().get(trigger.script)
        if steps and trigger.obj.properties.get("party") is True and not is_party(steps):   # (20a)
            return [Action("party", {})] + list(steps)
        return steps

    def _set_off(self, trigger):
        """Run a trigger's script. Returns False if it was done before, or there's no such script."""
        key = f"{self.room.id}:{trigger.name}"
        if trigger.once:
            if key in self.state.once:
                return False
            self.state.once.add(key)
        steps = self._trigger_steps(trigger)
        if steps is None:
            self.report(f"Trigger '{trigger.name}' runs script '{trigger.script}', which doesn't exist")
            return False
        if trigger.once and self.party is not None:
            self.party.once = key   # (20a: once for everyone in it)
        self.run(steps)
        return True

    def _check_triggers(self):
        touching = self._touching_triggers()
        self.trigger_lock &= {id(t) for t in touching}
        for trigger in touching:
            if id(trigger) in self.trigger_lock:
                continue
            self.trigger_lock.add(id(trigger))
            key = f"{self.room.id}:{trigger.name}"
            if trigger.once and key in self.state.once:
                continue
            if self.party is not None and is_party(self._trigger_steps(trigger) or ()) \
                    and self.party.ask_leader(thing_key(trigger.obj), lambda t=trigger: self._set_off(t)):
                return   # (20a)
            if self._set_off(trigger):
                return

    def _check_warps(self):
        touching = self._touching_warps()
        self.warp_lock &= {id(w) for w in touching}
        for warp in touching:
            if id(warp) not in self.warp_lock:
                pick = warp.obj.properties.get("transition") if warp.obj is not None else None   # (19e)
                pick = pick if isinstance(pick, str) and pick else None
                if self.on_door is not None and self.on_door(warp.room, lambda w=warp: self._start_warp(w, pick)):   # (20.5c)
                    self.warp_lock.add(id(warp))     # (if they stay: asked again once they've stepped out of the door)
                    self.player.walking = False
                    return
                self._start_warp(warp, pick)
                return

    def _update_camera(self):
        view_w, view_h = self.view.get_size()
        room, p = self.room, self.player
        middle: Any = self._cam_target(("player",))
        target_x, target_y = round(middle[0]), round(middle[1])
        if self.cam is not None:   # (19e) a script's camera: panning, or on a spot or someone
            target_x, target_y = self._cam_point()
        self.camera = (_axis(target_x, view_w, room.width), _axis(target_y, view_h, room.height))

    def _cam_target(self, target):
        """(19e) The middle of what the camera looks at: a spot, someone, or you."""
        p = self.player
        if target[0] == "spot":
            return target[1], target[2]
        if target[0] == "other":   # (20a) another player: the one a shared cutscene is about
            other: Any = self.others.get(target[1])
            return (other.draw_x, other.draw_y - other.sheet.size[1] / 2) if other is not None else \
                (p.x, p.y - p.sprite.size[1] / 2)
        if target[0] == "follow":
            x, y = self._spot_of(target[1])
            return x, y - self._height_of(target[1]) / 2
        acting = self.companions.acting if self.companions is not None else None   # (20b)
        if acting is not None:
            return acting.x, acting.y - acting.sheet.size[1] / 2
        return p.x, p.y - p.sprite.size[1] / 2

    def _cam_point(self):
        cam = self.cam
        tx, ty = self._cam_target(cam["target"])
        k = 1.0 if cam["seconds"] <= 0 else min(1.0, (self.clock - cam["start"]) / cam["seconds"])
        if k >= 1:
            done, cam["done"] = cam["done"], None
            if cam["release"]:
                self.cam = None
            if done is not None:
                done()
            return round(tx), round(ty)
        k = ease(cam["curve"], k)
        fx, fy = cam["from"]
        return round(lerp(fx, tx, k)), round(lerp(fy, ty, k))

    # --- (19e) Cutscenes: what scripts can do (moves, the camera, the screen) ---

    def cutscene_busy(self):
        """Whether a script is moving someone or the camera, so you can't walk."""
        return self.cam is not None or any(m.local for m in self.movers)

    def _who(self, name) -> Any:
        """"player" (or nothing) for you, else the Actor of that name here, else None (said why)."""
        if name in (None, "player"):
            return "player"
        if isinstance(name, Actor):   # (20b: one of the companions)
            return name
        return self._actor(name)

    def _spot_of(self, who: Any):
        """Where someone's feet are: (x, y) in the room."""
        if who == "player":
            return self.player.x, self.player.y
        left, _top, right, bottom = _object_box(who.obj, point_size=0)
        return (left + right) / 2, float(bottom)

    def _height_of(self, who: Any):
        if who == "player":
            return self.player.sprite.size[1]
        return who.sheet.size[1] if who.sheet is not None else 16

    def _put(self, who: Any, x, y, facing=None):
        """Stand someone at (x, y) (their feet), facing a way."""
        if who == "player":
            self.player.x, self.player.y = x, y
            if facing in FACINGS:
                self.player.facing = facing
            return
        obj = who.obj
        if obj.layer == "companion":   # (20b: they don't have a place to go home to)
            obj.x, obj.y = x, y
            if facing in FACINGS:
                who.facing = facing
            return
        if id(obj) not in self.moved:
            fx, fy = self._spot_of(who)
            self.moved[id(obj)] = (obj, fx, fy)
        obj.x, obj.y = x - obj.width / 2, y - obj.height
        for wall_obj, rect in self.room.object_walls:   # a solid one's wall goes with it
            if wall_obj is obj:
                rect.x, rect.y = round(obj.x), round(obj.y)
        if facing in FACINGS:
            who.facing = facing
        self.npc_spots[obj.name] = (round(x, 2), round(y, 2), who.facing)

    def _put_back_moved(self):
        for obj, x, y in list(self.moved.values()):
            obj.x, obj.y = x - obj.width / 2, y - obj.height
            for wall_obj, rect in self.room.object_walls if self.room is not None else ():
                if wall_obj is obj:
                    rect.x, rect.y = round(obj.x), round(obj.y)
        self.moved = {}

    def _named(self, name) -> Any:
        """The character of that name here (one that's there now first), or None, quietly."""
        named = [a for a in self.actors.values() if a.obj.name == name]
        return next((a for a in named if self.present(a.obj)), named[0] if named else None)

    def place_npcs(self, spots):
        """Characters straight to where they are (online: where others' scripts left them).
        spots: {name: (x, y, facing)}."""
        spot: Any
        for name, spot in spots.items():
            actor = self._named(name)
            if actor is not None and isinstance(spot, (list, tuple)) and len(spot) >= 2:
                x, y, *facing = spot
                self._put(actor, float(x), float(y), facing[0] if facing else None)

    def do_move(self, args, done=None):
        """A script walks someone: to a spot, by an amount, or along spots."""
        who = self._who(args.get("who"))
        if who is None:
            if done is not None:
                done()
            return
        start = self._spot_of(who)
        if "to" in args:
            path = [args["to"]]
        elif "by" in args:
            path = [(start[0] + args["by"][0], start[1] + args["by"][1])]
        else:
            path = list(args["path"])
        path = [(max(0.0, min(float(self.room.width), x)), max(0.0, min(float(self.room.height), y)))
                for x, y in path]
        self._start_mover(who, path, args.get("seconds"), args.get("run", False), args.get("curve", "linear"),
                          args.get("facing"), done, local=True)
        if who != "player" and who.obj.layer == "companion":   # (20b)
            self.companions.told_walk(who, path, args)
        elif who != "player" and self.on_npc_move is not None:   # (online: everyone here sees them walk)
            self.on_npc_move(who.obj.name, path, args.get("seconds"), args.get("run", False),
                             args.get("curve", "linear"), args.get("facing"))

    def npc_moved(self, name, path, seconds=None, run=False, curve="linear", facing=None):
        """(Online) another player's script walks a character here."""
        actor = self._named(name)
        if actor is not None and path:
            self._start_mover(actor, path, seconds, run, curve, facing, None, local=False)

    def walk_actor(self, actor, path, data):
        """(20b) Online: another player's script walks a companion here."""
        seconds, curve = data.get("seconds"), data.get("curve")
        self._start_mover(actor, path, seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else None,
                          data.get("run") is True, curve if curve in CURVES else "linear", data.get("facing"), None, local=False)

    def _start_mover(self, who, path, seconds, run, curve, facing, done, local):
        self.movers.append(Mover(who, path, seconds, run, curve, facing, done, local))

    def _walk_movers(self, dt):
        busy = set()
        mover: Any
        for mover in list(self.movers):
            key = "player" if mover.who == "player" else id(mover.who)
            if key in busy:
                continue   # someone already walking finishes first
            busy.add(key)
            if mover.points is None:
                mover.begin(self._spot_of(mover.who))
            x, y, facing = mover.step(dt)
            self._put(mover.who, x, y, facing)
            walking = not mover.finished
            if mover.who == "player":
                p = self.player
                p.walking, p.running = walking, mover.run and walking
                p.anim = p.anim + dt * (1.5 if mover.run else 1.0) if walking else 0.0
                if mover.fast:
                    self.jumped = True   # (online: quicker than walking, so not a cheat)
            else:
                mover.who.walking, mover.who.running = walking, mover.run and walking
            if mover.finished:
                self.movers.remove(mover)
                if mover.end_facing in FACINGS:
                    self._put(mover.who, x, y, mover.end_facing)
                if mover.done is not None:
                    mover.done()

    def do_camera(self, args, done=None):
        """A script's camera: pans to a spot, follows someone, or comes back to you."""
        if args.get("back"):
            target = ("player",)
        elif "other" in args:   # (20a)
            target = ("other", args["other"])
        elif "follow" in args:
            who = self._who(args["follow"])
            if who is None:
                if done is not None:
                    done()
                return
            target = ("follow", who) if who != "player" else ("player",)
        else:
            target = ("spot",) + tuple(args["to"])
        view_w, view_h = self.view.get_size()
        here = (self.camera[0] + view_w / 2, self.camera[1] + view_h / 2)
        seconds = args.get("seconds", 0.6) if ui.ANIMATIONS else 0.0
        self.cam = {"target": target, "from": here, "start": self.clock, "seconds": seconds,
                    "curve": args.get("curve", "in_out"), "done": done,
                    "release": target == ("player",)}
        self._update_camera()

    def do_fade(self, args, done=None):
        """The screen fades to a colour (staying so), or back."""
        level = self.fade_level()
        rgb = self.fade_fx[0] if self.fade_fx is not None else (0, 0, 0)
        if args.get("back"):
            target = 0.0
        else:
            target, rgb = 1.0, color_rgb(args.get("color", "black"))
        self.fade_fx = [rgb, level, target, self.clock, args.get("seconds", 0.5), done]
        self._tick_screen_fx()

    def fade_level(self):
        """How covered the screen is by a script's fade, 0 to 1."""
        fx = self.fade_fx
        if fx is None:
            return 0.0
        k = 1.0 if fx[4] <= 0 else min(1.0, (self.clock - fx[3]) / fx[4])
        return lerp(fx[1], fx[2], k)

    def do_flash(self, args):
        """A flash that fades; never quicker than FLASH_GAP after the last."""
        if self.clock - self.last_flash < FLASH_GAP:
            return
        self.last_flash = self.clock
        self.flash_fx = (color_rgb(args.get("color", "white"), (255, 255, 255)), self.clock, args.get("seconds", 0.3))

    def do_shake(self, args):
        strength, seconds = effects.gentle_shake(args.get("strength", 6), args.get("seconds", 0.4))
        self.shake_fx = (strength, self.clock, seconds)

    def do_effect(self, args):
        """One of the game's effects once: on someone (you, by default) or at a spot."""
        if "at" in args:
            x, y = args["at"]
        else:
            who = self._who(args.get("on"))
            if who is None:
                return
            x, y = self._spot_of(who)
            y -= self._height_of(who) / 2
        self.burst(args["effect"], x, y, "over")

    def do_transition(self, name, done):
        """Play a transition without going anywhere: done() at its swap moment."""
        self._play(self.world.transition("warp", name), on_swap=done)

    def script_over(self):
        """The script has ended: the camera comes back to you, a fade still covering the screen fades back."""
        if self.cam is not None and not self.cam["release"]:
            self.do_camera({"back": True, "seconds": 0.4})
        if self.fade_fx is not None and self.fade_fx[2] > 0:
            self.do_fade({"back": True, "seconds": 0.4})
        if self.companions is not None:
            self.companions.script_over()   # (20b)

    def _tick_screen_fx(self):
        fx = self.fade_fx
        if fx is not None:
            k = 1.0 if fx[4] <= 0 else (self.clock - fx[3]) / fx[4]
            if k >= 1:
                done, fx[5] = fx[5], None
                if fx[2] <= 0:
                    self.fade_fx = None
                if done is not None:
                    done()
        if self.flash_fx is not None and self.clock - self.flash_fx[1] >= self.flash_fx[2]:
            self.flash_fx = None
        if self.shake_fx is not None and self.clock - self.shake_fx[1] >= self.shake_fx[2]:
            self.shake_fx = None

    def _shake_offset(self):
        if self.shake_fx is None:
            return 0, 0
        strength, start, seconds = self.shake_fx
        dx, dy = effects.shake2(self.clock - start, seconds, strength)
        return dx * ZOOM, dy * ZOOM

    def _draw_screen_fx(self, screen):
        """A script's fade and flash over the room (under the text box)."""
        level = self.fade_level()
        if level > 0:
            veil = pygame.Surface(screen.get_size())
            veil.fill(self.fade_fx[0])
            veil.set_alpha(round(255 * level))
            screen.blit(veil, (0, 0))
        if self.flash_fx is not None:
            rgb, start, seconds = self.flash_fx
            left = 1.0 - (self.clock - start) / seconds
            if left > 0:
                veil = pygame.Surface(screen.get_size())
                veil.fill(rgb)
                veil.set_alpha(round(effects.flash_alpha(200) * left))
                screen.blit(veil, (0, 0))

    # --- Live changes (16c.5) ---

    def refresh_room(self):
        """The room's live things changed: load it again where you stand (no fade, no
        "on entering"). Anyone standing inside something solid now is moved out of it.
        Returns what to tell the player, or None."""
        self.refresh_wanted = False
        room_id = self.room.id
        self.world.forget(room_id)
        try:
            room = self.world.room(room_id)
        except WorldError as err:
            self.report(str(err))
            return None
        old_music = self.world.music_for(self.room)
        self._put_back_moved()
        self.movers = [m for m in self.movers if m.who == "player"]
        self.room = room
        self._dress(room)
        self.actors = {id(obj): Actor(obj, sheet) for obj, sheet in room.npcs}
        self.place_npcs(dict(self.npc_spots))   # (19e: moved characters stay where they ended)
        self.talking_to = None
        self.warp_lock = {id(w) for w in self._touching_warps()}
        self.trigger_lock = {id(t) for t in self._touching_triggers()}
        music = self.world.music_for(room)
        if music != old_music:
            if music == "":
                self.audio.stop_music()
            elif music is not None:
                self.audio.play_music(music)
        if self.is_stuck(self.player.x, self.player.y):
            moved = self.unstick()
            message = ("Something was placed where you stood, so you were moved out of the way."
                       if moved else None)
            if message:
                self.report(message)
            return message
        return None

    def is_stuck(self, x, y):
        left, top, right, bottom = self.player.box(x, y)
        room = self.room
        if left < 0 or top < 0 or right > room.width or bottom > room.height:
            return True
        return bool(room.blocked(left, top, right, bottom, self.present))

    def unstick(self):
        """Move the player to the nearest free spot (a few tiles at most), else to the
        spawn point they came in by. Returns True if they moved."""
        p, room = self.player, self.room
        step = max(4, room.tile_w // 2)
        for ring in range(1, 13):
            spots: list = []
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) == ring:
                        spots.append((abs(dx) + abs(dy), p.x + dx * step, p.y + dy * step))
            spots.sort()
            for _d, x, y in spots:
                if not self.is_stuck(x, y):
                    p.x, p.y = float(x), float(y)
                    self.jumped = True
                    self._update_camera()
                    return True
        return self.unstuck()

    def unstuck(self):
        """(/unstuck) Back to the spawn point you came into this room by (else its first).
        Never the nearest free spot, so it can't take you past a wall or a locked door."""
        spawns = self.room.spawns
        spawn: Any = spawns.get(self.arrived) if self.arrived else None
        spawn = spawn or (next(iter(spawns.values())) if spawns else None)
        if spawn is None:
            return False
        p = self.player
        p.x, p.y = float(spawn.x), float(spawn.y)
        p.facing = spawn.facing if spawn.facing in FACINGS else p.facing
        p.walking = False
        self.jumped = True
        self.warp_lock = {id(w) for w in self._touching_warps()}
        self.trigger_lock = {id(t) for t in self._touching_triggers()}
        self._update_camera()
        return True

    def ahead(self, size=(16, 16)):
        """(x, y): the feet of something of that size put down right in front of the player
        (/place, F > Move)."""
        p = self.player
        left, top, right, bottom = p.box()
        w, h = size
        if p.facing == "up":
            return p.x, top - 2
        if p.facing == "down":
            return p.x, bottom + h + 2
        if p.facing == "left":
            return left - w / 2 - 2, p.y
        return right + w / 2 + 2, p.y

    def facing_thing(self):
        """Whatever is right in front of the player (any object of the room that's here,
        live things first), for F; or None."""
        left, top, right, bottom = self.player.box()
        reach = {"down": (left, bottom, right, bottom + REACH),
                 "up": (left, top - REACH, right, top),
                 "left": (left - REACH, top, left, bottom),
                 "right": (right, top, right + REACH, bottom)}[self.player.facing]
        px, py = (left + right) / 2, (top + bottom) / 2
        best = None
        for obj in self.room.objects + [w.obj for w in self.room.warps if w.obj is not None] \
                + [t.obj for t in self.room.triggers] + self.room.wall_objects:
            if obj is None or not self.present(obj) or obj.cls == "spawn":
                continue
            ol, ot, orr, ob = _object_box(obj)
            if ol < reach[2] and reach[0] < orr and ot < reach[3] and reach[1] < ob:
                rank = (0 if obj.layer == "live" else 1, abs((ol + orr) / 2 - px) + abs((ot + ob) / 2 - py))
                if best is None or rank < best[0]:
                    best = (rank, obj)
        return best[1] if best else None

    # --- Drawing ---

    def draw_room(self, view):
        """The room and everyone in it onto `view`, in the room's own pixels, from the camera's corner on. Returns the
        name tags to put over it: [(name, x, top)], in the room. (20.5a fix 1: apart from draw(), for titlerooms.py.)"""
        room, p = self.room, self.player
        cam_x, cam_y = self.camera
        view.fill((0, 0, 0))
        view.fill(room.background, (-cam_x, -cam_y, room.width, room.height))

        room.draw(view, cam_x, cam_y, above=False)
        self._draw_effects(view, "under")   # (19d)
        # Characters stand on their feet: whoever is lower on screen is drawn in front
        hidden = self.hidden | self.unseen if self.unseen else self.hidden   # (20a)
        standing = [] if "player" in hidden or p.in_spot else [(round(p.y), round(p.y - p.lift), round(p.x), p.frame())]
        for obj, _sheet in room.npcs:
            if not self.present(obj) or id(obj) in hidden:
                continue
            left, top, right, bottom = _object_box(obj, point_size=0)
            actor: Any = self.actors.get(id(obj))
            if actor is not None:
                layer = obj.properties.get("layer")   # (16c: a decoration under or over everyone)
                order = -10 ** 9 if layer == "under" else 10 ** 9 if layer == "over" else round(bottom)
                standing.append((order, round(bottom), round((left + right) / 2), actor.frame()))
        tags = []
        crew = self.companions.walkers() if self.companions is not None else ()   # (20b)
        acting = self.companions.acting if self.companions is not None else None
        for walker in crew:
            if ("companion",) + walker.key not in hidden:
                frame = walker.frame()
                standing.append((round(walker.y) - 0.5, round(walker.y), round(walker.x), frame))
                if walker.by is not None and walker is not acting:
                    tags.append((walker.who.name, round(walker.x), round(walker.y) - frame.origin[1]))
        for other in self.others.values():
            if ("other", other.id) in hidden:
                continue
            frame = other.frame()
            standing.append((round(other.draw_y), round(other.draw_y), round(other.draw_x), frame))
            note = (" (in battle)" if other.battle else " (editing)" if other.editing else
                    " (trading)" if other.trading else " (shopping)" if other.shopping else
                    " (shop)" if other.shop else " (playing)" if other.playing else "")
            if other.hiding:   # (19f.3: no name over a hider)
                continue
            tags.append((other.name + note,
                         round(other.draw_x),
                         round(other.draw_y) - frame.origin[1]))
        for _order, feet_y, feet_x, frame in sorted(standing, key=lambda s: s[0]):
            ox, oy = frame.origin
            view.blit(frame.image, (feet_x - ox - cam_x, feet_y - oy - cam_y))
        self._draw_effects(view, "over")
        if self.carrying is not None:   # (16c.5: F > Move: where it'll go)
            sheet, size, rect = self.carrying
            x, y = self.ahead(size)
            if rect or sheet is None:
                box = pygame.Rect(round(x - size[0] / 2 - cam_x), round(y - size[1] - cam_y), *size)
                pygame.draw.rect(view, (255, 255, 0), box, width=1)
            else:
                frame = sheet.frame("idle", self.player.facing, 0)
                ghost = frame.image.copy()
                ghost.set_alpha(150)
                view.blit(ghost, (round(x - frame.origin[0] - cam_x), round(y - frame.origin[1] - cam_y)))
        room.draw(view, cam_x, cam_y, above=True)
        return tags

    def draw(self, screen):
        view = self.view
        tags = self.draw_room(view)
        cam_x, cam_y = self.camera
        vw, vh = view.get_size()
        dx, dy = self._shake_offset()   # (19e)
        if dx or dy:
            screen.fill((0, 0, 0))
        screen.blit(pygame.transform.scale(view, (vw * ZOOM, vh * ZOOM)), (dx, dy))
        if self.name_font is not None:
            for name, x, top in tags:   # name tags, drawn at full resolution
                self._draw_tag(screen, name, (x - cam_x) * ZOOM, (top - cam_y) * ZOOM - 4)
        self._draw_hint(screen)   # (19d fix 1)
        self._draw_screen_fx(screen)   # (19e: under the text box, so words can show over a fade)
        if self.runner is not None and self.textbox is not None:
            self.textbox.draw(screen)

        if self.transition is not None:
            self.transition.draw(screen)

    def _draw_effects(self, view, layer):
        """(19d) The room's effects (placelib's "effect" things, or Tiled's), going on forever.
        (19d fix 1) And the one-off ones: a chest's sparkles, dust as someone starts running."""
        cam_x, cam_y = self.camera
        now = getattr(self, "clock", 0.0)
        for obj, effect, where in getattr(self.room, "effects", ()):
            if where != layer or not self.present(obj):
                continue
            effects.draw(view, effect, obj.x - cam_x, obj.y - cam_y, now, loop=True, scale=1, seed=obj.id)
        self.bursts = [b for b in self.bursts if not effects.done(b[0], now - b[3])]
        for effect, x, y, when, where in self.bursts:
            if where == layer:
                effects.draw(view, effect, x - cam_x, y - cam_y, now - when, scale=1, seed=round(when * 1000))

    # --- (19b) Where things are on screen, for a battle's transition ---

    def on_screen(self, x, y):
        cam_x, cam_y = self.camera
        return (x - cam_x) * ZOOM, (y - cam_y) * ZOOM

    def player_spot(self):
        """Your feet on screen."""
        return self.on_screen(self.player.x, round(self.player.y))

    def player_middle(self):
        """The middle of you on screen (where your SOUL is)."""
        x, y = self.player_spot()
        return x, y - self.player.frame().origin[1] * ZOOM / 2

    def companion_spot(self, key):
        """(20b) Where a companion's feet are on screen: key is (their player's id, companion's id); or None."""
        walker: Any = self.companions.present.get(key) if self.companions is not None else None
        return self.actor_spot(walker) if walker is not None else None

    def actor_spot(self, actor):
        """A character of the room's feet on screen."""
        left, top, right, bottom = _object_box(actor.obj, point_size=0)
        return self.on_screen((left + right) / 2, bottom)

    def other_spot(self, player_id):
        """Another player's feet on screen, or None if they aren't in this room."""
        other: Any = self.others.get(player_id)
        return self.on_screen(round(other.draw_x), round(other.draw_y)) if other is not None else None

    def heads(self, you=None):
        """Where each player's head is on screen, for chat bubbles: {id: (x, y)}, with
        your own under `you`. Other players' are above their name tags."""
        cam_x, cam_y = self.camera
        p = self.player
        heads = {you: ((p.x - cam_x) * ZOOM, (round(p.y) - p.frame().origin[1] - cam_y) * ZOOM - 4)}
        tag = self.name_font.get_height() + 10 if self.name_font is not None else 0
        for other in self.others.values():
            if other.hiding:
                continue
            top = round(other.draw_y) - other.frame().origin[1]
            heads[other.id] = ((round(other.draw_x) - cam_x) * ZOOM, (top - cam_y) * ZOOM - 4 - tag)
        if self.companions is not None:   # (20b: someone speaks as one)
            for key, (x, y) in self.companions.heads().items():
                walker = self.companions.present[key]
                heads[("companion",) + key] = (x, y - (tag if walker.by is not None and walker is not self.companions.acting else 0))
        return heads

    def name_tags(self):
        """Where other players' name tags are on screen (Rects), for bubbles to keep clear of."""
        if self.name_font is None:
            return []
        cam_x, cam_y = self.camera
        tags = []
        for other in self.others.values():
            if other.hiding:
                continue
            width, height = self.name_font.size(other.name)
            tag = pygame.Rect(0, 0, width + 4, height + 4)
            tag.midbottom = ((round(other.draw_x) - cam_x) * ZOOM,
                             (round(other.draw_y) - other.frame().origin[1] - cam_y) * ZOOM - 2)
            tags.append(tag)
        return tags

    def _draw_tag(self, screen, name, centre_x, bottom):
        text = self.name_font.render(name, True, (255, 255, 255))
        shadow = self.name_font.render(name, True, (0, 0, 0))
        rect = text.get_rect(midbottom=(centre_x, bottom))
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            screen.blit(shadow, rect.move(dx, dy))
        screen.blit(text, rect)

    # --- Other players (online) ---

    def set_others(self, entries):
        """Everyone else in this room: [(server data, sprites.Sheet), ...]."""
        self.others = {data.get("id"): RemotePlayer(data, sheet) for data, sheet in entries}
        for other in self.others.values():
            self.dress(other)
        if self.companions is not None:   # (20b)
            for data, _sheet in entries:
                if data.get("acting"):
                    self.companions.others_acting(data.get("id"), data["acting"])

    def add_other(self, data, sheet):
        self.others[data.get("id")] = other = RemotePlayer(data, sheet)
        self.dress(other)
        if self.companions is not None and data.get("acting"):   # (20b)
            self.companions.others_acting(other.id, data["acting"])

    def dress(self, other):
        """(19f.3) Someone hiding as an object: its look, from the world or the game."""
        other.mask = self.world.sheet(other.disguise)[0] if other.disguise else None

    def remove_other(self, player_id):
        self.others.pop(player_id, None)

    def move_other(self, data):
        other: Any = self.others.get(data.get("id"))
        if other is not None:
            other.apply(data)


class Mover:
    """(19e) Someone walking along spots for a script: "player" or an Actor. Its path starts
    where they stand when it begins (after anyone walking them already has finished)."""
    lengths: list
    total: float
    seconds: float

    def __init__(self, who, path, seconds, run, curve, facing, done, local):
        self.who, self.path = who, [tuple(spot) for spot in path]
        self.seconds_wanted, self.run, self.curve = seconds, bool(run), curve or "linear"
        self.end_facing, self.done, self.local = facing, done, local
        self.points = None
        self.time = 0.0
        self.finished = False
        self.fast = False

    def begin(self, start):
        self.points = [tuple(start)] + self.path
        self.lengths = [math.dist(a, b) for a, b in zip(self.points, self.points[1:])]
        self.total = sum(self.lengths)
        speed = RUN_SPEED if self.run else WALK_SPEED
        self.seconds = self.seconds_wanted if self.seconds_wanted is not None else self.total / speed
        self.fast = self.seconds > 0 and self.total / self.seconds > RUN_SPEED * 1.1

    def step(self, dt):
        """Further along: (x, y, facing) now."""
        self.time += dt
        k = 1.0 if self.seconds <= 0 or self.total <= 0 else min(1.0, self.time / self.seconds)
        self.finished = k >= 1
        along = self.total * (k if self.finished else ease(self.curve, k))
        for (ax, ay), (bx, by), length in zip(self.points, self.points[1:], self.lengths):
            if along <= length or (bx, by) == self.points[-1]:
                t = 0.0 if length <= 0 else max(0.0, min(1.0, along / length))
                dx, dy = bx - ax, by - ay
                facing = None if not (dx or dy) else \
                    ("right" if dx > 0 else "left") if abs(dx) >= abs(dy) else ("down" if dy > 0 else "up")
                return ax + dx * t, ay + dy * t, facing
            along -= length
        x, y = self.points[-1]
        return x, y, None


class _ScriptWarp:
    """A warp started by a script's {"do": "warp"} rather than a warp object."""

    def __init__(self, room, spawn):
        self.name, self.room, self.spawn = "script", room, spawn


class _SpotWarp:
    """(20a) To a spot in a room rather than one of its spawns."""

    def __init__(self, room, x, y, facing):
        self.name, self.room, self.x, self.y, self.facing = "party", room, x, y, facing


def thing_key(obj):
    """(20a) What a party's games call something in a room (the same in all of them)."""
    return f"{obj.properties.get('ref', '')}|{obj.id}|{obj.name}"[:100]


def _object_box(obj, point_size=16):
    """An object's area (left, top, right, bottom); a point becomes a small square."""
    if obj.width <= 0 or obj.height <= 0:
        half = point_size / 2
        return obj.x - half, obj.y - half, obj.x + half, obj.y + half
    return obj.x, obj.y, obj.x + obj.width, obj.y + obj.height


def _axis(target, view, room):
    """Camera position on one axis: follow the target, stop at the room's edges,
    and centre rooms smaller than the view."""
    if room <= view:
        return -((view - room) // 2)
    return min(max(target - view // 2, 0), room - view)
