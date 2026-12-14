"""Reading numbers, periods and context the way a person would."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from numcheck import context, numbers, periods  # noqa: E402
from numcheck.periods import Period  # noqa: E402


def one(text):
    qs = numbers.find(text, [(m.start, m.end) for m in periods.find(text)])
    assert len(qs) == 1, [q.text for q in qs]
    return qs[0]


class Numbers(unittest.TestCase):
    def test_money_scale_and_precision(self):
        q = one("Revenue was $4.2 billion.")
        self.assertEqual((q.kind, q.currency, q.value), ("money", "USD", 4.2e9))
        self.assertAlmostEqual(q.step, 5e7)  # 4.2 billion means 4.15 to 4.25 billion
        self.assertEqual(one("sales of €312m").value, 312e6)
        self.assertEqual(one("EUR 48 million").currency, "EUR")

    def test_percent_points_and_basis_points(self):
        self.assertEqual(one("up 2 percentage points").kind, "points")
        q = one("down 150 bps")
        self.assertEqual((q.kind, q.value), ("points", 1.5))
        self.assertEqual(one("margin rose 3 points").kind, "points")
        self.assertEqual(one("churn of 3.1%").kind, "percent")

    def test_words_fractions_multiples(self):
        self.assertAlmostEqual(one("about a third of sales").value, 100 / 3)
        self.assertEqual(one("profit doubled").value, 2)
        q = one("two million users")
        self.assertEqual((q.value, q.step), (2e6, 5e5))

    def test_labels_and_codes_are_not_claims(self):
        text = "See note 4 and section 2.1; COVID-19 hit B2B sales in Q3 2025 at 10:30."
        self.assertEqual(numbers.find(text, [(m.start, m.end) for m in periods.find(text)]), [])

    def test_ranges_share_unit_and_scale(self):
        qs = numbers.find("between $3 and $4 billion")
        self.assertEqual([q.value for q in qs], [3e9, 4e9])

    def test_signs_qualifiers_durations(self):
        self.assertEqual(one("roughly flat (+0.4%)").explicit, 1)
        self.assertEqual(one("more than $5 billion").qualifier, "over")
        self.assertEqual(one("revenue topped $5 billion").qualifier, "over")
        self.assertEqual(one("runway of 24 months").kind, "duration")

    def test_accounting_negative_in_a_cell(self):
        self.assertEqual(numbers.cell_quantity("(5.2)").value, -5.2)


class Periods(unittest.TestCase):
    def test_forms(self):
        found = [m.period for m in periods.find("Q3 2025, 3Q25, the third quarter of 2025, H1 2025, FY2024, March 2026")]
        self.assertEqual(found, [Period("Q", 3, 2025)] * 3 + [Period("H", 1, 2025), Period("FY", 0, 2024),
                                                              Period("M", 3, 2026)])
        self.assertEqual(periods.find("Q2 FY26")[0].period, Period("Q", 2, 2026))

    def test_previous(self):
        self.assertEqual(Period("Q", 1, 2026).previous("seq"), Period("Q", 4, 2025))
        self.assertEqual(Period("Q", 3, 2025).previous("yoy"), Period("Q", 3, 2024))
        self.assertEqual(Period("M", 1, 2026).previous("seq"), Period("M", 12, 2025))

    def test_relative(self):
        self.assertEqual(periods.relative("up 7% year over year"), "yoy")
        self.assertEqual(periods.relative("up 7% sequentially"), "seq")
        self.assertEqual(periods.relative("up 7% month over month"), "seq")

    def test_compatible(self):
        self.assertFalse(periods.compatible(Period("Q", 3, 2025), Period("Q", 2, 2025)))
        self.assertFalse(periods.compatible(Period("Y", 0, 2025), Period("Q", 3, 2025)))
        self.assertTrue(periods.compatible(Period("Q", 3, 0), Period("Q", 3, 2025)))


class Context(unittest.TestCase):
    def claims(self, text):
        return {c.q.text: c for c in context.claims(text)}

    def test_change_level_and_base(self):
        cs = self.claims("Revenue rose 20% to $4.2 billion in Q3 2025, up from $3.5bn in Q2.")
        self.assertEqual((cs["20%"].cue, cs["20%"].direction), ("change", 1))
        self.assertEqual(cs["$4.2 billion"].cue, "level")
        self.assertEqual(cs["$4.2 billion"].period, Period("Q", 3, 2025))
        self.assertEqual(cs["$3.5bn"].role, "base")
        self.assertEqual(cs["$3.5bn"].period, Period("Q", 2, 2025))  # the year comes from Q3 2025

    def test_share_is_not_a_rise(self):
        c = self.claims("North America made up 62% of revenue.")["62%"]
        self.assertEqual(c.cue, "share")

    def test_more_than_is_not_a_base(self):
        c = self.claims("Diluted EPS more than doubled from Q2 2024 to Q2 2025.")["doubled"]
        self.assertEqual((c.role, c.period, c.base), ("", Period("Q", 2, 2025), Period("Q", 2, 2024)))

    def test_a_year_earlier(self):
        cs = self.claims("Cash was $640 million at the end of 2025, vs. $590 million a year earlier.")
        self.assertEqual(cs["$590 million"].period, Period("Y", 0, 2024))

    def test_words_belong_to_their_own_number(self):
        cs = self.claims("Net income of $301 million translated into diluted earnings per share of $2.14.")
        self.assertGreater(cs["$301 million"].words["net"], cs["$301 million"].words.get("diluted", 0))
        self.assertLess(cs["$301 million"].words.get("diluted", 0), 0.45)

    def test_period_carries_to_the_next_sentence(self):
        cs = self.claims("In Q3 2025 revenue was $4.2 billion. Operating margin was 14.5%.")
        self.assertEqual((cs["14.5%"].period, cs["14.5%"].period_said), (Period("Q", 3, 2025), False))

    def test_evaluative_verbs_leave_direction_open(self):
        c = self.claims("The operating ratio improved 80 bps to 89.1%.")["80 bps"]
        self.assertEqual((c.cue, c.direction), ("change", 0))


if __name__ == "__main__":
    unittest.main()
