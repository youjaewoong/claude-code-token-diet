# claude-code-token-diet

![/context before and after](docs/assets/context-before-after.svg)

**Cut a fresh Claude Code session's first call from 123.0k to 67.0k tokens (-46%) with hooks, settings and tools you can read in one sitting.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#faq)
[![GitHub stars](https://img.shields.io/github/stars/youjaewoong/claude-code-token-diet?style=flat)](https://github.com/youjaewoong/claude-code-token-diet/stargazers)

English | [한국어](README.ko.md)

Every new Claude Code session, every turn and every agent evaluation re-reads the same instructions, tool lists and injected hints.
This kit measures where those tokens go and removes the repeats. Python 3.9+ standard library only, no packages to install.

## Results

Measured in the author's environment (see [how to measure](#measure-it-yourself)). Your numbers will differ.

| What | Before | After |
| --- | --- | --- |
| First call of a fresh session | 123.0k tokens | **67.0k (-46%)** |
| Same session as shown by `/context` | - | 53.4k |
| Always-loaded instruction files | 104 KB | ~24 KB |
| Hook injection, 2nd turn onward | 1,753 chars | **297 chars** |
| Agent evaluation, per item | ~120k tokens | **~8k tokens** |
| Verifier agent first call (screen-test tooling split into its own agent) | 13.8k | 9.0k |

## Quick start (30 seconds)

```
/plugin marketplace add youjaewoong/claude-code-token-diet
/plugin install token-diet@token-diet-tools
/token-diet:diagnose        # see how many tokens you can cut in your own sessions
```

That installs three skills (`/token-diet:diagnose`, `/token-diet:token-diet`, `/token-diet:lean-agents`), the injection-dedupe and irreversible-git hooks, and the concise Korean output style. The dedupe hook does nothing until you put blocks in `~/.claude/inject-blocks/`, and the git guard asks before a force-push or branch delete.

To run the measuring tools from a clone instead (or without the plugin):

```
git clone https://github.com/youjaewoong/claude-code-token-diet
cd claude-code-token-diet
python3 tools/diagnose.py           # read-only: what can you switch off, and how many tokens it saves
python3 tools/context_report.py     # where do your tokens go? (runs `claude -p "/context"`)
python3 tools/token_diet.py         # record the total, list what to prune (changes nothing)
```

Then pick the techniques below. Every tool that writes a file is dry-run by default and needs an explicit `--apply`.

## The techniques

| # | Technique | Where |
| --- | --- | --- |
| 1 | Replace repeated hook-injected blocks with a one-line "unchanged" | [`hooks/inject_dedupe.py`](hooks/inject_dedupe.py) |
| 2 | Turn off claude.ai connectors you do not use | [`tools/connector_toggle.py`](tools/connector_toggle.py) |
| 3 | Remove unused built-in tools and cap big outputs | [`settings/settings.example.json`](settings/settings.example.json) |
| 4 | Trim always-loaded instructions, then ratchet the size so it cannot creep back | [`tools/token_ceiling.py`](tools/token_ceiling.py) |
| 5 | Measure daily, tolerate noise, prune by real usage logs | [`tools/token_diet.py`](tools/token_diet.py), [docs](docs/usage-pruning.md) |
| 6 | Lean agents: minimal tool lists, `omitClaudeMd`, one-level evaluation | [`skills/lean-agents/SKILL.md`](skills/lean-agents/SKILL.md) |

Also included: a concise Korean output style ([`output-styles/korean-dev-concise.md`](output-styles/korean-dev-concise.md)) and an approval guard for irreversible git commands ([`hooks/irreversible_git_guard.py`](hooks/irreversible_git_guard.py), [docs](docs/guards.md)).

### 1. Hook injection dedupe

Many setups re-inject the same rules on every prompt (`UserPromptSubmit` hook). `inject_dedupe.py` hashes each block per session:
same content becomes a one-liner such as `[rules] 변경 없음 (전문은 3턴 전)` ("unchanged, full text 3 turns ago"), and the full text comes back on the first turn, right after a compact, and every N turns (`--every`, default 10).
If the cache file is missing or corrupt it falls back to the full text, so a hint is never silently lost.

Put each block in `~/.claude/inject-blocks/<name>.md`, then register the hook in `~/.claude/settings.json`:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [{ "type": "command", "command": "python3 /path/to/claude-code-token-diet/hooks/inject_dedupe.py" }] }
    ],
    "PostCompact": [
      { "hooks": [{ "type": "command", "command": "python3 /path/to/claude-code-token-diet/hooks/inject_dedupe.py" }] }
    ]
  }
}
```

### 2. Connector toggle

List connectors as ON/OFF in a JSON file; OFF ones are synced into `deniedMcpServers`. Other keys and entries you wrote by hand are preserved.

```
cp settings/connectors.example.json connectors.json      # edit ON/OFF
python3 tools/connector_toggle.py --config connectors.json            # dry-run (default)
python3 tools/connector_toggle.py --config connectors.json --apply    # write ~/.claude/settings.json
```

### 3. Unused tools and output caps

Merge `permissions.deny`, `env` and `deniedMcpServers` from [`settings/settings.example.json`](settings/settings.example.json) into your settings.
`Workflow`, `ShareOnboardingGuide`, `ScheduleWakeup` are examples; deny only tools you do not use.
`BASH_MAX_OUTPUT_LENGTH` and `MAX_MCP_OUTPUT_TOKENS` keep one huge output from being re-read on every later turn.

### 4. Token ceiling (ratchet + pre-commit gate)

Instructions creep back one correction at a time. `token_ceiling.py` fixes a byte ceiling for your always-loaded files, blocks commits that grow past it, and lowers the ceiling whenever you shrink the files.

```
python3 tools/token_ceiling.py --init                 # create .token-ceiling.json from current sizes
python3 tools/token_ceiling.py                        # compare now vs ceiling
python3 tools/token_ceiling.py --ratchet              # lower ceilings that are now too generous (never raises)
```

Install the gate (if you already have a pre-commit hook, just add the `python3` line to it):

```
cat > .git/hooks/pre-commit <<'EOF'
#!/bin/sh
python3 /path/to/claude-code-token-diet/tools/token_ceiling.py --staged
EOF
chmod +x .git/hooks/pre-commit
```

The gate only rejects a commit that touches those files, ends above the ceiling, and is larger than HEAD. A commit that shrinks files while still over the ceiling passes, so cleanup is never blocked. `--first-call` also tracks the first-call token count (one real model call).

### 5. Daily diet with a regression tolerance

```
python3 tools/token_diet.py                              # record, judge, list candidates
python3 tools/token_diet.py --apply --config connectors.json   # switch off zero-call connectors one by one
```

It reads `claude -p "/context"`, appends to a history file, and exits 1 only if the total grew by more than `--tolerance` (default 300 tokens) since the last record.
With `--apply` it turns off connectors with zero calls in the last 30 days of your session logs, one at a time, re-measures, and keeps a change only if the total dropped (at most `--max-rounds`, default 5).
Details and limits: [usage-based pruning](docs/usage-pruning.md).

### 6. Lean agents

Keep each agent's tool list to what the job needs, set `omitClaudeMd: true` on agents that take everything from their brief, and evaluate an agent by launching it directly as the main one (`claude -p --agent ... --setting-sources ""`) instead of through a main session: ~120k -> ~8k tokens per item. Commands and caveats: [`skills/lean-agents/SKILL.md`](skills/lean-agents/SKILL.md).

## Measure it yourself

Where the tokens go, by category and by MCP server:

```
python3 tools/context_report.py
```

What the first call actually read (this makes one real model call):

```
claude -p "ok" --output-format json | python3 -c 'import json,sys; u=json.load(sys.stdin)["usage"]; print(u["input_tokens"]+u.get("cache_creation_input_tokens",0)+u.get("cache_read_input_tokens",0))'
```

Measure before and after the same way. Run the unit tests with `python3 -m unittest discover -s tests`.

## FAQ

**Will it break my setup?** Tools that write files are dry-run by default. `--apply` writes via a temp file and replace, preserves unrelated keys, and `token_diet.py --apply` restores a file if the measured total did not drop. Back up `~/.claude/settings.json` first anyway.

**Does it need any packages?** No. Python 3.9+ standard library only.

**What if the dedupe cache is corrupt?** The hook prints the full blocks. You pay tokens, you never lose an instruction.

**Why did my total not drop as much?** It depends on what you load. Run `context_report.py` first: the biggest rows (MCP servers, skills, agents, instruction files) are where to cut. The numbers above are one environment, not a promise.

**Why is a 0-call connector flagged that I do use quarterly?** Usage is counted from the last `--usage-days` (default 30). Raise it, or leave that connector ON in `connectors.json`.

**Does it work on Windows?** Only POSIX (macOS/Linux) paths and shells were exercised. Reports and fixes welcome.

**Are the docs and messages in English?** The README is English-first. Tool messages and the docs under `docs/` are currently Korean; translations are welcome (see [CONTRIBUTING.md](CONTRIBUTING.md)).

**Hook and setting key names changed in my Claude Code version.** They can differ between versions. After applying, check with `/context` and `/hooks` that a change took effect.

## Layout

```
hooks/inject_dedupe.py            UserPromptSubmit/PostCompact hook: injection dedupe
hooks/irreversible_git_guard.py   PreToolUse hook: approval for force-push / branch delete
tools/diagnose.py                 read-only diagnosis: zero-call servers/skills/agents ranked by tokens
tools/context_report.py           /context output -> category and per-MCP-server tables
tools/connector_toggle.py         connectors ON/OFF -> deniedMcpServers
tools/token_ceiling.py            size ceiling, ratchet, pre-commit gate
tools/token_diet.py               daily measure, regression check, usage-based pruning
settings/                         settings and connectors examples
docs/                             guards, usage pruning
output-styles/                    concise Korean developer output style
tests/                            unittest suite
```

## License

MIT, see [LICENSE](LICENSE).
