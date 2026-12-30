# Guarantees and numerical limitations

What the Python package promises, the test that holds it to each promise, the tolerances it works to, and what it
does not promise. Only what a test checks is listed as a guarantee; anything else on this page is described as a
limitation or a design value.

Most guarantees are property tests in `tests/test_guarantees.py`: Hypothesis draws random pictures in every form the
package accepts (float64 and float32, 8- and 16-bit, grey, grey with alpha, RGB, RGBA, single pixels, single rows and
columns, wide-gamut `WideImage`s), random palettes and random options. The default run draws 25 examples per test
(`GUARANTEE_EXAMPLES`); the nightly job runs `HYPOTHESIS_PROFILE=fuzz` (1000 examples per test).

Test names below are `file::test`, relative to `tests/`.

## Repainting

| Guarantee | Enforced by |
| --- | --- |
| `transfer(..., strength=0)` returns the picture: every pixel within half an 8-bit step, for every `match`, `smooth`, `spatial` and `gamut`, and alpha unchanged. | `test_guarantees.py::test_strength_zero_returns_the_input` |
| A pixel where `mask` is 0 is returned within half an 8-bit step, whatever the rest of the mask. | `test_guarantees.py::test_pixels_outside_the_mask_are_left_alone` |
| On a float64 RGB picture, `strength=0` and an all-zero mask give back the same 16-bit values (`save_image(..., depth=16)` cannot tell them apart). | `test_guarantees.py::test_untouched_pixels_are_returned_exactly` |
| Transparency is kept exactly: the alpha channel that comes out of `transfer`, `posterise` and `TransferPlan.apply` is the one that went in, bit for bit. | `test_guarantees.py::test_transparency_is_kept_exactly` |
| `posterise` uses only palette colours, exactly, and keeps the picture's shape (RGB stays RGB, RGBA stays RGBA); also for wide-gamut pictures and palettes. | `test_guarantees.py::test_posterise_uses_only_palette_colours_and_keeps_shape`, `test_guarantees.py::test_posterise_of_a_wide_picture_with_a_wide_palette_uses_only_its_colours` |
| `transfer` is `plan_transfer` followed by `TransferPlan.apply`, bit for bit. | `test_plan.py::test_transfer_is_plan_then_apply` |
| A saved plan (`save_plan`, `load_plan`) repaints bit for bit as the plan did, for several `match`, `spatial`, `strength` and `lightness` options. | `test_plan_files.py::test_saved_plan_applies_bit_for_bit` |
| A plan file from a newer format version is refused with a message naming the version to upgrade to. | `test_plan_files.py::test_future_version_says_to_upgrade` |
| `threads=` does not change the answer: `transfer` and `posterise` (with and without dithering) give the same bytes with 1, 2, 5 or all threads. | `test_core.py::test_threads_give_the_same_result_bit_for_bit` |
| Streaming an animation (`transfer_animation`) to a lossless format writes the 8-bit rounding of what the in-memory path (`transfer_frames`) gives, and holds about one frame in memory (under a quarter of the in-memory path's peak on a 60-frame clip). | `test_streaming.py::test_streamed_transfer_equals_the_in_memory_one`, `test_streaming.py::test_streaming_holds_about_one_frame` |

## Repeatability

| Guarantee | Enforced by |
| --- | --- |
| The same seed gives the same palette (colours and shares, exactly) and the same `transfer` bytes, for every `match` and with `spatial`; another seed still gives a valid picture in [0, 1]. | `test_guarantees.py::test_the_same_seed_gives_the_same_bytes` |
| The package's answers to fixed inputs stay as recorded in `fixtures/parity.json`, on every operating system and CPU in the CI matrix (x86-64 and ARM64, Linux and Windows, and macOS weekly), to the tolerances in [COMPATIBILITY.md](COMPATIBILITY.md#tolerances-between-the-two). | `test_fixtures.py` (every test) |

## Palettes

| Guarantee | Enforced by |
| --- | --- |
| `palette` returns between 1 and `k` colours, all in [0, 1], with shares that are non-negative, sum to 1 (to 1e-9) and are sorted from most to least common; for every `space`, with and without `vivid`. | `test_guarantees.py::test_palette_shares_sum_to_one_sorted_and_colours_on_screen` |
| A wide palette (`gamut="p3"`) fits Display P3 (to 1e-4), and an sRGB palette of the same wide picture is within [0, 1]. | `test_guarantees.py::test_wide_palettes_fit_display_p3`, `test_guarantees.py::test_srgb_palette_of_a_wide_picture_is_usable` |
| The k-means objective is as good as scikit-learn's (worst case within 5%, median within 0.5%). | `test_reference.py::test_kmeans_objective_is_as_good_as_scikit_learns` (CI `verify` job) |

## Exports

| Guarantee | Enforced by |
| --- | --- |
| Every text format (`hex`, `json`, `tokens`, `tailwind`, `css`, `scss`, `gpl`) reads back with the same hex codes as `to_hex`, in order, for any palette, including wide ones (whose fallback is the nearest sRGB hex). | `test_guarantees.py::test_every_text_export_reads_back_with_the_same_hex_codes` |
| `json`, `tokens` and `.ase` keep any palette name, and `.ase` colours are within one 8-bit step of the hex code (ASE stores float32). | `test_guarantees.py::test_json_tokens_and_ase_keep_any_name_and_every_hex` |
| A palette name cannot break the `css`, `scss` or `gpl` syntax. | `test_guarantees.py::test_names_cannot_break_the_text_formats` |
| A `Palette` saved in its native format reads back equal, provenance included; saved in any other text format it reads back with the same hex codes. | `test_palette_api.py::test_native_format_is_exact`, `test_palette_api.py::test_save_and_read_back` |

## Contrast

| Guarantee | Enforced by |
| --- | --- |
| Whatever `readable` returns reaches the ratio once rounded to 8 bits (as its hex code), whenever any colour can reach it on that background; otherwise it returns black or white, or with `strict=True` raises. | `test_design.py::test_readable_checks_the_hex_code_and_says_when_impossible`, `test_design.py::test_readable_reaches_the_ratio_and_keeps_the_hue` |
| A colour that already passes is returned unchanged; a changed colour keeps its hue (within 12 degrees, for colours with chroma). | `test_design.py::test_readable_reaches_the_ratio_and_keeps_the_hue` |
| Contrast ratios match the WCAG reference values. | `test_design.py::test_contrast_matches_wcag_reference_values` |

## Colour spaces and differences

| Guarantee | Enforced by |
| --- | --- |
| sRGB to CIELAB and back returns the colour to 1e-7 (float64), with `gamut="clip"` and `"map"`; float32 stays float32 and returns to 1e-5. | `test_guarantees.py::test_rgb_lab_rgb_round_trip` |
| sRGB to OKLab and back: 1e-7 (float64), 1e-5 (float32). | `test_guarantees.py::test_rgb_oklab_rgb_round_trip` |
| The float32 Lab path is within 1e-3 of float64 in Lab and within 1e-4 in RGB after the round trip. | `test_float32.py::test_float64_stays_float64_and_float32_stays_close` |
| Colours a screen can show are untouched by gamut mapping; mapped colours are in [0, 1]; lighter than white is white, darker than black is black; mapping keeps hue and lightness better than clipping, lightness within 0.021 in OKLab. | `test_gamut.py::test_colours_a_screen_can_show_are_untouched`, `test_gamut.py::test_mapped_colours_are_in_range`, `test_gamut.py::test_lighter_than_white_is_white_and_darker_than_black_is_black`, `test_gamut.py::test_mapping_keeps_hue_and_lightness_better_than_clipping` |
| CIEDE2000 matches Sharma, Wu and Dalal's published test pairs to 1e-4; it is 0 on identical colours, non-negative and symmetric (to 1e-12). `delta_e` likewise. | `test_ciede2000.py::test_matches_sharma_reference_pairs`, `test_guarantees.py::test_ciede2000_is_zero_on_itself_symmetric_and_non_negative`, `test_guarantees.py::test_delta_e_is_zero_on_itself_symmetric_and_non_negative` |
| CIELAB, OKLab, luminance, CIEDE2000, CIE94, CMC, CAM16-UCS, CVD simulation and chromatic adaptation agree with colour-science (and scikit-image where it has them). Tolerances are in each test; CIELAB is exact to 1e-9 given the same matrix and white. | `test_reference.py` (CI `verify` job, where none may be skipped) |

## Optimal transport

| Guarantee | Enforced by |
| --- | --- |
| `transport_plan` with `method="exact"` or `"sinkhorn"` returns a finite plan with no negative mass whose row and column sums are the normalised `a` and `b`, to 1e-9. | `test_guarantees.py::test_transport_plans_have_the_given_marginals_and_no_negative_mass` |
| The exact plan costs no more than any other plan with the same marginals (to 1e-9 of the largest cost). | `test_guarantees.py::test_exact_plans_cost_no_more_than_any_feasible_plan` |
| The exact plan's cost equals POT's network simplex and SciPy's linear programme (1e-9 and 1e-8); its marginals match to 1e-12. | `test_reference.py::test_transport_cost_matches_pot_network_simplex`, `test_reference.py::test_transport_cost_matches_a_linear_programme` |
| Sinkhorn handles negative costs (a constant shift changes no plan's ranking). | `test_guarantees.py::test_sinkhorn_with_negative_costs_finds_the_cheap_plan` |
| Sinkhorn and unbalanced Sinkhorn match POT's plans (1e-6 and 1e-9). | `test_reference.py::test_sinkhorn_matches_pot`, `test_reference.py::test_unbalanced_sinkhorn_matches_pot` |
| The unbalanced plan is a stationary point of its objective, is symmetric, and approaches the balanced plan as `reg_m` grows (to 1e-4 at `reg_m=1e4`). | `test_transport_variants.py::test_unbalanced_plan_is_a_stationary_point`, `test_transport_variants.py::test_unbalanced_is_symmetric`, `test_transport_variants.py::test_unbalanced_approaches_the_balanced_plan_as_reg_m_grows` |
| The partial plan moves exactly `mass` (to 1e-12) within the marginals, its cost grows convexly with `mass`, and `mass=1` is the exact plan; it matches POT. | `test_transport_variants.py::test_partial_moves_exactly_the_mass_asked_within_the_marginals`, `test_transport_variants.py::test_partial_cost_grows_with_mass_and_reaches_the_exact_plan`, `test_reference.py::test_partial_transport_matches_pot` |

## Hostile input

| Guarantee | Enforced by |
| --- | --- |
| Pictures over the pixel limit, decompression bombs, colour-profile bombs, and files whose headers claim huge sizes or frame counts are refused before the memory is allocated; broken profiles and HDR headers cannot make pixels NaN. | `test_security.py` (for example `test_png_bomb_is_refused_by_the_pixel_limit_on_both_decoders`, `test_8bit_png_colour_profile_bomb_is_refused`, `test_animated_png_claiming_two_billion_frames_fails_fast`, `test_hdr_exposure_cannot_make_pixels_nan`) |
| An output file never overwrites an input, and a failed write leaves nothing behind. | `test_security.py::test_an_output_can_never_overwrite_an_input`, `test_security.py::test_unwritable_outputs_fail_cleanly_and_leave_nothing_behind` |

## Numerical tolerances by design

These are the values the code works to. They are design values, read from `src/palette_thief/core.py`; the tests above
check their consequences, not each threshold.

| Where | Value |
| --- | --- |
| float32 Lab conversion | documented as within 1e-4 in Lab of float64 (`rgb_to_lab`'s docstring); the test above checks 1e-3 |
| Full-size step of `transfer` | float32, documented as within 1e-5 of float64 (far below one 8-bit step) |
| Gamut mapping | CSS Color 4: chroma binary search, 14 steps (to 2^-14), stopping when clipping is within 0.02 in OKLab (one just-noticeable difference) |
| "Outside the gamut" | a linear channel below -1e-7 or above 1 + 1e-7 |
| k-means | at most `iters=30` iterations; stops when no centre moves by more than 1e-4 |
| Exact transport | successive shortest paths; masses below 1e-12 count as empty; distance changes under 1e-12 × (largest cost + 1) are ignored; at most 4 (n + m)^2 augmentations |
| Sinkhorn | log domain with epsilon scaling: eps = `reg` × mean cost (at least 1e-9 × mean cost), halved from the mean cost down to that. Intermediate stages stop when the row sums are within 1e-3 (L1); the last within 1e-7, after at most 5000 iterations per stage. The plan is then rounded to exact marginals (Altschuler, Weed and Rigollet 2017). |
| Unbalanced Sinkhorn | as Sinkhorn, with rho = `reg_m` × mean cost; a stage stops when no potential moves by more than tol × eps, tol 1e-4 for intermediate stages and 1e-9 for the last, after at most 20000 iterations per stage. No rounding: the marginals are only approximately `a` and `b`, by design. |
| Partial transport | exact (the exact solver on the problem with one dummy point added to each side) |
| `match="sinkhorn"` and `"unbalanced"` in `transfer` | `reg` 0.05 |

## Known limitations

- **No convergence report.** Sinkhorn and unbalanced Sinkhorn stop silently at their iteration limits: there is no
  warning or diagnostic when a stage ends before its tolerance. For Sinkhorn, the final rounding still makes the
  marginals exact, but the plan may be further from the regularised optimum than the tolerance says. Very small `reg`
  (relative to the spread of the costs) makes this more likely.
- **Unbalanced plans do not have the given marginals.** That is the method: mass that is expensive to move is dropped.
- **Bit-for-bit repeatability is per platform.** The same seed gives the same bytes on one machine and NumPy build.
  Across CPUs and NumPy builds (different SIMD paths), results can differ in the last bits; `test_fixtures.py` holds
  them to the recorded answers within the tolerances above, not exactly.
- **The JavaScript port is not bit-identical** to the Python package and uses different random numbers; see
  [COMPATIBILITY.md](COMPATIBILITY.md#known-differences-in-answers) (including rounding at exact halves and the OKLCh
  lightness-1 edge).
- **Whole pictures in memory.** A single picture is processed in memory (`transfer` works through it in bands, but
  the picture and its result are both held); there is no tiling for pictures larger than memory. Animations stream
  one frame at a time.
- **Small palettes.** `transport_plan` is meant for palette-sized sets: the exact solver's cost grows steeply with the
  number of points. Use `method="sinkhorn"` for hundreds of points.
- **"Within half an 8-bit step", not exact,** for the strength-0 and mask-0 guarantees on general input: colours go
  through Lab, and float32 or integer pictures are converted. Only the float64 RGB case is checked to be exact at 16
  bits.
- **Reference agreement is only checked where the reference libraries are installed.** `test_reference.py` skips
  without colour-science, scikit-image, POT, SciPy or scikit-learn; the CI `verify` job installs them all and fails
  if any test is skipped.
