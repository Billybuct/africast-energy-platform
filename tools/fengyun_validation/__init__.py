"""Fengyun short-term blend: multi-day validation tool.

The package builds a per-origin, causal view of a satellite sample registry, compares the
experimental blend with three baselines on the same origins and hours, and applies a decision rule
that is frozen with the hash printed in every result. It is described in
``docs/fengyun-validation-guide.md``.

Nothing in this package changes the frozen runtime under ``research/energy-model``; it is imported,
read and wrapped.
"""
__version__ = '1.0.0'
