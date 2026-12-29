"""Real photographs: Palette Thief against other palette and recolouring methods, with paired statistics, plus speed and memory.

    pip install -e . --group bench      # or: pip install -e . colorthief scikit-learn scipy
    python benchmarks/photos.py         # all 1,000 photos, using every CPU but one
    python benchmarks/photos.py --limit 20 --report scratch.md --no-docs    # a quick smoke run

Scores every method on the 1,000 public-domain / CC0 photos listed in benchmarks/photo_set.json
(downloaded from Wikimedia Commons once and checked by SHA-256; PALETTE_PHOTOS can point at an
existing download, see photo_set.py). The photos come in two splits: "dev", the first 100, on which
every default was tuned, and "test", 900 photos added later and never used for tuning. Every table
is reported for each split separately; the test split is the headline.

Recolouring pairs are drawn within a split with a fixed seed: the split's photos are shuffled
(seed 0) and each photo is repainted in the colours of the next one in that order, so every photo is
a target once and a source once.

For each score, Palette Thief's default is compared with every other method on the same photos or
pairs: a Wilcoxon signed-rank test, the matched-pairs rank-biserial correlation and Cohen's d_z as
effect sizes, a bootstrap 95% interval of the median difference, and win / tie / loss counts, with
Holm's correction over all the comparisons of a split (see paired_stats.py). "Where others win"
lists the scores, and the kinds of photo, where another method is significantly better, using
simple measured image statistics (colourfulness, lightness, contrast, number of distinct hues).

Quality scores are computed in parallel (one process per CPU, single-threaded NumPy). Time and
memory are measured afterwards, one method at a time on a fixed subset, so they are not distorted
by the parallel load.

Writes benchmarks/photos.md, docs/results.json (per-pair scores on the test split) and the summary
tables into BENCHMARKS.md and README.md between the <!-- photos:... --> markers, so the two can
never disagree. The README figure, assets/photos.jpg, uses five photos from a fixed scikit-image release.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import pickle
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
import paired_stats as st
from chang2015 import chang2015
from photo_set import HEADERS, cached, load_set  # benchmarks/ is on sys.path when run as a script
from PIL import Image, ImageDraw, ImageFont

from palette_thief import palette, posterise, transfer
from palette_thief.core import _box, ciede2000, lab_to_rgb, rgb_to_lab

ROOT = Path(__file__).resolve().parent.parent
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
SPLITS = ("test", "dev")   # the test split is the headline; dev is where the defaults were tuned
SPLIT_NAMES = {"test": "test split (held out, never used for tuning)", "dev": "development split (used while tuning the defaults)"}


def fetch(name: str) -> np.ndarray:
    file, sha, _ = FIGURE_PHOTOS[name]
    path = cached(file, sub="")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(BASE + file, headers=HEADERS), timeout=60) as r:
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


OURS_PALETTE = "Palette Thief (k-means++ in Lab)"
PALETTE_METHODS = {
    OURS_PALETTE: lambda img, k: palette(img, k)[0],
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
    scorings of the benchmark to minutes; on a whole photo the mean moves by about 0.01.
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
    """Reinhard, Ashikhmin, Gooch and Shirley (2001), "Color transfer between images": match each Lab
    channel's mean and spread to the source's. (They used lαβ; CIELAB is the common modern stand-in.)"""
    t, s = rgb_to_lab(target), rgb_to_lab(source)
    mt, st_ = t.reshape(-1, 3).mean(0), t.reshape(-1, 3).std(0) + 1e-6
    ms, ss = s.reshape(-1, 3).mean(0), s.reshape(-1, 3).std(0)
    return lab_to_rgb((t - mt) / st_ * ss + ms)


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
    """Pitié, Kokaram and Dahyot's iterative distribution transfer: "N-dimensional probability density
    function transfer and its application to colour transfer" (ICCV 2005) and "Automated colour grading
    using colour distribution transfer" (CVIU 107, 2007). Rotate the Lab colour cloud at random, match
    each rotated axis's 1-D distribution to the source's, repeat; it converges to the source's whole
    3-D colour distribution. Their optional grain-reducing post-process (2007, Sec. 4) is left out, so
    this row shows the raw distribution transfer."""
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
    """Pitié and Kokaram (2007), "The linear Monge-Kantorovitch linear colour mapping for example-based
    colour transfer" (IET CVMP): the optimal-transport map between two Gaussians fitted to the Lab
    colour clouds, so means and full covariances match."""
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


def mix(target, result, amount):
    """A result at part strength: mixed with the original in Lab."""
    return lab_to_rgb((1 - amount) * rgb_to_lab(target) + amount * rgb_to_lab(result))


def blend(method, amount):
    """Any method at part strength: the result mixed with the original in Lab."""
    def run(target, source):
        return mix(target, method(target, source), amount)
    return run


OURS = "Palette Thief (optimal transport)"
TRANSFER_METHODS = {
    OURS: ours(),
    "Palette Thief, Sinkhorn transport": ours(match="sinkhorn"),
    "Palette Thief, spatial 1": ours(spatial=1.0),
    "Palette Thief, lightness followed fully": ours(lightness=1),
    "Palette Thief, lightness kept": ours(lightness=0),
    "Palette Thief at strength 0.5": ours(strength=0.5),
    "Palette Thief, not smoothed": ours(smooth=False),
    "Palette Thief 0.1 (pairing by lightness rank)": ours(match="rank", lightness=1),
    "Palette Thief, pairing by lightness rank": ours(match="rank"),
    "Palette Thief, gamut clipped": ours(gamut="clip"),
    "Reinhard colour transfer": reinhard,
    "Lab histogram matching": histogram_match,
    "Monge-Kantorovich linear (Pitié 2007)": mkl,
    "Iterative distribution transfer (Pitié 2005)": pitie_idt,
    "Palette-based recolouring (Chang 2015)": chang2015,
}
# Other methods at 50%, made from the full-strength result above (so each is computed once per pair).
BLENDS = {
    "Reinhard at 50%": ("Reinhard colour transfer", 0.5),
    "Lab histogram matching at 50%": ("Lab histogram matching", 0.5),
    "Monge-Kantorovich linear at 50%": ("Monge-Kantorovich linear (Pitié 2007)", 0.5),
    "Iterative distribution transfer at 50%": ("Iterative distribution transfer (Pitié 2005)", 0.5),
    "Palette-based recolouring at 50%": ("Palette-based recolouring (Chang 2015)", 0.5),
}
ROW_ORDER = [OURS, "Palette Thief, Sinkhorn transport", "Palette Thief, spatial 1", "Palette Thief, lightness followed fully",
             "Palette Thief, lightness kept", "Palette Thief at strength 0.5", "Palette Thief, not smoothed",
             "Palette Thief 0.1 (pairing by lightness rank)", "Palette Thief, pairing by lightness rank", "Palette Thief, gamut clipped",
             "Reinhard colour transfer", "Reinhard at 50%", "Lab histogram matching", "Lab histogram matching at 50%",
             "Monge-Kantorovich linear (Pitié 2007)", "Monge-Kantorovich linear at 50%", "Iterative distribution transfer (Pitié 2005)",
             "Iterative distribution transfer at 50%", "Palette-based recolouring (Chang 2015)", "Palette-based recolouring at 50%"]
# Rows that only take part in the ablation table, not the main comparison.
ABLATION = {
    "Palette Thief, pairing by lightness rank": "optimal transport → pairing by lightness rank",
    "Palette Thief, Sinkhorn transport": "exact transport → Sinkhorn (match=\"sinkhorn\")",
    "Palette Thief, spatial 1": "global → spatially aware (spatial=1)",
    "Palette Thief, not smoothed": "guided-filter smoothing → none",
    "Palette Thief, gamut clipped": "gamut mapping → clipping",
    "Palette Thief, lightness followed fully": "lightness 0.5 → 1 (follow the palette fully)",
    "Palette Thief, lightness kept": "lightness 0.5 → 0 (keep the target's)",
}
IN_MAIN_TABLE = [m for m in ROW_ORDER if m not in ABLATION or m in (
    "Palette Thief, Sinkhorn transport", "Palette Thief, spatial 1", "Palette Thief, not smoothed",
    "Palette Thief, lightness followed fully", "Palette Thief, lightness kept")]
EXTERNAL = [m for m in ROW_ORDER if not m.startswith("Palette Thief")]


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


# ---------- scores and conditions ----------

PALETTE_METRICS = [("error6", "Palette error, 6 colours", "lower", 0.05), ("error10", "Palette error, 10 colours", "lower", 0.05),
                   ("vivid6", "Vivid-colour error, 6 colours", "lower", 0.05)]
TRANSFER_METRICS = [("distance", "Colour distance to the source", "lower", 0.05), ("ssim", "Structure kept (SSIM)", "higher", 0.001),
                    ("edges", "Edges kept", "higher", 0.001), ("grain_change", "Grain change", "lower", 0.005)]
# The last number is the difference counted as a tie: about a twentieth of a just-noticeable difference for the
# colour scores, a thousandth for SSIM and edge correlation, half a percent of grain.


def image_stats(img: np.ndarray) -> dict:
    """Simple measured properties of a photo, used to say where a method wins rather than labelling photos by hand.

    - colourfulness: Hasler and Süsstrunk's (2003) M, from the opponent channels R-G and (R+G)/2-B on 0-255.
    - lightness: mean CIELAB L* (high-key photos are high, low-key ones low).
    - contrast: standard deviation of L*.
    - hues: how many of 12 hue sectors (30° each) hold at least 5% of the photo's chromatic pixels (C* > 10);
      0 for a nearly grey photo (under 2% chromatic).
    """
    rgb = img.reshape(-1, 3) * 255
    rg, yb = rgb[:, 0] - rgb[:, 1], (rgb[:, 0] + rgb[:, 1]) / 2 - rgb[:, 2]
    colourfulness = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())
    px = img.reshape(-1, 3)
    px = px[np.random.default_rng(0).choice(len(px), min(len(px), 20000), replace=False)]
    lab = rgb_to_lab(px)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    chromatic = chroma > 10
    hues = 0
    if chromatic.mean() >= 0.02:
        sector = (np.degrees(np.arctan2(lab[chromatic, 2], lab[chromatic, 1])) % 360 // 30).astype(int)
        hues = int((np.bincount(sector, minlength=12) / chromatic.sum() >= 0.05).sum())
    return {"colourfulness": float(colourfulness), "lightness": float(lab[:, 0].mean()), "contrast": float(lab[:, 0].std()),
            "hues": hues}


PHOTO_CONDITIONS = {"colourfulness": "colourfulness", "lightness": "mean lightness L*", "contrast": "lightness contrast (SD of L*)",
                    "hues": "distinct hues"}
PAIR_CONDITIONS = {"target colourfulness": ("target", "colourfulness"), "target lightness": ("target", "lightness"),
                   "target contrast": ("target", "contrast"), "target hues": ("target", "hues"),
                   "source colourfulness": ("source", "colourfulness"), "source hues": ("source", "hues")}


# ---------- workers (run in separate processes) ----------

def score_palettes(path: str) -> dict:
    img = read(Path(path))
    out = {"error6": {}, "error10": {}, "vivid6": {}, "stats": image_stats(img)}
    for name, fn in PALETTE_METHODS.items():
        for k in (6, 10):
            cols = fn(img, k)
            out[f"error{k}"][name] = palette_error(img, cols)
            if k == 6:
                out["vivid6"][name] = vivid_error(img, cols)
    return out


class Scorer:
    """The recolouring scores for one (target, source) pair, with everything about the two photos computed once.

    Gives exactly the numbers sliced_wasserstein, ssim_lightness, edges_kept and grain give, but each result is
    converted to Lab once instead of four times, which halves the benchmark's run time.
    """

    def __init__(self, target, source, n_dirs=64, n=20000, seed=0):
        rng = np.random.default_rng(seed)    # the same draws, in the same order, as sliced_wasserstein(result, source)
        self.ia = rng.choice(target.shape[0] * target.shape[1], n)
        ib = rng.choice(source.shape[0] * source.shape[1], n)
        dirs = rng.normal(size=(n_dirs, 3))
        self.dirs = dirs / np.linalg.norm(dirs, axis=1, keepdims=True)
        self.sorted_b = np.sort(rgb_to_lab(source.reshape(-1, 3)[ib]) @ self.dirs.T, axis=0)
        self.L = rgb_to_lab(target)[..., 0]
        self.grad = self._grad(self.L)
        self.grain = self._grain(self.L)
        self.mean, self.var = _box(self.L, 3), _box(self.L * self.L, 3) - _box(self.L, 3) ** 2

    @staticmethod
    def _grad(L):
        gy, gx = np.gradient(L)
        return np.hypot(gx, gy).ravel()

    @staticmethod
    def _grain(L):
        return (L - _box(L, 1)).std()

    def __call__(self, out) -> dict:
        lab = rgb_to_lab(out)
        pa = lab.reshape(-1, 3)[self.ia] @ self.dirs.T
        distance = float(np.abs(np.sort(pa, axis=0) - self.sorted_b).mean())
        x, y = lab[..., 0], self.L
        c1, c2 = (0.01 * 100) ** 2, (0.03 * 100) ** 2
        mx, my = _box(x, 3), self.mean
        vx, vy, cxy = _box(x * x, 3) - mx ** 2, self.var, _box(x * y, 3) - mx * my
        ssim = float((((2 * mx * my + c1) * (2 * cxy + c2)) / ((mx ** 2 + my ** 2 + c1) * (vx + vy + c2))).mean())
        edges = float(np.corrcoef(self._grad(x), self.grad)[0, 1])
        g = float(self._grain(x) / self.grain)
        return {"distance": distance, "ssim": ssim, "edges": edges, "grain": g, "grain_change": abs(g - 1)}


def score_pair(paths: tuple[str, str]) -> dict:
    """Every recolouring method on one (target, source) pair."""
    target, source = read(Path(paths[0])), read(Path(paths[1]))
    score = Scorer(target, source)
    res = {"unchanged": score(target)["distance"], "methods": {}}
    bases = {b for b, _ in BLENDS.values()}
    kept = {}
    for name, fn in TRANSFER_METHODS.items():
        out = fn(target, source)
        res["methods"][name] = score(out)
        if name in bases:
            kept[name] = out
    for name, (base, amount) in BLENDS.items():
        res["methods"][name] = score(mix(target, kept[base], amount))
    return res


def pairs_for(indices: list[int], seed: int = 0) -> list[tuple[int, int]]:
    """(source, target) pairs within one split: shuffle with a fixed seed, repaint each photo in the next one's colours."""
    order = [indices[i] for i in np.random.default_rng(seed).permutation(len(indices))]
    return [(order[(j + 1) % len(order)], order[j]) for j in range(len(order))]


