# os: linux
# 가벼운 점검: 프로세스, LISTEN 포트, NIC IP, 헬스 URL
# 입력: HEALTH_URLS (공백 구분, 선택)
# 출력: proc/listen/addr/health 레코드 (탭 구분)
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH

_ps() { ps -eo pid=,ppid=,user=,etime=,stat=,args= 2>/dev/null; }
_listen() { ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null | awk 'NR>2'; }
_addr() { ip -o -4 addr show 2>/dev/null; }

_health() {
  set -f
  for u in ${HEALTH_URLS:-}; do
    if command -v curl >/dev/null 2>&1; then
      code=`curl -s -o /dev/null -w '%{http_code}' -m 5 "$u" 2>/dev/null`
      [ -n "$code" ] || code=000
    elif command -v wget >/dev/null 2>&1; then
      if wget -q -O /dev/null -T 5 "$u" 2>/dev/null; then code=200; else code=000; fi
    else
      code=nocurl
    fi
    printf 'health\t%s\t%s\n' "$u" "$code"
  done
  set +f
}

main() {
  _ps | awk '{ pid=$1; ppid=$2; u=$3; et=$4; st=$5; $1=$2=$3=$4=$5=""; sub(/^ +/, "");
               printf "proc\t%s\t%s\t%s\t%s\t%s\t%s\n", pid, ppid, u, et, st, $0 }'
  _listen | awk '{ a=$4; n=split(a, p, ":"); port=p[n]; ip=substr(a, 1, length(a)-length(port)-1);
                   if (port ~ /^[0-9]+$/) printf "listen\t%s\t%s\n", ip, port }'
  _addr | awk '{ for (i=1; i<NF; i++) if ($i=="inet") { split($(i+1), a, "/"); if (a[1] != "127.0.0.1") printf "addr\t%s\n", a[1] } }'
  _health
}

[ -n "$DARKFISH_NO_MAIN" ] || main
