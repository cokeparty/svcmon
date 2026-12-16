import { useCallback, useEffect, useRef, useState } from 'react';
import { api, Locked } from './api.js';
import Status from './Status.jsx';
import Assets from './Assets.jsx';
import Review from './Review.jsx';
import MapView from './MapView.jsx';
import Domains from './Domains.jsx';
import Requests from './Requests.jsx';
import Panel from './Panel.jsx';
import { Help, Settings } from './Modals.jsx';

const FISH = '37,92 128,38 184,70 128,102 37,48';
const TABS = [['status', '현황'], ['assets', '자산'], ['review', '발견'], ['map', '연결 지도'], ['domains', '도메인'], ['requests', '승인 대기']];

export function Fish({ eye = 'idle', id }) {
  return (
    <svg viewBox="26 28 168 84" aria-hidden="true">
      <polyline className="fish-body" points={FISH} />
      <circle id={id} className={`fish-eye ${eye}`} cx="158" cy="64" r="9" />
    </svg>
  );
}

function setFavicon(color) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="#0a1215"/>`
    + `<g transform="translate(-7.1 7.2) scale(0.354)"><polyline points="${FISH}" fill="none" stroke="#d6e3e8" stroke-width="14" stroke-linecap="square" stroke-linejoin="miter" stroke-miterlimit="6"/></g>`
    + `<circle cx="48" cy="29" r="4.5" fill="${color}"/></svg>`;
  const el = document.getElementById('favicon');
  if (el) el.href = 'data:image/svg+xml,' + encodeURIComponent(svg);
}
const EYE_COLOR = { ok: '#3fd08a', warn: '#f6b042', fail: '#ff5e4b', idle: '#5f747c' };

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

const typing = () => { const a = document.activeElement; return a && /INPUT|TEXTAREA|SELECT/.test(a.tagName) && a.closest('main, .drawer'); };

export default function App() {
  const [state, setState] = useState(null);
  const [view, setView] = useState(() => location.hash.replace('#/', '') || 'status');
  const [core, setCore] = useState({ status: null, map: null, assets: null });
  const [panel, setPanel] = useState(null);
  const [counts, setCounts] = useState({ pending: 0, review: 0 });
  const [modal, setModal] = useState(null);
  const [menu, setMenu] = useState(false);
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
  useEffect(() => { document.body.classList.toggle('drawer-open', !!panel); }, [panel]);

  if (!state) return null;
  if (state.error) return <p style={{ padding: 30 }}>서버에 연결할 수 없습니다: {state.error}</p>;
  if (state.locked) return <Lock firstRun={state.first_run} onDone={boot} />;

  const ctx = { ...core, reload, open: setPanel, state };
  const errs = (core.assets && core.assets.errors) || [];
  return (
    <>
      <header className="top">
        <a className="brand" href="#/status" aria-label="darkfish 현황"><Fish eye={eye} id="fish-eye" />darkfish{state.demo && <span className="tag">데모</span>}</a>
        <nav className="tabs" aria-label="화면">
          {TABS.map(([k, t]) => (
            <a key={k} href={`#/${k}`} className={view === k ? 'on' : ''}>{t}
              {k === 'review' && counts.review > 0 && <span className="count soft">{counts.review}</span>}
              {k === 'requests' && counts.pending > 0 && <span className="count">{counts.pending}</span>}
            </a>))}
        </nav>
        <div className="top-right">
          {s && <span className="top-sum">
            {[['fail', '장애', 'f'], ['warn', '경고', 'w'], ['ok', '정상', 'o']].map(([k, t, c]) => (
              <span key={k} className={s[k] || k === 'ok' ? c : ''} title={`서버 ${t} ${s[k]}대`}><i className={`lamp ${s[k] || k === 'ok' ? k : 'idle'}`} /><b>{s[k]}</b>{t}</span>))}
          </span>}
          <button type="button" className="icon" aria-label="도움말" title="도움말" onClick={() => setModal('help')}>?</button>
          <button type="button" className="icon" aria-label="설정" title="설정" onClick={() => setMenu((m) => !m)}>⋮</button>
        </div>
        {menu && <div className="menu" onMouseLeave={() => setMenu(false)}>
          <button onClick={() => { setMenu(false); setModal('settings'); }}>마스터 비밀번호 바꾸기</button>
          <button onClick={async () => { setMenu(false); await api('POST', '/api/lock', {}).catch(() => {}); boot(); }}>잠그기</button>
        </div>}
      </header>
      {errs.length > 0 && <div className="errbar" role="alert">자산 오류 {errs.length}건(고칠 때까지 점검이 멈춥니다): {errs.slice(0, 3).join(' / ')}</div>}
      <main>
        {view === 'status' && <Status {...ctx} />}
        {view === 'assets' && <Assets {...ctx} />}
        {view === 'review' && <Review {...ctx} />}
        {view === 'map' && <MapView {...ctx} drawerOpen={!!panel} />}
        {view === 'domains' && <Domains {...ctx} />}
        {view === 'requests' && <Requests {...ctx} />}
      </main>
      {panel && <Panel {...ctx} panel={panel} close={() => setPanel(null)} />}
      {modal === 'help' && <Help close={() => setModal(null)} />}
      {modal === 'settings' && <Settings close={() => setModal(null)} />}
    </>
  );
}
