"""Where transfer's time and memory go at 4K and 8K, and what some changes to it would save.

    python benchmarks/scaling_profile.py                   # 4K and 8K: profile, stages, prototypes
    python benchmarks/scaling_profile.py --sizes 4k --only stages,threads
    python benchmarks/scaling_profile.py --json benchmarks/scaling_profile.json

Sections (``--only``):

- ``profile``: cProfile of ``transfer`` (the 20 functions with most time of their own).
- ``stages``: ``TransferPlan.apply`` copied here with a timer around each step (line-level timing of the hot path),
  and tracemalloc's peak inside each step.
- ``prototypes``: copies of ``apply`` changed one way each, timed against the library's (interleaved, median of
  ``--runs``), with peak memory and the CIEDE2000 difference from the float64 reference:
  ``threads-N`` (row bands on a pool of N threads; numpy releases the GIL in most of the work),
  ``float32`` (float32 in and out: the input, the result and every step),
  ``uint8-out`` (each band written straight to 8 bits, as ``save_image`` would; no float result),
  ``fast-box`` (the guided filter's window sums by slicing instead of fancy indexing),
  ``matmul-blend`` (the soft blend's distances as |x|^2 - 2x.c + |c|^2, no (n, k, 3) array),
  ``combined`` (float32 + fast-box + matmul-blend + 8 threads).
- ``plan``: how much of ``transfer`` is planning, i.e. what reusing a plan saves.
- ``patches``: the library with fast-box, matmul-blend and fast-lab (a float32 rgb_to_lab built on exp2/log2)
  swapped into ``palette_thief.core``, on small animation frames, 720p, 4K and k=48 (once per run, not per size).

Nothing here changes the library: every variant is a copy in this file.
"""
from __future__ import annotations

import argparse
import cProfile
import gc
import io
import json
import os
import pstats
import statistics
import sys
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import scaling

import palette_thief as pt
from palette_thief import core
from palette_thief.core import (
    _CHUNK,
    _GUIDE_EPS,
    _GUIDE_SIDE,
    _as_image,
    _from_lab,
    _result,
    _shrink,
    _stretch_columns,
    _stretch_rows,
    recolour,
    rgb_to_lab,
)

# --- variants of the pieces ------------------------------------------------------------------------------------------

def _window_diff(s: np.ndarray, r: int, axis: int) -> np.ndarray:
    """out[y] = s[min(y + r + 1, n)] - s[max(y - r, 0)] along ``axis`` (s has n + 1 entries there), by slicing only."""
    s = np.moveaxis(s, axis, 0)
    n = s.shape[0] - 1
    out = np.empty((n,) + s.shape[1:], dtype=s.dtype)
    inner = max(0, n - r)          # rows whose window end is still inside
    out[:inner] = s[r + 1:r + 1 + inner]
    out[inner:] = s[n]
    out[r:] -= s[:inner]           # rows whose window start is past the border
    out[:min(r, n)] -= s[0]
    return np.moveaxis(out, 0, axis)


def box_slices(a: np.ndarray, r: int) -> np.ndarray:
    """``core._box`` with the window sums taken by slicing a summed-area table, not by fancy indexing (which copies
    the whole table eight times)."""
    h, w = a.shape[:2]
    extra = a.shape[2:]
    s = np.zeros((h + 1, w + 1) + extra, dtype=np.result_type(a.dtype, np.float32))
    np.cumsum(a, 0, out=s[1:, 1:])
    np.cumsum(s[1:, 1:], 1, out=s[1:, 1:])
    total = _window_diff(_window_diff(s, r, 0), r, 1)
    y, x = np.arange(h), np.arange(w)
    count = np.outer(np.minimum(y + r + 1, h) - np.maximum(y - r, 0), np.minimum(x + r + 1, w) - np.maximum(x - r, 0))
    return total / count.reshape((h, w) + (1,) * len(extra)).astype(total.dtype)


