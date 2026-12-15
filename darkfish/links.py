"""연결 점검: 선언된 연결 vs 실제 관찰된 연결 vs 출발지에서 직접 접속 시험."""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import probe
from .model import Device, Inventory
from .parse import Collect, parse_records
from .scripts import load_script, render

SHORT = {"timeout": "타임아웃", "refused": "접속 거부", "error": "접속 시험 오류"}
REASONS = {
    "timeout": "타임아웃: 방화벽·네트워크 의심",
    "refused": "접속 거부: 대상 서비스 미기동",
    "error": "접속 시험 오류",
}
DEFAULT_CONF = {
    "nginx": ("/etc/nginx/nginx.conf", "/etc/nginx/conf.d"),
    "apache": ("/etc/httpd/conf/httpd.conf", "/etc/httpd/conf.d", "/etc/httpd/conf/workers.properties"),
}


@dataclass
class Edge:
    src: str
    dst: str
    declared: bool
    observed: bool
    probe: str
    state: str
    reason: str
    fw: dict | None = None  # 끊긴 연결의 대상 서버 쪽 설명(LISTEN·서버 방화벽)


def declared_edges(inv: Inventory) -> list[tuple[str, str]]:
    out = []
    for n in list(inv.services.values()) + list(inv.devices.values()):
        for t in inv.next_nodes(n.id):
            out.append((n.id, t))
    return out


def classify(declared: bool, observed: bool, probe_res: str, observable: bool = True) -> tuple[str, str]:
    if probe_res in REASONS:
        return "broken", REASONS[probe_res]
    if probe_res == "ok":
        if observed or not declared or not observable:
            return "ok", ""
        return "idle", "선언됐지만 지금 연결은 없음(유휴일 수 있음)"
    # 직접 시험하지 못한 연결
    if observed:
        return ("ok", "") if declared else ("undeclared", "인벤토리에 없는 연결")
    return "unknown", "출발지 점검 불가"


def _ip_map(inv: Inventory, collects: dict[str, Collect]) -> dict[str, str]:
    m: dict[str, str] = {}
    for h in inv.hosts.values():
        m[h.ip] = h.name
        if h.service_ip:
            m[h.service_ip] = h.name
    for name, c in collects.items():
        for ip in c.addrs:
            m[ip] = name
    return m


def _service_at(inv: Inventory, host: str, port: int) -> str | None:
    for s in inv.services_on(host):
        if port in s.ports:
            return s.id
    return None


def observed_pairs(inv: Inventory, collects: dict[str, Collect]) -> set[tuple[str, str]]:
    ipmap = _ip_map(inv, collects)
    pairs: set[tuple[str, str]] = set()
    for host, c in collects.items():
        for _lip, _lport, rip, rport in c.conns:
            dst_host = ipmap.get(rip)
            if not dst_host or dst_host == host:
                continue
            dst = _service_at(inv, dst_host, rport)
            if not dst:
                continue
            srcs = [s.id for s in inv.services_on(host) if dst in s.connects_to]
            for src in srcs or [f"host:{host}"]:
                pairs.add((src, dst))
    return pairs


_HOST = r"([A-Za-z0-9_.-]+)"
_PATTERNS = {
    "tomcat": [rf"jdbc:[a-z]+(?::thin)?:@?/{{0,2}}{_HOST}:(\d+)", rf"\(HOST\s*=\s*{_HOST}\)\s*\(PORT\s*=\s*(\d+)\)"],
    "nginx": [rf"\bserver\s+{_HOST}:(\d+)", rf"proxy_pass\s+https?://{_HOST}:(\d+)"],
    "apache": [rf"(?:ProxyPass(?:Reverse)?\s+\S+|BalancerMember)\s+(?:https?|ajp)://{_HOST}:(\d+)"],
}


def extract_targets(kind: str, text: str) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    if kind == "workers":
        hosts = dict(re.findall(r"^\s*worker\.([\w-]+)\.host\s*=\s*(\S+)", text, re.M))
        ports = dict(re.findall(r"^\s*worker\.([\w-]+)\.port\s*=\s*(\d+)", text, re.M))
        found = [(hosts[w], int(ports.get(w, 8009))) for w in hosts]
    else:
        found = []
        for pat in _PATTERNS.get(kind, []):
            found += [(m.group(1), int(m.group(2))) for m in re.finditer(pat, text, re.I)]
        found.sort(key=lambda t: text.find(t[0]))
    for t in found:
        if t not in out:
            out.append(t)
    return out


def _addr_ports(inv: Inventory, node_id: str) -> list[tuple[str, int]]:
    n = inv.node(node_id)
    if isinstance(n, Device):
        a = n.vip or n.address
        if not a:
            return []
        h, _, p = a.rpartition(":")
        return [(h, int(p))]
    return [(inv.service_addr(node_id), p) for p in n.ports]


