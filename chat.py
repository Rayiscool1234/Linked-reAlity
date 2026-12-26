"""Chat on a server (step 11b): who hears what players say, and the commands they type.

    chat = ChatService(server)          # server.py makes one
    chat.on_chat(player, message)        # {"t": "chat", "text", "ooc", "face"} from a player
    chat.joined(player);  chat.left(player)

The game sends each line as it was typed; everything is decided here:
    text                 IC, said aloud: heard within SAY_TILES tiles, in the same room
    * text               the same, shown to those nearby as a Deltarune-style box
    ((text))             OOC: everyone on the server sees it, in the chat log only
    (the game's Tab key sends lines as OOC too: "ooc": true)
    /me action           an IC action, nearby ("Kris waves")
    /shout text          IC, heard by everyone in the room
    /whisper Name text   only Name hears it, and they must be nearby; others nearby see
                         that a whisper happened (/w for short)
    /ooc text            OOC, whichever mode the game is in
    /msg Name text       a private OOC message, anywhere on the server (/pm); /reply text
                         (/r) answers the last one you got
    /roll [2d6+1]        dice rolled by the server, seen nearby (a d20 if you don't say)
    /flip                a coin, flipped by the server, seen nearby
    /afk [reason]        you're away (shown in /who and the Players screen) until you
                         move or chat; /who lists who's on
    /p text              (20a) to your party only (parties.py: /party, /follow)
    /help                the commands you can use
    //text               a line that starts with "/" but isn't a command
Lines can be up to MAX_CHAT characters, and each player can send RATE_COUNT every
RATE_SECONDS. Nobody can chat until they've agreed to the server's rules, nor while
muted (moderation.py adds the staff commands and /report).

What players get: chat {kind, from {id, name}, text, time, ...}
    kind say, shout, me    IC; also face (an expression of their portraits), portraits
                           (that set's fingerprint) and voice {name, fp}; box: true for "*"
    kind whisper           also to {id, name}; only the two of them get it
    kind whispered         someone nearby whispered to `to` (no text)
    kind roll              a /roll or /flip; text is the result ("rolls 2d6: 3 + 4 = 7")
    kind ooc               everyone
    kind msg               a private message; also to {id, name}
    kind party             (20a) to their party only
    kind system            from the server; reply: true when it answers what you typed,
                           staff: true for staff news (reports, other staff's actions)
from also carries role (owner, admin, moderator) for staff.
After the welcome: chat_history {lines}, the last OOC_HISTORY OOC lines.

Commands are one table (`add`); Command.allowed(player) decides who may use one, and
`talk` whether it counts as talking (a mute stops it). `recent` keeps the last lines of
every kind (whispers too), with who sent and got each, for reports (lines_for).
"""
import collections
import math
import re
import secrets
import time
from typing import Any

from characters import clean_text

MAX_CHAT = 300           # characters in one line
RATE_COUNT = 5           # lines per RATE_SECONDS, per player
RATE_SECONDS = 5.0
OOC_HISTORY = 30         # OOC lines a joining player is shown
RECENT = 200             # lines of every kind kept (for reports, step 12)
SAY_TILES = 8            # how far "say" carries, in tiles of the room


class Command:
    def __init__(self, name, run, usage, summary, aliases=(), allowed=None, talk=True):
        """run(player, rest_of_the_line, face). allowed(player) -> may they use it
        (None: everyone). talk: it says something to others (muted players can't)."""
        self.name, self.run, self.usage, self.summary = name, run, usage, summary
        self.aliases = tuple(aliases)
        self.allowed = allowed or (lambda player: True)
        self.talk = talk


