"""Rasterize Liberation glyphs with PIL (local build step only) into glyphs.json.

The entry program (main.py) runs in the make.fun sandbox (python:3.13-slim,
stdlib only, no PIL, no network), so it cannot load a TTF. Instead it ships
this pre-rasterized glyph atlas: for each font variant and character, a
grayscale bitmap rendered here at 100pt, zlib-compressed and base64-encoded.
main.py scales the bitmaps down with box averaging and blits them -- the
layout, text and drawing logic all live in main.py.
"""
import base64
import json
import zlib

from PIL import Image, ImageDraw, ImageFont

FONTS = {
    "serif_bold": "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "serif": "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "sans_bold": "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
}
SIZE = 100
CHARS = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    " .,;:!'\"-–—•/()$%&+ =?@#*[]<>_"
    "’‘“”…"  # curly quotes, ellipsis
)

out = {"size": SIZE, "variants": {}}
for name, path in FONTS.items():
    font = ImageFont.truetype(path, SIZE)
    glyphs = {}
    for ch in CHARS:
        # bounding box of the glyph as drawn at (0,0)
        bbox = font.getbbox(ch)  # (left, top, right, bottom)
        if bbox is None:
            continue
        left, top, right, bottom = bbox
        w, h = right - left, bottom - top
        if w <= 0 or h <= 0:
            glyphs[ch] = {"w": 0, "h": 0, "dx": 0, "dy": 0,
                          "adv": font.getlength(ch), "data": ""}
            continue
        img = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(img)
        d.text((-left, -top), ch, font=font, fill=255)
        raw = img.tobytes()
        comp = base64.b85encode(zlib.compress(raw, 9)).decode("ascii")
        glyphs[ch] = {"w": w, "h": h, "dx": left, "dy": top,
                      "adv": font.getlength(ch), "data": comp}
    out["variants"][name] = glyphs
    print(name, "chars:", len(glyphs))

import os
out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "glyphs.json")
with open(out_path, "w") as f:
    json.dump(out, f, separators=(",", ":"))
print("glyphs.json bytes:", os.path.getsize(out_path))
