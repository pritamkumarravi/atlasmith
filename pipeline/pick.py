"""Freeze one Klein candidate as the asset: python pipeline/pick.py <name> <seed> [keep]

- anchor:   copied as-is (it is only the style reference).
- tex_*:    centre square crop, opaque (textures fill the frame); optional keep=0.6 keeps the centre 60%.
- others:   cut out by colour distance from white, then hard alpha (0 or 255 only, no soft edges),
            eroded 1 px to drop the light fringe, cropped to content.
"""
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

from common import ASSETS

THRESH = 38          # RGB distance from pure white that still counts as background
FILL_HOLES = {"icon_peak", "icon_tree", "icon_camp", "cartouche"}  # keep white snow / blank scroll opaque


def cutout(im, name):
    a = np.asarray(im.convert("RGB")).astype("float32")
    dist = np.sqrt(((255 - a) ** 2).sum(-1))
    fg = dist > THRESH
    fg = ndimage.binary_opening(fg, iterations=1)
    if name in FILL_HOLES:
        fg = ndimage.binary_fill_holes(ndimage.binary_closing(fg, iterations=3))
    # drop specks: keep components bigger than 0.2% of the largest
    lab, n = ndimage.label(fg)
    if n:
        sizes = ndimage.sum(fg, lab, range(1, n + 1))
        keep = np.isin(lab, 1 + np.nonzero(sizes > sizes.max() * 0.002)[0])
        fg = keep
    fg = ndimage.binary_erosion(fg, iterations=1)
    rgba = np.dstack([a.astype("uint8"), (fg * 255).astype("uint8")])
    out = Image.fromarray(rgba, "RGBA")
    return out.crop(out.getbbox()) if out.getbbox() else out


def main(name, seed, keep=1.0):
    src = ASSETS / "_candidates" / f"{name}_s{seed}.png"
    im = Image.open(src)
    if name == "anchor":
        out = im.convert("RGB")
    elif name.startswith("tex_"):
        s = int(min(im.size) * keep)   # keep < 1 trims stained / vignetted swatch edges
        l, t = (im.width - s) // 2, (im.height - s) // 2
        out = im.convert("RGB").crop((l, t, l + s, t + s))
    else:
        out = cutout(im, name)
        al = np.asarray(out)[..., 3]
        assert set(np.unique(al)) <= {0, 255}, "alpha not hard"
    dst = ASSETS / f"{name}.png"
    out.save(dst)
    print(f"froze {src.name} -> {dst} {out.size} {out.mode}")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 1.0)
