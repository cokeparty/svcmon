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

// 서비스 종류 → 계층(WEB·WAS·DB). 서버 묶음과 회사 서비스 표에 쓴다
export const WEB_TYPES = ['nginx', 'apache', 'iis'];
export const WAS_TYPES = ['tomcat', 'python'];
export const role = (type) => (WEB_TYPES.includes(type) ? 'web' : WAS_TYPES.includes(type) ? 'was' : DB_TYPES.includes(type) ? 'db' : 'other');
export const ROLE_TEXT = { web: 'WEB', was: 'WAS', db: 'DB', other: '기타' };

// 서버의 계층: 그 서버에 든 서비스 중 가장 깊은 것(DB > WAS > WEB)
export function hostRole(host, services) {
  const rs = services.filter((s) => s.host === host).map((s) => role(s.type));
  return ['db', 'was', 'web'].find((r) => rs.includes(r)) || 'other';
}

// 회사 서비스 표 형식으로 펼친 행: 도메인(서비스) 하나에 WAS×DB 조합마다 한 줄
export function bizRows(assets) {
  const svc = Object.fromEntries(assets.services.map((s) => [s.id, s]));
  const host = Object.fromEntries(assets.hosts.map((h) => [h.name, h]));
  const dev = Object.fromEntries(assets.devices.map((d) => [d.id, d]));
  const next = (id) => { const n = svc[id] || dev[id]; return n ? [...(n.connects_to || []), ...(n.members || [])] : []; };
  const ip = (s) => { const h = host[s.host]; return h ? h.service_ip || h.ip : ''; };
  const port = (s) => (s.ports || []).join('/');
  const engine = (s) => `${s.type}${s.version ? ` ${s.version}` : ''}`;
  const rows = [];
  assets.domains.forEach((d, i) => {
    let webs = [], web = '';
    if (dev[d.entry]) { // WAF → L4처럼 장비를 거쳐 처음 만나는 WEB
      const seen = new Set(), q = [d.entry];
      while (q.length) { const x = q.shift(); if (seen.has(x)) continue; seen.add(x); if (dev[x]) q.push(...next(x)); else if (svc[x] && role(svc[x].type) === 'web') webs.push(x); }
      web = webs.length ? '' : d.entry;
    }
    else if (svc[d.entry] && role(svc[d.entry].type) === 'web') webs = [d.entry];
    else if (svc[d.entry]) web = '(직접 노출)';
    if (webs.length) web = webs.map((x) => `${svc[x].host} (${ip(svc[x])}:${port(svc[x])})`).join(', ');
    let was = (d.was || []).filter((x) => svc[x]);
    if (!was.length && d.entry) { // 처리 WAS를 안 정했으면 진입점에서 닿는 WAS 전부
      const seen = new Set(), q = [d.entry];
      while (q.length) { const x = q.pop(); if (seen.has(x)) continue; seen.add(x); if (svc[x] && role(svc[x].type) === 'was') was.push(x); else q.push(...next(x)); }
    }
    const dbsOf = (w) => (svc[w].connects_to || []).filter((x) => svc[x] && role(svc[x].type) === 'db');
    const dbN = new Set(was.flatMap(dbsOf)).size;
    const base = { no: i + 1, name: d.name, title: d.title || '', env: d.env || '', wasN: was.length, dbN, webN: webs.length, web, webIds: webs, doc: d };
    if (!was.length) { rows.push({ ...base, key: d.name, wasHost: d.entry ? '' : '(연결 WAS 없음)' }); return; }
    for (const w of was) {
      const ws = svc[w];
      const wf = { wasId: w, wasHost: ws.host, wasIp: ip(ws), wasPort: port(ws), wasEngine: engine(ws) };
      const dbs = dbsOf(w);
      if (!dbs.length) rows.push({ ...base, ...wf, key: `${d.name}|${w}`, dbHost: '(DB 연결 없음)' });
      for (const b of dbs) {
        const s = svc[b];
        rows.push({ ...base, ...wf, key: `${d.name}|${w}|${b}`, dbId: b, dbHost: s.host, dbName: (s.db && (s.db.dbname || s.db.sid)) || '',
          dbIp: ip(s), dbPort: port(s) || (s.db && s.db.port) || '', dbEngine: engine(s) });
      }
    }
  });
  return rows;
}
