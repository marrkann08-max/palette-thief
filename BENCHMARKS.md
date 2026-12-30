# Palette Thief benchmarks

The full results behind the summary in the [README](README.md). Every table between `<!-- photos:... -->` markers is written by
a script in [`benchmarks/`](benchmarks/), so the numbers and the code can't drift apart; the per-pair scores are in
[`docs/results.json`](docs/results.json) and can be explored on the [interactive benchmarks page](https://marrkann08-max.github.io/palette-thief/benchmarks.html).
`benchmarks/photos.md` has the longer per-method notes.

To reproduce: `pip install -e . --group bench`, then `python benchmarks/photos.py`, `gamut.py`, `auto_k.py` and `video.py`.
`± x` is the half-width of a 95% bootstrap confidence interval over photos or pairs. Headline numbers are from the 900-photo
test split, which was never used to tune anything; the 100-photo development split, on which the defaults were tuned, is shown
alongside.

**Contents:** [Headline](#headline) · [Real photographs](#real-photographs) (palettes, vivid colours, recolouring, ablation, [where others win](#where-others-win),
gamut mapping, automatic palette size, video, speed) · [Drawn scenes](#drawn-scenes)

## Headline

Paired comparisons on the 900-pair test split (r > 0 favours Palette Thief; bold where the Holm-corrected p < 0.05; "a–b" is wins–losses for Palette Thief). The README gives the short version.

<!-- photos:headline -->
| Test split, 900 pairs: Palette Thief against | Colour distance to the source | Structure kept (SSIM) | Edges kept | Grain change |
| --- | --- | --- | --- | --- |
| Reinhard colour transfer | **r = -0.42**, 313–564, p 3e-26 | **r = +0.99**, 849–34, p 9e-143 | **r = +0.26**, 414–398, p 4e-10 | **r = +0.91**, 785–88, p 5e-122 |
| Reinhard at 50% | **r = +0.99**, 867–29, p 2e-143 | **r = -0.43**, 245–561, p 5e-27 | **r = -0.60**, 147–644, p 1e-52 | **r = +0.27**, 486–344, p 3e-11 |
| Lab histogram matching | **r = -0.91**, 88–802, p 5e-122 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.82**, 714–162, p 4e-99 |
| Lab histogram matching at 50% | **r = +0.82**, 729–142, p 6e-98 | **r = +0.97**, 834–35, p 5e-137 | **r = +1.00**, 884–9, p 5e-146 | **r = +0.35**, 501–354, p 3e-18 |
| Monge-Kantorovich linear (Pitié 2007) | **r = -0.84**, 135–741, p 4e-103 | **r = +0.99**, 883–12, p 2e-145 | **r = +0.76**, 663–171, p 1e-84 | **r = +0.89**, 761–111, p 9e-116 |
| Monge-Kantorovich linear at 50% | **r = +0.97**, 853–45, p 2e-139 | r = -0.02, 383–434, p 0.531 | **r = -0.19**, 286–481, p 9e-6 | **r = +0.25**, 474–375, p 1e-9 |
| Iterative distribution transfer (Pitié 2005) | **r = -0.97**, 16–884, p 1e-139 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.82**, 709–180, p 4e-100 |
| Iterative distribution transfer at 50% | **r = +0.56**, 603–268, p 7e-47 | **r = +1.00**, 898–2, p 3e-146 | **r = +1.00**, 899–0, p 7e-147 | **r = +0.41**, 508–354, p 2e-25 |
| Palette-based recolouring (Chang 2015) | **r = +0.86**, 770–118, p 2e-109 | **r = +0.80**, 763–131, p 2e-95 | **r = +0.99**, 880–14, p 6e-145 | **r = +0.43**, 558–316, p 2e-27 |
| Palette-based recolouring at 50% | **r = +1.00**, 896–4, p 7e-147 | **r = -0.46**, 306–560, p 6e-31 | **r = +0.64**, 651–179, p 6e-61 | **r = -0.27**, 325–527, p 2e-11 |
<!-- /photos:headline -->

## Real photographs

1,000 photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random (at most three per photographer): landscapes, people, buildings, vehicles, animals, plants, objects and some photographed paintings. The list is frozen in [`benchmarks/photo_set.json`](benchmarks/photo_set.json) with each file's licence, author, SHA-256 and split. The first 100 are the **development split**: every default in Palette Thief was tuned while looking at them, so scores on them flatter it. The other 900 are the **test split**, added later and never used to tune anything; every headline number below is from the test split, and the development split is reported next to it for comparison. Each photo is scored at most 512 pixels across. The benchmark writes these tables itself, so they always match the full results in [benchmarks/photos.md](benchmarks/photos.md). To reproduce: `pip install -e . --group bench`, then `python benchmarks/photos.py` (it uses every CPU core but one; see the run time below).

<!-- photos:setup -->
1,000 photos: **900 in the test split**, held out and never used for tuning, and 100 in the development split, on which every default was tuned. Each split is reported on its own; believe the test split. Recolouring uses 900 test pairs and 100 development pairs, drawn within each split with a fixed seed (each photo is repainted once, in the colours of the next photo in a seeded shuffle, and is a source once).

Environment: Python 3.14.5, NumPy 2.5.5, SciPy 1.18.1, Pillow 13.0.0, scikit-learn 1.10.0, colorthief 0.2.1; Palette Thief at commit 25ead2d; Windows 11 on an AMD Ryzen 7 5825U with Radeon Graphics (16 logical CPUs). Quality scores ran in 15 processes with single-threaded NumPy; times and memory were measured afterwards, one method at a time, with nothing else running in the benchmark. The whole run took 83 minutes (74 for the quality scores on 15 processes).
<!-- /photos:setup -->

**How the comparisons are tested.** Every method is scored on the same photos (palettes) or the same photo pairs (recolouring), so each comparison with Palette Thief's default is paired: a two-sided Wilcoxon signed-rank test, two effect sizes (the matched-pairs rank-biserial correlation r, from −1 to 1, and Cohen's d_z), a bootstrap 95% interval of the median difference, and win / tie / loss counts. Differences are oriented so that **positive always favours Palette Thief**. p-values are Holm-corrected over every comparison reported for a split (about a hundred), so a bold result survives the multiple testing. ± is still the half-width of a 95% bootstrap interval of the mean.

**Palettes.** Each method's palette redraws the photo (every pixel takes its closest palette colour) and the score is the mean CIEDE2000 left over. Lower is better. "Palette Thief closer on" is the share of photos where Palette Thief's palette beats that method's.

<!-- photos:palettes -->
| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) | Time per photo |
| --- | --- | --- | --- | --- | --- |
| **Palette Thief (k-means++ in Lab)** | **5.75 ± 0.11** | **4.53 ± 0.09** |  | 7.89 ± 0.21 | 87 ms |
| scikit-learn KMeans in Lab | 5.78 ± 0.11 | 4.56 ± 0.09 | 56% / 61% | 8.06 ± 0.22 | 15 ms |
| Palette Thief, clustering in RGB | 5.96 ± 0.12 | 4.73 ± 0.10 | 69% / 76% | 9.99 ± 0.30 | 84 ms |
| scikit-learn KMeans in RGB | 5.98 ± 0.12 | 4.75 ± 0.10 | 71% / 79% | 10.08 ± 0.30 | 13 ms |
| Palette Thief, vivid 0.5 | 6.02 ± 0.12 | 4.73 ± 0.10 | 91% / 92% | 6.42 ± 0.16 | 240 ms |
| Palette Thief, clustering in OKLab | 6.10 ± 0.13 | 4.85 ± 0.10 | 77% / 86% | 10.87 ± 0.32 | 87 ms |
| Pillow fast octree | 6.46 ± 0.13 | 5.22 ± 0.10 | 96% / 100% | 12.29 ± 0.48 | 9 ms |
| Palette Thief, vivid 1 | 6.66 ± 0.15 | 5.17 ± 0.11 | 98% / 99% | **5.57 ± 0.14** | 226 ms |
| Pillow median cut | 6.92 ± 0.13 | 5.50 ± 0.11 | 98% / 99% | 13.50 ± 0.39 | 173 ms |
| colorthief (modified median cut) | 7.83 ± 0.13 | 6.11 ± 0.10 | 100% / 100% | 11.73 ± 0.31 | 473 ms |
| Pillow maximum coverage | 12.87 ± 0.21 | 10.32 ± 0.18 | 100% / 100% | 11.03 ± 0.31 | 103 ms |
<!-- /photos:palettes -->

