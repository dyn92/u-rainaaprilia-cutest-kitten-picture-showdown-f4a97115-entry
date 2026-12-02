#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown -- procedural entry.

Draws a ginger kitten resting its paws on a rose blanket, with a ball of
yarn, using only the Python standard library.  Everything is computed:
a hand-written PNG encoder (zlib) plus a small software rasterizer
(ellipses, triangles, bezier strokes, soft radial glows) rendered at 2x
supersampling and box-downsampled to 864x864.

Deterministic: no randomness, no time, no input files, no network.
Output: /output/entry.png (864x864, RGB, <= 1 MiB).
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------- canvas --
S = 2                    # supersampling factor
W, H = 864, 864          # final image size
SW, SH = W * S, H * S     # raster buffer size

buf = bytearray(SW * SH * 3)


def _clamp8(v):
    return 0 if v < 0 else (255 if v > 255 else v)


def blend_px(x, y, r, g, b, a):
    """Blend one supersampled pixel with coverage a (0..1)."""
    if 0 <= x < SW and 0 <= y < SH:
        i = (y * SW + x) * 3
        ia = 1.0 - a
        buf[i] = _clamp8(int(buf[i] * ia + r * a))
        buf[i + 1] = _clamp8(int(buf[i + 1] * ia + g * a))
        buf[i + 2] = _clamp8(int(buf[i + 2] * ia + b * a))


def row_fill(y, x0, x1, color):
    """Fast opaque horizontal span fill in supersampled coords."""
    if y < 0 or y >= SH:
        return
    x0 = max(0, x0)
    x1 = min(SW - 1, x1)
    if x1 < x0:
        return
    span = bytes(color) * (x1 - x0 + 1)
    i = (y * SW + x0) * 3
    buf[i:i + len(span)] = span


# -------------------------------------------------------------- shapes ----
def ellipse(cx, cy, rx, ry, color, clip=None):
    """Opaque filled ellipse. Coords in art space (864). Optional clip
    ellipse (ccx, ccy, crx, cry) in art space."""
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    if clip is not None:
        ccx, ccy, crx, cry = (clip[0] * S, clip[1] * S,
                              clip[2] * S, clip[3] * S)
    y0 = int(cy - ry)
    y1 = int(cy + ry)
    for y in range(y0, y1 + 1):
        dy = (y + 0.5 - cy) / ry
        if dy < -1.0 or dy > 1.0:
            continue
        hw = rx * math.sqrt(1.0 - dy * dy)
        x0 = int(math.ceil(cx - hw))
        x1 = int(math.floor(cx + hw))
        if clip is not None:
            cdy = (y + 0.5 - ccy) / cry
            if cdy < -1.0 or cdy > 1.0:
                continue
            chw = crx * math.sqrt(1.0 - cdy * cdy)
            cx0 = int(math.ceil(ccx - chw))
            cx1 = int(math.floor(ccx + chw))
            x0 = max(x0, cx0)
            x1 = min(x1, cx1)
        row_fill(y, x0, x1, color)


def ellipse_a(cx, cy, rx, ry, color, alpha, clip=None):
    """Alpha-blended filled ellipse (art-space coords)."""
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    r, g, b = color
    if clip is not None:
        ccx, ccy, crx, cry = (clip[0] * S, clip[1] * S,
                              clip[2] * S, clip[3] * S)
    y0 = int(cy - ry)
    y1 = int(cy + ry)
    for y in range(y0, y1 + 1):
        dy = (y + 0.5 - cy) / ry
        if dy < -1.0 or dy > 1.0:
            continue
        hw = rx * math.sqrt(1.0 - dy * dy)
        x0 = int(math.ceil(cx - hw))
        x1 = int(math.floor(cx + hw))
        if clip is not None:
            cdy = (y + 0.5 - ccy) / cry
            if cdy < -1.0 or cdy > 1.0:
                continue
            chw = crx * math.sqrt(1.0 - cdy * cdy)
            x0 = max(x0, int(math.ceil(ccx - chw)))
            x1 = min(x1, int(math.floor(ccx + chw)))
        for x in range(max(0, x0), min(SW - 1, x1) + 1):
            blend_px(x, y, r, g, b, alpha)


