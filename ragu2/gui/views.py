"""Result panel views: data viewer, TANOVA / GFP results, TCT, explained variance, overall stats."""
from __future__ import annotations

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import design as dsg
from ..core import stats
from . import headers as hdr
from ..core.topomap import draw_map
from .common import MplCanvas, canvas_with_toolbar, grid_shape, p_is, pfmt

COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2", "#17becf",
          "#7f7f7f", "#bcbd22"]


def _remove_artists(arts):
    for art in arts:
        try:
            art.remove()
        except (ValueError, NotImplementedError, AttributeError):
            pass  # artist already gone (e.g. after the axes were cleared)


def _nearest(times, t):
    return int(np.argmin(np.abs(np.asarray(times, float) - t)))


def cell_layout(labels, within_names, between_names, transpose=False, info=False):
    """Arrange the cells of an effect in a grid.

    Cell labels look like 'G=ctrl | W1=a | W2=b' (categorical factors) and may end in a
    continuous part such as 'Age+' / 'Age\u2212'. Between-subject factors vary across rows,
    within-subject factors (and the sign of continuous predictors) across columns. With
    factors of only one kind, the first one varies across rows. Returns
    (row_titles, col_titles, {cell index: (row, col)}); with ``info`` also a dict with the
    factor names varying across rows / columns ("rows", "cols") and the level tuples of every
    row / column ("rk", "ck"), for factor headers (see headers.grid_headers).
    """
    dims, parsed = [], []
    for lab in labels:
        cell = {}
        for part in [x.strip() for x in lab.split(" | ")]:
            if "=" in part:
                name, lvl = part.split("=", 1)
            elif part.endswith(("+", "\u2212")):
                name, lvl = "\u00b1" + part[:-1], part[-1]
            else:
                name, lvl = "", part
            cell[name] = lvl
            if name not in [d[0] for d in dims]:
                dims.append((name, []))
            levels = dict(dims)[name]
            if lvl not in levels:
                levels.append(lvl)
        parsed.append(cell)
    names = [d[0] for d in dims]
    rows = [n for n in names if n in between_names]
    cols = [n for n in names if n not in between_names]
    if not rows and len(cols) >= 2:
        rows, cols = cols[:1], cols[1:]
    elif not cols and len(rows) >= 2:
        rows, cols = rows[:-1], rows[-1:]
    if transpose:
        rows, cols = cols, rows
    lv = dict(dims)

    def keys(dimnames):
        out = [()]
        for d in dimnames:
            out = [k + (l,) for k in out for l in lv[d]]
        return out

    rk, ck = keys(rows), keys(cols)

    def title(dimnames, key):
        return "\n".join((f"{d}={l}" if d and not d.startswith("\u00b1") else (d[1:] + l if d else l))
                         for d, l in zip(dimnames, key))

    pos = {}
    for i, cell in enumerate(parsed):
        r = rk.index(tuple(cell[d] for d in rows))
        c = ck.index(tuple(cell[d] for d in cols))
        pos[i] = (r, c)
    if info:
        return ([title(rows, k) for k in rk], [title(cols, k) for k in ck], pos,
                {"rows": rows, "cols": cols, "rk": rk, "ck": ck})
    return [title(rows, k) for k in rk], [title(cols, k) for k in ck], pos


class Yoke(QtCore.QObject):
    """Couples the selected latency / interval and display options of all open views."""
    timeChanged = QtCore.Signal(float, float, object)
    optionChanged = QtCore.Signal(str, object, object)

    def __init__(self):
        super().__init__()
        self.time = None
        self.options = {}

    def set_time(self, t0, t1, source=None):
        self.time = (float(t0), float(t1))
        self.timeChanged.emit(float(t0), float(t1), source)

    def set_option(self, name, value, source=None):
        self.options[name] = value
        self.optionChanged.emit(name, value, source)


class BaseView(QtWidgets.QWidget):
    """Base of all result-panel views. Views exchange the selected time and options via a Yoke."""
    kind = "view"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(parent)
        self.prj = prj
        self.nid = nid
        self.yoke = yoke
        self._applying = False

    # ---- yoking
    def _yoke_connect(self):
        """Call at the end of a subclass constructor."""
        if self.yoke is None:
            return
        self.yoke.timeChanged.connect(self._on_yoke_time)
        self.yoke.optionChanged.connect(self._on_yoke_option)
        self._applying = True
        try:
            for k, v in list(self.yoke.options.items()):
                self.apply_option(k, v)
            if self.yoke.time is not None:
                self.apply_time(*self.yoke.time)
        finally:
            self._applying = False

    def _on_yoke_time(self, t0, t1, source):
        if source is self:
            return
        self._applying = True
        try:
            self.apply_time(t0, t1)
        except RuntimeError:
            pass
        finally:
            self._applying = False

    def _on_yoke_option(self, name, value, source):
        if source is self:
            return
        self._applying = True
        try:
            self.apply_option(name, value)
        except RuntimeError:
            pass
        finally:
            self._applying = False

    def emit_time(self, t0, t1):
        if self.yoke is not None and not self._applying:
            self.yoke.set_time(t0, t1, self)

    def emit_option(self, name, value):
        if self.yoke is not None and not self._applying:
            self.yoke.set_option(name, value, self)

    def apply_time(self, t0, t1):
        """Show the latency (t0 == t1) or interval selected in another view."""

    def apply_option(self, name, value):
        """Apply a display option changed in another view."""

    @staticmethod
    def _set_checked(cb, value):
        cb.blockSignals(True)
        cb.setChecked(bool(value))
        cb.blockSignals(False)

    # ---- generic click / drag selection of a time interval
    def _install_picker(self, canvas, axes_fn, times_fn, on_select, on_double=None):
        state = {"i": None, "ax": None}

        def toolbar_busy():
            tb = getattr(canvas, "toolbar", None)
            return tb is not None and bool(getattr(tb, "mode", ""))

        def press(ev):
            if ev.inaxes is None or ev.inaxes not in axes_fn() or ev.xdata is None or toolbar_busy():
                return
            if ev.dblclick and on_double is not None:
                state["i"] = None
                on_double(_nearest(times_fn(), ev.xdata), ev.inaxes)
                return
            state["i"], state["ax"] = _nearest(times_fn(), ev.xdata), ev.inaxes

        def release(ev):
            if state["i"] is None:
                return
            i0, ax = state["i"], state["ax"]
            state["i"] = None
            i1 = _nearest(times_fn(), ev.xdata) if ev.xdata is not None and ev.inaxes is ax else i0
            on_select(min(i0, i1), max(i0, i1), ax)

        canvas.mpl_connect("button_press_event", press)
        canvas.mpl_connect("button_release_event", release)


def _time_label(prj, nid):
    return prj.dataset(nid)["unit"]


