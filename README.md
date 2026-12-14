# numcheck

Check every number in an AI-written summary against the sources it came from.

Language models get numbers wrong in ways a quick read misses: they take last
quarter's figure, the line above's figure, a sequential change called year over
year, percent where it should be percentage points, millions for billions. An
exact-match check misses those, because the wrong number *is* in the source.
And it flags every correct growth rate, margin and share, because those aren't.

numcheck reads the text and the sources the way an analyst would. Each number
gets one of four verdicts:

- **found**: a source states it, for the same metric and the same period;
- **derived**: it follows from source figures, and the formula is shown;
- **contradicted**: the sources give a different figure, with the likely reason;
- **unsupported**: nothing in the sources speaks to it.

It needs no model and no network, and it's pure Python with no dependencies.

```
$ numcheck check examples/draft.md -s examples/results.md -s examples/kpis.json --problems
draft.md
  line 9    $455 million   CONTRADICTED the sources give $612 million (Operating income, Q3 2025); $455 million is the Q2 2025 figure
                                        (another period's figure)
  line 10   20%            CONTRADICTED the sources imply +16.9% (Revenue, Q3 2024 to Q3 2025: ($4,213 million - $3,604 million) / $3,604 million); 20% matches the change from Q2 2025 instead (+19.96%)
                                        (measured against the wrong base)
  line 11   $1.05 million  CONTRADICTED the sources give $1,053 million (Europe Revenue ($m), Q3 2025); the claim is a thousand times too small: check the units ($1.05 million)
                                        (off by a factor of a thousand or more)
  line 12   $1.21          CONTRADICTED the sources give $1.12 (Diluted EPS ($), Q3 2025); the same digits in a different order
                                        (digits swapped)
  line 13   $4.2 billion   CONTRADICTED Revenue, Q3 2025 is right, but it rose from $3,604 million in Q3 2024
                                        (wrong direction)
  line 14   31%            CONTRADICTED the sources imply 13.01% ($548 million / $4,213 million); the same digits in a different order
                                        (digits swapped)
  line 15   $901 million   UNSUPPORTED  no source states or implies this (the sources never mention 'adjusted', 'ebitda')
11 found, 4 derived, 6 contradicted, 1 unsupported
```

The same draft's right numbers come back like this: `17%` derived from
`($4,213 million - $3,604 million) / $3,604 million = +16.9%`, `$4.2 billion`
found at `results.md, line 7, Revenue / Q3 2025`, and `14.5%` derived as an
operating margin, `$612 million / $4,213 million`. The company and its figures
are made up.

## Results

On 300 generated cases (made-up companies, three source shapes, 4,907 right
numbers written the way people write them and 1,500 planted mistakes of 14
kinds), compared with a value lookup that counts a number as supported when the
same value appears anywhere in the sources:

| | numcheck | value lookup |
|---|---:|---:|
| Right numbers verified | 4,907 of 4,907 | 3,399 of 4,907 |
| False alarms | 0 | 1,508 (30.7%) |
| Planted mistakes caught | 1,500 of 1,500 | 1,121 of 1,500 |
| Another period's or another metric's figure caught | 237 of 237 | 0 of 237 |

numcheck was built against that generator, so those numbers show what it
covers, not how accurate it is on new text. For that there are held-out sets,
written one document at a time in styles the generator doesn't produce (a board
update, a press release, an investor letter, an analyst note, an AI assistant's
answer, an earnings-call recap), labelled by hand, and run once, blind, before
anything was changed:

| Held-out set, first blind run | Right numbers verified | Mistakes caught |
|---|---:|---:|
| Set 1 (4 documents) | 35 of 50 | 19 of 19 |
| Set 2 (2 documents, written after fixing what set 1 found) | 12 of 22 | 10 of 10 |

Every first run found reader gaps. Most of set 2's false alarms came from one:
British "up 8.3% on H2 2024" wasn't read as a comparison, and that year-ago
period carried into every bullet after it. [bench/HELDOUT-LOG.md](bench/HELDOUT-LOG.md)
lists each gap and its fix. The current results for both sets are 69 of 72
right numbers verified and 28 of 29 mistakes caught, but those runs are no
longer blind. The full tables, by mistake and by kind of claim, are in
[docs/results.md](docs/results.md).

