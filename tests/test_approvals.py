from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import CHECKS, FIX, ROOT
from fakes import WAS01_DUP, WAS01_OK, FakeExecutor, rec
from svcmon.approvals import act, approve, plan_dedupe, reject, submit_run
from svcmon.inventory import load_inventory
from svcmon.parse import Proc
from svcmon.store import Store
from svcmon.vault import Vault, WrongPassword

INV = load_inventory(FIX / "inv_ok")
ACTIONS = ROOT / "actions"
OWNERS = {("was01", "owners"): rec(("owner", 8080, 2101))}


def P(pid, args):
    return Proc(pid, 1, "tomcat", "01:00", "S", args)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "d.db", tmp_path / "a.log")


@pytest.fixture
def vault(tmp_path):
    return Vault.create(tmp_path / "v.enc", "m")


@pytest.fixture
def ex():
    return FakeExecutor({"was01": "up 3 days\n", "db01": "up 1 day\n"})


def ex_dup_with_owner(delay=0.0):
    return FakeExecutor({"was01": WAS01_DUP}, by_script={**OWNERS, ("was01", "killpids"): "killed\t2290\tTERM\n"}, delay=delay)


def test_plan_dedupe():
    procs = [P(2101, "java -Dcatalina.base=/a"), P(2290, "java -Dcatalina.base=/a")]
    assert plan_dedupe(procs, {8080: 2101}, (8080,)) == ([2290], None)
    assert plan_dedupe(procs, {}, (8080,))[1] == "포트를 쥔 프로세스가 없음"
    assert plan_dedupe(procs, None, (8080,))[1] == "포트 보유 확인 불가(lsof 없음)"
    assert plan_dedupe(procs[:1], {8080: 2101}, (8080,)) == ([], "중복 아님")


def test_adhoc_script_needs_approval_then_reuses(store, vault, ex):
    r = submit_run(store, ex, CHECKS, "uptime\n", ["was01"], False, "cli")
    assert r["status"] == "pending" and ex.calls_summary == []
    with pytest.raises(WrongPassword):
        approve(store, vault, ex, r["id"], "wrong")
    done = approve(store, vault, ex, r["id"], "m")
    assert done["status"] == "done" and done["results"]["was01"]["out"] == "up 3 days\n"
    assert submit_run(store, ex, CHECKS, "uptime\n", ["db01"], False, "cli")["status"] == "done"


def test_approve_twice_rejected(store, vault, ex):
    r = submit_run(store, ex, CHECKS, "uptime\n", ["was01"], False, "cli")
    reject(store, r["id"])
    with pytest.raises(ValueError):
        approve(store, vault, ex, r["id"], "m")
    assert store.get_request(r["id"])["status"] == "rejected"


def test_checks_script_runs_without_approval(store, ex):
    text = (CHECKS / "linux/collect.sh").read_text(encoding="utf-8")
    assert submit_run(store, ex, CHECKS, text, ["was01"], False, "cli")["status"] == "done"


def test_act_auto_and_fallback_to_pending(store):
    ex = ex_dup_with_owner()
    r = act(INV, ex, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    assert r["status"] == "done" and r["detail"]["pids"] == [2290]
    kill = [s for h, n, s in ex.scripts if n == "killpids"]
    assert len(kill) == 1 and "PIDS='2290'" in kill[0]
    ex2 = FakeExecutor({"was01": WAS01_DUP}, by_script={("was01", "owners"): "owner_unavailable\n"})
    r = act(INV, ex2, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    req = store.get_request(r["detail"]["request_id"])
    assert r["status"] == "pending" and "killpids" in req["script_name"] and req["sudo"] is True
    assert not any(n == "killpids" for _, n, _ in ex2.calls_summary)


def test_act_noop_without_duplicate(store):
    r = act(INV, FakeExecutor({"was01": WAS01_OK}), store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    assert r["status"] == "noop" and "중복 아님" in r["detail"]


def test_act_lock_prevents_parallel(store):
    ex = ex_dup_with_owner(delay=0.5)
    with ThreadPoolExecutor(2) as pool:
        rs = list(pool.map(lambda _: act(INV, ex, store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli"), range(2)))
    assert sorted(r["status"] for r in rs) == ["done", "noop"]
    assert any("이미 조치 중" in str(r["detail"]) for r in rs)


def test_unknown_action(store):
    with pytest.raises(KeyError):
        act(INV, FakeExecutor({}), store, CHECKS, ACTIONS, "rm-rf", "was01-portal", "cli")


def test_audit_on_every_change_run(store, vault, ex, tmp_path):
    r = submit_run(store, ex, CHECKS, "uptime\n", ["was01"], False, "cli")
    approve(store, vault, ex, r["id"], "m")
    act(INV, ex_dup_with_owner(), store, CHECKS, ACTIONS, "dedupe-tomcat", "was01-portal", "cli")
    rows = store.audit_rows()
    assert [x["what"] for x in rows][-3:] == ["request", "run", "act"]
    assert all(x["actor"] and x["script_hash"] for x in rows[-3:])
    assert "sudo-pw" not in (tmp_path / "a.log").read_text(encoding="utf-8")
