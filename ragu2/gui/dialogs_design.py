"""Design dialog: within and between subject factors in two tabs."""
from __future__ import annotations

import itertools

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import design as dsg
from ..core import io_import
from .common import error, fmt_num, ok_cancel, parse_float

TYPE_NAMES = {dsg.CATEGORICAL: "categorical", dsg.CONTINUOUS: "continuous (rank / interval)"}


class FactorDesignPanel(QtWidgets.QWidget):
    """Unit x factor table (units = conditions or subjects), editable or read-only."""

    def __init__(self, parent, units, factors, between: bool, include=None, filenames=None, read_only=False,
                 other_names=None):
        super().__init__(parent)
        self.between = between
        self.read_only = read_only
        self._other_names = other_names or (lambda: [])
        self.units = list(units)
        self.filenames = filenames
        self.include = np.ones(len(units), bool) if include is None else np.asarray(include, bool).copy()
        self.factors = []
        for f in factors:
            self.factors.append({"name": f["name"], "type": f["type"],
                                 "values": np.asarray(f["values"], float).copy(),
                                 "labels": dsg.level_label_dict(f)})
        self._updating = False
        what = "subject" if between else "condition"

        main = QtWidgets.QHBoxLayout(self)
        # ---- left: factor list and tools
        left = QtWidgets.QVBoxLayout()
        main.addLayout(left, 0)
        left.addWidget(QtWidgets.QLabel("<b>Factors</b>"))
        self.flist = QtWidgets.QListWidget()
        self.flist.setMaximumWidth(260)
        self.flist.currentRowChanged.connect(self._factor_selected)
        left.addWidget(self.flist)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("Add...", self._add), ("Remove", self._remove), ("Rename...", self._rename)):
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        left.addLayout(row)
        self.ftype = QtWidgets.QComboBox()
        self.ftype.addItems([TYPE_NAMES[dsg.CATEGORICAL], TYPE_NAMES[dsg.CONTINUOUS]])
        self.ftype.currentIndexChanged.connect(self._type_changed)
        tl = QtWidgets.QFormLayout()
        tl.addRow("Type:", self.ftype)
        left.addLayout(tl)
        left.addWidget(QtWidgets.QLabel("Level labels (categorical factors):"))
        self.ltab = QtWidgets.QTableWidget(0, 2)
        self.ltab.setHorizontalHeaderLabels(["Level", "Label"])
        self.ltab.horizontalHeader().setStretchLastSection(True)
        self.ltab.verticalHeader().setVisible(False)
        self.ltab.setMaximumWidth(260)
        self.ltab.itemChanged.connect(self._label_changed)
        left.addWidget(self.ltab)
        b = QtWidgets.QPushButton("Set selected cells...")
        b.setToolTip(f"Assign one value to all selected cells (empty = exclude the {what})")
        b.clicked.connect(self._set_selected)
        left.addWidget(b)
        if between:
            b = QtWidgets.QPushButton("Load values from text file...")
            b.setToolTip("Text file with one number per subject, in subject order (as in Ragu)")
            b.clicked.connect(self._load_text)
            left.addWidget(b)
            b = QtWidgets.QPushButton("Import from table (Excel / CSV)...")
            b.clicked.connect(self._import_table)
            left.addWidget(b)
        else:
            b = QtWidgets.QPushButton("Fill factorial design...")
            b.setToolTip("Create crossed factors from the condition order")
            b.clicked.connect(self._fill_factorial)
            left.addWidget(b)

        # ---- right: table + correlations
        right = QtWidgets.QVBoxLayout()
        main.addLayout(right, 1)
        right.addWidget(QtWidgets.QLabel(
            f"Enter the level (categorical) or value (continuous) of each {what}. "
            f"Empty cells exclude the {what} from tests involving the factor."
            + (" Unchecked subjects are excluded from all analyses." if between else
               " Conditions with the same level are combined.")))
        self.table = QtWidgets.QTableWidget()
        self.table.itemChanged.connect(self._cell_changed)
        right.addWidget(self.table, 3)
        right.addWidget(QtWidgets.QLabel("Association between factors (first canonical correlation; "
                                         "0 = orthogonal, 1 = confounded):"))
        self.ctab = QtWidgets.QTableWidget()
        self.ctab.setMaximumHeight(170)
        self.ctab.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        right.addWidget(self.ctab, 1)
        self.msg = QtWidgets.QLabel()
        right.addWidget(self.msg)
        if read_only:
            for b in self.findChildren(QtWidgets.QPushButton):
                b.setVisible(False)
            self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            self.ltab.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self._rebuild()

    @property
    def other_names(self):
        return list(self._other_names())

    # ------------------------------------------------------------ helpers
    def _offset(self):
        return 2 if self.between else 1

    def _rebuild(self):
        self._updating = True
        cur = self.flist.currentRow()
        self.flist.clear()
        for f in self.factors:
            self.flist.addItem(f"{f['name']}  [{'cat' if f['type'] == dsg.CATEGORICAL else 'cont'}]")
        off = self._offset()
        self.table.clear()
        self.table.setRowCount(len(self.units))
        self.table.setColumnCount(off + len(self.factors))
        hdr = ["Subject" if self.between else "Condition"] + (["Include"] if self.between else []) + \
              [f["name"] for f in self.factors]
        self.table.setHorizontalHeaderLabels(hdr)
        for i, u in enumerate(self.units):
            it = QtWidgets.QTableWidgetItem(u)
            it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
            if self.filenames is not None:
                it.setToolTip(" | ".join(x for x in self.filenames[i] if x))
            self.table.setItem(i, 0, it)
            if self.between:
                ci = QtWidgets.QTableWidgetItem()
                ci.setFlags((QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable) if self.read_only else
                            (QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable))
                ci.setCheckState(QtCore.Qt.Checked if self.include[i] else QtCore.Qt.Unchecked)
                self.table.setItem(i, 1, ci)
            for j, f in enumerate(self.factors):
                self.table.setItem(i, off + j, QtWidgets.QTableWidgetItem(fmt_num(f["values"][i])))
        self.table.resizeColumnsToContents()
        self._updating = False
        if self.factors:
            self.flist.setCurrentRow(min(max(cur, 0), len(self.factors) - 1))
        else:
            self._factor_selected(-1)
        self._update_corr()

    def _factor_selected(self, row):
        self._updating = True
        self.ltab.setRowCount(0)
        if 0 <= row < len(self.factors):
            f = self.factors[row]
            self.ftype.setEnabled(not self.read_only)
            self.ftype.setCurrentIndex(0 if f["type"] == dsg.CATEGORICAL else 1)
            if f["type"] == dsg.CATEGORICAL:
                lv = np.unique(f["values"][~np.isnan(f["values"])])
                self.ltab.setRowCount(len(lv))
                for i, v in enumerate(lv):
                    a = QtWidgets.QTableWidgetItem(fmt_num(v))
                    a.setFlags(a.flags() & ~QtCore.Qt.ItemIsEditable)
                    a.setData(QtCore.Qt.UserRole, float(v))
                    self.ltab.setItem(i, 0, a)
                    self.ltab.setItem(i, 1, QtWidgets.QTableWidgetItem(
                        f["labels"].get(float(v), fmt_num(v))))
        else:
            self.ftype.setEnabled(False)
        self._updating = False

    def _cur(self):
        r = self.flist.currentRow()
        return r if 0 <= r < len(self.factors) else None

    def _update_corr(self):
        n = len(self.factors)
        self.ctab.clear()
        self.ctab.setRowCount(n)
        self.ctab.setColumnCount(n)
        names = [f["name"] for f in self.factors]
        self.ctab.setHorizontalHeaderLabels(names)
        self.ctab.setVerticalHeaderLabels(names)
        if n == 0:
            self.msg.setText("No factors defined.")
            return
        R = dsg.factor_correlations([{"values": f["values"], "type": f["type"]} for f in self.factors])
        worst = 0.0
        for i in range(n):
            for j in range(n):
                v = R[i, j]
                it = QtWidgets.QTableWidgetItem("" if np.isnan(v) else f"{v:.3f}")
                if i != j and np.isfinite(v):
                    worst = max(worst, v)
                    if v > 0.01:
                        it.setBackground(QtGui.QColor(255, int(255 - 120 * v), int(255 - 160 * v)))
                self.ctab.setItem(i, j, it)
        self.ctab.resizeColumnsToContents()
        msgs = []
        if worst > 0.01:
            msgs.append("Some factors are not orthogonal; the order of the tests matters.")
        for f in self.factors:
            nv = np.sum(~np.isnan(f["values"]))
            lv = np.unique(f["values"][~np.isnan(f["values"])])
            if lv.size < 2:
                msgs.append(f"{f['name']} has fewer than two different values.")
        self.msg.setText("  ".join(msgs))

    # ---------------------------------------------------------- editing
    def _cell_changed(self, item):
        if self._updating:
            return
        r, c = item.row(), item.column()
        if self.between and c == 1:
            self.include[r] = item.checkState() == QtCore.Qt.Checked
            return
        j = c - self._offset()
        if j < 0:
            return
        try:
            v = parse_float(item.text())
            v = np.nan if v is None else v
        except ValueError:
            v = self.factors[j]["values"][r]
            self._updating = True
            item.setText(fmt_num(v))
            self._updating = False
            return
        self.factors[j]["values"][r] = v
        if j == self._cur():
            self._factor_selected(j)
        self._update_corr()

    def _label_changed(self, item):
        if self._updating or item.column() != 1:
            return
        j = self._cur()
        if j is None:
            return
        lv = self.ltab.item(item.row(), 0).data(QtCore.Qt.UserRole)
        self.factors[j]["labels"][float(lv)] = item.text()

    def _type_changed(self, idx):
        if self._updating:
            return
        j = self._cur()
        if j is None:
            return
        self.factors[j]["type"] = dsg.CATEGORICAL if idx == 0 else dsg.CONTINUOUS
        self._rebuild()

    def _new_name(self, base="F"):
        names = {f["name"] for f in self.factors} | set(getattr(self, "other_names", []))
        i = 1
        while f"{base}{i}" in names:
            i += 1
        return f"{base}{i}"

    def _add(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "Add factor", "Factor name:",
                                                  text=self._new_name("B" if self.between else "W"))
        if not ok or not name.strip():
            return
        if not self._name_ok(name.strip()):
            return
        typ, ok = QtWidgets.QInputDialog.getItem(self, "Add factor", "Type:",
                                                 [TYPE_NAMES[dsg.CATEGORICAL], TYPE_NAMES[dsg.CONTINUOUS]], 0, False)
        if not ok:
            return
        ftype = dsg.CATEGORICAL if typ == TYPE_NAMES[dsg.CATEGORICAL] else dsg.CONTINUOUS
        self.factors.append({"name": name.strip(), "type": ftype, "values": np.ones(len(self.units)),
                             "labels": {}})
        self._rebuild()
        self.flist.setCurrentRow(len(self.factors) - 1)

    def _name_ok(self, name, skip=None):
        if not name.isprintable() or not name:
            error(self, "Invalid name.")
            return False
        names = [f["name"] for i, f in enumerate(self.factors) if i != skip] + list(getattr(self, "other_names", []))
        if name in names:
            error(self, f"A factor named '{name}' exists already (names must be unique across within "
                        "and between factors).")
            return False
        return True

    def _remove(self):
        j = self._cur()
        if j is None:
            return
        del self.factors[j]
        self._rebuild()

    def _rename(self):
        j = self._cur()
        if j is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename factor", "New name:", text=self.factors[j]["name"])
        if ok and name.strip() and self._name_ok(name.strip(), skip=j):
            self.factors[j]["name"] = name.strip()
            self._rebuild()

    def _set_selected(self):
        cells = [(i.row(), i.column()) for i in self.table.selectedItems() if i.column() >= self._offset()]
        if not cells:
            error(self, "Select cells of factor columns first.")
            return
        txt, ok = QtWidgets.QInputDialog.getText(self, "Set selected cells", "Value (empty = exclude):")
        if not ok:
            return
        try:
            v = parse_float(txt)
        except ValueError:
            error(self, "Not a number.")
            return
        for r, c in cells:
            self.factors[c - self._offset()]["values"][r] = np.nan if v is None else v
        self._rebuild()

    def _fill_factorial(self):
        txt, ok = QtWidgets.QInputDialog.getText(
            self, "Fill factorial design",
            "Number of levels of each factor, slowest varying first (e.g. '2 3' for 2 x 3).\n"
            f"The product must equal the number of conditions ({len(self.units)}).\n"
            "Existing factors are replaced.")
        if not ok:
            return
        try:
            levels = [int(t) for t in txt.replace(",", " ").replace("x", " ").split()]
            if not levels or any(l < 1 for l in levels) or int(np.prod(levels)) != len(self.units):
                raise ValueError
        except ValueError:
            error(self, f"Enter level counts whose product is {len(self.units)}.")
            return
        combos = list(itertools.product(*[range(1, l + 1) for l in levels]))
        self.factors = [{"name": f"W{k + 1}", "type": dsg.CATEGORICAL,
                         "values": np.array([c[k] for c in combos], float), "labels": {}}
                        for k in range(len(levels))]
        self._rebuild()

    def _load_text(self):
        j = self._cur()
        if j is None:
            error(self, "Select or add the factor to fill first.")
            return
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Values per subject", "", "Text (*.txt *.csv);;All (*)")
        if not fn:
            return
        try:
            x = io_import.read_ascii_matrix(fn).ravel()
        except Exception as e:
            error(self, e)
            return
        if x.size != len(self.units):
            error(self, f"The file contains {x.size} values for {len(self.units)} subjects.")
            return
        self.factors[j]["values"] = x.astype(float)
        if np.any(np.abs(x[~np.isnan(x)] - np.round(x[~np.isnan(x)])) > 0):
            self.factors[j]["type"] = dsg.CONTINUOUS
        self._rebuild()

    def _import_table(self):
        dlg = TableImportDialog(self, self.units, self.filenames)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        for name, vals, ftype, labels in dlg.result_factors():
            existing = next((f for f in self.factors if f["name"] == name), None)
            if existing is not None:
                existing.update({"values": vals, "type": ftype, "labels": labels})
            elif self._name_ok(name):
                self.factors.append({"name": name, "type": ftype, "values": vals, "labels": labels})
        self._rebuild()

    def check(self) -> str:
        """Problem that prevents applying the factors ('' if none)."""
        for f in self.factors:
            if np.all(np.isnan(f["values"])):
                return f"Factor {f['name']} has no values."
        return ""

    def result(self):
        out = []
        for f in self.factors:
            spec = {"name": f["name"], "type": f["type"], "values": [float(v) for v in f["values"]]}
            if f["type"] == dsg.CATEGORICAL:
                lv = np.unique(f["values"][~np.isnan(f["values"])])
                lab = {float(v): f["labels"][float(v)] for v in lv
                       if float(v) in f["labels"] and f["labels"][float(v)] != fmt_num(v)}
                if lab:
                    spec["labels"] = lab
            out.append(spec)
        return out


