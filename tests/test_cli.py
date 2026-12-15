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


def test_run_submits_and_result_waits(monkeypatch, capsys, tmp_path):
    (tmp_path / "s.sh").write_text("uptime\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(cli, "api", lambda m, p, b=None: calls.append((m, p, b)) or {"id": 7, "status": "pending"})
    assert cli.main(["run", str(tmp_path / "s.sh"), "--targets", "was01,db01", "--sudo"]) == 1
    assert calls[0] == ("POST", "/api/requests", {"script": "uptime\n", "targets": ["was01", "db01"], "sudo": True, "actor": "cli"})
    assert "승인 대기" in capsys.readouterr().out
    seq = iter([{"id": 7, "status": "pending"}, {"id": 7, "status": "done", "result": {"was01": {"ok": True, "exit": 0, "out": "up\n", "error": None}}}])
    monkeypatch.setattr(cli, "api", lambda *a, **k: next(seq))
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    assert cli.main(["result", "7", "--wait", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "done"


def test_act_cli(monkeypatch, capsys):
    monkeypatch.setattr(cli, "api", lambda m, p, b=None: {"status": "pending", "detail": {"request_id": 3, "reason": "포트 보유 확인 불가(lsof 없음)"}})
    assert cli.main(["act", "dedupe-tomcat", "was01-portal"]) == 1
    assert "승인 대기 #3" in capsys.readouterr().out


def test_cli_assets_import_exit_codes(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SVCMON_DB_URL", f"sqlite:///{tmp_path / 'c.db'}")
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"hosts": [{"name": "web09", "ip": "10.1.2.39", "os": "linux"}]}), encoding="utf-8")
    assert cli.main(["assets", "import", str(good), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["added"] == 1
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"hosts": [{"name": "web10", "ip": "bad", "os": "linux"}]}), encoding="utf-8")
    assert cli.main(["assets", "import", str(bad), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["errors"]
    assert cli.main(["assets", "export"]) == 0
    out = capsys.readouterr().out
    assert "web09" in out and "web10" not in out


def test_serve_not_running(monkeypatch, capsys):
    monkeypatch.setattr(cli, "api", raise_conn_refused)
    assert cli.main(["status"]) == 3 and "svcmon serve" in capsys.readouterr().err


def test_validate_db(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SVCMON_DB_URL", f"sqlite:///{tmp_path / 'c.db'}")
    assert cli.main(["validate"]) == 0 and "이상 없음" in capsys.readouterr().out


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


def test_noarg_opens_browser_when_running(monkeypatch):
    opened = []
    monkeypatch.setattr(cli, "api", lambda m, p, b=None: {"locked": False})
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url))
    assert cli.main([]) == 0 and opened == ["http://127.0.0.1:8700/"]


def test_port_from_ini(tmp_path, monkeypatch):
    monkeypatch.delenv("SVCMON_PORT", raising=False)
    monkeypatch.setattr(cli.paths, "app_dir", lambda: tmp_path)
    (tmp_path / "svcmon.ini").write_text("[web]\nport = 8711\n", encoding="utf-8")
    assert cli._port() == 8711
