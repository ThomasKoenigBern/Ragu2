"""Icons of the node types of the project tree.

Every node type has an icon file in the folder ``icon_files`` next to this module, named after the
node type: ``raw``, ``processed``, ``topographic_test``, ``gfp_test``, ``tct``,
``microstate_maps``, ``microstate_stats``. A ``.png`` file is used if present, otherwise the
``.svg`` file; if neither exists the icon is drawn by the code below. The files can be edited
with any image editor (SVG: e.g. Inkscape; drawn on a 32 x 32 canvas; PNG: square, transparent
background, e.g. 64 x 64 pixels). Missing SVG files can be regenerated from the built-in
drawings with ``python -m ragu2.gui.icons`` (existing files are not overwritten; ``--force``
overwrites them).
"""
from __future__ import annotations

import math
import os
import sys

from PySide6 import QtCore, QtGui

_CACHE: dict = {}
SIZE = 32

BLUE, RED = QtGui.QColor("#2b5fd9"), QtGui.QColor("#d93b2b")
MS_COLS = ["#1f6fe0", "#20a020", "#e03030", "#00b0b0"]

KIND_LABEL = {"raw": "Raw data", "processed": "Processed data", "topographic_test": "Topographic test (TANOVA)",
              "gfp_test": "GFP test", "tct": "Topographic consistency test",
              "microstate_maps": "Microstate maps", "microstate_stats": "Microstate statistics",
              "analysis_run": "Analysis (information on one TANOVA / GFP / microstate statistics call)",
              "design": "Design (within and between subject factors)"}


def _pen(color, w=2.0):
    p = QtGui.QPen(QtGui.QColor(color))
    p.setWidthF(w)
    p.setCapStyle(QtCore.Qt.RoundCap)
    p.setJoinStyle(QtCore.Qt.RoundJoin)
    return p


def _wave(p, rect, color, noisy, w=2.2):
    """An ERP-like trace (P1-N1-P2 shape), optionally with noise."""
    x0, y0, wd, ht = rect
    path = QtGui.QPainterPath()
    n = 60
    for i in range(n + 1):
        u = i / n
        v = (0.9 * math.exp(-((u - 0.25) / 0.07) ** 2) - 1.0 * math.exp(-((u - 0.45) / 0.08) ** 2)
             + 0.7 * math.exp(-((u - 0.72) / 0.12) ** 2))
        if noisy:
            v += 0.22 * math.sin(i * 2.3) * math.cos(i * 0.7)
        x, y = x0 + u * wd, y0 + ht / 2 - v * ht / 2.4
        path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
    p.setPen(_pen(color, w))
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawPath(path)


def _head(p, cx, cy, r, left=BLUE, right=RED, outline="#333333", w=1.6, split="vertical"):
    """A small topographic map: head with nose, two polarities."""
    # two half discs (no clipping, so that the drawing can be exported as plain SVG)
    box = QtCore.QRectF(cx - r, cy - r, 2 * r, 2 * r)
    start = 90 if split == "vertical" else 180      # left half / lower half first
    for col, a0 in ((left, start), (right, start + 180)):
        half = QtGui.QPainterPath()
        half.moveTo(cx, cy)
        half.arcTo(box, a0, 180)
        half.closeSubpath()
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(col))
        p.drawPath(half)
    p.setPen(_pen(outline, w))
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawEllipse(QtCore.QPointF(cx, cy), r, r)
    nose = QtGui.QPolygonF([QtCore.QPointF(cx - r * 0.25, cy - r * 0.95), QtCore.QPointF(cx, cy - r * 1.3),
                            QtCore.QPointF(cx + r * 0.25, cy - r * 0.95)])
    p.drawPolyline(nose)


