"""Dialogs of the Data menu: import, data properties, montage, filter, baseline, info."""
from __future__ import annotations

import html
import os

import numpy as np
from PySide6 import QtCore, QtWidgets

from ..core import io_import, montage as mnt, preprocess, stats
from ..core import design as dsg
from .common import MplCanvas, error, ok_cancel, parse_float, fmt_num, p_is, pfmt, TimeSpinBox
from .icons import KIND_LABEL


# ---------------------------------------------------------------------------
class ImportDialog(QtWidgets.QDialog):
    """Parameters for SlurpData-like import (condition tags) or a file name table."""

    def __init__(self, parent=None, last: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Import ERP data")
        self.resize(720, 560)
        last = last or {}
        lay = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QGridLayout()
        form.addWidget(QtWidgets.QLabel("Data directory:"), 0, 0)
        self.dir = QtWidgets.QLineEdit(last.get("directory", ""))
        b = QtWidgets.QPushButton("Browse...")
        b.clicked.connect(self._browse_dir)
        form.addWidget(self.dir, 0, 1)
        form.addWidget(b, 0, 2)
        lay.addLayout(form)

        self.rb_tags = QtWidgets.QRadioButton("Files identified by a mask and condition tags")
        self.rb_table = QtWidgets.QRadioButton("Files listed in a table (Excel / CSV: header = conditions, "
                                               "one row per subject)")
        lay.addWidget(self.rb_tags)

        tagbox = QtWidgets.QGroupBox()
        tg = QtWidgets.QGridLayout(tagbox)
        tg.addWidget(QtWidgets.QLabel("File mask (selects the files of one condition, e.g. *_Std.txt):"), 0, 0, 1, 3)
        self.mask = QtWidgets.QLineEdit(last.get("mask", ""))
        tg.addWidget(self.mask, 1, 0, 1, 3)
        tg.addWidget(QtWidgets.QLabel("Condition tags (substring of the file names, in condition order):"), 2, 0, 1, 3)
        self.conds = QtWidgets.QListWidget()
        self.conds.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        for c in last.get("conditions", []) if last.get("method", "tags") == "tags" else []:
            self.conds.addItem(c)
        tg.addWidget(self.conds, 3, 0, 5, 2)
        self.newcond = QtWidgets.QLineEdit()
        self.newcond.setPlaceholderText("new tag")
        self.newcond.returnPressed.connect(self._add_cond)
        tg.addWidget(self.newcond, 3, 2)
        for i, (txt, fn) in enumerate((("Add", self._add_cond), ("Remove", self._rem_cond),
                                       ("Up", lambda: self._move(-1)), ("Down", lambda: self._move(1)))):
            bb = QtWidgets.QPushButton(txt)
            bb.clicked.connect(fn)
            tg.addWidget(bb, 4 + i, 2)
        lay.addWidget(tagbox)
        self.tagbox = tagbox

        lay.addWidget(self.rb_table)
        tabbox = QtWidgets.QGroupBox()
        tb = QtWidgets.QGridLayout(tabbox)
        self.table = QtWidgets.QLineEdit(last.get("table_file", ""))
        bt = QtWidgets.QPushButton("Browse...")
        bt.clicked.connect(self._browse_table)
        tb.addWidget(QtWidgets.QLabel("Table:"), 0, 0)
        tb.addWidget(self.table, 0, 1)
        tb.addWidget(bt, 0, 2)
        tb.addWidget(QtWidgets.QLabel("Sheet (Excel, optional):"), 1, 0)
        self.sheet = QtWidgets.QLineEdit("" if last.get("sheet") in (None, "") else str(last.get("sheet")))
        tb.addWidget(self.sheet, 1, 1)
        lay.addWidget(tabbox)
        self.tabbox = tabbox

        opt = QtWidgets.QHBoxLayout()
        self.transpose = QtWidgets.QCheckBox("Files hold channels in rows (transpose)")
        self.transpose.setChecked(bool(last.get("transpose", False)))
        self.avgref = QtWidgets.QCheckBox("Recompute to average reference")
        self.avgref.setChecked(bool(last.get("average_reference", True)))
        self.missing = QtWidgets.QCheckBox("Missing files allowed")
        self.missing.setChecked(bool(last.get("allow_missing", False)))
        for w in (self.transpose, self.avgref, self.missing):
            opt.addWidget(w)
        lay.addLayout(opt)

        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(120)
        pb = QtWidgets.QPushButton("Check files")
        pb.clicked.connect(self._check)
        lay.addWidget(pb)
        lay.addWidget(self.preview)
        lay.addWidget(ok_cancel(self))

        self.rb_tags.toggled.connect(self._switch)
        (self.rb_table if last.get("method") == "table" else self.rb_tags).setChecked(True)
        self._switch()

    def _switch(self):
        t = self.rb_tags.isChecked()
        self.tagbox.setEnabled(t)
        self.tabbox.setEnabled(not t)

    def _browse_dir(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Directory with the ERP data", self.dir.text())
        if d:
            self.dir.setText(d)

    def _browse_table(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "File name table", self.dir.text(),
                                                     "Tables (*.xlsx *.xlsm *.csv *.txt);;All files (*)")
        if f:
            self.table.setText(f)

    def _add_cond(self):
        t = self.newcond.text().strip()
        if t:
            self.conds.addItem(t)
            self.newcond.clear()

    def _rem_cond(self):
        for it in self.conds.selectedItems():
            self.conds.takeItem(self.conds.row(it))

    def _move(self, d):
        r = self.conds.currentRow()
        if r < 0 or not (0 <= r + d < self.conds.count()):
            return
        it = self.conds.takeItem(r)
        self.conds.insertItem(r + d, it)
        self.conds.setCurrentRow(r + d)

    def conditions(self):
        return [self.conds.item(i).text() for i in range(self.conds.count())]

    def _check(self):
        try:
            if self.rb_tags.isChecked():
                names, idx = io_import.find_files(self.dir.text(), self.mask.text(), self.conditions(),
                                                  self.missing.isChecked())
                conds = self.conditions()
            else:
                conds, names = io_import.read_name_table(self.table.text(), self.sheet.text() or None)
            miss = sum(f is None for r in names for f in r)
            lines = [f"{len(names)} subjects x {len(conds)} conditions ({miss} missing files)",
                     "\t".join(conds)]
            lines += ["\t".join(f or "-" for f in r) for r in names[:50]]
            self.preview.setPlainText("\n".join(lines))
        except Exception as e:
            self.preview.setPlainText(f"Problem: {e}")

    def accept(self):
        if not self.dir.text().strip():
            error(self, "Select the data directory.")
            return
        if self.rb_tags.isChecked() and (not self.mask.text().strip() or not self.conditions()):
            error(self, "Enter a file mask and at least one condition tag.")
            return
        if self.rb_table.isChecked() and not self.table.text().strip():
            error(self, "Select the file name table.")
            return
        super().accept()

    def params(self) -> dict:
        common = {"directory": self.dir.text().strip(), "transpose": self.transpose.isChecked(),
                  "average_reference": self.avgref.isChecked(), "allow_missing": self.missing.isChecked()}
        if self.rb_tags.isChecked():
            return {"method": "tags", "mask": self.mask.text().strip(), "conditions": self.conditions(), **common}
        sheet = self.sheet.text().strip() or None
        return {"method": "table", "table_file": self.table.text().strip(), "sheet": sheet, **common}


# ---------------------------------------------------------------------------
class DataPropsDialog(QtWidgets.QDialog):
    def __init__(self, parent, ds: dict, n_frames: int):
        super().__init__(parent)
        self.setWindowTitle("Data properties")
        self.n_frames = n_frames
        lay = QtWidgets.QFormLayout(self)
        self.dx = QtWidgets.QDoubleSpinBox()
        self.dx.setDecimals(6)
        self.dx.setRange(1e-6, 1e9)
        self.dx.setValue(ds["delta_x"])
        self.onset = QtWidgets.QDoubleSpinBox()
        self.onset.setDecimals(4)
        self.onset.setRange(-1e9, 1e9)
        self.onset.setValue(ds["onset"])
        self.unit = QtWidgets.QComboBox()
        self.unit.setEditable(True)
        self.unit.addItems(["ms", "s", "Hz"])
        self.unit.setCurrentText(ds["unit"])
        self.info = QtWidgets.QLabel()
        lay.addRow("Sampling interval:", self.dx)
        lay.addRow("Latency of the first time frame:", self.onset)
        lay.addRow("Unit of the x axis:", self.unit)
        lay.addRow(self.info)
        lay.addRow(ok_cancel(self))
        for w in (self.dx, self.onset):
            w.valueChanged.connect(self._upd)
        self.unit.currentTextChanged.connect(self._upd)
        self._upd()

    def _upd(self):
        dx, on, u = self.dx.value(), self.onset.value(), self.unit.currentText()
        end = on + (self.n_frames - 1) * dx
        txt = f"{self.n_frames} frames: {on:g} to {end:g} {u}"
        if u == "ms":
            txt += f"   (sampling rate {1000 / dx:g} Hz)"
        elif u == "s":
            txt += f"   (sampling rate {1 / dx:g} Hz)"
        self.info.setText(txt)

    def values(self):
        return self.dx.value(), self.onset.value(), self.unit.currentText().strip() or "ms"


# ---------------------------------------------------------------------------
class MontageDialog(QtWidgets.QDialog):
    """Montage from a coordinate file (with axis orientation) or from 10-5 labels."""

    def __init__(self, parent, n_channels: int, last_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Montage")
        self.resize(900, 560)
        self.n_channels = n_channels
        self.raw = None
        self.raw_labels = None
        lay = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QVBoxLayout()
        lay.addLayout(left, 1)

        self.rb_file = QtWidgets.QRadioButton("Coordinates from file (.xyz / .sxyz text, Ragu .mat 'Channel')")
        self.rb_lab = QtWidgets.QRadioButton("Standard 10-5 positions from channel labels")
        left.addWidget(self.rb_file)
        fl = QtWidgets.QHBoxLayout()
        self.file = QtWidgets.QLineEdit()
        bb = QtWidgets.QPushButton("Browse...")
        bb.clicked.connect(lambda: self._browse(last_dir))
        fl.addWidget(self.file)
        fl.addWidget(bb)
        left.addLayout(fl)
        g = QtWidgets.QFormLayout()
        self.order = QtWidgets.QComboBox()
        self.order.addItems(mnt.AXIS_ORDERS)
        self.order.setToolTip("Which anatomical axis is held by the 1st, 2nd and 3rd column of the file\n"
                              "(LR = left-right, AP = anterior-posterior, SI = superior-inferior)")
        self.flip_lr = QtWidgets.QCheckBox("Left is positive (flip left/right)")
        self.flip_ap = QtWidgets.QCheckBox("Posterior is positive (flip anterior/posterior)")
        self.flip_si = QtWidgets.QCheckBox("Inferior is positive (flip superior/inferior)")
        g.addRow("Column order:", self.order)
        g.addRow(self.flip_lr)
        g.addRow(self.flip_ap)
        g.addRow(self.flip_si)
        left.addLayout(g)
        left.addWidget(self.rb_lab)
        self.labels = QtWidgets.QPlainTextEdit()
        self.labels.setPlaceholderText("Channel labels in data order, separated by spaces, commas or new lines "
                                       "(e.g. Fp1 Fp2 F7 F3 ...)")
        lb = QtWidgets.QPushButton("Load labels from file...")
        lb.clicked.connect(lambda: self._load_labels(last_dir))
        left.addWidget(self.labels)
        left.addWidget(lb)
        self.msg = QtWidgets.QLabel()
        self.msg.setWordWrap(True)
        left.addWidget(self.msg)
        left.addWidget(ok_cancel(self))

        self.canvas = MplCanvas(self, (5, 5))
        lay.addWidget(self.canvas, 1)

        self.rb_file.setChecked(True)
        for w in (self.rb_file, self.rb_lab, self.flip_lr, self.flip_ap, self.flip_si):
            w.toggled.connect(self._preview)
        self.order.currentIndexChanged.connect(self._preview)
        self.labels.textChanged.connect(self._preview)
        self.file.editingFinished.connect(self._read_file)
        self._preview()

    def _browse(self, d):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Electrode coordinates", d,
                                                     "Montage files (*.xyz *.sxyz *.mat *.txt *.csv);;All files (*)")
        if f:
            self.file.setText(f)
            self._read_file()

    def _load_labels(self, d):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Channel labels", d, "Text (*.txt *.csv);;All (*)")
        if f:
            self.labels.setPlainText("\n".join(mnt.read_label_file(f)))
            self.rb_lab.setChecked(True)

    def _read_file(self):
        f = self.file.text().strip()
        self.raw = None
        self.read_error = None
        if not f:
            self._preview()
            return
        try:
            if f.lower().endswith(".mat"):
                lab, xyz = mnt.read_channel_mat(f)
                self.raw_labels, self.raw, self.is_mat = lab, xyz, True
            else:
                lab, raw = mnt.read_xyz_text(f)
                if len(lab) == 0:
                    lab = mnt.read_label_file(f)
                    xyz, unk = mnt.positions_from_labels(lab)
                    if unk:
                        raise ValueError("Unknown labels: " + ", ".join(unk[:10]))
                    self.raw_labels, self.raw, self.is_mat = lab, xyz, True
                else:
                    self.raw_labels, self.raw, self.is_mat = lab, raw, False
        except Exception as e:
            self.read_error = str(e)
        self._preview()

    def current(self):
        """(labels, xyz) of the current choice or raise ValueError."""
        if self.rb_file.isChecked():
            if self.raw is None:
                raise ValueError(getattr(self, "read_error", None) or "No coordinate file loaded.")
            if self.is_mat:
                xyz = self.raw
            else:
                xyz = mnt.orient_xyz(self.raw, self.order.currentText(), self.flips())
            return self.raw_labels, xyz
        labs = [t for t in self.labels.toPlainText().replace(",", " ").replace(";", " ").split() if t]
        xyz, unk = mnt.positions_from_labels(labs)
        if unk:
            raise ValueError("Unknown labels: " + ", ".join(unk[:15]))
        return labs, xyz

    def flips(self):
        return (self.flip_lr.isChecked(), self.flip_ap.isChecked(), self.flip_si.isChecked())

    def _preview(self):
        fig = self.canvas.figure
        fig.clf()
        ax1 = fig.add_subplot(2, 1, 1)
        ax2 = fig.add_subplot(2, 1, 2)
        file_mode = self.rb_file.isChecked()
        for w in (self.order, self.flip_lr, self.flip_ap, self.flip_si):
            w.setEnabled(file_mode and not getattr(self, "is_mat", False))
        try:
            labs, xyz = self.current()
            n = len(labs)
            n_nan = int((~np.isfinite(xyz).all(axis=1)).sum())
            ok = n == self.n_channels
            self.msg.setText(f"{n} channels ({'matches' if ok else 'does NOT match'} the "
                             f"{self.n_channels} channels of the data)")
            if n_nan:
                self.msg.setText(self.msg.text() + f"; {n_nan} channel(s) without position "
                                 "(not shown in maps)")
            mx = np.nanmax(np.abs(xyz)) * 1.15
            ax1.plot(xyz[:, 0], xyz[:, 1], "k.")
            for l, p in zip(labs, xyz):
                if np.isfinite(p).all():
                    ax1.text(p[0], p[1], l, fontsize=6)
            ax1.set_xlim(-mx, mx); ax1.set_ylim(-mx, mx); ax1.set_aspect("equal")
            ax1.set_title("Top view (nose up)", fontsize=9)
            ax1.set_xlabel("left ↔ right", fontsize=8)
            idx = xyz[:, 0] >= 0
            ax2.plot(xyz[idx, 1], xyz[idx, 2], "k.")
            ax2.set_xlim(-mx, mx); ax2.set_ylim(-mx, mx); ax2.set_aspect("equal")
            ax2.set_title("Right view", fontsize=9)
            ax2.set_xlabel("posterior ↔ anterior", fontsize=8)
            ax2.set_ylabel("inferior ↔ superior", fontsize=8)
        except Exception as e:
            err = getattr(self, "read_error", None) if file_mode else None
            self.msg.setText(f"<font color='red'>{html.escape(err or str(e))}</font>")
        for a in (ax1, ax2):
            a.tick_params(labelsize=7)
        fig.tight_layout()
        self.canvas.draw_idle()

    def accept(self):
        try:
            labs, _ = self.current()
        except Exception as e:
            error(self, e)
            return
        if len(labs) != self.n_channels:
            error(self, f"The montage has {len(labs)} channels, the data {self.n_channels}.")
            return
        super().accept()

    def result_spec(self):
        if self.rb_file.isChecked():
            return {"mode": "file", "filename": self.file.text().strip(), "axis_order": self.order.currentText(),
                    "flip": list(self.flips())}
        labs, _ = self.current()
        return {"mode": "labels", "labels": labs}


# ---------------------------------------------------------------------------
class FilterDialog(QtWidgets.QDialog):
    def __init__(self, parent, fs: float):
        super().__init__(parent)
        self.setWindowTitle("IIR filter")
        self.fs = fs
        self.resize(640, 480)
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.low = QtWidgets.QLineEdit()
        self.high = QtWidgets.QLineEdit()
        self.order = QtWidgets.QSpinBox()
        self.order.setRange(1, 20)
        self.order.setValue(4)
        self.notch = QtWidgets.QLineEdit()
        for w, ph in ((self.low, "empty = no low cut"), (self.high, "empty = no high cut"),
                      (self.notch, "empty = no notch")):
            w.setPlaceholderText(ph)
            w.textChanged.connect(self._upd)
        self.order.valueChanged.connect(self._upd)
        form.addRow("Low cut (Hz, -3 dB):", self.low)
        form.addRow("High cut (Hz, -3 dB):", self.high)
        form.addRow("Order (2, 4, 6, ...):", self.order)
        form.addRow("Notch (Hz):", self.notch)
        lay.addLayout(form)
        lay.addWidget(QtWidgets.QLabel(f"Sampling rate: {fs:g} Hz. Butterworth filter applied forward and "
                                       "backward (zero phase)."))
        self.canvas = MplCanvas(self, (6, 3))
        lay.addWidget(self.canvas)
        self.msg = QtWidgets.QLabel()
        lay.addWidget(self.msg)
        lay.addWidget(ok_cancel(self))
        self._upd()

    def values(self):
        return (parse_float(self.low.text()), parse_float(self.high.text()), self.order.value(),
                parse_float(self.notch.text()))

    def _upd(self):
        fig = self.canvas.figure
        fig.clf()
        ax = fig.add_subplot(111)
        try:
            lo, hi, od, no = self.values()
            if lo is None and hi is None and no is None:
                raise ValueError("No filter specified.")
            w, h = preprocess.filter_response(lo, hi, od, no, self.fs)
            ax.plot(w, h ** 2, "k-")
            ax.set_xlabel("Frequency (Hz)")
            ax.set_ylabel("Power gain")
            ax.grid(True)
            ax.set_xlim(0, min(self.fs / 2, max(4 * (hi or lo or no or 10), 10)))
            self.msg.setText("")
        except Exception as e:
            self.msg.setText(f"<font color='red'>{html.escape(str(e))}</font>")
        fig.tight_layout()
        self.canvas.draw_idle()

    def accept(self):
        try:
            lo, hi, od, no = self.values()
            if lo is None and hi is None and no is None:
                raise ValueError("No filter specified.")
            preprocess.design_filter(lo, hi, od, no, self.fs)
        except Exception as e:
            error(self, e)
            return
        super().accept()


# ---------------------------------------------------------------------------
class BaselineDialog(QtWidgets.QDialog):
    def __init__(self, parent, times: np.ndarray, unit: str):
        super().__init__(parent)
        self.setWindowTitle("Baseline correction")
        self.times = times
        lay = QtWidgets.QFormLayout(self)
        self.start = TimeSpinBox(times)
        self.end = TimeSpinBox(times)
        self.start.setValue(float(times[0]))
        self.end.setValue(float(times[0]) if times[0] >= 0 else min(0.0, float(times[-1])))
        lay.addRow(f"Baseline start ({unit}):", self.start)
        lay.addRow(f"Baseline end ({unit}):", self.end)
        lay.addRow(QtWidgets.QLabel(f"Data range: {times[0]:g} to {times[-1]:g} {unit}"))
        lay.addRow(ok_cancel(self))

    def accept(self):
        if self.end.value() < self.start.value():
            error(self, "The baseline must end after it starts.")
            return
        super().accept()

    def values(self):
        return self.start.value(), self.end.value()


# ---------------------------------------------------------------------------
class InfoDialog(QtWidgets.QDialog):
    def __init__(self, parent, title, html_text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 560)
        lay = QtWidgets.QVBoxLayout(self)
        tb = QtWidgets.QTextBrowser()
        tb.setHtml(html_text)
        lay.addWidget(tb)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)


def _step_html(s: dict, unit: str) -> str:
    if s.get("type") == "filter":
        lo = "none" if s.get("low_cut") is None else f"{s['low_cut']:g} Hz"
        hi = "none" if s.get("high_cut") is None else f"{s['high_cut']:g} Hz"
        no = "none" if s.get("notch") is None else f"{s['notch']:g} Hz"
        return (f"Butterworth filter: low cut {lo}, high cut {hi}, order {s.get('order')}, notch {no} "
                f"(sampling rate {s.get('sampling_rate', 0):g} Hz, zero phase)")
    if s.get("type") == "baseline":
        return f"Baseline correction: {s['start']:g} to {s['end']:g} {unit}"
    return html.escape(str(s))


def processing_info_html(prj, nid) -> str:
    ds = prj.dataset(nid)
    root = prj.root(nid)
    ip = root.params
    out = [f"<h3>Preprocessing of {html.escape(prj.node(nid).name)}</h3>", "<h4>Import</h4><ul>"]
    if ip.get("method") == "tags":
        out.append(f"<li>Directory: {html.escape(ip.get('directory', ''))}</li>")
        out.append(f"<li>File mask: {html.escape(ip.get('mask', ''))}</li>")
        out.append(f"<li>Condition tags: {html.escape(', '.join(ip.get('conditions', [])))}</li>")
    elif ip.get("method") == "table":
        out.append(f"<li>File table: {html.escape(ip.get('table_file', ''))}</li>")
        out.append(f"<li>Directory: {html.escape(ip.get('directory', ''))}</li>")
    else:
        out.append("<li>Created from an array (script)</li>")
    for k, t in (("transpose", "Transposed"), ("average_reference", "Average reference"),
                 ("allow_missing", "Missing files allowed")):
        if k in ip:
            out.append(f"<li>{t}: {'yes' if ip[k] else 'no'}</li>")
    out.append("</ul><h4>Processing steps</h4>")
    steps = prj.processing_steps(nid)
    if steps:
        out.append("<ol>" + "".join(f"<li>{_step_html(s, ds['unit'])}</li>" for s in steps) + "</ol>")
    else:
        out.append("<p>No processing applied (raw data).</p>")
    return "".join(out)


def _tct_run_html(prj, nid, title) -> str:
    n = prj.node(nid)
    p = n.params
    ds = prj.dataset(nid)
    e = html.escape
    start = prj.node(n.parent)
    src = f"data of <i>{e(start.name)}</i>" if start.is_data else \
        f"residual after the test <i>{e(start.name)}</i>"
    within = p.get("within")
    if within is None or isinstance(within, str):
        cells = "every condition separately"
    elif not list(within):
        cells = "all conditions averaged per subject"
    else:
        cells = "combinations of " + " \u00d7 ".join(within) + " (conditions of a combination averaged per subject)"
    between = list(p.get("between") or [])
    rows = [("Analysis", "Topographic consistency test (TCT)"), ("Started on", src),
            ("Created", e(n.created) + (f" with Ragu2 {e(n.version)}" if n.version else "")),
            ("Groups", (" \u00d7 ".join(between) if between else "all included subjects in one group")
             + (": " + e(", ".join(map(str, p.get("groups", [])))) if between else "")),
            ("Condition cells", e(cells)), ("Tests", f"{len(p.get('groups', [])) * len(p.get('cells', []))} "
                                                     "(groups \u00d7 condition cells)"),
            ("Randomization runs", p.get("n_runs")), ("p threshold", p.get("threshold")),
            ("Random seed", p.get("seed"))]
    if p.get("window") is not None:
        rows.append(("Analysis window", f"{p['window'][0]:g} to {p['window'][1]:g} {e(ds['unit'])}"))
    rows.append(("Averaged over the window", "yes" if p.get("mean_interval") else "no"))
    out = [f"<h2>{e(n.name)}</h2>"] if title else []
    out.append("<table cellspacing=4>")
    out += [f"<tr><td valign=top><b>{a}</b></td><td>{b}</td></tr>" for a, b in rows]
    out.append("</table>")
    if p.get("notes") and not title:
        out.append("<p><b>Notes:</b><br>" + e(p["notes"]).replace("\n", "<br>") + "</p>")
    return "".join(out)


def run_info_html(prj, nid, title=True) -> str:
    """Parameters of one TANOVA / GFP / microstate statistics / TCT analysis (its information node)."""
    n = prj.node(nid)
    p = n.params
    if p.get("analysis") == "tct":
        return _tct_run_html(prj, nid, title)
    ds = prj.dataset(nid)
    e = html.escape
    an = p.get("analysis", "topographic")
    S, C = prj.root(nid).data.shape[:2]
    facs = list(ds["within"]) + list(ds["between"])
    side = {f["name"]: "within" for f in ds["within"]}
    side.update({f["name"]: "between" for f in ds["between"]})
    out = []
    if title:
        out.append(f"<h2>{e(n.name)}</h2>")
    kind = {"topographic": "Topographic tests (TANOVA)", "gfp": "GFP tests",
            "microstates": "Microstate statistics"}.get(an, an)
    start = prj.node(n.parent)
    if an == "microstates":
        src = f"microstate maps <i>{e(start.name)}</i> (fitted to the data of <i>{e(prj.data_node_of(nid).name)}</i>)"
    elif start.is_data:
        src = f"data of <i>{e(start.name)}</i>" + (" (maps normalized to GFP = 1)" if p.get("normalize") else "")
    else:
        src = f"residual after the test <i>{e(start.name)}</i>"
    terms = [list(t) for t in p.get("terms", [])]
    flt = dsg.normalize_filters(p.get("filter"))
    cm, sm = dsg.filter_masks(ds["within"], ds["between"], flt, S, C)
    sm &= np.asarray(ds["include"], bool)
    used = [f for t in terms for f in t]
    rows = [("Analysis", kind), ("Started on", src),
            ("Created", e(n.created) + (f" with Ragu2 {e(n.version)}" if n.version else ""))]
    rows.append(("Effects", "<ol>" + "".join(
        "<li>" + e(" \u00d7 ".join(f"{f} ({'w' if side.get(f) == 'within' else 'b'})" for f in t)) + "</li>"
        for t in terms) + "</ol>"))
    if an == "microstates":
        rows.append(("Node structure", "cascade of statistics nodes in the order of the effects (every "
                     "effect tested on the same data)"))
    else:
        rows.append(("Node structure", "sequence: each effect tested on the residual of the previous one"
                     if p.get("sequential", True) else "separate: every effect tested on the data of the start node"))
    rows.append(("Filter", e(prj.filter_description(nid, flt)) if flt else "none (all levels of all factors)"))
    rows.append(("Conditions used", f"{int(cm.sum())} of {C}: " + e(", ".join(
        str(c) for c, ok in zip(ds["conditions"], cm) if ok))))
    rows.append(("Subjects used", f"{int(sm.sum())} of {S}" + (" (included subjects)" if not flt else "")))
    lv = []
    for f in facs:
        if f["name"] in used and f["type"] == dsg.CATEGORICAL:
            lv.append(f"{e(f['name'])}: " + e(", ".join(dsg.level_label(f, v) for v in dsg.factor_levels(f))))
        elif f["name"] in used:
            lv.append(f"{e(f['name'])}: continuous")
    rows.append(("Levels of the modelled factors", "<br>".join(lv) or "-"))
    unit = e(ds["unit"])
    rows.append(("Randomization runs", p.get("n_runs")))
    rows.append(("p threshold", p.get("threshold")))
    if p.get("window") is not None:
        rows.append(("Analysis window", f"{p['window'][0]:g} to {p['window'][1]:g} {unit}"))
    if an == "microstates":
        rows.append(("Number of maps", p.get("k")))
        rows.append(("Smoothing", f"half-width {p.get('b_frames')} frames, Besag factor {p.get('besag')}"
                     if p.get("smooth") else "off"))
        if p.get("ci_samples"):
            rows.append(("Confidence intervals", f"{100 * float(p['ci_level']):g}% bootstrap percentile intervals, "
                         f"{int(p['ci_samples'])} samples, seed {p.get('ci_seed')}"))
        else:
            rows.append(("Confidence intervals", "not computed"))
    else:
        rows.append(("Averaged over the window", "yes" if p.get("mean_interval") else "no"))
        if an == "topographic":
            rows.append(("Normalized to GFP = 1", "yes" if p.get("normalize") else "no"))
    # results of the nodes below
    res = []
    for d in prj.descendants(nid):
        if d.is_test and prj.run_node_of(d.id) is n:
            pp = np.asarray(d.results.get("p", []), float)
            res.append((d.name, f"min p {p_is(np.nanmin(pp))}" if pp.size else "-"))
        elif d.kind == "microstate_stats" and prj.run_node_of(d.id) is n:
            r = d.results["tests"][0] if "tests" in d.results else d.results
            pp = np.asarray(r.get("p", []), float)
            res.append((d.name, f"min p {p_is(np.nanmin(pp))}" if pp.size and np.isfinite(pp).any() else "n/a"))
    if res:
        rows.append(("Results", "<br>".join(f"{e(a)}: {b}" for a, b in res)))
    if p.get("notes") and not title:
        rows.append(("Notes", e(p["notes"]).replace("\n", "<br>")))
    out.append("<table cellspacing=4>")
    out += [f"<tr><td valign=top><b>{a}</b></td><td>{b}</td></tr>" for a, b in rows]
    out.append("</table>")
    return "".join(out)


def node_info_html(prj, nid) -> str:
    n = prj.node(nid)
    ds = prj.dataset(nid)
    root = prj.root(nid)
    S, C, T, E = root.data.shape
    times = prj.times(nid)
    e = html.escape
    out = [f"<h2>{e(n.name)}</h2><table cellspacing=4>",
           f"<tr><td><b>Node id</b></td><td>{n.id}</td></tr>",
           f"<tr><td><b>Type</b></td><td>{e(KIND_LABEL.get(n.kind, n.kind.replace('_', ' ')))}</td></tr>",
           f"<tr><td><b>Created</b></td><td>{e(n.created)}"
           f" with Ragu2 {e(n.version)}</td></tr>",
           f"<tr><td><b>Parent</b></td><td>{e(prj.node(n.parent).name) if n.parent else '-'}</td></tr>",
           f"<tr><td><b>Data</b></td><td>{S} subjects &times; {C} conditions &times; {T} time frames "
           f"&times; {E} channels</td></tr>",
           f"<tr><td><b>Time axis</b></td><td>{times[0]:g} to {times[-1]:g} {e(ds['unit'])} "
           f"(interval {ds['delta_x']:g})</td></tr>",
           f"<tr><td><b>Montage</b></td><td>{'defined' if ds.get('montage') else 'not defined'}</td></tr>",
           f"<tr><td><b>Included subjects</b></td><td>{int(np.sum(ds['include']))} of {S}</td></tr>",
           "</table>"]
    out.append("<h3>Design</h3>")
    for title, key in (("Within subject factors", "within"), ("Between subject factors", "between")):
        facs = ds[key]
        if not facs:
            out.append(f"<p>{title}: none</p>")
            continue
        out.append(f"<p>{title}:</p><ul>")
        for f in facs:
            if f["type"] == dsg.CATEGORICAL:
                lv = ", ".join(f"{fmt_num(a)}={e(b)}" for a, b in zip(np.ravel(f["level_values"]), f["level_labels"]))
                out.append(f"<li><b>{e(f['name'])}</b> (categorical; levels {lv}; permutations: "
                           f"{e(f['perm_method'])})</li>")
            else:
                out.append(f"<li><b>{e(f['name'])}</b> (continuous; permutations: "
                           f"{e(f['perm_method'])})</li>")
        out.append("</ul>")
    if n.kind == "analysis_run":
        out.append(run_info_html(prj, nid, title=False))
    elif n.kind == "tct":
        r = n.results
        src = prj.analysis_start(n.parent)
        w = r.get("within", "conditions")
        cells = ("every condition separately" if w == "conditions" or w is None else
                 "all conditions averaged" if not len(w) else " \u00d7 ".join(w) + " (conditions averaged within cells)")
        p = np.asarray(r["p"], float)
        out.append("<h3>Topographic consistency test</h3><table cellspacing=4>")
        rows = [("Tested data", ("data of " if src.is_data else "residual after ") + src.name),
                ("Groups", (" \u00d7 ".join(r.get("between") or []) or "all subjects together")
                 + f" ({len(r['group_labels'])}: " + ", ".join(r["group_labels"]) + ")"),
                ("Condition cells", f"{cells} ({len(r.get('cell_labels', []))}: "
                 + ", ".join(r.get("cell_labels", [])) + ")"),
                ("Randomization runs", r["n_runs"]), ("Threshold", f"{r['threshold']:g}"),
                ("Averaged over window", "yes" if r.get("mean_interval") else "no"),
                ("Seed", r.get("seed", "-")),
                ("Minimal p", pfmt(np.nanmin(p)) if p.size else "-")]
        out += [f"<tr><td><b>{e(str(x))}</b></td><td>{e(str(y))}</td></tr>" for x, y in rows]
        out.append("</table>")
    if n.is_data:
        out.append(processing_info_html(prj, nid))
    elif n.kind == "microstate_maps":
        ms = n.results["microstates"]
        prm = ms["params"]
        out.append("<h3>Microstate maps</h3><table cellspacing=4>")
        rows = [("Source", prm.get("source", "")),
                ("Clustered cells", dsg.term_label(prm.get("term", [])) or "all data"),
                ("Numbers of maps", ", ".join(str(int(x["k"])) for x in ms["map_sets"])),
                ("Selected number of maps", ms["selected_k"]),
                ("Algorithm", f"{prm.get('algorithm', '-')} ({prm.get('restarts', '-')} restarts)"),
                ("Window", f"{prm['window'][0]:g} to {prm['window'][1]:g} {ds['unit']}" if prm.get("window") else "-"),
                ("Smoothing", f"window {prm.get('window_ms')} {ds['unit']}, Besag factor {prm.get('besag')}"
                 if prm.get("smooth") else "off"),
                ("Cross-validation", "yes" if ms.get("xval") else "no")]
        out += [f"<tr><td><b>{e(str(a))}</b></td><td>{e(str(b))}</td></tr>" for a, b in rows]
        out.append("</table>")
        out.append(processing_info_html(prj, prj.data_node_of(nid).id))
    elif n.kind == "microstate_stats":
        tests = n.results["tests"] if "tests" in n.results else [n.results]
        r0 = tests[0]
        out.append("<h3>Microstate statistics</h3><table cellspacing=4>")
        rows = [("Effects", "; ".join(dsg.term_label(r["term"]) for r in tests)), ("Number of maps", r0["k"]),
                ("Data restricted to", prj.filter_description(nid, r0.get("filter")) or "all data (no filter)"),
                ("Randomization runs", r0["n_runs"]),
                ("Window", f"{r0['window'][0]:g} to {r0['window'][1]:g} {ds['unit']}" if "window" in r0 else "-"),
                ("Smoothing", f"half-width {r0.get('b_frames')} frames, Besag factor {r0.get('besag')}"
                 if r0.get("smooth") else "off")]
        for r in tests:
            p = np.asarray(r["p"], float)
            rows.append((f"Minimal p, {dsg.term_label(r['term'])}",
                         pfmt(np.nanmin(p)) if np.isfinite(p).any() else "n/a"))
        out += [f"<tr><td><b>{e(str(a))}</b></td><td>{e(str(b))}</td></tr>" for a, b in rows]
        out.append("</table>")
        out.append(processing_info_html(prj, prj.data_node_of(nid).id))
    elif n.kind in ("tct", "analysis_run"):
        out.append(processing_info_html(prj, prj.data_node_of(nid).id))
    else:
        p = n.params
        out.append("<h3>Test</h3><table cellspacing=4>")
        rows = [("Effect", dsg.term_label(p["term"])), ("Domain", p["domain"]),
                ("Data restricted to", prj.filter_description(nid, p.get("filter")) or "all data (no filter)"),
                ("Randomization runs", p["n_runs"]), ("Normalized to GFP = 1", "yes" if p.get("normalize") else "no"),
                ("p threshold", p["threshold"]),
                ("Analysis window", f"{p['window'][0]:g} to {p['window'][1]:g} {ds['unit']}"),
                ("Averaged over window", "yes" if p.get("mean_interval") else "no"),
                ("Subjects used", len(np.ravel(n.results.get("subjects_used", [])))),
                ("Conditions used", ", ".join(ds["conditions"][int(i)] for i in np.ravel(n.results.get("conditions_used", [])))),
                ("Degrees of freedom (within x between)", f"{n.results.get('df_within')} x {n.results.get('df_between')}"),
                ("Minimal p", pfmt(np.min(n.results['p'])))]
        out += [f"<tr><td><b>{e(str(a))}</b></td><td>{e(str(b))}</td></tr>" for a, b in rows]
        out.append("</table>")
        chain = prj.test_chain(nid)
        out.append("<p>Test sequence leading to this node: " +
                   " &rarr; ".join(e(dsg.term_label(t.params["term"])) for t in chain) + "</p>")
        if "overall" in n.results:
            o = n.results["overall"]
            out.append(f"<h3>Overall statistics</h3><ul><li>Global effect p {p_is(o['p_global'])}</li>"
                       f"<li>Global count p {p_is(o['p_count'])}</li><li>AUC p {p_is(o['p_auc'])}</li>"
                       f"<li>Critical duration: {o['critical_duration']} frames</li></ul>")
        out.append(processing_info_html(prj, prj.data_node_of(nid).id))
    return "".join(out)
