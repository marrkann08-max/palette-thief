# Palette Thief: technical report

This report describes the algorithms in Palette Thief, their cost, how they are checked, and how well
they work. Every number in it is produced by a script in this repository, named next to the number,
so anyone can run the experiment again. The library version this describes is 0.2.0 (unreleased).

Contents: 1 Problem · 2 Colour spaces · 3 Palettes · 4 Matching · 5 Repainting · 6 Animation and video ·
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
(Sharma, Wu & Dalal 2005) for evaluation. `metrics.colour_difference` also gives, for users and
benchmarks:

- CIE94 (CIE 116-1995), with the first colour as reference: ΔE*94 = √((ΔL*/(k_L S_L))² + (ΔC*/(S_C))² +
  (ΔH*/(S_H))²), S_L = 1, S_C = 1 + K₁C*₁, S_H = 1 + K₂C*₁; graphic arts k_L = 1, K₁ = 0.045,
  K₂ = 0.015; textiles k_L = 2, K₁ = 0.048, K₂ = 0.014.
- CMC l:c (Clarke, McDonald & Rigg 1984), 2:1 for acceptability and 1:1 for perceptibility, also with the
  first colour as reference: ΔE = √((ΔL*/(l S_L))² + (ΔC*/(c S_C))² + (ΔH*/S_H)²), with S_L, S_C and
  S_H = S_C (F T + 1 − F) depending on the reference's lightness, chroma and hue.
- CAM16-UCS (Li et al. 2017): Euclidean distance in J′a′b′, J′ = 1.7 J / (1 + 0.007 J),
  M′ = ln(1 + 0.0228 M) / 0.0228, a′ = M′ cos h, b′ = M′ sin h, where J, M and h come from CAM16 under
  colour-science's default sRGB viewing conditions (L_A = 64/π · 0.2 cd/m², Y_b = 20, average surround) and
  sRGB's own D65 white. Adaptation is incomplete there (D = 0.83), so white itself is very slightly
  coloured in this space (a′ = −1.9, b′ = −1.1).

CIE94 and CMC are not symmetric. Four measures compare whole pictures: `sliced_wasserstein` (below),
`picture_difference` (pixel by pixel: mean, 95th percentile and maximum of any formula above),
`gamut_clipping` (the percentage of CIELAB colours whose linear sRGB or Display P3 falls outside [0, 1] by
more than 1e-6) and `quantisation_error` (the mean difference between a picture and its `posterise`).

**Sliced Wasserstein distance** (Rabin et al. 2011; Bonneel et al. 2015) between two pictures' colour
distributions in CIELAB: project up to 20,000 sampled colours of each onto P directions θ on the unit
sphere (64 random ones by default, seeded), compute each one-dimensional 2-Wasserstein distance exactly by
pairing quantiles (with n and m equal-weight points both quantile functions are steps, so the integral
∫₀¹ (F_a⁻¹(t) − F_b⁻¹(t))² dt is a finite sum over the merged breakpoints i/n and j/m), and report
SW₂ = √(mean_θ W₂²). It is 0 for pictures with the same colours in the same proportions, wherever they are.

**Colour-vision deficiency** (`vision`). Machado, Oliveira & Fernandes (2009) model protan, deutan and
tritan vision by shifting the affected cone's spectral sensitivity and projecting back into an
opponent-colour space fitted to normal vision; for a display this becomes one 3 × 3 matrix in linear RGB
per severity. The published matrices for severities s = 0, 0.1, …, 1 are tabulated and interpolated
linearly, M(s) = M(s₀) + (s − s₀)/0.1 · (M(s₀ + 0.1) − M(s₀)), and a colour is simulated as
encode(clip(M(s) · decode(rgb))). Each matrix's rows sum to 1, so greys are unchanged. `cvd_confusions`
lists palette pairs with CIEDE2000 ≥ τ for normal vision and < τ simulated (τ = 10 by default, about five
times a just-noticeable difference, for colours that must be told apart at a glance).

**Chromaticity** (`gamutplot`). x = X/(X + Y + Z), y = Y/(X + Y + Z), drawn inside the spectral locus of
the CIE 1931 2° observer (CIE 015:2018, every 5 nm from 380 to 780 nm) with the sRGB and Display P3
triangles; the hue wheel plots OKLCh hue as angle and chroma as radius. Lightness is not shown in either.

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

**Unbalanced OT** (`match="unbalanced"`; Chizat, Peyré, Schmitzer & Vialard 2018). Balanced transport
makes T's colour proportions follow the palette's exactly. When the two pictures differ in composition
that is a poor goal: a picture that is mostly blue is forced to become mostly orange. Unbalanced
transport replaces the marginal constraints with penalties,

  min_{P ≥ 0} ⟨C, P⟩ + ε KL(P | a bᵀ) + ρ KL(P1 | a) + ρ KL(Pᵀ1 | b),

with KL(x | y) = Σ x log(x/y) − x + y, ε = 0.05 · mean(C) and ρ = `strictness` · mean(C) (default 1).
Missing or extra mass costs ρ per unit of KL divergence, so a colour that is expensive to reach is left
out rather than forced. The optimum has the form Pᵢⱼ = aᵢ bⱼ exp((fᵢ + gⱼ − Cᵢⱼ)/ε), and the scaling
algorithm alternates the damped Sinkhorn updates

  fᵢ ← −(ρ/(ρ+ε)) · ε log Σⱼ bⱼ exp((gⱼ − Cᵢⱼ)/ε),  gⱼ ← −(ρ/(ρ+ε)) · ε log Σᵢ aᵢ exp((fᵢ − Cᵢⱼ)/ε).

