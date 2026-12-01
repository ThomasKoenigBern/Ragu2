"""Import of ERP data from ASCII files (SlurpData / SlurpDataFromExcel)."""
from __future__ import annotations

import csv
import fnmatch
import os
from typing import Sequence

import numpy as np

from .stats import ProgressFn, _progress


class ImportError_(Exception):
    pass


def read_ascii_matrix(path: str) -> np.ndarray:
    """Read a numeric text matrix (whitespace, comma, semicolon or tab separated)."""
    with open(path, "r", errors="replace") as fh:
        txt = fh.read()
    for delim in (None, ",", ";", "\t"):
        try:
            rows = []
            for line in txt.splitlines():
                line = line.strip()
                if not line:
                    continue
                parts = line.split(delim) if delim else line.split()
                rows.append([float(p) for p in parts if p.strip() != ""])
            if not rows:
                raise ValueError("empty")
            n = len(rows[0])
            if any(len(r) != n for r in rows):
                raise ValueError("ragged")
            return np.asarray(rows, dtype=float)
        except ValueError:
            continue
    raise ImportError_(f"Cannot read a numeric matrix from {path}")


def _dir_listing(directory: str) -> dict:
    return {f.lower(): f for f in os.listdir(directory) if os.path.isfile(os.path.join(directory, f))}


def find_files(directory: str, mask: str, conditions: Sequence[str], allow_missing: bool = False):
    """Resolve the file name table as in SlurpData.

    The mask is a wildcard that selects the files of one condition across all
    subjects. The condition tag found in the mask's files is replaced by each
    of the other tags to find the remaining files. Returns (names, tag_index)
    where ``names`` is an (n_subjects x n_conditions) list of file names (or
    None for missing files).
    """
    if not os.path.isdir(directory):
        raise ImportError_(f"Directory not found: {directory}")
    if not conditions:
        raise ImportError_("No condition tags given.")
    listing = _dir_listing(directory)
    conds = [c.lower() for c in conditions]
    hits = sorted(n for n in listing if fnmatch.fnmatch(n, mask.lower()))
    if not hits:
        raise ImportError_("No file found that matches the mask.")
    idx = -1
    for j, c in enumerate(conds):
        if c and c in hits[0]:
            idx = j
    if idx == -1:
        raise ImportError_("No condition tag found in the files selected by the mask.")
    names = []
    for n in hits:
        if n.count(conds[idx]) != 1:
            raise ImportError_(f"No or several condition tags found in {listing[n]}")
        row = []
        for j, c in enumerate(conds):
            fn = n.replace(conds[idx], c)
            if fn in listing:
                row.append(listing[fn])
            elif allow_missing:
                row.append(None)
            else:
                raise ImportError_(f"Dataset was not complete, import aborted, file {fn} "
                                   "(and maybe others) missing")
        names.append(row)
    return names, idx


def read_name_table(path: str, sheet=None):
    """Read a file name table (first row: condition names, then one row per subject)."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        rows = read_excel_rows(path, sheet)
    else:
        rows = read_csv_rows(path)
    if len(rows) < 2:
        raise ImportError_("The table needs a header row and at least one subject row.")
    conds = [str(c).strip() for c in rows[0]]
    while conds and conds[-1] == "":
        conds.pop()
    names = []
    for r in rows[1:]:
        r = list(r) + [None] * (len(conds) - len(r))
        row = [None if (v is None or str(v).strip() == "" or str(v).lower() == "nan") else str(v).strip()
               for v in r[:len(conds)]]
        if all(v is None for v in row):
            continue
        names.append(row)
    return conds, names


def read_csv_rows(path: str):
    with open(path, newline="", errors="replace") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return [row for row in csv.reader(fh, dialect)]


def read_excel_rows(path: str, sheet=None):
    try:
        import openpyxl
    except ImportError as e:  # pragma: no cover
        raise ImportError_("Reading Excel files requires the package openpyxl.") from e
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if sheet is None or sheet == "":
        ws = wb.worksheets[0]
    elif isinstance(sheet, int) or (isinstance(sheet, str) and sheet.isdigit()):
        ws = wb.worksheets[int(sheet) - 1]
    else:
        ws = wb[sheet]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return rows


def excel_sheet_names(path: str):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    names = wb.sheetnames
    wb.close()
    return names


def load_files(directory: str, names, transpose: bool = False, progress: ProgressFn = None) -> np.ndarray:
    """Load the files of a name table into a (S, C, T, E) array (NaN for missing files).

    Files are expected to hold one row per time frame and one column per
    channel; set ``transpose`` if the files hold channels in rows.
    """
    S = len(names)
    C = len(names[0]) if S else 0
    out = None
    shape = None
    total = max(1, S * C)
    cnt = 0
    for i, row in enumerate(names):
        for j, fn in enumerate(row):
            cnt += 1
            if fn is None:
                continue
            m = read_ascii_matrix(os.path.join(directory, fn))
            if transpose:
                m = m.T
            if shape is None:
                shape = m.shape
                out = np.full((S, C) + shape, np.nan)
            elif m.shape != shape:
                raise ImportError_(f"Sample size not constant. File causing the problem is {fn}")
            out[i, j] = m
            _progress(progress, cnt / total, f"Importing {fn}")
    if out is None:
        raise ImportError_("No data file could be read.")
    return out


def subject_labels(names, tag: str | None) -> list[str]:
    labels = []
    for row in names:
        fn = next((f for f in row if f), "")
        base = os.path.splitext(fn)[0]
        if tag:
            k = base.lower().find(tag.lower())
            if k >= 0:
                base = (base[:k] + base[k + len(tag):]).strip("_-. ") or base
        labels.append(base)
    return labels


def average_reference(V: np.ndarray) -> np.ndarray:
    return V - V.mean(axis=3, keepdims=True)
