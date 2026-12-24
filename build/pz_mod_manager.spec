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

精简：PySide6 的 PyInstaller hook 会带上与本工具无关的 Quick/QML/Pdf/Network/
Svg/VirtualKeyboard、软件 OpenGL、翻译和图像/TLS 插件。本 spec 在 Analysis 后
按目标路径显式过滤这些明显冗余项（保留 QtCore/QtGui/QtWidgets 及 qwindows/
qdirect2d 桌面平台、样式与核心运行库），构建后必须做冷启动/渲染与功能冒烟。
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
        "PySide6.QtNetwork",
        "PySide6.QtPdf",
        "PySide6.QtSvg",
        "PySide6.QtOpenGL",
        "PySide6.QtVirtualKeyboard",
        "PySide6.QtQuickWidgets",
        "PySide6.QtQmlModels",
        "PySide6.QtQmlWorkerScript",
        "PySide6.QtQmlMeta",
    ],
    noarchive=False,
    optimize=0,
)

# 仅保留 Qt Widgets 桌面渲染所需文件；以下为可选模块/插件/翻译，应用代码未导入。
_TRIM_EXACT = {
    "pyside6/qt6opengl.dll",
    "pyside6/opengl32sw.dll",
    "pyside6/qt6network.dll",
    "pyside6/qt6pdf.dll",
    "pyside6/qt6qml.dll",
    "pyside6/qt6qmlmeta.dll",
    "pyside6/qt6qmlmodels.dll",
    "pyside6/qt6qmlworkerscript.dll",
    "pyside6/qt6quick.dll",
    "pyside6/qt6svg.dll",
    "pyside6/qt6virtualkeyboard.dll",
    "pyside6/qtnetwork.pyd",
    "pyside6/qtpdf.pyd",
    "pyside6/qtsvg.pyd",
    "pyside6/qtsql.pyd",
    "pyside6/qttest.pyd",
    "pyside6/plugins/platforms/qoffscreen.dll",
}
_TRIM_PREFIXES = (
    "pyside6/plugins/generic/",
    "pyside6/plugins/imageformats/",
    "pyside6/plugins/iconengines/",
    "pyside6/plugins/networkinformation/",
    "pyside6/plugins/platforminputcontexts/",
    "pyside6/plugins/tls/",
    "pyside6/translations/",
)


def _trimmed(destination: str) -> bool:
    normalized = destination.replace("\\", "/").lstrip("./").casefold()
    if normalized in _TRIM_EXACT:
        return True
    return normalized.startswith(_TRIM_PREFIXES)


_before = len(a.binaries) + len(a.datas)
a.binaries = [item for item in a.binaries if not _trimmed(item[0])]
a.datas = [item for item in a.datas if not _trimmed(item[0])]
print(f"[trim] removed {_before - len(a.binaries) - len(a.datas)} optional PySide6/Qt files")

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
