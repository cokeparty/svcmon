'use strict';
// svcmon 대시보드. 모든 사용자 데이터는 esc()로 이스케이프해서 넣는다.

const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const STATE_TEXT = { ok: '정상', warn: '경고', fail: '장애', unknown: '알 수 없음', nocred: '자격 증명 없음', hostkey_changed: '호스트 키 변경', external: '외부 점검', auth_blocked: '인증 차단' };
const badge = (s) => `<span class="badge ${esc(s)}">${esc(STATE_TEXT[s] || s)}</span>`;
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString('ko-KR', { hour12: false }) : '';

class Locked extends Error {}

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Svcmon': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 423) { showLock(); throw new Locked(data.error); }
  if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
  return data;
}

// ---------- 잠금 ----------
let firstRun = false;
async function boot() {
  const st = await api('GET', '/api/state');
  $('#demo-badge').hidden = !st.demo;
  const errs = st.inventory_errors || [];
  $('#inv-errors').hidden = errs.length === 0;
  $('#inv-errors').textContent = errs.length ? `인벤토리 오류 ${errs.length}건: ${errs[0]}` : '';
  firstRun = st.first_run;
  if (st.locked) showLock(); else showShell();
}

function showLock() {
  $('#shell').hidden = true;
  $('#lock').hidden = false;
  $('#lock-pw2-row').hidden = !firstRun;
  $('#lock-remember-row').hidden = firstRun;
  $('#lock-msg').textContent = firstRun
    ? '처음 실행입니다. 마스터 비밀번호를 정하세요. 잊으면 저장한 비밀번호를 복구할 수 없습니다.'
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
}

// ---------- 라우팅 ----------
const VIEWS = {};
let current = 'status';
function route() {
  current = (location.hash.replace('#/', '') || 'status');
  if (!VIEWS[current]) current = 'status';
  document.querySelectorAll('.view').forEach((v) => { v.hidden = v.id !== `view-${current}`; });
  document.querySelectorAll('.nav a').forEach((a) => a.classList.toggle('on', a.dataset.view === current));
  refresh();
}
async function refresh() {
  try { await VIEWS[current](); } catch (err) { if (!(err instanceof Locked)) console.error(err); }
}
window.addEventListener('hashchange', route);
// 승인 화면에 비밀번호를 입력 중이면 30초 새로고침이 지우지 않게 건너뛴다
const hasTypedPassword = () => [...document.querySelectorAll('form.req input[type=password]')].some((i) => i.value);
setInterval(() => { if (!$('#shell').hidden && $('#drawer').hidden && !hasTypedPassword()) refresh(); }, 30000);

// ---------- 현황 ----------
let lastStatus = null;
VIEWS.status = async () => {
  lastStatus = await api('GET', '/api/status');
  renderStatus();
};

