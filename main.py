#!/usr/bin/env python3
"""The Sunday Brief -- one-page newspaper of Sunday 6 December 2026.

Writes a single 1024x1024 PNG to /output/entry.png (or to the path given
as argv[1]) for make.fun's "Today's News in One Image" bounty.

Pure standard library: no network, no third-party packages. The sandbox
image is python:3.13-slim, so text is drawn from a pre-rasterized glyph
atlas (glyphs.json, rendered from the Liberation fonts at build time with
PIL) that this program scales and blits, and every shape on the page --
rules, boxes, the satellite scene -- is drawn with the primitives below.

Stories (checked 6 December 2026, each sourced and dated on the page):
  lead    China satellite missile-intercept test -- Reuters
  TSMC    5th Arizona fab groundbreaking -- Reuters
  Nvidia  delayed 10-Q filing -- Bloomberg
  Bitcoin below $42,000 -- Reuters
  in brief: Trump 300% tariff warning -- Reuters;
            US payrolls -6,000 in November -- U.S. Bureau of Labor Statistics
  ticker: F-16 down near Strait of Hormuz -- AP; tunnel fire in China, 26
          killed -- Xinhua; Pakistan mine attack, 8 killed -- AP;
          Gambia votes -- AP
"""

import base64
import binascii
import json
import os
import struct
import sys
import zlib

W, H = 1024, 1024
INK = (17, 17, 17)
PAPER = (255, 255, 255)
GREY = (90, 90, 90)
LIGHT = (235, 235, 230)

_HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w=W, h=H):
        self.w, self.h = w, h
        self.px = bytearray(PAPER) * (w * h)

    def set(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(rgb)

    def fill_rect(self, x, y, w, h, rgb=INK):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            row = bytes(rgb) * (x1 - x0)
            self.px[base:base + len(row)] = row

    def rect(self, x, y, w, h, rgb=INK, t=1):
        self.fill_rect(x, y, w, t, rgb)
        self.fill_rect(x, y + h - t, w, t, rgb)
        self.fill_rect(x, y, t, h, rgb)
        self.fill_rect(x + w - t, y, t, h, rgb)

    def hline(self, x, y, w, rgb=INK, t=1):
        self.fill_rect(x, y, w, t, rgb)

    def vline(self, x, y, h, rgb=INK, t=1):
        self.fill_rect(x, y, t, h, rgb)

    def line(self, x0, y0, x1, y1, rgb=INK, t=1):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        r = t // 2
        for i in range(n + 1):
            x = round(x0 + (x1 - x0) * i / n)
            y = round(y0 + (y1 - y0) * i / n)
            self.fill_rect(x - r, y - r, t, t, rgb)

    def dashed_line(self, x0, y0, x1, y1, rgb=INK, t=2, dash=10, gap=7):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        on = True
        run = 0
        for i in range(n + 1):
            if run >= (dash if on else gap):
                on = not on
                run = 0
            if on:
                x = round(x0 + (x1 - x0) * i / n)
                y = round(y0 + (y1 - y0) * i / n)
                self.fill_rect(x - t // 2, y - t // 2, t, t, rgb)
            run += 1

    def disc(self, cx, cy, r, rgb=INK):
        for yy in range(cy - r, cy + r + 1):
            dx = int((r * r - (yy - cy) ** 2) ** 0.5) if abs(yy - cy) <= r else 0
            self.fill_rect(cx - dx, yy, 2 * dx + 1, 1, rgb)

    def circle(self, cx, cy, r, rgb=INK, t=2):
        import math
        for a in range(360):
            x = round(cx + r * math.cos(math.radians(a)))
            y = round(cy + r * math.sin(math.radians(a)))
            self.fill_rect(x - t // 2, y - t // 2, t, t, rgb)

    def arc(self, cx, cy, r, a0, a1, rgb=INK, t=2, clip=None):
        """Draw the part of a circle between angles a0..a1 (degrees),
        optionally clipped to (x0, y0, x1, y1)."""
        import math
        for a in range(a0, a1 + 1):
            x = round(cx + r * math.cos(math.radians(a)))
            y = round(cy + r * math.sin(math.radians(a)))
            if clip and not (clip[0] <= x < clip[2] and clip[1] <= y < clip[3]):
                continue
            self.fill_rect(x - t // 2, y - t // 2, t, t, rgb)

    def blit(self, x0, y0, bw, bh, grey, rgb=INK):
        """Blit a grayscale alpha bitmap (bytes, 0..255) tinted rgb."""
        for yy in range(bh):
            row = grey[yy * bw:(yy + 1) * bw]
            for xx in range(bw):
                a = row[xx]
                if a == 0:
                    continue
                x, y = x0 + xx, y0 + yy
                if 0 <= x < self.w and 0 <= y < self.h:
                    i = (y * self.w + x) * 3
                    if a == 255:
                        self.px[i:i + 3] = bytes(rgb)
                    else:
                        for c in range(3):
                            bg = self.px[i + c]
                            self.px[i + c] = (rgb[c] * a + bg * (255 - a)) // 255

    def save_png(self, path):
        raw = b"".join(
            b"\x00" + bytes(self.px[y * self.w * 3:(y + 1) * self.w * 3])
            for y in range(self.h)
        )
        data = zlib.compress(raw, 9)

        def chunk(tag, payload):
            c = struct.pack(">I", len(payload)) + tag + payload
            return c + struct.pack(">I", binascii.crc32(tag + payload) & 0xFFFFFFFF)

        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", data)
            + chunk(b"IEND", b"")
        )
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as f:
            f.write(png)
        return len(png)


# ------------------------------------------------------------------- text
def _load_glyphs():
    with open(os.path.join(_HERE, "glyphs.json")) as f:
        return json.load(f)


_GLYPHS = None


def _scale_bitmap(data, w, h, nw, nh):
    """Scale a grayscale bitmap to nw x nh. Area-average when shrinking,
    nearest neighbour when growing."""
    if nw <= 0 or nh <= 0:
        return bytes()
    if (nw, nh) == (w, h):
        return data
    out = bytearray(nw * nh)
    if nw <= w and nh <= h:
        for y in range(nh):
            y0 = int(y * h / nh)
            y1 = max(y0 + 1, int((y + 1) * h / nh))
            for x in range(nw):
                x0 = int(x * w / nw)
                x1 = max(x0 + 1, int((x + 1) * w / nw))
                s = 0
                for yy in range(y0, y1):
                    s += sum(data[yy * w + x0:yy * w + x1])
                out[y * nw + x] = s // ((y1 - y0) * (x1 - x0))
    else:
        for y in range(nh):
            for x in range(nw):
                out[y * nw + x] = data[min(h - 1, int(y * h / nh)) * w
                                      + min(w - 1, int(x * w / nw))]
    return bytes(out)


class Font:
    def __init__(self, variant, size):
        global _GLYPHS
        if _GLYPHS is None:
            _GLYPHS = _load_glyphs()
        self.variant = variant
        self.size = size
        self.scale = size / _GLYPHS["size"]
        self.table = _GLYPHS["variants"][variant]
        self._cache = {}

    def glyph(self, ch):
        g = self.table.get(ch)
        if g is None:
            g = self.table.get("?", self.table[" "])
        return g

    def width(self, text, tracking=0):
        s = self.scale
        return sum(self.glyph(c)["adv"] * s for c in text) + tracking * max(0, len(text) - 1)

    def draw(self, cv, x, top, text, rgb=INK, tracking=0, align="left",
             max_width=None):
        # NOTE: y is the TOP of the ascender line (PIL getbbox with the
        # default "la" anchor puts y=0 at the ascender top, not the
        # baseline), so glyphs are blitted at top + dy.
        if max_width is not None and self.width(text, tracking) > max_width:
            while self.size > 8 and self.width(text, tracking) > max_width:
                self.size -= 1
                self.scale = self.size / _GLYPHS["size"]
        w = self.width(text, tracking)
        if align == "center":
            x -= w / 2
        elif align == "right":
            x -= w
        cx = x
        for ch in text:
            g = self.glyph(ch)
            if g["w"] and g["data"]:
                nw = max(1, round(g["w"] * self.scale))
                nh = max(1, round(g["h"] * self.scale))
                raw = zlib.decompress(base64.b85decode(g["data"]))
                bmp = _scale_bitmap(raw, g["w"], g["h"], nw, nh)
                cv.blit(round(cx + g["dx"] * self.scale),
                        round(top + g["dy"] * self.scale),
                        nw, nh, bmp, rgb)
            cx += g["adv"] * self.scale + tracking
        return w

    def wrap(self, text, max_width, tracking=0):
        lines, cur = [], ""
        for word in text.split(" "):
            trial = (cur + " " + word).strip()
            if self.width(trial, tracking) <= max_width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines


def draw_lines(cv, font, x, y, lines, leading, rgb=INK, align="left",
               max_width=None):
    for ln in lines:
        font.draw(cv, x, y, ln, rgb=rgb, align=align, max_width=max_width)
        y += leading
    return y


# ------------------------------------------------------------------ page
def build():
    cv = Canvas()
    mx, cw = 36, 952  # margin, content width
    serif_b = lambda s: Font("serif_bold", s)
    serif = lambda s: Font("serif", s)
    sans_b = lambda s: Font("sans_bold", s)

    # Masthead (y values are tops of the ascender line)
    cv.hline(mx, 24, cw, t=2)
    serif_b(76).draw(cv, mx + cw / 2, 36, "THE SUNDAY BRIEF", align="center",
                    max_width=cw)
    serif(26).draw(cv, mx + cw / 2, 108, "Sunday, 6 December 2026", align="center")
    sans_b(14).draw(cv, mx + cw / 2, 136, "WORLD NEWS IN ONE PAGE",
                    tracking=4, align="center")
    cv.hline(mx, 162, cw, t=3)
    cv.hline(mx, 167, cw, t=1)

    # Lead story
    y = 182
    y = draw_lines(cv, serif_b(54), mx, y,
                   serif_b(54).wrap("CHINA TESTS SATELLITE MISSILE INTERCEPT", cw),
                   60)
    y = draw_lines(cv, serif(23), mx, y + 10,
                   serif(23).wrap(
                       "Reuters, 6 December 2026 — A satellite in orbit fired a "
                       "projectile at a ground-launched missile in a late-October "
                       "test, in a first-of-its-kind interception.", cw),
                   28)
    # Scene: satellite, trajectory, missile, Earth arc (all inside the box)
    sy = 374
    cv.rect(mx, sy, cw, 100, t=2)
    for sx, syy in ((120, sy + 16), (300, sy + 30), (520, sy + 12),
                    (700, sy + 24), (900, sy + 18), (620, sy + 44)):
        cv.disc(sx, syy, 2)
    # Earth arc: top of a large circle whose centre sits below the box
    cv.arc(mx + 830, sy + 210, 150, 200, 340, t=3,
           clip=(mx, sy, mx + cw, sy + 100))
    cv.disc(mx + 830, sy + 60, 4)  # ground station on the arc
    # Satellite, upper left
    cv.fill_rect(mx + 120, sy + 38, 64, 26)
    cv.fill_rect(mx + 52, sy + 46, 62, 10)
    cv.fill_rect(mx + 190, sy + 46, 62, 10)
    cv.line(mx + 152, sy + 38, mx + 170, sy + 20, t=3)
    cv.disc(mx + 170, sy + 18, 5)
    # Missile trail from satellite down toward the ground
    cv.dashed_line(mx + 150, sy + 68, mx + 300, sy + 94, t=2)
    cv.line(mx + 300, sy + 94, mx + 318, sy + 80, t=4)
    cv.disc(mx + 322, sy + 76, 4)
    serif(16).draw(cv, mx + 560, sy + 42,
                   "A satellite fires at a missile", rgb=GREY)
    serif(16).draw(cv, mx + 560, sy + 62,
                   "launched from the ground below.", rgb=GREY)
    serif(15).draw(cv, mx, sy + 108,
                   "Illustration: the intercept test.  Reuters — 6 December 2026",
                   rgb=GREY)

    # Three columns
    cy = 508
    cv.hline(mx, cy, cw, t=2)
    cols = [
        ("TECHNOLOGY",
         "TSMC BREAKS GROUND ON 5TH ARIZONA FAB",
         "Trump attends the ceremony as the chipmaker unveils a southern "
         "expansion.",
         "Source: Reuters — 6 Dec 2026"),
        ("TECHNOLOGY",
         "NVIDIA DELAYS QUARTERLY FILING",
         "Its 10-Q is held up over internal-control lapses, with Taiwan "
         "shipments under review.",
         "Source: Bloomberg — 6 Dec 2026"),
        ("MARKETS",
         "BITCOIN SLIPS BELOW $42,000",
         "The token falls below $42,000 for the first time in three years.",
         "Source: Reuters — 6 Dec 2026"),
    ]
    col_w, gap = 301, 24
    col_bottom = cy
    for i, (kick, head, body, src) in enumerate(cols):
        x = mx + i * (col_w + gap)
        sans_b(15).draw(cv, x, cy + 12, kick, tracking=2)
        y2 = draw_lines(cv, serif_b(29), x, cy + 34,
                        serif_b(29).wrap(head, col_w), 34)
        y2 = draw_lines(cv, serif(20), x, y2 + 6,
                        serif(20).wrap(body, col_w), 24)
        sans_b(14).draw(cv, x, y2 + 14, src, rgb=GREY)
        col_bottom = max(col_bottom, y2 + 34)
    for i in range(2):
        x = mx + i * (col_w + gap)
        cv.vline(x + col_w + gap // 2, cy + 8, col_bottom - cy - 8, t=1)

    # In brief
    by = col_bottom + 18
    cv.hline(mx, by, cw, t=2)
    sans_b(16).draw(cv, mx, by + 12, "IN BRIEF", tracking=3)
    serif(20).draw(cv, mx, by + 38,
                   "Trump warns of 300% tariffs on some imports. — Reuters, 6 Dec 2026")
    serif(20).draw(cv, mx, by + 64,
                   "US payrolls fell 6,000 in November. — U.S. Bureau of Labor "
                   "Statistics, 6 Dec 2026")

    # Ticker
    ty = by + 96
    cv.fill_rect(mx, ty, cw, 64, rgb=INK)
    sans_b(18).draw(cv, mx + cw / 2, ty + 10,
                    "F-16 DOWN NEAR STRAIT OF HORMUZ  •  TUNNEL FIRE IN CHINA "
                    "KILLS 26  •  8 KILLED IN PAKISTAN MINE ATTACK  •  GAMBIA VOTES",
                    rgb=PAPER, align="center", max_width=cw - 16)
    serif(14).draw(cv, mx + cw / 2, ty + 38,
                   "Ticker sources: AP, Reuters, Xinhua — 6 December 2026",
                   rgb=(200, 200, 200), align="center")

    serif(13).draw(cv, mx + cw / 2, ty + 76,
                   "The Sunday Brief — one page of world news for Sunday, "
                   "6 December 2026.",
                   rgb=GREY, align="center")
    return cv


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    n = build().save_png(out)
    print(f"wrote {out} ({n} bytes, 1024x1024)")


if __name__ == "__main__":
    main()
