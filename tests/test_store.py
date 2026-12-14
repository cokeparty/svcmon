import time

from svcmon.store import Store


def test_events_only_on_change(tmp_path):
    s = Store(tmp_path / "d.db", tmp_path / "a.log")
    s.put_result("service", "was01-portal", "ok", {})
    s.put_result("service", "was01-portal", "ok", {})
    s.put_result("service", "was01-portal", "fail", {"reasons": ["프로세스 없음"]})
    ev = s.events("was01-portal")
    assert [(e["old"], e["new"]) for e in ev] == [(None, "ok"), ("ok", "fail")]
    latest = s.latest("service")["was01-portal"]
    assert latest["status"] == "fail" and latest["detail"] == {"reasons": ["프로세스 없음"]}


def test_prune(tmp_path, monkeypatch):
    s = Store(tmp_path / "d.db", tmp_path / "a.log")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now - 31 * 86400)
    s.put_result("host", "old", "ok", {})
    monkeypatch.setattr(time, "time", lambda: now)
    s.put_result("host", "new", "ok", {})
    assert s.prune(30) == 1 and set(s.latest("host")) == {"new"}


def test_requests_and_audit(tmp_path):
    s = Store(tmp_path / "d.db", tmp_path / "a.log")
    rid = s.add_request("run", "adhoc", "h1", "uptime\n", ["was01"], False, "cli")
    r = s.get_request(rid)
    assert r["status"] == "pending" and r["targets"] == ["was01"] and r["sudo"] is False
    s.set_request(rid, "done", {"was01": {"exit": 0}})
    assert s.get_request(rid)["result"] == {"was01": {"exit": 0}}
    assert [x["id"] for x in s.list_requests("done")] == [rid] and s.list_requests("pending") == []
    assert not s.is_approved_hash("h1")
    s.approve_hash("h1")
    assert s.is_approved_hash("h1")
    s.audit("web", "run", "h1", ["was01"], "exit=0")
    assert "h1" in (tmp_path / "a.log").read_text(encoding="utf-8")
    assert s.audit_rows()[-1]["actor"] == "web"
