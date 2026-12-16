"""SSH 실행기: 스크립트를 stdin으로 흘려보내고 결과만 받는다. 대상 서버에 파일을 남기지 않는다."""
from __future__ import annotations

import io
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import paramiko

from .model import Host, Inventory
from .vault import Credential

SHELL = {"linux": "sh", "solaris10": "/usr/xpg4/bin/sh"}


@dataclass
class RunResult:
    host: str
    ok: bool
    exit: int | None
    out: str
    error: str | None
    secs: float
    err: str = ""


SOLARIS_SUDO_PATH = "PATH=$PATH:/usr/local/bin:/opt/csw/bin:/usr/sfw/bin; export PATH; "  # Solaris 10은 sudo가 기본 PATH 밖에 있다
SUDO_ERRORS = ("incorrect password", "Sorry, try again", "is not in the sudoers", "not allowed to execute")


def remote_command(os: str, sudo: bool) -> str:
    base = f"{SHELL[os]} -s"
    if not sudo:
        return base
    return (SOLARIS_SUDO_PATH if os == "solaris10" else "") + f"sudo -k -S -p '' {base}"


def stdin_payload(script: str, sudo_password: str | None) -> str:
    if not script.endswith("\n"):
        script += "\n"
    return (sudo_password + "\n" + script) if sudo_password is not None else script


class _RecordPolicy(paramiko.MissingHostKeyPolicy):
    """처음 보는 호스트 키만 공용 known_hosts에 추가한다. 바뀐 키는 paramiko가 BadHostKeyException으로 막는다."""

    def __init__(self, ex: "Executor"):
        self.ex = ex

    def missing_host_key(self, client, hostname, key):
        with self.ex._hk_lock:
            self.ex._hostkeys.add(hostname, key.get_name(), key)
            self.ex._hostkeys.save(str(self.ex.known_hosts))


def _load_pkey(cred: Credential):
    for cls in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return cls.from_private_key(io.StringIO(cred.key_text), password=cred.key_pass)
        except (paramiko.SSHException, ValueError):
            continue
    raise paramiko.AuthenticationException("키 형식을 읽을 수 없음")


