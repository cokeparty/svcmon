'use strict';
// darkfish 대시보드. 모든 사용자 데이터는 esc()로 이스케이프해서 넣는다.

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString('ko-KR', { hour12: false }) : '';
const fmtShort = (ts) => { if (!ts) return ''; const d = new Date(ts * 1000), z = (n) => String(n).padStart(2, '0');
  return `${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}`; };
const ERR_TEXT = { ok: '성공', timeout: '타임아웃', auth: '인증 실패', refused: '접속 거부', nocred: '계정 없음', sudo: 'sudo 실패',
  auth_blocked: '인증 차단', hostkey_changed: '호스트 키 변경', error: '오류' };
const errText = (e) => ERR_TEXT[e] || e;
const RANK = { fail: 3, warn: 2, idle: 1, ok: 0 };
const worst = (arr) => arr.reduce((a, b) => (RANK[b] > RANK[a] ? b : a), 'ok');

class Locked extends Error {}

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Darkfish': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 423) { showLock(); throw new Locked(data.error); }
  if (!res.ok) { const e = new Error(data.error || `요청 실패 (${res.status})`); e.data = data; throw e; }
  return data;
}
const fail = (err) => { if (!(err instanceof Locked)) alert(err.message); };

// ---------- 상태 단어 (도움말 표와 같은 말을 쓴다) ----------
const W = (text, cls) => ({ text, cls });
const lamp = (cls, title) => `<i class="lamp ${cls}"${title ? ` title="${esc(title)}"` : ''}></i>`;
const st = (w, title) => `<span class="st ${w.cls}"${title ? ` title="${esc(title)}"` : ''}>${lamp(w.cls)}${esc(w.text)}</span>`;
const SSH_WORD = {
  ok: W('접속됨', 'ok'), warn: W('접속됨', 'ok'), fail: W('접속 안 됨', 'fail'), nocred: W('계정 없음', 'warn'),
  auth_blocked: W('인증 차단', 'fail'), hostkey_changed: W('호스트 키 변경', 'warn'), external: W('외부 확인', 'idle'),
};
function sshWord(h) { return h ? (SSH_WORD[h.status] || W(h.status, 'idle')) : W('미점검', 'idle'); }
function svcWord(v) {
  if (!v) return W('미점검', 'idle');
  if (v.status === 'ok') return (v.verified || []).includes('health') ? W('완전 정상', 'ok') : W('정상(기본 확인)', 'ok');
  return { warn: W('경고', 'warn'), fail: W('장애', 'fail') }[v.status] || W('미확인', 'idle');
}
const EDGE_WORD = { ok: W('연결 확인', 'ok'), broken: W('끊김', 'fail'), idle: W('사용 안 함', 'idle'), undeclared: W('미등록', 'warn'), unknown: W('미확인', 'idle') };
const edgeWord = (e) => EDGE_WORD[e.state] || W(e.state, 'idle');
const VERIFIED = [['process', '프로세스'], ['port', '포트'], ['health', '헬스 URL']];
const KIND_TEXT = { dns: 'DNS', waf: 'WAF', l4: 'L4', web: 'WEB', was: 'WAS', db: 'DB', other: '기타' };

// ---------- 데이터 ----------
const S = { status: null, map: null, assets: null };
const svcIdsOn = (host) => (S.map ? S.map.nodes.filter((n) => n.kind === 'service' && n.host === host).map((n) => n.id) : []);
function edgesOf(host) {
  const ids = new Set(svcIdsOn(host));
  return (S.map ? S.map.edges : []).filter((e) => ids.has(e.src) || ids.has(e.dst) || e.src === `host:${host}`);
}
// 서버 한 대의 신호 세 칸과 종합 단어
function signals(host) {
  const h = S.status && S.status.hosts[host];
  const ssh = sshWord(h);
  const svcs = svcIdsOn(host).map((id) => S.status && S.status.services[id]);
  let svc;
  if (!svcs.length) svc = W('서비스 없음', 'idle');
  else if (svcs.some((v) => v && v.status === 'fail')) svc = W('장애', 'fail');
  else if (svcs.some((v) => v && v.status === 'warn')) svc = W('경고', 'warn');
  else if (svcs.some((v) => !v || v.status !== 'ok')) svc = W('미확인', 'idle');
  else svc = svcs.every((v) => (v.verified || []).includes('health')) ? W('완전 정상', 'ok') : W('정상(기본 확인)', 'ok');
  const es = edgesOf(host);
  let conn;
  if (!es.length) conn = W('연결 없음', 'idle');
  else if (es.some((e) => e.state === 'broken')) conn = W('끊김', 'fail');
  else if (es.some((e) => e.state === 'undeclared')) conn = W('미등록', 'warn');
  else if (es.some((e) => e.state === 'unknown')) conn = W('미확인', 'idle');
  else conn = W('연결 확인', 'ok');
  const zombie = h && h.status === 'warn';
  const all = [ssh.cls, svc.cls, conn.cls, zombie ? 'warn' : 'ok'];
  let overall;
  if (!h) overall = W('미점검', 'idle');
  else if (all.includes('fail')) overall = W('장애', 'fail');
  else if (all.includes('warn')) overall = W('경고', 'warn');
  // 서비스·연결이 아예 없는 서버는 확인할 게 없으니 "미확인"으로 치지 않는다
  else if (ssh.cls === 'ok' && ['완전 정상', '서비스 없음'].includes(svc.text) && ['연결 확인', '연결 없음'].includes(conn.text)) overall = W('완전 정상', 'ok');
  else overall = W('정상(일부 미확인)', 'ok');
  return { ssh, svc, conn, overall };
}

// ---------- 잠금 ----------
let firstRun = false;
async function boot() {
  const st0 = await api('GET', '/api/state');
  $('#demo-badge').hidden = !st0.demo;
  showInvErrors(st0.inventory_errors || []);
  firstRun = st0.first_run;
  if (st0.locked) showLock(); else showShell();
}
function showInvErrors(errs) {
  $('#inv-errors').hidden = errs.length === 0;
  $('#inv-errors').textContent = errs.length ? `자산 오류 ${errs.length}건(고칠 때까지 점검이 멈춥니다): ${errs.slice(0, 3).join(' / ')}` : '';
}
function showLock() {
  $('#shell').hidden = true;
  $('#drawer').hidden = true;
  $('#lock').hidden = false;
  $('#lock-pw2-row').hidden = !firstRun;
  $('#lock-remember-row').hidden = firstRun;
  $('#lock-msg').textContent = firstRun
    ? '처음 실행입니다. 마스터 비밀번호를 정하세요. 이 비밀번호로 계정 금고를 엽니다. 잊으면 저장한 계정을 복구할 수 없습니다.'
    : '마스터 비밀번호로 잠금을 푸세요.';
  $('#lock-btn').textContent = firstRun ? '마스터 비밀번호 정하기' : '잠금 해제';
  $('#lock-pw').focus();
}
$('#lock-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const pw = $('#lock-pw').value;
  $('#lock-err').textContent = '';
  try {
    if (firstRun) {
      if (pw !== $('#lock-pw2').value) { $('#lock-err').textContent = '두 비밀번호가 다릅니다.'; return; }
      await api('POST', '/api/setup', { password: pw });
      firstRun = false;
    } else {
      await api('POST', '/api/unlock', { password: pw, remember: $('#lock-remember').checked });
    }
    $('#lock-pw').value = ''; $('#lock-pw2').value = '';
    showShell();
  } catch (err) { $('#lock-err').textContent = err.message; }
});
function showShell() {
  $('#lock').hidden = true;
  $('#shell').hidden = false;
  route();
  updateTop();
}

// ---------- 라우팅·자동 새로 고침 ----------
const VIEWS = {};
let current = 'status';
function route() {
  current = (location.hash.replace('#/', '') || 'status');
  if (!VIEWS[current]) current = 'status';
  $$('.view').forEach((v) => { v.hidden = v.id !== `view-${current}`; });
  $$('.tabs a').forEach((a) => a.classList.toggle('on', a.dataset.view === current));
  closeDrawer();
  refresh();
}
async function refresh(auto = false) {
  try { await VIEWS[current](auto); } catch (err) { if (!(err instanceof Locked)) console.error(err); }
}
window.addEventListener('hashchange', route);
// 승인 화면에 비밀번호를 입력 중이면 30초 새로고침이 지우지 않게 건너뛴다
const hasTypedPassword = () => $$('form.req input[type=password]').some((i) => i.value);
const typingInMain = () => { const a = document.activeElement; return a && a.closest('main, .drawer') && /INPUT|TEXTAREA|SELECT/.test(a.tagName); };
const AUTO = new Set(['status', 'links']); // 표·폼 화면은 사람이 고치는 중일 수 있어 자동으로 다시 그리지 않는다
setInterval(() => {
  if ($('#shell').hidden || !$('#help-modal').hidden || hasTypedPassword() || typingInMain()) return;
  updateTop();
  if (AUTO.has(current)) refresh(true);
}, 30000);

