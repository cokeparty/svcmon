"""인벤토리 YAML 로드·검증·메모 쓰기."""
from __future__ import annotations

import ipaddress
import re
from pathlib import Path

from ruamel.yaml import YAML

from .model import DEVICE_TYPES, OSES, SVC_TYPES, DbSpec, Device, Domain, Host, Inventory, Service

SKIP_FILES = {"imported.yaml", "discovered.yaml"}
ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
PATH_RE = re.compile(r"^/[A-Za-z0-9_./-]+$")
MATCH_RE = re.compile(r"^[A-Za-z0-9_./:=* -]+$")
URL_RE = re.compile(r"^https?://[A-Za-z0-9_.:/?=&%-]+$")
URLPATH_RE = re.compile(r"^/[A-Za-z0-9_./?=&%-]*$")
HOSTPORT_RE = re.compile(r"^[A-Za-z0-9.-]+:\d{1,5}$")
DOMAIN_RE = re.compile(r"^[A-Za-z0-9.-]+$")
ENVKEY_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
ENVVAL_RE = re.compile(r"^[A-Za-z0-9_./:-]+$")


class InventoryError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


def _yaml_files(dir: Path) -> list[Path]:
    return sorted(p for p in Path(dir).glob("*.yaml") if p.name not in SKIP_FILES)


def _is_ip(v) -> bool:
    try:
        ipaddress.ip_address(str(v))
        return True
    except ValueError:
        return False


def _tuple(v) -> tuple:
    if v is None:
        return ()
    return tuple(v) if isinstance(v, (list, tuple)) else (v,)


def read_yaml_dir(dir: Path) -> tuple[dict[str, list[tuple[str, dict]]], list[str]]:
    """YAML 폴더를 읽어 종류별 (파일 이름, 항목) 목록으로. defaults는 각 host에 풀어 넣는다."""
    errs: list[str] = []
    raw: dict[str, list[tuple[str, dict]]] = {"hosts": [], "services": [], "devices": [], "domains": []}
    defaults: dict = {}
    yaml = YAML(typ="safe")
    for f in _yaml_files(dir):
        try:
            doc = yaml.load(f.read_text(encoding="utf-8")) or {}
        except Exception as e:  # YAML 문법 오류
            errs.append(f"{f.name}: YAML 해석 실패: {e}")
            continue
        if not isinstance(doc, dict):
            errs.append(f"{f.name}: 최상위가 사전 형식이 아님")
            continue
        defaults.update(doc.get("defaults") or {})
        for key in raw:
            for item in doc.get(key) or []:
                if isinstance(item, dict):
                    raw[key].append((f.name, dict(item)))
                else:
                    errs.append(f"{f.name}: {key} 항목 형식 오류: {item!r}")
    base = {k: v for k, v in defaults.items() if k in ("credential", "sudo_credential", "port", "legacy_algos")}
    raw["hosts"] = [(fn, {**base, **d}) for fn, d in raw["hosts"]]
    return raw, errs


def parse_docs(raw: dict[str, list[dict]]) -> tuple[Inventory, list[str]]:
    """자산 문서(종류별 사전 목록)를 검증해 Inventory로. DB·가져오기·YAML이 모두 이 검증을 쓴다."""
    return _parse_items({k: [("자산", d) for d in raw.get(k) or []] for k in ("hosts", "services", "devices", "domains")}, [])


