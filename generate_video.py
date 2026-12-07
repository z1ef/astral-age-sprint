#!/usr/bin/env python3
"""Astral Age Sprint — procedural pilot video generator.

Renders 8 distinct vertical stills (1080x1920) for an 80s New Age
space-magic fantasy series pilot, assembles a 60-second vertical MP4
with slow Ken Burns motion and an original synth-pad soundtrack, and
writes the judged contact sheet with the exact ffmpeg commands from
the competition kit.

Everything is generated from code: fixed seed, no network, no
borrowed art, music, clips or characters. The hooded traveller is an
original character drawn here from scratch; she opens the pilot in
shot 1 and returns in shot 8.

Run:  python3 generate_video.py
Out:  video.mp4 (1080x1920, 60 s, H.264 + AAC), keyframes.jpg
"""
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SEED = 19860707
W, H = 1080, 1920
DURATION = 60.0
SHOT_LEN = DURATION / 8.0
FPS = 30
HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


# ---------------------------------------------------------------- helpers
def value_noise(rng, gw, gh):
    """Smooth value-noise field in [0, 1] over the full frame."""
    grid = rng.random((gh, gw), dtype=np.float64)
    img = Image.fromarray((grid * 255).astype(np.uint8), "L")
    img = img.resize((W, H), Image.BILINEAR)
    return np.asarray(img, dtype=np.float64) / 255.0


def palette_lut(stops):
    """stops: list of (pos, (r, g, b)). Returns 256x3 lookup table."""
    pos = np.array([s[0] for s in stops], dtype=np.float64)
    cols = np.array([s[1] for s in stops], dtype=np.float64)
    x = np.linspace(0.0, 1.0, 256)
    lut = np.stack([np.interp(x, pos, cols[:, c]) for c in range(3)], axis=1)
    return lut


def apply_lut(field, lut):
    idx = np.clip((field * 255).astype(np.uint8), 0, 255)
    return lut[idx]


def sky(rng, stops, cloud_strength=0.55, horizon_glow=None):
    """Vertical gradient sky + nebula clouds, returns RGB float array."""
    y = np.linspace(0.0, 1.0, H)[:, None]
    x = np.linspace(0.0, 1.0, W)[None, :]
    base = np.zeros((H, W, 3))
    lut = palette_lut(stops)
    grad = (y * 255).astype(np.uint8)[:, 0]
    base = lut[np.clip(grad, 0, 255)][:, None, :].repeat(W, axis=1)
    # nebula clouds: layered value noise, brighter where field is high
    clouds = np.zeros((H, W))
    for gw, gh, wt in ((6, 11, 0.55), (12, 22, 0.30), (24, 44, 0.15)):
        clouds += wt * value_noise(rng, gw, gh)
    clouds = np.clip(clouds, 0.0, 1.0)
    glow_lut = palette_lut([(0.0, (10, 6, 26)), (0.45, (120, 40, 130)),
                            (0.75, (230, 90, 160)), (1.0, (255, 190, 130))])
    cloud_rgb = apply_lut(clouds, glow_lut)
    img = base * (1.0 - cloud_strength * clouds[:, :, None]) \
        + cloud_rgb * (cloud_strength * clouds[:, :, None])
    if horizon_glow is not None:
        # warm band near the horizon line (fraction of height)
        hy, spread, color = horizon_glow
        band = np.exp(-((y - hy) ** 2) / (2 * spread * spread))
        img = img + band[:, :, None] * np.array(color, dtype=np.float64)[None, None, :]
    return np.clip(img, 0, 255)


