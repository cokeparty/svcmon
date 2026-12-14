"""서버 자동 탐색, 엑셀 자산 목록 가져오기, 목록 차이. 결과는 초안 파일로만 쓰고 인벤토리는 사람이 고친다."""
from __future__ import annotations

import re
from pathlib import Path

import openpyxl
from ruamel.yaml import YAML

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


def write_drafts(path: Path, key: str, items: list[dict]) -> None:
    yaml = YAML()
    yaml.default_flow_style = None
    with Path(path).open("w", encoding="utf-8") as f:
        f.write("# svcmon이 만든 초안입니다. 맞는 항목만 hosts.yaml/services.yaml로 옮기세요. 이 파일은 로드되지 않습니다.\n")
        yaml.dump({key: items}, f)


def _norm_os(v: str) -> str:
    s = v.lower()
    if "sunos" in s or "solaris" in s:
        return "solaris10"
    if "windows" in s:
        return "windows"
    if any(k in s for k in ("rhel", "red hat", "linux", "centos", "rocky")):
        return "linux"
    return s


def import_excel(xlsx: Path, mapping: dict[str, str], sheet: str | None = None) -> list[dict]:
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = [str(c).strip() if c is not None else "" for c in next(rows)]
    idx = {}
    for field, col in mapping.items():
        if col not in header:
            raise KeyError(f"엑셀에 '{col}' 열이 없습니다 (있는 열: {', '.join(h for h in header if h)})")
        idx[field] = header.index(col)
    out = []
    for r in rows:
        item = {f: ("" if i >= len(r) or r[i] is None else str(r[i]).strip()) for f, i in idx.items()}
        if not item.get("name"):
            continue
        if "os" in item:
            item["os"] = _norm_os(item["os"])
        out.append(item)
    wb.close()
    return out


def diff(inv: Inventory, discovered: list[dict], imported: list[dict]) -> dict:
    only_in_list = [r["name"] for r in imported if r.get("name") not in inv.hosts]
    mismatched = []
    for r in imported:
        h = inv.hosts.get(r.get("name"))
        if h is None:
            continue
        for f in ("ip", "os"):
            if r.get(f) and r[f] != getattr(h, f):
                mismatched.append({"host": h.name, "field": f, "list": r[f], "inventory": getattr(h, f)})
    only_on_server = []
    for d in discovered:
        svcs = [s for s in inv.services_on(d["host"]) if s.type == d["type"]]
        if not any(d.get("home") is None or (s.home or "").rstrip("/") == d["home"] for s in svcs):
            only_on_server.append(d)
    return {"only_in_list": only_in_list, "only_on_server": only_on_server, "mismatched": mismatched}
