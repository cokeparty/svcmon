import copy
from dataclasses import replace

import pytest

from conftest import CHECKS, FIX
from fakes import ALL_OK, DB_CREDS, FakeCreds, FakeExecutor, FakeProbe
from darkfish.diagnose import diagnose, order_nodes, pick_cause
from darkfish.inventory import load_inventory
from darkfish.model import Host, Service
from darkfish.store import Store

INV = load_inventory(FIX / "inv_ok")
DOMAIN = "minwon.example.go.kr"

INV_IIS = copy.deepcopy(INV)
INV_IIS.hosts["iis01"] = Host("iis01", "10.1.4.5", "windows")
INV_IIS.services["iis01-web"] = Service("iis01-web", "iis01", "iis", ports=(80,), connects_to=("was01-portal",))
INV_IIS.devices["l4-minwon"] = replace(INV.devices["l4-minwon"], members=("iis01-web",))

INV_JUMP = copy.deepcopy(INV)
INV_JUMP.hosts["jump01"] = Host("jump01", "10.1.9.9", "linux", credential="ops-ssh")
INV_JUMP.domains[DOMAIN] = replace(INV.domains[DOMAIN], probe_from="jump01")


@pytest.fixture
def run_diag(tmp_path):
    def run(ex=None, probe=None, inv=INV, domain=DOMAIN, deadline=60.0):
        return diagnose(inv, ex or FakeExecutor(results=ALL_OK), Store(tmp_path / "d.db"),
                        FakeCreds(DB_CREDS), CHECKS, domain, probe_mod=probe or FakeProbe(resolve=["203.0.113.10"]),
                        deadline=deadline)
    return run


def step(d, node):
    return next(s for s in d["steps"] if s["node"] == node)


def test_order_nodes_follows_graph_and_members():
    assert order_nodes(INV, "waf-ext") == ["waf-ext", "l4-minwon", "web01-nginx", "web02-nginx", "was01-portal", "db01-tibero"]


def test_pick_cause_first_fail():
    from darkfish.diagnose import Step
    s = [Step("a", "dns", "ok", "", [], 0), Step("b", "web", "warn", "", [], 0), Step("c", "was", "fail", "x", [], 0),
         Step("d", "db", "fail", "y", [], 0)]
    assert pick_cause(s).node == "c"
    assert pick_cause(s[:2]) is None


def test_dns_mismatch_is_cause(run_diag):
    d = run_diag(probe=FakeProbe(resolve=["9.9.9.9"]))
    assert d["cause"]["kind"] == "dns" and "203.0.113.10" in d["cause"]["summary"]


def test_was_to_db_timeout_is_cause_and_all_steps_run(run_diag):
    d = run_diag(ex=FakeExecutor(results=ALL_OK, by_script={("was01", "tcpprobe"): "tcp\t10.1.3.21\t8629\ttimeout\n"}))
    assert d["cause"]["node"] == "was01-portal" and "방화벽" in d["cause"]["summary"]
    assert {s["node"] for s in d["steps"]} >= {"db01-tibero"}


def test_l4_vip_fail_members_ok(run_diag):
    d = run_diag(probe=FakeProbe(resolve=["203.0.113.10"], http={"10.1.0.10": None, "10.1.2.31": 200, "10.1.2.32": 200}))
    assert d["cause"]["node"] == "l4-minwon"


def test_windows_node_skips_outgoing(run_diag):
    d = run_diag(inv=INV_IIS)
    s = step(d, "iis01-web")
    assert s["status"] in ("ok", "warn") and any("출발지 점검 불가" in e for e in s["evidence"])


def test_probe_from_runs_entry_checks_remotely(run_diag):
    ex = FakeExecutor(results=ALL_OK, by_script={("jump01", "resolve"): "resolve\tminwon.example.go.kr\t203.0.113.10\n"})
    d = run_diag(ex=ex, inv=INV_JUMP)
    assert any(h == "jump01" and n == "resolve" for h, n, _ in ex.calls_summary)
    assert step(d, "dns")["status"] == "ok"


def test_log_patterns_reported(run_diag):
    ex = FakeExecutor(results=ALL_OK, by_script={("was01", "loggrep"): "log\t/app/t/logs/catalina.out\t12\tCannot get a connection\n"})
    assert any("Cannot get a connection" in e for e in step(run_diag(ex=ex), "was01-portal")["evidence"])


def test_host_down_is_cause(run_diag):
    from fakes import err
    d = run_diag(ex=FakeExecutor(results={**ALL_OK, "was01": err("timeout")}))
    assert d["cause"]["node"] == "was01-portal" and "접속" in d["cause"]["summary"]