class Executor:
    def __init__(self, inv: Inventory, creds, known_hosts: Path, connect_timeout: float = 5.0,
                 cmd_timeout: float = 30.0, client_factory=paramiko.SSHClient):
        self.inv, self.creds, self.known_hosts = inv, creds, Path(known_hosts)
        self.connect_timeout, self.cmd_timeout = connect_timeout, cmd_timeout
        self.client_factory = client_factory
        self._hk_lock = threading.Lock()
        self.blocked: set[str] = set()  # 인증에 실패한 자격 증명 이름: 계정 잠금을 막으려고 다시 저장·시험할 때까지 쓰지 않는다
        self._hostkeys = paramiko.HostKeys()
        if self.known_hosts.is_file():
            self._hostkeys.load(str(self.known_hosts))

    def _result(self, host, t0, exit=None, out="", error=None, err=""):
        return RunResult(host, error is None, exit, out, error, round(time.monotonic() - t0, 3), err)

    def unblock(self, cred_name: str) -> None:
        self.blocked.discard(cred_name)

    def detect_os(self, host_name: str) -> tuple[str | None, RunResult]:
        """자산에 OS가 없을 때: 로그인 셸로 uname -s만 실행한다(SunOS → solaris10, Linux → linux)."""
        t0 = time.monotonic()
        host = self.inv.hosts[host_name]
        cred = self.creds.get(host.credential) if host.credential else None
        if cred is None:
            return None, self._result(host_name, t0, error="nocred")
        if host.credential in self.blocked:
            return None, self._result(host_name, t0, error="auth_blocked")
        exit, out, err, error = self._exec(host, cred, "uname -s", "", pty=False, cmd_timeout=10)
        if error == "auth":
            self.blocked.add(host.credential)
        name = out.strip().split("\n")[0] if error is None else ""
        os = {"SunOS": "solaris10", "Linux": "linux"}.get(name)
        if error is None and os is None:
            error = "unknown_os"
        return os, self._result(host_name, t0, exit, out, error, err)

    def run(self, host_name: str, script: str, sudo: bool = False, timeout: float | None = None) -> RunResult:
        t0 = time.monotonic()
        host = self.inv.hosts[host_name]
        if host.os == "windows":
            return self._result(host_name, t0, error="no_ssh")
        cred = self.creds.get(host.credential) if host.credential else None
        if cred is None:
            return self._result(host_name, t0, error="nocred")
        sudo_name = host.sudo_credential or host.credential
        if host.credential in self.blocked or (sudo and sudo_name in self.blocked):
            return self._result(host_name, t0, error="auth_blocked")
        sudo_pw = None
        if sudo:
            sc = self.creds.get(sudo_name)
            if sc is None or not sc.password:
                return self._result(host_name, t0, error="nocred")
            sudo_pw = sc.password
        cmd = remote_command(host.os, sudo)
        payload = stdin_payload(script, sudo_pw)
        cmd_timeout = timeout or self.cmd_timeout
        exit, out, err, error = self._exec(host, cred, cmd, payload, pty=False, cmd_timeout=cmd_timeout)
        if sudo and error is None and "must have a tty" in err:
            # PTY에서는 채널 EOF가 셸에 전달되지 않으므로 끝에 exit를 붙인다
            exit, out, err, error = self._exec(host, cred, cmd, payload + "exit\n", pty=True, cmd_timeout=cmd_timeout)
        if sudo_pw:
            out = "\n".join(l for l in out.split("\n") if l.rstrip("\r") != sudo_pw)
        out = out.replace("\r\n", "\n")
        if sudo and error is None and any(s in err or s in out for s in SUDO_ERRORS):
            error = "sudo"
        if error == "auth":
            self.blocked.add(host.credential)
        elif error == "sudo":
            self.blocked.add(sudo_name)
        return self._result(host_name, t0, exit, out, error, err)

    def _connect(self, client, host: Host, cred: Credential) -> None:
        with self._hk_lock:
            if self.known_hosts.is_file():
                client.load_host_keys(str(self.known_hosts))
        client.set_missing_host_key_policy(_RecordPolicy(self))
        kw = dict(port=host.port, username=cred.user, timeout=self.connect_timeout,
                  banner_timeout=self.connect_timeout, auth_timeout=self.connect_timeout,
                  look_for_keys=False, allow_agent=False)
        if cred.key_text:
            kw["pkey"] = _load_pkey(cred)
        else:
            kw["password"] = cred.password
        if host.legacy_algos:
            # 구형 Solaris: ssh-rsa(SHA1) 서명만 아는 서버를 위해 rsa-sha2 서명을 끈다
            kw["disabled_algorithms"] = {"pubkeys": ["rsa-sha2-256", "rsa-sha2-512"]}
        client.connect(host.ip, **kw)

    def _exec(self, host: Host, cred: Credential, cmd: str, payload: str, pty: bool, cmd_timeout: float):
        box: dict = {}
        client = self.client_factory()

        def work():
            try:
                self._connect(client, host, cred)
                stdin, stdout, stderr = client.exec_command(cmd, timeout=cmd_timeout, get_pty=pty)
                stdin.write(payload)
                stdin.flush()
                stdin.channel.shutdown_write()
                out = stdout.read().decode("utf-8", "replace")
                err = stderr.read().decode("utf-8", "replace")
                box["r"] = (stdout.channel.recv_exit_status(), out, err, None)
            except paramiko.BadHostKeyException:
                box["r"] = (None, "", "", "hostkey_changed")
            except paramiko.AuthenticationException:
                box["r"] = (None, "", "", "auth")
            except (socket.timeout, TimeoutError):
                box["r"] = (None, "", "", "timeout")
            except (OSError, paramiko.SSHException, EOFError) as e:
                box["r"] = (None, "", str(e), "network")

        th = threading.Thread(target=work, daemon=True)
        th.start()
        th.join(self.connect_timeout + cmd_timeout)
        try:
            client.close()
        except Exception:
            pass
        if th.is_alive():
            return None, "", "", "timeout"
        return box.get("r", (None, "", "", "network"))

    def run_many(self, jobs: list[tuple[str, str, bool]], workers: int = 30, timeout: float | None = None) -> list[RunResult]:
        if not jobs:
            return []
        with ThreadPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
            return list(pool.map(lambda j: self.run(*j, timeout=timeout), jobs))

    def accept_new_hostkey(self, host_name: str) -> None:
        host = self.inv.hosts[host_name]
        name = host.ip if host.port == 22 else f"[{host.ip}]:{host.port}"
        with self._hk_lock:
            if name in self._hostkeys:
                del self._hostkeys[name]
            self._hostkeys.save(str(self.known_hosts))
