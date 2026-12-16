import { useCallback, useEffect, useRef, useState } from 'react';
import { api, fmtHM, Locked } from './api.js';
import Status, { problems } from './Status.jsx';
import Servers from './Servers.jsx';
import Services from './Services.jsx';
import Links from './Links.jsx';
import Review from './Review.jsx';
import MapView from './MapView.jsx';
import Requests from './Requests.jsx';
import Panel from './Panel.jsx';
import { Help, Settings } from './Modals.jsx';

const FISH = '37,92 128,38 184,70 128,102 37,48';
const I = { // 메뉴 아이콘(16px 선)
  status: <><circle cx="8" cy="8" r="6.3" /><path d="M8 4.6v4.2M8 10.9v.4" /></>,
  servers: <><rect x="2" y="2.5" width="12" height="4.5" rx="1" /><rect x="2" y="9" width="12" height="4.5" rx="1" /></>,
  services: <><circle cx="8" cy="8" r="6.3" /><path d="M1.7 8h12.6M8 1.7c2.2 2 2.2 10.6 0 12.6M8 1.7c-2.2 2-2.2 10.6 0 12.6" /></>,
  links: <><circle cx="3.5" cy="8" r="1.8" /><circle cx="12.5" cy="8" r="1.8" /><path d="M5.3 8h5.4" /></>,
  map: <><circle cx="3.5" cy="4" r="1.8" /><circle cx="12.5" cy="4" r="1.8" /><circle cx="8" cy="12.5" r="1.8" /><path d="M5 5.2l2.2 5.4M11 5.2l-2.2 5.4M5.3 4h5.4" /></>,
  review: <><circle cx="7" cy="7" r="4.5" /><path d="M10.4 10.4l4 4" /></>,
  requests: <><rect x="2" y="2" width="12" height="12" rx="2" /><path d="M5 8.2l2 2 4-4.4" /></>,
};
const NAV = [['status', '지금 문제'], ['servers', '서버'], ['services', '서비스'], ['links', '연결'], ['map', '연결 지도'], ['review', '발견'], ['requests', '승인 대기']];

export function Fish({ eye = 'idle', id }) {
  return (
    <svg viewBox="26 28 168 84" aria-hidden="true">
      <polyline className="fish-body" points={FISH} />
      <circle id={id} className={`fish-eye ${eye}`} cx="158" cy="64" r="10" />
    </svg>
  );
}