# ---------------------------------------------------------------------------
class DataViewer(BaseView):
    """Ragu's data viewer: table of datasets, mean curves of the selection, map at a latency."""
    kind = "data"

    design_cells = False      # DesignViewer: table of the cells of the design instead of the datasets

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        node = self.node = prj.node(nid)
        self.is_test = node.is_test
        self.data = prj.test_input(nid)
        self.ds = prj.dataset(nid)
        self.times = prj.times(nid)
        self.unit = self.ds["unit"]
        self.is_gfp = node.kind == "gfp_test"
        S, C, T, E = self.data.shape
        lay = QtWidgets.QHBoxLayout(self)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        lay.addWidget(split)
        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        if self.is_test:
            row = QtWidgets.QHBoxLayout()
            row.addWidget(QtWidgets.QLabel("Show:"))
            self.what = QtWidgets.QComboBox()
            first = node.parent and prj.node(node.parent).is_data
            self.what.addItems([
                "Input of this test (" + ("data of the parent node" + (", normalized" if node.params.get("normalize")
                                                                     else "") if first
                                          else "residual of the previous test") +
                (", GFP" if self.is_gfp else "") + ")",
                "Residual after this test (input of the next test)",
                "Removed effect model (input − residual)"])
            self.what.currentIndexChanged.connect(self._what_changed)
            row.addWidget(self.what, 1)
            ll.addLayout(row)
            note = QtWidgets.QLabel("<small>Means across all cells of an effect stay unchanged; "
                                    "select single cells.</small>")
            note.setToolTip("Removing an effect does not change the mean across all its cells: select single "
                            "conditions or groups to see the difference.")
            note.setWordWrap(False)
            note.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            ll.addWidget(note)
        else:
            self.what = None
        if self.design_cells:
            self._build_design_table(ll)
        else:
            ll.addWidget(QtWidgets.QLabel("Select datasets to show (mean of the selection):"))
            self.table = QtWidgets.QTableWidget(S, C)
            self.table.setHorizontalHeaderLabels(self.ds["conditions"])
            self.table.setVerticalHeaderLabels(self.ds["subjects"])
            self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            inc = np.asarray(self.ds["include"], bool)
            for s in range(S):
                for c in range(C):
                    fn = self.ds["filenames"][s][c] if self.ds["filenames"] else ""
                    ok = np.isfinite(self.data[s, c]).all()
                    it = QtWidgets.QTableWidgetItem("\u2713" if ok else "missing")
                    if fn:
                        it.setToolTip(fn)
                    if not inc[s]:
                        it.setForeground(QtCore.Qt.gray)
                        it.setToolTip("Excluded subject")
                    self.table.setItem(s, c, it)
        self.table.resizeColumnsToContents()
        self.table.itemSelectionChanged.connect(self._sel_changed)
        ll.addWidget(self.table)
        split.addWidget(left)

        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        bar = QtWidgets.QHBoxLayout()
        for txt, f in (("+", 1 / 1.5), ("−", 1.5)):
            b = QtWidgets.QPushButton(txt)
            b.setFixedWidth(36)
            b.clicked.connect(lambda _=False, f=f: self._scale(f))
            bar.addWidget(b)
        self.info = QtWidgets.QLabel("Click on the curves to show the map, drag to average an interval.")
        bar.addWidget(self.info, 1)
        rl.addLayout(bar)
        w, self.canvas = canvas_with_toolbar(right, (7, 6))
        rl.addWidget(w)
        split.addWidget(right)
        split.setSizes([420, 800])
        fig = self.canvas.figure
        gs = fig.add_gridspec(2, 1, height_ratios=[2.2, 1], hspace=0.3, left=0.1, right=0.95, top=0.94, bottom=0.07)
        self.ax = fig.add_subplot(gs[0])
        self.axm = fig.add_subplot(gs[1])
        self.maxv = float(np.nanmax(np.abs(self.data))) if np.isfinite(self.data).any() else 1.0
        self.sel = (0, 0)
        self.mean = None
        self._install_picker(self.canvas, lambda: [self.ax], lambda: self.times, self._picked)
        # default: first condition across all subjects (design: the first cell)
        r0, r1 = (self.hrows, self.hrows) if self.design_cells else (0, S - 1)
        self.table.setRangeSelected(QtWidgets.QTableWidgetSelectionRange(r0, 0, r1, 0), True)
        self._yoke_connect()

    def _build_design_table(self, ll):
        """Cells of the design: groups (combinations of the categorical between factors) in rows,
        conditions cells (combinations of the within factors) in columns."""
        ds = self.ds
        cat_b = [f["name"] for f in ds["between"] if f["type"] == dsg.CATEGORICAL]
        w = [f["name"] for f in ds["within"] if f["type"] == dsg.CATEGORICAL]
        self.groups, glab, self.cells, clab = self.prj.tct_strata(self.nid, cat_b, w)
        skipped = [f["name"] for f in ds["within"] + ds["between"] if f["type"] != dsg.CATEGORICAL]
        txt = "Select cells of the design to show (mean across the subjects of every selected cell, averaged " \
              "over the selected cells):"
        lab = QtWidgets.QLabel(txt)
        lab.setWordWrap(True)
        ll.addWidget(lab)
        if skipped:
            ll.addWidget(QtWidgets.QLabel("<small>Continuous factors (" + ", ".join(skipped)
                                          + ") do not define cells.</small>"))
        # header rows: one per within factor (factor name in the row header, level labels in the columns,
        # merged across the columns that share the level and the levels of the factors above)
        parts = [[p.split("=", 1) for p in c.split(" | ")] for c in clab] if w else [[("Conditions", c)] for c in clab]
        fnames = [p[0] for p in parts[0]]
        self.hrows = H = len(fnames)
        self.table = QtWidgets.QTableWidget(H + len(self.groups), len(self.cells))
        self.table.horizontalHeader().hide()
        self.table.setVerticalHeaderLabels(fnames + [g.replace(" | ", "\n") for g in glab])
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        hbg = self.palette().color(QtGui.QPalette.Button)
        for h in range(H):
            c = 0
            while c < len(self.cells):
                c1 = c
                key = [p[1] for p in parts[c][:h + 1]]
                while c1 + 1 < len(self.cells) and [p[1] for p in parts[c1 + 1][:h + 1]] == key:
                    c1 += 1
                it = QtWidgets.QTableWidgetItem(key[-1])
                it.setFlags(QtCore.Qt.ItemIsEnabled)
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                it.setBackground(hbg)
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setToolTip("Click to select all cells below")
                self.table.setItem(h, c, it)
                if c1 > c:
                    self.table.setSpan(h, c, 1, c1 - c + 1)
                c = c1 + 1
        self.table.cellClicked.connect(self._header_clicked)
        for g, members in enumerate(self.groups):
            for c, conds in enumerate(self.cells):
                ok = np.isfinite(self.data[np.ix_(members, conds)]).all(axis=(2, 3))
                n = int(ok.any(axis=1).sum())
                it = QtWidgets.QTableWidgetItem(f"n = {n}")
                it.setToolTip(f"{n} subjects, conditions: " + ", ".join(ds["conditions"][i] for i in conds))
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                self.table.setItem(H + g, c, it)
        self.table.resizeRowsToContents()

    def _header_clicked(self, r, c):
        """Click on a level in a header row: select the cells of the design below it."""
        if r >= self.hrows:
            return
        span = self.table.columnSpan(r, c)
        self.table.clearSelection()
        self.table.setRangeSelected(QtWidgets.QTableWidgetSelectionRange(
            self.hrows, c, self.table.rowCount() - 1, c + span - 1), True)

    def _cell_mean(self, g, c):
        import warnings
        X = self.data[np.ix_(self.groups[g], self.cells[c])]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            m = np.nanmean(np.nanmean(X, axis=1), axis=0)
        return m if np.isfinite(m).all() else None

    def _what_changed(self, idx):
        if idx == 0:
            self.data = self.prj.test_input(self.nid)
        elif idx == 1:
            self.data = self.prj.residual(self.nid)
        else:
            self.data = self.prj.test_input(self.nid) - self.prj.residual(self.nid)
        self.maxv = float(np.nanmax(np.abs(self.data))) if np.isfinite(self.data).any() else 1.0
        self._sel_changed()

    def _sel_changed(self):
        cells = {(i.row(), i.column()) for i in self.table.selectedItems()}
        if self.design_cells:
            arr = [m for m in (self._cell_mean(g - self.hrows, c) for g, c in cells if g >= self.hrows)
                   if m is not None]
        else:
            arr = [self.data[s, c] for s, c in cells if np.isfinite(self.data[s, c]).all()]
        self.mean = np.mean(arr, axis=0) if arr else None
        self._draw()

    def _scale(self, f):
        self.maxv *= f
        self._draw()

    def _picked(self, i0, i1, _ax):
        self.sel = (i0, i1)
        self._draw()
        self.emit_time(self.times[i0], self.times[i1])

    def apply_time(self, t0, t1):
        self.sel = (_nearest(self.times, t0), _nearest(self.times, t1))
        self._draw()

    def _draw(self):
        ax = self.ax
        ax.cla()
        if self.mean is None:
            ax.text(0.5, 0.5, "No dataset selected", ha="center", transform=ax.transAxes)
            self.axm.cla()
            self.axm.axis("off")
            self.canvas.draw_idle()
            return
        m = self.mean
        ax.plot(self.times, m, "-k", lw=0.6)
        if m.shape[1] > 1:
            ax.plot(self.times, np.sqrt(np.mean(m * m, axis=1)), "-", color="#d62728", lw=1.5, label="GFP")
            ax.legend(loc="upper right", fontsize=8)
        i0, i1 = self.sel
        t = self.times
        if i0 == i1:
            ax.axvline(t[i0], color="r", lw=1)
        else:
            ax.axvspan(t[i0], t[i1], color="r", alpha=0.15)
        ax.set_xlim(self.times[0], self.times[-1])
        ax.set_ylim(-1.05 * self.maxv, 1.05 * self.maxv) if not self.is_gfp else ax.set_ylim(0, 1.05 * self.maxv)
        ax.set_xlabel(self.unit)
        ttl = "Mean of the selected design cells" if self.design_cells else "Mean of the selected datasets"
        if self.what is not None:
            ttl += " – " + ("input of the test", "residual after the test", "removed effect")[self.what.currentIndex()]
        ax.set_title(ttl, fontsize=10)
        ax.grid(alpha=0.3)
        span = f"{t[i0]:g} {self.unit}" if i0 == i1 else f"{t[i0]:g} to {t[i1]:g} {self.unit}"
        if m.shape[1] > 1:
            draw_map(self.axm, m[i0:i1 + 1].mean(axis=0), self.ds.get("montage"), show_electrodes=True,
                     title=span, fontsize=9)
        else:
            self.axm.cla()
            self.axm.axis("off")
        self.info.setText(("Latency " if i0 == i1 else "Interval ") + span)
        self.canvas.draw_idle()


