import { useEffect, useState } from 'react';
import { api, fmtHM, fmtTime, Locked } from './api.js';
import { DB_TYPES, KIND_TEXT, bizRows, edgeWord, errText, role, signals, svcWord } from './words.js';

const St = ({ w }) => <span className={`st ${w.cls}`}><i />{w.text}</span>;
const STW = { ok: '정상', warn: '경고', fail: '장애', unknown: '미확인', nocred: '계정 없음', hostkey_changed: '호스트 키 변경', external: '외부 확인', auth_blocked: '인증 차단' };
const OSES = ['', 'linux', 'solaris10', 'windows'];
const SVC_TYPES = ['tomcat', 'python', 'nginx', 'apache', 'iis', 'postgres', 'oracle', 'tibero'];
const errs = (x) => ((x.data && x.data.errors) || [x.message]).join(' / ');

function Events({ target }) {
  const [ev, setEv] = useState(null);
  useEffect(() => { api('GET', `/api/events?target=${encodeURIComponent(target)}&limit=20`).then((r) => setEv(r.events)).catch(() => setEv([])); }, [target]);
  if (!ev) return null;
  if (!ev.length) return <p className="muted">상태 변화 기록이 없습니다.</p>;
  return <div className="tl">{[...ev].reverse().slice(0, 8).map((x) => <div key={x.id}><time>{fmtHM(x.ts)}</time><span className={x.new === 'fail' ? 'f' : ''}>{STW[x.old] || '처음'} → {STW[x.new] || x.new}</span></div>)}</div>;
}

// 서버 계정: 겉으로는 서버에 붙어 있고, 금고 항목은 서버가 알아서 정한다
function Account({ host, account, test, reload }) {
  const [f, setF] = useState({ user: account ? account.user : '', password: '', sudo_password: '' }), [msg, setMsg] = useState('');
  const save = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/hosts/account', { hosts: [host], ...f }); setMsg('저장했습니다.'); setF({ ...f, password: '', sudo_password: '' }); reload(); }
    catch (x) { setMsg(x.message); }
  };
  const run = async () => {
    setMsg('접속해 보는 중…');
    try { const r = await api('POST', '/api/hosts/test', { host }); setMsg(r.result === 'ok' ? '✓ 접속 성공' : `접속 실패: ${errText(r.result)}`); reload(); }
    catch (x) { setMsg(x.message); }
  };
  return (
    <form className="acct" onSubmit={save} autoComplete="off">
      <div className="row3">
        <label>사용자<input value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} required /></label>
        <label>비밀번호<input type="password" placeholder={account && account.has_password ? '저장됨' : ''} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
        <label>sudo 비밀번호<input type="password" placeholder={account && account.sudo ? '저장됨' : '다를 때만'} value={f.sudo_password} onChange={(e) => setF({ ...f, sudo_password: e.target.value })} /></label>
      </div>
      <div className="btns"><button className="primary sm">계정 저장</button><button type="button" className="ghost sm" onClick={run} disabled={!account}>연결 시험</button>
        <span className={`note${test && test.result === 'ok' && !msg ? ' okline' : ''}`}>{msg || (test ? `${test.result === 'ok' ? '✓ ' : ''}${fmtTime(test.ts)} 접속 시험 ${errText(test.result)}` : account ? '' : '계정을 넣어야 점검할 수 있습니다.')}</span></div>
    </form>
  );
}

function DbAccount({ sid, account, reload }) {
  const [f, setF] = useState({ user: account ? account.user : '', password: '' }), [msg, setMsg] = useState('');
  const save = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/services/account', { service: sid, ...f }); setMsg('저장했습니다.'); setF({ ...f, password: '' }); reload(); }
    catch (x) { setMsg(x.message); }
  };
  return (
    <form className="acct" onSubmit={save} autoComplete="off">
      <div className="row3">
        <label>DB 사용자<input value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} required /></label>
        <label>DB 비밀번호<input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
        <div style={{ alignSelf: 'end' }}><button className="ghost sm">DB 계정 저장</button></div>
      </div>
      <span className="note">{msg}</span>
    </form>
  );
}

