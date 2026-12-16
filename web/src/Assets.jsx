import { useMemo, useRef, useState } from 'react';
import { api, fmtShort } from './api.js';
import Grid from './Grid.jsx';
import { errText, sshWord, svcWord } from './words.js';

const St = ({ w }) => <span className={`st ${w.cls}`}><i className={`lamp ${w.cls}`} />{w.text}</span>;
const list = (v) => (Array.isArray(v) ? v.join(', ') : v ?? '');
const KEY = { hosts: 'name', services: 'id', devices: 'id', domains: 'name' };
const TABS = [['hosts', '서버'], ['services', '서비스'], ['devices', '장비(L4·WAF)'], ['domains', '도메인']];

function columns(kind, svcByHost, status) {
  const b = (f) => ({ field: f, cellRenderer: (p) => <b>{p.value}</b> });
  if (kind === 'hosts') return [
    { ...b('name'), headerName: '이름', width: 130, pinned: 'left' },
    { field: 'ip', headerName: 'IP', width: 130, cellClass: 'cell-mono' },
    { headerName: 'OS·버전', colId: 'os', width: 230, valueGetter: (p) => (p.data.facts && p.data.facts.os) || p.data.os || '자동 확인 전', tooltipValueGetter: (p) => p.value },
    { field: 'group', headerName: '업무', width: 110 },
    { headerName: '접속 계정', colId: 'account', width: 120, valueGetter: (p) => (p.data.account ? p.data.account.user : ''),
      cellRenderer: (p) => (p.value ? <span className="cell-mono">{p.value}{p.data.account.sudo ? ' +sudo' : ''}</span> : <span className="st warn"><i className="lamp warn" />없음</span>) },
    { headerName: '접속 시험', colId: 'test', width: 150, valueGetter: (p) => (p.data.cred_test ? errText(p.data.cred_test.result) : ''),
      cellRenderer: (p) => (p.data.cred_test ? <span className={p.data.cred_test.result === 'ok' ? '' : 'st fail'}>{p.value} <span className="cell-muted">{fmtShort(p.data.cred_test.ts)}</span></span> : <span className="cell-muted">안 함</span>) },
    { headerName: '서비스', colId: 'svcs', width: 220, cellClass: 'cell-mono',
      valueGetter: (p) => (svcByHost[p.data.name] || []).map((s) => `${s.type}:${(s.ports || []).join('/')}${s.version ? ` ${s.version}` : ''}`).join(', '), tooltipValueGetter: (p) => p.value },
    { headerName: 'SSH', colId: 'ssh', width: 110, valueGetter: (p) => sshWord(p.data.status ? { status: p.data.status } : null).text,
      cellRenderer: (p) => <St w={sshWord(p.data.status ? { status: p.data.status } : null)} /> },
    { field: 'memo', headerName: '메모', flex: 1, minWidth: 140, tooltipField: 'memo' },
  ];
  if (kind === 'services') return [
    { ...b('id'), headerName: '이름', width: 160, pinned: 'left' },
    { field: 'host', headerName: '서버', width: 110 },
    { field: 'type', headerName: '종류', width: 90 },
    { headerName: '포트', colId: 'ports', width: 90, cellClass: 'cell-mono', valueGetter: (p) => list(p.data.ports) },
    { field: 'home', headerName: '경로', width: 170, cellClass: 'cell-mono', valueFormatter: (p) => p.value || (p.data.type === 'tomcat' ? '자동 확인 전' : '') },
    { field: 'version', headerName: '버전', width: 150, cellClass: 'cell-mono' },
    { field: 'purpose', headerName: '용도', width: 160 },
    { headerName: '연결 대상', colId: 'to', flex: 1, minWidth: 160, valueGetter: (p) => list(p.data.connects_to), tooltipValueGetter: (p) => p.value },
    { headerName: '상태', colId: 'st', width: 130, valueGetter: (p) => svcWord(status && status.services[p.data.id]).text,
      cellRenderer: (p) => <St w={svcWord(status && status.services[p.data.id])} /> },
  ];
  if (kind === 'devices') return [
    { ...b('id'), headerName: '이름', width: 160 },
    { field: 'type', headerName: '종류', width: 80, valueFormatter: (p) => (p.value || '').toUpperCase() },
    { headerName: '주소', colId: 'addr', width: 170, cellClass: 'cell-mono', valueGetter: (p) => p.data.vip || p.data.address },
    { headerName: '멤버', colId: 'members', flex: 1, valueGetter: (p) => list(p.data.members) },
    { headerName: '연결 대상', colId: 'to', flex: 1, valueGetter: (p) => list(p.data.connects_to) },
  ];
  return [
    { ...b('name'), headerName: '도메인', width: 220, cellClass: 'cell-mono' },
    { field: 'entry', headerName: '진입점', width: 150 },
    { headerName: '처리 WAS', colId: 'was', flex: 1, valueGetter: (p) => list(p.data.was) || '지정 안 됨' },
    { headerName: '기대 IP', colId: 'ip', width: 150, cellClass: 'cell-mono', valueGetter: (p) => list(p.data.expect_ip) },
    { field: 'url_path', headerName: '경로', width: 100 },
  ];
}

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
      <span>서버 {hosts.length}대</span>
      <input placeholder="사용자" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} required />
      <input type="password" placeholder="비밀번호" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required />
      <input type="password" placeholder="sudo 비번(다를 때)" value={f.sudo_password} onChange={(e) => setF({ ...f, sudo_password: e.target.value })} />
      <button className="primary">계정 넣기</button>
      <span className="note">{msg}</span>
    </form>
  );
}

