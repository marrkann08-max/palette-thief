"""Analysis of the blind preference study (docs/study/): the statistics behind benchmarks/study.py.

Everything here works on the answer files the study page exports (format 2, described in
docs/study/PROTOCOL.md; the older format 1 files are read too). The steps, in the order the protocol
fixes them before any data are seen:

1. Exclusions (`apply_exclusions`): unfinished runs, repeated participant ids, answers to other stimuli
   or another version of the page, failed attention checks, rushing (median response under MIN_MEDIAN_RT_MS), and single responses
   faster than MIN_RT_MS.
2. Per-method win rates with Wilson intervals (`win_rates`).
3. A Bradley-Terry model by maximum likelihood (`fit_bradley_terry`): ties split as half a win each
   (minorise-maximise algorithm) or modelled with Davidson's tie parameter (SciPy), with intervals from a
   bootstrap that resamples participants, not votes (`bootstrap_bradley_terry`).
4. The pilot's primary test (`pooled_test`): Palette Thief against the other methods together, an exact
   two-sided sign test on participants' net preferences (one person's votes are not independent).
   Pairwise tests (`pairwise_tests`), secondary in the pilot: the same sign test per pair of methods and
   the vote-level binomial test, each with Holm's correction across pairs.
5. A left/right position-bias check (`position_bias`) and agreement between people who saw the same
   comparison (Krippendorff's alpha, nominal, `krippendorff_alpha`).

`report` turns the lot into Markdown; `pairs_csv` into CSV rows.
"""
from __future__ import annotations

import csv
import io
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy import optimize, stats

# Exclusion rules, fixed in docs/study/PROTOCOL.md before any data were collected.
MIN_RT_MS = 500            # a single response faster than this is dropped
MIN_MEDIAN_RT_MS = 1000    # a participant whose median response is faster than this is dropped
MAX_FAILED_ATTENTION = 0   # a participant failing more attention checks than this is dropped
CHOICES = ("left", "right", "same")


@dataclass(frozen=True)
class Vote:
    participant: str
    trial: int
    kind: str              # "comparison" or "attention"
    item: int
    left: str
    right: str
    choice: str            # "left", "right" or "same"
    rt_ms: float
    inverted: str | None = None   # attention checks: the side that was shown inverted

    @property
    def trial_id(self) -> str:
        if self.kind == "attention":
            return f"{self.item}:attention"
        a, b = sorted((self.left, self.right))
        return f"{self.item}:{a}|{b}"

    @property
    def chosen(self) -> str | None:
        return None if self.choice == "same" else self.left if self.choice == "left" else self.right


@dataclass
class Session:
    participant: str
    study_version: int
    page_version: int
    n_trials: int | None
    votes: list[Vote]
    source: str = ""


@dataclass
class Exclusions:
    """What the exclusion rules removed, for the report."""
    participants_in: int = 0
    participants_kept: int = 0
    dropped: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))   # reason -> participant ids
    fast_votes: int = 0
    votes_kept: int = 0


# ---------- reading ----------

def parse_session(obj: dict, source: str = "") -> Session:
    """One exported answer file. Format 2 is the current page's; format 1 (no attention checks, times in seconds) is read too."""
    if not isinstance(obj, dict) or "answers" not in obj:
        raise ValueError(f"{source or 'input'}: not a study answer file (no 'answers' list)")
    answers = obj["answers"]
    if not isinstance(answers, list):
        raise ValueError(f"{source or 'input'}: 'answers' must be a list")
    fmt = obj.get("format", 1)
    participant = str(obj.get("participant") or obj.get("session") or "")
    if not participant:
        raise ValueError(f"{source or 'input'}: no participant id")
    votes = []
    for i, a in enumerate(answers):
        try:
            choice = a["choice"]
            if choice not in CHOICES:
                raise ValueError(f"choice {choice!r} is not one of {CHOICES}")
            if fmt >= 2:
                rt, trial, kind, inverted = float(a["rt_ms"]), int(a["trial"]), a["kind"], a.get("inverted")
            else:
                rt, trial, kind, inverted = 1000.0 * float(a["seconds"]), i, "comparison", None
            if kind not in ("comparison", "attention"):
                raise ValueError(f"kind {kind!r} is not 'comparison' or 'attention'")
            votes.append(Vote(participant, trial, kind, int(a["item"]), str(a["left"]), str(a["right"]), choice, rt, inverted))
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{source or 'input'}: answer {i} is malformed ({e})") from e
    n_trials = obj.get("n_trials")
    return Session(participant, int(obj.get("study_version", obj.get("version", 1))), int(obj.get("page_version", fmt)),
                   None if n_trials is None else int(n_trials), votes, source)


