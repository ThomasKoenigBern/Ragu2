"""Factor headers of result graphs.

Cell labels have the form 'F1=a | F2=b' (and 'Age+' / 'Age−' for the sign of a continuous
predictor). Instead of repeating 'Factor=level' at every panel or bar, the helpers here print
the level values at the panels / bars and the factor name once, as a row or column header.
"""
from __future__ import annotations

import matplotlib.transforms as mtrans
from matplotlib.lines import Line2D

PM = "±"


def parse_label(label: str) -> list:
    """'F1=a | Age+' -> [('F1', 'a'), ('±Age', '+')]; parts without a factor -> ('', part)."""
    out = []
    for part in [x.strip() for x in str(label).split(" | ")]:
        if "=" in part:
            name, lvl = part.split("=", 1)
            out.append((name.strip(), lvl.strip()))
        elif part.endswith(("+", "−")) and len(part) > 1:
            out.append((PM + part[:-1], part[-1]))
        else:
            out.append(("", part))
    return out


def factor_name(name: str) -> str:
    """Display name of a factor (continuous predictors without the ± marker)."""
    return name[1:] if name.startswith(PM) else name


def structure(labels):
    """(factor names, {name: levels}, [dict per label]) or None if the labels differ in structure."""
    parsed = [parse_label(l) for l in labels]
    if not parsed:
        return None
    names = [a for a, _ in parsed[0]]
    if any([a for a, _ in q] != names for q in parsed) or len(set(names)) != len(names):
        return None
    levels = {n: [] for n in names}
    for q in parsed:
        for a, b in q:
            if b not in levels[a]:
                levels[a].append(b)
    return names, levels, [dict(q) for q in parsed]


def level_text(dims, key) -> str:
    """Level values of a key, for places where no header is possible (e.g. a legend)."""
    return ", ".join(str(l) for l in key)


def _pts(fig, x=0.0, y=0.0):
    return mtrans.ScaledTranslation(x / 72.0, y / 72.0, fig.dpi_scale_trans)


def grid_headers(fig, axes: dict, row_dims, row_keys, col_dims, col_keys, fontsize=8,
                 top_pad=2.0, left_pad=4.0):
    """Hierarchical row and column headers of a grid of panels.

    ``axes``: {(row, col): Axes}; ``row_dims`` / ``col_dims``: factor names varying across
    rows / columns (outermost first); ``row_keys`` / ``col_keys``: level tuples per row / column.
    The column headers are printed above the top panels (one line per factor, the factor name at
    the left, every level centred over the columns it spans); the row headers left of the
    leftmost panels (one column per factor, the factor name on top). ``top_pad`` / ``left_pad``
    (points) leave room for panel titles / tick labels.

    Positions are taken from the panels' grid slots (not from their aspect-adjusted boxes,
    which change after every draw), so redrawing gives identical headers. Returns the
    created artists; a caller that redraws the panels without clearing the figure must
    remove them.
    """
    arts = []
    if not axes:
        return arts
    line = fontsize * 1.6
    pos = {rc: ax.get_position(original=True) for rc, ax in axes.items()}
    ncol = len(col_keys)
    nrow = len(row_keys)
    col_x = {}
    for c in range(ncol):
        b = [pos[(r, cc)] for (r, cc) in pos if cc == c]
        if b:
            col_x[c] = (min(x.x0 for x in b), max(x.x1 for x in b))
    row_y = {}
    for r in range(nrow):
        b = [pos[(rr, c)] for (rr, c) in pos if rr == r]
        if b:
            row_y[r] = (min(x.y0 for x in b), max(x.y1 for x in b))
    top = max(p.y1 for p in pos.values())
    left = min(p.x0 for p in pos.values())
    ncl = len(col_dims)
    # ---- column headers: outermost factor on the top line
    for i, d in enumerate(col_dims):
        y_off = top_pad + (ncl - 1 - i) * line
        tr = fig.transFigure + _pts(fig, 0, y_off)
        if d:
            arts.append(fig.text(left, top, factor_name(d), transform=fig.transFigure + _pts(fig, -left_pad, y_off),
                                 ha="right", va="bottom", fontsize=fontsize, fontweight="bold"))
        c = 0
        while c < ncol:
            c1 = c
            while c1 + 1 < ncol and col_keys[c1 + 1][:i + 1] == col_keys[c][:i + 1]:
                c1 += 1
            if c in col_x and c1 in col_x:
                x0, x1 = col_x[c][0], col_x[c1][1]
                arts.append(fig.text((x0 + x1) / 2, top, str(col_keys[c][i]), transform=tr, ha="center",
                                     va="bottom", fontsize=fontsize))
                if i < ncl - 1:          # bracket under an outer level spanning several columns
                    w = (x1 - x0) * 0.03
                    arts.append(fig.add_artist(Line2D([x0 + w, x1 - w], [top, top], transform=fig.transFigure
                                          + _pts(fig, 0, y_off - 1.5), color="0.5", lw=0.7)))
            c = c1 + 1
    # ---- row headers: one column of levels per factor, the factor name (vertical, centred on
    #      the grid) left of it; outermost factor leftmost
    nrl = len(row_dims)
    bottom = min(p.y0 for p in pos.values())
    for i, d in enumerate(row_dims):
        x_off = -(left_pad + (nrl - 1 - i) * 2 * line)
        tr = fig.transFigure + _pts(fig, x_off, 0)
        if d:
            arts.append(fig.text(left, (bottom + top) / 2, factor_name(d),
                                 transform=fig.transFigure + _pts(fig, x_off - line, 0), ha="right",
                                 va="center", fontsize=fontsize, fontweight="bold", rotation=90))
        r = 0
        while r < nrow:
            r1 = r
            while r1 + 1 < nrow and row_keys[r1 + 1][:i + 1] == row_keys[r][:i + 1]:
                r1 += 1
            if r in row_y and r1 in row_y:
                y0, y1 = row_y[r1][0], row_y[r][1]
                arts.append(fig.text(left, (y0 + y1) / 2, str(row_keys[r][i]), transform=tr, ha="right",
                                     va="center", fontsize=fontsize, rotation=90))
            r = r1 + 1
    return arts


