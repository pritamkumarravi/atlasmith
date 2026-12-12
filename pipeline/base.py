"""Step 2: deterministic base map from OSM + DEM.

Outputs (build/<trek id>/):
  layers/hillshade.png         L, 0..255 (multiply-ready, 255 = flat light)
  layers/mask_{forest,meadow,rock,snow,water}.png   L, 0/255
  layers/{contours,rivers,trails,boundary}.png      RGBA line art (preview styling)
  geom.json                    projected vector geometry at MAP_W scale (composite redraws strokes)
  anchors.json                 peaks / camps / places / DEM maxima, in px
  base.png                     plain cartographic preview of all the above
"""
import json

import contourpy
import numpy as np
import rasterio
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

import route
from common import (BUILD, DATA, E, LAYERS, M_PER_PX, MAP_H, MAP_W, N, S, TREK, W,
                    to_lonlat, to_px)

LAYERS.mkdir(parents=True, exist_ok=True)

# --- elevation-band land cover (approximate; no land-cover data used) -------
LC = TREK.get("landcover", {})
TREELINE = LC.get("treeline", 3350)   # m, birch/fir limit (3350 around Ghangaria)
ROCKLINE = LC.get("rockline", 4300)   # m, alpine meadow gives way to scree
SNOWLINE = LC.get("snowline", 4900)   # m
STEEP = 38        # deg, steeper than this reads as rock

CONTOUR_STEP = 100
CONTOUR_INDEX = 500


# ---------------------------------------------------------------------------
def load_dem():
    with rasterio.open(DATA / "dem.tif") as src:
        z = src.read(1).astype("float32")
        inv = ~src.transform
    ys, xs = np.mgrid[0:MAP_H, 0:MAP_W].astype("float32")
    lon, lat = to_lonlat(xs + 0.5, ys + 0.5)
    col, row = inv * (lon, lat)
    zp = ndimage.map_coordinates(z, [row - 0.5, col - 0.5], order=3, mode="nearest")
    return ndimage.gaussian_filter(zp, 2.0)


def hillshade(z, az=315, alt=40, exag=1.6):
    dy, dx = np.gradient(z * exag, M_PER_PX)
    slope = np.arctan(np.hypot(dx, dy))
    aspect = np.arctan2(-dx, dy)
    azr, altr = np.radians(360 - az + 90), np.radians(alt)
    hs = np.sin(altr) * np.cos(slope) + np.cos(altr) * np.sin(slope) * np.cos(azr - aspect)
    return np.clip(hs, 0, 1), np.degrees(np.arctan(np.hypot(*np.gradient(z, M_PER_PX))))


def smooth_mask(m, sigma=6):
    return ndimage.gaussian_filter(m.astype("float32"), sigma) > 0.5


def save_mask(m, name):
    Image.fromarray((m * 255).astype("uint8")).save(LAYERS / f"mask_{name}.png")


# --- OSM --------------------------------------------------------------------
def pts(geom):
    return [to_px(p["lon"], p["lat"]) for p in geom if p]


def parse_osm():
    data = json.loads((DATA / "osm.json").read_text())
    g = {"trails": [], "rivers": [], "streams": [], "water": [], "glacier": [], "boundary": []}
    nodes = []
    for el in data["elements"]:
        t = el.get("tags", {})
        if el["type"] == "node":
            kind = t.get("natural") or t.get("tourism") or t.get("place")
            x, y = to_px(el["lon"], el["lat"])
            nodes.append({"kind": kind, "name": t.get("name:en") or t.get("name"),
                          "ele": t.get("ele"), "x": x, "y": y, "src": "osm"})
        elif el["type"] == "way":
            line = pts(el.get("geometry", []))
            rec = {"pts": line, "name": t.get("name:en") or t.get("name"), "tags": t}
            if "highway" in t:
                g["trails"].append(rec)
            elif t.get("waterway") == "river":
                g["rivers"].append(rec)
            elif t.get("waterway") == "stream":
                g["streams"].append(rec)
            elif t.get("natural") == "water":
                g["water"].append(rec)
            elif t.get("natural") == "glacier":
                g["glacier"].append(rec)
            elif t.get("boundary") == "national_park":
                g["boundary"].append(rec)
        elif el["type"] == "relation" and t.get("boundary") == "national_park":
            for m in el.get("members", []):
                if m.get("type") == "way" and m.get("geometry"):
                    g["boundary"].append({"pts": pts(m["geometry"]),
                                          "name": t.get("name"), "tags": {"role": m.get("role")}})
    return g, nodes


