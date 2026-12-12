"""Step 3: paint the style-locked art assets with FLUX 3 Image Klein on Modal.

The anchor is generated first (text-to-image). Every other asset is generated with the
anchor as a reference image, so the set reads as one hand-drawn family. No text in any image.

Usage (from the repo root, laptop):
  modal run modal_app.py --only anchor --seeds 4         # test: 4 anchor candidates
  modal run modal_app.py --only icon_peak,icon_tree --seeds 3
  modal run modal_app.py --seeds 3                        # everything (anchor must be picked first)
Candidates land in styles/klein/_candidates/<name>_s<seed>.png. Pick one per asset with
  python pipeline/pick.py <name> <seed>      (cuts out white, forces hard alpha, writes styles/klein/<name>.png)

Secrets: a Modal secret named "huggingface" holding HF_TOKEN (gated model). Never in the repo.
GPU: ATLASMITH_GPU env var, default L40S (48 GB; BF16 peak is ~31 GB with the upsampler off).
"""
import io
import os
from pathlib import Path

import modal

MODEL = "black-forest-labs/flux-3-image-klein"
GPU = os.environ.get("ATLASMITH_GPU", "L40S")

STYLE = ("hand-drawn vintage atlas illustration, fine sepia ink linework with soft watercolour wash, "
         "muted earthy palette of sage green, ochre, slate blue and warm umber, aged-paper feel, "
         "flat even lighting, no text, no letters, no numbers, no signature")
ISOLATED = "single isolated object centred on a pure plain white background, generous white margin, no shadow, no ground"
TEXTURE = "seamless square texture swatch filling the entire frame edge to edge, top-down view, no border, no objects"

ASSETS = {
    "anchor": ("A small Himalayan alpine valley vignette for an antique atlas: a snow-capped peak, "
               "a meadow dotted with tiny wildflowers, a few fir trees and a winding stream. " + ISOLATED, None),
    "tex_meadow": ("Alpine meadow ground cover seen from above, soft stippled grass with tiny pink, "
                   "violet and yellow wildflower dots. " + TEXTURE, "same ink and watercolour style as the reference"),
    "tex_forest": ("Dense fir and birch forest canopy seen from above, rows of small round inked tree crowns "
                   "in sage and deep green wash. " + TEXTURE, "same ink and watercolour style as the reference"),
    "tex_rock": ("Scree and bare rock seen from above, cross-hatched ink strokes, grey-ochre wash, "
                 "scattered angular stones. " + TEXTURE, "same ink and watercolour style as the reference"),
    "tex_water": ("Calm lake water seen from above, fine horizontal ink ripple lines over a pale slate-blue wash. "
                  + TEXTURE, "same ink and watercolour style as the reference"),
    "icon_peak": ("A single small mountain peak symbol as drawn on an old map, hatched shadow side, snowy tip. "
                  + ISOLATED, "drawn in exactly the style of the reference"),
    "icon_tree": ("A single small fir tree symbol as drawn on an old map. " + ISOLATED,
                  "drawn in exactly the style of the reference"),
    "icon_camp": ("A single small canvas trekking tent symbol as drawn on an old map. " + ISOLATED,
                  "drawn in exactly the style of the reference"),
    "border": ("An empty rectangular decorative map border frame, thin double ink rule with small "
               "wildflower and leaf ornaments in the four corners, the centre completely empty white. "
               "Plain white background, no text.", "drawn in exactly the style of the reference"),
    "cartouche": ("An empty decorative map title cartouche: a blank unrolled paper scroll banner framed by "
                  "Himalayan blue poppies and brahma kamal flowers, the scroll left completely blank. "
                  + ISOLATED, "drawn in exactly the style of the reference"),
}

SIZES = {"border": (1024, 1280), "cartouche": (1280, 768)}  # (w, h); default 1024x1024

app = modal.App("atlasmith-klein")
hf_cache = modal.Volume.from_name("atlasmith-hf-cache", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")  # no apt: the legacy builder's bullseye security mirror 404s
    .pip_install("torch", "torchvision", "transformers", "accelerate", "safetensors", "sentencepiece",
                 "protobuf", "pillow", "huggingface_hub[hf_transfer]")
    .pip_install("diffusers @ https://github.com/huggingface/diffusers/archive/refs/heads/main.zip")  # no git needed
    .env({"HF_HOME": "/cache", "HF_HUB_ENABLE_HF_TRANSFER": "1"})
)


@app.cls(gpu=GPU, image=image, volumes={"/cache": hf_cache},
         secrets=[modal.Secret.from_name("huggingface")], timeout=1800, scaledown_window=120)
class Klein:
    @modal.enter()
    def load(self):
        import torch
        from diffusers import ModularPipeline

        blocks = ModularPipeline.from_pretrained(MODEL).blocks
        blocks.sub_blocks.pop("prompt_upsampler")  # our prompts are full captions; saves ~28 GB
        self.pipe = blocks.init_pipeline(MODEL)
        self.pipe.load_components(dtype={"vae": torch.float32, "default": torch.bfloat16})
        if getattr(self.pipe, "tokenizer", None) is None:
            # the Qwen3-VL processor lives in text_encoder/ and is not picked up by load_components
            from transformers import AutoProcessor
            proc = AutoProcessor.from_pretrained(MODEL, subfolder="text_encoder")
            self.pipe.update_components(tokenizer=proc)
            print("loaded tokenizer:", type(proc).__name__)
        self.pipe.to("cuda")
        hf_cache.commit()
        try:
            print("pipeline inputs:", sorted(self.pipe.blocks.input_names))
        except Exception as e:  # informational only
            print("could not list inputs:", e)

    @modal.method()
    def generate(self, prompt: str, seed: int, ref_png: bytes | None = None,
                 width: int = 1024, height: int = 1024) -> bytes:
        import torch
        from PIL import Image

        kw = dict(prompt=prompt, generator=torch.Generator().manual_seed(seed), output="images")
        if ref_png:
            kw["image"] = [Image.open(io.BytesIO(ref_png)).convert("RGB")]
        try:
            out = self.pipe(**kw, height=height, width=width)
        except TypeError:
            out = self.pipe(**kw)
        img = out[0] if isinstance(out, list) else out
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()


@app.local_entrypoint()
def main(only: str = "", seeds: int = 3, seed0: int = 1000):
    root = Path(__file__).parent
    cand = root / "styles" / "klein" / "_candidates"
    cand.mkdir(parents=True, exist_ok=True)
    names = [n.strip() for n in only.split(",") if n.strip()] or list(ASSETS)
    anchor_path = root / "styles" / "klein" / "anchor.png"
    ref = anchor_path.read_bytes() if anchor_path.exists() else None

    jobs = []
    for name in names:
        subject, ref_note = ASSETS[name]
        if name != "anchor" and ref is None:
            raise SystemExit("pick an anchor first: styles/klein/anchor.png is missing")
        prompt = f"{subject} Style: {STYLE}." + (f" {ref_note}." if ref_note else "")
        w, h = SIZES.get(name, (1024, 1024))
        for i in range(seeds):
            jobs.append((name, seed0 + i, prompt, None if name == "anchor" else ref, w, h))

    klein = Klein()
    calls = [(j, klein.generate.spawn(j[2], j[1], j[3], j[4], j[5])) for j in jobs]
    for (name, seed, *_), call in calls:
        png = call.get()
        p = cand / f"{name}_s{seed}.png"
        p.write_bytes(png)
        print("wrote", p)
