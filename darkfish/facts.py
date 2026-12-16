"""자산 정보 수집(OS·미들웨어 버전). 버튼과 하루 1회 자동으로 돈다."""
from __future__ import annotations

from pathlib import Path

from .model import Inventory, Service
from .parse import parse_records
from .scripts import load_script, render


def run_facts(inv: Inventory, executor, store, checks_dir: Path) -> dict[str, dict]:
    jobs = []
    for h in inv.hosts.values():
        if h.os not in ("linux", "solaris10"):
            continue
        s = load_script(checks_dir, "facts", h.os)
        jobs.append((h.name, render(s, {}), s.needs_sudo))
    out: dict[str, dict] = {}
    for r in executor.run_many(jobs):
        if not r.ok:
            continue
        d: dict = {"os": "", "tomcat": {}, "java": {}}
        for kind, target, *val in parse_records(r.out).other.get("fact", []):
            v = val[0] if val else ""
            if kind in ("tomcat", "java"):
                d[kind][target] = v
            else:
                d[kind] = v
        if d["os"] or d["tomcat"] or len(d) > 3:
            out[r.host] = d
            store.put_result("facts", r.host, "ok", d)
    return out


def service_version(facts: dict, svc: Service) -> str:
    if svc.type == "tomcat":
        base = (svc.home or "").rstrip("/")
        tv, jv = facts.get("tomcat", {}).get(base, ""), facts.get("java", {}).get(base, "")
        return " / ".join(x for x in (tv, f"Java {jv}" if jv else "") if x)
    return facts.get(svc.type, "")
