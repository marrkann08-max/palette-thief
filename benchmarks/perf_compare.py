"""Compare speed and memory between two versions of the package, on the same machine, in the same run.

    git worktree add ../base origin/main
    python benchmarks/perf_compare.py --base ../base/src --head src
    python benchmarks/perf_compare.py --base ../base/src --head src --markdown summary.md --max-slowdown 1.25

Timings from different machines can't be compared (CI runners differ by 30% or more), so a stored history of
numbers would mostly record which machine ran. Instead both versions run here, alternately, several times each
(so a slow moment on the machine hits both), and the medians are compared. Memory is tracemalloc's peak, which
doesn't depend on the machine, so its limit can be tight.

Exit status 1 when any workload is slower than ``--max-slowdown`` times the base (median of the runs) and the
difference is more than the spread between runs, or uses more than ``--max-memory`` times the base's memory.

A slowdown that buys something (better results for more work) is accepted by naming the workloads in a commit
message trailer, ``Accept-Slowdown: palette, palette_auto (why)``. CI collects the trailers of the commits being
tested and passes the names with ``--accept``; accepted workloads are still measured and shown, marked as
accepted, but don't fail the run. Memory limits can't be waived this way.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

WORKLOADS = ["palette", "palette_auto", "transfer", "transfer_plan_apply", "posterise", "lab_round_trip", "transport_64"]


def worker() -> None:
    """Run every workload once in this process and print their times and peak memory as JSON."""
    import time
    import tracemalloc

    import numpy as np

    import palette_thief as pt
    from palette_thief.core import lab_to_rgb, rgb_to_lab
    from palette_thief.scenes import SCENES

    base = SCENES["sunset"]()
    big = np.kron(base, np.ones((800 // base.shape[0] + 1, 1200 // base.shape[1] + 1, 1)))[:800, :1200]
    photo = np.clip(big + np.random.default_rng(0).normal(0, 0.02, big.shape), 0, 1)
    colours, shares = pt.palette(SCENES["neon"](), 6)
    plan = pt.plan_transfer(photo, colours, source_shares=shares)
    rng = np.random.default_rng(1)
    a, b, cost = rng.random(64), rng.random(64), rng.random((64, 64)) * 100
    jobs = {
        "palette": lambda: pt.palette(photo, 6),
        "palette_auto": lambda: pt.palette(photo, "auto"),
        "transfer": lambda: pt.transfer(photo, colours, source_shares=shares),
        "transfer_plan_apply": lambda: plan.apply(photo),
        "posterise": lambda: pt.posterise(photo, colours),
        "lab_round_trip": lambda: lab_to_rgb(rgb_to_lab(photo)),
        "transport_64": lambda: pt.transport_plan(a, b, cost),
    }
    out = {}
    for name in WORKLOADS:
        jobs[name]()   # warm up: imports, caches
        tracemalloc.start()
        t0 = time.perf_counter()
        jobs[name]()
        seconds = time.perf_counter() - t0
        peak = tracemalloc.get_traced_memory()[1] / 2**20
        tracemalloc.stop()
        out[name] = {"seconds": seconds, "mib": peak}
    print(json.dumps(out))


def run(src: Path) -> dict:
    env = {**os.environ, "PYTHONPATH": str(src.resolve()), "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, __file__, "--worker"], env=env, capture_output=True, text=True, check=True)
    return json.loads(r.stdout.strip().splitlines()[-1])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--base", type=Path)
    ap.add_argument("--head", type=Path, default=Path("src"))
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--max-slowdown", type=float, default=1.25)
    ap.add_argument("--max-memory", type=float, default=1.10)
    ap.add_argument("--markdown", type=Path)
    ap.add_argument("--accept", default="", help="comma-separated workloads whose slowdown is accepted (see above)")
    args = ap.parse_args()
    accepted = {a.strip() for a in args.accept.split(",") if a.strip()}
    unknown = accepted - set(WORKLOADS)
    if unknown:
        ap.error(f"unknown workloads in --accept: {', '.join(sorted(unknown))}")
    if args.worker:
        worker()
        return 0
    if not args.base:
        ap.error("--base is needed")
    results: dict[str, list[dict]] = {"base": [], "head": []}
    for i in range(args.runs):
        for side in (("base", "head") if i % 2 == 0 else ("head", "base")):   # alternate, so drift hits both
            results[side].append(run(args.base if side == "base" else args.head))
        print(f"run {i + 1}/{args.runs}", file=sys.stderr)

    rows, failed = [], []
    for name in WORKLOADS:
        bt = [r[name]["seconds"] for r in results["base"]]
        ht = [r[name]["seconds"] for r in results["head"]]
        bm, hm = statistics.median(bt), statistics.median(ht)
        spread = max(statistics.pstdev(bt), statistics.pstdev(ht))
        mem_b = max(r[name]["mib"] for r in results["base"])
        mem_h = max(r[name]["mib"] for r in results["head"])
        ratio, mratio = hm / bm, (mem_h + 0.5) / (mem_b + 0.5)   # half a MiB of slack for tiny workloads
        slow = ratio > args.max_slowdown and hm - bm > 2 * spread
        heavy = mratio > args.max_memory
        if heavy or (slow and name not in accepted):
            failed.append(name)
        flag = " (slowdown accepted)" if slow and name in accepted and not heavy else " ⚠" if slow or heavy else ""
        rows.append(f"| {name}{flag} | {bm * 1000:.0f} ms | {hm * 1000:.0f} ms | {ratio:.2f}× "
                    f"| {mem_b:.1f} MiB | {mem_h:.1f} MiB | {mratio:.2f}× |")
    table = ["| Workload (1 megapixel) | Base | This change | Time | Base memory | This change | Memory |",
             "| --- | --- | --- | --- | --- | --- | --- |", *rows]
    text = "\n".join(["## Performance against the base", "", f"Median of {args.runs} alternating runs each, same machine. "
                      f"Fails above {args.max_slowdown:.2f}× the time (when beyond the run-to-run spread) or "
                      f"{args.max_memory:.2f}× the memory.", "", *table, ""])
    print(text)
    if args.markdown:
        args.markdown.write_text(text, encoding="utf-8")
    if failed:
        print("slower or heavier: " + ", ".join(failed), file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
