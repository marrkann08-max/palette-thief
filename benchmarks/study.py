"""Score the blind preference study (docs/study/), following docs/study/PROTOCOL.md.

    python benchmarks/study.py answers/*.json                 # print the report
    python benchmarks/study.py responses.csv                  # the answers form's responses, exported as CSV
    python benchmarks/study.py answers/*.json --csv pairs.csv # also the pairwise table as CSV
    python benchmarks/study.py answers/*.json --readme        # also write the README block <!-- photos:study -->

Each .json file is one person's answers, as downloaded from the study page; a .csv file is the answers
form's responses (the page sends each finished run there), one person per row. The pilot's primary test, the exclusion rules, the
Bradley-Terry model with participant-level bootstrap intervals, the pairwise sign tests with Holm's
correction, the position-bias check and the agreement measure are in benchmarks/study_analysis.py.
No results exist until real people have taken part; there is nothing to run this on before then.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import study_analysis as sa

ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / "docs" / "study" / "study.json"
OURS = "palette-thief"
NAMES = {"palette-thief": "Palette Thief", "reinhard-50": "Reinhard at 50%", "histogram-50": "Lab histogram matching at 50%",
         "mkl-50": "Monge-Kantorovich linear at 50%"}
PAGE = 3      # the page version analysed: the pilot (docs/study/PROTOCOL.md, "Amendment 1")
TRIALS = 14   # 12 comparisons and 2 attention checks per run of page version 3


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+", help="answer files downloaded from the study page, or the answers form's CSV export")
    ap.add_argument("--boot", type=int, default=2000, help="bootstrap resamples of participants (default 2000)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--ties", choices=("split", "davidson"), default="split", help="how Bradley-Terry treats ties")
    ap.add_argument("--csv", type=Path, help="write the pairwise table here")
    ap.add_argument("--readme", action="store_true", help="write the report into README.md's study block")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    version = json.loads(STUDY.read_text(encoding="utf-8"))["version"]
    try:
        sessions = sa.load_sessions(args.files)
        res = sa.analyse(sessions, study_version=version, expected_trials=TRIALS, reference=OURS,
                         n_boot=args.boot, seed=args.seed, ties=args.ties, page_version=PAGE)
    except ValueError as e:
        raise SystemExit(f"study.py: {e}") from e
    lines = sa.report(res, NAMES)
    print("\n".join(lines))
    if args.csv:
        args.csv.write_text(sa.pairs_csv(res), encoding="utf-8")
    if args.readme:
        import photos  # imported here: it loads the whole benchmark
        photos.fill_readme({"study": lines})


if __name__ == "__main__":
    main(sys.argv[1:])
