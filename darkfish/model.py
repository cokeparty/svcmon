from __future__ import annotations

from dataclasses import dataclass, field

OSES = ("linux", "solaris10", "windows")
SVC_TYPES = ("tomcat", "python", "nginx", "apache", "iis", "postgres", "oracle", "tibero")
DEVICE_TYPES = ("waf", "l4")


@dataclass(frozen=True)
class Host:
    name: str
    ip: str
    os: str  # linux | solaris10 | windows | "" (모름: 첫 점검 때 알아냄)
    port: int = 22
    credential: str | None = None
    sudo_credential: str | None = None
    legacy_algos: bool = False
    service_ip: str | None = None
    group: str = ""
    memo: str = ""


@dataclass(frozen=True)
class DbSpec:
    credential: str
    sid: str | None = None
    dbname: str | None = None
    port: int | None = None
    env: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Service:
    id: str
    host: str
    type: str
    ports: tuple[int, ...] = ()
    home: str | None = None
    health_url: str | None = None
    log_files: tuple[str, ...] = ()
    config_files: tuple[str, ...] = ()
    purpose: str = ""
    connects_to: tuple[str, ...] = ()
    match: str | None = None
    db: DbSpec | None = None


@dataclass(frozen=True)
class Device:
    id: str
    type: str
    address: str | None = None
    vip: str | None = None
    members: tuple[str, ...] = ()
    connects_to: tuple[str, ...] = ()


@dataclass(frozen=True)
class Domain:
    name: str
    entry: str  # 첫 노드 id. "" = 연결된 WEB·WAS 없음(회사 표의 "(연결 WAS 없음)")
    was: tuple[str, ...] = ()  # 이 도메인을 처리하는 WAS(서비스 id). 진단 범위를 좁힌다
    expect_ip: tuple[str, ...] = ()
    url_path: str = "/"
    dns_server: str | None = None
    probe_from: str | None = None
    title: str = ""  # 서비스명(회사 서비스 표)
    env: str = ""  # 환경(PROD, DEV 등)


@dataclass
class Inventory:
    hosts: dict[str, Host] = field(default_factory=dict)
    services: dict[str, Service] = field(default_factory=dict)
    devices: dict[str, Device] = field(default_factory=dict)
    domains: dict[str, Domain] = field(default_factory=dict)

    def node(self, node_id: str) -> Service | Device:
        return self.services.get(node_id) or self.devices[node_id]

    def next_nodes(self, node_id: str) -> list[str]:
        n = self.node(node_id)
        members = n.members if isinstance(n, Device) else ()
        return list(n.connects_to) + [m for m in members if m not in n.connects_to]

    def services_on(self, host_name: str) -> list[Service]:
        return [s for s in self.services.values() if s.host == host_name]

    def host_of(self, service_id: str) -> Host:
        return self.hosts[self.services[service_id].host]

    def service_addr(self, service_id: str) -> str:
        h = self.host_of(service_id)
        return h.service_ip or h.ip
