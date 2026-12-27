"""The shop editor (step 16d): make and change a world's shops (Create > Shops), or a server's
own shops (live, from the room editor's shopkeeper).

    editor = ShopEditor(font, small, panel)
    editor.open(place, shop_id, data, ask=ask, on_exit=on_exit, saved=None, parties=[...],
                on_try=..., pick_png=..., server=None)
    each frame: editor.update(dt, keys); editor.draw(surface)
    events:     editor.handle_event(evt);  a file dropped on the window: editor.drop(path)

place: a shoplib place. on_exit(shop_id) when it closes. on_try(model, party, money) shows
the shop as it is now (nothing is kept); the game calls editor.back() afterwards.
parties: [(key, label)] for who tries it. server: for a server's shop, an object with
shops (the server's {id: shop}) and save(shop_id, data): nothing is written to the world;
the answer comes back through editor.server_answer(ok, words).

The screen: a top bar (name; Undo, Redo, Save, Back), on the left the shop screen as players
will see it (drawn smaller: the tab you're on decides what it shows), under it who tries it
and with how much money, and "Try it"; on the right the tabs: Shop (the shopkeeper's look,
the background, music and voice), Sells, Buys, Talk (topics, made like the room editor's
talk) and Lines (what the shopkeeper says).
"""
import copy
import time
from types import SimpleNamespace
from typing import Any

import pygame

import shoplib as lib
import worldfiles as wf
from editorkit import DARK, OK, RED, WARN, History, Hot, held_ctrl, held_shift
from formeditor import FormEditor
from items import ItemBook
from paths import FONTS_DIR, VOICES_DIR
from roomeditor import _CONDITION, RoomEditor
from shopscreen import ShopScreen, WorldShopView
from spritelib import SpriteLibrary
from ui import GREY, WHITE, YELLOW, fit_text, wrap_text
from worlds import World, WorldError, read_manifest

TOP = pygame.Rect(0, 0, 1280, 50)
VIEW = pygame.Rect(0, 51, 766, 431)
STRIP_Y = 494
NOTES = pygame.Rect(14, 540, 738, 174)
PANEL = pygame.Rect(776, 56, 498, 658)
TABS = ("Shop", "Sells", "Buys", "Talk", "Lines")
TAB_HELP = {"Shop": "The shopkeeper's look, the background, music and voice.",
            "Sells": "What it sells, for how much, and how many of each.",
            "Buys": "What it buys from players, and for how much.",
            "Talk": "Topics the player can pick to talk about.",
            "Lines": "What the shopkeeper says (each starts with the game's own words)."}
LABEL_W = 150
ROW = 36
DRAFT_EVERY = 60.0
NUMBERS = {
    "price": ("Price", 1, lib.MAX_PRICE, 1, True, "worth", "What one costs (worth: the item's worth)."),
    "stock": ("Stock", 1, lib.MAX_STOCK, 1, True, "any", "How many each character can buy (any: as many as they "
              "like)."),
    "buy_price": ("Price", 1, lib.MAX_PRICE, 1, True, "half", "What it gives for one (half: half the item's worth)."),
    "money": ("Money", 0, lib.MAX_PRICE, 50, True, None, "The money you have when you try it."),
    "count": ("How many", 1, 99, 1, True, None, "How many of the item."),
    "amount": ("Money", -lib.MAX_PRICE, lib.MAX_PRICE, 5, True, None, "Money given (or taken, below 0)."),
}
NUMBER_START = {"price": 10, "stock": 5, "buy_price": 5, "count": 1, "amount": 10}
REFILL_NAMES = {None: "Never", 1: "After 1 min", 5: "After 5 min", 10: "After 10 min", 30: "After 30 min",
                60: "After 1 h", 240: "After 4 h"}
BUYS_NAMES = {"nothing": "Nothing", "everything": "Anything (not key items)", "only": "Only these"}


class _Files:
    check_name, save, save_draft, drop_draft, clean = (staticmethod(lib.check_name), staticmethod(lib.save_shop),
                                                       staticmethod(lib.save_draft), staticmethod(lib.drop_draft),
                                                       staticmethod(lib.clean))


