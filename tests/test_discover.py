import openpyxl
import pytest

from conftest import CHECKS, FIX, copy_tree
from fakes import WAS01_DUP, FakeExecutor, rec
from svcmon.discover import classify_process, diff, discover, import_excel, write_drafts
from svcmon.inventory import load_inventory

INV = load_inventory(FIX / "inv_ok")


def make_xlsx(path, rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(path)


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


def test_import_excel_maps_columns(tmp_path):
    make_xlsx(tmp_path / "a.xlsx", [["서버명", "IP", "OS", "업무"], ["was01", "10.1.2.11", "SunOS 5.10", "민원"],
                                     ["web09", "10.1.2.39", "RHEL 8", "민원"], [None, None, None, None]])
    rows = import_excel(tmp_path / "a.xlsx", {"name": "서버명", "ip": "IP", "os": "OS", "group": "업무"})
    assert rows[0] == {"name": "was01", "ip": "10.1.2.11", "os": "solaris10", "group": "민원"}
    assert rows[1]["os"] == "linux" and len(rows) == 2


def test_import_excel_missing_column(tmp_path):
    make_xlsx(tmp_path / "a.xlsx", [["서버명"], ["was01"]])
    with pytest.raises(KeyError):
        import_excel(tmp_path / "a.xlsx", {"name": "서버명", "ip": "IP"})


def test_diff():
    d = diff(INV, discovered=[{"host": "was01", "type": "tomcat", "home": "/app/tomcat_new", "ports": [8180]},
                              {"host": "was01", "type": "tomcat", "home": "/app/tomcat_portal", "ports": [8080]}],
             imported=[{"name": "web09", "ip": "10.1.2.39"}, {"name": "was01", "ip": "10.1.2.99"}])
    assert "web09" in d["only_in_list"]
    assert any(m["host"] == "was01" and m["field"] == "ip" for m in d["mismatched"])
    assert [s["home"] for s in d["only_on_server"]] == ["/app/tomcat_new"]


def test_writes_drafts_not_inventory(tmp_path):
    copy_tree(FIX / "inv_ok", tmp_path)
    before = (tmp_path / "services.yaml").read_text(encoding="utf-8")
    write_drafts(tmp_path / "discovered.yaml", "services", [{"id": "x", "host": "was01", "type": "tomcat"}])
    assert (tmp_path / "services.yaml").read_text(encoding="utf-8") == before
    assert "x" not in load_inventory(tmp_path).services
    assert "was01" in (tmp_path / "discovered.yaml").read_text(encoding="utf-8")
