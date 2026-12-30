"""``Palette``: a palette as one value, with where it came from, that reads and writes every palette format.

The functions in ``core`` pass a palette around as two arrays, ``(colours, shares)``. ``Palette`` keeps them
together with the colour space and gamut they were found in and how they were found (the picture, ``k``,
the seed, the clustering method, the library version), checks them once, and can't be changed by accident::

    from palette_thief import Palette

    p = Palette.from_image("sunset.jpg", colours="auto")
    p.save("sunset.css")                      # the format comes from the extension
    Palette.from_file("sunset.css").hex       # read back: the same hex codes
    p.transfer(load_image("forest.jpg"))      # transfer(...) with this palette's colours and shares
"""
from __future__ import annotations

import json
import re
import struct
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from .errors import (
    InvalidImageError,
    InvalidOptionError,
    InvalidPaletteError,
    PaletteThiefError,
    UnreadableFileError,
    UnsupportedFormatError,
)

__all__ = ["Palette", "Provenance", "library_version"]

FORMAT = "palette-thief.palette"
VERSION = 1
ANALYSIS_SIDE = 1024        # pictures are read at most this big for a palette, as the command line does
SORT_KEYS = ("share", "lightness", "hue")
_GREY_CHROMA = 0.02         # OKLCh chroma below which a colour has no meaningful hue: sorted after the hues