FILES = _Files()


class _ServerFiles:
    """A server's shop: saved by sending it (nothing is written here, no drafts)."""

    def __init__(self, editor, server):
        self.editor, self.server = editor, server
        self.clean = lib.clean

    def check_name(self, name, _place, editing=None):
        name = " ".join(name.split())
        if not name:
            return None, "Give the shop a name."
        if len(name) > lib.MAX_NAME:
            return None, f"Names can be up to {lib.MAX_NAME} letters."
        shop_id = editing or lib.slug(name)
        if editing is None and shop_id in self.server.shops:
            return None, f"The server already has a shop called {self.server.shops[shop_id]['name']}. Pick another name."
        return shop_id, ""

    def save(self, _place, shop_id, data, **_old):
        self.server.save(shop_id, lib.clean(data))

    def save_draft(self, *_args):
        pass

    def drop_draft(self, *_args):
        pass


class ShopEditor(FormEditor):
    flash_area = VIEW
    NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL, LABEL_W, ROW = NUMBERS, NUMBER_START, TABS, TAB_HELP, PANEL, LABEL_W, ROW
    TEXT_LIMIT = lib.MAX_LINE_TEXT
    NOUN = "shop"
    TALK_EFFECTS = lib.TALK_EFFECTS
    staff = True
    only = None
    room_id = None
    # (the talk pages are made with the room editor's rows)
    page_rows: Any = RoomEditor.page_rows
    move_page: Any = RoomEditor.move_page
    effect_row: Any = RoomEditor.effect_row
    ask: Any
    on_exit: Any
    on_try: Any
    server_files: Any
    parties: list
    party: str
    money: int
    history: Any
    scroll: dict
    time: float
    last_draft: float
    world: Any

    def __init__(self, font, small, panel):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.hot = []
        self.model = {}
        self.place = None
        self.server = None
        self.pick_png = None
        self.preview = ShopScreen(font, small, panel)
        self.scene = pygame.Surface((1280, 720))
        self.library = SpriteLibrary(font, small)

    @property
    def dirty(self):
        """(A built-in world's is only looked at: leaving never asks about saving it.)"""
        return not self.place.read_only and super().dirty

    def _files(self) -> Any:
        return self.server_files if self.server is not None else FILES

    # --- Opening and closing ---

    def open(self, place, shop_id, data, ask, on_exit, saved=None, parties=(("default", "Default (LV 1)"),),
             on_try=None, pick_png=None, server=None):
        self.place, self.item_id = place, shop_id
        self.ask, self.on_exit, self.on_try, self.pick_png = ask, on_exit, on_try, pick_png
        self.server = server
        self.server_files = _ServerFiles(self, server) if server is not None else None
        self.SAVED_AS = "Sent {id} to the server..." if server is not None else FormEditor.SAVED_AS
        self.parties = list(parties) or [("default", "Default (LV 1)")]
        self.party = self.parties[0][0]
        self.money = 500
        self.model = _normal(data)
        self.saved = _normal(saved) if saved is not None else (copy.deepcopy(self.model) if shop_id else None)
        self.history = History(self.model)
        self.tab = 0
        self.scroll = {t: 0 for t in TABS}
        self.typing = None
        self.shown = None
        self.time = 0.0
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self.last_draft = time.time()
        self.world_warned = server is not None   # (a server's shop doesn't change the world)
        self.away = False
        self._load_world()
        self.visible = True
        self._changed(commit=False)

    def _load_world(self):
        root = self.place.world_root
        try:
            self.world = World(read_manifest(root, self.place.read_only))
        except WorldError:
            self.world = None
        offer = lib.offer(self.place)
        self.items = ItemBook(root)
        root_faces = sorted({p.stem for p in (root / "faces").glob("*.png")})
        self.offer = SimpleNamespace(
            items=[(i, n) for i, n, _k, _w in offer["items"]], sprites=offer["sprites"],
            backgrounds=offer["backgrounds"], music=offer["music"],
            voices=[n for n, _w in wf.audio_names(root / "voices", VOICES_DIR, wf.SOUND_SUFFIXES)],
            faces=root_faces, battles=[], enemies=[], rooms=[], scripts=[], companions=[],
            spawns_of=lambda room, model: [])

    def back(self):
        """After Try it: as it was."""
        self.away = False
        self.visible = True
        self._changed(commit=False)

    def try_it(self):
        self._stop_typing()
        if self.on_try is None or self.world is None:
            return
        self.away = True
        self.visible = False
        self.on_try(copy.deepcopy(self.model), self.party, self.money)

    def _older_note(self):
        manifest = wf.read_json(self.place.world_root / "manifest.json")
        version = manifest.get("format_version", 1) if isinstance(manifest, dict) else 1
        return "" if version >= lib.WORLD_FORMAT else \
            " Copies of the game older than 16d won't open it any more (they can't show shops)."

    def server_answer(self, ok, words):
        """(A server's shop) the server's answer to Save."""
        if ok:
            self.saved = copy.deepcopy(self.model)
        self._flash(words, OK if ok else RED)

    # --- Changes ---

    def _changed(self, commit=True, merge=None):
        if commit:
            self.history.commit(self.model, merge)
        shop, problems = lib.check_shop(self.model, "shop")
        self.shop = shop
        self.problems = [p.split(": ", 1)[-1] for p in problems]
        for line in shop.get("sells", []):
            if line["item"] not in self.items.items:
                self.problems.append(f"It sells {line['item']}, which isn't in the world's items.")
            elif not lib.sell_price(line, self.items):
                self.problems.append(f"{self.items.items[line['item']].name} has no worth: give it a price, or it "
                                     "can't be bought.")
        self._preview()

    def _preview(self):
        """The shop screen as players will see it, for the tab you're on."""
        if self.world is None:
            return
        state = self.world.new_state()
        state.change("money", set_to=self.money)
        view = WorldShopView("preview", self.shop, self.world, state)
        screen = self.preview
        screen.open(view)
        tab = TABS[self.tab]
        if tab == "Sells" and self.shop.get("sells"):
            screen.enter_mode("buy")
        elif tab == "Talk" and view.topics():
            screen.enter_mode("talk")
        elif tab == "Lines" and self.shown is not None and self.shown[0] in lib.LINES:
            key, text = self.shown
            if key in ("greeting", "menu", "bye"):
                screen.say_text(text or " ")
            else:
                screen.mode = "buy" if key in ("buy", "thanks", "poor", "sold_out") else \
                    "talk" if key == "talk" else "sell_kind"
                screen.enter_mode(screen.mode, text or " ")
                if key in ("thanks", "poor", "sold_out", "sold", "refuse"):
                    screen.tell_text(text or " ")
        if screen.box.active:
            screen.box.finish_page()

    def _switch(self, index):
        super()._switch(index)
        self._preview()

    def _type_event(self, evt):
        super()._type_event(evt)
        typing = self.typing
        if typing is not None and typing["kind"] == "condition":   # (a flag, maybe with ! first)
            text = _CONDITION.sub("", typing["text"].replace(" ", "_"))
            typing["text"] = text[:1] + text[1:].replace("!", "")
        if TABS[self.tab] == "Lines":
            self._preview()

    # --- Each frame, input ---

    def update(self, dt, keys):
        if self.library.visible:
            self.library.update(dt, keys)
            return
        if not self.visible:
            return
        now = time.time()
        self.time = self.time + dt
        self.preview.time = self.preview.time + dt
        if self.server is None and self.dirty and now - self.last_draft >= DRAFT_EVERY:
            self.last_draft = now
            lib.save_draft(self.place, self.item_id, self.model)
        self._hover(dt)

    def handle_event(self, evt):
        if self.library.visible:
            self.library.handle_event(evt)
            return
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            ctrl, shift = held_ctrl(), held_shift()
            if evt.key == pygame.K_ESCAPE:
                self.leave()
            elif ctrl and evt.key == pygame.K_s:
                self.save()
            elif ctrl and evt.key == pygame.K_z:
                self.redo() if shift else self.undo()
            elif ctrl and evt.key == pygame.K_y:
                self.redo()
        elif evt.type == pygame.MOUSEBUTTONDOWN and evt.button in (1, 3):
            if self.typing is not None:
                self._stop_typing()
            self._press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEWHEEL and PANEL.collidepoint(pygame.mouse.get_pos()):
            tab = TABS[self.tab]
            self.scroll[tab] = max(0, self.scroll[tab] - evt.y * self.ROW)

    def drop(self, path):
        if self.library.visible:
            self.library.drop(path)
        elif str(path).lower().endswith(".png") and self.server is None:
            self._import_background(path)
        else:
            self._flash("Drop a PNG here to use it as the background." if self.server is None else
                        "A server's shop uses the world's backgrounds.", GREY)

    # --- Drawing ---

    def draw(self, surface):
        if self.library.visible:
            self.library.draw(surface)
            return
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_view(surface)
        self._draw_strip(surface)
        self._draw_notes(surface)
        self._draw_panel(surface)
        self._draw_top(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 5, TOP.bottom), (PANEL.left - 5, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    def _draw_top(self, surface):
        y = 9
        writable = not self.place.read_only
        buttons = [("Undo", self.undo, self.history.can_undo, "Undo (Ctrl+Z)."),
                   ("Redo", self.redo, self.history.can_redo, "Redo (Ctrl+Y)."),
                   ("Save", self.save, writable, "Save it (Ctrl+S)." if self.server is None else
                    "Send it to the server: shopkeepers using it change at once (Ctrl+S)."),
                   ("Back", self.leave, True, "Back (Escape).")]
        right = 1274
        for text, action, enabled, tip in reversed(buttons):
            width = self._width(text) + 16
            self._button(surface, (right - width, y - 3, width, 36), text, action, tip, enabled=enabled)
            right -= width + 2
        self._text_box(surface, pygame.Rect(8, y - 1, 300, 32), ("name",),
                       "The shop's name, for you and the shop list; its file name comes from it.", limit=lib.MAX_NAME)
        if self.server is not None:
            where = f"The server's shop {self.item_id}" if self.item_id else "A new server shop (not sent yet)"
        else:
            where = f"{self.place.name}: shops/{self.item_id}.json" if self.item_id else \
                f"{self.place.name}: not saved yet"
        if self.place.read_only:
            where += " (a built-in world: look only)"
        elif self.dirty and self.item_id:
            where += " (changed)"
        self._text(surface, fit_text(self.small, where, right - 340), (322, y + 2), GREY)

    def _draw_view(self, surface):
        self.scene.fill((0, 0, 0))
        if self.world is not None:
            self.preview.draw(self.scene)
        small = pygame.transform.scale(self.scene, VIEW.size)
        surface.blit(small, VIEW)
        self._text(surface, "Preview", (VIEW.x + 8, VIEW.y + 4), GREY, font=self.tiny)
        self.hot.append(Hot(VIEW, None, "The shop as players see it. The tab you're on decides what it shows; "
                                        "Try it lets you shop in it."))

    def _draw_strip(self, surface):
        y = STRIP_Y
        w = self._text(surface, "Try as", (14, y + 2), GREY)
        tip = "Who you are when you try it: a new character, or one of yours (a copy: nothing is kept)."
        self.hot.append(Hot((14, y, w, 30), None, tip))
        keys = [k for k, _l in self.parties]
        self._cycle(surface, pygame.Rect(14 + w + 10, y, 260, 30), self.party, dict(self.parties),
                    lambda d: setattr(self, "party", keys[(keys.index(self.party) + d) % len(keys)]), tip)
        x = 14 + w + 10 + 270
        w = self._text(surface, "Money", (x, y + 2), GREY)
        self.hot.append(Hot((x, y, w, 30), None, NUMBERS["money"][6]))
        self._money_box(surface, x + w + 8, y)
        self._button(surface, (VIEW.right - 120, y - 2, 106, 34), "Try it", self.try_it,
                     "Shop in it as it is now (nothing is kept). Back here afterwards.",
                     enabled=self.on_try is not None and self.world is not None)

    def _money_box(self, surface, x, y):
        def step(direction):
            self.money = max(0, min(lib.MAX_PRICE, self.money + direction * (500 if held_shift() else 50)))
            self._preview()
        minus = pygame.Rect(x, y + 3, 22, 24)
        box = pygame.Rect(minus.right + 3, y, 90, 30)
        plus = pygame.Rect(box.right + 3, y + 3, 22, 24)
        for rect, sign in ((minus, -1), (plus, 1)):
            pygame.draw.rect(surface, GREY, rect, width=1)
            cx, cy = rect.center
            surface.fill(GREY, (cx - 5, cy - 1, 10, 2))
            if sign > 0:
                surface.fill(GREY, (cx - 1, cy - 5, 2, 10))
            self.hot.append(Hot(rect, lambda s=sign: step(s), "Pretend money for Try it (Shift: bigger steps)."))
        pygame.draw.rect(surface, DARK, box, width=1)
        self._text(surface, str(self.money), (box.centerx, box.y + 2), WHITE, center=True)

    def _draw_notes(self, surface):
        lines = [(p, RED) for p in self.problems]
        if not lines:
            sells = len(self.shop.get("sells", []))
            lines = [(f"It sells {sells} thing{'s' if sells != 1 else ''} and buys "
                      f"{BUYS_NAMES[self.shop['buys']].lower()}.", GREY)]
            if self.server is None:
                lines.append(("Place a shopkeeper for it in Create > Rooms (the Shop kind), or open it from a script "
                              f"with {{\"do\": \"shop\", \"shop\": \"{self.item_id or lib.slug(self.model.get('name', ''))}\"}}.",
                              GREY))
        y = NOTES.y
        for text, color in lines:
            for line in wrap_text(self.tiny, text, NOTES.width - 10):
                if y + 19 > NOTES.bottom:
                    break
                self._text(surface, line, (NOTES.x, y), color, font=self.tiny)
                y += 19

    # --- Tabs ---

    def _rows_shop(self):
        rows = [self._header("The shopkeeper")]

        def look(surface, x, y):
            tip = "How the shopkeeper looks on the shop screen (drawn large, idle)."
            self._label(surface, x, y, "Look", tip)
            looks = [("player", "player (the game's)")] + [(s, s) for s in self.offer.sprites if s != "player"]
            self._choice(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 146, 30), ("look",), looks, tip,
                         default="player")
            self._button(surface, (PANEL.right - 132, y, 126, 30), "Library...", self._open_library,
                         "Pick their look with moving previews: the world's, the game's, or one of yours (copied "
                         "into the world).", enabled=not self.place.read_only and self.server is None)
        rows.append((ROW, look))
        backgrounds = [(None, "None (dark)")] + [(b, b) for b in self.offer.backgrounds]
        rows.append(self._choice_row("Background", ("background",), backgrounds,
                                     "A picture behind the shopkeeper (the world's backgrounds/), drawn 1280x432."))
        if self.server is None:
            rows.append(self._buttons_row([("Import a picture...", self.import_background,
                                            "Add a PNG to the world's backgrounds/ and use it here (or drag a PNG onto "
                                            "the window).", not self.place.read_only)]))
        music = [(None, "The room's goes on"), ("", "Silence")] + [(n, n + ("" if w else " (game)"))
                                                                   for n, w in self.offer.music]
        rows.append(self._choice_row("Music", ("music",), music, "What plays in the shop. The room's goes on: no change."))
        voices = [(None, "The default voice"), ("", "Silent")] + [(v, v) for v in self.offer.voices]
        rows.append(self._choice_row("Voice", ("voice",), voices, "The voice the shopkeeper's letters make (voices/)."))
        rows.append(self._note("The shopkeeper standing in a room is placed with Create > Rooms (the Shop kind): "
                               "it can look different there."))
        return rows

    def _open_library(self):
        self._stop_typing()

        def picked(name):
            if name:
                self._load_world()
                self._set(("look",), name)
        self.library.open(self.place.world_root, picked, current=self.model.get("look"), ask=self.ask,
                          pick_png=self.pick_png, read_only=self.place.read_only)

    def import_background(self):
        if self.pick_png is None:
            self._flash("Drag a PNG onto this window to use it as the background.", GREY)
            return
        path = self.pick_png()
        if path is not None:
            self._import_background(path)

    def _import_background(self, path):
        import battlelib
        self._stop_typing()
        name, exists = battlelib.background_name(self.place, path)

        def go():
            try:
                battlelib.import_background(self.place, path, name)
            except ValueError as err:
                self._flash(str(err), RED)
                return
            self._load_world()
            self._set(("background",), name)
            self._flash(f"Added backgrounds/{name}.png to {self.place.name} and set it as the background.", OK)
        if exists:
            self.ask(f"{self.place.name} already has a background called {name}. Replace it?",
                     [("Replace", go), ("Cancel", None)])
        else:
            go()

    def _rows_sells(self):
        rows = [self._header("Sells", f"up to {lib.MAX_LINES}")]
        lines = self.model["sells"]
        items = self.offer.items
        for i in range(len(lines)):
            def item_row(surface, x, y, n=i):
                names = dict(items)
                current = lines[n].get("item")
                options = items + ([(current, f"{current} (missing)")] if current and current not in names else [])
                self._choice(surface, pygame.Rect(x, y, PANEL.width - 56, 30), ("sells", n, "item"), options,
                             "Which item.")
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(("sells",), n),
                             "Stop selling it.")

            def numbers_row(surface, x, y, n=i):
                self._text(surface, "Price", (x + 24, y + 4), GREY, font=self.tiny)
                self._number(surface, x + 70, y, ("sells", n, "price"), "price", width=90)
                self._text(surface, "Stock", (x + 258, y + 4), GREY, font=self.tiny)
                self._number(surface, x + 322, y, ("sells", n, "stock"), "stock", width=70)
            rows.append((ROW, item_row))
            rows.append((ROW + 4, numbers_row))
        unused = [i for i, _n in items if i not in {line.get("item") for line in lines}]
        rows.append(self._buttons_row([("Add something to sell", lambda: self._add(("sells",), {"item": unused[0]},
                                                                                   lib.MAX_LINES),
                                        f"Another item ({lib.MAX_LINES} at most).",
                                        bool(unused) and len(lines) < lib.MAX_LINES)]))
        if not items:
            rows.append(self._note("This world has no items yet: make some in Create > Items.", WARN))
        if any(line.get("stock") for line in lines):
            rows.append(self._choice_row("Refills", ("refill",), list(REFILL_NAMES.items()),
                                         "When a character has bought all of something, it's back: never, or after "
                                         "some minutes."))
        rows.append(self._note("A price left at worth is the item's worth (Create > Items). Stock is per character, "
                               "like chests: any means as many as they like."))
        return rows

    def _rows_buys(self):
        rows = [self._header("Buys"),
                self._choice_row("Buys", ("buys",), list(BUYS_NAMES.items()),
                                 "What it buys from players: nothing, anything but key items, or only the items "
                                 "below.", default="everything")]
        mode = self.model.get("buys", "everything")
        if mode == "nothing":
            rows.append(self._note("Sell is greyed out in this shop."))
            return rows
        lines = self.model["buy_prices"]
        rows.append(self._header("Its own prices" if mode == "everything" else "What it buys"))
        for i in range(len(lines)):
            def draw(surface, x, y, n=i):
                self._choice(surface, pygame.Rect(x, y, 260, 30), ("buy_prices", n, "item"), self.offer.items,
                             "Which item.")
                self._number(surface, x + 268, y, ("buy_prices", n, "price"), "buy_price", width=70)
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x", lambda: self._remove(("buy_prices",), n),
                             "Take it off the list.")
            rows.append((ROW, draw))
        unused = [i for i, _n in self.offer.items if i not in {line.get("item") for line in lines}]
        rows.append(self._buttons_row([("Add an item", lambda: self._add(("buy_prices",), {"item": unused[0]},
                                                                         lib.MAX_LINES),
                                        "An item with its own price." if mode == "everything" else "Another item it buys.",
                                        bool(unused) and len(lines) < lib.MAX_LINES)]))
        rows.append(self._note("Half: half the item's worth. Key items are never bought, and an item with no worth "
                               "is only bought at a price set here."))
        return rows

    def _rows_talk(self):
        rows = [self._header("Talk", f"up to {lib.MAX_TOPICS} topics")]
        topics = self.model["talk"]
        for t in range(len(topics)):
            def head(surface, x, y, which=t):
                self._text(surface, f"Topic {which + 1}", (x, y + 6), YELLOW)
                bx = PANEL.right - 156
                for text, action, tip, enabled in (
                        ("Up", lambda: self._move_item(("talk",), which, -1), "Move it up the list.", which > 0),
                        ("Down", lambda: self._move_item(("talk",), which, 1), "Move it down.", which < len(topics) - 1),
                        ("x", lambda: self._remove(("talk",), which), "Remove this topic.", True)):
                    width = self._width(text) + 12
                    self._button(surface, (bx, y + 4, width, 30), text, action, tip, enabled=enabled)
                    bx += width + 2
            rows.append((ROW + 4, head))
            rows.append(self._text_row("Name", ("talk", t, "name"), "What the topic is called in the Talk list.",
                                       preview=None))

            def condition(surface, x, y, which=t):
                tip = "A flag: the topic is only offered while it's set (! in front: while it isn't). Empty: always."
                self._label(surface, x, y, "Only when", tip)
                self._text_box(surface, pygame.Rect(x + LABEL_W, y, PANEL.width - LABEL_W - 12, 30), ("talk", which, "if"),
                               tip, limit=65, kind="condition")
            rows.append((ROW, condition))
            pages = self._get(("talk", t, "pages")) or []
            for n in range(len(pages)):
                rows += self.page_rows(("talk", t, "pages"), n, len(pages))
            rows.append(self._buttons_row([("Add a page", lambda which=t: self._add(("talk", which, "pages"), {"text": "* ..."},
                                                                                    20),
                                            "Another page in this topic.", len(pages) < 20)]))
        rows.append(self._buttons_row([("Add a topic", lambda: self._add(("talk",), {"name": f"Topic {len(topics) + 1}",
                                                                                     "pages": [{"text": "* ..."}]},
                                                                         lib.MAX_TOPICS),
                                        f"Something to talk about ({lib.MAX_TOPICS} at most).",
                                        len(topics) < lib.MAX_TOPICS)]))
        if not topics:
            rows.append(self._note("No topics: Talk is greyed out in this shop."))
        rows.append(self._note("Effects can set and clear flags, give and take items and money, and heal (no battles "
                               "or rooms from a shop)."))
        return rows

    def _rows_lines(self):
        rows = [self._header("Lines", "what the shopkeeper says")]
        for key, (what, default) in lib.LINES.items():
            def label(surface, x, y, its_what=what):
                self._text(surface, its_what, (x, y + 10), GREY, font=self.tiny)
            rows.append((28, label))

            def box(surface, x, y, its_key=key, its_default=default, its_what=what):
                self._text_box(surface, pygame.Rect(x, y, PANEL.width - 50, 30), ("lines", its_key),
                               f"{its_what}. The game's own words: {its_default!r}".replace("\\n", " / "), preview=its_key)
                self._button(surface, (PANEL.right - 36, y, 30, 30), "x",
                             lambda: self._set(("lines", its_key), its_default), "Back to the game's own words.",
                             enabled=self._get(("lines", its_key)) != its_default)
            rows.append((ROW, box))
        return rows


def _normal(data):
    """A shop's JSON ready to edit: checked, with its lists and every line there."""
    shop = lib.check_shop(copy.deepcopy(data) if isinstance(data, dict) else {})[0]
    if isinstance(data, dict) and isinstance(data.get("name"), str) and data["name"].strip():
        shop["name"] = " ".join(data["name"].split())[:lib.MAX_NAME]
    shop.setdefault("sells", [])
    shop.setdefault("buy_prices", [])
    shop.setdefault("talk", [])
    lines = shop.get("lines") or {}
    shop["lines"] = {key: lines.get(key) or default for key, (_what, default) in lib.LINES.items()}
    return shop