async function loadCore() {
  const [status, map, assets] = await Promise.all([api('GET', '/api/status'), api('GET', '/api/map'), api('GET', '/api/assets')]);
  Object.assign(S, { status, map, assets });
  showInvErrors(assets.errors || []);
  renderTop();
}
// 로고 물고기의 눈이 전체 상태 표시등이다(탭 아이콘도 같이 바뀐다)
function setEye(cls) {
  $('#fish-eye').setAttribute('class', `fish-eye ${cls}`);
  const color = cssVar(`--${cls}`) || '#5f747c';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="#0a1215"/>`
    + `<g transform="translate(-7.1 7.2) scale(0.354)"><polyline points="37,92 128,38 184,70 128,102 37,48" fill="none" stroke="#d6e3e8" stroke-width="14" stroke-linecap="square" stroke-linejoin="miter" stroke-miterlimit="6"/></g>`
    + `<circle cx="48" cy="29" r="4.5" fill="${color}"/></svg>`;
  $('#favicon').href = 'data:image/svg+xml,' + encodeURIComponent(svg);
}
function renderTop() {
  const s = S.status ? S.status.summary : null;
  if (s) setEye(s.fail ? 'fail' : s.warn ? 'warn' : s.ok ? 'ok' : 'idle');
  $('#top-sum').innerHTML = s ? [['fail', '장애', 'f'], ['warn', '경고', 'w'], ['ok', '정상', 'o']].map(([k, t0, c]) =>
    `<span class="${s[k] || k === 'ok' ? c : ''}" title="서버 ${esc(t0)} ${esc(s[k])}대">${lamp(s[k] || k === 'ok' ? k : 'idle')}<b>${esc(s[k])}</b>${esc(t0)}</span>`).join('') : '';
}
async function updateTop() {
  updatePendingCount();
  updateReviewCount();
  try { S.status = await api('GET', '/api/status'); renderTop(); } catch (err) { /* 잠금 등은 무시 */ }
}

// ---------- 현황 ----------
VIEWS.status = async () => {
  await loadCore();
  renderStatus();
  const name = $('#drawer').dataset.host;
  if (!$('#drawer').hidden && name) openHost(name, null, true); // 열린 서버 패널은 새 데이터로 유지
};
function hostList() { return (S.assets ? S.assets.hosts : []).map((h) => h.name).sort(); }
const assetHost = (n) => (S.assets ? S.assets.hosts.find((h) => h.name === n) : null) || {};

async function renderSetup() {
  const stt = await api('GET', '/api/state');
  const s = stt.setup;
  const steps = [
    [s.vault, '마스터 비밀번호 정하기'],
    [s.assets > 0, `자산 넣기 — 자산 화면에서 추가하거나, AI에게 <code>darkfish assets import 파일.json</code>으로 넣게 합니다(형식은 CLAUDE.md)`],
    [(s.credentials || 0) > 0, '계정 넣기 — 계정 화면에서 SSH·sudo 계정을 저장하고 자산의 "접속 계정"에 이름을 지정합니다'],
    [s.tested, '접속 시험 — 계정 화면에서 "연결 시험"을 누릅니다'],
  ];
  $('#setup-box').innerHTML = steps.every(([d]) => d) ? '' : `<div class="setup"><h3>시작 순서</h3><ol>${steps.map(([d, t]) =>
    `<li class="${d ? 'done' : ''}">${t}</li>`).join('')}</ol></div>`;
}

function renderStatus() {
  renderSetup().catch(() => {});
  const st0 = S.status;
  $('#status-ts').textContent = st0.ts ? `${fmtTime(st0.ts)} 점검, 5분마다 자동` : '';
  const groups = {};
  for (const n of hostList()) (groups[assetHost(n).group || '미분류'] ||= []).push(n);
  const sel = $('#f-group'), cur = sel.value;
  sel.innerHTML = '<option value="">전체</option>' + Object.keys(groups).sort().map((g) => `<option${g === cur ? ' selected' : ''}>${esc(g)}</option>`).join('');
  const fg = sel.value;

  // 지금 문제
  const probs = [];
  for (const n of hostList()) {
    if (fg && (assetHost(n).group || '미분류') !== fg) continue;
    const h = st0.hosts[n];
    if (h && !['ok', 'external'].includes(h.status)) {
      probs.push({ sev: ['fail', 'auth_blocked'].includes(h.status) ? 'fail' : 'warn', host: n, who: n, sub: h.ip,
        word: sshWord(h).cls === 'ok' ? W('좀비 프로세스', 'warn') : sshWord(h), what: (h.reasons || []).join(', ') });
    }
  }
  for (const [sid, v] of Object.entries(st0.services)) {
    if (!['warn', 'fail'].includes(v.status)) continue;
    if (fg && (assetHost(v.host).group || '미분류') !== fg) continue;
    probs.push({ sev: v.status, host: v.host, who: sid, sub: v.host, word: svcWord(v), what: (v.reasons || []).join(', ') });
  }
  for (const e of (S.map ? S.map.edges : [])) {
    if (e.state !== 'broken') continue;
    const node = S.map.nodes.find((x) => x.id === e.src);
    if (fg && node && node.group !== fg) continue;
    probs.push({ sev: 'fail', host: node && node.host, who: `${e.src} → ${e.dst}`, sub: '연결', word: edgeWord(e), what: e.reason });
  }
  probs.sort((a, b) => RANK[b.sev] - RANK[a.sev]);
  $('#problems').innerHTML = `<div class="problems"><h3>지금 문제 <span class="muted">${probs.length || ''}</span></h3>${
    probs.length ? probs.map((p, i) => `<div class="prob ${p.sev}" data-i="${i}" tabindex="0"><span class="bar"></span>
      <div class="who">${esc(p.who)}<small>${esc(p.sub)}</small></div><div class="what">${esc(p.what || '-')}</div><span class="pword">${esc(p.word.text)}</span></div>`).join('')
    : `<div class="${st0.ts ? 'all-ok' : 'empty'}">${st0.ts ? '장애·경고 없음' : '점검 결과가 없습니다. "지금 점검"을 누르세요.'}</div>`}</div>`;
  $$('#problems .prob').forEach((el) => {
    const p = probs[el.dataset.i];
    const open = () => p.host && openHost(p.host);
    el.addEventListener('click', open);
    el.addEventListener('keydown', (e) => { if (e.key === 'Enter') open(); });
  });

  // 서버 랙
  $('#racks').innerHTML = Object.keys(groups).sort().filter((g) => !fg || g === fg).map((g) => {
    const ns = groups[g];
    const bad = ns.filter((n) => ['fail', 'warn'].includes(signals(n).overall.cls)).length;
    return `<div class="rack"><div class="g">${esc(g)}<small>${ns.length}대${bad ? ` <span class="bad">문제 ${bad}</span>` : ''}</small></div><div class="tiles">${ns.map((n) => {
      const s = signals(n);
      return `<button class="tile ${s.overall.cls}" data-host="${esc(n)}" title="SSH ${esc(s.ssh.text)} / 서비스 ${esc(s.svc.text)} / 연결 ${esc(s.conn.text)}">
        <b>${esc(n)}</b><span class="signals">${lamp(s.ssh.cls)}${lamp(s.svc.text === '정상(기본 확인)' ? 'part' : s.svc.cls)}${lamp(s.conn.cls)}</span>
        <span class="ip">${esc(assetHost(n).ip)}</span><span class="word">${['fail', 'warn'].includes(s.overall.cls) ? esc(s.overall.text) : ''}</span></button>`;
    }).join('')}</div></div>`;
  }).join('') || '<div class="empty"><b>자산이 없습니다.</b> 자산 화면에서 서버를 추가하세요.</div>';
  $$('#racks .tile').forEach((t) => t.addEventListener('click', () => openHost(t.dataset.host)));
}
$('#f-group').addEventListener('change', () => S.status && renderStatus());
$('#status-run').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; b.textContent = '점검 중…';
  try { await api('POST', '/api/status/run', {}); await VIEWS.status(); }
  catch (err) { fail(err); }
  finally { b.disabled = false; b.textContent = '지금 점검'; }
});

// ---------- 서랍 ----------
function openDrawer(html, key = {}) {
  const d = $('#drawer');
  const keep = !d.hidden && d.dataset.host === (key.host || '') ? d.scrollTop : 0;
  $('#drawer-body').innerHTML = html;
  d.dataset.host = key.host || '';
  d.hidden = false;
  d.scrollTop = keep;
  setDrawerOpen(true);
}
function closeDrawer() { $('#drawer').hidden = true; $('#drawer').dataset.host = ''; setDrawerOpen(false); }
function setDrawerOpen(on) {  // 연결 지도는 서랍만큼 비켜서 가려지지 않게 한다
  if (document.body.classList.contains('drawer-open') === on) return;
  document.body.classList.toggle('drawer-open', on);
  if (typeof cy !== 'undefined' && cy && current === 'links') setTimeout(() => { cy.resize(); cy.fit(cy.elements().not('.dim'), 40); }, 0);
}
$('#drawer-close').addEventListener('click', closeDrawer);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeDrawer(); $('#help-modal').hidden = true; } });

async function eventsHtml(target) {
  const ev = (await api('GET', `/api/events?target=${encodeURIComponent(target)}&limit=20`)).events;
  if (!ev.length) return '<p class="muted">상태 변화 기록이 없습니다.</p>';
  const word = { ok: '정상', warn: '경고', fail: '장애', unknown: '미확인', nocred: '계정 없음', hostkey_changed: '호스트 키 변경', external: '외부 확인', auth_blocked: '인증 차단' };
  return '<ul>' + ev.reverse().map((x) => `<li>${esc(fmtTime(x.ts))} ${esc(word[x.old] || '처음')} → ${esc(word[x.new] || x.new)}</li>`).join('') + '</ul>';
}

function connHtml(e, host) {
  const ids = new Set(svcIdsOn(host));
  const out = ids.has(e.src) || e.src === `host:${host}`;
  const fw = e.fw && e.fw.check_cmd ? `<code class="fwcmd">${esc(e.fw.check_cmd)}</code>` : '';
  return `<div class="conn">${st(edgeWord(e))}<span>${out ? `${esc(e.src)} → <b>${esc(e.dst)}</b>` : `<b>${esc(e.src)}</b> → ${esc(e.dst)}`}</span>
    ${e.reason ? `<span class="r">${esc(e.reason)}</span>` : ''}${fw}</div>`;
}

async function openHost(name, focusSid = null, quiet = false) {
  if (!S.status || !S.map || !S.assets) await loadCore();
  const h = S.status.hosts[name];
  const a = assetHost(name);
  const s = signals(name);
  const facts = a.facts || {};
  const ct = a.cred_test;
  const svcs = svcIdsOn(name);
  const svcHtml = svcs.map((sid) => {
    const v = S.status.services[sid];
    const doc = (S.assets.services.find((x) => x.id === sid) || {});
    const ver = doc.version ? ` / ${doc.version}` : '';
    return `<div class="svc" id="svc-${esc(sid)}"${sid === focusSid ? ' style="border-color:var(--accent)"' : ''}>
      <header><b>${esc(sid)}</b>${st(svcWord(v))}</header>
      <div class="meta">${esc(doc.type)} / 포트 ${esc((doc.ports || []).join(', ') || '-')}${esc(ver)}${v && v.pids && v.pids.length ? ` / PID ${esc(v.pids.join(', '))}` : ''}</div>
      ${doc.purpose ? `<div>${esc(doc.purpose)}</div>` : ''}
      <div>${VERIFIED.map(([k, t]) => `<span class="chip${v && (v.verified || []).includes(k) ? ' on' : ''}" title="${v && (v.verified || []).includes(k) ? '확인함' : '확인하지 않음'}">${t}</span>`).join('')}</div>
      ${v && (v.reasons || []).length ? `<ul>${v.reasons.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
      <div class="btns">
        ${v && v.action ? `<button class="danger act" data-sid="${esc(sid)}" data-action="${esc(v.action)}">중복 톰캣 정리</button>` : ''}
        ${['postgres', 'oracle', 'tibero'].includes(doc.type) ? `<button class="ghost dbrun" data-sid="${esc(sid)}">DB 점검</button>` : ''}
        <button class="ghost edit" data-kind="services" data-key="${esc(sid)}">서비스 수정</button>
      </div><div class="note" id="out-${esc(sid)}" role="status"></div></div>`;
  }).join('') || '<p class="muted">등록된 서비스가 없습니다.</p>';
  const es = edgesOf(name);
  openDrawer(`<h3 class="title">${esc(name)}</h3>${st(s.overall)}
    <div class="signal-row"><div class="${s.ssh.cls}"><small>SSH 접속</small>${st(s.ssh)}</div><div class="${s.svc.cls}"><small>서비스</small>${st(s.svc)}</div><div class="${s.conn.cls}"><small>연결</small>${st(s.conn)}</div></div>
    ${h && h.status === 'hostkey_changed' ? '<p><button class="ghost" id="hk">바뀐 호스트 키 승인</button> <span class="muted">서버를 교체·재설치한 경우에만</span></p>' : ''}
    <div class="sect"><h4>서버</h4><dl class="kv">
      <dt>IP</dt><dd class="mono">${esc(a.ip)}${h && h.addrs && h.addrs.length > 1 ? ` (전체 ${esc(h.addrs.join(', '))})` : ''}</dd>
      <dt>OS</dt><dd>${esc(facts.os || a.os)}</dd><dt>업무</dt><dd>${esc(a.group || '-')}</dd>
      <dt>접속 계정</dt><dd>${esc(a.credential || '지정 안 됨')}${a.sudo_credential ? ` (sudo ${esc(a.sudo_credential)})` : ''}
        ${ct ? `<br><span class="muted">마지막 접속 시험 ${esc(fmtTime(ct.ts))}: ${esc(errText(ct.result))}</span>` : ''}</dd>
      <dt>점검</dt><dd>${h ? `${esc(fmtTime(h.ts))}${h.secs != null ? `, 응답 ${esc(h.secs)}초` : ''}` : '아직 안 함'}</dd>
      ${h && (h.reasons || []).length ? `<dt>사유</dt><dd>${h.reasons.map(esc).join('<br>')}</dd>` : ''}
    </dl><p style="margin:8px 0 0"><button class="ghost edit" data-kind="hosts" data-key="${esc(name)}">서버 정보 수정</button></p></div>
    <div class="sect"><h4>서비스</h4>${svcHtml}</div>
    <div class="sect"><h4>연결</h4>${es.length ? es.map((e) => connHtml(e, name)).join('') : '<p class="muted">선언된 연결이 없습니다.</p>'}</div>
    <div class="sect"><h4>메모</h4><form class="memo-form" id="memo-form"><input id="memo-in" maxlength="500" value="${esc(a.memo)}" aria-label="메모"><button>저장</button></form>
      <p class="note" id="memo-msg" role="status"></p></div>
    <div class="sect"><h4>상태 변화</h4>${await eventsHtml(name)}</div>`, { host: name });
  if (focusSid && !quiet) { const el = document.getElementById(`svc-${focusSid}`); if (el) el.scrollIntoView({ block: 'center' }); }
  bindHostDrawer(name);
}

