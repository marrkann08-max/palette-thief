# Mutation testing

Line coverage shows that a test *runs* a line, not that it *checks* what the line computes. Mutation testing checks
that: `tools/mutate.py` breaks the algorithms one small change at a time and runs the tests against each broken
copy. A mutant the tests notice is "caught"; one they don't notice "survived".

## How to run it

```sh
python tools/mutate.py                          # every mutant (about 2 hours on 16 cores, see below)
python tools/mutate.py --sample 250             # a fixed random 250 of them (what the nightly job runs)
python tools/mutate.py --only transport_plan,ciede2000
python tools/mutate.py --jobs 8 --report mutation.md --min-score 72
```

`--jobs` runs that many mutants at once. Each one gets its own temporary copy of the package, put first on
`PYTHONPATH`, so they can't interfere with each other or with the source tree. Before it starts, the tool checks
that the tests really import the copy. `--timeout` (default 240 s) is per mutant, and a mutant that hangs counts as
caught. So does one that crashes or fails to import. `--report` writes the per-function table and the list of
survivors as Markdown, and `.mutation.json` (git-ignored) keeps the score and survivors for scripts.

The nightly "Deep checks" workflow (`.github/workflows/deep.yml`) runs a 250-mutant sample with
`--min-score 72`. It can also be started by hand with any sample size, where 0 means all of them.

## What is mutated

`TARGETS` in `tools/mutate.py` lists the algorithms: colour conversion, gamut mapping, k-means and `choose_k`,
posterise, the guided filter, every transport solver (exact, Sinkhorn, unbalanced, partial) and the transfer built
on them, region and mask plans, CIEDE2000, dithering, video (scene cuts and flicker), wide gamut, ICC curves, 16-bit
PNG and Radiance HDR I/O, and the design and export helpers. Inside those functions, each of these is one mutant:

| Mutation | Example |
| --- | --- |
| swap an arithmetic operator | `+` and `-`, `*` and `/`, `**` to `*`, `//` to `/`, `@` to `*` |
| move a comparison boundary or negate it | `<` and `<=`, `>` and `>=`, `==` and `!=` |
| swap `and` and `or` | |
| drop a unary minus or a `not` | |
| swap min and max | `min`/`max`, `argmin`/`argmax`, `minimum`/`maximum`, `any`/`all` |
| nudge a number | an integer + 1; a float x 1.5 (0 becomes 1) |

`TESTS` gives the fast tests run against each module's mutants. Browser, timing and fuzz tests are left out.

## Results

Full run on 2026-12-29, at commit `b252428` (the `main` this branch starts from), on Windows with Python 3.14
and NumPy 2: 1970 mutants, 14 at a time, in 2 h 2 min on a 16-core machine that was busy with other work.

**Overall: 76.6% (1510 of 1970 caught).**

| Module | Caught | Mutants | Score |
| --- | ---: | ---: | ---: |
| `core.py` | 857 | 1090 | 78.6% |
| `dither.py` | 139 | 171 | 81.3% |
| `temporal.py` | 87 | 105 | 82.9% |
| `wide.py` | 60 | 94 | 63.8% |
| `icc.py` | 81 | 110 | 73.6% |
| `rawio.py` | 204 | 302 | 67.5% |
| `design.py` | 42 | 52 | 80.8% |
| `export.py` | 40 | 46 | 87.0% |
| **all** | **1510** | **1970** | **76.6%** |

The earlier baseline of 90.7% (745 of 821) covered only the older modules and functions. The functions added since
then (the Sinkhorn, unbalanced and partial solvers, regions, wide gamut, ICC, 16-bit PNG and HDR I/O, dithering and
video) more than doubled the mutant count. Their mutants survive more often, for the reasons below. k-means and
`choose_k` alone score 97.1% (67 of 69) in a `--only` run.

Functions under 75%, with at least 8 mutants: `lab_to_rgb` 46%, `lab_to_wide` 43%, `rawio.tone_map` 50%,
`icc.is_srgb` 50%, `in_display_p3` 50%, `_exact` 54%, `wide._map_into` 54%, `icc.__call__` 57%,
`temporal.pixels` 56%, `temporal.push` 58%, `write_hdr` 59%, `_regions` 61%, `apply` 62%, `read_hdr` 62%,
`read_png` 62%, `_plan_from_sample` 64%, `blue_noise` 64%, `palette` 65%, `_sinkhorn` 65%, `in_srgb` 67%,
`readable` 69%, `_masked` 69%, `transport_plan` 71%, `ordered` 72%, `write_png16` 73%, `posterise` 74%.

These figures were measured before `tests/test_mutation_gaps.py` was added (see below). That file catches 13 more
of the survivors, which would make the score about 77.3% if the run were repeated.

## The 460 survivors

By kind: 228 nudged numbers, 80 moved comparison boundaries, and 152 swapped operators, dropped signs or `not`s,
and swapped min/max or any/all. Every survivor in `core.py` and `export.py` was read, and the other modules were
read by function. Most of them fall into these groups:

**Equivalent: the change can't alter a result.**
- *Boundaries on continuous values.* Examples: `x > 0.04045` against `>=` in the sRGB curve, `216/24389` in
  CIELAB, the just-noticeable-difference tests in gamut mapping, and `gain < 0.005` in k-means restarts. Equality
  needs an exact float tie, and the function is continuous across the boundary anyway.
- *Nudged thresholds on continuous piecewise functions.* For example, `0.04045` becomes `0.0607` in the
  extended-sRGB mirror branch. Both pieces agree to about 6e-5 there, below every test tolerance.
