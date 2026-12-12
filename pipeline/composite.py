"""Step 4: deterministic atlas page from the base layers (step 2) and the frozen asset pack (step 3).

Everything is drawn at final page resolution (4500 x 5400 = 15 x 18 in at 300 DPI) so every
stroke is >= 5 px for print-on-demand. Same inputs always give the same page (fixed RNG seed).

  python pipeline/composite.py --trek <slug> --style <name> [--placeholders]

Trek text, labels and route come from treks/<slug>.yaml; the art comes from styles/<name>/.
If an asset PNG is missing there, a plain code-drawn placeholder is used and a warning is printed.

Out, in build/<trek id>/<style>/:
  atlas.png            RGBA, opaque paper inside the outer rule, transparent outside (poster page)
  atlas_art.png        tee artwork, no parchment fill
  atlas_blank.png, atlas_art_blank.png   the same two with the cartouche text left blank (the site
                       sets the buyer's own title there)
  labels.tsv           every drawn label against its OSM tag (also copied to treks/<slug>.labels.tsv)
  --placeholders: atlas_code_only.png, the same page with code-drawn stand-in art only
"""
import json
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage

from base import draw_lines
from common import (ASSETS, DATA, LAYERS, M_PER_PX, MAP_H, MAP_W, PAGES, ROOT, TREK, TREK_SLUG,
                    to_px)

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

# Every label is drawn verbatim from its OSM name tag, except the clear spelling typos listed in the
# trek's YAML (labels.overrides). Each override is logged in labels.tsv next to the original OSM tag.
LAB = TREK.get("labels", {})
SHOW = set(LAB.get("show", ["towns", "summits", "lakes", "rivers"]))
OVERRIDES = LAB.get("overrides") or {}
SKIP_NAMES = set(LAB.get("skip") or [])
TOWNS = set(LAB.get("towns") or [])
# OSM name -> river it belongs to (one label per river, on its longest way; the text is that way's tag)
RIVER_LABELS = LAB.get("rivers") or {}
FEATURE = LAB.get("feature")             # one large italic name over the landscape, optional
TRAILS = TREK.get("trails", "all")       # all: every OSM path drawn as the route; route: the matched route only


def font(kind, size):
    f = {"rm": "IMFeENrm28P.ttf", "it": "IMFeENit28P.ttf", "sc": "IMFeENsc28P.ttf"}[kind]
    return ImageFont.truetype(str(FONTS / f), size)


def P(x, y):
    """base-map px -> map-layer px"""
    return x * S, y * S


# --- assets -------------------------------------------------------------------
MISSING = []
FORCE_PLACEHOLDERS = False   # --placeholders: code-drawn stand-ins only, for the before/after comparison


def asset(name):
    p = ASSETS / f"{name}.png"
    if p.exists() and not FORCE_PLACEHOLDERS:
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


def darken(im, k):
    """multiply RGB toward ink (alpha untouched), for pale icons on mid-tone ground"""
    a = np.asarray(im).astype("float32")
    a[..., :3] = a[..., :3] * k + np.array(INK, "float32") * (1 - k) * 0.35
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"), "RGBA")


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


def trail_lines(geom):
    return [t["pts"] for t in geom["trails"]] if TRAILS == "all" else geom["route"]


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
    tr = scaled(trail_lines(geom))
    draw_lines(lay, tr, PAPER + (255,), 17)
    draw_lines(lay, tr, TRAIL + (255,), 10, dash=(34, 14))
    m.alpha_composite(lay)


def place_icons(m, anchors, geom):
    rng = np.random.default_rng(RNG_SEED)
    tree = fit(asset("icon_tree"), w=72)
    peak = darken(fit(asset("icon_peak"), w=300), 0.72)
    camp = fit(asset("icon_camp"), w=170)

    # keep-out: water and trails (so trees never sit on a stroke)
    keep = Image.new("L", m.size, 0)
    draw_lines(keep, scaled(trail_lines(geom)), 255, 90)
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


