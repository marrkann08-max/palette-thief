# Palette Thief: technical report

This report describes the algorithms in Palette Thief, their cost, how they are checked, and how well
they work. Every number in it is produced by a script in this repository, named next to the number,
so anyone can run the experiment again. The library version this describes is 0.2.0 (unreleased).

Contents: 1 Problem · 2 Colour spaces · 3 Palettes · 4 Matching · 5 Repainting · 6 Animation ·
7 Wide gamut and high precision · 8 Complexity · 9 Verification · 10 Experiments · 11 Limitations.

## 1. Problem

Given a *source* picture S and a *target* picture T, find

1. a palette of S: k colours c₁…c_k with shares w₁…w_k (the fraction of S each covers), and
2. a repainting of T in those colours that keeps T's shading, texture and edges.

The palette alone is useful for design work (exports to CSS, design tokens, Adobe ASE and others); the
repainting is "colour transfer". The library does both in a perceptual colour space, matches colours by
optimal transport, and smooths the result with an edge-aware filter.

## 2. Colour spaces

All colour arithmetic happens in CIELAB (D65) or OKLab, where Euclidean distance roughly follows
perceived difference.

**sRGB to linear light** (IEC 61966-2-1), per channel, extended to values outside [0, 1] by mirroring
about 0 (as CSS Color 4 does):

  lin(v) = sign(v) · { |v| / 12.92 if |v| ≤ 0.04045, else ((|v| + 0.055) / 1.055)^2.4 }

**Linear sRGB to XYZ** with the standard matrix M (`core._M`); the white point is M's own image of
RGB white, so white maps to exactly L* = 100, a* = b* = 0.

**XYZ to CIELAB** (CIE 15:2004): with t = X/Xₙ etc. and f(t) = t^(1/3) if t > (6/29)³ else
t/(3·(6/29)²) + 4/29:

  L* = 116 f(Y/Yₙ) − 16,  a* = 500 (f(X/Xₙ) − f(Y/Yₙ)),  b* = 200 (f(Y/Yₙ) − f(Z/Zₙ)).

**OKLab** (Ottosson 2020): lms = M₁·lin, OKLab = M₂·∛lms.

**Colour difference.** ΔE*ab (Euclidean in CIELAB) for clustering and matching, CIEDE2000
(Sharma, Wu & Dalal 2005) for evaluation.

**Gamut mapping** (CSS Color 4, §13.2): a colour outside the screen's gamut keeps its OKLab lightness
and hue; its chroma is binary-searched (14 steps) towards the gamut boundary, stopping as soon as the
clipped candidate is within ΔE_OK = 0.02 of the unclipped one. The same procedure maps into Display P3
by testing the candidate in P3's linear RGB (`wide._map_into`).

## 3. Palettes

**Sampling.** Up to 6,000 pixels are drawn uniformly without replacement (pixels with alpha < 0.5 are
skipped). Several pictures are pooled with an equal number of pixels each.

**k-means in CIELAB.** Lloyd's algorithm, minimising the inertia

  J = Σᵢ minⱼ ‖xᵢ − cⱼ‖²,

with the assignment step computed as one matrix product, ‖x‖² − 2x·c + ‖c‖² (`core._lloyd`).

**Seeding: greedy k-means++** (Arthur & Vassilvitskii 2007; the greedy variant as in scikit-learn):
each new centre is the best of 2 + ⌊ln k⌋ candidates drawn with probability ∝ D(x)², the one that
lowers J most.

**Adaptive restarts.** One Lloyd run can stop in a poor local optimum. With `restarts="auto"` the
algorithm restarts from new seeds until two restarts in a row improve the best J by less than 0.5 %, at
most 8 runs. On clear pictures this costs two extra runs; ambiguous ones get more. Against
scikit-learn's best of 10 runs, the median gap in J is below 0.5 % and the worst below 5 %
(`tests/test_reference.py::test_kmeans_matches_sklearn_quality`).

**Shares** wⱼ are the fraction of sampled pixels nearest cⱼ.

**Choosing k** (`choose_k`): cluster into 12, then repeatedly merge the two closest colours
(share-weighted mean) while they are closer than 0.06 in OKLab (about three just-noticeable
differences), and drop colours covering less than 1 %. OKLab rather than CIELAB, because CIELAB
exaggerates differences between very dark colours (`benchmarks/auto_k.py`).

**Vivid colours.** With `vivid` > 0 the clustering sample is drawn with weights
(1 + C*/30)^(4·vivid), so small saturated areas win slots; shares are still counted unweighted.