function bindHostDrawer(name) {
  const hk = $('#hk');
  if (hk) hk.addEventListener('click', async () => {
    if (!confirm(`${name}의 바뀐 호스트 키를 신뢰할까요? 서버를 교체했거나 재설치한 경우에만 승인하세요.`)) return;
    try { await api('POST', '/api/hostkey/accept', { host: name }); hk.textContent = '승인됨'; hk.disabled = true; } catch (err) { fail(err); }
  });
  $('#memo-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await api('POST', '/api/assets', { hosts: [{ name, memo: $('#memo-in').value || null }] });
      assetHost(name).memo = $('#memo-in').value;
      $('#memo-msg').textContent = '저장했습니다.';
    } catch (err) { $('#memo-msg').textContent = err.message; }
  });
  $$('#drawer .edit').forEach((b) => b.addEventListener('click', () => openEditByKey(b.dataset.kind, b.dataset.key)));
  $$('#drawer .act').forEach((ab) => ab.addEventListener('click', async () => {
    const sid = ab.dataset.sid, out = $(`#out-${CSS.escape(sid)}`);
    if (!confirm(`${sid}의 중복 톰캣을 정리할까요? 포트를 쥐지 않은 쪽을 종료합니다.`)) return;
    ab.disabled = true;
    try {
      const r = await api('POST', '/api/act', { action: ab.dataset.action, service: sid });
      const how = { TERM: '정상 종료', KILL: '강제 종료', gone: '이미 없음', mismatch: '명령줄이 달라 건너뜀' };
      out.textContent = r.status === 'done'
        ? '처리 결과: ' + (r.detail.killed.map(([pid, hw]) => `PID ${pid} ${how[hw] || hw}`).join(', ') || '기록 없음')
        : r.status === 'pending' ? `승인 대기 #${r.detail.request_id}로 넘겼습니다: ${r.detail.reason}`
        : r.status === 'error' ? `조치 실패: ${r.detail.error || ''}` : `조치하지 않았습니다: ${r.detail}`;
      updatePendingCount();
    } catch (err) { out.textContent = err.message; }
    finally { ab.disabled = false; }
  }));
  $$('#drawer .dbrun').forEach((b) => b.addEventListener('click', async () => {
    const sid = b.dataset.sid, out = $(`#out-${CSS.escape(sid)}`);
    b.disabled = true; out.textContent = 'DB에 접속하는 중…';
    try {
      const r = await api('POST', '/api/db/run', { service: sid });
      out.textContent = r.login_ok
        ? `로그인 성공${r.sessions ? `, 세션 ${Object.values(r.sessions).reduce((x, y) => x + y, 0)}개 (${Object.entries(r.sessions).map(([k, n]) => `${k} ${n}`).join(', ')})` : ' (세션 조회 권한 없음)'}${r.lock_waits ? `, 락 대기 ${r.lock_waits}건` : ''}`
        : `실패: ${r.error}`;
    } catch (err) { out.textContent = err.message; }
    finally { b.disabled = false; }
  }));
}

// ---------- 자산 ----------
const OSES = ['linux', 'solaris10', 'windows'];
const SVC_TYPES = ['tomcat', 'python', 'nginx', 'apache', 'iis', 'postgres', 'oracle', 'tibero'];
const KEY = { hosts: 'name', services: 'id', devices: 'id', domains: 'name' };
// [필드, 이름, 입력 종류, 선택지/필수]
const FIELDS = {
  hosts: [['name', '이름', 'text', 'req'], ['ip', 'IP (SSH 접속용)', 'text', 'req'], ['os', 'OS', 'select', OSES], ['group', '업무', 'text'],
    ['credential', '접속 계정', 'cred'], ['sudo_credential', 'sudo 계정 (비우면 접속 계정)', 'cred'], ['port', 'SSH 포트 (기본 22)', 'int'],
    ['service_ip', '서비스 IP (SSH IP와 다를 때)', 'text'], ['legacy_algos', '옛 SSH 방식 허용 (Solaris 10)', 'bool'], ['memo', '메모', 'text']],
  services: [['id', '이름(id)', 'text', 'req'], ['host', '서버', 'host', 'req'], ['type', '종류', 'select', SVC_TYPES], ['ports', '포트 (쉼표로 구분)', 'ints'],
    ['home', '톰캣 경로 (CATALINA_BASE, 톰캣은 필수)', 'text'], ['health_url', '헬스 URL (있으면 "완전 정상"까지 확인)', 'text'], ['purpose', '용도', 'text'],
    ['connects_to', '연결 대상 id (쉼표)', 'list'], ['log_files', '로그 파일 (쉼표)', 'list'], ['config_files', '설정 파일 (쉼표)', 'list'],
    ['match', '프로세스 패턴 (python만)', 'text'], ['db.credential', 'DB 계정', 'cred'], ['db.sid', 'DB SID', 'text'], ['db.dbname', 'DB 이름', 'text'], ['db.port', 'DB 포트', 'int']],
  devices: [['id', '이름(id)', 'text', 'req'], ['type', '종류', 'select', ['l4', 'waf']], ['address', '주소 (host:port)', 'text'], ['vip', 'VIP (host:port)', 'text'],
    ['members', '멤버 서비스 id (쉼표)', 'list'], ['connects_to', '연결 대상 id (쉼표)', 'list']],
  domains: [['name', '도메인', 'text', 'req'], ['entry', '진입점 (첫 노드 id)', 'node', 'req'], ['was', '처리 WAS id (쉼표, 진단 범위를 좁힘)', 'list'],
    ['expect_ip', '기대 IP (쉼표)', 'list'], ['url_path', '확인할 경로', 'text'], ['dns_server', 'DNS 서버 IP', 'text'], ['probe_from', '점검 출발 서버 (내부 도메인일 때)', 'host']],
};
let akind = 'hosts';
let credNames = [];
const selected = new Set();

VIEWS.assets = async () => {
  S.assets = await api('GET', '/api/assets');
  try { credNames = (await api('GET', '/api/credentials')).items.map((i) => i.name); } catch (err) { credNames = []; }
  if (!S.map) S.map = await api('GET', '/api/map');
  showInvErrors(S.assets.errors || []);
  renderAssets();
};
$$('.subtabs button').forEach((b) => b.addEventListener('click', () => {
  akind = b.dataset.kind;
  $$('.subtabs button').forEach((x) => x.classList.toggle('on', x === b));
  selected.clear();
  renderAssets();
}));
$('#a-q').addEventListener('input', () => renderAssets());
$('#a-group').addEventListener('change', () => renderAssets());

const list = (v) => (Array.isArray(v) ? v.join(', ') : v ?? '');
function renderAssets() {
  const A = S.assets;
  const gsel = $('#a-group'), gcur = gsel.value;
  const groups = [...new Set(A.hosts.map((h) => h.group || '미분류'))].sort();
  gsel.innerHTML = '<option value="">업무 전체</option>' + groups.map((g) => `<option${g === gcur ? ' selected' : ''}>${esc(g)}</option>`).join('');
  gsel.hidden = !['hosts', 'services'].includes(akind);
  const q = $('#a-q').value.trim().toLowerCase(), g = gsel.value;
  const hostGroup = Object.fromEntries(A.hosts.map((h) => [h.name, h.group || '미분류']));
  const match = (d) => !q || JSON.stringify(d).toLowerCase().includes(q);
  const inGroup = (d) => !g || (akind === 'hosts' ? (d.group || '미분류') === g : akind === 'services' ? hostGroup[d.host] === g : true);
  const rows = (A[akind] || []).filter((d) => match(d) && inGroup(d));
  const svcByHost = {};
  A.services.forEach((s) => (svcByHost[s.host] ||= []).push(s));
  const sw = (v) => (v ? st(svcWord(S.status && S.status.services[v.id] ? S.status.services[v.id] : { status: v.status })) : '');
  const COLS = {
    hosts: [['', (d) => `<input type="checkbox" class="sel" data-key="${esc(d.name)}"${selected.has(d.name) ? ' checked' : ''} aria-label="${esc(d.name)} 선택">`, 'chk'],
      ['이름', (d) => `<b>${esc(d.name)}</b>`], ['IP', (d) => `<span class="mono">${esc(d.ip)}</span>`],
      ['OS·버전', (d) => `<span title="${esc((d.facts && d.facts.os) || d.os)}">${esc((d.facts && d.facts.os) || d.os)}</span>`, 'os'], ['업무', (d) => esc(d.group)],
      ['접속 계정', (d) => d.credential ? esc(d.credential) : '<span class="st warn">지정 안 됨</span>'],
      ['마지막 접속 시험', (d) => d.cred_test ? `${st(W(errText(d.cred_test.result), d.cred_test.result === 'ok' ? 'ok' : 'fail'))} <span class="muted">${esc(fmtShort(d.cred_test.ts))}</span>` : '<span class="muted">안 함</span>'],
      ['서비스', (d) => (svcByHost[d.name] || []).map((s) => `${esc(s.type)}:${esc((s.ports || []).join('/'))}${s.version ? ` <span class="muted">${esc(s.version)}</span>` : ''}`).join('<br>'), 'wrap tech'],
      ['SSH', (d) => st(sshWord(d.status ? { status: d.status } : null))], ['메모', (d) => esc(d.memo), 'wrap']],
    services: [['이름', (d) => `<b>${esc(d.id)}</b>`], ['서버', (d) => esc(d.host)], ['종류', (d) => esc(d.type)], ['포트', (d) => esc(list(d.ports))],
      ['버전', (d) => esc(d.version)], ['용도', (d) => esc(d.purpose), 'wrap'], ['연결 대상', (d) => esc(list(d.connects_to)), 'wrap'], ['상태', (d) => sw(d)]],
    devices: [['이름', (d) => `<b>${esc(d.id)}</b>`], ['종류', (d) => esc((d.type || '').toUpperCase())], ['주소', (d) => `<span class="mono">${esc(d.vip || d.address)}</span>`],
      ['멤버', (d) => esc(list(d.members)), 'wrap'], ['연결 대상', (d) => esc(list(d.connects_to)), 'wrap']],
    domains: [['도메인', (d) => `<b class="mono">${esc(d.name)}</b>`], ['진입점', (d) => esc(d.entry)], ['처리 WAS', (d) => d.was && d.was.length ? esc(list(d.was)) : '<span class="muted">지정 안 됨</span>'],
      ['기대 IP', (d) => `<span class="mono">${esc(list(d.expect_ip))}</span>`], ['경로', (d) => esc(d.url_path || '/')]],
  };
  const cols = COLS[akind];
  $('#a-table thead').innerHTML = `<tr>${cols.map(([t, , c]) => `<th class="${c || ''}">${c === 'chk' ? '<input type="checkbox" id="sel-all" aria-label="모두 선택">' : esc(t)}</th>`).join('')}</tr>`;
  const rowCls = (d) => (akind === 'hosts' ? d.overall : akind === 'services' ? d.status : '') || '';
  $('#a-table tbody').innerHTML = rows.map((d) => `<tr class="click ${['fail', 'warn'].includes(rowCls(d)) ? rowCls(d) : ''}" data-key="${esc(d[KEY[akind]])}">${cols.map(([, f, c]) => `<td class="${c || ''}">${f(d)}</td>`).join('')}</tr>`).join('')
    || `<tr><td colspan="${cols.length}" class="empty">${(A[akind] || []).length ? '조건에 맞는 항목이 없습니다.'
      : '<b>아직 없습니다.</b> "추가"를 누르거나, AI에게 <code>darkfish assets import</code>로 넣게 하세요(형식은 CLAUDE.md).'}</td></tr>`;
  $$('#a-table tbody tr.click').forEach((tr) => tr.addEventListener('click', (e) => {
    if (e.target.classList.contains('sel')) return;
    openEditByKey(akind, tr.dataset.key);
  }));
  $$('#a-table .sel').forEach((c) => c.addEventListener('change', () => { c.checked ? selected.add(c.dataset.key) : selected.delete(c.dataset.key); renderBulk(); }));
  const all = $('#sel-all');
  if (all) all.addEventListener('change', () => { rows.forEach((d) => (all.checked ? selected.add(d.name) : selected.delete(d.name))); renderAssets(); });
  renderBulk();
}
function renderBulk() {
  $('#bulk').hidden = akind !== 'hosts' || !selected.size;
  $('#bulk-n').textContent = `서버 ${selected.size}대 선택`;
  $('#bulk-cred').innerHTML = credNames.map((n) => `<option>${esc(n)}</option>`).join('') || '<option value="">(계정 화면에서 먼저 저장)</option>';
}
$('#bulk-apply').addEventListener('click', async () => {
  const c = $('#bulk-cred').value;
  if (!c) return;
  try {
    const r = await api('POST', '/api/assets', { hosts: [...selected].map((name) => ({ name, credential: c })) });
    $('#a-msg').textContent = `서버 ${r.updated}대의 접속 계정을 ${c}(으)로 바꿨습니다.`;
    selected.clear();
    VIEWS.assets();
  } catch (err) { $('#a-msg').textContent = err.message; }
});
$('#asset-add').addEventListener('click', () => openEdit(akind, null));
$('#facts-run').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; $('#a-msg').textContent = '서버마다 OS·미들웨어 버전을 묻고 있습니다…';
  try { const r = await api('POST', '/api/facts/run', {}); $('#a-msg').textContent = `서버 ${Object.keys(r.hosts).length}대의 정보를 모았습니다.`; VIEWS.assets(); }
  catch (err) { $('#a-msg').textContent = err.message; }
  finally { b.disabled = false; }
});

