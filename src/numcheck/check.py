"""Check every number in a text against the sources.

Each number gets one verdict:

- found: a source states it, for the same thing and the same period;
- derived: it follows from source figures, and the formula is shown;
- contradicted: the sources give this figure, and it's different; the reason
  says what most likely went wrong (another period's figure, another metric's,
  off by a thousand, percent where it should be points, the wrong base, the
  wrong direction, a qualifier that doesn't hold, rounded too far);
- unsupported: nothing in the sources speaks to it.

Years and small counts written as words ("two regions") are skipped.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import context, derive, periods
from .context import Claim
from .derive import Derived
from .numbers import format_value
from .periods import Period
from .source import Fact, Sources

MODIFIERS = set("""adjusted organic underlying normalized normalised pro forma constant currency recurring non gaap ifrs
diluted basic gross net operating free core like comparable same store segment segmental unit annualized annualised
trailing run rate cumulative average median peak""".split())
FOUND, DERIVED, CONTRADICTED, UNSUPPORTED, SKIPPED = "found", "derived", "contradicted", "unsupported", "skipped"
MONEYISH = {"money", "count"}

REASONS = {
    "period": "another period's figure",
    "metric": "another metric's figure",
    "scale": "off by a factor of a thousand or more",
    "currency": "wrong currency",
    "points": "percent and percentage points mixed up",
    "base": "measured against the wrong base",
    "direction": "wrong direction",
    "qualifier": "the qualifier doesn't hold",
    "digits": "digits swapped",
    "rounding": "rounded too far",
    "value": "a different figure",
}


@dataclass
class Result:
    claim: Claim
    verdict: str
    message: str = ""
    reason: str = ""  # for contradicted: a key of REASONS
    evidence: list = field(default_factory=list)  # Facts behind the verdict
    formula: str = ""
    expected: str = ""

    @property
    def text(self) -> str:
        return self.claim.q.text

    @property
    def line(self) -> int:
        return self.claim.line

    def to_dict(self) -> dict:
        return {
            "text": self.text, "line": self.line, "verdict": self.verdict, "reason": self.reason,
            "message": self.message, "formula": self.formula, "expected": self.expected,
            "period": self.claim.period.label() if self.claim.period else None,
            "sentence": re.sub(r"\s+", " ", self.claim.sentence.text.strip()),
            "evidence": [{"label": f.label, "value": f.show(), "where": f.where} for f in self.evidence],
        }


# ---- relevance: is this fact about what the claim is about? ----------------------------------------------------------

def group(kind: str) -> str:
    return "money" if kind in MONEYISH else kind


class Index:
    def __init__(self, sources: Sources):
        self.facts = sources.facts
        df: dict[str, int] = {}
        for f in self.facts:
            for w in f.words:
                df[w] = df.get(w, 0) + 1
        n = max(1, len(self.facts))
        self.idf = {w: math.log(1 + n / c) for w, c in df.items()}
        self.unseen = math.log(1 + n)
        self.cores: dict[str, set[str]] = {}  # kind group -> every label word of facts of that kind
        for f in self.facts:
            self.cores.setdefault(group(f.kind), set()).update(f.core)
        self.vocabulary = sources.vocabulary | set(df)

    def w(self, word: str) -> float:
        return self.idf.get(word, self.unseen)

    def relevance(self, words: dict[str, float], f: Fact) -> tuple[float, float]:
        """(score, cover): cover is how much of the fact's own label the claim names; score mixes it
        with how much of the claim's context the fact accounts for."""
        core = f.core or set(f.words)
        total = sum(self.w(x) for x in core) or 1.0
        cover = sum(self.w(x) for x in core if words.get(x, 0) >= 0.12) / total
        known = {x: v for x, v in words.items() if x in self.idf}  # a word no fact uses can't tell facts apart
        ctotal = sum(v * self.w(x) for x, v in known.items()) or 1.0
        ccover = sum(v * self.w(x) for x, v in known.items() if x in f.words) / ctotal
        return 0.6 * cover + 0.4 * ccover, cover

    def blockers(self, c: Claim, f: Fact, names: bool = True) -> list[str]:
        """Strong words of the claim that point away from this fact: another row's label ('Europe'), or a
        name or qualifier the sources never mention ('EBITDA', 'adjusted')."""
        out = []
        for x, v in c.words.items():
            if v < 0.45 or x in f.words:
                continue
            if x in self.cores.get(group(f.kind), ()) or names and x not in self.vocabulary and (x in c.names or x in MODIFIERS):
                out.append(x)
        return out


