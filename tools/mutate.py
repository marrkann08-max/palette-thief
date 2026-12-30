"""Mutation testing: break the algorithms one small change at a time and check that the tests notice.

    python tools/mutate.py                      # every mutant of every algorithm (about 2,000; 1 to 2 hours on 16 cores)
    python tools/mutate.py --sample 120         # a fixed random 120 of them (CI)
    python tools/mutate.py --only transport_plan,ciede2000
    python tools/mutate.py --only core/transport.py     # every algorithm in one file
    python tools/mutate.py --min-score 72       # exit 1 if fewer than 72% of mutants are caught

Line coverage shows that tests run a line, not that they check what it computes. Here each mutant is a copy of
the package with one change in one function: an operator swapped (+ for -, < for <=, and for or), a constant
nudged, a sign dropped, or min swapped with max (argmin with argmax, minimum with maximum). The tests run against
the copy; if they still pass, the mutant "survived" and the change went unnoticed.

Some survivors are equivalent (the change makes no difference: ``<`` for ``<=`` where equality cannot happen, a
nudged tolerance), so 100% is not the target. Each survivor is listed with its line, to be read: either it is
equivalent, or a test is missing. Mutants that hang past the time limit count as caught, as do crashes.

Written for this project rather than using mutmut or cosmic-ray, because both need a POSIX shell (this one
runs on Windows too) and neither picks tests per module.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "src" / "palette_thief"

# The algorithms, and the tests that check each module (fast ones only: no browser, no timing, no fuzzing).
TARGETS = {
    "core/colourspace.py": ["rgb_to_lab", "_lab_to_linear", "_encode", "lab_to_rgb", "_linear_to_oklab", "_oklab_to_linear",
                            "_map_into_gamut"],
    "core/clustering.py": ["kmeans_pp_init", "kmeans", "choose_k", "palette"],
    "core/sampling.py": ["_distinct"],
    "core/filtering.py": ["_box", "_guided_coeffs", "guided_filter"],
    "core/transport.py": ["transport_plan", "_sinkhorn", "_round_to_marginals", "_unbalanced", "_partial", "_exact"],
    "core/matching.py": ["_cluster_shifts"],
    "core/regions.py": ["_components", "_regions"],
    "core/recolour.py": ["posterise", "_blended_shift", "plan_transfer", "apply", "colour_mask", "_masked", "_keep_unmasked",
                         "_plan_from_sample", "_check_plan_options"],
    "core/difference.py": ["ciede2000", "delta_e"],
    "dither.py": ["bayer_matrix", "blue_noise", "ordered", "floyd_steinberg", "_threshold_map"],
    "temporal.py": ["_histogram", "_chi_square", "push", "scene_cuts", "add", "pixels", "plan_scenes", "_frame_plans",
                    "temporal_flicker"],
    "wide.py": ["decode_srgb", "encode_srgb", "to_display_p3", "from_display_p3", "_map_into", "lab_to_wide", "in_srgb", "in_display_p3"],
    "icc.py": ["_adapt", "adaptation_matrix", "__call__", "to_srgb", "is_srgb", "display_p3_profile"],
    "rawio.py": ["_unfilter", "read_png", "write_png16", "read_hdr", "write_hdr", "tone_map", "_hable", "_aces"],
    "vision.py": ["cvd_matrix", "simulate_cvd", "cvd_confusions"],
    "metrics.py": ["_cie94", "_cmc", "_compress", "_cam16_jmh", "lab_to_cam16_ucs", "colour_difference", "_w2_1d", "sliced_wasserstein",
                   "picture_difference", "gamut_clipping", "quantisation_error"],
    "gamutplot.py": ["spectral_locus", "chromaticity", "oklch", "gamut_svg", "hue_wheel_svg"],
    "design.py": ["relative_luminance", "contrast_ratio", "readable", "best_text_colour", "harmonies", "contrast_table"],
    "export.py": ["to_hex", "_rgb255", "_css", "_svg", "_tokens", "to_ase"],
}
# Every module of core is checked by every core test: they call it through the others.
CORE_TESTS = ["tests/test_core.py", "tests/test_transport.py", "tests/test_ciede2000.py", "tests/test_oklab.py", "tests/test_gamut.py",
              "tests/test_plan.py", "tests/test_smoothing.py", "tests/test_vivid.py", "tests/test_edge_cases.py", "tests/test_float32.py",
              "tests/test_properties.py", "tests/test_fixtures.py", "tests/test_reference.py", "tests/test_restarts_and_choose_k.py",
              "tests/test_spatial.py", "tests/test_wide.py", "tests/test_transport_variants.py", "tests/test_mask_plan.py",
              "tests/test_dither.py", "tests/test_temporal.py", "tests/test_mutation_gaps.py", "tests/test_bad_inputs.py"]
TESTS = {
    **{module: CORE_TESTS for module in TARGETS if module.startswith("core/")},
    "dither.py": ["tests/test_dither.py"],
    "temporal.py": ["tests/test_temporal.py", "tests/test_streaming.py"],
    "wide.py": ["tests/test_wide.py", "tests/test_wide_io.py", "tests/test_mutation_gaps.py"],
    "icc.py": ["tests/test_wide_io.py", "tests/test_icc.py", "tests/test_adaptation_tonemap.py", "tests/test_reference.py",
               "tests/test_io_hardening.py"],
    "rawio.py": ["tests/test_wide_io.py", "tests/test_adaptation_tonemap.py", "tests/test_io_hardening.py", "tests/test_security.py",
                 "tests/test_mutation_gaps.py"],
    "vision.py": ["tests/test_vision.py", "tests/test_reference.py"],
    "metrics.py": ["tests/test_metrics.py", "tests/test_reference.py", "tests/test_mutation_gaps.py"],
    "gamutplot.py": ["tests/test_gamutplot.py", "tests/test_reference.py"],
    "design.py": ["tests/test_design.py", "tests/test_fixtures.py"],
    "export.py": ["tests/test_export.py", "tests/test_fixtures.py", "tests/test_mutation_gaps.py", "tests/test_bad_inputs.py"],
}

SWAP_BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult, ast.Pow: ast.Mult, ast.FloorDiv: ast.Div,
            ast.MatMult: ast.Mult}
SWAP_CMP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
SWAP_NAME = {"min": "max", "max": "min", "argmin": "argmax", "argmax": "argmin", "minimum": "maximum", "maximum": "minimum",
             "any": "all", "all": "any"}


@dataclass
class Mutant:
    module: str
    function: str
    line: int
    what: str
    source: str


class _Finder(ast.NodeVisitor):
    """Every mutable spot inside the named functions, as (path to the node, description)."""

    def __init__(self, names):
        self.names, self.stack, self.spots = set(names), [], []

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def _inside(self):
        return any(n in self.names for n in self.stack)

    def generic_visit(self, node):
        if self._inside() and not isinstance(node, ast.FunctionDef):
            fn = next(n for n in reversed(self.stack) if n in self.names)
            if isinstance(node, ast.BinOp) and type(node.op) in SWAP_BIN:
                self.spots.append((node, fn, f"{type(node.op).__name__} -> {SWAP_BIN[type(node.op)].__name__}", "binop"))
            elif isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in SWAP_CMP:
                self.spots.append((node, fn, f"{type(node.ops[0]).__name__} -> {SWAP_CMP[type(node.ops[0])].__name__}", "cmp"))
            elif isinstance(node, ast.BoolOp):
                self.spots.append((node, fn, f"{type(node.op).__name__} -> {'Or' if isinstance(node.op, ast.And) else 'And'}", "bool"))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
                self.spots.append((node, fn, "drop unary minus", "neg"))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                self.spots.append((node, fn, "drop not", "not"))
            elif isinstance(node, ast.Attribute) and node.attr in SWAP_NAME:
                self.spots.append((node, fn, f".{node.attr} -> .{SWAP_NAME[node.attr]}", "attr"))
            elif isinstance(node, ast.Name) and node.id in ("min", "max"):
                self.spots.append((node, fn, f"{node.id} -> {SWAP_NAME[node.id]}", "name"))
            elif isinstance(node, ast.Constant) and type(node.value) in (int, float) and not isinstance(node.value, bool):
                self.spots.append((node, fn, f"{node.value!r} -> {_nudge(node.value)!r}", "const"))
        super().generic_visit(node)


def _nudge(v):
    if isinstance(v, int):
        return v + 1
    return 1.0 if v == 0 else v * 1.5


def _apply(node, kind):
    if kind == "binop":
        node.op = SWAP_BIN[type(node.op)]()
    elif kind == "cmp":
        node.ops = [SWAP_CMP[type(node.ops[0])]()]
    elif kind == "bool":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif kind == "attr":
        node.attr = SWAP_NAME[node.attr]
    elif kind == "name":
        node.id = SWAP_NAME[node.id]
    elif kind == "const":
        node.value = _nudge(node.value)


def _parents(tree):
    """Where each node sits: node -> (parent, field name, index in that field's list or None)."""
    out = {}
    for parent in ast.walk(tree):
        for field, value in ast.iter_fields(parent):
            if isinstance(value, list):
                for i, child in enumerate(value):
                    if isinstance(child, ast.AST):
                        out[child] = (parent, field, i)
            elif isinstance(value, ast.AST):
                out[value] = (parent, field, None)
    return out


def _put(parent, field, index, node):
    if index is None:
        setattr(parent, field, node)
    else:
        getattr(parent, field)[index] = node


def mutants(module: str, functions: list[str]) -> list[Mutant]:
    """One mutant per spot. Each change is made in the one parsed tree, unparsed, and undone again, which is
    much faster than copying the tree for every mutant (core/recolour.py has hundreds of spots)."""
    text = (PKG / module).read_text(encoding="utf-8")
    tree = ast.parse(text)
    finder = _Finder(functions)
    finder.visit(tree)
    parents = _parents(tree)
    out = []
    for node, fn, what, kind in finder.spots:
        if kind in ("neg", "not"):
            parent, field, index = parents[node]
            _put(parent, field, index, node.operand)
        else:
            saved = {k: getattr(node, k) for k in ("op", "ops", "attr", "id", "value") if hasattr(node, k)}
            _apply(node, kind)
        try:
            source = ast.unparse(ast.fix_missing_locations(tree))
        except Exception:   # an operator swap that makes no sense to unparse: skip it
            source = None
        finally:            # undo the change
            if kind in ("neg", "not"):
                _put(parent, field, index, node)
            else:
                for k, v in saved.items():
                    setattr(node, k, v)
        if source is not None:
            out.append(Mutant(module, fn, node.lineno, what, source))
    return out


def run_one(m: Mutant, timeout: float) -> tuple[Mutant, str, float]:
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "palette_thief"
        shutil.copytree(PKG, dest, ignore=shutil.ignore_patterns("__pycache__"))
        (dest / m.module).write_text(m.source, encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1", "HYPOTHESIS_PROFILE": "default"}
        tests = [t for t in TESTS[m.module] if (ROOT / t).exists()]
        t0 = time.perf_counter()
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", "-p", "no:randomly", *tests],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout)
            status = "survived" if r.returncode == 0 else "killed" if r.returncode == 1 else f"error {r.returncode}"
            if r.returncode not in (0, 1) and "error" in status:
                status = "killed"   # a mutant that breaks collection or import is caught too
        except subprocess.TimeoutExpired:
            status = "timeout"
        return m, status, time.perf_counter() - t0


def check_copy_is_used() -> None:
    """The tests must import the mutated copy, not the installed package; a deliberately broken copy proves it."""
    first = "core/colourspace.py"   # importing palette_thief at all imports it
    m = Mutant(first, "-", 0, "sanity", (PKG / first).read_text(encoding="utf-8") + "\nraise RuntimeError('mutated copy')\n")
    _, status, _ = run_one(m, 120)
    if status == "survived":
        raise SystemExit("the tests did not import the mutated copy (is palette_thief installed non-editable?)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sample", type=int, help="test a fixed random sample of this many mutants")
    ap.add_argument("--only", help="comma-separated function names or files (core/transport.py)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--timeout", type=float, default=240)
    ap.add_argument("--min-score", type=float, default=0)
    ap.add_argument("--report", type=Path, help="write the results as Markdown here")
    args = ap.parse_args()

    only = set(args.only.split(",")) if args.only else None
    pool = []
    for module, fns in TARGETS.items():
        fns = [f for f in fns if not only or f in only or module in only]
        if fns:
            pool += mutants(module, fns)
    if args.sample and args.sample < len(pool):
        pool = random.Random(0).sample(pool, args.sample)
    print(f"{len(pool)} mutants, {args.jobs} at a time", file=sys.stderr)
    check_copy_is_used()

    results = []
    t0 = time.perf_counter()
    with ThreadPoolExecutor(args.jobs) as ex:
        futures = [ex.submit(run_one, m, args.timeout) for m in pool]
        for i, f in enumerate(as_completed(futures), 1):
            m, status, dt = f.result()
            results.append((m, status))
            if status == "survived":
                print(f"  survived: {m.module}:{m.line} {m.function}: {m.what}", file=sys.stderr, flush=True)
            if i % 25 == 0:
                print(f"  {i}/{len(pool)} done, {time.perf_counter() - t0:.0f} s", file=sys.stderr, flush=True)

    caught = sum(s != "survived" for _, s in results)
    score = 100 * caught / max(1, len(results))
    by_fn: dict[str, list[int]] = {}
    for m, s in results:
        c = by_fn.setdefault(f"{m.module}:{m.function}", [0, 0])
        c[0] += s != "survived"
        c[1] += 1
    survivors = sorted((m.module, m.line, m.function, m.what) for m, s in results if s == "survived")
    print(f"\nmutation score: {score:.1f}% ({caught} of {len(results)} caught) in {time.perf_counter() - t0:.0f} s")
    if args.report:
        lines = ["# Mutation testing", "", f"Made by `python tools/mutate.py{' --sample ' + str(args.sample) if args.sample else ''}`: "
                 f"**{score:.1f}%** of {len(results)} mutants caught.", "",
                 "| Function | Caught | Mutants |", "| --- | --- | --- |"]
        lines += [f"| `{k}` | {c} | {n} |" for k, (c, n) in sorted(by_fn.items())]
        lines += ["", "## Survivors", "", "Each was read: equivalent mutants are marked as such; the rest are gaps in the tests.", ""]
        lines += [f"- `{mod}:{line}` in `{fn}`: {what}" for mod, line, fn, what in survivors]
        args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path(ROOT / ".mutation.json").write_text(json.dumps({"score": score, "survivors": survivors}, indent=1), encoding="utf-8")
    return 1 if score < args.min_score else 0


if __name__ == "__main__":
    sys.exit(main())
