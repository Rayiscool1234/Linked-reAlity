"""Staff and moderation on a server (step 12): roles, mutes, kicks, bans, reports and the
admin log, and the commands that go with them.

    mod = Moderation(server, data_folder, owner=host_player_id)
    mod.refusal(player)        # on joining: why they can't come in (a ban), or None
    mod.role(player);  mod.can(player, "kick");  mod.permissions(player)
    mod.mute_note(player)      # why they can't chat (a mute), or None
    mod.on_message(player, m)  # {"t": "mod", "action": ...} from the game's Players screen

Roles go by identity key (the player id; Settings > Copy my player ID shows yours):
    owner      everything. Whoever hosts a game from the game; on a dedicated server, the
               player ids listed under "owner" in staff.json
    admin      everything but making or removing admins: mute, kick, ban and unban, the
               reports and admin log, the Rules screen, making or removing moderators
    moderator  mute, kick, the reports and the admin log
Staff only act on players below them (a moderator can't kick an admin), never on
themselves. A kick can go without a reason (the game warns first, and the admin log says
"no reason given"); a ban always needs one. Every staff action goes in the admin log,
which all staff can read, and online staff are told at once.

Kept in the server's data folder (plain JSON, fine to read, or edit while it's stopped):
    staff.json      {"owner": ["<player id>", ...], "staff": {"<player id>": {"role", "name"}}}
    bans.json       {"<player id>": {"name", "reason", "by", "by_name", "at", "until"}}
    mutes.json      the same, for mutes ("until": null means until lifted / for good)
    seen.json       {"<player id>": {"name", "at"}}: who has played here, so staff can ban,
                    unban or change the role of someone who isn't on right now, by name
    adminlog.jsonl  one line per staff action
    reports.jsonl   one line per report, with the chat lines around it
"""
import json
import re
import time
from pathlib import Path
from typing import Any

from characters import clean_text
from chat import Command
from saves import read_json, write_json_atomic

ROLES = ("owner", "admin", "moderator")
RANK = {"owner": 3, "admin": 2, "moderator": 1, None: 0}
ROLE_NAMES = {"owner": "Owner", "admin": "Admin", "moderator": "Moderator"}
PERMISSIONS = {
    "owner": {"mute", "kick", "ban", "reports", "adminlog", "rules", "moderators", "admins"},
    "admin": {"mute", "kick", "ban", "reports", "adminlog", "rules", "moderators"},
    "moderator": {"mute", "kick", "reports", "adminlog"},
}
MUTE_TIMES = {"10m": 600, "1h": 3600, "lifted": None}          # what the Players screen offers
BAN_TIMES = {"1h": 3600, "1d": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "permanent": None}
FOREVER = ("forever", "permanent", "perm", "lifted", "never")
MAX_REASON = 200
REPORT_LINES = 20         # chat lines kept with a report
REPORTS_PER_MINUTE = 3
KICK_CONFIRM = 30.0       # seconds to repeat a kick without a reason
MAX_SEEN = 5000
MAX_LOG_BYTES = 2 * 1024 * 1024
SHOWN_KNOWN = 60         # (19f.3) the last players who were here, for the People tab
SHOWN_LOG = 100           # admin log lines staff are sent
SHOWN_REPORTS = 30
_PID = re.compile(r"[0-9a-f]{24}")
_DURATION = re.compile(r"(\d{1,4})(m|min|mins|h|hr|hrs|d|day|days)")


class Target:
    """Who a staff action is about: a player id and name, and the Player if they're on."""

    def __init__(self, pid, name, player=None):
        self.pid, self.name, self.player = pid, name or "?", player


