# needs: sudo
# os: linux, solaris10
# LISTEN 포트를 쥔 PID. Linux는 ss -ltnp, Solaris는 lsof가 있을 때만.
# pfiles는 대상 프로세스를 잠깐 멈추므로 쓰지 않는다.
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH

main() {
  case `uname -s` in
  Linux)
    ss -ltnp 2>/dev/null | awk '{ n=split($4, p, ":"); port=p[n];
      s=$0; while (match(s, /pid=[0-9]+/)) { printf "owner\t%s\t%s\n", port, substr(s, RSTART+4, RLENGTH-4); s=substr(s, RSTART+RLENGTH) } }'
    ;;
  *)
    L=
    for c in lsof /usr/local/bin/lsof /usr/sfw/bin/lsof /opt/csw/bin/lsof /opt/sfw/bin/lsof; do
      if command -v $c >/dev/null 2>&1; then L=$c; break; fi
    done
    if [ -n "$L" ]; then
      $L -nP -iTCP -sTCP:LISTEN 2>/dev/null | awk 'NR > 1 { a=$(NF-1); n=split(a, p, ":"); printf "owner\t%s\t%s\n", p[n], $2 }'
    elif [ "${USE_PFILES:-}" = "1" ]; then
      # 사람이 discover --pfiles로 명시했을 때만: 미들웨어 프로세스에 한해 pfiles(잠깐 멈춤)로 LISTEN 소켓을 찾는다
      ps -eo pid=,comm= 2>/dev/null | awk '$2 ~ /(java|tbsvr|nginx|httpd|postgres|tnslsnr|gunicorn|uwsgi)$/ { print $1 }' |
      while read pid; do
        pfiles "$pid" 2>/dev/null | awk -v pid="$pid" '
          function flush() { if (sock && port != "" && !peer) printf "owner\t%s\t%s\n", port, pid; sock = 0; port = ""; peer = 0 }
          /^ *[0-9]+: S_IFSOCK/ { flush(); sock = 1; next }
          /^ *[0-9]+: / { flush(); next }
          sock && /sockname: AF_INET/ { port = $NF }
          sock && /peername:/ { peer = 1 }
          END { flush() }'
      done
    else
      echo owner_unavailable
    fi
    ;;
  esac
}

[ -n "$DARKFISH_NO_MAIN" ] || main
