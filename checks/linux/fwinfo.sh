# needs: sudo
# os: linux
# 서버 방화벽 규칙과 LISTEN 소켓. 연결이 끊겼을 때 "서버 방화벽이 막는지"를 설명하려고 쓴다(읽기만 함).
# 출력: listen<TAB>주소<TAB>포트, fw<TAB>종류<TAB>상태, fwzone<TAB>존, fwallow<TAB>존<TAB>포트/프로토콜,
#       fwrich<TAB>존<TAB>규칙, fwipt<TAB>iptables -S 줄
LC_ALL=C; export LC_ALL
PATH=/usr/xpg4/bin:$PATH:/usr/sbin:/sbin; export PATH

_listen() { ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null | awk 'NR>2'; }
_fwcmd() { firewall-cmd "$@" 2>/dev/null; }
_ipt() { iptables -S INPUT 2>/dev/null; }
_has() { command -v "$1" >/dev/null 2>&1; }

main() {
  _listen | awk '{ a=$4; n=split(a, p, ":"); port=p[n]; ip=substr(a, 1, length(a)-length(port)-1);
                   if (port ~ /^[0-9]+$/) printf "listen\t%s\t%s\n", ip, port }'
  if _has firewall-cmd; then
    if _fwcmd --state >/dev/null; then
      printf 'fw\tfirewalld\trunning\n'
      for z in `_fwcmd --get-active-zones | awk '$0 !~ /^[ \t]/ && NF { print $1 }'`; do
        printf 'fwzone\t%s\n' "$z"
        for p in `_fwcmd --zone=$z --list-ports`; do printf 'fwallow\t%s\t%s\n' "$z" "$p"; done
        for s in `_fwcmd --zone=$z --list-services`; do
          for p in `_fwcmd --info-service=$s | awk '$1 == "ports:" { for (i = 2; i <= NF; i++) print $i }'`; do
            printf 'fwallow\t%s\t%s\n' "$z" "$p"
          done
        done
        _fwcmd --zone=$z --list-rich-rules | while read r; do [ -n "$r" ] && printf 'fwrich\t%s\t%s\n' "$z" "$r"; done
      done
      return 0
    fi
  fi
  if _has iptables; then
    printf 'fw\tiptables\t-\n'
    _ipt | while read r; do printf 'fwipt\t%s\n' "$r"; done
  else
    printf 'fw\tnone\t-\n'
  fi
}

[ -n "$DARKFISH_NO_MAIN" ] || main
