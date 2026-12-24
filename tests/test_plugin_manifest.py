import json
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fp:
        return json.load(fp)


def frontmatter(path):
    with open(path, encoding="utf-8") as fp:
        text = fp.read()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, "frontmatter 없음: %s" % path
    return dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)


class PluginManifestTest(unittest.TestCase):
    def test_entry_name_matches_manifest_name(self):
        market, plugin = load(".claude-plugin", "marketplace.json"), load(".claude-plugin", "plugin.json")
        self.assertEqual(len(market["plugins"]), 1)
        self.assertEqual(market["plugins"][0]["name"], plugin["name"])  # 설치 id 와 접두어가 어긋나면 설치가 실패한다
        self.assertEqual(market["plugins"][0]["source"], "./")
        self.assertNotRegex(plugin["name"], r"^(claude|anthropic)")  # 예약 이름
        self.assertTrue(market["owner"]["name"])

    def test_hooks_point_to_existing_scripts(self):
        hooks = load("hooks", "hooks.json")["hooks"]
        self.assertEqual(set(hooks), {"UserPromptSubmit", "PostCompact", "PreToolUse"})
        for groups in hooks.values():
            for group in groups:
                for hook in group["hooks"]:
                    self.assertEqual(hook["command"], "python3")
                    (arg,) = hook["args"]
                    self.assertTrue(arg.startswith("${CLAUDE_PLUGIN_ROOT}/"))
                    self.assertTrue(os.path.isfile(os.path.join(ROOT, arg[len("${CLAUDE_PLUGIN_ROOT}/"):])), arg)

    def test_skills_have_matching_names(self):
        names = sorted(os.listdir(os.path.join(ROOT, "skills")))
        self.assertEqual(names, ["diagnose", "lean-agents", "token-diet"])
        for name in names:
            fm = frontmatter(os.path.join(ROOT, "skills", name, "SKILL.md"))
            self.assertEqual(fm["name"], name)
            self.assertTrue(fm["description"])
            self.assertLess(len(fm["description"]), 200)  # 설명은 세션마다 읽히므로 짧게

    def test_frontmatter_is_valid_yaml(self):
        """표준 라이브러리에는 YAML 이 없어, 따옴표 없는 값에 ': ' 나 ' #' 이 있는지만 본다(엄격한 파서가 못 읽거나 잘라 읽는 꼴)."""
        paths = [os.path.join(ROOT, "skills", n, "SKILL.md") for n in os.listdir(os.path.join(ROOT, "skills"))]
        paths.append(os.path.join(ROOT, "output-styles", "korean-dev-concise.md"))
        for path in paths:
            for key, value in frontmatter(path).items():
                if not value.startswith(('"', "'")):
                    self.assertNotRegex(value, r": | #", "%s: %s" % (path, key))

    def test_output_style_exists_with_frontmatter(self):
        fm = frontmatter(os.path.join(ROOT, "output-styles", "korean-dev-concise.md"))
        self.assertEqual(fm["name"], "korean-dev-concise")


if __name__ == "__main__":
    unittest.main()
