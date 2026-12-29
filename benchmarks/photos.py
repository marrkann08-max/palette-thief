"""Real photographs: Palette Thief against other palette and recolouring methods, plus speed and memory.

    pip install -e . --group bench      # or: pip install -e . colorthief scikit-learn
    python benchmarks/photos.py

Scores every method on the 100 public-domain / CC0 photos listed in benchmarks/photo_set.json
(downloaded from Wikimedia Commons once and checked by SHA-256), then writes the full tables
to benchmarks/photos.md and the summary tables into BENCHMARKS.md (or README.md), between the
<!-- photos:... --> markers, so the two can never disagree. The README figure,
assets/photos.jpg, uses five photos from a fixed scikit-image release.
"""
from __future__ import annotations

import hashlib
import io
import platform
import statistics
import sys
import time
import tracemalloc
import urllib.request
from importlib.metadata import version
from pathlib import Path

import numpy as np
from photo_set import load_set  # benchmarks/photo_set.py; this folder is on sys.path when run as a script
from PIL import Image, ImageDraw, ImageFont

from palette_thief import palette, posterise, transfer
from palette_thief.core import _box, ciede2000, lab_to_rgb, rgb_to_lab

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "benchmarks" / ".photos"
BASE = "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.19.3/skimage/data/"
FIGURE_PHOTOS = {  # name: (file, SHA-256, credit and licence as scikit-image documents them)
    "astronaut": ("astronaut.png", "88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5",
                  "Eileen Collins, NASA; public domain"),
    "coffee": ("coffee.png", "cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7",
               "Rachel Michetti, courtesy of Pikolo Espresso Bar; CC0"),
    "cat": ("chelsea.png", "596aa1e7cb875eb79f437e310381d26b338a81c2da23439704a73c4651e8c4bb",
            "Chelsea the cat, Stefan van der Walt; CC0"),
    "rocket": ("rocket.jpg", "c2dd0de7c538df8d111e479619b129464d0269d0ae5fd18ca91d33a7fdfea95c",
               "DSCOVR launch, SpaceX; public domain"),
    "hubble": ("hubble_deep_field.jpg", "3a19c5dd8a927a9334bb1229a6d63711b1c0c767fb27e2286e7c84a3e2c2f5f4",
               "Hubble eXtreme Deep Field, NASA; public domain"),
}
SIDE = 512   # every photo is scored at most 512 pixels across


def fetch(name: str) -> np.ndarray:
    file, sha, _ = FIGURE_PHOTOS[name]
    path = CACHE / file
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(BASE + file, timeout=60) as r:
            path.write_bytes(r.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise SystemExit(f"{path} does not match its recorded SHA-256; delete it and run again")
    return read(path)


def read(path: Path) -> np.ndarray:
    img = Image.open(path).convert("RGB")
    img.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    return np.asarray(img, dtype=float) / 255


def u8(img: np.ndarray) -> np.ndarray:
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)


# ---------- palette methods: each takes an RGB image and k, and returns (n, 3) RGB colours ----------

def pillow(method):
    def run(img, k):
        q = Image.fromarray(u8(img)).quantize(colors=k, method=method, dither=Image.Dither.NONE)
        pal = np.array(q.getpalette()[: 3 * 256]).reshape(-1, 3)
        return pal[np.unique(np.asarray(q))] / 255
    return run


def colorthief(img, k):
    from colorthief import ColorThief
    buf = io.BytesIO()
    Image.fromarray(u8(img)).save(buf, "PNG")
    # colorthief can return fewer colours than asked for; ask for more until there are k.
    for ask in range(k, k + 4):
        buf.seek(0)
        cols = ColorThief(buf).get_palette(color_count=ask, quality=1)
        if len(cols) >= k:
            return np.array(cols[:k]) / 255
    return np.array(cols) / 255


def sklearn_kmeans(space):
    def run(img, k):
        from sklearn.cluster import KMeans
        px = img.reshape(-1, 3)
        px = px[np.random.default_rng(0).choice(len(px), min(6000, len(px)), replace=False)]
        x = rgb_to_lab(px) if space == "lab" else px
        c = KMeans(n_clusters=k, random_state=0).fit(x).cluster_centers_
        return lab_to_rgb(c) if space == "lab" else np.clip(c, 0, 1)
    return run


