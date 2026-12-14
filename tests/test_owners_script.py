import os
import subprocess

from conftest import ROOT
from svcmon.parse import parse_records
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


def test_solaris_without_lsof(tmp_path):
    c = parse_records(run_owners(tmp_path, "SunOS", None))
    assert c.owner_unavailable is True and c.owners == {}