def library_version() -> str:
    """The installed palette-thief version, or "0.0.0" in a source checkout that was never installed."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("palette-thief")
    except PackageNotFoundError:
        return "0.0.0"


@contextmanager
def _as(error: type[PaletteThiefError]):
    """Re-raise a plain ValueError from the core functions as ``error`` (keeping the message and the cause)."""
    try:
        yield
    except PaletteThiefError:
        raise
    except ValueError as e:
        raise error(str(e)) from e


def _frozen(a: np.ndarray) -> np.ndarray:
    a.setflags(write=False)
    return a


@dataclass(frozen=True)
class Provenance:
    """How a palette was made. Every field is optional: a palette read from a hex list knows little."""

    source: str | None = None             # the picture(s) or file it came from
    k: int | str | None = None            # the number of colours asked for ("auto" included)
    seed: int | None = None
    method: str | None = None             # the clustering method (see palette_thief.plugins)
    vivid: float | None = None
    library_version: str | None = None    # the palette-thief that made it

    def to_dict(self) -> dict:
        return {"source": self.source, "k": self.k, "seed": self.seed, "method": self.method, "vivid": self.vivid,
                "library_version": self.library_version}

    @classmethod
    def from_dict(cls, d: Mapping | None) -> Provenance | None:
        if d is None:
            return None
        if not isinstance(d, Mapping):
            raise InvalidPaletteError("a palette's provenance must be an object")
        known = {f: d.get(f) for f in ("source", "k", "seed", "method", "vivid", "library_version")}
        return cls(**known)


@dataclass(frozen=True, eq=False)
class Palette:
    """Colours with their shares, the space and gamut they were found in, and where they came from.

    ``colours`` is (n, 3) RGB in [0, 1], or a ``WideImage`` (extended sRGB) for a palette with colours beyond
    sRGB (``gamut="p3"``). ``shares`` (n,) is how much of the picture each covers (equal if not given). A
    palette is immutable: its arrays are read-only, and ``with_shares``/``sorted_by`` return new palettes.
    """

    colours: np.ndarray
    shares: Any = None                         # (n,) floats; None -> equal shares. Stored as a read-only array
    name: str = "palette"
    space: str = "lab"                         # the colour space it was clustered in
    gamut: str = None                          # type: ignore[assignment]   # "srgb" or "p3"; None -> from colours
    provenance: Provenance | None = None

    def __post_init__(self):
        from .core import _SPACES
        from .export import _check
        from .wide import WideImage

        gamut = self.gamut if self.gamut is not None else ("p3" if isinstance(self.colours, WideImage) else "srgb")
        if gamut not in ("srgb", "p3"):
            raise InvalidOptionError("gamut must be 'srgb' or 'p3'")
        if self.space not in _SPACES:
            raise InvalidOptionError(f"space must be one of {', '.join(_SPACES)}")
        if not isinstance(self.name, str):
            raise InvalidOptionError("a palette's name must be a string")
        colours = self.colours
        if gamut == "p3" and not isinstance(colours, WideImage):
            with _as(InvalidPaletteError):
                colours = WideImage(np.array(colours, dtype=float))
        with _as(InvalidPaletteError):
            colours, shares = _check(colours, self.shares)
        if shares.sum() <= 0:
            raise InvalidPaletteError("shares must not all be zero")
        colours = WideImage(np.array(colours, dtype=float)) if isinstance(colours, WideImage) else np.array(colours, dtype=float)
        object.__setattr__(self, "colours", _frozen(colours))
        object.__setattr__(self, "shares", _frozen(np.array(shares, dtype=float)))
        object.__setattr__(self, "gamut", gamut)
        if self.provenance is not None and not isinstance(self.provenance, Provenance):
            object.__setattr__(self, "provenance", Provenance.from_dict(self.provenance))

    # --- making one -----------------------------------------------------------------------------------------

    @classmethod
    def from_image(cls, source, colours: int | str = 6, space: str = "lab", seed: int = 0, vivid: float = 0.0,
                   gamut: str = "srgb", wide: bool = False, method: str = "kmeans", sample: int = 6000,
                   max_side: int | None = ANALYSIS_SIDE, name: str = "palette") -> Palette:
        """The dominant colours of a picture: ``palette(...)`` as a ``Palette``.

        ``source`` is a file name (or ``"scene:..."``), a picture array, or a list of either (one palette for
        the set). Files are read with transparency, at most ``max_side`` pixels a side (1024, as the command
        line does; None for full size). ``wide=True`` keeps colours beyond sRGB when reading files (use it with
        ``gamut="p3"``). ``method`` names the clustering method in ``palette_thief.plugins.clustering``; the
        default, ``"kmeans"``, gives exactly what ``palette`` gives.
        """
        from .core import _SPACES, palette
        from .plugins import clustering

        if space not in _SPACES:
            raise InvalidOptionError(f"space must be one of {', '.join(_SPACES)}")
        if gamut not in ("srgb", "p3"):
            raise InvalidOptionError("gamut must be 'srgb' or 'p3'")
        if colours != "auto" and (not isinstance(colours, (int, np.integer)) or isinstance(colours, bool) or colours < 1):
            raise InvalidOptionError("colours must be a whole number of at least 1, or 'auto'")
        if isinstance(vivid, bool) or not isinstance(vivid, (int, float, np.floating)) or not 0 <= vivid <= 1:
            raise InvalidOptionError("vivid must be between 0 (colours by area) and 1 (favour colourful pixels)")
        if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
            raise InvalidOptionError("seed must be a whole number")
        if method not in clustering:
            raise InvalidOptionError(f"unknown clustering method {method!r}; choose from {', '.join(clustering.names())}")
        images, described = _read_pictures(source, wide=wide, max_side=max_side)
        with _as(InvalidOptionError):
            if method == "kmeans" and clustering.get("kmeans") is clustering._builtins["kmeans"]:
                found, shares = palette(images, colours, space=space, seed=seed, sample=sample, vivid=vivid, gamut=gamut)
            else:
                found, shares = _palette_with(images, colours, space, seed, sample, vivid, gamut, method)
        prov = Provenance(source=described, k=colours if colours == "auto" else int(colours), seed=int(seed), method=method,
                          vivid=float(vivid), library_version=library_version())
        return cls(found, shares, name=name, space=space, gamut=gamut, provenance=prov)

    @classmethod
    def from_hex(cls, codes: Sequence[str], shares=None, name: str = "palette") -> Palette:
        """A palette from hex codes: ``"#e4572e"``, ``"e4572e"`` or the short ``"#e52"``."""
        if isinstance(codes, str):
            codes = [codes]
        rgb = [_parse_hex(c) for c in codes]
        if not rgb:
            raise InvalidPaletteError("a palette needs at least one colour")
        return cls(np.array(rgb), shares, name=name, provenance=Provenance(source="hex codes", library_version=library_version()))

    @classmethod
    def from_file(cls, path: str | Path) -> Palette:
        """Read a palette file in any format ``save``/``export`` write: this library's own ``.palette.json``
        (exact), its ``json``, ``tokens`` (W3C Design Tokens), ``tailwind``, ``css`` (custom properties, with
        the Display P3 block for a wide palette), ``scss``, ``gpl``, ``svg``, ``hex`` lists, and ``.ase``.

        Text formats other than the native one hold 8-bit colours (and shares rounded to 0.01%, where the format
        keeps them at all; equal shares otherwise), so they round-trip the hex codes, not every float."""
        path = Path(path)
        try:
            data = path.read_bytes()
        except OSError as e:
            raise UnreadableFileError(f"could not read the palette file {path}: {e.strerror or e}") from e
        try:
            p = _parse_palette(data)
        except (UnsupportedFormatError, InvalidPaletteError) as e:
            raise type(e)(f"{path}: {e}") from e
        prov = p.provenance or Provenance()
        if prov.source is None:
            prov = replace(prov, source=str(path))
        return replace(p, provenance=prov)

    @classmethod
    def from_dict(cls, d: Mapping) -> Palette:
        """The palette ``to_dict`` wrote (or its JSON, parsed)."""
        if not isinstance(d, Mapping) or d.get("format") != FORMAT:
            raise UnsupportedFormatError(f"not a palette-thief palette (expected \"format\": \"{FORMAT}\")")
        v = d.get("version")
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            raise UnsupportedFormatError(f"a palette file needs a whole-number \"version\", got {v!r}")
        if v > VERSION:
            raise UnsupportedFormatError(f"this palette file is format version {v}, written by a newer palette-thief; "
                                         f"this one ({library_version()}) reads version {VERSION}: upgrade to read it")
        colours = d.get("colours")
        if not isinstance(colours, list) or not all(isinstance(c, list) and all(_is_number(v) for v in c) for c in colours):
            raise InvalidPaletteError("\"colours\" must be a list of [r, g, b] numbers")
        shares = d.get("shares")
        if shares is not None and (not isinstance(shares, list) or not all(_is_number(s) for s in shares)):
            raise InvalidPaletteError("\"shares\" must be a list of numbers")
        return cls(np.array(colours, dtype=float), None if shares is None else np.array(shares, dtype=float),
                   name=d.get("name", "palette"), space=d.get("space", "lab"), gamut=d.get("gamut", "srgb"),
                   provenance=Provenance.from_dict(d.get("provenance")))

    # --- reading it ------------------------------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self.colours)

    def __iter__(self) -> Iterator[tuple[float, float, float]]:
        """Each colour as an ``(r, g, b)`` tuple of floats, most common first (unless re-sorted)."""
        for c in np.asarray(self.colours):
            yield (float(c[0]), float(c[1]), float(c[2]))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Palette):
            return NotImplemented
        return (self.name == other.name and self.space == other.space and self.gamut == other.gamut
                and np.array_equal(np.asarray(self.colours), np.asarray(other.colours)) and np.array_equal(self.shares, other.shares))

    def __hash__(self) -> int:
        return hash((self.name, self.space, self.gamut, np.asarray(self.colours).tobytes(), self.shares.tobytes()))

    def __repr__(self) -> str:
        return f"Palette({self.hex!r}, name={self.name!r}, gamut={self.gamut!r})"

    @property
    def hex(self) -> list[str]:
        """The colours as ``#rrggbb`` codes (a colour beyond sRGB gets its gamut-mapped nearest)."""
        from .export import to_hex

        return [to_hex(c) for c in self.colours]

    # --- changing it (into a new one) -----------------------------------------------------------------------

    def with_shares(self, shares) -> Palette:
        """The same colours with other shares (one non-negative number per colour; None for equal shares)."""
        return replace(self, shares=shares)

    def sorted_by(self, key: str = "share", reverse: bool = False) -> Palette:
        """The colours in another order: ``"share"`` (most common first), ``"lightness"`` (dark to light, in
        CIELAB) or ``"hue"`` (round the OKLCh hue circle from red; greys last, dark to light)."""
        from .core import rgb_to_lab

        if key not in SORT_KEYS:
            raise InvalidOptionError(f"sort by one of {', '.join(SORT_KEYS)}, not {key!r}")
        c = np.asarray(self.colours, dtype=float)
        if key == "share":
            order = np.argsort(-self.shares, kind="stable")
        elif key == "lightness":
            order = np.argsort(rgb_to_lab(c)[:, 0], kind="stable")   # extended sRGB (a wide palette) converts too
        else:
            ok = _oklab(c)
            chroma = np.hypot(ok[:, 1], ok[:, 2])
            hue = np.degrees(np.arctan2(ok[:, 2], ok[:, 1])) % 360
            grey = chroma < _GREY_CHROMA
            order = np.lexsort((np.where(grey, ok[:, 0], hue), grey))
        if reverse:
            order = order[::-1]
        return replace(self, colours=self._take(order), shares=self.shares[order])

    def _take(self, order) -> np.ndarray:
        from .wide import WideImage

        picked = np.asarray(self.colours)[order]
        return WideImage(picked) if self.gamut == "p3" else picked

    # --- writing it ------------------------------------------------------------------------------------------

    def to_dict(self) -> dict:
        """Everything about the palette as plain JSON-ready values; floats are kept exactly (``json`` writes
        the shortest text that reads back as the same float)."""
        return {"format": FORMAT, "version": VERSION, "name": self.name,
                "colours": np.asarray(self.colours, dtype=float).tolist(), "shares": self.shares.tolist(), "hex": self.hex,
                "space": self.space, "gamut": self.gamut,
                "provenance": None if self.provenance is None else self.provenance.to_dict()}

    def export(self, fmt: str = "hex", name: str | None = None) -> str | bytes:
        """The palette as text in one of ``FORMATS`` (``export``'s), or ``"palette"`` for this library's own
        lossless JSON; ``"ase"`` gives Adobe Swatch Exchange bytes."""
        from .export import FORMATS, export, to_ase

        name = self.name if name is None else name
        if fmt == "palette":
            return json.dumps(self.to_dict(), indent=1, allow_nan=False) + "\n"
        if fmt == "ase":
            return to_ase(self.colours, name)
        if fmt not in FORMATS:
            raise UnsupportedFormatError(f"unknown format {fmt!r}; choose from palette, ase, {', '.join(FORMATS)}")
        return export(self.colours, self.shares, fmt, name)

    def save(self, path: str | Path, fmt: str | None = None, name: str | None = None) -> Path:
        """Write the palette to ``path``, all at once (a crash never leaves half a file). The format comes from
        the extension unless ``fmt`` is given: ``.palette.json`` (lossless), ``.tokens.json``, ``.json``,
        ``.css``, ``.scss``, ``.gpl``, ``.svg``, ``.txt``/``.hex`` and ``.ase``."""
        from .imageio import _atomic

        path = Path(path)
        fmt = fmt or format_for(path)
        out = self.export(fmt, name)
        data = out if isinstance(out, bytes) else out.encode("utf-8")
        try:
            with _atomic(path) as tmp:
                Path(tmp).write_bytes(data)
        except OSError as e:
            raise UnreadableFileError(f"could not write {path}: {e.strerror or e}") from e
        return path

    # --- using it --------------------------------------------------------------------------------------------

    def transfer(self, target, **options) -> np.ndarray:
        """Repaint ``target`` (a picture, or a file name) with this palette: ``transfer(target, colours,
        source_shares=shares, **options)``."""
        from .core import transfer

        if "source_colours" in options or "source_shares" in options:
            raise InvalidOptionError("the palette gives the colours and shares; use with_shares to change them")
        img = _read_pictures(target, wide=options.get("gamut") == "p3", max_side=None)[0]
        with _as(InvalidOptionError):
            return transfer(img, self.colours, source_shares=self.shares, **options)

    def plan(self, target, **options):
        """A transfer plan for ``target`` with this palette, remembering the options: ``fit_plan(target, self,
        **options)``. ``.apply(picture)`` repaints; ``.save(path)`` keeps it for later."""
        from .plans import fit_plan

        img = _read_pictures(target, wide=False, max_side=None)[0]
        return fit_plan(img, self, **options)


