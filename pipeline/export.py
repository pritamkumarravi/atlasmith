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
    art = design.resize((760, 912), Image.LANCZOS)                  # ~80% of the torso so the design reads
    a = np.asarray(art).copy()
    a[..., 3] = np.where(a[..., 3] >= 128, 255, 0)
    bg.alpha_composite(Image.fromarray(a, "RGBA"), (cx - 380, 470))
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
    (WEB / "atlas.webp").unlink(missing_ok=True)   # the slider's "after" image is the page preview now
    slider_pair()
    im = Image.open(BUILD / "base.png").convert("RGB")
    im.resize((1400, round(1400 * im.height / im.width)), Image.LANCZOS).save(WEB / "base.webp", quality=72, method=6)
    mt.resize((900, 1000), Image.LANCZOS).save(WEB / "mockup_tee.webp", **webp)
    ml.resize((900, 1000), Image.LANCZOS).save(WEB / "mockup_tee_light.webp", **webp)
    mp.resize((1200, 960), Image.LANCZOS).save(WEB / "mockup_poster.webp", **webp)
    # two close-ups for the site, 3:2 each, boxes chosen so no label is cut by the crop edge:
    # the valley arc with Ghangaria and Hemkund, and the whole Klein cartouche with a strip of border
    (WEB / "detail.webp").unlink(missing_ok=True)
    for box, name in [((1150, 1450, 3430, 2970), "detail_valley.webp"), ((1250, 210, 3250, 1543), "detail_frame.webp")]:
        webp_under(page_rgb.crop(box).resize((1200, 800), Image.LANCZOS), WEB / name, limit_kb=235)
    pack = asset_sheet()
    print("asset sheet:", pack or "no frozen assets yet")
    print("wrote", OUT)


def webp_under(im, path, limit_kb=400, q=84):
    """save as WebP at the highest quality that stays under limit_kb"""
    while True:
        im.save(path, quality=q, method=6)
        if path.stat().st_size <= limit_kb * 1024 or q <= 40:
            return q
        q -= 4


def slider_pair(width=1600):
    """before/after previews for the site: identical size and crop, so the divider lines up exactly.
    before = composite.py --placeholders (code-drawn stand-ins), after = the page with the frozen Klein art."""
    pair = [("atlas_code_only.png", "before.webp"), ("atlas.png", "after.webp")]
    if not (BUILD / pair[0][0]).exists():
        print("slider: run `composite.py --placeholders` first; skipped")
        return
    ims = []
    for src, dst in pair:
        pg = Image.open(BUILD / src).convert("RGBA")
        flat = Image.new("RGB", pg.size, MAT)
        flat.paste(pg, mask=pg.split()[3])
        ims.append((flat.resize((width, round(width * flat.height / flat.width)), Image.LANCZOS), WEB / dst))
    # one shared quality for both halves, so encoding never differs across the divider
    q = min(webp_under(im, path, limit_kb=380) for im, path in ims)
    for im, path in ims:
        im.save(path, quality=q, method=6)
        print(f"slider: {path.name} {im.width}x{im.height} q{q} {path.stat().st_size // 1024} KiB")


# the nine assets that appear on the page (the anchor is only the style reference, so it is not shown)
ASSET_ORDER = ["tex_meadow", "tex_forest", "tex_rock", "tex_water",
               "icon_peak", "icon_tree", "icon_camp", "border", "cartouche"]


def asset_sheet(cell=300, cols=5, label_h=56):
    """Labelled contact sheet of the frozen Klein pack (web/img/assets.webp)."""
    from PIL import ImageFont
    from common import ASSETS, ROOT
    have = [n for n in ASSET_ORDER if (ASSETS / f"{n}.png").exists()]
    if not have:
        return None
    f = ImageFont.truetype(str(ROOT / "fonts" / "IMFeENit28P.ttf"), 30)
    rows = (len(have) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + label_h)), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    for i, n in enumerate(have):
        im = Image.open(ASSETS / f"{n}.png").convert("RGBA")
        im.thumbnail((cell - 36, cell - 36), Image.LANCZOS)
        tile = Image.new("RGBA", (cell, cell), (255, 255, 255, 255))
        tile.alpha_composite(im, ((cell - im.width) // 2, (cell - im.height) // 2))
        x, y = (i % cols) * cell, (i // cols) * (cell + label_h)
        sheet.paste(tile.convert("RGB"), (x, y))
        d.text((x + cell / 2, y + cell + 8), n, font=f, fill=(72, 50, 32), anchor="mt")
    out = WEB / "assets.webp"
    sheet.save(out, quality=82, method=6)
    return out


if __name__ == "__main__":
    main()
