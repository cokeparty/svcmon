# os: linux, solaris10
# 연결 제안용 설정 파일 읽기. 입력: FILES='파일 또는 폴더(폴더면 *.conf, *.properties)'
# 파일당 2000줄까지. 읽을 수 없는 파일은 건너뛴다.
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
_emit() { [ -r "$1" ] || return 0; printf 'file\t%s\n' "$1"; head -2000 "$1" | awk '{ printf "line\t%s\n", $0 }'; }
main() {
  for f in ${FILES:-}; do
    if [ -d "$f" ]; then
      for g in "$f"/*.conf "$f"/*.properties; do [ -f "$g" ] && _emit "$g"; done
    else
      _emit "$f"
    fi
  done
}
[ -n "$DARKFISH_NO_MAIN" ] || main
