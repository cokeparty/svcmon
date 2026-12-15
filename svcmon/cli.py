"""svcmon 명령줄. serve 외의 명령은 실행 중인 serve의 API(127.0.0.1)를 부른다."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import paths

EXIT = {"ok": 0, "warn": 1, "fail": 2}
STATE_TEXT = {"ok": "정상", "warn": "경고", "fail": "장애", "unknown": "알 수 없음", "nocred": "자격 증명 없음",
              "hostkey_changed": "호스트 키 변경", "external": "외부 점검", "auth_blocked": "인증 차단"}


class CliError(Exception):
    pass


def _port() -> int:
    """SVCMON_PORT → svcmon.ini [web] port → 8700."""
    if os.environ.get("SVCMON_PORT"):
        return int(os.environ["SVCMON_PORT"])
    import configparser
    ini = paths.app_dir() / "svcmon.ini"
    if ini.is_file():
        cp = configparser.ConfigParser()
        cp.read(ini, encoding="utf-8")
        return cp.getint("web", "port", fallback=8700)
    return 8700


def api(method: str, path: str, body=None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else (b"{}" if method == "POST" else None)
    req = urllib.request.Request(f"http://127.0.0.1:{_port()}{path}", data=data, method=method,
                                 headers={"X-Svcmon": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error", str(e))
        except ValueError:
            msg = str(e)
        raise CliError(f"{e.code}: {msg}") from e


def _out(data, as_json: bool, human) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        human(data)


def _summary_exit(summary: dict) -> int:
    if summary.get("fail"):
        return 2
    return 1 if summary.get("warn") else 0


def cmd_status(a) -> int:
    data = api("POST", "/api/status/run") if a.now else api("GET", "/api/status")
    hosts = {k: v for k, v in data["hosts"].items()
             if (not a.group or v.get("group") == a.group) and (not a.host or k == a.host)}
    services = {k: v for k, v in data["services"].items() if v.get("host") in hosts}
    if a.failed:
        hosts = {k: v for k, v in hosts.items() if v.get("overall", v.get("status")) != "ok"}
        services = {k: v for k, v in services.items() if v["status"] != "ok"}
    shown = {**data, "hosts": hosts, "services": services}

    def human(d):
        s = d["summary"]
        print(f"서버 {sum(s.values())}대: 장애 {s['fail']}, 경고 {s['warn']}, 알 수 없음 {s['unknown']}, 정상 {s['ok']}")
        for name, h in sorted(d["hosts"].items()):
            if h["status"] not in ("ok", "external"):
                print(f"  [{STATE_TEXT.get(h['status'], h['status'])}] {name}  {', '.join(h.get('reasons', []))}")
        for sid, v in sorted(d["services"].items()):
            print(f"  [{STATE_TEXT.get(v['status'], v['status'])}] {v['host']} / {sid}  {', '.join(v.get('reasons', []))}")

    _out(shown, a.json, human)
    return _summary_exit(data["summary"])


def cmd_links(a) -> int:
    data = api("POST", "/api/links/run") if a.now else api("GET", "/api/links")
    states = [e["state"] for e in data["edges"]]

    def human(d):
        order = {"broken": 0, "undeclared": 1, "unknown": 2, "idle": 3, "ok": 4}
        names = {"broken": "끊김", "undeclared": "미등록", "unknown": "확인 불가", "idle": "유휴", "ok": "정상"}
        for e in sorted(d["edges"], key=lambda e: (order.get(e["state"], 9), e["src"])):
            print(f"  [{names.get(e['state'], e['state'])}] {e['src']} → {e['dst']}  {e.get('reason', '')}")
        for s in d["suggestions"]:
            print(f"  [제안] {s['src']} → {s['target']}  ({s['from_file']})")

    _out(data, a.json, human)
    return 2 if "broken" in states else 1 if "undeclared" in states else 0


def cmd_diagnose(a) -> int:
    d = api("POST", "/api/diagnose", {"domain": a.domain})
    mark = {"ok": "✓", "warn": "⚠", "fail": "✕", "skip": "–"}

    def human(d):
        for s in d["steps"]:
            print(f"  {mark.get(s['status'], '?')} {s['node']:<20} {s['summary']}")
            for e in s["evidence"]:
                print(f"        {e}")
        c = d["cause"]
        print(f"→ 원인 후보: {c['node']} — {c['summary']}" if c else "→ 끊긴 구간을 찾지 못했습니다")

    _out(d, a.json, human)
    if d["cause"]:
        return 2
    return 1 if any(s["status"] in ("warn", "skip") for s in d["steps"]) else 0


def _print_results(results: dict) -> None:
    for host, r in results.items():
        head = "성공" if r.get("ok") and r.get("exit") == 0 else f"실패({r.get('error') or 'exit ' + str(r.get('exit'))})"
        print(f"== {host}: {head}")
        if r.get("out"):
            print(r["out"].rstrip())


def cmd_run(a) -> int:
    text = Path(a.file).read_text(encoding="utf-8")
    targets = [t.strip() for t in a.targets.split(",") if t.strip()]
    r = api("POST", "/api/requests", {"script": text, "targets": targets, "sudo": a.sudo, "actor": "cli"})

    def human(d):
        if d["status"] == "pending":
            print(f"승인 대기 #{d['id']}: 대시보드의 '승인 대기' 화면에서 사람이 승인해야 실행됩니다. "
                  f"결과는 'svcmon result {d['id']} --wait'로 받으세요.")
        else:
            _print_results(d.get("results", {}))

    _out(r, a.json, human)
    return 1 if r["status"] == "pending" else 0


def cmd_result(a) -> int:
    deadline = time.monotonic() + 600
    while True:
        r = api("GET", f"/api/requests/{a.id}")
        if not a.wait or r["status"] != "pending" or time.monotonic() > deadline:
            break
        time.sleep(2)

    def human(d):
        print(f"요청 #{d['id']}: {d['status']}")
        if d.get("result"):
            _print_results(d["result"])

    _out(r, a.json, human)
    return {"done": 0, "pending": 1}.get(r["status"], 2)


def cmd_act(a) -> int:
    r = api("POST", "/api/act", {"action": a.action, "service": a.service, "actor": "cli"})

    def human(d):
        det = d["detail"]
        if d["status"] == "pending":
            print(f"승인 대기 #{det['request_id']}: {det['reason']}. 대시보드에서 승인하세요.")
        elif d["status"] == "done":
            print("조치 결과: " + (", ".join(f"PID {p} {h}" for p, h in det.get("killed", [])) or "기록 없음"))
        elif d["status"] == "error":
            print(f"조치 실패: {det.get('error')}")
        else:
            print(f"조치 안 함: {det}")

    _out(r, a.json, human)
    return {"done": 0, "noop": 0, "pending": 1}.get(r["status"], 2)


def cmd_discover(a) -> int:
    hosts = [h.strip() for h in a.hosts.split(",")] if a.hosts else None
    r = api("POST", "/api/discover", {"hosts": hosts, "pfiles": a.pfiles})

    def human(d):
        print(f"서비스 {len(d['drafts'])}개를 찾았습니다. 자산에 없는 것 {len(d['unregistered'])}개는 drafts/discovered.json에 썼습니다.")
        for s in d["unregistered"]:
            print(f"  [자산에 없음] {s['host']} {s['type']} {s.get('home') or ''} 포트 {s.get('ports')}")

    _out(r, a.json, human)
    return 1 if r["unregistered"] else 0


def _store(a):
    from .db import resolve_url
    from .store import Store
    return Store(resolve_url(paths.app_dir(), paths.app_dir() / "data", getattr(a, "demo", False)))


def cmd_assets(a) -> int:
    from . import assets
    st = _store(a)
    if a.action == "export":
        text = json.dumps(assets.export(st), ensure_ascii=False, indent=2)
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"자산을 {a.out}에 썼습니다.")
        else:
            print(text)
        return 0
    if not a.file:
        raise CliError("가져올 파일(.json 또는 .yaml)이 필요합니다")
    try:
        payload = assets.read_file(Path(a.file))
    except (OSError, ValueError) as e:
        raise CliError(f"파일을 읽을 수 없습니다: {e}")
    r = assets.apply(st, payload, dry_run=a.dry_run)

    def human(x):
        if x["errors"]:
            print("반영하지 않았습니다. 오류:")
            print("\n".join(f"  {e}" for e in x["errors"]))
        else:
            print(f"{'(시험) ' if a.dry_run else ''}추가 {x['added']}, 수정 {x['updated']}, 삭제 {x['deleted']}")

    _out(r, a.json, human)
    return 2 if r["errors"] else 0


def cmd_validate(a) -> int:
    from . import assets
    errs = assets.load(_store(a))[1]
    if a.json:
        print(json.dumps({"errors": errs}, ensure_ascii=False, indent=2))
    elif errs:
        print("\n".join(errs))
    else:
        print("자산 이상 없음")
    return 2 if errs else 0


def cmd_secret(a) -> int:
    if a.action == "check":
        d = api("GET", "/api/credentials")
        if a.json:
            print(json.dumps({"missing_names": d["missing_names"]}, ensure_ascii=False))
        elif d["missing_names"]:
            print("값이 없는 자격 증명: " + ", ".join(d["missing_names"]))
        else:
            print("인벤토리가 쓰는 자격 증명이 모두 있습니다.")
        return 1 if d["missing_names"] else 0
    if not a.file:
        raise CliError("CSV 파일 경로가 필요합니다")
    n = 0
    with open(a.file, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            key = Path(row["key_file"].strip()).read_text(encoding="utf-8") if (row.get("key_file") or "").strip() else None
            api("POST", "/api/credentials", {"name": name, "user": (row.get("user") or "").strip(),
                                              "password": row.get("password") or "", "key_text": key or "",
                                              "key_pass": row.get("key_pass") or ""})
            n += 1
    print(f"자격 증명 {n}개를 넣었습니다. 원본 CSV에는 비밀번호가 그대로 있으니 지우세요: {a.file}")
    return 0


def cmd_serve(a) -> int:
    import threading
    import webbrowser
    port = a.port or _port()
    url = f"http://127.0.0.1:{port}/"
    os.environ["SVCMON_PORT"] = str(port)
    try:  # 이미 떠 있으면 브라우저만 연다(exe를 두 번 눌러도 안전)
        api("GET", "/api/state")
        if not a.no_browser:
            webbrowser.open(url)
        print(f"svcmon이 이미 실행 중입니다: {url}")
        return 0
    except (OSError, CliError):
        pass
    from .web import App, serve
    app = App(paths.app_dir(), demo=a.demo, port=port)
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    serve(app, port=port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="svcmon", description="에이전트 없이 SSH로 서버·미들웨어 점검")
    p.add_argument("--demo", action="store_true", help="명령 없이 실행할 때: 데모로 시작")
    p.add_argument("--no-browser", action="store_true", help="명령 없이 실행할 때: 브라우저를 열지 않음")
    p.add_argument("--port", type=int, default=None)
    p.set_defaults(fn=cmd_serve)  # 명령 없이 실행(exe 더블클릭) = serve + 브라우저
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("serve", help="웹 대시보드와 5분 점검 실행")
    s.add_argument("--demo", action="store_true")
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--port", type=int, default=None)
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("status", help="현황")
    s.add_argument("--now", action="store_true", help="지금 점검하고 결과 출력")
    s.add_argument("--group")
    s.add_argument("--host")
    s.add_argument("--failed", action="store_true", help="경고·장애만")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("links", help="연결 점검(WEB→WAS→DB)")
    s.add_argument("--now", action="store_true", help="지금 연결 점검을 실행")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_links)

    s = sub.add_parser("diagnose", help="도메인 접속 장애 구간 진단")
    s.add_argument("domain")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_diagnose)

    s = sub.add_parser("run", help="스크립트 실행 요청(checks/와 승인된 스크립트는 바로, 그 외는 승인 대기)")
    s.add_argument("file")
    s.add_argument("--targets", required=True, help="서버 이름, 쉼표 구분")
    s.add_argument("--sudo", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("result", help="실행 요청 결과")
    s.add_argument("id", type=int)
    s.add_argument("--wait", action="store_true", help="승인·실행될 때까지 최대 10분 기다림")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_result)

    s = sub.add_parser("act", help="정해진 조치 실행(예: dedupe-tomcat)")
    s.add_argument("action")
    s.add_argument("service")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_act)

    s = sub.add_parser("discover", help="서버에 떠 있는 미들웨어를 찾아 자산에 없는 것을 drafts/discovered.json으로")
    s.add_argument("--hosts", help="서버 이름, 쉼표 구분 (없으면 전체)")
    s.add_argument("--pfiles", action="store_true", help="lsof 없는 Solaris에서 pfiles 사용(대상 프로세스가 잠깐 멈춤)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_discover)

    s = sub.add_parser("assets", help="자산 가져오기·내보내기 (serve 없이 동작)")
    s.add_argument("action", choices=["import", "export"])
    s.add_argument("file", nargs="?", help="import: .json 또는 .yaml")
    s.add_argument("--out", help="export: 쓸 파일 (없으면 화면에)")
    s.add_argument("--dry-run", action="store_true", help="검사만 하고 쓰지 않음")
    s.add_argument("--demo", action="store_true", help="데모 DB에")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_assets)

    s = sub.add_parser("validate", help="DB에 든 자산 검사 (serve 없이 동작)")
    s.add_argument("--demo", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_validate)

    s = sub.add_parser("secret", help="자격 증명 확인·일괄 입력")
    s.add_argument("action", choices=["check", "import"])
    s.add_argument("file", nargs="?")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_secret)
    return p


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except (ConnectionRefusedError, urllib.error.URLError, ConnectionError) as e:
        print(f"svcmon serve가 실행 중이 아닙니다(127.0.0.1:{_port()}). 먼저 'svcmon serve'를 실행하세요. ({e})", file=sys.stderr)
        return 3
    except CliError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 3