class Moderation:
    def __init__(self, server, folder, owner=None):
        """owner: the host's player id (a game hosted from the game), or None."""
        self.server = server
        self.folder = Path(folder)
        staff = self._read("staff.json")
        self.file_owners = [p for p in _list(staff.get("owner")) if isinstance(p, str) and _PID.fullmatch(p)]
        self.owners = set(self.file_owners) | ({owner} if owner else set())
        self.staff = {}
        listed: Any = staff.get("staff") if isinstance(staff.get("staff"), dict) else {}
        for pid, entry in listed.items():
            if _PID.fullmatch(str(pid)) and isinstance(entry, dict) and entry.get("role") in ("admin", "moderator"):
                self.staff[pid] = {"role": entry["role"], "name": clean_text(entry.get("name") or "", 20)}
        if not (self.folder / "staff.json").exists():
            self._save_staff()   # an empty one to fill in, for a dedicated server's owner
        self.bans = self._entries("bans.json")
        self.mutes = self._entries("mutes.json")
        self.seen = {pid: e for pid, e in self._read("seen.json").items()
                     if _PID.fullmatch(str(pid)) and isinstance(e, dict) and isinstance(e.get("name"), str)}
        self.report_times = {}    # player id -> times of their recent reports
        self.pending_kicks = {}   # (staff id, target id) -> when a reasonless kick was asked for
        for command in self._commands():
            server.chat.add(command)

    # --- Roles ---

    def role(self, who) -> Any:
        pid = who if isinstance(who, str) else who.player_id
        if pid in self.owners:
            return "owner"
        entry: Any = self.staff.get(pid)
        return entry["role"] if entry else None

    def can(self, who, permission):
        return permission in PERMISSIONS.get(self.role(who), ())

    def permissions(self, who):
        return sorted(PERMISSIONS.get(self.role(who), ()))

    # --- Joining and chatting ---

    def refusal(self, player):
        """Why this player can't join (they're banned), or None. Notes that they came."""
        self.seen[player.player_id] = {"name": player.name, "at": round(time.time())}
        if len(self.seen) > MAX_SEEN:
            for pid in sorted(self.seen, key=lambda p: self.seen[p]["at"])[:len(self.seen) - MAX_SEEN]:
                del self.seen[pid]
        self._write("seen.json", self.seen)
        entry: Any = self.staff.get(player.player_id)
        if entry and entry["name"] != player.name:
            entry["name"] = player.name
            self._save_staff()
        ban = self._active(self.bans, "bans.json", player.player_id)
        if ban is None or player.player_id in self.owners:
            return None
        return (f"You're banned from this server {_how_long(ban['until'], 'for good')}. "
                f"Reason: {ban['reason']}")

    def ban_note(self, player):
        """(17a) Why this player can't have anything from the server (they're banned), or None,
        without noting that they came (they haven't joined: downloading the world, say)."""
        ban = self._active(self.bans, "bans.json", player.player_id)
        if ban is None or player.player_id in self.owners:
            return None
        return (f"You're banned from this server {_how_long(ban['until'], 'for good')}. "
                f"Reason: {ban['reason']}")

    def mute_note(self, player):
        mute = self._active(self.mutes, "mutes.json", player.player_id)
        if mute is None:
            return None
        return (f"You're muted {_how_long(mute['until'], 'until staff lift it')}."
                + (f" Reason: {mute['reason']}" if mute.get("reason") else ""))

    # --- Staff actions ---

    def mute(self, staff, target, seconds, reason):
        problem = self._check(staff, "mute", target, "mute")
        if problem:
            return problem
        until = None if seconds is None else round(time.time() + seconds)
        self.mutes[target.pid] = self._entry(staff, target, reason, until)
        self._write("mutes.json", self.mutes)
        how = _how_long(until, "until lifted")
        self._tell(target, f"You were muted {how} by {staff.name}." + (f" Reason: {reason}" if reason else ""))
        self._record("mute", staff, target, reason, until)
        return f"Muted {target.name} {how}."

    def unmute(self, staff, target):
        problem = self._check(staff, "mute", target, "unmute")
        if problem:
            return problem
        if self._active(self.mutes, "mutes.json", target.pid) is None:
            return f"{target.name} isn't muted."
        del self.mutes[target.pid]
        self._write("mutes.json", self.mutes)
        self._tell(target, f"{staff.name} lifted your mute: you can chat again.")
        self._record("unmute", staff, target)
        return f"{target.name} can chat again."

    def kick(self, staff, target, reason, confirmed=False):
        problem = self._check(staff, "kick", target, "kick")
        if problem:
            return problem
        if target.player is None:
            return f"{target.name} isn't on the server."
        key = (staff.player_id, target.pid)
        if not reason and not confirmed and time.monotonic() - self.pending_kicks.get(key, -99) > KICK_CONFIRM:
            self.pending_kicks[key] = time.monotonic()
            return (f"No reason given. A kick without one is logged as \"no reason given\". Do it "
                    f"again within {KICK_CONFIRM:g} seconds to go ahead, or add a reason.")
        self.pending_kicks.pop(key, None)
        self._record("kick", staff, target, reason or "no reason given")
        self.server.drop(target.player, f"You were kicked by {staff.name}." + (f" Reason: {reason}" if reason else ""))
        return f"Kicked {target.name}."

    def ban(self, staff, target, seconds, reason):
        problem = self._check(staff, "ban", target, "ban")
        if problem:
            return problem
        if not reason:
            return "A ban needs a reason."
        until = None if seconds is None else round(time.time() + seconds)
        self.bans[target.pid] = self._entry(staff, target, reason, until)
        self._write("bans.json", self.bans)
        self._record("ban", staff, target, reason, until)
        if target.player is not None:
            self.server.drop(target.player, f"You were banned by {staff.name} {_how_long(until, 'for good')}. "
                             f"Reason: {reason}")
        return f"Banned {target.name} {_how_long(until, 'for good')}."

    def unban(self, staff, target):
        if not self.can(staff, "ban"):
            return "You can't do that here."
        if self._active(self.bans, "bans.json", target.pid) is None:
            return f"{target.name} isn't banned."
        del self.bans[target.pid]
        self._write("bans.json", self.bans)
        self._record("unban", staff, target)
        return f"Unbanned {target.name}: they can join again."

    def set_role(self, staff, target, role: Any):
        """role: "admin", "moderator" or None (an ordinary player)."""
        current = self.role(target.pid)
        if current == "owner":
            return "Owners are set by hosting, or in the server's staff.json."
        needed = "admins" if "admin" in (role, current) else "moderators"
        if not self.can(staff, needed):
            return "You can't change that role."
        if target.pid == staff.player_id:
            return "You can't change your own role."
        if current == role:
            return f"{target.name} is already {_a(role)}."
        if role is None:
            del self.staff[target.pid]
        else:
            self.staff[target.pid] = {"role": role, "name": target.name}
        self._save_staff()
        change = f"{ROLE_NAMES.get(current, 'Player')} to {ROLE_NAMES.get(role or '', 'Player')}"
        self._record("role", staff, target, change)
        if target.player is not None:
            target.player.conn.send({"t": "role", "role": role, "can": self.permissions(target.pid)})
            self._tell(target, f"{staff.name} made you {_a(role)} here." if role
                       else f"{staff.name} took away your {ROLE_NAMES[current].lower()} role.")
            self.server.send_roster()
        return f"{target.name} is now {_a(role)}."

    def report(self, player, target, reason):
        if target.player is None:
            return f"{target.name} isn't on the server."
        if target.pid == player.player_id:
            return "You can't report yourself."
        if not reason:
            return "Say what happened: /report Name what they did."
        now = time.time()
        recent = [t for t in self.report_times.get(player.player_id, []) if now - t < 60]
        if len(recent) >= REPORTS_PER_MINUTE:
            return "You've sent a few reports just now. Wait a minute, then try again."
        self.report_times[player.player_id] = recent + [now]
        entry = {"time": round(now), "from": player.player_id, "from_name": player.name, "target": target.pid,
                 "target_name": target.name, "reason": reason,
                 "lines": self.server.chat.lines_for(player.player_id, target.pid, REPORT_LINES)}
        self._append("reports.jsonl", entry)
        staff = [p for p in self._online() if self.can(p, "reports")]
        for member in staff:
            self.server.chat.reply(member, f"Report from {player.name} about {target.name}: {reason}",
                                   staff=True)
        self._refresh_staff()
        self.server.log(f"[staff] {player.name} reported {target.name}: {reason}")
        return (f"Thanks. Your report about {target.name} was sent to the staff online." if staff
                else f"Thanks. Your report about {target.name} was saved for the staff.")

    def note_rules(self, staff):
        """An admin changed the rules (from their Rules screen)."""
        self._record("rules", staff, Target("", "the rules"))

    def note_live(self, player, what):
        """(16c.5) Someone placed, changed or removed something live (liveplace.py). It goes
        in the admin log, without a chat line to the staff each time."""
        entry = {"time": round(time.time()), "action": "live", "by": player.player_id if player else "",
                 "by_name": player.name if player else "the server", "by_role": self.role(player) if player else None,
                 "target": "", "target_name": "", "reason": what, "until": None}
        self._append("adminlog.jsonl", entry)
        self.server.log(f"[live] {describe(entry)}")
        self._refresh_staff()

    def note_sale(self, seller, customer, what):
        """(16d) A sale in a player's shop (playershops.py): in the admin log, no chat line."""
        entry = {"time": round(time.time()), "action": "sale", "by": customer.player_id, "by_name": customer.name,
                 "by_role": self.role(customer), "target": seller.player_id, "target_name": seller.name,
                 "reason": what, "until": None}
        self._append("adminlog.jsonl", entry)
        self.server.log(f"[shop] {what} ({seller.name}'s shop)")
        self._refresh_staff()

    def note_trade(self, a, b, what):
        """(16e) A trade between two players (trades.py): in the admin log, no chat line."""
        entry = {"time": round(time.time()), "action": "trade", "by": a.player_id, "by_name": a.name,
                 "by_role": self.role(a), "target": b.player_id, "target_name": b.name,
                 "reason": what, "until": None}
        self._append("adminlog.jsonl", entry)
        self.server.log(f"[trade] {what}")
        self._refresh_staff()

    def note_fight(self, a, b, what):
        """(20.5a) How a serious fight went (serious.Fighter a and b): in the admin log."""
        self._append("adminlog.jsonl", {"time": round(time.time()), "action": "fight", "by": a.player_id, "by_name": a.name,
                                        "by_role": None, "target": b.player_id, "target_name": b.name, "reason": what,
                                        "until": None})
        self.server.log(f"[fight] {what}")
        self._refresh_staff()

    def report_placed(self, player, thing, room_id, reason):
        """(16c.5) A report about something placed live (F > Report). Returns what to tell them."""
        if not reason:
            return "Say what's wrong with it."
        now = time.time()
        recent = [t for t in self.report_times.get(player.player_id, []) if now - t < 60]
        if len(recent) >= REPORTS_PER_MINUTE:
            return "You've sent a few reports just now. Wait a minute, then try again."
        self.report_times[player.player_id] = recent + [now]
        kind = {"person": "person", "sign": "sign", "decoration": "decoration"}.get(thing.get("kind"), "thing")
        said = [page.get("text", "") for page in (thing.get("talk") or {}).get("pages", [])][:6]
        entry = {"time": round(now), "from": player.player_id, "from_name": player.name,
                 "target": thing.get("by", ""), "target_name": thing.get("by_name", "?"),
                 "reason": f"their {kind} in {room_id}: {reason}",
                 "lines": [f"It says: {text}" for text in said if text]}
        self._append("reports.jsonl", entry)
        staff = [p for p in self._online() if self.can(p, "reports")]
        for member in staff:
            self.server.chat.reply(member, f"Report from {player.name} about {entry['target_name']}'s {kind} "
                                   f"in {room_id}: {reason}", staff=True)
        self._refresh_staff()
        self.server.log(f"[staff] {player.name} reported a placed {kind} in {room_id}: {reason}")
        return "Thanks. Your report was sent to the staff." if staff else "Thanks. Your report was saved for the staff."

    # --- What staff see ---

    def staff_info(self, player):
        role = self.role(player)
        if role is None:
            return None
        players: list = []
        for p in self._online():
            mute = self._active(self.mutes, "mutes.json", p.player_id)
            players.append({"id": p.id, "pid": p.player_id, "name": p.name, "role": self.role(p),
                            "afk": p.afk, "muted": None if mute is None else (mute["until"] or "lifted"),
                            "placed": self._placed(p.player_id)})
        info = {"t": "staff_info", "role": role, "can": self.permissions(player), "players": players,
                "known": [{"pid": pid, "name": e["name"]} for pid, e in   # (19f.3: who can act as a character)
                          sorted(self.seen.items(), key=lambda i: -i[1]["at"])[:SHOWN_KNOWN]],
                "log": [dict(e, text=describe(e)) for e in reversed(self._tail("adminlog.jsonl", SHOWN_LOG))]}
        if self.can(player, "reports"):
            info["reports"] = list(reversed(self._tail("reports.jsonl", SHOWN_REPORTS)))
        if self.can(player, "ban"):
            for pid in list(self.bans):
                self._active(self.bans, "bans.json", pid)
            info["bans"] = sorted(({"pid": pid, **e, "placed": self._placed(pid)} for pid, e in self.bans.items()),
                                  key=lambda e: -e.get("at", 0))[:200]
        return info

    def _placed(self, pid):
        """(16c.5) How many things this player has placed live."""
        live = getattr(self.server, "live", None)
        return live.placed_by(pid) if live is not None else 0

    def on_message(self, player, message):
        """A request from the Players screen: {"action": "list" | "report" | "mute" | "unmute" |
        "kick" | "ban" | "unban" | "role", "target": their id, "reason", "duration", "role",
        "confirm"}."""
        action = message.get("action")
        if action == "list":
            info = self.staff_info(player)
            if info is not None:
                player.conn.send(info)
            return None
        reason = clean_text(message.get("reason") or "", MAX_REASON) if isinstance(message.get("reason"), str) else ""
        reason = " ".join(reason.split())
        if action == "unban":
            pid = message.get("target")
            entry: Any = self.bans.get(pid) if isinstance(pid, str) else None
            if entry is None:
                return self.server.chat.reply(player, "That ban is gone already.")
            return self.server.chat.reply(player, self.unban(player, Target(pid, entry["name"])))
        target: Any = next((p for p in self._online() if p.id == message.get("target")), None)
        if target is None:
            return self.server.chat.reply(player, "They aren't on the server any more.")
        target = Target(target.player_id, target.name, target)
        if action == "report":
            result = self.report(player, target, reason)
        elif self.role(player) is None:
            result = "Only staff can do that."
        elif action == "mute":
            duration = message.get("duration") if message.get("duration") in MUTE_TIMES else "10m"
            result = self.mute(player, target, MUTE_TIMES[duration], reason)
        elif action == "unmute":
            result = self.unmute(player, target)
        elif action == "kick":
            result = self.kick(player, target, reason, confirmed=message.get("confirm") is True)
        elif action == "ban":
            duration = message.get("duration") if message.get("duration") in BAN_TIMES else "permanent"
            result = self.ban(player, target, BAN_TIMES[duration], reason)
        elif action == "role":
            role = message.get("role") if message.get("role") in ("admin", "moderator") else None
            result = self.set_role(player, target, role)
        else:
            return None
        self.server.chat.reply(player, result)
        return None

    # --- Commands typed in chat ---

    def _commands(self):
        def staff(permission):
            return lambda player: self.can(player, permission)
        return [
            Command("report", self._report_command, "/report Name what happened",
                    "tell the staff about someone", talk=False),
            Command("mute", self._mute_command, "/mute Name [10m|1h|forever] [reason]",
                    "stop them chatting", talk=False, allowed=staff("mute")),
            Command("unmute", self._unmute_command, "/unmute Name", "let them chat again",
                    talk=False, allowed=staff("mute")),
            Command("kick", self._kick_command, "/kick Name [reason]", "disconnect them",
                    talk=False, allowed=staff("kick")),
            Command("ban", self._ban_command, "/ban Name [1h|1d|7d|30d|forever] reason",
                    "keep them out", talk=False, allowed=staff("ban")),
            Command("unban", self._unban_command, "/unban Name", "let them back in",
                    talk=False, allowed=staff("ban")),
            Command("role", self._role_command, "/role Name admin|moderator|none",
                    "make someone staff, or not", talk=False, allowed=staff("moderators")),
            Command("reports", self._reports_command, "/reports", "the latest reports",
                    talk=False, allowed=staff("reports")),
            Command("adminlog", self._adminlog_command, "/adminlog", "the latest staff actions",
                    talk=False, allowed=staff("adminlog")),
        ]

    def _report_command(self, player, rest, _face):
        target, reason = self._find(rest)
        if target is None:
            return self.server.chat.reply(player, "Who? Type /report, their name, then what happened.")
        self.server.chat.reply(player, self.report(player, target, reason[:MAX_REASON]))
        return None

    def _mute_command(self, player, rest, _face):
        target, rest = self._find(rest, offline=True)
        if target is None:
            return self.server.chat.reply(player, "Who? Type /mute, their name, then 10m, 1h or forever.")
        seconds, reason = _duration(rest, default=600)
        self.server.chat.reply(player, self.mute(player, target, seconds, reason[:MAX_REASON]))
        return None

    def _unmute_command(self, player, rest, _face):
        target, _rest = self._find(rest, pool=self.mutes)
        if target is None:
            return self.server.chat.reply(player, "No one muted goes by that name.")
        self.server.chat.reply(player, self.unmute(player, target))
        return None

    def _kick_command(self, player, rest, _face):
        target, reason = self._find(rest)
        if target is None:
            return self.server.chat.reply(player, "Who? Type /kick, their name, then why.")
        self.server.chat.reply(player, self.kick(player, target, reason[:MAX_REASON]))
        return None

    def _ban_command(self, player, rest, _face):
        target, rest = self._find(rest, offline=True)
        if target is None:
            return self.server.chat.reply(player, "Who? Type /ban, their name, how long, then why.")
        seconds, reason = _duration(rest, default=None)
        self.server.chat.reply(player, self.ban(player, target, seconds, reason[:MAX_REASON]))
        return None

    def _unban_command(self, player, rest, _face):
        target, _rest = self._find(rest, pool=self.bans)
        if target is None:
            return self.server.chat.reply(player, "No one banned goes by that name.")
        self.server.chat.reply(player, self.unban(player, target))
        return None

    def _role_command(self, player, rest, _face):
        target, rest = self._find(rest, offline=True)
        role = rest.strip().lower()
        role = {"mod": "moderator", "none": None, "player": None}.get(role, role)
        if target is None or role not in ("admin", "moderator", None):
            return self.server.chat.reply(player, "Type /role, their name, then admin, moderator or none.")
        self.server.chat.reply(player, self.set_role(player, target, role))
        return None

    def _reports_command(self, player, _rest, _face):
        reports = self._tail("reports.jsonl", 5)
        if not reports:
            return self.server.chat.reply(player, "No reports yet.")
        lines = [f"{_when(r['time'])}: {r['from_name']} about {r['target_name']}: {r['reason']}"
                 for r in reversed(reports)]
        self.server.chat.reply(player, "\n".join(["Latest reports (more in Pause > Players):"] + lines))
        return None

    def _adminlog_command(self, player, _rest, _face):
        entries = self._tail("adminlog.jsonl", 10)
        if not entries:
            return self.server.chat.reply(player, "Nothing in the admin log yet.")
        self.server.chat.reply(player, "\n".join(["Latest staff actions:"]
                                                 + [f"{_when(e['time'])}: {describe(e)}" for e in reversed(entries)]))
        return None

    def _find(self, rest, offline=False, pool=None):
        """(Target, the rest of the line) for a name at the start of `rest` (the longest
        that fits): someone online, or with offline=True someone who has played here, or
        only those in `pool` (bans, mutes). A player id (6 or more of its first letters)
        works too."""
        online = {p.player_id: p for p in self._online()}
        if pool is not None:
            names = [(e.get("name", ""), pid) for pid, e in pool.items()]
        else:
            names = [(p.name, pid) for pid, p in online.items()]
            if offline:
                names += [(e["name"], pid) for pid, e in sorted(self.seen.items(), key=lambda i: -i[1]["at"])
                          if pid not in online]
        lowered = rest.lower()
        matches = [(name, pid) for name, pid in names
                   if name and (lowered == name.lower() or lowered.startswith(name.lower() + " "))]
        if matches:
            longest = max(len(name) for name, _ in matches)
            name, pid = next((n, p) for n, p in matches if len(n) == longest)
            return Target(pid, name, online.get(pid)), rest[longest:].strip()
        token, _, after = rest.partition(" ")
        token = token.lower()
        if 6 <= len(token) <= 24 and re.fullmatch(r"[0-9a-f]+", token):
            known = set(pool) if pool is not None else set(online) | (set(self.seen) if offline else set())
            ids = [pid for pid in known if pid.startswith(token)]
            if len(ids) == 1:
                pid = ids[0]
                name = ((pool or {}).get(pid) or self.seen.get(pid) or {}).get("name") or pid[:8]
                return Target(pid, online[pid].name if pid in online else name, online.get(pid)), after.strip()
        return None, rest

    # --- Helpers ---

    def _check(self, staff, permission, target, verb):
        if not self.can(staff, permission):
            return "You can't do that here."
        if target.pid == staff.player_id:
            return f"You can't {verb} yourself."
        if RANK[self.role(target.pid)] >= RANK[self.role(staff)]:
            return f"You can't {verb} {target.name}: they're staff at your level or above."
        return None

    @staticmethod
    def _entry(staff, target, reason, until):
        return {"name": target.name, "reason": reason, "by": staff.player_id, "by_name": staff.name,
                "at": round(time.time()), "until": until}

    def _record(self, action, staff, target, reason="", until=None):
        """Note a staff action in the admin log, and tell the staff who are on."""
        entry = {"time": round(time.time()), "action": action, "by": staff.player_id, "by_name": staff.name,
                 "by_role": self.role(staff), "target": target.pid, "target_name": target.name,
                 "reason": reason, "until": until}
        self._append("adminlog.jsonl", entry)
        self.server.log(f"[staff] {describe(entry)}")
        for member in self._online():
            if self.can(member, "adminlog") and member is not staff:
                self.server.chat.reply(member, describe(entry), staff=True)
        self._refresh_staff()

    def _refresh_staff(self):
        """Staff online get the latest lists (for their Players screen)."""
        for member in self._online():
            info = self.staff_info(member)
            if info is not None:
                member.conn.send(info)

    def _tell(self, target, text):
        if target.player is not None:
            self.server.chat.reply(target.player, text)

    def _online(self):
        return [p for p in self.server.players.values() if p.status == "joined"]

    def _active(self, table, name, pid) -> Any:
        """A ban or mute that's still in force (one that has run out is removed)."""
        entry = table.get(pid)
        if entry is not None and entry.get("until") is not None and entry["until"] <= time.time():
            del table[pid]
            self._write(name, table)
            return None
        return entry

    def _save_staff(self):
        self._write("staff.json", {"owner": self.file_owners, "staff": self.staff})

    def _read(self, name):
        path = self.folder / name
        if not path.exists():
            return {}
        try:
            data = read_json(path, 8 * 1024 * 1024)
            if not isinstance(data, dict):
                raise ValueError("it isn't a JSON object")
            return data
        except (OSError, ValueError) as err:
            self.server.log(f"[staff] {name} couldn't be read ({err}); it's ignored until fixed")
            return {}

    def _entries(self, name):
        entries = {}
        for pid, e in self._read(name).items():
            if _PID.fullmatch(str(pid)) and isinstance(e, dict) and isinstance(e.get("name"), str):
                until = e.get("until")
                until = until if isinstance(until, (int, float)) and not isinstance(until, bool) else None
                entries[pid] = {"name": e["name"][:20], "reason": str(e.get("reason") or "")[:MAX_REASON],
                                "by": str(e.get("by") or ""), "by_name": str(e.get("by_name") or "")[:20],
                                "at": e.get("at") if isinstance(e.get("at"), (int, float)) else 0, "until": until}
        return entries

    def _write(self, name, data):
        try:
            write_json_atomic(self.folder / name, data)
        except OSError as err:
            self.server.log(f"[staff] couldn't save {name}: {err}")

    def _append(self, name, entry):
        path = self.folder / name
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > MAX_LOG_BYTES:   # keep one older file
                path.replace(path.with_name(path.stem + ".old" + path.suffix))
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as err:
            self.server.log(f"[staff] couldn't write to {name}: {err}")

    def _tail(self, name, count):
        """The last `count` entries of a .jsonl file (oldest first)."""
        path = self.folder / name
        try:
            lines = path.read_text(encoding="utf-8").splitlines()[-count * 2:]
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                out.append(entry)
        return out[-count:]


