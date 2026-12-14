"""Numbers the sources imply without stating them: changes between periods,
percentage-point moves, multiples, shares of a total and sums.

Every derived value carries an interval, worked out from the precision of the
figures it comes from (4,213 and 3,512 as written can be off by 0.5 each), and
the formula, so a reader can redo it.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

from .numbers import format_value
from .periods import Period
from .source import Fact

MONEYISH = {"money", "count"}


@dataclass
class Derived:
    value: float
    lo: float
    hi: float
    kind: str  # percent, points, multiple, money, count
    op: str  # change, points, ratio, diff, share, sum
    facts: list[Fact]
    formula: str
    period: Period | None
    base: Period | None = None
    currency: str = ""
    scale: float = 1.0

    def show(self) -> str:
        if self.op in ("change", "diff", "points"):
            sign = "+" if self.value > 0 else ""
            return sign + format_value(self.value, self.kind, self.currency, self.scale)
        return format_value(self.value, self.kind, self.currency, self.scale)

    @property
    def label(self) -> str:
        return self.formula


def _span(f: Fact) -> tuple[float, float]:
    return f.value - f.step, f.value + f.step


def _bounds(fn, *spans) -> tuple[float, float]:
    vals = []
    for combo in itertools.product(*spans):
        try:
            vals.append(fn(*combo))
        except ZeroDivisionError:
            continue
    return (min(vals), max(vals)) if vals else (float("nan"), float("nan"))


def _show(f: Fact) -> str:
    return f.show()


def _kindgroup(f: Fact) -> str:
    return "money" if f.kind in MONEYISH else f.kind


def change(a: Fact, b: Fact) -> Derived | None:
    """Percent change from a (base) to b."""
    if a.value == 0:
        return None
    fn = lambda x, y: (y - x) / abs(x) * 100
    lo, hi = _bounds(fn, _span(a), _span(b))
    v = fn(a.value, b.value)
    text = f"({_show(b)} - {_show(a)}) / {_show(a)} = {'+' if v > 0 else ''}{format_value(v, 'percent')}"
    return Derived(v, lo, hi, "percent", "change", [a, b], text, b.period, a.period)


def points(a: Fact, b: Fact) -> Derived:
    fn = lambda x, y: y - x
    lo, hi = _bounds(fn, _span(a), _span(b))
    v = fn(a.value, b.value)
    text = f"{_show(b)} - {_show(a)} = {'+' if v > 0 else ''}{format_value(v, 'points')}"
    return Derived(v, lo, hi, "points", "points", [a, b], text, b.period, a.period)


def diff(a: Fact, b: Fact) -> Derived:
    fn = lambda x, y: y - x
    lo, hi = _bounds(fn, _span(a), _span(b))
    v = fn(a.value, b.value)
    scale = max(a.scale, b.scale)
    shown = format_value(v, b.kind, b.currency or a.currency, scale if abs(v) >= scale else 1.0)
    text = f"{_show(b)} - {_show(a)} = {'+' if v > 0 else ''}{shown}"
    return Derived(v, lo, hi, b.kind, "diff", [a, b], text, b.period, a.period, b.currency or a.currency,
                   scale if abs(v) >= scale else 1.0)


def ratio(a: Fact, b: Fact) -> Derived | None:
    if a.value == 0:
        return None
    fn = lambda x, y: y / x
    lo, hi = _bounds(fn, _span(a), _span(b))
    v = fn(a.value, b.value)
    text = f"{_show(b)} / {_show(a)} = {format_value(v, 'multiple')}"
    return Derived(v, lo, hi, "multiple", "ratio", [a, b], text, b.period, a.period)


def share(part: Fact, whole: Fact) -> Derived | None:
    if whole.value == 0:
        return None
    fn = lambda x, y: x / y * 100
    lo, hi = _bounds(fn, _span(part), _span(whole))
    v = fn(part.value, whole.value)
    text = f"{_show(part)} / {_show(whole)} = {format_value(v, 'percent')}"
    return Derived(v, lo, hi, "percent", "share", [part, whole], text, part.period or whole.period)


def total(parts: list[Fact]) -> Derived:
    v = sum(f.value for f in parts)
    lo = sum(f.value - f.step for f in parts)
    hi = sum(f.value + f.step for f in parts)
    scale = max(f.scale for f in parts)
    cur = next((f.currency for f in parts if f.currency), "")
    text = " + ".join(_show(f) for f in parts) + f" = {format_value(v, parts[0].kind, cur, scale)}"
    return Derived(v, lo, hi, parts[0].kind, "sum", parts, text, parts[0].period, None, cur, scale)


# ---- period order -------------------------------------------------------------------------------------------------

def order(p: Period) -> tuple[int, int] | None:
    pos = {"Q": p.index * 3, "H": p.index * 6, "M": p.index, "FY": 12, "Y": 12}.get(p.unit)
    return (p.year, pos) if pos is not None else None


def earlier(a: Period | None, b: Period | None) -> bool:
    if a is None or b is None or a.unit != b.unit and {a.unit, b.unit} != {"Y", "FY"}:
        return False
    if (a.year == 0) != (b.year == 0):
        return False
    return order(a) < order(b)


def same_metric(f: Fact, g: Fact) -> bool:
    """Two facts about the same thing: the same label, the same kind of number."""
    return f is not g and bool(f.core) and f.core == g.core and _kindgroup(f) == _kindgroup(g)


def changes(target: Fact, facts: list[Fact]) -> list[Derived]:
    """Every change into target from an earlier period of the same metric."""
    out: list[Derived] = []
    for a in facts:
        if not same_metric(target, a) or not earlier(a.period, target.period):
            continue
        if target.kind == "percent" and a.kind == "percent":
            out.append(points(a, target))
            d = change(a, target)
            if d:
                out.append(d)
        elif _kindgroup(target) == "money":
            for d in (change(a, target), diff(a, target), ratio(a, target)):
                if d:
                    out.append(d)
        else:
            for d in (change(a, target), ratio(a, target)):
                if d:
                    out.append(d)
    return out


def shares(parts: list[Fact], wholes: list[Fact]) -> list[Derived]:
    out = []
    for p in parts:
        for w in wholes:
            if p is w or _kindgroup(p) != "money" or _kindgroup(w) != "money":
                continue
            if abs(p.value) >= abs(w.value) or p.period and w.period and p.period != w.period:
                continue
            if p.currency and w.currency and p.currency != w.currency:
                continue
            d = share(p, w)
            if d:
                out.append(d)
    return out


def sums(facts: list[Fact], most: int = 3) -> list[Derived]:
    out = []
    pool = [f for f in facts if _kindgroup(f) == "money"]
    for n in range(2, most + 1):
        for combo in itertools.combinations(pool, n):
            if len({(f.period.label() if f.period else "") for f in combo}) > 1:
                continue
            if len({frozenset(f.core) for f in combo}) < n:
                continue
            out.append(total(list(combo)))
    return out
