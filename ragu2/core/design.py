"""Within- and between-subject designs for Ragu2.

A *factor* assigns a value to every condition (within factors) or every
subject (between factors). ``NaN`` excludes the condition / subject from all
tests that involve the factor. Factors are either

* ``categorical``: the values are level codes (any number, typically 1, 2, ...)
* ``continuous``: the values are at least rank scaled predictors.

Each factor carries a set of stored permutations that are used by the
randomization tests:

* within factors: ``permutations`` has shape (n_perm, n_subjects, n_conditions);
  for each permutation and subject, the conditions that are valid for the
  factor are shuffled, invalid (NaN) conditions stay in place.
* between factors: ``permutations`` has shape (n_perm, n_subjects); valid
  subjects are shuffled, invalid ones stay in place.

``perm[k, s, c] = c'`` means that, in permutation ``k``, position ``c`` of
subject ``s`` receives the data of condition ``c'`` (all indices 0-based in
Python, 1-based in the saved .mat file).
"""
from __future__ import annotations

import itertools
from typing import Iterable, Sequence

import numpy as np

N_PERMUTATIONS = 10000

CATEGORICAL = "categorical"
CONTINUOUS = "continuous"


# ---------------------------------------------------------------------------
# Factor construction
# ---------------------------------------------------------------------------

def make_factor(name: str, values: Sequence[float], ftype: str = CATEGORICAL,
                labels: dict | None = None) -> dict:
    """Return a factor dictionary (without permutations)."""
    if ftype not in (CATEGORICAL, CONTINUOUS):
        raise ValueError(f"Unknown factor type '{ftype}'")
    v = np.asarray([np.nan if x is None else float(x) for x in values], dtype=float)
    fac = {"name": str(name), "type": ftype, "values": v,
           "level_values": np.zeros(0), "level_labels": []}
    set_level_labels(fac, labels or {})
    return fac


def factor_levels(fac: dict) -> np.ndarray:
    v = np.asarray(fac["values"], dtype=float)
    return np.unique(v[~np.isnan(v)])


def set_level_labels(fac: dict, labels: dict) -> None:
    """Store level labels for a categorical factor (level value -> text)."""
    if fac.get("type") != CATEGORICAL:
        fac["level_values"] = np.zeros(0)
        fac["level_labels"] = []
        return
    old = level_label_dict(fac)
    old.update({float(k): str(v) for k, v in labels.items()})
    lv = factor_levels(fac)
    fac["level_values"] = lv
    fac["level_labels"] = [old.get(float(x), _default_label(x)) for x in lv]


def level_label_dict(fac: dict) -> dict:
    lv = np.asarray(fac.get("level_values", []), dtype=float).ravel()
    lab = list(fac.get("level_labels", []))
    return {float(a): str(b) for a, b in zip(lv, lab)}


def level_label(fac: dict, value: float) -> str:
    return level_label_dict(fac).get(float(value), _default_label(value))


def _default_label(x: float) -> str:
    x = float(x)
    return str(int(x)) if x == int(x) else f"{x:g}"


def make_permutations(values: np.ndarray, n_subjects: int, within: bool,
                      n_perm: int = N_PERMUTATIONS, seed: int | None = None) -> np.ndarray:
    """Generate the stored permutation set of a factor.

    For within factors, ``values`` are the condition values (length C) and the
    result has shape (n_perm, n_subjects, C). For between factors, ``values``
    are the subject values (length S) and the result has shape (n_perm, S).
    """
    rng = np.random.default_rng(seed)
    values = np.asarray(values, dtype=float)
    valid = np.flatnonzero(~np.isnan(values))
    n = values.size
    dtype = np.uint16 if n < 65000 else np.uint32
    if within:
        base = np.broadcast_to(np.arange(n, dtype=dtype), (n_perm, n_subjects, n)).copy()
        if valid.size > 1:
            sub = np.broadcast_to(valid.astype(dtype), (n_perm, n_subjects, valid.size))
            base[:, :, valid] = rng.permuted(sub, axis=2)
    else:
        base = np.broadcast_to(np.arange(n, dtype=dtype), (n_perm, n)).copy()
        if valid.size > 1:
            sub = np.broadcast_to(valid.astype(dtype), (n_perm, valid.size))
            base[:, valid] = rng.permuted(sub, axis=1)
    return base


PERM_SCHEME = "factor-constrained-v2"