def _draw(kind, p):
    s = SIZE
    if kind == "design":
        # a 2 x 3 grid of cells (factor levels) with a header row: the design table
        p.setPen(_pen("#4a3d8f", 1.3))
        p.setBrush(QtGui.QColor("#ece9fb"))
        p.drawRoundedRect(QtCore.QRectF(3, 5, 26, 22), 2.5, 2.5)
        p.setBrush(QtGui.QColor("#7b68d9"))
        p.drawRect(QtCore.QRectF(3, 5, 26, 6))
        p.setPen(_pen("#4a3d8f", 1.0))
        for x in (11.7, 20.3):
            p.drawLine(QtCore.QPointF(x, 11), QtCore.QPointF(x, 27))
        p.drawLine(QtCore.QPointF(3, 19), QtCore.QPointF(29, 19))
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#e0533f"))
        p.drawEllipse(QtCore.QPointF(16, 15), 2.0, 2.0)
        p.setBrush(QtGui.QColor("#2b8a3e"))
        p.drawEllipse(QtCore.QPointF(24.6, 23), 2.0, 2.0)
        return
    if kind == "analysis_run":
        # sheet with an "i": information about an analysis
        p.setPen(_pen("#5a6472", 1.4))
        p.setBrush(QtGui.QColor("#f4f6fa"))
        p.drawRoundedRect(QtCore.QRectF(5, 3, 22, 26), 3, 3)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#2b5fd9"))
        p.drawEllipse(QtCore.QPointF(16, 9.5), 2.2, 2.2)
        p.drawRoundedRect(QtCore.QRectF(14, 13.5, 4, 11.5), 1.2, 1.2)
        return
    if kind == "raw":
        p.setPen(_pen("#9aa4b4", 1.2))
        p.drawLine(3, s / 2, s - 3, s / 2)
        _wave(p, (3, 5, s - 6, s - 10), "#1d3f8f", noisy=True, w=1.8)
    elif kind == "processed":
        p.setPen(_pen("#9aa4b4", 1.2))
        p.drawLine(3, s / 2, s - 3, s / 2)
        _wave(p, (3, 5, s - 6, s - 10), "#14946e", noisy=False, w=2.4)
        # small funnel = filter / processing
        p.setPen(_pen("#a05a00", 1.2))
        p.setBrush(QtGui.QColor("#ffb020"))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(20, 21), QtCore.QPointF(30, 21), QtCore.QPointF(26.5, 26),
                                       QtCore.QPointF(26.5, 30), QtCore.QPointF(23.5, 30),
                                       QtCore.QPointF(23.5, 26)]))
    elif kind == "topographic_test":
        # two different maps compared: TANOVA
        _head(p, 10, 13, 7.5)
        _head(p, 22, 20, 7.5, split="horizontal")
        _p_badge(p)
    elif kind == "gfp_test":
        p.setPen(QtCore.Qt.NoPen)
        path = QtGui.QPainterPath(QtCore.QPointF(3, s - 4))
        for i in range(41):
            u = i / 40
            v = 0.9 * math.exp(-((u - 0.35) / 0.12) ** 2) + 0.6 * math.exp(-((u - 0.72) / 0.1) ** 2)
            path.lineTo(3 + u * (s - 6), s - 4 - v * (s - 10))
        path.lineTo(s - 3, s - 4)
        path.closeSubpath()
        p.setBrush(QtGui.QColor("#b48ae6"))
        p.drawPath(path)
        p.setPen(_pen("#5b2a9c", 1.6))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawPath(path)
        _p_badge(p)
    elif kind == "tct":
        # one map with a consistency check mark
        _head(p, 13, 15, 10)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#ffffff"))
        p.drawEllipse(QtCore.QPointF(24.5, 24.5), 7, 7)
        p.setPen(_pen("#14a03c", 3.0))
        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(20.5, 24.5), QtCore.QPointF(23.5, 28),
                                        QtCore.QPointF(29.5, 20)]))
    elif kind == "microstate_maps":
        for i, (cx, cy) in enumerate([(8.5, 9.5), (23.5, 9.5), (8.5, 24), (23.5, 24)]):
            c = QtGui.QColor(MS_COLS[i])
            _head(p, cx, cy, 6.3, left=c.lighter(170), right=c, outline=c.darker(150), w=1.4,
                  split="vertical" if i % 2 else "horizontal")
    elif kind == "microstate_stats":
        # microstate sequence over GFP, with a p badge
        segs = [(3, 9, 0), (9, 17, 1), (17, 23, 2), (23, 29, 3)]
        for a, b, c in segs:
            h = [10, 16, 12, 8][c]
            p.fillRect(QtCore.QRectF(a, s - 5 - h, b - a, h), QtGui.QColor(MS_COLS[c]))
        p.setPen(_pen("#222222", 1.4))
        p.drawLine(2, s - 5, s - 2, s - 5)
        _p_badge(p)
    else:
        p.setPen(_pen("#666666", 1.5))
        p.drawRect(6, 6, s - 12, s - 12)


