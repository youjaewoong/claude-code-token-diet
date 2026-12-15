# claude-code-token-diet

![/context 전후](docs/assets/context-before-after.svg)

**새 Claude Code 세션의 첫 호출을 123.0k → 67.0k 토큰(-46%)으로 줄이는 훅·설정·도구 모음. 한 번에 읽을 수 있는 작은 코드입니다.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![GitHub stars](https://img.shields.io/github/stars/youjaewoong/claude-code-token-diet?style=flat)](https://github.com/youjaewoong/claude-code-token-diet/stargazers)

[English](README.md) | 한국어

Claude Code 는 새 세션을 열 때마다, 턴마다, 에이전트 평가마다 같은 지침·도구 목록·주입 안내를 다시 읽습니다.
이 저장소는 그 토큰이 어디로 가는지 재고, 반복되는 부분을 없앱니다. Python 3.9 이상 표준 라이브러리만 쓰고 설치할 패키지는 없습니다.

## 결과

작성자 환경에서 잰 값입니다([직접 재는 법](#직접-재는-법)). 환경마다 다릅니다.

| 항목 | 전 | 후 |
| --- | --- | --- |
| 새 세션 첫 호출 | 123.0k 토큰 | **67.0k (-46%)** |
| 같은 세션을 `/context` 로 본 값 | - | 53.4k |
| 상시 로딩 지침 파일 | 104KB | 약 24KB |
| 훅 주입, 2턴째부터 | 1,753자 | **297자** |
| 에이전트 평가, 문항당 | 약 120k 토큰 | **약 8k 토큰** |
| 검증 에이전트 첫 호출(화면 시험 도구를 별도 에이전트로 분리) | 13.8k | 9.0k |

## 30초 시작

```
/plugin marketplace add youjaewoong/claude-code-token-diet
/plugin install token-diet@token-diet-tools
/token-diet:diagnose        # 내 세션에서 줄일 수 있는 토큰 보기
```

skill 3개(`/token-diet:diagnose`, `/token-diet:token-diet`, `/token-diet:lean-agents`), 주입 중복 제거 훅·되돌릴 수 없는 git 가드 훅, 간결한 한국어 출력 스타일이 설치됩니다. 중복 제거 훅은 `~/.claude/inject-blocks/` 에 블록을 넣기 전에는 아무것도 하지 않고, git 가드는 강제 push·브랜치 삭제 전에 승인을 묻습니다.

플러그인 없이 클론해서 측정 도구만 쓰려면:

```
git clone https://github.com/youjaewoong/claude-code-token-diet
cd claude-code-token-diet
python3 tools/diagnose.py           # 읽기 전용: 무엇을 끄면 몇 토큰 줄어드는지
python3 tools/context_report.py     # 토큰이 어디로 가는지(`claude -p "/context"` 실행)
python3 tools/token_diet.py         # 합계를 기록하고 줄일 후보 출력(아무것도 고치지 않음)
```

아래 기법에서 필요한 것만 고릅니다. 파일을 쓰는 도구는 모두 기본이 dry-run 이고 `--apply` 를 줘야 씁니다.

## 기법

| # | 기법 | 위치 |
| --- | --- | --- |
| 1 | 반복 주입 블록을 「변경 없음」 한 줄로 | [`hooks/inject_dedupe.py`](hooks/inject_dedupe.py) |
| 2 | 안 쓰는 claude.ai 커넥터 끄기 | [`tools/connector_toggle.py`](tools/connector_toggle.py) |
| 3 | 안 쓰는 기본 도구 제거, 큰 출력 상한 | [`settings/settings.example.json`](settings/settings.example.json) |
| 4 | 상시 로딩 지침을 줄이고 크기 상한을 래칫으로 고정 | [`tools/token_ceiling.py`](tools/token_ceiling.py) |
| 5 | 매일 재고, 오차를 허용하고, 사용 기록으로 가지치기 | [`tools/token_diet.py`](tools/token_diet.py), [문서](docs/usage-pruning.md) |
| 6 | 가벼운 에이전트: 도구 목록 최소화, `omitClaudeMd`, 1단 평가 | [`skills/lean-agents/SKILL.md`](skills/lean-agents/SKILL.md) |

함께 넣은 것: 간결한 한국어 출력 스타일([`output-styles/korean-dev-concise.md`](output-styles/korean-dev-concise.md)), 되돌릴 수 없는 git 승인 가드([`hooks/irreversible_git_guard.py`](hooks/irreversible_git_guard.py), [문서](docs/guards.md)).

### 1. 주입 중복 제거 훅

반복해서 넣던 안내문을 `~/.claude/inject-blocks/<이름>.md` 로 나눠 두고 훅을 등록합니다(경로는 받은 위치로).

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

- 첫 턴과 컴팩트 직후에는 전문, 같은 내용이면 `[rules] 변경 없음 (전문은 3턴 전)` 한 줄, 10턴(`--every N`)이 지나면 다시 전문입니다.
- 블록 내용이 바뀌면 바로 전문이 나갑니다.
- 캐시(`~/.cache/claude-code-token-diet/<세션 id>.json`)가 없거나 깨져도 전문으로 떨어집니다. 안내가 사라지는 일은 없습니다.

### 2. 커넥터 ON/OFF 동기화

```
cp settings/connectors.example.json connectors.json                   # ON/OFF 를 고친다
python3 tools/connector_toggle.py --config connectors.json            # 바뀔 내용만 출력(dry-run, 기본)
python3 tools/connector_toggle.py --config connectors.json --apply    # ~/.claude/settings.json 에 쓴다
```

OFF 인 커넥터만 `deniedMcpServers` 에 들어가고 다른 키와 직접 적어 둔 항목은 보존됩니다. 새 세션부터 적용됩니다.

### 3. 안 쓰는 도구와 출력 상한

[`settings/settings.example.json`](settings/settings.example.json) 의 `permissions.deny`, `env`, `deniedMcpServers` 를 `~/.claude/settings.json` 에 합칩니다.
`Workflow`, `ShareOnboardingGuide`, `ScheduleWakeup` 은 예시이니 안 쓰는 도구만 넣으세요.
`BASH_MAX_OUTPUT_LENGTH`, `MAX_MCP_OUTPUT_TOKENS` 는 큰 출력 한 번이 이후 모든 턴에 다시 읽히는 것을 막습니다.

### 4. 토큰 상한 래칫

정정이 쌓일 때마다 지침이 조금씩 다시 늘어납니다. `token_ceiling.py` 는 상시 로딩 파일의 바이트 상한을 두고, 넘게 늘리는 커밋을 막고, 파일을 줄이면 상한도 따라 내립니다.

```
python3 tools/token_ceiling.py --init        # 현재 크기로 .token-ceiling.json 생성
python3 tools/token_ceiling.py               # 지금 값과 상한 비교
python3 tools/token_ceiling.py --ratchet     # 여유가 생긴 상한을 내림(올리지 않음)
```

게이트 설치(이미 pre-commit 이 있으면 `python3` 줄만 추가):

```
cat > .git/hooks/pre-commit <<'EOF'
#!/bin/sh
python3 /path/to/claude-code-token-diet/tools/token_ceiling.py --staged
EOF
chmod +x .git/hooks/pre-commit
```

게이트는 그 파일에 닿고, 상한을 넘고, HEAD 보다 커진 커밋만 거부합니다. 상한 위에서 줄이는 중인 커밋은 통과하므로 정리 작업이 막히지 않습니다. `--first-call` 을 주면 첫 호출 토큰도 상한으로 관리합니다(모델 호출 1회).

### 5. 회귀 허용 오차를 둔 매일 다이어트

```
python3 tools/token_diet.py                                    # 기록, 판정, 후보 출력
python3 tools/token_diet.py --apply --config connectors.json   # 호출 0건 커넥터를 하나씩 끄며 재측정
```

`claude -p "/context"` 를 읽어 기록하고, 직전 기록보다 `--tolerance`(기본 300 토큰)를 넘게 늘었을 때만 종료 1 입니다.
`--apply` 는 최근 30일 세션 기록에서 호출 0건인 커넥터를 하나씩 끄고, 다시 재서 합계가 줄었을 때만 남깁니다(최대 `--max-rounds` 번, 기본 5).
자세한 내용과 한계: [사용 기록으로 가지치기](docs/usage-pruning.md).

### 6. 가벼운 에이전트

에이전트마다 도구 목록을 일에 필요한 것만 두고, 브리프만으로 일하는 에이전트에는 `omitClaudeMd: true` 를 줍니다. 평가는 메인 세션을 거치지 않고 평가 대상을 메인으로 직접 띄우면(`claude -p --agent ... --setting-sources ""`) 문항당 약 120k → 약 8k 토큰이었습니다. 명령과 주의점: [`skills/lean-agents/SKILL.md`](skills/lean-agents/SKILL.md).

## 직접 재는 법

범주별·MCP 서버별로 토큰이 어디로 가는지:

```
python3 tools/context_report.py
```

첫 호출에 실제로 들어간 토큰(모델 호출이 한 번 일어납니다):

```
claude -p "ok" --output-format json | python3 -c 'import json,sys; u=json.load(sys.stdin)["usage"]; print(u["input_tokens"]+u.get("cache_creation_input_tokens",0)+u.get("cache_read_input_tokens",0))'
```

바꾸기 전과 후에 같은 방법으로 재서 견줍니다. 시험은 `python3 -m unittest discover -s tests`.

## 자주 묻는 질문

**내 설정이 망가지지 않나요?** 파일을 쓰는 도구는 기본이 dry-run 입니다. `--apply` 는 임시 파일에 쓴 뒤 교체하고 다른 키를 보존하며, `token_diet.py --apply` 는 합계가 줄지 않으면 그 파일을 되돌립니다. 그래도 `~/.claude/settings.json` 은 먼저 백업하세요.

**패키지 설치가 필요한가요?** 없습니다. Python 3.9 이상 표준 라이브러리만 씁니다.

**중복 제거 캐시가 깨지면?** 훅이 전문을 냅니다. 토큰은 더 쓰지만 안내가 사라지지는 않습니다.

**생각보다 덜 줄어듭니다.** 무엇을 로딩하느냐에 달렸습니다. 먼저 `context_report.py` 로 큰 행(MCP 서버·skill·에이전트·지침 파일)을 찾아 거기서 줄이세요. 위 숫자는 한 환경의 값이고 보장이 아닙니다.

**분기마다 쓰는 커넥터가 호출 0건으로 나옵니다.** 기본은 최근 30일입니다. `--usage-days` 를 늘리거나 `connectors.json` 에서 ON 으로 두세요.

**Windows 에서 되나요?** macOS/Linux 경로와 셸에서만 확인했습니다. 제보와 수정을 환영합니다.

**훅·설정 키 이름이 제 버전과 다릅니다.** Claude Code 버전마다 다를 수 있습니다. 적용 뒤 `/context`, `/hooks` 로 실제로 먹었는지 확인하세요.

## 구성

```
hooks/inject_dedupe.py            UserPromptSubmit/PostCompact 훅: 주입 중복 제거
hooks/irreversible_git_guard.py   PreToolUse 훅: 강제 push·브랜치 삭제 승인 가드
tools/diagnose.py                 읽기 전용 진단: 호출 0건 서버·skill·에이전트를 토큰 순으로
tools/context_report.py           /context 출력 -> 범주·MCP 서버별 표
tools/connector_toggle.py         커넥터 ON/OFF -> deniedMcpServers
tools/token_ceiling.py            크기 상한, 래칫, pre-commit 게이트
tools/token_diet.py               매일 측정, 회귀 판정, 사용 기록 가지치기
settings/                         설정·커넥터 예시
docs/                             가드, 사용 기록 가지치기
output-styles/                    한국어 개발자용 간결 출력 스타일
tests/                            unittest
```

## 라이선스

MIT. [LICENSE](LICENSE).
