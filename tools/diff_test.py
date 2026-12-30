"""Randomised differential testing: the Python package against the JavaScript port (docs/palette.js), on both of the
port's paths (plain JavaScript and the WebAssembly kernels).

    python tools/diff_test.py                 # 200 random cases, seed 0
    python tools/diff_test.py -n 1000 -s 7    # more cases, another seed
    python tools/diff_test.py --keep out.json # keep the cases and Python's answers

Each case draws random inputs (colours, small pictures 1x1 to 32x32, some with transparency, k, seeds and options),
computes Python's answer, and writes them to a JSON file; js/test/differential.mjs computes the same in Node with
docs/palette.js (with setAcceleration off and on) and compares. tests/fixtures/parity.json holds fixed cases; this
finds what fixed cases miss. tests/test_differential.py runs it in the test suite (50 cases; set
PALETTE_THIEF_DIFF_N=1000 for more).

Tolerances (as js/parity.mjs uses them):

- "exact" kinds must agree to rounding: rgb->lab and lab->rgb (clip and map), contrast ratios, readable, harmonies,
  posterise and exact transport plans (1e-9, some with negative costs), every export format's text and the ASE
  bytes (exactly, for random names), Sinkhorn plans (1e-6, the iteration's own tolerance),
  palettes of pictures with at most k distinct 8-bit colours (no clustering choice left: colours 1e-9, shares
  1e-12), and transfers of such pictures (1e-6 unsmoothed; smoothed 1e-4, since the Python smoothing works in
  float32 and the WebAssembly kernels in their own order).
- "perceptual" kinds: pictures of well-separated noisy clusters, where the two sides draw different random numbers
  for k-means: every palette colour within CIEDE2000 1.0 of the other side's nearest, and transfers within a mean
  CIEDE2000 of 1.0 per pixel.
- The JavaScript's two paths must agree to 1e-9 everywhere (the same algorithm, other arithmetic order).

Known, documented differences, which are not counted as failures (each mismatch is still reported by class):

- "round-half": NumPy rounds halves to even, JavaScript's Math.round rounds them up. Where an exact half is met
  (match="rank" with fewer target clusters than palette colours, picking palette colour n*(k-1)/(kt-1); a colour
  channel at exactly x.5/255 when readable() rounds to 8 bits) the sides may pick neighbours.
- "json-escaping": the json and tailwind exports of a palette with a non-ASCII name: Python's json.dumps writes the
  name's non-ASCII characters as backslash-u escapes, JavaScript's JSON.stringify writes them as they are. The same
  JSON, but not the same text (a bug, recorded in tests/test_differential.py); the parsed documents must be equal.
- "oklch-white": OKLCh lightness 1 with chroma is far outside sRGB, and the ports gamut-map it differently (the
  JavaScript gives white, the Python a tinted near-white such as #f3fffe). So readable()'s lighter search can
  succeed on one side only, and the sides return different colours (one of them near white). Allowed when both
  answers pass on both sides' 8-bit check and one is near white (CIELAB L > 95); harmonies near white may
  differ by up to one 8-bit step.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
NODE_SCRIPT = ROOT / "js" / "test" / "differential.mjs"
KINDS = ("convert", "contrast", "harmonies", "transport", "posterise", "palette", "transfer", "export")
NAMES = ("palette", "sunset", "My palette", "2024 brand", "ünïcode café", "a\nb\tc", "--x--", "<b>&amp;</b>", "日本", "")
JS_MATCHES = ("transport", "sinkhorn", "rank")


def _u8(rng, n):
    return rng.integers(0, 256, (n, 3)) / 255


def _separated_colours(rng, m, min_dist=30.0):
    """m 8-bit colours at least min_dist apart in CIELAB (and not at the gamut's very edge, so noise is symmetric)."""
    from palette_thief import rgb_to_lab

    out = []
    while len(out) < m:
        c = rng.integers(25, 231, 3) / 255
        if all(np.linalg.norm(rgb_to_lab(c) - rgb_to_lab(o)) >= min_dist for o in out):
            out.append(c)
    return np.array(out)


def _picture(rng, mode, m):
    """(picture (h, w, 3 or 4), distinct colours used). "few": m flat 8-bit colours; "clustered": m colours with noise."""
    h, w = int(rng.integers(1, 33)), int(rng.integers(1, 33))
    while h * w < (m if mode == "few" else 12 * m):
        h, w = min(32, h + 3), min(32, w + 3)
    colours = _separated_colours(rng, m) if mode == "clustered" else _u8(rng, m)
    # Every colour appears at least once (in the opaque part), so the picture has exactly m.
    idx = np.concatenate([np.arange(m), rng.integers(0, m, h * w - m)])
    rng.shuffle(idx)
    rgb = colours[idx]
    if mode == "clustered":
        rgb = np.clip(rgb + rng.normal(0, 0.015, rgb.shape), 0, 1)
    img = rgb.reshape(h, w, 3)
    if rng.random() < 0.4:   # transparency: hide some pixels of colours that still show elsewhere
        alpha = np.ones(h * w)
        hidden = rng.random(h * w) < 0.25
        seen = np.zeros(m, bool)
        for p in range(h * w):   # keep the first pixel of each colour opaque
            if not seen[idx[p]]:
                seen[idx[p]] = True
                hidden[p] = False
        alpha[hidden] = rng.choice([0.0, 0.2, 0.49], hidden.sum())
        alpha[~hidden & (rng.random(h * w) < 0.2)] = rng.choice([0.5, 0.75])
        img = np.concatenate([img, alpha.reshape(h, w, 1)], -1)
    return img, colours


def _l(a):
    return np.asarray(a, dtype=float).tolist()


def case(rng, kind: str, i: int) -> dict:
    from palette_thief import (
        contrast_ratio,
        harmonies,
        lab_to_rgb,
        palette,
        posterise,
        readable,
        rgb_to_lab,
        transfer,
        transport_plan,
    )

    c: dict = {"id": i, "kind": kind}
    if kind == "convert":
        n = int(rng.integers(1, 40))
        rgb = rng.random((n, 3))
        rgb[rng.random((n, 3)) < 0.1] = 0.0
        rgb[rng.random((n, 3)) < 0.1] = 1.0
        lab = rng.random((n, 3)) * [120, 300, 300] - [10, 150, 150]
        c.update(rgb=_l(rgb), lab=_l(lab), py={"lab": _l(rgb_to_lab(rgb)), "clip": _l(lab_to_rgb(lab)),
                                                "map": _l(lab_to_rgb(lab, gamut="map"))})
    elif kind == "contrast":
        a, b = (_u8(rng, 1)[0] if rng.random() < 0.5 else rng.random(3) for _ in range(2))
        ratio = float(rng.choice([1.0, 3.0, 4.5, 7.0, 21.0, rng.uniform(1, 21)]))
        c.update(a=_l(a), b=_l(b), ratio=ratio, py={"ratio": float(contrast_ratio(a, b)), "readable": _l(readable(a, b, ratio))})
    elif kind == "harmonies":
        col = _u8(rng, 1)[0] if rng.random() < 0.5 else rng.random(3)
        c.update(colour=_l(col), py={k: _l(v) for k, v in harmonies(col).items()})
    elif kind == "transport":
        n, m = int(rng.integers(1, 9)), int(rng.integers(1, 9))
        a, b = rng.random(n), rng.random(m)
        a[rng.random(n) < 0.15] = 0
        b[rng.random(m) < 0.15] = 0
        a[rng.integers(n)] += 0.1   # never all zero
        b[rng.integers(m)] += 0.1
        cost = rng.random((n, m)) * 100
        if rng.random() < 0.3:   # negative costs (a shifted cost gives the same plan)
            cost -= 60
        reg = float(rng.choice([0.05, 0.01]))
        c.update(a=_l(a), b=_l(b), cost=_l(cost), reg=reg,
                 py={"exact": _l(transport_plan(a, b, cost)), "sinkhorn": _l(transport_plan(a, b, cost, method="sinkhorn", reg=reg))})
    elif kind == "posterise":
        h, w = int(rng.integers(1, 33)), int(rng.integers(1, 33))
        img = rng.random((h, w, 3))
        cols = _u8(rng, int(rng.integers(1, 9)))
        c.update(image=_l(img), colours=_l(cols), py={"out": _l(posterise(img, cols))})
    elif kind == "palette":
        mode = "few" if rng.random() < 0.6 else "clustered"
        m = int(rng.integers(1, 7))
        img, _ = _picture(rng, mode, m)
        k = int(rng.integers(m, m + 4)) if mode == "few" else m
        if mode == "few" and m <= 12 and rng.random() < 0.2:
            k = "auto"
        seed, vivid = int(rng.integers(0, 6)), float(rng.choice([0.0, 0.0, 0.5, 1.0]))
        colours, shares = palette(img, k, seed=seed, vivid=vivid)
        c.update(mode=mode, image=_l(img), k=k, seed=seed, vivid=vivid, py={"colours": _l(colours), "shares": _l(shares)})
    elif kind == "transfer":
        mode = "few" if rng.random() < 0.6 else "clustered"
        m = int(rng.integers(1, 6))
        img, _ = _picture(rng, mode, m)
        k = int(rng.integers(m, 7)) if mode == "few" else m
        cols = _u8(rng, k)
        options = {"match": str(rng.choice(JS_MATCHES)), "strength": float(rng.choice([1.0, rng.random()])),
                   "lightness": float(rng.choice([0.0, 0.5, 1.0, rng.random()])), "smooth": bool(rng.random() < 0.5),
                   "gamut": str(rng.choice(["map", "clip"])), "seed": int(rng.integers(0, 4))}
        shares = rng.random(k) + 0.05 if rng.random() < 0.7 else None
        mask = rng.random(img.shape[:2]) if rng.random() < 0.25 else None
        out = transfer(img, cols, source_shares=shares, mask=mask, **options)
        kt = len({tuple(p) for p in np.round(img.reshape(-1, img.shape[-1])[:, :3] * 255).astype(int)[
            img.reshape(-1, img.shape[-1])[:, 3] >= 0.5 if img.shape[-1] == 4 else slice(None)]})
        kt = min(k, kt)
        steps = [n * (k - 1) / (kt - 1) for n in range(kt)] if kt > 1 else []
        known = ["round-half"] if options["match"] == "rank" and any(s % 1 == 0.5 for s in steps) else []
        c.update(mode=mode, image=_l(img), colours=_l(cols), shares=None if shares is None else _l(shares),
                 mask=None if mask is None else _l(mask), options=options, known=known, py={"out": _l(out[..., :3])})
    elif kind == "export":
        from palette_thief import FORMATS, export, to_ase

        k = int(rng.integers(1, 7))
        cols = rng.random((k, 3)) if rng.random() < 0.5 else _u8(rng, k)
        shares = rng.random(k) + 0.01
        name = str(rng.choice(NAMES))
        c.update(colours=_l(cols), shares=_l(shares), name=name,
                 py={**{fmt: export(cols, shares, fmt, name=name) for fmt in FORMATS}, "ase": to_ase(cols, name).hex()})
    return c


def make_cases(n: int, seed: int = 0) -> list[dict]:
    rng = np.random.default_rng(seed)
    return [case(rng, KINDS[i % len(KINDS)], i) for i in range(n)]


def run(n: int = 200, seed: int = 0, keep: str | None = None) -> dict:
    """Make ``n`` cases, check them in Node, and return the report: {"checks", "failures": [...], "known": [...]}."""
    return check_in_node(make_cases(n, seed), seed, keep)


def check_in_node(cases: list[dict], seed: int = 0, keep: str | None = None) -> dict:
    """Check ``cases`` (Python's answers included) with js/test/differential.mjs; its report."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("needs Node.js")
    # js/palette.js and its kernels are copies of docs/ (Node 18 needs the package's "type": "module").
    done = subprocess.run([node, "copy.mjs"], cwd=ROOT / "js", capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(done.stderr)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(keep) if keep else Path(tmp) / "cases.json"
        path.write_text(json.dumps({"seed": seed, "cases": cases}), encoding="utf-8")
        report = Path(tmp) / "report.json"
        done = subprocess.run([node, str(NODE_SCRIPT), str(path), str(report)], capture_output=True, text=True)
        if done.returncode not in (0, 1) or not report.exists():
            raise RuntimeError(f"differential.mjs failed ({done.returncode}):\n{done.stderr}{done.stdout}")
        return json.loads(report.read_text(encoding="utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-n", type=int, default=int(os.environ.get("PALETTE_THIEF_DIFF_N", 200)))
    ap.add_argument("-s", "--seed", type=int, default=0)
    ap.add_argument("--keep", help="write the cases and Python's answers to this file")
    args = ap.parse_args(argv)
    report = run(args.n, args.seed, args.keep)
    for f in report["failures"]:
        print("MISMATCH", json.dumps(f))
    classes: dict[str, int] = {}
    for k in report["known"]:
        classes[k["class"]] = classes.get(k["class"], 0) + 1
    print(f"{report['checks']} checks, {len(report['failures'])} mismatches; known differences: {classes or 'none'}")
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    sys.exit(main())
