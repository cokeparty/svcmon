# needs: sudo
# os: linux, solaris10
# LISTEN 포트를 쥔 PID. Linux는 ss -ltnp, Solaris는 lsof가 있을 때만.
# pfiles는 대상 프로세스를 잠깐 멈추므로 쓰지 않는다.
LC_ALL=C; export LC_ALL

main() {
  case `uname -s` in
  Linux)
    ss -ltnpH 2>/dev/null | awk '{ n=split($4, p, ":"); port=p[n];
      s=$0; while (match(s, /pid=[0-9]+/)) { printf "owner\t%s\t%s\n", port, substr(s, RSTART+4, RLENGTH-4); s=substr(s, RSTART+RLENGTH) } }'
    ;;
  *)
    L=
    for c in lsof /usr/local/bin/lsof /usr/sfw/bin/lsof /opt/csw/bin/lsof /opt/sfw/bin/lsof; do
      if command -v $c >/dev/null 2>&1; then L=$c; break; fi
    done
    if [ -n "$L" ]; then
      $L -nP -iTCP -sTCP:LISTEN 2>/dev/null | awk 'NR > 1 { a=$(NF-1); n=split(a, p, ":"); printf "owner\t%s\t%s\n", p[n], $2 }'
    else
      echo owner_unavailable
    fi
    ;;
  esac
}

[ -n "$SVCMON_NO_MAIN" ] || main
