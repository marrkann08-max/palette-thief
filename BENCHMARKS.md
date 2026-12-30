# Palette Thief benchmarks

The full results behind the summary in the [README](README.md). Every table between `<!-- photos:... -->` markers is written by
a script in [`benchmarks/`](benchmarks/), so the numbers and the code can't drift apart; the per-pair scores are in
[`docs/results.json`](docs/results.json) and can be explored on the [interactive benchmarks page](https://marrkann08-max.github.io/palette-thief/benchmarks.html).
`benchmarks/photos.md` has the longer per-method notes.

To reproduce: `pip install -e . --group bench`, then `python benchmarks/photos.py`, `gamut.py`, `auto_k.py` and `video.py`.
`± x` is the half-width of a 95% bootstrap confidence interval over photos or pairs.

**Contents:** [Real photographs](#real-photographs) (palettes, vivid colours, recolouring, ablation, gamut mapping, automatic
palette size, video, speed) · [Drawn scenes](#drawn-scenes)

## Real photographs

100 photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random from 60 photographers: landscapes, people, buildings, vehicles, animals, plants, objects and a few photographed paintings. The list is frozen in [`benchmarks/photo_set.json`](benchmarks/photo_set.json) with each file's licence, author and SHA-256. Each photo is scored at most 512 pixels across, against the tools people usually reach for; ± is the half-width of a 95% bootstrap confidence interval over the photos. The benchmark writes these tables itself, so they always match the full per-photo results in [benchmarks/photos.md](benchmarks/photos.md). To reproduce: `pip install -e . --group bench`, then `python benchmarks/photos.py` (about an hour on a laptop CPU).

**Palettes.** Each method's palette redraws the photo (every pixel takes its closest palette colour) and the score is the mean CIEDE2000 left over. Lower is better. "Palette Thief closer on" is the share of photos where Palette Thief's palette beats that method's.

<!-- photos:palettes -->
| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) | Time per photo |
| --- | --- | --- | --- | --- | --- |
| scikit-learn KMeans in Lab | **5.42 ± 0.32** | **4.27 ± 0.25** | 44% / 40% | 7.93 ± 0.68 | 95 ms |
| **Palette Thief (k-means++ in Lab)** | 5.48 ± 0.33 | 4.31 ± 0.26 |  | 7.80 ± 0.69 | 53 ms |
| scikit-learn KMeans in RGB | 5.58 ± 0.34 | 4.43 ± 0.27 | 60% / 68% | 9.69 ± 1.01 | 10 ms |
| Palette Thief, clustering in RGB | 5.59 ± 0.35 | 4.48 ± 0.28 | 63% / 71% | 9.56 ± 0.91 | 53 ms |
| Palette Thief, clustering in OKLab | 5.70 ± 0.34 | 4.53 ± 0.28 | 73% / 81% | 10.41 ± 1.07 | 56 ms |
| Palette Thief, vivid 0.5 | 5.76 ± 0.38 | 4.51 ± 0.29 | 80% / 82% | 6.34 ± 0.54 | 164 ms |
| Pillow fast octree | 6.03 ± 0.35 | 4.86 ± 0.28 | 90% / 97% | 11.66 ± 1.46 | 9 ms |
| Palette Thief, vivid 1 | 6.29 ± 0.44 | 4.89 ± 0.33 | 94% / 95% | **5.50 ± 0.47** | 161 ms |
| Pillow median cut | 6.57 ± 0.36 | 5.29 ± 0.31 | 97% / 100% | 13.36 ± 1.32 | 130 ms |
| colorthief (modified median cut) | 7.57 ± 0.38 | 5.83 ± 0.29 | 100% / 100% | 10.69 ± 1.05 | 352 ms |
| Pillow maximum coverage | 12.50 ± 0.66 | 9.87 ± 0.56 | 100% / 100% | 11.69 ± 1.00 | 47 ms |
<!-- /photos:palettes -->

Palette Thief and scikit-learn's k-means in Lab are level: scikit-learn is slightly ahead on average, well inside the margin of error, and Palette Thief is closer on 40–44% of the photos. That is expected, since both run k-means in Lab. Against everything else Palette Thief wins on most photos: about 10% less error than Pillow's octree, 17–19% less than median cut, 26–28% less than colorthief, and less than half of Pillow's maximum coverage. Clustering in Lab instead of RGB helps by 2–4%. OKLab does slightly worse than Lab here, but this score is itself measured in Lab (CIEDE2000), which favours clustering in Lab.

**Vivid colours.** A palette weighted by area can leave out the colours people notice first: a red door, a yellow sign, the blue in stained glass. The "Vivid colours" column scores each palette on the photo's most colourful 2% of pixels. With `vivid=0.5` that error drops by 19% (7.80 to 6.34) for 5% more overall error, and with `vivid=1` by 29%, the best of any method in the table. Shares are still measured on unweighted pixels, so a vivid accent shows up as the small share it really is.

![Three photos, each with its 6 colours at vivid 0 and at vivid 1: the stained glass gains its gold, red and blue, the town its red timbers and green shutters.](assets/vivid.jpg)

<!-- photos:vivid-credits -->
<sub>Photos: [Saint Joseph Church (Macon, GA) - stained glass, Ss. Teresa of Ávila & Bridget of Kildare](https://commons.wikimedia.org/wiki/File:Saint_Joseph_Church_(Macon,_GA)_-_stained_glass,_Ss._Teresa_of_%C3%81vila_%26_Bridget_of_Kildare.jpg) by Nheyob (CC0); [Marktbreit BW 9](https://commons.wikimedia.org/wiki/File:Marktbreit_BW_9.jpg) by Berthold Werner (Public domain); [Reformierte Kirche Scuol. 15-09-2023. (actm.) 02](https://commons.wikimedia.org/wiki/File:Reformierte_Kirche_Scuol._15-09-2023._(actm.)_02.jpg) by Agnes Monkelbaan (CC0).</sub>
<!-- /photos:vivid-credits -->

**Recolouring.** 100 random pairs of photos, the target repainted in the source's colours, against four established methods: Reinhard's colour transfer (2001), which matches each Lab channel's mean and spread; per-channel histogram matching; Pitié's linear Monge-Kantorovich transfer (2007), which matches the full colour covariance; and Pitié's iterative distribution transfer (2005), which matches the whole 3-D colour distribution through repeated random 1-D projections. Two scores pull against each other: how close the result's colours are to the source's (sliced Wasserstein distance in Lab) and how much of the target's structure survives (SSIM on lightness). Every method can be dialled back, Palette Thief with `strength` or `lightness` and the others by mixing their result with the original, so the fair comparison is at equal structure:

![Colour distance against structure kept: the Palette Thief line lies above and to the left of the lines for Reinhard, histogram matching, Monge-Kantorovich and iterative distribution transfer at every setting.](assets/tradeoff.svg)

<!-- photos:recolouring -->
| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain | Time per photo (median) |
| --- | --- | --- | --- | --- | --- |
| (photo left as it is) | 13.9 ± 1.0 | 1.000 | 1.000 | 1.00× | |
| **Palette Thief (optimal transport)** | 6.0 ± 0.5 | 0.951 ± 0.010 | 0.988 ± 0.002 | 0.94× | 0.50 s |
| Palette Thief, lightness followed fully | 3.9 ± 0.3 | 0.852 ± 0.024 | 0.941 ± 0.012 | 0.89× | 0.42 s |
| Palette Thief, lightness kept | 9.2 ± 0.8 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.00× | 0.40 s |
| Palette Thief at strength 0.5 | 9.3 ± 0.6 | 0.982 ± 0.005 | 0.997 ± 0.001 | 0.97× | 0.41 s |
| Palette Thief, not smoothed | 5.8 ± 0.5 | 0.933 ± 0.012 | 0.965 ± 0.006 | 0.97× | 0.20 s |
| Palette Thief 0.1 (pairing by lightness rank) | 7.8 ± 0.8 | 0.932 ± 0.012 | 0.976 ± 0.005 | 0.99× | 0.40 s |
| Reinhard colour transfer | 5.5 ± 0.4 | 0.872 ± 0.022 | 0.979 ± 0.008 | 0.97× | 0.09 s |
| Reinhard at 50% | 8.7 ± 0.5 | 0.956 ± 0.010 | 0.994 ± 0.002 | 0.98× | 0.17 s |
| Lab histogram matching | 2.9 ± 0.3 | 0.731 ± 0.032 | 0.774 ± 0.032 | 1.23× | 0.23 s |
| Lab histogram matching at 50% | 7.7 ± 0.5 | 0.902 ± 0.014 | 0.933 ± 0.011 | 1.05× | 0.30 s |
| Monge-Kantorovich linear (Pitié 2007) | 4.8 ± 0.4 | 0.861 ± 0.022 | 0.967 ± 0.008 | 1.00× | 0.11 s |
| Monge-Kantorovich linear at 50% | 8.4 ± 0.5 | 0.952 ± 0.010 | 0.990 ± 0.003 | 0.99× | 0.23 s |
| Iterative distribution transfer (Pitié 2005) | 0.7 ± 0.4 | 0.622 ± 0.032 | 0.665 ± 0.036 | 1.45× | 1.27 s |
| Iterative distribution transfer at 50% | 7.1 ± 0.6 | 0.839 ± 0.017 | 0.883 ± 0.019 | 1.12× | 1.33 s |
<!-- /photos:recolouring -->

Palette Thief's line is above and to the left of all four others: at any amount of structure kept, its colours are closer to the source's. At its default it keeps as much structure as Reinhard or Monge-Kantorovich at 50% (SSIM 0.95) and is about 30% closer to the source (6.0 against 8.7 and 8.4). Following lightness fully, Palette Thief keeps a little less structure than those two at full strength (0.85 against 0.86–0.87) but gets clearly closer (3.9 against 4.8 and 5.5). The default also beats 0.1's transfer on both scores at once (6.0 and 0.95 against 7.8 and 0.93). Histogram matching and iterative distribution transfer get closest to the source's colours, because they reshape the whole colour distribution, but they lose the most structure and edges and add 23–45% more grain. The price is speed: about 0.5 s per photo, against 0.1–0.3 s for the linear methods (iterative distribution transfer takes 1.3 s).

**Which parts matter (ablation).** Switching off one part of the default at a time, on the same 100 pairs; each cell is the change from the default with its 95% interval, and (n.s.) marks a change within its interval:

<!-- photos:ablation -->
| Change from the default | Colour distance ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |
| --- | --- | --- | --- | --- |
| optimal transport → pairing by lightness rank | +2.85 ± 0.50 | +0.026 ± 0.007 | +0.006 ± 0.002 | +0.05× ± 0.01 |
| guided-filter smoothing → none | -0.18 ± 0.05 | -0.018 ± 0.003 | -0.023 ± 0.004 | +0.03× ± 0.01 |
| gamut mapping → clipping | +0.00 ± 0.00 (n.s.) | +0.000 ± 0.000 (n.s.) | -0.000 ± 0.000 | -0.00× ± 0.00 |
| lightness 0.5 → 1 (follow the palette fully) | -2.05 ± 0.32 | -0.098 ± 0.016 | -0.047 ± 0.009 | -0.05× ± 0.02 |
| lightness 0.5 → 0 (keep the target's) | +3.20 ± 0.40 | +0.049 ± 0.010 | +0.012 ± 0.002 | +0.06× ± 0.02 |
<!-- /photos:ablation -->

Optimal transport is the biggest single gain: pairing clusters by lightness rank instead (0.1's method) puts the result 2.85 further from the source's colours, while keeping only slightly more structure. Smoothing costs a little colour distance but keeps edges and avoids speckle. Gamut mapping barely moves whole-picture scores, because it only touches the few pixels a screen can't show; its effect is measured on those pixels below. The lightness setting is the main dial between closeness and structure.

**Colours a screen can't show.** Moving a picture's colours towards another's can ask for colours outside the sRGB gamut, such as a red more saturated than a screen can light. 0.1 clipped each RGB channel, which can turn the hue (an intense blue drifts towards purple) and shift lightness. Palette Thief now maps them the way CSS Color 4 specifies: keep the colour's lightness and hue in OKLCh and reduce only its chroma until it fits, stopping as soon as a plain clip would be within a just-noticeable difference. Measured on the out-of-gamut pixels of the same 100 repaints (`python benchmarks/gamut.py`):

<!-- photos:gamut -->
| Lightness | Pixels off screen | Method | Hue moved, ΔH* ↓ | Lightness moved, ΔL* ↓ | CIEDE2000 ↓ |
| --- | --- | --- | --- | --- | --- |
| 0.5 | 3.1% ± 0.9% | Clip each channel (0.1) | 2.27 ± 0.40 | 0.40 ± 0.06 | 3.16 ± 0.36 |
| 0.5 | 3.1% ± 0.9% | **Gamut mapping (CSS Color 4, the default)** | 1.27 ± 0.29 (93% of pairs better) | 0.19 ± 0.03 (93% of pairs better) | 3.80 ± 0.48 (25% of pairs better) |
| 1 | 4.9% ± 1.3% | Clip each channel (0.1) | 2.02 ± 0.33 | 0.39 ± 0.06 | 3.24 ± 0.30 |
| 1 | 4.9% ± 1.3% | **Gamut mapping (CSS Color 4, the default)** | 1.15 ± 0.23 (94% of pairs better) | 0.17 ± 0.03 (99% of pairs better) | 3.88 ± 0.41 (23% of pairs better) |
<!-- /photos:gamut -->

About 3–5% of a repaint's pixels land off screen. On those, mapping roughly halves how far hue and lightness move, on more than 9 in 10 pairs. It costs colourfulness, and CIEDE2000 counts that as a bigger difference than the hue turn clipping causes, so by that single score clipping is closer on most pairs. Which looks better is a judgement about the picture: mapping is the default because a sky should stay the sky's blue and a face shouldn't turn orange, and `--gamut clip` (`gamut="clip"`) keeps 0.1's behaviour.

**Automatic palette size.** `palette(img, "auto")` and `-k auto` count the colours a person would tell apart. On test pictures with a known number of colours (`python benchmarks/auto_k.py`):

<!-- photos:auto-k -->
| Method | Exact count | Within one | Mean error (colours) |
| --- | --- | --- | --- |
| Knee of the error curve (Kneedle) | 35% | 50% | 2.17 |
| Elbow by gain (< 15% better) | 45% | 72% | 1.55 |
| **Palette Thief `choose_k`** | 95% | 100% | 0.05 |

On 108 test pictures (6 for each true count from 2 to 10, at two noise levels). On the 100 benchmark photos, `choose_k` picks a median of 9 colours (photos per count: 4: 1, 5: 1, 6: 1, 7: 10, 8: 16, 9: 29, 10: 24, 11: 11, 12: 7).
<!-- /photos:auto-k -->

**Video without flicker.** Repainting frame by frame clusters every frame afresh, so colours jump. `transfer_frames` (and the `video` command) plans once for the whole clip. On panning clips made from the benchmark photos, comparing the same scene point in neighbouring frames (`python benchmarks/video.py`):

<!-- photos:video -->
| Clip | Flicker, mean ΔE between frames ↓ |
| --- | --- |
| Input (camera noise only) | 3.24 ± 0.06 |
| `transfer` on each frame | 4.42 ± 0.39 |
| **`transfer_frames`, one plan** | 3.22 ± 0.07 |

20 clips of 16 frames. One plan brings flicker back down to the input clip's own level, and flickers less than frame-by-frame repainting on 100% of clips.
<!-- /photos:video -->

**Speed and memory**, on the CPU of a mid-range laptop (Ryzen 7 5825U). Memory is the peak above the input image, including the result.

<!-- photos:speed -->
| Image | `palette` | `posterise` | `transfer` |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.06 s, 2 MiB | 0.03 s, 17 MiB | 0.21 s, 36 MiB |
| 1200 × 800 (1 MP) | 0.05 s, 2 MiB | 0.12 s, 29 MiB | 0.46 s, 69 MiB |
| 2400 × 1600 (4 MP) | 0.03 s, 2 MiB | 0.54 s, 117 MiB | 1.38 s, 158 MiB |
| 4200 × 2800 (12 MP) | 0.09 s, 2 MiB | 1.65 s, 359 MiB | 3.52 s, 376 MiB |
<!-- /photos:speed -->

`palette` samples 6,000 pixels, so its cost doesn't grow with the picture. `posterise` and `transfer` touch every pixel, in chunks; a 12-megapixel result is itself 269 MiB.

## Scaling to 4K, 8K and long animations

<!-- scaling:start -->
Measured 2026-12-29 on AMD Ryzen 7 5825U with Radeon Graphics (16 logical CPUs, 31.4 GiB), Python 3.14.5, numpy 2.5.5, Windows-11-10.0.26300-SP0. Input: synthetic pictures, float64. Load when it started: cpu 28%, free 18 GiB, busiest: Code,Telegram,Code,ChatGPT; when it ended: cpu 100%, free 16 GiB, busiest: python,Code,Telegram,Code.

Time: median of 3 processes × 2 warm runs, (fastest–slowest). RSS: the process's peak resident memory above what it held before the call (first, cold call). Traced: tracemalloc's peak, deterministic. Ratios are to the input picture's own size.

| Workload | 1080p time (min–max) | 1080p RSS / traced | 4k time (min–max) | 4k RSS / traced | 8k time (min–max) | 8k RSS / traced |
| --- | --- | --- | --- | --- | --- | --- |
| palette k=6 | 51 ms (38 ms–63 ms) | 19 / 2 MiB (0.05× input) | 67 ms (48 ms–70 ms) | 19 / 2 MiB (0.01× input) | 147 ms (109 ms–186 ms) | 19 / 2 MiB (0.00× input) |
| palette k=auto | 295 ms (248 ms–453 ms) | 20 / 4 MiB (0.08× input) | 366 ms (302 ms–436 ms) | 19 / 4 MiB (0.02× input) | 478 ms (373 ms–549 ms) | 19 / 4 MiB (0.01× input) |
| palette k=24 | 265 ms (171 ms–317 ms) | 19 / 7 MiB (0.15× input) | 394 ms (301 ms–496 ms) | 19 / 7 MiB (0.04× input) | 433 ms (317 ms–461 ms) | 19 / 7 MiB (0.01× input) |
| palette k=48 | 441 ms (354 ms–456 ms) | 19 / 14 MiB (0.29× input) | 430 ms (378 ms–473 ms) | 19 / 14 MiB (0.07× input) | 604 ms (475 ms–709 ms) | 19 / 14 MiB (0.02× input) |
| transfer | 979 ms (956 ms–1.17 s) | 100 / 101 MiB (2.13× input) | 3.40 s (2.86 s–3.77 s) | 253 / 276 MiB (1.45× input) | 12.57 s (10.75 s–13.89 s) | 855 / 928 MiB (1.22× input) |
| transfer smooth=False | 1.84 s (1.79 s–2.00 s) | 140 / 131 MiB (2.77× input) | 7.33 s (7.13 s–8.20 s) | 282 / 274 MiB (1.44× input) | 28.90 s (28.45 s–32.32 s) | 853 / 843 MiB (1.11× input) |
| transfer k=24 | 1.44 s (1.20 s–1.59 s) | 145 / 193 MiB (4.06× input) | 3.90 s (3.32 s–4.32 s) | 271 / 335 MiB (1.77× input) | 13.50 s (11.47 s–14.25 s) | 881 / 928 MiB (1.22× input) |
| transfer k=48 | 1.84 s (1.65 s–2.11 s) | 288 / 335 MiB (7.06× input) | 4.21 s (3.69 s–4.67 s) | 299 / 478 MiB (2.52× input) | 13.94 s (12.82 s–15.36 s) | 908 / 1087 MiB (1.43× input) |
| transfer spatial=1 | 1.17 s (827 ms–1.27 s) | 111 / 158 MiB (3.33× input) | 3.90 s (3.51 s–4.04 s) | 262 / 301 MiB (1.58× input) | 14.28 s (13.44 s–14.97 s) | 866 / 933 MiB (1.23× input) |
| transfer gamut=p3 | 1.35 s (1.19 s–1.47 s) | 155 / 132 MiB (2.78× input) | 4.20 s (3.87 s–4.51 s) | 406 / 286 MiB (1.51× input) | 15.36 s (15.22 s–17.48 s) | 1609 / 928 MiB (1.22× input) |
| plan.apply (plan cached) | 1.09 s (788 ms–1.16 s) | 100 / 101 MiB (2.13× input) | 3.68 s (3.17 s–3.76 s) | 253 / 276 MiB (1.45× input) | 13.13 s (12.43 s–14.06 s) | 855 / 928 MiB (1.22× input) |
| posterise k=6 | 376 ms (364 ms–433 ms) | 72 / 63 MiB (1.33× input) | 1.54 s (1.48 s–1.78 s) | 262 / 253 MiB (1.33× input) | 6.17 s (5.98 s–6.42 s) | 1021 / 1013 MiB (1.33× input) |
| posterise k=48 | 577 ms (551 ms–630 ms) | 115 / 112 MiB (2.36× input) | 2.24 s (2.18 s–2.27 s) | 263 / 253 MiB (1.33× input) | 8.94 s (8.91 s–9.13 s) | 1020 / 1013 MiB (1.33× input) |
| palette RGBA | 144 ms (94 ms–161 ms) | 64 / 59 MiB (0.93× input) | 221 ms (217 ms–325 ms) | 241 / 236 MiB (0.93× input) | 1.05 s (773 ms–1.20 s) | 948 / 942 MiB (0.93× input) |
| transfer RGBA | 1.30 s (1.07 s–1.34 s) | 153 / 146 MiB (2.30× input) | 3.91 s (3.44 s–4.20 s) | 495 / 488 MiB (1.93× input) | 14.96 s (14.27 s–15.43 s) | 1846 / 1837 MiB (1.81× input) |
| posterise RGBA | 431 ms (414 ms–475 ms) | 135 / 127 MiB (2.00× input) | 1.72 s (1.57 s–1.79 s) | 516 / 506 MiB (2.00× input) | 7.06 s (6.63 s–7.13 s) | 2035 / 2025 MiB (2.00× input) |

Accuracy of the float32 full-size pass against float64:

| Size | Workload | float32 vs float64 |
| --- | --- | --- |
| 1080p | transfer | CIEDE2000 max 0.00013, 99.9th pct 6.8e-05, 99th pct 4.9e-05, mean 1.4e-05; 0 pixels over 0.01, 0 over 0.5 |
| 1080p | transfer k=48 | CIEDE2000 max 0.00014, 99.9th pct 7.0e-05, 99th pct 4.9e-05, mean 1.4e-05; 0 pixels over 0.01, 0 over 0.5 |
| 1080p | posterise k=6 | 1 pixels (4.8e-07) take another colour, at most 3.5e-06 Lab units farther than the nearest |
| 1080p | posterise k=48 | 4 pixels (1.9e-06) take another colour, at most 1.1e-05 Lab units farther than the nearest |
| 4k | transfer | CIEDE2000 max 1.3, 99.9th pct 6.8e-05, 99th pct 5.0e-05, mean 1.4e-05; 1 pixels over 0.01, 1 over 0.5 |
| 4k | transfer k=48 | CIEDE2000 max 0.00016, 99.9th pct 7.0e-05, 99th pct 5.0e-05, mean 1.4e-05; 0 pixels over 0.01, 0 over 0.5 |
| 4k | posterise k=6 | 6 pixels (7.2e-07) take another colour, at most 1.1e-05 Lab units farther than the nearest |
| 4k | posterise k=48 | 31 pixels (3.7e-06) take another colour, at most 6.6e-05 Lab units farther than the nearest |
| 8k | transfer | CIEDE2000 max 0.00012, 99.9th pct 6.4e-05, 99th pct 4.8e-05, mean 1.4e-05; 0 pixels over 0.01, 0 over 0.5 |
| 8k | transfer k=48 | CIEDE2000 max 0.00016, 99.9th pct 6.9e-05, 99th pct 4.9e-05, mean 1.4e-05; 0 pixels over 0.01, 0 over 0.5 |
| 8k | posterise k=6 | 12 pixels (3.6e-07) take another colour, at most 2.6e-05 Lab units farther than the nearest |
| 8k | posterise k=48 | 94 pixels (2.8e-06) take another colour, at most 6.6e-05 Lab units farther than the nearest |

`transfer_animation`, file to file (small: GIF in and out; 720p: a folder of PNG frames in and out):

| Animation | Frames | Total | Per frame, median (10th–90th pct) | Peak RSS above start | Traced peak |
| --- | --- | --- | --- | --- | --- |
| small | 100 | 14.0 s | 140.6 ms (99.4–153.6) | 52 MiB | 25.5 MiB |
| small | 500 | 66.5 s | 136.0 ms (95.2–149.9) | 76 MiB | 26.2 MiB |
| small | 1000 | 130.1 s | 130.7 ms (94.4–149.1) | 108 MiB | 27.0 MiB |
| 720p | 100 | 73.7 s | 710.6 ms (616.1–765.9) | 119 MiB | 111.8 MiB |
| 720p | 500 | 363.1 s | 701.5 ms (596.6–752.4) | 123 MiB | 112.3 MiB |
| 720p | 1000 | 827.7 s | 786.8 ms (644.5–888.4) | 123 MiB | 113.0 MiB |

Streaming result against `transfer_frames` on frames in memory: small x 100: equal; 720p x 100: equal.
<!-- scaling:end -->

## Drawn scenes

![Each row: a drawn scene's palette, the two other scenes repainted with it, and the scene redrawn with only its 6 colours.](https://raw.githubusercontent.com/marrkann08-max/palette-thief/main/assets/preview.png)

These numbers come from repainting each demo scene with only its own *k* colours, then measuring how different it looks from the original. Lower is better. The difference is measured two ways: CIE76, the plain distance in Lab (about 2.3 is the smallest difference most people notice), and CIEDE2000, the CIE's newer formula, which matches human judgement more closely. It is written here from Sharma, Wu and Dalal (2005) and checked against their 34 reference pairs. Using two measures matters: Lab clustering is judged partly by a distance in Lab, so a second, independent formula guards against marking its own homework. To reproduce them, run `python benchmarks/benchmark.py`.

| Colours | RGB, CIE76 | Lab, CIE76 | RGB, CIEDE2000 | Lab, CIEDE2000 |
| --- | --- | --- | --- | --- |
| 4 | 7.88 | **7.42** | 5.26 | **5.13** |
| 6 | 6.49 | **5.65** | 4.30 | **3.83** |
| 8 | 5.86 | **5.01** | 3.89 | **3.34** |
| 12 | 4.77 | **4.38** | 3.19 | **2.91** |

At every size, Lab palettes look closer to the original than RGB ones, for the same amount of work: 6–15% closer by CIE76 and 2–14% by CIEDE2000. The advantage is smallest at 4 colours, where both have to merge very different shades. The gap is biggest in the forest and neon scenes, where RGB wastes clusters on dark shades that look the same and merges greens that look different.

**k-means++ against random starts** (6 colours, 20 runs per scene, each run compared with the best result found):

| Start | Average | Worst |
| --- | --- | --- |
| random pixels | 1.27× the best | 1.72× the best |
| k-means++ | **1.10×** | **1.65×** |

k-means only finds a *local* best, so where it starts matters. Spreading the starts out with k-means++ cuts the average gap by almost two thirds.

**Grain after transfer.** Fine detail in the result's lightness (each pixel minus its 3×3 neighbourhood), as a multiple of the original picture's. 1.0 means the texture is kept as it was. Every scene repainted with every other scene's 6 colours:

| Transfer | Average | Worst |
| --- | --- | --- |
| shifts not smoothed (0.1.0) | 1.61× | 3.01× |
| with guided-filter smoothing | **0.96×** | **1.26×** |

Without smoothing, going from a muted palette to a high-contrast one tripled the grain. With it, the texture stays close to the original's.
