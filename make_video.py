#!/usr/bin/env python3
"""Astral Age Sprint — procedural 60s vertical video generator.

Everything is generated in-session from code: PIL rasterization with fixed
seeds + ffmpeg filter graphs. No downloaded, embedded, or copied media.
Deterministic: fixed seeds, fixed ffmpeg params, threads=1, no metadata.

Usage: python3 make_video.py [--out-dir DIR] [--work-dir DIR]
Writes video.mp4 and keyframes.jpg into --out-dir (default: this file's dir).
"""
import argparse
import math
import os
import random
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
SEED = 7394
FPS = 30
SEG = 10  # seconds per shot
NSEG = 6
DUR = 60

SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-y"]


def font(path, size):
    return ImageFont.truetype(path, size)


def vgrad(size, stops):
    """Vertical gradient. stops: [(pos 0..1, (r,g,b)), ...] sorted."""
    w, h = size
    img = Image.new("RGB", (1, h))
    px = img.load()
    for y in range(h):
        p = y / max(h - 1, 1)
        for k in range(len(stops) - 1):
            p0, c0 = stops[k]
            p1, c1 = stops[k + 1]
            if p0 <= p <= p1:
                f = 0.0 if p1 == p0 else (p - p0) / (p1 - p0)
                px[0, y] = tuple(int(c0[i] + (c1[i] - c0[i]) * f) for i in range(3))
                break
        else:
            px[0, y] = stops[-1][1]
    return img.resize((w, h))


def add_stars(base, rng, n, ymax=None, colors=None):
    """Draw stars onto an RGBA overlay, return composited RGB image."""
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    ymax = ymax or H
    colors = colors or [(255, 255, 255), (210, 205, 255), (255, 230, 180),
                        (180, 200, 255), (255, 200, 230)]
    for _ in range(n):
        x = rng.uniform(0, W)
        y = rng.uniform(0, ymax)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        c = rng.choice(colors)
        a = rng.randint(110, 255)
        d.ellipse([x - r, y - r, x + r, y + r], fill=c + (a,))
    # a few bright cross sparkles
    for _ in range(16):
        x = rng.uniform(40, W - 40)
        y = rng.uniform(40, ymax - 40)
        L = rng.choice([7, 9, 12])
        a = rng.randint(150, 230)
        c = rng.choice([(255, 255, 255), (200, 180, 255), (255, 220, 160)])
        d.line([x - L, y, x + L, y], fill=c + (a,), width=2)
        d.line([x, y - L, x, y + L], fill=c + (a,), width=2)
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=c + (a,))
    return Image.alpha_composite(base.convert("RGBA"), ov)


def add_nebula(base, rng, colors, nblobs=42, blur=70, alpha=(28, 70)):
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(nblobs):
        cx = rng.uniform(-100, W + 100)
        cy = rng.uniform(-100, H + 100)
        rx = rng.uniform(90, 320)
        ry = rng.uniform(60, 220)
        c = rng.choice(colors)
        a = rng.randint(*alpha)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=c + (a,))
    ov = ov.filter(ImageFilter.GaussianBlur(blur))
    return Image.alpha_composite(base.convert("RGBA"), ov)


def sky(path, stops, nebula_colors, nstars, seed, ymax=None, nblobs=42,
        alpha=(28, 70)):
    rng = random.Random(seed)
    img = vgrad((W, H), stops).convert("RGBA")
    img = add_nebula(img, rng, nebula_colors, nblobs=nblobs, alpha=alpha)
    img = add_stars(img, rng, nstars, ymax=ymax)
    img.convert("RGB").save(path, "PNG")


def horizon_sky(path):
    rng = random.Random(SEED + 60)
    stops = [(0.0, (11, 6, 32)), (0.42, (36, 16, 64)), (0.60, (91, 35, 96)),
             (0.70, (179, 74, 110)), (0.76, (255, 154, 92)),
             (0.79, (255, 217, 138)), (0.83, (60, 22, 64)),
             (1.0, (14, 7, 28))]
    img = vgrad((W, H), stops).convert("RGBA")
    # sun glow disc on the horizon
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    dg.ellipse([540 - 260, 1500 - 260, 540 + 260, 1500 + 260],
               fill=(255, 190, 110, 90))
    dg.ellipse([540 - 110, 1500 - 110, 540 + 110, 1500 + 110],
               fill=(255, 230, 170, 200))
    glow = glow.filter(ImageFilter.GaussianBlur(60))
    img = Image.alpha_composite(img, glow)
    img = add_stars(img, rng, 380, ymax=1150)
    img.convert("RGB").save(path, "PNG")


