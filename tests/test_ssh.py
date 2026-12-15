import time
from dataclasses import dataclass

import paramiko

from darkfish.model import Host, Inventory
from darkfish.ssh import Executor, remote_command, stdin_payload
from darkfish.vault import Credential


@dataclass
class Call:
    host: str
    cmd: str
    get_pty: bool


class Recorder:
    def __init__(self):
        self.calls, self.stdin, self.cmd, self.connects = [], "", "", 0


class FakeChan:
    def __init__(self, exit):
        self.exit = exit

    def recv_exit_status(self):
        return self.exit

    def shutdown_write(self):
        pass


class FakeIn:
    def __init__(self, rec):
        self.rec, self.channel = rec, FakeChan(0)

    def write(self, d):
        self.rec.stdin += d

    def flush(self):
        pass


class FakeOut:
    def __init__(self, data, exit, delay, client):
        self.data, self.channel, self.delay, self.client = data, FakeChan(exit), delay, client

    def read(self):
        end = time.monotonic() + self.delay
        while time.monotonic() < end:
            if self.client.closed:
                raise OSError("closed")
            time.sleep(0.01)
        return self.data.encode()


class FakeClient:
    def __init__(self, rec, cfg):
        self.rec, self.cfg, self.closed, self.host = rec, cfg, False, None

    def load_host_keys(self, path):
        pass

    def set_missing_host_key_policy(self, p):
        pass

    def connect(self, hostname, **kw):
        self.host = hostname
        self.rec.connects += 1
        if self.cfg.get("raise_on_connect"):
            raise self.cfg["raise_on_connect"]

    def exec_command(self, cmd, timeout=None, get_pty=False):
        self.rec.calls.append(Call(self.host, cmd, get_pty))
        self.rec.cmd, self.rec.stdin = cmd, ""
        first = len(self.rec.calls) == 1 and self.cfg.get("first_err")
        out = "" if first else self.cfg.get("out", "")
        err = self.cfg["first_err"] if first else ""
        delay = self.cfg.get("delays", {}).get(self.host, 0)
        return FakeIn(self.rec), FakeOut(out, 1 if first else 0, delay, self), FakeOut(err, 0, 0, self)

    def close(self):
        self.closed = True


INV = Inventory(hosts={
    "was01": Host("was01", "10.1.2.11", "solaris10", credential="sol-ssh"),
    "db01": Host("db01", "10.1.3.21", "linux", credential="ops-ssh"),
    "iis01": Host("iis01", "10.1.4.5", "windows", credential="ops-ssh"),
})
IPS = {h.name: h.ip for h in INV.hosts.values()}


class FakeCreds(dict):
    def get(self, name):
        return super().get(name)


def make_executor(tmp_path=None, vault_names=None, delays=None, cmd_timeout=30.0, **cfg):
    rec = Recorder()
    cfg["delays"] = {IPS[k]: v for k, v in (delays or {}).items()}
    creds = FakeCreds({"sol-ssh": Credential("ops", "sudo-pw"), "ops-ssh": Credential("ops", "pw")})
    if vault_names is not None:
        creds = FakeCreds({k: v for k, v in creds.items() if k in vault_names})
    ex = Executor(INV, creds, known_hosts=(tmp_path or __import__("pathlib").Path(".")) / "kh_test",
                  connect_timeout=0.2, cmd_timeout=cmd_timeout, client_factory=lambda: FakeClient(rec, cfg))
    return ex, rec


def test_remote_command():
    assert remote_command("linux", False) == "sh -s"
    assert remote_command("solaris10", True).endswith("; sudo -k -S -p '' /usr/xpg4/bin/sh -s")
    assert remote_command("linux", True) == "sudo -k -S -p '' sh -s"


def test_stdin_payload():
    assert stdin_payload("id", "pw") == "pw\nid\n"
    assert stdin_payload("id\n", None) == "id\n"


def test_sudo_password_goes_first_in_stdin_not_cmdline(tmp_path):
    ex, fake = make_executor(tmp_path, out="ok\n")
    r = ex.run("was01", "id\n", sudo=True)
    assert r.ok and r.out == "ok\n"
    assert fake.stdin == "sudo-pw\nid\n" and "sudo-pw" not in fake.cmd


def test_nocred_and_windows(tmp_path):
    ex, _ = make_executor(tmp_path, vault_names=[])
    assert ex.run("was01", "x").error == "nocred"
    assert ex.run("iis01", "x").error == "no_ssh"


def test_run_many_isolates_hanging_host(tmp_path):
    ex, _ = make_executor(tmp_path, delays={"was01": 999}, cmd_timeout=0.5)
    t0 = time.monotonic()
    res = ex.run_many([("was01", "x", False), ("db01", "x", False)])
    assert [r.error for r in res] == ["timeout", None]
    assert time.monotonic() - t0 < 3


def test_hostkey_changed_refuses(tmp_path):
    k1, k2 = paramiko.RSAKey.generate(1024), paramiko.RSAKey.generate(1024)
    ex, fake = make_executor(tmp_path, raise_on_connect=paramiko.BadHostKeyException("10.1.2.11", k1, k2))
    assert ex.run("was01", "x").error == "hostkey_changed"
    assert fake.calls == []


def test_auth_failure(tmp_path):
    ex, _ = make_executor(tmp_path, raise_on_connect=paramiko.AuthenticationException("no"))
    assert ex.run("db01", "x").error == "auth"


def test_requiretty_retry_strips_echo(tmp_path):
    ex, fake = make_executor(tmp_path, first_err="sudo: sorry, you must have a tty to run sudo", out="sudo-pw\r\nreal\n")
    r = ex.run("was01", "x", sudo=True)
    assert fake.calls[-1].get_pty is True and "sudo-pw" not in r.out and "real" in r.out