function renderStatus() {
  const st = lastStatus;
  const hosts = Object.entries(st.hosts);
  const s = st.summary;
  $('#status-ts').textContent = st.ts ? `마지막 점검 ${fmtTime(st.ts)}` : '아직 점검 결과가 없습니다';
  const groups = {};
  for (const [name, h] of hosts) (groups[h.group || '미분류'] ||= []).push([name, h]);
  const sel = $('#f-group');
  const cur = sel.value;
  sel.innerHTML = '<option value="">전체</option>' + Object.keys(groups).sort().map((g) => `<option${g === cur ? ' selected' : ''}>${esc(g)}</option>`).join('');

  const sum = hosts.length
    ? `서버 <b>${hosts.length}</b>대 중 장애 <b>${s.fail}</b>, 경고 <b>${s.warn}</b>, 알 수 없음 <b>${s.unknown}</b>, 정상 <b>${s.ok}</b>`
    : '점검 결과가 없습니다. 지금 점검을 눌러 첫 점검을 실행하세요.';
  const rack = Object.keys(groups).sort().map((g) => `
    <div class="g">${esc(g)}</div>
    <div class="cells">${groups[g].sort().map(([n, h]) =>
      `<button class="cell ${esc(h.overall)}" data-host="${esc(n)}" title="${esc(n)}: ${esc(STATE_TEXT[h.overall])}">${esc(n)}<small>${esc(STATE_TEXT[h.overall])}</small></button>`).join('')}</div>`).join('');
  $('#status-panel').innerHTML = `<p class="sum">${sum}</p><div class="rack">${rack}</div>`;
  document.querySelectorAll('.cell').forEach((c) => c.addEventListener('click', () => openHost(c.dataset.host)));

  const fg = $('#f-group').value, fs = $('#f-state').value;
  const rows = [];
  for (const [name, h] of hosts.sort()) {
    if (fg && (h.group || '미분류') !== fg) continue;
    const svcs = Object.entries(st.services).filter(([, v]) => v.host === name);
    const hostBad = !['ok', 'external'].includes(h.status);
    if (hostBad) {
      rows.push(`<tr class="click" data-host="${esc(name)}"><td>${esc(name)}</td><td class="muted">서버</td><td>${esc(h.memo)}</td>
        <td>${badge(h.status)}${h.status === 'hostkey_changed' ? ` <button class="ghost hk" data-host="${esc(name)}">호스트 키 승인</button>` : ''}</td>
        <td class="reason">${esc((h.reasons || []).join(', '))}</td></tr>`);
    }
    for (const [sid, v] of svcs.sort()) {
      if (fs === 'bad' && v.status === 'ok') continue;
      rows.push(`<tr class="click" data-svc="${esc(sid)}"><td>${esc(name)}</td><td>${esc(sid)}</td><td>${esc(v.purpose)}</td>
        <td>${badge(v.status)}</td><td class="reason">${esc((v.reasons || []).join(', '))}</td></tr>`);
    }
  }
  $('#status-table tbody').innerHTML = rows.join('') || '<tr><td colspan="5" class="muted">표시할 항목이 없습니다.</td></tr>';
  document.querySelectorAll('#status-table tr.click').forEach((tr) => tr.addEventListener('click', (e) => {
    if (e.target.classList.contains('hk')) return;
    tr.dataset.svc ? openService(tr.dataset.svc) : openHost(tr.dataset.host);
  }));
  document.querySelectorAll('.hk').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(`${b.dataset.host}의 바뀐 호스트 키를 신뢰할까요? 서버를 교체했거나 재설치한 경우에만 승인하세요.`)) return;
    await api('POST', '/api/hostkey/accept', { host: b.dataset.host });
    b.textContent = '승인됨';
    b.disabled = true;
  }));
}
$('#f-group').addEventListener('change', () => lastStatus && renderStatus());
$('#f-state').addEventListener('change', () => lastStatus && renderStatus());

$('#status-run').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; b.textContent = '점검 중…';
  try { await api('POST', '/api/status/run', {}); await VIEWS.status(); }
  catch (err) { if (!(err instanceof Locked)) alert(err.message); }
  finally { b.disabled = false; b.textContent = '지금 점검'; }
});

