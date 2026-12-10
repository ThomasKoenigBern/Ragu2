"""Modal start screen: acknowledgement of the references to cite."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from .. import __version__

REFERENCES = [
    ("Ragu in general and the TANOVA",
     "Habermann M, Weusmann D, Stein M, Koenig T (2018). A student's guide to randomization statistics for "
     "multichannel event-related potentials using Ragu. <i>Frontiers in Neuroscience</i>, 12, 355.",
     "https://doi.org/10.3389/fnins.2018.00355"),
    ("Microstate statistics",
     "Koenig T, Stein M, Grieder M, Kottlow M (2014). A tutorial on data-driven methods for statistically "
     "assessing ERP topographies. <i>Brain Topography</i>, 27(1), 72–83.",
     "https://doi.org/10.1007/s10548-013-0310-1"),
    ("Topographic consistency test (TCT)",
     "Koenig T, Melie-García L (2010). A method to determine the presence of averaged event-related "
     "fields using randomization tests. <i>Brain Topography</i>, 23(3), 233–242.",
     "https://doi.org/10.1007/s10548-010-0142-1"),
    ("TANCOVA (continuous predictors)",
     "Koenig T, Melie-García L, Stein M, Strik W, Lehmann C (2008). Establishing correlations of scalp "
     "field maps with other experimental variables using covariance analysis and resampling methods. "
     "<i>Clinical Neurophysiology</i>, 119(6), 1262–1270.",
     "https://doi.org/10.1016/j.clinph.2007.12.023"),
]


def references_html() -> str:
    rows = "".join(f"<tr><td valign='top'><b>{what}</b></td><td>{ref}<br><a href='{url}'>{url}</a></td></tr>"
                   for what, ref, url in REFERENCES)
    return f"<table cellspacing='6'>{rows}</table>"


class CitationDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome to Ragu2")
        self.setModal(True)
        self.resize(760, 560)
        lay = QtWidgets.QVBoxLayout(self)
        tb = QtWidgets.QTextBrowser()
        tb.setOpenExternalLinks(True)
        tb.setHtml(
            f"<h2>Ragu2 {__version__}</h2><p>Randomization statistics for ERP / EEG map series.</p>"
            "<p>Ragu2 is free software. When you publish results obtained with it, please cite the papers that "
            "describe the methods you used:</p>" + references_html())
        lay.addWidget(tb, 1)
        self.ack = QtWidgets.QCheckBox("I will cite the relevant papers when publishing results obtained with Ragu2.")
        lay.addWidget(self.ack)
        bb = QtWidgets.QDialogButtonBox()
        self.ok = bb.addButton("Continue", QtWidgets.QDialogButtonBox.AcceptRole)
        quit_b = bb.addButton("Quit", QtWidgets.QDialogButtonBox.RejectRole)
        self.ok.setEnabled(False)
        self.ack.toggled.connect(self.ok.setEnabled)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        quit_b.setAutoDefault(False)


def ask_citation() -> bool:
    """Show the welcome / citation dialog once for every new version of Ragu2 (the acknowledged
    version is remembered); returns False if the user quits."""
    st = QtCore.QSettings("Ragu2", "Ragu2")
    if st.value("citation_acknowledged_version", "") == __version__:
        return True
    if CitationDialog().exec() != QtWidgets.QDialog.Accepted:
        return False
    st.setValue("citation_acknowledged_version", __version__)
    return True
