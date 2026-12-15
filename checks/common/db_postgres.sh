# os: linux, solaris10
# PostgreSQL 점검: 읽기 전용 계정으로 로그인, 클라이언트 IP별 세션 수, 락 대기 수.
# 입력: DBUSER, DBPASS(비밀), DBHOST(서비스 주소), DBNAME, PORT. 필요한 권한: pg_monitor 롤. 없으면 로그인 확인만 한다.
# 비밀번호는 PGPASSWORD로 이 스크립트 안에서만 쓴다(ps 명령줄에 나오지 않음).
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
TAB=`printf '\t'`

_psql_bin() {
  if command -v psql >/dev/null 2>&1; then echo psql; return; fi
  for p in /usr/pgsql-*/bin/psql /usr/local/pgsql/bin/psql /opt/PostgreSQL/*/bin/psql; do
    [ -x "$p" ] && { echo "$p"; return; }
  done
  echo psql
}

_q() {
  PGPASSWORD="$DBPASS" "$PSQL" -h "${DBHOST:-127.0.0.1}" -p "${PORT:-5432}" -U "$DBUSER" -d "${DBNAME:-postgres}" -At -F "$TAB" -c "$1" 2>&1
}

main() {
  PSQL=`_psql_bin`
  out=`_q "select 1"`
  if [ "$out" != "1" ]; then
    printf 'db\tlogin\tfail\t%s\n' "`echo $out | cut -c1-200`"
    return
  fi
  printf 'db\tlogin\tok\n'
  if [ "`_q "select pg_has_role(current_user, 'pg_monitor', 'member')"`" != "t" ]; then
    printf 'db\tnopriv\tpg_monitor\n'
    return
  fi
  _q "select coalesce(host(client_addr), 'local'), count(*) from pg_stat_activity where backend_type = 'client backend' group by 1" |
    awk -F"$TAB" 'NF == 2 { printf "db\tsess\t%s\t%s\n", $1, $2 }'
  _q "select count(*) from pg_locks where not granted" | awk '/^[0-9]+$/ { printf "db\tlock\t%s\n", $1 }'
}

[ -n "$DARKFISH_NO_MAIN" ] || main