def star_points(cx, cy, r_out, r_in, n=4):
    pts = []
    for k in range(n * 2):
        r = r_out if k % 2 == 0 else r_in
        a = -math.pi / 2 + k * math.pi / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def draw_figure(d, glow_d, body, glow_col, trim_alpha=220):
    """Hooded traveller silhouette, centre x=540, feet ~y=1520.

    Signature identity carried across every shot: a glowing four-point
    star-mark on the hood forehead, luminous gold trim along the cloak
    edge, and a haloed orb on the staff.
    """
    hood = [(540, 598), (575, 640), (600, 700), (612, 770), (640, 830),
            (700, 880), (690, 1050), (700, 1250), (715, 1450), (720, 1520),
            (640, 1502), (540, 1532), (440, 1502), (360, 1520), (365, 1450),
            (380, 1250), (390, 1050), (380, 880), (440, 830), (468, 770),
            (480, 700), (505, 640)]
    sleeve = [(640, 860), (692, 900), (714, 1000), (702, 1092),
              (660, 1086), (640, 980)]
    if glow_d is not None:
        glow_d.polygon(hood, fill=glow_col)
        glow_d.polygon(sleeve, fill=glow_col)
    d.polygon(hood, fill=body)
    d.polygon(sleeve, fill=body)
    # luminous gold trim along both cloak edges and the hood rim
    trim = (255, 214, 150, trim_alpha)
    d.line([(380, 880), (390, 1050), (380, 1250), (365, 1450), (360, 1520)],
           fill=trim, width=6, joint="curve")
    d.line([(700, 880), (690, 1050), (700, 1250), (715, 1450), (720, 1520)],
           fill=trim, width=6, joint="curve")
    d.line([(505, 640), (540, 598), (575, 640)], fill=trim, width=5,
           joint="curve")
    # cloak fold lines
    for x0, x1 in [(470, 460), (540, 545), (610, 625)]:
        d.line([(x0, 950), (x1, 1500)], fill=(28, 18, 51), width=5)
    # sash
    d.polygon([(418, 1078), (662, 1078), (668, 1122), (412, 1122)],
              fill=(61, 42, 107))
    d.polygon([(520, 1078), (560, 1078), (560, 1122), (520, 1122)],
              fill=(150, 120, 220))
    # staff + orb
    d.line([(712, 920), (730, 1520)], fill=(23, 16, 38), width=12)
    d.line([(712, 920), (730, 1520)], fill=(58, 44, 96), width=4)
    # face void + glowing eyes
    d.ellipse([505, 660, 575, 772], fill=(3, 2, 8))
    d.ellipse([520, 702, 534, 714], fill=(217, 200, 255))
    d.ellipse([546, 702, 560, 714], fill=(217, 200, 255))
    # glowing star-mark on the hood forehead (the traveller's signature)
    d.polygon(star_points(540, 634, 20, 7), fill=(255, 226, 160, 255))
    d.polygon(star_points(540, 634, 12, 4), fill=(255, 248, 220, 255))
    return hood