class Placer:
    """Greedy label placement: try candidate positions in order, keep the first that does not
    overlap anything already placed (boxes per 120 px strip, so rotated text stays tight)."""

    def __init__(self, m, pad=12):
        self.m, self.pad, self.boxes, self.log = m, pad, [], []

    def _boxes(self, im, x0, y0):
        a = np.asarray(im.split()[3])
        out = []
        for sx in range(0, a.shape[1], 120):
            col = a[:, sx:sx + 120]
            ys = np.nonzero(col.max(1))[0]
            xs = np.nonzero(col.max(0))[0]
            if len(ys):
                out.append((x0 + sx + xs[0], y0 + ys[0], x0 + sx + xs[-1], y0 + ys[-1]))
        return out

    def free(self, boxes):
        p = self.pad
        for a in boxes:
            if a[0] < 0 or a[1] < 0 or a[2] > MW or a[3] > MH:
                return False
            for b in self.boxes:
                if a[0] < b[2] + p and b[0] < a[2] + p and a[1] < b[3] + p and b[1] < a[3] + p:
                    return False
        return True

    def block(self, x0, y0, x1, y1):
        self.boxes.append((x0, y0, x1, y1))

    def place(self, im, cands, label, src, force=False):
        """cands: [(x, y, anchor, angle)]; src: (osm tag, osm element, note)"""
        for x, y, anchor, angle in cands:
            r = im.rotate(angle, resample=Image.BICUBIC, expand=True) if angle else im
            ox = {"l": 0, "m": r.width / 2, "r": r.width}[anchor[0]]
            oy = {"t": 0, "m": r.height / 2, "b": r.height}[anchor[1]]
            x0, y0 = int(x - ox), int(y - oy)
            bx = self._boxes(r, x0, y0)
            if force or self.free(bx):
                self.m.alpha_composite(r, (x0, y0))
                self.boxes += bx
                self.log.append((label, *src, "drawn"))
                return True
        self.log.append((label, *src, "DROPPED (collision)"))
        return False


def osm_names():
    """name tag -> 'type/id key=value' for the verification table"""
    data = json.loads((DATA / "osm.json").read_text())
    out = {}
    for el in data["elements"]:
        t = el.get("tags", {})
        if "name" in t:
            kind = next((f"{k}={t[k]}" for k in ("place", "natural", "waterway", "tourism", "boundary") if k in t), "")
            out.setdefault(t["name"], f"{el['type']}/{el['id']} {kind}")
    for el in data["elements"]:      # names drawn from name:en, e.g. Indrahar Pass (name=Indrahar Jot)
        t = el.get("tags", {})
        if "name:en" in t and t["name:en"] not in out:
            kind = next((f"{k}={t[k]}" for k in ("place", "natural", "waterway", "tourism", "boundary") if k in t), "")
            out[t["name:en"]] = f"{el['type']}/{el['id']} {kind} name={t.get('name', '')}"
    return out


