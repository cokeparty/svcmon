import os
import time

import pytest

from darkfish.store import Store


@pytest.fixture(params=["sqlite", "pg"])
def s(request, tmp_path):
    if request.param == "sqlite":
        return Store(tmp_path / "d.db")
    url = os.environ.get("DARKFISH_TEST_PG")
    if not url:
        pytest.skip("DARKFISH_TEST_PG 없음")
    st = Store(url)
    for t in ("results", "latest", "events", "requests", "approved_hashes", "assets", "meta"):
        st.db.q(f"DELETE FROM {t}")
    return st


def test_events_only_on_change(s):
    s.put_result("service", "was01-portal", "ok", {})
    s.put_result("service", "was01-portal", "ok", {})
    s.put_result("service", "was01-portal", "fail", {"reasons": ["프로세스 없음"]})
    ev = s.events("was01-portal")
    assert [(e["old"], e["new"]) for e in ev] == [(None, "ok"), ("ok", "fail")]
    latest = s.latest("service")["was01-portal"]
    assert latest["status"] == "fail" and latest["detail"] == {"reasons": ["프로세스 없음"]}


def test_prune_keeps_events_90_days(s, monkeypatch):
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now - 8 * 86400)
    s.put_result("host", "old", "ok", {})
    monkeypatch.setattr(time, "time", lambda: now)
    s.put_result("host", "new", "ok", {})
    assert s.prune() == 1 and set(s.latest("host")) == {"old", "new"}  # latest는 남긴다
    assert len(s.events("old")) == 1  # 상태 변화는 90일 보관


def test_requests(s):
    rid = s.add_request("run", "adhoc", "h1", "uptime\n", ["was01"], False, "cli")
    r = s.get_request(rid)
    assert r["status"] == "pending" and r["targets"] == ["was01"] and r["sudo"] is False
    s.set_request(rid, "done", {"was01": {"exit": 0}})
    assert s.get_request(rid)["result"] == {"was01": {"exit": 0}}
    assert [x["id"] for x in s.list_requests("done")] == [rid] and s.list_requests("pending") == []
    assert s.transition(rid, "done", "x") and not s.transition(rid, "done", "y")
    assert not s.is_approved_hash("h1")
    s.approve_hash("h1")
    s.approve_hash("h1")
    assert s.is_approved_hash("h1")


def test_assets_write_bumps_rev(s):
    assert s.assets_rev() == 0 and s.assets_all() == {"hosts": [], "services": [], "devices": [], "domains": []}
    r1 = s.assets_write([("hosts", "web01", {"name": "web01", "ip": "10.0.0.1"})])
    r2 = s.assets_write([("hosts", "web01", {"name": "web01", "ip": "10.0.0.2"}), ("hosts", "x", None)])
    assert (r1, r2) == (1, 2) and s.assets_rev() == 2
    assert s.assets_all()["hosts"] == [{"name": "web01", "ip": "10.0.0.2"}]
    s.assets_write([("hosts", "web01", None)])
    assert s.assets_all()["hosts"] == []


def test_meta(s):
    assert s.meta_get("k") is None
    s.meta_set("k", "1")
    s.meta_set("k", "2")
    assert s.meta_get("k") == "2"
