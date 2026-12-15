import pytest

from darkfish.scripts import Script, load_script, render, script_hash, sh_quote


def test_render_quotes_and_validates():
    s = Script("x", "linux", False, "echo $PORTS\n")
    out = render(s, {"PORTS": "8080,8009"}, {"DBPASS": "a'b$c"})
    assert out.startswith("# darkfish:x\nPORTS='8080,8009'\nDBPASS='a'" + "\\''b$c'\n")
    assert out.endswith("echo $PORTS\n")


def test_render_rejects_unsafe_param():
    with pytest.raises(ValueError):
        render(Script("x", "linux", False, ""), {"HOME_DIR": "/a;rm -rf /"})
    with pytest.raises(ValueError):
        render(Script("x", "linux", False, ""), {}, {"P": "a\nb"})
    with pytest.raises(ValueError):
        render(Script("x", "linux", False, ""), {"bad-name": "1"})


def test_sh_quote():
    assert sh_quote("it's") == r"'it'\''s'"


def test_load_script_header_and_crlf(tmp_path):
    (tmp_path / "common").mkdir()
    (tmp_path / "common/owner.sh").write_bytes(b"# needs: sudo\r\nss -ltnp\r\n")
    s = load_script(tmp_path, "owner", "solaris10")
    assert s.needs_sudo is True and "\r" not in s.text


def test_load_script_prefers_os_dir(tmp_path):
    for d in ("linux", "solaris", "common"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "collect.sh").write_text(f"echo {d}\n")
    assert "solaris" in load_script(tmp_path, "collect", "solaris10").text
    assert "linux" in load_script(tmp_path, "collect", "linux").text


def test_script_hash_stable():
    assert script_hash("a\n") == script_hash("a\n") != script_hash("b\n")
