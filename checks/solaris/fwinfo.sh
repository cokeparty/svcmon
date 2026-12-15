# needs: sudo
# os: solaris10
# 서버 방화벽(ipfilter) 상태·규칙과 LISTEN 소켓. 규칙은 해석하지 않고 근거로만 보여 준다(읽기만 함).
# 출력: listen<TAB>주소<TAB>포트, fw<TAB>ipfilter<TAB>상태, fwipf<TAB>규칙
LC_ALL=C; export LC_ALL
PATH=/usr/xpg4/bin:$PATH:/usr/sbin; export PATH

_netstat() { netstat -an -f inet -P tcp 2>/dev/null; }
_ipfstate() { svcs -H -o state network/ipfilter 2>/dev/null; }
_ipfstat() { ipfstat -io 2>/dev/null; }

main() {
  _netstat | awk '$NF == "LISTEN" { a=$1; n=split(a, p, "."); port=p[n]; ip=substr(a, 1, length(a)-length(port)-1);
                                    printf "listen\t%s\t%s\n", ip, port }'
  st=`_ipfstate`
  [ -n "$st" ] || st=none
  printf 'fw\tipfilter\t%s\n' "$st"
  if [ "$st" = "online" ]; then
    _ipfstat | while read r; do [ -n "$r" ] && printf 'fwipf\t%s\n' "$r"; done
  fi
}

[ -n "$DARKFISH_NO_MAIN" ] || main
