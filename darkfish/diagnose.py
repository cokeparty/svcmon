"""도메인 진단: entry부터 연결 그래프를 따라가며 구간마다 그 구간의 출발지에서 점검하고, 처음 끊긴 곳을 원인 후보로 짚는다."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import probe
from .dbcheck import run_db
from .light import ERROR_TEXT, TLS_WARN_DAYS, check_hosts, check_services
from .links import classify
from .model import Device, Inventory
from .parse import parse_records
from .scripts import load_script, render

KIND = {"nginx": "web", "apache": "web", "iis": "web", "tomcat": "was", "python": "was",
        "postgres": "db", "oracle": "db", "tibero": "db"}
SKIP = "시간 초과로 확인하지 못함"


@dataclass
class Step:
    node: str
    kind: str
    status: str  # ok | warn | fail | skip
    summary: str
    evidence: list[str] = field(default_factory=list)
    ms: int = 0


def order_nodes(inv: Inventory, entry: str) -> list[str]:
    out, queue = [], [entry]
    while queue:
        n = queue.pop(0)
        if n in out:
            continue
        out.append(n)
        queue += [x for x in inv.next_nodes(n) if x not in out]
    return out


def scope_nodes(inv: Inventory, dm) -> list[str]:
    """진단 범위: was가 있으면 진입점에서 그 WAS까지 가는 경로 위 노드와 그 WAS 아래(DB 등)만."""
    if not dm.entry:
        return []
    nodes = order_nodes(inv, dm.entry)
    if not dm.was:
        return nodes
    reach = set(dm.was)  # was 중 하나에 닿는 노드
    changed = True
    while changed:
        changed = False
        for n in nodes:
            if n not in reach and any(x in reach for x in inv.next_nodes(n)):
                reach.add(n)
                changed = True
    below = {x for w in dm.was if w in inv.services for x in order_nodes(inv, w)}
    return [n for n in nodes if n in reach | below]


def pick_cause(steps: list[Step]) -> Step | None:
    return next((s for s in steps if s.status == "fail"), None)


def _split(hostport: str) -> tuple[str, int]:
    h, _, p = hostport.rpartition(":")
    return h, int(p)


def _url(domain: str, port: int, path: str) -> str:
    scheme = "https" if port == 443 else "http"
    default = 443 if scheme == "https" else 80
    return f"{scheme}://{domain}{'' if port == default else f':{port}'}{path}"


def diagnose(inv: Inventory, executor, store, creds, checks_dir: Path, domain: str, probe_mod=probe,
             deadline: float = 60.0) -> dict:
    dm = inv.domains[domain]  # 없으면 KeyError
    t0 = time.monotonic()
    nodes = scope_nodes(inv, dm)
    services = [n for n in nodes if n in inv.services]
    hosts = sorted({inv.services[s].host for s in services})
    ssh_hosts = [h for h in hosts if inv.hosts[h].os in ("linux", "solaris10")]

    def script(host, name, params=None):
        s = load_script(checks_dir, name, inv.hosts[host].os)
        return render(s, params or {}), s.needs_sudo

    # ---- 작업 정의 (모두 병렬, 전체 시간 제한) ----
    def t_dns():
        if dm.probe_from:
            text, sudo = script(dm.probe_from, "resolve", {"NAME": domain})
            r = executor.run(dm.probe_from, text, sudo)
            return [ip for _, ip in parse_records(r.out).resolves] if r.ok else None
        return probe_mod.resolve(domain, dm.dns_server)

    def t_hc(h):
        return check_hosts(inv, executor, checks_dir, [h])[h]

    def t_tcp(h):
        targets = set()
        for s in inv.services_on(h):
            if s.id in services:
                for dst in inv.next_nodes(s.id):
                    if dst in nodes:
                        targets.update(_addr_ports(inv, dst))
        if not targets:
            return {}
        text, sudo = script(h, "tcpprobe", {"TARGETS": " ".join(f"{a}:{p}" for a, p in sorted(targets))})
        r = executor.run(h, text, sudo)
        return {(a, p): st for a, p, st in parse_records(r.out).tcp} if r.ok else None

    def t_log(h):
        files = [f for s in inv.services_on(h) if s.id in services for f in s.log_files]
        if not files:
            return []
        text, sudo = script(h, "loggrep", {"FILES": " ".join(files)})
        r = executor.run(h, text, sudo)
        return parse_records(r.out).logs if r.ok else None

    def t_dev(dev_id):
        return _device(inv, inv.devices[dev_id], dm, domain, probe_mod, executor, checks_dir)

    def t_db(sid):
        return run_db(inv, executor, creds, checks_dir, sid)

    pool = ThreadPoolExecutor(max_workers=16)
    futs = {("dns",): pool.submit(t_dns)}
    for h in hosts:
        futs[("hc", h)] = pool.submit(t_hc, h)
    for h in ssh_hosts:
        futs[("tcp", h)] = pool.submit(t_tcp, h)
        futs[("log", h)] = pool.submit(t_log, h)
    for n in nodes:
        if n in inv.devices:
            futs[("dev", n)] = pool.submit(t_dev, n)
        elif inv.services[n].db is not None and KIND.get(inv.services[n].type) == "db":
            futs[("db", n)] = pool.submit(t_db, n)
    wait(list(futs.values()), timeout=max(0.0, deadline - (time.monotonic() - t0)))
    pool.shutdown(wait=False, cancel_futures=True)

    def res(key):
        f = futs.get(key)
        if f is None or not f.done():
            return SKIP
        try:
            return f.result()
        except Exception as e:  # 한 구간 실패가 진단 전체를 멈추지 않게
            return e

    steps: list[Step] = []
    pending_fw: list[tuple[int, str, str, str]] = []  # (단계 번호, 목적지, 시험 결과, 원래 사유)
    # ---- DNS ----
    ips = res(("dns",))
    if ips is SKIP:
        steps.append(Step("dns", "dns", "skip", SKIP))
    elif not ips or isinstance(ips, Exception):
        steps.append(Step("dns", "dns", "fail", f"DNS 응답 없음: {domain}"))
    elif dm.expect_ip and not set(ips) & set(dm.expect_ip):
        steps.append(Step("dns", "dns", "fail", f"DNS가 다른 IP를 줌: 기대 {', '.join(dm.expect_ip)} / 실제 {', '.join(ips)}"))
    else:
        steps.append(Step("dns", "dns", "ok", f"{domain} → {', '.join(ips)}"))

    # ---- 노드 ----
    for n in nodes:
        if n in inv.devices:
            r = res(("dev", n))
            steps.append(r if isinstance(r, Step) else Step(n, inv.devices[n].type, "skip", SKIP if r is SKIP else str(r)))
            continue
        svc = inv.services[n]
        kind = KIND.get(svc.type, "other")
        host = inv.hosts[svc.host]
        hc = res(("hc", svc.host))
        if hc is SKIP or isinstance(hc, Exception):
            steps.append(Step(n, kind, "skip", SKIP if hc is SKIP else str(hc)))
            continue
        status, summary, ev = "ok", "정상", []
        if hc.status == "fail":
            status, summary = "fail", f"서버 {svc.host} 접속 불가({ERROR_TEXT.get(hc.error, hc.error)})"
        elif hc.status in ("nocred", "hostkey_changed"):
            status, summary = "warn", f"서버 {svc.host} 점검 불가({ERROR_TEXT.get(hc.status, hc.status)})"
        else:
            sc = check_services(inv, {svc.host: hc}, probe_mod)[n]
            ev += sc.reasons
            if sc.status == "fail":
                status, summary = "fail", ", ".join(sc.reasons)
            elif sc.status == "warn":
                status, summary = "warn", ", ".join(sc.reasons)
        # 나가는 구간: 출발지(이 서버)에서 시험한 결과
        if host.os == "windows":
            if any(x in nodes for x in inv.next_nodes(n)):
                ev.append("출발지 점검 불가(Windows 서버라 원격 실행 없음)")
        elif hc.status != "fail":  # 서버에 못 들어가면 나가는 구간은 시험할 수 없다
            tcp = res(("tcp", svc.host))
            for dst in [x for x in inv.next_nodes(n) if x in nodes]:
                if tcp is SKIP:
                    ev.append(f"→ {dst}: {SKIP}")
                    continue
                if not isinstance(tcp, dict):
                    ev.append(f"→ {dst}: 접속 시험 실행 실패")
                    continue
                got = [tcp[ap] for ap in _addr_ports(inv, dst) if ap in tcp]
                if not got:
                    ev.append(f"→ {dst}: 접속 시험 결과 없음")
                    continue
                pr = "ok" if "ok" in got else got[0]
                state, reason = classify(True, False, pr, observable=False)
                if state == "broken":
                    if status != "fail":
                        status, summary = "fail", f"{n} → {dst} 구간 {reason}"
                    ev.append(f"→ {dst}: {reason}")
                    pending_fw.append((len(steps), dst, pr, reason))
                else:
                    ev.append(f"→ {dst}: 연결 확인")
        if kind == "was":
            logs = res(("log", svc.host))
            if isinstance(logs, list):
                for f, cnt, sample in logs:
                    ev.append(f"로그 {f}: 읽을 수 없음" if cnt < 0 else f"로그 {f}: '{sample}' 최근 500줄 중 {cnt}건")
                    if cnt > 0 and status == "ok":
                        status, summary = "warn", "로그에 오류 패턴이 있음"
        if ("db", n) in futs:
            db = res(("db", n))
            if db is SKIP:
                ev.append(f"DB 점검: {SKIP}")
            elif isinstance(db, Exception):
                ev.append(f"DB 점검 오류: {db}")
            elif db.login_ok:
                ev.append("DB 로그인 성공" + (f", 세션 {sum(db.sessions.values())}개" if db.sessions else "")
                          + (f", 락 대기 {db.lock_waits}건" if db.lock_waits else ""))
            elif "금고에 없습니다" in (db.error or "") or (db.error or "").startswith("서버 점검 불가"):
                ev.append(f"DB 점검 불가: {db.error}")  # 점검을 못 한 것이지 장애는 아니다
                if status == "ok":
                    status, summary = "warn", f"DB 점검 불가: {db.error}"
            elif status != "fail":
                status, summary = "fail", f"DB 로그인 실패: {db.error}"
        steps.append(Step(n, kind, status, summary, ev))

    _attach_fw(inv, executor, checks_dir, steps, pending_fw, max(5.0, deadline - (time.monotonic() - t0)))
    cause = pick_cause(steps)
    result = {"domain": domain, "scoped": bool(dm.was), "steps": [asdict(s) for s in steps], "cause": asdict(cause) if cause else None,
              "secs": round(time.monotonic() - t0, 2)}
    store.put_result("diagnose", domain, "fail" if cause else "ok", result)
    return result


def _attach_fw(inv: Inventory, executor, checks_dir: Path, steps: list[Step], pending, timeout: float) -> None:
    """끊긴 구간의 목적지 서버에서 LISTEN·서버 방화벽을 조회해 사유를 구체적으로 바꾼다."""
    from .firewall import explain_many
    from .links import SHORT
    pending = [x for x in pending if x[1] in inv.services]
    targets = sorted({(inv.services[d].host, p) for _, d, _, _ in pending for p in inv.services[d].ports})
    if not targets:
        return
    fws = explain_many(inv, executor, checks_dir, targets, timeout=timeout)
    for idx, dst, pr, reason in pending:
        svc = inv.services[dst]
        cands = [fws[(svc.host, p)] for p in svc.ports if (svc.host, p) in fws]
        if not cands:
            continue
        fw = next((f for f in cands if f["verdict"] != "fw_open"), cands[0])
        s = steps[idx]
        new = f"{SHORT.get(pr, pr)} — {fw['text']}"
        s.evidence = [f"→ {dst}: {new}" if e == f"→ {dst}: {reason}" else e for e in s.evidence]
        s.evidence += ([f"확인 명령: {fw['check_cmd']}"] if fw["check_cmd"] else []) + [f"규칙: {x}" for x in fw["evidence"][:5]]
        if s.summary.endswith(f"→ {dst} 구간 {reason}"):
            s.summary = s.summary[: -len(reason)] + new


def _addr_ports(inv: Inventory, node_id: str) -> list[tuple[str, int]]:
    from .links import _addr_ports as ap
    return ap(inv, node_id)


def _device(inv: Inventory, dev: Device, dm, domain: str, probe_mod, executor, checks_dir) -> Step:
    t0 = time.monotonic()
    ev: list[str] = []
    target = dev.address or dev.vip
    if not target:
        return Step(dev.id, dev.type, "skip", "주소가 인벤토리에 없음")
    h, p = _split(target)

    def tcp_from_jump(addr: str, port: int) -> str:
        s = load_script(checks_dir, "tcpprobe", inv.hosts[dm.probe_from].os)
        r = executor.run(dm.probe_from, render(s, {"TARGETS": f"{addr}:{port}"}), s.needs_sudo)
        got = parse_records(r.out).tcp if r.ok else []
        return got[0][2] if got else "error"

    ms = lambda: int((time.monotonic() - t0) * 1000)
    if dm.probe_from:
        # 경유 서버에서는 TCP만 확인한다
        st = tcp_from_jump(h, p)
        ev.append(f"{dm.probe_from}에서 {target} TCP: {st}")
        if st != "ok":
            return Step(dev.id, dev.type, "fail", f"{dev.id}({target}) 접속 {st}", ev, ms())
        return Step(dev.id, dev.type, "ok", "TCP 접속 성공", ev, ms())

    r = probe_mod.http_check(_url(domain, p, dm.url_path), connect_ip=target)
    ev.append(f"{target} 요청: " + (f"HTTP {r['status']}" if r["status"] else f"실패({r['error']})"))
    if dev.type == "l4":
        members = []
        for m in dev.members:
            svc = inv.services[m]
            port = svc.ports[0] if svc.ports else 80
            mr = probe_mod.http_check(_url(domain, port, dm.url_path), connect_ip=f"{inv.service_addr(m)}:{port}")
            members.append(mr["status"] is not None and mr["status"] < 500)
            ev.append(f"멤버 {m} 직접 요청: " + (f"HTTP {mr['status']}" if mr["status"] else f"실패({mr['error']})"))
        if r["status"] is None:
            if members and all(members):
                return Step(dev.id, "l4", "fail", "L4 문제: VIP 요청 실패, 멤버는 모두 정상", ev, ms())
            return Step(dev.id, "l4", "warn", "VIP 요청 실패, 멤버도 일부 실패 → 뒤 구간 확인", ev, ms())
        if members and not any(members):
            return Step(dev.id, "l4", "warn", "VIP는 응답하나 멤버 직접 요청이 모두 실패", ev, ms())
        return Step(dev.id, "l4", "ok", f"VIP 응답 HTTP {r['status']}", ev, ms())

    # WAF
    if r["status"] is None:
        st, _ = probe_mod.tcp_check(h, p)
        return Step(dev.id, dev.type, "fail", f"WAF·외부망 문제: {target} TCP {st}", ev, ms())
    if r["waf_suspect"]:
        return Step(dev.id, dev.type, "warn", f"WAF 차단 의심(HTTP {r['status']})", ev, ms())
    if p == 443:
        days = probe_mod.tls_days_left(h, p, domain)
        if days is not None:
            ev.append(f"인증서 만료까지 {days}일")
            if days < 0:
                return Step(dev.id, dev.type, "fail", "인증서 만료됨", ev, ms())
            if days <= TLS_WARN_DAYS:
                return Step(dev.id, dev.type, "warn", f"인증서 {days}일 후 만료", ev, ms())
    return Step(dev.id, dev.type, "ok", f"응답 HTTP {r['status']}", ev, ms())
