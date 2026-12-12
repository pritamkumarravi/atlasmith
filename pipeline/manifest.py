"""Write one trek x style into the studio's web/data/manifest.json (run after export.py):

  python pipeline/manifest.py --trek <slug> --style <name>

Trek fields come from treks/<slug>.yaml; distance_km is the matched route's length (route.py), measured
on the OSM path geometry. Render images are the ones export.py wrote to web/img/. The hero trek
(site_extras) keeps its existing render entry and images; only its trek fields are refreshed.
"""
import json

from PIL import Image

from common import BUILD, E, N, REGION, ROOT, S, STYLE, TREK, W

MANIFEST = ROOT / "web" / "data" / "manifest.json"
WEB = ROOT / "web"


def img(name):
    p = WEB / "img" / name
    w, h = Image.open(p).size
    return {"src": f"img/{name}", "w": w, "h": h}


def main():
    m = json.loads(MANIFEST.read_text())
    rt = json.loads((BUILD / "route.json").read_text())
    pre = f"{REGION}_{STYLE}"
    trek = {
        "id": REGION, "name": TREK["name"], "region": TREK["region"],
        "route": TREK["route"].get("description", ""),
        "distance_km": rt["km"],
        # "Mapped trail": the length of the route as mapped in OSM, not an official trek length
        "distance_note": " ".join(filter(None, [
            f"Mapped trail: {rt['km']} km. {TREK['route']['label']}.",
            TREK["route"].get("note"),
            f"{rt['gap_km']} km of it bridges gaps in the OSM paths." if rt["gap_km"] >= 0.05 else None])),  # metre-scale snaps are noise
        "label_notes": [n for n in [TREK.get("labels", {}).get("feature", {}).get("note")] if n],
        "bbox": [round(v, 4) for v in (S, W, N, E)],
        "thumb": img(f"{pre}_thumb.webp"),
    }
    old = next((t for t in m["treks"] if t["id"] == REGION), None)
    if old:
        old.update(trek)
    else:
        m["treks"].append(trek)

    have = next((r for r in m["renders"] if r["trek"] == REGION and r["style"] == STYLE), None)
    if have and TREK.get("site_extras"):
        print(f"manifest: kept the hero render entry for {REGION} x {STYLE}")
    else:
        ref = next(r for r in m["renders"] if r.get("cartouche"))      # same page layout for every trek
        cart = json.loads(json.dumps(ref["cartouche"]))
        cart["title"]["default"] = TREK["cartouche"]["title"]
        cart["subtitle"]["default"] = TREK["cartouche"]["subtitle"]
        cart["date"]["default"] = ""
        render = {
            "trek": REGION, "style": STYLE,
            "preview": img(f"{pre}_page.webp"), "before": img(f"{pre}_before.webp"),
            "blank": img(f"{pre}_blank.webp"), "print_blank": img(f"{pre}_print_blank.webp"),
            "tee_blank": img(f"{pre}_tee_blank.webp"),
            "full_res": None,            # print files are published per release; none for this trek yet
            "page": ref["page"], "cartouche": cart,
        }
        if have:
            have.clear()
            have.update(render)
        else:
            m["renders"].append(render)
    MANIFEST.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n")
    print(f"manifest: {REGION} x {STYLE}, {rt['km']} km")


if __name__ == "__main__":
    main()
