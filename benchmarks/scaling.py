"""How time, memory and accuracy scale with picture size (1080p, 4K, 8K) and animation length.

    python benchmarks/scaling.py                       # everything (an hour or more on a laptop)
    python benchmarks/scaling.py --quick               # 1080p and 4K, short animations: a few minutes
    python benchmarks/scaling.py --sizes 4k --cases transfer,posterise --runs 5
    python benchmarks/scaling.py --source photos       # tiles of the cached benchmark photos instead
    python benchmarks/scaling.py --write-benchmarks    # also write the summary into BENCHMARKS.md

Every measurement runs in a fresh process, so the process's peak resident memory (working set) belongs to that one
call. A worker builds its input, notes its resident memory, runs the call once cold (that run's peak RSS above the
baseline is the "RSS" column), then ``--repeat`` more times warm (their times are the "time" columns), then once
more under tracemalloc ("traced": the peak of what numpy and Python allocate, the same on every machine). Workers
for different cases take turns, round after round, so a busy moment on the machine is spread over all of them.
Time is the median over every warm run of every round, with the fastest and slowest beside it.

Accuracy (``--cases accuracy``): ``transfer`` repaints at full size in float32. The reference is the same
algorithm with every step in float64 (``apply_f64`` below); the difference is CIEDE2000 between the two results.
``posterise`` also picks colours in float32: the share of pixels that get a different colour than in float64.
For animations, the file-to-file streaming result is compared with ``transfer_frames`` on frames held in memory.

Inputs are deterministic. ``--source synthetic`` (the default) draws a photo-like picture at any size from a seed:
smooth sky and ground gradients, soft hills, hard-edged shapes, multi-scale texture and sensor grain, the same
scene at every size. ``--source photos`` tiles the cached benchmark photos (benchmarks/.photos, see photos.py).
The source, the machine and the load on it are recorded in the JSON.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"1080p": (1080, 1920), "4k": (2160, 3840), "8k": (4320, 7680)}
ANIM_SIZES = {"small": (180, 320), "720p": (720, 1280)}
ANIM_FRAMES = (100, 500, 1000)
PHOTOS = Path(os.environ.get("PT_PHOTOS", ROOT / "benchmarks" / ".photos"))
CACHE = Path(os.environ.get("PT_SCALING_CACHE", Path(tempfile.gettempdir()) / "palette-thief-scaling"))

# name: (input kind, what it runs). Inputs: rgb (float64 h x w x 3), rgba (h x w x 4), wide (a WideImage
# with Display P3 colours), plan (rgb, with a TransferPlan made before the measurement).
CASES = {
    "palette k=6": ("rgb", lambda img, c: c.pt.palette(img, 6)),
    "palette k=auto": ("rgb", lambda img, c: c.pt.palette(img, "auto")),
    "palette k=24": ("rgb", lambda img, c: c.pt.palette(img, 24)),
    "palette k=48": ("rgb", lambda img, c: c.pt.palette(img, 48)),
    "transfer": ("rgb", lambda img, c: c.pt.transfer(img, c.cols[6], source_shares=c.shares[6])),
    "transfer smooth=False": ("rgb", lambda img, c: c.pt.transfer(img, c.cols[6], source_shares=c.shares[6], smooth=False)),
    "transfer k=24": ("rgb", lambda img, c: c.pt.transfer(img, c.cols[24], source_shares=c.shares[24])),
    "transfer k=48": ("rgb", lambda img, c: c.pt.transfer(img, c.cols[48], source_shares=c.shares[48])),
    "transfer spatial=1": ("rgb", lambda img, c: c.pt.transfer(img, c.cols[6], source_shares=c.shares[6], spatial=1)),
    "transfer gamut=p3": ("wide", lambda img, c: c.pt.transfer(img, c.cols[6], source_shares=c.shares[6], gamut="p3")),
    "plan.apply (plan cached)": ("plan", lambda img, c: c.plan.apply(img)),
    "posterise k=6": ("rgb", lambda img, c: c.pt.posterise(img, c.cols[6])),
    "posterise k=48": ("rgb", lambda img, c: c.pt.posterise(img, c.cols[48])),
    "palette RGBA": ("rgba", lambda img, c: c.pt.palette(img, 6)),
    "transfer RGBA": ("rgba", lambda img, c: c.pt.transfer(img, c.cols[6], source_shares=c.shares[6])),
    "posterise RGBA": ("rgba", lambda img, c: c.pt.posterise(img, c.cols[6])),
}
GROUPS = {"palettes": [n for n in CASES if n.startswith("palette")], "transfers": [n for n in CASES if "transfer" in n or "apply" in n],
          "posterises": [n for n in CASES if n.startswith("posterise")]}


# --- memory ----------------------------------------------------------------------------------------------------------

class _Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t)]


def rss() -> tuple[float, float, str]:
    """(current, peak) resident memory of this process in MiB, and how they were read."""
    try:
        import psutil

        info = psutil.Process().memory_info()
        peak = getattr(info, "peak_wset", None)
        if peak is not None:
            return info.rss / 2**20, peak / 2**20, "psutil"
        import resource

        scale = 1 if sys.platform == "darwin" else 1024
        return info.rss / 2**20, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale / 2**20, "psutil+resource"
    except ImportError:
        pass
    if sys.platform == "win32":
        c = _Counters()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi = ctypes.WinDLL("psapi")
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Counters), ctypes.c_ulong]
        psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return c.WorkingSetSize / 2**20, c.PeakWorkingSetSize / 2**20, "GetProcessMemoryInfo"
    import resource

    scale = 1 if sys.platform == "darwin" else 1024
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale / 2**20
    try:
        current = int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
    except OSError:
        current = float("nan")
    return current, peak, "resource"


def machine() -> dict:
    """What ran the benchmark, and how busy the machine was when it started."""
    info = {"python": sys.version.split()[0], "numpy": np.__version__, "platform": platform.platform(),
            "processor": platform.processor(), "cpus": os.cpu_count()}
    try:
        info["blas"] = next((d["name"] for d in np.show_config(mode="dicts")["Build Dependencies"].values()
                             if isinstance(d, dict) and "name" in d), "?")
    except Exception:
        pass
    info["load"] = load()
    if sys.platform == "win32":
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-CimInstance Win32_Processor).Name; (Get-CimInstance Win32_OperatingSystem)."
                                  "TotalVisibleMemorySize"], capture_output=True, text=True, timeout=30).stdout.split("\n")
            info["processor"], info["memory_gib"] = out[0].strip(), round(int(out[1]) / 2**20, 1)
        except Exception:
            pass
    return info


def load() -> str:
    """The machine's load right now: CPU busy and other heavy processes."""
    if sys.platform == "win32":
        try:
            cmd = ("$c=(Get-CimInstance Win32_Processor).LoadPercentage; $f=(Get-CimInstance Win32_OperatingSystem)."
                   "FreePhysicalMemory; $p=(Get-Process | Where-Object {$_.CPU -gt 0} | Sort-Object CPU -Descending | "
                   "Select-Object -First 4 | ForEach-Object {$_.ProcessName}) -join ','; \"cpu $c%, free $([int]($f/1MB)) GiB, "
                   "busiest: $p\"")
            return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                                  timeout=60).stdout.strip()
        except Exception:
            return "?"
    try:
        return "loadavg " + " ".join(f"{v:.1f}" for v in os.getloadavg())
    except OSError:
        return "?"


