"""The trek route: matched on OSM path geometry, with its length and how continuous it is.

Rule (treks/<slug>.yaml, route.via): the shortest path over OSM highway=path|track|footway|steps
through the listed points, in order. A point is an OSM name (a place, peak, pass or camp node) or a
[lon, lat] pair; each is snapped to the nearest path node. Ways meet where they share a node.
Where two points are not connected by paths, the gap is reported and bridged with a straight line
(never drawn as trail, but counted, so the distance is honest about it).
"""
import heapq
import json
import math

from common import DATA, TREK

TRAIL_KINDS = ("path", "track", "footway", "steps")
R_EARTH = 6_371_008.8


def hav(a, b):
    (lon1, lat1), (lon2, lat2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


def _key(p):
    return (round(p["lon"], 7), round(p["lat"], 7))


def graph(osm):
    """node (lon, lat) -> {neighbour: (metres, way id)}"""
    g = {}
    for el in osm["elements"]:
        if el["type"] != "way" or el.get("tags", {}).get("highway") not in TRAIL_KINDS:
            continue
        pts = [_key(p) for p in el.get("geometry", []) if p]
        for a, b in zip(pts, pts[1:]):
            d = hav(a, b)
            g.setdefault(a, {})[b] = (d, el["id"])
            g.setdefault(b, {})[a] = (d, el["id"])
    return g


def named_points(osm):
    out = {}
    for el in osm["elements"]:
        t = el.get("tags", {})
        if el["type"] == "node" and "name" in t:
            for k in ("name", "name:en"):
                if k in t:
                    out.setdefault(t[k], (el["lon"], el["lat"]))
    return out


def nearest(g, p):
    best = min(g, key=lambda q: hav(p, q))
    return best, hav(p, best)


def dijkstra(g, a, b):
    dist, prev, pq = {a: 0.0}, {}, [(0.0, a)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == b:
            path = [b]
            while path[-1] != a:
                path.append(prev[path[-1]])
            return path[::-1], d
        if d > dist.get(u, math.inf):
            continue
        for v, (w, _) in g[u].items():
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    return None, dist  # unreachable: return what was reached


def match(osm=None, via=None):
    """-> dict(lines=[[(lon, lat), ...]], km, trail_km, gap_km, gaps, snaps, way_ids)"""
    osm = osm or json.loads((DATA / "osm.json").read_text())
    via = via or TREK["route"]["via"]
    g = graph(osm)
    names = named_points(osm)
    pts, snaps = [], []
    for v in via:
        p = tuple(v) if isinstance(v, list) else names.get(v)
        if p is None:
            raise SystemExit(f"route: no OSM node named {v!r}")
        q, d = nearest(g, p)
        pts.append(q)
        snaps.append((v if isinstance(v, str) else f"{v[0]:.4f},{v[1]:.4f}", round(d)))
    lines, cur, trail_m, gaps, ways = [], [pts[0]], 0.0, [], set()
    for a, b in zip(pts, pts[1:]):
        path, d = dijkstra(g, a, b)
        if path is None:
            reached = d
            c = min(reached, key=lambda q: hav(q, b))           # closest reachable node to b
            path2, d2 = dijkstra(g, a, c)
            # the part of b's component nearest to the reached set
            comp_b, stack = {b}, [b]
            while stack:
                u = stack.pop()
                for v in g[u]:
                    if v not in comp_b:
                        comp_b.add(v)
                        stack.append(v)
            e = min(comp_b, key=lambda q: hav(q, c))
            path3, d3 = dijkstra(g, e, b)
            gap = hav(c, e)
            gaps.append((round(gap), c, e))
            cur += path2[1:]
            lines.append(cur)
            cur = path3
            trail_m += d2 + d3
        else:
            cur += path[1:]
            trail_m += d
        for u, v in zip(cur, cur[1:]):
            if v in g.get(u, {}):
                ways.add(g[u][v][1])
    lines.append(cur)
    for ln in lines:
        for u, v in zip(ln, ln[1:]):
            if v in g.get(u, {}):
                ways.add(g[u][v][1])
    gap_m = sum(x[0] for x in gaps)
    return {"lines": [[list(p) for p in ln] for ln in lines], "km": round((trail_m + gap_m) / 1000, 1),
            "trail_km": round(trail_m / 1000, 2), "gap_km": round(gap_m / 1000, 2),
            "gaps": [(m, list(c), list(e)) for m, c, e in gaps], "snaps": snaps, "way_ids": sorted(ways)}


if __name__ == "__main__":
    r = match()
    print(json.dumps({k: v for k, v in r.items() if k != "lines"}, indent=1))
