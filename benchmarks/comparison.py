"""assets/comparison.jpg: the README's three photo pairs repainted by every method the benchmark compares.

Each row is one pair: the source photo (with its 6 colours), the target, and the target repainted by Palette
Thief and by the five other methods, all at full strength, each with two scores: how far its colours are from the
source's (sliced Wasserstein distance in CIELAB, lower is closer) and how much of the target's detail it keeps
(SSIM of lightness, 1 is all of it). The pairs are the README figure's, fixed in advance, not picked for this
figure. A method can win on colour by giving up the picture: that trade-off is what the figure shows, and what
BENCHMARKS.md measures on 900 pairs.

    python benchmarks/comparison.py
"""
from __future__ import annotations

from photos import (
    FIGURE_PHOTOS,
    OURS,
    ROOT,
    TRANSFER_METHODS,
    chang2015,
    fetch,
    histogram_match,
    mkl,
    pitie_idt,
    reinhard,
    sliced_wasserstein,
    ssim_lightness,
    u8,
)
from PIL import Image, ImageDraw, ImageFont

from palette_thief import palette

PAIRS = [("coffee", "astronaut"), ("hubble", "cat"), ("rocket", "coffee")]   # as in photos.figure
METHODS = {
    "Palette Thief": TRANSFER_METHODS[OURS],
    "Reinhard (2001)": reinhard,
    "Histogram matching": histogram_match,
    "Monge-Kantorovich (2007)": mkl,
    "Iterative distribution (2005)": pitie_idt,
    "Chang et al. (2015)": chang2015,
}
TW, TH = 200, 150          # tile size
HEAD, LABEL, GAP = 34, 40, 14
BG, INK, DIM, OURS_INK = (16, 18, 24), (225, 228, 238), (150, 156, 172), (255, 200, 120)


def main() -> None:
    photos = {name: fetch(name) for name in FIGURE_PHOTOS}
    cols = ["Source", "Target", *METHODS]
    out = Image.new("RGB", (TW * len(cols), HEAD + (TH + LABEL + GAP) * len(PAIRS)), BG)
    d = ImageDraw.Draw(out)
    head, small = ImageFont.load_default(size=13), ImageFont.load_default(size=12)

    def tile(img, x, y):
        im = Image.fromarray(u8(img))
        im.thumbnail((TW - 6, TH), Image.Resampling.LANCZOS)
        out.paste(im, (x + (TW - im.width) // 2, y + (TH - im.height) // 2))

    for i, name in enumerate(cols):
        d.text((TW * i + TW // 2, HEAD // 2), name, fill=OURS_INK if name == "Palette Thief" else INK, font=head, anchor="mm")
    for r, (src, tgt) in enumerate(PAIRS):
        y = HEAD + r * (TH + LABEL + GAP)
        source, target = photos[src], photos[tgt]
        tile(source, 0, y)
        colours, shares = palette(source, 6)
        x = 3.0
        for c, sh in zip(colours, shares):
            d.rectangle([int(x), y + TH + 4, int(x + sh * (TW - 6)), y + TH + 16], fill=tuple(u8(c)))
            x += sh * (TW - 6)
        tile(target, TW, y)
        d.text((TW + TW // 2, y + TH + 14), "original", fill=DIM, font=small, anchor="mm")
        for i, (name, method) in enumerate(METHODS.items(), 2):
            result = method(target, source)
            tile(result, TW * i, y)
            colour, detail = sliced_wasserstein(result, source), ssim_lightness(result, target)
            ink = OURS_INK if name == "Palette Thief" else INK
            d.text((TW * i + TW // 2, y + TH + 12), f"colour gap {colour:.1f}", fill=ink, font=small, anchor="mm")
            d.text((TW * i + TW // 2, y + TH + 28), f"detail kept {detail:.0%}", fill=ink, font=small, anchor="mm")
    path = ROOT / "assets" / "comparison.jpg"
    out.save(path, quality=88)
    print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
