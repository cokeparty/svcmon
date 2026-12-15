import os
import subprocess

from conftest import ROOT
from darkfish.parse import parse_records
from test_collect_scripts import BASH, posix


def run_owners(tmp_path, uname: str, ss_out: str | None) -> str:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "uname").write_text(f"#!/bin/sh\necho {uname}\n", newline="\n")
    if ss_out is not None:
        (tmp_path / "ss.txt").write_text(ss_out, newline="\n")
        (bindir / "ss").write_text(f"#!/bin/sh\ncat '{posix(tmp_path / 'ss.txt')}'\n", newline="\n")
    p = posix(bindir)
    msys = f"/{p[0].lower()}{p[2:]}" if p[1:2] == ":" else p  # PATH 구분자 ':'와 겹치지 않게 C:/x → /c/x
    cmd = f"export PATH='{msys}':\"$PATH\"; . '{posix(ROOT / 'checks/common/owners.sh')}'"
    out = subprocess.run([BASH, "-c", cmd], capture_output=True, env={**os.environ})
    return out.stdout.decode()


def test_linux_owner_from_ss(tmp_path):
    ss = 'LISTEN 0 100 *:8080 *:* users:(("java",pid=2101,fd=45))\nLISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=900,fd=3))\n'
    assert parse_records(run_owners(tmp_path, "Linux", ss)).owners == {8080: 2101, 22: 900}


PFILES = """2101:\t/usr/jdk/bin/java -Dcatalina.base=/app/tomcat_portal
  Current rlimit: 65536 file descriptors
  44: S_IFREG mode:0644 dev:85,0 ino:1 uid:0 gid:0 size:10
  45: S_IFSOCK mode:0666 dev:332,0 ino:12345 uid:0 gid:0 size:0
      O_RDWR
        SOCK_STREAM
        sockname: AF_INET 0.0.0.0  port: 8080
  46: S_IFSOCK mode:0666 dev:332,0 ino:12346 uid:0 gid:0 size:0
        SOCK_STREAM
        sockname: AF_INET 10.1.2.11  port: 45678
        peername: AF_INET 10.1.3.21  port: 8629
"""


def test_solaris_pfiles_only_when_asked(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in {"uname": "echo SunOS", "ps": "echo ' 2101 java'; echo ' 300 bash'",
                       "pfiles": f"[ \"$1\" = 2101 ] && cat '{posix(tmp_path / 'pf.txt')}'"}.items():
        (bindir / name).write_text(f"#!/bin/sh\n{body}\n", newline="\n")
    (tmp_path / "pf.txt").write_text(PFILES, newline="\n")
    p = posix(bindir)
    msys = f"/{p[0].lower()}{p[2:]}"
    script = posix(ROOT / "checks/common/owners.sh")
    run = lambda env: subprocess.run([BASH, "-c", f"export PATH='{msys}':\"$PATH\"; {env} . '{script}'"],
                                     capture_output=True).stdout.decode()
    assert parse_records(run("USE_PFILES=1;")).owners == {8080: 2101}
    assert parse_records(run("USE_PFILES=;")).owner_unavailable is True


def test_solaris_without_lsof(tmp_path):
    c = parse_records(run_owners(tmp_path, "SunOS", None))
    assert c.owner_unavailable is True and c.owners == {}
