# darkfish — Claude Code 작업 안내

에이전트 없이 SSH로 서버(Solaris·RHEL·Windows)와 WEB·WAS·DB를 점검하는 도구다. 프로그램 안에는 AI가 없다.
너(Claude Code)는 아래 명령과 파일로 이 도구를 바깥에서 쓴다. 설계는 `docs/design.md`에 있다.

## 먼저 지킬 규칙

- `data/vault.enc`, `data/local.key`를 읽거나 열거나 복호화하지 않는다. 비밀번호가 필요하면 사람에게 대시보드에서 그 서버를 눌러 "접속 계정"에 넣어 달라고 한다(여러 대는 자산 표에서 골라 한 번에).
- 승인 API(`/api/requests/<id>/approve`)를 부르지 않는다. 승인은 사람이 대시보드에서 마스터 비밀번호로 한다.
- `actions/` 폴더를 고치지 않는다. 자동 조치 목록은 사람이 관리한다.
- `checks/`에 파일을 쓰지 않는다. `checks/`의 스크립트는 사람이 검토한 것이라 승인 없이 돈다. 새 스크립트는 `drafts/`에 쓰고 `darkfish run drafts/<파일>`로 승인을 받는다.
- 서버에서 무언가를 실행하려면 반드시 `darkfish run`을 쓴다. ssh로 직접 접속하지 않는다.
- 서버를 바꾸는 명령(재기동, kill, 파일 수정)을 스크립트에 넣을 때는 사람에게 먼저 이유를 설명한다.
- 서버 IP·계정 같은 회사 정보를 외부로 보내지 않는다.

## 명령 (serve가 켜져 있어야 함: `darkfish serve` 또는 darkfish.exe 더블클릭)

| 명령 | 하는 일 | 종료 코드 |
|---|---|---|
| `darkfish status --json` | 최근 점검 결과 (`--now`면 지금 점검) | 0 정상, 1 경고, 2 장애, 3 실행 오류 |
| `darkfish links --json` | 연결 점검 결과 (`--now`면 지금 점검) | 2 끊김, 1 미등록 연결 |
| `darkfish diagnose <도메인> --json` | 도메인 장애 구간 진단 | 2 원인 후보 있음 |
| `darkfish run <파일> --targets a,b [--sudo] --json` | 스크립트 실행 요청 | 1 승인 대기 |
| `darkfish result <번호> --wait --json` | 실행 결과 (승인될 때까지 최대 10분 대기) | 0 완료 |
| `darkfish act dedupe-tomcat <서비스> --json` | 중복 톰캣 정리 (정해진 조치) | 1 승인 대기 |
| `darkfish discover --json` | 서버에 떠 있는데 자산에 없는 미들웨어를 `drafts/discovered.json`(가져오기 형식)으로 | 1 자산에 없는 것 있음 |
| `darkfish assets import <파일.json\|.yaml> [--dry-run] --json` | 자산 넣기·고치기·지우기 (serve 없이 됨) | 0 반영, 2 검증 오류(아무것도 안 바뀜) |
| `darkfish assets export [--out 파일]` | 지금 자산 전체를 가져오기 형식 JSON으로 (serve 없이 됨) | 0 |
| `darkfish validate` | DB에 든 자산 검사 (serve 없이 됨) | 2 오류 |

`--json` 출력 예 (`status`):
```json
{"summary": {"ok": 120, "warn": 9, "fail": 3, "unknown": 0},
 "hosts": {"was01": {"status": "ok", "overall": "warn", "reasons": [], "group": "민원업무"}},
 "services": {"was01-portal": {"status": "warn", "reasons": ["프로세스 2개(중복)", "포트 8080 사용 중 (PID 2101)", "포트 없음 (PID 2290)"],
                               "verified": ["process", "port", "health"], "host": "was01", "action": "dedupe-tomcat"}}}
```
판정은 PID가 아니라 프로세스 존재와 포트 LISTEN으로 한다. PID는 중복 톰캣 중 어느 쪽을 정리할지 가리키려고 함께 적을 뿐이다.

상태 단어(화면·보고에 그대로 쓴다):
- 서버: 접속됨 / 접속 안 됨 / 계정 없음 / 인증 차단 / 호스트 키 변경 / 외부 확인(Windows)
- 서비스: 완전 정상(`verified`에 health까지) / 정상(기본 확인)(프로세스·포트만) / 경고 / 장애
- 연결: 연결 확인 / 끊김 / 사용 안 함(idle) / 미등록(undeclared) / 미확인(unknown)

## 장애 대응 흐름