def figure(path, crop_path, orb_level=1.0, rim_alpha=200):
    """Render the traveller. orb_level 0..1 grows the orb's glow and core,
    so the orb visibly brightens across the shots (dim -> blazing)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    d = ImageDraw.Draw(img)
    draw_figure(d, dg, (10, 6, 20), (123, 92, 255, 110))
    glow = glow.filter(ImageFilter.GaussianBlur(22))
    img = Image.alpha_composite(glow, img)
    # orb glow + orb (on top of everything); size/alpha scale with level
    gr = int(58 * (0.65 + 0.55 * orb_level))
    ga = int(90 + 110 * orb_level)
    orb = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    do = ImageDraw.Draw(orb)
    do.ellipse([721 - gr, 895 - gr, 721 + gr, 895 + gr],
               fill=(255, 191, 94, ga))
    orb = orb.filter(ImageFilter.GaussianBlur(24))
    img = Image.alpha_composite(img, orb)
    d = ImageDraw.Draw(img)
    cr = int(26 * (0.7 + 0.5 * orb_level))
    d.ellipse([721 - cr, 895 - cr, 721 + cr, 895 + cr],
              fill=(255, 217, 138, 255))
    d.ellipse([721 - 12, 895 - 12, 721 + 12, 895 + 12],
              fill=(255, 244, 214, 255))
    # halo ring around the orb
    d.ellipse([721 - cr - 14, 895 - cr - 14, 721 + cr + 14, 895 + cr + 14],
              outline=(255, 220, 150, 200), width=3)
    # violet rim light along the hood edge
    rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rim)
    hood = [(540, 598), (575, 640), (600, 700), (612, 770), (640, 830),
            (700, 880)]
    dr.line(hood, fill=(150, 120, 255, rim_alpha), width=5, joint="curve")
    # rim light down the right cloak edge (figure/background separation)
    dr.line([(700, 880), (690, 1050), (700, 1250), (715, 1450), (720, 1520)],
            fill=(190, 160, 255, rim_alpha), width=5, joint="curve")
    img = Image.alpha_composite(img, rim)
    img.save(path, "PNG")
    img.crop((330, 580, 750, 1540)).save(crop_path, "PNG")


def rings(path):
    img = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
    glow = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    dg = ImageDraw.Draw(glow)
    cx, cy = 540, 540
    for r, wdt, col in [(300, 10, (190, 160, 255)), (238, 6, (120, 220, 255)),
                        (176, 5, (255, 210, 140)), (118, 4, (255, 255, 255))]:
        dg.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col + (120,),
                   width=wdt + 10)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col + (235,),
                  width=wdt)
    # tick marks around the outer ring
    for k in range(24):
        a = 2 * math.pi * k / 24
        x0 = cx + 312 * math.cos(a)
        y0 = cy + 312 * math.sin(a)
        x1 = cx + 340 * math.cos(a)
        y1 = cy + 340 * math.sin(a)
        d.line([x0, y0, x1, y1], fill=(200, 180, 255, 200), width=4)
    # inner swirl arcs
    for start in (20, 140, 260):
        d.arc([cx - 88, cy - 88, cx + 88, cy + 88], start, start + 70,
              fill=(255, 220, 160, 230), width=6)
    glow = glow.filter(ImageFilter.GaussianBlur(18))
    img = Image.alpha_composite(glow, img)
    # bright core
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 46, cy - 46, cx + 46, cy + 46], fill=(255, 240, 210, 255))
    img.save(path, "PNG")


def burst(path):
    rng = random.Random(SEED + 50)
    img = Image.new("RGBA", (800, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = 400, 400
    for k in range(36):
        a = 2 * math.pi * k / 36 + rng.uniform(-0.04, 0.04)
        r1 = rng.uniform(50, 90)
        r2 = rng.uniform(300, 380)
        col = rng.choice([(255, 255, 255), (255, 220, 150),
                          (190, 160, 255), (150, 220, 255)])
        al = rng.randint(120, 235)
        d.line([cx + r1 * math.cos(a), cy + r1 * math.sin(a),
                cx + r2 * math.cos(a), cy + r2 * math.sin(a)],
               fill=col + (al,), width=rng.choice([3, 4, 6]))
    for _ in range(60):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(60, 370)
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        rr = rng.choice([2, 3, 4])
        col = rng.choice([(255, 255, 255), (255, 220, 150), (200, 180, 255)])
        d.ellipse([x - rr, y - rr, x + rr, y + rr],
                  fill=col + (rng.randint(150, 255),))
    glow = img.filter(ImageFilter.GaussianBlur(6))
    img = Image.alpha_composite(glow, img)
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 72, cy - 72, cx + 72, cy + 72], fill=(255, 246, 220, 255))
    d.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=(255, 255, 255, 255))
    img.save(path, "PNG")


def ignite(path):
    """Orb-ignition flare + light spill for the opening incident (shot 1):
    a bright core at the orb with a warm wash spilling over the cloak."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([721 - 130, 895 - 130, 721 + 130, 895 + 130],
              fill=(255, 200, 110, 110))
    d.ellipse([721 - 70, 895 - 70, 721 + 70, 895 + 70],
              fill=(255, 225, 150, 190))
    d.ellipse([721 - 34, 895 - 34, 721 + 34, 895 + 34],
              fill=(255, 248, 220, 255))
    # light spill washing down over the cloak
    d.polygon([(430, 900), (650, 900), (760, 1520), (320, 1520)],
              fill=(255, 190, 100, 42))
    img = img.filter(ImageFilter.GaussianBlur(18))
    d = ImageDraw.Draw(img)
    d.ellipse([721 - 30, 895 - 30, 721 + 30, 895 + 30],
              fill=(255, 250, 225, 255))
    img.save(path, "PNG")


