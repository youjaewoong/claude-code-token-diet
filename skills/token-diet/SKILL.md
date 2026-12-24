---
name: token-diet
description: Measure where Claude Code tokens go, prune the biggest unused pieces one at a time, and confirm no regression.
disable-model-invocation: true
---

# Token diet: measure, prune biggest first, check for regression

Work in this order. Change one thing at a time and re-measure after each change. Keep a change only if the measured total dropped.

## 1. Measure

```
python3 "${CLAUDE_PLUGIN_ROOT}/tools/context_report.py"
```

This runs `claude -p "/context"` and prints tokens per category and per MCP server. Save the total as the baseline.
For a first-call number, `claude -p "ok" --output-format json` reports `usage` (input + cache_creation + cache_read). That one makes a real model call, so use it sparingly.

## 2. Rank

Take the biggest rows first: MCP servers and connectors, skills, custom agents, memory/instruction files.
To see what is actually unused, run the daily round. It records the total and lists zero-call MCP servers, agents and skills from the session logs (last 30 days by default), and changes nothing:

```
python3 "${CLAUDE_PLUGIN_ROOT}/tools/token_diet.py"
```

## 3. Prune, biggest first, one at a time

| Target | How | Notes |
| --- | --- | --- |
| claude.ai connector | list it OFF in `connectors.json`, then `python3 "${CLAUDE_PLUGIN_ROOT}/tools/connector_toggle.py" --config connectors.json` (dry-run), then `--apply` | writes `deniedMcpServers`; new sessions only |
| Unused built-in tool | add to `permissions.deny` | see `settings/settings.example.json` |
| Huge tool output | `BASH_MAX_OUTPUT_LENGTH`, `MAX_MCP_OUTPUT_TOKENS` in `env` | only a value below the default (30000 characters, 25000 tokens) changes anything |
| Unused skill | `skillOverrides` with `"user-invocable-only"` | hides it from the model list; `/name` still works |
| Unused agent | delete it or merge it (see the `lean-agents` skill) | |
| Instruction files | delete lines the model follows without them; move rationale to a linked doc | |

To let the tool switch off zero-call connectors itself (one at a time, re-measuring, reverting if the total did not drop):

```
python3 "${CLAUDE_PLUGIN_ROOT}/tools/token_diet.py" --apply --config connectors.json
```

Show the user the dry-run result and ask before any `--apply`. Back up `~/.claude/settings.json` first.

## 4. Confirm no regression

- `python3 "${CLAUDE_PLUGIN_ROOT}/tools/token_diet.py"` exits 1 when the total grew by more than the tolerance (default 300 tokens) since the last record.
- To stop instruction files creeping back: `python3 "${CLAUDE_PLUGIN_ROOT}/tools/token_ceiling.py" --init`, then `--ratchet` after each trim, and run `--staged` from a pre-commit hook.

## Rules

- Report numbers only from commands you ran, with the command.
- A 0-call item may still be needed (quarterly jobs). Raise `--usage-days` or ask before removing.
- Never lower a safety control (guards, deny rules) to save tokens.
