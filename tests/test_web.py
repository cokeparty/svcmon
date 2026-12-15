import json

import pytest

from conftest import CHECKS, FIX, ROOT, copy_tree
from fakes import ALL_OK, FakeExecutor
from svcmon.web import App, handle, scheduler_tick

H = {"Host": "127.0.0.1:8700", "X-Svcmon": "1", "Content-Type": "application/json"}


def j(d) -> bytes:
    return json.dumps(d).encode()


@pytest.fixture
def app(tmp_path):
    copy_tree(FIX / "inv_ok", tmp_path / "inventory")
    copy_tree(ROOT / "actions", tmp_path / "actions")
    return App(tmp_path, checks_dir=CHECKS)


@pytest.fixture
def unlocked_app(app):
    assert handle(app, "POST", "/api/setup", H, j({"password": "m"}))[0] == 200
    app.executor = FakeExecutor(ALL_OK)
    return app


@pytest.fixture
def demo_app(tmp_path):
    a = App(ROOT, demo=True, data_dir=tmp_path)
    handle(a, "POST", "/api/setup", H, j({"password": "demo"}))
    return a


def test_post_requires_header_and_host(app):
    assert handle(app, "POST", "/api/unlock", {"Host": "127.0.0.1:8700"}, b"{}")[0] == 403
    assert handle(app, "POST", "/api/unlock", {**H, "Host": "evil.com"}, b"{}")[0] == 403
    assert handle(app, "GET", "/api/state", {"Host": "evil.com:8700"}, b"")[0] == 403
    assert handle(app, "GET", "/api/state", {"Host": "localhost:8700"}, b"")[0] == 200


def test_setup_unlock_flow(app):
    assert handle(app, "GET", "/api/state", H, b"")[1]["first_run"] is True
    assert handle(app, "POST", "/api/setup", H, j({"password": "m"}))[0] == 200
    assert handle(app, "POST", "/api/setup", H, j({"password": "x"}))[0] == 409
    app.vault = None
    assert handle(app, "GET", "/api/state", H, b"")[1]["locked"] is True
    assert handle(app, "POST", "/api/unlock", H, j({"password": "x"}))[0] == 401
    assert handle(app, "POST", "/api/unlock", H, j({"password": "m", "remember": False}))[0] == 200
    assert handle(app, "GET", "/api/state", H, b"")[1]["locked"] is False


def test_remember_auto_unlocks(app, tmp_path):
    handle(app, "POST", "/api/setup", H, j({"password": "m"}))
    handle(app, "POST", "/api/unlock", H, j({"password": "m", "remember": True}))
    again = App(tmp_path, checks_dir=CHECKS)
    assert again.vault is not None
    handle(again, "POST", "/api/unlock", H, j({"password": "m", "remember": False}))
    assert App(tmp_path, checks_dir=CHECKS).vault is None


def test_locked_blocks_checks(app):
    assert handle(app, "POST", "/api/status/run", H, b"{}")[0] == 423
    assert scheduler_tick(app) is None


def test_status_run_and_get(unlocked_app):
    st, rep, _ = handle(unlocked_app, "POST", "/api/status/run", H, b"{}")
    assert st == 200 and rep["summary"]["ok"] == 4
    got = handle(unlocked_app, "GET", "/api/status", H, b"")[1]
    assert got["summary"] == rep["summary"] and "was01-portal" in got["services"]


def test_credentials_never_returned(unlocked_app):
    handle(unlocked_app, "POST", "/api/credentials", H, j({"name": "ops-ssh", "user": "hong", "password": "pw-zz"}))
    body = handle(unlocked_app, "GET", "/api/credentials", H, b"")[1]
    text = json.dumps(body)
    assert "pw-zz" not in text and '"refs"' in text
    item = next(i for i in body["items"] if i["name"] == "ops-ssh")
    assert item["refs"] == 3 and item["has_password"]
    assert set(body["missing_names"]) == {"sol-ssh", "tibero-ro"}


def test_credentials_keep_password_when_blank(unlocked_app):
    handle(unlocked_app, "POST", "/api/credentials", H, j({"name": "ops-ssh", "user": "hong", "password": "pw1"}))
    handle(unlocked_app, "POST", "/api/credentials", H, j({"name": "ops-ssh", "user": "kim", "password": ""}))
    c = unlocked_app.vault.get("ops-ssh")
    assert c.user == "kim" and c.password == "pw1"


