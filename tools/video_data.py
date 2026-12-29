"""Export everything the launch video (video/, Remotion) shows, computed by Palette Thief itself.

Writes video/public/: the pictures and their repaints, data.json (the painting's pixels in CIELAB, every
k-means++ step, the palette, the optimal transport plan), app.mp4 (a 2x recording of the browser app, driven by
Playwright) with app.json (when each shot starts and where its subject is on screen), and music.wav (the
soundtrack with sound effects on the cuts, from tools/soundtrack.py and video/src/timeline.json).

    pip install -e . --group video && playwright install chromium
    python benchmarks/photos.py          # once, to download the benchmark photos
    python tools/video_data.py
    cd video && npm install && npm run render
"""
from __future__ import annotations

import functools
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soundtrack  # noqa: E402

from palette_thief import load_image, palette, posterise, rgb_to_lab, transfer  # noqa: E402
from palette_thief.core import _pooled_sample, _sq_dists, kmeans, kmeans_pp_init, lab_to_rgb, transport_plan  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PHOTOS = ROOT / "benchmarks" / ".photos" / "commons"
OUT = ROOT / "video" / "public"
TIMELINE = json.loads((ROOT / "video" / "src" / "timeline.json").read_text(encoding="utf-8"))

SOURCE = "_Albi_Sous-Bois_Le_Huelgoate_-_Paul_S_rusier_1892_MTL.inv.392.jpg"
TARGET = "_.jpg"                       # "Речная церковь" (River church)
MONTAGE = ["Halle_Hafenbahnbr_cke_April_2026_6.jpg", "Linie_66_Reumannplatz_1.JPG", "Chimenea_Alcal_de_Guadaira2-Sevilla.JPG",
           "Pikisaari_20060402.JPG", "Marktbreit_BW_9.jpg", "1961_Hino_BH15.jpg"]


def u8(img: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))


def hexof(c) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(np.clip(np.asarray(c, dtype=float), 0, 1) * 255 + 0.5).astype(int))


def save(img: np.ndarray, name: str, side: int = 1920) -> None:
    im = u8(img)
    im.thumbnail((side, side), Image.Resampling.LANCZOS)
    im.save(OUT / name, quality=92)


def credits() -> list[str]:
    photos = {e["file"]: e for e in json.loads((ROOT / "benchmarks" / "photo_set.json").read_text(encoding="utf-8"))["photos"]}
    out = []
    for name in [SOURCE, TARGET, *MONTAGE]:
        e = photos[name]
        title = e["title"].removeprefix("File:").rsplit(".", 1)[0]
        out.append(f"{title} by {e['author'].split(' (')[0]} ({e['licence']})")
    return out


