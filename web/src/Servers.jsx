import { useMemo, useRef, useState } from 'react';
import { api, fmtShort } from './api.js';
import Grid from './Grid.jsx';
import { errText, signals } from './words.js';

const St = ({ w }) => <span className={`st ${w.cls}`}><i />{w.text}</span>;

function BulkAccount({ hosts, done }) {
  const [f, setF] = useState({ user: '', password: '', sudo_password: '' }), [msg, setMsg] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    try {
      await api('POST', '/api/hosts/account', { hosts, ...f });
      setMsg(`서버 ${hosts.length}대에 ${f.user} 계정을 넣었습니다.`);
      setF({ user: '', password: '', sudo_password: '' });
      done();
    } catch (x) { setMsg(x.message); }
  };
  return (
    <form className="bulk" onSubmit={submit} autoComplete="off">
      <span>고른 서버 {hosts.length}대에 계정 넣기</span>
      <input placeholder="사용자" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} required />
      <input type="password" placeholder="비밀번호" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required />
      <input type="password" placeholder="sudo 비밀번호(다를 때)" value={f.sudo_password} onChange={(e) => setF({ ...f, sudo_password: e.target.value })} />
      <button className="primary">계정 넣기</button>
      <span className="note">{msg}</span>
    </form>
  );
}

// 표 맨 아래 빈 줄: 이름과 IP만 넣으면 서버가 생긴다(OS는 첫 점검 때 자동 확인)
function NewServer({ reload, open }) {
  const [f, setF] = useState({ name: '', ip: '' }), [err, setErr] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    try {
      await api('POST', '/api/assets', { hosts: [{ name: f.name.trim(), ip: f.ip.trim() }] });
      await reload();
      open({ type: 'host', host: f.name.trim() });
      setF({ name: '', ip: '' });
    } catch (x) { setErr(((x.data && x.data.errors) || [x.message]).join(' / ')); }
  };
  return (
    <form className="newrow" onSubmit={submit} autoComplete="off">
      <span className="plus">+ 새 서버</span>
      <input placeholder="이름 (예: was01)" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required aria-label="새 서버 이름" />
      <input placeholder="IP" value={f.ip} onChange={(e) => setF({ ...f, ip: e.target.value })} required aria-label="새 서버 IP" />
      <button className="primary">추가</button>
      <span className="error">{err}</span>
    </form>
  );
}

export default function Servers({ assets, status, map, reload, open, panel }) {
  const [quick, setQuick] = useState('');
  const [sel, setSel] = useState([]);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const gridRef = useRef(null);
  const rows = useMemo(() => {
    if (!assets) return [];
    const by = {};
    assets.services.forEach((s) => (by[s.host] ||= []).push(s));
    return assets.hosts.map((h) => ({ ...h, svcs: by[h.name] || [], sig: signals(h.name, status, map) }));
  }, [assets, status, map]);
  if (!assets) return <p className="muted pad">불러오는 중…</p>;
  const cur = panel && panel.type === 'host' ? panel.host : null;
  const cols = [
    { headerName: '상태', colId: 'st', width: 142, valueGetter: (p) => p.data.sig.overall.text, cellRenderer: (p) => <St w={p.data.sig.overall} /> },
    { field: 'name', headerName: '이름', width: 140, cellRenderer: (p) => <b>{p.value}</b> },
    { field: 'ip', headerName: 'IP', width: 130 },
    { headerName: 'OS', colId: 'os', width: 190, valueGetter: (p) => (p.data.facts && p.data.facts.os) || p.data.os || '', valueFormatter: (p) => p.value || '자동 확인 전', tooltipValueGetter: (p) => p.value },
    { headerName: '서비스(포트)', colId: 'svcs', flex: 1, minWidth: 200,
      valueGetter: (p) => p.data.svcs.map((s) => `${s.type} ${(s.ports || []).join('/')}`).join(', '), tooltipValueGetter: (p) => p.value },
    { headerName: '접속 계정', colId: 'account', width: 120, valueGetter: (p) => (p.data.account ? p.data.account.user : ''),
      cellRenderer: (p) => (p.value ? <span>{p.value}{p.data.account.sudo ? ' +sudo' : ''}</span> : <span className="st warn"><i />없음</span>) },
    { headerName: '접속 시험', colId: 'test', width: 150, valueGetter: (p) => (p.data.cred_test ? errText(p.data.cred_test.result) : ''),
      cellRenderer: (p) => (p.data.cred_test ? <span className={p.data.cred_test.result === 'ok' ? '' : 'st fail'}>{p.value} <span className="cell-muted">{fmtShort(p.data.cred_test.ts)}</span></span> : <span className="cell-muted">안 함</span>) },
    { field: 'memo', headerName: '메모', width: 160, tooltipField: 'memo' },
  ];
  const versions = async () => {
    setBusy(true); setMsg('서버마다 OS·미들웨어 버전을 읽고 있습니다(서버는 바꾸지 않음)…');
    try { const r = await api('POST', '/api/facts/run', {}); setMsg(`서버 ${Object.keys(r.hosts).length}대의 버전을 읽었습니다.`); reload(); }
    catch (e) { setMsg(e.message); } finally { setBusy(false); }
  };
  return (
    <section className="view">
      <div className="top"><h1>서버</h1><span className="when">{assets.hosts.length}대. 한 줄에 서버 하나, 누르면 오른쪽에 계정·서비스·연결이 나옵니다</span>
        <span className="grow" />
        <input type="search" className="search" placeholder="모든 칼럼에서 찾기" value={quick} onChange={(e) => setQuick(e.target.value)} aria-label="찾기" />
        <button className="ghost" onClick={versions} disabled={busy} title="OS·톰캣·자바·웹서버 버전을 서버에서 읽어 옵니다. 자산은 바뀌지 않습니다.">버전 확인</button></div>
      <div className="pad-x">
        {(sel.length > 0 || msg) && <div className="toolbar">{sel.length > 0 && <BulkAccount hosts={sel.map((h) => h.name)} done={() => { reload(); gridRef.current && gridRef.current.deselectAll(); }} />}
          <span className="note">{msg}</span></div>}
        <Grid stateKey="servers" rows={rows} columns={cols} getRowId={(d) => d.name} onRowClick={(d) => open({ type: 'host', host: d.name })}
          selectable onSelect={setSel} quick={quick} gridRef={gridRef} height="calc(100vh - 196px)"
          selected={cur} rowClass={(p) => (p.data.sig.overall.cls === 'fail' ? 'row-fail' : p.data.sig.overall.cls === 'warn' ? 'row-warn' : '')} />
        <NewServer reload={reload} open={open} />
        <p className="hint">왼쪽 칸으로 여러 대를 고르면 같은 계정을 한 번에 넣을 수 있습니다. 머리의 ⇅ 단추로 엑셀처럼 값을 골라 거릅니다.</p>
      </div>
    </section>
  );
}
