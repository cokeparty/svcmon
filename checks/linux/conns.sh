# os: linux
# 연결 점검: 맺어진 TCP 연결과 NIC IP
LC_ALL=C; export LC_ALL
_est() { ss -tnH state established 2>/dev/null; }
_addr() { ip -o -4 addr show 2>/dev/null; }
main() {
  _est | awk '{ l=$(NF-1); r=$NF; nl=split(l, a, ":"); nr=split(r, b, ":");
                lip=substr(l, 1, length(l)-length(a[nl])-1); rip=substr(r, 1, length(r)-length(b[nr])-1);
                gsub(/^\[::ffff:|\]$/, "", lip); gsub(/^\[::ffff:|\]$/, "", rip);
                printf "conn\t%s\t%s\t%s\t%s\n", lip, a[nl], rip, b[nr] }'
  _addr | awk '{ for (i=1; i<NF; i++) if ($i=="inet") { split($(i+1), a, "/"); if (a[1] != "127.0.0.1") printf "addr\t%s\n", a[1] } }'
}
[ -n "$SVCMON_NO_MAIN" ] || main
