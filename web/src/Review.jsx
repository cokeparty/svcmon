import { useEffect, useState } from 'react';
import { api, fmtShort } from './api.js';
import Grid from './Grid.jsx';

export default function Review({ assets, reload, open }) {
  const [r, setR] = useState(null);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [srcPick, setSrcPick] = useState({});
  const load = () => api('GET', '/api/review').then(setR).catch(() => {});
  useEffect(() => { load(); }, [assets]);
  if (!r) return <p className="muted">불러오는 중…</p>;

  const ignore = async (key) => { await api('POST', '/api/review/ignore', { key }); load(); reload(); };
  const addConn = async (c) => {
    const src = srcPick[c.key] || c.candidates[0];
    const doc = assets.services.find((x) => x.id === src) || {};
    try {
      await api('POST', '/api/assets', { services: [{ id: src, connects_to: [...(doc.connects_to || []), c.dst] }] });
      setMsg(`${src} → ${c.dst} 연결을 자산에 넣었습니다.`); reload();
    } catch (e) { setMsg(e.message); }
  };
  const runBtn = async (path, label) => {
    setBusy(true); setMsg(`${label} 중…`);
    try { await api('POST', path, {}); setMsg(`${label}을(를) 마쳤습니다.`); load(); reload(); } catch (e) { setMsg(e.message); } finally { setBusy(false); }
  };
  const svcCols = [
    { field: 'host', headerName: '서버', width: 130, cellRenderer: (p) => <b>{p.value}</b> },
    { field: 'type', headerName: '종류', width: 100 },
    { field: 'home', headerName: '경로', flex: 1, cellClass: 'cell-mono', valueFormatter: (p) => p.value || '-' },
    { headerName: '포트', colId: 'ports', width: 100, cellClass: 'cell-mono', valueGetter: (p) => (p.data.ports || []).join(', ') || '-' },
    { headerName: '찾은 시각', colId: 'ts', width: 120, valueGetter: (p) => fmtShort(p.data.ts) },
    { headerName: '', colId: 'act', width: 190, sortable: false, filter: false, cellRenderer: (p) => (
      <span className="cell-btns">
        <button className="primary" onClick={() => open({ type: 'edit', kind: 'services', doc: null, prefill: { id: p.data.id, host: p.data.host, type: p.data.type, home: p.data.home, ports: p.data.ports } })}>자산에 추가</button>
        <button className="ghost" onClick={() => ignore(p.data.key)}>무시</button></span>) },
  ];
  const connCols = [
    { headerName: '출발', colId: 'src', width: 160, valueGetter: (p) => p.data.src.replace('host:', ''), cellRenderer: (p) => <><b>{p.value}</b>{p.data.src.startsWith('host:') && <span className="cell-muted"> (서버)</span>}</> },
    { field: 'dst', headerName: '목적지', width: 170, cellRenderer: (p) => <b>→ {p.value}</b> },
    { field: 'why', headerName: '근거', flex: 1, tooltipField: 'why' },
    { headerName: '출발 서비스', colId: 'pick', width: 170, sortable: false, filter: false, cellRenderer: (p) => (p.data.candidates.length > 1
      ? <select defaultValue={p.data.candidates[0]} onChange={(e) => setSrcPick((s) => ({ ...s, [p.data.key]: e.target.value }))}>{p.data.candidates.map((x) => <option key={x}>{x}</option>)}</select>
      : p.data.candidates[0]) },
    { headerName: '', colId: 'act', width: 170, sortable: false, filter: false, cellRenderer: (p) => (
      <span className="cell-btns"><button className="primary" onClick={() => addConn(p.data)}>연결 추가</button><button className="ghost" onClick={() => ignore(p.data.key)}>무시</button></span>) },
  ];
  const h = (n) => Math.min(60 + n * 28, 400);
  return (
    <section>
      <div className="view-head">
        <div><h2>발견</h2><p className="sub">실제 서버에서 보이는데 자산(운영자가 아는 목록)에 없는 것입니다. 확인하고 자산에 넣거나 무시하세요.</p></div>
        <div className="actions">
          <button className="ghost" disabled={busy} onClick={() => runBtn('/api/links/run', '연결 점검')}>연결 점검 실행</button>
          <button disabled={busy} onClick={() => runBtn('/api/discover', '서버 탐색')}>서버 탐색 실행</button>
        </div>
      </div>
      <p className="note" role="status">{msg}</p>
      <section className="rv"><h3>자산에 없는 서비스 <span className="n">{r.services.length || ''}</span></h3>
        <p className="sub">서버 탐색으로 찾은, 실제로 떠 있지만 자산에 없는 미들웨어입니다.</p>
        {r.services.length ? <Grid stateKey="review-svc" rows={r.services} columns={svcCols} getRowId={(d) => d.key} height={h(r.services.length)} />
          : <p className="empty">없습니다. 새로 깐 미들웨어를 찾으려면 "서버 탐색 실행"을 누르세요.</p>}</section>
      <section className="rv"><h3>자산에 없는 연결 <span className="n">{r.connections.length || ''}</span></h3>
        <p className="sub">실제 연결이 보이거나 설정 파일에 적혀 있는데 자산의 "연결 대상"에 없는 것입니다.</p>
        {r.connections.length ? <Grid stateKey="review-conn" rows={r.connections} columns={connCols} getRowId={(d) => d.key} height={h(r.connections.length)} />
          : <p className="empty">없습니다. "연결 점검 실행"을 누르면 실제 연결과 설정 파일을 다시 봅니다.</p>}</section>
      {r.unknown_targets.length > 0 && <section className="rv"><h3>자산에 없는 대상</h3>
        <p className="sub">설정 파일이 가리키는데 자산 어디에도 없는 주소입니다. 서버째 자산에 없는 경우가 많습니다.</p>
        <ul className="plain">{r.unknown_targets.map((u, i) => <li key={i}><b>{u.src}</b> → <span className="mono">{u.target}</span> <span className="muted">{u.from_file}</span></li>)}</ul></section>}
    </section>
  );
}
