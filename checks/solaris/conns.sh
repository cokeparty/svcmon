# os: solaris10
# 연결 점검: 맺어진 TCP 연결과 NIC IP (주소 형식 a.b.c.d.port)
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
_netstat() { netstat -an -f inet -P tcp 2>/dev/null; }
_ifconfig() { /sbin/ifconfig -a 2>/dev/null; }
main() {
  _netstat | awk '$NF == "ESTABLISHED" { nl=split($1, a, "."); nr=split($2, b, ".");
      printf "conn\t%s.%s.%s.%s\t%s\t%s.%s.%s.%s\t%s\n", a[1], a[2], a[3], a[4], a[nl], b[1], b[2], b[3], b[4], b[nr] }'
  _ifconfig | awk '$1 == "inet" && $2 != "127.0.0.1" { printf "addr\t%s\n", $2 }'
}
[ -n "$DARKFISH_NO_MAIN" ] || main
