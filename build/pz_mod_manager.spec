# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir spec（无需运行时解压到系统临时目录）。

在项目根目录执行::

    pyinstaller --noconfirm --clean build/pz_mod_manager.spec

生成 dist/PZModManager/PZModManager.exe 与同目录的 _internal 文件夹。
请整体移动/分发该文件夹，不要只复制 exe。rules.json 会打包进 _internal，
源码里的 main.py 通过 resource_root() 读取。

说明：不使用 onefile。onefile 的引导器必须在每次启动时向系统临时目录
解压，部分受控或受限的 Windows 环境会报 "Could not create temporary
directory!"；onedir 直接在 exe 同目录读取依赖，不依赖该解压步骤。
"""

from pathlib import Path


project_root = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[(str(project_root / "rules.json"), ".")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "PyQt5",
        "PyQt6",
        "customtkinter",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.Qt3DCore",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtSql",
        "PySide6.QtTest",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PZModManager",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PZModManager",
)
