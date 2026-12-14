"""Generate made-up company reports, drafts that summarise them, and planted mistakes.

Every company, figure and sentence here is invented. A case is:

- sources: the "truth", in one of three shapes (a Markdown report with tables and
  notes; a CSV plus JSON KPIs; JSON records plus Markdown notes);
- a draft: one claim sentence per line, the way an analyst or an AI assistant
  would summarise the sources (rounded, rescaled, derived, reworded);
- labels: for every line, whether its target number is right, or which mistake
  was planted in it.

The mistakes are the ones that get past a reader: another period's figure,
another metric's figure, millions for billions, a percent that should be points,
a year-over-year change that's really sequential, the wrong direction, a
qualifier that doesn't hold, a digit off, two digits swapped, a share or a sum
that doesn't add up, a currency swap, rounding too far, and a figure the sources
never give.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field

MISTAKES = ["digit", "transpose", "scale", "period", "metric", "direction", "points", "base", "rounding",
            "qualifier", "invented", "currency", "share", "sum"]

SYL = ["nor", "vel", "tra", "qui", "mar", "sol", "bri", "cal", "den", "fio", "lum", "orb", "pax", "rho", "sen",
       "tal", "ul", "var", "wen", "zer", "kel", "dra", "mon", "pel"]
KINDS = ["Analytics", "Systems", "Robotics", "Logistics", "Health", "Software", "Materials", "Networks", "Foods", "Energy"]
REGIONS = [["North America", "Europe", "Asia Pacific"], ["Americas", "EMEA", "APAC"],
           ["Cloud", "Licenses", "Services"], ["Retail", "Wholesale", "Online"], ["Hardware", "Software", "Support"]]
CURRENCY = [("USD", "$"), ("USD", "$"), ("USD", "$"), ("EUR", "€"), ("GBP", "£")]


@dataclass
class Company:
    name: str
    currency: str
    symbol: str
    annual: bool
    periods: list[str]  # current, previous (qoq), year-ago (yoy); annual: current, previous, two years ago
    data: dict[str, list[float]]  # metric -> values in millions (or units) per period
    segments: list[str]
    seg_values: list[float]  # current period, millions


@dataclass
class Line:
    text: str
    target: str  # the number being tested, as written
    truth: str  # "ok" or a mistake name
    note: str = ""


@dataclass
class Case:
    name: str
    company: Company
    sources: dict[str, str]  # file name -> text
    lines: list[Line] = field(default_factory=list)

    def draft(self) -> str:
        return "\n".join(l.text for l in self.lines) + "\n"


def company(rng: random.Random) -> Company:
    name = (rng.choice(SYL) + rng.choice(SYL)).capitalize() + rng.choice(["", rng.choice(SYL)]) + " " + rng.choice(KINDS)
    cur, sym = rng.choice(CURRENCY)
    annual = rng.random() < 0.3
    if annual:
        y = rng.choice([2024, 2025, 2026])
        periods = [f"FY{y}", f"FY{y - 1}", f"FY{y - 2}"]
    else:
        q, y = rng.randint(1, 4), rng.choice([2025, 2026])
        prev = f"Q{q - 1} {y}" if q > 1 else f"Q4 {y - 1}"
        periods = [f"Q{q} {y}", prev, f"Q{q} {y - 1}"]
    r_now = rng.uniform(150, 9000) * (4 if annual else 1)
    yoy = rng.uniform(-0.15, 0.45)
    qoq = rng.uniform(-0.06, 0.12)
    r_yago = r_now / (1 + yoy)
    r_prev = r_now / (1 + qoq) if not annual else r_yago / (1 + rng.uniform(-0.1, 0.3))
    if annual:
        rev = [r_now, r_yago, r_prev]  # FY, FY-1, FY-2
    else:
        rev = [r_now, r_prev, r_yago]
    rev = [round(v) for v in rev]
    gm = [rng.uniform(0.3, 0.8)]
    gm += [gm[0] - rng.uniform(-0.03, 0.04), gm[0] - rng.uniform(-0.04, 0.05)]
    gp = [round(r * g) for r, g in zip(rev, gm)]
    gmp = [round(100 * p / r, 1) for p, r in zip(gp, rev)]
    om = [rng.uniform(-0.05, 0.3)]
    om += [om[0] - rng.uniform(-0.03, 0.04), om[0] - rng.uniform(-0.05, 0.06)]
    oi = [round(r * m) for r, m in zip(rev, om)]
    ni = [round(o * rng.uniform(0.6, 0.85)) for o in oi]
    shares = rng.uniform(80, 1500)
    eps = [round(n / shares, 2) for n in ni]
    emp_now = rng.randint(300, 60000)
    emp = [emp_now, round(emp_now / rng.uniform(0.97, 1.06)), round(emp_now / rng.uniform(0.9, 1.2))]
    cust_now = rng.randint(800, 90000)
    cust = [cust_now, round(cust_now / rng.uniform(0.97, 1.08)), round(cust_now / rng.uniform(0.85, 1.3))]
    churn = [round(rng.uniform(0.8, 6.0), 1)]
    churn += [round(max(0.3, churn[0] + rng.uniform(-0.8, 0.9)), 1), round(max(0.3, churn[0] + rng.uniform(-1.2, 1.4)), 1)]
    cash = [round(rng.uniform(0.2, 1.5) * rev[0])] + [0, 0]
    cash[1], cash[2] = round(cash[0] * rng.uniform(0.8, 1.2)), round(cash[0] * rng.uniform(0.7, 1.3))
    segs = rng.choice(REGIONS)
    weights = [rng.uniform(0.15, 0.6) for _ in segs]
    total = sum(weights)
    seg_values = [round(rev[0] * w / total) for w in weights]
    seg_values[-1] = rev[0] - sum(seg_values[:-1])
    data = {"Revenue": rev, "Gross profit": gp, "Gross margin (%)": gmp, "Operating income": oi, "Net income": ni,
            "Diluted EPS": eps, "Employees": emp, "Customers": cust, "Churn (%)": churn, "Cash": cash}
    return Company(name, cur, sym, annual, periods, data, segs, seg_values)


# ---- sources -----------------------------------------------------------------------------------------------------

def _cell(metric: str, v: float) -> str:
    if metric == "Diluted EPS":
        return f"{v:.2f}"
    if "(%)" in metric:
        return f"{v:.1f}"
    if v < 0:
        return f"({abs(v):,.0f})"
    return f"{v:,.0f}"


def sources(c: Company, shape: int) -> dict[str, str]:
    cur = c.currency
    money_rows = ["Revenue", "Gross profit", "Operating income", "Net income", "Cash"]
    if shape == 0:  # one Markdown report
        lines = [f"# {c.name}: {c.periods[0]} results", "",
                 f"## Financial summary (in {c.symbol} millions, except per-share data and percentages)", "",
                 "| | " + " | ".join(c.periods) + " |", "|---|" + "---:|" * 3]
        for m in money_rows + ["Gross margin (%)", "Diluted EPS"]:
            label = f"Diluted EPS ({c.symbol})" if m == "Diluted EPS" else ("Cash and equivalents" if m == "Cash" else m)
            lines.append(f"| {label} | " + " | ".join(_cell(m, v) for v in c.data[m]) + " |")
        lines += ["", f"## Revenue by segment, {c.periods[0]}", "", f"| Segment | Revenue ({c.symbol}m) | Share of revenue |",
                  "|---|---:|---:|"]
        rev = c.data["Revenue"][0]
        for s, v in zip(c.segments, c.seg_values):
            lines.append(f"| {s} | {v:,.0f} | {100 * v / rev:.1f}% |")
        lines += ["", "## Operating notes", "",
                  f"Headcount was {c.data['Employees'][0]:,} at the end of {c.periods[0]}, compared with "
                  f"{c.data['Employees'][2]:,} a year earlier.",
                  f"The customer count reached {c.data['Customers'][0]:,} in {c.periods[0]}, from {c.data['Customers'][1]:,} "
                  f"in {c.periods[1]}.",
                  f"Customer churn was {c.data['Churn (%)'][0]:.1f}% in {c.periods[0]}, against {c.data['Churn (%)'][1]:.1f}% "
                  f"in {c.periods[1]} and {c.data['Churn (%)'][2]:.1f}% in {c.periods[2]}.", ""]
        return {"report.md": "\n".join(lines)}
    if shape == 1:  # CSV financials + JSON KPIs
        rows = [["Metric"] + c.periods]
        for m in money_rows:
            label = {"Cash": "Cash and equivalents"}.get(m, m) + f" ({c.symbol}m)"
            rows.append([label] + [f"{v:.0f}" for v in c.data[m]])
        rows.append(["Gross margin (%)"] + [f"{v:.1f}" for v in c.data["Gross margin (%)"]])
        rows.append([f"Diluted EPS ({c.symbol})"] + [f"{v:.2f}" for v in c.data["Diluted EPS"]])
        csv_text = "\n".join(",".join(f'"{x}"' if "," in x else x for x in r) for r in rows) + "\n"
        kpis = {"company": c.name, "currency": cur,
                "periods": [{"period": p, "employees": c.data["Employees"][i], "customers": c.data["Customers"][i],
                             "churn_pct": c.data["Churn (%)"][i]} for i, p in enumerate(c.periods)],
                "segments": {"period": c.periods[0], "unit": "millions",
                             "items": [{"segment": s, "revenue": v} for s, v in zip(c.segments, c.seg_values)]}}
        return {"financials.csv": csv_text, "kpis.json": json.dumps(kpis, indent=2) + "\n"}
    # shape 2: JSON records + Markdown notes
    records = [{"period": p, "currency": cur, "unit": "millions",
                **{k: c.data[m][i] for k, m in (("revenue", "Revenue"), ("gross_profit", "Gross profit"),
                                                 ("operating_income", "Operating income"), ("net_income", "Net income"),
                                                 ("cash_and_equivalents", "Cash"))},
                "gross_margin_pct": c.data["Gross margin (%)"][i], "diluted_eps": c.data["Diluted EPS"][i],
                "employees": c.data["Employees"][i]}
               for i, p in enumerate(c.periods)]
    notes = [f"# {c.name} notes for {c.periods[0]}", "",
             f"Segment revenue in {c.periods[0]} ({c.symbol} millions):", "",
             "| Segment | Revenue |", "|---|---:|"]
    notes += [f"| {s} | {v:,.0f} |" for s, v in zip(c.segments, c.seg_values)]
    notes += ["", f"We ended {c.periods[0]} with {c.data['Customers'][0]:,} customers, up from {c.data['Customers'][2]:,} "
                  f"a year earlier and {c.data['Customers'][1]:,} in {c.periods[1]}.",
              f"Monthly customer churn averaged {c.data['Churn (%)'][0]:.1f}% in {c.periods[0]}, versus "
              f"{c.data['Churn (%)'][2]:.1f}% in {c.periods[2]}.", ""]
    return {"metrics.json": json.dumps({"company": c.name, "records": records}, indent=2) + "\n",
            "notes.md": "\n".join(notes)}


# ---- writing numbers the way people do ---------------------------------------------------------------------------

def money(rng: random.Random, c: Company, millions: float, style: int | None = None, symbol: str | None = None) -> str:
    sym = c.symbol if symbol is None else symbol
    v = abs(millions)
    neg = "-" if millions < 0 else ""
    style = rng.randint(0, 4) if style is None else style
    if v >= 1000:
        b = v / 1000
        if style == 0:
            return f"{neg}{sym}{b:.1f} billion"
        if style == 1:
            return f"{neg}{sym}{v:,.0f} million"
        if style == 2:
            return f"{neg}{sym}{b:.2f}bn"
        if style == 3:
            return f"{neg}{sym}{b:.1f}bn"
        return f"{neg}{sym}{b:.2f} billion"
    if style in (0, 1, 4):
        return f"{neg}{sym}{v:,.0f} million"
    if style == 2:
        return f"{neg}{sym}{v:,.0f}m"
    return f"{neg}{sym}{v:.1f} million" if v < 100 else f"{neg}{sym}{v:,.0f}m"


def pct(v: float, decimals: int | None = None, rng: random.Random | None = None) -> str:
    d = decimals if decimals is not None else (rng.choice([0, 1, 1]) if rng else 1)
    text = f"{abs(v):.{d}f}"
    if d and text.endswith("0") and rng and rng.random() < 0.5:
        text = f"{abs(v):.0f}" if abs(abs(v) - round(abs(v))) < 0.05 else text
    return text + "%"


def change(a: float, b: float) -> float:
    return (b - a) / abs(a) * 100


# ---- claims --------------------------------------------------------------------------------------------------------

def claims(rng: random.Random, c: Company) -> list[Line]:
    """Correct claim sentences, each with the number it tests."""
    p0, p1, p2 = c.periods
    d = c.data
    yo = 2 if not c.annual else 1  # index of the year-ago period
    up = lambda v: ("rose", "grew", "increased", "climbed")[rng.randint(0, 3)] if v >= 0 else \
        ("fell", "declined", "decreased", "dropped")[rng.randint(0, 3)]
    out: list[Line] = []
    rev = d["Revenue"]
    m = money(rng, c, rev[0])
    out.append(Line(rng.choice([f"{c.name} reported revenue of {m} for {p0}.", f"Revenue came in at {m} in {p0}.",
                                f"{p0} revenue was {m}."]), m, "ok", "level"))
    g = change(rev[yo], rev[0])
    t = pct(g, rng=rng)
    yoy_words = rng.choice(["year over year", "from a year earlier", f"compared with {c.periods[yo]}"])
    out.append(Line(f"Revenue {up(g)} {t} {yoy_words} in {p0}.", t, "ok", "yoy change"))
    if not c.annual:
        g2 = change(rev[1], rev[0])
        t2 = pct(g2, rng=rng)
        out.append(Line(rng.choice([f"Sequentially, revenue {up(g2)} {t2} in {p0}.",
                                    f"Revenue {up(g2)} {t2} quarter over quarter in {p0}."]), t2, "ok", "qoq change"))
    gm = d["Gross margin (%)"]
    t = f"{gm[0]:.1f}%"
    out.append(Line(f"Gross margin was {t} in {p0}.", t, "ok", "margin level"))
    pp = gm[0] - gm[yo]
    if abs(pp) >= 0.3:
        verb = rng.choice(["expanded", "improved", "widened"]) if pp > 0 else rng.choice(["narrowed", "contracted", "declined"])
        if rng.random() < 0.5:
            t = f"{abs(pp):.1f} percentage points"
        else:
            t = f"{abs(pp) * 100:.0f} basis points"
        out.append(Line(f"Gross margin {verb} {t} year over year in {p0}.", t, "ok", "pp change"))
    oi = d["Operating income"]
    m = money(rng, c, oi[0])
    out.append(Line(rng.choice([f"Operating income was {m} in {p0}.", f"{p0} operating income came to {m}."]), m, "ok", "level"))
    om = 100 * oi[0] / rev[0]
    t = pct(om, rng=rng)
    if om > 0:
        out.append(Line(f"Operating margin was {t} in {p0}.", t, "ok", "derived margin"))
    ni = d["Net income"]
    if ni[0] > 0:
        m = money(rng, c, ni[0])
        out.append(Line(f"Net income was {m} in {p0}.", m, "ok", "level"))
    eps = d["Diluted EPS"]
    t = f"{c.symbol}{eps[0]:.2f}"
    out.append(Line(f"Diluted EPS was {t} in {p0}.", t, "ok", "level"))
    if eps[yo] > 0 and eps[0] > 0 and eps[0] / eps[yo] >= 2:
        out.append(Line(f"Diluted EPS more than doubled from {c.periods[yo]} to {p0}.", "more than doubled", "ok", "multiple"))
    cash = d["Cash"]
    m = money(rng, c, cash[0])
    out.append(Line(f"Cash and equivalents stood at {m} at the end of {p0}.", m, "ok", "level"))
    # segments
    i, j = rng.sample(range(len(c.segments)), 2)
    share = 100 * c.seg_values[i] / rev[0]
    t = pct(share, rng=rng)
    out.append(Line(rng.choice([f"{c.segments[i]} accounted for {t} of revenue in {p0}.",
                                f"{c.segments[i]} made up {t} of {p0} revenue."]), t, "ok", "share"))
    m = money(rng, c, c.seg_values[j])
    out.append(Line(f"{c.segments[j]} revenue was {m} in {p0}.", m, "ok", "segment level"))
    both = c.seg_values[i] + c.seg_values[j]
    m = money(rng, c, both)
    out.append(Line(f"{c.segments[i]} and {c.segments[j]} together brought in {m} in {p0}.", m, "ok", "sum"))
    # operations
    emp = d["Employees"]
    t = f"{emp[0]:,}"
    out.append(Line(f"The company had {t} employees at the end of {p0}.", t, "ok", "count"))
    cust = d["Customers"]
    rounded = round(cust[0], -2) if cust[0] < 10000 else round(cust[0], -3)
    t = f"{rounded:,.0f}"
    out.append(Line(f"It served about {t} customers in {p0}.", t, "ok", "about count"))
    churn = d["Churn (%)"]
    t = f"{churn[0]:.1f}%"
    out.append(Line(f"Customer churn was {t} in {p0}.", t, "ok", "level"))
    # a true qualifier
    if rev[0] >= 1000:
        floor = int(rev[0] / 100) / 10
        if floor * 1000 < rev[0] - 1:
            t = f"{c.symbol}{floor:.1f} billion"
            out.append(Line(f"Revenue topped {t} in {p0}.", t, "ok", "qualifier"))
    return out


# ---- planting mistakes -------------------------------------------------------------------------------------------

def _swap_digit(rng: random.Random, text: str) -> str | None:
    idx = [i for i, ch in enumerate(text) if ch.isdigit()]
    if not idx:
        return None
    i = rng.choice(idx[1:] or idx)
    new = str((int(text[i]) + rng.randint(2, 7)) % 10)
    if i == idx[0] and new == "0":
        new = "9"
    return text[:i] + new + text[i + 1:]


def _transpose(text: str) -> str | None:
    idx = [i for i, ch in enumerate(text) if ch.isdigit()]
    for a, b in zip(idx, idx[1:]):
        if b == a + 1 and text[a] != text[b]:
            return text[:a] + text[b] + text[a] + text[b + 1:]
    # across a decimal point or comma: 1.12 -> 1.21 handled above; 4.2 -> 2.4
    for a, b in zip(idx, idx[1:]):
        if text[a] != text[b]:
            return text[:a] + text[b] + text[a + 1:b] + text[a] + text[b + 1:]
    return None


def plant(rng: random.Random, c: Company, kind: str) -> Line | None:
    """One sentence with one planted mistake of the given kind."""
    p0, p1, p2 = c.periods
    d = c.data
    yo = 2 if not c.annual else 1
    rev, oi, ni, gm = d["Revenue"], d["Operating income"], d["Net income"], d["Gross margin (%)"]
    if kind == "digit":
        m = money(rng, c, rev[0], 1)
        bad = _swap_digit(rng, m)
        return Line(f"Revenue was {bad} in {p0}.", bad, kind) if bad and bad != m else None
    if kind == "transpose":
        t = f"{c.symbol}{d['Diluted EPS'][0]:.2f}"
        bad = _transpose(t)
        return Line(f"Diluted EPS was {bad} in {p0}.", bad, kind) if bad and bad != t else None
    if kind == "scale":
        metric, v = ("Operating income", oi[0]) if oi[0] >= 1 else ("Revenue", rev[0])
        if v >= 1000:
            bad = f"{c.symbol}{v / 1000:.1f} million"
        else:
            bad = f"{c.symbol}{v:,.0f} billion"
        return Line(f"{metric} was {bad} in {p0}.", bad, kind)
    if kind == "period":
        if abs(oi[1] - oi[0]) / max(1, abs(oi[0])) < 0.03:
            return None
        bad = money(rng, c, oi[1], 1)
        return Line(f"Operating income was {bad} in {p0}.", bad, kind)
    if kind == "metric":
        if abs(ni[0] - oi[0]) / max(1, abs(oi[0])) < 0.03:
            return None
        bad = money(rng, c, oi[0], 1)
        return Line(f"Net income was {bad} in {p0}.", bad, kind)
    if kind == "direction":
        g = change(rev[yo], rev[0])
        if abs(g) < 1:
            return None
        t = pct(g, 1)
        verb = "fell" if g > 0 else "rose"
        return Line(f"Revenue {verb} {t} year over year in {p0}.", t, kind)
    if kind == "points":
        pp = gm[0] - gm[yo]
        rel = change(gm[yo], gm[0])
        if abs(pp) < 0.5 or abs(abs(rel) - abs(pp)) < 0.3:
            return None
        verb = "improved" if pp > 0 else "declined"
        t = f"{abs(pp):.1f}%"
        return Line(f"Gross margin {verb} {t} year over year in {p0}.", t, kind)
    if kind == "base":
        if c.annual:
            return None
        g_yoy, g_qoq = change(rev[2], rev[0]), change(rev[1], rev[0])
        if abs(g_yoy - g_qoq) < 1.5 or (g_qoq > 0) != (g_yoy > 0) or abs(g_qoq) < 0.5:
            return None
        t = pct(g_qoq, 1)
        verb = "rose" if g_yoy > 0 else "fell"
        return Line(f"Revenue {verb} {t} year over year in {p0}.", t, kind)
    if kind == "rounding":
        if rev[0] < 1000:
            return None
        b = rev[0] / 1000
        wrong = round(b, 1) + (0.1 if b - round(b, 1) >= 0 else -0.1)
        if abs(wrong - b) <= 0.05 + 1e-9:
            return None  # 1.95 rounds either way; no wrong rounding to plant
        t = f"{c.symbol}{wrong:.1f} billion"
        return Line(f"Revenue was {t} in {p0}.", t, kind)
    if kind == "qualifier":
        if rev[0] < 1000:
            return None
        ceiling = (int(rev[0] / 100) + 1) / 10
        t = f"{c.symbol}{ceiling:.1f} billion"
        return Line(f"Revenue was more than {t} in {p0}.", t, kind)
    if kind == "invented":
        v = rev[0] * rng.uniform(0.1, 0.3)
        m = money(rng, c, v)
        return Line(rng.choice([f"Adjusted EBITDA was {m} in {p0}.", f"Free cash flow reached {m} in {p0}.",
                                f"Research and development spending was {m} in {p0}."]), m, kind)
    if kind == "currency":
        other = {"$": "€", "€": "$", "£": "$"}[c.symbol]
        m = money(rng, c, rev[0], 0, other)
        return Line(f"Revenue was {m} in {p0}.", m, kind)
    if kind == "share":
        i, j = rng.sample(range(len(c.segments)), 2)
        si, sj = (100 * c.seg_values[k] / rev[0] for k in (i, j))
        if abs(si - sj) < 3:
            return None
        t = pct(sj, 0)
        return Line(f"{c.segments[i]} accounted for {t} of revenue in {p0}.", t, kind)
    if kind == "sum":
        i, j = rng.sample(range(len(c.segments)), 2)
        both = c.seg_values[i] + c.seg_values[j]
        wrong = both * rng.choice([0.8, 0.85, 1.15, 1.2])
        m = money(rng, c, wrong, 1)
        return Line(f"{c.segments[i]} and {c.segments[j]} together brought in {m} in {p0}.", m, kind)
    raise ValueError(kind)


def case(seed: int, n_mistakes: int = 5) -> Case:
    rng = random.Random(seed)
    c = company(rng)
    shape = seed % 3
    cs = Case(f"case-{seed:04d}", c, sources(c, shape))
    lines = claims(rng, c)
    kinds = MISTAKES[:]
    rng.shuffle(kinds)
    planted = []
    for k in kinds:
        if len(planted) >= n_mistakes:
            break
        line = plant(rng, c, k)
        if line:
            planted.append(line)
    for line in planted:
        lines.insert(rng.randint(0, len(lines)), line)
    cs.lines = lines
    return cs


def cases(n: int, seed: int = 2026, n_mistakes: int = 5) -> list[Case]:
    return [case(seed * 1000 + i, n_mistakes) for i in range(n)]
