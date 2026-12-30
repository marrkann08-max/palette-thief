"""Transfer plans as files: plan a transfer once, save it, and repaint with it later, elsewhere, exactly.

A ``TransferPlan`` (from ``plan_transfer``) is the whole decision of how a picture's colours move. Written with
``save_plan`` it is a small JSON file; ``load_plan`` reads it back and ``.apply(picture)`` gives, bit for bit,
what the original plan gives. ``fit_plan`` is ``plan_transfer`` that also remembers the options and the palette
it was made with, so the file says how it was made::

    from palette_thief import Palette, fit_plan, load_plan

    plan = fit_plan(frames, Palette.from_image("sunset.jpg"), strength=0.8)
    plan.save("sunset.plan.json")
    ...
    load_plan("sunset.plan.json").apply(frame)

The file format (``palette_thief/schemas/plan.schema.json``; ``palette_thief.schemas.load("plan")``)::

    {"format": "palette-thief.plan", "version": 1, "library_version": "0.3.0",
     "spatial": 0.0, "centres": [[L, a, b], ...], "shifts": [[dL, da, db], ...],
     "options": {...} or null, "palette": {"colours": [...], "shares": [...]} or null}

Floats are written as the shortest decimal that reads back as the same float64 (Python's ``repr``, which
``json`` uses), so nothing is lost. A file from a newer format version is refused with ``PlanFormatError``
rather than misread.
"""
from __future__ import annotations

import inspect
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .core import TransferPlan, plan_transfer
from .errors import InvalidOptionError, InvalidPaletteError, PaletteThiefError, PlanFormatError, UnreadableFileError

__all__ = ["FORMAT", "VERSION", "PlanFile", "fit_plan", "load_plan", "plan_from_dict", "plan_to_dict", "save_plan"]

FORMAT = "palette-thief.plan"
VERSION = 1
_PLAN_OPTIONS = ("k", "seed", "strength", "match", "lightness", "spatial", "count")   # plan_transfer's, besides target and palette
_RECORDED = ("k", "seed", "strength", "match", "lightness", "spatial")


@dataclass(frozen=True, eq=False)
class PlanFile:
    """A ``TransferPlan`` with what is known about how it was made: the ``plan_transfer`` options and the
    palette (colours and shares) it was fitted to, and the library version. Use it like the plan itself:
    ``apply`` and ``shift_of`` are the plan's."""

    plan: TransferPlan
    options: Mapping | None = None       # plan_transfer's options (k, seed, strength, match, lightness, spatial)
    palette: Mapping | None = None       # {"colours": [[r, g, b], ...], "shares": [...]}
    library_version: str | None = field(default=None)

    @property
    def centres(self) -> np.ndarray:
        return self.plan.centres

    @property
    def shifts(self) -> np.ndarray:
        return self.plan.shifts

    @property
    def spatial(self) -> float:
        return self.plan.spatial

    def apply(self, img: np.ndarray, smooth: bool = True, gamut: str = "map", mask: np.ndarray | None = None) -> np.ndarray:
        """Repaint ``img`` with the plan: ``TransferPlan.apply``."""
        return self.plan.apply(img, smooth=smooth, gamut=gamut, mask=mask)

    def shift_of(self, lab: np.ndarray, xy: np.ndarray | None = None) -> np.ndarray:
        return self.plan.shift_of(lab, xy)

    def to_dict(self) -> dict:
        return plan_to_dict(self)

    def save(self, path: str | Path) -> Path:
        return save_plan(self, path)

    def settings(self, smooth: bool = True, gamut: str = "map") -> dict:
        """The processing settings this plan was made with (``palette_thief/schemas/settings.schema.json``), for the command
        line or an app to show or reuse; ``smooth`` and ``gamut`` are how it will be applied."""
        out: dict = {}
        if self.palette is not None:
            out["palette"] = [list(c) for c in self.palette["colours"]]
            if self.palette.get("shares") is not None:
                out["shares"] = list(self.palette["shares"])
        for key in ("seed", "match", "strength", "lightness", "spatial"):
            if self.options is not None and key in self.options:
                out[key] = self.options[key]
        out["gamut"] = gamut
        out["smooth"] = bool(smooth)
        return out


def _version() -> str:
    from .api import library_version

    return library_version()


def _jsonable(v):
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.generic):
        return v.item()
    return v


