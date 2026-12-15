import json

import pytest

from conftest import FIX, copy_tree
from darkfish import assets
from darkfish.store import Store

BASE = {"hosts": [{"name": "web01", "ip": "10.0.0.1", "os": "linux", "memo": "웹"},
                  {"name": "was01", "ip": "10.0.0.2", "os": "linux"}],
        "services": [{"id": "was01-portal", "host": "was01", "type": "tomcat", "home": "/app/portal", "ports": [8080]}]}


@pytest.fixture
def st(tmp_path):
    s = Store(tmp_path / "d.db")
    assert assets.apply(s, BASE)["errors"] == []
    return s


def test_apply_adds_and_merges_fields(st):
    r = assets.apply(st, {"hosts": [{"name": "web01", "group": "민원"}, {"name": "db01", "ip": "10.0.0.3", "os": "linux"}]})
    assert (r["added"], r["updated"], r["errors"]) == (1, 1, [])
    web01 = next(h for h in assets.export(st)["hosts"] if h["name"] == "web01")
    assert web01 == {"name": "web01", "ip": "10.0.0.1", "os": "linux", "memo": "웹", "group": "민원"}


def test_null_removes_field(st):
    assets.apply(st, {"hosts": [{"name": "web01", "memo": None}]})
    assert "memo" not in next(h for h in assets.export(st)["hosts"] if h["name"] == "web01")


def test_partial_import_validates_against_merged(st):
    r = assets.apply(st, {"services": [{"id": "was01-api", "host": "was01", "type": "tomcat", "home": "/app/api"}]})
    assert r["errors"] == [] and r["added"] == 1


def test_delete_referenced_host_rejected(st):
    rev = st.assets_rev()
    r = assets.apply(st, {"hosts": [{"name": "was01", "_delete": True}]})
    assert r["errors"] and any("was01" in e for e in r["errors"])
    assert st.assets_rev() == rev and len(assets.export(st)["hosts"]) == 2


def test_delete_ok_when_unreferenced(st):
    r = assets.apply(st, {"hosts": [{"name": "web01", "_delete": True}]})
    assert r["deleted"] == 1 and [h["name"] for h in assets.export(st)["hosts"]] == ["was01"]


def test_dry_run_writes_nothing(st):
    rev = st.assets_rev()
    r = assets.apply(st, {"hosts": [{"name": "x1", "ip": "10.0.0.9", "os": "linux"}]}, dry_run=True)
    assert r["added"] == 1 and st.assets_rev() == rev


def test_rejects_bad_shape(st):
    assert assets.apply(st, {"hosts": [{"ip": "10.0.0.9"}]})["errors"]
    assert assets.apply(st, {"nodes": []})["errors"]
    assert assets.apply(st, {"hosts": "x"})["errors"]


def test_load_builds_inventory(st):
    inv, errs = assets.load(st)
    assert errs == [] and inv.services["was01-portal"].ports == (8080,)


def test_migrate_yaml_bakes_defaults(tmp_path):
    s = Store(tmp_path / "d.db")
    copy_tree(FIX / "inv_ok", tmp_path / "inv")
    r = assets.migrate_yaml(s, tmp_path / "inv")
    assert r["errors"] == []
    inv, _ = assets.load(s)
    assert inv.hosts["web01"].credential == "ops-ssh" and "imported-host" not in inv.hosts
    assert assets.migrate_yaml(s, tmp_path / "inv") is None  # 자산이 있으면 다시 하지 않는다


def test_import_file_json_and_yaml(st, tmp_path):
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"hosts": [{"name": "web02", "ip": "10.0.0.4", "os": "linux"}]}), encoding="utf-8")
    assert assets.read_file(f) == {"hosts": [{"name": "web02", "ip": "10.0.0.4", "os": "linux"}]}
    y = tmp_path / "a.yaml"
    y.write_text("hosts:\n - {name: web03, ip: 10.0.0.5, os: linux}\n", encoding="utf-8")
    assert assets.read_file(y)["hosts"][0]["name"] == "web03"