## 4. Matching target colours to the palette

T is clustered into k colours t₁…t_k with masses aᵢ (their shares of T); the palette gives masses
b = w. The cost of moving tᵢ to cⱼ is a lightness-weighted squared distance,

  Cᵢⱼ = 3 (L_tᵢ − L_cⱼ)² + (a_tᵢ − a_cⱼ)² + (b_tᵢ − b_cⱼ)²,

which discourages turning a dark area light more than changing its hue.

**Exact optimal transport** (`match="transport"`, the default) solves

  min_P ⟨C, P⟩  subject to  P·1 = a,  Pᵀ·1 = b,  P ≥ 0,

by successive shortest paths on the bipartite graph (an exact, small problem: k ≤ 48). A target cluster
moves to the mass-weighted mean of the palette colours it receives, Σⱼ Pᵢⱼ cⱼ / aᵢ. Consequence: a sky
that fills half of T cannot all become a colour that fills 5 % of S.

**Entropic OT, Sinkhorn** (`match="sinkhorn"`, Cuturi 2013) adds an entropy term,

  min_P ⟨C, P⟩ − ε H(P),  ε = 0.05 · mean(C),

solved in the log domain (dual potentials f, g updated with log-sum-exp) with ε-scaling (ε halved from
the mean cost down to the target, coarse tolerance until the last stage), and the result rounded onto
the exact marginals (Altschuler, Weed & Rigollet 2017). The plan is dense: each target colour takes a
blend of nearby palette colours, which is softer than the exact plan.

**Rank matching** (`match="rank"`, as in 0.1): darkest with darkest.

## 5. Repainting

Each pixel x moves by an offset in CIELAB. The offset of a pixel is a soft blend of its nearby
clusters' offsets,

  δ(x) = Σⱼ ωⱼ(x) Δⱼ,  ωⱼ ∝ exp(−(‖x − tⱼ‖² − minₗ ‖x − tₗ‖²) / 60),

scaled by `strength` and, for L*, by `lightness` (0.5 by default: shading follows the palette halfway).

**Edge-aware smoothing.** Per-pixel offsets can be grainy where clusters meet. The offset field is
computed on a copy shrunk to at most 512 px a side, then smoothed with a guided filter (He, Sun & Tang
2013) guided by lightness: in each window, δ ≈ A·L + B by least squares with regularisation
ε = 3·10⁻³, so the offsets follow the picture's edges instead of blurring across them. A and B are
stretched to full size bilinearly and applied in bands, in float32.

**Spatially aware transfer** (`spatial` > 0). Without it, one colour gets one offset wherever it is. With
it, each 4-connected area of a colour (on a 64-px copy, colours within ΔE 10 counting as one) is a
*region* with its own mass, mean colour and mean place; regions are matched to the palette by the same
exact transport. Because an exact plan is sparse (at most n + m − 1 non-zero entries), most regions take
a single palette colour, so a sky and its reflection can become different colours without either
becoming a patchwork. Pixels then blend the regions nearest them in (L*, a*, b*, spatial·x, spatial·y),
place measured with the longest side spanning 0–100.

**Masks** limit where the offset is applied (offset × mask), for repainting one part of a picture.

## 6. Animation

A whole clip uses one plan, made from pixels pooled equally from every frame, so a colour is repainted
the same way in every frame and nothing flickers. `transfer_animation` streams: one pass over the
frames to sample, a second to repaint and write, so memory is about one frame whatever the length
(40 frames at 320×240: 161 MiB in memory, 25 MiB streamed; `tests/test_streaming.py`).

## 7. Wide gamut and high precision

Pictures in Display P3, Adobe RGB, ProPhoto or Rec. 2020 carry matrix/TRC ICC profiles. These are read
in floating point (`icc.MatrixProfile`): per-channel tone curves (`curv` tables or `para` functions,
ICC.1:2022 §10.18), the colorant matrix to the D50 connection space, Bradford adaptation to D65, then
the sRGB matrix, without clipping, giving *extended sRGB*. `palette(gamut="p3")` and
`transfer(gamut="p3")` gamut-map into Display P3 rather than sRGB; exports add CSS
`color(display-p3 …)` under `@media (color-gamut: p3)`. Saved wide pictures carry a generated ICC v4
Display P3 profile. Where colours fit sRGB, the float conversion agrees with LittleCMS to under one
8-bit step (`tests/test_wide_io.py`).

