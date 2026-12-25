"""Shops (step 16d): a world's shops, what they sell and buy, and the rules for prices and
stock. shopscreen.py shows a shop; shopeditor.py makes one (Create > Shops).

A shop is shops/<id>.json in a world (or, on a server, live/shops/<id>.json: a server shop):
{
    "name": "Seam's Shop",              what the editor and the shop list call it
    "look": "seam",                     the shopkeeper's look (the world's sprites or the
                                        game's; default "player"), drawn large and idle
    "background": "shop",               backgrounds/<name>.png behind them (left out: dark)
    "music": "shop",                    "" for silence; left out: the room's music goes on
    "voice": "low",                     the voice their words use ("" silent; default "default")
    "sells": [{"item": "berry", "price": 12, "stock": 3}, ...],
                                        up to 24 lines: "price" left out is the item's worth;
                                        "stock" left out is as many as you like, else that
                                        many per character
    "refill": 60,                       minutes until counted stock is full again for a
                                        character (1, 5, 10, 30, 60 or 240; left out: never)
    "buys": "everything",               what it buys from players: "nothing", "everything"
                                        (except key items) or "only" (the items below)
    "buy_prices": [{"item": "berry", "price": 4}, ...],
                                        with "only", what it buys (a price left out is half
                                        the item's worth); with "everything", its own price
                                        for some items (the rest: half their worth)
    "talk": [{"name": "About you", "if": "met_seam", "pages": [PAGE, ...]}, ...],
                                        up to 12 topics, made like the room editor's talk
                                        (placelib.py), shown while "if" holds; their effects
                                        can set flags, give and take items and money, heal
    "lines": {"greeting": "...", ...}   what the shopkeeper says (LINES: each has a default)
}

Prices and money stay within 1..999,999 (the money limit). Key items can't be sold to a
shop. Stock is kept per character in flags (shop_<id>_<item> and ..._at), like chests.

(17b) Export makes UserData/exports/<id>.zip: the shop's .json with "items": {id: item}
added (the items it sells, buys at its own price, and gives or takes in talk, as the
world's items.json has them), and its look, background and voice. Import takes "items"
out again: an item the world already has with the same id and details is used as it is,
and one with the same id but different details comes in under a new id (sweet_tea_2).
"""
import copy
import hashlib
import json
import os
import re
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import importer
import itemlib
import worldfiles as wf
from characters import EXPORTS_DIR
from items import MAX_ITEMS, MAX_WORTH, ItemBook

FORMAT = 1
WORLD_FORMAT = 3                  # a world with shops says format_version 3 (older copies refuse it)
MAX_NAME = 30
MAX_SHOPS = 200
MAX_LINES = 24                    # things a world shop sells (and buys at its own price)
MAX_TOPICS = 12
MAX_LINE_TEXT = 300
MAX_STOCK = 999
MAX_PRICE = MAX_WORTH
MAX_FILE_BYTES = 256 * 1024
REFILLS = (1, 5, 10, 30, 60, 240)
BUYS = ("nothing", "everything", "only")
TALK_EFFECTS = ("set", "clear", "give", "take", "money", "heal")   # (no battles or warps from a shop)
LINES = {   # key: (what it's for, the default)
    "greeting": ("When the shop opens", "* Welcome!\n* Take a look around."),
    "menu": ("Back at Buy, Sell, Talk", "* Anything else?"),
    "buy": ("Looking at what it sells", "* What would you like?"),
    "thanks": ("After you buy something", "* Thank you!"),
    "poor": ("When you can't afford it", "* You don't have enough money for that."),
    "sold_out": ("When it's sold out", "* Sorry, that's sold out."),
    "sell": ("When you go to sell", "* What are you selling?"),
    "sold": ("After you sell something", "* Thanks, I'll take it."),
    "refuse": ("When it won't buy something", "* I don't buy those."),
    "talk": ("Picking something to talk about", "* What's on your mind?"),
    "bye": ("When you leave", "* Come again!"),
}
DRAFTS = wf.Drafts("shops", "shop")
NEW_SHOP = {"name": "New shop", "look": "player", "buys": "everything"}
_ID = wf.ID_SHAPE