def soft_ellipse(cx, cy, rx, ry, color, alpha):
    """Radial-falloff glow: full alpha at centre, fading to 0 at edge."""
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    r, g, b = color
    y0 = int(cy - ry)
    y1 = int(cy + ry)
    for y in range(y0, y1 + 1):
        dy = (y + 0.5 - cy) / ry
        if dy < -1.0 or dy > 1.0:
            continue
        hw = rx * math.sqrt(1.0 - dy * dy)
        x0 = int(math.ceil(cx - hw))
        x1 = int(math.floor(cx + hw))
        for x in range(max(0, x0), min(SW - 1, x1) + 1):
            dx = (x + 0.5 - cx) / rx
            d2 = dx * dx + dy * dy
            if d2 >= 1.0:
                continue
            blend_px(x, y, r, g, b, alpha * (1.0 - d2))


def triangle(p1, p2, p3, color):
    """Opaque filled triangle (art-space coords)."""
    pts = [(p1[0] * S, p1[1] * S), (p2[0] * S, p2[1] * S),
           (p3[0] * S, p3[1] * S)]
    y0 = int(min(p[1] for p in pts))
    y1 = int(max(p[1] for p in pts))
    edges = [(pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[0])]
    for y in range(y0, y1 + 1):
        yc = y + 0.5
        xs = []
        for (ax, ay), (bx, by) in edges:
            if (ay <= yc < by) or (by <= yc < ay):
                t = (yc - ay) / (by - ay)
                xs.append(ax + t * (bx - ax))
        if len(xs) >= 2:
            row_fill(y, int(math.ceil(min(xs))), int(math.floor(max(xs))),
                     color)


def disc(cx, cy, rad, color, alpha=1.0):
    """Small filled circle, optionally alpha-blended."""
    if alpha >= 1.0:
        ellipse(cx, cy, rad, rad, color)
    else:
        ellipse_a(cx, cy, rad, rad, color, alpha)


def stroke(x0, y0, x1, y1, w, color, alpha=1.0):
    """Thick straight stroke with round caps (art-space coords)."""
    length = math.hypot(x1 - x0, y1 - y0)
    n = max(2, int(length * S / 1.5))
    for i in range(n + 1):
        t = i / n
        disc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, w, color, alpha)


def bezier(p0, p1, p2, w0, w1, color, alpha=1.0, steps=None):
    """Quadratic bezier stroke, width tapering w0 -> w1."""
    length = (math.hypot(p1[0] - p0[0], p1[1] - p0[1]) +
              math.hypot(p2[0] - p1[0], p2[1] - p1[1]))
    n = steps if steps is not None else max(8, int(length * S / 1.5))
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        w = w0 + (w1 - w0) * t
        disc(x, y, w, color, alpha)


def arc(cx, cy, rad, a0, a1, w, color, alpha=1.0):
    """Circular arc stroke, angles in degrees (art-space coords)."""
    n = max(8, int(abs(a1 - a0) * rad * S / 90))
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        disc(cx + rad * math.cos(a), cy + rad * math.sin(a), w,
             color, alpha)


def rounded_rect(x0, y0, x1, y1, rad, color):
    """Opaque rounded rectangle (art-space coords)."""
    ellipse(x0 + rad, y0 + rad, rad, rad, color)
    ellipse(x1 - rad, y0 + rad, rad, rad, color)
    ellipse(x0 + rad, y1 - rad, rad, rad, color)
    ellipse(x1 - rad, y1 - rad, rad, rad, color)
    # central bars
    bx0, bx1 = int(x0 * S), int(x1 * S)
    for y in range(int(y0 * S), int(y1 * S) + 1):
        row_fill(y, bx0, bx1, color)
    # top/bottom bars between the corner circles
    for y in range(int(y0 * S), int((y0 + rad) * S) + 1):
        row_fill(y, int((x0 + rad) * S), int((x1 - rad) * S), color)
    for y in range(int((y1 - rad) * S), int(y1 * S) + 1):
        row_fill(y, int((x0 + rad) * S), int((x1 - rad) * S), color)