// 서비스 한 줄을 펼친 내용: 확인한 항목, 사유, 조치
function SvcDetail({ s, v, reload, edit }) {
  const [out, setOut] = useState('');
  const act = async () => {
    if (!confirm(`${s.id}의 중복 톰캣을 정리할까요? 포트를 쥐지 않은 쪽을 종료합니다.`)) return;
    try {
      const r = await api('POST', '/api/act', { action: v.action, service: s.id });
      const how = { TERM: '정상 종료', KILL: '강제 종료', gone: '이미 없음', mismatch: '명령줄이 달라 건너뜀' };
      setOut(r.status === 'done' ? '처리 결과: ' + (r.detail.killed.map(([pid, hw]) => `PID ${pid} ${how[hw] || hw}`).join(', ') || '기록 없음')
        : r.status === 'pending' ? `승인 대기 #${r.detail.request_id}로 넘겼습니다: ${r.detail.reason}` : `조치하지 않았습니다: ${r.detail.error || r.detail}`);
    } catch (x) { setOut(x.message); }
  };
  const db = async () => {
    setOut('DB에 접속하는 중…');
    try {
      const r = await api('POST', '/api/db/run', { service: s.id });
      setOut(r.login_ok ? `로그인 성공${r.sessions ? `, 세션 ${Object.values(r.sessions).reduce((a, b) => a + b, 0)}개` : ''}${r.lock_waits ? `, 락 대기 ${r.lock_waits}건` : ''}` : `실패: ${r.error}`);
    } catch (x) { setOut(x.message); }
  };
  return (
    <div className="svc-detail">
      <div className="meta">{s.version || s.type}{s.home ? `, ${s.home}` : ''}{v && v.pids && v.pids.length ? `, PID ${v.pids.join(', ')}` : ''}{s.purpose ? `, ${s.purpose}` : ''}</div>
      <div className="chips">{[['process', '프로세스'], ['port', '포트'], ['health', '헬스 URL']].map(([k, t]) => <span key={k} className={`chip${v && (v.verified || []).includes(k) ? ' on' : ''}`}>{v && (v.verified || []).includes(k) ? '✓ ' : ''}{t}</span>)}</div>
      {v && (v.reasons || []).length > 0 && <ul className="ev">{v.reasons.map((r, i) => <li key={i} className="n">{r}</li>)}</ul>}
      <div className="btns">
        {v && v.action && <button className="danger sm" onClick={act}>중복 톰캣 정리</button>}
        {DB_TYPES.includes(s.type) && <button className="ghost sm" onClick={db}>DB 점검</button>}
        <button className="ghost sm" onClick={edit}>서비스 수정</button>
      </div>
      {DB_TYPES.includes(s.type) && <DbAccount sid={s.id} account={s.account} reload={reload} />}
      {out && <p className="note">{out}</p>}
    </div>
  );
}

// 서버 안에 서비스 넣기: 종류와 포트만 넣으면 이름은 "서버-종류"로 정한다
function NewSvc({ host, assets, reload }) {
  const [f, setF] = useState({ type: 'tomcat', port: '', id: '' }), [err, setErr] = useState('');
  const auto = () => { const b = `${host}-${f.type}`; return assets.services.some((s) => s.id === b) ? `${b}-${f.port || 'x'}` : b; };
  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    try {
      await api('POST', '/api/assets', { services: [{ id: f.id.trim() || auto(), host, type: f.type, ports: f.port ? [Number(f.port)] : null }] });
      setF({ type: f.type, port: '', id: '' }); reload();
    } catch (x) { setErr(errs(x)); }
  };
  return (
    <>
      <tr className="new"><td><input placeholder={auto()} value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} aria-label="새 서비스 이름" /></td>
        <td><select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })} aria-label="종류">{SVC_TYPES.map((t) => <option key={t}>{t}</option>)}</select></td>
        <td><input placeholder="포트" inputMode="numeric" value={f.port} onChange={(e) => setF({ ...f, port: e.target.value.replace(/\D/g, '') })} aria-label="포트" /></td>
        <td><button type="button" className="link" onClick={submit}>추가</button></td></tr>
      {err && <tr><td colSpan="4" className="error">{err}</td></tr>}
    </>
  );
}

