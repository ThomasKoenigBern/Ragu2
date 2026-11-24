"""Preprocessing: IIR filtering and baseline correction (as in Ragu)."""
from __future__ import annotations

import numpy as np
from scipy import signal

from .stats import ProgressFn, _progress


def _nan_or(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def design_filter(low_cut, high_cut, order, notch, fs):
    """Butterworth IIR filter (-3 dB cut-offs) plus optional notch.

    Mirrors Ragu's DesignFilter: ``designfilt`` with 'FilterOrder' and
    'HalfPowerFrequency', notch with ``iirnotch(Wo, Wo/35)``. Returns
    (sos or None, (b, a) or None).
    """
    low_cut, high_cut, notch = _nan_or(low_cut), _nan_or(high_cut), _nan_or(notch)
    nyq = fs / 2
    sos = None
    order = int(order)
    if order < 1:
        raise ValueError("The filter order must be a positive integer.")
    for f, name in ((low_cut, "Low cut"), (high_cut, "High cut"), (notch, "Notch")):
        if f is not None and not (0 < f < nyq):
            raise ValueError(f"{name} frequency must be between 0 and {nyq:g} Hz (Nyquist).")
    if low_cut is not None and high_cut is not None:
        if low_cut >= high_cut:
            raise ValueError("The low cut frequency must be below the high cut frequency.")
        if order % 2:
            raise ValueError("A band-pass filter needs an even order (2, 4, 6, ...).")
        sos = signal.butter(order // 2, [low_cut, high_cut], btype="bandpass", fs=fs, output="sos")
    elif low_cut is not None:
        sos = signal.butter(order, low_cut, btype="highpass", fs=fs, output="sos")
    elif high_cut is not None:
        sos = signal.butter(order, high_cut, btype="lowpass", fs=fs, output="sos")
    ba = None
    if notch is not None:
        ba = signal.iirnotch(notch, 35.0, fs=fs)
    return sos, ba


def filter_response(low_cut, high_cut, order, notch, fs, n=2000):
    """Power response |H(f)|^2 of the forward-backward (zero phase) filter."""
    sos, ba = design_filter(low_cut, high_cut, order, notch, fs)
    w = np.linspace(0, fs / 2, n)
    h = np.ones(n, dtype=complex)
    if sos is not None:
        _, hs = signal.sosfreqz(sos, worN=w, fs=fs)
        h = h * hs
    if ba is not None:
        _, hn = signal.freqz(ba[0], ba[1], worN=w, fs=fs)
        h = h * hn
    return w, np.abs(h) ** 2


def apply_filter(data: np.ndarray, low_cut, high_cut, order, notch, fs,
                 progress: ProgressFn = None) -> np.ndarray:
    """Zero-phase (filtfilt) filtering along the time axis of (S, C, T, E) data."""
    sos, ba = design_filter(low_cut, high_cut, order, notch, fs)
    out = np.array(data, dtype=float, copy=True)
    S = out.shape[0]
    T = out.shape[2]
    for s in range(S):
        x = out[s]
        ok = np.isfinite(x).all(axis=(1, 2))
        if ok.any():
            xs = x[ok]
            if T < 16:
                raise ValueError("Too few time frames for filtering.")
            if sos is not None:
                xs = signal.sosfiltfilt(sos, xs, axis=1)
            if ba is not None:
                xs = signal.filtfilt(ba[0], ba[1], xs, axis=1)
            x[ok] = xs
        _progress(progress, (s + 1) / S, f"Filtering subject {s + 1} of {S}")
    return out


def baseline_correct(data: np.ndarray, f0: int, f1: int) -> np.ndarray:
    """Subtract the mean of frames f0..f1 (inclusive) from each channel."""
    bl = data[:, :, f0:f1 + 1, :].mean(axis=2, keepdims=True)
    return data - bl
