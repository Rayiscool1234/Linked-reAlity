"""(19c) What the transition maker's preview plays between: one of a world's rooms or one of
its battles, drawn the way the game draws them, with your character.

    previewer = Previewer(font, small, panel)
    previewer.look, previewer.name, previewer.soul = ...    # your last character (main.py)
    previewer.scenes(world)        [(key, label)]: "room:<id>" for each room, "battle:<id>" for each battle
    old, new, stage, note = previewer.render(world, from_key, to_key, special)

old and new are the two screens (1280 x 720). stage is the transitions.Stage the party,
enemies and SOUL layers move (when one side is a room and the other a battle, and the
transition shows them: then you aren't drawn standing in the room, as in the game), or
None. note says what couldn't be drawn, or "". Drawn screens are kept until the world or
the character changes (forget()).
"""
from typing import Any

import pygame

from abilities import MONSTER_SOUL
from battle import BattleError, Fight, Member
from battlescreen import BattleScreen
from overworld import ZOOM, Overworld
from transitions import make_stage
from worlds import WorldError

SIZE = (1280, 720)


class _Silent:
    """An audio stand-in: a preview is seen, not heard (the maker plays its sounds itself)."""

    def play_music(self, *a, **k): pass
    def stop_music(self, *a, **k): pass
    def play_sfx(self, *a, **k): pass