function Host({ host, focus, status, map, assets, reload, open }) {
  const a = assets.hosts.find((h) => h.name === host);
  const [memo, setMemo] = useState(a ? a.memo || '' : ''), [mmsg, setMmsg] = useState('');
  const [openSvc, setOpenSvc] = useState(focus || null);
  useEffect(() => { setOpenSvc(focus || null); }, [focus]);
  if (!a) return <p className="muted">자산에 없는 서버입니다.</p>;
  const h = status && status.hosts[host];
  const sg = signals(host, status, map);
  const svcs = assets.services.filter((s) => s.host === host);
  const ids = new Set(svcs.map((s) => s.id));
  const node = Object.fromEntries((map ? map.nodes : []).map((n) => [n.id, n]));
  const saveMemo = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/assets', { hosts: [{ name: host, memo: memo || null }] }); setMmsg('저장했습니다.'); reload(); } catch (x) { setMmsg(x.message); }
  };
  const del = async () => {
    if (!confirm(`${host}와 그 안의 서비스 ${svcs.length}개를 자산에서 지울까요? 서버에는 아무것도 하지 않습니다.`)) return;
    try { await api('POST', '/api/assets', { services: svcs.map((s) => ({ id: s.id, _delete: true })), hosts: [{ name: host, _delete: true }] }); reload(); open(null); }
    catch (x) { alert(errs(x)); }
  };
  return (
    <>
      <div className="crumb">서버</div>
      <h2>{host}</h2>
      <div className="sub">{a.ip}, {(a.facts && a.facts.os) || a.os || 'OS는 첫 점검 때 확인'}{h && h.addrs && h.addrs.length > 1 ? `, 주소 ${h.addrs.join(' ')}` : ''}</div>
      <div className="signal-row">
        <div><small>SSH 접속</small><St w={sg.ssh} /></div><div><small>서비스</small><St w={sg.svc} /></div><div><small>연결</small><St w={sg.conn} /></div>
      </div>
      {h && (h.reasons || []).length > 0 && <ul className="ev">{h.reasons.map((r, i) => <li key={i} className="n">{r}</li>)}</ul>}
      <h3>접속 계정</h3>
      <Account key={host} host={host} account={a.account} test={a.cred_test} reload={reload} />
      <h3>서비스<span>{svcs.length}개</span></h3>
      <table className="y">
        <thead><tr><th>이름</th><th>종류</th><th>포트</th><th>상태</th></tr></thead>
        <tbody>
          {svcs.map((s) => {
            const v = status && status.services[s.id];
            return [
              <tr key={s.id} className={`click${openSvc === s.id ? ' on' : ''}`} onClick={() => setOpenSvc(openSvc === s.id ? null : s.id)}>
                <td><b>{s.id}</b></td><td>{s.type}{s.version ? ` ${String(s.version).replace(/^\D+/, '').split(' ')[0]}` : ''}</td><td>{(s.ports || []).join(', ')}</td><td><St w={svcWord(v)} /></td></tr>,
              openSvc === s.id && <tr key={`${s.id}-d`} className="detail"><td colSpan="4"><SvcDetail s={s} v={v} reload={reload} edit={() => open({ type: 'edit', kind: 'services', doc: s })} /></td></tr>];
          })}
          <NewSvc host={host} assets={assets} reload={reload} />
        </tbody>
      </table>
      <h3>연결<span>{sg.edges.length}개</span></h3>
      {sg.edges.length ? (
        <table className="y">
          <thead><tr><th>방향</th><th>상대</th><th>상태</th></tr></thead>
          <tbody>{sg.edges.map((e) => {
            const out = ids.has(e.src) || e.src === `host:${host}`;
            const other = out ? e.dst : e.src.replace('host:', '');
            const n = node[other];
            return (
              <tr key={`${e.src}>${e.dst}`} className="click" onClick={() => open({ type: 'edge', edge: e })} title={e.reason || ''}>
                <td className="mut">{out ? '나감' : '들어옴'}</td><td>{other}{n && n.ports && n.ports.length ? ` :${n.ports.join('/')}` : ''}</td><td><St w={edgeWord(e)} /></td></tr>);
          })}</tbody>
        </table>) : <p className="muted">등록된 연결이 없습니다. 연결 화면에서 넣습니다.</p>}
      <h3>메모</h3>
      <form className="memo-form" onSubmit={saveMemo}><input value={memo} maxLength={500} onChange={(e) => setMemo(e.target.value)} aria-label="메모" /><button className="ghost sm">저장</button></form>
      <p className="note">{mmsg}</p>
      <h3>상태 변화</h3><Events target={host} />
      <div className="btns" style={{ marginTop: 18 }}><button className="ghost sm" onClick={() => open({ type: 'edit', kind: 'hosts', doc: a })}>서버 정보 수정</button>
        <button className="danger sm" onClick={del}>서버 지우기</button></div>
    </>
  );
}

