"""Chat in the game (step 11b): the box you type in, speech bubbles over players, the
chat log, and Deltarune-style boxes for "*" lines. The server decides who hears what
(chat.py); this shows it.

    chat = Chat(font, small_font, panel, audio, settings, report=toast.show, textbox=textbox)
    chat.start(session, character, world, store)    # in a world, on a server
    chat.stop()                                      # leaving it
    every event:  if chat.handle_event(evt, can_open): nothing else gets it
    every frame:  chat.receive(m) for each chat message;  chat.update(dt)
                  chat.draw_world(screen, overworld)    (bubbles and boxes, under menus)
                  chat.draw_ui(screen)                  (the log and the box you type in)

Keys: T opens the box (/ opens it with the slash typed). In it: Enter sends, Esc
cancels, Tab switches IC and OOC, Up and Down bring back lines you sent, and Ctrl+1-9
(or a click) picks your expression. L shows or hides the log; the mouse wheel or
PageUp and PageDown scroll it. Enter outside the box does what it always did.

What shows where:
    say, shout       a bubble over the speaker, with their face; a "*" line (or every IC
                     line, with Settings > IC as boxes) is a Deltarune-style box with their
                     portrait and voice, which moves on by itself and never takes keys
    /me, whispers    bubbles; a whisper's words only for the two of them ("..." for others)
    /roll, /flip     bubbles too, and the IC log
    OOC, /msg        only in the log, never over the game (a count shows while unread; a
                     private message also pops up). Staff have a badge there: [Mod]
    from the server  the log's System tab; answers to what you typed, and staff news
                     (reports, other staff's actions) also pop up
Chat boxes come one after another, each staying 3 seconds, with "2 more" while others wait.
In a battle (enter_battle / leave_battle; draw_battle instead of draw_world): bubbles go
over the speaker's battle sprite, and lines from people not in the battle use a box. A
box takes the place of the battle's flavor line, only on the main command row (it waits
in lists, the battle's own lines, the timing bar and attacks). "Someone whispered" stays
in the log there; bubbles hide during an attack, and you type at the top of the screen.
With Settings > Chat > Word filter on, words on your list show as **** (wordfilter.py).
A line like /sit plays that pose if your look has it, instead of going to the server.
Away (the window in the background, or nothing pressed for AWAY_AFTER seconds): lines
that arrive meanwhile get a "new since you left" marker. Settings > Save chat logs
keeps a copy in UserData/chatlogs/.
"""
import collections
import re
import time
from typing import Any

import pygame

from assets import PORTRAITS, VOICE, character_portraits, character_voice, list_voices
from characters import clean_text
from chat import MAX_CHAT, OOC_HISTORY
from events import DEFAULT_VOICE
from gallery import PortraitStrip
from paths import USER_DIR
from portraits import load_portraits
from textbox import TextBox
import ui   # (19d fix 1: ui.ANIMATIONS)
from tween import ease
from ui import DISABLED, GREY, WHITE, YELLOW, clip_key, fit_text, play_sound, wrap_text
from versions import FEATURES, shown as shown_version

SAY_COLOR = WHITE
SHOUT_COLOR = (255, 225, 90)
ME_COLOR = (205, 170, 255)
WHISPER_COLOR = (160, 175, 215)
OOC_COLOR = (130, 195, 255)
SYSTEM_COLOR = GREY
REPLY_COLOR = (255, 200, 120)
MARKER_COLOR = (255, 200, 90)
MSG_COLOR = (255, 160, 220)
PARTY_COLOR = (140, 210, 255)   # (20a)
ROLL_COLOR = (150, 230, 170)
BADGES = {"owner": "[Owner]", "admin": "[Admin]", "moderator": "[Mod]"}
TABS = ("IC", "OOC", "System")
AWAY_AFTER = 180.0
SLASH_KEYS = tuple(k for k in (getattr(pygame, "K_SLASH", None), getattr(pygame, "K_KP_DIVIDE", None)) if k)
FOCUS_LOST = getattr(pygame, "WINDOWFOCUSLOST", None)
FOCUS_GAINED = getattr(pygame, "WINDOWFOCUSGAINED", None)


