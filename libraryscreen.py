"""(18c) The library screen (Create > Library; Library in the Look gallery and on the map
maker's Tiles tab): what players shared through the master server.

    screen = LibraryScreen(font, small)
    screen.open(address, identity, name, on_get=..., on_close=..., ask=..., tab="look")
    each frame: screen.update(dt); screen.draw(surface); events: screen.handle_event(evt)
    on_get(path, item, server): an item downloaded (its .zip at path) for the game to bring
    in the way Import does (asking which world for tilesets and rooms).

Tabs for each kind (Looks, Tilesets, Stamps, Rooms, Voices, Portraits, Patterns, Transitions),
then Mine (what you shared: Update, Delete, and removed ones with why) and, for the server's
owners, Reports. (19d fix 1) When they don't all fit beside the panel the tabs scroll sideways:
the mouse wheel over them, or < and > at the ends
(Remove, Put back, Stop uploading). Search finds names, tags, descriptions and authors;
the list is newest or most downloaded first, 12 to a page. Share something picks one of
your own things, a name, tags and a description; the first time (and when the rules
change) the rules come first. Names show with a short code (Ray #a3f9) and the owner's
with "owner".
"""
import time
from pathlib import Path
from typing import Any

import pygame

import library
import libitems
from editorkit import DARK, OK, RED, WARN, EditorParts, Hot, tail
from libraryclient import LibraryClient
from paths import FONTS_DIR
from ui import GREY, WHITE, YELLOW, clip_key, fit_line, fit_text, wrap_text

TOP = pygame.Rect(0, 0, 1280, 50)
GRID = pygame.Rect(10, 130, 860, 580)
PANEL = pygame.Rect(884, 56, 390, 660)
COLS, ROWS = 4, 3
CARD_W, CARD_H = 206, 186
LIST_ROWS = 8
TABS = list(library.KINDS) + ["mine", "reports"]
TAB_STRIP = pygame.Rect(10, 58, GRID.width, 30)   # (19d fix 1) the tabs scroll sideways inside this
TAB_ARROW = 26                                     # the < and > at its ends, when they don't all fit
TAB_GAP = 4
TAB_SPEED = 14.0                                   # how quickly the strip glides to where it's going
TAB_NAMES = dict(library.NAMES, mine="Mine", reports="Reports")
NOUN = {"look": "look", "tileset": "tileset", "stamp": "stamp", "room": "room template", "voice": "voice",
        "portraits": "portrait set", "pattern": "bullet pattern", "transition": "transition", "soul": "SOUL",
        "parts": "pack of vessel parts", "companion": "companion"}


def _titled(kind):
    if kind not in NOUN or kind == "parts":   # (19g.2; and a kind a newer game shares)
        return library.NAMES.get(kind, str(kind).title())
    return NOUN[kind] if NOUN[kind].isupper() else NOUN[kind].title()   # (SOUL stays SOUL)


