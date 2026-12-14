"""원격 실행 통제: checks/ 스크립트와 승인된 해시만 바로 실행, 나머지는 사람이 마스터 비밀번호로 승인.
자동 조치(auto: true)는 호출됐을 때만 돈다. 5분 주기 점검은 조치하지 않는다."""
from __future__ import annotations

import re
import threading
from pathlib import Path

from ruamel.yaml import YAML

from .light import ERROR_TEXT, check_hosts
from .model import Inventory
from .parse import Proc, parse_records
from .rules import match_procs
from .scripts import load_script, render, script_hash
from .vault import WrongPassword

MAX_OUT = 20000
KILL_TIMEOUT = 60  # TERM 후 30초를 기다린 뒤 KILL하므로 기본 30초 제한보다 길게
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _checks_scripts(checks_dir: Path) -> dict[str, bool]:
    """검토된 checks/ 스크립트의 해시 → 머리 주석의 sudo 필요 여부."""
    out = {}
    for p in Path(checks_dir).rglob("*.sh"):
        text = p.read_bytes().decode("utf-8").replace("\r\n", "\n")
        out[script_hash(text)] = bool(re.search(r"^#\s*needs:\s*sudo\b", text, re.M))
    return out


def _approval_key(h: str, sudo: bool) -> str:
    # 일반 권한으로 승인한 스크립트를 sudo로 다시 돌리면 새로 승인받아야 한다
    return f"{h}:{'sudo' if sudo else 'user'}"


def _execute(store, executor, text: str, targets: list[str], sudo: bool, actor: str, h: str,
             timeout: float | None = None) -> dict:
    script = text if text.startswith("# svcmon:") else f"# svcmon:adhoc\n{text}"
    res = executor.run_many([(t, script, sudo) for t in targets], timeout=timeout)
    out = {r.host: {"ok": r.ok, "exit": r.exit, "out": r.out[-MAX_OUT:], "error": r.error} for r in res}
    ok = sum(1 for r in res if r.ok and r.exit == 0)
    store.audit(actor, "run", h, targets, f"성공 {ok}/{len(res)}")
    return out


def submit_run(store, executor, checks_dir: Path, script_text: str, targets: list[str], sudo: bool, actor: str) -> dict:
    text = script_text.replace("\r\n", "\n")
    h = script_hash(text)
    checks = _checks_scripts(checks_dir)
    reviewed = h in checks and (not sudo or checks[h])  # checks/ 스크립트도 머리 주석에 없는 sudo는 승인 필요
    if reviewed or store.is_approved_hash(_approval_key(h, sudo)):
        rid = store.add_request("run", "adhoc", h, text, targets, sudo, actor)
        results = _execute(store, executor, text, targets, sudo, actor, h)
        store.set_request(rid, "done", results)
        return {"id": rid, "status": "done", "results": results}
    rid = store.add_request("run", "adhoc", h, text, targets, sudo, actor)
    store.audit(actor, "request", h, targets, "승인 대기")
    return {"id": rid, "status": "pending"}


def approve(store, vault, executor, req_id: int, master: str) -> dict:
    if not vault.check_master(master):
        raise WrongPassword("마스터 비밀번호가 틀렸습니다")
    req = store.get_request(req_id)
    if req is None:
        raise KeyError(req_id)
    if not store.transition(req_id, "pending", "running"):
        raise ValueError(f"이미 처리된 요청입니다({store.get_request(req_id)['status']})")
    if req["kind"] != "act":  # 조치(kill) 승인은 그 한 번에만 쓴다
        store.approve_hash(_approval_key(req["script_hash"], req["sudo"]))
    results = _execute(store, executor, req["script_text"], req["targets"], req["sudo"], "web", req["script_hash"],
                       timeout=KILL_TIMEOUT if req["kind"] == "act" else None)
    store.set_request(req_id, "done", results)
    return {"id": req_id, "status": "done", "results": results}


def reject(store, req_id: int) -> None:
    req = store.get_request(req_id)
    if req is None:
        raise KeyError(req_id)
    if not store.transition(req_id, "pending", "rejected"):
        raise ValueError(f"이미 처리된 요청입니다({store.get_request(req_id)['status']})")
    store.audit("web", "reject", req["script_hash"], req["targets"], "거절")