def plan_to_dict(plan: TransferPlan | PlanFile, options: Mapping | None = None, palette=None) -> dict:
    """The plan as plain JSON-ready values (see the module's docs for the layout). ``options`` and ``palette``
    (a ``Palette``, or ``{"colours": ..., "shares": ...}``) are recorded with it; a ``PlanFile`` brings its own."""
    meta_version = None
    if isinstance(plan, PlanFile):
        options = plan.options if options is None else options
        palette = plan.palette if palette is None else palette
        meta_version = plan.library_version
        plan = plan.plan
    if not isinstance(plan, TransferPlan):
        raise PlanFormatError(f"expected a TransferPlan or PlanFile, got {type(plan).__name__}")
    if options is None:
        options = getattr(plan, "options", None)   # a TransferPlan that records its own options, if it ever does
    centres, shifts = np.asarray(plan.centres, dtype=np.float64), np.asarray(plan.shifts, dtype=np.float64)
    return {
        "format": FORMAT,
        "version": VERSION,
        "library_version": meta_version or _version(),
        "spatial": float(plan.spatial),
        "centres": centres.tolist(),
        "shifts": shifts.tolist(),
        "options": None if options is None else {k: _jsonable(v) for k, v in options.items()},
        "palette": _palette_record(palette),
    }


def _palette_record(palette) -> dict | None:
    if palette is None:
        return None
    from .api import Palette

    if isinstance(palette, Palette):
        return {"colours": np.asarray(palette.colours, dtype=float).tolist(), "shares": palette.shares.tolist()}
    if isinstance(palette, Mapping):
        shares = palette.get("shares")
        return {"colours": np.asarray(palette["colours"], dtype=float).tolist(),
                "shares": None if shares is None else np.asarray(shares, dtype=float).tolist()}
    raise PlanFormatError("palette must be a Palette or {'colours': ..., 'shares': ...}")


# Bounds on what a plan file may hold. Real plans hold CIELAB values (lightness 0 to 100, colour within a few
# hundred even for wide gamut) and a few dozen clusters; beyond these a file is damaged or hostile, and huge
# values would overflow into NaN pixels when the plan is applied.
def _check_data_file(path: Path, what: str, error) -> None:
    """Refuse a palette or plan file larger than ``limits.max_data_file_bytes`` before reading it."""
    from . import limits

    most = limits.current().max_data_file_bytes
    try:
        size = path.stat().st_size
    except OSError:
        return   # the read that follows reports a missing or unreadable file in its own words
    if most is not None and size > most:
        raise error(f"could not read the {what} {path}: it is {size} bytes, more than the {most} allowed "
                    "(see palette_thief.limits)")


MAX_PLAN_VALUE = 1000.0
MAX_PLAN_CLUSTERS = 4096


def _matrix(d: Mapping, key: str, widths: tuple[int, ...]) -> np.ndarray:
    rows = d.get(key)
    ok = isinstance(rows, list) and rows and all(
        isinstance(r, list) and len(r) in widths and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r) for r in rows)
    if not ok:
        raise PlanFormatError(f"\"{key}\" must be a non-empty list of rows of {' or '.join(map(str, widths))} numbers")
    try:
        a = np.array(rows, dtype=np.float64)
    except (OverflowError, ValueError) as e:   # an integer too large for a float, such as 10**400
        raise PlanFormatError(f"\"{key}\" holds a number too large to read ({e})") from e
    if a.ndim != 2 or not np.isfinite(a).all():
        raise PlanFormatError(f"\"{key}\" must be rows of equal length holding finite numbers")
    if len(a) > MAX_PLAN_CLUSTERS:
        raise PlanFormatError(f"\"{key}\" has {len(a)} rows; a plan holds at most {MAX_PLAN_CLUSTERS} clusters")
    if np.abs(a).max() > MAX_PLAN_VALUE:
        raise PlanFormatError(f"\"{key}\" holds {np.abs(a).max():.3g}; plan values are colours in CIELAB, within "
                              f"±{MAX_PLAN_VALUE:g}")
    return a


