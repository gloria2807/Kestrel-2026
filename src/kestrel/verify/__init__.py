"""Paired baseline-vs-candidate verification and the outcome-only gate."""

from .gate import Case, SUITE_NAMES, evaluate, mcnemar_exact, suite_table

__all__ = ["Case", "SUITE_NAMES", "evaluate", "mcnemar_exact", "suite_table"]
