import numpy as np
import pytest

from palette_thief import core
from palette_thief.core import delta_e, kmeans, lab_to_rgb, palette, posterise, recolour, rgb_to_lab, transfer
from palette_thief.scenes import SCENES


def test_lab_round_trip():
    x = np.random.default_rng(0).random((500, 3))
    np.testing.assert_allclose(lab_to_rgb(rgb_to_lab(x)), x, atol=1e-9)


@pytest.mark.parametrize(
    "rgb, lab, tol",
    [([1.0, 1.0, 1.0], [100, 0, 0], 0.01), ([0.0, 0.0, 0.0], [0, 0, 0], 0.01), ([1.0, 0.0, 0.0], [53.24, 80.09, 67.20], 0.05)],
)
def test_known_lab_values(rgb, lab, tol):
    np.testing.assert_allclose(rgb_to_lab(np.array(rgb)), lab, atol=tol)


def test_kmeans_finds_obvious_clusters():
    rng = np.random.default_rng(1)
    centres = np.array([[0, 0], [10, 0], [0, 10]], float)
    x = np.vstack([c + rng.normal(0, 0.3, (100, 2)) for c in centres])
    found, labels, _ = kmeans(x, 3, seed=0)
    for c in centres:
        assert np.linalg.norm(found - c, axis=1).min() < 0.2
    assert len(set(labels[:100])) == 1


def test_kmeans_handles_fewer_distinct_colours_than_k():
    x = np.zeros((50, 3))
    centres, labels, inertia = kmeans(x, 4)
    assert centres.shape == (4, 3)
    assert inertia == 0


@pytest.mark.parametrize("k", [0, 101])
def test_kmeans_rejects_bad_k(k):
    with pytest.raises(ValueError):
        kmeans(np.zeros((100, 3)), k)


def test_palette_of_two_colour_image():
    img = np.zeros((40, 40, 3))
    img[:, :10] = [1, 0, 0]
    img[:, 10:] = [0, 0, 1]
    colours, share = palette(img, 2)
    np.testing.assert_allclose(share, [0.75, 0.25], atol=0.03)
    np.testing.assert_allclose(colours[0], [0, 0, 1], atol=0.02)
    np.testing.assert_allclose(colours[1], [1, 0, 0], atol=0.02)


def test_palette_is_repeatable_with_a_seed():
    img = SCENES["neon"]()
    a, _ = palette(img, 6, seed=3)
    b, _ = palette(img, 6, seed=3)
    np.testing.assert_array_equal(a, b)


def test_palette_rejects_shapes_that_are_not_images():
    for bad in (np.zeros((10, 10, 5)), np.zeros(10), np.zeros((0, 4, 3))):
        with pytest.raises(ValueError):
            palette(bad, 2)


def test_more_colours_less_error():
    img = SCENES["forest"]()
    errs = [delta_e(posterise(img, palette(img, k)[0]), img) for k in (2, 4, 8)]
    assert errs == sorted(errs, reverse=True)


def test_lab_beats_rgb_clustering():
    img = SCENES["forest"]()
    lab = delta_e(posterise(img, palette(img, 6, "lab")[0]), img)
    rgb = delta_e(posterise(img, palette(img, 6, "rgb")[0]), img)
    assert lab < rgb


def test_transfer_keeps_size_and_takes_on_new_colours():
    src, tgt = SCENES["sunset"](), SCENES["forest"]()
    colours, _ = palette(src, 6)
    out = transfer(tgt, colours)
    assert out.shape == tgt.shape
    assert out.min() >= 0 and out.max() <= 1
    assert delta_e(posterise(out, colours), out) < delta_e(posterise(tgt, colours), tgt)


def test_chunked_processing_matches_one_pass(monkeypatch):
    src, tgt = SCENES["sunset"](), SCENES["neon"]()
    colours, _ = palette(src, 5)
    whole_t, whole_p = transfer(tgt, colours), posterise(tgt, colours)
    monkeypatch.setattr(recolour, "_CHUNK", 997)
    np.testing.assert_allclose(transfer(tgt, colours), whole_t)
    np.testing.assert_array_equal(posterise(tgt, colours), whole_p)