def constellation(path):
    rng = random.Random(SEED + 51)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(300, 420), (420, 330), (560, 300), (700, 350), (800, 460),
           (760, 600), (640, 690), (500, 660), (380, 560)]
    # soft glow underlay so the lines read at sheet size
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    dg.line(pts, fill=(150, 110, 255, 130), width=12, joint="curve")
    dg.line([pts[-1], pts[0]], fill=(150, 110, 255, 70), width=10)
    glow = glow.filter(ImageFilter.GaussianBlur(8))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)
    d.line(pts, fill=(216, 196, 255, 240), width=5, joint="curve")
    d.line([pts[-1], pts[0]], fill=(216, 196, 255, 170), width=4)
    for (x, y) in pts:
        r = rng.choice([8, 9, 11])
        d.ellipse([x - r - 7, y - r - 7, x + r + 7, y + r + 7],
                  outline=(220, 200, 255, 170), width=3)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
        d.ellipse([x - 3, y - 3, x + 3, y + 3],
                  fill=(255, 244, 210, 255))
    for _ in range(60):
        x = rng.uniform(120, W - 120)
        y = rng.uniform(220, 900)
        rr = rng.choice([2, 3, 4])
        d.ellipse([x - rr, y - rr, x + rr, y + rr],
                  fill=(255, 255, 255, rng.randint(170, 255)))
    img.save(path, "PNG")


def bridge(path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(170, 1500), (910, 1500), (1030, 1630), (50, 1630)],
              fill=(140, 110, 255, 80))
    d.polygon([(240, 1520), (840, 1520), (940, 1600), (140, 1600)],
              fill=(220, 200, 255, 190))
    img = img.filter(ImageFilter.GaussianBlur(10))
    d = ImageDraw.Draw(img)
    for x in range(200, 901, 70):
        y = 1560
        r = 9
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 220, 150, 230))
    img.save(path, "PNG")


def streak(path):
    """A bright comet that splits the sky: wide glowing trail + hot head."""
    img = Image.new("RGBA", (900, 280), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(40, 220), (800, 60)], fill=(255, 170, 80, 110), width=44)
    d.line([(40, 220), (800, 60)], fill=(255, 200, 120, 170), width=22)
    d.line([(40, 220), (800, 60)], fill=(255, 255, 255, 255), width=8)
    d.ellipse([770, 30, 840, 100], fill=(255, 240, 200, 255))
    d.ellipse([786, 46, 824, 84], fill=(255, 255, 255, 255))
    d.ellipse([750, 10, 860, 120], outline=(255, 220, 150, 200), width=4)
    # trailing sparks
    rng = random.Random(SEED + 53)
    for _ in range(26):
        t = rng.uniform(0.05, 0.85)
        x = 40 + (800 - 40) * t + rng.uniform(-14, 14)
        y = 220 + (60 - 220) * t + rng.uniform(-16, 16)
        rr = rng.choice([2, 3, 4])
        d.ellipse([x - rr, y - rr, x + rr, y + rr],
                  fill=(255, 220, 150, rng.randint(150, 255)))
    img = img.filter(ImageFilter.GaussianBlur(2))
    img.save(path, "PNG")


