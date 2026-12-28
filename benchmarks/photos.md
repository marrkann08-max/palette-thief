# Real photographs

Five photos from scikit-image v0.19.3, each at most 512 pixels across. Python 3.14.5, NumPy 2.5.5, Pillow 13.0.0, scikit-learn 1.10.0, colorthief 0.2.1, on Windows with an AMD Ryzen 7 5825U with Radeon Graphics.

| Photo | Size | Credit and licence |
| --- | --- | --- |
| astronaut | 512 × 512 | Eileen Collins, NASA; public domain |
| coffee | 512 × 341 | Rachel Michetti, courtesy of Pikolo Espresso Bar; CC0 |
| cat | 451 × 300 | Chelsea the cat, Stefan van der Walt; CC0 |
| rocket | 512 × 342 | DSCOVR launch, SpaceX; public domain |
| hubble | 512 × 446 | Hubble eXtreme Deep Field, NASA; public domain |

## Palettes

Each method's palette redraws the photo: every pixel takes its closest palette colour, judged by CIEDE2000, and the table gives the mean CIEDE2000 left over (lower is better; about 1 is the smallest difference people notice). Every method is scored the same way, so the comparison is of palettes alone. Time is the median of three runs per photo, summed over the five photos.

**6 colours**

| Method | astronaut | coffee | cat | rocket | hubble | Mean | Time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Palette Thief (k-means++ in Lab) | 7.15 | 5.31 | 4.98 | 4.76 | 2.64 | **4.97** | 0.41 s |
| Palette Thief, clustering in RGB | 7.02 | 5.51 | 4.98 | 4.98 | 2.64 | 5.03 | 0.36 s |
| scikit-learn KMeans in Lab | 7.52 | 5.40 | 4.96 | 4.75 | 2.64 | 5.05 | 0.07 s |
| scikit-learn KMeans in RGB | 7.02 | 5.36 | 4.98 | 4.96 | 2.66 | 5.00 | 0.06 s |
| Pillow median cut | 8.47 | 5.84 | 5.17 | 5.48 | 3.08 | 5.61 | 0.54 s |
| Pillow maximum coverage | 9.42 | 9.98 | 12.22 | 15.78 | 4.47 | 10.37 | 0.23 s |
| Pillow fast octree | 8.43 | 5.82 | 5.20 | 5.25 | 2.75 | 5.49 | 0.04 s |
| colorthief (modified median cut) | 8.37 | 7.66 | 6.36 | 6.54 | 2.88 | 6.36 | 1.78 s |

**10 colours**

| Method | astronaut | coffee | cat | rocket | hubble | Mean | Time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Palette Thief (k-means++ in Lab) | 5.50 | 3.87 | 4.11 | 3.66 | 2.13 | **3.85** | 0.55 s |
| Palette Thief, clustering in RGB | 5.53 | 3.98 | 4.06 | 3.64 | 2.44 | 3.93 | 0.53 s |
| scikit-learn KMeans in Lab | 5.74 | 3.84 | 4.11 | 3.55 | 2.39 | 3.93 | 0.09 s |
| scikit-learn KMeans in RGB | 5.71 | 3.97 | 4.12 | 3.50 | 2.38 | 3.93 | 0.06 s |
| Pillow median cut | 6.76 | 4.39 | 4.38 | 4.50 | 2.91 | 4.59 | 0.64 s |
| Pillow maximum coverage | 8.32 | 9.87 | 11.02 | 9.11 | 4.19 | 8.50 | 0.30 s |
| Pillow fast octree | 6.04 | 4.20 | 4.42 | 4.00 | 2.58 | 4.25 | 0.06 s |
| colorthief (modified median cut) | 7.16 | 6.01 | 4.98 | 4.95 | 2.59 | 5.14 | 4.79 s |

## Recolouring

Every photo repainted in every other photo's colours (20 pairs). Three things matter, and they pull against each other:

- **Colour distance to the source** (lower is better): how far the result's colours are from the source photo's, as the sliced Wasserstein distance between their Lab colour distributions.
- **Structure kept** (higher is better): SSIM between the result's lightness and the original's, in 7 × 7 windows. 1.0 means the shading and edges are untouched.
- **Grain**: fine detail in the result's lightness as a multiple of the original's (1.0 = unchanged).

| Method | Colour distance to source | Structure kept (SSIM) | Grain | Time per photo |
| --- | --- | --- | --- | --- |
| (target left as it is) | 21.1 | 1.000 | 1.00× | |
| Palette Thief transfer (smoothed) | 13.2 | 0.868 | 1.03× | 0.86 s |
| Palette Thief transfer, not smoothed | 13.2 | 0.833 | 1.15× | 0.29 s |
| Reinhard colour transfer | 5.3 | 0.586 | 1.03× | 0.20 s |
| Lab histogram matching | 2.4 | 0.488 | 1.68× | 0.39 s |

## Speed and memory

The astronaut photo resized to each size; one run each, 6 colours. Memory is the peak that Python's tracemalloc sees on top of the input image, so it includes the result (a 12 MP picture is 269 MiB as float64 RGB).

| Image | palette | posterise | transfer |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.08 s, 2 MiB | 0.12 s, 73 MiB | 0.42 s, 63 MiB |
| 1200 × 800 (1 MP) | 0.08 s, 2 MiB | 0.46 s, 85 MiB | 1.25 s, 89 MiB |
| 2400 × 1600 (4 MP) | 0.05 s, 2 MiB | 2.31 s, 117 MiB | 4.15 s, 159 MiB |
| 4200 × 2800 (12 MP) | 0.09 s, 2 MiB | 5.75 s, 359 MiB | 11.32 s, 339 MiB |
