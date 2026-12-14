"""What each number is about: the words around it, the period it belongs to, and
whether it states a level, a change, a share or a total."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from . import numbers, periods
from .numbers import Quantity
from .periods import Period

STOP = set("""
a an the and or but if of to in on at by for from with without as is are was were be been being has have had do does did
this that these those it its it's their there they them we our you your he she his her i me my not no nor so than then too very
can could may might must shall should will would also just only about over under into onto out up down off per via vs versus
which who whom whose what when where while during after before since until through across between among against within
each every all any both either neither some such more most less least other another same own new
rose rise risen rises rising increased increase increases increasing grew grow grows growth growing up climbed climb jumped
jump gained gain higher improved improve expanded expand added fell fall fallen falls falling decreased decrease decreases
declined decline declines dropped drop down slipped slip lower shrank shrink contracted contract lost reduced reduce reduction
cut cuts reached reach reaching totaled totalled total came come stood stand was compared compare year quarter period
percent per cent points point basis times about approximately around roughly nearly almost over above below under least most
million billion thousand trillion bn mn k m b usd eur gbp jpy dollars euros pounds company report reported reports said says
percentage bps bp pp ppt pts generated generate accounted account earlier later ago end ended ending inc ltd corp plc llc
together combined compared reported posted recorded delivered saw came made making represented represent contributed
prior previous last first second third fourth half years quarters month months fiscal annual annually sequential sequentially
january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec
one two three four five six seven eight nine ten twenty thirty forty fifty hundred dozen doubled tripled halved twice
while whereas meanwhile however also respectively pct total overall consolidated record strong solid healthy robust
brought bring brings bringing served serve serves serving had having stood stands ended came comes reached reaches topped
tops exceeded exceeds surpassed made makes accounted accounts contributed contributes generated generates delivered posted
amounted amounts numbered totaled totalled totaling totalling hit hits saw sees averaged averages roughly respectively
""".split())

SYNONYMS = {
    "sales": "revenue", "turnover": "revenue", "revenues": "revenue", "topline": "revenue",
    "profit": "income", "profits": "income", "earnings": "income",
    "expenses": "expense", "costs": "expense", "cost": "expense", "spending": "expense", "spend": "expense", "opex": "expense",
    "staff": "employee", "headcount": "employee", "employees": "employee", "workforce": "employee", "people": "employee",
    "clients": "customer", "customers": "customer", "accounts": "customer",
    "users": "user", "subscribers": "subscriber", "members": "member",
    "margins": "margin", "rates": "rate",
}

WORD = re.compile(r"[A-Za-z][A-Za-z&'’-]*")
CHANGE = re.compile(r"\b(?:rose|rise|risen|rises|rising|increased?|increases|increasing|grew|grow|grows|growing|growth|"
                    r"up|climbed|climbs|jumped|jumps|gained|gains|higher|improved|improves|expanded|expands|added|adds|"
                    r"fell|fall|fallen|falls|falling|decreased?|decreases|declined?|declines|declining|dropped|drops|down|"
                    r"slipped|slips|lower|shrank|shrinks|contracted|contracts|lost|reduced|reduction|cut|"
                    r"change|changed|swing|swung|improvement|better|worse|worsened|worsens|deteriorated|weakened|"
                    r"strengthened)\b", re.I)
# words that say a change was good or bad, not which way the number moved: a falling cost ratio "improved"
EVALUATIVE = re.compile(r"\b(?:improved|improves|improving|improvement|better|worse|worsened|worsens|deteriorated|"
                        r"weakened|strengthened)\b", re.I)
CHANGE_NOUN = re.compile(r"\b(?:increase|rise|growth|gain|jump|improvement|decrease|decline|drop|fall|reduction|cut|"
                         r"change|contraction|expansion)\s+of\s*(?:about|around|approximately|roughly|nearly|almost|over|"
                         r"more\s+than|some)?\s*$", re.I)
DOWN = re.compile(r"\b(?:fell|fall|fallen|falls|falling|decreased?|decreases|declined?|declines|declining|dropped|drops|down|"
                  r"slipped|slips|lower|shrank|shrinks|contracted|contracts|lost|reduced|reduction|cut)\b", re.I)
LEVEL = re.compile(r"\b(?:to|at|reached|reaching|totaled|totalled|totaling|totalling|of|was|were|is|stood|came\s+in|hit|"
                   r"amounted|ended)\s*(?:about|around|approximately|roughly|nearly|almost|over|more\s+than|some|just\s+over|"
                   r"just\s+under|under|below|above)?\s*$", re.I)
SHARE = re.compile(r"\b(?:share|accounted\s+for|accounts\s+for|made\s+up|makes\s+up|represented|represents|comprised|"
                   r"comprises|contributed|contributes|came\s+from|portion|proportion)\b", re.I)
PHRASAL = re.compile(r"\b(?:made|makes|make|making|took|takes|take|taking|ended|ends|set|sets|picked|picks|"
                     r"broke|breaks|summed|sums|adds|added|added|shut|backed|backs)\s+(?:up|down)\b", re.I)
SUM = re.compile(r"\b(?:combined|together|altogether|in\s+total|in\s+aggregate|jointly|sum)\b", re.I)
FROM = re.compile(r"\b(?:from|compared\s+(?:with|to)|versus|vs\.?|against|over|than)\s*$", re.I)


def stem(word: str) -> str:
    w = re.sub(r"['’]s$", "", word.lower()).strip("'’-")
    w = SYNONYMS.get(w, w)
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    return SYNONYMS.get(w, w)


def content_words(text: str) -> list[str]:
    return [stem(w) for w in WORD.findall(text) if w.lower() not in STOP and len(w) > 1 and stem(w) not in STOP]


@dataclass
class Sentence:
    text: str
    start: int
    end: int
    line: int = 0


ABBREVIATIONS = {"inc", "ltd", "co", "corp", "llc", "plc", "mr", "ms", "mrs", "dr", "st", "vs", "approx", "no", "p", "pp",
                 "e.g", "i.e", "etc", "fig", "est", "u.s", "u.k", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep",
                 "sept", "oct", "nov", "dec"}
_BOUNDARY = re.compile(r"[.!?](?=\s+[A-Z(“\"'‘]|\s*$)|\n\s*\n|\n(?=\s*(?:[-*•#|]|\d+[.)]\s))|(?m:^[ \t]*#[^\n]*\n)")


def sentences(text: str) -> list[Sentence]:
    """Split on sentence ends and list items, never inside 4.2 or after Inc., vs. and the like."""
    out: list[Sentence] = []
    start = 0
    for m in _BOUNDARY.finditer(text):
        if m.group(0) == ".":
            word = re.search(r"([A-Za-z][A-Za-z.]*)$", text[start:m.start()])
            single = len(word.group(1)) == 1 if word else False
            if single and re.search(r"\d$", text[start:m.start() - 1]):
                single = False  # "$1,200m." ends a sentence
            if word and (word.group(1).lower() in ABBREVIATIONS or single):
                continue
        end = m.end()
        if text[start:end].strip():
            out.append(Sentence(text[start:end], start, end))
        start = end
    if text[start:].strip():
        out.append(Sentence(text[start:], start, len(text)))
    return out


@dataclass
class Claim:
    """A number in the text being checked, with what it's about."""
    q: Quantity
    sentence: Sentence
    words: dict[str, float]  # content word -> weight (closer words weigh more)
    period: Period | None
    base: Period | None  # the period a change is measured from: "from Q2", "compared with 2024"
    lag: str  # yoy or qoq
    cue: str  # level, change, share, sum
    direction: int  # +1, -1 or 0 when the text doesn't say
    role: str = ""  # "base" for the starting value of a change: "up from $3.5bn"
    period_said: bool = True  # False when the period was carried over from an earlier sentence or heading
    names: set[str] = field(default_factory=set)  # capitalised words and acronyms near it: Europe, EBITDA
    sentence_base: Period | None = None  # a base named anywhere in the sentence: "..., compared with Q3 2024"
    siblings: list["Claim"] = field(default_factory=list)

    @property
    def line(self) -> int:
        return self.sentence.line + self.sentence.text.count("\n", 0, self.q.start - self.sentence.start)