class Previewer:
    def __init__(self, font, small, panel, size=SIZE):
        self.font, self.small, self.panel, self.size = font, small, panel, size
        self.look = None        # a look's name or the path of its .json (None: the game's player)
        self.name = "You"
        self.soul = "red"
        self.kind = "human"     # (19f.1)
        self.stats = None       # (hp, at, df, lv) of your character, or None: the world's start
        self._cache = {}

    def forget(self):
        self._cache = {}

    @staticmethod
    def scenes(world):
        out = [(f"room:{room_id}", f"Room: {room_id}") for room_id in world.room_ids()]
        battles = world.battles().battles
        out += [(f"battle:{battle_id}", f"Battle: {battle.name}")
                for battle_id, battle in sorted(battles.items(), key=lambda kv: kv[1].name.lower())]
        return out

    def default_pair(self, world, special):
        """(from, to) to start with: the start room, then (for a battle's transition) the
        first battle, else another room."""
        keys = [k for k, _l in self.scenes(world)]
        start = f"room:{world.info.start_room}"
        first = start if start in keys else (keys[0] if keys else None)
        battles = [k for k in keys if k.startswith("battle:")]
        rooms = [k for k in keys if k.startswith("room:") and k != first]
        to = (battles[0] if battles else None) if special else (rooms[0] if rooms else None)
        return first, to or (battles or rooms or [first])[0]

    def render(self, world, from_key, to_key, special):
        key = (str(world.root), from_key, to_key, bool(special))
        if key not in self._cache:
            self._cache[key] = self._render(world, from_key, to_key, special)
        return self._cache[key]

    def _render(self, world, from_key, to_key, special):
        notes = []
        kinds: Any = [k.split(":", 1)[0] if isinstance(k, str) else None for k in (from_key, to_key)]
        room_key = next((k for k in (from_key, to_key) if isinstance(k, str) and k.startswith("room:")), None)
        battle_key = next((k for k in (from_key, to_key) if isinstance(k, str) and k.startswith("battle:")), None)
        mixed = sorted(kinds) == ["battle", "room"]
        hide = special and mixed
        room = None
        if room_key is not None:
            room = self._room(world, room_key.split(":", 1)[1], notes)
        screens, view = {}, None
        for k in (from_key, to_key):
            if k in screens:
                continue
            if isinstance(k, str) and k.startswith("room:"):
                screens[k] = self._draw_room(world, k.split(":", 1)[1], notes, hide)
            elif isinstance(k, str) and k.startswith("battle:"):
                screens[k], v = self._battle(world, k.split(":", 1)[1], room, notes)
                view = v if k == battle_key else view
            else:
                screens[k] = self._blank("Nothing picked")
        stage = None
        if special and mixed and view is not None and room is not None:
            try:
                stage = make_stage(view, room, None, ZOOM, self.size)[0]
            except (AttributeError, IndexError, ValueError) as err:
                notes.append(f"The party couldn't be placed ({err}).")
        elif special and not mixed:
            notes.append("The party, enemies and SOUL show between a room and a battle.")
        return screens[from_key], screens[to_key], stage, " ".join(notes)

    # --- Rooms ---

    def _room(self, world, room_id, notes):
        """An Overworld standing in the room (at its start spawn, else its first, else its middle)."""
        try:
            overworld = Overworld(world, _Silent(), report=lambda msg: None, screen_size=self.size, textbox=None,
                                  state=world.new_state(), start=None, sprite=self.look or "player", name_font=None)
            room = world.room(room_id)
            spawn = world.info.start_spawn if world.info.start_spawn in room.spawns else \
                (sorted(room.spawns)[0] if room.spawns else None)
            if spawn is not None:
                overworld.enter(room_id, spawn)
            else:
                overworld.arrive(room, room.width / 2, room.height / 2, "down")
        except (WorldError, pygame.error, OSError, ValueError) as err:
            notes.append(f"Room {room_id} couldn't be drawn ({err}).")
            return None
        overworld.transition = None   # (no fading in: it's a picture)
        overworld.queue = []          # (and no scripts)
        return overworld

    def _draw_room(self, world, room_id, notes, hide):
        overworld = self._room(world, room_id, notes)
        if overworld is None:
            return self._blank(f"Room {room_id} couldn't be drawn")
        overworld.hidden = {"player"} if hide else set()
        surface = pygame.Surface(self.size)
        overworld.draw(surface)
        return surface

    # --- Battles ---

    def _battle(self, world, battle_id, room, notes):
        """(the battle's first screen, its BattleScreen) with you and its allies."""
        try:
            book = world.battles()
            fight_def = book.battles[battle_id]
            enemies = [book.enemy(e) for e in fight_def.enemies]
            state = world.new_state()
            hp, at, df, lv = self.stats or (state.stats["max_hp"], state.stat("at"), state.stat("df"), state.stat("lv"))
            sheet = room.player.sprite if room is not None else None
            you = Member(self.name, hp, hp, at, df, sheet=sheet, player=True, lv=lv, kind=self.kind)
            party = [you]
            for ally in fight_def.party:
                ally_sheet = world.sheet(ally.sprite)[0] if ally.sprite else None
                party.append(Member(ally.name, ally.hp, ally.hp, ally.at, ally.df, ally.spells, ally_sheet,
                                    rogue=ally.rogue, sprite=ally.sprite))
            fight = Fight(fight_def, enemies, party, flee=fight_def.flee, seed=1, items=world.items(), state=state)
            view = BattleScreen(self.font, self.small, self.panel, audio=None, screen_size=self.size)
            view.soul_fill = MONSTER_SOUL if self.kind == "monster" else self.soul   # (19f.1)
            view.start(fight, world, background=self._background(world, fight_def))
        except (KeyError, BattleError, WorldError, pygame.error, OSError, ValueError) as err:
            notes.append(f"Battle {battle_id} couldn't be drawn ({err}).")
            return self._blank(f"Battle {battle_id} couldn't be drawn"), None
        surface = pygame.Surface(self.size)
        view.draw(surface)
        return surface, view

    def _background(self, world, fight_def):
        if not fight_def.background:
            return None
        try:
            image = pygame.image.load(str(world.root / "backgrounds" / f"{fight_def.background}.png"))
            return pygame.transform.scale(image, (self.size[0], 380))
        except (pygame.error, OSError):
            return None

    def _blank(self, words):
        surface = pygame.Surface(self.size)
        surface.fill((20, 16, 30))
        label = self.small.render(words, True, (160, 160, 160))
        surface.blit(label, label.get_rect(center=(self.size[0] // 2, self.size[1] // 2)))
        return surface