16-bit PNGs are decoded with zlib and numpy: the Paeth, Average and Sub filters depend on the left,
upper and upper-left bytes, so pixels are decoded one anti-diagonal at a time (every pixel on a
diagonal depends only on the two diagonals before it), h + w − 1 vectorised steps instead of h·w scalar
ones. Radiance RGBE pictures are decoded and tone-mapped with Reinhard's extended operator
(Reinhard et al. 2002, eq. 4) after setting exposure so the 99th percentile of luminance is 1.

## 8. Complexity

With N pixels, n ≤ 6,000 samples, k colours, I ≤ 30 Lloyd iterations and R ≤ 8 restarts:

| Step | Time | Memory |
| --- | --- | --- |
| Sampling | O(N) to read, O(n) to keep | O(n) |
| k-means | O(R · I · n · k) | O(n · k) |
| Exact OT (successive shortest paths) | O(k² · k log k) for k × k | O(k²) |
| Sinkhorn, ε-scaling with s stages | O(s · iterations · k²) | O(k²) |
| Spatial regions | O(G² · α(G²)) on a G = 64 grid, plus OT on ≤ 48 regions | O(G²) |
| Guided filter on the 512-px copy | O(512²) (box sums by summed-area tables) | O(512²) |
| Applying offsets | O(N · k) | O(band) (bands of 2¹⁸ pixels) |
| Streaming animation, F frames | O(F · N · k) | O(N) |
| 16-bit PNG decoding | O(N) work in h + w steps | O(N) |

Palette extraction is therefore independent of picture size after sampling; repainting is linear in N.

## 9. Verification

Each algorithm is checked against an established implementation (`tests/test_reference.py`, run in CI
with no skips allowed):

| Ours | Reference | Agreement |
| --- | --- | --- |
| sRGB → CIELAB | colour-science 0.4.7, scikit-image 0.26 | formula exact to 1e-9; matrix within 2.5e-4 (rounded D65 in Lindbloom's matrix) |
| CIEDE2000 | colour-science, scikit-image | 1e-9 / 1e-6, on pairs including hue wrap-around |
| OKLab | colour-science | 2e-4 |
| Exact OT | POT `ot.emd`, SciPy HiGHS linear program | same optimal cost |
| Sinkhorn | POT `ot.sinkhorn` (log) | 1e-6 |
| k-means | scikit-learn, best of 10 | median gap < 0.5 % |
| Box filter | SciPy `uniform_filter` | 1e-12 |
| Display P3 | CSS Color 4 matrices; colour-science | 1e-6; 2e-4 |
| ICC float path | LittleCMS (Pillow) | < 1 / 255 |

Beyond that: Python and JavaScript compute the same 184 cases from one fixture file
(`tests/fixtures/parity.json`); property-based and fuzz tests (Hypothesis) check contracts on random
and hostile input; mutation testing (`tools/mutate.py`) breaks the code one change at a time and
checks the tests notice (90.7 % of 821 mutants caught overall; 97.1 % in k-means and `choose_k` after
the tests it prompted).

## 10. Experiments

<!-- report:results:start -->
The full results on the 1,000-photo benchmark are being produced by `benchmarks/photos.py` and will be
filled in here, with the held-out test split as the headline, paired statistical tests, effect sizes
and the cases where other methods do better.
<!-- report:results:end -->

## 11. Limitations

- The palette is a sample statistic: on a picture with many small, equally important colours, a fixed k
  must leave some out; `choose_k` and `vivid` help but don't remove the trade-off.
- Balanced optimal transport makes the target's colour proportions follow the palette's. When the two
  pictures differ in composition, that can be a poor goal; unbalanced and partial transport relax it.
- Offsets are global per cluster (or per region): the method does not understand objects, so a face
  and a wall of the same colour are repainted alike unless a mask or `spatial` separates them.
- Repainting changes colour, not texture or lighting; it cannot make a noon photo look like dusk.
- The preference study's tooling is ready but no participants have taken part yet; no claim here rests
  on human judgement.

## References

Altschuler, Weed & Rigollet (2017), Near-linear time approximation algorithms for optimal transport via
Sinkhorn iteration. · Arthur & Vassilvitskii (2007), k-means++. · CIE 15:2004, Colorimetry. ·
Cuturi (2013), Sinkhorn distances. · He, Sun & Tang (2013), Guided image filtering. · ICC.1:2022.
· Ottosson (2020), A perceptual color space for image processing. · Reinhard, Stark, Shirley &
Ferwerda (2002), Photographic tone reproduction for digital images. · Sharma, Wu & Dalal (2005), The
CIEDE2000 color-difference formula. · W3C (2024), CSS Color Module Level 4.
