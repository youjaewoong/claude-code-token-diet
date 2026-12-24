#!/usr/bin/env python3
"""claude.ai 커넥터 ON/OFF 목록(connectors.json)을 settings.json 의 deniedMcpServers 로 동기화한다.

안 쓰는 커넥터는 새 세션 시작 때 도구 목록(지연 도구 이름)과 안내문이 컨텍스트에 실리는 만큼 토큰을 먹는다.
OFF 로 적어 두면 deniedMcpServers 에 넣어 아예 불러오지 않는다. 새 세션부터 적용된다.

사용:
  python3 tools/connector_toggle.py --config connectors.json               # 기본은 dry-run(바뀔 내용만 출력)
  python3 tools/connector_toggle.py --config connectors.json --apply       # settings.json 에 쓴다

connectors.json 꼴: {"connectors": {"claude.ai Gmail": "OFF", "claude.ai Slack": "ON"}}
  값은 "ON"/"OFF"(대소문자 무관) 또는 true/false. 이름은 /mcp 나 /context 에 보이는 서버 이름 그대로.
다른 키와, 이 파일에 이름이 없는 deniedMcpServers 항목은 그대로 둔다.
"""
import argparse
import json
import os
import sys

DEFAULT_SETTINGS = os.path.join("~", ".claude", "settings.json")


def L(en, ko):
    """English by default, Korean when TOKEN_DIET_LANG=ko."""
    return ko if os.environ.get("TOKEN_DIET_LANG") == "ko" else en


class ConfigError(Exception):
    pass


def parse_config(obj):
    """{"connectors": {이름: ON/OFF}} → {이름: bool}. 형식이 틀리면 ConfigError."""
    if not isinstance(obj, dict) or not isinstance(obj.get("connectors"), dict):
        raise ConfigError(L('a top-level "connectors" object is required', '최상위에 "connectors" 객체가 있어야 합니다'))
    states = {}
    for name, val in obj["connectors"].items():
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(L("empty connector name", "커넥터 이름이 비었습니다"))
        if isinstance(val, bool):
            states[name] = val
        elif isinstance(val, str) and val.strip().upper() in ("ON", "OFF"):
            states[name] = val.strip().upper() == "ON"
        else:
            raise ConfigError(L('the value of %r must be "ON"/"OFF" or true/false (got %r)',
                                '%r 의 값은 "ON"/"OFF" 또는 true/false 여야 합니다(받은 값: %r)') % (name, val))
    return states


def _entry_name(entry):
    return entry.get("serverName") if isinstance(entry, dict) else None


def compute(settings, states):
    """(새 settings, 새로 막는 이름, 풀리는 이름). settings 는 바꾸지 않고 복사본을 돌려준다."""
    existing = settings.get("deniedMcpServers")
    if existing is None:
        existing = []
    if not isinstance(existing, list):
        raise ConfigError(L("deniedMcpServers in settings is not a list", "settings 의 deniedMcpServers 가 목록이 아닙니다"))
    kept = [e for e in existing if _entry_name(e) not in states]  # 이 파일이 관리하지 않는 항목
    already = {_entry_name(e) for e in existing}
    managed = [{"serverName": n} for n, on in states.items() if not on]
    wanted_off = {n for n, on in states.items() if not on}
    added = sorted(wanted_off - already)
    removed = sorted(n for n in already if n in states and states[n])
    new = dict(settings)
    result = kept + managed
    if result or "deniedMcpServers" in settings:
        new["deniedMcpServers"] = result
    return new, added, removed


def load_json(path, missing_ok=False):
    try:
        with open(path, encoding="utf-8") as fp:
            return json.load(fp)
    except FileNotFoundError:
        if missing_ok:
            return {}
        raise ConfigError(L("file not found: %s", "파일이 없습니다: %s") % path)
    except ValueError as exc:
        raise ConfigError(L("cannot read JSON: %s (%s)", "JSON 을 읽지 못했습니다: %s (%s)") % (path, exc))


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = "%s.tmp%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(obj, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    os.replace(tmp, path)


def main(argv=None, out=None):
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description=L("Sync a connector ON/OFF list (connectors.json) into deniedMcpServers in settings.json.",
                                                   "claude.ai 커넥터 ON/OFF 목록(connectors.json)을 settings.json 의 deniedMcpServers 로 동기화한다."))
    ap.add_argument("--config", default="connectors.json", help=L("ON/OFF list file (default: ./connectors.json)", "ON/OFF 목록 파일(기본 ./connectors.json)"))
    ap.add_argument("--settings", default=DEFAULT_SETTINGS, help=L("target settings.json (default: %s)", "대상 settings.json(기본 %s)") % DEFAULT_SETTINGS)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help=L("print the changes without writing (default)", "쓰지 않고 바뀔 내용만 출력(기본)"))
    mode.add_argument("--apply", action="store_true", help=L("write to settings.json", "settings.json 에 실제로 쓴다"))
    args = ap.parse_args(argv)
    settings_path = os.path.expanduser(args.settings)
    try:
        states = parse_config(load_json(os.path.expanduser(args.config)))
        settings = load_json(settings_path, missing_ok=True)
        if not isinstance(settings, dict):
            raise ConfigError(L("settings top level is not an object: %s", "settings 최상위가 객체가 아닙니다: %s") % settings_path)
        new, added, removed = compute(settings, states)
    except ConfigError as exc:
        print(L("error: %s", "오류: %s") % exc, file=out)
        return 2
    for n in added:
        print(L("+ block: %s", "+ 막음: %s") % n, file=out)
    for n in removed:
        print(L("- unblock: %s", "- 풂: %s") % n, file=out)
    if new == settings:
        print(L("nothing to change (%s)", "바뀔 내용 없음 (%s)") % settings_path, file=out)
        return 0
    if not args.apply:
        print(L("dry-run: nothing written. Use --apply to write.", "dry-run: 쓰지 않았습니다. 적용하려면 --apply"), file=out)
        return 0
    write_json(settings_path, new)
    print(L("applied: %s (takes effect in new sessions)", "적용함: %s (새 세션부터 반영)") % settings_path, file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
