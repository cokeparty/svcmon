"""서비스 종류별 프로세스 판별과 상태 판정 (설계서 8장)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import Service
from .parse import Proc


@dataclass
class SvcCheck:
    service: str
    status: str  # ok | warn | fail | unknown
    reasons: list[str] = field(default_factory=list)
    pids: list[int] = field(default_factory=list)
    dup: bool = False
    verified: list[str] = field(default_factory=list)  # 실제로 확인한 항목: process, port, health
    detected_home: str | None = None  # 자산에 톰캣 home이 없어 포트로 찾아낸 CATALINA_BASE


def _tomcat(svc: Service, p: Proc) -> bool:
    if "java" not in p.args:
        return False
    tokens = p.args.split()
    if svc.home is None:
        return any(t.startswith("-Dcatalina.base=") for t in tokens)
    home = svc.home.rstrip("/")
    return any(t in (f"-Dcatalina.base={home}", f"-Dcatalina.base={home}/") for t in tokens)


def _match_one(svc: Service, p: Proc) -> bool:
    a = p.args
    t = svc.type
    if t == "tomcat":
        return _tomcat(svc, p)
    if t == "nginx":
        return a.startswith("nginx: master")
    if t == "apache":
        return p.user == "root" and re.search(r"(^|/)(httpd|apache2)(\s|$)", a) is not None
    if t == "postgres":
        return re.search(r"(^|/)postgres\s.*-D\s", a) is not None or re.search(r"(^|/)postmaster(\s|$)", a) is not None
    if t == "oracle":
        sid = svc.db.sid if svc.db else None
        first = a.split()[0] if a.split() else ""
        return first == f"ora_pmon_{sid}" if sid else first.startswith("ora_pmon_")
    if t == "tibero":
        return re.search(r"(^|/)tbsvr(\s|$)", a) is not None
    if t == "python":
        try:
            return bool(svc.match) and re.search(svc.match, a) is not None
        except re.error:  # 잘못된 패턴 하나가 전체 점검을 멈추지 않게
            return False
    return False  # iis: 외부 점검만


def match_procs(svc: Service, procs: list[Proc]) -> list[Proc]:
    return [p for p in procs if _match_one(svc, p)]


def judge(svc: Service, matched: list[Proc], listens: set[int], health_code: str | None) -> SvcCheck:
    fails: list[str] = []
    warns: list[str] = []
    if svc.type != "iis" and not matched:
        fails.append("프로세스 없음")
    for port in svc.ports:
        if port not in listens:
            fails.append(f"포트 {port} LISTEN 아님")
    if health_code is not None:
        if health_code == "nocurl":
            warns.append("헬스 URL 확인 불가(curl/wget 없음)")
        elif health_code == "000":
            fails.append("헬스 URL 응답 없음")
        elif not health_code.startswith(("2", "3")):
            fails.append(f"헬스 URL 응답 {health_code}")
    dup = svc.type == "tomcat" and len(matched) >= 2
    if dup:
        warns.append(f"프로세스 {len(matched)}개(중복)")
    status = "fail" if fails else "warn" if warns else "ok"
    verified = ((["process"] if svc.type != "iis" else []) + (["port"] if svc.ports else [])
                + (["health"] if health_code not in (None, "nocurl") else []))
    return SvcCheck(svc.id, status, fails + warns, [p.pid for p in matched], dup, verified)


def zombies(procs: list[Proc]) -> list[Proc]:
    return [p for p in procs if p.stat.startswith("Z")]
