# os: linux, solaris10
# 자산 정보: OS, 톰캣·자바·nginx·httpd·postgres 버전. 프로세스 명령줄에서 경로를 찾아 그 바이너리에 버전을 묻는다.
# 출력: fact<TAB>종류<TAB>대상<TAB>값   (종류: os, tomcat, java, nginx, apache, postgres / 대상: 톰캣은 catalina.base, 나머지는 -)
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH

# 전체 명령줄 한 줄씩 (Solaris ps -ef는 80자에서 잘리므로 /usr/ucb/ps)
_procs() {
  case `uname -s` in
  Linux) ps -eo args= 2>/dev/null ;;
  *) /usr/ucb/ps -auxww 2>/dev/null | awk 'NR > 1 { k = ($10 ~ /^[A-Z][a-z][a-z]$/) ? 12 : 11
       s = ""; for (i = k; i <= NF; i++) s = s (i > k ? " " : "") $i; print s }' ;;
  esac
}

_os() {
  r=
  [ -f /etc/redhat-release ] && r=`head -1 /etc/redhat-release`
  [ -z "$r" ] && [ -f /etc/release ] && r=`head -1 /etc/release | sed 's/^ *//'`
  [ -z "$r" ] && r=`uname -sr`
  printf 'fact\tos\t-\t%s\n' "$r"
}

# 첫 줄만, 앞뒤 공백 없이
_first() { head -1 | sed 's/^ *//; s/ *$//'; }

main() {
  _os
  seen=" "
  web=
  _procs | while read line; do
    set -- $line
    bin=$1
    case "$line" in
    *java*-Dcatalina.base=*)
      base=`echo "$line" | sed 's/.*-Dcatalina\.base=\([^ ]*\).*/\1/'`
      home=$base
      case "$line" in *-Dcatalina.home=*) home=`echo "$line" | sed 's/.*-Dcatalina\.home=\([^ ]*\).*/\1/'` ;; esac
      case "$seen" in *" $base "*) continue ;; esac
      seen="$seen$base "
      v=
      [ -r "$home/RELEASE-NOTES" ] && v=`grep 'Apache Tomcat Version' "$home/RELEASE-NOTES" | _first | awk '{ print $NF }'`
      printf 'fact\ttomcat\t%s\t%s\n' "$base" "$v"
      j=`"$bin" -version 2>&1 | _first | sed 's/.*"\(.*\)".*/\1/'`
      printf 'fact\tjava\t%s\t%s\n' "$base" "$j"
      ;;
    "nginx: master process "*)
      case "$web" in *nginx*) continue ;; esac
      web="$web nginx"
      v=`"$4" -v 2>&1 | _first | sed 's/.*nginx\///'`
      printf 'fact\tnginx\t-\t%s\n' "$v"
      ;;
    */httpd\ *|*/httpd|*/apache2\ *|*/apache2)
      case "$web" in *apache*) continue ;; esac
      web="$web apache"
      v=`"$bin" -v 2>&1 | _first | sed 's/.*Apache\///; s/ .*//'`
      printf 'fact\tapache\t-\t%s\n' "$v"
      ;;
    */postgres\ *-D*|*/postmaster\ *-D*)
      case "$web" in *postgres*) continue ;; esac
      web="$web postgres"
      v=`"$bin" --version 2>&1 | _first | awk '{ print $NF }'`
      printf 'fact\tpostgres\t-\t%s\n' "$v"
      ;;
    esac
  done
}

[ -n "$DARKFISH_NO_MAIN" ] || main
