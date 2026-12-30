# Blind preference study: protocol

**Status: no results exist yet.** No answer file has been collected or analysed. Everything below was
fixed before any data were seen, and no number in this document is a study result: the only numbers are
from simulations of hypothetical studies (the power analysis), made to choose the sample size. Results
will be reported only from real participants' answer files, analysed exactly as described here.

## Amendment 1 (30 December 2026): a pilot

Made before any answer file was collected or looked at. With the first plan (26 choices, about 5
minutes, 120 participants, each sending a downloaded file by hand), people who took part did not send
their files, and 120 volunteers was out of reach. So the study becomes a pilot:

- **Shorter**: 12 comparisons and 2 attention checks (14 choices, about 2 minutes). Page version 3.
- **Answers sent by the page**: a finished run's answers go to an answers form (a Google Form) when the
  page has one set; downloading or copying them stays possible. The answers are unchanged: a random code,
  the choices and their times. The first screen says they are sent, and starting means agreeing to it.
- **One primary test**: with about 4 comparisons per rival per person, a pilot this size cannot test each
  rival separately (simulated power 0.41 for a 65/35 preference with 30 people, Holm over three rivals).
  The primary test is Palette Thief against **the three rivals together**: an exact two-sided sign test over
  participants on their net preference across all their comparisons, at alpha 0.05. The per-rival tests,
  Bradley–Terry model and the rest become secondary and descriptive.
- **Smallest effect of interest 65/35**, and **40 participants kept** (power below). A 60/40
  preference may well be missed: with 40 people the primary test finds one only 52–74% of the time.
- Only page version 3 answers are analysed; version 2 answers (none were collected) would be excluded.

The sections below are updated to match; the first plan is in this file's history.

- Study page: `docs/study/index.html` (page version 3), stimuli `docs/study/study.json` (stimulus version 2)
- Stimulus generator: `benchmarks/make_study.py`
- Analysis: `benchmarks/study.py` (command line) and `benchmarks/study_analysis.py` (statistics)
- Power analysis: `benchmarks/study_power.py`
- Tests of the analysis, on simulated data only: `tests/test_study.py`

## Question and hypotheses

Do people prefer Palette Thief's colour transfer to established methods, when each is set to keep about
as much of the picture's structure?

With p the share of decided comparisons in which Palette Thief is preferred to the rival it is shown
against (three rivals, below, together):

- **H0**: p = 0.5 (no preference either way).
- **H1**: p ≠ 0.5 (two-sided; a preference for the rivals is reported just as plainly).

Tested at alpha 0.05 by a sign test over participants (Analysis, step 1). The smallest effect of
interest is a 65/35 preference (p = 0.65 or 0.35).