class DesignViewer(DataViewer):
    """Viewer of a design node: as the data viewer, with the cells of the design instead of the datasets."""
    kind = "design"
    design_cells = True


# ---------------------------------------------------------------------------
class TanovaView(BaseView):
    """TANOVA / GFP test results: effect size and p over time (left), maps and MDS (right)."""
    kind = "results"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        self.node = n = prj.node(nid)
        self.res = n.results
        self.ds = prj.dataset(nid)
        self.unit = self.ds["unit"]
        self.time = np.asarray(n.params["time"], float).ravel()
        self.p = np.asarray(self.res["p"], float).ravel()
        self.es = np.asarray(self.res["es"], float).ravel()
        self.thr = float(n.params["threshold"])
        self.is_gfp = n.kind == "gfp_test"
        self.averaged = self.time.size == 1
        self.maps = np.asarray(self.res["cell_maps"], float)          # pure effect of the test
        self.cond_maps, self.cond_grand = prj.conditional_maps(nid)    # conditional means of the data
        self.labels = list(self.res["cell_labels"])
        self._crit = None

        lay = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        self.cb_dur = QtWidgets.QCheckBox("Duration threshold")
        self.cb_dur.setToolTip("Only show significant periods that last at least as long as the critical "
                               "duration obtained from the randomization runs")
        self.cb_dur.toggled.connect(self._dur_toggled)
        self.content = QtWidgets.QComboBox()
        self.content.addItems(["Conditional mean maps", "Effect maps (effect removed by this test)"])
        self.content.setToolTip("Conditional mean maps: mean maps of the cells, computed on the data of the "
                                "data node (not normalized).\nEffect maps: the part of the test's input that "
                                "is explained by the tested effect (sums to zero across cells).")
        self.content.currentIndexChanged.connect(self._content_changed)
        bar.addWidget(QtWidgets.QLabel(f"<b>{n.name}</b>"))
        bar.addSpacing(20)
        if not self.averaged:
            bar.addWidget(self.cb_dur)
        bar.addWidget(QtWidgets.QLabel("Show:"))
        bar.addWidget(self.content)
        self.cb_tr = QtWidgets.QCheckBox("Swap rows / columns")
        self.cb_tr.setToolTip("By default, between subject factors vary across rows and within subject "
                              "factors across columns")
        self.cb_tr.toggled.connect(lambda _: self._redraw_right())
        bar.addWidget(self.cb_tr)
        self.mds_zoom = None
        if not self.is_gfp:
            bar.addWidget(QtWidgets.QLabel("MDS range:"))
            self.mds_zoom = QtWidgets.QDoubleSpinBox()
            self.mds_zoom.setRange(0.25, 20)
            self.mds_zoom.setSingleStep(0.25)
            self.mds_zoom.setDecimals(2)
            self.mds_zoom.setValue(1.0)
            self.mds_zoom.setSuffix(" \u00d7")
            self.mds_zoom.setToolTip("Extent of the MDS axes relative to the default (larger: zoomed out). "
                                     "The mouse wheel over the MDS plot changes it as well.")
            self.mds_zoom.valueChanged.connect(lambda _: self._redraw_right())
            bar.addWidget(self.mds_zoom)
            b = QtWidgets.QPushButton("Enlarge MDS")
            b.setToolTip("Open the MDS in a view of its own that can be resized (or double-click the MDS plot)")
            b.clicked.connect(self._open_mds)
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.info = QtWidgets.QLabel()
        # no word wrap: a height-for-width label would stop the view from shrinking to its window
        self.info.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        lay.addWidget(self.info)
        w, self.canvas = canvas_with_toolbar(self, (12, 7))
        if not self.averaged:
            self.canvas.setToolTip("Click to select a time point, drag to select an interval, "
                                   "double-click to select the significant period.")
        lay.addWidget(w, 1)
        fig = self.canvas.figure
        self.gs = fig.add_gridspec(2, 2, width_ratios=[1.1, 1], left=0.06, right=0.98, top=0.95,
                                   bottom=0.08, wspace=0.18, hspace=0.32)
        self.ax_es = fig.add_subplot(self.gs[0, 0])
        self.ax_p = fig.add_subplot(self.gs[1, 0], sharex=None if self.averaged else self.ax_es)
        self.right_axes = []
        good = np.flatnonzero(self.p == self.p.min())
        i0 = int(good[np.argmax(self.es[good])]) if good.size else 0
        self.sel = (i0, i0)
        if not self.averaged:
            self._install_picker(self.canvas, lambda: (self.ax_es, self.ax_p), lambda: self.time,
                                 lambda i0, i1, _ax: self._select(i0, i1), self._double)
        self.canvas.mpl_connect("scroll_event", self._mds_scroll)
        self.canvas.mpl_connect("button_press_event", self._mds_click)
        self._redraw_left()
        self._layout_size = None
        self.canvas.resized.connect(self._on_resized)
        self._yoke_connect()

    def _on_resized(self):
        """The headers are placed in points: lay the maps out again for the new figure size."""
        size = tuple(self.canvas.figure.get_size_inches())
        if size != self._layout_size:
            self._redraw_right()

    # ------------------------------------------------------------- yoking
    def _dur_toggled(self, on):
        self._redraw_left()
        self.emit_option("duration", bool(on))

    def _content_changed(self, idx):
        self._redraw_right()
        self.emit_option("content", int(idx))

    def apply_option(self, name, value):
        if name == "duration" and not self.averaged:
            self._set_checked(self.cb_dur, value)
            self._redraw_left()
        elif name == "content":
            self.content.blockSignals(True)
            self.content.setCurrentIndex(int(value))
            self.content.blockSignals(False)
            self._redraw_right()

    def apply_time(self, t0, t1):
        if self.averaged:
            return
        self.sel = (_nearest(self.time, t0), _nearest(self.time, t1))
        self._draw_selection()
        self._redraw_right()

    def _select(self, i0, i1):
        self.sel = (i0, i1)
        self._draw_selection()
        self._redraw_right()
        self.emit_time(self.time[i0], self.time[i1])

    def _double(self, i, _ax):
        mask = self.p < self.thr
        a = b = i
        if mask[i]:
            while a > 0 and mask[a - 1]:
                a -= 1
            while b < mask.size - 1 and mask[b + 1]:
                b += 1
        self._select(a, b)

    # ------------------------------------------------------------- left side
    def crit(self):
        if self._crit is None:
            self._crit, _ = stats.critical_duration(np.asarray(self.res["es_dist"], float), self.thr)
        return self._crit

    def _sig_mask(self):
        mind = self.crit() if self.cb_dur.isChecked() else 1
        mask = np.zeros(self.p.size, bool)
        for a, b in stats.significant_periods(self.p, self.thr, mind):
            mask[a:b + 1] = True
        return mask

    def _redraw_left(self):
        a1, a2 = self.ax_es, self.ax_p
        a1.cla()
        a2.cla()
        a1._sel_art = []
        a2._sel_art = []
        dist = np.asarray(self.res["es_dist"], float)
        if self.averaged:
            a1.hist(dist[1:, 0], bins=40, color="0.7")
            a1.axvline(self.es[0], color="r", lw=2, label="observed")
            a1.set_xlabel("Effect size (averaged window)")
            a1.set_ylabel("Randomization runs")
            a1.legend(fontsize=8)
            a1.set_title(f"Effect size = {self.es[0]:.4g}", fontsize=10)
            a2.bar([0], [self.p[0]], color="k", width=0.5)
            a2.axhline(self.thr, color="r", ls="--")
            a2.set_xlim(-1, 1)
            a2.set_ylim(0, 1)
            a2.set_xticks([])
            a2.set_ylabel("p-value")
            a2.set_title(f"p {p_is(self.p[0])}", fontsize=10)
        else:
            t = self.time
            dt = t[1] - t[0] if t.size > 1 else 1
            q95 = np.quantile(dist[1:], 1 - self.thr, axis=0) if dist.shape[0] > 1 else self.es
            a1.fill_between(t, 0, q95, color="0.85", label=f"{100 * (1 - self.thr):g}% of randomizations")
            a1.plot(t, self.es, "-k", lw=1.3, label="observed")
            a1.set_ylabel("Effect size")
            a1.set_xlim(t[0], t[-1])
            a1.set_ylim(0, max(self.es.max(), q95.max()) * 1.1 or 1)
            a1.legend(loc="upper right", fontsize=8)
            a1.set_title("Effect size", fontsize=10)
            sig = self._sig_mask()
            if sig.any():
                a2.bar(t[sig], np.ones(sig.sum()), width=dt, color="#33cc33", linewidth=0)
            a2.plot(t, self.p, "-k", lw=1)
            a2.axhline(self.thr, color="r", ls="--", lw=0.8)
            a2.set_ylim(0, 1)
            a2.set_xlim(t[0], t[-1])
            a2.set_xlabel(self.unit)
            a2.set_ylabel("p-value")
            ttl = "p-value"
            if self.cb_dur.isChecked():
                ttl += f" (duration threshold: {self.crit()} frames = {self.crit() * dt:g} {self.unit})"
            a2.set_title(ttl, fontsize=10)
            for a in (a1, a2):
                a.grid(alpha=0.25)
        self._draw_selection()
        self._redraw_right()

    def _draw_selection(self):
        for a in (self.ax_es, self.ax_p):
            _remove_artists(list(getattr(a, "_sel_art", [])))
            a._sel_art = []
            if self.averaged:
                continue
            i0, i1 = self.sel
            t = self.time
            dt = t[1] - t[0] if t.size > 1 else 1
            if i0 == i1:
                a._sel_art.append(a.axvline(t[i0], color="r", lw=1.2))
            else:
                a._sel_art.append(a.axvspan(t[i0] - dt / 2, t[i1] + dt / 2, color="r", alpha=0.15))

    # ------------------------------------------------------------ right side
    def _sel_maps(self):
        """Maps of the cells (as selected in 'Show') averaged across the selected interval."""
        i0, i1 = self.sel
        src = self.cond_maps if self.content.currentIndex() == 0 else self.maps
        return src[:, i0:i1 + 1, :].mean(axis=1)

    def _redraw_right(self):
        fig = self.canvas.figure
        _remove_artists(self.right_axes)
        self.right_axes = []
        self._layout_size = tuple(fig.get_size_inches())
        show = self._sel_maps()
        i0, i1 = self.sel
        t = self.time
        ss = np.asarray(self.res["ss"], float)
        ssi = np.asarray(self.res["ss_input"], float)
        ev = np.sum(ss[i0:i1 + 1]) / max(np.sum(ssi[i0:i1 + 1]), 1e-300)
        if self.averaged:
            span = f"window {self.node.params['window'][0]:g} to {self.node.params['window'][1]:g} {self.unit}"
            ptxt = f"p {p_is(self.p[0])}"
        elif i0 == i1:
            span = f"{t[i0]:g} {self.unit}"
            ptxt = f"p {p_is(self.p[i0])}"
        else:
            span = f"{t[i0]:g} to {t[i1]:g} {self.unit}"
            ptxt = f"mean p {p_is(self.p[i0:i1 + 1].mean())}, min p {p_is(self.p[i0:i1 + 1].min())}"
        self.info.setText(f"<b>Selection:</b> {span} &nbsp; | &nbsp; effect size = "
                          f"{self.es[i0:i1 + 1].mean():.4g} &nbsp; | &nbsp; {ptxt} &nbsp; | &nbsp; "
                          f"explained variance of the test's input = {100 * ev:.2f}%" + self._df_note())
        rtit, ctit, pos, li = cell_layout(self.labels, [f["name"] for f in self.ds["within"]],
                                          [f["name"] for f in self.ds["between"]], self.cb_tr.isChecked(),
                                          info=True)
        nr, nc = len(rtit), len(ctit)
        if self.is_gfp:
            ax = fig.add_subplot(self.gs[:, 1])
            self.right_axes.append(ax)
            vals = show[:, 0]
            width = 0.8 / nr
            for k, v in enumerate(vals):
                r, c = pos[k]
                ax.bar(c - 0.4 + width * (r + 0.5), v, width=width * 0.95, color=COLORS[r % len(COLORS)],
                       label=hdr.level_text(li["rows"], li["rk"][r])
                       if c == min(cc for kk, (rr, cc) in pos.items() if rr == r) else None)
            ax.axhline(0, color="k", lw=0.8)
            hdr.axis_headers(ax, li["cols"], li["ck"], list(range(nc)), fontsize=8)
            if nr > 1 or rtit[0]:
                ax.legend(fontsize=8, title=" \u00d7 ".join(hdr.factor_name(d) for d in li["rows"]) or None,
                          title_fontsize=8)
            ax.set_ylabel("GFP" + (" effect" if self.content.currentIndex() == 1 else ""))
            ax.set_title("GFP per cell (" + self.content.currentText().lower() + ")", fontsize=10)
            self.canvas.draw_idle()
            return
        mont = self.ds.get("montage")
        n = show.shape[0]
        sub = hdr.header_grid(fig, self.gs[0, 1], nr, nc, len(li["cols"]), len(li["rows"]), fontsize=7,
                              wspace=0.05, hspace=0.15)
        scale = np.nanmax(np.abs(show)) if np.isfinite(show).any() else 1
        grid = {}
        for k in range(n):
            r, c = pos[k]
            ax = fig.add_subplot(sub[r, c])
            self.right_axes.append(ax)
            grid[(r, c)] = ax
            draw_map(ax, show[k], mont, scale=scale, fontsize=7, n_grid=40)
        self.right_axes += hdr.grid_headers(fig, grid, li["rows"], li["rk"], li["cols"], li["ck"], fontsize=7)
        axm = fig.add_subplot(self.gs[1, 1])
        self.ax_mds = axm
        self.right_axes.append(axm)
        i0, i1 = self.sel
        self._draw_mds(axm, self.cond_maps[:, i0:i1 + 1, :].mean(axis=1), mont)
        self.canvas.draw_idle()

    def _mds_scroll(self, ev):
        """Mouse wheel over the MDS plot: zoom out (down) / in (up)."""
        if self.mds_zoom is None or ev.inaxes is None or ev.inaxes is not getattr(self, "ax_mds", None):
            return
        f = 1.25 if ev.button == "down" else 0.8
        self.mds_zoom.setValue(min(max(self.mds_zoom.value() * f, 0.25), 20))

    def _df_note(self):
        """With 'Effect maps' shown: the degrees of freedom of the effect, which bound the number of
        different effect maps (1 df: all effect maps are one map times a cell weight)."""
        if self.content.currentIndex() != 1:
            return ""
        try:
            df = int(self.res["df_within"]) * int(self.res["df_between"])
        except (KeyError, TypeError, ValueError):
            return ""
        txt = f" &nbsp; | &nbsp; effect df = {df}"
        if df == 1:
            txt += " (one degree of freedom: all effect maps are the same map with different sign / weight)"
        else:
            txt += f" (the effect maps span at most {df} independent maps)"
        return txt

    def _draw_mds(self, ax, eff, mont):
        draw_mds(ax, eff, mont, self.labels, self.mds_zoom.value() if self.mds_zoom is not None else 1.0)

    def _open_mds(self):
        """Show the MDS in a view of its own (resizable, linked to the time selection)."""
        win = self.window()
        if hasattr(win, "_open_view"):
            win._open_view(MdsView, self.nid, "MDS: " + self.node.name)

    def _mds_click(self, ev):
        if ev.dblclick and ev.inaxes is not None and ev.inaxes is getattr(self, "ax_mds", None):
            self._open_mds()


