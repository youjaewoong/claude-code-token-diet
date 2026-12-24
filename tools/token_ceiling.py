#!/usr/bin/env python3
"""토큰 상한 래칫: 매 세션 읽히는 것의 크기를 숫자 상한으로 고정하고, 늘리는 커밋은 막고, 줄어든 만큼 상한을 내린다.

왜: 지침을 한 번 줄여도 정정이 쌓일 때마다 규칙이 조금씩 다시 붙어 줄인 양을 되먹는다.
    사람 기억에 맡기지 말고 "상시 로딩 파일 합계 N바이트 이하"를 커밋 시점에 기계가 지키게 한다.

설정 파일 .token-ceiling.json (저장소 루트, --init 으로 현재 값에서 만든다):
  {
    "files": ["CLAUDE.md", "AGENTS.md", ".claude/agents/**/*.md"],  # 매 세션 읽히는 파일(글롭: * 는 / 를 넘지 않고 ** 는 하위 폴더 전부)
    "ceilings": {"files_bytes": 24000, "first_call_tokens": 69300},
    "first_call_noise_pct": 3                                      # 첫 호출 토큰 측정 잡음 허용(%)
  }

동작
  --staged            커밋 게이트(종료 1 = 거부). 인덱스 합계가 상한을 넘으면서 마지막 커밋(HEAD)보다 늘었을 때만
                      막는다(상시 로딩 파일에 닿지 않은 커밋은 합계가 같아 통과). 이미 상한을 넘은 상태에서 늘지 않는
                      커밋(줄이는 중인 커밋)은 통과한다.
  (없음)              지금 값과 상한을 견줘 표로 출력(초과가 있으면 종료 1)
  --ratchet           측정이 상한보다 낮은 항목의 상한을 그 값으로 내린다(올리지 않는다)
  --first-call        첫 호출 토큰도 잰다(claude -p 1회, 모델 호출 발생)
  --init              설정 파일이 없을 때 현재 측정값으로 만든다
pre-commit 에 걸기: .git/hooks/pre-commit 에  python3 /path/to/tools/token_ceiling.py --staged
"""
import argparse
import fnmatch
import json
import os
import posixpath
import shutil
import subprocess
import sys

CONFIG_NAME = ".token-ceiling.json"
K_FILES, K_FIRST = "files_bytes", "first_call_tokens"
DEFAULT_FILES = ["CLAUDE.md", "AGENTS.md", ".claude/agents/**/*.md"]  # Claude Code 는 agents 하위 폴더도 읽는다


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


def label(key):
    return {K_FILES: L("Always-loaded files (B)", "상시 로딩 파일 합계(B)"),
            K_FIRST: L("First-call input tokens", "첫 호출 입력 토큰")}.get(key, key)


def status_label(status):
    return {"over": L("over", "초과"), "under": L("under", "하회"), "equal": L("equal", "동일"),
            "unmeasured": L("not measured", "측정불가")}[status]


class ConfigError(Exception):
    pass


def load_config(path):
    try:
        with open(path, encoding="utf-8") as fp:
            cfg = json.load(fp)
    except FileNotFoundError:
        raise ConfigError(L("config file not found: %s (create it with --init)",
                            "설정 파일이 없습니다: %s (--init 으로 만들 수 있습니다)") % path)
    except ValueError as exc:
        raise ConfigError(L("cannot read config JSON: %s (%s)", "설정 JSON 을 읽지 못했습니다: %s (%s)") % (path, exc))
    if (not isinstance(cfg, dict) or not isinstance(cfg.get("files"), list) or not cfg["files"]
            or not all(isinstance(g, str) for g in cfg["files"])):
        raise ConfigError(L('"files" must be a list of glob strings', '"files" 는 글롭 문자열 목록이어야 합니다'))
    ceilings = cfg.get("ceilings")
    if (not isinstance(ceilings, dict)
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in ceilings.values())):
        raise ConfigError(L('"ceilings" must be an object of positive numbers', '"ceilings" 는 양수 값의 객체여야 합니다'))
    return cfg


