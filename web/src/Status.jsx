import { useEffect, useMemo, useState } from 'react';
import { api, fmtTime } from './api.js';
import Grid from './Grid.jsx';
import { RANK, ROLE_TEXT, bizRows, edgeWord, hostRole, signals, sshWord, svcWord } from './words.js';

// 지금 문제 목록: 서버 접속, 서비스, 끊긴 연결
export function problems(status, map) {
  const out = [];
  for (const [n, h] of Object.entries(status.hosts || {})) {
    if (['ok', 'external'].includes(h.status)) continue;
    const w = sshWord(h);
    out.push({ key: `h:${n}`, sev: ['fail', 'auth_blocked'].includes(h.status) ? 'fail' : 'warn', type: 'host', host: n, who: n,
      word: w.cls === 'ok' ? '좀비 프로세스' : w.text, what: (h.reasons || []).join(', ') });
  }
  for (const [sid, v] of Object.entries(status.services || {})) {
    if (['warn', 'fail'].includes(v.status)) out.push({ key: `s:${sid}`, sev: v.status, type: 'svc', host: v.host, sid, who: sid, word: svcWord(v).text, what: (v.reasons || []).join(', ') });
  }
  for (const e of map.edges) {
    if (e.state !== 'broken') continue;
    const node = map.nodes.find((x) => x.id === e.src);
    out.push({ key: `e:${e.src}>${e.dst}`, sev: 'fail', type: 'edge', host: node && node.host, edge: e, who: `${e.src} → ${e.dst}`, word: edgeWord(e).text, what: e.reason });
  }
  return out.sort((a, b) => RANK[b.sev] - RANK[a.sev] || a.who.localeCompare(b.who));
}

function Setup({ assets }) {
  const [s, setS] = useState(null);
  useEffect(() => { api('GET', '/api/state').then((x) => setS(x.setup)).catch(() => {}); }, [assets]);
  if (!s) return null;
  const steps = [
    [s.vault, '마스터 비밀번호 정하기'],
    [s.assets > 0, '서버·서비스 넣기: 서버 화면 맨 아래 줄에서 추가하거나, AI에게 darkfish assets import로 넣게 합니다'],
    [(s.credentials || 0) > 0, '서버 계정 넣기: 서버를 누르고 "접속 계정"에 사용자·비밀번호를 넣습니다'],
    [s.tested, '접속 확인: 서버 패널에서 "연결 시험"을 누릅니다'],
  ];
  if (steps.every(([d]) => d)) return null;
  return <div className="setup"><h3>시작 순서</h3><ol>{steps.map(([d, t], i) => <li key={i} className={d ? 'done' : ''}>{t}</li>)}</ol></div>;
}

const St = ({ cls, text }) => <span className={`st ${cls}`}><i />{text}</span>;

// 서비스(도메인) 한 줄의 WEB → WAS → DB 경로와 끊긴 곳
export function bizPaths(assets, status, map) {
  const by = {};
  for (const r of bizRows(assets)) {
    const x = (by[r.name] ||= { name: r.name, title: r.title, doc: r.doc, web: new Set(r.webIds), was: new Set(), db: new Set() });
    if (r.wasId) x.was.add(r.wasId);
    if (r.dbId) x.db.add(r.dbId);
  }
  const sv = (id) => (status.services[id] || {}).status;
  const host = (id) => (assets.services.find((s) => s.id === id) || {}).host || id;
  const broken = (A, B) => map.edges.some((e) => A.has(e.src) && B.has(e.dst) && e.state === 'broken');
  return Object.values(by).map((x) => {
    const hops = [['web', x.web], ['was', x.was], ['db', x.db]].filter(([, set]) => set.size).map(([k, set]) => {
      const st = [...set].map(sv);
      return { k, set, text: [...new Set([...set].map(host))].join('·'), cls: st.includes('fail') ? 'fail' : st.includes('warn') ? 'warn' : '' };
    });
    let word = { cls: 'ok', text: '끊긴 곳 없음' };
    for (let i = 0; i + 1 < hops.length; i++) {
      hops[i].cut = broken(hops[i].set, hops[i + 1].set);
      if (hops[i].cut && word.cls === 'ok') word = { cls: 'fail', text: `${ROLE_TEXT[hops[i].k]} → ${ROLE_TEXT[hops[i + 1].k]} 끊김` };
    }
    const bad = hops.find((h) => h.cls === 'fail');
    if (word.cls === 'ok' && bad) word = { cls: 'fail', text: `${ROLE_TEXT[bad.k]} 장애` };
    if (!hops.length) word = { cls: 'idle', text: '연결 없음' };
    else if (!status.ts) word = { cls: 'idle', text: '미점검' };
    return { ...x, hops, word };
  });
}
export const Hops = ({ hops }) => (
  <span className="hops">{hops.map((h, i) => <span key={h.k}>{i > 0 && <em className={hops[i - 1].cut ? 'x' : ''} />}<b className={h.cls}>{h.text}</b></span>)}</span>);

