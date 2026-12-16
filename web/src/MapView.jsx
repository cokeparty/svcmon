import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow } from '@xyflow/react';
import ELK from 'elkjs/lib/elk.bundled.js';
import { api, Locked } from './api.js';
import { EDGE } from './words.js';

const elk = new ELK();
const DBS = new Set(['postgres', 'oracle', 'tibero']);
const TYPE_SHORT = { tomcat: 'TOMCAT', python: 'PY', nginx: 'NGINX', apache: 'APACHE', iis: 'IIS', postgres: 'PG', oracle: 'ORA', tibero: 'TIBERO' };
const SVC = 64;
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const hostId = (id) => (id.startsWith('host:') ? `h:${id.slice(5)}` : id);

// 서버 상자: 서버 이름·IP를 위에 적고, 안에 서비스가 들어간다
function ServerNode({ data }) {
  return (
    <div className={`srv ${data.status}`}>
      <Handle type="target" position={Position.Left} /><Handle type="source" position={Position.Right} />
      <div className="cap"><b>{data.host}</b><span>{data.ip}</span></div>
    </div>);
}
// 서비스: WEB·WAS는 원, DB는 육각형. 안에 종류와 포트
function SvcNode({ data }) {
  const hex = DBS.has(data.type);
  return (
    <div className={`svcn ${data.status}${data.sel ? ' sel' : ''}`} title={`${data.id}${data.purpose ? ` — ${data.purpose}` : ''}`}>
      <Handle type="target" position={Position.Left} /><Handle type="source" position={Position.Right} />
      <svg className="shape" viewBox="0 0 64 64">{hex ? <polygon points="32,3 58,17.5 58,46.5 32,61 6,46.5 6,17.5" /> : <circle cx="32" cy="32" r="29" />}</svg>
      <span className="t">{TYPE_SHORT[data.type] || data.type}</span>
      <span className="p">{data.port || '-'}</span>
    </div>);
}
function DeviceNode({ data }) {
  return (
    <div className="devn"><Handle type="target" position={Position.Left} /><Handle type="source" position={Position.Right} />
      <b>{data.id}</b><span>{(data.type || '').toUpperCase()} {data.ip}</span></div>);
}
const NODE_TYPES = { server: ServerNode, svc: SvcNode, device: DeviceNode };

function edgeStyle(state) {
  const color = { ok: css('--muted'), broken: css('--fail'), undeclared: css('--warn') }[state] || css('--line');
  return { style: { stroke: color, strokeWidth: state === 'broken' ? 3 : 1.6, strokeDasharray: ['idle', 'undeclared', 'unknown'].includes(state) ? '6 5' : undefined },
    markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16 } };
}

