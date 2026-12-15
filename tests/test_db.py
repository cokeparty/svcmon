from darkfish import db


def test_sqlite_roundtrip(tmp_path):
    c = db.connect(f"sqlite:///{tmp_path / 'x.db'}")
    assert c.dialect == "sqlite"
    c.q("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    rid = c.insert("INSERT INTO t (v) VALUES (?) RETURNING id", ("a",))
    with c.tx() as cur:
        cur.execute(c.sql("INSERT INTO t (v) VALUES (?)"), ("b",))
    assert [r["v"] for r in c.q("SELECT v FROM t ORDER BY id")] == ["a", "b"] and rid == 1


def test_qmark_translated_for_pg():
    assert db.Conn.translate("a=? and b=?", "pg") == "a=%s and b=%s"
    assert db.Conn.translate("a=?", "sqlite") == "a=?"


def test_resolve_url_order(tmp_path, monkeypatch):
    monkeypatch.delenv("DARKFISH_DB_URL", raising=False)
    assert db.resolve_url(tmp_path, tmp_path / "data", demo=True) == f"sqlite:///{tmp_path / 'data' / 'demo-darkfish.db'}"
    (tmp_path / "darkfish.ini").write_text("[db]\nurl = postgresql://u:p@h:5432/d\n", encoding="utf-8")
    assert db.resolve_url(tmp_path, tmp_path / "data") == "postgresql://u:p@h:5432/d"
    monkeypatch.setenv("DARKFISH_DB_URL", "sqlite:///z.db")
    assert db.resolve_url(tmp_path, tmp_path / "data") == "sqlite:///z.db"