# --- Checking a shop (files can come from other people) ---

def check_shop(raw, where="shop"):
    """(shop, problems): a shop's JSON, cleaned. Anything wrong is left out and said."""
    import placelib   # (talk pages are checked the way the room editor's are)
    problems = []
    if not isinstance(raw, dict):
        return dict(NEW_SHOP, name="Shop"), [f"{where}: must be a JSON object"]
    if isinstance(raw.get("format"), int) and raw["format"] > FORMAT:
        return dict(NEW_SHOP, name="Shop"), [f"{where}: made by a newer version of the game (format {raw['format']})"]
    shop: dict = {"name": " ".join(str(raw.get("name") or "Shop").split())[:MAX_NAME] or "Shop"}
    if placelib.look_name(raw.get("look")):
        shop["look"] = raw["look"]
    for key in ("background",):
        if isinstance(raw.get(key), str) and _ID.fullmatch(raw[key]):
            shop[key] = raw[key]
    for key in ("music", "voice"):
        value = raw.get(key)
        if isinstance(value, str) and (value == "" or _ID.fullmatch(value)):
            shop[key] = value
        elif value is not None:
            problems.append(f"{where}: \"{key}\" must be a name (or \"\" for none)")
    sells, seen = [], set()
    for n, row in enumerate((raw.get("sells") or [])[:MAX_LINES] if isinstance(raw.get("sells"), list) else []):
        if not isinstance(row, dict) or not (isinstance(row.get("item"), str) and _ID.fullmatch(row["item"])):
            problems.append(f"{where}: sells line {n + 1} needs an \"item\"")
            continue
        if row["item"] in seen:
            problems.append(f"{where}: it sells {row['item']} twice; the second is left out")
            continue
        seen.add(row["item"])
        cleaned = {"item": row["item"]}
        price = _whole(row.get("price"), 1, MAX_PRICE)
        if price is not None:
            cleaned["price"] = price
        elif row.get("price") is not None:
            problems.append(f"{where}: the price of {row['item']} must be a whole number from 1 to {MAX_PRICE}")
        stock = _whole(row.get("stock"), 1, MAX_STOCK)
        if stock is not None:
            cleaned["stock"] = stock
        sells.append(cleaned)
    if isinstance(raw.get("sells"), list) and len(raw["sells"]) > MAX_LINES:
        problems.append(f"{where}: only the first {MAX_LINES} things it sells are kept")
    if sells:
        shop["sells"] = sells
    refill = raw.get("refill")
    if refill in REFILLS:
        shop["refill"] = refill
    elif refill is not None:
        problems.append(f"{where}: \"refill\" must be one of {', '.join(map(str, REFILLS))} (minutes)")
    buys = raw.get("buys", "everything")
    if buys not in BUYS:
        problems.append(f"{where}: \"buys\" must be \"nothing\", \"everything\" or \"only\"")
        buys = "everything"
    shop["buys"] = buys
    prices, seen = [], set()
    for row in (raw.get("buy_prices") or [])[:MAX_LINES] if isinstance(raw.get("buy_prices"), list) else []:
        if not isinstance(row, dict) or not (isinstance(row.get("item"), str) and _ID.fullmatch(row["item"])):
            continue
        if row["item"] in seen:
            continue
        seen.add(row["item"])
        cleaned = {"item": row["item"]}
        price = _whole(row.get("price"), 1, MAX_PRICE)
        if price is not None:
            cleaned["price"] = price
        prices.append(cleaned)
    if prices and buys != "nothing":
        shop["buy_prices"] = prices
    topics = []
    for n, topic in enumerate((raw.get("talk") or [])[:MAX_TOPICS] if isinstance(raw.get("talk"), list) else []):
        if not isinstance(topic, dict):
            continue
        name = " ".join(str(topic.get("name") or "").split())[:placelib.MAX_CHOICE_TEXT] or f"Topic {n + 1}"
        talk = placelib.check_talk({"talk": {"pages": topic.get("pages")}}, f"{where}: topic {name}", problems)
        if not talk:
            problems.append(f"{where}: the topic {name} has nothing to say, so it's left out")
            continue
        for page in talk["talk"]["pages"]:
            if "effects" in page:
                page["effects"] = [e for e in page["effects"] if e["do"] in TALK_EFFECTS]
                if not page["effects"]:
                    del page["effects"]
        cleaned = {"name": name, "pages": talk["talk"]["pages"]}
        condition = topic.get("if")
        if isinstance(condition, str) and placelib.FLAG_TEXT.fullmatch(condition.strip()):
            cleaned["if"] = condition.strip()
        topics.append(cleaned)
    if topics:
        shop["talk"] = topics
    lines = raw.get("lines")
    if isinstance(lines, dict):
        kept = {k: v[:MAX_LINE_TEXT] for k, v in lines.items() if k in LINES and isinstance(v, str) and v.strip()
                and v != LINES[k][1]}
        if kept:
            shop["lines"] = kept
    return shop, problems