def dem_maxima(z, n=14, radius_m=1500, min_ele=TREK.get("dem_peaks", {}).get("min_ele", 4300)):
    f = 8
    zc = z[::f, ::f]
    size = int(2 * radius_m / (M_PER_PX * f)) | 1
    peak = (zc == ndimage.maximum_filter(zc, size=size)) & (zc > min_ele)
    edge = size // 2
    peak[:edge // 2, :] = peak[-edge // 2:, :] = peak[:, :edge // 2] = peak[:, -edge // 2:] = False
    ys, xs = np.nonzero(peak)
    order = np.argsort(-zc[ys, xs])[:n]
    return [{"kind": "dem_peak", "name": None, "ele": int(zc[ys[i], xs[i]]),
             "x": float(xs[i] * f), "y": float(ys[i] * f), "src": "dem"} for i in order]


# --- drawing helpers --------------------------------------------------------
def draw_lines(img, lines, fill, width, dash=None):
    d = ImageDraw.Draw(img)
    for line in lines:
        if len(line) < 2:
            continue
        if not dash:
            d.line(line, fill=fill, width=width, joint="curve")
            continue
        on, off = dash
        acc, draw = 0.0, True
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            seg = np.hypot(x1 - x0, y1 - y0)
            t = 0.0
            while t < seg:
                step = min((on if draw else off) - acc, seg - t)
                if draw:
                    a, b = t / seg, (t + step) / seg
                    d.line([(x0 + (x1 - x0) * a, y0 + (y1 - y0) * a),
                            (x0 + (x1 - x0) * b, y0 + (y1 - y0) * b)], fill=fill, width=width)
                t += step
                acc += step
                if acc >= (on if draw else off):
                    acc, draw = 0.0, not draw


def contour_lines(z):
    f = 2
    zc = ndimage.gaussian_filter(z[::f, ::f], 3)
    gen = contourpy.contour_generator(z=zc)
    out = []
    for lvl in range(int(zc.min() // CONTOUR_STEP + 1) * CONTOUR_STEP, int(zc.max()), CONTOUR_STEP):
        for seg in gen.lines(lvl):
            if len(seg) > 8:
                out.append({"ele": lvl, "index": lvl % CONTOUR_INDEX == 0,
                            "pts": [(float(x * f), float(y * f)) for x, y in seg]})
    return out


# ---------------------------------------------------------------------------
def main():
    print(f"canvas {MAP_W}x{MAP_H}, {M_PER_PX:.2f} m/px")
    z = load_dem()
    hs, slope = hillshade(z)
    print(f"dem {z.min():.0f}..{z.max():.0f} m")
    Image.fromarray((hs * 255).astype("uint8")).save(LAYERS / "hillshade.png")
    np.save(BUILD / "dem_px.npy", z.astype("float32"))

    g, nodes = parse_osm()
    print({k: len(v) for k, v in g.items()}, f"nodes={len(nodes)}")

    # water mask: lakes + buffered rivers/streams
    water = Image.new("L", (MAP_W, MAP_H), 0)
    dw = ImageDraw.Draw(water)
    for w in g["water"]:
        if len(w["pts"]) > 2:
            dw.polygon(w["pts"], fill=255)
    draw_lines(water, [r["pts"] for r in g["rivers"]], 255, 22)
    draw_lines(water, [r["pts"] for r in g["streams"]], 255, 7)
    water_m = np.array(water) > 0

    glacier = Image.new("L", (MAP_W, MAP_H), 0)
    dg = ImageDraw.Draw(glacier)
    for w in g["glacier"]:
        if len(w["pts"]) > 2:
            dg.polygon(w["pts"], fill=255)
    glacier_m = np.array(glacier) > 0

    snow = smooth_mask((z > SNOWLINE) | glacier_m) & ~water_m
    rock = smooth_mask(((z > ROCKLINE) | ((slope > STEEP) & (z > TREELINE - 200)))) & ~snow & ~water_m
    forest = smooth_mask(z <= TREELINE) & ~rock & ~snow & ~water_m
    meadow = ~(forest | rock | snow | water_m)
    for m, name in [(forest, "forest"), (meadow, "meadow"), (rock, "rock"), (snow, "snow"), (water_m, "water")]:
        save_mask(m, name)
        print(f"mask {name}: {m.mean() * 100:.1f}%")

    contours = contour_lines(z)
    anchors = [n for n in nodes if n["kind"]] + dem_maxima(z)

    rt = route.match()
    print(f"route: {rt['km']} km ({rt['trail_km']} km on OSM paths, {rt['gap_km']} km of gaps), "
          f"{len(rt['way_ids'])} ways, snaps {rt['snaps']}")
    (BUILD / "route.json").write_text(json.dumps(rt))
    geom = {"size": [MAP_W, MAP_H], "bbox": [S, W, N, E], "m_per_px": M_PER_PX,
            "route": [[to_px(lon, lat) for lon, lat in ln] for ln in rt["lines"]],
            "contours": contours,
            **{k: [{"pts": v["pts"], "name": v["name"],
                    "kind": v["tags"].get("highway") or v["tags"].get("waterway") or v["tags"].get("role")}
                   for v in g[k]] for k in g}}
    (BUILD / "geom.json").write_text(json.dumps(geom))
    (BUILD / "anchors.json").write_text(json.dumps(anchors, indent=1))

    # --- line layers (preview styling) ---
    def layer():
        return Image.new("RGBA", (MAP_W, MAP_H), (0, 0, 0, 0))

    L_cont = layer()
    draw_lines(L_cont, [c["pts"] for c in contours if not c["index"]], (120, 85, 50, 150), 2)
    draw_lines(L_cont, [c["pts"] for c in contours if c["index"]], (110, 75, 40, 220), 4)
    L_riv = layer()
    draw_lines(L_riv, [r["pts"] for r in g["streams"]], (60, 110, 150, 255), 4)
    draw_lines(L_riv, [r["pts"] for r in g["rivers"]], (50, 100, 145, 255), 9)
    L_trail = layer()
    draw_lines(L_trail, [t["pts"] for t in g["trails"]], (150, 30, 25, 255), 7, dash=(28, 12))
    L_bnd = layer()
    draw_lines(L_bnd, [b["pts"] for b in g["boundary"]], (40, 110, 60, 230), 6, dash=(40, 14))
    for im, name in [(L_cont, "contours"), (L_riv, "rivers"), (L_trail, "trails"), (L_bnd, "boundary")]:
        im.save(LAYERS / f"{name}.png")

    # --- preview base ---
    pal = {"forest": (168, 184, 132), "meadow": (214, 214, 160), "rock": (196, 180, 160),
           "snow": (245, 245, 240), "water": (150, 185, 205)}
    rgb = np.zeros((MAP_H, MAP_W, 3), "float32")
    for name, col in pal.items():
        rgb[np.array(Image.open(LAYERS / f"mask_{name}.png")) > 0] = col
    rgb *= (0.45 + 0.55 * hs)[..., None]
    base = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8")).convert("RGBA")
    for im in (L_cont, L_riv, L_bnd, L_trail):
        base.alpha_composite(im)
    d = ImageDraw.Draw(base)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Georgia.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    for a in anchors:
        r = 10
        col = (90, 40, 20) if a["src"] == "osm" else (60, 60, 60)
        d.ellipse([a["x"] - r, a["y"] - r, a["x"] + r, a["y"] + r], fill=col)
        label = a["name"] or (f"{a['ele']} m" if a["ele"] else "")
        if label:
            d.text((a["x"] + 14, a["y"] - 18), str(label), fill=(30, 20, 10), font=font)
    base.convert("RGB").save(BUILD / "base.png")
    base.convert("RGB").resize((MAP_W // 4, MAP_H // 4), Image.LANCZOS).save(BUILD / "base_preview.png")
    print("wrote", BUILD / "base.png")


if __name__ == "__main__":
    main()