Paired statistics on the test split (r > 0 favours Palette Thief; bold where the Holm-corrected p < 0.05; "a–b" is wins–losses for Palette Thief, ties left out):

<!-- photos:palette-stats -->
| Palette Thief's default against | Palette error, 6 colours | Palette error, 10 colours | Vivid-colour error, 6 colours |
| --- | --- | --- | --- |
| Palette Thief, vivid 0.5 | **r = +0.90**, 709–39, p 7e-120 | **r = +0.94**, 703–27, p 3e-131 | **r = -1.00**, 5–876, p 4e-146 |
| Palette Thief, vivid 1 | **r = +0.99**, 847–13, p 1e-144 | **r = +1.00**, 851–2, p 1e-146 | **r = -1.00**, 2–889, p 8e-147 |
| Palette Thief, clustering in OKLab | **r = +0.71**, 584–142, p 7e-75 | **r = +0.89**, 692–77, p 2e-115 | **r = +0.91**, 772–92, p 4e-121 |
| Palette Thief, clustering in RGB | **r = +0.56**, 510–170, p 2e-46 | **r = +0.73**, 583–108, p 4e-79 | **r = +0.81**, 698–145, p 7e-96 |
| scikit-learn KMeans in Lab | **r = +0.18**, 175–97, p 2e-5 | **r = +0.30**, 246–102, p 1e-13 | **r = +0.10**, 243–194, p 0.033 |
| scikit-learn KMeans in RGB | **r = +0.61**, 544–165, p 1e-55 | **r = +0.78**, 596–107, p 1e-88 | **r = +0.83**, 704–132, p 6e-101 |
| Pillow median cut | **r = +1.00**, 872–11, p 1e-145 | **r = +1.00**, 887–4, p 8e-147 | **r = +0.96**, 820–65, p 1e-136 |
| Pillow maximum coverage | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.73**, 693–197, p 3e-79 |
| Pillow fast octree | **r = +0.98**, 848–23, p 5e-141 | **r = +1.00**, 894–0, p 7e-147 | **r = +0.77**, 691–186, p 4e-88 |
| colorthief (modified median cut) | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.90**, 790–101, p 2e-119 |
<!-- /photos:palette-stats -->

The development split, for comparison (used while tuning):

<!-- photos:palettes-dev -->
| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) |
| --- | --- | --- | --- | --- |
| **Palette Thief (k-means++ in Lab)** | **5.40 ± 0.31** | **4.25 ± 0.26** |  | 7.84 ± 0.64 |
| scikit-learn KMeans in Lab | 5.42 ± 0.32 | 4.27 ± 0.25 | 61% / 58% | 7.93 ± 0.68 |
| Palette Thief, clustering in RGB | 5.56 ± 0.35 | 4.40 ± 0.27 | 70% / 71% | 9.61 ± 0.93 |
| scikit-learn KMeans in RGB | 5.58 ± 0.34 | 4.43 ± 0.27 | 71% / 76% | 9.69 ± 1.01 |
| Palette Thief, clustering in OKLab | 5.65 ± 0.35 | 4.52 ± 0.27 | 76% / 83% | 10.81 ± 1.15 |
| Palette Thief, vivid 0.5 | 5.66 ± 0.35 | 4.42 ± 0.27 | 83% / 87% | 6.30 ± 0.50 |
| Pillow fast octree | 6.03 ± 0.35 | 4.86 ± 0.28 | 96% / 99% | 11.66 ± 1.46 |
| Palette Thief, vivid 1 | 6.27 ± 0.43 | 4.86 ± 0.34 | 95% / 95% | **5.35 ± 0.43** |
| Pillow median cut | 6.57 ± 0.36 | 5.29 ± 0.31 | 99% / 100% | 13.36 ± 1.32 |
| colorthief (modified median cut) | 7.57 ± 0.38 | 5.83 ± 0.29 | 100% / 100% | 10.69 ± 1.05 |
| Pillow maximum coverage | 12.50 ± 0.66 | 9.87 ± 0.56 | 100% / 100% | 11.69 ± 1.00 |
<!-- /photos:palettes-dev -->

On the test split Palette Thief and scikit-learn's k-means in Lab are close to level, as expected, since both run k-means in Lab: Palette Thief leaves slightly less error (5.75 against 5.78 at 6 colours) and is closer on 56–61% of photos, a difference that is statistically clear on 900 photos (r = +0.18 at 6 colours, +0.30 at 10, Holm p < 1e-4) but small, with a median difference near zero. Against everything else Palette Thief wins on most photos, with large effects (r ≥ +0.56 on every comparison of palette error): 11% less error than Pillow's octree, 17% less than median cut, 27% less than colorthief, and less than half of Pillow's maximum coverage. Clustering in Lab instead of RGB helps by about 4%. OKLab does worse than Lab here, but this score is itself measured in Lab (CIEDE2000), which favours clustering in Lab. The development split tells the same story, with slightly lower errors on every method.

**Vivid colours.** A palette weighted by area can leave out the colours people notice first: a red door, a yellow sign, the blue in stained glass. The "Vivid colours" column scores each palette on the photo's most colourful 2% of pixels. On the test split, `vivid=0.5` cuts that error by 19% (7.89 to 6.42) for 5% more overall error, and `vivid=1` by 29% (to 5.57), the best of any method in the table; both beat the default on vivid colours on almost every photo (r = −1.00). Shares are still measured on unweighted pixels, so a vivid accent shows up as the small share it really is.

![Three photos, each with its 6 colours at vivid 0 and at vivid 1: the painted Madonna gains the red of her dress, the circuit board its red and green parts, the banknote its orange and red.](assets/vivid.jpg)

<!-- photos:vivid-credits -->
<sub>Photos: [Madonna and Child and Two Angels (Botticelli)](https://commons.wikimedia.org/wiki/File:Madonna_and_Child_and_Two_Angels_(Botticelli).jpg) by Sandro Botticelli (Public domain); [Stripboard AM Receiver](https://commons.wikimedia.org/wiki/File:Stripboard_AM_Receiver.jpg) by Inductiveload (Public domain); [Laufen-50 Pfennig 1920 Townscape](https://commons.wikimedia.org/wiki/File:Laufen-50_Pfennig_1920_Townscape.jpg) by Hermann Selzer (Public domain).</sub>
<!-- /photos:vivid-credits -->

**Recolouring.** 900 pairs of test-split photos (each photo repainted once, in the colours of another test photo chosen by a seeded shuffle), against five published methods: Reinhard's colour transfer (2001), which matches each Lab channel's mean and spread; per-channel histogram matching; Pitié's linear Monge-Kantorovich transfer (2007), which matches the full colour covariance; Pitié's iterative distribution transfer (2005, 2007), which matches the whole 3-D colour distribution through repeated random 1-D projections; and Chang et al.'s palette-based photo recolouring (2015), which moves the target's own palette to the source's with a monotonic luminance curve and radial-basis blending in a-b (implemented from the paper in [`benchmarks/chang2015.py`](benchmarks/chang2015.py), with the edited palette set automatically to the source's, matched by luminance rank). Palette Thief's Sinkhorn transport (`match="sinkhorn"`) and spatially aware transfer (`spatial=1`) have their own rows. Two scores pull against each other: how close the result's colours are to the source's (sliced Wasserstein distance in Lab) and how much of the target's structure survives (SSIM on lightness). Every method can be dialled back, Palette Thief with `strength` or `lightness` and the others by mixing their result with the original, so the fair comparison is at equal structure:

