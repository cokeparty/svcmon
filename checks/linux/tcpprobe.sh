# os: linux
# 이 서버에서 목적지로 TCP 접속 시험. 입력: TARGETS='ip:port ip:port'
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
main() {
  for t in ${TARGETS:-}; do
    h=${t%:*}; p=${t##*:}
    if command -v timeout >/dev/null 2>&1; then
      e=`timeout 3 bash -c "</dev/tcp/$h/$p" 2>&1`; rc=$?
    else
      e=`bash -c "</dev/tcp/$h/$p" 2>&1`; rc=$?
    fi
    if [ $rc -eq 0 ]; then r=ok
    elif [ $rc -eq 124 ]; then r=timeout
    else case "$e" in *refused*) r=refused ;; *timed*|*"No route"*) r=timeout ;; *) r=error ;; esac
    fi
    printf 'tcp\t%s\t%s\t%s\n' "$h" "$p" "$r"
  done
}
[ -n "$DARKFISH_NO_MAIN" ] || main
