# Atlasmith: system design (deadline build)

Turns a trek into an atlas-style keepsake map. Geometry is real (OpenStreetMap + elevation). The image model only paints style-locked art assets. Labels are real fonts. Not for navigation.

## Principles
1. Geometry is never generated. Deterministic code draws it from OSM and DEM.
2. The model runs once per style, not once per map. Assets are frozen and reused.
3. Everything is precomputed. No live endpoint for the submission.
4. One region fully finished (Valley of Flowers) beats two half-done.

## Pipeline (5 scripts, run in order)

| Step | Script | Runs on | In | Out |
|---|---|---|---|---|
| 1 Fetch | `pipeline/fetch.py` | laptop (needs network) | bbox | `data/vof/osm.json`, `data/vof/dem.tif` |
| 2 Base map | `pipeline/base.py` | laptop | step 1 | `build/vof/layers/*.png` (masks), `base.png` |
| 3 Art assets | `modal_app.py` | Modal GPU (Klein) | style prompt + anchor | `assets/*.png` (frozen) |
| 4 Composite | `pipeline/composite.py` | laptop | layers + assets | `build/vof/atlas.png` |
| 5 Export | `pipeline/export.py` | laptop | atlas.png | tee PNG, poster PNG, mockup |

Site: `web/index.html` is a static gallery (before/after, exports, credits). No backend.

## Data
- Region: Valley of Flowers, bbox (S,W,N,E) = 30.68, 79.55, 30.78, 79.68.
- OSM via one Overpass query: `highway=path|track|footway|steps`, `natural=water`, `waterway=river|stream`, `natural=peak|saddle`, `tourism=camp_site|viewpoint`, and the park boundary. Cache the raw JSON in the repo.
- DEM: Copernicus GLO-30 COG tile N30 E079 from the public bucket (`s3://copernicus-dem-30m`, no-sign-request). Verify the exact tile path on first fetch. It is a surface model, so treat it as approximate.
- Extra peak anchors: local maxima of the DEM, named from a short hand-written list.

## Art assets (Klein, generated once)
Anchor style image first, then each asset against it as a reference, plain white background, same seed family. Target set:
`tex_meadow`, `tex_forest`, `tex_rock`, `tex_water`, `icon_peak`, `icon_tree`, `icon_camp`, `border`, `cartouche`.
Cut out with a colour-distance threshold on the white background, then force hard alpha (no semi-transparent edges for print).
Pick the best seed per asset by eye, commit the frozen PNGs.

## Composite rules
- Land-cover regions filled with tiled textures through the layer masks; hillshade multiplied on top for relief.
- Trails drawn as vector strokes. Icons placed at OSM and DEM anchors.
- Labels are real fonts. Never let the model render text.
- Attribution line "© OpenStreetMap contributors" is hardcoded in the composite. Add "Not for navigation".
- No international boundaries or lines of control. Park boundary only.

## Exports
- Tee: transparent PNG-24, 4500x5400, sRGB, hard alpha, no soft shadows.
- Poster: opaque PNG.
- Mockup: tee and poster previews for the demo.

## Fallback
At 18:30, if the composite does not read as an atlas page, switch to the village mascot kit. It reuses the same Klein asset pipeline (step 3) and the cutout step.

## Cut list
Live generation, web endpoint, Great Lakes (only if ahead), Pin Bhaba, SVG tracing, carousel, any new idea.

## Secrets and licence
Modal and Hugging Face tokens stay in Modal secrets and the shell, never in the repo. FLUX 3 Klein is non-commercial, which is fine for the hackathon. Credit OpenStreetMap (ODbL) on every export and in the site footer.