def draw_mds(ax, eff, mont, labels, zoom=1.0, big=False):
    """MDS of the cell maps ``eff`` (cells x channels) with the maps at the ends of its axes, as in Ragu.

    ``zoom``: extent of the axes relative to the default (larger: zoomed out); ``big``: larger
    fonts, markers and axis maps (for the separate MDS view)."""
    fs = 11 if big else 7
    n = eff.shape[0]
    title = "MDS of the conditional mean maps"
    if n < 2 or not np.isfinite(eff).all() or np.allclose(eff - eff.mean(axis=0), 0):
        ax.axis("off")
        ax.set_title(title, fontsize=13 if big else 10)
        ax.text(0.5, 0.5, "MDS needs two or more cells", ha="center", va="center", transform=ax.transAxes)
        return
    nd = 2 if n > 2 else 1
    coords, axmaps = stats.classical_mds(eff, nd)
    if coords.shape[1] == 1:
        coords = np.column_stack([coords, np.zeros(n)])
    mx = (np.abs(coords).max() * 2.0 or 1) * zoom
    ax.axhline(0, color="0.6", lw=0.8)
    ax.axvline(0, color="0.6", lw=0.8)
    dims, keys = hdr.dims_keys(labels)
    _mds_points(ax, coords, dims, keys, labels, big, fs)
    ax.set_xlim(-mx, mx)
    ax.set_ylim(-mx, mx)
    ax.set_aspect("equal", adjustable="box")
    ax.tick_params(labelsize=fs)
    if nd == 1:
        ax.set_yticks([])
    # the maps at the ends of the MDS axes lie outside the plot, which is shrunk to make room for them
    s = MDS_MAP_SIZE
    top = 1.02
    if mont is not None:
        g_lb, g_rt = 0.075, 0.025          # gaps: left / bottom leave room for the tick labels
        spots = [((-g_lb - s, 0.5 - s / 2), -axmaps[:, 0]), ((1 + g_rt, 0.5 - s / 2), axmaps[:, 0])]
        if nd == 2:
            spots += [((0.5 - s / 2, -g_lb - s), -axmaps[:, 1]), ((0.5 - s / 2, 1 + g_rt), axmaps[:, 1])]
            top = 1 + g_rt + s + 0.02
        for (x, y), m in spots:
            if not np.isfinite(m).all():
                continue      # dimension without variance
            ia = ax.inset_axes([x, y, s, s])
            draw_map(ia, m, mont, n_grid=40 if big else 28, contours=big)
        ax.set_axes_locator(_ShrinkLocator(s + g_lb + 0.025))
    ax.set_title(title, fontsize=13 if big else 10, y=top)