export default function Assets({ assets, status, reload, open }) {
  const [kind, setKind] = useState('hosts');
  const [quick, setQuick] = useState('');
  const [sel, setSel] = useState([]);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const gridRef = useRef(null);
  const svcByHost = useMemo(() => {
    const m = {};
    (assets ? assets.services : []).forEach((s) => (m[s.host] ||= []).push(s));
    return m;
  }, [assets]);
  if (!assets) return <p className="muted">불러오는 중…</p>;
  const cols = columns(kind, svcByHost, status);
  const rowClass = (p) => {
    const st = kind === 'hosts' ? p.data.overall : kind === 'services' ? p.data.status : '';
    return st === 'fail' ? 'row-fail' : st === 'warn' ? 'row-warn' : '';
  };
  const click = (d) => {
    if (kind === 'hosts') open({ type: 'host', host: d.name });
    else if (kind === 'services') open({ type: 'host', host: d.host, focus: d.id });
    else open({ type: 'edit', kind, doc: d });
  };
  const versions = async () => {
    setBusy(true); setMsg('서버마다 OS·미들웨어 버전을 읽고 있습니다(서버는 바꾸지 않음)…');
    try { const r = await api('POST', '/api/facts/run', {}); setMsg(`서버 ${Object.keys(r.hosts).length}대의 버전을 읽었습니다.`); reload(); }
    catch (e) { setMsg(e.message); } finally { setBusy(false); }
  };
  return (
    <section>
      <div className="view-head">
        <div><h2>자산</h2><p className="sub">운영자가 아는 목록입니다. 점검·지도·진단은 이 목록을 기준으로 합니다.</p></div>
        <div className="actions">
          <button className="ghost" onClick={versions} disabled={busy} title="OS·톰캣·자바·웹서버 버전을 서버에서 읽어 옵니다. 자산은 바뀌지 않습니다.">버전 확인</button>
          <button className="primary" onClick={() => open({ type: 'edit', kind, doc: null })}>추가</button>
        </div>
      </div>
      <div className="subtabs" role="tablist">
        {TABS.map(([k, t]) => <button key={k} role="tab" className={kind === k ? 'on' : ''} onClick={() => { setKind(k); setSel([]); }}>{t} <span className="cell-muted">{(assets[k] || []).length}</span></button>)}
      </div>
      <div className="toolbar">
        <input type="search" placeholder="모든 칼럼에서 찾기" value={quick} onChange={(e) => setQuick(e.target.value)} aria-label="찾기" />
        {kind === 'hosts' && sel.length > 0 && <BulkAccount hosts={sel.map((h) => h.name)} done={() => { reload(); gridRef.current && gridRef.current.deselectAll(); }} />}
        <span className="grow" />
        <span className="note">{msg}</span>
      </div>
      <Grid key={kind} stateKey={`assets-${kind}`} rows={assets[kind] || []} columns={cols} getRowId={(d) => String(d[KEY[kind]])}
        onRowClick={click} selectable={kind === 'hosts'} onSelect={setSel} rowClass={rowClass} quick={quick} gridRef={gridRef} />
      {kind === 'hosts' && <p className="hint" style={{ marginTop: 8 }}>왼쪽 칸으로 여러 대를 고르면 계정을 한 번에 넣을 수 있습니다. 행을 누르면 그 서버의 계정·서비스·연결이 나옵니다.</p>}
    </section>
  );
}