![Colour distance against structure kept: the Palette Thief line lies above and to the left of the lines for Reinhard, histogram matching, Monge-Kantorovich, iterative distribution transfer and Chang et al. (2015) at every setting.](assets/tradeoff.svg)

<!-- photos:recolouring -->
| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain | Time per photo (median) | Peak memory |
| --- | --- | --- | --- | --- | --- | --- |
| (photo left as it is) | 14.0 ± 0.4 | 1.000 | 1.000 | 1.00× | | |
| **Palette Thief (optimal transport)** | 6.0 ± 0.2 | 0.936 ± 0.006 | 0.989 ± 0.001 | 0.95× | 0.72 s | 68 MiB |
| Palette Thief, Sinkhorn transport | 6.1 ± 0.2 | 0.937 ± 0.006 | 0.990 ± 0.001 | 0.95× | 0.73 s | 68 MiB |
| Palette Thief, spatial 1 | 5.9 ± 0.2 | 0.938 ± 0.006 | 0.988 ± 0.001 | 1.01× | 0.92 s | 203 MiB |
| Palette Thief, lightness followed fully | 3.6 ± 0.1 | 0.829 ± 0.010 | 0.946 ± 0.004 | 0.91× | 0.73 s | 68 MiB |
| Palette Thief, lightness kept | 9.5 ± 0.4 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.00× | 0.78 s | 68 MiB |
| Palette Thief at strength 0.5 | 9.4 ± 0.3 | 0.972 ± 0.005 | 0.997 ± 0.000 | 0.97× | 0.75 s | 68 MiB |
| Palette Thief, not smoothed | 5.8 ± 0.2 | 0.918 ± 0.006 | 0.965 ± 0.002 | 0.98× | 0.33 s | 68 MiB |
| Palette Thief 0.1 (pairing by lightness rank) | 7.4 ± 0.3 | 0.913 ± 0.006 | 0.979 ± 0.001 | 0.99× | 0.76 s | 68 MiB |
| Reinhard colour transfer | 5.1 ± 0.1 | 0.842 ± 0.010 | 0.976 ± 0.003 | 1.00× | 0.15 s | 33 MiB |
| Reinhard at 50% | 8.6 ± 0.2 | 0.941 ± 0.006 | 0.993 ± 0.001 | 0.99× | 0.27 s | 33 MiB |
| Lab histogram matching | 3.1 ± 0.1 | 0.739 ± 0.012 | 0.806 ± 0.011 | 1.21× | 0.39 s | 38 MiB |
| Lab histogram matching at 50% | 7.8 ± 0.2 | 0.901 ± 0.007 | 0.942 ± 0.004 | 1.06× | 0.51 s | 38 MiB |
| Monge-Kantorovich linear (Pitié 2007) | 4.3 ± 0.1 | 0.828 ± 0.010 | 0.962 ± 0.003 | 1.06× | 0.15 s | 33 MiB |
| Monge-Kantorovich linear at 50% | 8.2 ± 0.2 | 0.936 ± 0.006 | 0.989 ± 0.001 | 1.02× | 0.27 s | 33 MiB |
| Iterative distribution transfer (Pitié 2005) | 0.8 ± 0.1 | 0.631 ± 0.013 | 0.699 ± 0.013 | 1.45× | 1.63 s | 32 MiB |
| Iterative distribution transfer at 50% | 7.2 ± 0.2 | 0.841 ± 0.008 | 0.893 ± 0.006 | 1.14× | 1.90 s | 33 MiB |
| Palette-based recolouring (Chang 2015) | 8.4 ± 0.3 | 0.882 ± 0.006 | 0.924 ± 0.004 | 1.06× | 0.36 s | 46 MiB |
| Palette-based recolouring at 50% | 10.4 ± 0.3 | 0.959 ± 0.003 | 0.979 ± 0.001 | 1.01× | 0.50 s | 46 MiB |
<!-- /photos:recolouring -->

Paired statistics on the test split, for each score (r > 0 favours Palette Thief; bold where the Holm-corrected p < 0.05; "a–b" is wins–losses for Palette Thief):

<!-- photos:recolouring-stats -->
| Palette Thief's default against | Colour distance to the source | Structure kept (SSIM) | Edges kept | Grain change |
| --- | --- | --- | --- | --- |
| Palette Thief, Sinkhorn transport | **r = +0.65**, 371–48, p 2e-62 | **r = -0.45**, 56–241, p 3e-30 | **r = -0.62**, 27–229, p 6e-57 | r = +0.09, 146–133, p 0.064 |
| Palette Thief, spatial 1 | **r = -0.18**, 361–490, p 2e-5 | r = -0.07, 400–428, p 0.162 | **r = +0.33**, 500–250, p 2e-16 | **r = -0.54**, 258–606, p 1e-43 |
| Palette Thief, lightness followed fully | **r = -0.99**, 22–866, p 2e-145 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 897–0, p 7e-147 | **r = +1.00**, 855–9, p 1e-145 |
| Palette Thief, lightness kept | **r = +1.00**, 894–0, p 7e-147 | **r = -1.00**, 0–898, p 7e-147 | **r = -1.00**, 0–851, p 7e-147 | **r = -1.00**, 0–865, p 7e-147 |
| Palette Thief at strength 0.5 | **r = +1.00**, 898–2, p 7e-147 | **r = -1.00**, 0–897, p 7e-147 | **r = -1.00**, 0–830, p 7e-147 | **r = -1.00**, 0–834, p 8e-147 |
| Palette Thief, not smoothed | **r = -0.97**, 8–654, p 2e-137 | **r = +1.00**, 896–0, p 7e-147 | **r = +1.00**, 897–0, p 7e-147 | **r = +0.38**, 486–267, p 4e-22 |
| Palette Thief 0.1 (pairing by lightness rank) | **r = +0.57**, 617–268, p 7e-48 | **r = +0.59**, 662–212, p 7e-52 | **r = +0.70**, 673–158, p 1e-71 | **r = +0.45**, 579–288, p 8e-30 |
| Reinhard colour transfer | **r = -0.42**, 313–564, p 3e-26 | **r = +0.99**, 849–34, p 9e-143 | **r = +0.26**, 414–398, p 4e-10 | **r = +0.91**, 785–88, p 5e-122 |
| Reinhard at 50% | **r = +0.99**, 867–29, p 2e-143 | **r = -0.43**, 245–561, p 5e-27 | **r = -0.60**, 147–644, p 1e-52 | **r = +0.27**, 486–344, p 3e-11 |
| Lab histogram matching | **r = -0.91**, 88–802, p 5e-122 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.82**, 714–162, p 4e-99 |
| Lab histogram matching at 50% | **r = +0.82**, 729–142, p 6e-98 | **r = +0.97**, 834–35, p 5e-137 | **r = +1.00**, 884–9, p 5e-146 | **r = +0.35**, 501–354, p 3e-18 |
| Monge-Kantorovich linear (Pitié 2007) | **r = -0.84**, 135–741, p 4e-103 | **r = +0.99**, 883–12, p 2e-145 | **r = +0.76**, 663–171, p 1e-84 | **r = +0.89**, 761–111, p 9e-116 |
| Monge-Kantorovich linear at 50% | **r = +0.97**, 853–45, p 2e-139 | r = -0.02, 383–434, p 0.531 | **r = -0.19**, 286–481, p 9e-6 | **r = +0.25**, 474–375, p 1e-9 |
| Iterative distribution transfer (Pitié 2005) | **r = -0.97**, 16–884, p 1e-139 | **r = +1.00**, 900–0, p 7e-147 | **r = +1.00**, 900–0, p 7e-147 | **r = +0.82**, 709–180, p 4e-100 |
| Iterative distribution transfer at 50% | **r = +0.56**, 603–268, p 7e-47 | **r = +1.00**, 898–2, p 3e-146 | **r = +1.00**, 899–0, p 7e-147 | **r = +0.41**, 508–354, p 2e-25 |
| Palette-based recolouring (Chang 2015) | **r = +0.86**, 770–118, p 2e-109 | **r = +0.80**, 763–131, p 2e-95 | **r = +0.99**, 880–14, p 6e-145 | **r = +0.43**, 558–316, p 2e-27 |
| Palette-based recolouring at 50% | **r = +1.00**, 896–4, p 7e-147 | **r = -0.46**, 306–560, p 6e-31 | **r = +0.64**, 651–179, p 6e-61 | **r = -0.27**, 325–527, p 2e-11 |
<!-- /photos:recolouring-stats -->