PALETTE_METHODS = {
    "Palette Thief (k-means++ in Lab)": lambda img, k: palette(img, k)[0],
    "Palette Thief, vivid 0.5": lambda img, k: palette(img, k, vivid=0.5)[0],
    "Palette Thief, vivid 1": lambda img, k: palette(img, k, vivid=1)[0],
    "Palette Thief, clustering in OKLab": lambda img, k: palette(img, k, "oklab")[0],
    "Palette Thief, clustering in RGB": lambda img, k: palette(img, k, "rgb")[0],
    "scikit-learn KMeans in Lab": sklearn_kmeans("lab"),
    "scikit-learn KMeans in RGB": sklearn_kmeans("rgb"),
    "Pillow median cut": pillow(Image.Quantize.MEDIANCUT),
    "Pillow maximum coverage": pillow(Image.Quantize.MAXCOVERAGE),
    "Pillow fast octree": pillow(Image.Quantize.FASTOCTREE),
    "colorthief (modified median cut)": colorthief,
}


def palette_error(img: np.ndarray, colours: np.ndarray, n: int = 20000) -> float:
    """Mean CIEDE2000 from each pixel to its closest palette colour: how well the palette can redraw the photo.

    Scored on a fixed sample of n pixels (the same pixels for every method), which keeps the
    1,800 scorings of the benchmark to minutes; on a whole photo the mean moves by about 0.01.
    """
    px = img.reshape(-1, 3)
    if len(px) > n:
        px = px[np.random.default_rng(0).choice(len(px), n, replace=False)]
    return float(ciede2000(rgb_to_lab(px)[:, None], rgb_to_lab(colours)[None]).min(1).mean())


def vivid_error(img: np.ndarray, colours: np.ndarray, top: float = 0.02, n: int = 20000) -> float:
    """Mean CIEDE2000 from the photo's most colourful pixels (top 2% by chroma) to their closest palette colour.

    Small, striking colours (a red flower, a yellow sign) are what an area-weighted palette tends to
    leave out; this score says how well a palette keeps them.
    """
    lab = rgb_to_lab(img.reshape(-1, 3))
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    sel = lab[chroma >= np.quantile(chroma, 1 - top)]
    if len(sel) > n:
        sel = sel[np.random.default_rng(0).choice(len(sel), n, replace=False)]
    return float(ciede2000(sel[:, None], rgb_to_lab(colours)[None]).min(1).mean())


def timed(fn, repeat=3):
    times = []
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t)
    return out, statistics.median(times)


# ---------- recolouring methods: each repaints target in source's colours ----------

def reinhard(target, source):
    """Reinhard et al. (2001): match each Lab channel's mean and spread to the source's."""
    t, s = rgb_to_lab(target), rgb_to_lab(source)
    mt, st = t.reshape(-1, 3).mean(0), t.reshape(-1, 3).std(0) + 1e-6
    ms, ss = s.reshape(-1, 3).mean(0), s.reshape(-1, 3).std(0)
    return lab_to_rgb((t - mt) / st * ss + ms)


def histogram_match(target, source):
    """Match each Lab channel's whole distribution to the source's (per-channel histogram matching)."""
    t, s = rgb_to_lab(target), rgb_to_lab(source)
    out = np.empty_like(t)
    for c in range(3):
        tv = t[..., c].ravel()
        ranks = np.argsort(np.argsort(tv, kind="stable"), kind="stable") / max(len(tv) - 1, 1)
        sv = np.sort(s[..., c].ravel())
        out[..., c] = np.interp(ranks, np.linspace(0, 1, len(sv)), sv).reshape(t.shape[:2])
    return lab_to_rgb(out)


def pitie_idt(target, source, iters=20, seed=0):
    """Pitié, Kokaram and Dahyot's iterative distribution transfer (2005, 2007): rotate the Lab colour
    cloud at random, match each rotated axis's 1-D distribution to the source's, repeat. It converges
    to the source's whole 3-D colour distribution (without their optional grain-reducing step)."""
    rng = np.random.default_rng(seed)
    t = rgb_to_lab(target).reshape(-1, 3).copy()
    s = rgb_to_lab(source).reshape(-1, 3)
    s = s[rng.choice(len(s), min(len(s), 50000), replace=False)]
    q = np.linspace(0, 1, 512)
    for _ in range(iters):
        rot, _ = np.linalg.qr(rng.normal(size=(3, 3)))
        tp, sp = t @ rot, s @ rot
        for c in range(3):
            tq, sq = np.quantile(tp[:, c], q), np.quantile(sp[:, c], q)
            tq = np.maximum.accumulate(tq + np.arange(len(q)) * 1e-9)   # strictly increasing for interp
            tp[:, c] = np.interp(tp[:, c], tq, sq)
        t = tp @ rot.T
    return lab_to_rgb(t.reshape(target.shape))


