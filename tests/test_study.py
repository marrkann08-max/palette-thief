"""The preference study's analysis (benchmarks/study_analysis.py), checked on SIMULATED votes with known truth.

Every vote in this file is made up by a random-number generator inside the test, to check that the
statistics recover what was put in. None of it is, or stands for, a study result.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "benchmarks"))
import study_analysis as sa  # noqa: E402
from scipy import stats  # noqa: E402

METHODS = ["a", "b", "c", "d"]


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def simulate(theta, people=30, per_pair=8, pairs=None, tie=0.15, spread=0.0, left_bias=0.0, rng=None, fast=0):
    """Simulated votes: each person compares each pair per_pair times; their strengths are theta plus a personal
    offset on the first method (sd `spread`); `left_bias` adds to the logit of choosing whichever picture is on the left."""
    rng = rng or np.random.default_rng(0)
    pairs = pairs or [(i, j) for i in range(len(theta)) for j in range(i + 1, len(theta))]
    votes = []
    for p in range(people):
        th = np.array(theta, float)
        th[0] += rng.normal(0, spread)
        t = 0
        for i, j in pairs:
            for _ in range(per_pair):
                left, right = (i, j) if rng.random() < 0.5 else (j, i)
                if rng.random() < tie:
                    choice = "same"
                else:
                    choice = "left" if rng.random() < sigmoid(th[left] - th[right] + left_bias) else "right"
                rt = 100.0 if t < fast else float(rng.uniform(800, 5000))
                votes.append(sa.Vote(f"p{p}", t, "comparison", t % 16, METHODS[left], METHODS[right], choice, rt))
                t += 1
    return votes


def session(pid, votes=None, attention=("right", "right"), rt=2000.0, version=2):
    """A simulated format-2 answer file: 4 comparisons and 2 attention checks (inverted on the left)."""
    votes = votes or [{"trial": i, "kind": "comparison", "item": i, "left": "a", "right": "b", "choice": "left", "rt_ms": rt}
                      for i in range(4)]
    checks = [{"trial": 4 + k, "kind": "attention", "item": 0, "left": "a", "right": "a", "inverted": "left",
               "choice": c, "rt_ms": rt} for k, c in enumerate(attention)]
    return sa.parse_session({"format": 2, "page_version": 2, "study_version": version, "participant": pid,
                             "n_trials": 6, "answers": votes + checks})


# ---------- basic statistics ----------

def test_holm_matches_a_worked_example_and_the_step_down_rule():
    np.testing.assert_allclose(sa.holm([0.01, 0.04, 0.03, 0.005]), [0.03, 0.06, 0.06, 0.02])
    rng = np.random.default_rng(1)
    for _ in range(200):
        p = rng.uniform(0, 0.1, rng.integers(1, 8))
        # Holm: reject the k smallest while p_(i) <= alpha / (m - i); compare with adjusted p <= alpha.
        alpha, m = 0.05, len(p)
        reject = np.zeros(m, bool)
        for i, idx in enumerate(np.argsort(p)):
            if p[idx] > alpha / (m - i):
                break
            reject[idx] = True
        assert np.array_equal(sa.holm(p) <= alpha, reject)
    assert sa.holm([]).size == 0
    with pytest.raises(ValueError):
        sa.holm([0.5, 1.5])


def test_sign_test_matches_scipy():
    for k, n in [(0, 5), (3, 10), (9, 10), (50, 80), (40, 80)]:
        assert sa.sign_test_p(k, n) == pytest.approx(stats.binomtest(k, n).pvalue)
    assert sa.sign_test_p(0, 0) == 1.0


def test_wilson_interval_covers_at_about_the_nominal_rate():
    rng = np.random.default_rng(2)
    for p, n in [(0.3, 40), (0.6, 120), (0.1, 60)]:
        ks = rng.binomial(n, p, 2000)
        cover = np.mean([lo <= p <= hi for lo, hi in (sa.wilson(k, n) for k in ks)])
        assert 0.92 <= cover <= 0.98, (p, n, cover)
    assert sa.wilson(0, 10)[0] == 0 and sa.wilson(10, 10)[1] == 1
    with pytest.raises(ValueError):
        sa.wilson(0, 0)
    with pytest.raises(ValueError):
        sa.wilson(5, 3)


def test_krippendorff_alpha_reproduces_the_published_nominal_example():
    # Krippendorff (2011), "Computing Krippendorff's alpha-reliability": 4 observers, 12 units, nominal alpha = 0.743.
    rows = ["1 2 3 3 2 1 4 1 2 . . .", "1 2 3 3 2 2 4 1 2 5 . 3", ". 3 3 3 2 3 4 2 2 5 1 .", "1 2 3 3 2 4 4 1 2 5 1 ."]
    grid = [r.split() for r in rows]
    units = {u: [g[u] for g in grid if g[u] != "."] for u in range(12)}
    assert sa.krippendorff_alpha(units) == pytest.approx(0.743, abs=0.001)
    assert sa.krippendorff_alpha({0: ["x", "x"], 1: ["y", "y"]}) == 1.0
    with pytest.raises(ValueError, match="two or more"):
        sa.krippendorff_alpha({0: ["x"], 1: ["y"]})
    with pytest.raises(ValueError, match="same value"):
        sa.krippendorff_alpha({0: ["x", "x"], 1: ["x", "x"]})


# ---------- Bradley-Terry ----------

def test_bradley_terry_recovers_known_strengths():
    theta = np.array([0.6, 0.1, -0.2, -0.5])
    votes = simulate(theta, people=200, per_pair=10, rng=np.random.default_rng(3))
    methods, _, Wp, Tp = sa.count_matrices(votes, METHODS)
    for ties in ("split", "davidson"):
        fit = sa.fit_bradley_terry(Wp.sum(0), Tp.sum(0), ties)
        np.testing.assert_allclose(fit["theta"], theta - theta.mean(), atol=0.1)
        assert fit["theta"].mean() == pytest.approx(0, abs=1e-9)
    # Davidson's tie parameter for a 15% tie rate between near-equal methods is about 0.35.
    assert 0.2 < sa.fit_bradley_terry(Wp.sum(0), Tp.sum(0), "davidson")["nu"] < 0.5


def test_bradley_terry_split_ties_solves_the_likelihood_equations():
    rng = np.random.default_rng(4)
    W, T = rng.integers(1, 30, (4, 4)).astype(float), rng.integers(0, 5, (4, 4)).astype(float)
    np.fill_diagonal(W, 0)
    T = np.triu(T, 1) + np.triu(T, 1).T
    p = np.exp(sa.fit_bradley_terry(W, T)["theta"])
    N = W + W.T + T
    np.testing.assert_allclose((W + T / 2).sum(1), (N * p[:, None] / (p[:, None] + p[None, :])).sum(1), rtol=1e-7)


def test_bradley_terry_star_design_recovers_strengths():
    # The study's design: the first method against each of the others, never the others among themselves.
    theta = np.array([0.4, 0.0, -0.1, -0.4])
    votes = simulate(theta, people=300, per_pair=8, pairs=[(0, 1), (0, 2), (0, 3)], rng=np.random.default_rng(5))
    _, _, Wp, Tp = sa.count_matrices(votes, METHODS)
    np.testing.assert_allclose(sa.fit_bradley_terry(Wp.sum(0), Tp.sum(0))["theta"], theta - theta.mean(), atol=0.12)


def test_cluster_bootstrap_intervals_cover_the_truth_at_about_the_nominal_rate():
    # People differ (sd 0.8 on the logit of the first method), so votes from one person are correlated. The
    # estimand is the population's pooled Bradley-Terry strength, worked out from a very large simulated crowd.
    rng = np.random.default_rng(6)
    theta, pairs, n, tie, spread = np.array([0.3, 0.0, -0.2]), [(0, 1), (0, 2)], 8, 0.1, 0.8
    u = rng.normal(0, spread, 400_000)
    W = np.zeros((3, 3))
    for i, j in pairs:
        q = sigmoid(theta[i] + u - theta[j]).mean()
        W[i, j], W[j, i] = q, 1 - q
    truth = sa.fit_bradley_terry(W, np.zeros((3, 3)))["theta"]
    target = truth[0] - truth[1]

    def one_study():
        P = 40
        Wp, Tp = np.zeros((P, 3, 3)), np.zeros((P, 3, 3))
        offs = rng.normal(0, spread, P)
        for i, j in pairs:
            q = sigmoid(theta[i] + offs - theta[j])
            ties = rng.binomial(n, tie, P)
            wins = rng.binomial(n - ties, q)
            Wp[:, i, j], Wp[:, j, i] = wins, n - ties - wins
            Tp[:, i, j] = Tp[:, j, i] = ties
        b = sa.bootstrap_bradley_terry(Wp, Tp, n_boot=300, seed=int(rng.integers(1 << 31)))["theta"]
        lo, hi = np.percentile(b[:, 0] - b[:, 1], [2.5, 97.5])
        return lo <= target <= hi

    cover = np.mean([one_study() for _ in range(120)])
    assert 0.86 <= cover <= 1.0, cover


def test_bootstrap_resamples_participants_not_votes():
    theta = np.array([0.5, 0.0, -0.5, 0.0])
    # One person: every resample is that same person, so the interval has no width at all.
    votes = simulate(theta, people=1, per_pair=10, rng=np.random.default_rng(7))
    _, _, Wp, Tp = sa.count_matrices(votes, METHODS)
    boot = sa.bootstrap_bradley_terry(Wp, Tp, n_boot=50)
    assert np.ptp(boot["theta"], axis=0).max() < 1e-8
    assert (boot["weights"].sum(1) == 1).all()
    # People who disagree with each other: the same votes, regrouped as if each came from a different person,
    # give a much narrower (wrong) interval than resampling whole people.
    votes = simulate(theta, people=30, per_pair=8, spread=1.5, rng=np.random.default_rng(8))
    _, _, Wp, Tp = sa.count_matrices(votes, METHODS)
    per_vote = [sa.Vote(f"v{k}", 0, v.kind, v.item, v.left, v.right, v.choice, v.rt_ms) for k, v in enumerate(votes)]
    _, _, Wv, Tv = sa.count_matrices(per_vote, METHODS)
    width = lambda W, T: np.ptp(np.percentile(sa.bootstrap_bradley_terry(W, T, 400)["theta"][:, 0], [2.5, 97.5]))  # noqa: E731
    assert width(Wp, Tp) > 1.3 * width(Wv, Tv)
    assert sa.bootstrap_bradley_terry(Wp, Tp, 40)["weights"].sum(1).tolist() == [30] * 40


def test_bradley_terry_refuses_what_it_cannot_estimate():
    with pytest.raises(ValueError, match="no comparisons"):
        sa.fit_bradley_terry(np.zeros((3, 3)), np.zeros((3, 3)))
    W = np.array([[0, 5, 3], [2, 0, 4], [0, 0, 0.0]])   # the third method never won or tied
    with pytest.raises(ValueError, match="not identifiable"):
        sa.fit_bradley_terry(W, np.zeros((3, 3)))
    with pytest.raises(ValueError, match="square"):
        sa.fit_bradley_terry(np.zeros((2, 3)), np.zeros((2, 3)))
    with pytest.raises(ValueError, match="ties"):
        sa.fit_bradley_terry(W + 1 - np.eye(3), np.zeros((3, 3)), ties="half")
    with pytest.raises(ValueError, match="participants"):
        sa.bootstrap_bradley_terry(np.zeros((0, 3, 3)), np.zeros((0, 3, 3)))


# ---------- tests on pairs, position, agreement ----------

def test_pairwise_tests_find_a_real_preference_and_not_an_absent_one():
    theta = np.array([0.6, 0.0, 0.0, 0.0])
    votes = simulate(theta, people=60, per_pair=8, pairs=[(0, 1), (2, 3)], rng=np.random.default_rng(9))
    rows = {(r["a"], r["b"]): r for r in sa.pairwise_tests(votes, METHODS)}
    assert rows["a", "b"]["p_people_holm"] < 0.01 and rows["a", "b"]["share_a"] > 0.6
    assert rows["c", "d"]["p_people_holm"] > 0.05
    for r in rows.values():
        assert r["p_people_holm"] >= r["p_people"] and r["p_votes_holm"] >= r["p_votes"]


def test_position_bias_is_detected_when_present():
    theta = np.zeros(4)
    biased = sa.position_bias(simulate(theta, people=30, left_bias=0.8, rng=np.random.default_rng(10)))
    assert biased["share_left"] > 0.62 and biased["p_votes"] < 1e-6 and biased["p_people"] < 0.01
    fair = sa.position_bias(simulate(theta, people=30, rng=np.random.default_rng(11)))
    assert abs(fair["share_left"] - 0.5) < 0.05 and fair["wilson"][0] < 0.5 < fair["wilson"][1]


def test_agreement_is_high_when_people_agree_and_near_zero_when_they_guess():
    rng = np.random.default_rng(12)
    agree = simulate(np.array([0.0, 4.0, -4.0, 0]), people=10, per_pair=1, tie=0, pairs=[(0, 1), (1, 2), (0, 2)], rng=rng)
    assert sa.krippendorff_alpha(sa.agreement_units(agree)) > 0.8
    guess = simulate(np.zeros(4), people=40, per_pair=1, rng=rng)
    assert abs(sa.krippendorff_alpha(sa.agreement_units(guess))) < 0.1


# ---------- exclusions and inputs ----------

def test_exclusion_rules():
    good = session("p1")
    sessions = [
        good,
        session("p1"),                                        # the same id again
        session("p2", attention=("right", "left")),           # chose the inverted picture once
        session("p3", attention=("right", "same")),           # no preference on a check counts as a failure
        session("p4", rt=400.0),                              # rushing
        session("p5", version=1),                             # other stimuli
        sa.Session("p6", 2, 2, 6, good.votes[:3]),            # unfinished
    ]
    fast = [{"trial": i, "kind": "comparison", "item": i, "left": "a", "right": "b", "choice": "left", "rt_ms": rt}
            for i, rt in enumerate([300.0, 2000.0, 2000.0, 2000.0])]
    sessions.append(session("p7", votes=fast))
    votes, ex = sa.apply_exclusions(sessions, study_version=2)
    assert ex.participants_in == 8 and ex.participants_kept == 2
    assert {k.split(" (")[0]: len(v) for k, v in ex.dropped.items()} == {
        "repeated participant id": 1, "failed an attention check": 2, "median response under 1000 ms": 1,
        "answers to other stimuli": 1, "unfinished": 1}
    assert ex.fast_votes == 1 and len(votes) == 7 and all(v.kind == "comparison" for v in votes)


def test_empty_and_malformed_inputs_raise_clear_errors():
    for fn in (sa.win_rates, sa.pairwise_tests, sa.position_bias, sa.count_matrices):
        with pytest.raises(ValueError, match="no votes"):
            fn([])
    with pytest.raises(ValueError, match="no answer files"):
        sa.load_sessions([])
    with pytest.raises(ValueError, match="not a study answer file"):
        sa.parse_session({"hello": 1})
    with pytest.raises(ValueError, match="answer 0 is malformed"):
        sa.parse_session({"format": 2, "participant": "x", "answers": [{"choice": "left"}]})
    with pytest.raises(ValueError, match="malformed"):
        sa.parse_session({"format": 2, "participant": "x", "answers": [
            {"trial": 0, "kind": "comparison", "item": 0, "left": "a", "right": "b", "choice": "up", "rt_ms": 1}]})
    with pytest.raises(ValueError, match="no participant"):
        sa.parse_session({"answers": []})
    same = [sa.Vote("p", 0, "comparison", 0, "a", "b", "same", 2000.0)]
    with pytest.raises(ValueError, match="no preference"):
        sa.position_bias(same)
    with pytest.raises(ValueError, match="no votes left"):
        sa.analyse([session("p1", rt=100.0)], study_version=2)


def test_format_1_files_are_read():
    s = sa.parse_session({"study": "palette-thief", "version": 1, "session": "abc", "answers": [
        {"item": 3, "left": "a", "right": "b", "choice": "same", "seconds": 2.5}]})
    assert s.participant == "abc" and s.study_version == 1 and s.votes[0].rt_ms == 2500 and s.votes[0].chosen is None


def test_whole_analysis_runs_and_reports(tmp_path):
    rng = np.random.default_rng(13)
    votes = simulate(np.array([0.4, 0.0, -0.1, -0.3]), people=25, pairs=[(0, 1), (0, 2), (0, 3)], rng=rng)
    by_person: dict[str, list] = {}
    for v in votes:
        by_person.setdefault(v.participant, []).append({"trial": v.trial, "kind": "comparison", "item": v.item, "left": v.left,
                                                        "right": v.right, "choice": v.choice, "rt_ms": v.rt_ms})
    paths = []
    for pid, answers in by_person.items():
        f = tmp_path / f"{pid}.json"
        f.write_text(json.dumps({"format": 2, "page_version": 2, "study_version": 2, "participant": pid,
                                 "n_trials": len(answers), "answers": answers}))
        paths.append(f)
    res = sa.analyse(sa.load_sessions(paths), study_version=2, reference="a", n_boot=200)
    text = "\n".join(sa.report(res))
    assert "25 of 25 participants kept" in text and "Bradley–Terry" in text and "P(preferred to a)" in text
    assert sa.pairs_csv(res).count("\n") == 4


def test_page_export_and_stimuli_match_the_analysis():
    page = (ROOT / "docs" / "study" / "study.js").read_text(encoding="utf-8")   # the page's script
    for key in ("participant", "page_version", "study_version", "n_trials", "rt_ms", "trial_id", "inverted", '"attention"'):
        assert key in page, key
    study = json.loads((ROOT / "docs" / "study" / "study.json").read_text(encoding="utf-8"))
    test_pages = {e["page"] for e in json.loads((ROOT / "benchmarks" / "photo_set.json").read_text(encoding="utf-8"))["photos"]
                  if e.get("split") == "test"}
    assert study["split"] == "test"
    assert all(p in test_pages for item in study["items"] for p in item["pages"])


# ---------- the pilot (page version 3) ----------

def test_pooled_test_finds_a_real_preference_and_not_an_absent_one():
    rng = np.random.default_rng(21)
    strong = simulate(np.array([0.7, 0.0, 0.0, 0.0]), people=40, per_pair=4, pairs=[(0, 1), (0, 2), (0, 3)], rng=rng)
    q = sa.pooled_test(strong, "a")
    assert q["p_people"] < 0.01 and q["share"] > 0.6 and q["people_ours"] > q["people_rivals"]
    assert q["wins"] + q["losses"] + q["ties"] == len(strong)
    rejected = 0
    for seed in range(40):
        none = simulate(np.zeros(4), people=40, per_pair=4, pairs=[(0, 1), (0, 2), (0, 3)], rng=np.random.default_rng(seed))
        rejected += sa.pooled_test(none, "a")["p_people"] < 0.05
    assert rejected <= 5   # about 2 expected (the sign test is conservative); 6 or more would be very unlikely


def test_pooled_test_counts_each_person_once():
    votes = [sa.Vote("p", t, "comparison", t, "a", "b", "left", 2000.0) for t in range(10)]
    votes += [sa.Vote("q", 0, "comparison", 0, "a", "c", "right", 2000.0)]
    q = sa.pooled_test(votes, "a")
    assert (q["wins"], q["losses"], q["people_ours"], q["people_rivals"]) == (10, 1, 1, 1)
    assert q["p_people"] == 1.0


def test_another_page_version_is_excluded():
    old, new = session("old"), session("new")
    new.page_version = 3
    votes, ex = sa.apply_exclusions([old, new], page_version=3)
    assert ex.participants_kept == 1 and {v.participant for v in votes} == {"new"}
    assert any("another version of the page" in k for k in ex.dropped)


def test_the_answers_forms_csv_export_is_read(tmp_path):
    answers = [{"trial": i, "kind": "comparison", "item": i, "left": "a", "right": "b", "choice": "left", "rt_ms": 2000}
               for i in range(3)]
    row = lambda pid: json.dumps({"format": 2, "page_version": 3, "study_version": 2, "participant": pid,  # noqa: E731
                                  "n_trials": 3, "answers": answers})
    import csv
    f = tmp_path / "responses.csv"
    with f.open("w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["Timestamp", "answers"])
        w.writerow(["2027/01/02 10:00:00", row("x1")])
        w.writerow(["2027/01/02 10:05:00", row("x2")])
    sessions = sa.load_sessions([f])
    assert [s.participant for s in sessions] == ["x1", "x2"]
    assert all(s.page_version == 3 and len(s.votes) == 3 for s in sessions)


def test_the_report_leads_with_the_primary_test():
    rng = np.random.default_rng(5)
    votes = simulate(np.array([0.4, 0.0, -0.1, -0.3]), people=20, per_pair=4, pairs=[(0, 1), (0, 2), (0, 3)], rng=rng)
    by: dict[str, list] = {}
    for v in votes:
        by.setdefault(v.participant, []).append({"trial": v.trial, "kind": "comparison", "item": v.item, "left": v.left,
                                                 "right": v.right, "choice": v.choice, "rt_ms": v.rt_ms})
    sessions = [sa.parse_session({"format": 2, "page_version": 3, "study_version": 2, "participant": p, "n_trials": len(a),
                                  "answers": a}) for p, a in by.items()]
    text = "\n".join(sa.report(sa.analyse(sessions, reference="a", n_boot=100, page_version=3)))
    assert text.index("**Primary test**") < text.index("**Win rates**")