def label_map(m, anchors, geom):
    f_town, f_peak, f_water = font("sc", 74), font("it", 58), font("it", 62)
    L = Placer(m)
    tags = osm_names()
    # the title scroll sits over the top of the map: no label may hide under it
    c = fit(asset("cartouche"), w=1900)
    L.block(PAGE_W // 2 - c.width // 2 - MX, 0, PAGE_W // 2 + c.width // 2 - MX, OUTER + 70 + c.height - MY)

    def src(orig):
        note = f"override of OSM tag '{orig}'" if orig in OVERRIDES else "verbatim"
        return (orig, tags.get(orig, "NOT IN OSM"), note)

    def disp(orig):
        return OVERRIDES.get(orig, orig)

    # 1. the feature name, e.g. the valley: name taken from the national park boundary
    #    (OSM name "Valley of Flowers National Park")
    if FEATURE and "feature" in SHOW:
        vx, vy = P(*to_px(*FEATURE["lonlat"]))
        if FEATURE.get("source") == "park":
            orig = next((b["name"] for b in geom["boundary"] if b["name"]), None)
            note = "shortened from the park boundary name"
        else:
            orig, note = FEATURE.get("osm_name", FEATURE["text"]), "feature name"
        shown = " ".join(FEATURE["text"].split())
        L.place(text_img(FEATURE["text"], font("it", 120), fill=(96, 48, 70), spacing=1, halo_w=9),
                [(vx, vy, "mm", FEATURE.get("angle", 0))], shown,
                (orig, tags.get(orig, "NOT IN OSM"), note), force=True)

    # symbols first, so labels avoid them
    towns, summits = [], []
    for a in anchors:
        name = a["name"]
        if not name or name in SKIP_NAMES:
            continue
        x, y = P(a["x"], a["y"])
        if a["kind"] in ("village", "hamlet") and name in TOWNS:
            r = 16
            ImageDraw.Draw(m).ellipse([x - r, y - r, x + r, y + r], fill=INK, outline=PAPER, width=5)
            L.block(x - r, y - r, x + r, y + r)
            towns.append((name, x, y))
        elif a["kind"] in ("peak", "saddle"):          # named summits and passes only; no bare DEM heights
            if a["kind"] == "saddle":
                d = ImageDraw.Draw(m)
                d.arc([x - 34, y - 26, x - 2, y + 26], 270, 90, fill=INK, width=7)
                d.arc([x + 2, y - 26, x + 34, y + 26], 90, 270, fill=INK, width=7)
                L.block(x - 34, y - 26, x + 34, y + 26)
            summits.append((name, a["ele"], x, y))

    def around(x, y, d=34):
        return [(x + d, y, "lm", 0), (x - d, y, "rm", 0), (x, y - d, "mb", 0), (x, y + d, "mt", 0),
                (x + d, y - d, "lb", 0), (x - d, y - d, "rb", 0), (x + d, y + d, "lt", 0), (x - d, y + d, "rt", 0)]

    # 2. towns  3. named summits and passes  4. lakes  5. rivers  (names beat everything below them)
    for name, x, y in towns:
        L.place(text_img(disp(name), f_town), around(x, y), disp(name), src(name))
    def ele_m(ele):          # OSM ele is metres; some tags carry the unit too ("4175 m", "5080m")
        import re
        g = re.match(r"\s*(\d+(?:\.\d+)?)", str(ele or ""))
        return f"{g.group(1)} m" if g else None

    for name, ele, x, y in (summits if "summits" in SHOW else []):
        txt = f"{disp(name)}  {ele_m(ele)}" if ele_m(ele) else disp(name)
        L.place(text_img(txt, f_peak), around(x, y, 46), txt, src(name))
    for w in (geom["water"] if "lakes" in SHOW else []):
        if w["name"] and w["name"] not in SKIP_NAMES and len(w["pts"]) > 2:
            xs, ys = zip(*scaled([w["pts"]])[0])
            cy = sum(ys) / len(ys)
            cands = [(max(xs) + 24, cy, "lm", 0), (min(xs) - 24, cy, "rm", 0),
                     (sum(xs) / len(xs), min(ys) - 20, "mb", 0), (sum(xs) / len(xs), max(ys) + 20, "mt", 0)]
            L.place(text_img(disp(w["name"]), f_water, fill=WATER_INK), cands, disp(w["name"]), src(w["name"]))
    best = {}
    for r in (geom["rivers"] + geom["streams"] if "rivers" in SHOW else []):
        key = RIVER_LABELS.get(r["name"])
        if key:
            ln = scaled([r["pts"]])[0]
            length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(ln, ln[1:]))
            if length > best.get(key, (0,))[0]:
                best[key] = (length, ln, r["name"])
    for key, (length, ln, name) in best.items():
        cands = []
        for frac in (0.42, 0.3, 0.55, 0.2, 0.68):
            (x, y), ang = along(ln, frac)
            cands += [(x, y - 34, "mm", ang), (x, y + 34, "mm", ang)]
        L.place(text_img(disp(name), f_water, fill=WATER_INK), cands, disp(name), src(name))

    used = {row[1] for row in L.log}
    for orig, new in OVERRIDES.items():
        if orig not in used:
            L.log.append((new, orig, tags.get(orig, "NOT IN OSM"), f"override of OSM tag '{orig}'",
                          "not drawn (label carried by another way of the same feature)"))
    print("\nlabel verification (drawn text vs OSM name tag):")
    print(f"  {'drawn':24s} {'OSM tag':32s} {'OSM element':36s} {'note':40s} status")
    for row in L.log:
        print("  {:24s} {:32s} {:36s} {:40s} {}".format(*row))
    tsv = "drawn\tosm_tag\tosm_element\tnote\tstatus\n" + "".join("\t".join(map(str, r)) + "\n" for r in L.log)
    (PAGES / "labels.tsv").write_text(tsv)
    (ROOT / "treks" / f"{TREK_SLUG}.labels.tsv").write_text(tsv)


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
    nx, ny = int((E - W) / 0.01 + 1e-6), int((N - S_) / 0.01 + 1e-6)   # whole 0.01 deg steps that fit
    for i in range(0, max(nx, ny) + 1):
        x = MX + (i * 0.01) / (E - W) * MW
        y = MY + (i * 0.01) / (N - S_) * MH
        fill = INK if i % 2 == 0 else PAPER
        if i < nx:
            x1 = MX + ((i + 1) * 0.01) / (E - W) * MW
            for yy in (MY - 30, MY + MH + 10):
                d.rectangle([x, yy, x1, yy + 20], fill=fill)
        if i < ny:
            y1 = MY + ((i + 1) * 0.01) / (N - S_) * MH
            for xx in (MX - 30, MX + MW + 10):
                d.rectangle([xx, y, xx + 20, y1], fill=fill)
    if border is not None:
        b = border.resize((PAGE_W - 2 * OUTER, PAGE_H - 2 * OUTER), Image.LANCZOS)
        page.alpha_composite(b, (OUTER, OUTER))