class TableImportDialog(QtWidgets.QDialog):
    """Import between-subject values from an Excel / CSV table (Ragu_ImportIndFeatFromExcel)."""

    def __init__(self, parent, subjects, filenames):
        super().__init__(parent)
        self.setWindowTitle("Import between subject variables from a table")
        self.resize(760, 560)
        self.subjects = subjects
        self.filenames = filenames
        self.rows = []
        lay = QtWidgets.QVBoxLayout(self)
        g = QtWidgets.QGridLayout()
        self.file = QtWidgets.QLineEdit()
        b = QtWidgets.QPushButton("Browse...")
        b.clicked.connect(self._browse)
        g.addWidget(QtWidgets.QLabel("Table file:"), 0, 0)
        g.addWidget(self.file, 0, 1)
        g.addWidget(b, 0, 2)
        self.sheet = QtWidgets.QComboBox()
        self.sheet.currentIndexChanged.connect(self._read)
        g.addWidget(QtWidgets.QLabel("Sheet:"), 1, 0)
        g.addWidget(self.sheet, 1, 1)
        self.idcol = QtWidgets.QComboBox()
        self.idcol.currentIndexChanged.connect(self._match)
        g.addWidget(QtWidgets.QLabel("Subject ID column:"), 2, 0)
        g.addWidget(self.idcol, 2, 1)
        self.nchar = QtWidgets.QSpinBox()
        self.nchar.setRange(0, 200)
        self.nchar.setValue(8)
        self.nchar.setToolTip("The first n characters of the ID and of the data file name of the first "
                              "condition must agree (case insensitive). 0 = compare the full ID.")
        self.nchar.valueChanged.connect(self._match)
        g.addWidget(QtWidgets.QLabel("Characters to match:"), 3, 0)
        g.addWidget(self.nchar, 3, 1)
        self.match_on = QtWidgets.QComboBox()
        self.match_on.addItems(["Data file name (first condition)", "Subject label"])
        self.match_on.currentIndexChanged.connect(self._match)
        g.addWidget(QtWidgets.QLabel("Match against:"), 4, 0)
        g.addWidget(self.match_on, 4, 1)
        lay.addLayout(g)
        lay.addWidget(QtWidgets.QLabel("Columns to import (one factor each):"))
        self.cols = QtWidgets.QListWidget()
        self.cols.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
        self.cols.setMaximumHeight(140)
        lay.addWidget(self.cols)
        self.ftype = QtWidgets.QComboBox()
        self.ftype.addItems([TYPE_NAMES[dsg.CATEGORICAL], TYPE_NAMES[dsg.CONTINUOUS]])
        f2 = QtWidgets.QFormLayout()
        f2.addRow("Imported factors are:", self.ftype)
        lay.addLayout(f2)
        self.report = QtWidgets.QPlainTextEdit()
        self.report.setReadOnly(True)
        lay.addWidget(self.report)
        lay.addWidget(ok_cancel(self))

    def _browse(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Table", "", "Tables (*.xlsx *.xlsm *.csv *.txt);;All (*)")
        if not f:
            return
        self.file.setText(f)
        self.sheet.blockSignals(True)
        self.sheet.clear()
        if f.lower().endswith((".xlsx", ".xlsm")):
            try:
                self.sheet.addItems(io_import.excel_sheet_names(f))
            except Exception as e:
                error(self, e)
        self.sheet.blockSignals(False)
        self._read()

    def _read(self):
        f = self.file.text()
        try:
            if f.lower().endswith((".xlsx", ".xlsm")):
                self.rows = io_import.read_excel_rows(f, self.sheet.currentText() or None)
            else:
                self.rows = io_import.read_csv_rows(f)
        except Exception as e:
            error(self, e)
            self.rows = []
        hdr = [str(h) if h is not None else f"col{i + 1}" for i, h in enumerate(self.rows[0])] if self.rows else []
        self.idcol.blockSignals(True)
        self.idcol.clear()
        self.idcol.addItems(hdr)
        self.idcol.blockSignals(False)
        self.cols.clear()
        self.cols.addItems(hdr)
        self._match()

    def _code(self, v):
        if v is None:
            return ""
        if isinstance(v, float) and v == int(v):
            v = int(v)
        return str(v).strip()

    def _matches(self):
        if not self.rows:
            return None
        ic = self.idcol.currentIndex()
        n = self.nchar.value()
        codes = [self._code(r[ic] if ic < len(r) else None) for r in self.rows[1:]]
        idx = []
        for s, lab in enumerate(self.subjects):
            key = lab
            if self.match_on.currentIndex() == 0 and self.filenames is not None:
                key = next((x for x in self.filenames[s] if x), lab)
            key = key.lower()
            if n > 0:
                hit = [k for k, c in enumerate(codes) if c and c.lower()[:n] == key[:n]]
            else:
                hit = [k for k, c in enumerate(codes) if c and key.startswith(c.lower())]
            idx.append(hit)
        return idx

    def _match(self):
        m = self._matches()
        if m is None:
            return
        lines = []
        miss = [self.subjects[s] for s, h in enumerate(m) if len(h) == 0]
        dup = [self.subjects[s] for s, h in enumerate(m) if len(h) > 1]
        lines.append(f"{sum(len(h) == 1 for h in m)} of {len(m)} subjects matched.")
        if miss:
            lines.append("Not found (will be excluded): " + ", ".join(miss))
        if dup:
            lines.append("Duplicate matches (will be excluded): " + ", ".join(dup))
        self.report.setPlainText("\n".join(lines))

    def accept(self):
        if not self.cols.selectedItems():
            error(self, "Select at least one column to import.")
            return
        super().accept()

    def result_factors(self):
        m = self._matches() or []
        out = []
        ftype = dsg.CATEGORICAL if self.ftype.currentIndex() == 0 else dsg.CONTINUOUS
        for it in self.cols.selectedItems():
            c = self.cols.row(it)
            raw = []
            for s, h in enumerate(m):
                v = None
                if len(h) == 1:
                    row = self.rows[1 + h[0]]
                    v = row[c] if c < len(row) else None
                raw.append(v)
            vals = np.full(len(self.subjects), np.nan)
            texts = {}
            for s, v in enumerate(raw):
                if v is None or str(v).strip() == "":
                    continue
                try:
                    vals[s] = float(v)
                except (TypeError, ValueError):
                    texts.setdefault(str(v).strip(), []).append(s)
            labels = {}
            this_type = ftype
            if texts:
                # text categories are coded 1..k and keep their text as level label
                this_type = dsg.CATEGORICAL
                for k, (txt, members) in enumerate(sorted(texts.items()), start=1):
                    vals[members] = k
                    labels[float(k)] = txt
            name = "".join(ch for ch in it.text() if ch.isprintable()).strip() or f"B{c + 1}"
            out.append((name, vals, this_type, labels))
        return out


class DesignDialog(QtWidgets.QDialog):
    """Within and between subject factors of a design, in two tabs.

    Editable when a design is added (Data \u2192 Add Design); read-only when the design of a node is
    shown (context menu)."""

    def __init__(self, parent, ds: dict, title: str, read_only=False, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1080, 720)
        lay = QtWidgets.QVBoxLayout(self)
        if note:
            lab = QtWidgets.QLabel(note)
            lab.setWordWrap(True)
            lay.addWidget(lab)
        self.tabs = QtWidgets.QTabWidget()
        self.within = FactorDesignPanel(self, ds["conditions"], ds["within"], False, read_only=read_only,
                                        other_names=lambda: [f["name"] for f in self.between.factors])
        self.between = FactorDesignPanel(self, ds["subjects"], ds["between"], True, ds["include"],
                                         ds.get("filenames"), read_only=read_only,
                                         other_names=lambda: [f["name"] for f in self.within.factors])
        self.tabs.addTab(self.within, f"Within subject factors ({len(ds['within'])})" if read_only
                         else "Within subject factors (conditions)")
        self.tabs.addTab(self.between, f"Between subject factors ({len(ds['between'])})" if read_only
                         else "Between subject factors (subjects)")
        lay.addWidget(self.tabs, 1)
        if read_only:
            bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
            bb.rejected.connect(self.reject)
            bb.accepted.connect(self.accept)
        else:
            bb = ok_cancel(self)
        lay.addWidget(bb)

    def accept(self):
        if not self.within.read_only:
            for panel in (self.within, self.between):
                msg = panel.check()
                if msg:
                    self.tabs.setCurrentWidget(panel)
                    error(self, msg)
                    return
            if not self.within.factors and not self.between.factors:
                error(self, "Define at least one within or between subject factor.")
                return
        super().accept()

    def result(self):
        """(within factors, between factors, include)"""
        return self.within.result(), self.between.result(), [bool(x) for x in self.between.include]
