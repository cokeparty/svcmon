import { useEffect, useState } from 'react';
import { api, fmtTime } from './api.js';
import { DB_TYPES, edgeWord, errText, signals, svcWord } from './words.js';

const St = ({ w }) => <span className={`st ${w.cls}`}><i className={`lamp ${w.cls}`} />{w.text}</span>;
const STW = { ok: '정상', warn: '경고', fail: '장애', unknown: '미확인', nocred: '계정 없음', hostkey_changed: '호스트 키 변경', external: '외부 확인', auth_blocked: '인증 차단' };

function Events({ target }) {
  const [ev, setEv] = useState(null);
  useEffect(() => { api('GET', `/api/events?target=${encodeURIComponent(target)}&limit=20`).then((r) => setEv(r.events)).catch(() => setEv([])); }, [target]);
  if (!ev) return null;
  if (!ev.length) return <p className="muted">상태 변화 기록이 없습니다.</p>;
  return <ul>{[...ev].reverse().map((x) => <li key={x.id}>{fmtTime(x.ts)} {STW[x.old] || '처음'} → {STW[x.new] || x.new}</li>)}</ul>;
}

// 서버 계정: 겉으로는 서버에 붙어 있고, 금고 항목은 서버가 알아서 정한다
function Account({ host, account, reload }) {
  const [f, setF] = useState({ user: account ? account.user : '', password: '', sudo_password: '' }), [msg, setMsg] = useState('');
  const save = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/hosts/account', { hosts: [host], ...f }); setMsg('저장했습니다.'); setF({ ...f, password: '', sudo_password: '' }); reload(); }
    catch (x) { setMsg(x.message); }
  };
  const test = async () => {
    setMsg('접속해 보는 중…');
    try {
      const r = await api('POST', '/api/hosts/test', { host });
      setMsg(r.result === 'ok' ? '접속 성공' : `접속 실패: ${errText(r.result)}`);
      reload();
    } catch (x) { setMsg(x.message); }
  };
  return (
    <form className="acct" onSubmit={save} autoComplete="off">
      <p className="now">{account ? <>지금 계정 <b>{account.user}</b>{account.has_password ? ', 비밀번호 저장됨' : ''}{account.sudo ? ', sudo 비밀번호 따로 있음' : ''}</> : '계정이 없습니다. 넣어야 점검할 수 있습니다.'}</p>
      <div className="row3">
        <label>사용자<input value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} required /></label>
        <label>비밀번호<input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
        <label>sudo 비밀번호<input type="password" placeholder="다를 때만" value={f.sudo_password} onChange={(e) => setF({ ...f, sudo_password: e.target.value })} /></label>
      </div>
      <div className="btns"><button className="primary">계정 저장</button><button type="button" className="ghost" onClick={test} disabled={!account}>연결 시험</button><span className="note">{msg}</span></div>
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
    <form className="acct" onSubmit={save} autoComplete="off" style={{ marginTop: 8 }}>
      <div className="row3">
        <label>DB 사용자<input value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} required /></label>
        <label>DB 비밀번호<input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
        <div style={{ alignSelf: 'end' }}><button className="ghost">DB 계정 저장</button></div>
      </div>
      <span className="note">{msg}</span>
    </form>
  );
}

