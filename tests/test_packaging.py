import sys

from conftest import ROOT
from svcmon import paths
from svcmon.inventory import check_inventory


def test_app_dir_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "svcmon.exe"))
    assert paths.app_dir() == tmp_path


def test_claude_md_mentions_rules():
    t = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for s in ["vault.enc", "local.key", "svcmon run", "approve", "actions/", "--json", "# svcmon:", "SVCMON_NO_MAIN"]:
        assert s in t


def test_example_inventory_is_valid():
    assert (ROOT / "inventory.example" / "hosts.yaml").is_file()
    assert check_inventory(ROOT / "inventory.example") == []
    assert check_inventory(ROOT / "no-such-dir") != []  # 경로를 잘못 주면 '이상 없음'이라 하면 안 된다
