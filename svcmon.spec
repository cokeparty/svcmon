# PyInstaller 빌드 설정: .venv/Scripts/pyinstaller svcmon.spec --noconfirm
# 결과: dist/svcmon.exe (화면 파일은 exe 안에, checks/actions/data는 exe 옆 폴더)
a = Analysis(
    ["svcmon/__main__.py"],
    pathex=["."],
    datas=[("svcmon/static", "svcmon/static")],
    hiddenimports=["svcmon.cli", "svcmon.web", "svcmon.demo", "svcmon.links", "svcmon.diagnose",
                   "svcmon.dbcheck", "svcmon.approvals", "svcmon.discover", "svcmon.facts", "svcmon.firewall",
                   "svcmon.assets", "svcmon.db", "pg8000", "pg8000.dbapi", "dns.resolver"],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="svcmon", console=True, upx=False)
