"""수집 스크립트를 Git Bash로 돌려 raw fixture를 레코드로 바꾸는지 확인.

Git Bash의 awk는 gawk라 Solaris nawk와 다를 수 있다. 실제 차이는 회사망 스모크 시험에서 확인한다.
"""
import os
import shutil
import subprocess

import pytest

from conftest import FIX, ROOT
from darkfish.parse import parse_records

BASH = shutil.which("bash") or r"C:\Program Files\Git\bin\bash.exe"
FAKES = {
    "linux": {"_ps": "ps.txt", "_listen": "ss_listen.txt", "_addr": "ip_addr.txt"},
    "solaris": {"_ps": "ps.txt", "_ucbps": "ucbps.txt", "_netstat": "netstat.txt", "_ifconfig": "ifconfig.txt"},
}


def posix(p) -> str:
    return str(p).replace("\\", "/")


def run_script_with_fakes(script: str, fixdir, fakes: dict[str, str], env: dict | None = None, extra: str = "") -> str:
    defs = "; ".join(f"{fn}() {{ cat '{posix(fixdir / f)}'; }}" for fn, f in fakes.items())
    cmd = f". '{posix(ROOT / script)}'; " + (f"{defs}; " if defs else "") + (f"{extra}; " if extra else "") + "main"
    out = subprocess.run([BASH, "-c", cmd], capture_output=True, env={**os.environ, "DARKFISH_NO_MAIN": "1", **(env or {})})
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return out.stdout.decode("utf-8", "replace")


@pytest.mark.parametrize("osdir", ["linux", "solaris"])
def test_collect_script_with_raw_fixtures(osdir):
    out = run_script_with_fakes(f"checks/{osdir}/collect.sh", FIX / "raw" / osdir, FAKES[osdir])
    c = parse_records(out)
    assert c.bad_lines == 0
    assert 8080 in c.listens
    assert any("-Dcatalina.base=/app/tomcat_portal" in p.args for p in c.procs)
    if osdir == "solaris":
        assert {p.pid for p in c.procs if "catalina.base" in p.args} == {2101, 2290}
        assert any(p.stat.startswith("Z") for p in c.procs)
        assert c.addrs == {"10.1.2.11", "192.168.10.11"}
        assert c.listens == {22, 8080}
    else:
        assert c.listens == {8080, 22, 443}
        assert c.addrs == {"10.1.2.31"}
        assert [p.pid for p in c.procs if p.stat.startswith("Z")] == [3001]


def test_conns_scripts():
    lin = parse_records(run_script_with_fakes("checks/linux/conns.sh", FIX / "raw" / "linux",
                                              {"_est": "ss_est.txt", "_addr": "ip_addr.txt"}))
    assert ("10.1.2.31", 51234, "10.1.2.11", 8080) in lin.conns and lin.addrs == {"10.1.2.31"}
    sol = parse_records(run_script_with_fakes("checks/solaris/conns.sh", FIX / "raw" / "solaris",
                                              {"_netstat": "netstat.txt", "_ifconfig": "ifconfig.txt"}))
    assert sol.conns == [("10.1.2.11", 45678, "10.1.3.21", 8629), ("10.1.2.11", 8080, "10.1.2.31", 51234)]
    assert sol.bad_lines == 0


def test_readconf_reads_files_and_dirs(tmp_path):
    (tmp_path / "conf.d").mkdir()
    (tmp_path / "conf.d" / "a.conf").write_text("server 10.1.2.11:8080;\n", newline="\n")
    (tmp_path / "main.conf").write_text("x\ty\n", newline="\n")
    out = run_script_with_fakes("checks/common/readconf.sh", tmp_path, {},
                                env={"FILES": f"{posix(tmp_path / 'main.conf')} {posix(tmp_path / 'conf.d')} /no/such"})
    files = parse_records(out).files
    assert files[posix(tmp_path / "conf.d") + "/a.conf"] == "server 10.1.2.11:8080;\n"
    assert files[posix(tmp_path / "main.conf")] == "x\ty\n"


def test_loggrep_counts_patterns(tmp_path):
    lines = ["INFO ok"] * 600 + ["SEVERE Cannot get a connection, pool error", "x ORA-01017: invalid", "SEVERE Cannot get a connection again"]
    (tmp_path / "catalina.out").write_text("\n".join(lines) + "\n", newline="\n")
    out = run_script_with_fakes("checks/common/loggrep.sh", tmp_path, {},
                                env={"FILES": f"{posix(tmp_path / 'catalina.out')} /no/such.log"})
    logs = parse_records(out).logs
    f = posix(tmp_path / "catalina.out")
    assert (f, 2, "SEVERE Cannot get a connection again") in logs
    assert (f, 1, "x ORA-01017: invalid") in logs
    assert ("/no/such.log", -1, "") in logs


def test_killpids_terms_and_skips_non_numeric():
    # Git Bash의 신호 흉내가 실제 Unix와 달라 TERM→KILL 대기는 회사망 시험에서 확인한다.
    # 여기서는 없는 PID는 'gone'으로 보고 기다리지 않는지, 숫자가 아닌 값은 건너뛰는지만 본다.
    cmd = f"PIDS='999999 x1'; export PIDS; . '{posix(ROOT / 'checks/common/killpids.sh')}'"
    out = subprocess.run([BASH, "-c", cmd], capture_output=True, timeout=20).stdout.decode()
    assert parse_records(out).other["killed"] == [["999999", "gone"]]


def test_collect_health_without_curl_reports_nocurl(tmp_path):
    out = run_script_with_fakes("checks/linux/collect.sh", FIX / "raw" / "linux",
                                {**FAKES["linux"]}, env={"HEALTH_URLS": "http://127.0.0.1:1/h?x=1"})
    # Git Bash에 curl이 있으면 접속 실패 코드 000이 나온다
    assert parse_records(out).health["http://127.0.0.1:1/h?x=1"] in ("000", "nocurl")
