# os: solaris10
# 가벼운 점검: 프로세스, LISTEN 포트, NIC IP, 헬스 URL
# Solaris 10: /usr/xpg4/bin/sh로 실행. ps -ef는 80자에서 잘리므로 /usr/ucb/ps -auxww로 전체 명령줄을 얻어 PID로 붙인다.
# 입력: HEALTH_URLS (공백 구분, 선택)
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH

_ps() { ps -eo pid=,ppid=,user=,etime=,s=,comm= 2>/dev/null; }
_ucbps() { /usr/ucb/ps -auxww 2>/dev/null; }
_netstat() { netstat -an -f inet -P tcp 2>/dev/null; }
_ifconfig() { /sbin/ifconfig -a 2>/dev/null; }

_health() {
  set -f
  for u in ${HEALTH_URLS:-}; do
    if command -v curl >/dev/null 2>&1; then
      code=`curl -s -o /dev/null -w '%{http_code}' -m 5 "$u" 2>/dev/null`
      [ -n "$code" ] || code=000
    elif [ -x /usr/sfw/bin/wget ] || command -v wget >/dev/null 2>&1; then
      W=wget; [ -x /usr/sfw/bin/wget ] && W=/usr/sfw/bin/wget
      if $W -q -O /dev/null -T 5 "$u" 2>/dev/null; then code=200; else code=000; fi
    else
      code=nocurl
    fi
    printf 'health\t%s\t%s\n' "$u" "$code"
  done
  set +f
}

main() {
  { _ucbps | sed 's/^/U /'; _ps | sed 's/^/P /'; } | awk '
    $1 == "U" && $3 ~ /^[0-9]+$/ {
      # USER PID %CPU %MEM SZ RSS TT S START TIME COMMAND (START가 "Dec 02"처럼 두 칸일 수 있음)
      k = ($10 ~ /^[A-Z][a-z][a-z]$/) ? 13 : 12
      pid = $3
      for (i = 1; i < k; i++) $i = ""
      sub(/^ +/, "")
      cmd[pid] = $0
      next
    }
    $1 == "P" {
      a = cmd[$2]; if (a == "") a = $7
      printf "proc\t%s\t%s\t%s\t%s\t%s\t%s\n", $2, $3, $4, $5, $6, a
    }'
  _netstat | awk '$NF == "LISTEN" { a=$1; n=split(a, p, "."); port=p[n]; ip=substr(a, 1, length(a)-length(port)-1);
                                    printf "listen\t%s\t%s\n", ip, port }'
  _ifconfig | awk '$1 == "inet" && $2 != "127.0.0.1" { printf "addr\t%s\n", $2 }'
  _health
}

[ -n "$DARKFISH_NO_MAIN" ] || main
