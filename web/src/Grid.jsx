import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AllCommunityModule, ModuleRegistry, colorSchemeDark, themeQuartz } from 'ag-grid-community';
import { AgGridReact } from 'ag-grid-react';

ModuleRegistry.registerModules([AllCommunityModule]);

// 엑셀처럼: 낮은 행, 머리를 누르면 정렬, ⇅ 단추로 그 칼럼 값 목록(검색 + 체크박스), 칼럼 폭 끌어서 조절
const theme = themeQuartz.withPart(colorSchemeDark).withParams({
  backgroundColor: '#0c1820',
  foregroundColor: '#e3edf2',
  headerBackgroundColor: '#10202a',
  headerTextColor: '#8aa3b0',
  borderColor: '#1f3542',
  rowBorder: { color: '#172c38' },
  columnBorder: { color: '#172c38' },
  headerColumnBorder: { color: '#1f3542' },
  rowHoverColor: '#11242e',
  selectedRowBackgroundColor: '#12314a',
  accentColor: '#4ea8de',
  fontFamily: '"Pretendard Variable", Pretendard, "Malgun Gothic", sans-serif',
  fontSize: 13,
  headerFontSize: 12.5,
  headerFontWeight: 600,
  rowHeight: 28,
  headerHeight: 30,
  spacing: 5,
  wrapperBorderRadius: 0,
  borderRadius: 2,
  oddRowBackgroundColor: '#0c1820',
  chromeBackgroundColor: '#10202a',
});

const DEFAULT_COL = { sortable: true, resizable: true, minWidth: 50 };
const LOCALE = { noRowsToShow: '표시할 항목이 없습니다', loadingOoo: '불러오는 중…' };
const BLANK = '(필드 값 없음)';
const collator = new Intl.Collator('ko', { numeric: true });

// 칸에 보이는 글자(필터가 비교하는 값)
export function cellText(api, node, colId) {
  const v = api.getCellValue({ rowNode: node, colKey: colId, useFormatter: true });
  if (v == null) return '';
  return (Array.isArray(v) ? v.join(', ') : String(v)).trim();
}

const Arrows = () => <svg viewBox="0 0 10 12" aria-hidden="true"><path d="M5 1L8 4.5H2ZM5 11L8 7.5H2Z" /></svg>;

// 칼럼 머리: 이름(누르면 정렬) + 엑셀 자동 필터 단추(⇅, 필터가 걸리면 파랑)
function Header(p) {
  const id = p.column.getColId();
  const on = !!p.context.filters.current[id];
  const sort = p.column.getSort();
  return (
    <div className="xh">
      <span className="xh-l" onClick={(e) => p.enableSorting && p.progressSort(e.shiftKey)}>{p.displayName}{sort && <i className="xh-s">{sort === 'asc' ? '▲' : '▼'}</i>}</span>
      {p.column.getColDef().filter !== false && (
        <button type="button" className={`xh-f${on ? ' on' : ''}`} aria-label={`${p.displayName} 필터`} title="필터"
          onClick={(e) => { e.stopPropagation(); p.context.openFilter(id, p.displayName, e.currentTarget.getBoundingClientRect()); }}><Arrows /></button>)}
    </div>);
}

// 필터 창: 정렬, 검색칸(입력한 글자로 시작하는 값만), 값마다 체크박스, 맨 아래 (필드 값 없음), 확인·취소
function FilterPop({ api, colId, title, rect, current, apply, close }) {
  const vals = useMemo(() => {
    const s = new Set();
    api.forEachNode((n) => s.add(cellText(api, n, colId)));
    return [...s].sort(collator.compare);
  }, [api, colId]);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(() => new Set(current || vals));
  const box = useRef(null);
  useEffect(() => {
    const down = (e) => { if (box.current && !box.current.contains(e.target)) close(); };
    const key = (e) => e.key === 'Escape' && close();
    setTimeout(() => document.addEventListener('mousedown', down), 0);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('mousedown', down); document.removeEventListener('keydown', key); };
  }, [close]);
  const needle = q.trim().toLowerCase();
  const shown = vals.filter((v) => v !== '' && v.toLowerCase().startsWith(needle));
  const blank = vals.includes('') && !needle;
  const visible = blank ? [...shown, ''] : shown;
  const allOn = visible.length > 0 && visible.every((v) => sel.has(v));
  const toggle = (v) => setSel((s) => { const n = new Set(s); if (n.has(v)) n.delete(v); else n.add(v); return n; });
  const toggleAll = () => setSel((s) => { const n = new Set(s); visible.forEach((v) => (allOn ? n.delete(v) : n.add(v))); return n; });
  const ok = () => {
    const keep = needle ? new Set(visible.filter((v) => sel.has(v))) : sel; // 검색 중이면 보이는 것 중 고른 것만(엑셀과 같음)
    apply(colId, keep.size === vals.length && vals.every((v) => keep.has(v)) ? null : keep);
  };
  const sort = (dir) => { api.applyColumnState({ state: [{ colId, sort: dir }], defaultState: { sort: null } }); close(); };
  const left = Math.min(rect.left, window.innerWidth - 270);
  return (
    <div className="xpop" ref={box} style={{ left, top: rect.bottom + 4 }} role="dialog" aria-label={`${title} 필터`}>
      <button type="button" className="xmi" onClick={() => sort('asc')}>↑ 오름차순 정렬</button>
      <button type="button" className="xmi" onClick={() => sort('desc')}>↓ 내림차순 정렬</button>
      <hr />
      <input className="xsrch" type="search" placeholder="검색" value={q} onChange={(e) => setQ(e.target.value)} autoFocus aria-label="값 검색" />
      <div className="xlst">
        {visible.length > 0 && <label><input type="checkbox" checked={allOn} onChange={toggleAll} /> {needle ? '(검색 결과 모두 선택)' : '(모두 선택)'}</label>}
        {shown.map((v) => <label key={v} title={v}><input type="checkbox" checked={sel.has(v)} onChange={() => toggle(v)} /> {v}</label>)}
        {blank && <label><input type="checkbox" checked={sel.has('')} onChange={() => toggle('')} /> {BLANK}</label>}
        {!visible.length && <p className="xnone">맞는 값이 없습니다.</p>}
      </div>
      <div className="xbtns"><button type="button" className="primary" onClick={ok}>확인</button><button type="button" onClick={close}>취소</button></div>
    </div>);
}