function Svc({ s, v, focus, reload, edit }) {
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
    <div className="svc" style={focus ? { borderBottomColor: 'var(--ink)' } : undefined} ref={(el) => { const d = el && el.closest('.drawer'); if (focus && d) d.scrollTop = el.offsetTop - 90; }}>
      <header><b>{s.id}</b><St w={svcWord(v)} /></header>
      <div className="meta">{s.type} / 포트 {(s.ports || []).join(', ') || '-'}{s.version ? ` / ${s.version}` : ''}{s.home ? ` / ${s.home}` : ''}{v && v.pids && v.pids.length ? ` / PID ${v.pids.join(', ')}` : ''}</div>
      {s.purpose && <div>{s.purpose}</div>}
      <div>{[['process', '프로세스'], ['port', '포트'], ['health', '헬스 URL']].map(([k, t]) => <span key={k} className={`chip${v && (v.verified || []).includes(k) ? ' on' : ''}`}>{t}</span>)}</div>
      {v && (v.reasons || []).length > 0 && <ul>{v.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
      <div className="btns">
        {v && v.action && <button className="danger" onClick={act}>중복 톰캣 정리</button>}
        {DB_TYPES.includes(s.type) && <button className="ghost" onClick={db}>DB 점검</button>}
        <button className="ghost" onClick={edit}>서비스 수정</button>
      </div>
      {DB_TYPES.includes(s.type) && <DbAccount sid={s.id} account={s.account} reload={reload} />}
      <p className="note">{out}</p>
    </div>
  );
}

function Conn({ e, out }) {
  return (
    <div className="conn"><St w={edgeWord(e)} />
      <span>{out ? <>{e.src} → <b>{e.dst}</b></> : <><b>{e.src}</b> → {e.dst}</>}</span>
      {e.reason && <span className="r">{e.reason}</span>}
      {e.fw && e.fw.check_cmd && <code className="fwcmd">{e.fw.check_cmd}</code>}
    </div>);
}

function Host({ host, focus, status, map, assets, reload, open }) {
  const a = assets.hosts.find((h) => h.name === host);
  const [memo, setMemo] = useState(a ? a.memo || '' : ''), [mmsg, setMmsg] = useState('');
  if (!a) return <p className="muted">자산에 없는 서버입니다.</p>;
  const h = status && status.hosts[host];
  const sg = signals(host, status, map);
  const svcs = assets.services.filter((s) => s.host === host);
  const ids = new Set(svcs.map((s) => s.id));
  const saveMemo = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/assets', { hosts: [{ name: host, memo: memo || null }] }); setMmsg('저장했습니다.'); reload(); } catch (x) { setMmsg(x.message); }
  };
  return (
    <>
      <h3 className="title">{host}</h3><St w={sg.overall} />
      <div className="signal-row">
        <div className={sg.ssh.cls}><small>SSH 접속</small><St w={sg.ssh} /></div>
        <div className={sg.svc.cls}><small>서비스</small><St w={sg.svc} /></div>
        <div className={sg.conn.cls}><small>연결</small><St w={sg.conn} /></div>
      </div>
      <div className="sect"><h4>서버</h4><dl className="kv">
        <dt>IP</dt><dd className="mono">{a.ip}{h && h.addrs && h.addrs.length > 1 ? ` (전체 ${h.addrs.join(', ')})` : ''}</dd>
        <dt>OS</dt><dd>{(a.facts && a.facts.os) || a.os || '첫 점검 때 확인'}</dd><dt>업무</dt><dd>{a.group || '-'}</dd>
        <dt>점검</dt><dd>{h ? `${fmtTime(h.ts)}${h.secs != null ? `, 응답 ${h.secs}초` : ''}` : '아직 안 함'}</dd>
        {h && (h.reasons || []).length > 0 && <><dt>사유</dt><dd>{h.reasons.join(' / ')}</dd></>}
      </dl>
        <p style={{ margin: '8px 0 0' }}><button className="ghost" onClick={() => open({ type: 'edit', kind: 'hosts', doc: a })}>서버 정보 수정</button></p></div>
      <div className="sect"><h4>접속 계정</h4><Account key={host} host={host} account={a.account} reload={reload} /></div>
      <div className="sect"><h4>서비스</h4>{svcs.length ? svcs.map((s) => <Svc key={s.id} s={s} v={status && status.services[s.id]} focus={s.id === focus}
        reload={reload} edit={() => open({ type: 'edit', kind: 'services', doc: s })} />) : <p className="muted">등록된 서비스가 없습니다.</p>}</div>
      <div className="sect"><h4>연결</h4>{sg.edges.length ? sg.edges.map((e) => <Conn key={`${e.src}>${e.dst}`} e={e} out={ids.has(e.src) || e.src === `host:${host}`} />)
        : <p className="muted">선언된 연결이 없습니다.</p>}</div>
      <div className="sect"><h4>메모</h4><form className="memo-form" onSubmit={saveMemo}><input value={memo} maxLength={500} onChange={(e) => setMemo(e.target.value)} aria-label="메모" /><button>저장</button></form>
        <p className="note">{mmsg}</p></div>
      <div className="sect"><h4>상태 변화</h4><Events target={host} /></div>
    </>
  );
}

