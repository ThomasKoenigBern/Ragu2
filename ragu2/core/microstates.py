"""Microstate analysis of ERP grand means (as in Ragu).

* Identification of microstate maps by polarity-sensitive k-means or AAHC
  clustering of the grand-mean ERPs of the cells of a factor combination.
* Optional temporal smoothing of the microstate labels (Ragu's RaguSmoothLabels,
  window half-width b and non-smoothness penalty, the "Besag factor").
* Cross-validation of the number of maps (Ragu's XValMSNumber).
* Randomization statistics of microstate features (onset, offset, duration, area
  under the curve, centre of gravity, mean GFP), following Koenig et al. (2014),
  Brain Topography 27:72-83 (doi 10.1007/s10548-013-0310-1), with the
  leave-one-out (jackknife) approach of Ragu for continuous between-subject factors.

Data arrays: (n_subjects, n_conditions, n_timeframes, n_channels).
"""
from __future__ import annotations

import re

import numpy as np
from scipy.ndimage import convolve1d

from . import design as dsg
from . import stats
from .stats import ProgressFn, _progress

FEATURES = ["Onset", "Offset", "Duration", "Area under curve", "Centre of gravity", "Mean GFP"]


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------

def avg_ref(X):
    return X - X.mean(axis=-1, keepdims=True)


def unit_maps(M):
    """Average-referenced maps with unit Euclidean norm."""
    M = avg_ref(np.asarray(M, float))
    n = np.linalg.norm(M, axis=-1, keepdims=True)
    n[n == 0] = 1
    return M / n


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------

def kmeans(eeg: np.ndarray, k: int, restarts: int = 20, rng=None, max_iter: int = 500):
    """Polarity-sensitive modified k-means (Ragu's RaguEEG_Mod_r with flag 'p').

    eeg: (n_frames, n_channels). Returns maps (k, n_channels) with unit norm.
    """
    rng = np.random.default_rng() if rng is None else rng
    X = avg_ref(np.asarray(eeg, float))
    n = X.shape[0]
    if k > n:
        raise ValueError(f"Cannot extract {k} maps from {n} maps.")
    best, best_fit = None, -np.inf
    for _ in range(max(1, restarts)):
        model = unit_maps(X[rng.choice(n, k, replace=False)])
        lab = np.full(n, -1)
        for _ in range(max_iter):
            new = np.argmax(X @ model.T, axis=1)
            if np.array_equal(new, lab):
                break
            lab = new
            for i in range(k):
                members = X[lab == i]
                if members.shape[0] == 0:
                    model[i] = unit_maps(X[rng.integers(n)])
                else:
                    model[i] = unit_maps(members.mean(axis=0))
        fit = np.max(X @ model.T, axis=1).sum()
        if fit > best_fit:
            best_fit, best = fit, model.copy()
    return best


def aahc(eeg: np.ndarray, ks) -> dict:
    """Polarity-sensitive atomize-and-agglomerate hierarchical clustering (RaguEEG_Mod_AAHC).

    Returns {k: maps (k, n_channels)} for every k in ``ks``.
    """
    ks = sorted(set(int(k) for k in ks))
    X = avg_ref(np.asarray(eeg, float))
    n = X.shape[0]
    if ks[-1] > n:
        raise ValueError(f"Cannot extract {ks[-1]} maps from {n} maps.")
    cluster = unit_maps(X)
    assign = np.arange(n)
    alive = np.ones(n, bool)
    gev = np.sum(X * cluster, axis=1)
    out = {}
    n_alive = n
    if n_alive in ks:
        out[n_alive] = cluster[alive].copy()
    while n_alive > ks[0]:
        g = np.where(alive, gev, np.inf)
        dead = int(np.argmin(g))
        alive[dead] = False
        gev[dead] = np.nan
        orphans = np.flatnonzero(assign == dead)
        if orphans.size:
            fit = X[orphans] @ cluster.T
            fit[:, ~alive] = -np.inf
            new = np.argmax(fit, axis=1)
            assign[orphans] = new
            for c in np.unique(new):
                members = assign == c
                cluster[c] = unit_maps(X[members].mean(axis=0))
                gev[c] = np.sum(X[members] @ cluster[c])
        n_alive -= 1
        if n_alive in ks:
            out[n_alive] = cluster[alive].copy()
    return out


