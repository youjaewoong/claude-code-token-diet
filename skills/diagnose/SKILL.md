---
name: diagnose
description: Show where this session's tokens go and what can be switched off, using /context and your own usage logs. Read-only.
disable-model-invocation: true
---

# Diagnose my token usage

Run this read-only report and show the user its output as is:

```
python3 "${CLAUDE_PLUGIN_ROOT}/tools/diagnose.py"
```

It runs `claude -p "/context"` once, counts calls per MCP server, skill and agent in the last 30 days of `~/.claude/projects/**/*.jsonl`, and prints one table of zero-call items ordered by tokens you could save, plus three things to do first. It warns when a CLAUDE.md is over 200 lines.

After showing the output:

- Say that the token column is the definition size. Deferred MCP tools only put their names in context, so the real saving can be smaller.
- Do not change settings or delete anything. If the user wants a change, use the `token-diet` skill (one change at a time, re-measure, keep only if the total drops).
- Options: `--days N` for another window, `--json` for machine-readable output.
