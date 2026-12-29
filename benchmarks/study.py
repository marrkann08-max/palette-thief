"""Score the blind preference study (docs/study/): how often people prefer Palette Thief's repaint.

    python benchmarks/study.py results/*.json

Each file is one person's answers, as downloaded from the study page. For each method Palette
Thief was compared with, it reports the share of decided comparisons that went to Palette Thief
(ties counted as half), with a 95% interval from resampling people (so one enthusiastic person
can't narrow it), and writes the README block <!-- photos:study -->.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import photos

OURS = "palette-thief"
NAMES = {"reinhard-50": "Reinhard at 50%", "histogram-50": "Lab histogram matching at 50%",
         "mkl-50": "Monge-Kantorovich linear at 50%"}


def score(answers):
    """Per other method: [wins for ours, comparisons], ties as half a win."""
    out = defaultdict(lambda: [0.0, 0])
    for a in answers:
        other = a["right"] if a["left"] == OURS else a["left"]
        ours_side = "left" if a["left"] == OURS else "right"
        out[other][0] += 1.0 if a["choice"] == ours_side else 0.5 if a["choice"] == "same" else 0.0
        out[other][1] += 1
    return out


def main(paths):
    people = [json.loads(Path(p).read_text(encoding="utf-8"))["answers"] for p in paths]
    if not people:
        raise SystemExit("give the downloaded answer files")
    per_person = [score(a) for a in people]
    rng = np.random.default_rng(0)
    rows = ["| Palette Thief against | Preferred Palette Thief | 95% interval | Comparisons |", "| --- | --- | --- | --- |"]
    for other, label in NAMES.items():
        wins = np.array([p[other][0] for p in per_person])
        n = np.array([p[other][1] for p in per_person])
        if n.sum() == 0:
            continue
        boot = []
        for _ in range(4000):
            pick = rng.integers(0, len(people), len(people))
            if n[pick].sum():
                boot.append(wins[pick].sum() / n[pick].sum())
        lo, hi = np.percentile(boot, [2.5, 97.5])
        rows.append(f"| {label} | {wins.sum() / n.sum():.0%} | {lo:.0%}–{hi:.0%} | {int(n.sum())} |")
    rows += ["", f"{len(people)} people, {sum(len(a) for a in people)} comparisons; ties count as half."]
    print("\n".join(rows))
    photos.fill_readme({"study": rows})


if __name__ == "__main__":
    main(sys.argv[1:])
