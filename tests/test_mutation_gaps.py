"""Tests added for mutants that tools/mutate.py found surviving (see MUTATION.md): each pins down behaviour
that the other tests ran but did not check."""
import numpy as np
import pytest

from palette_thief import posterise, rgb_to_lab
from palette_thief.core import _box, _round_to_marginals, choose_k, kmeans_pp_init, transport_plan
from palette_thief.dither import floyd_steinberg, ordered
from palette_thief.scenes import SCENES


def test_kmeans_pp_picks_every_distinct_point_even_when_they_are_close():
    # Squared distances here sum to well under 1, so only "no distance left at all" may fall back to random picks;
    # with k equal to the number of distinct points, every point must become a centre, once.
    x = np.array([[0.0, 0, 0], [0.1, 0, 0], [0, 0.1, 0], [0, 0, 0.1]])
    for seed in range(20):
        centres = kmeans_pp_init(x, 4, np.random.default_rng(seed))
        assert len({tuple(c) for c in centres}) == 4, seed


def _three_colours_and_a_speck():
    """Three noisy colours (so more distinct colours than choose_k's k_max) and a yellow speck on 0.5% of it."""
    rng = np.random.default_rng(1)
    base = np.array([[0.8, 0.1, 0.1], [0.1, 0.6, 0.2], [0.1, 0.2, 0.8]])
    img = base[rng.integers(3, size=(60, 100))] + rng.normal(0, 0.01, (60, 100, 3))
    img[:1, :30] = [0.95, 0.9, 0.1]
    return np.clip(img, 0, 1)


def test_choose_k_drops_a_speck_below_min_share_after_clustering():
    img = _three_colours_and_a_speck()
    assert choose_k(img) == 3                       # 0.5% is under the default 1%
    assert choose_k(img, min_share=0.002) == 4      # and over 0.2%


def test_choose_k_accepts_the_edge_values_of_its_options():
    img = _three_colours_and_a_speck()
    assert choose_k(img, k_max=1) == 1
    assert choose_k(img, distinct=0) >= 4
    assert choose_k(img, min_share=0) == 4


@pytest.mark.parametrize("shape, r", [((7, 9), 1), ((6, 5, 3), 2), ((4, 4), 5)])
def test_box_is_the_mean_over_the_window_cut_at_the_borders(shape, r):
    a = np.random.default_rng(0).random(shape)
    want = np.empty_like(a)
    for y in range(shape[0]):
        for x in range(shape[1]):
            want[y, x] = a[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].mean((0, 1))
    np.testing.assert_allclose(_box(a, r), want, atol=1e-12)


def test_posterise_dithers_with_the_method_asked_for():
    img = SCENES["sunset"]()[::4, ::4]
    pal = np.array([[0.1, 0.1, 0.3], [0.9, 0.3, 0.2], [0.95, 0.9, 0.6], [0.2, 0.6, 0.3]])
    lab, pal_lab = rgb_to_lab(img), rgb_to_lab(pal)
    np.testing.assert_array_equal(posterise(img, pal, dither="floyd-steinberg"), pal[floyd_steinberg(lab, pal_lab)])
    for method in ("bayer", "blue-noise"):
        np.testing.assert_array_equal(posterise(img, pal, dither=method), pal[ordered(lab, pal_lab, method)])


def test_round_to_marginals_makes_both_sums_exact_from_a_plan_far_off():
    rng = np.random.default_rng(3)
    a, b = rng.random(5), rng.random(7)
    a, b = a / a.sum(), b / b.sum()
    for plan in (rng.random((5, 7)), rng.random((5, 7)) * 0.01, rng.random((5, 7)) * 3):
        out = _round_to_marginals(plan, a, b)
        assert out.min() >= 0
        np.testing.assert_allclose(out.sum(1), a, atol=1e-12)
        np.testing.assert_allclose(out.sum(0), b, atol=1e-12)


def test_partial_transport_moves_exactly_the_mass_asked_for_when_costs_are_small():
    # The dummy-to-dummy cost must stay above every real cost even when they are all well under 1.
    rng = np.random.default_rng(4)
    a, b = np.full(4, 0.25), np.full(5, 0.2)
    cost = rng.random((4, 5)) * 0.01
    for mass in (0.3, 0.6, 0.9):
        plan = transport_plan(a, b, cost, method="partial", mass=mass)
        assert plan.sum() == pytest.approx(mass, abs=1e-9)
        assert (plan.sum(1) <= a + 1e-12).all() and (plan.sum(0) <= b + 1e-12).all()


def test_css_for_a_wide_palette_names_the_p3_overrides_like_the_hex_fallbacks():
    from palette_thief.export import export
    from palette_thief.wide import WideImage, from_display_p3

    colours = WideImage(from_display_p3(np.array([[1.0, 0.1, 0.1], [0.2, 0.4, 0.6]])))   # P3 red is beyond sRGB
    css = export(colours, fmt="css", name="pal")
    plain, wide = css.split("@media (color-gamut: p3)")
    assert "--pal-1: #" in plain and "--pal-2: #" in plain
    assert "--pal-1: color(display-p3 " in wide and "--pal-2: color(display-p3 " in wide
    assert "--pal-3" not in css


