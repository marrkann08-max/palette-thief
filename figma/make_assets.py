"""The Figma Community listing's pictures: figma/assets/icon.png (128 x 128) and figma/assets/cover.png (1920 x 1080).

The icon is assets/logo.svg; the cover shows a real repaint by the library: a photo, its colours, another photo, and
that photo repainted in them (the README figure's rocket and coffee photos, from scikit-image). Drawn in a browser
with Playwright, so the text uses the same fonts as the plugin.

    python figma/make_assets.py
"""
from __future__ import annotations

import base64
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "benchmarks"))
from photos import fetch, u8  # noqa: E402  (benchmarks/ is not a package)

from palette_thief import palette, transfer  # noqa: E402

OUT = ROOT / "figma" / "assets"


def data_url(img: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(u8(img)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def cover_html() -> str:
    source, target = fetch("rocket"), fetch("coffee")
    colours, shares = palette(source, 6)
    result = transfer(target, colours, source_shares=shares)
    chips = "".join(f'<div style="flex:{s:.4f};background:rgb({",".join(str(v) for v in u8(c))})"></div>'
                    for c, s in zip(colours, shares))
    logo = (ROOT / "assets" / "logo.svg").read_text(encoding="utf-8")
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
      body {{ margin: 0; width: 1920px; height: 1080px; background: #15161c; color: #f2f2f5;
             font-family: Inter, "Segoe UI", system-ui, sans-serif; display: flex; flex-direction: column;
             justify-content: center; padding: 0 120px; box-sizing: border-box; }}
      .head {{ display: flex; align-items: center; gap: 28px; }}
      .head svg {{ width: 96px; height: 96px; }}
      h1 {{ font-size: 88px; margin: 0; letter-spacing: -1px; }}
      p {{ font-size: 38px; color: #b9bccb; margin: 22px 0 70px; }}
      .row {{ display: flex; align-items: flex-start; gap: 32px; }}
      .arrow {{ align-self: center; margin-bottom: 40px; }}
      figure {{ margin: 0; }}
      figure img {{ height: 330px; border-radius: 18px; display: block; }}
      figcaption {{ font-size: 28px; color: #9da1b4; margin-top: 18px; }}
      .chips {{ display: flex; height: 26px; border-radius: 8px; overflow: hidden; margin-top: 14px; }}
      .arrow {{ font-size: 64px; color: #6c7089; }}
      .result figcaption {{ color: #ffc878; }}
    </style></head><body>
      <div class="head">{logo}<h1>Palette Thief</h1></div>
      <p>Take the colours of any image. Repaint other images in them.</p>
      <div class="row">
        <figure><img src="{data_url(source)}"><div class="chips">{chips}</div><figcaption>Its colours</figcaption></figure>
        <div class="arrow">+</div>
        <figure><img src="{data_url(target)}"><figcaption>Your image</figcaption></figure>
        <div class="arrow">→</div>
        <figure class="result"><img src="{data_url(result)}"><figcaption>Repainted, detail kept</figcaption></figure>
      </div>
    </body></html>"""


def main() -> None:
    OUT.mkdir(exist_ok=True)
    logo = (ROOT / "assets" / "logo.svg").read_text(encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 128, "height": 128})
        sized = logo.replace("<svg ", '<svg style="width:128px;height:128px;display:block" ', 1)
        page.set_content(f'<body style="margin:0">{sized}</body>')
        page.screenshot(path=str(OUT / "icon.png"), omit_background=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.set_content(cover_html())
        page.screenshot(path=str(OUT / "cover.png"))
        browser.close()
    for name in ("icon.png", "cover.png"):
        img = Image.open(OUT / name)
        print(f"wrote figma/assets/{name} ({img.width} x {img.height})")


if __name__ == "__main__":
    main()