class ChatService:
    def __init__(self, server):
        self.server = server
        self.history = collections.deque(maxlen=OOC_HISTORY)
        self.recent = collections.deque(maxlen=RECENT)
        self.commands = {}
        self.speaking: Any = None   # (20b) the companionrelay.Acted a line is said as, while it's read
        self.order = []
        for command in (
                Command("me", self._me, "/me action", "an action those near you see"),
                Command("shout", self._shout, "/shout text", "everyone in the room hears it"),
                Command("whisper", self._whisper, "/whisper Name text",
                        "only Name hears it (they must be close); /w for short", aliases=("w",)),
                Command("ooc", self._ooc_command, "/ooc text", "out of character, to everyone"),
                Command("msg", self._msg, "/msg Name text", "a private message, anywhere; /pm too",
                        aliases=("pm", "tell")),
                Command("reply", self._reply, "/reply text", "answer your last private message; /r too",
                        aliases=("r",)),
                Command("roll", self._roll, "/roll [2d6+1]", "roll dice, seen by those near you",
                        aliases=("dice",)),
                Command("flip", self._flip, "/flip", "flip a coin, seen by those near you"),
                Command("afk", self._afk, "/afk [reason]", "say you're away (until you move or chat)",
                        talk=False),
                Command("who", self._who, "/who", "who's on, and where", talk=False),
                Command("help", self._help, "/help", "this list", talk=False)):
            self.add(command)

    def add(self, command):
        self.order.append(command)
        for name in (command.name,) + command.aliases:
            self.commands[name] = command

    # --- From players ---

    def on_chat(self, player, message):
        """A line typed into someone's chat box. (20b) "as": the companion they say it as."""
        self.speaking = self.server.companions.acted(player, message.get("as"))
        try:
            return self._on_chat(player, message)
        finally:
            self.speaking = None

    def _on_chat(self, player, message):
        now = time.monotonic()
        player.chat_times = [t for t in player.chat_times if now - t < RATE_SECONDS]
        if len(player.chat_times) >= RATE_COUNT:
            self.reply(player, f"Slow down: you can send {RATE_COUNT} messages every "
                       f"{RATE_SECONDS:g} seconds.")
            return None
        raw = message.get("text")
        if not isinstance(raw, str):
            return None
        player.chat_times.append(now)
        text = " ".join(clean_text(raw, MAX_CHAT * 4).split())
        if len(text) > MAX_CHAT:
            self.reply(player, f"That's too long ({len(text)} characters; the most is {MAX_CHAT}).")
            return None
        if not text:
            return None
        if not player.agreed:
            self.reply(player, "Agree to the server's rules first.")
            return None
        face = message.get("face")
        face = face if player.portraits and face in player.portraits["faces"] else None
        command: Any
        command, rest = None, ""
        if text.startswith("/") and not text.startswith("//"):
            name, _, rest = text[1:].partition(" ")
            command = self.commands.get(name.lower())
            if command is None or not command.allowed(player):
                self.reply(player, f"There's no command /{name[:20]}. Type /help to see them "
                           "(poses like /sit are in the E menu, if your look has them).")
                return None
        if command is None or command.talk:
            muted = self.server.mod.mute_note(player)
            if muted:
                self.reply(player, muted)
                return None
            if player.afk is not None:
                self.back(player)
        if command is not None:
            return command.run(player, rest.strip(), face)
        if text.startswith("//"):
            text = text[1:]
        ooc = message.get("ooc") is True
        if text.startswith("(("):
            ooc, text = True, text[2:].removesuffix("))").strip()
        if not text:
            return None
        if ooc:
            self._ooc(player, text)
        else:
            self._say(player, text, face, "say")
        return None

    # --- Kinds of line ---

    def _say(self, player, text, face, kind: Any):
        box = text.startswith("*")
        if box:
            text = text[1:].strip()
            if not text:
                return
            text = "* " + text
        hearers = self.in_room(player) if kind == "shout" else self.near(player)
        self.send_to(self.line(kind, player, text=text, box=box or None, **self._ic(player, face)), hearers)
        self._log(f"{self._speaker(player)}{' shouts' if kind == 'shout' else ''}: {text}")

    def _me(self, player, rest, face):
        if not rest:
            self.reply(player, "Type /me and then what you do, like /me waves.")
            return
        self.send_to(self.line("me", player, text=rest, **self._ic(player, face)), self.near(player))
        self._log(f"* {self._speaker(player)} {rest}")

    def _shout(self, player, rest, face):
        if not rest:
            self.reply(player, "Type /shout and then what to shout.")
            return
        self._say(player, rest, face, "shout")

    def _whisper(self, player, rest, face):
        if not rest:
            self.reply(player, "Type /whisper, their name, then what to whisper.")
            return
        lowered = rest.lower()
        named = [p for p in self._joined() if p is not player
                 and (lowered == p.name.lower() or lowered.startswith(p.name.lower() + " "))]
        if not named:
            if lowered == player.name.lower() or lowered.startswith(player.name.lower() + " "):
                self.reply(player, "You can't whisper to yourself.")
                return
            self.reply(player, "No one here goes by that name. Type /whisper, their name, "
                               "then what to whisper.")
            return
        longest = max(len(p.name) for p in named)
        named = [p for p in named if len(p.name) == longest]
        text = rest[longest:].strip()
        if not text:
            self.reply(player, f"What do you want to whisper to {named[0].name}?")
            return
        near = self.near(player)
        close = [p for p in named if p in near]
        if not close:
            self.reply(player, f"{named[0].name} isn't close enough to whisper to.")
            return
        target = min(close, key=lambda p: _distance(player, p))
        to = {"id": target.id, "name": target.name}
        self.send_to(self.line("whisper", player, to=to, text=text, **self._ic(player, face)), [player, target])
        self.send_to(self.line("whispered", player, to=to),
                     [p for p in near if p is not player and p is not target])
        self._log(f"{player.name} whispers to {target.name}")

    def _ooc_command(self, player, rest, _face):
        if not rest:
            self.reply(player, "Type /ooc and then what to say.")
            return
        self._ooc(player, rest.removeprefix("((").removesuffix("))").strip() or rest)

    def _ooc(self, player, text):
        line = self.line("ooc", player, text=text)
        self.history.append(line)
        self.send_to(line, self._joined())
        self._log(f"(OOC) {player.name}: {text}")

    def _msg(self, player, rest, _face):
        if not rest:
            self.reply(player, "Type /msg, their name, then your message.")
            return
        target, text = self.named(player, rest, self._joined())
        if target is None:
            self.reply(player, "No one on the server goes by that name.")
            return
        if not text:
            self.reply(player, f"What do you want to tell {target.name}?")
            return
        self._private(player, target, text)

    def _reply(self, player, rest, _face):
        if not rest:
            self.reply(player, "Type /reply and then your answer.")
            return
        target: Any = next((p for p in self._joined() if p.player_id == player.last_msg_from), None)
        if target is None:
            self.reply(player, "No one has sent you a private message (or they've left).")
            return
        self._private(player, target, rest)

    def _private(self, player, target, text):
        if target is player:
            self.reply(player, "That's you.")
            return
        target.last_msg_from = player.player_id
        self.send_to(self.line("msg", player, to={"id": target.id, "name": target.name}, text=text),
                     [player, target])
        self._log(f"{player.name} messages {target.name}")

    def _roll(self, player, rest, _face):
        match = re.fullmatch(r"(\d{0,2})d(\d{1,4})\s*([+-]\s*\d{1,4})?", rest.replace(" ", "").lower() or "d20")
        if rest.strip().isdigit():
            match = re.fullmatch(r"(\d{0,2})d(\d{1,4})\s*([+-]\s*\d{1,4})?", f"d{rest.strip()}")
        count = int(match.group(1) or 1) if match else 0
        sides = int(match.group(2)) if match else 0
        if not match or not 1 <= count <= 20 or not 2 <= sides <= 1000:
            self.reply(player, "Roll like this: /roll, /roll d20, /roll 2d6 or /roll 1d8+2 "
                               "(up to 20 dice of up to 1000 sides).")
            return
        bonus = int(match.group(3).replace(" ", "")) if match.group(3) else 0
        dice = [secrets.randbelow(sides) + 1 for _ in range(count)]
        total = sum(dice) + bonus
        shown = " + ".join(map(str, dice)) + (f" {'+' if bonus > 0 else '-'} {abs(bonus)}" if bonus else "")
        name = f"{count}d{sides}" + (f"{bonus:+d}" if bonus else "")
        text = f"rolls {name}: {total}" if count == 1 and not bonus else f"rolls {name}: {shown} = {total}"
        self.send_to(self.line("roll", player, text=text), self.near(player))
        self._log(f"{player.name} {text}")

    def _flip(self, player, _rest, _face):
        text = f"flips a coin: {'heads' if secrets.randbelow(2) else 'tails'}"
        self.send_to(self.line("roll", player, text=text), self.near(player))
        self._log(f"{player.name} {text}")

    def _afk(self, player, rest, _face):
        if player.afk is not None:
            self.back(player)
            return
        player.afk = rest[:60]
        note = f"{player.name} is away" + (f": {player.afk}" if player.afk else ".")
        self.send_to(self.line("system", text=note), self.in_room(player))
        self.server.send_roster()

    def back(self, player):
        """An AFK player moved or chatted: they're back."""
        if player.afk is None:
            return
        player.afk = None
        self.send_to(self.line("system", text=f"{player.name} is back."), self.in_room(player))
        self.server.send_roster()

    def _who(self, player, _rest, _face):
        everyone = sorted(self._joined(), key=lambda q: q.name.lower())
        lines = []
        for p in everyone:
            role = self.server.mod.role(p)
            bits = [p.room or "joining"] + ([role] if role else [])
            if p.afk is not None:
                bits.append(f"away{': ' + p.afk if p.afk else ''}")
            lines.append(f"{p.name} ({', '.join(bits)})")
        self.reply(player, "\n".join([f"{len(everyone)} on {self.server.name}:"] + lines))

    def _help(self, player, _rest, _face):
        lines = [f"{c.usage} - {c.summary}" for c in self.order if c.allowed(player)]
        self.reply(player, "\n".join(
            ["Commands:"] + lines
            + ["Just type to talk to those near you; start with * for a dialogue box.",
               "Tab switches IC and OOC; ((text)) is OOC too. E opens your poses (or type /sit)."]),
            help=True)

    # --- Server messages ---

    def tell(self, player, text):
        """(17c fix 1) A line from the server to one player, not answering anything."""
        self.send_to(self.line("system", text=text), [player])

    def reply(self, player, text, **extra):
        """A message from the server to one player, answering what they typed."""
        self.send_to(self.line("system", text=text, reply=True, **extra), [player])

    def announce(self, text, skip=None):
        """A message from the server to everyone (except `skip`)."""
        self.send_to(self.line("system", text=text), [p for p in self._joined() if p is not skip])

    def joined(self, player):
        """Someone finished joining: catch them up, and tell the others."""
        if self.history:
            player.conn.send({"t": "chat_history", "lines": list(self.history)})
        self.announce(f"{player.name} joined.", skip=player)

    def left(self, player):
        self.announce(f"{player.name} left.", skip=player)

    # --- Helpers ---

    def line(self, kind, player=None, **fields):
        line: Any = {"t": "chat", "kind": kind, "time": round(time.time(), 1)}
        if player is not None:
            line["from"] = {"id": player.id, "name": player.name}
            role = self.server.mod.role(player)
            if role:
                line["from"]["role"] = role
            if self.speaking is not None and kind in ("say", "shout", "me"):   # (20b)
                line["from"].update(name=self.speaking.name, by=player.name)
                line["companion"] = [self.speaking.owner.id, self.speaking.who.id]
        line.update({k: v for k, v in fields.items() if v is not None})
        return line

    @staticmethod
    def named(player, rest, players):
        """(the player whose name `rest` starts with, the rest) - the longest name wins,
        and the speaker's own name only if no one else's fits."""
        lowered = rest.lower()
        named = [p for p in players if lowered == p.name.lower() or lowered.startswith(p.name.lower() + " ")]
        if not named:
            return None, rest
        longest = max(len(p.name) for p in named)
        best = [p for p in named if len(p.name) == longest]
        target = next((p for p in best if p is not player), best[0])
        return target, rest[longest:].strip()

    def lines_for(self, reporter, target, count):
        """The last `count` chat lines the reporter saw or the target sent (player ids), as
        text, for a report."""
        out: list = []
        for entry in reversed(self.recent):
            if entry["line"]["kind"] == "system":
                continue   # (the server's own notes say nothing about what happened)
            if entry["from"] == target or reporter in entry["to"]:
                line = entry["line"]
                who = (line.get("from") or {}).get("name", "server")
                if (line.get("from") or {}).get("by"):   # (20b: as a companion)
                    who = f"{line['from']['by']} as {who}"
                to: Any = (line.get("to") or {}).get("name")
                text = line.get("text", "")
                out.append(f"{time.strftime('%H:%M:%S', time.localtime(line['time']))} [{line['kind']}] "
                           f"{who}{' to ' + to if to else ''}: {text}")
                if len(out) >= count:
                    break
        return list(reversed(out))

    def _speaker(self, player):
        return player.name if self.speaking is None else f"{player.name} as {self.speaking.name}"

    def _ic(self, player, face) -> dict:
        """What an IC line carries about the speaker: their face, portraits and voice."""
        if self.speaking is not None:   # (20b: a companion's face and voice are the world's)
            voice: str = self.speaking.who.voice
            if voice.startswith("~"):   # (20c: one a player made)
                return {"voice": {"name": "default", "fp": voice[1:]}}
            return {"voice": {"name": voice, "fp": None}}
        extra = {"voice": {"name": player.voice, "fp": player.voice_fp}}
        if player.portraits:
            extra["portraits"] = player.portraits["fp"]
            if face:
                extra["face"] = face
        return extra

    def send_to(self, line, players):
        sender = next((p.player_id for p in self._joined() if p.id == (line.get("from") or {}).get("id")), None)
        self.recent.append({"line": line, "from": sender, "to": {p.player_id for p in players}})
        for player in players:
            if player.status == "joined" and not player.conn.closed:
                player.conn.send(line)

    def _joined(self):
        return [p for p in self.server.players.values() if p.status == "joined"]

    def in_room(self, player):
        """Everyone in the speaker's room who has agreed to the rules (and the speaker)."""
        if player.room is None:
            return [player]
        return [p for p in self._joined() if p.room == player.room and (p.agreed or p is player)]

    def near(self, player):
        """Those in the room close enough to hear the speaker talk."""
        room: Any = self.server.rooms.get(player.room) if player.room else None
        reach = SAY_TILES * (room.tile if room is not None else 20)
        speaker = player if self.speaking is None else self.speaking   # (20b)
        return [p for p in self.in_room(player) if p is player or _distance(speaker, p) <= reach]

    def _log(self, text):
        try:
            self.server.log(f"[chat] {text}")
        except (UnicodeError, OSError):   # a console that can't show some characters
            self.server.log(f"[chat] {text.encode('ascii', 'replace').decode('ascii')}")


def _distance(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)
