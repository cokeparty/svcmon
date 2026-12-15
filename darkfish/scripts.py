"""checks/ 스크립트 로드와 렌더링. 인벤토리 값은 허용 문자만, 비밀 값은 작은따옴표 인용."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

SAFE_VALUE = re.compile(r"^[A-Za-z0-9_./:@=,+ ?&%-]*$")
VAR_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
OS_DIR = {"linux": "linux", "solaris10": "solaris"}


@dataclass(frozen=True)
class Script:
    name: str
    os: str
    needs_sudo: bool
    text: str


def load_script(checks_dir: Path, name: str, os: str) -> Script:
    checks_dir = Path(checks_dir)
    for d in (OS_DIR.get(os, os), "common"):
        p = checks_dir / d / f"{name}.sh"
        if p.is_file():
            text = p.read_bytes().decode("utf-8").replace("\r\n", "\n")
            return Script(name, os, _needs_sudo(text), text)
    raise FileNotFoundError(f"점검 스크립트 없음: {name} ({os})")


def _needs_sudo(text: str) -> bool:
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        if re.match(r"^#\s*needs:\s*sudo\b", line):
            return True
    return False


def sh_quote(s: str) -> str:
    if any(c in s for c in "\n\r\0"):
        raise ValueError("줄바꿈이 들어간 값은 넘길 수 없음")
    return "'" + s.replace("'", "'\\''") + "'"


def render(script: Script, params: dict[str, str], secrets: dict[str, str] | None = None) -> str:
    lines = [f"# darkfish:{script.name}"]
    for k, v in params.items():
        if not VAR_NAME.match(k):
            raise ValueError(f"변수 이름 오류: {k!r}")
        if not SAFE_VALUE.match(v):
            raise ValueError(f"{k} 값에 허용되지 않는 문자: {v!r}")
        lines.append(f"{k}='{v}'")
    for k, v in (secrets or {}).items():
        if not VAR_NAME.match(k):
            raise ValueError(f"변수 이름 오류: {k!r}")
        lines.append(f"{k}={sh_quote(v)}")
    body = script.text if script.text.endswith("\n") or not script.text else script.text + "\n"
    return "\n".join(lines) + "\n" + body


def script_name(text: str) -> str | None:
    first = text.split("\n", 1)[0]
    return first[len("# darkfish:"):] if first.startswith("# darkfish:") else None


def script_hash(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()
