"""numcheck: check every number in a text against the sources it came from.

    from numcheck import check_text
    report = check_text(draft, ["results.md", "kpis.json"])
    for r in report.problems:
        print(r.line, r.text, r.verdict, r.message)
"""
from __future__ import annotations

from pathlib import Path

from .check import CONTRADICTED, DERIVED, FOUND, REASONS, SKIPPED, UNSUPPORTED, Checker, Report, Result
from .source import Fact, Sources, load, read_text

__version__ = "0.1.0"
__all__ = ["check_text", "check_file", "load", "read_text", "Checker", "Report", "Result", "Fact", "Sources",
           "FOUND", "DERIVED", "CONTRADICTED", "UNSUPPORTED", "SKIPPED", "REASONS", "__version__"]


def check_text(text: str, sources: "Sources | list[str | Path]", name: str = "text") -> Report:
    """Check the numbers in text against sources: a Sources object, or paths to .md, .txt, .csv, .tsv or .json files."""
    srcs = sources if isinstance(sources, Sources) else load(sources)
    return Report(Checker(srcs).check_text(text), name)


def check_file(path: str | Path, sources: "Sources | list[str | Path]") -> Report:
    path = Path(path)
    return check_text(path.read_text(encoding="utf-8-sig"), sources, path.name)
