import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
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
        self.assertIn("token ceiling:", out.getvalue())
        git(self.repo, "reset", "-q")  # 스테이징 해제
        self.assertEqual(tc.main(["--repo", self.repo, "--staged"], out=io.StringIO()), 0)


class SubfolderTest(RepoCase):
    """작업 트리와 커밋 내용을 같은 글롭 규칙으로 센다."""

    def setUp(self):
        super().setUp()
        self.write(".claude/agents/a.md", "x" * 300)
        self.write(".claude/agents/team/b.md", "y" * 500)
        self.stage(".claude")
        git(self.repo, "commit", "-q", "-m", "agents")

    def totals(self, globs):
        return tuple(sum(f(self.repo, globs).values()) for f in (tc.worktree_sizes, tc.index_sizes, tc.head_sizes))

    def test_single_star_stays_in_one_folder_everywhere(self):
        self.assertEqual(self.totals(["CLAUDE.md", ".claude/agents/*.md"]), (1300, 1300, 1300))
        self.assertEqual(self.totals([".claude/*/*"]), (300, 300, 300))  # 패턴보다 깊은 파일은 빠진다

    def test_double_star_counts_subfolders_everywhere(self):
        self.assertEqual(self.totals(["CLAUDE.md", ".claude/agents/**/*.md"]), (1800, 1800, 1800))

    def test_dot_files_and_dot_slash_agree(self):
        self.write(".claude/agents/.draft.md", "z" * 70)
        self.stage(".claude")
        for globs, total in ((["./CLAUDE.md", ".claude/agents/*.md"], 1300), ([".claude/agents/.*.md"], 70)):
            self.assertEqual(self.totals(globs)[:2], (total, total), globs)

    def test_commit_within_ceiling_passes_after_init(self):
        os.remove(self.cfg_path)
        self.assertEqual(tc.main(["--repo", self.repo, "--init"], out=io.StringIO()), 0)
        cfg = tc.load_config(self.cfg_path)
        self.assertEqual(cfg["ceilings"]["files_bytes"], 1800)  # 하위 폴더 포함
        self.write("CLAUDE.md", "a" * 900)
        self.write(".claude/agents/team/b.md", "y" * 550)  # 합계 1750, 상한 안
        self.stage("CLAUDE.md", ".claude")
        self.assertEqual(tc.check_staged(self.repo, cfg), [])
        self.assertEqual(tc.main(["--repo", self.repo], out=io.StringIO()), 0)

    def test_uncounted_subfolder_does_not_block(self):
        self.write(".claude/agents/team/b.md", "y" * 5000)
        self.stage(".claude")
        self.assertEqual(tc.check_staged(self.repo, tc.load_config(self.cfg_path)), [])


class SymlinkTest(RepoCase):
    """링크는 대상 파일로 한 번만 세고, 작업 트리·인덱스·HEAD 가 같은 값을 낸다."""

    GLOBS = ["CLAUDE.md", "AGENTS.md", ".claude/agents/**/*.md"]

    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.repo, "CLAUDE.md"))
        self.cfg["files"] = self.GLOBS

    def link(self, rel, target):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        os.symlink(target, p)

    def commit(self):
        self.stage("-A", "-f")  # 개인 전역 ignore 에 AGENTS.md 가 있어도 담는다
        git(self.repo, "commit", "-q", "-m", "links")

    def assert_totals(self, total, globs=None):
        got = tuple(sum(f(self.repo, globs or self.GLOBS).values())
                    for f in (tc.worktree_sizes, tc.index_sizes, tc.head_sizes))
        self.assertEqual(got, (total, total, total))

    def assert_growth_blocked(self, rel, size):
        self.write(rel, "g" * size)
        self.stage(rel)
        problems = tc.check_staged(self.repo, self.cfg)
        self.assertEqual(len(problems), 1)
        self.assertIn(rel + " +", problems[0])

    def test_link_and_target_are_counted_once(self):
        self.write("AGENTS.md", "a" * 1000)
        self.link("CLAUDE.md", "AGENTS.md")
        self.commit()
        self.assert_totals(1000)
        self.assert_growth_blocked("AGENTS.md", 1300)

    def test_target_outside_the_patterns_is_counted(self):
        self.write("docs/rules.md", "r" * 1000)
        self.link("CLAUDE.md", "docs/hop.md")  # 링크의 링크
        self.link("docs/hop.md", "rules.md")
        self.commit()
        self.assert_totals(1000, ["CLAUDE.md"])
        self.assert_growth_blocked("docs/rules.md", 1300)

    def test_absolute_link_inside_the_repo(self):
        self.write("docs/rules.md", "r" * 1000)
        self.link("CLAUDE.md", os.path.join(self.repo, "docs", "rules.md"))
        self.commit()
        self.assert_totals(1000)

    def test_linked_folders_are_not_followed_anywhere(self):
        self.write("shared/team/x.md", "x" * 1000)
        self.link(".claude/agents", "../shared")
        self.commit()
        self.assert_totals(0)

    def test_folder_link_loops_do_not_hang(self):
        self.write("CLAUDE.md", "c" * 100)
        self.link(".claude/agents/a", ".")
        self.link(".claude/agents/b", ".")
        self.link(".claude/agents/up", "..")
        self.commit()
        self.assert_totals(100)

    def test_growth_reached_only_through_a_folder_link_is_counted_nowhere(self):
        self.write(".claude/big/y.md", "y" * 900)
        self.link(".claude/agents/up", "..")
        self.commit()
        self.assert_totals(0)

    def test_link_that_leaves_the_repo_and_comes_back(self):
        self.write("docs/rules.md", "r" * 1000)
        self.link("CLAUDE.md", os.path.join("..", os.path.basename(self.repo), "docs", "rules.md"))
        self.commit()
        self.assert_totals(1000)
        self.assert_growth_blocked("docs/rules.md", 1300)

    def test_retargeting_a_link_to_a_bigger_file_is_blocked(self):
        self.write("docs/small.md", "s" * 1000)
        self.write("docs/big.md", "b" * 1300)
        self.link("CLAUDE.md", "docs/small.md")
        self.commit()
        os.remove(os.path.join(self.repo, "CLAUDE.md"))
        self.link("CLAUDE.md", "docs/big.md")
        self.stage("CLAUDE.md")
        self.assertIn("docs/big.md +1,300", tc.check_staged(self.repo, self.cfg)[0])

    def test_outside_broken_and_looping_links_count_nothing_everywhere(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md") as outside:
            outside.write("o" * 700)
            outside.flush()
            self.link("CLAUDE.md", outside.name)
            self.link("AGENTS.md", "missing.md")
            self.link(".claude/agents/loop.md", "loop.md")
            self.link(".claude/agents/up", "..")
            self.commit()
            self.assert_totals(0)


class MeasureAndRatchetTest(RepoCase):
    def test_over_status_and_exit(self):
        self.write("CLAUDE.md", "a" * 1300)
        out = io.StringIO()
        self.assertEqual(tc.main(["--repo", self.repo], out=out), 1)
        self.assertIn("-> over", out.getvalue())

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
        self.assertNotEqual(rows[0]["status"], "over")
        self.assertEqual(tc.evaluate(cfg, {"first_call_tokens": 1031})[0]["status"], "over")
        self.assertEqual(tc.evaluate(cfg, {"first_call_tokens": 900})[0]["status"], "under")
        self.assertEqual(tc.evaluate(cfg, {"first_call_tokens": None})[0]["status"], "unmeasured")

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
