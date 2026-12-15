"""DB 점검: DB 서버에 SSH로 들어가 그 서버의 클라이언트를 읽기 전용 계정으로 실행한다."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from .light import ERROR_TEXT
from .model import Inventory
from .parse import parse_records
from .scripts import load_script, render, sh_quote


@dataclass
class DbResult:
    service: str
    login_ok: bool
    error: str | None
    sessions: dict[str, int] | None
    lock_waits: int | None


def parse_db(rows: list[list[str]]) -> DbResult:
    login_ok, error, sessions, lock, nopriv = False, None, {}, None, []
    for r in rows:
        if r[0] == "login":
            login_ok = len(r) > 1 and r[1] == "ok"
            if not login_ok:
                error = r[2] if len(r) > 2 else "로그인 실패"
        elif r[0] == "sess" and len(r) >= 3:
            try:
                sessions[r[1]] = sessions.get(r[1], 0) + int(r[2])
            except ValueError:
                pass
        elif r[0] == "lock" and len(r) >= 2 and r[1].isdigit():
            lock = int(r[1])
        elif r[0] == "nopriv":
            nopriv.append(r[1] if len(r) > 1 else "?")
    if not login_ok and error is None:
        error = "DB 점검 결과 없음"
    return DbResult("", login_ok, error, sessions if sessions or not (nopriv or not login_ok) else None, lock)


def db_job(inv: Inventory, creds, checks_dir: Path, service_id: str) -> tuple[str, str, bool]:
    svc = inv.services[service_id]
    if svc.db is None:
        raise ValueError(f"{service_id}에 db 설정이 없습니다")
    cred = creds.get(svc.db.credential)
    if cred is None or not cred.password:
        raise LookupError(f"DB 계정 '{svc.db.credential}'이 금고에 없습니다")
    host = inv.hosts[svc.host]
    script = load_script(checks_dir, f"db_{svc.type}", host.os)
    # 비대화형 SSH에서는 프로필이 안 읽히므로 인벤토리 env를 직접 export
    exports = "".join(f"export {k}={sh_quote(v)}\n" for k, v in svc.db.env)
    params = {"SID": svc.db.sid or "", "DBNAME": svc.db.dbname or "", "DBHOST": inv.service_addr(service_id),
              "PORT": str(svc.db.port or (svc.ports[0] if svc.ports else ""))}
    text = render(replace(script, text=exports + script.text), params, {"DBUSER": cred.user, "DBPASS": cred.password})
    return svc.host, text, False


def run_db(inv: Inventory, executor, creds, checks_dir: Path, service_id: str) -> DbResult:
    try:
        host, text, sudo = db_job(inv, creds, checks_dir, service_id)
    except (ValueError, LookupError) as e:
        return DbResult(service_id, False, str(e), None, None)
    r = executor.run(host, text, sudo)
    if r.error:
        return DbResult(service_id, False, f"서버 점검 불가: {ERROR_TEXT.get(r.error, r.error)}", None, None)
    res = parse_db(parse_records(r.out).db)
    res.service = service_id
    return res