MDS_MAP_SIZE = 0.14          # size of the axis maps relative to the MDS plot


class _ShrinkLocator:
    """Axes locator: the axes' grid slot shrunk on every side by ``frac`` of the plot size (room for
    the maps outside the plot); follows resizing of the figure."""

    def __init__(self, frac):
        self.frac = frac

    def __call__(self, ax, renderer):
        from matplotlib.transforms import Bbox
        ss = ax.get_subplotspec()
        b = ss.get_position(ax.figure) if ss is not None else ax.get_position(original=True)
        # the plot is square: the margin is a fraction of the shorter side of the plot
        fw, fh = ax.figure.get_size_inches()
        side = min(b.width * fw, b.height * fh) / (1 + 2 * self.frac)
        mx, my = self.frac * side / fw, self.frac * side / fh
        return Bbox.from_bounds(b.x0 + mx, b.y0 + my, b.width - 2 * mx, b.height - 2 * my)


MDS_MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*", "h", "<", ">", "p"]
MDS_EDGES = ["#000000", "#f2b705", "#00bcd4", "#e600ac", "#8fd14f", "#a0a0a0", "#ff6f00", "#5b3cc4"]
MDS_HALOS = ["#ffd8a8", "#b8e0ff", "#c3f0ca", "#f3d0fa", "#fff3a0", "#d0d0d0", "#ffc9c9", "#c5f6fa"]
MDS_FEATURES = ("fill colour", "symbol", "edge colour", "background")


def _mds_points(ax, coords, dims, keys, labels, big, fs):
    """Points of the MDS: every factor of the cell labels is shown by its own feature of the points
    (the factor with most levels by the fill colour, then symbol, edge colour, background), with one
    legend per factor in the corners of the plot; points are labelled with their levels. With more than four factors (or labels without factor structure) the
    points are labelled with their levels instead."""
    from matplotlib.lines import Line2D
    n = coords.shape[0]
    ms = 11 if big else 7.5
    named = [d for d in dims if d] if dims else []
    if not dims or len(dims) > 4 or (len(dims) == 1 and not dims[0] and len(set(labels)) > len(COLORS)):
        names = [", ".join(str(l) for l in kk) for kk in keys] if dims else list(labels)
        for k in range(n):
            ax.plot(coords[k, 0], coords[k, 1], "o", color=COLORS[k % len(COLORS)], ms=ms)
            ax.annotate(names[k], (coords[k, 0], coords[k, 1]), fontsize=fs, xytext=(5, 5),
                        textcoords="offset points", color=COLORS[k % len(COLORS)])
        if named:
            ax.text(0.01, 0.99, "Labels: " + " / ".join(hdr.factor_name(d) for d in dims), transform=ax.transAxes,
                    ha="left", va="top", fontsize=fs, fontweight="bold")
        return
    names = [", ".join(str(l) for l in kk) for kk in keys]      # labels: the levels, without factor names
    levels = [[] for _ in dims]
    for kk in keys:
        for i, l in enumerate(kk):
            if l not in levels[i]:
                levels[i].append(l)
    # the factor with most levels gets the most distinctive feature (fill colour), and so on
    order = sorted(range(len(dims)), key=lambda i: -len(levels[i]))
    dims = [dims[i] for i in order]
    levels = [levels[i] for i in order]
    keys = [tuple(kk[i] for i in order) for kk in keys]
    idx = [[levels[i].index(kk[i]) for i in range(len(dims))] for kk in keys]
    for k in range(n):
        j = idx[k]
        fill = COLORS[j[0] % len(COLORS)]
        marker = MDS_MARKERS[j[1] % len(MDS_MARKERS)] if len(dims) > 1 else "o"
        edge = MDS_EDGES[j[2] % len(MDS_EDGES)] if len(dims) > 2 else "#333333"
        if len(dims) > 3:
            ax.plot(coords[k, 0], coords[k, 1], "o", ms=ms * 2.3, color=MDS_HALOS[j[3] % len(MDS_HALOS)],
                    alpha=0.9, zorder=2, markeredgewidth=0)
        ax.plot(coords[k, 0], coords[k, 1], marker, ms=ms, markerfacecolor=fill, markeredgecolor=edge,
                markeredgewidth=2.2 if len(dims) > 2 else 0.8, zorder=3, linestyle="none")
        ax.annotate(names[k], (coords[k, 0], coords[k, 1]), fontsize=fs - 1, xytext=(7, 5),
                    textcoords="offset points", color="#222222", zorder=4)
    corners = ["upper left", "upper right", "lower left", "lower right"]
    for i, d in enumerate(dims):
        handles = []
        for li, lev in enumerate(levels[i]):
            if i == 0:
                h = Line2D([], [], marker="o", linestyle="none", ms=7, markerfacecolor=COLORS[li % len(COLORS)],
                           markeredgecolor="#333333")
            elif i == 1:
                h = Line2D([], [], marker=MDS_MARKERS[li % len(MDS_MARKERS)], linestyle="none", ms=7,
                           markerfacecolor="0.6", markeredgecolor="#333333")
            elif i == 2:
                h = Line2D([], [], marker="o", linestyle="none", ms=7, markerfacecolor="white",
                           markeredgecolor=MDS_EDGES[li % len(MDS_EDGES)], markeredgewidth=2.2)
            else:
                h = Line2D([], [], marker="o", linestyle="none", ms=11, markerfacecolor=MDS_HALOS[li % len(MDS_HALOS)],
                           markeredgewidth=0)
            handles.append(h)
        title = (hdr.factor_name(d) + f" ({MDS_FEATURES[i]})") if d else None
        leg = ax.legend(handles, [str(l) for l in levels[i]], title=title, loc=corners[i], fontsize=fs - 1,
                        title_fontsize=fs - 1, framealpha=0.85, borderpad=0.3, labelspacing=0.25,
                        handletextpad=0.3, ncol=1 if len(levels[i]) <= 6 else 2)
        leg.set_zorder(5)
        ax.add_artist(leg)