ρ → ∞ gives balanced Sinkhorn. The damping factor ρ/(ρ+ε) is also the algorithm's weakness: as ρ grows,
convergence slows along the direction (f + λ, g − λ), to which the entropic term is blind. After each
sweep the potentials are therefore moved along that direction to its exact optimum,

  λ = (ρ/2) · log(⟨a, e^(−f/ρ)⟩ / ⟨b, e^(−g/ρ)⟩),  f ← f + λ,  g ← g − λ

(the translation-invariant Sinkhorn of Séjourné, Vialard & Peyré 2022). The dual is concave, so this is
one more block of coordinate ascent and keeps convergence. As with Sinkhorn, everything is in log-sum-exp
form, ε is halved from the mean cost down to its target with warm starts, and iteration stops once no
potential moves by more than 10⁻⁹ ε. A cluster moves to the mean of what it receives, Σⱼ Pᵢⱼ cⱼ / Σⱼ Pᵢⱼ,
so a row that receives little mass still moves to a sensible colour. Low `strictness` lets each cluster
go to the palette colours nearest it whatever their shares (each row approaches a softmin over the
columns, weighted by b); high values approach `match="sinkhorn"`.

**Partial OT** (`match="partial"`; Caffarelli & McCann 2010, Figalli 2010). Only a fraction m of the
mass moves, the cheapest part:

  min_{P ≥ 0} ⟨C, P⟩  subject to  P1 ≤ a,  Pᵀ1 ≤ b,  1ᵀP1 = m.

It is solved exactly by reduction to a balanced problem (Chapel, Alaya & Gasso 2020, Prop. 1): add a
dummy target of mass |a| − m, which takes for free the source mass that stays behind, and a dummy source
of mass |b| − m, which fills for free the room that stays empty. Moving dummy to dummy costs
A = max|C| + 1, so any plan that uses that edge is beaten by one that moves more real mass instead, and
exactly m moves between real points. The (n+1) × (m+1) problem goes to the same successive-shortest-path
solver, and its real block is the optimal partial plan. In `transfer`, `fraction` (default 0.8) is m, and
cluster i moves by

  Δᵢ = (Σⱼ Pᵢⱼ cⱼ − (Σⱼ Pᵢⱼ) tᵢ) / aᵢ,

so the share of the cluster that stays behind keeps its colour: a colour far from every palette colour is
left nearly as it is.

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
Pixels where the mask is 0 are copied from the input unchanged, bit for bit, rather than going through a
CIELAB round trip. By default the plan is still made from the whole picture; with `plan_on="mask"` (or
`plan_transfer(mask=...)`) only pixels where the mask is at least 0.5 are sampled, so repainting just the
sky matches the sky's colours with the whole palette.

**Posterising and dithering.** `posterise` sends each pixel to its nearest palette colour in CIELAB. A
smooth area between two palette colours then becomes a flat band and loses its average colour.
`dither=` spreads the quantisation error instead, measured and spread in CIELAB, so the error spread is
the error a person sees.

- *Floyd-Steinberg* (1976): the error e = (x + carried) − q of each pixel goes to its unvisited
  neighbours with weights 7/16 (right), 3/16 (below left), 5/16 (below) and 1/16 (below right). Error
  diffusion is sequential, but pixel (y, x) needs nothing from pixels with x + 2y at least its own, so
  every pixel on a line x + 2y = t is done at once: w + 2(h − 1) vectorised steps instead of w·h scalar
  ones (a wavefront). Rows run left to right (serpentine order would make each row wait for the whole
  row above). The carried value is clipped to the palette's range in each Lab channel, so a colour the
  palette can't reach doesn't pile up error. About 1 s per megapixel (commit fa42814).
- *Ordered: Bayer and blue noise*, using pattern dithering for arbitrary palettes (Knoll's algorithm,
  as described by Yliluoma 2011). For each pixel, N = 32 candidates are chosen greedily,
  cᵢ = nearest(x + Σ_{j<i} (x − cⱼ)), so their mean approximates x; they are sorted by lightness, and
  the threshold map's value t ∈ [0, 1) at that pixel picks candidate ⌊tN⌋. Over any tile of the map
  each candidate is picked about equally often, so the tile's mean is the candidates' mean. The Bayer
  map is the classic recursive 8 × 8 matrix, M₂ₙ = [[4Mₙ, 4Mₙ + 2], [4Mₙ + 3, 4Mₙ + 1]]. The blue-noise
  map is 64 × 64, made by Ulichney's void-and-cluster method (1993; Gaussian σ = 1.5 px, wrapped so the
  map tiles, fixed seed): its pattern has little low-frequency energy, so it reads as fine grain rather
  than a cross-hatch. It is made once, on first use, in about 0.2 s.

Every method returns only palette colours and the same result on every run; `dither=None` (the default)
is plain nearest-colour posterising.

## 6. Animation and video

