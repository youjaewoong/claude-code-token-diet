#!/usr/bin/env python3
"""매일 재고, 회귀 허용 오차를 두고, 최대 N번 시도해서 줄이는 토큰 다이어트 회차.

한 회차가 하는 일
  1. 측정: `claude -p "/context"` 의 합계(`Tokens:` 줄)와 범주별 토큰을 읽는다.
  2. 기록: 히스토리 파일(JSON Lines)에 한 줄 추가한다. 기본 ~/.cache/claude-code-token-diet/history.jsonl
  3. 판정: 직전 기록보다 합계가 (허용 오차)를 넘게 늘었으면 회귀(종료 1), 아니면 정상. 기록이 없으면 첫 기록.
  4. 후보: 합계에 드는 큰 범주 상위 3개와, 최근 N일 호출이 0건인 MCP 서버(세션 기록을 직접 센다).
  5. --apply: 호출 0건 커넥터를 connectors.json 에서 OFF 로 바꾸고 → settings.json 에 반영 → 다시 재서
     합계가 줄었을 때만 남기고, 아니면 그 항목만 되돌린다. 최대 --max-rounds 번 시도하고 멈춘다.

안전
  - --apply 가 없으면 아무 파일도 고치지 않는다(히스토리 기록만, 그것도 --no-record 로 끈다).
  - --apply 는 connectors.json 에 이미 적힌 커넥터를 ON -> OFF 로만 바꾼다. 지침 본문·에이전트 정의는 후보만 보고한다.
  - 측정이 안 줄었거나 재지 못했으면 그 항목은 원래 파일 내용으로 되돌린다.

사용:
  python3 tools/token_diet.py                                   # 재고 기록하고 판정·후보 출력
  python3 tools/token_diet.py --context-file ctx.txt --no-record # 저장한 /context 출력으로 시험
  python3 tools/token_diet.py --apply --config connectors.json   # 호출 0건 커넥터를 하나씩 끄며 재측정
cron/launchd 로 하루 한 번 돌리면 새 지침·MCP·에이전트가 늘어 조용히 다시 커지는 것(회귀)을 잡는다.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import connector_toggle as ct  # noqa: E402
import context_report as cr  # noqa: E402

DEFAULT_TOLERANCE = 300
DEFAULT_MAX_ROUNDS = 5
DEFAULT_DAYS = 30
NOT_CANDIDATE = ("free space", "autocompact buffer")


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


def verdict_label(verdict):
    return {"first": L("first record", "첫 기록"), "ok": L("ok", "정상"), "regression": L("regression", "회귀")}[verdict]


def norm(name):
    """서버·커넥터 이름 비교용: 'claude.ai Slack' 과 'claude_ai_Slack' 을 같게 만든다."""
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()


def default_history():
    return os.path.join(os.path.expanduser("~"), ".cache", "claude-code-token-diet", "history.jsonl")


def default_projects_dir():
    return os.path.join(os.path.expanduser("~"), ".claude", "projects")


def read_history(path):
    """기록 목록(오래된 순). 깨진 줄은 건너뛴다."""
    out = []
    try:
        with open(path, encoding="utf-8") as fp:
            for line in fp:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and isinstance(rec.get("total"), int):
                    out.append(rec)
    except OSError:
        pass
    return out


def append_history(path, record):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def judge(total, prev_total, tolerance):
    """('first'|'ok'|'regression', 변화량 또는 None)"""
    if prev_total is None:
        return "first", None
    delta = total - prev_total
    return ("regression" if delta > tolerance else "ok"), delta


_CMD = re.compile(r"<command-name>/?([^<\s]+)</command-name>")


def scan_usage(projects_dir, days, now=None):
    """최근 days 일 세션 기록(*.jsonl)에서 사용 횟수를 센다.
    → {"mcp": {정규화한 서버: n}, "agent": {에이전트 이름: n}, "skill": {skill 이름: n}}
    줄에 timestamp 가 있으면 그 시각으로, 없으면 파일 수정 시각으로 기간을 판정한다.
    skill 은 Skill 도구 호출과 `/이름` 직접 호출을 모두 센다. 플러그인 skill(`플러그인:이름`)은 두 꼴을 다 기록한다."""
    now = now if now is not None else time.time()
    cutoff = now - days * 86400
    start_iso = datetime.datetime.fromtimestamp(cutoff, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    res = {"mcp": {}, "agent": {}, "skill": {}}
    for root, _dirs, files in os.walk(projects_dir):
        for fname in files:
            if not fname.endswith(".jsonl"):
                continue
            path = os.path.join(root, fname)
            try:
                if os.path.getmtime(path) < cutoff:
                    continue
                with open(path, encoding="utf-8", errors="replace") as fp:
                    for line in fp:
                        _scan_line(line, start_iso, res)
            except OSError:
                continue
    return res


def _bump(bucket, key):
    bucket[key] = bucket.get(key, 0) + 1


def _scan_line(line, start_iso, res):
    if "<command-name>" in line:
        for name in _CMD.findall(line):
            _bump(res["skill"], name.lower())
            _bump(res["skill"], name.lower().split(":")[-1])
        return
    if '"tool_use"' not in line:
        return
    try:
        obj = json.loads(line)
    except ValueError:
        return
    if not isinstance(obj, dict):
        return
    ts = obj.get("timestamp")
    if isinstance(ts, str) and ts < start_iso:
        return  # 기간 밖 호출(파일은 최근에 수정됐어도)
    content = (obj.get("message") or {}).get("content")
    for item in content if isinstance(content, list) else []:
        if not isinstance(item, dict) or item.get("type") != "tool_use":
            continue
        tool, inp = str(item.get("name", "")), item.get("input") or {}
        m = re.match(r"mcp__(.+?)__", tool)
        if m:
            _bump(res["mcp"], norm(m.group(1)))
        elif tool in ("Agent", "Task") and isinstance(inp, dict) and inp.get("subagent_type"):
            _bump(res["agent"], str(inp["subagent_type"]).lower())
        elif tool == "Skill" and isinstance(inp, dict) and inp.get("skill"):
            name = str(inp["skill"]).lower()
            _bump(res["skill"], name)
            _bump(res["skill"], name.split(":")[-1])


def candidates(info, usage):
    """→ {"categories": [(이름, 토큰)] 상위 3, "unused_servers": [(서버, 도구 수, 토큰)],
          "unused_agents": [(이름, 토큰)], "unused_skills": [(이름, 토큰)]}  호출 0건만, 토큰 큰 순.
    에이전트·skill 은 후보만 보고한다(자동으로 끄지 않는다)."""
    cats = [(n, t) for n, t in info["categories"]
            if n.lower() not in NOT_CANDIDATE and "(deferred)" not in n.lower() and t > 0]
    cats.sort(key=lambda x: -x[1])
    unused = [(s, c, t) for s, (c, t) in info["servers"].items() if usage["mcp"].get(norm(s), 0) == 0]
    unused.sort(key=lambda x: -x[2])
    agents = sorted(((n, t) for n, t in info.get("agents", {}).items() if usage["agent"].get(n.lower(), 0) == 0),
                    key=lambda x: -x[1])
    skills = sorted(((n, t) for n, t in info.get("skills", {}).items() if usage["skill"].get(n.lower(), 0) == 0),
                    key=lambda x: -x[1])
    return {"categories": cats[:3], "unused_servers": unused, "unused_agents": agents, "unused_skills": skills}


def prune_connectors(names, config_path, settings_path, measure, baseline, max_rounds):
    """호출 0건 커넥터를 하나씩 OFF 로 바꿔 다시 재고, 합계가 줄었을 때만 남긴다.
    names: 정규화 이름 목록. config 에 없는 이름은 건드리지 않는다.
    → {"kept": [(이름, 전, 후)], "reverted": [(이름, 전, 후|None)], "skipped": [이름]}  (config·settings 는 마지막 정상 상태)"""
    result = {"kept": [], "reverted": [], "skipped": []}
    if baseline is None:
        result["skipped"] = list(names)
        return result
    tried = 0
    for key in names:
        cfg = ct.load_json(config_path)
        states = ct.parse_config(cfg)
        target = next((n for n, on in states.items() if norm(n) == key and on), None)
        if target is None:
            result["skipped"].append(key)
            continue
        if tried >= max_rounds:
            result["skipped"].append(target)
            continue
        tried += 1
        old_cfg_text, old_settings_text = _read_text(config_path), _read_text(settings_path)
        cfg["connectors"][target] = "OFF"
        ct.write_json(config_path, cfg)
        settings = ct.load_json(settings_path, missing_ok=True)
        new_settings, _, _ = ct.compute(settings, ct.parse_config(cfg))
        ct.write_json(settings_path, new_settings)
        after = measure()
        if after is not None and after < baseline:
            result["kept"].append((target, baseline, after))
            baseline = after
        else:
            _restore(config_path, old_cfg_text)
            _restore(settings_path, old_settings_text)
            result["reverted"].append((target, baseline, after))
    return result


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as fp:
            return fp.read()
    except OSError:
        return None


def _restore(path, text):
    if text is None:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fp:
        fp.write(text)
    os.replace(tmp, path)


def measure_total(context_file=None):
    """합계 토큰. 못 재면 None."""
    try:
        if context_file:
            with open(context_file, encoding="utf-8") as fp:
                text = fp.read()
        else:
            text = cr.run_claude()
    except (OSError, SystemExit):
        return None, None
    info = cr.parse_context(text)
    return info["total"], info


def render(total, prev_total, tolerance, verdict, delta, cands, usage_days, pruned):
    lines = [L("Total %s tokens", "합계 %s 토큰") % format(total, ",")]
    if prev_total is not None:
        lines[0] += L(" (previous %s, change %+d, tolerance %d)", " (직전 %s, 변화 %+d, 허용 오차 %d)") % (format(prev_total, ","), delta, tolerance)
    lines[0] += " -> " + verdict_label(verdict)
    lines.append("")
    none = L("(none)", "(없음)")
    lines.append(L("Candidates: largest categories", "줄일 후보: 큰 범주"))
    for n, t in cands["categories"] or [(none, 0)]:
        lines.append("  %s %s" % (n, format(t, ",")))
    lines.append(L("Candidates: MCP servers with 0 calls in %d days", "줄일 후보: 최근 %d일 호출 0건 MCP 서버") % usage_days)
    for s, c, t in cands["unused_servers"][:10] or [(none, 0, 0)]:
        lines.append(L("  %s (tools %d, %s tokens)", "  %s (도구 %d, %s 토큰)") % (s, c, format(t, ",")))
    if len(cands["unused_servers"]) > 10:
        lines.append(L("  ... %d more (--json shows all)", "  ... 외 %d개(--json 으로 전체)") % (len(cands["unused_servers"]) - 10))
    for label, key in ((L("agents", "에이전트"), "unused_agents"), (L("skills", "skill"), "unused_skills")):
        items = cands[key][:5]
        lines.append(L("Candidates: %s with 0 calls in %d days (report only, top 5)",
                       "줄일 후보: %s, 최근 %d일 호출 0건(보고만, 상위 5개)") % (label, usage_days))
        for n, t in items or [(none, 0)]:
            lines.append(L("  %s (%s tokens)", "  %s (%s 토큰)") % (n, format(t, ",")))
    if pruned is not None:
        lines.append(L("--apply results", "--apply 결과"))
        for n, b, a in pruned["kept"]:
            lines.append(L("  kept: %s %s -> %s", "  남김: %s %s -> %s") % (n, format(b, ","), format(a, ",")))
        for n, b, a in pruned["reverted"]:
            after = L("measurement failed", "측정 실패") if a is None else format(a, ",")
            lines.append(L("  reverted: %s (%s -> %s)", "  되돌림: %s (%s -> %s)") % (n, format(b, ","), after))
        for n in pruned["skipped"]:
            lines.append(L("  skipped: %s (not in connectors.json, already OFF, or round limit)",
                           "  건너뜀: %s (connectors.json 에 없음·이미 OFF·시도 한도)") % n)
    return "\n".join(lines) + "\n"


def main(argv=None, out=None, measure_fn=None):
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=L("Measure /context, record it, flag regressions and list what to prune. Changes nothing without --apply.",
                                                   "매일 재고, 회귀 허용 오차를 두고, 최대 N번 시도해서 줄이는 토큰 다이어트 회차."))
    ap.add_argument("--context-file", help=L("saved /context output (default: run claude -p /context)", "저장한 /context 출력(없으면 claude -p /context 실행)"))
    ap.add_argument("--history", default=default_history())
    ap.add_argument("--no-record", action="store_true", help=L("do not write to the history file", "히스토리에 쓰지 않음"))
    ap.add_argument("--tolerance", type=int, default=DEFAULT_TOLERANCE, help=L("token growth not treated as a regression (default: %d)", "회귀로 보지 않을 증가 토큰(기본 %d)") % DEFAULT_TOLERANCE)
    ap.add_argument("--max-rounds", type=int, default=DEFAULT_MAX_ROUNDS, help=L("maximum --apply attempts (default: %d)", "--apply 시도 상한(기본 %d)") % DEFAULT_MAX_ROUNDS)
    ap.add_argument("--usage-days", type=int, default=DEFAULT_DAYS, help=L("days of call history to count (default: %d)", "호출 기록을 볼 기간(기본 %d일)") % DEFAULT_DAYS)
    ap.add_argument("--projects-dir", default=default_projects_dir(), help=L("session log folder", "세션 기록 폴더"))
    ap.add_argument("--apply", action="store_true", help=L("turn off zero-call connectors and re-measure", "호출 0건 커넥터를 끄고 재측정"))
    ap.add_argument("--config", default="connectors.json")
    ap.add_argument("--settings", default=ct.DEFAULT_SETTINGS)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    total, info = measure_total(args.context_file)
    if total is None:
        print(L("error: could not read the /context total (claude failed or the output format differs).",
                "오류: /context 합계를 읽지 못했습니다(claude 실행 실패이거나 출력 형식이 다름)."), file=out)
        return 2
    history = read_history(args.history)
    prev = history[-1]["total"] if history else None
    verdict, delta = judge(total, prev, args.tolerance)
    usage = scan_usage(args.projects_dir, args.usage_days)
    cands = candidates(info, usage)
    if not args.no_record:
        append_history(args.history, {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "total": total,
                                      "categories": dict(info["categories"])})

    pruned = None
    if args.apply:
        if not os.path.isdir(args.projects_dir) or not any(usage.values()):
            print(L("error: refusing --apply because the session logs show no calls at all (check %s). "
                    "Zero-call results cannot be trusted.",
                    "오류: 세션 기록에서 호출이 하나도 보이지 않아 --apply 를 거부합니다"
                    "(기록 폴더 %s 확인). 호출 0건 판정을 믿을 수 없습니다.") % args.projects_dir, file=out)
            return 2
        settings_path = os.path.expanduser(args.settings)
        measure = measure_fn or (lambda: measure_total(args.context_file)[0])
        names = [norm(s) for s, _c, _t in cands["unused_servers"]]
        try:
            pruned = prune_connectors(names, os.path.expanduser(args.config), settings_path, measure, total, args.max_rounds)
        except ct.ConfigError as exc:
            print(L("error: %s", "오류: %s") % exc, file=out)
            return 2
    if args.json:
        print(json.dumps({"total": total, "previous": prev, "verdict": verdict, "delta": delta,
                          "candidates": cands,
                          "applied": pruned}, ensure_ascii=False, indent=1), file=out)
    else:
        out.write(render(total, prev, args.tolerance, verdict, delta, cands, args.usage_days, pruned))
    return 1 if verdict == "regression" else 0


if __name__ == "__main__":
    sys.exit(main())