async function openEditByKey(kind, key) {
  if (!S.assets) S.assets = await api('GET', '/api/assets');
  const doc = (S.assets[kind] || []).find((d) => String(d[KEY[kind]]) === String(key));
  if (!credNames.length) { try { credNames = (await api('GET', '/api/credentials')).items.map((i) => i.name); } catch (err) { /* 잠금 */ } }
  openEdit(kind, doc || null);
}
const getPath = (d, p) => p.split('.').reduce((o, k) => (o ? o[k] : undefined), d);
function inputFor([f, label, type, opt], doc, editing = !!doc) {
  const v = doc ? getPath(doc, f) : undefined;
  const id = `e-${f.replace('.', '-')}`;
  const ro = editing && f === KEY[editKind] ? ' readonly title="이름은 바꿀 수 없습니다(다른 자산이 이 이름을 참조함). 지우고 새로 추가하세요."' : '';
  const req = opt === 'req' ? ' required' : '';
  if (type === 'bool') return `<label class="check"><input type="checkbox" id="${id}"${v ? ' checked' : ''}> ${esc(label)}</label>`;
  if (type === 'select') return `<label>${esc(label)}<select id="${id}">${opt.map((o) => `<option${o === v ? ' selected' : ''}>${esc(o)}</option>`).join('')}</select></label>`;
  let dl = '';
  if (type === 'cred') dl = credNames;
  if (type === 'host') dl = S.assets.hosts.map((h) => h.name);
  if (type === 'node') dl = [...S.assets.services.map((s) => s.id), ...S.assets.devices.map((d) => d.id)];
  const listAttr = dl ? ` list="dl-${id}"` : '';
  const dlHtml = dl ? `<datalist id="dl-${id}">${dl.map((o) => `<option value="${esc(o)}">`).join('')}</datalist>` : '';
  return `<label>${esc(label)}<input id="${id}" value="${esc(Array.isArray(v) ? v.join(', ') : v ?? '')}"${listAttr}${req}${ro} autocomplete="off">${dlHtml}</label>`;
}
let editKind = 'hosts';
function openEdit(kind, doc, prefill = null) {  // prefill: 발견 화면에서 새 항목을 미리 채울 때
  editKind = kind;
  const name = { hosts: '서버', services: '서비스', devices: '장비', domains: '도메인' }[kind];
  openDrawer(`<h3 class="title">${doc ? `${esc(doc[KEY[kind]])} 고치기` : `${name} 추가`}</h3>
    <p class="muted" style="margin:4px 0 0">빈 칸은 저장하면 지워집니다. 저장 전에 전체 자산과 맞는지 검사합니다.</p>
    <form class="edit-form sect" id="edit-form" autocomplete="off">${FIELDS[kind].map((f) => inputFor(f, doc || prefill, !!doc)).join('')}
      <div class="btns"><button class="primary">저장</button>${doc ? '<button type="button" class="danger" id="e-del">지우기</button>' : ''}</div>
      <div class="error" id="e-err" role="alert"></div></form>`);
  $('#edit-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const item = {};
    const db = { ...((doc && doc.db) || {}) };
    for (const [f, , type] of FIELDS[kind]) {
      const el = document.getElementById(`e-${f.replace('.', '-')}`);
      let v;
      if (type === 'bool') v = el.checked || null;
      else {
        const s = el.value.trim();
        if (!s) v = null;
        else if (type === 'int') v = Number(s);
        else if (type === 'ints') v = s.split(/[\s,]+/).filter(Boolean).map(Number);
        else if (type === 'list') v = s.split(/[\s,]+/).filter(Boolean);
        else v = s;
      }
      if (f.startsWith('db.')) { if (v === null) delete db[f.slice(3)]; else db[f.slice(3)] = v; } else item[f] = v;
    }
    if (kind === 'services') item.db = Object.keys(db).filter((k) => k !== 'env').length ? db : null;
    try {
      await api('POST', '/api/assets', { [kind]: [item] });
      closeDrawer();
      S.map = null;
      if (current === 'assets') VIEWS.assets(); else refresh();
    } catch (err) {
      $('#e-err').innerHTML = ((err.data && err.data.errors) || [err.message]).map(esc).join('<br>');
    }
  });
  const del = $('#e-del');
  if (del) del.addEventListener('click', async () => {
    if (!confirm(`${doc[KEY[kind]]}을(를) 자산에서 지울까요? 서버에는 아무것도 하지 않습니다.`)) return;
    try { await api('POST', '/api/assets', { [kind]: [{ [KEY[kind]]: doc[KEY[kind]], _delete: true }] }); closeDrawer(); VIEWS.assets(); }
    catch (err) { $('#e-err').innerHTML = ((err.data && err.data.errors) || [err.message]).map(esc).join('<br>'); }
  });
}

// ---------- 계정 ----------
VIEWS.credentials = async () => {
  const d = await api('GET', '/api/credentials');
  $('#cred-missing').innerHTML = d.missing_names.length
    ? `<div class="warnbox">자산이 쓰는데 금고에 없는 계정: ${d.missing_names.map(esc).join(', ')}. 아래에서 저장하세요.</div>` : '';
  $('#cred-table tbody').innerHTML = d.items.map((i) => {
    const used = [...i.hosts, ...i.services.map((s) => `${s}(DB)`)];
    return `<tr class="click" data-name="${esc(i.name)}"><td><b>${esc(i.name)}</b></td><td>${esc(i.user)}</td>
    <td>${i.has_password ? '저장됨' : '-'}</td><td>${i.has_key ? '저장됨' : '-'}</td>
    <td class="wrap" title="${esc(used.join(', '))}">${used.length ? `${used.length}곳: ${esc(used.slice(0, 6).join(', '))}${used.length > 6 ? ' …' : ''}` : '<span class="muted">안 씀</span>'}</td>
    <td>${esc(fmtShort(i.updated))}</td><td><button class="ghost ctest" data-name="${esc(i.name)}">연결 시험</button>
    <span class="ctest-out" data-for="${esc(i.name)}"></span></td></tr>`;
  }).join('') || '<tr><td colspan="7" class="empty"><b>저장된 계정이 없습니다.</b> 아래에서 추가하세요.</td></tr>';
  $$('#cred-table tr.click').forEach((tr) => tr.addEventListener('click', (e) => {
    if (e.target.closest('button')) return;
    const i = d.items.find((x) => x.name === tr.dataset.name);
    $('#c-name').value = i.name; $('#c-user').value = i.user; $('#c-pw').focus();
  }));
  $$('.ctest').forEach((b) => b.addEventListener('click', async () => {
    const out = $(`.ctest-out[data-for="${CSS.escape(b.dataset.name)}"]`);
    out.textContent = ' 시험 중…';
    try {
      const r = (await api('POST', '/api/credentials/test', { name: b.dataset.name })).results;
      const parts = Object.entries(r).map(([h, s]) => `${h} ${errText(s)}`);
      out.textContent = ' ' + (parts.join(', ') || '이 계정으로 접속하는 서버가 없습니다');
    } catch (err) { out.textContent = ' ' + err.message; }
  }));
};
$('#cred-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    await api('POST', '/api/credentials', { name: $('#c-name').value, user: $('#c-user').value, password: $('#c-pw').value,
      key_text: $('#c-key').value, key_pass: $('#c-keypass').value });
    $('#cred-msg').textContent = `${$('#c-name').value}을(를) 저장했습니다.`;
    ['#c-pw', '#c-key', '#c-keypass'].forEach((s) => { $(s).value = ''; });
    VIEWS.credentials();
  } catch (err) { $('#cred-msg').textContent = err.message; }
});
$('#csv-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    const r = await api('POST', '/api/credentials/import', { csv: $('#csv-text').value });
    $('#csv-text').value = '';
    $('#csv-msg').textContent = `계정 ${r.saved}개를 저장했습니다. 붙여 넣은 원본(메모장 등)은 지우세요.`;
    VIEWS.credentials();
  } catch (err) { $('#csv-msg').textContent = err.message; }
});
$('#master-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  if ($('#m-new').value !== $('#m-new2').value) { $('#master-msg').textContent = '새 비밀번호 두 개가 다릅니다.'; return; }
  try {
    await api('POST', '/api/master', { old: $('#m-old').value, new: $('#m-new').value });
    $('#master-msg').textContent = '마스터 비밀번호를 바꿨습니다.';
    e.target.reset();
  } catch (err) { $('#master-msg').textContent = err.message; }
});

// ---------- 연결 지도 ----------
const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
let cy = null;
let mapFp = '';
let focusId = null;
const TIER = { waf: 0, l4: 1, nginx: 2, apache: 2, iis: 2, host: 3, tomcat: 3, python: 3, postgres: 4, oracle: 4, tibero: 4 };
const MAX_ROWS = 22;