def _parse_items(raw: dict[str, list[tuple[str, dict]]], errs: list[str]) -> tuple[Inventory, list[str]]:
    inv = Inventory()

    def bad(fname, kind, id_, msg):
        errs.append(f"{fname + ': ' if fname != '자산' else ''}{kind} '{id_}': {msg}")

    def chk(fname, kind, id_, fieldname, value, rx):
        if value is not None and not rx.match(str(value)):
            bad(fname, kind, id_, f"{fieldname} 값에 허용되지 않는 문자: {value!r}")

    def chk_ports(fname, kind, id_, ports):
        for p in ports:
            if not isinstance(p, int) or not 0 < p < 65536:
                bad(fname, kind, id_, f"ports 값 오류: {p!r}")

    for fname, d in raw["hosts"]:
        name = str(d.get("name", ""))
        if not ID_RE.match(name):
            bad(fname, "host", name, "name 형식 오류")
            continue
        if name in inv.hosts:
            bad(fname, "host", name, "중복된 이름")
        if not _is_ip(d.get("ip")):
            bad(fname, "host", name, f"ip 형식 오류: {d.get('ip')!r}")
        if d.get("service_ip") is not None and not _is_ip(d.get("service_ip")):
            bad(fname, "host", name, "service_ip 형식 오류")
        if d.get("os") not in OSES + ("", None):  # 비어 있으면 첫 점검 때 uname으로 알아낸다
            bad(fname, "host", name, f"os 값은 {OSES} 중 하나: {d.get('os')!r}")
        for k in ("credential", "sudo_credential"):
            chk(fname, "host", name, k, d.get(k), ID_RE)
        chk_ports(fname, "host", name, [d.get("port", 22)])
        inv.hosts[name] = Host(
            name=name, ip=str(d.get("ip")), os=str(d.get("os") or ""), port=int(d.get("port", 22) or 22),
            credential=d.get("credential"), sudo_credential=d.get("sudo_credential"),
            legacy_algos=bool(d.get("legacy_algos", False)), service_ip=d.get("service_ip"),
            group=str(d.get("group", "") or ""), memo=str(d.get("memo", "") or ""),
        )

    node_ids: set[str] = set()
    for fname, d in raw["services"]:
        sid = str(d.get("id", ""))
        if not ID_RE.match(sid):
            bad(fname, "service", sid, "id 형식 오류")
            continue
        if sid in node_ids:
            bad(fname, "service", sid, "중복된 id")
        node_ids.add(sid)
        if d.get("type") not in SVC_TYPES:
            bad(fname, "service", sid, f"type 값은 {SVC_TYPES} 중 하나: {d.get('type')!r}")
        chk(fname, "service", sid, "home", d.get("home"), PATH_RE)
        if d.get("match") is not None:
            try:
                re.compile(str(d["match"]))
            except re.error as e:
                bad(fname, "service", sid, f"match 정규식 오류: {e}")
        for k in ("log_files", "config_files"):
            for v in _tuple(d.get(k)):
                chk(fname, "service", sid, k, v, PATH_RE)
        chk(fname, "service", sid, "health_url", d.get("health_url"), URL_RE)
        chk(fname, "service", sid, "match", d.get("match"), MATCH_RE)
        ports = _tuple(d.get("ports"))
        chk_ports(fname, "service", sid, ports)
        db = None
        if d.get("db") is not None:
            dd = d["db"] if isinstance(d["db"], dict) else {}
            for k in ("credential", "sid", "dbname"):
                chk(fname, "service", sid, f"db.{k}", dd.get(k), ID_RE)
            if not dd.get("credential"):
                bad(fname, "service", sid, "db.credential 필요")
            env = dd.get("env") or {}
            for k, v in env.items():
                if not ENVKEY_RE.match(str(k)) or not ENVVAL_RE.match(str(v)):
                    bad(fname, "service", sid, f"db.env 값에 허용되지 않는 문자: {k}={v!r}")
            db = DbSpec(credential=str(dd.get("credential", "")), sid=dd.get("sid"), dbname=dd.get("dbname"),
                        port=dd.get("port"), env=tuple((str(k), str(v)) for k, v in env.items()))
        inv.services[sid] = Service(
            id=sid, host=str(d.get("host", "")), type=str(d.get("type", "")), ports=tuple(ports),
            home=d.get("home"), health_url=d.get("health_url"), log_files=_tuple(d.get("log_files")),
            config_files=_tuple(d.get("config_files")), purpose=str(d.get("purpose", "") or ""),
            connects_to=_tuple(d.get("connects_to")), match=d.get("match"), db=db,
        )

    for fname, d in raw["devices"]:
        did = str(d.get("id", ""))
        if not ID_RE.match(did):
            bad(fname, "device", did, "id 형식 오류")
            continue
        if did in node_ids:
            bad(fname, "device", did, "중복된 id")
        node_ids.add(did)
        if d.get("type") not in DEVICE_TYPES:
            bad(fname, "device", did, f"type 값은 {DEVICE_TYPES} 중 하나")
        for k in ("address", "vip"):
            chk(fname, "device", did, k, d.get(k), HOSTPORT_RE)
        inv.devices[did] = Device(id=did, type=str(d.get("type", "")), address=d.get("address"), vip=d.get("vip"),
                                  members=_tuple(d.get("members")), connects_to=_tuple(d.get("connects_to")))

    for fname, d in raw["domains"]:
        name = str(d.get("name", ""))
        if not DOMAIN_RE.match(name):
            bad(fname, "domain", name, "name 형식 오류")
            continue
        for ip in _tuple(d.get("expect_ip")):
            if not _is_ip(ip):
                bad(fname, "domain", name, f"expect_ip 형식 오류: {ip!r}")
        if d.get("dns_server") is not None and not _is_ip(d.get("dns_server")):
            bad(fname, "domain", name, "dns_server 형식 오류")
        chk(fname, "domain", name, "url_path", d.get("url_path", "/"), URLPATH_RE)
        inv.domains[name] = Domain(name=name, entry=str(d.get("entry", "")), was=tuple(str(x) for x in _tuple(d.get("was"))),
                                   expect_ip=tuple(str(x) for x in _tuple(d.get("expect_ip"))),
                                   url_path=str(d.get("url_path", "/") or "/"),
                                   dns_server=d.get("dns_server"), probe_from=d.get("probe_from"),
                                   title=str(d.get("title", "") or ""), env=str(d.get("env", "") or ""))

    # 참조 무결성
    for s in inv.services.values():
        if s.host not in inv.hosts:
            errs.append(f"service '{s.id}': 없는 host 참조: {s.host}")
        for t in s.connects_to:
            if t not in node_ids:
                errs.append(f"service '{s.id}': connects_to에 없는 대상: {t}")
    for dv in inv.devices.values():
        for t in dv.connects_to:
            if t not in node_ids:
                errs.append(f"device '{dv.id}': connects_to에 없는 대상: {t}")
        for m in dv.members:
            if m not in inv.services:
                errs.append(f"device '{dv.id}': members에 없는 서비스: {m}")
    for dm in inv.domains.values():
        if not dm.entry and not dm.was:
            continue  # 연결된 WEB·WAS가 없는 서비스: 목록에만 있다
        if dm.entry not in node_ids:
            errs.append(f"domain '{dm.name}': entry에 없는 대상: {dm.entry}")
            continue
        seen, queue = set(), [dm.entry]
        while queue:  # entry에서 닿는 노드(연결이 잘못돼 있어도 멈추도록 존재하는 노드만 따라간다)
            n = queue.pop()
            if n in seen or n not in node_ids:
                continue
            seen.add(n)
            queue += list(inv.next_nodes(n))
        for w in dm.was:
            if w not in inv.services:
                errs.append(f"domain '{dm.name}': was에 없는 서비스: {w}")
            elif w not in seen:
                errs.append(f"domain '{dm.name}': was '{w}'가 entry({dm.entry})에서 연결되지 않음")
        if dm.probe_from and dm.probe_from not in inv.hosts:
            errs.append(f"domain '{dm.name}': probe_from에 없는 호스트: {dm.probe_from}")
    return inv, errs


def _parse(dir: Path) -> tuple[Inventory, list[str]]:
    raw, errs = read_yaml_dir(dir)
    return _parse_items(raw, errs)


def check_inventory(dir: Path) -> list[str]:
    if not Path(dir).is_dir() or not _yaml_files(Path(dir)):
        return [f"인벤토리 폴더가 없거나 YAML 파일이 없습니다: {dir}"]
    return _parse(Path(dir))[1]


def load_inventory(dir: Path) -> Inventory:
    inv, errs = _parse(Path(dir))
    if errs:
        raise InventoryError(errs)
    return inv
