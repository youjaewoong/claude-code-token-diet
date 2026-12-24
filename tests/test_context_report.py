import io
import os
import sys
import tempfile
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import context_report as cr  # noqa: E402

FAKE = """## Context Usage

**Model:** claude-example
**Tokens:** 46.6k / 1m (5%)

### Estimated usage by category

| Category | Tokens | Percentage |
|----------|--------|------------|
| System prompt | 2.7k | 0.3% |
| MCP tools (deferred) | 348.8k | 34.9% |
| Messages | 300 | 0.0% |
| Free space | 1m | 92.0% |

### MCP Tools

| Tool | Server | Tokens |
|------|--------|--------|
| mcp__alpha__one | alpha | 624 |
| mcp__alpha__two | alpha | 1.8k |
| mcp__beta__only | beta | 4.2k |

### Skills

| Skill | Source | Tokens |
|-------|--------|--------|
| demo | project | 99 |
"""


class ParseTokensTest(unittest.TestCase):
    def test_units(self):
        self.assertEqual(cr.parse_tokens("624"), 624)
        self.assertEqual(cr.parse_tokens("1.8k"), 1800)
        self.assertEqual(cr.parse_tokens("1m"), 1000000)
        self.assertEqual(cr.parse_tokens("1,234"), 1234)
        self.assertEqual(cr.parse_tokens("~130"), 130)
        self.assertEqual(cr.parse_tokens("< 20"), 20)
        self.assertIsNone(cr.parse_tokens("abc"))
        self.assertIsNone(cr.parse_tokens(""))


class ParseContextTest(unittest.TestCase):
    def test_categories_and_total(self):
        info = cr.parse_context(FAKE)
        self.assertEqual(info["total"], 46600)
        self.assertEqual(info["categories"][0], ("System prompt", 2700))
        self.assertEqual(dict(info["categories"])["MCP tools (deferred)"], 348800)
        self.assertEqual(dict(info["categories"])["Free space"], 1000000)

    def test_server_sums_only_from_mcp_tools_table(self):
        info = cr.parse_context(FAKE)
        self.assertEqual(info["servers"], {"alpha": [2, 2424], "beta": [1, 4200]})

    def test_agents_and_skills_tables(self):
        info = cr.parse_context(FAKE + "\n### Custom Agents\n\n| Agent Type | Source | Tokens |\n|---|---|---|\n| a1 | User | 141 |\n")
        self.assertEqual(info["agents"], {"a1": 141})
        self.assertEqual(info["skills"], {"demo": 99})

    def test_empty_or_garbage_input(self):
        for text in ("", "아무 말", "| a | b |\n|--|--|"):
            info = cr.parse_context(text)
            self.assertEqual((info["total"], info["categories"], info["servers"]), (None, [], {}))


class RenderTest(unittest.TestCase):
    def test_table_text(self):
        out = cr.render(cr.parse_context(FAKE))
        self.assertIn("Current context total: 46,600 tokens", out)
        self.assertIn("| System prompt | 2,700 |", out)
        self.assertIn("| beta | 1 | 4,200 |", out)
        self.assertIn("| Total | 3 | 6,624 |", out)
        # 토큰이 큰 서버가 먼저
        self.assertLess(out.index("| beta |"), out.index("| alpha |"))

    def test_empty_render_does_not_crash(self):
        out = cr.render(cr.parse_context(""))
        self.assertIn("category table not found", out)
        self.assertIn("no MCP tools", out)

    def test_main_reads_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ctx.txt")
            with open(path, "w", encoding="utf-8") as fp:
                fp.write(FAKE)
            out = io.StringIO()
            self.assertEqual(cr.main(["--input", path], stdout=out), 0)
            self.assertIn("| alpha | 2 | 2,424 |", out.getvalue())


if __name__ == "__main__":
    unittest.main()
