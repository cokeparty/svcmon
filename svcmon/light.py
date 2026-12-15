"""가벼운 점검(5분 주기): 프로세스·포트·좀비·중복 톰캣·헬스 URL. 서버를 바꾸지 않는다."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import probe
from .model import Inventory
from .parse import Collect, Proc, parse_records
from .rules import SvcCheck, judge, match_procs, zombies
from .scripts import load_script, render

TLS_WARN_DAYS = 30
RANK = {"ok": 0, "unknown": 1, "warn": 2, "fail": 3}
HOST_RANK_STATUS = {"ok": "ok", "warn": "warn", "fail": "fail", "external": "ok",
                    "nocred": "unknown", "hostkey_changed": "unknown", "auth_blocked": "unknown"}
ERROR_TEXT = {"timeout": "접속 타임아웃", "auth": "인증 실패", "network": "네트워크 오류",
              "sudo": "sudo 실패", "nocred": "자격 증명 없음", "hostkey_changed": "호스트 키 변경",
              "auth_blocked": "인증 실패 후 재시도 중단(계정 잠금 방지): 자격 증명을 다시 저장하거나 연결 시험하세요"}


@dataclass
class HostCheck:
    host: str
    status: str  # ok | warn | fail | nocred | hostkey_changed | external
    error: str | None
    collect: Collect | None
    zombies: list[Proc] = field(default_factory=list)
    secs: float = 0.0
    reasons: list[str] = field(default_factory=list)


def _collect_job(inv: Inventory, checks_dir: Path, name: str) -> tuple[str, str, bool]:
    h = inv.hosts[name]
    script = load_script(checks_dir, "collect", h.os)
    urls = [s.health_url for s in inv.services_on(name) if s.health_url]
    return name, render(script, {"HEALTH_URLS": " ".join(urls)} if urls else {}), script.needs_sudo


def _has_dup(inv: Inventory, name: str, c: Collect) -> bool:
    return any(s.type == "tomcat" and len(match_procs(s, c.procs)) >= 2 for s in inv.services_on(name))


def check_hosts(inv: Inventory, executor, checks_dir: Path, host_names: list[str]) -> dict[str, HostCheck]:
    out: dict[str, HostCheck] = {}
    jobs = []
    for name in host_names:
        if inv.hosts[name].os == "windows":
            out[name] = HostCheck(name, "external", None, None)
        else:
            jobs.append(_collect_job(inv, checks_dir, name))
    for r in executor.run_many(jobs):
        if r.error:
            status = r.error if r.error in ("nocred", "hostkey_changed", "auth_blocked") else "fail"
            out[r.host] = HostCheck(r.host, status, r.error, None, secs=r.secs,
                                    reasons=[ERROR_TEXT.get(r.error, r.error)])
            continue
        c = parse_records(r.out)
        z = zombies(c.procs)
        by_pid = {p.pid: p for p in c.procs}
        reasons = [f"좀비 프로세스 PID {p.pid} (부모 {p.ppid}: {by_pid[p.ppid].args[:80] if p.ppid in by_pid else '?'})"
                   for p in z]
        out[r.host] = HostCheck(r.host, "warn" if z else "ok", None, c, z, r.secs, reasons)

    # 중복 톰캣이 있는 서버만 포트 보유 PID를 sudo로 추가 확인
    owner_jobs = []
    for name, hc in out.items():
        if hc.collect is not None and _has_dup(inv, name, hc.collect):
            s = load_script(checks_dir, "owners", inv.hosts[name].os)
            owner_jobs.append((name, render(s, {}), s.needs_sudo))
    for r in executor.run_many(owner_jobs):
        c = out[r.host].collect
        if r.error:
            c.owner_unavailable = True
            continue
        oc = parse_records(r.out)
        c.owners.update(oc.owners)
        c.owner_unavailable = c.owner_unavailable or oc.owner_unavailable
    return out


def _external(svc, addr: str, probe_mod) -> SvcCheck:
    fails, warns = [], []
    for port in svc.ports:
        st, _ = probe_mod.tcp_check(addr, port)
        if st != "ok":
            fails.append(f"포트 {port} 접속 {st}")
    if svc.health_url:
        r = probe_mod.http_check(svc.health_url)
        if r["status"] is None:
            fails.append(f"헬스 URL 응답 없음({r['error']})")
        elif r["status"] >= 400:
            fails.append(f"헬스 URL 응답 {r['status']}")
    tls_target = None
    if svc.health_url and svc.health_url.startswith("https"):
        u = urlsplit(svc.health_url)
        tls_target = (u.hostname, u.port or 443, u.hostname)
    elif 443 in svc.ports:
        tls_target = (addr, 443, addr)
    if tls_target and not fails:
        days = probe_mod.tls_days_left(*tls_target)
        if days is not None and days <= TLS_WARN_DAYS:
            warns.append(f"인증서 {days}일 후 만료")
    status = "fail" if fails else "warn" if warns else "ok"
    return SvcCheck(svc.id, status, fails + warns,
                    verified=(["port"] if svc.ports else []) + (["health"] if svc.health_url else []))


def check_services(inv: Inventory, hostchecks: dict[str, HostCheck], probe_mod=probe) -> dict[str, SvcCheck]:
    out: dict[str, SvcCheck] = {}
    for svc in inv.services.values():
        hc = hostchecks.get(svc.host)
        if hc is None:
            continue
        if hc.status == "external":
            out[svc.id] = _external(svc, inv.service_addr(svc.id), probe_mod)
            continue
        if hc.collect is None:
            out[svc.id] = SvcCheck(svc.id, "unknown", [f"서버 점검 불가: {ERROR_TEXT.get(hc.error, hc.error)}"])
            continue
        c = hc.collect
        sc = judge(svc, match_procs(svc, c.procs), c.listens, c.health.get(svc.health_url) if svc.health_url else None)
        if sc.dup:
            if c.owner_unavailable and not c.owners:
                sc.reasons.append("포트 보유 확인 불가")
            else:
                # 판정은 PID가 아니라 포트 기준. PID는 어느 프로세스를 정리할지 가리키려고 함께 적는다
                held = {pid: port for port, pid in c.owners.items()}
                sc.reasons += [f"포트 {held[pid]} 사용 중 (PID {pid})" if pid in held else f"포트 없음 (PID {pid})"
                               for pid in sc.pids]
        out[svc.id] = sc
    return out


def run_light(inv: Inventory, executor, store, checks_dir: Path, probe_mod=probe) -> dict:
    ts = time.time()
    hcs = check_hosts(inv, executor, checks_dir, list(inv.hosts))
    scs = check_services(inv, hcs, probe_mod)
    summary = {"ok": 0, "warn": 0, "fail": 0, "unknown": 0}
    hosts, services = {}, {}
    for sid, sc in scs.items():
        svc = inv.services[sid]
        hc = hcs.get(svc.host)
        la = hc.collect.listen_addrs if hc and hc.collect else {}
        services[sid] = {"status": sc.status, "reasons": sc.reasons, "pids": sc.pids, "dup": sc.dup, "host": svc.host,
                         "verified": sc.verified, "listen_addrs": {str(p): sorted(la[p]) for p in svc.ports if p in la},
                         "type": svc.type, "purpose": svc.purpose, "ports": list(svc.ports),
                         "action": "dedupe-tomcat" if sc.dup else None}  # 조치 가능 표시만, 실행은 호출 시에만
        store.put_result("service", sid, sc.status, services[sid])
    for name, hc in hcs.items():
        h = inv.hosts[name]
        worst = HOST_RANK_STATUS[hc.status]
        for s in inv.services_on(name):
            st = services.get(s.id, {}).get("status", "ok")
            if RANK[st] > RANK[worst]:
                worst = st
        summary[worst] += 1
        hosts[name] = {"status": hc.status, "overall": worst, "error": hc.error, "reasons": hc.reasons,
                       "secs": hc.secs, "os": h.os, "ip": h.ip, "group": h.group, "memo": h.memo,
                       "addrs": sorted(hc.collect.addrs) if hc.collect else []}
        store.put_result("host", name, worst, hosts[name])
    return {"ts": ts, "hosts": hosts, "services": services, "summary": summary}
