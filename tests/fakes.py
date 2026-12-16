"""시험용 가짜 실행기·probe·자격 증명. 회사 서버 없이 점검 로직을 시험한다."""
from __future__ import annotations

import threading
import time
from urllib.parse import urlsplit

from darkfish.scripts import script_name
from darkfish.ssh import RunResult
from darkfish.vault import Credential


def ok(text: str = "") -> RunResult:
    return RunResult("", True, 0, text, None, 0.0)


def err(kind: str) -> RunResult:
    return RunResult("", False, None, "", kind, 0.0)


def rec(*rows) -> str:
    return "".join("\t".join(str(x) for x in r) + "\n" for r in rows)


class FakeExecutor:
    def __init__(self, results: dict | None = None, by_script: dict | None = None, delay: float = 0.0,
                 os: dict | None = None, os_error: str = "timeout"):
        self.results, self.by_script, self.delay = results or {}, by_script or {}, delay
        self.os, self.os_error = os or {}, os_error
        self.calls_summary: list[tuple[str, str, bool]] = []
        self.scripts: list[tuple[str, str, str]] = []
        self.accepted: list[str] = []
        self.timeouts: list[float | None] = []
        self.unblocked: list[str] = []
        self._lock = threading.Lock()

    def run(self, host: str, script: str, sudo: bool = False, timeout: float | None = None) -> RunResult:
        name = script_name(script)
        with self._lock:
            self.calls_summary.append((host, name, sudo))
            self.scripts.append((host, name, script))
            self.timeouts.append(timeout)
        if self.delay:
            time.sleep(self.delay)
        v = self.by_script.get((host, name), self.results.get(host, ""))
        r = ok(v) if isinstance(v, str) else v
        return RunResult(host, r.ok, r.exit, r.out, r.error, r.secs, r.err)

    def run_many(self, jobs, workers: int = 30, timeout: float | None = None) -> list[RunResult]:
        return [self.run(*j, timeout=timeout) for j in jobs]

    def detect_os(self, host: str):
        os = self.os.get(host, "linux")
        return os, RunResult(host, os is not None, 0 if os else None, "", None if os else self.os_error, 0.01)

    def accept_new_hostkey(self, host: str) -> None:
        self.accepted.append(host)

    def unblock(self, name: str) -> None:
        self.unblocked.append(name)


def _pick(v, keys, default):
    if isinstance(v, dict):
        for k in keys:
            if k in v:
                return v[k]
        return v.get("*", default)
    return v


class FakeProbe:
    def __init__(self, tcp="ok", http=200, tls_days=None, resolve=None):
        self.tcp, self.http, self.tls_days, self.resolve_v = tcp, http, tls_days, resolve
        self.calls: list[tuple] = []

    def tcp_check(self, host, port, timeout=3.0):
        self.calls.append(("tcp", host, port))
        return _pick(self.tcp, (f"{host}:{port}", host), "ok"), 1

    def http_check(self, url, timeout=5.0, host_header=None, connect_ip=None):
        self.calls.append(("http", url, connect_ip))
        keys = [connect_ip.split(":")[0]] if connect_ip else []
        keys.append(urlsplit(url).hostname)
        s = _pick(self.http, keys, 200)
        if s is None:
            return {"status": None, "ms": 1, "error": "timeout", "waf_suspect": False}
        return {"status": s, "ms": 1, "error": None, "waf_suspect": s in (403, 406)}

    def tls_days_left(self, host, port, server_name, timeout=5.0):
        return _pick(self.tls_days, (host, server_name), None)

    def resolve(self, name, dns_server=None):
        self.calls.append(("resolve", name, dns_server))
        v = self.resolve_v
        return list(v) if isinstance(v, (list, tuple)) else _pick(v, (name,), []) if v else []


class FakeCreds(dict):
    def get(self, name):
        return super().get(name)


DB_CREDS = {"tibero-ro": Credential("ro", "ro-pw")}

# was01: 같은 CATALINA_BASE 톰캣 2개(2101이 8080 보유)
WAS01_DUP = rec(
    ("proc", 2101, 1, "tomcat", "12-03:11:02", "S", "/usr/jdk/bin/java -Dcatalina.base=/app/tomcat_portal org.apache.catalina.startup.Bootstrap start"),
    ("proc", 2290, 1, "tomcat", "00:41:10", "S", "/usr/jdk/bin/java -Dcatalina.base=/app/tomcat_portal org.apache.catalina.startup.Bootstrap start"),
    ("listen", "*", 8080), ("addr", "10.1.2.11"),
    ("health", "http://127.0.0.1:8080/portal/health", 200),
)
WAS01_OK = rec(
    ("proc", 2101, 1, "tomcat", "12-03:11:02", "S", "/usr/jdk/bin/java -Dcatalina.base=/app/tomcat_portal org.apache.catalina.startup.Bootstrap start"),
    ("listen", "*", 8080), ("addr", "10.1.2.11"),
    ("health", "http://127.0.0.1:8080/portal/health", 200),
)
DB01_OK = rec(("proc", 500, 1, "tibero", "40-00:00:00", "S", "tbsvr -t NORMAL -SVR_SID TIBERO"),
              ("listen", "*", 8629), ("addr", "10.1.3.21"))
WEB_OK = {h: rec(("proc", 300, 1, "root", "10-00:00:00", "Ss", "nginx: master process /usr/sbin/nginx"),
                 ("listen", "0.0.0.0", 80), ("addr", ip))
          for h, ip in (("web01", "10.1.2.31"), ("web02", "10.1.2.32"))}
ALL_OK = {"was01": WAS01_OK, "db01": DB01_OK, **WEB_OK}
