"""Step 5: print exports + mockups from build/vof/atlas.png, with print checks.

  exports/vof_tee.png      4500 x 5400 PNG-24 + alpha, sRGB, 300 DPI, hard alpha (0/255 only)
  exports/vof_poster.png   16 x 20 in at 300 DPI (4800 x 6000), opaque, sRGB
  exports/mockup_tee.jpg, exports/mockup_poster.jpg   previews for the gallery and demo video
  web/img/*.webp           web-sized previews for the static gallery (full-res files stay in exports/)
"""
import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageFilter

from common import BUILD, ROOT

OUT = ROOT / "exports"
WEB = ROOT / "web" / "img"
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
PAPER = (238, 227, 200)
MAT = (243, 236, 220)


def tee(page):
    a = np.asarray(page).copy()
    a[..., 3] = np.where(a[..., 3] >= 128, 255, 0)
    im = Image.fromarray(a, "RGBA")
    assert im.size == (4500, 5400), im.size
    assert set(np.unique(a[..., 3])) <= {0, 255}, "soft alpha in tee export"
    assert (a[..., 3] == 255).any() and (a[..., 3] == 0).any()
    im.save(OUT / "vof_tee.png", dpi=(300, 300), icc_profile=SRGB)
    return im


def poster(page):
    W, H = 4800, 6000
    im = Image.new("RGBA", (W, H), MAT + (255,))
    im.alpha_composite(page, ((W - page.width) // 2, (H - page.height) // 2))
    im = im.convert("RGB")
    im.save(OUT / "vof_poster.png", dpi=(300, 300), icc_profile=SRGB)
    return im


def shadowed(canvas, art, xy, blur=28, off=(18, 26), alpha=110):
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    m = art.split()[3].point(lambda v: alpha if v else 0)
    sh.paste((20, 15, 10, 255), (xy[0] + off[0], xy[1] + off[1]), m)
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    canvas.alpha_composite(art, xy)


def mockup_tee(design, shirt=(38, 44, 52), bg_col=(226, 222, 214)):
    W, H = 1800, 2000
    bg = Image.new("RGBA", (W, H), bg_col + (255,))
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(body)
    cx = W // 2
    outline = [(cx - 230, 230), (cx - 520, 330), (cx - 820, 720), (cx - 620, 860), (cx - 470, 700),
               (cx - 470, 1860), (cx + 470, 1860), (cx + 470, 700), (cx + 620, 860), (cx + 820, 720),
               (cx + 520, 330), (cx + 230, 230)]
    d.polygon(outline, fill=shirt + (255,))
    d.chord([cx - 240, 120, cx + 240, 400], 0, 180, fill=bg_col + (255,))      # neckline
    d.arc([cx - 250, 110, cx + 250, 410], 0, 180, fill=tuple(int(c * 0.7) for c in shirt), width=26)
    shadowed(bg, body, (0, 0), blur=30, off=(0, 18), alpha=80)
    art = design.resize((640, 768), Image.LANCZOS)
    a = np.asarray(art).copy()
    a[..., 3] = np.where(a[..., 3] >= 128, 255, 0)
    bg.alpha_composite(Image.fromarray(a, "RGBA"), (cx - 320, 520))
    return bg.convert("RGB")


def mockup_poster(post):
    W, H = 2000, 1600
    wall = Image.new("RGBA", (W, H), (196, 184, 164, 255))
    g = np.asarray(wall).astype("float32")
    yy = np.linspace(0, 1, H)[:, None, None]
    g[..., :3] *= 1.06 - 0.12 * yy
    wall = Image.fromarray(np.clip(g, 0, 255).astype("uint8"), "RGBA")
    ph = 1200
    pw = round(post.width * ph / post.height)
    art = post.resize((pw, ph), Image.LANCZOS).convert("RGBA")
    fr = 34
    framed = Image.new("RGBA", (pw + 2 * fr, ph + 2 * fr), (52, 38, 28, 255))
    framed.alpha_composite(art, (fr, fr))
    x, y = (W - framed.width) // 2, 150
    shadowed(wall, framed, (x, y))
    ImageDraw.Draw(wall).rectangle([0, H - 120, W, H], fill=(150, 120, 92, 255))
    return wall.convert("RGB")


def main():
    OUT.mkdir(exist_ok=True)
    WEB.mkdir(parents=True, exist_ok=True)
    page = Image.open(BUILD / "atlas.png").convert("RGBA")
    t = tee(Image.open(BUILD / "atlas_art.png").convert("RGBA"))   # no parchment fill
    p = poster(page)
    mt = mockup_tee(t)                                            # dark shirt
    ml = mockup_tee(t, shirt=(236, 234, 228), bg_col=(196, 200, 206))  # light shirt
    mp = mockup_poster(p)
    mt.save(OUT / "mockup_tee.jpg", quality=90)
    ml.save(OUT / "mockup_tee_light.jpg", quality=90)
    mp.save(OUT / "mockup_poster.jpg", quality=90)

    # print checks (reported, and asserted where they are hard requirements)
    a = np.asarray(t)[..., 3]
    print(f"tee: {t.size} {t.mode} alpha values {sorted(set(np.unique(a).tolist()))} "
          f"opaque {100 * (a == 255).mean():.1f}%  dpi 300  sRGB icc embedded")
    print(f"poster: {p.size} {p.mode} = {p.width / 300:.0f} x {p.height / 300:.0f} in at 300 DPI")

    # web copies
    page_rgb = Image.new("RGB", page.size, MAT)
    page_rgb.paste(page, mask=page.split()[3])
    for old in WEB.glob("*.jpg"):          # previews are WebP now
        old.unlink()
    webp = dict(quality=80, method=6)
    page_rgb.resize((1500, 1800), Image.LANCZOS).save(WEB / "atlas.webp", **webp)
    im = Image.open(BUILD / "base.png").convert("RGB")
    im.resize((1500, round(1500 * im.height / im.width)), Image.LANCZOS).save(WEB / "base.webp", **webp)
    mt.resize((900, 1000), Image.LANCZOS).save(WEB / "mockup_tee.webp", **webp)
    ml.resize((900, 1000), Image.LANCZOS).save(WEB / "mockup_tee_light.webp", **webp)
    mp.resize((1200, 960), Image.LANCZOS).save(WEB / "mockup_poster.webp", **webp)
    # detail crop at full resolution: Ghangaria and the mouth of the valley
    page_rgb.crop((1300, 1500, 2700, 2500)).save(WEB / "detail.webp", quality=84, method=6)
    pack = asset_sheet()
    print("asset sheet:", pack or "no frozen assets yet")
    print("wrote", OUT)


ASSET_ORDER = ["anchor", "tex_meadow", "tex_forest", "tex_rock", "tex_water",
               "icon_peak", "icon_tree", "icon_camp", "border", "cartouche"]


def asset_sheet(cell=360, cols=5):
    """Contact sheet of the frozen Klein pack for the gallery (web/img/assets.jpg)."""
    from common import ASSETS
    have = [n for n in ASSET_ORDER if (ASSETS / f"{n}.png").exists()]
    if not have:
        return None
    rows = (len(have) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell), (255, 255, 255))
    for i, n in enumerate(have):
        im = Image.open(ASSETS / f"{n}.png").convert("RGBA")
        im.thumbnail((cell - 40, cell - 40), Image.LANCZOS)
        tile = Image.new("RGBA", (cell, cell), (255, 255, 255, 255))
        tile.alpha_composite(im, ((cell - im.width) // 2, (cell - im.height) // 2))
        sheet.paste(tile.convert("RGB"), ((i % cols) * cell, (i // cols) * cell))
    out = WEB / "assets.webp"
    sheet.save(out, quality=82, method=6)
    return out


if __name__ == "__main__":
    main()
