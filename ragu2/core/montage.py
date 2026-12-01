"""Electrode montages.

Internally, a montage is a dict with
* ``labels``: list of channel names
* ``xyz``: (n_channels, 3) unit vectors, x = left->right, y = posterior->anterior,
  z = inferior->superior.
The Ragu/Analyzer spherical convention (Theta, Phi, Radius in degrees) is
also stored for compatibility with Matlab Ragu (``Channel`` structures).
"""
from __future__ import annotations

import csv
import os

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))

AXIS_ORDERS = ["LR-AP-SI", "LR-SI-AP", "AP-LR-SI", "AP-SI-LR", "SI-AP-LR", "SI-LR-AP"]


def _table_10_5():
    tab = {}
    with open(os.path.join(_HERE, "electrodes_10_5.csv")) as fh:
        for row in csv.DictReader(fh):
            tab[row["label"].lower()] = (row["label"], float(row["theta"]), float(row["phi"]),
                                         float(row["radius"]))
    return tab


def sph2cart(theta, phi, radius=1.0):
    """Ragu's VAsph2cart (angles in degrees)."""
    th = np.radians(np.asarray(theta, float))
    ph = np.radians(np.asarray(phi, float))
    r = np.asarray(radius, float) * np.ones_like(th)
    z = r * np.cos(th)
    x = r * np.cos(ph) * np.sin(th)
    y = r * np.sin(ph) * np.sin(th)
    return np.column_stack([x, y, z])


def cart2sph(xyz):
    """Inverse of sph2cart using Ragu's conventions (ReadSXYZ)."""
    x, y, z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    sgnx = np.where(x < 0, -1.0, 1.0)
    sgny = np.where(y <= 0, -1.0, 1.0)
    r = np.sqrt(x * x + y * y + z * z)
    rh = np.sqrt(x * x + y * y)
    with np.errstate(invalid="ignore", divide="ignore"):
        ph = np.abs(np.degrees(np.arccos(np.abs(x) / rh)))
        th = np.abs(np.degrees(np.arccos(np.abs(z) / r)))
    ph[rh == 0] = 0
    th[np.isnan(th) & np.isfinite(r) & (r == 0)] = 0
    theta = np.where(z < 0, -(-180 + th) * sgnx, th * sgnx)
    phi = ph * sgnx * sgny
    return theta, phi, r


def make_montage(labels, xyz, source="") -> dict:
    xyz = np.asarray(xyz, float)
    r = np.linalg.norm(xyz, axis=1, keepdims=True)
    r[r == 0] = 1
    unit = xyz / r
    theta, phi, radius = cart2sph(xyz)
    return {"labels": [str(l) for l in labels], "xyz": unit, "theta": theta, "phi": phi,
            "radius": radius, "source": source}


def read_xyz_text(path: str):
    """Read a Ragu .xyz/.sxyz file: header with channel count, then x y z label."""
    with open(path, errors="replace") as fh:
        lines = [l.strip() for l in fh if l.strip()]
    first = lines[0].split()
    n_expected = None
    try:
        vals = [float(v) for v in first]
        if len(vals) <= 2:
            n_expected = int(vals[0])
            lines = lines[1:]
    except ValueError:
        lines = lines[1:]
    pos, lbl = [], []
    for l in lines:
        p = l.replace(",", " ").replace(";", " ").split()
        if len(p) < 3:
            continue
        try:
            xyz = [float(v) for v in p[:3]]
        except ValueError:
            continue
        pos.append(xyz)
        lbl.append(p[3] if len(p) > 3 else f"E{len(lbl) + 1}")
    if n_expected is not None and n_expected != len(pos):
        raise ValueError(f"Channel number mismatch in {os.path.basename(path)} "
                         f"(header {n_expected}, found {len(pos)}).")
    return lbl, np.asarray(pos, float)


def orient_xyz(raw: np.ndarray, axis_order: str = "LR-AP-SI", flip=(False, False, False)) -> np.ndarray:
    """Re-orient raw coordinate columns (SetXYZCoordinates).

    ``axis_order`` tells which anatomical axis each column of the file holds;
    ``flip`` inverts left/right, anterior/posterior, superior/inferior.
    """
    if axis_order not in AXIS_ORDERS:
        raise ValueError(f"axis_order must be one of {AXIS_ORDERS}")
    parts = axis_order.split("-")
    out = np.zeros_like(raw)
    target = {"LR": 0, "AP": 1, "SI": 2}
    for col, name in enumerate(parts):
        out[:, target[name]] = raw[:, col]
    sign = np.array([-1.0 if f else 1.0 for f in flip])
    return out * sign


