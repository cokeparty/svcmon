import { useCallback, useMemo, useRef } from 'react';
import { AllCommunityModule, ModuleRegistry, colorSchemeDark, themeQuartz } from 'ag-grid-community';
import { AgGridReact } from 'ag-grid-react';

ModuleRegistry.registerModules([AllCommunityModule]);

// 엑셀처럼: 낮은 행, 머리 누르면 정렬, 필터 단추로 그 칼럼 안 검색, 칼럼 폭 끌어서 조절
const theme = themeQuartz.withPart(colorSchemeDark).withParams({
  backgroundColor: '#0f1a1e',
  foregroundColor: '#e6eef1',
  headerBackgroundColor: '#14232a',
  headerTextColor: '#9db1b9',
  borderColor: '#24363e',
  rowHoverColor: '#16282f',
  selectedRowBackgroundColor: '#1b3540',
  accentColor: '#8acfee',
  fontFamily: '"Malgun Gothic", "Apple SD Gothic Neo", sans-serif',
  fontSize: 13,
  headerFontSize: 12,
  headerFontWeight: 600,
  rowHeight: 28,
  headerHeight: 30,
  spacing: 5,
  wrapperBorderRadius: 0,
  borderRadius: 2,
  oddRowBackgroundColor: '#0d171b',
  chromeBackgroundColor: '#14232a',
});

const DEFAULT_COL = { sortable: true, filter: 'agTextColumnFilter', resizable: true, minWidth: 60,
  filterParams: { buttons: ['reset'], debounceMs: 150 } };

const LOCALE = { // 필터 창 한국어
  filterOoo: '검색…', contains: '포함', notContains: '포함 안 함', equals: '같음', notEqual: '다름', startsWith: '시작',
  endsWith: '끝', blank: '비어 있음', notBlank: '비어 있지 않음', andCondition: '그리고', orCondition: '또는',
  resetFilter: '초기화', noRowsToShow: '표시할 항목이 없습니다', loadingOoo: '불러오는 중…', page: '쪽',
};

// stateKey: 칼럼 폭·순서·정렬을 브라우저에 기억해 두는 이름
export default function Grid({ stateKey, rows, columns, getRowId, onRowClick, selectable, onSelect, rowClass, quick, height, gridRef }) {
  const ref = useRef(null);
  const save = useCallback((e) => {
    try { localStorage.setItem(`grid:${stateKey}`, JSON.stringify(e.api.getColumnState())); } catch (err) { /* 저장 못 해도 표는 동작 */ }
  }, [stateKey]);
  const onReady = useCallback((e) => {
    if (gridRef) gridRef.current = e.api;
    try {
      const st = JSON.parse(localStorage.getItem(`grid:${stateKey}`) || 'null');
      if (st) e.api.applyColumnState({ state: st, applyOrder: true });
    } catch (err) { /* 무시 */ }
  }, [stateKey, gridRef]);
  const selection = useMemo(() => (selectable ? { mode: 'multiRow', enableClickSelection: false } : undefined), [selectable]);
  return (
    <div className="gridbox" style={height ? { height } : undefined} ref={ref}>
      <AgGridReact
        theme={theme}
        rowData={rows}
        columnDefs={columns}
        defaultColDef={DEFAULT_COL}
        localeText={LOCALE}
        getRowId={getRowId ? (p) => getRowId(p.data) : undefined}
        rowSelection={selection}
        selectionColumnDef={{ pinned: 'left', width: 40, resizable: false }}
        onSelectionChanged={onSelect ? (e) => onSelect(e.api.getSelectedRows()) : undefined}
        onRowClicked={onRowClick ? (e) => { if (!e.event.target.closest('button, input, .ag-selection-checkbox')) onRowClick(e.data); } : undefined}
        getRowClass={rowClass}
        quickFilterText={quick}
        onGridReady={onReady}
        onColumnResized={(e) => e.finished && save(e)}
        onColumnMoved={save}
        onSortChanged={save}
        animateRows={false}
        suppressCellFocus
        tooltipShowDelay={300}
      />
    </div>
  );
}
