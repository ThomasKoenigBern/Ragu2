"""The Ragu2 project: a tree of data and analysis nodes.

Every method that changes the project appends the Python call that
reproduces it to ``Project.log``. Running the log as a script rebuilds the
project::

    from ragu2 import Project
    from math import nan
    prj = Project()
    prj.import_data(directory='...', mask='*_cond1.txt', conditions=['cond1', 'cond2'])
    ...
"""
from __future__ import annotations

import datetime as _dt
import math
import os
from typing import Callable, Sequence

import numpy as np

from . import design as dsg
from . import fileio, io_import, microstates as msa, montage as mnt, preprocess, stats

FORMAT_VERSION = "1.0"

RAW, PROCESSED, TOPO, GFP = "raw", "processed", "topographic_test", "gfp_test"
DESIGN = "design"        # design node: factors of the data of its parent (passes the data on unchanged)
MSMAPS, MSSTATS = "microstate_maps", "microstate_stats"
TCT = "tct"
RUN = "analysis_run"     # information node of one call of the TANOVA / GFP / microstate statistics
RUN_TITLES = {"topographic": "TANOVA", "gfp": "GFP", "microstates": "Microstate statistics", "tct": "TCT"}
DATA_KINDS = (RAW, PROCESSED, DESIGN)
TEST_KINDS = (TOPO, GFP)
MS_KINDS = (MSMAPS, MSSTATS)

DEFAULT_OPTIONS = {"n_runs": 5000, "normalize": False, "threshold": 0.05,
                   "window_start": None, "window_end": None, "mean_interval": False, "seed": None}



def _ragu2_version() -> str:
    try:
        from .. import __version__
        return str(__version__)
    except ImportError:          # pragma: no cover - package imported in an unusual way
        return ""


RAGU2_VERSION = _ragu2_version()

class RaguError(Exception):
    """Error with a message meant for the user."""


class DesignLockedError(RaguError):
    pass


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _fmt(v) -> str:
    """repr() that produces valid Python for the values used in the log."""
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "float('inf')" if v > 0 else "float('-inf')"
        return repr(v)
    if isinstance(v, (np.floating,)):
        return _fmt(float(v))
    if isinstance(v, (np.integer,)):
        return repr(int(v))
    if isinstance(v, np.bool_):
        return repr(bool(v))
    if isinstance(v, np.ndarray):
        return _fmt(v.tolist())
    if isinstance(v, (list, tuple)):
        inner = ", ".join(_fmt(x) for x in v)
        if isinstance(v, tuple):
            return f"({inner}{',' if len(v) == 1 else ''})"
        return f"[{inner}]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_fmt(k)}: {_fmt(x)}" for k, x in v.items()) + "}"
    return repr(v)


class Node:
    """A node of the project tree."""

    def __init__(self, nid: str, name: str, kind: str, parent: str | None, params=None):
        self.id = nid
        self.name = name
        self.kind = kind
        self.parent = parent
        self.created = _now()
        self.version = RAGU2_VERSION          # version of Ragu2 that created the node
        self.params: dict = dict(params or {})
        self.data: np.ndarray | None = None
        self.dataset: dict | None = None
        self.results: dict = {}

    @property
    def is_data(self):
        return self.kind in DATA_KINDS

    @property
    def is_test(self):
        return self.kind in TEST_KINDS

    @property
    def is_ms(self):
        return self.kind in MS_KINDS

    @property
    def is_analysis(self):
        return self.kind not in DATA_KINDS

    def to_dict(self) -> dict:
        # a design node shares the data of its parent: they are not stored twice
        return {"id": self.id, "name": self.name, "kind": self.kind,
                "parent": self.parent or "", "created": self.created, "ragu2_version": self.version,
                "params": self.params, "data": None if self.kind == DESIGN else self.data,
                "dataset": self.dataset, "results": self.results}

    @classmethod
    def from_dict(cls, d: dict) -> "Node":
        n = cls(d["id"], d["name"], d["kind"], d.get("parent") or None, d.get("params") or {})
        n.created = d.get("created", n.created)
        n.version = str(d.get("ragu2_version") or "")
        n.data = d.get("data")
        n.dataset = d.get("dataset")
        n.results = d.get("results") or {}
        return n