def _p_badge(p):
    """Small 'p' badge in the upper right corner: a statistical test."""
    p.setPen(_pen("#7a5200", 1.0))
    p.setBrush(QtGui.QColor("#ffd34d"))
    p.drawEllipse(QtCore.QPointF(25.5, 6.5), 6, 6)
    f = QtGui.QFont()
    f.setPixelSize(10)
    f.setBold(True)
    f.setItalic(True)
    txt = QtGui.QPainterPath()                    # text as outline: independent of fonts in SVG
    txt.addText(0, 0, f, "p")
    br = txt.boundingRect()
    txt.translate(25.5 - br.center().x(), 6.5 - br.center().y())
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor("#3a2600"))
    p.drawPath(txt)


ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon_files")


def icon_file(kind: str) -> str | None:
    """The icon file of a node type (PNG before SVG), or None."""
    for ext in (".png", ".svg"):
        fn = os.path.join(ICON_DIR, kind + ext)
        if os.path.isfile(fn):
            return fn
    return None


def node_icon(kind: str) -> QtGui.QIcon:
    if kind not in _CACHE:
        fn = icon_file(kind)
        if fn is not None:
            icon = QtGui.QIcon(fn)
            if not icon.isNull():
                _CACHE[kind] = icon
                return icon
        icon = QtGui.QIcon()
        for scale in (1, 2):
            pm = QtGui.QPixmap(SIZE * scale, SIZE * scale)
            pm.setDevicePixelRatio(scale)
            pm.fill(QtCore.Qt.transparent)
            p = QtGui.QPainter(pm)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            _draw(kind, p)
            p.end()
            icon.addPixmap(pm)
        _CACHE[kind] = icon
    return _CACHE[kind]


def export_svg(kind: str, filename: str):
    """Write the built-in drawing of a node type as an SVG file (32 x 32 canvas)."""
    from PySide6 import QtSvg
    gen = QtSvg.QSvgGenerator()
    gen.setFileName(filename)
    gen.setSize(QtCore.QSize(SIZE, SIZE))
    gen.setViewBox(QtCore.QRect(0, 0, SIZE, SIZE))
    gen.setTitle(f"Ragu2 node icon: {KIND_LABEL.get(kind, kind)}")
    p = QtGui.QPainter(gen)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    _draw(kind, p)
    p.end()


def export_all(folder: str = ICON_DIR, force: bool = False) -> list:
    """Write the SVG files of all node types that have none yet (``force``: all)."""
    os.makedirs(folder, exist_ok=True)
    out = []
    for kind in KIND_LABEL:
        fn = os.path.join(folder, kind + ".svg")
        if force or not os.path.exists(fn):
            export_svg(kind, fn)
            out.append(fn)
    return out


if __name__ == "__main__":
    from PySide6 import QtWidgets
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    written = export_all(force="--force" in sys.argv)
    print("\n".join(written) if written else "All icon files exist (use --force to overwrite).")