1. 사람이 "OO 사이트 안 열려"라고 하면 `darkfish diagnose <도메인> --json`을 먼저 실행한다.
2. `cause`가 원인 후보다. `steps[].evidence`에 근거가 있다. 끊긴 구간은 대상 서버의 LISTEN과 서버 방화벽(firewalld·iptables·ipfilter)을
   자동으로 조회해 "서버 방화벽 차단", "127.0.0.1에만 열림", "서버는 정상, 중간 네트워크 장비 의심" 중 하나로 설명하고 확인 명령을 붙인다.
   도메인에 `was`(처리 WAS)가 지정돼 있으면 그 WAS까지의 경로만 본다.
3. 더 볼 것이 있으면 읽기 전용 점검 스크립트를 짜서 `darkfish run`으로 요청한다. 그다음 사람에게 승인을 부탁하고 `darkfish result <번호> --wait`로 결과를 받는다.
4. 같은 내용·같은 권한(sudo 여부)의 스크립트는 한 번 승인되면 다시 묻지 않는다. 조치(kill) 승인은 한 번만 쓰인다. 자주 쓰는 검증된 스크립트는 사람에게 `checks/`로 옮겨 달라고 제안한다.
5. 서버 상태가 "인증 차단"이면 비밀번호가 틀려 재시도를 멈춘 것이다(계정 잠금 방지). 사람에게 자격 증명을 다시 저장하거나 연결 시험을 해 달라고 한다.

## 자산 넣기 (AI가 주로 하는 일)

자산은 DB(기본 `data/darkfish.db`, `darkfish.ini`에 PostgreSQL을 적으면 원격 DB)에 있다. 사람은 웹 "자산" 화면에서 고치고,
AI는 회사 자산 데이터(API 응답·엑셀 등)를 아래 형식 JSON으로 바꿔 `darkfish assets import`로 넣는다.

```json
{"hosts": [{"name": "was01", "ip": "10.1.2.11", "os": "solaris10", "group": "민원업무", "credential": "sol-ssh", "legacy_algos": true}],
 "services": [{"id": "was01-portal", "host": "was01", "type": "tomcat", "home": "/app/tomcat_portal", "ports": [8080],
               "health_url": "http://127.0.0.1:8080/portal/health", "purpose": "민원포털 WAS", "connects_to": ["db01-tibero"]}],
 "devices": [{"id": "l4-minwon", "type": "l4", "vip": "10.1.0.10:443", "members": ["web01-nginx"]}],
 "domains": [{"name": "minwon.example.go.kr", "entry": "l4-minwon", "was": ["was01-portal"], "expect_ip": ["203.0.113.10"]}]}
```
- 키는 hosts·domains가 `name`, services·devices가 `id`다. 같은 키가 있으면 준 필드만 고치고(나머지는 그대로), 없으면 추가한다.
  값을 `null`로 주면 그 필드를 지운다. 항목에 `"_delete": true`를 주면 그 항목을 지운다. 웹에서 적은 메모·용도는 필드를 주지 않으면 보존된다.
- 반영 전에 전체 자산을 검사한다. 오류가 하나라도 있으면 아무것도 바뀌지 않고 종료 코드 2와 `errors`가 나온다. 먼저 `--dry-run`으로 확인한다.
- 필드:
  - `hosts`: name, ip(SSH용), os(linux|solaris10|windows, 모르면 생략: 첫 점검 때 uname으로 채움), credential·sudo_credential(넣지 않는다: 사람이 화면에서 계정을 넣으면 자동으로 정해짐), port, group, memo, legacy_algos, service_ip
  - `services`: id, host, type(tomcat|python|nginx|apache|iis|postgres|oracle|tibero), ports, home(톰캣 CATALINA_BASE, 모르면 생략: 포트로 찾아 채움),
    health_url(있어야 "완전 정상"까지 확인), log_files, config_files, purpose, connects_to, match(python 프로세스 패턴), db(credential, sid, dbname, port, env)
  - `devices`: id, type(waf|l4), address 또는 vip(host:port), members, connects_to
  - `domains`(화면의 "서비스"): name(도메인), title(서비스명), env(환경: PROD 등), entry(첫 노드 id, 연결된 WEB·WAS가 없으면 생략), was(처리 WAS id 목록, entry에서 이어져 있어야 함), expect_ip, url_path, dns_server, probe_from
