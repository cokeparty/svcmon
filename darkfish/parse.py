"""원격 스크립트가 내는 탭 구분 레코드 파서."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Proc:
    pid: int
    ppid: int
    user: str
    etime: str
    stat: str
    args: str


@dataclass
class Collect:
    procs: list[Proc] = field(default_factory=list)
    listens: set[int] = field(default_factory=set)
    listen_addrs: dict[int, set[str]] = field(default_factory=dict)
    addrs: set[str] = field(default_factory=set)
    conns: list[tuple[str, int, str, int]] = field(default_factory=list)
    health: dict[str, str] = field(default_factory=dict)
    owners: dict[int, int] = field(default_factory=dict)
    tcp: list[tuple[str, int, str]] = field(default_factory=list)
    logs: list[tuple[str, int, str]] = field(default_factory=list)
    resolves: list[tuple[str, str]] = field(default_factory=list)
    db: list[list[str]] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)
    owner_unavailable: bool = False
    other: dict[str, list[list[str]]] = field(default_factory=dict)
    bad_lines: int = 0


def parse_records(text: str) -> Collect:
    c = Collect()
    current_file = None
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            continue
        f = line.split("\t")
        kind, rest = f[0], f[1:]
        try:
            if kind == "proc":
                if len(rest) < 6:
                    raise ValueError
                c.procs.append(Proc(int(rest[0]), int(rest[1]), rest[2], rest[3], rest[4], "\t".join(rest[5:])))
            elif kind == "listen":
                port = int(rest[1])
                c.listens.add(port)
                c.listen_addrs.setdefault(port, set()).add(rest[0])
            elif kind == "addr":
                c.addrs.add(rest[0])
            elif kind == "conn":
                c.conns.append((rest[0], int(rest[1]), rest[2], int(rest[3])))
            elif kind == "health":
                c.health[rest[0]] = rest[1]
            elif kind == "owner":
                c.owners[int(rest[0])] = int(rest[1])
            elif kind == "owner_unavailable":
                c.owner_unavailable = True
            elif kind == "tcp":
                c.tcp.append((rest[0], int(rest[1]), rest[2]))
            elif kind == "log":
                c.logs.append((rest[0], int(rest[1]), "\t".join(rest[2:])))
            elif kind == "resolve":
                c.resolves.append((rest[0], rest[1]))
            elif kind == "db":
                if not rest:
                    raise ValueError
                c.db.append(rest)
            elif kind == "file":
                current_file = rest[0]
                c.files[current_file] = ""
            elif kind == "line":
                if current_file is None:
                    raise ValueError
                c.files[current_file] += "\t".join(rest) + "\n"
            else:
                c.other.setdefault(kind, []).append(rest)
        except (ValueError, IndexError):
            c.bad_lines += 1
    return c
