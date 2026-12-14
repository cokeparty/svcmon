# svcmon — Claude Code 작업 안내

에이전트 없이 SSH로 서버(Solaris·RHEL·Windows)와 WEB·WAS·DB를 점검하는 도구다. 프로그램 안에는 AI가 없다.
너(Claude Code)는 아래 명령과 파일로 이 도구를 바깥에서 쓴다. 설계는 `docs/design.md`에 있다.

## 먼저 지킬 규칙

- `data/vault.enc`, `data/local.key`를 읽거나 열거나 복호화하지 않는다. 비밀번호가 필요하면 사람에게 대시보드 "자격 증명" 화면에서 넣어 달라고 한다.
- 승인 API(`/api/requests/<id>/approve`)를 부르지 않는다. 승인은 사람이 대시보드에서 마스터 비밀번호로 한다.
- `actions/` 폴더를 고치지 않는다. 자동 조치 목록은 사람이 관리한다.
- `checks/`에 파일을 쓰지 않는다. `checks/`의 스크립트는 사람이 검토한 것이라 승인 없이 돈다. 새 스크립트는 `drafts/`에 쓰고 `svcmon run drafts/<파일>`로 승인을 받는다.
- 서버에서 무언가를 실행하려면 반드시 `svcmon run`을 쓴다. ssh로 직접 접속하지 않는다.
- 서버를 바꾸는 명령(재기동, kill, 파일 수정)을 스크립트에 넣을 때는 사람에게 먼저 이유를 설명한다.
- 서버 IP·계정 같은 회사 정보를 외부로 보내지 않는다.

## 명령 (serve가 켜져 있어야 함: `svcmon serve`)

| 명령 | 하는 일 | 종료 코드 |
|---|---|---|
| `svcmon status --json` | 최근 점검 결과 (`--now`면 지금 점검) | 0 정상, 1 경고, 2 장애, 3 실행 오류 |
| `svcmon links --json` | 연결 점검 결과 (`--now`면 지금 점검) | 2 끊김, 1 미등록 연결 |
| `svcmon diagnose <도메인> --json` | 도메인 장애 구간 진단 | 2 원인 후보 있음 |
| `svcmon run <파일> --targets a,b [--sudo] --json` | 스크립트 실행 요청 | 1 승인 대기 |
| `svcmon result <번호> --wait --json` | 실행 결과 (승인될 때까지 최대 10분 대기) | 0 완료 |
| `svcmon act dedupe-tomcat <서비스> --json` | 중복 톰캣 정리 (정해진 조치) | 1 승인 대기 |
| `svcmon discover --json` | 서버에 떠 있는 미들웨어를 찾아 `inventory/discovered.yaml` 초안 작성 | 1 차이 있음 |
| `svcmon validate` | 인벤토리 검사 (serve 없이 됨) | 2 오류 |
| `svcmon import-excel <xlsx> --map map.yaml` | 자산 목록을 `inventory/imported.yaml` 초안으로 (serve 없이 됨) | 1 차이 있음 |

`--json` 출력 예 (`status`):
```json
{"summary": {"ok": 120, "warn": 9, "fail": 3, "unknown": 0},
 "hosts": {"was01": {"status": "ok", "overall": "warn", "reasons": [], "group": "민원업무"}},
 "services": {"was01-portal": {"status": "warn", "reasons": ["프로세스 2개(중복)", "PID 2101 포트 보유", "PID 2290 포트 없음"],
                               "host": "was01", "action": "dedupe-tomcat"}}}
```

## 장애 대응 흐름

1. 사람이 "OO 사이트 안 열려"라고 하면 `svcmon diagnose <도메인> --json`을 먼저 실행한다.
2. `cause`가 원인 후보다. `steps[].evidence`에 근거가 있다. 타임아웃이면 방화벽·네트워크, 접속 거부면 서비스 미기동 쪽이다.
3. 더 볼 것이 있으면 읽기 전용 점검 스크립트를 짜서 `svcmon run`으로 요청한다. 그다음 사람에게 승인을 부탁하고 `svcmon result <번호> --wait`로 결과를 받는다.
4. 같은 내용·같은 권한(sudo 여부)의 스크립트는 한 번 승인되면 다시 묻지 않는다. 조치(kill) 승인은 한 번만 쓰인다. 자주 쓰는 검증된 스크립트는 사람에게 `checks/`로 옮겨 달라고 제안한다.
5. 서버 상태가 "인증 차단"이면 비밀번호가 틀려 재시도를 멈춘 것이다(계정 잠금 방지). 사람에게 자격 증명을 다시 저장하거나 연결 시험을 해 달라고 한다.

## 인벤토리 (`inventory/*.yaml`, 사람과 AI가 함께 고침)

예시는 `inventory.example/`에 있다. 고친 뒤에는 반드시 `svcmon validate`를 돌린다.
- `hosts`: name, ip(SSH용), os(linux|solaris10|windows), credential(자격 증명 이름), group, memo, legacy_algos, service_ip
- `services`: id, host, type(tomcat|python|nginx|apache|iis|postgres|oracle|tibero), ports, home(톰캣은 CATALINA_BASE),
  health_url, log_files, config_files, purpose(용도), connects_to(연결 대상 id), match(python 프로세스 패턴), db(credential, sid, dbname, port, env)
- `devices`: id, type(waf|l4), address 또는 vip(host:port), members, connects_to
- `domains`: name, entry(첫 노드 id), expect_ip, url_path, dns_server, probe_from
- 값에는 셸 특수문자를 넣을 수 없다(`validate`가 막는다). 비밀번호는 인벤토리에 절대 넣지 않는다.

## 점검 스크립트 쓰는 법 (AI는 `drafts/<이름>.sh`에 쓰고, 사람이 검토 후 `checks/<linux|solaris|common>/`로 옮김)

```sh
# needs: sudo            ← 관리자 권한이 필요할 때만 (첫 줄들의 주석)
# os: linux, solaris10
LC_ALL=C; export LC_ALL
main() {
  # 결과는 한 줄에 레코드 하나, 탭 구분: 종류<TAB>값<TAB>값...
  printf 'disk\t%s\t%s\n' "/app" "`df -k /app | awk 'NR==2 {print $5}'`"
}
[ -n "$SVCMON_NO_MAIN" ] || main    ← 시험에서 함수를 바꿔 끼우려고 필요
```
- 실행할 때 svcmon이 맨 앞에 `# svcmon:<이름>` 줄과 입력 변수(`NAME='값'`)를 붙인다.
- 스크립트는 stdin으로 실행되며 대상 서버에 파일을 남기면 안 된다(임시 파일 금지).
- Solaris 10: `/usr/xpg4/bin/sh`로 실행된다. `$(...)` 대신 백틱, `local`·`[[` 금지. `ps -ef`는 80자에서 잘리므로 `/usr/ucb/ps -auxww`. `timeout` 명령은 없다.
- 알려진 레코드: proc, listen, addr, conn, health, owner, tcp, log, resolve, db, file/line. 새 종류는 결과의 `other`로 들어간다.

## 개발

- 시험: `.venv/Scripts/python -m pytest -q` (Git Bash가 있으면 sh 스크립트 시험도 돈다)
- 화면 확인: `svcmon serve --demo` (데모 인벤토리와 가짜 서버 출력은 `demo/`에 있음)
- exe 빌드: `.venv/Scripts/pyinstaller svcmon.spec --noconfirm` → `dist/svcmon.exe`. 배포할 때는 exe와 함께
  `checks/`, `actions/`, `inventory/`, `data/vault.enc`, `data/known_hosts`를 넘기고, `data/local.key`는 빼고 넘긴다.