- 값에는 셸 특수문자를 넣을 수 없다(검사가 막는다). 비밀번호는 자산에 절대 넣지 않는다(계정 이름만).
- 회사 서비스 표(열: No, 서비스명, 도메인, 환경, WAS·DB·WEB 대수, WEB, WAS 호스트/IP/포트/엔진, DB 호스트/DB명/IP/포트/엔진) 읽는 법.
  표 형식은 바뀔 수 있으니 열 이름을 보고 맞춘다.
  - 한 줄이 "도메인 → WEB → WAS → DB" 경로 하나다. WAS나 DB가 2대 이상이면 같은 서비스가 여러 줄로 나온다. 같은 도메인의 줄을 합친다.
  - `서비스명` → domains.title(WEB·WAS·DB 서비스의 `purpose`에도 적어 두면 좋다). `도메인` → domains.name, `환경` → domains.env, `was`에는 그 도메인의 WAS 서비스 id를 모두 넣는다.
  - 업무(`group`)는 정확한 데이터가 없으면 넣지 않는다. 화면은 업무로 나누지 않는다.
  - `WEB` 칸 `pirproxy01 (203.246.184.198:443)` → 서버 pirproxy01(ip 203.246.184.198)와 WEB 서비스(포트 443).
    엔진을 모르면 type은 nginx로 두고 purpose에 "웹 프록시(엔진 미상)"라고 적는다. 도메인의 entry는 이 WEB 서비스다.
  - `(직접 노출)`이면 WEB이 없고, 도메인 entry가 WAS 서비스다. `(DB 연결 없음)`은 그 부분을 만들지 않는다. `(연결 WAS 없음)`이면 도메인을 name·title·env만으로 넣는다(entry 생략).
  - WAS 엔진 `tomcat 8.5.78` → type tomcat(버전은 버전 확인으로 채워짐). DB 엔진 `EPAS` → postgres, `oracle 11g` → oracle, `tibero` → tibero. DB명은 db.dbname(Oracle·Tibero는 db.sid).
  - 서비스 id는 `<호스트>-<종류>`(예: ppibpmwas01-tomcat). 같은 호스트에 같은 종류가 둘이면 포트를 붙인다(…-tomcat-8080).
  - connects_to: WEB → WAS, WAS → DB. 같은 서버·서비스는 여러 서비스(도메인)에서 공유되니 중복으로 만들지 않는다.
- 예시: `inventory.example/`(YAML도 import 가능). 회사 원본 데이터 파일은 작업이 끝나면 지운다.

## 점검 스크립트 쓰는 법 (AI는 `drafts/<이름>.sh`에 쓰고, 사람이 검토 후 `checks/<linux|solaris|common>/`로 옮김)

```sh
# needs: sudo            ← 관리자 권한이 필요할 때만 (첫 줄들의 주석)
# os: linux, solaris10
LC_ALL=C; export LC_ALL
main() {
  # 결과는 한 줄에 레코드 하나, 탭 구분: 종류<TAB>값<TAB>값...
  printf 'disk\t%s\t%s\n' "/app" "`df -k /app | awk 'NR==2 {print $5}'`"
}
[ -n "$DARKFISH_NO_MAIN" ] || main    ← 시험에서 함수를 바꿔 끼우려고 필요
```
- 실행할 때 darkfish가 맨 앞에 `# darkfish:<이름>` 줄과 입력 변수(`NAME='값'`)를 붙인다.
- 스크립트는 stdin으로 실행되며 대상 서버에 파일을 남기면 안 된다(임시 파일 금지).
- Solaris 10: `/usr/xpg4/bin/sh`로 실행된다. `$(...)` 대신 백틱, `local`·`[[` 금지. `ps -ef`는 80자에서 잘리므로 `/usr/ucb/ps -auxww`. `timeout` 명령은 없다.
- 알려진 레코드: proc, listen, addr, conn, health, owner, tcp, log, resolve, db, file/line. 새 종류(fact, fw* 등)는 결과의 `other`로 들어간다.

## 개발

- 시험: `.venv/Scripts/python -m pytest -q` (Git Bash가 있으면 sh 스크립트 시험도 돈다)
- 화면 확인: `darkfish --demo` (데모 자산과 가짜 서버 출력은 `demo/`, 다시 만들기 `python demo/make_demo.py`)
- 화면 소스는 `web/`(React + Vite, 표는 AG Grid, 지도는 React Flow + ELK). 고친 뒤 `cd web && npm run build` → `darkfish/static/`에 결과가 써진다(이 폴더는 손으로 고치지 않는다).
  개발 중에는 `npm run dev`(http://localhost:5190, API는 127.0.0.1:8701의 데모 서버로 넘김).
- exe 빌드: `.venv/Scripts/pyinstaller darkfish.spec --noconfirm` → `dist/darkfish.exe`. 배포할 때는 exe와 함께
  `checks/`, `actions/`, `data/darkfish.db`(자산), `data/vault.enc`, `data/known_hosts`를 넘기고, `data/local.key`는 빼고 넘긴다.