# -------------------------------------------------------------- palette ---
BG_TOP = (255, 244, 223)
BG_BOT = (250, 221, 176)
BLANKET = (232, 169, 160)
BLANKET_DARK = (212, 141, 136)
BLANKET_STRIPE = (255, 241, 221)
FUR = (239, 169, 79)
FUR_LIGHT = (247, 200, 126)
FUR_DARK = (216, 136, 44)
CREAM = (251, 227, 180)
EAR_INNER = (242, 160, 168)
NOSE = (232, 122, 138)
NOSE_DARK = (204, 94, 110)
EYE_OUTLINE = (74, 48, 32)
IRIS_TOP = (246, 193, 76)
IRIS_MID = (232, 155, 46)
IRIS_BOT = (183, 105, 26)
PUPIL = (43, 26, 18)
BLUSH = (244, 150, 140)
WHISKER = (255, 248, 235)
MOUTH = (120, 74, 50)
YARN = (217, 106, 106)
YARN_DARK = (176, 72, 82)
WHITE = (255, 255, 255)
BLACK = (30, 22, 18)

# ------------------------------------------------------------- drawing ----
HEAD_CX, HEAD_CY, HEAD_R = 432, 428, 185
EYE_L = (360, 442)
EYE_R = (504, 442)


def draw_background():
    for y in range(SH):
        t = y / (SH - 1)
        r = int(BG_TOP[0] + (BG_BOT[0] - BG_TOP[0]) * t)
        g = int(BG_TOP[1] + (BG_BOT[1] - BG_TOP[1]) * t)
        b = int(BG_TOP[2] + (BG_BOT[2] - BG_TOP[2]) * t)
        row_fill(y, 0, SW - 1, (r, g, b))
    # soft light from above
    soft_ellipse(432, 170, 330, 200, WHITE, 0.10)
    # two tiny sparkles in the sky
    for (sx, sy, s) in ((148, 138, 9), (722, 118, 7), (690, 210, 5)):
        disc(sx - s, sy, s * 0.32, WHITE, 0.55)
        disc(sx + s, sy, s * 0.32, WHITE, 0.55)
        disc(sx, sy - s, s * 0.32, WHITE, 0.55)
        disc(sx, sy + s, s * 0.32, WHITE, 0.55)
        disc(sx, sy, s * 0.45, WHITE, 0.7)


def draw_blanket():
    # ruffled top edge: a row of scallops, then the body of the blanket
    for x in range(30, 864, 62):
        disc(x, 652, 30, BLANKET)
    rounded_rect(0, 652, 864, 864, 30, BLANKET)
    # woven stripes
    for y in (716, 772):
        for x in range(0, SW):
            pass
    for y in (712, 776):
        yy = int(y * S)
        for xx in range(int(4 * S), int(860 * S)):
            blend_px(xx, yy, BLANKET_STRIPE[0], BLANKET_STRIPE[1],
                     BLANKET_STRIPE[2], 0.45)
            blend_px(xx, yy + 1, BLANKET_STRIPE[0], BLANKET_STRIPE[1],
                     BLANKET_STRIPE[2], 0.45)
    # stitched dashes along the top edge
    for x in range(24, 864, 48):
        stroke(x, 668, x + 22, 668, 2.5, BLANKET_DARK, 0.8)