def add_stars(img_arr, rng, count, ymax=1.0, bright=1.0):
    """Scatter stars (with a few bright ones) onto a float RGB array."""
    h, w = img_arr.shape[:2]
    n = int(count)
    xs = rng.integers(0, w, n)
    ys = rng.integers(0, int(h * ymax), n)
    mag = rng.random(n) ** 2.2
    for x, y, m in zip(xs, ys, mag):
        v = (40 + 215 * m) * bright
        r = 1 if m < 0.92 else 2
        x0, x1 = max(0, x - r), min(w, x + r + 1)
        y0, y1 = max(0, y - r), min(h, y + r + 1)
        img_arr[y0:y1, x0:x1] += v * 0.55
        img_arr[y, x] += v
        if m > 0.985:  # cross flare on the brightest stars
            ln = 9
            img_arr[max(0, y - ln):min(h, y + ln + 1), x] += v * 0.35
            img_arr[y, max(0, x - ln):min(w, x + ln + 1)] += v * 0.35
    return np.clip(img_arr, 0, 255)


def to_img(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def glow_paste(base, overlay, blur=18):
    """Screen-blend a blurred overlay (PIL image) onto base (PIL image)."""
    g = overlay.filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(base, dtype=np.float64)
    b = np.asarray(g, dtype=np.float64)
    out = 255.0 - (255.0 - a) * (255.0 - b) / 255.0
    return to_img(out)


def draw_glow_circle(img, cx, cy, r, color, core=0.55, blur=26):
    """Soft glowing disc: bright core + halo."""
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    img2 = glow_paste(img, ov, blur=blur)
    d2 = ImageDraw.Draw(img2)
    cr = int(r * core)
    d2.ellipse([cx - cr, cy - cr, cx + cr, cy + cr],
               fill=tuple(min(255, c + 90) for c in color))
    return img2


def chrome_poly(img, pts, light=(235, 245, 255), mid=(150, 160, 190),
                dark=(52, 58, 86), edge=(255, 255, 255)):
    """A polygon filled with a vertical metallic gradient + bright edge."""
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    x0, x1, y0, y1 = int(min(xs)), int(max(xs)), int(min(ys)), int(max(ys))
    if x1 <= x0 or y1 <= y0:
        return img
    grad = np.zeros((y1 - y0, x1 - x0, 3))
    t = np.linspace(0, 1, y1 - y0)[:, None, None]
    # metal: dark -> bright band -> mid -> dark
    stops = [(0.0, dark), (0.38, mid), (0.5, light), (0.62, mid), (1.0, dark)]
    lut = palette_lut(stops)
    band = lut[(np.clip(t[:, :, 0], 0, 1) * 255).astype(np.uint8)]
    grad[:] = band
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in pts], fill=255)
    piece = Image.fromarray(grad.astype(np.uint8), "RGB")
    img.paste(piece, (x0, y0), mask)
    d = ImageDraw.Draw(img)
    d.line(pts + [pts[0]], fill=edge, width=3)
    return img


def draw_sigil(img, cx, cy, r, color, lw=4, ticks=24, glyph=True):
    """Glowing concentric sigil: rings, radial ticks, inner glyphs."""
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=lw)
    d.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
              outline=color, width=max(2, lw - 1))
    for i in range(ticks):
        a = 2 * math.pi * i / ticks
        x1 = cx + r * 0.86 * math.cos(a); y1 = cy + r * 0.86 * math.sin(a)
        x2 = cx + r * 0.98 * math.cos(a); y2 = cy + r * 0.98 * math.sin(a)
        d.line([x1, y1, x2, y2], fill=color, width=2)
    if glyph:
        # inner star + triangle glyphs
        for k in range(5):
            a = 2 * math.pi * k / 5 - math.pi / 2
            b = 2 * math.pi * (k + 2) / 5 - math.pi / 2
            d.line([cx + r * 0.5 * math.cos(a), cy + r * 0.5 * math.sin(a),
                    cx + r * 0.5 * math.cos(b), cy + r * 0.5 * math.sin(b)],
                   fill=color, width=3)
        d.regular_polygon((cx, cy, r * 0.3), 3, outline=color, width=3)
    img2 = glow_paste(img, ov, blur=14)
    d2 = ImageDraw.Draw(img2)
    d2.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=lw)
    return img2


