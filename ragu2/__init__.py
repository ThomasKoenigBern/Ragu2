"""Ragu2 - randomization statistics for ERP / EEG map series.

A Python re-implementation and extension of the Matlab program Ragu
(Koenig et al., 2011). Start the GUI with ``python -m ragu2`` or script
analyses with :class:`ragu2.Project`.
"""
__version__ = "2.0.0"

from .core.project import Project, RaguError  # noqa: F401
