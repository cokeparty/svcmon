from conftest import FIX, copy_tree, write
from svcmon.inventory import check_inventory, load_inventory, set_text


def test_load_ok():
    inv = load_inventory(FIX / "inv_ok")
    assert inv.services["was01-portal"].ports == (8080,)
    assert inv.host_of("was01-portal").os == "solaris10"
    assert inv.next_nodes("l4-minwon") == ["web01-nginx", "web02-nginx"]
    assert "imported-host" not in inv.hosts


def test_defaults_apply():
    inv = load_inventory(FIX / "inv_ok")
    assert inv.hosts["web01"].credential == "ops-ssh"
    assert inv.hosts["was01"].credential == "sol-ssh"


def test_bad_refs(tmp_path):
    write(tmp_path, "services.yaml", "services:\n - {id: a, host: nohost, type: tomcat, connects_to: [zz]}\n")
    errs = check_inventory(tmp_path)
    assert any("nohost" in e for e in errs) and any("zz" in e for e in errs)


def test_rejects_shell_metachar(tmp_path):
    write(tmp_path, "hosts.yaml", "hosts:\n - {name: h1, ip: 10.0.0.1, os: linux}\n")
    write(tmp_path, "services.yaml", "services:\n - {id: s1, host: h1, type: tomcat, home: '/app/x; rm -rf /'}\n")
    assert any("home" in e for e in check_inventory(tmp_path))


def test_set_text_keeps_comments(tmp_path):
    copy_tree(FIX / "inv_ok", tmp_path)
    set_text(tmp_path, "services", "was01-portal", "purpose", "민원포털 업무 WAS (2호기 예정)")
    text = (tmp_path / "services.yaml").read_text(encoding="utf-8")
    assert "# 민원 업무" in text and "2호기 예정" in text
