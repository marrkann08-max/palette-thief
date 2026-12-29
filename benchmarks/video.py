"""Does planning once (transfer_frames) stop a repainted clip from flickering?

    python benchmarks/video.py

Clips are made from 20 of the benchmark photos: a window pans across each photo by 4 pixels a
frame for 16 frames, with fresh sensor-like noise in every frame, as a camera would record. Each
clip is repainted in another photo's colours two ways: frame by frame with transfer (each frame
clustered on its own), and with transfer_frames (one plan for the whole clip). Because the pan is
known, the same point of the scene can be compared in neighbouring frames: the mean CIELAB
difference between them is the flicker. The input clip's own value (noise only) is the floor.
Writes the README block <!-- photos:video -->.
"""
from __future__ import annotations

import numpy as np
import photos
from photo_set import load_set

from palette_thief import palette, rgb_to_lab, transfer, transfer_frames

FRAMES, STEP, W, H, CLIPS = 16, 4, 320, 213, 20


def clip(img, rng):
    h, w = img.shape[:2]
    y = (h - H) // 2
    return [np.clip(img[y:y + H, i * STEP:i * STEP + W] + rng.normal(0, 0.01, (H, W, 3)), 0, 1) for i in range(FRAMES)]


def flicker(frames):
    """Mean Lab difference between the same scene point in consecutive frames."""
    labs = [rgb_to_lab(f) for f in frames]
    return float(np.mean([np.sqrt(((a[:, STEP:] - b[:, :-STEP]) ** 2).sum(-1)).mean() for a, b in zip(labs, labs[1:])]))


def ci(v, reps=2000):
    v = np.asarray(v)
    m = v[np.random.default_rng(1).integers(0, len(v), (reps, len(v)))].mean(1)
    lo, hi = np.percentile(m, [2.5, 97.5])
    return v.mean(), (hi - lo) / 2


def main():
    photos.SIDE = 512
    entries = load_set("dev")
    imgs = [photos.read(path) for _, path in entries]
    imgs = [im for im in imgs if im.shape[1] >= W + STEP * FRAMES and im.shape[0] >= H][:CLIPS * 2]
    rng = np.random.default_rng(0)
    res = {"input": [], "alone": [], "planned": []}
    for i in range(CLIPS):
        frames, source = clip(imgs[2 * i], rng), imgs[2 * i + 1]
        colours, shares = palette(source, 6)
        res["input"].append(flicker(frames))
        res["alone"].append(flicker([transfer(f, colours, source_shares=shares) for f in frames]))
        res["planned"].append(flicker(list(transfer_frames(frames, colours, source_shares=shares))))
        print(f"clip {i + 1}/{CLIPS}: {res['input'][-1]:.2f} {res['alone'][-1]:.2f} {res['planned'][-1]:.2f}", flush=True)
    rows = ["| Clip | Flicker, mean ΔE between frames ↓ |", "| --- | --- |"]
    for key, label in (("input", "Input (camera noise only)"), ("alone", "`transfer` on each frame"),
                       ("planned", "**`transfer_frames`, one plan**")):
        m, h = ci(res[key])
        rows.append(f"| {label} | {m:.2f} ± {h:.2f} |")
    excess = (np.array(res["alone"]) - np.array(res["input"])), (np.array(res["planned"]) - np.array(res["input"]))
    cut = 1 - excess[1].mean() / excess[0].mean()
    better = np.mean(np.array(res["planned"]) < np.array(res["alone"]))
    effect = ("brings flicker back down to the input clip's own level" if cut >= 0.95
              else f"removes {cut:.0%} of the flicker that repainting adds on top of the camera's own")
    rows += ["", f"{CLIPS} clips of {FRAMES} frames. One plan {effect}, and flickers less than frame-by-frame "
             f"repainting on {better:.0%} of clips."]
    photos.fill_readme({"video": rows})
    print("\n".join(rows))


if __name__ == "__main__":
    main()