def describe(entry):
    """An admin log entry as a sentence: "Kris (Owner) muted Bo for 10 minutes: spam"."""
    who = f"{entry.get('by_name', '?')} ({ROLE_NAMES.get(entry.get('by_role'), 'Staff')})"
    target = entry.get("target_name", "?")
    reason = entry.get("reason") or ""
    action = entry.get("action")
    until = entry.get("until")
    if action == "mute":
        text = f"{who} muted {target} {_span_text(entry.get('time'), until, 'until lifted')}"
    elif action == "ban":
        text = f"{who} banned {target} {_span_text(entry.get('time'), until, 'for good')}"
    elif action == "kick":
        text = f"{who} kicked {target}"
    elif action == "unmute":
        text = f"{who} lifted {target}'s mute"
    elif action == "unban":
        text = f"{who} unbanned {target}"
    elif action == "role":
        return f"{who} changed {target}'s role: {reason}"
    elif action == "rules":
        return f"{who} changed the rules"
    elif action == "live":   # (16c.5) placing things live: players do it too
        role = ROLE_NAMES.get(entry.get("by_role"))
        return f"{entry.get('by_name', '?')}" + (f" ({role})" if role else "") + f" {reason}"
    elif action == "sale":   # (16d) a sale in a player's shop
        return f"In {entry.get('target_name', '?')}'s shop: {reason}"
    elif action == "trade":   # (16e) a trade between two players
        return f"Trade: {reason}"
    elif action == "fight":   # (20.5a) a serious fight
        return f"Fight: {reason}"
    else:
        text = f"{who}: {action} {target}"
    return f"{text}: {reason}" if reason else text


