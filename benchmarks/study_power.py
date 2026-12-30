"""Sample size for the preference study, by simulation (docs/study/PROTOCOL.md, "Sample size").

    python benchmarks/study_power.py            # about half a minute
    python benchmarks/study_power.py --reps 500 # quicker, rougher

Simulates whole studies run exactly as the page runs them (page version 3): each participant sees 12 of the 48
(photo pair, rival method) comparisons, drawn without replacement, Palette Thief on a random side, and
answers "no preference" 15% of the time. Whether a person prefers Palette Thief on a given comparison
depends on a person effect (some people like the look more than others) and a photo effect (some photos
suit one method), both normal on the logit scale; the intercept is set so that across people and photos
Palette Thief wins the stated share of decided comparisons (65% is "a 65/35 preference").

The test is the pilot's primary one: an exact two-sided sign test over participants, each counting once by
whether they preferred Palette Thief to the three rivals together more often or less often, at alpha 0.05.
Power is the chance of rejecting when every rival is at the stated share. The per-rival tests (Holm over
the three rivals; the primary tests of the first plan, with 24 comparisons per person) are simulated
alongside to show why a pilot of this size cannot be split by rival.
"""
from __future__ import annotations

import argparse

import numpy as np
from scipy import optimize
from study_analysis import holm, sign_test_p

ITEMS, RIVALS, PER_PERSON, TIE = 16, 3, 12, 0.15
ALPHA, TARGET = 0.05, 0.8
PER_PERSON_V2 = 24   # the first plan (page version 2), for the record


def intercept(share: float, sd: float) -> float:
    """Logit intercept at which the average over N(0, sd) effects of sigmoid(intercept + effect) equals `share`."""
    z, w = np.polynomial.hermite_e.hermegauss(60)
    w = w / w.sum()
    return optimize.brentq(lambda a: float((w / (1 + np.exp(-(a + sd * z)))).sum()) - share, -10, 10)


def simulate(n: int, share: float, sd_person: float, sd_photo: float, reps: int, rng) -> dict:
    """Fraction of simulated studies with n participants in which each test rejects (per rival, Holm-adjusted)."""
    a = intercept(share, np.hypot(sd_person, sd_photo))
    combos = np.argsort(rng.random((reps, n, ITEMS * RIVALS)), axis=-1)[..., :PER_PERSON]
    rival = combos % RIVALS                      # combos are item * RIVALS + rival
    photo = rng.normal(0, sd_photo, (reps, ITEMS, RIVALS))
    person = rng.normal(0, sd_person, (reps, n, 1))
    logit = a + person + np.take_along_axis(photo.reshape(reps, 1, -1).repeat(n, 1), combos, axis=-1)
    decided = rng.random(logit.shape) >= TIE
    ours = decided & (rng.random(logit.shape) < 1 / (1 + np.exp(-logit)))
    theirs = decided & ~ours
    onehot = rival[..., None] == np.arange(RIVALS)
    w = (ours[..., None] & onehot).sum(2)        # (reps, n, rivals)
    l = (theirs[..., None] & onehot).sum(2)      # noqa: E741
    pos, neg = (w > l).sum(1), (w < l).sum(1)    # people preferring ours / the rival
    p_people = sign_test_p(pos, pos + neg)
    k, m = w.sum(1), (w + l).sum(1)
    p_votes = sign_test_p(k, m)
    adj_people = np.array([holm(row) for row in p_people])
    adj_votes = np.array([holm(row) for row in p_votes])
    # The pilot's primary test (page version 3): Palette Thief against the three rivals together, one sign per person.
    tw, tl = w.sum(2), l.sum(2)
    pooled = sign_test_p((tw > tl).sum(1), (tw != tl).sum(1))
    return {"people": float((adj_people < ALPHA).mean()), "votes": float((adj_votes < ALPHA).mean()),
            "pooled": float((pooled < ALPHA).mean())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--reps", type=int, default=2000, help="simulated studies per cell (default 2000)")
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--share", type=float, default=0.65, help="Palette Thief's share of decided comparisons (default 0.65)")
    args = ap.parse_args(argv)
    rng = np.random.default_rng(args.seed)
    scenarios = [(0.5, 0.3), (1.0, 0.3), (1.0, 0.6)]   # (person sd, photo sd) on the logit scale
    sizes = [20, 25, 30, 35, 40, 50, 60]
    print(f"Power of the primary test (participant sign test, the {RIVALS} rivals together, alpha {ALPHA}) to detect a "
          f"{args.share:.0%}/{1 - args.share:.0%} preference; {PER_PERSON} comparisons per person, {TIE:.0%} no preference; "
          f"{args.reps} simulated studies per cell, seed {args.seed}.\n")
    print("| Participants | " + " | ".join(f"person sd {p}, photo sd {q}" for p, q in scenarios) + " |")
    print("| --- |" + " --- |" * len(scenarios))
    needed: dict[tuple, int | None] = {s: None for s in scenarios}
    for n in sizes:
        row = []
        for s in scenarios:
            power = simulate(n, args.share, *s, args.reps, rng)["pooled"]
            if power >= TARGET and needed[s] is None:
                needed[s] = n
            row.append(f"{power:.2f}")
        print(f"| {n} | " + " | ".join(row) + " |")
    print()
    for s, n in needed.items():
        print(f"person sd {s[0]}, photo sd {s[1]}: {TARGET:.0%} power from {n if n else f'more than {sizes[-1]}'} participants (kept)")
    print("\nWith 30 participants, person sd 1.0, photo sd 0.3:")
    for share in (0.6, 0.65):
        r = simulate(30, share, 1.0, 0.3, args.reps, rng)
        print(f"  a {share:.0%}/{1 - share:.0%} preference: primary test {r['pooled']:.2f}, per-rival tests {r['people']:.2f}")
    null = simulate(30, 0.5, 1.0, 0.3, args.reps, rng)
    print(f"  no real preference (false positives): primary test {null['pooled']:.3f} (nominal {ALPHA})")


if __name__ == "__main__":
    main()
