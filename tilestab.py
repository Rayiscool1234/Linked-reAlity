"""(18a) The room editor's Tiles tab: paint a room's tiles, its layers and walls, change its
size, and use the map's tilesets and your stamps. RoomEditor (roomeditor.py) is built on it.

The panel on the right: the room's layers (top first: pick one to paint on; show or hide
it; New, Rename, Up, Down, Remove; a layer can block the way or be drawn over the player),
then the tilesets as tabs, with Stamps last. Under the room: the tools (Pencil, Rectangle,
Fill, Eraser, Pick up, and Solid for invisible walls) and what's shown (a grid, what blocks
the way in red, the things placed in the room).

In the room: the tool paints with the brush (a tile, an area of tiles, or a stamp);
right-click picks up a tile from the room (drag: an area; Shift: from every layer). Drag
an edge of the room to make it bigger or smaller: what's placed that ends up outside is
listed first, to move in or remove. Everything is one undo history with the placed things
(Ctrl+Z, Ctrl+Y), and Save writes the room's map (rooms/<room>.tmj) with the rest.

The room is drawn in pieces of 16x16 tiles, each kept until something on it changes, so
big rooms stay quick.

(18b) Draw, by a picked tile, opens the sprite maker (pixeleditor.py) on the tileset's tiles
(New adds tiles, making its picture taller); Done saves the picture (and the tileset's
palette) straight away, for every room of the map. Add tileset > Draw one makes an empty
tileset to draw on. Closing the window while drawing keeps a draft (UserData/drafts/pixels).
"""
import bisect
import os
import time
from typing import Any

import pygame

import desktop
import maplib
import pixellib
import stamplib
import tiled
import worldfiles as wf
from editorkit import DARK, OK, RED, Hot, held_shift
from formeditor import FormEditor
from maplib import Brush, MapError
from paths import USER_DIR
from pixeleditor import Frame, PixelEditor, Track
from ui import GREY, WHITE, YELLOW, fit_text
from worlds import WorldError

CHUNK = 16
LAYER_ROW = 28
LAYER_ROWS = 5
TOOLS = (("pencil", "Pencil", pygame.K_b, "Paint with the brush: click, or drag to paint as you go (B)."),
         ("rect", "Rectangle", pygame.K_r, "Drag a rectangle to fill it with the brush (R)."),
         ("fill", "Fill", pygame.K_f, "Fill the patch of the same tile under the mouse with the brush (F)."),
         ("eraser", "Eraser", pygame.K_e, "Rub out tiles on the layer you're painting (E). On the Solid "
                                          "layer it rubs out invisible walls."),
         ("pick", "Pick up", pygame.K_i, "Pick up a tile from the room to paint with (I). Drag for an area; "
                                         "hold Shift for every layer. Right-click does it with any tool."))
TILE_SIZES = (8, 10, 12, 16, 20, 24, 32, 40, 48, 64)
WALL_TINT = (255, 60, 60, 70)
STAMP_BOX = 112
TILE_DRAFTS = USER_DIR / "drafts" / "pixels"   # (18b) tiles being drawn when the window closed


