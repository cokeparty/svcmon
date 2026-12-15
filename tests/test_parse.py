from svcmon.parse import parse_records


def test_parse_records():
    c = parse_records("proc\t2101\t1\ttomcat\t12-03:11:02\tS\tjava -Dcatalina.base=/app/t\n"
                      "listen\t*\t8080\naddr\t10.1.2.11\nowner\t8080\t2101\n")
    assert c.procs[0].pid == 2101 and c.listens == {8080} and c.addrs == {"10.1.2.11"} and c.owners == {8080: 2101}


def test_parse_tolerates_bad_bytes_and_lines():
    text = b"proc\t1\t0\troot\t1\tS\t\xb1\xe8 java\nproc\tshort\n".decode("utf-8", "replace")
    c = parse_records(text)
    assert len(c.procs) == 1 and c.bad_lines == 1


def test_parse_other_kinds():
    c = parse_records("conn\t10.1.2.11\t45678\t10.1.3.21\t8629\nhealth\thttp://x/h\t200\n"
                      "tcp\t10.1.3.21\t8629\ttimeout\nlog\t/a/catalina.out\t3\tORA-01017\n"
                      "resolve\tminwon.example.go.kr\t203.0.113.10\ndb\tlogin\tok\nowner_unavailable\n"
                      "file\t/etc/nginx/nginx.conf\nline\tserver 10.1.2.11:8080;\nline\t}\nweird\tx\n\n")
    assert c.conns == [("10.1.2.11", 45678, "10.1.3.21", 8629)]
    assert c.health == {"http://x/h": "200"} and c.tcp == [("10.1.3.21", 8629, "timeout")]
    assert c.logs == [("/a/catalina.out", 3, "ORA-01017")] and c.resolves == [("minwon.example.go.kr", "203.0.113.10")]
    assert c.db == [["login", "ok"]] and c.owner_unavailable is True
    assert c.files == {"/etc/nginx/nginx.conf": "server 10.1.2.11:8080;\n}\n"}
    assert c.other == {"weird": [["x"]]} and c.bad_lines == 0


def test_parse_listen_addrs():
    c = parse_records("listen\t127.0.0.1\t5432\nlisten\t0.0.0.0\t5432\nlisten\t*\t80\n")
    assert c.listen_addrs == {5432: {"127.0.0.1", "0.0.0.0"}, 80: {"*"}} and c.listens == {5432, 80}