class MdsView(BaseView):
    """The MDS of a topographic test node in a view of its own; follows the linked time selection."""
    kind = "mds"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        self.node = n = prj.node(nid)
        self.ds = prj.dataset(nid)
        self.unit = self.ds["unit"]
        self.time = np.asarray(n.params["time"], float).ravel()
        self.labels = list(n.results["cell_labels"])
        self.cond_maps, _ = prj.conditional_maps(nid)
        p = np.asarray(n.results["p"], float).ravel()
        k = int(np.argmin(p))
        self.sel = (k, k)
        lay = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel(f"<b>{n.name}</b>"))
        self.where = QtWidgets.QLabel()
        bar.addWidget(self.where)
        bar.addStretch(1)
        bar.addWidget(QtWidgets.QLabel("Range:"))
        self.zoom = QtWidgets.QDoubleSpinBox()
        self.zoom.setRange(0.25, 20)
        self.zoom.setSingleStep(0.25)
        self.zoom.setValue(1.0)
        self.zoom.setSuffix(" \u00d7")
        self.zoom.setToolTip("Extent of the axes relative to the default (larger: zoomed out); mouse wheel over the plot")
        self.zoom.valueChanged.connect(lambda _: self._draw())
        bar.addWidget(self.zoom)
        lay.addLayout(bar)
        w, self.canvas = canvas_with_toolbar(self, (8, 8))
        lay.addWidget(w, 1)
        self.canvas.mpl_connect("scroll_event", self._scroll)
        self.canvas.resized.connect(self._draw)
        self._draw()
        self._yoke_connect()

    def _scroll(self, ev):
        f = 1.25 if ev.button == "down" else 0.8
        self.zoom.setValue(min(max(self.zoom.value() * f, 0.25), 20))

    def apply_time(self, t0, t1):
        if self.time.size == 1:
            return
        self.sel = (_nearest(self.time, t0), _nearest(self.time, t1))
        self._draw()

    def _draw(self):
        i0, i1 = self.sel
        t = self.time
        if t.size == 1:
            span = "averaged window"
        else:
            span = f"{t[i0]:g} {self.unit}" if i0 == i1 else f"{t[i0]:g} to {t[i1]:g} {self.unit}"
        self.where.setText(f"   at {span}")
        fig = self.canvas.figure
        fig.clf()
        ax = fig.add_subplot(111)
        draw_mds(ax, self.cond_maps[:, i0:i1 + 1, :].mean(axis=1), self.ds.get("montage"), self.labels,
                 self.zoom.value(), big=True)
        fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.02)
        self.canvas.draw_idle()


