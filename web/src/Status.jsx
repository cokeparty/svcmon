import { useEffect, useState } from 'react';
import { api, fmtTime, Locked } from './api.js';
import { RANK, edgeWord, signals, sshWord, svcWord } from './words.js';

function Setup({ assets }) {
  const [s, setS] = useState(null);
  useEffect(() => { api('GET', '/api/state').then((x) => setS(x.setup)).catch(() => {}); }, [assets]);
  if (!s) return null;
  const steps = [
    [s.vault, '마스터 비밀번호 정하기'],
    [s.assets > 0, '자산 넣기 — 자산 화면에서 추가하거나, AI에게 darkfish assets import로 넣게 합니다(형식은 CLAUDE.md)'],
    [(s.credentials || 0) > 0, '서버 계정 넣기 — 자산 표에서 서버를 골라 사용자·비밀번호를 넣습니다'],
    [s.tested, '접속 확인 — 서버 패널에서 "연결 시험"을 누릅니다'],
  ];
  if (steps.every(([d]) => d)) return null;
  return <div className="setup"><h3>시작 순서</h3><ol>{steps.map(([d, t], i) => <li key={i} className={d ? 'done' : ''}>{t}</li>)}</ol></div>;
}

export default function Status({ status, map, assets, reload, open }) {
  const [group, setGroup] = useState('');
  const [running, setRunning] = useState(false);
  if (!status || !map || !assets) return <p className="muted">불러오는 중…</p>;
  const hostOf = Object.fromEntries(assets.hosts.map((h) => [h.name, h]));
  const groups = {};
  assets.hosts.map((h) => h.name).sort().forEach((n) => { (groups[hostOf[n].group || '미분류'] ||= []).push(n); });
  const inGroup = (host) => !group || (hostOf[host] && (hostOf[host].group || '미분류') === group);

  const probs = [];
  for (const n of Object.keys(hostOf).sort()) {
    const h = status.hosts[n];
    if (inGroup(n) && h && !['ok', 'external'].includes(h.status)) {
      const w = sshWord(h);
      probs.push({ sev: ['fail', 'auth_blocked'].includes(h.status) ? 'fail' : 'warn', host: n, who: n, sub: h.ip,
        word: w.cls === 'ok' ? '좀비 프로세스' : w.text, what: (h.reasons || []).join(', ') });
    }
  }
  for (const [sid, v] of Object.entries(status.services)) {
    if (['warn', 'fail'].includes(v.status) && inGroup(v.host)) probs.push({ sev: v.status, host: v.host, who: sid, sub: v.host, word: svcWord(v).text, what: (v.reasons || []).join(', ') });
  }
  for (const e of map.edges) {
    const node = map.nodes.find((x) => x.id === e.src);
    if (e.state === 'broken' && (!group || (node && node.group === group))) probs.push({ sev: 'fail', host: node && node.host, who: `${e.src} → ${e.dst}`, sub: '연결', word: edgeWord(e).text, what: e.reason });
  }
  probs.sort((a, b) => RANK[b.sev] - RANK[a.sev]);

  const run = async () => {
    setRunning(true);
    try { await api('POST', '/api/status/run', {}); await reload(); } catch (e) { if (!(e instanceof Locked)) alert(e.message); }
    finally { setRunning(false); }
  };
  return (
    <section>
      <div className="view-head">
        <div><h2>현황</h2><p className="sub">{status.ts ? `${fmtTime(status.ts)} 점검, 5분마다 자동` : '아직 점검 결과가 없습니다.'}</p></div>
        <div className="actions">
          <label className="inline-label">업무 <select value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">전체</option>{Object.keys(groups).sort().map((g) => <option key={g}>{g}</option>)}</select></label>
          <button className="primary" onClick={run} disabled={running}>{running ? '점검 중…' : '지금 점검'}</button>
        </div>
      </div>
      <Setup assets={assets.hosts.length} />
      <div className="problems">
        <h3>지금 문제 <span className="muted">{probs.length || ''}</span></h3>
        {probs.length ? probs.map((p, i) => (
          <div key={i} className={`prob ${p.sev}`} tabIndex={0} onClick={() => p.host && open({ type: 'host', host: p.host })}
            onKeyDown={(e) => e.key === 'Enter' && p.host && open({ type: 'host', host: p.host })}>
            <span className="bar" /><div className="who">{p.who}<small>{p.sub}</small></div><div className="what">{p.what || '-'}</div><span className="pword">{p.word}</span>
          </div>)) : <div className={status.ts ? 'all-ok' : 'empty'}>{status.ts ? '장애·경고 없음' : '점검 결과가 없습니다. "지금 점검"을 누르세요.'}</div>}
      </div>
      <div className="legend-strip" aria-hidden="true">
        <span>표시등 순서 <b>1</b> SSH 접속 <b>2</b> 서비스 <b>3</b> 연결</span>
        <span className="sep"><span><i className="lamp ok" />정상</span><span><i className="lamp part" />정상, 일부만 확인</span>
          <span><i className="lamp idle" />미확인·없음</span><span><i className="lamp warn" />경고</span><span><i className="lamp fail" />장애</span></span>
      </div>
      {Object.keys(groups).sort().filter((g) => !group || g === group).map((g) => {
        const ns = groups[g];
        const sig = Object.fromEntries(ns.map((n) => [n, signals(n, status, map)]));
        const bad = ns.filter((n) => ['fail', 'warn'].includes(sig[n].overall.cls)).length;
        return (
          <div className="rack" key={g}>
            <div className="g">{g}<small>{ns.length}대{bad > 0 && <> <span className="bad">문제 {bad}</span></>}</small></div>
            <div className="tiles">{ns.map((n) => {
              const s = sig[n];
              return (
                <button key={n} className={`tile ${s.overall.cls}`} onClick={() => open({ type: 'host', host: n })}
                  title={`SSH ${s.ssh.text} / 서비스 ${s.svc.text} / 연결 ${s.conn.text}`}>
                  <b>{n}</b>
                  <span className="signals"><i className={`lamp ${s.ssh.cls}`} /><i className={`lamp ${s.svc.text === '정상(기본 확인)' ? 'part' : s.svc.cls}`} /><i className={`lamp ${s.conn.cls}`} /></span>
                  <span className="ip">{hostOf[n].ip}</span><span className="word">{['fail', 'warn'].includes(s.overall.cls) ? s.overall.text : ''}</span>
                </button>);
            })}</div>
          </div>);
      })}
      {!assets.hosts.length && <div className="empty"><b>자산이 없습니다.</b> 자산 화면에서 서버를 추가하세요.</div>}
    </section>
  );
}
