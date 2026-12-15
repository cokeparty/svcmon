# os: linux, solaris10
# Tibero 점검: 읽기 전용 계정으로 로그인, 접속 IP별 세션 수, 락 대기 수.
# 입력: DBUSER, DBPASS(비밀), SID(TB_SID 별칭). TB_HOME, TB_SID, LD_LIBRARY_PATH는 인벤토리 env로 export.
# 필요한 권한: V$SESSION, V$LOCK 조회. 없으면 로그인 확인만 한다. (Tibero 버전별 열 이름은 회사망 시험에서 확인)
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
[ -n "$TB_HOME" ] && PATH="$TB_HOME/bin:$TB_HOME/client/bin:$PATH" && export PATH
[ -n "$TB_HOME" ] && LD_LIBRARY_PATH="$TB_HOME/lib:$TB_HOME/client/lib:$LD_LIBRARY_PATH" && export LD_LIBRARY_PATH

_sql() {
  tbsql -s <<EOF 2>&1
set heading off
set feedback off
set pagesize 0
connect $DBUSER/'$DBPASS'@${SID:-$TB_SID}
select 'LOGIN_OK' from dual;
select 'SESS|' || nvl(ipaddr, '?') || '|' || count(*) from v\$session group by ipaddr;
select 'LOCK|' || count(*) from v\$lock where req > 0;
exit
EOF
}

_convert() {
  awk '
    /^LOGIN_OK/ { ok = 1; print "db\tlogin\tok"; next }
    /^SESS\|/ { n = split($0, a, "|"); printf "db\tsess\t%s\t%s\n", a[2], a[n]; next }
    /^LOCK\|/ { split($0, a, "|"); printf "db\tlock\t%s\n", a[2]; next }
    /(TBR|ORA)-[0-9]+/ {
      if (ok) { if (!np) { np = 1; printf "db\tnopriv\t%s\n", $0 } }
      else if (err == "") err = $0
    }
    END { if (!ok) printf "db\tlogin\tfail\t%s\n", (err == "" ? "로그인 결과 없음" : err) }'
}

main() { _sql | _convert; }

[ -n "$DARKFISH_NO_MAIN" ] || main