def _sqrtm(m):
    w, v = np.linalg.eigh((m + m.T) / 2)
    return (v * np.sqrt(np.clip(w, 0, None))) @ v.T


def mkl(target, source):
    """Pitié and Kokaram's linear Monge-Kantorovich transfer (2007): the optimal-transport map between
    two Gaussians fitted to the Lab colour clouds, so means and full covariances match."""
    t, s = rgb_to_lab(target).reshape(-1, 3), rgb_to_lab(source).reshape(-1, 3)
    mt, ms = t.mean(0), s.mean(0)
    ct, cs = np.cov(t.T) + 1e-6 * np.eye(3), np.cov(s.T) + 1e-6 * np.eye(3)
    rt = _sqrtm(ct)
    rti = np.linalg.inv(rt)
    tmap = rti @ _sqrtm(rt @ cs @ rt) @ rti
    return lab_to_rgb(((t - mt) @ tmap.T + ms).reshape(target.shape))


def ours(**options):
    def run(target, source):
        colours, shares = palette(source, 6)
        return transfer(target, colours, source_shares=shares, **options)
    return run


def blend(method, amount):
    """Any method at part strength: the result mixed with the original in Lab."""
    def run(target, source):
        return lab_to_rgb((1 - amount) * rgb_to_lab(target) + amount * rgb_to_lab(method(target, source)))
    return run


OURS = "Palette Thief (optimal transport)"
TRANSFER_METHODS = {
    OURS: ours(),
    "Palette Thief, lightness followed fully": ours(lightness=1),
    "Palette Thief, lightness kept": ours(lightness=0),
    "Palette Thief at strength 0.5": ours(strength=0.5),
    "Palette Thief, not smoothed": ours(smooth=False),
    "Palette Thief 0.1 (pairing by lightness rank)": ours(match="rank", lightness=1),
    "Palette Thief, pairing by lightness rank": ours(match="rank"),
    "Palette Thief, gamut clipped": ours(gamut="clip"),
    "Reinhard colour transfer": reinhard,
    "Reinhard at 50%": blend(reinhard, 0.5),
    "Lab histogram matching": histogram_match,
    "Lab histogram matching at 50%": blend(histogram_match, 0.5),
    "Monge-Kantorovich linear (Pitié 2007)": mkl,
    "Monge-Kantorovich linear at 50%": blend(mkl, 0.5),
    "Iterative distribution transfer (Pitié 2005)": pitie_idt,
    "Iterative distribution transfer at 50%": blend(pitie_idt, 0.5),
}
# Rows that only take part in the ablation table, not the main comparison.
ABLATION = {
    "Palette Thief, pairing by lightness rank": "optimal transport → pairing by lightness rank",
    "Palette Thief, not smoothed": "guided-filter smoothing → none",
    "Palette Thief, gamut clipped": "gamut mapping → clipping",
    "Palette Thief, lightness followed fully": "lightness 0.5 → 1 (follow the palette fully)",
    "Palette Thief, lightness kept": "lightness 0.5 → 0 (keep the target's)",
}


def sliced_wasserstein(a, b, n_dirs=64, n=20000, seed=0):
    """How far apart two pictures' colour distributions are in Lab (average 1-D earth mover's distance over random directions)."""
    rng = np.random.default_rng(seed)
    pa = rgb_to_lab(a.reshape(-1, 3)[rng.choice(a.shape[0] * a.shape[1], n)])
    pb = rgb_to_lab(b.reshape(-1, 3)[rng.choice(b.shape[0] * b.shape[1], n)])
    dirs = rng.normal(size=(n_dirs, 3))
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    return float(np.mean([np.abs(np.sort(pa @ d) - np.sort(pb @ d)).mean() for d in dirs]))


