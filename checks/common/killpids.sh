# needs: sudo
# os: linux, solaris10
# 지정한 PID에 TERM을 보내고 30초 안에 안 끝나면 KILL. 입력: PIDS (숫자, 공백 구분)
LC_ALL=C; export LC_ALL
main() {
  alive=
  for p in ${PIDS:-}; do
    case "$p" in *[!0-9]*) continue ;; esac
    if kill -TERM "$p" 2>/dev/null; then printf 'killed\t%s\tTERM\n' "$p"; else printf 'killed\t%s\tgone\n' "$p"; fi
  done
  i=0
  while [ $i -lt 30 ]; do
    alive=
    for p in ${PIDS:-}; do kill -0 "$p" 2>/dev/null && alive="$alive $p"; done
    [ -z "$alive" ] && break
    sleep 1
    i=`expr $i + 1`
  done
  for p in $alive; do
    kill -KILL "$p" 2>/dev/null && printf 'killed\t%s\tKILL\n' "$p"
  done
}
[ -n "$SVCMON_NO_MAIN" ] || main