def _strata(other_values, n):
    """Stratum index of each unit from the values of other factors (NaN is its own value)."""
    if not other_values:
        return np.zeros(n, dtype=int)
    keys = np.column_stack([np.where(np.isnan(v), np.inf, v) for v in other_values])
    _, inv = np.unique(keys, axis=0, return_inverse=True)
    return inv.ravel()


def within_permutations(values_all, f: int, n_subjects: int, n_perm: int = N_PERMUTATIONS,
                        seed: int | None = None):
    """Stored permutations of within factor ``f`` that change only this factor.

    In each subject, the levels (distinct values) of the factor are randomly relabelled,
    consistently across the cells of all other within factors: the condition with level a
    (and other factors x) receives the data of the condition with level sigma(a) and the
    same x. All other within factors therefore keep their values, and any combination of
    permutations of several factors (used for interactions) is a product of such level
    relabellings, i.e. reachable from the permutations of the single factors (Ragu's
    'prevent factor crossing').

    If the factor is not fully crossed with the other factors (unequal numbers of
    conditions per level within a cell of the other factors), conditions are shuffled
    within these cells instead. Returns (permutations (n_perm, S, C), scheme text).
    """
    rng = np.random.default_rng(seed)
    v = np.asarray(values_all[f], float)
    C = v.size
    dtype = np.uint16 if C < 65000 else np.uint32
    perms = np.broadcast_to(np.arange(C, dtype=dtype), (n_perm, n_subjects, C)).copy()
    valid = ~np.isnan(v)
    if valid.sum() < 2:
        return perms, "none"
    others = [np.asarray(x, float) for j, x in enumerate(values_all) if j != f]
    strata = _strata(others, C)
    levels = np.unique(v[valid])
    L = levels.size
    cells = {}
    balanced = True
    for x in np.unique(strata[valid]):
        in_x = valid & (strata == x)
        by_level = [np.flatnonzero(in_x & (v == lv)) for lv in levels]
        counts = {len(b) for b in by_level}
        if len(counts) != 1 or 0 in counts:
            balanced = False
        cells[x] = by_level
    if balanced and L > 1:
        sigma = rng.permuted(np.broadcast_to(np.arange(L), (n_perm, n_subjects, L)), axis=2)
        for by_level in cells.values():
            for k in range(len(by_level[0])):
                lut = np.array([b[k] for b in by_level])
                perms[:, :, lut] = lut[sigma].astype(dtype)
        return perms, "level relabelling"
    for by_level in cells.values():
        idx = np.concatenate(by_level)
        if idx.size > 1:
            perms[:, :, idx] = rng.permuted(np.broadcast_to(idx.astype(dtype), (n_perm, n_subjects, idx.size)),
                                            axis=2)
    return perms, "shuffle within cells of the other within factors (not fully crossed)"


def between_permutations(values_all, f: int, n_perm: int = N_PERMUTATIONS, seed: int | None = None,
                         types=None):
    """Stored permutations of between factor ``f`` that change only this factor.

    Subjects are shuffled only among subjects with the same levels of all other
    categorical between factors, so every subject keeps its levels of these factors.
    Continuous between factors (one value per subject) cannot define such groups and
    are not used for stratification. Returns (permutations (n_perm, S), scheme text).
    """
    rng = np.random.default_rng(seed)
    v = np.asarray(values_all[f], float)
    S = v.size
    dtype = np.uint16 if S < 65000 else np.uint32
    perms = np.broadcast_to(np.arange(S, dtype=dtype), (n_perm, S)).copy()
    valid = ~np.isnan(v)
    types = types or [CATEGORICAL] * len(values_all)
    others = [np.asarray(x, float) for j, x in enumerate(values_all) if j != f and types[j] == CATEGORICAL]
    strata = _strata(others, S)
    for x in np.unique(strata[valid]):
        idx = np.flatnonzero(valid & (strata == x))
        if idx.size > 1:
            perms[:, idx] = rng.permuted(np.broadcast_to(idx.astype(dtype), (n_perm, idx.size)), axis=1)
    return perms, ("shuffle within groups of the other categorical between factors" if others
                   else "shuffle of subjects")


