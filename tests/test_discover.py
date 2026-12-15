import json

from conftest import CHECKS, FIX, copy_tree
from fakes import WAS01_DUP, FakeExecutor, rec
from darkfish.discover import classify_process, discover, unregistered, write_drafts
from darkfish.inventory import load_inventory

INV = load_inventory(FIX / "inv_ok")



def test_classify_process():
    assert classify_process("/usr/jdk/bin/java -Dcatalina.base=/app/tomcat_portal x") == ("tomcat", "/app/tomcat_portal")
    assert classify_process("ora_pmon_ORCL") == ("oracle", None)
    assert classify_process("nginx: master process /usr/sbin/nginx") == ("nginx", None)
    assert classify_process("/usr/pgsql-14/bin/postgres -D /var/lib/pgsql/data") == ("postgres", "/var/lib/pgsql/data")
    assert classify_process("tbsvr -t NORMAL") == ("tibero", None)
    assert classify_process("gunicorn hr:app -w 4") == ("python", None)
    assert classify_process("bash") is None


def test_discover_builds_drafts_with_ports():
    out = WAS01_DUP + rec(("proc", 900, 1, "root", "1-00:00:00", "Ss", "nginx: master process /usr/sbin/nginx"),
                          ("proc", 901, 900, "nginx", "1-00:00:00", "S", "nginx: worker process"))
    ex = FakeExecutor({"was01": out}, by_script={("was01", "owners"): rec(("owner", 8080, 2101), ("owner", 80, 900))})
    drafts = discover(INV, ex, CHECKS, ["was01"])
    assert {"id": "was01-tomcat", "host": "was01", "type": "tomcat", "home": "/app/tomcat_portal", "ports": [8080]} in drafts
    assert {"id": "was01-nginx", "host": "was01", "type": "nginx", "home": None, "ports": [80]} in drafts
    assert len(drafts) == 2
    assert ("was01", "owners", True) in ex.calls_summary


def test_unregistered():
    d = unregistered(INV, [{"host": "was01", "type": "tomcat", "home": "/app/tomcat_new", "ports": [8180]},
                           {"host": "was01", "type": "tomcat", "home": "/app/tomcat_portal", "ports": [8080]}])
    assert [s["home"] for s in d] == ["/app/tomcat_new"]


def test_writes_drafts_as_import_json(tmp_path):
    write_drafts(tmp_path / "d" / "discovered.json", [{"id": "x", "host": "was01", "type": "tomcat"}])
    assert json.loads((tmp_path / "d" / "discovered.json").read_text(encoding="utf-8"))["services"][0]["id"] == "x"


def test_unregistered_ignores_path_when_asset_has_none():
    # 자산의 postgres에 경로(home)가 없으면 데이터 경로가 달라도 같은 서비스로 본다
    d = unregistered(INV, [{"host": "db01", "type": "tibero", "home": "/tibero/data", "ports": [8629]}])
    assert d == []