# ---------------------------------------------------------------------------
# Fitting
# ---------------------------------------------------------------------------

def smooth_labels(V: np.ndarray, M: np.ndarray, b: int, penalty: float, max_iter: int = 1000):
    """Temporal smoothing of microstate labels (RaguSmoothLabels).

    V: (n_channels, n_frames), M: (k, n_channels) unit-norm maps, b: window half-width
    (frames), penalty: non-smoothness penalty (Besag factor). Returns (labels, fit).
    """
    Ns, Nt = V.shape
    K = M.shape[0]
    fit = M @ V
    if K == 1:
        return np.zeros(Nt, int), fit[0]
    L = np.argmax(fit, axis=0)
    ar = np.arange(Nt)
    ms = fit[L, ar]
    Vvar = np.sum(V * V, axis=0)
    e = np.sum(Vvar - ms * ms) / (Nt * (Ns - 1))
    if e <= 0:
        return L, ms
    resid = Vvar[None, :] - fit
    win = np.ones(2 * int(b) + 1)
    s0 = 0.0
    for _ in range(max_iter):
        hits = (L[None, :] == np.arange(K)[:, None]).astype(float)
        n_kt = convolve1d(hits, win, axis=1, mode="constant")
        L = np.argmin(resid / (2 * e * (Ns - 1)) - penalty * n_kt, axis=0)
        ms = fit[L, ar]
        su = np.sum(Vvar - ms * ms) / (Nt * (Ns - 1))
        if abs(s0 - su) <= su * 1e-6:
            break
        s0 = su
    return L, ms


def fit_maps(gm: np.ndarray, maps: np.ndarray, f0: int, f1: int, smooth: bool = False, b: int = 3,
             penalty: float = 0.5):
    """Assign microstate classes to grand means (RaguFitMicrostates).

    gm: (n_cells, T, E). Returns (labels (n_cells, T) with -1 outside [f0, f1],
    fit (n_cells, T) = projection on the assigned map / sqrt(E), gfp (n_cells, T)).
    """
    M = unit_maps(maps)
    n, T, E = gm.shape
    labels = np.full((n, T), -1, dtype=int)
    fit = np.zeros((n, T))
    for c in range(n):
        V = gm[c].T
        if smooth and M.shape[0] > 1:
            L, f = smooth_labels(V, M, b, penalty)
        else:
            F = M @ V
            L = np.argmax(F, axis=0)
            f = F[L, np.arange(T)]
        labels[c, f0:f1 + 1] = L[f0:f1 + 1]
        fit[c, f0:f1 + 1] = f[f0:f1 + 1]
    return labels, fit / np.sqrt(E), gm.std(axis=2)


def features(labels, fit, gfp, k, times):
    """Microstate features per cell and class: (n_cells, k, 6) (see FEATURES).

    Onset, offset and centre of gravity are latencies, duration is in units of the
    time axis, area under curve is the summed fit times the sampling interval.
    """
    n, T = labels.shape
    dt = times[1] - times[0] if times.size > 1 else 1.0
    out = np.full((n, k, 6), np.nan)
    for m in range(k):
        hit = labels == m
        cnt = hit.sum(axis=1)
        has = cnt > 0
        first = np.argmax(hit, axis=1)
        last = T - 1 - np.argmax(hit[:, ::-1], axis=1)
        f = np.where(hit, fit, 0.0)
        auc = f.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            cog = (f * times[None, :]).sum(axis=1) / auc
            mg = np.where(hit, gfp, 0.0).sum(axis=1) / cnt
        out[:, m, 0] = np.where(has, times[first], np.nan)
        out[:, m, 1] = np.where(has, times[last], np.nan)
        out[:, m, 2] = cnt * dt
        out[:, m, 3] = auc * dt
        out[:, m, 4] = np.where(has & (auc != 0), cog, np.nan)
        out[:, m, 5] = np.where(has, mg, np.nan)
    return out