# --- helpers ------------------------------------------------------------------------------------------------

def format_for(path: str | Path) -> str:
    """The palette format a file name asks for, from its extension(s)."""
    from .export import EXTENSIONS

    lower = Path(path).name.lower()
    if lower.endswith(".palette.json"):
        return "palette"
    if lower.endswith(".tokens.json"):
        return "tokens"
    suffix = Path(lower).suffix
    if suffix == ".hex":
        return "hex"
    if suffix not in EXTENSIONS:
        raise UnsupportedFormatError(f"no palette format for {Path(path).name!r}: use .palette.json, .tokens.json, "
                                     f"{', '.join(e for e in EXTENSIONS if e != '.tokens.json')} or .hex, or pass fmt")
    return EXTENSIONS[suffix]


def _oklab(c: np.ndarray) -> np.ndarray:
    """(Extended) sRGB colours in OKLab, not clipped."""
    from .core import _linear_to_oklab
    from .wide import decode_srgb

    return _linear_to_oklab(decode_srgb(c))


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v)


def _parse_hex(code) -> list[float]:
    if not isinstance(code, str):
        raise InvalidPaletteError(f"expected a hex code such as '#e4572e', got {code!r}")
    h = code.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise InvalidPaletteError(f"{code!r} is not a hex colour such as '#e4572e' or '#e52'")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def _read_pictures(source, wide: bool, max_side: int | None) -> tuple[Any, str]:
    """``source`` (a file name, a picture, or a list of them) as picture(s), checked, with a description."""
    from .core import _as_image
    from .imageio import load_image

    def one(s):
        if isinstance(s, (str, Path)):
            try:
                return load_image(s, max_side=max_side, alpha=True, wide=wide), str(s)
            except UnreadableFileError:
                raise
            except OSError as e:
                raise UnreadableFileError(str(e)) from e
            except ValueError as e:
                raise InvalidImageError(str(e)) from e
        with _as(InvalidImageError):
            _as_image(s)
        a = np.asarray(s)
        return s, f"picture {a.shape[0]}x{a.shape[1] if a.ndim > 1 else 1}"

    if isinstance(source, (str, Path, np.ndarray)):
        return one(source)
    if not isinstance(source, (list, tuple)):
        try:
            source = list(source)
        except TypeError:
            raise InvalidImageError(f"expected a picture, a file name or a list of them, got {type(source).__name__}") from None
    if not source:
        raise InvalidImageError("expected at least one picture")
    if not isinstance(source[0], (str, Path, np.ndarray)):   # nested lists of numbers: one picture
        with _as(InvalidImageError):
            return one(np.asarray(source))
    loaded = [one(s) for s in source]
    return [p for p, _ in loaded], f"{len(loaded)} pictures: " + ", ".join(d for _, d in loaded)