const VERDICT = {
  fw_open: '서버는 정상입니다. 둘 사이 네트워크 장비를 의심하세요.',
  fw_blocked: '대상 서버의 방화벽이 이 포트를 막고 있습니다.',
  not_listening: '대상 서비스가 이 포트에서 듣고 있지 않습니다.',
  loopback_only: '대상 서비스가 127.0.0.1에만 열려 있습니다.',
  fw_unknown: '대상 서버의 방화벽 상태를 확인하지 못했습니다.',
};

// 지금 문제 한 줄의 원인 설명
function Problem({ p, status, map, assets, reload, open }) {
  const [msg, setMsg] = useState('');
  const e = p.type === 'edge' ? map.edges.find((x) => x.src === p.edge.src && x.dst === p.edge.dst) || p.edge : null;
  const fw = e && e.fw;
  const v = p.type === 'svc' ? status.services[p.sid] : null;
  const h = p.type === 'host' ? status.hosts[p.host] : null;
  const doms = bizRows(assets).filter((r) => (e ? [r.wasId, r.dbId, ...r.webIds].includes(e.src) && [r.wasId, r.dbId, ...r.webIds].includes(e.dst)
    : [r.wasId, r.dbId, ...r.webIds].some((id) => id && (id === p.sid || (assets.services.find((s) => s.id === id) || {}).host === p.host))));
  const names = [...new Set(doms.map((r) => r.name))];
  const recheck = async () => {
    setMsg('다시 점검하는 중…');
    try { await api('POST', e ? '/api/links/run' : '/api/status/run', {}); await reload(); setMsg('다시 점검했습니다.'); }
    catch (x) { if (!(x instanceof Locked)) setMsg(x.message); }
  };
  const node = e && map.nodes.find((n) => n.id === e.dst);
  return (
    <>
      <div className="crumb">{names.length ? names.join(', ') : '지금 문제'}</div>
      <h2>{p.who}</h2>
      <div className="meta"><span className={`pill ${p.sev}`}>{p.word}</span>{status.ts ? `${fmtTime(status.ts)} 점검` : ''}</div>
      <div className={`verdict ${p.sev}`}>
        <b>{fw ? VERDICT[fw.verdict] || fw.text : p.type === 'host' ? `${p.host}에 접속하지 못했거나 서버에 이상이 있습니다.` : `${p.sid}: ${p.word}`}</b>
        <ul className="ev">
          {fw && fw.text && <li className="y">{fw.text}</li>}
          {e && <li className="n">{e.src}에서 {e.dst}{node && node.ports && node.ports.length ? `:${node.ports.join('/')}` : ''}로 접속: {e.reason || edgeWord(e).text}</li>}
          {v && (v.reasons || []).map((r, i) => <li key={i} className="n">{r}</li>)}
          {v && (v.verified || []).map((k) => <li key={k} className="y">{{ process: '프로세스 있음', port: '포트 LISTEN 확인', health: '헬스 URL 응답' }[k] || k}</li>)}
          {h && (h.reasons || []).map((r, i) => <li key={i} className="n">{r}</li>)}
        </ul>
      </div>
      {fw && fw.check_cmd && <><h3>확인 명령<span>대상 서버에서 실행</span></h3><pre>{fw.check_cmd}</pre></>}
      {fw && fw.evidence && fw.evidence.length > 0 && <details className="raw"><summary>서버에서 읽은 내용</summary><pre>{fw.evidence.join('\n')}</pre></details>}
      <div className="btns" style={{ marginTop: 16 }}>
        <button className="primary sm" onClick={recheck}>다시 점검</button>
        {p.host && <button className="ghost sm" onClick={() => open({ type: 'host', host: p.host, focus: p.sid })}>{p.host} 열기</button>}
        {names[0] && <button className="ghost sm" onClick={() => open({ type: 'biz', name: names[0] })}>서비스 진단</button>}
      </div>
      <p className="note">{msg}</p>
      {names.length > 0 && <><h3>영향받는 서비스</h3><ul className="plain">{names.map((n) => <li key={n}><button className="link" onClick={() => open({ type: 'biz', name: n })}>{n}</button></li>)}</ul></>}
      <h3>최근 변화</h3><Events target={p.sid || p.host} />
    </>
  );
}