// ---------- 목록 차이(자산 목록·자동 탐색·인벤토리) ----------
function diffHtml(d) {
  const li = (arr, f) => arr.length ? `<ul>${arr.map((x) => `<li>${f(x)}</li>`).join('')}</ul>` : '<p class="muted">없음</p>';
  return `<div class="sect"><h3>자산 목록에만 있는 서버</h3>${li(d.only_in_list, esc)}</div>
    <div class="sect"><h3>서버에만 있는 서비스</h3>${li(d.only_on_server, (s) => `${esc(s.host)} ${esc(s.type)} ${esc(s.home || '')} 포트 ${esc((s.ports || []).join(', '))}`)}</div>
    <div class="sect"><h3>정보가 다른 서버</h3>${li(d.mismatched, (x) => `${esc(x.host)} ${esc(x.field)}: 목록 ${esc(x.list)} / 인벤토리 ${esc(x.inventory)}`)}</div>`;
}
$('#diff-open').addEventListener('click', async () => {
  try {
    const d = await api('GET', '/api/inventory-diff');
    openDrawer(`<h3>목록 차이</h3><p class="muted">엑셀 가져오기(svcmon import-excel)와 서버 탐색 결과를 인벤토리와 비교합니다. 반영은 YAML을 고쳐서 합니다.</p>
      <button id="disc-run">서버 탐색 실행</button><p class="note" id="disc-msg"></p><div id="diff-body">${diffHtml(d)}</div>`);
    $('#disc-run').addEventListener('click', async (e) => {
      e.target.disabled = true; $('#disc-msg').textContent = '서버마다 떠 있는 미들웨어를 찾고 있습니다…';
      try {
        const r = await api('POST', '/api/discover', {});
        $('#disc-msg').textContent = `서비스 ${r.drafts.length}개를 찾아 inventory/discovered.yaml에 초안으로 썼습니다.`;
        $('#diff-body').innerHTML = diffHtml(r.diff);
      } catch (err) { $('#disc-msg').textContent = err.message; }
      finally { e.target.disabled = false; }
    });
  } catch (err) { if (!(err instanceof Locked)) alert(err.message); }
});

// ---------- 상세 서랍 ----------
function openDrawer(html) {
  $('#drawer-body').innerHTML = html;
  $('#drawer').hidden = false;
  $('#drawer-close').focus();
}
$('#drawer-close').addEventListener('click', () => { $('#drawer').hidden = true; });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') $('#drawer').hidden = true; });

async function eventsHtml(target) {
  const ev = (await api('GET', `/api/events?target=${encodeURIComponent(target)}&limit=20`)).events;
  if (!ev.length) return '<p class="muted">상태 변화 기록이 없습니다.</p>';
  return '<ul>' + ev.reverse().map((x) => `<li>${esc(fmtTime(x.ts))} ${esc(STATE_TEXT[x.old] || '처음')} → ${esc(STATE_TEXT[x.new] || x.new)}</li>`).join('') + '</ul>';
}

function memoForm(kind, id, field, value) {
  return `<form class="memo" data-kind="${esc(kind)}" data-id="${esc(id)}" data-field="${esc(field)}">
    <input value="${esc(value)}" maxlength="500" aria-label="${field === 'memo' ? '메모' : '용도'}"><button>저장</button></form>`;
}
function bindMemo() {
  document.querySelectorAll('form.memo').forEach((f) => f.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await api('POST', '/api/memo', { kind: f.dataset.kind, id: f.dataset.id, field: f.dataset.field, value: f.querySelector('input').value });
      f.querySelector('button').textContent = '저장됨';
      VIEWS.status();
    } catch (err) { alert(err.message); }
  }));
}

async function openHost(name) {
  const h = lastStatus.hosts[name];
  openDrawer(`<h3>${esc(name)}</h3><p>${badge(h.overall)} ${!['ok', h.overall].includes(h.status) ? badge(h.status) : ''}</p>
    <dl><dt>IP</dt><dd>${esc(h.ip)}${h.addrs && h.addrs.length > 1 ? ` (전체: ${esc(h.addrs.join(', '))})` : ''}</dd>
    <dt>OS</dt><dd>${esc(h.os)}</dd><dt>업무</dt><dd>${esc(h.group)}</dd><dt>점검 시각</dt><dd>${esc(fmtTime(h.ts))}</dd></dl>
    ${(h.reasons || []).length ? `<div class="sect"><h3>사유</h3><ul>${h.reasons.map((r) => `<li>${esc(r)}</li>`).join('')}</ul></div>` : ''}
    <div class="sect"><h3>메모</h3>${memoForm('hosts', name, 'memo', h.memo)}</div>
    <div class="sect"><h3>상태 변화</h3>${await eventsHtml(name)}</div>`);
  bindMemo();
}

