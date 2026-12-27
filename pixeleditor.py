"""(18b) The sprite maker: one pixel editor, opened where a picture is needed. The look
importer opens it with Draw (a look's frames, every facing of what's picked) and the map
maker with Draw on a tile (the tileset's tiles); it covers the screen and hands back to
them when you press Done or Cancel.

    editor = PixelEditor(font, small)
    editor.open("Walking", [Track("down", "Down", [Frame(canvas, ref=(0, 0))]), ...],
                on_done=apply, ask=ask, current="down", fps=6, palette=["#000000"], kind="look")
    each frame: editor.update(dt, keys); editor.draw(surface); events: editor.handle_event(evt)
    on_done(editor): the host takes editor.tracks (each frame: canvas, ref, changed) and
    editor.palette; it returns None (the editor closes) or why it can't (it stays open).

On the left the tools (Pencil B, Eraser E, Fill G, Line L, Rectangle R, Pick colour I,
Select S), Mirror (M), the previous frame shown faintly (O), the grid, flipping (H, V)
and a picture to trace. In the middle the picture: the wheel zooms, the middle button or
Space+drag moves it, right-click picks a colour. On the right the colour (a palette saved
with the look or tileset, and hue, saturation and brightness), the pen (any size from 1 to
32, square or round, and up to 8 saved pens, kept with your settings), the frames (New,
Copy, Delete, a button for each facing) and the animation playing (for tiles: the tile
repeated, to see its edges). Ctrl+Z and Ctrl+Y undo and redo; Ctrl+C, Ctrl+X and Ctrl+V
copy, cut and paste (a selection, or the whole frame), and pasting works between frames.
"""
from dataclasses import dataclass, field
from typing import Any

import pygame

import pixellib as pixels
from editorkit import DARK, OK, RED, EditorParts, Hot, held_ctrl, held_shift
from paths import FONTS_DIR
from ui import GREY, WHITE, YELLOW, clip_key, fit_text

TOP = pygame.Rect(0, 0, 1280, 50)
TOOLBAR = pygame.Rect(0, 51, 172, 669)
VIEW = pygame.Rect(178, 56, 714, 630)
STATUS_Y = 692
PANEL = pygame.Rect(900, 56, 374, 660)
TOOLS = (("pencil", "Pencil", "B", "Draw with the pen (B). Right-click anywhere picks the colour under the mouse."),
         ("eraser", "Eraser", "E", "Rub out to see-through with the pen (E)."),
         ("fill", "Fill", "G", "Fill the patch of the same colour under the mouse (G)."),
         ("line", "Line", "L", "Drag a straight line (L)."),
         ("rect", "Rectangle", "R", "Drag a rectangle (R). Hold Shift for a filled one."),
         ("picker", "Picker", "I", "Click a pixel to draw with its colour (I). Right-click does it with any tool."),
         ("select", "Select", "S", "Drag a box (S), then drag it to move it. Ctrl+C copies, Ctrl+X cuts, Ctrl+V "
                                   "pastes, Delete clears it, H and V flip it, Enter or a click outside puts it down."))
TOOL_KEYS = {"b": "pencil", "e": "eraser", "g": "fill", "l": "line", "r": "rect", "i": "picker", "s": "select"}
ZOOMS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32)
HISTORY = 200
MIRROR_NAMES = {None: "Mirror: off", "x": "Mirror: left-right", "y": "Mirror: up-down", "xy": "Mirror: both ways"}
CHECK = ((58, 58, 66), (78, 78, 88))
GRID = (0, 0, 0, 60)
SWATCH = 26
SWATCH_ROW = 12
PREVIEW = 140
THUMB = 50
SHOWN_THUMBS = 6
TRACE_ALPHA = 90
UNDER_ALPHA = 130            # (19g.2) the body beneath a vessel part
ONION_ALPHA = 80
CLIPBOARD: Any = [None, (0, 0)]   # what Ctrl+C copied (a Canvas) and where from: kept between frames and openings

# The saved pens live in your settings: main.py sets this to (get(), put(pens)).
pens_store: Any = None
_pens_here = []


def saved_pens():
    return pixels.clean_pens(pens_store[0]() if pens_store else _pens_here)


def put_pens(pens):
    pens = pixels.clean_pens(pens)
    if pens_store:
        pens_store[1](pens)
    else:
        _pens_here[:] = pens


@dataclass
class Frame:
    canvas: Any
    ref: object = None          # the host's: a cell on the sheet, a tile number; None: new
    original: bytes | None = None      # its pixels when the editor opened (None: new)

    @classmethod
    def of(cls, canvas, ref=None):
        return cls(canvas, ref, bytes(canvas.data))

    @property
    def changed(self):
        return self.original is None or bytes(self.canvas.data) != self.original


@dataclass
class Track:
    name: str                   # "down", "all", "tiles"...
    label: str                  # its button ("Down")
    frames: list
    removed: list = field(default_factory=list)   # refs of frames taken out


