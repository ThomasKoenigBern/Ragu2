"""Topographic map display (dspCMap equivalent) for matplotlib axes."""
from __future__ import annotations

import warnings

import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from .montage import projected_positions


def bluered(m: int = 64) -> LinearSegmentedColormap:
    """Ragu's blue-white-red colormap."""
    n = m // 2
    o = m - 2 * n
    r = np.r_[np.arange(n) / n, np.ones(o), np.ones(n)]
    g = np.r_[np.arange(n) / n, np.ones(o), np.arange(n - 1, -1, -1) / n]
    b = np.r_[np.ones(n), np.ones(o), np.arange(n - 1, -1, -1) / n]
    return LinearSegmentedColormap.from_list("bluered", np.column_stack([r, g, b]), N=m)


BLUERED = bluered(64)

_cache: dict = {}


def _interp_matrix(px, py, gx, gy):
    """Biharmonic spline (Matlab griddata 'v4') interpolation matrix."""
    key = (px.tobytes(), py.tobytes(), gx.shape)
    if key in _cache:
        return _cache[key]
    pts = px + 1j * py
    d = np.abs(pts[:, None] - pts[None, :])
    with np.errstate(divide="ignore", invalid="ignore"):
        G = d ** 2 * (np.log(d) - 1)
    G[d == 0] = 0
    Ginv = np.linalg.pinv(G)
    gp = (gx + 1j * gy).ravel()
    dg = np.abs(gp[:, None] - pts[None, :])
    with np.errstate(divide="ignore", invalid="ignore"):
        Gg = dg ** 2 * (np.log(dg) - 1)
    Gg[dg == 0] = 0
    M = Gg @ Ginv
    if len(_cache) > 20:
        _cache.clear()
    _cache[key] = M
    return M


def interpolate(values, xyz, n_grid: int = 48):
    ok = np.isfinite(xyz).all(axis=1)
    px, py = projected_positions(xyz[ok])
    rmax = np.sqrt(px * px + py * py).max() * 1.02
    ga = np.linspace(-rmax, rmax, n_grid)
    gx, gy = np.meshgrid(ga, ga)
    M = _interp_matrix(px, py, gx, gy)
    z = (M @ np.asarray(values, float)[ok]).reshape(gx.shape)
    z[np.sqrt(gx ** 2 + gy ** 2) > rmax] = np.nan
    return gx, gy, z, px, py, rmax


def draw_map(ax, values, montage, scale: float | None = None, show_electrodes: bool = False,
             n_grid: int = 48, title: str | None = None, contours: bool = True, fontsize=8,
             step: float | None = None):
    """Draw an interpolated map on ``ax``.

    ``scale``: absolute colour limit (default: maximum of the map). ``step``: fixed
    distance between contour lines (e.g. 1 for t-maps); the colours then change at the
    same steps and values beyond +/- scale keep the extreme colour, while contour lines
    continue at the same step over the whole range of the map.
    """
    ax.cla()
    ax.set_aspect("equal")
    ax.axis("off")
    if montage is None or values is None:
        ax.text(0.5, 0.5, "No montage", ha="center", va="center", transform=ax.transAxes, fontsize=fontsize)
        return
    xyz = np.asarray(montage["xyz"], float)
    values = np.asarray(values, float).ravel()
    if values.size != xyz.shape[0]:
        ax.text(0.5, 0.5, "Montage does not\nmatch the data", ha="center", va="center",
                transform=ax.transAxes, fontsize=fontsize)
        return
    gx, gy, z, px, py, rmax = interpolate(values, xyz, n_grid)
    mx = scale if scale and scale > 0 else np.nanmax(np.abs(z))
    if not np.isfinite(mx) or mx == 0:
        mx = 1.0
    if step:
        n = int(np.ceil(mx / step))
        levels = np.arange(-n, n + 1) * step
        if levels.size < 3:
            levels = np.array([-step, 0.0, step])
        zc = np.clip(z, levels[0], levels[-1])
        ax.contourf(gx, gy, zc, levels=levels, cmap=BLUERED, extend="both")
        if contours:
            zmax = np.nanmax(np.abs(z)) if np.isfinite(z).any() else 0
            m = max(1, int(np.ceil(zmax / step)))
            lines = np.arange(-m, m + 1) * step
            lines = lines[lines != 0] if lines.size > 1 else lines
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ax.contour(gx, gy, z, levels=lines, colors="k", linewidths=0.3)
                ax.contour(gx, gy, z, levels=[0.0], colors="k", linewidths=0.6)
    else:
        levels = np.linspace(-mx, mx, 17)
        zc = np.clip(z, -mx, mx)
        ax.contourf(gx, gy, zc, levels=levels, cmap=BLUERED, extend="both")
        if contours:
            ax.contour(gx, gy, zc, levels=levels, colors="k", linewidths=0.3)
    t = np.linspace(0, 2 * np.pi, 100)
    ax.plot(rmax * np.cos(t), rmax * np.sin(t), "k-", lw=0.8)
    ax.plot([-0.08 * rmax, 0, 0.08 * rmax], [rmax, 1.08 * rmax, rmax], "k-", lw=0.8)
    if show_electrodes:
        ax.plot(px, py, "k.", ms=2)
    ax.set_xlim(-1.1 * rmax, 1.1 * rmax)
    ax.set_ylim(-1.1 * rmax, 1.15 * rmax)
    if title:
        ax.set_title(title, fontsize=fontsize)
