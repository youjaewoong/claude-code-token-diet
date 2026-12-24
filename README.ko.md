# claude-code-token-diet

**지침 파일이 다시 커지는 커밋을 막습니다.**

`tools/token_ceiling.py` 는 지침 파일(CLAUDE.md, AGENTS.md, 에이전트 정의)에 크기 상한을 두고, 상한을 넘게 늘리는 커밋을 거부합니다. 줄인 뒤 `--ratchet` 을 실행하면 상한이 내려갑니다. Python 3.9 이상 표준 라이브러리만 씁니다.

```
$ git commit -m "규칙 한 줄 추가"
토큰 상한: 상시 로딩 파일 합계 6,240 B 가 상한 6,000 B 를 넘고 마지막 커밋(6,000 B)보다 240 B 늘었습니다(늘어난 파일: CLAUDE.md +240). 같은 커밋에서 다른 곳을 그만큼 줄이거나 규칙을 더하지 마세요.
```

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![GitHub stars](https://img.shields.io/github/stars/youjaewoong/claude-code-token-diet?style=flat)](https://github.com/youjaewoong/claude-code-token-diet/stargazers)

[English](README.md) | 한국어

같은 저장소에 세션 토큰이 어디로 가는지 재고 줄이는 도구도 들어 있습니다. 출력은 영어가 기본이고 `TOKEN_DIET_LANG=ko` 를 주면 한국어입니다.

## 30초 시작: 지침 파일이 다시 커지지 않게

```
git clone https://github.com/youjaewoong/claude-code-token-diet ~/claude-code-token-diet
export TOKEN_DIET_LANG=ko        # 한국어 출력(셸 설정 파일에 넣으면 git 훅에도 적용)
cd /path/to/your/repo
python3 ~/claude-code-token-diet/tools/token_ceiling.py --init    # 상한 = 지금 크기
```

게이트를 설치합니다. 아래는 훅 파일을 새로 씁니다. 이미 pre-commit 이 있으면 `python3` 줄 끝에 `|| exit 1` 을 붙여 그 안에 넣으세요.

```
cat > .git/hooks/pre-commit <<'EOF'
#!/bin/sh
python3 "$HOME/claude-code-token-diet/tools/token_ceiling.py" --staged
EOF
chmod +x .git/hooks/pre-commit
```

커밋은 세 가지가 모두 맞을 때만 거부됩니다. 목록의 파일에 닿고, 합계가 상한을 넘고, 마지막 커밋보다 커진 경우입니다. 상한 위에서 줄이는 중인 커밋은 통과합니다. 예외가 하나 있습니다. `.token-ceiling.json` 이 없거나 깨져 있으면 훅이 모든 커밋을 막으므로 이 파일은 커밋해 두세요. 정리한 뒤에는 상한을 내립니다.

```
$ python3 ~/claude-code-token-diet/tools/token_ceiling.py --ratchet
상시 로딩 파일 합계(B)             5,500 / 상한 6,000 -> 하회
상한 내림: files_bytes 6,000 -> 5,500
```

하지 않는 것:

- 토큰이 아니라 바이트로 셉니다.
- 파일 전체를 셉니다. 에이전트 정의에서 매 세션 실리는 것은 이름·설명·도구 목록뿐이고 본문은 실행할 때 읽히지만, 본문이 늘어도 함께 셉니다.
- `.token-ceiling.json` 에 적힌 저장소 안 파일만 셉니다. `@` 로 불러오는 파일은 따라가지 않습니다.
- `--init` 은 그때 있는 기본 파일만 적습니다. 나머지는 `files` 에 직접 넣으세요.
- 심볼릭 링크는 작업 트리와 커밋 모두 가리키는 파일로 한 번만 셉니다. 폴더 링크 안은 따라가지 않으므로 실제 경로를 `files` 에 적습니다. 저장소 밖을 가리키는 링크도 세지 않습니다.
- 도구는 상한을 올리지 않지만 `.token-ceiling.json` 을 손으로 고칠 수 있고, `git commit --no-verify` 는 훅을 건너뜁니다.

## 재고 줄이기

```
/plugin marketplace add youjaewoong/claude-code-token-diet
/plugin install token-diet@token-diet-tools
/token-diet:diagnose        # 최근 30일 동안 안 쓴 것 보기
```

skill 3개(`/token-diet:diagnose`, `/token-diet:token-diet`, `/token-diet:lean-agents`), 주입 중복 제거 훅·되돌릴 수 없는 git 가드 훅, 골라야만 켜지는 간결한 한국어 출력 스타일이 설치됩니다. 중복 제거 훅은 `~/.claude/inject-blocks/` 에 블록을 넣기 전에는 아무것도 하지 않고, git 가드는 강제 push·브랜치 삭제 전에 승인을 묻습니다.

클론한 곳에서 측정 도구만 돌리려면:

```
cd ~/claude-code-token-diet
python3 tools/diagnose.py           # 읽기 전용: 호출 0건 서버·skill·에이전트를 정의 크기 순으로
python3 tools/context_report.py     # 토큰이 어디로 가는지(`claude -p "/context"` 실행)
python3 tools/token_diet.py         # 합계를 기록하고 줄일 후보 출력(설정은 고치지 않음)
```

`diagnose.py` 의 토큰 칸은 상한입니다. MCP 도구는 [기본이 지연 로드](https://code.claude.com/docs/en/mcp)라 이름과 서버 안내만 실리므로 서버를 꺼도 훨씬 적게 줄 수 있습니다. 실제 차이는 다시 재서 확인하세요. 설정을 고치는 도구는 모두 기본이 dry-run 이고 `--apply` 를 줘야 씁니다.

### 내장 명령을 먼저 써 보세요

안 쓰는 것을 찾는 것만 필요하면 Claude Code 에 이미 있습니다([공식 문서](https://code.claude.com/docs/en/skills), 2026-12-24 확인).

- `/doctor`: 안 쓰는 skill·MCP 서버·플러그인을 컨텍스트 비용과 견주고, `CLAUDE.md` 정리를 제안하며, 고치기 전에 묻습니다.
- `/skill-doctor`: skill 별 비용과 사용 횟수.
- `/usage`: 구독 요금제에서 한도를 무엇이 쓰는지와 권고.

이 저장소가 더하는 것은 그 뒤에 도는 커밋 시점 검사이고, 위 문서에는 그런 기능이 없습니다. `diagnose.py` 는 안 쓴 에이전트도 함께 보여 줍니다.

## 결과

![작성자 환경의 /context 전후](docs/assets/context-before-after.svg)

작성자 환경에서 잰 값입니다([직접 재는 법](#직접-재는-법)). [CHANGELOG](CHANGELOG.md) 에 0.2.0 에서 다시 쟀다고 적힌 것은 첫 호출과 `/context` 뿐이고 나머지 행은 그 전 값입니다. **플러그인 설치만으로는 이 수치가 나오지 않습니다.** 지침 파일과 에이전트 정의를 손으로 고친 것까지, 그 환경에서 바꾼 것을 모두 합친 결과입니다.

| 항목 | 전 | 후 |
| --- | --- | --- |
| 새 세션 첫 호출 | 123.0k 토큰 | 67.0k (-46%) |
| 같은 세션을 `/context` 로 본 값 | 72.3k | 53.4k |
| 상시 로딩 지침 파일 | 104KB | 약 24KB |
| 훅 주입, 2턴째부터 | 1,753자 | 297자 |
| 에이전트 평가, 문항당 | 약 120k 토큰 | 약 8k 토큰 |
| 검증 에이전트 첫 호출(화면 시험 도구를 별도 에이전트로 분리) | 13.8k | 9.0k |

설명하지 못하는 부분: 첫 호출은 56.0k 줄었는데 `/context` 합계는 18.9k 만 줄었습니다. 이 차이를 설명하지 못하므로 -46% 는 반복해 확인하지 않은 한 번의 측정값이고 기대할 절감폭이 아닙니다.

## 기법

| # | 기법 | 위치 |
| --- | --- | --- |
| 1 | 반복 주입 블록을 「변경 없음」 한 줄로 | [`hooks/inject_dedupe.py`](hooks/inject_dedupe.py) |
| 2 | 안 쓰는 claude.ai 커넥터 끄기 | [`tools/connector_toggle.py`](tools/connector_toggle.py) |
| 3 | 안 쓰는 기본 도구 제거 | [`settings/settings.example.json`](settings/settings.example.json) |
| 4 | 상시 로딩 지침을 줄이고 크기 상한을 래칫으로 고정 | [`tools/token_ceiling.py`](tools/token_ceiling.py) |
| 5 | 매일 재고, 오차를 허용하고, 사용 기록으로 가지치기 | [`tools/token_diet.py`](tools/token_diet.py), [문서](docs/usage-pruning.md) |
| 6 | 가벼운 에이전트: 도구 목록 최소화, `omitClaudeMd`, 1단 평가 | [`skills/lean-agents/SKILL.md`](skills/lean-agents/SKILL.md) |

함께 넣은 것: 골라 쓰는 간결한 한국어 출력 스타일([`output-styles/korean-dev-concise.md`](output-styles/korean-dev-concise.md)), 되돌릴 수 없는 git 승인 가드([`hooks/irreversible_git_guard.py`](hooks/irreversible_git_guard.py), [문서](docs/guards.md)).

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

### 3. 안 쓰는 기본 도구

[`settings/settings.example.json`](settings/settings.example.json) 의 `permissions.deny`, `deniedMcpServers` 를 `~/.claude/settings.json` 에 합칩니다.
`Workflow`, `ShareOnboardingGuide`, `ScheduleWakeup` 은 예시이니 안 쓰는 도구만 넣으세요.
큰 출력을 줄이는 `BASH_MAX_OUTPUT_LENGTH`, `MAX_MCP_OUTPUT_TOKENS` 는 [기본값](https://code.claude.com/docs/en/env-vars)(30,000자, 25,000토큰)보다 낮게 줄 때만 효과가 있습니다.

### 4. 토큰 상한 래칫

설치는 [30초 시작](#30초-시작-지침-파일이-다시-커지지-않게)에 있습니다. `files` 는 글롭입니다. `*` 는 한 폴더 안, `**` 는 하위 폴더까지입니다.

```
python3 tools/token_ceiling.py               # 지금 값과 상한 비교
python3 tools/token_ceiling.py --ratchet     # 여유가 생긴 상한을 내림(올리지 않음)
```

첫 호출 토큰에도 상한을 두려면 `--init --first-call` 로 설정을 만들고, 잴 때마다 `--first-call` 을 줍니다(한 번에 실제 모델 호출 1회). 커밋 게이트는 바이트만 검사합니다.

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

**내 설정이 망가지지 않나요?** 설정을 고치는 도구는 기본이 dry-run 입니다. `--apply` 는 임시 파일에 쓴 뒤 교체하고 다른 키를 보존하며, `token_diet.py --apply` 는 합계가 줄지 않으면 그 파일을 되돌립니다. 그래도 `~/.claude/settings.json` 은 먼저 백업하세요.

**출력 언어는 어떻게 바꾸나요?** 기본은 영어입니다. 한국어는 `TOKEN_DIET_LANG=ko` 입니다. 셸에서 `export` 하면 git 훅에도 적용되고, Claude Code 에는 `~/.claude/settings.json` 에 `"env": {"TOKEN_DIET_LANG": "ko"}` 를 넣습니다. `docs/` 문서와 코드 주석은 한국어입니다.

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
output-styles/                    골라 쓰는 한국어 간결 출력 스타일
tests/                            unittest
```

## 라이선스

MIT. [LICENSE](LICENSE).
