"""The Players screen (Pause > Players, step 12): who's on, and the staff's tools.

    screen = PlayersScreen(panel, center, font, small_font)
    screen.open(session, on_back=..., on_message=...)   # session: online.OnlineSession
    screen.tick() every frame while it's open (it picks up new lists from the server)
    screen.menu goes in the game's list of menus

Everyone sees who's on, with their room, staff badge and whether they're away (and, since
16b.5, a note when they play another version of the game than the server: "older version
(16a)"), and can report someone (with a reason) or start a private message. Staff also see each player's
id and mute, and get Mute / Unmute and Kick; those who can also get Ban (for how long,
with a reason) and roles. More tabs for staff: Reports (with the chat lines saved with
each one) and the Admin log; those who can ban also get Bans, to lift one. What staff
may do is the server's decision (moderation.py); this only offers it.
"""
import time
from typing import Any

from rulesmenu import Stack
from serious import shown_record   # (20.5a)
from versions import note as version_note
from ui import GREY, WHITE, YELLOW, Button, Cycle, Label, ListBox, Menu, Row, Tabs, TextBlock, TextField

BODY = (940, 400)
WARN_COLOR = (255, 200, 120)
BADGES = {"owner": "Owner", "admin": "Admin", "moderator": "Moderator"}
MUTE_NAMES = {"10m": "10 minutes", "1h": "1 hour", "lifted": "Until lifted"}
BAN_NAMES = {"1h": "1 hour", "1d": "1 day", "7d": "7 days", "30d": "30 days", "permanent": "For good"}
ROLE_NAMES = {"none": "Player", "moderator": "Moderator", "admin": "Admin"}
KICK_CONFIRM = 30.0