def _duration(rest, default):
    """(seconds or None for good, the rest) from a line starting with 10m, 2h, 7d or forever."""
    word, _, after = rest.partition(" ")
    lowered = word.lower()
    if lowered in FOREVER:
        return None, after.strip()
    match = _DURATION.fullmatch(lowered)
    if match:
        number = max(1, int(match.group(1)))
        unit = {"m": 60, "h": 3600, "d": 86400}[match.group(2)[0]]
        return min(number * unit, 3650 * 86400), after.strip()
    return default, rest.strip()


def _how_long(until, forever):
    return forever if until is None else f"for {_span(until - time.time())}"


def _span_text(start, until, forever):
    if until is None:
        return forever
    return f"for {_span(until - (start if isinstance(start, (int, float)) else time.time()))}"


def _span(seconds):
    seconds = max(60, round(seconds))
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = round(seconds / size)
            return f"{n} {unit}{'s' if n != 1 else ''}"
    return "a minute"


def _when(stamp):
    return time.strftime("%d %b %H:%M", time.localtime(stamp)) if isinstance(stamp, (int, float)) else "?"


def _a(role):
    return {"admin": "an admin", "moderator": "a moderator", "owner": "an owner"}.get(role, "a player")


def _list(value):
    return value if isinstance(value, list) else []
