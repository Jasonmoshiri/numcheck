"""Find the numbers in a text and read them the way a person would.

Each number becomes a Quantity: its value in base units (4.2 billion is
4,200,000,000; 20% is 20), what kind of number it is (money, percent,
percentage points, a multiple, a count, a year, a date), how precisely it was
written (4.2 billion means anything from 4.15 to 4.25 billion), and any
qualifier in front of it ("about", "more than", "nearly").

Numbers that only label things are left out: section and note numbers, list
markers, Q3 and FY2025 (those are periods, read by periods.py), times of day,
and digits inside words such as B2B or COVID-19.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CURRENCIES = {
    "$": "USD", "us$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "gbp": "GBP", "pound": "GBP", "pounds": "GBP",
    "¥": "JPY", "jpy": "JPY", "yen": "JPY",
}
SCALES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "mm": 1e6, "m": 1e6,
          "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12}
SCALE_NAMES = {1e3: "thousand", 1e6: "million", 1e9: "billion", 1e12: "trillion"}

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
MONTHS = {m.lower(): i for i, m in enumerate(MONTH_NAMES, 1)}
MONTHS.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12})
_MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?"

# what makes a number a label rather than a claim
LABEL_WORDS = re.compile(
    r"(?:\b(?:section|sections|item|items|note|notes|table|tables|figure|fig|page|pages|p|pp|schedule|chapter|article|clause|"
    r"part|step|phase|version|v|no|number|exhibit|appendix|annex|line|row|column|level|tier|series|round|rule|footnote|ref)\.?"
    r"|[#№§])\s*$", re.IGNORECASE)

_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+"
NUMERAL = re.compile(
    rf"""(?<![\w.,/:])(?<![A-Za-z]-)
    (?P<sign>[-−–+](?=\s?(?:US\$|[$€£¥])?\s?\d))?
    (?P<pre>US\$|[$€£¥]|(?:USD|EUR|GBP|JPY)\s?)?
    (?P<num>{_NUM})
    (?:(?:\s?(?P<scale>thousand|million|billion|trillion|bn|mn|mm|tn)|(?P<scale1>[kKmMbB]))(?![\w]))?
    (?:\s?(?P<unit>percentage[\s-]+points?|percent[\s-]+points?|basis[\s-]+points?|per\s?cent|percent|pct|ppts?|pp|pts|bps|%
        |points?(?![\w])
        |x(?![\w])|times(?![\w])|(?P<dur>months?|years?|weeks?|days?|hours?)(?![\w])))?
    (?:\s?(?P<post>USD|EUR|GBP|JPY|dollars?|euros?|pounds?|yen)(?![\w]))?
    (?![\w])""",
    re.VERBOSE | re.IGNORECASE,
)

SMALL = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
BIG = {"hundred": 100, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_WORDNUM = "|".join(sorted(list(SMALL) + list(TENS) + list(BIG) + ["a", "and", "dozen"], key=len, reverse=True))
WORDS = re.compile(rf"\b(?:{_WORDNUM})(?:[\s-]+(?:{_WORDNUM}))*\b", re.IGNORECASE)
WORD_UNIT = re.compile(r"\s?(percentage[\s-]+points?|percent|per\s?cent|basis[\s-]+points?|times)\b", re.IGNORECASE)

FRACTIONS = re.compile(
    r"\b(?P<f>half|(?:a|one)\s+third|two[\s-]+thirds|(?:a|one)\s+quarter|three[\s-]+quarters|(?:a|one)\s+fifth|"
    r"(?:a|one)\s+tenth)(?=\s+of\b)"
    r"|\b(?P<n>one|two|three|four|five|six|seven|eight|nine|\d)\s+(?:in|out\s+of)\s+(?P<d>two|three|four|five|six|seven|eight|nine|ten|\d+)\b",
    re.IGNORECASE)
FRACTION_VALUES = {"half": 50.0, "third": 100 / 3, "thirds": 200 / 3, "quarter": 25.0, "quarters": 75.0, "fifth": 20.0, "tenth": 10.0}
MULTIPLES = re.compile(r"\b(?P<w>doubled|doubling|tripled|tripling|quadrupled|halved|halving|twice|double|triple)\b", re.IGNORECASE)
MULTIPLE_VALUES = {"doubled": 2, "doubling": 2, "double": 2, "twice": 2, "tripled": 3, "tripling": 3, "triple": 3,
                   "quadrupled": 4, "halved": 0.5, "halving": 0.5}

DATES = [
    re.compile(rf"\b(?P<m>{_MONTH})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>(?:19|20)\d\d)\b"),
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_MONTH})\s*,?\s+(?P<y>(?:19|20)\d\d)\b"),
    re.compile(r"\b(?P<y>(?:19|20)\d\d)-(?P<mn>[01]\d)-(?P<d>[0-3]\d)\b"),
    re.compile(rf"\b(?P<m>{_MONTH})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*,?\s*(?:19|20)\d\d)"),
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_MONTH})\b(?!\s*,?\s*(?:19|20)\d\d)"),
]

QUALIFIERS = [
    (re.compile(r"(?:\b(?:about|around|approximately|approx\.?|roughly|some|an estimated|circa|c\.)|~|≈)\s*$", re.I), "about"),
    (re.compile(r"\b(?:nearly|almost|close to|just under|just shy of)\s*$", re.I), "nearly"),
    (re.compile(r"(?:\b(?:over|more than|above|exceeding|in excess of|just over|upwards of|topped|tops|topping|exceeded|"
                r"exceeds|surpassed|surpasses|passed|crossed|beat)|>)\s*(?:US\$|[$€£¥])?\s*$", re.I), "over"),
    (re.compile(r"(?:\b(?:at least|no less than|a minimum of)|≥)\s*$", re.I), "at least"),
    (re.compile(r"(?:\b(?:under|less than|below|fewer than|short of)|<)\s*(?:US\$|[$€£¥])?\s*$", re.I), "under"),
    (re.compile(r"(?:\b(?:up to|at most|no more than|a maximum of)|≤)\s*$", re.I), "up to"),
]


@dataclass
class Quantity:
    value: float  # in base units: 4.2 billion -> 4.2e9; 20% -> 20.0; 25 bps -> 0.25 (points)
    text: str  # as written
    start: int
    end: int
    kind: str  # count, money, percent, points, multiple, year, date
    currency: str = ""
    scale: float = 1.0  # the scale written with it (1e9 for "billion")
    step: float = 0.0  # half the last written digit, in base units: how far rounding can move it
    qualifier: str = ""  # about, nearly, over, at least, under, up to
    date: tuple = ()  # (year, month, day) for dates; 0 where not given
    words: bool = False  # written in words ("three", "a third")
    explicit: int = 0  # +1 or -1 when written with a sign: "+0.4%", "-3%"

    def show(self) -> str:
        return self.text

    @property
    def magnitude(self) -> float:
        return abs(self.value)


def parse_numeral(text: str) -> tuple[float, int]:
    """'4,213.50' -> (4213.5, 2): the value and the number of decimals written."""
    digits = text.replace(",", "")
    decimals = len(digits.split(".", 1)[1]) if "." in digits else 0
    return float(digits), decimals


def _qualifier(before: str) -> str:
    tail = before[-30:]
    for rx, name in QUALIFIERS:
        if rx.search(tail):
            return name
    return ""


def _is_label(text: str, start: int) -> bool:
    return bool(LABEL_WORDS.search(text[max(0, start - 14):start]))


def _line_marker(text: str, m: re.Match) -> bool:
    """'1.' or '2)' at the start of a line is a list marker."""
    line_start = text.rfind("\n", 0, m.start()) + 1
    if text[line_start:m.start()].strip(" \t*->"):
        return False
    after = text[m.end():m.end() + 2]
    return after[:1] in (".", ")") and (len(after) < 2 or after[1] in " \t")


def dates(text: str) -> list[Quantity]:
    out: list[Quantity] = []
    taken: list[tuple[int, int]] = []
    for rx in DATES:
        for m in rx.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            g = m.groupdict()
            if g.get("m"):
                name = g["m"].rstrip(".").lower()
                if name == "may" and not g["m"][0].isupper():
                    continue  # the verb, not the month
                month = MONTHS[name]
            else:
                month = int(g["mn"])
            day = int(g["d"])
            year = int(g["y"]) if g.get("y") else 0
            if not 1 <= day <= 31 or not 1 <= month <= 12:
                continue
            taken.append((m.start(), m.end()))
            out.append(Quantity(float(year * 10000 + month * 100 + day), m.group(0), m.start(), m.end(), "date",
                                date=(year, month, day)))
    return out


def _word_value(words: list[str]) -> float | None:
    total, current, seen = 0.0, 0.0, False
    for w in words:
        if w in ("and",):
            continue
        if w == "a":
            current = max(current, 1)
            continue
        if w == "dozen":
            current = (current or 1) * 12
            seen = True
        elif w in SMALL:
            current += SMALL[w]
            seen = True
        elif w in TENS:
            current += TENS[w]
            seen = True
        elif w == "hundred":
            current = (current or 1) * 100
            seen = True
        elif w in BIG:
            total += (current or 1) * BIG[w]
            current = 0
            seen = True
    return total + current if seen else None


def word_numbers(text: str) -> list[Quantity]:
    out = []
    for m in WORDS.finditer(text):
        words = [w.lower() for w in re.split(r"[\s-]+", m.group(0)) if w]
        while words and words[0] in ("a", "and"):
            words = words[1:]
        while words and words[-1] in ("a", "and"):
            words = words[:-1]
        if not words or words == ["one"] or words == ["zero"]:
            continue
        led_by_a = m.group(0).lower().startswith("a ") and words[0] in BIG  # "a million"
        if not any(w in SMALL or w in TENS or w == "dozen" for w in words) and not led_by_a:
            continue
        if re.search(r"\d[\d,.]*\s*$", text[:m.start()]):
            continue  # the scale word of a numeral: "4.2 billion"
        value = _word_value(words)
        if value is None:
            continue
        start = m.start() + m.group(0).lower().find(words[0])
        span = text[start:m.end()].rstrip(" -")  # trim trailing joiners from the span
        while span.lower().endswith((" and", " a")):
            span = span.rsplit(" ", 1)[0]
        end = start + len(span)
        kind, unit_end = "count", end
        u = WORD_UNIT.match(text, end)
        if u:
            unit = u.group(1).lower()
            unit_end = u.end()
            if "point" in unit:
                kind = "points"
                if unit.startswith("basis"):
                    value /= 100
            elif unit == "times":
                kind = "multiple"
            else:
                kind = "percent"
        bigs = [BIG[w] for w in words if w in BIG]
        step = 0.5 * min(bigs) if bigs else 0.5  # "two million" is a round figure; "three" is three
        if kind == "points" and "basis" in text[end:unit_end].lower():
            step /= 100
        q = Quantity(float(value), text[start:unit_end], start, unit_end, kind, step=step, words=True)
        q.qualifier = _qualifier(text[:start])
        out.append(q)
    for m in FRACTIONS.finditer(text):
        if m.group("f"):
            key = m.group("f").lower().split()[-1].split("-")[-1]
            value = FRACTION_VALUES[key]
        else:
            n = _small(m.group("n"))
            d = _small(m.group("d"))
            if not n or not d or n >= d:
                continue
            value = 100.0 * n / d
        q = Quantity(value, m.group(0), m.start(), m.end(), "percent", step=2.5, words=True)
        q.qualifier = _qualifier(text[:m.start()])
        out.append(q)
    for m in MULTIPLES.finditer(text):
        out.append(Quantity(float(MULTIPLE_VALUES[m.group("w").lower()]), m.group(0), m.start(), m.end(), "multiple",
                            step=0.0, words=True, qualifier=_qualifier(text[:m.start()])))
    return out


def _small(word: str) -> int:
    word = word.lower()
    if word.isdigit():
        return int(word)
    return SMALL.get(word, 0) or (10 if word == "ten" else 0)


def numerals(text: str, skip: list[tuple[int, int]]) -> list[Quantity]:
    out = []
    for m in NUMERAL.finditer(text):
        if any(a <= m.start("num") < b for a, b in skip):
            continue
        if _is_label(text, m.start()) or _line_marker(text, m):
            continue
        after = text[m.end():m.end() + 3]
        if re.match(r":\d\d", after) or re.match(r"(?:st|nd|rd|th)\b", after):
            continue  # a time of day or an ordinal
        if text[m.start("num") - 1:m.start("num")] == "[" and text[m.end("num"):m.end("num") + 1] == "]":
            continue  # a footnote marker
        raw = m.group("num")
        value, decimals = parse_numeral(raw)
        unit = (m.group("unit") or "").lower()
        scale_word = (m.group("scale") or m.group("scale1") or "").lower()
        scale = SCALES.get(scale_word, 1.0)
        pre, post = (m.group("pre") or "").strip().lower(), (m.group("post") or "").lower()
        currency = CURRENCIES.get(pre, "") or CURRENCIES.get(post, "")
        kind = "count"
        step = 0.5 * 10 ** -decimals
        u = re.sub(r"[\s-]+", " ", unit)
        if u in ("%", "percent", "per cent", "pct"):
            kind = "percent"
        elif u in ("percentage point", "percentage points", "percent point", "percent points", "pp", "ppt", "ppts", "pts",
                   "point", "points"):
            kind = "points"
        elif u in ("basis point", "basis points", "bps"):
            kind, value, step = "points", value / 100, step / 100
        elif u in ("x", "times"):
            kind = "multiple"
        elif m.group("dur"):
            kind = "duration"
        if currency and kind == "count":
            kind = "money"
        if kind == "count" and scale == 1.0 and not decimals and "," not in raw and 1900 <= value <= 2100 and not m.group("sign"):
            kind = "year"
        sign = -1.0 if m.group("sign") and m.group("sign") != "+" else 1.0
        q = Quantity(sign * value * scale, m.group(0).strip(), m.start(), m.end(), kind, currency=currency,
                     scale=scale, step=step * scale, qualifier=_qualifier(text[:m.start()]))
        if m.group("sign"):
            q.explicit = 1 if m.group("sign") == "+" else -1
        out.append(q)
    return out


def _accounting_negative(text: str, q: Quantity) -> None:
    """(5.2) in a table cell is a negative number."""
    if text.strip().startswith("(") and text.strip().endswith(")") and q.value > 0:
        q.value = -q.value


def _ranges(text: str, qs: list[Quantity]) -> None:
    """'$3 to $4 billion', '10-12%': the first number takes the second one's unit and scale."""
    for a, b in zip(qs, qs[1:]):
        gap = text[a.end:b.start]
        if not re.fullmatch(r"\s*(?:-|–|—|to|and)\s*", gap):
            continue
        if b.scale != 1.0 and a.scale == 1.0 and a.kind in ("count", "money"):
            a.value *= b.scale
            a.step *= b.scale
            a.scale = b.scale
        if b.kind in ("percent", "points", "multiple") and a.kind in ("count", "year"):
            a.kind = b.kind
        if b.currency and not a.currency:
            a.currency = b.currency
        if a.kind == "count" and b.kind == "money":
            a.kind = "money"