function setFavicon(color) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="#09131a"/>`
    + `<g transform="translate(-7.1 7.2) scale(0.354)"><polyline points="${FISH}" fill="none" stroke="#e3edf2" stroke-width="14" stroke-linecap="square" stroke-linejoin="miter" stroke-miterlimit="6"/></g>`
    + `<circle cx="48" cy="29" r="4.5" fill="${color}"/></svg>`;
  const el = document.getElementById('favicon');
  if (el) el.href = 'data:image/svg+xml,' + encodeURIComponent(svg);
}
const EYE_COLOR = { ok: '#3fbf98', warn: '#e9b44c', fail: '#ff6b5e', idle: '#5d7886' };

function Lock({ firstRun, onDone }) {
  const [pw, setPw] = useState(''), [pw2, setPw2] = useState(''), [remember, setRemember] = useState(false), [err, setErr] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    try {
      if (firstRun) {
        if (pw !== pw2) { setErr('두 비밀번호가 다릅니다.'); return; }
        await api('POST', '/api/setup', { password: pw });
      } else {
        await api('POST', '/api/unlock', { password: pw, remember });
      }
      onDone();
    } catch (x) { setErr(x.message); }
  };
  return (
    <div className="lock">
      <form className="lock-box" onSubmit={submit} autoComplete="off">
        <h1><Fish eye="ok" />darkfish</h1>
        <p className="muted">{firstRun ? '처음 실행입니다. 마스터 비밀번호를 정하세요. 이 비밀번호로 계정 금고를 엽니다. 잊으면 저장한 계정을 복구할 수 없습니다.'
          : '마스터 비밀번호로 잠금을 푸세요.'}</p>
        <label>마스터 비밀번호<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} required autoFocus /></label>
        {firstRun ? <label>한 번 더 입력<input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></label>
          : <label className="check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> 이 PC에서 기억하기</label>}
        <button className="primary">{firstRun ? '마스터 비밀번호 정하기' : '잠금 해제'}</button>
        <p className="error" role="alert">{err}</p>
      </form>
    </div>
  );
}

const typing = () => { const a = document.activeElement; return a && /INPUT|TEXTAREA|SELECT/.test(a.tagName) && a.closest('main, .pane, .xpop'); };

export default function App() {
  const [state, setState] = useState(null);
  const [view, setView] = useState(() => location.hash.replace('#/', '') || 'status');
  const [core, setCore] = useState({ status: null, map: null, assets: null });
  const [panel, setPanel] = useState(null);
  const [counts, setCounts] = useState({ pending: 0, review: 0 });
  const [modal, setModal] = useState(null);
  const [running, setRunning] = useState(false);
  const busy = useRef(false);

  const boot = useCallback(async () => {
    try { setState(await api('GET', '/api/state')); } catch (e) { setState({ error: e.message }); }
  }, []);
  useEffect(() => { boot(); const f = () => setState((s) => ({ ...s, locked: true })); window.addEventListener('darkfish-locked', f); return () => window.removeEventListener('darkfish-locked', f); }, [boot]);
  useEffect(() => { const f = () => { setView(location.hash.replace('#/', '') || 'status'); setPanel(null); }; window.addEventListener('hashchange', f); return () => window.removeEventListener('hashchange', f); }, []);

  const reload = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      const [status, map, assets] = await Promise.all([api('GET', '/api/status'), api('GET', '/api/map'), api('GET', '/api/assets')]);
      setCore({ status, map, assets });
      const [rq, rv] = await Promise.all([api('GET', '/api/requests?status=pending'), api('GET', '/api/review')]);
      setCounts({ pending: rq.requests.length, review: rv.count });
    } catch (e) { if (!(e instanceof Locked)) console.error(e); }
    finally { busy.current = false; }
  }, []);
  const ready = state && !state.locked && !state.error;
  useEffect(() => {
    if (!ready) return undefined;
    reload();
    const t = setInterval(() => { if (!typing() && !modal) reload(); }, 30000);
    return () => clearInterval(t);
  }, [ready, reload, modal]);

  const s = core.status && core.status.summary;
  const eye = !s ? 'idle' : s.fail ? 'fail' : s.warn ? 'warn' : s.ok ? 'ok' : 'idle';
  useEffect(() => { setFavicon(EYE_COLOR[eye]); }, [eye]);

  if (!state) return null;
  if (state.error) return <p style={{ padding: 30 }}>서버에 연결할 수 없습니다: {state.error}</p>;
  if (state.locked) return <Lock firstRun={state.first_run} onDone={boot} />;

  const run = async () => {
    setRunning(true);
    try { await api('POST', '/api/status/run', {}); await reload(); } catch (e) { if (!(e instanceof Locked)) alert(e.message); }
    finally { setRunning(false); }
  };
  const ctx = { ...core, reload, open: setPanel, panel, state, run, running };
  const errs = (core.assets && core.assets.errors) || [];
  const a = core.assets;
  const n = {
    status: core.status && core.map ? problems(core.status, core.map).length : 0,
    servers: a ? a.hosts.length : '', services: a ? a.domains.length : '', links: core.map ? core.map.edges.length : '',
    review: counts.review, requests: counts.pending,
  };
  const ts = core.status && core.status.ts;
  return (
    <div className={`app${panel ? ' with-pane' : ''}`}>
      <aside className="rail">
        <a className="brand" href="#/status" aria-label="darkfish 지금 문제"><Fish eye={eye} id="fish-eye" />darkfish</a>
        <nav className="nav" aria-label="화면">
          {NAV.map(([k, t]) => (
            <a key={k} href={`#/${k}`} className={view === k ? 'on' : ''}>
              <svg viewBox="0 0 16 16" aria-hidden="true">{I[k]}</svg>{t}
              {n[k] !== '' && n[k] !== 0 && <span className={`n${(k === 'status' && n[k]) || (k === 'requests' && n[k]) ? ' r' : ''}`}>{n[k]}</span>}
            </a>))}
        </nav>
        <div className="foot">
          <div>{ts ? <><b>{fmtHM(ts)}</b> 점검 끝<br />5분마다 자동 점검</> : '아직 점검 전'}</div>
          <div className="foot-btns">
            <button type="button" className="ghost sm" onClick={() => setModal('help')}>도움말</button>
            <button type="button" className="ghost sm" onClick={() => setModal('settings')}>비밀번호</button>
            <button type="button" className="ghost sm" onClick={async () => { await api('POST', '/api/lock', {}).catch(() => {}); boot(); }}>잠그기</button>
          </div>
        </div>
      </aside>
      <main>
        {errs.length > 0 && <div className="errbar" role="alert">자산 오류 {errs.length}건(고칠 때까지 점검이 멈춥니다): {errs.slice(0, 3).join(' / ')}</div>}
        {view === 'status' && <Status {...ctx} />}
        {view === 'servers' && <Servers {...ctx} />}
        {view === 'services' && <Services {...ctx} />}
        {view === 'links' && <Links {...ctx} />}
        {view === 'map' && <MapView {...ctx} />}
        {view === 'review' && <Review {...ctx} />}
        {view === 'requests' && <Requests {...ctx} />}
      </main>
      {panel && <Panel {...ctx} panel={panel} close={() => setPanel(null)} />}
      {modal === 'help' && <Help close={() => setModal(null)} />}
      {modal === 'settings' && <Settings close={() => setModal(null)} />}
    </div>
  );
}