def factor_correlations(factors: Sequence[dict]) -> np.ndarray:
    """Matrix of association between factors (first canonical correlation).

    For two continuous factors this is the absolute Pearson correlation; for
    categorical factors the (centred) level-indicator spaces are used. 0 means
    the factors are orthogonal; 1 means that they are confounded.
    """
    n = len(factors)
    R = np.eye(n)
    for i in range(n):
        for j in range(i + 1, n):
            vi = np.asarray(factors[i]["values"], float)
            vj = np.asarray(factors[j]["values"], float)
            ok = ~np.isnan(vi) & ~np.isnan(vj)
            if ok.sum() < 2:
                R[i, j] = R[j, i] = np.nan
                continue
            Xi = _centered_space(vi[ok], factors[i]["type"])
            Xj = _centered_space(vj[ok], factors[j]["type"])
            if Xi.shape[1] == 0 or Xj.shape[1] == 0:
                R[i, j] = R[j, i] = np.nan
                continue
            s = np.linalg.svd(Xi.T @ Xj, compute_uv=False)
            R[i, j] = R[j, i] = float(min(1.0, s.max()))
    return R


def _centered_space(v: np.ndarray, ftype: str) -> np.ndarray:
    if ftype == CONTINUOUS:
        X = (v - v.mean())[:, None]
    else:
        lv = np.unique(v)
        X = (v[:, None] == lv[None, :]).astype(float)
        X = X - X.mean(axis=0)
    return _orth(X)


def _orth(X: np.ndarray, tol: float = 1e-9) -> np.ndarray:
    if X.size == 0:
        return np.zeros((X.shape[0], 0))
    U, s, _ = np.linalg.svd(X, full_matrices=False)
    if s.size == 0:
        return np.zeros((X.shape[0], 0))
    keep = s > tol * max(1.0, s.max())
    return U[:, keep]


# ---------------------------------------------------------------------------
# Terms (factor combinations) and their projectors
# ---------------------------------------------------------------------------

def all_terms(within_names: Sequence[str], between_names: Sequence[str],
              max_order: int | None = None) -> list[tuple[str, ...]]:
    """All non-empty combinations of factors, ordered by interaction order."""
    names = list(within_names) + list(between_names)
    max_order = len(names) if max_order is None else min(max_order, len(names))
    out = []
    for k in range(1, max_order + 1):
        out.extend(itertools.combinations(names, k))
    return out


def term_label(term: Iterable[str]) -> str:
    return " × ".join(term)


def factor_model_matrix(values: np.ndarray, ftype: str) -> np.ndarray:
    """Model matrix that spans constant + factor (indicators or [1, x])."""
    if ftype == CONTINUOUS:
        sd = values.std()
        z = (values - values.mean()) / (sd if sd > 0 else 1.0)
        return np.column_stack([np.ones_like(values), z])
    lv = np.unique(values)
    return (values[:, None] == lv[None, :]).astype(float)


def _khatri_rao(mats: Sequence[np.ndarray], n: int) -> np.ndarray:
    out = np.ones((n, 1))
    for M in mats:
        out = (out[:, :, None] * M[:, None, :]).reshape(n, -1)
    return out


def pure_term_basis(values_list: Sequence[np.ndarray], types: Sequence[str], n: int) -> np.ndarray:
    """Orthonormal basis of the pure term space of a factor combination.

    The space is spanned by the full interaction model of the factors, minus
    everything spanned by lower-order terms (including the constant). For an
    empty combination, the normalized constant vector is returned.
    """
    if len(values_list) == 0:
        return np.ones((n, 1)) / np.sqrt(n)
    mats = [factor_model_matrix(np.asarray(v, float), t) for v, t in zip(values_list, types)]
    X_full = _khatri_rao(mats, n)
    lows = []
    for i in range(len(mats)):
        sub = [m for j, m in enumerate(mats) if j != i]
        lows.append(_khatri_rao(sub, n))
    X_low = np.column_stack(lows)
    Q_low = _orth(X_low)
    R = X_full - Q_low @ (Q_low.T @ X_full)
    return _orth(R, tol=1e-8)


def cell_structure(values_list: Sequence[np.ndarray], types: Sequence[str], names: Sequence[str],
                   factors: Sequence[dict]):
    """Cell assignment of units for display of effect maps.

    Returns (cell_index per unit, list of cell label tuples, weight per unit)
    where categorical factors define cells and continuous factors contribute a
    z-scored weight.
    """
    n = len(values_list[0]) if values_list else 0
    cat_idx = [i for i, t in enumerate(types) if t == CATEGORICAL]
    w = np.ones(n)
    for i, t in enumerate(types):
        if t == CONTINUOUS:
            v = np.asarray(values_list[i], float)
            sd = v.std()
            w = w * ((v - v.mean()) / (sd if sd > 0 else 1.0))
    if cat_idx:
        keys = np.column_stack([np.asarray(values_list[i], float) for i in cat_idx])
        uniq, inv = np.unique(keys, axis=0, return_inverse=True)
        labels = []
        for row in uniq:
            labels.append(tuple(f"{names[i]}={level_label(factors[i], row[k])}"
                                for k, i in enumerate(cat_idx)))
        return inv.ravel(), labels, w
    return np.zeros(n, dtype=int), [tuple()], w


