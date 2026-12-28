Mean perceptual error after repainting each scene with its own k-colour palette (lower = closer to the original),
measured two ways: CIE76 (straight-line distance in Lab) and CIEDE2000 (closer to human judgement).
A difference of about 2.3 (CIE76) is the smallest most people can notice.

| Colours | RGB, CIE76 | Lab, CIE76 | RGB, CIEDE2000 | Lab, CIEDE2000 |
| --- | --- | --- | --- | --- |
| 4 | 7.88 | 7.42 | 5.26 | 5.13 |
| 6 | 6.49 | 5.65 | 4.30 | 3.83 |
| 8 | 5.86 | 5.01 | 3.89 | 3.34 |
| 12 | 4.77 | 4.38 | 3.19 | 2.91 |

k-means++ vs. random starting centres (6 colours, Lab, 20 seeds per scene):

| Start | Mean inertia | Worst inertia |
| --- | --- | --- |
| random | 1.266× best | 1.716× best |
| k-means++ | 1.099× best | 1.651× best |

Grain after transfer: fine detail in the result's lightness, as a multiple of the original's
(1.0 = texture kept as it was). Every scene repainted with every other scene's 6 colours:

| Transfer | Average | Worst |
| --- | --- | --- |
| shifts not smoothed (0.1.0) | 1.61× | 3.01× |
| with guided-filter smoothing | 0.96× | 1.26× |
