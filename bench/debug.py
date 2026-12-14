"""Print numcheck's verdict for every line of one generated case: python bench/debug.py SEED [--all]"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import generate  # noqa: E402
from numcheck import check as nc, source  # noqa: E402

seed = int(sys.argv[1])
c = generate.case(seed)
srcs = source.Sources()
for name, text in c.sources.items():
    srcs.add(source.read_text(text, name))
results = nc.Checker(srcs).check_text(c.draft())
for i, line in enumerate(c.lines, 1):
    for r in results:
        if r.line != i:
            continue
        bad = (line.truth == "ok") == (r.verdict in (nc.CONTRADICTED, nc.UNSUPPORTED))
        if "--all" in sys.argv or bad and (r.text in line.target or line.target in r.text):
            cl = r.claim
            print(f"{i:3} {line.truth:9} {r.text!r:20} {r.verdict:12} {r.reason:9} {r.message[:150]}")
            print(f"      period={cl.period.label() if cl.period else '-'} base={cl.base.label() if cl.base else '-'} "
                  f"lag={cl.lag} cue={cl.cue} dir={cl.direction} q={cl.q.qualifier} words={ {k: round(v, 2) for k, v in cl.words.items()} }")
