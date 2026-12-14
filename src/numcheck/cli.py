"""Command line: check a text's numbers against sources, show what numcheck reads from
sources, run the MCP server, print client config."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, check_text
from .source import load

SNIPPETS = {
    "claude": "claude mcp add numcheck -- numcheck serve --root .",
    "codex": '[mcp_servers.numcheck]\ncommand = "numcheck"\nargs = ["serve", "--root", "/path/to/your/files"]\n\n# in ~/.codex/config.toml',
    "gemini": '{\n  "mcpServers": {\n    "numcheck": { "command": "numcheck", "args": ["serve", "--root", "/path/to/your/files"] }\n  }\n}\n\n// in ~/.gemini/settings.json',
    "cursor": '{\n  "mcpServers": {\n    "numcheck": { "command": "numcheck", "args": ["serve", "--root", "${workspaceFolder}"] }\n  }\n}\n\n// in .cursor/mcp.json',
    "desktop": '{\n  "mcpServers": {\n    "numcheck": { "command": "numcheck", "args": ["serve", "--root", "/path/to/your/files"] }\n  }\n}\n\n// in claude_desktop_config.json (Settings > Developer > Edit Config)',
}


def _read(path: str) -> tuple[str, str]:
    if path == "-":
        return sys.stdin.read(), "stdin"
    p = Path(path)
    return p.read_text(encoding="utf-8-sig"), p.name


def cmd_check(args) -> int:
    if not args.source:
        print("numcheck check: give at least one --source file", file=sys.stderr)
        return 2
    text, name = _read(args.text)
    report = check_text(text, load(args.source), name)
    if args.json:
        print(json.dumps(report.to_dict(args.problems), indent=2, ensure_ascii=False))
    else:
        color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        print(report.format_text(args.problems, color))
    flagged = [r for r in report.problems if args.strict or r.verdict == "contradicted"]
    return 1 if flagged else 0


def cmd_facts(args) -> int:
    srcs = load(args.sources)
    if args.json:
        print(json.dumps([{"value": f.show(), "kind": f.kind, "label": f.label,
                           "period": f.period.label() if f.period else None, "where": f.where} for f in srcs.facts],
                         indent=2, ensure_ascii=False))
        return 0
    for f in srcs.facts:
        period = f.period.label() if f.period else "-"
        print(f"{f.show():>20}  {f.kind:<8} {period:<12} {f.label}  ({f.where})")
    print(f"{len(srcs.facts)} figures from {len(srcs.names)} file(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="numcheck", description="Check every number in a text against its sources.")
    ap.add_argument("--version", action="version", version=f"numcheck {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="check the numbers in a text (a .md or .txt file, or - for stdin)")
    c.add_argument("text")
    c.add_argument("-s", "--source", action="append", default=[], help="a source file (.md, .txt, .csv, .tsv, .json); repeat for more")
    c.add_argument("--json", action="store_true", help="print the report as JSON")
    c.add_argument("--problems", action="store_true", help="show only contradicted and unsupported numbers")
    c.add_argument("--strict", action="store_true", help="exit 1 on unsupported numbers too, not only contradicted ones")
    c.set_defaults(fn=cmd_check)

    f = sub.add_parser("facts", help="list the figures numcheck reads from source files")
    f.add_argument("sources", nargs="+")
    f.add_argument("--json", action="store_true")
    f.set_defaults(fn=cmd_facts)

    s = sub.add_parser("serve", help="run the MCP server on stdio")
    s.add_argument("--root", default=".", help="the folder whose files the server may read (default: here)")
    s.set_defaults(fn=lambda a: (__import__("numcheck.mcp", fromlist=["main"]).main(a.root), 0)[1])

    g = sub.add_parser("config", help="print the MCP setup for a client")
    g.add_argument("client", choices=sorted(SNIPPETS))
    g.set_defaults(fn=lambda a: (print(SNIPPETS[a.client]), 0)[1])

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (OSError, ValueError) as e:
        print(f"numcheck: {e}", file=sys.stderr)
        return 2
