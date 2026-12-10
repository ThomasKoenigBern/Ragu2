"""Contrast (t-mapper) and microstate views."""
from __future__ import annotations

import csv

import matplotlib
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import design as dsg
from ..core import microstates as msa
from ..core.project import RaguError
from ..core.topomap import draw_map
from .common import canvas_with_toolbar, error, p_is, pfmt, TimeSpinBox
from . import headers as hdr
from .views import BaseView, _nearest, _remove_artists, cell_layout

MS_COLORS = ["#0000ff", "#008000", "#ff0000", "#00bfbf", "#bf00bf", "#bfbf00", "#404040", "#000080",
             "#e6c200", "#8080ff", "#ff8080", "#80ff80", "#bf8040", "#00ffff", "#ff00ff", "#bfbf40"]


# ---------------------------------------------------------------------------
class ContrastView(BaseView):
    """User-friendly contrasts with t-maps and a simple TANOVA (Ragu's t-mapper)."""
    kind = "contrast"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        self.ds = prj.dataset(nid)
        self.times = prj.times(nid)
        self.unit = self.ds["unit"]
        self.res = None
        main = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QWidget()
        left.setMaximumWidth(360)
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(2, 2, 2, 2)
        node = prj.node(nid)
        src = "data" if node.is_data else "residual after this test"
        ll.addWidget(QtWidgets.QLabel(f"<b>Contrast</b> ({src} of {node.name})"))
        if node.is_test:
            names = [t.name for t in prj.test_chain(nid)]
            warn = QtWidgets.QLabel("\u26a0 You are analysing <b>residuals</b>: the effects of "
                                    + ", ".join(f"<i>{x}</i>" for x in names) + " have been removed from the data. "
                                    "Contrasts that lie within these effects are zero here.")
            warn.setWordWrap(True)
            warn.setStyleSheet("background: #fff3cd; color: #7a4f00; padding: 4px; border: 1px solid #e0c36c;")
            ll.addWidget(warn)
        f = QtWidgets.QFormLayout()
        self.group_by = QtWidgets.QComboBox()
        self.group_by.addItem("(all subjects)", None)
        for fac in self.ds["between"]:
            if fac["type"] == dsg.CATEGORICAL:
                self.group_by.addItem(fac["name"], fac["name"])
        self.group_by.currentIndexChanged.connect(self._fill_groups)
        f.addRow("Groups defined by:", self.group_by)
        ll.addLayout(f)
        self.sides = {}
        for key, title in (("pos", "Positive side (+)"), ("neg", "Negative side (−)")):
            box = QtWidgets.QGroupBox(title)
            g = QtWidgets.QGridLayout(box)
            groups = QtWidgets.QListWidget()
            conds = QtWidgets.QListWidget()
            base = QtWidgets.QListWidget()
            for w in (groups, conds, base):
                w.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
                w.setMaximumHeight(90)
            for c in self.ds["conditions"]:
                conds.addItem(c)
                base.addItem(c)
            use_bl = QtWidgets.QCheckBox("Subtract baseline:")
            use_bl.setToolTip("Subtract the mean of the selected baseline conditions from the mean of the "
                              "selected conditions in every subject")
            base.setEnabled(False)
            use_bl.toggled.connect(base.setEnabled)
            groups.setMaximumHeight(70)
            # row 1: groups; row 2: conditions and baseline conditions side by side
            g.addWidget(QtWidgets.QLabel("Groups"), 0, 0, 1, 2)
            g.addWidget(groups, 1, 0, 1, 2)
            g.addWidget(QtWidgets.QLabel("Conditions"), 2, 0)
            g.addWidget(use_bl, 2, 1)
            g.addWidget(conds, 3, 0)
            g.addWidget(base, 3, 1)
            g.setColumnStretch(0, 1)
            g.setColumnStretch(1, 1)
            ll.addWidget(box)
            self.sides[key] = (groups, conds, use_bl, base)
        self.sides["pos"][1].item(min(1, len(self.ds["conditions"]) - 1)).setSelected(True)
        self.sides["neg"][1].item(0).setSelected(True)
        f2 = QtWidgets.QFormLayout()
        self.start = TimeSpinBox(self.times, 2)
        self.end = TimeSpinBox(self.times, 2)
        self.start.setValue(float(self.times[0]))
        self.end.setValue(float(self.times[-1]))
        self.follow = QtWidgets.QCheckBox("Follow the selection of linked displays")
        self.follow.setChecked(True)
        self.norm = QtWidgets.QCheckBox("Normalize maps (GFP = 1)")
        self.norm.setChecked(bool(prj.options["normalize"]))
        self.runs = QtWidgets.QSpinBox()
        self.runs.setRange(100, 100000)
        self.runs.setSingleStep(1000)
        self.runs.setValue(int(prj.options["n_runs"]))
        f2.addRow(f"Window start ({self.unit}):", self.start)
        f2.addRow(f"Window end ({self.unit}):", self.end)
        f2.addRow(self.follow)
        f2.addRow(self.norm)
        f2.addRow("TANOVA runs:", self.runs)
        self.trange = QtWidgets.QDoubleSpinBox()
        self.trange.setRange(1, 100)
        self.trange.setDecimals(0)
        self.trange.setValue(5)
        self.trange.setToolTip("Constant colour scale of all t-maps (+/- this value); contour lines are drawn "
                               "at every integer t")
        self.trange.valueChanged.connect(self._trange_changed)
        f2.addRow("t-map colour scale +/-:", self.trange)
        ll.addLayout(f2)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Compute")
        b.setDefault(True)
        b.clicked.connect(lambda: self.compute(log=True))
        row.addWidget(b)
        b2 = QtWidgets.QPushButton("Export table...")
        b2.clicked.connect(self._export)
        row.addWidget(b2)
        ll.addLayout(row)
        ll.addStretch(1)
        main.addWidget(left)

        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.info = QtWidgets.QLabel("Select the two sides of the contrast and press Compute.")
        self.info.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        rl.addWidget(self.info)
        w, self.canvas = canvas_with_toolbar(right, (9, 6))
        rl.addWidget(w, 3)
        self.table = QtWidgets.QTableWidget()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        rl.addWidget(self.table, 1)
        main.addWidget(right, 1)
        self._fill_groups()
        self._yoke_connect()

    def _fill_groups(self):
        name = self.group_by.currentData()
        fac = next((f for f in self.ds["between"] if f["name"] == name), None)
        for key in ("pos", "neg"):
            lst = self.sides[key][0]
            lst.clear()
            if fac is None:
                lst.addItem("All subjects")
                lst.item(0).setSelected(True)
                lst.setEnabled(False)
            else:
                lst.setEnabled(True)
                for v, lab in zip(np.ravel(fac["level_values"]), fac["level_labels"]):
                    it = QtWidgets.QListWidgetItem(str(lab))
                    it.setData(QtCore.Qt.UserRole, float(v))
                    lst.addItem(it)
                lst.item(0).setSelected(True)

    def _spec(self, key):
        groups, conds, use_bl, base = self.sides[key]
        spec = {"conditions": [i.text() for i in conds.selectedItems()]}
        if self.group_by.currentData() is not None:
            spec["groups"] = [i.data(QtCore.Qt.UserRole) for i in groups.selectedItems()]
        if use_bl.isChecked():
            spec["baseline"] = [i.text() for i in base.selectedItems()]
        return spec

    def _trange_changed(self, v):
        self.emit_option("t_range", float(v))
        if self.res is not None:
            self._draw()

    def apply_option(self, name, value):
        if name == "t_range":
            self.trange.blockSignals(True)
            self.trange.setValue(float(value))
            self.trange.blockSignals(False)
            if self.res is not None:
                self._draw()

    def apply_time(self, t0, t1):
        if self.follow.isChecked():
            self.start.setValue(t0)
            self.end.setValue(t1)
            if self.res is not None:
                self.compute(log=False, quiet=True)

    def compute(self, log=True, quiet=False):
        try:
            self.res = self.prj.compute_contrast(
                self.nid, self._spec("pos"), self._spec("neg"), self.start.value(), self.end.value(),
                self.norm.isChecked(), self.group_by.currentData(), self.runs.value(), log=log)
        except RaguError as e:
            if not quiet:
                error(self, e)
            return
        self._draw()

    def _draw(self):
        r = self.res
        mont = self.ds.get("montage")
        labels = mont["labels"] if mont else [f"E{i + 1}" for i in range(len(r["t"]))]
        fig = self.canvas.figure
        fig.clf()
        axs = fig.subplots(2, 3)
        mscale = np.nanmax(np.abs(np.r_[r["mean_pos"], r["mean_neg"], r["diff"]]))
        tscale = float(self.trange.value())
        diff_title = "Difference (+ \u2212 \u2212)"
        for ax, m, ttl, sc, st in ((axs[0, 0], r["mean_pos"], "Mean positive", mscale, None),
                                   (axs[0, 1], r["mean_neg"], "Mean negative", mscale, None),
                                   (axs[0, 2], r["diff"], diff_title, mscale, None),
                                   (axs[1, 0], r["t_pos"], "t positive vs 0", tscale, 1.0),
                                   (axs[1, 1], r["t_neg"], "t negative vs 0", tscale, 1.0),
                                   (axs[1, 2], r["t"], f"t contrast (df = {r['df']})", tscale, 1.0)):
            draw_map(ax, m, mont, scale=sc, show_electrodes=True, title=ttl, fontsize=9, step=st)
        fig.text(0.01, 0.97, f"Map scale \u00b1{mscale:.3g}", fontsize=8)
        fig.text(0.01, 0.005, f"t-maps: constant colour scale \u00b1{tscale:g}, contour lines at every t = 1 "
                 "(thick line: t = 0)", fontsize=8)
        imax, imin = int(np.argmax(r["t"])), int(np.argmin(r["t"]))
        self.info.setText(
            f"<b>{'Paired' if r['paired'] else 'Unpaired'} contrast</b>, n = {r['n_pos']}"
            + ("" if r["paired"] else f" vs {r['n_neg']}") + f", window {r['window'][0]:g} to "
            f"{r['window'][1]:g} {self.unit}{', normalized' if r['normalized'] else ''} &nbsp;|&nbsp; "
            f"t-max {r['t'][imax]:.3f} at {labels[imax]}, t-min {r['t'][imin]:.3f} at {labels[imin]} "
            f"&nbsp;|&nbsp; <b>TANOVA p {p_is(r['p_tanova'])}</b> ({r['n_runs']} runs)"
            + ((f" &nbsp;|&nbsp; <span style='color:#a05a00'><b>residual</b>: {100 * r['remaining']:.0f}% of the "
                "contrast is not part of the removed effects</span>") if r.get("residual_of") else ""))
        fig.tight_layout(rect=(0, 0.03, 1, 0.96))
        self.canvas.draw_idle()
        rows = [("Mean +", r["mean_pos"]), ("Mean −", r["mean_neg"]), ("Difference", r["diff"]),
                ("t +", r["t_pos"]), ("t −", r["t_neg"]), ("t contrast", r["t"])]
        self.table.clear()
        self.table.setRowCount(len(rows))
        self.table.setColumnCount(len(labels))
        self.table.setHorizontalHeaderLabels(list(labels))
        self.table.setVerticalHeaderLabels([a for a, _ in rows])
        for i, (_, v) in enumerate(rows):
            for j, x in enumerate(v):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem(f"{x:.4g}"))
        self.table.resizeColumnsToContents()

    def _export(self):
        if self.res is None:
            error(self, "Compute the contrast first.")
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export contrast", "", "CSV (*.csv)")
        if not fn:
            return
        mont = self.ds.get("montage")
        r = self.res
        labels = mont["labels"] if mont else [f"E{i + 1}" for i in range(len(r["t"]))]
        with open(fn, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["", *labels])
            for name, key in (("Mean +", "mean_pos"), ("Mean -", "mean_neg"), ("Difference", "diff"),
                              ("t +", "t_pos"), ("t -", "t_neg"), ("t contrast", "t")):
                w.writerow([name, *[f"{x:.6g}" for x in r[key]]])
            w.writerow([])
            w.writerow(["paired", r["paired"], "df", r["df"], "TANOVA p", r["p_tanova"], "runs", r["n_runs"],
                        "window", *r["window"]])