# ---------- speed and memory (sequential) ----------

def method_speed(photo_paths: list[Path], pair_paths: list[tuple[Path, Path]], mem_pairs: int = 3) -> dict:
    """Median time per photo for every method, one at a time, and peak traced memory for the recolouring methods."""
    imgs = [read(p) for p in photo_paths]
    pal = {}
    for name, fn in PALETTE_METHODS.items():
        pal[name] = statistics.median(timed(lambda: fn(img, 6), repeat=1)[1] for img in imgs)
        print(f"timing palettes: {name}: {pal[name] * 1000:.0f} ms", file=sys.stderr, flush=True)
    pairs = [(read(t), read(s)) for t, s in pair_paths]
    rec, mem, samples = {}, {}, {}
    fns = {**TRANSFER_METHODS, **{n: blend(TRANSFER_METHODS[b], a) for n, (b, a) in BLENDS.items()}}
    for name in ROW_ORDER:
        fn = fns[name]
        ts = [timed(lambda: fn(t, s), repeat=1)[1] for t, s in pairs]
        rec[name], samples[name] = statistics.median(ts), ts
        peaks = []
        for t, s in pairs[:mem_pairs]:
            tracemalloc.start()
            fn(t, s)
            peaks.append(tracemalloc.get_traced_memory()[1] / 2 ** 20)
            tracemalloc.stop()
        mem[name] = max(peaks)
        print(f"timing recolouring: {name}: {rec[name]:.2f} s, {mem[name]:.0f} MiB", file=sys.stderr, flush=True)
    return {"palettes": pal, "recolouring": rec, "memory": mem, "samples": samples}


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
        print(row, file=sys.stderr)
    return rows, img.nbytes