# ---- matching values ---------------------------------------------------------------------------------------------

def claim_range(c: Claim) -> tuple[float, float]:
    q = c.q
    v, step = q.value, max(q.step, abs(q.value) * 1e-9)
    if c.cue == "change" and c.direction < 0 and q.kind in ("percent", "points", "money", "count") and v > 0:
        v = -v
    mag = abs(v)
    if q.qualifier == "about":
        d = max(step, 0.05 * mag)
        return v - d, v + d
    if q.qualifier == "nearly":
        return (v - max(2 * step, 0.1 * mag), v) if v >= 0 else (v, v + max(2 * step, 0.1 * mag))
    band = max(2 * step, 0.25 * mag) if q.kind != "multiple" else math.inf  # "more than doubled": any multiple above 2
    if q.qualifier in ("over", "at least"):
        return (v, v + band) if v >= 0 else (v - band, v)
    if q.qualifier in ("under", "up to"):
        return (v - band, v) if v >= 0 else (v, v + band)
    return v - step, v + step


def overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Do two intervals meet? Ends count: 4.225 billion is within rounding of 4.22 billion."""
    eps = 1e-9 * max(1.0, abs(a[0]), abs(a[1]), abs(b[0]), abs(b[1]))
    return a[0] <= b[1] + eps and b[0] <= a[1] + eps


def fact_range(f, claim_step: float = 0.0) -> tuple[float, float]:
    """A derived value's interval; a stated figure's own value, widened only when the source wrote it less
    precisely than the claim ('4.2 billion' in the source, '4,213 million' in the text)."""
    if isinstance(f, Derived):
        return f.lo, f.hi
    slack = f.step if f.step > claim_step else 0.0
    return f.value - slack, f.value + slack


def kinds_ok(c: Claim, kind: str, currency: str = "", countable: bool = False) -> bool:
    k = c.q.kind
    if k in MONEYISH and kind in MONEYISH:
        if c.q.currency and countable:
            return False  # "$450,000" is not a headcount
        return not (c.q.currency and currency and c.q.currency != currency)
    return k == kind


def fits(c: Claim, f) -> bool:
    return kinds_ok(c, f.kind, getattr(f, "currency", ""), getattr(f, "countable", False))


def signed_match(c: Claim, f) -> bool:
    """The claim's value against a fact or derived value. A change whose direction the text doesn't
    give matches either sign."""
    lo, hi = claim_range(c)
    fr = fact_range(f, c.q.step)
    if overlaps((lo, hi), fr):
        return True
    if c.cue == "change" and c.direction == 0 and isinstance(f, Derived) and f.op in ("change", "points", "diff"):
        return overlaps((-hi, -lo), fr)
    return False


def period_fit(c: Claim, p: Period | None) -> float:
    """1 for the same period, 0 for a clearly different one, in between when one side doesn't say."""
    if c.period is None or p is None:
        return 0.85
    if c.period == p:
        return 1.0
    return 0.9 if periods.compatible(c.period, p) else 0.0


# ---- checking ----------------------------------------------------------------------------------------------------

FOUND_AT = 0.3


