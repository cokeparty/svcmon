# 회사망 첫 시험 순서

개발 PC에서는 회사 서버에 접속할 수 없어서, 아래 항목은 회사 PC에서 처음 돌릴 때 확인해야 한다.
작게 시작한다: Solaris 10 1대, RHEL 1대, DB 1대, 도메인 1개.

## 0. 준비
1. `svcmon.exe`와 `checks/`, `actions/` 폴더를 회사 PC의 한 폴더에 둔다.
2. `inventory.example/`를 `inventory/`로 복사하고 시험할 서버 4대만 남겨 고친다.
3. `svcmon.exe validate` → "인벤토리 이상 없음"이 나와야 한다.

## 1. 접속
1. `svcmon.exe serve` → 브라우저로 http://127.0.0.1:8700 → 마스터 비밀번호를 정한다.
2. 자격 증명 화면에서 계정을 넣고 "연결 시험"을 누른다.
   - Solaris가 "네트워크 오류"면 구형 SSH 알고리즘 문제일 수 있다. 호스트에 `legacy_algos: true`를 넣고 다시 시도한다.
   - 그래도 안 되면 `svcmon/ssh.py`의 `disabled_algorithms`·kex 선호 목록을 조정해야 한다.

## 2. 가벼운 점검 (`svcmon.exe status --now`)
- Solaris: 톰캣 프로세스의 명령줄이 잘리지 않고 `-Dcatalina.base=`까지 보이는지 확인한다(`/usr/ucb/ps -auxww` 조인).
  레코드가 깨지면 nawk와 gawk의 차이일 수 있다.
- 중복 톰캣이 있는 서버: "PID … 포트 보유/없음"이 맞는지 본다.
  - Linux는 `sudo ss -ltnp`로 확인한다.
  - Solaris는 lsof가 없으면 "포트 보유 확인 불가"로 나온다.
- sudo 비밀번호 입력: `sudo -k -S`가 통하는지 확인한다. "must have a tty"가 나오는 서버는 PTY로 재시도하는데, 출력에 비밀번호가 섞이지 않는지도 본다.
- 헬스 URL: curl/wget이 없는 Solaris는 "헬스 URL 확인 불가"로 나온다.

## 3. 연결 점검 (`svcmon.exe links --now`)
- WAS→DB 구간: Solaris에서 perl TCP 시험이 동작하는지, RHEL에서 `timeout`+`/dev/tcp`가 동작하는지 확인한다.
- 설정 파일 제안: 톰캣 `conf/context.xml`을 읽을 권한이 없으면 제안이 나오지 않는다. 이건 정상이다.

## 4. DB 점검 (현황 → DB 서비스 → "DB 점검 실행")
- Tibero: 인벤토리 `db.env`에 TB_HOME, TB_SID를 넣는다. `tbsql` 접속 구문과 `V$SESSION.IPADDR`, `V$LOCK.REQ` 열 이름이 버전에 맞는지 확인한다.
- Oracle: `//127.0.0.1:포트/서비스명`으로 붙는지 확인한다. SID만 쓰는 DB면 env에 ORACLE_SID를 넣고 스크립트를 조정한다.
- PostgreSQL: 점검 계정에 `pg_monitor`가 없으면 "세션 조회 권한 없음"으로 나온다. 정상이다.

## 5. 도메인 진단 (`svcmon.exe diagnose <도메인>`)
- 회사 PC에서 외부 WAF 주소로 나갈 수 없거나 사내 DNS가 다른 IP를 주면, 도메인에 `probe_from`이나 `dns_server`를 넣는다.

## 6. 실행 통제
- 아무 읽기 전용 스크립트를 `svcmon.exe run x.sh --targets <서버>`로 요청한다. 대시보드 승인 대기 → 마스터 비밀번호로 승인 → `svcmon.exe result <번호>`로 결과를 확인한다.
- 시험용 톰캣을 일부러 두 번 띄운 뒤 `svcmon.exe act dedupe-tomcat <서비스>`를 실행해 TERM→30초→KILL 순서를 확인한다(운영 서버에서는 하지 않는다).

## 7. 다른 PC로 전달
- exe와 `checks/`, `actions/`, `inventory/`, `data/vault.enc`, `data/known_hosts`를 복사한다. `local.key`는 빼고 복사한다.
- 새 PC에서 마스터 비밀번호로 열리는지, 서버마다 첫 접속 확인 없이 바로 점검되는지 확인한 뒤, 마스터 비밀번호를 바꾼다.
