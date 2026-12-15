from conftest import CHECKS, FIX
from fakes import FakeCreds, FakeExecutor, err
from darkfish.dbcheck import db_job, parse_db, run_db
from darkfish.inventory import load_inventory
from darkfish.parse import parse_records
from darkfish.vault import Credential
from test_collect_scripts import run_script_with_fakes

INV = load_inventory(FIX / "inv_ok")


def test_parse_db_full():
    r = parse_db([["login", "ok"], ["sess", "10.1.2.11", "42"], ["sess", "10.1.2.12", "40"], ["lock", "3"]])
    assert r.login_ok and r.sessions == {"10.1.2.11": 42, "10.1.2.12": 40} and r.lock_waits == 3


def test_parse_db_nopriv_degrades():
    r = parse_db([["login", "ok"], ["nopriv", "V$SESSION"]])
    assert r.login_ok and r.sessions is None and r.lock_waits is None


def test_parse_db_login_fail():
    r = parse_db([["login", "fail", "ORA-01017: invalid username/password"]])
    assert not r.login_ok and "ORA-01017" in r.error


def test_db_job_password_not_in_cmdline_or_audit_hash():
    host, script, sudo = db_job(INV, FakeCreds({"tibero-ro": Credential("ro", "p@ss'w")}), CHECKS, "db01-tibero")
    assert "DBPASS='p@ss'" + "\\''w'" in script and host == "db01" and sudo is False
    assert "export TB_HOME='/tibero/tibero6'" in script and "SID='TIBERO'" in script


def test_run_db_reports_unreachable():
    ex = FakeExecutor({"db01": err("timeout")})
    r = run_db(INV, ex, FakeCreds({"tibero-ro": Credential("ro", "x")}), CHECKS, "db01-tibero")
    assert not r.login_ok and "접속 타임아웃" in r.error


def test_run_db_missing_credential():
    r = run_db(INV, FakeExecutor({}), FakeCreds({}), CHECKS, "db01-tibero")
    assert not r.login_ok and "tibero-ro" in r.error


def _sqlout(tmp_path, script, text):
    (tmp_path / "out.txt").write_text(text, newline="\n")
    return parse_db(parse_records(run_script_with_fakes(script, tmp_path, {"_sql": "out.txt"})).db)


def test_oracle_and_tibero_output_conversion(tmp_path):
    ok = "LOGIN_OK\nSESS|was01|42\nSESS|was02|40\nLOCK|3\n"
    for s in ("checks/common/db_oracle.sh", "checks/common/db_tibero.sh"):
        r = _sqlout(tmp_path, s, ok)
        assert r.login_ok and r.sessions == {"was01": 42, "was02": 40} and r.lock_waits == 3
    r = _sqlout(tmp_path, "checks/common/db_oracle.sh", "ERROR:\nORA-01017: invalid username/password; logon denied\n")
    assert not r.login_ok and "ORA-01017" in r.error
    r = _sqlout(tmp_path, "checks/common/db_oracle.sh", "LOGIN_OK\nERROR at line 1:\nORA-00942: table or view does not exist\n")
    assert r.login_ok and r.sessions is None
