"""Dialogs of the microstate analysis."""
from __future__ import annotations

import numpy as np
from PySide6 import QtCore, QtWidgets

from ..core import design as dsg
from .common import MplCanvas, error, ok_cancel
from .dialogs_analysis import EffectsDialog


def _term_list(prj, nid, allow_empty, allow_cont_within=True):
    lst = QtWidgets.QListWidget()
    ds = prj.dataset(nid)
    types = {f["name"]: ("w", f["type"]) for f in ds["within"]}
    types.update({f["name"]: ("b", f["type"]) for f in ds["between"]})
    if allow_empty:
        it = QtWidgets.QListWidgetItem("(all data: grand mean across all subjects and conditions)")
        it.setData(QtCore.Qt.UserRole, [])
        lst.addItem(it)
    for term in prj.available_terms(nid):
        if not allow_cont_within and any(types[t] == ("w", dsg.CONTINUOUS) for t in term):
            continue
        txt = " × ".join(f"{t} ({types[t][0]}{', cont' if types[t][1] == dsg.CONTINUOUS else ''})"
                              for t in term)
        it = QtWidgets.QListWidgetItem(txt)
        it.setData(QtCore.Qt.UserRole, list(term))
        lst.addItem(it)
    if lst.count():
        lst.setCurrentRow(0)
    return lst


class SmoothingBox(QtWidgets.QGroupBox):
    def __init__(self, smooth=False, window_ms=20.0, besag=0.5, unit="ms"):
        super().__init__("Temporal smoothing of the microstate labels")
        f = QtWidgets.QFormLayout(self)
        self.on = QtWidgets.QCheckBox("Smooth labels")
        self.on.setChecked(bool(smooth))
        self.win = QtWidgets.QDoubleSpinBox()
        self.win.setRange(0.1, 1e6)
        self.win.setValue(float(window_ms))
        self.win.setToolTip("Total width of the smoothing window; the label of a time point is compared with "
                            "the labels within ± half of this width")
        self.besag = QtWidgets.QDoubleSpinBox()
        self.besag.setDecimals(3)
        self.besag.setRange(0.0, 100.0)
        self.besag.setSingleStep(0.1)
        self.besag.setValue(float(besag))
        self.besag.setToolTip("Non-smoothness penalty (Besag factor); larger values give smoother label sequences")
        f.addRow(self.on)
        f.addRow(f"Window size ({unit}):", self.win)
        f.addRow("Besag factor:", self.besag)
        self.on.toggled.connect(self._en)
        self._en()

    def _en(self):
        self.win.setEnabled(self.on.isChecked())
        self.besag.setEnabled(self.on.isChecked())

    def values(self):
        return self.on.isChecked(), self.win.value(), self.besag.value()


