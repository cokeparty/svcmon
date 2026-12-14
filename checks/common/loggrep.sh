# os: linux, solaris10
# WAS 로그 최근 500줄에서 오류 패턴 개수와 마지막 줄. 입력: FILES
# 패턴(설계서 9장): Cannot get a connection, ORA-, TBR-, Connection refused, Too many connections, OutOfMemoryError
LC_ALL=C; export LC_ALL
PATS='Cannot get a connection
ORA-
TBR-
Connection refused
Too many connections
OutOfMemoryError'
main() {
  for f in ${FILES:-}; do
    if [ ! -r "$f" ]; then printf 'log\t%s\t-1\t\n' "$f"; continue; fi
    echo "$PATS" | while read p; do
      c=`tail -500 "$f" | grep -c "$p"`
      if [ "$c" -gt 0 ]; then
        s=`tail -500 "$f" | grep "$p" | tail -1 | cut -c1-160 | tr '\t' ' '`
        printf 'log\t%s\t%s\t%s\n' "$f" "$c" "$s"
      fi
    done
  done
}
[ -n "$SVCMON_NO_MAIN" ] || main
