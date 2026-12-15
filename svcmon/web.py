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
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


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

    def need_unlocked(self) -> None:
        if self.vault is None:
            raise ApiError(423, "잠겨 있습니다. 마스터 비밀번호로 잠금을 푸세요")
        if self.inv is None:
            raise ApiError(409, "자산 오류: " + "; ".join(self.inv_errors[:5]) if self.inv_errors else "등록된 자산이 없습니다")

    def run_light_now(self) -> dict:
        self.need_unlocked()
        with self.check_lock:
            return run_light(self.inv, self.executor, self.store, self.checks_dir, self.probe_mod)

    def run_links_now(self) -> dict:
        from .links import run_links
        self.need_unlocked()
        with self.check_lock:
            self.last_links = run_links(self.inv, self.executor, self.store, self.checks_dir, self.probe_mod)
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
    return {"locked": app.locked, "first_run": not app.vault_path.exists(), "demo": app.demo,
            "inventory_errors": app.inv_errors}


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
    return {"ts": ts, "edges": edges, "suggestions": (app.last_links or {}).get("suggestions", [])}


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
    return {"drafts": drafts, "unregistered": new}


@route("GET", "/api/domains")
def _domains(app, body, q, m):
    last = app.store.latest("diagnose")
    doms = app.inv.domains.values() if app.inv else []
    out = []
    for d in doms:
        x = last.get(d.name)
        cause = (x or {}).get("detail", {}).get("cause") or {}
        out.append({"name": d.name, "entry": d.entry, "was": list(d.was), "expect_ip": list(d.expect_ip), "url_path": d.url_path,
                    "last": {"status": x["status"], "ts": x["ts"], "cause_node": cause.get("node"),
                             "cause_summary": cause.get("summary")} if x else None})
    return {"domains": out}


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
    app.need_unlocked()
    refs = _cred_refs(app)
    names = app.vault.names()
    items = [{"name": n, **app.vault.info(n), "refs": refs.get(n, 0)} for n in names]
    return {"items": items, "missing_names": sorted(n for n in refs if n not in names)}


@route("POST", "/api/credentials")
def _cred_set(app, body, q, m):
    app.need_unlocked()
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
    app.need_unlocked()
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
    if method == "POST" and hdr.get("x-svcmon") != "1":
        return 403, {"error": "X-Svcmon 헤더 필요"}, "application/json"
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
                return e.status, {"error": str(e)}, "application/json"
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
    print(f"svcmon 대시보드: http://{host}:{port}  (중지: Ctrl+C)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
