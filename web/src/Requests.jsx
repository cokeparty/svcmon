import { useEffect, useState } from 'react';
import { api, fmtTime } from './api.js';
import Grid from './Grid.jsx';

function Pending({ r, done }) {
  const [pw, setPw] = useState(''), [note, setNote] = useState(''), [busy, setBusy] = useState(false);
  const approve = async (e) => {
    e.preventDefault();
    setBusy(true); setNote('실행 중입니다. 조치는 최대 1분 걸립니다…');
    try {
      const x = await api('POST', `/api/requests/${r.id}/approve`, { password: pw });
      setNote('실행했습니다: ' + Object.entries(x.results).map(([h, v]) => `${h} ${v.ok && v.exit === 0 ? '성공' : '실패'}`).join(', '));
      setPw(''); setTimeout(done, 1500);
    } catch (x) { setNote(x.message); setBusy(false); }
  };
  const reject = async () => { try { await api('POST', `/api/requests/${r.id}/reject`, {}); done(); } catch (x) { setNote(x.message); } };
  return (
    <form className="req card-form" onSubmit={approve} autoComplete="off">
      <h3>요청 #{r.id} <span className="muted">{fmtTime(r.ts)}, {r.actor}</span></h3>
      <dl className="kv"><dt>대상</dt><dd>{r.targets.join(', ')}</dd><dt>권한</dt><dd>{r.sudo ? <b>sudo(관리자 권한)</b> : '일반 계정'}</dd><dt>종류</dt><dd>{r.script_name}</dd></dl>
      <pre className="script">{r.script_text}</pre>
      <label>마스터 비밀번호<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
      <div className="actions"><button type="submit" className="primary" disabled={busy}>승인하고 실행</button><button type="button" className="ghost" onClick={reject}>거절</button></div>
      <p className="note" role="status">{note}</p>
    </form>
  );
}

export default function Requests({ reload }) {
  const [all, setAll] = useState(null);
  const load = () => { api('GET', '/api/requests').then((d) => setAll(d.requests)).catch(() => {}); reload(); };
  useEffect(() => { api('GET', '/api/requests').then((d) => setAll(d.requests)).catch(() => {}); }, []);
  if (!all) return <p className="muted">불러오는 중…</p>;
  const pending = all.filter((r) => r.status === 'pending');
  const done = all.filter((r) => r.status !== 'pending');
  const cols = [
    { field: 'id', headerName: '#', width: 70 },
    { headerName: '시각', colId: 'ts', width: 170, valueGetter: (p) => fmtTime(p.data.ts) },
    { headerName: '대상', colId: 'targets', width: 200, valueGetter: (p) => p.data.targets.join(', ') },
    { field: 'script_name', headerName: '종류', width: 130 },
    { headerName: '상태', colId: 'st', width: 100, valueGetter: (p) => ({ done: '실행됨', rejected: '거절됨' }[p.data.status] || p.data.status) },
    { headerName: '결과', colId: 'res', flex: 1, valueGetter: (p) => (p.data.result ? Object.entries(p.data.result).map(([h, x]) => `${h}: ${x.ok && x.exit === 0 ? '성공' : '실패'}`).join(', ') : '') },
  ];
  return (
    <section>
      <div className="view-head"><div><h2>승인 대기</h2><p className="sub">AI·명령줄이 요청한 실행입니다. 내용을 읽고 마스터 비밀번호로 승인합니다.</p></div></div>
      <div className="req">{pending.length ? pending.map((r) => <Pending key={r.id} r={r} done={load} />) : <p className="muted">승인을 기다리는 요청이 없습니다.</p>}</div>
      {done.length > 0 && <><h3 style={{ margin: '26px 0 8px' }}>처리한 요청</h3><Grid stateKey="requests" rows={done} columns={cols} getRowId={(d) => String(d.id)} height={Math.min(60 + done.length * 28, 420)} /></>}
    </section>
  );
}
