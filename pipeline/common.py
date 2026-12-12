"""Shared trek config, art style and the map projection (local equirectangular, fine at 20 km scale).

Every step takes the same two options, read here so each module sees one trek and one style:
  --trek <slug>    treks/<slug>.yaml   (default valley-of-flowers)
  --style <name>   styles/<name>/      (default klein), the frozen art assets
"""
import math
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _arg(name, default):
    for i, a in enumerate(sys.argv):
        if a == f"--{name}" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if a.startswith(f"--{name}="):
            return a.split("=", 1)[1]
    return os.environ.get(f"ATLASMITH_{name.upper()}", default)


def load_trek(slug):
    return yaml.safe_load((ROOT / "treks" / f"{slug}.yaml").read_text())


TREK_SLUG = _arg("trek", "valley-of-flowers")
STYLE = _arg("style", "klein")
TREK = load_trek(TREK_SLUG)
REGION = TREK["id"]

MAP_W = 3600                                   # working canvas width in px
# The page layout (composite.py) is built for one map aspect: height / width = 1 / cos(30.69 deg),
# which is the Valley of Flowers box. Other treks are widened to it around their centre (fit_page).
PAGE_ASPECT = 1 / math.cos(math.radians(30.69))


def fit_bbox(s, w, n, e):
    lat0 = (s + n) / 2
    kx = math.cos(math.radians(lat0))
    h, wd = n - s, e - w
    if h / (wd * kx) > PAGE_ASPECT:
        wd = h / (PAGE_ASPECT * kx)
    else:
        h = PAGE_ASPECT * wd * kx
    cy, cx = (s + n) / 2, (w + e) / 2
    return cy - h / 2, cx - wd / 2, cy + h / 2, cx + wd / 2


S, W, N, E = TREK["bbox"]
if TREK.get("fit_page", True):
    S, W, N, E = fit_bbox(S, W, N, E)

DATA = ROOT / "data" / REGION
BUILD = ROOT / "build" / REGION
LAYERS = BUILD / "layers"
ASSETS = ROOT / "styles" / STYLE
PAGES = BUILD / STYLE                          # composite output for this trek x style

LAT0 = (S + N) / 2
KX = math.cos(math.radians(LAT0))
MAP_H = round(MAP_W * (N - S) / ((E - W) * KX))
M_PER_PX = (E - W) * KX * 111_320 / MAP_W


def to_px(lon, lat):
    return ((lon - W) / (E - W) * MAP_W, (N - lat) / (N - S) * MAP_H)


def to_lonlat(x, y):
    return (W + x / MAP_W * (E - W), N - y / MAP_H * (N - S))