Secondary, descriptive: each rival on its own (sign tests with Holm's correction), the Bradley–Terry
ordering of all four methods, each method's overall win rate, a left/right position bias, and agreement
between people.

## Methods compared

| Id | Method |
| --- | --- |
| `palette-thief` | Palette Thief's default transfer, palette of 6 colours from the source photo |
| `reinhard-50` | Reinhard et al.'s mean and variance transfer in Lab, mixed 50% with the original |
| `histogram-50` | Per-channel Lab histogram matching, mixed 50% with the original |
| `mkl-50` | Pitié and Kokaram's linear Monge–Kantorovich transfer, mixed 50% with the original |

The 50% mixes are the settings that keep about as much structure as Palette Thief's default
(see the trade-off chart in BENCHMARKS.md). Implementations are in `benchmarks/photos.py`.

## Stimuli

- 16 (source, target) photo pairs drawn by `benchmarks/make_study.py` from the **held-out test split** of
  `benchmarks/photo_set.json` (photos marked `"split": "test"`, never used to tune any default), with
  its own fixed seed (2027), each photo used at most once.
- Pairs whose colour schemes are nearly the same (sliced Wasserstein distance 8 or less between the two
  photos) are skipped, since there is nothing to judge.
- Each photo is shown at most 480 pixels across; each method's repaint is saved as JPEG quality 86.
- `study.json` records the split, the seed and the stimulus version. Regenerating the stimuli means
  bumping `VERSION` in `make_study.py`; answers to one version are never pooled with another.

## Procedure

Each participant opens the study page, reads two paragraphs of instructions and makes 14 choices:

- **12 comparisons.** Each shows the source photo ("colours from this photo"), the target photo as it
  was, and two repaints of the target labelled only A and B. The 12 are drawn at random, without
  replacement, from the 48 (photo pair, rival) combinations; every comparison is Palette Thief against
  one rival (so each rival gets about 4 per person). The answer is "A looks better", "B looks better" or
  "No preference" (buttons, or keys 1, 2, 3).
- **Randomisation.** The order of comparisons and which side Palette Thief appears on are random for
  each comparison, using the browser's cryptographic random generator. The method names are never shown.
- **2 attention checks**, inserted at random positions after the first three comparisons: one repaint
  against the same repaint with its colours inverted, the inverted copy on a random side. The correct
  answer is the picture that is not inverted.
- **Timing.** Response time runs from the moment both repaints have been decoded and shown.
- A browser that has finished gets its answers back instead of a new run (a person who clears their
  browser data could take part twice; the analysis cannot detect this).

- **Sending.** When the run ends, the page sends the answer file's contents to the answers form, once;
  if that fails (no connection) it tries again whenever the page is opened. The form's site gives no
  readable reply, so a request that went out counts as sent.

Participants are volunteers reached through the project's page and links. Nothing identifying is
collected; there is no payment.

## Answer format

The page exports one JSON file per participant (and sends the same text to the answers form):

```json
{
 "study": "palette-thief", "format": 2, "page_version": 3, "study_version": 2,
 "participant": "random UUID made in the browser",
 "started": "ISO time", "finished": "ISO time", "n_trials": 14,
 "answers": [
  {"trial": 0, "kind": "comparison", "item": 7, "trial_id": "7:mkl-50|palette-thief",
   "left": "mkl-50", "right": "palette-thief", "inverted": null,
   "choice": "right", "chosen": "palette-thief", "rt_ms": 3412},
  {"trial": 5, "kind": "attention", "item": 2, "trial_id": "2:attention",
   "left": "reinhard-50", "right": "reinhard-50", "inverted": "left",
   "choice": "right", "chosen": "reinhard-50", "rt_ms": 1890}
 ]
}
```

`choice` is `left`, `right` or `same` (no preference). For attention checks, `inverted` is the side
shown inverted. The analysis also reads the page's earlier format 1, though those answers were for
stimulus version 1 and are excluded as answers to other stimuli.

## Sample size

Chosen by simulation (`python benchmarks/study_power.py`, 2,000 simulated studies per cell, seed 2027).
The simulation runs the page's design exactly (12 of 48 comparisons, random sides, 15% "no preference")
and lets the chance of preferring Palette Thief vary between people and between photos (normal effects
on the logit scale, standard deviations below), with the average set to a 65/35 preference against
each rival. The test is the primary one: a participant-level sign test, the three rivals together,
alpha 0.05. Power to reject:

| Participants kept | person sd 0.5, photo sd 0.3 | person sd 1.0, photo sd 0.3 | person sd 1.0, photo sd 0.6 |
| --- | --- | --- | --- |
| 20 | 0.76 | 0.55 | 0.55 |
| 25 | 0.88 | 0.63 | 0.65 |
| 30 | 0.92 | 0.72 | 0.72 |
| 35 | 0.94 | 0.80 | 0.79 |
| 40 | 0.98 | 0.86 | 0.87 |
| 50 | 1.00 | 0.94 | 0.93 |

80% power needs 25, 40 and 40 kept participants in the three scenarios. How much people differ is not
known in advance, so the pilot plans for the hardest: **40 participants kept after exclusions**.
Collection stops when 40 runs pass the exclusions; the analysis is run once, then, with no looks at the
results before.

With 30 participants and person sd 1.0, a 60/40 preference is found 35% of the time, and with no real
preference the primary test rejects 2.5% of the time against a nominal 5% (it is conservative, being
discrete). Testing each rival separately, as the first plan did, would find a 65/35 preference only 41%
of the time at that size. A t-test on each person's share was considered and not chosen: in the same
simulation it rejected 6–7% of the time with no real preference.

The first plan (24 comparisons per person, a 60/40 preference against each rival, Holm over three
rivals) needed 120 participants; its table is in this file's history.

## Exclusions

Applied in this order, by `apply_exclusions` in `benchmarks/study_analysis.py`, and every count is
reported:

1. **Repeated participant id**: only the first file with a given id is kept.
2. **Unfinished**: fewer answers than the 14 trials of a run.
3. **Other stimuli**: `study_version` differs from `study.json`'s; **another page**: `page_version` is not 3.
4. **Attention**: any attention check failed (chose the inverted picture, or no preference).
5. **Rushing**: median response time across the run under 1,000 ms.
6. **Single fast responses**: any comparison answered in under 500 ms is dropped (the rest of that
   person's answers are kept).

## Analysis

All by `python benchmarks/study.py answers/*.json` (defaults: 2,000 bootstrap resamples, seed 0, ties split).

1. **Primary: Palette Thief against the rivals together** (`pooled_test`). Each participant's net
   preference over all their comparisons (won by Palette Thief minus won by its rival; no preference counts
   for neither) gives one sign; people with a net of zero drop out. Exact two-sided sign test on the signs;
   reject at 0.05. Also reported: the share of decided votes with a 95% Wilson interval, which treats votes
   as independent and is descriptive.
   **Secondary: each rival on its own**, by the same sign test with Holm's correction across the three
   rivals, and the vote-level exact binomial test (Holm-corrected).
2. **Bradley–Terry model**, fitted by maximum likelihood (minorise–maximise algorithm) on all kept
   comparisons, ties split as half a win to each side; Davidson's tie model as a sensitivity analysis
   (`--ties davidson`). Strengths are on the log scale with mean zero, with 95% percentile intervals from
   a **cluster bootstrap that resamples participants** (all of a person's answers together), and the
   implied probability that each rival is preferred to Palette Thief with its interval. Resamples in
   which the strengths are not identifiable (a method never wins or ties) are left out and counted.
3. **Win rates** per method over decided comparisons, with 95% Wilson intervals.
4. **Position bias**: share of decided comparisons won by the left picture, exact binomial test against
   one half, and a sign test over participants' net left-minus-right choices. Sides are randomised, so a
   bias adds noise but not bias to the method comparisons; it is reported, not corrected.
5. **Agreement**: Krippendorff's alpha (nominal: first method, second method, or no preference) over the
   comparisons (photo pair and two methods, whatever the sides) seen by two or more people.

Deviations from this plan, if any, will be listed with the results and labelled as such.

## Running it

1. Share the page (`docs/study/`, served at the project site's `/study/`).
2. Export the answers form's responses as CSV (in Google Forms: Responses, then the spreadsheet, then File,
   Download, CSV), into a folder such as `answers/`, with any files sent by hand (or pasted text, saved as
   `.json`). Keep the files as they are.
3. Run `python benchmarks/study.py answers/*.csv answers/*.json`, with `--csv pairs.csv` for the
   pairwise table and `--readme` to put the report into README.md's study block. Collection stops at 40
   participants kept, and the analysis is run once, then.

The analysis's tests (`pytest tests/test_study.py`) use only simulated votes generated inside the
tests, to check that the statistics recover known truths; they are not results.

## Limitations

- 16 photo pairs from one source (Commons "Quality images", public domain or CC0) limit how far the
  results generalise to other photos; the photo effect in the power analysis is a guess.
- Volunteers reached through the project are not a random sample of anyone, and may lean towards it.
- Screens and viewing conditions are not controlled.
- Only Palette Thief against each rival is compared, so the Bradley–Terry order among the rivals rests
  on their comparisons with Palette Thief alone.
