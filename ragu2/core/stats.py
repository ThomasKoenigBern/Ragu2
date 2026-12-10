"""Randomization statistics of Ragu2.

Data arrays are always shaped (n_subjects, n_conditions, n_timeframes, n_channels).

Topographic tests (TANOVA logic)
--------------------------------
For a term (a combination of within and/or between factors) the data are
projected onto the *pure* term space (the space of the full interaction of the
factors, orthogonal to all lower-order terms and to the constant). The effect
size is the root mean square of the projected data across observations and
channels (the "global field power of the effect model"). Its null
distribution is obtained by applying the stored permutations of the factors
involved: within factors shuffle the conditions within each subject, between
factors shuffle subjects. The p-value of each time point is the proportion of
randomization runs (including the observed one) whose effect size is at least
as large as the observed one. The residual (data minus the term model) is the
input to the next test of a sequence.

GFP tests follow the same logic with the global field power of each map
(n_channels = 1).
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Callable, Sequence

import numpy as np

from . import design as dsg

ProgressFn = Callable[[float, str], None] | None


class Cancelled(Exception):
    """Raised when the user cancels a computation through the progress callback."""


def _progress(cb: ProgressFn, frac: float, msg: str = "") -> None:
    if cb is not None:
        if cb(frac, msg) is False:
            raise Cancelled()


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------

def normalize_maps(X: np.ndarray) -> np.ndarray:
    """Scale every map (last axis = channels) to GFP (RMS) = 1 (NormDimL2)."""
    d = np.sqrt(np.nanmean(X * X, axis=-1, keepdims=True))
    d[d == 0] = 1.0
    return X / d


def gfp(X: np.ndarray) -> np.ndarray:
    """Global field power (RMS across channels), keeps a channel axis of size 1."""
    return np.sqrt(np.mean(X * X, axis=-1, keepdims=True))


def window_frames(n_frames: int, delta_x: float, onset: float, window) -> tuple[int, int]:
    """Convert a (start, end) latency window into inclusive frame indices."""
    if window is None or len(window) == 0:
        return 0, n_frames - 1
    start, end = window
    f0 = 0 if start is None or np.isnan(start) else int(round((start - onset) / delta_x))
    f1 = n_frames - 1 if end is None or np.isnan(end) else int(round((end - onset) / delta_x))
    f0 = max(0, min(n_frames - 1, f0))
    f1 = max(0, min(n_frames - 1, f1))
    if f1 < f0:
        raise ValueError("The analysis window ends before it starts.")
    return f0, f1


def p_from_distribution(dist: np.ndarray) -> np.ndarray:
    """p-values of every run relative to the distribution of all runs.

    ``dist`` has shape (n_runs, ...). Returns an array of the same shape with
    p[k] = #(dist >= dist[k]) / n_runs.
    """
    n = dist.shape[0]
    flat = dist.reshape(n, -1)
    out = np.empty_like(flat, dtype=float)
    for j in range(flat.shape[1]):
        col = flat[:, j]
        srt = np.sort(col)
        out[:, j] = (n - np.searchsorted(srt, col, side="left")) / n
    return out.reshape(dist.shape)


# ---------------------------------------------------------------------------
# Term set-up
# ---------------------------------------------------------------------------

@dataclass
class TermSetup:
    term: tuple
    within: list            # names of within factors in term
    between: list           # names of between factors in term
    subj: np.ndarray        # included subject indices
    cond: np.ndarray        # included condition indices
    U_W: np.ndarray         # (n_cond_incl, r)
    U_B: np.ndarray         # (n_subj_incl, q)
    w_perms: list = field(default_factory=list)   # list of (n_perm, S_I, C_I) local perms
    b_perms: list = field(default_factory=list)   # list of (n_perm, S_I) local perms
    cell_index: np.ndarray | None = None          # (S_I, C_I) cell number
    cell_weight: np.ndarray | None = None         # (S_I, C_I)
    cell_labels: list = field(default_factory=list)
    cont_names: list = field(default_factory=list)  # continuous factors of the term


def setup_term(term: Sequence[str], within_factors: Sequence[dict], between_factors: Sequence[dict],
               include: np.ndarray, data: np.ndarray, need_perms: bool = True,
               filters=None) -> TermSetup:
    """Design of a term on data (S, C, T, E).

    ``filters`` (see design.normalize_filters) restrict the analysis to some levels of
    factors: excluded conditions / subjects are left out of the test, and the stored
    permutations are restricted to the remaining units. A factor of the term can be
    filtered as long as at least two of its levels remain.
    """
    wmap = {f["name"]: f for f in within_factors}
    bmap = {f["name"]: f for f in between_factors}
    w_names = [t for t in term if t in wmap]
    b_names = [t for t in term if t in bmap]
    unknown = [t for t in term if t not in wmap and t not in bmap]
    if unknown:
        raise ValueError(f"Unknown factor(s) in term: {', '.join(unknown)}")
    S, C = data.shape[:2]
    cond_ok = np.ones(C, bool)
    for n in w_names:
        cond_ok &= ~np.isnan(np.asarray(wmap[n]["values"], float))
    subj_ok = np.asarray(include, bool).copy()
    if filters:
        for f in dsg.normalize_filters(filters):
            if f["factor"] in term and len(f["levels"]) < 2:
                raise ValueError(f"{f['factor']} is part of the term; its filter must keep at least two levels.")
        cm, sm = dsg.filter_masks(within_factors, between_factors, filters, S, C)
        cond_ok &= cm
        subj_ok &= sm
    for n in b_names:
        subj_ok &= ~np.isnan(np.asarray(bmap[n]["values"], float))
    cond = np.flatnonzero(cond_ok)
    if cond.size == 0:
        raise ValueError("No condition is included for this term.")
    finite = np.all(np.isfinite(data[:, cond]), axis=(1, 2, 3))
    subj_ok &= finite
    subj = np.flatnonzero(subj_ok)
    if subj.size < 2:
        raise ValueError("Fewer than two subjects are included for this term.")

    wv = [np.asarray(wmap[n]["values"], float)[cond] for n in w_names]
    wt = [wmap[n]["type"] for n in w_names]
    bv = [np.asarray(bmap[n]["values"], float)[subj] for n in b_names]
    bt = [bmap[n]["type"] for n in b_names]
    U_W = dsg.pure_term_basis(wv, wt, cond.size)
    U_B = dsg.pure_term_basis(bv, bt, subj.size)
    if U_W.shape[1] == 0 or U_B.shape[1] == 0:
        raise ValueError(f"The term {dsg.term_label(term)} has no degrees of freedom "
                         "with the included conditions / subjects.")

    st = TermSetup(tuple(term), w_names, b_names, subj, cond, U_W, U_B)
    st.cont_names = [n for n, t in zip(w_names + b_names, wt + bt) if t == dsg.CONTINUOUS]
    if need_perms:
        for n in w_names:
            f = wmap[n]
            p = f.get("permutations")
            if p is None or np.size(p) == 0:
                raise ValueError(f"No permutations stored for within factor {n}.")
            valid = np.flatnonzero(~np.isnan(np.asarray(f["values"], float)))
            st.w_perms.append(dsg.induced_permutations(np.asarray(p)[:, subj, :], valid, cond))
        for n in b_names:
            f = bmap[n]
            p = f.get("permutations")
            if p is None or np.size(p) == 0:
                raise ValueError(f"No permutations stored for between factor {n}.")
            valid = np.flatnonzero(~np.isnan(np.asarray(f["values"], float)))
            st.b_perms.append(dsg.induced_permutations(np.asarray(p), valid, subj))

    # Cell structure for the display of effect maps
    w_idx, w_lab, w_w = (dsg.cell_structure(wv, wt, w_names, [wmap[n] for n in w_names])
                         if w_names else (np.zeros(cond.size, int), [tuple()], np.ones(cond.size)))
    b_idx, b_lab, b_w = (dsg.cell_structure(bv, bt, b_names, [bmap[n] for n in b_names])
                         if b_names else (np.zeros(subj.size, int), [tuple()], np.ones(subj.size)))
    st.cell_index = b_idx[:, None] * len(w_lab) + w_idx[None, :]
    st.cell_weight = b_w[:, None] * w_w[None, :]
    st.cell_labels = [bl + wl for bl in b_lab for wl in w_lab]
    return st


def n_available_permutations(st: TermSetup) -> int:
    ns = [p.shape[0] for p in st.w_perms] + [p.shape[0] for p in st.b_perms]
    return min(ns) if ns else 0


def conditional_maps(Y: np.ndarray, st: TermSetup, f0: int, f1: int, mean_interval: bool):
    """Conditional mean maps of the cells of a term, computed on data Y (S, C, T, E).

    Categorical cells: mean of the observations of the cell. With continuous factors in
    the term, each cell gets two maps, the cell mean plus / minus the regression map for
    one standard deviation of the (product of the standardized) predictor(s), in the order
    of the cell labels of run_term_test. Returns (maps (n_maps, T, E), grand mean (T, E)).
    """
    Ys = Y[np.ix_(st.subj, st.cond)][:, :, f0:f1 + 1, :]
    if mean_interval:
        Ys = Ys.mean(axis=2, keepdims=True)
    n_cells = len(st.cell_labels)
    T, E = Ys.shape[2:]
    means = np.zeros((n_cells, T, E))
    slopes = np.zeros((n_cells, T, E))
    for c in range(n_cells):
        m = st.cell_index == c
        if not m.any():
            continue
        Yc = Ys[m]
        means[c] = Yc.mean(axis=0)
        w = st.cell_weight[m]
        w = w - w.mean()
        denom = np.sum(w * w)
        if denom > 0:
            slopes[c] = np.tensordot(w, Yc - means[c][None], axes=(0, 0)) / denom
    grand = Ys.mean(axis=(0, 1))
    if st.cont_names:
        return np.concatenate([means + slopes, means - slopes], axis=0), grand
    return means, grand


def term_fitted(Y: np.ndarray, st: TermSetup) -> np.ndarray:
    """Projection of the data onto the pure term space (full array, zeros elsewhere)."""
    out = np.zeros_like(Y)
    Ys = Y[np.ix_(st.subj, st.cond)]
    Sx, Cx = Ys.shape[:2]
    rest = Ys.shape[2:]
    Yf = Ys.reshape(Sx, Cx, -1)
    PB = st.U_B @ st.U_B.T
    PW = st.U_W @ st.U_W.T
    F = np.einsum("ij,jkx->ikx", PB, Yf)
    F = np.einsum("ikx,lk->ilx", F, PW)
    out[np.ix_(st.subj, st.cond)] = F.reshape(Sx, Cx, *rest)
    return out


def _effect_ss(Yf: np.ndarray, U_W: np.ndarray, U_B: np.ndarray,
               w_inv: np.ndarray | None, b_inv: np.ndarray | None,
               Z_fixed: np.ndarray | None) -> np.ndarray:
    """Sum of squares of the term model for one randomization run.

    Yf: (S, C, X). w_inv: (S, C) inverse within permutation, b_inv: (S,).
    Returns (X,) sums of squares (before summing over channels).
    """
    S = Yf.shape[0]
    if Z_fixed is not None:
        Z = Z_fixed                                     # (S, r, X)
    else:
        if w_inv is None:
            W = np.broadcast_to(U_W.T[None], (S,) + U_W.T.shape)
        else:
            W = U_W[w_inv].transpose(0, 2, 1)           # (S, r, C)
        Z = np.matmul(W, Yf)                            # (S, r, X)
    UB = U_B if b_inv is None else U_B[b_inv]
    r = Z.shape[1]
    M = UB.T @ Z.reshape(S, -1)                         # (q, r*X)
    M = M.reshape(M.shape[0], r, -1)
    return np.einsum("qrx,qrx->x", M, M)


def run_term_test(Y: np.ndarray, st: TermSetup, n_runs: int, f0: int, f1: int,
                  mean_interval: bool, progress: ProgressFn = None) -> dict:
    """Randomization test of one term on data Y (S, C, T, E)."""
    n_avail = n_available_permutations(st)
    n_rand = n_runs - 1
    if n_rand > n_avail:
        raise ValueError(f"Only {n_avail} stored permutations are available, "
                         f"{n_runs} randomization runs were requested.")
    Ys = Y[np.ix_(st.subj, st.cond)][:, :, f0:f1 + 1, :]
    if mean_interval:
        Ys = Ys.mean(axis=2, keepdims=True)
    Sx, Cx, T, E = Ys.shape
    Yf = np.ascontiguousarray(Ys.reshape(Sx, Cx, T * E))
    n_obs = Sx * Cx

    Z_fixed = None
    if not st.within:
        Z_fixed = np.matmul(np.broadcast_to(st.U_W.T[None], (Sx,) + st.U_W.T.shape), Yf)

    es = np.empty((n_runs, T), dtype=np.float64)
    ss0 = _effect_ss(Yf, st.U_W, st.U_B, None, None, Z_fixed).reshape(T, E).sum(axis=1)
    es[0] = np.sqrt(ss0 / (n_obs * E))

    ar_s = np.arange(Sx)[:, None]
    step = max(1, n_rand // 200)
    for k in range(n_rand):
        w_inv = None
        if st.within:
            comb = None
            for p in st.w_perms:
                pk = p[k]
                comb = pk if comb is None else np.take_along_axis(comb, pk, axis=1)
            w_inv = np.empty_like(comb)
            w_inv[ar_s, comb] = np.arange(Cx)[None, :]
        b_inv = None
        if st.between:
            comb = None
            for p in st.b_perms:
                pk = p[k]
                comb = pk if comb is None else comb[pk]
            b_inv = np.empty_like(comb)
            b_inv[comb] = np.arange(Sx)
        ss = _effect_ss(Yf, st.U_W, st.U_B, w_inv, b_inv, Z_fixed).reshape(T, E).sum(axis=1)
        es[k + 1] = np.sqrt(ss / (n_obs * E))
        if k % step == 0:
            _progress(progress, (k + 1) / max(1, n_rand), f"Randomization run {k + 1} of {n_rand}")

    p = (es >= es[0][None, :] - 1e-12 * np.abs(es[0][None, :])).sum(axis=0) / n_runs

    # Effect maps per cell (observed data) for the display
    F = term_fitted(Y, st)[np.ix_(st.subj, st.cond)][:, :, f0:f1 + 1, :]
    if mean_interval:
        F = F.mean(axis=2, keepdims=True)
    n_cells = len(st.cell_labels)
    maps = np.zeros((n_cells, T, E))
    has_cont = not np.allclose(st.cell_weight, 1.0)
    for c in range(n_cells):
        m = st.cell_index == c
        w = st.cell_weight[m]
        denom = np.sum(w * w)
        if denom > 0:
            maps[c] = np.tensordot(w, F[m], axes=(0, 0)) / denom
    labels = [" | ".join(l) for l in st.cell_labels]
    if has_cont or st.cont_names:
        maps = np.concatenate([maps, -maps], axis=0)
        cn = "·".join(st.cont_names) or "effect"
        labels = ([" | ".join([l, cn + "+"]) if l else cn + "+" for l in labels] +
                  [" | ".join([l, cn + "−"]) if l else cn + "−" for l in labels])
    labels = [l or "Effect" for l in labels]
    grand = Ys.mean(axis=(0, 1))
    ss_total = ((Ys - grand[None, None]) ** 2).sum(axis=(0, 1, 3))

    return {"es": es[0], "p": p, "es_dist": es.astype(np.float32),
            "ss": ss0, "ss_input": ss_total, "n_obs": n_obs,
            "cell_labels": labels, "cell_maps": maps.astype(np.float32),
            "grand_mean": grand.astype(np.float32),
            "subjects_used": st.subj, "conditions_used": st.cond,
            "df_within": st.U_W.shape[1], "df_between": st.U_B.shape[1],
            "frames": np.array([f0, f1])}


# ---------------------------------------------------------------------------
# Overall statistics (as in Ragu: global effect, global count, AUC, duration)
# ---------------------------------------------------------------------------

def cluster_sizes(hits: np.ndarray) -> np.ndarray:
    """Histogram of the durations of consecutive hits (RaguClustSizeV2).

    hits: (n_runs, T) boolean. Returns y with y[n-1] = number of clusters of
    length n across all runs.
    """
    n_runs, T = hits.shape
    y = np.zeros(T, dtype=np.int64)
    h = np.concatenate([np.zeros((n_runs, 1), bool), hits, np.zeros((n_runs, 1), bool)], axis=1).astype(np.int8)
    d = np.diff(h, axis=1)
    for r in range(n_runs):
        starts = np.flatnonzero(d[r] == 1)
        ends = np.flatnonzero(d[r] == -1)
        for L in ends - starts:
            y[L - 1] += 1
    return y


def significant_periods(p: np.ndarray, threshold: float, min_duration: int = 1) -> list[tuple[int, int]]:
    """List of (start, end) frame indices (inclusive) with p < threshold lasting >= min_duration."""
    hit = np.concatenate([[False], p < threshold, [False]]).astype(np.int8)
    d = np.diff(hit)
    starts = np.flatnonzero(d == 1)
    ends = np.flatnonzero(d == -1) - 1
    return [(int(a), int(b)) for a, b in zip(starts, ends) if b - a + 1 >= min_duration]


def critical_duration(es_dist: np.ndarray, threshold: float) -> tuple[int, np.ndarray]:
    P = p_from_distribution(es_dist)
    y = cluster_sizes(P < threshold)
    T = es_dist.shape[1]
    if y.sum() == 0:
        return 1, y
    pdur = 1 - np.cumsum(y) / y.sum()
    crit = np.flatnonzero(pdur <= threshold)
    return (int(crit[0]) + 1 if crit.size else T), y


def overall_stats(es_dist: np.ndarray, threshold: float) -> dict:
    """Overall tests across the analysis window for one test.

    * global effect: mean effect size across the window
    * global count: number of time points with p < threshold
    * AUC: -2 * mean(log p) across the window
    * duration threshold: critical duration of significant periods
    """
    n = es_dist.shape[0]
    mean_es = es_dist.mean(axis=1)
    p_mean = np.sum(mean_es >= mean_es[0]) / n
    P = p_from_distribution(es_dist)
    hits = (P < threshold).sum(axis=1)
    p_count = np.sum(hits >= hits[0]) / n
    auc = -2 * np.mean(np.log(P), axis=1)
    p_auc = np.sum(auc >= auc[0]) / n
    y = cluster_sizes(P < threshold)
    T = es_dist.shape[1]
    if y.sum() > 0:
        pdur = 1 - np.cumsum(y) / y.sum()
        crit = np.flatnonzero(pdur <= threshold)
        crit_dur = int(crit[0]) + 1 if crit.size else T
    else:
        crit_dur = 1
    periods = significant_periods(P[0], threshold, crit_dur)
    return {"mean_es": mean_es.astype(np.float32), "p_global": float(p_mean),
            "hit_count": hits.astype(np.int32), "p_count": float(p_count),
            "auc": auc.astype(np.float32), "p_auc": float(p_auc),
            "duration_histogram": y, "critical_duration": crit_dur,
            "significant_periods": np.array(periods, dtype=np.int64).reshape(-1, 2),
            "threshold": float(threshold)}


# ---------------------------------------------------------------------------
# Topographic consistency test
# ---------------------------------------------------------------------------

def tct(data: np.ndarray, groups: Sequence[np.ndarray], n_runs: int, f0: int, f1: int,
        mean_interval: bool, threshold: float, seed: int | None = None,
        progress: ProgressFn = None) -> dict:
    """Topographic consistency test (AnTop / ComputeAnTopography).

    For every group and condition, the GFP (standard deviation across
    channels) of the mean across subjects is compared to its distribution when
    the channel assignment is randomly shuffled independently in each subject.
    """
    rng = np.random.default_rng(seed)
    X = data[:, :, f0:f1 + 1, :]
    if mean_interval:
        X = np.nanmean(X, axis=2, keepdims=True)
    S, C, T, E = X.shape
    G = len(groups)
    p = np.ones((G, C, T))
    gfp_obs = np.zeros((G, C, T))
    expvar = np.zeros((G, C, T))
    hit_p = np.ones((G, C))
    crit = np.full((G, C), T, dtype=np.int64)
    total = G * max(1, n_runs - 1)
    done = 0
    for g, idx in enumerate(groups):
        idx = np.asarray(idx, int)
        Xg = X[idx]                                         # (Sg, C, T, E)
        Xg = np.transpose(Xg, (0, 3, 1, 2))                 # (Sg, E, C, T)
        Sg = Xg.shape[0]
        if Sg < 1:
            continue
        valid = np.isfinite(Xg).all(axis=(1, 3))            # (Sg, C)
        Xz = np.where(np.isfinite(Xg), Xg, 0.0).reshape(Sg, E, C * T)
        cnt = valid.sum(axis=0).astype(float)               # (C,)
        cnt[cnt == 0] = np.nan

        def stat(Xp):
            m = Xp.sum(axis=0).reshape(E, C, T) / cnt[None, :, None]
            return m.std(axis=0)                            # (C, T)

        dist = np.empty((n_runs, C, T))
        dist[0] = stat(Xz)
        gfp_obs[g] = dist[0]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            sd_ind = np.nanstd(np.where(np.isfinite(Xg), Xg, np.nan), axis=1)   # (Sg, C, T)
        with np.errstate(invalid="ignore", divide="ignore"):
            expvar[g] = dist[0] * cnt[:, None] / np.nansum(sd_ind, axis=0)
        base = np.broadcast_to(np.arange(E), (Sg, E))
        ar = np.arange(Sg)[:, None]
        step = max(1, (n_runs - 1) // 100)
        for k in range(1, n_runs):
            perm = rng.permuted(base, axis=1)
            dist[k] = stat(Xz[ar, perm])
            done += 1
            if k % step == 0:
                _progress(progress, done / total, f"TCT group {g + 1}/{G}, run {k} of {n_runs - 1}")
        p[g] = np.sum(dist >= dist[0][None] - 1e-12 * np.abs(dist[0][None]), axis=0) / n_runs
        for c in range(C):
            P = p_from_distribution(dist[:, c, :])
            hits = P < threshold
            hc = hits.sum(axis=1)
            hit_p[g, c] = np.sum(hc >= hc[0]) / n_runs
            y = cluster_sizes(hits)
            if y.sum() > 0:
                pd_ = 1 - np.cumsum(y) / y.sum()
                cc = np.flatnonzero(pd_ < threshold)
                crit[g, c] = int(cc[0]) + 1 if cc.size else T
            else:
                crit[g, c] = 1
    return {"p": p, "gfp": gfp_obs, "expvar": expvar, "hit_count_p": hit_p,
            "critical_duration": crit, "frames": np.array([f0, f1])}


# ---------------------------------------------------------------------------
# t-values and contrasts (Ragu's t-mapper)
# ---------------------------------------------------------------------------

def tvalue(a, b=None, axis=0):
    """One-sample t (b None) or two-sample t with pooled variance (Ragu's tvalue). Returns (t, df)."""
    a = np.asarray(a, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        if b is None:
            n = np.sum(np.isfinite(a), axis=axis)
            t = np.nanmean(a, axis=axis) / np.nanstd(a, axis=axis, ddof=1) * np.sqrt(n)
            df = n - 1
        else:
            b = np.asarray(b, float)
            n1 = np.sum(np.isfinite(a), axis=axis)
            n2 = np.sum(np.isfinite(b), axis=axis)
            v = (np.nanvar(a, axis=axis, ddof=1) * (n1 - 1) + np.nanvar(b, axis=axis, ddof=1) * (n2 - 1)) / \
                (n1 + n2 - 2)
            t = (np.nanmean(a, axis=axis) - np.nanmean(b, axis=axis)) / np.sqrt(v * (1 / n1 + 1 / n2))
            df = n1 + n2 - 2
    t = np.where(np.isfinite(t), t, 0.0)
    return t, df


def contrast(X, ds, times, pos, neg, start, end, normalize, group_by, n_runs, seed):
    """t-maps and simple TANOVA of a contrast between two sets of subjects x conditions."""
    rng = np.random.default_rng(seed)
    conds = list(ds["conditions"])
    S, C, T, E = X.shape
    f0, f1 = window_frames(T, 1.0, 0.0, None)
    if start is not None or end is not None:
        dt = times[1] - times[0] if T > 1 else 1.0
        f0, f1 = window_frames(T, dt, times[0], (start, end))
    inc = np.asarray(ds["include"], bool)
    gvals = None
    if group_by:
        f = next((f for f in ds["between"] if f["name"] == group_by), None)
        if f is None:
            raise ValueError(f"No between factor named {group_by}.")
        gvals = np.asarray(f["values"], float)

    def side(spec, name):
        cs = [conds.index(c) for c in spec.get("conditions", [])]
        bl = [conds.index(c) for c in spec.get("baseline", []) or []]
        if not cs:
            raise ValueError(f"No condition selected for the {name} side.")
        subj = inc.copy()
        groups = spec.get("groups")
        if groups is not None and gvals is not None:
            subj &= np.isin(gvals, np.asarray(groups, float))
        used = cs + bl
        subj &= np.isfinite(X[:, used]).all(axis=(1, 2, 3))
        idx = np.flatnonzero(subj)
        if idx.size < 2:
            raise ValueError(f"Fewer than two subjects on the {name} side.")
        D = X[idx][:, :, f0:f1 + 1, :]
        if normalize:
            D = normalize_maps(D)
        m = D[:, cs].mean(axis=(1, 2))
        if bl:
            m = m - D[:, bl].mean(axis=(1, 2))
        w = np.zeros((S, C))                  # weights of the side's mean in subjects x conditions
        w[np.ix_(idx, cs)] = 1.0 / (idx.size * len(cs))
        if bl:
            w[np.ix_(idx, bl)] -= 1.0 / (idx.size * len(bl))
        return idx, m, cs, bl, w

    ip, P, cp, bp, wp = side(pos, "positive")
    ineg, N, cn, bn, wn = side(neg, "negative")
    paired = np.array_equal(ip, ineg)
    if not paired and np.intersect1d(ip, ineg).size > 0:
        raise ValueError("The two sides share some but not all subjects; use identical subject sets (paired "
                         "contrast) or disjoint ones (unpaired contrast).")
    res = {"mean_pos": P.mean(axis=0), "mean_neg": N.mean(axis=0), "t_pos": tvalue(P)[0],
           "t_neg": tvalue(N)[0], "paired": bool(paired), "n_pos": int(ip.size), "n_neg": int(ineg.size),
           "window": [float(times[f0]), float(times[f1])], "normalized": bool(normalize),
           "weights": wp - wn}
    if paired and sorted(cp) == sorted(cn) and sorted(bp) == sorted(bn):
        raise ValueError("Both sides are identical; there is no contrast.")
    if paired:
        Dd = P - N
        t, df = tvalue(Dd)
        es = np.empty(n_runs)
        es[0] = np.sqrt(np.sum(Dd.mean(axis=0) ** 2))
        for r in range(1, n_runs):
            sgn = rng.choice([-1.0, 1.0], size=(Dd.shape[0], 1))
            es[r] = np.sqrt(np.sum((Dd * sgn).mean(axis=0) ** 2))
    else:
        t, df = tvalue(P, N)
        Z = np.vstack([P, N])
        n1 = P.shape[0]
        es = np.empty(n_runs)
        es[0] = np.sqrt(np.sum((P.mean(axis=0) - N.mean(axis=0)) ** 2))
        for r in range(1, n_runs):
            perm = rng.permutation(Z.shape[0])
            es[r] = np.sqrt(np.sum((Z[perm[:n1]].mean(axis=0) - Z[perm[n1:]].mean(axis=0)) ** 2))
    res.update({"diff": res["mean_pos"] - res["mean_neg"], "t": t, "df": int(np.ravel(df)[0]),
                "es": float(es[0]), "p_tanova": float(np.sum(es >= es[0] - 1e-12 * es[0]) / n_runs),
                "n_runs": int(n_runs)})
    return res


# ---------------------------------------------------------------------------
# Explained variance (Type II and Type III) for a chain of tests
# ---------------------------------------------------------------------------

def term_space_full(st: TermSetup, S: int, C: int) -> np.ndarray:
    """Basis of the term space in the vectorized (S*C) observation space."""
    K = np.kron(st.U_B, st.U_W)                       # (S_I*C_I, q*r)
    full = np.zeros((S * C, K.shape[1]))
    rows = (st.subj[:, None] * C + st.cond[None, :]).ravel()
    full[rows] = K
    return full


def _ss_of_span(Q: np.ndarray, Yv: np.ndarray) -> np.ndarray:
    if Q.shape[1] == 0:
        return np.zeros(Yv.shape[1])
    M = Q.T @ Yv
    return (M * M).sum(axis=0)


def explained_variance(Y0: np.ndarray, setups: Sequence[TermSetup], f0: int, f1: int,
                       keep: np.ndarray | None = None) -> dict:
    """Type II and Type III explained variance of the terms of a test chain.

    Y0: chain input data (S, C, T, E). Returns fractions of the total sum of
    squares around the grand mean ("type2", "type3"), the sums of squares themselves,
    the total ("ss_total") and the sum of squares of the grand mean map ("ss_grand"),
    for every term and time point.
    """
    S, C, T, E = Y0.shape
    Yw = Y0[:, :, f0:f1 + 1, :]
    Tn = Yw.shape[2]
    Yv = np.nan_to_num(Yw.reshape(S * C, Tn * E))
    bases = [term_space_full(st, S, C) for st in setups]
    if keep is not None:          # only these (subject, condition) observations (filtered analyses)
        rows = np.asarray(keep, bool).reshape(S * C)
        Yv = Yv[rows]
        bases = [b[rows] for b in bases]
    N = Yv.shape[0]
    grand = Yv.mean(axis=0, keepdims=True)
    ss_tot = ((Yv - grand) ** 2).reshape(N, Tn, E).sum(axis=(0, 2))
    sets = [set(st.term) for st in setups]

    def span_ss(idx):
        if not idx:
            return np.zeros(Tn)
        Q = dsg._orth(np.column_stack([bases[i] for i in idx]), tol=1e-8)
        return _ss_of_span(Q, Yv).reshape(Tn, E).sum(axis=1)

    allidx = list(range(len(setups)))
    ss_all = span_ss(allidx)
    t2 = np.zeros((len(setups), Tn))
    t3 = np.zeros((len(setups), Tn))
    for i in allidx:
        others = [j for j in allidx if j != i]
        t3[i] = ss_all - span_ss(others)
        not_containing = [j for j in others if not sets[i] <= sets[j]]
        t2[i] = span_ss(not_containing + [i]) - span_ss(not_containing)
    with np.errstate(invalid="ignore", divide="ignore"):
        ev2 = np.where(ss_tot > 0, t2 / ss_tot, 0.0)
        ev3 = np.where(ss_tot > 0, t3 / ss_tot, 0.0)
    # sum of squares of the grand mean map (repeated for every observation)
    ss_grand = N * (grand.reshape(Tn, E) ** 2).sum(axis=1)
    return {"type2": np.clip(ev2, 0, None), "type3": np.clip(ev3, 0, None), "ss_total": ss_tot,
            "ss_type2": np.clip(t2, 0, None), "ss_type3": np.clip(t3, 0, None), "ss_grand": ss_grand}


# ---------------------------------------------------------------------------
# Multidimensional scaling of effect maps
# ---------------------------------------------------------------------------

def classical_mds(maps: np.ndarray, n_dims: int = 2, tol: float = 1e-8):
    """Classical (Torgerson) MDS of maps (n_maps, n_channels).

    Returns (coordinates (n_maps, n_dims), axis maps (n_channels, n_dims)).
    The axis maps are the topographies that correspond to the positive ends
    of the MDS dimensions (maps.T @ coordinates, normalized). Dimensions
    without variance get zero coordinates and NaN axis maps.
    """
    X = maps - maps.mean(axis=0, keepdims=True)
    U, s, Vt = np.linalg.svd(X, full_matrices=False)
    k = min(n_dims, s.size)
    coords = np.zeros((maps.shape[0], n_dims))
    axis_maps = np.full((maps.shape[1], n_dims), np.nan)
    smax = s[0] if s.size else 0.0
    for d in range(k):
        if smax <= 0 or s[d] <= tol * smax:
            continue
        coords[:, d] = U[:, d] * s[d]
        v = X.T @ coords[:, d]
        axis_maps[:, d] = v / np.sqrt(np.mean(v * v))
    return coords, axis_maps