def _palette_with(img, k, space: str, seed: int, sample: int, vivid: float, gamut: str, method: str):
    """``core.palette`` with the clustering step taken from the plugin registry. With the built-in k-means
    this gives exactly ``palette``'s answer (tests/test_plugins.py checks it), so the two stay in step."""
    from .core import _SPACES, _VIVID_CHROMA, _VIVID_POWER, _distinct, _pooled_sample, _sq_dists, _wide_colours, choose_k, rgb_to_lab
    from .plugins import check_clustering_result, clustering

    cluster = clustering.get(method)
    if k == "auto":
        k = choose_k(img, seed=seed, sample=sample)
    px = _pooled_sample(img, sample if vivid == 0 else 10 * sample, seed)
    means, counts = _distinct(px)
    if len(counts) <= k:
        colours, share = means, counts / counts.sum()
    else:
        forward, back = _SPACES[space]
        x = forward(px)
        if vivid == 0:
            centres, labels = check_clustering_result(method, cluster(x, k, seed), len(x), k)
        else:
            lab = x if space == "lab" else rgb_to_lab(px)
            w = (1 + np.hypot(lab[:, 1], lab[:, 2]) / _VIVID_CHROMA) ** (_VIVID_POWER * vivid)
            rng = np.random.default_rng(seed + 1)
            pick = rng.choice(len(x), min(sample, len(x)), replace=False, p=w / w.sum())
            centres, _ = check_clustering_result(method, cluster(x[pick], k, seed), len(pick), k)
            labels = _sq_dists(x, centres).argmin(1)
        share = np.bincount(labels, minlength=len(centres)) / len(labels)
        colours = back(centres) if gamut == "srgb" and px.min() >= 0 and px.max() <= 1 else _wide_colours(centres, space, gamut)
    if len(counts) <= k and (gamut == "p3" or means.min() < 0 or means.max() > 1):
        colours = _wide_colours(means, "rgb", gamut)
    order = np.argsort(-share, kind="stable")
    if gamut == "p3":
        from .wide import WideImage

        return WideImage(colours[order]), share[order]
    return colours[order], share[order]


