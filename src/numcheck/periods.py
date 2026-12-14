"""Period mentions: Q3 2025, the third quarter, H1, FY2024, March 2025, 2025; and
the relative ones a change is measured over (year over year, sequentially).

A Period is (granularity, index, year): ("Q", 3, 2025), ("H", 1, 0), ("FY", 0, 2024),
("M", 3, 2025), ("Y", 0, 2025). A year of 0 means the text didn't say.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .numbers import MONTHS

ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
_YEAR = r"(?:(?:19|20)\d\d)"
_FY = rf"(?:FY\s?'?(?P<fy>{_YEAR}|\d\d)|fiscal(?:\s+year)?\s+(?P<fy2>{_YEAR}))"

PATTERNS = [
    # Q3 2025, Q3 FY2025, Q3'25, 3Q25, Q3
    re.compile(rf"\b(?:Q(?P<q>[1-4])|(?P<q2>[1-4])Q)(?:\s?(?:'|’)?(?P<y>{_YEAR}|\d\d)\b|\s+{_FY})?(?![\w])", re.I),
    # third quarter of 2025, the fourth quarter, third-quarter
    re.compile(rf"\b(?P<qo>first|second|third|fourth|1st|2nd|3rd|4th)[\s-]+quarter(?:\s+(?:of\s+)?(?:fiscal\s+)?(?P<y>{_YEAR}))?\b", re.I),
    # H1 2025, first half of 2025
    re.compile(rf"\bH(?P<h>[12])(?:\s?(?:'|’)?(?P<y>{_YEAR}|\d\d))?(?![\w])", re.I),
    re.compile(rf"\b(?P<ho>first|second)[\s-]+half(?:\s+(?:of\s+)?(?P<y>{_YEAR}))?\b", re.I),
    # FY2025, fiscal 2025, fiscal year 2025
    re.compile(rf"\b{_FY}\b", re.I),
    # March 2025
    re.compile(rf"\b(?P<m>January|February|March|April|May|June|July|August|September|October|November|December)\s+(?P<y>{_YEAR})\b"),
    # March on its own (not a date such as March 31); "May" only after a preposition, since it's also a verb
    re.compile(r"\b(?P<m2>January|February|March|April|June|July|August|September|October|November|December|"
               r"(?<=in )May|(?<=of )May|(?<=from )May|(?<=since )May|(?<=to )May|(?<=for )May)\b(?!\s*\d)"),
    # 2025 on its own
    re.compile(rf"(?<![\w$€£¥.,-])(?P<year>{_YEAR})(?![\w%]|,\d|\.\d)"),
]

YOY = re.compile(r"\b(?:year[\s-]over[\s-]year|year[\s-]on[\s-]year|yoy|y/y|from a year (?:earlier|ago)|"
                 r"(?:compared|versus|vs\.?|against)\s+(?:with\s+|to\s+)?(?:the\s+)?(?:same\s+(?:quarter|period|month)\s+)?(?:a\s+year\s+(?:earlier|ago)|last\s+year)|"
                 r"(?:than|over)\s+(?:a\s+year\s+(?:earlier|ago)|last\s+year)|annual(?:ly)?)\b", re.I)
SEQ = re.compile(r"\b(?:sequential(?:ly)?|quarter[\s-]over[\s-]quarter|quarter[\s-]on[\s-]quarter|qoq|q/q|"
                 r"month[\s-]over[\s-]month|month[\s-]on[\s-]month|m/m|"
                 r"(?:from|than|versus|vs\.?|compared\s+(?:with|to))\s+the\s+(?:previous|prior|preceding|last)\s+"
                 r"(?:quarter|month))\b", re.I)


@dataclass(frozen=True)
class Period:
    unit: str  # Q, H, FY, M, Y
    index: int
    year: int

    def label(self) -> str:
        y = f" {self.year}" if self.year else ""
        if self.unit == "Y":
            return str(self.year)
        if self.unit == "FY":
            return f"FY{self.year}" if self.year else "the fiscal year"
        if self.unit == "M":
            return f"{list(MONTHS)[self.index - 1].capitalize()}{y}"
        return f"{self.unit}{self.index}{y}"

    def previous(self, lag: str) -> "Period | None":
        """The period a change is measured from: the same period a year earlier (yoy) or the one just
        before it (seq: the previous quarter, month or half; for a year, the year before)."""
        if lag == "yoy":
            return Period(self.unit, self.index, self.year - 1) if self.year else None
        if lag == "seq":
            last = {"Q": 4, "M": 12, "H": 2}.get(self.unit)
            if last is None:
                return Period(self.unit, 0, self.year - 1) if self.year else None
            if self.index > 1:
                return Period(self.unit, self.index - 1, self.year)
            return Period(self.unit, last, self.year - 1) if self.year else None
        return None


@dataclass
class Mention:
    period: Period
    start: int
    end: int


def _year(text: str | None) -> int:
    if not text:
        return 0
    y = int(text)
    return y + 2000 if y < 100 else y


def find(text: str) -> list[Mention]:
    out: list[Mention] = []
    for rx in PATTERNS:
        for m in rx.finditer(text):
            if any(o.start <= m.start() < o.end or m.start() <= o.start < m.end() for o in out):
                continue
            g = {k: v for k, v in m.groupdict().items() if v}
            year = _year(g.get("y") or g.get("fy") or g.get("fy2") or g.get("year"))
            if "q" in g or "q2" in g:
                p = Period("Q", int(g.get("q") or g.get("q2")), year)
            elif "qo" in g:
                p = Period("Q", ORDINALS[g["qo"].lower()], year)
            elif "h" in g:
                p = Period("H", int(g["h"]), year)
            elif "ho" in g:
                p = Period("H", ORDINALS[g["ho"].lower()], year)
            elif "fy" in g or "fy2" in g:
                p = Period("FY", 0, year)
            elif "m" in g:
                p = Period("M", MONTHS[g["m"].lower()], year)
            elif "m2" in g:
                p = Period("M", MONTHS[g["m2"].lower()], 0)
            else:
                p = Period("Y", 0, year)
            out.append(Mention(p, m.start(), m.end()))
    out.sort(key=lambda o: o.start)
    return out


def compatible(a: Period | None, b: Period | None) -> bool:
    """False only when the two clearly name different periods."""
    if a is None or b is None:
        return True
    if a.year and b.year and a.year != b.year:
        # a fiscal year and a calendar year may be labelled differently; still different years
        return False
    if a.unit == b.unit and a.index != b.index:
        return False
    if {a.unit, b.unit} <= {"Y", "FY"}:
        return True
    if a.unit != b.unit and "Y" not in (a.unit, b.unit) and "FY" not in (a.unit, b.unit):
        return False  # a quarter is not a half or a month
    if a.unit != b.unit and {a.unit, b.unit} & {"Y", "FY"} and (a.index or b.index):
        return False  # a whole year is not one of its quarters
    return True


def relative(text: str) -> str:
    if SEQ.search(text):
        return "seq"
    if YOY.search(text):
        return "yoy"
    return ""