# ---------------------------------------------------------------------------
# Induced permutations
# ---------------------------------------------------------------------------

def induced_permutations(perms: np.ndarray, valid: np.ndarray, included: np.ndarray) -> np.ndarray:
    """Restrict stored permutations to a subset of units (first-return map).

    ``perms``: (..., n) with perms[..., i] = source unit of position i. For a position in
    ``included`` whose source is not included, the cycle of the permutation is followed
    until an included unit is reached. The result is a permutation of the included units
    (in local indices 0..len(included)-1) that keeps every structure the stored
    permutation respects (e.g. it never moves data across cells of other factors). If
    the included units are closed under the permutation, it is simply the permutation
    itself. ``valid`` is kept for backward compatibility.
    """
    perms = np.asarray(perms).astype(np.int64)
    n = perms.shape[-1]
    included = np.asarray(included, dtype=int)
    inset = np.zeros(n, bool)
    inset[included] = True
    lut = np.full(n, -1, dtype=np.int64)
    lut[included] = np.arange(included.size)
    lead = perms.shape[:-1]
    src = np.take(perms, included, axis=-1)
    for _ in range(n):
        out = ~inset[src]
        if not out.any():
            break
        nxt = np.take_along_axis(perms, src, axis=-1)
        src = np.where(out, nxt, src)
    return lut[src].reshape(*lead, included.size)


# ---------------------------------------------------------------------------
# Filters: restrict an analysis to some levels of factors that are not modelled
# ---------------------------------------------------------------------------

def normalize_filters(filters) -> list:
    """Filters as a list of {"factor": name, "levels": [values]} (sorted, empty entries dropped).

    Accepts that list form (also as loaded from a project file) or a dict {name: levels}.
    """
    if filters is None:
        return []
    if isinstance(filters, dict):
        if "factor" in filters:
            filters = [filters]
        else:
            filters = [{"factor": k, "levels": v} for k, v in filters.items()]
    out = []
    for f in filters:
        if not isinstance(f, dict) or not f.get("factor"):
            continue
        lv = np.atleast_1d(np.asarray(f.get("levels", []), float)).ravel()
        out.append({"factor": str(f["factor"]), "levels": sorted(float(x) for x in np.unique(lv))})
    out.sort(key=lambda f: f["factor"])
    return out


def filter_masks(within: Sequence[dict], between: Sequence[dict], filters, n_subjects: int,
                 n_conditions: int):
    """(condition mask (C,), subject mask (S,)) of the data kept by ``filters``."""
    cmask = np.ones(n_conditions, bool)
    smask = np.ones(n_subjects, bool)
    wmap = {f["name"]: f for f in within}
    bmap = {f["name"]: f for f in between}
    for flt in normalize_filters(filters):
        name, lv = flt["factor"], np.asarray(flt["levels"], float)
        if name in wmap:
            cmask &= np.isin(np.asarray(wmap[name]["values"], float), lv)
        elif name in bmap:
            smask &= np.isin(np.asarray(bmap[name]["values"], float), lv)
        else:
            raise ValueError(f"Filter on unknown factor {name}.")
    return cmask, smask


def combine_filters(a, b) -> list:
    """Filters that keep only the data kept by both ``a`` and ``b``."""
    out = {f["factor"]: set(f["levels"]) for f in normalize_filters(a)}
    for f in normalize_filters(b):
        out[f["factor"]] = out[f["factor"]] & set(f["levels"]) if f["factor"] in out else set(f["levels"])
    return normalize_filters([{"factor": k, "levels": sorted(v)} for k, v in out.items()])


def filter_label(filters, factors: Sequence[dict] = ()) -> str:
    """'Day=1, 2; Group=ctrl' (level labels taken from ``factors`` where available)."""
    fmap = {f["name"]: f for f in factors}
    parts = []
    for flt in normalize_filters(filters):
        f = fmap.get(flt["factor"])
        lv = [level_label(f, v) if f is not None else _default_label(v) for v in flt["levels"]]
        parts.append(f"{flt['factor']}=" + ", ".join(lv))
    return "; ".join(parts)