// stateKey: 칼럼 폭·순서·정렬을 브라우저에 기억해 두는 이름
export default function Grid({ stateKey, rows, columns, getRowId, onRowClick, selectable, onSelect, rowClass, quick, height, gridRef, selected }) {
  const apiRef = useRef(null);
  const filters = useRef({});
  const [pop, setPop] = useState(null);
  const save = useCallback((e) => {
    try { localStorage.setItem(`grid:${stateKey}`, JSON.stringify(e.api.getColumnState())); } catch (err) { /* 저장 못 해도 표는 동작 */ }
  }, [stateKey]);
  const onReady = useCallback((e) => {
    apiRef.current = e.api;
    if (gridRef) gridRef.current = e.api;
    try {
      const st = JSON.parse(localStorage.getItem(`grid:${stateKey}`) || 'null');
      if (st) e.api.applyColumnState({ state: st, applyOrder: true });
    } catch (err) { /* 무시 */ }
  }, [stateKey, gridRef]);
  const context = useMemo(() => ({ filters, openFilter: (colId, title, rect) => setPop({ colId, title, rect }) }), []);
  const apply = useCallback((colId, set) => {
    if (set) filters.current[colId] = set; else delete filters.current[colId];
    apiRef.current.onFilterChanged();
    apiRef.current.refreshHeader();
    setPop(null);
  }, []);
  const selection = useMemo(() => (selectable ? { mode: 'multiRow', enableClickSelection: false } : undefined), [selectable]);
  const defaultColDef = useMemo(() => ({ ...DEFAULT_COL, headerComponent: Header }), []);
  useEffect(() => { if (apiRef.current) apiRef.current.redrawRows(); }, [selected]); // 오른쪽 패널에 열린 줄 표시
  const rowCls = (p) => [rowClass ? rowClass(p) : '', selected != null && getRowId && p.data && getRowId(p.data) === selected ? 'row-sel' : ''].join(' ');
  const active = Object.keys(filters.current).length;
  return (
    <div className="gridbox" style={height ? { height } : undefined}>
      {active > 0 && <button type="button" className="xclear" onClick={() => { filters.current = {}; apiRef.current.onFilterChanged(); apiRef.current.refreshHeader(); setPop(null); }}>필터 {active}개 지우기</button>}
      <AgGridReact
        theme={theme}
        rowData={rows}
        columnDefs={columns}
        defaultColDef={defaultColDef}
        context={context}
        localeText={LOCALE}
        getRowId={getRowId ? (p) => getRowId(p.data) : undefined}
        rowSelection={selection}
        selectionColumnDef={{ pinned: 'left', width: 40, resizable: false, headerComponent: undefined }}
        onSelectionChanged={onSelect ? (e) => onSelect(e.api.getSelectedRows()) : undefined}
        onRowClicked={onRowClick ? (e) => { if (!e.event.target.closest('button, input, select, .ag-selection-checkbox')) onRowClick(e.data); } : undefined}
        getRowClass={rowCls}
        quickFilterText={quick}
        isExternalFilterPresent={() => Object.keys(filters.current).length > 0}
        doesExternalFilterPass={(node) => Object.entries(filters.current).every(([c, set]) => set.has(cellText(apiRef.current, node, c)))}
        onGridReady={onReady}
        onColumnResized={(e) => e.finished && save(e)}
        onColumnMoved={save}
        onSortChanged={save}
        animateRows={false}
        suppressCellFocus
        tooltipShowDelay={300}
      />
      {pop && <FilterPop api={apiRef.current} {...pop} current={filters.current[pop.colId]} apply={apply} close={() => setPop(null)} />}
    </div>
  );
}
