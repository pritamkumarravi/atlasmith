"""Step 4: deterministic atlas page from the base layers (step 2) and the frozen asset pack (step 3).

Everything is drawn at final page resolution (4500 x 5400 = 15 x 18 in at 300 DPI) so every
stroke is >= 5 px for print-on-demand. Same inputs always give the same page (fixed RNG seed).

If an asset PNG is missing from assets/, a plain code-drawn placeholder is used and a warning
is printed, so the pipeline runs end to end before the Klein pack is frozen.

Out: build/vof/atlas.png (RGBA, opaque paper inside the outer rule, transparent outside)
"""
import json
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage

from base import draw_lines
from common import ASSETS, BUILD, LAYERS, M_PER_PX, MAP_H, MAP_W, ROOT, to_px

RNG_SEED = 7
PAGE_W, PAGE_H = 4500, 5400
OUTER = 150                       # outer rule inset; everything outside is transparent on the tee
MW = 3450                         # map frame width on the page
S = MW / MAP_W                    # base-map px -> page px
MH = round(MAP_H * S)
MX, MY = (PAGE_W - MW) // 2, 700  # map frame origin
BAND_Y = MY + MH                  # bottom band (scale, legend, compass, attribution)

PAPER = (238, 227, 200)
INK = (72, 50, 32)
WATER_INK = (58, 98, 130)
TRAIL = (164, 38, 28)
PARK = (66, 108, 58)
SNOW = (247, 244, 236)

FONTS = ROOT / "fonts"
ATTRIBUTION = "© OpenStreetMap contributors  ·  Elevation: Copernicus DEM GLO-30  ·  Not for navigation"

# OSM spellings -> display names (a short hand-written list, as the spec allows)
ALIAS = {"Bhyudar": "Bhyundar", "Pandukeshar": "Pandukeshwar", "Bhiundar Ganga": "Bhyundar Ganga",
         "Bhlundhar Ganga": "Bhyundar Ganga"}
SKIP_NAMES = {"Will Pulna", "Lokpāl", "Kajila", "Ghangharia Camping Ground"}
TOWNS = {"Govindghat", "Ghangaria", "Pulna", "Bhyundar", "Pandukeshwar"}
RIVER_LABELS = {"Alaknanda", "Bhyundar Ganga", "Laxman Ganga", "Pushpawati"}
VALLEY = {"lonlat": (79.617, 30.734), "angle": 14}   # the meadow upstream of Ghangaria


def font(kind, size):
    f = {"rm": "IMFeENrm28P.ttf", "it": "IMFeENit28P.ttf", "sc": "IMFeENsc28P.ttf"}[kind]
    return ImageFont.truetype(str(FONTS / f), size)


def P(x, y):
    """base-map px -> map-layer px"""
    return x * S, y * S


# --- assets -------------------------------------------------------------------
MISSING = []


def asset(name):
    p = ASSETS / f"{name}.png"
    if p.exists():
        return Image.open(p).convert("RGBA")
    MISSING.append(name)
    return placeholder(name)


