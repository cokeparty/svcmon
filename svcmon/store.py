"""SQLite 저장소: 점검 결과·상태 변화·승인 요청·감사 로그."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS results (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, target TEXT, status TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS results_ts ON results(ts);
CREATE TABLE IF NOT EXISTS latest (kind TEXT, target TEXT, ts REAL, status TEXT, detail TEXT, PRIMARY KEY (kind, target));
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, target TEXT, old TEXT, new TEXT);
CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, script_name TEXT, script_hash TEXT,
    script_text TEXT, targets TEXT, sudo INTEGER, actor TEXT, status TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS approved_hashes (hash TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, ts REAL, actor TEXT, what TEXT, script_hash TEXT, targets TEXT, summary TEXT);
"""


class Store:
    def __init__(self, db_path: Path, audit_log_path: Path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.audit_log_path = Path(audit_log_path)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._db.execute(sql, args)
            rows = cur.fetchall()
            self._db.commit()
            return rows

    # 점검 결과
    def put_result(self, kind: str, target: str, status: str, detail: dict) -> None:
        ts = time.time()
        d = json.dumps(detail, ensure_ascii=False)
        with self._lock:
            row = self._db.execute("SELECT status FROM latest WHERE kind=? AND target=?", (kind, target)).fetchone()
            old = row["status"] if row else None
            self._db.execute("INSERT INTO results (ts, kind, target, status, detail) VALUES (?,?,?,?,?)",
                             (ts, kind, target, status, d))
            self._db.execute("INSERT OR REPLACE INTO latest VALUES (?,?,?,?,?)", (kind, target, ts, status, d))
            if old != status:
                self._db.execute("INSERT INTO events (ts, kind, target, old, new) VALUES (?,?,?,?,?)",
                                 (ts, kind, target, old, status))
            self._db.commit()

    def latest(self, kind: str) -> dict[str, dict]:
        return {r["target"]: {"ts": r["ts"], "status": r["status"], "detail": json.loads(r["detail"])}
                for r in self._q("SELECT * FROM latest WHERE kind=?", (kind,))}

    def events(self, target: str | None = None, limit: int = 100) -> list[dict]:
        if target is None:
            rows = self._q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._q("SELECT * FROM events WHERE target=? ORDER BY id DESC LIMIT ?", (target, limit))
        return [dict(r) for r in reversed(rows)]

    def prune(self, days: int = 30) -> int:
        cutoff = time.time() - days * 86400
        with self._lock:
            n = self._db.execute("DELETE FROM results WHERE ts < ?", (cutoff,)).rowcount
            self._db.execute("DELETE FROM latest WHERE ts < ?", (cutoff,))
            self._db.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
            self._db.commit()
            return n

    # 승인 요청
    def add_request(self, kind, script_name, script_hash, script_text, targets, sudo, actor) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO requests (ts, kind, script_name, script_hash, script_text, targets, sudo, actor, status)"
                " VALUES (?,?,?,?,?,?,?,?, 'pending')",
                (time.time(), kind, script_name, script_hash, script_text, json.dumps(targets), int(sudo), actor))
            self._db.commit()
            return cur.lastrowid

    @staticmethod
    def _req(r: sqlite3.Row) -> dict:
        d = dict(r)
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
        with self._lock:
            n = self._db.execute("UPDATE requests SET status=? WHERE id=? AND status=?", (to, id, frm)).rowcount
            self._db.commit()
            return n == 1

    def is_approved_hash(self, h: str) -> bool:
        return bool(self._q("SELECT 1 FROM approved_hashes WHERE hash=?", (h,)))

    def approve_hash(self, h: str) -> None:
        self._q("INSERT OR IGNORE INTO approved_hashes VALUES (?,?)", (h, time.time()))

    # 감사
    def audit(self, actor: str, what: str, script_hash: str, targets: list[str], summary: str) -> None:
        ts = time.time()
        self._q("INSERT INTO audit (ts, actor, what, script_hash, targets, summary) VALUES (?,?,?,?,?,?)",
                (ts, actor, what, script_hash, ",".join(targets), summary))
        line = "\t".join([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)), actor, what, script_hash,
                          ",".join(targets), summary.replace("\n", " ")])
        with self._lock, self.audit_log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def audit_rows(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in reversed(self._q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)))]