def cartouche(page, text=True):
    c = fit(asset("cartouche"), w=1900)
    cx, top = PAGE_W // 2, OUTER + 70
    page.alpha_composite(c, (cx - c.width // 2, top))
    if not text:            # blank scroll: the site draws the buyer's own title here
        return
    cy = top + c.height // 2
    title = TREK["cartouche"]["title"]
    size = 200
    while font("sc", size).getlength(title) > c.width * 0.66:
        size -= 4
    put(page, text_img(title, font("sc", size), halo=None), cx, cy - 55, anchor="mm")
    sub = TREK["cartouche"]["subtitle"]
    size = 66
    while font("it", size).getlength(sub) > c.width * 0.62:
        size -= 2
    put(page, text_img(sub, font("it", size), halo=None), cx, cy + 85, anchor="mm")


def band_strip(page):
    """Tee only: a hard-edged parchment plate behind the scale, legend and attribution, so they stay
    readable on any shirt colour. Fill is sampled from the Klein cartouche scroll; outline matches its ink."""
    c = np.asarray(asset("cartouche"))
    h, w = c.shape[:2]
    core = c[h // 3: 2 * h // 3, w // 3: 2 * w // 3]
    fill = tuple(int(v) for v in np.median(core[core[..., 3] == 255][:, :3], axis=0))
    x0, x1 = MX + 440, MX + MW - 440
    y0, y1 = BAND_Y + 58, BAND_Y + 400
    d = ImageDraw.Draw(page)
    d.rounded_rectangle([x0, y0, x1, y1], 28, fill=fill + (255,), outline=INK + (255,), width=8)
    d.rounded_rectangle([x0 + 16, y0 + 16, x1 - 16, y1 - 16], 18, outline=INK + (255,), width=3)


def bottom_band(page, park=True):
    d = ImageDraw.Draw(page)
    y = BAND_Y + 150
    # scale bar, 0-1-2-3 km
    px_per_km = 1000 / (M_PER_PX / S)
    unit = 1 if 3 * px_per_km <= 800 else 0.5      # small maps: 0.5 km steps so the bar clears the legend
    step = px_per_km * unit
    x0 = MX + 520
    for k in range(3):
        d.rectangle([x0 + k * step, y, x0 + (k + 1) * step, y + 26],
                    fill=INK if k % 2 == 0 else PAPER, outline=INK, width=6)
    f = font("it", 52)
    for k in range(4):
        v = k * unit
        num = f"{v:g}"
        put(page, text_img(num + (" km" if k == 3 else ""), f, halo=None), x0 + k * step, y + 70, anchor="mm")
    # legend
    lx = MX + 1340
    items = [("Trek route", "trail"), ("National park boundary", "park"), ("River", "river"),
             ("Contour, 200 m", "contour")]
    if not park:
        items = [i for i in items if i[1] != "park"]
    for i, (txt, kind) in enumerate(items):
        ix, iy = lx + (i % 2) * 720, y - 20 + (i // 2) * 100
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
    nx, ny = MX + MW - 560, y + 100
    d.polygon([(nx, ny - 120), (nx + 42, ny + 60), (nx, ny + 28)], fill=INK)
    d.polygon([(nx, ny - 120), (nx - 42, ny + 60), (nx, ny + 28)], fill=PAPER, outline=INK, width=6)
    put(page, text_img("N", font("sc", 72), halo=None), nx, ny - 160, anchor="mm")
    # attribution, hardcoded on every page
    put(page, text_img(ATTRIBUTION, font("it", 50), halo=None), PAGE_W // 2, PAGE_H - OUTER - 200, anchor="mm")


def main():
    from common import BUILD
    PAGES.mkdir(parents=True, exist_ok=True)
    geom = json.loads((BUILD / "geom.json").read_text())
    anchors = json.loads((BUILD / "anchors.json").read_text())
    park = bool(geom["boundary"])

    m = paint_landcover()
    draw_strokes(m, geom)
    place_icons(m, anchors, geom)
    label_map(m, anchors, geom)

    def build(bg, strip=False, text=True):
        page = bg
        page.alpha_composite(m, (MX, MY))
        frame(page)
        cartouche(page, text)
        if strip:
            band_strip(page)
        bottom_band(page, park)
        return page

    # parchment page (poster) and the same artwork with no parchment fill (tee)
    page = build(page_background())
    if FORCE_PLACEHOLDERS:
        # same seed, layout and geometry; only the art differs. Used for the site's before/after slider.
        out = PAGES / "atlas_code_only.png"
        page.save(out, dpi=(300, 300))
        print("code-drawn stand-ins for:", ", ".join(sorted(set(MISSING))))
        print("wrote", out)
        return
    clear = lambda: Image.new("RGBA", (PAGE_W, PAGE_H), (0, 0, 0, 0))
    build(clear(), strip=True).save(PAGES / "atlas_art.png", dpi=(300, 300))
    build(page_background(), text=False).save(PAGES / "atlas_blank.png", dpi=(300, 300))
    build(clear(), strip=True, text=False).save(PAGES / "atlas_art_blank.png", dpi=(300, 300))

    out = PAGES / "atlas.png"
    page.save(out, dpi=(300, 300))
    page.convert("RGB").resize((PAGE_W // 5, PAGE_H // 5), Image.LANCZOS).save(PAGES / "atlas_preview.png")
    if MISSING:
        print("WARNING placeholders used for:", ", ".join(sorted(set(MISSING))))
    print("wrote", out)


if __name__ == "__main__":
    import sys
    FORCE_PLACEHOLDERS = "--placeholders" in sys.argv
    main()
