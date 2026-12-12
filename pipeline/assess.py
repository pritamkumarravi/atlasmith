"""Shortlist check for a trek, from the cached fetch only (no network):

  python pipeline/assess.py --trek <slug>

Reports route ways, trail continuity, named peaks, lakes and passes, and every international
boundary or line of control whose geometry lies inside the page box. A trek with one is rejected or
cropped: the pages never draw such lines.
"""
import json

import route
from common import DATA, E, N, S, TREK, W


def inside(lon, lat, pad=0.0):
    return S - pad <= lat <= N + pad and W - pad <= lon <= E + pad


def boundary_hits():
    path = DATA / "boundaries.json"
    if not path.exists():
        return None
    hits = []
    for el in json.loads(path.read_text())["elements"]:
        t = el.get("tags", {})
        geoms = [el.get("geometry", [])] + [m.get("geometry", []) for m in el.get("members", [])]
        pts = [p for g in geoms for p in (g or []) if p]
        ins = [p for p in pts if inside(p["lon"], p["lat"])]
        if not pts:      # no geometry came back: Overpass matched it on the box, so count it as inside
            hits.append({"id": f"{el['type']}/{el['id']}", "name": t.get("name:en") or t.get("name"),
                         "boundary": t.get("boundary"), "admin_level": t.get("admin_level"),
                         "points_inside": "unknown (no geometry)", "min_lat_inside": None})
        elif ins:
            hits.append({"id": f"{el['type']}/{el['id']}", "name": t.get("name:en") or t.get("name"),
                         "boundary": t.get("boundary"), "admin_level": t.get("admin_level"),
                         "points_inside": len(ins), "min_lat_inside": min(p["lat"] for p in ins)})
    return hits


def main():
    osm = json.loads((DATA / "osm.json").read_text())
    peaks, lakes, passes, trails = [], [], [], 0
    for el in osm["elements"]:
        t = el.get("tags", {})
        name = t.get("name:en") or t.get("name")
        if el["type"] == "node" and not inside(el["lon"], el["lat"]):
            continue
        if el["type"] == "way" and t.get("highway") in route.TRAIL_KINDS:
            trails += 1
        if not name:
            continue
        if el["type"] == "node" and t.get("natural") == "peak":
            peaks.append(name + (f" {t['ele']}" if t.get("ele") else ""))
        elif el["type"] == "node" and (t.get("natural") == "saddle" or t.get("mountain_pass") == "yes"):
            passes.append(name)
        elif el["type"] == "way" and t.get("natural") == "water":
            lakes.append(name)
    r = route.match() if TREK.get("route") else None
    b = boundary_hits()
    out = {
        "trek": TREK["name"], "page_bbox": [round(v, 4) for v in (S, W, N, E)],
        "trail_ways_in_box": trails,
        "route": None if r is None else {
            "via": TREK["route"]["via"], "km": r["km"], "on_osm_paths_km": r["trail_km"],
            "gap_km": r["gap_km"], "gaps_m": [g[0] for g in r["gaps"]], "route_ways": len(r["way_ids"]),
            "snap_m": r["snaps"],
            "continuity_pct": round(100 * r["trail_km"] / max(r["trail_km"] + r["gap_km"], 1e-9), 1)},
        "named_peaks": sorted(set(peaks)), "named_lakes": sorted(set(lakes)), "named_passes": sorted(set(passes)),
        "international_boundary_or_loc_inside": b,
    }
    print(json.dumps(out, indent=1, ensure_ascii=False))
    (DATA / "assess.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