- *Solver tolerances, iteration caps and schedules.* Examples: Sinkhorn's `tol`, `max_iter` and starting epsilon,
  the halving rate and the warm-start rescaling of the potentials; the unbalanced solver's translation step
  (`rho / 2` to `rho / 3`, `f + lam` to `f - lam`), which is zero at the fixed point; and the exact solver's
  `1e-12` tolerances, its iteration cap and its Bellman-Ford early exit. These change how fast a solver gets
  there, not where it ends up. The exact solver's survivors were checked separately against a linear-programming
  solver on 60 random problems, with ties and zero masses. Every surviving `_exact` mutant still gave the optimal
  cost, so they are equivalent.
- *Chunk and band sizes.* Examples: `max(1, _CHUNK // (4 * w))` in posterise and the full-size passes. Only the
  memory use changes.
- *Defaults.* For example, `seed=0` becomes `1` and `sample=6000` becomes `6001`. Any default is as valid as the
  next one, and the tests pass their options explicitly.
- *Shift-invariant forms.* For example, `exp(-(d - d.min) / 60)` becomes `exp(-(d + d.min) / 60)` in
  `_blended_shift`. The row normalisation cancels any per-row constant.
- *Clipping that happens again later.* For example, `out[done] = 1` becomes `2` for colours lighter than white,
  but `_encode` clips to [0, 1] anyway. The same goes for `np.clip(v, 0, 1)` becoming `(v, 0, 2)` on colours that
  are already fitted into sRGB in `export`.
- *Sentinels and `reshape(-1)` becoming `reshape(-2)`.* NumPy reads any negative size as "the rest", and the `-1`
  sentinels for "no predecessor" are never read.
- *Equivalent branches.* For example, `len(counts) <= k` against `<` in `palette` and `choose_k`: at equality,
  clustering returns the same distinct colours. Also `_partial`'s dummy cost `|C|.max() + 1` against
  `|C|.min() + 1`, which only has to exceed `max(0, -min C)` and costs are non-negative here.

**Guards with a second line of defence.** About 60 of `rawio.py`'s survivors are mutants of the checks that reject
damaged PNG and HDR files. One example is the "file too short for its size" pre-check, which refuses a huge
claimed size before allocating memory. Another is the run-length bounds. When one guard is broken, a damaged file is
still refused by a later check or by NumPy, so the damaged-file tests still pass. The loss is real (an early,
cheap refusal), but these tests can't see it, because they only check that damage is refused.

**Test gaps, closed.** Each test in `tests/test_mutation_gaps.py` was checked against the mutants it targets.

| Survivor | What was missing | New test |
| --- | --- | --- |
| `kmeans_pp_init`: `total <= 0` to `<= 1` | points whose squared distances sum to less than 1 | every distinct close point becomes a centre |
| `choose_k`: `share = counts / n` to `* n`, and `k_max < 1`, `min_share < 1` boundaries | `min_share` after clustering, and the edge values of the options | a 0.5% speck is dropped at 1% and kept at 0.2%; `k_max=1`, `distinct=0` and `min_share=0` work |
| `_box`: clip at 0 to clip at 1 | the border windows | `_box` against a direct windowed mean |
| `posterise`: `dither == "floyd-steinberg"` to `!=` | which dithering method is used | each method gives exactly its own dither's output |
| `_round_to_marginals`: `cols > 0` to `> 1`, and `*` to `/` | rounding a plan that is far off | exact row and column sums from plans 100x too small or 3x too large |
| `_partial`: `abs(C).max() + 1` to `- 1` | costs under 1 | exactly `mass` moved when every cost is under 0.01 |
| `export._css`: `enumerate(colours, 1)` to `2`, and `+` to `-` | the Display P3 block of a wide palette's CSS | P3 overrides have the same names as the hex fallbacks |
| `in_display_p3`: `.all` to `.any` | a colour with only one channel outside P3 | `False` unless every channel is inside |

**Test gaps, still open.** These are worth a test, in rough order of value:
- `apply`, `_regions`, `_masked` and `_plan_from_sample`: the strength and lightness scaling and the region
  weighting have exact forms that the tests check only for direction ("more strength moves colours further").
  The same goes for `palette`'s `vivid` weight `(1 + chroma / 30) ** (4 * vivid)`.
- `icc.__call__` and `is_srgb`: the parametric-curve branch (ICC types 1 to 4) seems to be exercised only with the
  sRGB-shaped curves of the test profiles, so the swapped `a * x + b` and the `x >= d` split go unnoticed. A table of curves with
  known values would close this.
- `rawio.tone_map`: the tests check ordering and hue, not the curve itself. (`write_hdr`'s `exp + 128` becoming
  `exp - 128` is equivalent, because the byte wraps modulo 256.)
- `wide.lab_to_wide` and `wide._map_into`: these are the same code paths as `lab_to_rgb(gamut="map")` and the
  gamut-mapping tolerances above. Some of the survivors are equivalent, but `lab_to_wide`'s `±1e-7` "already
  inside" test has no direct test with a colour just outside.
- `temporal.push` and `pixels`: the scene-cut threshold comparisons and the frame-sampling stride.
- `dither.blue_noise`: the void-and-cluster construction is checked through its spectrum and determinism, not
  rank by rank. `argmax` to `argmin` still gives a valid threshold map, but not a blue-noise one.
- `design.readable`: the step size of the lightness search.

## Setting the bar

The nightly job's `--min-score` is 72, about 4.5 points below the measured 76.6%. A random sample of 250 has a
standard error of about 2.7 points, so this bar flags a real drop and rarely fails by chance. Raise it as the open
gaps above are closed.
