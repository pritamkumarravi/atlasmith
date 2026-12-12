# Atlasmith: Valley of Flowers

Live site: https://atlasmith-iota.vercel.app · Print-ready files: https://github.com/pritamkumarravi/atlasmith/releases/tag/v1.0

Atlasmith turns a trek into a hand-drawn, atlas-style keepsake map that is ready to print on a tee or a poster.
The demo region is the Valley of Flowers in Uttarakhand: the trail from Govindghat through Pulna and
Ghangaria into the valley, with the Hemkund spur.

It is a keepsake, not a navigation tool.

![Valley of Flowers atlas page](web/img/after.webp)

## How it is built

Image models draw beautiful but wrong geography, and navigation maps are accurate but plain. Atlasmith splits the work:

- **Geometry is drawn by code, never generated.** Trails, rivers, lakes, passes and the national park boundary
  come from OpenStreetMap. Hillshade and contours come from the Copernicus GLO-30 elevation model. Python draws
  all of it, so the same inputs always give the same page.
- **Land cover is an approximation.** Forest, meadow, rock and snow are drawn from elevation bands and slope
  (treeline about 3350 m, rock above about 4300 m or on steep ground, snow above about 4900 m, plus OSM glaciers),
  not from survey or land-cover data.
- **The image model paints only the art assets.** FLUX 3 Image Klein, run through Diffusers on Modal, painted
  nine art assets (four textures, three icons, a border and a cartouche), generated against one anchor style image.
  Three seeds were made per asset, the best was picked by eye, cut out on white with hard
  alpha, and committed to `styles/klein/`. The pipeline never calls the model again.
- **Labels are real fonts and follow OSM.** Every name is set in IM Fell English and drawn as tagged in
  OpenStreetMap, with the corrections listed below. `composite.py` writes `treks/<trek>.labels.tsv`, which puts each
  drawn label beside its OSM tag and element. No model-rendered text appears anywhere.

### Label corrections

Clear spelling typos in the OSM tags are overridden in each trek's config, `labels.overrides` in
`treks/<trek>.yaml`. Every other name is drawn exactly as tagged. For Valley of Flowers:

| OSM tag | OSM element | Drawn as |
|---|---|---|
| Pandukeshar | node/342105645 | Pandukeshwar |
| Bhyudar | node/4992439560 | Bhyundar |
| Bhlundhar Ganga | way/367599240 | Bhyundar Ganga |
| Bhiundar Ganga | way/227295946 | Bhyundar Ganga |

The valley label "VALLEY OF FLOWERS" is shortened from the park boundary's name, "Valley of Flowers National Park".
"Uttarakhand" in the title subtitle is not taken from the OSM data.

The Hampta Pass label position is approximate. OpenStreetMap has no named node for the pass, so the label sits just
south of the route's highest point (4285 m on the DEM, at 77.3474 E, 32.2699 N). Its other labels are drawn as tagged.

Trek distances are labelled "Mapped trail": the length of the matched route as mapped in OpenStreetMap, not an
official trek length. The Valley of Flowers route starts at Pulna because OSM has no path for the Govindghat to
Pulna road.

## Treks and styles

Each trek is one config file, `treks/<slug>.yaml`: name, region, map box (south, west, north, east), the route rule,
the cartouche title and subtitle, label overrides and the labels to show. Its route is matched on OSM path geometry
(the shortest path through named points), and its length is written to the site's manifest as `distance_km`.
Each art style is a folder of frozen assets, `styles/<name>/`. Every step takes `--trek <slug>` and
`--style <name>` (defaults: `valley-of-flowers`, `klein`).

Rendered so far: Valley of Flowers, Hampta Pass and Triund. `pipeline/assess.py --trek <slug>` reports a candidate's
route continuity, named peaks, lakes and passes, and any international boundary or line of control inside its box;
a trek with one is cropped or rejected.

## Run it

Five steps, in order. Steps 1, 2, 4 and 5 run on a laptop. Step 3 runs once on a Modal GPU.
The commands below build Valley of Flowers; add `--trek <slug>` (and `--style <name>`) to build another.