def draw_traveller(img, cx, feet_y, s=1.0, rim=(140, 240, 255),
                   cloak=(16, 10, 30), staff=True, face_glow=(120, 220, 255)):
    """Original hooded traveller silhouette, standing, facing viewer.

    cx: horizontal centre; feet_y: ground line; s: scale (1.0 ~ 700 px tall).
    Returns the image with the traveller drawn (cloak, hood, staff, orb).
    """
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    u = 700 * s                      # total height
    head_y = feet_y - u
    # cloak body: shoulders -> flared hem with a soft wave
    sh_w = 150 * s; hem_w = 300 * s
    sh_y = head_y + 150 * s
    pts = [(cx - sh_w, sh_y), (cx + sh_w, sh_y),
           (cx + hem_w, feet_y - 20 * s),
           (cx + hem_w * 0.55, feet_y), (cx, feet_y - 8 * s),
           (cx - hem_w * 0.55, feet_y), (cx - hem_w, feet_y - 20 * s)]
    d.polygon(pts, fill=cloak + (255,))
    # hood: rounded peak over the head
    d.ellipse([cx - 105 * s, head_y, cx + 105 * s, head_y + 210 * s],
              fill=cloak + (255,))
    d.polygon([(cx - 105 * s, head_y + 110 * s), (cx, head_y - 55 * s),
               (cx + 105 * s, head_y + 110 * s)], fill=cloak + (255,))
    # face shadow + glowing eyes
    d.ellipse([cx - 62 * s, head_y + 62 * s, cx + 62 * s, head_y + 150 * s],
              fill=(2, 2, 6, 255))
    eye_y = head_y + 108 * s
    for ex in (-24 * s, 24 * s):
        d.ellipse([cx + ex - 7 * s, eye_y - 5 * s, cx + ex + 7 * s, eye_y + 5 * s],
                  fill=face_glow + (255,))
    # rim light on the cloak's lit edge
    d.line([(cx + sh_w, sh_y), (cx + hem_w, feet_y - 20 * s)],
           fill=rim + (255,), width=max(3, int(5 * s)))
    d.arc([cx - 105 * s, head_y, cx + 105 * s, head_y + 210 * s],
          start=-60, end=55, fill=rim + (255,), width=max(3, int(5 * s)))
    if staff:
        sx = cx + 235 * s
        d.line([sx, feet_y - 30 * s, sx, head_y - 60 * s],
               fill=(40, 30, 60, 255), width=max(4, int(9 * s)))
    img2 = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    if staff:
        sx = cx + 235 * s
        img2 = draw_glow_circle(img2, sx, head_y - 60 * s, int(46 * s),
                                (150, 235, 255), core=0.5, blur=20)
    # soft eye glow
    ov2 = Image.new("RGB", img.size, (0, 0, 0))
    d2 = ImageDraw.Draw(ov2)
    for ex in (-24 * s, 24 * s):
        d2.ellipse([cx + ex - 12 * s, eye_y - 8 * s, cx + ex + 12 * s, eye_y + 8 * s],
                   fill=face_glow)
    return glow_paste(img2, ov2, blur=10)


