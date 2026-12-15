# PyInstaller 빌드 설정: .venv/Scripts/pyinstaller darkfish.spec --noconfirm
# 결과: dist/darkfish.exe (화면 파일은 exe 안에, checks/actions/data는 exe 옆 폴더)
a = Analysis(
    ["darkfish/__main__.py"],
    pathex=["."],
    datas=[("darkfish/static", "darkfish/static")],
    hiddenimports=["darkfish.cli", "darkfish.web", "darkfish.demo", "darkfish.links", "darkfish.diagnose",
                   "darkfish.dbcheck", "darkfish.approvals", "darkfish.discover", "darkfish.facts", "darkfish.firewall",
                   "darkfish.assets", "darkfish.db", "pg8000", "pg8000.dbapi", "dns.resolver"],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="darkfish", console=True, upx=False)
