import json

from conftest import FIX
from svcmon import cli

SUMMARY = {"summary": {"ok": 3, "warn": 1, "fail": 0, "unknown": 0},
           "hosts": {"was01": {"status": "ok", "overall": "warn", "group": "민원", "reasons": []}},
           "services": {"was01-portal": {"status": "warn", "host": "was01", "reasons": ["프로세스 2개(중복)"], "purpose": "x"}}}


def raise_conn_refused(*a, **k):
    raise ConnectionRefusedError()


def test_status_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(cli, "api", lambda *a, **k: SUMMARY)
    assert cli.main(["status", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["summary"]["warn"] == 1
    monkeypatch.setattr(cli, "api", lambda *a, **k: {**SUMMARY, "summary": {"ok": 1, "warn": 1, "fail": 1, "unknown": 0}})
    assert cli.main(["status"]) == 2
    assert "was01-portal" in capsys.readouterr().out


def test_status_now_posts(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "api", lambda m, p, b=None: calls.append((m, p)) or SUMMARY)
    cli.main(["status", "--now", "--json"])
    assert calls == [("POST", "/api/status/run")]


def test_diagnose_cli(monkeypatch, capsys):
    d = {"domain": "a", "secs": 1, "steps": [{"node": "dns", "kind": "dns", "status": "ok", "summary": "a → 1.1.1.1", "evidence": []},
                                            {"node": "was01", "kind": "was", "status": "fail", "summary": "끊김", "evidence": ["→ db: 타임아웃"]}],
         "cause": {"node": "was01", "summary": "끊김"}}
    monkeypatch.setattr(cli, "api", lambda *a, **k: d)
    assert cli.main(["diagnose", "a"]) == 2
    assert "원인 후보: was01" in capsys.readouterr().out
    monkeypatch.setattr(cli, "api", lambda *a, **k: {**d, "cause": None, "steps": d["steps"][:1]})
    assert cli.main(["diagnose", "a", "--json"]) == 0


def test_serve_not_running(monkeypatch, capsys):
    monkeypatch.setattr(cli, "api", raise_conn_refused)
    assert cli.main(["status"]) == 3 and "svcmon serve" in capsys.readouterr().err


def test_validate_offline(tmp_path, capsys):
    assert cli.main(["validate", "--inventory", str(FIX / "inv_ok")]) == 0
    (tmp_path / "hosts.yaml").write_text("hosts:\n - {name: h, ip: bad, os: linux}\n", encoding="utf-8")
    assert cli.main(["validate", "--inventory", str(tmp_path)]) == 2
    assert "ip" in capsys.readouterr().out


def test_secret_check(monkeypatch, capsys):
    monkeypatch.setattr(cli, "api", lambda *a, **k: {"items": [], "missing_names": ["ops-ssh"]})
    assert cli.main(["secret", "check"]) == 1 and "ops-ssh" in capsys.readouterr().out


def test_secret_import_does_not_echo(monkeypatch, capsys, tmp_path):
    sent = []
    monkeypatch.setattr(cli, "api", lambda m, p, b=None: sent.append(b) or {"ok": True})
    (tmp_path / "c.csv").write_text("name,user,password,key_file,key_pass\nops-ssh,hong,pw-qq,,\n", encoding="utf-8")
    assert cli.main(["secret", "import", str(tmp_path / "c.csv")]) == 0
    out = capsys.readouterr()
    assert sent[0]["password"] == "pw-qq" and "pw-qq" not in out.out + out.err and "지우세요" in out.out