def test_missing_db_credential_is_not_failure(tmp_path):
    d = diagnose(INV, FakeExecutor(results=ALL_OK), Store(tmp_path / "d.db"), FakeCreds({}), CHECKS,
                 DOMAIN, probe_mod=FakeProbe(resolve=["203.0.113.10"]))
    s = step(d, "db01-tibero")
    assert s["status"] == "warn" and "금고에 없습니다" in s["summary"]


def test_deadline_respected(run_diag):
    d = run_diag(ex=FakeExecutor(results=ALL_OK, delay=5), deadline=1.0)
    assert d["secs"] <= 1.5 and any(s["status"] == "skip" for s in d["steps"])


def test_unknown_domain(run_diag):
    with pytest.raises(KeyError):
        run_diag(domain="nope.example")


def test_broken_segment_gets_firewall_explanation(run_diag):
    from fakes import rec
    fwout = rec(("listen", "0.0.0.0", 8629), ("fw", "firewalld", "running"), ("fwzone", "public"), ("fwallow", "public", "22/tcp"))
    d = run_diag(ex=FakeExecutor(results=ALL_OK, by_script={("was01", "tcpprobe"): rec(("tcp", "10.1.3.21", 8629, "timeout")),
                                                           ("db01", "fwinfo"): fwout}))
    s = d["cause"]
    assert s["node"] == "was01-portal" and "firewalld(public 존)에 8629/tcp 허용 없음" in s["summary"]
    assert "확인 명령: sudo firewall-cmd --zone=public --list-all" in s["evidence"]


INV_SHARED = copy.deepcopy(INV)
INV_SHARED.hosts["was02"] = Host("was02", "10.1.2.12", "linux", credential="ops-ssh")
INV_SHARED.hosts["db02"] = Host("db02", "10.1.3.22", "linux", credential="ops-ssh")
INV_SHARED.services["was02-api"] = Service("was02-api", "was02", "tomcat", ports=(8080,), home="/app/api", connects_to=("db02-pg",))
INV_SHARED.services["db02-pg"] = Service("db02-pg", "db02", "postgres", ports=(5432,))
INV_SHARED.services["web01-nginx"] = replace(INV.services["web01-nginx"], connects_to=("was01-portal", "was02-api"))
INV_SHARED.domains[DOMAIN] = replace(INV.domains[DOMAIN], was=("was01-portal",))


def test_scope_excludes_sibling_was(run_diag):
    from darkfish.diagnose import scope_nodes
    assert scope_nodes(INV_SHARED, INV_SHARED.domains[DOMAIN]) == [
        "waf-ext", "l4-minwon", "web01-nginx", "web02-nginx", "was01-portal", "db01-tibero"]
    d = run_diag(inv=INV_SHARED)
    assert d["scoped"] is True and not {"was02-api", "db02-pg"} & {s["node"] for s in d["steps"]}
    assert not any("was02-api" in e for s in d["steps"] for e in s["evidence"])
    unscoped = replace(INV_SHARED.domains[DOMAIN], was=())
    assert "was02-api" in scope_nodes(INV_SHARED, unscoped)


def test_domain_was_must_be_reachable():
    from darkfish.inventory import parse_docs
    docs = {"hosts": [{"name": "h1", "ip": "10.0.0.1", "os": "linux"}],
            "services": [{"id": "web", "host": "h1", "type": "nginx", "connects_to": ["a"]},
                         {"id": "a", "host": "h1", "type": "tomcat", "home": "/a"},
                         {"id": "b", "host": "h1", "type": "tomcat", "home": "/b"}],
            "domains": [{"name": "x.local", "entry": "web", "was": ["a"]}]}
    assert parse_docs(docs)[1] == []
    docs["domains"][0]["was"] = ["b"]
    assert any("b" in e and "was" in e for e in parse_docs(docs)[1])
    docs["domains"][0]["was"] = ["zz"]
    assert parse_docs(docs)[1]


def test_domain_title_env_and_no_entry():
    # 회사 서비스 표: 서비스명·환경을 도메인에 둔다. "(연결 WAS 없음)"이면 진입점 없이도 등록된다
    from darkfish.diagnose import scope_nodes
    from darkfish.inventory import parse_docs
    docs = {"hosts": [{"name": "h1", "ip": "10.0.0.1"}],
            "services": [{"id": "a", "host": "h1", "type": "tomcat"}],
            "domains": [{"name": "hanuri.example.com", "title": "한우리협의회", "env": "PROD"},
                        {"name": "health.example.com", "title": "헬스PRO", "env": "PROD", "entry": "a", "was": ["a"]}]}
    inv, errs = parse_docs(docs)
    assert errs == []
    d = inv.domains["hanuri.example.com"]
    assert (d.title, d.env, d.entry) == ("한우리협의회", "PROD", "")
    assert scope_nodes(inv, d) == []
    docs["domains"][0]["was"] = ["a"]
    assert any("entry" in e for e in parse_docs(docs)[1])
