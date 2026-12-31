"""The Figma Community listing's pictures, in figma/assets/:

- icon.png (128 x 128): assets/logo.svg.
- cover.png (1920 x 1080): the thumbnail. The promo video's painting, its colours, and the church photo repainted in
  them, shown half before and half after.
- carousel-1.png, carousel-2.png (1920 x 1080): the church before and after, and the video's six photos repainted.

The photos are the promo video's (video/public, made by tools/video_data.py): a public-domain painting and Wikimedia
Commons photos that are public domain or CC0. Their credits are printed small on each picture. Drawn in a browser with
Playwright, so the text uses the same fonts as the plugin.

    python figma/make_assets.py
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
VIDEO = ROOT / "video" / "public"
OUT = ROOT / "figma" / "assets"
DATA = json.loads((VIDEO / "data.json").read_text(encoding="utf-8"))
LOGO = (ROOT / "assets" / "logo.svg").read_text(encoding="utf-8")

STYLE = """
  * { box-sizing: border-box; }
  body { margin: 0; width: 1920px; height: 1080px; background: #14151b; color: #f2f2f5; overflow: hidden;
         font-family: Inter, "Segoe UI", system-ui, sans-serif; position: relative; }
  .head { display: flex; align-items: center; gap: 24px; }
  .head svg { width: 80px; height: 80px; flex: none; }
  h1 { font-size: 72px; margin: 0; letter-spacing: -1px; }
  h2 { font-size: 64px; margin: 0; letter-spacing: -1px; }
  .sub { font-size: 34px; color: #b9bccb; margin: 14px 0 0; }
  .split { position: relative; overflow: hidden; border-radius: 22px; }
  .split img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
  .split .after { clip-path: inset(0 0 0 50%); }
  .split .line { position: absolute; top: 0; bottom: 0; left: calc(50% - 2px); width: 4px; background: #fff; }
  .tag { position: absolute; top: 18px; font-size: 24px; font-weight: 600; padding: 6px 14px; border-radius: 999px;
         background: rgba(0,0,0,.55); color: #fff; }
  .tag.l { left: 18px; } .tag.r { right: 18px; }
  .chips { display: flex; height: 34px; border-radius: 10px; overflow: hidden; gap: 3px; }
  .chips div { min-width: 6px; }
  .credit { position: absolute; left: 0; right: 0; bottom: 18px; text-align: center; font-size: 15px; color: #6f7386; }
"""


def url(name: str) -> str:
    return "data:image/jpeg;base64," + base64.b64encode((VIDEO / name).read_bytes()).decode()


def chips() -> str:
    return "".join(f'<div style="flex:{c["share"]:.4f};background:{c["hex"]}"></div>' for c in DATA["palette"])


def split(before: str, after: str, style: str, tags: bool = True) -> str:
    labels = '<span class="tag l">Before</span><span class="tag r">After</span>' if tags else ""
    return (f'<div class="split" style="{style}"><img src="{url(before)}"><img class="after" src="{url(after)}">'
            f'<div class="line"></div>{labels}</div>')


def page(body: str, credits: list[str]) -> str:
    note = "Photos: " + "; ".join(credits)
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{STYLE}</style></head><body>{body}'
            f'<div class="credit">{note}</div></body></html>')


def cover_html() -> str:
    body = f"""
      <div style="position:absolute;left:110px;top:90px;width:520px">
        <div class="head">{LOGO}<h1>Palette Thief</h1></div>
        <p class="sub" style="font-size:36px;line-height:1.3;margin-top:34px">Take the colours of any image.<br>
          Repaint other images in them.</p>
        <img src="{url("painting.jpg")}" style="display:block;margin-top:44px;width:330px;border-radius:18px">
        <div class="chips" style="width:330px;margin-top:16px">{chips()}</div>
        <div style="font-size:26px;color:#9da1b4;margin-top:14px">A painting's colours</div>
      </div>
      <div style="position:absolute;left:700px;top:150px;font-size:72px;color:#6c7089;top:470px">→</div>
      {split("church.jpg", "church-after.jpg", "position:absolute;left:800px;top:150px;width:1010px;height:758px")}
    """
    return page(body, DATA["credits"][:2])


def carousel_church_html() -> str:
    body = f"""
      <div style="position:absolute;left:100px;top:70px">
        <h2>Detail kept, colours changed</h2>
        <p class="sub">The church photo, repainted in the colours of an 1892 painting.</p>
      </div>
      <div style="position:absolute;left:100px;top:250px;display:flex;gap:40px">
        <figure style="margin:0"><img src="{url("church.jpg")}" style="width:840px;border-radius:20px;display:block">
          <figcaption style="font-size:28px;color:#9da1b4;margin-top:16px">Before</figcaption></figure>
        <figure style="margin:0"><img src="{url("church-after.jpg")}" style="width:840px;border-radius:20px;display:block">
          <figcaption style="font-size:28px;color:#ffc878;margin-top:16px">After</figcaption></figure>
      </div>
    """
    return page(body, DATA["credits"][:2])


def carousel_montage_html() -> str:
    cells = "".join(split(f"montage-{i}.jpg", f"montage-{i}-after.jpg", "width:500px;height:333px", tags=False)
                    for i in range(6))
    body = f"""
      <div style="position:absolute;left:100px;top:70px;right:100px;display:flex;justify-content:space-between;
                  align-items:flex-end">
        <div><h2>One palette, every image</h2>
          <p class="sub">Select several images and repaint them all at once. Left half before, right half after.</p></div>
        <div class="chips" style="width:360px">{chips()}</div>
      </div>
      <div style="position:absolute;left:170px;top:250px;display:grid;grid-template-columns:repeat(3,500px);gap:40px 40px">
        {cells}
      </div>
    """
    return page(body, [DATA["credits"][0]] + DATA["credits"][2:])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        tab = browser.new_page(viewport={"width": 128, "height": 128})
        sized = LOGO.replace("<svg ", '<svg style="width:128px;height:128px;display:block" ', 1)
        tab.set_content(f'<body style="margin:0">{sized}</body>')
        tab.screenshot(path=str(OUT / "icon.png"), omit_background=True)
        tab = browser.new_page(viewport={"width": 1920, "height": 1080})
        for name, html in (("cover.png", cover_html()), ("carousel-1.png", carousel_church_html()),
                           ("carousel-2.png", carousel_montage_html())):
            tab.set_content(html)
            tab.screenshot(path=str(OUT / name))
        browser.close()
    for name in ("icon.png", "cover.png", "carousel-1.png", "carousel-2.png"):
        img = Image.open(OUT / name)
        print(f"wrote figma/assets/{name} ({img.width} x {img.height})")


if __name__ == "__main__":
    main()