def save_config(path, cfg):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(cfg, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    os.replace(tmp, path)


def _git(repo, *args):
    try:
        proc = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return b""
    return proc.stdout


def _match_parts(parts, pats):
    """glob.glob(recursive=True) 와 같은 규칙: * 는 / 를 넘지 않고, ** 는 폴더 0개 이상, 점 파일은 점 패턴만."""
    if not pats:
        return not parts
    hidden = bool(parts) and parts[0].startswith(".")
    if pats[0] == "**":
        return _match_parts(parts, pats[1:]) or (bool(parts) and not hidden and _match_parts(parts[1:], pats))
    return (bool(parts) and (not hidden or pats[0].startswith(".")) and fnmatch.fnmatchcase(parts[0], pats[0])
            and _match_parts(parts[1:], pats[1:]))


def _matches(path, globs):
    """git 목록에서 만든 경로용. 작업 트리(_expand)와 같은 파일을 골라야 게이트와 표의 합계가 같다."""
    return any(_match_parts(path.split("/"), posixpath.normpath(g).split("/")) for g in globs)


def _expand(repo, pattern):
    """작업 트리에서 패턴에 걸리는 경로. 커밋 내용과 같게 폴더 링크 안은 들어가지 않는다(고리에 멈추지 않는다)."""
    parts = posixpath.normpath(pattern).split("/")
    fixed = 0  # 앞쪽의 글자 그대로인 폴더에서 시작한다
    while fixed < len(parts) - 1 and not any(c in parts[fixed] for c in "*?["):
        fixed += 1
    base = os.path.join(repo, *parts[:fixed])
    if os.path.realpath(base) != os.path.normpath(os.path.join(os.path.realpath(repo), *parts[:fixed])):
        return []
    found = []
    for folder, dirs, names in os.walk(base):  # followlinks=False
        rel = os.path.relpath(folder, repo)
        prefix = [] if rel == os.curdir else rel.split(os.sep)
        if "**" not in parts and len(prefix) >= len(parts) - 1:
            dirs[:] = []
        dirs[:] = [d for d in dirs if d != ".git"]
        found += [os.path.join(folder, n) for n in names if _match_parts(prefix + [n], parts)]
    return found


def worktree_sizes(repo, globs):
    """{실제 파일의 상대 경로: 바이트} 작업 트리 기준(세션이 실제로 읽는 것).
    링크는 대상 파일로 한 번만 세고, 저장소 밖을 가리키면 커밋에 내용이 없으므로 세지 않는다."""
    root = os.path.realpath(repo)
    out = {}
    for g in globs:
        for p in _expand(repo, g):
            if os.path.isfile(p):
                real = os.path.relpath(os.path.realpath(p), root)
                if real != os.pardir and not real.startswith(os.pardir + os.sep):
                    out[real] = os.path.getsize(p)
    return out


def _resolve(root, path, links):
    """커밋 내용 안에서 링크를 끝까지 따라간 경로. 저장소 밖이거나 고리면 None."""
    todo, done, hops = path.split("/"), [], 0
    while todo:
        part = todo.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not done:  # 저장소 밖으로 나갔다. ../<저장소>/… 처럼 되돌아오면 절대 경로 링크와 같게 본다
                back = os.path.relpath(os.path.realpath(os.path.join(root, os.pardir, *todo)), root)
                if back == os.pardir or back.startswith(os.pardir + os.sep):
                    return None
                todo = back.split(os.sep)
                continue
            done.pop()
            continue
        target = links.get("/".join(done + [part]))
        if target is None:
            done.append(part)
            continue
        hops += 1
        if hops > 40:
            return None
        if os.path.isabs(target):
            target, done = os.path.relpath(os.path.realpath(target), root), []
        todo = target.split("/") + todo
    return "/".join(done)


def _tree_sizes(repo, globs, entries):
    """git 목록 [(mode, sha, 경로)] 을 작업 트리처럼 센다: 파일 링크는 따라가고 같은 파일은 한 번만, 폴더 링크 안은 보지 않는다."""
    root = os.path.realpath(repo)
    files, links = {}, {}
    for mode, sha, path in entries:
        if mode == "160000":  # 서브모듈
            continue
        if mode == "120000":
            links[path] = _git(repo, "cat-file", "blob", sha).decode("utf-8", "replace")
        else:
            files[path] = sha
    found = {_resolve(root, path, links) for path in list(files) + list(links) if _matches(path, globs)}
    out = {}
    for path in found & set(files):
        size = _git(repo, "cat-file", "-s", files[path]).strip()
        if size.isdigit():
            out[path] = int(size)
    return out


def head_sizes(repo, globs):
    entries = []
    for rec in _git(repo, "ls-tree", "-r", "-z", "HEAD").split(b"\0"):
        meta, _, path = rec.decode("utf-8", "replace").partition("\t")
        parts = meta.split()
        if path and len(parts) == 3:
            entries.append((parts[0], parts[2], path))
    return _tree_sizes(repo, globs, entries)


def index_sizes(repo, globs):
    """이번에 커밋될 내용(인덱스)의 {경로: 바이트}."""
    entries = []
    for rec in _git(repo, "ls-files", "-s", "-z").split(b"\0"):
        meta, _, path = rec.decode("utf-8", "replace").partition("\t")
        parts = meta.split()
        if path and len(parts) == 3:
            entries.append((parts[0], parts[1], path))
    return _tree_sizes(repo, globs, entries)


def first_call_tokens():
    """claude -p "ok" 한 번의 입력 토큰 합(input + cache_creation + cache_read). 못 재면 None."""
    exe = shutil.which("claude")
    if not exe:
        return None
    try:
        proc = subprocess.run([exe, "-p", "ok", "--output-format", "json"], capture_output=True, text=True, timeout=180)
        usage = json.loads(proc.stdout)["usage"]
        return sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def evaluate(cfg, measured):
    """→ [{key,label,value,ceiling,status}]  상태: over / under(래칫으로 내릴 수 있음) / equal / unmeasured.
    첫 호출 토큰은 측정 잡음(first_call_noise_pct) 안이면 초과로 보지 않는다."""
    noise = float(cfg.get("first_call_noise_pct", 0))
    rows = []
    for key, ceil in cfg["ceilings"].items():
        value = measured.get(key)
        slack = ceil * noise / 100.0 if key == K_FIRST else 0
        status = ("unmeasured" if value is None else "over" if value > ceil + slack
                  else "under" if value < ceil else "equal")
        rows.append({"key": key, "label": label(key), "value": value, "ceiling": ceil, "status": status})
    return rows


def ratchet(cfg, rows):
    """측정이 상한보다 낮은 항목만 그 값으로 내린다. 0 이하·측정 실패는 무시. 바뀐 [(키, 이전, 새 값)]."""
    changed = []
    for r in rows:
        v = r["value"]
        if v is None or v <= 0 or v >= r["ceiling"]:
            continue
        cfg["ceilings"][r["key"]] = int(v)
        changed.append((r["key"], r["ceiling"], int(v)))
    return changed


def check_staged(repo, cfg):
    """커밋 게이트: 위반 메시지 목록(비면 통과)."""
    globs = cfg["files"]
    ceil = cfg["ceilings"].get(K_FILES)
    if ceil is None:
        return []
    idx, head = index_sizes(repo, globs), head_sizes(repo, globs)
    t_idx, t_head = sum(idx.values()), sum(head.values())
    if t_idx > ceil and t_idx > t_head:
        grew = sorted(((idx[p] - head.get(p, 0), p) for p in idx if idx[p] > head.get(p, 0)), reverse=True)[:3]
        message = L("always-loaded files total %s B, over the ceiling of %s B; last commit was %s B (+%s B). "
                    "Grew: %s. Trim as much elsewhere in this commit, or do not add the rule.",
                    "상시 로딩 파일 합계 %s B 가 상한 %s B 를 넘고 마지막 커밋(%s B)보다 %s B 늘었습니다(늘어난 파일: %s). "
                    "같은 커밋에서 다른 곳을 그만큼 줄이거나 규칙을 더하지 마세요.")
        return [message % (
                    format(t_idx, ","), format(ceil, ","), format(t_head, ","), format(t_idx - t_head, ","),
                    ", ".join("%s +%s" % (p, format(d, ",")) for d, p in grew))]
    return []


def format_rows(rows):
    return "\n".join(L("%-26s %s / ceiling %s -> %s", "%-26s %s / 상한 %s -> %s") % (
        r["label"], "-" if r["value"] is None else format(int(r["value"]), ","), format(int(r["ceiling"]), ","),
        status_label(r["status"])) for r in rows)


def main(argv=None, out=None, first_call_fn=first_call_tokens):
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=L("Size ceiling for the files Claude Code loads every session: block commits that grow past it, lower it as they shrink.",
                                                   "토큰 상한 래칫: 매 세션 읽히는 파일의 크기를 상한으로 고정하고, 늘리는 커밋은 막고, 줄어든 만큼 상한을 내린다."))
    ap.add_argument("--repo", default=".", help=L("repository folder (default: current folder)", "저장소 폴더(기본 현재 폴더)"))
    ap.add_argument("--config", help=L("config file (default: <repo>/%s)", "설정 파일(기본 <repo>/%s)") % CONFIG_NAME)
    ap.add_argument("--staged", action="store_true", help=L("commit gate for pre-commit", "커밋 게이트"))
    ap.add_argument("--ratchet", action="store_true", help=L("lower ceilings that are now too generous", "낮출 수 있는 상한을 내린다"))
    ap.add_argument("--first-call", action="store_true", help=L("also measure first-call tokens (one claude -p call)", "첫 호출 토큰도 잰다(claude -p 1회)"))
    ap.add_argument("--init", action="store_true", help=L("create the config file from current sizes", "현재 값으로 설정 파일 생성"))
    args = ap.parse_args(argv)
    repo = os.path.abspath(args.repo)
    path = args.config or os.path.join(repo, CONFIG_NAME)

    if args.init:
        if os.path.exists(path):
            print(L("already exists: %s (not overwritten)", "이미 있습니다: %s (덮어쓰지 않음)") % path, file=out)
            return 2
        files = [g for g in DEFAULT_FILES if _expand(repo, g)] or ["CLAUDE.md"]
        total = sum(worktree_sizes(repo, files).values())
        if total <= 0:
            print(L("no always-loaded files found. Create %s and list them under \"files\".",
                    "상시 로딩 파일을 찾지 못했습니다. %s 의 files 를 직접 적어 만드세요.") % CONFIG_NAME, file=out)
            return 2
        ceilings = {K_FILES: total}
        if args.first_call:
            tokens = first_call_fn()
            if tokens:
                ceilings[K_FIRST] = tokens
        save_config(path, {"files": files, "ceilings": ceilings, "first_call_noise_pct": 3})
        print(L("created: %s (%s)", "만들었습니다: %s (%s)") % (path, ", ".join("%s=%s" % kv for kv in ceilings.items())), file=out)
        return 0

    try:
        cfg = load_config(path)
    except ConfigError as exc:
        print(L("error: %s", "오류: %s") % exc, file=out)
        return 2
    if args.staged:
        problems = check_staged(repo, cfg)
        for p in problems:
            print(L("token ceiling: ", "토큰 상한: ") + p, file=out)
        return 1 if problems else 0

    measured = {K_FILES: sum(worktree_sizes(repo, cfg["files"]).values()) or None}
    if args.first_call and K_FIRST in cfg["ceilings"]:
        measured[K_FIRST] = first_call_fn()
    rows = evaluate(cfg, measured)
    print(format_rows(rows), file=out)
    if args.ratchet:
        changed = ratchet(cfg, rows)
        if changed:
            save_config(path, cfg)
        for key, old, new in changed:
            print(L("ceiling lowered: %s %s -> %s", "상한 내림: %s %s -> %s") % (key, format(int(old), ","), format(new, ",")), file=out)
    return 1 if any(r["status"] == "over" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
