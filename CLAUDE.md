# Atlasmith spec

Dec 10, 2026 · @Pritam Ravi

## Overview

Atlasmith turns a trek into a hand-drawn, atlas-style keepsake map that is ready to print on a tee or poster. The geometry (trails, water, contours) comes from OpenStreetMap and elevation data, drawn by code. A fast image model, FLUX 3 Image Klein, paints only the textures, icons and borders, all in one locked style. Labels are real fonts. It is a keepsake, not a navigation tool.

The hero demo is the Valley of Flowers, Uttarakhand. The build targets one fully finished region, precomputed, with a static gallery site as the submission.

## Problem and hypothesis

Trekkers want a keepsake of a route they walked, and the available maps do not fit. Navigation maps are functional and not decorative. Generic image models draw beautiful but wrong geography, so a prompt-made trek map cannot be trusted or personal.

**Hypothesis.** If real geometry is drawn deterministically and the image model paints only style-locked art assets, the result is both accurate and beautiful: a map that looks hand-drawn, is true to the terrain, and prints cleanly on merchandise.

**What would prove it.** One region rendered end to end in a single consistent style, where a viewer recognises the real route and the exports pass print checks.

## Scope and demo flow

The submission is one finished region, Valley of Flowers, shown through a static gallery. Nothing runs live.

| In scope | Out of scope |
| --- | --- |
| Valley of Flowers map, one style | Live generation endpoint |
| Style-locked asset pack from Klein | Great Lakes of Kashmir (only if ahead) |
| Real-font labels and attribution | Pin Bhaba |
| Tee PNG, poster PNG, mockups | SVG tracing, Instagram carousel |
| Static gallery site, README, demo video | Any new product idea |

**Demo flow (60 to 90 seconds).**

1. Show the plain OSM and elevation base map.
2. Show the frozen asset pack, one style.
3. Show the finished atlas page.
4. Show the tee and poster exports with mockups.
5. Close on the build story: Claude Code built the pipeline, Klein paints the art.

## Architecture

&#91;embedded content: pipeline · 5 steps, 1 on Modal GPU\]

Five scripts run in order. Fetch, base map, composite and export run on a laptop because they need Overpass and the DEM bucket. The art step runs once on Modal, and its frozen PNGs feed every later run. The submission is a static gallery site, with no backend.

## Data

All data is free. The Valley of Flowers box, south, west, north, east, is 30.68, 79.55, 30.78, 79.68, and its OSM coverage was checked on Overpass Turbo: 41 to 49 ways, including a continuous Ghangaria trail and the park boundary.

| Source | What it gives | Access | Note |
| --- | --- | --- | --- |
| OpenStreetMap, via one Overpass query | Paths, tracks, water, rivers, peaks, camps, park boundary | Free, cache the raw JSON in the repo | Credit "© OpenStreetMap contributors" on every export |
| Copernicus DEM GLO-30 | 30 m elevation for contours and hillshade | Free, public AWS bucket `copernicus-dem-30m`, no sign-in | A surface model, so approximate; verify the exact tile path on first fetch |
| DEM local maxima | Extra peak anchors for icons | Computed | OSM has only about 5 peaks and camps here; name the famous ones from a short hand-written list |

Overpass tags to fetch: `highway=path|track|footway|steps`, `natural=water`, `waterway=river|stream`, `natural=peak|saddle`, `tourism=camp_site|viewpoint`, and the park boundary.

## Art assets

FLUX 3 Image Klein generates every art asset once, on Modal, against one anchor style image. The best seed per asset is picked by eye and the PNGs are frozen in the repo. If the Hugging Face gate or Modal setup blocks the build, FLUX.2 \[klein\] 4B (Apache 2.0, no gate) is the drop-in fallback.

| Asset | Use |
| --- | --- |
| `anchor` | The style reference that every other asset is generated against |
| `tex_meadow`, `tex_forest`, `tex_rock`, `tex_water` | Tiled fills for land-cover regions |
| `icon_peak`, `icon_tree`, `icon_camp` | Icons placed at peaks, forests and camps |
| `border` | Page frame around the map |
| `cartouche` | Title plate for the region name |