class PixelEditor(EditorParts):
    flash_area = VIEW
    title: str
    tracks: list
    kind: str
    w: int
    h: int
    on_done: Any
    ask: Any
    on_cancel: Any
    pick_png: Any
    fps: float
    palette: list
    palette_changed: bool
    can_add: bool
    can_delete: bool
    max_frames: int
    note: Any
    track: Any
    index: int
    tool: str
    mirror: Any
    onion: bool
    under: Any
    under_on: bool
    worn: Any
    grid: bool
    trace: Any
    trace_on: bool
    undo_steps: list
    redo_steps: list
    stroke: Any
    drag: Any
    selection: Any
    floating: Any
    typing: Any = None
    space: bool
    thumb_scroll: int
    time: float
    version: int
    _cache: dict
    zoom: int
    origin: Any

    def __init__(self, font, small):
        self.font, self.small = font, small
        self.tiny = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
        self.visible = False
        self.hot = []
        self.colour: Any = (0, 0, 0, 255)
        self.pen_size, self.pen_shape = 1, "square"

    # --- Opening and closing ---

    def open(self, title, tracks, on_done, ask, current=None, index=0, fps=6, palette=None, kind="look",
             can_add=True, can_delete=True, max_frames=64, note=None, pick_png=None, on_cancel=None,
             size=None, under=None, worn=None):
        """tracks: [Track] (every frame the same size). kind: "look", "tile" (the preview
        repeats the tile; no previous frame), "face" (18c: one picture, no frames strip) or (19g.2)
        "part" (of a vessel). under(track name, index): a picture to draw over, faintly beneath, or None.
        worn(track name, index, canvas): what the preview shows, the drawing put on somebody.
        Returns None, or why it can't open."""
        tracks = [t for t in tracks if isinstance(t, Track)]
        if not tracks:
            return "Nothing to draw."
        first: Any = next((f.canvas for t in tracks for f in t.frames), None)
        w, h = size or ((first.w, first.h) if first is not None else (0, 0))
        if not (1 <= w <= pixels.MAX_SIDE and 1 <= h <= pixels.MAX_SIDE):
            return f"Frames of {w}x{h} are too big to draw on here (up to {pixels.MAX_SIDE}x{pixels.MAX_SIDE})."
        self.title, self.tracks, self.kind = title, tracks, kind
        self.w, self.h = w, h
        self.on_done, self.ask, self.on_cancel, self.pick_png = on_done, ask, on_cancel, pick_png
        self.fps = max(0.5, min(30.0, float(fps or 6)))
        self.palette = pixels.clean_palette(palette)
        self.palette_changed = False
        self.can_add, self.can_delete, self.max_frames = can_add, can_delete, max_frames
        self.note = note
        self.track = next((t for t in tracks if t.name == current), tracks[0])
        if not self.track.frames and can_add:
            self.track.frames.append(Frame(pixels.Canvas(w, h)))
        self.index = max(0, min(index, len(self.track.frames) - 1))
        self.tool = "pencil"
        self.mirror = None
        self.onion = kind == "look"
        self.under, self.under_on, self.worn = under, True, worn
        self.grid = True
        self.trace, self.trace_on = None, True
        self.undo_steps, self.redo_steps = [], []
        self.stroke = None
        self.drag = None           # ("pan", start, origin) or ("bar", name) or ("pen", )
        self.selection = None      # (x, y, w, h) on the picture
        self.floating = None       # {"canvas", "x", "y", "before"}
        self.typing = None
        self.space = False
        self.thumb_scroll = 0
        self._scroll_thumbs()
        self.time = 0.0
        self.version = 0
        self._cache = {}
        self.flash_text = None
        self.help_item, self.help_time = None, 0.0
        self._fit()
        self.visible = True
        return None

    def close(self):
        self.visible = False
        self._stop_typing(commit=False)
        self.stroke = self.drag = self.floating = None
        self._cache = {}

    @property
    def frame(self) -> Any:
        frames = self.track.frames
        return frames[self.index] if frames and 0 <= self.index < len(frames) else None

    @property
    def canvas(self) -> Any:
        frame = self.frame
        return frame.canvas if frame is not None else None

    @property
    def dirty(self):
        return (any(f.changed for t in self.tracks for f in t.frames) or any(t.removed for t in self.tracks)
                or self.palette_changed)

    def done(self):
        self._put_down()
        self._stop_typing()
        error = self.on_done(self) if self.on_done else None
        if error:
            self._flash(error, RED)
            return
        self.close()

    def cancel(self):
        self._stop_typing()
        if self.floating is not None:
            self._put_down()

        def leave():
            self.close()
            if self.on_cancel:
                self.on_cancel()
        if not self.dirty:
            leave()
            return
        self.ask("Leave without keeping your drawing?", [("Leave", leave), ("Keep drawing", None)])

    # --- Drafts (the host keeps them) ---

    def draft(self):
        return {"w": self.w, "h": self.h, "track": self.track.name, "index": self.index, "palette": self.palette,
                "tracks": [{"name": t.name, "label": t.label, "removed": list(t.removed),
                            "frames": [{"ref": f.ref, "new": f.original is None, "pixels": pixels.pack(f.canvas)}
                                       for f in t.frames]} for t in self.tracks]}

    @staticmethod
    def tracks_from_draft(raw, refs_ok):
        """[Track] from draft() (refs_ok(ref): still one of the host's), or None if it can't be used."""
        try:
            w, h = int(raw["w"]), int(raw["h"])
            if not (1 <= w <= pixels.MAX_SIDE and 1 <= h <= pixels.MAX_SIDE):
                return None
            out = []
            for t in raw["tracks"]:
                frames: list = []
                for f in t["frames"]:
                    ref = tuple(f["ref"]) if isinstance(f["ref"], list) else f["ref"]
                    if ref is not None and not refs_ok(ref):
                        return None
                    canvas = pixels.unpack(w, h, f["pixels"])
                    frames.append(Frame(canvas, ref, None if f.get("new") or ref is None else b""))
                removed = [tuple(r) if isinstance(r, list) else r for r in t.get("removed", [])]
                out.append(Track(str(t["name"]), str(t["label"]), frames, removed))
            return out
        except (KeyError, TypeError, ValueError):
            return None

    # --- The view ---

    def _fit(self):
        fits = [z for z in ZOOMS if self.w * z <= VIEW.width - 40 and self.h * z <= VIEW.height - 40]
        self.zoom = fits[-1] if fits else 1
        self._centre()

    def _centre(self):
        self.origin = (VIEW.centerx - self.w * self.zoom // 2, VIEW.centery - self.h * self.zoom // 2)

    def zoom_by(self, step, at=None):
        i = ZOOMS.index(self.zoom) if self.zoom in ZOOMS else 0
        new = ZOOMS[max(0, min(len(ZOOMS) - 1, i + step))]
        if new == self.zoom:
            return
        at = at or VIEW.center
        px, py = (at[0] - self.origin[0]) / self.zoom, (at[1] - self.origin[1]) / self.zoom
        self.zoom = new
        self.origin = (round(at[0] - px * new), round(at[1] - py * new))
        self._clamp_view()

    def _clamp_view(self):
        x, y = self.origin
        w, h = self.w * self.zoom, self.h * self.zoom
        x = min(max(x, VIEW.left + 40 - w), VIEW.right - 40)
        y = min(max(y, VIEW.top + 40 - h), VIEW.bottom - 40)
        self.origin = (x, y)

    def pixel_at(self, pos, clamp=False) -> Any:
        """The picture's pixel under a screen point, or None outside it."""
        x = int((pos[0] - self.origin[0]) // self.zoom)
        y = int((pos[1] - self.origin[1]) // self.zoom)
        if clamp:
            return max(0, min(self.w - 1, x)), max(0, min(self.h - 1, y))
        return (x, y) if 0 <= x < self.w and 0 <= y < self.h else None

    def screen_of(self, x, y):
        """The middle of a pixel on screen (for tests)."""
        return int(self.origin[0] + (x + 0.5) * self.zoom), int(self.origin[1] + (y + 0.5) * self.zoom)

    # --- Changing pixels, with undo ---

    def _changed(self):
        self.version += 1

    def _record(self, frame, before):
        after = bytes(frame.canvas.data)
        if after != before:
            self.undo_steps.append(("pixels", frame, before, after))
            del self.undo_steps[:-HISTORY]
            self.redo_steps.clear()
            self._changed()

    def undo(self):
        if self.floating is not None:
            self._drop_floating()
            return
        if not self.undo_steps:
            return
        step = self.undo_steps.pop()
        self._apply(step, back=True)
        self.redo_steps.append(step)

    def redo(self):
        if self.floating is not None:
            self._put_down()
        if not self.redo_steps:
            return
        step = self.redo_steps.pop()
        self._apply(step, back=False)
        self.undo_steps.append(step)

    def _apply(self, step, back):
        kind = step[0]
        if kind == "pixels":
            _kind, frame, before, after = step
            frame.canvas.data[:] = before if back else after
            self._show_frame(frame)
        elif kind in ("add", "delete"):
            _kind, track, index, frame = step
            adding = (kind == "add") != back
            if adding:
                track.frames.insert(index, frame)
                if kind == "delete" and frame.ref is not None and frame.ref in track.removed:
                    track.removed.remove(frame.ref)
            else:
                track.frames.remove(frame)
                if kind == "delete" and frame.ref is not None:
                    track.removed.append(frame.ref)
            self.track = track
            self.index = max(0, min(index if adding else index - 1, len(track.frames) - 1))
        self.selection = None
        self._changed()

    def _show_frame(self, frame):
        for track in self.tracks:
            if frame in track.frames:
                self.track, self.index = track, track.frames.index(frame)
                return

    # --- The tools on the picture ---

    def _ink(self):
        return pixels.CLEAR if self.tool == "eraser" else self.colour

    def press(self, pos, button: Any):
        """A mouse button down on the picture area."""
        if button == 2 or (button == 1 and self.space):
            self.drag = ("pan", pos, self.origin)
            return
        canvas = self.canvas
        if canvas is None:
            return
        if button == 3:
            spot = self.pixel_at(pos)
            if spot is not None:
                self._take_colour(canvas.get(*spot))
            return
        if button != 1:
            return
        spot = self.pixel_at(pos, clamp=self.tool in ("line", "rect", "select"))
        if self.tool == "select":
            self._select_press(pos)
            return
        if self.floating is not None:
            self._put_down()
        if spot is None:
            return
        if self.tool == "picker":
            self._take_colour(canvas.get(*spot))
            return
        before = bytes(canvas.data)
        if self.tool == "fill":
            pixels.flood(canvas, spot[0], spot[1], self.colour, self.mirror)
            self._record(self.frame, before)
            return
        self.stroke = {"start": spot, "last": spot, "before": before, "frame": self.frame}
        if self.tool in ("pencil", "eraser"):
            pixels.stamp(canvas, spot[0], spot[1], self._ink(), self.pen_size, self.pen_shape, self.mirror)
            self._changed()

    def motion(self, pos):
        if self.drag is not None:
            if self.drag[0] == "pan":
                _kind, start, origin = self.drag
                self.origin = (origin[0] + pos[0] - start[0], origin[1] + pos[1] - start[1])
                self._clamp_view()
            elif self.drag[0] == "bar":
                self._bar_set(self.drag[1], pos)
            elif self.drag[0] == "pen":
                self._pen_bar_set(pos)
            elif self.drag[0] == "select":
                self._select_motion(pos)
            return
        stroke = self.stroke
        if stroke is None:
            return
        spot = self.pixel_at(pos, clamp=True)
        if self.tool in ("pencil", "eraser"):
            if spot != stroke["last"]:
                pixels.draw_line(stroke["frame"].canvas, stroke["last"], spot, self._ink(), self.pen_size,
                                 self.pen_shape, self.mirror)
                stroke["last"] = spot
                self._changed()
        else:
            stroke["last"] = spot
            self._changed()

    def release(self, pos):
        if self.drag is not None:
            if self.drag[0] == "select":
                self._select_release(pos)
            self.drag = None
            return
        stroke, self.stroke = self.stroke, None
        if stroke is None:
            return
        canvas = stroke["frame"].canvas
        if self.tool == "line":
            pixels.draw_line(canvas, stroke["start"], stroke["last"], self.colour, self.pen_size, self.pen_shape,
                             self.mirror)
        elif self.tool == "rect":
            pixels.draw_rect(canvas, stroke["start"], stroke["last"], self.colour, self.pen_size, self.pen_shape,
                             filled=held_shift(), mirror=self.mirror)
        self._record(stroke["frame"], stroke["before"])

    def _shown_canvas(self):
        """What's on screen: the frame, with a line or rectangle being dragged, or what's
        being moved."""
        canvas: Any = self.canvas
        stroke = self.stroke
        if stroke is not None and self.tool in ("line", "rect"):
            canvas = canvas.copy()
            if self.tool == "line":
                pixels.draw_line(canvas, stroke["start"], stroke["last"], self.colour, self.pen_size, self.pen_shape,
                                 self.mirror)
            else:
                pixels.draw_rect(canvas, stroke["start"], stroke["last"], self.colour, self.pen_size, self.pen_shape,
                                 filled=held_shift(), mirror=self.mirror)
        if self.floating is not None:
            canvas = canvas.copy()
            canvas.paste(self.floating["canvas"], self.floating["x"], self.floating["y"], over=True)
        return canvas

    # --- Select, move, copy and paste ---

    def _select_press(self, pos):
        spot = self.pixel_at(pos, clamp=True)
        box = self.floating_box()
        if box is not None and pygame.Rect(box).collidepoint(spot):
            if self.floating is None:
                self._lift()
            self.drag = ("select", "move", spot, (self.floating["x"], self.floating["y"]))
            return
        self._put_down()
        self.selection = None
        self.drag = ("select", "box", spot, spot)

    def _select_motion(self, pos):
        _kind, mode, start, other = self.drag
        spot = self.pixel_at(pos, clamp=True)
        if mode == "move":
            self.floating["x"] = other[0] + spot[0] - start[0]
            self.floating["y"] = other[1] + spot[1] - start[1]
        else:
            x1: Any
            x0: Any
            x0, x1 = sorted((start[0], spot[0]))
            y1: Any
            y0: Any
            y0, y1 = sorted((start[1], spot[1]))
            self.selection = (x0, y0, x1 - x0 + 1, y1 - y0 + 1)
            self.drag = ("select", "box", start, spot)
        self._changed()

    def _select_release(self, pos):
        _kind, mode, start, _other = self.drag
        if mode == "box" and self.pixel_at(pos, clamp=True) == start:
            self.selection = None   # (a click: nothing picked)
        self._changed()

    def floating_box(self) -> Any:
        if self.floating is not None:
            f = self.floating
            return f["x"], f["y"], f["canvas"].w, f["canvas"].h
        return self.selection

    def _lift(self):
        """The selection comes up off the picture, to move."""
        canvas = self.canvas
        if canvas is None or self.selection is None:
            return
        x, y, w, h = self.selection
        self.floating = {"canvas": canvas.region(x, y, w, h), "x": x, "y": y, "before": bytes(canvas.data),
                         "frame": self.frame}
        canvas.clear_rect(x, y, w, h)
        self._changed()

    def _put_down(self):
        f, self.floating = self.floating, None
        if f is None:
            return
        f["frame"].canvas.paste(f["canvas"], f["x"], f["y"], over=True)
        self.selection = (f["x"], f["y"], f["canvas"].w, f["canvas"].h)
        self._record(f["frame"], f["before"])

    def _drop_floating(self):
        """Undo a move that isn't down yet: it goes back where it was."""
        f, self.floating = self.floating, None
        f["frame"].canvas.data[:] = f["before"]
        self.selection = None
        self._changed()

    def copy(self, cut=False):
        canvas = self.canvas
        if canvas is None:
            return
        if self.floating is not None:
            CLIPBOARD[:] = [self.floating["canvas"].copy(), (self.floating["x"], self.floating["y"])]
            if cut:
                f, self.floating = self.floating, None
                self.selection = None
                self._record(f["frame"], f["before"])
            return
        box = self.selection or (0, 0, canvas.w, canvas.h)
        CLIPBOARD[:] = [canvas.region(*box), box[:2]]
        if cut:
            before = bytes(canvas.data)
            canvas.clear_rect(*box)
            self._record(self.frame, before)
        self._flash("Cut." if cut else "Copied: Ctrl+V pastes it, here or on another frame.", OK)

    def paste(self):
        canvas = self.canvas
        if canvas is None or CLIPBOARD[0] is None:
            return
        self._put_down()
        self.tool = "select"
        part = CLIPBOARD[0].copy()
        x, y = (self.selection[0], self.selection[1]) if self.selection else CLIPBOARD[1]   # (where it was)
        self.floating = {"canvas": part, "x": x, "y": y, "before": bytes(canvas.data), "frame": self.frame}
        self._changed()

    def delete_selection(self):
        canvas = self.canvas
        if self.floating is not None:
            f, self.floating = self.floating, None
            self.selection = None
            self._record(f["frame"], f["before"])
            return
        if canvas is None or self.selection is None:
            return
        before = bytes(canvas.data)
        canvas.clear_rect(*self.selection)
        self._record(self.frame, before)

    def flip(self, horizontal):
        """The selection (or the whole frame) flipped."""
        canvas = self.canvas
        if canvas is None:
            return
        if self.selection is not None and self.floating is None:
            self._lift()
        if self.floating is not None:
            self.floating["canvas"] = self.floating["canvas"].flipped(horizontal)
            self._changed()
            return
        before = bytes(canvas.data)
        canvas.data[:] = canvas.flipped(horizontal).data
        self._record(self.frame, before)

    # --- Colours and pens ---

    def _take_colour(self, colour):
        self.colour = tuple(colour) if colour[3] else pixels.CLEAR
        if self.tool == "picker":
            self.tool = "pencil"

    def set_colour(self, colour):
        self.colour = tuple(colour)
        if self.tool in ("eraser", "picker", "select"):
            self.tool = "pencil"

    def add_to_palette(self):
        if self.colour[3] == 0:
            self._flash("See-through is always there (the checked box).", GREY)
            return
        text = pixels.to_hex(self.colour)
        if text in self.palette:
            return
        if len(self.palette) >= pixels.MAX_PALETTE:
            self._flash(f"The palette is full ({pixels.MAX_PALETTE} colours): right-click one to take it out.", RED)
            return
        self.palette.append(text)
        self.palette_changed = True

    def remove_from_palette(self, text):
        if text in self.palette:
            self.palette.remove(text)
            self.palette_changed = True

    def set_pen(self, size=None, shape=None):
        if size is not None:
            self.pen_size = max(1, min(pixels.MAX_PEN, int(size)))
        if shape in pixels.SHAPES:
            self.pen_shape = shape

    def save_pen(self):
        pens = saved_pens()
        pen = [self.pen_size, self.pen_shape]
        if pen in pens:
            self._flash("That pen is saved already.", GREY)
            return
        if len(pens) >= pixels.MAX_PENS:
            self._flash(f"You have {pixels.MAX_PENS} saved pens: right-click one to take it out first.", RED)
            return
        put_pens(pens + [pen])
        self._flash(f"Saved the {self.pen_shape} pen of {self.pen_size}: it's there in every look and tile.", OK)

    @staticmethod
    def remove_pen(pen):
        put_pens([p for p in saved_pens() if p != pen])

    # --- Frames ---

    def pick_frame(self, index, track=None):
        self._put_down()
        if track is not None:
            self.track = track
        self.index = max(0, min(index, len(self.track.frames) - 1))
        self._scroll_thumbs()
        self.selection = None
        self._changed()

    def pick_track(self, name):
        track: Any = next((t for t in self.tracks if t.name == name), None)
        if track is None:
            return
        self._put_down()
        if not track.frames and self.can_add:
            frame = Frame(pixels.Canvas(self.w, self.h))
            track.frames.append(frame)
            self.undo_steps.append(("add", track, 0, frame))
            self.redo_steps.clear()
        self.track = track
        self.index = min(self.index, max(0, len(track.frames) - 1))
        self.thumb_scroll = 0
        self.selection = None
        self._changed()

    def new_frame(self, copy=False):
        if not self.can_add:
            return
        if len(self.track.frames) >= self.max_frames:
            self._flash(f"That's the most frames this can have ({self.max_frames}).", RED)
            return
        self._put_down()
        canvas = self.canvas.copy() if copy and self.canvas is not None else pixels.Canvas(self.w, self.h)
        frame = Frame(canvas)
        index = self.index + 1 if self.track.frames else 0
        self.track.frames.insert(index, frame)
        self.undo_steps.append(("add", self.track, index, frame))
        self.redo_steps.clear()
        self.index = index
        self._scroll_thumbs()
        self.selection = None
        self._changed()

    def delete_frame(self):
        if not self.can_delete or len(self.track.frames) <= 1:
            self._flash("A frame is needed: draw over this one, or Cancel.", GREY)
            return
        self._put_down()
        frame = self.track.frames.pop(self.index)
        if frame.ref is not None:
            self.track.removed.append(frame.ref)
        self.undo_steps.append(("delete", self.track, self.index, frame))
        self.redo_steps.clear()
        self.index = max(0, self.index - 1)
        self.selection = None
        self._changed()

    def _scroll_thumbs(self):
        if self.index < self.thumb_scroll:
            self.thumb_scroll = self.index
        elif self.index >= self.thumb_scroll + SHOWN_THUMBS:
            self.thumb_scroll = self.index - SHOWN_THUMBS + 1

    # --- A picture to trace ---

    def set_trace(self, path):
        try:
            picture = pygame.image.load(str(path))
        except (OSError, pygame.error) as err:
            self._flash(f"Couldn't open that picture ({err}).", RED)
            return
        pw, ph = picture.get_size()
        if pw < 1 or ph < 1 or pw > 4096 or ph > 4096:
            self._flash("That picture is too big to trace (up to 4096 a side).", RED)
            return
        scale = min(self.w / pw, self.h / ph)
        size = (max(1, round(pw * scale)), max(1, round(ph * scale)))
        self.trace = (pygame.transform.scale(picture, size), str(path))
        self.trace_on = True
        self._flash("The picture is underneath, faintly: draw over it. (It isn't part of the drawing.)", OK)

    def pick_trace(self):
        if self.pick_png is None:
            self._flash("Drag a .png onto the window to trace over it.", GREY)
            return
        path = self.pick_png()
        if path is not None:
            self.set_trace(path)

    def drop(self, path):
        if str(path).lower().endswith(".png"):
            self.set_trace(path)
        else:
            self._flash("A .png dropped here goes underneath, to trace over.", GREY)

    # --- Each frame ---

    def update(self, dt, _keys):
        if self.visible:
            self.time += dt
            self._hover(dt)

    # --- Keys and the mouse ---

    def handle_event(self, evt):
        if not self.visible:
            return
        if self.typing is not None and evt.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self._type_event(evt)
            return
        if evt.type == pygame.KEYDOWN:
            self._key(evt)
        elif evt.type == pygame.KEYUP and evt.key == pygame.K_SPACE:
            self.space = False
        elif evt.type == pygame.MOUSEBUTTONDOWN:
            if self.typing is not None:
                self._stop_typing()
            item = self._hot_at(evt.pos)
            if evt.button == 1 and item is not None and item.click is not None:
                item.click()
            elif evt.button == 3 and item is not None and item.right is not None:
                item.right()
            elif VIEW.collidepoint(evt.pos):
                self.press(evt.pos, evt.button)
        elif evt.type == pygame.MOUSEMOTION:
            self.motion(evt.pos)
        elif evt.type == pygame.MOUSEBUTTONUP:
            self.release(evt.pos)
        elif evt.type == getattr(pygame, "MOUSEWHEEL", -1):
            up = int(round(getattr(evt, "precise_y", evt.y) or evt.y))
            if not up:
                return
            if held_ctrl():   # (agreed: Ctrl/Cmd + the wheel changes the pen)
                self.set_pen(self.pen_size + (1 if up > 0 else -1))
            elif VIEW.collidepoint(pygame.mouse.get_pos()):
                self.zoom_by(1 if up > 0 else -1, pygame.mouse.get_pos())

    def _key(self, evt):
        key = evt.key
        letter = chr(key) if 32 < key < 127 else ""
        if held_ctrl():
            if key == pygame.K_z:
                if held_shift():
                    self.redo()
                else:
                    self.undo()
            elif key == pygame.K_y:
                self.redo()
            elif key == pygame.K_c:
                self.copy()
            elif key == pygame.K_x:
                self.copy(cut=True)
            elif key == pygame.K_v:
                self.paste()
            elif key == pygame.K_s:
                self.done()
            return
        if key == pygame.K_ESCAPE:
            if self.floating is not None or self.selection is not None:
                self._put_down()
                self.selection = None
            else:
                self.cancel()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.floating is not None or self.selection is not None:
                self._put_down()
                self.selection = None
            else:
                self.done()
        elif key == pygame.K_SPACE:
            self.space = True
        elif key == pygame.K_DELETE or key == pygame.K_BACKSPACE:
            self.delete_selection()
        elif key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN) and self.floating_box():
            if self.floating is None:
                self._lift()
            dx = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1}.get(key, 0)
            dy = {pygame.K_UP: -1, pygame.K_DOWN: 1}.get(key, 0)
            self.floating["x"] += dx
            self.floating["y"] += dy
            self._changed()
        elif key == pygame.K_LEFT:
            self.pick_frame(self.index - 1)
        elif key == pygame.K_RIGHT:
            self.pick_frame(self.index + 1)
        elif letter in TOOL_KEYS:
            self._set_tool(TOOL_KEYS[letter])
        elif letter == "m":
            self.mirror = pixels.MIRRORS[(pixels.MIRRORS.index(self.mirror) + 1) % len(pixels.MIRRORS)]
        elif letter == "o" and self.kind == "look":
            self.onion = not self.onion
        elif letter == "o" and self.under is not None:
            self.under_on = not self.under_on
        elif letter == "h":
            self.flip(True)
        elif letter == "v":
            self.flip(False)
        elif letter == "[":
            self.set_pen(self.pen_size - 1)
        elif letter == "]":
            self.set_pen(self.pen_size + 1)
        elif key in (getattr(pygame, "K_EQUALS", -1), getattr(pygame, "K_PLUS", -1), getattr(pygame, "K_KP_PLUS", -1)):
            self.zoom_by(1)
        elif key in (getattr(pygame, "K_MINUS", -1), getattr(pygame, "K_KP_MINUS", -1)):
            self.zoom_by(-1)

    def _set_tool(self, tool):
        if tool != "select":
            self._put_down()
            self.selection = None
        self.tool = tool

    # --- Typing a colour or a pen size ---

    def _start_typing(self, what):
        self.typing = {"what": what, "text": ""}
        pygame.key.start_text_input()   # (20.5a fix 2: letters only come while it's on, and other boxes turn it off)

    def _stop_typing(self, commit=True):
        typing, self.typing = self.typing, None
        if typing is None:
            return
        pygame.key.stop_text_input()
        if not commit or not typing["text"]:
            return
        if typing["what"] == "hex":
            colour = pixels.from_hex(typing["text"])
            if colour is None:
                self._flash("A colour is written like #ff8800.", RED)
            else:
                self.set_colour(colour)
        elif typing["what"] == "pen" and typing["text"].isdigit():
            self.set_pen(int(typing["text"]))

    def _type_event(self, evt):
        typing = self.typing
        typing["text"] = clip_key(evt, typing["text"])   # (19e fix 2)
        if evt.type == pygame.TEXTINPUT:
            allowed = "0123456789abcdefABCDEF#" if typing["what"] == "hex" else "0123456789"
            typing["text"] = (typing["text"] + "".join(c for c in evt.text if c in allowed))[:7 if typing["what"] == "hex" else 2]
        elif evt.key == pygame.K_BACKSPACE:
            typing["text"] = typing["text"][:-1]
        elif evt.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
            self._stop_typing()
        elif evt.key == pygame.K_ESCAPE:
            self._stop_typing(commit=False)

    # --- The colour bars and the pen bar ---

    @staticmethod
    def _bars():
        x, y = PANEL.x + 8, PANEL.y + 44
        return {name: pygame.Rect(x + 22, y + i * 20, 256, 14) for i, name in enumerate("hsv")}

    def _bar_set(self, name, pos):
        rect = self._bars()[name]
        value = max(0.0, min(1.0, (pos[0] - rect.x) / (rect.width - 1)))
        h, s, v = pixels.to_hsv(self.colour) if self.colour[3] else (0.0, 0.0, 0.0)
        h, s, v = (getattr(self, "_hue", h), s, v)
        if name == "h":
            h = self._hue = value
        elif name == "s":
            s = value
        else:
            v = value
        self.set_colour(pixels.from_hsv(h, s, v))

    @staticmethod
    def _pen_bar():
        return pygame.Rect(PANEL.x + 8, PANEL.y + 258, 250, 14)

    def _pen_bar_set(self, pos):
        rect = self._pen_bar()
        value = (pos[0] - rect.x) / (rect.width - 1)
        self.set_pen(1 + round(max(0.0, min(1.0, value)) * (pixels.MAX_PEN - 1)))

    # --- Drawing the screen ---

    def draw(self, surface):
        if not self.visible:
            return
        self.hot = []
        surface.fill((0, 0, 0))
        self._draw_picture(surface)
        for rect in ((0, 0, 1280, VIEW.top), (0, VIEW.bottom, 1280, 720 - VIEW.bottom),
                     (0, VIEW.top, VIEW.left, VIEW.height), (VIEW.right, VIEW.top, 1280 - VIEW.right, VIEW.height)):
            surface.fill((0, 0, 0), rect)
        pygame.draw.rect(surface, DARK, VIEW, width=1)
        self._draw_top(surface)
        self._draw_tools(surface)
        self._draw_status(surface)
        self._draw_colour(surface)
        self._draw_pens(surface)
        self._draw_frames(surface)
        self._draw_preview(surface)
        pygame.draw.line(surface, DARK, (0, TOP.bottom), (1279, TOP.bottom))
        pygame.draw.line(surface, DARK, (PANEL.left - 4, TOP.bottom), (PANEL.left - 4, 719))
        self._draw_flash(surface)
        self._draw_help(surface)

    @staticmethod
    def _surface_of(canvas):
        return pygame.image.frombytes(bytes(canvas.data), (canvas.w, canvas.h), "RGBA")

    def _checker(self, w, h, size):
        key = ("checker", w, h, size)
        found = self._cache.get(key)
        if found is None:
            found = pygame.Surface((w, h))
            found.fill(CHECK[0])
            for y in range(0, h, size):
                for x in range(0, w, size):
                    if (x // size + y // size) % 2:
                        found.fill(CHECK[1], (x, y, size, size))
            self._cache = {k: v for k, v in self._cache.items() if k[0] != "checker"}
            self._cache[key] = found
        return found

    def _visible(self):
        """(x0, y0, x1, y1): the picture's pixels on screen."""
        ox, oy = self.origin
        x0 = max(0, (VIEW.left - ox) // self.zoom)
        y0 = max(0, (VIEW.top - oy) // self.zoom)
        x1 = min(self.w, -(-(VIEW.right - ox) // self.zoom))
        y1 = min(self.h, -(-(VIEW.bottom - oy) // self.zoom))
        return x0, y0, x1, y1

    def _blit_zoomed(self, surface, image, alpha=None):
        """Only the part on screen is made bigger (a 128 x 128 picture at 32x would be huge)."""
        x0, y0, x1, y1 = self._visible()
        x1, y1 = min(x1, image.get_width()), min(y1, image.get_height())
        if x1 <= x0 or y1 <= y0:
            return
        part = image.subsurface((x0, y0, x1 - x0, y1 - y0))
        part = pygame.transform.scale(part, ((x1 - x0) * self.zoom, (y1 - y0) * self.zoom))
        if alpha is not None:
            part.set_alpha(alpha)
        surface.blit(part, (self.origin[0] + x0 * self.zoom, self.origin[1] + y0 * self.zoom))

    def _draw_picture(self, surface):
        canvas = self.canvas
        if canvas is None:
            return
        zw, zh = self.w * self.zoom, self.h * self.zoom
        ox, oy = self.origin
        shown = pygame.Rect(ox, oy, zw, zh).clip(VIEW)
        if shown.width > 0 and shown.height > 0:
            check = self._checker(VIEW.width, VIEW.height, 8 if self.zoom < 8 else max(8, self.zoom))
            surface.blit(check, shown.topleft, (0, 0, shown.width, shown.height))
        if self.trace is not None and self.trace_on:
            self._blit_zoomed(surface, self.trace[0], TRACE_ALPHA)
        if self.under is not None and self.under_on:   # (19g.2)
            beneath = self.under(self.track.name, self.index)
            if beneath is not None:
                self._blit_zoomed(surface, beneath, UNDER_ALPHA)
        if self.onion and self.kind == "look" and self.index > 0:
            self._blit_zoomed(surface, self._surface_of(self.track.frames[self.index - 1].canvas), ONION_ALPHA)
        self._blit_zoomed(surface, self._surface_of(self._shown_canvas()))
        if self.grid and self.zoom >= 8:
            for x in range(1, self.w):
                px = ox + x * self.zoom
                if VIEW.left <= px <= VIEW.right:
                    pygame.draw.line(surface, (40, 40, 48), (px, max(oy, VIEW.top)), (px, min(oy + zh, VIEW.bottom)))
            for y in range(1, self.h):
                py = oy + y * self.zoom
                if VIEW.top <= py <= VIEW.bottom:
                    pygame.draw.line(surface, (40, 40, 48), (max(ox, VIEW.left), py), (min(ox + zw, VIEW.right), py))
        pygame.draw.rect(surface, GREY, (ox - 1, oy - 1, zw + 2, zh + 2), width=1)
        if self.mirror in ("x", "xy"):
            mx = ox + zw // 2
            pygame.draw.line(surface, (120, 200, 255), (mx, oy - 6), (mx, oy + zh + 6))
        if self.mirror in ("y", "xy"):
            my = oy + zh // 2
            pygame.draw.line(surface, (120, 200, 255), (ox - 6, my), (ox + zw + 6, my))
        box = self.floating_box()
        if box is not None:
            x, y, w, h = box
            pygame.draw.rect(surface, YELLOW, (ox + x * self.zoom - 1, oy + y * self.zoom - 1,
                                               w * self.zoom + 2, h * self.zoom + 2), width=1)
        spot = self.pixel_at(pygame.mouse.get_pos())
        if spot is not None and self.tool in ("pencil", "eraser", "line", "rect") and self.drag is None:
            cells = pixels.pen_offsets(self.pen_size, self.pen_shape)
            for dx, dy in cells:
                if len(cells) > 64 and abs(dx) < self.pen_size // 2 - 1 and abs(dy) < self.pen_size // 2 - 1:
                    continue
                x, y = spot[0] + dx, spot[1] + dy
                if 0 <= x < self.w and 0 <= y < self.h:
                    pygame.draw.rect(surface, WHITE, (ox + x * self.zoom, oy + y * self.zoom, self.zoom, self.zoom),
                                     width=1)

    def _draw_top(self, surface):
        self._text(surface, fit_text(self.font, self.title, 600), (12, 10), YELLOW, font=self.font)
        x = 1272
        for label, action, tip, enabled in (
                ("Done", self.done, "Keep the drawing (Ctrl+S or Enter). " + {
                    "look": "It's saved when you save the look.", "face": "The face is saved now.",
                    "part": "The part is saved now."}.get(
                    self.kind, "The tileset's picture is saved now."),
                 True),
                ("Cancel", self.cancel, "Leave without keeping the drawing (Escape).", True),
                ("Redo", self.redo, "Redo (Ctrl+Y).", bool(self.redo_steps)),
                ("Undo", self.undo, "Undo (Ctrl+Z).", bool(self.undo_steps) or self.floating is not None)):
            width = self._width(label) + 24
            x -= width + 6
            self._button(surface, (x, 9, width, 32), label, action, tip, enabled)

    def _draw_tools(self, surface):
        x, y = 4, TOP.bottom + 8
        for tool, label, key, tip in TOOLS:
            self._button(surface, (x, y, 164, 30), f"{label} ({key})", lambda t=tool: self._set_tool(t), tip,
                         active=self.tool == tool)
            y += 32
        y += 10
        self._button(surface, (x, y, 164, 30), MIRROR_NAMES[self.mirror],
                     lambda: setattr(self, "mirror", pixels.MIRRORS[(pixels.MIRRORS.index(self.mirror) + 1) % len(pixels.MIRRORS)]),
                     "Draw on both sides at once (M): left and right, top and bottom, or both.",
                     active=self.mirror is not None, font=self.tiny)
        y += 32
        if self.kind == "look":
            self._button(surface, (x, y, 164, 30), "Last frame: " + ("on" if self.onion else "off"),
                         lambda: setattr(self, "onion", not self.onion),
                         "Show the frame before this one faintly underneath (O), to line them up.",
                         active=self.onion, font=self.tiny)
            y += 32
        if self.under is not None:   # (19g.2)
            self._button(surface, (x, y, 164, 30), "Body: " + ("on" if self.under_on else "off"),
                         lambda: setattr(self, "under_on", not self.under_on),
                         "Show the body faintly beneath (O). It isn't part of the drawing.", active=self.under_on, font=self.tiny)
            y += 32
        self._button(surface, (x, y, 164, 30), "Grid: " + ("on" if self.grid else "off"),
                     lambda: setattr(self, "grid", not self.grid), "Lines between the pixels (when zoomed in).",
                     active=self.grid, font=self.tiny)
        y += 32
        self._button(surface, (x, y, 80, 30), "Flip H", lambda: self.flip(True),
                     "Flip left to right (H): the selection, or the whole frame.", font=self.tiny)
        self._button(surface, (x + 84, y, 80, 30), "Flip V", lambda: self.flip(False),
                     "Flip upside down (V): the selection, or the whole frame.", font=self.tiny)
        y += 42
        self._text(surface, "Trace a picture", (x + 4, y), GREY, font=self.tiny)
        y += 20
        self._button(surface, (x, y, 164, 30), "Choose...", self.pick_trace,
                     "Put a picture faintly underneath to draw over (or drop a .png on the window). It isn't "
                     "part of the drawing.", font=self.tiny)
        y += 32
        if self.trace is not None:
            self._button(surface, (x, y, 80, 30), "Hide" if self.trace_on else "Show",
                         lambda: setattr(self, "trace_on", not self.trace_on), "Show or hide the picture.",
                         font=self.tiny)
            self._button(surface, (x + 84, y, 80, 30), "Clear", lambda: setattr(self, "trace", None),
                         "Take the picture away.", font=self.tiny)

    def _draw_status(self, surface):
        spot = self.pixel_at(pygame.mouse.get_pos())
        parts = [f"{self.w} x {self.h}", f"Zoom {self.zoom}x"]
        if spot is not None:
            parts.insert(0, f"x {spot[0]}, y {spot[1]}")
        box = self.floating_box()
        if box is not None:
            parts.append(f"Selection {box[2]} x {box[3]}")
        text = "   ".join(parts) + ("   " + self.note if self.note else "")
        self._text(surface, fit_text(self.tiny, text, VIEW.width - 10), (VIEW.x + 4, STATUS_Y + 4), GREY,
                   font=self.tiny)

    def _swatch(self, surface, rect, colour, selected=False):
        rect = pygame.Rect(rect)
        if colour[3] == 0:
            surface.blit(self._checker(rect.width, rect.height, max(4, rect.width // 4)), rect.topleft)
        else:
            surface.fill(colour[:3], rect)
        pygame.draw.rect(surface, YELLOW if selected else DARK, rect, width=2 if selected else 1)

    def _draw_colour(self, surface):
        x, y = PANEL.x + 8, PANEL.y
        self._text(surface, "Colour", (x, y), WHITE)
        self._swatch(surface, (x + 88, y - 2, 38, 30), self.colour, True)
        typing: Any = self.typing if self.typing is not None and self.typing["what"] == "hex" else None
        text = (typing["text"] + "_") if typing else ("see-through" if self.colour[3] == 0 else pixels.to_hex(self.colour))
        rect = pygame.Rect(x + 132, y - 2, 96, 30)
        pygame.draw.rect(surface, YELLOW if typing else DARK, rect, width=1)
        self._text(surface, text, (rect.x + 6, rect.y + 6), YELLOW if typing else WHITE, font=self.tiny)
        self.hot.append(Hot(rect, lambda: self._start_typing("hex"), "Type a colour, like #ff8800 (Enter)."))
        self._button(surface, (x + 234, y - 2, 124, 30), "See-through", lambda: self.set_colour(pixels.CLEAR),
                     "Draw see-through (like the eraser).", active=self.colour[3] == 0, font=self.tiny)
        bars = self._bars()
        h, s, v = pixels.to_hsv(self.colour) if self.colour[3] else (getattr(self, "_hue", 0.0), 0.0, 0.0)
        if self.colour[3] and s > 0:
            self._hue = h
        h = getattr(self, "_hue", h)
        for name, value in (("h", h), ("s", s), ("v", v)):
            rect = bars[name]
            self._text(surface, name.upper(), (PANEL.x + 8, rect.y - 2), GREY, font=self.tiny)
            surface.blit(self._bar_image(name, h, s, v), rect.topleft)
            pygame.draw.rect(surface, DARK, rect, width=1)
            mx = rect.x + round(value * (rect.width - 1))
            pygame.draw.rect(surface, WHITE, (mx - 2, rect.y - 2, 5, rect.height + 4), width=1)
            self.hot.append(Hot(rect.inflate(0, 6), lambda n=name: self._press_bar(n),
                                {"h": "Hue: which colour.", "s": "Saturation: how strong (left: grey).",
                                 "v": "Brightness (left: black)."}[name]))
        y = PANEL.y + 108
        self._text(surface, "Palette", (x, y), WHITE)
        self._button(surface, (x + 290, y - 4, 70, 26), "+ Add", self.add_to_palette,
                     "Put the colour in the palette (it's saved with the look or tileset). Right-click a colour "
                     "to take it out.", font=self.tiny)
        y += 24
        for i, text in enumerate(self.palette):
            colour = pixels.from_hex(text)
            rect = pygame.Rect(x + (i % SWATCH_ROW) * (SWATCH + 3), y + (i // SWATCH_ROW) * (SWATCH + 3), SWATCH, SWATCH)
            self._swatch(surface, rect, colour, colour == self.colour)
            self.hot.append(Hot(rect, lambda c=colour: self.set_colour(c), f"{text} (right-click: take it out)",
                                right=lambda t=text: self.remove_from_palette(t)))

    def _press_bar(self, name):
        self.drag = ("bar", name)
        self._bar_set(name, pygame.mouse.get_pos())

    def _bar_image(self, name: Any, h, s, v):
        key = ("bar", name, round(h, 3) if name != "h" else 0, round(s, 3) if name == "v" else 0,
               round(v, 3) if name == "s" else 0)
        found = self._cache.get(key)
        if found is None:
            raw = bytearray()
            for i in range(256):
                t = i / 255
                colour = pixels.from_hsv(t, 1, 1) if name == "h" else pixels.from_hsv(h, t, v) if name == "s" else pixels.from_hsv(h, s, t)
                raw += bytes(colour)
            found = pygame.transform.scale(pygame.image.frombytes(bytes(raw), (256, 1), "RGBA"), (256, 16))
            self._cache = {k: v2 for k, v2 in self._cache.items() if not (k[0] == "bar" and k[1] == name)}
            self._cache[key] = found
        return found

    def _draw_pens(self, surface):
        x, y = PANEL.x + 8, PANEL.y + 232
        self._text(surface, "Pen", (x, y - 6), WHITE)
        bx = x + 50
        self._button(surface, (bx, y - 8, 26, 26), "-", lambda: self.set_pen(self.pen_size - 1),
                     "A smaller pen ([, or Ctrl+wheel).", self.pen_size > 1, font=self.tiny)
        typing: Any = self.typing if self.typing is not None and self.typing["what"] == "pen" else None
        rect = pygame.Rect(bx + 30, y - 8, 40, 26)
        pygame.draw.rect(surface, YELLOW if typing else DARK, rect, width=1)
        self._text(surface, (typing["text"] + "_") if typing else str(self.pen_size), (rect.centerx, rect.y + 4),
                   YELLOW if typing else WHITE, font=self.tiny, center=True)
        self.hot.append(Hot(rect, lambda: self._start_typing("pen"), f"Type a size from 1 to {pixels.MAX_PEN} (Enter)."))
        self._button(surface, (bx + 74, y - 8, 26, 26), "+", lambda: self.set_pen(self.pen_size + 1),
                     "A bigger pen (], or Ctrl+wheel).", self.pen_size < pixels.MAX_PEN, font=self.tiny)
        for i, shape in enumerate(pixels.SHAPES):
            self._button(surface, (bx + 110 + i * 80, y - 8, 76, 26), shape.title(), lambda s=shape: self.set_pen(shape=s),
                         "A square pen (sharp corners) or a round one.", active=self.pen_shape == shape,
                         font=self.tiny)
        bar = self._pen_bar()
        pygame.draw.rect(surface, DARK, bar, width=1)
        mx = bar.x + round((self.pen_size - 1) / (pixels.MAX_PEN - 1) * (bar.width - 1))
        surface.fill(GREY, (bar.x + 1, bar.y + 1, mx - bar.x, bar.height - 2))
        self.hot.append(Hot(bar.inflate(0, 8), self._press_pen_bar, "Drag for the pen's size."))
        self._button(surface, (bar.right + 8, bar.y - 6, 96, 26), "Save pen", self.save_pen,
                     "Keep this pen to pick again (in every look and tile). Right-click a saved pen to take it out.",
                     font=self.tiny)
        y = bar.bottom + 8
        for i, pen in enumerate(saved_pens()):
            rect = pygame.Rect(x + i * 44, y, 40, 40)
            chosen = pen == [self.pen_size, self.pen_shape]
            pygame.draw.rect(surface, YELLOW if chosen else DARK, rect, width=2 if chosen else 1)
            size, shape = pen
            dot = max(2, min(30, size * 2 if size < 8 else 16 + size // 3))
            if shape == "round" and size > 2:
                pygame.draw.circle(surface, WHITE, rect.center, dot // 2)
            else:
                surface.fill(WHITE, (rect.centerx - dot // 2, rect.centery - dot // 2, dot, dot))
            self._text(surface, str(size), (rect.right - 3, rect.bottom - 15), YELLOW, font=self.tiny, right=True)
            self.hot.append(Hot(rect, lambda p=pen: self.set_pen(*p), f"A {shape} pen of {size} (right-click: forget it)",
                                right=lambda p=pen: self.remove_pen(p)))

    def _press_pen_bar(self):
        self.drag = ("pen",)
        self._pen_bar_set(pygame.mouse.get_pos())

    def _draw_frames(self, surface):
        if self.kind == "face":   # (18c: one picture)
            return
        x, y = PANEL.x + 8, PANEL.y + 330
        frames = self.track.frames
        label = "Tiles" if self.kind == "tile" else "Frames"
        shown = f"{label}: {self.track.label}" if len(self.tracks) > 1 or self.kind != "tile" else label
        self._text(surface, fit_text(self.small, shown, PANEL.right - 90 - x), (x, y), WHITE)
        self._text(surface, f"{self.index + 1} of {len(frames)}", (PANEL.right - 10, y + 2), GREY, font=self.tiny,
                   right=True)
        y += 26
        if len(self.tracks) > 1:
            bx = x
            for track in self.tracks:
                width = self._width(track.label, self.tiny) + 16
                self._button(surface, (bx, y, width, 24), track.label, lambda n=track.name: self.pick_track(n),
                             f"Draw {track.label.lower()}.", active=track is self.track, font=self.tiny)
                bx += width + 4
            y += 28
        self.thumb_scroll = max(0, min(self.thumb_scroll, max(0, len(frames) - SHOWN_THUMBS)))
        if self.thumb_scroll > 0:
            self._button(surface, (x - 6, y + 12, 16, 26), "<", lambda: setattr(self, "thumb_scroll", self.thumb_scroll - 1),
                         "Earlier ones.", font=self.tiny)
        for slot, i in enumerate(range(self.thumb_scroll, min(len(frames), self.thumb_scroll + SHOWN_THUMBS))):
            rect = pygame.Rect(x + 12 + slot * (THUMB + 4), y, THUMB, THUMB)
            surface.blit(self._checker(THUMB, THUMB, 5), rect.topleft)
            canvas = frames[i].canvas
            scale = min(THUMB / canvas.w, THUMB / canvas.h)
            size = (max(1, int(canvas.w * scale)), max(1, int(canvas.h * scale)))
            image = pygame.transform.scale(self._surface_of(canvas), size)
            surface.blit(image, (rect.centerx - size[0] // 2, rect.centery - size[1] // 2))
            pygame.draw.rect(surface, YELLOW if i == self.index else DARK, rect, width=2 if i == self.index else 1)
            self.hot.append(Hot(rect, lambda n=i: self.pick_frame(n), f"{'Tile' if self.kind == 'tile' else 'Frame'} "
                                f"{frames[i].ref if self.kind == 'tile' and frames[i].ref is not None else i + 1}"
                                " (Left and Right arrows)"))
        if self.thumb_scroll + SHOWN_THUMBS < len(frames):
            self._button(surface, (x + 12 + SHOWN_THUMBS * (THUMB + 4), y + 12, 16, 26), ">",
                         lambda: setattr(self, "thumb_scroll", self.thumb_scroll + 1), "Later ones.", font=self.tiny)
        y += THUMB + 8
        noun = "tile" if self.kind == "tile" else "frame"
        bx = self._small(surface, x, y, "New", lambda: self.new_frame(), f"A new empty {noun} after this one.",
                         self.can_add)
        bx = self._small(surface, bx, y, "Copy", lambda: self.new_frame(copy=True),
                         f"A new {noun} after this one, the same as this one (to change a little).", self.can_add)
        self._small(surface, bx, y, "Delete", self.delete_frame,
                    f"Take this frame out of the animation (its pixels stay on the sheet).", self.can_delete)

    def _small(self, surface, x, y, text, action, tip, enabled=True):
        width = self._width(text, self.tiny) + 20
        self._button(surface, (x, y, width, 26), text, action, tip, enabled, font=self.tiny)
        return x + width + 6

    def _draw_preview(self, surface):
        rect = pygame.Rect(PANEL.x + 8, PANEL.bottom - PREVIEW - 4, PREVIEW, PREVIEW)
        surface.blit(self._checker(PREVIEW, PREVIEW, 8), rect.topleft)
        pygame.draw.rect(surface, DARK, rect, width=1)
        frames = self.track.frames
        if frames:
            if self.kind == "tile":
                canvas: Any = self._shown_canvas()
                tile = self._surface_of(canvas)
                scale = max(1, min(PREVIEW // (canvas.w * 3), PREVIEW // (canvas.h * 3)))
                tile = pygame.transform.scale(tile, (canvas.w * scale, canvas.h * scale))
                left = rect.centerx - canvas.w * scale * 3 // 2
                top = rect.centery - canvas.h * scale * 3 // 2
                for j in range(3):
                    for i in range(3):
                        surface.blit(tile, (left + i * canvas.w * scale, top + j * canvas.h * scale))
                words = "The tile repeated, to see its edges."
            elif self.kind == "face":
                canvas = self._shown_canvas()
                scale = min(PREVIEW / canvas.w, PREVIEW / canvas.h)
                scale = int(scale) if scale >= 1 else scale
                size = (max(1, int(canvas.w * scale)), max(1, int(canvas.h * scale)))
                image = pygame.transform.scale(self._surface_of(canvas), size)
                surface.blit(image, (rect.centerx - size[0] // 2, rect.centery - size[1] // 2))
                words = f"The face, {canvas.w} x {canvas.h}."
            else:
                i = int(self.time * self.fps) % len(frames)
                canvas = self._shown_canvas() if i == self.index else frames[i].canvas
                scale = max(1, min(PREVIEW // canvas.w, PREVIEW // canvas.h))
                picture = self.worn(self.track.name, i, canvas) if self.worn is not None else None   # (19g.2)
                image = pygame.transform.scale(picture or self._surface_of(canvas), (canvas.w * scale, canvas.h * scale))
                surface.blit(image, (rect.centerx - image.get_width() // 2, rect.centery - image.get_height() // 2))
                words = f"Playing at {self.fps:g} frames a second" + (f" ({self.track.label.lower()})"
                                                                      if len(self.tracks) > 1 else "") + "."
            if self.worn is not None and self.kind == "part":   # (19g.2)
                words = "On the body, in its colours" + (f" ({self.track.label.lower()})." if len(self.tracks) > 1 else ".")
        else:
            words = ""
        self._text(surface, "Preview", (rect.right + 12, rect.y), WHITE)
        y = rect.y + 26
        for line in _wrap(self.tiny, words, PANEL.right - rect.right - 20):
            self._text(surface, line, (rect.right + 12, y), GREY, font=self.tiny)
            y += 18


def _wrap(font, text, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if font.size(trial)[0] <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines
