# 서버 점검 도구 설계 (가칭 darkfish)

작성 2026-12-14. 상태: 초안. 사용자 답변과 Antigravity(Gemini) 검토 3회(약점 검토, 접근 방식 비교, 빌더 관점 검토)를 반영함.

## 1. 목적

운영자 1명이 사내 Windows PC에서 50~200대의 이기종 서버(Solaris·RHEL·Windows)를 관리한다. 이 도구는 그 서버들 위의 WEB·WAS·DB가 떠 있는지, 서로 제대로 연결돼 있는지를 웹 화면 하나로 보여 준다. "도메인으로 접속이 안 된다"는 연락이 오면 DNS·WAF·L4·WEB·WAS·DB·방화벽 중 어느 구간이 끊겼는지 몇 분 안에 찾게 해 준다.

- 대상 서버에는 아무것도 설치하지 않는다. SSH로 스크립트를 흘려보내 실행하고 결과만 받는다.
- 프로그램 안에는 AI(LLM API)를 넣지 않는다. AI는 회사 API로 쓰는 Claude Code가 **바깥에서** 이 도구를 조작하는 방식으로 쓴다. Claude Code는 명령을 실행하고, 점검 스크립트와 인벤토리 파일을 작성·수정한다. 그래서 명령, 출력(JSON), 파일 형식이 AI가 읽고 쓰기 쉬워야 한다.

## 2. 목표 / 비목표 / 실패 조건

**목표**
1. 서비스 기동 확인: 프로세스, LISTEN 포트, (있으면) 헬스 URL
2. 좀비·중복 프로세스 탐지. 특히 같은 CATALINA_BASE로 톰캣이 2개 이상 뜬 경우
3. WEB→WAS, WAS→DB 연결 확인. "선언한 연결"과 "실제 관찰된 연결", "직접 접속해 본 결과"를 함께 보여 준다
4. 도메인 진단: 구간별로 점검하고 처음 끊긴 지점과 근거를 표시
5. 서비스마다 용도 메모
6. 웹 대시보드(현황 / 연결 지도 / 도메인 진단) + 같은 기능의 CLI(`--json`)
7. 미리 정한 조치(예: 중복 톰캣 정리)는 자동 실행, 그 밖의 원격 실행은 사람 승인 후
8. 낡은 자산 목록(엑셀)을 가져오고, 자동 탐색 결과와의 차이를 보여 줌

**비목표 (1차 범위에서 제외)**
- 프로그램 내 AI API 탑재
- 알림(메일·문자·메신저)
- 다중 사용자·로그인. 혼자 쓰므로 웹은 127.0.0.1에서만 연다
- CPU·메모리 같은 시계열 성능 모니터링
- IIS 서버 내부 점검. 원격 접속 방식이 확인되면 2차에서 추가한다
- 설정 배포·형상 관리

**실패 조건 (기능이 돌아가도 이러면 실패)**
- 점검이 운영 서버에 변경이나 눈에 띄는 부하를 준다
- 대상 서버에 파일·프로세스를 남긴다
- 정상인데 "끊김"으로 표시하는 오탐이 잦아 화면을 믿을 수 없다. 예: 커넥션 풀이 유휴 상태라 ESTABLISHED가 없는 경우
- 서버 한 대의 SSH 지연이 전체 점검을 멈춘다
- 비밀번호가 인벤토리·로그·JSON 출력·화면에 평문으로 나온다
- 승인 없이 화이트리스트 밖의 변경 명령이 실행된다

## 3. 환경과 제약 (사용자 답변)

| 항목 | 내용 |
|---|---|
| 실행 위치 | 사내 Windows PC (개발용 PC와 다름) |
| 네트워크 | PC에서 모든 대상 서버로 SSH 직접 접속 가능, 인터넷 가능 |
| OS | Solaris 10 이하, RHEL 7 이상, Windows(IIS) |
| Windows 원격 접속 | 모름 → 1차는 외부 점검만 |
| SSH 계정 | 일반 계정 + sudo. sudo는 전체 허용(ALL), Solaris 포함. 비밀번호를 물음 |
| 비밀번호 보관 | 앱 자체 금고(KeePass 등 외부 프로그램 연동 없음). 사용자는 마스터 비밀번호 1개만 정하고, 나머지 비밀번호는 금고 파일째 다른 사람에게 전달할 수 있어야 함 |
| DB | 점검용 읽기 전용 계정 발급 가능 (PostgreSQL, Tibero, Oracle) |
| 규모 | 서버 50~200대 |
| 중간 장비 | 일부 WAS 앞 L4, 서버별 방화벽, 외부 접속 시 WAF |
| AI 허용 범위 | 정해진 조치는 자동, 나머지는 승인 후. 자동 조치는 **호출할 때만** 실행하고, 5분 점검이 스스로 조치하지는 않음 |
| 사용자 | 1명 |
| 자산 목록 | 엑셀 있음, 낡음 |
| 갱신 방식 | 가벼운 점검은 5분 자동, 무거운 점검은 버튼 |

