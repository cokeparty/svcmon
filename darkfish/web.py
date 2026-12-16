"""웹 API·정적 화면·5분 스케줄러. 127.0.0.1에서만 연다."""
from __future__ import annotations

import json
import mimetypes
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import dpapi, paths
from . import assets
from .inventory import ID_RE
from .light import run_light
from .scripts import Script, render
from .db import resolve_url
from .store import Store
from .vault import Credential, Vault, VaultCorrupt, WrongPassword

ALLOWED_HOSTS = {"127.0.0.1:8700", "localhost:8700"}
SWEEP_SECONDS = 300
MAX_BODY = 10 * 1024 * 1024


class ApiError(Exception):
    def __init__(self, status: int, msg: str, extra: dict | None = None):
        super().__init__(msg)
        self.status = status
        self.extra = extra or {}


class App:
    def __init__(self, app_dir: Path, demo: bool = False, data_dir: Path | None = None,
                 checks_dir: Path | None = None, port: int = 8700,
                 db_url: str | None = None):
        self.app_dir = Path(app_dir)
        self.demo = demo
        base = self.app_dir / "demo" if demo else self.app_dir
        self.yaml_dir = base / "inventory"  # 첫 실행 때 한 번 DB로 옮긴다
        self.drafts_dir = self.app_dir / "drafts"
        self.data_dir = Path(data_dir) if data_dir else self.app_dir / "data"
        self.checks_dir = Path(checks_dir) if checks_dir else self.app_dir / "checks"
        self.actions_dir = self.app_dir / "actions"
        prefix = "demo-" if demo else ""
        self.vault_path = self.data_dir / f"{prefix}vault.enc"
        self.local_key = self.data_dir / f"{prefix}local.key"
        self.store = Store(db_url or resolve_url(self.app_dir, self.data_dir, demo))
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.vault: Vault | None = None
        self.executor = None
        self.inv = None
        self.inv_errors: list[str] = []
        self.assets_rev = -1
        self.check_lock = threading.Lock()
        self.last_prune = 0.0
        self.last_links: dict | None = None
        if demo:
            from .demo import DemoProbe
            self.probe_mod = DemoProbe(self.app_dir / "demo" / "outputs")
        else:
            from . import probe
            self.probe_mod = probe
        self.reload_inventory()
        self._auto_unlock()

    # 상태
    @property
    def locked(self) -> bool:
        return self.vault is None

    def reload_inventory(self) -> list[str]:
        mig = assets.migrate_yaml(self.store, self.yaml_dir)
        self.assets_rev = self.store.assets_rev()
        inv, errs = assets.load(self.store)
        self.inv_errors = (mig or {}).get("errors") or errs
        self.inv = inv if not self.inv_errors else None
        if self.inv is not None and self.vault is not None:
            self._make_executor()
        return self.inv_errors

    def maybe_reload(self) -> None:
        """CLI 가져오기처럼 다른 곳에서 자산을 바꿨으면 다시 읽는다."""
        if self.store.assets_rev() != self.assets_rev:
            self.reload_inventory()

    def _make_executor(self) -> None:
        if self.inv is None:
            return
        if self.demo:
            from .demo import DemoExecutor
            self.executor = DemoExecutor(self.app_dir / "demo" / "outputs")
        else:
            from .ssh import Executor
            self.executor = Executor(self.inv, self.vault, known_hosts=self.data_dir / "known_hosts")

    def _auto_unlock(self) -> None:
        if self.local_key.is_file() and self.vault_path.is_file():
            try:
                self.vault = Vault.open_with_key(self.vault_path, dpapi.unprotect(self.local_key.read_bytes()))
                self._make_executor()
            except (OSError, WrongPassword, VaultCorrupt):
                self.vault = None

    def setup(self, master: str) -> None:
        if self.vault_path.exists():
            raise ApiError(409, "금고가 이미 있습니다")
        if not master:
            raise ApiError(400, "마스터 비밀번호를 입력하세요")
        self.vault = Vault.create(self.vault_path, master)
        self._make_executor()

    def unlock(self, master: str, remember: bool) -> None:
        if not self.vault_path.exists():
            raise ApiError(404, "금고가 없습니다. 먼저 마스터 비밀번호를 정하세요")
        try:
            self.vault = Vault.open(self.vault_path, master)
        except WrongPassword:
            raise ApiError(401, "마스터 비밀번호가 틀렸습니다")
        except VaultCorrupt as e:
            raise ApiError(500, f"금고 파일이 손상됐습니다: {e}")
        self._remember(remember)
        self._make_executor()

    def _remember(self, remember: bool) -> None:
        if remember:
            self.local_key.parent.mkdir(parents=True, exist_ok=True)
            self.local_key.write_bytes(dpapi.protect(self.vault.key))
        else:
            self.local_key.unlink(missing_ok=True)

    def need_vault(self) -> None:
        if self.vault is None:
            raise ApiError(423, "잠겨 있습니다. 마스터 비밀번호로 잠금을 푸세요")

    def need_unlocked(self) -> None:
        if self.vault is None:
            raise ApiError(423, "잠겨 있습니다. 마스터 비밀번호로 잠금을 푸세요")
        if self.inv is None:
            raise ApiError(409, "자산 오류: " + "; ".join(self.inv_errors[:5]) if self.inv_errors else "등록된 자산이 없습니다")

    def run_light_now(self) -> dict:
        self.need_unlocked()
        with self.check_lock:
            rep = run_light(self.inv, self.executor, self.store, self.checks_dir, self.probe_mod)
        self.save_detected(rep)
        return rep

    def save_detected(self, rep: dict) -> None:
        """원본 자산에 없던 OS·톰캣 home을 점검으로 알아냈으면 자산에 채운다."""
        hosts = [{"name": n, "os": h["detected_os"]} for n, h in rep["hosts"].items() if h.get("detected_os")]
        svcs = [{"id": s, "home": v["detected_home"]} for s, v in rep["services"].items() if v.get("detected_home")]
        if hosts or svcs:
            assets.apply(self.store, {k: v for k, v in (("hosts", hosts), ("services", svcs)) if v})
            self.maybe_reload()

    def run_links_now(self) -> dict:
        from .links import run_links
        self.need_unlocked()
        with self.check_lock:
            self.last_links = run_links(self.inv, self.executor, self.store, self.checks_dir, self.probe_mod)
        self.store.put_result("links_suggest", "last", "ok", {"suggestions": self.last_links["suggestions"]})
        return self.last_links

    def run_facts_now(self) -> dict:
        from .facts import run_facts
        self.need_unlocked()
        r = run_facts(self.inv, self.executor, self.store, self.checks_dir)
        self.store.meta_set("last_facts", str(time.time()))
        return {"hosts": r}


