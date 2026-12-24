#!/usr/bin/env python3
"""내 Claude Code 환경 진단: 어디서 토큰을 줄일 수 있는지 한 번에 보여 준다. 읽기 전용, 아무 파일도 고치지 않는다.

하는 일
  1. `claude -p "/context"` 를 1회 실행해 범주별 토큰, MCP 서버별 도구 수·토큰, Memory files 파일별 크기를 읽는다.
  2. 최근 N일(기본 30일) 세션 기록 ~/.claude/projects/**/*.jsonl 에서 서버·skill·에이전트별 호출 수를 센다.
  3. 호출 0건인 항목을 「끄면 줄어드는 토큰」 큰 순서로 표 하나에 담고, 바로 할 일 3개를 고른다.
  4. CLAUDE.md 가 200줄을 넘으면 경고한다.

주의: 지연 로드(deferred) MCP 도구는 이름만 컨텍스트에 들어가므로, 표의 토큰은 도구 정의 크기 기준의 상한이고
실제 절감은 이보다 작을 수 있다. 줄인 뒤에는 같은 명령을 다시 돌려 합계를 견준다.

사용:
  python3 tools/diagnose.py                       # claude -p /context 를 실행
  python3 tools/diagnose.py --context-file ctx.txt --projects-dir ~/.claude/projects --days 30
  python3 tools/diagnose.py --json
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context_report as cr  # noqa: E402
import token_diet as td  # noqa: E402

CLAUDE_MD_MAX_LINES = 200
TABLE_LIMIT = 15


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


def kind_label(kind):
    return {"mcp_server": L("MCP server", "MCP 서버"), "agent": L("agent", "에이전트"), "skill": "skill"}[kind]


def count_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fp:
            return sum(1 for _ in fp)
    except OSError:
        return None


def claude_md_warnings(memory, extra_paths=()):
    """Memory files 와 추가 경로 중 이름이 CLAUDE.md 인 파일이 200줄을 넘으면 [(경로, 줄 수, 토큰|None)]"""
    seen, out = set(), []
    tokens_of = {path: tokens for _kind, path, tokens in memory}
    for path in [m[1] for m in memory] + list(extra_paths):
        if path in seen or os.path.basename(path) != "CLAUDE.md":
            continue
        seen.add(path)
        n = count_lines(path)
        if n is not None and n > CLAUDE_MD_MAX_LINES:
            out.append((path, n, tokens_of.get(path)))
    return out


def unused_rows(info, usage):
    """호출 0건 항목 → [{kind, name, tokens, detail}] 토큰 큰 순"""
    rows = []
    for server, (count, tokens) in info["servers"].items():
        if usage["mcp"].get(td.norm(server), 0) == 0:
            rows.append({"kind": "mcp_server", "name": server, "tokens": tokens,
                         "detail": L("tools: %d", "도구 %d개") % count})
    for name, tokens in info["agents"].items():
        if usage["agent"].get(name.lower(), 0) == 0:
            rows.append({"kind": "agent", "name": name, "tokens": tokens, "detail": ""})
    for name, tokens in info["skills"].items():
        if usage["skill"].get(name.lower(), 0) == 0:
            rows.append({"kind": "skill", "name": name, "tokens": tokens, "detail": ""})
    rows.sort(key=lambda r: (-r["tokens"], r["name"]))
    return rows


def pick_actions(rows, warnings, days, limit=3):
    """큰 절감 순서로 바로 할 일 문장 → [(토큰, 문장)]"""
    actions = []
    servers = [r for r in rows if r["kind"] == "mcp_server"]
    for r in servers[:3]:
        text = L("Turn off MCP server %s (0 calls in %d days, definitions about %s tokens): "
                 "set it OFF in connectors.json and run `python3 tools/connector_toggle.py --apply`",
                 "MCP 서버 %s 를 끈다(최근 %d일 호출 0건, 정의 약 %s 토큰): "
                 "connectors.json 에 OFF 로 적고 `python3 tools/connector_toggle.py --apply`")
        actions.append((r["tokens"], text % (r["name"], days, format(r["tokens"], ","))))
    for kind, how in (("agent", L("delete the definition files or merge similar ones", "정의 파일을 지우거나 비슷한 것끼리 합친다")),
                      ("skill", L("hide them with \"user-invocable-only\" under skillOverrides in settings",
                                  "settings 의 skillOverrides 에 \"user-invocable-only\" 로 숨긴다"))):
        group = [r for r in rows if r["kind"] == kind]
        if group:
            total = sum(r["tokens"] for r in group)
            names = ", ".join(r["name"] for r in group[:3]) + (L(", ...", " 외") if len(group) > 3 else "")
            text = L("Clean up unused %s entries: %d (%s), about %s tokens. To do it, %s",
                     "호출 0건 %s %d개(%s)를 정리한다(약 %s 토큰): %s")
            actions.append((total, text % (kind_label(kind), len(group), names, format(total, ","), how)))
    for path, lines, tokens in warnings:
        text = L("%s has %d lines (aim for %d or fewer): drop rules the model already follows and move the reasons "
                 "to a linked doc",
                 "%s 가 %d줄이다(권장 %d줄 이하): 모델이 이미 아는 규칙을 빼고 근거는 별도 문서로 옮긴다")
        actions.append((tokens or 0, text % (path, lines, CLAUDE_MD_MAX_LINES)))
    actions.sort(key=lambda a: -a[0])
    return actions[:limit]


def build_report(info, usage, days, extra_claude_md=()):
    rows = unused_rows(info, usage)
    warnings = claude_md_warnings(info["memory"], extra_claude_md)
    return {
        "total": info["total"],
        "categories": [{"name": n, "tokens": t} for n, t in info["categories"]],
        "servers": [{"name": s, "tools": c, "tokens": t, "calls": usage["mcp"].get(td.norm(s), 0)}
                    for s, (c, t) in sorted(info["servers"].items(), key=lambda kv: -kv[1][1])],
        "memory_files": [{"type": k, "path": p, "tokens": t} for k, p, t in info["memory"]],
        "days": days,
        "unused": rows,
        "unused_total_tokens": sum(r["tokens"] for r in rows),
        "claude_md_warnings": [{"path": p, "lines": n, "tokens": t} for p, n, t in warnings],
        "actions": [{"tokens": t, "text": s} for t, s in pick_actions(rows, warnings, days)],
    }


def render(report):
    out = []
    if report["total"] is not None:
        out.append(L("Current context total: %s tokens", "현재 컨텍스트 합계: %s 토큰") % format(report["total"], ","))
    out.append("")
    out.append(L("[Tokens by category]", "[범주별 토큰]"))
    for c in report["categories"]:
        out.append("  %-26s %s" % (c["name"], format(c["tokens"], ",")))
    if report["memory_files"]:
        out.append("")
        out.append(L("[Memory files, per file]", "[Memory files 파일별]"))
        for m in sorted(report["memory_files"], key=lambda m: -m["tokens"]):
            out.append(L("  %-8s %s tokens  %s", "  %-8s %s 토큰  %s") % (m["type"], format(m["tokens"], ","), m["path"]))
    out.append("")
    out.append(L("[0 calls in the last %d days, largest first]", "[최근 %d일 호출 0건: 끄면 줄어드는 토큰 큰 순서]") % report["days"])
    out.append(L("| Kind | Name | Detail | Tokens you could save |", "| 종류 | 이름 | 상세 | 줄일 수 있는 토큰 |"))
    out.append("|---|---|---|---:|")
    shown = report["unused"][:TABLE_LIMIT]
    for r in shown:
        out.append("| %s | %s | %s | %s |" % (kind_label(r["kind"]), r["name"], r["detail"], format(r["tokens"], ",")))
    if not shown:
        out.append(L("| (none) | | | 0 |", "| (없음) | | | 0 |"))
    rest = report["unused"][TABLE_LIMIT:]
    if rest:
        out.append(L("| %d more | | | %s |", "| 외 %d개 | | | %s |") % (len(rest), format(sum(r["tokens"] for r in rest), ",")))
    out.append(L("Unused total: about %s tokens (upper bound from definition sizes; deferred tools save less)",
                 "0건 항목 합계: 약 %s 토큰(정의 크기 기준 상한, 지연 로드 도구는 실제 절감이 더 작을 수 있음)")
               % format(report["unused_total_tokens"], ","))
    for w in report["claude_md_warnings"]:
        out.append("")
        out.append(L("Warning: %s has %d lines (more than %d).", "경고: %s 가 %d줄입니다(%d줄 초과).") % (w["path"], w["lines"], CLAUDE_MD_MAX_LINES))
    out.append("")
    out.append(L("[3 things to do first]", "[바로 할 일 3개]"))
    if report["actions"]:
        for i, a in enumerate(report["actions"], 1):
            out.append("%d. %s" % (i, a["text"]))
    else:
        out.append(L("1. No unused or oversized items right now. Try a longer window with --days.",
                     "1. 지금 호출 0건이거나 큰 항목이 없습니다. --days 를 늘려 다시 보세요."))
    return "\n".join(out) + "\n"


def main(argv=None, out=None):
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=L("Read-only diagnosis: unused MCP servers, skills and agents ranked by tokens.",
                                                   "내 Claude Code 환경 진단: 어디서 토큰을 줄일 수 있는지 한 번에 보여 준다. 읽기 전용."))
    ap.add_argument("--context-file", help=L("saved /context output (default: run claude -p /context)", "저장한 /context 출력(없으면 claude -p /context 실행)"))
    ap.add_argument("--projects-dir", default=td.default_projects_dir(), help=L("session log folder", "세션 기록 폴더"))
    ap.add_argument("--days", type=int, default=td.DEFAULT_DAYS, help=L("days of call history to count (default: %d)", "호출 기록을 볼 기간(기본 %d일)") % td.DEFAULT_DAYS)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    total, info = td.measure_total(args.context_file)
    if info is None or total is None:
        print(L("error: could not read /context (claude failed or the output format differs).",
                "오류: /context 를 읽지 못했습니다(claude 실행 실패이거나 출력 형식이 다름)."), file=out)
        return 2
    if not os.path.isdir(args.projects_dir):
        print(L("warning: no session log folder, so calls were not counted (%s). The table is empty.",
                "경고: 세션 기록 폴더가 없어 호출 수를 세지 못했습니다(%s). 표는 비어 있습니다.") % args.projects_dir, file=sys.stderr)
        usage = {"mcp": {}, "agent": {}, "skill": {}}
        info_for_unused = dict(info, servers={}, agents={}, skills={})
    else:
        usage = td.scan_usage(args.projects_dir, args.days)
        info_for_unused = info
        if not any(usage.values()):
            print(L("warning: no calls at all in the last %d days of session logs. Do not trust the unused list.",
                    "경고: 최근 %d일 세션 기록에서 호출이 하나도 보이지 않습니다. 0건 목록을 믿기 어렵습니다.") % args.days,
                  file=sys.stderr)
    report = build_report(info_for_unused, usage, args.days, [os.path.join(os.getcwd(), "CLAUDE.md")])
    report["servers"] = [{"name": s, "tools": c, "tokens": t, "calls": usage["mcp"].get(td.norm(s), 0)}
                         for s, (c, t) in sorted(info["servers"].items(), key=lambda kv: -kv[1][1])]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1), file=out)
    else:
        out.write(render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
