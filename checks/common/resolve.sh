# os: linux, solaris10
# 이 서버에서 도메인 조회(경유 진단용). 입력: NAME
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
main() { getent hosts "$NAME" 2>/dev/null | awk -v n="$NAME" '{ printf "resolve\t%s\t%s\n", n, $1 }'; }
[ -n "$DARKFISH_NO_MAIN" ] || main