async function openService(sid) {
  const v = lastStatus.services[sid];
  openDrawer(`<h3>${esc(sid)}</h3><p>${badge(v.status)}</p>
    <dl><dt>서버</dt><dd>${esc(v.host)}</dd><dt>종류</dt><dd>${esc(v.type)}</dd><dt>포트</dt><dd>${esc((v.ports || []).join(', '))}</dd>
    <dt>PID</dt><dd>${esc((v.pids || []).join(', ') || '-')}</dd></dl>
    ${(v.reasons || []).length ? `<div class="sect"><h3>사유</h3><ul>${v.reasons.map((r) => `<li>${esc(r)}</li>`).join('')}</ul></div>` : ''}
    ${v.action ? `<div class="sect"><h3>조치</h3><p class="muted">같은 경로로 뜬 톰캣 중 포트를 쥐지 않은 쪽을 종료합니다. 포트 보유를 확인할 수 없으면 승인 대기로 넘어갑니다.</p>
      <button id="act-run" data-action="${esc(v.action)}">중복 톰캣 정리</button><p class="note" id="act-out"></p></div>` : ''}
    ${['postgres', 'oracle', 'tibero'].includes(v.type) ? '<div class="sect"><h3>DB 점검</h3><button id="db-run">DB 점검 실행</button><div id="db-out"></div></div>' : ''}
    <div class="sect"><h3>용도</h3>${memoForm('services', sid, 'purpose', v.purpose)}</div>
    <div class="sect"><h3>상태 변화</h3>${await eventsHtml(sid)}</div>`);
  bindMemo();
  const ab = $('#act-run');
  if (ab) ab.addEventListener('click', async () => {
    if (!confirm(`${sid}의 중복 톰캣을 정리할까요?`)) return;
    ab.disabled = true;
    try {
      const r = await api('POST', '/api/act', { action: ab.dataset.action, service: sid });
      const how = { TERM: '정상 종료', KILL: '강제 종료', gone: '이미 없음', mismatch: '명령줄이 달라 건너뜀' };
      $('#act-out').textContent = r.status === 'done'
        ? '처리 결과: ' + (r.detail.killed.map(([pid, h]) => `PID ${pid} ${how[h] || h}`).join(', ') || '기록 없음')
        : r.status === 'pending' ? `승인 대기 #${r.detail.request_id}로 넘겼습니다: ${r.detail.reason}`
        : r.status === 'error' ? `조치 실패: ${r.detail.error || ''}` : `조치하지 않았습니다: ${r.detail}`;
      updatePendingCount();
    } catch (err) { $('#act-out').textContent = err.message; }
    finally { ab.disabled = false; }
  });
  const b = $('#db-run');
  if (b) b.addEventListener('click', async () => {
    b.disabled = true; b.textContent = '점검 중…';
    try {
      const r = await api('POST', '/api/db/run', { service: sid });
      const sess = r.sessions ? Object.entries(r.sessions).map(([k, n]) => `<li>${esc(k)}: ${esc(n)}개</li>`).join('') : '';
      $('#db-out').innerHTML = r.login_ok
        ? `<p>${badge('ok')} 로그인 성공</p>${r.sessions ? `<p>접속처별 세션</p><ul>${sess || '<li>없음</li>'}</ul>` : '<p class="muted">세션 조회 권한이 없어 로그인만 확인했습니다.</p>'}
           ${r.lock_waits !== null ? `<p>락 대기 ${esc(r.lock_waits)}건</p>` : ''}`
        : `<p>${badge('fail')} ${esc(r.error)}</p>`;
    } catch (err) { $('#db-out').textContent = err.message; }
    finally { b.disabled = false; b.textContent = 'DB 점검 실행'; }
  });
}