def plan_dedupe(procs: list[Proc], owners: dict[int, int] | None, ports: tuple[int, ...]) -> tuple[list[int], str | None]:
    if len(procs) < 2:
        return [], "중복 아님"
    if owners is None:
        return [], "포트 보유 확인 불가(lsof 없음)"
    pids = {p.pid for p in procs}
    holders = {pid for port, pid in owners.items() if port in ports and pid in pids}
    if not holders:
        return [], "포트를 쥔 프로세스가 없음"
    if len(holders) > 1:
        return [], "여러 프로세스가 포트를 나눠 쥠"
    return sorted(pids - holders), None


def _etime_secs(etime: str) -> int:
    days, _, rest = etime.rpartition("-")
    parts = [int(x) for x in rest.split(":") if x.isdigit()]
    secs = 0
    for x in parts:
        secs = secs * 60 + x
    return secs + (int(days) * 86400 if days.isdigit() else 0)


def _dedupe(inv, executor, store, checks_dir, spec, svc, actor) -> dict:
    if not svc.home:
        return {"status": "noop", "detail": "home(CATALINA_BASE)이 인벤토리에 없어 중복을 판단할 수 없습니다"}
    hc = check_hosts(inv, executor, checks_dir, [svc.host])[svc.host]
    if hc.collect is None:
        return {"status": "noop", "detail": f"서버 점검 불가: {ERROR_TEXT.get(hc.error, hc.error)}"}
    c = hc.collect
    procs = match_procs(svc, c.procs)
    owners = None if (c.owner_unavailable and not c.owners) else c.owners
    pids, reason = plan_dedupe(procs, owners, svc.ports)
    if reason == "중복 아님":
        return {"status": "noop", "detail": reason}
    host = inv.hosts[svc.host]
    script = load_script(checks_dir, "killpids", host.os)
    match = f"-Dcatalina.base={svc.home.rstrip('/')}"  # 죽이기 직전에 명령줄을 다시 확인(PID 재사용 방지)
    if reason is None and spec.get("auto"):
        text = render(script, {"PIDS": " ".join(map(str, pids)), "MATCH": match})
        h = script_hash(text)
        r = executor.run(svc.host, text, script.needs_sudo, timeout=KILL_TIMEOUT)
        killed = parse_records(r.out).other.get("killed", [])
        ok = r.ok and r.exit == 0
        store.audit(actor, "act", h, [svc.host], f"dedupe-tomcat {svc.id} PID {pids}: "
                    + (f"{killed}" if ok else f"실패 {r.error or 'exit ' + str(r.exit)}"))
        return {"status": "done" if ok else "error",
                "detail": {"pids": pids, "killed": killed, "error": r.error or (None if ok else (r.err or r.out)[-300:])}}
    # 자동으로 판단할 수 없으면 가장 오래 돈 프로세스를 남기는 안으로 승인을 요청한다(사람이 내용을 보고 결정)
    if not pids:
        keep = max(procs, key=lambda p: _etime_secs(p.etime))
        pids = sorted(p.pid for p in procs if p.pid != keep.pid)
    text = render(script, {"PIDS": " ".join(map(str, pids)), "MATCH": match})
    h = script_hash(text)
    rid = store.add_request("act", f"killpids:{spec['name']}:{svc.id}", h, text, [svc.host], script.needs_sudo, actor)
    store.audit(actor, "request", h, [svc.host], f"dedupe-tomcat {svc.id}: {reason or '자동 실행 아님'}")
    return {"status": "pending", "detail": {"request_id": rid, "reason": reason or "자동 실행 아님", "pids": pids}}


ACTIONS = {"dedupe-tomcat": _dedupe}


def load_action(actions_dir: Path, name: str) -> dict:
    f = Path(actions_dir) / f"{name}.yaml"
    if name not in ACTIONS or not f.is_file():
        raise KeyError(f"없는 조치: {name}")
    return YAML(typ="safe").load(f.read_text(encoding="utf-8")) or {}


def act(inv: Inventory, executor, store, checks_dir: Path, actions_dir: Path, action: str, service_id: str, actor: str) -> dict:
    spec = load_action(actions_dir, action)
    svc = inv.services[service_id]
    if spec.get("applies_to") and spec["applies_to"] != svc.type:
        return {"status": "noop", "detail": f"{action}은 {spec['applies_to']}에만 적용됩니다"}
    lock = _lock_for(service_id)
    if not lock.acquire(blocking=False):
        return {"status": "noop", "detail": "이미 조치 중입니다"}
    try:
        return ACTIONS[action](inv, executor, store, checks_dir, spec, svc, actor)
    finally:
        lock.release()
