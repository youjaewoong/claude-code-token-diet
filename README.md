# claude-code-token-diet

**Your CLAUDE.md grew back. Block the commit that does it.**

`tools/token_ceiling.py` puts a size ceiling on your instruction files (CLAUDE.md, AGENTS.md, agent definitions) and rejects a commit that grows them past it. After a trim, `--ratchet` lowers the ceiling. Python 3.9+ standard library only.

```
$ git commit -m "add one more rule"
token ceiling: always-loaded files total 6,240 B, over the ceiling of 6,000 B; last commit was 6,000 B (+240 B). Grew: CLAUDE.md +240. Trim as much elsewhere in this commit, or do not add the rule.
```

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#faq)
[![GitHub stars](https://img.shields.io/github/stars/youjaewoong/claude-code-token-diet?style=flat)](https://github.com/youjaewoong/claude-code-token-diet/stargazers)

English | [한국어](README.ko.md)

The same kit also measures where a session's tokens go and helps you trim them.

## Quick start: keep instruction files from growing back

```
git clone https://github.com/youjaewoong/claude-code-token-diet ~/claude-code-token-diet
cd /path/to/your/repo
python3 ~/claude-code-token-diet/tools/token_ceiling.py --init    # ceiling = current sizes
```

Then install the gate. This writes a new hook file; if you already have a pre-commit hook, add the `python3` line to it with `|| exit 1` at the end.

```
cat > .git/hooks/pre-commit <<'EOF'
#!/bin/sh
python3 "$HOME/claude-code-token-diet/tools/token_ceiling.py" --staged
EOF
chmod +x .git/hooks/pre-commit
```

A commit is rejected only if all three are true: it touches a listed file, the listed files end above the ceiling, and they are larger than in the last commit. So a cleanup that is still over the ceiling goes through. The one exception: if `.token-ceiling.json` is missing or invalid, the hook fails every commit, so commit that file. After a cleanup, lower the ceiling:

```
$ python3 ~/claude-code-token-diet/tools/token_ceiling.py --ratchet
Always-loaded files (B)    5,500 / ceiling 6,000 -> under
ceiling lowered: files_bytes 6,000 -> 5,500
```

What it does not do:

- It counts bytes, not tokens.
- It counts whole files. Of an agent definition, only the name, description and tool list load in every session; the prompt loads when the agent runs, but growing it counts too.
- It only counts files listed in `.token-ceiling.json`, inside the repository. It does not follow `@` imports.
- `--init` lists only the default files that exist at that moment. Add the others to `files` yourself.
- A symlink is counted as the file it points to, once, on disk and in a commit alike. Linked folders are not followed (add the real path to `files`), and a link that leads outside the repository is not counted.
- The tool never raises a ceiling, but you can edit `.token-ceiling.json` by hand, and `git commit --no-verify` skips the hook.

## Measure and trim

```
/plugin marketplace add youjaewoong/claude-code-token-diet
/plugin install token-diet@token-diet-tools
/token-diet:diagnose        # list what you have not used in the last 30 days
```

That installs three skills (`/token-diet:diagnose`, `/token-diet:token-diet`, `/token-diet:lean-agents`), the injection-dedupe and irreversible-git hooks, and a concise Korean output style that stays off unless you select it. The dedupe hook does nothing until you put blocks in `~/.claude/inject-blocks/`, and the git guard asks before a force-push or branch delete.

To run the measuring tools from the clone instead:

```
cd ~/claude-code-token-diet
python3 tools/diagnose.py           # read-only: zero-call servers, skills and agents, ranked by definition size
python3 tools/context_report.py     # where do your tokens go? (runs `claude -p "/context"`)
python3 tools/token_diet.py         # record the total, list what to prune (changes no settings)
```

The token column of `diagnose.py` is an upper bound. MCP tools are [deferred by default](https://code.claude.com/docs/en/mcp), so only their names and server instructions are loaded and switching a server off can save much less. Re-measure to see the real difference. Every tool that changes your settings is dry-run by default and needs an explicit `--apply`.

### Try the built-in commands first

If you only want to find what you no longer use, Claude Code already does that ([docs](https://code.claude.com/docs/en/skills), checked 2026-12-24):

- `/doctor`: flags unused skills, MCP servers and plugins against their context cost, proposes `CLAUDE.md` trims, and asks before changing anything.
- `/skill-doctor`: what each skill costs and how often it is used.
- `/usage`: on subscription plans, what counts against your limits, with recommendations.

What this repository adds is the part that runs later: a commit-time check, which those docs do not describe. The `diagnose.py` report also lists unused agents.

## Results

![/context before and after, author's environment](docs/assets/context-before-after.svg)

Measured in the author's environment (see [how to measure](#measure-it-yourself)). The [changelog](CHANGELOG.md) records a new measurement for 0.2.0 only for the first call and `/context`; the other rows are earlier figures. **Installing the plugin does not produce these numbers.** They are the combined result of changes made in that environment, including hand edits to instruction files and agent definitions.

| What | Before | After |
| --- | --- | --- |
| First call of a fresh session | 123.0k tokens | 67.0k (-46%) |
| Same session as shown by `/context` | 72.3k | 53.4k |
| Always-loaded instruction files | 104 KB | ~24 KB |
| Hook injection, 2nd turn onward | 1,753 chars | 297 chars |
| Agent evaluation, per item | ~120k tokens | ~8k tokens |
| Verifier agent first call (screen-test tooling split into its own agent) | 13.8k | 9.0k |

Known gap: the first call dropped by 56.0k, but the `/context` total dropped by only 18.9k. We cannot explain the difference, so treat the -46% as one unreplicated measurement, not as a saving to expect.

## The techniques

| # | Technique | Where |
| --- | --- | --- |
| 1 | Replace repeated hook-injected blocks with a one-line "unchanged" | [`hooks/inject_dedupe.py`](hooks/inject_dedupe.py) |
| 2 | Turn off claude.ai connectors you do not use | [`tools/connector_toggle.py`](tools/connector_toggle.py) |
| 3 | Remove unused built-in tools | [`settings/settings.example.json`](settings/settings.example.json) |
| 4 | Trim always-loaded instructions, then ratchet the size so it cannot creep back | [`tools/token_ceiling.py`](tools/token_ceiling.py) |
| 5 | Measure daily, tolerate noise, prune by real usage logs | [`tools/token_diet.py`](tools/token_diet.py), [docs](docs/usage-pruning.md) |
| 6 | Lean agents: minimal tool lists, `omitClaudeMd`, one-level evaluation | [`skills/lean-agents/SKILL.md`](skills/lean-agents/SKILL.md) |

Also included: an optional concise Korean output style ([`output-styles/korean-dev-concise.md`](output-styles/korean-dev-concise.md)) and an approval guard for irreversible git commands ([`hooks/irreversible_git_guard.py`](hooks/irreversible_git_guard.py), [docs](docs/guards.md)).

### 1. Hook injection dedupe

Many setups re-inject the same rules on every prompt (`UserPromptSubmit` hook). `inject_dedupe.py` hashes each block per session:
same content becomes a one-liner such as `[rules] unchanged (full text 3 turns ago)`, and the full text comes back on the first turn, right after a compact, and every N turns (`--every`, default 10).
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

### 3. Unused built-in tools

Merge `permissions.deny` and `deniedMcpServers` from [`settings/settings.example.json`](settings/settings.example.json) into your settings.
`Workflow`, `ShareOnboardingGuide`, `ScheduleWakeup` are examples; deny only tools you do not use.
To cap large outputs, `BASH_MAX_OUTPUT_LENGTH` and `MAX_MCP_OUTPUT_TOKENS` help only when set below their [defaults](https://code.claude.com/docs/en/env-vars) (30,000 characters and 25,000 tokens).

### 4. Token ceiling (ratchet + pre-commit gate)

Setup is in the [quick start](#quick-start-keep-instruction-files-from-growing-back). `files` takes globs: `*` stays inside one folder, `**` includes subfolders.

```
python3 tools/token_ceiling.py                        # compare now vs ceiling
python3 tools/token_ceiling.py --ratchet              # lower ceilings that are now too generous (never raises)
```

To cap the first-call token count too, create the config with `--init --first-call`, then pass `--first-call` when you want it measured (each time one real model call). The commit gate checks bytes only.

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

**Will it break my setup?** Tools that change your settings are dry-run by default. `--apply` writes via a temp file and replace, preserves unrelated keys, and `token_diet.py --apply` restores a file if the measured total did not drop. Back up `~/.claude/settings.json` first anyway.

**Does it need any packages?** No. Python 3.9+ standard library only.

**What if the dedupe cache is corrupt?** The hook prints the full blocks. You pay tokens, you never lose an instruction.

**Why did my total not drop as much?** It depends on what you load. Run `context_report.py` first: the biggest rows (MCP servers, skills, agents, instruction files) are where to cut. The numbers above are one environment, not a promise.

**Why is a 0-call connector flagged that I do use quarterly?** Usage is counted from the last `--usage-days` (default 30). Raise it, or leave that connector ON in `connectors.json`.

**Does it work on Windows?** Only POSIX (macOS/Linux) paths and shells were exercised. Reports and fixes welcome.

**What language is the output?** English. Set `TOKEN_DIET_LANG=ko` for Korean: export it in your shell (this also covers the git hook), or add `"env": {"TOKEN_DIET_LANG": "ko"}` to `~/.claude/settings.json` for Claude Code. The pages under `docs/` and the code comments are still Korean; translations are welcome (see [CONTRIBUTING.md](CONTRIBUTING.md)).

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
output-styles/                    optional concise Korean developer output style
tests/                            unittest suite
```

## License

MIT, see [LICENSE](LICENSE).