def ssim_lightness(a, b, r=3):
    """Structural similarity of two pictures' lightness (7x7 windows): 1.0 means the same shading and edges."""
    x, y = rgb_to_lab(a)[..., 0], rgb_to_lab(b)[..., 0]
    c1, c2 = (0.01 * 100) ** 2, (0.03 * 100) ** 2
    mx, my = _box(x, r), _box(y, r)
    vx, vy, cxy = _box(x * x, r) - mx ** 2, _box(y * y, r) - my ** 2, _box(x * y, r) - mx * my
    return float((((2 * mx * my + c1) * (2 * cxy + c2)) / ((mx ** 2 + my ** 2 + c1) * (vx + vy + c2))).mean())


def edges_kept(a, b):
    """Correlation between the gradient magnitudes of two pictures' lightness: 1.0 means every edge is
    where it was, as strong relative to the others."""
    def grad(img):
        L = rgb_to_lab(img)[..., 0]
        gy, gx = np.gradient(L)
        return np.hypot(gx, gy).ravel()
    ga, gb = grad(a), grad(b)
    return float(np.corrcoef(ga, gb)[0, 1])


def grain(img):
    lightness = rgb_to_lab(img)[..., 0]
    return (lightness - _box(lightness, 1)).std()


# ---------- speed and memory ----------

def scale_test(base: np.ndarray):
    rows = []
    for mp, (w, h) in [(0.25, (600, 400)), (1, (1200, 800)), (4, (2400, 1600)), (12, (4200, 2800))]:
        img = np.asarray(Image.fromarray(u8(base)).resize((w, h), Image.Resampling.BICUBIC), dtype=float) / 255
        colours = palette(img, 6)[0]
        row = [f"{w} × {h} ({mp:g} MP)"]
        for fn in (lambda: palette(img, 6), lambda: posterise(img, colours), lambda: transfer(img, colours)):
            tracemalloc.start()
            t = time.perf_counter()
            fn()
            dt = time.perf_counter() - t
            peak = tracemalloc.get_traced_memory()[1] / 2 ** 20
            tracemalloc.stop()
            row.append(f"{dt:.2f} s, {peak:,.0f} MiB")
        rows.append(row)
        print(row)
    return rows, img.nbytes


# ---------- figure ----------

def figure(photos):
    pairs = [("coffee", "astronaut"), ("hubble", "cat"), ("rocket", "coffee")]
    tw, th, gap = 300, 200, 26
    font = ImageFont.load_default(size=14)
    out = Image.new("RGB", (tw * 4, (th + 18 + gap) * len(pairs)), (16, 18, 24))
    d = ImageDraw.Draw(out)

    def tile(img, x, y):
        im = Image.fromarray(u8(img))
        im.thumbnail((tw, th), Image.Resampling.LANCZOS)
        out.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))

    for r, (src, tgt) in enumerate(pairs):
        y = r * (th + 18 + gap)
        colours, shares = palette(photos[src], 6)
        tile(photos[src], 0, y)
        x = 0.0
        for c, sh in zip(colours, shares):
            d.rectangle([int(x), y + th + 2, int(x + sh * tw), y + th + 16], fill=tuple(u8(c)))
            x += sh * tw
        tile(photos[tgt], tw, y)
        tile(transfer(photos[tgt], colours, source_shares=shares), tw * 2, y)
        tile(posterise(photos[tgt], colours), tw * 3, y)
        labels = [f"{src}: its 6 colours", f"{tgt}: original", f"{tgt} in {src} colours", f"{tgt}, {src}'s 6 colours only"]
        for i, text in enumerate(labels):
            d.text((tw * i + 4, y + th + 20), text, fill=(200, 205, 220) if i != 2 else (255, 200, 120), font=font)
    out.save(ROOT / "assets" / "photos.jpg", quality=88)


