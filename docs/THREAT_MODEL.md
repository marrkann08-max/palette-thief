# Threat model

This document lists every way data gets into Palette Thief from outside. For each one it gives what is at risk, what
an attacker could try, what stops them today (with the code and the tests that check it) and what is still possible.
It describes the code as it is. Anything not listed under "mitigation" is not defended. How to report a problem is in
[SECURITY.md](../SECURITY.md).

**Assets.** The things worth protecting are:

- **Availability.** The process, or the browser tab, should not hang or run out of memory. This matters most when a
  server or CI job reads files from strangers.
- **Integrity of the user's files.** Nothing should be written except the output that was asked for.
- **Code execution.** No input file should run code.
- **Privacy.** In the browser app, pictures should never leave the device.
- **Correct results.** A damaged input should not silently produce wrong colours (NaN, infinities) that end up in an
  output.

**Trust boundary.** Pictures, palette files, plan files and settings files are *untrusted data*, whoever supplied
them. Python code (the library, its dependencies and any plugin) and the command line a user types are *trusted*: they
already run with the user's rights.

## Pictures

Entry points: `load_image`, `load_frames`, `iter_frames`, `frame_info`, `transfer_animation`, `Palette.from_image`,
every command-line subcommand that takes an `IMAGE`, and the desktop window (`palette-thief app`), which opens dropped
files with `load_image`.

| Format | Decoder |
| --- | --- |
| PNG, 8-bit, or interlaced at any depth | Pillow (libpng is not used; Pillow has its own PNG reader and uses zlib) |
| PNG, 16-bit, not interlaced | the library's own reader, `rawio.read_png` |
| Radiance HDR (`.hdr`) | the library's own reader, `rawio.read_hdr` |
| JPEG, and MPO (several JPEGs in one file) | Pillow, with libjpeg |
| GIF, still or animated | Pillow |
| WebP, still or animated | Pillow, with libwebp |
| TIFF | Pillow, with libtiff |
| BMP | Pillow |
| Anything else | refused: `imageio._open` passes `formats=READ_FORMATS` to Pillow |