def spaced_text(text, fnt, spacing):
    """Render letterspaced text on its own transparent image, centred."""
    widths = [fnt.getlength(ch) for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    ascent, descent = fnt.getmetrics()
    img = Image.new("RGBA", (int(total) + 8, ascent + descent + 8),
                    (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # soft shadow
    x = 4
    for ch, wch in zip(text, widths):
        d.text((x + 3, 5), ch, font=fnt, fill=(0, 0, 0, 170))
        x += wch + spacing
    x = 4
    for ch, wch in zip(text, widths):
        d.text((x, 2), ch, font=fnt, fill=(255, 255, 255, 255))
        x += wch + spacing
    return img


def text_png(path, text, fnt, spacing, fill=(255, 255, 255, 255),
             canvas_w=W):
    img = spaced_text(text, fnt, spacing)
    # recolour the white glyphs
    if fill != (255, 255, 255, 255):
        tint = Image.new("RGBA", img.size, fill)
        mask = img.split()[3]
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        out.paste(tint, (0, 0), mask)
        img = out
    canvas = Image.new("RGBA", (canvas_w, img.height), (0, 0, 0, 0))
    canvas.paste(img, ((canvas_w - img.width) // 2, 0), img)
    canvas.save(path, "PNG")
    return img.height


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print("FAILED:", " ".join(cmd), file=sys.stderr)
        print(r.stdout, file=sys.stderr)
        print(r.stderr, file=sys.stderr)
        sys.exit(1)
    return r


def seg_filter_zoom(src_w, src_h, zoom_in=True):
    """Crop-window zoom on a pre-scaled still: returns filter for input 0.

    Source stills are rendered at 1188x2112 (1.1x). A shrinking crop window
    zooms in, a growing one zooms out; output is scaled back to 1080x1920.
    """
    if zoom_in:
        cw = "1188-n*0.36"
        ch = "2112-n*0.64"
    else:
        cw = "1080+n*0.36"
        ch = "1920+n*0.64"
    return ("crop=w='%s':h='%s':x='(in_w-out_w)/2':y='(in_h-out_h)/2',"
            "scale=1080:1920,setsar=1" % (cw, ch))


def render_segment(work, idx, inputs, fc, out):
    cmd = FFMPEG.copy()
    for path in inputs:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", str(SEG),
                "-i", path]
    cmd += ["-filter_complex", fc, "-map", "[vout]", "-t", str(SEG),
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-threads", "1", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-video_track_timescale", "24000", "-map_metadata", "-1",
            "-an", out]
    run(cmd)
    print("segment", idx, "done")


def build_assets(work):
    rng0 = random.Random(SEED)
    _ = rng0
    # skies rendered at 1.1x so the crop-zoom has headroom
    global W, H
    ow, oh = W, H
    W, H = 1188, 2112
    sky(os.path.join(work, "sky1.png"),
        [(0.0, (7, 4, 24)), (0.5, (21, 10, 51)), (1.0, (43, 18, 72))],
        [(124, 80, 220), (200, 80, 200), (60, 160, 200)], 650, SEED + 1)
    sky(os.path.join(work, "sky2.png"),
        [(0.0, (4, 8, 24)), (0.5, (13, 16, 48)), (1.0, (29, 20, 64))],
        [(40, 140, 190), (124, 80, 220), (80, 60, 180)], 500, SEED + 2)
    sky(os.path.join(work, "sky3.png"),
        [(0.0, (10, 5, 24)), (0.5, (34, 16, 61)), (1.0, (58, 21, 80))],
        [(220, 80, 200), (140, 60, 220), (255, 120, 160)], 700, SEED + 3)
    sky(os.path.join(work, "sky4.png"),
        [(0.0, (8, 5, 32)), (0.5, (22, 11, 52)), (1.0, (46, 20, 72))],
        [(120, 90, 230), (200, 120, 90)], 550, SEED + 4)
    sky(os.path.join(work, "sky5.png"),
        [(0.0, (10, 8, 30)), (0.5, (26, 16, 56)), (1.0, (48, 26, 80))],
        [(120, 100, 220), (180, 90, 240)], 650, SEED + 5, nblobs=36,
        alpha=(45, 95))
    horizon_sky(os.path.join(work, "horizon.png"))
    W, H = ow, oh
    # orb transformation arc: dim in shot 1 -> blazing by shots 5-6
    figure(os.path.join(work, "figure_dim.png"),
           os.path.join(work, "figure_dim_crop.png"), orb_level=0.45)
    figure(os.path.join(work, "figure_mid.png"),
           os.path.join(work, "figure_mid_crop.png"), orb_level=0.7)
    figure(os.path.join(work, "figure_blaze.png"),
           os.path.join(work, "figure_blaze_crop.png"), orb_level=1.0,
           rim_alpha=255)
    # small traveller for shot 3 (looks up at the comet), from the mid orb
    small = Image.open(os.path.join(work, "figure_mid.png"))
    small = small.resize((486, 864), Image.LANCZOS)
    small.save(os.path.join(work, "figure_small.png"), "PNG")
    ignite(os.path.join(work, "ignite.png"))
    rings(os.path.join(work, "rings.png"))
    burst(os.path.join(work, "burst.png"))
    constellation(os.path.join(work, "constellation.png"))
    bridge(os.path.join(work, "bridge.png"))
    streak(os.path.join(work, "streak.png"))
    # text overlays
    text_png(os.path.join(work, "title.png"), "ASTRAL AGE",
             font(SERIF_B, 118), 14)
    text_png(os.path.join(work, "subtitle.png"),
             "A NEW AGE SPACE MAGIC FANTASY", font(SANS, 34), 6,
             fill=(217, 200, 255, 255))
    text_png(os.path.join(work, "cap_gate.png"), "THE GATE AWAKENS",
             font(SANS_B, 46), 6)
    text_png(os.path.join(work, "cap_sky.png"), "THE SKY IS CALLING",
             font(SANS_B, 46), 6)
    text_png(os.path.join(work, "cap_bridge.png"), "THE BRIDGE OF LIGHT",
             font(SANS_B, 46), 6)
    text_png(os.path.join(work, "cap_magic.png"), "STAR MAGIC",
             font(SERIF_B, 92), 10)
    text_png(os.path.join(work, "pilot.png"), "PILOT \u2014 EPISODE ONE",
             font(SANS_B, 48), 6)
    text_png(os.path.join(work, "journey.png"), "THE JOURNEY BEGINS",
             font(SANS, 38), 6, fill=(255, 220, 150, 255))
    print("assets done")


def build_segments(work):
    f = os.path.join
    # --- shot 1: traveller under the stars; the orb IGNITES mid-gesture
    fc = ("[0:v]" + seg_filter_zoom(1188, 2112, True) + "[base];"
          "[1:v]format=rgba,fade=t=in:st=0.8:d=2:alpha=1[fig];"
          "[2:v]format=rgba,fade=t=in:st=3:d=2:alpha=1[ign];"
          "[3:v]format=rgba,fade=t=in:st=2:d=2:alpha=1[title];"
          "[4:v]format=rgba,fade=t=in:st=2.5:d=2:alpha=1[sub];"
          "[base][fig]overlay=0:0[ov1];"
          "[ov1][ign]overlay=0:0[ov2];"
          "[ov2][title]overlay=0:280[ov3];"
          "[ov3][sub]overlay=0:520[v1];"
          "[v1]fade=t=in:st=0:d=0.5,fade=t=out:st=9.5:d=0.5,"
          "format=yuv420p[vout]")
    render_segment(work, 1,
                   [f(work, "sky1.png"), f(work, "figure_dim.png"),
                    f(work, "ignite.png"), f(work, "title.png"),
                    f(work, "subtitle.png")],
                   fc, f(work, "seg1.mp4"))
    # --- shot 2: the portal / gate awakens
    fc = ("[0:v]" + seg_filter_zoom(1188, 2112, True) + "[base];"
          "[1:v]crop=w='1080-n*0.6':h='1080-n*0.6':"
          "x='(in_w-out_w)/2':y='(in_h-out_h)/2',scale=1080:1080,"
          "setsar=1[ring];"
          "[2:v]format=rgba,fade=t=in:st=0.5:d=1.5:alpha=1[fig];"
          "[3:v]format=rgba,fade=t=in:st=4:d=2:alpha=1[cap];"
          "[base][ring]overlay=0:420[ov1];"
          "[ov1][fig]overlay=0:0[ov2];"
          "[ov2][cap]overlay=0:1660[v1];"
          "[v1]fade=t=in:st=0:d=0.5,fade=t=out:st=9.5:d=0.5,"
          "format=yuv420p[vout]")
    render_segment(work, 2,
                   [f(work, "sky2.png"), f(work, "rings.png"),
                    f(work, "figure_mid.png"), f(work, "cap_gate.png")],
                   fc, f(work, "seg2.mp4"))
    # --- shot 3: traveller looks up as a bright comet splits the sky;
    # the orb flares in response. No empty-sky still.
    fc = ("[0:v]" + seg_filter_zoom(1188, 2112, False) + "[base];"
          "[1:v]format=rgba,fade=t=in:st=0.5:d=0.8:alpha=1,"
          "fade=t=out:st=8.5:d=1:alpha=1[streak];"
          "[2:v]format=rgba,fade=t=in:st=0.5:d=1.5:alpha=1[fig];"
          "[3:v]format=rgba,scale=260:260,fade=t=in:st=5:d=1.5:alpha=1[flare];"
          "[4:v]format=rgba,fade=t=in:st=4:d=2:alpha=1[cap];"
          "[base][streak]overlay='-900+180*t':'260+20*t'[ov1];"
          "[ov1][fig]overlay=297:1000[ov2];"
          "[ov2][flare]overlay=491:1273[ov3];"
          "[ov3][cap]overlay=0:1660[v1];"
          "[v1]fade=t=in:st=0:d=0.5,fade=t=out:st=9.5:d=0.5,"
          "format=yuv420p[vout]")
    render_segment(work, 3,
                   [f(work, "sky3.png"), f(work, "streak.png"),
                    f(work, "figure_small.png"), f(work, "burst.png"),
                    f(work, "cap_sky.png")],
                   fc, f(work, "seg3.mp4"))
    # --- shot 4: the traveller crosses the bridge of light
    fc = ("[0:v]" + seg_filter_zoom(1188, 2112, True) + "[base];"
          "[1:v]format=rgba[br];"
          "[2:v]format=rgba[fig];"
          "[3:v]format=rgba,fade=t=in:st=4:d=2:alpha=1[cap];"
          "[base][br]overlay=0:0[ov1];"
          "[ov1][fig]overlay='-200+130*t':560[ov2];"
          "[ov2][cap]overlay=0:1660[v1];"
          "[v1]fade=t=in:st=0:d=0.5,fade=t=out:st=9.5:d=0.5,"
          "format=yuv420p[vout]")
    render_segment(work, 4,
                   [f(work, "sky4.png"), f(work, "bridge.png"),
                    f(work, "figure_mid_crop.png"), f(work, "cap_bridge.png")],
                   fc, f(work, "seg4.mp4"))
    # --- shot 5: star-magic burst + constellation
    fc = ("[0:v]" + seg_filter_zoom(1188, 2112, True) + "[base];"
          "[1:v]format=rgba,fade=t=in:st=0.5:d=1.5:alpha=1[fig];"
          "[2:v]scale=w='400+60*t':h='400+60*t':eval=frame[burst];"
          "[3:v]format=rgba,fade=t=in:st=0.8:d=2.5:alpha=1[cons];"
          "[4:v]format=rgba,fade=t=in:st=4.5:d=2:alpha=1[cap];"
          "[base][fig]overlay=0:0[ov1];"
          "[ov1][burst]overlay='(1080-w)/2':'(560-h)/2'[ov2];"
          "[ov2][cons]overlay=0:0[ov3];"
          "[ov3][cap]overlay=0:1660[v1];"
          "[v1]eq=brightness=0.06:contrast=1.08,"
          "fade=t=in:st=0:d=0.5,fade=t=out:st=9.5:d=0.5,"
          "format=yuv420p[vout]")
    render_segment(work, 5,
                   [f(work, "sky5.png"), f(work, "figure_blaze.png"),
                    f(work, "burst.png"), f(work, "constellation.png"),
                    f(work, "cap_magic.png")],
                   fc, f(work, "seg5.mp4"))
    # --- shot 6: dawn horizon, traveller remembered, titles return
    fc = ("[0:v]" + seg_filter_zoom(1188, 2112, True) + "[base];"
          "[1:v]format=rgba,fade=t=in:st=0.8:d=2:alpha=1[fig];"
          "[2:v]format=rgba,fade=t=in:st=2:d=2:alpha=1[title];"
          "[3:v]format=rgba,fade=t=in:st=3.5:d=2:alpha=1[pilot];"
          "[4:v]format=rgba,fade=t=in:st=4.5:d=2:alpha=1[jrn];"
          "[base][fig]overlay=0:0[ov1];"
          "[ov1][title]overlay=0:280[ov2];"
          "[ov2][pilot]overlay=0:520[ov3];"
          "[ov3][jrn]overlay=0:1700[v1];"
          "[v1]fade=t=in:st=0:d=0.5,fade=t=out:st=9.5:d=0.5,"
          "format=yuv420p[vout]")
    render_segment(work, 6,
                   [f(work, "horizon.png"), f(work, "figure_blaze.png"),
                    f(work, "title.png"), f(work, "pilot.png"),
                    f(work, "journey.png")],
                   fc, f(work, "seg6.mp4"))


def build_audio_video(work, out_dir):
    """Concat the 6 segments and mix the synthesized score in one encode."""
    f = os.path.join
    cmd = FFMPEG.copy()
    for i in range(1, 7):
        cmd += ["-i", f(work, "seg%d.mp4" % i)]
    # audio sources: 5 pad sines, 6 chimes, 1 wind
    pad_freqs = [110.0, 164.81, 220.0, 261.63, 329.63]
    pad_vols = [0.16, 0.12, 0.10, 0.08, 0.07]
    for fr in pad_freqs:
        cmd += ["-f", "lavfi", "-t", str(DUR),
                "-i", "sine=frequency=%.2f:sample_rate=44100" % fr]
    chimes = [(0, 1046.50), (10, 1318.51), (20, 1046.50),
              (30, 1318.51), (40, 1046.50), (50, 1567.98)]
    for _, fr in chimes:
        cmd += ["-f", "lavfi", "-t", "3",
                "-i", "sine=frequency=%.2f:sample_rate=44100" % fr]
    cmd += ["-f", "lavfi", "-t", str(DUR),
            "-i", "anoisesrc=color=pink:duration=60:seed=7394"]
    n_vid = 6
    fc = "[0:v][1:v][2:v][3:v][4:v][5:v]concat=n=6:v=1:a=0[v];"
    # pad voices -> stereo, amix
    pad_idx = []
    for k, vol in enumerate(pad_vols):
        i = n_vid + k
        fc += ("[%d:a]aresample=44100,aformat=channel_layouts=stereo,volume=%.2f[p%d];"
               % (i, vol, k))
        pad_idx.append("[p%d]" % k)
    fc += "".join(pad_idx) + "amix=inputs=5:normalize=0,"
    fc += "tremolo=f=0.1:d=0.4,volume=0.6[pad];"
    # chimes: afade out + adelay
    ch_idx = []
    for k, (delay, _) in enumerate(chimes):
        i = n_vid + 5 + k
        fc += ("[%d:a]aresample=44100,aformat=channel_layouts=stereo,afade=t=out:st=0:d=2.8,"
               "adelay=%d:all=1,volume=0.12[c%d];"
               % (i, delay * 1000, k))
        ch_idx.append("[c%d]" % k)
    fc += "".join(ch_idx) + "amix=inputs=6:normalize=0[ch];"
    wi = n_vid + 5 + 6
    fc += ("[%d:a]aresample=44100,aformat=channel_layouts=stereo,lowpass=f=300,volume=0.05"
           "[wind];" % wi)
    fc += ("[pad][ch][wind]amix=inputs=3:normalize=0,volume=0.9,"
           "alimiter=limit=0.9[aout]")
    out = f(out_dir, "video.mp4")
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[aout]",
            "-t", str(DUR), "-c:v", "libx264", "-preset", "medium",
            "-crf", "23", "-threads", "1", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-video_track_timescale", "24000",
            "-c:a", "aac", "-b:a", "128k", "-map_metadata", "-1",
            "-movflags", "+faststart", out]
    run(cmd)
    print("video done:", out)


def build_keyframes(out_dir):
    """The exact commands from RULES.txt, run via bash in the out dir."""
    script = (
        'D=$(ffprobe -v error -show_entries format=duration '
        '-of csv=p=0 video.mp4)\n'
        'for i in 0 1 2 3 4 5 6 7; do\n'
        '  T=$(awk -v i=$i -v d="$D" '
        '\'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }\')\n'
        '  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 '
        '    -vf "scale=248:441:force_original_aspect_ratio=decrease,'
        'pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png\n'
        'done\n'
        'ffmpeg -v error -y -i still-%d.png '
        '-vf "tile=4x2:padding=4:color=black" -frames:v 1 -q:v 3 '
        'keyframes.jpg\n'
    )
    r = subprocess.run(["bash", "-c", script], cwd=out_dir,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, file=sys.stderr)
        print(r.stderr, file=sys.stderr)
        sys.exit(1)
    for i in range(8):
        os.remove(os.path.join(out_dir, "still-%d.png" % i))
    print("keyframes done")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--work-dir", default=None)
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = args.out_dir or here
    os.makedirs(out_dir, exist_ok=True)
    if args.work_dir:
        work = args.work_dir
        os.makedirs(work, exist_ok=True)
        tmp = None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="astral-age-")
        work = tmp.name
    try:
        build_assets(work)
        build_segments(work)
        build_audio_video(work, out_dir)
        build_keyframes(out_dir)
    finally:
        if tmp is not None:
            tmp.cleanup()
    print("DONE", os.path.join(out_dir, "video.mp4"),
          os.path.join(out_dir, "keyframes.jpg"))


if __name__ == "__main__":
    main()
