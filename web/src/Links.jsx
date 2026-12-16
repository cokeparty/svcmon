import { useMemo, useState } from 'react';
import { api, Locked } from './api.js';
import Grid from './Grid.jsx';
import { edgeWord } from './words.js';

// 연결 = 서비스(또는 L4·WAF)의 "연결 대상". 여기서 한 줄씩 넣고 지운다
async function setLink(assets, src, dst, add) {
  const s = assets.services.find((x) => x.id === src);
  const d = assets.devices.find((x) => x.id === src);
  const doc = s || d;
  if (!doc) throw new Error(`${src}는 자산에 없습니다.`);
  const kind = s ? 'services' : 'devices';
  const item = { id: src };
  const to = doc.connects_to || [];
  if (add) item.connects_to = [...to.filter((x) => x !== dst), dst];
  else {
    item.connects_to = to.filter((x) => x !== dst);
    if (d && (d.members || []).includes(dst)) item.members = d.members.filter((x) => x !== dst);
  }
  await api('POST', '/api/assets', { [kind]: [item] });
}

function NewLink({ assets, reload }) {
  const [f, setF] = useState({ src: '', dst: '' }), [err, setErr] = useState('');
  const nodes = [...assets.services.map((s) => [s.id, `${s.id} (${s.host}, ${s.type} ${(s.ports || []).join('/')})`]), ...assets.devices.map((d) => [d.id, `${d.id} (${(d.type || '').toUpperCase()})`])];
  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    try { await setLink(assets, f.src, f.dst, true); await reload(); setF({ src: '', dst: '' }); }
    catch (x) { setErr(((x.data && x.data.errors) || [x.message]).join(' / ')); }
  };
  return (
    <form className="newrow" onSubmit={submit}>
      <span className="plus">+ 새 연결</span>
      <select value={f.src} onChange={(e) => setF({ ...f, src: e.target.value })} required aria-label="출발"><option value="">출발 서비스</option>{nodes.map(([id, t]) => <option key={id} value={id}>{t}</option>)}</select>
      <span className="arrow">→</span>
      <select value={f.dst} onChange={(e) => setF({ ...f, dst: e.target.value })} required aria-label="도착"><option value="">도착 서비스</option>{nodes.filter(([id]) => id !== f.src).map(([id, t]) => <option key={id} value={id}>{t}</option>)}</select>
      <button className="primary">추가</button>
      <span className="error">{err}</span>
    </form>
  );
}

export default function Links({ assets, map, reload, open, panel }) {
  const [quick, setQuick] = useState('');
  const [running, setRunning] = useState(false);
  const node = useMemo(() => Object.fromEntries((map ? map.nodes : []).map((n) => [n.id, n])), [map]);
  if (!assets || !map) return <p className="muted pad">불러오는 중…</p>;
  const rows = map.edges.map((e) => ({ ...e, key: `${e.src}>${e.dst}` }));
  const cur = panel && panel.type === 'edge' ? `${panel.edge.src}>${panel.edge.dst}` : null;
  const name = (id) => id.replace(/^host:/, '');
  const del = async (e) => {
    if (!confirm(`${e.src} → ${e.dst} 연결을 자산에서 지울까요? 서버에는 아무것도 하지 않습니다.`)) return;
    try { await setLink(assets, e.src, e.dst, false); reload(); } catch (x) { alert(((x.data && x.data.errors) || [x.message]).join('\n')); }
  };
  const add = async (e) => { try { await setLink(assets, e.src, e.dst, true); reload(); } catch (x) { alert(((x.data && x.data.errors) || [x.message]).join('\n')); } };
  const runLinks = async () => {
    setRunning(true);
    try { await api('POST', '/api/links/run', {}); await reload(); } catch (x) { if (!(x instanceof Locked)) alert(x.message); }
    finally { setRunning(false); }
  };
  const cols = [
    { headerName: '상태', colId: 'st', width: 110, valueGetter: (p) => edgeWord(p.data).text, cellRenderer: (p) => { const w = edgeWord(p.data); return <span className={`st ${w.cls}`}><i />{w.text}</span>; } },
    { headerName: '출발', colId: 'src', width: 170, valueGetter: (p) => name(p.data.src), cellRenderer: (p) => <b>{p.value}</b> },
    { headerName: '출발 서버', colId: 'sh', width: 110, valueGetter: (p) => (node[p.data.src] || {}).host || '' },
    { headerName: '도착', colId: 'dst', width: 170, valueGetter: (p) => p.data.dst, cellRenderer: (p) => <b>{p.value}</b> },
    { headerName: '도착 서버', colId: 'dh', width: 110, valueGetter: (p) => (node[p.data.dst] || {}).host || '' },
    { headerName: '도착 IP:포트', colId: 'dp', width: 150, valueGetter: (p) => { const n = node[p.data.dst]; return n ? `${n.ip}${(n.ports || []).length ? `:${n.ports.join('/')}` : ''}` : ''; } },
    { field: 'reason', headerName: '판정', flex: 1, minWidth: 180, tooltipField: 'reason' },
    { headerName: '자산', colId: 'decl', width: 96, valueGetter: (p) => (p.data.declared ? '등록됨' : '미등록') },
    { headerName: '', colId: 'act', width: 92, sortable: false, filter: false, cellRenderer: (p) => (p.data.declared
      ? <button className="link del" onClick={() => del(p.data)}>지우기</button>
      : !p.data.src.startsWith('host:') && <button className="link" onClick={() => add(p.data)}>등록</button>) },
  ];
  const broken = rows.filter((e) => e.state === 'broken').length;
  return (
    <section className="view">
      <div className="top"><h1>연결</h1><span className="when">{rows.length}개{broken ? `, 끊김 ${broken}` : ''}. 서비스에서 서비스로 가는 연결입니다</span>
        <span className="grow" />
        <input type="search" className="search" placeholder="모든 칼럼에서 찾기" value={quick} onChange={(e) => setQuick(e.target.value)} aria-label="찾기" />
        <button className="primary" onClick={runLinks} disabled={running}>{running ? '점검 중…' : '연결 점검'}</button></div>
      <div className="pad-x">
        <Grid stateKey="links" rows={rows} columns={cols} getRowId={(d) => d.key} quick={quick} height="calc(100vh - 196px)"
          onRowClick={(d) => open({ type: 'edge', edge: d })} selected={cur} rowClass={(p) => (p.data.state === 'broken' ? 'row-fail' : '')} />
        <NewLink assets={assets} reload={reload} />
        <p className="hint">"미등록"은 실제로 연결이 보이는데 자산에 없는 것입니다. "등록"을 누르면 자산에 넣습니다.</p>
      </div>
    </section>
  );
}
