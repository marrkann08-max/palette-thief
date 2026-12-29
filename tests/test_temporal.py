"""Scene cuts, one plan per scene, and the flicker metric."""
import tracemalloc

import numpy as np
import pytest
from PIL import Image

from palette_thief import (
    load_frames,
    palette,
    plan_scenes,
    plan_transfer,
    scene_cuts,
    temporal_flicker,
    transfer,
    transfer_animation,
    transfer_frames,
)
from palette_thief.scenes import SCENES


def shot(name, n, seed=0, w=120, h=80):
    """``n`` frames of a demo scene, panning sideways, with fresh grain on every frame."""
    r = np.random.default_rng(seed)
    base = SCENES[name]()[::2, ::2]
    return [np.clip(np.roll(base, 3 * i, 1)[:h, :w] + r.normal(0, 0.02, (h, w, 3)), 0, 1) for i in range(n)]


def fade(a, b, n):
    return [np.clip(a * (1 - t) + b * t, 0, 1) for t in np.linspace(0, 1, n + 2)[1:-1]]


@pytest.fixture(scope="module")
def colours():
    return palette(SCENES["neon"](), 5)


def test_cuts_are_found_between_shots_and_not_within_them():
    frames = shot("sunset", 8) + shot("forest", 6, 1) + shot("neon", 5, 2)
    assert scene_cuts(frames) == [8, 14]
    assert scene_cuts(iter(frames)) == [8, 14]   # a one-pass iterator works too


def test_a_fade_is_not_cut_into_pieces():
    a, b = shot("forest", 6), shot("neon", 6, 1)
    frames = a + fade(a[-1], b[0], 10) + b
    cuts = scene_cuts(frames)
    assert len(cuts) <= 1   # at most one cut, somewhere in the fade
    # A fixed threshold low enough to catch a fade step cuts it into pieces: the adaptive one doesn't.
    assert len(scene_cuts(frames, threshold=0.1)) >= 5


def test_min_length_skips_a_flash():
    s = shot("sunset", 8)
    flash = np.clip(s[4] * 1.8, 0, 1)
    frames = s[:4] + [flash] + s[4:]
    assert scene_cuts(frames) == [4, 5]
    assert scene_cuts(frames, min_length=3) == [4]
    assert scene_cuts(frames, min_length=2) == [4]


def test_soft_histogram_shares_each_pixel_between_neighbouring_bins():
    from palette_thief.temporal import _chi_square, _histogram

    step = np.array([100.0, 160.0, 160.0]) / 7          # bin centres sit at multiples of this from (0, -80, -80)
    on_centre = np.array([0.0, -80.0, -80.0]) + step * [2, 3, 4]
    halfway = on_centre + step * [0.5, 0, 0]
    lab = np.stack([on_centre, halfway]).reshape(1, 2, 3)
    h = _histogram(lab, np.array([[True, False]]))
    assert h.sum() == pytest.approx(1) and h.max() == pytest.approx(1)
    h2 = _histogram(lab, np.array([[False, True]]))
    assert sorted(h2[h2 > 1e-12]) == pytest.approx([0.5, 0.5])
    assert _chi_square(h, h) == 0
    assert _chi_square(h, h2) == pytest.approx(0.5 * (0.25 / 1.5 + 0.25 / 0.5))
    assert _histogram(lab, np.zeros((1, 2), bool)).sum() == 0
    corner = _histogram(np.array([[[100.0, 80.0, 80.0]]]), np.ones((1, 1), bool))   # the very last bin, whole
    assert corner[-1] == pytest.approx(1)


def test_cut_options_are_checked():
    with pytest.raises(ValueError, match="threshold"):
        scene_cuts([np.zeros((4, 4, 3))], threshold=0)
    with pytest.raises(ValueError, match="min_length"):
        scene_cuts([np.zeros((4, 4, 3))], min_length=0)


def test_one_plan_per_scene_matches_each_scene_on_its_own(colours):
    cols, shares = colours
    a, b = shot("sunset", 6), shot("forest", 5, 1)
    found = plan_scenes(a + b, cols, source_shares=shares, seed=2)
    assert [s for s, _ in found] == [0, 6]
    # Each scene's plan is close to the plan made from that scene alone (they sample the same frames, but in a
    # different order, so the clusters can differ slightly).
    for (_, plan), frames in zip(found, (a, b)):
        alone = plan_transfer(frames, cols, source_shares=shares, seed=2)
        got = sorted(map(tuple, np.round(plan.centres, 0)))
        want = sorted(map(tuple, np.round(alone.centres, 0)))
        np.testing.assert_allclose(got, want, atol=2)
    with pytest.raises(TypeError, match="mask"):
        plan_scenes(a, cols, mask=np.ones((80, 120)))