def plan_from_dict(d: Mapping) -> PlanFile:
    """The plan ``plan_to_dict`` wrote (or its JSON, parsed), checked. Raises ``PlanFormatError`` for anything
    else, including a file from a newer version of the format."""
    if not isinstance(d, Mapping):
        raise PlanFormatError("a transfer plan must be a JSON object")
    if d.get("format") != FORMAT:
        raise PlanFormatError(f"not a palette-thief transfer plan (expected \"format\": \"{FORMAT}\", got {d.get('format')!r})")
    v = d.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        raise PlanFormatError(f"a transfer plan needs a whole-number \"version\" of at least 1, got {v!r}")
    if v > VERSION:
        raise PlanFormatError(f"this transfer plan is format version {v}, written by palette-thief {d.get('library_version', '?')}; "
                              f"this palette-thief ({_version()}) reads version {VERSION}: upgrade to use it")
    spatial = d.get("spatial", 0.0)
    if not isinstance(spatial, (int, float)) or isinstance(spatial, bool) or not 0 <= spatial <= 2:
        raise PlanFormatError("\"spatial\" must be a number from 0 to 2")
    centres = _matrix(d, "centres", (5,) if spatial else (3,))
    shifts = _matrix(d, "shifts", (3,))
    if len(centres) != len(shifts):
        raise PlanFormatError(f"{len(centres)} centres but {len(shifts)} shifts: there must be one shift per centre")
    options = d.get("options")
    if options is not None and not isinstance(options, Mapping):
        raise PlanFormatError("\"options\" must be an object or null")
    palette = d.get("palette")
    if palette is not None:
        if not isinstance(palette, Mapping) or not isinstance(palette.get("colours"), list):
            raise PlanFormatError("\"palette\" must be {\"colours\": [...], \"shares\": [...]} or null")
        try:
            from .export import _check

            _check(np.array(palette["colours"], dtype=float), palette.get("shares"))
        except (ValueError, TypeError, OverflowError) as e:
            raise PlanFormatError(f"the plan's palette is not valid: {e}") from e
    version = d.get("library_version")
    return PlanFile(TransferPlan(centres, shifts, float(spatial)), None if options is None else dict(options),
                    None if palette is None else dict(palette), version if isinstance(version, str) else None)


def save_plan(plan: TransferPlan | PlanFile, path: str | Path, options: Mapping | None = None, palette=None) -> Path:
    """Write the plan to ``path`` as JSON, all at once (a crash never leaves half a file)."""
    from .imageio import _atomic

    path = Path(path)
    text = json.dumps(plan_to_dict(plan, options, palette), indent=1, allow_nan=False) + "\n"
    try:
        with _atomic(path) as tmp:
            Path(tmp).write_bytes(text.encode("utf-8"))
    except OSError as e:
        raise UnreadableFileError(f"could not write {path}: {e.strerror or e}") from e
    return path


def _no_constant(name):
    raise ValueError(f"{name} is not allowed in a transfer plan")


def load_plan(path: str | Path) -> PlanFile:
    """Read a plan ``save_plan`` wrote. ``.apply(picture)`` repaints exactly as the saved plan did."""
    path = Path(path)
    _check_data_file(path, "transfer plan", UnreadableFileError)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise PlanFormatError(f"{path} is not a transfer plan (not UTF-8 text)") from e
    except OSError as e:
        raise UnreadableFileError(f"could not read the transfer plan {path}: {e.strerror or e}") from e
    try:
        d = json.loads(text, parse_constant=_no_constant)
    except (ValueError, RecursionError) as e:   # RecursionError: arrays nested thousands deep
        raise PlanFormatError(f"{path} is not a transfer plan (not valid JSON: {type(e).__name__}: {e})") from e
    try:
        return plan_from_dict(d)
    except PlanFormatError as e:
        raise PlanFormatError(f"{path}: {e}") from e


def fit_plan(target, palette, **options) -> PlanFile:
    """``plan_transfer(target, colours, source_shares=shares, **options)``, remembering the options and the palette.

    ``palette`` is a ``Palette`` or an (n, 3) array of colours (then ``source_shares`` may be among the
    options). ``options`` are ``plan_transfer``'s: ``k``, ``seed``, ``strength``, ``match``, ``lightness``,
    ``spatial`` and ``count``. Every option's value is recorded, the defaults included, so the plan says
    exactly how it was made even if a later version changes a default.
    """
    from .api import Palette

    unknown = set(options) - set(_PLAN_OPTIONS) - {"source_shares"}
    if unknown:
        raise InvalidOptionError(f"unknown option(s) {', '.join(sorted(unknown))}; fit_plan takes {', '.join(_PLAN_OPTIONS)}")
    if isinstance(palette, Palette):
        if "source_shares" in options:
            raise InvalidOptionError("a Palette brings its own shares; use palette.with_shares(...) to change them")
        colours, shares = palette.colours, palette.shares
    else:
        colours, shares = palette, options.pop("source_shares", None)
    try:
        plan = plan_transfer(target, colours, source_shares=shares, **options)
    except PaletteThiefError:
        raise
    except ValueError as e:
        cls = InvalidPaletteError if "colour" in str(e) or "share" in str(e) else InvalidOptionError
        raise cls(str(e)) from e
    defaults = {name: p.default for name, p in inspect.signature(plan_transfer).parameters.items() if name in _RECORDED}
    recorded = {**defaults, **{k: v for k, v in options.items() if k in _RECORDED}}
    return PlanFile(plan, {k: _jsonable(v) for k, v in recorded.items()}, _palette_record({"colours": colours, "shares": shares}),
                    _version())