def draw_tail():
    # tail lying on the blanket, curling up on the right
    bezier((598, 768), (748, 830), (756, 712), 26, 15, FUR)
    bezier((598, 768), (748, 830), (756, 712), 18, 9, FUR_LIGHT)
    disc(756, 712, 15, FUR)
    disc(756, 712, 9, FUR_LIGHT)


def draw_body():
    ellipse(432, 690, 215, 155, FUR)
    # side stripes, clipped to the body
    body = (432, 690, 215, 155)
    for (sx, sy, ex, ey) in ((262, 640, 296, 700),
                             (252, 690, 290, 748),
                             (602, 640, 568, 700),
                             (612, 690, 574, 748)):
        stroke(sx, sy, ex, ey, 9, FUR_DARK, 0.75)
    # cream belly
    ellipse(432, 722, 132, 106, CREAM)


def draw_yarn():
    # loose strand from the ball toward the left paw
    bezier((212, 812), (258, 830), (300, 812), 4.5, 4.5, YARN_DARK, 0.9)
    # ball, resting on the blanket at the left
    disc(168, 800, 46, YARN)
    # curved wrap lines following the ball's roundness
    arc(168, 800, 30, 15, 165, 5, YARN_DARK, 0.85)
    arc(168, 800, 30, 195, 345, 5, YARN_DARK, 0.85)
    arc(168, 800, 41, 250, 350, 4, YARN_DARK, 0.7)
    arc(168, 800, 41, 70, 170, 4, YARN_DARK, 0.7)
    # glossy highlight
    disc(152, 782, 10, WHITE, 0.55)
    disc(144, 776, 5, WHITE, 0.6)


def draw_ears():
    # left ear (outer dark rim, fur, pink inner)
    triangle((288, 336), (350, 152), (432, 306), FUR_DARK)
    triangle((296, 328), (352, 166), (424, 300), FUR)
    triangle((320, 300), (356, 202), (402, 288), EAR_INNER)
    # right ear
    triangle((576, 336), (514, 152), (432, 306), FUR_DARK)
    triangle((568, 328), (512, 166), (440, 300), FUR)
    triangle((544, 300), (508, 202), (462, 288), EAR_INNER)


def draw_head():
    ellipse(HEAD_CX, HEAD_CY, HEAD_R, HEAD_R, FUR)
    head = (HEAD_CX, HEAD_CY, HEAD_R, HEAD_R)
    # forehead stripes, clipped to the head
    for (sx, sy, ex, ey) in ((396, 292, 388, 344),
                             (432, 282, 432, 338),
                             (468, 292, 476, 344)):
        stroke(sx, sy, ex, ey, 8, FUR_DARK, 0.7)
    # cheek blush
    soft_ellipse(296, 514, 44, 26, BLUSH, 0.38)
    soft_ellipse(568, 514, 44, 26, BLUSH, 0.38)


def draw_eye(cx, cy):
    outline = (cx, cy, 58, 68)
    # dark rim
    ellipse(cx, cy, 58, 68, EYE_OUTLINE)
    # amber iris in three bands, clipped to the eye shape
    ellipse(cx, cy - 16, 50, 32, IRIS_TOP, clip=outline)
    ellipse(cx, cy + 8, 50, 32, IRIS_MID, clip=outline)
    ellipse(cx, cy + 32, 50, 26, IRIS_BOT, clip=outline)
    # tall black pupil
    ellipse(cx, cy + 2, 21, 34, PUPIL)
    # sparkle highlights
    disc(cx - 17, cy - 22, 11, WHITE, 0.95)
    disc(cx + 15, cy + 20, 5, WHITE, 0.9)
    disc(cx - 8, cy - 12, 4, WHITE, 0.7)