// 지도 데이터를 서버 상자 + 서비스 + 장비로 바꾸고 ELK로 배치한다
async function layout(map) {
  const servers = {};
  const services = map.nodes.filter((n) => n.kind === 'service');
  for (const n of services) (servers[n.host] ||= { host: n.host, ip: n.ip, group: n.group, svcs: [] }).svcs.push(n);
  for (const n of map.nodes.filter((x) => x.kind === 'host')) servers[n.host] ||= { host: n.host, ip: n.ip, group: n.group, svcs: [] };
  const devices = map.nodes.filter((n) => n.kind === 'device');
  const ids = new Set([...services.map((n) => n.id), ...devices.map((n) => n.id), ...Object.keys(servers).map((h) => `h:${h}`)]);
  const edges = map.edges.map((e) => ({ ...e, s: hostId(e.src), t: hostId(e.dst) })).filter((e) => ids.has(e.s) && ids.has(e.t) && e.s !== e.t);
  // 서로 이어지지 않은 묶음(업무별)을 나눠 따로 배치한 뒤 가로로 줄 맞춰 채운다(ELK는 서버 상자가 있으면 이걸 못 함)
  const top = (id) => { const n = services.find((x) => x.id === id); return n ? `h:${n.host}` : id; };
  const parent = {};
  const find = (x) => (parent[x] === undefined || parent[x] === x ? (parent[x] = x) : (parent[x] = find(parent[x])));
  const tops = [...Object.keys(servers).map((h) => `h:${h}`), ...devices.map((d) => d.id)];
  tops.forEach(find);
  for (const e of edges) parent[find(top(e.s))] = find(top(e.t));
  const comps = {};
  for (const t of tops) (comps[find(t)] ||= []).push(t);
  const outs = await Promise.all(Object.values(comps).map((members) => {
    const set = new Set(members);
    return elk.layout({
      id: 'root',
      layoutOptions: { 'elk.algorithm': 'layered', 'elk.direction': 'RIGHT', 'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
        'elk.layered.spacing.nodeNodeBetweenLayers': '90', 'elk.spacing.nodeNode': '26', 'elk.padding': '[top=10,left=10,bottom=10,right=10]' },
      children: members.map((t) => (t.startsWith('h:')
        ? { id: t, layoutOptions: { 'elk.padding': '[top=34,left=14,bottom=14,right=14]', 'elk.spacing.nodeNode': '14',
          'elk.nodeSize.constraints': '[MINIMUM_SIZE]', 'elk.nodeSize.minimum': '(150,70)' },
        children: servers[t.slice(2)].svcs.map((n) => ({ id: n.id, width: SVC, height: SVC })) }
        : { id: t, width: 170, height: 46 })),
      edges: edges.filter((e) => set.has(top(e.s))).map((e) => ({ id: `${e.src}>${e.dst}`, sources: [e.s], targets: [e.t] })),
    });
  }));
  outs.sort((a, b) => b.height - a.height || b.width - a.width);
  const area = outs.reduce((s, o) => s + (o.width + 40) * (o.height + 40), 0);
  const rowMax = Math.max(Math.sqrt(area * 2.2), ...outs.map((o) => o.width));
  let x = 0, y = 0, rowH = 0;
  const placed = [];
  for (const o of outs) {
    if (x > 0 && x + o.width > rowMax) { x = 0; y += rowH + 40; rowH = 0; }
    for (const c of o.children) placed.push({ ...c, x: c.x + x, y: c.y + y });
    x += o.width + 40;
    rowH = Math.max(rowH, o.height);
  }
  const nodes = [];
  const byId = Object.fromEntries(map.nodes.map((n) => [n.id, n]));
  for (const c of placed) {
    if (c.id.startsWith('h:')) {
      const s = servers[c.id.slice(2)];
      const worst = s.svcs.some((n) => n.status === 'fail') ? 'fail' : s.svcs.some((n) => n.status === 'warn') ? 'warn' : '';
      nodes.push({ id: c.id, type: 'server', position: { x: c.x, y: c.y }, style: { width: c.width, height: c.height },
        data: { host: s.host, ip: s.ip, group: s.group, status: worst }, selectable: false });
      for (const k of c.children || []) {
        const n = byId[k.id];
        nodes.push({ id: k.id, type: 'svc', parentId: c.id, extent: 'parent', position: { x: k.x, y: k.y },
          data: { ...n, port: (n.ports || []).join('/') } });
      }
    } else {
      nodes.push({ id: c.id, type: 'device', position: { x: c.x, y: c.y }, data: byId[c.id] });
    }
  }
  const rfEdges = edges.map((e) => ({ id: `${e.src}>${e.dst}`, source: e.s, target: e.t, data: e, ...edgeStyle(e.state) }));
  return { nodes, edges: rfEdges };
}

// 더블클릭한 노드에서 위·아래로 이어진 노드 전부
function reach(start, edges) {
  const fwd = {}, back = {};
  for (const e of edges) { (fwd[e.source] ||= []).push(e.target); (back[e.target] ||= []).push(e.source); }
  const seen = new Set(start);
  for (const adj of [fwd, back]) {
    const q = [...start];
    while (q.length) { const x = q.pop(); for (const y of adj[x] || []) if (!seen.has(y)) { seen.add(y); q.push(y); } }
  }
  return seen;
}

