r"""Video over time: finding scene cuts, one transfer plan per scene, and measuring flicker.

One plan for a whole video (``transfer_frames``) keeps colours steady, but a video that cuts from a beach to a
forest then gets a plan that is a compromise between them. Here the frames are split into scenes at their cuts
and each scene gets its own plan, made from its own frames' colours, so colours stay steady within a scene and
each scene is matched on its own terms.

**Cuts.** Each frame is shrunk to at most 64 pixels a side and described by a soft colour histogram in CIELAB:
8 x 8 x 8 bins over L in [0, 100] and a, b in [-80, 80], each pixel's weight shared between the 8 bins around it
by trilinear interpolation, so a colour drifting across a bin edge changes the histogram smoothly. Consecutive
frames are compared with the chi-square distance

.. math::

    d(h, h') = \tfrac12 \sum_i \frac{(h_i - h'_i)^2}{h_i + h'_i} \in [0, 1].

Within a shot, d stays near 0 (motion and grain barely change a colour histogram); at a cut it jumps towards 1.
The threshold adapts to the clip: frame t starts a new scene when :math:`d_t` is above an absolute floor (0.3)
and more than three times the median of the distances seen so far in the current scene (the last ten). A fade or
a slow camera move gives a run of similar, moderate distances, so it raises its own bar and is not cut into
pieces, while a hard cut in a calm scene stands out. (The adaptive rule follows the common practice of content-
aware detectors such as PySceneDetect's; histogram differences for shot boundaries go back to Zhang, Kankanhalli
and Smoliar 1993.) A fixed ``threshold`` can be given instead.

**Streaming.** ``plan_scenes`` reads the frames once: it detects cuts as frames arrive, keeps a pixel sample of
the current scene only, and makes the scene's plan as soon as the next cut shows the scene has ended. Applying
the plans is a second pass. Memory is bounded by one scene's sample (about 18,000 pixels), not the video length.

**Flicker.** ``temporal_flicker`` measures how much a repaint makes the still parts of a video change from frame
to frame: the mean output colour change, in CIELAB, at the pixels whose input colour did not change.
"""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterable

import numpy as np

from .core import TransferPlan, _check_plan_options, _plan_from_sample, _thumbnail, _Thumbnails, plan_transfer, sample_pixels
from .errors import InvalidImageError, InvalidOptionError

_BINS = 8
_LO = np.array([0.0, -80.0, -80.0])
_HI = np.array([100.0, 80.0, 80.0])
_CUT_FLOOR = 0.3      # no cut below this chi-square distance, however calm the scene
_CUT_RATIO = 3.0      # ... and a cut must be this many times the scene's typical distance so far
_CUT_WINDOW = 10      # the typical distance is the median of the scene's last this many
_SAMPLE = 6000        # pixels per plan, as plan_transfer


def _histogram(lab: np.ndarray, opaque: np.ndarray) -> np.ndarray:
    """Soft (trilinear) Lab histogram of a thumbnail's opaque pixels, normalised to sum to 1."""
    x = lab[opaque].astype(float)
    n = _BINS
    h = np.zeros(n ** 3)
    if not len(x):
        return h
    p = np.clip((x - _LO) / (_HI - _LO) * (n - 1), 0, n - 1)
    i0 = np.minimum(p.astype(int), n - 2)
    f = p - i0
    for corner in range(8):
        bits = [(corner >> axis) & 1 for axis in range(3)]
        idx = sum((i0[:, axis] + bits[axis]) * n ** (2 - axis) for axis in range(3))
        w = np.prod([f[:, axis] if bits[axis] else 1 - f[:, axis] for axis in range(3)], 0)
        h += np.bincount(idx, w, n ** 3)
    return h / h.sum()


def _chi_square(h1: np.ndarray, h2: np.ndarray) -> float:
    s = h1 + h2
    return float(0.5 * np.sum(np.divide((h1 - h2) ** 2, s, out=np.zeros_like(s), where=s > 0)))


