"""ColdStack Open Starter Grader Pack.

Deterministic, pure-Python stdlib verifiers for fact-locking, non-Latin script
drift, agency marketing copy, anti-slop prose, and web design taste.
"""

from __future__ import annotations

from .api import (
    FLAGSHIP_GRADERS,
    GRADERS,
    grade,
    grade_file,
    list_graders,
    resolve_grader_name,
)
from .stranger_test import download_hf, score_response

__version__ = "0.1.0"

__all__ = [
    "FLAGSHIP_GRADERS",
    "GRADERS",
    "__version__",
    "download_hf",
    "grade",
    "grade_file",
    "list_graders",
    "resolve_grader_name",
    "score_response",
]
