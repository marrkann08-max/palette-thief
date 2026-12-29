"""Transfer plans, region masks, video frames, pooled palettes and the automatic palette size."""
import numpy as np
import pytest

from palette_thief import palette, transfer
from palette_thief.core import TransferPlan, choose_k, colour_mask, plan_transfer, transfer_frames
from palette_thief.scenes import SCENES


@pytest.fixture(scope="module")
def pal():
    return palette(SCENES["neon"](), 5)


def test_transfer_is_plan_then_apply(pal):
    c, sh = pal
    target = SCENES["sunset"]()
    plan = plan_transfer(target, c, source_shares=sh)
    assert isinstance(plan, TransferPlan)
    np.testing.assert_array_equal(plan.apply(target), transfer(target, c, source_shares=sh))


def test_mask_of_zero_leaves_the_picture_and_one_repaints_fully(pal):
    c, sh = pal
    target = SCENES["forest"]()
    h, w = target.shape[:2]
    for smooth in (True, False):
        none = transfer(target, c, source_shares=sh, smooth=smooth, mask=np.zeros((h, w)))
        assert np.abs(none - target).max() < 1e-4
        full = transfer(target, c, source_shares=sh, smooth=smooth, mask=np.ones((h, w)))
        np.testing.assert_allclose(full, transfer(target, c, source_shares=sh, smooth=smooth), atol=1e-6)


def test_half_mask_repaints_only_that_half(pal):
    c, sh = pal
    target = SCENES["sunset"]()
    h, w = target.shape[:2]
    mask = np.zeros((h, w))
    mask[:, : w // 2] = 1
    out = transfer(target, c, source_shares=sh, smooth=False, mask=mask)
    assert np.abs(out[:, w // 2:] - target[:, w // 2:]).max() < 1e-4
    assert np.abs(out[:, : w // 2] - target[:, : w // 2]).mean() > 0.02


def test_bad_masks_are_refused(pal):
    c, _ = pal
    target = SCENES["sunset"]()
    with pytest.raises(ValueError, match="height and width"):
        transfer(target, c, mask=np.ones((3, 3)))
    with pytest.raises(ValueError, match="between 0"):
        transfer(target, c, mask=np.full(target.shape[:2], 2.0))


def test_colour_mask_selects_the_picked_colour():
    img = np.zeros((10, 20, 3))
    img[:, :10] = [0.9, 0.1, 0.1]
    img[:, 10:] = [0.1, 0.3, 0.9]
    m = colour_mask(img, [0.9, 0.1, 0.1])
    assert m.shape == (10, 20)
    assert m[:, :10].min() == 1 and m[:, 10:].max() == 0
    near = colour_mask(np.full((2, 2, 3), 0.5), [0.5, 0.5, 0.52], tolerance=0, softness=10)
    assert 0 < near[0, 0] < 1   # inside the soft ramp
    with pytest.raises(ValueError):
        colour_mask(img, [0.5, 0.5, 0.5], tolerance=-1)


def frames_of_a_moving_scene(n=8):
    base = SCENES["sunset"]()
    rng = np.random.default_rng(0)
    return [np.clip(np.roll(base, 3 * i, axis=1) + rng.normal(0, 0.03, base.shape), 0, 1) for i in range(n)]


def flicker(frames):
    """Mean change in each frame's average colour from one frame to the next."""
    means = np.array([f.reshape(-1, 3).mean(0) for f in frames])
    return np.abs(np.diff(means, axis=0)).mean()


def test_frames_share_one_plan_and_flicker_less(pal):
    c, sh = pal
    frames = frames_of_a_moving_scene()
    together = list(transfer_frames(frames, c, source_shares=sh))
    alone = [transfer(f, c, source_shares=sh, seed=i) for i, f in enumerate(frames)]
    assert len(together) == len(frames)
    assert flicker(together) < flicker(alone)


def test_palette_of_several_pictures_counts_each_equally():
    red = np.zeros((40, 40, 3))
    red[...] = [0.9, 0.1, 0.1]
    blue = np.zeros((10, 10, 3))
    blue[...] = [0.1, 0.2, 0.9]
    colours, shares = palette([red, blue], 2)
    assert len(colours) == 2
    np.testing.assert_allclose(sorted(shares), [0.5, 0.5], atol=0.02)


@pytest.mark.parametrize("true_k", [2, 3, 5, 7])
def test_auto_k_finds_the_colours_a_person_would_tell_apart(true_k):
    colours = np.array([[0.9, 0.1, 0.1], [0.1, 0.6, 0.2], [0.15, 0.2, 0.85], [0.95, 0.85, 0.2],
                        [0.1, 0.1, 0.1], [0.95, 0.95, 0.95], [0.7, 0.2, 0.8]])[:true_k]
    rng = np.random.default_rng(true_k)
    labels = np.repeat(np.arange(true_k), -(-64 * 64 // true_k))[: 64 * 64]
    img = np.clip(colours[rng.permutation(labels)].reshape(64, 64, 3) + rng.normal(0, 0.02, (64, 64, 3)), 0, 1)
    assert choose_k(img) == true_k
    assert len(palette(img, "auto")[0]) == true_k


def test_auto_k_on_a_flat_picture_is_one():
    assert choose_k(np.full((8, 8, 3), 0.4)) == 1


def test_k_must_be_a_number_or_auto():
    with pytest.raises(ValueError, match="auto"):
        palette(SCENES["neon"](), "lots")