const OSES = ['', 'linux', 'solaris10', 'windows'];
const SVC_TYPES = ['tomcat', 'python', 'nginx', 'apache', 'iis', 'postgres', 'oracle', 'tibero'];
const KEY = { hosts: 'name', services: 'id', devices: 'id', domains: 'name' };
const FIELDS = {
  hosts: [['name', '이름', 'text', 'req'], ['ip', 'IP (SSH 접속용)', 'text', 'req'], ['os', 'OS (비우면 첫 점검 때 자동 확인)', 'select', OSES], ['group', '업무', 'text'],
    ['port', 'SSH 포트 (기본 22)', 'int'], ['service_ip', '서비스 IP (SSH IP와 다를 때)', 'text'], ['legacy_algos', '옛 SSH 방식 허용 (Solaris 10)', 'bool'], ['memo', '메모', 'text']],
  services: [['id', '이름(id)', 'text', 'req'], ['host', '서버', 'text', 'req'], ['type', '종류', 'select', SVC_TYPES], ['ports', '포트 (쉼표로 구분)', 'ints'],
    ['home', '톰캣 경로 CATALINA_BASE (비우면 포트로 자동 확인)', 'text'], ['health_url', '헬스 URL (있으면 "완전 정상"까지 확인)', 'text'], ['purpose', '용도', 'text'],
    ['connects_to', '연결 대상 id (쉼표)', 'list'], ['log_files', '로그 파일 (쉼표)', 'list'], ['config_files', '설정 파일 (쉼표)', 'list'],
    ['match', '프로세스 패턴 (python만)', 'text'], ['db.sid', 'DB SID', 'text'], ['db.dbname', 'DB 이름', 'text'], ['db.port', 'DB 포트', 'int']],
  devices: [['id', '이름(id)', 'text', 'req'], ['type', '종류', 'select', ['l4', 'waf']], ['address', '주소 (host:port)', 'text'], ['vip', 'VIP (host:port)', 'text'],
    ['members', '멤버 서비스 id (쉼표)', 'list'], ['connects_to', '연결 대상 id (쉼표)', 'list']],
  domains: [['name', '도메인', 'text', 'req'], ['entry', '진입점 (첫 노드 id)', 'text', 'req'], ['was', '처리 WAS id (쉼표, 진단 범위를 좁힘)', 'list'],
    ['expect_ip', '기대 IP (쉼표)', 'list'], ['url_path', '확인할 경로', 'text'], ['dns_server', 'DNS 서버 IP', 'text'], ['probe_from', '점검 출발 서버 (내부 도메인일 때)', 'text']],
};
const getPath = (d, p) => p.split('.').reduce((o, k) => (o ? o[k] : undefined), d);

