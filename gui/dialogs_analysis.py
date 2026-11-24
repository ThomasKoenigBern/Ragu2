"""Dialogs of the 'Analysis and Results' menu."""
from __future__ import annotations

import html

from PySide6 import QtCore, QtGui, QtWidgets

from ..core import design as dsg
from .common import ask, error, ok_cancel


class OptionsDialog(QtWidgets.QDialog):
    def __init__(self, parent, options: dict, unit: str, t_range=None):
        super().__init__(parent)
        self.setWindowTitle("Randomization options")
        lay = QtWidgets.QFormLayout(self)
        self.runs = QtWidgets.QSpinBox()
        self.runs.setRange(2, dsg.N_PERMUTATIONS + 1)
        self.runs.setSingleStep(500)
        self.runs.setValue(int(options["n_runs"]))
        self.runs.setToolTip("Number of randomization runs including the observed data. "
                             f"At most {dsg.N_PERMUTATIONS} stored permutations are available.")
        self.norm = QtWidgets.QCheckBox("Normalize all maps to GFP = 1 (topographic tests only)")
        self.norm.setChecked(bool(options["normalize"]))
        self.thr = QtWidgets.QDoubleSpinBox()
        self.thr.setDecimals(4)
        self.thr.setRange(0.0001, 0.5)
        self.thr.setSingleStep(0.01)
        self.thr.setValue(float(options["threshold"]))
        self.whole = QtWidgets.QCheckBox("Whole epoch")
        self.ws = QtWidgets.QDoubleSpinBox()
        self.we = QtWidgets.QDoubleSpinBox()
        for w in (self.ws, self.we):
            w.setRange(-1e9, 1e9)
            w.setDecimals(3)
        if t_range is not None:
            self.ws.setValue(t_range[0])
            self.we.setValue(t_range[1])
        if options.get("window_start") is not None:
            self.ws.setValue(options["window_start"])
        if options.get("window_end") is not None:
            self.we.setValue(options["window_end"])
        self.whole.setChecked(options.get("window_start") is None and options.get("window_end") is None)
        self.whole.toggled.connect(self._toggle)
        self.mean = QtWidgets.QCheckBox("Average the data across the analysis window")
        self.mean.setChecked(bool(options["mean_interval"]))
        lay.addRow("Randomization runs:", self.runs)
        lay.addRow(self.norm)
        lay.addRow("p threshold:", self.thr)
        lay.addRow("Analysis window:", self.whole)
        lay.addRow(f"Window start ({unit}):", self.ws)
        lay.addRow(f"Window end ({unit}):", self.we)
        lay.addRow(self.mean)
        lay.addRow(QtWidgets.QLabel("Options apply to analyses started afterwards; they are stored with "
                                    "every result."))
        lay.addRow(ok_cancel(self))
        self._toggle()

    def _toggle(self):
        on = not self.whole.isChecked()
        self.ws.setEnabled(on)
        self.we.setEnabled(on)

    def accept(self):
        if not self.whole.isChecked() and self.we.value() < self.ws.value():
            error(self, "The window must end after it starts.")
            return
        super().accept()

    def values(self) -> dict:
        whole = self.whole.isChecked()
        return {"n_runs": self.runs.value(), "normalize": self.norm.isChecked(), "threshold": self.thr.value(),
                "window_start": None if whole else self.ws.value(),
                "window_end": None if whole else self.we.value(), "mean_interval": self.mean.isChecked()}