def explained_variance(gm, labels, maps):
    """Mean spatial correlation between the data and the assigned maps (Ragu's 'variance explained')."""
    M = unit_maps(maps)
    ok = labels >= 0
    if not ok.any():
        return np.nan
    X = avg_ref(gm[ok])
    X = X / np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-300)
    return float(np.mean(np.sum(X * M[labels[ok]], axis=1)))


def sort_by_onset(maps, gm, f0, f1):
    """Order maps by their mean temporal centre of gravity in the grand means.

    (Ragu orders by mean onset; the centre of gravity is used here because the onset of a
    class is easily dominated by isolated frames in the noise before the first component.)
    """
    labels, fit, _ = fit_maps(gm, maps, f0, f1)
    T = labels.shape[1]
    x = np.arange(T)[None, :]
    cog = []
    for m in range(maps.shape[0]):
        w = np.where(labels == m, np.abs(fit), 0.0)
        tot = w.sum()
        cog.append((w * x).sum() / tot if tot > 0 else np.inf)
    return maps[np.argsort(cog, kind="stable")]


# ---------------------------------------------------------------------------
# Cells of a factor combination
# ---------------------------------------------------------------------------

def cell_erps(Y, term, within, between, include, filters=None):
    """Grand-mean ERPs of the cells of a factor combination (all frames).

    Categorical factors define cells (mean over subjects and conditions); continuous
    factors give mean +/- regression for one standard deviation (as the TANOVA display).
    Returns (erps (n_cells, T, E), labels).
    """
    st = stats.setup_term(list(term), within, between, include, Y, need_perms=False, filters=filters)
    T = Y.shape[2]
    maps, _ = stats.conditional_maps(Y, st, 0, T - 1, False)
    labs = [" | ".join(l) for l in st.cell_labels] or ["All"]
    if st.cont_names:
        cn = "·".join(st.cont_names)
        labs = [f"{l} | {cn}+" if l else f"{cn}+" for l in labs] + [f"{l} | {cn}−" if l else f"{cn}−"
                                                                  for l in labs]
    return maps, [l or "All" for l in labs]


def identify(Y, term, within, between, include, ks, f0, f1, algorithm="kmeans", restarts=20,
             seed=None, progress: ProgressFn = None):
    """Microstate maps for every k in ``ks`` from the cell grand means (frames f0..f1)."""
    rng = np.random.default_rng(seed)
    erps, labels = cell_erps(Y, term, within, between, include)
    X = erps[:, f0:f1 + 1, :].reshape(-1, erps.shape[2])
    X = X[np.isfinite(X).all(axis=1)]
    ks = sorted(set(int(k) for k in ks))
    if algorithm == "aahc":
        _progress(progress, 0.1, "AAHC clustering")
        res = aahc(X, ks)
    else:
        res = {}
        for i, k in enumerate(ks):
            _progress(progress, i / len(ks), f"k-means, {k} maps")
            res[k] = kmeans(X, k, restarts, rng)
    return {k: sort_by_onset(m, erps, f0, f1) for k, m in res.items()}, erps, labels