## 4. 검토한 접근 방식

| 안 | 내용 | 결과 |
|---|---|---|
| **A. 자체 점검 엔진 + 웹 대시보드 + CLI** | Python 프로그램 하나에 엔진(SSH 실행·판정), 웹 화면, CLI를 함께 둔다. 사람은 웹으로, Claude Code는 CLI(JSON)로 같은 엔진을 쓴다 | **선택** |
| B. Ansible(WSL2) + AI 보조 | 병렬 SSH와 sudo가 검증돼 있음 | 탈락. Windows PC에서 WSL2가 필요하다. Solaris 10은 대상 서버 Python 문제로 raw 명령으로 우회해야 해서 장점이 사라진다. 진단·연결 비교 로직은 결국 직접 짜야 한다 |
| C. 웹 대시보드 중심 + AI 코파일럿 내장 | 화면에서 AI가 원인을 제안 | 탈락. "프로그램 내 AI 미탑재" 조건에 어긋난다. 대시보드 부분은 A에 흡수했다 |
| D. 기성 모니터링(Zabbix·Grafana 등) | 화면·알림이 기본 제공 | 탈락. 에이전트 없이 쓰면 기능이 약하다. "구간별로 어디서 끊겼나" 화면은 직접 만드는 게 더 짧다. 1인 운영에는 무겁다 |

## 5. 전체 구조

```
server-check/
  CLAUDE.md               # Claude Code용 안내: 명령, 파일 형식, 규칙
  inventory/              # 사람·AI가 편집하는 원본 (YAML, 여러 파일 가능)
    hosts.yaml
    services.yaml
    devices.yaml          # WAF, L4 등 중간 장비
    domains.yaml
  checks/                 # 검토된 점검 스크립트 (승인 없이 실행 가능)
    linux/  solaris/  common/
  actions/                # 조치 정의 (auto: true 인 것만 자동)
  data/darkfish.db          # SQLite: 점검 이력, 상태 변화, 승인 대기, 감사 로그
  data/vault.enc          # 비밀번호 금고 (마스터 비밀번호로 암호화, 다른 PC로 전달 가능)
  data/known_hosts        # 서버 SSH 호스트 키 (함께 전달 → 새 PC에서 첫 접속 확인 없음)
  logs/audit.log          # 원격 실행 감사 로그 (추가만 함)
  darkfish/                 # Python 패키지: engine / web / cli
```

- **원본은 YAML 파일이다.** 인벤토리와 메모는 텍스트라서 사람과 AI가 같은 파일을 고친다. 웹에서 메모를 고치면 주석을 보존하며 YAML에 다시 쓴다(ruamel.yaml).
- **실행 결과는 SQLite에 쌓는다.** 이력은 30일 보관한다.
- **프로세스는 하나다.** `darkfish serve`가 웹 서버와 5분 주기 스케줄러를 같이 띄운다. 비밀번호를 복호화해 쓰는 것도 이 프로세스뿐이다(6장).
- **CLI는 serve의 손님이다.** CLI 명령은 127.0.0.1의 serve API를 호출하는 얇은 클라이언트라서 serve가 떠 있어야 동작한다. 덕분에 Claude Code는 비밀번호를 볼 일이 없고, 승인과 감사 로그도 한 곳에 모인다. 예외로 `darkfish validate`는 파일만 검사하므로 serve 없이 돈다.
- **5분 주기 점검은 읽기만 한다.** 서버를 바꾸는 일은 `act`/`run` 호출로만 일어난다.

## 6. 인벤토리 형식 (예시)

```yaml
# hosts.yaml
hosts:
  - name: was01
    ip: 10.1.2.11
    os: solaris10            # solaris10 | linux | windows
    ssh: {port: 22, credential: sol-ssh, legacy_algos: true}   # 계정명·비밀번호는 금고에
    group: 민원업무           # 화면 필터용
    memo: 민원포털 WAS 1호기

# services.yaml
services:
  - id: was01-portal
    host: was01
    type: tomcat             # tomcat|python|nginx|apache|iis|postgres|oracle|tibero
    home: /app/tomcat_portal # 톰캣은 CATALINA_BASE. 중복 판정 기준
    ports: [8080]
    health_url: http://127.0.0.1:8080/portal/health   # 선택, 해당 서버 안에서 호출
    log_files: [/app/tomcat_portal/logs/catalina.out] # 선택, 진단 때 에러 패턴 검색
    purpose: 민원포털 업무 WAS
    connects_to: [db01-tibero]
  - id: db01-tibero
    host: db01
    type: tibero
    ports: [8629]
    db: {sid: TIBERO, credential: tibero-ro, env: {TB_HOME: /tibero/tibero6, TB_SID: TIBERO}}
    purpose: 민원 DB

# devices.yaml
devices:
  - id: waf-ext
    type: waf
    address: 203.0.113.10:443
    connects_to: [l4-minwon]
  - id: l4-minwon
    type: l4
    vip: 10.1.0.10:443
    members: [web01-nginx, web02-nginx]

# domains.yaml
domains:
  - name: minwon.example.go.kr
    expect_ip: [203.0.113.10]
    url_path: /
    entry: waf-ext           # 여기서부터 connects_to/members를 따라 진단
```

**자격 증명은 앱 자체 금고에 보관한다. 마스터 비밀번호 하나로 잠그고, 금고 파일째 다른 사람에게 넘길 수 있다.** KeePass 같은 외부 프로그램과는 연동하지 않는다.

- **인벤토리에는 이름만 적는다.** SSH·sudo·DB의 계정명과 비밀번호, SSH 키는 인벤토리에 넣지 않고 자격 증명 **이름**만 적는다(`credential: tibero-ro`). 호스트 공통 기본값은 `hosts.yaml` 맨 위 `defaults:`에 둔다. 서버 여러 대가 같은 계정을 쓰면 이름 하나를 같이 참조한다.
- **금고 파일은 `data/vault.enc` 하나다.** 항목 하나는 이름 → {계정명, 비밀번호, SSH 키 내용과 키 암호, 메모}이다. 키는 경로가 아니라 내용을 넣는다. 그래야 전달할 때 같이 간다.
- **암호화 방식**
  - 마스터 비밀번호에서 scrypt(Python 표준 `hashlib`)로 키를 만든다.
  - 금고 전체를 AES-256-GCM으로 암호화한다.
  - AES는 표준 라이브러리에 없어서 `cryptography` 라이브러리를 exe에 포함한다. 받는 사람이 설치할 것은 없다.
  - 직접 만든 암호화는 쓰지 않는다.
- **잠금과 해제**
  - serve는 잠긴 상태로 시작한다. 웹 첫 화면에서 마스터 비밀번호를 넣어야 풀리고, 풀리기 전에는 원격 점검이 돌지 않는다.
  - 해제는 웹 화면에서만 한다. CLI에는 해제 명령을 두지 않는다. AI가 마스터 비밀번호를 다룰 일을 만들지 않기 위해서다.
  - "이 PC에서 기억하기" 체크박스(기본 꺼짐)를 켜면 해제 키를 Windows DPAPI로 감싸 `data/local.key`에 저장한다. 그러면 재부팅 후 serve를 켜도 자동으로 풀린다. 이 파일은 그 PC의 그 Windows 계정에서만 풀리므로, 다른 PC로 복사돼도 쓸모없다.
- **다른 사람에게 전달하는 절차**
  1. 프로그램 폴더(exe, `inventory/`, `checks/`, `actions/`, `data/vault.enc`, `data/known_hosts`)를 넘긴다. `data/local.key`는 빼고 넘긴다.
  2. 마스터 비밀번호는 다른 경로로 알려 준다. 예를 들어 파일은 메일로, 비밀번호는 구두로 전한다.
  3. 받는 사람은 첫 실행 때 그 비밀번호로 금고를 연다. 이어서 "마스터 비밀번호 변경"으로 자기만 아는 비밀번호로 바꾼다(금고 재암호화). 이후 그 사람은 비밀번호 1개만 기억하면 된다.
- **입력과 변경**
  - 웹 "자격 증명" 화면에서 한다. 쓰기 전용이라 저장된 값은 다시 보여 주지 않고 "설정됨"과 변경 시각만 표시한다.
  - 처음 한 번은 `darkfish secret import <csv>`로 일괄 입력할 수 있다. 가져온 뒤 원본 CSV를 지우라고 안내한다.
- **분실:** 마스터 비밀번호를 잊으면 금고는 복구할 수 없다. 비밀번호를 다시 입력해야 한다.
- **노출 금지:** 복호화한 값은 serve 프로세스 메모리 안에서 SSH·sudo·DB 입력에만 쓴다. 디스크, 로그, API 응답, CLI 출력, 화면에는 절대 나오지 않는다. `CLAUDE.md`에 "vault.enc와 local.key를 읽거나 풀지 말 것"을 적는다.
- **한계:** "기억하기"를 켜 둔 PC에서는 같은 Windows 계정으로 도는 프로그램이 기술적으로 금고를 풀 수 있다. 실수 방지 수준의 보호다.
- 인벤토리 값(경로, 이름, 패턴)은 스크립트에 끼워 넣기 전에 허용 문자 검사와 셸 인용을 거친다(`darkfish validate`도 같은 검사).

**서버 IP는 여러 개일 수 있다.** 관리용(SSH) IP와 서비스용 IP가 다른 서버를 위해, 가벼운 점검 때 각 서버의 모든 NIC IP를 수집한다(`ip -o addr` / `ifconfig -a`). ESTABLISHED 매칭은 이 전체 IP로 한다. `hosts.yaml`의 `ip`는 SSH 접속용이다.

## 7. 원격 실행 방식

- SSH 라이브러리는 paramiko를 쓴다. 호스트별로 구형 알고리즘을 켤 수 있어야 한다(`legacy_algos`). Solaris 10은 diffie-hellman-group1/14-sha1, ssh-rsa, aes-cbc가 필요할 수 있다.
- 호스트 키는 Windows 사용자 폴더가 아니라 앱 폴더의 `data/known_hosts`에 저장한다. 그래야 프로그램을 전달했을 때 새 PC에서도 서버마다 첫 접속 확인을 하지 않는다. 저장된 키가 바뀐 서버는 접속하지 않고 "호스트 키 변경"으로 표시한다. 웹에서 사람이 확인한 뒤 갱신한다.
- 스크립트는 stdin으로 보낸다. 대상 서버에 파일을 쓰지 않는다.
  - Linux: `sh -s`
  - Solaris: `/usr/xpg4/bin/sh -s`. 기본 `/bin/sh`는 Bourne 셸이라 `$(...)`조차 없다
- 동시 30대. 접속 타임아웃 5초, 명령 타임아웃 30초. 한 서버의 실패나 지연은 그 서버만 "점검 실패"로 표시하고 나머지는 계속 진행한다.
- 출력 형식: 스크립트는 한 줄에 레코드 하나를 `종류<TAB>필드1<TAB>필드2...`로 찍는다. 구형 서버에 jq나 Python이 없을 수 있어서 JSON은 PC 쪽 엔진이 만든다.
- **스크립트는 기본적으로 일반 권한으로 돈다.** 머리에 `# needs: sudo`가 있는 스크립트만 `sudo -k -S -p '' <셸> -s`로 감싸 실행한다.
  - stdin 첫 줄로 비밀번호를 넘기고, 그다음에 스크립트 본문이 이어진다.
  - `-k`는 필수다. 캐시된 sudo 인증이 있으면 sudo가 비밀번호를 읽지 않고, 그러면 비밀번호 줄이 셸 명령으로 실행돼 버린다. `-k`가 이를 막는다.
  - 비밀번호를 명령줄 인자에 넣지 않는다.
  - sudoers에 `requiretty`가 걸린 서버가 있으면 PTY를 요청해야 한다. 이 경우 에코된 비밀번호가 출력에 섞이지 않게 걸러 낸다.
- Windows 호스트는 1차에서 원격 실행이 없다. 실행기를 `run(host, script) -> text` 형태로 감싸 두고, 나중에 OpenSSH(PowerShell)나 WinRM 어댑터를 끼울 자리를 남긴다.

**OS별 명령 차이 (빌더가 반드시 반영할 것)**

| 항목 | RHEL 7+ | Solaris 10 |
|---|---|---|
| 전체 명령줄 | `ps -eo pid,ppid,user,etime,stat,args` | `ps -ef`는 80자에서 잘림 → `/usr/ucb/ps -auxww` 또는 `pargs <pid>` |
| LISTEN 포트 | `ss -ltn` | `netstat -an -f inet -P tcp` |
| 포트↔프로세스 매핑 | `sudo ss -ltnp` | lsof가 있으면 `sudo lsof`. **`pfiles`는 대상 프로세스를 잠깐 멈추므로 자동 점검에서는 쓰지 않는다.** `discover`에서 사람이 명시할 때만 쓴다 |
| 연결 목록 | `ss -tn state established` | `netstat -an -f inet -P tcp` (ESTABLISHED 필터) |
| 좀비 | `ps -eo stat` 값에 Z 포함 | `ps -eo s` 값이 Z |
| TCP 접속 시험 | `timeout 3 bash -c '</dev/tcp/H/P'` | `timeout` 명령 없음 → perl `IO::Socket::INET`(Timeout 3) |
| 셸 | bash/sh | `/usr/xpg4/bin/sh` 사용 |

## 8. 점검 항목과 판정

### 가벼운 점검 (5분마다 자동, `darkfish status`)
| 점검 | 판정 |
|---|---|
| SSH 접속 | 실패하면 서버 장애. 타임아웃과 인증 실패를 구분해 표시 |
| 서비스 프로세스 | 서비스 종류별 판별 규칙으로 찾는다. 0개면 장애 |
| 톰캣 중복 | `-Dcatalina.base=<home>`인 java 프로세스가 2개 이상이면 경고. 포트를 쥔 쪽과 안 쥔 쪽, 시작 시각, PPID를 함께 표시 |
| LISTEN 포트 | 선언한 포트 중 하나라도 LISTEN이 아니면 장애 |
| 좀비 | Z 상태 프로세스가 있으면 경고. 부모 PID와 부모 명령을 표시 |
| 헬스 URL | 있으면 해당 서버 안에서 호출(curl 또는 wget). 2xx/3xx가 아니면 장애 |
| Windows/IIS | PC에서 포트 TCP 접속, HTTP 상태, TLS 인증서 만료일 확인. 30일 이내 만료면 경고 |

상태가 바뀌면(정상→장애, 장애→정상) 이벤트 테이블에 시각을 남긴다. 이걸로 "언제부터 죽었나"를 알 수 있다.

**서비스 종류별 프로세스 판별 규칙 (초기값, 빌더가 다듬음)**

| 종류 | 판별 기준 |
|---|---|
| tomcat | java + `catalina.base=<home>` |
| nginx | `nginx: master` |
| apache | `httpd` 또는 `apache2`, 부모가 root인 것 |
| postgres | `postgres -D` 또는 `postmaster` |
| oracle | `ora_pmon_<SID>` + `tnslsnr` |
| tibero | `tbsvr` + 리스너 포트 |
| python | 인벤토리의 `match:` 패턴(gunicorn/uwsgi 등)으로 지정 |

### 무거운 점검 (버튼 또는 CLI)
1. **연결 점검** (`darkfish links`)
   - 실제 연결 관찰: 각 서버의 ESTABLISHED 목록을 서비스 포트와 맞춰 "누가 누구에게 붙어 있나" 그래프를 만든다.
   - 직접 접속 시험: 연결의 **출발지 서버에서** 목적지 포트로 TCP 접속을 시도한다. WEB 서버에서 WAS 포트로, WAS 서버에서 DB 포트로 하는 식이다.
     - 접속 거부(refused)면 "대상 서비스 미기동"으로 본다.
     - 타임아웃이면 "방화벽·네트워크 의심"으로 본다.
   - 설정 파일로 연결 제안: server.xml/context.xml의 JDBC URL, nginx `proxy_pass`/`upstream`, Apache `ProxyPass`와 workers.properties에서 목적지를 뽑는다. 인벤토리에 없는 연결은 추가하자고 제안한다(자동 반영은 하지 않음).
2. **DB 심층 점검**
   - DB 서버에 SSH로 들어가 그 서버의 클라이언트(`psql`/`sqlplus`/`tbsql`)를 읽기 전용 계정으로 실행한다.
   - 비대화형 SSH에서는 프로필이 로드되지 않는다. 그래서 인벤토리의 `env`(ORACLE_HOME, TB_HOME, LD_LIBRARY_PATH 등)를 스크립트가 직접 설정한다.
   - 확인 항목: 로그인 가능 여부, 클라이언트 IP별 세션 수, 락 대기 수.
   - 비밀번호는 stdin으로 넘긴다. `ps`에 보이면 안 된다.
   - DB 점검 계정을 발급받을 때 요청할 권한:
     - Oracle·Tibero: `V$SESSION`, `V$LOCK` 조회(또는 SELECT_CATALOG_ROLE)
     - PostgreSQL: `pg_monitor` 롤
     - 권한이 없으면 해당 항목은 건너뛰고 로그인 가능 여부만 본다.
   - PC에서 DB에 직접 붙지 않는 이유: 서버별 방화벽이 PC→DB 포트를 막을 수 있고, Windows에 Tibero 드라이버를 깔지 않으려고.
3. **도메인 진단** (아래 9장)

### 연결 지도의 선 색
| 상태 | 표시 | 의미 |
|---|---|---|
| 접속 시험 성공 + 관찰됨 | 초록 실선 | 정상 |
| 접속 시험 실패 | 빨강 실선 + 이유(거부/타임아웃) | 끊김 |
| 접속 시험 성공, 관찰 안 됨 | 회색 점선 | 유휴일 수 있음. **장애로 보지 않는다**(오탐 방지) |
| 관찰됐는데 인벤토리에 없음 | 파랑 점선 | 미등록 연결. 인벤토리 추가 제안 |

## 9. 도메인 진단 순서

`darkfish diagnose <도메인>`은 고정된 6단계가 아니다. 도메인의 `entry`부터 `connects_to`/`members` 그래프를 따라가며, 만나는 노드의 종류(WAF/L4/WEB/WAS/DB)에 맞는 점검을 실행한다. 경로가 WEB→L4→WAS여도 되고, WAF나 L4가 없는 내부 도메인이어도 된다.
- 경로상 모든 노드를 점검한다(전체 60초 이내). 출발점에서 가장 가까운 실패 노드를 "원인 후보"로 표시한다.
- 각 구간은 그 구간의 **출발지에서** 점검한다.
- 노드별 점검 내용은 아래 표와 같다.

| 단계 | 출발지 | 점검 | 실패 시 결론 |
|---|---|---|---|
| 1 DNS | PC | 조회 결과가 `expect_ip`와 같은가 | DNS 문제(응답 없음 / 다른 IP) |
| 2 WAF | PC | TCP, HTTPS 요청, 인증서 만료 | 403과 차단 페이지면 WAF 차단 의심. TCP 실패면 WAF·외부망 |
| 3 L4 | PC | VIP 요청 + 멤버 WEB을 직접 IP로 요청 | VIP 실패·멤버 정상이면 L4. 멤버도 실패면 다음 단계로 |
| 4 WEB | WEB 서버 | 서비스 기동(최신 결과), WEB→WAS 포트 TCP, WAS 헬스 URL | WEB 미기동 또는 WEB→WAS 구간 |
| 5 WAS | WAS 서버 | 프로세스·중복·포트, WAS→DB 포트 TCP, 로그 최근 500줄 에러 패턴 | WAS 문제 또는 WAS→DB 구간 |
| 6 DB | DB 서버 | 프로세스·리스너, 읽기 전용 로그인, 세션 수 | DB 문제 |

- 로그 에러 패턴(초기값): `Cannot get a connection`, `ORA-`, `TBR-`, `Connection refused`, `Too many connections`, `OutOfMemoryError`
- L4 멤버가 여러 대면 멤버별로 4~6단계를 반복하고, 어느 멤버만 죽었는지 보여 준다.
- SSH로 들어갈 수 없는 노드(1차의 IIS 등)는 외부 점검(포트, HTTP)만 하고, 그 노드에서 출발하는 구간은 "출발지 점검 불가"로 표시한다. 그런 다음 다음 노드 점검을 계속한다.
- 사내 DNS가 다른 IP를 주거나(Split-DNS) PC에서 외부 WAF 주소로 못 나가는 경우에 대비해, 도메인마다 두 가지를 선택적으로 둔다.
  - `dns_server`: 조회할 DNS 서버 지정
  - `probe_from`: 1~3단계 요청을 PC 대신 이 서버에서 SSH로 실행
- 결과에는 단계별 상태, 소요 시간, 근거(명령 출력 일부)를 넣는다.

## 10. 웹 대시보드

- 기술: Python 웹 서버(FastAPI 또는 Flask, 빌더 선택) + 정적 HTML/JS 한 장. 연결 지도는 Cytoscape.js. JS 라이브러리는 CDN을 쓰지 않고 함께 배포한다.
- 주소: `http://127.0.0.1:8700`. 외부에서는 열 수 없다.
- 화면은 30초마다 API를 다시 읽는다.

| 화면 | 내용 |
|---|---|
| 현황 | 상단 요약(정상/경고/장애 수, 마지막 점검 시각). 서버·서비스 표(그룹·상태 필터), 용도 메모 표시. 행을 누르면 상세(최근 이력, 상태 변화 시각, 메모 편집) |
| 연결 지도 | 8장의 색 규칙을 적용한 그래프. "연결 점검 실행" 버튼과 마지막 실행 시각. 그룹 필터 |
| 도메인 진단 | 도메인 선택 또는 입력 → 실행 → 단계 체인(✓/⚠/✕)과 원인 후보, 단계별 근거 펼치기 |
| 승인 대기 | Claude Code나 CLI가 요청한 실행 목록(스크립트 내용, 대상, 요청 시각). 승인/거절 버튼 |
| 잠금 해제 | serve 시작 시 첫 화면. 마스터 비밀번호 입력, "이 PC에서 기억하기" 체크박스. 처음 쓰는 금고면 마스터 비밀번호를 새로 정함 |
| 자격 증명 | 이름별 계정·비밀번호·키 입력과 변경(쓰기 전용), 각 이름을 참조하는 서버 수, 인벤토리가 참조하지만 값이 없는 이름 경고, "연결 시험" 버튼(몇 대에 접속해 성공/인증 실패/네트워크 실패 표시), 마스터 비밀번호 변경 |
| 실행 기록 | 감사 로그 조회 |

## 11. 원격 실행 통제 (AI 자동/승인)

| 실행하는 것 | 승인 |
|---|---|
| `checks/`의 스크립트 (검토 완료된 점검) | 필요 없음 |
| `actions/`에서 `auto: true`인 조치 | 필요 없음. 조치 전 조건 확인 필수 |
| 그 밖의 모든 스크립트(AI가 새로 짠 것 포함), `auto: false` 조치 | **웹 승인 대기 → 사람이 승인해야 실행** |

- `auto: true` 조치는 `darkfish act`나 웹 버튼으로 **호출됐을 때만** 승인 없이 돈다. 5분 주기 점검은 문제를 찾아도 조치하지 않고 화면에 "조치 가능" 표시만 한다.
- 승인 버튼은 **마스터 비밀번호 재입력**을 요구한다. 따로 PIN을 두지 않아 사람이 기억할 비밀번호는 하나뿐이다. Claude Code는 같은 PC에서 로컬 API를 부를 수 있으므로, 이 비밀번호가 있어야 AI가 스스로 승인하는 실수를 막을 수 있다. 이건 실수 방지 장치다. 같은 Windows 계정 안에서 완전한 격리는 아니다. `CLAUDE.md`에도 "승인 API를 부르지 말 것, actions/를 고치지 말 것"을 적는다.
- 승인은 프로그램 안에서 한다. AI 쪽 설정에 의존하지 않는다. `darkfish run <스크립트> --targets <대상>`은 바로 실행하지 않고 승인 대기 번호를 돌려준다. 사람이 웹에서 승인하면 실행되고, Claude Code는 `darkfish result <번호> --wait`로 결과를 받는다.
- 같은 내용(해시)의 스크립트는 한 번 승인하면 다시 묻지 않는다. 자주 쓰는 스크립트는 `checks/`로 옮겨 정식 점검으로 만든다.
- 조치 정의 예: 중복 톰캣 정리
  - 조건: 같은 catalina.base 프로세스가 2개 이상이고, 그중 정확히 1개가 선언 포트를 LISTEN 중
  - 동작: 포트를 쥐지 않은 프로세스에 TERM, 30초 뒤에도 살아 있으면 KILL
  - 조건이 맞지 않으면(예: 둘 다 포트 없음) 실행하지 않고 승인 대기로 돌린다
  - Solaris에 lsof가 없으면 "누가 포트를 쥐었나"를 확인할 수 없다. 이때는 자동 조치 대신 승인 대기로 돌린다
  - 같은 서비스에 조치가 동시에 두 번 돌지 않게 서비스 단위로 잠근다
- 모든 원격 실행은 누가(scheduler/web/cli), 무엇을(스크립트 해시와 이름), 어디에, 언제, 결과를 감사 로그에 남긴다.

## 12. 자산 목록 가져오기와 자동 탐색

- `darkfish import-excel <파일> --map <열매핑.yaml>`: 엑셀 열을 hosts 필드에 대응시켜 `inventory/imported.yaml` 초안을 만든다. 기존 인벤토리를 덮어쓰지 않는다.
- `darkfish discover [대상]`: 서버마다 LISTEN 포트와 그 포트를 쥔 프로세스 명령줄을 모은다. 8장의 판별 규칙으로 미들웨어 종류와 home을 추정해 `inventory/discovered.yaml`을 만든다.
- 차이 보고: 엑셀·인벤토리·탐색 결과를 비교해 "목록에만 있음 / 서버에만 있음 / 정보 다름"을 보여 준다. 반영 여부는 사람이나 AI가 YAML을 고쳐 결정한다.

## 13. CLI (사람과 Claude Code 공용)

| 명령 | 하는 일 |
|---|---|
| `darkfish serve` | 웹 + 5분 스케줄러 |
| `darkfish status [--group/--host/--failed]` | 가벼운 점검 실행 또는 최신 결과 |
| `darkfish links` | 연결 점검 |
| `darkfish diagnose <도메인>` | 도메인 진단 |
| `darkfish discover`, `darkfish import-excel` | 12장 |
| `darkfish run`, `darkfish result`, `darkfish act` | 11장 |
| `darkfish secret check` | 인벤토리가 참조하는 자격 증명 이름에 값이 다 있는지 확인(값은 출력하지 않음) |
| `darkfish secret import <csv>` | 자격 증명 일괄 입력(처음 한 번용) |
| `darkfish validate` | 인벤토리 형식·참조 오류 검사 |

- 모든 조회 명령은 `--json`을 지원한다. 스키마는 문서로 고정한다.
- 종료 코드: 0 정상, 1 경고, 2 장애, 3 실행 오류.

## 14. Claude Code 연동

- 프로젝트 루트의 `CLAUDE.md`에 아래를 적는다: 명령 목록과 JSON 예시, 인벤토리 형식, 점검 스크립트 템플릿(머리 주석 `# os:`, `# needs:`, 출력 레코드 형식), 규칙(자격 증명 파일 건드리지 않기, 새 스크립트는 `run`으로 승인받기).
- 기대 흐름:
  1. 사용자가 "민원포털 안 열려"라고 말한다.
  2. Claude Code가 `darkfish diagnose ... --json`을 실행한다.
  3. 필요하면 추가 점검 스크립트를 짜서 `darkfish run`으로 승인을 요청한다.
  4. 사람이 웹에서 승인하면 Claude Code가 결과를 해석한다.

## 15. 시험

- 파서 단위 시험: Solaris 10·RHEL의 `ps`/`netstat`/`ss` 실제 출력 샘플을 fixture로 저장하고 판정 결과를 검증한다. 개발 PC에서는 회사 서버에 붙을 수 없으므로 이게 주력이다.
- 판정 시험: 중복 톰캣, 좀비, 포트 미LISTEN, 유휴 커넥션(관찰 안 됨이지만 접속 성공) 사례별로 fixture를 만든다.
- 회사망 스모크 시험: Solaris 1대, RHEL 1대, DB 1대, 도메인 1개로 전 기능을 확인한 뒤 전체로 넓힌다.

## 16. 빌더에게 맡기는 것

- 웹 프레임워크(FastAPI/Flask), 스케줄러 구현, SQLite 스키마 세부
- 화면 디자인, 표 정렬과 필터 세부
- 점검 스크립트의 파싱 세부와 판별 규칙 보완
- perl/bash TCP 시험의 세부 구현, curl/wget이 없을 때의 대체 수단

## 17. 설계자가 정한 것 (사용자 확인 필요)

빌더 검토(Gemini)에서 나온 질문 중 사용자에게 묻지 않고 설계자가 정한 것들이다. 바꾸려면 해당 장을 고친다.

1. 자격 증명은 마스터 비밀번호 하나로 잠그는 앱 자체 금고(scrypt + AES-256-GCM)에 둔다. 금고 파일째 다른 사람에게 넘길 수 있고, 받는 사람은 마스터 비밀번호를 자기 것으로 바꾼다. "이 PC에서 기억하기"는 선택이다 (6장, 사용자 요청)
2. CLI는 serve API의 클라이언트다. serve가 꺼져 있으면 CLI도 동작하지 않는다 (5장)
3. 승인에는 마스터 비밀번호 재입력이 필요하다. 같은 PC의 AI가 스스로 승인하는 실수를 막기 위해서다. 별도 PIN은 없다 (11장)
4. Solaris에서 `pfiles`는 자동 점검에 쓰지 않는다. lsof가 없으면 중복 톰캣 정리는 승인 대기로 간다 (7장, 11장)
5. 도메인 진단은 그래프를 따라가며, 도메인별로 `dns_server`·`probe_from`을 선택적으로 둔다 (9장)
6. 서버의 모든 NIC IP를 수집해 연결 매칭에 쓴다 (6장)
7. DB 계정이 세션·락 조회 권한이 없으면 로그인 확인만 한다 (8장)
8. 배포는 PyInstaller 단일 exe와 데이터 폴더로 한다. 받는 사람은 Python이나 라이브러리를 설치하지 않는다 (6장)
9. SSH 호스트 키는 앱 폴더(`data/known_hosts`)에 두고 함께 전달한다 (7장)
