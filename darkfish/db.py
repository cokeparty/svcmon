"""DB 연결 계층: SQLite(기본)와 PostgreSQL(pg8000)을 같은 방식으로 쓴다. SQL은 두 DB가 같이 아는 문법만 쓴다."""
from __future__ import annotations

import configparser
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit


def resolve_url(app_dir: Path, data_dir: Path, demo: bool = False) -> str:
    """DARKFISH_DB_URL → darkfish.ini [db] url → data/(demo-)darkfish.db 순서."""
    env = os.environ.get("DARKFISH_DB_URL")
    if env:
        return env
    ini = Path(app_dir) / "darkfish.ini"
    if ini.is_file() and not demo:
        cp = configparser.ConfigParser()
        cp.read(ini, encoding="utf-8")
        url = cp.get("db", "url", fallback="").strip()
        if url:
            return url
    return f"sqlite:///{Path(data_dir) / (('demo-' if demo else '') + 'darkfish.db')}"


class Conn:
    def __init__(self, raw, dialect: str):
        self.raw = raw
        self.dialect = dialect
        self.lock = threading.RLock()  # 연결 하나를 여러 스레드가 나눠 쓰므로 직렬화

    @staticmethod
    def translate(sql: str, dialect: str) -> str:
        return sql.replace("?", "%s") if dialect == "pg" else sql

    def sql(self, s: str) -> str:
        return self.translate(s, self.dialect)

    def _rows(self, cur) -> list[dict]:
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.tx() as cur:
            cur.execute(self.sql(sql), args)
            return self._rows(cur)

    def insert(self, sql: str, args: tuple = ()) -> int:
        return self.q(sql, args)[0]["id"]

    @contextmanager
    def tx(self):
        with self.lock:
            cur = self.raw.cursor()
            try:
                yield cur
                self.raw.commit()
            except BaseException:
                self.raw.rollback()
                raise


def connect(url: str) -> Conn:
    u = urlsplit(url)
    if u.scheme == "sqlite":
        path = url[len("sqlite:///"):]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        return Conn(sqlite3.connect(path, check_same_thread=False), "sqlite")
    if u.scheme in ("postgresql", "postgres"):
        import pg8000.dbapi
        raw = pg8000.dbapi.connect(user=unquote(u.username or ""), password=unquote(u.password or ""),
                                   host=u.hostname or "localhost", port=u.port or 5432, database=u.path.lstrip("/"))
        return Conn(raw, "pg")
    raise ValueError(f"지원하지 않는 DB 주소: {u.scheme}")