A whole clip uses one plan, made from pixels pooled equally from every frame, so a colour is repainted
the same way in every frame and nothing flickers. `transfer_animation` streams: one pass over the
frames to sample, a second to repaint and write, so memory is about one frame whatever the length.
`tests/test_streaming.py` checks this on 60 frames of 240 × 180: the streamed peak (tracemalloc) must be
under a quarter of the in-memory path's and under 25 frames' worth, and the result equal to the
in-memory one.

**Scene cuts** (`scene_cuts`). One plan for a video that cuts from a beach to a forest is a compromise
between the two. Each frame is shrunk to at most 64 px a side and described by a soft CIELAB histogram
h: 8 × 8 × 8 bins over L* ∈ [0, 100] and a*, b* ∈ [−80, 80], each pixel's weight shared between the 8
bins around it by trilinear interpolation, so a colour drifting across a bin edge changes h smoothly.
Consecutive frames are compared with the chi-square distance

  d(h, h′) = ½ Σᵢ (hᵢ − h′ᵢ)² / (hᵢ + h′ᵢ) ∈ [0, 1].

Within a shot d stays near 0; at a cut it jumps towards 1. The threshold adapts to the clip: frame t
starts a new scene when

  dₜ > 0.3  and  dₜ > 3 · median(the last 10 distances in the current scene).

A fade or a slow camera move gives a run of similar, moderate distances, so it raises its own bar and
is not cut into pieces, while a hard cut in a calm scene stands out. (Histogram differences for shot
boundaries go back to Zhang, Kankanhalli & Smoliar 1993; the adaptive rule follows common practice in
content-aware detectors such as PySceneDetect.) `min_length` ignores a cut that comes too soon after the
last one, so a flash doesn't make a one-frame scene, and a fixed `threshold` can be given instead.

**One plan per scene** (`plan_scenes`, `transfer_frames(scenes=True)`, `video --scenes`). The frames are
read once: cuts are detected as frames arrive, a pixel sample of the current scene only is kept (each
frame counting equally; when the sample passes twice the 6,000-pixel target, every frame's part is cut
to its share, which stays a random sample because a prefix of a random sample is one), and the scene's
plan is made as soon as the next cut shows the scene has ended. Memory is bounded by one scene's sample
(about 18,000 pixels), not the video's length. Applying the plans is a second pass.

**Flicker** (`temporal_flicker`). Flicker is a colour that changes in the output where nothing changed
in the input. For consecutive input frames xₜ, xₜ₊₁ and outputs yₜ, yₜ₊₁, compared on thumbnails of at
most 64 px a side, the still pixels are those whose input colour moved by less than s (`still`, default
1 ΔE*ab):

  flicker = meanₜ mean_{p : ‖xₜ₊₁(p) − xₜ(p)‖ < s} ‖yₜ₊₁(p) − yₜ(p)‖,

over consecutive pairs that have still pixels, leaving out pairs across a cut. A repaint that applies
one fixed, smooth mapping moves still pixels about as little as they moved; one that repaints each frame
afresh scores higher. It stands in, without motion estimation, for the flow-warped error used to measure
video temporal consistency (Lai et al. 2018). It is not the measure used in `benchmarks/video.py`
(section 10), which compares the same scene point in synthetic pans where the motion is known.

## 7. Wide gamut and high precision

Pictures in Display P3, Adobe RGB, ProPhoto or Rec. 2020 carry matrix/TRC ICC profiles. These are read
in floating point (`icc.MatrixProfile`): per-channel tone curves (`curv` tables or `para` functions,
ICC.1:2022 §10.18), the colorant matrix to the D50 connection space, chromatic adaptation to D65, then
the sRGB matrix, without clipping, giving *extended sRGB*. The adaptation is von Kries-type with complete
adaptation: with M the transform's matrix, A = M⁻¹ diag(M w_D65 / M w_D50) M (`icc.adaptation_matrix`).
M is Bradford by default, as in LittleCMS; `load_image(adaptation=...)` can choose CAT02, CAT16 or the
Hunt-Pointer-Estevez von Kries matrix instead, which also sends matrix/TRC profiles down the float path.
`palette(gamut="p3")` and `transfer(gamut="p3")` gamut-map into Display P3 rather than sRGB; exports add CSS
`color(display-p3 …)` under `@media (color-gamut: p3)`. Saved wide pictures carry a generated ICC v4
Display P3 profile. Where colours fit sRGB, the float conversion agrees with LittleCMS to under one
8-bit step (`tests/test_wide_io.py`).

16-bit PNGs are decoded with zlib and numpy: the Paeth, Average and Sub filters depend on the left,
upper and upper-left bytes, so pixels are decoded one anti-diagonal at a time (every pixel on a
diagonal depends only on the two diagonals before it), h + w − 1 vectorised steps instead of h·w scalar
ones. Radiance RGBE pictures are decoded and tone-mapped (`rawio.tone_map`). Luminance Y is scaled so
its 99th percentile is 1, then by 2^exposure, giving L; the operator maps L to display luminance L_d,
and each pixel's linear RGB is multiplied by L_d / Y, so hue and saturation are kept (applying a curve to
each channel would desaturate bright colours):

- `reinhard` (default): Reinhard et al.'s (2002) extended operator, L_d = L (1 + L/L_w²) / (1 + L), with
  L_w the brightest pixel (at least 1) unless `white` is given;
- `aces`: Narkowicz's (2016) fit to the ACES reference rendering, with x = 0.6 L,
  L_d = x (2.51 x + 0.03) / (x (2.43 x + 0.59) + 0.14), clipped to [0, 1];
