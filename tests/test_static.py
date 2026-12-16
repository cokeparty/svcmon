import re

from conftest import ROOT
from test_web import app  # noqa: F401  (fixture)
from darkfish.web import handle

HOST = {"Host": "127.0.0.1:8700"}
SRC = ROOT / "web" / "src"


def _bundle(app) -> str:
    html = handle(app, "GET", "/", HOST, b"")[1].decode("utf-8")
    js = re.search(r'src="(/static/assets/[^"]+\.js)"', html).group(1)
    st, body, _ = handle(app, "GET", js, HOST, b"")
    assert st == 200
    return body.decode("utf-8")


def test_built_page_served_and_no_cdn(app):
    # 화면은 web/에서 npm run build로 만든 결과다(exe에 포함, 실행 때 인터넷 불필요)
    st, body, ctype = handle(app, "GET", "/", HOST, b"")
    html = body.decode("utf-8")
    assert st == 200 and "text/html" in ctype and 'id="root"' in html
    assert not re.search(r"(src|href)=\"https?://", html)
    js = _bundle(app)
    assert "X-Darkfish" in js
    for path in ["/api/assets", "/api/hosts/account", "/api/hosts/test", "/api/services/account", "/api/map", "/api/review",
                 "/api/review/ignore", "/api/facts/run", "/api/diagnose", "/api/discover", "/api/lock"]:
        assert path in js, path
    assert "/api/audit" not in js and "/api/memo" not in js and "/api/credentials/import" not in js


def test_static_traversal_blocked(app):
    assert handle(app, "GET", "/static/../web.py", HOST, b"")[0] == 404


def test_ui_source_contract():
    src = "".join(p.read_text(encoding="utf-8") for p in SRC.glob("*.js*"))
    # 상태 단어(도움말 표와 같음)
    for s in ["완전 정상", "정상(기본 확인)", "연결 확인", "사용 안 함", "미등록", "끊김"]:
        assert s in src, s
    # 엑셀형 표: 칼럼 필터·정렬·폭 조절, 칼럼 상태 기억
    grid = (SRC / "Grid.jsx").read_text(encoding="utf-8")
    assert "agTextColumnFilter" in grid and "resizable: true" in grid and "getColumnState" in grid and "rowHeight: 28" in grid
    # 지도: 서버 상자 안 서비스, 더블클릭 초점, 지문이 같으면 다시 그리지 않음
    m = (SRC / "MapView.jsx").read_text(encoding="utf-8")
    assert "parentId" in m and "onNodeDoubleClick" in m and "fingerprint" in m