def placeholder(name, n=512):
    rng = np.random.default_rng(len(name) * 977)  # deterministic per asset
    if name.startswith("tex_"):
        base = {"tex_meadow": (212, 210, 150), "tex_forest": (150, 166, 112),
                "tex_rock": (196, 180, 156), "tex_water": (164, 192, 204)}[name]
        im = Image.new("RGBA", (n, n), base + (255,))
        d = ImageDraw.Draw(im)
        dark = tuple(int(c * 0.78) for c in base) + (255,)
        if name == "tex_meadow":
            for _ in range(900):
                x, y = rng.integers(0, n, 2)
                col = [(190, 120, 150), (150, 120, 190), (220, 190, 90), dark[:3]][rng.integers(0, 4)]
                d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=col + (255,))
        elif name == "tex_forest":
            for _ in range(160):
                x, y = rng.integers(0, n, 2)
                d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=dark, outline=INK + (255,), width=2)
        elif name == "tex_rock":
            for _ in range(260):
                x, y = rng.integers(0, n, 2)
                d.line([x, y, x + 18, y - 12], fill=dark, width=3)
        else:
            for y in range(8, n, 22):
                d.line([0, y, n, y], fill=dark, width=2)
        return im
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if name == "icon_peak":
        d.polygon([(40, 470), (256, 60), (472, 470)], fill=(206, 190, 166, 255), outline=INK, width=14)
        d.polygon([(256, 60), (472, 470), (256, 470)], fill=(150, 126, 100, 255))
        d.polygon([(190, 186), (256, 60), (322, 186), (256, 160)], fill=SNOW + (255,))
        d.line([(40, 470), (256, 60), (472, 470)], fill=INK, width=14)
    elif name == "icon_tree":
        d.rectangle([236, 400, 276, 490], fill=INK)
        d.polygon([(256, 30), (420, 420), (92, 420)], fill=(98, 128, 82, 255), outline=INK, width=14)
    elif name == "icon_camp":
        d.polygon([(60, 450), (256, 90), (452, 450)], fill=(222, 196, 140, 255), outline=INK, width=16)
        d.polygon([(220, 450), (256, 300), (292, 450)], fill=INK)
    elif name == "cartouche":
        im = Image.new("RGBA", (1280, 768), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([90, 200, 1190, 600], 60, fill=(244, 234, 210, 255), outline=INK, width=10)
        d.rounded_rectangle([118, 228, 1162, 572], 44, outline=INK, width=4)
        for cx in (90, 1190):
            d.ellipse([cx - 70, 330, cx + 70, 470], fill=(226, 210, 176, 255), outline=INK, width=8)
    elif name in ("border", "anchor"):
        return None
    return im


TEX_TARGET = {"tex_forest": (122, 146, 96), "tex_meadow": (206, 204, 138),
              "tex_rock": (192, 178, 152), "tex_water": (150, 182, 198)}


def tiled(tex, w, h, tile, target=None):
    """Mirror-tiled texture (hides seams of non-seamless swatches). With target, the swatch's mean
    colour is moved to the land-cover colour so regions stay distinct while keeping Klein's linework."""
    t = tex.convert("RGB").resize((tile, tile), Image.LANCZOS)
    a = np.asarray(t).astype("float32")
    if target is not None:
        a = np.clip(a - a.reshape(-1, 3).mean(0) + np.array(target, "float32"), 0, 255)
    block = np.concatenate([np.concatenate([a, a[:, ::-1]], 1),
                            np.concatenate([a[::-1], a[::-1, ::-1]], 1)], 0)
    reps = (h // block.shape[0] + 1, w // block.shape[1] + 1, 1)
    return np.tile(block, reps)[:h, :w].astype("float32")


def fit(im, w=None, h=None):
    bb = im.getbbox()
    if bb:
        im = im.crop(bb)
    if w and not h:
        h = round(im.height * w / im.width)
    if h and not w:
        w = round(im.width * h / im.height)
    return im.resize((w, h), Image.LANCZOS)


# --- map layers ---------------------------------------------------------------
def load_layer(name, size):
    return np.asarray(Image.open(LAYERS / name).convert("L").resize(size, Image.BILINEAR),
                      dtype="float32") / 255


def paint_landcover():
    size = (MW, MH)
    hs = load_layer("hillshade.png", size)
    rgb = np.empty((MH, MW, 3), "float32")
    rgb[:] = SNOW
    acc = np.zeros((MH, MW), "float32")
    for name, tile in [("forest", 560), ("meadow", 620), ("rock", 640), ("water", 420)]:
        m = ndimage.gaussian_filter(load_layer(f"mask_{name}.png", size), 2.5)
        tex = tiled(asset(f"tex_{name}"), MW, MH, tile, TEX_TARGET[f"tex_{name}"])
        rgb = rgb * (1 - m[..., None]) + tex * m[..., None]
        acc += m
    # wash: pull everything slightly toward paper so it reads as an old printed page
    rgb = rgb * 0.86 + np.array(PAPER, "float32") * 0.14
    # relief: hillshade multiplied on top, warm-tinted shadows
    shade = 0.70 + 0.36 * hs
    tint = np.array([1.0, 0.97, 0.92], "float32")
    rgb = rgb * shade[..., None] * (tint + (1 - tint) * hs[..., None])
    # paper grain
    rng = np.random.default_rng(RNG_SEED)
    grain = ndimage.gaussian_filter(rng.normal(0, 1, (MH, MW)).astype("float32"), 1.2)
    rgb *= (1 + 0.035 * grain)[..., None]
    return Image.fromarray(np.clip(rgb, 0, 255).astype("uint8")).convert("RGBA")


def scaled(lines):
    return [[P(x, y) for x, y in ln] for ln in lines if len(ln) >= 2]


def draw_strokes(m, geom):
    lay = Image.new("RGBA", m.size, (0, 0, 0, 0))
    cont = [c for c in geom["contours"] if c["ele"] % 200 == 0]
    draw_lines(lay, scaled([c["pts"] for c in cont if c["ele"] % 1000]), INK + (70,), 5)
    draw_lines(lay, scaled([c["pts"] for c in cont if c["ele"] % 1000 == 0]), INK + (130,), 7)
    m.alpha_composite(lay)

    lay = Image.new("RGBA", m.size, (0, 0, 0, 0))
    draw_lines(lay, scaled([s["pts"] for s in geom["streams"]]), WATER_INK + (235,), 6)
    draw_lines(lay, scaled([r["pts"] for r in geom["rivers"]]), WATER_INK + (255,), 14)
    d = ImageDraw.Draw(lay)
    for w in geom["water"]:
        if len(w["pts"]) > 2:
            d.polygon(scaled([w["pts"]])[0], outline=WATER_INK + (255,), width=6)
    draw_lines(lay, scaled([b["pts"] for b in geom["boundary"]]), PARK + (210,), 10, dash=(46, 20))
    m.alpha_composite(lay)

    # trail: paper casing, then red dashes
    lay = Image.new("RGBA", m.size, (0, 0, 0, 0))
    tr = scaled([t["pts"] for t in geom["trails"]])
    draw_lines(lay, tr, PAPER + (255,), 17)
    draw_lines(lay, tr, TRAIL + (255,), 10, dash=(34, 14))
    m.alpha_composite(lay)


def place_icons(m, anchors, geom):
    rng = np.random.default_rng(RNG_SEED)
    tree = fit(asset("icon_tree"), w=72)
    peak = fit(asset("icon_peak"), w=300)
    camp = fit(asset("icon_camp"), w=170)

    # keep-out: water and trails (so trees never sit on a stroke)
    keep = Image.new("L", m.size, 0)
    draw_lines(keep, scaled([t["pts"] for t in geom["trails"]]), 255, 90)
    draw_lines(keep, scaled([r["pts"] for r in geom["rivers"] + geom["streams"]]), 255, 70)
    keep = np.asarray(keep) > 0
    forest = load_layer("mask_forest.png", m.size) > 0.5
    forest = ndimage.binary_erosion(forest, iterations=40)
    step = 170
    for gy in range(step // 2, MH, step):
        for gx in range(step // 2, MW, step):
            x = int(gx + rng.integers(-55, 56))
            y = int(gy + rng.integers(-55, 56))
            if 0 <= x < MW and 0 <= y < MH and forest[y, x] and not keep[y, x] and rng.random() < 0.55:
                m.alpha_composite(tree, (x - tree.width // 2, y - tree.height))

    placed = []
    for a in anchors:
        if a["kind"] in ("peak", "dem_peak"):
            x, y = P(a["x"], a["y"])
            if any(math.hypot(x - px, y - py) < 260 for px, py in placed):
                continue
            placed.append((x, y))
            m.alpha_composite(peak, (int(x - peak.width / 2), int(y - peak.height * 0.92)))
        elif a["kind"] == "camp_site":
            x, y = P(a["x"], a["y"])
            m.alpha_composite(camp, (int(x - camp.width / 2 + 60), int(y - camp.height + 40)))
    return placed


# --- labels -------------------------------------------------------------------
def text_img(txt, f, fill=INK, halo=PAPER, halo_w=7, spacing=0):
    if spacing:
        txt = (" " * spacing).join(txt)
    if halo is None:
        halo_w = 0
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), txt, font=f, stroke_width=halo_w)
    im = Image.new("RGBA", (bb[2] - bb[0] + 4, bb[3] - bb[1] + 4), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((2 - bb[0], 2 - bb[1]), txt, font=f, fill=fill + (255,),
                            stroke_width=halo_w, stroke_fill=halo + (255,) if halo else None)
    return im


def put(m, im, x, y, angle=0, anchor="lm"):
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, expand=True)
    ox = {"l": 0, "m": im.width / 2, "r": im.width}[anchor[0]]
    oy = {"t": 0, "m": im.height / 2, "b": im.height}[anchor[1]]
    m.alpha_composite(im, (int(x - ox), int(y - oy)))


def along(line, frac=0.5, win=260):
    """point + text angle (deg, upright) at a fraction of a polyline's length"""
    seg = [math.hypot(x1 - x0, y1 - y0) for (x0, y0), (x1, y1) in zip(line, line[1:])]
    total, target = sum(seg), sum(seg) * frac
    acc = 0
    for i, s in enumerate(seg):
        if acc + s >= target:
            break
        acc += s
    j0 = max(0, i - 6)
    j1 = min(len(line) - 1, i + 7)
    (x0, y0), (x1, y1) = line[j0], line[j1]
    ang = -math.degrees(math.atan2(y1 - y0, x1 - x0))
    if ang > 90:
        ang -= 180
    if ang < -90:
        ang += 180
    return line[i], ang


def label_map(m, anchors, geom):
    f_town, f_peak, f_pass, f_water = font("sc", 74), font("it", 58), font("it", 54), font("it", 62)

    # the valley itself
    vx, vy = P(*to_px(*VALLEY["lonlat"]))
    put(m, text_img("VALLEY  OF  FLOWERS", font("it", 120), fill=(96, 48, 70), spacing=1, halo_w=9),
        vx, vy, angle=VALLEY["angle"], anchor="mm")

    # rivers, once each, along the longest piece
    best = {}
    for r in geom["rivers"] + geom["streams"]:
        name = ALIAS.get(r["name"], r["name"])
        if name in RIVER_LABELS:
            ln = scaled([r["pts"]])[0]
            L = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(ln, ln[1:]))
            if L > best.get(name, (0,))[0]:
                best[name] = (L, ln)
    for name, (L, ln) in best.items():
        (x, y), ang = along(ln, 0.42 if name != "Alaknanda" else 0.3)
        put(m, text_img(name, f_water, fill=WATER_INK, spacing=0), x, y - 34, angle=ang, anchor="mm")

    for w in geom["water"]:
        if w["name"] and len(w["pts"]) > 2:
            xs, ys = zip(*scaled([w["pts"]])[0])
            if max(xs) < MW * 0.8:
                put(m, text_img(w["name"], f_water, fill=WATER_INK), max(xs) + 24, sum(ys) / len(ys))
            else:
                put(m, text_img(w["name"], f_water, fill=WATER_INK), min(xs) - 24, sum(ys) / len(ys), anchor="rm")

    for a in anchors:
        name = ALIAS.get(a["name"], a["name"])
        if name in SKIP_NAMES:
            continue
        x, y = P(a["x"], a["y"])
        right = x < MW * 0.8
        dx, anc = (34, "lm") if right else (-34, "rm")
        if a["kind"] in ("village", "hamlet") and name in TOWNS:
            r = 16
            ImageDraw.Draw(m).ellipse([x - r, y - r, x + r, y + r], fill=INK, outline=PAPER, width=5)
            put(m, text_img(name, f_town), x + dx, y, anchor=anc)
        elif a["kind"] in ("peak", "dem_peak"):
            txt = f"{name}  {a['ele']} m" if name else (f"{a['ele']} m" if a["ele"] else "")
            if txt:
                if x < MW * 0.88:
                    put(m, text_img(txt, f_peak), x, y + 46, anchor="mt")
                else:
                    put(m, text_img(txt, f_peak), x - 70, y + 46, anchor="rt")
        elif a["kind"] == "saddle" and name:
            d = ImageDraw.Draw(m)
            d.arc([x - 34, y - 26, x - 2, y + 26], 270, 90, fill=INK, width=7)
            d.arc([x + 2, y - 26, x + 34, y + 26], 90, 270, fill=INK, width=7)
            txt = f"{name}  {a['ele']} m" if a["ele"] else name
            put(m, text_img(txt, f_pass), x + dx * 1.4, y, anchor=anc)


# --- page furniture -----------------------------------------------------------
def page_background():
    rng = np.random.default_rng(RNG_SEED + 1)
    g = ndimage.gaussian_filter(rng.normal(0, 1, (PAGE_H // 4, PAGE_W // 4)).astype("float32"), 6)
    g = np.asarray(Image.fromarray(g).resize((PAGE_W, PAGE_H), Image.BILINEAR))
    yy, xx = np.mgrid[0:PAGE_H, 0:PAGE_W].astype("float32")
    vign = ((xx / PAGE_W - 0.5) ** 2 + (yy / PAGE_H - 0.5) ** 2) * 0.22
    rgb = np.array(PAPER, "float32") * (1 + 0.12 * g - vign)[..., None]
    page = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8")).convert("RGBA")
    alpha = Image.new("L", page.size, 0)
    ImageDraw.Draw(alpha).rectangle([OUTER, OUTER, PAGE_W - OUTER, PAGE_H - OUTER], fill=255)
    page.putalpha(alpha)
    return page


def frame(page):
    d = ImageDraw.Draw(page)
    border = asset("border")
    if border is None:
        o = OUTER + 6
        d.rectangle([o, o, PAGE_W - o, PAGE_H - o], outline=INK, width=16)
        o += 40
        d.rectangle([o, o, PAGE_W - o, PAGE_H - o], outline=INK, width=6)
    # neatline around the map: thick + thin, with a graduated edge (every 0.01 deg)
    d.rectangle([MX - 34, MY - 34, MX + MW + 34, MY + MH + 34], outline=INK, width=6)
    d.rectangle([MX - 6, MY - 6, MX + MW + 6, MY + MH + 6], outline=INK, width=12)
    from common import E, N, S as S_, W
    for i in range(0, 19):
        x = MX + (i * 0.01) / (E - W) * MW
        y = MY + (i * 0.01) / (N - S_) * MH
        fill = INK if i % 2 == 0 else PAPER
        if i < 18:
            x1 = MX + ((i + 1) * 0.01) / (E - W) * MW
            y1 = MY + ((i + 1) * 0.01) / (N - S_) * MH
            for yy in (MY - 30, MY + MH + 10):
                d.rectangle([x, yy, x1, yy + 20], fill=fill)
            for xx in (MX - 30, MX + MW + 10):
                d.rectangle([xx, y, xx + 20, y1], fill=fill)
    if border is not None:
        b = border.resize((PAGE_W - 2 * OUTER, PAGE_H - 2 * OUTER), Image.LANCZOS)
        page.alpha_composite(b, (OUTER, OUTER))


def cartouche(page):
    c = fit(asset("cartouche"), w=1900)
    cx, top = PAGE_W // 2, OUTER + 70
    page.alpha_composite(c, (cx - c.width // 2, top))
    cy = top + c.height // 2
    size = 200
    while font("sc", size).getlength("Valley of Flowers") > c.width * 0.66:
        size -= 4
    put(page, text_img("Valley of Flowers", font("sc", size), halo=None), cx, cy - 55, anchor="mm")
    sub = "Govindghat · Ghangaria · Bhyundar Valley · Uttarakhand"
    size = 66
    while font("it", size).getlength(sub) > c.width * 0.62:
        size -= 2
    put(page, text_img(sub, font("it", size), halo=None), cx, cy + 85, anchor="mm")


def bottom_band(page):
    d = ImageDraw.Draw(page)
    y = BAND_Y + 150
    # scale bar, 0-1-2-3 km
    px_per_km = 1000 / (M_PER_PX / S)
    x0 = MX + 520
    for k in range(3):
        d.rectangle([x0 + k * px_per_km, y, x0 + (k + 1) * px_per_km, y + 26],
                    fill=INK if k % 2 == 0 else PAPER, outline=INK, width=6)
    f = font("it", 52)
    for k in range(4):
        put(page, text_img(f"{k}" + (" km" if k == 3 else ""), f, halo=None), x0 + k * px_per_km, y + 70, anchor="mm")
    # legend
    lx = MX + 1450
    items = [("Trek route", "trail"), ("National park boundary", "park"), ("River", "river"),
             ("Contour, 200 m", "contour")]
    for i, (txt, kind) in enumerate(items):
        ix, iy = lx + (i % 2) * 760, y - 20 + (i // 2) * 100
        seg = [(ix, iy), (ix + 150, iy)]
        if kind == "trail":
            draw_lines(page, [seg], PAPER + (255,), 17)
            draw_lines(page, [seg], TRAIL + (255,), 10, dash=(34, 14))
        elif kind == "park":
            draw_lines(page, [seg], PARK + (255,), 10, dash=(46, 20))
        elif kind == "river":
            d.line(seg, fill=WATER_INK, width=14)
        else:
            d.line(seg, fill=INK, width=6)
        put(page, text_img(txt, font("it", 54), halo=None), ix + 180, iy)
    # north arrow
    nx, ny = MX + MW - 560, y + 60
    d.polygon([(nx, ny - 120), (nx + 42, ny + 60), (nx, ny + 28)], fill=INK)
    d.polygon([(nx, ny - 120), (nx - 42, ny + 60), (nx, ny + 28)], fill=PAPER, outline=INK, width=6)
    put(page, text_img("N", font("sc", 72), halo=None), nx, ny - 160, anchor="mm")
    # attribution, hardcoded on every page
    put(page, text_img(ATTRIBUTION, font("it", 50), halo=None), PAGE_W // 2, PAGE_H - OUTER - 200, anchor="mm")


def main():
    geom = json.loads((BUILD / "geom.json").read_text())
    anchors = json.loads((BUILD / "anchors.json").read_text())

    m = paint_landcover()
    draw_strokes(m, geom)
    place_icons(m, anchors, geom)
    label_map(m, anchors, geom)

    page = page_background()
    page.alpha_composite(m, (MX, MY))
    frame(page)
    cartouche(page)
    bottom_band(page)

    out = BUILD / "atlas.png"
    page.save(out, dpi=(300, 300))
    page.convert("RGB").resize((PAGE_W // 5, PAGE_H // 5), Image.LANCZOS).save(BUILD / "atlas_preview.png")
    if MISSING:
        print("WARNING placeholders used for:", ", ".join(sorted(set(MISSING))))
    print("wrote", out)


if __name__ == "__main__":
    main()
