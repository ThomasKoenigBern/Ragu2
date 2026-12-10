"""Shared GUI helpers."""
from __future__ import annotations

import math
import traceback

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6 import QtCore, QtWidgets

from ..core.project import RaguError
from ..core.stats import Cancelled


class MplCanvas(FigureCanvasQTAgg):
    """Figure canvas; ``resized`` is emitted (once) after the size of the canvas has settled,
    for figures whose layout depends on the figure size (factor headers)."""
    resized = QtCore.Signal()

    def __init__(self, parent=None, figsize=(6, 4), dpi=100):
        self.figure = Figure(figsize=figsize, dpi=dpi, layout=None)
        super().__init__(self.figure)
        self.setParent(parent)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self._rs_timer = QtCore.QTimer(self)
        self._rs_timer.setSingleShot(True)
        self._rs_timer.setInterval(200)
        self._rs_timer.timeout.connect(self.resized.emit)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rs_timer.start()


def canvas_with_toolbar(parent=None, figsize=(6, 4)):
    w = QtWidgets.QWidget(parent)
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    c = MplCanvas(w, figsize)
    tb = NavigationToolbar2QT(c, w)
    tb.setIconSize(QtCore.QSize(14, 14))
    tb.setStyleSheet("QToolBar { spacing: 1px; padding: 0px; } QToolButton { padding: 1px; margin: 0px; }")
    tb.setMaximumHeight(24)
    f = tb.font()
    f.setPointSizeF(max(7.0, f.pointSizeF() - 2))
    tb.setFont(f)
    lay.addWidget(tb)
    lay.addWidget(c)
    return w, c


def error(parent, msg, title="Ragu2"):
    QtWidgets.QMessageBox.critical(parent, title, str(msg))


def info(parent, msg, title="Ragu2"):
    QtWidgets.QMessageBox.information(parent, title, str(msg))


def ask(parent, msg, title="Ragu2") -> bool:
    r = QtWidgets.QMessageBox.question(parent, title, msg,
                                       QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                       QtWidgets.QMessageBox.No)
    return r == QtWidgets.QMessageBox.Yes


def run_with_progress(parent, title, fn, *args, **kwargs):
    """Run ``fn(*args, progress=cb, **kwargs)`` with a modal progress dialog.

    Returns (ok, result). Errors are reported to the user.
    """
    dlg = QtWidgets.QProgressDialog(title, "Cancel", 0, 1000, parent)
    dlg.setWindowTitle("Ragu2")
    dlg.setWindowModality(QtCore.Qt.WindowModal)
    dlg.setMinimumDuration(300)
    dlg.setMinimumWidth(420)
    dlg.setValue(0)
    state = {"last": 0.0}

    def cb(frac, msg=""):
        frac = 0.0 if frac is None or not math.isfinite(frac) else min(max(frac, 0.0), 1.0)
        dlg.setValue(int(frac * 1000))
        if msg:
            dlg.setLabelText(f"{title}\n{msg}")
        QtWidgets.QApplication.processEvents()
        return not dlg.wasCanceled()

    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        res = fn(*args, progress=cb, **kwargs)
        return True, res
    except Cancelled:
        info(parent, "The computation was cancelled.")
        return False, None
    except RaguError as e:
        error(parent, e)
        return False, None
    except Exception as e:  # unexpected
        traceback.print_exc()
        error(parent, f"{type(e).__name__}: {e}")
        return False, None
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()
        dlg.reset()
        dlg.close()
        dlg.deleteLater()


def guarded(parent, fn, *args, **kwargs):
    """Call fn and report RaguError / other errors in a message box."""
    try:
        return True, fn(*args, **kwargs)
    except RaguError as e:
        error(parent, e)
    except Exception as e:
        traceback.print_exc()
        error(parent, f"{type(e).__name__}: {e}")
    return False, None


def parse_float(text, allow_empty=True):
    t = str(text).strip()
    if t == "" or t.lower() == "nan":
        if allow_empty:
            return None
        raise ValueError("A number is required.")
    return float(t.replace(",", "."))


def fmt_num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    v = float(v)
    return str(int(v)) if v == int(v) else f"{v:g}"


def grid_shape(n, aspect=1.4):
    if n <= 0:
        return 1, 1
    cols = max(1, int(math.ceil(math.sqrt(n * aspect))))
    cols = min(cols, n)
    rows = int(math.ceil(n / cols))
    return rows, cols


class ButtonRow(QtWidgets.QWidget):
    def __init__(self, buttons, parent=None, stretch_first=False):
        super().__init__(parent)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        if stretch_first:
            lay.addStretch(1)
        for b in buttons:
            lay.addWidget(b)
        if not stretch_first:
            lay.addStretch(1)


def ok_cancel(dialog):
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dialog.accept)
    bb.rejected.connect(dialog.reject)
    return bb


def pfmt(p, decimals: int = 4) -> str:
    """A p-value as text; values that would round to zero are shown as '< 0.0001' (a randomization
    p-value is never 0: its minimum is 1 / number of runs)."""
    try:
        p = float(p)
    except (TypeError, ValueError):
        return "n/a"
    if p != p:
        return "n/a"
    lim = 10.0 ** -decimals
    if round(p, decimals) < lim:
        return f"< {lim:.{decimals}f}"
    return f"{p:.{decimals}f}"


def p_is(p, decimals: int = 4) -> str:
    """'= 0.0123' or '< 0.0001', to follow 'p '."""
    t = pfmt(p, decimals)
    return t if t.startswith("<") or t == "n/a" else "= " + t


class TimeSpinBox(QtWidgets.QDoubleSpinBox):
    """Latency entry: the arrow buttons / keys move to the neighbouring time frame (one sampling
    interval), starting from the frame nearest to the current value; typed values are kept."""

    def __init__(self, times, decimals: int = 3, parent=None):
        super().__init__(parent)
        self._t = np.asarray(times, float).ravel()
        self.setDecimals(decimals)
        dt = float(self._t[1] - self._t[0]) if self._t.size > 1 else 1.0
        self.setSingleStep(abs(dt))
        lo, hi = (float(self._t.min()), float(self._t.max())) if self._t.size else (-1e9, 1e9)
        self.setRange(lo, hi)
        self.setKeyboardTracking(False)

    def stepBy(self, steps: int):
        if self._t.size < 2:
            return super().stepBy(steps)
        i = int(np.argmin(np.abs(self._t - self.value())))
        on_grid = abs(self._t[i] - self.value()) < 1e-9 * max(1.0, abs(self.singleStep()))
        if not on_grid:        # first step: to the neighbouring frame in the step direction
            i = int(np.searchsorted(self._t, self.value())) - (1 if steps < 0 else 0)
            steps -= int(np.sign(steps))
        i = int(np.clip(i + steps, 0, self._t.size - 1))
        self.setValue(float(self._t[i]))


class DurationSpinBox(QtWidgets.QDoubleSpinBox):
    """Duration entry (e.g. a window width) whose arrow buttons step by one sampling interval."""

    def __init__(self, delta_x: float, max_value: float = 1e6, decimals: int = 3, parent=None):
        super().__init__(parent)
        dx = abs(float(delta_x)) or 1.0
        self.setDecimals(decimals)
        self.setSingleStep(dx)
        self.setRange(dx, max_value)
        self.setKeyboardTracking(False)