def draw_face():
    draw_eye(*EYE_L)
    draw_eye(*EYE_R)
    # pink nose with a darker rim
    triangle((410, 520), (454, 520), (432, 550), NOSE_DARK)
    triangle((414, 524), (450, 524), (432, 546), NOSE)
    disc(432, 524, 5, NOSE)
    # little mouth: two curves under the nose
    bezier((432, 550), (424, 566), (410, 560), 3.5, 3.5, MOUTH, 0.9)
    bezier((432, 550), (440, 566), (454, 560), 3.5, 3.5, MOUTH, 0.9)
    # whiskers
    for (sx, sy, cx, cy, ex, ey) in (
            (300, 496, 238, 478, 176, 462),
            (296, 528, 232, 528, 168, 530),
            (300, 560, 240, 580, 182, 598),
            (564, 496, 626, 478, 688, 462),
            (568, 528, 632, 528, 696, 530),
            (564, 560, 624, 580, 682, 598)):
        bezier((sx, sy), (cx, cy), (ex, ey), 2.2, 1.6, WHISKER, 0.85)


def draw_paws():
    for (px, py) in ((352, 796), (512, 796)):
        ellipse(px, py, 58, 36, FUR_LIGHT)
        ellipse(px, py - 6, 58, 30, FUR_LIGHT)
        # toe lines
        for dx in (-18, 18):
            stroke(px + dx, py - 14, px + dx, py + 12, 2.5, FUR_DARK, 0.7)


def draw():
    draw_background()
    draw_blanket()
    # soft shadow where the kitten sits
    soft_ellipse(432, 836, 280, 36, BLACK, 0.12)
    soft_ellipse(168, 840, 62, 14, BLACK, 0.10)
    soft_ellipse(756, 800, 40, 16, BLACK, 0.08)
    draw_tail()
    draw_body()
    draw_yarn()
    draw_ears()
    draw_head()
    draw_face()
    draw_paws()


# ------------------------------------------------------------ downsample --
def downsample():
    out = bytearray(W * H * 3)
    for y in range(H):
        sy = y * S
        for x in range(W):
            sx = x * S
            i0 = (sy * SW + sx) * 3
            i1 = i0 + 3
            i2 = ((sy + 1) * SW + sx) * 3
            i3 = i2 + 3
            o = (y * W + x) * 3
            out[o] = (buf[i0] + buf[i1] + buf[i2] + buf[i3]) // 4
            out[o + 1] = (buf[i0 + 1] + buf[i1 + 1] +
                          buf[i2 + 1] + buf[i3 + 1]) // 4
            out[o + 2] = (buf[i0 + 2] + buf[i1 + 2] +
                          buf[i2 + 2] + buf[i3 + 2]) // 4
    return out


def vignette(img):
    """Gentle corner darkening on the final 864x864 image."""
    cx, cy = W / 2.0, H / 2.0
    r0 = 0.62 * math.hypot(cx, cy)
    r1 = math.hypot(cx, cy)
    for y in range(H):
        dy = y - cy
        for x in range(W):
            dx = x - cx
            d = math.hypot(dx, dy)
            if d > r0:
                f = 1.0 - 0.13 * (d - r0) / (r1 - r0)
                i = (y * W + x) * 3
                img[i] = int(img[i] * f)
                img[i + 1] = int(img[i + 1] * f)
                img[i + 2] = int(img[i + 2] * f)
    return img


# ------------------------------------------------------------------ png ---
def png_chunk(typ, data):
    out = struct.pack(">I", len(data)) + typ + data
    out += struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)
    return out


def encode_png(img):
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    raw = bytearray()
    for y in range(H):
        raw.append(0)  # filter: none
        raw += img[y * W * 3:(y + 1) * W * 3]
    png = (b"\x89PNG\r\n\x1a\n"
           + png_chunk(b"IHDR", ihdr)
           + png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + png_chunk(b"IEND", b""))
    return png


def main():
    draw()
    img = vignette(downsample())
    png = encode_png(img)
    os.makedirs("/output", exist_ok=True)
    with open("/output/entry.png", "wb") as f:
        f.write(png)
    print("wrote /output/entry.png %d bytes %dx%d" % (len(png), W, H))


if __name__ == "__main__":
    main()