# --- inputs ----------------------------------------------------------------------------------------------------------

def _smooth_noise(rng, h: int, w: int, cells: int, y0: int, y1: int) -> np.ndarray:
    """Rows y0:y1 of value noise with ``cells`` cells across the longer side, bilinearly interpolated."""
    gh, gw = (max(2, round(cells * h / max(h, w))) + 1, max(2, round(cells * w / max(h, w))) + 1)
    grid = rng.random((gh, gw))
    ys = (np.arange(y0, y1) + 0.5) / h * (gh - 1)
    xs = (np.arange(w) + 0.5) / w * (gw - 1)
    iy, ix = np.minimum(ys.astype(int), gh - 2), np.minimum(xs.astype(int), gw - 2)
    fy, fx = (ys - iy)[:, None], (xs - ix)[None]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    top = grid[iy][:, ix] * (1 - fx) + grid[iy][:, ix + 1] * fx
    bottom = grid[iy + 1][:, ix] * (1 - fx) + grid[iy + 1][:, ix + 1] * fx
    return top * (1 - fy) + bottom * fy


def synthetic(h: int, w: int, seed: int = 0, band: int = 256) -> np.ndarray:
    """A photo-like float64 RGB picture: the same scene at any size (only the grain is per pixel).

    Sky gradient over hilly ground, a sun, hard-edged buildings and a lake reflecting the sky, with texture at three
    scales and sensor-like grain. Built in bands of rows so an 8K picture needs little more than its own memory."""
    rng = np.random.default_rng(seed)
    sky_top, sky_low = rng.uniform([0.05, 0.15, 0.4], [0.2, 0.35, 0.7]), rng.uniform([0.7, 0.5, 0.3], [0.95, 0.75, 0.6])
    ground, ground2 = rng.uniform([0.15, 0.3, 0.05], [0.35, 0.5, 0.2]), rng.uniform([0.4, 0.3, 0.1], [0.6, 0.45, 0.25])
    sun = rng.uniform([0.55, 0.15], [0.85, 0.3])
    boxes = [(*rng.uniform([0.05, 0.45], [0.9, 0.6]), *rng.uniform([0.03, 0.1], [0.1, 0.25]), rng.uniform(0, 1, 3))
             for _ in range(7)]
    hills = rng.uniform(0, 2 * np.pi, 3)
    aspect = w / h
    out = np.empty((h, w, 3))
    seeds = rng.integers(0, 2**31, 5)
    for y0 in range(0, h, band):
        y1 = min(h, y0 + band)
        v = ((np.arange(y0, y1) + 0.5) / h)[:, None]
        u = ((np.arange(w) + 0.5) / w)[None]
        tex = (0.5 * _smooth_noise(np.random.default_rng(seeds[0]), h, w, 6, y0, y1)
               + 0.3 * _smooth_noise(np.random.default_rng(seeds[1]), h, w, 40, y0, y1)
               + 0.2 * _smooth_noise(np.random.default_rng(seeds[2]), h, w, 250, y0, y1)) - 0.5
        horizon = 0.55 + 0.06 * np.sin(5 * u + hills[0]) + 0.03 * np.sin(13 * u + hills[1])
        t = np.clip(v / horizon, 0, 1)[..., None]
        img = sky_top * (1 - t) + sky_low * t
        d = np.hypot((u - sun[0]) * aspect, v - sun[1])[..., None]
        img = np.where(d < 0.05, np.array([1.0, 0.95, 0.8]), img + 0.25 * np.exp(-d / 0.08))
        g = np.clip((v - horizon) / (1 - horizon + 1e-9), 0, 1)[..., None]
        land = ground * (1 - g) + ground2 * g + 0.25 * tex[..., None] * np.array([1.0, 0.9, 0.6])
        lake = (v > horizon + 0.12) & (np.abs(u - 0.3) < 0.18 + 0.1 * (v - 0.7))
        mirror = sky_low * 0.8 + 0.1 * np.sin(200 * v + 3 * tex)[..., None]
        img = np.where((v > horizon)[..., None], np.where(lake[..., None], mirror, land), img)
        for bx, by, bw, bh, col in boxes:
            inside = (np.abs(u - bx) < bw / 2) & (v > by) & (v < by + bh)
            shade = (0.75 + 0.25 * (u > bx) + 0.1 * tex)[..., None]
            img = np.where(inside[..., None], col * shade, img)
        img += 0.04 * tex[..., None]
        img += np.random.default_rng([seeds[3], y0]).normal(0, 0.015, img.shape)
        out[y0:y1] = np.clip(img, 0, 1)
    return out