def ground(img, y, color_top, color_bottom, glow_color=None):
    """Dark reflective ground band from y to the bottom."""
    arr = np.asarray(img, dtype=np.float64)
    h = arr.shape[0]
    t = np.linspace(0, 1, h - y)[:, None]
    top = np.array(color_top, dtype=np.float64)
    bot = np.array(color_bottom, dtype=np.float64)
    grad = top[None, None, :] * (1 - t[:, :, None]) + bot[None, None, :] * t[:, :, None]
    arr[y:] = grad
    out = to_img(arr)
    if glow_color is not None:
        ov = Image.new("RGB", out.size, (0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rectangle([0, y - 6, W, y + 26], fill=glow_color)
        out = glow_paste(out, ov, blur=22)
    return out


def tracked_text(img, text, cx, y, size, fill, font_path=FONT, tracking=14):
    """Letterspaced caps text centred at (cx, y)."""
    font = ImageFont.truetype(font_path, size)
    widths = [font.getlength(ch) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    d = ImageDraw.Draw(img)
    for ch, w in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += w + tracking
    return img


# ---------------------------------------------------------------- shots
def shot1(rng):
    """1 · The Traveller Appears — opener. Traveller large on a chrome
    ridge under a ringed planet and magenta nebula; sigil ring in sky."""
    arr = sky(rng, [(0.0, (8, 4, 26)), (0.45, (58, 16, 88)),
                    (0.75, (150, 40, 120)), (1.0, (30, 10, 44))],
              cloud_strength=0.6,
              horizon_glow=(0.78, 0.06, (120, 40, 90)))
    arr = add_stars(arr, rng, 900, ymax=0.75)
    img = to_img(arr)
    # ringed planet, upper right
    px, py, pr = 800, 330, 150
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([px - pr * 1.9, py - 26, px + pr * 1.9, py + 26],
              outline=(255, 190, 220), width=6)
    img = glow_paste(img, ov, blur=10)
    img = draw_glow_circle(img, px, py, pr, (255, 170, 205), core=0.8, blur=30)
    d = ImageDraw.Draw(img)
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(214, 120, 175))
    d.ellipse([px - pr, py - pr, px + pr * 0.4, py + pr * 0.3], fill=(235, 160, 200))
    d.ellipse([px - pr * 1.9, py - 26, px + pr * 1.9, py + 26],
              outline=(255, 200, 225), width=5)
    # sigil ring high in the sky, left
    img = draw_sigil(img, 250, 300, 130, (150, 235, 255), lw=5)
    # chrome ridge ground
    img = ground(img, 1420, (46, 24, 66), (8, 4, 16), glow_color=(190, 80, 160))
    d = ImageDraw.Draw(img)
    d.polygon([(0, 1560), (300, 1420), (700, 1500), (1080, 1400),
               (1080, 1920), (0, 1920)], fill=(24, 14, 40))
    d.line([(0, 1560), (300, 1420), (700, 1500), (1080, 1400)],
           fill=(255, 170, 220), width=4)
    img = draw_traveller(img, 540, 1560, s=1.05, rim=(255, 170, 220))
    tracked_text(img, "ASTRAL AGE", 540, 1720, 64, (255, 235, 250),
                 font_path=FONT_BOLD, tracking=26)
    tracked_text(img, "EPISODE ONE  ·  THE PILOT", 540, 1810, 26,
                 (200, 180, 220), tracking=10)
    return img


def shot2(rng):
    """2 · Crystal Canyon — traveller walks between tall neon-edged
    crystal spires, teal and violet light."""
    arr = sky(rng, [(0.0, (4, 10, 30)), (0.5, (26, 40, 96)),
                    (0.8, (90, 40, 130)), (1.0, (20, 12, 44))],
              cloud_strength=0.5,
              horizon_glow=(0.8, 0.07, (40, 120, 140)))
    arr = add_stars(arr, rng, 700, ymax=0.6)
    img = to_img(arr)
    img = ground(img, 1500, (20, 34, 60), (4, 6, 18), glow_color=(60, 200, 220))
    # crystal spires, back row then front row
    for (bx, bw, bh, col) in [(60, 150, 700, (90, 220, 230)),
                              (300, 120, 900, (150, 120, 255)),
                              (760, 170, 820, (90, 220, 230)),
                              (950, 120, 620, (200, 140, 255))]:
        top = 1500 - bh
        img = chrome_poly(img, [(bx, 1500), (bx + bw // 2, top),
                                (bx + bw, 1500)], edge=col)
    for (bx, bw, bh, col) in [(150, 200, 1050, (110, 235, 245)),
                              (820, 230, 1150, (170, 140, 255))]:
        top = 1500 - bh
        img = chrome_poly(img, [(bx, 1500), (bx + bw // 2, top),
                                (bx + bw, 1500)], edge=col)
    img = draw_traveller(img, 540, 1620, s=0.62, rim=(110, 235, 245))
    return img


def shot3(rng):
    """3 · The Sigil Wakes — close-up: traveller's hooded face in
    shadow, glowing cyan sigil on the brow, starfield behind."""
    arr = sky(rng, [(0.0, (2, 4, 18)), (0.5, (14, 18, 58)),
                    (1.0, (40, 20, 70))], cloud_strength=0.65)
    arr = add_stars(arr, rng, 1100, ymax=1.0)
    img = to_img(arr)
    # giant soft sigil halo behind the head
    img = draw_sigil(img, 540, 780, 380, (110, 220, 255), lw=6, ticks=36)
    img = draw_traveller(img, 540, 1820, s=1.5, rim=(140, 230, 255))
    return img


def shot4(rng):
    """4 · Chrome City — floating chrome torus and pyramids over a
    neon grid horizon at sunset; traveller tiny on a platform."""
    arr = sky(rng, [(0.0, (10, 6, 34)), (0.45, (90, 26, 96)),
                    (0.72, (235, 90, 80)), (1.0, (60, 20, 60))],
              cloud_strength=0.45,
              horizon_glow=(0.72, 0.05, (255, 120, 60)))
    arr = add_stars(arr, rng, 500, ymax=0.5)
    img = to_img(arr)
    # neon grid floor
    img = ground(img, 1380, (70, 26, 70), (10, 4, 20), glow_color=(255, 110, 90))
    d = ImageDraw.Draw(img)
    for i in range(1, 12):
        y = 1380 + int((i / 12) ** 1.6 * 540)
        d.line([0, y, W, y], fill=(255, 90, 160), width=2)
    for k in range(-6, 7):
        x0 = 540 + k * 90
        d.line([x0, 1380, 540 + k * 320, 1920], fill=(255, 90, 160), width=2)
    # floating chrome pyramids
    for (bx, bw, bh) in [(120, 260, 420), (700, 300, 500), (420, 180, 300)]:
        top = 1380 - bh
        img = chrome_poly(img, [(bx, 1380), (bx + bw // 2, top),
                                (bx + bw, 1380)], edge=(255, 200, 150))
    # chrome torus (ring) in the sky
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([330, 420, 750, 700], outline=(255, 190, 130), width=26)
    d.ellipse([330, 420, 750, 700], outline=(255, 240, 210), width=8)
    img = glow_paste(img, ov, blur=16)
    img = draw_glow_circle(img, 540, 560, 60, (255, 200, 120), core=0.7, blur=24)
    img = draw_traveller(img, 540, 1560, s=0.5, rim=(255, 190, 130))
    return img


def shot5(rng):
    """5 · The Ritual — traveller raises her staff; a giant sigil
    circle burns in the sky, light beams down."""
    arr = sky(rng, [(0.0, (12, 6, 30)), (0.5, (70, 24, 100)),
                    (0.8, (170, 60, 130)), (1.0, (30, 12, 46))],
              cloud_strength=0.55,
              horizon_glow=(0.8, 0.06, (200, 90, 120)))
    arr = add_stars(arr, rng, 800, ymax=0.7)
    img = to_img(arr)
    img = draw_sigil(img, 540, 560, 330, (255, 210, 120), lw=7, ticks=36)
    # light beams from the sigil to the ground
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    for dx in (-260, -90, 90, 260):
        d.polygon([(540 + dx - 26, 880), (540 + dx + 26, 880),
                   (540 + dx * 1.6 + 60, 1920), (540 + dx * 1.6 - 60, 1920)],
                  fill=(255, 200, 110))
    img = glow_paste(img, ov, blur=26)
    img = ground(img, 1560, (50, 22, 60), (8, 4, 16), glow_color=(255, 190, 110))
    img = draw_traveller(img, 540, 1680, s=0.95, rim=(255, 210, 120))
    return img


def shot6(rng):
    """6 · Nebula Dive — traveller drifts through dense pink-purple
    nebula, star streaks rushing past."""
    arr = sky(rng, [(0.0, (20, 8, 44)), (0.5, (110, 30, 120)),
                    (1.0, (230, 110, 150))], cloud_strength=0.85)
    arr = add_stars(arr, rng, 1300, ymax=1.0)
    img = to_img(arr)
    # star streaks: few, long, diagonal
    d = ImageDraw.Draw(img)
    for _ in range(26):
        x = int(rng.integers(0, W)); y = int(rng.integers(0, H))
        ln = int(rng.integers(120, 260))
        d.line([x, y, x - ln * 0.45, y + ln],
               fill=(255, 220, 240), width=2)
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([340, 700, 740, 1100], outline=(255, 180, 220), width=8)
    img = glow_paste(img, ov, blur=18)
    img = draw_glow_circle(img, 540, 950, 300, (255, 140, 200), core=0.0,
                           blur=60)
    img = draw_traveller(img, 540, 1180, s=0.8, rim=(255, 180, 220),
                         staff=False)
    return img


def shot7(rng):
    """7 · The Portal — traveller before a tall glowing portal arch
    on chrome steps, cyan and blue."""
    arr = sky(rng, [(0.0, (4, 8, 28)), (0.5, (20, 50, 110)),
                    (0.85, (60, 90, 170)), (1.0, (16, 14, 44))],
              cloud_strength=0.5,
              horizon_glow=(0.82, 0.06, (60, 160, 220)))
    arr = add_stars(arr, rng, 750, ymax=0.65)
    img = to_img(arr)
    # portal arch
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([240, 420, 840, 1420], outline=(120, 230, 255), width=22)
    d.ellipse([240, 420, 840, 1420], outline=(220, 245, 255), width=7)
    img = glow_paste(img, ov, blur=24)
    # portal interior: swirling light
    inner = Image.new("RGB", img.size, (0, 0, 0))
    di = ImageDraw.Draw(inner)
    di.ellipse([300, 480, 780, 1360], fill=(40, 120, 200))
    di.ellipse([380, 600, 700, 1240], fill=(140, 220, 255))
    mask = Image.new("L", img.size, 0)
    dm = ImageDraw.Draw(mask)
    dm.ellipse([240, 420, 840, 1420], fill=255)
    img.paste(inner, (0, 0), mask)
    img = draw_sigil(img, 540, 930, 190, (200, 240, 255), lw=4, ticks=20)
    # chrome steps
    for i, y in enumerate((1560, 1660, 1760)):
        wdt = 700 - i * 120
        img = chrome_poly(img, [(540 - wdt // 2, y + 100), (540, y),
                                (540 + wdt // 2, y + 100),
                                (540 + wdt // 2 - 60, y + 100),
                                (540, y + 60), (540 - wdt // 2 + 60, y + 100)],
                          edge=(140, 220, 255))
    img = draw_traveller(img, 540, 1560, s=0.66, rim=(140, 230, 255))
    return img


def shot8(rng):
    """8 · The Return — traveller back on the ridge, holding a glowing
    star orb; dawn nebula, planet and sigil echo shot 1."""
    arr = sky(rng, [(0.0, (10, 6, 32)), (0.45, (80, 30, 100)),
                    (0.75, (220, 110, 120)), (1.0, (40, 16, 50))],
              cloud_strength=0.6,
              horizon_glow=(0.78, 0.06, (255, 150, 90)))
    arr = add_stars(arr, rng, 900, ymax=0.75)
    img = to_img(arr)
    px, py, pr = 800, 330, 150
    ov = Image.new("RGB", img.size, (0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([px - pr * 1.9, py - 26, px + pr * 1.9, py + 26],
              outline=(255, 200, 190), width=6)
    img = glow_paste(img, ov, blur=10)
    img = draw_glow_circle(img, px, py, pr, (255, 180, 160), core=0.8, blur=30)
    d = ImageDraw.Draw(img)
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(225, 140, 150))
    d.ellipse([px - pr, py - pr, px + pr * 0.4, py + pr * 0.3], fill=(245, 185, 180))
    d.ellipse([px - pr * 1.9, py - 26, px + pr * 1.9, py + 26],
              outline=(255, 210, 200), width=5)
    img = draw_sigil(img, 250, 300, 130, (255, 210, 140), lw=5)
    img = ground(img, 1420, (52, 26, 66), (10, 5, 18), glow_color=(255, 150, 110))
    d = ImageDraw.Draw(img)
    d.polygon([(0, 1560), (300, 1420), (700, 1500), (1080, 1400),
               (1080, 1920), (0, 1920)], fill=(28, 16, 44))
    d.line([(0, 1560), (300, 1420), (700, 1500), (1080, 1400)],
           fill=(255, 190, 150), width=4)
    img = draw_traveller(img, 540, 1560, s=1.05, rim=(255, 200, 140))
    # the star orb, cupped above her raised hand: bright gold
    img = draw_glow_circle(img, 700, 940, 64, (255, 215, 130), core=0.6, blur=30)
    tracked_text(img, "TO BE CONTINUED", 540, 1740, 44, (255, 240, 220),
                 font_path=FONT_BOLD, tracking=20)
    return img


SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]


# ---------------------------------------------------------------- audio
def synth_audio(path):
    """Original 60 s synth-pad soundtrack: slow chord pads (Am9 - Fmaj7
    - Cmaj7 - G6, one chord per shot-pair), a soft bell arpeggio and a
    shimmer. Written as 16-bit stereo WAV, 44.1 kHz."""
    import wave
    sr = 44100
    n = int(DURATION * sr)
    t = np.arange(n, dtype=np.float64) / sr
    rng = np.random.default_rng(SEED + 1)

    def note(midi):
        return 440.0 * 2 ** ((midi - 69) / 12.0)

    # chord roots (MIDI): Am9, Fmaj7, Cmaj7, G6 — each lasts 15 s
    chords = [[57, 60, 64, 67, 71], [53, 57, 60, 65, 69],
              [55, 60, 64, 67, 71], [55, 59, 62, 67, 71]]
    pad = np.zeros(n)
    for ci, chord in enumerate(chords):
        s0 = int(ci * 15 * sr); s1 = int((ci + 1) * 15 * sr)
        tt = t[s0:s1]
        seg = np.zeros(s1 - s0)
        for midi in chord:
            f = note(midi)
            for det in (-0.996, 1.0, 1.004):
                seg += np.sin(2 * np.pi * f * det * tt) * 0.10
                seg += np.sin(2 * np.pi * f * det * 2 * tt) * 0.025
        # slow swell in, gentle out
        env = np.minimum(1.0, np.arange(s1 - s0) / (3 * sr))
        env *= np.minimum(1.0, (s1 - s0 - np.arange(s1 - s0)) / (3 * sr))
        pad[s0:s1] += seg * env
    # bell arpeggio: pentatonic notes, one every 0.75 s
    scale = [69, 72, 76, 79, 81, 84, 88]
    bells = np.zeros(n)
    idx = 0
    for start in np.arange(1.0, DURATION - 1.0, 0.75):
        midi = scale[idx % len(scale)] + (12 if (idx // 7) % 2 else 0)
        idx += 1
        s0 = int(start * sr); ln = int(2.2 * sr)
        ln = min(ln, n - s0)
        tt = np.arange(ln) / sr
        f = note(midi)
        env = np.exp(-tt * 2.2)
        bells[s0:s0 + ln] += (np.sin(2 * np.pi * f * tt)
                              + 0.4 * np.sin(2 * np.pi * f * 2 * tt)
                              + 0.15 * np.sin(2 * np.pi * f * 3.01 * tt)) * env * 0.16
    # airy shimmer: very quiet filtered noise, slow tremolo
    noise = rng.standard_normal(n)
    kernel = np.ones(441) / 441.0
    noise = np.convolve(noise, kernel, mode="same")
    noise = noise / (np.max(np.abs(noise)) + 1e-9)
    shimmer = noise * 0.05 * (0.6 + 0.4 * np.sin(2 * np.pi * 0.07 * t))
    mix = pad + bells + shimmer
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.85
    stereo = np.stack([mix, mix], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# ---------------------------------------------------------------- assembly
def run(cmd, **kw):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, **kw)


def build_video():
    os.makedirs(BUILD, exist_ok=True)
    stills = []
    for i, fn in enumerate(SHOTS):
        # per-shot seed: each still is reproducible on its own, and the
        # build cache can skip a shot without shifting later shots' art.
        rng = np.random.default_rng(SEED + 100 + i)
        p = os.path.join(BUILD, f"still-{i}.png")
        if os.path.exists(p):
            print(f"shot {i + 1}/8 cached -> {p}")
            stills.append(p)
            continue
        img = fn(rng)
        img.save(p)
        stills.append(p)
        print(f"shot {i + 1}/8 -> {p}")

    # one Ken Burns clip per shot (slow zoom, 7.5 s, 30 fps)
    clips = []
    for i, p in enumerate(stills):
        out = os.path.join(BUILD, f"clip-{i}.mp4")
        if os.path.exists(out):
            print(f"clip {i} cached")
            clips.append(out)
            continue
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", p,
             "-vf", "zoompan=z='min(1+0.0009*on,1.16)':"
                    "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={int(SHOT_LEN * FPS)}:s={W}x{H}:fps={FPS}",
             "-t", str(SHOT_LEN), "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-r", str(FPS), out])
        clips.append(out)

    # crossfade chain: 8 clips -> one 60 s video
    filt = []
    prev = "[0:v]"
    total = SHOT_LEN
    for i in range(1, 8):
        off = total - 0.5
        filt.append(f"{prev}[{i}:v]xfade=transition=fade:duration=0.5:"
                    f"offset={off:.3f}[x{i}];")
        prev = f"[x{i}]"
        total += SHOT_LEN - 0.5
    filt.append(f"{prev}fade=t=in:st=0:d=0.6,"
                f"fade=t=out:st={total - 0.6:.3f}:d=0.6,"
                "format=yuv420p[vout]")
    filtergraph = "".join(filt)
    wav = os.path.join(BUILD, "pad.wav")
    synth_audio(wav)
    inputs = []
    for c in clips:
        inputs += ["-i", c]
    video = os.path.join(HERE, "video.mp4")
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-i", wav,
         "-filter_complex", filtergraph,
         "-map", "[vout]", "-map", f"{len(clips)}:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "24",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
         "-t", str(total), video])
    print("video:", video, os.path.getsize(video), "bytes")
    return video


def build_keyframes(video):
    """Sheet with EXACTLY the commands from the competition kit."""
    d = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", video], text=True).strip()
    print("duration:", d)
    for i in range(8):
        import math as _m
        tt = (i + 0.5) * float(d) / 8
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tt:.3f}", "-i", video,
             "-frames:v", "1", "-vf",
             "scale=248:441:force_original_aspect_ratio=decrease,"
             "pad=248:441:(ow-iw)/2:(oh-ih)/2:black",
             os.path.join(BUILD, f"sheet-{i}.png")])
    sheet = os.path.join(HERE, "keyframes.jpg")
    run(["ffmpeg", "-v", "error", "-y",
         "-i", os.path.join(BUILD, "sheet-%d.png"),
         "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
         "-q:v", "3", sheet])
    print("keyframes:", sheet, os.path.getsize(sheet), "bytes")
    return sheet


def main():
    video = build_video()
    sheet = build_keyframes(video)
    print("WROTE", video)
    print("WROTE", sheet)


if __name__ == "__main__":
    main()