def test_credentials_test_endpoint(unlocked_app):
    unlocked_app.executor = FakeExecutor({"web01": "ok\n"})
    handle(unlocked_app, "POST", "/api/credentials", H, j({"name": "ops-ssh", "user": "u", "password": "p"}))
    st, body, _ = handle(unlocked_app, "POST", "/api/credentials/test", H, j({"name": "ops-ssh"}))
    assert st == 200 and body["results"]["web01"] == "ok" and len(body["results"]) == 3
    assert unlocked_app.executor.unblocked == ["ops-ssh", "ops-ssh"]  # 저장 때 한 번, 시험 때 한 번 차단 해제


def test_master_change(unlocked_app):
    assert handle(unlocked_app, "POST", "/api/master", H, j({"old": "x", "new": "n"}))[0] == 401
    assert handle(unlocked_app, "POST", "/api/master", H, j({"old": "m", "new": "n"}))[0] == 200
    assert unlocked_app.vault.check_master("n")


def test_hostkey_accept(unlocked_app):
    assert handle(unlocked_app, "POST", "/api/hostkey/accept", H, j({"host": "was01"}))[0] == 200
    assert unlocked_app.executor.accepted == ["was01"]


def test_scheduler_tick_sweeps(unlocked_app):
    rep = scheduler_tick(unlocked_app)
    assert rep["summary"]["ok"] == 4


def test_unknown_route(app):
    assert handle(app, "GET", "/api/nope", H, b"")[0] == 404


def test_links_endpoints(demo_app):
    rep = handle(demo_app, "POST", "/api/links/run", H, b"{}")[1]
    states = {(e["src"], e["dst"]): e["state"] for e in rep["edges"]}
    assert states[("was02-portal", "db01-tibero")] == "broken"
    assert states[("host:was01", "db11-pg")] == "undeclared"  # 선언한 서비스가 없으면 출발지는 서버 노드
    assert states[("web02-nginx", "was02-portal")] == "idle"
    got = handle(demo_app, "GET", "/api/links", H, b"")[1]
    assert len(got["edges"]) == len(rep["edges"])
    assert any(s["target"] == "was11-hr" for s in got["suggestions"])


def test_db_run_endpoint(demo_app):
    assert "demo-db" in handle(demo_app, "POST", "/api/db/run", H, j({"service": "db01-tibero"}))[1]["error"]
    handle(demo_app, "POST", "/api/credentials", H, j({"name": "demo-db", "user": "ro", "password": "x"}))
    r = handle(demo_app, "POST", "/api/db/run", H, j({"service": "db01-tibero"}))[1]
    assert r["login_ok"] and r["sessions"]["10.10.2.21"] == 18 and r["lock_waits"] == 0
    assert handle(demo_app, "POST", "/api/db/run", H, j({"service": "web01-nginx"}))[0] == 404


def test_diagnose_endpoints(demo_app):
    assert handle(demo_app, "GET", "/api/domains", H, b"")[1]["domains"][0]["name"] == "minwon.demo.local"
    st, d, _ = handle(demo_app, "POST", "/api/diagnose", H, j({"domain": "minwon.demo.local"}))
    assert st == 200 and d["cause"]["node"] == "was02-portal" and d["steps"][0]["kind"] == "dns"
    assert handle(demo_app, "POST", "/api/diagnose", H, j({"domain": "nope.local"}))[0] == 404


def test_requests_flow(unlocked_app):
    unlocked_app.executor = FakeExecutor({"was01": "up 3 days\n"})
    st, r, _ = handle(unlocked_app, "POST", "/api/requests", H, j({"script": "uptime\n", "targets": ["was01"], "sudo": False}))
    assert st == 200 and r["status"] == "pending"
    assert handle(unlocked_app, "POST", "/api/requests", H, j({"script": "x", "targets": ["nohost"]}))[0] == 400
    assert [x["id"] for x in handle(unlocked_app, "GET", "/api/requests?status=pending", H, b"")[1]["requests"]] == [r["id"]]
    assert handle(unlocked_app, "POST", f"/api/requests/{r['id']}/approve", H, j({"password": "bad"}))[0] == 401
    done = handle(unlocked_app, "POST", f"/api/requests/{r['id']}/approve", H, j({"password": "m"}))[1]
    assert done["results"]["was01"]["out"] == "up 3 days\n"
    assert handle(unlocked_app, "GET", f"/api/requests/{r['id']}", H, b"")[1]["status"] == "done"
    assert handle(unlocked_app, "POST", f"/api/requests/{r['id']}/reject", H, b"{}")[0] == 409


