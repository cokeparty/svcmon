import { useMemo, useState } from 'react';
import Grid from './Grid.jsx';
import { bizRows } from './words.js';
import { bizPaths } from './Status.jsx';

// 회사 서비스 표와 같은 칼럼. WAS나 DB가 2대 이상이면 같은 서비스가 여러 줄로 나온다
export default function Services({ assets, status, map, open, panel }) {
  const [quick, setQuick] = useState('');
  const rows = useMemo(() => (assets ? bizRows(assets) : []), [assets]);
  const word = useMemo(() => (assets && status && map ? Object.fromEntries(bizPaths(assets, status, map).map((x) => [x.name, x.word])) : {}), [assets, status, map]);
  if (!assets) return <p className="muted pad">불러오는 중…</p>;
  const cur = panel && panel.type === 'biz' ? panel.name : null;
  const c = (field, headerName, width, extra) => ({ field, headerName, width, ...extra });
  const cols = [
    c('no', 'No', 70, { type: 'numericColumn' }),
    c('title', '서비스명', 150, { cellRenderer: (p) => <b>{p.value}</b> }),
    c('name', '도메인', 190),
    c('env', '환경', 70),
    c('wasN', 'WAS 대수', 100, { type: 'numericColumn' }),
    c('dbN', 'DB 대수', 94, { type: 'numericColumn' }),
    c('webN', 'WEB 수', 90, { type: 'numericColumn' }),
    c('web', 'WEB', 230, { tooltipField: 'web' }),
    c('wasHost', 'WAS 호스트', 140),
    c('wasIp', 'WAS IP', 120),
    c('wasPort', 'WAS 포트', 80),
    c('wasEngine', 'WAS 엔진', 130),
    c('dbHost', 'DB 호스트', 130),
    c('dbName', 'DB명', 90),
    c('dbIp', 'DB IP', 120),
    c('dbPort', 'DB 포트', 76),
    c('dbEngine', 'DB 엔진', 110),
    { headerName: '상태', colId: 'st', width: 140, valueGetter: (p) => (word[p.data.name] || {}).text || '',
      cellRenderer: (p) => { const w = word[p.data.name]; return w ? <span className={`st ${w.cls}`}><i />{w.text}</span> : null; } },
  ];
  const n = assets.domains.length;
  return (
    <section className="view">
      <div className="top"><h1>서비스</h1><span className="when">{n}개, 표 {rows.length}줄. WAS·DB가 여러 대면 한 서비스가 여러 줄입니다</span>
        <span className="grow" />
        <input type="search" className="search" placeholder="모든 칼럼에서 찾기" value={quick} onChange={(e) => setQuick(e.target.value)} aria-label="찾기" />
        <button className="primary" onClick={() => open({ type: 'biz', name: null })}>+ 새 서비스</button></div>
      <div className="pad-x">
        <Grid stateKey="services-biz" rows={rows} columns={cols} getRowId={(d) => d.key} quick={quick} height="calc(100vh - 150px)"
          onRowClick={(d) => open({ type: 'biz', name: d.name })} selected={cur} rowClass={(p) => (p.data.name === cur ? 'row-sel' : '')} />
        <p className="hint">WEB·WAS·DB 칸은 서버와 연결에서 채워집니다. 줄을 누르면 서비스명·도메인·환경과 처리 WAS를 고치고, 도메인 진단을 돌릴 수 있습니다.</p>
      </div>
    </section>
  );
}