```sh
uv venv && uv pip install --python .venv/bin/python -r requirements.txt
cd pipeline

# 1. fetch: one Overpass query (falls back to the OSM API if every mirror is down), a boundary check
#    and the DEM tiles; every Overpass response is cached in data/<id>/overpass/
export ATLASMITH_CONTACT="you@example.com"      # required for Overpass; never stored in the repo
../.venv/bin/python fetch.py
../.venv/bin/python assess.py                   # route continuity, named features, boundaries

# 2. base map: hillshade, land-cover masks, contours, projected OSM geometry, the route -> build/<id>/
../.venv/bin/python base.py

# 3. art assets, once (Klein is gated: needs a Modal secret "huggingface" holding HF_TOKEN)
cd ..
modal run modal_app.py --only anchor --seeds 4               # anchor candidates -> styles/klein/_candidates/
.venv/bin/python pipeline/pick.py anchor <seed>              # freeze the anchor
modal run modal_app.py --seeds 3                             # the other nine, against the anchor
.venv/bin/python pipeline/pick.py <name> <seed> [keep]       # freeze each; keep=0.6 trims texture edges
cd pipeline

# 4. composite: the 4500 x 5400 atlas page (build/<id>/<style>/atlas.png), parchment-free art for the tee,
#    and both again with a blank cartouche for the studio
../.venv/bin/python composite.py
../.venv/bin/python composite.py --placeholders   # same page with code-drawn stand-in art, for the site's slider

# 5. export: tee, poster, mockups, the studio's images, with print checks; then the site's manifest
../.venv/bin/python export.py
../.venv/bin/python manifest.py
```

The frozen assets are committed, so steps 1, 2, 4 and 5 reproduce the page without a GPU.
Open `web/index.html` for the gallery. It is a static page with no backend. A before/after slider at the top
compares the same page rendered two ways: with simple code-drawn stand-in art (`composite.py --placeholders`), and
with the frozen Klein assets. Geometry, labels and layout are identical, so the only difference is what the model painted.

## Print exports

The two full-resolution PNGs are too large for the repo and are not tracked. Download them from the
[v1.0 release](https://github.com/pritamkumarravi/atlasmith/releases/tag/v1.0), or rebuild them with steps 1 to 5.

| File | Spec |
|---|---|
| `vof_tee.png` (release) | PNG-24 with alpha, 4500 × 5400 (15 × 18 in at 300 DPI), sRGB, no parchment fill except a narrow hard-edged plate behind the legend and attribution, so they stay readable on dark shirts. Alpha is binary (0 or 255 only), and `export.py` asserts it |
| `vof_poster.png` (release) | Opaque, 4800 × 6000 (16 × 20 in at 300 DPI), sRGB |
| [`exports/mockup_tee.jpg`](exports/mockup_tee.jpg), [`mockup_tee_light.jpg`](exports/mockup_tee_light.jpg), [`mockup_poster.jpg`](exports/mockup_poster.jpg) | Tee (dark and light shirt) and poster previews |

Every stroke is drawn at final resolution and is at least 5 px wide. Every export carries
"© OpenStreetMap contributors" and "Not for navigation". The map shows only the national park boundary, and no
international boundaries or lines of control.

## Built with Claude Code

Claude Code wrote the pipeline from the spec in `CLAUDE.md` in one afternoon, and debugged the Modal and Diffusers
setup along the way: the image build, Hugging Face gating, and loading Klein's Qwen3-VL processor.
Klein paints the art; everything else is code.

## Credits and licences

- **Map data:** © OpenStreetMap contributors, available under the Open Database Licence (ODbL).
  Rendered locally; no public tile servers are used.
- **Elevation:** Copernicus DEM GLO-30, © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018,
  provided under COPERNICUS by the European Union and ESA.
- **Art assets:** FLUX 3 Image Klein by Black Forest Labs, under its non-commercial licence. These exports are a
  hackathon demo, not a commercial product.
- **Typeface:** IM FELL English by Igino Marini, SIL Open Font Licence (`fonts/OFL-IMFell.txt`).
- No Google Maps content is used.

A keepsake, not for navigation.