function Result({ r }) {
  const cause = r.cause ? r.cause.node : null;
  return (
    <>
      <div className={`verdict ${r.cause ? 'fail' : 'ok'}`}>
        {r.cause ? <><b>원인 후보: {r.cause.node} ({KIND_TEXT[r.cause.kind] || r.cause.kind})</b><p>{r.cause.summary}</p></> : <b>끊긴 구간을 찾지 못했습니다.</b>}
        <p className="muted">{r.secs}초, {r.scoped ? '처리 WAS 경로만 점검' : '처리 WAS가 지정되지 않아 이어진 전체를 점검'}</p>
      </div>
      <ol className="chain">{r.steps.map((s, i) => (
        <li key={i} className={`${s.status}${s.node === cause ? ' cause' : ''}`}>
          <details open={s.status !== 'ok'}>
            <summary><span className="mark" aria-label={s.status} /><span className="k">{KIND_TEXT[s.kind] || s.kind}</span> <b>{s.node}</b> <span className="muted">{s.summary}</span></summary>
            {s.evidence.length > 0 && <ul>{s.evidence.map((x, j) => (x.startsWith('확인 명령: ')
              ? <li key={j}>확인 명령: <code>{x.slice(7)}</code></li> : <li key={j}>{x}</li>))}</ul>}
          </details>
        </li>))}</ol>
    </>
  );
}