class TilesTab(FormEditor):
    """The Tiles tab (mixed into RoomEditor). Uses the editor's VIEW_AREA, BAR_AREA,
    PANEL, world, room, place, room_id, zoom, view_x/view_y and model."""
    doc = None
    tdrag: Any = None
    _drawing_tiles: dict
    adding: Any
    palette_key: Any
    brush: Any
    tool: str
    stamp_pick: Any
    stamps: Any
    stamp_problems: list
    BAR_AREA: Any
    VIEW_AREA: Any
    _clamp_view: Any
    _draw_zoom: Any
    _screen_rect: Any
    _to_room: Any
    _to_screen: Any
    layer_name: Any
    live: Any
    on_library: Any
    pixel: Any
    room_id: Any
    world: Any
    zoom: Any

    def _tiles_open(self, doc=None):
        """After the world is loaded: the room's map, ready to paint (doc: from a draft)."""
        read_only = self.place.read_only or self.live is not None
        if doc is None:
            doc = maplib.MapDoc.load(self.place.world_root, self.room_id, read_only)
        doc.read_only = read_only
        self.doc = doc
        self.tool = "pencil"
        self.palette_key = None
        self.pal_scroll = {}
        self.layer_scroll = 0
        self.tab_first = 0
        self.show_grid = True
        self.show_walls = True
        self.show_things = True
        self.chunks, self.scaled_chunks = {}, {}
        self.brush_images = {}
        self.sheets = {}
        self.tdrag = None
        self.adding = None
        self.stamps = None
        self.stamp_problems = []
        self.stamp_thumbs = {}
        self.stamp_pick = None
        self.press_pos = (0, 0)
        self.seen_version = doc.version
        self.layer_id = None
        layers = [layer for layer, _label in doc.tile_layers() if not layer.is_solid_layer]
        if layers:
            self.layer_id = layers[-1].raw.get("id")   # (the bottom one: the floor)
        palette = doc.palette()
        self.palette_key = palette[0][0] if palette else "stamps"
        self.brush = Brush.one(palette[0][0], 0) if palette else None
        if doc.version or doc.saved_mark is None:
            self._rebuild_room()

    def _tiles_on(self):
        return self.doc is not None and self.TABS[self.tab] == "Tiles"

    def _switch(self, index):
        if self.tdrag is not None:
            self._t_cancel()
        super()._switch(index)

    def _cur_layer(self) -> Any:
        layers = self.doc.tile_layers()
        found = next((layer for layer, _label in layers if layer.raw.get("id") == self.layer_id), None)
        if found is None and layers:
            found = next((layer for layer, _label in reversed(layers) if not layer.is_solid_layer), layers[-1][0])
            self.layer_id = found.raw.get("id")
        return found

    # --- Keeping up with the map ---

    def _sync_tiles(self):
        """After any change: rebuild the room when its layers, tilesets or size changed, and
        forget the drawn pieces that changed."""
        doc = self.doc
        if doc is None:
            return
        if doc.version != self.seen_version:
            self.seen_version = doc.version
            self._rebuild_room()
        everything, cells = doc.take_touched()
        if everything:
            self.chunks.clear()
            self.scaled_chunks.clear()
        elif cells:
            over_c, over_r = self._overhang()
            keys = set()
            for col, row in cells:
                for c in (col, col + over_c):
                    for r in (row, row - over_r):
                        keys.add((c // CHUNK, r // CHUNK))
            for key in [k for k in self.chunks if k[1:3] in keys]:
                self.chunks.pop(key)
            for key in [k for k in self.scaled_chunks if k[1:3] in keys]:
                self.scaled_chunks.pop(key)

    def _rebuild_room(self):
        """The room as the game will see it, from the map as it is in the editor."""
        self.world.maps = {self.room_id: self.doc.to_data()}
        self.world.tileset_data = self.doc.tileset_overrides()
        self.world.forget(self.room_id)
        try:
            self.room = self.world.room(self.room_id)
        except WorldError as err:
            self._flash(f"The room can't be read like this: {err}", RED)
            return
        from tiled import ObjectLayer
        self.tiled = [obj for layer in self.room.tmap.layers if isinstance(layer, ObjectLayer)
                      and layer.name != self.layer_name for obj in layer.objects]
        self.chunks.clear()
        self.scaled_chunks.clear()
        self._clamp_view()

    def unsaved_map(self):
        """({room id: map JSON}, {tileset path: JSON}) to play the room as it is in the editor
        (Walk around), or ({}, {}) when the tiles are as saved."""
        if self.doc is None or self.live is not None or not self.doc.dirty:
            return {}, {}
        return {self.room_id: self.doc.to_data()}, self.doc.tileset_overrides()

    def _overhang(self):
        doc = self.doc
        over_c = max(((t.ts.tile_w - 1) // doc.tile_w for t in doc.tilesets), default=0)
        over_r = max(((t.ts.tile_h - 1) // doc.tile_h for t in doc.tilesets), default=0)
        return over_c, over_r

    # --- Drawing the room's tiles ---

    def _tile_lookup(self):
        tilesets = sorted(self.doc.tilesets, key=lambda t: t.firstgid)
        return [t.firstgid for t in tilesets], tilesets

    def _tile(self, gid, lookup) -> Any:
        firsts, tilesets = lookup
        bare = gid & 0x0FFFFFFF
        i = bisect.bisect_right(firsts, bare) - 1
        if i < 0:
            return None
        t = tilesets[i]
        local = bare - t.firstgid
        if local >= t.ts.tilecount:
            return None
        try:
            return self.world.tile_image(t.ts, local, gid & 0xF0000000)
        except (WorldError, ValueError, pygame.error):
            return None

    def _chunk(self, kind, cx, cy):
        """A piece of the room, 16x16 tiles: "room" (as the game draws it) or "walls" (what
        blocks the way, in red, to lay over it on the Tiles tab)."""
        image = self.chunks.get((kind, cx, cy))
        if image is not None:
            return image
        doc = self.doc
        tw, th = doc.tile_w, doc.tile_h
        c0, r0 = cx * CHUNK, cy * CHUNK
        cols, rows = min(CHUNK, doc.width - c0), min(CHUNK, doc.height - r0)
        lookup = self._tile_lookup()
        if kind == "walls":
            image = pygame.Surface((max(1, cols * tw), max(1, rows * th)), pygame.SRCALPHA)
            self._draw_walls(image, c0, r0, cols, rows, doc.solid_layer(), lookup)
        else:
            image = pygame.Surface((max(1, cols * tw), max(1, rows * th)))
            image.fill(doc.background)
            over_c, over_r = self._overhang()
            for layer, opacity, offset, shown in doc.draw_order():
                if layer.is_solid_layer or not shown or opacity <= 0:
                    continue
                target = image if opacity >= 1 else pygame.Surface(image.get_size(), pygame.SRCALPHA)
                self._draw_cells(target, layer, c0, r0, cols, rows, over_c, over_r, offset, lookup)
                if target is not image:
                    target.set_alpha(round(opacity * 255))
                    image.blit(target, (0, 0))
        if len(self.chunks) > 1500:
            self.chunks.clear()
        self.chunks[(kind, cx, cy)] = image
        return image

    def _draw_cells(self, target, layer, c0, r0, cols, rows, over_c, over_r, offset, lookup):
        doc = self.doc
        width, tw, th = doc.width, doc.tile_w, doc.tile_h
        cells = layer.cells
        ox, oy = round(offset[0]), round(offset[1])
        for row in range(r0, min(doc.height, r0 + rows + over_r)):
            base = row * width
            bottom = (row - r0 + 1) * th + oy
            for col in range(max(0, c0 - over_c), c0 + cols):
                gid = cells[base + col]
                if gid:
                    tile = self._tile(gid, lookup)
                    if tile is not None:
                        target.blit(tile, ((col - c0) * tw + ox, bottom - tile.get_height()))

    def _draw_walls(self, image, c0, r0, cols, rows, solid_layer, lookup):
        """What blocks the way, in red: the Solid layer's invisible walls as its red tiles,
        other solid tiles (a solid layer, or always-solid tiles) tinted."""
        doc = self.doc
        tw, th = doc.tile_w, doc.tile_h
        width = doc.width
        tint = None
        solid_layers = [layer for layer in doc.all_layers() if layer.cells is not None and layer is not solid_layer]
        for row in range(r0, r0 + rows):
            for col in range(c0, c0 + cols):
                i = row * width + col
                if solid_layer is not None and solid_layer.cells[i]:
                    tile = self._tile(solid_layer.cells[i], lookup)
                    if tile is not None:
                        image.blit(tile, ((col - c0) * tw, (row - r0) * th))
                        continue
                if any(self._blocks(layer, layer.cells[i]) for layer in solid_layers):
                    if tint is None:
                        tint = pygame.Surface((tw, th), pygame.SRCALPHA)
                        tint.fill(WALL_TINT)
                    image.blit(tint, ((col - c0) * tw, (row - r0) * th))

    def _blocks(self, layer, gid):
        if not gid:
            return False
        if layer.prop("collision") is True or any(p.prop("collision") is True for p in self._parents(layer)):
            return True
        info = self.doc.cell_info(gid)
        return info is not None and self.doc.solid_tile(info[0], info[1])

    def _parents(self, target):
        out = []

        def walk(layers, path):
            for layer in layers:
                if layer is target:
                    out.extend(path)
                    return True
                if layer.children is not None and walk(layer.children, path + [layer]):
                    return True
            return False
        walk(self.doc.layers, [])
        return out

    def _draw_tiles_view(self, surface):
        """The room's tiles, in the view (on the Tiles tab, with what blocks the way in red)."""
        self._sync_tiles()
        kinds = ("room", "walls") if self._tiles_on() and self.show_walls else ("room",)
        doc, zoom = self.doc, self.zoom
        span_w, span_h = CHUNK * doc.tile_w, CHUNK * doc.tile_h
        view = self.VIEW_AREA
        left, top = max(0, self.view_x / zoom), max(0, self.view_y / zoom)
        right: Any = min(doc.width * doc.tile_w, (self.view_x + view.width) / zoom)
        bottom: Any = min(doc.height * doc.tile_h, (self.view_y + view.height) / zoom)
        if len(self.scaled_chunks) > 200:
            self.scaled_chunks.clear()
        for cy in range(int(top // span_h), int(max(top, bottom - 1) // span_h) + 1):
            for cx in range(int(left // span_w), int(max(left, right - 1) // span_w) + 1):
                if cx * CHUNK >= doc.width or cy * CHUNK >= doc.height:
                    continue
                sx, sy = self._to_screen(cx * span_w, cy * span_h)
                for kind in kinds:
                    image: Any = self.scaled_chunks.get((kind, cx, cy, zoom))
                    if image is None:
                        image = self._chunk(kind, cx, cy)
                        if zoom != 1:
                            image = pygame.transform.scale(image, (image.get_width() * zoom, image.get_height() * zoom))
                        self.scaled_chunks[(kind, cx, cy, zoom)] = image
                    surface.blit(image, (round(sx), round(sy)))

    def _draw_tiles_over(self, surface):
        """Over the room on the Tiles tab: the grid, the brush where it would go, a rectangle
        being drawn, and the edges to drag."""
        doc, zoom = self.doc, self.zoom
        tw, th = doc.tile_w * zoom, doc.tile_h * zoom
        room = self._screen_rect(0, 0, doc.width * doc.tile_w, doc.height * doc.tile_h)
        view = self.VIEW_AREA
        if self.show_grid and tw >= 8:
            shown = room.clip(view)
            x0 = room.x + ((shown.x - room.x) // tw) * tw
            for x in range(x0, shown.right + 1, tw):
                pygame.draw.line(surface, (60, 60, 75), (x, shown.top), (x, shown.bottom - 1))
            y0 = room.y + ((shown.y - room.y) // th) * th
            for y in range(y0, shown.bottom + 1, th):
                pygame.draw.line(surface, (60, 60, 75), (shown.left, y), (shown.right - 1, y))
        pygame.draw.rect(surface, (120, 120, 140), room, width=1)
        drag = self.tdrag
        mouse = pygame.mouse.get_pos()
        if drag is not None and drag["mode"] in ("rect", "pick"):
            (c0, r0), (c1, r1) = drag["start"], drag["end"]
            rect = self._cells_rect(c0, r0, c1, r1)
            pygame.draw.rect(surface, YELLOW if drag["mode"] == "rect" else (120, 200, 255), rect, width=2)
            self._text(surface, f"{abs(c1 - c0) + 1}x{abs(r1 - r0) + 1}", (rect.right + 4, rect.bottom - 4), WHITE,
                       font=self.tiny)
        elif drag is not None and drag["mode"] == "edge":
            dx, dy, w, h = drag["new"]
            new = self._screen_rect(-dx * doc.tile_w, -dy * doc.tile_h, w * doc.tile_w, h * doc.tile_h)
            pygame.draw.rect(surface, YELLOW, new, width=2)
            self._text(surface, f"{w} x {h} tiles", (new.x + 6, new.y + 4), YELLOW, font=self.tiny)
        elif view.collidepoint(mouse) and drag is None and self._edge_at(mouse) is None:
            cell = self._cell_at(mouse)
            if cell is not None:
                self._draw_hover(surface, cell)
        for edge, rect in self._edge_handles(room).items():
            hovered = (drag is not None and drag.get("edge") == edge) or (drag is None and self._edge_at(mouse) == edge)
            surface.fill(YELLOW if hovered else WHITE, rect)
            pygame.draw.rect(surface, DARK, rect, width=1)

    def _draw_hover(self, surface, cell):
        col, row = cell
        tool = self.tool
        if tool in ("pencil", "rect") and not self.doc.read_only:
            image = self._brush_image()
            if image is not None:
                w, h = self._brush_size()
                col, row = (col - w // 2, row - h // 2) if tool == "pencil" else (col, row)
                key = (id(image), self.zoom)
                scaled = self.brush_images.get(key)
                if scaled is None:
                    scaled = pygame.transform.scale(image, (image.get_width() * self.zoom, image.get_height() * self.zoom))
                    scaled.set_alpha(170)
                    self.brush_images[key] = scaled
                sx, sy = self._to_screen(col * self.doc.tile_w, row * self.doc.tile_h)
                surface.blit(scaled, (round(sx), round(sy)))
            pygame.draw.rect(surface, YELLOW, self._cells_rect(col, row, col + self._brush_size()[0] - 1,
                                                               row + self._brush_size()[1] - 1), width=1)
        else:
            color = RED if tool == "eraser" else (120, 200, 255) if tool == "pick" else YELLOW
            pygame.draw.rect(surface, color, self._cells_rect(col, row, col, row), width=2)

    def _cells_rect(self, c0, r0, c1, r1):
        doc = self.doc
        left, top = min(c0, c1), min(r0, r1)
        return self._screen_rect(left * doc.tile_w, top * doc.tile_h, (abs(c1 - c0) + 1) * doc.tile_w,
                                 (abs(r1 - r0) + 1) * doc.tile_h)

    def _brush_size(self):
        if self._painting_solid():
            return 1, 1
        brush = self.brush
        return (brush.w, brush.h) if brush is not None else (1, 1)

    def _brush_image(self):
        """The brush drawn as it would look (kept until it changes)."""
        if self._painting_solid():
            key = self._solid_key()
            brush: Any = Brush.one(key, 0) if key else None
        else:
            brush = self.brush
        if brush is None:
            return None
        cache_key = ("brush", id(brush), self.doc.version)
        image = self.brush_images.get(cache_key)
        if image is not None:
            return image
        self.brush_images.clear()
        doc = self.doc
        image = pygame.Surface((brush.w * doc.tile_w, brush.h * doc.tile_h), pygame.SRCALPHA)
        for _layer, cells in brush.parts:
            for i, cell in enumerate(cells):
                if cell is None:
                    continue
                tile = self._tileset_tile(cell[0], cell[1], cell[2])
                if tile is not None:
                    col, row = i % brush.w, i // brush.w
                    image.blit(tile, (col * doc.tile_w, (row + 1) * doc.tile_h - tile.get_height()))
        self.brush_images[cache_key] = image
        return image

    def _tileset_tile(self, key, local, flags=0) -> Any:
        ts = self.doc.tileset(key)
        if ts is None or not 0 <= local < ts.tilecount:
            return None
        try:
            return self.world.tile_image(ts, local, flags)
        except (WorldError, ValueError, pygame.error):
            return None

    # --- Where the mouse is ---

    def _cell_at(self, pos):
        x, y = self._to_room(pos)
        col, row = int(x // self.doc.tile_w), int(y // self.doc.tile_h)
        if x < 0 or y < 0 or col >= self.doc.width or row >= self.doc.height:
            return None
        return col, row

    def _cell_near(self, pos):
        x, y = self._to_room(pos)
        col = max(0, min(self.doc.width - 1, int(x // self.doc.tile_w)))
        row = max(0, min(self.doc.height - 1, int(y // self.doc.tile_h)))
        return col, row

    @staticmethod
    def _edge_handles(room):
        size = 10
        return {"left": pygame.Rect(room.left - size // 2, room.centery - size // 2, size, size),
                "right": pygame.Rect(room.right - size // 2, room.centery - size // 2, size, size),
                "top": pygame.Rect(room.centerx - size // 2, room.top - size // 2, size, size),
                "bottom": pygame.Rect(room.centerx - size // 2, room.bottom - size // 2, size, size)}

    def _edge_at(self, pos):
        """Which edge of the room the mouse is on (to drag it), or None."""
        if self.doc.read_only:
            return None
        doc = self.doc
        room = self._screen_rect(0, 0, doc.width * doc.tile_w, doc.height * doc.tile_h)
        x, y = pos
        for edge, rect in self._edge_handles(room).items():
            if rect.inflate(6, 6).collidepoint(pos):
                return edge
        near = 4
        if room.top <= y <= room.bottom:
            if abs(x - room.left) <= near:
                return "left"
            if abs(x - room.right) <= near:
                return "right"
        if room.left <= x <= room.right:
            if abs(y - room.top) <= near:
                return "top"
            if abs(y - room.bottom) <= near:
                return "bottom"
        return None

    # --- Painting ---

    def _painting_solid(self):
        layer: Any = self._cur_layer() if self.doc is not None else None
        return layer is not None and layer.is_solid_layer

    def _solid_key(self):
        layer = self.doc.solid_layer()
        if layer is not None:
            for gid in layer.cells:
                if gid:
                    info = self.doc.cell_info(gid)
                    if info is not None:
                        return info[0]
        found = next((t.key for t in self.doc.tilesets if maplib.is_solid_tileset(t.key, t.ts)
                      and (t.ts.tile_w, t.ts.tile_h) == (self.doc.tile_w, self.doc.tile_h)), None)
        if found is None:
            found = next((k for k, ts in self.doc.map_tilesets if maplib.is_solid_tileset(k, ts)
                          and (ts.tile_w, ts.tile_h) == (self.doc.tile_w, self.doc.tile_h)), None)
        return found

    def _can_paint(self):
        if self.doc.read_only:
            self._flash("A built-in world: look only. Duplicate it in Worlds to make your own." if self.live is None
                        else "Rooms aren't painted on a server.", GREY)
            return False
        if self._cur_layer() is None:
            self._flash("This room has no tile layer to paint on. Add one with New.", RED)
            return False
        return True

    def _gids(self, part_cells):
        if self._painting_solid():
            key = self._solid_key()
            return [self.doc.gid_for((key, 0, 0)) if key else None]
        return self.doc.gids_for(part_cells)

    def _brush_parts(self):
        """[(layer, w, h, gids)] to paint with now: each part of the brush on its layer."""
        layer = self._cur_layer()
        if self._painting_solid():
            return [(layer, 1, 1, self._gids(None))]
        brush = self.brush
        if brush is None:
            return []
        out: list = []
        by_name = {label: line for line, label in self.doc.tile_layers()}
        by_name.update({line.name: line for line, _label in self.doc.tile_layers()})
        for name, cells in brush.parts:   # (each part on the layer of its name, else the one being painted)
            target = by_name.get(name) if name else None
            if target is None:
                if name and name.lower() == maplib.SOLID_LAYER.lower():
                    continue   # (invisible walls only go on a Solid layer)
                target = layer
            out.append((target, brush.w, brush.h, self.doc.gids_for(cells)))
        return out

    def _t_view_press(self, pos, button: Any):
        """A mouse button on the room, on the Tiles tab."""
        if button == 2:
            self.tdrag = {"mode": "pan", "start": pos, "view": (self.view_x, self.view_y)}
            return
        edge = self._edge_at(pos) if button == 1 else None
        if edge is not None:
            self.tdrag = {"mode": "edge", "edge": edge, "start": pos,
                          "new": (0, 0, self.doc.width, self.doc.height)}
            return
        cell = self._cell_at(pos)
        if cell is None:
            if button == 1:   # (outside the room: move the view)
                self.tdrag = {"mode": "pan", "start": pos, "view": (self.view_x, self.view_y)}
            return
        if button == 3 or self.tool == "pick":
            self.tdrag = {"mode": "pick", "start": cell, "end": cell, "all": held_shift(), "button": button}
            return
        if not self._can_paint():
            return
        tool = self.tool
        if tool == "rect":
            self.tdrag = {"mode": "rect", "start": cell, "end": cell}
            return
        try:
            if tool == "fill":
                with self.doc.change():
                    parts = self._brush_parts()
                    if parts:
                        layer, w, h, gids = parts[0]
                        self.doc.flood(self._cur_layer(), cell[0], cell[1], w, h, gids)
                self._changed()
                return
            self.doc.begin()
            self.tdrag = {"mode": "paint", "last": cell, "erase": tool == "eraser",
                          "parts": None if tool == "eraser" else self._brush_parts()}
            self._paint_at(cell)
        except MapError as err:
            self.doc.abort()
            self.tdrag = None
            self._flash(str(err), RED)

    def _paint_at(self, cell):
        drag = self.tdrag
        col, row = cell
        if drag["erase"]:
            self.doc.set_gid(self._cur_layer(), col, row, 0)
            return
        for layer, w, h, gids in drag["parts"]:
            self.doc.stamp(layer, col - w // 2, row - h // 2, w, h, gids)

    def _t_motion(self, pos):
        drag = self.tdrag
        mode = drag["mode"]
        if mode == "pan":
            self.view_x = drag["view"][0] - (pos[0] - drag["start"][0])
            self.view_y = drag["view"][1] - (pos[1] - drag["start"][1])
            self._clamp_view()
        elif mode == "paint":
            cell = self._cell_near(pos)
            for step in _line(drag["last"], cell)[1:]:
                self._paint_at(step)
            drag["last"] = cell
            self._sync_tiles()
        elif mode in ("rect", "pick"):
            drag["end"] = self._cell_near(pos)
        elif mode == "edge":
            drag["new"] = self._edge_size(drag, pos)
        elif mode == "palette":
            cell = self._palette_cell(pos, clamp=True)
            if cell is not None:
                drag["end"] = cell
        elif mode == "scroll":
            key = drag["key"]
            self.pal_scroll[key] = (drag["from"][0] - (pos[0] - drag["start"][0]),
                                    drag["from"][1] - (pos[1] - drag["start"][1]))

    def _t_release(self, pos):
        if self.tdrag["mode"] in ("rect", "pick", "edge", "palette", "paint"):
            self._t_motion(pos)   # (where it ends counts, even with no move before it)
        drag, self.tdrag = self.tdrag, None
        mode = drag["mode"]
        if mode == "paint":
            if self.doc.end():
                self._changed()
        elif mode == "rect":
            (c0, r0), (c1, r1) = drag["start"], drag["end"]
            try:
                with self.doc.change():
                    for layer, w, h, gids in self._brush_parts():
                        self.doc.rect(layer, c0, r0, c1, r1, w, h, gids)
            except MapError as err:
                self._flash(str(err), RED)
            self._changed()
        elif mode == "pick":
            self._pick_up(drag["start"], drag["end"], drag["all"] or held_shift())
        elif mode == "edge":
            dx, dy, w, h = drag["new"]
            if (w, h) != (self.doc.width, self.doc.height) or dx or dy:
                self._resize_room(dx, dy, w, h)
        elif mode == "palette":
            self._palette_pick(drag)

    def _t_cancel(self):
        """Escape (or another tab) in the middle of something: put it back."""
        drag, self.tdrag = self.tdrag, None
        if drag is not None and drag["mode"] == "paint":
            self.doc.abort()
            self._sync_tiles()

    def _pick_up(self, start, end, every):
        """A tile (or an area) from the room becomes the brush: from the layer being painted
        (when it has something there), else the top layer that has; Shift: every layer."""
        doc = self.doc
        c1: Any
        c0: Any
        c0, c1 = sorted((start[0], end[0]))
        r1: Any
        r0: Any
        r0, r1 = sorted((start[1], end[1]))
        w, h = c1 - c0 + 1, r1 - r0 + 1
        if w * h > stamplib.MAX_SIDE ** 2 or w > stamplib.MAX_SIDE or h > stamplib.MAX_SIDE:
            self._flash(f"A brush can be up to {stamplib.MAX_SIDE}x{stamplib.MAX_SIDE} tiles.", RED)
            return

        def cells_of(layer):
            return [doc.cell_info(doc.gid(layer, c, r)) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
        layers = [layer for layer, _label in doc.tile_layers()]
        if every:
            parts = [(label, cells_of(layer)) for layer, label in reversed(doc.tile_layers())]
            parts = [p for p in parts if any(c is not None for c in p[1])]
        else:
            current = self._cur_layer()
            cells = cells_of(current) if current is not None and not current.is_solid_layer else []
            if not any(c is not None for c in cells):
                for layer in layers:
                    if not layer.is_solid_layer and layer.visible:
                        cells = cells_of(layer)
                        if any(c is not None for c in cells):
                            break
            parts = [(None, cells)] if any(c is not None for c in cells) else []
        if not parts:
            self._flash("There's nothing there to pick up.", GREY)
            return
        self.brush = Brush(w, h, parts)
        if self._painting_solid():
            self._pick_layer(next((line for line, _label in reversed(doc.tile_layers()) if not line.is_solid_layer), None))
        if self.tool in ("pick", "eraser", "fill"):
            self.tool = "pencil"
        single = self.brush.single
        if single and single[0] != self.palette_key and any(k == single[0] for k, _ts in doc.palette()):
            self.palette_key = single[0]
        self._flash(f"Picked up {w}x{h} tiles" + (f" from {len(parts)} layers" if every else "") + "."
                    if (w, h) != (1, 1) or every else "Picked up a tile.", OK)

    def _edge_size(self, drag, pos):
        """(dx, dy, width, height) while dragging an edge."""
        doc = self.doc
        edge = drag["edge"]
        step_x, step_y = doc.tile_w * self.zoom, doc.tile_h * self.zoom
        kx = round((pos[0] - drag["start"][0]) / step_x)
        ky = round((pos[1] - drag["start"][1]) / step_y)
        w, h, dx, dy = doc.width, doc.height, 0, 0
        if edge == "right":
            w = _clamp(doc.width + kx, doc.width, doc.height)
        elif edge == "left":
            w = _clamp(doc.width - kx, doc.width, doc.height)
            dx = w - doc.width
        elif edge == "bottom":
            h = _clamp(doc.height + ky, doc.height, doc.width)
        else:
            h = _clamp(doc.height - ky, doc.height, doc.width)
            dy = h - doc.height
        return dx, dy, w, h

    def _resize_room(self, dx, dy, width, height):
        """Make the room width x height (what was at (col, row) goes to (col + dx, row + dy)).
        What would end up outside is listed first, to move in or remove."""
        doc = self.doc
        px, py = dx * doc.tile_w, dy * doc.tile_h
        room_w, room_h = width * doc.tile_w, height * doc.tile_h
        placed_out = [i for i, thing in enumerate(self.model["things"])
                      if _outside(_thing_box(thing, px, py), room_w, room_h)]
        tiled_out = []
        for _layer, obj in doc.objects():
            change = self.model["tiled"].get(str(obj.get("id")), {})
            x, y, w, h = maplib.object_box(obj)
            if "x" in change:
                x, y = change["x"], change["y"] - (h if "gid" in obj else 0)
            if _outside((x + px, y + py, w, h), room_w, room_h):
                tiled_out.append(obj)
        names = [lib_label(self.model["things"][i]) for i in placed_out] + [
            f"{obj.get('type') or obj.get('class') or 'object'} '{obj.get('name') or obj.get('id')}' (made in Tiled)"
            for obj in tiled_out]

        def go(what):
            try:
                self._apply_resize(dx, dy, width, height, placed_out, [o.get("id") for o in tiled_out], what)
            except MapError as err:
                self._flash(str(err), RED)
        if not names:
            go(None)
            return
        shown = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
        self.ask(f"Make the room {width} x {height} tiles? {len(names)} thing{'s' if len(names) != 1 else ''} would "
                 f"be outside it: {shown}.", [("Move them in", lambda: go("move")),
                                              ("Remove them", lambda: go("remove")), ("Cancel", None)])

    def _apply_resize(self, dx, dy, width, height, placed_out, tiled_out, what: Any):
        doc = self.doc
        px, py = dx * doc.tile_w, dy * doc.tile_h
        room_w, room_h = width * doc.tile_w, height * doc.tile_h
        remove = set(tiled_out) if what == "remove" else set()
        move_in = set(tiled_out) if what == "move" else set()
        with doc.change():
            doc.resize(dx, dy, width, height, remove=remove, move_in=move_in)
        things = []
        for i, thing in enumerate(self.model["things"]):
            if i in placed_out and what == "remove":
                continue
            thing["x"] = _round(thing["x"] + px)
            thing["y"] = _round(thing["y"] + py)
            if i in placed_out and what == "move":
                _thing_in(thing, room_w, room_h)
            things.append(thing)
        self.model["things"] = things
        for key in list(self.model["tiled"]):
            change = self.model["tiled"][key]
            if key.isdigit() and int(key) in remove:
                self.model["tiled"].pop(key)
                continue
            if "x" in change:
                change["x"], change["y"] = _round(change["x"] + px), _round(change["y"] + py)
                if key.isdigit() and int(key) in move_in:
                    change["x"] = min(max(change["x"], 0), room_w)
                    change["y"] = min(max(change["y"], 0), room_h)
        self.selected = None
        self.view_x += px * self.zoom
        self.view_y += py * self.zoom
        self._changed()
        moved = f" {len(placed_out) + len(tiled_out)} thing(s) {'moved in' if what == 'move' else 'removed'}." \
            if what else ""
        self._flash(f"The room is {width} x {height} tiles now.{moved}", OK)

    # --- Layers ---

    def _pick_layer(self, layer):
        if layer is not None:
            self.layer_id = layer.raw.get("id")
            if self.tool == "pick":
                self.tool = "pencil"

    def _layer_change(self, change, *args) -> Any:
        if self.doc.read_only:
            self._flash("A built-in world: look only.", GREY)
            return None
        try:
            with self.doc.change():
                result = change(*args)
        except MapError as err:
            self._flash(str(err), RED)
            return None
        self._changed()
        return result

    def _new_layer(self):
        names = {layer.name for layer, _label in self.doc.tile_layers()}
        n, name = 2, "Layer"
        while name in names:
            name, n = f"Layer {n}", n + 1
        layer = self._layer_change(self.doc.add_layer, name, self._cur_layer())
        if layer is not None:
            self.layer_id = layer.raw.get("id")
            self._start_typing(("@layer", self.layer_id), "text", maplib.MAX_NAME)
            self.typing["text"] = ""   # (its name, typed: Enter with nothing keeps "Layer")

    def _rename_layer(self):
        layer = self._cur_layer()
        if layer is not None and not self.doc.read_only:
            self._start_typing(("@layer", layer.raw.get("id")), "text", maplib.MAX_NAME)

    def _remove_layer(self):
        layer = self._cur_layer()
        if layer is None:
            return
        filled = sum(1 for gid in layer.cells if gid)
        self._layer_change(self.doc.remove_layer, layer)
        self.layer_id = None
        self._cur_layer()
        if filled:
            self._flash(f"Removed {layer.name} ({filled} tile{'s' if filled != 1 else ''}). Undo brings it back.", OK)

    def _solid_button(self):
        """Invisible walls: the Solid layer (made the first time), to paint on."""
        if self.doc.read_only:
            self._flash("A built-in world: look only.", GREY)
            return
        doc = self.doc
        try:
            key = maplib.ensure_solid_tileset(doc.root, doc.tile_w, doc.tile_h)
        except (MapError, OSError) as err:
            self._flash(f"Couldn't make the solid tiles: {err}", RED)
            return
        made = doc.solid_layer() is None
        layer = self._layer_change(doc.ensure_solid_layer, key)
        if layer is None:
            return
        self.layer_id = layer.raw.get("id")
        if self.tool == "pick":
            self.tool = "pencil"
        self.show_walls = True
        self._flash(("Made the Solid layer (hidden in the game). " if made else "")
                    + "Paint invisible walls with the Pencil, Rectangle or Fill; the Eraser rubs them out.", OK)

    # --- The panel ---

    def _rows_tiles(self) -> Any:
        top, bottom = self.PANEL.y + 44, self.PANEL.bottom
        fixed = 34 + LAYER_ROW * LAYER_ROWS + 6 + 34 + 34 + 34 + 36
        rows = [(34, self._draw_layers_head), (LAYER_ROW * LAYER_ROWS + 6, self._draw_layers),
                (34, self._draw_layer_flags), (34, self._draw_palette_tabs),
                (bottom - top - fixed - 2, self._draw_palette_area), (34, self._draw_tile_row),
                (36, self._draw_tile_buttons)]
        return rows

    def _small_button(self, surface, x, y, text, action, tip, enabled=True, active=False, width=None):
        width = width or self._width(text, self.tiny) + 14
        self._button(surface, (x, y, width, 28), text, action, tip, enabled=enabled, active=active, font=self.tiny)
        return x + width + 4

    def _draw_layers_head(self, surface, x, y):
        self._text(surface, "Layers", (x, y + 6), YELLOW)
        layer = self._cur_layer()
        can = not self.doc.read_only
        bx = x + self._width("Layers") + 14
        bx = self._small_button(surface, bx, y + 2, "New", self._new_layer,
                                "A new layer over the one you're painting.", can)
        bx = self._small_button(surface, bx, y + 2, "Rename", self._rename_layer, "Rename this layer.",
                                can and layer is not None)
        bx = self._small_button(surface, bx, y + 2, "Up", lambda: self._layer_change(self.doc.move_layer, layer, True),
                                "Move it up: drawn over the layers under it.", can and layer is not None)
        bx = self._small_button(surface, bx, y + 2, "Down",
                                lambda: self._layer_change(self.doc.move_layer, layer, False),
                                "Move it down: drawn under the layers over it.", can and layer is not None)
        self._small_button(surface, bx, y + 2, "Remove", self._remove_layer,
                           "Remove this layer and its tiles (Undo brings it back).", can and layer is not None)

    def _draw_layers(self, surface, x, y):
        layers = self.doc.tile_layers()
        width = self.PANEL.width - 16
        area = pygame.Rect(x, y, width, LAYER_ROW * LAYER_ROWS)
        self.layer_area = area
        most = max(0, len(layers) - LAYER_ROWS)
        self.layer_scroll = max(0, min(self.layer_scroll, most))
        current = self._cur_layer()
        if not layers:
            self._text(surface, "No tile layers. New adds one.", (x + 6, y + 6), GREY, font=self.tiny)
        for n, (layer, label) in enumerate(layers[self.layer_scroll:self.layer_scroll + LAYER_ROWS]):
            row = pygame.Rect(x, y + n * LAYER_ROW, width, LAYER_ROW - 2)
            picked = layer is current
            if picked:
                surface.fill((50, 50, 30), row)
                pygame.draw.rect(surface, YELLOW, row, width=1)
            eye = pygame.Rect(row.x + 4, row.y + 4, 16, 16)
            if layer.is_solid_layer:
                surface.fill((200, 60, 60), eye.inflate(-4, -4))
                self.hot.append(Hot(eye, None, "The Solid layer is always hidden in the game: its tiles are "
                                               "invisible walls. Walls (under the room) shows or hides the red."))
            else:
                if layer.visible:
                    surface.fill((220, 220, 230), eye.inflate(-4, -4))
                pygame.draw.rect(surface, WHITE, eye, width=1)
                self.hot.append(Hot(eye, (lambda one=layer: self._layer_change(self.doc.set_visible, one, not one.visible))
                                    if not self.doc.read_only else None,
                                    "Show or hide this layer. A hidden layer isn't drawn in the game, but its "
                                    "walls still block the way."))
            typing = self.typing is not None and self.typing["path"] == ("@layer", layer.raw.get("id"))
            name_rect = pygame.Rect(row.x + 26, row.y + 1, row.width - 130, row.height - 2)
            if typing:
                self._text_box(surface, name_rect, ("@layer", layer.raw.get("id")), "The layer's name.",
                               limit=maplib.MAX_NAME)
            else:
                color = WHITE if layer.visible or layer.is_solid_layer else GREY
                self._text(surface, fit_text(self.small, label or "(no name)", name_rect.width - 4),
                           (name_rect.x + 2, row.y + 1), YELLOW if picked else color)
            badges = []
            if layer.is_solid_layer:
                badges.append(("invisible walls", (255, 110, 110)))
            else:
                if layer.prop("collision") is True:
                    badges.append(("walls", (255, 110, 110)))
                if layer.prop("above") is True:
                    badges.append(("over", (150, 200, 255)))
            bx = row.right - 6
            for text, color in reversed(badges):
                bx -= self._width(text, self.tiny)
                self._text(surface, text, (bx, row.y + 4), color, font=self.tiny)
                bx -= 8
            self.hot.append(Hot(pygame.Rect(row.x + 24, row.y, row.width - 24, row.height),
                                lambda one=layer: self._pick_layer(one),
                                "Paint on this layer." + (" Click Rename to change its name." if not typing else "")))
        if most:
            track = area.height
            thumb = max(14, track * LAYER_ROWS // len(layers))
            at = area.y + (track - thumb) * self.layer_scroll // most
            surface.fill(DARK, (area.right + 2, at, 3, thumb))

    def _draw_layer_flags(self, surface, x, y):
        layer = self._cur_layer()
        if layer is None:
            return
        if layer.is_solid_layer:
            self._text(surface, "Invisible walls: painted here, never drawn in the game.", (x, y + 8), GREY,
                       font=self.tiny)
            return
        can = not self.doc.read_only
        for label, prop, tip in (("Blocks the way", "collision", "Every tile on this layer is a wall."),
                                 ("Over the player", "above", "Drawn over the player (treetops, roofs).")):
            value = layer.prop(prop) is True
            self._text(surface, label, (x, y + 8), GREY, font=self.tiny)
            x += self._width(label, self.tiny) + 8
            self._button(surface, (x, y + 2, 50, 28), "On" if value else "Off",
                         lambda p=prop, v=value: self._layer_change(self.doc.set_flag, layer, p, not v), tip,
                         enabled=can, active=value, font=self.tiny)
            x += 64

    def _palette_tabs(self):
        return [(key, ts.name or key.split("/")[-1].rsplit(".", 1)[0]) for key, ts in self.doc.palette()] + \
            [("stamps", "Stamps")]

    def _draw_palette_tabs(self, surface, x, y):
        tabs = self._palette_tabs()
        if self.palette_key not in [k for k, _n in tabs]:
            self.palette_key = tabs[0][0]
        right = x + self.PANEL.width - 16
        self.tab_first = max(0, min(self.tab_first, len(tabs) - 1))
        arrows = False
        widths = [self._width(name, self.tiny) + 16 for _k, name in tabs]
        if sum(w + 3 for w in widths) > right - x:
            arrows = True
            right -= 64
        bx = x
        for i in range(self.tab_first, len(tabs)):
            key, name = tabs[i]
            width = min(widths[i], 160)
            if bx + width > right:
                break
            self._button(surface, (bx, y + 2, width, 28), name, lambda k=key: self._pick_palette(k),
                         "Your stamps: areas of tiles saved as one, for any map." if key == "stamps" else
                         f"Paint with the tileset {name} ({key}).", active=key == self.palette_key, font=self.tiny)
            if key == self.palette_key:
                surface.fill(YELLOW, (bx + 4, y + 30, width - 8, 2))
            bx += width + 3
        if arrows:
            self._small_button(surface, right + 4, y + 2, "<", lambda: setattr(self, "tab_first", self.tab_first - 1),
                               "More tilesets.", self.tab_first > 0, width=28)
            self._small_button(surface, right + 34, y + 2, ">", lambda: setattr(self, "tab_first", self.tab_first + 1),
                               "More tilesets.", self.tab_first < len(tabs) - 1, width=28)

    def _pick_palette(self, key):
        self.palette_key = key
        self.adding = None
        if key == "stamps":
            self.load_stamps()

    def _draw_palette_area(self, surface, x, y):
        area = pygame.Rect(x, y, self.PANEL.width - 14, self._rows_tiles()[4][0] - 6)
        self.palette_area = area
        pygame.draw.rect(surface, DARK, area.inflate(4, 4), width=1)
        if self.adding is not None:
            (self._draw_adding if self.adding["mode"] == "png" else self._draw_other_maps)(surface, area)
            return
        if self.palette_key == "stamps":
            self._draw_stamps(surface, area)
            return
        ts = self.doc.tileset(self.palette_key)
        if ts is None:
            self._text(surface, "This map has no tilesets yet. Add one below.", (x + 8, y + 8), GREY)
            return
        scaled = self._palette_sheet(ts)
        if scaled is None:
            self._text(surface, f"The picture of {ts.name} can't be loaded.", (x + 8, y + 8), RED)
            return
        scale = self._pal_scale(ts)
        sx, sy = self._clamp_pal(ts, area)
        surface.blit(scaled, area.topleft, pygame.Rect(sx, sy, min(area.width, scaled.get_width() - sx),
                                                       min(area.height, scaled.get_height() - sy)))
        step_x, step_y = (ts.tile_w + ts.spacing) * scale, (ts.tile_h + ts.spacing) * scale
        for local in range(ts.tilecount):   # (always-solid tiles: a red corner)
            if self.doc.solid_tile(self.palette_key, local):
                tx, ty, _w, _h = ts.source_rect(local)
                px, py = area.x + tx * scale - sx, area.y + ty * scale - sy
                if area.collidepoint(px + 1, py + 1) and area.collidepoint(px + ts.tile_w * scale - 2, py + 1):
                    pygame.draw.polygon(surface, (255, 80, 80), [(px + ts.tile_w * scale - 9, py), (px + ts.tile_w * scale - 1, py),
                                                                 (px + ts.tile_w * scale - 1, py + 8)])
        marked = self._palette_marked(ts)
        if marked is not None:
            c0, r0, c1, r1 = marked
            rect = pygame.Rect(area.x + (ts.margin + c0 * (ts.tile_w + ts.spacing)) * scale - sx,
                               area.y + (ts.margin + r0 * (ts.tile_h + ts.spacing)) * scale - sy,
                               (c1 - c0 + 1) * step_x - ts.spacing * scale, (r1 - r0 + 1) * step_y - ts.spacing * scale)
            if rect.colliderect(area):
                pygame.draw.rect(surface, YELLOW, rect.clip(area.inflate(2, 2)), width=2)
        self.hot.append(Hot(area, self._palette_press,
                            "Click a tile to paint with it; drag across several for an area. The wheel scrolls "
                            "(Shift: sideways); the middle button drags it. A red corner: always solid.",
                            right=self._palette_press))

    def _pal_scale(self, ts):
        sheet_w = ts.margin * 2 + ts.columns * (ts.tile_w + ts.spacing)
        return max(1, min(3 if ts.tile_w <= 12 else 2, (self.PANEL.width - 14) // max(1, sheet_w)))

    def _palette_sheet(self, ts):
        scale = self._pal_scale(ts)
        key = (str(ts.image), scale)
        scaled = self.sheets.get(key)
        if scaled is None:
            try:
                sheet = self.world.tile_sheet(ts)
            except (WorldError, OSError, pygame.error):
                return None
            scaled = sheet if scale == 1 else pygame.transform.scale(
                sheet, (sheet.get_width() * scale, sheet.get_height() * scale))
            self.sheets[key] = scaled
        return scaled

    def _clamp_pal(self, ts, area):
        scaled = self._palette_sheet(ts)
        sx, sy = self.pal_scroll.get(self.palette_key, (0, 0))
        if scaled is not None:
            sx = max(0, min(sx, scaled.get_width() - area.width))
            sy = max(0, min(sy, scaled.get_height() - area.height))
        self.pal_scroll[self.palette_key] = (sx, sy)
        return sx, sy

    def _palette_cell(self, pos, clamp=False):
        ts = self.doc.tileset(self.palette_key)
        area = getattr(self, "palette_area", None)
        if ts is None or area is None:
            return None
        scale = self._pal_scale(ts)
        sx, sy = self.pal_scroll.get(self.palette_key, (0, 0))
        px = (pos[0] - area.x + sx) / scale - ts.margin
        py = (pos[1] - area.y + sy) / scale - ts.margin
        col, row = int(px // (ts.tile_w + ts.spacing)), int(py // (ts.tile_h + ts.spacing))
        rows = (ts.tilecount + ts.columns - 1) // ts.columns
        if clamp:
            return max(0, min(ts.columns - 1, col)), max(0, min(rows - 1, row))
        if px < 0 or py < 0 or not (0 <= col < ts.columns and 0 <= row < rows):
            return None
        return col, row

    def _palette_press(self):
        pos = self.press_pos
        cell = self._palette_cell(pos)
        if cell is None:
            return
        self.tdrag = {"mode": "palette", "key": self.palette_key, "start": cell, "end": cell}

    def _palette_pick(self, drag):
        ts = self.doc.tileset(drag["key"])
        if ts is None:
            return
        (c0, r0), (c1, r1) = drag["start"], drag["end"]
        c1: Any
        c0: Any
        c0, c1 = sorted((c0, c1))
        r1: Any
        r0: Any
        r0, r1 = sorted((r0, r1))
        cells = []
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                local = row * ts.columns + col
                cells.append((drag["key"], local, 0) if local < ts.tilecount else None)
        self.brush = Brush(c1 - c0 + 1, r1 - r0 + 1, [(None, cells)])
        self.brush_images.clear()
        if self.tool in ("eraser", "pick"):
            self.tool = "pencil"
        if self._painting_solid():
            self._pick_layer(next((line for line, _label in reversed(self.doc.tile_layers()) if not line.is_solid_layer), None))

    def _palette_marked(self, ts):
        """(c0, r0, c1, r1) in the tileset of the brush, when it's a block from it."""
        brush = self.brush
        if brush is None or len(brush.parts) != 1:
            return None
        cells = brush.parts[0][1]
        first = cells[0]
        if first is None or first[0] != self.palette_key:
            return None
        c0, r0 = first[1] % ts.columns, first[1] // ts.columns
        for i, cell in enumerate(cells):
            want = (r0 + i // brush.w) * ts.columns + c0 + i % brush.w
            if cell is not None and (cell[0] != self.palette_key or cell[1] != want):
                return None
        return c0, r0, c0 + brush.w - 1, r0 + brush.h - 1

    def _draw_tile_row(self, surface, x, y):
        if self.adding is not None:
            return
        if self.palette_key == "stamps":
            stamp = self._stamp()
            text = (f"{stamp.name}: {stamp.w}x{stamp.h} tiles" + (f", {len(stamp.parts)} layers"
                                                                  if len(stamp.parts) > 1 else "")
                    if stamp is not None else "Click a stamp to paint with it.")
            self._text(surface, fit_text(self.small, text, self.PANEL.width - 20), (x, y + 6), GREY)
            return
        brush = self.brush
        single: Any = brush.single if brush is not None else None
        if single is not None and single[0] == self.palette_key:
            key, local = single
            self._text(surface, f"Tile {local}", (x, y + 6), WHITE)
            bx = x + self._width(f"Tile {local}") + 16
            self._text(surface, "Always solid", (bx, y + 8), GREY, font=self.tiny)
            bx += self._width("Always solid", self.tiny) + 8
            value = self.doc.solid_tile(key, local)
            self._button(surface, (bx, y + 2, 50, 28), "On" if value else "Off",
                         lambda: self._set_solid(key, local, not value),
                         "This tile is a wall wherever it's used, like water (it belongs to the tileset, so it "
                         "counts in every room of the map that uses it).", enabled=not self.doc.read_only,
                         active=value, font=self.tiny)
            self._button(surface, (self.PANEL.right - 66, y + 2, 60, 28), "Draw", lambda: self.draw_tile(key, local),
                         "Draw this tile pixel by pixel, or new ones (the sprite maker). It changes the tileset, so "
                         "every room of this map that uses the tile shows it." if not self.doc.read_only else
                         "A built-in map: look only. Duplicate the world in Worlds to draw its tiles.",
                         enabled=not self.doc.read_only, font=self.tiny)
        elif brush is not None:
            text = f"Brush: {brush.w}x{brush.h} tiles" + (f" on {len(brush.parts)} layers" if len(brush.parts) > 1 else "")
            self._text(surface, text, (x, y + 6), WHITE)
        else:
            self._text(surface, "Click a tile to paint with it.", (x, y + 6), GREY)

    def _set_solid(self, key, local, value):
        try:
            with self.doc.change():
                self.doc.set_tile_solid(key, local, value)
        except MapError as err:
            self._flash(str(err), RED)
            return
        self._changed()

    def _draw_tile_buttons(self, surface, x, y):
        can = not self.doc.read_only
        if self.adding is not None:
            if self.adding["mode"] == "png":
                bx = self._small_button(surface, x, y + 4, "Add it", self._finish_adding,
                                        "Add the picture to the map as a tileset, cut into tiles of this size.", can)
            else:
                bx = x
            self._small_button(surface, bx, y + 4, "Cancel", lambda: setattr(self, "adding", None), "Don't add one.")
            return
        if self.palette_key == "stamps":
            stamp = self._stamp()
            bx = self._small_button(surface, x, y + 4, "Save brush", self._save_stamp,
                                    "Save the brush (tiles you picked up, or from a tileset) as a stamp of yours.",
                                    self.brush is not None and not self._painting_solid())
            bx = self._small_button(surface, bx, y + 4, "Rename", self._rename_stamp, "Rename this stamp.",
                                    stamp is not None)
            bx = self._small_button(surface, bx, y + 4, "Delete", self._delete_stamp, "Delete this stamp.",
                                    stamp is not None)
            bx = self._small_button(surface, bx, y + 4, "Export", self._export_stamp,
                                    "Make a .zip of this stamp (in UserData/exports) to share.", stamp is not None)
            bx = self._small_button(surface, bx, y + 4, "Import", lambda: self._import_zip("stamp"),
                                    "A stamp's .zip (made with Export). You can drop one on the window too.")
            self._small_button(surface, bx, y + 4, "Library", self._open_shared,
                               "Stamps and tilesets other players shared (18c: through your master server).")
            return
        bx = self._small_button(surface, x, y + 4, "Add tileset", self._add_tileset,
                                "Add a tileset to the map: a picture cut into tiles, or a copy of another map's.", can)
        bx = self._small_button(surface, bx, y + 4, "Import", lambda: self._import_zip("tileset"),
                                "A tileset's .zip (made with Export). You can drop one on the window too.", can)
        bx = self._small_button(surface, bx, y + 4, "Export", self._export_tileset,
                                "Make a .zip of this tileset and its picture (in UserData/exports) to share.",
                                self.doc.tileset(self.palette_key) is not None)
        self._small_button(surface, bx, y + 4, "Library", self._open_shared,
                           "Tilesets and stamps other players shared (through your master server); Get puts them "
                           "in this map.", can)

    def _open_shared(self):
        """(18c) The library, for tilesets and stamps (main.py sets on_library)."""
        if getattr(self, "on_library", None) is not None:
            self.on_library()

    # --- (18b) Drawing tiles: the sprite maker ---

    def _new_blank_tileset(self):
        if self.doc.read_only:
            return
        size = (self.doc.tile_w, self.doc.tile_h)
        if any(side > pixellib.MAX_SIDE for side in size):
            self._flash(f"This map's tiles are {size[0]}x{size[1]}: too big to draw here.", RED)
            return
        try:
            key = maplib.add_blank_tileset(self.doc.root, size[0], size[1], "My tiles")
        except (MapError, OSError) as err:
            self._flash(f"Couldn't make one: {err}", RED)
            return
        self.tileset_added(key, "Made")
        self.draw_tile(key, 0)

    def draw_tile(self, key, local):
        """Open the sprite maker on a tileset, at one of its tiles."""
        if self.doc.read_only:
            self._flash("A built-in map: look only. Duplicate the world in Worlds to draw its tiles.", GREY)
            return
        ts = self.doc.tileset(key)
        if ts is None or maplib.is_solid_tileset(key, ts):
            return
        if ts.tile_w > pixellib.MAX_SIDE or ts.tile_h > pixellib.MAX_SIDE:
            self._flash(f"Its tiles are {ts.tile_w}x{ts.tile_h}: too big to draw here (up to "
                        f"{pixellib.MAX_SIDE}x{pixellib.MAX_SIDE}).", RED)
            return
        try:
            picture = pygame.image.load(str(ts.image))
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't open its picture ({err}).", RED)
            return
        width, height = picture.get_size()
        raw = _tobytes(picture)
        frames = []
        for i in range(ts.tilecount):
            x, y, w, h = ts.source_rect(i)
            canvas = pixellib.from_rgba(raw, width, (x, y, w, h)) if x + w <= width and y + h <= height else \
                pixellib.Canvas(w, h)
            frames.append(Frame.of(canvas, i))
        tracks = [Track("tiles", ts.name or key, frames)]
        self._drawing_tiles = {"key": key, "image": ts.image}

        def go(its_tracks, index):
            error = self.pixel.open(f"Drawing tiles: {ts.name or key}", its_tracks,
                                    on_done=lambda editor: self._tiles_drawn(editor, key), ask=self.ask,
                                    current="tiles", index=index, palette=maplib.tileset_palette(self.doc.root, key),
                                    kind="tile", can_add=not key.startswith("room:"), can_delete=False,
                                    max_frames=4096, pick_png=getattr(self, "pick_png", None),
                                    on_cancel=lambda: _drop_tile_draft(self.place, key))
            if error:
                self._flash(error, RED)
        found = _find_tile_draft(self.place, key, ts.image)
        if found is not None:
            draft, when = found
            restored = PixelEditor.tracks_from_draft(draft, lambda ref: isinstance(ref, int) and 0 <= ref < ts.tilecount)

            def resume():
                if restored is None:
                    go(tracks, local)
                    return
                go(restored, draft.get("index", local))
                if draft.get("palette"):
                    self.pixel.palette = pixellib.clean_palette(draft["palette"])

            def start_again():
                _drop_tile_draft(self.place, key)
                go(tracks, local)
            self.ask(f"You were drawing these tiles when the game closed ({time.strftime('%d %b, %H:%M', time.localtime(when))}). "
                     "Open that drawing?", [("Open it", resume), ("Start again", start_again)])
            return
        go(tracks, local)

    def keep_tile_draft(self):
        drawing = getattr(self, "_drawing_tiles", None)
        if drawing is None or not self.pixel.dirty:
            return
        try:
            TILE_DRAFTS.mkdir(parents=True, exist_ok=True)
            wf.write_json(_tile_draft_path(self.place, drawing["key"]), {"saved": time.time(), "draft": self.pixel.draft()})
        except OSError as err:
            print(f"[maps] couldn't keep a drawing: {err}")

    def _tiles_drawn(self, editor, key):
        """Done: the tiles into the tileset's picture (saved now). Returns None or why not."""
        ts = self.doc.tileset(key)
        if ts is None:
            return f"{key} can't be found any more."
        try:
            picture = pygame.image.load(str(ts.image))
        except (OSError, pygame.error) as err:
            return f"Couldn't open its picture ({err})."
        width, height = picture.get_size()
        raw = bytearray(_tobytes(picture))
        frames = editor.tracks[0].frames
        count = ts.tilecount
        added = [f for f in frames if f.ref is None]
        if added:
            columns = max(1, ts.columns)
            total = count + len(added)
            rows = -(-total // columns)
            need_w = ts.margin * 2 + columns * ts.tile_w + (columns - 1) * ts.spacing
            need_h = ts.margin * 2 + rows * ts.tile_h + (rows - 1) * ts.spacing
            new_w, new_h = max(width, need_w), max(height, need_h)
            if max(new_w, new_h) > maplib.MAX_TILESET_SIDE:
                return f"The tileset's picture would be too big ({new_w}x{new_h}): fewer new tiles."
            if (new_w, new_h) != (width, height):
                grown = bytearray(new_w * new_h * 4)
                for y in range(height):
                    grown[y * new_w * 4:y * new_w * 4 + width * 4] = raw[y * width * 4:(y + 1) * width * 4]
                raw, width, height = grown, new_w, new_h
        number = count
        for frame in frames:
            local = frame.ref
            if local is None:
                local, number = number, number + 1
                frame.ref = local
            if frame.changed:
                x, y, _w, _h = ts.source_rect(local)
                pixellib.into_rgba(raw, width, frame.canvas, x, y)
        try:
            image = pygame.image.frombytes(bytes(raw), (width, height), "RGBA")
            temp = ts.image.with_name(ts.image.name + ".tmp")
            with open(temp, "wb") as file:
                pygame.image.save(image, file, ts.image.name)
            temp.replace(ts.image)
            if added:
                maplib.grow_tileset(self.doc.root, key, number, width, height)
            if editor.palette_changed:
                maplib.set_tileset_palette(self.doc.root, key, editor.palette)
        except (OSError, pygame.error, MapError) as err:
            return f"Couldn't save the tiles: {err}"
        _drop_tile_draft(self.place, key)
        self._tiles_reload(key, ts.image)
        self._flash(f"Saved the tiles ({ts.name or key}" + (f", {len(added)} new" if added else "") +
                    "): every room of this map that uses them shows them.", OK)
        return None

    def _tiles_reload(self, key, image):
        """The tileset's picture (and maybe its size) changed: everything showing it again."""
        self.world.forget_tiles(image)
        for k in [k for k in self.sheets if str(image) in (str(k[0]), str(k[1]) if len(k) > 1 else "")]:
            self.sheets.pop(k, None)
        self.brush_images.clear()
        self.doc.refresh_map_tilesets()
        for t in self.doc.tilesets:
            if t.key == key and t.path is not None:
                try:
                    fresh = tiled.load_tileset(t.path, self.doc.root)
                except (tiled.TiledError, OSError, ValueError):
                    continue
                fresh.firstgid = t.firstgid
                t.ts = fresh
        self.doc.spread_tilesets()
        self.doc.version += 1
        self._rebuild_room()

    # --- The bar under the room ---

    def _draw_tiles_bar(self, surface):
        bar = self.BAR_AREA
        x, y = bar.x + 6, bar.y + 4
        for tool, label, _key, tip in TOOLS:
            x = self._small_button(surface, x, y, label, lambda t=tool: self._set_tool(t), tip,
                                   active=self.tool == tool)
        x += 6
        self._small_button(surface, x, y, "Solid", self._solid_button,
                           "Invisible walls: paint on the Solid layer (made the first time), shown in red. The "
                           "Eraser rubs them out.", not self.doc.read_only, active=self._painting_solid())
        y = bar.y + 40
        x = bar.x + 6
        for label, attr, tip in (("Grid", "show_grid", "Show the tiles' grid."),
                                 ("Walls", "show_walls", "Show what blocks the way in red (invisible walls, "
                                  "solid layers and always-solid tiles)."),
                                 ("Things", "show_things", "Show what's placed in the room while painting.")):
            value = getattr(self, attr)
            x = self._small_button(surface, x, y, label, lambda a=attr: self._toggle_view(a), tip, active=value)
        self._text(surface, f"{self.doc.width} x {self.doc.height} tiles", (x + 10, y + 6), GREY, font=self.tiny)
        self._draw_zoom(surface, bar.right - 230, y)

    def _toggle_view(self, attr):
        setattr(self, attr, not getattr(self, attr))

    def _set_tool(self, tool):
        self.tool = tool
        if tool in ("pencil", "rect", "fill") and self.brush is None and not self._painting_solid():
            self._flash("Pick a tile in the panel first.", GREY)

    def _tiles_key(self, key):
        """A key on the Tiles tab. True if it was used."""
        for tool, _label, tool_key, _help in TOOLS:
            if key == tool_key:
                self._set_tool(tool)
                return True
        if key == pygame.K_s:
            self._solid_button()
            return True
        return False

    def _tiles_wheel(self, pos, evt):
        """The wheel over the panel: the layers or the palette scroll."""
        if getattr(self, "layer_area", None) is not None and self.layer_area.collidepoint(pos):
            self.layer_scroll = max(0, self.layer_scroll - evt.y)
            return True
        area = getattr(self, "palette_area", None)
        if area is not None and area.collidepoint(pos) and self.adding is None:
            if self.palette_key == "stamps":
                self.stamp_scroll = max(0, getattr(self, "stamp_scroll", 0) - evt.y * 40)
                return True
            sx, sy = self.pal_scroll.get(self.palette_key, (0, 0))
            if held_shift():
                sx -= evt.y * 40
            else:
                sy -= evt.y * 40
                sx -= getattr(evt, "x", 0) * 40
            self.pal_scroll[self.palette_key] = (sx, sy)
            return True
        return False

    def _tiles_panel_middle(self, pos):
        """The middle button on the palette drags it."""
        area = getattr(self, "palette_area", None)
        if area is not None and area.collidepoint(pos) and self.palette_key != "stamps" and self.adding is None:
            self.tdrag = {"mode": "scroll", "key": self.palette_key, "start": pos,
                          "from": self.pal_scroll.get(self.palette_key, (0, 0))}
            return True
        return False

    # --- Typing (layer, stamp and tileset names) ---

    def _get(self, path, default=None):
        if path and isinstance(path[0], str) and path[0].startswith("@"):
            if path[0] == "@layer":
                layer: Any = next((line for line, _label in self.doc.tile_layers() if line.raw.get("id") == path[1]), None)
                return layer.name if layer is not None else default
            if path[0] == "@stamp":
                stamp: Any = next((s for s in self.stamps or [] if s.id == path[1]), None)
                return stamp.name if stamp is not None else default
            if path[0] == "@tsname" and self.adding is not None:
                return self.adding.get("name", default)
            return default
        return super()._get(path, default)

    def _set(self, path, value, commit=True, merge=None):
        if path and isinstance(path[0], str) and path[0].startswith("@"):
            text = " ".join(str(value or "").split())
            if not text:
                return
            if path[0] == "@layer":
                layer = next((line for line, _label in self.doc.tile_layers() if line.raw.get("id") == path[1]), None)
                if layer is not None:
                    self._layer_change(self.doc.rename_layer, layer, text)
            elif path[0] == "@stamp":
                stamp = next((s for s in self.stamps or [] if s.id == path[1]), None)
                if stamp is not None:
                    try:
                        stamplib.rename_stamp(stamp, text)
                    except OSError as err:
                        self._flash(f"Couldn't rename it: {err}", RED)
                    self.load_stamps()
            elif path[0] == "@tsname" and self.adding is not None:
                self.adding["name"] = text[:maplib.MAX_NAME]
            return
        super()._set(path, value, commit, merge)

    # --- Tilesets ---

    @staticmethod
    def _pick_file(title, kinds):
        if not desktop.dialogs_available():
            return None
        was_fullscreen = pygame.display.is_fullscreen()
        if was_fullscreen:   # (the dialog can open behind a fullscreen game)
            pygame.display.toggle_fullscreen()
        try:
            return desktop.pick_file(title, kinds)
        finally:
            if was_fullscreen:
                pygame.display.toggle_fullscreen()

    def _add_tileset(self):
        def picture():
            if not desktop.dialogs_available():
                self._flash("Drag a .png onto the window to make a tileset from it.", GREY)
                return
            path = self._pick_file("Choose a tileset picture (.png)", [("Pictures", "*.png"), ("All files", "*.*")])
            if path is not None:
                self.start_png_tileset(path)
        self.ask("Add a tileset to this map from a picture (.png, cut into tiles), draw one from nothing, or "
                 "copy one from another map?",
                 [("A picture", picture), ("Draw one", self._new_blank_tileset), ("Another map", self._other_maps),
                  ("Cancel", None)])

    def start_png_tileset(self, path):
        """A picture to cut into tiles: the panel asks the tile size and name first."""
        if self.doc.read_only:
            self._flash("A built-in world: look only.", GREY)
            return
        try:
            maplib.read_png(path)
            image = pygame.image.load(str(path))
        except (MapError, pygame.error, OSError) as err:
            self._flash(f"Can't use that picture: {err}", RED)
            return
        stem = os.path.splitext(os.path.basename(str(path)))[0]
        self.adding = {"mode": "png", "path": path, "image": image, "tile": self.doc.tile_w if self.doc.tile_w in
                       TILE_SIZES else 20, "name": stem[:maplib.MAX_NAME], "scaled": None}

    def _draw_adding(self, surface, area):
        adding = self.adding
        image = adding["image"]
        size = adding["tile"]
        iw, ih = image.get_size()
        x, y = area.x + 6, area.y + 4
        self._text(surface, fit_text(self.small, f"A tileset from {os.path.basename(str(adding['path']))}",
                                     area.width - 12), (x, y), YELLOW)
        y += 30

        def step(direction):
            i = TILE_SIZES.index(size) if size in TILE_SIZES else 4
            adding["tile"] = TILE_SIZES[(i + direction) % len(TILE_SIZES)]
        self._text(surface, "Tile size", (x, y + 4), GREY, font=self.tiny)
        self._cycle(surface, pygame.Rect(x + 90, y, 120, 28), size, {s: f"{s} x {s}" for s in TILE_SIZES}, step,
                    "How big each tile is in the picture, in pixels.")
        columns, rows = iw // size, ih // size
        self._text(surface, f"{columns} x {rows} = {columns * rows} tiles" if columns and rows else "Too small",
                   (x + 230, y + 4), WHITE if columns and rows else RED, font=self.tiny)
        y += 34
        self._text(surface, "Name", (x, y + 4), GREY, font=self.tiny)
        self._text_box(surface, pygame.Rect(x + 90, y, area.width - 110, 28), ("@tsname",),
                       "The tileset's name (its file is tilesets/<name>.tsj).", limit=maplib.MAX_NAME)
        y += 36
        box = pygame.Rect(x, y, area.width - 12, area.bottom - y - 4)
        scale = max(1, min(4, box.width // max(1, iw), box.height // max(1, ih))) if iw <= box.width else 1
        key = (scale, size)
        if adding["scaled"] is None or adding["scaled"][0] != key:
            shown = image if scale == 1 else pygame.transform.scale(image, (iw * scale, ih * scale))
            adding["scaled"] = (key, shown)
        shown = adding["scaled"][1]
        surface.blit(shown, box.topleft, pygame.Rect(0, 0, min(box.width, shown.get_width()),
                                                     min(box.height, shown.get_height())))
        step_px = size * scale
        if step_px >= 4:
            right, bottom = box.x + min(box.width, columns * step_px), box.y + min(box.height, rows * step_px)
            for gx in range(box.x, right + 1, step_px):
                pygame.draw.line(surface, (255, 220, 80), (gx, box.y), (gx, bottom))
            for gy in range(box.y, bottom + 1, step_px):
                pygame.draw.line(surface, (255, 220, 80), (box.x, gy), (right, gy))

    def _finish_adding(self):
        adding = self.adding
        self._stop_typing()
        try:
            key = maplib.add_png_tileset(self.doc.root, adding["path"], adding["tile"], adding["tile"],
                                         adding.get("name") or "tileset")
        except (MapError, OSError) as err:
            self._flash(f"Couldn't add it: {err}", RED)
            return
        self.adding = None
        self.tileset_added(key, "Added")

    def tileset_added(self, key, verb):
        self.doc.refresh_map_tilesets()
        ts = self.doc.tileset(key)
        if ts is None:
            self._flash(f"{key} can't be read.", RED)
            return
        try:
            self.world.tile_sheet(ts)
        except WorldError as err:
            self._flash(f"{verb} {key}, but its picture can't be used: {err}", RED)
            return
        self.palette_key = key
        self.brush = Brush.one(key, 0)
        self.brush_images.clear()
        if self.tool in ("eraser", "pick"):
            self.tool = "pencil"
        self._flash(f"{verb} the tileset {ts.name or key} ({ts.tilecount} tiles) to {self.place.name}: "
                    f"{key}. Every room of this map can use it.", OK)

    def _other_maps(self):
        """Another map's tilesets, to copy in."""
        from placelib import places
        choices = []
        here = self.doc.root.resolve()
        for place in places():
            if place.world_root.resolve() == here:
                continue
            tilesets, _problems = maplib.map_tilesets(place.world_root)
            for key, ts in tilesets:
                if not maplib.is_solid_tileset(key, ts):
                    choices.append((place, key, ts))
        if not choices:
            self._flash("No other map has tilesets to copy.", GREY)
            return
        self.adding = {"mode": "maps", "choices": choices, "scroll": 0}

    def _draw_other_maps(self, surface, area):
        adding = self.adding
        x, y = area.x + 6, area.y + 4
        self._text(surface, "Copy a tileset from another map", (x, y), YELLOW)
        y += 32
        rows = (area.bottom - y) // 32
        for place, key, ts in adding["choices"][:rows]:
            label = f"{place.name}: {ts.name or key} ({ts.tilecount} tiles of {ts.tile_w}x{ts.tile_h})"
            self._button(surface, (x, y, area.width - 12, 30), fit_text(self.tiny, label, area.width - 24),
                         lambda p=place, k=key: self._copy_tileset(p, k),
                         "Copy it (and its picture) into this map's tilesets.", font=self.tiny)
            y += 32

    def _copy_tileset(self, place, key):
        try:
            new_key = maplib.bring_tileset(place.world_root, place.world_root / key, self.doc.root)
        except (MapError, OSError) as err:
            self._flash(f"Couldn't copy it: {err}", RED)
            return
        self.adding = None
        self.tileset_added(new_key, "Copied")

    def _export_tileset(self):
        key = self.palette_key
        if self.doc.tileset(key) is None:
            return
        try:
            path = maplib.export_tileset(self.doc.tileset_source(key))
        except (MapError, OSError) as err:
            self._flash(f"Couldn't export it: {err}", RED)
            return
        desktop.open_folder(path.parent)
        self._flash(f"Exported to {path.name} (in UserData/exports). Send that file to share the tileset.", OK)

    def _import_zip(self, kind):
        if not desktop.dialogs_available():
            self._flash(f"Drag a {kind}'s .zip onto the window to import it.", GREY)
            return
        path = self._pick_file(f"Choose a {kind}'s .zip", [(f"{kind.title()}s", "*.zip"), ("All files", "*.*")])
        if path is not None:
            self.import_zip(path, kind)

    def import_zip(self, path, kind):
        """A tileset's or stamp's .zip (picked, or dropped on the Tiles tab)."""
        if kind == "stamp":
            try:
                stamp = stamplib.import_stamp(path)
            except (MapError, OSError) as err:
                self._flash(f"Import failed: {err}", RED)
                return
            self.palette_key = "stamps"
            self.load_stamps()
            self.stamp_pick = stamp.id
            self._flash(f"Imported the stamp {stamp.name}.", OK)
            return
        if self.doc.read_only:
            self._flash("A built-in world: look only.", GREY)
            return
        try:
            key = maplib.import_tileset(self.doc.root, path)
        except (MapError, OSError) as err:
            self._flash(f"Import failed: {err}", RED)
            return
        self.tileset_added(key, "Imported")

    def tiles_drop(self, path):
        """A file dropped on the window while the Tiles tab is open. True if it was used."""
        import importer
        suffix = os.path.splitext(str(path))[1].lower()
        if suffix == ".png":
            self.start_png_tileset(path)
            return True
        if suffix == ".zip":
            try:
                found = importer.recognise(path)
            except importer.ImportKindError as err:
                self._flash(str(err), RED)
                return True
            if found.kind in ("stamp", "tileset"):
                self.import_zip(path, found.kind)
            elif found.kind == "room":
                self._flash("That's a room template: import it in the room list (Create > Maps).", GREY)
            else:
                self._flash(f"That's {importer.NOUNS.get(found.kind, 'something else')}: Create > Import takes it.",
                            GREY)
            return True
        return False

    # --- Stamps ---

    def load_stamps(self):
        self.stamps, self.stamp_problems = stamplib.list_stamps()
        self.stamp_thumbs.clear()

    def _stamp(self) -> Any:
        return next((s for s in self.stamps or [] if s.id == self.stamp_pick), None)

    def _draw_stamps(self, surface, area):
        if self.stamps is None:
            self.load_stamps()
        if not self.stamps:
            self._text(surface, "No stamps yet. Pick up an area of the room (right-drag),", (area.x + 8, area.y + 8),
                       GREY, font=self.tiny)
            self._text(surface, "then Save brush keeps it as a stamp for any map.", (area.x + 8, area.y + 28), GREY,
                       font=self.tiny)
            return
        per_row = max(1, area.width // STAMP_BOX)
        rows = (len(self.stamps) + per_row - 1) // per_row
        most = max(0, rows * STAMP_BOX - area.height)
        self.stamp_scroll = max(0, min(getattr(self, "stamp_scroll", 0), most))
        for i, stamp in enumerate(self.stamps):
            box = pygame.Rect(area.x + (i % per_row) * STAMP_BOX, area.y + (i // per_row) * STAMP_BOX - self.stamp_scroll,
                              STAMP_BOX - 6, STAMP_BOX - 6)
            if box.bottom > area.bottom or box.top < area.top:
                continue
            thumb = self._stamp_thumb(stamp)
            if thumb is not None:
                surface.blit(thumb, (box.centerx - thumb.get_width() // 2, box.y + 4 + (80 - thumb.get_height()) // 2))
            self._text(surface, fit_text(self.tiny, stamp.name, box.width - 4), (box.centerx, box.bottom - 20), WHITE,
                       font=self.tiny, center=True)
            picked = stamp.id == self.stamp_pick
            pygame.draw.rect(surface, YELLOW if picked else DARK, box, width=2 if picked else 1)
            self.hot.append(Hot(box, lambda s=stamp: self._use_stamp(s),
                                f"{stamp.name}: {stamp.w}x{stamp.h} tiles. Click to paint with it (its tilesets are "
                                "copied into this map if they aren't there)."))

    def _stamp_thumb(self, stamp):
        thumb = self.stamp_thumbs.get(stamp.id)
        if thumb is not None:
            return thumb
        tilesets = stamplib.tilesets_of(stamp)
        size = next(((ts.tile_w, ts.tile_h) for ts in tilesets if ts is not None), (20, 20))
        image = pygame.Surface((stamp.w * size[0], stamp.h * size[1]), pygame.SRCALPHA)
        for _layer, cells in stamp.parts:
            for i, cell in enumerate(cells):
                if cell is None or tilesets[cell[0]] is None:
                    continue
                ts = tilesets[cell[0]]
                try:
                    sheet = self.sheets.get(("stamp", str(ts.image)))
                    if sheet is None:
                        sheet = pygame.image.load(str(ts.image)).convert_alpha()
                        self.sheets[("stamp", str(ts.image))] = sheet
                    tile = sheet.subsurface(ts.source_rect(cell[1]))
                except (pygame.error, OSError, ValueError):
                    continue
                image.blit(tile, ((i % stamp.w) * size[0], (i // stamp.w + 1) * size[1] - tile.get_height()))
        scale = min(80 / max(1, image.get_width()), 80 / max(1, image.get_height()))
        if scale >= 1:
            scale = int(min(4, scale))
        thumb = pygame.transform.scale(image, (max(1, round(image.get_width() * scale)),
                                               max(1, round(image.get_height() * scale))))
        self.stamp_thumbs[stamp.id] = thumb
        return thumb

    def _use_stamp(self, stamp):
        self.stamp_pick = stamp.id
        if self.doc.read_only:
            self._flash("A built-in world: look only.", GREY)
            return
        try:
            brush = stamplib.brush_of(stamp, self.doc.root)
        except (MapError, OSError) as err:
            self._flash(f"Can't use it: {err}", RED)
            return
        self.doc.refresh_map_tilesets()
        self.brush = brush
        self.brush_images.clear()
        if self.tool in ("eraser", "pick", "fill"):
            self.tool = "pencil"
        if self._painting_solid():
            self._pick_layer(next((line for line, _label in reversed(self.doc.tile_layers()) if not line.is_solid_layer), None))

    def _save_stamp(self):
        brush = self.brush
        if brush is None:
            return
        n, names = 1, {s.name for s in self.stamps or []}
        while f"Stamp {n}" in names:
            n += 1
        try:
            stamp = stamplib.save_stamp(f"Stamp {n}", brush, self.doc.tileset_source)
        except (MapError, OSError) as err:
            self._flash(f"Couldn't save it: {err}", RED)
            return
        self.load_stamps()
        self.stamp_pick = stamp.id
        self._start_typing(("@stamp", stamp.id), "text", stamplib.MAX_NAME)
        self.typing["text"] = ""
        self._flash("Saved as a stamp. Type its name (Enter keeps it).", OK)

    def _rename_stamp(self):
        stamp = self._stamp()
        if stamp is not None:
            self._start_typing(("@stamp", stamp.id), "text", stamplib.MAX_NAME)
            self._flash("Type its new name (Enter keeps it).", GREY)

    def _delete_stamp(self):
        stamp = self._stamp()
        if stamp is None:
            return

        def go():
            try:
                stamplib.delete_stamp(stamp)
            except OSError as err:
                self._flash(f"Couldn't delete it: {err}", RED)
                return
            self.stamp_pick = None
            self.load_stamps()
            self._flash(f"Deleted the stamp {stamp.name}.", GREY)
        self.ask(f"Delete the stamp {stamp.name}? This can't be undone.", [("Delete", go), ("Cancel", None)])

    def _export_stamp(self):
        stamp = self._stamp()
        if stamp is None:
            return
        try:
            path = stamplib.export_stamp(stamp)
        except OSError as err:
            self._flash(f"Couldn't export it: {err}", RED)
            return
        desktop.open_folder(path.parent)
        self._flash(f"Exported to {path.name} (in UserData/exports). Send that file to share the stamp.", OK)


# --- Small helpers ---

def _clamp(n, now, other):
    """A side of the room: 1 to 512 tiles (or what it is already, if it's bigger), and no
    more tiles in all than a map can have."""
    from tiled import MAX_MAP_TILES
    return max(1, min(max(maplib.MAX_SIDE, now), MAX_MAP_TILES // max(1, other), n))


def _round(value):
    return int(value) if float(value).is_integer() else round(value, 2)


def _line(a, b):
    """The cells from a to b (Bresenham), both ends included."""
    (x0, y0), (x1, y1) = a, b
    out = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        out.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return out
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def _thing_box(thing, px, py):
    """(x, y, w, h) of a placed thing after moving it by (px, py): a rectangle, or its feet."""
    x, y = thing["x"] + px, thing["y"] + py
    if "w" in thing:
        return x, y, thing["w"], thing["h"]
    return x, y, 0, 0


def _outside(box, width, height):
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    return cx < 0 or cy < 0 or cx > width or cy > height


def _thing_in(thing, width, height):
    if "w" in thing:
        thing["x"] = min(max(thing["x"], 0), max(0, width - thing["w"]))
        thing["y"] = min(max(thing["y"], 0), max(0, height - thing["h"]))
    else:
        thing["x"] = min(max(thing["x"], 0), width)
        thing["y"] = min(max(thing["y"], 0), height)


def lib_label(thing):
    import placelib
    return placelib.thing_label(thing)


# --- (18b) Helpers for drawing tiles ---

def _tobytes(surface):
    return (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(surface, "RGBA")


def _tile_draft_path(place, key):
    return TILE_DRAFTS / f"{place.key.replace(':', '-')}__{key.replace('/', '-').replace(':', '-')}.json"


def _find_tile_draft(place, key, image):
    """(draft, when) of tiles drawn but not saved, newer than the tileset's picture, or None."""
    raw = wf.read_json(_tile_draft_path(place, key), 64 * 1024 * 1024)
    if not isinstance(raw, dict) or not isinstance(raw.get("draft"), dict):
        return None
    when = raw.get("saved")
    try:
        if not isinstance(when, (int, float)) or image.stat().st_mtime >= when:
            return None
    except OSError:
        return None
    return raw["draft"], when


def _drop_tile_draft(place, key):
    try:
        _tile_draft_path(place, key).unlink(missing_ok=True)
    except OSError:
        pass
