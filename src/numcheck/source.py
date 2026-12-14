"""Read the sources a text is checked against, into Facts.

A Fact is one number the sources state, with what it's about: its row and column
labels in a table, its key path in JSON, or the words around it in prose; and
its period. Tables are read the way an analyst reads them: a header of periods
makes the columns periods, a first column of periods makes the rows periods, and
a scale note such as "(in millions)" or "$m" applies to the money in the table
but not to percentages, per-share figures or headcounts.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import context, numbers, periods
from .context import content_words, stem
from .periods import Period


@dataclass
class Fact:
    value: float
    kind: str  # count, money, percent, points, multiple, date
    text: str  # as written in the source
    label: str  # what it is, for people: "Revenue, Q3 2025"
    words: dict[str, float]  # stem -> weight: the fact's own label 1.0, table caption and headings less
    core: set[str]  # the fact's own label words (row label, field name, the words right next to it)
    period: Period | None
    where: str  # "results.csv, row 4 (Revenue), column Q3 2025" or "notes.md, line 12"
    currency: str = ""
    step: float = 0.0
    scale: float = 1.0
    countable: bool = False  # a count of things (employees, customers): never money
    table: int = -1  # facts from the same table share it
    row: int = -1
    col: int = -1

    def show(self) -> str:
        return numbers.format_value(self.value, self.kind, self.currency, self.scale)


@dataclass
class Sources:
    facts: list[Fact] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    vocabulary: set[str] = field(default_factory=set)  # every word the sources use
    tables: int = 0
    entities: set[str] = field(default_factory=set)  # names the sources are about: "Northwind Analytics"

    def add(self, other: "Sources") -> None:
        for f in other.facts:
            if f.table >= 0:
                f.table += self.tables
        self.facts += other.facts
        self.names += other.names
        self.vocabulary |= other.vocabulary
        self.tables += other.tables
        self.entities |= other.entities


# ---- scale and currency notes: "(in millions)", "$m", "USD thousands", "€bn" -------------------------------------

_SC = {"thousand": 1e3, "thousands": 1e3, "000": 1e3, "000s": 1e3, "'000": 1e3, "'000s": 1e3, "k": 1e3,
       "million": 1e6, "millions": 1e6, "mn": 1e6, "mm": 1e6, "m": 1e6, "mln": 1e6,
       "billion": 1e9, "billions": 1e9, "bn": 1e9, "b": 1e9}
_CUR = r"(?P<cur>US\$|[$€£¥]|\bUSD|\bEUR|\bGBP|\bJPY)"
HINTS = [
    re.compile(rf"\bin\s+(?:{_CUR}\s?)?(?P<sc>thousands|millions|billions)\b"
               r"(?:\s+of\s+(?P<cur3>U\.?S\.?\s+dollars|dollars|euros|pounds|USD|EUR|GBP))?", re.I),
    re.compile(rf"{_CUR}\s?(?P<sc>thousands|millions|billions|'?000s?|mn|mm|mln|bn|m|k|b)(?![\w'])", re.I),
    re.compile(r"\(\s*(?P<sc>thousands|millions|billions|'000s?)\b", re.I),
]
NO_SCALE = re.compile(r"%|\bpercent|\bpct\b|\bmargin|\brate\b|\bratio|\bper[\s-]share|\beps\b|\bper\b|\byield|\bgrowth|\bchange\b|"
                      r"\bheadcount|\bemployees?\b|\bstaff\b|\bfte|\bcustomers?\b|\busers?\b|\bsubscribers?\b|\bstores?\b|"
                      r"\bunits?\b|\bdays?\b|\bmonths?\b|\bcount\b|\bnumber\s+of\b|#|\bnps\b|\bscore\b|\bmultiple\b|\bx\b", re.I)
PERCENT_LABEL = re.compile(r"%|\bpercent|\bpct\b|\bmargin\b|\brate\b|\bratio\b|\bshare\s+of\b|\bgrowth\b|\byoy\b|\bchurn\b|\byield\b", re.I)
COUNT_LABEL = re.compile(r"\b(?:headcount|employees?|staff|fte|customers?|clients?|users?|subscribers?|members?|"
                         r"stores?|locations?|units?|shipments?|orders?|opportunities|accounts?|people|seats?|"
                         r"downloads?|visits?|sessions?|tickets?|deals?)\b", re.I)
POINTS_LABEL = re.compile(r"\bbps\b|\bbasis\s+points?\b|\bpp\b|\bpercentage\s+points?\b|\bpts\b", re.I)


def hint(text: str) -> tuple[float, str] | None:
    """The scale and currency a note sets: '(in $ millions)' -> (1e6, 'USD')."""
    for rx in HINTS:
        m = rx.search(text)
        if m:
            cur = (m.groupdict().get("cur") or "").lower()
            cur3 = (m.groupdict().get("cur3") or "").lower()
            if cur3:
                cur = "eur" if "euro" in cur3 else "gbp" if "pound" in cur3 else "usd"
            return _SC[m.group("sc").lower()], numbers.CURRENCIES.get(cur, "")
    return None


# ---- prose --------------------------------------------------------------------------------------------------------

def from_prose(text: str, name: str, line_offset: int = 0) -> list[Fact]:
    out = []
    for c in context.claims(text):
        q = c.q
        if q.kind == "year":
            continue
        core = {w for w, v in c.words.items() if v >= 0.45} or {w for w, _ in sorted(c.words.items(), key=lambda kv: -kv[1])[:2]}
        snippet = re.sub(r"\s+", " ", c.sentence.text.strip())
        if len(snippet) > 90:
            snippet = snippet[:87].rstrip() + "..."
        out.append(Fact(q.value, q.kind, q.text, f'"{snippet}"', dict(c.words), core, c.period,
                        f"{name}, line {c.line + line_offset}", q.currency, q.step, q.scale))
    return out


# ---- tables -------------------------------------------------------------------------------------------------------

def _period_of(cell: str) -> Period | None:
    ms = periods.find(cell)
    if not ms:
        return None
    rest = cell[:ms[0].start] + cell[ms[0].end:]
    if len(content_words(rest)) > 2:
        return None  # a label that mentions a year, not a period header
    return ms[0].period


def from_table(rows: list[list[str]], name: str, caption: str = "", first_line: int = 0, table: int = 0,
               doc_hint: tuple[float, str] | None = None) -> list[Fact]:
    """Facts from a grid of cells whose first row is the header."""
    rows = [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        return []
    header, body = rows[0], rows[1:]
    width = max(len(r) for r in rows)
    header += [""] * (width - len(header))
    col_periods = [_period_of(h) for h in header]
    row_periods = [_period_of(r[0]) if r else None for r in body]
    periods_in_cols = sum(p is not None for p in col_periods[1:]) >= 1
    periods_in_rows = not periods_in_cols and sum(p is not None for p in row_periods) >= 1
    cap_mentions = periods.find(caption) if caption else []
    cap_period = cap_mentions[0].period if cap_mentions else None
    table_hint = hint(caption) or hint(" ".join(header)) or doc_hint
    cap_words = {w: 0.5 for w in content_words(caption)}
    out = []
    for label_text in [h for h in header if not _period_of(h)] + [r[0] for r in body if r]:
        for q in numbers.find(label_text):  # a threshold in a label is something the source states
            if q.kind in ("year", "date"):
                continue
            words = {w: 1.0 for w in content_words(label_text)}
            out.append(Fact(q.value, q.kind, q.text, f"in the label '{label_text}'", words, set(words), cap_period, f"{name}, label",
                            q.currency, q.step, q.scale))
    for i, r in enumerate(body):
        r = r + [""] * (width - len(r))
        row_label = r[0]
        for j in range(1, width):
            cell = r[j]
            if not cell or cell in ("-", "—", "–", "n/a", "N/A", "nm", "NM"):
                continue
            q = numbers.cell_quantity(cell)
            if q is None:
                continue
            if q.kind == "year":
                q.kind = "count"  # a cell holding 2025 is a count here, not a period
            col_label = header[j]
            if periods_in_cols:
                period, label, own = col_periods[j], row_label, row_label
                extra = "" if col_periods[j] else col_label  # "Change", "% of total" columns
            elif periods_in_rows:
                period, label, own = row_periods[i], col_label, col_label
                extra = ""
            else:
                period, label, own = None, f"{row_label} {col_label}".strip(), f"{row_label} {col_label}"
                extra = ""
            period = period or cap_period
            both = f"{own} {extra}"
            cell_hint = hint(both)
            kind, currency, scale, value, step = q.kind, q.currency, 1.0, q.value, q.step
            sym = re.search(r"\(\s*(US\$|[$€£¥])\s*\)", both)
            if sym and not currency:
                currency = numbers.CURRENCIES[sym.group(1).lower()]
            if kind in ("count", "money"):
                if POINTS_LABEL.search(both):
                    kind = "points"
                    if re.search(r"\bbps\b|\bbasis", both, re.I):
                        value, step = value / 100, step / 100
                elif PERCENT_LABEL.search(both) and not cell_hint:
                    kind = "percent"
                elif q.scale == 1.0:
                    h = cell_hint or (None if NO_SCALE.search(both) else table_hint)
                    if h:
                        scale = h[0]
                        value, step = value * scale, step * scale
                        currency = currency or h[1]
                    elif table_hint and table_hint[1] and not NO_SCALE.search(both):
                        currency = currency or table_hint[1]
                if currency and kind == "count":
                    kind = "money"
            core = set(content_words(own)) | set(content_words(extra))
            words = dict(cap_words)
            for w in content_words(own) + content_words(extra):
                words[w] = 1.0
            where = f"{name}, " + (f"line {first_line + i + 2}, " if first_line else f"row {i + 2}, ")
            where += f"{row_label or '(no label)'} / {col_label or '(no label)'}"
            shown = label + (f" ({extra})" if extra else "")
            if period:
                shown += f", {period.label()}"
            out.append(Fact(value, kind, cell, shown.strip(", "), words, core, period, where, currency, step,
                            scale if scale > 1 else q.scale, kind == "count" and bool(COUNT_LABEL.search(both)),
                            table, i, j))
    return out


_MD_ROW = re.compile(r"^\s*\|.*\|\s*$")
_MD_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)$")


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip().strip("*_ ") for c in re.split(r"(?<!\\)\|", line)]


def from_markdown(text: str, name: str) -> Sources:
    """Prose and pipe tables. A table takes its caption from the heading or line just above it."""
    lines = text.split("\n")
    out = Sources(names=[name])
    prose: list[str] = []
    doc_hint = None
    heading = ""
    i = 0
    tables = 0
    while i < len(lines):
        line = lines[i]
        h = _HEADING.match(line)
        if h:
            heading = h.group(1)
            if not out.entities:
                ent = re.match(r"\s*((?:[A-Z][\w&'.-]*\s+){1,4}?[A-Z][\w&'.-]*)(?=\s*(?:[:—–|(-]|'s\b|$|\s+[a-z0-9]))", heading)
                if ent and " " in ent.group(1).strip():
                    out.entities.add(ent.group(1).strip())
        if _MD_ROW.match(line) and i + 1 < len(lines) and _MD_RULE.match(lines[i + 1]):
            above = [l for l in lines[max(0, i - 3):i] if l.strip()]
            last = above[-1].strip() if above else ""
            caption = heading if _HEADING.match(last) or not last else f"{heading} {last}".strip()
            j = i + 2
            grid = [_cells(line)]
            while j < len(lines) and _MD_ROW.match(lines[j]):
                grid.append(_cells(lines[j]))
                j += 1
            below = lines[j] if j < len(lines) else ""
            note = hint(below) and below or ""
            out.facts += from_table(grid, name, f"{caption} {note}".strip(), i + 1, tables, doc_hint)
            tables += 1
            prose += [""] * (j - i)  # keep line numbers
            i = j
            continue
        if not doc_hint and re.search(r"\b(?:all\s+)?(?:figures|amounts|numbers|values)\b.*\bin\b", line, re.I):
            doc_hint = hint(line)
        prose.append(line)
        i += 1
    out.facts += from_prose("\n".join(prose), name)
    out.tables = tables
    out.vocabulary = set(content_words(text))
    return out


def from_csv(text: str, name: str) -> Sources:
    dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t") if text.strip() else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    caption = Path(name).stem.replace("_", " ").replace("-", " ")
    facts = from_table(rows, name, caption)
    return Sources(facts, [name], set(content_words(text + " " + caption)), 1)


# ---- JSON ---------------------------------------------------------------------------------------------------------

def _split_key(key: str) -> str:
    key = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)
    return re.sub(r"[_\-.]+", " ", key)


def from_json(text: str, name: str) -> Sources:
    data = json.loads(text)
    out = Sources(names=[name])
    vocab: set[str] = set()

    def walk(node, path: list[str], context_words: list[str], period: Period | None, doc_hint) -> None:
        if isinstance(node, dict):
            local_hint = doc_hint
            for k in ("unit", "units", "scale", "currency"):
                if isinstance(node.get(k), str):
                    parent = local_hint
                    if k == "currency":
                        cur = numbers.CURRENCIES.get(node[k].lower(), "")
                        local_hint = (parent[0] if parent else 1.0, cur)
                    else:
                        found = hint(f"in {node[k]}") or hint(node[k])
                        if found:
                            local_hint = (found[0], found[1] or (parent[1] if parent else ""))
            strings = [str(v) for k, v in node.items() if isinstance(v, str) and k not in ("unit", "units", "scale", "currency")]
            p = period
            words = list(context_words)
            names = []
            for text in strings:
                sp = _period_of(text)
                if sp:
                    p = sp
                elif numbers.cell_quantity(text) is None and len(text) < 60:
                    words.append(text)
                    names.append(text)
            for k, v in node.items():
                kp = _period_of(_split_key(k))
                if isinstance(v, (dict, list)):
                    walk(v, path + [k], words if kp else words + [_split_key(k)], kp or p, local_hint)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    leaf(v, path + [k], words, names, kp or p, local_hint, None if kp else _split_key(k))
                elif isinstance(v, str) and numbers.cell_quantity(v) and not _period_of(v):
                    leaf(v, path + [k], words, names, kp or p, local_hint, None if kp else _split_key(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path + [str(i)], context_words, period, doc_hint)

    def leaf(v, path, words, names, period, local_hint, own) -> None:
        own = own or (_split_key(path[-2]) if len(path) > 1 else "")
        raw = v if isinstance(v, str) else repr(v)
        q = numbers.cell_quantity(raw) if isinstance(v, str) else None
        value = q.value if q else float(v)
        kind = q.kind if q else "count"
        currency = q.currency if q else ""
        if kind == "year":
            kind = "count"
        step = q.step if q else (0.5 * 10 ** -len(raw.split(".")[1]) if "." in raw and "e" not in raw.lower() else 0.5)
        scale = 1.0
        both = own + " " + " ".join(words)
        h = hint(own) or (None if NO_SCALE.search(own) else local_hint)
        if POINTS_LABEL.search(own) and kind == "count":
            kind = "points"
        elif PERCENT_LABEL.search(own) and kind == "count":
            kind = "percent"
        elif h and kind in ("count", "money") and (q is None or q.scale == 1.0):
            scale = h[0]
            value, step = value * scale, step * scale
            currency = currency or h[1]
        if currency and kind == "count":
            kind = "money"
        wd = {w: 0.5 for w in content_words(" ".join(words))}
        for w in content_words(own + " " + " ".join(names)):
            wd[w] = 1.0
        vocab.update(wd)
        label = own + (f" ({', '.join(names)})" if names else "")
        if period:
            label += f", {period.label()}"
        out.facts.append(Fact(value, kind, raw, label, wd, set(content_words(own + " " + " ".join(names))), period,
                              f"{name}, {'/'.join(path)}", currency, step, scale,
                              kind == "count" and bool(COUNT_LABEL.search(own))))

    walk(data, [], [], None, None)
    out.vocabulary = vocab
    if isinstance(data, dict):
        for k in ("company", "name", "issuer", "entity", "organization", "organisation"):
            if isinstance(data.get(k), str) and len(data[k]) < 80:
                out.entities.add(data[k])
    return out


# ---- entry points -------------------------------------------------------------------------------------------------

def read_text(text: str, name: str = "source") -> Sources:
    stripped = text.lstrip()
    if name.lower().endswith(".json") or (stripped.startswith(("{", "[")) and _is_json(stripped)):
        return from_json(text, name)
    if name.lower().endswith((".csv", ".tsv")) or _looks_like_csv(text):
        return from_csv(text, name)
    return from_markdown(text, name)


def _looks_like_csv(text: str) -> bool:
    """Lines with the same number of commas (or tabs), and nothing that looks like Markdown."""
    lines = [l for l in text.strip().splitlines() if l.strip()]
    if len(lines) < 2 or any(l.lstrip().startswith(("#", "|", "-", "*")) or l.rstrip().endswith(".") for l in lines):
        return False
    for sep in (",", "\t"):
        counts = {len(next(csv.reader([l], delimiter=sep))) for l in lines}
        if len(counts) == 1 and counts.pop() >= 2:
            cells = [c for l in lines[1:] for c in next(csv.reader([l], delimiter=sep))[1:]]
            return any(numbers.cell_quantity(c) for c in cells)
    return False


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False


def load(paths: list[str | Path]) -> Sources:
    out = Sources()
    for p in paths:
        p = Path(p)
        text = p.read_text(encoding="utf-8-sig")
        out.add(read_text(text, p.name))
    return out