FROM_WORD = re.compile(r"(?:(?<=% )|(?<=points )|(?<=bps ))on\b|\b(?:from|since|compared\s+(?:with|to)|versus|vs\.?|against|"
                       r"(?<!more )(?<!less )(?<!fewer )(?<!rather )(?<!other )than)\b", re.I)
EARLIER = re.compile(r"^\W{0,3}(?:in\s+|for\s+)?(?:the\s+)?(?:(?P<y>a\s+year\s+(?:earlier|ago|before)|last\s+year|"
                     r"(?:the\s+)?(?:prior|previous|preceding)\s+year|(?:the\s+)?same\s+(?:quarter|period|month)\s+(?:a\s+year\s+"
                     r"(?:earlier|ago)|last\s+year))|(?P<q>(?:the\s+)?(?:prior|previous|preceding|last)\s+quarter|a\s+quarter\s+"
                     r"(?:earlier|ago)))", re.I)
HEADING = re.compile(r"^\s*(?:#{1,6}\s+.*|[A-Z][^\n.!?]{0,80}:?)\s*$")


_HANDOVER = re.compile(r",\s|;|\s(?:and|while|but|whereas|compared\s+(?:with|to)|versus|vs\.?)\s")


def _owners(text: str, spans: list[tuple[int, int]]) -> list[int]:
    """Where each number's words end. Words before a number are its subject ('Net income of $301 million');
    between two numbers, a comma, semicolon or 'and' hands over to the next one, and a trailing
    'of revenue' stays with the number before it. Returns the cut positions between consecutive numbers."""
    cuts = []
    for (a1, b1), (a2, b2) in zip(spans, spans[1:]):
        seg = text[b1:a2]
        m = _HANDOVER.search(seg)
        if m:
            cuts.append(b1 + m.start())
            continue
        lead = re.match(r"\s*of\s+(?:the\s+)?(?:total\s+)?[A-Za-z&'’-]+", seg)
        cuts.append(b1 + (lead.end() if lead else 0))
    return cuts