// 서비스(회사 서비스 표의 한 서비스) = 도메인 + 서비스명 + 환경 + 진입점(WEB) + 처리 WAS. DB는 WAS의 연결에서 온다
function Biz({ name, assets, reload, open }) {
  const d = name ? assets.domains.find((x) => x.name === name) : null;
  const [f, setF] = useState({ title: d ? d.title || '' : '', name: d ? d.name : '', env: d ? d.env || '' : 'PROD', entry: d ? d.entry || '' : '', was: d ? d.was || [] : [] });
  const [err, setErr] = useState(''), [msg, setMsg] = useState('');
  const [last, setLast] = useState(null), [running, setRunning] = useState(false);
  const [db, setDb] = useState({ was: '', db: '' });
  useEffect(() => { if (name) api('GET', `/api/diagnose?domain=${encodeURIComponent(name)}`).then(setLast).catch(() => setLast(null)); }, [name]);
  const svc = Object.fromEntries(assets.services.map((s) => [s.id, s]));
  const entries = [...assets.services.filter((s) => role(s.type) !== 'db'), ...assets.devices].map((x) => x.id);
  const wases = assets.services.filter((s) => role(s.type) === 'was');
  const dbs = assets.services.filter((s) => role(s.type) === 'db');
  const rows = name ? bizRows(assets).filter((r) => r.name === name) : [];
  const save = async (e) => {
    e.preventDefault();
    setErr(''); setMsg('');
    const item = { name: f.name.trim(), title: f.title.trim() || null, env: f.env.trim() || null, entry: f.entry || null, was: f.was.length ? f.was : null };
    const payload = { domains: d && d.name !== item.name ? [{ name: d.name, _delete: true }, item] : [item] };
    const web = svc[f.entry];
    if (web && role(web.type) === 'web') { // WEB에서 처리 WAS로 가는 연결이 없으면 같이 넣는다
      const add = f.was.filter((w) => !(web.connects_to || []).includes(w));
      if (add.length) payload.services = [{ id: web.id, connects_to: [...(web.connects_to || []), ...add] }];
    }
    try { await api('POST', '/api/assets', payload); await reload(); setMsg('저장했습니다.'); if (!d || d.name !== item.name) open({ type: 'biz', name: item.name }); }
    catch (x) { setErr(errs(x)); }
  };
  const del = async () => {
    if (!confirm(`${d.title || d.name} 서비스를 지울까요? 서버·서비스·연결은 그대로 둡니다.`)) return;
    try { await api('POST', '/api/assets', { domains: [{ name: d.name, _delete: true }] }); reload(); open(null); } catch (x) { setErr(errs(x)); }
  };
  const addDb = async () => {
    const w = svc[db.was];
    if (!w || !db.db) return;
    try { await api('POST', '/api/assets', { services: [{ id: w.id, connects_to: [...(w.connects_to || []).filter((x) => x !== db.db), db.db] }] }); setDb({ was: '', db: '' }); reload(); }
    catch (x) { setErr(errs(x)); }
  };
  const run = async () => {
    setRunning(true);
    try { const r = await api('POST', '/api/diagnose', { domain: name }); setLast({ result: r, ts: Date.now() / 1000 }); }
    catch (x) { if (!(x instanceof Locked)) setErr(x.message); }
    finally { setRunning(false); }
  };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <>
      <div className="crumb">서비스</div>
      <h2>{d ? d.title || d.name : '새 서비스'}</h2>
      {d && <div className="sub">{d.name}{d.env ? `, ${d.env}` : ''}</div>}
      <form className="edit-form" onSubmit={save} autoComplete="off">
        <div className="row2"><label>서비스명<input value={f.title} onChange={set('title')} placeholder="예: 프로젝트관리" /></label>
          <label>환경<input value={f.env} onChange={set('env')} list="dl-env" /><datalist id="dl-env"><option value="PROD" /><option value="DEV" /><option value="STG" /></datalist></label></div>
        <label>도메인<input value={f.name} onChange={set('name')} required placeholder="예: prj.example.com" /></label>
        <label>WEB (진입점)<select value={f.entry} onChange={set('entry')}>
          <option value="">없음 (연결된 WEB·WAS 없음)</option>
          {entries.map((id) => <option key={id} value={id}>{id}{svc[id] ? ` (${svc[id].host}, ${svc[id].type} ${(svc[id].ports || []).join('/')})` : ''}{svc[id] && role(svc[id].type) === 'was' ? ' 직접 노출' : ''}</option>)}</select></label>
        <fieldset><legend>처리 WAS {f.was.length ? `${f.was.length}대` : ''}</legend>
          <div className="checks">{wases.map((s) => (
            <label key={s.id} className="check"><input type="checkbox" checked={f.was.includes(s.id)}
              onChange={(e) => setF({ ...f, was: e.target.checked ? [...f.was, s.id] : f.was.filter((x) => x !== s.id) })} /> {s.id} <span className="cell-muted">{s.host} :{(s.ports || []).join('/')}</span></label>))}
            {!wases.length && <span className="muted">WAS 서비스가 없습니다. 서버 화면에서 서버를 누르고 서비스를 넣으세요.</span>}</div></fieldset>
        <div className="btns"><button className="primary sm">저장</button>{d && <button type="button" className="danger sm" onClick={del}>서비스 지우기</button>}<span className="note">{msg}</span></div>
        {err && <p className="error">{err}</p>}
      </form>
      {d && <>
        <h3>WAS → DB<span>표 {rows.length}줄</span></h3>
        <table className="y"><thead><tr><th>WAS</th><th>포트</th><th>DB</th><th>DB 엔진</th></tr></thead>
          <tbody>{rows.filter((r) => r.wasId).map((r) => <tr key={r.key}><td>{r.wasHost}</td><td>{r.wasPort}</td><td>{r.dbId ? `${r.dbHost}${r.dbName ? ` (${r.dbName})` : ''}` : <span className="cell-muted">{r.dbHost}</span>}</td><td>{r.dbEngine || ''}</td></tr>)}
            {f.was.length > 0 && <tr className="new"><td colSpan="2"><select value={db.was} onChange={(e) => setDb({ ...db, was: e.target.value })} aria-label="WAS"><option value="">WAS</option>{f.was.map((w) => <option key={w}>{w}</option>)}</select></td>
              <td><select value={db.db} onChange={(e) => setDb({ ...db, db: e.target.value })} aria-label="DB"><option value="">DB 서비스</option>{dbs.map((s) => <option key={s.id} value={s.id}>{s.id}</option>)}</select></td>
              <td><button type="button" className="link" onClick={addDb}>연결 추가</button></td></tr>}</tbody></table>
        <p className="hint">DB는 WAS의 연결에서 옵니다. 같은 WAS를 쓰는 다른 서비스에도 같이 보입니다.</p>
        <h3>도메인 진단<span>{last && last.ts ? `지난 진단 ${fmtTime(last.ts)}` : '진단 안 함'}</span></h3>
        <div className="btns"><button className="primary sm" onClick={run} disabled={running || !d.entry}>{running ? '진단 중…(최대 60초)' : '진단 실행'}</button>
          {!d.entry && <span className="note">진입점(WEB)이 없어 진단할 수 없습니다.</span>}</div>
        {!running && last && last.result && <Result r={last.result} />}
      </>}
    </>
  );
}

