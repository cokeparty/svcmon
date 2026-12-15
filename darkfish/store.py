"""저장소: 자산·점검 결과·상태 변화·승인 요청. SQLite 파일(기본) 또는 PostgreSQL."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import db as dbmod

KINDS = ("hosts", "services", "devices", "domains")

SCHEMA = """
CREATE TABLE IF NOT EXISTS results (id {ID}, ts REAL, kind TEXT, target TEXT, status TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS results_ts ON results(ts);
CREATE TABLE IF NOT EXISTS latest (kind TEXT, target TEXT, ts REAL, status TEXT, detail TEXT, PRIMARY KEY (kind, target));
CREATE TABLE IF NOT EXISTS events (id {ID}, ts REAL, kind TEXT, target TEXT, old TEXT, new TEXT);
CREATE TABLE IF NOT EXISTS requests (id {ID}, ts REAL, kind TEXT, script_name TEXT, script_hash TEXT,
    script_text TEXT, targets TEXT, sudo INTEGER, actor TEXT, status TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS approved_hashes (hash TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS assets (kind TEXT, key TEXT, doc TEXT, updated REAL, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)
"""


class Store:
    def __init__(self, target: str | Path):
        url = target if isinstance(target, str) and "://" in target else f"sqlite:///{target}"
        self.db = dbmod.connect(url)
        ident = "SERIAL PRIMARY KEY" if self.db.dialect == "pg" else "INTEGER PRIMARY KEY"
        for stmt in SCHEMA.format(ID=ident).split(";"):
            if stmt.strip():
                self.db.q(stmt)

    def _q(self, sql: str, args: tuple = ()) -> list[dict]:
        return self.db.q(sql, args)

    # 점검 결과
    def put_result(self, kind: str, target: str, status: str, detail: dict) -> None:
        ts = time.time()
        d = json.dumps(detail, ensure_ascii=False)
        sql = self.db.sql
        with self.db.tx() as cur:
            cur.execute(sql("SELECT status FROM latest WHERE kind=? AND target=?"), (kind, target))
            row = cur.fetchone()
            old = row[0] if row else None
            cur.execute(sql("INSERT INTO results (ts, kind, target, status, detail) VALUES (?,?,?,?,?)"),
                        (ts, kind, target, status, d))
            cur.execute(sql("INSERT INTO latest (kind, target, ts, status, detail) VALUES (?,?,?,?,?) "
                            "ON CONFLICT (kind, target) DO UPDATE SET ts=excluded.ts, status=excluded.status, "
                            "detail=excluded.detail"), (kind, target, ts, status, d))
            if old != status:
                cur.execute(sql("INSERT INTO events (ts, kind, target, old, new) VALUES (?,?,?,?,?)"),
                            (ts, kind, target, old, status))

    def latest(self, kind: str) -> dict[str, dict]:
        return {r["target"]: {"ts": r["ts"], "status": r["status"], "detail": json.loads(r["detail"])}
                for r in self._q("SELECT * FROM latest WHERE kind=?", (kind,))}

    def events(self, target: str | None = None, limit: int = 100) -> list[dict]:
        if target is None:
            rows = self._q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._q("SELECT * FROM events WHERE target=? ORDER BY id DESC LIMIT ?", (target, limit))
        return list(reversed(rows))

    def prune(self, results_days: int = 7, events_days: int = 90) -> int:
        """결과 이력은 짧게, 상태 변화는 길게 남긴다. latest(현재 상태)는 지우지 않는다."""
        now = time.time()
        with self.db.tx() as cur:
            cur.execute(self.db.sql("DELETE FROM results WHERE ts < ?"), (now - results_days * 86400,))
            n = cur.rowcount
            cur.execute(self.db.sql("DELETE FROM events WHERE ts < ?"), (now - events_days * 86400,))
        return n

    # 자산
    def assets_all(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {k: [] for k in KINDS}
        for r in self._q("SELECT kind, doc FROM assets ORDER BY kind, key"):
            out.setdefault(r["kind"], []).append(json.loads(r["doc"]))
        return out

    def assets_write(self, changes: list[tuple[str, str, dict | None]]) -> int:
        """한 트랜잭션으로 쓰고(doc가 None이면 삭제) assets_rev를 1 올려 새 rev를 돌려준다."""
        sql = self.db.sql
        ts = time.time()
        with self.db.tx() as cur:
            for kind, key, doc in changes:
                if doc is None:
                    cur.execute(sql("DELETE FROM assets WHERE kind=? AND key=?"), (kind, key))
                else:
                    cur.execute(sql("INSERT INTO assets (kind, key, doc, updated) VALUES (?,?,?,?) "
                                    "ON CONFLICT (kind, key) DO UPDATE SET doc=excluded.doc, updated=excluded.updated"),
                                (kind, key, json.dumps(doc, ensure_ascii=False), ts))
            cur.execute(sql("SELECT v FROM meta WHERE k='assets_rev'"))
            row = cur.fetchone()
            rev = (int(row[0]) if row else 0) + 1
            cur.execute(sql("INSERT INTO meta (k, v) VALUES ('assets_rev', ?) ON CONFLICT (k) DO UPDATE SET v=excluded.v"),
                        (str(rev),))
        return rev

    def assets_rev(self) -> int:
        v = self.meta_get("assets_rev")
        return int(v) if v else 0

    def meta_get(self, k: str) -> str | None:
        rows = self._q("SELECT v FROM meta WHERE k=?", (k,))
        return rows[0]["v"] if rows else None

    def meta_set(self, k: str, v: str) -> None:
        self._q("INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT (k) DO UPDATE SET v=excluded.v", (k, v))

    # 승인 요청
    def add_request(self, kind, script_name, script_hash, script_text, targets, sudo, actor) -> int:
        return self.db.insert(
            "INSERT INTO requests (ts, kind, script_name, script_hash, script_text, targets, sudo, actor, status)"
            " VALUES (?,?,?,?,?,?,?,?, 'pending') RETURNING id",
            (time.time(), kind, script_name, script_hash, script_text, json.dumps(targets), int(sudo), actor))

    @staticmethod
    def _req(d: dict) -> dict:
        d = dict(d)
        d["targets"] = json.loads(d["targets"])
        d["sudo"] = bool(d["sudo"])
        d["result"] = json.loads(d["result"]) if d["result"] else None
        return d

    def get_request(self, id: int) -> dict | None:
        rows = self._q("SELECT * FROM requests WHERE id=?", (id,))
        return self._req(rows[0]) if rows else None

    def list_requests(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self._q("SELECT * FROM requests WHERE status=? ORDER BY id DESC LIMIT 200", (status,))
        else:
            rows = self._q("SELECT * FROM requests ORDER BY id DESC LIMIT 200")
        return [self._req(r) for r in rows]

    def set_request(self, id: int, status: str, result=None) -> None:
        self._q("UPDATE requests SET status=?, result=? WHERE id=?",
                (status, json.dumps(result, ensure_ascii=False) if result is not None else None, id))

    def transition(self, id: int, frm: str, to: str) -> bool:
        """상태를 원자적으로 바꾼다. 두 사람이 동시에 승인해도 한 번만 성공한다."""
        with self.db.tx() as cur:
            cur.execute(self.db.sql("UPDATE requests SET status=? WHERE id=? AND status=?"), (to, id, frm))
            return cur.rowcount == 1

    def is_approved_hash(self, h: str) -> bool:
        return bool(self._q("SELECT 1 AS x FROM approved_hashes WHERE hash=?", (h,)))

    def approve_hash(self, h: str) -> None:
        self._q("INSERT INTO approved_hashes (hash, ts) VALUES (?,?) ON CONFLICT (hash) DO NOTHING", (h, time.time()))
