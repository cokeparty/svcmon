import json

import pytest

from conftest import CHECKS, FIX, ROOT, copy_tree
from fakes import ALL_OK, FakeExecutor
from darkfish.web import App, handle, scheduler_tick

H = {"Host": "127.0.0.1:8700", "X-Darkfish": "1", "Content-Type": "application/json"}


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
    names = [x["name"] for x in handle(demo_app, "GET", "/api/domains", H, b"")[1]["domains"]]
    assert "minwon.demo.local" in names and "board.demo.local" in names
    st, d, _ = handle(demo_app, "POST", "/api/diagnose", H, j({"domain": "minwon.demo.local"}))
    assert st == 200 and d["cause"]["node"] == "was02-portal" and d["steps"][0]["kind"] == "dns"
    assert "firewalld(public 존)에 8629/tcp 허용 없음" in d["cause"]["summary"]


def test_demo_shared_nginx_scope_and_fw_cases(demo_app):
    d = handle(demo_app, "POST", "/api/diagnose", H, j({"domain": "board.demo.local"}))[1]
    nodes = {s["node"] for s in d["steps"]}
    assert "was22-board" in nodes and "was21-main" not in nodes and "db21-pg" not in nodes
    edges = handle(demo_app, "POST", "/api/links/run", H, b"{}")[1]["edges"]
    verdicts = {e["fw"]["verdict"] for e in edges if e.get("fw")}
    assert {"fw_blocked", "fw_open"} <= verdicts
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
    from darkfish import assets
    assert assets.apply(unlocked_app.store, {"hosts": [{"name": "new01", "ip": "10.9.9.9", "os": "linux"}]})["errors"] == []
    handle(unlocked_app, "GET", "/api/status", H, b"")
    assert "new01" in unlocked_app.inv.hosts


def test_demo_status(demo_app):
    rep = handle(demo_app, "POST", "/api/status/run", H, b"{}")[1]
    assert rep["summary"]["warn"] >= 1 and rep["summary"]["fail"] >= 1


def test_memo_shows_immediately(unlocked_app):
    from darkfish import assets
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


def test_assets_get_and_post(unlocked_app):
    a = handle(unlocked_app, "GET", "/api/assets", H, b"")[1]
    assert {h["name"] for h in a["hosts"]} == {"was01", "db01", "web01", "web02"} and a["errors"] == []
    st, r, _ = handle(unlocked_app, "POST", "/api/assets", H, j({"hosts": [{"name": "was01", "memo": "메모2"}]}))
    assert st == 200 and r["updated"] == 1
    assert next(h for h in handle(unlocked_app, "GET", "/api/assets", H, b"")[1]["hosts"] if h["name"] == "was01")["memo"] == "메모2"


def test_assets_post_rejects_invalid(unlocked_app):
    st, r, _ = handle(unlocked_app, "POST", "/api/assets", H, j({"hosts": [{"name": "was01", "ip": "bad"}]}))
    assert st == 400 and r["errors"] and "ip" in r["error"]


def test_assets_post_needs_unlock(app):
    assert handle(app, "POST", "/api/assets", H, j({"hosts": [{"name": "was01", "memo": "x"}]}))[0] == 423


def test_assets_show_status_facts_version_and_credtest(unlocked_app):
    handle(unlocked_app, "POST", "/api/status/run", H, b"{}")
    unlocked_app.store.put_result("facts", "was01", "ok", {"os": "SunOS 5.10", "tomcat": {"/app/tomcat_portal": "9.0.80"}, "java": {}})
    unlocked_app.store.put_result("credtest", "was01", "ok", {"result": "ok", "credential": "sol-ssh"})
    a = handle(unlocked_app, "GET", "/api/assets", H, b"")[1]
    was01 = next(h for h in a["hosts"] if h["name"] == "was01")
    assert was01["status"] == "ok" and was01["facts"]["os"] == "SunOS 5.10" and was01["cred_test"]["result"] == "ok"
    assert next(s for s in a["services"] if s["id"] == "was01-portal")["version"] == "9.0.80"


