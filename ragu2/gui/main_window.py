"""Main window of Ragu2."""
from __future__ import annotations

import json
import os

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__
from ..core import design as dsg
from ..core.project import RaguError  # noqa: E402
from ..core.project import (DATA_KINDS, DESIGN, GFP, MSMAPS, MSSTATS, PROCESSED, RAW, RUN, TCT, TOPO, DesignLockedError,
                            Project, ms_tests)
from . import dialogs_analysis as dla
from . import dialogs_data as dld
from . import dialogs_design as dlx
from . import dialogs_ms as dlm
from . import views
from . import views_extra as vx
from .citation import references_html
from .common import ask, error, guarded, info, run_with_progress, p_is
from .help import HelpDialog

from .icons import KIND_LABEL, node_icon


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.prj = Project()
        self.settings = QtCore.QSettings("Ragu2", "Ragu2")
        self.resize(1400, 860)

        # ---- left: tree + log
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Data and analyses"])
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        # double-click opens a node's display; it must not collapse / expand the branch
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setIconSize(QtCore.QSize(22, 22))
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.open_node(it.data(0, QtCore.Qt.UserRole)))
        self.tree.itemCollapsed.connect(self._branch_collapsed)
        self.tree.currentItemChanged.connect(lambda *_: self._update_actions())

        logw = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(logw)
        ll.setContentsMargins(0, 0, 0, 0)
        hl = QtWidgets.QHBoxLayout()
        hl.addWidget(QtWidgets.QLabel("Python calls"))
        hl.addStretch(1)
        for txt, fn in (("Copy", self._copy_log), ("Save script...", self._save_script)):
            b = QtWidgets.QToolButton()
            b.setText(txt)
            b.clicked.connect(fn)
            hl.addWidget(b)
        ll.addLayout(hl)
        self.logview = QtWidgets.QPlainTextEdit()
        self.logview.setReadOnly(True)
        self.logview.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        f = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        f.setPointSize(max(8, f.pointSize() - 1))
        self.logview.setFont(f)
        ll.addWidget(self.logview)

        lsplit = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        lsplit.addWidget(self.tree)
        lsplit.addWidget(logw)
        lsplit.setSizes([560, 220])

        # ---- right: results panel (tabs, or separate windows after "Arrange all")
        self.mdi = QtWidgets.QMdiArea()
        self.mdi.setViewMode(QtWidgets.QMdiArea.TabbedView)
        self.mdi.setTabsClosable(True)
        self.mdi.setTabsMovable(True)
        self.mdi.setDocumentMode(True)
        self.mdi.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.mdi.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.mdi.viewport().installEventFilter(self)
        self.yoke = views.Yoke()
        self._retile_timer = QtCore.QTimer(self)
        self._retile_timer.setSingleShot(True)
        self._retile_timer.setInterval(60)
        self._retile_timer.timeout.connect(self._retile_if_arranged)

        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        split.addWidget(lsplit)
        split.addWidget(self.mdi)
        split.setSizes([330, 1070])
        self.setCentralWidget(split)
        self._build_menu()
        self.statusBar().showMessage("Start with Data \u2192 Import \u2192 Import Data... or File \u2192 Open... "
                                     "Double-click a node to show its results, right-click for more options; "
                                     "F1 for help.")
        self._attach_project(self.prj)

    # ------------------------------------------------------------------ menu
    def _act(self, menu, text, slot, shortcut=None, tip=None):
        a = QtGui.QAction(text, self)
        a.triggered.connect(slot)
        # keep every item in its menu (on macOS, Qt would otherwise move items such as
        # "Options...", "About" or "Exit" to the application menu)
        a.setMenuRole(QtGui.QAction.NoRole)
        if shortcut:
            a.setShortcut(QtGui.QKeySequence(shortcut))
        if tip:
            a.setStatusTip(tip)
        menu.addAction(a)
        return a

    def _build_menu(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        self._act(m, "&Open...", self.load, QtGui.QKeySequence.Open)
        self.m_recent = m.addMenu("Open &Recent")
        self.m_recent.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        self._act(m, "&Close", self.close_project, QtGui.QKeySequence.Close)
        self.a_save = self._act(m, "&Save", self.save, QtGui.QKeySequence.Save)
        self._act(m, "Save &As...", self.save_as, QtGui.QKeySequence.SaveAs)
        m.addSeparator()
        self._act(m, "E&xit", self.close, QtGui.QKeySequence.Quit)

        m = mb.addMenu("&Data")
        mi = m.addMenu("&Import")
        self._act(mi, "Import &Data...", self.import_data, "Ctrl+I")
        self.a_props = self._act(mi, "Data &Properties...", self.data_properties)
        self.a_montage = self._act(mi, "&Montage...", self.montage)
        mp = m.addMenu("&Process")
        self.a_filter = self._act(mp, "&Filter...", self.filter_data)
        self.a_baseline = self._act(mp, "&Baseline Correction...", self.baseline)
        self.a_info = self._act(mp, "&Info", self.processing_info)
        self.a_design = self._act(m, "Add &Design...", self.add_design,
                                  tip="Define within and between subject factors; creates a design node below "
                                      "the selected data node")

        m = mb.addMenu("&Analyze")
        self.a_tct = self._act(m, "Topographic &Consistency...", self.tct)
        m.addSeparator()
        self.a_topo = self._act(m, "&TANOVA...", lambda: self.tests("topographic"),
                                tip="Topographic tests of main effects and interactions")
        self.a_contrast = self._act(m, "Co&ntrasts (t-Maps)...", self.contrast,
                                    tip="t-maps and a simple TANOVA for a user-defined contrast (as Ragu's t-mapper)")
        m.addSeparator()
        self.a_gfp = self._act(m, "&GFP Tests...", lambda: self.tests("gfp"))
        m.addSeparator()
        self.a_ms_ident = self._act(m, "&Identify Microstate Maps...", self.ms_identify,
                                    tip="Identify microstate maps in the data, or load them from a file")
        self.a_ms_stats = self._act(m, "Microstate &Statistics...", self.ms_stats)
        m.addSeparator()
        self._act(m, "&Options...", self.options, tip="Randomization runs, p threshold and random seed")

        m = mb.addMenu("&View")
        self._act(m, "&Arrange All", self.arrange_all, "Ctrl+Shift+A",
                  "Show all displays as separate windows in the results panel")
        self._act(m, "Show as &Tabs", self.show_as_tabs, "Ctrl+Shift+T")
        m.addSeparator()
        self._act(m, "&Close All", self.close_all, "Ctrl+Shift+W")

        m = mb.addMenu("&Help")
        self._act(m, "&Help Contents", self.help, QtGui.QKeySequence.HelpContents)
        self._act(m, "Check for &Updates...", self.check_updates, None,
                  "Compare with the latest version on GitHub and install it")
        self._act(m, "&About Ragu2", self.about)

    # ---------------------------------------------------------- project glue
    def _attach_project(self, prj: Project):
        self.prj = prj
        prj.on_log = self._on_log
        self.logview.setPlainText("\n".join(prj.log))
        for sw in self.mdi.subWindowList():
            if isinstance(self.view_of(sw), views.BaseView):
                sw.close()
        self.rebuild_tree()
        self._update_title()

    def _on_log(self, line):
        self.logview.appendPlainText(line)
        self._update_title()

    def _update_title(self):
        name = os.path.basename(self.prj.filename) if self.prj.filename else "untitled"
        self.setWindowTitle(f"Ragu2 – {name}{' *' if self.prj.modified else ''}")

    def rebuild_tree(self, select: str | None = None):
        cur = select or self.current_id()
        # remember which branches the user collapsed, so that rebuilding keeps them as they were
        collapsed = set()
        it = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            if item.childCount() and not item.isExpanded():
                collapsed.add(item.data(0, QtCore.Qt.UserRole))
            it += 1
        self.tree.blockSignals(True)
        self.tree.clear()
        items = {}
        def add(node, parent_item):
            it = QtWidgets.QTreeWidgetItem([node.name])
            it.setData(0, QtCore.Qt.UserRole, node.id)
            it.setIcon(0, node_icon(node.kind))
            tip = f"{node.id}: {KIND_LABEL.get(node.kind, node.kind.replace('_', ' '))}"
            if node.is_test:
                tip += f", min p {p_is(np.min(node.results['p']))}"
            if node.kind == MSSTATS:
                for r in ms_tests(node):
                    p = np.asarray(r.get("p", []), float)
                    if p.size and np.isfinite(p).any():
                        tip += f"; {dsg.term_label(r['term'])}: min p {p_is(np.nanmin(p))}"
            if node.kind == RUN:
                tip += "; effects: " + "; ".join(dsg.term_label(t) for t in node.params.get("terms", []))
                ftxt = self.prj.filter_description(node.id, node.params.get("filter"))
                tip += f"; filter: {ftxt}" if ftxt else "; no filter"
            if node.kind == TCT:
                p = np.asarray(node.results.get("p", []), float)
                if p.size:
                    tip += f", min p {p_is(np.nanmin(p))}"
            it.setToolTip(0, tip)
            if parent_item is None:
                self.tree.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
            items[node.id] = it
            for c in self.prj.children(node.id):
                add(c, it)

        for r in self.prj.roots():
            add(r, None)
        self.tree.expandAll()
        for nid in collapsed:
            if nid in items and nid != cur:
                items[nid].setExpanded(False)
        if cur in items:
            self.tree.setCurrentItem(items[cur])
        elif items:
            self.tree.setCurrentItem(list(items.values())[-1])
        self.tree.blockSignals(False)
        self._update_actions()
        self._update_title()

    def _branch_collapsed(self, item):
        """Close the displays of the nodes hidden by collapsing a branch (not of the collapsed node)."""
        nid = item.data(0, QtCore.Qt.UserRole)
        try:
            hidden = {d.id for d in self.prj.descendants(nid)}
        except Exception:      # noqa: BLE001 - node no longer in the project
            return
        for sw in list(self.mdi.subWindowList()):
            v = self.view_of(sw)
            if getattr(v, "nid", None) in hidden:
                sw.close()

    def current_id(self):
        it = self.tree.currentItem()
        if it is None:
            return None
        nid = it.data(0, QtCore.Qt.UserRole)
        return nid if nid in self.prj.nodes else None

    def current(self):
        nid = self.current_id()
        return self.prj.nodes.get(nid) if nid else None

    def _update_actions(self):
        n = self.current()
        has = n is not None
        for a in (self.a_props, self.a_montage):
            a.setEnabled(has)
        self.a_design.setEnabled(has and n.is_data and not self.prj.has_design(n.id))
        data = has and n.is_data
        test_children = data and any(c.is_analysis for c in self.prj.children(n.id))
        filtered = data and any(s.get("type") == "filter" for s in self.prj.processing_steps(n.id))
        self.a_filter.setEnabled(data and not test_children and not filtered)
        self.a_baseline.setEnabled(data and not test_children)
        self.a_info.setEnabled(has)
        design = has and self.prj.has_design(n.id)
        start = self.prj.analysis_start(n.id) if has else None
        run_of = n.params.get("analysis") if has and n.kind == RUN else None
        tct_start = self.prj.analysis_start(n.parent) if has and n.kind == TCT else start
        self.a_tct.setEnabled(bool(design) and (tct_start.is_data or tct_start.kind == TOPO)
                              and run_of in (None, "tct", "topographic"))
        self.a_topo.setEnabled(bool(design) and has and (start.is_data or start.kind == TOPO)
                               and run_of in (None, "topographic"))
        self.a_gfp.setEnabled(bool(design) and has and (start.is_data or start.kind == GFP)
                              and run_of in (None, "gfp"))
        self.a_contrast.setEnabled(bool(design) and (data or n.kind == TOPO))
        ms_node = has and (n.kind in (MSMAPS, MSSTATS) or run_of == "microstates")
        self.a_ms_ident.setEnabled(bool(design) and data)
        self.a_ms_stats.setEnabled(bool(ms_node))

    def _need(self, data_only=False):
        n = self.current()
        if n is None:
            error(self, "Select a node in the tree first (or import data).")
            return None
        if data_only and not n.is_data:
            error(self, "Select a data node.")
            return None
        return n

    # ------------------------------------------------------------- tabs
    @staticmethod
    def _key_str(key):
        return repr(tuple(key))

    def find_window(self, key):
        k = self._key_str(key)
        for sw in self.mdi.subWindowList():
            if sw.property("ragu_key") == k:
                return sw
        return None

    def open_tab(self, widget, title, key=None, select=True):
        """Show a display in the results panel (as tab or window, depending on the view mode)."""
        # the scroll area lets every window take any size (needed for equal tiling)
        holder = QtWidgets.QScrollArea()
        holder.setWidgetResizable(True)
        holder.setFrameShape(QtWidgets.QFrame.NoFrame)
        holder.setWidget(widget)
        widget.setMinimumSize(320, 220)
        sw = self.mdi.addSubWindow(holder)
        sw.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        sw.setMinimumSize(160, 120)
        sw.destroyed.connect(self._schedule_retile)
        sw.setWindowTitle(title)
        sw.setToolTip(title)
        sw.setProperty("ragu_key", self._key_str(key if key is not None else (id(widget),)))
        sw.show()
        if select:
            self.mdi.setActiveSubWindow(sw)
        self._retile_timer.start()
        return sw

    @staticmethod
    def view_of(sw):
        w = sw.widget()
        if isinstance(w, QtWidgets.QScrollArea):
            w = w.widget()
        return w

    def activate(self, sw):
        if sw.isMinimized():
            sw.showNormal()
        self.mdi.setActiveSubWindow(sw)

    def _close_tabs_of_missing_nodes(self):
        for sw in list(self.mdi.subWindowList()):
            w = self.view_of(sw)
            if isinstance(w, views.BaseView) and w.nid not in self.prj.nodes:
                sw.close()

    def close_views_of(self, cls, nid):
        sw = self.find_window((cls.__name__, nid))
        if sw is not None:
            sw.close()

    # --------------------------------------------------------------- view menu
    def arrange_all(self):
        """Show all displays as separate windows of equal size, tiled in the results panel."""
        self.mdi.setViewMode(QtWidgets.QMdiArea.SubWindowView)
        for sw in self.mdi.subWindowList():
            sw.showNormal()
        self.tile_equal()

    def _schedule_retile(self, *_):
        try:
            self._retile_timer.start()
        except RuntimeError:
            pass

    def _retile_if_arranged(self):
        if self.mdi.viewMode() == QtWidgets.QMdiArea.SubWindowView:
            self.tile_equal()

    def tile_equal(self):
        sws = [sw for sw in self.mdi.subWindowList() if not sw.isMinimized()]
        n = len(sws)
        if n == 0:
            return
        vp = self.mdi.viewport().rect()
        W, H = max(1, vp.width()), max(1, vp.height())
        best = None
        for cols in range(1, n + 1):
            rows = int(np.ceil(n / cols))
            cw, ch = W / cols, H / rows
            score = abs(np.log((cw / ch) / 1.5)) + 0.05 * (rows * cols - n)
            if best is None or score < best[0]:
                best = (score, rows, cols)
        _, rows, cols = best
        cw, ch = W // cols, H // rows
        for i, sw in enumerate(sws):
            r, c = divmod(i, cols)
            sw.showNormal()
            sw.setGeometry(c * cw, r * ch, cw, ch)

    def eventFilter(self, obj, ev):
        if obj is self.mdi.viewport() and ev.type() == QtCore.QEvent.Resize:
            self._retile_timer.start()
        return super().eventFilter(obj, ev)

    def show_as_tabs(self):
        self.mdi.setViewMode(QtWidgets.QMdiArea.TabbedView)
        sw = self.mdi.activeSubWindow()
        if sw is not None:
            sw.showMaximized()

    def close_all(self):
        self.mdi.closeAllSubWindows()

    def _short(self, n):
        return n.name if len(n.name) < 40 else n.name[:37] + "..."

    def open_node(self, nid):
        if nid not in self.prj.nodes:
            return
        n = self.prj.node(nid)
        if n.kind in (MSMAPS, MSSTATS):
            self._open_view(vx.MicrostateView, nid, self._short(n))
        elif n.kind == RUN:
            self._open_view(vx.RunInfoView, nid, self._short(n) + " (info)")
        elif n.is_test:
            self._open_view(views.TanovaView, nid, self._short(n))
        elif n.kind == TCT:
            self._open_view(views.TCTView, nid, self._short(n))
        elif n.kind == DESIGN:
            self._open_view(views.DesignViewer, nid, self._short(n))
        else:
            self.view_data(nid)

    def _open_view(self, cls, nid, title, *args, replace=False):
        """Open a display; if it is already open, activate it (or replace it with fresh results)."""
        key = (cls.__name__, nid)
        sw = self.find_window(key)
        if sw is not None:
            if not replace:
                self.activate(sw)
                return
            sw.close()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, w = guarded(self, cls, self.prj, nid, *args, yoke=self.yoke)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if ok:
            self.open_tab(w, title, key=key)

    def view_data(self, nid):
        n = self.prj.node(nid)
        self._open_view(views.DataViewer, nid, ("Data: " if n.is_data else "Test data: ") + self._short(n))

    # ------------------------------------------------------------ context menu
    def _context_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        self.tree.setCurrentItem(it)
        nid = it.data(0, QtCore.Qt.UserRole)
        n = self.prj.node(nid)
        m = QtWidgets.QMenu(self)
        m.addAction("Show Results" if n.is_analysis else "Show Data",
                    lambda: self.open_node(nid))
        m.addAction("View Data" if n.is_data else "View Data (Input / Residual of the Test)", lambda: self.view_data(nid))
        a = m.addAction("Explained Variance (Type II / III)",
                        lambda: self._open_view(views.ExpVarView, nid, "Exp. var.: " + self._short(n)))
        a.setEnabled(n.is_test)
        if n.is_test or (n.kind == RUN and n.params.get("analysis") in ("topographic", "gfp")):
            m.addAction("Overall Statistics", lambda: self.overall(nid))
        a = m.addAction("Show Design...", lambda: self.show_design(nid))
        a.setEnabled(self.prj.has_design(nid))
        m.addSeparator()
        m.addAction("Rename...", lambda: self.rename(nid))
        m.addAction("Info...", lambda: self.node_info(nid))
        m.addSeparator()
        m.addAction("Delete...", lambda: self.delete(nid))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def rename(self, nid):
        n = self.prj.node(nid)
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename node", "New name:", text=n.name)
        if ok and name.strip():
            self.prj.rename_node(nid, name.strip())
            self.rebuild_tree(nid)

    def node_info(self, nid):
        dld.InfoDialog(self, "Node information", dld.node_info_html(self.prj, nid)).exec()

    def delete(self, nid):
        n = self.prj.node(nid)
        k = len(self.prj.descendants(nid))
        if not ask(self, f"Delete '{n.name}'" + (f" and the {k} node(s) below it" if k else "") + "?"):
            return
        parent = n.parent
        self.prj.delete_node(nid)
        self._close_tabs_of_missing_nodes()
        self.rebuild_tree(parent)

    # ------------------------------------------------------------------ file
    def _maybe_save(self) -> bool:
        if not self.prj.modified:
            return True
        r = QtWidgets.QMessageBox.question(
            self, "Ragu2", "The data in memory has unsaved changes. Save them?",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Save)
        if r == QtWidgets.QMessageBox.Save:
            return self.save()
        return r == QtWidgets.QMessageBox.Discard

    def save(self) -> bool:
        if not self.prj.filename:
            return self.save_as()
        return self._save_to(self.prj.filename)

    def save_as(self) -> bool:
        d = self.prj.filename or os.path.join(self.settings.value("last_dir", os.path.expanduser("~")), "ragu2.mat")
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Ragu2 project", d, "Matlab files (*.mat)")
        if not fn:
            return False
        if not fn.lower().endswith(".mat"):
            fn += ".mat"
        return self._save_to(fn)

    def _save_to(self, fn) -> bool:
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, _ = guarded(self, self.prj.save, fn)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if ok:
            self.settings.setValue("last_dir", os.path.dirname(fn))
            self._add_recent(fn)
            self.statusBar().showMessage(f"Saved {fn}", 5000)
            self._update_title()
        return ok

    def load(self):
        if not self._maybe_save():
            return
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open Ragu2 project",
                                                      self.settings.value("last_dir", ""), "Matlab files (*.mat)")
        if fn:
            self.load_file(fn)

    def close_project(self):
        """Close the project in memory (unsaved changes are pointed out first) and start an empty one."""
        if not self._maybe_save():
            return
        self._attach_project(Project())
        self.statusBar().showMessage("Project closed", 5000)

    def load_file(self, fn):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, prj = guarded(self, Project.load, fn)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if ok:
            self.settings.setValue("last_dir", os.path.dirname(fn))
            self._add_recent(fn)
            self._attach_project(prj)
            self.statusBar().showMessage(f"Loaded {fn}", 5000)
        elif not os.path.exists(fn):
            self._remove_recent(fn)

    # ------------------------------------------------------------ recent files
    MAX_RECENT = 10

    def recent_files(self) -> list:
        v = self.settings.value("recent_files", [])
        if isinstance(v, str):          # QSettings returns a single entry as string
            v = [v]
        return [str(x) for x in (v or [])]

    def _add_recent(self, fn):
        fn = os.path.abspath(fn)
        lst = [fn] + [x for x in self.recent_files() if os.path.normcase(x) != os.path.normcase(fn)]
        self.settings.setValue("recent_files", lst[:self.MAX_RECENT])

    def _remove_recent(self, fn):
        self.settings.setValue("recent_files", [x for x in self.recent_files() if x != fn])

    def _fill_recent(self):
        m = self.m_recent
        m.clear()
        files = self.recent_files()
        for i, fn in enumerate(files):
            label = f"&{i + 1 if i < 9 else 0}  {os.path.basename(fn)}"
            a = m.addAction(label, lambda f=fn: self._open_recent(f))
            a.setMenuRole(QtGui.QAction.NoRole)
            a.setToolTip(fn)
            a.setStatusTip(fn)
            if not os.path.exists(fn):
                a.setText(label + "  (missing)")
        if not files:
            a = m.addAction("(No Recent Files)")
            a.setEnabled(False)
        else:
            m.addSeparator()
            a = m.addAction("Clear List", lambda: self.settings.setValue("recent_files", []))
            a.setMenuRole(QtGui.QAction.NoRole)
        m.setToolTipsVisible(True)

    def _open_recent(self, fn):
        if not os.path.exists(fn):
            error(self, f"The file {fn} does not exist any more; it is removed from the list.")
            self._remove_recent(fn)
            return
        if not self._maybe_save():
            return
        self.load_file(fn)

    def closeEvent(self, ev):
        if self._maybe_save():
            ev.accept()
        else:
            ev.ignore()

    def _copy_log(self):
        QtWidgets.QApplication.clipboard().setText(self.prj.script())

    def _save_script(self):
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Python script", self.settings.value("last_dir", ""),
                                                      "Python (*.py)")
        if fn:
            with open(fn, "w") as fh:
                fh.write(self.prj.script())

    # ------------------------------------------------------------------ data
    def import_data(self):
        try:
            last = json.loads(self.settings.value("last_import", "{}") or "{}")
        except (TypeError, ValueError):
            last = {}
        dlg = dld.ImportDialog(self, last)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        p = dlg.params()
        self.settings.setValue("last_import", json.dumps(p))
        common = {k: p[k] for k in ("transpose", "average_reference", "allow_missing")}
        if p["method"] == "tags":
            ok, nid = run_with_progress(self, "Importing data", self.prj.import_data, p["directory"], p["mask"],
                                        p["conditions"], **common)
        else:
            ok, nid = run_with_progress(self, "Importing data", self.prj.import_data_from_table, p["table_file"],
                                        p["directory"], sheet=p["sheet"], **common)
        if not ok:
            return
        self.rebuild_tree(nid)
        S, C, T, E = self.prj.node(nid).data.shape
        info(self, f"{S} subjects with {C} conditions loaded ({T} frames x {E} channels).\n\n"
                   "Please define the time axis now.")
        self.data_properties()
        self.view_data(nid)

    def data_properties(self):
        n = self._need()
        if n is None:
            return
        ds = self.prj.dataset(n.id)
        dlg = dld.DataPropsDialog(self, ds, self.prj.root(n.id).data.shape[2])
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            dx, on, unit = dlg.values()
            guarded(self, self.prj.set_data_properties, n.id, dx, on, unit)

    def montage(self):
        n = self._need()
        if n is None:
            return
        E = self.prj.root(n.id).data.shape[3]
        dlg = dld.MontageDialog(self, E, self.settings.value("last_montage_dir", ""))
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        spec = dlg.result_spec()
        if spec["mode"] == "file":
            self.settings.setValue("last_montage_dir", os.path.dirname(spec["filename"]))
            ok, _ = guarded(self, self.prj.set_montage, n.id, spec["filename"], axis_order=spec["axis_order"],
                            flip=spec["flip"])
        else:
            ok, _ = guarded(self, self.prj.set_montage_from_labels, n.id, spec["labels"])
        if ok:
            self.statusBar().showMessage("Montage defined", 5000)

    def filter_data(self):
        n = self._need(True)
        if n is None:
            return
        fs = self.prj.sampling_rate(n.id)
        if self.prj.dataset(n.id)["unit"] not in ("ms", "s"):
            if not ask(self, "The x axis unit is neither ms nor s; the sampling rate is computed assuming ms. "
                             "Continue?"):
                return
        dlg = dld.FilterDialog(self, fs)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        lo, hi, od, no = dlg.values()
        ok, nid = run_with_progress(self, "Filtering", self.prj.filter_data, n.id, low_cut=lo, high_cut=hi,
                                    order=od, notch=no)
        if ok:
            self.rebuild_tree(nid)
            self.view_data(nid)

    def baseline(self):
        n = self._need(True)
        if n is None:
            return
        dlg = dld.BaselineDialog(self, self.prj.times(n.id), self.prj.dataset(n.id)["unit"])
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        s, e = dlg.values()
        ok, nid = guarded(self, self.prj.baseline_correct, n.id, s, e)
        if ok:
            self.rebuild_tree(nid)
            self.view_data(nid)

    def processing_info(self):
        n = self._need()
        if n is None:
            return
        nid = self.prj.data_node_of(n.id).id
        dld.InfoDialog(self, "Preprocessing", dld.processing_info_html(self.prj, nid)).exec()

    # ---------------------------------------------------------------- design
    def add_design(self):
        """Data -> Add Design: define within and between factors; creates a design node."""
        n = self._need(True)
        if n is None:
            return
        cur = self.prj.design_node_of(n.id)
        if cur is not None:
            error(self, f"{cur.name} already applies to this node; a branch of the tree has exactly one design. "
                        "Select a node above the design to add a design in a separate branch.")
            return
        ds = self.prj.dataset(n.id)
        note = (f"Define the factors of the data of <i>{n.name}</i>. A new design node is created below it; "
                "analyses are started from the design node or from nodes below it.")
        dlg = dlx.DesignDialog(self, ds, "Add design", note=note)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        within, between, include = dlg.result()
        ok, nid = run_with_progress(self, "Generating permutations", self.prj.add_design, n.id, within=within,
                                    between=between, include=include, seed=self.prj.new_seed())
        if ok and nid:
            self.rebuild_tree(nid)
            d = self.prj.node(nid)
            facs = d.dataset["within"]
            odd = [f"{f['name']}: {f['perm_method']}" for f in facs if "not fully crossed" in f["perm_method"]]
            if odd:
                info(self, "The following factors are not fully crossed with the other within factors, so their "
                           "levels cannot be relabelled consistently; conditions are shuffled within the cells "
                           "of the other factors instead:\n\n" + "\n".join(odd))

    def show_design(self, nid=None):
        """Read-only view of the design that applies to a node."""
        n = self.prj.node(nid) if nid is not None else self._need()
        if n is None:
            return
        d = self.prj.design_node_of(n.id)
        if d is None:
            info(self, "No design applies to this node. Add one with Data \u2192 Add Design.")
            return
        note = f"Design of <i>{n.name}</i>, defined in <i>{d.name}</i> (read only)." if d.id != n.id else \
            f"<i>{d.name}</i> (read only). To change a design, add a new one (Data \u2192 Add Design)."
        dlx.DesignDialog(self, self.prj.dataset(n.id), d.name, read_only=True, note=note).exec()

    # -------------------------------------------------------------- analysis
    def options(self):
        n = self.current()
        unit, tr = "ms", None
        if n is not None:
            unit = self.prj.dataset(n.id)["unit"]
            t = self.prj.times(n.id)
            tr = (float(t[0]), float(t[-1]))
        dlg = dla.OptionsDialog(self, self.prj.options, unit, tr)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            guarded(self, self.prj.set_options, **dlg.values())

    def tct(self):
        n = self._need()
        if n is None:
            return
        if n.kind == TCT:                       # repeat on the node the TCT node belongs to
            n = self.prj.node(n.parent)
        n = self.prj.analysis_start(n.id)
        if not (n.is_data or n.kind == TOPO):
            error(self, "The TCT is computed on data nodes or on the residuals of topographic test nodes.")
            return
        dlg = dla.TCTDialog(self, self.prj, n.id)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        ok, nid = run_with_progress(self, "Topographic consistency test", self.prj.run_tct, n.id,
                                    between=dlg.between(), within=dlg.within(), seed=self.prj.new_seed(),
                                    **dlg.window_values())
        if ok and nid:
            self.rebuild_tree(nid)
            self.open_node(nid)

    def tests(self, domain):
        n = self._need()
        if n is None:
            return
        n = self.prj.analysis_start(n.id)
        dlg = dla.EffectsDialog(self, self.prj, n.id, domain)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        title = "Topographic tests" if domain == "topographic" else "GFP tests"
        ok, ids = run_with_progress(self, title, self.prj.run_tests, n.id, dlg.terms(), domain=domain,
                                    filters=dlg.filters() or None, sequential=dlg.sequential(),
                                    **dlg.window_values())
        if ok and ids:
            if dlg.display_all():
                self.rebuild_tree(ids[-1])
                for i in ids:
                    self._open_view(views.TanovaView, i, self._short(self.prj.node(i)))
            else:          # select the information node; results open on double-click
                self.rebuild_tree(self.prj.node(ids[0]).parent)

    def overall(self, nid=None):
        """Overall statistics of a test node, or of all tests of a TANOVA / GFP information node."""
        n = self.prj.node(nid) if nid is not None else self._need()
        if n is None:
            return
        if n.is_test and "overall" in n.results:
            ids = [n.id]
            ok = True
        else:
            ok, ids = guarded(self, self.prj.compute_overall_stats, n.id)
        if ok:
            self._open_view(views.OverallView, n.id, "Overall: " + self._short(n), ids, replace=True)

    # ---------------------------------------------------------- contrasts
    def contrast(self):
        n = self._need()
        if n is None:
            return
        if not (n.is_data or n.kind == TOPO):
            error(self, "Contrasts need maps; select a data node or a topographic test node.")
            return
        self._open_view(vx.ContrastView, n.id, "Contrast: " + self._short(n))

    # -------------------------------------------------------- microstates
    def _ms_maps_node(self):
        n = self._need()
        if n is None:
            return None
        try:
            return self.prj.maps_node_of(n.id)
        except RaguError as e:
            error(self, e)
            return None

    def ms_identify(self):
        n = self._need(True)
        if n is None:
            return
        dlg = dlm.IdentifyMSDialog(self, self.prj, n.id)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        if dlg.load_file():
            self.ms_load(n, dlg.load_file(), dlg.smooth.values())
            return
        v = dlg.values()
        seed = self.prj.new_seed()
        ok, nid = run_with_progress(self, "Identifying microstate maps", self.prj.identify_microstates, n.id,
                                    seed=seed, **v)
        if not ok:
            return
        ks = list(range(v["k_min"], v["k_max"] + 1))
        xval = self.prj.node(nid).results["microstates"]["xval"]
        if len(ks) > 1 or xval is not None:
            ch = dlm.ChooseKDialog(self, ks, xval)
            if ch.exec() == QtWidgets.QDialog.Accepted:
                guarded(self, self.prj.select_microstate_k, nid, ch.value())
        self.rebuild_tree(nid)
        self._open_view(vx.MicrostateView, nid, self._short(self.prj.node(nid)), replace=True)

    def ms_load(self, n, filename, smoothing):
        """Load microstate maps from a file (chosen in the Identify Microstate Maps dialog)."""
        sm, win, bes = smoothing
        ok, res = guarded(self, self.prj.load_microstate_maps, n.id, filename, smooth=sm,
                          window_ms=win, besag=bes)
        if not ok:
            return
        nid, warns = res
        if warns:
            info(self, "\n".join(warns))
        ks = [int(e["k"]) for e in self.prj.node(nid).results["microstates"]["map_sets"]]
        if len(ks) > 1:
            ch = dlm.ChooseKDialog(self, ks)
            if ch.exec() == QtWidgets.QDialog.Accepted:
                guarded(self, self.prj.select_microstate_k, nid, ch.value())
        self.rebuild_tree(nid)
        self._open_view(vx.MicrostateView, nid, self._short(self.prj.node(nid)), replace=True)

    def ms_save(self, nid=None):
        """Save the maps of a microstate maps node (called from its display)."""
        n = self.prj.maps_node_of(nid) if nid is not None else self._ms_maps_node()
        if n is None:
            return
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save microstate maps",
                                                      self.settings.value("last_dir", ""), "CSV text (*.csv)")
        if not fn:
            return
        if not fn.lower().endswith((".csv", ".txt")):
            fn += ".csv"
        ok, _ = guarded(self, self.prj.save_microstate_maps, n.id, fn)
        if ok:
            self.statusBar().showMessage(f"Saved {fn}", 5000)

    def ms_stats(self):
        n = self._ms_maps_node()
        if n is None:
            return
        dlg = dlm.MSStatsDialog(self, self.prj, n.id)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        terms, k, (ws, we), (sm, win, bes), flt = dlg.values()
        prm = n.results["microstates"]["params"]
        if (sm, win, bes) != (prm.get("smooth", False), prm.get("window_ms", 20.0), prm.get("besag", 0.5)):
            guarded(self, self.prj.set_microstate_smoothing, n.id, sm, window_ms=win, besag=bes)
        ok, ids = run_with_progress(self, "Microstate statistics", self.prj.run_microstate_stats, n.id, terms,
                                    k=k, window_start=ws, window_end=we, filters=flt or None,
                                    **dlg.ci_values())
        if ok and ids:
            if dlg.display_all():
                self.rebuild_tree(ids[-1])
                for nid in ids:
                    self._open_view(vx.MicrostateView, nid, self._short(self.prj.node(nid)))
            else:
                self.rebuild_tree(self.prj.node(ids[0]).parent)

    # ------------------------------------------------------------------ help
    def help(self):
        HelpDialog(self).show()

    def check_updates(self):
        from .updates import UpdateDialog
        UpdateDialog(self).exec()

    def about(self):
        QtWidgets.QMessageBox.about(
            self, "About Ragu2",
            f"<h3>Ragu2 {__version__}</h3><p>Randomization statistics for ERP / EEG map series.</p>"
            "<p>Python re-implementation and extension of Ragu (Koenig, Kottlow, Stein &amp; Melie-Garcia, "
            "2011, <i>Computational Intelligence and Neuroscience</i>).</p>"
            "<p>Distributed under the terms of the GNU Affero General Public License v3.</p>"
            "<p><b>Please cite:</b></p>" + references_html())