def lab_fast(rgb: np.ndarray) -> np.ndarray:
    """``core.rgb_to_lab`` for float32 (in [0, 1]) with both curves as exp2(log2(x) * p), which numpy vectorises,
    instead of np.power and np.cbrt. Within 2e-4 of it in Lab. Other dtypes go to the library's."""
    if rgb.dtype != np.float32 or rgb.min() < 0:
        return _lab_orig(rgb)
    t = np.float32
    lin = np.maximum(rgb, t(0.04045))
    lin += t(0.055)
    lin *= t(1 / 1.055)
    np.log2(lin, out=lin)
    lin *= t(2.4)
    np.exp2(lin, out=lin)
    np.copyto(lin, rgb / t(12.92), where=rgb <= t(0.04045))
    xyz = lin @ (core._M.T / core._WHITE).astype(np.float32)
    f = np.log2(np.maximum(xyz, t(1e-30)))
    f *= t(1 / 3)
    np.exp2(f, out=f)
    np.copyto(f, (t(24389 / 27) * xyz + 16) / 116, where=xyz <= t(216 / 24389))
    lab = np.empty_like(f)
    lab[..., 0] = 116 * f[..., 1] - 16
    lab[..., 1] = 500 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200 * (f[..., 1] - f[..., 2])
    return lab


_lab_orig = core.rgb_to_lab


def guided_coeffs(guide, p, r, eps, box=core._box):
    gx = guide[..., None] if p.ndim == 3 else guide
    mean_g, mean_p = box(gx, r), box(p, r)
    var_g = box(gx * gx, r) - mean_g ** 2
    a = (box(gx * p, r) - mean_g * mean_p) / (var_g + eps)
    b = mean_p - a * mean_g
    return box(a, r), box(b, r)


def blend_matmul(lab, centres, shift):
    """``core._blended_shift`` with distances from one matrix product: (n, k) instead of (n, k, 3)."""
    d = (lab * lab).sum(1)[:, None] - 2 * lab @ centres.T + (centres * centres).sum(1)
    d -= d.min(1, keepdims=True)
    np.maximum(d, 0, out=d)
    w = np.exp(-d / 60.0)
    w /= w.sum(1, keepdims=True)
    return w @ shift


def shift_of(plan, lab, xy=None, blend=core._blended_shift):
    if plan.spatial:
        lab = np.concatenate([lab, xy * plan.spatial], -1)
    return blend(lab, plan.centres, plan.shifts)