def _whole(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    if not float(value).is_integer() or not low <= value <= high:
        return None
    return int(value)


def clean(data) -> Any:
    """The JSON to save (check_shop's, without its problems)."""
    return check_shop(data)[0]


def line(shop, key):
    """What the shopkeeper says for a line (theirs, or the default)."""
    return (shop.get("lines") or {}).get(key) or LINES[key][1]


class ShopBook:
    """A world's shops (shops/*.json), read once. problems: what was wrong in them."""

    def __init__(self, root):
        self.shops = {}
        self.problems = []
        folder = Path(root) / "shops"
        if not folder.is_dir():
            return
        for path in sorted(folder.glob("*.json"))[:MAX_SHOPS]:
            if not _ID.fullmatch(path.stem):
                continue
            where = f"shops/{path.name}"
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    raise ValueError("the file is too large")
                raw = json.loads(path.read_bytes())
            except (OSError, ValueError) as err:
                self.problems.append(f"{where}: can't be read ({err})")
                continue
            shop, problems = check_shop(raw, where)
            self.problems += problems
            self.shops[path.stem] = shop

    def get(self, shop_id):
        return self.shops.get(shop_id)


# --- Prices and stock ---

def sell_price(line_, items) -> Any:
    """What a shop asks for one of a line's item: its own price, else the item's worth (0:
    it can't be bought)."""
    if line_.get("price"):
        return line_["price"]
    item: Any = items.items.get(line_["item"]) if items is not None else None
    return item.worth if item is not None else 0


def buy_price(shop, item_id, items):
    """What a shop gives for one of an item, or None when it won't buy it."""
    item: Any = items.items.get(item_id) if items is not None else None
    if item is None or item.type == "key" or shop.get("buys", "everything") == "nothing":
        return None
    own: Any = next((p for p in shop.get("buy_prices", []) if p["item"] == item_id), None)
    if shop.get("buys") == "only" and own is None:
        return None
    price = own.get("price") if own is not None and own.get("price") else item.worth // 2
    return price or None


def flag_names(shop_id, item_id, prefix="shop"):
    """(bought, since) flags a character keeps for a line's stock."""
    base = f"{prefix}_{shop_id}_{item_id}"
    if len(base) > 60:
        base = f"{prefix}_" + hashlib.sha1(f"{shop_id}/{item_id}".encode()).hexdigest()[:16]
    return base, base + "_at"


def stock_left(shop_id, shop, line_, state, now=None, prefix="shop"):
    """How many more a character can buy of a line (None: as many as they like)."""
    stock = line_.get("stock")
    if not stock:
        return None
    bought_flag, at_flag = flag_names(shop_id, line_["item"], prefix)
    bought = state.get(bought_flag)
    bought = bought if isinstance(bought, int) and not isinstance(bought, bool) else 0
    refill = shop.get("refill")
    if refill and bought:
        since = state.get(at_flag)
        now = (time.time() if now is None else now) // 60
        if isinstance(since, (int, float)) and not isinstance(since, bool) and now - since >= refill:
            bought = 0
    return max(0, stock - bought)


def note_bought(shop_id, shop, line_, state, count, now=None, prefix="shop"):
    """Remember a purchase against a line's stock (nothing for unlimited lines)."""
    stock = line_.get("stock")
    if not stock:
        return
    bought_flag, at_flag = flag_names(shop_id, line_["item"], prefix)
    left = stock_left(shop_id, shop, line_, state, now, prefix)
    bought = stock - left
    if bought == 0:
        state.set(at_flag, int((time.time() if now is None else now) // 60))
    state.set(bought_flag, bought + count)


def talk_scripts(shop_id, topic_index, topic):
    """{script name: raw steps} for a topic's pages (the first is the topic's own name)."""
    import placelib
    base = f"shop-{shop_id}-{topic_index}"
    return placelib.talk_scripts(base, {"pages": topic["pages"]}), f"{base}-0"


# --- Listing a world's shops (Create > Shops) ---

@dataclass
class Entry:
    id: str
    name: str
    path: Path
    data: dict | None = None
    problem: str = ""
    usable: bool = True
    changed: float = 0.0
    sells: int = 0
    buys: str = "everything"


def places():
    return wf.places("shops")


def find_place(key):
    return next((p for p in places() if p.key == key), None)


def list_shops(place):
    folder = place.folder
    if not folder.is_dir():
        return []
    entries = []
    path: Path
    for path in sorted(folder.glob("*.json"))[:MAX_SHOPS]:
        if not _ID.fullmatch(path.stem):
            continue
        entry = Entry(path.stem, path.stem.replace("_", " ").title(), path)
        try:
            entry.changed = path.stat().st_mtime
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("the file is too large")
            entry.data = json.loads(path.read_bytes())
            if not isinstance(entry.data, dict):
                raise ValueError("it must be a JSON object")
        except (OSError, ValueError) as err:
            entry.problem, entry.usable, entry.data = f"Couldn't be read: {err}", False, None
            entries.append(entry)
            continue
        shop, problems = check_shop(entry.data, f"shops/{path.name}")
        entry.name, entry.sells, entry.buys = shop["name"], len(shop.get("sells", [])), shop["buys"]
        if problems:
            entry.problem = problems[0].split(": ", 1)[-1]
        entries.append(entry)
    entries.sort(key=lambda e: e.name.lower())
    return entries


def summary(entry):
    buys = {"nothing": "buys nothing", "everything": "buys anything", "only": "buys some things"}[entry.buys]
    return f"{entry.id}.json  -  sells {entry.sells} thing{'s' if entry.sells != 1 else ''}, {buys}"


def slug(name):
    return wf.slug(name, "shop", MAX_NAME)


def check_name(name, place, editing=None):
    return wf.check_name(name, place, editing, "shop", lambda p: {e.id: e.name for e in list_shops(p)}, MAX_NAME)


def free_name(name, place):
    return wf.free_name(name, place, check_name, "New shop", MAX_NAME)


def new_shop(place):
    """A simple shop: the world's first few items with a worth, buying anything."""
    items = ItemBook(place.world_root)
    worthy = [i for i in items.items.values() if i.worth and i.type != "key"][:3]
    shop: dict = dict(NEW_SHOP, name=free_name("New shop", place))
    if worthy:
        shop["sells"] = [{"item": i.id} for i in worthy]
    return shop


def raise_world_format(root):
    """manifest.json says format_version 3 (a world with shops). Raises OSError."""
    path = root / "manifest.json"
    manifest = wf.read_json(path)
    if isinstance(manifest, dict) and manifest.get("format_version", 1) < WORLD_FORMAT:
        manifest["format_version"] = WORLD_FORMAT
        wf.write_json(path, manifest)


def save_shop(place, shop_id, data, old_id=None):
    """Write shops/<id>.json (replacing it), remove the old file after a rename, and raise the
    world's format number. Returns the path; raises OSError."""
    if place.read_only:
        raise OSError("built-in worlds are read-only")
    place.folder.mkdir(parents=True, exist_ok=True)
    target = place.folder / f"{shop_id}.json"
    wf.write_json(target, clean(data))
    raise_world_format(place.world_root)
    if old_id and old_id != shop_id:
        old = place.folder / f"{old_id}.json"
        if old.is_file():
            old.unlink()
        drop_draft(place, old_id)
    drop_draft(place, shop_id)
    return target


def writable_places():
    return [p for p in places() if not p.read_only]


def duplicate(place, entry, target: Any = None):
    """A copy with a free name: in the same world, or (from a built-in world) in one of
    yours. Returns (place, new id, note)."""
    note = ""
    if place.read_only:
        target = target or next(iter(writable_places()), None)
        if target is None:
            raise ValueError("Built-in worlds can't be changed, and you have no world of your own to copy it into. "
                             "Import one in Worlds first.")
        place_to: Any
        place_to, note = target, f"Copied into {target.name}: it needs items of the same names there."
    else:
        place_to = place
    data = copy.deepcopy(entry.data)
    data["name"] = free_name(f"{entry.name} copy" if place_to is place else entry.name, place_to)
    shop_id = check_name(data["name"], place_to)[0]
    save_shop(place_to, shop_id, data)
    return place_to, shop_id, note


def rename(place, entry, name):
    shop_id, error = check_name(name, place, editing=entry.id)
    if error:
        raise ValueError(error)
    data = copy.deepcopy(entry.data)
    data["name"] = " ".join(name.split())
    save_shop(place, shop_id, data, old_id=entry.id)
    return shop_id


def delete(place, entry):
    entry.path.unlink(missing_ok=True)
    drop_draft(place, entry.id)


def users(place, shop_id):
    """In words: the shopkeepers placed in rooms and the scripts that open a shop."""
    import placelib
    root = place.world_root
    out = placelib.placed_users(root, "shop", shop_id)
    for folder in ("dialogue", "scripts"):
        path: Path
        for path in sorted((root / folder).glob("*.json")):
            data = wf.read_json(path)
            if isinstance(data, dict):
                for script, steps in data.items():
                    if _opens(steps, shop_id):
                        out.append(f"The script '{script}' opens it ({folder}/{path.name}).")
    return out


def _opens(value, shop_id, depth=0):
    if depth > 40:
        return False
    if isinstance(value, dict):
        if value.get("do") == "shop" and value.get("shop") == shop_id:
            return True
        return any(_opens(v, shop_id, depth + 1) for v in value.values())
    if isinstance(value, list):
        return any(_opens(v, shop_id, depth + 1) for v in value)
    return False


def item_users(root, item_id):
    """In words: the shops in a world that sell or buy an item (itemlib.users)."""
    out = []
    for path in sorted((Path(root) / "shops").glob("*.json")):
        data = wf.read_json(path)
        if not isinstance(data, dict):
            continue
        sells = any(isinstance(row, dict) and row.get("item") == item_id for row in data.get("sells") or []
                    if isinstance(data.get("sells"), list))
        buys = any(isinstance(row, dict) and row.get("item") == item_id for row in data.get("buy_prices") or []
                   if isinstance(data.get("buy_prices"), list))
        if sells or buys:
            name = data.get("name") if isinstance(data.get("name"), str) else path.stem
            out.append(f"The shop {name} {'sells' if sells else 'buys'} it (shops/{path.name}).")
    return out


def offer(place):
    """What a world gives the shop editor: [(item id, name, kind, worth)], looks,
    backgrounds, music and voices."""
    from enemylib import choices
    base = choices(place)
    items = ItemBook(place.world_root)
    backgrounds = sorted(p.stem for p in (place.world_root / "backgrounds").glob("*.png") if _ID.fullmatch(p.stem))
    return {"items": [(i.id, i.name, i.type, i.worth) for i in items.items.values()], "sprites": base.sprites,
            "backgrounds": backgrounds, "music": base.music, "voices": base.voices}


# --- Export and import (17b) ---

ZIP_FOLDERS = ("sprites", "backgrounds", "voices")


class ShopImportError(Exception):
    """A shop file that can't be imported (the message says why)."""


def _item_refs(value, depth=0):
    """Every {"do": "give" or "take", "item": ...} in a shop's talk, however deep."""
    if depth > 40:
        return
    if isinstance(value, dict):
        if value.get("do") in ("give", "take") and isinstance(value.get("item"), str):
            yield value
        for inner in value.values():
            yield from _item_refs(inner, depth + 1)
    elif isinstance(value, list):
        for inner in value:
            yield from _item_refs(inner, depth + 1)


def _item_lines(data):
    """The lines and talk effects that name an item (each a dict with "item")."""
    for key in ("sells", "buy_prices"):
        for line_ in data.get(key) or [] if isinstance(data.get(key), list) else []:
            if isinstance(line_, dict) and isinstance(line_.get("item"), str):
                yield line_
    yield from _item_refs(data.get("talk"))


def shop_items(data):
    """The item ids a shop uses, in order: what it sells, buys at its own price, and gives
    or takes in talk."""
    out = []
    for line_ in _item_lines(data):
        if line_["item"] not in out:
            out.append(line_["item"])
    return out


def export_shop(place, entry, folder=EXPORTS_DIR):
    """UserData/exports/<id>.zip: the shop with its items, look, background and voice.
    Returns the path; raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    root = place.world_root
    data = clean(entry.data)
    world = wf.read_json(root / itemlib.FILE)
    world = world if isinstance(world, dict) else {}
    items = {item_id: world[item_id] for item_id in shop_items(data) if isinstance(world.get(item_id), dict)}
    if items:
        data["items"] = items
    files = {}
    wf.bundle_look(root, data.get("look"), files)
    background = data.get("background")
    if isinstance(background, str) and _ID.fullmatch(background) and (root / "backgrounds" / f"{background}.png").is_file():
        files[f"backgrounds/{background}.png"] = (root / "backgrounds" / f"{background}.png").read_bytes()
    voice = data.get("voice")
    for suffix in wf.SOUND_SUFFIXES if isinstance(voice, str) and _ID.fullmatch(voice) else ():
        if (root / "voices" / f"{voice}{suffix}").is_file():
            files[f"voices/{voice}{suffix}"] = (root / "voices" / f"{voice}{suffix}").read_bytes()
    target = folder / f"{entry.id}.zip"
    temp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(importer.LABEL, importer.label("shop"))
        archive.writestr(f"{entry.id}.json", json.dumps(data, indent=4) + "\n")
        for name, blob in sorted(files.items()):
            archive.writestr(name, blob)
    os.replace(temp, target)
    return target


@dataclass
class PendingShop:
    """A shop that has been checked, waiting for commit() (or nothing, to cancel)."""
    place: Any
    id: str
    data: dict
    files: dict = field(default_factory=dict)     # path in the world -> bytes (only new or changed)
    items: dict = field(default_factory=dict)     # items to add to the world's items.json: id -> item
    existing: Entry | None = None                        # one in the world with the same id
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.data.get("name") or self.id

    def commit(self, keep_both=False):
        """Save it (and its new items): replacing the one with the same name, or (keep_both)
        under a free name. Returns its id; raises OSError."""
        data = copy.deepcopy(self.data)
        shop_id = self.id
        if keep_both or (self.existing is None and check_name(self.name, self.place)[1]):
            data["name"] = free_name(self.name, self.place)
            shop_id = check_name(data["name"], self.place)[0]
        root = self.place.world_root
        for rel, blob in self.files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        if self.items:
            try:
                world = itemlib.read_all(self.place)
            except ValueError as err:
                raise OSError(str(err)) from None
            for item_id, item in self.items.items():
                world.setdefault(item_id, item)
            itemlib.write_items(self.place, world)
        save_shop(self.place, shop_id, data)
        return shop_id


def prepare_shop_import(source, place):
    """Check a shop's .zip (or .json) for importing into a world of yours. Returns a
    PendingShop; raises ShopImportError saying why it can't be used."""
    source = Path(source)
    if place.read_only:
        raise ShopImportError("Built-in worlds can't be changed: pick one of your worlds in Show first.")
    suffix = source.suffix.lower()
    if source.is_dir() or suffix not in (".json", ".zip"):
        raise ShopImportError("Shops are imported from a .zip file (made with Export), or a shop's .json.")
    files = {}
    if suffix == ".json":
        try:
            if source.stat().st_size > MAX_FILE_BYTES:
                raise ShopImportError(f"That file is too large for a shop (over {MAX_FILE_BYTES >> 10} KB).")
            raw = source.read_bytes()
        except OSError as err:
            raise ShopImportError(f"Couldn't read it ({err}).") from None
        stem = source.stem
    else:
        stem, raw, files = wf.read_zip(source, ShopImportError, "shop", ZIP_FOLDERS)
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise ShopImportError(f"It isn't a shop file (the JSON is broken: {err}).") from None
    if not isinstance(data, dict) or not (isinstance(data.get("buys"), str) or isinstance(data.get("sells"), list)
                                          or "buy_prices" in data):
        hint = ""
        if isinstance(data, dict):
            hint = (" (It's a bullet pattern: import it in Patterns.)" if "spawners" in data else
                    " (It's a battle: import it in Battles.)" if isinstance(data.get("enemies"), list) else
                    " (It's an enemy: import it in Enemies.)" if any(k in data for k in ("hp", "attacks", "acts"))
                    else "")
        raise ShopImportError("It isn't a shop file." + hint)
    if isinstance(data.get("format"), int) and data["format"] > FORMAT:
        raise ShopImportError(f"It was made by a newer version of the game (shop format {data['format']}).")
    if not _ID.fullmatch(stem):
        stem = slug(stem)
    data = copy.deepcopy(data)
    incoming = data.pop("items", None)
    incoming = incoming if isinstance(incoming, dict) else {}
    keep, renamed, notes = wf.fit_files(place, files)
    for key, folder in (("look", "sprites"), ("background", "backgrounds"), ("voice", "voices")):
        if isinstance(data.get(key), str) and (folder, data[key]) in renamed:
            data[key] = renamed[(folder, data[key])]
    new_items, notes2 = _fit_items(place, data, incoming)
    notes += notes2
    data["name"] = " ".join(str(data.get("name") or stem.replace("_", " ").title()).split())[:MAX_NAME] or "Shop"
    shop, problems = check_shop(data)
    notes += [p.split(": ", 1)[-1] for p in problems[:3]]
    shop_id, error = check_name(shop["name"], place)
    existing: Any = None
    if error:
        shop_id = slug(shop["name"])
        existing = next((e for e in list_shops(place) if e.id == shop_id), None)
    return PendingShop(place, shop_id, shop, keep, new_items, existing, notes)


def _fit_items(place, data, incoming):
    """Fit the items a shop brings into a world, renaming the lines that use them
    (in place). Returns ({item id: item} to add, notes)."""
    try:
        world = itemlib.read_all(place)
    except ValueError as err:
        raise ShopImportError(f"{place.name}'s {err}.") from None
    names = {" ".join(str(raw.get("name", "")).split()).lower(): item_id
             for item_id, raw in world.items() if isinstance(raw, dict)}
    added, moved, notes = {}, {}, []
    for item_id in shop_items(data):
        raw = incoming.get(item_id)
        if not (isinstance(raw, dict) and _ID.fullmatch(item_id)):
            if item_id not in world:
                notes.append(f"{place.name} has no item {item_id} (it didn't come with the shop).")
            continue
        item = itemlib.clean(raw)
        final, n = item_id, 2
        while final in world or final in added:
            if _same_item(world.get(final) or added.get(final), item):
                break   # (already there, the same: perhaps from an earlier import, under its new id)
            final, n = f"{item_id}_{n}", n + 1
        else:
            if len(world) + len(added) >= MAX_ITEMS:
                raise ShopImportError(f"{place.name} has too many items for the ones this shop brings "
                                      f"(a world can have up to {MAX_ITEMS}).")
            name, k = item["name"], 2
            while name.lower() in names:
                suffix = f" {k}"
                name, k = item["name"][:itemlib.MAX_NAME - len(suffix)].rstrip() + suffix, k + 1
            if name != item["name"] and final == item_id:
                notes.append(f"{place.name} already has an item called {item['name']}, so this one is called {name}.")
            item["name"] = name
            names[name.lower()] = final
            added[final] = item
        if final != item_id:
            moved[item_id] = final
            notes.append(f"{place.name} already has a different {item_id}, so this one came in as {final}"
                         f" ({(world.get(final) or added[final]).get('name', final)}).")
    for line_ in _item_lines(data):
        if line_["item"] in moved:
            line_["item"] = moved[line_["item"]]
    return added, notes


def _same_item(have, item):
    """Whether an item already in the world is the one coming in. It may have been given a
    numbered name (Sweet Tea 2) when it came in before."""
    if not isinstance(have, dict):
        return False
    have = itemlib.clean(have)
    if have == item:
        return True
    if {k: v for k, v in have.items() if k != "name"} != {k: v for k, v in item.items() if k != "name"}:
        return False
    numbered = re.fullmatch(r"(.+) \d+", have["name"])
    return numbered is not None and item["name"].startswith(numbered.group(1))


# --- Drafts ---

def save_draft(place, shop_id, data):
    DRAFTS.save(place, shop_id, data)


def load_draft(place, shop_id):
    return DRAFTS.load(place, shop_id)


def drop_draft(place, shop_id):
    DRAFTS.drop(place, shop_id)


# --- Player shops (/shop): what a player sets up, checked the same way everywhere ---

MAX_PLAYER_LINES = 20
MAX_GREETING = 200


def check_setup(raw):
    """(setup, problems): a player's shop as /shop sends it: {"greeting", "sells": [{"item",
    "price", "most"}], "buys": [...]}, at most 20 of each, prices 1..999,999, "most"
    (optional) 1..9999."""
    problems = []
    raw = raw if isinstance(raw, dict) else {}
    greeting = raw.get("greeting")
    setup: Any = {"greeting": " ".join(greeting.split())[:MAX_GREETING] if isinstance(greeting, str) else "",
                  "sells": [], "buys": []}
    for side in ("sells", "buys"):
        seen = set()
        for line_ in (raw.get(side) or [])[:MAX_PLAYER_LINES] if isinstance(raw.get(side), list) else []:
            if not isinstance(line_, dict) or not (isinstance(line_.get("item"), str) and _ID.fullmatch(line_["item"])):
                continue
            if line_["item"] in seen:
                continue
            price = _whole(line_.get("price"), 1, MAX_PRICE)
            if price is None:
                problems.append(f"{line_['item']} needs a price from 1 to {MAX_PRICE}")
                continue
            seen.add(line_["item"])
            clean_line = {"item": line_["item"], "price": price}
            most = _whole(line_.get("most"), 1, 9999)
            if most is not None:
                clean_line["most"] = most
            setup[side].append(clean_line)
    return setup, problems


def unique_flag(shop_id):
    """A flag-safe version of a shop id (for server shops' stock: sshop_...)."""
    return shop_id if len(shop_id) <= 40 else hashlib.sha1(shop_id.encode()).hexdigest()[:16]


_TEXT = re.compile(r"\s+")
