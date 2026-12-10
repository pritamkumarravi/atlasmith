# Atlasmith: Valley of Flowers

Atlasmith turns a trek into a hand-drawn, atlas-style keepsake map that is ready to print on a tee or poster.
The geography is real and drawn by code, the art is painted by an image model, and every word is set in a real typeface.
It is a keepsake, not a navigation tool.

![Finished atlas page](web/img/atlas.jpg)

## The idea

Image models draw beautiful but wrong geography, and navigation maps are accurate but not decorative.
Atlasmith splits the job:

- **Geometry is never generated.** Trails, rivers, lakes, passes, contours and the park boundary come from
  OpenStreetMap and the Copernicus 30 m elevation model, and are drawn deterministically in Python.
- **The model paints only style-locked art.** FLUX 3 Image Klein paints ten assets once (textures, icons,
  border, cartouche) against one anchor style image. The best seed for each is frozen in `assets/`, and
  the pipeline never calls the model again.
- **Labels are real fonts.** IM Fell English (SIL Open Font Licence). No model-rendered text anywhere.

## Pipeline

| Step | Script | Runs on | Output |
|---|---|---|---|
| 1 Fetch | `pipeline/fetch.py` | laptop | `data/vof/osm.json` (cached), `data/vof/dem.tif` |
| 2 Base map | `pipeline/base.py` | laptop | masks, hillshade, vector geometry, `build/vof/base.png` |
| 3 Art assets | `modal_app.py` + `pipeline/pick.py` | Modal GPU, once | `assets/*.png` (frozen, hard alpha) |
| 4 Composite | `pipeline/composite.py` | laptop | `build/vof/atlas.png`, 4500 × 5400 |
| 5 Export | `pipeline/export.py` | laptop | `exports/` tee, poster, mockups; `web/img/` |

```sh
uv pip install --python .venv/bin/python -r requirements.txt
cd pipeline
../.venv/bin/python fetch.py        # Overpass, falls back to the OSM API if every mirror is down
../.venv/bin/python base.py
# art, once (needs a Modal secret "huggingface" with HF_TOKEN):
#   modal run ../modal_app.py --only anchor --seeds 4 ; ../.venv/bin/python pick.py anchor <seed>
#   modal run ../modal_app.py --seeds 3                ; ../.venv/bin/python pick.py <name> <seed>
../.venv/bin/python composite.py
../.venv/bin/python export.py
```

Open `web/index.html` for the gallery. It is a static page with no backend.

## Print exports

- **Tee:** `exports/vof_tee.png`, PNG-24 with alpha, 4500 × 5400 (15 × 18 in at 300 DPI), sRGB.
  Alpha is hard (only 0 or 255), so print-on-demand underbases get clean edges. `export.py` asserts this.
- **Poster:** `exports/vof_poster.png`, opaque, 4800 × 6000 (16 × 20 in at 300 DPI).
- Every stroke is drawn at final resolution and is at least 5 px wide.
- Every export carries "© OpenStreetMap contributors" and "Not for navigation".
- No international boundaries or lines of control are drawn. The map shows the national park boundary only.

## Build story

The whole pipeline was built with Claude Code in a single afternoon, following the spec in `CLAUDE.md`.
Klein paints the art; everything else is code.

## Credits and licences

- Map data © OpenStreetMap contributors, ODbL. Rendered locally; no public tile servers are used.
- Elevation: Copernicus DEM GLO-30, © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018,
  provided under COPERNICUS by the European Union and ESA.
- Typeface: IM FELL English by Igino Marini, SIL Open Font Licence (`fonts/OFL-IMFell.txt`).
- Art assets: FLUX 3 Image Klein, non-commercial licence. The exports are a hackathon demo, not a commercial product.
- No Google Maps content is used.