def _weights(text: str, at: int, end: int, skip: list[tuple[int, int]] = (), factor=None) -> dict[str, float]:
    """Content words of a sentence, weighted by how close they are to the number (at:end).
    Words inside other numbers or period mentions (skip) are not context; factor(pos) scales down
    words that belong to another number in the sentence."""
    out: dict[str, float] = {}
    for m in WORD.finditer(text):
        if any(a <= m.start() < b for a, b in skip) or at <= m.start() < end:
            continue
        w = m.group(0)
        if w.lower() in STOP:
            continue
        s = stem(w)
        if s in STOP or len(s) < 2:
            continue
        gap = text[m.end():at] if m.end() <= at else text[end:m.start()]
        dist = len(WORD.findall(gap)) + len(re.findall(r"\d[\d,.]*", gap))
        if re.search(r"[;:]|,\s+(?:while|and|but|whereas)\b|\bwhile\b|\bwhereas\b", gap):
            dist += 6  # another clause
        weight = 1.0 / (1.0 + dist / 3.0)
        if factor is not None:
            weight *= factor(m.start())
        out[s] = max(out.get(s, 0.0), weight)
    return out


def claims(text: str) -> list[Claim]:
    """Every number in text, read with its context. Sentences without a period of their own
    take the last one mentioned before them (a heading, or the previous sentence)."""
    mentions = periods.find(text)
    _fill_years(mentions)
    spans = [(m.start, m.end) for m in mentions]
    qs = numbers.find(text, spans)
    out: list[Claim] = []
    carried: Period | None = None
    subject: dict[str, float] = {}
    for sent in sentences(text):
        sent.line = text.count("\n", 0, sent.start) + 1
        inside = [q for q in qs if sent.start <= q.start < sent.end]
        sent_mentions = [m for m in mentions if sent.start <= m.start < sent.end]
        sent_lag = periods.relative(sent.text)
        names = _names(sent.text)
        skip = [(q.start - sent.start, q.end - sent.start) for q in inside]
        skip += [(m.start - sent.start, m.end - sent.start) for m in sent_mentions]
        group: list[Claim] = []
        spans = [(q.start - sent.start, q.end - sent.start) for q in inside]
        cuts = _owners(sent.text, spans)
        for i, q in enumerate(inside):
            a, b = q.start - sent.start, q.end - sent.start
            lo, hi = (cuts[i - 1] if i else 0), (cuts[i] if i < len(cuts) else len(sent.text))
            others = [s for s in skip if s != (a, b)]
            own = _weights(sent.text[lo:hi], a - lo, b - lo, [(x - lo, y - lo) for x, y in others])
            of = re.match(r"\s*of\s+((?:the\s+)?(?:total\s+)?[A-Za-z&'’-]+(?:\s+[A-Za-z&'’-]+)?)", sent.text[b:])
            if of:
                for w in content_words(of.group(1)):
                    own.pop(w, None)  # "or 17.8% of revenue": revenue is what it's a share of, not its subject
            factor = (lambda pos, lo=lo, hi=hi: 1.0 if lo <= pos < hi else 0.35) if own else None
            words = _weights(sent.text, a, b, others, factor)
            if not words and subject:
                for w, v in subject.items():  # "It grew 20%": it is what the previous sentence was about
                    words[w] = max(words.get(w, 0.0), v * 0.6)
            before = sent.text[max(0, a - 40):a]
            role = "base" if re.search(r"\b(?:from|since|compared\s+(?:with|to)|versus|vs\.?|against|"
                                       r"(?<!more )(?<!less )(?<!fewer )(?<!rather )(?<!other )than)\s*"
                                       r"(?:about|around|approximately|roughly|nearly|almost|some)?\s*(?:US\$|[$€£¥])?\s*$",
                                       before, re.I) else ""
            cs, ce = _clause(sent.text, a, b)
            lag = periods.relative(sent.text[cs:ce]) or sent_lag
            base = _base([m for m in sent_mentions if cs <= m.start - sent.start < ce], q, sent.text, sent.start)
            bases = [m for m in sent_mentions if _base([m], None, sent.text, sent.start) is not None]
            own_mentions = sent_mentions if role == "base" else [
                m for m in sent_mentions if m not in bases or
                (m.end <= q.start and re.match(r"\s*,?\s*when\b", text[m.end:q.start]))]
            period = _nearest(own_mentions, q, sent.text, sent.start)
            said = period is not None
            earlier = EARLIER.match(sent.text[b:b + 60])
            if role == "base":
                if earlier:  # "vs. $590 million a year earlier"
                    main = _main_period(sent_mentions, base, carried)
                    period = main.previous("yoy" if earlier.group("y") else "seq") if main else None
                    said = period is not None
                cue, direction = "level", 0
            else:
                if base is not None and period == base:
                    period = _nearest([m for m in sent_mentions if m.period != base], q, sent.text, sent.start)
                    said = period is not None
                cue, direction = _cue(sent.text, a, b, q)
            if period is None and carried is not None and q.kind != "date":
                period, said = carried, False
            group.append(Claim(q, sent, words, period, base, lag, cue, direction, role, said,
                               {w for w in names if w in words}, bases[0].period if bases else None))
        for c in group:
            c.siblings = [o for o in group if o is not c]
        out += group
        if group:
            subject = {w: v for w, v in group[0].words.items() if v >= 0.3}
        elif content_words(sent.text):
            subject = {w: 0.5 for w in content_words(sent.text)[:3]}
        own = [m.period for m in sent_mentions if m.period != _base(sent_mentions, None, sent.text, sent.start)]
        bullet = re.match(r"\s*(?:[-*•]|\d+[.)])\s", sent.text)
        if own and (not bullet or carried is None):  # one bullet's period doesn't carry to the next bullet
            carried = own[-1] if HEADING.match(sent.text) or not inside else own[0]
    return out


