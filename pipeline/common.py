"""Shared region config and the map projection (local equirectangular, fine at 20 km scale)."""
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGION = "vof"
S, W, N, E = 30.60, 79.52, 30.78, 79.70
DATA = ROOT / "data" / REGION
BUILD = ROOT / "build" / REGION
LAYERS = BUILD / "layers"
ASSETS = ROOT / "assets"

LAT0 = (S + N) / 2
KX = math.cos(math.radians(LAT0))
MAP_W = 3600                                   # working canvas width in px
MAP_H = round(MAP_W * (N - S) / ((E - W) * KX))
M_PER_PX = (E - W) * KX * 111_320 / MAP_W


def to_px(lon, lat):
    return ((lon - W) / (E - W) * MAP_W, (N - lat) / (N - S) * MAP_H)


def to_lonlat(x, y):
    return (W + x / MAP_W * (E - W), N - y / MAP_H * (N - S))
