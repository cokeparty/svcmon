import json
import os
import shutil
import sys

import pytest

from darkfish import dpapi
from darkfish.vault import Credential, Vault, VaultCorrupt, WrongPassword, import_csv


def test_roundtrip_and_portable(tmp_path):
    p = tmp_path / "vault.enc"
    v = Vault.create(p, "m1")
    v.set("ops-ssh", Credential("hong", "pw1"))
    copy = tmp_path / "other.enc"
    shutil.copy(p, copy)
    assert Vault.open(copy, "m1").get("ops-ssh") == Credential("hong", "pw1")


def test_file_has_no_plaintext(tmp_path):
    v = Vault.create(tmp_path / "v", "m1")
    v.set("x", Credential("hong", "S3cret!"))
    raw = (tmp_path / "v").read_bytes()
    assert b"S3cret" not in raw and b"hong" not in raw


def test_wrong_master_and_corrupt_file(tmp_path):
    p = tmp_path / "v"
    Vault.create(p, "m1")
    with pytest.raises(WrongPassword):
        Vault.open(p, "nope")
    p.write_bytes(b"{garbage")
    with pytest.raises(VaultCorrupt):
        Vault.open(p, "m1")


def test_change_master(tmp_path):
    p = tmp_path / "v"
    v = Vault.create(p, "m1")
    v.set("a", Credential("u", "p"))
    v.change_master("m2")
    with pytest.raises(WrongPassword):
        Vault.open(p, "m1")
    assert Vault.open(p, "m2").get("a").password == "p"


def test_open_with_key(tmp_path):
    p = tmp_path / "v"
    v = Vault.create(p, "m1")
    v.set("a", Credential("u", "p"))
    assert Vault.open_with_key(p, v.key).get("a").user == "u"
    assert v.check_master("m1") and not v.check_master("x")


def test_save_is_atomic(tmp_path, monkeypatch):
    p = tmp_path / "v"
    v = Vault.create(p, "m1")
    v.set("a", Credential("u", "p"))
    before = p.read_bytes()

    def boom(*a):
        raise OSError("disk")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        v.set("b", Credential("u2", "p2"))
    assert p.read_bytes() == before


def test_info_and_repr_hide_secrets(tmp_path):
    v = Vault.create(tmp_path / "v", "m")
    v.set("a", Credential("u", "pw-xyz", key_text="KEY"))
    assert "pw-xyz" not in repr(v.get("a")) and "pw-xyz" not in json.dumps(v.info("a"))
    assert v.info("a")["has_key"] is True


def test_import_csv(tmp_path):
    (tmp_path / "k").write_text("PRIVATE KEY", encoding="utf-8")
    (tmp_path / "c.csv").write_text(
        f"name,user,password,key_file,key_pass\nops-ssh,hong,pw,,\nsol,root,,{tmp_path / 'k'},kp\n", encoding="utf-8")
    v = Vault.create(tmp_path / "v", "m")
    assert import_csv(v, tmp_path / "c.csv") == 2 and v.get("sol").key_text == "PRIVATE KEY"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI")
def test_dpapi_roundtrip():
    assert dpapi.unprotect(dpapi.protect(b"k" * 32)) == b"k" * 32