def data() -> dict:
    src = load_image(PHOTOS / SOURCE, max_side=1600)
    tgt = load_image(PHOTOS / TARGET, max_side=1600)
    colours, shares = palette(src, 6)
    save(src, "painting.jpg")
    save(tgt, "church.jpg")
    save(transfer(tgt, colours, source_shares=shares), "church-after.jpg")
    save(posterise(tgt, colours), "church-poster.jpg")
    for i, name in enumerate(MONTAGE):
        img = load_image(PHOTOS / name, max_side=1600)
        save(img, f"montage-{i}.jpg")
        save(transfer(img, colours, source_shares=shares), f"montage-{i}-after.jpg")

    # The painting's pixels: where each sits in the picture, and in CIELAB (a*, b* scaled to 0..1).
    rng = np.random.default_rng(3)
    n = 1800
    py, px = rng.integers(0, src.shape[0], n), rng.integers(0, src.shape[1], n)
    rgb = src[py, px]
    lab = rgb_to_lab(rgb)
    lo = float(min(lab[:, 1].min(), lab[:, 2].min()) - 8)
    hi = float(max(lab[:, 1].max(), lab[:, 2].max()) + 8)

    def plot(v):
        return [round((float(v[1]) - lo) / (hi - lo), 4), round(1 - (float(v[2]) - lo) / (hi - lo), 4)]

    dots = [{"x": round(float(x) / src.shape[1], 4), "y": round(float(y) / src.shape[0], 4), "p": plot(v), "c": hexof(c)}
            for x, y, v, c in zip(px, py, lab, rgb)]

    # k-means++ on the sample palette() uses, every step kept.
    x = rgb_to_lab(_pooled_sample(src, 6000, 0))
    centres = kmeans_pp_init(x, 6, np.random.default_rng(0))
    history = [centres]
    for _ in range(30):
        labels = _sq_dists(x, centres).argmin(1)
        new = np.array([x[labels == j].mean(0) if np.any(labels == j) else centres[j] for j in range(6)])
        done = np.allclose(new, centres, atol=1e-4)
        centres = new
        history.append(centres)
        if done:
            break
    order = np.argsort(-np.bincount(_sq_dists(x, centres).argmin(1), minlength=6), kind="stable")
    steps = [[{"p": plot(c), "c": hexof(lab_to_rgb(c))} for c in h[order]] for h in history]

    # The transport plan from the church's six colours to the palette.
    tx = rgb_to_lab(_pooled_sample(tgt, 6000, 0))
    tc, tl, _ = kmeans(tx, 6, seed=0)
    ts = np.bincount(tl, minlength=6) / len(tl)
    o = np.argsort(-ts)
    tc, ts = tc[o], ts[o]
    cost = (((tc[:, None] - rgb_to_lab(colours)[None]) ** 2) * np.array([3.0, 1.0, 1.0])).sum(-1)
    plan = transport_plan(ts, shares / shares.sum(), cost)
    return {
        "palette": [{"hex": hexof(c), "share": round(float(s), 4)} for c, s in zip(colours, shares)],
        "dots": dots,
        "steps": steps,
        "target": [{"hex": hexof(c), "share": round(float(s), 4)} for c, s in zip(lab_to_rgb(tc), ts)],
        "flows": [{"from": i, "to": j, "mass": round(float(plan[i, j]), 5)} for i in range(6) for j in range(6) if plan[i, j] > 1e-4],
        "sizes": {"painting": [src.shape[1], src.shape[0]], "church": [tgt.shape[1], tgt.shape[0]]},
        "credits": credits(),
    }


# ---------- the app, recorded at twice the resolution so the video can zoom in ----------

CURSOR_JS = """
(() => {
  const style = document.createElement('style');
  style.textContent = `
    #demo-cursor { position: fixed; z-index: 99999; width: 44px; height: 44px; margin: -22px 0 0 -22px; border-radius: 50%;
      background: rgba(255,255,255,.96); box-shadow: 0 0 0 6px rgba(51,140,237,.9), 0 12px 36px rgba(0,0,0,.55);
      pointer-events: none; transition: transform .12s; left: -60px; top: -60px; }
    #demo-cursor.down { transform: scale(.7); }
    html { scroll-behavior: smooth; } body { zoom: 2; }`;
  document.head.append(style);
  const c = document.createElement('div'); c.id = 'demo-cursor'; document.documentElement.append(c);
  addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', () => c.classList.add('down'), true);
  addEventListener('mouseup', () => c.classList.remove('down'), true);
})();
"""

