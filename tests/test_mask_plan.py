"""Planning a masked transfer from the masked part of the picture only (transfer(..., plan_on="mask"))."""
import numpy as np
import pytest

from palette_thief import plan_transfer, transfer


def sky_and_field():
    """Top half: a sky in two blues. Bottom half: a field in two greens."""
    img = np.zeros((32, 32, 3))
    img[:16] = [0.35, 0.55, 0.9]
    img[:16:2] = [0.45, 0.65, 0.95]
    img[16:] = [0.2, 0.5, 0.15]
    img[17::2] = [0.3, 0.6, 0.2]
    mask = np.zeros((32, 32))
    mask[:16] = 1.0
    return img, mask


# A sunset palette: a deep orange covering most of the picture, a pale pink, and a dark purple.
COLOURS = np.array([[0.95, 0.5, 0.15], [0.98, 0.8, 0.8], [0.3, 0.1, 0.35]])
SHARES = np.array([0.5, 0.25, 0.25])


@pytest.mark.parametrize("plan_on", ["picture", "mask"])
@pytest.mark.parametrize("smooth", [False, True])
def test_pixels_outside_the_mask_stay_exactly_as_they_were(plan_on, smooth):
    img, mask = sky_and_field()
    rgba = np.concatenate([img, np.linspace(1, 0, 32 * 32).reshape(32, 32, 1)], -1)
    out = transfer(rgba, COLOURS, source_shares=SHARES, mask=mask, plan_on=plan_on, smooth=smooth)
    np.testing.assert_array_equal(out[16:], rgba[16:])       # colour and alpha, bit for bit
    np.testing.assert_array_equal(out[..., 3], rgba[..., 3])  # alpha is never touched
    assert np.abs(out[:16, :, :3] - img[:16]).max() > 0.1


def test_plan_from_the_mask_uses_only_the_masked_colours():
    img, mask = sky_and_field()
    plan = plan_transfer(img, COLOURS, source_shares=SHARES, mask=mask)
    # Every cluster of the plan is blue (b* well below 0): the field's greens (a* well below 0) are not in it.
    assert (plan.centres[:, 2] < -30).all()
    whole = plan_transfer(img, COLOURS, source_shares=SHARES)
    assert (whole.centres[:, 1] < -30).any()


def test_planning_on_the_mask_gives_the_sky_the_whole_palette():
    # Planned on the whole picture, the sky gets only its half of the palette's mass; planned on the mask the
    # sky alone is matched with the whole palette, so it takes on the palette's main colour, as a sky-only
    # picture would.
    img, mask = sky_and_field()
    alone = transfer(img[:16], COLOURS, source_shares=SHARES, smooth=False)
    masked = transfer(img, COLOURS, source_shares=SHARES, mask=mask, plan_on="mask", smooth=False)
    whole = transfer(img, COLOURS, source_shares=SHARES, mask=mask, plan_on="picture", smooth=False)
    np.testing.assert_allclose(masked[:16], alone, atol=1e-9)
    assert np.abs(whole[:16] - alone).max() > 0.05


def test_default_still_plans_on_the_whole_picture():
    img, mask = sky_and_field()
    np.testing.assert_array_equal(transfer(img, COLOURS, mask=mask), transfer(img, COLOURS, mask=mask, plan_on="picture"))


def test_soft_masks_sample_where_at_least_half():
    img, mask = sky_and_field()
    soft = mask * 0.6 + 0.0
    np.testing.assert_allclose(plan_transfer(img, COLOURS, mask=soft).shifts, plan_transfer(img, COLOURS, mask=mask).shifts)


def test_mask_planning_is_checked():
    img, mask = sky_and_field()
    with pytest.raises(ValueError, match="plan_on"):
        transfer(img, COLOURS, mask=mask, plan_on="sky")
    with pytest.raises(ValueError, match="needs a mask"):
        transfer(img, COLOURS, plan_on="mask")
    with pytest.raises(ValueError, match="selects no"):
        transfer(img, COLOURS, mask=np.full((32, 32), 0.4), plan_on="mask")
    with pytest.raises(ValueError, match="one picture"):
        plan_transfer([img, img], COLOURS, mask=mask)
    rgba = np.concatenate([img, np.zeros((32, 32, 1))], -1)   # fully transparent: nothing to plan from
    with pytest.raises(ValueError, match="selects no"):
        plan_transfer(rgba, COLOURS, mask=mask)
