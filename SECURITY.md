# Security policy

## Supported versions

The Python package (PyPI) and the JavaScript package (npm) share version numbers. Releases are published to PyPI;
npm publishing is set up but not yet switched on, so npm has no release yet.

| Version | Security fixes |
| --- | --- |
| 0.2.x | Yes: the latest 0.2 release. 0.2.0 has a memory problem with tampered PNG files, fixed on `main` for the next release |
| 0.1.x | No: upgrade to 0.2 (0.1.0 has the same PNG problem) |
| The browser app | Only the current version at [marrkann08-max.github.io/palette-thief](https://marrkann08-max.github.io/palette-thief/) |

## Reporting a vulnerability

Please report security problems privately through GitHub: on the repository's **Security** tab choose **Report a vulnerability** ([direct link](https://github.com/marrkann08-max/palette-thief/security/advisories/new)). Don't open a public issue.

Include what an attacker could do, the version, and the smallest file or steps that show it. You'll get an answer within a week. Once it's fixed, a release goes out and you'll be credited in the advisory unless you'd rather not be.

## What counts

[docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) lists every input (each picture format, colour profiles, palette and plan
files, plugins, the command line, the GitHub Action and the browser app) with its threats, what defends it and what
remains.

Palette Thief opens image files that may come from anyone, so the interesting cases are:

- a crafted image that crashes the process in a way that isn't a clear error, exhausts memory far beyond its size, or runs code (images are decoded by [Pillow](https://pillow.readthedocs.io/en/stable/releasenotes/); problems in Pillow itself belong upstream, but tell us if Palette Thief's use of it makes them worse);
- the command writing anywhere other than the output it was given;
- the browser demo sending a picture off the device (it is meant to do everything locally) or running script from an uploaded file.

The browser demo is a static page with no server side and no cookies. The package has no network access except in the benchmark scripts, which download a fixed, SHA-256-checked photo set.

## What is defended today

- **Decompression bombs.** The library's own 16-bit PNG and Radiance HDR readers refuse a header that claims more pixels than Pillow would open, before allocating anything; PNG pixel data is inflated only up to the size the header states, and an HDR file too short for its stated size is refused. Other formats rely on Pillow's own pixel limit, which applies to each frame of an animation. An animated PNG that claims billions of frames fails quickly.
- **Input formats.** Pictures are opened only as PNG, JPEG, GIF, WebP, TIFF or BMP. Pillow's rarer readers (some of which allocate what a tiny file's header claims before checking it) are never tried; a picture in another format is refused with a clear error.
- **Configurable limits.** `palette_thief.limits.Limits` bounds the pixels of one picture or frame (by default `PIL.Image.MAX_IMAGE_PIXELS`, 89,478,485, where Pillow warns of a bomb), the pixels `load_frames` holds in all (100,000,000 by default; `iter_frames` and `transfer_animation` stream one frame at a time), the number of frames (10,000), the size of an embedded colour profile (1 MiB) and the size of the file (512 MiB). Set them per call (`load_image(..., limits=Limits(max_pixels=...))`), for a block of code in one thread (`with palette_thief.limits.using(max_pixels=...)`) or for the process (`limits.set_default`); on the command line, `palette-thief --max-pixels N`. The defaults suit a desktop: one picture at the limit still takes about 5 GiB to repaint, so a service reading files from strangers should lower `max_pixels` (for example to 25 megapixels) and `max_file_bytes` to what it expects. HDR exposures and colour-profile tone curves that would give NaN or infinite pixels are ignored or refused, and precise reads check their result is finite.
- **Palette and plan files** in every format either load or raise a `PaletteThiefError` (`InvalidPaletteError`, `UnsupportedFormatError`, `PlanFormatError`), in time and memory bounded by their size. `tests/test_deserialiser_fuzz.py` feeds them random bytes, mutated real files and structurally random JSON.
- **Damaged and hostile files** are refused with an `UnreadableFileError` (an `OSError`) naming the file, whatever the decoder tripped over, rather than an arbitrary exception.
- **Outputs.** The command never overwrites an existing file without `--force` and never writes over one of its input pictures. Pictures, animation frames and `Palette.save` files are written to a temporary file and moved into place, so a failure doesn't leave a half-written file.
- **The browser app** runs every page under a strict Content Security Policy: scripts only from the site itself, no inline scripts or event handlers, nothing loaded from other sites, no plugins (`object-src 'none'`), and WebAssembly through `wasm-unsafe-eval` only. Its network use is limited to its own files (the page, its code and the demo scenes); pictures are decoded and processed in the page's workers.
- **Tests.** `tests/test_security.py` builds decompression bombs, lying headers and broken ICC profiles in PNG, GIF, WebP, animated PNG and HDR files, a few hundred bytes to a few kilobytes each, and requires each to be refused quickly and under a memory bound. The same files are kept in `tests/corpus/`, and a nightly job mutates them with Hypothesis. `tests/e2e/test_csp.py` loads every page with its policy enforced.
- **The GitHub Action** passes its inputs to the shell only through quoted environment variables, never as `${{ }}` inside a script (`tests/test_action.py`), and takes paths with spaces.
- **Static analysis.** CodeQL scans the Python and JavaScript code on every push and weekly.
- **Supply chain.** Dependencies are checked with pip-audit in CI and kept current by Dependabot; GitHub Actions are pinned to commit SHAs. Releases are built reproducibly, with a CycloneDX SBOM and signed build provenance (`gh attestation verify <file> -R marrkann08-max/palette-thief`), and published to PyPI by trusted publishing (no stored token) and to npm with provenance.

## Known gaps

There has been no independent security review.
