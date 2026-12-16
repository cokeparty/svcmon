import { useEffect, useState } from 'react';
import { api, fmtShort, fmtTime, Locked } from './api.js';
import { KIND_TEXT } from './words.js';

function Result({ r }) {
  const cause = r.cause ? r.cause.node : null;
  return (
    <>
      <div className={`verdict ${r.cause ? 'fail' : 'ok'}`}>
        {r.cause ? <><b>원인 후보: {r.cause.node} ({KIND_TEXT[r.cause.kind] || r.cause.kind})</b><p>{r.cause.summary}</p></> : <b>끊긴 구간을 찾지 못했습니다.</b>}
        <p className="muted">{r.secs}초, {r.scoped ? '처리 WAS 경로만 점검' : '처리 WAS가 지정되지 않아 연결된 전체를 점검(자산의 도메인 탭에서 지정하면 범위가 좁아짐)'}</p>
      </div>
      <ol className="chain">{r.steps.map((s, i) => (
        <li key={i} className={`${s.status}${s.node === cause ? ' cause' : ''}`}>
          <details open={s.status !== 'ok'}>
            <summary><span className="mark" aria-label={s.status} /><span className="k">{KIND_TEXT[s.kind] || s.kind}</span> <b>{s.node}</b> <span className="muted">{s.summary}</span></summary>
            {s.evidence.length > 0 && <ul>{s.evidence.map((x, j) => (x.startsWith('확인 명령: ')
              ? <li key={j}>확인 명령: <code className="fwcmd">{x.slice(7)}</code></li> : <li key={j}>{x}</li>))}</ul>}
          </details>
        </li>))}</ol>
    </>
  );
}

export default function Domains() {
  const [list, setList] = useState([]);
  const [sel, setSel] = useState(null);
  const [last, setLast] = useState(null);
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState('');
  const load = () => api('GET', '/api/domains').then((d) => setList(d.domains)).catch(() => {});
  useEffect(() => { load(); }, []);
  const pick = async (name) => {
    setSel(name); setErr('');
    setLast(await api('GET', `/api/diagnose?domain=${encodeURIComponent(name)}`).catch(() => null));
  };
  const run = async () => {
    setRunning(true); setErr('');
    try { const r = await api('POST', '/api/diagnose', { domain: sel }); setLast({ result: r, ts: Date.now() / 1000 }); load(); }
    catch (e) { if (!(e instanceof Locked)) setErr(e.message); }
    finally { setRunning(false); }
  };
  return (
    <section>
      <div className="view-head"><div><h2>도메인</h2><p className="sub">DNS부터 DB까지 구간마다 점검해 처음 끊긴 곳을 짚습니다.</p></div></div>
      <div className="split">
        <ul className="dom-list">
          {list.map((x) => {
            const cls = x.last ? (x.last.status === 'fail' ? 'fail' : 'ok') : 'idle';
            return (
              <li key={x.name}><button className={x.name === sel ? 'on' : ''} onClick={() => pick(x.name)}>
                <b>{x.name}</b><small>처리 WAS {x.was.length ? x.was.join(', ') : '지정 안 됨'}</small>
                <span><span className={`st ${cls}`}><i className={`lamp ${cls}`} />{x.last ? (x.last.status === 'fail' ? '원인 있음' : '끊긴 곳 없음') : '진단 안 함'}</span> <small>{x.last ? fmtShort(x.last.ts) : ''}</small></span>
                {x.last && x.last.cause_node && <small className="cause" title={x.last.cause_summary}>원인 {x.last.cause_node}</small>}
              </button></li>);
          })}
          {!list.length && <li className="empty"><b>도메인이 없습니다.</b> 자산 화면의 도메인 탭에서 추가하세요.</li>}
        </ul>
        <div className="diag-out">
          {!sel ? <p className="muted">왼쪽에서 도메인을 고르세요.</p> : (
            <>
              <div className="actions" style={{ marginBottom: 12 }}>
                <button className="primary" onClick={run} disabled={running}>{running ? '진단 중…' : '진단 실행'}</button>
                <span className="muted">{last && last.result ? `지난 진단 ${fmtTime(last.ts)}.` : '아직 진단하지 않았습니다.'} 진단은 최대 60초 걸립니다.</span>
              </div>
              {err && <p className="error">{err}</p>}
              {running ? <p className="muted">구간마다 점검하고 있습니다.</p> : last && last.result && <Result r={last.result} />}
            </>)}
        </div>
      </div>
    </section>
  );
}