def test_act_endpoint_and_scheduler_never_acts(unlocked_app):
    from fakes import WAS01_DUP, rec
    unlocked_app.executor = FakeExecutor({**ALL_OK, "was01": WAS01_DUP}, by_script={("was01", "owners"): rec(("owner", 8080, 2101))})
    rep = scheduler_tick(unlocked_app)
    assert rep["services"]["was01-portal"]["action"] == "dedupe-tomcat"
    assert not any(n == "killpids" for _, n, _ in unlocked_app.executor.calls_summary)
    r = handle(unlocked_app, "POST", "/api/act", H, j({"action": "dedupe-tomcat", "service": "was01-portal"}))[1]
    assert r["status"] == "done" and r["detail"]["pids"] == [2290]
    assert handle(unlocked_app, "POST", "/api/act", H, j({"action": "nope", "service": "was01-portal"}))[0] == 404


def test_discover_endpoint(unlocked_app):
    from fakes import rec
    unlocked_app.executor = FakeExecutor(ALL_OK, by_script={("was01", "owners"): rec(("owner", 8080, 2101))})
    r = handle(unlocked_app, "POST", "/api/discover", H, j({"hosts": ["was01"]}))[1]
    assert r["drafts"][0]["type"] == "tomcat" and r["unregistered"] == []
    assert (unlocked_app.drafts_dir / "discovered.json").is_file()
    assert handle(unlocked_app, "POST", "/api/discover", H, j({"hosts": ["nohost"]}))[0] == 400


def test_app_reloads_on_rev_change(unlocked_app):
    from svcmon import assets
    assert assets.apply(unlocked_app.store, {"hosts": [{"name": "new01", "ip": "10.9.9.9", "os": "linux"}]})["errors"] == []
    handle(unlocked_app, "GET", "/api/status", H, b"")
    assert "new01" in unlocked_app.inv.hosts


def test_demo_status(demo_app):
    rep = handle(demo_app, "POST", "/api/status/run", H, b"{}")[1]
    assert rep["summary"]["warn"] >= 1 and rep["summary"]["fail"] >= 1


def test_memo_shows_immediately(unlocked_app):
    from svcmon import assets
    handle(unlocked_app, "POST", "/api/status/run", H, b"{}")
    assert assets.apply(unlocked_app.store, {"hosts": [{"name": "was01", "memo": "새 메모"}],
                                             "services": [{"id": "was01-portal", "purpose": "새 용도"}]})["errors"] == []
    st = handle(unlocked_app, "GET", "/api/status", H, b"")[1]
    assert st["hosts"]["was01"]["memo"] == "새 메모" and st["services"]["was01-portal"]["purpose"] == "새 용도"


def test_facts_run_and_daily(unlocked_app):
    assert handle(unlocked_app, "POST", "/api/facts/run", H, b"{}")[0] == 200
    first = unlocked_app.store.meta_get("last_facts")
    scheduler_tick(unlocked_app)
    assert unlocked_app.store.meta_get("last_facts") == first  # 하루 안에는 다시 돌지 않는다


def test_domains_api_lists_last_cause(unlocked_app):
    unlocked_app.store.put_result("diagnose", "minwon.example.go.kr", "fail",
                                  {"cause": {"node": "was01-portal", "summary": "끊김"}, "steps": []})
    d = handle(unlocked_app, "GET", "/api/domains", H, b"")[1]["domains"][0]
    assert d["name"] == "minwon.example.go.kr" and d["entry"] == "waf-ext" and d["was"] == []
    assert d["last"]["status"] == "fail" and d["last"]["cause_node"] == "was01-portal" and d["last"]["ts"]