// 정상은 먹색·회색으로 두고, 색은 문제가 있을 때만 쓴다
function edgeColor(state) {
  return { ok: cssVar('--muted'), broken: cssVar('--fail'), idle: cssVar('--line'), undeclared: cssVar('--warn'), unknown: cssVar('--line') }[state] || cssVar('--line');
}
function nodeColors(status) {
  const m = { warn: ['--warn-bg', '--warn'], fail: ['--fail-bg', '--fail'] }[status] || ['--raised', '--line'];
  return { bg: cssVar(m[0]), line: cssVar(m[1]) };
}
function elementsOf(m) {
  const nodes = m.nodes.map((n) => ({ data: { id: n.id, kind: n.kind, group: n.group,
    label: n.kind === 'device' ? `${n.id}\n${(n.type || '').toUpperCase()} ${n.ip}` : `${n.id}\n${n.host} ${n.ip}`, ...nodeColors(n.status) } }));
  const edges = m.edges.map((e) => ({ data: { id: `${e.src}>${e.dst}`, source: e.src, target: e.dst, state: e.state, color: edgeColor(e.state),
    label: e.state === 'broken' ? '끊김' : '' } }));
  return [...nodes, ...edges];
}
function layoutPositions(m) {
  // 종류별 고정 열(WAF→L4→WEB→WAS→DB). 열이 길면 옆으로 접어 한 화면에 들어오게 한다
  const cols = {};
  const sorted = [...m.nodes].sort((a, b) => (a.group || '').localeCompare(b.group || '') || a.id.localeCompare(b.id));
  sorted.forEach((n) => { (cols[TIER[n.type] ?? 3] ||= []).push(n.id); });
  const pos = {};
  let x = 0;
  Object.keys(cols).map(Number).sort((a, b) => a - b).forEach((t) => {
    const ids = cols[t];
    const sub = Math.ceil(ids.length / MAX_ROWS);
    const rows = Math.ceil(ids.length / sub);
    ids.forEach((id, i) => { pos[id] = { x: x + Math.floor(i / rows) * 210, y: (i % rows - (rows - 1) / 2) * 66 }; });
    x += sub * 210 + 100;
  });
  return pos;
}
VIEWS.links = async (auto = false) => {
  const [m, lk] = await Promise.all([api('GET', '/api/map'), api('GET', '/api/links')]);
  S.map = m;
  const ts = m.edges.some((e) => e.state !== 'unknown') ? lk.ts : null;
  $('#links-ts').textContent = ts ? `마지막 연결 점검 ${fmtTime(ts)}` : '아직 연결 점검을 하지 않았습니다. 선은 자산에 선언된 연결이고, 상태는 점검 후에 나옵니다.';
  $('#links-legend').innerHTML = ['ok', 'broken', 'idle', 'undeclared', 'unknown'].map((s) =>
    `<span><svg width="28" height="8" aria-hidden="true"><line x1="0" y1="4" x2="28" y2="4" stroke="${esc(edgeColor(s))}" stroke-width="3" ${['idle', 'undeclared', 'unknown'].includes(s) ? 'stroke-dasharray="5 4"' : ''}/></svg>${esc(EDGE_WORD[s].text)}</span>`).join('')
    + '<span>모서리 깎인 칸: L4·WAF</span>';
  const groups = [...new Set(m.nodes.map((n) => n.group).filter(Boolean))].sort();
  const gsel = $('#m-group'), gcur = gsel.value;
  gsel.innerHTML = '<option value="">전체</option>' + groups.map((g) => `<option${g === gcur ? ' selected' : ''}>${esc(g)}</option>`).join('');
  $('#m-ids').innerHTML = m.nodes.map((n) => `<option value="${esc(n.id)}">`).join('');
  renderSuggest(lk.suggestions || []);
  if (!m.nodes.length) {
    if (cy) { cy.destroy(); cy = null; }
    $('#links-graph').innerHTML = '<div class="empty"><b>자산이 없습니다.</b> 자산 화면에서 서비스와 연결 대상을 넣으면 지도가 그려집니다.</div>';
    mapFp = '';
    return;
  }
  if (cy && m.fingerprint === mapFp) return; // 바뀐 게 없으면 다시 그리지 않는다(확대·초점 유지)
  const sameNodes = cy && cy.nodes().length === m.nodes.length && m.nodes.every((n) => cy.$id(n.id).length);
  mapFp = m.fingerprint;
  if (sameNodes) { // 상태만 바뀜: 색·선만 갈아 끼운다
    const els = elementsOf(m);
    cy.batch(() => {
      els.filter((e) => !e.data.source).forEach((e) => cy.$id(e.data.id).data(e.data));
      cy.edges().remove();
      cy.add(els.filter((e) => e.data.source));
    });
    applyView();
    return;
  }
  drawMap(m);
};
function drawMap(m) {
  if (cy) cy.destroy();
  $('#links-graph').innerHTML = '';
  const pos = layoutPositions(m);
  cy = cytoscape({
    container: $('#links-graph'), elements: elementsOf(m), wheelSensitivity: 0.25, minZoom: 0.08, maxZoom: 2.5,
    layout: { name: 'preset', positions: (n) => pos[n.id()], fit: true, padding: 30 },
    style: [
      { selector: 'node', style: { label: 'data(label)', 'font-size': 13, color: cssVar('--ink'), 'text-valign': 'center', 'text-halign': 'center',
        'text-wrap': 'wrap', 'background-color': 'data(bg)', 'border-color': 'data(line)', 'border-width': 1.5, shape: 'rectangle',
        width: 172, height: 44, 'font-family': cssVar('--tech') } },
      { selector: 'node[kind = "device"]', style: { shape: 'cut-rectangle', width: 178, height: 46, 'border-width': 2, 'border-color': cssVar('--ink') } },
      { selector: 'node[kind = "host"]', style: { 'border-style': 'dashed' } },
      { selector: 'node:selected', style: { 'border-width': 3, 'border-color': cssVar('--ink') } },
      { selector: 'edge', style: { width: 2, 'line-color': 'data(color)', 'target-arrow-color': 'data(color)', 'target-arrow-shape': 'triangle',
        'curve-style': 'bezier', label: 'data(label)', 'font-size': 10, color: cssVar('--fail'), 'text-background-color': cssVar('--surface'),
        'text-background-opacity': 1, 'text-background-padding': 2 } },
      { selector: 'edge[state = "broken"]', style: { width: 3.5 } },
      { selector: 'edge[state = "idle"], edge[state = "undeclared"], edge[state = "unknown"]', style: { 'line-style': 'dashed' } },
      { selector: '.dim', style: { display: 'none' } },
    ],
  });
  cy.on('tap', 'node', (ev) => {
    const n = S.map.nodes.find((x) => x.id === ev.target.id());
    if (!n) return;
    if (n.kind === 'device') openDevice(n); else openHost(n.host, n.kind === 'service' ? n.id : null);
  });
  // 노드를 두 번 누르면(dbltap) 그 노드의 위·아래 경로만 남긴다
  cy.on('dbltap', 'node', (ev) => { focusId = ev.target.id(); applyView(true); });
  cy.on('tap', 'edge', (ev) => {
    const e = S.map.edges.find((x) => `${x.src}>${x.dst}` === ev.target.id());
    if (e) openEdge(e);
  });
  applyView(true);
}
function applyView(fit = false) {
  if (!cy) return;
  const g = $('#m-group').value;
  cy.batch(() => {
    cy.elements().removeClass('dim');
    let keep = cy.collection();
    if (focusId && cy.$id(focusId).length) {
      const n = cy.$id(focusId);
      keep = n.union(n.predecessors()).union(n.successors());
    } else {
      focusId = null;
      if (g) {
        const ns = cy.nodes().filter((n) => n.data('group') === g);
        keep = ns.union(ns.predecessors()).union(ns.successors().filter((x) => x.isEdge() || x.data('group') === g || !x.data('group')));
      }
    }
    if (keep.length) cy.elements().not(keep).addClass('dim');
  });
  $('#m-all').hidden = !focusId && !g;
  $('#m-hint').textContent = focusId ? `${focusId}에 이어진 경로만 보고 있습니다.` : '노드를 누르면 정보가, 두 번 누르면 그 노드에 이어진 경로만 보입니다.';
  if (fit) cy.fit(cy.elements().not('.dim'), 40);
}
$('#m-group').addEventListener('change', () => { focusId = null; applyView(true); });
$('#m-all').addEventListener('click', () => { focusId = null; $('#m-group').value = ''; applyView(true); });
$('#m-q').addEventListener('change', () => {
  const id = $('#m-q').value.trim();
  if (!cy || !cy.$id(id).length) return;
  focusId = id;
  applyView(true);
  cy.$(':selected').unselect();
  cy.$id(id).select();
});
function openEdge(e) {
  openDrawer(`<h3 class="title">${esc(e.src)} → ${esc(e.dst)}</h3>${st(edgeWord(e))}
    <div class="sect"><dl class="kv"><dt>자산</dt><dd>${e.declared ? '선언된 연결' : '선언 안 됨(실제 연결만 보임)'}</dd>
      <dt>실제 연결</dt><dd>${e.observed ? '지금 연결이 보임' : '지금은 안 보임'}</dd>
      <dt>접속 시험</dt><dd>${esc({ ok: '성공', refused: '거부', timeout: '타임아웃', error: '오류', skipped: '하지 않음' }[e.probe] || e.probe)}</dd>
      <dt>판정</dt><dd>${esc(e.reason || '-')}</dd>
      ${e.fw && e.fw.check_cmd ? `<dt>확인 명령</dt><dd><code>${esc(e.fw.check_cmd)}</code></dd>` : ''}</dl>
      ${e.fw && e.fw.evidence && e.fw.evidence.length ? `<h4 style="margin-top:12px">규칙</h4><pre class="script">${esc(e.fw.evidence.join('\n'))}</pre>` : ''}</div>`);
}
function openDevice(n) {
  const es = S.map.edges.filter((e) => e.src === n.id || e.dst === n.id);
  openDrawer(`<h3 class="title">${esc(n.id)}</h3><span class="muted">${esc((n.type || '').toUpperCase())} ${esc(n.ip)}</span>
    <div class="sect"><h4>연결</h4>${es.map((e) => `<div class="conn">${st(edgeWord(e))}<span>${esc(e.src)} → ${esc(e.dst)}</span>${e.reason ? `<span class="r">${esc(e.reason)}</span>` : ''}</div>`).join('') || '<p class="muted">없음</p>'}</div>
    <p><button class="ghost" id="dev-edit">자산 고치기</button></p>`);
  $('#dev-edit').addEventListener('click', () => openEditByKey('devices', n.id));
}
function renderSuggest(sg) {
  $('#links-suggest').innerHTML = sg.length ? `<h3 style="margin:18px 0 8px">설정 파일에서 찾은, 자산에 없는 연결</h3>
    <div class="table-wrap"><table class="grid"><thead><tr><th>출발</th><th>목적지</th><th>근거 파일</th></tr></thead><tbody>${sg.map((s) =>
      `<tr><td>${esc(s.src)}</td><td>${esc(s.target)}${s.unknown ? ' <span class="muted">(자산에 없음)</span>' : ''}</td><td class="mono">${esc(s.from_file)}</td></tr>`).join('')}</tbody></table></div>
    <p class="muted">맞으면 자산 화면에서 해당 서비스의 "연결 대상"에 추가하세요.</p>` : '';
}
$('#links-run').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; b.textContent = '점검 중…';
  try { await api('POST', '/api/links/run', {}); await VIEWS.links(); }
  catch (err) { fail(err); }
  finally { b.disabled = false; b.textContent = '연결 점검 실행'; }
});

