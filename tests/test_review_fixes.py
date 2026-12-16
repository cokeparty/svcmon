"""최종 검토에서 나온 중대·중요 지적의 재현 시험."""
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import paramiko
import pytest

from conftest import CHECKS, FIX, ROOT, write
from fakes import WAS01_DUP, FakeCreds, FakeExecutor, rec
from darkfish.approvals import act, approve, submit_run
from darkfish.dbcheck import db_job
from darkfish.inventory import check_inventory, load_inventory
from darkfish.model import Service
from darkfish.rules import match_procs
from darkfish.parse import Proc, parse_records
from darkfish.ssh import Executor, remote_command
from darkfish.store import Store
from darkfish.vault import Credential, Vault
from test_collect_scripts import BASH, posix
from test_ssh import INV as SSH_INV, make_executor

INV = load_inventory(FIX / "inv_ok")
ACTIONS = ROOT / "actions"
OWNERS = {("was01", "owners"): rec(("owner", 8080, 2101))}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "d.db")


@pytest.fixture
def vault(tmp_path):
    return Vault.create(tmp_path / "v.enc", "m")


# C1: Solaris 10 SunSSH는 SHA-1 키 교환과 ssh-rsa 호스트 키만 안다
def test_paramiko_supports_solaris10_algorithms():
    assert int(paramiko.__version__.split(".")[0]) < 4
    assert "diffie-hellman-group14-sha1" in paramiko.Transport._preferred_kex
    assert "ssh-rsa" in paramiko.Transport._preferred_keys
    assert re.search(r'"paramiko>=3\.4,<4"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))


# C2: Solaris 기본 awk는 옛 awk라 POSIX 도구(/usr/xpg4/bin)를 앞에 둬야 하고, sudo는 기본 PATH 밖에 있다
def test_scripts_prefer_posix_tools_and_solaris_sudo_path():
    for p in CHECKS.rglob("*.sh"):
        assert "PATH=/usr/xpg4/bin:" in p.read_text(encoding="utf-8"), p.name
    cmd = remote_command("solaris10", True)
    assert "/usr/local/bin" in cmd and "/opt/csw/bin" in cmd and cmd.endswith("sudo -k -S -p '' /usr/xpg4/bin/sh -s")


# C3: home 없는 톰캣은 아무 톰캣이나 중복으로 보고 죽일 수 있다
def test_tomcat_home_optional_now(tmp_path):
    # 3차: 원본 자산에 home이 없어 비워 둘 수 있다(포트로 찾아 채움). 중복 정리는 여전히 home 없으면 거부한다
    write(tmp_path, "hosts.yaml", "hosts:\n - {name: h1, ip: 10.0.0.1, os: linux}\n")
    write(tmp_path, "services.yaml", "services:\n - {id: s1, host: h1, type: tomcat, ports: [8080]}\n")
    assert check_inventory(tmp_path) == []


def test_dedupe_refuses_without_home(store):
    import copy
    inv = copy.deepcopy(INV)
    inv.services["was01-portal"] = Service("was01-portal", "was01", "tomcat", ports=(8080,))
    ex = FakeExecutor({"was01": WAS01_DUP}, by_script=OWNERS)
    r = act(inv, ex, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    assert r["status"] == "noop" and "home" in r["detail"]
    assert not any(n == "killpids" for _, n, _ in ex.calls_summary)


# I4: 승인은 내용만이 아니라 sudo 여부까지 묶고, 조치(kill) 승인은 한 번만 쓴다
def test_approval_bound_to_sudo(store, vault):
    ex = FakeExecutor({"was01": "ok\n"})
    r = submit_run(store, ex, CHECKS, "id\n", ["was01"], False, "cli")
    approve(store, vault, ex, r["id"], "m")
    assert submit_run(store, ex, CHECKS, "id\n", ["was01"], True, "cli")["status"] == "pending"


def test_act_request_is_one_shot(store, vault):
    ex = FakeExecutor({"was01": WAS01_DUP}, by_script={("was01", "owners"): "owner_unavailable\n"})
    r = act(INV, ex, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    req = store.get_request(r["detail"]["request_id"])
    approve(store, vault, ex, req["id"], "m")
    assert submit_run(store, ex, CHECKS, req["script_text"], ["was01"], True, "cli")["status"] == "pending"


# I5: checks/에 있는 스크립트라도 머리 주석과 다른 sudo로는 바로 실행하지 않는다
def test_checks_bypass_requires_matching_sudo(store):
    text = (CHECKS / "linux/collect.sh").read_text(encoding="utf-8")
    ex = FakeExecutor({"was01": "x\n"})
    assert submit_run(store, ex, CHECKS, text, ["was01"], True, "cli")["status"] == "pending"
    assert submit_run(store, ex, CHECKS, text, ["was01"], False, "cli")["status"] == "done"


# I6: 같은 요청을 두 번 승인해도 한 번만 실행
def test_concurrent_approve_runs_once(store, vault):
    ex = FakeExecutor({"was01": "ok\n"}, delay=0.5)
    r = submit_run(store, ex, CHECKS, "uptime\n", ["was01"], False, "cli")

    def go(_):
        try:
            return approve(store, vault, ex, r["id"], "m")["status"]
        except ValueError:
            return "refused"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(go, range(2))) == ["done", "refused"]
    assert len(ex.calls_summary) == 1


# I7: 승인이 늦어 PID가 재사용돼도 엉뚱한 프로세스를 죽이지 않게 명령줄을 다시 확인
def test_kill_request_carries_match(store):
    ex = FakeExecutor({"was01": WAS01_DUP}, by_script={("was01", "owners"): "owner_unavailable\n"})
    r = act(INV, ex, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    assert "MATCH='-Dcatalina.base=/app/tomcat_portal'" in store.get_request(r["detail"]["request_id"])["script_text"]


def test_killpids_skips_pid_with_other_cmdline():
    cmd = (f"P=`bash -c 'sleep 30 >/dev/null 2>&1 & echo $!'`; PIDS=\"$P\"; MATCH='-Dcatalina.base=/no/such'; export PIDS MATCH; "
           f". '{posix(ROOT / 'checks/common/killpids.sh')}'; kill $P 2>/dev/null; echo \"pid\t$P\"")
    out = parse_records(subprocess.run([BASH, "-c", cmd], capture_output=True, timeout=20).stdout.decode())
    pid = out.other["pid"][0][0]
    assert out.other["killed"] == [[pid, "mismatch"]]


# I8: 조치 결과는 실제 종료 기록과 종료 코드로 보고하고, TERM→30초→KILL을 기다릴 시간을 준다
def test_act_reports_real_result(store):
    ex = FakeExecutor({"was01": WAS01_DUP}, by_script={**OWNERS, ("was01", "killpids"): "killed\t2290\tKILL\n"})
    r = act(INV, ex, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    assert r["status"] == "done" and r["detail"]["killed"] == [["2290", "KILL"]]
    assert ex.timeouts[-1] >= 45
    from darkfish.ssh import RunResult
    bad = RunResult("", True, 1, "sudo: not allowed\n", None, 0.0)
    ex2 = FakeExecutor({"was01": WAS01_DUP}, by_script={**OWNERS, ("was01", "killpids"): bad})
    assert act(INV, ex2, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")["status"] == "error"


# I9: PTY에서는 EOF가 셸에 전달되지 않으니 exit를 붙이고, sudo 오류는 출력에서도 찾는다
def test_pty_payload_ends_with_exit_and_sudo_error_in_out(tmp_path):
    ex, fake = make_executor(tmp_path, first_err="sudo: sorry, you must have a tty to run sudo", out="sudo-pw\r\nreal\n")
    ex.run("was01", "x", sudo=True)
    assert fake.stdin.endswith("exit\n")
    ex2, _ = make_executor(tmp_path, out="Sorry, try again.\nsudo: 3 incorrect password attempts\n")
    assert ex2.run("was01", "x", sudo=True).error == "sudo"


# I10: 틀린 비밀번호로 5분마다 계속 시도하면 계정이 잠긴다
def test_auth_failure_blocks_credential_until_unblocked(tmp_path):
    ex, fake = make_executor(tmp_path, raise_on_connect=paramiko.AuthenticationException("no"))
    assert ex.run("db01", "x").error == "auth"
    connects = fake.connects
    assert ex.run("db01", "x").error == "auth_blocked" and fake.connects == connects
    ex.unblock("ops-ssh")
    assert ex.run("db01", "x").error == "auth" and fake.connects == connects + 1


# I11: 마스터 비밀번호 변경 저장이 실패하면 예전 비밀번호가 그대로 통해야 한다
def test_change_master_failure_keeps_old_password(tmp_path, monkeypatch):
    v = Vault.create(tmp_path / "v", "m1")
    v.set("a", Credential("u", "p"))

    def boom(*a):
        raise OSError("locked")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        v.change_master("m2")
    with pytest.raises(OSError):
        v.delete("a")
    monkeypatch.undo()
    assert v.check_master("m1") and v.get("a").password == "p"
    assert Vault.open(tmp_path / "v", "m1").get("a").user == "u"


# I12: 정규식이 아닌 match는 검사에서 막고, 점검 중에도 죽지 않는다
def test_invalid_match_regex(tmp_path):
    write(tmp_path, "hosts.yaml", "hosts:\n - {name: h1, ip: 10.0.0.1, os: linux}\n")
    write(tmp_path, "services.yaml", "services:\n - {id: s1, host: h1, type: python, match: '*gunicorn*'}\n")
    assert any("match" in e for e in check_inventory(tmp_path))
    bad = Service("s1", "h1", "python", match="*gunicorn*")
    assert match_procs(bad, [Proc(1, 0, "u", "1", "S", "gunicorn")]) == []


# I13: 초기 RHEL 7의 ss에는 -H가 없다
def test_scripts_do_not_use_ss_H():
    for p in CHECKS.rglob("*.sh"):
        assert not re.search(r"\bss\s+-\w*H", p.read_text(encoding="utf-8")), p.name


# I14: DB는 127.0.0.1이 아니라 서비스 주소로 붙는다
def test_db_job_uses_service_address():
    _, script, _ = db_job(INV, FakeCreds({"tibero-ro": Credential("ro", "x")}), CHECKS, "db01-tibero")
    assert "DBHOST='10.1.3.21'" in script
    for name in ("db_oracle.sh", "db_postgres.sh"):
        assert "127.0.0.1" not in re.sub(r"\$\{DBHOST:-127\.0\.0\.1\}", "", (CHECKS / "common" / name).read_text(encoding="utf-8"))
