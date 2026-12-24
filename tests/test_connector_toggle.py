import io
import json
import os
import sys
import tempfile
import unittest

os.environ.pop("TOKEN_DIET_LANG", None)  # assertions below expect the default (English) output
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import connector_toggle as ct  # noqa: E402


class ParseTest(unittest.TestCase):
    def test_on_off_and_bool(self):
        got = ct.parse_config({"connectors": {"a": "ON", "b": "off", "c": True, "d": False}})
        self.assertEqual(got, {"a": True, "b": False, "c": True, "d": False})

    def test_rejects_bad_shapes(self):
        for bad in ([], {}, {"connectors": []}, {"connectors": {"a": "maybe"}}, {"connectors": {"a": 1}},
                    {"connectors": {" ": "ON"}}):
            with self.assertRaises(ct.ConfigError):
                ct.parse_config(bad)


class ComputeTest(unittest.TestCase):
    def test_off_goes_to_denied_and_other_keys_survive(self):
        settings = {"permissions": {"deny": ["X"]}, "env": {"A": "1"}}
        new, added, removed = ct.compute(settings, {"g": False, "s": True})
        self.assertEqual(new["deniedMcpServers"], [{"serverName": "g"}])
        self.assertEqual(new["permissions"], {"deny": ["X"]})
        self.assertEqual((added, removed), (["g"], []))
        self.assertNotIn("deniedMcpServers", settings)  # 원본은 그대로

    def test_on_removes_old_block_but_keeps_unmanaged(self):
        settings = {"deniedMcpServers": [{"serverName": "g"}, {"serverName": "mine"}, {"serverUrl": "https://x"}]}
        new, added, removed = ct.compute(settings, {"g": True})
        self.assertEqual(new["deniedMcpServers"], [{"serverName": "mine"}, {"serverUrl": "https://x"}])
        self.assertEqual((added, removed), ([], ["g"]))

    def test_all_on_and_no_key_adds_nothing(self):
        new, _, _ = ct.compute({"a": 1}, {"g": True})
        self.assertEqual(new, {"a": 1})

    def test_idempotent(self):
        once, _, _ = ct.compute({}, {"g": False, "s": True})
        twice, added, removed = ct.compute(once, {"g": False, "s": True})
        self.assertEqual(once, twice)
        self.assertEqual((added, removed), ([], []))

    def test_bad_denied_type(self):
        with self.assertRaises(ct.ConfigError):
            ct.compute({"deniedMcpServers": "x"}, {"g": False})


class MainTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self._tmp.name, "connectors.json")
        self.settings = os.path.join(self._tmp.name, "sub", "settings.json")
        with open(self.cfg, "w", encoding="utf-8") as fp:
            json.dump({"connectors": {"claude.ai Gmail": "OFF", "claude.ai Slack": "ON"}}, fp)

    def tearDown(self):
        self._tmp.cleanup()

    def run_main(self, *extra):
        out = io.StringIO()
        rc = ct.main(["--config", self.cfg, "--settings", self.settings, *extra], out=out)
        return rc, out.getvalue()

    def test_dry_run_is_default_and_does_not_write(self):
        rc, text = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("claude.ai Gmail", text)
        self.assertIn("dry-run", text)
        self.assertFalse(os.path.exists(self.settings))

    def test_apply_writes_and_preserves_keys(self):
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w", encoding="utf-8") as fp:
            json.dump({"env": {"K": "한글"}}, fp)
        rc, _ = self.run_main("--apply")
        self.assertEqual(rc, 0)
        with open(self.settings, encoding="utf-8") as fp:
            saved = json.load(fp)
        self.assertEqual(saved["env"], {"K": "한글"})
        self.assertEqual(saved["deniedMcpServers"], [{"serverName": "claude.ai Gmail"}])
        rc, text = self.run_main("--apply")
        self.assertIn("nothing to change", text)

    def test_broken_settings_is_not_overwritten(self):
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w") as fp:
            fp.write("{깨짐")
        rc, text = self.run_main("--apply")
        self.assertEqual(rc, 2)
        with open(self.settings) as fp:
            self.assertEqual(fp.read(), "{깨짐")

    def test_missing_config_fails(self):
        os.remove(self.cfg)
        rc, text = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("file not found", text)


if __name__ == "__main__":
    unittest.main()
