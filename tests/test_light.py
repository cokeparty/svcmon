import pytest

from conftest import CHECKS, FIX, copy_tree, write
from fakes import WAS01_DUP, WAS01_OK, FakeExecutor, FakeProbe, err, ok, rec
from svcmon.inventory import load_inventory
from svcmon.light import check_hosts, check_services, run_light
from svcmon.store import Store

INV = load_inventory(FIX / "inv_ok")


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "d.db")


@pytest.fixture
def inv_with_iis(tmp_path):
    d = tmp_path / "inv"
    copy_tree(FIX / "inv_ok", d)
    write(d, "iis.yaml", "hosts:\n - {name: iis01, ip: 10.1.4.5, os: windows}\n"
                         "services:\n - {id: iis01-web, host: iis01, type: iis, ports: [443], health_url: 'https://10.1.4.5/'}\n")
    return load_inventory(d)


def test_light_end_to_end(store):
    ex = FakeExecutor({"was01": ok(WAS01_DUP), "db01": err("timeout"), "web01": err("nocred"), "web02": err("nocred")},
                      by_script={("was01", "owners"): rec(("owner", 8080, 2101))})
    rep = run_light(INV, ex, store, CHECKS, probe_mod=FakeProbe())
    assert rep["services"]["was01-portal"]["status"] == "warn"
    assert rep["hosts"]["db01"]["status"] == "fail" and rep["hosts"]["db01"]["error"] == "timeout"
    assert rep["services"]["db01-tibero"]["status"] == "unknown"
    assert rep["hosts"]["web01"]["status"] == "nocred"
    assert rep["summary"] == {"ok": 0, "warn": 1, "fail": 1, "unknown": 2}
    assert store.latest("service")["was01-portal"]["status"] == "warn"


def test_duplicate_triggers_owner_lookup_with_sudo():
    ex = FakeExecutor({"was01": ok(WAS01_DUP)}, by_script={("was01", "owners"): rec(("owner", 8080, 2101))})
    svcs = check_services(INV, check_hosts(INV, ex, CHECKS, ["was01"]))
    assert ("was01", "owners", True) in ex.calls_summary
    r = svcs["was01-portal"]
    assert "포트 8080 사용 중 (PID 2101)" in r.reasons and "포트 없음 (PID 2290)" in r.reasons


def test_verified_items():
    ex = FakeExecutor({"was01": ok(WAS01_OK)})
    hc = check_hosts(INV, ex, CHECKS, ["was01"])
    assert check_services(INV, hc)["was01-portal"].verified == ["process", "port", "health"]
    nohealth = load_inventory(FIX / "inv_ok")
    from dataclasses import replace
    nohealth.services["was01-portal"] = replace(nohealth.services["was01-portal"], health_url=None)
    assert check_services(nohealth, hc)["was01-portal"].verified == ["process", "port"]


def test_service_detail_has_listen_addrs(store):
    rep = run_light(INV, FakeExecutor({"was01": ok(WAS01_OK)}), store, CHECKS, probe_mod=FakeProbe())
    assert rep["services"]["was01-portal"]["listen_addrs"] == {"8080": ["*"]}
    assert rep["services"]["was01-portal"]["verified"] == ["process", "port", "health"]


def test_no_owner_lookup_without_duplicate():
    ex = FakeExecutor({"was01": ok(WAS01_OK)})
    check_hosts(INV, ex, CHECKS, ["was01"])
    assert [n for _, n, _ in ex.calls_summary] == ["collect"]


def test_owner_unavailable_reported():
    ex = FakeExecutor({"was01": ok(WAS01_DUP)}, by_script={("was01", "owners"): "owner_unavailable\n"})
    r = check_services(INV, check_hosts(INV, ex, CHECKS, ["was01"]))["was01-portal"]
    assert "포트 보유 확인 불가" in r.reasons


def test_health_urls_passed_to_collect():
    ex = FakeExecutor({"was01": ok(WAS01_OK)})
    check_hosts(INV, ex, CHECKS, ["was01"])
    assert "HEALTH_URLS='http://127.0.0.1:8080/portal/health'" in ex.scripts[0][2]


def test_zombie_marks_host_warn():
    z = WAS01_OK + rec(("proc", 3001, 2101, "tomcat", "00:10", "Z", "<defunct>"))
    hc = check_hosts(INV, FakeExecutor({"was01": ok(z)}), CHECKS, ["was01"])["was01"]
    assert hc.status == "warn" and any("3001" in r and "2101" in r for r in hc.reasons)


def test_windows_external_only(inv_with_iis, store):
    rep = run_light(inv_with_iis, FakeExecutor({}), store, CHECKS, probe_mod=FakeProbe(tcp="ok", http=200, tls_days=12))
    s = rep["services"]["iis01-web"]
    assert s["status"] == "warn" and "인증서 12일 후 만료" in s["reasons"]
    assert rep["hosts"]["iis01"]["status"] == "external"


def test_windows_port_down(inv_with_iis, store):
    rep = run_light(inv_with_iis, FakeExecutor({}), store, CHECKS, probe_mod=FakeProbe(tcp="refused", http=None))
    s = rep["services"]["iis01-web"]
    assert s["status"] == "fail" and "포트 443 접속 refused" in s["reasons"]
