"""Step 1: fetch OSM (one Overpass query, cached) and the Copernicus GLO-30 DEM clipped to the bbox.

  python pipeline/fetch.py --trek <slug> [--force]

Runs on the laptop. Every Overpass response is cached in data/<id>/overpass/<query hash>.json and
reused, so re-running is a no-op (pass --force to refetch). Out, in data/<id>/:
  osm.json         the map features (trails, water, peaks, passes, camps, places, park boundary)
  boundaries.json  any international boundary or disputed line inside the bbox (should be empty)
  dem.tif          Copernicus GLO-30 elevation, clipped to the bbox (several 1 deg tiles merged if needed)
"""
import hashlib
import json
import math
import os
import sys

import requests

# Identifying User-Agent for Overpass / the OSM API. The contact address is read from the shell,
# never stored in the repo:  export ATLASMITH_CONTACT="you@example.com"
_CONTACT = os.environ.get("ATLASMITH_CONTACT", "").strip()
UA = "atlasmith-hackathon/0.1" + (f" ({_CONTACT})" if _CONTACT else "")

from common import S, W, N, E, DATA as OUT
OUT.mkdir(parents=True, exist_ok=True)
CACHE = OUT / "overpass"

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

# International boundaries and lines of control: nothing of the kind may appear on a page, so any
# trek whose box contains one is cropped or rejected (see assess.py).
BOUNDARY_QUERY = f"""
[out:json][timeout:60];
(
  way["boundary"="administrative"]["admin_level"="2"]({S},{W},{N},{E});
  way["boundary"="disputed"]({S},{W},{N},{E});
  way["disputed"="yes"]["boundary"]({S},{W},{N},{E});
  relation["boundary"="disputed"]({S},{W},{N},{E});
);
out geom({S},{W},{N},{E});
"""


def dem_url(lat, lon):
    t = f"Copernicus_DSM_COG_10_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM"
    return f"https://copernicus-dem-30m.s3.amazonaws.com/{t}/{t}.tif"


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


def overpass(query, label, force=False):
    """POST one query, one mirror at a time; every response is cached by the query's hash."""
    CACHE.mkdir(exist_ok=True)
    cached = CACHE / f"{hashlib.sha1(query.encode()).hexdigest()[:12]}.json"
    if cached.exists() and not force:
        print(f"{label}: cached {cached.relative_to(OUT.parent.parent)}")
        return json.loads(cached.read_text())
    if not _CONTACT:
        raise SystemExit("set ATLASMITH_CONTACT in the shell first: Overpass asks clients to identify themselves")
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": query}, timeout=(10, 90), headers={"User-Agent": UA})
            r.raise_for_status()
            data = r.json()
            print(f"{label}: from {url}")
            cached.write_text(json.dumps(data, indent=1))
            return data
        except Exception as e:
            print(f"{label}: {url} failed: {e}")
    return None


def scrub(data):
    """Drop personal contact tags (email, phone) that some OSM elements carry; the map never uses them,
    and the repo keeps no email addresses."""
    for el in data.get("elements", []):
        t = el.get("tags")
        if t:
            for k in [k for k in t if k in ("email", "phone", "mobile", "fax") or k.startswith("contact:")]:
                del t[k]
    return data


def fetch_osm(force=False):
    path = OUT / "osm.json"
    if path.exists() and not force:
        print(f"osm: cached {path}")
        return
    data = overpass(QUERY, "osm", force)
    if data is None:
        print("osm: all Overpass endpoints failed, falling back to the OSM main API /map call")
        data = fetch_osm_api()
    path.write_text(json.dumps(scrub(data), indent=1))
    kinds = {}
    for el in data["elements"]:
        kinds[el["type"]] = kinds.get(el["type"], 0) + 1
    print(f"osm: {len(data['elements'])} elements {kinds} -> {path}")


def fetch_boundaries(force=False):
    path = OUT / "boundaries.json"
    if path.exists() and not force:
        print(f"boundaries: cached {path}")
        return
    data = overpass(BOUNDARY_QUERY, "boundaries", force)
    if data is None:
        raise SystemExit("boundaries: every Overpass mirror failed; the trek cannot be cleared without this check")
    path.write_text(json.dumps(scrub(data), indent=1))
    print(f"boundaries: {len(data['elements'])} international or disputed boundary elements in the bbox")


def fetch_dem(force=False):
    import rasterio
    from rasterio.merge import merge
    from rasterio.windows import from_bounds

    path = OUT / "dem.tif"
    if path.exists() and not force:
        print(f"dem: cached {path}")
        return
    os.environ["AWS_NO_SIGN_REQUEST"] = "YES"
    pad = 0.01  # a little margin so hillshade edges are clean
    tiles = [(la, lo) for la in range(math.floor(S - pad), math.floor(N + pad) + 1)
             for lo in range(math.floor(W - pad), math.floor(E + pad) + 1)]
    if len(tiles) == 1:
        with rasterio.open("/vsicurl/" + dem_url(*tiles[0])) as src:
            win = from_bounds(W - pad, S - pad, E + pad, N + pad, src.transform)
            win = win.round_offsets().round_lengths()
            arr = src.read(1, window=win)
            prof = src.profile.copy()
            prof.update(driver="GTiff", height=arr.shape[0], width=arr.shape[1],
                        transform=src.window_transform(win), tiled=False,
                        compress="deflate", blockxsize=None, blockysize=None)
            prof.pop("blockxsize"); prof.pop("blockysize")
    else:
        srcs = [rasterio.open("/vsicurl/" + dem_url(*t)) for t in tiles]
        mos, tr = merge(srcs, bounds=(W - pad, S - pad, E + pad, N + pad))
        arr = mos[0]
        prof = srcs[0].profile.copy()
        prof.update(driver="GTiff", height=arr.shape[0], width=arr.shape[1], transform=tr, tiled=False,
                    compress="deflate", blockxsize=None, blockysize=None)
        prof.pop("blockxsize"); prof.pop("blockysize")
        for s_ in srcs:
            s_.close()
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr, 1)
    print(f"dem: {arr.shape} min={arr.min():.0f} max={arr.max():.0f} -> {path}")


if __name__ == "__main__":
    force = "--force" in sys.argv
    fetch_osm(force)
    fetch_boundaries(force)
    if "--osm-only" not in sys.argv:
        fetch_dem(force)