class Chat:
    def __init__(self, font_obj, small_font, panel, audio, settings, report=print, textbox=None,
                 screen_size=(1280, 720), words=None, on_pose=None, on_form=None):
        """report(text) shows a short message (the toast); textbox is the game's own text
        box, so chat boxes and the typing box keep out of its way. words: a
        wordfilter.WordFilter (used when settings["word_filter"] is on). on_pose(name) plays
        a pose of your look and says whether it could; on_form(name) (17c) handles /form.
        """
        self.words = words
        self.on_pose = on_pose
        self.on_form = on_form
        self.small = small_font
        self.audio = audio
        self.settings = settings
        self.report = report
        self.script_box = textbox
        self.height = screen_size[1]
        self.input = ChatInput(font_obj, small_font, screen_size, on_send=self._send)
        self.log = ChatLog(small_font, screen_size)
        self.bubbles = Bubbles(small_font)
        self.boxes = ChatBoxes(font_obj, small_font, panel, screen_size)
        self.session = None
        self.character = self.world = self.store = None
        self.own_faces = None
        self.face = None          # the expression picked last (starts as their usual one)
        self.form = None          # (19f.1.5) the form you're in now (main.py says)
        self._faces = {}          # portraits fingerprint -> portraits.PortraitSet
        self._voices = {}         # voice fingerprint (or name) -> sound file
        self.idle = 0.0
        self.away = False
        self.hint = 0.0           # seconds left showing "T chat, L log"
        self.player_low = False
        self.alerting = False     # a battle's attack is about to start (a warning shows)
        self.locked = False       # a battle's attack is on: no typing (what you typed is kept)
        self.battle = None        # the battle screen, while you're in a battle

    @property
    def active(self):
        return self.session is not None

    @property
    def typing(self):
        return self.input.visible

    # --- Joining and leaving ---

    def start(self, session, character, world, store, faces=None):
        """In a world on a server: session is the online.OnlineSession (send_chat, you,
        portraits_ok); store the sharing.ContentStore other players' things are kept in.
        faces: (19f.1.5) the portraits you joined with (your look's own, say)."""
        self.stop()
        self.session, self.character, self.world, self.store = session, character, world, store
        self.own_faces = faces if faces is not None else character_portraits(character)
        self.face = character.portrait or None
        name = clean_text(session.server_info.get("name") or "the server", 40)
        self.log.add("System", f"Joined {name}. T talks, / starts a command, L shows this log.")
        if self.settings.get("chat_logs"):
            self.set_saving(True)
        self.hint = 8.0
        self.idle, self.away = 0.0, False
        pygame.key.start_text_input()   # so "/" opens chat whatever the keyboard layout

    def stop(self):
        self.leave_battle()
        self.alerting = self.locked = False
        self.input.close()
        self.log.clear()
        self.log.stop_saving()
        self.bubbles.clear()
        self.boxes.clear()
        self.session = None
        self._faces, self._voices = {}, {}

    def set_saving(self, on):
        """Settings > Save chat logs, changed (or read when joining)."""
        if not self.active:
            return
        if not on:
            self.log.stop_saving()
            return
        problem = self.log.start_saving(clean_text(self.session.server_info.get("name") or "server", 40))
        if problem:
            self.report(f"Chat logs can't be saved: {problem}")

    # --- Events ---

    def handle_event(self, evt, can_open=True):
        """Give chat each event first. True if it used it (nothing else should then).
        can_open: whether T, / and L may open things now (not on the rules screen, nor
        while a text field elsewhere is being typed in)."""
        if not self.active:
            if can_open and evt.type == pygame.KEYDOWN and evt.key in (pygame.K_t, pygame.K_l):
                self.report("Multiplayer isn't active, so there's no one to chat with.")
                return True
            return False
        self._noticed(evt)
        if self.locked and evt.type == pygame.KEYDOWN and can_open and (
                evt.key == pygame.K_t or evt.key in SLASH_KEYS):
            self.report("Chat waits until the attack is over.")
            return True
        if self.locked and evt.type == pygame.TEXTINPUT:
            return False
        if self.input.visible:
            return self.input.handle_event(evt) or self.log.handle_event(evt)
        if self.log.handle_event(evt):
            return True
        if not can_open:
            return False
        if evt.type == pygame.KEYDOWN:
            if evt.key == pygame.K_t:
                self.open_input(swallow=getattr(evt, "unicode", "") or "t")
                return True
            if evt.key in SLASH_KEYS or getattr(evt, "unicode", "") == "/":
                self.open_input("/", swallow="/")
                return True
            if evt.key == pygame.K_l:
                self.log.toggle()
                play_sound("click")
                return True
        elif evt.type == pygame.TEXTINPUT and evt.text == "/" and not getattr(evt, "pasted", False):   # "/" on any keyboard layout
            self.open_input("/")
            return True
        return False

    # --- Battles ---

    def enter_battle(self, battle):
        """A battle started. battle: the battlescreen.BattleScreen, which tells chat where
        people's heads are (heads(you)) and whether its text box is free for chat boxes
        (chat_free: only on the main command row)."""
        self.battle = battle
        self.boxes.box.rect = self.boxes.box.bottom_rect   # (a box from before moves down to its place)

    def leave_battle(self):
        self.battle = None
        self.alerting = self.locked = False
        self.boxes.paused = False

    def _battle_heads(self):
        """{speaker id: (x, y)} of those on the battle screen ({} outside battles)."""
        if self.battle is None or self.session is None:
            return {}
        return self.battle.heads(self.session.you)

    def alert(self, on):
        """A battle's attack is coming (on) or here / over (off): a warning blinks."""
        self.alerting = on

    def lock(self, on):
        """A battle's attack is on: the chat box closes, keeping what you typed."""
        self.locked = on
        if on and self.input.visible:
            self.input.close(keep=True)

    def open_input(self, text="", swallow=None):
        faces = self.own_faces if self.session.portraits_ok else None
        if faces is not None:   # (19f.1.5: only the faces of the form you're in)
            self.face = faces.same(self.face, self.form)
            faces = faces.for_form(self.form)
        self.input.open(faces, self.face, text, swallow)
        self.hint = 0.0

    def _send(self, text, ooc, face):
        if face:
            self.face = face
        form = re.fullmatch(r"/form(?:\s+(.{1,40}))?", text.strip(), re.IGNORECASE)   # (17c)
        if form and self.on_form is not None and self.on_form((form.group(1) or "").strip()):
            return
        pose = re.fullmatch(r"/(?:emote |pose )?([A-Za-z0-9_-]{1,64})", text)
        if pose and self.on_pose is not None and pose.group(1).lower() not in self.session_commands \
                and self.on_pose(pose.group(1).lower()):
            return   # /sit and such: a pose your look has, played here (others see it as you move)
        word = re.match(r"/([A-Za-z]+)", text)
        if (word and word.group(1).lower() in ("place", "unstuck")
                and not self.session.server_has("live_placing")):   # (16c.5: say why, not "no such command")
            self.report(f"This server's version ({shown_version(self.session.server_version)}) can't take placed "
                        f"things: placing needs {shown_version(FEATURES['live_placing'])} or newer on the server.")
            return
        if word and word.group(1).lower() == "shop" and not self.session.server_has("shops"):   # (16d)
            self.report(f"This server's version ({shown_version(self.session.server_version)}) has no player "
                        f"shops: they need {shown_version(FEATURES['shops'])} or newer on the server.")
            return
        if word and word.group(1).lower() == "trade" and not self.session.server_has("trades"):   # (16e)
            self.report(f"This server's version ({shown_version(self.session.server_version)}) can't do "
                        f"trades: they need {shown_version(FEATURES['trades'])} or newer on the server.")
            return
        if word and word.group(1).lower() in ("fight", "record") and not self.session.server_has("serious"):   # (20.5a)
            self.report(f"This server's version ({shown_version(self.session.server_version)}) has no serious "
                        f"fights: they need {shown_version(FEATURES['serious'])} or newer on the server.")
            return
        self.session.send_chat(text, ooc, face)

    # Names the server uses for commands (never taken as poses)
    session_commands = {"me", "shout", "whisper", "w", "ooc", "msg", "pm", "tell", "reply", "r", "roll",
                        "dice", "flip", "afk", "who", "help", "report", "mute", "unmute", "kick", "ban",
                        "unban", "role", "reports", "adminlog", "place", "unstuck", "shop", "trade",
                        "party", "p", "follow", "fight", "record"}

    def _clean(self, text):
        """Text as you see it: with the word filter on, listed words are starred out."""
        if self.words is not None and self.settings.get("word_filter"):
            return self.words.clean(text)
        return text

    def _noticed(self, evt):
        """Keep track of whether you're here (for the "new since you left" marker)."""
        if evt.type == FOCUS_LOST:
            self._went_away()
        elif evt.type == FOCUS_GAINED or evt.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN,
                                                      pygame.TEXTINPUT, pygame.MOUSEWHEEL):
            self.idle = 0.0
            if self.away:
                self._came_back()

    def _went_away(self):
        if not self.away:
            self.away = True
            self.log.set_away(True)

    def _came_back(self):
        self.away = False
        missed = self.log.set_away(False)
        if missed and not self.log.visible:
            self.report(f"{missed} new chat line{'s' if missed != 1 else ''} while you were away. "
                        "Press L to read them.")

    # --- What the server sends ---

    def receive(self, message):
        if not self.active:
            return
        if message.get("t") == "chat_history":
            lines = [m for m in _list(message.get("lines"))[-OOC_HISTORY:]
                     if isinstance(m, dict) and m.get("kind") == "ooc"]
            for line in lines:
                self._show(line, earlier=True)
            if lines:
                self.log.add("OOC", "you joined", MARKER_COLOR, divider=True)
            return
        self._show(message)

    def _show(self, m, earlier=False):
        kind = m.get("kind")
        sender: Any = m.get("from") if isinstance(m.get("from"), dict) else {}
        speaker = sender.get("id")
        acted = m.get("companion")   # (20b) said as a companion: [their player's id, companion's id]
        who: Any = None
        if isinstance(acted, list) and len(acted) == 2 and self.world is not None:
            who = self.world.companions().of(acted[0], acted[1])
            speaker = "companion", acted[0], acted[1]
        name = clean_text(sender.get("name") or "?", 20) or "?"
        badge = BADGES.get(sender.get("role"))
        named = f"{name} {badge}" if badge else name     # (badges only in the OOC tab)
        to = m.get("to") if isinstance(m.get("to"), dict) else {}
        to_name = clean_text(to.get("name") or "?", 20) or "?"
        text = clean_text(m.get("text") or "", MAX_CHAT + 2) if kind != "system" else \
            "\n".join(clean_text(t, 300) for t in str(m.get("text") or "").split("\n")[:40])
        text = self._clean(text)
        stamp = m.get("time") if isinstance(m.get("time"), (int, float)) and not isinstance(m.get("time"), bool) else None
        mine = speaker == self.session.you
        # In a battle, only those on the battle screen get bubbles; others' lines use the box
        offscreen = self.battle is not None and speaker not in self._battle_heads()

        def bubble(shown, style, face=None, boxed=None):
            if offscreen:
                self.boxes.add(name, boxed or shown, face, self._voice(m.get("voice")))
            else:
                self.bubbles.add(speaker, shown, style, face)

        if kind in ("say", "shout"):
            if not text:
                return
            self.log.add("IC", f"{name}: {text}" if kind == "say" else f"{name} shouts: {text}",
                         SAY_COLOR if kind == "say" else SHOUT_COLOR, stamp)
            faces = self._portraits(speaker, m.get("portraits"))
            shown_face = self.world.face(who.face) if who is not None and who.face else _face(faces, m.get("face"))
            if m.get("box") is True or self.settings.get("chat_boxes"):
                self.boxes.add(name, text, shown_face, self._voice(m.get("voice")))
            else:
                bubble(text, kind, shown_face)
        elif kind == "me" and text:
            self.log.add("IC", f"* {name} {text}", ME_COLOR, stamp)
            faces = self._portraits(speaker, m.get("portraits"))
            bubble(f"{name} {text}", "me", _face(faces, m.get("face")), boxed=f"* {name} {text}")
        elif kind == "whisper" and text:
            faces = self._portraits(speaker, m.get("portraits"))
            if mine:
                self.log.add("IC", f"You whisper to {to_name}: {text}", WHISPER_COLOR, stamp)
                bubble(f"(to {to_name}) {text}", "whisper", _face(faces, m.get("face")))
            else:
                self.log.add("IC", f"{name} whispers to you: {text}", WHISPER_COLOR, stamp)
                bubble(text, "whisper", _face(faces, m.get("face")), boxed=f"(whispering) {text}")
        elif kind == "whispered":
            self.log.add("IC", f"{name} whispers something to {to_name}.", WHISPER_COLOR, stamp)
            if self.battle is None:   # (in a battle, only the log)
                self.bubbles.add(speaker, "...", "whispered")
        elif kind == "roll" and text:
            self.log.add("IC", f"* {name} {text}", ROLL_COLOR, stamp)
            bubble(f"{name} {text}", "roll", boxed=f"* {name} {text}")
        elif kind == "ooc" and text:
            self.log.add("OOC", f"{named}: {text}", OOC_COLOR, stamp, unread=not earlier)
        elif kind == "msg" and text:
            if mine:
                self.log.add("OOC", f"[to {to_name}] {text}", MSG_COLOR, stamp, unread=False)
            else:
                self.log.add("OOC", f"[from {named}] {text}", MSG_COLOR, stamp)
                if not (self.log.visible and self.log.tab == "OOC"):
                    self.report(f"Message from {name}: {text}"[:200])
        elif kind == "party" and text:   # (20a) to the party only
            self.log.add("OOC", f"[party] {name}: {text}", PARTY_COLOR, stamp, unread=not mine)
            if not mine and not (self.log.visible and self.log.tab == "OOC"):
                self.report(f"[party] {name}: {text}"[:200])
        elif kind == "system" and text:
            reply = m.get("reply") is True
            for i, line in enumerate(text.split("\n")):
                self.log.add("System", line, REPLY_COLOR if reply else SYSTEM_COLOR, stamp, unread=not reply, more=i > 0)
            if reply:
                if m.get("help") is True or "\n" in text:
                    self.log.open("System")
                elif not (self.log.visible and self.log.tab == "System"):
                    self.report(text)   # (staff news too: a report, another staff member's action)

    def _portraits(self, speaker, fingerprint):
        """The speaker's portraits (portraits.PortraitSet) for this fingerprint, or None."""
        if not isinstance(fingerprint, str):
            return None
        if speaker == self.session.you:
            faces = self.own_faces
            return faces if faces is not None and faces.fingerprint == fingerprint else None
        if fingerprint not in self._faces:
            folder = self.store.find(PORTRAITS, fingerprint) if self.store is not None else None
            if folder is None:
                return None     # not here yet (it's on its way); no face this time
            self._faces[fingerprint] = load_portraits(folder)
        return self._faces[fingerprint]

    def _voice(self, voice):
        """A function playing one blip of the speaker's voice, or None for silence."""
        path = self._voice_path(voice if isinstance(voice, dict) else {})
        return (lambda: self.audio.play_sfx(path)) if path is not None else None

    def _voice_path(self, voice):
        fingerprint = voice.get("fp") if isinstance(voice.get("fp"), str) else None
        name = voice.get("name") if isinstance(voice.get("name"), str) else DEFAULT_VOICE
        key = fingerprint or f"name:{name}"
        if key in self._voices:
            return self._voices[key]
        path = None
        if fingerprint:
            known = list(list_voices())
            if self.world is not None:
                known += self.world.checker().world_voices
            own = character_voice(self.character) if self.character is not None else None
            if own is not None:
                known.append(own)
            found: Any = next((a for a in known if a.fingerprint == fingerprint and a.usable), None)
            path = found.path if found is not None else (
                self.store.find(VOICE, fingerprint) if self.store is not None else None)
        if path is not None or not fingerprint:   # (a voice still on its way isn't remembered)
            if path is None and self.world is not None:
                path = self.world.voice(name) or self.world.voice(DEFAULT_VOICE)
            self._voices[key] = path
            return path
        return self.world.voice(DEFAULT_VOICE) if self.world is not None else None

    # --- Every frame ---

    def update(self, dt):
        if not self.active:
            return
        self.idle += dt
        if not self.away and self.idle >= AWAY_AFTER:
            self._went_away()
        self.hint = max(0.0, self.hint - dt)
        script = self.script_box
        battle = self.battle
        # (in a battle the bottom is the battle's text box and commands: you type at the top)
        self.input.place(top=battle is not None or (script is not None and script.active
                                                    and script.rect is script.bottom_rect))
        self.input.update(pygame.mouse.get_pos())
        if not (battle is not None and self.locked):   # (bubbles wait out a battle's attack)
            self.bubbles.update(dt)
        self.boxes.paused = battle is not None and not battle.chat_free
        self.boxes.update(dt, self._box_on_top)

    def _box_on_top(self):
        """Where the next chat box goes: away from the game's own text box, the typing
        box, and the player (in a battle: always where the battle's own lines go)."""
        if self.battle is not None:
            return False
        script = self.script_box
        if script is not None and script.active:
            return script.rect is script.bottom_rect
        if self.input.visible and not self.input.top:
            return True
        return self.player_low

    def bottom_space(self):
        """Pixels the typing box takes at the bottom of the screen (to keep messages above it)."""
        if not self.input.visible or self.input.top:
            return 0
        return self.height - self.input.area_top + 8

    def draw_world(self, surface, overworld):
        if not self.active:
            return
        self.player_low = (overworld.player.y - overworld.camera[1]) * 3 > 470
        self.bubbles.draw(surface, overworld.heads(self.session.you), overworld.name_tags())
        self.boxes.draw(surface)

    def draw_battle(self, surface):
        """Bubbles and chat boxes on the battle screen (draw it first). A chat box takes the
        place of the battle's flavor line while you're on the main command row."""
        if not self.active or self.battle is None:
            return
        if not self.locked:
            self.bubbles.draw_battle(surface, self._battle_heads())
        self.boxes.draw(surface, tag_inside=True)

    def draw_ui(self, surface):
        if not self.active:
            return
        self.log.draw(surface)
        self.input.draw(surface)
        if self.alerting and int(self.input.frames // 15) % 2 == 0:
            label = self.small.render("Bullets incoming!", True, (255, 90, 90))
            box = label.get_rect(midbottom=(surface.get_width() // 2, surface.get_height() - 30)).inflate(20, 10)
            if self.input.visible:   # (beside what's being typed; 20.5b fix 1: under it, when that's at the top)
                box.midbottom = (box.centerx, self.input.area_top - 5)
                if self.input.top:
                    box.midtop = (box.centerx, self.input.area_bottom + 10)
            pygame.draw.rect(surface, (0, 0, 0), box)
            pygame.draw.rect(surface, (255, 90, 90), box, width=2)
            surface.blit(label, label.get_rect(center=box.center))
        if self.log.visible:
            return
        unread = self.log.unread["OOC"]
        note = (f"{unread} new OOC  (L)" if unread else
                "T: chat   L: chat log" if self.hint > 0 and not self.input.visible else None)
        if note:
            text = self.small.render(note, True, OOC_COLOR if unread else GREY)
            top = self.input.area_bottom + 14 if self.input.visible and self.input.top else 24
            box = text.get_rect(topright=(surface.get_width() - 24, top)).inflate(16, 8)
            pygame.draw.rect(surface, (0, 0, 0), box)
            pygame.draw.rect(surface, OOC_COLOR if unread else DISABLED, box, width=2)
            surface.blit(text, text.get_rect(center=box.center))


class ChatInput:
    """The box you type a line into, at the bottom of the screen (at the top while the
    game's own text box is at the bottom), with your faces above it to pick from."""

    HEIGHT = 56
    FACE = 44
    FACE_GAP = 10
    MAX_FACES_SHOWN = 10
    rect: pygame.Rect
    strip_area: pygame.Rect

    def __init__(self, font_obj, small_font, screen_size, on_send):
        self.font, self.small = font_obj, small_font
        self.size = screen_size
        self.on_send = on_send      # on_send(text, ooc, face)
        self.visible = False
        self.text = ""
        self.ooc = False
        self.party = False          # (20a) to your party only (while party_on: you're in one)
        self.party_on = False
        self.top = False
        self.sent = []              # lines sent, for Up and Down
        self.recall = None
        self.swallow: Any = None         # (letter, until): the letter typed by the key that opened it
        self.draft = ""             # what was being typed when a battle's attack closed the box
        self.frames = 0
        self.faces = None
        self.face = None
        self.strip = PortraitStrip(small_font, width=100, face=self.FACE, gap=self.FACE_GAP,
                                   on_pick=self._picked)
        self.place(False)

    def place(self, top):
        self.top = top
        w, h = self.size
        self.rect = pygame.Rect(16, 16 if top else h - 16 - self.HEIGHT, w - 32, self.HEIGHT)
        if top:
            self.strip.rect.topleft = (self.rect.x + 12, self.rect.bottom + 16)
        else:
            self.strip.rect.bottomleft = (self.rect.x + 12, self.rect.top - 16)
        self.strip_area = self.strip.rect.inflate(20, 16)
        self.strip_area.width += 360   # room for "Face: happy  Ctrl+1-9"

    @property
    def area_top(self):
        return min(self.rect.top, self.strip_area.top) if self.faces else self.rect.top

    @property
    def area_bottom(self):
        return max(self.rect.bottom, self.strip_area.bottom) if self.faces else self.rect.bottom

    def open(self, faces, face, text="", swallow=None):
        self.visible = True
        self.text = text or self.draft
        self.draft = ""
        self.recall = None
        self.frames = 0
        self.swallow = (swallow.lower(), time.monotonic() + 0.3) if swallow else None
        self.faces = faces
        if faces is not None:
            shown = min(len(faces.names), self.MAX_FACES_SHOWN)
            self.strip.rect.width = shown * (self.FACE + self.FACE_GAP) - self.FACE_GAP
            self.strip.set_faces(faces, face if face in faces.names else self.face)
            self.face = self.strip.selected
            self.place(self.top)
        pygame.key.start_text_input()

    def close(self, keep=False):
        """keep: remember what was typed for next time (a battle's attack closed it)."""
        if keep:
            self.draft = self.text
        self.visible = False
        self.text = ""
        self.swallow = None

    def _picked(self, name):
        self.face = name

    def update(self, pos):
        self.frames += 1
        if self.visible and self.faces is not None:
            self.strip.update(pos)

    def handle_event(self, evt):
        if not self.visible:
            return False
        if evt.type == pygame.TEXTINPUT:
            swallow, self.swallow = self.swallow, None
            if swallow and evt.text.lower() == swallow[0] and time.monotonic() < swallow[1]:
                return True
            added = "".join(ch for ch in evt.text if _drawable(self.font, ch))
            self.text = (self.text + added)[:MAX_CHAT]
            self.frames = 0
            return True
        if evt.type == pygame.KEYDOWN:
            if evt.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
                return False   # (they scroll the log)
            text, self.text = self.text, clip_key(evt, self.text)   # (19e fix 2: Ctrl+C, Ctrl+X)
            if self.text != text:
                self.recall, self.frames = None, 0
            self._key(evt.key)
            return True   # while it's open, every other key is for the box
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            if self.faces is not None and self.strip.rect.collidepoint(evt.pos):
                self.strip.handle_event(evt)
                return True
            if self.rect.collidepoint(evt.pos):
                if evt.pos[0] < self.rect.x + self.tag_width:
                    self._next_mode()
                    play_sound("click")
                return True
            return self.faces is not None and self.strip_area.collidepoint(evt.pos)
        if evt.type == pygame.MOUSEWHEEL and self.faces is not None \
                and self.strip_area.collidepoint(pygame.mouse.get_pos()):
            self.strip.handle_event(evt)
            return True
        return False

    def _key(self, key):
        ctrl = pygame.key.get_mods() & (pygame.KMOD_CTRL | getattr(pygame, "KMOD_META", 0))   # (18a fix 1: Cmd on a Mac)
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            text = " ".join(self.text.split())
            if text:
                if not self.sent or self.sent[-1] != text:
                    self.sent = (self.sent + [text])[-20:]
                if self.to_party and not text.startswith("/"):
                    text = f"/p {text}"
                self.on_send(text, self.ooc, self.face if self.faces is not None else None)
            self.close()
        elif key == pygame.K_ESCAPE:
            self.close()
        elif key == pygame.K_TAB:
            self._next_mode()
            play_sound("hover")
        elif key == pygame.K_BACKSPACE and self.text:
            if ctrl:
                trimmed = self.text.rstrip()
                self.text = trimmed[:trimmed.rfind(" ") + 1]
            else:
                self.text = self.text[:-1]
            self.frames = 0
        elif key == pygame.K_UP and self.sent:
            self.recall = len(self.sent) - 1 if self.recall is None else max(0, self.recall - 1)
            self.text = self.sent[self.recall]
        elif key == pygame.K_DOWN and self.recall is not None:
            self.recall += 1
            if self.recall >= len(self.sent):
                self.recall, self.text = None, ""
            else:
                self.text = self.sent[self.recall]
        elif ctrl and pygame.K_1 <= key <= pygame.K_9 and self.faces is not None:
            index = key - pygame.K_1
            if index < len(self.faces.names):
                self.strip.pick(self.faces.names[index])
                play_sound("hover")

    @property
    def to_party(self):
        return self.party and self.party_on

    def _next_mode(self):
        """Tab: in character, out of character, and (20a) in a party: to the party."""
        if self.to_party:
            self.party = False
        elif self.ooc:
            self.ooc, self.party = False, self.party_on
        else:
            self.ooc = True

    def _mode(self):
        if self.to_party and not self.text.startswith("/"):
            return "PARTY", PARTY_COLOR
        if self.ooc or self.text.startswith("(("):
            return "OOC", OOC_COLOR
        if self.text.startswith("/") and not self.text.startswith("//"):
            return "CMD", YELLOW
        return "IC", WHITE

    @property
    def tag_width(self):
        return self.font.size("PARTY" if self.party_on else "OOC")[0] + 28

    def draw(self, surface):
        if not self.visible:
            return
        if self.faces is not None:
            _shade(surface, self.strip_area, 215)
            pygame.draw.rect(surface, DISABLED, self.strip_area, width=2)
            self.strip.draw(surface)
            words = fit_text(self.small, f"Face: {self.faces.label(self.face)}    Ctrl+1-9 or click", self.strip_area.right - self.strip.rect.right - 34)
            label = self.small.render(words, True, GREY)
            surface.blit(label, label.get_rect(midleft=(self.strip.rect.right + 24, self.strip.rect.centery)))
        rect = self.rect
        _shade(surface, rect, 230)
        mode, color = self._mode()
        pygame.draw.rect(surface, color if mode != "IC" else WHITE, rect, width=2)
        tag = self.font.render(mode, True, color)
        tag_box = pygame.Rect(rect.x, rect.y, self.tag_width, rect.height)
        pygame.draw.rect(surface, color, tag_box, width=2)
        surface.blit(tag, tag.get_rect(center=tag_box.center))
        hint = self.small.render(f"{len(self.text)}/{MAX_CHAT}" if len(self.text) > MAX_CHAT - 60
                                 else f"Enter send   Tab IC/OOC{'/PARTY' if self.party_on else ''}   Esc cancel", True,
                                 REPLY_COLOR if len(self.text) > MAX_CHAT - 60 else DISABLED)
        surface.blit(hint, hint.get_rect(midright=(rect.right - 14, rect.centery)))
        x = tag_box.right + 14
        room = hint.get_rect(midright=(rect.right - 14, rect.centery)).left - 20 - x
        y = rect.centery - self.font.get_height() // 2
        if not self.text:
            placeholder = ("Say something to the party" if self.to_party else
                           "Talk out of character (everyone on the server sees it)" if self.ooc
                           else "Say something to those near you  (/help for commands)")
            surface.blit(self.font.render(fit_text(self.font, placeholder, room), True, DISABLED), (x, y))
            shown = ""
        else:
            shown = self.text
            while shown and self.font.size(shown)[0] > room - 8:
                shown = shown[1:]
            surface.blit(self.font.render(shown, True, WHITE), (x, y))
        if (self.frames // 30) % 2 == 0:
            caret_x = x + (self.font.size(shown)[0] if shown else 0) + 2
            surface.fill(WHITE, (caret_x, y + 2, 3, self.font.get_height() - 4))


class Bubbles:
    """Speech bubbles over players: one per speaker (a new line replaces the old one),
    each lasting 3 to 8 seconds depending on its length."""

    MAX_WIDTH = 300
    PAD: Any = 8
    ICON = 40
    MAX_LINES = 4
    TAIL = 8
    STYLES = {"say": (SAY_COLOR, 2), "shout": (SHOUT_COLOR, 4), "me": (ME_COLOR, 2),
              "whisper": (WHISPER_COLOR, 1), "whispered": (WHISPER_COLOR, 1), "roll": (ROLL_COLOR, 2)}

    POP_TIME = 0.16       # (19d fix 1) a new bubble pops in from smaller, a little past its size
    FADE_TIME = 0.3       # and fades out at the end

    def __init__(self, small_font):
        self.small = small_font
        self.items = {}       # speaker id -> [image, border colour, seconds left, seconds in all]

    def add(self, speaker, text, style, icon=None):
        seconds = min(8.0, max(3.0, 3.0 + len(text) / 20))
        color = self.STYLES.get(style, self.STYLES["say"])[0]
        self.items[speaker] = [self._render(text, style, icon), color, seconds, seconds]

    def _shown(self, entry, rect):
        """(19d fix 1) The bubble's picture and place now: popping in, or fading out."""
        image, _color, left, total = entry
        if not ui.ANIMATIONS:
            return image, rect, True
        age = total - left
        k = min(1.0, age / self.POP_TIME)
        if k < 1:
            size = 0.55 + 0.45 * ease("back", k)
            w, h = max(1, round(rect.width * size)), max(1, round(rect.height * size))
            image = pygame.transform.scale(image, (w, h))
            rect = image.get_rect(midbottom=rect.midbottom)
        if left < self.FADE_TIME:
            image = image.copy()
            image.set_alpha(round(255 * max(0.0, left) / self.FADE_TIME))
        return image, rect, k >= 0.6

    def update(self, dt):
        for speaker in list(self.items):
            self.items[speaker][2] -= dt
            if self.items[speaker][2] <= 0:
                del self.items[speaker]

    def clear(self):
        self.items = {}

    def draw(self, surface, heads, keep_clear=()):
        """heads: {speaker id: (x, y)} on screen, where a bubble's tail points.
        keep_clear: Rects bubbles go above rather than cover (name tags)."""
        width, height = surface.get_size()
        placed = []
        shown = sorted((s for s in self.items if s in heads), key=lambda s: heads[s][0])  # left to right
        for speaker in shown:
            image, color = self.items[speaker][:2]
            x, y = round(heads[speaker][0]), round(heads[speaker][1])
            rect = image.get_rect(midbottom=(x, y - self.TAIL))
            tags = [tag for tag in keep_clear if rect.colliderect(tag)]
            if tags:                 # over someone's name tag: go above it
                highest: int = min(tag.top for tag in tags)
                rect.bottom = highest - 6
            for other in placed:     # side by side: move over, clear of the one on the left
                if rect.colliderect(other):
                    rect.left = other.right + 8
            rect.x = min(max(rect.x, 4), width - 4 - rect.width)
            crowded = [other for other in placed if rect.colliderect(other)]
            if crowded:              # no room beside it: go above
                highest: int = min(other.top for other in crowded)
                rect.bottom = highest - 8
            rect.y = min(max(rect.y, 4), height - 4 - rect.height)
            placed.append(rect)
            tip_x = min(max(x, rect.x + 10), rect.right - 10)
            image, shown_rect, tail = self._shown(self.items[speaker], rect)
            if rect.bottom <= y - 2 and tail:
                pygame.draw.polygon(surface, color, [(tip_x - 7, rect.bottom - 1), (tip_x + 7, rect.bottom - 1),
                                                     (x, y)])
            surface.blit(image, shown_rect)

    def draw_battle(self, surface, heads):
        """Bubbles over people on the battle screen. heads: {speaker id: (x, y)}, the top
        of each one's sprite. Above the head when it fits; otherwise beside it, to the right."""
        for speaker, (x, y) in heads.items():
            if speaker not in self.items:
                continue
            image, color = self.items[speaker][:2]
            x, y = round(x), round(y)
            rect = image.get_rect(midbottom=(x, y - self.TAIL))
            covers = any(abs(ox - x) < rect.width / 2 + 30 and rect.top < oy + 110 and rect.bottom > oy
                         for other, (ox, oy) in heads.items() if other != speaker)   # (a teammate above)
            if rect.top >= 4 and not covers:
                rect.x = max(rect.x, 4)
                tip_x = min(max(x, rect.x + 10), rect.right - 10)
                pygame.draw.polygon(surface, color, [(tip_x - 7, rect.bottom - 1), (tip_x + 7, rect.bottom - 1),
                                                     (x, y)])
            else:
                rect.midleft = (x + 44, y + 24)
                rect.top = max(rect.top, 4)
                tip_y = min(max(y + 24, rect.top + 10), rect.bottom - 10)
                pygame.draw.polygon(surface, color, [(rect.left + 1, tip_y - 7), (rect.left + 1, tip_y + 7),
                                                     (x + 26, y + 24)])
            image, shown_rect, _tail = self._shown(self.items[speaker], rect)   # (19d fix 1)
            surface.blit(image, shown_rect)

    def _render(self, text, style, icon):
        color, border = self.STYLES.get(style, self.STYLES["say"])
        lines = wrap_text(self.small, text, self.MAX_WIDTH)
        if len(lines) > self.MAX_LINES:
            lines = lines[:self.MAX_LINES]
            lines[-1] = fit_text(self.small, lines[-1] + " ...", self.MAX_WIDTH)
        line_h = self.small.get_height()
        icon = _fit(icon, self.ICON) if icon is not None else None
        icon_w: Any = self.ICON + self.PAD if icon is not None else 0
        text_w: Any = max(self.small.size(line)[0] for line in lines)
        w = 2 * self.PAD + icon_w + text_w
        h = 2 * self.PAD + max(line_h * len(lines), self.ICON if icon is not None else 0)
        image = pygame.Surface((w, h))
        image.fill((0, 0, 0))
        pygame.draw.rect(image, color, image.get_rect(), width=border)
        if icon is not None:
            image.blit(icon, icon.get_rect(center=(self.PAD + self.ICON // 2, self.PAD + self.ICON // 2)))
        for row, line in enumerate(lines):
            image.blit(self.small.render(line, True, color if style != "say" else WHITE),
                       (self.PAD + icon_w, self.PAD + row * line_h))
        return image


class ChatBoxes:
    """Deltarune-style boxes for "*" lines, one after another. They type out with the
    speaker's portrait and voice, stay HOLD seconds, and move on by themselves; they never
    take keys. A small "2 more" shows how many are waiting. While paused (a battle
    using its text box for something else), they wait, and the one cut off finishes later."""

    HOLD = 3.0          # seconds a finished box stays

    def __init__(self, font_obj, small_font, panel, screen_size):
        self.box = TextBox(font_obj, panel, screen_size)
        self.small = small_font
        self.queue = collections.deque(maxlen=8)
        self.current = None
        self.held = 0.0
        self.paused = False

    def add(self, name, text, face, voice):
        self.queue.append((name, text, face, voice))

    def clear(self):
        self.queue.clear()
        self.box.close()
        self.current = None

    @property
    def waiting(self):
        """How many boxes are queued after the one showing."""
        return len(self.queue)

    def update(self, dt, on_top):
        if self.paused:
            return
        if self.current is None:
            if not self.queue:
                return
            self.current = self.queue.popleft()
            _name, text, face, voice = self.current
            self.box.say(text.replace("[", "[["), face=face, voice=voice, top=on_top())  # no markup
            self.held = 0.0
        self.box.update(dt)
        if self.box.typing:
            return
        self.held += dt
        if self.held < self.HOLD:
            return
        if self.box.chunk < len(self.box.chunks) - 1:
            self.box.confirm()   # the next part of a long line
            self.held = 0.0
        else:
            self.box.close()
            self.current = None

    def draw(self, surface, tag_inside=False):
        """tag_inside: the speaker's name goes inside the box's top right corner (in a
        battle, where the commands sit just above the box)."""
        if self.paused or self.current is None or not self.box.active:
            return
        self.box.draw(surface)
        tag = self.small.render(self.current[0], True, YELLOW if tag_inside else WHITE)
        rect = self.box.rect
        if tag_inside:
            surface.blit(tag, tag.get_rect(topright=(rect.right - 24, rect.top + 6)))
        else:
            top = rect.top - tag.get_height() - 14 if rect is self.box.bottom_rect else rect.bottom + 6
            box = pygame.Rect(rect.x + 28, top, tag.get_width() + 20, tag.get_height() + 8)
            pygame.draw.rect(surface, (0, 0, 0), box)
            pygame.draw.rect(surface, WHITE, box, width=2)
            surface.blit(tag, tag.get_rect(center=box.center))
        if self.queue:
            more = self.small.render(f"{len(self.queue)} more", True, GREY)
            surface.blit(more, more.get_rect(bottomright=(rect.right - 60, rect.bottom - 12)))


class _Entry:
    __slots__ = ("text", "color", "clock", "divider", "away", "rows")

    def __init__(self, text, color, clock="", divider=False, away=False):
        self.text, self.color, self.clock, self.divider, self.away = text, color, clock, divider, away
        self.rows = []


class ChatLog:
    """The chat log: a panel on the right with IC, OOC and System tabs, the last KEEP
    lines of each, scrolled with the mouse wheel or PageUp / PageDown."""

    KEEP = 500
    WIDTH = 460
    TAB_HEIGHT = 40

    def __init__(self, small_font, screen_size):
        self.small = small_font
        w, h = screen_size
        self.rect = pygame.Rect(w - 16 - self.WIDTH, 16, self.WIDTH, h - 16 - 96)
        self.area = pygame.Rect(self.rect.x + 12, self.rect.y + self.TAB_HEIGHT + 8,
                                self.rect.width - 24, self.rect.height - self.TAB_HEIGHT - 16)
        self.line_h = small_font.get_height() + 2
        self.indent = small_font.size("00:00  ")[0]   # the time, then the text (wrapped under it)
        self._rendered = {}      # (text, colour) -> Surface, for the lines in view
        self.entries = {tab: collections.deque(maxlen=self.KEEP) for tab in TABS}
        self.unread = dict.fromkeys(TABS, 0)
        self.tab = "IC"
        self.visible = False
        self.scroll = 0          # rows scrolled up from the newest
        self.away = False
        self.away_tabs = set()   # tabs that got a "new since you left" marker
        self.missed = 0
        self.file = None
        self.tab_rects = {}
        self._place_tabs()

    def _label(self, tab):
        count = self.unread[tab]
        return f"{tab} ({count})" if count and tab != self.tab else tab

    def _place_tabs(self):
        x = self.rect.x + 12
        for tab in TABS:
            width = self.small.size(self._label(tab))[0] + 12
            self.tab_rects[tab] = pygame.Rect(x, self.rect.y + 6, width, self.TAB_HEIGHT - 8)
            x += width + 20

    # --- Lines ---

    def add(self, tab, text, color=WHITE, stamp=None, unread=True, divider=False, more=False):
        """A line for a tab. stamp: when it was said (time.time()); more: it carries on the
        line before (no time shown); divider: a marker across the log."""
        if self.away and not divider:
            if tab not in self.away_tabs:
                self.away_tabs.add(tab)
                self._append(tab, _Entry("new since you left", MARKER_COLOR, divider=True, away=True))
            self.missed += 1
        clock = time.strftime("%H:%M", time.localtime(stamp if stamp is not None else time.time()))
        self._append(tab, _Entry(text, color, "" if divider or more else clock, divider))
        if unread and not divider and not (self.visible and self.tab == tab):
            self.unread[tab] += 1
        if self.file is not None and not divider:
            try:
                self.file.write(f"[{time.strftime('%Y-%m-%d')} {clock}] [{tab}] {text}\n")
                self.file.flush()
            except (OSError, ValueError) as err:
                print(f"[chat] stopped saving the chat log: {err}")
                self.stop_saving()

    def _append(self, tab, entry):
        entry.rows = self._rows(entry)
        if self.scroll and self.visible and self.tab == tab:
            self.scroll += len(entry.rows)   # reading older lines: stay where you are
        self.entries[tab].append(entry)

    def _rows(self, entry):
        """The entry's text, wrapped to the panel (only the lines in view are drawn)."""
        if entry.divider:
            return [entry.text]
        return wrap_text(self.small, entry.text, self.area.width - self.indent)

    def _text(self, text, color):
        key = (text, color)
        if key not in self._rendered:
            if len(self._rendered) > 400:
                self._rendered = {}
            self._rendered[key] = self.small.render(text, True, color)
        return self._rendered[key]

    def _draw_row(self, surface, entry, index, y):
        x, width = self.area.x, self.area.width
        if entry.divider:   # ---- new since you left ----
            label = self._text(entry.text, entry.color)
            surface.blit(label, label.get_rect(center=(x + width // 2, y + self.line_h // 2)))
            gap = label.get_width() // 2 + 10
            middle = y + self.line_h // 2
            surface.fill(entry.color, (x, middle, max(0, width // 2 - gap), 2))
            surface.fill(entry.color, (x + width // 2 + gap, middle, max(0, width // 2 - gap), 2))
            return
        if index == 0 and entry.clock:
            surface.blit(self._text(entry.clock, DISABLED), (x, y))
        surface.blit(self._text(entry.rows[index], entry.color), (x + self.indent, y))

    def clear(self):
        for tab in TABS:
            self.entries[tab].clear()
            self.unread[tab] = 0
        self.visible = False
        self.scroll = 0
        self.away, self.away_tabs, self.missed = False, set(), 0

    def set_away(self, away):
        """Mark where you left (old markers go). Coming back returns how many lines came."""
        if away:
            for tab in TABS:
                kept = [e for e in self.entries[tab] if not e.away]
                self.entries[tab] = collections.deque(kept, maxlen=self.KEEP)
            self.away, self.away_tabs, self.missed = True, set(), 0
            return 0
        self.away = False
        return self.missed

    # --- Saving to UserData/chatlogs ---

    def start_saving(self, server_name):
        """Returns None, or why it can't."""
        if self.file is not None:
            return None
        folder = USER_DIR / "chatlogs"
        safe = re.sub(r"[^A-Za-z0-9 _-]", "_", server_name).strip()[:40] or "server"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            self.file = open(folder / f"{time.strftime('%Y-%m-%d')} {safe}.txt", "a", encoding="utf-8")
            self.file.write(f"--- {time.strftime('%Y-%m-%d %H:%M')}: {server_name} ---\n")
            self.file.flush()
        except OSError as err:
            self.file = None
            return str(err)
        return None

    def stop_saving(self):
        if self.file is not None:
            try:
                self.file.close()
            except OSError:
                pass
            self.file = None

    # --- Showing ---

    def toggle(self):
        if self.visible:
            self.visible = False
        else:
            self.open(self.tab)

    def open(self, tab):
        self.visible = True
        self.tab = tab
        self.scroll = 0
        self.unread[tab] = 0

    def handle_event(self, evt):
        if not self.visible:
            return False
        if evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1 and self.rect.collidepoint(evt.pos):
            self._place_tabs()
            for tab, rect in self.tab_rects.items():
                if rect.collidepoint(evt.pos) and tab != self.tab:
                    self.open(tab)
                    play_sound("click")
            return True
        if evt.type == pygame.MOUSEWHEEL and self.rect.collidepoint(pygame.mouse.get_pos()):
            self._scroll_by(evt.y * 3)
            return True
        if evt.type == pygame.KEYDOWN and evt.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            page = max(1, self.area.height // self.line_h - 2)
            self._scroll_by(page if evt.key == pygame.K_PAGEUP else -page)
            return True
        return False

    def _scroll_by(self, rows):
        total = sum(len(e.rows) for e in self.entries[self.tab])
        most = max(0, total - self.area.height // self.line_h)
        self.scroll = min(max(0, self.scroll + rows), most)

    def draw(self, surface):
        if not self.visible:
            return
        _shade(surface, self.rect, 215)
        pygame.draw.rect(surface, WHITE, self.rect, width=2)
        self._place_tabs()
        for tab, rect in self.tab_rects.items():
            color = YELLOW if tab == self.tab else (OOC_COLOR if self.unread[tab] else GREY)
            text = self.small.render(self._label(tab), True, color)
            surface.blit(text, text.get_rect(midleft=(rect.x + 6, rect.centery)))
            if tab == self.tab:
                surface.fill(YELLOW, (rect.x + 6, rect.bottom - 3, text.get_width(), 2))
        close = self.small.render("L hides", True, DISABLED)
        surface.blit(close, close.get_rect(midright=(self.rect.right - 14, self.rect.y + self.TAB_HEIGHT // 2 + 2)))
        surface.fill(DISABLED, (self.rect.x + 2, self.rect.y + self.TAB_HEIGHT, self.rect.width - 4, 2))

        rows_fit = self.area.height // self.line_h
        rows = []           # (entry, line number), newest first
        skip = self.scroll
        for entry in reversed(self.entries[self.tab]):
            for index in reversed(range(len(entry.rows))):
                if skip:
                    skip -= 1
                    continue
                rows.append((entry, index))
            if len(rows) >= rows_fit:
                break
        rows = rows[:rows_fit]
        if not rows and not self.scroll:
            empty = self.small.render("Nothing here yet.", True, DISABLED)
            surface.blit(empty, empty.get_rect(center=self.area.center))
        y = self.area.bottom - len(rows) * self.line_h
        for entry, index in reversed(rows):
            self._draw_row(surface, entry, index, y)
            y += self.line_h
        if self.scroll:
            more = self.small.render("newer lines below  (PageDown)", True, YELLOW)
            box = more.get_rect(midbottom=(self.area.centerx, self.rect.bottom - 6)).inflate(12, 4)
            pygame.draw.rect(surface, (0, 0, 0), box)
            surface.blit(more, more.get_rect(center=box.center))


# --- Helpers ---

def _face(faces, name):
    """The face for an expression of a portraits.PortraitSet (None if there isn't one)."""
    if faces is None:
        return None
    try:
        return faces.surface(faces.pick(name))
    except (pygame.error, OSError):
        return None


def _fit(image, size):
    """An image scaled to fit a size x size square (whole-number steps up, to stay sharp)."""
    w, h = image.get_size()
    factor = min(size // max(w, 1), size // max(h, 1))
    if factor >= 1:
        return pygame.transform.scale(image, (w * factor, h * factor)) if factor > 1 else image
    scale = min(size / w, size / h)
    return pygame.transform.scale(image, (max(1, int(w * scale)), max(1, int(h * scale))))


def _shade(surface, rect, alpha):
    """A see-through black panel."""
    shade = pygame.Surface(rect.size)
    shade.fill((0, 0, 0))
    shade.set_alpha(alpha)
    surface.blit(shade, rect)


def _drawable(font_obj, ch):
    if not ch.isprintable():
        return False
    metrics = font_obj.metrics(ch)
    return bool(metrics) and metrics[0] is not None


def _list(value):
    return value if isinstance(value, list) else []