**Generation rules.**

- Plain white background on every asset, same style words, same seed family.
- No text in any generated image. All words are added later as real fonts.
- Cutout by colour-distance threshold on the white background, then force hard alpha with no semi-transparent edges, which print-on-demand underbases require.
- Commit the frozen PNGs. The pipeline never calls the model again after this step.

## Composite and exports

The composite is deterministic: the same inputs always give the same page.

**Composite rules.**

- Land-cover regions are filled with tiled textures through layer masks, with hillshade multiplied on top for relief.
- Trails are vector strokes, and icons sit at OSM and DEM anchors.
- Labels are real fonts, never model-rendered text.
- The line "© OpenStreetMap contributors" and "Not for navigation" are hardcoded into every page.
- No international boundaries or lines of control are drawn. The park boundary only.

**Exports.**

| Export | Spec |
| --- | --- |
| Tee | PNG-24, transparent background, 4500 x 5400 px (15 x 18 in at 300 DPI), sRGB, hard alpha, no soft shadows or semi-transparent edges |
| Poster | Opaque PNG, 300 DPI at the chosen print size |
| Mockups | Tee and poster previews for the gallery and demo video |

Print-on-demand services also want lines 5 px or wider and a design that contrasts with the shirt colour.

## Acceptance criteria

The build is done when every item below is ticked.

- [ ] The base map shows the real Valley of Flowers trail from Govindghat to Ghangaria and into the valley
- [ ] 8 to 10 art assets look like one hand-drawn family
- [ ] The finished page reads as an atlas page, not clip art on a map
- [ ] The tee PNG is 4500 x 5400, transparent, with hard alpha edges
- [ ] A poster PNG and at least one mockup exist
- [ ] Every export carries the OSM attribution and the "not for navigation" line
- [ ] No international boundary or line of control appears anywhere
- [ ] The repo is public with `CLAUDE.md` and a README that tells the build story
- [ ] A 60 to 90 second demo video is recorded
- [ ] The form is submitted by 23:15 IST on 10 December 2026

## Risks, fallback and schedule

The main risk is that the generated assets do not hold one consistent style. At 18:30 on 10 December, if the composite does not read as an atlas page, the build switches to the village mascot kit, which reuses the same Klein asset step and cutout.

| Risk | Mitigation |
| --- | --- |
| Asset style drifts between generations | One anchor image as reference, same seed family, pick best seeds by eye and freeze them |
| Hugging Face gate or Modal setup fails | Switch to FLUX.2 \[klein\] 4B (Apache 2.0, no gate) |
| Trails or peaks missing in OSM | Peaks from DEM local maxima, names from a short hand-written list |
| Soft edges ruin the print export | Force hard alpha after cutout and check the tee PNG |
| Time runs out | Precomputed static gallery only, no live endpoint |

**Schedule, 10 December 2026 (IST).**

1. 15:35 to 17:00: fetch data and render the base map.
2. 17:00 to 19:00: generate and freeze the asset pack, then composite. Go or no-go at 18:30.
3. 19:00 to 20:30: exports, mockups and the static gallery page.
4. 20:30 to 22:30: repo, `CLAUDE.md`, README and the demo video.
5. By 23:15: submit the form. The deadline is 23:59, so this leaves a buffer.

## Licensing, attribution and safety

Every export credits OpenStreetMap, and the build keeps its tokens out of the repo.

- **OpenStreetMap (ODbL):** any use is allowed, including commercial, with attribution. Put "© OpenStreetMap contributors" on every export and in the site footer. Render the map yourself and do not use the public OSM tile servers.
- **Copernicus DEM GLO-30:** free for the general public. Credit it in the README.
- **FLUX 3 Image Klein:** non-commercial licence, which is fine for the hackathon. Do not present the exports as a commercial product.
- **Google Maps:** no Google Maps content is used or scraped.
- **Borders:** the map is cropped tightly, draws no international boundaries or lines of control, and says "not for navigation".
- **Secrets:** Modal and Hugging Face tokens live in Modal secrets and the shell, never in the repo.
