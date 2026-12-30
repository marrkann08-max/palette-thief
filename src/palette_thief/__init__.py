"""Palette Thief: steal the colours of one picture and repaint another with them.

Pictures are NumPy arrays of floats in [0, 1], shaped (height, width, 3), or (height, width, 4)
with transparency. Colours are RGB triples in [0, 1].

## Quick start

```python
from palette_thief import load_image, palette, transfer, save_image, export

# As many colours as a person would tell apart:
colours, shares = palette(load_image("sunset.jpg"), k="auto")
# Also "tailwind", "tokens", "scss", "json", "gpl" or "svg":
print(export(colours, shares, "css", name="sunset"))

forest = load_image("forest.jpg")
save_image(transfer(forest, colours, source_shares=shares), "forest-at-sunset.png")
```

## What is here

- **Palette objects**: `Palette` (colours, shares, gamut and where they came from, as one immutable value:
  `Palette.from_image`, `.from_file` and `.from_hex`; `.save` and `.export` in every format; `.transfer`, `.plan`).
- **Saved plans**: `fit_plan` (`plan_transfer` that remembers its options), `PlanFile`, `save_plan`, `load_plan`,
  `plan_to_dict`, `plan_from_dict` (versioned JSON, exact to the bit).
- **Plugins**: the module `palette_thief.plugins` holds the clustering and matching methods by name; add your own
  with a decorator or a package entry point (`Palette.from_image(..., method="name")`).
- **Errors**: `PaletteThiefError` and its kinds `InvalidImageError`, `InvalidPaletteError`, `InvalidOptionError`,
  `UnsupportedFormatError`, `PlanFormatError` (all also `ValueError`), `UnreadableFileError` (also `OSError`), its kind
  `MissingFileError` (also `FileNotFoundError`) and `PluginError` (also `RuntimeError`).
- **Palettes**: `palette` (k-means++ in CIELAB; `k="auto"`, `vivid`, several pictures at once),
  `choose_k`, `kmeans`.
- **Recolouring**: `transfer` (optimal transport, guided-filter smoothing, gamut mapping, masks),
  `plan_transfer` and `TransferPlan` (plan once, apply to many pictures), `transfer_frames`
  (video without flicker), `colour_mask` (select part of a picture by colour), `posterise` (with
  optional dithering in CIELAB).
- **Video**: `scene_cuts` (where a video cuts to a new scene), `plan_scenes` (one plan per scene, in
  one pass), `temporal_flicker` (how much a repaint changes frame-to-frame colour change).
- **Design**: `contrast_ratio`, `contrast_table`, `readable`, `best_text_colour`, `best_contrast`,
  `relative_luminance` (WCAG 2.2), `harmonies` (OKLCh).
- **Colour science**: `rgb_to_lab`, `lab_to_rgb` (with CSS Color 4 gamut mapping), `rgb_to_oklab`,
  `oklab_to_rgb`, `ciede2000`, `delta_e`, `transport_plan` (exact optimal transport, Sinkhorn, unbalanced or partial),
  `guided_filter`.
- **Colour difference**: `colour_difference` (CIE76, CIE94, CIEDE2000, CMC l:c, CAM16-UCS), `lab_to_cam16_ucs`;
  for pictures `picture_difference`, `sliced_wasserstein`, `gamut_clipping`, `quantisation_error`.
- **Colour vision**: `simulate_cvd`, `cvd_matrix` (protan, deutan and tritan vision, Machado et al. 2009),
  `cvd_confusions` and `CvdPair` (palette colours that become hard to tell apart).
- **Gamut pictures**: `gamut_svg` (a palette in the CIE 1931 xy diagram, with the sRGB and Display P3
  gamuts), `hue_wheel_svg` (OKLCh hue and chroma), `chromaticity`.
- **Wide gamut**: `WideImage` (pictures and palettes with colours beyond sRGB, in extended sRGB),
  `to_display_p3`, `from_display_p3`; `palette(..., gamut="p3")` and `transfer(..., gamut="p3")`.
- **Files**: `load_image`, `save_image`, `load_frames`, `save_frames`, `iter_frames`, `frame_info` and
  `transfer_animation` (long animations, one frame in memory at a time), `to_srgb` (colour profiles), `export` and `FORMATS`,
  `to_ase` (Adobe Swatch Exchange), `to_hex`. Pictures that can only be read approximately warn with
  `PaletteThiefWarning`, or raise `StrictModeError` with `load_image(..., strict=True)`.
- **Limits for untrusted files**: `Limits` (pixels, frames, colour profile and file size), set per call
  (`load_image(..., limits=...)`), per block (`palette_thief.limits.using(...)`) or for the process.

## Stability

The public API is exactly the names in `__all__`, listed above. From 1.0 they follow semantic
versioning: no breaking change without a major version. Until then, breaking changes are listed in
the changelog with the way to get the old behaviour back. Anything starting with an underscore,
and the modules' other contents, can change at any time.

The command line (`palette-thief --help`), the browser app and the JavaScript package
(`npm install palette-thief`) are built on the same functions; the tests check the JavaScript
against this package.
"""
from importlib.metadata import PackageNotFoundError, version