def load_sessions(paths) -> list[Session]:
    """Answer files (.json, one person each) and CSV exports of the answers form (.csv, one person per row: the
    cell holding the answers, as the page sent them, is found by its content, whatever the column is called)."""
    paths = [Path(p) for p in paths]
    if not paths:
        raise ValueError("no answer files given")
    out = []
    for p in paths:
        text = p.read_text(encoding="utf-8-sig")
        if p.suffix.lower() != ".csv":
            out.append(parse_session(json.loads(text), str(p)))
            continue
        for row_no, row in enumerate(csv.reader(io.StringIO(text)), 1):
            cells = [c for c in row if c.lstrip().startswith("{") and '"answers"' in c]
            if cells:
                out.append(parse_session(json.loads(cells[0]), f"{p} row {row_no}"))
    return out


# ---------- exclusions ----------

def apply_exclusions(sessions: list[Session], study_version: int | None = None, expected_trials: int | None = None,
                     page_version: int | None = None) -> tuple[list[Vote], Exclusions]:
    """Apply the pre-registered exclusion rules, in the protocol's order; return the comparison votes kept."""
    ex = Exclusions(participants_in=len(sessions))
    seen: set[str] = set()
    kept: list[Vote] = []
    for s in sessions:
        pid = s.participant
        if pid in seen:
            ex.dropped["repeated participant id (later file dropped)"].append(pid)
            continue
        seen.add(pid)
        want = expected_trials if expected_trials is not None else s.n_trials
        if not s.votes or (want is not None and len(s.votes) < want):
            ex.dropped["unfinished"].append(pid)
            continue
        if study_version is not None and s.study_version != study_version:
            ex.dropped[f"answers to other stimuli (version {s.study_version}, not {study_version})"].append(pid)
            continue
        if page_version is not None and s.page_version != page_version:
            ex.dropped[f"another version of the page (version {s.page_version}, not {page_version})"].append(pid)
            continue
        checks = [v for v in s.votes if v.kind == "attention"]
        failed = sum(v.choice != {"left": "right", "right": "left"}.get(v.inverted or "", "") for v in checks)
        if failed > MAX_FAILED_ATTENTION:
            ex.dropped["failed an attention check"].append(pid)
            continue
        if float(np.median([v.rt_ms for v in s.votes])) < MIN_MEDIAN_RT_MS:
            ex.dropped[f"median response under {MIN_MEDIAN_RT_MS} ms"].append(pid)
            continue
        comparisons = [v for v in s.votes if v.kind == "comparison"]
        fast = [v for v in comparisons if v.rt_ms < MIN_RT_MS]
        ex.fast_votes += len(fast)
        kept += [v for v in comparisons if v.rt_ms >= MIN_RT_MS]
        ex.participants_kept += 1
    ex.votes_kept = len(kept)
    return kept, ex


# ---------- basic statistics ----------