def cross_validate(Y, term, within, between, include, ks, f0, f1, n_training, runs=50,
                   algorithm="kmeans", restarts=10, smooth=False, b=3, penalty=0.5, seed=None,
                   progress: ProgressFn = None):
    """Cross-validation of the number of maps (Ragu's XValMSNumber).

    In every run the included subjects are split at random into a learning set of
    ``n_training`` subjects and a test set (both containing all groups of the
    categorical between factors of the term). Maps are computed from the learning-set
    grand means; the labels obtained by fitting them to the learning-set grand means are
    applied to the test-set grand means. The fit is the mean spatial correlation between
    the assigned maps and the grand means. Returns dict with "k", "learn" and "test"
    (runs x len(ks)).
    """
    rng = np.random.default_rng(seed)
    ks = sorted(set(int(k) for k in ks))
    inc = np.asarray(include, bool).copy()
    bmap = {f["name"]: f for f in between}
    cat_b = [bmap[t] for t in term if t in bmap and bmap[t]["type"] == dsg.CATEGORICAL]
    for f in [bmap[t] for t in term if t in bmap]:
        inc &= ~np.isnan(np.asarray(f["values"], float))
    idx = np.flatnonzero(inc)
    if n_training < 2 or n_training > idx.size - 2:
        raise ValueError(f"The learning set must contain between 2 and {idx.size - 2} subjects.")
    if cat_b:
        keys = np.column_stack([np.asarray(f["values"], float) for f in cat_b])
        groups = np.unique(keys[idx], axis=0)
    learn = np.full((runs, len(ks)), np.nan)
    test = np.full((runs, len(ks)), np.nan)
    for r in range(runs):
        for _ in range(1000):
            perm = rng.permutation(idx)
            L, Tset = perm[:n_training], perm[n_training:]
            if not cat_b:
                break
            if all(np.unique(keys[s], axis=0).shape[0] == groups.shape[0] for s in (L, Tset)):
                break
        incL = np.zeros_like(inc)
        incL[L] = True
        incT = np.zeros_like(inc)
        incT[Tset] = True
        maps, gmL, _ = identify(Y, term, within, between, incL, ks, f0, f1, algorithm, restarts,
                                seed=int(rng.integers(2 ** 31)))
        gmT, _ = cell_erps(Y, term, within, between, incT)
        for j, k in enumerate(ks):
            labels, _, _ = fit_maps(gmL, maps[k], f0, f1, smooth, b, penalty)
            learn[r, j] = explained_variance(gmL, labels, maps[k])
            test[r, j] = explained_variance(gmT, labels, maps[k])
        _progress(progress, (r + 1) / runs, f"Cross-validation run {r + 1} of {runs}")
    return {"k": np.array(ks), "learn": learn, "test": test}


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def _cell_design(st: stats.TermSetup, within, between):
    """Factor values of every (categorical) cell, for the pure-effect projection across cells."""
    wmap = {f["name"]: f for f in within}
    bmap = {f["name"]: f for f in between}
    n_cells = len(st.cell_labels)
    vals = []
    types = []
    for name in st.term:
        if name in wmap:
            v = np.asarray(wmap[name]["values"], float)[st.cond]
            per_obs = np.broadcast_to(v[None, :], st.cell_index.shape)
            types.append(wmap[name]["type"])
        else:
            v = np.asarray(bmap[name]["values"], float)[st.subj]
            per_obs = np.broadcast_to(v[:, None], st.cell_index.shape)
            types.append(bmap[name]["type"])
        cv = np.zeros(n_cells)
        for c in range(n_cells):
            cv[c] = per_obs[st.cell_index == c][0]
        vals.append(cv)
    return vals, types


def _effect_size(F, U):
    """Size of the pure effect of features F (n_cells, k, 6) projected on U (n_cells, q).

    As Ragu: variance across cells of the effect pattern (sum of squares / (n_cells - 1));
    NaN if a feature is undefined in a cell.
    """
    n = F.shape[0]
    flat = F.reshape(n, -1)
    proj = U @ (U.T @ np.nan_to_num(flat))
    ss = np.sum(proj ** 2, axis=0) / max(n - 1, 1)
    ss[~np.isfinite(flat).all(axis=0)] = np.nan
    return ss.reshape(F.shape[1:])


