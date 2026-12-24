# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

## [0.3.0] - 2026-12-24

### Changed

- **Breaking:** tool output, `--help`, errors, the dedupe hook's notes and the git guard's approval prompt are English by default. Set `TOKEN_DIET_LANG=ko` for Korean.
- **Breaking:** JSON output uses fixed codes: `verdict` is `first`, `ok` or `regression`; `unused[].kind` is `mcp_server`, `agent` or `skill`.
- **Breaking:** in `.token-ceiling.json`, `*` no longer crosses `/` in any mode, and `**` matches subfolders. A config from 0.2.0 with `.claude/agents/*.md` does not count agents in subfolders: change it to `.claude/agents/**/*.md` and check the ceiling. `--init` now writes that pattern.
- README leads with the commit gate. The -46% figure moved to the results section with its limits, and the comparison with `/doctor`, `/skill-doctor` and `/usage` is stated.
- `settings/settings.example.json` no longer sets `BASH_MAX_OUTPUT_LENGTH` and `MAX_MCP_OUTPUT_TOKENS` to their default values.

### Fixed

- The ceiling gate measured the index and HEAD with a different matching rule than the worktree, so agent files in subfolders could get a commit within the ceiling rejected.
- The ceiling gate let growth through a symlink such as `CLAUDE.md -> AGENTS.md`: the index and HEAD counted the link text instead of the target. All three now count a linked file's target once, including targets outside the patterns. Linked folders and links that lead outside the repository are no longer counted. If your ceiling counted a link and its target twice, run `--ratchet`.
- The `lean-agents` skill description was not valid YAML.

## [0.2.0] - 2026-12-16

### Changed

- README numbers refreshed to the latest measurement: first call 123.0k -> 67.0k tokens (-46%), `/context` total 53.4k.

### Added

- `tools/diagnose.py` and the `/token-diet:diagnose` skill: read-only diagnosis that runs `claude -p "/context"` once, counts calls per MCP server, skill and agent in the last 30 days of session logs, and prints zero-call items ordered by tokens plus three things to do first (`--json` available). Warns when a CLAUDE.md is over 200 lines.
- Animated before/after `/context` chart (`docs/assets/context-before-after.svg`) at the top of the README: 72.3k -> 53.4k tokens in the counted categories, first call 123.0k -> 67.0k.
- Plugin marketplace packaging (`token-diet@token-diet-tools`) with skills `token-diet`, `lean-agents`, hooks and the output style.
- `tools/token_ceiling.py`, `tools/token_diet.py`, usage-pruning docs, English-first README with `README.ko.md`.

## [0.1.0] - 2026-12-15

First public release.

### Added

- `hooks/inject_dedupe.py`: UserPromptSubmit/PostCompact hook that replaces unchanged injected blocks with a one-line note; full text on the first turn, after a compact, and every N turns; falls back to full text on a missing or corrupt cache.
- `hooks/irreversible_git_guard.py`: PreToolUse hook asking for approval (or denying) force-push and branch deletion.
- `tools/connector_toggle.py`: sync an ON/OFF connector list into `deniedMcpServers` (dry-run by default).
- `tools/context_report.py`: parse `claude -p "/context"` into category, per-MCP-server, agent and skill tables.
- `tools/token_ceiling.py`: byte ceiling for always-loaded files with a ratchet and a pre-commit gate.
- `tools/token_diet.py`: daily measurement with a regression tolerance, history file, usage-log based candidates, and `--apply` that switches off zero-call connectors one at a time and keeps a change only if the total drops.
- `settings/` examples, `output-styles/korean-dev-concise.md`.
- Docs: irreversible-git guard, usage-based pruning.
- Measured results in the README: first call 123.0k -> 69.3k tokens (-44%), instructions 104 KB -> ~24 KB, 2nd-turn injection 1,753 -> 297 chars, agent eval ~120k -> ~8k tokens per item.
