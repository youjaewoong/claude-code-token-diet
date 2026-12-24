import io
import json
import os
import sys
import tempfile
import time
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import context_report as cr  # noqa: E402
import diagnose as dg  # noqa: E402

CTX = """## Context Usage

**Tokens:** 50.0k / 1m (5%)

### Estimated usage by category

| Category | Tokens | Percentage |
|----------|--------|------------|
| System prompt | 2.7k | 0.3% |
| Memory files | 4.3k | 0.4% |
| Skills | 300 | 0.0% |

### MCP Tools

| Tool | Server | Tokens |
|------|--------|--------|
| mcp__alpha__a | alpha | 3k |
| mcp__alpha__b | alpha | 2k |
| mcp__used_srv__a | used_srv | 9k |
| mcp__tiny__a | tiny | 100 |

### Custom Agents

| Agent Type | Source | Tokens |
|------------|--------|--------|
| reviewer | User | 800 |
| planner | User | 150 |

### Memory Files

| Type | Path | Tokens |
|------|------|--------|
| User | {claude_md} | 4k |
| Project | /fake/MEMORY.md | 300 |

### Skills

| Skill | Source | Tokens |
|-------|--------|--------|
| deploy | User | ~90 |
| lint | User | ~130 |
"""


def tool_use(name, inp=None):
    return json.dumps({"message": {"content": [{"type": "tool_use", "name": name, "input": inp or {}}]}})


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = self._tmp.name
        self.claude_md = os.path.join(self.d, "CLAUDE.md")
        with open(self.claude_md, "w", encoding="utf-8") as fp:
            fp.write("규칙\n" * 250)
        self.ctx = os.path.join(self.d, "ctx.txt")
        with open(self.ctx, "w", encoding="utf-8") as fp:
            fp.write(CTX.replace("{claude_md}", self.claude_md))
        self.proj = os.path.join(self.d, "projects", "p")
        os.makedirs(self.proj)
        with open(os.path.join(self.proj, "s.jsonl"), "w", encoding="utf-8") as fp:
            fp.write("\n".join([tool_use("mcp__used_srv__a"), tool_use("Agent", {"subagent_type": "reviewer"}),
                                tool_use("Skill", {"skill": "deploy"})]) + "\n")

    def tearDown(self):
        self._tmp.cleanup()

    def report(self):
        with open(self.ctx, encoding="utf-8") as fp:
            info = cr.parse_context(fp.read())
        usage = dg.td.scan_usage(os.path.join(self.d, "projects"), 30)
        return dg.build_report(info, usage, 30)


class ReportTest(Base):
    def test_unused_sorted_by_tokens(self):
        rows = self.report()["unused"]
        self.assertEqual([(r["kind"], r["name"], r["tokens"]) for r in rows],
                         [("mcp_server", "alpha", 5000), ("agent", "planner", 150), ("skill", "lint", 130),
                          ("mcp_server", "tiny", 100)])

    def test_used_items_are_not_recommended(self):
        names = {r["name"] for r in self.report()["unused"]}
        self.assertFalse(names & {"used_srv", "reviewer", "deploy"})

    def test_claude_md_warning_over_200_lines(self):
        warn = self.report()["claude_md_warnings"]
        self.assertEqual([(w["lines"], w["tokens"]) for w in warn], [(250, 4000)])

    def test_no_warning_at_200_lines(self):
        with open(self.claude_md, "w", encoding="utf-8") as fp:
            fp.write("x\n" * 200)
        self.assertEqual(self.report()["claude_md_warnings"], [])

    def test_three_actions_ordered_by_saving(self):
        actions = self.report()["actions"]
        self.assertEqual(len(actions), 3)
        self.assertEqual([a["tokens"] for a in actions], [5000, 4000, 150])
        self.assertIn("alpha", actions[0]["text"])
        self.assertIn("CLAUDE.md", actions[1]["text"])

    def test_total_unused(self):
        self.assertEqual(self.report()["unused_total_tokens"], 5380)


class MainTest(Base):
    def run_main(self, *extra):
        out = io.StringIO()
        rc = dg.main(["--context-file", self.ctx, "--projects-dir", os.path.join(self.d, "projects"), *extra], out=out)
        return rc, out.getvalue()

    def test_text_output(self):
        rc, text = self.run_main()
        self.assertEqual(rc, 0)
        for needle in ("Current context total: 50,000", "[Tokens by category]", "[Memory files, per file]", "| MCP server | alpha | tools: 2 | 5,000 |",
                       "[3 things to do first]", "1. Turn off MCP server alpha"):
            self.assertIn(needle, text)

    def test_json_output(self):
        rc, text = self.run_main("--json")
        data = json.loads(text)
        self.assertEqual((rc, data["total"], len(data["actions"])), (0, 50000, 3))
        self.assertEqual(data["servers"][0], {"name": "used_srv", "tools": 1, "tokens": 9000, "calls": 1})

    def test_missing_projects_dir_does_not_recommend_everything(self):
        out = io.StringIO()
        dg.main(["--context-file", self.ctx, "--projects-dir", os.path.join(self.d, "none"), "--json"], out=out)
        self.assertEqual(json.loads(out.getvalue())["unused"], [])

    def test_unreadable_context(self):
        with open(self.ctx, "w") as fp:
            fp.write("아무 말")
        self.assertEqual(self.run_main()[0], 2)

    def test_read_only(self):
        before = sorted(os.listdir(self.d)), os.path.getmtime(self.claude_md)
        self.run_main()
        self.assertEqual((sorted(os.listdir(self.d)), os.path.getmtime(self.claude_md)), before)


if __name__ == "__main__":
    unittest.main()