- `hable`: Hable's (2010) filmic curve f(x) = (x(Ax + CB) + DE) / (x(Ax + B) + DF) − E/F with A = 0.15,
  B = 0.50, C = 0.10, D = 0.20, E = 0.02, F = 0.30, and L_d = f(2L) / f(W), W = 11.2;
- `clip`: L_d = min(L / white, 1), white = 1 by default.

CMYK pictures are converted by LittleCMS with their embedded profile. Without one, what the inks look like
is unknown, and R = (1 − C)(1 − K), G = (1 − M)(1 − K), B = (1 − Y)(1 − K) is used, with a warning. That
warning (`PaletteThiefWarning`) also marks the other approximate reads: an 8-bit LittleCMS conversion
when `wide=True` asked for float, a 16-bit picture Pillow decodes in 8 bits, and a colour profile that
can't be read or doesn't fit the picture. `load_image(strict=True)` raises `StrictModeError` instead.

## 8. Complexity

With N pixels, n ≤ 6,000 samples, k colours, I ≤ 30 Lloyd iterations and R ≤ 8 restarts:

| Step | Time | Memory |
| --- | --- | --- |
| Sampling | O(N) to read, O(n) to keep | O(n) |
| k-means | O(R · I · n · k) | O(n · k) |
| Exact OT (successive shortest paths) | O(k² · k log k) for k × k | O(k²) |
| Sinkhorn, ε-scaling with s stages | O(s · iterations · k²) | O(k²) |
| Unbalanced OT, ε-scaling with s stages | O(s · iterations · n · m) | O(n · m) |
| Partial OT (SSP on (n+1) × (m+1)) | as exact OT, with n + 1 and m + 1 | O(n · m) |
| Floyd-Steinberg dithering | O(N · k) work in w + 2h steps | O(N) |
| Ordered dithering, 32 candidates | O(32 · N · k) | O(32 · band) |
| Scene cuts, F frames | O(F · (N + 64² · 8 + 8³)) | O(8³) |
| Per-scene plans, F frames | as sampling, plus k-means per scene | O(one scene's sample) |
| Spatial regions | O(G² · α(G²)) on a G = 64 grid, plus OT on ≤ 48 regions | O(G²) |
| Guided filter on the 512-px copy | O(512²) (box sums by summed-area tables) | O(512²) |
| Applying offsets | O(N · k) | O(band) (bands of 2¹⁸ pixels) |
| Streaming animation, F frames | O(F · N · k) | O(N) |
| 16-bit PNG decoding | O(N) work in h + w steps | O(N) |
| Sliced Wasserstein, P directions, n samples | O(P · n log n) | O(P · n) |
| CVD simulation, tone mapping, chromatic adaptation | O(N) | O(N) |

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
| Unbalanced OT | POT 0.9.7 `ot.unbalanced.sinkhorn_unbalanced` (KL, same ε and ρ) | largest entry difference 1.4e-10 over 60 problem and parameter pairs (test tolerance 1e-9) |
| Partial OT | POT 0.9.7 `ot.partial.partial_wasserstein` | same optimal cost (relative difference ≤ 1e-14 over 90 problem and mass pairs); moved mass exact to 1e-12 |
| k-means | scikit-learn, best of 10 | median gap < 0.5 % |
| Box filter | SciPy `uniform_filter` | 1e-12 |
| Display P3 | CSS Color 4 matrices; colour-science | 1e-6; 2e-4 |
| ICC float path | LittleCMS (Pillow) | < 1 / 255 |
| Chromatic adaptation (Bradford, CAT02, CAT16, von Kries) | colour-science `matrix_chromatic_adaptation_VonKries`, four pairs of whites | 1e-12 |
| CVD matrices (Machado 2009), protan, deutan, tritan | colour-science `matrix_cvd_Machado2009` | 1e-12 at the 11 published severities and interpolated between them |
| CVD simulation at severity 1 | colour-science matrix with its sRGB decoding and encoding | 1e-12 |
| CIE76, CIE94 (both), CMC 2:1 and 1:1 | colour-science `delta_E` | 1e-9 |
| CAM16-UCS J′a′b′ and ΔE | colour-science `XYZ_to_CAM16UCS`, `delta_E_CAM16UCS` (same white) | 1e-9; 0.02 with colour-science's own default white |
| Sliced Wasserstein | POT `ot.sliced_wasserstein_distance`, same directions | relative 1e-9 |
| CIE 1931 colour-matching table and spectral locus | colour-science `MSDS_CMFS` | within the table's published digits; xy to 1e-6 |

The new methods also have direct tests of their defining properties (`tests/test_transport_variants.py`,
`tests/test_dither.py`, `tests/test_temporal.py`): the unbalanced plan is a stationary point of its
objective (random small changes never lower it), approaches the balanced Sinkhorn plan monotonically as
ρ grows, drops mass that is expensive to move and is symmetric; partial plans move exactly m within the
marginals, take the cheapest pairs first and reach the exact plan's cost at m = 1. Floyd-Steinberg equals
the textbook pixel-by-pixel loop; every dither returns only palette colours, keeps alpha and is
deterministic; a flat area keeps its average colour; the Bayer map is the classic one and the blue-noise
map is a permutation with little low-frequency energy. Scene detection finds the cuts between synthetic
shots and none within them, does not cut a 10-frame fade into pieces (a fixed threshold of 0.1 does),
honours `min_length`, and gives the same plans streamed as in memory; `temporal_flicker` is low for a
fixed mapping and high for one that jumps. The tone-map operators have no reference implementation in
the tests: they are checked against their formulas, for monotonicity and for keeping hue
(`tests/test_adaptation_tonemap.py`).

Beyond that: Python and JavaScript compute the same 184 cases from one fixture file
(`tests/fixtures/parity.json`); property-based and fuzz tests (Hypothesis) check contracts on random
and hostile input, including the documented guarantees (`tests/test_guarantees.py`: strength 0 and
mask 0 leave pixels alone, transport plans meet their marginals and the exact plan is never beaten by
another feasible one, seeds repeat bit for bit, exports read back) and hostile files
(`tests/test_security.py`: decompression bombs, lying headers and broken colour profiles must be refused
quickly under a memory bound); a property that fails is kept as a strict expected failure until fixed;
mutation testing (`tools/mutate.py`) breaks the code one change at a time and checks the tests notice
(76.6 % of 1,970 mutants caught in the full run of 2026-12-29; most survivors are equivalent changes such as solver tolerances and chunk sizes, analysed in MUTATION.md).

## 10. Experiments

<!-- report:results:start -->
All numbers here are copied from [BENCHMARKS.md](../BENCHMARKS.md), which `benchmarks/photos.py` writes;
the per-pair scores are in `docs/results.json`.

### 10.1 Setup

1,000 photos from Wikimedia Commons' Quality images, all public domain or CC0, at most three per
photographer, frozen in `benchmarks/photo_set.json` with each file's SHA-256 and split. The first 100 are
the **development split**: every default was tuned while looking at them. The other 900 are the **test
split**, added later and never used to tune anything; every headline number is from it. Photos are scored
at most 512 px across. Recolouring uses 900 test pairs: each photo is repainted once, in the colours of
the next photo in a seeded shuffle.

The run used Python 3.14.5, NumPy 2.5.5, SciPy 1.18.1, Pillow 13.0.0 and scikit-learn 1.10.0, at commit
25ead2d, on an AMD Ryzen 7 5825U under Windows 11; it took 83 minutes.

**Statistics.** Every comparison with the default is paired (same photos or pairs): a two-sided Wilcoxon
signed-rank test; the matched-pairs rank-biserial correlation r (−1 to 1) and Cohen's d_z as effect
sizes; a bootstrap 95 % interval of the median difference; and win / tie / loss counts. Differences are
oriented so that r > 0 favours Palette Thief. p-values are Holm-corrected over every comparison reported
for a split (about a hundred). ± values are half-widths of 95 % bootstrap intervals of the mean.

### 10.2 Palettes

Each palette redraws the photo (every pixel takes its nearest palette colour); the score is the mean
CIEDE2000 left over (lower is better). Test split, 900 photos:

| Method | 6 colours | 10 colours | Against Palette Thief, 6 colours |
| --- | --- | --- | --- |
| **Palette Thief (k-means++ in Lab)** | **5.75 ± 0.11** | **4.53 ± 0.09** | |
| scikit-learn KMeans in Lab | 5.78 ± 0.11 | 4.56 ± 0.09 | r = +0.18, 175–97, p 2e-5 |
| Pillow fast octree | 6.46 ± 0.13 | 5.22 ± 0.10 | r = +0.98, 848–23, p 5e-141 |
| Pillow median cut | 6.92 ± 0.13 | 5.50 ± 0.11 | r = +1.00, 872–11, p 1e-145 |
| colorthief (modified median cut) | 7.83 ± 0.13 | 6.11 ± 0.10 | r = +1.00, 900–0, p 7e-147 |
| Pillow maximum coverage | 12.87 ± 0.21 | 10.32 ± 0.18 | r = +1.00, 900–0, p 7e-147 |

Against scikit-learn's k-means in Lab the difference is statistically clear but small (both run k-means
in Lab). Against the rest the effects are large: 11 % less error than Pillow's octree, 17 % less than
median cut, 27 % less than colorthief. Scored on each photo's most colourful 2 % of pixels, `vivid=1`
cuts the error from 7.89 to 5.57 (29 %), better than the default on almost every photo (r = −1.00 in the
default's disfavour), for 16 % more error overall (6.66 at 6 colours).

### 10.3 Recolouring

Two scores pull against each other: colour distance to the source (sliced Wasserstein distance in Lab,
lower is better) and structure kept (SSIM on lightness). Edges kept is the correlation of edge maps;
grain is fine detail in lightness as a multiple of the original's. Every method can be dialled back
(Palette Thief with `strength` or `lightness`, the others by mixing with the original), so "at 50 %"
rows are given too. Test split, 900 pairs; r is the paired effect against Palette Thief's default
(r > 0 favours Palette Thief; "n.s." where the Holm-corrected p ≥ 0.05):

| Method | Colour distance ↓ | SSIM ↑ | Edges ↑ | Grain | r, colour | r, SSIM |
| --- | --- | --- | --- | --- | --- | --- |
| (photo left as it is) | 14.0 ± 0.4 | 1.000 | 1.000 | 1.00× | | |
| **Palette Thief (exact OT)** | **6.0 ± 0.2** | **0.936 ± 0.006** | 0.989 ± 0.001 | 0.95× | | |
| Palette Thief, Sinkhorn | 6.1 ± 0.2 | 0.937 ± 0.006 | 0.990 ± 0.001 | 0.95× | +0.65 | −0.45 |
| Palette Thief, spatial 1 | 5.9 ± 0.2 | 0.938 ± 0.006 | 0.988 ± 0.001 | 1.01× | −0.18 | −0.07 (n.s.) |
| Reinhard | 5.1 ± 0.1 | 0.842 ± 0.010 | 0.976 ± 0.003 | 1.00× | −0.42 | +0.99 |
| Reinhard at 50 % | 8.6 ± 0.2 | 0.941 ± 0.006 | 0.993 ± 0.001 | 0.99× | +0.99 | −0.43 |
| Lab histogram matching | 3.1 ± 0.1 | 0.739 ± 0.012 | 0.806 ± 0.011 | 1.21× | −0.91 | +1.00 |
| Lab histogram matching at 50 % | 7.8 ± 0.2 | 0.901 ± 0.007 | 0.942 ± 0.004 | 1.06× | +0.82 | +0.97 |
| Monge-Kantorovich linear (Pitié 2007) | 4.3 ± 0.1 | 0.828 ± 0.010 | 0.962 ± 0.003 | 1.06× | −0.84 | +0.99 |
| Monge-Kantorovich linear at 50 % | 8.2 ± 0.2 | 0.936 ± 0.006 | 0.989 ± 0.001 | 1.02× | +0.97 | −0.02 (n.s.) |
| Iterative distribution transfer (Pitié 2005) | 0.8 ± 0.1 | 0.631 ± 0.013 | 0.699 ± 0.013 | 1.45× | −0.97 | +1.00 |
| Iterative distribution transfer at 50 % | 7.2 ± 0.2 | 0.841 ± 0.008 | 0.893 ± 0.006 | 1.14× | +0.56 | +1.00 |
| Palette-based recolouring (Chang 2015) | 8.4 ± 0.3 | 0.882 ± 0.006 | 0.924 ± 0.004 | 1.06× | +0.86 | +0.80 |
| Chang 2015 at 50 % | 10.4 ± 0.3 | 0.959 ± 0.003 | 0.979 ± 0.001 | 1.01× | +1.00 | −0.46 |

At about the same structure as Reinhard or Monge-Kantorovich at 50 % (SSIM 0.936 against 0.941 and
0.936), the default is 27–30 % closer to the source (6.0 against 8.6 and 8.2; r = +0.99 and +0.97,
p < 1e-100). That is a trade, not a clean sweep: Reinhard at 50 % keeps significantly, if slightly, more
structure and edges (median −0.003 SSIM; r = −0.43 and −0.60). Against Chang et al.'s method at full
strength the default is better on both colour distance and structure. Histogram matching and iterative
distribution transfer get closest to the source's colours but lose the most structure and add 21–45 %
more grain. **No published method was significantly better than the default on colour distance and
structure at once**, overall or in any subgroup.

**Ablation** (same 900 pairs; change from the default with its 95 % interval):

| Change from the default | Colour distance ↓ | SSIM ↑ | Edges ↑ | Grain |
| --- | --- | --- | --- | --- |
| optimal transport → pairing by lightness rank | +2.51 ± 0.15 | +0.030 ± 0.003 | +0.006 ± 0.001 | +0.05× ± 0.01 |
| exact transport → Sinkhorn | +0.10 ± 0.01 | +0.001 ± 0.000 | +0.001 ± 0.000 | −0.00× ± 0.00 |
| global → spatially aware (spatial=1) | −0.11 ± 0.07 | +0.002 ± 0.001 | −0.002 ± 0.000 | +0.05× ± 0.00 |
| guided-filter smoothing → none | −0.21 ± 0.02 | −0.018 ± 0.001 | −0.025 ± 0.001 | +0.03× ± 0.00 |
| gamut mapping → clipping | −0.02 ± 0.02 (n.s.) | −0.000 ± 0.000 (n.s.) | −0.000 ± 0.000 | −0.00× ± 0.00 |
| lightness 0.5 → 1 | −2.40 ± 0.14 | −0.108 ± 0.006 | −0.043 ± 0.003 | −0.05× ± 0.01 |
| lightness 0.5 → 0 | +3.49 ± 0.18 | +0.063 ± 0.006 | +0.011 ± 0.001 | +0.05× ± 0.01 |

Optimal transport is the largest single gain. Sinkhorn is slightly softer than exact transport, a
difference that is statistically clear on 900 pairs and too small to see. `spatial=1` is slightly closer
to the source and keeps grain at the original level, at a small cost in edges and about three times the
memory (203 MiB against 68 MiB per photo). The lightness setting is the main dial between closeness and
structure.

### 10.4 Where other methods win

Subgroups are thirds of measured image statistics (colourfulness, mean lightness, contrast, distinct
hues, colour distance between the pair), Holm-corrected over 1,224 subgroup comparisons. The one
condition that recurs is **high-contrast targets** (SD of L* ≥ 24.3): there Reinhard at full strength
keeps edges slightly better (r = −0.25), Monge-Kantorovich at 50 % keeps structure slightly better
(r = −0.41), and the 50 % blends of iterative distribution transfer, histogram matching and
Monge-Kantorovich change grain less (r = −0.35, −0.34, −0.27), all by small amounts (≤ 0.007 SSIM,
≤ 0.025 in grain). The likely cause is the guided-filter smoothing, which softens some fine texture in
high-contrast photos; `spatial=1` keeps grain at 1.0× and does better there on structure. These are
formula scores, and the 50 % blends are a simple way of dialling the others down, not their authors'
recommendation.

### 10.5 Measurements on the development split

These scripts have not been rerun on the test split; their numbers come from the 100 development photos
or synthetic data, so they are less trustworthy than the above.

- **Gamut mapping** (`benchmarks/gamut.py`, 100 repaints): 3–5 % of a repaint's pixels fall outside sRGB.
  On those, CSS Color 4 mapping roughly halves the hue shift (ΔH* 2.27 → 1.27 at lightness 0.5) and the
  lightness shift (ΔL* 0.40 → 0.19), better on more than 9 in 10 pairs; CIEDE2000, which penalises the
  lost chroma, is lower with clipping on most pairs (3.16 against 3.80).
- **Choosing k** (`benchmarks/auto_k.py`, 108 synthetic pictures with 2–10 known colours at two noise
  levels): `choose_k` is exactly right on 95 % and within one on 100 % (mean error 0.05 colours), against
  35 % exact for the knee of the error curve (Kneedle) and 45 % for an elbow by gain.
- **Video flicker** (`benchmarks/video.py`, 20 synthetic pans of 16 frames over the photos, comparing the
  same scene point in neighbouring frames): input 3.24 ± 0.06 ΔE, `transfer` per frame 4.42 ± 0.39, one
  plan for the clip 3.22 ± 0.07, lower than per-frame repainting on every clip. Scene detection and
  per-scene plans have no benchmark on real video yet.

### 10.6 Speed and memory

One call at a time on the same laptop, which was not otherwise idle, so these are an upper end; memory
is the peak above the input image, including the result:

| Image | `palette` | `posterise` | `transfer` |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.09 s, 2 MiB | 0.06 s, 17 MiB | 0.38 s, 36 MiB |
| 1200 × 800 (1 MP) | 0.10 s, 2 MiB | 0.23 s, 29 MiB | 0.84 s, 69 MiB |
| 2400 × 1600 (4 MP) | 0.09 s, 2 MiB | 0.83 s, 117 MiB | 2.28 s, 158 MiB |
| 4200 × 2800 (12 MP) | 0.12 s, 2 MiB | 2.53 s, 359 MiB | 5.97 s, 376 MiB |

`palette` samples 6,000 pixels, so its cost does not grow with the picture; `posterise` and `transfer`
are linear in the number of pixels and work in chunks.

### 10.7 People's judgements

The blind preference study (`docs/study/`, protocol in `docs/study/PROTOCOL.md`) is now a pilot: 14
choices of about 2 minutes, answers sent by the page, and 40 participants (from `benchmarks/study_power.py`,
sized for a 65/35 preference). No answer files have been collected yet, so it has no results. Early users
have said they like the tool, most often for putting colours from Pinterest boards into their own
photos; that is informal feedback, and no claim in this report rests on human judgement.
<!-- report:results:end -->

### 10.8 Scaling to 4K, 8K and long animations

From `benchmarks/scaling.py` (full tables in `benchmarks/scaling.md` and BENCHMARKS.md), on synthetic
float64 pictures, on the same laptop (AMD Ryzen 7 5825U, 16 logical CPUs, 31.4 GiB, Windows 11, Python
3.14.5, NumPy 2.5.5), which was busy with other programs during the run. Times are medians of 3 processes
× 2 warm runs; memory is tracemalloc's peak and, in brackets, the peak resident memory above what the
process held before the call.

| Workload | 1080p | 4K | 8K |
| --- | --- | --- | --- |
| `palette`, k = 6 | 51 ms, 2 MiB | 67 ms, 2 MiB | 147 ms, 2 MiB |
| `palette`, k = "auto" | 295 ms, 4 MiB | 366 ms, 4 MiB | 478 ms, 4 MiB |
| `transfer` | 979 ms, 101 MiB (100) | 3.40 s, 276 MiB (253) | 12.57 s, 928 MiB (855) |
| `transfer`, k = 48 | 1.84 s, 335 MiB (288) | 4.21 s, 478 MiB (299) | 13.94 s, 1087 MiB (908) |
| `transfer`, `gamut="p3"` | 1.35 s, 132 MiB (155) | 4.20 s, 286 MiB (406) | 15.36 s, 928 MiB (1609) |
| `posterise`, k = 6 | 376 ms, 63 MiB (72) | 1.54 s, 253 MiB (262) | 6.17 s, 1013 MiB (1021) |

`palette`'s cost hardly grows with the picture, since it samples 6,000 pixels. `transfer`'s time grows
about linearly with the pixel count, and its memory falls from 2.1 to 1.2 times the input picture's own
size as the picture grows. The full-size pass runs in float32; against float64 its CIEDE2000
difference was at most 0.00016 on every pixel of every size except one pixel of the 4K picture (1.3);
`posterise` in float32 picked a different, at most 6.6e-5 Lab units farther, colour for at most 94 of the
8K picture's 33 million pixels.

`transfer_animation`, file to file, holds one frame at a time. Writing a folder of 720p PNG frames, its
peak resident memory was 119 MiB for 100 frames and 123 MiB for 1,000, at about 0.7–0.8 s a frame.
With a GIF of 320 × 180 frames in and out, it still grew with the length: 52 MiB for 100 frames, 76 MiB
for 500 and 108 MiB for 1,000, so for GIFs memory is not yet flat. An animated PNG output gathers its
8-bit frames before writing (Pillow's writer reads them twice), so it grows too; that case was not
measured. On 100 frames the streamed result equalled `transfer_frames` on the frames in memory.

## 11. Limitations

- The palette is a sample statistic: on a picture with many small, equally important colours, a fixed k
  must leave some out; `choose_k` and `vivid` help but don't remove the trade-off.
- Balanced optimal transport makes the target's colour proportions follow the palette's. When the two
  pictures differ in composition, that can be a poor goal; unbalanced and partial transport relax it, but
  they have not been scored on the photo benchmark, and their parameters (`strictness`, `fraction`) are
  set by hand, not tuned.
- Unbalanced plans are entropic, so they are dense and blur the matching slightly, and their marginals
  are only approximately the palette's. Partial plans are exact but not unique when costs tie, and
  `fraction` is a hard cut-off: a colour just past it keeps its colour while its neighbour moves.
- Ordered dithering finds 32 candidates per pixel, so it costs about 32 nearest-colour searches per
  pixel. Floyd-Steinberg scans every row left to right: serpentine order, often used to reduce directional
  artefacts, does not fit the wavefront.
- Scene detection uses only colour histograms: a cut between two shots with similar colours is missed,
  and a sudden lighting change within a shot can be cut. It has been tested on synthetic shots, not on
  real video with labelled cuts. `temporal_flicker` has no motion compensation, so it only sees flicker
  in parts of a video that stand still.
- Radiance HDR pictures are read and tone-mapped to display range; results are not written as HDR. The
  four tone-map operators are checked against their formulas, not against another implementation.
- The CVD simulation is one linear model; as Machado et al. note, its tritan matrices are an
  approximation, and real colour vision varies from person to person. `cvd_confusions`' threshold of 10
  is a conservative rule of thumb, not a measured one.
- CAM16-UCS is computed under one fixed set of viewing conditions (an sRGB display in dim light); other
  conditions are not offered.
- An 8K `transfer` takes about 13 s and 0.9 GB of working memory beyond the input; animations streamed
  to a GIF still use more memory the longer they are (section 10.8).
- Offsets are global per cluster (or per region): the method does not understand objects, so a face
  and a wall of the same colour are repainted alike unless a mask or `spatial` separates them.
- Repainting changes colour, not texture or lighting; it cannot make a noon photo look like dusk.
- The preference study's tooling is ready but no answer files have been collected; early users' feedback
  is informal, and no claim here rests on human judgement.

## References

Altschuler, Weed & Rigollet (2017), Near-linear time approximation algorithms for optimal transport via
Sinkhorn iteration. · Arthur & Vassilvitskii (2007), k-means++. · CIE 15:2004, Colorimetry. ·
Bayer (1973), An optimum method for two-level rendition of continuous-tone pictures. · Caffarelli & McCann
(2010), Free boundaries in optimal transport and Monge-Ampère obstacle problems. · Chang, Fried, Liu,
DiVerdi & Finkelstein (2015), Palette-based photo recoloring. · Chapel, Alaya & Gasso (2020), Partial
optimal transport with applications on positive-unlabeled learning. · Chizat, Peyré, Schmitzer & Vialard
(2018), Scaling algorithms for unbalanced optimal transport problems. · Cuturi (2013), Sinkhorn distances.
· Figalli (2010), The optimal partial transport problem. · Floyd & Steinberg (1976), An adaptive algorithm
for spatial greyscale. · Lai et al. (2018), Learning blind video temporal consistency. · Séjourné,
Vialard & Peyré (2022), Faster unbalanced optimal transport: translation invariant Sinkhorn and 1-D
Frank-Wolfe. · Ulichney (1993), The void-and-cluster method for dither array generation. · Yliluoma
(2011), Arbitrary-palette positional dithering algorithm. · Zhang, Kankanhalli & Smoliar (1993),
Automatic partitioning of full-motion video. · He, Sun & Tang (2013), Guided image filtering. · ICC.1:2022.
· Ottosson (2020), A perceptual color space for image processing. · Reinhard, Stark, Shirley &
Ferwerda (2002), Photographic tone reproduction for digital images. · Sharma, Wu & Dalal (2005), The
CIEDE2000 color-difference formula. · W3C (2024), CSS Color Module Level 4. · Bonneel, Rabin, Peyré &
Pfister (2015), Sliced and Radon Wasserstein barycenters of measures. · CIE 116-1995, Industrial
colour-difference evaluation. · CIE 015:2018, Colorimetry, 4th ed. · Clarke, McDonald & Rigg (1984), Modification
to the JPC79 colour-difference formula. · Hable (2010), Filmic tonemapping operators. · Li, Li, Wang, Xu,
Luo, Cui, Melgosa, Brill & Pointer (2017), Comprehensive color solutions: CAM16, CAT16, and CAM16-UCS. ·
Machado, Oliveira & Fernandes (2009), A physiologically-based model for simulation of color vision
deficiency. · Narkowicz (2016), ACES filmic tone mapping curve. · Rabin, Peyré, Delon & Bernot (2011),
Wasserstein barycenter and its application to texture mixing.
