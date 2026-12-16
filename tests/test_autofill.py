"""자산 원본에 OS·톰캣 경로가 없어도 점검이 돌고, 알아낸 값을 자산에 채운다."""
from conftest import CHECKS
from fakes import FakeExecutor, FakeProbe, ok, rec
from darkfish import assets
from darkfish.inventory import parse_docs
from darkfish.light import check_hosts, check_services, run_light
from darkfish.store import Store

DOCS = {"hosts": [{"name": "was9", "ip": "10.0.0.9"}],
        "services": [{"id": "was9-app", "host": "was9", "type": "tomcat", "ports": [8080]}]}
JAVA = "/usr/bin/java -Dcatalina.base=/app/{} org.apache.catalina.startup.Bootstrap start"


def inv_():
    inv, errs = parse_docs(DOCS)
    assert errs == []
    return inv


def test_os_and_home_optional():
    inv = inv_()
    assert inv.hosts["was9"].os == "" and inv.services["was9-app"].home is None


def test_os_detected_then_collect_runs():
    ex = FakeExecutor({"was9": rec(("proc", 100, 1, "tomcat", "1-00:00:00", "S", JAVA.format("app")), ("listen", "*", 8080))},
                      os={"was9": "linux"})
    hc = check_hosts(inv_(), ex, CHECKS, ["was9"])["was9"]
    assert hc.status == "ok" and hc.detected_os == "linux" and ("was9", "collect", False) in ex.calls_summary


def test_os_detect_failure_is_host_status():
    ex = FakeExecutor({}, os={"was9": None}, os_error="timeout")
    hc = check_hosts(inv_(), ex, CHECKS, ["was9"])["was9"]
    assert hc.status == "fail" and hc.error == "timeout"


def test_home_found_by_port_owner():
    out = rec(("proc", 100, 1, "tomcat", "1", "S", JAVA.format("a")), ("proc", 200, 1, "tomcat", "1", "S", JAVA.format("b")),
              ("listen", "*", 8080), ("listen", "*", 9090))
    ex = FakeExecutor({"was9": out}, by_script={("was9", "owners"): rec(("owner", 8080, 200), ("owner", 9090, 100))}, os={"was9": "linux"})
    inv = inv_()
    sc = check_services(inv, check_hosts(inv, ex, CHECKS, ["was9"]))["was9-app"]
    assert sc.status == "ok" and sc.detected_home == "/app/b" and sc.pids == [200]


def test_home_single_tomcat_without_owners():
    out = rec(("proc", 100, 1, "tomcat", "1", "S", JAVA.format("only")), ("listen", "*", 8080))
    ex = FakeExecutor({"was9": out}, by_script={("was9", "owners"): "owner_unavailable\n"}, os={"was9": "linux"})
    inv = inv_()
    assert check_services(inv, check_hosts(inv, ex, CHECKS, ["was9"]))["was9-app"].detected_home == "/app/only"


def test_home_ambiguous_is_unknown():
    out = rec(("proc", 100, 1, "tomcat", "1", "S", JAVA.format("a")), ("proc", 200, 1, "tomcat", "1", "S", JAVA.format("b")),
              ("listen", "*", 8080))
    ex = FakeExecutor({"was9": out}, by_script={("was9", "owners"): "owner_unavailable\n"}, os={"was9": "linux"})
    inv = inv_()
    sc = check_services(inv, check_hosts(inv, ex, CHECKS, ["was9"]))["was9-app"]
    assert sc.status == "unknown" and "톰캣 경로" in sc.reasons[0]


def test_app_saves_detected_values(tmp_path):
    from darkfish.web import App
    app = App(tmp_path, checks_dir=CHECKS)
    assert assets.apply(app.store, DOCS)["errors"] == []
    app.reload_inventory()
    app.setup("m")
    app.executor = FakeExecutor({"was9": rec(("proc", 100, 1, "tomcat", "1", "S", JAVA.format("app")), ("listen", "*", 8080))},
                                by_script={("was9", "owners"): rec(("owner", 8080, 100))}, os={"was9": "solaris10"})
    app.run_light_now()
    doc = assets.export(app.store)
    assert doc["hosts"][0]["os"] == "solaris10" and doc["services"][0]["home"] == "/app/app"


def test_home_unknown_port_not_owned_is_down():
    out = rec(("proc", 100, 1, "tomcat", "1", "S", JAVA.format("a")), ("listen", "*", 9090))
    ex = FakeExecutor({"was9": out}, by_script={("was9", "owners"): rec(("owner", 9090, 100))}, os={"was9": "linux"})
    inv = inv_()
    assert check_services(inv, check_hosts(inv, ex, CHECKS, ["was9"]))["was9-app"].status == "fail"


def test_other_checks_skip_hosts_with_unknown_os(tmp_path):
    from darkfish.facts import run_facts
    from darkfish.links import run_links
    ex = FakeExecutor({})
    run_facts(inv_(), ex, Store(tmp_path / "d.db"), CHECKS)
    run_links(inv_(), ex, Store(tmp_path / "e.db"), CHECKS, probe_mod=FakeProbe())
    assert ex.calls_summary == []