def vivid_figure(entries, photos, n: int = 3) -> list[str]:
    """assets/vivid.jpg: the n photos where vivid=1 helps most, each with its 6 colours at vivid 0 and 1.

    Returns the credit line for each photo, for the README.
    """
    gain = [vivid_error(img, palette(img, 6)[0]) - vivid_error(img, palette(img, 6, vivid=1)[0]) for img in photos]
    pick = list(np.argsort(gain)[::-1][:n])
    tw, th, sw, gap = 300, 200, 44, 14
    font = ImageFont.load_default(size=14)
    out = Image.new("RGB", (tw + 2 * (6 * sw + gap) + gap, 24 + n * (th + gap)), (16, 18, 24))
    d = ImageDraw.Draw(out)
    for c, text in enumerate(["vivid 0 (colours by area)", "vivid 1 (favour colourful pixels)"]):
        d.text((tw + gap + c * (6 * sw + gap), 4), text, fill=(200, 205, 220), font=font)
    for r, i in enumerate(pick):
        y = 24 + r * (th + gap)
        im = Image.fromarray(u8(photos[i]))
        im.thumbnail((tw, th), Image.Resampling.LANCZOS)
        out.paste(im, ((tw - im.width) // 2, y + (th - im.height) // 2))
        for c, v in enumerate((0, 1)):
            for j, colour in enumerate(palette(photos[i], 6, vivid=v)[0]):
                x = tw + gap + c * (6 * sw + gap) + j * sw
                d.rectangle([x, y + th // 2 - 40, x + sw - 4, y + th // 2 + 40], fill=tuple(u8(colour)))
    out.save(ROOT / "assets" / "vivid.jpg", quality=88)
    return [f"[{entries[i][0]['title'].removeprefix('File:').rsplit('.', 1)[0]}]({entries[i][0]['page']}) by "
            f"{entries[i][0]['author']} ({entries[i][0]['licence']})" for i in pick]


def cpu_name() -> str:
    if platform.system() == "Windows":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "an unknown CPU"


def main():
    entries = load_set()
    photos = [read(path) for _, path in entries]
    n = len(photos)
    print(f"{n} photos", file=sys.stderr)
    def ci(values, reps=2000):
        """Mean and the half-width of its 95% bootstrap confidence interval, resampling photos (same resamples every time)."""
        v = np.asarray(values, dtype=float)
        means = v[np.random.default_rng(1).integers(0, len(v), (reps, len(v)))].mean(1)
        lo, hi = np.percentile(means, [2.5, 97.5])
        return v.mean(), (hi - lo) / 2

    env = (f"Python {sys.version.split()[0]}, NumPy {np.__version__}, Pillow {version('Pillow')}, "
           f"scikit-learn {version('scikit-learn')}, colorthief {version('colorthief')}, on {platform.system()} "
           f"with an {cpu_name()}.")
    md = ["# Real photographs", "",
          f"{n} photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random and frozen in "
          "[photo_set.json](photo_set.json) (see [photo_set.py](photo_set.py) for how). Each is scored at most "
          f"{SIDE} pixels across. {env}", "",
          "Numbers after ± are the half-width of a 95% bootstrap confidence interval over the photos.", ""]
    readme = {}

    # ---------- palettes ----------
    ours_palette = "Palette Thief (k-means++ in Lab)"
    errs = {k: {} for k in (6, 10)}
    times = {k: {} for k in (6, 10)}
    vivid = {}
    for k in (6, 10):
        for name, fn in PALETTE_METHODS.items():
            e, t = [], []
            v = []
            for img in photos:
                cols, dt = timed(lambda: fn(img, k), repeat=1)
                e.append(palette_error(img, cols))
                t.append(dt)
                if k == 6:
                    v.append(vivid_error(img, cols))
            errs[k][name], times[k][name] = np.array(e), np.array(t)
            if k == 6:
                vivid[name] = np.array(v)
            print(f"palettes, {k} colours: {name}: {np.mean(e):.3f}", file=sys.stderr, flush=True)
    order = sorted(PALETTE_METHODS, key=lambda m: errs[6][m].mean())

    def cell(k, m):
        mean, half = ci(errs[k][m])
        text = f"{mean:.2f} ± {half:.2f}"
        return f"**{text}**" if m == min(errs[k], key=lambda x: errs[k][x].mean()) else text

    def wins(m):
        if m == ours_palette:
            return ""
        return " / ".join(f"{np.mean(errs[k][ours_palette] < errs[k][m]):.0%}" for k in (6, 10))

    best_vivid = min(vivid, key=lambda m: vivid[m].mean())

    def vivid_cell(m):
        mean, half = ci(vivid[m])
        return f"**{mean:.2f} ± {half:.2f}**" if m == best_vivid else f"{mean:.2f} ± {half:.2f}"

    table = ["| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) | Time per photo |",
             "| --- | --- | --- | --- | --- | --- |"]
    for m in order:
        label = f"**{m}**" if m == ours_palette else m
        table.append(f"| {label} | {cell(6, m)} | {cell(10, m)} | {wins(m)} | {vivid_cell(m)} | {times[6][m].mean() * 1000:.0f} ms |")
    readme["palettes"] = table
    md += ["## Palettes", "",
           "Each method's palette redraws the photo: every pixel takes its closest palette colour, judged by CIEDE2000, "
           "and the score is the mean CIEDE2000 left over (lower is better; about 1 is the smallest difference people notice). "
           "Every method is scored the same way, so the comparison is of palettes alone. \"Palette Thief closer on\" is the share "
           "of photos where Palette Thief's palette leaves less error than that method's. \"Vivid colours\" is the same score on "
           "each photo's most colourful 2% of pixels, which area-weighted palettes tend to leave out. "
           "Time is one run per photo at 6 colours.",
           "", *table, "",
           "Per photo, 6 colours:", "",
           "| Photo | " + " | ".join(m.split(" (")[0] for m in order) + " |",
           "| --- |" + " --- |" * len(order)]
    for i, (e, _) in enumerate(entries):
        best = min(errs[6][m][i] for m in order)
        md.append(f"| [{e['title'].removeprefix('File:')[:50]}]({e['page']}) | "
                  + " | ".join(f"**{errs[6][m][i]:.2f}**" if errs[6][m][i] == best else f"{errs[6][m][i]:.2f}" for m in order)
                  + " |")

    # ---------- recolouring ----------
    pairs, rng = [], np.random.default_rng(0)   # its own generator, so the pairs don't depend on anything before
    while len(pairs) < 100:
        s, t = (int(x) for x in rng.choice(n, 2, replace=False))
        if (s, t) not in pairs:
            pairs.append((s, t))
    base = np.array([sliced_wasserstein(photos[t], photos[s]) for s, t in pairs])
    d0 = ci(base)
    table = ["| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain | Time per photo (median) |",
             "| --- | --- | --- | --- | --- | --- |",
             f"| (photo left as it is) | {d0[0]:.1f} ± {d0[1]:.1f} | 1.000 | 1.000 | 1.00× | |"]
    scores, per_pair, rows_by_name = {}, {}, {}
    for name, fn in TRANSFER_METHODS.items():
        dist, struct, edge, gr, ts = [], [], [], [], []
        for s, t in pairs:
            out, dt = timed(lambda: fn(photos[t], photos[s]), repeat=1)
            dist.append(sliced_wasserstein(out, photos[s]))
            struct.append(ssim_lightness(out, photos[t]))
            edge.append(edges_kept(out, photos[t]))
            gr.append(grain(out) / grain(photos[t]))
            ts.append(dt)
        (dm, dh), (sm, sh), (em, eh), gm = ci(dist), ci(struct), ci(edge), float(np.mean(gr))
        label = f"**{name}**" if name == OURS else name
        row = f"| {label} | {dm:.1f} ± {dh:.1f} | {sm:.3f} ± {sh:.3f} | {em:.3f} ± {eh:.3f} | {gm:.2f}× | {np.median(ts):.2f} s |"
        rows_by_name[name] = row
        if name not in ABLATION or name in ("Palette Thief, not smoothed", "Palette Thief, lightness followed fully",
                                            "Palette Thief, lightness kept"):
            table.append(row)
        scores[name] = (dm, sm)
        per_pair[name] = {"distance": dist, "ssim": struct, "edges": edge, "grain": gr, "seconds": ts}
        print(f"recolouring: {name}: {dm:.1f} {sm:.3f} {em:.3f} {gm:.2f}", file=sys.stderr, flush=True)
    readme["recolouring"] = table

    # Ablation: switch off one part of the default at a time, with each change's paired confidence interval.
    ab = ["| Change from the default | Colour distance ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |",
          "| --- | --- | --- | --- | --- |"]
    base_pp = per_pair[OURS]
    for name, what in ABLATION.items():
        cells = []
        for key, fmt in (("distance", "{:+.2f}"), ("ssim", "{:+.3f}"), ("edges", "{:+.3f}"), ("grain", "{:+.2f}×")):
            diff = np.array(per_pair[name][key]) - np.array(base_pp[key])
            m, h = ci(diff)
            sig = "" if abs(m) > h else " (n.s.)"
            cells.append(fmt.format(m) + f" ± {h:.{3 if key in ('ssim', 'edges') else 2}f}{sig}")
        ab.append(f"| {what} | " + " | ".join(cells) + " |")
    readme["ablation"] = ab
    import json as _json
    (ROOT / "docs" / "results.json").write_text(_json.dumps({
        "pairs": [[entries[s][0]["title"], entries[t][0]["title"]] for s, t in pairs],
        "baseline_distance": base.tolist(), "methods": per_pair, "default": OURS,
        "environment": env,
    }), encoding="utf-8")
    start = (d0[0], 1.0, "", "")
    sc = lambda name, label, where: (*scores[name], label, where)   # noqa: E731
    tradeoff_svg({
        "Palette Thief": [start, sc("Palette Thief at strength 0.5", "strength 0.5", "above"), sc(OURS, "default", "left"),
                          sc("Palette Thief, lightness followed fully", "lightness 1", "left")],
        "Reinhard": [start, sc("Reinhard at 50%", "", ""), sc("Reinhard colour transfer", "", "")],
        "Histogram matching": [start, sc("Lab histogram matching at 50%", "", ""), sc("Lab histogram matching", "", "")],
        "Monge-Kantorovich": [start, sc("Monge-Kantorovich linear at 50%", "", ""),
                              sc("Monge-Kantorovich linear (Pitié 2007)", "", "")],
        "Iterative distribution": [start, sc("Iterative distribution transfer at 50%", "", ""),
                                   sc("Iterative distribution transfer (Pitié 2005)", "", "")],
    }, ROOT / "assets" / "tradeoff.svg")
    md += ["", "## Recolouring", "",
           f"{len(pairs)} pairs of photos drawn at random (seed 0): the target is repainted in the source's colours. "
           "Three things matter, and they pull against each other:", "",
           "- **Colour distance to the source** (lower is better): how far the result's colours are from the source photo's, "
           "as the sliced Wasserstein distance between their Lab colour distributions.",
           "- **Structure kept** (higher is better): SSIM between the result's lightness and the original's, in 7 × 7 windows. "
           "1.0 means the shading and edges are untouched.",
           "- **Edges kept** (higher is better): correlation between the gradient magnitudes of the result's lightness and "
           "the original's.",
           "- **Grain**: fine detail in the result's lightness as a multiple of the original's (1.0 = unchanged).", "",
           "Every method can be dialled back (Palette Thief with `strength` or `lightness`, the others by mixing their result "
           "with the original), so compare methods at similar structure, not only at full strength.", "",
           *table, "", "### Ablation", "",
           "Each row switches off one part of the default and reports the change in each score, averaged over the same "
           "pairs, with a 95% bootstrap interval; (n.s.) marks a change smaller than its interval.", "", *ab]

    # ---------- speed and memory ----------
    rows, _ = scale_test(fetch("astronaut"))
    table = ["| Image | `palette` | `posterise` | `transfer` |", "| --- | --- | --- | --- |"]
    table += ["| " + " | ".join(r) + " |" for r in rows]
    readme["speed"] = table
    md += ["", "## Speed and memory", "",
           "The astronaut photo from scikit-image resized to each size; one run each, 6 colours. Memory is the peak that Python's "
           "tracemalloc sees on top of the input image, so it includes the result (a 12 MP picture is 269 MiB as float64 RGB). "
           + env, "", *table]

    (ROOT / "benchmarks" / "photos.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    readme["vivid-credits"] = ["<sub>Photos: " + "; ".join(vivid_figure(entries, photos)) + ".</sub>"]
    fill_readme(readme)
    figure({name: fetch(name) for name in FIGURE_PHOTOS})


def tradeoff_svg(curves: dict[str, list[tuple[float, float, str, str]]], path: Path) -> None:
    """Colour distance against structure kept, one line per method, as a static SVG.

    ``curves`` maps a method to its settings as (distance, ssim, label, where), from gentlest to
    strongest; ``where`` puts the label "left", "right" (below the point) or "above" (to its left), away from the lines.
    Colours are the first five slots of a colour-blind-checked categorical order (validated for
    adjacent lines). The legend names every line, so colour never carries the identity alone; only the
    first method's settings are labelled on the chart, and a note explains the others' points.
    """
    colours = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]
    W, H, left, right, top, bottom = 760, 470, 64, 40, 70, 56
    xs = [d for c in curves.values() for d, *_ in c]
    ys = [q for c in curves.values() for _, q, *_ in c]
    x0, x1 = 0, np.ceil(max(xs) / 2) * 2
    y0, y1 = np.floor(min(ys) * 20) / 20, 1.0
    X = lambda v: left + (v - x0) / (x1 - x0) * (W - left - right)   # noqa: E731
    Y = lambda v: top + (y1 - v) / (y1 - y0) * (H - top - bottom)    # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           'font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="12">',
           '<title>Colour distance to the source against structure kept, for each recolouring method</title>',
           f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    for v in np.arange(x0, x1 + 1e-9, 2):
        out.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top}" y2="{H - bottom}" stroke="#ececec"/>')
        out.append(f'<text x="{X(v):.1f}" y="{H - bottom + 18}" text-anchor="middle" fill="#666666">{v:g}</text>')
    for v in np.arange(y0, y1 + 1e-9, 0.05):
        out.append(f'<line x1="{left}" x2="{W - right}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#ececec"/>')
        out.append(f'<text x="{left - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" fill="#666666">{v:.2f}</text>')
    out += [f'<text x="{(left + W - right) / 2:.0f}" y="{H - 14}" text-anchor="middle" fill="#191919">'
            'Colour distance to the source photo (lower is closer)</text>',
            f'<text transform="translate(18 {(top + H - bottom) / 2:.0f}) rotate(-90)" text-anchor="middle" fill="#191919">'
            'Structure kept, SSIM (higher is better)</text>',
            f'<text x="{left}" y="{top - 44}" fill="#191919" font-weight="600">Better is up and to the left</text>',
            f'<text x="{left}" y="{H - bottom - 10}" fill="#666666" font-size="11" dx="{W - left - right - 6}" text-anchor="end">'
            'Each line runs from full strength (lowest point) through 50% to the untouched photo (top right)</text>']
    lx = left
    for name, colour in zip(curves, colours):   # legend
        out.append(f'<line x1="{lx}" x2="{lx + 16}" y1="{top - 22}" y2="{top - 22}" stroke="{colour}" stroke-width="3"/>')
        out.append(f'<text x="{lx + 21}" y="{top - 18}" fill="#191919">{name}</text>')
        lx += 30 + 7 * len(name)
    for pts, colour in zip(curves.values(), colours):
        line = " ".join(f"{X(d):.1f},{Y(q):.1f}" for d, q, *_ in pts)
        out.append(f'<polyline points="{line}" fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round"/>')
        for d, q, label, where in pts:
            out.append(f'<circle cx="{X(d):.1f}" cy="{Y(q):.1f}" r="5" fill="{colour}" stroke="#ffffff" stroke-width="2"/>')
            dx, dy, anchor = {"left": (-10, 4, "end"), "right": (9, 17, "start"), "above": (-8, -10, "end")}.get(where, (0, 0, ""))
            if label:
                out.append(f'<text x="{X(d) + dx:.1f}" y="{Y(q) + dy:.1f}" text-anchor="{anchor}" fill="#666666" '
                           f'font-size="11">{label}</text>')
    out.append("</svg>")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


REPORT_FILES = ("README.md", "BENCHMARKS.md")


def fill_readme(blocks: dict[str, list[str]]) -> None:
    """Replace the text between <!-- photos:NAME --> and <!-- /photos:NAME -->.

    Each block lives in exactly one of README.md (the summary) and BENCHMARKS.md (the full report).
    """
    texts = {name: (ROOT / name).read_text(encoding="utf-8") for name in REPORT_FILES if (ROOT / name).exists()}
    for name, lines in blocks.items():
        start, end = f"<!-- photos:{name} -->", f"<!-- /photos:{name} -->"
        homes = [f for f, t in texts.items() if t.count(start) == 1 and t.count(end) == 1]
        if len(homes) != 1 or sum(t.count(start) for t in texts.values()) != 1:
            raise SystemExit(f"exactly one of {', '.join(REPORT_FILES)} needs one {start} ... {end} pair")
        before, rest = texts[homes[0]].split(start)
        _, after = rest.split(end)
        texts[homes[0]] = before + start + "\n" + "\n".join(lines) + "\n" + end + after
    for name, text in texts.items():
        (ROOT / name).write_text(text, encoding="utf-8")

if __name__ == "__main__":
    main()