def apply_variant(plan, img, gamut="map", threads=1, dtype=np.float64, out_uint8=False, box=core._box,
                  blend=core._blended_shift, band_px=_CHUNK, timer=None, to_lab=rgb_to_lab):
    """``TransferPlan.apply`` (smooth, no mask, not spatial), with the changes named by the arguments."""
    t = timer or (lambda name: _Null())
    with t("as_image"):
        target, alpha = _as_image(img) if dtype == np.float64 else (np.asarray(img), None)
    h, w = target.shape[:2]
    with t("alloc out"):
        out = np.empty(target.shape, np.uint8 if out_uint8 else dtype)
    with t("shrink"):
        s = max(1, -(-max(h, w) // _GUIDE_SIDE))
        shrunk = _shrink(target, s)
    with t("small to lab"):
        small = rgb_to_lab(shrunk)
    hs, ws = small.shape[:2]
    with t("shift_of (blend)"):
        offset = shift_of(plan, small.reshape(-1, 3), None, blend).reshape(hs, ws, 3)
    with t("guided filter"):
        a, b = guided_coeffs(small[..., 0] / 100, offset, max(2, round(min(hs, ws) / 100)), _GUIDE_EPS, box)
    with t("stretch columns"):
        wide = _stretch_columns(np.concatenate([a, b], -1).astype(np.float32), w)
    band = max(1, band_px // w)

    def one(y):
        y1 = min(h, y + band)
        with t("band: to float32"):
            rgb = target[y:y1] if target.dtype == np.float32 else target[y:y1].astype(np.float32)
        with t("band: rgb_to_lab"):
            lab = to_lab(rgb)
        with t("band: stretch rows"):
            ab = _stretch_rows(wide, h, y, y1)
        with t("band: offset"):
            lab += ab[..., :3] * (lab[..., :1] / 100) + ab[..., 3:]
        with t("band: from_lab"):
            res = _from_lab(lab, gamut)
        with t("band: store"):
            if out_uint8:
                out[y:y1] = (np.clip(res, 0, 1) * 255 + 0.5).astype(np.uint8)
            else:
                out[y:y1] = res

    rows = range(0, h, band)
    if threads > 1:
        with ThreadPoolExecutor(threads) as ex:
            list(ex.map(one, rows))
    else:
        for y in rows:
            one(y)
    with t("result"):
        return out if out_uint8 or dtype != np.float64 else _result(out, alpha, gamut)


class _Null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Stages:
    """Wall time and tracemalloc peak per named step."""

    def __init__(self):
        self.seconds: dict[str, float] = {}
        self.calls: dict[str, int] = {}

    def __call__(self, name):
        stages = self

        class _T:
            def __enter__(self):
                self.t0 = time.perf_counter()

            def __exit__(self, *a):
                stages.seconds[name] = stages.seconds.get(name, 0.0) + time.perf_counter() - self.t0
                stages.calls[name] = stages.calls.get(name, 0) + 1
        return _T()


def from_lab_stages(lab, timer):
    """``lab_to_rgb(lab, "map")`` split into its steps, to see what the gamut mapping costs."""
    with timer("from_lab: lab -> linear"):
        lin = core._lab_to_linear(lab)
    with timer("from_lab: find outside"):
        flat = lin.reshape(-1, 3)
        outside = np.flatnonzero(np.any((flat < -1e-7) | (flat > 1 + 1e-7), 1))
    with timer("from_lab: map outside"):
        if len(outside):
            flat[outside] = core._map_into_gamut(flat[outside])
    with timer("from_lab: encode"):
        return core._encode(lin), len(outside)


# --- sections --------------------------------------------------------------------------------------------------------

def setup(size: str, source: str):
    h, w = scaling.SIZES[size]
    img = scaling.picture(source, h, w)
    cols, shares = pt.palette(scaling.picture(source, 360, 640, seed=7)[::-1, ::-1].copy(), 6)
    plan = pt.plan_transfer(img, cols, source_shares=shares)
    return img, cols, shares, plan


def section_profile(img, cols, shares) -> list[dict]:
    pt.transfer(img, cols, source_shares=shares)
    pr = cProfile.Profile()
    pr.enable()
    pt.transfer(img, cols, source_shares=shares)
    pr.disable()
    st = pstats.Stats(pr, stream=io.StringIO())
    rows = []
    for (file, line, fn), (_, nc, tt, ct, _rest) in sorted(st.stats.items(), key=lambda kv: -kv[1][2])[:20]:
        rows.append({"function": f"{Path(file).name}:{line}({fn})", "calls": nc, "own_s": tt, "cumulative_s": ct})
    return rows


def section_stages(img, plan) -> dict:
    timer = Stages()
    orig = recolour._from_lab
    outside = [0]

    def staged(lab, gamut):
        res, n = from_lab_stages(lab, timer)
        outside[0] += n
        return res

    apply_variant(plan, img)   # warm up
    gc.collect()
    recolour._from_lab = staged
    try:
        globals()["_from_lab"] = staged
        t0 = time.perf_counter()
        apply_variant(plan, img, timer=timer)
        total = time.perf_counter() - t0
    finally:
        recolour._from_lab = orig
        globals()["_from_lab"] = orig
    return {"total_s": total, "stages_s": timer.seconds, "calls": timer.calls,
            "out_of_gamut_share": outside[0] / (img.shape[0] * img.shape[1])}


def peak_traced(fn) -> tuple[float, object]:
    gc.collect()
    tracemalloc.start()
    res = fn()
    peak = tracemalloc.get_traced_memory()[1] / 2**20
    tracemalloc.stop()
    return peak, res


def section_prototypes(img, plan, runs: int, threads_list=(2, 4, 8)) -> dict:
    img32 = img.astype(np.float32)
    ref = scaling.apply_f64(plan, img)
    variants = {
        "library apply": lambda: plan.apply(img),
        "copy of apply": lambda: apply_variant(plan, img),
        **{f"threads-{n}": (lambda n=n: apply_variant(plan, img, threads=n)) for n in threads_list},
        "float32": lambda: apply_variant(plan, img32, dtype=np.float32),
        "uint8-out": lambda: apply_variant(plan, img, out_uint8=True),
        "fast-box": lambda: apply_variant(plan, img, box=box_slices),
        "matmul-blend": lambda: apply_variant(plan, img, blend=blend_matmul),
        "fast-lab": lambda: apply_variant(plan, img, to_lab=lab_fast),
        "combined": lambda: apply_variant(plan, img32, dtype=np.float32, box=box_slices, blend=blend_matmul, threads=8,
                                          to_lab=lab_fast),
    }
    times: dict[str, list[float]] = {k: [] for k in variants}
    for fn in variants.values():
        fn()   # warm up
    for r in range(runs):
        names = list(variants) if r % 2 == 0 else list(variants)[::-1]
        for name in names:
            gc.collect()
            t0 = time.perf_counter()
            variants[name]()
            times[name].append(time.perf_counter() - t0)
    out = {}
    base = statistics.median(times["copy of apply"])   # the fair baseline: same code path, only the changes differ
    for name, fn in variants.items():
        peak, res = peak_traced(fn)
        res = np.asarray(res)
        res = res / 255.0 if res.dtype == np.uint8 else res
        acc = scaling.de2000_stats(res, ref)
        med = statistics.median(times[name])
        out[name] = {"median_s": med, "min_s": min(times[name]), "max_s": max(times[name]), "speedup": base / med,
                     "traced_mib": peak, "ratio_to_input": peak * 2**20 / img.nbytes, "de2000_vs_f64": acc}
        print(f"  {name}: {med:.2f} s ({min(times[name]):.2f}-{max(times[name]):.2f}), {base / med:.2f}x, "
              f"{peak:.0f} MiB, dE00 max {acc['max']:.1e}", file=sys.stderr)
    return out


PATCHES = {"fast-box": {"_box": box_slices}, "matmul-blend": {"_blended_shift": blend_matmul},
           "fast-lab": {"rgb_to_lab": lab_fast}}
PATCHES["all three"] = {k: v for p in PATCHES.values() for k, v in p.items()}


def section_patches(source: str, runs: int) -> dict:
    """The library itself with pieces of core swapped for this file's versions: what each saves on whole calls,
    including small animation frames (where the guided filter and the blend are most of the work) and k=48."""
    from palette_thief.core import (
        bands,
        clustering,
        colourspace,
        difference,
        filtering,
        matching,
        recolour,
        regions,
        sampling,
        transport,
        validation,
    )

    # Each piece is swapped in every module that uses it (and in palette_thief.core, which only gathers the names).
    mods = [core, bands, clustering, colourspace, difference, filtering, matching, recolour, regions, sampling, transport, validation]
    src = scaling.picture(source, 360, 640, seed=7)[::-1, ::-1].copy()
    pals = {k: pt.palette(src, k) for k in (6, 48)}
    work = {}
    for size, (h, w) in (("320x180 frame", (180, 320)), ("720p frame", (720, 1280)), ("4k", scaling.SIZES["4k"])):
        img = scaling.picture(source, h, w)
        plan = pt.plan_transfer(img, *pals[6][:1], source_shares=pals[6][1])
        work[f"plan.apply {size}"] = (lambda img=img, plan=plan: plan.apply(img))
    img = scaling.picture(source, *scaling.SIZES["1080p"])
    work["transfer k=48 1080p"] = lambda: pt.transfer(img, pals[48][0], source_shares=pals[48][1])
    work["transfer k=48 smooth=False 1080p"] = lambda: pt.transfer(img, pals[48][0], source_shares=pals[48][1], smooth=False)
    originals = {(m, name): getattr(m, name) for p in PATCHES.values() for name in p for m in mods if hasattr(m, name)}
    variants = ["library", *PATCHES]
    out: dict = {}
    for wname, fn in work.items():
        reps = runs * (10 if "frame" in wname else 1)
        times: dict[str, list[float]] = {v: [] for v in variants}
        peaks = {}
        for r in range(reps):
            for v in (variants if r % 2 == 0 else variants[::-1]):
                for name, f in PATCHES.get(v, {}).items():
                    for m in mods:
                        if hasattr(m, name):
                            setattr(m, name, f)
                try:
                    if r == 0:
                        fn()
                        peaks[v] = peak_traced(fn)[0]
                    t0 = time.perf_counter()
                    fn()
                    times[v].append(time.perf_counter() - t0)
                finally:
                    for (m, name), f in originals.items():
                        setattr(m, name, f)
        base = statistics.median(times["library"])
        out[wname] = {v: {"median_s": statistics.median(times[v]), "min_s": min(times[v]), "max_s": max(times[v]),
                          "speedup": base / statistics.median(times[v]), "traced_mib": peaks[v]} for v in variants}
        print(f"  {wname}: " + ", ".join(f"{v} {statistics.median(times[v]) * 1000:.0f} ms "
                                        f"({base / statistics.median(times[v]):.2f}x, {peaks[v]:.0f} MiB)" for v in variants),
              file=sys.stderr)
    return out


def section_plan(img, cols, shares, runs: int) -> dict:
    t_plan, t_apply = [], []
    for _ in range(runs):
        t0 = time.perf_counter()
        plan = pt.plan_transfer(img, cols, source_shares=shares)
        t1 = time.perf_counter()
        plan.apply(img)
        t2 = time.perf_counter()
        t_plan.append(t1 - t0)
        t_apply.append(t2 - t1)
    p, a = statistics.median(t_plan), statistics.median(t_apply)
    return {"plan_s": p, "apply_s": a, "plan_share": p / (p + a)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sizes", default="4k,8k")
    ap.add_argument("--source", choices=("synthetic", "photos"), default="synthetic")
    ap.add_argument("--only", default="profile,stages,prototypes,plan,patches")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--json", type=Path, default=Path(__file__).resolve().parent / "scaling_profile.json")
    args = ap.parse_args()
    only = set(args.only.split(","))
    result = {"machine": scaling.machine(), "source": args.source, "runs": args.runs,
              "blas_threads": os.environ.get("OPENBLAS_NUM_THREADS") or os.environ.get("OMP_NUM_THREADS") or "default"}
    print(f"load: {result['machine']['load']}", file=sys.stderr)
    for size in args.sizes.split(","):
        img, cols, shares, plan = setup(size, args.source)
        r: dict = {}
        if "profile" in only:
            r["profile"] = section_profile(img, cols, shares)
            for row in r["profile"][:12]:
                print(f"  {row['own_s']:7.3f} s own {row['cumulative_s']:7.3f} s cum {row['calls']:6d}  {row['function']}",
                      file=sys.stderr)
        if "stages" in only:
            r["stages"] = section_stages(img, plan)
            s = r["stages"]
            print(f"{size} apply {s['total_s']:.2f} s, out of sRGB {s['out_of_gamut_share']:.1%}", file=sys.stderr)
            for name, sec in sorted(s["stages_s"].items(), key=lambda kv: -kv[1]):
                print(f"  {sec:7.3f} s  {sec / s['total_s']:5.1%}  {name}", file=sys.stderr)
        if "plan" in only:
            r["plan"] = section_plan(img, cols, shares, max(2, args.runs // 2))
            print(f"{size} plan {r['plan']}", file=sys.stderr)
        if "prototypes" in only:
            print(f"{size} prototypes:", file=sys.stderr)
            r["prototypes"] = section_prototypes(img, plan, args.runs)
        result[size] = r
        del img
        gc.collect()
    if "patches" in only:
        print("patched library:", file=sys.stderr)
        result["patches"] = section_patches(args.source, args.runs)
    result["load_at_end"] = scaling.load()
    args.json.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
