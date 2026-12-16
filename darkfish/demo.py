"""데모 모드용 가짜 실행기: demo/outputs/<host>.<script>.txt를 돌려준다. 파일이 없으면 접속 타임아웃으로 본다."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from .scripts import script_name
from .ssh import RunResult


class DemoExecutor:
    def __init__(self, outputs_dir: Path):
        self.outputs_dir = Path(outputs_dir)
        self.accepted: list[str] = []

    def run(self, host: str, script: str, sudo: bool = False, timeout: float | None = None) -> RunResult:
        name = script_name(script) or "adhoc"
        f = self.outputs_dir / f"{host}.{name}.txt"
        if f.is_file():
            return RunResult(host, True, 0, f.read_text(encoding="utf-8"), None, 0.05)
        if (self.outputs_dir / f"{host}.collect.txt").is_file():
            return RunResult(host, True, 0, "", None, 0.05)  # 서버는 살아 있고 이 스크립트 출력만 없음
        return RunResult(host, False, None, "", "timeout", 5.0)

    def run_many(self, jobs, workers: int = 30, timeout: float | None = None) -> list[RunResult]:
        return [self.run(*j) for j in jobs]

    def detect_os(self, host: str):
        # 데모: 출력 파일이 있으면 linux로 본다(was01·was43처럼 solaris 데모는 자산에 os가 적혀 있다)
        ok = (self.outputs_dir / f"{host}.collect.txt").is_file()
        return ("linux" if ok else None), RunResult(host, ok, 0 if ok else None, "", None if ok else "timeout", 0.05)

    def accept_new_hostkey(self, host: str) -> None:
        self.accepted.append(host)

    def unblock(self, name: str) -> None:
        pass


class DemoProbe:
    """데모 모드의 PC 쪽 점검: 실제 네트워크 대신 demo/outputs/probe.json의 답을 쓴다."""

    def __init__(self, outputs_dir: Path):
        f = Path(outputs_dir) / "probe.json"
        self.d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}

    def _pick(self, kind, keys, default):
        m = self.d.get(kind, {})
        for k in keys:
            if k in m:
                return m[k]
        return m.get("*", default)

    def tcp_check(self, host, port, timeout=3.0):
        return self._pick("tcp", (f"{host}:{port}", host), "ok"), 3

    def http_check(self, url, timeout=5.0, host_header=None, connect_ip=None):
        keys = ([connect_ip.split(":")[0]] if connect_ip else []) + [urlsplit(url).hostname]
        s = self._pick("http", keys, 200)
        if s is None:
            return {"status": None, "ms": 3000, "error": "timeout", "waf_suspect": False}
        return {"status": s, "ms": 12, "error": None, "waf_suspect": s in (403, 406)}

    def tls_days_left(self, host, port, server_name, timeout=5.0):
        return self._pick("tls_days", (host, server_name), None)

    def resolve(self, name, dns_server=None):
        return list(self._pick("resolve", (name,), []))