// ---------- 자격 증명 ----------
VIEWS.credentials = async () => {
  const d = await api('GET', '/api/credentials');
  $('#cred-missing').innerHTML = d.missing_names.length
    ? `<div class="warnbox">인벤토리가 쓰는데 값이 없는 이름: ${d.missing_names.map(esc).join(', ')}. 아래에서 입력하세요.</div>` : '';
  $('#cred-table tbody').innerHTML = d.items.map((i) => `<tr><td>${esc(i.name)}</td><td>${esc(i.user)}</td>
    <td>${i.has_password ? '설정됨' : '-'}</td><td>${i.has_key ? '설정됨' : '-'}</td><td>${esc(i.refs)}곳</td>
    <td>${esc(fmtTime(i.updated))}</td><td><button class="ghost ctest" data-name="${esc(i.name)}">연결 시험</button>
    <span class="ctest-out" data-for="${esc(i.name)}"></span></td></tr>`).join('')
    || '<tr><td colspan="7" class="muted">저장된 자격 증명이 없습니다.</td></tr>';
  document.querySelectorAll('.ctest').forEach((b) => b.addEventListener('click', async () => {
    const out = document.querySelector(`.ctest-out[data-for="${CSS.escape(b.dataset.name)}"]`);
    out.textContent = ' 시험 중…';
    try {
      const r = (await api('POST', '/api/credentials/test', { name: b.dataset.name })).results;
      const parts = Object.entries(r).map(([h, s]) => `${h}: ${s === 'ok' ? '성공' : s === 'auth' ? '인증 실패' : s === 'timeout' ? '타임아웃' : s}`);
      out.textContent = ' ' + (parts.join(', ') || '이 이름으로 접속하는 서버가 없습니다');
    } catch (err) { out.textContent = ' ' + err.message; }
  }));
};