def header_space(fig, n_lines, fontsize=8, pad=2.0) -> float:
    """Figure fraction (vertical) needed by ``n_lines`` header lines."""
    h = fig.get_size_inches()[1] * 72.0
    return (pad + n_lines * fontsize * 1.6 + 2) / max(h, 1.0)


def header_space_x(fig, n_lines, fontsize=8, pad=4.0) -> float:
    """Figure fraction (horizontal) needed by the headers of ``n_lines`` row factors."""
    w = fig.get_size_inches()[0] * 72.0
    return (pad + 2 * n_lines * fontsize * 1.6 + 2) / max(w, 1.0)


def axis_headers(ax, dims, keys, xs, fontsize=7, pad=3.0):
    """Hierarchical x-axis labels of a bar graph.

    ``dims``: factor names (outermost first); ``keys``: level tuple per x position; ``xs``: the
    x positions. The innermost levels become the tick labels, outer levels are printed on
    further lines below, centred under the positions they span; factor names stand left of
    their line.
    """
    fig = ax.figure
    ax.set_xticks(list(xs))
    if not dims:
        ax.set_xticklabels([""] * len(xs))
        return
    ax.set_xticklabels([str(k[-1]) for k in keys], fontsize=fontsize)
    ax.tick_params(axis="x", pad=pad)
    tick = ax.xaxis.get_major_ticks()[0].tick1line.get_markersize() if xs else 3.5
    line = fontsize * 1.75
    nd = len(dims)
    tr_lab = mtrans.blended_transform_factory(ax.transAxes, ax.transAxes)
    for depth in range(nd):                # depth 0: the tick labels (innermost factor)
        i = nd - 1 - depth
        y_off = -(tick + pad) - depth * line
        if dims[i]:
            ax.text(0, 0, factor_name(dims[i]), transform=tr_lab + _pts(fig, -6, y_off),
                    ha="right", va="top", fontsize=fontsize, fontweight="bold")
        if depth == 0:
            continue
        tr = mtrans.blended_transform_factory(ax.transData, ax.transAxes) + _pts(fig, 0, y_off)
        j = 0
        while j < len(keys):
            j1 = j
            while j1 + 1 < len(keys) and keys[j1 + 1][:i + 1] == keys[j][:i + 1]:
                j1 += 1
            ax.text((xs[j] + xs[j1]) / 2, 0, str(keys[j][i]), transform=tr, ha="center", va="top",
                    fontsize=fontsize)
            if j1 > j:                     # bracket over the positions an outer level spans
                ax.plot([xs[j] - 0.3, xs[j1] + 0.3], [0, 0], color="0.5", lw=0.7, clip_on=False,
                        transform=mtrans.blended_transform_factory(ax.transData, ax.transAxes)
                        + _pts(fig, 0, y_off + 1.0))
            j = j1 + 1
    return nd


def header_grid(fig, spec, nr, nc, n_col_lines, n_row_lines, fontsize=8, top_pad=2.0, left_pad=4.0,
                **kw):
    """Subgrid of ``spec`` (a SubplotSpec or GridSpec cell) with room for the headers.

    Returns a GridSpec of nr x nc panels; the space for the headers is taken from the top and
    left of ``spec``.
    """
    bb = spec.get_position(fig)
    need_y = header_space(fig, n_col_lines, fontsize, top_pad) if n_col_lines else 0.0
    need_x = header_space_x(fig, n_row_lines, fontsize, left_pad) if n_row_lines else 0.0
    fy = min(need_y / max(bb.height, 1e-6), 0.4)
    fx = min(need_x / max(bb.width, 1e-6), 0.4)
    outer = spec.subgridspec(2, 2, height_ratios=[fy, 1 - fy] if fy > 0 else [1e-6, 1],
                             width_ratios=[fx, 1 - fx] if fx > 0 else [1e-6, 1], hspace=0, wspace=0)
    return outer[1, 1].subgridspec(nr, nc, **kw)


def dims_keys(labels):
    """Factor names and level tuples of cell labels; labels without factor structure give one
    unnamed dimension, a single unnamed cell ('All', a condition name) none at all."""
    labels = list(labels)
    st = structure(labels)
    if st is None:
        return [""], [(l,) for l in labels]
    names, _, parsed = st
    if len(labels) == 1 and names == [""]:
        return [], [()]
    return names, [tuple(p[n] for n in names) for p in parsed]
