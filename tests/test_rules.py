from darkfish.model import DbSpec, Service
from darkfish.parse import Proc
from darkfish.rules import judge, match_procs, zombies


def P(pid, args, user="tomcat", stat="S", ppid=1):
    return Proc(pid, ppid, user, "01:00", stat, args)


def svc(**kw):
    kw.setdefault("id", "s")
    kw.setdefault("host", "h")
    return Service(**kw)


def test_tomcat_matches_exact_base_only():
    s = svc(type="tomcat", home="/app/tomcat_portal", ports=(8080,))
    procs = [P(1, "java -Dcatalina.base=/app/tomcat_portal x"), P(2, "java -Dcatalina.base=/app/tomcat_portal2 x")]
    assert [p.pid for p in match_procs(s, procs)] == [1]


def test_judge_reasons():
    s = svc(type="tomcat", home="/a", ports=(8080, 8009))
    assert judge(s, [], {8080}, None).status == "fail"
    r = judge(s, [P(1, "java -Dcatalina.base=/a")], {8080}, None)
    assert r.status == "fail" and "포트 8009 LISTEN 아님" in r.reasons
    r = judge(s, [P(1, "java -Dcatalina.base=/a"), P(2, "java -Dcatalina.base=/a")], {8080, 8009}, None)
    assert r.status == "warn" and r.dup and "프로세스 2개(중복)" in r.reasons and r.pids == [1, 2]
    assert judge(s, [P(1, "java -Dcatalina.base=/a")], {8080, 8009}, "500").reasons == ["헬스 URL 응답 500"]
    assert judge(s, [P(1, "java -Dcatalina.base=/a")], {8080, 8009}, "200").status == "ok"


def test_other_types():
    assert match_procs(svc(type="nginx"), [P(5, "nginx: master process /usr/sbin/nginx", "root")])
    assert match_procs(svc(type="oracle", db=DbSpec("c", sid="ORCL")), [P(6, "ora_pmon_ORCL", "oracle")])
    assert not match_procs(svc(type="oracle", db=DbSpec("c", sid="ORCL")), [P(6, "ora_pmon_TEST", "oracle")])
    assert match_procs(svc(type="tibero"), [P(7, "tbsvr -t NORMAL -SVR_SID TIBERO", "tibero")])
    assert match_procs(svc(type="python", match="gunicorn.*portal:app"), [P(8, "gunicorn portal:app -w 4")])
    assert match_procs(svc(type="postgres"), [P(9, "/usr/pgsql-14/bin/postgres -D /var/lib/pgsql/data", "postgres")])
    assert not match_procs(svc(type="apache"), [P(10, "/usr/sbin/httpd -DFOREGROUND", "apache")])
    assert match_procs(svc(type="apache"), [P(11, "/usr/sbin/httpd -DFOREGROUND", "root")])


def test_tibero_many_processes_not_dup():
    s = svc(type="tibero", ports=(8629,))
    procs = [P(7, "tbsvr -t NORMAL", "tibero"), P(8, "tbsvr -t NORMAL", "tibero")]
    assert judge(s, match_procs(s, procs), {8629}, None).status == "ok"


def test_zombies():
    assert [p.pid for p in zombies([P(1, "x", stat="Z"), P(2, "y", stat="S"), P(3, "z", stat="Z+")])] == [1, 3]
