# Scaling

Written by `benchmarks/scaling.py`.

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
