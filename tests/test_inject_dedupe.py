import io
import json
import os
import sys
import tempfile
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks"))
import inject_dedupe as dd  # noqa: E402


class RenderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cache = self._tmp.name
        self.blocks = {"rules": "규칙 본문 " * 20, "style": "출력 형식 본문 " * 20}

    def tearDown(self):
        self._tmp.cleanup()

    def test_first_turn_is_full(self):
        out = dd.render("s1", self.blocks, self.cache)
        self.assertIn(self.blocks["rules"], out)
        self.assertIn(self.blocks["style"], out)

    def test_second_turn_is_one_line_each(self):
        dd.render("s1", self.blocks, self.cache)
        out = dd.render("s1", self.blocks, self.cache)
        self.assertNotIn(self.blocks["rules"], out)
        self.assertEqual(len(out.splitlines()), 3)  # 블록 둘 + 빈 줄
        self.assertIn("[rules] unchanged (full text 1 turn ago)", out)
        self.assertLess(len(out), 100)

    def test_changed_block_is_full_again(self):
        dd.render("s1", self.blocks, self.cache)
        self.blocks["rules"] = "바뀐 규칙"
        out = dd.render("s1", self.blocks, self.cache)
        self.assertIn("바뀐 규칙", out)
        self.assertIn("[style] unchanged", out)

    def test_full_every_n_turns(self):
        outs = [dd.render("s1", self.blocks, self.cache, every=3) for _ in range(7)]
        full = [self.blocks["rules"] in o for o in outs]
        self.assertEqual(full, [True, False, False, True, False, False, True])

    def test_broken_cache_falls_back_to_full(self):
        dd.render("s1", self.blocks, self.cache)
        with open(os.path.join(self.cache, "s1.json"), "w") as fp:
            fp.write("{깨진 json")
        out = dd.render("s1", self.blocks, self.cache)
        self.assertIn(self.blocks["rules"], out)

    def test_wrong_shape_cache_falls_back_to_full(self):
        with open(os.path.join(self.cache, "s1.json"), "w") as fp:
            json.dump({"turn": "x", "blocks": []}, fp)
        out = dd.render("s1", self.blocks, self.cache)
        self.assertIn(self.blocks["style"], out)

    def test_unwritable_cache_dir_still_returns_full(self):
        blocker = os.path.join(self.cache, "file")
        open(blocker, "w").close()
        out = dd.render("s1", self.blocks, os.path.join(blocker, "sub"))
        self.assertIn(self.blocks["rules"], out)

    def test_bad_session_id_is_never_shortened(self):
        for sid in (None, "", "../x", "a b"):
            for _ in range(2):
                self.assertIn(self.blocks["rules"], dd.render(sid, self.blocks, self.cache))
        self.assertEqual(os.listdir(self.cache), [])

    def test_sessions_are_independent(self):
        dd.render("a", self.blocks, self.cache)
        self.assertIn(self.blocks["rules"], dd.render("b", self.blocks, self.cache))

    def test_removed_block_is_announced(self):
        dd.render("s1", self.blocks, self.cache)
        out = dd.render("s1", {"style": self.blocks["style"]}, self.cache)
        self.assertIn("[rules] removed", out)

    def test_reset_makes_next_turn_full(self):
        dd.render("s1", self.blocks, self.cache)
        dd.reset("s1", self.cache)
        self.assertIn(self.blocks["rules"], dd.render("s1", self.blocks, self.cache))

    def test_empty_blocks_give_empty_text(self):
        self.assertEqual(dd.render("s1", {}, self.cache), "")

    def test_prune_removes_only_old_json(self):
        old, new, other = (os.path.join(self.cache, n) for n in ("old.json", "new.json", "keep.txt"))
        for p in (old, new, other):
            open(p, "w").close()
        past = 1_000_000
        os.utime(old, (past, past))
        os.utime(other, (past, past))
        dd._prune(self.cache)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))
        self.assertTrue(os.path.exists(other))


class MainTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.blocks_dir = os.path.join(self._tmp.name, "blocks")
        os.makedirs(self.blocks_dir)
        with open(os.path.join(self.blocks_dir, "rules.md"), "w", encoding="utf-8") as fp:
            fp.write("규칙 " * 50)
        self._old = os.environ.get("CLAUDE_TOKEN_DIET_CACHE")
        os.environ["CLAUDE_TOKEN_DIET_CACHE"] = os.path.join(self._tmp.name, "cache")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("CLAUDE_TOKEN_DIET_CACHE", None)
        else:
            os.environ["CLAUDE_TOKEN_DIET_CACHE"] = self._old
        self._tmp.cleanup()

    def run_hook(self, payload):
        out = io.StringIO()
        rc = dd.main(["--blocks-dir", self.blocks_dir], stdin=io.StringIO(json.dumps(payload)), stdout=out)
        return rc, out.getvalue()

    def context(self, raw):
        return json.loads(raw)["hookSpecificOutput"]["additionalContext"]

    def test_turns_and_compact(self):
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": "abc", "prompt": "hi"}
        _, first = self.run_hook(prompt)
        _, second = self.run_hook(prompt)
        self.assertIn("규칙 규칙", self.context(first))
        self.assertIn("unchanged", self.context(second))
        rc, silent = self.run_hook({"hook_event_name": "PostCompact", "session_id": "abc"})
        self.assertEqual((rc, silent), (0, ""))
        _, third = self.run_hook(prompt)
        self.assertIn("규칙 규칙", self.context(third))

    def test_garbage_stdin_does_not_crash(self):
        out = io.StringIO()
        rc = dd.main(["--blocks-dir", self.blocks_dir], stdin=io.StringIO("not json"), stdout=out)
        self.assertEqual(rc, 0)
        self.assertIn("규칙", self.context(out.getvalue()))

    def test_missing_blocks_dir_prints_nothing(self):
        out = io.StringIO()
        rc = dd.main(["--blocks-dir", os.path.join(self._tmp.name, "none")],
                     stdin=io.StringIO('{"session_id": "abc"}'), stdout=out)
        self.assertEqual((rc, out.getvalue()), (0, ""))


if __name__ == "__main__":
    unittest.main()
