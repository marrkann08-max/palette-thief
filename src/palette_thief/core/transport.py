"""Optimal transport between two small weighted sets: exact, Sinkhorn, unbalanced and partial."""
from __future__ import annotations

import numpy as np

from ..errors import InvalidOptionError, InvalidPaletteError


def _logsumexp(x: np.ndarray, axis: int) -> np.ndarray:
    top = np.max(x, axis=axis, keepdims=True)
    top = np.where(np.isfinite(top), top, 0.0)
    with np.errstate(divide="ignore"):
        return (np.log(np.exp(x - top).sum(axis=axis, keepdims=True)) + top).squeeze(axis)


def _round_to_marginals(plan: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The nearest plan with exactly the given row and column sums (Altschuler, Weed and Rigollet 2017, Algorithm 2)."""
    rows = plan.sum(1)
    plan = plan * np.minimum(1, np.divide(a, rows, out=np.ones_like(a), where=rows > 0))[:, None]
    cols = plan.sum(0)
    plan = plan * np.minimum(1, np.divide(b, cols, out=np.ones_like(b), where=cols > 0))[None, :]
    er, ec = a - plan.sum(1), b - plan.sum(0)
    if er.sum() > 0:
        plan = plan + np.outer(er, ec) / er.sum()
    return np.maximum(plan, 0)


def _sinkhorn(a: np.ndarray, b: np.ndarray, cost: np.ndarray, reg: float, tol: float = 1e-7, max_iter: int = 5000) -> np.ndarray:
    """Entropy-regularised optimal transport, in the log domain, with epsilon scaling.

    Minimises <P, C> - eps H(P) with eps = reg * mean(C). Each iteration is two log-sum-exps over the (n, m) cost,
    so it scales to palettes of hundreds of colours, where the exact solver's shortest-path steps grow steeply.
    Working with log potentials (not the kernel exp(-C / eps)) keeps small eps from underflowing; starting with a
    large eps and halving it towards the target, warm-starting each stage, converges in far fewer iterations.
    Iterations stop once the row sums are within ``tol``; the final rounding then makes both sums exact.
    Negative costs are first shifted by their minimum (a constant shift changes no plan's ranking), so eps, and
    the mean cost it is measured in, are never negative: a negative eps would maximise the cost instead.
    """
    low = float(cost.min(initial=0.0))
    if low < 0:
        cost = cost - low
    scale = float(cost.mean()) or 1.0
    eps_final = max(reg * scale, 1e-9 * scale)
    with np.errstate(divide="ignore"):
        la, lb = np.log(a), np.log(b)
    u, v = np.zeros(len(a)), np.zeros(len(b))      # potentials divided by eps
    eps = max(scale, eps_final)
    while True:
        k = -cost / eps
        stage_tol = tol if eps <= eps_final else max(tol, 1e-3)
        for _ in range(max_iter):
            row = _logsumexp(k + v[None, :], 1)
            # Rows are what this update fixes; their error before it measures how far from converged we are.
            if np.abs(np.exp(u + row) - a).sum() < stage_tol:
                break
            u = la - row
            v = lb - _logsumexp(k + u[:, None], 0)
        if eps <= eps_final:
            break
        new = max(eps / 2, eps_final)
        u, v, eps = u * eps / new, v * eps / new, new
    with np.errstate(invalid="ignore"):
        plan = np.exp(np.nan_to_num(u[:, None] + v[None, :] + k, nan=-np.inf))
    return _round_to_marginals(plan, a, b)


def _unbalanced(a: np.ndarray, b: np.ndarray, cost: np.ndarray, reg: float, reg_m: float, tol: float = 1e-9,
                max_iter: int = 20000) -> np.ndarray:
    r"""Entropic unbalanced optimal transport with KL penalties on the marginals, in the log domain.

    Solves (Chizat, Peyre, Schmitzer and Vialard 2018, "Scaling algorithms for unbalanced optimal transport
    problems", Math. Comp. 87; Liero, Mielke and Savare 2018 for the unregularised problem)

    .. math::

        \min_{P \ge 0} \; \langle C, P \rangle + \varepsilon\,\mathrm{KL}(P \,|\, a b^T)
            + \rho\,\mathrm{KL}(P \mathbf 1 \,|\, a) + \rho\,\mathrm{KL}(P^T \mathbf 1 \,|\, b)

    with :math:`\mathrm{KL}(x|y) = \sum x \log(x/y) - x + y`, ``eps = reg * mean(C)`` and ``rho = reg_m * mean(C)``.
    The rows and columns of P only have to come close to ``a`` and ``b``: missing or extra mass costs rho per unit
    of KL divergence, so a colour that is expensive to reach is left out rather than forced. The optimum is
    :math:`P_{ij} = a_i b_j \exp((f_i + g_j - C_{ij}) / \varepsilon)`, and the scaling algorithm alternates

    .. math::

        f_i \leftarrow -\tfrac{\rho}{\rho + \varepsilon}\,\varepsilon
            \log \sum_j b_j \exp((g_j - C_{ij}) / \varepsilon), \qquad
        g_j \leftarrow -\tfrac{\rho}{\rho + \varepsilon}\,\varepsilon
            \log \sum_i a_i \exp((f_i - C_{ij}) / \varepsilon),

    which is Sinkhorn's update damped by :math:`\rho / (\rho + \varepsilon)` (rho = infinity is balanced Sinkhorn).
    That factor is also the method's weak point: as rho grows the iteration slows down along one direction, adding
    a constant to f and taking it from g, to which the entropic term is blind. After each sweep the potentials are
    therefore moved along that direction to its exact optimum (the dual is concave, so this is one more block of
    coordinate ascent and keeps convergence), :math:`\lambda = \tfrac{\rho}{2}\log(\langle a, e^{-f/\rho}\rangle
    / \langle b, e^{-g/\rho}\rangle)`, :math:`f \mathrel{+}= \lambda`, :math:`g \mathrel{-}= \lambda` (the
    translation-invariant Sinkhorn of Sejourne, Vialard and Peyre 2022, "Faster unbalanced optimal transport").
    Like ``_sinkhorn`` it works with log-sum-exps, never with the kernel itself, and starts with a large eps that is
    halved towards the target, warm-starting each stage. It stops once no potential moves by more than ``tol * eps``.
    """
    scale = float(np.abs(cost).mean()) or 1.0
    eps_final = max(reg * scale, 1e-9 * scale)
    rho = reg_m * scale
    with np.errstate(divide="ignore"):
        la, lb = np.log(a), np.log(b)
    f, g = np.zeros(len(a)), np.zeros(len(b))      # dual potentials, in the cost's units
    eps = max(scale, eps_final)

    def shift(f, g):
        # The optimal lambda for (f + lambda, g - lambda), from log-sum-exps so large potentials don't overflow.
        top = _logsumexp((la - f / rho)[None], 1)[0]
        bot = _logsumexp((lb - g / rho)[None], 1)[0]
        lam = rho / 2 * (top - bot)
        return (f + lam, g - lam) if np.isfinite(lam) else (f, g)

    while True:
        damp = rho / (rho + eps)
        stage_tol = tol if eps <= eps_final else max(tol, 1e-4)
        for _ in range(max_iter):
            f_new = -damp * eps * _logsumexp(lb[None, :] + (g[None, :] - cost) / eps, 1)
            g_new = -damp * eps * _logsumexp(la[:, None] + (f_new[:, None] - cost) / eps, 0)
            f_new, g_new = shift(f_new, g_new)
            moved = max(np.abs(f_new - f).max(initial=0), np.abs(g_new - g).max(initial=0))
            f, g = f_new, g_new
            if moved < stage_tol * eps:
                break
        if eps <= eps_final:
            break
        eps = max(eps / 2, eps_final)
    with np.errstate(invalid="ignore"):
        plan = np.exp(np.nan_to_num(la[:, None] + lb[None, :] + (f[:, None] + g[None, :] - cost) / eps, nan=-np.inf))
    return plan


def _partial(a: np.ndarray, b: np.ndarray, cost: np.ndarray, mass: float) -> np.ndarray:
    r"""Exact partial optimal transport: the cheapest way to move only ``mass`` of the total.

    .. math::

        \min_{P \ge 0} \langle C, P \rangle \quad\text{subject to}\quad P\mathbf 1 \le a,\;
            P^T \mathbf 1 \le b,\; \mathbf 1^T P \mathbf 1 = m

    (Caffarelli and McCann 2010, Figalli 2010, "The optimal partial transport problem"). Solved as a balanced
    problem with one dummy point added to each side (Chapel, Alaya and Gasso 2020, "Partial optimal transport with
    applications on positive-unlabeled learning", Prop. 1): a dummy target of mass ``|a| - m`` takes, for free, the
    mass that stays behind, and a dummy source of mass ``|b| - m`` fills, for free, the room that stays empty.
    Moving dummy to dummy costs ``A > max(0, -min C)``, so any plan that uses it is beaten by one that moves that much
    more real mass instead, and exactly ``m`` moves between real points. The real block of the balanced plan is then
    the optimal partial plan.
    """
    n, m = cost.shape
    big = float(np.abs(cost).max()) + 1.0
    ext = np.zeros((n + 1, m + 1))
    ext[:n, :m] = cost
    ext[n, m] = big
    a_ext = np.append(a, max(b.sum() - mass, 0.0))
    b_ext = np.append(b, max(a.sum() - mass, 0.0))
    return _exact(a_ext, b_ext, ext)[:n, :m]


_SOLVERS = ("exact", "sinkhorn", "unbalanced", "partial")


def _normalised(w: np.ndarray) -> np.ndarray:
    """Finite, non-negative weights scaled to sum to 1. Dividing by the largest first keeps the sum finite, so
    weights near the float limit (whose plain sum would overflow to infinity) aren't all turned into 0."""
    w = w / w.max()
    return w / w.sum()


def transport_plan(a: np.ndarray, b: np.ndarray, cost: np.ndarray, method: str = "exact", reg: float = 0.01,
                   reg_m: float = 1.0, mass: float = 1.0) -> np.ndarray:
    """Optimal transport between two small weighted sets: how much of ``a[i]`` goes to ``b[j]``.

    ``a`` (n,) and ``b`` (m,) are non-negative masses (each is scaled to sum to 1), and
    ``cost`` (n, m) is the price of moving one unit from i to j. Returns the plan (n, m)
    whose rows sum to ``a`` and columns to ``b`` with the smallest total cost.

    Solved exactly as a min-cost flow by successive shortest paths: repeatedly find the
    cheapest way to move mass from a source with mass left to a sink with room left,
    allowing earlier moves to be undone, and push as much as that path allows. Each step
    empties a source, fills a sink or undoes a move, so palettes of a few dozen colours
    take well under a millisecond per step.

    ``method="sinkhorn"`` solves the entropy-regularised problem instead (Cuturi 2013): the cheapest plan once
    a penalty for concentrating mass, ``reg`` times the mean cost, is added. It is much faster for large sets
    (hundreds of colours) and spreads each source over several near-equal targets rather than picking one; as
    ``reg`` goes to 0 it approaches the exact plan. Its rows and columns still sum exactly to ``a`` and ``b``.

    ``method="unbalanced"`` relaxes the marginals (entropic unbalanced transport, Chizat et al. 2018; see
    ``_unbalanced`` for the equations): rows and columns only have to come close to ``a`` and ``b``, a gap costing
    ``reg_m`` times the mean cost per unit of KL divergence. Mass that would be expensive to move is dropped (or
    extra mass created where it is cheap), so a small far-away share no longer drags a cluster across the colour
    space. As ``reg_m`` grows the plan approaches the balanced Sinkhorn plan with the same ``reg``; as it shrinks
    each row approaches a softmin over the columns, weighted by ``b``.

    ``method="partial"`` moves only the fraction ``mass`` (0 to 1) of the total, exactly, the cheapest part of it:
    rows sum to at most ``a``, columns to at most ``b`` and the whole plan to ``mass`` (Figalli 2010; solved
    through the dummy-point reduction of Chapel et al. 2020, see ``_partial``). ``mass=1`` is the exact plan.
    """
    if method not in _SOLVERS:
        raise InvalidOptionError(f"method must be one of {', '.join(_SOLVERS)}")
    if not reg > 0:
        raise InvalidOptionError("reg must be greater than 0")
    if not reg_m > 0:
        raise InvalidOptionError("reg_m must be greater than 0")
    if not 0 < mass <= 1:
        raise InvalidOptionError("mass must be in (0, 1]: the fraction of the total to move")
    a = np.maximum(np.asarray(a, dtype=float).reshape(-1), 0)
    b = np.maximum(np.asarray(b, dtype=float).reshape(-1), 0)
    cost = np.asarray(cost, dtype=float)
    if not (a.max(initial=0) > 0 and b.max(initial=0) > 0) or cost.shape != (len(a), len(b)):
        raise InvalidPaletteError("transport_plan needs two non-empty sets of masses and a cost of shape (len(a), len(b))")
    if not (np.isfinite(a).all() and np.isfinite(b).all() and np.isfinite(cost).all()):
        raise InvalidPaletteError("transport_plan needs finite masses and costs (found NaN or infinity)")
    a, b = _normalised(a), _normalised(b)
    if method == "sinkhorn":
        return _sinkhorn(a, b, cost, reg)
    if method == "unbalanced":
        return _unbalanced(a, b, cost, reg, reg_m)
    if method == "partial":
        return _partial(a, b, cost, mass) if mass < 1 else _exact(a, b, cost)
    return _exact(a, b, cost)


def _exact(a: np.ndarray, b: np.ndarray, cost: np.ndarray) -> np.ndarray:
    """The exact plan between masses with equal totals, by successive shortest paths (see ``transport_plan``)."""
    n, m = cost.shape
    flow = np.zeros((n, m))
    supply, room = a.copy(), b.copy()
    tol = 1e-12
    step = 1e-12 * (np.abs(cost).max() + 1)   # distance changes smaller than rounding error don't count
    for _ in range(4 * (n + m) ** 2):
        if supply.max() <= tol or room.max() <= tol:
            break
        # Bellman-Ford from every source with mass left. Forward moves i -> j cost cost[i, j];
        # undoing part of an earlier move j -> i earns it back.
        di = np.where(supply > tol, 0.0, np.inf)
        dj = np.full(m, np.inf)
        via_i = np.full(m, -1)   # dj[j] was reached from source via_i[j]
        via_j = np.full(n, -1)   # di[i] was reached by undoing a move from sink via_j[i]
        for _ in range(n + m + 1):
            cand = di[:, None] + cost
            best = cand.argmin(0)
            new_dj = cand[best, np.arange(m)]
            better_j = new_dj < dj - step
            dj = np.where(better_j, new_dj, dj)
            via_i = np.where(better_j, best, via_i)
            back = np.where(flow > tol, dj[None, :] - cost, np.inf)
            bj = back.argmin(1)
            new_di = back[np.arange(n), bj]
            better_i = new_di < di - step
            if not better_i.any() and not better_j.any():
                break
            di = np.where(better_i, new_di, di)
            via_j = np.where(better_i, bj, via_j)
        open_j = np.where(room > tol, dj, np.inf)
        j = int(open_j.argmin())
        # Walk the path back to its source, noting the moves it makes and undoes.
        path, push = [], room[j]
        for _ in range(n + m):
            i = int(via_i[j])
            path.append((i, j, +1))
            if via_j[i] < 0:
                break
            j = int(via_j[i])
            path.append((i, j, -1))
            push = min(push, flow[i, j])
        else:
            raise RuntimeError("transport_plan: shortest-path search did not reach a source")
        push = min(push, supply[i])
        for pi, pj, sign in path:
            flow[pi, pj] += sign * push
        supply[i] -= push
        room[path[0][1]] -= push
    return np.maximum(flow, 0)
