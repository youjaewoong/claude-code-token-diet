#!/usr/bin/env python3
"""UserPromptSubmit 훅 예제: 매 턴 같은 안내 블록을 다시 넣지 않는다.

블록(예: 작업 규칙, 출력 형식)은 같은 내용이면 한 줄 "[이름] 변경 없음" 으로 줄이고,
첫 턴 · 컴팩트(PostCompact) 직후 · N턴마다는 전문을 다시 넣는다.
캐시 파일이 없거나 깨져도 전문을 넣는 쪽으로 떨어진다(안내가 사라지는 것보다 토큰을 더 쓰는 편이 안전).

블록 정의: --blocks-dir (기본 ~/.claude/inject-blocks) 아래 *.md 파일, 파일 이름(확장자 제외)이 블록 이름.
캐시: ~/.cache/claude-code-token-diet/<session_id>.json (CLAUDE_TOKEN_DIET_CACHE 로 바꿀 수 있음)

settings.json 등록 예:
  "hooks": {
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 /path/to/hooks/inject_dedupe.py"}]}],
    "PostCompact":      [{"hooks": [{"type": "command", "command": "python3 /path/to/hooks/inject_dedupe.py"}]}]
  }
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

DEFAULT_EVERY = 10
DEFAULT_BLOCKS_DIR = os.path.join("~", ".claude", "inject-blocks")
CACHE_MAX_AGE_SEC = 7 * 24 * 3600
SESSION_RE = re.compile(r"[\w-]+")


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


def default_cache_dir():
    return os.environ.get("CLAUDE_TOKEN_DIET_CACHE") or os.path.join(
        os.path.expanduser("~"), ".cache", "claude-code-token-diet")


def load_blocks(blocks_dir):
    """디렉터리의 *.md → {이름: 본문}. 디렉터리가 없으면 빈 dict. 이름순으로 고정해 출력 순서를 안정시킨다."""
    out = {}
    path = os.path.expanduser(blocks_dir)
    try:
        names = sorted(os.listdir(path))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".md"):
            continue
        try:
            with open(os.path.join(path, name), encoding="utf-8") as fp:
                text = fp.read().strip()
        except OSError:
            continue
        if text:
            out[name[:-3]] = text
    return out


def _cache_path(cache_dir, session_id):
    return os.path.join(cache_dir, session_id + ".json")


def _read_cache(path):
    """(turn, blocks). 없거나 형식이 틀리면 (0, {}) — 그러면 전부 전문이 된다."""
    try:
        with open(path, encoding="utf-8") as fp:
            saved = json.load(fp)
        turn, blocks = saved["turn"], saved["blocks"]
        if not isinstance(turn, int) or isinstance(turn, bool) or not isinstance(blocks, dict):
            raise ValueError("형식")
        return turn, blocks
    except (OSError, ValueError, KeyError, TypeError):
        return 0, {}


def _write_cache(path, turn, blocks):
    """임시 파일에 쓴 뒤 교체한다. 실패해도 이번 출력에는 영향이 없다(다음 턴이 전문이 될 뿐)."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.tmp%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump({"turn": turn, "blocks": blocks}, fp)
        os.replace(tmp, path)
    except OSError:
        pass


def _prune(cache_dir, now=None):
    """오래된 세션 캐시를 지운다. 이 디렉터리의 *.json 만 대상."""
    now = now if now is not None else time.time()
    try:
        for name in os.listdir(cache_dir):
            if not name.endswith(".json"):
                continue
            p = os.path.join(cache_dir, name)
            if now - os.path.getmtime(p) > CACHE_MAX_AGE_SEC:
                os.remove(p)
    except OSError:
        pass


def render(session_id, blocks, cache_dir=None, every=DEFAULT_EVERY):
    """이번 턴에 넣을 텍스트. session_id 가 이상하면 줄이지 않고 전문."""
    full = "\n\n".join(blocks[k] for k in blocks)
    if not blocks:
        return ""
    if not isinstance(session_id, str) or not SESSION_RE.fullmatch(session_id) or every < 1:
        return full
    cache_dir = cache_dir or default_cache_dir()
    path = _cache_path(cache_dir, session_id)
    turn, saved = _read_cache(path)
    turn += 1
    new_saved, parts = {}, []
    for key, text in blocks.items():
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        old = saved.get(key)
        same = (isinstance(old, dict) and old.get("h") == digest
                and isinstance(old.get("t"), int) and 0 <= turn - old["t"] < every)
        if same:
            new_saved[key] = old
            ago = turn - old["t"]
            unit = "turn" if ago == 1 else "turns"
            parts.append(L("[%s] unchanged (full text %d %s ago)" % (key, ago, unit),
                           "[%s] 변경 없음 (전문은 %d턴 전)" % (key, ago)))
        else:
            new_saved[key] = {"h": digest, "t": turn}
            parts.append(text)
    for key in saved:
        if key not in blocks:
            parts.append(L("[%s] removed (no longer applies)", "[%s] 해제됨 (더는 적용하지 않는다)") % key)
    _write_cache(path, turn, new_saved)
    _prune(cache_dir)
    return "\n\n".join(parts)


def reset(session_id, cache_dir=None):
    """컴팩트 뒤에는 앞선 전문이 요약으로 줄었을 수 있으니 캐시를 지워 다음 턴을 전문으로 만든다."""
    if not isinstance(session_id, str) or not SESSION_RE.fullmatch(session_id):
        return
    try:
        os.remove(_cache_path(cache_dir or default_cache_dir(), session_id))
    except OSError:
        pass


def main(argv=None, stdin=None, stdout=None):
    ap = argparse.ArgumentParser(description=L("UserPromptSubmit hook: do not inject the same block again every turn.",
                                                   "UserPromptSubmit 훅 예제: 매 턴 같은 안내 블록을 다시 넣지 않는다."))
    ap.add_argument("--blocks-dir", default=DEFAULT_BLOCKS_DIR)
    ap.add_argument("--every", type=int, default=DEFAULT_EVERY, help=L("send the full text again every N turns (default: %d)", "N턴마다 전문을 다시 넣는다(기본 %d)") % DEFAULT_EVERY)
    args = ap.parse_args(argv)
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        payload = json.load(stdin)
        if not isinstance(payload, dict):
            payload = {}
    except ValueError:
        payload = {}
    event, sid = payload.get("hook_event_name"), payload.get("session_id")
    if event == "PostCompact":
        reset(sid)
        return 0
    blocks = load_blocks(args.blocks_dir)
    try:
        text = render(sid, blocks, every=args.every)
    except Exception:  # noqa: BLE001 - 어떤 오류든 안내를 잃지 않게 전문으로 떨어진다
        text = "\n\n".join(blocks.values())
    if text:
        json.dump({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}},
                  stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