def test_export(unlocked_app):
    assert {h["name"] for h in handle(unlocked_app, "GET", "/api/export", H, b"")[1]["hosts"]} >= {"was01"}


def test_map_includes_unchecked_declared_edges(unlocked_app):
    m = handle(unlocked_app, "GET", "/api/map", H, b"")[1]
    ids = {n["id"] for n in m["nodes"]}
    assert {"was01-portal", "db01-tibero", "waf-ext", "l4-minwon"} <= ids
    n = next(x for x in m["nodes"] if x["id"] == "was01-portal")
    assert n["host"] == "was01" and n["ip"] == "10.1.2.11" and n["group"] == "민원업무" and n["kind"] == "service"
    e = next(x for x in m["edges"] if x["src"] == "was01-portal" and x["dst"] == "db01-tibero")
    assert e["state"] == "unknown" and e["declared"] is True


def test_map_fingerprint_stable_when_only_ts_changes(unlocked_app):
    unlocked_app.store.put_result("edge", "was01-portal>db01-tibero", "ok", {"src": "was01-portal", "dst": "db01-tibero",
                                  "declared": True, "observed": True, "probe": "ok", "state": "ok", "reason": "", "fw": None})
    f1 = handle(unlocked_app, "GET", "/api/map", H, b"")[1]["fingerprint"]
    unlocked_app.store.put_result("edge", "was01-portal>db01-tibero", "ok", {"src": "was01-portal", "dst": "db01-tibero",
                                  "declared": True, "observed": True, "probe": "ok", "state": "ok", "reason": "", "fw": None})
    assert handle(unlocked_app, "GET", "/api/map", H, b"")[1]["fingerprint"] == f1
    unlocked_app.store.put_result("edge", "was01-portal>db01-tibero", "broken", {"src": "was01-portal", "dst": "db01-tibero",
                                  "declared": True, "observed": False, "probe": "timeout", "state": "broken", "reason": "x", "fw": None})
    m = handle(unlocked_app, "GET", "/api/map", H, b"")[1]
    assert m["fingerprint"] != f1
    assert next(x for x in m["edges"] if x["src"] == "was01-portal")["state"] == "broken"


def test_credentials_import_csv_and_hosts(unlocked_app):
    st, r, _ = handle(unlocked_app, "POST", "/api/credentials/import", H,
                      j({"csv": "name,user,password\nops-ssh,hong,p1\nsol-ssh,kim,p2\n,,\n"}))
    assert st == 200 and r["saved"] == 2
    items = {i["name"]: i for i in handle(unlocked_app, "GET", "/api/credentials", H, b"")[1]["items"]}
    assert items["ops-ssh"]["user"] == "hong" and set(items["ops-ssh"]["hosts"]) == {"db01", "web01", "web02"}
    assert "p1" not in json.dumps(items)
    assert handle(unlocked_app, "POST", "/api/credentials/import", H, j({"csv": "name,user\nx,y\n"}))[1]["saved"] == 1


def test_credentials_test_records_result(unlocked_app):
    handle(unlocked_app, "POST", "/api/credentials", H, j({"name": "ops-ssh", "user": "u", "password": "p"}))
    handle(unlocked_app, "POST", "/api/credentials/test", H, j({"name": "ops-ssh"}))
    assert unlocked_app.store.latest("credtest")["db01"]["status"] == "ok"


def test_state_setup_counts(app):
    s = handle(app, "GET", "/api/state", H, b"")[1]["setup"]
    assert s == {"vault": False, "assets": 4, "credentials": None, "tested": False}