def wilson(k: float, n: float, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials (95% by default)."""
    if n <= 0:
        raise ValueError("Wilson interval needs at least one trial")
    if not 0 <= k <= n:
        raise ValueError(f"successes ({k}) must be between 0 and the number of trials ({n})")
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z / (1 + z * z / n) * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    lo, hi = max(0.0, centre - half), min(1.0, centre + half)
    return (0.0 if k == 0 else float(lo)), (1.0 if k == n else float(hi))


def sign_test_p(k, n):
    """Exact two-sided binomial p-value of k successes in n against one half; works on arrays. n = 0 gives 1."""
    k, n = np.asarray(k), np.asarray(n)
    lo = np.minimum(k, n - k)
    p = np.minimum(1.0, 2 * stats.binom.cdf(lo, n, 0.5))
    return np.where(n > 0, p, 1.0)


def holm(pvalues) -> np.ndarray:
    """Holm's step-down adjusted p-values (family-wise error), in the input order."""
    p = np.asarray(pvalues, dtype=float)
    if p.ndim != 1:
        raise ValueError("holm expects a flat list of p-values")
    if p.size == 0:
        return p
    if np.any((p < 0) | (p > 1) | np.isnan(p)):
        raise ValueError("p-values must lie in [0, 1]")
    order = np.argsort(p, kind="stable")
    m = p.size
    adj = np.maximum.accumulate((m - np.arange(m)) * p[order])
    out = np.empty(m)
    out[order] = np.minimum(1.0, adj)
    return out


def _check_votes(votes: list[Vote]) -> None:
    if not votes:
        raise ValueError("no votes to analyse (none given, or all were excluded)")


def methods_in(votes: list[Vote]) -> list[str]:
    return sorted({m for v in votes for m in (v.left, v.right)})


def win_rates(votes: list[Vote], methods: list[str] | None = None) -> dict[str, dict]:
    """Per method: wins and losses over the decided comparisons it was in, ties, share won with a Wilson interval."""
    _check_votes(votes)
    methods = methods or methods_in(votes)
    out = {}
    for m in methods:
        mine = [v for v in votes if m in (v.left, v.right)]
        wins = sum(v.chosen == m for v in mine)
        ties = sum(v.chosen is None for v in mine)
        decided = len(mine) - ties
        rate = wins / decided if decided else float("nan")
        lo, hi = wilson(wins, decided) if decided else (float("nan"), float("nan"))
        out[m] = {"wins": wins, "losses": decided - wins, "ties": ties, "rate": rate, "lo": lo, "hi": hi}
    return out


# ---------- Bradley-Terry ----------

def count_matrices(votes: list[Vote], methods: list[str] | None = None) -> tuple[list[str], list[str], np.ndarray, np.ndarray]:
    """Per participant: W[p, i, j] = times i was preferred to j, T[p, i, j] = ties between i and j (symmetric)."""
    _check_votes(votes)
    methods = methods or methods_in(votes)
    index = {m: i for i, m in enumerate(methods)}
    people = sorted({v.participant for v in votes})
    who = {p: i for i, p in enumerate(people)}
    W = np.zeros((len(people), len(methods), len(methods)))
    T = np.zeros_like(W)
    for v in votes:
        if v.left not in index or v.right not in index:
            raise ValueError(f"vote compares {v.left!r} and {v.right!r}, not both among {methods}")
        if v.left == v.right:
            raise ValueError(f"vote compares {v.left!r} with itself")
        p, a, b = who[v.participant], index[v.left], index[v.right]
        if v.chosen is None:
            T[p, a, b] += 1
            T[p, b, a] += 1
        else:
            w = index[v.chosen]
            W[p, w, b if w == a else a] += 1
    return methods, people, W, T


def identifiable(W, T) -> np.ndarray:
    """Whether the maximum-likelihood strengths exist (finite) for each matrix: Ford's condition, that the
    'beat or tied at least once' graph is strongly connected. Works on (m, m) or batched (..., m, m)."""
    beat = (np.asarray(W) + np.asarray(T)) > 0
    m = beat.shape[-1]
    reach = beat | np.eye(m, dtype=bool)
    for _ in range(max(1, int(np.ceil(np.log2(max(m, 2)))))):
        reach = (reach.astype(float) @ reach.astype(float)) > 0
    return reach.all(axis=(-1, -2))


def _bt_split(W, T, tol=1e-10, max_iter=20000):
    """Batched minorise-maximise (Hunter 2004) for Bradley-Terry with ties split as half a win each."""
    W, T = np.asarray(W, float), np.asarray(T, float)
    wins = (W + T / 2).sum(axis=-1)
    N = W + np.swapaxes(W, -1, -2) + T
    p = np.ones(W.shape[:-1])
    for _ in range(max_iter):
        denom = (N / (p[..., :, None] + p[..., None, :])).sum(axis=-1)
        new = np.where(denom > 0, wins / np.where(denom > 0, denom, 1), p)
        new = np.maximum(new, 1e-300)
        new /= np.exp(np.log(new).mean(axis=-1, keepdims=True))
        done = np.max(np.abs(np.log(new) - np.log(p))) < tol
        p = new
        if done:
            break
    return np.log(p)


def _bt_davidson(W, T):
    """Davidson's (1970) tie model: P(i over j) = pi / (pi + pj + nu sqrt(pi pj)), P(tie) = nu sqrt(pi pj) / (same)."""
    W, T = np.asarray(W, float), np.asarray(T, float)
    m = W.shape[0]
    iu = np.triu_indices(m, 1)

    def nll(x):
        theta = np.concatenate([[0.0], x[:-1]])
        nu = np.exp(x[-1])
        a, b = theta[:, None], theta[None, :]
        z = np.logaddexp(np.logaddexp(a, b), np.log(nu) + (a + b) / 2)
        ll = (W * (a - z)).sum() + (T[iu] * (np.log(nu) + ((a + b) / 2)[iu] - z[iu])).sum()
        return -ll

    x0 = np.zeros(m)
    x0[-1] = np.log(max(T[iu].sum(), 0.5) / max(W.sum(), 0.5))
    res = optimize.minimize(nll, x0, method="BFGS")
    theta = np.concatenate([[0.0], res.x[:-1]])
    return theta - theta.mean(), float(np.exp(res.x[-1]))


def fit_bradley_terry(W, T, ties: str = "split") -> dict:
    """Maximum-likelihood Bradley-Terry log-strengths (mean zero) from pooled counts W (i preferred to j) and T (ties).

    ties="split" counts a tie as half a win for each side; ties="davidson" fits Davidson's tie parameter nu too.
    Raises ValueError when the strengths are not identifiable (some method never beats or ties a rival in a
    way that links it to the rest, so its strength would run off to infinity).
    """
    W, T = np.asarray(W, float), np.asarray(T, float)
    if W.ndim != 2 or W.shape[0] != W.shape[1] or W.shape != T.shape:
        raise ValueError("W and T must be square matrices of the same size")
    if W.shape[0] < 2:
        raise ValueError("Bradley-Terry needs at least two methods")
    if W.sum() + T.sum() == 0:
        raise ValueError("no comparisons to fit")
    if not identifiable(W, T):
        raise ValueError("Bradley-Terry strengths are not identifiable: the comparisons do not link every method to "
                         "every other in both directions (some method never won or tied against the rest)")
    if ties == "split":
        return {"theta": _bt_split(W, T), "nu": None}
    if ties == "davidson":
        theta, nu = _bt_davidson(W, T)
        return {"theta": theta, "nu": nu}
    raise ValueError(f"ties must be 'split' or 'davidson', not {ties!r}")


def bootstrap_bradley_terry(Wp, Tp, n_boot: int = 2000, seed: int = 0, ties: str = "split") -> dict:
    """Cluster bootstrap: resample participants (whole rows of the per-participant counts), refit each time.

    Returns the replicate log-strengths (n_ok, m) and how many replicates were not identifiable (dropped).
    """
    Wp, Tp = np.asarray(Wp, float), np.asarray(Tp, float)
    if Wp.ndim != 3 or Wp.shape != Tp.shape:
        raise ValueError("per-participant counts must have shape (participants, methods, methods)")
    P = Wp.shape[0]
    if P == 0:
        raise ValueError("no participants to resample")
    rng = np.random.default_rng(seed)
    weights = rng.multinomial(P, np.full(P, 1 / P), size=n_boot).astype(float)   # times each person is drawn
    Wb = np.einsum("bp,pij->bij", weights, Wp)
    Tb = np.einsum("bp,pij->bij", weights, Tp)
    ok = identifiable(Wb, Tb)
    if ties == "split":
        theta = _bt_split(Wb[ok], Tb[ok]) if ok.any() else np.empty((0, Wp.shape[1]))
    elif ties == "davidson":
        theta = np.array([_bt_davidson(w, t)[0] for w, t in zip(Wb[ok], Tb[ok])]).reshape(-1, Wp.shape[1])
    else:
        raise ValueError(f"ties must be 'split' or 'davidson', not {ties!r}")
    return {"theta": theta, "dropped": int((~ok).sum()), "weights": weights}


# ---------- pairwise tests ----------

def pairwise_tests(votes: list[Vote], methods: list[str] | None = None) -> list[dict]:
    """For every pair of methods that was compared: vote counts, the vote-level binomial test, and the primary
    participant-level sign test (each person counts once, by the sign of their net preference), Holm-adjusted."""
    methods, people, Wp, Tp = count_matrices(votes, methods)
    rows = []
    for i in range(len(methods)):
        for j in range(i + 1, len(methods)):
            a, b, t = Wp[:, i, j], Wp[:, j, i], Tp[:, i, j]
            if (a + b + t).sum() == 0:
                continue
            net = a - b
            pos, neg = int((net > 0).sum()), int((net < 0).sum())
            ka, kb = int(a.sum()), int(b.sum())
            rows.append({"a": methods[i], "b": methods[j], "a_wins": ka, "b_wins": kb, "ties": int(t.sum()),
                         "share_a": ka / (ka + kb) if ka + kb else float("nan"),
                         "wilson": wilson(ka, ka + kb) if ka + kb else (float("nan"), float("nan")),
                         "p_votes": float(sign_test_p(ka, ka + kb)),
                         "people_a": pos, "people_b": neg, "people_even": int(((net == 0) & ((a + b + t) > 0)).sum()),
                         "p_people": float(sign_test_p(pos, pos + neg))})
    if not rows:
        raise ValueError("no pair of methods was compared")
    for key in ("p_votes", "p_people"):
        for r, adj in zip(rows, holm([r[key] for r in rows])):
            r[key + "_holm"] = float(adj)
    return rows


def position_bias(votes: list[Vote]) -> dict:
    """Share of decided comparisons that went to the left picture, with a binomial test against one half
    (vote level) and a sign test over participants' net left-minus-right choices."""
    _check_votes(votes)
    decided = [v for v in votes if v.choice != "same"]
    if not decided:
        raise ValueError("every vote was 'no preference'; position bias cannot be checked")
    left = sum(v.choice == "left" for v in decided)
    per = defaultdict(int)
    for v in decided:
        per[v.participant] += 1 if v.choice == "left" else -1
    pos, neg = sum(x > 0 for x in per.values()), sum(x < 0 for x in per.values())
    return {"left": left, "decided": len(decided), "share_left": left / len(decided), "wilson": wilson(left, len(decided)),
            "p_votes": float(sign_test_p(left, len(decided))), "people_left": pos, "people_right": neg,
            "p_people": float(sign_test_p(pos, pos + neg))}


# ---------- agreement ----------

def krippendorff_alpha(units: dict) -> float:
    """Krippendorff's alpha for nominal data. units maps each unit to the list of values it received (one per
    rater; missing ratings simply absent). Units with fewer than two values carry no information and are skipped.
    Raises ValueError when no unit has two values or every value is the same (alpha is undefined then)."""
    o: Counter = Counter()
    for values in units.values():
        values = list(values)
        m = len(values)
        if m < 2:
            continue
        counts = Counter(values)
        for c in counts:
            for k in counts:
                pairs = counts[c] * (counts[k] - (c == k))
                o[c, k] += pairs / (m - 1)
    if not o:
        raise ValueError("no unit was rated by two or more people; agreement cannot be measured")
    cats = sorted({c for c, _ in o})
    n_c = {c: sum(o[c, k] for k in cats) for c in cats}
    n = sum(n_c.values())
    d_o = sum(o[c, k] for c in cats for k in cats if c != k)
    d_e = sum(n_c[c] * n_c[k] for c in cats for k in cats if c != k)
    if d_e == 0:
        raise ValueError("every rating has the same value; alpha is undefined")
    return float(1 - (n - 1) * d_o / d_e)


def agreement_units(votes: list[Vote]) -> dict[str, list[str]]:
    """Each comparison (photo pair and two methods, whatever the sides) and what each person chose: the
    alphabetically first method, the second, or no preference."""
    units = defaultdict(list)
    for v in votes:
        first = min(v.left, v.right)
        units[v.trial_id].append("same" if v.chosen is None else "first" if v.chosen == first else "second")
    return units


# ---------- report ----------

def _pct(x):
    return "n/a" if x != x else f"{x:.0%}"


def _p(x):
    return "<0.001" if x < 0.001 else f"{x:.3f}"


def pooled_test(votes: list[Vote], reference: str) -> dict:
    """The pilot's primary test: ``reference`` against all the other methods together. Each participant counts
    once, by whether they preferred ``reference`` in more or fewer of their decided comparisons (no preference
    counts for neither side; people with a net of zero drop out); exact two-sided sign test. The vote-level
    share and its Wilson interval, which treat votes as independent, are descriptive."""
    _check_votes(votes)
    mine = [v for v in votes if reference in (v.left, v.right) and v.left != v.right]
    net: dict[str, int] = defaultdict(int)
    wins = losses = ties = 0
    for v in mine:
        net[v.participant] += 0
        if v.chosen is None:
            ties += 1
        elif v.chosen == reference:
            wins += 1
            net[v.participant] += 1
        else:
            losses += 1
            net[v.participant] -= 1
    pos, neg = sum(n > 0 for n in net.values()), sum(n < 0 for n in net.values())
    decided = wins + losses
    return {"wins": wins, "losses": losses, "ties": ties, "share": wins / decided if decided else float("nan"),
            "wilson": wilson(wins, decided) if decided else (float("nan"), float("nan")),
            "people_ours": pos, "people_rivals": neg, "people_even": len(net) - pos - neg,
            "p_people": float(sign_test_p(pos, pos + neg))}


def analyse(sessions: list[Session], study_version: int | None = None, expected_trials: int | None = None,
            reference: str | None = None, n_boot: int = 2000, seed: int = 0, ties: str = "split",
            page_version: int | None = None) -> dict:
    votes, ex = apply_exclusions(sessions, study_version, expected_trials, page_version)
    if not votes:
        raise ValueError(f"no votes left after exclusions ({ex.participants_in} files; "
                         + "; ".join(f"{k}: {len(v)}" for k, v in ex.dropped.items()) + ")")
    methods, people, Wp, Tp = count_matrices(votes)
    fit = fit_bradley_terry(Wp.sum(0), Tp.sum(0), ties)
    boot = bootstrap_bradley_terry(Wp, Tp, n_boot, seed, ties)
    out = {"votes": votes, "exclusions": ex, "methods": methods, "people": people, "fit": fit, "boot": boot,
           "win_rates": win_rates(votes, methods), "pairs": pairwise_tests(votes, methods),
           "position": position_bias(votes), "reference": reference if reference in methods else None}
    if out["reference"]:
        out["pooled"] = pooled_test(votes, reference)
    try:
        out["alpha"] = krippendorff_alpha(agreement_units(votes))
    except ValueError as e:
        out["alpha"], out["alpha_note"] = None, str(e)
    out["shared_units"] = sum(len(v) >= 2 for v in agreement_units(votes).values())
    return out


def flip(r: dict) -> dict:
    """The same pairwise row with A and B swapped (p-values are two-sided, so they stay)."""
    out = dict(r, a=r["b"], b=r["a"], a_wins=r["b_wins"], b_wins=r["a_wins"], people_a=r["people_b"], people_b=r["people_a"])
    out["share_a"] = 1 - r["share_a"]
    out["wilson"] = (1 - r["wilson"][1], 1 - r["wilson"][0])
    return out


def report(res: dict, names: dict[str, str] | None = None) -> list[str]:
    """The analysis as Markdown lines."""
    names = names or {}
    nm = lambda m: names.get(m, m)  # noqa: E731
    ex, methods, fit, boot = res["exclusions"], res["methods"], res["fit"], res["boot"]
    lines = [f"{ex.participants_kept} of {ex.participants_in} participants kept, {ex.votes_kept} comparisons "
             f"({ex.fast_votes} single responses under {MIN_RT_MS} ms dropped)."]
    for reason, ids in ex.dropped.items():
        lines.append(f"- Excluded, {reason}: {len(ids)}")
    if res.get("pooled"):
        q, ref = res["pooled"], nm(res["reference"])
        lines += ["", f"**Primary test**: {ref} against the other methods together. {q['people_ours']} people preferred "
                  f"{ref} more often, {q['people_rivals']} less often and {q['people_even']} equally (exact sign test over "
                  f"people, p = {_p(q['p_people'])}). {ref} won {q['wins']} of {q['wins'] + q['losses']} decided comparisons "
                  f"({_pct(q['share'])}, 95% Wilson {_pct(q['wilson'][0])}–{_pct(q['wilson'][1])}, which treats votes as "
                  f"independent), with {q['ties']} of no preference."]
    lines += ["", "**Win rates** (decided comparisons; 95% Wilson interval, which treats votes as independent)", "",
              "| Method | Won | Lost | No preference | Win rate | 95% interval |", "| --- | --- | --- | --- | --- | --- |"]
    for m in methods:
        w = res["win_rates"][m]
        lines.append(f"| {nm(m)} | {w['wins']} | {w['losses']} | {w['ties']} | {_pct(w['rate'])} | {_pct(w['lo'])}–{_pct(w['hi'])} |")
    theta = fit["theta"]
    lo, hi = (np.percentile(boot["theta"], [2.5, 97.5], axis=0) if len(boot["theta"]) else
              (np.full(len(methods), np.nan), np.full(len(methods), np.nan)))
    tie_note = "ties split as half a win" if fit["nu"] is None else f"Davidson ties, nu = {fit['nu']:.2f}"
    lines += ["", f"**Bradley–Terry strengths** (log scale, mean zero; {tie_note}; 95% interval from "
              f"{len(boot['theta'])} bootstrap resamples of participants" +
              (f", {boot['dropped']} resamples not identifiable and left out" if boot["dropped"] else "") + ")", ""]
    ref = res.get("reference")
    head = "| Method | Strength | 95% interval |" + (f" P(preferred to {nm(ref)}) | 95% interval |" if ref else "")
    lines += [head, "| --- | --- | --- |" + (" --- | --- |" if ref else "")]
    for i in np.argsort(-theta):
        row = f"| {nm(methods[i])} | {theta[i]:+.2f} | {lo[i]:+.2f} to {hi[i]:+.2f} |"
        if ref:
            r = methods.index(ref)
            if i == r:
                row += " | |"
            else:
                pb = 1 / (1 + np.exp(-(boot["theta"][:, i] - boot["theta"][:, r]))) if len(boot["theta"]) else np.array([np.nan])
                p = 1 / (1 + np.exp(-(theta[i] - theta[r])))
                row += f" {_pct(p)} | {_pct(np.percentile(pb, 2.5))}–{_pct(np.percentile(pb, 97.5))} |"
        lines.append(row)
    lines += ["", "**Pairwise tests** (exact two-sided sign tests, Holm-adjusted across pairs; the participant-level test "
              "is primary)", "",
              "| A | B | A won | B won | No pref. | A's share (95% Wilson) | Votes p (Holm) | People preferring A / B / even | "
              "People p (Holm) |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in res["pairs"]:
        if ref and r["b"] == ref:
            r = flip(r)
        lines.append(f"| {nm(r['a'])} | {nm(r['b'])} | {r['a_wins']} | {r['b_wins']} | {r['ties']} | {_pct(r['share_a'])} "
                     f"({_pct(r['wilson'][0])}–{_pct(r['wilson'][1])}) | {_p(r['p_votes_holm'])} | "
                     f"{r['people_a']} / {r['people_b']} / {r['people_even']} | {_p(r['p_people_holm'])} |")
    pb = res["position"]
    lines += ["", f"**Position bias**: the left picture won {pb['left']} of {pb['decided']} decided comparisons "
              f"({_pct(pb['share_left'])}, 95% {_pct(pb['wilson'][0])}–{_pct(pb['wilson'][1])}; vote-level p = {_p(pb['p_votes'])}); "
              f"{pb['people_left']} people leaned left and {pb['people_right']} right (sign test p = {_p(pb['p_people'])})."]
    if res["alpha"] is None:
        lines.append(f"**Agreement**: not measurable ({res['alpha_note']}).")
    else:
        lines.append(f"**Agreement** between people who saw the same comparison: Krippendorff's alpha (nominal) = "
                     f"{res['alpha']:.2f} over {res['shared_units']} comparisons seen by two or more people.")
    return lines


def pairs_csv(res: dict) -> str:
    cols = ["a", "b", "a_wins", "b_wins", "ties", "share_a", "p_votes", "p_votes_holm", "people_a", "people_b",
            "people_even", "p_people", "p_people_holm"]
    rows = [",".join(cols)] + [",".join(str(r[c]) for c in cols) for r in res["pairs"]]
    return "\n".join(rows) + "\n"
