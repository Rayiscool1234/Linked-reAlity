"""(19g.1) Making your first vessel, step by step: in the dark, one choice at a time, with a voice
that asks. It can be skipped at any time, for the one screen (vesselmaker.py).

    steps = VesselSteps(font, small)
    steps.open(on_done=lambda vessel, name: ..., on_skip=lambda vessel, name: ..., on_back=...)
    each frame: steps.update(dt, keys); steps.draw(surface)
    events:     steps.handle_event(evt)

What isn't picked yet is only a shape. Now and then (FAKE_CHANCE) the voice says at the end that
it's no good and lets it go: it always comes back, and you always keep it.
"""
import math
import random
from typing import Any

import pygame

import effects
import vessels
import vesselset
from characters import MAX_NAME
from ui import GREY, HEART, WHITE, YELLOW, TextField, draw_heart, play_sound, wrap_text

# What the voice says. {name} is the name it was given.
INTRO = ("Hush.",
         "Something is here that was not here before.",
         "It has no face yet. It is waiting for you to give it one.")
ASKS = {"race": "What looks back at you out of the dark?",
        "tone": "Colour finds it. Which one?",
        "hair": "Something grows. Do you let it?",
        "hair_colour": "And the shade of it?",
        "top": "It is cold here. What will it wear?",
        "top_colour": "In which colour?",
        "bottom": "It has legs now. It seems pleased. Cover them.",
        "bottom_colour": "In which colour?",
        "tail": "Is anything following it?",
        "extra": "One small thing for the way. Or nothing.",
        "name": "It will only come if it is called. What do you call it?"}
NO_NAME = "It is listening. Say something."
ENDING = ("{name}.",
          "Yes. It heard you.",
          "Take it with you, then. The light is that way.")
NO_GOOD = ("{name}.",
           "...No. This one is no good.",
           "Let it go. It belongs to the dark.")
COMES_BACK = ("...",
              "...It came back.",
              "It seems it would rather have you. Keep it, then.")
FAKE_CHANCE = 1 / 6

STEPS = ("race", "tone", "hair", "hair_colour", "top", "top_colour", "bottom", "bottom_colour", "tail", "extra", "name")
SPEED = 22                       # letters a second
ZOOM = 7
FEET = (640, 536)
ASK_Y = 84
PICK_Y = 590
SKIP = pygame.Rect(1150, 672, 116, 34)
BACK = pygame.Rect(14, 672, 116, 34)
GONE = 2.6                       # seconds it takes to go, and to come back
VOICE = "vessel_voice"
YES = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
NO = (pygame.K_x, pygame.K_ESCAPE)