class IdentifyMSDialog(QtWidgets.QDialog):
    def __init__(self, parent, prj, nid):
        super().__init__(parent)
        self.setWindowTitle("Identify microstate maps")
        self.resize(640, 680)
        ds = prj.dataset(nid)
        # defaults: the settings of the most recent maps node below this data node
        kids = [c for c in prj.children(nid) if c.kind == "microstate_maps" and c.params.get("source") == "identified"]
        prev = kids[-1].results["microstates"]["params"] if kids else {}
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel("Cluster the grand-mean ERPs of the cells of this factor combination:"))
        self.terms = _term_list(prj, nid, True)
        lay.addWidget(self.terms, 1)
        f = QtWidgets.QFormLayout()
        self.kmin = QtWidgets.QSpinBox()
        self.kmax = QtWidgets.QSpinBox()
        for w, v in ((self.kmin, prev.get("k_min", 3)), (self.kmax, prev.get("k_max", 8))):
            w.setRange(1, 40)
            w.setValue(int(v))
        kr = QtWidgets.QHBoxLayout()
        kr.addWidget(self.kmin)
        kr.addWidget(QtWidgets.QLabel("to"))
        kr.addWidget(self.kmax)
        f.addRow("Number of maps k from:", kr)
        self.alg = QtWidgets.QComboBox()
        self.alg.addItem("k-means (polarity sensitive)", "kmeans")
        self.alg.addItem("AAHC (polarity sensitive)", "aahc")
        self.alg.setCurrentIndex(1 if prev.get("algorithm") == "aahc" else 0)
        f.addRow("Clustering:", self.alg)
        self.restarts = QtWidgets.QSpinBox()
        self.restarts.setRange(1, 1000)
        self.restarts.setValue(int(prev.get("restarts", 20)))
        f.addRow("k-means restarts:", self.restarts)
        lay.addLayout(f)
        self.smooth = SmoothingBox(prev.get("smooth", False), prev.get("window_ms", 20.0), prev.get("besag", 0.5),
                                   ds["unit"])
        lay.addWidget(self.smooth)
        xb = QtWidgets.QGroupBox("Cross-validation of the number of maps (as in Ragu)")
        xf = QtWidgets.QFormLayout(xb)
        self.xval = QtWidgets.QCheckBox("Compute cross-validation")
        self.xruns = QtWidgets.QSpinBox()
        self.xruns.setRange(1, 10000)
        self.xruns.setValue(50)
        n_inc = int(np.sum(ds["include"]))
        self.ntrain = QtWidgets.QSpinBox()
        self.ntrain.setRange(2, max(2, n_inc - 2))
        self.ntrain.setValue(max(2, n_inc // 2))
        xf.addRow(self.xval)
        xf.addRow("Runs (random splits):", self.xruns)
        xf.addRow(f"Subjects in the learning set (of {n_inc}):", self.ntrain)
        lay.addWidget(xb)
        o = prj.options
        t = prj.times(nid)
        wb = QtWidgets.QGroupBox("Time window of the data included in the clustering")
        wf = QtWidgets.QFormLayout(wb)
        self.ws = QtWidgets.QDoubleSpinBox()
        self.we = QtWidgets.QDoubleSpinBox()
        for w in (self.ws, self.we):
            w.setRange(-1e9, 1e9)
            w.setDecimals(2)
        pw = prev.get("window")
        self.ws.setValue(float(pw[0] if pw else (t[0] if o["window_start"] is None else o["window_start"])))
        self.we.setValue(float(pw[1] if pw else (t[-1] if o["window_end"] is None else o["window_end"])))
        wf.addRow(f"From ({ds['unit']}):", self.ws)
        wf.addRow(f"To ({ds['unit']}):", self.we)
        wf.addRow(QtWidgets.QLabel(f"Data range: {t[0]:g} to {t[-1]:g} {ds['unit']}"))
        lay.addWidget(wb)
        lay.addWidget(ok_cancel(self))

    def accept(self):
        if self.terms.currentItem() is None:
            error(self, "Select a factor combination.")
            return
        if self.kmin.value() > self.kmax.value():
            error(self, "The minimal k must not exceed the maximal k.")
            return
        if self.we.value() < self.ws.value():
            error(self, "The time window must end after it starts.")
            return
        super().accept()

    def values(self):
        sm, win, bes = self.smooth.values()
        return {"term": self.terms.currentItem().data(QtCore.Qt.UserRole), "k_min": self.kmin.value(),
                "k_max": self.kmax.value(), "algorithm": self.alg.currentData(), "restarts": self.restarts.value(),
                "smooth": sm, "window_ms": win, "besag": bes, "cross_validation": self.xval.isChecked(),
                "window_start": self.ws.value(), "window_end": self.we.value(),
                "xval_runs": self.xruns.value(), "n_training": self.ntrain.value()}


class ChooseKDialog(QtWidgets.QDialog):
    """Shows the cross-validation (if any) and lets the user choose the number of maps."""

    def __init__(self, parent, ks, xval=None):
        super().__init__(parent)
        self.setWindowTitle("Number of microstate maps")
        lay = QtWidgets.QVBoxLayout(self)
        if xval is not None:
            self.resize(820, 520)
            c = MplCanvas(self, (8, 4))
            fig = c.figure
            k = np.asarray(xval["k"])
            allv = np.concatenate([np.ravel(xval["learn"]), np.ravel(xval["test"])]).astype(float)
            allv = allv[np.isfinite(allv)]
            lo, hi = (allv.min(), allv.max()) if allv.size else (0.0, 1.0)
            pad = 0.05 * (hi - lo or 1.0)
            axes = []
            for i, (key, title) in enumerate((("learn", "Learning set"), ("test", "Test set"))):
                ax = fig.add_subplot(1, 2, i + 1, sharey=axes[0] if axes else None)
                axes.append(ax)
                Y = np.asarray(xval[key], float)
                for row in Y:
                    ax.plot(k, row, "-", color="0.75", lw=0.8)
                ax.plot(k, np.nanmean(Y, axis=0), "-ok", lw=2)
                ax.set_title(title)
                ax.set_xlabel("Number of maps k")
                ax.set_ylabel("Fit (mean spatial correlation)")
                ax.set_xticks(k)
                ax.grid(alpha=0.3)
            axes[0].set_ylim(lo - pad, hi + pad)
            fig.tight_layout()
            lay.addWidget(c, 1)
            lay.addWidget(QtWidgets.QLabel("Where does the plateau of the fit begin in the test set?"))
        f = QtWidgets.QFormLayout()
        self.k = QtWidgets.QComboBox()
        for v in ks:
            self.k.addItem(str(int(v)), int(v))
        f.addRow("Number of maps to use:", self.k)
        lay.addLayout(f)
        lay.addWidget(ok_cancel(self))

    def value(self):
        return int(self.k.currentData())


class LoadMSDialog(QtWidgets.QDialog):
    def __init__(self, parent, unit):
        super().__init__(parent)
        self.setWindowTitle("Load microstate maps")
        lay = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.file = QtWidgets.QLineEdit()
        b = QtWidgets.QPushButton("Browse...")
        b.clicked.connect(self._browse)
        row.addWidget(self.file)
        row.addWidget(b)
        lay.addWidget(QtWidgets.QLabel("Map file (CSV text written by Ragu2, or a Ragu ASCII file with one map "
                                       "per row):"))
        lay.addLayout(row)
        self.smooth = SmoothingBox(unit=unit)
        lay.addWidget(self.smooth)
        lay.addWidget(ok_cancel(self))

    def _browse(self):
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Microstate maps", "",
                                                      "Map files (*.csv *.txt *.asc);;All files (*)")
        if fn:
            self.file.setText(fn)

    def accept(self):
        if not self.file.text().strip():
            error(self, "Select a file.")
            return
        super().accept()


class MSStatsDialog(EffectsDialog):
    """Microstate statistics: the effects dialog of the TANOVA / GFP tests plus the number of
    maps, the analysis window and the smoothing."""

    def __init__(self, parent, prj, nid):
        super().__init__(parent, prj, nid, "microstates")
        self.resize(860, 820)
        mnode = prj.node(nid)
        ms = mnode.results["microstates"]
        prm = ms["params"]
        ds = prj.dataset(nid)
        f = QtWidgets.QFormLayout()
        self.k = QtWidgets.QComboBox()
        for e in ms["map_sets"]:
            self.k.addItem(str(int(e["k"])), int(e["k"]))
        self.k.setCurrentIndex(max(0, self.k.findData(int(ms["selected_k"]))))
        f.addRow("Number of maps:", self.k)
        t = prj.times(nid)
        o = prj.options
        self.ws = QtWidgets.QDoubleSpinBox()
        self.we = QtWidgets.QDoubleSpinBox()
        for w in (self.ws, self.we):
            w.setRange(-1e9, 1e9)
            w.setDecimals(2)
        self.ws.setValue(float(t[0] if o["window_start"] is None else o["window_start"]))
        self.we.setValue(float(t[-1] if o["window_end"] is None else o["window_end"]))
        f.addRow(f"Analysis window from ({ds['unit']}):", self.ws)
        f.addRow(f"to ({ds['unit']}):", self.we)
        self.extra.addLayout(f)
        self.smooth = SmoothingBox(prm.get("smooth", False), prm.get("window_ms", 20.0), prm.get("besag", 0.5),
                                   ds["unit"])
        self.extra.addWidget(self.smooth)
        note = QtWidgets.QLabel(
            f"{o['n_runs']} randomization runs (Options). Features: onset, offset, duration, area under the "
            "curve, centre of gravity and mean GFP of every class. Continuous between-subject factors are "
            "tested with the leave-one-out approach of Ragu (slow: every run refits all leave-one-out means).")
        note.setWordWrap(True)
        self.extra.addWidget(note)

    def accept(self):
        if self.we.value() < self.ws.value():
            error(self, "The analysis window must end after it starts.")
            return
        super().accept()

    def values(self):
        return (self.terms(), self.k.currentData(), (self.ws.value(), self.we.value()), self.smooth.values(),
                self.filters())