The table below covers all of these formats. Where a format differs, the row says so.

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **Decompression bomb:** a small file whose header claims a huge picture. | `limits.Limits.max_pixels`. By default this is `PIL.Image.MAX_IMAGE_PIXELS` (89,478,485 pixels, where Pillow itself warns of a bomb; about 5 GiB to repaint). It can be changed per call, per `limits.using` block or for the whole process, and on the command line with `--max-pixels`. Through Pillow, the size is checked right after the header is parsed and before any decoding (`imageio._open`), and again for every animation frame (`imageio._frames_within`). The 16-bit PNG and HDR readers check the header before they allocate anything (`rawio._check_size`). PNG pixel data is inflated only up to the size the header states (`rawio._inflate`). Files are opened through `imageio._FileReader`, which never reads past the end of the file in one call: Pillow skips the rest of a PNG data chunk with one read of the length the chunk claims, and a few hundred bytes claiming a 1.5 GB chunk once made Python set aside 1.5 GB. An HDR file that is too short for the size it claims is refused before allocation. | `tests/test_security.py` (bombs and lying headers in PNG, GIF, WebP, APNG and HDR, run under a memory and time bound, including `test_png_whose_data_chunk_claims_more_than_the_file_holds_allocates_little`), `tests/test_limits.py` (each reader accepts a picture at the limit and refuses one a pixel over it) | A picture under the limit can still be large. At the default, one RGB picture takes about 4 GB as float64. Services that read untrusted files should set a lower `max_pixels`. Pillow's C decoders allocate outside Python's view, so they are trusted to respect the size they were given. |
| **Animation bomb:** millions of frames, or many large frames. | `Limits.max_frames` (10,000 by default) is checked against the frame count before the first frame is decoded. That count is what the file claims for APNG and WebP, and comes from a scan of the file for GIF. `Limits.max_total_frame_pixels` (100,000,000 by default, about 2.4 GB of float pixels) bounds what `load_frames` holds. `iter_frames` and `transfer_animation` hold one frame at a time. | `tests/test_limits.py`, `tests/test_io_hardening.py` | Within `max_frames`, an animation of many tiny frames takes time in proportion to its size. Counting a GIF's frames reads the whole file. |
| **Oversized file.** | `Limits.max_file_bytes` (512 MiB by default) is checked before the file is opened, for paths only. | `tests/test_limits.py` | File objects are not checked. The 16-bit PNG and HDR readers read the whole file into memory. |
| **Malformed data** that crashes a decoder or raises an unexpected exception. | Any decoder error becomes `UnreadableFileError` (an `OSError`) naming the file (`imageio._readable`, `_DECODE_ERRORS`). | `tests/test_fuzz.py` (corrupted files in every format), `tests/test_security.py` (mutated corpus in `tests/corpus/`; thousands of examples nightly with `HYPOTHESIS_PROFILE=fuzz`) | Memory-safety bugs in Pillow, libjpeg, libwebp, libtiff or zlib are out of the library's reach. They are fixed by upgrading Pillow, which Dependabot and pip-audit track. |
| **Pillow's rarer format readers**, some of which allocate whatever a few header bytes claim. | They are never tried: only `READ_FORMATS` are opened. | `tests/test_security.py` | None known. |
| **Non-finite pixels:** HDR exposure, or a colour profile, that turns pixels into NaN or infinity. | HDR exposures that are zero, negative or non-finite are ignored (`rawio.read_hdr`). A profile that gives non-finite pixels is ignored, with a warning or a `StrictModeError` (`imageio._apply_profile`). Precise reads check that their result is finite. | `tests/test_security.py`, `tests/test_wide_io.py` | None known. |
| **EXIF orientation** values outside 1 to 8. | Ignored (`imageio._orient`, and Pillow's `exif_transpose`). | `tests/test_wide_io.py` | None known. |
| **Path tricks in `IMAGE`:** `scene:` names, folders of frames. | `scene:` names come from a fixed table, and an unknown one raises `InvalidOptionError`. A folder is read only for files with picture extensions (`imageio._frame_files`). | `tests/test_cli.py` | The user chooses which files to read. Reading is not sandboxed. |

## Colour profiles (ICC)

Profiles are embedded in PNG (`iCCP`), JPEG (`APP2`), TIFF and WebP files.

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **Profile bomb:** a compressed `iCCP` chunk that inflates to gigabytes. | Only `Limits.max_profile_bytes` (1 MiB by default) is ever inflated (`rawio.read_png`). Pillow stops a PNG profile at 1 MiB (`PngImagePlugin.MAX_TEXT_CHUNK`). The profile size of every picture opened through Pillow is checked against the limit (`imageio._check_profile`). | `tests/test_io_hardening.py`, `tests/test_limits.py` | A JPEG profile is assembled from `APP2` segments and is bounded only by the file's size before the check. |
| **Malformed profile** in the library's own matrix/TRC parser (`icc.MatrixProfile`): bad offsets, singular matrices, absurd tone curves. | Parse errors make the profile unusable. The picture is then read as sRGB, with a warning or, with `strict=True`, an error (`icc.matrix_profile`). Curves that give non-finite values are refused. | `tests/test_icc.py`, `tests/test_security.py` (broken profiles) | Profiles the library does not parse itself go to LittleCMS through Pillow's `ImageCms`, so LittleCMS's own robustness applies. |

## Palette files

Entry points: `Palette.from_file` and `Palette.from_dict` (and the code that calls them). Formats: the library's own
`.palette.json`, `json`, W3C design `tokens`, `tailwind`, CSS custom properties (with a Display P3 `@media` block),
`scss`, GIMP `gpl`, `svg`, hex lists and Adobe `ase`. The reader is chosen from the file's content, not its name
(`api._parse_palette`).

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **Unexpected exception** from malformed content: ragged arrays, integers too large for a float, number-like text that does not parse, keys that `str.isdigit` accepts but `int` does not. | Each case found by fuzzing is handled where it happens (`api.py`). As a backstop, any parsing exception becomes `InvalidPaletteError` (`api._PARSE_ERRORS`). Colours and shares go through the same checks as any palette: the right shape, finite and in range (`export._check`). | `tests/test_deserialiser_fuzz.py` (random bytes, mutated real files in every format, structurally random JSON, and a regression case for each bug found), `tests/test_palette_api.py` | None known. |
| **Hang:** a regular expression with quadratic or exponential behaviour. | The CSS and SCSS patterns never match across a line break (`api._parse_custom_properties`). The other patterns are linear. | `tests/test_deserialiser_fuzz.py::test_custom_property_parsing_is_linear`; every fuzz example must finish within 2 s | None known. |
| **Memory:** an ASE file claiming 4 billion blocks, or deeply nested JSON. | ASE blocks are read only as far as the data goes. Every block consumes at least 6 bytes, so the claimed count cannot make the loop allocate. Deep nesting raises a parse error. | `tests/test_deserialiser_fuzz.py` (memory bound of 20 MB for each example) | The whole file is read into memory, and there is no size limit on palette files. A palette has as many colours as its file lists. |
| **Injection into exported text:** a palette name from a file (a GIMP `Name:` line, an SVG `<title>`) written into CSS, SCSS, GPL or SVG output. | Names are made into a slug for CSS and SCSS (`export._slug`), put on one line for GPL (`export._one_line`), and XML-escaped for SVG (`export._xml_text`). JSON is written with `json.dumps`. | `tests/test_core_fixes.py::test_gpl_name_is_one_line_and_svg_is_xml` | None known. |

## Transfer plan files

Entry points: `load_plan`, `plan_from_dict` and `TransferPlan.from_dict`.

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **Malformed or hostile JSON:** wrong types, NaN, numbers too large for a float, a future format version, deep nesting. | Every field is checked (`plans.plan_from_dict`, `plans._matrix`). Centres and shifts must lie within ±1,000 (`plans.MAX_PLAN_VALUE`; real ones are CIELAB values), since huge finite values overflowed into NaN pixels when applied. `NaN` and `Infinity` literals are refused (`plans._no_constant`). Text that is not UTF-8, JSON that does not parse, and nesting too deep to parse all raise `PlanFormatError`. | `tests/test_deserialiser_fuzz.py`, `tests/test_plan_files.py` | None known. |
| **Huge plans.** | `Limits.max_data_file_bytes` (16 MiB by default) is checked before a plan or palette file is read, and a plan holds at most 4,096 clusters (`plans.MAX_PLAN_CLUSTERS`). JSON arrays are written out in full, so reading a plan allocates a small multiple of the file's size, never an amount a field merely claims. | `tests/test_deserialiser_fuzz.py::test_a_big_plan_costs_memory_in_proportion_to_its_size`, `tests/test_plan_files.py` | Within the limits, applying a plan is slow in proportion to its number of clusters. |
| **Code in a plan.** | Plans are JSON, read with `json.loads`. Nothing in them is imported or evaluated, and `options` is stored as data. | `tests/test_plan_files.py` | None known. |

## Plugins (entry points)

Clustering and matching methods can come from installed packages, through the `palette_thief.clustering` and
`palette_thief.matching` entry-point groups (`plugins.py`).

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **A malicious plugin.** | None: **installing a plugin means trusting it.** A plugin is ordinary Python code. It runs with the user's rights and can do anything the user can. What the library limits is *when* plugin code runs: entry points are loaded only when their name is first asked for, so importing `palette_thief` imports no plugin. A plugin also cannot replace a built-in method without `replace=True`. | `tests/test_plugins.py` | Every risk of installing any Python package applies. Install plugins only from sources you trust. |
| **A buggy plugin** that returns the wrong shapes, NaN or out-of-range labels. | Results are checked, and a plugin that fails or returns something unusable raises `PluginError`. | `tests/test_plugins.py` | Only the result is checked. A plugin that hangs or uses a lot of memory is not stopped. |

## Command-line arguments and paths

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **Overwriting files.** | An existing file is overwritten only with `--force`. An input picture is never overwritten, even with `--force` (`cli._check_output` compares resolved paths and uses `os.path.samefile`). Outputs are written to a temporary file and then moved into place (`imageio._atomic`). With `-d`, two inputs with the same name get different output names (`cli._out_paths`). | `tests/test_security.py::test_an_output_can_never_overwrite_an_input`, `::test_batch_results_with_clashing_names_never_overwrite_each_other`, `tests/test_cli.py` | Paths are not sandboxed. `-o` and `-d` write wherever the user points them, as any command-line tool does. |
| **Bad option values.** | Options are parsed by `argparse` with range-checked types. Library errors exit with status 1 and a one-line message (`cli.main`). | `tests/test_cli.py`, `tests/test_fuzz.py` (random command lines) | None known. |

## The GitHub Action (`action.yml`)

Inputs: `image`, `colours`, `output`, `format`, `name`, `vivid` and `together`. These can come from a workflow that
copies text from a pull request.

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **Shell injection, or word splitting of paths with spaces.** | Every input is passed through `env:` and expanded only inside double quotes. No `${{ }}` expression appears in a `run:` script. Image paths can be given one per line, and a single existing path is taken whole. Options come before `--`, so a file name that starts with `-` is not read as an option. A multi-line `output` is refused, so it cannot add lines to `$GITHUB_OUTPUT`. | `tests/test_action.py` (a static check of the run scripts, plus the script run with bash on paths containing spaces, quotes and `$(...)`), `.github/workflows/action-test.yml` (a folder with spaces) | The action reads and writes wherever the workflow's paths point, inside the runner. A workflow that puts untrusted text into its *own* `run:` scripts is outside the action's control. |
| **Supply chain of the action itself.** | It installs Palette Thief from its own checked-out source, and `actions/setup-python` is pinned to a commit SHA. | none | Dependencies are installed from PyPI when the action runs, at the versions `pyproject.toml` allows. |

## The browser app (`docs/`)

Inputs: pictures uploaded, dropped or pasted; settings and palette files loaded with "Load settings"; demo scenes
fetched from the site itself.

| Threat | Mitigation | Tests | Residual risk |
| --- | --- | --- | --- |
| **A picture leaving the device.** | Pictures are decoded and processed in the page and its workers. The Content Security Policy (`connect-src 'self' blob: data:`) stops the page from sending data to another origin. The site has no server side and no cookies. | `tests/e2e/test_csp.py` (every page loaded with its policy enforced) | A browser extension, or a compromised copy of the site, is outside the app's control. |
| **Script from an uploaded file.** | The policy allows scripts from the site only, with no inline scripts or event handlers and `object-src 'none'`. Text from files goes into the page through `textContent`. The palette's HTML is built only from hex codes computed by the app. | `tests/e2e/test_csp.py` | None known. |
| **Hostile settings or palette files.** | `settings.js` `parseImport` refuses text over 2 MB. It checks the format and version, every option's type and range, at most 64 colours, and finite shares. | `js/app.test.mjs`, `tests/e2e/test_editing.py` | Parsing uses `JSON.parse` on up to 2 MB of text. |
| **Huge pictures.** | The browser decodes the upload (`createImageBitmap`). The app then shrinks it for processing, and exports are capped at 16,384 pixels a side. | none specific | Decoding the full picture is the browser's job, under the browser's limits. A huge picture can make the tab run out of memory. The library's `Limits` do not apply in the browser. |

## Out of scope

- Vulnerabilities in Python, NumPy, Pillow and its bundled C libraries, LittleCMS, pygame, or the browser. Report
  those upstream. Tell this project too if its use of them makes things worse.
- Denial of service by pictures that are within the configured limits but slow to process (for example a very large
  `k` or a very large picture with `--max-pixels none`).
- Side channels and timing.
