"""PC에서 직접 하는 점검: TCP, HTTP(S), TLS 만료일, DNS."""
from __future__ import annotations

import datetime
import http.client
import socket
import ssl
import time
from urllib.parse import urlsplit

import dns.resolver
from cryptography import x509


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _classify(e: BaseException) -> str:
    if isinstance(e, ConnectionRefusedError):
        return "refused"
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "timeout"
    return "error"


def tcp_check(host: str, port: int, timeout: float = 3.0) -> tuple[str, int]:
    t0 = time.monotonic()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return "ok", _ms(t0)
    except OSError as e:
        return _classify(e), _ms(t0)


def _unverified() -> ssl.SSLContext:
    # 사설 인증서를 쓰는 내부 서버도 점검해야 하므로 검증하지 않는다(만료일은 tls_days_left로 따로 본다)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class _HTTPS(http.client.HTTPSConnection):
    """connect_ip로 접속하면서 SNI는 도메인으로 보낸다."""

    def __init__(self, host, port, sni, **kw):
        super().__init__(host, port, **kw)
        self._sni = sni

    def connect(self):
        http.client.HTTPConnection.connect(self)
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self._sni)


def http_check(url: str, timeout: float = 5.0, host_header: str | None = None,
               connect_ip: str | None = None) -> dict:
    u = urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    host = u.hostname
    if connect_ip:
        host, _, p = connect_ip.partition(":")
        port = int(p) if p else port
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    t0 = time.monotonic()
    try:
        if u.scheme == "https":
            conn = _HTTPS(host, port, u.hostname, timeout=timeout, context=_unverified())
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request("GET", path, headers={"Host": host_header or u.netloc, "User-Agent": "darkfish"})
            resp = conn.getresponse()
            resp.read(65536)
            status = resp.status
        finally:
            conn.close()
    except (OSError, http.client.HTTPException) as e:
        return {"status": None, "ms": _ms(t0), "error": _classify(e), "waf_suspect": False}
    return {"status": status, "ms": _ms(t0), "error": None, "waf_suspect": status in (403, 406)}


def tls_days_left(host: str, port: int, server_name: str, timeout: float = 5.0) -> int | None:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as raw:
            with _unverified().wrap_socket(raw, server_hostname=server_name) as s:
                der = s.getpeercert(binary_form=True)
    except OSError:
        return None
    if not der:
        return None
    end = x509.load_der_x509_certificate(der).not_valid_after_utc
    return (end - datetime.datetime.now(datetime.timezone.utc)).days


def resolve(name: str, dns_server: str | None = None) -> list[str]:
    try:
        if dns_server:
            r = dns.resolver.Resolver(configure=False)
            r.nameservers = [dns_server]
            r.lifetime = 3.0
            return [a.address for a in r.resolve(name, "A")]
        seen: list[str] = []
        for info in socket.getaddrinfo(name, None, socket.AF_INET):
            ip = info[4][0]
            if ip not in seen:
                seen.append(ip)
        return seen
    except (OSError, dns.exception.DNSException):
        return []