# ---------- 라우트 ----------
ROUTES: list[tuple[str, re.Pattern, callable]] = []


def route(method: str, pattern: str):
    def deco(fn):
        ROUTES.append((method, re.compile(f"^{pattern}$"), fn))
        return fn
    return deco


@route("GET", "/api/state")
def _state(app: App, body, q, m):
    setup = {"vault": app.vault_path.exists(), "assets": len(app.store.assets_all()["hosts"]),
             "credentials": len(app.vault.names()) if app.vault else None,
             "tested": any(v["status"] == "ok" for v in app.store.latest("credtest").values())}
    return {"locked": app.locked, "first_run": not app.vault_path.exists(), "demo": app.demo,
            "inventory_errors": app.inv_errors, "setup": setup}


# ---------- 자산 ----------
@route("GET", "/api/assets")
def _assets(app, body, q, m):
    from .facts import service_version
    raw = app.store.assets_all()
    hosts_st, svc_st = app.store.latest("host"), app.store.latest("service")
    facts, credtest = app.store.latest("facts"), app.store.latest("credtest")
    for h in raw["hosts"]:
        n = h["name"]
        h["status"] = hosts_st[n]["detail"].get("status") if n in hosts_st else None
        h["overall"] = hosts_st[n]["status"] if n in hosts_st else None
        h["facts"] = facts[n]["detail"] if n in facts else None
        h["cred_test"] = {**credtest[n]["detail"], "ts": credtest[n]["ts"]} if n in credtest else None
    for s in raw["services"]:
        sid = s["id"]
        s["status"] = svc_st[sid]["status"] if sid in svc_st else None
        f = facts.get(s.get("host"), {}).get("detail")
        svc = app.inv.services.get(sid) if app.inv else None
        s["version"] = service_version(f, svc) if f and svc else ""
    def acct(name, sudo_name=None):
        if app.vault is None or not name or app.vault.get(name) is None:
            return None
        c = app.vault.get(name)
        return {"user": c.user, "has_password": bool(c.password or c.key_text), "sudo": bool(sudo_name)}
    for h in raw["hosts"]:
        h["account"] = acct(h.get("credential"), h.get("sudo_credential"))
    for s in raw["services"]:
        s["account"] = acct((s.get("db") or {}).get("credential"))
    return {**raw, "errors": app.inv_errors}