from .api import Palette
from .core import (
    TransferPlan,
    choose_k,
    ciede2000,
    colour_mask,
    delta_e,
    guided_filter,
    kmeans,
    lab_to_rgb,
    oklab_to_rgb,
    palette,
    plan_transfer,
    posterise,
    rgb_to_lab,
    rgb_to_oklab,
    transfer,
    transfer_frames,
    transport_plan,
)
from .design import best_contrast, best_text_colour, contrast_ratio, contrast_table, harmonies, readable, relative_luminance
from .errors import (
    InvalidImageError,
    InvalidOptionError,
    InvalidPaletteError,
    MissingFileError,
    PaletteThiefError,
    PlanFormatError,
    PluginError,
    UnreadableFileError,
    UnsupportedFormatError,
)
from .export import FORMATS, export, to_ase, to_hex
from .gamutplot import chromaticity, gamut_svg, hue_wheel_svg
from .imageio import frame_info, iter_frames, load_frames, load_image, save_frames, save_image, to_srgb, transfer_animation
from .limits import Limits
from .metrics import colour_difference, gamut_clipping, lab_to_cam16_ucs, picture_difference, quantisation_error, sliced_wasserstein
from .temporal import plan_scenes, scene_cuts, temporal_flicker
from .vision import CvdPair, cvd_confusions, cvd_matrix, simulate_cvd
from .warnings import PaletteThiefWarning, StrictModeError

try:
    __version__ = version("palette-thief")
except PackageNotFoundError:  # running from a source checkout without installing
    __version__ = "0.0.0"

from .plans import PlanFile, fit_plan, load_plan, plan_from_dict, plan_to_dict, save_plan
from .wide import WideImage, from_display_p3, to_display_p3

__all__ = [
    "CvdPair",
    "FORMATS",
    "InvalidImageError",
    "InvalidOptionError",
    "InvalidPaletteError",
    "Limits",
    "MissingFileError",
    "Palette",
    "PaletteThiefError",
    "PaletteThiefWarning",
    "PlanFile",
    "PlanFormatError",
    "PluginError",
    "StrictModeError",
    "TransferPlan",
    "UnreadableFileError",
    "UnsupportedFormatError",
    "WideImage",
    "__version__",
    "best_contrast",
    "best_text_colour",
    "choose_k",
    "chromaticity",
    "ciede2000",
    "colour_difference",
    "colour_mask",
    "contrast_ratio",
    "contrast_table",
    "cvd_confusions",
    "cvd_matrix",
    "delta_e",
    "export",
    "fit_plan",
    "frame_info",
    "from_display_p3",
    "gamut_clipping",
    "gamut_svg",
    "guided_filter",
    "harmonies",
    "hue_wheel_svg",
    "iter_frames",
    "kmeans",
    "lab_to_cam16_ucs",
    "lab_to_rgb",
    "load_frames",
    "load_image",
    "load_plan",
    "oklab_to_rgb",
    "palette",
    "picture_difference",
    "plan_from_dict",
    "plan_scenes",
    "plan_to_dict",
    "plan_transfer",
    "posterise",
    "quantisation_error",
    "readable",
    "relative_luminance",
    "rgb_to_lab",
    "rgb_to_oklab",
    "save_frames",
    "save_image",
    "save_plan",
    "scene_cuts",
    "simulate_cvd",
    "sliced_wasserstein",
    "temporal_flicker",
    "to_ase",
    "to_display_p3",
    "to_hex",
    "to_srgb",
    "transfer",
    "transfer_animation",
    "transfer_frames",
    "transport_plan",
]