def _conf_files(svc) -> tuple[str, ...]:
    if svc.config_files:
        return svc.config_files
    if svc.type == "tomcat" and svc.home:
        return (f"{svc.home}/conf/server.xml", f"{svc.home}/conf/context.xml")
    return DEFAULT_CONF.get(svc.type, ())


def attach_fw(inv: Inventory, executor, checks_dir: Path, edges: list[Edge], timeout: float | None = None) -> None:
    """끊긴 연결마다 대상 서버의 LISTEN·서버 방화벽을 조회해 사유를 구체적으로 바꾼다."""
    from .firewall import explain_many
    broken = [e for e in edges if e.state == "broken" and e.dst in inv.services]
    targets = sorted({(inv.services[e.dst].host, p) for e in broken for p in inv.services[e.dst].ports})
    if not targets:
        return
    fws = explain_many(inv, executor, checks_dir, targets, timeout=timeout)
    for e in broken:
        svc = inv.services[e.dst]
        cands = [fws[(svc.host, p)] for p in svc.ports if (svc.host, p) in fws]
        if not cands:
            continue
        e.fw = next((f for f in cands if f["verdict"] != "fw_open"), cands[0])
        e.reason = f"{SHORT.get(e.probe, e.probe)} — {e.fw['text']}"


def run_links(inv: Inventory, executor, store, checks_dir: Path, probe_mod=probe) -> dict:
    ts = time.time()
    ssh_hosts = [h.name for h in inv.hosts.values() if h.os != "windows"]

    def job(host, name, params=None):
        s = load_script(checks_dir, name, inv.hosts[host].os)
        return host, render(s, params or {}), s.needs_sudo

    # 1) 실제 연결 수집
    collects: dict[str, Collect] = {}
    reachable: set[str] = set()
    for r in executor.run_many([job(h, "conns") for h in ssh_hosts]):
        if r.ok:
            reachable.add(r.host)
            collects[r.host] = parse_records(r.out)
    observed = observed_pairs(inv, collects)

    # 2) 출발지별 직접 접속 시험
    declared = declared_edges(inv)
    targets_by_host: dict[str, set[str]] = {}
    for src, dst in declared:
        n = inv.node(src)
        if not isinstance(n, Device) and n.host in reachable:
            targets_by_host.setdefault(n.host, set()).update(f"{a}:{p}" for a, p in _addr_ports(inv, dst))
    tcp: dict[str, dict[tuple[str, int], str]] = {}
    jobs = [job(h, "tcpprobe", {"TARGETS": " ".join(sorted(t))}) for h, t in targets_by_host.items() if t]
    for r in executor.run_many(jobs):
        tcp[r.host] = {(a, p): st for a, p, st in parse_records(r.out).tcp} if r.ok else {}

    edges: list[Edge] = []
    for src, dst in declared:
        n = inv.node(src)
        aps = _addr_ports(inv, dst)
        if isinstance(n, Device):
            results = [probe_mod.tcp_check(a, p)[0] for a, p in aps]
        elif n.host in reachable and n.host in tcp:
            results = [tcp[n.host].get(ap, "error") for ap in aps]
        else:
            results = []
        res = "ok" if "ok" in results else (results[0] if results else "skipped")
        state, reason = classify(True, (src, dst) in observed, res, observable=not isinstance(n, Device))
        edges.append(Edge(src, dst, True, (src, dst) in observed, res, state, reason))
    declared_set = set(declared)
    for src, dst in sorted(observed - declared_set):
        state, reason = classify(False, True, "skipped")
        edges.append(Edge(src, dst, False, True, "skipped", state, reason))

    attach_fw(inv, executor, checks_dir, edges)

    # 3) 설정 파일에서 연결 제안 (파일 내용은 저장하지 않는다: DB 비밀번호가 들어 있을 수 있음)
    suggestions = []
    ipmap = _ip_map(inv, collects)
    conf_jobs, owners = [], []
    for s in inv.services.values():
        files = _conf_files(s)
        if files and s.host in reachable:
            conf_jobs.append(job(s.host, "readconf", {"FILES": " ".join(files)}))
            owners.append(s)
    for s, r in zip(owners, executor.run_many(conf_jobs)):
        if not r.ok:
            continue
        for path, text in parse_records(r.out).files.items():
            kind = "workers" if path.endswith("workers.properties") else s.type
            for host_or_ip, port in extract_targets(kind, text):
                dst_host = ipmap.get(host_or_ip) or (host_or_ip if host_or_ip in inv.hosts else None)
                dst = _service_at(inv, dst_host, port) if dst_host else None
                if dst and (s.id, dst) not in declared_set and dst != s.id:
                    item = {"src": s.id, "target": dst, "from_file": path}
                elif not dst:
                    item = {"src": s.id, "target": f"{host_or_ip}:{port}", "from_file": path, "unknown": True}
                else:
                    continue
                if item not in suggestions:
                    suggestions.append(item)

    for e in edges:
        store.put_result("edge", f"{e.src}>{e.dst}", e.state, asdict(e))
    return {"ts": ts, "edges": [asdict(e) for e in edges], "suggestions": suggestions}