class Checker:
    def __init__(self, sources: Sources):
        self.sources = sources
        names = {w for e in sources.entities for w in context.content_words(e)}
        for f in sources.facts:  # the company's name is on every page; it says nothing about which figure this is
            for w in names - f.core:
                f.words.pop(w, None)
        self.index = Index(sources)

    def check_text(self, text: str) -> list[Result]:
        out = []
        for c in context.claims(text):
            self._drop_entity_words(c)
            out.append(self.check(c))
        return out

    def _drop_entity_words(self, c: Claim) -> None:
        """'Varcal Software reported revenue of ...': the company's name is not a metric, even when a segment
        is also called Software."""
        text = c.sentence.text
        for name in self.sources.entities:
            if name not in text:
                continue
            rest = text.replace(name, " ")
            keep = set(context.content_words(rest))
            for w in context.content_words(name):
                if w not in keep:
                    c.words.pop(w, None)

    def check(self, c: Claim) -> Result:
        q = c.q
        if q.kind == "year" or (q.words and q.kind == "count" and abs(q.value) <= 12):
            return Result(c, SKIPPED, "a year or a small count, not checked")
        ix = self.index
        scored = []
        for f in ix.facts:
            score, cover = ix.relevance(c.words, f)
            scored.append((score * period_fit(c, f.period), score, cover, f))
        scored.sort(key=lambda t: -t[0])

        # 1. stated in a source
        direct = [(s, f) for s, raw, cover, f in scored
                  if s >= FOUND_AT and fits(c, f) and signed_match(c, f)
                  and not ix.blockers(c, f, names=False)]
        if direct and not (c.cue == "change" and q.kind in MONEYISH and not self._is_change_fact(direct[0][1])):
            f = direct[0][1]
            res = Result(c, FOUND, f"{f.label}: {f.show()}", evidence=[f])
            return self._direction_check(c, res, f, scored) or res

        # 2. derived from source figures
        derived = self._derivations(c, scored)
        good = [d for rel, d in derived if rel >= FOUND_AT and kinds_ok(c, d.kind, d.currency) and signed_match(c, d)]
        if good:
            d = good[0]
            return Result(c, DERIVED, d.formula, evidence=d.facts, formula=d.formula)

        # 3. the sources give this figure, and it's different
        expected = self._expected(c, scored, derived)
        if expected is not None:
            reason, why = self._diagnose(c, expected, scored, derived)
            shown = expected.show()
            if isinstance(expected, Fact):
                msg = f"the sources give {shown} ({expected.label})"
            else:
                msg = f"the sources imply {shown} ({self._derived_label(expected)})"
            if why:
                msg += f"; {why}"
            ev = expected.facts if isinstance(expected, Derived) else [expected]
            return Result(c, CONTRADICTED, msg, reason, ev, expected.formula if isinstance(expected, Derived) else "", shown)

        # 4. nothing speaks to it
        near = [f for s, raw, cover, f in scored[:3] if raw >= 0.2]
        msg = "no source states or implies this"
        same = [f for s, raw, cover, f in scored if fits(c, f) and signed_match(c, f)]
        if same:
            msg += f"; the same number appears for {same[0].label}"
        elif near:
            msg += "; closest: " + "; ".join(f"{f.label}: {f.show()}" for f in near[:2])
        missing = [w for w, v in c.words.items() if v >= 0.45 and w not in ix.vocabulary]
        if missing and not same:
            msg += f" (the sources never mention {', '.join(repr(w) for w in missing[:3])})"
        return Result(c, UNSUPPORTED, msg, evidence=same[:1])

    # -- helpers --

    @staticmethod
    def _is_change_fact(f: Fact) -> bool:
        return bool(re.search(r"\b(?:change|increase|decrease|growth|delta|diff)", f.label, re.I) or
                    context.CHANGE.search(f.label.strip('"')))

    def _strong(self, c: Claim, scored, need_period: bool = True) -> list[Fact]:
        """Facts the claim is clearly about: every word of their label named, nothing pointing elsewhere,
        and the claim's period (when the claim has one)."""
        out = []
        for s, raw, cover, f in scored:
            if cover < 0.99 or raw < 0.45 or self.index.blockers(c, f):
                continue
            if need_period and c.period is not None and f.period is not None and c.period != f.period:
                if not (periods.compatible(c.period, f.period) and (c.period.year == 0 or f.period.year == 0)):
                    continue
            out.append(f)
        return out

    def _derivations(self, c: Claim, scored) -> list[tuple[float, Derived]]:
        q = c.q
        out: list[tuple[float, Derived]] = []
        rel = {id(f): s for s, raw, cover, f in scored}
        raw_rel = {id(f): raw for s, raw, cover, f in scored}
        top = [f for s, raw, cover, f in scored[:24] if raw >= 0.2]
        facts = self.index.facts
        if c.cue == "change" or q.kind in ("points", "multiple") or (q.kind in MONEYISH and c.cue == "change"):
            for b in top:
                if b.period is None or period_fit(c, b.period) == 0.0:
                    continue
                for d in derive.changes(b, facts):
                    if not self._base_ok(c, d):
                        continue
                    out.append((min(rel[id(b)], raw_rel.get(id(d.facts[0]), 0)), d))
        if q.kind == "percent" and c.cue in ("share", "level"):
            of = self._of_words(c)
            wholes = [f for f in facts if f.kind in MONEYISH and f.core and (
                (of and f.core <= of | {"total", "group"}) or re.search(r"\btotal\b", f.label, re.I) and (not of or of & f.core))]
            parts = [f for s, raw, cover, f in scored if cover >= 0.99 and f.kind in MONEYISH and period_fit(c, f.period) > 0
                     and not set(self.index.blockers(c, f, names=False)) - of]  # "of revenue" names the whole, not the part
            if "margin" in c.words:
                kind = {w for w, v in c.words.items() if v >= 0.3 and w != "margin"}
                wholes += [f for f in facts if f.core - {"net", "total"} == {"revenue"} and f not in wholes]  # net sales
                parts += [f for f in facts if f.kind in MONEYISH and f.core and f.core - {"income"} <= kind
                          and f.core & kind and period_fit(c, f.period) > 0 and f not in parts]  # EBIT margin, operating margin
            for d in derive.shares(parts, wholes):
                out.append((max(rel[id(d.facts[0])], 0.5 if "margin" in c.words else 0), d))
        if q.kind in MONEYISH and c.cue == "sum":
            pool = [f for s, raw, cover, f in scored if raw >= 0.3 and f.kind in MONEYISH and period_fit(c, f.period) > 0][:8]
            for d in derive.sums(pool):
                out.append((min(rel[id(f)] for f in d.facts), d))
        if q.kind in MONEYISH and c.period is not None and c.period.unit in ("Y", "FY") and c.period.year \
                and c.cue in ("level", "sum"):
            d = self._year_total(c, scored)
            if d:
                out.append(d)
        out.sort(key=lambda t: -t[0])
        return out

    def _year_total(self, c: Claim, scored) -> tuple[float, Derived] | None:
        """A full-year figure from the four quarters (or two halves) of the same metric."""
        for s, raw, cover, f in scored:
            if cover < 0.99 or raw < 0.3 or f.period is None or f.period.unit not in ("Q", "H") or \
                    f.period.year != c.period.year or self.index.blockers(c, f, names=False):
                continue
            parts: dict[int, Fact] = {}
            for g in self.index.facts:
                if (g is f or derive.same_metric(f, g)) and g.period and g.period.unit == f.period.unit and \
                        g.period.year == c.period.year:
                    parts.setdefault(g.period.index, g)
            if len(parts) == (4 if f.period.unit == "Q" else 2):
                d = derive.total([parts[k] for k in sorted(parts)])
                d.period = c.period
                return raw, d
        return None

    def _base_ok(self, c: Claim, d: Derived) -> bool:
        target, base = d.period, d.base
        if base is None:
            return False
        if c.base is not None:
            return base == c.base or periods.compatible(base, c.base) and (base.year == 0 or c.base.year == 0)
        if c.lag and target is not None:
            return base == target.previous(c.lag)
        if target is not None:
            return base in (target.previous("yoy"), target.previous("seq"))
        return True

    def _of_words(self, c: Claim) -> set[str]:
        """'62% of total revenue' -> {revenue}: what the share is a share of."""
        s = c.sentence.text
        end = c.q.end - c.sentence.start
        m = re.match(r"\s*of\s+([^.;,()]{1,50})", s[end:])
        if not m:
            return set()
        phrase = m.group(1)
        for p in reversed(periods.find(phrase)):
            phrase = phrase[:p.start] + " " + phrase[p.end:]
        phrase = re.split(r"\b(?:in|for|during|at|as|by|while|and|from|compared|versus|vs)\b", phrase)[0]
        return set(context.content_words(phrase)[:3])

    def _expected(self, c: Claim, scored, derived):
        """What the sources say this number should be, if they clearly say it."""
        q = c.q
        strong = self._strong(c, scored)
        if c.period is None and len({f.period for f in strong}) > 1:
            return None  # the claim doesn't say which period, and the sources have several
        if c.cue == "change" or q.kind in ("points", "multiple"):
            want = {"percent": "change", "points": "points", "multiple": "ratio"}.get(q.kind, "diff")
            for f in strong:
                if self._is_change_fact(f) and fits(c, f) and period_fit(c, f.period) > 0:
                    return f
            for f in strong:
                if f.period is None or period_fit(c, f.period) == 0 or self._is_change_fact(f):
                    continue
                cands = [d for d in derive.changes(f, self.index.facts) if d.op == want and self._base_ok(c, d)]
                if cands:
                    return self._prefer_lag(c, cands)
            return None
        if c.cue == "share" and q.kind == "percent":
            direct = [f for f in strong if f.kind == "percent"]
            if direct:
                return direct[0]
            for rel, d in derived:
                if d.op == "share" and d.facts[0] in strong:
                    return d
            return None
        for rel, d in derived:
            if d.op == "sum" and d.period == c.period and d.facts[0].period != c.period:
                return d  # a full year made of its quarters
        if c.cue == "sum":
            return None  # which parts were added is rarely clear enough to contradict
        for f in strong:
            if group(f.kind) == group(q.kind) and not (q.currency and f.countable):  # a currency swap is diagnosed
                if c.period is None or f.period is None or period_fit(c, f.period) > 0:
                    if f.period is None and c.period is not None and self._periods_of(f) > 1:
                        continue
                    return f
        return None

    def _periods_of(self, f: Fact) -> int:
        return len({g.period for g in self.index.facts if derive.same_metric(f, g)} | {f.period})

    @staticmethod
    def _prefer_lag(c: Claim, cands: list[Derived]) -> Derived:
        if c.lag or c.base:
            return cands[0]
        yoy = [d for d in cands if d.period is not None and d.base == d.period.previous("yoy")]  # the usual default
        return (yoy or cands)[0]

    @staticmethod
    def _derived_label(d: Derived) -> str:
        f = d.facts[-1]
        name = f.label.rsplit(",", 1)[0] if f.period else f.label
        work = d.formula.rsplit(" = ", 1)[0]
        if d.op in ("change", "points", "diff", "ratio") and d.base and d.period:
            return f"{name}, {d.base.label()} to {d.period.label()}: {work}"
        return work

    def _diagnose(self, c: Claim, expected, scored, derived) -> tuple[str, str]:
        q = c.q
        lo, hi = claim_range(c)
        e = expected.value
        ix = self.index
        metric = expected.facts[-1] if isinstance(expected, Derived) else expected

        # direction: the right size, the wrong way
        if c.cue == "change" and c.direction != 0 and overlaps((-hi, -lo), fact_range(expected)):
            return "direction", f"it went {'up' if e > 0 else 'down'}, not {'down' if e > 0 else 'up'}"
        # scale: off by a thousand, a million
        for factor, name in ((1e3, "a thousand"), (1e6, "a million"), (1e9, "a billion")):
            for f2, word in ((factor, "too large"), (1 / factor, "too small")):
                if overlaps((lo / f2, hi / f2), fact_range(expected)):
                    return "scale", f"the claim is {name} times {word}: check the units ({q.text})"
        # currency
        cur = getattr(expected, "currency", "")
        if q.currency and cur and q.currency != cur and overlaps((lo, hi), fact_range(expected)):
            return "currency", f"the source figure is in {cur}, not {q.currency}"
        # percent vs points
        if isinstance(expected, Derived) and expected.op in ("change", "points"):
            other = "points" if expected.op == "change" else "change"
            for d in derive.changes(expected.facts[-1], ix.facts):
                if d.op == other and d.base == expected.base and (overlaps((lo, hi), fact_range(d)) or
                                                                   overlaps((-hi, -lo), fact_range(d))):
                    if other == "points":
                        return "points", (f"that's the move in percentage points ({d.show()}); as a percent change "
                                          f"it's {expected.show()}")
                    return "points", f"that's the percent change ({d.show()}), not percentage points ({expected.show()})"
        # base: yoy vs qoq
        if isinstance(expected, Derived) and expected.op in ("change", "points", "diff", "ratio"):
            target = expected.period
            usual = {target.previous("yoy"), target.previous("seq")} if target else set()
            for d in derive.changes(expected.facts[-1], ix.facts):
                if d.op == expected.op and d.base != expected.base and d.base in usual and signed_match(c, d):
                    return "base", f"{q.text} matches the change from {d.base.label()} instead ({d.show()})"
        def other_period(exact: bool):
            for s_, raw, cover, f in scored:
                if f is metric or not derive.same_metric(metric, f) or f.period == metric.period:
                    continue
                if fits(c, f) and isinstance(expected, Fact) and \
                        (same(f) if exact else signed_match(c, f)):
                    return "period", f"{q.text} is the {f.period.label() if f.period else 'other period'} figure"
            return None

        def other_metric(exact: bool):
            for s_, raw, cover, f in scored:
                if f is metric or derive.same_metric(metric, f) or raw < 0.1 or period_fit(c, f.period) == 0:
                    continue
                if fits(c, f) and (same(f) if exact else signed_match(c, f)):
                    return "metric", f"{q.text} is {f.label}"
            return None

        def same(f: Fact) -> bool:  # the claim writes exactly this figure
            return abs(f.value - q.value) <= 1e-6 * max(1.0, abs(f.value))

        # another period's or another metric's exact figure
        found = other_period(True) or other_metric(True)
        if found:
            return found
        # a qualifier that doesn't hold, or rounding to the wrong side: the claim is right next to the figure
        if q.qualifier and abs(e - q.value) <= max(2 * q.step, 0.05 * abs(e)):
            return "qualifier", f"'{q.qualifier} {q.text}' doesn't hold for {expected.show()}"
        if not q.qualifier and q.step and abs(e - q.value) <= 2 * q.step and not isinstance(expected, Derived):
            return "rounding", f"{expected.show()} doesn't round to {q.text}"
        # another period's or metric's figure, rounded
        found = other_period(False)
        if found:
            return found
        if isinstance(expected, Derived):
            for d in derived:
                d = d[1]
                if d.op == expected.op and derive.same_metric(d.facts[-1], expected.facts[-1]) and \
                        d.period != expected.period and signed_match(c, d):
                    return "period", f"{q.text} is the change to {d.period.label() if d.period else 'another period'}"
        found = other_metric(False)
        if found:
            return found
        # digits swapped
        digits = lambda s: sorted(ch for ch in s if ch.isdigit())
        decimals = len(q.text.split(".")[1].rstrip("%")) if "." in q.text and q.text.split(".")[1][:1].isdigit() else 0
        exp_text = f"{abs(e) / (q.scale or 1):.{min(decimals, 4)}f}" if q.kind in MONEYISH else f"{abs(e):.{min(decimals, 4)}f}"
        if digits(q.text) == digits(exp_text) and len(digits(q.text)) > 1:
            return "digits", "the same digits in a different order"
        # rounded too far: the claim is written more coarsely than the source, and lands on the wrong side
        source_step = expected.step if isinstance(expected, Fact) else (expected.hi - expected.lo) / 2
        if e and abs(q.value - e) / abs(e) <= 0.1 and q.step > source_step:
            return "rounding", f"{expected.show()} doesn't round to {q.text}"
        return "value", ""

    def _direction_check(self, c: Claim, res: Result, f: Fact, scored) -> Result | None:
        """'Revenue fell to $4.2 billion' when it rose: the number is right, the direction isn't."""
        if c.cue != "level" or c.direction == 0 or f.period is None or c.role:
            return None
        base = c.base or c.sentence_base or (f.period.previous(c.lag) if c.lag else None)
        if base is None:
            sib = [s for s in c.siblings if s.role == "base" and s.period is not None]
            base = sib[0].period if sib else None
        if base is None:
            return None
        before = [g for g in self.index.facts if derive.same_metric(f, g) and g.period == base]
        if not before:
            return None
        moved = f.value - before[0].value
        if moved == 0 or (moved > 0) == (c.direction > 0):
            return None
        word = "rose" if moved > 0 else "fell"
        return Result(c, CONTRADICTED, f"{f.label} is right, but it {word} from {before[0].show()} in {base.label()}",
                      "direction", [before[0], f], expected=f.show())