function Map({ map, open, drawerOpen, reload }) {
  const rf = useReactFlow();
  const [base, setBase] = useState({ nodes: [], edges: [] });
  const [focus, setFocus] = useState(null);
  const [group, setGroup] = useState('');
  const [running, setRunning] = useState(false);
  const fp = useRef('');
  const shape = useRef('');

  useEffect(() => {
    if (!map || map.fingerprint === fp.current) return; // 바뀐 게 없으면 다시 그리지 않는다
    fp.current = map.fingerprint;
    const key = map.nodes.map((n) => n.id).sort().join('|') + '#' + map.edges.length;
    if (key === shape.current) { // 상태만 바뀜: 배치는 두고 색만 갈아 끼운다
      setBase((b) => {
        const st = Object.fromEntries(map.nodes.map((n) => [n.id, n.status]));
        const es = Object.fromEntries(map.edges.map((e) => [`${e.src}>${e.dst}`, e]));
        return { nodes: b.nodes.map((n) => (n.type === 'svc' ? { ...n, data: { ...n.data, status: st[n.id] } } : n)),
          edges: b.edges.map((e) => (es[e.id] ? { ...e, data: es[e.id], ...edgeStyle(es[e.id].state) } : e)) };
      });
      return;
    }
    shape.current = key;
    layout(map).then(setBase).catch((e) => console.error(e));
  }, [map]);

  const visible = useMemo(() => {
    let keep = null;
    if (focus) {
      const start = focus.startsWith('h:') ? base.nodes.filter((n) => n.parentId === focus).map((n) => n.id).concat(focus) : [focus];
      keep = reach(start, base.edges);
    } else if (group) {
      const g = base.nodes.filter((n) => n.type === 'svc' && n.data.group === group).map((n) => n.id);
      keep = new Set(g);
      for (const e of base.edges) if (keep.has(e.source) || keep.has(e.target)) { keep.add(e.source); keep.add(e.target); }
    }
    if (!keep) return base;
    for (const n of base.nodes) if (n.parentId && keep.has(n.id)) keep.add(n.parentId);
    return { nodes: base.nodes.map((n) => ({ ...n, hidden: !keep.has(n.id) })), edges: base.edges.map((e) => ({ ...e, hidden: !(keep.has(e.source) && keep.has(e.target)) })) };
  }, [base, focus, group]);

  useEffect(() => { const t = setTimeout(() => rf.fitView({ padding: 0.12, duration: 250 }), 60); return () => clearTimeout(t); }, [focus, group, drawerOpen, base, rf]);

  const onNodeClick = useCallback((_, n) => {
    if (n.type === 'svc') open({ type: 'host', host: n.data.host, focus: n.id });
    else if (n.type === 'server') open({ type: 'host', host: n.data.host });
    else open({ type: 'device', id: n.id });
  }, [open]);
  const runLinks = async () => {
    setRunning(true);
    try { await api('POST', '/api/links/run', {}); await reload(); } catch (e) { if (!(e instanceof Locked)) alert(e.message); }
    finally { setRunning(false); }
  };
  const groups = [...new Set((map ? map.nodes : []).map((n) => n.group).filter(Boolean))].sort();
  const ts = map && map.edges.some((e) => e.state !== 'unknown');
  return (
    <section className="mapview">
      <div className="view-head">
        <div><h2>연결 지도</h2><p className="sub">{ts ? '서버 상자 안의 원·육각형이 서비스(포트)입니다. 선은 서비스 사이 연결입니다.' : '아직 연결 점검을 하지 않았습니다. 선은 자산에 선언된 연결이고, 상태는 점검 후에 나옵니다.'}</p></div>
        <div className="actions">
          <label className="inline-label">업무 <select value={group} onChange={(e) => { setGroup(e.target.value); setFocus(null); }}>
            <option value="">전체</option>{groups.map((g) => <option key={g}>{g}</option>)}</select></label>
          <input type="search" list="map-ids" placeholder="서비스·서버 찾기" aria-label="지도에서 찾기"
            onChange={(e) => { const v = e.target.value.trim(); if (base.nodes.some((n) => n.id === v)) setFocus(v); else if (base.nodes.some((n) => n.id === `h:${v}`)) setFocus(`h:${v}`); }} />
          <datalist id="map-ids">{base.nodes.map((n) => <option key={n.id} value={n.id.startsWith('h:') ? n.id.slice(2) : n.id} />)}</datalist>
          {(focus || group) && <button className="ghost" onClick={() => { setFocus(null); setGroup(''); }}>전체 보기</button>}
          <button className="primary" onClick={runLinks} disabled={running}>{running ? '점검 중…' : '연결 점검 실행'}</button>
        </div>
      </div>
      <p className="hint">{focus ? `${focus.replace('h:', '')}에 이어진 경로만 보고 있습니다.` : '서비스나 서버를 누르면 정보가, 두 번 누르면 이어진 경로만 보입니다.'}</p>
      <div className="legend">
        {['ok', 'broken', 'idle', 'undeclared', 'unknown'].map((s) => {
          const st = edgeStyle(s).style;
          return <span key={s}><svg width="28" height="8"><line x1="0" y1="4" x2="28" y2="4" stroke={st.stroke} strokeWidth="3" strokeDasharray={st.strokeDasharray} /></svg>{EDGE[s].text}</span>;
        })}
        <span>○ WEB·WAS</span><span>⬡ DB</span><span>모서리 깎인 칸: L4·WAF</span>
      </div>
      <div className="mapbox">
        {map && map.nodes.length ? (
          <ReactFlow nodes={visible.nodes} edges={visible.edges} nodeTypes={NODE_TYPES} onNodeClick={onNodeClick}
            onNodeDoubleClick={(_, n) => setFocus(n.id)} onEdgeClick={(_, e) => open({ type: 'edge', edge: e.data })}
            nodesDraggable={false} nodesConnectable={false} elementsSelectable minZoom={0.1} maxZoom={2.5} zoomOnDoubleClick={false} fitView
            proOptions={{ hideAttribution: true }} colorMode="dark" />
        ) : <div className="empty"><b>자산이 없습니다.</b> 자산 화면에서 서비스와 연결 대상을 넣으면 지도가 그려집니다.</div>}
      </div>
    </section>
  );
}

export default function MapView(props) {
  return <ReactFlowProvider><Map {...props} /></ReactFlowProvider>;
}
