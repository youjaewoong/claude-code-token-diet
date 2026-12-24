import io
import json
import os
import sys
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks"))
import irreversible_git_guard as g  # noqa: E402

BLOCKED = [
    "git push --force",
    "git push -f origin main",
    "git push origin main --force-with-lease",
    "git push --force-with-lease=main origin main",
    "git push -fu origin feat",
    "git push origin +main",
    "git push origin +HEAD:main",
    "git push origin --delete feat/x",
    "git push -d origin feat/x",
    "git push origin :feat/x",
    "git push --mirror backup",
    "git branch -D feat/x",
    "git branch -fd feat/x",
    "git branch --delete --force feat/x",
    "git -C /repo push -f",
    "git -c core.editor=vi push --force",
    "cd /repo && git push --force",
    "echo ok; git push -f",
    "git fetch\ngit push -f",
    "FOO=1 git push -f",
    "sudo git push -f",
    "/usr/bin/git push -f",
    'bash -c "git push -f origin main"',
    "git push -f # 주석 뒤에도 잡는다",
    'git push "origin" "--force"',
    "git push 'unterminated -f",
]

ALLOWED = [
    "git push",
    "git push origin main",
    "git push -u origin feat/x",
    "git push --dry-run --force origin main",
    "git push -n -f",
    "git push --tags",
    "git branch -d merged-branch",
    "git branch --delete merged-branch",
    "git branch -a",
    "git branch feat/x",
    "git status",
    "git log --oneline -5",
    'echo "git push --force"',
    "grep -n 'git push -f' README.md",
    "ls -f",
    "git commit -m 'fix -f flag'",
    "",
    "   ",
]


class ClassifyTest(unittest.TestCase):
    def test_blocked(self):
        for cmd in BLOCKED:
            with self.subTest(cmd=cmd):
                self.assertTrue(g.classify(cmd), cmd)

    def test_allowed(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertEqual(g.classify(cmd), [], cmd)


class MainTest(unittest.TestCase):
    def run_hook(self, payload, *argv):
        out, err = io.StringIO(), io.StringIO()
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        rc = g.main(list(argv), stdin=io.StringIO(raw), stdout=out, stderr=err)
        return rc, out.getvalue(), err.getvalue()

    def test_ask_mode_returns_permission_decision(self):
        rc, out, _ = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "git push -f"}})
        self.assertEqual(rc, 0)
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertIn("force push (-f)", decision["permissionDecisionReason"])

    def test_deny_mode_exits_2(self):
        rc, out, err = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "git branch -D x"}},
                                     "--mode", "deny")
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("local branch force delete", err)

    def test_safe_command_is_silent(self):
        rc, out, err = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "git push origin main"}})
        self.assertEqual((rc, out, err), (0, "", ""))

    def test_other_tools_and_garbage_are_ignored(self):
        for payload in ({"tool_name": "Read", "tool_input": {"file_path": "x"}},
                        {"tool_name": "Bash", "tool_input": {}},
                        {"tool_name": "Bash", "tool_input": {"command": 5}},
                        "not json", "[]", "null"):
            with self.subTest(payload=payload):
                self.assertEqual(self.run_hook(payload), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
