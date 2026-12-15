import pytest

from conftest import CHECKS, FIX
from fakes import FakeExecutor, ok
from darkfish.facts import run_facts, service_version
from darkfish.inventory import load_inventory
from darkfish.parse import parse_records
from darkfish.store import Store
from test_collect_scripts import BASH, posix, run_script_with_fakes

INV = load_inventory(FIX / "inv_ok")


@pytest.mark.skipif(not BASH, reason="bash 없음")
def test_facts_script_reads_release_notes(tmp_path):
    home = tmp_path / "tc"
    home.mkdir()
    (home / "RELEASE-NOTES").write_text("                     Apache Tomcat Version 9.0.80\n                            Release Notes\n", encoding="utf-8", newline="\n")
    java = tmp_path / "java"
    java.write_text('#!/bin/sh\necho \'openjdk version "1.8.0_382"\' >&2\necho "OpenJDK Runtime" >&2\n', encoding="utf-8", newline="\n")
    nginx = tmp_path / "nginx"
    nginx.write_text('#!/bin/sh\necho "nginx version: nginx/1.20.1" >&2\n', encoding="utf-8", newline="\n")
    procs = tmp_path / "procs.txt"
    procs.write_text(f"{posix(java)} -Dcatalina.base=/app/t1 -Dcatalina.home={posix(home)} org.apache.catalina.startup.Bootstrap start\n"
                     f"{posix(java)} -Dcatalina.base=/app/t1 -Dcatalina.home={posix(home)} org.apache.catalina.startup.Bootstrap start\n"
                     f"nginx: master process {posix(nginx)}\nnginx: worker process\nbash\n", encoding="utf-8", newline="\n")
    out = run_script_with_fakes("checks/common/facts.sh", tmp_path, {"_procs": "procs.txt"})
    facts = parse_records(out).other["fact"]
    assert ["tomcat", "/app/t1", "9.0.80"] in facts and ["java", "/app/t1", "1.8.0_382"] in facts
    assert ["nginx", "-", "1.20.1"] in facts and facts[0][0] == "os"
    assert sum(1 for f in facts if f[0] == "tomcat") == 1  # 같은 base 두 개는 한 번만


def test_run_facts_and_service_version(tmp_path):
    out = "fact\tos\t-\tRed Hat Enterprise Linux Server release 7.9\nfact\ttomcat\t/app/tomcat_portal\t9.0.80\n" \
          "fact\tjava\t/app/tomcat_portal\t1.8.0_382\n"
    st = Store(tmp_path / "d.db")
    ex = FakeExecutor({"was01": ok("")}, by_script={("was01", "facts"): out})
    r = run_facts(INV, ex, st, CHECKS)
    assert r["was01"]["os"] == "Red Hat Enterprise Linux Server release 7.9"
    assert st.latest("facts")["was01"]["detail"]["tomcat"] == {"/app/tomcat_portal": "9.0.80"}
    assert service_version(r["was01"], INV.services["was01-portal"]) == "9.0.80 / Java 1.8.0_382"
    assert service_version({}, INV.services["was01-portal"]) == ""
    assert "db01" not in st.latest("facts")  # 출력이 없는 서버는 저장하지 않는다
