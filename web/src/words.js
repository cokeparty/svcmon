// 상태 단어: 도움말 표와 같은 말만 쓴다
const W = (text, cls) => ({ text, cls });
export const RANK = { fail: 3, warn: 2, idle: 1, ok: 0 };

const SSH = {
  ok: W('접속됨', 'ok'), warn: W('접속됨', 'ok'), fail: W('접속 안 됨', 'fail'), nocred: W('계정 없음', 'warn'),
  auth_blocked: W('인증 차단', 'fail'), hostkey_changed: W('호스트 키 변경', 'warn'), external: W('외부 확인', 'idle'),
};
export const sshWord = (h) => (h ? SSH[h.status] || W(h.status, 'idle') : W('미점검', 'idle'));

export function svcWord(v) {
  if (!v) return W('미점검', 'idle');
  if (v.status === 'ok') return (v.verified || []).includes('health') ? W('완전 정상', 'ok') : W('정상(기본 확인)', 'ok');
  return { warn: W('경고', 'warn'), fail: W('장애', 'fail') }[v.status] || W('미확인', 'idle');
}

export const EDGE = {
  ok: W('연결 확인', 'ok'), broken: W('끊김', 'fail'), idle: W('사용 안 함', 'idle'), undeclared: W('미등록', 'warn'), unknown: W('미확인', 'idle'),
};
export const edgeWord = (e) => EDGE[e.state] || W(e.state, 'idle');

const ERR = { ok: '성공', timeout: '타임아웃', auth: '인증 실패', refused: '접속 거부', nocred: '계정 없음', sudo: 'sudo 실패',
  auth_blocked: '인증 차단', hostkey_changed: '호스트 키 변경', error: '오류', network: '네트워크 오류', unknown_os: 'OS 판별 불가' };
export const errText = (e) => ERR[e] || e;

export const KIND_TEXT = { dns: 'DNS', waf: 'WAF', l4: 'L4', web: 'WEB', was: 'WAS', db: 'DB', other: '기타' };
export const DB_TYPES = ['postgres', 'oracle', 'tibero'];

// 서버 한 대의 신호 세 칸(SSH·서비스·연결)과 종합 단어
export function signals(host, status, map) {
  const h = status && status.hosts[host];
  const ssh = sshWord(h);
  const ids = map ? map.nodes.filter((n) => n.kind === 'service' && n.host === host).map((n) => n.id) : [];
  const svcs = ids.map((id) => status && status.services[id]);
  let svc;
  if (!svcs.length) svc = W('서비스 없음', 'idle');
  else if (svcs.some((v) => v && v.status === 'fail')) svc = W('장애', 'fail');
  else if (svcs.some((v) => v && v.status === 'warn')) svc = W('경고', 'warn');
  else if (svcs.some((v) => !v || v.status !== 'ok')) svc = W('미확인', 'idle');
  else svc = svcs.every((v) => (v.verified || []).includes('health')) ? W('완전 정상', 'ok') : W('정상(기본 확인)', 'ok');
  const set = new Set(ids);
  const es = map ? map.edges.filter((e) => set.has(e.src) || set.has(e.dst) || e.src === `host:${host}`) : [];
  let conn;
  if (!es.length) conn = W('연결 없음', 'idle');
  else if (es.some((e) => e.state === 'broken')) conn = W('끊김', 'fail');
  else if (es.some((e) => e.state === 'undeclared')) conn = W('미등록', 'warn');
  else if (es.some((e) => e.state === 'unknown')) conn = W('미확인', 'idle');
  else conn = W('연결 확인', 'ok');
  const all = [ssh.cls, svc.cls, conn.cls, h && h.status === 'warn' ? 'warn' : 'ok'];
  let overall;
  if (!h) overall = W('미점검', 'idle');
  else if (all.includes('fail')) overall = W('장애', 'fail');
  else if (all.includes('warn')) overall = W('경고', 'warn');
  else if (ssh.cls === 'ok' && ['완전 정상', '서비스 없음'].includes(svc.text) && ['연결 확인', '연결 없음'].includes(conn.text)) overall = W('완전 정상', 'ok');
  else overall = W('정상(일부 미확인)', 'ok');
  return { ssh, svc, conn, overall, ids, edges: es };
}
