# 사용 기록으로 skill·커넥터·에이전트 가지치기

*English: Count what you actually call in your session logs, then switch off the skills, connectors and agents with zero calls, one at a time, keeping a change only if the measured total drops.*

"혹시 쓸지 모르니 켜 둔" 도구는 새 세션마다 도구 이름·설명으로 컨텍스트를 차지합니다.
무엇을 끌지 감으로 정하면 실제로 쓰던 것을 끄거나 큰 덩어리를 놓칩니다. 세션 기록을 세어서 정합니다.

## 흐름

```
세션 기록(~/.claude/projects/**/*.jsonl)
  │  최근 N일(기본 30일) 호출 수를 센다
  ▼
호출 0건 목록  ──┬─ MCP 서버/커넥터 ─→ 자동 후보: OFF 로 바꿔 보고 재측정
                 ├─ skill ───────────→ 보고만 (아래 「skill 숨기기」)
                 └─ 에이전트 ────────→ 보고만 (정의 파일을 지우거나 합침)
  ▼
하나 끄고 → /context 다시 측정 → 합계가 줄었으면 남기고, 아니면 그 항목만 되돌림
  ▼
최대 N번 시도(--max-rounds, 기본 5)하고 멈춤 → 남은 후보는 다음 회차에
```

## 무엇을 세는가

`tools/token_diet.py` 는 세션 기록의 `tool_use` 줄을 읽어 셉니다.

| 대상 | 센 곳 |
| --- | --- |
| MCP 서버 | 도구 이름 `mcp__<서버>__<도구>` 의 `<서버>` |
| 에이전트 | `Agent`·`Task` 호출의 `subagent_type` |
| skill | `Skill` 호출의 `skill` 과 `/이름` 직접 호출(`<command-name>`) |

- 줄에 `timestamp` 가 있으면 그 시각으로 기간을 가르고, 없으면 파일 수정 시각을 씁니다.
- 서버 이름은 `claude.ai Slack`(설정의 이름)과 `claude_ai_Slack`(도구 이름 속 이름)을 같은 것으로 맞춰 비교합니다.
- 호출이 하나도 안 보이면(기록 폴더가 없거나 비어 있으면) `--apply` 는 거부합니다. 기록을 못 읽은 것을 "안 썼다"로 오해해 전부 끄지 않게 하는 장치입니다.

## 쓰는 법

후보만 보기(파일을 고치지 않음):

```
python3 tools/token_diet.py
```

호출 0건 커넥터를 하나씩 끄며 재측정:

```
cp settings/connectors.example.json connectors.json    # 지금 쓰는 커넥터를 ON 으로 적는다
python3 tools/token_diet.py --apply --config connectors.json
```

- `connectors.json` 에 ON 으로 적힌 커넥터만 OFF 로 바꿉니다. 목록에 없는 서버는 후보로만 보입니다.
- 끄고 다시 `claude -p "/context"` 를 돌려 합계가 줄지 않았으면(또는 재지 못했으면) 그 항목만 원래 파일 내용으로 되돌립니다.
- 새 세션부터 적용됩니다. 다시 쓰려면 `connectors.json` 에서 `ON` 으로 바꾸고 `tools/connector_toggle.py --apply` 를 돌립니다.

## skill 숨기기(수동)

호출 0건 skill 은 지우기보다 모델 목록에서만 숨기는 편이 안전합니다. 사용자가 `/이름` 으로 직접 부르는 것은 그대로 됩니다.
Claude Code 설정의 `skillOverrides` 에 `"이름": "user-invocable-only"` 를 적습니다(키 이름은 버전에 따라 다를 수 있으니 `/context` 의 Skills 합계가 줄었는지로 확인하세요).

```json
{
  "skillOverrides": {
    "rarely-used-skill": "user-invocable-only"
  }
}
```

## 에이전트 정리

호출 0건 에이전트는 정의 파일을 지우기 전에 비슷한 것끼리 합칠 수 있는지 봅니다.
에이전트 정의는 이름·설명·도구 목록이 매 세션 컨텍스트에 실리므로(`/context` 의 Custom agents), 줄 수가 아니라 개수와 설명 길이가 비용입니다.
도구 목록 최소화와 `omitClaudeMd` 는 `lean-agents` skill 을 봅니다.

## 매일 돌리기

```
python3 tools/token_diet.py            # 기록하고 판정. 회귀(합계가 직전보다 허용 오차 이상 늘어남)면 종료 1
```

- 히스토리는 `~/.cache/claude-code-token-diet/history.jsonl` 에 한 줄씩 쌓입니다(`--history` 로 위치 변경, `--no-record` 로 끔).
- 허용 오차 기본은 300 토큰입니다(`--tolerance`). 측정 잡음이 있으니 0 으로 두면 거짓 회귀가 납니다.
- cron 이나 launchd 로 하루 한 번 돌리고 종료 1 일 때만 알리면, 새 지침·MCP·에이전트가 늘어 조용히 다시 커지는 것을 잡을 수 있습니다.
- 커밋 시점에 막고 싶은 항목(지침 파일 크기)은 [`tools/token_ceiling.py`](../tools/token_ceiling.py) 를 씁니다.

## 한계

- 호출 수는 과거 기록입니다. 분기마다 한 번 쓰는 도구는 30일 창에서 0건으로 보일 수 있으니 `--usage-days` 를 늘리거나 후보를 눈으로 확인하세요.
- 세션 기록은 이 컴퓨터의 것만 셉니다. 다른 컴퓨터에서 쓰는 도구는 보이지 않습니다.
- `/context` 합계가 줄어도 그 도구가 필요했던 작업이 느려질 수 있습니다. 되돌리기 쉽게 한 번에 하나씩만 끕니다.