The development split, for comparison (used while tuning):

<!-- photos:recolouring-dev -->
| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |
| --- | --- | --- | --- | --- |
| (photo left as it is) | 13.9 ± 1.2 | 1.000 | 1.000 | 1.00× |
| **Palette Thief (optimal transport)** | 6.1 ± 0.5 | 0.938 ± 0.016 | 0.988 ± 0.002 | 0.95× |
| Palette Thief, Sinkhorn transport | 6.2 ± 0.5 | 0.939 ± 0.016 | 0.989 ± 0.002 | 0.94× |
| Palette Thief, spatial 1 | 5.8 ± 0.5 | 0.940 ± 0.015 | 0.988 ± 0.002 | 1.00× |
| Palette Thief, lightness followed fully | 3.7 ± 0.3 | 0.831 ± 0.027 | 0.941 ± 0.011 | 0.90× |
| Palette Thief, lightness kept | 9.6 ± 1.0 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.00× |
| Palette Thief at strength 0.5 | 9.4 ± 0.8 | 0.973 ± 0.013 | 0.997 ± 0.001 | 0.97× |
| Palette Thief, not smoothed | 5.9 ± 0.5 | 0.920 ± 0.017 | 0.964 ± 0.006 | 0.98× |
| Palette Thief 0.1 (pairing by lightness rank) | 7.8 ± 0.9 | 0.920 ± 0.017 | 0.980 ± 0.003 | 0.99× |
| Reinhard colour transfer | 5.2 ± 0.4 | 0.854 ± 0.025 | 0.979 ± 0.008 | 0.99× |
| Reinhard at 50% | 8.6 ± 0.6 | 0.945 ± 0.016 | 0.994 ± 0.003 | 0.99× |
| Lab histogram matching | 2.9 ± 0.2 | 0.737 ± 0.034 | 0.796 ± 0.031 | 1.24× |
| Lab histogram matching at 50% | 7.7 ± 0.6 | 0.901 ± 0.019 | 0.938 ± 0.012 | 1.06× |
| Monge-Kantorovich linear (Pitié 2007) | 4.6 ± 0.4 | 0.844 ± 0.026 | 0.971 ± 0.008 | 1.02× |
| Monge-Kantorovich linear at 50% | 8.3 ± 0.6 | 0.941 ± 0.016 | 0.991 ± 0.003 | 1.00× |
| Iterative distribution transfer (Pitié 2005) | 0.6 ± 0.2 | 0.624 ± 0.034 | 0.689 ± 0.036 | 1.42× |
| Iterative distribution transfer at 50% | 7.0 ± 0.6 | 0.841 ± 0.021 | 0.899 ± 0.014 | 1.12× |
| Palette-based recolouring (Chang 2015) | 8.7 ± 0.8 | 0.883 ± 0.018 | 0.920 ± 0.012 | 1.09× |
| Palette-based recolouring at 50% | 10.6 ± 0.9 | 0.959 ± 0.010 | 0.978 ± 0.005 | 1.02× |
<!-- /photos:recolouring-dev -->

Palette Thief's line is above and to the left of the others: at any amount of structure kept, its colours are closer to the source's. At its default it keeps about as much structure as Reinhard or Monge-Kantorovich at 50% (SSIM 0.936 against 0.941 and 0.936) and is 27–30% closer to the source (6.0 against 8.6 and 8.2). That is a trade, not a clean sweep: against Reinhard at 50% the default's structure and edges are significantly, if slightly, lower (median −0.003 SSIM, r = −0.43 and −0.60), while its colour distance is better on 867 of 900 pairs (r = +0.99). Against Monge-Kantorovich at 50% structure is level (p = 0.53) and edges slightly lower (r = −0.19). Following lightness fully, Palette Thief keeps about as much structure as those two at full strength (0.829 against 0.828–0.842) and gets clearly closer (3.6 against 4.3 and 5.1). The default beats 0.1's transfer on every score at once (r between +0.45 and +0.70). Chang et al.'s method changes less than the others (its palette edit moves the target's own colours), and on these scores Palette Thief's default is both closer to the source and keeps more structure than Chang's at full strength, as is Palette Thief at strength 0.5 against Chang's at 50%. Histogram matching and iterative distribution transfer get closest to the source's colours, because they reshape the whole colour distribution, but they lose the most structure and edges and add 21–45% more grain. The price is speed: about 0.7 s per photo in this run, against 0.15–0.3 s for the linear methods, 0.4 s for Chang's and 1.6 s for iterative distribution transfer.

**Which parts matter (ablation).** Switching off one part of the default at a time, on the same 900 test pairs; each cell is the change from the default with its 95% interval, and (n.s.) marks a change within its interval:

