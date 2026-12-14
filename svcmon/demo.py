"""데모 모드용 가짜 실행기: demo/outputs/<host>.<script>.txt를 돌려준다. 파일이 없으면 접속 타임아웃으로 본다."""
from __future__ import annotations

from pathlib import Path

from .scripts import script_name
from .ssh import RunResult


class DemoExecutor:
    def __init__(self, outputs_dir: Path):
        self.outputs_dir = Path(outputs_dir)
        self.accepted: list[str] = []

    def run(self, host: str, script: str, sudo: bool = False) -> RunResult:
        name = script_name(script) or "adhoc"
        f = self.outputs_dir / f"{host}.{name}.txt"
        if f.is_file():
            return RunResult(host, True, 0, f.read_text(encoding="utf-8"), None, 0.05)
        if (self.outputs_dir / f"{host}.collect.txt").is_file():
            return RunResult(host, True, 0, "", None, 0.05)  # 서버는 살아 있고 이 스크립트 출력만 없음
        return RunResult(host, False, None, "", "timeout", 5.0)

    def run_many(self, jobs, workers: int = 30) -> list[RunResult]:
        return [self.run(*j) for j in jobs]

    def accept_new_hostkey(self, host: str) -> None:
        self.accepted.append(host)
