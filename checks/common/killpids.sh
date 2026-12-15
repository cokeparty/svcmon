# needs: sudo
# os: linux, solaris10
# 지정한 PID에 TERM을 보내고 30초 안에 안 끝나면 KILL. 입력: PIDS (숫자, 공백 구분), MATCH (명령줄에 있어야 할 문자열)
# 승인이 늦어 PID가 다른 프로세스에 재사용됐을 수 있으므로, 죽이기 전에 명령줄에 MATCH가 있는지 다시 확인한다.
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH

_cmdline() { ( ps -o args= -p "$1" 2>/dev/null; /usr/ucb/ps -auxww "$1" 2>/dev/null ) | tr '\n' ' '; }

main() {
  targets=
  for p in ${PIDS:-}; do
    case "$p" in ''|*[!0-9]*) continue ;; esac
    if [ -n "${MATCH:-}" ] && ! _cmdline "$p" | grep -F -e "$MATCH" >/dev/null 2>&1; then
      printf 'killed\t%s\tmismatch\n' "$p"
      continue
    fi
    if kill -TERM "$p" 2>/dev/null; then
      printf 'killed\t%s\tTERM\n' "$p"
      targets="$targets $p"
    else
      printf 'killed\t%s\tgone\n' "$p"
    fi
  done
  alive=$targets
  i=0
  while [ -n "$alive" ] && [ $i -lt 30 ]; do
    sleep 1
    i=`expr $i + 1`
    still=
    for p in $alive; do kill -0 "$p" 2>/dev/null && still="$still $p"; done
    alive=$still
  done
  for p in $alive; do
    kill -KILL "$p" 2>/dev/null && printf 'killed\t%s\tKILL\n' "$p"
  done
}

[ -n "$DARKFISH_NO_MAIN" ] || main
