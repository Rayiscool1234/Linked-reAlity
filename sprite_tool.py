"""Find the frames in a sprite sheet - for sheets you downloaded or packed by hand.

    python sprite_tool.py "C:/path/to/sheet.png"
    python sprite_tool.py sheet.png --gap 3 --min 6 --force

It finds every separate sprite on the sheet (parts closer together than --gap pixels,
like a floating eye, count as one sprite), numbers them row by row, and writes two files
next to the sheet:

    sheet.json          "frames": [[x, y, w, h], ...] and a starter "animations" section
    sheet.frames.png    the sheet, bigger, with a numbered box around every frame

Open sheet.frames.png, then edit "animations" in sheet.json to list the frame numbers
for idle, walk and anything else (sprites.py explains the format). A solid background
colour is found by itself (the top-left pixel) and written as "transparent_color".
Then copy the .png and .json into UserData/sprites (to wear it) or a world's sprites/
folder (for a character in that world). An existing .json is only replaced with --force.

    python sprite_tool.py --fingerprint "C:/path/to/look.json"     (or a .wav / .ogg voice)

prints the look's or voice's fingerprint, for a world's or server's approved list
(see assets.py). The look gallery's Copy fingerprint button gives the same value.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pygame

from paths import FONTS_DIR

ZOOM = 3
BOX = (255, 220, 0)
TEXT = (255, 255, 255)


def find_frames(image, gap=2, min_size=4):
    """(rects, background colour or None). Rects are (x, y, w, h), numbered row by row."""
    corner = image.get_at((0, 0))
    if corner[3] < 128:
        mask = pygame.mask.from_surface(image, 127)
        background = None
    else:
        background = tuple(corner[:3])
        mask = pygame.mask.from_threshold(image, background, (1, 1, 1, 255))
        mask.invert()
    found: Any = mask.get_bounding_rects()
    rects = [tuple(r) for r in found]
    rects = _merge(rects, gap)
    rects = [r for r in rects if r[2] >= min_size or r[3] >= min_size]
    return _rows(rects), background


def _merge(rects, gap):
    """Join rectangles that are within `gap` pixels of each other, until none are."""
    rects: list = list(rects)
    merged = True
    while merged:
        merged = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                if (a[0] - gap <= b[0] + b[2] and b[0] - gap <= a[0] + a[2]
                        and a[1] - gap <= b[1] + b[3] and b[1] - gap <= a[1] + a[3]):
                    x: int
                    y: int
                    x, y = min(a[0], b[0]), min(a[1], b[1])
                    right: int
                    bottom: int
                    right, bottom = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
                    rects[i] = (x, y, right - x, bottom - y)
                    del rects[j]
                    merged = True
                    break
            if merged:
                break
    return rects


def _rows(rects):
    """Sort into rows (sprites whose vertical middles fall inside a row), left to right."""
    rows = []
    for rect in sorted(rects, key=lambda r: r[1]):
        middle = rect[1] + rect[3] / 2
        for row in rows:
            if row["top"] <= middle <= row["bottom"]:
                row["rects"].append(rect)
                row["top"] = min(row["top"], rect[1])
                row["bottom"] = max(row["bottom"], rect[1] + rect[3])
                break
        else:
            rows.append({"top": rect[1], "bottom": rect[1] + rect[3], "rects": [rect]})
    ordered = []
    for row in sorted(rows, key=lambda r: r["top"]):
        ordered += sorted(row["rects"], key=lambda r: r[0])
    return ordered


def starter_json(sheet_name, rects, background):
    data = {"name": Path(sheet_name).stem.replace("_", " ").title(),
            "image": sheet_name}
    if background is not None:
        data["transparent_color"] = "#" + bytes(background).hex()
    data["frames"] = [list(r) for r in rects]
    walk = list(range(min(4, len(rects))))
    data["animations"] = {"idle": {"down": [0]}, "walk": {"down": walk, "fps": 6}}
    return data


def preview(image, rects, font_obj):
    w, h = image.get_size()
    out = pygame.Surface((w * ZOOM, h * ZOOM))
    out.fill((40, 40, 48))
    out.blit(pygame.transform.scale(image, (w * ZOOM, h * ZOOM)), (0, 0))
    for number, (x, y, rw, rh) in enumerate(rects):
        box = pygame.Rect(x * ZOOM - 1, y * ZOOM - 1, rw * ZOOM + 2, rh * ZOOM + 2)
        for edge in ((box.x, box.y, box.w, 1), (box.x, box.bottom - 1, box.w, 1),
                     (box.x, box.y, 1, box.h), (box.right - 1, box.y, 1, box.h)):
            out.fill(BOX, edge)
        label = font_obj.render(str(number), False, TEXT)
        shadow = font_obj.render(str(number), False, (0, 0, 0))
        out.blit(shadow, (box.x + 3, box.y + 2))
        out.blit(label, (box.x + 2, box.y + 1))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Number the frames of a sprite sheet.")
    parser.add_argument("sheet", help="the sprite sheet .png (or, with --fingerprint, "
                                      "a look's .json or a voice)")
    parser.add_argument("--gap", type=int, default=2,
                        help="parts closer than this many pixels are one sprite (default 2)")
    parser.add_argument("--min", type=int, default=4, dest="min_size",
                        help="ignore specks smaller than this (default 4 pixels)")
    parser.add_argument("--force", action="store_true", help="replace an existing .json")
    parser.add_argument("--fingerprint", action="store_true",
                        help="print a look's or voice's fingerprint instead")
    args = parser.parse_args(argv)

    path = Path(args.sheet)
    if args.fingerprint:
        return print_fingerprint(path)
    if path.suffix.lower() != ".png" or not path.is_file():
        print(f"Can't find a .png at {path}")
        return 1
    json_path = path.with_suffix(".json")
    if json_path.exists() and not args.force:
        print(f"{json_path.name} already exists. Add --force to replace it.")
        return 1
    pygame.init()
    try:
        image = pygame.image.load(str(path))
    except pygame.error as err:
        print(f"Couldn't open {path.name}: {err}")
        return 1
    rects, background = find_frames(image, max(0, args.gap), max(1, args.min_size))
    if not rects:
        print("No sprites found. Is the sheet empty, or is the background not plain?")
        return 1
    data = starter_json(path.name, rects, background)
    json_path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    font_obj = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), 16)
    preview_path = path.with_name(path.stem + ".frames.png")
    pygame.image.save(preview(image, rects, font_obj), str(preview_path))
    kind = (f"background colour #{''.join(f'{c:02x}' for c in background)}" if background
            else "transparent background")
    print(f"Found {len(rects)} frames ({kind}).")
    print(f"  {json_path.name}: frame rectangles and a starter idle/walk")
    print(f"  {preview_path.name}: which number is which frame")
    print("Next: edit \"animations\" in the .json with those numbers (see sprites.py).")
    return 0


def print_fingerprint(path):
    from assets import look_fingerprint, voice_fingerprint
    from sprites import SpriteError
    pygame.init()
    try:
        if path.suffix.lower() == ".json":
            print(look_fingerprint(path))
        elif path.suffix.lower() in (".wav", ".ogg"):
            print(voice_fingerprint(path))
        else:
            print("Give a look's .json or a voice's .wav / .ogg")
            return 1
    except (SpriteError, OSError) as err:
        print(f"Couldn't read it: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
