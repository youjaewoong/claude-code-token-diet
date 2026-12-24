---
name: lean-agents
description: "Keep Claude Code agent definitions cheap: minimal tool lists, omitClaudeMd, merge or split, one-level evaluation."
disable-model-invocation: true
---

# Lean agents

An agent definition (name, description, tool list) is read in every session, and its prompt is read on every run. Keep both small.

## 1. Minimal tool list

Set `tools:` in the agent frontmatter to exactly what the job needs (for example `Read, Grep, Glob` for a reviewer). An agent without `tools` inherits every tool, including every MCP tool, and pays for all of their descriptions.
Split off heavy tools: if only some runs need browser automation, put that tool in a small agent of its own so the others stop carrying it. (In the author's setup this took one verifier agent's first call from 13.8k to 9.0k tokens.)

## 2. `omitClaudeMd: true`

For a subagent that gets everything it needs from the prompt it is given, add `omitClaudeMd: true` to its frontmatter (Claude Code v2.1.271+). It then starts without the user, project and local CLAUDE.md files in its initial context. It is ignored when the agent runs as the main agent via `--agent`.
Field names are camelCase and must match exactly. A misspelled field is silently ignored, so verify the effect with a measurement.

## 3. Evaluate one level deep

Evaluating through a main session that spawns the agent re-reads the whole main context per item. Launch the agent directly as the main one instead:

```
claude -p "<task>" --agent reviewer \
  --agents '{"reviewer": {"description": "...", "prompt": "..."}}' \
  --setting-sources "" --no-session-persistence --strict-mcp-config \
  --model sonnet --permission-mode default --tools "Read,Grep,Glob" \
  --output-format stream-json --verbose
```

In the author's setup this took evaluation from about 120k to about 8k tokens per item.
`--setting-sources ""` skips user and project settings, so hooks and output styles do not run in this evaluation: it measures the agent definition only. Give read-only tools only, and define pass conditions that can be checked mechanically (length cap, required phrases, forbidden phrases).

## Checklist

- [ ] `tools:` lists only what is needed
- [ ] `omitClaudeMd: true` where the prompt is self-contained
- [ ] before/after measured with `python3 "${CLAUDE_PLUGIN_ROOT}/tools/context_report.py"`