@route("POST", "/api/assets")
def _assets_post(app, body, q, m):
    app.need_vault()
    r = assets.apply(app.store, body, dry_run=bool(q.get("dry_run")))
    if r["errors"]:
        raise ApiError(400, r["errors"][0], extra={"errors": r["errors"]})
    app.maybe_reload()
    return r


@route("GET", "/api/export")
def _export(app, body, q, m):
    return assets.export(app.store)


@route("GET", "/api/map")
def _map(app, body, q, m):
    import hashlib
    from .links import declared_edges
    if app.inv is None:
        return {"nodes": [], "edges": [], "fingerprint": ""}
    inv = app.inv
    svc_st = app.store.latest("service")
    nodes = []
    for s in inv.services.values():
        h = inv.hosts[s.host]
        nodes.append({"id": s.id, "kind": "service", "type": s.type, "host": h.name, "ip": h.service_ip or h.ip, "ports": list(s.ports),
                      "group": h.group, "purpose": s.purpose, "status": svc_st[s.id]["status"] if s.id in svc_st else "unknown"})
    for d in inv.devices.values():
        nodes.append({"id": d.id, "kind": "device", "type": d.type, "host": "", "ip": d.vip or d.address or "",
                      "group": "", "purpose": "", "status": "unknown"})
    latest = app.store.latest("edge")
    edges, seen = [], set()
    for src, dst in declared_edges(inv):
        x = latest.get(f"{src}>{dst}", {}).get("detail")
        edges.append({"src": src, "dst": dst, "declared": True, "observed": bool(x and x.get("observed")),
                      "probe": x.get("probe") if x else "skipped", "state": x.get("state") if x else "unknown",
                      "reason": x.get("reason") if x else "아직 연결 점검 안 함", "fw": x.get("fw") if x else None})
        seen.add((src, dst))
    ids = {n["id"] for n in nodes}
    for x in (v["detail"] for v in latest.values()):
        src, dst = x.get("src", ""), x.get("dst", "")
        if (src, dst) in seen or x.get("declared") or dst not in ids:
            continue
        if src.startswith("host:") and src[5:] in inv.hosts and src not in ids:
            h = inv.hosts[src[5:]]
            nodes.append({"id": src, "kind": "host", "type": "host", "host": h.name, "ip": h.ip, "group": h.group,
                          "purpose": "", "status": "unknown"})
            ids.add(src)
        if src in ids:
            edges.append({k: x.get(k) for k in ("src", "dst", "declared", "observed", "probe", "state", "reason", "fw")})
    fp = hashlib.sha1(json.dumps([nodes, edges], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return {"nodes": nodes, "edges": edges, "fingerprint": fp}


@route("POST", "/api/setup")
def _setup(app, body, q, m):
    app.setup(str(body.get("password", "")))
    return {"ok": True}


@route("POST", "/api/unlock")
def _unlock(app, body, q, m):
    app.unlock(str(body.get("password", "")), bool(body.get("remember", False)))
    return {"ok": True}


@route("GET", "/api/status")
def _status(app, body, q, m):
    hosts = {k: {**v["detail"], "ts": v["ts"]} for k, v in app.store.latest("host").items()
             if app.inv is None or k in app.inv.hosts}
    services = {k: {**v["detail"], "ts": v["ts"]} for k, v in app.store.latest("service").items()
                if app.inv is None or k in app.inv.services}
    if app.inv is not None:  # 메모·용도처럼 사람이 고치는 값은 점검 결과가 아니라 지금 자산에서 읽는다
        for k, h in hosts.items():
            x = app.inv.hosts[k]
            h.update(memo=x.memo, group=x.group, ip=x.ip, os=x.os)
        for k, s in services.items():
            s.update(purpose=app.inv.services[k].purpose, host=app.inv.services[k].host)
    summary = {"ok": 0, "warn": 0, "fail": 0, "unknown": 0}
    for h in hosts.values():
        summary[h.get("overall", "unknown")] = summary.get(h.get("overall", "unknown"), 0) + 1
    ts = max([h["ts"] for h in hosts.values()], default=None)
    return {"ts": ts, "hosts": hosts, "services": services, "summary": summary}


@route("POST", "/api/status/run")
def _status_run(app, body, q, m):
    return app.run_light_now()


@route("POST", "/api/facts/run")
def _facts_run(app, body, q, m):
    return app.run_facts_now()


@route("GET", "/api/links")
def _links(app, body, q, m):
    nodes = set(app.inv.services) | set(app.inv.devices) if app.inv else set()
    rows = app.store.latest("edge")
    edges = [{**v["detail"], "ts": v["ts"]} for v in rows.values()
             if v["detail"].get("dst") in nodes and (v["detail"].get("src") in nodes or v["detail"].get("src", "").startswith("host:"))]
    ts = max([e["ts"] for e in edges], default=None)
    sug = app.store.latest("links_suggest").get("last")
    return {"ts": ts, "edges": edges, "suggestions": sug["detail"]["suggestions"] if sug else []}


@route("POST", "/api/links/run")
def _links_run(app, body, q, m):
    return app.run_links_now()


MAX_SCRIPT = 100 * 1024


@route("POST", "/api/requests")
def _req_new(app, body, q, m):
    from .approvals import submit_run
    app.need_unlocked()
    text = str(body.get("script", ""))
    targets = body.get("targets") or []
    if not text.strip() or len(text) > MAX_SCRIPT:
        raise ApiError(400, "스크립트가 비었거나 너무 큽니다(100KB 이하)")
    if not isinstance(targets, list) or not targets or any(t not in app.inv.hosts for t in targets):
        raise ApiError(400, "대상 서버 목록이 비었거나 인벤토리에 없는 서버가 있습니다")
    return submit_run(app.store, app.executor, app.checks_dir, text, [str(t) for t in targets],
                      bool(body.get("sudo")), str(body.get("actor") or "cli")[:20])


@route("GET", "/api/requests")
def _req_list(app, body, q, m):
    return {"requests": app.store.list_requests(q.get("status"))}


@route("GET", r"/api/requests/(\d+)")
def _req_get(app, body, q, m):
    r = app.store.get_request(int(m.group(1)))
    if r is None:
        raise ApiError(404, "없는 요청")
    return r


@route("POST", r"/api/requests/(\d+)/approve")
def _req_approve(app, body, q, m):
    from .approvals import approve
    app.need_unlocked()
    try:
        return approve(app.store, app.vault, app.executor, int(m.group(1)), str(body.get("password", "")))
    except WrongPassword:
        raise ApiError(401, "마스터 비밀번호가 틀렸습니다")
    except KeyError:
        raise ApiError(404, "없는 요청")
    except ValueError as e:
        raise ApiError(409, str(e))


@route("POST", r"/api/requests/(\d+)/reject")
def _req_reject(app, body, q, m):
    from .approvals import reject
    try:
        reject(app.store, int(m.group(1)))
    except KeyError:
        raise ApiError(404, "없는 요청")
    except ValueError as e:
        raise ApiError(409, str(e))
    return {"ok": True}


@route("POST", "/api/act")
def _act(app, body, q, m):
    from .approvals import act
    app.need_unlocked()
    sid = str(body.get("service", ""))
    if sid not in app.inv.services:
        raise ApiError(404, "없는 서비스")
    try:
        return act(app.inv, app.executor, app.store, app.checks_dir, app.actions_dir, str(body.get("action", "")), sid,
                   str(body.get("actor") or "web")[:20])
    except KeyError as e:
        raise ApiError(404, str(e))


@route("POST", "/api/discover")
def _discover(app, body, q, m):
    from .discover import discover, unregistered, write_drafts
    app.need_unlocked()
    hosts = body.get("hosts") or list(app.inv.hosts)
    if not isinstance(hosts, list) or any(h not in app.inv.hosts for h in hosts):
        raise ApiError(400, "자산에 없는 서버가 있습니다")
    drafts = discover(app.inv, app.executor, app.checks_dir, hosts, pfiles=bool(body.get("pfiles")))
    new = unregistered(app.inv, drafts)
    write_drafts(app.drafts_dir / "discovered.json", new)
    app.store.put_result("discover", "last", "ok", {"drafts": drafts})
    return {"drafts": drafts, "unregistered": new}


# ---------- 발견: 실제와 자산이 다른 곳 ----------
def _ignored(app) -> set[str]:
    return set(json.loads(app.store.meta_get("review_ignore") or "[]"))


@route("GET", "/api/review")
def _review(app, body, q, m):
    """서버에 떠 있는데 자산에 없는 서비스, 보이는데 선언되지 않은 연결. 자산에 넣거나 무시하면 빠진다."""
    from .discover import unregistered
    inv = app.inv
    out = {"services": [], "connections": [], "unknown_targets": [], "count": 0}
    if inv is None:
        return out
    ign = _ignored(app)
    d = app.store.latest("discover").get("last")
    if d:
        for s in unregistered(inv, d["detail"].get("drafts", [])):
            key = f"svc:{s['host']}:{s['type']}:{s.get('home') or ''}"
            if key not in ign and s["host"] in inv.hosts:
                out["services"].append({**s, "key": key, "ts": d["ts"]})
    seen = set()

    def add(src, dst, why):
        if dst not in inv.services and dst not in inv.devices:
            return
        if src.startswith("host:"):
            on = inv.services_on(src[5:]) if src[5:] in inv.hosts else []
            if not on or any(dst in s.connects_to for s in on):
                return
            cands = [s.id for s in on if s.id != dst]
        else:
            if src not in inv.services or dst in inv.next_nodes(src) or src == dst:
                return
            cands = [src]
        key = f"conn:{src}>{dst}"
        if key in ign or (src, dst) in seen or not cands:
            return
        seen.add((src, dst))
        out["connections"].append({"src": src, "dst": dst, "why": why, "candidates": cands, "key": key})

    for x in (v["detail"] for v in app.store.latest("edge").values()):
        if not x.get("declared") and x.get("observed"):
            add(x.get("src", ""), x.get("dst", ""), "실제 연결이 보임")
    sug = app.store.latest("links_suggest").get("last")
    for s in (sug["detail"]["suggestions"] if sug else []):
        if s.get("unknown"):
            out["unknown_targets"].append({"src": s["src"], "target": s["target"], "from_file": s["from_file"]})
        else:
            add(s["src"], s["target"], f"설정 파일 {s['from_file']}")
    out["count"] = len(out["services"]) + len(out["connections"])
    return out


@route("POST", "/api/review/ignore")
def _review_ignore(app, body, q, m):
    app.need_vault()
    key = str(body.get("key", ""))
    if not key.startswith(("svc:", "conn:")):
        raise ApiError(400, "무시할 항목이 아닙니다")
    ign = _ignored(app) | {key}
    app.store.meta_set("review_ignore", json.dumps(sorted(ign), ensure_ascii=False))
    return {"ok": True}


@route("GET", "/api/domains")
def _domains(app, body, q, m):
    last = app.store.latest("diagnose")
    doms = app.inv.domains.values() if app.inv else []
    out = []
    for d in doms:
        x = last.get(d.name)
        cause = (x or {}).get("detail", {}).get("cause") or {}
        out.append({"name": d.name, "title": d.title, "env": d.env, "entry": d.entry, "was": list(d.was), "expect_ip": list(d.expect_ip), "url_path": d.url_path,
                    "last": {"status": x["status"], "ts": x["ts"], "cause_node": cause.get("node"),
                             "cause_summary": cause.get("summary")} if x else None})
    return {"domains": out}


@route("GET", "/api/diagnose")
def _diagnose_last(app, body, q, m):
    x = app.store.latest("diagnose").get(str(q.get("domain", "")))
    return {"result": x["detail"] if x else None, "ts": x["ts"] if x else None}


@route("POST", "/api/diagnose")
def _diagnose(app, body, q, m):
    from .diagnose import diagnose
    app.need_unlocked()
    name = str(body.get("domain", "")).strip()
    if name not in app.inv.domains:
        raise ApiError(404, f"인벤토리(domains.yaml)에 없는 도메인입니다: {name}")
    return diagnose(app.inv, app.executor, app.store, app.vault, app.checks_dir, name, probe_mod=app.probe_mod)


@route("POST", "/api/db/run")
def _db_run(app, body, q, m):
    from dataclasses import asdict
    from .dbcheck import run_db
    app.need_unlocked()
    sid = str(body.get("service", ""))
    if sid not in app.inv.services or app.inv.services[sid].db is None:
        raise ApiError(404, "DB 설정이 있는 서비스가 아닙니다")
    r = asdict(run_db(app.inv, app.executor, app.vault, app.checks_dir, sid))
    app.store.put_result("db", sid, "ok" if r["login_ok"] else "fail", r)
    return r


@route("GET", "/api/events")
def _events(app, body, q, m):
    return {"events": app.store.events(q.get("target"), int(q.get("limit", 100)))}


def _cred_refs(app: App) -> dict[str, int]:
    refs: dict[str, int] = {}
    if app.inv is None:
        return refs
    for h in app.inv.hosts.values():
        for n in {h.credential, h.sudo_credential} - {None}:
            refs[n] = refs.get(n, 0) + 1
    for s in app.inv.services.values():
        if s.db:
            refs[s.db.credential] = refs.get(s.db.credential, 0) + 1
    return refs


@route("GET", "/api/credentials")
def _creds(app, body, q, m):
    app.need_vault()
    refs = _cred_refs(app)
    names = app.vault.names()
    inv = app.inv
    def users(n):
        if inv is None:
            return [], []
        return ([h.name for h in inv.hosts.values() if n in (h.credential, h.sudo_credential)],
                [s.id for s in inv.services.values() if s.db and s.db.credential == n])
    items = []
    for n in names:
        hs, ss = users(n)
        items.append({"name": n, **app.vault.info(n), "refs": refs.get(n, 0), "hosts": hs, "services": ss})
    return {"items": items, "missing_names": sorted(n for n in refs if n not in names)}


# ---------- 서버·DB 계정 (화면에서는 서버에 붙어 있고, 금고 항목 이름은 알아서 정한다) ----------
def _account_name(app, prefix: str, user: str, password: str) -> str:
    """같은 사용자·비밀번호 금고 항목이 있으면 그 이름, 없으면 새 이름으로 저장한다."""
    for n in app.vault.names():
        c = app.vault.get(n)
        if c and c.user == user and c.password == password and not c.key_text:
            return n
    base = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{prefix}-{user}")
    name, i = base, 1
    while app.vault.get(name) is not None:
        i += 1
        name = f"{base}-{i}"
    app.vault.set(name, Credential(user, password, None, None))
    return name


def _account_body(body) -> tuple[str, str]:
    user, pw = str(body.get("user") or "").strip(), str(body.get("password") or "")
    if not user or not pw:
        raise ApiError(400, "사용자와 비밀번호를 입력하세요")
    return user, pw


@route("POST", "/api/hosts/account")
def _host_account(app, body, q, m):
    app.need_vault()
    hosts = body.get("hosts") or []
    if not isinstance(hosts, list) or not hosts or app.inv is None or any(h not in app.inv.hosts for h in hosts):
        raise ApiError(400, "자산에 없는 서버가 있습니다")
    user, pw = _account_body(body)
    cred = _account_name(app, "acct", user, pw)
    sudo_pw = str(body.get("sudo_password") or "")
    sudo = _account_name(app, "acct", user, sudo_pw) if sudo_pw and sudo_pw != pw else None
    r = assets.apply(app.store, {"hosts": [{"name": h, "credential": cred, "sudo_credential": sudo} for h in hosts]})
    if r["errors"]:
        raise ApiError(400, r["errors"][0], extra={"errors": r["errors"]})
    for n in {cred, sudo} - {None}:
        if app.executor is not None:
            app.executor.unblock(n)
    app.maybe_reload()
    return {"credential": cred, "sudo_credential": sudo}


@route("POST", "/api/hosts/test")
def _host_test(app, body, q, m):
    """서버 패널의 연결 시험: 계정으로 접속해 본다(OS를 모르면 uname으로)."""
    app.need_unlocked()
    name = str(body.get("host", ""))
    if name not in app.inv.hosts:
        raise ApiError(400, "자산에 없는 서버입니다")
    h = app.inv.hosts[name]
    if h.credential:
        app.executor.unblock(h.credential)  # 사람이 직접 시험하는 것이므로 한 번 더 시도한다
    if h.os == "windows":
        result = "no_ssh"
    elif h.os:
        r = app.executor.run(name, render(PING, {}), False)
        result = "ok" if r.ok else r.error
    else:
        os, r = app.executor.detect_os(name)
        result = "ok" if os else r.error
        if os:
            assets.apply(app.store, {"hosts": [{"name": name, "os": os}]})
    app.store.put_result("credtest", name, "ok" if result == "ok" else "fail", {"result": result, "credential": h.credential})
    return {"result": result}


@route("POST", "/api/lock")
def _lock(app, body, q, m):
    app.vault = None
    app.executor = None
    return {"ok": True}


@route("POST", "/api/services/account")
def _service_account(app, body, q, m):
    app.need_vault()
    sid = str(body.get("service", ""))
    doc = next((s for s in app.store.assets_all()["services"] if s.get("id") == sid), None)
    if doc is None or doc.get("type") not in ("postgres", "oracle", "tibero"):
        raise ApiError(400, "DB 서비스가 아닙니다")
    user, pw = _account_body(body)
    cred = _account_name(app, "db", user, pw)
    r = assets.apply(app.store, {"services": [{"id": sid, "db": {**(doc.get("db") or {}), "credential": cred}}]})
    if r["errors"]:
        raise ApiError(400, r["errors"][0], extra={"errors": r["errors"]})
    app.maybe_reload()
    return {"credential": cred}


@route("POST", "/api/credentials/import")
def _cred_import(app, body, q, m):
    """name,user,password 열의 CSV 텍스트(머리줄 있음). 비밀번호는 금고에만 들어간다."""
    import csv
    import io
    app.need_vault()
    rows = list(csv.DictReader(io.StringIO(str(body.get("csv", "")))))
    if rows and "name" not in rows[0]:
        raise ApiError(400, "첫 줄은 name,user,password 머리줄이어야 합니다")
    saved = 0
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name:
            continue
        if not ID_RE.match(name):
            raise ApiError(400, f"이름은 영문·숫자·_.- 만 쓸 수 있습니다: {name}")
        old = app.vault.get(name)
        app.vault.set(name, Credential((r.get("user") or "").strip() or (old.user if old else ""),
                                       r.get("password") or (old.password if old else None),
                                       old.key_text if old else None, old.key_pass if old else None))
        if app.executor is not None:
            app.executor.unblock(name)
        saved += 1
    return {"saved": saved}


@route("POST", "/api/credentials")
def _cred_set(app, body, q, m):
    app.need_vault()
    name = str(body.get("name", ""))
    if not ID_RE.match(name):
        raise ApiError(400, "이름은 영문·숫자·_.- 만 쓸 수 있습니다")
    old = app.vault.get(name)
    keep = lambda k: body.get(k) or (getattr(old, k) if old else None)  # 빈 칸이면 기존 값 유지(쓰기 전용 화면)
    app.vault.set(name, Credential(str(body.get("user") or (old.user if old else "")),
                                   keep("password"), keep("key_text"), keep("key_pass")))
    if app.executor is not None:
        app.executor.unblock(name)  # 새로 저장했으니 인증 실패 차단을 푼다
    return {"ok": True}


@route("POST", "/api/credentials/delete")
def _cred_del(app, body, q, m):
    app.need_vault()
    app.vault.delete(str(body.get("name", "")))
    return {"ok": True}


PING = Script("ping", "any", False, "echo ok\n")


@route("POST", "/api/credentials/test")
def _cred_test(app, body, q, m):
    app.need_unlocked()
    name = str(body.get("name", ""))
    hosts = [h.name for h in app.inv.hosts.values() if h.credential == name and h.os != "windows"][:3]
    app.executor.unblock(name)  # 사람이 직접 시험하는 것이므로 한 번 더 시도한다
    res = app.executor.run_many([(h, render(PING, {}), False) for h in hosts])
    for r in res:  # 자산 화면의 "마지막 접속 시험" 열
        app.store.put_result("credtest", r.host, "ok" if r.ok else "fail", {"result": "ok" if r.ok else r.error, "credential": name})
    return {"results": {r.host: ("ok" if r.ok else r.error) for r in res}}


@route("POST", "/api/master")
def _master(app, body, q, m):
    app.need_unlocked()
    if not app.vault.check_master(str(body.get("old", ""))):
        raise ApiError(401, "현재 마스터 비밀번호가 틀렸습니다")
    new = str(body.get("new", ""))
    if not new:
        raise ApiError(400, "새 마스터 비밀번호를 입력하세요")
    app.vault.change_master(new)
    if app.local_key.is_file():
        app._remember(True)
    return {"ok": True}


@route("POST", "/api/hostkey/accept")
def _hostkey(app, body, q, m):
    app.need_unlocked()
    host = str(body.get("host", ""))
    if host not in app.inv.hosts:
        raise ApiError(404, "없는 서버")
    app.executor.accept_new_hostkey(host)
    return {"ok": True}


# ---------- 처리 ----------
def _static(path: str):
    rel = "index.html" if path == "/" else path[len("/static/"):]
    base = paths.static_dir().resolve()
    f = (base / rel).resolve()
    if base not in f.parents or not f.is_file():
        return 404, {"error": "없음"}, "application/json"
    ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype.endswith("javascript"):
        ctype += "; charset=utf-8"
    return 200, f.read_bytes(), ctype


def handle(app: App, method: str, path: str, headers: dict, body: bytes) -> tuple[int, dict | bytes, str]:
    hdr = {k.lower(): v for k, v in headers.items()}
    if hdr.get("host") not in app.allowed_hosts:
        return 403, {"error": "허용되지 않은 Host"}, "application/json"
    if method == "POST" and hdr.get("x-darkfish") != "1":
        return 403, {"error": "X-Darkfish 헤더 필요"}, "application/json"
    u = urlsplit(path)
    if method == "GET" and (u.path == "/" or u.path.startswith("/static/")):
        return _static(u.path)
    q = {k: v[-1] for k, v in parse_qs(u.query).items()}
    app.maybe_reload()
    for meth, rx, fn in ROUTES:
        mt = rx.match(u.path)
        if mt and meth == method:
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
                if not isinstance(data, dict):
                    raise ApiError(400, "JSON 객체가 필요합니다")
                return 200, fn(app, data, q, mt), "application/json"
            except ApiError as e:
                return e.status, {"error": str(e), **e.extra}, "application/json"
            except json.JSONDecodeError:
                return 400, {"error": "JSON 형식 오류"}, "application/json"
            except Exception as e:  # 서버가 죽지 않게 하고 원인은 응답에 남긴다(비밀 값은 다루지 않음)
                traceback.print_exc()
                return 500, {"error": f"{type(e).__name__}: {e}"}, "application/json"
    return 404, {"error": "없는 경로"}, "application/json"


def scheduler_tick(app: App) -> dict | None:
    app.maybe_reload()
    if app.locked or app.inv is None:
        return None
    rep = app.run_light_now()
    if time.time() - float(app.store.meta_get("last_facts") or 0) > 86400:
        app.run_facts_now()  # 버전 같은 자산 정보는 하루 한 번이면 충분
    if time.time() - app.last_prune > 86400:
        app.store.prune()
        app.last_prune = time.time()
    return rep


def _scheduler_loop(app: App, interval: int) -> None:
    while True:
        try:
            scheduler_tick(app)
        except Exception:
            traceback.print_exc()
        time.sleep(interval)


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def _do(self, method: str):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                self.send_error(413)
                return
            body = self.rfile.read(n) if n else b""
            status, payload, ctype = handle(app, method, self.path, dict(self.headers), body)
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype if isinstance(payload, bytes) else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._do("GET")

        def do_POST(self):
            self._do("POST")

        def log_message(self, *a):
            pass

    return Handler


def serve(app: App, host: str = "127.0.0.1", port: int = 8700, interval: int = SWEEP_SECONDS) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    threading.Thread(target=_scheduler_loop, args=(app, interval), daemon=True).start()
    print(f"darkfish 대시보드: http://{host}:{port}  (중지: Ctrl+C)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
