"""PZ Mod Manager 程序入口。

用法::

    python main.py
    python main.py --workshop "…\\108600" --local "…\\Zomboid\\mods" --auto-scan
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Iterable, Sequence


_FONT_CANDIDATES = (
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "Segoe UI",
    "PingFang SC",
    "Hiragino Sans GB",
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "WenQuanYi Micro Hei",
    "DejaVu Sans",
    "Arial",
)


def resource_root() -> Path:
    """返回随包资源根：源码取项目目录；PyInstaller 取 ``_MEIPASS``（onedir 即 _internal）。"""
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir)
    return Path(__file__).resolve().parent


def default_rules_path(
    *,
    frozen: bool | None = None,
    executable: str | os.PathLike[str] | None = None,
    resource_fallback: str | os.PathLike[str] | None = None,
) -> Path:
    """默认规则路径：冻结版优先 exe 同级外部 rules.json，缺失时回退到随包规则。

    显式 ``--rules`` 在调用方优先处理。源码运行时始终使用项目根下的 rules.json。
    """
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    fallback = (
        Path(resource_fallback).expanduser()
        if resource_fallback is not None
        else resource_root() / "rules.json"
    )
    if is_frozen:
        executable_path = (
            Path(executable).expanduser()
            if executable is not None
            else Path(sys.executable).expanduser()
        )
        external = executable_path.parent / "rules.json"
        try:
            if external.is_file():
                return external
        except OSError:
            pass
    return fallback


def qt_argv(argv: Sequence[str] | None = None) -> list[str]:
    """Qt 只需程序名；业务参数由 argparse 解析，不原样透传给 QApplication。"""
    values = list(sys.argv if argv is None else argv)
    return [values[0]] if values and values[0] else ["PZModManager"]


def pick_ui_font_family(available_families: Iterable[str]) -> str | None:
    """按 Windows / macOS / Linux 的候选顺序选择首个已安装字体。"""
    by_folded: dict[str, str] = {}
    for family in available_families:
        if isinstance(family, str) and family.strip():
            by_folded.setdefault(family.casefold(), family)
    for candidate in _FONT_CANDIDATES:
        if candidate.casefold() in by_folded:
            return by_folded[candidate.casefold()]
    return None


def configure_application_font(app: object) -> str | None:
    """为 QApplication 设置带平台回退的 UI 字体；未找到任何候选时使用 Qt 默认字体。"""
    from PySide6.QtGui import QFont, QFontDatabase

    try:
        families = list(QFontDatabase.families())
    except Exception:
        families = []
    family = pick_ui_font_family(families)
    font = QFont(family) if family else QFont()
    font.setPointSize(10)
    setter = getattr(app, "setFont", None)
    if callable(setter):
        setter(font)
    return family


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="PZModManager",
        description="Project Zomboid MOD 冲突检查、依赖校验、智能分层排序、日志解析与服务端配置导出",
    )
    parser.add_argument(
        "--rules",
        help=(
            "显式指定 rules.json；未指定时，打包版优先读取 exe 同级的 rules.json，"
            "不存在则回退到内置规则"
        ),
    )
    parser.add_argument("--workshop", help="创意工坊目录，通常以 108600 结尾")
    parser.add_argument("--local", help="本地 MOD 目录，通常为 Zomboid/mods")
    parser.add_argument("--version", default=None, help="目标游戏版本，例如 42.13.1 或 41.78.16")
    parser.add_argument("--log-path", help="console.txt / coop-console.txt 文件或其目录")
    parser.add_argument(
        "--no-auto-state",
        action="store_true",
        help="不自动读取/保存 last_state.json（仍可通过“保存状态/载入状态”手动管理快照）",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="自动状态快照路径（默认：程序同级的 last_state.json）",
    )
    parser.add_argument(
        "--auto-scan",
        action="store_true",
        help="启动并加载规则后自动开始只读扫描（未提供路径时使用自动探测）",
    )
    return parser


def _make_app_icon():
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#142D36"))
    painter.drawRoundedRect(QRectF(1, 1, 62, 62), 17, 17)
    painter.setBrush(QColor("#F4B860"))
    painter.drawRoundedRect(QRectF(12, 12, 40, 40), 11, 11)
    painter.setPen(
        QPen(QColor("#17313A"), 3.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    )
    painter.drawLine(QPointF(22, 25), QPointF(43, 25))
    painter.drawLine(QPointF(22, 33), QPointF(38, 33))
    painter.drawLine(QPointF(22, 41), QPointF(33, 41))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#17313A"))
    painter.drawEllipse(QRectF(37, 39, 7, 7))
    painter.end()
    return QIcon(pixmap)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:  # pragma: no cover - 环境缺失时的可读提示
        print(
            "无法导入 PySide6。请先执行：python -m pip install -r requirements.txt\n"
            f"原始错误：{exc}",
            file=sys.stderr,
        )
        return 2

    from ui.main_window import MainWindow
    from ui.widgets.theme import APP_STYLESHEET

    existing_app = QApplication.instance()
    app = existing_app if isinstance(existing_app, QApplication) else QApplication(qt_argv(argv))
    app.setApplicationName("PZ Mod Manager")
    app.setApplicationDisplayName("PZ Mod Manager")
    app.setOrganizationName("PZ Mod Tools")
    app.setStyle("Fusion")
    configure_application_font(app)
    app.setStyleSheet(APP_STYLESHEET)
    app.setWindowIcon(_make_app_icon())

    rules_path = Path(args.rules).expanduser() if args.rules else default_rules_path()
    initial: dict[str, str] = {}
    if args.workshop is not None:
        initial["workshop"] = args.workshop
    if args.local is not None:
        initial["local"] = args.local
    if args.version is not None:
        from core.scanner import normalize_version_text

        try:
            initial["target_version"] = normalize_version_text(args.version)
        except ValueError as exc:
            parser.error(str(exc))
    if args.log_path is not None:
        initial["log_path"] = args.log_path

    window = MainWindow(
        rules_path=str(rules_path),
        initial_paths=initial,
        auto_scan=bool(args.auto_scan),
        auto_state=not args.no_auto_state,
        state_path=args.state_file,
    )
    window.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