VIEW = {"width": 2880, "height": 1620}    # the page is zoomed 2x: a 1440 x 810 layout, recorded sharp


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def record_app(work: Path) -> dict:
    import imageio_ffmpeg
    from playwright.sync_api import sync_playwright
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT / "docs")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = f"http://127.0.0.1:{server.server_address[1]}/"
    shots: list[dict] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport=VIEW, record_video_dir=str(work), record_video_size=VIEW)
            pg = ctx.new_page()
            t0 = time.monotonic()
            pg.goto(site)
            pg.wait_for_selector("#compare.ready", timeout=30000)
            pg.evaluate(CURSOR_JS)
            pg.mouse.move(1440, 800)
            pg.wait_for_timeout(300)
            start = time.monotonic() - t0

            def rect(sel: str) -> list[float]:
                b = pg.locator(sel).first.bounding_box()
                assert b
                return [round(b["x"] / VIEW["width"], 4), round(b["y"] / VIEW["height"], 4),
                        round(b["width"] / VIEW["width"], 4), round(b["height"] / VIEW["height"], 4)]

            def shot(name: str, focus: str | None) -> None:
                shots.append({"name": name, "at": round(time.monotonic() - t0 - start, 3), "focus": rect(focus) if focus else None})

            def glide(sel: str, dx: float = 0.5, dy: float = 0.5, steps: int = 16) -> tuple[float, float]:
                b = pg.locator(sel).first.bounding_box()
                assert b
                x, y = b["x"] + b["width"] * dx, b["y"] + b["height"] * dy
                pg.mouse.move(x, y, steps=steps)
                return x, y

            def repainted(extra: int = 250) -> None:
                pg.wait_for_timeout(150)
                pg.wait_for_function("document.querySelector('#status').textContent.includes('px in')", timeout=30000)
                pg.wait_for_timeout(extra)

            def scroll(sel: str, block: str = "center") -> None:
                pg.evaluate(f"document.querySelector('{sel}').scrollIntoView({{block: '{block}'}})")
                pg.wait_for_timeout(700)

            # 1. Load the two pictures.
            shot("load", None)
            glide("#swatches", 0.5, -2.0)
            pg.set_input_files("#file-source", str(OUT / "painting.jpg"))
            repainted(300)
            glide("#compare", 0.5, -1.0)
            pg.set_input_files("#file-target", str(OUT / "church.jpg"))
            repainted(500)
            # 2. Compare.
            scroll("#compare")
            shot("compare", "#compare")
            b = pg.locator("#compare").bounding_box()
            assert b
            y = b["y"] + b["height"] * 0.55
            pg.mouse.move(b["x"] + b["width"] * 0.5, y, steps=10)
            pg.mouse.down()
            for to in (0.12, 0.9, 0.5):
                pg.mouse.move(b["x"] + b["width"] * to, y, steps=24)
            pg.mouse.up()
            pg.wait_for_timeout(300)
            # 3. The palette: auto size, then lock a colour.
            scroll("#swatches")
            shot("palette", "#swatches")
            glide("#auto-k")
            pg.click("#auto-k")
            repainted(400)
            glide("[data-lock='0']")
            pg.click("[data-lock='0']")
            pg.wait_for_timeout(600)
            # 4. Export.
            scroll("#code")
            shot("export", "#code")
            for fmt in ("tokens", "tailwind", "ase"):
                glide(f"[data-fmt='{fmt}']")
                pg.click(f"[data-fmt='{fmt}']")
                pg.wait_for_timeout(650)
            # 5. Contrast.
            scroll("#contrast")
            shot("contrast", "#contrast")
            fail = pg.locator("#contrast td button:not([disabled])").filter(has_text="✕").first
            b = fail.bounding_box()
            assert b
            pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=16)
            fail.click()
            pg.wait_for_timeout(1500)
            length = time.monotonic() - t0 - start
            video = pg.video
            ctx.close()
            browser.close()
            assert video
            raw = Path(video.path())
    finally:
        server.shutdown()
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-i", str(raw),
                    "-t", f"{length:.2f}", "-c:v", "libx264", "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p",
                    "-r", "30", str(OUT / "app.mp4")], check=True)
    return {"length": round(length, 3), "view": VIEW, "shots": shots}


def main() -> None:
    if not (PHOTOS / SOURCE).exists():
        raise SystemExit("run python benchmarks/photos.py once first, to download the benchmark photos")
    OUT.mkdir(parents=True, exist_ok=True)
    d = data()
    (OUT / "data.json").write_text(json.dumps(d), encoding="utf-8")
    print("pictures and data written", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        app = record_app(Path(tmp))
    (OUT / "app.json").write_text(json.dumps(app, indent=1), encoding="utf-8")
    print(f"app recorded: {app['length']:.1f} s, shots {[(s['name'], s['at']) for s in app['shots']]}", flush=True)
    soundtrack.write(OUT / "music.wav", TIMELINE)
    shutil.copy(ROOT / "docs" / "icons" / "icon-512.png", OUT / "logo.png")
    print("music written")


if __name__ == "__main__":
    main()