class LibraryScreen(EditorParts):
    flash_area = GRID
    author_name: str
    set_name: Any
    server: str
    on_get: Any
    on_close: Any
    ask: Any
    filter_text: Any
    play: Any
    only: Any
    tab: str
    search: str
    sort: str
    page: int
    pages: int
    total: int
    items: list
    selected: Any
    welcome: Any
    state: str
    panel: Any
    share: Any
    busy: Any
    typing: Any = None
    asked: int
    previews: dict
    list_scroll: int
    tab_scroll: float
    tab_target: float
    time: float
    reason: str

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.visible = False
        self.hot = []
        self.client = None

    # --- Opening and closing ---

    def open(self, address, identity, name, on_get, on_close, ask, tab="look", server_name="", only=None,
             filter_text=None, play=None, set_name=None):
        """only: the kinds that can be got here (from the Tiles tab: tilesets and stamps).
        name: the name you share things under; set_name(name) keeps a new one (Settings)."""
        self.author_name, self.set_name = name, set_name
        self.server = server_name or f"{address[0]}:{address[1]}"
        self.client = LibraryClient(address, identity, name, _version())
        self.on_get, self.on_close, self.ask = on_get, on_close, ask
        self.filter_text = filter_text or (lambda text: text)
        self.play = play
        self.only = only
        self.tab = tab if tab in TABS else "look"
        self.search, self.sort, self.page, self.pages, self.total = "", "newest", 0, 1, 0
        self.items, self.selected = [], None
        self.welcome = None
        self.state = "connecting"        # connecting, ready, failed
        self.panel = None                # None (details), "share", "rules", "report", "remove"
        self.share = None                # the share being set up
        self.busy = None                 # words while something's on its way
        self.typing = None
        self.asked = 0
        self.previews = {}
        self.list_scroll = 0
        self.tab_scroll = self.tab_target = 0.0   # (19d fix 1) how far the tabs are scrolled, in pixels
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.visible = True
        self.show_tab(self.tab)   # (19d fix 1: opened on a tab further along, e.g. Transitions, it's in view)
        self.tab_scroll = self.tab_target
        self._ask_list()

    def close(self):
        if self.client is not None:
            self.client.close()
        self.visible = False
        self._stop_typing(commit=False)
        if self.on_close:
            self.on_close()

    @property
    def owner(self):
        return bool(self.welcome and self.welcome.get("owner"))

    # --- Asking the server ---

    def _ask_list(self):
        self.asked += 1
        self.busy = "Looking..."
        if self.tab == "mine":
            self.client.send({"t": "lib_mine"})
        elif self.tab == "reports":
            self.client.send({"t": "lib_reports"})
        else:
            self.client.send({"t": "lib_list", "kind": self.tab, "search": self.search, "sort": self.sort,
                              "page": self.page, "ask": str(self.asked)})

    def pick_tab(self, tab):
        self._stop_typing(commit=False)
        self.tab, self.page, self.selected, self.panel = tab, 0, None, None
        self.items = []
        self.show_tab(tab)
        self._ask_list()

    # --- (19d fix 1) The tabs, scrolling sideways when they don't all fit ---

    def _tabs_shown(self):
        return [tab for tab in TABS if not (tab == "reports" and not self.owner)
                and not (self.only and tab in library.KINDS and tab not in self.only)]

    def _tab_layout(self):
        """[(tab, x from the strip's start, width)], the room they all take, and the room there is."""
        spots, x = [], 0
        for tab in self._tabs_shown():
            width = self._width(TAB_NAMES[tab]) + 22
            spots.append((tab, x, width))
            x += width + TAB_GAP
        total = max(0, x - TAB_GAP)
        room = TAB_STRIP.width if total <= TAB_STRIP.width else TAB_STRIP.width - 2 * (TAB_ARROW + TAB_GAP)
        return spots, total, room

    def _most_scroll(self):
        _spots, total, room = self._tab_layout()
        return max(0, total - room)

    def scroll_tabs(self, pixels):
        self.tab_target = max(0.0, min(float(self._most_scroll()), self.tab_target + pixels))

    def show_tab(self, tab):
        """Scroll so the tab is in full view (it glides there)."""
        spots, _total, room = self._tab_layout()
        for name, x, width in spots:
            if name == tab:
                if x < self.tab_target:
                    self.tab_target = float(x)
                elif x + width > self.tab_target + room:
                    self.tab_target = float(x + width - room)
        self.scroll_tabs(0)

    def _tab_step(self, way):
        """The < and > buttons: bring the next tab that's cut off into full view."""
        spots, _total, room = self._tab_layout()
        if way < 0:
            hidden = [x for _t, x, _w in spots if x < self.tab_target - 0.5]
            self.tab_target = float(hidden[-1]) if hidden else 0.0
        else:
            hidden = [x + w for _t, x, w in spots if x + w > self.tab_target + room + 0.5]
            self.tab_target = float(hidden[0] - room) if hidden else float(self._most_scroll())
        self.scroll_tabs(0)

    def set_page(self, page):
        self.page = max(0, min(self.pages - 1, page))
        self.selected = None
        self._ask_list()

    def toggle_sort(self):
        self.sort = "downloads" if self.sort == "newest" else "newest"
        self.page = 0
        self._ask_list()

    # --- Each frame ---

    def update(self, dt, _keys=None):
        if not self.visible:
            return
        self.time += dt
        self._hover(dt)
        self.scroll_tabs(0)   # (19d fix 1: the strip glides; Reports can come and go)
        gap = self.tab_target - self.tab_scroll
        self.tab_scroll = self.tab_target if abs(gap) < 0.5 else self.tab_scroll + gap * min(1.0, dt * TAB_SPEED)
        for event in self.client.poll():
            self._on(event)

    def _on(self, event):
        kind = event.get("t")
        if kind == "ready":
            self.welcome, self.state = event["welcome"], "ready"
        elif kind == "failed":
            self.state = "failed" if self.welcome is None else self.state
            self.busy = None
            self._flash(event.get("reason", "Couldn't reach the library."), RED)
        elif kind == "lib_items":
            if event.get("ask") != str(self.asked):
                return
            self.items, self.page, self.pages, self.total = event["items"], event["page"], event["pages"], event["total"]
            self.busy = None
            self.previews = {}
        elif kind in ("lib_mine", "lib_reports"):
            if (kind == "lib_mine") != (self.tab == "mine"):
                return
            self.items, self.page, self.pages, self.total = event["items"], 0, 1, len(event["items"])
            self.busy = None
            self.previews = {}
            if self.selected is not None:
                self.selected = next((i for i in self.items if i["id"] == self.selected["id"]), None)
        elif kind == "progress":
            noun = "Getting" if event["what"] == "get" else "Sharing"
            self.busy = f"{noun}... {event['done']} of {event['of']}"
        elif kind == "got":
            self.busy = None
            self._got(event["item"], event["blob"])
        elif kind == "lib_done":
            self.busy = None
            item = event["item"]
            self.share, self.panel = None, None
            if isinstance((self.welcome or {}).get("you"), dict) and self.author_name:
                self.welcome["you"]["name"] = self.author_name   # (the name it went out under, at the top too)
            self._flash(f"Shared {item['name']}: it's in the library now (version {item['version']}).", OK)
            self.pick_tab("mine")
        elif kind == "lib_deleted":
            self._flash("Deleted: it's out of the library (people who got it keep their copy).", OK)
            self.selected = None
            self._ask_list()
        elif kind == "lib_reported":
            if self.panel == "report":   # (only that one: something else may be open by now)
                self.panel = None
            self._flash("Reported: thank you. The server's owner will look at it.", OK)
        elif kind == "lib_agreed":
            self.welcome["agreed"] = True
        elif kind == "lib_owner_done":
            if self.panel in ("remove", "report"):
                self.panel = None
            self._flash({"remove": "Removed.", "putback": "Put back in the library.",
                         "stop": "Done."}.get(event.get("what"), "Done."), OK)
            self.selected = None
            self._ask_list()
        elif kind == "lib_error":
            self.busy = None
            reason = str(event.get("reason", ""))
            if "agree to the library's rules" in reason and self.share is not None:
                self.welcome["agreed"] = False
                self.panel = "rules"
                return
            self._flash(reason, RED)

    # --- Getting ---

    def get(self, item):
        if libitems.newer_game(item.get("made_with")):
            self.ask(f"{item['name']} was made with Linked Reality {item['made_with']}, newer than this one "
                     f"({_version()}). Some of it may not work here. Get it anyway?",
                     [("Get it", lambda: self._get(item)), ("Cancel", None)])
            return
        self._get(item)

    def _get(self, item, playing=False):
        self.busy = "Getting..."
        self.playing = playing
        self.client.get(item["id"])

    def _got(self, item, blob):
        libitems.DOWNLOADS.mkdir(parents=True, exist_ok=True)
        path = libitems.DOWNLOADS / f"{item['id']}.zip"
        path.write_bytes(blob)
        if getattr(self, "playing", False):
            self.playing = False
            self._play(path)
            return
        self.on_get(path, item, self.server)

    def play_voice(self, item):
        self._get(item, playing=True)

    def _play(self, path):
        import zipfile
        try:
            with zipfile.ZipFile(path) as archive:
                member = next(n for n in archive.namelist() if n.lower().endswith((".wav", ".ogg")))
                target = libitems.DOWNLOADS / f"sample{Path(member).suffix.lower()}"
                target.write_bytes(archive.read(member))
            if self.play:
                self.play(target)
        except (OSError, StopIteration, zipfile.BadZipFile):
            self._flash("That voice can't be played.", RED)

    # --- Mine, reports, the owner ---

    def delete(self, item):
        self.ask(f"Delete {item['name']} from the library? People who already got it keep their copy.",
                 [("Delete", lambda: self.client.send({"t": "lib_delete", "id": item["id"]})), ("Cancel", None)])

    def report(self):
        self.panel, self.reason = "report", ""
        self._start_typing("reason")

    def remove(self):
        self.panel, self.reason = "remove", ""
        self._start_typing("reason")

    def send_reason(self):
        if self.typing is not None:
            self._stop_typing()   # (keeps what was typed as self.reason)
        item = self.selected
        if item is None:
            return
        if self.panel == "report":
            self.client.send({"t": "lib_report", "id": item["id"], "reason": self.reason})
        else:
            self.client.send({"t": "lib_remove", "id": item["id"], "reason": self.reason})

    def put_back(self, item):
        self.client.send({"t": "lib_putback", "id": item["id"]})

    def stop_uploading(self, item, stopped=True):
        who = f"{item['author']['name']} #{item['author']['code']}"
        what = "Stop {} from uploading to this library?" if stopped else "Let {} upload again?"
        self.ask(what.format(who), [("Stop them" if stopped else "Let them",
                                     lambda: self.client.send({"t": "lib_stop", "player": item.get("author_key"),
                                                               "stopped": stopped})), ("Cancel", None)])

    # --- Sharing ---

    def start_share(self, replaces=None):
        kind = replaces["kind"] if replaces else (self.tab if self.tab in library.KINDS else "look")
        if self.only and kind not in self.only:
            kind = self.only[0]
        self.share = {"kind": kind, "things": libitems.things(kind), "pick": None, "name": "", "tags": "",
                      "description": "", "replaces": replaces, "origin": None, "unchanged": False,
                      "author": self.author_name, "mine": None, "made_by": ""}   # (19f.3: did you make it?)
        self.list_scroll = 0
        self.panel = "share"
        if replaces:
            self.share["name"] = replaces["name"]
            self.share["tags"] = " ".join(replaces.get("tags") or [])
            self.share["description"] = replaces.get("description") or ""
            self.share["made_by"] = replaces.get("made_by") or ""
            self.share["mine"] = not self.share["made_by"]

    def share_kind(self, step):
        kinds = list(self.only or library.KINDS)
        i = kinds.index(self.share["kind"]) if self.share["kind"] in kinds else 0
        kind = kinds[(i + step) % len(kinds)]
        replaces = self.share.get("replaces")
        if replaces:
            return
        self.share.update(kind=kind, things=libitems.things(kind), pick=None, origin=None, unchanged=False)
        self.list_scroll = 0

    def tell(self, text, color):
        """Say something at the top (main.py: how bringing a thing in went)."""
        self._flash(text, color)

    def pick_thing(self, index):
        share = self.share
        thing = share["things"][index]
        share["pick"] = index
        if not share["replaces"]:
            share["name"] = thing.name[:library.MAX_NAME]
            if thing.kind == "soul" and (not share["description"] or share.get("said") == share["description"]):
                share["description"] = share["said"] = libitems.soul_words(thing)[:library.MAX_DESCRIPTION]   # (19f.2)
        share["origin"] = libitems.origin(thing)
        if share["origin"] and share["origin"].get("made_by"):   # (19f.3: that credit stays)
            share["mine"], share["made_by"] = False, share["origin"]["made_by"]
        elif not share["replaces"]:
            share["mine"], share["made_by"] = (True if share["origin"] else None), ""   # (changed: "based on" says whose)
            whose = libitems.made_by(thing)
            if whose:   # (19g.2: made with someone's vessel parts)
                share["mine"], share["made_by"] = False, whose[:library.MAX_MADE_BY]
        share["unchanged"] = False
        if share["origin"] and share["origin"].get("hash"):
            try:
                share["unchanged"] = library.content_hash(libitems.export_bytes(thing)) == share["origin"]["hash"]
            except library.LibraryError:
                pass

    def send_share(self):
        self._stop_typing()
        share = self.share
        if share is None or share["pick"] is None:
            self._flash("Pick one of your things to share.", RED)
            return
        if share["unchanged"]:
            o = share["origin"]
            self._flash(f"That's already in the library, by {o['author']} #{o['code']}: change it first, or "
                        "share something of your own.", RED)
            return
        if not share["name"].strip():
            self._flash("Give it a name.", RED)
            return
        if share["mine"] is None:   # (19f.3)
            self._flash("Did you make this? Pick Yes or No.", RED)
            return
        if not share["mine"] and not share["made_by"].strip():
            self._flash("Say who made it: that's shown beside it.", RED)
            return
        if not share["author"].strip():
            self._flash("Give a name: it's shown beside everything shared from here.", RED)
            return
        if share["author"].strip() != self.author_name:
            self.author_name = share["author"].strip()[:30]
            if self.set_name:
                self.set_name(self.author_name)
        if self.welcome and not self.welcome.get("agreed"):
            self.panel = "rules"
            return
        thing = share["things"][share["pick"]]
        try:
            blob = libitems.export_bytes(thing)
            digest = library.check_item(share["kind"], blob, (self.welcome or {}).get("limits", {}).get("item_kb", 1024) * 1024)
        except library.LibraryError as err:
            self._flash(str(err), RED)
            return
        preview = libitems.preview(thing)
        import base64
        o = share["origin"]
        made_by = "" if share["mine"] else share["made_by"].strip()[:library.MAX_MADE_BY]
        description = share["description"].strip()
        if made_by and not (self.welcome or {}).get("credit"):   # (a library older than 19f.3 has no place for it)
            words = f"Art by {made_by}."
            if words.lower() not in description.lower():
                description = f"{words} {description}".strip()[:library.MAX_DESCRIPTION]
        offer = {"kind": share["kind"], "name": share["name"].strip(), "tags": share["tags"],
                 "description": description, "made": bool(share["mine"]), "made_by": made_by, "made_with": _version(), "size": len(blob),
                 "hash": digest, "replaces": share["replaces"]["id"] if share["replaces"] else None,
                 "based_on": {"id": o["id"], "name": o["author"], "code": o["code"]} if o else None,
                 "preview": base64.b64encode(preview).decode("ascii") if preview else "",
                 "agree": (self.welcome or {}).get("rules_version"), "author_name": self.author_name}
        self.busy = "Sharing..."
        self.client.upload(offer, blob)

    def drop_share(self):
        """Cancel: nothing is shared."""
        self.panel = self.share = None

    def agree(self):
        self.welcome["agreed"] = True
        self.client.send({"t": "lib_agree", "version": self.welcome.get("rules_version")})
        self.panel = "share" if self.share is not None else None
        if self.share is not None:
            self.send_share()

    # --- Typing ---

    def _start_typing(self, field):
        text = {"search": self.search}.get(field)
        if self.share is not None and field in ("name", "tags", "description", "author", "made_by"):
            text = self.share[field]
        self.typing = {"field": field, "text": text or ""}
        pygame.key.start_text_input()   # (20.5a fix 2: letters only come while it's on, and other boxes turn it off)

    def _stop_typing(self, commit=True):
        typing, self.typing = self.typing, None
        if typing is None:
            return
        pygame.key.stop_text_input()
        if not commit:
            return
        field, text = typing["field"], typing["text"]
        if field == "search":
            if text != self.search:
                self.search, self.page = text, 0
                self._ask_list()
        elif field in ("name", "tags", "description", "author", "made_by") and self.share is not None:
            self.share[field] = text
        elif field == "reason":
            self.reason = text

    LIMITS = {"search": 60, "name": library.MAX_NAME, "tags": 100, "description": library.MAX_DESCRIPTION,
              "reason": library.MAX_REASON, "author": 30, "made_by": library.MAX_MADE_BY}

    def _type(self, evt):
        typing = self.typing
        typing["text"] = clip_key(evt, typing["text"])   # (19e fix 2)
        if evt.type == pygame.TEXTINPUT:
            typing["text"] = (typing["text"] + evt.text)[:self.LIMITS[typing["field"]]]
        elif evt.key == pygame.K_BACKSPACE:
            typing["text"] = typing["text"][:-1]
        elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            field = typing["field"]
            self._stop_typing()
            if field == "reason":
                self.send_reason()
        elif evt.key == pygame.K_TAB:
            self._stop_typing()
        elif evt.key == pygame.K_ESCAPE:
            self._stop_typing(commit=False)
            if self.panel in ("report", "remove"):
                self.panel = None

    # --- Keys and the mouse ---

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type(evt)
            return
        if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
            if self.panel is not None:
                self.panel = None if self.panel != "rules" else ("share" if self.share else None)
                if self.panel is None:
                    self.share = None
            else:
                self.close()
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1:
            if self.typing is not None:
                self._stop_typing()
            item = self._hot_at(evt.pos)
            if item is not None and item.click is not None:
                item.click()
        elif evt.type == getattr(pygame, "MOUSEWHEEL", -1):
            up = int(round(getattr(evt, "precise_y", evt.y) or evt.y))
            sideways = int(round(getattr(evt, "precise_x", getattr(evt, "x", 0)) or getattr(evt, "x", 0) or 0))
            if TAB_STRIP.collidepoint(pygame.mouse.get_pos()):   # (19d fix 1) the tabs scroll sideways
                self.scroll_tabs(-80 * (up or -sideways))
                return
            if self.panel == "share" and PANEL.collidepoint(pygame.mouse.get_pos()):
                most = max(0, len(self.share["things"]) - LIST_ROWS)
                self.list_scroll = max(0, min(most, self.list_scroll - up))
            elif up and GRID.collidepoint(pygame.mouse.get_pos()) and self.pages > 1:
                self.set_page(self.page - (1 if up > 0 else -1))

    # --- Drawing ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_top(surface)
        self._draw_tabs(surface)
        if self.state == "failed":
            self._lines(surface, ["Couldn't reach the library.", "Check the master server in Settings (it's what "
                                  "join codes use too), and the internet connection."], GRID.x + 20, GRID.y + 20, GRID.width - 40)
        elif self.state == "connecting" and self.welcome is None:
            self._text(surface, "Connecting to the library...", (GRID.x + 20, GRID.y + 20), GREY)
        else:
            self._draw_search(surface)
            self._draw_grid(surface)
        if self.panel == "share":
            self._draw_share(surface)
        elif self.panel == "rules":
            self._draw_rules(surface)
        else:
            self._draw_details(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 6, TOP.bottom), (PANEL.left - 6, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    def _lines(self, surface, paragraphs, x, y, width, color=GREY, font=None, bottom: Any = None, most: Any = None):
        """bottom: nothing goes below it; most: lines for each paragraph. What doesn't fit ends in "...", and is
        shown whole while the mouse is over it."""
        font = font or self.small
        step = font.get_height() + 2
        for paragraph in paragraphs:
            lines, top = wrap_text(font, paragraph, width), y
            room = len(lines) if bottom is None else max(0, (bottom - y) // step)
            room = min(room, most or room)
            if len(lines) > room:
                lines = lines[:room]
                if lines:
                    lines[-1] = fit_text(font, lines[-1] + " ...", width)
                    self.hot.append(Hot(pygame.Rect(x, top, width, step * room), None, paragraph))
            for line in lines:
                self._text(surface, line, (x, y), color, font=font)
                y += step
            y += 4 if lines else 0
        return y

    def _draw_top(self, surface):
        self._text(surface, "Library", (12, 8), YELLOW, font=self.font)
        x = 12 + self._width("Library", self.font) + 20
        who = ""
        if self.welcome:
            you = self.welcome.get("you", {})
            who = (f"   as {you['name']} #{you.get('code', '')}" if you.get("name") else
                   f"   as #{you.get('code', '')} (no name yet)") + (" (owner)" if self.owner else "")
        self._text(surface, fit_text(self.small, f"on {self.server}{who}", 700), (x, 16), GREY)
        left, x = x, 1272
        for label, action, tip in (("Back", self.close, "Back (Escape)."),
                                   ("Rules", lambda: setattr(self, "panel", "rules"), "This library's rules.")):
            width = self._width(label) + 24
            x -= width + 6
            self._button(surface, (x, 9, width, 32), label, action, tip, enabled=label == "Back" or self.welcome is not None)
        if self.busy:   # (20.5b fix 1: up here, clear of Share something)
            self._text(surface, fit_text(self.small, self.busy, x - 20 - left - 700), (x - 12, 16), YELLOW, right=True)

    def _draw_tabs(self, surface):
        """(19d fix 1) The tabs in a strip that scrolls sideways (the mouse wheel over it, or < and >)
        when they don't all fit beside the panel, with the picked one underlined."""
        spots, total, room = self._tab_layout()
        fits = total <= TAB_STRIP.width
        inner = pygame.Rect(TAB_STRIP.x if fits else TAB_STRIP.x + TAB_ARROW + TAB_GAP, TAB_STRIP.y, room, TAB_STRIP.height)
        scroll = 0 if fits else round(self.tab_scroll)
        first = len(self.hot)
        surface.set_clip(inner)
        for tab, x, width in spots:
            rect = pygame.Rect(inner.x + x - scroll, inner.y, width, inner.height)
            if rect.right < inner.left or rect.left > inner.right:
                continue
            self._button(surface, rect, TAB_NAMES[tab], lambda t=tab: self.pick_tab(t),
                         {"mine": "What you've shared.", "reports": "Things players reported (only the owner sees this)."}
                         .get(tab, f"Shared {TAB_NAMES[tab].lower()}."), active=self.tab == tab)
            if self.tab == tab:
                surface.fill(YELLOW, (rect.x + 8, rect.bottom - 3, rect.width - 16, 2))
        surface.set_clip(None)
        for hot in self.hot[first:]:   # a tab cut off at the edge can only be clicked where it shows
            hot.rect = hot.rect.clip(inner)
        self.hot[first:] = [hot for hot in self.hot[first:] if hot.rect.width > 0]
        if fits:
            return
        most = self._most_scroll()
        for edge, way in ((inner.left, 1), (inner.right, -1)):   # a fade where more tabs are hidden
            if (way > 0 and scroll > 0) or (way < 0 and scroll < most):
                for i in range(16):
                    shade = pygame.Surface((1, inner.height))
                    shade.set_alpha(round(220 * (1 - i / 16)))
                    surface.blit(shade, (edge + way * i - (1 if way < 0 else 0), inner.y))
        self._button(surface, (TAB_STRIP.x, TAB_STRIP.y, TAB_ARROW, TAB_STRIP.height), "<", lambda: self._tab_step(-1),
                     "More tabs this way (or the mouse wheel over the tabs).", enabled=self.tab_target > 0)
        self._button(surface, (TAB_STRIP.right - TAB_ARROW, TAB_STRIP.y, TAB_ARROW, TAB_STRIP.height), ">",
                     lambda: self._tab_step(1), "More tabs this way (or the mouse wheel over the tabs).",
                     enabled=self.tab_target < most)

    def _draw_search(self, surface):
        y = 94
        if self.tab in library.KINDS:
            box = pygame.Rect(10, y, 330, 30)
            typing: Any = self.typing if self.typing is not None and self.typing["field"] == "search" else None
            pygame.draw.rect(surface, YELLOW if typing else DARK, box, width=1)
            text = (typing["text"] + "_") if typing else (self.search or "Search names, tags, authors...")
            self._text(surface, tail(self.small, text, box.width - 12) if typing else fit_text(self.small, text, box.width - 12),
                       (box.x + 6, box.y + 2), WHITE if typing or self.search else GREY)
            self.hot.append(Hot(box, lambda: self._start_typing("search"), "Type, then Enter."))
            self._button(surface, (348, y, 174, 30), "Newest" if self.sort == "newest" else "Most downloaded",
                         self.toggle_sort, "Newest first, or most downloaded first.", font=self.small)
            if self.pages > 1:
                self._button(surface, (532, y, 28, 30), "<", lambda: self.set_page(self.page - 1), "The page before.",
                             self.page > 0)
                self._text(surface, fit_text(self.small, f"{self.page + 1} of {self.pages}", 96), (610, y + 4), WHITE, center=True)
                self._button(surface, (660, y, 28, 30), ">", lambda: self.set_page(self.page + 1), "The next page.",
                             self.page < self.pages - 1)
        width = self._width("Share something") + 24
        self._button(surface, (GRID.right - width, y, width, 30), "Share something", self.start_share,
                     "Share one of your own things here.", enabled=self.welcome is not None and self.tab != "reports"
                     and not (self.welcome or {}).get("stopped"))

    def _preview(self, item):
        found = self.previews.get(item["id"])
        if found is None and item.get("preview"):
            import base64
            import io
            try:
                found = pygame.image.load(io.BytesIO(base64.b64decode(item["preview"])), "p.png")
            except (ValueError, pygame.error):
                found = False
            self.previews[item["id"]] = found
        return found or None

    def _draw_grid(self, surface):
        if not self.items:
            if not self.busy:
                words = {"mine": "Nothing shared from here yet. Share something puts one of your things in.",
                         "reports": "Nothing's reported."}.get(self.tab, "Nothing here yet." if not self.search
                                                               else "Nothing matches that.")
                known = (self.welcome or {}).get("kinds")   # (19f.2: a master server that isn't updated yet)
                if isinstance(known, list) and self.tab in library.KINDS and self.tab not in known:
                    words = f"This master server's version doesn't take {TAB_NAMES[self.tab]} yet: its owner can update it."
                self._lines(surface, [words], GRID.x + 10, GRID.y + 10, GRID.width - 20)
            return
        for i, item in enumerate(self.items[:COLS * ROWS]):
            x = GRID.x + (i % COLS) * (CARD_W + 10)
            y = GRID.y + (i // COLS) * (CARD_H + 8)
            card = pygame.Rect(x, y, CARD_W, CARD_H)
            chosen = self.selected is not None and self.selected["id"] == item["id"]
            surface.fill((20, 14, 34) if not chosen else (50, 34, 80), card)
            pygame.draw.rect(surface, YELLOW if chosen else DARK, card, width=1)
            picture = self._preview(item)
            box = pygame.Rect(x + 6, y + 6, CARD_W - 12, 110)
            if picture is not None:
                image = _fit(picture, box.width, box.height)
                surface.blit(image, (box.centerx - image.get_width() // 2, box.centery - image.get_height() // 2))
            else:
                self._text(surface, _titled(item["kind"]), (box.centerx, box.centery - 10), DARK, center=True)
            self._text(surface, fit_text(self.small, self.filter_text(item["name"]), CARD_W - 12), (x + 6, y + 120),
                       YELLOW if chosen else WHITE)
            by = library.credit(item, self.filter_text, short=True) + \
                (" (owner)" if item["author"].get("owner") and not item.get("made_by") else "")
            self._text(surface, fit_text(self.tiny, by, CARD_W - 12), (x + 6, y + 146), GREY, font=self.tiny)
            note = f"{item.get('downloads', 0)} downloads"
            if item.get("removed"):
                note, color = "Removed", RED
            elif item.get("hidden"):
                note, color = "Hidden: reported", WARN
            elif self.tab == "reports":
                note, color = f"{len(item.get('reports', []))} reports", WARN
            else:
                color = GREY
            self._text(surface, note, (x + 6, y + 164), color, font=self.tiny)
            self.hot.append(Hot(card, lambda it=item: self._select(it), ""))

    def _select(self, item):
        self.selected = item
        if self.panel in ("report", "remove"):
            self.panel = None

    def _small_button(self, surface, x, y, text, action, tip, enabled=True, active=False):
        width = self._width(text) + 24
        self._button(surface, (x, y, width, 30), text, action, tip, enabled, active)
        return x + width + 8

    def _draw_details(self, surface):
        x, y, width = PANEL.x, PANEL.y, PANEL.width - 6
        item = self.selected
        if item is None:
            words = ["Pick something to see more about it."]
            if self.welcome:
                limits = self.welcome.get("limits", {})
                words.append(f"Up to {limits.get('items', 50)} things can be shared here, each up to "
                             f"{limits.get('item_kb', 1024)} KB, {limits.get('per_day', 10)} a day.")
                if self.welcome.get("stopped"):
                    words.append("This server's owner has turned uploading off for this player.")
            self._lines(surface, words, x, y + 4, width)
            return
        box = pygame.Rect(x, y, width, 170)
        surface.fill((20, 14, 34), box)
        picture = self._preview(item)
        if picture is not None:
            image = _fit(picture, box.width - 10, box.height - 10)
            surface.blit(image, (box.centerx - image.get_width() // 2, box.centery - image.get_height() // 2))
        y = box.bottom + 6
        self._text(surface, fit_text(self.small, self.filter_text(item["name"]), width), (x, y), YELLOW)
        y += 28
        author = item["author"]
        if item.get("made_by"):   # (19f.3) someone else's work, credited
            self._text(surface, fit_text(self.small, library.credit(item, self.filter_text, short=True), width), (x, y), WHITE)
            y += 24
        by = ("shared " if item.get("made_by") else "") + f"by {self.filter_text(author['name'])} #{author['code']}" \
            + (" (owner)" if author.get("owner") else "")
        self._text(surface, fit_line(self.small, by, [self.filter_text(author["name"])], width), (x, y), GREY if item.get("made_by") else WHITE)
        y += 28
        facts = [f"{_titled(item['kind'])}, version {item.get('version', 1)}, {max(1, item.get('size', 0) // 1024)} KB, "
                 f"{item.get('downloads', 0)} downloads",
                 f"Made with {item.get('made_with') or '?'}, {time.strftime('%d %b %Y', time.localtime(item.get('updated', 0)))}"]
        if item.get("tags"):
            facts.append("Tags: " + ", ".join(self.filter_text(t) for t in item["tags"]))
        if item.get("based_on"):
            b = item["based_on"]
            facts.append(f"Based on {b.get('name', '?')} #{b.get('code', '')}'s")
        bottom = PANEL.bottom - (160 if self.panel in ("report", "remove") else 84)   # (20.5b fix 1: clear of the buttons)
        reports = self.tab == "reports"
        y = self._lines(surface, facts, x, y, width, font=self.tiny, bottom=bottom, most=1 if reports else None)
        if item.get("description"):
            y = self._lines(surface, [self.filter_text(item["description"])], x, y, width, WHITE, font=self.tiny, bottom=bottom,
                            most=2 if reports else None)
        if libitems.newer_game(item.get("made_with")):
            y = self._lines(surface, [f"Made with a newer version ({item['made_with']}): some of it may not work here."],
                            x, y, width, WARN, font=self.tiny, bottom=bottom)
        if item.get("removed"):
            y = self._lines(surface, [f"Removed: {item['removed'].get('reason', '')}"], x, y, width, RED, font=self.tiny, bottom=bottom)
        elif item.get("hidden"):
            y = self._lines(surface, ["Hidden while the server's owner checks reports about it."], x, y, width, WARN,
                            font=self.tiny, bottom=bottom)
        if reports:
            for report in item.get("reports", [])[:4]:
                y = self._lines(surface, [f"{report['by']}: {report['reason']}"], x, y, width, WHITE, font=self.tiny, bottom=bottom, most=2)
        if self.panel in ("report", "remove"):
            self._draw_reason(surface, x, max(y, PANEL.bottom - 150), width)
            return
        y = PANEL.bottom - 76
        bx = x
        if self.tab == "reports":
            bx = self._small_button(surface, bx, y, "Remove", self.remove, "Take it out of the library, with a reason "
                                    "(its author is told).")
            self._small_button(surface, bx, y, "Put back", lambda: self.put_back(item),
                               "It's fine: clear the reports and list it again.")
            stopped = item.get("stopped")
            self._small_button(surface, x, y + 36, "Let them upload" if stopped else "Stop this player uploading",
                               lambda: self.stop_uploading(item, not stopped),
                               "Whether its author may share things here.")
            return
        if self.tab == "mine":
            if not item.get("removed"):
                bx = self._small_button(surface, bx, y, "Update", lambda: self.start_share(replaces=item),
                                        "Share a new version of it (people who got it keep theirs).")
            self._small_button(surface, bx, y, "Delete", lambda: self.delete(item), "Take it out of the library.",
                               enabled=not item.get("removed"))
            return
        have = libitems.got_version(item, self.server)
        allowed = not self.only or item["kind"] in self.only
        label = "Get" if have is None else "Update" if item.get("version", 1) > have else "Get again"
        bx = self._small_button(surface, bx, y, label, lambda: self.get(item),
                                "Bring it into the game, the way Import does." if allowed else
                                "This can't be got here: use Create > Library.", enabled=allowed and not self.busy)
        if item["kind"] == "voice":
            bx = self._small_button(surface, bx, y, "Play", lambda: self.play_voice(item), "Hear it.",
                                    enabled=not self.busy)
        if not item.get("mine"):
            self._small_button(surface, bx, y, "Report", self.report,
                               "Tell the server's owner something's wrong with it (no credit, rude...).")
        if self.owner and not item.get("mine"):
            self._small_button(surface, x, y + 36, "Remove", self.remove, "Take it out of the library (as its owner).")

    def _draw_reason(self, surface, x, y, width):
        title = "Why report it?" if self.panel == "report" else "Why is it being removed? (its author sees this)"
        y = self._lines(surface, [title], x, y, width, WHITE)
        box = pygame.Rect(x, y, width, 30)
        typing: Any = self.typing if self.typing is not None and self.typing["field"] == "reason" else None
        pygame.draw.rect(surface, YELLOW if typing else DARK, box, width=1)
        text = (typing["text"] + "_") if typing else getattr(self, "reason", "")
        self._text(surface, tail(self.tiny, text, box.width - 10), (box.x + 5, box.y + 6), WHITE, font=self.tiny)
        self.hot.append(Hot(box, lambda: self._start_typing("reason"), "Type the reason, then Enter."))
        y += 40
        bx = self._small_button(surface, x, y, "Report" if self.panel == "report" else "Remove", self.send_reason,
                                "Send it.")
        self._small_button(surface, bx, y, "Cancel", lambda: setattr(self, "panel", None), "Don't.")

    def _field(self, surface, x, y, width, label, field, tip, height=30):
        self._text(surface, label, (x, y + 4), GREY, font=self.tiny)
        box = pygame.Rect(x + 96, y, width - 96, height)
        typing: Any = self.typing if self.typing is not None and self.typing["field"] == field else None
        pygame.draw.rect(surface, YELLOW if typing else DARK, box, width=1)
        text = (typing["text"] + "_") if typing else self.share[field]
        if height > 30:
            lines = wrap_text(self.tiny, text, box.width - 10)[-3:]
            for i, line in enumerate(lines):
                self._text(surface, line, (box.x + 5, box.y + 4 + i * 18), WHITE, font=self.tiny)
        else:
            self._text(surface, tail(self.tiny, text, box.width - 10), (box.x + 5, box.y + 6), WHITE, font=self.tiny)
        self.hot.append(Hot(box, lambda: self._start_typing(field), tip))
        return y + height + 6

    def _draw_share(self, surface):
        share = self.share
        x, y, width = PANEL.x, PANEL.y, PANEL.width - 6
        title = f"Update {share['replaces']['name']}" if share["replaces"] else "Share something"
        self._text(surface, fit_text(self.small, title, width), (x, y), YELLOW)
        y += 32
        if not share["replaces"]:
            self._button(surface, (x, y, 28, 28), "<", lambda: self.share_kind(-1), "Another kind.")
        self._text(surface, library.NAMES[share["kind"]], (x + width // 2, y + 2), WHITE, center=True)
        if not share["replaces"]:
            self._button(surface, (x + width - 28, y, 28, 28), ">", lambda: self.share_kind(1), "Another kind.")
        y += 34
        things = share["things"]
        rect = pygame.Rect(x, y, width, LIST_ROWS * 24 + 4)
        surface.fill((10, 4, 22), rect)
        pygame.draw.rect(surface, DARK, rect, width=1)
        if not things:
            self._lines(surface, [f"You have no {library.NAMES[share['kind']].lower()} of your own to share (built-in "
                                  "ones can't be)."], x + 6, y + 6, width - 12, font=self.tiny)
        for row, i in enumerate(range(self.list_scroll, min(len(things), self.list_scroll + LIST_ROWS))):
            line = pygame.Rect(x + 1, y + 2 + row * 24, width - 2, 23)
            if share["pick"] == i:
                surface.fill((60, 40, 90), line)
            self._text(surface, fit_text(self.tiny, things[i].label, width - 12), (line.x + 5, line.y + 3),
                       YELLOW if share["pick"] == i else WHITE, font=self.tiny)
            self.hot.append(Hot(line, lambda n=i: self.pick_thing(n), ""))
        y = rect.bottom + 6
        if share["origin"]:
            o = share["origin"]
            words = (f"That's {o['author']} #{o['code']}'s {o['name']}, unchanged: it's in the library already."
                     if share["unchanged"] else f"Changed from {o['author']} #{o['code']}'s {o['name']}: it'll say "
                     "it's based on theirs.")
            y = self._lines(surface, [words], x, y, width, RED if share["unchanged"] else GREY, font=self.tiny)
        y = self._field(surface, x, y, width, "Name", "name", f"Up to {library.MAX_NAME} letters.")
        y = self._field(surface, x, y, width, "Tags", "tags", "A few words to find it by, like: kris grass castle.")
        y = self._field(surface, x, y, width, "Description", "description",
                        f"Optional: up to {library.MAX_DESCRIPTION} letters.", height=62)
        y = self._made_row(surface, x, y, width)   # (19f.3)
        code = (self.welcome or {}).get("you", {}).get("code", "")
        self._field(surface, x, y, width, "Name", "author",
                    f"Shown beside everything shared from here, with the code #{code}: nobody else can have that code.")
        y = PANEL.bottom - 40
        bx = self._small_button(surface, x, y, "Update it" if share["replaces"] else "Share it", self.send_share,
                                "Put it in the library.", enabled=share["pick"] is not None and not self.busy)
        self._small_button(surface, bx, y, "Cancel", self.drop_share,
                           "Don't share anything.")

    def _made_row(self, surface, x, y, width):
        """(19f.3) "Did you make this?", and who did when it wasn't you."""
        share = self.share
        kept = bool(share["origin"] and share["origin"].get("made_by"))   # (someone else's from the library: it stays)
        self._text(surface, "Did you make this?", (x, y + 4), GREY, font=self.tiny)
        bx = x + self.tiny.size("Did you make this?")[0] + 12
        for value, label in ((True, "Yes"), (False, "No")):
            on = share["mine"] is value
            w = self.tiny.size(label)[0] + 18
            self._button(surface, (bx, y, w, 26), label, lambda v=value: share.update(mine=v),
                         "You made it yourself." if value else "Someone else did: they get the credit, and who "
                         "shared it is shown too.", active=on, enabled=not kept, font=self.tiny)
            bx += w + 8
        y += 32
        if share["mine"] is False:
            if kept:
                return self._lines(surface, [f"Made by {self.filter_text(share['made_by'])}: that credit stays with every copy."],
                                   x, y, width, WHITE, font=self.tiny)
            y = self._field(surface, x, y, width, "Made by", "made_by", "Who made it (an artist, a game, a site): shown as "
                            "\"Art by ..., shared by ...\".")
        return y

    def _draw_rules(self, surface):
        x, y, width = PANEL.x, PANEL.y, PANEL.width - 6
        self._text(surface, "The library's rules", (x, y), YELLOW)
        y += 32
        welcome = self.welcome or {}
        y = self._lines(surface, [f"{i + 1}. {r}" for i, r in enumerate(welcome.get("rules", library.DEFAULT_RULES))],
                        x, y, width, WHITE, font=self.tiny)
        if welcome.get("contact"):
            self._lines(surface, [f"To ask for something to be taken down: {welcome['contact']}"], x, y + 4, width,
                        GREY, font=self.tiny)
        y = PANEL.bottom - 40
        if self.share is not None and not welcome.get("agreed"):
            bx = self._small_button(surface, x, y, "Agree and share", self.agree, "If they change, they're asked about again.")
            self._small_button(surface, bx, y, "Cancel", lambda: setattr(self, "panel", "share"), "Not now.")
        else:
            self._small_button(surface, x, y, "Close", lambda: setattr(self, "panel", "share" if self.share else None),
                               "Back.")


def _fit(surface, w, h):
    sw, sh = surface.get_size()
    scale: Any = min(w / sw, h / sh)
    scale = max(1, int(scale)) if scale >= 1 else scale
    return pygame.transform.scale(surface, (max(1, int(sw * scale)), max(1, int(sh * scale))))


def _version():
    import versions
    return versions.VERSION
