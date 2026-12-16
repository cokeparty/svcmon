import { useEffect, useState } from 'react';
import { api } from './api.js';

function Modal({ title, close, children }) {
  useEffect(() => { const f = (e) => e.key === 'Escape' && close(); document.addEventListener('keydown', f); return () => document.removeEventListener('keydown', f); }, [close]);
  return (
    <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.target === e.currentTarget && close()}>
      <div className="modal-box">
        <button type="button" className="close" aria-label="닫기" onClick={close}>×</button>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function Settings({ close }) {
  const [f, setF] = useState({ old: '', n1: '', n2: '' }), [msg, setMsg] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    if (f.n1 !== f.n2) { setMsg('새 비밀번호 두 개가 다릅니다.'); return; }
    try { await api('POST', '/api/master', { old: f.old, new: f.n1 }); setMsg('마스터 비밀번호를 바꿨습니다.'); setF({ old: '', n1: '', n2: '' }); }
    catch (x) { setMsg(x.message); }
  };
  const inp = (k, label) => <label>{label}<input type="password" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} required /></label>;
  return (
    <Modal title="마스터 비밀번호 바꾸기" close={close}>
      <form className="card-form" onSubmit={submit} autoComplete="off" style={{ maxWidth: 420, borderTop: 'none' }}>
        <p className="muted">금고를 넘겨받은 사람이 자기 비밀번호로 바꿀 때 씁니다. 저장된 서버 계정은 그대로 남습니다.</p>
        {inp('old', '지금 비밀번호')}{inp('n1', '새 비밀번호')}{inp('n2', '새 비밀번호 확인')}
        <button className="primary">바꾸기</button>
        <p className="note" role="status">{msg}</p>
      </form>
    </Modal>
  );
}

const WORDS = [
  ['SSH 접속', '접속됨', 'SSH로 들어가 점검 스크립트가 돌았다'],
  ['', '접속 안 됨', '네트워크·SSH 실패(사유 표시)'],
  ['', '계정 없음 / 인증 차단 / 호스트 키 변경', '점검하지 못한 이유. 인증 차단은 비밀번호가 틀려 계정 잠금을 막으려고 재시도를 멈춘 상태'],
  ['', '외부 확인', 'Windows라 바깥에서 포트·URL만 봤다'],
  ['서비스', '완전 정상', '프로세스·포트·헬스 URL을 모두 확인했다'],
  ['', '정상(기본 확인)', '프로세스·포트만 확인했다(헬스 URL이 등록되지 않음)'],
  ['', '경고', '동작은 하지만 징후가 있다(중복 톰캣, 인증서 만료 임박 등)'],
  ['', '장애', '프로세스 없음, 포트 안 열림, 헬스 URL 실패'],
  ['연결', '연결 확인', '출발 서버에서 목적지로 TCP 접속이 됐다'],
  ['', '끊김', '접속 실패. 대상 서버의 LISTEN·서버 방화벽을 조회해 이유를 붙인다'],
  ['', '사용 안 함', '접속은 되지만 지금 실제 연결이 없다'],
  ['', '미등록', '실제 연결이 보이지만 자산에 선언되지 않았다(발견 화면에서 추가)'],
  ['', '미확인', '출발지에서 시험하지 못했다(점검 전이거나 출발 서버 접속 불가)'],
  ['서버 종합', '완전 정상 / 정상(일부 미확인)', '셋 다 초록이고 서비스가 모두 완전 정상이면 완전 정상, 확인 못 한 항목이 있으면 정상(일부 미확인)'],
];

export function Help({ close }) {
  return (
    <Modal title="도움말" close={close}>
      <p>darkfish는 서버에 에이전트를 깔지 않고 SSH로 들어가 WEB·WAS·DB가 떠 있는지, 서로 연결되는지 봅니다. 화면의 단어는 아래 뜻으로만 씁니다.</p>
      <h3>상태 단어</h3>
      <table><thead><tr><th>대상</th><th>단어</th><th>뜻</th></tr></thead>
        <tbody>{WORDS.map(([a, b, c], i) => <tr key={i}><td style={{ fontWeight: 700, whiteSpace: 'nowrap' }}>{a}</td><td>{b}</td><td>{c}</td></tr>)}</tbody></table>
      <h3>화면</h3>
      <ul>
        <li>서버: 한 줄에 서버 하나입니다. 서버를 누르면 오른쪽에서 접속 계정을 넣고, 그 서버의 서비스(포트)를 보고 맨 아래 줄에서 바로 추가합니다. 표 맨 아래 줄에서 새 서버를 넣습니다.</li>
        <li>서비스: 회사 서비스 표와 같은 형식(서비스명, 도메인, 환경, WEB, WAS, DB)입니다. WAS·DB가 여러 대면 한 서비스가 여러 줄로 나옵니다.</li>
        <li>연결: 서비스에서 서비스로 가는 연결 목록입니다. 맨 아래 줄에서 넣고, 줄마다 지웁니다.</li>
        <li>연결 지도: 서버 상자 안에 서비스가 들어 있고 선이 연결입니다. 서버나 서비스를 누르면 이어진 것만 남고, 빈 곳을 누르면 전체로 돌아갑니다.</li>
        <li>표: 칼럼 머리를 누르면 정렬, ⇅ 단추를 누르면 엑셀처럼 값 목록이 나옵니다(검색칸은 입력한 글자로 시작하는 값만, 확인을 눌러야 적용). 경계를 끌면 폭 조절입니다.</li>
        <li>발견: 실제 서버에서 보이는데 등록되지 않은 서비스·연결입니다. 확인하고 추가하거나 무시합니다.</li>
        <li>OS·톰캣 경로가 비어 있으면 첫 점검 때 서버에서 알아내 채웁니다.</li>
      </ul>
      <h3>점검 종류</h3>
      <ul><li>5분마다 자동: 서버 접속, 프로세스, 포트, 헬스 URL</li>
        <li>버튼: 연결 점검, 도메인 진단, DB 점검, 서버 탐색, 버전 확인</li>
        <li>하루 한 번 자동: 버전 확인(OS·톰캣·자바·웹서버 버전을 읽기만 하고 서버는 바꾸지 않음)</li></ul>
      <h3>도메인 진단 읽는 법</h3>
      <p>DNS → WAF → L4 → WEB → WAS → DB 순서로 구간마다 그 구간의 출발 서버에서 점검합니다. 처음 끊긴 곳이 원인 후보입니다.
        "서버 방화벽 차단"이면 대상 서버의 firewalld·iptables에 포트가 없다는 뜻이고, "서버는 정상, 중간 네트워크 장비 의심"이면 네트워크 방화벽·ACL을 확인합니다.</p>
      <h3>AI로 자산 넣기</h3>
      <p>회사 자산 데이터를 <code>{'{"hosts": [...], "services": [...]}'}</code> 형식 JSON으로 바꿔 <code>darkfish assets import 파일.json</code>으로 넣습니다. 형식은 CLAUDE.md에 있습니다.</p>
    </Modal>
  );
}
