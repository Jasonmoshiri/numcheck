# Held-out runs

The hand-written sets are run once, blind, as soon as they're written, and that
first result is logged here before anything is changed. After that a set is no
longer blind: fixes that follow from it are general (a reader gap, not a
special case for one sentence), and the next set is written fresh to test them.

| Set | Written | First blind run: right numbers verified | False alarms | Mistakes caught | With the right reason |
|---|---|---:|---:|---:|---:|
| [heldout/](heldout/) (board update, press release, investor letter, analyst note) | after the generator was frozen | 35 of 50 | 15 | 19 of 19 | 17 |
| [heldout2/](heldout2/) (AI-assistant answer, earnings-call recap) | after the fixes from set 1 | 12 of 22 | 10 | 10 of 10 | 8 |

What set 1 found, and was fixed afterwards:

- month names without a year ("from February") weren't read as periods;
- "since January" wasn't read as the base of a change;
- "an increase of 12%" was read as a level, not a change;
- "+0.4%" wasn't read as a change;
- "improved" was taken to mean "went up", which is wrong for a cost ratio;
- a money figure could be matched against a headcount;
- a full-year figure couldn't be checked against four quarters;
- in a sentence with two metrics ("net income of $301 million translated into
  diluted earnings per share of $2.14"), the words of one number counted
  against the other.

What set 2 found, and was fixed afterwards:

- British "up 8.3% on H2 2024" wasn't read as a comparison, so H2 2024 became
  the period of every bullet that followed (8 of its 10 false alarms);
- "EBIT margin" wasn't derived (margins were only derived from an "income" line);
- "3 points" wasn't read as percentage points;
- a threshold inside a table label ("Customers with ARR over $100k") wasn't
  treated as stated by the source;
- in a bulleted list, one bullet's period ("for the full year 2025") carried to
  the bullets after it; now bullets take the period of the line that introduces
  the list;
- a change was blamed on "the wrong base" when it matched a change over three
  periods; now only the year-ago and the previous period count as the usual
  wrong base.

One planted mistake in set 2 is still not caught, by design: "EBIT rose 12%"
when the table has 71 and 63 (12.7%). Those are whole millions, so the change
they allow runs from 11.0% to 14.4%, and numcheck accepts any claim inside what
the source's own rounding allows.

Still out of scope, and still flagged as unsupported: ratios of two different
metrics other than margins and shares (runway = cash / burn, revenue per
employee), and figures that need two steps (operating expenses = revenue ×
gross margin − operating income).
