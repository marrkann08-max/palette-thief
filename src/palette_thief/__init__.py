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
- **Wide gamut**: `WideImage` (pictures and palettes with colours beyond sRGB, in extended sRGB),
  `to_display_p3`, `from_display_p3`; `palette(..., gamut="p3")` and `transfer(..., gamut="p3")`.
- **Files**: `load_image`, `save_image`, `load_frames`, `save_frames`, `iter_frames`, `frame_info` and
  `transfer_animation` (long animations, one frame in memory at a time), `to_srgb` (colour profiles), `export` and `FORMATS`,
  `to_ase` (Adobe Swatch Exchange), `to_hex`.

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
from .imageio import frame_info, iter_frames, load_frames, load_image, save_frames, save_image, to_srgb, transfer_animation
from .temporal import plan_scenes, scene_cuts, temporal_flicker

try:
    __version__ = version("palette-thief")
except PackageNotFoundError:  # running from a source checkout without installing
    __version__ = "0.0.0"

from .plans import PlanFile, fit_plan, load_plan, plan_from_dict, plan_to_dict, save_plan
from .wide import WideImage, from_display_p3, to_display_p3

__all__ = [
    "FORMATS",
    "InvalidImageError",
    "InvalidOptionError",
    "InvalidPaletteError",
    "MissingFileError",
    "Palette",
    "PaletteThiefError",
    "PlanFile",
    "PlanFormatError",
    "PluginError",
    "TransferPlan",
    "UnreadableFileError",
    "UnsupportedFormatError",
    "WideImage",
    "__version__",
    "best_contrast",
    "best_text_colour",
    "choose_k",
    "ciede2000",
    "colour_mask",
    "contrast_ratio",
    "contrast_table",
    "delta_e",
    "export",
    "fit_plan",
    "frame_info",
    "from_display_p3",
    "guided_filter",
    "harmonies",
    "iter_frames",
    "kmeans",
    "lab_to_rgb",
    "load_frames",
    "load_image",
    "load_plan",
    "oklab_to_rgb",
    "palette",
    "plan_scenes",
    "plan_from_dict",
    "plan_to_dict",
    "plan_transfer",
    "posterise",
    "readable",
    "relative_luminance",
    "rgb_to_lab",
    "rgb_to_oklab",
    "save_frames",
    "save_image",
    "scene_cuts",
    "save_plan",
    "to_ase",
    "to_display_p3",
    "to_hex",
    "to_srgb",
    "temporal_flicker",
    "transfer",
    "transfer_animation",
    "transfer_frames",
    "transport_plan",
]
