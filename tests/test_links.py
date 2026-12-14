import pytest

from conftest import CHECKS, FIX
from fakes import ALL_OK, FakeExecutor, FakeProbe, err, rec
from svcmon.inventory import load_inventory
from svcmon.links import classify, declared_edges, extract_targets, observed_pairs, run_links
from svcmon.parse import Collect
from svcmon.store import Store

INV = load_inventory(FIX / "inv_ok")


def read(name):
    return (FIX / name).read_text(encoding="utf-8")


def edge(rep, src, dst):
    return next(e for e in rep["edges"] if e["src"] == src and e["dst"] == dst)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "d.db", tmp_path / "a.log")


@pytest.mark.parametrize("declared,observed,probe,state", [
    (True, True, "ok", "ok"), (True, False, "ok", "idle"), (True, True, "timeout", "broken"),
    (True, False, "refused", "broken"), (False, True, "skipped", "undeclared"), (True, False, "skipped", "unknown")])
def test_classify(declared, observed, probe, state):
    assert classify(declared, observed, probe)[0] == state


def test_classify_unobservable_device_edge():
    # L4·WAF에서 나가는 연결은 관찰할 수 없으니 접속 시험만으로 판정한다
    assert classify(True, False, "ok", observable=False)[0] == "ok"


def test_classify_reasons():
    assert classify(True, False, "timeout")[1] == "타임아웃: 방화벽·네트워크 의심"
    assert classify(True, False, "refused")[1] == "접속 거부: 대상 서비스 미기동"


def test_declared_edges():
    d = declared_edges(INV)
    assert ("was01-portal", "db01-tibero") in d and ("l4-minwon", "web01-nginx") in d and ("waf-ext", "l4-minwon") in d


def test_observed_pairs_uses_all_nic_ips():
    collects = {"was01": Collect(conns=[("10.1.2.11", 45678, "192.168.30.21", 8629)]),
                "db01": Collect(addrs={"10.1.3.21", "192.168.30.21"}, listens={8629})}
    assert ("was01-portal", "db01-tibero") in observed_pairs(INV, collects)


def test_observed_undeclared_uses_host_node():
    collects = {"web01": Collect(conns=[("10.1.2.31", 50000, "10.1.3.21", 8629)]), "db01": Collect(addrs={"10.1.3.21"})}
    assert observed_pairs(INV, collects) == {("host:web01", "db01-tibero")}


def test_extract_targets():
    assert extract_targets("tomcat", read("conf/context.xml")) == [("10.1.3.21", 8629)]
    ng = extract_targets("nginx", read("conf/nginx.conf"))
    assert ("10.1.2.11", 8080) in ng and ("was02.local", 8080) in ng and ("10.1.2.21", 8000) in ng
    assert extract_targets("workers", read("conf/workers.properties")) == [("10.1.2.12", 8009)]
    assert extract_targets("apache", read("conf/httpd.conf")) == [("10.1.2.13", 8009), ("10.1.2.14", 8080)]
    assert extract_targets("tomcat", "(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=10.1.3.50)(PORT=1521)))") == [("10.1.3.50", 1521)]


def test_run_links_probes_from_source_host(store):
    ex = FakeExecutor(results=ALL_OK, by_script={("was01", "tcpprobe"): "tcp\t10.1.3.21\t8629\ttimeout\n"})
    rep = run_links(INV, ex, store, CHECKS, probe_mod=FakeProbe())
    assert any(h == "was01" and n == "tcpprobe" for h, n, _ in ex.calls_summary)
    e = edge(rep, "was01-portal", "db01-tibero")
    assert e["state"] == "broken" and "방화벽" in e["reason"]
    assert edge(rep, "l4-minwon", "web01-nginx")["probe"] == "ok"
    assert edge(rep, "l4-minwon", "web01-nginx")["state"] == "ok"
    assert store.latest("edge")["was01-portal>db01-tibero"]["status"] == "broken"


def test_run_links_source_unreachable_is_unknown(store):
    ex = FakeExecutor(results={**ALL_OK, "was01": err("timeout")})
    e = edge(run_links(INV, ex, store, CHECKS, probe_mod=FakeProbe()), "was01-portal", "db01-tibero")
    assert e["state"] == "unknown"


def test_run_links_suggests_from_config(store):
    conf = rec(("file", "/app/tomcat_portal/conf/context.xml")) + "".join(
        f"line\t{l}\n" for l in read("conf/context.xml").splitlines())
    inv = load_inventory(FIX / "inv_ok")
    ex = FakeExecutor(results=ALL_OK, by_script={("web01", "readconf"): rec(("file", "/etc/nginx/nginx.conf"),
                                                                            ("line", "server 10.1.3.21:8629;"))})
    rep = run_links(inv, ex, store, CHECKS, probe_mod=FakeProbe())
    assert {"src": "web01-nginx", "target": "db01-tibero", "from_file": "/etc/nginx/nginx.conf"} in rep["suggestions"]
    assert conf  # context.xml 대상은 이미 선언된 연결이라 제안하지 않음