def test_rgba_results_keep_alpha_exactly():
    rng = np.random.default_rng(3)
    img = np.concatenate([SCENES["forest"](), rng.random(SCENES["forest"]().shape[:2] + (1,))], -1)
    colours, _ = palette(SCENES["sunset"](), 5)
    for out in (transfer(img, colours), transfer(img, colours, smooth=False), posterise(img, colours),
                posterise(img, colours, "floyd-steinberg")):
        assert out.shape == img.shape and out.dtype == np.float64 and out.flags.c_contiguous
        np.testing.assert_array_equal(out[..., 3], img[..., 3])
    plan = core.plan_transfer(img, colours)   # the same plan for both: one with alpha samples only opaque pixels
    for smooth in (True, False):
        np.testing.assert_array_equal(plan.apply(img, smooth=smooth)[..., :3], plan.apply(img[..., :3], smooth=smooth))


def test_sampling_an_image_with_alpha_draws_the_same_pixels_as_its_opaque_ones():
    rng = np.random.default_rng(4)
    rgb = rng.random((90, 70, 3))
    alpha = (rng.random((90, 70)) > 0.6).astype(float)
    picked = core.sample_pixels(np.concatenate([rgb, alpha[..., None]], -1), 500, seed=7)
    opaque = rgb.reshape(-1, 3)[alpha.reshape(-1) >= 0.5]
    np.testing.assert_array_equal(picked, opaque[np.random.default_rng(7).choice(len(opaque), 500, replace=False)])


@pytest.mark.parametrize("smooth", [True, False])
@pytest.mark.parametrize("alpha", [False, True])
def test_threads_give_the_same_result_bit_for_bit(monkeypatch, smooth, alpha):
    monkeypatch.setattr(recolour, "_CHUNK", 4999)   # many bands, so threads really share the work
    src, tgt = SCENES["sunset"](), SCENES["neon"]()
    if alpha:
        tgt = np.concatenate([tgt, np.random.default_rng(0).random(tgt.shape[:2] + (1,))], -1)
    colours, shares = palette(src, 6)
    mask = np.linspace(0, 1, tgt.shape[1])[None].repeat(tgt.shape[0], 0)
    one = transfer(tgt, colours, source_shares=shares, smooth=smooth, mask=mask)
    for threads in (2, 5, None):
        np.testing.assert_array_equal(transfer(tgt, colours, source_shares=shares, smooth=smooth, mask=mask, threads=threads), one)
    for dither in (None, "bayer"):
        np.testing.assert_array_equal(posterise(tgt, colours, dither, threads=4), posterise(tgt, colours, dither))


@pytest.mark.parametrize("threads", [0, -1, 1.5, True, "2"])
def test_threads_must_be_a_positive_whole_number(threads):
    img, colours = SCENES["neon"](), np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
    with pytest.raises(core.InvalidOptionError):
        transfer(img, colours, threads=threads)
    with pytest.raises(core.InvalidOptionError):
        posterise(img, colours, threads=threads)


def test_auto_threads_only_for_large_pictures(monkeypatch):
    from palette_thief.core import bands

    monkeypatch.setattr(bands.os, "cpu_count", lambda: 16)
    assert bands._check_threads("auto", 3_999_999) == 1
    assert bands._check_threads("auto", 4_000_000) == 8   # one per CPU, up to 8
    assert bands._check_threads(None, 10) == 8 and bands._check_threads(3, 10) == 3
    with pytest.raises(core.InvalidOptionError):
        bands._check_threads("many", 10)


def test_auto_threads_give_the_one_thread_answer(monkeypatch):
    from palette_thief.core import bands

    monkeypatch.setattr(bands, "_AUTO_THREADS_PIXELS", 1)        # so a small picture takes the threaded path
    monkeypatch.setattr(core.recolour, "_CHUNK", 4999)           # in many bands
    tgt = SCENES["neon"]()
    colours, shares = palette(SCENES["sunset"](), 6)
    np.testing.assert_array_equal(transfer(tgt, colours, source_shares=shares), transfer(tgt, colours, source_shares=shares, threads=1))
    np.testing.assert_array_equal(posterise(tgt, colours), posterise(tgt, colours, threads=1))