const KEY = { hosts: 'name', services: 'id', devices: 'id' };
const FIELDS = {
  hosts: [['name', '이름', 'text', 'req'], ['ip', 'IP (SSH 접속용)', 'text', 'req'], ['os', 'OS (비우면 첫 점검 때 자동 확인)', 'select', OSES],
    ['port', 'SSH 포트 (기본 22)', 'int'], ['service_ip', '서비스 IP (SSH IP와 다를 때)', 'text'], ['legacy_algos', '옛 SSH 방식 허용 (Solaris 10)', 'bool'], ['memo', '메모', 'text']],
  services: [['id', '이름(id)', 'text', 'req'], ['host', '서버', 'text', 'req'], ['type', '종류', 'select', SVC_TYPES], ['ports', '포트 (쉼표로 구분)', 'ints'],
    ['home', '톰캣 경로 CATALINA_BASE (비우면 포트로 자동 확인)', 'text'], ['health_url', '헬스 URL (있으면 "완전 정상"까지 확인)', 'text'], ['purpose', '용도', 'text'],
    ['connects_to', '연결 대상 id (쉼표)', 'list'], ['log_files', '로그 파일 (쉼표)', 'list'], ['config_files', '설정 파일 (쉼표)', 'list'],
    ['match', '프로세스 패턴 (python만)', 'text'], ['db.sid', 'DB SID', 'text'], ['db.dbname', 'DB 이름', 'text'], ['db.port', 'DB 포트', 'int']],
  devices: [['id', '이름(id)', 'text', 'req'], ['type', '종류', 'select', ['l4', 'waf']], ['address', '주소 (host:port)', 'text'], ['vip', 'VIP (host:port)', 'text'],
    ['members', '멤버 서비스 id (쉼표)', 'list'], ['connects_to', '연결 대상 id (쉼표)', 'list']],
};
const getPath = (d, p) => p.split('.').reduce((o, k) => (o ? o[k] : undefined), d);

function Edit({ kind, doc, prefill, close, reload, assets }) {
  const src = doc || prefill || {};
  const [vals, setVals] = useState(() => Object.fromEntries(FIELDS[kind].map(([f, , type]) => {
    const v = getPath(src, f);
    return [f, type === 'bool' ? !!v : Array.isArray(v) ? v.join(', ') : v ?? ''];
  })));
  const [err, setErr] = useState('');
  const label = { hosts: '서버', services: '서비스', devices: '장비' }[kind];
  const lists = { host: assets.hosts.map((h) => h.name) };
  const submit = async (e) => {
    e.preventDefault();
    const item = {}, db = { ...((doc && doc.db) || {}) };
    for (const [f, , type] of FIELDS[kind]) {
      const s = vals[f];
      let v;
      if (type === 'bool') v = s || null;
      else if (!String(s).trim()) v = null;
      else if (type === 'int') v = Number(s);
      else if (type === 'ints') v = String(s).split(/[\s,]+/).filter(Boolean).map(Number);
      else if (type === 'list') v = String(s).split(/[\s,]+/).filter(Boolean);
      else v = String(s).trim();
      if (f.startsWith('db.')) { if (v === null) delete db[f.slice(3)]; else db[f.slice(3)] = v; } else item[f] = v;
    }
    if (kind === 'services' && DB_TYPES.includes(item.type)) item.db = Object.keys(db).length ? db : null;
    try { await api('POST', '/api/assets', { [kind]: [item] }); reload(); close(); }
    catch (x) { setErr(errs(x)); }
  };
  const del = async () => {
    if (!confirm(`${doc[KEY[kind]]}을(를) 자산에서 지울까요? 서버에는 아무것도 하지 않습니다.`)) return;
    try { await api('POST', '/api/assets', { [kind]: [{ [KEY[kind]]: doc[KEY[kind]], _delete: true }] }); reload(); close(); }
    catch (x) { setErr(errs(x)); }
  };
  return (
    <>
      <div className="crumb">{label}</div>
      <h2>{doc ? `${doc[KEY[kind]]} 수정` : `${label} 추가`}</h2>
      <p className="muted">빈 칸은 저장하면 지워집니다. 저장 전에 전체 자산과 맞는지 검사합니다.</p>
      <form className="edit-form" onSubmit={submit} autoComplete="off">
        {FIELDS[kind].map(([f, text, type, opt]) => {
          const set = (v) => setVals({ ...vals, [f]: v });
          if (type === 'bool') return <label key={f} className="check"><input type="checkbox" checked={vals[f]} onChange={(e) => set(e.target.checked)} /> {text}</label>;
          if (type === 'select') return <label key={f}>{text}<select value={vals[f]} onChange={(e) => set(e.target.value)}>{opt.map((o) => <option key={o} value={o}>{o || '자동'}</option>)}</select></label>;
          return (
            <label key={f}>{text}
              <input value={vals[f]} onChange={(e) => set(e.target.value)} required={opt === 'req'} readOnly={!!doc && f === KEY[kind]} list={f === 'host' ? 'dl-host' : undefined} />
              {f === 'host' && <datalist id="dl-host">{lists.host.map((o) => <option key={o} value={o} />)}</datalist>}
            </label>);
        })}
        <div className="btns"><button className="primary sm">저장</button>{doc && <button type="button" className="danger sm" onClick={del}>지우기</button>}</div>
        {err && <p className="error" role="alert">{err}</p>}
      </form>
    </>
  );
}