def test_last_diagnose_result(unlocked_app):
    assert handle(unlocked_app, "GET", "/api/diagnose?domain=minwon.example.go.kr", H, b"")[1] == {"result": None, "ts": None}
    unlocked_app.store.put_result("diagnose", "minwon.example.go.kr", "ok", {"steps": [], "cause": None})
    r = handle(unlocked_app, "GET", "/api/diagnose?domain=minwon.example.go.kr", H, b"")[1]
    assert r["result"] == {"steps": [], "cause": None} and r["ts"]


def test_review_lists_unregistered_and_undeclared_then_hides_added(unlocked_app):
    from fakes import rec
    st = unlocked_app.store
    st.put_result("discover", "last", "ok", {"drafts": [
        {"id": "was01-tomcat-2", "host": "was01", "type": "tomcat", "home": "/app/tomcat_new", "ports": [8180]},
        {"id": "was01-tomcat", "host": "was01", "type": "tomcat", "home": "/app/tomcat_portal", "ports": [8080]}]})
    st.put_result("edge", "host:web01>db01-tibero", "undeclared", {"src": "host:web01", "dst": "db01-tibero", "declared": False,
                  "observed": True, "probe": "skipped", "state": "undeclared", "reason": "자산에 없는 연결", "fw": None})
    st.put_result("links_suggest", "last", "ok", {"suggestions": [
        {"src": "web02-nginx", "target": "db01-tibero", "from_file": "/etc/nginx/nginx.conf"},
        {"src": "web02-nginx", "target": "10.9.9.9:80", "from_file": "/etc/nginx/nginx.conf", "unknown": True}]})
    r = handle(unlocked_app, "GET", "/api/review", H, b"")[1]
    assert [s["home"] for s in r["services"]] == ["/app/tomcat_new"]
    conns = {(c["src"], c["dst"]) for c in r["connections"]}
    assert ("host:web01", "db01-tibero") in conns and ("web02-nginx", "db01-tibero") in conns
    web01 = next(c for c in r["connections"] if c["src"] == "host:web01")
    assert web01["candidates"] == ["web01-nginx"] and web01["why"] == "실제 연결이 보임"
    assert r["unknown_targets"] == [{"src": "web02-nginx", "target": "10.9.9.9:80", "from_file": "/etc/nginx/nginx.conf"}]
    assert r["count"] == 3
    # 연결을 자산에 넣으면 목록에서 빠진다
    handle(unlocked_app, "POST", "/api/assets", H, j({"services": [{"id": "web01-nginx", "connects_to": ["was01-portal", "db01-tibero"]}]}))
    r = handle(unlocked_app, "GET", "/api/review", H, b"")[1]
    assert ("host:web01", "db01-tibero") not in {(c["src"], c["dst"]) for c in r["connections"]}


def test_review_ignore(unlocked_app):
    unlocked_app.store.put_result("discover", "last", "ok", {"drafts": [
        {"id": "was01-tomcat-2", "host": "was01", "type": "tomcat", "home": "/app/tomcat_new", "ports": [8180]}]})
    r = handle(unlocked_app, "GET", "/api/review", H, b"")[1]
    key = r["services"][0]["key"]
    assert handle(unlocked_app, "POST", "/api/review/ignore", H, j({"key": key}))[0] == 200
    assert handle(unlocked_app, "GET", "/api/review", H, b"")[1]["services"] == []


def test_discover_and_links_results_are_kept(unlocked_app):
    from fakes import rec
    unlocked_app.executor = FakeExecutor(ALL_OK, by_script={("was01", "owners"): rec(("owner", 8080, 2101))})
    handle(unlocked_app, "POST", "/api/discover", H, j({"hosts": ["was01"]}))
    assert unlocked_app.store.latest("discover")["last"]["detail"]["drafts"]
    handle(unlocked_app, "POST", "/api/links/run", H, b"{}")
    assert "suggestions" in unlocked_app.store.latest("links_suggest")["last"]["detail"]


