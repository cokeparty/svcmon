# os: linux, solaris10
# Oracle 점검: 읽기 전용 계정으로 로그인, 접속 머신별 세션 수, 락 대기 수.
# 입력: DBUSER, DBPASS(비밀), DBHOST(서비스 주소), SID(서비스 이름), PORT. 필요 시 ORACLE_HOME 등은 인벤토리 env로 export.
# 필요한 권한: V$SESSION, V$LOCK 조회 (SELECT_CATALOG_ROLE). 없으면 로그인 확인만 한다.
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
[ -n "$ORACLE_HOME" ] && PATH="$ORACLE_HOME/bin:$PATH" && export PATH

_sql() {
  sqlplus -s /nolog <<EOF 2>&1
set heading off feedback off pagesize 0 linesize 300 trimspool on
connect $DBUSER/"$DBPASS"@//${DBHOST:-127.0.0.1}:${PORT:-1521}/$SID
select 'LOGIN_OK' from dual;
select 'SESS|' || nvl(machine, '?') || '|' || count(*) from v\$session where type = 'USER' group by machine;
select 'LOCK|' || count(*) from v\$lock where request > 0;
exit
EOF
}

_convert() {
  awk '
    /^LOGIN_OK/ { ok = 1; print "db\tlogin\tok"; next }
    /^SESS\|/ { n = split($0, a, "|"); printf "db\tsess\t%s\t%s\n", a[2], a[n]; next }
    /^LOCK\|/ { split($0, a, "|"); printf "db\tlock\t%s\n", a[2]; next }
    /(ORA|TBR|SP2)-[0-9]+/ {
      if (ok) { if (!np) { np = 1; printf "db\tnopriv\t%s\n", $0 } }
      else if (err == "") err = $0
    }
    END { if (!ok) printf "db\tlogin\tfail\t%s\n", (err == "" ? "로그인 결과 없음" : err) }'
}

main() { _sql | _convert; }

[ -n "$DARKFISH_NO_MAIN" ] || main
