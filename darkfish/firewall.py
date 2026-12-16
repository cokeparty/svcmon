"""끊긴 연결을 구체적으로 설명한다: 대상 포트가 열려 있는지, 127.0.0.1에만 열렸는지, 서버 방화벽이 막는지.
중간 네트워크 장비(방화벽·ACL)는 볼 수 없으므로 서버 쪽이 다 열려 있으면 그쪽을 의심하라고만 말한다."""
from __future__ import annotations

import re
from pathlib import Path

from .model import Inventory
from .parse import parse_records
from .scripts import load_script, render

LOOPBACK = {"127.0.0.1", "::1", "[::1]", "::ffff:127.0.0.1", "localhost"}


def _r(verdict, text, check_cmd="", evidence=None) -> dict:
    return {"verdict": verdict, "text": text, "check_cmd": check_cmd, "evidence": evidence or []}


def _port_in(spec: str, port: int) -> bool:
    """'1521/tcp', '8000-8100/tcp' 형식."""
    p, _, proto = spec.partition("/")
    if proto and proto != "tcp":
        return False
    lo, _, hi = p.partition("-")
    try:
        return int(lo) <= port <= int(hi or lo)
    except ValueError:
        return False


def _iptables(rules: list[str], port: int) -> str:
    """INPUT 체인을 위에서부터 훑어 open|blocked|unknown. 출발지 제한·다른 체인 점프는 판단하지 않는다."""
    policy = "ACCEPT"
    for r in rules:
        t = r.split()
        if t[:2] == ["-P", "INPUT"] and len(t) > 2:
            policy = t[2]
            continue
        if t[:2] != ["-A", "INPUT"] or "-j" not in t:
            continue
        target = t[t.index("-j") + 1]
        states = re.search(r"--(?:ct)?state\s+(\S+)", r)
        if "-i" in t or (states and "NEW" not in states.group(1).split(",")):
            continue  # lo·이미 맺은 연결 규칙은 새 접속과 무관
        m = re.search(r"--dports?\s+(\S+)", r)
        if m:
            ports = m.group(1).replace(":", "-").split(",")
            if not any(_port_in(x, port) for x in ports):
                continue
        elif "-p" in t and t[t.index("-p") + 1] not in ("tcp", "all"):
            continue
        if target not in ("ACCEPT", "DROP", "REJECT"):
            return "unknown"
        if "-s" in t:
            return "unknown"  # 특정 출발지에만 해당하는 규칙
        return "open" if target == "ACCEPT" else "blocked"
    return "open" if policy == "ACCEPT" else "blocked"


def explain(host: str, port: int, listen_addrs: set[str] | None, other: dict | None) -> dict:
    """listen_addrs: None이면 모름, 빈 집합이면 그 포트를 아무도 안 엶. other: fwinfo 결과의 Collect.other."""
    if listen_addrs is not None and not listen_addrs:
        return _r("not_listening", f"{host}: {port} 포트가 열려 있지 않음 → 서비스 미기동 또는 포트 설정 확인")
    if listen_addrs and listen_addrs <= LOOPBACK:
        return _r("loopback_only", f"{host}: {port}이 {', '.join(sorted(listen_addrs))}에만 열려 있어 다른 서버에서 접속 불가"
                                   " → 리스너 주소 설정 확인")
    fw = (other or {}).get("fw")
    if not fw:
        return _r("fw_unknown", f"{host}: 서버 방화벽 규칙을 조회하지 못함(sudo 실패 등)")
    kind, state = fw[0][0], (fw[0][1] if len(fw[0]) > 1 else "")
    listening = "LISTEN 중" if listen_addrs else "LISTEN 확인 못 함"
    open_text = f"{host}: {port} {listening}, 서버 방화벽 허용됨 → 서버는 정상, 중간 네트워크 장비(방화벽·ACL) 의심"
    if kind == "firewalld" and state == "running":
        zones = [z[0] for z in other.get("fwzone", [])] or ["public"]
        allowed = other.get("fwallow", [])
        if any(_port_in(a[1], port) for a in allowed if len(a) > 1):
            return _r("fw_open", open_text)
        rich = [f"[{x[0]}] {x[1]}" for x in other.get("fwrich", []) if len(x) > 1]
        if rich:
            return _r("fw_unknown", f"{host}: firewalld 허용 포트에 {port}/tcp는 없고 rich rule이 있어 자동 판단 못 함",
                      f"sudo firewall-cmd --zone={zones[0]} --list-all", rich[:10])
        return _r("fw_blocked", f"{host}: firewalld({', '.join(zones)} 존)에 {port}/tcp 허용 없음 → 서버 방화벽 차단",
                  f"sudo firewall-cmd --zone={zones[0]} --list-all")
    if kind == "iptables":
        rules = [x[0] for x in other.get("fwipt", []) if x]
        v = _iptables(rules, port)
        if v == "open":
            return _r("fw_open", open_text)
        if v == "blocked":
            return _r("fw_blocked", f"{host}: iptables INPUT에 {port}/tcp 허용 규칙 없음 → 서버 방화벽 차단",
                      "sudo iptables -S INPUT", rules[:20])
        return _r("fw_unknown", f"{host}: iptables 규칙(출발지 제한·사용자 체인)이라 자동 판단 못 함", "sudo iptables -S INPUT",
                  rules[:20])
    if kind == "ipfilter":
        if state == "online":
            rules = [x[0] for x in other.get("fwipf", []) if x]
            return _r("fw_unknown", f"{host}: ipfilter가 켜져 있음, 규칙을 직접 확인 필요", "sudo ipfstat -io", rules[:20])
        return _r("fw_open", open_text)
    return _r("fw_open", open_text)  # 방화벽이 없거나 꺼짐


def explain_many(inv: Inventory, executor, checks_dir: Path, targets: list[tuple[str, int]],
                 timeout: float | None = None) -> dict[tuple[str, int], dict]:
    """대상 서버마다 fwinfo를 한 번씩 돌려 (서버, 포트)별 설명을 만든다."""
    out: dict[tuple[str, int], dict] = {}
    hosts = sorted({h for h, _ in targets})
    jobs = []
    for h in hosts:
        if inv.hosts[h].os not in ("linux", "solaris10"):
            continue
        s = load_script(checks_dir, "fwinfo", inv.hosts[h].os)
        jobs.append((h, render(s, {}), s.needs_sudo))
    got, errs = {}, {}
    for r in executor.run_many(jobs, timeout=timeout) if jobs else []:
        got[r.host] = parse_records(r.out) if r.ok else None
        errs[r.host] = r.error
    for h, port in targets:
        if inv.hosts[h].os not in ("linux", "solaris10"):
            out[(h, port)] = _r("fw_unknown", f"{h}: 대상 서버 방화벽 조회 불가({'Windows' if inv.hosts[h].os == 'windows' else 'OS 미확인'})")
            continue
        c = got.get(h)
        if c is None and errs.get(h) not in (None, "sudo"):
            why = {"timeout": "타임아웃", "auth": "인증 실패", "nocred": "계정 없음", "auth_blocked": "인증 차단",
                   "hostkey_changed": "호스트 키 변경", "refused": "SSH 거부"}.get(errs[h], errs[h])
            out[(h, port)] = _r("fw_unknown", f"{h}: 서버에 접속하지 못해 LISTEN·방화벽을 조회하지 못함({why})")
        elif c is None:
            out[(h, port)] = explain(h, port, None, None)
        else:
            out[(h, port)] = explain(h, port, c.listen_addrs.get(port, set()) if c.listens else None, c.other)
    return out
