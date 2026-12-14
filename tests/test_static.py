import re

from test_web import app  # noqa: F401  (fixture)
from svcmon.web import handle

HOST = {"Host": "127.0.0.1:8700"}


def test_static_served_and_no_cdn(app):
    st, body, ctype = handle(app, "GET", "/", HOST, b"")
    assert st == 200 and "text/html" in ctype
    html = body.decode("utf-8")
    for view in ["status", "links", "diagnose", "requests", "credentials", "audit"]:
        assert f'id="view-{view}"' in html
    assert "cdnjs" not in html and not re.search(r"(src|href)=\"https?://", html)


def test_static_assets_and_traversal(app):
    for f in ("app.js", "style.css", "cytoscape.min.js"):
        st, body, _ = handle(app, "GET", f"/static/{f}", HOST, b"")
        assert st == 200 and len(body) > 100
    assert handle(app, "GET", "/static/../web.py", HOST, b"")[0] == 404


def test_app_js_sends_header_and_escapes():
    from svcmon.paths import static_dir
    js = (static_dir() / "app.js").read_text(encoding="utf-8")
    assert "'X-Svcmon': '1'" in js
    assert "innerHTML = `" not in js or "esc(" in js