<!-- photos:ablation -->
| Change from the default | Colour distance ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |
| --- | --- | --- | --- | --- |
| optimal transport → pairing by lightness rank | +2.51 ± 0.15 | +0.030 ± 0.003 | +0.006 ± 0.001 | +0.05× ± 0.01 |
| exact transport → Sinkhorn (match="sinkhorn") | +0.10 ± 0.01 | +0.001 ± 0.000 | +0.001 ± 0.000 | -0.00× ± 0.00 |
| global → spatially aware (spatial=1) | -0.11 ± 0.07 | +0.002 ± 0.001 | -0.002 ± 0.000 | +0.05× ± 0.00 |
| guided-filter smoothing → none | -0.21 ± 0.02 | -0.018 ± 0.001 | -0.025 ± 0.001 | +0.03× ± 0.00 |
| gamut mapping → clipping | -0.02 ± 0.02 (n.s.) | -0.000 ± 0.000 (n.s.) | -0.000 ± 0.000 | -0.00× ± 0.00 |
| lightness 0.5 → 1 (follow the palette fully) | -2.40 ± 0.14 | -0.108 ± 0.006 | -0.043 ± 0.003 | -0.05× ± 0.01 |
| lightness 0.5 → 0 (keep the target's) | +3.49 ± 0.18 | +0.063 ± 0.006 | +0.011 ± 0.001 | +0.05× ± 0.01 |
<!-- /photos:ablation -->

Optimal transport is the biggest single gain: pairing clusters by lightness rank instead puts the result 2.51 further from the source's colours, while keeping only slightly more structure. Sinkhorn transport is a hair softer than exact transport (0.10 further from the source, 0.001 more SSIM: statistically clear on 900 pairs, too small to see). Spatially aware transfer at `spatial=1` gets slightly closer to the source (−0.11) and keeps grain at the original level (1.01× against 0.95×), at a small cost in edges and with about three times the memory. Smoothing costs a little colour distance but keeps edges and avoids speckle. Gamut mapping barely moves whole-picture scores, because it only touches the few pixels a screen can't show; its effect is measured on those pixels below. The lightness setting is the main dial between closeness and structure.

### Where others win

<!-- photos:where-others-win -->
**Other methods, overall** (test split): each method that is significantly better than Palette Thief's default on at least one score, the scores where it is significantly worse, and the photos or pairs where its advantage is largest (r < 0 favours the other method).

| Method | Significantly better than Palette Thief on (r) | Significantly worse on (r) | Where its advantage is largest |
| --- | --- | --- | --- |
| Reinhard colour transfer | Colour distance to the source (-0.42) | Structure kept (SSIM) (+0.99); Edges kept (+0.26); Grain change (+0.91) | Colour distance to the source: [Monografie de la Cathedrale…](https://commons.wikimedia.org/wiki/File:Monografie_de_la_Cathedrale_de_Chartres_-_Atlas_-_Vitrail_del_arbre_de_Jess%C3%A9_Feuille_A_Facade_Occidentale_-_Lithographie_deux_teiintes.jpg) ← [Presidente Rojas Paúl (1890…](https://commons.wikimedia.org/wiki/File:Presidente_Rojas_Pa%C3%BAl_(1890)_by_Cristobal_Rojas.jpg); [Chartres - cathédrale - ND …](https://commons.wikimedia.org/wiki/File:Chartres_-_cath%C3%A9drale_-_ND_de_la_belle_verri%C3%A8re.JPG) ← [1580 Lucas Janszoon Waghena…](https://commons.wikimedia.org/wiki/File:1580_Lucas_Janszoon_Waghenaer_Carte_de_l%27ouest_de_la_bretagne.jpg) |
| Reinhard at 50% | Structure kept (SSIM) (-0.43); Edges kept (-0.60) | Colour distance to the source (+0.99); Grain change (+0.27) | Edges kept: [Nürnberg St. Lorenz Dreikön…](https://commons.wikimedia.org/wiki/File:N%C3%BCrnberg_St._Lorenz_Dreik%C3%B6nigsaltar_Kindermord_01.jpg) ← [Disney World, Orlando Flori…](https://commons.wikimedia.org/wiki/File:Disney_World,_Orlando_Florida.jpg); [Thiodina sylvana female 03](https://commons.wikimedia.org/wiki/File:Thiodina_sylvana_female_03.jpg) ← [Mulata quitandeira by Anton…](https://commons.wikimedia.org/wiki/File:Mulata_quitandeira_by_Antonio_Ferrigno_1893.jpg) |
| Lab histogram matching | Colour distance to the source (-0.91) | Structure kept (SSIM) (+1.00); Edges kept (+1.00); Grain change (+0.82) | Colour distance to the source: [Basilique Saint-Sauveur - i…](https://commons.wikimedia.org/wiki/File:Basilique_Saint-Sauveur_-_int%C3%A9rieur_-_vitrail_(2).jpg) ← [Iran saffron threads](https://commons.wikimedia.org/wiki/File:Iran_saffron_threads.jpg); [Chartres - cathédrale - ND …](https://commons.wikimedia.org/wiki/File:Chartres_-_cath%C3%A9drale_-_ND_de_la_belle_verri%C3%A8re.JPG) ← [1580 Lucas Janszoon Waghena…](https://commons.wikimedia.org/wiki/File:1580_Lucas_Janszoon_Waghenaer_Carte_de_l%27ouest_de_la_bretagne.jpg) |
| Monge-Kantorovich linear (Pitié 2007) | Colour distance to the source (-0.84) | Structure kept (SSIM) (+0.99); Edges kept (+0.76); Grain change (+0.89) | Colour distance to the source: [Monografie de la Cathedrale…](https://commons.wikimedia.org/wiki/File:Monografie_de_la_Cathedrale_de_Chartres_-_Atlas_-_Vitrail_del_arbre_de_Jess%C3%A9_Feuille_A_Facade_Occidentale_-_Lithographie_deux_teiintes.jpg) ← [Presidente Rojas Paúl (1890…](https://commons.wikimedia.org/wiki/File:Presidente_Rojas_Pa%C3%BAl_(1890)_by_Cristobal_Rojas.jpg); [Chartres - cathédrale - ND …](https://commons.wikimedia.org/wiki/File:Chartres_-_cath%C3%A9drale_-_ND_de_la_belle_verri%C3%A8re.JPG) ← [1580 Lucas Janszoon Waghena…](https://commons.wikimedia.org/wiki/File:1580_Lucas_Janszoon_Waghenaer_Carte_de_l%27ouest_de_la_bretagne.jpg) |
| Monge-Kantorovich linear at 50% | Edges kept (-0.19) | Colour distance to the source (+0.97); Grain change (+0.25) | Edges kept: [Nürnberg St. Lorenz Dreikön…](https://commons.wikimedia.org/wiki/File:N%C3%BCrnberg_St._Lorenz_Dreik%C3%B6nigsaltar_Kindermord_01.jpg) ← [Disney World, Orlando Flori…](https://commons.wikimedia.org/wiki/File:Disney_World,_Orlando_Florida.jpg); [Thiodina sylvana female 03](https://commons.wikimedia.org/wiki/File:Thiodina_sylvana_female_03.jpg) ← [Mulata quitandeira by Anton…](https://commons.wikimedia.org/wiki/File:Mulata_quitandeira_by_Antonio_Ferrigno_1893.jpg) |
| Iterative distribution transfer (Pitié 2005) | Colour distance to the source (-0.97) | Structure kept (SSIM) (+1.00); Edges kept (+1.00); Grain change (+0.82) | Colour distance to the source: [Basilique Saint-Sauveur - i…](https://commons.wikimedia.org/wiki/File:Basilique_Saint-Sauveur_-_int%C3%A9rieur_-_vitrail_(2).jpg) ← [Iran saffron threads](https://commons.wikimedia.org/wiki/File:Iran_saffron_threads.jpg); [Fiery Skipper](https://commons.wikimedia.org/wiki/File:Fiery_Skipper.jpg) ← [Heiligenkreuz Kreuzgang Gla…](https://commons.wikimedia.org/wiki/File:Heiligenkreuz_Kreuzgang_Glasfenster_Rund_V.jpg) |
| Palette-based recolouring at 50% | Structure kept (SSIM) (-0.46); Grain change (-0.27) | Colour distance to the source (+1.00); Edges kept (+0.64) | Structure kept (SSIM): [Throne Charles III of Spain](https://commons.wikimedia.org/wiki/File:Throne_Charles_III_of_Spain.jpg) ← [Beckum 2 Mark 1918](https://commons.wikimedia.org/wiki/File:Beckum_2_Mark_1918.jpg); [Detail armure parade duc de…](https://commons.wikimedia.org/wiki/File:Detail_armure_parade_duc_de_Parme_et_Plaisance_Vienne.jpg) ← [Trent Buses (101 - YCH 890M…](https://commons.wikimedia.org/wiki/File:Trent_Buses_(101_-_YCH_890M)_-_10_August_2025.jpg) |
| Palette Thief, Sinkhorn transport | Structure kept (SSIM) (-0.45); Edges kept (-0.62) | Colour distance to the source (+0.65) | Edges kept: [Aurelia-aurita-3](https://commons.wikimedia.org/wiki/File:Aurelia-aurita-3.jpg) ← [Zwafelkop (Hypholoma), 22-1…](https://commons.wikimedia.org/wiki/File:Zwafelkop_(Hypholoma),_22-11-2023._(d.j.b).jpg); [Thiodina sylvana female 03](https://commons.wikimedia.org/wiki/File:Thiodina_sylvana_female_03.jpg) ← [Mulata quitandeira by Anton…](https://commons.wikimedia.org/wiki/File:Mulata_quitandeira_by_Antonio_Ferrigno_1893.jpg) |
| Palette Thief, spatial 1 | Colour distance to the source (-0.18); Grain change (-0.54) | Edges kept (+0.33) | Grain change: [Lever du 16 Juillet 2025](https://commons.wikimedia.org/wiki/File:Lever_du_16_Juillet_2025.jpg) ← [Botanischer Garten Hauptgeb…](https://commons.wikimedia.org/wiki/File:Botanischer_Garten_Hauptgeb%C3%A4ude3.jpg); [Meiningen Notgeld 50 Pfg](https://commons.wikimedia.org/wiki/File:Meiningen_Notgeld_50_Pfg.jpg) ← [Qantas b747-400 vh-ojp arp](https://commons.wikimedia.org/wiki/File:Qantas_b747-400_vh-ojp_arp.jpg) |

**By kind of photo** (test split; thirds of each measured statistic; Holm-corrected over all 1224 subgroup comparisons of the published methods and of Sinkhorn and spatial transfer): where a method is significantly better than Palette Thief *only* within a subgroup, that is, not significantly better overall on that score.

| Method | Score | Where | Items | Median difference [95% CI] | r | p (Holm) | Examples where it does best |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Palette Thief, spatial 1 | Structure kept (SSIM) | target contrast ≥ 24.3 | 300 | -0.007 [-0.010, -0.005] | -0.49 | 1e-10 | [Immaculate Conception of th…](https://commons.wikimedia.org/wiki/File:Immaculate_Conception_of_the_Venerable_Ones_cleaned_up.jpg) ← [Amazonian Indians Worshipin…](https://commons.wikimedia.org/wiki/File:Amazonian_Indians_Worshiping_the_Sun_God_by_Fran%C3%A7ois_Auguste_Biard.jpg); [Neustadt Marianen 1922](https://commons.wikimedia.org/wiki/File:Neustadt_Marianen_1922.jpg) ← [Girl singing at a concert a…](https://commons.wikimedia.org/wiki/File:Girl_singing_at_a_concert_at_school_Russia_2021.jpg) |
| Monge-Kantorovich linear at 50% | Structure kept (SSIM) | target contrast ≥ 24.3 | 300 | -0.003 [-0.005, -0.002] | -0.41 | 2e-7 | [Thiodina sylvana female 03](https://commons.wikimedia.org/wiki/File:Thiodina_sylvana_female_03.jpg) ← [Mulata quitandeira by Anton…](https://commons.wikimedia.org/wiki/File:Mulata_quitandeira_by_Antonio_Ferrigno_1893.jpg); [Immaculate Conception of th…](https://commons.wikimedia.org/wiki/File:Immaculate_Conception_of_the_Venerable_Ones_cleaned_up.jpg) ← [Amazonian Indians Worshipin…](https://commons.wikimedia.org/wiki/File:Amazonian_Indians_Worshiping_the_Sun_God_by_Fran%C3%A7ois_Auguste_Biard.jpg) |
| Iterative distribution transfer at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.025 [-0.032, -0.018] | -0.35 | 5e-5 | [Basilique Saint-Sauveur - i…](https://commons.wikimedia.org/wiki/File:Basilique_Saint-Sauveur_-_int%C3%A9rieur_-_vitrail_(2).jpg) ← [Iran saffron threads](https://commons.wikimedia.org/wiki/File:Iran_saffron_threads.jpg); [Jean Pierre Théodore, baron…](https://commons.wikimedia.org/wiki/File:Jean_Pierre_Th%C3%A9odore,_baron_de_Wacquant-Geozelles_(1754-1844)_mus%C3%A9e_l%C3%A9gion_d%27honneur.jpg) ← [Klee - Der Wilde Mann PA291…](https://commons.wikimedia.org/wiki/File:Klee_-_Der_Wilde_Mann_PA291165.jpg) |
| Palette Thief, spatial 1 | Structure kept (SSIM) | target lightness < 46.2 | 300 | -0.005 [-0.007, -0.004] | -0.34 | 8e-5 | [Immaculate Conception of th…](https://commons.wikimedia.org/wiki/File:Immaculate_Conception_of_the_Venerable_Ones_cleaned_up.jpg) ← [Amazonian Indians Worshipin…](https://commons.wikimedia.org/wiki/File:Amazonian_Indians_Worshiping_the_Sun_God_by_Fran%C3%A7ois_Auguste_Biard.jpg); [Neustadt Marianen 1922](https://commons.wikimedia.org/wiki/File:Neustadt_Marianen_1922.jpg) ← [Girl singing at a concert a…](https://commons.wikimedia.org/wiki/File:Girl_singing_at_a_concert_at_school_Russia_2021.jpg) |
| Lab histogram matching at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.015 [-0.019, -0.010] | -0.34 | 9e-5 | [Neustadt Marianen 1922](https://commons.wikimedia.org/wiki/File:Neustadt_Marianen_1922.jpg) ← [Girl singing at a concert a…](https://commons.wikimedia.org/wiki/File:Girl_singing_at_a_concert_at_school_Russia_2021.jpg); [Chatillon-sur-Seine Saint-N…](https://commons.wikimedia.org/wiki/File:Chatillon-sur-Seine_Saint-Nicolas_vitrail_Arbre_Jesse_detail.jpg) ← [Lavoisier Hôtel de Ville Pa…](https://commons.wikimedia.org/wiki/File:Lavoisier_H%C3%B4tel_de_Ville_Paris.jpg) |
| Monge-Kantorovich linear at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.011 [-0.018, -0.006] | -0.27 | 0.009 | [Jean Pierre Théodore, baron…](https://commons.wikimedia.org/wiki/File:Jean_Pierre_Th%C3%A9odore,_baron_de_Wacquant-Geozelles_(1754-1844)_mus%C3%A9e_l%C3%A9gion_d%27honneur.jpg) ← [Klee - Der Wilde Mann PA291…](https://commons.wikimedia.org/wiki/File:Klee_-_Der_Wilde_Mann_PA291165.jpg); [IPhone 17 launch at Apple T…](https://commons.wikimedia.org/wiki/File:IPhone_17_launch_at_Apple_TRX_Malaysia_10.jpg) ← [St Marys RC Church The Hidd…](https://commons.wikimedia.org/wiki/File:St_Marys_RC_Church_The_Hidden_Gem.jpg) |
| Reinhard colour transfer | Edges kept | target contrast ≥ 24.3 | 300 | -0.002 [-0.002, -0.001] | -0.25 | 0.027 | [Thiodina sylvana female 03](https://commons.wikimedia.org/wiki/File:Thiodina_sylvana_female_03.jpg) ← [Mulata quitandeira by Anton…](https://commons.wikimedia.org/wiki/File:Mulata_quitandeira_by_Antonio_Ferrigno_1893.jpg); [1944 Lincoln Wheat Cent](https://commons.wikimedia.org/wiki/File:1944_Lincoln_Wheat_Cent.jpg) ← [Neptunbrunnen Bayreuth](https://commons.wikimedia.org/wiki/File:Neptunbrunnen_Bayreuth.jpg) |

**Where Palette Thief's lead is smallest**: for each score on which Palette Thief beats a published method overall, the subgroup where the lead shrinks most (lowest r; a negative r means it reverses there), sorted by how much it shrinks.

| Method | Score | Where | Items | Median difference [95% CI] | r there | r overall | p (Holm) | Examples where it does best |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Iterative distribution transfer at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.025 [-0.032, -0.018] | -0.35 | +0.41 | 5e-5 | [Basilique Saint-Sauveur - i…](https://commons.wikimedia.org/wiki/File:Basilique_Saint-Sauveur_-_int%C3%A9rieur_-_vitrail_(2).jpg) ← [Iran saffron threads](https://commons.wikimedia.org/wiki/File:Iran_saffron_threads.jpg); [Jean Pierre Théodore, baron…](https://commons.wikimedia.org/wiki/File:Jean_Pierre_Th%C3%A9odore,_baron_de_Wacquant-Geozelles_(1754-1844)_mus%C3%A9e_l%C3%A9gion_d%27honneur.jpg) ← [Klee - Der Wilde Mann PA291…](https://commons.wikimedia.org/wiki/File:Klee_-_Der_Wilde_Mann_PA291165.jpg) |
| Lab histogram matching at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.015 [-0.019, -0.010] | -0.34 | +0.35 | 9e-5 | [Neustadt Marianen 1922](https://commons.wikimedia.org/wiki/File:Neustadt_Marianen_1922.jpg) ← [Girl singing at a concert a…](https://commons.wikimedia.org/wiki/File:Girl_singing_at_a_concert_at_school_Russia_2021.jpg); [Chatillon-sur-Seine Saint-N…](https://commons.wikimedia.org/wiki/File:Chatillon-sur-Seine_Saint-Nicolas_vitrail_Arbre_Jesse_detail.jpg) ← [Lavoisier Hôtel de Ville Pa…](https://commons.wikimedia.org/wiki/File:Lavoisier_H%C3%B4tel_de_Ville_Paris.jpg) |
| Monge-Kantorovich linear at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.011 [-0.018, -0.006] | -0.27 | +0.25 | 0.009 | [Jean Pierre Théodore, baron…](https://commons.wikimedia.org/wiki/File:Jean_Pierre_Th%C3%A9odore,_baron_de_Wacquant-Geozelles_(1754-1844)_mus%C3%A9e_l%C3%A9gion_d%27honneur.jpg) ← [Klee - Der Wilde Mann PA291…](https://commons.wikimedia.org/wiki/File:Klee_-_Der_Wilde_Mann_PA291165.jpg); [IPhone 17 launch at Apple T…](https://commons.wikimedia.org/wiki/File:IPhone_17_launch_at_Apple_TRX_Malaysia_10.jpg) ← [St Marys RC Church The Hidd…](https://commons.wikimedia.org/wiki/File:St_Marys_RC_Church_The_Hidden_Gem.jpg) |
| Reinhard colour transfer | Edges kept | target contrast ≥ 24.3 | 300 | -0.002 [-0.002, -0.001] | -0.25 | +0.26 | 0.027 | [Thiodina sylvana female 03](https://commons.wikimedia.org/wiki/File:Thiodina_sylvana_female_03.jpg) ← [Mulata quitandeira by Anton…](https://commons.wikimedia.org/wiki/File:Mulata_quitandeira_by_Antonio_Ferrigno_1893.jpg); [1944 Lincoln Wheat Cent](https://commons.wikimedia.org/wiki/File:1944_Lincoln_Wheat_Cent.jpg) ← [Neptunbrunnen Bayreuth](https://commons.wikimedia.org/wiki/File:Neptunbrunnen_Bayreuth.jpg) |
| Palette-based recolouring (Chang 2015) | Grain change | target contrast ≥ 24.3 | 300 | -0.003 [-0.019, +0.019] | +0.01 | +0.43 | 1.000 | [Monografie de la Cathedrale…](https://commons.wikimedia.org/wiki/File:Monografie_de_la_Cathedrale_de_Chartres_-_Atlas_-_Vitrail_del_arbre_de_Jess%C3%A9_Feuille_A_Facade_Occidentale_-_Lithographie_deux_teiintes.jpg) ← [Presidente Rojas Paúl (1890…](https://commons.wikimedia.org/wiki/File:Presidente_Rojas_Pa%C3%BAl_(1890)_by_Cristobal_Rojas.jpg); [Dome Cappella Chigi from in…](https://commons.wikimedia.org/wiki/File:Dome_Cappella_Chigi_from_inside,_Santa_Maria_del_Popolo,_Rome,_Italy.jpg) ← [Paris 6e - Jardin du Luxemb…](https://commons.wikimedia.org/wiki/File:Paris_6e_-_Jardin_du_Luxembourg_-_L%27Acteur_grec_(Charles-Arthur_Bourgeois)_02.jpg) |
| Iterative distribution transfer at 50% | Colour distance to the source | target colourfulness < 35.9 | 300 | +0.08 [-0.08, +0.27] | +0.17 | +0.56 | 1.000 | [Gewerbeverein Koenigreich H…](https://commons.wikimedia.org/wiki/File:Gewerbeverein_Koenigreich_Hannover_Direktion_1846_Wachssiegel.jpg) ← [Twisted Tea Raspberry, Cana…](https://commons.wikimedia.org/wiki/File:Twisted_Tea_Raspberry,_Canada_(French_side),_2026-02-13.jpg); [Don Quijote de la Mancha en…](https://commons.wikimedia.org/wiki/File:Don_Quijote_de_la_Mancha_en_el_Teatro_Teresa_Carre%C3%B1o,_Caracas,_Venezuela_3.jpg) ← [Castle in Malbork, stained-…](https://commons.wikimedia.org/wiki/File:Castle_in_Malbork,_stained-glass_window_in_the_church02.jpg) |
| Reinhard at 50% | Grain change | target contrast ≥ 24.3 | 300 | -0.006 [-0.011, +0.000] | -0.11 | +0.27 | 1.000 | [Jean Pierre Théodore, baron…](https://commons.wikimedia.org/wiki/File:Jean_Pierre_Th%C3%A9odore,_baron_de_Wacquant-Geozelles_(1754-1844)_mus%C3%A9e_l%C3%A9gion_d%27honneur.jpg) ← [Klee - Der Wilde Mann PA291…](https://commons.wikimedia.org/wiki/File:Klee_-_Der_Wilde_Mann_PA291165.jpg); [Case à la chefferie de Bana](https://commons.wikimedia.org/wiki/File:Case_%C3%A0_la_chefferie_de_Bana.jpg) ← [Ironworks gate Petit Palais](https://commons.wikimedia.org/wiki/File:Ironworks_gate_Petit_Palais.jpg) |
| Iterative distribution transfer (Pitié 2005) | Grain change | target contrast ≥ 24.3 | 300 | +0.059 [+0.029, +0.082] | +0.48 | +0.82 | 1e-10 | [Fritz Quant Römerbrücke](https://commons.wikimedia.org/wiki/File:Fritz_Quant_R%C3%B6merbr%C3%BCcke.jpg) ← [Herakles the Archer - MET -…](https://commons.wikimedia.org/wiki/File:Herakles_the_Archer_-_MET_-_24.232.jpg); [Berlin-Straßenbahn Hallesch…](https://commons.wikimedia.org/wiki/File:Berlin-Stra%C3%9Fenbahn_Hallesches_Tor.jpg) ← [LAX Theme Building and moon…](https://commons.wikimedia.org/wiki/File:LAX_Theme_Building_and_moon_from_northwest_2016-07-21.jpg) |
| Lab histogram matching at 50% | Colour distance to the source | target colourfulness < 35.9 | 300 | +0.54 [+0.39, +0.73] | +0.54 | +0.82 | 1e-13 | [Gewerbeverein Koenigreich H…](https://commons.wikimedia.org/wiki/File:Gewerbeverein_Koenigreich_Hannover_Direktion_1846_Wachssiegel.jpg) ← [Twisted Tea Raspberry, Cana…](https://commons.wikimedia.org/wiki/File:Twisted_Tea_Raspberry,_Canada_(French_side),_2026-02-13.jpg); [L'Aurore Philippe Magnier L…](https://commons.wikimedia.org/wiki/File:L%27Aurore_Philippe_Magnier_Louvre_MR3243.JPG) ← [Kolomenskoe2015TAE 07 Playe…](https://commons.wikimedia.org/wiki/File:Kolomenskoe2015TAE_07_Players.jpg) |
| Monge-Kantorovich linear (Pitié 2007) | Edges kept | colour distance between the two photos < 10.7 | 300 | +0.002 [+0.001, +0.004] | +0.49 | +0.76 | 1e-10 | [John Constable - View of De…](https://commons.wikimedia.org/wiki/File:John_Constable_-_View_of_Dedham_Vale_from_East_Bergholt.jpg) ← [Gustave Duchesne handwritte…](https://commons.wikimedia.org/wiki/File:Gustave_Duchesne_handwritten_filiation_by_daughter_Valentine_Manchon_Duchesne_around_1887.jpg); [Montecito Heights from Pasa…](https://commons.wikimedia.org/wiki/File:Montecito_Heights_from_Pasadena_Ave._2015-04-12.jpg) ← [Östra Broby kyrka-3](https://commons.wikimedia.org/wiki/File:%C3%96stra_Broby_kyrka-3.jpg) |
| Lab histogram matching | Grain change | target contrast ≥ 24.3 | 300 | +0.062 [+0.040, +0.089] | +0.60 | +0.82 | 2e-16 | [Basilique Saint-Sauveur - i…](https://commons.wikimedia.org/wiki/File:Basilique_Saint-Sauveur_-_int%C3%A9rieur_-_vitrail_(2).jpg) ← [Iran saffron threads](https://commons.wikimedia.org/wiki/File:Iran_saffron_threads.jpg); [Neustadt Marianen 1922](https://commons.wikimedia.org/wiki/File:Neustadt_Marianen_1922.jpg) ← [Girl singing at a concert a…](https://commons.wikimedia.org/wiki/File:Girl_singing_at_a_concert_at_school_Russia_2021.jpg) |
| Palette-based recolouring (Chang 2015) | Structure kept (SSIM) | target lightness < 46.2 | 300 | +0.048 [+0.037, +0.057] | +0.59 | +0.80 | 3e-16 | [Throne Charles III of Spain](https://commons.wikimedia.org/wiki/File:Throne_Charles_III_of_Spain.jpg) ← [Beckum 2 Mark 1918](https://commons.wikimedia.org/wiki/File:Beckum_2_Mark_1918.jpg); [Detail armure parade duc de…](https://commons.wikimedia.org/wiki/File:Detail_armure_parade_duc_de_Parme_et_Plaisance_Vienne.jpg) ← [Trent Buses (101 - YCH 890M…](https://commons.wikimedia.org/wiki/File:Trent_Buses_(101_-_YCH_890M)_-_10_August_2025.jpg) |

**Palette Thief's own settings** that beat the default on some score: these are the trade-offs the options exist for.

| Method | Significantly better than Palette Thief on (r) | Significantly worse on (r) | Where its advantage is largest |
| --- | --- | --- | --- |
| Palette Thief, vivid 0.5 | Vivid-colour error, 6 colours (-1.00) | Palette error, 6 colours (+0.90); Palette error, 10 colours (+0.94) | Vivid-colour error, 6 colours: [Madonna and Child and Two Angels (Botti…](https://commons.wikimedia.org/wiki/File:Madonna_and_Child_and_Two_Angels_(Botticelli).jpg) |
| Palette Thief, vivid 1 | Vivid-colour error, 6 colours (-1.00) | Palette error, 6 colours (+0.99); Palette error, 10 colours (+1.00) | Vivid-colour error, 6 colours: [Madonna and Child and Two Angels (Botti…](https://commons.wikimedia.org/wiki/File:Madonna_and_Child_and_Two_Angels_(Botticelli).jpg) |
| Palette Thief, lightness followed fully | Colour distance to the source (-0.99) | Structure kept (SSIM) (+1.00); Edges kept (+1.00); Grain change (+1.00) | Colour distance to the source: [Monografie de la Cathedrale…](https://commons.wikimedia.org/wiki/File:Monografie_de_la_Cathedrale_de_Chartres_-_Atlas_-_Vitrail_del_arbre_de_Jess%C3%A9_Feuille_A_Facade_Occidentale_-_Lithographie_deux_teiintes.jpg) ← [Presidente Rojas Paúl (1890…](https://commons.wikimedia.org/wiki/File:Presidente_Rojas_Pa%C3%BAl_(1890)_by_Cristobal_Rojas.jpg) |
| Palette Thief, lightness kept | Structure kept (SSIM) (-1.00); Edges kept (-1.00); Grain change (-1.00) | Colour distance to the source (+1.00) | Structure kept (SSIM): [Throne Charles III of Spain](https://commons.wikimedia.org/wiki/File:Throne_Charles_III_of_Spain.jpg) ← [Beckum 2 Mark 1918](https://commons.wikimedia.org/wiki/File:Beckum_2_Mark_1918.jpg) |
| Palette Thief at strength 0.5 | Structure kept (SSIM) (-1.00); Edges kept (-1.00); Grain change (-1.00) | Colour distance to the source (+1.00) | Structure kept (SSIM): [15-07-05-Schloß-Caputh-Ralf…](https://commons.wikimedia.org/wiki/File:15-07-05-Schlo%C3%9F-Caputh-RalfR-N3S_1712.jpg) ← [Tounty, Lélouma 12](https://commons.wikimedia.org/wiki/File:Tounty,_L%C3%A9louma_12.jpg) |
| Palette Thief, not smoothed | Colour distance to the source (-0.97) | Structure kept (SSIM) (+1.00); Edges kept (+1.00); Grain change (+0.38) | Colour distance to the source: [Dortmund-Innenstadt-Nord Fe…](https://commons.wikimedia.org/wiki/File:Dortmund-Innenstadt-Nord_Feldherrnstr7.jpg) ← [Rosa Precious platinum](https://commons.wikimedia.org/wiki/File:Rosa_Precious_platinum.jpg) |
| Palette Thief, pairing by lightness rank | Structure kept (SSIM) (-0.87); Edges kept (-0.72); Grain change (-0.49) | Colour distance to the source (+0.98) | Structure kept (SSIM): [Masque eharo MHNT ETH AC NB9](https://commons.wikimedia.org/wiki/File:Masque_eharo_MHNT_ETH_AC_NB9.jpg) ← [Proclamação da República by…](https://commons.wikimedia.org/wiki/File:Proclama%C3%A7%C3%A3o_da_Rep%C3%BAblica_by_Benedito_Calixto_1893.jpg) |
<!-- /photos:where-others-win -->

**What this says.** Every published method that beats Palette Thief on a score does so by giving up another: histogram matching, iterative distribution transfer, Monge-Kantorovich and Reinhard at full strength get closer to the source's colours (r between −0.42 and −0.97) and lose clearly on structure and grain (r ≥ +0.82 on both); their 50% blends, and Chang's method at 50%, keep slightly more structure or edges (by 0.001–0.007 in SSIM or edge correlation, r −0.19 to −0.60) but are much further from the source (r ≥ +0.97). No published method was significantly better than the default on colour distance and structure at once, overall or in any subgroup (checked even without the multiple-testing correction).

The subgroup results point at one condition: **high-contrast targets** (the third of test photos with the widest spread of lightness, SD of L* ≥ 24). There Reinhard at full strength keeps edges slightly better, Monge-Kantorovich at 50% keeps structure slightly better, and the 50% blends of iterative distribution transfer, histogram matching and Monge-Kantorovich change grain less, all significantly after correction but by small amounts (≤ 0.007 SSIM, ≤ 0.025 in grain). The likely reason is the default's guided-filter smoothing, which in high-contrast photos softens some fine texture (the default's grain is 0.95× on average); `spatial=1` keeps grain at 1.0× and is also better there on structure, as it is in darker photos (mean L* < 46). Elsewhere the lead shrinks without reversing: on colour distance for low-colourfulness targets (against iterative distribution transfer at 50% it is no longer significant there; against histogram matching at 50% it drops from r = +0.82 to +0.54), and on edges for pairs whose colours are already close (against Monge-Kantorovich, +0.76 to +0.49). For palettes, no other method beats Palette Thief's default overall or in any subgroup; only its own `vivid` settings do, on vivid colours, which is what they are for.

These are formula scores, not judgements by people, and the 50% blends are a simple way of dialling the others down, not their authors' recommendation; see [benchmarks/photos.md](benchmarks/photos.md) for every comparison, including the development split.


**Colours a screen can't show.** Moving a picture's colours towards another's can ask for colours outside the sRGB gamut, such as a red more saturated than a screen can light. 0.1 clipped each RGB channel, which can turn the hue (an intense blue drifts towards purple) and shift lightness. Palette Thief now maps them the way CSS Color 4 specifies: keep the colour's lightness and hue in OKLCh and reduce only its chroma until it fits, stopping as soon as a plain clip would be within a just-noticeable difference. Measured on the out-of-gamut pixels of 100 repaints of development-split photos (`python benchmarks/gamut.py`; this table, automatic palette size and video below have not been rerun on the test split):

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

**Speed and memory**, on the CPU of a mid-range laptop (Ryzen 7 5825U), measured one call at a time after the quality scores had finished. Memory is the peak above the input image, including the result. The laptop was not otherwise idle during this run, so these times are 20–70% above earlier measurements on the same machine (for example 3.5 s for a 12-megapixel transfer); treat them as an upper end.

<!-- photos:speed -->
| Image | `palette` | `posterise` | `transfer` |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.09 s, 2 MiB | 0.06 s, 17 MiB | 0.38 s, 36 MiB |
| 1200 × 800 (1 MP) | 0.10 s, 2 MiB | 0.23 s, 29 MiB | 0.84 s, 69 MiB |
| 2400 × 1600 (4 MP) | 0.09 s, 2 MiB | 0.83 s, 117 MiB | 2.28 s, 158 MiB |
| 4200 × 2800 (12 MP) | 0.12 s, 2 MiB | 2.53 s, 359 MiB | 5.97 s, 376 MiB |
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