_CLAUSE = re.compile(r"[,;]\s|\s(?:while|whereas|but)\s|\s-\s|\s—\s")


def _clause(text: str, a: int, b: int) -> tuple[int, int]:
    """The clause around text[a:b]: from the last comma, semicolon or 'while' before it to the next one after."""
    start = 0
    for m in _CLAUSE.finditer(text, 0, a):
        start = m.end()
    m = _CLAUSE.search(text, b)
    return start, m.start() if m else len(text)


def _names(text: str) -> set[str]:
    """Capitalised words that aren't just starting the sentence, and acronyms: they name things."""
    out = set()
    for i, m in enumerate(WORD.finditer(text)):
        w = m.group(0)
        first = not text[:m.start()].strip(" \t\n#*-•\"“(")
        if w.isupper() and len(w) > 1 or (w[0].isupper() and not first):
            out.add(stem(w))
    return out


def _fill_years(mentions) -> None:
    """'Q2' next to 'Q3 2025' means Q2 2025: a period without a year takes the year of the nearest one that has it."""
    for i, m in enumerate(mentions):
        if m.period.year or m.period.unit in ("Y", "FY"):
            continue
        near = sorted((abs(o.start - m.start), o) for o in mentions if o.period.year and abs(o.start - m.start) < 400 and o is not m)
        if near:
            m.period = Period(m.period.unit, m.period.index, near[0][1].period.year)