$('#cred-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    await api('POST', '/api/credentials', { name: $('#c-name').value, user: $('#c-user').value, password: $('#c-pw').value,
      key_text: $('#c-key').value, key_pass: $('#c-keypass').value });
    $('#cred-msg').textContent = `${$('#c-name').value} 저장됨`;
    ['#c-pw', '#c-key', '#c-keypass'].forEach((s) => { $(s).value = ''; });
    VIEWS.credentials();
  } catch (err) { $('#cred-msg').textContent = err.message; }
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
const EDGE_TEXT = { ok: '정상', broken: '끊김', idle: '유휴(선언됐지만 연결 없음)', undeclared: '미등록 연결', unknown: '확인 불가' };
const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
let cy = null;
VIEWS.links = async () => {
  const [lk, st] = await Promise.all([api('GET', '/api/links'), api('GET', '/api/status')]);
  $('#links-ts').textContent = lk.ts ? `마지막 연결 점검 ${fmtTime(lk.ts)}` : '아직 연결 점검을 하지 않았습니다';
  const color = { ok: cssVar('--ok'), broken: cssVar('--fail'), idle: cssVar('--unknown'), undeclared: cssVar('--accent'), unknown: cssVar('--unknown') };
  const nodeBg = { ok: cssVar('--ok-bg'), warn: cssVar('--warn-bg'), fail: cssVar('--fail-bg'), unknown: cssVar('--unknown-bg') };
  const nodeLine = { ok: cssVar('--ok'), warn: cssVar('--warn'), fail: cssVar('--fail'), unknown: cssVar('--unknown') };
  $('#links-legend').innerHTML = ['ok', 'broken', 'idle', 'undeclared', 'unknown'].map((s) =>
    `<span><svg width="28" height="8" aria-hidden="true"><line x1="0" y1="4" x2="28" y2="4" stroke="${esc(color[s])}" stroke-width="3" ${['idle', 'undeclared'].includes(s) ? 'stroke-dasharray="5 4"' : ''}/></svg> ${esc(EDGE_TEXT[s])}</span>`).join('');

  const ids = new Set();
  lk.edges.forEach((e) => { ids.add(e.src); ids.add(e.dst); });
  const nodes = [...ids].map((id) => {
    const s = st.services[id];
    const kind = id.startsWith('host:') ? 'host' : s ? 'service' : 'device';
    const stat = s ? s.status : 'unknown';
    return { data: { id, label: id.replace('host:', '서버 '), kind, bg: kind === 'service' ? nodeBg[stat] || nodeBg.unknown : cssVar('--surface'),
      line: kind === 'service' ? nodeLine[stat] || nodeLine.unknown : cssVar('--muted') } };
  });
  const edges = lk.edges.map((e) => ({ data: { id: `${e.src}>${e.dst}`, source: e.src, target: e.dst, state: e.state,
    color: color[e.state] || color.unknown, label: e.state === 'broken' ? e.reason.split(':')[0] : '' } }));

  if (cy) cy.destroy();
  $('#links-graph').innerHTML = lk.edges.length ? '' : '<p class="muted" style="padding:16px">연결 점검 결과가 없습니다. 연결 점검 실행을 누르세요.</p>';
  if (!lk.edges.length) { cy = null; } else {
    // 들어오는 선이 없는 노드부터 몇 단계 떨어졌는지로 열을 정해 왼쪽→오른쪽(WAF→L4→WEB→WAS→DB)으로 놓는다
    const depth = {};
    const incoming = new Set(lk.edges.map((e) => e.dst));
    let frontier = [...ids].filter((id) => !incoming.has(id));
    frontier.forEach((id) => { depth[id] = 0; });
    for (let d = 1; frontier.length && d < 20; d++) {
      const next = [];
      for (const e of lk.edges) if (frontier.includes(e.src) && (depth[e.dst] ?? -1) < d) { depth[e.dst] = d; next.push(e.dst); }
      frontier = [...new Set(next)];
    }
    // 서비스는 종류로 열을 고정(WEB 2, WAS 3, DB 4), 장비는 그래프 깊이, 서버 노드는 WAS 열
    const TIER = { nginx: 2, apache: 2, iis: 2, tomcat: 3, python: 3, postgres: 4, oracle: 4, tibero: 4 };
    const tier = (id) => id.startsWith('host:') ? 3 : (st.services[id] ? TIER[st.services[id].type] : undefined) ?? Math.min(depth[id] ?? 0, 1);
    const cols = {};
    [...ids].sort().forEach((id) => { (cols[tier(id)] ||= []).push(id); });
    const pos = {};
    const used = Object.keys(cols).map(Number).sort((a, b) => a - b); // 빈 열은 건너뛴다
    used.forEach((d, col) => cols[d].forEach((id, i) => { pos[id] = { x: col * 210, y: (i - (cols[d].length - 1) / 2) * 70 }; }));
    cy = cytoscape({
      container: $('#links-graph'), elements: [...nodes, ...edges], wheelSensitivity: 0.2,
      layout: { name: 'preset', positions: (n) => pos[n.id()], fit: true, padding: 30 },
      style: [
        { selector: 'node', style: { label: 'data(label)', 'font-size': 12, color: cssVar('--ink'), 'text-valign': 'center', 'text-halign': 'center',
          'background-color': 'data(bg)', 'border-color': 'data(line)', 'border-width': 2, shape: 'round-rectangle', width: 'label', height: 30, padding: 10,
          'font-family': getComputedStyle(document.body).fontFamily } },
        { selector: 'node[kind = "device"]', style: { shape: 'diamond', height: 46, 'border-style': 'double', 'border-width': 3 } },
        { selector: 'node[kind = "host"]', style: { 'border-style': 'dashed' } },
        { selector: 'edge', style: { width: 2.5, 'line-color': 'data(color)', 'target-arrow-color': 'data(color)', 'target-arrow-shape': 'triangle',
          'curve-style': 'bezier', label: 'data(label)', 'font-size': 11, color: cssVar('--fail'), 'text-background-color': cssVar('--surface'),
          'text-background-opacity': 1, 'text-background-padding': 2 } },
        { selector: 'edge[state = "broken"]', style: { width: 4 } },
        { selector: 'edge[state = "idle"], edge[state = "undeclared"]', style: { 'line-style': 'dashed' } },
      ],
    });
    cy.on('tap', 'edge', (ev) => {
      const e = lk.edges.find((x) => `${x.src}>${x.dst}` === ev.target.id());
      openDrawer(`<h3>${esc(e.src)} → ${esc(e.dst)}</h3><p><span class="badge ${e.state === 'broken' ? 'fail' : e.state === 'ok' ? 'ok' : 'unknown'}">${esc(EDGE_TEXT[e.state])}</span></p>
        <dl><dt>인벤토리</dt><dd>${e.declared ? '선언됨' : '없음'}</dd><dt>실제 연결</dt><dd>${e.observed ? '보임' : '안 보임'}</dd>
        <dt>접속 시험</dt><dd>${esc({ ok: '성공', refused: '거부', timeout: '타임아웃', error: '오류', skipped: '하지 않음' }[e.probe] || e.probe)}</dd>
        <dt>판정</dt><dd>${esc(e.reason || '-')}</dd></dl>`);
    });
  }
  $('#links-suggest').innerHTML = lk.suggestions.length ? `<h3 style="margin:18px 0 8px">설정 파일에서 찾은 연결 제안</h3>
    <table class="grid"><thead><tr><th>출발</th><th>목적지</th><th>근거 파일</th></tr></thead><tbody>${lk.suggestions.map((s) =>
      `<tr><td>${esc(s.src)}</td><td>${esc(s.target)}${s.unknown ? ' <span class="muted">(인벤토리에 없음)</span>' : ''}</td><td>${esc(s.from_file)}</td></tr>`).join('')}</tbody></table>
    <p class="muted">맞으면 services.yaml의 connects_to에 추가하세요.</p>` : '';
};
$('#links-run').addEventListener('click', async (e) => {
  const b = e.target;
  b.disabled = true; b.textContent = '점검 중…';
  try { await api('POST', '/api/links/run', {}); await VIEWS.links(); }
  catch (err) { if (!(err instanceof Locked)) alert(err.message); }
  finally { b.disabled = false; b.textContent = '연결 점검 실행'; }
});

