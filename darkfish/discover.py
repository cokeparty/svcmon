"""서버 자동 탐색: 떠 있는 미들웨어를 찾아 자산에 없는 것을 알려 준다. 반영은 사람이(웹 또는 assets import) 한다."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .light import check_hosts
from .model import Inventory
from .parse import parse_records
from .scripts import load_script, render


def classify_process(args: str) -> tuple[str, str | None] | None:
    tokens = args.split()
    first = tokens[0] if tokens else ""
    if "java" in args:
        for t in tokens:
            if t.startswith("-Dcatalina.base="):
                return "tomcat", t.split("=", 1)[1].rstrip("/") or None
    if args.startswith("nginx: master"):
        return "nginx", None
    if re.search(r"(^|/)(httpd|apache2)(\s|$)", args):
        return "apache", None
    m = re.search(r"(^|/)postgres\s.*-D\s+(\S+)", args)
    if m:
        return "postgres", m.group(2)
    if re.search(r"(^|/)postmaster(\s|$)", args):
        return "postgres", None
    if first.startswith("ora_pmon_"):
        return "oracle", None
    if re.search(r"(^|/)tbsvr(\s|$)", args):
        return "tibero", None
    if re.search(r"(^|/)(gunicorn|uwsgi)(\s|$)", args):
        return "python", None
    return None


def discover(inv: Inventory, executor, checks_dir: Path, host_names: list[str], pfiles: bool = False) -> list[dict]:
    names = [h for h in host_names if inv.hosts[h].os != "windows"]
    hcs = check_hosts(inv, executor, checks_dir, names)
    jobs = []
    for h in names:
        if hcs[h].collect is not None:
            s = load_script(checks_dir, "owners", inv.hosts[h].os)
            jobs.append((h, render(s, {"USE_PFILES": "1" if pfiles else ""}), s.needs_sudo))
    owners = {r.host: parse_records(r.out).owners if r.ok else {} for r in executor.run_many(jobs)}
    drafts: list[dict] = []
    for h in names:
        c = hcs[h].collect
        if c is None:
            continue
        own = owners.get(h, {})
        seen: dict[tuple, dict] = {}
        for p in c.procs:
            kind = classify_process(p.args)
            if kind is None or (kind[0] == "apache" and p.user != "root"):
                continue
            ports = sorted(port for port, pid in own.items() if pid == p.pid)
            d = seen.get(kind)
            if d is None:
                n = sum(1 for k in seen if k[0] == kind[0])
                sid = f"{h}-{kind[0]}" + (f"-{n + 1}" if n else "")
                d = seen[kind] = {"id": sid, "host": h, "type": kind[0], "home": kind[1], "ports": []}
            d["ports"] = sorted(set(d["ports"]) | set(ports))
        drafts += list(seen.values())
    return drafts


def write_drafts(path: Path, items: list[dict]) -> None:
    """가져오기 형식(JSON) 초안. 맞는 항목만 `darkfish assets import`로 넣는다. 자동으로 반영되지 않는다."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"services": items}, ensure_ascii=False, indent=2), encoding="utf-8")


def unregistered(inv: Inventory, discovered: list[dict]) -> list[dict]:
    """서버에 떠 있지만 자산에 없는 서비스."""
    out = []
    for d in discovered:
        svcs = [s for s in inv.services_on(d["host"]) if s.type == d["type"]]
        # 경로는 양쪽에 다 있을 때만 비교한다(톰캣은 home 필수라 인스턴스별로 구분됨)
        if not any(d.get("home") is None or s.home is None or s.home.rstrip("/") == d["home"] for s in svcs):
            out.append(d)
    return out
