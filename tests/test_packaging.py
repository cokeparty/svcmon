import sys

from conftest import ROOT
from darkfish import paths
from darkfish.inventory import check_inventory


def test_app_dir_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "darkfish.exe"))
    assert paths.app_dir() == tmp_path


def test_claude_md_mentions_rules():
    t = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for s in ["vault.enc", "local.key", "darkfish run", "approve", "actions/", "--json", "# darkfish:", "DARKFISH_NO_MAIN",
              "drafts/", "`checks/`에 파일을 쓰지 않는다"]:
        assert s in t


def test_dashboard_guards_double_approval_and_reports_killed():
    js = (ROOT / "darkfish/static/app.js").read_text(encoding="utf-8")
    assert "submitBtn.disabled = true" in js            # 승인 버튼 두 번 누르기 방지
    assert "hasTypedPassword()" in js                    # 입력 중인 비밀번호를 30초 새로고침이 지우지 않게
    assert "r.detail.killed" in js and "auth_blocked" in js


def test_example_inventory_is_valid():
    assert (ROOT / "inventory.example" / "hosts.yaml").is_file()
    assert check_inventory(ROOT / "inventory.example") == []
    assert check_inventory(ROOT / "no-such-dir") != []  # 경로를 잘못 주면 '이상 없음'이라 하면 안 된다
