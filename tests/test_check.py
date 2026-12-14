"""Verdicts and reasons, on a small made-up report."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from numcheck import check_text, read_text, source  # noqa: E402

REPORT = """# Pellucid Labs: Q3 2025 results

## Summary (in $ millions, except per-share data)

| | Q3 2025 | Q2 2025 | Q3 2024 |
|---|---:|---:|---:|
| Revenue | 4,213 | 3,512 | 3,604 |
| Gross margin (%) | 41.5 | 40.4 | 40.0 |
| Operating income | 612 | 455 | 498 |
| Net income | 451 | 330 | 372 |
| Diluted EPS ($) | 1.12 | 0.84 | 0.91 |
| Employees | 1,240 | 1,198 | 1,105 |

## Revenue by region, Q3 2025

| Region | Revenue ($m) |
|---|---:|
| North America | 2,612 |
| Europe | 1,053 |
| Asia Pacific | 548 |

Customer churn was 3.1% in the quarter, down from 3.4% in Q2 2025.
"""


def verdicts(text):
    rep = check_text(text, read_text(REPORT, "report.md"))
    return {r.text: r for r in rep.results}


class Verdicts(unittest.TestCase):
    def test_found_rounded_and_rescaled(self):
        r = verdicts("Revenue was $4.2 billion in Q3 2025.")["$4.2 billion"]
        self.assertEqual(r.verdict, "found")
        self.assertIn("line 7", r.evidence[0].where)
        self.assertEqual(verdicts("Revenue was $4,213 million in Q3 2025.")["$4,213 million"].verdict, "found")

    def test_derived_changes_with_formula(self):
        r = verdicts("Revenue rose 16.9% year over year in Q3 2025.")["16.9%"]
        self.assertEqual(r.verdict, "derived")
        self.assertIn("$3,604 million", r.formula)
        self.assertEqual(verdicts("Revenue rose 20% sequentially in Q3 2025.")["20%"].verdict, "derived")
        self.assertEqual(verdicts("Gross margin expanded 150 basis points year over year in Q3 2025.")
                         ["150 basis points"].verdict, "derived")

    def test_derived_margin_share_and_sum(self):
        self.assertEqual(verdicts("Operating margin was 14.5% in Q3 2025.")["14.5%"].verdict, "derived")
        self.assertEqual(verdicts("North America accounted for 62% of revenue in Q3 2025.")["62%"].verdict, "derived")
        self.assertEqual(verdicts("Europe and Asia Pacific together brought in $1.6 billion in Q3 2025.")
                         ["$1.6 billion"].verdict, "derived")

    def test_contradicted_reasons(self):
        cases = {
            "Operating income was $455 million in Q3 2025.": ("$455 million", "period"),
            "Net income was $612 million in Q3 2025.": ("$612 million", "metric"),
            "Europe revenue was $1.05 million in Q3 2025.": ("$1.05 million", "scale"),
            "Revenue fell 16.9% year over year in Q3 2025.": ("16.9%", "direction"),
            "Revenue rose 20% year over year in Q3 2025.": ("20%", "base"),
            "Gross margin improved 1.5% year over year in Q3 2025.": ("1.5%", "points"),
            "Diluted EPS was $1.21 in Q3 2025.": ("$1.21", "digits"),
            "Revenue was more than $4.3 billion in Q3 2025.": ("$4.3 billion", "qualifier"),
            "Revenue was $4.3 billion in Q3 2025.": ("$4.3 billion", "rounding"),
            "Revenue was €4.2 billion in Q3 2025.": ("€4.2 billion", "currency"),
        }
        for text, (number, reason) in cases.items():
            with self.subTest(text=text):
                r = verdicts(text)[number]
                self.assertEqual((r.verdict, r.reason), ("contradicted", reason), r.message)

    def test_direction_of_a_level(self):
        r = verdicts("Revenue fell to $4.2 billion in Q3 2025, compared with Q3 2024.")["$4.2 billion"]
        self.assertEqual((r.verdict, r.reason), ("contradicted", "direction"))

    def test_unsupported(self):
        r = verdicts("Adjusted EBITDA was $901 million in Q3 2025.")["$901 million"]
        self.assertEqual(r.verdict, "unsupported")
        self.assertIn("never mention", r.message)

    def test_a_different_metric_is_not_found(self):
        # Net income and operating income share a word; the claim names the other one
        self.assertEqual(verdicts("Net income was $451 million in Q3 2025.")["$451 million"].verdict, "found")
        self.assertNotEqual(verdicts("Net income was $612 million in Q3 2025.")["$612 million"].verdict, "found")

    def test_money_is_not_a_headcount(self):
        self.assertNotEqual(verdicts("Revenue per employee was $1,240 in Q3 2025.")["$1,240"].verdict, "found")

    def test_prose_source_and_period(self):
        self.assertEqual(verdicts("Churn fell to 3.1% in Q3 2025.")["3.1%"].verdict, "found")
        r = verdicts("Customer churn was 3.4% in Q3 2025.")["3.4%"]
        self.assertEqual((r.verdict, r.reason), ("contradicted", "period"))

    def test_years_and_small_counts_are_skipped(self):
        vs = verdicts("In 2025 the two regions grew.")
        self.assertEqual({r.verdict for r in vs.values()}, {"skipped"})


class Sources(unittest.TestCase):
    def test_csv_with_unit_labels(self):
        s = source.read_text("Metric,Q1 2026,Q4 2025\nRevenue ($m),120.5,110.0\nGross margin (%),61.0,60.2\nCustomers,800,760\n",
                             "kpi.csv")
        by = {(f.label.split(",")[0], f.period.label()): f for f in s.facts}
        self.assertEqual(by[("Revenue ($m)", "Q1 2026")].value, 120.5e6)
        self.assertEqual(by[("Gross margin (%)", "Q1 2026")].kind, "percent")
        customers = by[("Customers", "Q1 2026")]
        self.assertEqual((customers.value, customers.countable), (800, True))

    def test_json_records_with_units(self):
        data = {"company": "Pellucid Labs", "currency": "USD", "unit": "millions",
                "quarters": [{"quarter": "Q3 2025", "arr": 15200, "customers": 8450, "churn_pct": 2.1}]}
        s = source.read_text(json.dumps(data), "kpi.json")
        by = {f.label.split(",")[0]: f for f in s.facts}
        self.assertEqual((by["arr"].value, by["arr"].currency), (15200e6, "USD"))
        self.assertEqual(by["customers"].value, 8450)  # a count: the money unit doesn't apply
        self.assertEqual(by["churn pct"].kind, "percent")
        self.assertIn("Pellucid Labs", s.entities)

    def test_table_periods_in_rows(self):
        s = source.read_text("| Year | Revenue ($bn) |\n|---|---|\n| 2024 | 1.2 |\n| 2025 | 1.5 |\n", "t.md")
        self.assertEqual(sorted((f.period.year, f.value) for f in s.facts), [(2024, 1.2e9), (2025, 1.5e9)])

    def test_full_year_from_quarters(self):
        csv = "Metric,Q1 2025,Q2 2025,Q3 2025,Q4 2025\nRevenue ($m),100,110,120,130\n"
        rep = check_text("Revenue for 2025 was $460 million.", source.read_text(csv, "q.csv"))
        self.assertEqual(rep.results[0].verdict, "derived")


if __name__ == "__main__":
    unittest.main()