export default function Status({ status, map, assets, open, panel, run, running }) {
  const [tab, setTab] = useState('all');
  const probs = useMemo(() => (status && map ? problems(status, map) : []), [status, map]);
  const paths = useMemo(() => (status && map && assets ? bizPaths(assets, status, map) : []), [status, map, assets]);
  if (!status || !map || !assets) return <p className="muted pad">불러오는 중…</p>;
  const sig = Object.fromEntries(assets.hosts.map((h) => [h.name, signals(h.name, status, map)]));
  const tally = { fail: 0, warn: 0, ok: 0, idle: 0 };
  assets.hosts.forEach((h) => { tally[sig[h.name].overall.cls] += 1; });
  const groups = { web: [], was: [], db: [], other: [] };
  assets.hosts.map((h) => h.name).sort().forEach((n) => groups[hostRole(n, assets.services)].push(n));
  const shown = probs.filter((p) => tab === 'all' || p.sev === tab);
  const sel = panel && panel.type === 'problem' ? panel.p.key : null;
  const cols = [
    { headerName: '상태', colId: 'word', width: 120, valueGetter: (p) => p.data.word, cellRenderer: (p) => <St cls={p.data.sev} text={p.value} /> },
    { field: 'who', headerName: '대상', width: 240, cellRenderer: (p) => <b>{p.value}</b> },
    { field: 'what', headerName: '무엇이 문제인가', flex: 1, minWidth: 200, tooltipField: 'what' },
    { field: 'host', headerName: '서버', width: 110 },
  ];
  const pcols = [
    { field: 'title', headerName: '서비스명', width: 170, cellRenderer: (p) => <b>{p.value || p.data.name}</b> },
    { field: 'name', headerName: '도메인', width: 200 },
    { headerName: 'WEB → WAS → DB', colId: 'hops', flex: 1, minWidth: 220, filter: false, sortable: false, cellRenderer: (p) => <Hops hops={p.data.hops} />,
      valueGetter: (p) => p.data.hops.map((h) => h.text).join(' → ') },
    { headerName: '상태', colId: 'st', width: 150, valueGetter: (p) => p.data.word.text, cellRenderer: (p) => <St cls={p.data.word.cls} text={p.value} /> },
  ];
  return (
    <section className="view">
      <div className="top"><h1>지금 문제</h1><span className="when">{status.ts ? `${fmtTime(status.ts)} 점검 결과` : '아직 점검 결과가 없습니다'}</span>
        <span className="grow" /><button className="primary" onClick={run} disabled={running}>{running ? '점검 중…' : '지금 점검'}</button></div>
      <Setup assets={assets.hosts.length} />
      <div className="fleet">
        <div className="fl-head"><b>서버 {assets.hosts.length}대</b>
          <span className="f"><em>{tally.fail}</em>장애</span><span className="w"><em>{tally.warn}</em>경고</span><span className="o"><em>{tally.ok}</em>정상</span>
          {tally.idle > 0 && <span><em>{tally.idle}</em>미점검</span>}</div>
        <div className="ticks">{Object.entries(groups).filter(([, ns]) => ns.length).map(([k, ns]) => (
          <div className="grp" key={k}><div className="tk">{ns.map((h) => (
            <button key={h} className={sig[h].overall.cls} title={`${h}: ${sig[h].overall.text}`} aria-label={`${h} ${sig[h].overall.text}`}
              onClick={() => open({ type: 'host', host: h })} />))}</div><small>{ROLE_TEXT[k]} {ns.length}</small></div>))}</div>
      </div>
      <div className="tabs">
        {[['all', '전체', probs.length], ['fail', '장애', probs.filter((p) => p.sev === 'fail').length], ['warn', '경고', probs.filter((p) => p.sev === 'warn').length]].map(([k, t, c]) => (
          <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{t}<b>{c}</b></button>))}
        <span className="r">줄을 누르면 오른쪽에 원인이 나옵니다</span>
      </div>
      <div className="pad-x">
        {shown.length ? <Grid stateKey="problems" rows={shown} columns={cols} getRowId={(d) => d.key} height={Math.min(36 + shown.length * 28, 344)}
          onRowClick={(d) => open({ type: 'problem', p: d })} selected={sel} />
          : <div className={status.ts ? 'all-ok' : 'empty'}>{status.ts ? '장애·경고 없음' : '점검 결과가 없습니다. "지금 점검"을 누르세요.'}</div>}
      </div>
      <h2 className="sec">서비스<span>{paths.length}</span></h2>
      <div className="pad-x">
        {paths.length ? <Grid stateKey="status-biz" rows={paths} columns={pcols} getRowId={(d) => d.name} height={Math.min(36 + paths.length * 28, 344)}
          onRowClick={(d) => open({ type: 'biz', name: d.name })} selected={panel && panel.type === 'biz' ? panel.name : null} />
          : <p className="empty">등록된 서비스가 없습니다. 서비스 화면에서 추가하세요.</p>}
      </div>
    </section>
  );
}