def _p_values(dist):
    """p of every run: proportion of valid runs with an effect at least as large (Ragu)."""
    n = dist.shape[0]
    out = np.full(dist.shape[1:], np.nan)
    flat = dist.reshape(n, -1)
    o = out.reshape(-1)
    for j in range(flat.shape[1]):
        col = flat[:, j]
        if not np.isfinite(col[0]):
            continue
        valid = col[np.isfinite(col)]
        o[j] = np.sum(valid >= col[0] - 1e-12 * abs(col[0])) / valid.size
    return out


def run_stats(Y, term, within, between, include, maps, f0, f1, times, n_runs, smooth=False, b=3,
              penalty=0.5, progress: ProgressFn = None, filters=None):
    """Randomization test of microstate features for a factor combination.

    Categorical factors: the maps are fitted to the grand means of the cells of the
    term; the effect size of every class and feature is the variance across cells of the
    pure effect (all lower-order effects removed). Continuous between-subject factors:
    leave-one-out (jackknife) pseudo-values of the features are related to the predictor
    as in Ragu (slope sum(X z) / sum(X^2)); the effect size is the squared slope (or the
    variance of the slopes across the cells of the within factors of the term). Null
    distributions use the stored permutations of the factors of the term.
    """
    wmap = {f["name"]: f for f in within}
    bmap = {f["name"]: f for f in between}
    if any(t in wmap and wmap[t]["type"] == dsg.CONTINUOUS for t in term):
        raise ValueError("Microstate statistics for continuous within-subject factors are not supported.")
    cont_b = [t for t in term if t in bmap and bmap[t]["type"] == dsg.CONTINUOUS]
    cat_b = [t for t in term if t in bmap and bmap[t]["type"] == dsg.CATEGORICAL]
    if cont_b and cat_b:
        raise ValueError("Combinations of continuous and categorical between-subject factors are not "
                         "supported in microstate statistics.")
    st = stats.setup_term(list(term), within, between, include, Y, need_perms=True, filters=filters)
    n_avail = stats.n_available_permutations(st)
    if n_runs - 1 > n_avail:
        raise ValueError(f"Only {n_avail} stored permutations are available.")
    YI = Y[np.ix_(st.subj, st.cond)]
    S, C, T, E = YI.shape
    Yf = YI.reshape(S * C, T * E)
    k = maps.shape[0]

    def run_perm(r):
        """Flat source index of every (subject, condition) position for run r (r=0: identity)."""
        if r == 0:
            return np.arange(S * C)
        comb = np.tile(np.arange(C), (S, 1))
        for p in st.w_perms:
            comb = np.take_along_axis(comb, p[r - 1], axis=1)
        sig = np.arange(S)
        for p in st.b_perms:
            sig = sig[p[r - 1]]
        return (sig[:, None] * C + comb[sig]).ravel()

    if not cont_b:
        n_cells = len(st.cell_labels)
        A = np.zeros((n_cells, S * C))
        ci = st.cell_index.ravel()
        for c in range(n_cells):
            m = ci == c
            A[c, m] = 1.0 / m.sum()
        vals, types = _cell_design(st, within, between)
        U = dsg.pure_term_basis(vals, types, n_cells)

        def stat(r):
            src = run_perm(r)
            gm = (A @ Yf[src]).reshape(n_cells, T, E)
            lab, fit, gfp = fit_maps(gm, maps, f0, f1, smooth, b, penalty)
            F = features(lab, fit, gfp, k, times)
            return _effect_size(F, U), F

        cell_labels = [" | ".join(l) for l in st.cell_labels]
    else:
        # jackknife approach for continuous between factors
        w_names = [t for t in term if t in wmap]
        wv = [np.asarray(wmap[n]["values"], float)[st.cond] for n in w_names]
        if w_names:
            w_idx, w_lab, _ = dsg.cell_structure(wv, [dsg.CATEGORICAL] * len(wv), w_names,
                                                 [wmap[n] for n in w_names])
            Uw = dsg.pure_term_basis(wv, [dsg.CATEGORICAL] * len(wv), C)
            n_w = len(w_lab)
            W = np.zeros((n_w, C))
            for c in range(n_w):
                W[c, w_idx == c] = 1.0 / np.sum(w_idx == c)
            cell_vals = [np.array([v[w_idx == c][0] for c in range(n_w)]) for v in wv]
            U = dsg.pure_term_basis(cell_vals, [dsg.CATEGORICAL] * len(wv), n_w)
            cell_labels = [" | ".join(l) for l in w_lab]
        else:
            n_w = 1
            W = np.full((1, C), 1.0 / C)
            U = None
            cell_labels = ["All"]
        z0 = np.ones(S)
        for n in cont_b:
            v = np.asarray(bmap[n]["values"], float)[st.subj]
            z0 = z0 * (v - v.mean()) / (v.std() or 1.0)
        z0 = z0 - z0.mean()

        cache = {}

        def pseudo(src):
            Z = np.einsum("wc,scx->swx", W, Yf[src].reshape(S, C, T * E))      # subject x cell
            tot = Z.sum(axis=0)
            gm_all = (tot / S).reshape(n_w, T, E)
            lab, fit, gfp = fit_maps(gm_all, maps, f0, f1, smooth, b, penalty)
            F_all = features(lab, fit, gfp, k, times)
            X = np.empty((S, n_w, k, 6))
            for s in range(S):
                gm = ((tot - Z[s]) / (S - 1)).reshape(n_w, T, E)
                lab, fit, gfp = fit_maps(gm, maps, f0, f1, smooth, b, penalty)
                X[s] = S * F_all - (S - 1) * features(lab, fit, gfp, k, times)
            return X, F_all

        def stat(r):
            if r == 0 or w_names:
                src = run_perm(r)
                X, F_all = pseudo(src)
                if not w_names:
                    cache["X"] = (X, F_all)
            else:
                X, F_all = cache["X"]
            z = z0
            if r > 0:
                sig = np.arange(S)
                for p in st.b_perms:
                    sig = sig[p[r - 1]]
                z = z0[sig]
            with np.errstate(invalid="ignore", divide="ignore"):
                beta = np.sum(X * z[:, None, None, None], axis=0) / np.sum(X * X, axis=0)   # (n_w, k, 6)
            if U is None:
                es = beta[0] ** 2
            else:
                es = _effect_size(beta, U)
            return es, F_all

    dist = np.full((n_runs, k, 6), np.nan)
    step = max(1, n_runs // 200)
    obs_F = None
    for r in range(n_runs):
        es, F = stat(r)
        dist[r] = es
        if r == 0:
            obs_F = F
        if r % step == 0:
            _progress(progress, (r + 1) / n_runs, f"Randomization run {r + 1} of {n_runs}")
    p = _p_values(dist)
    return {"es": dist[0], "p": p, "es_dist": dist.astype(np.float32), "cell_features": obs_F,
            "cell_labels": cell_labels, "features": list(FEATURES),
            "subjects_used": st.subj, "conditions_used": st.cond}


def bootstrap_ci(Y, term, within, between, include, maps, f0, f1, times, n_boot=1000, level=0.95,
                 smooth=False, b=3, penalty=0.5, seed=None, filters=None, progress: ProgressFn = None):
    """Bootstrap confidence intervals of the microstate features of the cells of a factor combination.

    Subjects are drawn with replacement, separately within every group (combination of the levels
    of the categorical between factors of the term), so the groups keep their sizes; a drawn subject
    contributes all its conditions. In every bootstrap sample the grand means of the cells are
    recomputed, the (fixed) maps are fitted and the features extracted, exactly as for the observed
    data. The interval is the percentile interval of the bootstrap distribution, (1 - level) / 2 and
    1 - (1 - level) / 2, computed over the samples in which the feature is defined (a class that does
    not occur in a cell has no onset, offset, centre of gravity or mean GFP).

    Continuous between factors of the term do not define cells; they are ignored here (the
    intervals then refer to the cells of the other factors, as the features shown for such tests).
    Returns {"lower", "upper", "median", "defined" (fraction of samples), "n_boot", "level",
    "seed", "cell_labels"} with arrays (n_cells, k, 6).
    """
    wmap = {f["name"]: f for f in within}
    bmap = {f["name"]: f for f in between}
    if any(t in wmap and wmap[t]["type"] == dsg.CONTINUOUS for t in term):
        raise ValueError("Confidence intervals for continuous within-subject factors are not supported.")
    cterm = [t for t in term if not (t in bmap and bmap[t]["type"] == dsg.CONTINUOUS)]
    st = stats.setup_term(cterm, within, between, include, Y, need_perms=False, filters=filters)
    YI = Y[np.ix_(st.subj, st.cond)]
    S, C, T, E = YI.shape
    Yf = YI.reshape(S * C, T * E)
    k = maps.shape[0]
    n_cells = len(st.cell_labels)
    A = np.zeros((n_cells, S * C))
    ci = st.cell_index.ravel()
    for c in range(n_cells):
        m = ci == c
        A[c, m] = 1.0 / m.sum()
    # groups: cell index = between cell * (number of within cells) + within cell, and every subject
    # has all within cells, so the between cell (group) of a subject follows from its first entry
    w_cells = len({int(x) for x in st.cell_index[0]})
    groups = st.cell_index[:, 0] // max(w_cells, 1) if st.cell_index.size else np.zeros(S, int)
    strata = [np.flatnonzero(groups == g) for g in np.unique(groups)]
    rng = np.random.default_rng(seed)
    boot = np.full((n_boot, n_cells, k, 6), np.nan)
    step = max(1, n_boot // 200)
    for r in range(n_boot):
        sidx = np.empty(S, int)
        for idx in strata:
            sidx[idx] = rng.choice(idx, size=idx.size, replace=True)
        src = (sidx[:, None] * C + np.arange(C)[None, :]).ravel()
        gm = (A @ Yf[src]).reshape(n_cells, T, E)
        lab, fit, gfp = fit_maps(gm, maps, f0, f1, smooth, b, penalty)
        boot[r] = features(lab, fit, gfp, k, times)
        if r % step == 0:
            _progress(progress, (r + 1) / n_boot, f"Bootstrap sample {r + 1} of {n_boot}")
    alpha = (1.0 - float(level)) / 2.0
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        lower = np.nanquantile(boot, alpha, axis=0)
        upper = np.nanquantile(boot, 1.0 - alpha, axis=0)
        median = np.nanmedian(boot, axis=0)
    defined = np.mean(np.isfinite(boot), axis=0)
    labels = [" | ".join(l) for l in st.cell_labels] or ["All"]
    return {"lower": lower, "upper": upper, "median": median, "defined": defined, "n_boot": int(n_boot),
            "level": float(level), "seed": seed, "cell_labels": [l or "All" for l in labels]}


def write_features_table(path, run: dict, unit: str = "ms"):
    """CSV table of the features of a microstate statistics result: one row per cell, class and
    feature with the value, the bootstrap confidence interval (if computed), the fraction of
    bootstrap samples in which the feature was defined, and the p-value of the effect."""
    import csv
    F = np.asarray(run["cell_features"], float)
    labels = list(run["cell_labels"])
    p = np.asarray(run["p"], float)
    ci = run.get("ci")
    if ci is not None and list(ci["cell_labels"]) != labels:
        ci = None
    units = {0: unit, 1: unit, 2: unit, 3: f"GFP x {unit}", 4: unit, 5: "GFP"}
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        head = ["Effect", "Cell", "Class", "Feature", "Unit", "Value"]
        if ci is not None:
            lv = f"{100 * float(ci['level']):g}%"
            head += [f"CI {lv} lower", f"CI {lv} upper", "Bootstrap median", "Fraction defined"]
        head += ["p (effect)"]
        w.writerow(head)
        term = " x ".join(run.get("term", [])) or "all data"
        for c, lab in enumerate(labels):
            for m in range(F.shape[1]):
                for j, name in enumerate(FEATURES):
                    row = [term, lab, m + 1, name, units[j], _num(F[c, m, j])]
                    if ci is not None:
                        row += [_num(ci["lower"][c, m, j]), _num(ci["upper"][c, m, j]),
                                _num(ci["median"][c, m, j]), _num(ci["defined"][c, m, j])]
                    row += [_num(p[m, j])]
                    w.writerow(row)
        if ci is not None:
            w.writerow([])
            w.writerow([f"Bootstrap: {int(ci['n_boot'])} samples, seed {ci.get('seed')}; percentile intervals; "
                        "subjects resampled within groups; maps fixed"])


def _num(v):
    v = float(v)
    return "" if not np.isfinite(v) else f"{v:.6g}"


# ---------------------------------------------------------------------------
# Text files of maps
# ---------------------------------------------------------------------------

def save_maps_text(path, map_sets: dict, labels):
    """Write maps of several k to a human-readable CSV text file with channel labels."""
    with open(path, "w") as fh:
        fh.write("# Ragu2 microstate maps\n")
        fh.write("# One block per number of maps k; rows = maps (classes), columns = channels.\n")
        for k in sorted(map_sets):
            M = np.asarray(map_sets[k], float)
            fh.write(f"\n# k = {k}\n")
            fh.write("Class," + ",".join(labels) + "\n")
            for i, row in enumerate(M):
                fh.write(f"{i + 1}," + ",".join(f"{v:.8g}" for v in row) + "\n")


def load_maps_text(path):
    """Read maps written by save_maps_text, or a plain numeric matrix (Ragu: rows = maps).

    Returns ({k: maps}, labels or None).
    """
    with open(path, errors="replace") as fh:
        lines = [l.strip() for l in fh]
    sets, labels, cur = {}, None, None
    numeric_rows = []
    for l in lines:
        if not l:
            continue
        if l.startswith("#"):
            mk = re.match(r"#\s*k\s*=\s*(\d+)\s*$", l)
            if mk:
                cur = []
                sets[int(mk.group(1))] = cur
            continue
        parts = [p.strip() for p in l.replace(";", ",").replace("\t", ",").split(",")]
        if parts[0].lower() == "class":
            lab = parts[1:]
            if labels is not None and [x.lower() for x in lab] != [x.lower() for x in labels]:
                raise ValueError("The blocks of the file have different channel labels.")
            labels = lab
            continue
        try:
            vals = [float(p) for p in parts if p != ""]
        except ValueError:
            vals = [float(p) for p in l.split()]
        if cur is not None:
            cur.append(vals[1:] if labels is not None and len(vals) == len(labels) + 1 else vals)
        else:
            numeric_rows.append(vals if len(vals) > 1 else [float(p) for p in l.split()])
    if not sets:
        if not numeric_rows:
            raise ValueError("No maps found in the file.")
        M = np.asarray(numeric_rows, float)
        sets = {M.shape[0]: M}
    out = {}
    for k, rows in sets.items():
        M = np.asarray(rows, float)
        if M.shape[0] != k:
            raise ValueError(f"Block k = {k} contains {M.shape[0]} maps.")
        out[k] = M
    n_ch = {M.shape[1] for M in out.values()}
    if len(n_ch) != 1:
        raise ValueError("The blocks of the file have different numbers of channels.")
    return out, labels