// ---------- 도메인 ----------
const MARK = { ok: '✓', warn: '!', fail: '✕', skip: '–' };
let domSel = null;
VIEWS.diagnose = async () => {
  const d = await api('GET', '/api/domains');
  $('#dom-list').innerHTML = d.domains.map((x) => {
    const w = x.last ? (x.last.status === 'fail' ? W('원인 있음', 'fail') : W('끊긴 곳 없음', 'ok')) : W('진단 안 함', 'idle');
    return `<li><button data-name="${esc(x.name)}"${x.name === domSel ? ' class="on"' : ''}><b>${esc(x.name)}</b>
      <small>처리 WAS ${x.was.length ? esc(x.was.join(', ')) : '지정 안 됨'}</small>
      <span>${st(w)} <small>${x.last ? esc(fmtTime(x.last.ts)) : ''}</small></span>
      ${x.last && x.last.cause_node ? `<small class="cause" title="${esc(x.last.cause_summary)}">원인 ${esc(x.last.cause_node)}</small>` : ''}</button></li>`;
  }).join('') || '<li class="empty"><b>도메인이 없습니다.</b> 자산 화면의 도메인 탭에서 추가하세요.</li>';
  $$('#dom-list button').forEach((b) => b.addEventListener('click', () => showDomain(b.dataset.name)));
  if (domSel && d.domains.some((x) => x.name === domSel)) showDomain(domSel, true);
};
async function showDomain(name, quiet = false) {
  domSel = name;
  $$('#dom-list button').forEach((b) => b.classList.toggle('on', b.dataset.name === name));
  const last = await api('GET', `/api/diagnose?domain=${encodeURIComponent(name)}`);
  $('#diag-out').innerHTML = `<div class="actions" style="margin-bottom:12px"><button id="diag-run" class="primary">진단 실행</button>
    <span class="muted">${last.result ? `지난 진단 ${esc(fmtTime(last.ts))}.` : '아직 진단하지 않았습니다.'} 진단은 최대 60초 걸립니다.</span></div><div id="diag-res"></div>`;
  if (last.result) renderDiag(last.result);
  $('#diag-run').addEventListener('click', () => runDiag(name));
  if (!quiet && !last.result) runDiag(name);
}
async function runDiag(name) {
  const b = $('#diag-run');
  b.disabled = true; b.textContent = '진단 중…';
  $('#diag-res').innerHTML = '<p class="muted">구간마다 점검하고 있습니다.</p>';
  try { renderDiag(await api('POST', '/api/diagnose', { domain: name })); VIEWS.diagnose(); }
  catch (err) { if (!(err instanceof Locked)) $('#diag-res').innerHTML = `<p class="error">${esc(err.message)}</p>`; }
  finally { b.disabled = false; b.textContent = '진단 실행'; }
}
function renderDiag(r) {
  const cause = r.cause ? r.cause.node : null;
  $('#diag-res').innerHTML = `
    <div class="verdict ${r.cause ? 'fail' : 'ok'}">${r.cause
      ? `<b>원인 후보: ${esc(r.cause.node)} (${esc(KIND_TEXT[r.cause.kind] || r.cause.kind)})</b><p>${esc(r.cause.summary)}</p>`
      : '<b>끊긴 구간을 찾지 못했습니다.</b>'}<p class="muted">${esc(r.secs)}초${r.scoped ? ', 처리 WAS 경로만 점검' : ', 처리 WAS가 지정되지 않아 연결된 전체를 점검(자산의 도메인 탭에서 지정하면 범위가 좁아짐)'}</p></div>
    <ol class="chain">${r.steps.map((s) => `
      <li class="${esc(s.status)}${s.node === cause ? ' cause' : ''}">
        <details${s.status !== 'ok' ? ' open' : ''}><summary><span class="mark" aria-label="${esc(s.status)}">${MARK[s.status] || '?'}</span>
          <span class="k">${esc(KIND_TEXT[s.kind] || s.kind)}</span> <b>${esc(s.node)}</b> <span class="muted">${esc(s.summary)}</span></summary>
          ${s.evidence.length ? `<ul>${s.evidence.map((x) => x.startsWith('확인 명령: ') ? `<li>확인 명령: <code class="fwcmd">${esc(x.slice(7))}</code></li>` : `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</details></li>`).join('')}</ol>`;
}

// ---------- 발견: 실제와 자산이 다른 곳 ----------
async function updateReviewCount() {
  try {
    const n = (await api('GET', '/api/review')).count;
    $('#review-count').hidden = !n;
    $('#review-count').textContent = n;
  } catch (err) { /* 잠금 등은 무시 */ }
}
VIEWS.review = async () => {
  const [r, a] = await Promise.all([api('GET', '/api/review'), api('GET', '/api/assets')]);
  S.assets = a;
  $('#review-count').hidden = !r.count;
  $('#review-count').textContent = r.count;
  const svcRows = r.services.map((s, i) => `<tr><td><b>${esc(s.host)}</b></td><td>${esc(s.type)}</td><td class="mono">${esc(s.home || '-')}</td>
    <td class="mono">${esc((s.ports || []).join(', ') || '-')}</td><td class="muted">${esc(fmtShort(s.ts))}</td>
    <td class="acts"><button class="primary rv-add" data-i="${i}">자산에 추가</button><button class="ghost rv-ign" data-key="${esc(s.key)}">무시</button></td></tr>`).join('');
  const connRows = r.connections.map((c, i) => `<tr><td><b>${esc(c.src.replace('host:', ''))}</b>${c.src.startsWith('host:') ? ' <span class="muted">(서버)</span>' : ''}</td>
    <td>→ <b>${esc(c.dst)}</b></td><td class="wrap">${esc(c.why)}</td>
    <td>${c.candidates.length > 1 ? `<select class="rv-src" data-i="${i}" aria-label="출발 서비스">${c.candidates.map((x) => `<option>${esc(x)}</option>`).join('')}</select>` : esc(c.candidates[0])}</td>
    <td class="acts"><button class="primary rv-conn" data-i="${i}">연결 추가</button><button class="ghost rv-ign" data-key="${esc(c.key)}">무시</button></td></tr>`).join('');
  $('#review-body').innerHTML = `
    <section class="rv"><h3>자산에 없는 서비스 <span class="n">${r.services.length || ''}</span></h3>
      <p class="sub">서버 탐색으로 찾은, 실제로 떠 있지만 자산에 없는 미들웨어입니다. 추가하면 5분 점검과 지도에 들어갑니다.</p>
      ${svcRows ? `<div class="table-wrap"><table class="grid"><thead><tr><th>서버</th><th>종류</th><th>경로</th><th>포트</th><th>찾은 시각</th><th></th></tr></thead><tbody>${svcRows}</tbody></table></div>`
        : '<p class="empty">없습니다. 새로 깐 미들웨어를 찾으려면 "서버 탐색 실행"을 누르세요.</p>'}</section>
    <section class="rv"><h3>자산에 없는 연결 <span class="n">${r.connections.length || ''}</span></h3>
      <p class="sub">실제 연결이 보이거나 설정 파일에 적혀 있는데 자산의 "연결 대상"에 없는 것입니다. 추가하면 연결 점검과 도메인 진단에 쓰입니다.</p>
      ${connRows ? `<div class="table-wrap"><table class="grid"><thead><tr><th>출발</th><th>목적지</th><th>근거</th><th>출발 서비스</th><th></th></tr></thead><tbody>${connRows}</tbody></table></div>`
        : '<p class="empty">없습니다. "연결 점검 실행"을 누르면 실제 연결과 설정 파일을 다시 봅니다.</p>'}</section>
    ${r.unknown_targets.length ? `<section class="rv"><h3>자산에 없는 대상</h3><p class="sub">설정 파일이 가리키는데 자산 어디에도 없는 주소입니다. 서버째 자산에 없는 경우가 많습니다.</p>
      <ul class="plain">${r.unknown_targets.map((u) => `<li><b>${esc(u.src)}</b> → <span class="mono">${esc(u.target)}</span> <span class="muted">${esc(u.from_file)}</span></li>`).join('')}</ul></section>` : ''}`;
  $$('#review-body .rv-add').forEach((b) => b.addEventListener('click', async () => {
    const s = r.services[b.dataset.i];
    if (!credNames.length) { try { credNames = (await api('GET', '/api/credentials')).items.map((x) => x.name); } catch (err) { /* 잠금 */ } }
    openEdit('services', null, { id: s.id, host: s.host, type: s.type, home: s.home, ports: s.ports });
  }));
  $$('#review-body .rv-conn').forEach((b) => b.addEventListener('click', async () => {
    const c = r.connections[b.dataset.i];
    const sel = $(`#review-body .rv-src[data-i="${b.dataset.i}"]`);
    const src = sel ? sel.value : c.candidates[0];
    const doc = S.assets.services.find((x) => x.id === src) || {};
    b.disabled = true;
    try {
      await api('POST', '/api/assets', { services: [{ id: src, connects_to: [...(doc.connects_to || []), c.dst] }] });
      S.map = null;
      $('#review-msg').textContent = `${src} → ${c.dst} 연결을 자산에 넣었습니다.`;
      VIEWS.review();
    } catch (err) { $('#review-msg').textContent = err.message; b.disabled = false; }
  }));
  $$('#review-body .rv-ign').forEach((b) => b.addEventListener('click', async () => {
    try { await api('POST', '/api/review/ignore', { key: b.dataset.key }); VIEWS.review(); } catch (err) { fail(err); }
  }));
};
$('#review-disc').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; $('#review-msg').textContent = '서버마다 떠 있는 미들웨어를 찾고 있습니다…';
  try { const r = await api('POST', '/api/discover', {}); $('#review-msg').textContent = `서비스 ${r.drafts.length}개를 찾았습니다.`; VIEWS.review(); }
  catch (err) { $('#review-msg').textContent = err.message; }
  finally { b.disabled = false; }
});
$('#review-links').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; $('#review-msg').textContent = '연결을 점검하고 있습니다…';
  try { await api('POST', '/api/links/run', {}); S.map = null; $('#review-msg').textContent = '연결 점검을 마쳤습니다.'; VIEWS.review(); }
  catch (err) { $('#review-msg').textContent = err.message; }
  finally { b.disabled = false; }
});

