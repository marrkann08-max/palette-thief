"""The ``palette-thief`` command."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .core import palette, posterise, transfer
from .export import EXTENSIONS, FORMATS, export, to_hex
from .imageio import load_image, save_image
from .scenes import SCENES

# File extension for each format when -d/--out-dir names the files.
_EXT = {fmt: ext.lstrip(".") for ext, fmt in EXTENSIONS.items()} | {"tailwind": "json"}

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


def _colour_count(text: str) -> int:
    k = int(text)
    if not 1 <= k <= 32:
        raise argparse.ArgumentTypeError("choose between 1 and 32 colours")
    return k


def _strength(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("strength must be between 0 and 1")
    return value


def _fmt_for(path: str | None, fmt: str | None) -> str | None:
    if fmt or not path:
        return fmt
    return EXTENSIONS.get(Path(path).suffix.lower(), "hex")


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
        if not image.startswith("scene:") and Path(image).exists() and Path(image).resolve() == resolved:
            raise FileExistsError(f"{path} is one of the input pictures; choose another output name")
    if not args.force:
        raise FileExistsError(f"{path} already exists; use --force to overwrite it")


def cmd_extract(args) -> int:
    if len(args.image) > 1 and args.output:
        raise ValueError("with several images, use -d/--out-dir instead of -o")
    fmt = _fmt_for(args.output, args.format)
    if args.out_dir:
        fmt = fmt or "json"
        Path(args.out_dir).mkdir(parents=True, exist_ok=True)

    paths = _out_paths(args.out_dir, args.image, "." + _EXT[fmt]) if fmt else [None] * len(args.image)

    def one(i, image):
        img = load_image(image, max_side=ANALYSIS_SIDE, alpha=True)
        colours, shares = palette(img, args.colours, space=args.space, seed=args.seed, vivid=args.vivid)
        if len(colours) < args.colours:
            n = len(colours)
            print(f"{image}: the picture has only {n} distinct colour{'s' if n != 1 else ''}, so the palette has {n}.",
                  file=sys.stderr)
        if fmt is None:
            if len(args.image) > 1:
                print(f"{image}")
            print(_swatches(colours, shares))
            return None
        text = export(colours, shares, fmt, name=args.name or "palette")
        path = paths[i] or args.output
        if path:
            _check_output(path, args, args.image)
            Path(path).write_text(text, encoding="utf-8")
            if len(args.image) == 1:
                print(f"Wrote {len(colours)} colours to {path} ({fmt})", file=sys.stderr)
            return path
        sys.stdout.write(text)
        return None

    return _batch(args.image, one, "palettes")


def _repaint(args, mode: str) -> int:
    if len(args.target) > 1 and not args.out_dir:
        raise ValueError("with several targets, use -d/--out-dir to name the folder for the results")
    source = load_image(args.source, max_side=ANALYSIS_SIDE, alpha=True)
    colours, shares = palette(source, args.colours, seed=args.seed, vivid=args.vivid)
    print(_swatches(colours, shares))
    if args.out_dir:
        Path(args.out_dir).mkdir(parents=True, exist_ok=True)

    paths = _out_paths(args.out_dir, args.target, ".png")

    def one(i, image):
        path = paths[i] or args.output
        _check_output(path, args, [args.source, *args.target])
        target = load_image(image, max_side=args.max_size, alpha=True)
        if mode == "transfer":
            result = transfer(target, colours, seed=args.seed, smooth=not args.no_smooth, strength=args.strength,
                              source_shares=shares, match=args.match, lightness=args.lightness, gamut=args.gamut)
        else:
            result = posterise(target, colours)
        save_image(result, path)
        if len(args.target) == 1:
            print(f"Saved {path}", file=sys.stderr)
        return path

    return _batch(args.target, one, "pictures")


def cmd_app(args) -> int:
    from .app import main as app_main

    return app_main()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="palette-thief",
        description="Steal the colours of one picture and repaint another with them.",
        epilog="Any IMAGE can also be a built-in demo scene: " + ", ".join(f"scene:{n}" for n in SCENES),
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def common(sp):
        sp.add_argument("-k", "--colours", "--colors", type=_colour_count, default=6, metavar="N",
                        help="number of colours (default: 6)")
        sp.add_argument("--seed", type=int, default=0, help="random seed, for repeatable palettes (default: 0)")
        sp.add_argument("--force", action="store_true", help="overwrite output files that already exist")
        sp.add_argument("--vivid", type=_strength, default=0.0, metavar="V",
                        help="favour colourful pixels, from 0 (colours by area, the default) to 1, so small striking "
                             "colours get a place in the palette")

    ex = sub.add_parser("extract", help="print or save an image's palette",
                        description="Find an image's main colours with k-means in CIELAB.")
    ex.add_argument("image", metavar="IMAGE", nargs="+", help="one or more pictures")
    common(ex)
    ex.add_argument("-f", "--format", choices=list(FORMATS),
                    help="output format (default: colour swatches, or picked from the -o extension)")
    ex.add_argument("-o", "--output", metavar="FILE", help="write to a file instead of the terminal")
    ex.add_argument("-d", "--out-dir", metavar="DIR",
                    help="write one palette file per image into DIR, named after the image (json unless -f says otherwise)")
    ex.add_argument("--name", help="palette name used in css, scss, tailwind, gpl and svg output")
    ex.add_argument("--space", choices=["lab", "oklab", "rgb"], default="lab", help="colour space to cluster in (default: lab)")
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
            sp.add_argument("--no-smooth", action="store_true",
                            help="skip the edge-aware smoothing of colour shifts (faster, but grainier)")
            sp.add_argument("--strength", type=_strength, default=1.0, metavar="S",
                            help="how far to move towards the palette, from 0 (unchanged) to 1 (full, the default)")
            sp.add_argument("--match", choices=["transport", "rank"], default="transport",
                            help="how target colours are paired with the palette: transport (optimal transport, weighted by how "
                                 "much of each picture a colour covers; the default) or rank (darkest with darkest, as in 0.1)")
            sp.add_argument("--lightness", type=_strength, default=0.5, metavar="L",
                            help="how far lightness follows the palette, from 0 (keep the picture's shading) to 1; default 0.5")
            sp.add_argument("--gamut", choices=["map", "clip"], default="map",
                            help="colours a screen can't show: map (keep hue and lightness, lose some colourfulness; the "
                                 "default) or clip (clip each channel, as in 0.1)")
        else:
            sp.set_defaults(no_smooth=False, strength=1.0, match="transport", lightness=0.5, gamut="map")
        common(sp)
        sp.set_defaults(func=lambda a, m=mode: _repaint(a, m))

    app = sub.add_parser("app", help="open the drag-and-drop window (needs: pip install 'palette-thief[app]')")
    app.set_defaults(func=cmd_app)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as e:
        parser.exit(1, f"palette-thief: error: {e}\n")


if __name__ == "__main__":
    sys.exit(main())