# ---------- figures ----------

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


def vivid_figure(entries, gain: np.ndarray, n: int = 3) -> list[str]:
    """assets/vivid.jpg: the n photos where vivid=1 helps most, each with its 6 colours at vivid 0 and 1.

    `gain` is each entry's vivid-colour error at vivid 0 minus at vivid 1. Returns the credit line for each photo.
    """
    pick = list(np.argsort(gain)[::-1][:n])
    tw, th, sw, gap = 300, 200, 44, 14
    font = ImageFont.load_default(size=14)
    out = Image.new("RGB", (tw + 2 * (6 * sw + gap) + gap, 24 + n * (th + gap)), (16, 18, 24))
    d = ImageDraw.Draw(out)
    for c, text in enumerate(["vivid 0 (colours by area)", "vivid 1 (favour colourful pixels)"]):
        d.text((tw + gap + c * (6 * sw + gap), 4), text, fill=(200, 205, 220), font=font)
    for r, i in enumerate(pick):
        y = 24 + r * (th + gap)
        photo = read(entries[i][1])
        im = Image.fromarray(u8(photo))
        im.thumbnail((tw, th), Image.Resampling.LANCZOS)
        out.paste(im, ((tw - im.width) // 2, y + (th - im.height) // 2))
        for c, v in enumerate((0, 1)):
            for j, colour in enumerate(palette(photo, 6, vivid=v)[0]):
                x = tw + gap + c * (6 * sw + gap) + j * sw
                d.rectangle([x, y + th // 2 - 40, x + sw - 4, y + th // 2 + 40], fill=tuple(u8(colour)))
    out.save(ROOT / "assets" / "vivid.jpg", quality=88)
    return [f"[{entries[i][0]['title'].removeprefix('File:').rsplit('.', 1)[0]}]({entries[i][0]['page']}) by "
            f"{entries[i][0]['author']} ({entries[i][0]['licence']})" for i in pick]


# ---------- environment ----------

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


def _version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"


def environment(workers: int) -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                                check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    libs = ", ".join(f"{n} {_version(p)}" for n, p in (("NumPy", "numpy"), ("SciPy", "scipy"), ("Pillow", "Pillow"),
                                                        ("scikit-learn", "scikit-learn"), ("colorthief", "colorthief")))
    return (f"Python {sys.version.split()[0]}, {libs}; Palette Thief at commit {commit}; {platform.system()} {platform.release()} "
            f"on an {cpu_name()} ({os.cpu_count()} logical CPUs). Quality scores ran in {workers} processes with single-threaded "
            "NumPy; times and memory were measured afterwards, one method at a time, with nothing else running in the benchmark.")


# ---------- report helpers ----------

def ci(values, reps=2000):
    """Mean and the half-width of its 95% bootstrap confidence interval, resampling photos (same resamples every time)."""
    v = np.asarray(values, dtype=float)
    means = v[np.random.default_rng(1).integers(0, len(v), (reps, len(v)))].mean(1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return v.mean(), (hi - lo) / 2


def short(entry: dict, n: int = 48) -> str:
    title = entry["title"].removeprefix("File:").rsplit(".", 1)[0]
    return title if len(title) <= n else title[: n - 1] + "…"


def link(entry: dict, n: int = 48) -> str:
    return f"[{short(entry, n)}]({entry['page']})"


def fmt_diff(v: float, key: str) -> str:
    return f"{v:+.3f}" if key in ("ssim", "edges", "grain_change") else f"{v:+.2f}"


def thirds(values: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """Split items into thirds by a statistic (lowest, middle, highest), with the ranges as labels."""
    lo, hi = np.quantile(values, [1 / 3, 2 / 3])
    integer = np.allclose(values, np.round(values))
    f = (lambda x: f"{x:.0f}") if integer else (lambda x: f"{x:.1f}")   # noqa: E731
    if integer:
        groups = [("≤ " + f(lo), values <= lo), (f"{f(lo + 1)}–{f(hi)}", (values > lo) & (values <= hi)), ("> " + f(hi), values > hi)]
        if lo + 1 >= hi:
            groups[1] = (f"= {f(hi)}", (values > lo) & (values <= hi))
    else:
        groups = [("< " + f(lo), values < lo), (f"{f(lo)}–{f(hi)}", (values >= lo) & (values < hi)), ("≥ " + f(hi), values >= hi)]
    return [(label, mask) for label, mask in groups if mask.sum() >= 10]


def comparisons(scores: dict, ours: str, methods: list[str], metrics: list) -> list[dict]:
    """Paired comparisons of `ours` against each method on each metric. scores[metric][method] is an array."""
    out = []
    for m in methods:
        for key, label, better, tie in metrics:
            c = st.compare(scores[key][ours], scores[key][m], better, tie)
            out.append({"method": m, "metric": key, "label": label, "better": better, **c})
    return out


def adjust(rows: list[dict]) -> None:
    for r, p in zip(rows, st.holm([r["p"] for r in rows])):
        r["p_holm"] = p


def stats_table(rows: list[dict]) -> list[str]:
    t = ["| Method | Score | Median difference [95% CI] | Wins / ties / losses | Rank-biserial r | Cohen's d_z | p (Holm) |",
         "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        lo, hi = r["ci"]
        t.append(f"| {r['method']} | {r['label']} | {fmt_diff(r['median'], r['metric'])} [{fmt_diff(lo, r['metric'])}, "
                 f"{fmt_diff(hi, r['metric'])}] | {r['wins']} / {r['ties']} / {r['losses']} | {r['r']:+.2f} | {r['dz']:+.2f} | "
                 f"{st.fmt_p(r['p_holm'])} |")
    return t


def compact_stats(rows: list[dict], methods: list[str], metrics: list) -> list[str]:
    """One row per method, one column per score: rank-biserial r, wins/losses and the Holm-adjusted p-value."""
    by = {(r["method"], r["metric"]): r for r in rows}
    t = ["| Palette Thief's default against | " + " | ".join(label for _, label, _, _ in metrics) + " |",
         "| --- |" + " --- |" * len(metrics)]
    for m in methods:
        cells = []
        for key, *_ in metrics:
            r = by[(m, key)]
            mark = "**" if r["p_holm"] < 0.05 else ""
            cells.append(f"{mark}r = {r['r']:+.2f}{mark}, {r['wins']}–{r['losses']}, p {st.fmt_p(r['p_holm'])}")
        t.append(f"| {m} | " + " | ".join(cells) + " |")
    return t


def examples(diff: np.ndarray, names: list[str], n: int = 3) -> str:
    """The items where the other method's advantage (most negative oriented difference) is largest."""
    idx = np.argsort(diff)[:n]
    return "; ".join(names[i] for i in idx if diff[i] < 0)


def compute(entries, used, all_pairs, pairs, split_idx, args) -> dict:
    """Every score (in parallel), then every timing (sequentially)."""
    started = time.perf_counter()
    # Workers: single-threaded NumPy each, so the processes don't fight over cores.
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[var] = "1"
    pal_res, pair_res = {}, {}
    with ProcessPoolExecutor(args.workers) as ex:
        t0 = time.perf_counter()
        for n, (i, r) in enumerate(zip(used, ex.map(score_palettes, [str(entries[i][1]) for i in used], chunksize=4)), 1):
            pal_res[i] = r
            if n % 50 == 0 or n == len(used):
                print(f"palettes: {n}/{len(used)} photos, {time.perf_counter() - t0:.0f} s", file=sys.stderr, flush=True)
        t0 = time.perf_counter()
        jobs = [(str(entries[t][1]), str(entries[s][1])) for s, t in all_pairs]
        for n, (p, r) in enumerate(zip(all_pairs, ex.map(score_pair, jobs, chunksize=2)), 1):
            pair_res[p] = r
            if n % 25 == 0 or n == len(all_pairs):
                print(f"recolouring: {n}/{len(all_pairs)} pairs, {time.perf_counter() - t0:.0f} s", file=sys.stderr, flush=True)
    quality_seconds = time.perf_counter() - started
    # Sequential timing on a fixed subset of the test split, after the pool has shut down.
    tsub = split_idx["test"][: args.timing]
    speed = method_speed([entries[i][1] for i in tsub], [(entries[t][1], entries[s][1]) for s, t in pairs["test"][: args.timing]])
    rows_scale, _ = scale_test(fetch("astronaut"))
    return {"palettes": pal_res, "pairs": pair_res, "speed": speed, "scale": rows_scale, "workers": args.workers,
            "environment": environment(args.workers), "quality_seconds": quality_seconds, "seconds": time.perf_counter() - started}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--limit", type=int, help="only the first N photos of each split (for a quick check)")
    ap.add_argument("--timing", type=int, default=30, help="photos and pairs in the sequential timing subset (default 30)")
    ap.add_argument("--report", type=Path, default=ROOT / "benchmarks" / "photos.md")
    ap.add_argument("--no-docs", action="store_true", help="write only the report: leave BENCHMARKS.md, README.md, docs/ and assets/")
    ap.add_argument("--raw", type=Path, help="save every score and timing to this file (a pickle) after computing them")
    ap.add_argument("--reuse", type=Path, help="skip the computing and write the report from a file saved with --raw")
    args = ap.parse_args()
    entries = load_set()
    split_idx = {s: [i for i, (e, _) in enumerate(entries) if e.get("split", "dev") == s] for s in SPLITS}
    if args.limit:
        split_idx = {s: v[: args.limit] for s, v in split_idx.items()}
    used = sorted(i for v in split_idx.values() for i in v)
    pairs = {s: pairs_for(split_idx[s]) for s in SPLITS}
    all_pairs = [p for s in SPLITS for p in pairs[s]]
    print(f"{len(used)} photos ({', '.join(f'{len(split_idx[s])} {s}' for s in SPLITS)}), {len(all_pairs)} pairs", file=sys.stderr)

    if args.reuse:
        with open(args.reuse, "rb") as f:
            raw = pickle.load(f)
    else:
        raw = compute(entries, used, all_pairs, pairs, split_idx, args)
        if args.raw:
            with open(args.raw, "wb") as f:
                pickle.dump(raw, f)
    pal_res, pair_res, speed, rows_scale = raw["palettes"], raw["pairs"], raw["speed"], raw["scale"]
    workers, env, quality_seconds, compute_seconds = raw["workers"], raw["environment"], raw["quality_seconds"], raw["seconds"]
    tsub = split_idx["test"][: args.timing]

    # ---------- arrays per split ----------
    P, T = {}, {}   # P[split][metric][method] -> per-photo array; T[split][metric][method] -> per-pair array
    for s in SPLITS:
        P[s] = {key: {m: np.array([pal_res[i][key][m] for i in split_idx[s]]) for m in PALETTE_METHODS} for key, *_ in PALETTE_METRICS}
        T[s] = {key: {m: np.array([pair_res[p]["methods"][m][key] for p in pairs[s]]) for m in ROW_ORDER}
                for key in ("distance", "ssim", "edges", "grain", "grain_change")}
        T[s]["unchanged"] = np.array([pair_res[p]["unchanged"] for p in pairs[s]])
    photo_names = {s: [link(entries[i][0], 40) for i in split_idx[s]] for s in SPLITS}
    pair_names = {s: [f"{link(entries[t][0], 28)} ← {link(entries[src][0], 28)}" for src, t in pairs[s]] for s in SPLITS}

    # ---------- statistics ----------
    pal_others = [m for m in PALETTE_METHODS if m != OURS_PALETTE]
    rec_others = [m for m in ROW_ORDER if m != OURS]
    stats = {}
    for s in SPLITS:
        pal_rows = comparisons(P[s], OURS_PALETTE, pal_others, PALETTE_METRICS)
        rec_rows = comparisons(T[s], OURS, rec_others, TRANSFER_METRICS)
        adjust(pal_rows + rec_rows)   # one family per split: every comparison reported for it
        stats[s] = {"palettes": pal_rows, "recolouring": rec_rows}

    # Conditions (test split): thirds of each image statistic, for the other methods and the two alternative transports.
    pal_comp = [m for m in pal_others if not m.startswith("Palette Thief")]
    rec_comp = EXTERNAL + ["Palette Thief, Sinkhorn transport", "Palette Thief, spatial 1"]
    cond_rows = []
    s = "test"
    pstats = [pal_res[i]["stats"] for i in split_idx[s]]
    for ckey, cname in PHOTO_CONDITIONS.items():
        v = np.array([x[ckey] for x in pstats], float)
        for glabel, mask in thirds(v):
            sub = {key: {m: P[s][key][m][mask] for m in PALETTE_METHODS} for key, *_ in PALETTE_METRICS}
            for r in comparisons(sub, OURS_PALETTE, pal_comp, PALETTE_METRICS):
                r.update(family="palettes", condition=f"{cname} {glabel}", mask=mask)
                cond_rows.append(r)
    for cname, (who, ckey) in PAIR_CONDITIONS.items():
        v = np.array([pal_res[src if who == "source" else t]["stats"][ckey] for src, t in pairs[s]], float)
        for glabel, mask in thirds(v):
            sub = {key: {m: T[s][key][m][mask] for m in ROW_ORDER} for key, *_ in TRANSFER_METRICS}
            for r in comparisons(sub, OURS, rec_comp, TRANSFER_METRICS):
                r.update(family="recolouring", condition=f"{cname} {glabel}", mask=mask)
                cond_rows.append(r)
    v = T[s]["unchanged"]
    for glabel, mask in thirds(v):
        sub = {key: {m: T[s][key][m][mask] for m in ROW_ORDER} for key, *_ in TRANSFER_METRICS}
        for r in comparisons(sub, OURS, rec_comp, TRANSFER_METRICS):
            r.update(family="recolouring", condition=f"colour distance between the two photos {glabel}", mask=mask)
            cond_rows.append(r)
    adjust(cond_rows)

    # ---------- report ----------
    elapsed = compute_seconds   # the computing, not the report writing (which may be a rerun with --reuse)
    n_photos = {s: len(split_idx[s]) for s in SPLITS}
    blocks, md = {}, []
    limit_note = f" (smoke run: the first {args.limit} photos of each split only)" if args.limit else ""
    setup = [f"{sum(n_photos.values()):,} photos{limit_note}: **{n_photos['test']} in the test split**, held out and never used for "
             f"tuning, and {n_photos['dev']} in the development split, on which every default was tuned. Each split is reported on "
             f"its own; believe the test split. Recolouring uses {len(pairs['test'])} test pairs and {len(pairs['dev'])} development "
             "pairs, drawn within each split with a fixed seed (each photo is repainted once, in the colours of the next photo in a "
             "seeded shuffle, and is a source once).", "",
             f"Environment: {env} The whole run took {elapsed / 60:.0f} minutes ({quality_seconds / 60:.0f} for the quality scores "
             f"on {workers} processes)."]
    blocks["setup"] = setup
    md += ["# Real photographs", "",
           f"Photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random and frozen in "
           "[photo_set.json](photo_set.json) (see [photo_set.py](photo_set.py) for how). Each is scored at most "
           f"{SIDE} pixels across.", "", *setup, "",
           "Numbers after ± are the half-width of a 95% bootstrap confidence interval over the photos or pairs. Paired statistics "
           "compare Palette Thief's default with each other method on the same photos or pairs, with differences oriented so that "
           "**a positive difference, r or d_z favours Palette Thief**: Wilcoxon signed-rank test (two-sided), matched-pairs "
           "rank-biserial correlation r, Cohen's d_z, a bootstrap 95% interval of the median difference, and win / tie / loss "
           "counts (ties: differences under 0.05 ΔE for colour scores, 0.001 for SSIM and edges, 0.005 for grain). p-values are "
           "Holm-corrected over every comparison reported for the split.", ""]

    # Palettes
    def palette_table(s: str, with_time: bool) -> list[str]:
        e6 = P[s]["error6"]
        order = sorted(PALETTE_METHODS, key=lambda m: e6[m].mean())
        best = {key: min(PALETTE_METHODS, key=lambda m: P[s][key][m].mean()) for key, *_ in PALETTE_METRICS}

        def cell(key, m):
            mean, half = ci(P[s][key][m])
            text = f"{mean:.2f} ± {half:.2f}"
            return f"**{text}**" if m == best[key] else text

        head = "| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) |"
        t = [head + (" Time per photo |" if with_time else ""), "| --- | --- | --- | --- | --- |" + (" --- |" if with_time else "")]
        for m in order:
            wins = "" if m == OURS_PALETTE else " / ".join(f"{np.mean(P[s][f'error{k}'][OURS_PALETTE] < P[s][f'error{k}'][m]):.0%}"
                                                          for k in (6, 10))
            label = f"**{m}**" if m == OURS_PALETTE else m
            row = f"| {label} | {cell('error6', m)} | {cell('error10', m)} | {wins} | {cell('vivid6', m)} |"
            t.append(row + (f" {speed['palettes'][m] * 1000:.0f} ms |" if with_time else ""))
        return t

    blocks["palettes"] = palette_table("test", True)
    blocks["palettes-dev"] = palette_table("dev", False)
    blocks["palette-stats"] = compact_stats(stats["test"]["palettes"], pal_others, PALETTE_METRICS)
    md += ["## Palettes", "",
           "Each method's palette redraws the photo: every pixel takes its closest palette colour, judged by CIEDE2000, "
           "and the score is the mean CIEDE2000 left over (lower is better; about 1 is the smallest difference people notice). "
           "Every method is scored the same way, so the comparison is of palettes alone. \"Palette Thief closer on\" is the share "
           "of photos where Palette Thief's palette leaves less error than that method's. \"Vivid colours\" is the same score on "
           "each photo's most colourful 2% of pixels, which area-weighted palettes tend to leave out. "
           f"Time is the median of one run per photo at 6 colours on {len(tsub)} test photos, measured sequentially.", "",
           f"### Test split ({n_photos['test']} photos)", "", *blocks["palettes"], "",
           f"### Development split ({n_photos['dev']} photos, used while tuning)", "", *blocks["palettes-dev"], "",
           "### Paired statistics, test split", "", *stats_table(stats["test"]["palettes"]), "",
           "### Paired statistics, development split", "", *stats_table(stats["dev"]["palettes"]), ""]

    # Recolouring
    def rec_table(s: str, with_time: bool) -> list[str]:
        d0 = ci(T[s]["unchanged"])
        head = "| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |"
        t = [head + (" Time per photo (median) | Peak memory |" if with_time else ""),
             "| --- | --- | --- | --- | --- |" + (" --- | --- |" if with_time else ""),
             f"| (photo left as it is) | {d0[0]:.1f} ± {d0[1]:.1f} | 1.000 | 1.000 | 1.00× |" + (" | |" if with_time else "")]
        for m in IN_MAIN_TABLE:
            (dm, dh), (sm, sh), (em, eh) = ci(T[s]["distance"][m]), ci(T[s]["ssim"][m]), ci(T[s]["edges"][m])
            label = f"**{m}**" if m == OURS else m
            row = f"| {label} | {dm:.1f} ± {dh:.1f} | {sm:.3f} ± {sh:.3f} | {em:.3f} ± {eh:.3f} | {T[s]['grain'][m].mean():.2f}× |"
            if with_time:
                row += f" {speed['recolouring'][m]:.2f} s | {speed['memory'][m]:.0f} MiB |"
            t.append(row)
        return t

    blocks["recolouring"] = rec_table("test", True)
    blocks["recolouring-dev"] = rec_table("dev", False)
    blocks["recolouring-stats"] = compact_stats(stats["test"]["recolouring"], [m for m in rec_others if m in IN_MAIN_TABLE],
                                                TRANSFER_METRICS)

    # Ablation, test split.
    def ablation(s: str) -> list[str]:
        ab = ["| Change from the default | Colour distance ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |",
              "| --- | --- | --- | --- | --- |"]
        for name, what in ABLATION.items():
            cells = []
            for key, fmt in (("distance", "{:+.2f}"), ("ssim", "{:+.3f}"), ("edges", "{:+.3f}"), ("grain", "{:+.2f}×")):
                m, h = ci(T[s][key][name] - T[s][key][OURS])
                sig = "" if abs(m) > h else " (n.s.)"
                cells.append(fmt.format(m) + f" ± {h:.{3 if key in ('ssim', 'edges') else 2}f}{sig}")
            ab.append(f"| {what} | " + " | ".join(cells) + " |")
        return ab

    blocks["ablation"] = ablation("test")
    md += ["## Recolouring", "",
           "Pairs of photos drawn within each split (seed 0): the target is repainted in the source's colours. "
           "The scores pull against each other:", "",
           "- **Colour distance to the source** (lower is better): how far the result's colours are from the source photo's, "
           "as the sliced Wasserstein distance between their Lab colour distributions.",
           "- **Structure kept** (higher is better): SSIM between the result's lightness and the original's, in 7 × 7 windows. "
           "1.0 means the shading and edges are untouched.",
           "- **Edges kept** (higher is better): correlation between the gradient magnitudes of the result's lightness and "
           "the original's.",
           "- **Grain**: fine detail in the result's lightness as a multiple of the original's (1.0 = unchanged). The paired "
           "statistics use |grain − 1|, so amplifying and smoothing away texture both count against a method.", "",
           "Every method can be dialled back (Palette Thief with `strength` or `lightness`, the others by mixing their result "
           "with the original), so compare methods at similar structure, not only at full strength. "
           f"Time is the median over {len(tsub)} test pairs and memory the largest peak tracemalloc saw on {min(3, len(tsub))} of them, "
           "each method "
           "run on its own after the quality scores (a 50% row's time includes the full-strength run it mixes).", "",
           f"### Test split ({len(pairs['test'])} pairs)", "", *blocks["recolouring"], "",
           f"### Development split ({len(pairs['dev'])} pairs, used while tuning)", "", *blocks["recolouring-dev"], "",
           "### Paired statistics, test split", "", *stats_table(stats["test"]["recolouring"]), "",
           "### Paired statistics, development split", "", *stats_table(stats["dev"]["recolouring"]), "",
           "### Ablation, test split", "",
           "Each row switches off one part of the default and reports the change in each score, averaged over the same "
           "pairs, with a 95% bootstrap interval; (n.s.) marks a change smaller than its interval.", "", *blocks["ablation"], "",
           "### Ablation, development split", "", *ablation("dev"), ""]

    # ---------- where others win ----------
    def oriented(family, key, m, s="test"):
        better = dict((k, b) for k, _, b, _ in (PALETTE_METRICS + TRANSFER_METRICS))[key]
        src = P[s] if family == "palettes" else T[s]
        ours_name = OURS_PALETTE if family == "palettes" else OURS
        return st.oriented(src[key][ours_name], src[key][m], better)

    def names_for(family):
        return photo_names["test"] if family == "palettes" else pair_names["test"]

    overall = [dict(r, family=f) for f in ("palettes", "recolouring") for r in stats["test"][f]]
    sig_loss = [r for r in overall if r["p_holm"] < 0.05 and r["r"] < 0]   # direction from the ranks, as tested
    sig_win = {(r["family"], r["method"], r["metric"]) for r in overall if r["p_holm"] < 0.05 and r["r"] > 0}

    def overall_table(methods_by_family, n_examples):
        t = ["| Method | Significantly better than Palette Thief on (r) | Significantly worse on (r) | Where its advantage is "
             "largest |", "| --- | --- | --- | --- |"]
        for f, methods in methods_by_family:
            for m in methods:
                losses = [r for r in sig_loss if r["method"] == m and r["family"] == f]
                if not losses:
                    continue
                worse = [r for r in overall if r["method"] == m and r["family"] == f and (f, m, r["metric"]) in sig_win]
                top = min(losses, key=lambda r: r["r"])
                ex = examples(oriented(f, top["metric"], m), names_for(f), n_examples)
                t.append(f"| {m} | " + "; ".join(f"{r['label']} ({r['r']:+.2f})" for r in losses) + " | "
                         + ("; ".join(f"{r['label']} ({r['r']:+.2f})" for r in worse) or "none") + f" | {top['label']}: {ex} |")
        return t

    others_tbl = overall_table((("palettes", pal_comp), ("recolouring", rec_comp)), 2)
    own_tbl = overall_table((("palettes", [m for m in pal_others if m not in pal_comp]),
                             ("recolouring", [m for m in rec_others if m not in rec_comp])), 1)
    overall_loss = {(r["family"], r["method"], r["metric"]) for r in sig_loss}
    reversals = sorted((r for r in cond_rows if r["p_holm"] < 0.05 and r["r"] < 0
                        and (r["family"], r["method"], r["metric"]) not in overall_loss), key=lambda r: r["r"])

    def cond_line(r, with_overall=False):
        lo, hi = r["ci"]
        full = oriented(r["family"], r["metric"], r["method"])
        idx = np.flatnonzero(r["mask"])
        names = names_for(r["family"])
        ex = examples(full[idx], [names[i] for i in idx], 2)
        extra = f" {overall_r[(r['family'], r['method'], r['metric'])]:+.2f} |" if with_overall else ""
        return (f"| {r['method']} | {r['label']} | {r['condition']} | {r['n']} | {fmt_diff(r['median'], r['metric'])} "
                f"[{fmt_diff(lo, r['metric'])}, {fmt_diff(hi, r['metric'])}] | {r['r']:+.2f} |{extra} {st.fmt_p(r['p_holm'])} | "
                f"{ex or '–'} |")

    overall_r = {(r["family"], r["method"], r["metric"]): r["r"] for r in overall}
    head_c = ["| Method | Score | Where | Items | Median difference [95% CI] | r | p (Holm) | Examples where it does best |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    rev_tbl = head_c + [cond_line(r) for r in reversals]
    # Where Palette Thief's overall lead over a published method is smallest: the subgroup with the lowest r.
    weakest = []
    for key in sig_win:
        f, m, metric = key
        if m not in EXTERNAL and m not in pal_comp:
            continue
        sub = [r for r in cond_rows if (r["family"], r["method"], r["metric"]) == key]
        if sub:
            weakest.append(min(sub, key=lambda r: r["r"]))
    weakest.sort(key=lambda r: r["r"] - overall_r[(r["family"], r["method"], r["metric"])])
    weak_tbl = ["| Method | Score | Where | Items | Median difference [95% CI] | r there | r overall | p (Holm) | Examples where "
                "it does best |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    weak_tbl += [cond_line(r, with_overall=True) for r in weakest[:12]]
    n_cond = len(cond_rows)
    where_md = ["**Other methods, overall** (test split): each method that is significantly better than Palette Thief's default "
                "on at least one score, the scores where it is significantly worse, and the photos or pairs where its advantage is "
                "largest (r < 0 favours the other method).", "", *others_tbl, "",
                f"**By kind of photo** (test split; thirds of each measured statistic; Holm-corrected over all {n_cond} subgroup "
                "comparisons of the published methods and of Sinkhorn and spatial transfer): where a method is significantly better "
                "than Palette Thief *only* within a subgroup, that is, not significantly better overall on that score."
                + (" None reached significance." if not reversals else ""), ""]
    if reversals:
        where_md += rev_tbl[:2 + 20] + (["", f"<sub>{len(reversals) - 20} more in benchmarks/photos.md.</sub>"]
                                        if len(reversals) > 20 else []) + [""]
    where_md += ["**Where Palette Thief's lead is smallest**: for each score on which Palette Thief beats a published method "
                 "overall, the subgroup where the lead shrinks most (lowest r; a negative r means it reverses there), sorted by how much "
                 "it shrinks.", "", *weak_tbl, "",
                 "**Palette Thief's own settings** that beat the default on some score: these are the trade-offs the options "
                 "exist for.", "", *own_tbl]
    blocks["where-others-win"] = where_md
    md += ["## Where others win", "",
           "Image statistics (measured, not labelled by hand): **colourfulness** is Hasler and Süsstrunk's M (2003); **mean "
           "lightness** is the mean L* (high-key photos score high); **contrast** is the standard deviation of L*; **distinct hues** "
           "counts the 30° hue sectors holding at least 5% of the chromatic pixels (C* > 10). Recolouring subgroups are by the "
           "target's or the source's statistic, or by how far apart the two photos' colours are to begin with.", "",
           *where_md, "", "### Every significant subgroup result", "",
           "All subgroups where another method is significantly better than Palette Thief, including those where it is also "
           "better overall.", "",
           *head_c, *[cond_line(r) for r in sorted((r for r in cond_rows if r["p_holm"] < 0.05 and r["r"] < 0),
                                                    key=lambda r: (r["method"], r["metric"], r["r"]))], ""]

    # Speed and memory
    table = ["| Image | `palette` | `posterise` | `transfer` |", "| --- | --- | --- | --- |"]
    table += ["| " + " | ".join(r) + " |" for r in rows_scale]
    blocks["speed"] = table
    md += ["## Speed and memory", "",
           "The astronaut photo from scikit-image resized to each size; one run each, 6 colours, run sequentially after the "
           "quality scores. Memory is the peak that Python's tracemalloc sees on top of the input image, so it includes the result "
           "(a 12 MP picture is 269 MiB as float64 RGB).", "", *table, ""]

    args.report.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"wrote {args.report} after {elapsed / 60:.1f} minutes", file=sys.stderr)
    if args.no_docs:
        return

    # Headline for the README: the test split against the published methods.
    head = compact_stats(stats["test"]["recolouring"], EXTERNAL, TRANSFER_METRICS)
    head[0] = head[0].replace("Palette Thief's default against", f"Test split, {len(pairs['test'])} pairs: Palette Thief against")
    blocks["headline"] = head
    vivid_gain = P["test"]["vivid6"][OURS_PALETTE] - P["test"]["vivid6"]["Palette Thief, vivid 1"]
    blocks["vivid-credits"] = ["<sub>Photos: " + "; ".join(vivid_figure([entries[i] for i in split_idx["test"]], vivid_gain)) + ".</sub>"]
    fill_readme(blocks)

    def rnd(a):
        return [float(f"{x:.5g}") for x in a]

    s = "test"
    (ROOT / "docs" / "results.json").write_text(json.dumps({
        "split": s, "pairs": [[entries[src][0]["title"], entries[t][0]["title"]] for src, t in pairs[s]],
        "baseline_distance": rnd(T[s]["unchanged"]), "default": OURS, "environment": env,
        "methods": {m: {**{k: rnd(T[s][k][m]) for k in ("distance", "ssim", "edges", "grain")},
                        "seconds": rnd(speed["samples"][m])} for m in ROW_ORDER},
        "palettes": {"photos": [entries[i][0]["title"] for i in split_idx[s]], "default": OURS_PALETTE,
                     "methods": {m: {k: rnd(P[s][k][m]) for k, *_ in PALETTE_METRICS} for m in PALETTE_METHODS}},
    }, ensure_ascii=False), encoding="utf-8")
    means = {m: (T[s]["distance"][m].mean(), T[s]["ssim"][m].mean()) for m in ROW_ORDER}
    start = (T[s]["unchanged"].mean(), 1.0, "", "")
    sc = lambda name, label, where: (*means[name], label, where)   # noqa: E731
    tradeoff_svg({
        "Palette Thief": [start, sc("Palette Thief at strength 0.5", "strength 0.5", "above"), sc(OURS, "default", "left"),
                          sc("Palette Thief, lightness followed fully", "lightness 1", "left")],
        "Reinhard": [start, sc("Reinhard at 50%", "", ""), sc("Reinhard colour transfer", "", "")],
        "Histogram matching": [start, sc("Lab histogram matching at 50%", "", ""), sc("Lab histogram matching", "", "")],
        "Monge-Kantorovich": [start, sc("Monge-Kantorovich linear at 50%", "", ""),
                              sc("Monge-Kantorovich linear (Pitié 2007)", "", "")],
        "Iterative distribution": [start, sc("Iterative distribution transfer at 50%", "", ""),
                                   sc("Iterative distribution transfer (Pitié 2005)", "", "")],
        "Chang 2015": [start, sc("Palette-based recolouring at 50%", "", ""), sc("Palette-based recolouring (Chang 2015)", "", "")],
    }, ROOT / "assets" / "tradeoff.svg")
    figure({name: fetch(name) for name in FIGURE_PHOTOS})


def tradeoff_svg(curves: dict[str, list[tuple[float, float, str, str]]], path: Path) -> None:
    """Colour distance against structure kept, one line per method, as a static SVG.

    ``curves`` maps a method to its settings as (distance, ssim, label, where), from gentlest to
    strongest; ``where`` puts the label "left", "right" (below the point) or "above" (to its left), away from the lines.
    Colours are the first five slots of a colour-blind-checked categorical order, plus a dark brown that
    differs from all of them in lightness. The legend names every line, so colour never carries the
    identity alone; only the first method's settings are labelled on the chart, and a note explains the
    others' points.
    """
    colours = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#7a4b2a"]
    W, H, left, right, top, bottom = 900, 470, 64, 40, 70, 56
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
