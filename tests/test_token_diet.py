import io
import json
import os
import sys
import tempfile
import time
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import connector_toggle as ct  # noqa: E402
import context_report as cr  # noqa: E402
import token_diet as td  # noqa: E402

FAKE = """## Context Usage

**Tokens:** 50.0k / 1m (5%)

### Estimated usage by category

| Category | Tokens | Percentage |
|----------|--------|------------|
| System prompt | 2.7k | 0.3% |
| Skills | 4.9k | 0.5% |
| Memory files | 300 | 0.0% |
| Messages | 13.8k | 1.4% |
| MCP tools (deferred) | 348.8k | 34.9% |
| Free space | 900k | 90% |

### MCP Tools

| Tool | Server | Tokens |
|------|--------|--------|
| mcp__claude_ai_Gmail__a | claude_ai_Gmail | 1k |
| mcp__claude_ai_Gmail__b | claude_ai_Gmail | 1k |
| mcp__claude_ai_Slack__a | claude_ai_Slack | 3k |
| mcp__local_tool__a | local_tool | 500 |

### Custom Agents

| Agent Type | Source | Tokens |
|------------|--------|--------|
| Reviewer | User | 141 |
| Planner | User | 150 |

### Skills

| Skill | Source | Tokens |
|-------|--------|--------|
| deploy | User | ~90 |
| api | User | < 20 |
| lint | User | ~130 |
"""


def read(path):
    with open(path, encoding="utf-8") as fp:
        return fp.read()


def tool_use_line(name):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "mcp__fake__should_not_count"}, {"type": "tool_use", "name": name, "input": {}}]}})


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def path(self, *p):
        return os.path.join(self.d, *p)


class NormJudgeTest(unittest.TestCase):
    def test_norm_matches_connector_and_server_names(self):
        self.assertEqual(td.norm("claude.ai Slack"), td.norm("claude_ai_Slack"))
        self.assertNotEqual(td.norm("claude.ai Slack"), td.norm("claude.ai Gmail"))

    def test_judge_with_tolerance(self):
        self.assertEqual(td.judge(1000, None, 300), ("first", None))
        self.assertEqual(td.judge(1300, 1000, 300), ("ok", 300))   # 오차 이내
        self.assertEqual(td.judge(1301, 1000, 300), ("regression", 301))
        self.assertEqual(td.judge(500, 1000, 300), ("ok", -500))


class HistoryTest(Base):
    def test_append_and_read_skips_broken_lines(self):
        p = self.path("sub", "h.jsonl")
        self.assertTrue(td.append_history(p, {"total": 10}))
        with open(p, "a") as fp:
            fp.write("{깨짐\n")
            fp.write('{"total": "x"}\n')
        td.append_history(p, {"total": 20})
        self.assertEqual([r["total"] for r in td.read_history(p)], [10, 20])

    def test_missing_file(self):
        self.assertEqual(td.read_history(self.path("none")), [])


