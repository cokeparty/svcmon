# os: linux, solaris10
# 이 서버에서 도메인 조회(경유 진단용). 입력: NAME
LC_ALL=C; export LC_ALL
main() { getent hosts "$NAME" 2>/dev/null | awk -v n="$NAME" '{ printf "resolve\t%s\t%s\n", n, $1 }'; }
[ -n "$SVCMON_NO_MAIN" ] || main
