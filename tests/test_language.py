"""User-visible output is English unless TOKEN_DIET_LANG=ko."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import connector_toggle as ct  # noqa: E402
import context_report as cr  # noqa: E402
import diagnose as dg  # noqa: E402
import inject_dedupe as dd  # noqa: E402
import irreversible_git_guard as guard  # noqa: E402
import token_ceiling as tc  # noqa: E402
import token_diet as td  # noqa: E402

HANGUL = re.compile("[가-힣]")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
INFO = {"total": 5000, "categories": [("Messages", 10)], "memory": [],
        "servers": {"alpha": [2, 300]}, "agents": {"a%d" % i: 10 for i in range(20)}, "skills": {"s": 5}}
NO_USAGE = {"mcp": {}, "agent": {}, "skill": {}}
GIT_COMMANDS = ("git push -f", "git push -d origin x", "git push origin :x", "git push --mirror",
                "git push origin +main", "git branch -D x", "git branch -d -f x")


def captured(fn, *args, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            fn(*args, **kw)
        except SystemExit:
            pass
    return out.getvalue()


def help_texts():
    mains = {"token_ceiling": tc.main, "connector_toggle": ct.main, "context_report": cr.main, "diagnose": dg.main,
             "token_diet": td.main, "inject_dedupe": dd.main, "git_guard": guard.main}
    return {"help " + name: captured(fn, ["--help"]) for name, fn in mains.items()}


def ceiling_texts(d):
    out = {}

    def run(name, *args):
        buf = io.StringIO()
        tc.main(["--repo", d, *args], out=buf)
        out[name] = buf.getvalue()

    def write(text):
        with open(os.path.join(d, "CLAUDE.md"), "w") as fp:
            fp.write(text)
        subprocess.run(GIT + ["-C", d, "add", "CLAUDE.md"], check=True, capture_output=True)

    subprocess.run(GIT + ["-C", d, "init", "-q"], check=True, capture_output=True)
    run("no config")
    run("init without files", "--init")
    write("a" * 100)
    run("init", "--init")
    run("init again", "--init")
    run("table")
    write("a" * 200)
    run("blocked commit", "--staged")
    write("a" * 50)
    run("ratchet", "--ratchet")
    return out


def connector_texts(d):
    cfg, settings = os.path.join(d, "c.json"), os.path.join(d, "s.json")
    out = {}

    def run(name, *args):
        buf = io.StringIO()
        ct.main(["--config", cfg, "--settings", settings, *args], out=buf)
        out[name] = buf.getvalue()

    run("missing connectors")
    ct.write_json(cfg, {"connectors": {"g": "OFF"}})
    run("dry run")
    run("apply", "--apply")
    run("no change")
    ct.write_json(cfg, {"connectors": {"g": "ON"}})
    run("unblock")
    return out


def config_errors(d):
    out = {}
    cases = [("shape", lambda: ct.parse_config([])), ("name", lambda: ct.parse_config({"connectors": {" ": "ON"}})),
             ("value", lambda: ct.parse_config({"connectors": {"a": 1}})),
             ("denied", lambda: ct.compute({"deniedMcpServers": "x"}, {}))]
    path = os.path.join(d, "bad.json")
    for i, body in enumerate(("{", "[]", '{"files": ["a"], "ceilings": []}')):
        def load(body=body):
            with open(path, "w") as fp:
                fp.write(body)
            tc.load_config(path)
        cases.append(("ceiling config %d" % i, load))
    for name, fn in cases:
        try:
            fn()
        except (ct.ConfigError, tc.ConfigError) as exc:
            out["error " + name] = str(exc)
    return out


def report_texts():
    usage = NO_USAGE
    pruned = {"kept": [("a", 10, 9)], "reverted": [("b", 9, None)], "skipped": ["c"]}
    cands = td.candidates(INFO, usage)
    empty = {"categories": [], "unused_servers": [], "unused_agents": [], "unused_skills": []}
    many = dict(cands, unused_servers=[("s%d" % i, 1, 1) for i in range(11)])
    blocks = {"a": "rule a", "b": "rule b"}
    with tempfile.TemporaryDirectory() as cache:
        dd.render("s", blocks, cache)
        again = dd.render("s", {"a": "rule a"}, cache)
    with mock.patch.object(dg, "claude_md_warnings", return_value=[("CLAUDE.md", 300, 40)]):
        diagnosis = dg.render(dg.build_report(INFO, usage, 30))
    out = {"diagnose": diagnosis,
           "diagnose empty": dg.render(dg.build_report(dict(INFO, servers={}, agents={}, skills={}), usage, 30)),
           "context report": cr.render(INFO), "context report empty": cr.render(cr.parse_context("")),
           "diet": td.render(5000, 4000, 300, "regression", 1000, many, 30, pruned),
           "diet empty": td.render(5000, None, 300, "first", None, empty, 30, None),
           "dedupe": again}
    for cmd in GIT_COMMANDS:
        buf = io.StringIO()
        guard.main([], stdin=io.StringIO(json.dumps({"tool_input": {"command": cmd}})), stdout=buf)
        out["guard " + cmd] = json.loads(buf.getvalue())["hookSpecificOutput"]["permissionDecisionReason"]
    return out


def all_texts():
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        return {**help_texts(), **ceiling_texts(a), **connector_texts(b), **config_errors(b), **report_texts()}


class LanguageTest(unittest.TestCase):
    def texts(self, lang):
        env = {} if lang is None else {"TOKEN_DIET_LANG": lang}
        with mock.patch.dict(os.environ, env):
            if lang is None:
                os.environ.pop("TOKEN_DIET_LANG", None)
            return all_texts()

    def test_english_by_default_and_for_other_values(self):
        for lang in (None, "", "en", "fr"):
            for name, text in self.texts(lang).items():
                with self.subTest(lang=lang, surface=name):
                    self.assertTrue(text.strip())
                    self.assertIsNone(HANGUL.search(text), text)

    def test_korean_when_asked(self):
        for name, text in self.texts("ko").items():
            with self.subTest(surface=name):
                self.assertRegex(text, HANGUL)


if __name__ == "__main__":
    unittest.main()