# --- reading palette files ----------------------------------------------------------------------------------

_SHARE_TEXT = re.compile(r"([0-9.]+)% of the picture")


def _parse_palette(data: bytes) -> Palette:
    if data[:4] == b"ASEF":
        return _parse_ase(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise UnsupportedFormatError("not a palette file this library reads (not text, and not ASE)") from e
    s = text.strip()
    if not s:
        raise InvalidPaletteError("the palette file is empty")
    if s.startswith("{"):
        try:
            doc = json.loads(s, parse_constant=_no_constant)
        except ValueError as e:
            raise UnsupportedFormatError(f"not valid JSON: {e}") from e
        return _parse_json(doc)
    if s.startswith("GIMP Palette"):
        return _parse_gpl(s)
    if s.startswith("<svg") or s.startswith("<?xml"):
        return _parse_svg(s)
    if re.search(r"^\s*--[\w-]+\s*:", s, re.M):
        return _parse_custom_properties(s, "--")
    if re.search(r"^\s*\$[\w-]+\s*:", s, re.M):
        return _parse_custom_properties(s, "$")
    lines = [ln.strip() for ln in s.splitlines() if ln.strip() and not ln.strip().startswith("//")]
    if all(re.fullmatch(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", ln) for ln in lines):
        return Palette.from_hex(lines)
    raise UnsupportedFormatError("not a palette format this library reads (palette.json, json, tokens, tailwind, css, scss, gpl, "
                                 "svg, hex or ase)")


def _no_constant(name):
    raise ValueError(f"{name} is not allowed")


def _wide_from_p3(rows) -> np.ndarray:
    from .wide import WideImage, from_display_p3

    return WideImage(np.clip(from_display_p3(np.array(rows, dtype=float)), -1, 2))


def _parse_json(doc) -> Palette:
    if not isinstance(doc, dict):
        raise UnsupportedFormatError("a JSON palette must be an object")
    if "format" in doc:
        return Palette.from_dict(doc)
    rows = doc.get("colours")
    if isinstance(rows, list) and all(isinstance(r, dict) for r in rows):   # export(..., "json")
        if not rows:
            raise InvalidPaletteError("the palette has no colours")
        wide = all("display_p3" in r for r in rows)
        colours = _wide_from_p3([r["display_p3"] for r in rows]) if wide else np.array([_parse_hex(r.get("hex")) for r in rows])
        shares = [r.get("share") for r in rows]
        return Palette(colours, shares if all(_is_number(s) for s in shares) else None, name=str(doc.get("name", "palette")))
    if len(doc) == 1:
        name, group = next(iter(doc.items()))
        tokens = isinstance(group, dict) and (group.get("$type") == "color"
                                              or any(isinstance(v, dict) and "$value" in v for v in group.values()))
        if tokens:
            return _parse_tokens(name, group)
        if isinstance(group, dict) and group and all(isinstance(v, str) for v in group.values()):   # tailwind
            return Palette.from_hex([group[key] for key in _ordered(group)], name=name)
    raise UnsupportedFormatError("JSON, but not a palette: expected palette-thief's palette, json, tokens or tailwind output")


def _ordered(group: Mapping) -> list[str]:
    keys = [key for key in group if not key.startswith("$")]
    return sorted(keys, key=lambda s: (0, int(s), "") if s.isdigit() else (1, 0, s))


def _parse_tokens(name: str, group: Mapping) -> Palette:
    from .export import to_hex

    keys = _ordered(group)
    if not keys:
        raise InvalidPaletteError("the token group has no colours")
    values, shares = [], []
    for key in keys:
        token = group[key]
        if not isinstance(token, dict) or "$value" not in token:
            raise InvalidPaletteError(f"token {key!r} has no $value")
        values.append(token["$value"])
        m = _SHARE_TEXT.search(str(token.get("$description", "")))
        shares.append(float(m.group(1)) / 100 if m else None)
    if all(isinstance(v, dict) and v.get("colorSpace") == "display-p3" for v in values):
        colours = _wide_from_p3([v["components"] for v in values])
    else:
        rows = []
        for v in values:
            if isinstance(v, str):
                rows.append(_parse_hex(v))
            elif isinstance(v, dict) and v.get("colorSpace") == "srgb" and isinstance(v.get("components"), list):
                comp = v["components"]
                exact = len(comp) == 3 and all(_is_number(x) and 0 <= x <= 1 for x in comp)
                exact = exact and to_hex(comp) == str(v.get("hex", "")).lower()
                rows.append([float(x) for x in comp] if exact else _parse_hex(v.get("hex")))
            elif isinstance(v, dict) and "hex" in v:
                rows.append(_parse_hex(v["hex"]))
            else:
                raise InvalidPaletteError(f"a token value this library does not read: {v!r}")
        colours = np.array(rows)
    if all(s is not None for s in shares) and sum(shares) > 0:   # type: ignore[arg-type]
        return Palette(colours, shares, name=name)
    return Palette(colours, name=name)


def _parse_gpl(s: str) -> Palette:
    name, rows = "palette", []
    for line in s.splitlines()[1:]:
        line = line.strip()
        if line.startswith("Name:"):
            name = line[5:].strip() or name
        elif line and not line.startswith(("#", "Columns:")):
            parts = line.split()
            try:
                rgb = [int(v) for v in parts[:3]]
            except ValueError:
                raise InvalidPaletteError(f"a GIMP palette line that is not three numbers: {line!r}") from None
            if len(rgb) != 3 or min(rgb) < 0 or max(rgb) > 255:
                raise InvalidPaletteError(f"a GIMP palette line that is not three numbers from 0 to 255: {line!r}")
            rows.append([v / 255 for v in rgb])
    if not rows:
        raise InvalidPaletteError("the GIMP palette has no colours")
    return Palette(np.array(rows), name=name)


def _parse_svg(s: str) -> Palette:
    import html

    rects = re.findall(r"<rect\b[^>]*>", s)
    rows, widths = [], []
    for r in rects:
        fill = re.search(r'fill="([^"]+)"', r)
        width = re.search(r'width="([0-9.]+)"', r)
        if fill:
            rows.append(_parse_hex(fill.group(1)))
            widths.append(float(width.group(1)) if width else 0.0)
    if not rows:
        raise InvalidPaletteError("the SVG has no coloured rectangles")
    title = re.search(r"<title>(.*?)</title>", s, re.S)
    name = html.unescape(title.group(1)) if title else "palette"
    total = sum(widths)
    return Palette(np.array(rows), [w / total for w in widths] if total > 0 else None, name=name)


def _parse_custom_properties(s: str, sigil: str) -> Palette:
    pat = re.compile(r"^\s*" + re.escape(sigil) + r"([\w-]+?)-(\d+)\s*:\s*([^;]+);", re.M)
    media = s.find("@media")
    plain = s if media < 0 else s[:media]
    found: dict[int, list[float]] = {}
    names = set()
    for m in pat.finditer(plain):
        names.add(m.group(1))
        found[int(m.group(2))] = _parse_hex(m.group(3).strip())
    if not found:
        raise InvalidPaletteError("no numbered colour properties such as --palette-1: #e4572e;")
    keys = sorted(found)
    name = names.pop() if len(names) == 1 else "palette"
    if media >= 0:   # a wide palette: the Display P3 values in the @media (color-gamut: p3) block
        p3 = {int(m.group(2)): m.group(3) for m in pat.finditer(s[media:])}
        nums = {i: re.fullmatch(r"color\(display-p3\s+([-0-9.e]+)\s+([-0-9.e]+)\s+([-0-9.e]+)\)", v.strip()) for i, v in p3.items()}
        if keys and all(nums.get(i) for i in keys):
            return Palette(_wide_from_p3([[float(x) for x in nums[i].groups()] for i in keys]), name=name)   # type: ignore[union-attr]
    return Palette(np.array([found[i] for i in keys]), name=name)


def _parse_ase(data: bytes) -> Palette:
    try:
        count = struct.unpack(">I", data[8:12])[0]
        pos, rows, name = 12, [], "palette"
        for _ in range(count):
            kind, length = struct.unpack(">HI", data[pos:pos + 6])
            body = data[pos + 6:pos + 6 + length]
            pos += 6 + length
            if kind in (0xC001, 0x0001):
                n = struct.unpack(">H", body[:2])[0]
                label = body[2:2 + 2 * n].decode("utf-16-be").rstrip("\0")
                if kind == 0xC001:
                    name = label or name
                    continue
                rest = body[2 + 2 * n:]
                model = rest[:4]
                if model == b"RGB ":
                    rows.append(list(struct.unpack(">3f", rest[4:16])))
                elif model == b"Gray":
                    rows.append([struct.unpack(">f", rest[4:8])[0]] * 3)
                else:
                    raise UnsupportedFormatError(f"ASE colour model {model.decode('latin-1').strip()!r} is not read; use RGB")
    except (struct.error, UnicodeDecodeError) as e:
        raise InvalidPaletteError(f"a damaged ASE file ({e})") from e
    if not rows:
        raise InvalidPaletteError("the ASE file has no colours")
    return Palette(np.clip(np.array(rows, dtype=float), 0, 1), name=name)