class PlayersScreen:
    def __init__(self, panel, center, font, small):
        self.font, self.small = font, small
        self.menu = Menu(panel, center, size=(1040, None), padding=(40, 20), spacing=8)
        self.session = None
        self.callbacks = {}
        self.tab = "Players"
        self.tabs = []
        self.selected_id = None     # the player picked (their id on the server)
        self.seen = None            # what the lists were built from, to rebuild on changes
        self.kick_warned = None     # (player id, when): a kick without a reason, warned once
        self.title = Label("Players", font)
        self.note = TextBlock(small, 940, lines=1, align="center")
        self.body = Stack(BODY, spacing=8)
        self.back_row = Row([Button("Back", font, (0, 0), self.back)], spacing=60)
        self.tab_buttons = {}
        for widget in (self.title, self.note, self.body, self.back_row):
            self.menu.add(widget)
        s = small
        # Players
        self.player_list = ListBox(s, s, BODY[0], rows=3, on_select=self._pick, empty_text="No one else is on")
        self.reason = TextField(s, BODY[0], 200, placeholder="Reason (for a report, kick, mute or ban)")
        self.report_button = Button("Report", s, (0, 0), self._report)
        self.message_button = Button("Message", s, (0, 0), self._message)
        self.challenge_button = Button("Challenge", s, (0, 0), self._challenge)
        self.mute_time = Cycle("Mute", s, list(MUTE_NAMES), "10m", names=MUTE_NAMES)
        self.mute_button = Button("Mute", s, (0, 0), lambda: self._act("mute", duration=self.mute_time.value))
        self.unmute_button = Button("Unmute", s, (0, 0), lambda: self._act("unmute"))
        self.kick_button = Button("Kick", s, (0, 0), self._kick)
        self.ban_time = Cycle("Ban", s, list(BAN_NAMES), "1d", names=BAN_NAMES)
        self.ban_button = Button("Ban", s, (0, 0), self._ban)
        self.role_choice = Cycle("Role", s, list(ROLE_NAMES), "moderator", names=ROLE_NAMES)
        self.role_button = Button("Set role", s, (0, 0), self._set_role)
        self.unplace_button = Button("Remove what they placed", s, (0, 0), self._unplace)   # (16c.5)
        # Reports
        self.report_list = ListBox(s, s, BODY[0], rows=2, on_select=self._show_report,
                                   empty_text="No reports. They show here when players send them.")
        self.report_lines = TextBlock(s, BODY[0], lines=7)
        # Bans
        self.ban_list = ListBox(s, s, BODY[0], rows=3, empty_text="No one is banned.")
        self.unban_button = Button("Unban", s, (0, 0), self._unban)
        self.unplace_banned_button = Button("Remove what they placed", s, (0, 0), self._unplace_banned)
        # Admin log
        self.log_list = ListBox(s, s, BODY[0], rows=4, on_select=self._show_log,
                                empty_text="Nothing yet. Every staff action is written here.")
        self.log_text = TextBlock(s, BODY[0], lines=2)

    @property
    def visible(self):
        return self.menu.visible

    # --- Opening and closing ---

    def open(self, session, **callbacks):
        """callbacks: on_back(); on_message(name) to start a private message; on_challenge(player)
        to challenge them to a friendly battle (player: {"id", "name", ...})."""
        self.session = session
        self.callbacks = callbacks
        self.selected_id = None
        self.kick_warned = None
        self.reason.set_text("")
        if session.role is not None:
            session.send_mod("list")   # the staff lists (they arrive in a moment)
        self.tab = "Players"
        self.seen = None
        self.menu.open()
        self.tick()

    def close(self):
        self.reason.blur()
        self.menu.close()

    def back(self):
        self.close()
        callback: Any = self.callbacks.get("on_back")
        if callback:
            callback()

    def tick(self):
        """Rebuild when the server's lists change (someone joins, a staff action...)."""
        if not self.visible or self.session is None:
            return
        seen = (id(self.session.roster), self.session.staff_changed, self.session.role)
        if seen != self.seen:
            self.seen = seen
            self._build_tabs()
            self.show_tab(self.tab if self.tab in self.tabs else "Players", keep_note=True)

    def _build_tabs(self):
        session = self.session
        self.tabs = ["Players"]
        if session.role is not None:
            if session.can("reports"):
                self.tabs.append("Reports")
            if session.can("ban"):
                self.tabs.append("Bans")
            self.tabs.append("Admin log")
        self.tab_box = Tabs(self.small, BODY[0] + 28, [(name, None, self.body) for name in self.tabs], on_change=self.show_tab)   # (19.5)
        self.tab_buttons = dict(zip(self.tabs, self.tab_box.heads))
        middle = self.tab_box if len(self.tabs) > 1 else self.body   # (one: no tabs)
        self.menu.items = [(widget, 0) for widget in (self.title, self.note, middle, self.back_row)]

    def show_tab(self, name, keep_note=False):
        self.tab = name
        self.tab_box.show(name)
        if not keep_note:
            self._say("")
        builder = {"Players": self._players_tab, "Reports": self._reports_tab, "Bans": self._bans_tab,
                   "Admin log": self._log_tab}[name]
        self.body.set_widgets(builder())
        self.menu.layout()

    def _say(self, text, color=GREY):
        self.note.set_lines([(text, color)] if text else [])

    # --- Players ---

    def _players(self):
        """Everyone on: [{id, name, room, role, afk, pid, muted}] (pid and muted for staff)."""
        staff = {p.get("id"): p for p in (self.session.staff_info or {}).get("players", [])
                 if isinstance(p, dict)}
        players = []
        for entry in self.session.roster:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                players.append(dict(entry, **{k: v for k, v in staff.get(entry.get("id"), {}).items()
                                              if k in ("pid", "muted", "placed")}))
        return sorted(players, key=lambda p: p["name"].lower())

    def _players_tab(self):
        session = self.session
        players = self._players()
        self.shown = players
        rows = []
        for p in players:
            badge = BADGES.get(p.get("role"))
            title = p["name"] + (f"  [{badge}]" if badge else "") + ("  (you)" if p.get("id") == session.you else "")
            bits = [f"In {p.get('room') or 'the world'}"]
            if p.get("afk") is not None:
                bits.append("away" + (f": {p['afk']}" if p["afk"] else ""))
            other = version_note(p.get("version"), session.server_version)
            if other:
                bits.append(other)
            record = shown_record(p)   # (20.5a: the rest of it when they're picked)
            if record:
                bits.append("fights: " + record.partition(" (")[0].rstrip("."))
            if p.get("pid"):
                bits.append(f"ID {p['pid'][:8]}")
            if p.get("placed"):
                bits.append(f"placed {p['placed']}")
            muted = p.get("muted")
            if muted == "lifted":
                bits.append("muted until lifted")
            elif isinstance(muted, (int, float)):
                bits.append(f"muted for {max(1, round((muted - time.time()) / 60))} min")
            rows.append((title, "  ·  ".join(bits), YELLOW if badge else WHITE))
        ids = [p.get("id") for p in players]
        self.player_list.set_items(rows, ids.index(self.selected_id) if self.selected_id in ids else None)
        widgets: list = [self.player_list, self.reason]
        first = [self.report_button, self.message_button, self.challenge_button]
        if session.can("mute"):
            first += [self.mute_time, self.mute_button, self.unmute_button]
        if session.can("kick"):
            first.append(self.kick_button)
        widgets.append(Row(first, spacing=22))
        second = []
        if session.can("ban"):
            second += [self.ban_time, self.ban_button]
        if session.can("moderators"):
            roles = ["none", "moderator"] + (["admin"] if session.can("admins") else [])
            self.role_choice.set_options(roles, self.role_choice.value, ROLE_NAMES)
            second += [self.role_choice, self.role_button]
        if session.role is not None and session.server_has("live_placing"):
            second.append(self.unplace_button)
        if second:
            widgets.append(Row(second, spacing=22))
        self._refresh_buttons()
        return widgets

    def _pick(self, index):
        self.selected_id = self.shown[index].get("id")
        self.kick_warned = None
        entry: Any = self.shown[index]
        record = shown_record(entry)   # (20.5a)
        self._say(f"Serious fights of {entry['name']} here: {record}" if record else "")
        self._refresh_buttons()

    def _target(self) -> Any:
        return next((p for p in self.shown if p.get("id") == self.selected_id), None)

    def _refresh_buttons(self):
        target = self._target()
        other = target is not None and target.get("id") != self.session.you
        for button in (self.report_button, self.message_button, self.mute_button, self.unmute_button,
                       self.kick_button, self.ban_button, self.role_button):
            button.enabled = other
        self.unplace_button.enabled = target is not None and bool(target.get("placed"))

    def _reason(self):
        return " ".join(self.reason.text.split())

    def _report(self):
        target = self._target()
        if target is None:
            return
        if not self._reason():
            self.reason.focus()
            self._say(f"Write what {target['name']} did in the Reason box, then press Report.", WARN_COLOR)
            return
        self.session.send_mod("report", target=target["id"], reason=self._reason())
        self.reason.set_text("")
        self._say(f"Report about {target['name']} sent.", WHITE)

    def _message(self):
        target = self._target()
        callback: Any = self.callbacks.get("on_message")
        if target is not None and callback:
            self.close()
            callback(target["name"])

    def _challenge(self):
        """Challenge them to a friendly battle (main.py asks first)."""
        target = self._target()
        callback: Any = self.callbacks.get("on_challenge")
        if target is not None and callback:
            if target.get("id") == self.session.you:
                self._say("Nobody can challenge themselves.", WARN_COLOR)
                return
            self.close()
            callback(target)

    def _act(self, action, **fields):
        target = self._target()
        if target is None:
            return
        self.session.send_mod(action, target=target["id"], reason=self._reason(), **fields)
        self.reason.set_text("")
        self._say("Sent to the server...", GREY)

    def _kick(self):
        target = self._target()
        if target is None:
            return
        if self._reason():
            self._act("kick")
            return
        warned = self.kick_warned
        if warned and warned[0] == target["id"] and time.monotonic() - warned[1] < KICK_CONFIRM:
            self.kick_warned = None
            self._act("kick", confirm=True)
            return
        self.kick_warned = (target["id"], time.monotonic())
        self._say("No reason given: it'll be logged as \"no reason given\". Press Kick again to go ahead.",
                  WARN_COLOR)

    def _ban(self):
        target = self._target()
        if target is None:
            return
        if not self._reason():
            self.reason.focus()
            self._say("A ban needs a reason: write it in the Reason box.", WARN_COLOR)
            return
        self._act("ban", duration=self.ban_time.value)

    def _set_role(self):
        target = self._target()
        if target is not None:
            self.session.send_mod("role", target=target["id"],
                                  role=None if self.role_choice.value == "none" else self.role_choice.value)
            self._say("Sent to the server...", GREY)

    # --- Reports, bans and the admin log ---

    def _reports_tab(self):
        reports = (self.session.staff_info or {}).get("reports", [])
        self.reports = [r for r in reports if isinstance(r, dict)]
        self.report_list.set_items(
            [(f"{r.get('from_name', '?')} reported {r.get('target_name', '?')}  ·  {_when(r.get('time'))}",
              str(r.get("reason", "")), WHITE) for r in self.reports],
            self.report_list.selected)
        self._show_report(self.report_list.selected)
        return [self.report_list, self.report_lines]

    def _show_report(self, index):
        if index is None or index >= len(self.reports):
            self.report_lines.set_lines([("Pick a report to see the chat lines saved with it.", GREY)])
            return
        lines = [str(line) for line in self.reports[index].get("lines", [])][-12:]
        self.report_lines.set_lines([(line, WHITE) for line in lines] or [("No chat lines were saved.", GREY)])

    def _bans_tab(self):
        bans = [b for b in (self.session.staff_info or {}).get("bans", []) if isinstance(b, dict)]
        self.bans = bans
        self.ban_list.set_items(
            [(f"{b.get('name', '?')}  ·  {'for good' if b.get('until') is None else 'until ' + _when(b['until'])}"
              + (f"  ·  placed {b['placed']}" if b.get("placed") else ""),
              f"{b.get('reason', '')}  ·  by {b.get('by_name', '?')}, {_when(b.get('at'))}", WHITE) for b in bans],
            self.ban_list.selected)
        buttons = [self.unban_button]
        if self.session.server_has("live_placing"):
            buttons.append(self.unplace_banned_button)
        return [self.ban_list, Row(buttons, spacing=34)]

    def _unplace(self):
        """(16c.5) Remove everything they placed in rooms, everywhere."""
        target = self._target()
        if target is None or not target.get("pid"):
            return
        self.session.send_live("removeall", player=target["pid"])
        self._say(f"Removing what {target['name']} placed...", GREY)

    def _unplace_banned(self):
        index = self.ban_list.selected
        if index is None or index >= len(self.bans):
            self._say("Pick a ban first.", WARN_COLOR)
            return
        ban = self.bans[index]
        if not ban.get("placed"):
            self._say(f"{ban.get('name', 'They')} placed nothing.", GREY)
            return
        self.session.send_live("removeall", player=ban.get("pid"))
        self._say(f"Removing what {ban.get('name', 'they')} placed...", GREY)

    def _unban(self):
        index = self.ban_list.selected
        if index is None or index >= len(self.bans):
            self._say("Pick a ban to lift.", WARN_COLOR)
            return
        self.session.send_mod("unban", target=self.bans[index].get("pid"))
        self._say("Sent to the server...", GREY)

    def _log_tab(self):
        entries = [e for e in (self.session.staff_info or {}).get("log", []) if isinstance(e, dict)]
        self.log_entries = entries
        self.log_list.set_items([(str(e.get("text", "")), _when(e.get("time")), WHITE) for e in entries],
                                self.log_list.selected)
        self._show_log(self.log_list.selected)
        return [self.log_list, self.log_text]

    def _show_log(self, index):
        if index is None or index >= len(self.log_entries):
            self.log_text.set_lines([("Every staff action, newest first. Pick one to read it all.", GREY)])
        else:
            self.log_text.set_lines([(str(self.log_entries[index].get("text", "")), WHITE)])


def _when(stamp):
    return time.strftime("%d %b %H:%M", time.localtime(stamp)) if isinstance(stamp, (int, float)) else "?"
