"""Spatially aware transfer: the same colour in two places can be repainted two ways."""

import numpy as np
import pytest

from palette_thief import plan_transfer, rgb_to_lab, transfer

SKY = (0.35, 0.55, 0.85)
LAND = (0.30, 0.45, 0.20)
PALETTE = np.array([[0.95, 0.60, 0.20], [0.55, 0.25, 0.60], [0.20, 0.50, 0.30]])


def _scene(h=90, w=120, seed=0):
    """A blue sky, a green bank, and blue water below it: the sky and the water share one colour."""
    rng = np.random.default_rng(seed)
    img = np.empty((h, w, 3))
    img[: h // 3] = SKY
    img[h // 3: 2 * h // 3] = LAND
    img[2 * h // 3:] = SKY
    return np.clip(img + rng.normal(0, 0.01, img.shape), 0, 1)


def _band_mean(lab, h, part):
    return lab[part * h // 3: (part + 1) * h // 3].reshape(-1, 3).mean(0)


def test_spatial_zero_is_the_plain_transfer():
    img = _scene()
    assert np.array_equal(transfer(img, PALETTE), transfer(img, PALETTE, spatial=0.0))
    plan = plan_transfer(img, PALETTE)
    assert plan.spatial == 0 and plan.centres.shape[1] == 3


def test_components_number_connected_areas():
    from palette_thief.core import _components

    labels = np.array([[0, 0, 1, 0],
                       [1, 1, 1, 0],
                       [0, 0, 1, 0]])
    comp = _components(labels, np.ones(labels.shape, bool))
    # top-left pair, the cross of ones, the right column, the bottom-left pair
    assert len(np.unique(comp)) == 4
    assert comp[0, 0] == comp[0, 1] != comp[2, 0] == comp[2, 1]
    assert comp[0, 3] == comp[2, 3] and comp[0, 2] == comp[2, 2] == comp[1, 0]
    valid = np.ones(labels.shape, bool)
    valid[:, 2] = False
    comp = _components(labels, valid)
    assert (comp[:, 2] == -1).all() and comp[1, 0] == comp[1, 1] and comp[0, 3] == comp[2, 3]
    spiral = np.zeros((40, 40), int)   # a long winding area is still one area
    spiral[1:-1:2, 1:-1] = 1
    spiral[np.arange(2, 38, 4), -2] = 1
    spiral[np.arange(4, 38, 4), 1] = 1
    comp = _components(spiral, np.ones(spiral.shape, bool))
    assert len(np.unique(comp[spiral == 1])) == 1


def test_without_position_the_sky_and_water_look_the_same():
    img = _scene()
    lab = rgb_to_lab(transfer(img, PALETTE, smooth=False))
    h = img.shape[0]
    assert np.linalg.norm(_band_mean(lab, h, 0) - _band_mean(lab, h, 2)) < 1


@pytest.mark.parametrize("smooth", [False, True])
def test_with_position_the_sky_and_water_can_differ(smooth):
    img = _scene()
    lab = rgb_to_lab(transfer(img, PALETTE, smooth=smooth, spatial=1.0))
    h = img.shape[0]
    assert np.linalg.norm(_band_mean(lab, h, 0) - _band_mean(lab, h, 2)) > 10
    # Within each band the result stays even: regions, not noise.
    for part in (0, 2):
        band = lab[part * h // 3 + 3: (part + 1) * h // 3 - 3, 3:-3].reshape(-1, 3)
        assert band.std(0).max() < 6


def test_spatial_plan_shapes_and_validation():
    img = _scene()
    plan = plan_transfer(img, PALETTE, spatial=0.5)
    assert plan.centres.shape[1] == 5 and 3 <= len(plan.centres) <= 48
    assert plan.shifts.shape == (len(plan.centres), 3)
    with pytest.raises(ValueError, match="position"):
        plan.shift_of(np.zeros((4, 3)))
    for bad in (-0.1, 2.5):
        with pytest.raises(ValueError, match="spatial"):
            plan_transfer(img, PALETTE, spatial=bad)


def test_spatial_works_on_any_shape_and_with_alpha():
    for shape in [(1, 1, 3), (1, 37, 3), (53, 1, 3), (7, 300, 4)]:
        img = np.random.default_rng(1).random(shape)
        out = transfer(img, PALETTE, spatial=1.0)
        assert out.shape == shape and np.isfinite(out).all()
        if shape[2] == 4:
            assert np.array_equal(out[..., 3], img[..., 3])


def test_spatial_plan_reused_across_frames_of_a_video():
    frames = [_scene(seed=i) for i in range(3)]
    plan = plan_transfer(frames, PALETTE, spatial=1.0)
    outs = [rgb_to_lab(plan.apply(f)) for f in frames]
    h = frames[0].shape[0]
    for part in range(3):   # every frame paints each band the same way
        means = [_band_mean(o, h, part) for o in outs]
        assert max(np.linalg.norm(means[0] - m) for m in means[1:]) < 1
    assert np.linalg.norm(_band_mean(outs[0], h, 0) - _band_mean(outs[0], h, 2)) > 10


def test_cli_spatial_option(tmp_path):
    from PIL import Image

    from palette_thief.cli import main

    src, tgt, out = tmp_path / "s.png", tmp_path / "t.png", tmp_path / "o.png"
    Image.fromarray((PALETTE[None].repeat(8, 0) * 255).astype(np.uint8)).save(src)
    Image.fromarray((_scene() * 255).astype(np.uint8)).save(tgt)
    assert main(["transfer", str(src), str(tgt), "-o", str(out), "--spatial", "1", "-k", "3"]) == 0
    assert out.exists()
    with pytest.raises(SystemExit):
        main(["transfer", str(src), str(tgt), "-o", str(out), "--spatial", "3"])


def test_spatial_plan_on_scattered_semi_transparent_pixels():
    # Faint everywhere with scattered opaque pixels: every shrunk pixel's averaged alpha is below 0.5, yet the
    # opaque pixels are sampled. The plan used to fail with a bare "need at least one array to concatenate".
    rng = np.random.default_rng(0)
    a = np.full((512, 512), 0.3)
    a[rng.random((512, 512)) < 0.1] = 1.0
    rgba = np.dstack([rng.random((512, 512, 3)), a])
    out = transfer(rgba, np.array([[1.0, 0, 0], [0, 0, 1.0]]), spatial=1.0)
    assert out.shape == rgba.shape and np.isfinite(out).all()
    np.testing.assert_array_equal(out[..., 3], rgba[..., 3])
