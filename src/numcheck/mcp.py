"""A Model Context Protocol server on stdio, with only the standard library.

Messages are JSON-RPC 2.0, one per line. stdout carries nothing but protocol
messages; anything for people goes to stderr. The server only reads: every
path a client sends is resolved inside one folder (--root).
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from . import __version__
from .check import Checker, Report
from .source import Sources, load, read_text

VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
MAX_TEXT = 2_000_000
MAX_SOURCES = 50

INSTRUCTIONS = (
    "numcheck checks every number in a text against the sources it should come from, with no model: each number "
    "comes back found (a source states it), derived (it follows from source figures; the formula is shown), "
    "contradicted (the sources give a different figure, with the likely reason: another period's figure, another "
    "metric's, off by a thousand, percent for percentage points, the wrong base, the wrong direction, a qualifier "
    "that doesn't hold, rounded too far) or unsupported. Call check_numbers on a draft before you send it, with the "
    "files the figures came from; fix what's contradicted, and either source or soften what's unsupported. Call "
    "read_sources to see which figures numcheck can find in the files."
)

_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_SOURCES = {"type": "array", "items": {"type": "string"}, "maxItems": MAX_SOURCES,
            "description": "source files (.md, .txt, .csv, .tsv, .json), relative to the server's folder"}

TOOLS = [
    {
        "name": "check_numbers",
        "title": "Check the numbers in a text",
        "description": (
            "Check every number in a text against source files. Give the text inline (text) or as a file (path). "
            "Sources are files (sources) and/or inline text (source_text: Markdown with tables, CSV or JSON)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "the text to check"},
                "path": {"type": "string", "description": "or: a .md/.txt file to check, relative to the server's folder"},
                "sources": _SOURCES,
                "source_text": {"type": "string", "description": "a source given inline"},
                "only_problems": {"type": "boolean", "description": "list only contradicted and unsupported numbers"},
            },
            "additionalProperties": False,
        },
        "outputSchema": {"type": "object", "properties": {"ok": {"type": "boolean"}, "counts": {"type": "object"},
                                                          "results": {"type": "array"}}},
        "annotations": {"title": "Check the numbers in a text", **_READ_ONLY},
    },
    {
        "name": "read_sources",
        "title": "List the figures in source files",
        "description": "The figures numcheck reads from source files: value, what it is, its period and where it is.",
        "inputSchema": {
            "type": "object",
            "properties": {"sources": _SOURCES, "source_text": {"type": "string"}},
            "additionalProperties": False,
        },
        "outputSchema": {"type": "object", "properties": {"facts": {"type": "array"}}},
        "annotations": {"title": "List the figures in source files", **_READ_ONLY},
    },
]


class ToolError(Exception):
    pass


class Server:
    def __init__(self, root: Path, out=None, inp=None):
        self.root = Path(root).resolve()
        self.out = out or sys.stdout
        self.inp = inp or sys.stdin
        self.version = VERSIONS[0]

    def send(self, msg) -> None:
        self.out.write(json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.out.flush()

    def serve(self) -> None:
        for line in self.inp:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self.send(_error(None, -32700, "parse error: not JSON"))
                continue
            if isinstance(msg, list):
                replies = [r for r in (self.handle(m) for m in msg) if r is not None]
                if replies or not msg:
                    self.send(replies or _error(None, -32600, "empty batch"))
                continue
            reply = self.handle(msg)
            if reply is not None:
                self.send(reply)

    def handle(self, msg) -> dict | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request: not JSON-RPC 2.0")
        method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if "id" not in msg:
            return None
        if not isinstance(method, str):
            return None if "result" in msg or "error" in msg else _error(mid, -32600, "invalid request: no method")
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                self.version = asked if asked in VERSIONS else VERSIONS[0]
                return _ok(mid, {"protocolVersion": self.version, "capabilities": {"tools": {"listChanged": False}},
                                 "serverInfo": {"name": "numcheck", "title": "numcheck", "version": __version__},
                                 "instructions": INSTRUCTIONS})
            if method == "ping":
                return _ok(mid, {})
            if method == "tools/list":
                tools = TOOLS if self._structured() else [
                    {k: v for k, v in t.items() if k not in ("outputSchema", "title")} for t in TOOLS]
                return _ok(mid, {"tools": tools})
            if method == "tools/call":
                return self.call(mid, params)
            if method in ("resources/list", "prompts/list"):
                return _ok(mid, {method.split("/")[0]: []})
            return _error(mid, -32601, f"method not found: {method}")
        except Exception as e:  # noqa: BLE001 - one bad request must not end the session
            print(traceback.format_exc(), file=sys.stderr)
            return _error(mid, -32603, f"internal error: {e}")

    def _structured(self) -> bool:
        return self.version >= "2025-06-18"

    def path(self, value) -> Path:
        """A client's path, resolved inside the root (symlinks followed first, so they can't lead out)."""
        if not isinstance(value, str) or not value.strip():
            raise ToolError("paths must be non-empty strings")
        p = Path(value)
        p = (p if p.is_absolute() else self.root / p).resolve()
        if not p.is_relative_to(self.root):
            raise ToolError(f"{value} is outside the folder this server reads ({self.root})")
        if not p.is_file():
            raise ToolError(f"{value} is not a file")
        return p

    def sources(self, args: dict) -> Sources:
        paths = args.get("sources") or []
        if not isinstance(paths, list) or len(paths) > MAX_SOURCES:
            raise ToolError(f"sources must be a list of at most {MAX_SOURCES} paths")
        srcs = load([self.path(p) for p in paths])
        inline = args.get("source_text")
        if isinstance(inline, str) and inline.strip():
            srcs.add(read_text(inline[:MAX_TEXT], "source_text"))
        if not srcs.names:
            raise ToolError("give sources (files) or source_text")
        return srcs

    def call(self, mid, params: dict) -> dict:
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return _error(mid, -32602, f"unknown tool: {name}")
        if not isinstance(args, dict):
            return self._fail(mid, "arguments must be an object")
        try:
            srcs = self.sources(args)
            if name == "read_sources":
                payload = {"facts": [{"value": f.show(), "kind": f.kind, "label": f.label,
                                      "period": f.period.label() if f.period else None, "where": f.where}
                                     for f in srcs.facts]}
                text = "\n".join(f"{x['value']}  {x['label']}  ({x['where']})" for x in payload["facts"]) or "no figures found"
            else:
                if isinstance(args.get("text"), str):
                    body, label = args["text"], "text"
                elif args.get("path"):
                    p = self.path(args["path"])
                    body, label = p.read_text(encoding="utf-8-sig"), str(p.relative_to(self.root))
                else:
                    raise ToolError("give the text to check (text) or a file (path)")
                if len(body) > MAX_TEXT:
                    raise ToolError(f"the text is longer than {MAX_TEXT:,} characters")
                report = Report(Checker(srcs).check_text(body), label)
                only = bool(args.get("only_problems"))
                payload = report.to_dict(only)
                text = report.format_text(only)
        except (ToolError, OSError, ValueError) as e:
            return self._fail(mid, str(e))
        content = [{"type": "text", "text": text}]
        if self._structured():
            return _ok(mid, {"content": content, "structuredContent": payload})
        content.append({"type": "text", "text": json.dumps(payload, ensure_ascii=False)})
        return _ok(mid, {"content": content})

    def _fail(self, mid, text: str) -> dict:
        return _ok(mid, {"content": [{"type": "text", "text": text}], "isError": True})


def _ok(mid, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def main(root: Path | str = ".") -> None:
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    Server(Path(root)).serve()