function Edge({ e, map }) {
  const cur = (map && map.edges.find((x) => x.src === e.src && x.dst === e.dst)) || e;
  return (
    <>
      <div className="crumb">연결</div>
      <h2>{cur.src.replace('host:', '')} → {cur.dst}</h2>
      <div className="meta"><St w={edgeWord(cur)} /></div>
      <dl className="kv">
        <dt>자산</dt><dd>{cur.declared ? '등록된 연결' : '등록 안 됨(실제 연결만 보임)'}</dd>
        <dt>실제 연결</dt><dd>{cur.observed ? '지금 연결이 보임' : '지금은 안 보임'}</dd>
        <dt>접속 시험</dt><dd>{{ ok: '성공', refused: '거부', timeout: '타임아웃', error: '오류', skipped: '하지 않음' }[cur.probe] || cur.probe || '-'}</dd>
        <dt>판정</dt><dd>{cur.reason || '-'}</dd>
      </dl>
      {cur.fw && cur.fw.check_cmd && <><h3>확인 명령</h3><pre>{cur.fw.check_cmd}</pre></>}
      {cur.fw && cur.fw.evidence && cur.fw.evidence.length > 0 && <details className="raw"><summary>서버에서 읽은 내용</summary><pre>{cur.fw.evidence.join('\n')}</pre></details>}
    </>
  );
}

export default function Panel(props) {
  const { panel, close } = props;
  useEffect(() => { const f = (e) => e.key === 'Escape' && !document.querySelector('.xpop') && close(); document.addEventListener('keydown', f); return () => document.removeEventListener('keydown', f); }, [close]);
  if (!props.assets) return null;
  let body;
  if (panel.type === 'host') body = <Host key={panel.host} {...props} host={panel.host} focus={panel.focus} />;
  else if (panel.type === 'problem') body = <Problem key={panel.p.key} {...props} p={panel.p} />;
  else if (panel.type === 'biz') body = <Biz key={panel.name || 'new'} {...props} name={panel.name} />;
  else if (panel.type === 'edit') body = <Edit key={`${panel.kind}:${panel.doc ? panel.doc[KEY[panel.kind]] : 'new'}`} {...props} kind={panel.kind} doc={panel.doc} prefill={panel.prefill} />;
  else if (panel.type === 'edge') body = <Edge e={panel.edge} map={props.map} />;
  else if (panel.type === 'device') {
    const d = props.assets.devices.find((x) => x.id === panel.id) || null;
    body = <Edit key={`dev:${panel.id}`} {...props} kind="devices" doc={d} />;
  }
  return (
    <aside className="pane" aria-label="상세">
      <button type="button" className="close" aria-label="닫기" onClick={close}>×</button>
      {body}
    </aside>
  );
}