def growing(name, other, n, seed=0, w=120, h=80):
    """``n`` still frames of one scene with another sliding in from the left over 60% of it, with fresh grain."""
    r = np.random.default_rng(seed)
    base, obj = SCENES[name]()[::2, ::2][:h, :w], SCENES[other]()[::2, ::2][:h, :w]
    out = []
    for i in range(n):
        f = base.copy()
        c = int(w * 0.6 * i / (n - 1))
        f[:, :c] = obj[:, :c]
        out.append(np.clip(f + r.normal(0, 0.02, f.shape), 0, 1))
    return out


def test_scenes_transfer_is_steady_within_a_scene_and_matched_per_scene(colours):
    cols, shares = colours
    a, b = growing("sunset", "forest", 8), shot("neon", 6, 1)
    frames = a + b
    cuts = scene_cuts(frames)
    assert cuts == [8]
    per_scene = list(transfer_frames(frames, cols, source_shares=shares, scenes=True))
    one_plan = list(transfer_frames(frames, cols, source_shares=shares))
    each_frame = [transfer(f, cols, source_shares=shares) for f in frames]
    # Repainting every frame afresh re-plans as the proportions change, so the still sky changes colour; one
    # plan per scene keeps it steady.
    steady, jumpy = temporal_flicker(frames, per_scene, cuts), temporal_flicker(frames, each_frame, cuts)
    assert steady < jumpy / 2, (steady, jumpy)
    assert steady < 2 * temporal_flicker(frames, frames, cuts)
    # Each scene repainted with its own plan equals the scene repainted on its own; the second scene differs
    # from a plan made for the whole clip.
    np.testing.assert_allclose(per_scene[:8], list(transfer_frames(a, cols, source_shares=shares, scenes=True)), atol=1e-12)
    assert not np.allclose(per_scene[8:], one_plan[8:])


def test_temporal_flicker_measures_change_where_nothing_changed():
    frames = shot("forest", 6)
    assert temporal_flicker(frames, frames) < 1.0   # still pixels moved by less than 1, and so did the output
    assert temporal_flicker(frames, [np.clip(f * 0.9, 0, 1) for f in frames]) < 1.0   # a fixed mapping adds nothing
    jumpy = [np.clip(f + (0.08 if i % 2 else 0), 0, 1) for i, f in enumerate(frames)]
    assert temporal_flicker(frames, jumpy) > 4
    assert temporal_flicker(frames, jumpy, cuts=range(6)) == 0   # every pair left out
    with pytest.raises(ValueError):
        temporal_flicker(frames, frames[:3])
    with pytest.raises(ValueError, match="still"):
        temporal_flicker(frames, frames, still=0)


def _save(path, frames):
    imgs = [Image.fromarray((np.clip(f, 0, 1) * 255).round().astype(np.uint8)) for f in frames]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=50, loop=0, lossless=True)
    return path


def test_streamed_scenes_transfer_equals_the_in_memory_one(tmp_path, colours):
    cols, shares = colours
    path = _save(tmp_path / "clip.webp", shot("sunset", 5) + shot("forest", 5, 1))
    frames, _ = load_frames(path)
    want = list(transfer_frames(frames, cols, source_shares=shares, scenes=True))
    assert transfer_animation(path, tmp_path / "out.webp", cols, source_shares=shares, scenes=True) == 10
    got, _ = load_frames(tmp_path / "out.webp")
    for g, w in zip(got, want):
        np.testing.assert_allclose(g, np.round(np.clip(w, 0, 1) * 255) / 255, atol=1e-12)


def test_planning_scenes_holds_one_scenes_sample():
    # 40 frames of 400 x 300 in four scenes, streamed from a generator: the planner keeps samples, not frames.
    cols, shares = palette(SCENES["neon"](), 4)
    one_frame = 400 * 300 * 3 * 8 / 2**20

    def frames():
        for name, seed in (("sunset", 0), ("forest", 1), ("neon", 2), ("sunset", 3)):
            base = np.kron(SCENES[name](), np.ones((1, 1, 1)))[:300, :400]
            r = np.random.default_rng(seed)
            for _ in range(10):
                yield np.clip(base + r.normal(0, 0.02, base.shape), 0, 1)

    tracemalloc.start()
    found = plan_scenes(frames(), cols, source_shares=shares)
    peak = tracemalloc.get_traced_memory()[1] / 2**20
    tracemalloc.stop()
    assert [s for s, _ in found] == [0, 10, 20, 30]
    assert peak < 12 * one_frame, peak