# ---------------------------------------------------------------------------
class TCTView(BaseView):
    kind = "tct"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        node = prj.node(nid)
        src = prj.analysis_start(node.parent)
        self.r = node.results
        self.ds = prj.dataset(nid)
        C0 = prj.root(nid).data.shape[1]
        self.cells = [np.asarray(c, int).ravel() for c in self.r.get("cell_members", [[c] for c in range(C0)])]
        self.cell_labels = list(self.r.get("cell_labels", self.ds["conditions"]))
        self.data = prj.tct_cell_data(prj.residual(src.id), self.cells)
        self.unit = self.ds["unit"]
        f0, f1 = [int(x) for x in np.ravel(self.r["frames"])]
        self.f0, self.f1 = f0, f1
        self.time = prj.times(nid)[f0:f1 + 1]
        if self.r.get("mean_interval"):
            self.time = np.array([self.time.mean()])
        self.p = np.asarray(self.r["p"], float)
        self.g = np.asarray(self.r["gfp"], float)
        G, C, T = self.p.shape
        lay = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        what = src.name if src.is_data else f"residual after {src.name}"
        bar.addWidget(QtWidgets.QLabel(f"<b>Topographic consistency test</b> \u2013 {what} "
                                       f"({self.r['n_runs']} runs, threshold {self.r['threshold']:g})"))
        self.cb = QtWidgets.QCheckBox("Duration threshold")
        self.cb.toggled.connect(self._dur_toggled)
        if T > 1:
            bar.addWidget(self.cb)
        bar.addWidget(QtWidgets.QLabel("Map:"))
        self.map_kind = QtWidgets.QComboBox()
        self.map_kind.addItems(["Mean map", "t-map (mean / standard error across subjects)"])
        self.map_kind.setToolTip("t-map: one-sample t-value of every channel across the subjects of the group "
                                 "(data averaged over the selected interval)")
        self.map_kind.currentIndexChanged.connect(lambda _: self._show_map())
        bar.addWidget(self.map_kind)
        bar.addWidget(QtWidgets.QLabel("t scale +/-"))
        self.trange = QtWidgets.QDoubleSpinBox()
        self.trange.setRange(1, 100)
        self.trange.setDecimals(0)
        self.trange.setValue(5)
        self.trange.setToolTip("Constant colour scale of the t-maps; contour lines at every integer t")
        self.trange.valueChanged.connect(self._trange_changed)
        bar.addWidget(self.trange)
        bar.addStretch(1)
        lay.addLayout(bar)
        lay.addWidget(QtWidgets.QLabel("<small>Grey bars: p-value; black line: GFP of the mean map; green: "
                                       "consistent (significant) periods. Click in any cell to show the maps of "
                                       "all cells at that time, drag to average an interval.</small>"))
        # curves (left) and maps (right) of every cell side by side, rows aligned, in one scroll area
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        holder = QtWidgets.QWidget()
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal, holder)
        hl = QtWidgets.QHBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(split)
        self.canvas = MplCanvas(None, (8, max(3, 1.5 * C)))
        self.mcanvas = MplCanvas(None, (4, max(3, 1.5 * C)))
        holder.setMinimumHeight(int(120 * C + 80))
        split.addWidget(self.canvas)
        split.addWidget(self.mcanvas)
        split.setSizes([600 + 100 * G, 250 + 120 * G])
        split.splitterMoved.connect(lambda *_: self.mcanvas.resized.emit())
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)
        self.axes = {}
        self.cursor_art = []
        k = int(np.argmin(self.p[0, 0]))
        self.cur = (0, 0)
        self.sel = (k, k)
        if T > 1:
            self._install_picker(self.canvas, lambda: list(self.axes), lambda: self.time, self._picked)
        else:
            self.canvas.mpl_connect("button_press_event", self._click_single)
        self._draw()
        self.canvas.resized.connect(self._on_resized)
        self.mcanvas.resized.connect(self._show_map)
        self._yoke_connect()

    def _on_resized(self):
        if tuple(self.canvas.figure.get_size_inches()) != getattr(self, "_layout_size", None):
            self._draw()

    def _grid_spec(self, fig, n_row_dims, n_col_dims, left_extra=0.0):
        """Rows of the curves and of the maps share their vertical positions."""
        G, C, _ = self.p.shape
        tpad = 16.0                                   # room for the panel titles
        top = 0.99 - (hdr.header_space(fig, n_col_dims, 8, tpad) if n_col_dims else 0.02)
        return fig.add_gridspec(C, G, left=0.06 + left_extra, right=0.97, top=top, bottom=0.06,
                                hspace=0.6, wspace=0.3), tpad

    # ---- yoking
    def _dur_toggled(self, on):
        self._draw()
        self.emit_option("duration", bool(on))

    def _trange_changed(self, v):
        self.emit_option("t_range", float(v))
        self._show_map()

    def apply_option(self, name, value):
        if name == "duration" and self.time.size > 1:
            self._set_checked(self.cb, value)
            self._draw()
        elif name == "t_range":
            self.trange.blockSignals(True)
            self.trange.setValue(float(value))
            self.trange.blockSignals(False)
            self._show_map()

    def apply_time(self, t0, t1):
        if self.time.size == 1:
            return
        self.sel = (_nearest(self.time, t0), _nearest(self.time, t1))
        self._draw_cursor()
        self._show_map()

    def _picked(self, i0, i1, ax):
        self.cur = self.axes.get(ax, self.cur)
        self.sel = (i0, i1)
        self._draw_cursor()
        self._show_map()
        self.emit_time(self.time[i0], self.time[i1])

    def _click_single(self, ev):
        pass                     # averaged window: the maps of all cells are always shown

    # ---- drawing
    def _draw(self):
        fig = self.canvas.figure
        fig.clf()
        self._layout_size = tuple(fig.get_size_inches())
        self.cursor_art = []
        G, C, T = self.p.shape
        thr = self.r["threshold"]
        rdims, rkeys = hdr.dims_keys(self.cell_labels)
        cdims, ckeys = hdr.dims_keys(self.r["group_labels"])
        gs, tpad = self._grid_spec(fig, len(rdims), len(cdims),
                                   hdr.header_space_x(fig, len(rdims), 8, 26.0) if rdims else 0.0)
        grid = {}
        mx = np.nanmax(self.g) * 1.1 if np.isfinite(self.g).any() else 1
        crit = np.asarray(self.r["critical_duration"]).reshape(G, C)
        self.axes = {}
        t = self.time
        dt = t[1] - t[0] if t.size > 1 else 1
        for c in range(C):
            for g in range(G):
                ax = fig.add_subplot(gs[c, g])
                self.axes[ax] = (g, c)
                grid[(c, g)] = ax
                p = self.p[g, c]
                mind = int(crit[g, c]) if self.cb.isChecked() else 1
                sig = np.zeros(T, bool)
                for a, b in stats.significant_periods(p, thr, mind):
                    sig[a:b + 1] = True
                if T > 1:
                    ax.bar(t, p * mx, width=dt, color="0.78", linewidth=0)
                    if sig.any():
                        ax.bar(t[sig], np.full(sig.sum(), mx), width=dt, color="#33cc33", alpha=0.5, linewidth=0)
                    ax.plot(t, self.g[g, c], "-k", lw=1)
                    ax.axhline(thr * mx, color="r", lw=0.7)
                    ax.set_xlim(t[0], t[-1])
                else:
                    ax.bar([0], [p[0] * mx], color="#33cc33" if sig[0] else "0.7")
                    ax.plot([-0.5, 0.5], [self.g[g, c, 0]] * 2, "-k")
                    ax.set_xticks([])
                ax.set_ylim(0, mx)
                ax.tick_params(labelsize=7)
                hp = np.asarray(self.r["hit_count_p"]).reshape(G, C)[g, c]
                ax.set_title(f"hit count p {p_is(hp, 3)}", fontsize=8)
        hdr.grid_headers(fig, grid, rdims, rkeys, cdims, ckeys, fontsize=8, top_pad=tpad, left_pad=26.0)
        self._draw_cursor()
        self._show_map()

    def _draw_cursor(self):
        _remove_artists(self.cursor_art)
        self.cursor_art = []
        if self.time.size > 1:
            t = self.time
            dt = t[1] - t[0]
            i0, i1 = self.sel
            for ax in self.axes:
                if i0 == i1:
                    self.cursor_art.append(ax.axvline(t[i0], color="r", lw=1))
                else:
                    self.cursor_art.append(ax.axvspan(t[i0] - dt / 2, t[i1] + dt / 2, color="r", alpha=0.15))
        self.canvas.draw_idle()

    def _show_map(self):
        """Maps of every cell (same grid as the curves) at the selected time / interval."""
        G, C, _ = self.p.shape
        i0, i1 = self.sel
        fig = self.mcanvas.figure
        fig.clf()
        cdims, ckeys = hdr.dims_keys(self.r["group_labels"])
        gs, tpad = self._grid_spec(fig, 0, len(cdims))
        tkind = self.map_kind.currentIndex() == 1
        maps, titles, sig = {}, {}, {}
        thr = self.r["threshold"]
        for c in range(C):
            for g in range(G):
                members = np.asarray(self.r["group_members"][g], int)
                X = self.data[members, c, self.f0:self.f1 + 1]
                X = np.nanmean(X, axis=1, keepdims=True) if self.time.size == 1 else X
                subj = np.nanmean(X[:, i0:i1 + 1], axis=1)          # subjects x channels
                maps[(c, g)] = stats.tvalue(subj)[0] if tkind else np.nanmean(subj, axis=0)
                pv = self.p[g, c, i0:i1 + 1]
                titles[(c, g)] = f"p {p_is(pv[0], 3)}" if i0 == i1 else f"min p {p_is(np.nanmin(pv), 3)}"
                sig[(c, g)] = bool(np.nanmin(pv) < thr)
        if tkind:
            scale, step = float(self.trange.value()), 1.0
        else:
            vals = np.concatenate([np.ravel(m) for m in maps.values()])
            scale, step = (float(np.nanmax(np.abs(vals))) if np.isfinite(vals).any() else 1.0), None
        grid = {}
        mont = self.ds.get("montage")
        for (c, g), m in maps.items():
            ax = fig.add_subplot(gs[c, g])
            grid[(c, g)] = ax
            draw_map(ax, m, mont, scale=scale, step=step, n_grid=32, fontsize=7, title=titles[(c, g)])
            ax.title.set_color("#1a8a1a" if sig[(c, g)] else "0.2")
        hdr.grid_headers(fig, grid, [], [()] * C, cdims, ckeys, fontsize=8, top_pad=tpad)
        t = self.time
        span = f"{t[i0]:g} {self.unit}" if i0 == i1 else f"{t[i0]:g} to {t[i1]:g} {self.unit}"
        if self.r.get("mean_interval"):
            span = "averaged window"
        kind = f"t-maps (scale \u00b1{scale:g}, lines at every t)" if tkind else "mean maps (common scale)"
        fig.text(0.5, 0.003, f"{kind} at {span}", ha="center", va="bottom", fontsize=8)
        self.mcanvas.draw_idle()