# ---------------------------------------------------------------------------
FEATURE_SHORT = {"Centre of gravity": "COG", "Area under curve": "AUC", "Mean GFP": "Mean\nGFP"}


class MicrostateView(BaseView):
    """Microstate maps (maps node) or a microstate statistics result (statistics node):
    maps, their assignment to the cell grand means, and the p-values."""
    kind = "microstates"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        self.node = prj.node(nid)
        self.is_stats = self.node.kind == "microstate_stats"
        self.maps_node = prj.maps_node_of(nid)
        self.ms = self.maps_node.results["microstates"]
        self.tests = (list(self.node.results["tests"]) if "tests" in self.node.results else [self.node.results]) \
            if self.is_stats else []
        self.data = prj.data_node_of(nid).data
        self.ds = prj.dataset(nid)
        self.times = prj.times(nid)
        self.unit = self.ds["unit"]
        self.sel = None
        lay = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel(f"<b>{self.node.name}</b> &nbsp; Number of maps:"))
        self.kbox = QtWidgets.QComboBox()
        if self.is_stats:
            self.kbox.addItem(str(int(self.tests[0]["k"])), int(self.tests[0]["k"]))
            self.kbox.setEnabled(False)
        else:
            for e in self.ms["map_sets"]:
                self.kbox.addItem(str(int(e["k"])), int(e["k"]))
            self.kbox.setCurrentIndex(max(0, self.kbox.findData(int(self.ms["selected_k"]))))
        self.kbox.currentIndexChanged.connect(self._k_changed)
        bar.addWidget(self.kbox)
        bar.addStretch(1)
        self.b_export = QtWidgets.QPushButton("Export features...")
        self.b_export.setToolTip("Write the features of every cell and class (with confidence intervals, if "
                                 "computed) to a CSV table")
        self.b_export.clicked.connect(self._export_features)
        self.b_export.setVisible(self.is_stats)
        self.b_export.setEnabled(False)
        bar.addWidget(self.b_export)
        if not self.is_stats:
            b = QtWidgets.QPushButton("Save maps...")
            b.setToolTip("Save all map sets of this node as CSV text (can be loaded again with "
                         "Analyze \u2192 Identify Microstate Maps)")
            b.clicked.connect(self._save_maps)
            bar.addWidget(b)
        lay.addLayout(bar)
        self.info = QtWidgets.QLabel()
        self.info.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        lay.addWidget(self.info)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        lay.addWidget(split, 1)
        w, self.canvas = canvas_with_toolbar(None, (9, 7))
        split.addWidget(w)
        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.table_label = QtWidgets.QLabel()
        self.table_label.setWordWrap(False)
        rl.addWidget(self.table_label)
        self.table = QtWidgets.QTableWidget()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.cellClicked.connect(self._cell_clicked)
        rl.addWidget(self.table, 1)
        w2, self.bcanvas = canvas_with_toolbar(None, (4, 3))
        rl.addWidget(w2, 1)
        split.addWidget(right)
        split.setSizes([800, 420])
        if not self.is_stats:
            right.setVisible(False)
        self.cursor_art = []
        self.assign_axes = []
        self._install_picker(self.canvas, lambda: self.assign_axes, lambda: self.times, self._picked)
        self._redraw()
        self.canvas.resized.connect(self._on_resized)
        self._yoke_connect()

    def _on_resized(self):
        """The factor headers are placed in points: lay the figure out again for the new size."""
        if tuple(self.canvas.figure.get_size_inches()) != getattr(self, "_layout_size", None):
            self._redraw()

    def _export_features(self):
        run = self._run()
        if run is None:
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export microstate features", "", "CSV table (*.csv)")
        if not fn:
            return
        if not fn.lower().endswith((".csv", ".txt")):
            fn += ".csv"
        try:
            msa.write_features_table(fn, run, self.unit)
        except OSError as e:
            error(self, e)
            return
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(f"Saved {fn}", 5000)

    def _save_maps(self):
        win = self.window()
        if hasattr(win, "ms_save"):
            win.ms_save(self.maps_node.id)
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save microstate maps", "", "CSV text (*.csv)")
        if fn:
            try:
                self.prj.save_microstate_maps(self.maps_node.id, fn if fn.lower().endswith((".csv", ".txt"))
                                              else fn + ".csv")
            except RaguError as e:
                error(self, e)

    def _k_changed(self, _):
        if self.is_stats:
            return
        k = self.kbox.currentData()
        if k is not None and int(k) != int(self.ms["selected_k"]):
            try:
                self.prj.select_microstate_k(self.maps_node.id, int(k))
            except RaguError as e:
                error(self, e)
        self._redraw()

    def _run(self):
        # one effect per statistics node
        return self.tests[0] if self.is_stats else None

    # ---- drawing
    def _redraw(self):
        run = self._run()
        prm = self.ms["params"]
        if run is not None:
            maps = np.asarray(run["maps"], float)
            term, frames = run["term"], run["frames"]
            smooth, b, pen = run["smooth"], run["b_frames"], run["besag"]
            flt = run.get("filter")
        else:
            flt = None
            maps = self.prj.microstate_maps(self.maps_node.id, self.kbox.currentData())
            term = prm.get("term", [])
            frames = prm.get("frames") or [0, self.times.size - 1]
            smooth, b, pen = prm.get("smooth", False), prm.get("b_frames", 3), prm.get("besag", 0.5)
        f0, f1 = int(frames[0]), int(frames[1])
        try:
            erps, labels = msa.cell_erps(self.data, term, self.ds["within"], self.ds["between"],
                                         self.ds["include"], filters=flt)
        except ValueError as e:
            error(self, e)
            return
        lab, fit, gfp = msa.fit_maps(erps, maps, f0, f1, smooth, b, pen)
        ev = msa.explained_variance(erps, lab, maps)
        k = maps.shape[0]
        ftxt = dsg.filter_label(flt, list(self.ds["within"]) + list(self.ds["between"])) if flt else ""
        self.info.setText(f"{k} maps; cells: {dsg.term_label(term) or 'all data'}"
                          + (f" (data restricted to {ftxt})" if ftxt else "") + "; window "
                          f"{self.times[f0]:g} to {self.times[f1]:g} {self.unit}; smoothing: "
                          + (f"on (half-width {b} frames, Besag factor {pen:g})" if smooth else "off")
                          + f"; mean spatial correlation of the data with the assigned maps: {100 * ev:.1f}%")
        fig = self.canvas.figure
        fig.clf()
        self._layout_size = tuple(fig.get_size_inches())
        n = erps.shape[0]
        # explained GFP: GFP of the model (assigned map scaled by its fit) = fit / sqrt(E)
        expl = np.clip(fit, 0, None)
        # layout: groups (between factors) in columns, conditions (within factors) in rows
        bnames = [f["name"] for f in self.ds["between"]]
        wnames = [f["name"] for f in self.ds["within"]]
        grouped = any((b + "=") in labels[0] or ("\u00b1" + b) in labels[0] or (b + "+") in labels[0]
                      for b in bnames) if labels else False
        if n > 1 and grouped:
            # between factors would be rows by default -> transpose: groups in columns
            rtit, ctit, pos, li = cell_layout(labels, wnames, bnames + ["\u00b1" + b for b in bnames],
                                              transpose=True, info=True)
        else:
            dims, keys = hdr.dims_keys(labels)
            rtit, ctit, pos = list(labels), [""], {c: (c, 0) for c in range(n)}
            li = {"rows": dims, "rk": keys, "cols": [], "ck": [()]}
        nr, nc = len(rtit), len(ctit)
        lpad = 34.0                                   # room for the y tick labels and "GFP"
        outer = fig.add_gridspec(2, 1, height_ratios=[1.3, max(1, nr)], hspace=0.25,
                                 left=0.08, right=0.98, top=0.96, bottom=0.07)
        top = outer[0].subgridspec(1, k, wspace=0.1)
        mont = self.ds.get("montage")
        for m in range(k):
            ax = fig.add_subplot(top[0, m])
            draw_map(ax, maps[m], mont, n_grid=36, fontsize=8, title=f"Class {m + 1}")
            ax.title.set_color(MS_COLORS[m % len(MS_COLORS)])
        grid = hdr.header_grid(fig, outer[1], nr, nc, len(li["cols"]), len(li["rows"]), fontsize=8,
                               left_pad=lpad, hspace=0.35, wspace=0.12)
        hgrid = {}
        self.assign_axes = []
        t = self.times
        dt = t[1] - t[0] if t.size > 1 else 1
        ymax = np.nanmax(gfp) * 1.05 if np.isfinite(gfp).any() else 1
        first = None
        for c in range(n):
            r, col = pos[c]
            ax = fig.add_subplot(grid[r, col], sharex=first, sharey=first)
            first = first or ax
            self.assign_axes.append(ax)
            hgrid[(r, col)] = ax
            # coloured areas: GFP explained by the model (one bar per frame, no gaps); black: GFP of the data
            cols = [MS_COLORS[l % len(MS_COLORS)] if l >= 0 else "#ffffff" for l in lab[c]]
            ax.bar(t, expl[c], width=dt, color=cols, edgecolor=cols, linewidth=0.6, align="center",
                   antialiased=False)
            ax.plot(t, gfp[c], "-k", lw=0.8)
            ax.set_xlim(t[0] - dt / 2, t[-1] + dt / 2)
            ax.set_ylim(0, ymax)
            if col == 0:
                ax.set_ylabel("GFP", fontsize=7)
            if r == nr - 1:
                ax.set_xlabel(self.unit, fontsize=8)
            ax.tick_params(labelsize=7)
        hdr.grid_headers(fig, hgrid, li["rows"], li["rk"], li["cols"], li["ck"], fontsize=8,
                         left_pad=lpad)
        self.cursor_art = []
        self._draw_cursor()
        self._fill_table(run)

    def _fill_table(self, run):
        self.table.clear()
        fig = self.bcanvas.figure
        fig.clf()
        self.bcanvas.draw_idle()
        if run is None:
            self.table_label.setText("Run Microstate statistics to obtain p-values.")
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            return
        p = np.asarray(run["p"], float)
        k = p.shape[0]
        thr = float(run.get("threshold", 0.05))
        ci = run.get("ci")
        self.table_label.setText(f"<b>p-values</b> – {dsg.term_label(run['term'])} ({int(run['n_runs'])} "
                                 "runs); click a cell to show the feature per cell"
                                 + (f" with {100 * float(ci['level']):g}% confidence intervals" if ci is not None
                                    else ""))
        self.b_export.setEnabled(True)
        self.table.setRowCount(k)
        self.table.setColumnCount(len(msa.FEATURES))
        self.table.setHorizontalHeaderLabels([FEATURE_SHORT.get(f, f) for f in msa.FEATURES])
        for j, f in enumerate(msa.FEATURES):
            self.table.horizontalHeaderItem(j).setToolTip(f)
        self.table.setVerticalHeaderLabels([f"Class {m + 1}" for m in range(k)])
        for m in range(k):
            for j in range(len(msa.FEATURES)):
                v = p[m, j]
                it = QtWidgets.QTableWidgetItem(pfmt(v))
                if np.isfinite(v) and v < thr:
                    it.setBackground(QtGui.QColor(170, 230, 170))
                self.table.setItem(m, j, it)
            self.table.verticalHeaderItem(m).setForeground(QtGui.QColor(MS_COLORS[m % len(MS_COLORS)]))
        # all columns equally wide, sharing the width of the table
        hh = self.table.horizontalHeader()
        hh.setMinimumSectionSize(30)
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)

    def _bar_grouping(self, labels):
        """Split cell labels into (grouping factor, its levels, panels).

        The grouping factor is the first between factor among the cell factors, otherwise the
        first within factor. ``panels`` lists (label, {level: cell index}) for every combination
        of the remaining factors (the positions on the x-axis of the bar graph). None if the cells have no factor structure.
        """
        parsed = []
        for lab in labels:
            parts = [x.split("=", 1) for x in lab.split(" | ")]
            if not all(len(x) == 2 for x in parts):
                return None
            parsed.append([(a.strip(), b.strip()) for a, b in parts])
        names = [a for a, _ in parsed[0]]
        if any([a for a, _ in q] != names for q in parsed):
            return None
        order = [f["name"] for f in self.ds["between"]] + [f["name"] for f in self.ds["within"]]
        cand = [n for n in order if n in names]
        if not cand:
            return None
        g = cand[0]
        gi = names.index(g)
        levels, panels = [], {}
        for c, q in enumerate(parsed):
            lev = q[gi][1]
            if lev not in levels:
                levels.append(lev)
            rest = " | ".join(f"{a}={b}" for k, (a, b) in enumerate(q) if k != gi)
            panels.setdefault(rest, {})[lev] = c
        return g, levels, list(panels.items())

    def _cell_clicked(self, m, j):
        """Bar graph of the clicked feature of the clicked class in every cell of the effect.

        Bar colour: level of the first between factor of the effect, otherwise of its first
        within factor. Position on the x-axis: combination of the levels of the other factors.
        """
        run = self._run()
        if run is None:
            return
        F = np.asarray(run["cell_features"], float)          # cells x classes x features
        labels = list(run["cell_labels"])
        vals = F[:, m, j]
        ci = run.get("ci")
        if ci is not None and list(ci["cell_labels"]) == labels:
            lo = np.asarray(ci["lower"], float)[:, m, j]
            hi = np.asarray(ci["upper"], float)[:, m, j]

            def ci_lines(ax, xs, cells, w):
                """Interval as a vertical line with caps (drawn at its bounds, also if the observed value
                lies outside it)."""
                for x, c in zip(xs, cells):
                    if np.isfinite(lo[c]) and np.isfinite(hi[c]):
                        ax.plot([x, x], [lo[c], hi[c]], color="k", lw=1.0, zorder=3)
                        ax.plot([x - w, x + w], [lo[c]] * 2, color="k", lw=1.0, zorder=3)
                        ax.plot([x - w, x + w], [hi[c]] * 2, color="k", lw=1.0, zorder=3)
            outside = int(np.sum(np.isfinite(vals) & np.isfinite(lo)
                                 & ((vals < lo - 1e-12) | (vals > hi + 1e-12))))
        else:
            ci = None
        pv = float(np.asarray(run["p"], float)[m, j])
        unit = self.unit if j in (0, 1, 2, 4) else ""
        fig = self.bcanvas.figure
        fig.clf()
        ax = fig.add_subplot(111)
        grp = self._bar_grouping(labels) if len(labels) > 1 else None
        if grp is None:                                      # single cell or no factor structure
            x = np.arange(vals.size)
            ax.bar(x, np.nan_to_num(vals), 0.7, color=MS_COLORS[m % len(MS_COLORS)], zorder=2)
            if ci is not None:
                ci_lines(ax, x, np.arange(vals.size), 0.12)
            ax.set_xticks(x)
            ax.set_xticklabels(labels, rotation=30 if len(labels) > 3 else 0,
                               ha="right" if len(labels) > 3 else "center", fontsize=7)
        else:
            gname, levels, positions = grp
            cmap = matplotlib.colormaps["tab10"]
            nl = len(levels)
            width = 0.8 / nl
            for li, lev in enumerate(levels):
                xs, ys, cs = [], [], []
                for xi, (_, cells) in enumerate(positions):
                    c = cells.get(lev)
                    if c is not None:
                        xs.append(xi - 0.4 + width * (li + 0.5))
                        ys.append(np.nan_to_num(vals[c]))
                        cs.append(c)
                ax.bar(xs, ys, width * 0.92, color=cmap(li % 10), label=lev, zorder=2)
                if ci is not None and cs:
                    ci_lines(ax, xs, cs, width * 0.18)
            x = np.arange(len(positions))
            ax.set_xticks(x)
            xl = [pt for pt, _ in positions]
            if any(xl):
                dims, keys = hdr.dims_keys(xl)
                hdr.axis_headers(ax, dims, keys, list(x), fontsize=7)
            else:
                ax.set_xticklabels([""] * len(xl))
            ax.set_xlim(-0.6, len(positions) - 0.4)
            ax.legend(fontsize=7, title=hdr.factor_name(gname), title_fontsize=7, loc="upper left",
                      bbox_to_anchor=(1.0, 1.0), frameon=False)
        ax.set_ylabel(f"{msa.FEATURES[j]}" + (f" ({unit})" if unit else ""), fontsize=8)
        ax.grid(axis="y", color="#e6e6e6", zorder=0)
        title = f"Class {m + 1}: {msa.FEATURES[j]}, {dsg.term_label(run['term'])}"
        if np.isfinite(pv):
            title += f" (p {p_is(pv)})"
        if len(labels) == 1:
            title += "\n(feature of all data; the test uses leave-one-out values)"
        if ci is not None:
            title += f"\nlines: {100 * float(ci['level']):g}% bootstrap confidence intervals " \
                     f"({int(ci['n_boot'])} samples)"
            if outside:
                title += f"\nobserved value outside the interval in {outside} cell(s): " \
                         "biased bootstrap distribution (see Help)"
        ax.set_title(title, fontsize=9, color=MS_COLORS[m % len(MS_COLORS)])
        ax.tick_params(labelsize=7)
        fig.tight_layout()
        self.bcanvas.draw_idle()

    # ---- linked cursor
    def _draw_cursor(self):
        _remove_artists(self.cursor_art)
        self.cursor_art = []
        if self.sel is not None:
            t = self.times
            i0, i1 = self.sel
            for ax in self.assign_axes:
                if i0 == i1:
                    self.cursor_art.append(ax.axvline(t[i0], color="k", lw=1))
                else:
                    self.cursor_art.append(ax.axvspan(t[i0], t[i1], color="k", alpha=0.15))
        self.canvas.draw_idle()

    def _picked(self, i0, i1, _ax):
        self.sel = (i0, i1)
        self._draw_cursor()
        self.emit_time(self.times[i0], self.times[i1])

    def apply_time(self, t0, t1):
        self.sel = (_nearest(self.times, t0), _nearest(self.times, t1))
        self._draw_cursor()


