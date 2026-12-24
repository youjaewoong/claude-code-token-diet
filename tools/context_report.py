#!/usr/bin/env python3
"""`claude -p "/context"` 출력을 읽어 범주별 토큰과 MCP 서버별 도구 토큰 합계를 표로 낸다.

사용:
  python3 tools/context_report.py                      # claude -p "/context" 를 직접 실행
  claude -p "/context" > ctx.txt; python3 tools/context_report.py --input ctx.txt
  claude -p "/context" | python3 tools/context_report.py --input -

설정을 바꾸기 전후로 두 번 돌려 숫자를 비교하는 용도다. 출력은 마크다운 표.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

_NUM = re.compile(r"^([\d][\d,]*(?:\.\d+)?)\s*([kKmM]?)$")


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


def parse_tokens(text):
    """'624' → 624, '1.8k' → 1800, '1m' → 1000000. 못 읽으면 None."""
    m = _NUM.match(text.strip().lstrip("~<").strip())  # '~130', '< 20' 은 근삿값/상한이라 그 숫자로 본다
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    mult = {"": 1, "k": 1000, "m": 1000000}[m.group(2).lower()]
    return int(round(value * mult))


def _cells(line):
    parts = [c.strip() for c in line.strip().strip("|").split("|")]
    return parts


def _is_separator(cells):
    return all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c)


def parse_context(text):
    """→ {"total": int|None, "categories": [(이름, 토큰)], "servers": {서버: [도구 수, 토큰 합]},
         "agents": {이름: 토큰}, "skills": {이름: 토큰}, "memory": [(종류, 경로, 토큰)]}"""
    total, categories, servers, agents, skills, memory = None, [], {}, {}, {}, []
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            section = line.lstrip("#").strip().lower()
            continue
        m = re.match(r"\*\*Tokens:\*\*\s*([\d.,]+\s*[kKmM]?)", line)
        if m:
            total = parse_tokens(m.group(1))
            continue
        if not line.startswith("|"):
            continue
        cells = _cells(line)
        if _is_separator(cells) or len(cells) < 3:
            continue
        if section.startswith("estimated usage by category"):
            tokens = parse_tokens(cells[1])
            if tokens is not None:
                categories.append((cells[0], tokens))
        elif section == "mcp tools":
            tokens = parse_tokens(cells[2])
            if tokens is not None:
                entry = servers.setdefault(cells[1], [0, 0])
                entry[0] += 1
                entry[1] += tokens
        elif section == "memory files":
            tokens = parse_tokens(cells[2])
            if tokens is not None:
                memory.append((cells[0], cells[1], tokens))
        elif section in ("custom agents", "skills"):
            tokens = parse_tokens(cells[2])
            if tokens is not None:
                (agents if section == "custom agents" else skills)[cells[0]] = tokens
    return {"total": total, "categories": categories, "servers": servers, "agents": agents, "skills": skills,
            "memory": memory}


def fmt(n):
    return "{:,}".format(n)


def render(info):
    lines = []
    if info["total"] is not None:
        lines.append(L("Current context total: %s tokens", "현재 컨텍스트 합계: %s 토큰") % fmt(info["total"]))
        lines.append("")
    lines += [L("| Category | Tokens |", "| 범주 | 토큰 |"), "|---|---:|"]
    for name, tokens in info["categories"]:
        lines.append("| %s | %s |" % (name, fmt(tokens)))
    if not info["categories"]:
        lines.append(L("| (category table not found) | - |", "| (범주 표를 찾지 못함) | - |"))
    lines += ["", L("| MCP server | Tools | Tool tokens |", "| MCP 서버 | 도구 수 | 도구 토큰 합계 |"), "|---|---:|---:|"]
    ranked = sorted(info["servers"].items(), key=lambda kv: (-kv[1][1], kv[0]))
    for server, (count, tokens) in ranked:
        lines.append("| %s | %d | %s |" % (server, count, fmt(tokens)))
    if not ranked:
        lines.append(L("| (no MCP tools) | 0 | 0 |", "| (MCP 도구 없음) | 0 | 0 |"))
    else:
        lines.append(L("| Total | %d | %s |", "| 합계 | %d | %s |") % (
            sum(v[0] for v in info["servers"].values()), fmt(sum(v[1] for v in info["servers"].values()))))
    return "\n".join(lines) + "\n"


def run_claude():
    exe = shutil.which("claude")
    if not exe:
        raise SystemExit(L("claude executable not found. Pass a saved output with --input.",
                           "claude 실행 파일을 찾지 못했습니다. --input 으로 저장한 출력을 주세요."))
    proc = subprocess.run([exe, "-p", "/context"], capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise SystemExit(L("claude -p /context failed (exit code %d)", "claude -p /context 실패(종료 코드 %d)") % proc.returncode)
    return proc.stdout


def main(argv=None, stdout=None):
    ap = argparse.ArgumentParser(description=L("Turn `claude -p /context` output into tables of tokens per category and per MCP server.",
                                                   "`claude -p /context` 출력을 읽어 범주별 토큰과 MCP 서버별 도구 토큰 합계를 표로 낸다."))
    ap.add_argument("--input", help=L("saved /context output, - for stdin (default: run claude)", "저장한 /context 출력 파일, - 면 표준입력(생략하면 claude 를 직접 실행)"))
    args = ap.parse_args(argv)
    stdout = stdout or sys.stdout
    if args.input == "-":
        text = sys.stdin.read()
    elif args.input:
        with open(args.input, encoding="utf-8") as fp:
            text = fp.read()
    else:
        text = run_claude()
    stdout.write(render(parse_context(text)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