# ---------------------------------------------------------------------------
class ExpVarView(BaseView):
    """Accumulated explained variance (sequential, Type II, Type III) of a test chain."""
    kind = "expvar"
    KINDS = [("ss_sequential", "Sequential (Type I, as tested)", "Type I"),
             ("ss_type2", "Type II", "Type II"), ("ss_type3", "Type III", "Type III")]

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        self.ev = ev = prj.explained_variance(nid)
        self.unit = prj.dataset(nid)["unit"]
        self.terms = list(ev["terms"])
        self.time = np.asarray(ev["time"], float)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(f"<b>Accumulated explained variance</b> \u2013 tests leading to "
                                       f"{prj.node(nid).name}, in percent of the total variance of the "
                                       f"chain's input data"))
        bar = QtWidgets.QHBoxLayout()
        self.cb_gm = QtWidgets.QCheckBox("Include the grand mean in the total variance")
        self.cb_gm.setToolTip("Off: the total variance is the variance around the grand mean map (the mean "
                              "across all subjects and conditions); the grand mean is not counted.\n"
                              "On: the grand mean map is counted as a variance component of its own.")
        self.cb_gm.toggled.connect(self._redraw)
        bar.addWidget(self.cb_gm)
        bar.addStretch(1)
        lay.addLayout(bar)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        lay.addWidget(split, 1)
        w, self.canvas = canvas_with_toolbar(None, (10, 7))
        split.addWidget(w)
        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.sel_label = QtWidgets.QLabel()
        rl.addWidget(self.sel_label)
        self.table = QtWidgets.QTableWidget()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        rl.addWidget(self.table, 1)
        split.addWidget(right)
        split.setSizes([800, 330])
        self.axs = list(self.canvas.figure.subplots(3, 1, sharex=True))
        self.cursor_art = []
        seq = np.nan_to_num(np.asarray(ev["ss_sequential"], float)).sum(axis=0)
        k = int(np.argmax(seq)) if seq.size else 0
        self.sel = (k, k)
        if self.time.size > 1:
            self._install_picker(self.canvas, lambda: self.axs, lambda: self.time, self._picked)
        self._redraw()
        self._yoke_connect()

    # ---- data
    def _parts(self):
        """Percentages (n_rows, T) per kind; rows = terms (+ grand mean if included)."""
        ev = self.ev
        total = np.asarray(ev["ss_total"], float).copy()
        gm = np.asarray(ev["ss_grand"], float)
        if self.cb_gm.isChecked():
            total = total + gm
        total[total <= 0] = np.nan
        out = {}
        for key, _, _ in self.KINDS:
            X = np.nan_to_num(np.asarray(ev[key], float))
            if self.cb_gm.isChecked():
                X = np.vstack([gm[None, :], X])
            out[key] = 100 * X / total[None, :]
        return out

    def _row_names(self):
        return (["Grand mean"] if self.cb_gm.isChecked() else []) + self.terms

    # ---- drawing
    def _redraw(self, *_):
        parts = self._parts()
        names = self._row_names()
        cols = (["0.6"] if self.cb_gm.isChecked() else []) + \
               [COLORS[i % len(COLORS)] for i in range(len(self.terms))]
        t = self.time
        for ax, (key, title, _) in zip(self.axs, self.KINDS):
            ax.cla()
            ax._cursor = []
            Y = np.nan_to_num(parts[key])
            if t.size > 1:
                ax.stackplot(t, Y, labels=names, colors=cols, alpha=0.85)
                ax.set_xlim(t[0], t[-1])
            else:
                bottom = 0
                for i in range(Y.shape[0]):
                    ax.bar([0], [Y[i, 0]], bottom=bottom, color=cols[i], label=names[i])
                    bottom += Y[i, 0]
                ax.set_xticks([])
            ax.set_ylabel("% variance")
            ax.set_title(title + "   (mean across window: " +
                         ", ".join(f"{n} {v:.1f}%" for n, v in zip(names, Y.mean(axis=1))) + ")", fontsize=9)
            ax.grid(alpha=0.25)
        self.axs[0].legend(loc="upper right", fontsize=8)
        self.axs[-1].set_xlabel(self.unit)
        self.canvas.figure.tight_layout()
        self.cursor_art = []
        self._draw_cursor()

    def _draw_cursor(self):
        _remove_artists(self.cursor_art)
        self.cursor_art = []
        t = self.time
        i0, i1 = self.sel
        if t.size > 1:
            dt = t[1] - t[0]
            for ax in self.axs:
                if i0 == i1:
                    self.cursor_art.append(ax.axvline(t[i0], color="k", lw=1.2))
                else:
                    self.cursor_art.append(ax.axvspan(t[i0] - dt / 2, t[i1] + dt / 2, color="k", alpha=0.15))
        self.canvas.draw_idle()
        self._fill_table()

    def _fill_table(self):
        parts = self._parts()
        names = self._row_names()
        i0, i1 = self.sel
        t = self.time
        if t.size == 1:
            self.sel_label.setText("<b>Values (averaged window)</b>")
        elif i0 == i1:
            self.sel_label.setText(f"<b>Values at {t[i0]:g} {self.unit}</b>")
        else:
            self.sel_label.setText(f"<b>Mean values {t[i0]:g} to {t[i1]:g} {self.unit}</b>")
        self.table.clear()
        self.table.setRowCount(len(names) + 1)
        self.table.setColumnCount(len(self.KINDS))
        self.table.setHorizontalHeaderLabels([k[2] + " (%)" for k in self.KINDS])
        self.table.setVerticalHeaderLabels(names + ["Sum"])
        for c, (key, _, _) in enumerate(self.KINDS):
            vals = np.nanmean(parts[key][:, i0:i1 + 1], axis=1)
            for r, v in enumerate(list(vals) + [np.nansum(vals)]):
                it = QtWidgets.QTableWidgetItem("" if not np.isfinite(v) else f"{v:.2f}")
                it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                if r == len(names):
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()

    # ---- selection
    def _picked(self, i0, i1, _ax):
        self.sel = (i0, i1)
        self._draw_cursor()
        self.emit_time(self.time[i0], self.time[i1])

    def apply_time(self, t0, t1):
        if self.time.size > 1:
            self.sel = (_nearest(self.time, t0), _nearest(self.time, t1))
            self._draw_cursor()


# ---------------------------------------------------------------------------
class OverallView(BaseView):
    kind = "overall"

    def __init__(self, prj, nid, ids, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        self.ids = ids
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel("<b>Overall statistics</b> across the analysis window (select a row "
                                       "to see the randomization distributions)"))
        self.table = QtWidgets.QTableWidget(len(ids), 8)
        self.table.setHorizontalHeaderLabels(["Node", "Effect", "p global effect", "p global count",
                                              "p AUC", "Critical duration", "Significant periods", "Runs"])
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        for r, i in enumerate(ids):
            n = prj.node(i)
            o = n.results["overall"]
            t = np.asarray(n.params["time"], float).ravel()
            dt = t[1] - t[0] if t.size > 1 else 0
            per = "; ".join(f"{t[a]:g}–{t[b]:g}" for a, b in np.asarray(o["significant_periods"]).reshape(-1, 2))
            unit = prj.dataset(i)["unit"]
            vals = [n.name, dsg.term_label(n.params["term"]), pfmt(o['p_global']), pfmt(o['p_count']),
                    pfmt(o['p_auc']), f"{o['critical_duration']} frames ({o['critical_duration'] * dt:g} {unit})",
                    per or "none", str(n.params["n_runs"])]
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                if c in (2, 3, 4) and float(v) < o["threshold"]:
                    it.setForeground(QtCore.Qt.darkGreen)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        self.table.setMaximumHeight(60 + 30 * min(len(ids), 6))
        lay.addWidget(self.table)
        w, self.canvas = canvas_with_toolbar(self, (10, 5))
        lay.addWidget(w, 1)
        self.table.itemSelectionChanged.connect(self._sel)
        self.table.selectRow(0)

    def _sel(self):
        rows = {i.row() for i in self.table.selectedItems()}
        if not rows:
            return
        n = self.prj.node(self.ids[min(rows)])
        o = n.results["overall"]
        fig = self.canvas.figure
        fig.clf()
        axs = fig.subplots(1, 4)
        for ax, key, title, p in ((axs[0], "mean_es", "Mean effect size", o["p_global"]),
                                  (axs[1], "hit_count", "Global count (frames p < thr)", o["p_count"]),
                                  (axs[2], "auc", "AUC (−2 mean log p)", o["p_auc"])):
            v = np.asarray(o[key], float)
            ax.hist(v[1:], bins=40, color="0.7")
            ax.axvline(v[0], color="r", lw=2)
            ax.set_title(f"{title}\np {p_is(p)}", fontsize=9)
            ax.tick_params(labelsize=7)
        y = np.asarray(o["duration_histogram"], float)
        nz = np.flatnonzero(y)
        last = int(nz[-1]) + 1 if nz.size else 1
        axs[3].bar(np.arange(1, last + 1), y[:last], color="0.7")
        axs[3].axvline(o["critical_duration"], color="r", lw=2)
        axs[3].set_title(f"Durations of significant periods\ncritical duration = {o['critical_duration']} frames",
                         fontsize=9)
        axs[3].set_xlabel("frames", fontsize=8)
        axs[3].tick_params(labelsize=7)
        fig.suptitle(n.name, fontsize=10)
        fig.tight_layout()
        self.canvas.draw_idle()
