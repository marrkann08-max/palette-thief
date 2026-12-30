"""The ``palette-thief`` command."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np

from . import __version__
from .core import _match_names, colour_mask, palette, posterise, rgb_to_oklab, transfer
from .design import AA, AA_LARGE, AAA, best_contrast, best_text_colour, contrast_table, readable
from .export import EXTENSIONS, FORMATS, export, to_ase, to_hex
from .imageio import _atomic, load_image, save_image
from .scenes import SCENES

# File extension for each format when -d/--out-dir names the files.
_EXT = {fmt: ext.lstrip(".") for ext, fmt in EXTENSIONS.items()} | {"tailwind": "json"}
_ALL_FORMATS = [*FORMATS, "ase"]

# Palettes are found on a sample of pixels, so a smaller copy gives the same colours much faster.
ANALYSIS_SIDE = 1024


def _enable_ansi() -> bool:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            return False
    return True


def _swatches(colours, shares) -> str:
    colour = _enable_ansi()
    lines = []
    for c, s in zip(colours, shares):
        r, g, b = (int(round(v * 255)) for v in c)
        block = f"\x1b[48;2;{r};{g};{b}m      \x1b[0m  " if colour else ""
        lines.append(f"{block}{to_hex(c)}  rgb({r:3d}, {g:3d}, {b:3d})  {s * 100:5.1f}%")
    return "\n".join(lines)


def _colour_count(text: str) -> int | str:
    if text == "auto":
        return text
    try:
        k = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of colours or 'auto'") from None
    if not 1 <= k <= 32:
        raise argparse.ArgumentTypeError("choose between 1 and 32 colours")
    return k


def _spatial(text: str) -> float:
    value = float(text)
    if not 0 <= value <= 2:
        raise argparse.ArgumentTypeError("must be between 0 and 2")
    return value


def _strength(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("strength must be between 0 and 1")
    return value


def _positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not (np.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError("must be a number above 0")
    return value


def _fraction(text: str) -> float:
    value = _positive(text)
    if value > 1:
        raise argparse.ArgumentTypeError("must be above 0 and at most 1")
    return value


def _fmt_for(path: str | None, fmt: str | None) -> str | None:
    if fmt or not path:
        return fmt
    if path.lower().endswith(".tokens.json"):
        return "tokens"
    return EXTENSIONS.get(Path(path).suffix.lower(), "hex")


def _hex_colour(text: str) -> tuple[float, float, float]:
    t = text.strip().lstrip("#")
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    try:
        if len(t) != 6:
            raise ValueError
        return tuple(int(t[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a hex colour such as #3a7bd5") from None


def _note_fewer(image, colours, k) -> None:
    if k != "auto" and len(colours) < k:
        n = len(colours)
        print(f"{image}: the picture has only {n} distinct colour{'s' if n != 1 else ''}, so the palette has {n}.", file=sys.stderr)


def _write_palette(path, colours, shares, fmt, name) -> None:
    """Write the palette all at once, like pictures: a crash or an error never leaves half a file behind."""
    data = to_ase(colours, name) if fmt == "ase" else export(colours, shares, fmt, name=name)
    with _atomic(path) as tmp:
        if isinstance(data, bytes):
            Path(tmp).write_bytes(data)
        else:
            Path(tmp).write_text(data, encoding="utf-8")


def _batch(items, work, label) -> int:
    """Run ``work`` on each item; report and skip failures instead of stopping. Returns the exit code."""
    if len(items) == 1:   # one picture: errors stop with palette-thief's usual message
        work(0, items[0])
        return 0
    failed = 0
    for i, item in enumerate(items, 1):
        try:
            done = work(i - 1, item)
        except (OSError, ValueError) as e:
            failed += 1
            print(f"[{i}/{len(items)}] {item}: error: {e}", file=sys.stderr)
            continue
        if done:
            print(f"[{i}/{len(items)}] {item} -> {done}", file=sys.stderr)
    print(f"{len(items) - failed} of {len(items)} {label} done" + (f", {failed} failed" if failed else ""), file=sys.stderr)
    return 1 if failed else 0


def _out_paths(out_dir: str | None, images: list[str], suffix: str) -> list[Path | None]:
    """One output file per image, named after it. Two images with the same name (a/photo.jpg and
    b/photo.jpg) get photo.png and photo-2.png, so neither result overwrites the other."""
    if not out_dir:
        return [None] * len(images)
    used, paths = set(), []
    for image in images:
        stem = Path(image.split(":", 1)[1] if image.startswith("scene:") else image).stem
        name, n = f"{stem}{suffix}", 1
        while name.lower() in used:   # Windows and macOS file names ignore case
            n += 1
            name = f"{stem}-{n}{suffix}"
        used.add(name.lower())
        paths.append(Path(out_dir) / name)
    return paths


def _check_output(path, args, inputs) -> None:
    """Refuse to overwrite a file unless --force, and never write over one of the input pictures."""
    path = Path(path)
    if not path.exists():
        return
    resolved = path.resolve()
    for image in inputs:
        # samefile also catches names that differ only in case on file systems that ignore it (macOS, Windows)
        if not image.startswith("scene:") and Path(image).exists() and (Path(image).resolve() == resolved
                                                                         or os.path.samefile(image, path)):
            raise FileExistsError(f"{path} is one of the input pictures; choose another output name")
    if not args.force:
        raise FileExistsError(f"{path} already exists; use --force to overwrite it")


def cmd_extract(args) -> int:
    if args.together:
        return _extract_together(args)
    if len(args.image) > 1 and args.output:
        raise ValueError("with several images, use -d/--out-dir instead of -o (or --together for one palette)")
    fmt = _fmt_for(args.output, args.format)
    if fmt == "ase" and not (args.output or args.out_dir):
        raise ValueError("ASE is a binary format: give a file with -o")
    if args.out_dir:
        fmt = fmt or "json"
        Path(args.out_dir).mkdir(parents=True, exist_ok=True)

    paths = _out_paths(args.out_dir, args.image, "." + _EXT[fmt]) if fmt else [None] * len(args.image)

    def one(i, image):
        img = load_image(image, max_side=ANALYSIS_SIDE, alpha=True, wide=getattr(args, "wide", False))
        colours, shares = palette(img, args.colours, space=args.space, seed=args.seed, vivid=args.vivid, gamut=_gamut(args))
        _note_fewer(image, colours, args.colours)
        if fmt is None:
            if len(args.image) > 1:
                print(f"{image}")
            print(_swatches(colours, shares))
            return None
        path = paths[i] or args.output
        if path:
            _check_output(path, args, args.image)
            _write_palette(path, colours, shares, fmt, args.name or "palette")
            if len(args.image) == 1:
                print(f"Wrote {len(colours)} colours to {path} ({fmt})", file=sys.stderr)
            return path
        sys.stdout.write(export(colours, shares, fmt, name=args.name or "palette"))
        return None

    return _batch(args.image, one, "palettes")


def _extract_together(args) -> int:
    """One palette for a whole set of pictures, each counting equally."""
    if args.out_dir:
        raise ValueError("--together makes one palette: use -o for its file, not -d")
    images = [load_image(image, max_side=ANALYSIS_SIDE, alpha=True, wide=getattr(args, "wide", False)) for image in args.image]
    colours, shares = palette(images, args.colours, space=args.space, seed=args.seed, vivid=args.vivid, gamut=_gamut(args))
    fmt = _fmt_for(args.output, args.format)
    if fmt is None:
        print(_swatches(colours, shares))
        return 0
    if args.output:
        _check_output(args.output, args, args.image)
        _write_palette(args.output, colours, shares, fmt, args.name or "palette")
        print(f"Wrote {len(colours)} colours from {len(images)} pictures to {args.output} ({fmt})", file=sys.stderr)
    elif fmt == "ase":
        raise ValueError("ASE is a binary format: give a file with -o")
    else:
        sys.stdout.write(export(colours, shares, fmt, name=args.name or "palette"))
    return 0


def cmd_contrast(args) -> int:
    """Print which palette colours can be read on which, and suggest readable versions."""
    img = load_image(args.image, max_side=ANALYSIS_SIDE, alpha=True)
    colours, _ = palette(img, args.colours, seed=args.seed, vivid=args.vivid)
    hexes = [to_hex(c) for c in colours]
    table = contrast_table(np.round(np.clip(colours, 0, 1) * 255) / 255)   # as the hex codes are, not the exact colours
    width = 9
    print("Contrast ratio, text (row) on background (column). AA needs 4.5 (3 for large text), AAA needs 7.")
    print(" " * width + "".join(f"{h:>{width}}" for h in hexes))
    for i, h in enumerate(hexes):
        cells = []
        for j in range(len(hexes)):
            r = table[i, j]
            mark = "" if i == j else ("***" if r >= AAA else "**" if r >= AA else "*" if r >= AA_LARGE else "")
            cells.append(f"{'-' if i == j else f'{r:.1f}{mark}':>{width}}")
        print(f"{h:>{width}}" + "".join(cells))
    print("*** AAA   ** AA   * AA large text only")
    target = {"AA": AA, "AAA": AAA, "large": AA_LARGE}[args.level]
    print(f"\nFor each background, the palette colour that needs the least change to be readable ({args.level}, "
          f"ratio {target:g}), changed only in lightness:")
    for k, (bg, h) in enumerate(zip(colours, hexes)):
        if best_contrast(bg) < target:
            print(f"  on {h}: no colour reaches {target:g} on it; the most any can is {best_contrast(bg):.2f}, "
                  f"with {to_hex(best_text_colour(bg))}")
            continue
        options = []
        for j, c in enumerate(colours):
            if j != k:
                fixed = readable(c, bg, target)
                options.append((float(np.abs(rgb_to_oklab(fixed) - rgb_to_oklab(c)).sum()), hexes[j], fixed))
        if options:
            _, was, fixed = min(options, key=lambda o: o[0])
            change = "already readable" if to_hex(fixed) == was else f"from {was}"
            shown = np.round(np.clip(fixed, 0, 1) * 255) / 255
            print(f"  on {h}: {to_hex(fixed)} ({change}; contrast {float(contrast_table([shown, bg])[0, 1]):.2f})")
        else:
            print(f"  on {h}: {to_hex(best_text_colour(bg))}")
    return 0


def cmd_video(args) -> int:
    """Repaint every frame of an animation, or a folder of frames, with one plan so nothing flickers.

    Streams: the frames are read twice (once to plan, once to repaint) and written as they are done, so memory
    stays at about one frame however long the animation is.
    """
    from .imageio import frame_info, input_files, output_files, transfer_animation

    source = load_image(args.source, max_side=ANALYSIS_SIDE, alpha=True)
    colours, shares = palette(source, args.colours, seed=args.seed, vivid=args.vivid)
    print(_swatches(colours, shares))
    _check_output(args.output, args, [args.source, args.input])
    # Every file the frames will be written to, checked before any is: none may be one of the input pictures
    # (the palette's source, the animation, or a frame of the input folder), --force or not.
    inputs = [str(p) for p in input_files(args.input)] + ([] if args.source.startswith("scene:") else [args.source])
    for out in output_files(args.output, frame_info(args.input)["count"]):
        if out.exists():
            _check_output(out, argparse.Namespace(force=True), inputs)
    count = transfer_animation(args.input, args.output, colours, source_shares=shares, max_side=args.max_size,
                               smooth=not args.no_smooth, gamut=args.gamut, seed=args.seed, strength=args.strength,
                               match=args.match, lightness=args.lightness, spatial=args.spatial,
                               strictness=args.strictness, fraction=args.fraction, scenes=args.scenes,
                               progress=lambda i, n: print(f"\rframe {i}/{n}", end="", file=sys.stderr))
    print(file=sys.stderr)
    print(f"Saved {count} frames to {args.output}", file=sys.stderr)
    return 0


def _gamut(args) -> str:
    return "p3" if getattr(args, "wide", False) else "srgb"


def _repaint(args, mode: str) -> int:
    if len(args.target) > 1 and not args.out_dir:
        raise ValueError("with several targets, use -d/--out-dir to name the folder for the results")
    source = load_image(args.source, max_side=ANALYSIS_SIDE, alpha=True, wide=getattr(args, "wide", False))
    colours, shares = palette(source, args.colours, seed=args.seed, vivid=args.vivid, gamut=_gamut(args))
    print(_swatches(colours, shares))
    _note_fewer(args.source, colours, args.colours)
    if args.out_dir:
        Path(args.out_dir).mkdir(parents=True, exist_ok=True)

    paths = _out_paths(args.out_dir, args.target, ".png")

    def one(i, image):
        path = paths[i] or args.output
        _check_output(path, args, [args.source, *args.target])
        target = load_image(image, max_side=args.max_size, alpha=True, wide=getattr(args, "wide", False))
        if mode == "transfer":
            mask = None if args.only is None else colour_mask(target, args.only, tolerance=args.tolerance)
            result = transfer(target, colours, seed=args.seed, smooth=not args.no_smooth, strength=args.strength,
                              source_shares=shares, match=args.match, lightness=args.lightness, mask=mask,
                              gamut="p3" if getattr(args, "wide", False) else args.gamut, spatial=args.spatial,
                              strictness=args.strictness, fraction=args.fraction)
        else:
            result = posterise(target, colours, dither=args.dither)
        save_image(result, path, depth=getattr(args, "depth", 8))
        if len(args.target) == 1:
            print(f"Saved {path}", file=sys.stderr)
        return path

    return _batch(args.target, one, "pictures")


def _severity(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("severity must be between 0 and 1")
    return value


def cmd_cvd(args) -> int:
    """Show a picture as people with a colour-vision deficiency see it, and/or check its palette for colours
    they would confuse. With --check, the exit status is 1 if any pair is found."""
    from .vision import CVD_TYPES, cvd_confusions, simulate_cvd

    if not args.output and not args.check:
        raise ValueError("give -o FILE for the simulated picture, --check for the palette check, or both")
    found = False
    if args.check:
        img = load_image(args.image, max_side=ANALYSIS_SIDE, alpha=True)
        colours, shares = palette(img, args.colours, seed=args.seed, vivid=args.vivid)
        print(_swatches(colours, shares))
        kinds = [args.type] if args.type else list(CVD_TYPES)
        pairs = cvd_confusions(colours, kinds, severity=args.severity, threshold=args.threshold)
        names = {"protan": "protan (red-weak)", "deutan": "deutan (green-weak)", "tritan": "tritan (blue-weak)"}
        print(f"\nPairs that become hard to tell apart (CIEDE2000 below {args.threshold:g}), severity {args.severity:g}:")
        for kind, ps in pairs.items():
            if not ps:
                print(f"  {names[kind]}: none")
            for pr in ps:
                found = True
                print(f"  {names[kind]}: {to_hex(colours[pr.i])} and {to_hex(colours[pr.j])} "
                      f"(difference {pr.normal:.1f} -> {pr.simulated:.1f})")
    if args.output:
        _check_output(args.output, args, [args.image])
        img = load_image(args.image, max_side=args.max_size, alpha=True)
        save_image(simulate_cvd(img, args.type or "deutan", args.severity), args.output)
        print(f"Saved {args.output}", file=sys.stderr)
    return 1 if found else 0


def cmd_gamut(args) -> int:
    """Draw the palette (and a sample of the picture's colours) in the CIE 1931 xy diagram or on an OKLCh wheel."""
    from .gamutplot import gamut_svg, hue_wheel_svg

    img = load_image(args.image, max_side=ANALYSIS_SIDE, alpha=True, wide=args.wide)
    colours, shares = palette(img, args.colours, seed=args.seed, vivid=args.vivid, gamut=_gamut(args))
    draw = hue_wheel_svg if args.wheel else gamut_svg
    svg = draw(colours, shares, image=img if args.samples else None, samples=args.samples, seed=args.seed)
    _check_output(args.output, args, [args.image])
    with _atomic(args.output) as tmp:
        Path(tmp).write_text(svg, encoding="utf-8")
    print(f"Saved {args.output}", file=sys.stderr)
    return 0


def cmd_app(args) -> int:
    from .app import main as app_main

    return app_main()


def _max_pixels(text: str) -> int | str:
    if text.lower() == "none":
        return "none"
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f"expected a whole number of pixels of at least 1, or 'none', got {text!r}")
    return n


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="palette-thief",
        description="Steal the colours of one picture and repaint another with them.",
        epilog="Any IMAGE can also be a built-in demo scene: " + ", ".join(f"scene:{n}" for n in SCENES),
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--max-pixels", type=_max_pixels, default=None, metavar="N",
                   help="refuse pictures (and animation frames) of more than N pixels; 'none' for no limit "
                        "(default: Pillow's MAX_IMAGE_PIXELS, 89478485)")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def common(sp):
        sp.add_argument("-k", "--colours", "--colors", type=_colour_count, default=6, metavar="N",
                        help="number of colours, or 'auto' for as many as a person would tell apart (default: 6)")
        sp.add_argument("--seed", type=int, default=0, help="random seed, for repeatable palettes (default: 0)")
        sp.add_argument("--force", action="store_true", help="overwrite output files that already exist")
        sp.add_argument("--vivid", type=_strength, default=0.0, metavar="V",
                        help="favour colourful pixels, from 0 (colours by area, the default) to 1, so small striking "
                             "colours get a place in the palette")

    def transfer_options(sp):
        sp.add_argument("--no-smooth", action="store_true",
                        help="skip the edge-aware smoothing of colour shifts (faster, but grainier)")
        sp.add_argument("--strength", type=_strength, default=1.0, metavar="S",
                        help="how far to move towards the palette, from 0 (unchanged) to 1 (full, the default)")
        sp.add_argument("--match", choices=_match_names(), default="transport",
                        help="how target colours are paired with the palette: transport (optimal transport, weighted by how "
                             "much of each picture a colour covers; the default), sinkhorn (softer: each colour takes a blend "
                             "of the nearby palette colours), rank (darkest with darkest, as in 0.1), unbalanced (like "
                             "sinkhorn, but the palette's shares are a preference; see --strictness), partial (only "
                             "the part of the picture nearest the palette moves; see --fraction), or an installed matching plugin")
        sp.add_argument("--strictness", type=_positive, default=1.0, metavar="S",
                        help="with --match unbalanced: how closely the palette's shares are followed, above 0 (default 1); "
                             "small values send each colour to its nearest palette colours, large ones approach sinkhorn")
        sp.add_argument("--fraction", type=_fraction, default=0.8, metavar="F",
                        help="with --match partial: the share of the picture that moves, from above 0 to 1 (default 0.8); "
                             "colours far from every palette colour keep their colour")
        sp.add_argument("--lightness", type=_strength, default=0.5, metavar="L",
                        help="how far lightness follows the palette, from 0 (keep the picture's shading) to 1; default 0.5")
        sp.add_argument("--spatial", type=_spatial, default=0.0, metavar="P",
                        help="how much where a colour is counts, from 0 (only what colour it is; the default) to 2. "
                             "Above 0, regions of one colour (a sky and its reflection) can take different palette colours")
        sp.add_argument("--gamut", choices=["map", "clip"], default="map",
                        help="colours a screen can't show: map (keep hue and lightness, lose some colourfulness; the "
                             "default) or clip (clip each channel, as in 0.1)")

    ex = sub.add_parser("extract", help="print or save an image's palette",
                        description="Find an image's main colours with k-means in CIELAB.")
    ex.add_argument("image", metavar="IMAGE", nargs="+", help="one or more pictures")
    common(ex)
    ex.add_argument("-f", "--format", choices=_ALL_FORMATS,
                    help="output format (default: colour swatches, or picked from the -o extension; .ase is Adobe "
                         "Swatch Exchange, .tokens.json W3C design tokens)")
    ex.add_argument("--together", action="store_true",
                    help="make one palette for all the IMAGEs together, each counting equally")
    ex.add_argument("-o", "--output", metavar="FILE", help="write to a file instead of the terminal")
    ex.add_argument("-d", "--out-dir", metavar="DIR",
                    help="write one palette file per image into DIR, named after the image (json unless -f says otherwise)")
    ex.add_argument("--name", help="palette name used in css, scss, tailwind, gpl and svg output")
    ex.add_argument("--space", choices=["lab", "oklab", "rgb"], default="lab", help="colour space to cluster in (default: lab)")
    ex.add_argument("--wide", action="store_true",
                    help="keep colours beyond sRGB (Display P3 pictures, HDR): css, json and tokens output add Display P3 values")
    ex.set_defaults(func=cmd_extract)

    for name, mode, text in [("transfer", "transfer", "repaint TARGET in SOURCE's colours, keeping its shading"),
                             ("posterise", "posterise", "redraw TARGET using only SOURCE's colours")]:
        sp = sub.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".")
        sp.add_argument("source", metavar="SOURCE", help="picture to take the colours from")
        sp.add_argument("target", metavar="TARGET", nargs="+", help="one or more pictures to repaint")
        sp.add_argument("-o", "--output", default=f"{name}.png", metavar="FILE", help=f"result image (default: {name}.png)")
        sp.add_argument("-d", "--out-dir", metavar="DIR",
                        help="save each result as DIR/<name>.png; needed when there is more than one TARGET")
        sp.add_argument("--max-size", type=int, default=None, metavar="PX",
                        help="shrink TARGET so its longest side is at most PX pixels")
        if mode == "transfer":
            transfer_options(sp)
            sp.add_argument("--only", type=_hex_colour, metavar="COLOUR",
                            help="repaint only the parts of TARGET near this colour (a hex code such as '#3a7bd5')")
            sp.add_argument("--tolerance", type=float, default=15.0, metavar="D",
                            help="with --only, how far from COLOUR still counts, as a CIELAB distance (default: 15)")
            sp.add_argument("--wide", action="store_true",
                            help="keep colours beyond sRGB: read wide-gamut pictures in full and save the result in Display P3")
            sp.add_argument("--depth", type=int, choices=[8, 16], default=8,
                            help="bits per channel of the result; 16 writes a 16-bit PNG (default: 8)")
        else:
            sp.set_defaults(no_smooth=False, strength=1.0, match="transport", lightness=0.5, gamut="map", only=None, spatial=0.0,
                            strictness=1.0, fraction=0.8)
            sp.add_argument("--dither", choices=["floyd-steinberg", "bayer", "blue-noise"], default=None,
                            help="mix the palette colours in a fine pattern so areas keep their average colour: "
                                 "floyd-steinberg (error diffusion), bayer (ordered cross-hatch) or blue-noise (ordered, fine grain)")
        common(sp)
        sp.set_defaults(func=lambda a, m=mode: _repaint(a, m))

    ct = sub.add_parser("contrast", help="check which palette colours can be read on which (WCAG)",
                        description="Print the WCAG contrast ratio of every palette colour on every other, and the "
                                    "nearest readable text colour for each background.")
    ct.add_argument("image", metavar="IMAGE", help="picture to take the palette from")
    common(ct)
    ct.add_argument("--level", choices=["AA", "AAA", "large"], default="AA",
                    help="contrast to reach: AA (4.5, the default), AAA (7) or large (3, for large text)")
    ct.set_defaults(func=cmd_contrast)

    vd = sub.add_parser("video", help="repaint every frame of an animation or a folder of frames, without flicker",
                        description="Repaint an animated GIF, WebP or PNG, or a folder of frames, in SOURCE's colours. "
                                    "One plan is made from all the frames, so colours don't flicker.")
    vd.add_argument("source", metavar="SOURCE", help="picture to take the colours from")
    vd.add_argument("input", metavar="INPUT", help="an animated GIF/WebP/PNG, or a folder of frames (sorted by name)")
    vd.add_argument("-o", "--output", required=True, metavar="OUT",
                    help="an animated .gif/.webp/.png, or a folder to write numbered PNG frames into")
    vd.add_argument("--max-size", type=int, default=None, metavar="PX", help="shrink frames so the longest side is at most PX")
    transfer_options(vd)
    vd.add_argument("--scenes", action="store_true",
                    help="find the scene cuts and make one plan per scene, instead of one for the whole clip")
    common(vd)
    vd.set_defaults(func=cmd_video)

    app = sub.add_parser("app", help="open the drag-and-drop window (needs: pip install 'palette-thief[app]')")
    app.set_defaults(func=cmd_app)

    cv = sub.add_parser("cvd", help="see a picture as people with colour-blindness do, or check its palette",
                        description="Simulate a colour-vision deficiency (Machado et al. 2009) on IMAGE, and/or (--check) list "
                                    "the pairs of its palette colours that become hard to tell apart. With --check the exit "
                                    "status is 1 if any pair is found.")
    cv.add_argument("image", metavar="IMAGE", help="picture to simulate or check")
    cv.add_argument("--type", choices=["protan", "deutan", "tritan"], default=None,
                    help="the deficiency: protan (red cones), deutan (green cones; the default for -o) or tritan (blue "
                         "cones); --check checks all three unless this is given")
    cv.add_argument("--severity", type=_severity, default=1.0, metavar="S",
                    help="from 0 (normal vision) to 1 (dichromacy: protanopia, deuteranopia, tritanopia; the default)")
    cv.add_argument("-o", "--output", metavar="FILE", help="save the simulated picture here")
    cv.add_argument("--check", action="store_true", help="check the palette for colours that become hard to tell apart")
    cv.add_argument("--threshold", type=float, default=10.0, metavar="D",
                    help="with --check, the CIEDE2000 difference below which two colours count as hard to tell apart (default: 10)")
    cv.add_argument("--max-size", type=int, default=None, metavar="PX", help="shrink the picture so its longest side is at most PX")
    common(cv)
    cv.set_defaults(func=cmd_cvd)

    gm = sub.add_parser("gamut", help="draw the palette in the CIE 1931 chromaticity diagram (SVG)",
                        description="Draw IMAGE's palette, and a sample of its pixels, in the CIE 1931 xy chromaticity diagram "
                                    "with the sRGB and Display P3 gamuts, or (--wheel) on an OKLCh hue and chroma wheel.")
    gm.add_argument("image", metavar="IMAGE", help="picture to take the palette from")
    gm.add_argument("-o", "--output", default="gamut.svg", metavar="FILE", help="the SVG to write (default: gamut.svg)")
    gm.add_argument("--wheel", action="store_true", help="draw an OKLCh hue/chroma wheel instead of the xy diagram")
    gm.add_argument("--samples", type=int, default=1500, metavar="N",
                    help="pixels of the picture to show behind the palette (default: 1500; 0 for none)")
    gm.add_argument("--wide", action="store_true", help="keep colours beyond sRGB (Display P3 pictures, HDR)")
    common(gm)
    gm.set_defaults(func=cmd_gamut)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from . import limits

    try:
        chosen = {} if args.max_pixels is None else {"max_pixels": None if args.max_pixels == "none" else args.max_pixels}
        with limits.using(**chosen):
            return args.func(args)
    except (OSError, ValueError) as e:
        parser.exit(1, f"palette-thief: error: {e}\n")


if __name__ == "__main__":
    sys.exit(main())