## How it works

1. **Numbers.** It reads values the way a person does: `$4.2 billion` is
   4,200,000,000, give or take 50 million, because that's what the rounding
   allows. It knows percent from percentage points (`150 bps` is 1.5 points),
   multiples (`doubled`), fractions (`a third of`), ranges (`$3 to $4
   billion`), qualifiers (`more than`, `about`, `topped`) and signs
   (`+0.4%`). It skips numbers that are only labels: note 4, section 2.1,
   COVID-19, B2B, list markers.
2. **Periods.** It reads Q3 2025, 3Q25, the third quarter, H1, FY2025, Q2
   FY26, March and bare years. "Year over year", "sequentially", "from Q2",
   "since January" and "a year earlier" name the base of a change. A sentence
   with no period takes the one before it. In a list, every bullet takes the
   period of the line that introduces the list.
3. **What each number is about.** Each number gets the words around it,
   weighted by distance. In "net income of $301 million translated into diluted
   earnings per share of $2.14", the words of one number don't count for the
   other.
4. **Sources.** Markdown tables, CSV and JSON are read like an analyst reads
   them. A header of periods makes the columns periods. A note such as "(in $
   millions)", "$m" or `"unit": "millions"` scales the money but not the
   percentages, per-share figures or headcounts. Prose in the sources counts
   too.
5. **Derivations.** Percent changes, percentage-point moves, multiples,
   margins, shares, sums, and full years from their quarters or halves. Each
   one carries an interval from the precision of its inputs, so a claim passes
   only if the source's own rounding allows it.
6. **Diagnosis.** When the sources clearly give the figure and the claim
   doesn't match it, numcheck looks for why. Is the claim another period's
   figure, or another metric's? Is it off by a thousand? Is it a percent where
   points were meant, a change from the wrong base, the wrong direction? Does
   a qualifier fail, did a figure get rounded too far, or did two digits swap?

## Use

```sh
pip install git+https://github.com/Jasonmoshiri/numcheck
numcheck check draft.md -s results.md -s kpis.json          # every number
numcheck check draft.md -s results.md --problems --json     # only what needs fixing, as JSON
numcheck facts results.md kpis.json                         # what numcheck reads from the sources
```

`check` exits with 1 when a number is contradicted, or with `--strict` when one
is unsupported too, so it can gate a pipeline.

From Python:

```python
from numcheck import check_text

report = check_text(draft, ["results.md", "kpis.json"])
for r in report.problems:
    print(r.line, r.text, r.verdict, r.reason, r.message)
```

As an MCP server, for an agent to check its own draft before sending it:

```sh
claude mcp add numcheck -- numcheck serve --root .
numcheck config codex        # or gemini, cursor, desktop: prints the setup
```

It offers two read-only tools, `check_numbers` and `read_sources`, and reads
only files inside `--root`.

## Limits

- English only. Numbers written with a decimal comma (`1.234,5`) aren't read.
- It doesn't derive ratios of two different metrics beyond margins and
  shares: runway (cash ÷ burn) and revenue per employee come back
  unsupported. It doesn't chain derivations either: operating expenses from
  revenue, gross margin and operating income come back unsupported.
- A contradiction needs the claim to name every word of the source's label.
  "Churn was 3.4%" against a row called "Customer churn" comes back
  unsupported, not contradicted.
- It accepts any derived value that the source's rounding allows. With 71 and
  63 in whole millions, "rose 12%" passes, because the true change could be
  anywhere from 11.0% to 14.4%.
- It never calls a sum contradicted, because which parts were added is
  rarely clear. A sum that doesn't add up comes back unsupported.
- Other tools work differently. Exact-match checkers (for example
  [grounded-guard](https://github.com/LiChudikang/grounded-guard) and
  [llmground](https://pypi.org/project/llmground/)) look for the value itself.
  The World Bank's [Proof-Carrying Numbers](https://github.com/worldbank/pcn)
  has numbers carry a reference to their source, checked when they're shown.
  numcheck needs nothing from the model that wrote the text.

## How it's built

I ship software by directing AI coding agents and owning its correctness.
numcheck was built with Claude Code. Its held-out sets were run blind before
any fix, and their first results stay in the log.

## License

MIT