_NAME_FIELDS = ("Name", "name", "labels", "label", "Label", "Labels")


def _to_str(v) -> str:
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, bytes):
        return v.decode(errors="replace").strip()
    if isinstance(v, np.ndarray):
        if v.dtype.kind in "US":
            return "".join(str(x) for x in v.ravel()).strip()
        if v.dtype == object and v.size:
            return _to_str(v.ravel()[0])
        if v.dtype.kind in "ui" and v.size:      # char data from HDF5 (uint16)
            return "".join(chr(int(c)) for c in v.ravel()).strip()
        return ""
    if isinstance(v, (list, tuple)):
        return _to_str(v[0]) if v else ""
    return "" if v is None else str(v).strip()


def _num(v) -> float:
    try:
        a = np.asarray(v, dtype=float).ravel()
    except (TypeError, ValueError):
        return np.nan
    return float(a[0]) if a.size else np.nan


def _channel_list(v):
    """Return v as a list of channel dicts if it looks like a channel structure, else None."""
    if isinstance(v, dict):
        # a 1x1 struct, or a struct of arrays (e.g. from HDF5)
        if any(k in v for k in _NAME_FIELDS) and any(isinstance(v[k], list) for k in v):
            n = max(len(x) for x in v.values() if isinstance(x, list))
            return [{k: (x[i] if isinstance(x, list) and i < len(x) else x) for k, x in v.items()}
                    for i in range(n)]
        v = [v]
    if isinstance(v, np.ndarray) and v.dtype == object:
        v = list(v.ravel())
    if isinstance(v, list) and v and all(isinstance(c, dict) for c in v):
        keys = set().union(*[c.keys() for c in v])
        if keys & set(_NAME_FIELDS) or keys & {"Theta", "CoordsTheta", "X", "sph_theta"}:
            return v
    return None


def _find_channels(m: dict, depth: int = 0):
    """Locate a channel structure: Channel, xxx.Channel, chanlocs, EEG.chanlocs, ..."""
    if depth > 4 or not isinstance(m, dict):
        return None
    for key in ("Channel", "Channels", "chanlocs", "Montage"):
        if key in m:
            ch = _channel_list(m[key])
            if ch:
                return ch
    for k, v in m.items():
        if k.startswith("__"):
            continue
        if isinstance(v, dict):
            ch = _find_channels(v, depth + 1)
            if ch:
                return ch
    for k, v in m.items():
        if k.startswith("__"):
            continue
        ch = _channel_list(v)
        if ch and len(ch) > 1:
            return ch
    return None


