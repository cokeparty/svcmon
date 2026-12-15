"""데모 자산·가짜 서버 출력을 만든다. 손으로 만든 민원업무 7대(hosts.yaml 등)에 업무 그룹 여러 개를 더한다.
다시 만들기: .venv/Scripts/python demo/make_demo.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "outputs"

# (서버, IP, OS, 업무, [(서비스 id, 종류, 포트, 연결 대상, 헬스 URL 여부, 용도)])
HOSTS = [
    ("web21", "10.10.5.11", "linux", "포털", [("web21-nginx", "nginx", 80, ["was21-main", "was22-board"], False, "대표 홈페이지·게시판 프록시")]),
    ("was21", "10.10.5.21", "linux", "포털", [("was21-main", "tomcat", 8080, ["db21-pg"], True, "대표 홈페이지 WAS")]),
    ("was22", "10.10.5.22", "linux", "포털", [("was22-board", "tomcat", 8080, ["db22-oracle"], True, "게시판 WAS")]),
    ("db21", "10.10.6.21", "linux", "포털", [("db21-pg", "postgres", 5432, [], False, "홈페이지 DB")]),
    ("db22", "10.10.6.22", "linux", "포털", [("db22-oracle", "oracle", 1521, [], False, "게시판 DB")]),
    ("web31", "10.10.7.11", "linux", "회계업무", [("web31-apache", "apache", 80, ["was31-acct", "was32-acct"], False, "회계 WEB")]),
    ("web32", "10.10.7.12", "linux", "회계업무", [("web32-apache", "apache", 80, ["was31-acct", "was32-acct"], False, "회계 WEB")]),
    ("was31", "10.10.7.21", "linux", "회계업무", [("was31-acct", "tomcat", 8080, ["db31-oracle"], True, "회계 업무 WAS")]),
    ("was32", "10.10.7.22", "linux", "회계업무", [("was32-acct", "tomcat", 8080, ["db31-oracle"], True, "회계 업무 WAS")]),
    ("bat31", "10.10.7.31", "linux", "회계업무", [("bat31-settle", "python", 8001, ["db31-oracle"], False, "정산 배치 API")]),
    ("db31", "10.10.8.31", "linux", "회계업무", [("db31-oracle", "oracle", 1521, [], False, "회계 DB")]),
    ("db32", "10.10.8.32", "linux", "회계업무", [("db32-oracle", "oracle", 1521, [], False, "회계 DB 대기")]),
    ("web41", "10.10.9.11", "linux", "교육업무", [("web41-nginx", "nginx", 80, ["was41-edu", "was42-edu"], False, "교육 포털 WEB")]),
    ("was41", "10.10.9.21", "linux", "교육업무", [("was41-edu", "tomcat", 8080, ["db41-pg"], False, "교육 포털 WAS")]),
    ("was42", "10.10.9.22", "linux", "교육업무", [("was42-edu", "tomcat", 8080, ["db41-pg"], False, "교육 포털 WAS")]),
    ("was43", "10.10.9.23", "solaris10", "교육업무", [("was43-lms", "tomcat", 8180, ["db41-pg"], False, "학습관리 WAS(구형)")]),
    ("db41", "10.10.10.41", "linux", "교육업무", [("db41-pg", "postgres", 5432, [], False, "교육 DB")]),
    ("web51", "10.10.11.11", "linux", "통계업무", [("web51-nginx", "nginx", 80, ["was51-stat"], False, "통계 WEB")]),
    ("was51", "10.10.11.21", "linux", "통계업무", [("was51-stat", "tomcat", 8080, ["db51-tibero"], True, "통계 WAS")]),
    ("was52", "10.10.11.22", "linux", "통계업무", [("was52-report", "tomcat", 8080, ["db51-tibero"], True, "보고서 WAS")]),
    ("db51", "10.10.12.51", "linux", "통계업무", [("db51-tibero", "tibero", 8629, [], False, "통계 DB")]),
    ("web12", "10.10.4.11", "linux", "인사업무", [("web12-apache", "apache", 80, ["was11-hr"], False, "인사 WEB")]),
    ("mon01", "10.10.20.11", "linux", "공통", [("mon01-api", "python", 9000, [], False, "모니터링 수집 API")]),
    ("mail01", "10.10.20.21", "linux", "공통", []),
    ("file01", "10.10.20.31", "linux", "공통", []),
    ("sso01", "10.10.20.41", "linux", "공통", [("sso01-auth", "tomcat", 8443, [], True, "통합 인증")]),
    ("iis01", "10.10.20.51", "windows", "공통", [("iis01-web", "iis", 80, [], False, "구 전자결재(IIS)")]),
]
BROKEN = {("was21", "10.10.6.21", 5432)}  # 접속 타임아웃: 서버 방화벽은 열려 있음 → 중간 장비 의심
FWINFO = {
    # was02 → db01 타임아웃의 이유: db01 firewalld에 8629 없음
    "db01": "listen\t*\t8629\nfw\tfirewalld\trunning\nfwzone\tpublic\nfwallow\tpublic\t22/tcp\nfwallow\tpublic\t5432/tcp\n",
    "db21": "listen\t0.0.0.0\t5432\nfw\tfirewalld\trunning\nfwzone\tpublic\nfwallow\tpublic\t22/tcp\nfwallow\tpublic\t5432/tcp\n",
}
EXTRA_FACTS = {  # 손으로 만든 민원업무 서버들
    "web01": [("os", "-", "Red Hat Enterprise Linux release 8.6 (Ootpa)"), ("nginx", "-", "1.20.1")],
    "web02": [("os", "-", "Red Hat Enterprise Linux release 8.6 (Ootpa)"), ("nginx", "-", "1.20.1")],
    "was01": [("os", "-", "Oracle Solaris 10 1/13 s10s_u11wos_24a SPARC"), ("tomcat", "/app/tomcat_portal", "7.0.109"),
              ("java", "/app/tomcat_portal", "1.7.0_351")],
    "was02": [("os", "-", "Red Hat Enterprise Linux Server release 7.9 (Maipo)"), ("tomcat", "/app/tomcat_portal", "8.5.93"),
              ("java", "/app/tomcat_portal", "1.8.0_382")],
    "db01": [("os", "-", "Red Hat Enterprise Linux Server release 7.9 (Maipo)")],
    "was11": [("os", "-", "Red Hat Enterprise Linux release 8.6 (Ootpa)")],
}
PROC = {
    "tomcat": lambda s: ("tomcat", f"/usr/lib/jvm/jre/bin/java -Dcatalina.base=/app/{s} -Dcatalina.home=/app/apache-tomcat "
                                   "org.apache.catalina.startup.Bootstrap start"),
    "nginx": lambda s: ("root", "nginx: master process /usr/sbin/nginx"),
    "apache": lambda s: ("root", "/usr/sbin/httpd -DFOREGROUND"),
    "python": lambda s: ("app", f"/usr/bin/python3 /usr/local/bin/gunicorn {s}:app -w 4"),
    "postgres": lambda s: ("postgres", "/usr/pgsql-14/bin/postgres -D /var/lib/pgsql/14/data"),
    "oracle": lambda s: ("oracle", "ora_pmon_ORCL"),
    "tibero": lambda s: ("tibero", "tbsvr -t NORMAL -SVR_SID TIBERO"),
}
VERS = {"tomcat": "9.0.80", "nginx": "1.20.1", "apache": "2.4.37", "postgres": "14.9"}


def main():
    ip_of = {h[0]: h[1] for h in HOSTS}
    svc_at = {sid: (h[0], port) for h in HOSTS for sid, _, port, *_ in h[4]}
    svc_at.update({"was11-hr": ("was11", 8000)})
    ip_of["was11"] = "10.10.2.41"
    hosts, services = [], []
    for name, ip, os_, group, svcs in HOSTS:
        hosts.append({"name": name, "ip": ip, "os": os_, "group": group})
        collect, conns, tcp, facts = [], [], [], []
        osname = {"linux": "Red Hat Enterprise Linux release 8.8 (Ootpa)", "solaris10": "Oracle Solaris 10 8/11 s10s_u10wos_17b SPARC"}
        facts.append(("os", "-", osname.get(os_, "")))
        pid = 1000
        for sid, typ, port, to, health, purpose in svcs:
            doc = {"id": sid, "host": name, "type": typ, "ports": [port], "purpose": purpose}
            if to:
                doc["connects_to"] = to
            if typ == "tomcat":
                doc["home"] = f"/app/{sid}"
            if typ == "python":
                doc["match"] = f"gunicorn {sid}"
            if health:
                doc["health_url"] = f"http://127.0.0.1:{port}/health"
                collect.append(f"health\t{doc['health_url']}\t200")
            services.append(doc)
            if typ == "iis":
                continue
            user, args = PROC[typ](sid)
            collect.insert(0, f"proc\t{pid}\t1\t{user}\t20-03:10:00\tS\t{args}")
            collect.append(f"listen\t*\t{port}")
            pid += 100
            if typ == "tomcat":
                facts += [("tomcat", f"/app/{sid}", VERS["tomcat"]), ("java", f"/app/{sid}", "11.0.20")]
            elif typ in VERS:
                facts.append((typ, "-", VERS[typ]))
            for dst in to:
                dh, dp = svc_at[dst]
                dip = ip_of[dh]
                state = "timeout" if (name, dip, dp) in BROKEN else "ok"
                tcp.append(f"tcp\t{dip}\t{dp}\t{state}")
                if state == "ok":
                    conns.append(f"conn\t{ip}\t{40000 + pid}\t{dip}\t{dp}")
        if os_ == "windows":
            continue
        collect.append(f"addr\t{ip}")
        write(f"{name}.collect.txt", collect)
        write(f"{name}.conns.txt", conns + [f"addr\t{ip}"])
        if tcp:
            write(f"{name}.tcpprobe.txt", tcp)
        write(f"{name}.facts.txt", [f"fact\t{k}\t{t}\t{v}" for k, t, v in facts])
    # 발견 화면 데모: was31에 자산에 없는 톰캣 하나, 자산에 없는 연결(was31 → db51) 하나
    with (OUT / "was31.collect.txt").open("a", encoding="utf-8", newline="\n") as f:
        f.write("proc\t2900\t1\ttomcat\t3-00:00:00\tS\t/usr/lib/jvm/jre/bin/java -Dcatalina.base=/app/was31-batch "
                "-Dcatalina.home=/app/apache-tomcat org.apache.catalina.startup.Bootstrap start\nlisten\t*\t8180\n")
    with (OUT / "was31.conns.txt").open("a", encoding="utf-8", newline="\n") as f:
        f.write("conn\t10.10.7.21\t45001\t10.10.12.51\t8629\n")
    write("was31.owners.txt", ["owner\t8080\t1000", "owner\t8180\t2900"])
    for name, fs in EXTRA_FACTS.items():
        write(f"{name}.facts.txt", [f"fact\t{k}\t{t}\t{v}" for k, t, v in fs])
    for name, text in FWINFO.items():
        (OUT / f"{name}.fwinfo.txt").write_text(text, encoding="utf-8", newline="\n")
    inv = ROOT / "inventory"
    (inv / "generated.yaml").write_text(
        "# demo/make_demo.py가 만든 파일입니다. 손으로 고치지 말고 스크립트를 고쳐 다시 만드세요.\n"
        + json.dumps({"hosts": hosts, "services": services}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def write(name, lines):
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