# ---------------------------------------------------------------------------
class RunInfoView(BaseView):
    """Information node of an analysis (TANOVA, GFP, microstate statistics, TCT): its parameters and
    editable notes (stored in the project)."""
    kind = "info"

    def __init__(self, prj, nid, parent=None, yoke=None):
        super().__init__(prj, nid, parent, yoke)
        from .dialogs_data import run_info_html
        lay = QtWidgets.QVBoxLayout(self)
        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.text = QtWidgets.QTextBrowser()
        self.text.setOpenExternalLinks(False)
        self.text.setHtml(run_info_html(prj, nid))
        split.addWidget(self.text)
        box = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(QtWidgets.QLabel("<b>Notes</b> (saved with the project)"))
        self.notes = QtWidgets.QPlainTextEdit()
        self.notes.setPlaceholderText("Notes on this analysis, e.g. its purpose or the interpretation of the results")
        self.notes.setPlainText(str(prj.node(nid).params.get("notes", "") or ""))
        bl.addWidget(self.notes)
        split.addWidget(box)
        split.setSizes([500, 200])
        lay.addWidget(split)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self.save_notes)
        self.notes.textChanged.connect(self._timer.start)
        self._yoke_connect()

    def save_notes(self):
        if self.nid not in self.prj.nodes:
            return
        before = self.prj.modified
        self.prj.set_notes(self.nid, self.notes.toPlainText())
        if self.prj.modified != before:
            win = self.window()
            if hasattr(win, "_update_title"):
                win._update_title()

    def hideEvent(self, ev):
        if self._timer.isActive():
            self._timer.stop()
            self.save_notes()
        super().hideEvent(ev)