function Edit({ kind, doc, prefill, close, reload, assets }) {
  const src = doc || prefill || {};
  const [vals, setVals] = useState(() => Object.fromEntries(FIELDS[kind].map(([f, , type]) => {
    const v = getPath(src, f);
    return [f, type === 'bool' ? !!v : Array.isArray(v) ? v.join(', ') : v ?? ''];
  })));
  const [errs, setErrs] = useState([]);
  const name = { hosts: '서버', services: '서비스', devices: '장비', domains: '도메인' }[kind];
  const lists = { host: assets.hosts.map((h) => h.name), node: [...assets.services.map((s) => s.id), ...assets.devices.map((d) => d.id)] };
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
    catch (x) { setErrs((x.data && x.data.errors) || [x.message]); }
  };
  const del = async () => {
    if (!confirm(`${doc[KEY[kind]]}을(를) 자산에서 지울까요? 서버에는 아무것도 하지 않습니다.`)) return;
    try { await api('POST', '/api/assets', { [kind]: [{ [KEY[kind]]: doc[KEY[kind]], _delete: true }] }); reload(); close(); }
    catch (x) { setErrs((x.data && x.data.errors) || [x.message]); }
  };
  return (
    <>
      <h3 className="title">{doc ? `${doc[KEY[kind]]} 수정` : `${name} 추가`}</h3>
      <p className="muted" style={{ margin: '4px 0 0' }}>빈 칸은 저장하면 지워집니다. 저장 전에 전체 자산과 맞는지 검사합니다.{kind === 'hosts' ? ' 계정은 서버 패널에서 넣습니다.' : ''}</p>
      <form className="edit-form sect" onSubmit={submit} autoComplete="off">
        {FIELDS[kind].map(([f, label, type, opt]) => {
          const set = (v) => setVals({ ...vals, [f]: v });
          if (type === 'bool') return <label key={f} className="check"><input type="checkbox" checked={vals[f]} onChange={(e) => set(e.target.checked)} /> {label}</label>;
          if (type === 'select') return <label key={f}>{label}<select value={vals[f]} onChange={(e) => set(e.target.value)}>{opt.map((o) => <option key={o} value={o}>{o || '자동'}</option>)}</select></label>;
          const dl = f === 'host' || f === 'probe_from' ? lists.host : f === 'entry' ? lists.node : null;
          return (
            <label key={f}>{label}
              <input value={vals[f]} onChange={(e) => set(e.target.value)} required={opt === 'req'} readOnly={!!doc && f === KEY[kind]} list={dl ? `dl-${f}` : undefined} />
              {dl && <datalist id={`dl-${f}`}>{dl.map((o) => <option key={o} value={o} />)}</datalist>}
            </label>);
        })}
        <div className="btns"><button className="primary">저장</button>{doc && <button type="button" className="danger" onClick={del}>지우기</button>}</div>
        <div className="error" role="alert">{errs.map((x, i) => <div key={i}>{x}</div>)}</div>
      </form>
    </>
  );
}

function Edge({ e }) {
  return (
    <>
      <h3 className="title">{e.src} → {e.dst}</h3><St w={edgeWord(e)} />
      <div className="sect"><dl className="kv">
        <dt>자산</dt><dd>{e.declared ? '선언된 연결' : '선언 안 됨(실제 연결만 보임)'}</dd>
        <dt>실제 연결</dt><dd>{e.observed ? '지금 연결이 보임' : '지금은 안 보임'}</dd>
        <dt>접속 시험</dt><dd>{{ ok: '성공', refused: '거부', timeout: '타임아웃', error: '오류', skipped: '하지 않음' }[e.probe] || e.probe}</dd>
        <dt>판정</dt><dd>{e.reason || '-'}</dd>
        {e.fw && e.fw.check_cmd && <><dt>확인 명령</dt><dd><code>{e.fw.check_cmd}</code></dd></>}
      </dl>
        {e.fw && e.fw.evidence && e.fw.evidence.length > 0 && <pre className="script" style={{ marginTop: 12 }}>{e.fw.evidence.join('\n')}</pre>}</div>
    </>
  );
}

export default function Panel(props) {
  const { panel, close } = props;
  useEffect(() => { const f = (e) => e.key === 'Escape' && close(); document.addEventListener('keydown', f); return () => document.removeEventListener('keydown', f); }, [close]);
  if (!props.assets) return null;
  let body;
  if (panel.type === 'host') body = <Host key={panel.host} {...props} host={panel.host} focus={panel.focus} />;
  else if (panel.type === 'edit') body = <Edit key={`${panel.kind}:${panel.doc ? panel.doc[KEY[panel.kind]] : 'new'}`} {...props} kind={panel.kind} doc={panel.doc} prefill={panel.prefill} />;
  else if (panel.type === 'edge') body = <Edge e={panel.edge} />;
  else if (panel.type === 'device') {
    const d = props.assets.devices.find((x) => x.id === panel.id) || null;
    body = <Edit key={`dev:${panel.id}`} {...props} kind="devices" doc={d} />;
  }
  return (
    <aside className="drawer" aria-label="상세">
      <button type="button" className="close" aria-label="닫기" onClick={close}>×</button>
      {body}
    </aside>
  );
}