class Project:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.counter = 0
        self.options = dict(DEFAULT_OPTIONS)
        self.log: list[str] = []
        self.modified = False
        self.filename: str | None = None
        self.saved_with = ""          # version of Ragu2 that saved the loaded file
        self.on_log: Callable[[str], None] | None = None
        self._depth = 0
        self._residual_cache: dict[str, np.ndarray] = {}

    # ------------------------------------------------------------------ log
    def _log(self, method: str, *args, **kwargs):
        if self._depth > 0:
            return
        parts = [_fmt(a) for a in args] + [f"{k}={_fmt(v)}" for k, v in kwargs.items()]
        line = f"prj.{method}({', '.join(parts)})"
        self.log.append(line)
        self.modified = True
        if self.on_log:
            self.on_log(line)

    def script(self) -> str:
        head = ["# Ragu2 analysis script, generated " + _now(),
                "from math import nan", "from ragu2 import Project", "", "prj = Project()"]
        return "\n".join(head + self.log) + "\n"

    # --------------------------------------------------------------- nodes
    def _new_id(self) -> str:
        self.counter += 1
        return f"N{self.counter}"

    def node(self, nid: str) -> Node:
        if isinstance(nid, Node):
            return nid
        if nid not in self.nodes:
            raise RaguError(f"No node with id {nid}")
        return self.nodes[nid]

    def children(self, nid: str | None) -> list[Node]:
        return [n for n in self.nodes.values() if n.parent == nid]

    def descendants(self, nid: str) -> list[Node]:
        out = []
        stack = [nid]
        while stack:
            cur = stack.pop()
            for c in self.children(cur):
                out.append(c)
                stack.append(c.id)
        return out

    def ancestors(self, nid: str) -> list[Node]:
        out = []
        n = self.node(nid)
        while n.parent:
            n = self.nodes[n.parent]
            out.append(n)
        return out

    def root(self, nid: str) -> Node:
        n = self.node(nid)
        while n.parent:
            n = self.nodes[n.parent]
        return n

    def design_node_of(self, nid: str) -> Node | None:
        """The design node that defines the factors of ``nid``: the node itself or its ancestor of
        kind 'design' (a branch has at most one design; None if there is none)."""
        for n in [self.node(nid)] + self.ancestors(nid):
            if n.kind == DESIGN:
                return n
        return None

    def has_design(self, nid: str) -> bool:
        return self.design_node_of(nid) is not None

    def dataset(self, nid: str) -> dict:
        """The data set of a node: subjects, conditions, time axis and montage of the imported data,
        and the factors (within, between, include) of the design node that applies to the node
        (none above a design node)."""
        root = self.root(nid)
        out = dict(root.dataset)
        d = self.design_node_of(nid)
        if d is not None:
            for key in ("within", "between", "include", "within_seed", "between_seed"):
                out[key] = d.dataset[key]
        else:
            out["within"], out["between"] = [], []
            out["include"] = np.ones(root.data.shape[0], bool)
        return out

    def _require_design(self, nid: str):
        if not self.has_design(nid):
            raise RaguError("Analyses need a design: add one with Data \u2192 Add Design (add_design) and "
                            "start the analysis from the design node or a node below it.")

    def times(self, nid: str) -> np.ndarray:
        ds = self.dataset(nid)
        T = self.root(nid).data.shape[2]
        return ds["onset"] + np.arange(T) * ds["delta_x"]

    def roots(self) -> list[Node]:
        return [n for n in self.nodes.values() if n.parent is None]

    def has_tests_below(self, nid: str) -> bool:
        return any(n.is_test for n in self.descendants(nid))

    def processing_steps(self, nid: str) -> list[dict]:
        """Processing steps from the raw data to this (data) node."""
        chain = [self.node(nid)] + self.ancestors(nid)
        steps = []
        for n in reversed(chain):
            if n.kind == PROCESSED:
                steps.append(n.params.get("step", {}))
        return steps

    def data_node_of(self, nid: str) -> Node:
        """The data node a test chain starts from."""
        n = self.node(nid)
        while not n.is_data:
            n = self.nodes[n.parent]
        return n

    def test_chain(self, nid: str) -> list[Node]:
        """Test nodes from the first test of the chain down to ``nid`` (analysis information
        nodes in between are passed through)."""
        n = self.node(nid)
        chain = []
        while n.is_test or n.kind == RUN:
            if n.is_test:
                chain.append(n)
            n = self.nodes[n.parent]
        return list(reversed(chain))

    def run_node_of(self, nid: str) -> Node | None:
        """The analysis information node a test / microstate statistics node belongs to."""
        for n in [self.node(nid)] + self.ancestors(nid):
            if n.kind == RUN:
                return n
            if n.is_data or n.kind == MSMAPS:
                return None
        return None

    def maps_node_of(self, nid: str) -> Node:
        """The microstate maps node of a maps node or of a node below it."""
        for n in [self.node(nid)] + self.ancestors(nid):
            if n.kind == MSMAPS:
                return n
        raise RaguError("Select a microstate maps node (created by identifying or loading maps).")

    def analysis_start(self, nid: str) -> Node:
        """The node an analysis started on ``nid`` actually starts from (an information node
        stands for the node it was started on)."""
        n = self.node(nid)
        while n.kind == RUN:
            n = self.node(n.parent)
        return n

    def _new_run_node(self, parent: str, analysis: str, params: dict) -> Node:
        nid = self._new_id()
        flt = params.get("filter") or []
        ftxt = params.get("filter_text") or ""
        rn = Node(nid, RUN_TITLES[analysis] + (f" [{ftxt}]" if ftxt else ""), RUN, parent,
                  dict(params, analysis=analysis, filter=flt))
        self.nodes[nid] = rn
        return rn

    # --------------------------------------------------------------- import
    def import_data(self, directory: str, mask: str, conditions: Sequence[str], transpose: bool = False,
                    average_reference: bool = True, allow_missing: bool = False, name: str | None = None,
                    progress=None) -> str:
        """Import ASCII ERP files (one file per subject and condition, as SlurpData)."""
        try:
            names, tag_idx = io_import.find_files(directory, mask, list(conditions), allow_missing)
            V = io_import.load_files(directory, names, transpose, progress)
        except io_import.ImportError_ as e:
            raise RaguError(str(e)) from e
        if average_reference:
            V = io_import.average_reference(V)
        subjects = io_import.subject_labels(names, conditions[tag_idx])
        params = {"method": "tags", "directory": directory, "mask": mask,
                  "conditions": list(conditions), "transpose": bool(transpose),
                  "average_reference": bool(average_reference), "allow_missing": bool(allow_missing)}
        nid = self._add_raw(V, subjects, list(conditions), names, params, name)
        self._log("import_data", directory=directory, mask=mask, conditions=list(conditions),
                  transpose=bool(transpose), average_reference=bool(average_reference),
                  allow_missing=bool(allow_missing), name=name)
        return nid

    def import_data_from_table(self, table_file: str, directory: str, sheet=None, transpose: bool = False,
                               average_reference: bool = True, allow_missing: bool = False,
                               name: str | None = None, progress=None) -> str:
        """Import ERP files listed in a table (Excel or CSV; header = condition names)."""
        try:
            conds, names = io_import.read_name_table(table_file, sheet)
            missing = [f for row in names for f in row if f is not None
                       and not os.path.isfile(os.path.join(directory, f))]
            if missing:
                raise io_import.ImportError_(f"File {missing[0]} (and maybe others) missing")
            if not allow_missing and any(f is None for row in names for f in row):
                raise io_import.ImportError_("The table has empty cells; allow missing data to import it.")
            V = io_import.load_files(directory, names, transpose, progress)
        except io_import.ImportError_ as e:
            raise RaguError(str(e)) from e
        if average_reference:
            V = io_import.average_reference(V)
        subjects = io_import.subject_labels(names, None)
        params = {"method": "table", "table_file": table_file, "sheet": sheet, "directory": directory,
                  "conditions": conds, "transpose": bool(transpose),
                  "average_reference": bool(average_reference), "allow_missing": bool(allow_missing)}
        nid = self._add_raw(V, subjects, conds, names, params, name)
        self._log("import_data_from_table", table_file=table_file, directory=directory, sheet=sheet,
                  transpose=bool(transpose), average_reference=bool(average_reference),
                  allow_missing=bool(allow_missing), name=name)
        return nid

    def import_array(self, data, subjects=None, conditions=None, delta_x: float = 1.0, onset: float = 0.0,
                     unit: str = "ms", name: str | None = None) -> str:
        """Create a raw data node from an array (n_subjects, n_conditions, n_timeframes, n_channels).

        Intended for scripting (the array itself is not part of the log entry).
        """
        V = np.asarray(data, dtype=float)
        if V.ndim != 4:
            raise RaguError("Data must have 4 dimensions: subjects x conditions x time frames x channels.")
        S, C = V.shape[:2]
        subjects = list(subjects) if subjects is not None else [f"S{i + 1}" for i in range(S)]
        conditions = list(conditions) if conditions is not None else [f"C{j + 1}" for j in range(C)]
        names = [[""] * C for _ in range(S)]
        nid = self._add_raw(V, subjects, conditions, names, {"method": "array"}, name)
        ds = self.nodes[nid].dataset
        ds["delta_x"], ds["onset"], ds["unit"] = float(delta_x), float(onset), unit
        self._log("import_array", "<array>", name=name)
        return nid

    def _add_raw(self, V, subjects, conditions, names, params, name) -> str:
        nid = self._new_id()
        S, C, T, E = V.shape
        node = Node(nid, name or f"Data ({S} subj., {C} cond.)", RAW, None, params)
        node.data = V
        node.dataset = {
            "subjects": [str(s) for s in subjects], "conditions": [str(c) for c in conditions],
            "filenames": [[f or "" for f in row] for row in names],
            "delta_x": 1.0, "onset": 0.0, "unit": "ms", "montage": None,
            "within": [], "between": [], "include": np.ones(S, bool),
            "within_seed": None, "between_seed": None,
        }
        self.nodes[nid] = node
        return nid

    def set_data_properties(self, node: str, sampling_interval: float, onset: float, unit: str = "ms"):
        """Define the time axis: sampling interval and latency of the first frame."""
        if not sampling_interval or sampling_interval <= 0:
            raise RaguError("The sampling interval must be positive.")
        ds = self.root(node).dataset
        ds["delta_x"], ds["onset"], ds["unit"] = float(sampling_interval), float(onset), str(unit)
        self._log("set_data_properties", self.root(node).id, sampling_interval=float(sampling_interval),
                  onset=float(onset), unit=str(unit))

    def set_montage(self, node: str, filename: str, axis_order: str = "LR-AP-SI",
                    flip: Sequence[bool] = (False, False, False)):
        """Load electrode positions (.xyz/.sxyz, Ragu .mat 'Channel', or a label list)."""
        try:
            m = mnt.load_montage(filename, axis_order, tuple(bool(f) for f in flip))
        except (ValueError, OSError) as e:
            raise RaguError(str(e)) from e
        self._apply_montage(node, m)
        self._log("set_montage", self.root(node).id, filename, axis_order=axis_order,
                  flip=[bool(f) for f in flip])

    def set_montage_from_labels(self, node: str, labels: Sequence[str]):
        """Use 10-5 system positions for the given channel labels."""
        xyz, unknown = mnt.positions_from_labels(list(labels))
        if unknown:
            raise RaguError("Unknown electrode labels: " + ", ".join(unknown[:20]))
        self._apply_montage(node, mnt.make_montage(list(labels), xyz, source="labels"))
        self._log("set_montage_from_labels", self.root(node).id, list(labels))

    def _apply_montage(self, node, m):
        E = self.root(node).data.shape[3]
        if len(m["labels"]) != E:
            raise RaguError(f"Channel number mismatch: montage has {len(m['labels'])} channels, "
                            f"the data {E}.")
        self.root(node).dataset["montage"] = m

    # ----------------------------------------------------------- processing
    def _check_processable(self, nid: str):
        n = self.node(nid)
        if not n.is_data:
            raise RaguError("Only data nodes can be processed.")
        if any(c.is_analysis for c in self.children(nid)):
            raise RaguError("This node has analysis subnodes; its data cannot be processed.")

    def sampling_rate(self, nid: str) -> float:
        ds = self.dataset(nid)
        unit = ds["unit"].strip().lower()
        if unit == "s":
            return 1.0 / ds["delta_x"]
        return 1000.0 / ds["delta_x"]

    def filter_data(self, node: str, low_cut=None, high_cut=None, order: int = 4, notch=None,
                    name: str | None = None, progress=None) -> str:
        """Zero-phase Butterworth filter (-3 dB cut-offs in Hz) and optional notch."""
        self._check_processable(node)
        if any(s.get("type") == "filter" for s in self.processing_steps(node)):
            raise RaguError("These data have already been filtered; data cannot be filtered twice.")
        if low_cut is None and high_cut is None and notch is None:
            raise RaguError("No filter specified.")
        fs = self.sampling_rate(node)
        try:
            out = preprocess.apply_filter(self.node(node).data, low_cut, high_cut, order, notch, fs, progress)
        except ValueError as e:
            raise RaguError(str(e)) from e
        desc = []
        if low_cut is not None:
            desc.append(f"{low_cut:g}")
        if high_cut is not None:
            desc.append(f"{high_cut:g}")
        label = ("Filtered " + "–".join(desc) + " Hz") if desc else "Filtered"
        if notch is not None:
            label += f", notch {notch:g} Hz"
        step = {"type": "filter", "low_cut": low_cut, "high_cut": high_cut, "order": int(order),
                "notch": notch, "sampling_rate": fs}
        nid = self._add_processed(node, out, step, name or label)
        self._log("filter_data", self.node(node).id, low_cut=low_cut, high_cut=high_cut, order=int(order),
                  notch=notch, name=name)
        return nid

    def baseline_correct(self, node: str, start: float, end: float, name: str | None = None) -> str:
        """Subtract the mean of the latency window [start, end] from every channel."""
        self._check_processable(node)
        ds = self.dataset(node)
        T = self.node(node).data.shape[2]
        f0, f1 = stats.window_frames(T, ds["delta_x"], ds["onset"], (start, end))
        out = preprocess.baseline_correct(self.node(node).data, f0, f1)
        step = {"type": "baseline", "start": float(start), "end": float(end), "frames": [f0, f1]}
        nid = self._add_processed(node, out, step,
                                  name or f"Baseline {start:g}–{end:g} {ds['unit']}")
        self._log("baseline_correct", self.node(node).id, start=float(start), end=float(end), name=name)
        return nid

    def _add_processed(self, parent, data, step, name) -> str:
        nid = self._new_id()
        n = Node(nid, name, PROCESSED, self.node(parent).id, {"step": step})
        n.data = data
        self.nodes[nid] = n
        return nid

    # --------------------------------------------------------------- design
    def _check_factor_names(self, _ds, within, between):
        names = [f["name"] for f in within] + [f["name"] for f in between]
        for n in names:
            if not str(n).strip():
                raise RaguError("Factor names must not be empty.")
        dup = {n for n in names if names.count(n) > 1}
        if dup:
            raise RaguError("Factor names must be unique: " + ", ".join(sorted(dup)))

    def add_design(self, node: str, within: Sequence[dict] = (), between: Sequence[dict] = (), include=None,
                   seed: int | None = None, name: str | None = None, progress=None) -> str:
        """Add a design to the data of ``node`` (raw or processed data without a design above it): a new design node
        below it holds the within and between subject factors; analyses are started from it or from
        nodes below it. Returns the id of the design node.

        ``within``: factors with one value per condition; ``between``: factors with one value per
        subject; each a dict with ``name``, ``type`` ('categorical' or 'continuous'), ``values``
        (nan = excluded) and optionally ``labels`` ({level: label}). ``include`` (one bool per
        subject) excludes subjects from all analyses. 10000 permutations are stored per factor;
        the seeds of within factors are seed, seed + 1, ..., those of between factors seed + 1000 + j.
        """
        n = self.node(node)
        if not n.is_data:
            raise RaguError("A design can only be added to data nodes (imported or processed data), "
                            "not to analysis nodes.")
        have = self.design_node_of(n.id)
        if have is not None:
            raise RaguError(f"{have.name} already applies to this node; a branch of the tree has exactly one "
                            "design. Add the design to a node above it to create a separate branch.")
        root = self.root(node)
        S, C = root.data.shape[:2]
        within, between = list(within or []), list(between or [])
        if not within and not between:
            raise RaguError("A design needs at least one factor.")
        self._check_factor_names(None, within, between)
        if seed is None:
            seed = self.new_seed()
        wf, bf = [], []
        for f in within:
            vals = list(f["values"])
            if len(vals) != C:
                raise RaguError(f"Factor {f['name']}: {len(vals)} values for {C} conditions.")
            wf.append(dsg.make_factor(f["name"], vals, f.get("type", dsg.CATEGORICAL), _labels(f)))
        for f in between:
            vals = list(f["values"])
            if len(vals) != S:
                raise RaguError(f"Factor {f['name']}: {len(vals)} values for {S} subjects.")
            bf.append(dsg.make_factor(f["name"], vals, f.get("type", dsg.CATEGORICAL), _labels(f)))
        inc = np.ones(S, bool) if include is None else np.asarray(include, bool)
        if inc.size != S:
            raise RaguError("include needs one entry per subject.")
        nf = len(wf) + len(bf)
        allv = [fac["values"] for fac in wf]
        for i, fac in enumerate(wf):
            fac["permutations"], fac["perm_method"] = dsg.within_permutations(allv, i, S, seed=seed + i)
            fac["seed"] = seed + i
            stats._progress(progress, (i + 1) / nf, f"Permutations for {fac['name']}")
        allv = [fac["values"] for fac in bf]
        for i, fac in enumerate(bf):
            fac["permutations"], fac["perm_method"] = dsg.between_permutations(
                allv, i, seed=seed + 1000 + i, types=[x["type"] for x in bf])
            fac["seed"] = seed + 1000 + i
            stats._progress(progress, (len(wf) + i + 1) / nf, f"Permutations for {fac['name']}")
        nid = self._new_id()
        names = [f["name"] for f in wf] + [f["name"] for f in bf]
        d = Node(nid, name or "Design (" + " \u00d7 ".join(names) + ")", DESIGN, n.id, {"seed": seed})
        d.dataset = {"within": wf, "between": bf, "include": inc, "within_seed": seed,
                     "between_seed": seed + 1000}
        d.data = self.data_node_of(n.id).data          # shared, not copied
        self.nodes[nid] = d
        kw = {"seed": seed}
        if include is not None:
            kw["include"] = [bool(x) for x in inc]
        if name:
            kw["name"] = name
        self._log("add_design", n.id, within=[_factor_spec(f) for f in wf], between=[_factor_spec(f) for f in bf],
                  **kw)
        return nid

    def set_within_design(self, *args, **kwargs):
        raise RaguError("set_within_design was replaced by add_design(node, within=..., between=...), which "
                        "creates a design node.")

    def set_between_design(self, *args, **kwargs):
        raise RaguError("set_between_design was replaced by add_design(node, within=..., between=...), which "
                        "creates a design node.")

    # -------------------------------------------------------------- options
    def set_options(self, n_runs: int | None = None, normalize: bool | None = None,
                    threshold: float | None = None, window_start="keep", window_end="keep",
                    mean_interval: bool | None = None, seed="keep"):
        """Randomization options: runs, p threshold, random seed, and the defaults of the analysis
        window, the averaging across it and the GFP normalization (each analysis can set these).

        Arguments left out keep their current value; ``window_start`` / ``window_end``
        = None means the start / end of the epoch. ``seed``: an integer used by all analyses
        that draw random numbers (permutations of a design, TCT, contrasts, microstate
        identification); None: a new random seed for every analysis (stored with its results).
        """
        if n_runs is not None:
            n_runs = int(n_runs)
            if n_runs < 2 or n_runs > dsg.N_PERMUTATIONS + 1:
                raise RaguError(f"The number of randomization runs must be between 2 and "
                                f"{dsg.N_PERMUTATIONS + 1}.")
            self.options["n_runs"] = n_runs
        if normalize is not None:
            self.options["normalize"] = bool(normalize)
        if threshold is not None:
            if not 0 < threshold < 1:
                raise RaguError("The threshold must be between 0 and 1.")
            self.options["threshold"] = float(threshold)
        if window_start != "keep":
            self.options["window_start"] = None if window_start is None else float(window_start)
        if window_end != "keep":
            self.options["window_end"] = None if window_end is None else float(window_end)
        if mean_interval is not None:
            self.options["mean_interval"] = bool(mean_interval)
        if seed != "keep":
            if seed is not None and not 0 <= int(seed) < 2 ** 31:
                raise RaguError("The seed must be an integer between 0 and 2147483647.")
            self.options["seed"] = None if seed is None else int(seed)
        o = self.options
        self._log("set_options", n_runs=o["n_runs"], normalize=o["normalize"], threshold=o["threshold"],
                  window_start=o["window_start"], window_end=o["window_end"],
                  mean_interval=o["mean_interval"], seed=o["seed"])

    def new_seed(self) -> int:
        """Seed of a new analysis: the fixed seed of the options if one is set, else a random one."""
        s = self.options.get("seed")
        if s is not None:
            return int(s)
        return int(np.random.default_rng().integers(0, 2 ** 31 - 1))

    def _window(self, window_start="options", window_end="options"):
        o = self.options
        return (o["window_start"] if window_start == "options" else window_start,
                o["window_end"] if window_end == "options" else window_end)

    def _frames(self, nid, window_start="options", window_end="options"):
        ds = self.dataset(nid)
        T = self.root(nid).data.shape[2]
        try:
            return stats.window_frames(T, ds["delta_x"], ds["onset"], self._window(window_start, window_end))
        except ValueError as e:
            raise RaguError(str(e)) from e

    def set_notes(self, node: str, text: str):
        """Free-text notes of a node (shown and edited in the display of information nodes)."""
        n = self.node(node)
        if str(text) != str(n.params.get("notes", "")):
            n.params["notes"] = str(text)
            self.modified = True

    # ------------------------------------------------------------------ TCT
    def tct_strata(self, node: str, between: Sequence[str] = (), within: Sequence[str] | None = None):
        """Groups and condition cells of a TCT stratification.

        ``between``: categorical between factors whose crossing defines the groups (none:
        all included subjects in one group). ``within``: within factors whose crossing
        defines the condition cells; the conditions of a cell are averaged in every subject
        (empty: all conditions averaged; None: every condition tested separately).
        Returns (groups, group_labels, cells, cell_labels) with lists of subject / condition
        indices.
        """
        ds = self.dataset(node)
        S, C = self.root(node).data.shape[:2]
        inc = np.asarray(ds["include"], bool)
        bf = []
        for name in between:
            f = next((f for f in ds["between"] if f["name"] == name), None)
            if f is None:
                raise RaguError(f"No between factor named {name}.")
            if f["type"] != dsg.CATEGORICAL:
                raise RaguError(f"{name} is continuous; the TCT can only be stratified by categorical "
                                "between subject factors.")
            bf.append(f)
        groups, glabels = self._strata(bf, np.flatnonzero(inc))
        if within is None:
            cells = [np.array([c]) for c in range(C)]
            clabels = list(ds["conditions"])
        else:
            wf = []
            for name in within:
                f = next((f for f in ds["within"] if f["name"] == name), None)
                if f is None:
                    raise RaguError(f"No within factor named {name}.")
                wf.append(f)
            cells, clabels = self._strata(wf, np.arange(C))
            if not wf:
                clabels = ["All conditions"]
        if not groups or not cells:
            raise RaguError("The stratification leaves no data.")
        return groups, glabels, cells, clabels

    @staticmethod
    def _strata(factors, members):
        """Crossing of the levels of ``factors`` (cells without members are dropped)."""
        out, labels = [np.asarray(members, int)], [""]
        for f in factors:
            vals = np.asarray(f["values"], float)
            nxt, nlab = [], []
            for idx, lab in zip(out, labels):
                for lv in dsg.factor_levels(f):
                    sub = idx[vals[idx] == lv]
                    if sub.size:
                        nxt.append(sub)
                        nlab.append((lab + " | " if lab else "") + f"{f['name']}={dsg.level_label(f, lv)}")
            out, labels = nxt, nlab
        return out, [l or "All" for l in labels]

    @staticmethod
    def tct_cell_data(data: np.ndarray, cells) -> np.ndarray:
        """Average the conditions of every cell in every subject: (S, n_cells, T, E)."""
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.stack([np.nanmean(data[:, np.asarray(c, int)], axis=1) for c in cells], axis=1)

    def run_tct(self, node: str, between: Sequence[str] = (), within: Sequence[str] | None = None,
                seed: int | None = None, name: str | None = None,
                progress=None, window_start="options", window_end="options",
                mean_interval: bool | None = None) -> str:
        """Topographic consistency test of every stratum; the results go to a new TCT node below
        a new information node ("TCT").

        On a data node the test uses its data; on a topographic test node it uses the
        residual after that test. See ``tct_strata`` for ``between`` and ``within``. The
        window (None = start / end of the epoch) and the averaging across it default to the
        options. Returns the id of the TCT node.
        """
        n = self.analysis_start(node)
        if not (n.is_data or n.kind == TOPO):
            raise RaguError("The TCT is computed on data nodes or on the residuals of topographic test nodes.")
        between = list(between or [])
        within = None if within is None else list(within)
        groups, glabels, cells, clabels = self.tct_strata(n.id, between, within)
        data = self.tct_cell_data(self.residual(n.id), cells)
        if seed is None:
            seed = self.new_seed()
        ws, we = self._window(window_start, window_end)
        f0, f1 = self._frames(n.id, ws, we)
        o = self.options
        mean_interval = o["mean_interval"] if mean_interval is None else bool(mean_interval)
        res = stats.tct(data, groups, o["n_runs"], f0, f1, mean_interval, o["threshold"],
                        seed, progress)
        times = self.times(n.id)
        res.update({"group_labels": glabels, "group_by": " \u00d7 ".join(between), "seed": seed,
                    "n_runs": o["n_runs"], "threshold": o["threshold"],
                    "mean_interval": mean_interval,
                    "group_members": [g.astype(np.int64) for g in groups],
                    "cell_labels": clabels, "cell_members": [c.astype(np.int64) for c in cells],
                    "between": between, "within": within if within is not None else "conditions"})
        run = self._new_run_node(n.id, "tct", {
            "between": between, "within": within if within is not None else "conditions",
            "strata": tct_strata_label(between, within), "n_runs": o["n_runs"], "threshold": o["threshold"],
            "mean_interval": mean_interval, "window": [float(times[f0]), float(times[f1])],
            "frames": [f0, f1], "seed": seed, "start": n.id, "start_name": n.name,
            "groups": glabels, "cells": clabels})
        nid = self._new_id()
        tn = Node(nid, name or tct_strata_label(between, within), TCT, run.id,
                  {"between": between, "within": within if within is not None else "conditions",
                   "seed": seed})
        tn.results = res
        self.nodes[nid] = tn
        kw = {} if (ws, we) == self._window() else {"window_start": ws, "window_end": we}
        if mean_interval != o["mean_interval"]:
            kw["mean_interval"] = mean_interval
        self._log("run_tct", n.id, between=between, within=within, seed=seed, name=name, **kw)
        return nid

    # ---------------------------------------------------------------- tests
    def _test_input(self, nid: str) -> np.ndarray:
        """Input data of the test ``nid`` (its parent's data / residual)."""
        n = self.node(nid)
        parent = self.analysis_start(n.parent)
        if parent.is_data:
            return self._chain_root_data(parent.id, n.kind, n.params.get("normalize", False))
        return self.residual(parent.id)

    def _chain_root_data(self, data_nid, kind, normalize) -> np.ndarray:
        X = self.node(data_nid).data
        if kind == GFP:
            return stats.gfp(X)
        return stats.normalize_maps(X) if normalize else X

    def conditional_maps(self, nid: str):
        """Conditional mean maps of the cells of a test node, computed on the data of the
        data node the test chain starts from (not normalized; GFP for GFP tests).
        Returns (maps (n_maps, T, E), grand mean (T, E)) for the test's analysis window."""
        n = self.node(nid)
        if not n.is_test:
            raise RaguError("Conditional maps are available for test nodes.")
        X = self.data_node_of(nid).data
        if n.kind == GFP:
            X = stats.gfp(X)
        st = self._setup_for(nid, X, need_perms=False)
        f0, f1 = n.params["frames"]
        return stats.conditional_maps(X, st, f0, f1, bool(n.params.get("mean_interval")))

    def test_input(self, nid: str) -> np.ndarray:
        """Data a test node was computed on: the residual of the previous test, or, for the
        first test of a chain, the data of the data node (normalized / converted to GFP as tested)."""
        n = self.node(nid)
        if n.is_data:
            return n.data
        if n.is_ms:
            return self.data_node_of(nid).data
        if n.kind in (TCT, RUN):
            return self.residual(n.parent)
        return self._test_input(nid)

    def residual(self, nid: str) -> np.ndarray:
        """Data of a node: data nodes -> their data, test nodes -> residual after the test."""
        n = self.node(nid)
        if n.is_data:
            return n.data
        if n.is_ms:
            return self.data_node_of(nid).data
        if n.kind in (TCT, RUN):
            return self.residual(n.parent)
        if nid in self._residual_cache:
            return self._residual_cache[nid]
        Y = self._test_input(nid)
        st = self._setup_for(nid, Y, need_perms=False)
        R = Y - stats.term_fitted(Y, st)
        if len(self._residual_cache) > 8:
            self._residual_cache.pop(next(iter(self._residual_cache)))
        self._residual_cache[nid] = R
        return R

    def _setup_for(self, nid, Y, need_perms=True):
        n = self.node(nid)
        ds = self.dataset(nid)
        try:
            return stats.setup_term(n.params["term"], ds["within"], ds["between"], ds["include"], Y,
                                    need_perms, filters=n.params.get("filter"))
        except ValueError as e:
            raise RaguError(str(e)) from e

    def tests_done_above(self, nid: str, term: Sequence[str], domain: str, filters=None) -> list[Node]:
        """Test nodes on the path to ``nid`` (inclusive) that tested the same term (on the same
        filtered data, see ``node_filter``)."""
        kind = TOPO if domain == "topographic" else GFP
        chain = [self.node(nid)] + self.ancestors(nid)
        tset = set(term)
        flt = dsg.combine_filters(self.node_filter(nid), filters)
        return [n for n in chain if n.kind == kind and set(n.params.get("term", [])) == tset
                and dsg.normalize_filters(n.params.get("filter")) == flt]

    def node_filter(self, nid: str) -> list:
        """Filter (levels of unmodelled factors the analysis is restricted to) of a test node;
        empty for data nodes. Tests started from a test node inherit its filter."""
        n = self.node(nid)
        return dsg.normalize_filters(n.params.get("filter")) if (n.is_test or n.kind == RUN) else []

    def filterable_factors(self, nid: str) -> list[dict]:
        """Categorical factors (within and between) whose levels can be used as filters,
        as dicts with "name", "side" ('within' / 'between') and "levels" [(value, label)]."""
        ds = self.dataset(nid)
        out = []
        for side in ("within", "between"):
            for f in ds[side]:
                if f["type"] != dsg.CATEGORICAL:
                    continue
                out.append({"name": f["name"], "side": side,
                            "levels": [(float(v), dsg.level_label(f, v)) for v in dsg.factor_levels(f)]})
        return out

    def filter_description(self, nid: str, filters) -> str:
        ds = self.dataset(nid)
        return dsg.filter_label(filters, list(ds["within"]) + list(ds["between"]))

    def _check_filters(self, nid: str, terms, filters) -> list:
        """Validated filters (as list) for an analysis of ``terms`` on node ``nid``."""
        flt = dsg.normalize_filters(filters)
        ds = self.dataset(nid)
        names = {f["name"] for f in ds["within"]} | {f["name"] for f in ds["between"]}
        for f in flt:
            if f["factor"] not in names:
                raise RaguError(f"Filter on unknown factor {f['factor']}.")
            if not f["levels"]:
                raise RaguError(f"The filter on {f['factor']} keeps no level.")
            fac = next(x for x in list(ds["within"]) + list(ds["between"]) if x["name"] == f["factor"])
            if fac["type"] != dsg.CATEGORICAL:
                raise RaguError(f"{f['factor']} is continuous and cannot be filtered.")
            known = set(float(v) for v in dsg.factor_levels(fac))
            if not set(f["levels"]) <= known:
                raise RaguError(f"The filter on {f['factor']} names levels that do not exist.")
            for t in terms:
                if f["factor"] in t and len(f["levels"]) < 2:
                    raise RaguError(f"{f['factor']} is part of the effect {dsg.term_label(t)}; its filter "
                                    "must keep at least two levels.")
        S, C = self.root(nid).data.shape[:2]
        cm, sm = dsg.filter_masks(ds["within"], ds["between"], flt, S, C)
        if not cm.any():
            raise RaguError("The filter excludes all conditions.")
        if (sm & np.asarray(ds["include"], bool)).sum() < 2:
            raise RaguError("The filter leaves fewer than two subjects.")
        return flt

    def available_terms(self, nid: str) -> list[tuple]:
        ds = self.dataset(nid)
        return dsg.all_terms([f["name"] for f in ds["within"]], [f["name"] for f in ds["between"]])

    def run_tests(self, node: str, terms: Sequence[Sequence[str]], domain: str = "topographic",
                  progress=None, filters=None, sequential: bool = True, window_start="options",
                  window_end="options", normalize: bool | None = None,
                  mean_interval: bool | None = None) -> list[str]:
        """Run tests of several effects; every effect gets its own node.

        ``domain``: 'topographic' (TANOVA) or 'gfp'. ``sequential``: each test runs on the
        residual of the previous one (the nodes form a chain); otherwise all tests run on
        the data / residual of ``node`` (sibling nodes). ``filters``: restrict the tests to
        levels of factors (factors of an effect must keep at least two levels), as {factor: [level values]}
        or [{"factor": name, "levels": [...]}]; tests started from a filtered test node
        keep its filter. ``window_start`` / ``window_end`` (None = start / end of the epoch),
        ``mean_interval`` (average across the window) and ``normalize`` (topographic tests:
        maps scaled to GFP = 1) default to the options; tests started from a test node keep
        its normalization. Returns the new node ids.
        """
        if domain not in ("topographic", "gfp"):
            raise RaguError("domain must be 'topographic' or 'gfp'.")
        kind = TOPO if domain == "topographic" else GFP
        start = self.analysis_start(node)
        if start.kind == MSMAPS or start.kind == MSSTATS or start.kind == TCT:
            raise RaguError("Tests start from a data node or a test node.")
        if start.is_test and start.kind != kind:
            raise RaguError("Topographic and GFP tests cannot be mixed in one sequence.")
        if not terms:
            raise RaguError("No test selected.")
        terms = [tuple(t) for t in terms]
        flt = dsg.combine_filters(self.node_filter(start.id), self._check_filters(start.id, terms, filters))
        if flt:
            self._check_filters(start.id, terms, flt)
        ftxt = self.filter_description(start.id, flt)
        ds = self.dataset(node)
        o = self.options
        ws, we = self._window(window_start, window_end)
        f0, f1 = self._frames(start.id, ws, we)
        mean_interval = o["mean_interval"] if mean_interval is None else bool(mean_interval)
        if start.is_test:
            normalize = start.params.get("normalize", False)
        else:
            normalize = (bool(o["normalize"]) if normalize is None else bool(normalize)) if kind == TOPO else False
        times = self.times(node)
        created = []
        run = self._new_run_node(start.id, domain, {
            "terms": [list(t) for t in terms], "filter": flt, "filter_text": ftxt,
            "sequential": bool(sequential), "n_runs": o["n_runs"], "threshold": o["threshold"],
            "normalize": normalize, "mean_interval": mean_interval,
            "window": [float(times[f0]), float(times[f1])], "frames": [f0, f1],
            "start": start.id, "start_name": start.name})
        parent = run.id
        self._depth += 1
        try:
            for i, term in enumerate(terms):
                term = tuple(term)
                nid = self._new_id()
                label = dsg.term_label(term)
                tn = Node(nid, label, kind, parent, {
                    "filter": flt, "sequential": bool(sequential),
                    "term": list(term), "domain": domain, "n_runs": o["n_runs"],
                    "threshold": o["threshold"], "normalize": normalize,
                    "mean_interval": mean_interval,
                    "window": [float(times[f0]), float(times[f1])], "frames": [f0, f1],
                    "time": times[f0:f1 + 1].copy()})
                self.nodes[nid] = tn
                try:
                    Y = self._test_input(nid)
                    st = self._setup_for(nid, Y)

                    def prog(frac, msg, i=i):
                        if progress is None:
                            return True
                        return progress((i + frac) / len(terms),
                                        f"Test {i + 1}/{len(terms)} ({dsg.term_label(term)}): {msg}")
                    try:
                        res = stats.run_term_test(Y, st, o["n_runs"], f0, f1, mean_interval, prog)
                    except ValueError as e:
                        raise RaguError(str(e)) from e
                except BaseException:
                    del self.nodes[nid]
                    if not created:
                        del self.nodes[run.id]
                    raise
                tn.results.update(res)
                if mean_interval:
                    tn.params["time"] = np.array([0.5 * (times[f0] + times[f1])])
                created.append(nid)
                if sequential:
                    parent = nid
        finally:
            self._depth -= 1
        kw = {}
        if flt:
            kw["filters"] = {f["factor"]: f["levels"] for f in flt}
        if not sequential:
            kw["sequential"] = False
        if (ws, we) != self._window():
            kw.update(window_start=ws, window_end=we)
        if mean_interval != o["mean_interval"]:
            kw["mean_interval"] = mean_interval
        if kind == TOPO and not start.is_test and normalize != bool(o["normalize"]):
            kw["normalize"] = normalize
        self._log("run_tests", start.id, [list(t) for t in terms], domain=domain, **kw)
        return created

    def run_topographic_tests(self, node: str, terms, progress=None, filters=None,
                              sequential: bool = True) -> list[str]:
        return self.run_tests(node, terms, "topographic", progress, filters, sequential)

    def run_gfp_tests(self, node: str, terms, progress=None, filters=None, sequential: bool = True) -> list[str]:
        return self.run_tests(node, terms, "gfp", progress, filters, sequential)

    # -------------------------------------------------------- overall stats
    def compute_overall_stats(self, node: str) -> list[str]:
        """Overall tests (global effect, count, AUC, duration) for a test node,
        or for all test nodes below a data node."""
        n = self.node(node)
        targets = [n] if n.is_test else [d for d in self.descendants(node) if d.is_test]
        if not targets:
            raise RaguError("No test results found.")
        for t in targets:
            t.results["overall"] = stats.overall_stats(np.asarray(t.results["es_dist"], float),
                                                       t.params["threshold"])
        self._log("compute_overall_stats", n.id)
        return [t.id for t in targets]

    def explained_variance(self, nid: str) -> dict:
        """Type II / III explained variance of all tests on the path to ``nid``."""
        chain = self.test_chain(nid)
        if not chain:
            raise RaguError("Explained variance is available for test nodes.")
        first = chain[0]
        Y0 = self._test_input(first.id)
        setups = [self._setup_for(t.id, Y0, need_perms=False) for t in chain]
        last = chain[-1]
        f0, f1 = last.params["frames"]
        Yw = Y0[:, :, f0:f1 + 1, :]
        if last.params.get("mean_interval"):
            Yw = Yw.mean(axis=2, keepdims=True)
        keep = None
        flt = self.node_filter(last.id)
        if flt:      # variance of the filtered data only
            ds = self.dataset(last.id)
            cm, sm = dsg.filter_masks(ds["within"], ds["between"], flt, *Y0.shape[:2])
            keep = sm[:, None] & cm[None, :]
        res = stats.explained_variance(Yw, setups, 0, Yw.shape[2] - 1, keep=keep)
        res["terms"] = [dsg.term_label(t.params["term"]) for t in chain]
        res["time"] = np.asarray(last.params["time"], float)
        tot = np.where(res["ss_total"] > 0, res["ss_total"], np.nan)
        seq, seq_ss = [], []
        for t in chain:
            ss = np.asarray(t.results["ss"], float)
            ok = ss.shape == tot.shape
            seq.append(ss / tot if ok else np.full(tot.shape, np.nan))
            seq_ss.append(ss if ok else np.full(tot.shape, np.nan))
        res["sequential"] = np.array(seq)
        res["ss_sequential"] = np.array(seq_ss)
        return res

    # --------------------------------------------------------- contrasts
    def compute_contrast(self, node: str, pos: dict, neg: dict, start=None, end=None, normalize=None,
                         group_by: str | None = None, n_runs: int | None = None, seed: int | None = None,
                         log: bool = True) -> dict:
        """t-maps and a simple TANOVA for a contrast (Ragu's t-mapper).

        ``pos`` / ``neg``: dicts with ``conditions`` (condition names), optional ``groups``
        (levels of the between factor ``group_by``; all included subjects if omitted) and
        optional ``baseline`` (condition names subtracted). The data are averaged over the
        latency window [start, end]. Same subjects on both sides: paired test of the
        difference (TANOVA by sign flipping); otherwise unpaired (TANOVA by shuffling
        subjects between the sides).
        """
        n = self.node(node)
        self._require_design(n.id)
        if n.kind == GFP:
            raise RaguError("Contrasts need maps; GFP test nodes are not supported.")
        X = self.residual(n.id)
        ds = self.dataset(node)
        times = self.times(node)
        o = self.options
        normalize = o["normalize"] if normalize is None else bool(normalize)
        n_runs = o["n_runs"] if n_runs is None else int(n_runs)
        if seed is None:
            seed = self.new_seed()
        try:
            res = stats.contrast(X, ds, times, pos, neg, start, end, normalize, group_by, n_runs, seed)
        except ValueError as e:
            raise RaguError(str(e)) from e
        if n.is_test:
            res.update(self.contrast_removed(n.id, res["weights"]))
            if res["remaining"] < 1e-6:
                raise RaguError("This contrast has been removed by the preceding tests ("
                                + ", ".join(res["residual_of"]) + "): it lies entirely within the effects they "
                                "took out of the data, so it is zero in the residual. Compute it on the design "
                                "node or on a test node before these effects were removed.")
        if log:
            self._log("compute_contrast", n.id, pos=pos, neg=neg, start=start, end=end, normalize=normalize,
                      group_by=group_by, n_runs=n_runs, seed=seed)
        return res

    def contrast_removed(self, nid: str, weights) -> dict:
        """How much of a contrast survives the tests of the chain ending at the test node ``nid``.

        A contrast is a weighted sum of the observations (subjects x conditions). Its value on the
        residual is the weighted sum of the residual, i.e. the contrast applied to the data after
        projecting its weights through the removed effect spaces (in reverse order). Returns
        {"residual_of": names of the tests, "remaining": norm of the projected weights / norm of the
        weights (0: removed completely, 1: untouched by the removed effects)}."""
        chain = self.test_chain(nid)
        w = np.asarray(weights, float)
        if not chain or not np.any(w):
            return {"residual_of": [], "remaining": 1.0}
        Y0 = self._test_input(chain[0].id)
        v = w[:, :, None].copy()
        for t in reversed(chain):
            st = self._setup_for(t.id, Y0, need_perms=False)
            v = v - stats.term_fitted(v, st)
        return {"residual_of": [t.name for t in chain],
                "remaining": float(np.linalg.norm(v) / np.linalg.norm(w))}

    # -------------------------------------------------------- microstates
    def _ms(self, node):
        """Microstate maps node of ``node`` (a maps node or a statistics node below it)."""
        n = self.maps_node_of(node)
        return n, n.results["microstates"]

    def _ms_b(self, node, window_ms):
        dt = self.dataset(node)["delta_x"]
        return max(1, int(round(float(window_ms) / (2 * dt))))

    def _new_ms_node(self, data_node, name, params, ms):
        d = self.node(data_node)
        if not d.is_data:
            raise RaguError("Microstate maps are computed on data nodes.")
        nid = self._new_id()
        n = Node(nid, name, MSMAPS, d.id, params)
        n.results["microstates"] = ms
        self.nodes[nid] = n
        return nid

    def microstate_maps(self, node: str, k: int | None = None) -> np.ndarray:
        n = self.node(node)
        if n.kind == MSSTATS and k is None:
            return np.asarray(ms_tests(n)[0]["maps"], float)
        n, ms = self._ms(node)
        k = ms["selected_k"] if k is None else int(k)
        for e in ms["map_sets"]:
            if int(e["k"]) == k:
                return np.asarray(e["maps"], float)
        raise RaguError(f"No set of {k} microstate maps available.")

    def identify_microstates(self, node: str, term=(), k_min: int = 3, k_max: int = 8,
                             algorithm: str = "kmeans", restarts: int = 20, smooth: bool = False,
                             window_ms: float = 20.0, besag: float = 0.5, cross_validation: bool = False,
                             xval_runs: int = 50, n_training: int | None = None, seed: int | None = None,
                             name: str | None = None, window_start="options", window_end="options",
                             progress=None) -> str:
        """Identify microstate maps for k = k_min..k_max from the grand means of the cells of
        ``term`` (a factor combination; empty = grand mean across all data), using only the
        time frames of the window [window_start, window_end] (default: the analysis window of
        the options; None = start / end of the epoch); optionally cross-validates the number of maps (Ragu). The maps are
        stored in a new child node of the data node; returns its id."""
        n = self.node(node)
        self._require_design(n.id)
        if not n.is_data:
            raise RaguError("Microstate maps are computed on data nodes.")
        ds = self.dataset(node)
        if not 1 <= int(k_min) <= int(k_max):
            raise RaguError("Invalid range of k.")
        if algorithm not in ("kmeans", "aahc"):
            raise RaguError("algorithm must be 'kmeans' or 'aahc'.")
        if seed is None:
            seed = self.new_seed()
        o = self.options
        ws = o["window_start"] if window_start == "options" else window_start
        we = o["window_end"] if window_end == "options" else window_end
        try:
            f0, f1 = stats.window_frames(n.data.shape[2], ds["delta_x"], ds["onset"], (ws, we))
        except ValueError as e:
            raise RaguError(str(e)) from e
        ks = list(range(int(k_min), int(k_max) + 1))
        b = self._ms_b(node, window_ms)
        steps = 2 if cross_validation else 1

        def prog(frac, msg, part):
            return True if progress is None else progress((part + frac) / steps, msg)
        try:
            maps, _, _ = msa.identify(n.data, term, ds["within"], ds["between"], ds["include"], ks, f0, f1,
                                      algorithm, restarts, seed, lambda f, m: prog(f, m, 0))
            xval = None
            if cross_validation:
                nt = int(n_training) if n_training else int(np.sum(ds["include"]) // 2)
                xval = msa.cross_validate(n.data, term, ds["within"], ds["between"], ds["include"], ks, f0,
                                          f1, nt, int(xval_runs), algorithm, max(1, restarts // 2), smooth, b,
                                          besag, seed + 1, lambda f, m: prog(f, m, 1))
                xval["n_training"] = nt
        except ValueError as e:
            raise RaguError(str(e)) from e
        mont = ds.get("montage")
        labels = list(mont["labels"]) if mont else [f"E{i + 1}" for i in range(n.data.shape[3])]
        times = self.times(node)
        params = {"term": list(term), "k_min": int(k_min), "k_max": int(k_max), "algorithm": algorithm,
                  "restarts": int(restarts), "smooth": bool(smooth), "window_ms": float(window_ms),
                  "b_frames": b, "besag": float(besag), "frames": [f0, f1],
                  "window": [float(times[f0]), float(times[f1])], "seed": seed, "source": "identified"}
        ms = {"map_sets": [{"k": k, "maps": maps[k]} for k in ks], "labels": labels, "params": params,
              "xval": xval, "selected_k": int(k_min)}
        label = name or (f"Microstate maps: {dsg.term_label(term) or 'all data'}, k = {k_min}"
                         + (f"\u2013{k_max}" if k_max != k_min else ""))
        nid = self._new_ms_node(n.id, label, params, ms)
        self._log("identify_microstates", n.id, term=list(term), k_min=int(k_min), k_max=int(k_max),
                  algorithm=algorithm, restarts=int(restarts), smooth=bool(smooth), window_ms=float(window_ms),
                  besag=float(besag), cross_validation=bool(cross_validation), xval_runs=int(xval_runs),
                  n_training=n_training, seed=seed, name=name, window_start=ws, window_end=we)
        return nid

    def select_microstate_k(self, node: str, k: int):
        """Choose the number of maps used by default (maps node)."""
        n, ms = self._ms(node)
        self.microstate_maps(n.id, k)
        ms["selected_k"] = int(k)
        self._log("select_microstate_k", n.id, int(k))

    def set_microstate_smoothing(self, node: str, smooth: bool, window_ms: float = 20.0, besag: float = 0.5):
        n, ms = self._ms(node)
        ms["params"].update({"smooth": bool(smooth), "window_ms": float(window_ms),
                             "b_frames": self._ms_b(node, window_ms), "besag": float(besag)})
        self._log("set_microstate_smoothing", n.id, bool(smooth), window_ms=float(window_ms), besag=float(besag))

    def save_microstate_maps(self, node: str, filename: str):
        """Write all map sets (all k) of a maps node with channel labels to a CSV text file."""
        n, ms = self._ms(node)
        msa.save_maps_text(filename, {int(e["k"]): e["maps"] for e in ms["map_sets"]}, ms["labels"])
        self._log("save_microstate_maps", n.id, filename)

    def load_microstate_maps(self, node: str, filename: str, smooth: bool = False, window_ms: float = 20.0,
                             besag: float = 0.5, name: str | None = None):
        """Read maps (one or several k) from a text file into a new maps node below the data node.

        Channel labels are checked against the montage (maps are reordered if the labels come
        in another order). Returns (node id, list of warnings)."""
        n = self.node(node)
        self._require_design(n.id)
        if not n.is_data:
            raise RaguError("Microstate maps are loaded for data nodes.")
        ds = self.dataset(node)
        E = n.data.shape[3]
        try:
            sets, labels = msa.load_maps_text(filename)
        except (ValueError, OSError) as e:
            raise RaguError(f"Cannot read the maps: {e}") from e
        warnings = []
        mont = ds.get("montage")
        data_labels = list(mont["labels"]) if mont else None
        if labels is not None and data_labels is not None:
            low_f = [l.lower() for l in labels]
            low_d = [l.lower() for l in data_labels]
            if low_f != low_d:
                if sorted(low_f) == sorted(low_d) and len(set(low_d)) == len(low_d):
                    order = [low_f.index(l) for l in low_d]
                    sets = {k: M[:, order] for k, M in sets.items()}
                    warnings.append("The channels of the file were reordered to match the data.")
                else:
                    missing = sorted(set(low_d) - set(low_f))
                    extra = sorted(set(low_f) - set(low_d))
                    raise RaguError("The channel labels of the maps do not match the montage of the data."
                                    + (f" Missing: {', '.join(missing[:10])}." if missing else "")
                                    + (f" Unknown: {', '.join(extra[:10])}." if extra else ""))
        else:
            if labels is None:
                warnings.append("The file has no channel labels; the channel order could not be checked.")
            else:
                warnings.append("The data have no montage; the channel labels could not be checked.")
        if any(M.shape[1] != E for M in sets.values()):
            raise RaguError(f"The maps have {next(iter(sets.values())).shape[1]} channels, the data {E}.")
        ks = sorted(sets)
        f0, f1 = self._frames(node)
        times = self.times(node)
        params = {"term": [], "smooth": bool(smooth), "window_ms": float(window_ms),
                  "b_frames": self._ms_b(node, window_ms), "besag": float(besag), "frames": [f0, f1],
                  "window": [float(times[f0]), float(times[f1])], "source": filename}
        ms = {"map_sets": [{"k": int(k), "maps": sets[k]} for k in ks],
              "labels": data_labels or labels or [f"E{i + 1}" for i in range(E)], "params": params,
              "xval": None, "selected_k": int(ks[0])}
        label = name or ("Microstate maps (loaded): " + os.path.basename(filename))
        nid = self._new_ms_node(n.id, label, params, ms)
        self._log("load_microstate_maps", n.id, filename, smooth=bool(smooth), window_ms=float(window_ms),
                  besag=float(besag), name=name)
        return nid, warnings

    def run_microstate_stats(self, node: str, terms, k: int | None = None, window_start="options",
                             window_end="options", progress=None, filters=None, ci_samples: int = 0,
                             ci_level: float = 0.95, ci_seed: int | None = None) -> list[str]:
        """Randomization statistics of microstate features for one or several effects.

        ``node``: a microstate maps node. ``terms``: list of factor combinations. The window
        defaults to the analysis window of the options (None = start / end of the epoch).
        ``filters``: restrict the statistics to levels of factors (factors of an effect keep at least two
        levels, see ``run_tests``). ``ci_samples`` > 0: bootstrap confidence intervals (level
        ``ci_level``) of the features of every cell from that many bootstrap samples (see
        microstates.bootstrap_ci; ``ci_seed`` defaults to the seed of the options). Every effect gets its
        own node, in a cascade below an information node; returns their ids."""
        n, ms = self._ms(node)
        ds = self.dataset(n.id)
        data = self.data_node_of(n.id).data
        if terms and isinstance(terms[0], str):
            terms = [terms]
        if not terms:
            raise RaguError("No effect selected.")
        terms = [list(t) for t in terms]
        flt = self._check_filters(n.id, terms, filters)
        ftxt = self.filter_description(n.id, flt)
        k = ms["selected_k"] if k is None else int(k)
        maps = self.microstate_maps(n.id, k)
        prm = ms["params"]
        o = self.options
        ws = o["window_start"] if window_start == "options" else window_start
        we = o["window_end"] if window_end == "options" else window_end
        T = data.shape[2]
        try:
            f0, f1 = stats.window_frames(T, ds["delta_x"], ds["onset"], (ws, we))
        except ValueError as e:
            raise RaguError(str(e)) from e
        times = self.times(n.id)
        tests = []
        ci_samples = int(ci_samples or 0)
        if ci_samples:
            if not 0.5 <= float(ci_level) < 1:
                raise RaguError("The confidence level must be between 0.5 and 1 (e.g. 0.95).")
            ci_seed = self.new_seed() if ci_seed is None else int(ci_seed)
        share = 0.5 if ci_samples else 1.0      # part of the progress bar used by the randomization
        for i, term in enumerate(terms):
            def prog(frac, msg, i=i, term=term):
                return True if progress is None else progress((i + share * frac) / len(terms),
                                                              f"{dsg.term_label(term)}: {msg}")
            try:
                res = msa.run_stats(data, list(term), ds["within"], ds["between"], ds["include"], maps, f0,
                                    f1, times, o["n_runs"], prm.get("smooth", False), prm.get("b_frames", 3),
                                    prm.get("besag", 0.5), prog, filters=flt)
            except ValueError as e:
                raise RaguError(f"{dsg.term_label(term)}: {e}") from e
            res.update({"term": list(term), "k": k, "maps": maps, "n_runs": o["n_runs"], "filter": flt,
                        "threshold": o["threshold"], "frames": [f0, f1],
                        "window": [float(times[f0]), float(times[f1])], "smooth": prm.get("smooth", False),
                        "b_frames": prm.get("b_frames", 3), "besag": prm.get("besag", 0.5)})
            if ci_samples:
                def prog_ci(frac, msg, i=i, term=term):
                    return True if progress is None else progress(
                        (i + share + (1 - share) * frac) / len(terms), f"{dsg.term_label(term)}: {msg}")
                try:
                    res["ci"] = msa.bootstrap_ci(data, list(term), ds["within"], ds["between"], ds["include"],
                                                 maps, f0, f1, times, ci_samples, float(ci_level),
                                                 prm.get("smooth", False), prm.get("b_frames", 3),
                                                 prm.get("besag", 0.5), ci_seed + i, flt, prog_ci)
                except ValueError as e:
                    raise RaguError(f"{dsg.term_label(term)}: {e}") from e
            tests.append(res)
        created = []
        run = self._new_run_node(n.id, "microstates", {
            "terms": [list(t) for t in terms], "filter": flt, "filter_text": ftxt, "sequential": True,
            "n_runs": o["n_runs"], "threshold": o["threshold"], "k": k,
            "window": [float(times[f0]), float(times[f1])], "frames": [f0, f1],
            "smooth": prm.get("smooth", False), "b_frames": prm.get("b_frames", 3),
            "besag": prm.get("besag", 0.5), "window_ms": prm.get("window_ms", 20.0),
            "ci_samples": ci_samples, "ci_level": float(ci_level) if ci_samples else None,
            "ci_seed": ci_seed if ci_samples else None,
            "start": n.id, "start_name": n.name})
        parent = run.id
        for term, res in zip(terms, tests):     # a cascade in the order of the effects
            nid = self._new_id()
            sn = Node(nid, dsg.term_label(term), MSSTATS, parent,
                      {"terms": [list(term)], "k": k, "n_runs": o["n_runs"], "filter": flt,
                       "window": [float(times[f0]), float(times[f1])], "frames": [f0, f1]})
            sn.results = {"tests": [res], "maps": maps, "k": k}
            self.nodes[nid] = sn
            created.append(nid)
            parent = nid
        kw = {"filters": {f["factor"]: f["levels"] for f in flt}} if flt else {}
        if ci_samples:
            kw.update(ci_samples=ci_samples, ci_level=float(ci_level), ci_seed=ci_seed)
        self._log("run_microstate_stats", n.id, terms, k=k, window_start=ws, window_end=we, **kw)
        return created

    # ------------------------------------------------------------- editing
    def rename_node(self, node: str, name: str):
        self.node(node).name = str(name)
        self._log("rename_node", self.node(node).id, str(name))

    def delete_node(self, node: str):
        """Delete a node and everything below it."""
        nid = self.node(node).id
        self._delete(nid)
        self._log("delete_node", nid)

    def _delete(self, nid):
        for d in self.descendants(nid):
            self.nodes.pop(d.id, None)
            self._residual_cache.pop(d.id, None)
        self.nodes.pop(nid, None)
        self._residual_cache.pop(nid, None)

    # ----------------------------------------------------------- file i/o
    def _link_design_data(self):
        """Design nodes share the data of their parent (not stored in the file)."""
        for n in sorted((n for n in self.nodes.values() if n.kind == DESIGN), key=lambda n: len(self.ancestors(n.id))):
            n.data = self.data_node_of(n.parent).data

    def save(self, filename: str):
        payload = {"format": "Ragu2", "version": FORMAT_VERSION, "ragu2_version": RAGU2_VERSION, "saved": _now(),
                   "counter": self.counter, "options": self.options, "log": self.log,
                   "nodes": [n.to_dict() for n in self.nodes.values()]}
        fileio.save_mat(filename, payload)
        self.filename = filename
        self.modified = False

    @classmethod
    def load(cls, filename: str) -> "Project":
        d = fileio.load_mat(filename)
        if d.get("format") != "Ragu2":
            raise RaguError("Not a Ragu2 project file.")
        p = cls()
        p.counter = int(d.get("counter", 0))
        p.options.update(d.get("options") or {})
        p.log = list(d.get("log") or [])
        p.saved_with = str(d.get("ragu2_version") or "")    # version of Ragu2 that saved the file
        for nd in d.get("nodes") or []:
            n = Node.from_dict(nd)
            p.nodes[n.id] = n
        p._link_design_data()
        p.filename = filename
        p.modified = False
        return p


def tct_strata_label(between, within) -> str:
    """Short description of a TCT stratification."""
    g = " \u00d7 ".join(between) if between else "all subjects"
    if within is None or within == "conditions":
        c = "conditions"
    elif not within:
        c = "conditions pooled"
    else:
        c = " \u00d7 ".join(within)
    return f"{c} | {g}"


def ms_tests(node) -> list:
    """The tests (one dict per effect) of a microstate statistics node."""
    r = node.results
    return list(r["tests"]) if "tests" in r else [r]


def _labels(f: dict) -> dict:
    lab = f.get("labels") or {}
    if isinstance(lab, (list, tuple)):
        return {float(a): str(b) for a, b in lab}
    return {float(k): str(v) for k, v in lab.items()}


def _factor_spec(f: dict) -> dict:
    spec = {"name": f["name"], "type": f["type"],
            "values": [float(x) for x in np.asarray(f["values"], float)]}
    labels = {float(a): str(b) for a, b in zip(np.asarray(f["level_values"]).ravel(), f["level_labels"])
              if str(b) != dsg._default_label(a)}
    if labels:
        spec["labels"] = labels
    return spec
