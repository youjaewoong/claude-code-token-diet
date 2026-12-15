import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import token_ceiling as tc  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def git(repo, *args):
    subprocess.run(GIT[:1] + ["-C", repo] + GIT[1:] + list(args), check=True, capture_output=True)


class RepoCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = self._tmp.name
        git(self.repo, "init", "-q", "-b", "main")
        self.write("CLAUDE.md", "a" * 1000)
        self.write("notes.md", "n" * 5000)  # 상시 로딩이 아닌 파일
        git(self.repo, "add", "CLAUDE.md", "notes.md")
        git(self.repo, "commit", "-q", "-m", "init")
        self.cfg_path = os.path.join(self.repo, tc.CONFIG_NAME)
        self.cfg = {"files": ["CLAUDE.md", ".claude/agents/*.md"], "ceilings": {"files_bytes": 1200}, "first_call_noise_pct": 3}
        tc.save_config(self.cfg_path, self.cfg)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fp:
            fp.write(text)

    def stage(self, *paths):
        git(self.repo, "add", *paths)


class StagedGateTest(RepoCase):
    def test_growth_over_ceiling_is_blocked(self):
        self.write("CLAUDE.md", "a" * 1300)
        self.stage("CLAUDE.md")
        problems = tc.check_staged(self.repo, tc.load_config(self.cfg_path))
        self.assertEqual(len(problems), 1)
        self.assertIn("CLAUDE.md +300", problems[0])

    def test_growth_within_ceiling_passes(self):
        self.write("CLAUDE.md", "a" * 1150)
        self.stage("CLAUDE.md")
        self.assertEqual(tc.check_staged(self.repo, tc.load_config(self.cfg_path)), [])

    def test_already_over_but_shrinking_passes(self):
        self.write("CLAUDE.md", "a" * 2000)
        self.stage("CLAUDE.md")
        git(self.repo, "commit", "-q", "-m", "grow")
        self.write("CLAUDE.md", "a" * 1900)  # 아직 상한(1200) 위지만 줄었다
        self.stage("CLAUDE.md")
        self.assertEqual(tc.check_staged(self.repo, tc.load_config(self.cfg_path)), [])

    def test_already_over_same_size_passes(self):
        self.write("CLAUDE.md", "a" * 2000)
        self.stage("CLAUDE.md")
        git(self.repo, "commit", "-q", "-m", "grow")
        self.write("CLAUDE.md", "b" * 2000)  # 내용만 바뀌고 크기는 같다
        self.stage("CLAUDE.md")
        self.assertEqual(tc.check_staged(self.repo, tc.load_config(self.cfg_path)), [])

    def test_unrelated_files_are_not_measured(self):
        self.write("notes.md", "n" * 90000)
        self.stage("notes.md")
        self.assertEqual(tc.check_staged(self.repo, tc.load_config(self.cfg_path)), [])

    def test_new_always_loaded_file_counts(self):
        self.write(".claude/agents/x.md", "x" * 500)
        self.stage(".claude/agents/x.md")
        self.assertEqual(len(tc.check_staged(self.repo, tc.load_config(self.cfg_path))), 1)

    def test_main_exit_codes(self):
        self.write("CLAUDE.md", "a" * 1300)
        self.stage("CLAUDE.md")
        out = io.StringIO()
        self.assertEqual(tc.main(["--repo", self.repo, "--staged"], out=out), 1)
        self.assertIn("토큰 상한", out.getvalue())
        git(self.repo, "reset", "-q")  # 스테이징 해제
        self.assertEqual(tc.main(["--repo", self.repo, "--staged"], out=io.StringIO()), 0)


class MeasureAndRatchetTest(RepoCase):
    def test_over_status_and_exit(self):
        self.write("CLAUDE.md", "a" * 1300)
        out = io.StringIO()
        self.assertEqual(tc.main(["--repo", self.repo], out=out), 1)
        self.assertIn("초과", out.getvalue())

    def test_ratchet_lowers_but_never_raises(self):
        self.write("CLAUDE.md", "a" * 900)
        out = io.StringIO()
        self.assertEqual(tc.main(["--repo", self.repo, "--ratchet"], out=out), 0)
        self.assertEqual(tc.load_config(self.cfg_path)["ceilings"]["files_bytes"], 900)
        self.write("CLAUDE.md", "a" * 1100)  # 상한(900)을 넘어도 올라가지 않는다
        self.assertEqual(tc.main(["--repo", self.repo, "--ratchet"], out=io.StringIO()), 1)
        self.assertEqual(tc.load_config(self.cfg_path)["ceilings"]["files_bytes"], 900)

    def test_first_call_noise_is_tolerated(self):
        cfg = {"ceilings": {"first_call_tokens": 1000}, "first_call_noise_pct": 3}
        rows = tc.evaluate(cfg, {"first_call_tokens": 1029})
        self.assertNotEqual(rows[0]["status"], "초과")
        self.assertEqual(tc.evaluate(cfg, {"first_call_tokens": 1031})[0]["status"], "초과")
        self.assertEqual(tc.evaluate(cfg, {"first_call_tokens": 900})[0]["status"], "하회")
        self.assertEqual(tc.evaluate(cfg, {"first_call_tokens": None})[0]["status"], "측정불가")

    def test_ratchet_ignores_failed_measurement(self):
        cfg = {"ceilings": {"first_call_tokens": 1000}}
        rows = tc.evaluate(cfg, {"first_call_tokens": None})
        self.assertEqual(tc.ratchet(cfg, rows), [])
        rows = tc.evaluate(cfg, {"first_call_tokens": 0})
        self.assertEqual(tc.ratchet(cfg, rows), [])
        self.assertEqual(cfg["ceilings"]["first_call_tokens"], 1000)

    def test_first_call_uses_injected_measure(self):
        tc.save_config(self.cfg_path, {"files": ["CLAUDE.md"], "ceilings": {"files_bytes": 1200, "first_call_tokens": 5000}})
        out = io.StringIO()
        rc = tc.main(["--repo", self.repo, "--first-call", "--ratchet"], out=out, first_call_fn=lambda: 4000)
        self.assertEqual(rc, 0)
        self.assertEqual(tc.load_config(self.cfg_path)["ceilings"]["first_call_tokens"], 4000)


class ConfigTest(RepoCase):
    def test_init_creates_from_current_sizes_and_refuses_overwrite(self):
        os.remove(self.cfg_path)
        self.assertEqual(tc.main(["--repo", self.repo, "--init"], out=io.StringIO()), 0)
        self.assertEqual(tc.load_config(self.cfg_path)["ceilings"]["files_bytes"], 1000)
        self.assertEqual(tc.main(["--repo", self.repo, "--init"], out=io.StringIO()), 2)

    def test_bad_configs(self):
        for bad in ("{깨짐", "[]", '{"files": [], "ceilings": {}}', '{"files": ["a"], "ceilings": {"x": -1}}',
                    '{"files": ["a"], "ceilings": {"x": "1"}}'):
            with open(self.cfg_path, "w", encoding="utf-8") as fp:
                fp.write(bad)
            with self.assertRaises(tc.ConfigError):
                tc.load_config(self.cfg_path)
            self.assertEqual(tc.main(["--repo", self.repo, "--staged"], out=io.StringIO()), 2)

    def test_missing_config(self):
        os.remove(self.cfg_path)
        self.assertEqual(tc.main(["--repo", self.repo], out=io.StringIO()), 2)


if __name__ == "__main__":
    unittest.main()
