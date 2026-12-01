"""Saving and loading Ragu2 projects as Matlab (.mat, v5) files.

The file contains one variable ``ragu2`` (a struct). In Matlab::

    s = load('myproject.mat');
    r = s.ragu2;
    r.nodes{1}.data          % n_subjects x n_conditions x n_timeframes x n_channels
    r.nodes{1}.dataset.within{1}.permutations   % 1-based condition indices

Type information that Matlab would otherwise lose (lists, booleans, None,
array shapes) is kept in hidden companion fields ending in ``__t`` so that
Python restores the exact objects. Permutation arrays (fields named
``permutations``) are written 1-based for Matlab and converted back on
loading.
"""
from __future__ import annotations

import numpy as np
from scipy.io import loadmat, savemat

_T = "__t"
_IT = "__it"


def _enc(obj, key=""):
    """Encode a Python object into a savemat-compatible object and a type tag."""
    if obj is None:
        return np.zeros((0, 0)), "none"
    if isinstance(obj, (bool, np.bool_)):
        return np.uint8(obj), "bool"
    if isinstance(obj, (int, np.integer)):
        return np.int64(obj), "int"
    if isinstance(obj, (float, np.floating)):
        return float(obj), "float"
    if isinstance(obj, str):
        return obj, "str"
    if isinstance(obj, dict):
        return _enc_dict(obj), "dict"
    if isinstance(obj, (list, tuple)):
        # nested sequences are wrapped in a struct with their own type info
        return _enc_dict({"items": list(obj)}), "seq:" + ("tuple" if isinstance(obj, tuple) else "list")
    if isinstance(obj, np.ndarray):
        shape = ",".join(map(str, obj.shape))
        if obj.dtype == bool:
            return obj.astype(np.uint8), "barr:" + shape
        if obj.dtype.kind in "OUS":
            cell = np.empty(obj.size, dtype=object)
            for i, x in enumerate(obj.ravel()):
                cell[i] = str(x)
            return cell, "sarr:" + shape
        arr = obj
        if key == "permutations":
            arr = obj.astype(np.int64) + 1
            arr = arr.astype(np.uint16 if arr.max(initial=0) < 65535 else np.uint32)
        return arr, "arr:" + shape + ":" + str(obj.dtype)
    raise TypeError(f"Cannot save object of type {type(obj)}")


def _enc_dict(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if not isinstance(k, str) or not k.isidentifier() or len(k) > 56 or k.startswith("_"):
            raise ValueError(f"Invalid field name for Matlab: {k!r}")
        if isinstance(v, (list, tuple)):
            cell = np.empty(len(v), dtype=object)
            tags = np.empty(len(v), dtype=object)
            for i, x in enumerate(v):
                e, t = _enc(x, k)
                cell[i] = e
                tags[i] = t
            out[k] = cell
            out[k + _T] = "tuple" if isinstance(v, tuple) else "list"
            out[k + _IT] = tags
            continue
        e, t = _enc(v, k)
        out[k] = e
        out[k + _T] = t
    return out


def _as_list(val, n=None):
    if isinstance(val, list):
        return val
    if isinstance(val, np.ndarray) and val.dtype == object:
        return list(val.ravel())
    if isinstance(val, np.ndarray) and val.size == 0:
        return []
    return [val]


def _dec(val, tag, key=""):
    if tag == "none":
        return None
    if tag == "bool":
        return bool(np.asarray(val).ravel()[0])
    if tag == "int":
        return int(np.asarray(val).ravel()[0])
    if tag == "float":
        return float(np.asarray(val).ravel()[0])
    if tag == "str":
        if isinstance(val, np.ndarray):
            return "" if val.size == 0 else str(val.ravel()[0])
        return str(val)
    if tag == "dict":
        return _dec_dict(val)
    if tag.startswith("seq:"):
        d = _dec_dict(val)
        items = d.get("items", [])
        return tuple(items) if tag == "seq:tuple" else list(items)
    if tag.startswith(("barr:", "sarr:", "arr:")):
        parts = tag.split(":")
        shape = tuple(int(x) for x in parts[1].split(",") if x != "")
        if tag.startswith("sarr:"):
            n = int(np.prod(shape)) if shape else 1
            lst = [str(x) for x in _as_list(val)] if n != 1 else [str(val if not isinstance(val, (list, np.ndarray)) else _as_list(val)[0])]
            return np.array(lst, dtype=object).reshape(shape)
        arr = np.asarray(val)
        if tag.startswith("barr:"):
            return arr.astype(bool).reshape(shape)
        dtype = np.dtype(parts[2])
        arr = arr.reshape(shape) if arr.size == int(np.prod(shape)) else np.zeros(shape)
        if key == "permutations":
            arr = arr.astype(np.int64) - 1
        return arr.astype(dtype)
    raise ValueError(f"Unknown type tag {tag}")


def _dec_dict(d) -> dict:
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        if k.endswith(_T) or k.endswith(_IT):
            continue
        tag = d.get(k + _T)
        if tag is None:
            out[k] = v
            continue
        tag = str(tag)
        if tag in ("list", "tuple"):
            tags = d.get(k + _IT)
            tags = [str(t) for t in _as_list(tags)] if tags is not None else []
            n = len(tags)
            if n == 0:
                items = []
            elif n == 1:
                items = [v] if not (isinstance(v, list) and len(v) == 1) else v
            else:
                items = _as_list(v)
            dec = [_dec(x, t, k) for x, t in zip(items, tags)]
            out[k] = tuple(dec) if tag == "tuple" else dec
            continue
        out[k] = _dec(v, tag, k)
    return out


def save_mat(path: str, payload: dict) -> None:
    savemat(path, {"ragu2": _enc_dict(payload)}, do_compression=True, long_field_names=True,
            oned_as="column")


def load_mat(path: str) -> dict:
    m = loadmat(path, simplify_cells=True)
    if "ragu2" not in m:
        raise ValueError("This file does not contain a Ragu2 project (variable 'ragu2' missing).")
    return _dec_dict(m["ragu2"])