// ---------- 승인 대기 ----------
async function updatePendingCount() {
  try {
    const n = (await api('GET', '/api/requests?status=pending')).requests.length;
    $('#pending-count').hidden = n === 0;
    $('#pending-count').textContent = n;
  } catch (err) { /* 잠금 등은 무시 */ }
}
VIEWS.requests = async () => {
  const all = (await api('GET', '/api/requests')).requests;
  const pending = all.filter((r) => r.status === 'pending');
  const done = all.filter((r) => r.status !== 'pending').slice(0, 20);
  updatePendingCount();
  $('#req-list').innerHTML = (pending.length ? pending.map((r) => `
    <form class="req card-form" data-id="${esc(r.id)}" autocomplete="off">
      <h3>요청 #${esc(r.id)} <span class="muted">${esc(fmtTime(r.ts))}, ${esc(r.actor)}</span></h3>
      <dl class="kv"><dt>대상</dt><dd>${esc(r.targets.join(', '))}</dd><dt>권한</dt><dd>${r.sudo ? '<b>sudo(관리자 권한)</b>' : '일반 계정'}</dd>
        <dt>종류</dt><dd>${esc(r.script_name)}</dd></dl>
      <pre class="script">${esc(r.script_text)}</pre>
      <label>마스터 비밀번호<input type="password" required></label>
      <div class="actions"><button type="submit" class="primary">승인하고 실행</button><button type="button" class="ghost rej">거절</button></div>
      <p class="note" role="status"></p>
    </form>`).join('') : '<p class="muted">승인을 기다리는 요청이 없습니다.</p>')
    + (done.length ? `<h3 style="margin-top:12px">최근 처리한 요청</h3><div class="table-wrap"><table class="grid"><thead><tr><th>#</th><th>시각</th><th>대상</th><th>상태</th><th>결과</th></tr></thead><tbody>${
      done.map((r) => `<tr><td>${esc(r.id)}</td><td>${esc(fmtTime(r.ts))}</td><td>${esc(r.targets.join(', '))}</td><td>${esc({ done: '실행됨', rejected: '거절됨' }[r.status] || r.status)}</td>
        <td class="wrap">${r.result ? esc(Object.entries(r.result).map(([h, x]) => `${h}: ${x.ok && x.exit === 0 ? '성공' : '실패'}`).join(', ')) : ''}</td></tr>`).join('')}</tbody></table></div>` : '');
  $$('form.req').forEach((f) => {
    const note = $('.note', f);
    f.addEventListener('submit', async (e) => {
      e.preventDefault();
      const submitBtn = $('button[type=submit]', f);
      submitBtn.disabled = true;
      note.textContent = '실행 중입니다. 조치는 최대 1분 걸립니다…';
      try {
        const r = await api('POST', `/api/requests/${f.dataset.id}/approve`, { password: $('input', f).value });
        note.textContent = '실행했습니다: ' + Object.entries(r.results).map(([h, x]) => `${h} ${x.ok && x.exit === 0 ? '성공' : '실패'}`).join(', ');
        $('input', f).value = '';
        setTimeout(VIEWS.requests, 1500);
      } catch (err) { note.textContent = err.message; submitBtn.disabled = false; }
    });
    $('.rej', f).addEventListener('click', async () => {
      try { await api('POST', `/api/requests/${f.dataset.id}/reject`, {}); VIEWS.requests(); } catch (err) { note.textContent = err.message; }
    });
  });
};
setInterval(() => { if (!$('#shell').hidden) updatePendingCount(); }, 30000);

// ---------- 도움말 ----------
const HELP = `
<p>darkfish는 서버에 에이전트를 깔지 않고 SSH로 들어가 WEB·WAS·DB가 떠 있는지, 서로 연결되는지 봅니다.
화면의 단어는 아래 뜻으로만 씁니다.</p>
<h3>상태 단어</h3>
<table><thead><tr><th>대상</th><th>단어</th><th>뜻</th></tr></thead><tbody>
<tr><td rowspan="4">SSH 접속</td><td>접속됨</td><td>SSH로 들어가 점검 스크립트가 돌았다</td></tr>
<tr><td>접속 안 됨</td><td>네트워크·SSH 실패(사유 표시)</td></tr>
<tr><td>계정 없음 / 인증 차단 / 호스트 키 변경</td><td>점검하지 못한 이유. 인증 차단은 비밀번호가 틀려 계정 잠금을 막으려고 재시도를 멈춘 상태</td></tr>
<tr><td>외부 확인</td><td>Windows라 바깥에서 포트·URL만 봤다</td></tr>
<tr><td rowspan="4">서비스</td><td>완전 정상</td><td>프로세스·포트·헬스 URL을 모두 확인했다</td></tr>
<tr><td>정상(기본 확인)</td><td>프로세스·포트만 확인했다(헬스 URL이 등록되지 않음)</td></tr>
<tr><td>경고</td><td>동작은 하지만 징후가 있다(중복 톰캣, 인증서 만료 임박 등)</td></tr>
<tr><td>장애</td><td>프로세스 없음, 포트 안 열림, 헬스 URL 실패</td></tr>
<tr><td rowspan="5">연결</td><td>연결 확인</td><td>출발 서버에서 목적지로 TCP 접속이 됐다</td></tr>
<tr><td>끊김</td><td>접속 실패. 대상 서버의 LISTEN·서버 방화벽을 조회해 이유를 붙인다</td></tr>
<tr><td>사용 안 함</td><td>접속은 되지만 지금 실제 연결이 없다</td></tr>
<tr><td>미등록</td><td>실제 연결이 보이지만 자산에 선언되지 않았다</td></tr>
<tr><td>미확인</td><td>출발지에서 시험하지 못했다(점검 전이거나 출발 서버 접속 불가)</td></tr>
<tr><td>서버 종합</td><td>완전 정상 / 정상(일부 미확인)</td><td>셋 다 초록이고 서비스가 모두 완전 정상이면 완전 정상, 확인 못 한 항목이 있으면 정상(일부 미확인)</td></tr>
</tbody></table>
<h3>점검 종류</h3>
<ul><li>5분마다 자동: 서버 접속, 프로세스, 포트, 헬스 URL (현황 화면)</li>
<li>버튼: 연결 점검(연결 지도), 도메인 진단, DB 점검(서버 패널), 자산 정보 수집(자산 화면)</li>
<li>하루 한 번 자동: 자산 정보 수집(OS·톰캣·자바·웹서버 버전)</li></ul>
<h3>도메인 진단 읽는 법</h3>
<p>DNS → WAF → L4 → WEB → WAS → DB 순서로 구간마다 그 구간의 출발 서버에서 점검합니다. 처음 끊긴 곳이 원인 후보입니다.
"서버 방화벽 차단"이면 대상 서버의 firewalld·iptables에 포트가 없다는 뜻이고, "서버는 정상, 중간 네트워크 장비 의심"이면
양쪽 서버는 열려 있으니 네트워크 방화벽·ACL을 확인합니다. 도메인에 처리 WAS를 지정하면 그 WAS 경로만 봅니다.</p>
<h3>계정과 금고</h3>
<p>계정 비밀번호는 마스터 비밀번호로 암호화한 금고(data/vault.enc)에만 들어갑니다. 다른 사람에게 넘길 때는 금고 파일을 함께 주고,
받는 사람이 계정 화면에서 마스터 비밀번호를 바꿉니다(data/local.key는 넘기지 않음).</p>
<h3>AI로 자산 넣기</h3>
<p>Claude Code 같은 AI에게 회사 자산 데이터를 <code>{"hosts": [...], "services": [...]}</code> 형식 JSON으로 바꿔
<code>darkfish assets import 파일.json</code>으로 넣게 합니다. 같은 이름은 고쳐지고, 없던 것은 추가되며, 웹에서 적은 메모는 지워지지 않습니다.
<code>--dry-run</code>으로 먼저 검사할 수 있습니다. 형식은 CLAUDE.md에 있습니다.</p>`;
$('#help-open').addEventListener('click', () => { $('#help-body').innerHTML = HELP; $('#help-modal').hidden = false; $('#help-close').focus(); });
$('#help-close').addEventListener('click', () => { $('#help-modal').hidden = true; });
$('#help-modal').addEventListener('click', (e) => { if (e.target.id === 'help-modal') $('#help-modal').hidden = true; });

boot().catch((err) => { document.body.textContent = `서버에 연결할 수 없습니다: ${err.message}`; });