def test_demo_review_finds_extra_tomcat_and_connection(demo_app):
    handle(demo_app, "POST", "/api/discover", H, j({"hosts": ["was31"]}))
    handle(demo_app, "POST", "/api/links/run", H, b"{}")
    r = handle(demo_app, "GET", "/api/review", H, b"")[1]
    assert [s["home"] for s in r["services"]] == ["/app/was31-batch"] and r["services"][0]["ports"] == [8180]
    assert {(c["src"], c["dst"]) for c in r["connections"]} >= {("host:was31", "db51-tibero")}


def test_host_account_reuses_same_credentials(unlocked_app):
    st, r, _ = handle(unlocked_app, "POST", "/api/hosts/account", H, j({"hosts": ["was01", "db01"], "user": "svc", "password": "p1"}))
    assert st == 200 and r["credential"] == "acct-svc" and r["sudo_credential"] is None
    r2 = handle(unlocked_app, "POST", "/api/hosts/account", H, j({"hosts": ["web01"], "user": "svc", "password": "p1"}))[1]
    assert r2["credential"] == "acct-svc"
    r3 = handle(unlocked_app, "POST", "/api/hosts/account", H,
                j({"hosts": ["web02"], "user": "svc", "password": "other", "sudo_password": "root-pw"}))[1]
    assert r3["credential"] == "acct-svc-2" and r3["sudo_credential"] == "acct-svc-3"
    hosts = {h["name"]: h for h in handle(unlocked_app, "GET", "/api/assets", H, b"")[1]["hosts"]}
    assert hosts["was01"]["credential"] == "acct-svc" and hosts["web02"]["sudo_credential"] == "acct-svc-3"
    assert hosts["was01"]["account"] == {"user": "svc", "has_password": True, "sudo": False}
    assert hosts["web02"]["account"]["sudo"] is True
    assert unlocked_app.vault.get("acct-svc-3").password == "root-pw"


def test_host_account_validation(unlocked_app, app):
    assert handle(unlocked_app, "POST", "/api/hosts/account", H, j({"hosts": ["nohost"], "user": "a", "password": "b"}))[0] == 400
    assert handle(unlocked_app, "POST", "/api/hosts/account", H, j({"hosts": ["was01"], "user": "", "password": "b"}))[0] == 400


def test_host_account_needs_unlock(app):
    assert handle(app, "POST", "/api/hosts/account", H, j({"hosts": ["was01"], "user": "a", "password": "b"}))[0] == 423


def test_service_db_account(unlocked_app):
    st, r, _ = handle(unlocked_app, "POST", "/api/services/account", H, j({"service": "db01-tibero", "user": "ro", "password": "x"}))
    assert st == 200 and r["credential"] == "db-ro"
    svc = next(s for s in handle(unlocked_app, "GET", "/api/assets", H, b"")[1]["services"] if s["id"] == "db01-tibero")
    assert svc["db"]["credential"] == "db-ro" and svc["db"]["env"]["TB_SID"] == "TIBERO" and svc["account"]["user"] == "ro"
    assert handle(unlocked_app, "POST", "/api/services/account", H, j({"service": "web01-nginx", "user": "a", "password": "b"}))[0] == 400


def test_host_test_records_result(unlocked_app):
    handle(unlocked_app, "POST", "/api/hosts/account", H, j({"hosts": ["db01"], "user": "u", "password": "p"}))
    unlocked_app.executor = FakeExecutor(ALL_OK)  # 자산이 바뀌면 실행기를 새로 만들므로 시험용 가짜를 다시 끼운다
    r = handle(unlocked_app, "POST", "/api/hosts/test", H, j({"host": "db01"}))[1]
    assert r["result"] == "ok" and unlocked_app.store.latest("credtest")["db01"]["status"] == "ok"
    assert handle(unlocked_app, "POST", "/api/hosts/test", H, j({"host": "nohost"}))[0] == 400


def test_lock(unlocked_app):
    assert handle(unlocked_app, "POST", "/api/lock", H, b"{}")[0] == 200
    assert handle(unlocked_app, "GET", "/api/state", H, b"")[1]["locked"] is True