class _CutDetector:
    """Feed frames one at a time; ``push`` says whether the frame starts a new scene."""

    def __init__(self, threshold: float | None = None, min_length: int = 1):
        if threshold is not None and not 0 < threshold <= 1:
            raise InvalidOptionError("threshold must be between 0 and 1 (a chi-square histogram distance), or None to adapt")
        if min_length < 1:
            raise InvalidOptionError("min_length must be at least 1 frame")
        self.threshold, self.min_length = threshold, min_length
        self.prev: np.ndarray | None = None
        self.history: list[float] = []
        self.length = 0

    def push(self, frame) -> bool:
        h = _histogram(*_thumbnail(frame))
        prev, self.prev = self.prev, h
        if prev is None:
            self.length = 1
            return False
        d = _chi_square(prev, h)
        if self.threshold is not None:
            cut = d > self.threshold
        else:
            typical = float(np.median(self.history[-_CUT_WINDOW:])) if self.history else 0.0
            cut = d > _CUT_FLOOR and d > _CUT_RATIO * typical
        if cut and self.length >= self.min_length:
            self.history, self.length = [], 1
            return True
        self.history.append(d)
        self.length += 1
        return False


def scene_cuts(frames: Iterable, threshold: float | None = None, min_length: int = 1) -> list[int]:
    """Where a sequence of frames cuts to a new scene: the index of each scene's first frame, after the first scene.

    ``frames`` can be a list or a one-pass iterator (``iter_frames``); only one frame's histogram is kept at a
    time. ``threshold`` (0 to 1) is a fixed chi-square distance between consecutive frames' colour histograms
    above which a frame starts a scene; ``None`` (the default) adapts it to the clip (see the module's notes).
    ``min_length`` ignores a cut less than that many frames after the last one, so a flash doesn't make a
    one-frame scene.
    """
    det = _CutDetector(threshold, min_length)
    return [i for i, frame in enumerate(frames) if det.push(frame)]