def test_in_display_p3_needs_every_channel_inside():
    from palette_thief.wide import from_display_p3, in_display_p3

    p3 = np.array([[0.5, 0.5, 0.5], [1.2, 0.5, 0.5], [0.5, -0.1, 0.5], [0.5, 0.5, 1.05]])
    np.testing.assert_array_equal(in_display_p3(from_display_p3(p3)), [True, False, False, False])


def test_exact_transport_finds_the_cheapest_plan():
    # Checked against a linear-programming solver on uneven problems, where stopping the shortest-path search
    # early (as soon as one side stops improving) leaves a dearer plan.
    linprog = pytest.importorskip("scipy.optimize").linprog
    for seed in range(40):
        rng = np.random.default_rng(seed)
        n, m = rng.integers(2, 7, 2)
        a, b = rng.random(n) + 0.05, rng.random(m) + 0.05
        a, b = a / a.sum(), b / b.sum()
        cost = rng.random((n, m)) * rng.choice([1.0, 100.0])
        plan = transport_plan(a, b, cost, method="exact")
        rows = np.kron(np.eye(n), np.ones(m))
        cols = np.kron(np.ones(n), np.eye(m))
        best = linprog(cost.ravel(), A_eq=np.vstack([rows, cols]), b_eq=np.concatenate([a, b]), bounds=(0, None))
        assert (plan * cost).sum() <= best.fun + 1e-9 * (1 + abs(best.fun)), seed


def test_picture_difference_counts_a_pixel_that_is_more_than_half_opaque_in_either_picture():
    from palette_thief.metrics import picture_difference
    # A pixel 60% opaque in one picture and transparent in the other is compared; one transparent in both is not.
    a = np.zeros((1, 2, 4))
    a[0, 0, 3] = 0.6
    b = np.zeros((1, 2, 4))
    b[0, 0, :3] = 1.0
    assert picture_difference(a, b)["max"] > 50
    assert picture_difference(b, a)["max"] > 50


def test_a_png_colour_profile_is_read_whole_with_no_size_limit():
    from palette_thief.limits import Limits
    from palette_thief.rawio import read_png, write_png16
    profile = bytes(range(256)) * 3
    _, icc = read_png(write_png16(np.full((2, 2, 3), 0.5), icc=profile), limits=Limits(max_profile_bytes=None))
    assert icc == profile


_HDR_HEAD = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 8\n"


def test_an_hdr_literal_run_past_the_end_of_its_scanline_is_refused():
    from palette_thief.rawio import read_hdr
    # A run-length scanline of width 8 whose first channel starts with a literal run of 9 values.
    data = _HDR_HEAD + bytes([2, 2, 0, 8]) + bytes([9]) + bytes(9)
    with pytest.raises(ValueError, match="bad HDR run"):
        read_hdr(data)


def test_a_flat_hdr_scanline_cut_short_is_refused():
    from palette_thief.rawio import read_hdr
    # Width 4 is too narrow for run-length scanlines, so each pixel is 4 plain bytes; give 3 pixels' worth.
    data = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 4\n" + bytes([10, 10, 10, 128] * 3)
    with pytest.raises(ValueError, match="cut short"):
        read_hdr(data)


def _rgb_png(pixels, trns):
    """An 8-bit RGB PNG of one row of ``pixels``, with a tRNS chunk ``trns``."""
    import struct
    import zlib

    from palette_thief.rawio import _PNG_SIGNATURE, _chunk
    w = len(pixels)
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", w, 1, 8, 2, 0, 0, 0))
    idat = _chunk(b"IDAT", zlib.compress(bytes([0]) + bytes(v for p in pixels for v in p)))
    return _PNG_SIGNATURE + ihdr + _chunk(b"tRNS", trns) + idat + _chunk(b"IEND", b"")


def test_a_png_transparent_colour_hides_exactly_the_pixels_of_that_colour():
    import struct

    from palette_thief.rawio import read_png
    # The key (10, 20, 30) matches the first pixel; the second shares its red, the third its green and blue.
    px, _ = read_png(_rgb_png([(10, 20, 30), (10, 99, 99), (99, 20, 30)], struct.pack(">3H", 10, 20, 30)))
    assert px.shape == (1, 3, 4)
    assert px[0, :, 3].tolist() == [0.0, 1.0, 1.0]
    assert np.allclose(px[0, 0, :3], np.array([10, 20, 30]) / 255)


def test_a_png_transparency_chunk_too_short_for_its_colour_is_refused():
    from palette_thief.rawio import read_png
    with pytest.raises(ValueError, match="transparency chunk is too short"):
        read_png(_rgb_png([(10, 20, 30)], b"\0\x0a\0\x14\0"))
