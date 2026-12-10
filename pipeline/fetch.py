"""Step 1: fetch OSM (one Overpass query, cached) and the Copernicus GLO-30 DEM clipped to the bbox.

Runs on the laptop. Re-running is a no-op if the caches exist (pass --force to refetch).
"""
import json
import os
import sys

import requests

# Identifying User-Agent for Overpass / the OSM API. The contact address is read from the shell,
# never stored in the repo:  export ATLASMITH_CONTACT="you@example.com"
_CONTACT = os.environ.get("ATLASMITH_CONTACT", "").strip()
UA = "atlasmith-hackathon/0.1" + (f" ({_CONTACT})" if _CONTACT else "")

from common import S, W, N, E, DATA as OUT  # bbox widened south to include Govindghat (trek start)
OUT.mkdir(parents=True, exist_ok=True)

OVERPASS = [  # tried in order, one at a time (no parallel hits on public servers)
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
QUERY = f"""
[out:json][timeout:60];
(
  way["highway"~"path|track|footway|steps"]({S},{W},{N},{E});
  way["natural"="water"]({S},{W},{N},{E});
  way["natural"="glacier"]({S},{W},{N},{E});
  way["waterway"~"river|stream"]({S},{W},{N},{E});
  node["natural"~"peak|saddle"]({S},{W},{N},{E});
  node["tourism"~"camp_site|alpine_hut|viewpoint"]({S},{W},{N},{E});
  node["place"~"village|hamlet|locality"]({S},{W},{N},{E});
  way["boundary"="national_park"]({S},{W},{N},{E});
  relation["boundary"="national_park"]({S},{W},{N},{E});
);
out geom;
"""

DEM_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_N30_00_E079_00_DEM/Copernicus_DSM_COG_10_N30_00_E079_00_DEM.tif"
)


def _keep(t, kind):
    """Same tag filter as the Overpass QUERY."""
    if kind == "node":
        return (t.get("natural") in ("peak", "saddle")
                or t.get("tourism") in ("camp_site", "alpine_hut", "viewpoint")
                or t.get("place") in ("village", "hamlet", "locality"))
    if kind == "way":
        return (t.get("highway") in ("path", "track", "footway", "steps")
                or t.get("natural") in ("water", "glacier")
                or t.get("waterway") in ("river", "stream")
                or t.get("boundary") == "national_park")
    return t.get("boundary") == "national_park"


def _parse_osm_xml(xml):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)
    nodes, ways, rels = {}, {}, {}
    for el in root:
        tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
        i = int(el.get("id", 0))
        if el.tag == "node":
            nodes[i] = {"type": "node", "id": i, "lat": float(el.get("lat")),
                        "lon": float(el.get("lon")), "tags": tags}
        elif el.tag == "way":
            ways[i] = {"type": "way", "id": i, "tags": tags,
                       "nds": [int(n.get("ref")) for n in el.findall("nd")]}
        elif el.tag == "relation":
            rels[i] = {"type": "relation", "id": i, "tags": tags,
                       "members": [{"type": m.get("type"), "ref": int(m.get("ref")),
                                    "role": m.get("role")} for m in el.findall("member")]}
    return nodes, ways, rels


def fetch_osm_api():
    """Fallback when every Overpass mirror is down: the OSM API /map call (bbox < 0.25 deg^2),
    converted to the same JSON shape as Overpass `out geom`. Park relations are fetched in full."""
    api = "https://api.openstreetmap.org/api/0.6"
    hdr = {"User-Agent": UA}
    r = requests.get(f"{api}/map", params={"bbox": f"{W},{S},{E},{N}"}, headers=hdr, timeout=120)
    r.raise_for_status()
    nodes, ways, rels = _parse_osm_xml(r.content)
    for rid, rel in list(rels.items()):
        if _keep(rel["tags"], "relation"):
            rf = requests.get(f"{api}/relation/{rid}/full", headers=hdr, timeout=120)
            rf.raise_for_status()
            n2, w2, r2 = _parse_osm_xml(rf.content)
            nodes.update(n2); ways.update(w2); rels.update(r2)

    def geom(w):
        return [{"lat": nodes[n]["lat"], "lon": nodes[n]["lon"]} if n in nodes else None for n in w["nds"]]

    els = []
    for n in nodes.values():
        if n["tags"] and _keep(n["tags"], "node"):
            els.append(n)
    for w in ways.values():
        if _keep(w["tags"], "way"):
            els.append({"type": "way", "id": w["id"], "tags": w["tags"], "geometry": geom(w)})
    for rel in rels.values():
        if _keep(rel["tags"], "relation"):
            mem = []
            for m in rel["members"]:
                m2 = dict(m)
                if m["type"] == "way" and m["ref"] in ways:
                    m2["geometry"] = geom(ways[m["ref"]])
                mem.append(m2)
            els.append({"type": "relation", "id": rel["id"], "tags": rel["tags"], "members": mem})
    return {"generator": "osm-api-0.6 /map (converted)", "elements": els}


def fetch_osm(force=False):
    path = OUT / "osm.json"
    if path.exists() and not force:
        print(f"osm: cached {path}")
        return
    data = None
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": QUERY}, timeout=(10, 90),
                              headers={"User-Agent": UA})
            r.raise_for_status()
            data = r.json()
            print(f"osm: from {url}")
            break
        except Exception as e:
            print(f"osm: {url} failed: {e}")
    if data is None:
        print("osm: all Overpass endpoints failed, falling back to the OSM main API /map call")
        data = fetch_osm_api()
    path.write_text(json.dumps(data, indent=1))
    kinds = {}
    for el in data["elements"]:
        kinds[el["type"]] = kinds.get(el["type"], 0) + 1
    print(f"osm: {len(data['elements'])} elements {kinds} -> {path}")


def fetch_dem(force=False):
    import rasterio
    from rasterio.windows import from_bounds

    path = OUT / "dem.tif"
    if path.exists() and not force:
        print(f"dem: cached {path}")
        return
    os.environ["AWS_NO_SIGN_REQUEST"] = "YES"
    pad = 0.01  # a little margin so hillshade edges are clean
    with rasterio.open("/vsicurl/" + DEM_URL) as src:
        win = from_bounds(W - pad, S - pad, E + pad, N + pad, src.transform)
        win = win.round_offsets().round_lengths()
        arr = src.read(1, window=win)
        prof = src.profile.copy()
        prof.update(driver="GTiff", height=arr.shape[0], width=arr.shape[1],
                    transform=src.window_transform(win), tiled=False,
                    compress="deflate", blockxsize=None, blockysize=None)
        prof.pop("blockxsize"); prof.pop("blockysize")
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr, 1)
    print(f"dem: {arr.shape} min={arr.min():.0f} max={arr.max():.0f} -> {path}")


if __name__ == "__main__":
    force = "--force" in sys.argv
    fetch_osm(force)
    fetch_dem(force)
