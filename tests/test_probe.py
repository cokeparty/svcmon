import datetime
import http.server
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from darkfish.probe import http_check, resolve, tcp_check, tls_days_left


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class _Srv:
    def __init__(self, status=200, tls=None):
        outer = self
        self.last_host = None

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.last_host = self.headers.get("Host")
                self.send_response(status)
                self.end_headers()
                self.wfile.write(b"blocked by policy" if status == 403 else b"ok")

            def log_message(self, *a):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        if tls:
            self.httpd.socket = tls.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def httpserver_403():
    s = _Srv(403)
    yield s
    s.httpd.shutdown()


@pytest.fixture
def echo_server():
    s = _Srv(200)
    yield s
    s.httpd.shutdown()


def test_tcp_ok_and_refused():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    assert tcp_check("127.0.0.1", srv.getsockname()[1])[0] == "ok"
    srv.close()
    assert tcp_check("127.0.0.1", free_port())[0] == "refused"


def test_http_status_and_waf(httpserver_403):
    r = http_check(httpserver_403.url)
    assert r["status"] == 403 and r["waf_suspect"] and r["error"] is None


def test_http_connect_ip_sets_host_header(echo_server):
    r = http_check("http://minwon.example.go.kr/", connect_ip=f"127.0.0.1:{echo_server.port}")
    assert r["status"] == 200 and echo_server.last_host == "minwon.example.go.kr"


def test_http_refused():
    r = http_check(f"http://127.0.0.1:{free_port()}/")
    assert r["status"] is None and r["error"] == "refused"


def test_tls_days_left(tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "minwon.example.go.kr")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=12, hours=1)).sign(key, hashes.SHA256()))
    (tmp_path / "c.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "c.pem", tmp_path / "k.pem")
    s = _Srv(200, tls=ctx)
    try:
        assert tls_days_left("127.0.0.1", s.port, "minwon.example.go.kr") == 12
        r = http_check(f"https://minwon.example.go.kr:{s.port}/", connect_ip="127.0.0.1")
        assert r["status"] == 200 and s.last_host == f"minwon.example.go.kr:{s.port}"  # 기본 포트가 아니면 Host에 포트 포함(RFC 9110)
    finally:
        s.httpd.shutdown()


def test_resolve_localhost():
    assert "127.0.0.1" in resolve("localhost")
    assert resolve("no-such-host.invalid") == []