class _SceneSample:
    """A pixel sample of the frames of one scene, each frame counting equally, in bounded memory.

    Each frame contributes a random sample (``sample_pixels``, seeded by its index in the video). A prefix of a
    random sample is itself a random sample, so when the stored pixels pass twice the target, every frame's
    sample is cut to its share of the target and memory stays bounded however long the scene is.
    """

    def __init__(self, start: int, seed: int, spatial: bool):
        self.start, self.seed = start, seed
        self.parts: list[np.ndarray] = []
        self.thumbs: _Thumbnails | None = _Thumbnails() if spatial else None

    def add(self, index: int, frame) -> None:
        self.parts.append(sample_pixels(frame, _SAMPLE, self.seed + index))
        if self.thumbs is not None:
            self.thumbs.add(frame)
        if sum(len(p) for p in self.parts) > 2 * _SAMPLE:
            each = -(-_SAMPLE // len(self.parts))
            self.parts = [p[:each] for p in self.parts]

    def pixels(self) -> np.ndarray:
        if len(self.parts) == 1:
            return self.parts[0]
        each = -(-_SAMPLE // len(self.parts))
        rng = np.random.default_rng(self.seed + self.start)
        out = []
        for p in self.parts:
            p = p[:each]
            out.append(p[rng.integers(0, len(p), each)] if len(p) < each else p)   # small frames count equally too
        return np.concatenate(out)


_PLAN_DEFAULTS = {"k": None, "seed": 0, "strength": 1.0, "match": "transport", "lightness": 0.5, "spatial": 0.0,
                  "strictness": 1.0, "fraction": 0.8}


def plan_scenes(frames: Iterable, source_colours, source_shares=None, threshold: float | None = None, min_length: int = 1,
                **options) -> list[tuple[int, TransferPlan]]:
    """One transfer plan per scene of a sequence of frames, in one pass: ``[(first_frame, plan), ...]``.

    Cuts are found as in ``scene_cuts`` (``threshold``, ``min_length``); each scene's plan is made from its own
    frames' colours, every frame counting equally, as ``plan_transfer`` does for a whole sequence. ``options``
    are ``plan_transfer``'s (``k``, ``seed``, ``strength``, ``match``, ``lightness``, ``spatial``, ``strictness``,
    ``fraction``). ``frames`` can be a one-pass iterator: only the current scene's sample is kept.
    """
    unknown = set(options) - set(_PLAN_DEFAULTS)
    if unknown:
        raise TypeError(f"plan_scenes got unexpected options: {', '.join(sorted(unknown))}")
    opts = {**_PLAN_DEFAULTS, **options}
    _check_plan_options(opts["strength"], opts["match"], opts["lightness"], opts["spatial"], opts["strictness"], opts["fraction"])
    det = _CutDetector(threshold, min_length)
    plans: list[tuple[int, TransferPlan]] = []
    scene: _SceneSample | None = None

    def finish(s: _SceneSample) -> None:
        plan = _plan_from_sample(s.pixels(), s.thumbs, source_colours, opts["k"], opts["seed"], opts["strength"], source_shares,
                                 opts["match"], opts["lightness"], opts["spatial"], opts["strictness"], opts["fraction"])
        plans.append((s.start, plan))

    for i, frame in enumerate(frames):
        if det.push(frame) and scene is not None:
            finish(scene)
            scene = None
        if scene is None:
            scene = _SceneSample(i, opts["seed"], bool(opts["spatial"]))
        scene.add(i, frame)
    if scene is None:
        raise InvalidImageError("expected at least one picture")
    finish(scene)
    return plans


def _frame_plans(frames: Iterable, source_colours, source_shares=None, count: int | None = None, scenes: bool | float = False,
                 **options) -> Callable[[int], TransferPlan]:
    """The plan for each frame index: one for the whole sequence, or (``scenes``) one per scene.

    ``scenes`` is ``False``, ``True`` (cuts found with the adaptive threshold) or a number (a fixed threshold).
    """
    if scenes is False or scenes is None:
        plan = plan_transfer(frames, source_colours, source_shares=source_shares, count=count, **options)
        return lambda i: plan
    threshold = None if scenes is True else float(scenes)
    found = plan_scenes(frames, source_colours, source_shares=source_shares, threshold=threshold, **options)
    starts = [s for s, _ in found]
    return lambda i: found[bisect_right(starts, i) - 1][1]


def temporal_flicker(before: Iterable, after: Iterable, cuts: Iterable[int] = (), still: float = 1.0) -> float:
    r"""How much a repaint makes still parts of a video change from frame to frame: near 0 means steady.

    Flicker is a colour that changes in the output where nothing changed in the input. For consecutive frames
    :math:`x_t, x_{t+1}` (``before``) and :math:`y_t, y_{t+1}` (``after``), compared on thumbnails (at most 64
    pixels a side, so grain and small motion average out), the still pixels are those whose input colour moved
    by less than ``still`` (CIELAB distance; about 2.3 is just noticeable), and

    .. math::

        \mathrm{flicker} = \operatorname{mean}_t \; \operatorname{mean}_{p \,:\, \|x_{t+1}(p) - x_t(p)\| < \mathrm{still}}
            \; \|y_{t+1}(p) - y_t(p)\|,

    over consecutive pairs that have still pixels, leaving out pairs across a cut (``cuts``, as from
    ``scene_cuts``). A repaint that applies one fixed, smooth colour mapping moves still pixels by about as
    little as they moved (so it scores below about ``still`` times the mapping's steepness); one that repaints
    every frame afresh, with clusters that jump, scores higher. It is a stand-in, without motion estimation,
    for the flow-warped error used to measure video temporal consistency (Lai et al. 2018, "Learning blind
    video temporal consistency"). Both arguments can be one-pass iterators.
    """
    if not still > 0:
        raise InvalidOptionError("still must be a positive CIELAB distance")
    cut_set = set(cuts)
    scores = []
    prev_x = prev_y = None
    for t, (x, y) in enumerate(zip(before, after, strict=True)):
        tx, ty = _thumbnail(x), _thumbnail(y)
        if prev_x is not None and prev_y is not None and t not in cut_set:
            if tx[0].shape != prev_x[0].shape or ty[0].shape != tx[0].shape:
                raise InvalidImageError("temporal_flicker needs frames of one size, before and after")
            ok = prev_x[1] & tx[1] & prev_y[1] & ty[1]
            moved_x = np.linalg.norm(tx[0].astype(float) - prev_x[0], axis=-1)
            calm = ok & (moved_x < still)
            if calm.any():
                scores.append(float(np.linalg.norm(ty[0].astype(float) - prev_y[0], axis=-1)[calm].mean()))
        prev_x, prev_y = tx, ty
    return float(np.mean(scores)) if scores else 0.0