// ---------- 도메인 진단 ----------
const MARK = { ok: '✓', warn: '⚠', fail: '✕', skip: '–' };
const KIND_TEXT = { dns: 'DNS', waf: 'WAF', l4: 'L4', web: 'WEB', was: 'WAS', db: 'DB', other: '기타' };
VIEWS.diagnose = async () => {
  const d = await api('GET', '/api/domains');
  $('#diag-domains').innerHTML = d.domains.map((x) => `<option value="${esc(x.name)}">`).join('');
  if (!$('#diag-domain').value && d.domains.length) $('#diag-domain').value = d.domains[0].name;
};
$('#diag-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const b = e.target.querySelector('button');
  b.disabled = true; b.textContent = '진단 중…';
  $('#diag-out').innerHTML = '<p class="muted">구간마다 점검하고 있습니다. 최대 60초 걸립니다.</p>';
  try {
    const r = await api('POST', '/api/diagnose', { domain: $('#diag-domain').value.trim() });
    const cause = r.cause ? r.cause.node : null;
    $('#diag-out').innerHTML = `
      <div class="verdict ${r.cause ? 'fail' : 'ok'}">${r.cause
        ? `원인 후보: <b>${esc(r.cause.node)}</b> (${esc(KIND_TEXT[r.cause.kind] || r.cause.kind)}) — ${esc(r.cause.summary)}`
        : '끊긴 구간을 찾지 못했습니다.'}<span class="muted"> ${esc(r.secs)}초</span></div>
      <ol class="chain">${r.steps.map((s) => `
        <li class="${esc(s.status)}${s.node === cause ? ' cause' : ''}">
          <details${s.status !== 'ok' ? ' open' : ''}><summary><span class="mark" aria-label="${esc(STATE_TEXT[s.status] || s.status)}">${MARK[s.status] || '?'}</span>
            <span class="k">${esc(KIND_TEXT[s.kind] || s.kind)}</span> <b>${esc(s.node)}</b> <span class="muted">${esc(s.summary)}</span></summary>
            ${s.evidence.length ? `<ul>${s.evidence.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</details></li>`).join('')}</ol>`;
  } catch (err) { if (!(err instanceof Locked)) $('#diag-out').innerHTML = `<p class="error">${esc(err.message)}</p>`; }
  finally { b.disabled = false; b.textContent = '진단 실행'; }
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
      <h3>요청 #${esc(r.id)} <span class="muted">${esc(fmtTime(r.ts))} · ${esc(r.actor)}</span></h3>
      <dl class="kv"><dt>대상</dt><dd>${esc(r.targets.join(', '))}</dd><dt>권한</dt><dd>${r.sudo ? '<b>sudo(관리자 권한)</b>' : '일반 계정'}</dd>
        <dt>종류</dt><dd>${esc(r.script_name)}</dd></dl>
      <pre class="script">${esc(r.script_text)}</pre>
      <label>마스터 비밀번호<input type="password" required></label>
      <div class="actions"><button type="submit">승인하고 실행</button><button type="button" class="ghost rej">거절</button></div>
      <p class="note" role="status"></p>
    </form>`).join('') : '<p class="muted">승인을 기다리는 요청이 없습니다.</p>')
    + (done.length ? `<h3 style="margin:24px 0 8px">최근 처리한 요청</h3><table class="grid"><thead><tr><th>#</th><th>시각</th><th>대상</th><th>상태</th><th>결과</th></tr></thead><tbody>${
      done.map((r) => `<tr><td>${esc(r.id)}</td><td>${esc(fmtTime(r.ts))}</td><td>${esc(r.targets.join(', '))}</td><td>${esc({ done: '실행됨', rejected: '거절됨' }[r.status] || r.status)}</td>
        <td class="reason">${r.result ? esc(Object.entries(r.result).map(([h, x]) => `${h}: ${x.ok && x.exit === 0 ? '성공' : '실패'}`).join(', ')) : ''}</td></tr>`).join('')}</tbody></table>` : '');
  document.querySelectorAll('form.req').forEach((f) => {
    const note = f.querySelector('.note');
    f.addEventListener('submit', async (e) => {
      e.preventDefault();
      const submitBtn = f.querySelector('button[type=submit]');
      submitBtn.disabled = true;
      note.textContent = '실행 중입니다. 조치는 최대 1분 걸립니다…';
      try {
        const r = await api('POST', `/api/requests/${f.dataset.id}/approve`, { password: f.querySelector('input').value });
        note.textContent = '실행했습니다: ' + Object.entries(r.results).map(([h, x]) => `${h} ${x.ok && x.exit === 0 ? '성공' : '실패'}`).join(', ');
        f.querySelector('input').value = '';
        setTimeout(VIEWS.requests, 1500);
      } catch (err) { note.textContent = err.message; submitBtn.disabled = false; }
    });
    f.querySelector('.rej').addEventListener('click', async () => {
      try { await api('POST', `/api/requests/${f.dataset.id}/reject`, {}); VIEWS.requests(); } catch (err) { note.textContent = err.message; }
    });
  });
};

// ---------- 실행 기록 ----------
const WHAT_TEXT = { sweep: '5분 점검', run: '스크립트 실행', act: '조치', request: '승인 요청', reject: '거절', hostkey_accept: '호스트 키 승인' };
VIEWS.audit = async () => {
  const rows = (await api('GET', '/api/audit')).rows.reverse();
  $('#audit-table tbody').innerHTML = rows.map((r) => `<tr><td>${esc(fmtTime(r.ts))}</td><td>${esc(r.actor)}</td>
    <td>${esc(WHAT_TEXT[r.what] || r.what)}</td><td>${esc(r.targets)}</td><td class="reason">${esc(r.summary)}</td></tr>`).join('')
    || '<tr><td colspan="5" class="muted">기록이 없습니다.</td></tr>';
};
setInterval(() => { if (!$('#shell').hidden) updatePendingCount(); }, 30000);

boot().catch((err) => { document.body.textContent = `서버에 연결할 수 없습니다: ${err.message}`; });
