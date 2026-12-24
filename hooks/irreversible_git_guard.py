#!/usr/bin/env python3
"""PreToolUse(Bash) 훅 예제: 되돌릴 수 없는 git 명령을 승인 없이 실행하지 못하게 한다.

잡는 것
  - 강제 push: git push --force / -f / --force-with-lease / +refspec
  - 원격 브랜치 삭제: git push --delete / -d / :branch, git push --mirror
  - 로컬 브랜치 강제 삭제: git branch -D (또는 -d/--delete 에 -f/--force)
잡지 않는 것: git push --dry-run, 일반 push, 안전한 git branch -d, 명령 문자열 안의 인용(예: echo "git push -f").

모드
  --mode ask  (기본) 사용자에게 승인을 묻는다(permissionDecision: ask). 승인하면 그대로 실행된다.
  --mode deny        무조건 막는다(종료 코드 2). 무인 실행(-p)처럼 물을 사람이 없을 때.

settings.json 등록 예:
  "hooks": {"PreToolUse": [{"matcher": "Bash",
     "hooks": [{"type": "command", "command": "python3 /path/to/hooks/irreversible_git_guard.py"}]}]}

한계: 이 훅은 명령 문자열을 읽는 예제다. 스크립트 파일 안에서 실행되는 git, 변수로 조립한 명령,
alias 는 못 본다. 진짜 방어선은 원격 저장소의 보호 브랜치 설정이고 이 훅은 실수를 줄이는 보조 장치다.
"""
import argparse
import json
import os
import re
import shlex
import sys

SHELLS = ("bash", "sh", "zsh", "dash")
PREFIX_WORDS = ("sudo", "command", "env", "time", "nohup", "exec")
GIT_VALUE_OPTS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")
OPERATORS = {";", "&&", "||", "|", "&", "(", ")", "<", ">", ">>"}
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


def _force_push(detail):
    return L("force push (%s)", "강제 push(%s)") % detail


def _remote_delete(detail):
    return L("remote branch delete (%s)", "원격 브랜치 삭제(%s)") % detail


def tokenize(command):
    """명령 문자열 → 토큰 목록. 따옴표가 안 닫혔으면 공백 분리로 떨어진다(잡는 쪽으로)."""
    text = command.replace("\r", "\n").replace("\n", " ; ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # '#' 뒤를 주석으로 버리면 그 뒤 명령을 놓친다
    try:
        return list(lex)
    except ValueError:
        return text.split()


def segments(tokens):
    seg = []
    for tok in tokens:
        if tok in OPERATORS:
            if seg:
                yield seg
            seg = []
        else:
            seg.append(tok)
    if seg:
        yield seg


def _short_letters(tok):
    """'-fu' → {'f','u'}. 짧은 옵션 묶음이 아니면 빈 집합."""
    if re.fullmatch(r"-[A-Za-z0-9]+", tok):
        return set(tok[1:])
    return set()


def classify_push(args):
    if "--dry-run" in args or any(a == "-n" or (_short_letters(a) and "n" in _short_letters(a)) for a in args):
        return []
    reasons = []
    for a in args:
        if a == "--force" or a.startswith("--force-with-lease") or a == "--force-if-includes":
            reasons.append(_force_push(a))
        elif a in ("--delete", "--mirror"):
            reasons.append(L("remote branch delete or mirror push (%s)", "원격 브랜치 삭제/미러 push(%s)") % a)
        elif a.startswith("--"):
            continue
        elif a.startswith("-"):
            letters = _short_letters(a)
            if "f" in letters:
                reasons.append(_force_push(a))
            if "d" in letters:
                reasons.append(_remote_delete(a))
        elif a.startswith("+"):
            reasons.append(_force_push("+refspec %s" % a))
        elif a.startswith(":") and len(a) > 1:
            reasons.append(_remote_delete(a))
    return reasons


def classify_branch(args):
    letters = set()
    longs = set()
    for a in args:
        if a.startswith("--"):
            longs.add(a)
        else:
            letters |= _short_letters(a)
    force = "f" in letters or "--force" in longs
    if "D" in letters:
        return [L("local branch force delete (-D)", "로컬 브랜치 강제 삭제(-D)")]
    if ("d" in letters or "--delete" in longs) and force:
        return [L("local branch force delete (--delete --force)", "로컬 브랜치 강제 삭제(--delete --force)")]
    return []


def classify_segment(seg, depth=0):
    i = 0
    while i < len(seg) and (ENV_ASSIGN.match(seg[i]) or seg[i] in PREFIX_WORDS):
        i += 1
    if i >= len(seg):
        return []
    head = seg[i].rsplit("/", 1)[-1]
    rest = seg[i + 1:]
    if head in SHELLS and "-c" in rest and depth < 3:
        idx = rest.index("-c")
        if idx + 1 < len(rest):
            return classify(rest[idx + 1], depth + 1)
        return []
    if head != "git":
        return []
    j = 0
    while j < len(rest) and rest[j].startswith("-"):
        j += 2 if rest[j] in GIT_VALUE_OPTS else 1
    if j >= len(rest):
        return []
    sub, args = rest[j], rest[j + 1:]
    if sub == "push":
        return classify_push(args)
    if sub == "branch":
        return classify_branch(args)
    return []


def classify(command, depth=0):
    """명령 문자열 → 되돌릴 수 없는 동작 이유 목록(비면 통과)."""
    reasons = []
    for seg in segments(tokenize(command)):
        reasons.extend(classify_segment(seg, depth))
    return reasons


def main(argv=None, stdin=None, stdout=None, stderr=None):
    ap = argparse.ArgumentParser(description=L("PreToolUse hook: ask before git commands that cannot be undone.",
                                                   "PreToolUse(Bash) 훅 예제: 되돌릴 수 없는 git 명령을 승인 없이 실행하지 못하게 한다."))
    ap.add_argument("--mode", choices=("ask", "deny"), default="ask")
    args = ap.parse_args(argv)
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    try:
        payload = json.load(stdin)
        command = payload["tool_input"]["command"]
        if payload.get("tool_name", "Bash") != "Bash" or not isinstance(command, str):
            return 0
    except (ValueError, KeyError, TypeError, AttributeError):
        return 0  # 읽을 수 없는 입력은 이 훅의 대상이 아니다
    reasons = classify(command)
    if not reasons:
        return 0
    message = L("This git command cannot be undone: %s. Check the repository and branch before approving.",
                "되돌릴 수 없는 git 동작입니다: %s. 대상 저장소·브랜치를 확인하고 승인하세요.") % ", ".join(reasons)
    if args.mode == "deny":
        print(message, file=stderr)
        return 2
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                      "permissionDecisionReason": message}}, stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