class EffectsDialog(QtWidgets.QDialog):
    """Selection of the effects of a TANOVA, GFP or microstate analysis (the same dialog for all).

    Any number of factors / factor combinations can be ticked; each creates its own node.
    Factors that are not modelled by any ticked effect can be used as filters: the analysis
    is then restricted to the ticked levels of these factors (e.g. only Day 1 of a
    Day x Condition design when only Condition is tested).
    """
    TITLES = {"topographic": "Topographic tests (TANOVA)", "gfp": "GFP tests",
              "microstates": "Microstate statistics"}

    def __init__(self, parent, prj, nid: str, analysis: str):
        super().__init__(parent)
        self.prj, self.nid, self.analysis = prj, nid, analysis
        self.is_test = analysis in ("topographic", "gfp")
        title = self.TITLES[analysis]
        self.setWindowTitle(title)
        self.resize(860, 700)
        lay = QtWidgets.QVBoxLayout(self)
        node = prj.node(nid)
        o = prj.options
        head = f"<b>{title}</b> on <i>{html.escape(node.name)}</i>. Every selected effect creates its own node."
        if self.is_test:
            win = "whole epoch" if o["window_start"] is None and o["window_end"] is None else \
                f"{o['window_start']} to {o['window_end']}"
            norm = node.params.get("normalize") if node.is_test else o["normalize"]
            head += (f"<br>Options: {o['n_runs']} runs, threshold {o['threshold']:g}, window: {win}"
                     + (f", normalized: {'yes' if norm else 'no'}" if analysis == "topographic" else "")
                     + (", averaged over window" if o["mean_interval"] else ""))
        top = QtWidgets.QLabel(head)
        top.setWordWrap(True)
        lay.addWidget(top)

        # ---- effects
        ds = prj.dataset(nid)
        self.types = {f["name"]: ("within", f["type"]) for f in ds["within"]}
        self.types.update({f["name"]: ("between", f["type"]) for f in ds["between"]})
        h = QtWidgets.QHBoxLayout()
        lay.addLayout(h, 3)
        v1 = QtWidgets.QVBoxLayout()
        v1.addWidget(QtWidgets.QLabel("Effects (tick one or several):"))
        self.avail = QtWidgets.QListWidget()
        v1.addWidget(self.avail)
        row = QtWidgets.QHBoxLayout()
        for txt, val in (("All", True), ("None", False)):
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(lambda _=False, v=val: self._check_all(v))
            row.addWidget(b)
        row.addStretch(1)
        v1.addLayout(row)
        h.addLayout(v1, 1)
        v2 = QtWidgets.QVBoxLayout()
        v2.addWidget(QtWidgets.QLabel("Selected effects, in the order of the new nodes:"))
        self.seq = QtWidgets.QListWidget()
        v2.addWidget(self.seq)
        row = QtWidgets.QHBoxLayout()
        for txt, d in (("Up", -1), ("Down", 1)):
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(lambda _=False, d=d: self._move(d))
            row.addWidget(b)
        row.addStretch(1)
        v2.addLayout(row)
        h.addLayout(v2, 1)

        self.r_seq = self.r_sep = None
        if self.is_test:
            gb = QtWidgets.QGroupBox("Node structure")
            gl = QtWidgets.QVBoxLayout(gb)
            self.r_seq = QtWidgets.QRadioButton("Sequence: each effect is tested on the residual of the previous "
                                                "one (the new nodes form a chain)")
            self.r_sep = QtWidgets.QRadioButton("Separate: every effect is tested on the data of the selected "
                                                "node (the new nodes are siblings)")
            self.r_seq.setChecked(True)
            for r in (self.r_seq, self.r_sep):
                r.toggled.connect(lambda _: self._update())
                gl.addWidget(r)
            lay.addWidget(gb)

        # ---- filters
        self.inherited = {f["factor"]: set(f["levels"]) for f in prj.node_filter(nid)}
        fb = QtWidgets.QGroupBox("Filter: restrict the analysis to levels of factors that are not modelled")
        fl = QtWidgets.QGridLayout(fb)
        self.filter_rows = {}
        facs = prj.filterable_factors(nid)
        for r, f in enumerate(facs):
            name = QtWidgets.QLabel(f"{f['name']} ({'w' if f['side'] == 'within' else 'b'}):")
            fl.addWidget(name, r, 0)
            box = QtWidgets.QHBoxLayout()
            checks = []
            inh = self.inherited.get(f["name"])
            for v, lab in f["levels"]:
                cb = QtWidgets.QCheckBox(lab)
                ok = inh is None or v in inh
                cb.setChecked(ok)
                cb.setProperty("inherited_out", not ok)
                cb.toggled.connect(lambda _: self._update())
                box.addWidget(cb)
                checks.append((v, cb))
            box.addStretch(1)
            w = QtWidgets.QWidget()
            w.setLayout(box)
            box.setContentsMargins(0, 0, 0, 0)
            fl.addWidget(w, r, 1)
            note = QtWidgets.QLabel()
            note.setStyleSheet("color: #666")
            fl.addWidget(note, r, 2)
            self.filter_rows[f["name"]] = (name, checks, note)
        fl.setColumnStretch(1, 1)
        if not facs:
            fl.addWidget(QtWidgets.QLabel("(no categorical factors in the design)"), 0, 0)
        if self.inherited:
            lab = QtWidgets.QLabel("The selected node is restricted to "
                                   + html.escape(prj.filter_description(nid, prj.node_filter(nid)))
                                   + "; this restriction is kept.")
            lab.setWordWrap(True)
            fl.addWidget(lab, len(facs) + 1, 0, 1, 3)
        lay.addWidget(fb)
        self.filter_text = QtWidgets.QLabel()
        self.filter_text.setWordWrap(True)
        lay.addWidget(self.filter_text)

        self.extra = QtWidgets.QVBoxLayout()
        lay.addLayout(self.extra)
        self.warn = QtWidgets.QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color: #b00000")
        lay.addWidget(self.warn)
        lay.addWidget(ok_cancel(self))

        self._order = []
        for term in prj.available_terms(nid):
            if analysis == "microstates" and any(self.types[t] == ("within", dsg.CONTINUOUS) for t in term):
                continue          # not supported by the microstate statistics
            it = QtWidgets.QListWidgetItem(self._label(term))
            it.setData(QtCore.Qt.UserRole, list(term))
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Unchecked)
            if any(t in self.inherited for t in term):
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEnabled)
                it.setToolTip("The selected node is restricted to some levels of this factor.")
            self.avail.addItem(it)
        self.avail.itemChanged.connect(self._item_changed)
        self.avail.itemDoubleClicked.connect(self._toggle_item)
        self._update()

    # ---------------------------------------------------------------- effects
    def _label(self, term):
        parts = []
        for t in term:
            side, ft = self.types[t]
            parts.append(f"{t} ({'w' if side == 'within' else 'b'}{', cont' if ft == dsg.CONTINUOUS else ''})")
        return " \u00d7 ".join(parts)

    def _toggle_item(self, it):
        if it.flags() & QtCore.Qt.ItemIsEnabled:
            it.setCheckState(QtCore.Qt.Unchecked if it.checkState() == QtCore.Qt.Checked else QtCore.Qt.Checked)

    def _check_all(self, on):
        self.avail.blockSignals(True)
        for i in range(self.avail.count()):
            it = self.avail.item(i)
            if it.flags() & QtCore.Qt.ItemIsEnabled:
                it.setCheckState(QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
        self.avail.blockSignals(False)
        self._sync()

    def _item_changed(self, _it):
        self._sync()

    def _sync(self):
        checked = [tuple(self.avail.item(i).data(QtCore.Qt.UserRole)) for i in range(self.avail.count())
                   if self.avail.item(i).checkState() == QtCore.Qt.Checked]
        self._order = [t for t in self._order if t in checked] + [t for t in checked if t not in self._order]
        cur = self.seq.currentRow()
        self.seq.clear()
        for t in self._order:
            self.seq.addItem(self._label(t))
        self.seq.setCurrentRow(min(cur, self.seq.count() - 1))
        self._update()

    def _move(self, d):
        r = self.seq.currentRow()
        if r < 0 or not (0 <= r + d < len(self._order)):
            return
        self._order[r], self._order[r + d] = self._order[r + d], self._order[r]
        self._sync()
        self.seq.setCurrentRow(r + d)

    def terms(self):
        return [list(t) for t in self._order]

    def sequential(self) -> bool:
        return bool(self.r_seq is not None and self.r_seq.isChecked())

    # ---------------------------------------------------------------- filters
    def filters(self) -> dict:
        """{factor: [kept level values]} of the enabled filter rows that exclude a level."""
        out = {}
        used = self._used()
        for name, (_, checks, _) in self.filter_rows.items():
            if name in used:
                continue
            kept = [v for v, cb in checks if cb.isChecked()]
            if len(kept) < len(checks):
                out[name] = kept
        return out

    def _used(self):
        return {f for t in self._order for f in t}

    def _update(self):
        used = self._used()
        for name, (lab, checks, note) in self.filter_rows.items():
            modelled = name in used
            for v, cb in checks:
                cb.setEnabled(not modelled and not cb.property("inherited_out"))
            lab.setEnabled(not modelled)
            note.setText("modelled by a selected effect" if modelled else "")
        flt = self.filters()
        txt = self.prj.filter_description(self.nid, flt) if flt else ""
        self.filter_text.setText(("<b>Data used:</b> " + html.escape(txt)) if txt else
                                 "<b>Data used:</b> all levels of the factors that are not modelled")
        msgs = []
        for name, kept in flt.items():
            if not kept:
                msgs.append(f"The filter on {name} keeps no level.")
        if self.is_test:
            seen = []
            for t in self._order:
                label = dsg.term_label(t)
                done = self.prj.tests_done_above(self.nid, t, self.analysis, flt)
                if done:
                    msgs.append(f"{label} has already been tested further up the node tree ({done[0].name}).")
                if self.sequential():
                    if any(s > set(t) for s in seen):
                        msgs.append(f"{label} is tested after a higher-order interaction that contains it.")
                    seen.append(set(t))
        self.warn.setText("<br>".join(html.escape(m) for m in msgs))
        self._msgs = msgs

    def accept(self):
        if not self._order:
            error(self, "Tick at least one effect.")
            return
        if any(not kept for kept in self.filters().values()):
            error(self, "Every filter must keep at least one level.")
            return
        if self.is_test and self._msgs and \
                not ask(self, "Warnings:\n\n" + "\n".join(self._msgs) + "\n\nRun the tests anyway?"):
            return
        super().accept()


TestsDialog = EffectsDialog      # name of earlier versions


class TCTDialog(QtWidgets.QDialog):
    """Stratification of the topographic consistency test: groups are the crossing of the
    selected categorical between factors, condition cells the crossing of the selected
    within factors (conditions of a cell are averaged in every subject)."""

    def __init__(self, parent, prj, nid):
        super().__init__(parent)
        self.setWindowTitle("Topographic consistency test")
        self.prj, self.nid = prj, nid
        ds = prj.dataset(nid)
        lay = QtWidgets.QVBoxLayout(self)
        gb = QtWidgets.QGroupBox("Groups: test separately for every combination of the levels of")
        gl = QtWidgets.QVBoxLayout(gb)
        self.bchecks = []
        for f in ds["between"]:
            cb = QtWidgets.QCheckBox(f["name"])
            if f["type"] != dsg.CATEGORICAL:
                cb.setEnabled(False)
                cb.setText(f["name"] + " (continuous, cannot stratify)")
            cb.toggled.connect(self._update)
            gl.addWidget(cb)
            self.bchecks.append((f["name"], cb))
        if not ds["between"]:
            gl.addWidget(QtWidgets.QLabel("(no between subject factors: all subjects form one group)"))
        lay.addWidget(gb)
        wb = QtWidgets.QGroupBox("Conditions")
        wl = QtWidgets.QVBoxLayout(wb)
        self.r_sep = QtWidgets.QRadioButton("Every condition separately")
        self.r_fac = QtWidgets.QRadioButton("Every combination of the levels of the selected within factors "
                                            "(conditions within a combination averaged per subject):")
        self.r_pool = QtWidgets.QRadioButton("All conditions averaged per subject")
        self.r_sep.setChecked(True)
        wl.addWidget(self.r_sep)
        wl.addWidget(self.r_fac)
        self.wchecks = []
        for f in ds["within"]:
            cb = QtWidgets.QCheckBox(f["name"])
            cb.setChecked(True)
            cb.toggled.connect(self._update)
            box = QtWidgets.QHBoxLayout()
            box.addSpacing(24)
            box.addWidget(cb)
            wl.addLayout(box)
            self.wchecks.append((f["name"], cb))
        self.r_fac.setEnabled(bool(ds["within"]))
        wl.addWidget(self.r_pool)
        for r in (self.r_sep, self.r_fac, self.r_pool):
            r.toggled.connect(self._update)
        lay.addWidget(wb)
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        o = prj.options
        lay.addWidget(QtWidgets.QLabel(f"{o['n_runs']} randomization runs, threshold {o['threshold']:g}"
                                       + (", averaged over window" if o["mean_interval"] else "")
                                       + ".\nChange these under Analysis and Results \u2192 Options."))
        self.bb = ok_cancel(self)
        lay.addWidget(self.bb)
        self._update()

    def between(self):
        return [n for n, cb in self.bchecks if cb.isEnabled() and cb.isChecked()]

    def within(self):
        if self.r_sep.isChecked():
            return None
        if self.r_pool.isChecked():
            return []
        return [n for n, cb in self.wchecks if cb.isChecked()]

    def _update(self, *_):
        for _, cb in self.wchecks:
            cb.setEnabled(self.r_fac.isChecked())
        ok = True
        try:
            g, gl, c, cl = self.prj.tct_strata(self.nid, self.between(), self.within())
            sizes = ", ".join(str(len(x)) for x in g)
            txt = (f"{len(g)} group(s) (n = {sizes}) \u00d7 {len(c)} condition cell(s) = "
                   f"{len(g) * len(c)} tests.")
        except Exception as e:     # noqa: BLE001 - shown to the user
            txt, ok = str(e), False
        self.summary.setText(txt)
        b = self.bb.button(QtWidgets.QDialogButtonBox.Ok) if hasattr(self.bb, "button") else None
        if b is not None:
            b.setEnabled(ok)

    def group_by(self):     # earlier interface
        b = self.between()
        return b[0] if b else None