class VesselSteps:
    on_done: Any
    on_skip: Any
    on_back: Any
    rng: Any
    parts: Any
    vessel: dict
    time: float
    picked: dict
    at: int
    index: Any
    flash: float
    fake: bool
    here: float
    to: float
    then: Any
    typed: float
    heard: int

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.visible = False
        self.letters = {}
        self.field = TextField(font, 420, MAX_NAME, on_enter=self._named)

    def open(self, on_done, on_skip, on_back, rng=random):
        self.on_done, self.on_skip, self.on_back, self.rng = on_done, on_skip, on_back, rng
        self.parts = vesselset.starter()
        self.vessel = vessels.new(self.parts)
        self.vessel["outfits"][0].update(hair=None, tail=None)
        self.time = 0.0
        self.picked = {}                 # step -> which choice it was
        self.at = -1                     # the step it's on (-1: the voice is only talking)
        self.index = 0
        self.flash = 9.0                 # since the last choice
        self.fake = rng.random() < FAKE_CHANCE
        self.here = 0.0                  # how much of the vessel is there (0 to 1)
        self.to = 1.0
        self.then = None
        self.field.set_text("")
        self.visible = True
        self._say(INTRO, lambda: self._go(0))

    def close(self):
        self.visible = False
        self.field.blur()

    # --- The voice ---

    def _say(self, lines, then=None):
        """Lines one after another (Z or a click for the next), then then()."""
        name = " ".join(self.field.text.split())
        self.lines, self.line, self.then = [line.format(name=name) for line in lines], 0, then
        self.typed, self.heard = 0.0, 0

    @property
    def text(self):
        return self.lines[self.line]

    @property
    def said(self):
        return self.typed >= len(self.text)

    @property
    def step(self):
        """The question being asked, or None while it's only talking."""
        return STEPS[self.at] if self.then is None and self.at >= 0 else None

    def _next(self):
        """Z while it talks: the whole line, then the next one."""
        if not self.said:
            self.typed = len(self.text)
        elif self.line + 1 < len(self.lines):
            self.line += 1
            self.typed, self.heard = 0.0, 0
        elif self.then is not None and self.here == self.to:
            then, self.then = self.then, None
            then()

    # --- The steps ---

    def _go(self, at):
        self.at = at
        step = STEPS[at]
        self.choices = self._choices(step)
        if step != "name" and not self.choices:     # (no hair: no colour for it)
            self._go(at + (1 if at >= self.last else -1))
            return
        self.last = at
        self.index = min(self.picked.get(step, self._start(step)), max(0, len(self.choices) - 1))
        self._say((ASKS[step],))
        self._try()
        if step == "name":
            self.field.focus()
        else:
            self.field.blur()

    last = 0

    def _start(self, step):
        """Where the heart begins: on the colour it has already, or on the race's own tail."""
        outfit = self.vessel["outfits"][0]
        if step.endswith("_colour"):
            have = outfit["colors"][step[:-7]]
            return next((i for i, c in enumerate(self.choices) if c[0] == have), 0)
        if step == "tail":
            own = self.parts.race(self.vessel["race"]).get("tail")
            return next(i for i, c in enumerate(self.choices) if c[0] == own)
        return 0

    def _choices(self, step):
        """[(value, words or None, colour or None)]."""
        parts, outfit = self.parts, self.vessel["outfits"][0]
        if step == "race":
            return [(r["id"], r["name"], None) for r in parts.races]
        if step == "tone":
            return [(t, None, t["skin"]) for t in vessels.tones(parts, self.vessel["race"])]
        if step in ("hair", "tail"):
            named = [(p.id, p.name, None) for p in parts.of(step)]
            return named + [(None, "None", None)]
        if step in ("top", "bottom"):
            return [(p.id, p.name, None) for p in parts.of(step)]
        if step == "extra":
            return [(None, "Nothing", None)] + [(p.id, p.name, None) for p in parts.of("extra")]
        if step == "hair_colour":
            return [(c, None, c) for c in vessels.HAIR_PALETTE] if outfit["hair"] else []
        if step in ("top_colour", "bottom_colour"):
            return [(c, None, c) for c in vessels.PALETTE]
        return []

    def _try(self):
        """The vessel as it is with the choice the heart is on."""
        step = STEPS[self.at]
        if step == "name":
            return
        value, outfit = self.choices[self.index][0], self.vessel["outfits"][0]
        if step == "race":
            vessels.set_race(self.vessel, value, self.parts)
            outfit["tail"] = None if "tail" not in self.picked else outfit["tail"]
        elif step == "tone":
            outfit["colors"].update(value)
        elif step == "extra":
            outfit["extras"] = [value] if value else []
        elif step.endswith("_colour"):
            vessels.set_colour(outfit, step[:-7], value)
        else:
            outfit[step] = value

    def _move(self, step):
        if not self.said:
            self.typed = len(self.text)
        self.index = (self.index + step) % len(self.choices)
        play_sound("hover")
        self._try()

    def _pick(self):
        step = self.step
        if step is None:
            self._next()
            return
        if step == "name":
            self._named()
            return
        if not self.said:
            self.typed = len(self.text)
            return
        self.picked[step] = self.index
        play_sound("vessel_set")
        self.flash = 0.0
        self._go(self.at + 1)

    def _back(self):
        if self.step is None or self.at <= 0:
            if self.at <= 0:                     # (from the start: out of here)
                self.close()
                self.on_back()
            return
        play_sound("click")
        self._undo_step()
        self._go(self.at - 1)

    def _undo_step(self):
        """What's only being tried goes off again."""
        outfit, step = self.vessel["outfits"][0], STEPS[self.at]
        if step in self.picked:
            return
        if step in ("hair", "tail"):
            outfit[step] = None
        elif step == "extra":
            outfit["extras"] = []

    def skip(self):
        name = " ".join(self.field.text.split())
        if self.at < STEPS.index("tail"):
            self.vessel["outfits"][0]["tail"] = self.parts.race(self.vessel["race"]).get("tail")
        self.close()
        self.on_skip(vessels.clean(self.vessel, self.parts), name)

    @property
    def over(self):
        """It has its name: only the voice's last words are left."""
        return self.at == len(STEPS) - 1 and self.then is not None

    def _named(self):
        if self.step != "name":
            return
        if not self.field.text.strip():
            self._say((NO_NAME,))
            return
        self.field.blur()
        self.flash = 0.0
        play_sound("vessel_set")
        if self.fake:
            self._say(NO_GOOD, self._let_go)
        else:
            self._say(ENDING, self._leave)

    # --- The end ---

    def _let_go(self):
        self.to = 0.0
        play_sound("vessel_gone")
        self._say(COMES_BACK, self._leave)
        self.line = 0

    def _leave(self):
        self.to = 1.0
        self.close()
        self.on_done(vessels.clean(self.vessel, self.parts), " ".join(self.field.text.split()))

    # --- Each frame, input ---

    def update(self, dt, _keys):
        if not self.visible:
            return
        self.time += dt
        self.flash += dt
        if self.fake and self.lines[0] == COMES_BACK[0] and self.line >= 1:
            self.to = 1.0
        speed = dt / (GONE if self.fake and self.lines[0] == COMES_BACK[0] and self.to == 0 else .9)
        self.here = max(self.to, self.here - speed) if self.here > self.to else min(self.to, self.here + speed)
        if self.lines[0] == COMES_BACK[0] and self.line == 0 and self.here > 0:
            return                                   # (it says nothing while it goes)
        before = int(self.typed)
        slow = .35 if set(self.text) == {"."} else 1
        self.typed = min(len(self.text), self.typed + dt * SPEED * slow)
        now = int(self.typed)
        if now > before and now >= self.heard + 2 and self.text[now - 1].isalnum():
            self.heard = now
            play_sound(VOICE)
        mouse = pygame.mouse.get_pos()
        self.field.update(mouse)

    def handle_event(self, evt):
        if not self.visible:
            return
        step = self.step
        if evt.type == pygame.KEYDOWN:
            if evt.key == pygame.K_TAB:
                if not self.over:
                    self.skip()
            elif step == "name":
                if evt.key == pygame.K_ESCAPE:
                    self._back()
                else:
                    self.field.handle_event(evt)
            elif evt.key in YES:
                self._pick()
            elif evt.key in NO:
                self._back()
            elif step is not None:
                way = {pygame.K_LEFT: -1, pygame.K_a: -1, pygame.K_RIGHT: 1, pygame.K_d: 1}.get(evt.key)
                rows = self._spots()
                if way:
                    self._move(way)
                elif evt.key in (pygame.K_UP, pygame.K_w, pygame.K_DOWN, pygame.K_s) and rows[0].y != rows[-1].y:
                    self._other_row(rows)
        elif evt.type == pygame.TEXTINPUT and step == "name":
            self.field.handle_event(evt)
        elif evt.type == pygame.MOUSEMOTION and step not in (None, "name") and self.said:
            found: Any = next((i for i, r in enumerate(self._spots()) if r.collidepoint(evt.pos)), None)
            if found is not None and found != self.index:
                self._move(found - self.index)
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            if self.over:
                self._pick()
            elif SKIP.collidepoint(evt.pos):
                play_sound("click")
                self.skip()
            elif BACK.collidepoint(evt.pos):
                self._back()
            elif step == "name":
                self.field.handle_event(evt)
            elif step is None or not self.said:
                self._pick()
            else:
                found = next((i for i, r in enumerate(self._spots()) if r.collidepoint(evt.pos)), None)
                if found is not None:
                    if found != self.index:
                        self._move(found - self.index)
                    self._pick()

    def _other_row(self, rects):
        """Up or Down with two rows of choices: the nearest one in the other row."""
        here = rects[self.index]
        others = [i for i, r in enumerate(rects) if r.y != here.y]
        self._move(min(others, key=lambda i: abs(rects[i].centerx - here.centerx)) - self.index)

    # --- Drawing ---

    def _spots(self) -> Any:
        """Where each choice is, for the mouse."""
        if not self.choices:
            return []
        if self.choices[0][1] is None:               # colours: squares
            size, gap = 38, 14
            left = 640 - (len(self.choices) * (size + gap) - gap) // 2
            return [pygame.Rect(left + i * (size + gap), PICK_Y + 10, size, size) for i in range(len(self.choices))]
        widths = [self.font.size(words)[0] + 34 for _v, words, _c in self.choices]
        limit = 1000 if sum(widths) + 26 * len(widths) > 1000 else 9999
        per = math.ceil(len(widths) / 2) if limit == 1000 else len(widths)
        rows = [list(range(i, min(i + per, len(widths)))) for i in range(0, len(widths), per)]
        out: list = [None] * len(widths)
        for row, some in enumerate(rows):
            total = sum(widths[i] for i in some) + 26 * (len(some) - 1)
            x = 640 - total // 2
            for i in some:
                out[i] = pygame.Rect(x, PICK_Y + row * 42 - (18 if len(rows) > 1 else 0), widths[i], 38)
                x += widths[i] + 26
        return out

    def _shadow(self):
        """What's only a shape so far."""
        if self.at < 0:
            return tuple(vesselset.LAYERS)
        return tuple(layer for layer in ("top", "bottom") if STEPS.index(layer) > self.at)

    def draw(self, surface):
        if not self.visible:
            return
        surface.fill((0, 0, 0))
        self._draw_dust(surface)
        self._draw_vessel(surface)
        self._draw_words(surface)
        step = self.step
        if step == "name":
            self.field.set_center((640, PICK_Y + 24))
            self.field.draw(surface)
        elif step is not None and self.said:
            self._draw_choices(surface)
        elif step is None and self.said and self.here == self.to:
            y = ASK_Y + 60 + round(3 * math.sin(self.time * 5))
            for row in range(6):
                surface.fill(GREY, (640 - (6 - row) * 2, y + row * 2, (6 - row) * 4, 2))
        mouse = pygame.mouse.get_pos()
        for rect, words in ((SKIP, "Skip (Tab)"), (BACK, "Back (X)" if step != "name" else "Back (Esc)")):
            if self.over:
                break                                # (it's made: there's no way but on)
            image = self.small.render(words, True, WHITE if rect.collidepoint(mouse) else (110, 106, 130))
            surface.blit(image, image.get_rect(midright=rect.midright) if rect is SKIP else image.get_rect(midleft=rect.midleft))

    def _draw_dust(self, surface):
        """A pool of light, and dust going up in it."""
        glow = self.here
        for i in range(6):
            w, light = 420 - i * 60, round((4 + i * 4) * glow)
            pygame.draw.ellipse(surface, (light, round(light * .9), round(light * 1.5)), (640 - w // 2, FEET[1] - w // 14, w, w // 7))
        for i in range(26):
            seed = i * 7.31
            life = (self.time * (.05 + .03 * math.sin(seed)) + seed) % 1
            x = 640 + 250 * math.sin(seed * 3.7) + 14 * math.sin(self.time * .7 + seed)
            light = round(90 * math.sin(life * math.pi) * (.4 + .6 * glow))
            surface.fill((light, light, min(255, round(light * 1.3))), (round(x), round(FEET[1] - life * 420), 3, 3))

    def _draw_vessel(self, surface):
        if self.here <= 0:
            return
        parts, outfit = self.parts, self.vessel["outfits"][0]
        pose = "wave" if self.fake and self.lines[0] == COMES_BACK[0] and self.line == 2 else "idle"
        row = parts.row(pose)
        col = int(self.time * 5) % parts.rows[row].frames
        image = parts.frame(self.vessel["race"], outfit, row, col, self._shadow())
        w, h = image.get_size()
        image = pygame.transform.scale(image, (w * ZOOM, h * ZOOM))
        if self.here < 1:
            image.set_alpha(round(255 * self.here))
        sink = round((1 - self.here) * 60) if self.fake else 0
        bob = round(2 * math.sin(self.time * 1.6)) * 2
        at = (FEET[0] - w * ZOOM // 2, FEET[1] - parts.feet[1] * ZOOM + bob + sink)
        surface.blit(image, at)
        if self.flash < .3 and self.here == 1:       # (a choice was made: it lights up)
            light = effects.white(image)
            light.set_alpha(round(130 * (1 - self.flash / .3)))
            surface.blit(light, at)

    def _letter(self, letter):
        if letter not in self.letters:
            self.letters[letter] = self.font.render(letter, True, (236, 232, 255))
        return self.letters[letter]

    def _draw_words(self, surface):
        """The voice: letter by letter, wide apart and never quite still."""
        spread, shown = 3, int(self.typed)
        lines = wrap_text(self.font, self.text, 860)
        count = 0
        for n, line in enumerate(lines):
            x = 640 - sum(self._letter(c).get_width() + spread for c in line) // 2
            y = ASK_Y + (n - (len(lines) - 1) / 2) * 44
            for i, letter in enumerate(line):
                image = self._letter(letter)
                if count < shown and letter != " ":
                    surface.blit(image, (x, round(y + 2.5 * math.sin(self.time * 2.2 + i * .45))))
                x += image.get_width() + spread
                count += 1
            count += 1

    def _draw_choices(self, surface):
        rect: Any
        for i, ((_value, words, colour), rect) in enumerate(zip(self.choices, self._spots())):
            on = i == self.index
            if words is None:
                surface.fill(vesselset.rgb(colour), rect)
                pygame.draw.rect(surface, YELLOW if on else (70, 66, 90), rect.inflate(6, 6), width=3 if on else 1)
                if on:
                    draw_heart(surface, rect.centerx - 7, rect.bottom + 12)
            else:
                image = self.font.render(words, True, YELLOW if on else WHITE)
                surface.blit(image, (rect.x + 30, rect.centery - image.get_height() // 2))
                if on:
                    draw_heart(surface, rect.x + 4, rect.centery - len(HEART) * 3 // 2)