def tiled_photos(h: int, w: int, seed: int = 0, tile: int = 960) -> np.ndarray:
    """Tiles of the cached benchmark photos, each resized to ``tile`` pixels across, filling h x w."""
    from PIL import Image

    files = sorted(p for p in PHOTOS.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if not files:
        raise SystemExit(f"no photos in {PHOTOS}: run benchmarks/photos.py first, or use --source synthetic")
    files = [files[i] for i in np.random.default_rng(seed).permutation(len(files))]
    out = np.empty((h, w, 3))
    th = tile * 9 // 16
    i = 0
    for y in range(0, h, th):
        for x in range(0, w, tile):
            with Image.open(files[i % len(files)]) as im:
                im = im.convert("RGB").resize((tile, th), Image.Resampling.LANCZOS)
            a = np.asarray(im, dtype=float) / 255
            out[y:y + th, x:x + tile] = a[:min(th, h - y), :min(tile, w - x)]
            i += 1
    return out


def picture(source: str, h: int, w: int, seed: int = 0) -> np.ndarray:
    """The benchmark picture, cached on disk (building an 8K picture takes a while)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{source}-{h}x{w}-{seed}.npy"
    if path.exists():
        return np.load(path)
    img = synthetic(h, w, seed) if source == "synthetic" else tiled_photos(h, w, seed)
    np.save(path, img)
    return img


def with_alpha(img: np.ndarray) -> np.ndarray:
    """RGBA: opaque, but with a transparent disc and a soft fade along the right edge."""
    h, w = img.shape[:2]
    out = np.empty((h, w, 4))
    out[..., :3] = img
    for y0 in range(0, h, 512):
        y1 = min(h, y0 + 512)
        v = ((np.arange(y0, y1) + 0.5) / h)[:, None]
        u = ((np.arange(w) + 0.5) / w)[None]
        a = np.clip((1 - u) / 0.15, 0, 1) * (np.hypot((u - 0.3) * w / h, v - 0.3) > 0.12)
        out[y0:y1, :, 3] = a
    return out


def wide(img: np.ndarray):
    """The picture read as Display P3 numbers, so its saturated colours lie beyond sRGB (a ``WideImage``)."""
    from palette_thief.wide import WideImage, from_display_p3

    out = np.empty_like(img)
    for y0 in range(0, len(img), 512):
        out[y0:y0 + 512] = from_display_p3(img[y0:y0 + 512])
    return WideImage(np.clip(out, -1, 2))


# --- float64 reference for transfer --------------------------------------------------------------------------------

def apply_f64(plan, img: np.ndarray, gamut: str = "map") -> np.ndarray:
    """``TransferPlan.apply`` (smooth, no mask) with every step in float64: the reference for its float32 pass."""
    from palette_thief import core

    target, alpha = core._as_image(img)
    h, w = target.shape[:2]
    out = np.empty_like(target)
    s = max(1, -(-max(h, w) // core._GUIDE_SIDE))
    small = core.rgb_to_lab(core._shrink(target, s))
    hs, ws = small.shape[:2]
    xy = None
    if plan.spatial:
        gy, gx = np.mgrid[0:hs, 0:ws]
        scale = 100.0 / max(h, w)
        xy = np.stack([((gx + 0.5) * w / ws) * scale, ((gy + 0.5) * h / hs) * scale], -1).reshape(-1, 2)
    offset = plan.shift_of(small.reshape(-1, 3), xy).reshape(hs, ws, 3)
    a, b = core._guided_coeffs(small[..., 0] / 100, offset, max(2, round(min(hs, ws) / 100)), core._GUIDE_EPS)
    wide_ab = core._stretch_columns(np.concatenate([a, b], -1), w)
    band = max(1, core._CHUNK // w)
    for y in range(0, h, band):
        y1 = min(h, y + band)
        lab = core.rgb_to_lab(target[y:y1])
        ab = core._stretch_rows(wide_ab, h, y, y1)
        lab += ab[..., :3] * (lab[..., :1] / 100) + ab[..., 3:]
        out[y:y1] = core._from_lab(lab, gamut)
    return core._result(out, alpha, gamut)


def de2000_stats(a: np.ndarray, b: np.ndarray) -> dict:
    """Max, 99.9th and 99th percentile and mean CIEDE2000 between two RGB pictures, in bands."""
    from palette_thief import ciede2000, rgb_to_lab

    a, b = a[..., :3].reshape(-1, 3), b[..., :3].reshape(-1, 3)
    d = np.empty(len(a), np.float32)
    for i in range(0, len(a), 1 << 20):
        d[i:i + (1 << 20)] = ciede2000(rgb_to_lab(np.asarray(a[i:i + (1 << 20)], float)),
                                       rgb_to_lab(np.asarray(b[i:i + (1 << 20)], float)))
    p99, p999 = np.percentile(d, [99, 99.9])
    return {"max": float(d.max()), "p99.9": float(p999), "p99": float(p99), "mean": float(d.mean()),
            "over_0.01": int((d > 0.01).sum()), "over_0.5": int((d > 0.5).sum()), "pixels": len(d)}


# --- workers (one measurement per process) ---------------------------------------------------------------------------

class _Ctx:
    pass


def _context(img: np.ndarray, source: str) -> _Ctx:
    import palette_thief as pt

    c = _Ctx()
    c.pt = pt
    src = picture(source, 360, 640, seed=7)[::-1, ::-1].copy()   # another picture's colours
    c.cols, c.shares = {}, {}
    for k in (6, 24, 48):
        c.cols[k], c.shares[k] = pt.palette(src, k)
    c.plan = pt.plan_transfer(img, c.cols[6], source_shares=c.shares[6])
    return c


def work_image(case: str, size: str, source: str, repeat: int, traced: bool) -> dict:
    import gc
    import tracemalloc

    kind, fn = CASES[case]
    h, w = SIZES[size]
    img = picture(source, h, w)
    if kind == "rgba":
        img = with_alpha(img)
    elif kind == "wide":
        img = wide(img)
    ctx = _context(img if kind != "wide" else picture(source, h, w), source)
    import palette_thief.wide  # noqa: F401  (imported lazily by the library; not part of the call)

    gc.collect()
    base, _, how = rss()
    t0 = time.perf_counter()
    result = fn(img, ctx)
    cold = time.perf_counter() - t0
    _, peak, _ = rss()
    del result
    times = []
    for _ in range(repeat):
        gc.collect()
        t0 = time.perf_counter()
        fn(img, ctx)
        times.append(time.perf_counter() - t0)
    traced_mib = None
    if traced:
        gc.collect()
        tracemalloc.start()
        fn(img, ctx)
        traced_mib = tracemalloc.get_traced_memory()[1] / 2**20
        tracemalloc.stop()
    return {"cold": cold, "times": times, "rss_mib": peak - base, "base_rss_mib": base, "traced_mib": traced_mib,
            "input_mib": img.nbytes / 2**20, "rss_method": how}


def work_accuracy(size: str, source: str) -> dict:
    """float32 full-size pass against the float64 reference, for transfer and posterise."""
    import palette_thief as pt
    from palette_thief.core import rgb_to_lab

    h, w = SIZES[size]
    img = picture(source, h, w)
    ctx = _context(img, source)
    out = {}
    for name, k in (("transfer", 6), ("transfer k=48", 48)):
        plan = pt.plan_transfer(img, ctx.cols[k], source_shares=ctx.shares[k])
        out[name] = de2000_stats(plan.apply(img), apply_f64(plan, img))
    for name, k in (("posterise k=6", 6), ("posterise k=48", 48)):
        cols = ctx.cols[k]
        fast = pt.posterise(img, cols)
        pal = rgb_to_lab(cols)
        flat = img.reshape(-1, 3)
        changed, worst = 0, 0.0
        for i in range(0, len(flat), 1 << 18):
            lab = rgb_to_lab(flat[i:i + (1 << 18)])
            d = ((lab[:, None] - pal[None]) ** 2).sum(-1)
            ref = d.argmin(1)
            got = np.abs(fast.reshape(-1, 3)[i:i + (1 << 18), None] - cols[None]).sum(-1).argmin(1)
            diff = ref != got
            changed += int(diff.sum())
            if diff.any():   # how much farther the colour chosen in float32 is than the best, in Lab units
                rows = np.flatnonzero(diff)
                worst = max(worst, float((np.sqrt(d[rows, got[rows]]) - np.sqrt(d[rows, ref[rows]])).max()))
        out[name] = {"pixels_changed": changed, "share_changed": changed / len(flat), "worst_extra_distance": worst}
    return out


def anim_path(size: str, frames: int, source: str) -> Path:
    """The input animation: small ones as a GIF, 720p as a folder of PNG frames (as a video would be exported)."""
    h, w = ANIM_SIZES[size]
    return CACHE / (f"anim-{source}-{size}-{frames}.gif" if size == "small" else f"anim-{source}-{size}-{frames}")


def make_animation(size: str, frames: int, source: str) -> Path:
    """A camera panning across a wide picture, with fresh grain every frame (cached)."""
    from PIL import Image

    path = anim_path(size, frames, source)
    if path.exists():
        return path
    h, w = ANIM_SIZES[size]
    pano = picture(source, h, 3 * w, seed=3)
    rng = np.random.default_rng(5)
    span = 2 * w

    def frame(i):
        x = round(span * (0.5 - 0.5 * np.cos(2 * np.pi * i / 200)))   # back and forth every 200 frames
        f = np.clip(pano[:, x:x + w] + rng.normal(0, 0.01, (h, w, 3)), 0, 1)
        return Image.fromarray((f * 255 + 0.5).astype(np.uint8))

    tmp = path.with_name(path.name + ".part")
    if size == "small":
        first = frame(0)
        first.save(tmp, format="GIF", save_all=True, append_images=(frame(i) for i in range(1, frames)), duration=40, loop=0)
    else:
        tmp.mkdir(parents=True, exist_ok=True)
        for i in range(frames):
            frame(i).save(tmp / f"frame-{i + 1:04d}.png", compress_level=1)
    tmp.rename(path)
    return path


def work_animation(size: str, frames: int, source: str, traced: bool, check: bool) -> dict:
    import gc
    import shutil
    import tracemalloc

    import palette_thief as pt
    from palette_thief.imageio import iter_frames, load_frames, save_frames

    src = anim_path(size, frames, source)
    colours, shares = pt.palette(picture(source, 360, 640, seed=7), 6)
    out_dir = Path(tempfile.mkdtemp(prefix="pt-anim-"))
    target = out_dir / ("out.gif" if src.suffix == ".gif" else "out")
    stamps: list[float] = []
    gc.collect()
    if traced:
        tracemalloc.start()
    base, _, how = rss()
    t0 = time.perf_counter()
    pt.transfer_animation(src, target, colours, shares, progress=lambda done, total: stamps.append(time.perf_counter()))
    seconds = time.perf_counter() - t0
    _, peak, _ = rss()
    traced_mib = tracemalloc.get_traced_memory()[1] / 2**20 if traced else None
    if traced:
        tracemalloc.stop()
    per_frame = np.diff([t0, *stamps]) if stamps else np.array([seconds])
    res = {"seconds": seconds, "per_frame_ms": [float(np.median(per_frame) * 1000), float(np.percentile(per_frame, 10) * 1000),
                                                float(np.percentile(per_frame, 90) * 1000)],
           "rss_mib": peak - base, "traced_mib": traced_mib, "rss_method": how, "tracemalloc_on": traced}
    if check:   # streaming result == transfer_frames on frames held in memory, written the same way
        loaded, info = load_frames(src)
        ref = out_dir / ("ref.gif" if src.suffix == ".gif" else "ref")
        save_frames(pt.transfer_frames(loaded, colours, shares), ref, {**info, "count": len(loaded)})
        same = all(np.array_equal(a, b) for a, b in zip(iter_frames(target), iter_frames(ref), strict=True))
        res["streaming_equals_in_memory"] = bool(same)
    shutil.rmtree(out_dir, ignore_errors=True)
    return res


# --- driver ----------------------------------------------------------------------------------------------------------

def spawn(args: list[str]) -> dict:
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, __file__, "--worker", *args], env=env, capture_output=True, text=True)
    if r.returncode:
        return {"error": (r.stderr.strip().splitlines() or ["?"])[-1]}
    return json.loads(r.stdout.strip().splitlines()[-1])


def summarise(runs: list[dict]) -> dict:
    ok = [r for r in runs if "error" not in r]
    if not ok:
        return {"error": runs[0]["error"]}
    warm = [t for r in ok for t in r["times"]] or [r["cold"] for r in ok]
    traced = [r["traced_mib"] for r in ok if r["traced_mib"] is not None]
    return {"median_s": statistics.median(warm), "min_s": min(warm), "max_s": max(warm), "n": len(warm),
            "cold_s": statistics.median(r["cold"] for r in ok), "rss_mib": statistics.median(r["rss_mib"] for r in ok),
            "rss_spread_mib": [min(r["rss_mib"] for r in ok), max(r["rss_mib"] for r in ok)],
            "traced_mib": max(traced) if traced else None, "input_mib": ok[0]["input_mib"],
            "rss_method": ok[0]["rss_method"]}


def fmt_time(s: float) -> str:
    return f"{s * 1000:.0f} ms" if s < 1 else f"{s:.2f} s"


def image_table(results: dict, sizes: list[str], cases: list[str]) -> list[str]:
    head = "| Workload | " + " | ".join(f"{s} time (min–max) | {s} RSS / traced" for s in sizes) + " |"
    rows = [head, "| --- |" + " --- | --- |" * len(sizes)]
    for case in cases:
        cells = []
        for s in sizes:
            r = results.get(f"{case} @ {s}")
            if not r or "error" in r:
                cells += ["–" if not r else "error", "–"]
                continue
            cells.append(f"{fmt_time(r['median_s'])} ({fmt_time(r['min_s'])}–{fmt_time(r['max_s'])})")
            traced = "" if r["traced_mib"] is None else f" / {r['traced_mib']:.0f}"
            cells.append(f"{r['rss_mib']:.0f}{traced} MiB ({(r['traced_mib'] or r['rss_mib']) / r['input_mib']:.2f}× input)")
        rows.append(f"| {case} | " + " | ".join(cells) + " |")
    return rows


def anim_table(results: dict) -> list[str]:
    rows = ["| Animation | Frames | Total | Per frame, median (10th–90th pct) | Peak RSS above start | Traced peak |",
            "| --- | --- | --- | --- | --- | --- |"]
    for key, r in results.items():
        if "error" in r:
            rows.append(f"| {key} | | error: {r['error']} | | | |")
            continue
        size, frames = key.split(" x ")
        pf = r["per_frame_ms"]
        traced = "–" if r.get("traced_mib") is None else f"{r['traced_mib']:.1f} MiB"
        rows.append(f"| {size} | {frames} | {r['seconds']:.1f} s | {pf[0]:.1f} ms ({pf[1]:.1f}–{pf[2]:.1f}) "
                    f"| {r['rss_mib']:.0f} MiB | {traced} |")
    return rows


def accuracy_table(acc: dict) -> list[str]:
    rows = ["| Size | Workload | float32 vs float64 |", "| --- | --- | --- |"]
    for size, r in acc.items():
        if "error" in r:
            rows.append(f"| {size} | | error: {r['error']} |")
            continue
        for name, v in r.items():
            if "max" in v:
                text = (f"CIEDE2000 max {v['max']:.2g}, 99.9th pct {v['p99.9']:.1e}, 99th pct {v['p99']:.1e}, "
                        f"mean {v['mean']:.1e}; {v['over_0.01']} pixels over 0.01, {v['over_0.5']} over 0.5")
            else:
                text = (f"{v['pixels_changed']} pixels ({v['share_changed']:.1e}) take another colour, at most "
                        f"{v['worst_extra_distance']:.1e} Lab units farther than the nearest")
            rows.append(f"| {size} | {name} | {text} |")
    return rows


def write_benchmarks(text: str) -> None:
    path = ROOT / "BENCHMARKS.md"
    doc = path.read_text(encoding="utf-8")
    start, end = "<!-- scaling:start -->", "<!-- scaling:end -->"
    block = f"{start}\n{text.strip()}\n{end}"
    if start in doc:
        before, rest = doc.split(start, 1)
        doc = before + block + rest.split(end, 1)[1]
    else:
        anchor = "## Drawn scenes"
        doc = doc.replace(anchor, f"## Scaling to 4K, 8K and long animations\n\n{block}\n\n{anchor}", 1)
    path.write_text(doc, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worker", nargs="+", help=argparse.SUPPRESS)
    ap.add_argument("--source", choices=("synthetic", "photos"), default="synthetic")
    ap.add_argument("--sizes", default="1080p,4k,8k")
    ap.add_argument("--cases", default="all", help="comma-separated case names or groups (palettes, transfers, posterises, "
                    "accuracy, animation); 'all' or 'images'")
    ap.add_argument("--runs", type=int, default=3, help="processes per case (rounds)")
    ap.add_argument("--repeat", type=int, default=2, help="warm runs per process after the cold one")
    ap.add_argument("--frames", default=",".join(map(str, ANIM_FRAMES)))
    ap.add_argument("--anim-sizes", default=",".join(ANIM_SIZES))
    ap.add_argument("--quick", action="store_true", help="1080p and 4K, 2 rounds, animations of 100 and 500 small frames")
    ap.add_argument("--json", type=Path, default=ROOT / "benchmarks" / "scaling.json")
    ap.add_argument("--markdown", type=Path, default=ROOT / "benchmarks" / "scaling.md")
    ap.add_argument("--write-benchmarks", action="store_true", help="write the summary into BENCHMARKS.md")
    args = ap.parse_args()
    if args.worker:
        kind, *rest = args.worker
        if kind == "image":
            out = work_image(rest[0], rest[1], rest[2], int(rest[3]), rest[4] == "1")
        elif kind == "accuracy":
            out = work_accuracy(rest[0], rest[1])
        else:
            out = work_animation(rest[0], int(rest[1]), rest[2], rest[3] == "1", rest[4] == "1")
        print(json.dumps(out))
        return 0
    if args.quick:
        args.sizes, args.runs, args.frames, args.anim_sizes = "1080p,4k", 2, "100,500", "small"
    sizes = [s.strip() for s in args.sizes.split(",") if s.strip()]
    wanted = [c.strip() for c in args.cases.split(",") if c.strip()]
    if "all" in wanted:
        wanted += [*CASES, "accuracy", "animation"]
    if "images" in wanted:
        wanted += [*CASES]
    cases = list(dict.fromkeys(c for w in wanted for c in ([w] if w in CASES else GROUPS.get(w, [])) if c in CASES))
    unknown = [w for w in wanted if w not in CASES and w not in GROUPS and w not in ("all", "images", "accuracy", "animation")]
    if unknown:
        ap.error(f"unknown cases: {', '.join(unknown)}; choose from {', '.join(CASES)}")
    frames = [int(f) for f in args.frames.split(",") if f.strip()]
    anim_sizes = [s.strip() for s in args.anim_sizes.split(",") if s.strip()]

    info = {"date": dt.datetime.now().isoformat(timespec="seconds"), "source": args.source,
            "photos": str(PHOTOS) if args.source == "photos" else None, "machine": machine(),
            "runs": args.runs, "repeat": args.repeat}
    print(f"load at start: {info['machine']['load']}", file=sys.stderr)
    for s in sizes:   # build (and cache) the pictures once, before anything is timed
        picture(args.source, *SIZES[s])
    picture(args.source, 360, 640, seed=7)

    raw: dict[str, list[dict]] = {f"{c} @ {s}": [] for c in cases for s in sizes}
    keys = list(raw)
    for rnd in range(args.runs):
        order = keys[rnd % len(keys):] + keys[:rnd % len(keys)] if keys else []   # a different case goes first each round
        for i, key in enumerate(order):
            case, size = key.split(" @ ")
            raw[key].append(spawn(["image", case, size, args.source, str(args.repeat), "1" if rnd == 0 else "0"]))
            r = raw[key][-1]
            print(f"round {rnd + 1}/{args.runs} [{i + 1}/{len(order)}] {key}: "
                  + (r.get("error") or f"{r['cold']:.2f} s cold, {r['times']}, rss {r['rss_mib']:.0f} MiB"), file=sys.stderr)
    results = {k: summarise(v) for k, v in raw.items() if v}

    accuracy = {}
    if "accuracy" in wanted:
        for s in sizes:
            accuracy[s] = spawn(["accuracy", s, args.source])
            print(f"accuracy {s}: {accuracy[s]}", file=sys.stderr)

    anims = {}
    if "animation" in wanted:
        for size in anim_sizes:
            for n in frames:
                make_animation(size, n, args.source)
                key = f"{size} x {n}"
                anims[key] = spawn(["animation", size, str(n), args.source, "0", "1" if n == min(frames) else "0"])
                if "error" not in anims[key]:
                    traced = spawn(["animation", size, str(n), args.source, "1", "0"])
                    anims[key]["traced_mib"] = traced.get("traced_mib")
                print(f"animation {key}: {anims[key]}", file=sys.stderr)
    info["load_at_end"] = load()

    m = info["machine"]
    lines = [f"Measured {info['date'][:10]} on {m.get('processor', '?')} ({m['cpus']} logical CPUs"
             + (f", {m['memory_gib']} GiB" if "memory_gib" in m else "") + f"), Python {m['python']}, numpy {m['numpy']}, "
             f"{m['platform']}. Input: {args.source} pictures, float64. Load when it started: {m['load']}; "
             f"when it ended: {info['load_at_end']}.", "",
             f"Time: median of {args.runs} processes × {args.repeat} warm runs, (fastest–slowest). RSS: the process's peak "
             "resident memory above what it held before the call (first, cold call). Traced: tracemalloc's peak, "
             "deterministic. Ratios are to the input picture's own size.", ""]
    if results:
        lines += image_table(results, sizes, cases) + [""]
    if accuracy:
        lines += ["Accuracy of the float32 full-size pass against float64:", ""] + accuracy_table(accuracy) + [""]
    if anims:
        checks = [f"{k}: {'equal' if v['streaming_equals_in_memory'] else 'DIFFERENT'}"
                  for k, v in anims.items() if "streaming_equals_in_memory" in v]
        lines += ["`transfer_animation`, file to file (small: GIF in and out; 720p: a folder of PNG frames in and out):", ""]
        lines += anim_table(anims) + [""]
        if checks:
            lines += ["Streaming result against `transfer_frames` on frames in memory: " + "; ".join(checks) + ".", ""]
    text = "\n".join(lines)
    print(text)
    args.json.write_text(json.dumps({"info": info, "images": results, "raw": raw, "accuracy": accuracy,
                                     "animations": anims}, indent=1), encoding="utf-8")
    args.markdown.write_text("# Scaling\n\nWritten by `benchmarks/scaling.py`.\n\n" + text, encoding="utf-8")
    if args.write_benchmarks:
        write_benchmarks(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
