# 되돌릴 수 없는 작업 승인 가드

에이전트가 `git push --force` 나 `git branch -D` 를 혼자 실행하면 동료의 커밋이나 아직 병합하지 않은 작업이 사라질 수 있습니다.
토큰을 아끼려고 권한 확인을 줄이는 설정(예: `bypassPermissions`)을 쓸수록, 이 두 가지만은 사람이 한 번 보게 하는 편이 안전합니다.

## 개념

```
에이전트가 Bash 도구 호출
  │
  ▼
PreToolUse 훅(hooks/irreversible_git_guard.py)
  ├─ 일반 명령 ────────────→ 조용히 통과(출력 없음, 종료 코드 0)
  └─ 강제 push·브랜치 삭제 ─→ ask: 사용자에게 승인 요청
                              deny: 종료 코드 2 로 차단(무인 실행용)
```

| 명령 | 가드 | 이유 |
| --- | --- | --- |
| `git push -f`, `--force`, `--force-with-lease`, `+refspec` | 잡음 | 원격 기록을 덮어씀 |
| `git push --delete`, `-d`, `:branch`, `--mirror` | 잡음 | 원격 브랜치가 사라짐 |
| `git branch -D`, `-d -f` | 잡음 | 병합 안 된 커밋이 가리키는 곳을 잃음 |
| `git push --dry-run -f` | 통과 | 실제로 쓰지 않음 |
| `git branch -d`(병합된 브랜치만 지움) | 통과 | git 이 스스로 막음 |
| `echo "git push -f"` | 통과 | 명령 문자열 속 인용일 뿐 |

## 설치

`settings.json` 에 등록합니다. 경로는 이 저장소를 받은 위치로 바꿉니다.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          { "type": "command", "command": "python3 /path/to/claude-code-token-diet/hooks/irreversible_git_guard.py" }
        ]
      }
    ]
  }
}
```

물어볼 사람이 없는 환경(`claude -p` 로 돌리는 자동화)에서는 `--mode deny` 를 붙입니다.

## 설계 메모

- 기본 모드를 `ask` 로 둔 이유: 정당한 강제 push(내 작업 브랜치 rebase 뒤)도 있어서, 막기보다 한 번 보게 하는 쪽이 일을 덜 끊습니다.
- 명령 문자열은 `shlex` 로 나눈 뒤 `;`, `&&`, `|` 같은 연산자 단위로 봅니다. `git -C dir push`, `sudo git push`, `bash -c "git push -f"` 도 잡습니다.
- 따옴표가 안 닫힌 명령은 공백 분리로 떨어져 잡는 쪽으로 판단합니다.
- 입력 JSON 을 읽지 못하면 아무것도 하지 않습니다. 가드가 고장 나서 모든 명령이 막히는 것보다 낫기 때문입니다.

## 한계

- 스크립트 파일 안에서 실행되는 git, 변수로 조립한 명령, alias 는 보지 못합니다.
- 훅은 실수를 줄이는 보조 장치입니다. 최종 방어선은 원격 저장소의 보호 브랜치(force push 금지) 설정입니다.
- 이 훅 자체를 수정하거나 끄는 변경도 사람이 확인하는 파일로 다루는 것이 좋습니다.

## 시험

```
python3 -m unittest tests.test_irreversible_git_guard
```
