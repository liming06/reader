# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs
from PyInstaller.utils.hooks import collect_submodules, collect_all
from pathlib import Path
import os
import sys

windata, binaries, hiddenimports = collect_all('winrt')
# Use DLLs paired with the base Python, even when another tool is first on PATH.
runtime = Path(sys.base_prefix) / 'Library' / 'bin'
if runtime.is_dir():
    os.environ['PATH'] = str(runtime) + os.pathsep + os.environ.get('PATH', '')
    for dll in ('sqlite3.dll', 'libbz2.dll'):
        if (runtime / dll).is_file():
            binaries.append((str(runtime / dll), '.'))
binaries += collect_dynamic_libs('pymupdf')
hiddenimports += collect_submodules('pygments.lexers')


a = Analysis(
    ['app/desk.py'],
    pathex=[],
    binaries=binaries,
    datas=[('app/guide.md', '.')] + windata,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy', 'PySide6.QtWebEngineCore', 'onnxruntime', 'pymupdf4llm', 'tkinter', 'docx', 'matplotlib'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='研迹 1.2',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app/yanji.ico'],
)
