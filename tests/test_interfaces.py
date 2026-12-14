"""The command line and the MCP server."""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from numcheck import mcp  # noqa: E402

EXAMPLES = ROOT / "examples"


def run_cli(*args):
    env = {"PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8", "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")}
    return subprocess.run([sys.executable, "-m", "numcheck", *args], capture_output=True, text=True, encoding="utf-8",
                          env=env, cwd=ROOT)


class Cli(unittest.TestCase):
    def test_check_exit_codes(self):
        bad = run_cli("check", "examples/draft.md", "-s", "examples/results.md", "-s", "examples/kpis.json")
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("CONTRADICTED", bad.stdout)
        with tempfile.TemporaryDirectory() as d:
            good = Path(d) / "good.md"
            good.write_text("Revenue was $4.2 billion in Q3 2025, up 16.9% year over year.\n", encoding="utf-8")
            ok = run_cli("check", str(good), "-s", "examples/results.md")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

    def test_json_and_strict(self):
        out = run_cli("check", "examples/draft.md", "-s", "examples/results.md", "-s", "examples/kpis.json", "--json", "--problems")
        report = json.loads(out.stdout)
        self.assertFalse(report["ok"])
        self.assertTrue(all(r["verdict"] in ("contradicted", "unsupported") for r in report["results"]))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.md"
            p.write_text("Adjusted EBITDA was $901 million in Q3 2025.\n", encoding="utf-8")
            self.assertEqual(run_cli("check", str(p), "-s", "examples/results.md").returncode, 0)
            self.assertEqual(run_cli("check", str(p), "-s", "examples/results.md", "--strict").returncode, 1)

    def test_facts_and_usage(self):
        out = run_cli("facts", "examples/results.md")
        self.assertIn("Operating income", out.stdout)
        self.assertEqual(run_cli("check", "examples/draft.md").returncode, 2)


class Mcp(unittest.TestCase):
    def session(self, *messages, root=EXAMPLES):
        inp = io.StringIO("\n".join(json.dumps(m) for m in messages) + "\n")
        out = io.StringIO()
        mcp.Server(root, out=out, inp=inp).serve()
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def call(self, name, args, root=EXAMPLES):
        replies = self.session({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                               {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": args}},
                               root=root)
        return replies[1]["result"]

    def test_initialize_and_list(self):
        replies = self.session({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                               {"jsonrpc": "2.0", "method": "notifications/initialized"},
                               {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(replies), 2)  # the notification gets no reply
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"check_numbers", "read_sources"})

    def test_check_numbers(self):
        res = self.call("check_numbers", {"path": "draft.md", "sources": ["results.md", "kpis.json"], "only_problems": True})
        self.assertFalse(res.get("isError"))
        sc = res["structuredContent"]
        self.assertFalse(sc["ok"])
        self.assertTrue(any(r["reason"] == "period" for r in sc["results"]))
        inline = self.call("check_numbers", {"text": "Revenue was $4.2 billion in Q3 2025.", "sources": ["results.md"]})
        self.assertTrue(inline["structuredContent"]["ok"])

    def test_paths_stay_inside_the_root(self):
        res = self.call("check_numbers", {"text": "x", "sources": ["../README.md"]})
        self.assertTrue(res["isError"])
        self.assertIn("outside", res["content"][0]["text"])

    def test_read_sources_inline(self):
        res = self.call("read_sources", {"source_text": "Metric,2025\nRevenue ($m),12\n"})
        self.assertEqual(res["structuredContent"]["facts"][0]["value"], "$12 million")


if __name__ == "__main__":
    unittest.main()
