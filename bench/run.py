"""Run numcheck on generated cases and on the hand-written held-out set, and write docs/results.md.

    python bench/run.py                 # 300 generated cases, seed 2026, plus the held-out set
    python bench/run.py --cases 30      # the quick run CI does
    python bench/run.py --write-cases   # also write each case's files to bench/out/ for reading

For every line of a draft the bench knows the number under test and whether it's
right. A right number should come back found or derived; a planted mistake should
come back contradicted or unsupported, and, for contradicted, with the reason that
matches what was planted.

The baseline is a value lookup: a number counts as supported when the same value
appears anywhere in the sources, whatever it's about. That's how exact-match
grounding checkers work. It uses numcheck's own number reader, so the comparison
is only about context and derivation.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import generate  # noqa: E402
from numcheck import check as nc  # noqa: E402
from numcheck import context, source  # noqa: E402

FLAGGED = (nc.CONTRADICTED, nc.UNSUPPORTED)
# the reasons that count as naming the planted mistake
REASON_FOR = {
    "digit": {"value", "rounding", "digits"}, "transpose": {"digits"}, "scale": {"scale"}, "period": {"period"},
    "metric": {"metric"}, "direction": {"direction"}, "points": {"points"}, "base": {"base"}, "rounding": {"rounding"},
    "qualifier": {"qualifier"}, "currency": {"currency"}, "share": {"metric", "value", "digits", "rounding"},
    "invented": set(), "sum": set(),
}


def find_result(results, line_no: int, target: str):
    on_line = [r for r in results if r.line == line_no]
    for r in on_line:
        if r.text == target:
            return r
    for r in on_line:
        if r.text in target or target in r.text:
            return r
    return None


def baseline_flags(results, sources: source.Sources) -> dict[int, bool]:
    """Value lookup: is the number anywhere in the sources (any metric, any period)?"""
    out = {}
    for r in results:
        c = r.claim
        lo, hi = nc.claim_range(c)
        mag = (min(abs(lo), abs(hi)), max(abs(lo), abs(hi)))
        hit = any(nc.fits(c, f) and nc.overlaps(mag, (abs(f.value) - f.step, abs(f.value) + f.step))
                  for f in sources.facts)
        out[id(r)] = not hit
    return out


def run_case(case_lines, srcs: source.Sources, draft: str):
    results = nc.Checker(srcs).check_text(draft)
    base = baseline_flags(results, srcs)
    rows = []
    for i, line in enumerate(case_lines, 1):
        r = find_result(results, i, line.target)
        rows.append((line, r, base.get(id(r)) if r else None))
    return rows


def score(all_rows):
    s = {"ok": 0, "ok_verified": 0, "ok_flagged": 0, "ok_skipped": 0, "ok_unread": 0,
         "bad": 0, "bad_caught": 0, "bad_reason": 0, "bad_unread": 0,
         "base_ok_flagged": 0, "base_bad_caught": 0}
    by_mistake = defaultdict(Counter)
    by_note = defaultdict(Counter)
    false_alarms = []
    misses = []
    wrong_reason = []
    for line, r, base_flag in all_rows:
        if line.truth == "ok":
            s["ok"] += 1
            by_note[line.note]["n"] += 1
            if r is None:
                s["ok_unread"] += 1
                by_note[line.note]["unread"] += 1
                continue
            if r.verdict in (nc.FOUND, nc.DERIVED):
                s["ok_verified"] += 1
                by_note[line.note]["verified"] += 1
            elif r.verdict in FLAGGED:
                s["ok_flagged"] += 1
                by_note[line.note]["flagged"] += 1
                false_alarms.append((line, r))
            else:
                s["ok_skipped"] += 1
            if base_flag:
                s["base_ok_flagged"] += 1
                by_note[line.note]["base_flagged"] += 1
        else:
            s["bad"] += 1
            m = by_mistake[line.truth]
            m["n"] += 1
            if r is None:
                s["bad_unread"] += 1
                m["unread"] += 1
                misses.append((line, r))
                continue
            if r.verdict in FLAGGED:
                s["bad_caught"] += 1
                m["caught"] += 1
                want = REASON_FOR[line.truth]
                if (not want and r.verdict in FLAGGED) or r.reason in want or \
                        (line.truth == "invented" and r.verdict == nc.UNSUPPORTED):
                    s["bad_reason"] += 1
                    m["reason"] += 1
                else:
                    wrong_reason.append((line, r))
            else:
                misses.append((line, r))
            if base_flag:
                s["base_bad_caught"] += 1
                m["base_caught"] += 1
    s["wrong_reason"] = wrong_reason
    return s, by_mistake, by_note, false_alarms, misses


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


HELDOUT = [HERE / "heldout", HERE / "heldout2"]


def heldout_cases(folder: Path):
    """Hand-written cases: <folder>/<name>/ with sources/*, draft.md and labels.json."""
    out = []
    if not folder.exists():
        return out
    for d in sorted(p for p in folder.iterdir() if p.is_dir()):
        labels = json.loads((d / "labels.json").read_text(encoding="utf-8"))
        draft = (d / "draft.md").read_text(encoding="utf-8")
        lines = draft.split("\n")
        case_lines = []
        for i, text in enumerate(lines, 1):
            labs = labels.get(str(i)) or []
            for lab in labs if isinstance(labs, list) else [labs]:
                case_lines.append((i, generate.Line(text, lab["target"], lab["truth"], lab.get("note", "held-out"))))
        srcs = source.load(sorted((d / "sources").iterdir()))
        out.append((d.name, case_lines, srcs, draft))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=300)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--write-cases", action="store_true")
    ap.add_argument("--no-docs", action="store_true")
    ap.add_argument("-v", action="store_true", help="list mistakes caught with another reason")
    args = ap.parse_args()

    t0 = time.perf_counter()
    rows_all, by_shape = [], defaultdict(list)
    cases = generate.cases(args.cases, args.seed)
    for k, c in enumerate(cases):
        srcs = source.Sources()
        for name, text in c.sources.items():
            srcs.add(source.read_text(text, name))
        rows = run_case(c.lines, srcs, c.draft())
        rows_all += rows
        by_shape[k % 3] += rows
        if args.write_cases:
            out = HERE / "out" / c.name
            out.mkdir(parents=True, exist_ok=True)
            for name, text in c.sources.items():
                (out / name).write_text(text, encoding="utf-8")
            (out / "draft.md").write_text(c.draft(), encoding="utf-8")
            (out / "labels.json").write_text(json.dumps(
                {str(i): {"target": l.target, "truth": l.truth, "note": l.note} for i, l in enumerate(c.lines, 1)},
                indent=1), encoding="utf-8")
    elapsed = time.perf_counter() - t0
    s, by_mistake, by_note, false_alarms, misses = score(rows_all)

    held = []
    for folder in HELDOUT:
        held_rows = []
        for name, case_lines, srcs, draft in heldout_cases(folder):
            results = nc.Checker(srcs).check_text(draft)
            base = baseline_flags(results, srcs)
            for i, line in case_lines:
                r = find_result(results, i, line.target)
                held_rows.append((line, r, base.get(id(r)) if r else None))
        if held_rows:
            held.append((folder.name, score(held_rows)))
        if held_rows and "-v" in sys.argv:
            for line, r, base_flag in held_rows:
                got = f"{r.verdict} {r.reason} {r.message[:150]}" if r else "not read"
                mark = "  " if r and ((line.truth == "ok") == (r.verdict in (nc.FOUND, nc.DERIVED, nc.SKIPPED))) else "XX"
                print(f"  {mark} {folder.name} {line.truth:9} {line.target!r:20} -> {got}")

    print(f"{len(cases)} generated cases, {s['ok']} right numbers, {s['bad']} planted mistakes, {elapsed:.1f} s")
    print(f"  right numbers verified: {s['ok_verified']}/{s['ok']} ({pct(s['ok_verified'], s['ok'])}), "
          f"false alarms {s['ok_flagged']} ({pct(s['ok_flagged'], s['ok'])}), not read {s['ok_unread']}")
    print(f"  mistakes caught: {s['bad_caught']}/{s['bad']} ({pct(s['bad_caught'], s['bad'])}), "
          f"with the right reason {s['bad_reason']} ({pct(s['bad_reason'], s['bad'])}), not read {s['bad_unread']}")
    print(f"  value-lookup baseline: caught {s['base_bad_caught']}/{s['bad']} ({pct(s['base_bad_caught'], s['bad'])}), "
          f"false alarms {s['base_ok_flagged']}/{s['ok']} ({pct(s['base_ok_flagged'], s['ok'])})")
    for k in generate.MISTAKES:
        m = by_mistake.get(k)
        if m:
            print(f"    {k:10} {m['caught']:4}/{m['n']:<4} reason {m['reason']:4}  baseline {m['base_caught']:4}")
    for note, m in sorted(by_note.items()):
        print(f"    ok {note:15} verified {m['verified']:4}/{m['n']:<4} flagged {m['flagged']:3}  baseline flagged {m['base_flagged']:4}")
    for name, hs in held:
        h = hs[0]
        print(f"{name}: right {h['ok_verified']}/{h['ok']} verified, {h['ok_flagged']} false alarms; "
              f"mistakes {h['bad_caught']}/{h['bad']} caught, {h['bad_reason']} with the right reason; "
              f"baseline caught {h['base_bad_caught']}, false alarms {h['base_ok_flagged']}")
    for line, r in false_alarms[:12]:
        print("  FALSE ALARM:", line.text, "|", r.verdict, r.reason, r.message[:160])
    for line, r in s["wrong_reason"][:20] if "-v" in sys.argv else []:
        print("  REASON:", line.truth, "|", line.text, "|", r.verdict, r.reason, r.message[:140])
    for line, r in misses[:12]:
        print("  MISSED:", line.truth, "|", line.text, "|", (r.verdict + " " + r.message[:120]) if r else "not read")
    if not args.no_docs:
        write_docs(args, s, by_mistake, by_note, held, elapsed, len(cases), by_shape)
    return 0


def write_docs(args, s, by_mistake, by_note, held, elapsed, n_cases, by_shape) -> None:
    lines = ["# numcheck benchmark results", "",
             f"Generated by `python bench/run.py --cases {args.cases} --seed {args.seed}`. Every company, figure and "
             "sentence is made up by [bench/generate.py](../bench/generate.py).", "",
             f"{n_cases} cases: each has sources (a Markdown report with tables and notes, a CSV with JSON KPIs, or JSON "
             "records with Markdown notes) and a draft summary with one claim per line. "
             f"{s['ok']} lines carry a right number (rounded, rescaled, derived or reworded the way people write them) "
             f"and {s['bad']} carry a planted mistake.", "",
             "Read the generated results as coverage, not accuracy. The checker was built against this generator, so "
             "it handles what the generator writes. For text written another way, the better estimate is the first, "
             "blind run on each hand-written held-out set (see [bench/HELDOUT-LOG.md](../bench/HELDOUT-LOG.md)): 35 of 50 "
             "and 12 of 22 right numbers verified, and every planted mistake caught (19 of 19, 10 of 10).", "",
             "## Overall", "",
             "| | numcheck | value-lookup baseline |", "|---|---:|---:|",
             f"| Right numbers verified (found or derived) | {s['ok_verified']} of {s['ok']} ({pct(s['ok_verified'], s['ok'])}) | "
             f"{s['ok'] - s['base_ok_flagged']} of {s['ok']} ({pct(s['ok'] - s['base_ok_flagged'], s['ok'])}) |",
             f"| False alarms on right numbers | {s['ok_flagged']} ({pct(s['ok_flagged'], s['ok'])}) | "
             f"{s['base_ok_flagged']} ({pct(s['base_ok_flagged'], s['ok'])}) |",
             f"| Planted mistakes caught | {s['bad_caught']} of {s['bad']} ({pct(s['bad_caught'], s['bad'])}) | "
             f"{s['base_bad_caught']} of {s['bad']} ({pct(s['base_bad_caught'], s['bad'])}) |",
             f"| Caught with the right reason | {s['bad_reason']} ({pct(s['bad_reason'], s['bad'])}) | (gives no reason) |",
             "",
             "The value-lookup baseline treats a number as supported when the same value appears anywhere in the "
             "sources. That's how exact-match grounding checkers work. It reads numbers with numcheck's own reader, "
             "so the gap comes only from context (which metric, which period) and derivation.", "",
             "## By mistake", "",
             "| Planted mistake | Cases | Caught | Right reason | Baseline caught |", "|---|---:|---:|---:|---:|"]
    names = {"digit": "a digit changed", "transpose": "two digits swapped", "scale": "millions for billions (or back)",
             "period": "another period's figure", "metric": "another metric's figure", "direction": "rose for fell",
             "points": "percent written for percentage points", "base": "sequential change called year over year",
             "rounding": "rounded the wrong way", "qualifier": "\"more than\" that doesn't hold",
             "invented": "a metric the sources don't have", "currency": "wrong currency symbol",
             "share": "another segment's share", "sum": "a combined figure that doesn't add up"}
    for k in generate.MISTAKES:
        m = by_mistake.get(k)
        if not m:
            continue
        reason = "-" if not REASON_FOR[k] and k != "invented" else f"{m['reason']} ({pct(m['reason'], m['n'])})"
        lines.append(f"| {names[k]} | {m['n']} | {m['caught']} ({pct(m['caught'], m['n'])}) | {reason} | "
                     f"{m['base_caught']} ({pct(m['base_caught'], m['n'])}) |")
    lines += ["", "For a sum that doesn't add up there is no reason to name: numcheck never calls a sum contradicted, "
              "because which parts were added is rarely clear enough; it reports the sum as unsupported. A metric the "
              "sources don't have counts as named when it comes back unsupported.", "",
              "## Right numbers, by how they were written", "",
              "| Claim | Lines | Verified | False alarms | Baseline false alarms |", "|---|---:|---:|---:|---:|"]
    for note, m in sorted(by_note.items(), key=lambda kv: -kv[1]["n"]):
        lines.append(f"| {note} | {m['n']} | {m['verified']} ({pct(m['verified'], m['n'])}) | {m['flagged']} | "
                     f"{m['base_flagged']} |")
    lines += ["", "Derived claims (percent changes, percentage-point moves, margins, shares, sums) are where the "
              "value-lookup baseline raises its false alarms: those numbers appear nowhere in the sources as written.", ""]
    shape_names = ["Markdown report", "CSV + JSON KPIs", "JSON records + Markdown notes"]
    lines += ["## By source shape", "", "| Sources | Right numbers verified | False alarms | Mistakes caught |",
              "|---|---:|---:|---:|"]
    for k in range(3):
        ss = score(by_shape[k])[0]
        lines.append(f"| {shape_names[k]} | {pct(ss['ok_verified'], ss['ok'])} | {ss['ok_flagged']} | "
                     f"{ss['bad_caught']} of {ss['bad']} ({pct(ss['bad_caught'], ss['bad'])}) |")
    if held:
        lines += ["", "## Held-out sets", "",
                  "Hand-written cases in prose the generator doesn't produce, labelled by hand. Each set was run once, "
                  "blind, as soon as it was written; that first result is in [bench/HELDOUT-LOG.md](../bench/HELDOUT-LOG.md) "
                  "together with what each set exposed and what was fixed. The table below is the current result, so it "
                  "is no longer blind; the first-run numbers are the honest estimate for text unlike the generator's.", "",
                  "| Set | Right numbers verified | False alarms | Mistakes caught | Right reason | Baseline caught | Baseline false alarms |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for name, hs in held:
            h = hs[0]
            lines.append(f"| {name} | {h['ok_verified']} of {h['ok']} | {h['ok_flagged']} | {h['bad_caught']} of {h['bad']} | "
                         f"{h['bad_reason']} | {h['base_bad_caught']} | {h['base_ok_flagged']} |")
    lines += ["", f"The run took {elapsed:.1f} s for the generated cases on one CPU core, with no model and no network.", ""]
    (HERE.parent / "docs" / "results.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
