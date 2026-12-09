# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the portable desktop app (Linux and macOS; Windows too,
if someone cares enough).

Build on the target platform (PyInstaller produces platform-specific builds):

    .venv/bin/pip install pyinstaller
    .venv/bin/pyinstaller desktop.spec

Output: dist/Vibehammer50k/ (a folder with the executable and its data).
The rules database is still built on first start into the data directory, so
no rules data is baked into the build. This spec is a starting point, not a
tested release artifact: check the build on your platform before shipping.
"""
from PyInstaller.utils.hooks import collect_data_files

datas = [
    ("static", "static"),
    ("meta_guides.json", "."),
    ("gw_languages.json", "."),
]
datas += collect_data_files("wh40kdc")  # embedded rules dataset (built into wh40k.db on first start)

a = Analysis(
    ["desktop.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=["uvicorn", "fastapi", "httpx", "wh40kdc", "webview"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Vibehammer50k",
    debug=False,
    strip=False,
    upx=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Vibehammer50k",
)
