"""Start the Ragu2 GUI."""
from __future__ import annotations

import sys


def run(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    import matplotlib
    matplotlib.use("QtAgg")
    from PySide6 import QtWidgets

    from .main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(argv)
    app.setApplicationName("Ragu2")
    app.setOrganizationName("Ragu2")
    from .citation import CitationDialog
    if CitationDialog().exec() != QtWidgets.QDialog.Accepted:
        return 0
    w = MainWindow()
    w.show()
    if len(argv) > 1 and argv[1].lower().endswith(".mat"):
        w.load_file(argv[1])
    return app.exec()