def _is_hdf5(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            head = fh.read(1024)
    except OSError:
        return False
    return b"\x89HDF\r\n\x1a\n" in head


def _load_v73(path: str) -> dict:
    """Read a Matlab v7.3 (HDF5) file into nested dicts / lists."""
    try:
        import h5py
    except ImportError as e:
        raise ValueError("This is a Matlab v7.3 file; reading it requires the package h5py "
                         "(pip install h5py), or save it in Matlab with save(..., '-v7').") from e

    def conv(obj, f):
        if isinstance(obj, h5py.Group):
            return {k: conv(obj[k], f) for k in obj.keys() if not k.startswith("#")}
        cls = obj.attrs.get("MATLAB_class", b"")
        cls = cls.decode() if isinstance(cls, bytes) else str(cls)
        data = obj[()]
        if obj.dtype == h5py.ref_dtype or (data.dtype == object and data.size and
                                           isinstance(data.ravel()[0], h5py.Reference)):
            items = [conv(f[r], f) for r in data.ravel(order="F")]
            return items
        if cls == "char":
            return "".join(chr(int(c)) for c in np.asarray(data).T.ravel()).rstrip("\x00")
        return np.asarray(data).T

    with h5py.File(path, "r") as f:
        return {k: conv(f[k], f) for k in f.keys() if not k.startswith("#")}


def read_channel_mat(path: str):
    """Read electrode positions from a Matlab file.

    Supported: a Ragu / BrainVision Analyzer ``Channel`` structure array
    (Name with Theta/Phi/Radius or CoordsTheta/CoordsPhi/CoordsRadius), also
    when it is a field of another variable (e.g. a Ragu data file ``rd.Channel``),
    EEGLAB ``chanlocs`` (labels with X/Y/Z or sph_theta/sph_phi), and Matlab
    v7.3 files (with h5py). Channels without positions are looked up in the
    10-5 system by name.
    """
    from scipy.io import loadmat
    try:
        m = loadmat(path, simplify_cells=True)
    except Exception as e:
        if _is_hdf5(path):
            m = _load_v73(path)
        else:
            raise ValueError(f"Cannot read the Matlab file: {e}") from e
    ch = _find_channels(m)
    if not ch:
        names = ", ".join(k for k in m if not k.startswith("__"))
        raise ValueError("No channel structure (e.g. a variable 'Channel') found in the Matlab file. "
                         f"Variables: {names or 'none'}")
    labels, xyz = [], []
    for i, c in enumerate(ch):
        name = next((_to_str(c[k]) for k in _NAME_FIELDS if k in c and _to_str(c[k])), f"E{i + 1}")
        labels.append(name)
        p = np.full(3, np.nan)
        if "CoordsTheta" in c and np.isfinite(_num(c["CoordsTheta"])):
            r = _num(c.get("CoordsRadius", 1.0))
            p = sph2cart(_num(c["CoordsTheta"]), _num(c.get("CoordsPhi", 0.0)), 1.0 if np.isnan(r) or r == 0 else r)[0]
        elif "Theta" in c and np.isfinite(_num(c["Theta"])):
            r = _num(c.get("Radius", 1.0))
            p = sph2cart(_num(c["Theta"]), _num(c.get("Phi", 0.0)), 1.0 if np.isnan(r) or r == 0 else r)[0]
        elif "X" in c and np.isfinite(_num(c["X"])):
            # EEGLAB / dspCMap convention: X = anterior, Y = left
            p = np.array([-_num(c.get("Y")), _num(c["X"]), _num(c.get("Z"))])
        elif "sph_theta" in c and np.isfinite(_num(c["sph_theta"])):
            th, ph = np.radians(_num(c["sph_theta"])), np.radians(_num(c.get("sph_phi", 0.0)))
            X, Y, Z = np.cos(ph) * np.cos(th), np.cos(ph) * np.sin(th), np.sin(ph)
            p = np.array([-Y, X, Z])
        if not np.isfinite(p).all() or np.allclose(p, 0):
            q, unknown = positions_from_labels([name])
            p = q[0]
        xyz.append(p)
    xyz = np.asarray(xyz, float)
    if not np.isfinite(xyz).any():
        fields = ", ".join(sorted(set().union(*[c.keys() for c in ch])))
        raise ValueError(f"The channel structure contains no usable positions (fields: {fields}).")
    return labels, xyz


def positions_from_labels(labels):
    """Look up 10-5 system positions for channel labels. Unknown labels -> NaN."""
    tab = _table_10_5()
    xyz = np.full((len(labels), 3), np.nan)
    unknown = []
    for i, l in enumerate(labels):
        rec = tab.get(str(l).strip().lower())
        if rec is None:
            unknown.append(str(l))
        else:
            xyz[i] = sph2cart(rec[1], rec[2], rec[3])[0]
    return xyz, unknown


def read_label_file(path: str):
    with open(path, errors="replace") as fh:
        txt = fh.read()
    toks = [t.strip() for t in txt.replace(",", "\n").replace(";", "\n").replace("\t", "\n").split()]
    return [t for t in toks if t]


def load_montage(path: str, axis_order="LR-AP-SI", flip=(False, False, False)) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".mat":
        labels, xyz = read_channel_mat(path)
        return make_montage(labels, xyz, source=path)
    if ext in (".xyz", ".sxyz", ".elp", ".csv", ".txt"):
        try:
            labels, raw = read_xyz_text(path)
            if len(labels) > 0:
                return make_montage(labels, orient_xyz(raw, axis_order, flip), source=path)
        except (ValueError, IndexError):
            pass
        labels = read_label_file(path)
        xyz, unknown = positions_from_labels(labels)
        if unknown:
            raise ValueError("Unknown electrode labels: " + ", ".join(unknown[:20]))
        return make_montage(labels, xyz, source=path)
    raise ValueError(f"Unsupported montage file type '{ext}'")


def to_ragu_channel(mont: dict) -> list[dict]:
    """Ragu Matlab ``Channel`` structure array."""
    return [{"Name": l, "Ref": "", "Radius": float(r), "Theta": float(t), "Phi": float(p)}
            for l, t, p, r in zip(mont["labels"], mont["theta"], mont["phi"], mont["radius"])]


def projected_positions(xyz: np.ndarray):
    """Azimuthal equidistant projection used for topographic maps (dspCMap)."""
    x, y, z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    r3 = np.sqrt(x * x + y * y + z * z)
    r3[r3 == 0] = 1
    x, y, z = x / r3, y / r3, z / r3
    theta = np.degrees(np.arccos(np.clip(z, -1, 1)))
    r = np.sqrt(x * x + y * y)
    r[r == 0] = 1
    return x / r * theta, y / r * theta
