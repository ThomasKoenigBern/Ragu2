"""Help -> Check for updates: compare the installed version with the latest version on GitHub
and install it.

The latest version is the newest GitHub *release* of the repository (its tag, e.g. 'v2.0.1');
without any release, the version in ragu2/__init__.py on the main branch is used.

Installation depends on how Ragu2 is installed:
* from a git working copy (``git clone`` + ``pip install -e .``): ``git pull --ff-only`` in the
  working copy (and ``pip install -e .`` if pyproject.toml changed);
* otherwise: ``pip install --upgrade`` from the source archive of the release / main branch.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import ssl
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__

REPO = "ThomasKoenigBern/ragu2"
BRANCH = "main"
REPO_URL = f"https://github.com/{REPO}"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RAW_INIT = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/ragu2/__init__.py"
TIMEOUT = 15


# ---------------------------------------------------------------- versions
def parse_version(v: str) -> tuple:
    """'v2.0.10' -> (2, 0, 10); non-numeric parts are ignored."""
    nums = re.findall(r"\d+", str(v).split("+")[0])
    return tuple(int(x) for x in nums) or (0,)


def is_newer(remote: str, local: str = __version__) -> bool:
    a, b = parse_version(remote), parse_version(local)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


# ---------------------------------------------------------------- network
def _contexts():
    yield ssl.create_default_context()
    # Python from python.org on macOS may have no CA certificates installed; pip brings its own
    for mod in ("certifi", "pip._vendor.certifi"):
        try:
            m = __import__(mod, fromlist=["where"])
            yield ssl.create_default_context(cafile=m.where())
        except Exception:      # noqa: BLE001 - module not available
            continue


def _get(url: str, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"Ragu2/{__version__}", "Accept": accept})
    last = None
    for ctx in _contexts():
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:
                return r.read()
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLError):
                last = e
                continue          # try the next certificate store
            raise
    raise last


def latest_release() -> dict:
    """{'version', 'ref' (tag or branch), 'url', 'notes', 'source'} of the newest version on GitHub."""
    try:
        d = json.loads(_get(API_LATEST).decode("utf-8"))
        tag = d["tag_name"]
        return {"version": tag.lstrip("vV"), "ref": tag, "url": d.get("html_url") or REPO_URL,
                "notes": d.get("body") or "", "name": d.get("name") or tag, "source": "release"}
    except urllib.error.HTTPError as e:
        api_error = e              # 404: no release published yet; 403: API rate limit
    try:
        txt = _get(RAW_INIT, "text/plain").decode("utf-8")
    except urllib.error.HTTPError:
        raise api_error if api_error.code != 404 else RuntimeError(
            f"Neither a release nor ragu2/__init__.py on the {BRANCH} branch was found in {REPO_URL}.")
    m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", txt)
    if not m:
        raise RuntimeError("No version found on GitHub.")
    return {"version": m.group(1), "ref": BRANCH, "url": REPO_URL, "notes": "", "name": m.group(1),
            "source": "branch"}


def error_text(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 403 and e.headers is not None and e.headers.get("X-RateLimit-Remaining") == "0":
            return "GitHub's limit of 60 checks per hour was reached; try again later."
        if e.code == 404:
            return f"The repository {REPO} was not found or is not public."
        return f"GitHub answered with error {e.code}."
    if isinstance(e, urllib.error.URLError):
        if isinstance(e.reason, ssl.SSLError):
            return ("The secure connection to GitHub failed (certificate check). With Python from "
                    "python.org on macOS, run 'Install Certificates.command' in the Python folder of "
                    "the Applications folder.")
        return f"GitHub could not be reached ({e.reason}). Check the internet connection."
    return str(e)


# ---------------------------------------------------------------- installation
def package_root() -> Path:
    """Folder that contains the ragu2 package (the working copy of an editable install)."""
    return Path(__file__).resolve().parents[2]


def install_mode() -> str:
    """'git' for a git working copy of the repository, else 'pip'."""
    root = package_root()
    if (root / ".git").exists() and (root / "pyproject.toml").exists() and shutil.which("git"):
        return "git"
    return "pip"


def _file_hash(p: Path) -> str:
    try:
        return hashlib.sha1(p.read_bytes()).hexdigest()
    except OSError:
        return ""


def install_steps(info: dict) -> list:
    """Commands (program, arguments, working directory) that install the version ``info``."""
    py = sys.executable
    if install_mode() == "git":
        root = str(package_root())
        return [("git", ["-C", root, "pull", "--ff-only", "origin", BRANCH], root)]
    archive = f"{REPO_URL}/archive/{info['ref']}.zip"
    return [(py, ["-m", "pip", "install", "--upgrade", archive], None)]


# ---------------------------------------------------------------- dialog
class _Fetcher(QtCore.QObject):
    done = QtCore.Signal(object, object)       # info, error

    def start(self):
        def run():
            try:
                self.done.emit(latest_release(), None)
            except Exception as e:      # noqa: BLE001 - reported in the dialog
                self.done.emit(None, e)
        threading.Thread(target=run, daemon=True).start()


class UpdateDialog(QtWidgets.QDialog):
    """Check GitHub for a newer version; install it and restart Ragu2."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Check for updates")
        self.resize(640, 460)
        self.info = None
        self.installed = False
        lay = QtWidgets.QVBoxLayout(self)
        self.status = QtWidgets.QLabel(f"Installed version: <b>{__version__}</b><br>Checking {REPO_URL} ...")
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.RichText)
        self.status.setOpenExternalLinks(True)
        lay.addWidget(self.status)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setVisible(False)
        lay.addWidget(self.text, 1)
        bb = QtWidgets.QDialogButtonBox()
        self.b_install = bb.addButton("Install update", QtWidgets.QDialogButtonBox.AcceptRole)
        self.b_page = bb.addButton("Open release page", QtWidgets.QDialogButtonBox.ActionRole)
        self.b_restart = bb.addButton("Restart Ragu2", QtWidgets.QDialogButtonBox.ActionRole)
        self.b_close = bb.addButton(QtWidgets.QDialogButtonBox.Close)
        for b in (self.b_install, self.b_page, self.b_restart):
            b.setVisible(False)
        bb.accepted.connect(self._install)
        self.b_page.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(self.info["url"])))
        self.b_restart.clicked.connect(self._restart)
        self.b_close.clicked.connect(self.reject)
        lay.addWidget(bb)
        self.proc = None
        self.steps = []
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.BusyCursor)
        self._fetcher = _Fetcher(self)
        self._fetcher.done.connect(self._checked)
        self._fetcher.start()

    def _checked(self, info, err):
        QtWidgets.QApplication.restoreOverrideCursor()
        head = f"Installed version: <b>{__version__}</b><br>"
        if err is not None:
            self.status.setText(head + "The update check failed: " + error_text(err))
            return
        self.info = info
        latest = info["version"]
        if not is_newer(latest):
            extra = " (the installed version is newer)" if is_newer(__version__, latest) else ""
            self.status.setText(head + f"Latest version on GitHub: <b>{latest}</b>.<br>Ragu2 is up to date{extra}.")
            return
        mode = install_mode()
        how = (f"The working copy <i>{package_root()}</i> will be updated with <i>git pull</i>."
               if mode == "git" else "The new version will be installed with <i>pip</i>.")
        self.status.setText(head + f"A new version is available: <b>{latest}</b> "
                            f"(<a href='{info['url']}'>{info['url']}</a>).<br>{how}<br>"
                            "Save your project before installing; Ragu2 has to be restarted afterwards.")
        if info["notes"]:
            self.text.setPlainText(f"Release notes of {info['name']}:\n\n{info['notes']}")
            self.text.setVisible(True)
        self.b_install.setVisible(True)
        self.b_page.setVisible(True)

    # ---- installation
    def _install(self):
        self.b_install.setEnabled(False)
        self.text.setVisible(True)
        self.text.setPlainText("")
        root = package_root()
        self._pyproject = _file_hash(root / "pyproject.toml")
        self.steps = install_steps(self.info)
        self._next_step()

    def _log(self, s):
        self.text.appendPlainText(s.rstrip("\n"))

    def _next_step(self):
        if not self.steps:
            self._finished(True)
            return
        prog, args, cwd = self.steps.pop(0)
        self._log("$ " + " ".join([prog] + args))
        self.proc = QtCore.QProcess(self)
        self.proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        if cwd:
            self.proc.setWorkingDirectory(cwd)
        self.proc.readyReadStandardOutput.connect(
            lambda: self._log(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")))
        self.proc.finished.connect(self._step_done)
        self.proc.errorOccurred.connect(lambda e: self._log(f"Could not run {prog}: {e}"))
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.BusyCursor)
        self.proc.start(prog, args)

    def _step_done(self, code, status):
        QtWidgets.QApplication.restoreOverrideCursor()
        if status != QtCore.QProcess.NormalExit or code != 0:
            self._finished(False)
            return
        root = package_root()
        if install_mode() == "git" and not self.steps and _file_hash(root / "pyproject.toml") != self._pyproject:
            # dependencies or package layout may have changed: reinstall the working copy
            self.steps.append((sys.executable, ["-m", "pip", "install", "-e", str(root)], str(root)))
        self._next_step()

    def _finished(self, ok):
        if ok:
            self.installed = True
            self._log("\nThe update was installed. Restart Ragu2 to use the new version.")
            self.status.setText(f"Version <b>{self.info['version']}</b> was installed. "
                                "Restart Ragu2 to use it.")
            self.b_restart.setVisible(True)
            self.b_install.setVisible(False)
        else:
            self._log("\nThe update failed (see the messages above). Nothing else was changed.")
            if install_mode() == "git":
                self._log("If git reports local changes, commit or discard them (git status) and try again.")
            self.b_install.setEnabled(True)

    def _restart(self):
        win = self.parent()
        self.accept()
        if win is not None and not win.close():     # the user cancelled (unsaved project)
            return
        QtCore.QProcess.startDetached(sys.executable, ["-m", "ragu2"])
        QtWidgets.QApplication.quit()
