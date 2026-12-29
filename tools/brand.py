"""Draw Palette Thief's logo, app icons and social preview card.

    python tools/brand.py

The mark is a square cut on the diagonal: the upper half striped in one palette, the lower half
in another, the same stripes carried across the cut. It is the project in one picture: the same
shapes, repainted in stolen colours. Writes assets/logo.svg, docs/icons/icon-{192,512}.png,
docs/icons/maskable-512.png and docs/icons/social.png (1280 x 640, for link previews).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from palette_thief import palette, transfer
from palette_thief.imageio import to_uint8
from palette_thief.scenes import SCENES

ROOT = Path(__file__).resolve().parent.parent
TOP = ["#342c5c", "#623d53", "#97594f", "#f9d98a"]       # sunset
BOTTOM = ["#1d3b2a", "#3f6b3a", "#8fae5d", "#e9e4b0"]    # forest
BG = "#0f1014"


def logo_svg(size=64) -> str:
    n, s = len(TOP), size
    band = s / n
    rects = []
    for i, (a, b) in enumerate(zip(TOP, BOTTOM)):
        y = i * band
        rects.append(f'<rect x="0" y="{y:g}" width="{s}" height="{band:g}" fill="{a}" clip-path="url(#top)"/>')
        rects.append(f'<rect x="0" y="{y:g}" width="{s}" height="{band:g}" fill="{b}" clip-path="url(#bottom)"/>')
    r = s * 0.22
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s} {s}" width="{s}" height="{s}">\n'
            f'  <title>Palette Thief</title>\n'
            f'  <defs>\n    <clipPath id="shape"><rect width="{s}" height="{s}" rx="{r:g}"/></clipPath>\n'
            f'    <clipPath id="top"><polygon points="0,0 {s},0 0,{s}"/></clipPath>\n'
            f'    <clipPath id="bottom"><polygon points="{s},0 {s},{s} 0,{s}"/></clipPath>\n  </defs>\n'
            f'  <g clip-path="url(#shape)">\n    ' + "\n    ".join(rects) + "\n"
            f'    <line x1="{s}" y1="0" x2="0" y2="{s}" stroke="{BG}" stroke-width="{s * 0.035:g}"/>\n  </g>\n</svg>\n')


def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def logo_png(size: int, pad: float = 0.0, background: str | None = None) -> Image.Image:
    """The mark drawn at 4x and shrunk, for smooth edges. pad leaves room for maskable icons."""
    big = size * 4
    img = Image.new("RGBA", (big, big), hex_rgb(background) + (255,) if background else (0, 0, 0, 0))
    inner = int(big * (1 - 2 * pad))
    off = (big - inner) // 2
    mark = Image.new("RGBA", (inner, inner), (0, 0, 0, 0))
    d = ImageDraw.Draw(mark)
    band = inner / len(TOP)
    yy, xx = np.mgrid[0:inner, 0:inner]
    upper = xx + yy < inner
    arr = np.zeros((inner, inner, 4), np.uint8)
    for i, (a, b) in enumerate(zip(TOP, BOTTOM)):
        rows = (yy >= i * band) & (yy < (i + 1) * band)
        arr[rows & upper] = hex_rgb(a) + (255,)
        arr[rows & ~upper] = hex_rgb(b) + (255,)
    cut = np.abs(xx + yy - inner) < inner * 0.025
    arr[cut] = hex_rgb(BG) + (255,)
    mark = Image.fromarray(arr)
    rounded = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(rounded).rounded_rectangle([0, 0, inner - 1, inner - 1], radius=int(inner * 0.22), fill=255)
    img.paste(mark, (off, off), rounded)
    del d
    return img.resize((size, size), Image.Resampling.LANCZOS)


def font(names, size):
    for name in names:
        for folder in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts")):
            if (folder / name).exists():
                return ImageFont.truetype(str(folder / name), size)
    return ImageFont.load_default(size)


def social_card() -> Image.Image:
    W, H = 1280, 640
    card = Image.new("RGB", (W, H), hex_rgb(BG))
    d = ImageDraw.Draw(card)
    card.paste(logo_png(132), (72, 72), logo_png(132))
    title = font(["segoeuib.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"], 76)
    body = font(["segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"], 30)
    mono = font(["consola.ttf", "DejaVuSansMono.ttf", "Menlo.ttc"], 26)
    d.text((232, 86), "Palette Thief", font=title, fill="#ececf1")
    d.text((236, 178), "Steal the colours of one picture. Repaint another.", font=body, fill="#9a9cab")
    # A real repaint: the forest in the sunset's colours.
    sunset, forest = SCENES["sunset"](), SCENES["forest"]()
    colours, shares = palette(sunset, 6)
    after = transfer(forest, colours, source_shares=shares)
    tile_w, tile_h = 360, 240
    y = 298
    for x, img, label in ((72, sunset, "colours from"), (460, forest, "picture"), (848, after, "repainted")):
        tile = Image.fromarray(to_uint8(img)).resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        mask = Image.new("L", (tile_w, tile_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, tile_w - 1, tile_h - 1], radius=18, fill=255)
        card.paste(tile, (x, y), mask)
        d.text((x + 2, y + tile_h + 12), label, font=body, fill="#9a9cab")
    d.text((238, 238), "pip install palette-thief", font=mono, fill="#f9d98a")
    d.text((W - 72, 238), "optimal transport · runs in your browser", font=mono, fill="#9a9cab", anchor="ra")
    # The palette, as a strip across the bottom edge.
    x = 0.0
    for c, s in zip(colours, shares):
        w = W * float(s)
        d.rectangle([int(x), H - 14, int(x + w) + 1, H], fill=tuple(int(round(v * 255)) for v in c))
        x += w
    return card


def main():
    (ROOT / "assets" / "logo.svg").write_text(logo_svg(), encoding="utf-8")
    icons = ROOT / "docs" / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        logo_png(size, pad=0.04).save(icons / f"icon-{size}.png", optimize=True)
    logo_png(512, pad=0.14, background=BG).save(icons / "maskable-512.png", optimize=True)
    social_card().save(icons / "social.png", optimize=True)
    print("wrote assets/logo.svg and docs/icons/")


if __name__ == "__main__":
    main()