class UsageTest(Base):
    def make_session(self, name, lines, age_days=0):
        os.makedirs(self.path("proj"), exist_ok=True)
        p = self.path("proj", name)
        with open(p, "w", encoding="utf-8") as fp:
            fp.write("\n".join(lines) + "\n")
        t = time.time() - age_days * 86400
        os.utime(p, (t, t))

    def test_counts_only_tool_use_and_recent_files(self):
        self.make_session("a.jsonl", [tool_use_line("mcp__claude_ai_Slack__post"), tool_use_line("mcp__claude_ai_Slack__read"),
                                      tool_use_line("Bash"), "깨진 줄 tool_use", '{"type": "tool_use"}'])
        self.make_session("old.jsonl", [tool_use_line("mcp__claude_ai_Gmail__x")], age_days=90)
        self.assertEqual(td.scan_usage(self.d, 30)["mcp"], {"claude_ai_slack": 2})

    def test_line_timestamp_excludes_old_calls_in_recent_file(self):
        old = json.loads(tool_use_line("mcp__claude_ai_Gmail__x"))
        old["timestamp"] = "2020-01-01T00:00:00.000Z"
        new = json.loads(tool_use_line("mcp__claude_ai_Slack__x"))
        new["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        self.make_session("a.jsonl", [json.dumps(old), json.dumps(new)])
        self.assertEqual(td.scan_usage(self.d, 30)["mcp"], {"claude_ai_slack": 1})

    def test_agents_and_skills(self):
        agent = json.dumps({"message": {"content": [{"type": "tool_use", "name": "Agent", "input": {"subagent_type": "Reviewer"}}]}})
        skill = json.dumps({"message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "data:Analyze"}}]}})
        slash = json.dumps({"message": {"content": "<command-name>/deploy</command-name>"}})
        self.make_session("a.jsonl", [agent, skill, slash])
        got = td.scan_usage(self.d, 30)
        self.assertEqual(got["agent"], {"reviewer": 1})
        self.assertEqual(got["skill"], {"data:analyze": 1, "analyze": 1, "deploy": 2})

    def test_missing_dir_is_empty(self):
        self.assertEqual(td.scan_usage(self.path("nope"), 30), {"mcp": {}, "agent": {}, "skill": {}})


class CandidatesTest(unittest.TestCase):
    def test_top_categories_exclude_free_and_deferred(self):
        info = cr.parse_context(FAKE)
        c = td.candidates(info, {"mcp": {"claude_ai_slack": 4}, "agent": {"reviewer": 1}, "skill": {"deploy": 1}})
        self.assertEqual([n for n, _ in c["categories"]], ["Messages", "Skills", "System prompt"])
        self.assertEqual([s for s, _c, _t in c["unused_servers"]], ["claude_ai_Gmail", "local_tool"])
        self.assertEqual(c["unused_agents"], [("Planner", 150)])
        self.assertEqual(c["unused_skills"], [("lint", 130), ("api", 20)])


class PruneTest(Base):
    def setUp(self):
        super().setUp()
        self.cfg, self.settings = self.path("c.json"), self.path("s.json")
        ct.write_json(self.cfg, {"connectors": {"claude.ai Gmail": "ON", "claude.ai Slack": "ON"}})
        ct.write_json(self.settings, {"env": {"A": "1"}})

    def denied(self):
        return [e["serverName"] for e in ct.load_json(self.settings).get("deniedMcpServers", [])]

    def test_keeps_only_when_total_drops(self):
        totals = iter([900])  # 첫 시도만 줄어든다
        res = td.prune_connectors(["claude_ai_gmail", "local_tool"], self.cfg, self.settings, lambda: next(totals), 1000, 5)
        self.assertEqual(res["kept"], [("claude.ai Gmail", 1000, 900)])
        self.assertEqual(res["skipped"], ["local_tool"])  # connectors.json 에 없는 이름은 안 건드린다
        self.assertEqual(self.denied(), ["claude.ai Gmail"])
        self.assertEqual(ct.load_json(self.settings)["env"], {"A": "1"})

    def test_reverts_when_not_reduced_or_measure_fails(self):
        for after in (1000, 1200, None):
            before_settings = read(self.settings)
            before_cfg = read(self.cfg)
            res = td.prune_connectors(["claude_ai_gmail"], self.cfg, self.settings, lambda a=after: a, 1000, 5)
            self.assertEqual((res["kept"], len(res["reverted"])), ([], 1))
            self.assertEqual(read(self.settings), before_settings)
            self.assertEqual(read(self.cfg), before_cfg)

    def test_max_rounds_limits_attempts(self):
        calls = []

        def measure():
            calls.append(1)
            return 100 - len(calls)

        res = td.prune_connectors(["claude_ai_gmail", "claude_ai_slack"], self.cfg, self.settings, measure, 1000, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(res["kept"]), 1)
        self.assertEqual(res["skipped"], ["claude.ai Slack"])

    def test_no_baseline_changes_nothing(self):
        before = read(self.settings)
        res = td.prune_connectors(["claude_ai_gmail"], self.cfg, self.settings, lambda: 1, None, 5)
        self.assertEqual(res["skipped"], ["claude_ai_gmail"])
        self.assertEqual(read(self.settings), before)

    def test_created_settings_removed_on_revert(self):
        os.remove(self.settings)
        td.prune_connectors(["claude_ai_gmail"], self.cfg, self.settings, lambda: 2000, 1000, 5)
        self.assertFalse(os.path.exists(self.settings))


class MainTest(Base):
    def setUp(self):
        super().setUp()
        self.ctx = self.path("ctx.txt")
        with open(self.ctx, "w", encoding="utf-8") as fp:
            fp.write(FAKE)
        self.hist = self.path("h.jsonl")

    def run_main(self, *extra, **kw):
        out = io.StringIO()
        rc = td.main(["--context-file", self.ctx, "--history", self.hist, "--projects-dir", self.path("none"), *extra],
                     out=out, **kw)
        return rc, out.getvalue()

    def test_first_record_then_normal_then_regression(self):
        rc, text = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("-> first record", text)
        self.assertIn("MCP servers with 0 calls", text)
        rc, text = self.run_main()
        self.assertEqual((rc, "-> ok" in text), (0, True))
        with open(self.hist, "w") as fp:
            fp.write(json.dumps({"total": 40000}) + "\n")
        rc, text = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("-> regression", text)

    def test_no_record_does_not_write(self):
        self.run_main("--no-record")
        self.assertFalse(os.path.exists(self.hist))

    def test_unreadable_context_exits_2(self):
        with open(self.ctx, "w") as fp:
            fp.write("아무 말")
        self.assertEqual(self.run_main()[0], 2)

    def test_dry_run_default_never_touches_settings(self):
        cfg, settings = self.path("c.json"), self.path("s.json")
        ct.write_json(cfg, {"connectors": {"claude.ai Gmail": "ON"}})
        self.run_main("--config", cfg, "--settings", settings)
        self.assertFalse(os.path.exists(settings))

    def test_apply_refuses_without_usage_history(self):
        cfg, settings = self.path("c.json"), self.path("s.json")
        ct.write_json(cfg, {"connectors": {"claude.ai Gmail": "ON"}})
        rc, text = self.run_main("--apply", "--config", cfg, "--settings", settings, measure_fn=lambda: 1)
        self.assertEqual(rc, 2)
        self.assertFalse(os.path.exists(settings))
        self.assertIn("cannot be trusted", text)

    def test_apply_with_injected_measure(self):
        cfg, settings = self.path("c.json"), self.path("s.json")
        ct.write_json(cfg, {"connectors": {"claude.ai Gmail": "ON", "claude.ai Slack": "ON"}})
        os.makedirs(self.path("proj"))
        with open(self.path("proj", "s.jsonl"), "w", encoding="utf-8") as fp:
            fp.write(tool_use_line("mcp__local_tool__a") + "\n")  # 다른 서버를 호출한 기록이 있어야 0건 판정을 믿는다
        rc, text = self.run_main("--apply", "--config", cfg, "--settings", settings, "--projects-dir", self.path("proj"),
                                 measure_fn=lambda: 48000)
        self.assertEqual(rc, 0)
        self.assertIn("kept: claude.ai Slack", text)
        self.assertIn("reverted: claude.ai Gmail", text)
        self.assertEqual(ct.parse_config(ct.load_json(cfg)), {"claude.ai Gmail": True, "claude.ai Slack": False})

    def test_json_output(self):
        rc, text = self.run_main("--json", "--no-record")
        data = json.loads(text)
        self.assertEqual((data["total"], data["verdict"]), (50000, "first"))


if __name__ == "__main__":
    unittest.main()