@dataclass
class Report:
    results: list[Result]
    name: str = "text"

    def counts(self) -> dict[str, int]:
        out = {k: 0 for k in (FOUND, DERIVED, CONTRADICTED, UNSUPPORTED, SKIPPED)}
        for r in self.results:
            out[r.verdict] += 1
        return out

    @property
    def problems(self) -> list[Result]:
        return [r for r in self.results if r.verdict in (CONTRADICTED, UNSUPPORTED)]

    def to_dict(self, only_problems: bool = False) -> dict:
        shown = self.problems if only_problems else self.results
        return {"name": self.name, "counts": self.counts(), "ok": not self.problems,
                "results": [r.to_dict() for r in shown]}

    def format_text(self, only_problems: bool = False, color: bool = False) -> str:
        """One line per number: where, the number, the verdict, and why."""
        paint = {CONTRADICTED: "\033[31m", UNSUPPORTED: "\033[33m", FOUND: "\033[32m", DERIVED: "\033[32m",
                 SKIPPED: "\033[2m"} if color else {}
        reset = "\033[0m" if color else ""
        lines = [self.name]
        shown = self.problems if only_problems else self.results
        width = min(22, max([len(r.text) for r in shown] + [6]))
        for r in shown:
            verdict = r.verdict.upper() if r.verdict in (CONTRADICTED, UNSUPPORTED) else r.verdict
            text = r.text if len(r.text) <= width else r.text[:width - 1] + "…"
            lines.append(f"  line {r.line:<4} {text:<{width}}  {paint.get(r.verdict, '')}{verdict:<12}{reset} {r.message}")
            if r.reason:
                lines.append(f"  {'':<{width + 10}}  {'':<12} ({REASONS[r.reason]})")
            if r.verdict == FOUND and r.evidence:
                lines.append(f"  {'':<{width + 10}}  {'':<12} {r.evidence[0].where}")
        c = self.counts()
        lines.append(", ".join(f"{n} {k}" for k, n in c.items() if n or k in (CONTRADICTED, UNSUPPORTED)))
        return "\n".join(lines)


def check(text: str, sources: Sources, name: str = "text") -> Report:
    return Report(Checker(sources).check_text(text), name)
