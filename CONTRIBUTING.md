# Contributing

Thanks for helping. This is a small kit; the goal is to stay small, readable and dependency-free.

## Ground rules

- Python 3.9+ standard library only. No third-party packages.
- User-visible output is English, with Korean behind `TOKEN_DIET_LANG=ko`: write each message as `L(english, korean)`. `tests/test_language.py` checks this.
- Every tool and hook has tests in `tests/` (`unittest`). A change without a test for the new behavior will be asked for one.
- Tools that write files must be dry-run by default and require an explicit `--apply`, preserve unrelated keys, and write via a temp file + `os.replace`.
- Hooks must fail safe: on a broken cache or unreadable input, give more context (never silently drop an instruction), and never block the user's prompt.
- Numbers in the docs come from a command you ran. State the command and the environment; do not estimate.

## Run the tests

```
python3 -m unittest discover -s tests
claude plugin validate .      # plugin + marketplace manifests
```

## Pull requests

1. Open an issue first for anything bigger than a small fix, so we can agree on the shape.
2. Keep the diff focused: one technique or fix per PR, no unrelated formatting.
3. Add or update tests, and add a line to `CHANGELOG.md` under "Unreleased".
4. If you change a measured number in the README, include the before/after command output in the PR description.

## Translations

The README is English-first with a Korean version (`README.ko.md`). Tool output is English or Korean; the pages under `docs/` and the code comments are Korean today. Translations of `docs/` into English are very welcome: add `docs/en/<name>.md` and link it from the README.

## Reporting a problem

Use the issue templates. For a measurement problem, include your Claude Code version, OS, and the output of `python3 tools/context_report.py` (remove anything private first).
