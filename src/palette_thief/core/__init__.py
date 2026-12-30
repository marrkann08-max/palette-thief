"""k-means colour palettes, from scratch, in a perceptual colour space.

RGB distances don't match what eyes see: two greens can be far apart in RGB
and look the same, while a small RGB step in the blues is very visible.
CIELAB is built so that equal distances look roughly equally different, so
clustering pixels in Lab gives palettes that look more like the picture.

Every image here is a float array of shape (height, width, 3) with values in [0, 1].

The algorithms live in one module each (see docs/ARCHITECTURE.md); this package gathers their names, so
``from palette_thief.core import X`` works for everything that was in the single ``core.py`` before. A test or
benchmark that swaps a name for its own must swap it in the module that uses it (``palette_thief.core.recolour``
for ``_CHUNK``, say), not here.
"""
from __future__ import annotations

from ..errors import InvalidImageError, InvalidOptionError, InvalidPaletteError  # noqa: F401
from .bands import (  # noqa: F401
    _THREADS_MAX,
    _check_threads,
    _in_bands,
    _index_type,
    _output,
    _pixels,
    _with_alpha,
)
from .clustering import (  # noqa: F401
    _AUTO_DISTINCT,
    _AUTO_K_MAX,
    _AUTO_MIN_SHARE,
    _RESTART_GAIN,
    _RESTART_MAX,
    _VIVID_CHROMA,
    _VIVID_POWER,
    _lloyd,
    _sq_dists,
    _wide_colours,
    choose_k,
    kmeans,
    kmeans_pp_init,
    palette,
)
from .colourspace import (  # noqa: F401
    _GAMUT_JND,
    _GAMUT_STEPS,
    _M,
    _M_INV,
    _OK_M1,
    _OK_M1_INV,
    _OK_M2,
    _OK_M2_INV,
    _SPACES,
    _WHITE,
    _encode,
    _float,
    _lab_to_linear,
    _linear_to_oklab,
    _map_into_gamut,
    _oklab_to_linear,
    _sq_dists_rows,
    lab_to_rgb,
    oklab_to_rgb,
    rgb_to_lab,
    rgb_to_oklab,
)
from .difference import (  # noqa: F401
    ciede2000,
    delta_e,
)
from .filtering import (  # noqa: F401
    _bilinear_rows,
    _box,
    _guided_coeffs,
    _shrink,
    _stretch_axis,
    _stretch_columns,
    _stretch_rows,
    guided_filter,
)
from .matching import (  # noqa: F401
    _LIGHTNESS_WEIGHT,
    _MATCH_REG,
    _MATCHES,
    _cluster_shifts,
    _is_matching_plugin,
    _match_names,
)
from .recolour import (  # noqa: F401
    _CHUNK,
    _GUIDE_EPS,
    _GUIDE_SIDE,
    _POSTERISE_CHUNK,
    _TRANSFER_GAMUTS,
    TransferPlan,
    _blended_shift,
    _check_plan_options,
    _fits,
    _from_lab,
    _keep_unmasked,
    _masked,
    _plan_from_sample,
    _result,
    colour_mask,
    plan_transfer,
    posterise,
    transfer,
    transfer_frames,
)
from .regions import (  # noqa: F401
    _REGION_MAX,
    _REGION_MIN,
    _REGION_SAME,
    _components,
    _regions,
)
from .sampling import (  # noqa: F401
    _REGION_SIDE,
    _distinct,
    _pooled_sample,
    _positions,
    _thumbnail,
    _Thumbnails,
    sample_pixels,
)
from .transport import (  # noqa: F401
    _SOLVERS,
    _exact,
    _logsumexp,
    _partial,
    _round_to_marginals,
    _sinkhorn,
    _unbalanced,
    transport_plan,
)
from .validation import (  # noqa: F401
    _as_image,
    _check_colours,
    _check_image,
    _check_mask,
)

__all__ = [
    "rgb_to_lab",
    "lab_to_rgb",
    "rgb_to_oklab",
    "oklab_to_rgb",
    "kmeans",
    "kmeans_pp_init",
    "sample_pixels",
    "palette",
    "posterise",
    "transfer",
    "guided_filter",
    "delta_e",
    "ciede2000",
]