def _main_period(mentions, base, carried) -> Period | None:
    own = [m.period for m in mentions if m.period != base]
    return own[0] if own else carried


def _nearest(mentions, q: Quantity, text: str, offset: int) -> Period | None:
    best, gap = None, 10 ** 9
    for m in mentions:
        d = (m.start - q.end) if m.start >= q.end else (q.start - m.end)
        lo, hi = min(q.end, m.end) - offset, max(q.start, m.start) - offset
        between = text[max(0, lo):max(0, hi)]
        if FROM_WORD.search(between) and m.start < q.start:
            d += 40  # "from Q2 ... to 4.2": Q2 is the base, not this number's period
        if re.search(r";|\bwhile\b|\bwhereas\b", between):
            d += 80
        if m.start > q.end and re.search(r"\b(?:to|at|of)\b", text[q.end - offset:m.start - offset]) and \
                FROM_WORD.search(text[q.end - offset:m.start - offset]):
            d += 40
        if d < gap:
            best, gap = m.period, d
    return best


def _base(mentions, q: Quantity | None, text: str, offset: int) -> Period | None:
    """The mention a change is measured from: 'from Q2', 'compared with $745 million in fiscal 2024'."""
    for m in mentions:
        before = text[max(0, m.start - offset - 45):m.start - offset]
        hits = list(FROM_WORD.finditer(before))
        if not hits:
            continue
        tail = before[hits[-1].end():]
        if re.search(r"\bto\b|;|,\s|\bwhile\b|\band\b|\b(?:earlier|ago|before|last|previous|prior)\b", tail) or \
                CHANGE.search(tail):
            continue
        if len(re.findall(r"\d[\d,.]*", tail)) > 1:
            continue
        if q is None or abs(m.start - q.start) < 160:
            return m.period
    return None


def _cue(text: str, a: int, b: int, q: Quantity) -> tuple[str, int]:
    before = text[max(0, a - 70):a]
    after = text[b:b + 25]
    clause = re.split(r"[;,]\s+(?:while|and|but|whereas)\b|;|\bwhile\b|\bwhereas\b", before)[-1]
    clause = PHRASAL.sub(" ", clause)  # "made up 30% of": a share, not a rise
    direction = 0
    change = list(CHANGE.finditer(clause))
    if change:
        word = change[-1].group(0)
        direction = 0 if EVALUATIVE.match(word) else -1 if DOWN.match(word) else 1
    if q.explicit and q.kind in ("percent", "points"):
        return "change", q.explicit  # "+0.4%"
    if CHANGE_NOUN.search(before):
        down = re.search(r"\b(?:decrease|decline|drop|fall|reduction|cut|contraction)\s+of", before, re.I)
        return "change", -1 if down else (0 if EVALUATIVE.search(before[-30:]) else 1)
    if q.kind == "multiple":
        return "change", direction or 1
    if q.kind == "points":
        return "change", direction
    if q.kind == "percent" and (re.match(r"\s+of\b", after) or SHARE.search(clause)) and not (change and not LEVEL.search(before)):
        return "share", 0
    if SUM.search(clause) or SUM.search(after[:12]):
        return "sum", direction
    if change and not LEVEL.search(clause[change[-1].end():]):
        tail = clause[change[-1].end():]
        if not re.search(r"\bto\b", tail):
            return "change", direction
    if re.match(r"\s+(?:increase|rise|growth|gain|jump|improvement|decrease|decline|drop|fall|reduction|cut|"
                r"(?:year[\s-]over[\s-]year|yoy)\s+(?:increase|rise|growth|decline))", after, re.I):
        down = re.match(r"\s+(?:decrease|decline|drop|fall|reduction|cut)", after, re.I)
        return "change", -1 if down else 1
    return "level", direction


def idf(docs: list[set[str]]) -> dict[str, float]:
    df: Counter = Counter()
    for d in docs:
        df.update(d)
    n = max(1, len(docs))
    return {w: math.log(1 + n / c) for w, c in df.items()}
