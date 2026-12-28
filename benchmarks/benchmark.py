"""Lab vs. RGB clustering, k-means++ vs. random starts, and grain after transfer.

Writes benchmarks/results.md and assets/preview.png:

    python benchmarks/benchmark.py
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from palette_thief.core import _box, delta_e, kmeans, palette, posterise, rgb_to_lab, sample_pixels, transfer
from palette_thief.scenes import SCENES

ROOT = Path(__file__).resolve().parent.parent


def main():
    imgs = {k: f() for k, f in SCENES.items()}
    lines = ["Mean perceptual error after repainting each scene with its own k-colour palette (lower = closer to the original),",
             "measured two ways: CIE76 (straight-line distance in Lab) and CIEDE2000 (closer to human judgement).",
             "A difference of about 2.3 (CIE76) is the smallest most people can notice.", "",
             "| Colours | RGB, CIE76 | Lab, CIE76 | RGB, CIEDE2000 | Lab, CIEDE2000 |", "| --- | --- | --- | --- | --- |"]
    for k in (4, 6, 8, 12):
        row = []
        for formula in ("cie76", "ciede2000"):
            for space in ("rgb", "lab"):
                row.append(np.mean([delta_e(posterise(im, palette(im, k, space)[0]), im, formula) for im in imgs.values()]))
        rgb76, lab76, rgb00, lab00 = row
        lines.append(f"| {k} | {rgb76:.2f} | {lab76:.2f} | {rgb00:.2f} | {lab00:.2f} |")
        print(k, [round(v, 2) for v in row])
    lines += ["", "k-means++ vs. random starting centres (6 colours, Lab, 20 seeds per scene):", "",
              "| Start | Mean inertia | Worst inertia |", "| --- | --- | --- |"]
    for init in ("random", "++"):
        vals = []
        for im in imgs.values():
            x = rgb_to_lab(sample_pixels(im))
            base = min(kmeans(x, 6, seed=s, init="++")[2] for s in range(20))
            vals += [kmeans(x, 6, seed=s, init=init)[2] / base for s in range(20)]
        lines.append(f"| {'k-means++' if init == '++' else 'random'} | {np.mean(vals):.3f}× best | {np.max(vals):.3f}× best |")
        print(init, np.mean(vals), np.max(vals))
    lines += ["", "Grain after transfer: fine detail in the result's lightness, as a multiple of the original's",
              "(1.0 = texture kept as it was). Every scene repainted with every other scene's 6 colours:", "",
              "| Transfer | Average | Worst |", "| --- | --- | --- |"]
    for smooth in (False, True):
        ratios = []
        for s, src in imgs.items():
            colours = palette(src, 6)[0]
            ratios += [_grain(transfer(t, colours, smooth=smooth)) / _grain(t) for n, t in imgs.items() if n != s]
        name = "with guided-filter smoothing" if smooth else "shifts not smoothed (0.1.0)"
        lines.append(f"| {name} | {np.mean(ratios):.2f}× | {np.max(ratios):.2f}× |")
        print(name, np.mean(ratios), np.max(ratios))
    (ROOT / "benchmarks" / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    preview(imgs)


def _grain(img):
    """Standard deviation of lightness minus its 3x3 local mean: how much fine-scale texture there is."""
    lightness = rgb_to_lab(img)[..., 0]
    return (lightness - _box(lightness, 1)).std()


def preview(imgs):
    names = list(imgs)
    tw, th = 240, 160
    font = ImageFont.load_default(size=14)
    out = Image.new("RGB", (tw * 4, (th + 44) * 3), (16, 18, 24))
    d = ImageDraw.Draw(out)
    for r, src in enumerate(names):
        colours, share = palette(imgs[src], 6)
        y = r * (th + 44)
        out.paste(Image.fromarray((imgs[src] * 255).astype(np.uint8)).resize((tw, th)), (0, y))
        x = 0
        for c, sh in zip(colours, share):
            w = int(sh * tw)
            d.rectangle([x, y + th + 4, x + w, y + th + 20], fill=tuple(int(v * 255) for v in c))
            x += w
        d.text((4, y + th + 24), f"{src}: palette", fill=(180, 190, 210), font=font)
        for c, tgt in enumerate(n for n in names if n != src):
            img = transfer(imgs[tgt], colours)
            out.paste(Image.fromarray((img * 255).astype(np.uint8)).resize((tw, th)), (tw * (c + 1), y))
            d.text((tw * (c + 1) + 4, y + th + 24), f"{tgt} in {src} colours", fill=(255, 200, 120), font=font)
        img = posterise(imgs[src], colours)
        out.paste(Image.fromarray((img * 255).astype(np.uint8)).resize((tw, th)), (tw * 3, y))
        d.text((tw * 3 + 4, y + th + 24), f"{src}, 6 colours only", fill=(180, 190, 210), font=font)
    out.save(ROOT / "assets" / "preview.png")
    # The browser demo offers the same scenes.
    for name, img in imgs.items():
        Image.fromarray((img * 255).astype(np.uint8)).save(ROOT / "docs" / "scenes" / f"{name}.jpg", quality=90)


if __name__ == "__main__":
    main()