def find(text: str, periods: list[tuple[int, int]] | None = None) -> list[Quantity]:
    """Every number in text, in order, with label numbers and period mentions left out."""
    found = dates(text)
    skip = [(q.start, q.end) for q in found] + list(periods or [])
    words = [q for q in word_numbers(text) if not any(a < q.end and q.start < b for a, b in skip)]
    skip += [(q.start, q.end) for q in words]
    found += words + numerals(text, skip)
    found.sort(key=lambda q: q.start)
    _ranges(text, found)
    return found


def cell_quantity(text: str) -> Quantity | None:
    """The number in a table cell, if the cell holds one (accounting brackets read as negative)."""
    qs = find(text)
    if len(qs) != 1:
        return None
    q = qs[0]
    _accounting_negative(text, q)
    return q


def format_value(value: float, kind: str, currency: str = "", scale: float = 1.0) -> str:
    """A value for people: 4213000000 money USD, scale 1e6 -> '$4,213 million'."""
    symbol = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}.get(currency, "")
    if kind == "percent":
        return f"{_num(value)}%"
    if kind == "points":
        return f"{_num(value)} percentage points"
    if kind == "multiple":
        return f"{_num(value)}x"
    if kind == "date":
        y, m, d = int(value) // 10000, int(value) // 100 % 100, int(value) % 100
        return f"{MONTH_NAMES[m - 1]} {d}" + (f", {y}" if y else "")
    if kind == "year":
        return str(int(value))
    sign = "-" if value < 0 else ""
    value = abs(value)
    if scale > 1 and value >= scale:
        return f"{sign}{symbol}{_num(value / scale)} {SCALE_NAMES.get(scale, '')}".rstrip()
    return f"{sign}{symbol}{_num(value)}"


def _num(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}"
    text = f"{v:,.2f}" if abs(v) >= 1 else f"{v:.3g}"
    return text.rstrip("0").rstrip(".") if "." in text else text
