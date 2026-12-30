"""Repainting pictures: ``posterise``, ``TransferPlan``, ``plan_transfer``, ``transfer``, ``transfer_frames``
and ``colour_mask``."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..errors import InvalidOptionError, InvalidPaletteError
from .bands import _check_threads, _in_bands, _index_type, _output, _pixels, _with_alpha
from .clustering import kmeans
from .colourspace import _mm, lab_to_rgb, rgb_to_lab
from .filtering import _guided_coeffs, _shrink, _stretch_columns, _stretch_rows
from .matching import _MATCHES, _cluster_shifts, _is_matching_plugin, _match_names
from .regions import _regions
from .sampling import _distinct, _pooled_sample, _positions, _Thumbnails
from .validation import _as_image, _check_colours, _check_mask

# Pixels processed at once in whole-image steps, so big photos don't need gigabytes of memory.
_CHUNK = 1 << 18
_POSTERISE_CHUNK = 1 << 16


# Guided-filter edge threshold for transfer, in (lightness / 100) squared: a
# lightness step of about 5 or more is treated as an edge, smaller wobbles as grain.
_GUIDE_EPS = 3e-3
# transfer() smooths its colour shifts on a copy at most this many pixels across.
_GUIDE_SIDE = 512


def posterise(img: np.ndarray, colours: np.ndarray, dither: str | None = None, threads: int | str | None = "auto") -> np.ndarray:
    """Repaint every pixel with its nearest palette colour (measured in Lab). Alpha, if any, is kept.

    ``dither`` mixes the palette colours in a fine pattern so each area keeps its average colour, instead of
    flat bands: ``"floyd-steinberg"`` (error diffusion), ``"bayer"`` (an ordered 8 x 8 cross-hatch) or
    ``"blue-noise"`` (ordered, with a grain that has no visible pattern). The error is measured and spread in
    CIELAB, so it is spread as it is seen; see ``palette_thief.dither`` for the methods. The result uses only
    the palette's colours and is the same on every run. ``None`` (the default) does not dither.

    ``threads`` works through the picture in bands on that many threads (``None``: one per CPU, up to 8;
    ``"auto"``, the default: one below 4 megapixels, one per CPU from there), with the same result, bit for bit, as
    on one; Floyd-Steinberg dithering always runs on one.
    """
    rgb, alpha = _as_image(img)
    colours = _check_colours(colours)
    threads = _check_threads(threads, rgb.shape[0] * rgb.shape[1])
    if dither is not None:
        from .. import dither as _dither

        if dither not in _dither.METHODS:
            raise InvalidOptionError(f"dither must be None or one of {', '.join(_dither.METHODS)}")
        pal = rgb_to_lab(colours)
        h, w = rgb.shape[:2]
        if dither == "floyd-steinberg":
            idx = _dither.floyd_steinberg(rgb_to_lab(rgb), pal)
        else:
            idx = np.empty((h, w), dtype=_index_type(len(colours)))
            band = max(1, _CHUNK // (4 * w))

            def rows(y: int) -> None:
                idx[y:y + band] = _dither.ordered(rgb_to_lab(rgb[y:y + band]), pal, dither, slice(y, min(h, y + band)))

            _in_bands(rows, range(0, h, band), threads)
        full, res = _output(rgb.shape, alpha, colours.dtype)
        idx = idx.reshape(-1)
        for i in range(0, len(idx), _CHUNK):
            res[i:i + _CHUNK] = colours[idx[i:i + _CHUNK]]
        return full
    # Nearest colour by |x - c|^2 = |x|^2 - 2 x.c + |c|^2; |x|^2 is the same for every c, so one
    # small matrix product per chunk finds it. In float32, like transfer's full-size pass: a pixel
    # can only change where two palette colours are equally close to within about 1e-5.
    pal = rgb_to_lab(colours).astype(np.float32)
    weights, bias = -2 * pal.T, (pal * pal).sum(1)
    full, res = _output(rgb.shape, alpha, colours.dtype)

    # Each chunk's colours go straight into the result, which exists from the start, so the chunks are smaller than
    # elsewhere: their working arrays (about 60 bytes a pixel) sit on top of it.
    def chunk(i: int) -> None:
        nearest = (_mm(rgb_to_lab(_pixels(rgb, i, i + _POSTERISE_CHUNK).astype(np.float32)), weights) + bias).argmin(1)
        np.take(colours, nearest, axis=0, out=res[i:i + _POSTERISE_CHUNK], mode="clip")

    _in_bands(chunk, range(0, len(res), _POSTERISE_CHUNK), threads)
    return full


def _blended_shift(lab: np.ndarray, centres: np.ndarray, shift: np.ndarray) -> np.ndarray:
    # A soft blend between nearby clusters avoids hard edges. The weights only need each squared distance less the
    # nearest one, so |x - c|^2 = |x|^2 - 2 x.c + |c|^2 drops |x|^2: one matrix product, no (n, k, d) array.
    d = (centres * centres).sum(1) - 2 * _mm(lab, centres.T)
    d -= d.min(1, keepdims=True)
    np.negative(d, out=d)
    d /= 60.0
    w = np.exp(d, out=d)
    w /= w.sum(1, keepdims=True)
    return _mm(w, shift)


_TRANSFER_GAMUTS = ("map", "clip", "p3")


def _from_lab(lab: np.ndarray, gamut: str) -> np.ndarray:
    if gamut == "p3":
        from ..wide import lab_to_wide

        return lab_to_wide(lab, "p3")
    return lab_to_rgb(lab, gamut)


def _result(out: np.ndarray, alpha, gamut: str) -> np.ndarray:
    res = _with_alpha(out, alpha)
    if gamut == "p3":
        from ..wide import WideImage

        return WideImage(res)
    return res


@dataclass(frozen=True)
class TransferPlan:
    """How ``transfer`` moves a picture's colours: its clusters in Lab and each one's offset.

    Made by ``plan_transfer``. ``apply`` repaints any picture with it, so one plan made from a
    whole clip repaints every frame the same way and nothing flickers.
    """

    centres: np.ndarray   # (n, 3) the target's colour clusters, in CIELAB; (n, 5) with their place when spatial
    shifts: np.ndarray    # (n, 3) each cluster's offset in CIELAB, already scaled by strength and lightness
    spatial: float = 0.0  # how much a pixel's place counts against its colour in choosing its clusters
    # the plan_transfer options it was made with (k, seed, strength, match, lightness, spatial, strictness, fraction),
    # when known; recorded in saved plans, and not part of what makes two plans equal
    options: Mapping | None = field(default=None, compare=False, repr=False)

    def __post_init__(self):
        # Frozen means frozen: the arrays are read-only copies, so changing the caller's arrays (or writing into
        # plan.shifts) can't quietly change how a plan already made repaints.
        for name in ("centres", "shifts"):
            a = np.array(getattr(self, name), dtype=float)
            a.setflags(write=False)
            object.__setattr__(self, name, a)

    def to_dict(self) -> dict:
        """The plan as plain JSON-ready values: ``plans.plan_to_dict``."""
        from ..plans import plan_to_dict

        return plan_to_dict(self)

    def save(self, path: str | Path) -> Path:
        """Write the plan to ``path`` as JSON (``plans.save_plan``); ``TransferPlan.load`` reads it back exactly."""
        from ..plans import save_plan

        return save_plan(self, path)

    @classmethod
    def from_dict(cls, d: Mapping) -> TransferPlan:
        """The plan ``to_dict`` wrote (or its JSON, parsed), checked: ``plans.plan_from_dict``."""
        from ..plans import plan_from_dict

        return cls._from_file(plan_from_dict(d))

    @classmethod
    def load(cls, path: str | Path) -> TransferPlan:
        """Read a plan ``save`` (or ``plans.save_plan``) wrote. ``apply`` repaints exactly as the saved plan did."""
        from ..plans import load_plan

        return cls._from_file(load_plan(path))

    @classmethod
    def _from_file(cls, f) -> TransferPlan:
        return cls(f.centres, f.shifts, f.spatial, f.options)

    @classmethod
    def fit(cls, target, source_colours, **options) -> TransferPlan:
        """``plan_transfer(target, source_colours, **options)``. ``source_colours`` can also be a ``Palette``,
        whose shares are then used."""
        from ..api import Palette

        if isinstance(source_colours, Palette):
            if options.get("source_shares") is not None:
                raise InvalidOptionError("a Palette brings its own shares; use palette.with_shares(...) to change them")
            options = {**options, "source_shares": source_colours.shares}
            source_colours = source_colours.colours
        return plan_transfer(target, source_colours, **options)

    def shift_of(self, lab: np.ndarray, xy: np.ndarray | None = None) -> np.ndarray:
        """Each Lab colour's offset: a soft blend of the offsets of the clusters nearest to it.

        For a spatial plan, ``xy`` is each pixel's place (``_positions``), and nearness counts place too."""
        if self.spatial:
            if xy is None:
                raise InvalidOptionError("a spatial plan needs each pixel's position")
            lab = np.concatenate([lab, xy * self.spatial], -1)
        return _blended_shift(lab, self.centres, self.shifts)

    def apply(self, img: np.ndarray, smooth: bool = True, gamut: str = "map", mask: np.ndarray | None = None,
              threads: int | str | None = "auto") -> np.ndarray:
        """Repaint ``img`` with this plan; see ``transfer`` for ``smooth``, ``gamut``, ``mask`` and ``threads``."""
        if gamut not in _TRANSFER_GAMUTS:
            raise InvalidOptionError("gamut must be 'map', 'clip' or 'p3'")
        target, alpha = _as_image(img)
        h, w = target.shape[:2]
        threads = _check_threads(threads, h * w)
        m = None if mask is None else _check_mask(mask, h, w)
        if not np.any(self.shifts) and _fits(target, gamut):
            # Nothing moves (strength 0): the picture as it is, not through a Lab round trip.
            return _result(target.copy(), alpha, gamut)
        full, res = _output(target.shape, alpha, target.dtype)
        out = res.reshape(h, w, 3)

        if not smooth or min(h, w) < 8:
            mflat = None if m is None else m.reshape(-1, 1)

            def chunk(i: int) -> None:
                lab = rgb_to_lab(_pixels(target, i, i + _CHUNK))
                xy = _positions(np.arange(i, min(i + _CHUNK, len(res))), h, w) if self.spatial else None
                off = self.shift_of(lab, xy)
                if mflat is not None:
                    off *= mflat[i:i + _CHUNK]
                res[i:i + _CHUNK] = _from_lab(lab + off, gamut)

            _in_bands(chunk, range(0, len(res), _CHUNK), threads)
            _keep_unmasked(out, target, m)
            return _result(full, None, gamut)

        s = max(1, -(-max(h, w) // _GUIDE_SIDE))
        small = rgb_to_lab(_shrink(target, s))
        hs, ws = small.shape[:2]
        xy = None
        if self.spatial:   # each small pixel's centre, in the full picture's coordinates
            gy, gx = np.mgrid[0:hs, 0:ws]
            scale = 100.0 / max(h, w)
            xy = np.stack([((gx + 0.5) * w / ws) * scale, ((gy + 0.5) * h / hs) * scale], -1).reshape(-1, 2)
        offset = self.shift_of(small.reshape(-1, 3), xy).reshape(hs, ws, 3)
        a, b = _guided_coeffs(small[..., 0] / 100, offset, max(2, round(min(hs, ws) / 100)), _GUIDE_EPS)
        # Full size, in float32 (a result within 1e-5 of float64, far below one 8-bit step): stretch the
        # small coefficient maps across once, then each band only blends two rows of them.
        wide = _stretch_columns(np.concatenate([a, b], -1).astype(np.float32), w)
        band = max(1, _CHUNK // w)

        def rows(y: int) -> None:
            y1 = min(h, y + band)
            lab = rgb_to_lab(target[y:y1].astype(np.float32))
            ab = _stretch_rows(wide, h, y, y1)
            off = ab[..., :3] * (lab[..., :1] / 100) + ab[..., 3:]
            if m is not None:
                off *= m[y:y1, :, None]
            lab += off
            out[y:y1] = _from_lab(lab, gamut)

        _in_bands(rows, range(0, h, band), threads)
        _keep_unmasked(out, target, m)
        return _result(full, None, gamut)


def _fits(rgb: np.ndarray, gamut: str) -> bool:
    """Whether every colour is already inside ``gamut``, so a zero shift leaves it exactly as it is."""
    if gamut == "p3":
        from ..wide import in_display_p3

        return bool(in_display_p3(rgb, tol=1e-7).all())
    return bool(rgb.min() >= 0 and rgb.max() <= 1)


def _keep_unmasked(out: np.ndarray, target: np.ndarray, m: np.ndarray | None) -> np.ndarray:
    """Pixels the mask leaves alone (0) exactly as they were, not just through a Lab round trip."""
    if m is not None:
        np.copyto(out, target, where=(m == 0)[..., None])
    return out


def plan_transfer(target, source_colours: np.ndarray, k: int | None = None, seed: int = 0, strength: float = 1.0,
                  source_shares: np.ndarray | None = None, match: str = "transport", lightness: float = 0.5,
                  count: int | None = None, spatial: float = 0.0, mask: np.ndarray | None = None,
                  strictness: float = 1.0, fraction: float = 0.8) -> TransferPlan:
    """Decide how ``transfer`` will move each of the target's colours, without repainting anything.

    ``target`` is a picture, or a sequence of pictures (such as a video's frames) whose colours
    are pooled, so one plan suits them all. The other arguments are ``transfer``'s.

    ``target`` can also be an iterator that yields frames one at a time (``iter_frames``), given
    ``count``, its number of frames: then only a small sample of each frame is kept, so a long
    video is planned in little memory. The plan is the same as from a list of the same frames.

    ``mask`` (one picture only; its height and width, 0 to 1) plans from part of the picture: only the pixels
    where the mask is at least 0.5 are sampled, so the plan is made for the colours there (see ``transfer``'s
    ``plan_on``).
    """
    _check_plan_options(strength, match, lightness, spatial, strictness, fraction)
    if mask is not None:
        target = _masked(target, mask)
    thumbs = _Thumbnails() if spatial else None
    sample = _pooled_sample(target, 6000, seed, count, thumbs)
    return _plan_from_sample(sample, thumbs, source_colours, k, seed, strength, source_shares, match, lightness, spatial,
                             strictness, fraction)


def _check_plan_options(strength: float, match: str, lightness: float, spatial: float, strictness: float, fraction: float):
    if not 0 <= strength <= 1:
        raise InvalidOptionError("strength must be between 0 (unchanged) and 1 (full transfer)")
    if match not in _MATCHES and not _is_matching_plugin(match):
        raise InvalidOptionError(f"match must be one of {', '.join(_match_names())}")
    if not 0 <= lightness <= 1:
        raise InvalidOptionError("lightness must be between 0 (keep the target's) and 1 (follow the palette's)")
    if not 0 <= spatial <= 2:
        raise InvalidOptionError("spatial must be between 0 (colour only) and 2")
    if not (np.isfinite(strictness) and strictness > 0):
        raise InvalidOptionError("strictness must be a positive number")
    if not 0 < fraction <= 1:
        raise InvalidOptionError("fraction must be in (0, 1]: the share of the picture that moves")


def _masked(target, mask) -> np.ndarray:
    """``target`` with the pixels where ``mask`` is below 0.5 made transparent, so sampling skips them."""
    if not isinstance(target, np.ndarray) or target.ndim not in (2, 3):
        raise InvalidOptionError("a mask plans from one picture, not a sequence of them")
    rgb, alpha = _as_image(target)
    m = _check_mask(mask, *rgb.shape[:2]) >= 0.5
    keep = m if alpha is None else m & (alpha >= 0.5)
    if not keep.any():
        raise InvalidOptionError("the mask selects no (opaque) pixels to plan from: it is below 0.5 everywhere")
    out = np.concatenate([np.asarray(rgb), keep[..., None].astype(rgb.dtype)], -1)
    from ..wide import WideImage

    return WideImage(out) if isinstance(target, WideImage) else out


def _plan_from_sample(sample: np.ndarray, thumbs: _Thumbnails | None, source_colours, k: int | None, seed: int, strength: float,
                      source_shares, match: str, lightness: float, spatial: float, strictness: float = 1.0,
                      fraction: float = 0.8) -> TransferPlan:
    """``plan_transfer`` from pixels already sampled (and, when spatial, the pictures' thumbnails)."""
    source_colours = _check_colours(source_colours)
    if k is None:
        k = len(source_colours)
    if not isinstance(k, (int, np.integer)) or isinstance(k, bool) or k < 1:
        raise InvalidOptionError("k must be a whole number, at least 1 (or None, for one cluster per source colour)")
    if k != len(source_colours):
        raise InvalidOptionError("k must match the number of source colours")
    if source_shares is None:
        shares = np.full(k, 1 / k)
    else:
        shares = np.asarray(source_shares, dtype=float).reshape(-1)
        if len(shares) != k or not np.all(np.isfinite(shares)) or shares.min() < 0 or not shares.max() > 0:
            raise InvalidPaletteError("source_shares must be one non-negative number per source colour, not all zero")
        shares = shares / shares.max()   # first, so shares near the float limit don't sum to infinity
        shares = shares / shares.sum()
    # A target with fewer distinct colours than the palette gets fewer clusters.
    kt = min(k, len(_distinct(sample)[1]))
    centres, labels, _ = kmeans(rgb_to_lab(sample), kt, seed=seed, restarts="auto")
    mass = np.bincount(labels, minlength=kt).astype(float)
    if spatial and kt > 1:
        # Regions, not just colours: each connected area of a colour is matched on its own, so one colour in
        # two places (a sky and its reflection) can go two ways. An exact plan is sparse, so most regions
        # take a single palette colour and none is split into a patchwork.
        assert thumbs is not None
        centres, mass = _regions(thumbs, centres, spatial)
    elif spatial:   # a one-colour target: one region, wherever it is
        centres = np.concatenate([centres, np.full((1, 2), 50.0 * spatial)], 1)
    scale = np.array([lightness, 1.0, 1.0]) * strength
    shift = _cluster_shifts(centres[:, :3], mass, rgb_to_lab(source_colours), shares, match, strictness, fraction) * scale
    options = {"k": int(k), "seed": int(seed), "strength": float(strength), "match": match, "lightness": float(lightness),
               "spatial": float(spatial), "strictness": float(strictness), "fraction": float(fraction)}
    return TransferPlan(centres, shift, spatial, options)


def transfer(target: np.ndarray, source_colours: np.ndarray, k: int | None = None, seed: int = 0,
             smooth: bool = True, strength: float = 1.0, source_shares: np.ndarray | None = None,
             match: str = "transport", lightness: float = 0.5, gamut: str = "map",
             mask: np.ndarray | None = None, spatial: float = 0.0, plan_on: str = "picture",
             strictness: float = 1.0, fraction: float = 0.8, threads: int | str | None = "auto") -> np.ndarray:
    """Repaint ``target`` with another picture's palette, keeping its shading.

    Cluster the target into the same number of colours, decide which palette
    colour each cluster becomes, and shift every pixel by its cluster's offset
    in Lab, so texture and shading survive.

    ``match`` decides the pairing:

    - ``"transport"`` (the default): optimal transport between the target's
      clusters and the palette, weighted by how much of each picture every
      colour covers (``source_shares``, from ``palette``; equal if not given).
      A sky that fills half the target can't all become a colour that covers
      5% of the source: it is shared out, and each cluster moves to the
      average of the colours it receives. The cost of moving a cluster is its
      Lab distance, with lightness counted three times, so shading order mostly
      survives.
    - ``"sinkhorn"``: entropy-regularised transport (see ``transport_plan``).
      Each cluster receives a blend of the nearby palette colours rather than
      the cheapest split, so clusters that sit close together move more
      alike: softer, with less risk of two similar shades being sent to very
      different colours, at some cost in colour fidelity.
    - ``"rank"``: 0.1's pairing by lightness rank, darkest with darkest. It
      ignores how much of each picture a colour covers.
    - ``"unbalanced"``: entropic unbalanced transport (Chizat et al. 2018;
      see ``transport_plan``). Like ``"sinkhorn"``, but the palette's shares
      are a preference rather than a rule: ``strictness`` (above 0; default 1)
      is what a departure from them costs, in units of the mean matching
      cost. Low values let each cluster go to the palette colours nearest to
      it whatever their shares (a picture that is mostly blue stays mostly
      blue even if the palette is mostly orange); high values approach
      ``"sinkhorn"``, which follows the shares exactly.
    - ``"partial"``: exact partial transport (Figalli 2010). Only ``fraction``
      (0 to 1; default 0.8) of the picture is matched with the palette, the
      part that is cheapest to move; the rest keeps its colour. A colour far
      from every palette colour (a red coat in a palette of blues and greens)
      is left as it is instead of being forced onto one. A cluster that is
      partly matched moves partly, in proportion.

    ``lightness`` (0 to 1) is how far lightness follows the palette, while hue
    and colourfulness move all the way. A photo's shading lives in its
    lightness, and matching it fully can turn a bright sky dark because the
    source is dark; 0.5, the default, keeps most of the shading. ``match="rank",
    lightness=1`` is 0.1's pairing.

    Each pixel's shift blends the shifts of its nearest clusters. On a noisy
    pixel that blend flickers, and a high-contrast palette turns the flicker
    into speckle. With ``smooth`` (the default) the shift field goes through a
    guided filter steered by the picture's own lightness, so shifts change at
    the picture's edges but not on its grain. The filter runs on a copy at
    most about 512 pixels across and is scaled back up (He and Sun's fast
    guided filter, 2015), so memory stays small for large photos.

    ``strength`` scales every shift: 0 leaves the picture as it is, 1 moves each
    cluster all the way. Values between trade colour fidelity for the
    picture's own look (see benchmarks/photos.md).

    ``spatial`` (0 to 2; 0, the default, ignores where colours are) makes the
    transfer aware of regions. Each connected area of a colour in the target
    is matched to the palette on its own, so the same colour in two parts of
    the picture (a sky and its reflection in water, a wall in sun and in
    shade) can become different palette colours. An exact plan is sparse, so
    most regions take one palette colour rather than a blend. Each pixel then
    follows the regions nearest to it in colour and in place; place is
    measured with the longest side running 0 to 100, scaled by ``spatial``,
    so at 1 crossing the picture counts like a 100-unit change in colour.

    ``mask`` (an array of the picture's height and width, 0 to 1) limits the
    repaint to part of the picture: 1 repaints fully, 0 leaves the pixel as it
    is. ``colour_mask`` builds one from a colour picked in the picture.
    Pixels where the mask is 0 are returned exactly as they were. By default
    (``plan_on="picture"``) the plan still comes from the whole picture's
    colours; ``plan_on="mask"`` plans from the pixels where the mask is at
    least 0.5 only, so recolouring just the sky matches the sky's own colours
    with the palette, rather than the sky's share of a plan made for
    everything.

    The steps that decide each cluster's move are ``plan_transfer``; this
    function is ``plan_transfer(...).apply(...)``. Planning once and applying
    the plan to many frames keeps a video from flickering.

    Some shifted colours fall outside what a screen can show. ``gamut="map"``
    (the default) brings them back keeping their hue and lightness, giving up
    only colourfulness (CSS Color 4's gamut mapping); ``"clip"`` clips each
    channel, as 0.1 did, which keeps the colour error lowest on average but
    can turn hues (see the numbers in BENCHMARKS.md). ``"p3"`` maps into
    Display P3 instead and returns a ``WideImage`` (extended sRGB), keeping the
    colours beyond sRGB that wide-gamut screens show; ``save_image`` writes it
    with a Display P3 profile.

    ``threads`` repaints the full-size picture in bands on that many threads
    (``None``: one per CPU, up to 8; ``"auto"``, the default: one below 4
    megapixels, where threads save little, and one per CPU from there). The
    result is the same, bit for bit, as on one thread. Each extra thread holds one more band of work in memory:
    about 16 MB, or about 4 MB per cluster with ``smooth=False`` (190 MB more
    a thread at ``k=48``).
    """
    if gamut not in _TRANSFER_GAMUTS:
        raise InvalidOptionError("gamut must be 'map', 'clip' or 'p3'")
    if plan_on not in ("picture", "mask"):
        raise InvalidOptionError("plan_on must be 'picture' or 'mask'")
    if plan_on == "mask" and mask is None:
        raise InvalidOptionError("plan_on='mask' needs a mask")
    plan = plan_transfer(target, source_colours, k=k, seed=seed, strength=strength, source_shares=source_shares,
                         match=match, lightness=lightness, spatial=spatial, mask=mask if plan_on == "mask" else None,
                         strictness=strictness, fraction=fraction)
    return plan.apply(target, smooth=smooth, gamut=gamut, mask=mask, threads=threads)


def transfer_frames(frames, source_colours: np.ndarray, source_shares: np.ndarray | None = None, smooth: bool = True,
                    gamut: str = "map", scenes: bool | float = False, **options):
    """Repaint a sequence of frames (a video, an animation) with one plan, so colours don't flicker.

    Repainting each frame on its own clusters each frame afresh, and the clusters (and so the
    colours) jump a little from frame to frame. Here the plan is made once from all the frames'
    pooled colours and applied to every frame. ``frames`` is a list of pictures; ``options``
    are ``plan_transfer``'s. Yields the repainted frames in order.

    ``scenes=True`` makes one plan per scene instead, splitting the frames where the picture cuts
    to another scene (``scene_cuts``), so each scene is matched with the palette on its own colours
    and stays steady within itself. A number instead of ``True`` is a fixed cut threshold.
    """
    from ..temporal import _frame_plans

    frames = list(frames)
    plan_of = _frame_plans(frames, source_colours, source_shares, scenes=scenes, **options)
    for i, frame in enumerate(frames):
        yield plan_of(i).apply(frame, smooth=smooth, gamut=gamut)


def colour_mask(img: np.ndarray, colour, tolerance: float = 15.0, softness: float = 10.0) -> np.ndarray:
    """A mask for ``transfer`` selecting the parts of a picture near ``colour`` (RGB in [0, 1]).

    Pixels within ``tolerance`` (CIELAB distance; about 2.3 is just noticeable) get 1, those
    more than ``tolerance + softness`` away get 0, with a smooth ramp between so the edit has
    no hard edge. Returns floats of the picture's height and width.
    """
    if tolerance < 0 or softness < 0:
        raise InvalidOptionError("tolerance and softness must not be negative")
    rgb, _ = _as_image(img)
    target = rgb_to_lab(_check_colours(np.reshape(colour, (1, 3))))[0].astype(np.float32)
    h, w = rgb.shape[:2]
    out = np.empty(h * w, dtype=np.float32)
    flat = rgb.reshape(-1, 3)
    for i in range(0, len(flat), _CHUNK):
        d = np.sqrt(((rgb_to_lab(flat[i:i + _CHUNK].astype(np.float32)) - target) ** 2).sum(1))
        t = np.clip((tolerance + softness - d) / max(softness, 1e-6), 0, 1)
        out[i:i + _CHUNK] = t * t * (3 - 2 * t)   # smoothstep
    return out.reshape(h, w)
