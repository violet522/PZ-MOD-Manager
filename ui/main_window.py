"""主窗口：路径/预设栏、三页 Tab、后台任务整合与右侧导出抽屉。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QItemSelectionModel, QRect, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QCloseEvent, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.exporter import (
    SINGLEPLAYER_MANIFEST_LABELS,
    order_export_blockers,
    server_export_blockers,
)
from core.models import (
    SEVERITY_ORDER,
    CheckResult,
    LogParseResult,
    RulesConfig,
    SortResult,
)
from core.scanner import ScanResult, autodetect_game_directories, normalize_version_text
from core.reference import ModListDiff
from core.order_snapshot import (
    OrderSnapshot,
    STATE_SNAPSHOT_FILENAME,
    apply_order_snapshot,
    build_order_snapshot,
    default_state_path,
)

from .widgets.conflict_view import ConflictView
from .widgets.diff_dialog import DiffDialog
from .widgets.export_drawer import ExportDrawer
from .widgets.log_view import LogView
from .widgets.mod_detail import ModDetailPanel
from .widgets.mod_table import (
    COL_ENABLED,
    COL_LOCK,
    COL_MOD,
    ModTableModel,
    ModTableView,
)
from .widgets.rules_dialog import RulesDialog
from .widgets.source_bar import SourceBar
from .widgets.theme import APP_STYLESHEET
from .workers import (
    AnalysisResult,
    ExportRequest,
    ScanAnalysis,
    TaskManager,
    bootstrap_task,
    default_enabled_uids,
    diff_task,
    export_task,
    load_preset_task,
    log_parse_task,
    load_order_snapshot_task,
    load_auto_state_task,
    reanalysis_task,
    save_auto_state_task,
    scan_task,
)


class LogoMark(QWidget):
    """代码内绘制的应用标记，避免依赖外部图标资源。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(42, 42)

    def paintEvent(self, _event: QEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F4B860"))
        painter.drawRoundedRect(1, 1, 40, 40, 11, 11)
        painter.setPen(QPen(QColor("#17313A"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        # 三条错落的“加载层”像阶梯一样排列，中间用琥珀色小圆点表示当前层。
        painter.drawLine(11, 13, 30, 13)
        painter.drawLine(11, 20, 25, 20)
        painter.drawLine(11, 27, 21, 27)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#17313A"))
        painter.drawEllipse(25.0, 26.0, 5.0, 5.0)


class MainWindow(QMainWindow):
    def __init__(
        self,
        rules_path: str | None = None,
        initial_paths: dict[str, str] | None = None,
        auto_scan: bool = False,
        parent: QWidget | None = None,
        *,
        auto_state: bool = True,
        state_path: str | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("PZ Mod Manager · 冲突检查与智能加载顺序")
        self.setMinimumSize(1200, 800)
        self.resize(1480, 930)
        if rules_path is None:
            rules_path = str(Path(__file__).resolve().parent.parent / "rules.json")
        self._rules_path = os.path.abspath(str(rules_path))
        self._initial: dict[str, str] = dict(initial_paths or {})
        self._cli_version_pinned = "target_version" in self._initial
        self._auto_scan_on_ready = bool(auto_scan)
        self._auto_state = bool(auto_state)
        self._state_path = (
            Path(state_path).expanduser()
            if state_path is not None
            else default_state_path()
        )
        self._closing = False

        self._rules: RulesConfig | None = None
        self._rules_modified = False
        self._bootstrap_ready = False
        self._scan_result: ScanResult | None = None
        self._analysis: AnalysisResult | None = None
        self._enabled_uids: list[str] = []
        self._order_uids: list[str] = []
        self._locked_uids: list[str] = []
        self._ignored_keys: list[str] = []
        self._selected_uid = ""
        self._log_result: LogParseResult | None = None
        self._layer_names: dict[str, str] = {}
        self._committed: dict[str, Any] | None = None

        self._bootstrap_job = ""
        self._scan_job = ""
        self._analysis_job = ""
        self._log_job = ""
        self._export_job = ""
        self._detect_job = ""
        self._preset_job = ""
        self._diff_job = ""
        self._order_job = ""
        self._pending_order_notice = ""
        self._pending_order_notice_missing = False
        self._pending_disabled_uids: list[str] = []
        self._overlap_cache: dict = {}
        self._pending_order_uids: list[str] | None = None
        self._order_debounce_ms = 150
        self._order_debounce_timer = QTimer(self)
        self._order_debounce_timer.setSingleShot(True)
        self._order_debounce_timer.setInterval(self._order_debounce_ms)
        self._order_debounce_timer.timeout.connect(self._on_order_debounce_timeout)
        self._status_tone = ""
        self._status_tone_polish_count = 0
        self._workshop_source = ""
        self._workshop_detail = ""
        self._detected_workshop_path = ""
        self._autosave_job = ""
        self._pending_autosave: dict[str, Any] | None = None
        self._auto_state_job = ""
        self._auto_state_pending = False
        self._auto_load_after_save = False
        self._export_kind_for_job = ""
        self._export_format_for_job = ""
        self._diff_dialog: DiffDialog | None = None

        self.setStyleSheet(APP_STYLESHEET)
        self._build_ui()
        self._connect_signals()
        self._sync_export_button()
        self._update_footer_summary()
        self._update_tab_labels()
        self._update_toolbar_state()

        self.manager = TaskManager(self, max_threads=4)
        self.manager.started.connect(self._on_job_started)
        self.manager.progress.connect(self._on_job_progress)
        self.manager.finished.connect(self._on_job_finished)
        self.manager.failed.connect(self._on_job_failed)
        self.manager.cancelled.connect(self._on_job_cancelled)
        QTimer.singleShot(0, self._bootstrap)

    # ================================================================== 界面构建
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("appRoot")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- 顶栏
        header = QFrame()
        header.setObjectName("appHeader")
        header.setFixedHeight(76)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 0, 24, 0)
        header_layout.setSpacing(12)
        header_layout.addWidget(LogoMark(header))
        title_block = QVBoxLayout()
        title_block.setSpacing(0)
        title = QLabel("PZ Mod Manager")
        title.setObjectName("headerTitle")
        subtitle = QLabel("Project Zomboid  ·  MOD 冲突检查、依赖校验与智能加载顺序")
        subtitle.setObjectName("headerSubtitle")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header_layout.addLayout(title_block)
        header_layout.addStretch(1)
        readonly_pill = QLabel("●  本地只读  ·  无网络请求")
        readonly_pill.setObjectName("headerPill")
        readonly_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        header_layout.addWidget(readonly_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        self.rules_button = QPushButton("规则与硬约束")
        self.rules_button.setObjectName("headerGhostButton")
        self.rules_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rules_button.setToolTip("调整分层优先级、编辑 manual_overrides；改动仅进入内存")
        header_layout.addWidget(self.rules_button)
        self.export_button = QPushButton("导出中心")
        self.export_button.setObjectName("headerAccentButton")
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.setToolTip("打开右侧导出抽屉（Ctrl+E）：服务端片段、Markdown / JSON 报告与规则")
        header_layout.addWidget(self.export_button)
        root.addWidget(header)

        # ---- 主体：路径栏 + 三页 Tab
        body = QWidget()
        body.setObjectName("bodyArea")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(20, 13, 20, 11)
        body_layout.setSpacing(10)
        self.source_bar = SourceBar(body)
        body_layout.addWidget(self.source_bar)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabs.addTab(self._build_mods_page(), "模组与排序")
        self.conflict_view = ConflictView()
        conflicts_page = QWidget()
        cp_layout = QVBoxLayout(conflicts_page)
        cp_layout.setContentsMargins(18, 10, 18, 12)
        cp_layout.setSpacing(0)
        cp_layout.addWidget(self.conflict_view)
        self.tabs.addTab(conflicts_page, "冲突诊断")
        self.log_view = LogView()
        logs_page = QWidget()
        lp_layout = QVBoxLayout(logs_page)
        lp_layout.setContentsMargins(18, 10, 18, 14)
        lp_layout.setSpacing(0)
        lp_layout.addWidget(self.log_view)
        self.tabs.addTab(logs_page, "日志诊断")
        # 切 Tab 时按数据版本检查：数据未变时视图直接跳过重建。
        self.tabs.currentChanged.connect(self._on_tab_changed)
        body_layout.addWidget(self.tabs, 1)
        root.addWidget(body, 1)

        # ---- 底部状态栏（非 QStatusBar，方便抽屉悬浮覆盖）
        footer = QFrame()
        footer.setObjectName("statusFooter")
        footer.setFixedHeight(38)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(22, 0, 22, 0)
        footer_layout.setSpacing(8)
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("statusDot")
        self.status_dot.setProperty("tone", "info")
        footer_layout.addWidget(self.status_dot)
        self.status_label = QLabel("正在初始化…")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        footer_layout.addWidget(self.status_label, 1)
        self.busy_bar = QProgressBar()
        self.busy_bar.setObjectName("busyBar")
        self.busy_bar.setRange(0, 100)
        self.busy_bar.setTextVisible(False)
        self.busy_bar.setFixedWidth(162)
        self.busy_bar.setVisible(False)
        footer_layout.addWidget(self.busy_bar)
        self.footer_summary = QLabel("等待扫描")
        self.footer_summary.setObjectName("footerSummary")
        footer_layout.addWidget(self.footer_summary)
        root.addWidget(footer)

        # ---- 悬浮式右侧导出抽屉（作为 central 的子控件，不挤压布局）
        self.export_drawer = ExportDrawer(central)
        shadow = QGraphicsDropShadowEffect(self.export_drawer)
        shadow.setBlurRadius(34)
        shadow.setXOffset(-6)
        shadow.setYOffset(6)
        shadow.setColor(QColor(13, 35, 45, 80))
        self.export_drawer.setGraphicsEffect(shadow)
        self.export_drawer.hide()

        self._install_shortcuts(central)

    def _build_mods_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 11, 18, 16)
        layout.setSpacing(9)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("模组与加载顺序")
        title.setObjectName("pageTitle")
        subtitle = QLabel("勾选启用 · 拖动启用行排序 · 点击“锁定”固定位置，再按硬约束与分层权重重排。")
        subtitle.setObjectName("pageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        toolbar.addLayout(title_box)
        toolbar.addStretch(1)
        self.enable_all_button = QPushButton("全部启用")
        self.enable_all_button.setObjectName("ghostSmallButton")
        self.enable_all_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.enable_all_button.setToolTip("启用所有适用于目标版本的模组；重复 ID 会保留为错误提示")
        toolbar.addWidget(self.enable_all_button)
        self.disable_all_button = QPushButton("全部停用")
        self.disable_all_button.setObjectName("ghostSmallButton")
        self.disable_all_button.setCursor(Qt.CursorShape.PointingHandCursor)
        toolbar.addWidget(self.disable_all_button)
        self.reset_button = QPushButton("恢复默认")
        self.reset_button.setObjectName("ghostSmallButton")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.setToolTip("恢复默认启用集合（重复 ID 只启用第一个），并清空内存中的锁定 / 忽略 / 手动顺序")
        toolbar.addWidget(self.reset_button)
        self.sort_button = QPushButton("智能排序")
        self.sort_button.setObjectName("outlineAccentButton")
        self.sort_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_button.setToolTip("按硬约束 → 手动覆盖 → 分层权重重排；锁定的行保持当前下标")
        toolbar.addWidget(self.sort_button)
        layout.addLayout(toolbar)

        self.mod_model = ModTableModel(self)
        self.table = ModTableView(self.mod_model)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("modSplitter")
        self.splitter.setHandleWidth(10)
        self.splitter.setChildrenCollapsible(False)

        self.table_card = QFrame()
        self.table_card.setObjectName("tableCard")
        card_layout = QVBoxLayout(self.table_card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)
        self.table_stack = QStackedWidget()
        self.table_stack.setObjectName("tableStack")
        self.empty_page = self._build_empty_page()
        table_page = QWidget()
        table_page_layout = QVBoxLayout(table_page)
        table_page_layout.setContentsMargins(0, 0, 0, 0)
        table_page_layout.setSpacing(0)
        table_page_layout.addWidget(self.table)
        self.table_stack.addWidget(self.empty_page)
        self.table_stack.addWidget(table_page)
        card_layout.addWidget(self.table_stack)
        self.splitter.addWidget(self.table_card)

        self.detail_panel = ModDetailPanel()
        self.detail_panel.setMinimumWidth(280)
        self.detail_panel.setMaximumWidth(370)
        self.splitter.addWidget(self.detail_panel)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([860, 320])
        layout.addWidget(self.splitter, 1)
        return page

    def _build_empty_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("emptyPanel")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(11)
        layout.addStretch(2)
        icon = QLabel("＋")
        icon.setObjectName("emptyScanIcon")
        icon.setFixedSize(68, 68)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
        self.empty_title = QLabel("还没有扫描任何 MOD")
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_title)
        self.empty_subtitle = QLabel(
            "填入工坊 108600 和本地 mods 目录，或让工具自动探测。\n"
            "扫描只读取源目录；排序、忽略与规则编辑都先在内存中预览。"
        )
        self.empty_subtitle.setObjectName("emptySubtitle")
        self.empty_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_subtitle.setWordWrap(True)
        self.empty_subtitle.setMaximumWidth(520)
        layout.addWidget(self.empty_subtitle, 0, Qt.AlignmentFlag.AlignHCenter)
        self.empty_scan_button = QPushButton("扫描当前路径")
        self.empty_scan_button.setObjectName("accentButton")
        self.empty_scan_button.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.empty_scan_button, 0, Qt.AlignmentFlag.AlignHCenter)
        hint = QLabel("支持 Build 41 旧结构 与 Build 42 分层（common + 数字版本层）")
        hint.setObjectName("emptySubtitle")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        layout.addStretch(3)
        return page

    def _install_shortcuts(self, parent: QWidget) -> None:
        self._shortcut_scan = QShortcut(QKeySequence("Ctrl+Return"), parent)
        self._shortcut_scan.activated.connect(self._on_scan_requested)
        self._shortcut_export = QShortcut(QKeySequence("Ctrl+E"), parent)
        self._shortcut_export.activated.connect(self._toggle_export_drawer)
        self._shortcut_close = QShortcut(QKeySequence("Escape"), parent)
        self._shortcut_close.activated.connect(self._on_escape)

    def _connect_signals(self) -> None:
        self.source_bar.browseWorkshopRequested.connect(self._browse_workshop)
        self.source_bar.browseLocalRequested.connect(self._browse_local)
        self.source_bar.scanRequested.connect(self._on_scan_requested)
        self.source_bar.autoDetectRequested.connect(self._on_auto_detect_requested)
        self.source_bar.loadPresetRequested.connect(self._on_load_preset_requested)
        self.source_bar.savePresetRequested.connect(self._on_save_preset_requested)
        self.source_bar.saveOrderRequested.connect(self._on_save_order_requested)
        self.source_bar.loadOrderRequested.connect(self._on_load_order_requested)
        self.empty_scan_button.clicked.connect(self._on_scan_requested)
        self.enable_all_button.clicked.connect(self._on_enable_all)
        self.disable_all_button.clicked.connect(self._on_disable_all)
        self.reset_button.clicked.connect(self._on_restore_defaults)
        self.sort_button.clicked.connect(self._on_smart_sort_requested)
        self.mod_model.enabledChanged.connect(self._on_enabled_changed)
        self.mod_model.lockChanged.connect(self._on_lock_changed)
        self.mod_model.orderChanged.connect(self._on_order_changed)
        self.table.clicked.connect(self._on_table_clicked)
        self.table.selectionModel().currentRowChanged.connect(self._on_current_row_changed)
        self.conflict_view.ignoreRequested.connect(self._on_ignore_requested)
        self.conflict_view.unignoreRequested.connect(self._on_unignore_requested)
        self.conflict_view.locateRequested.connect(self._locate_mod_uid)
        self.log_view.browseDirectoryRequested.connect(self._browse_log_directory)
        self.log_view.browseFileRequested.connect(self._browse_log_file)
        self.log_view.parseRequested.connect(self._on_log_parse_requested)
        self.log_view.locateModRequested.connect(self._locate_mod_uid)
        self.log_view.copied.connect(lambda message: self._set_status(message, "ok"))
        self.export_drawer.closeRequested.connect(self._close_export_drawer)
        self.export_drawer.copyConfigRequested.connect(self._copy_config)
        self.export_drawer.saveServerRequested.connect(lambda: self._request_export("server"))
        self.export_drawer.exportMarkdownRequested.connect(lambda: self._request_export("markdown"))
        self.export_drawer.exportJsonRequested.connect(lambda: self._request_export("json"))
        self.export_drawer.saveRulesRequested.connect(self._on_save_rules_requested)
        self.export_drawer.copyManifestRequested.connect(self._copy_manifest)
        self.export_drawer.saveManifestRequested.connect(
            lambda manifest_format: self._request_export("manifest", manifest_format)
        )
        self.export_drawer.exportDefaultBackupRequested.connect(
            lambda: self._request_export("default_backup")
        )
        self.export_drawer.compareReferenceRequested.connect(
            self._on_compare_reference_requested
        )
        self.rules_button.clicked.connect(self._open_rules_dialog)
        self.export_button.clicked.connect(self._toggle_export_drawer)

    # ================================================================== 基础状态与提示
    def _set_status(self, text: str, tone: str = "info") -> None:
        self.status_label.setText(text)
        self.status_label.setToolTip(text)
        # tone 未变化时只更新文字，跳过 QSS 的 unpolish/polish 与重绘。
        if tone == self._status_tone and self.status_dot.property("tone") == tone:
            return
        self._status_tone = tone
        self._status_tone_polish_count += 1
        self.status_dot.setProperty("tone", tone)
        style = self.status_dot.style()
        style.unpolish(self.status_dot)
        style.polish(self.status_dot)
        self.status_dot.update()

    def _on_tab_changed(self, index: int) -> None:
        """切 Tab 时仅在视图数据版本变化时重建；相同数据直接跳过。"""
        if index == 1 and self._analysis is not None:
            self.conflict_view.set_result(self._analysis.check_result)
        elif index == 2 and self._log_result is not None:
            self.log_view.set_result(self._log_result)

    @staticmethod
    def _workshop_source_label(source: str) -> str:
        return {
            "registry": "注册表 registry",
            "libraryfolders.vdf": "libraryfolders.vdf",
            "drive_fallback": "drive_fallback",
            "default-steam-root": "默认 Steam 路径 default-steam-root",
            "home-steam-root": "用户目录 Steam 路径 home-steam-root",
            "not-found": "未找到 not-found",
            "手动指定": "手动指定",
        }.get(source, source)

    def _remember_workshop_origin(
        self,
        workshop: str,
        source: str,
        detail: str,
        *,
        detected_path: str | None = None,
    ) -> None:
        """记录本次路径命中的来源与诊断；状态栏/tooltip 在扫描后继续可查。"""
        self._workshop_source = str(source or "")
        self._workshop_detail = str(detail or "")
        if detected_path is not None:
            self._detected_workshop_path = str(detected_path or "")
        elif workshop and source:
            self._detected_workshop_path = str(workshop)
        else:
            self._detected_workshop_path = ""

    def _current_workshop_origin(self, workshop_path: str) -> tuple[str, str]:
        """返回当前扫描路径对应的来源；路径被用户改动后标为“手动指定”。"""
        current = str(workshop_path or "").strip()
        if not current:
            return "", ""
        detected = self._detected_workshop_path
        if (
            detected
            and self._workshop_source
            and os.path.normcase(os.path.normpath(current))
            == os.path.normcase(os.path.normpath(detected))
        ):
            return self._workshop_source, self._workshop_detail
        return "手动指定", ""

    @staticmethod
    def _optional_skip_hint(sort_result: Any) -> str:
        """条件顺序约束因可选 MOD 未安装/未启用被跳过时的温和提示。"""
        skipped = list(getattr(sort_result, "skipped_optional_rules", []) or [])
        if not skipped:
            return ""
        return f"已跳过 {len(skipped)} 条未安装/未启用可选 MOD 的约束。"

    def _show_error(self, title: str, message: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setText(title)
        box.setInformativeText(message)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    def _hide_progress(self) -> None:
        self.busy_bar.setVisible(False)
        self.busy_bar.setValue(0)

    def _foreground_jobs(self) -> list[str]:
        return [
            job
            for job in (
                self._bootstrap_job,
                self._scan_job,
                self._analysis_job,
                self._log_job,
                self._export_job,
                self._detect_job,
                self._preset_job,
                self._diff_job,
                self._order_job,
                self._auto_state_job,
            )
            if job
        ]

    def _hide_progress_if_idle(self) -> None:
        if not self._foreground_jobs():
            self._hide_progress()

    def _update_footer_summary(self) -> None:
        if self._scan_result is None or self._analysis is None:
            self.footer_summary.setText("等待扫描")
            return
        check = self._analysis.check_result
        text = (
            f"{len(self._scan_result.mods)} 个 MOD  ·  {len(self._enabled_uids)} 启用  ·  "
            f"{check.error_count} 未忽略错误  ·  {check.warning_count} 未忽略警告"
        )
        if check.ignored_count:
            text += f"  ·  已忽略 {check.ignored_count}（错误 {check.ignored_error_count}）"
        if self._log_result is not None:
            text += f"  ·  日志 {len(self._log_result.issues)} 条"
        self.footer_summary.setText(text)

    def _update_tab_labels(self) -> None:
        mods = len(self._scan_result.mods) if self._scan_result else 0
        self.tabs.setTabText(0, f"模组与排序  {len(self._enabled_uids)}/{mods}" if mods else "模组与排序")
        if self._analysis is not None:
            check = self._analysis.check_result
            active = len(check.active_issues)
            self.tabs.setTabText(1, f"冲突诊断  {active}" if active else "冲突诊断")
        else:
            self.tabs.setTabText(1, "冲突诊断")
        if self._log_result is not None:
            self.tabs.setTabText(2, f"日志诊断  {len(self._log_result.issues)}")
        else:
            self.tabs.setTabText(2, "日志诊断")

    def _update_toolbar_state(self) -> None:
        has_mods = self.mod_model.rowCount() > 0
        busy = bool(
            self._scan_job
            or self._analysis_job
            or self._order_job
            or self._auto_state_job
        )
        for button in (
            self.enable_all_button,
            self.disable_all_button,
            self.reset_button,
        ):
            button.setEnabled(has_mods and not busy)
        self.sort_button.setEnabled(has_mods and not busy)
        order_state_ready = (
            self._scan_result is not None
            and self._analysis is not None
            and not busy
        )
        self.source_bar.save_order_button.setEnabled(order_state_ready)
        self.source_bar.load_order_button.setEnabled(order_state_ready)

    def _rules_hint_text(self) -> str:
        if self._rules is None:
            return "规则加载中…"
        text = (
            f"规则 v{self._rules.version}  ·  {len(self._rules.layers)} 层  ·  "
            f"{len(self._rules.console_error_patterns)} 条日志模式"
        )
        if self._rules_modified:
            text += "  ·  内存已修改"
        return text

    def _apply_rules_to_ui(self) -> None:
        if self._rules is None:
            return
        self._layer_names = {layer.id: layer.name for layer in self._rules.layers}
        self.mod_model.set_layer_names(self._layer_names)
        self.source_bar.set_rules_hint(self._rules_hint_text())

    # ================================================================== 任务生命周期
    @Slot(str, str)
    def _on_job_started(self, job_id: str, kind: str) -> None:
        if job_id in self._foreground_jobs() and self.busy_bar.value() == 0:
            self.busy_bar.setValue(1)
            self.busy_bar.show()
        _ = kind

    @Slot(str, str, int, str)
    def _on_job_progress(self, job_id: str, kind: str, percent: int, message: str) -> None:
        if job_id in self._foreground_jobs():
            self.busy_bar.setValue(percent)
            self.busy_bar.show()
            self._set_status(message, "busy")
        _ = kind

    @Slot(str, str, object)
    def _on_job_finished(self, job_id: str, kind: str, result: object) -> None:
        if kind == "bootstrap":
            self._on_bootstrap_finished(job_id, result)
        elif kind == "scan":
            self._on_scan_finished(job_id, result)
        elif kind == "analysis":
            self._on_analysis_finished(job_id, result)
        elif kind == "logs":
            self._on_log_finished(job_id, result)
        elif kind == "export":
            self._on_export_finished(job_id, result)
        elif kind == "detect":
            self._on_detect_finished(job_id, result)
        elif kind == "preset_load":
            self._on_preset_finished(job_id, result)
        elif kind == "diff":
            self._on_diff_finished(job_id, result)
        elif kind == "order_load":
            self._on_order_load_finished(job_id, result)
        elif kind == "state_autoload":
            self._on_auto_state_finished(job_id, result)
        elif kind == "state_autosave":
            self._on_auto_save_finished(job_id)

    @Slot(str, str, str, str)
    def _on_job_failed(self, job_id: str, kind: str, error_type: str, message: str) -> None:
        if kind == "bootstrap":
            self._on_bootstrap_failed(job_id, error_type, message)
        elif kind == "scan":
            self._on_scan_failed(job_id, error_type, message)
        elif kind == "analysis":
            self._on_analysis_failed(job_id, error_type, message)
        elif kind == "logs":
            self._on_log_failed(job_id, error_type, message)
        elif kind == "export":
            self._on_export_failed(job_id, error_type, message)
        elif kind == "detect":
            self._on_aux_failed(job_id, "自动探测失败", message)
        elif kind == "preset_load":
            self._on_aux_failed(job_id, "载入路径预设失败", message)
        elif kind == "diff":
            self._on_diff_failed(job_id, message)
        elif kind == "order_load":
            self._on_order_load_failed(job_id, message)
        elif kind == "state_autoload":
            self._on_auto_state_failed(job_id, message)
        elif kind == "state_autosave":
            self._on_auto_save_failed(job_id, message)

    @Slot(str, str)
    def _on_job_cancelled(self, job_id: str, kind: str) -> None:
        if kind == "scan" and job_id == self._scan_job:
            self._scan_job = ""
            self.source_bar.set_scan_running(False)
            self._hide_progress_if_idle()
            self._update_toolbar_state()
            self._set_status("扫描已取消", "info")
        elif kind == "analysis" and job_id == self._analysis_job:
            self._analysis_job = ""
            self._hide_progress_if_idle()
            self._update_toolbar_state()
        elif kind == "logs" and job_id == self._log_job:
            self._log_job = ""
            self.log_view.set_busy(False)
            self._hide_progress_if_idle()
        elif kind == "diff" and job_id == self._diff_job:
            self._diff_job = ""
            self._hide_progress_if_idle()
        elif kind == "order_load" and job_id == self._order_job:
            self._order_job = ""
            self._pending_order_notice = ""
            self._pending_order_notice_missing = False
            self._hide_progress_if_idle()
            self._update_toolbar_state()
            self._set_status("载入排序快照已取消", "info")
        elif kind == "state_autoload" and job_id == self._auto_state_job:
            self._auto_state_job = ""
            self._auto_state_pending = False
            self._auto_load_after_save = False
            self._hide_progress_if_idle()
            self._update_toolbar_state()

    # ================================================================== 启动：加载规则与探测
    def _detected_version_fields(self, detected: dict[str, Any]) -> tuple[str, str, str]:
        raw = detected.get("game_version", "")
        version = ""
        if isinstance(raw, str) and raw.strip():
            try:
                version = normalize_version_text(raw)
            except ValueError:
                version = ""
        source = str(detected.get("game_version_source", "") or "")
        path = str(detected.get("game_version_path", "") or "")
        return version, source, path

    def _set_detected_version_hint(self, version: str, source: str, path: str) -> None:
        base = (
            "B42 自动选层：common + 不高于目标的最高版本层。\n"
            "启动/自动探测会只读读取本机游戏版本；可用 --version 固定目标版本。"
        )
        if self._cli_version_pinned:
            self.source_bar.set_version_hint(
                "B42 自动选层：common + 不高于目标的最高版本层", tooltip=base
            )
            return
        if version:
            hint = f"自动识别版本 {version}" + (f" · {source}" if source else "")
            tip = (
                f"已从 {path} 自动识别游戏版本 {version}。\n" if path else f"已自动识别游戏版本 {version}。\n"
            ) + base
            self.source_bar.set_version_hint(hint, tooltip=tip)
        else:
            self.source_bar.set_version_hint(
                "未自动识别版本，请手动确认",
                tooltip="未在本机常见位置找到可解析的游戏版本；保留当前目标版本，请手动确认。\n"
                + base,
            )

    def _bootstrap(self) -> None:
        if self._closing:
            return
        function = lambda _progress, _cancel: bootstrap_task(  # noqa: E731
            self._rules_path, True, self._initial.get("log_path", "")
        )
        self._bootstrap_job = self.manager.submit("bootstrap", function)
        self._set_status("正在后台加载规则并探测游戏目录…", "busy")

    def _on_bootstrap_finished(self, job_id: str, result: object) -> None:
        if job_id != self._bootstrap_job:
            return
        self._bootstrap_job = ""
        data = result if isinstance(result, dict) else {}
        rules = data.get("rules")
        detected = data.get("detected", {}) if isinstance(data.get("detected", {}), dict) else {}
        if not isinstance(rules, RulesConfig):
            self._bootstrap_ready = False
            self.source_bar.set_rules_hint("规则加载失败")
            self._hide_progress_if_idle()
            self._set_status("规则加载失败：后台任务没有返回有效的 RulesConfig。", "error")
            self._show_error("规则加载失败", "后台任务没有返回有效的 RulesConfig，请检查 rules.json。")
            return
        self._rules = rules
        self._rules_modified = False
        self._bootstrap_ready = True
        self._apply_rules_to_ui()

        workshop = (
            self._initial["workshop"]
            if "workshop" in self._initial
            else detected.get("workshop", "")
        )
        local = (
            self._initial["local"]
            if "local" in self._initial
            else detected.get("local", "")
        )
        detected_version, detected_source, detected_path = self._detected_version_fields(detected)
        version = self._initial.get("target_version")
        if version is not None:
            try:
                version = normalize_version_text(version)
            except ValueError:
                version = self.source_bar.target_version()
        elif detected_version:
            version = detected_version
        else:
            version = self.source_bar.target_version()
        log_path = (
            self._initial["log_path"]
            if "log_path" in self._initial
            else detected.get("logs", "")
        )
        self.source_bar.set_paths(workshop, local, version)
        self.log_view.set_log_path(log_path)
        self._default_log_dir = detected.get("zomboid_dir") or detected.get("logs", "")
        if "workshop" in self._initial:
            self._remember_workshop_origin(
                workshop, "手动指定", "", detected_path=workshop
            )
        else:
            workshop_source_value = str(detected.get("workshop_source", "") or "")
            self._remember_workshop_origin(
                workshop,
                workshop_source_value or ("not-found" if not workshop else ""),
                str(detected.get("workshop_detail", "") or ""),
                detected_path=workshop if workshop else "",
            )
        self._set_detected_version_hint(detected_version, detected_source, detected_path)
        hint = (
            "已加载规则 · 工坊与本地路径可随时修改后扫描"
            if workshop
            else "已加载规则 · 未自动找到工坊 108600，可手动选择路径"
        )
        if workshop and self._workshop_source:
            hint += f"（工坊来源：{self._workshop_source_label(self._workshop_source)}）"
        self.source_bar.source_hint.setText(hint)
        source_tooltip = ""
        if self._workshop_source:
            source_tooltip = f"工坊来源：{self._workshop_source_label(self._workshop_source)}"
        if self._workshop_detail:
            source_tooltip += ("\n" if source_tooltip else "") + self._workshop_detail
        self.source_bar.source_hint.setToolTip(source_tooltip)
        self._hide_progress_if_idle()
        if self._cli_version_pinned:
            status = (
                "环境已就绪：规则已加载，路径已自动探测；"
                f"保留 --version 指定的目标版本 {self.source_bar.target_version()}。"
                "点击“扫描并检查”开始。"
            )
        elif detected_version:
            status = (
                "环境已就绪：规则已加载，路径与游戏版本已自动探测"
                f"（{detected_version}，来源 {detected_source or '本机'}）。点击“扫描并检查”开始。"
            )
        else:
            status = (
                "环境已就绪：规则已加载，路径已自动探测；"
                "未自动识别游戏版本，请手动确认目标版本。点击“扫描并检查”开始。"
            )
        if workshop and self._workshop_source:
            status += f" 工坊来源：{self._workshop_source_label(self._workshop_source)}。"
        self._set_status(status, "ok")
        if self._auto_scan_on_ready:
            self._auto_scan_on_ready = False
            QTimer.singleShot(0, self._on_scan_requested)

    def _on_bootstrap_failed(self, job_id: str, error_type: str, message: str) -> None:
        if job_id != self._bootstrap_job:
            return
        self._bootstrap_job = ""
        self._hide_progress()
        self.source_bar.set_rules_hint("规则加载失败")
        self._set_status(f"规则加载失败：{message}", "error")
        self._show_error(
            "规则加载失败",
            f"{message}\n\n规则文件：{self._rules_path}\n请修复 JSON 后重新启动，或使用 --rules 指定其他规则文件。",
        )

    # ================================================================== 扫描
    def _browse_workshop(self) -> None:
        selected = self._choose_directory("选择工坊目录（通常以 108600 结尾）", self.source_bar.workshop_path())
        if selected:
            self.source_bar.set_paths(workshop=selected)
            self.source_bar.source_hint.setText("已选择工坊目录；可继续填写本地 MOD 目录，或直接扫描。")

    def _browse_local(self) -> None:
        selected = self._choose_directory("选择本地 MOD 目录（通常为 Zomboid/mods）", self.source_bar.local_path())
        if selected:
            self.source_bar.set_paths(local=selected)
            self.source_bar.source_hint.setText("已选择本地 MOD 目录；工坊目录可同时保留。")

    def _choose_directory(self, title: str, current: str) -> str:
        start = current or str(Path.home())
        return QFileDialog.getExistingDirectory(self, title, start)

    def _on_scan_requested(self) -> None:
        if self._closing:
            return
        if not self._bootstrap_ready or self._rules is None:
            self._set_status("规则仍在加载，请稍候再扫描。", "info")
            return
        version = self.source_bar.target_version()
        try:
            version = normalize_version_text(version)
        except ValueError as exc:
            self._show_error("目标版本无效", str(exc))
            return
        self.source_bar.version_combo.setCurrentText(version)
        # 取消旧任务；旧任务的结果/失败信号因为 job id 不再匹配会被忽略。
        if self._scan_job:
            self.manager.cancel(self._scan_job)
            self._scan_job = ""
        if self._analysis_job:
            self.manager.cancel(self._analysis_job)
            self._analysis_job = ""
        if self._auto_state_job:
            self.manager.cancel(self._auto_state_job)
            self._auto_state_job = ""
        self._auto_state_pending = False
        self._auto_load_after_save = False
        self._pending_disabled_uids = []
        self._cancel_order_debounce()
        self._overlap_cache = {}
        workshop = self.source_bar.workshop_path()
        local = self.source_bar.local_path()
        function = scan_task(
            workshop,
            local,
            version,
            self._rules_path,
            rules_override=self._rules,
            auto_detect_empty=not workshop and not local,
            overlap_cache=self._overlap_cache,
        )
        self._scan_job = self.manager.submit("scan", function)
        self.source_bar.set_scan_running(True)
        self._update_toolbar_state()
        self.busy_bar.setValue(1)
        self.busy_bar.show()
        self._set_status("正在后台只读扫描 MOD、计算文件哈希并分析约束…", "busy")

    def _on_scan_finished(self, job_id: str, result: object) -> None:
        if job_id != self._scan_job:
            return
        self._scan_job = ""
        self._cancel_order_debounce()
        self.source_bar.set_scan_running(False)
        if not isinstance(result, ScanAnalysis):
            self._hide_progress()
            self._set_status("扫描任务返回了意外结果。", "error")
            return
        scan_result = result.scan_result
        self.source_bar.set_paths(
            scan_result.workshop_path,
            scan_result.local_path,
            scan_result.target_version,
        )
        self._rules = result.rules
        self._apply_rules_to_ui()
        self._scan_result = scan_result
        self._analysis = None
        self._selected_uid = ""
        self._locked_uids = []
        self._ignored_keys = []
        self._pending_order_notice = ""
        self._pending_order_notice_missing = False
        self._pending_disabled_uids = []
        self._log_result = None
        self.log_view.clear_result()
        self.export_drawer.clear_saved()
        # 新扫描先装载完整模组清单，再把首轮分析结果应用到表格。
        selection_model = self.table.selectionModel()
        selection_model.blockSignals(True)
        try:
            self.mod_model.set_mods(
                scan_result.mods,
                result.analysis.enabled_uids,
                result.analysis.order_uids,
                [],
                result.analysis.sort_result,
                self._layer_names,
            )
        finally:
            selection_model.blockSignals(False)
        self._commit_analysis(result.analysis)
        self._hide_progress_if_idle()
        self._update_toolbar_state()
        count = len(scan_result.mods)
        scan_warnings = list(scan_result.warnings)
        status = f"扫描完成：发现 {count} 个 MOD，共 {sum(len(mod.files) for mod in scan_result.mods)} 个待检文件。"
        if scan_warnings:
            status += f" 有 {len(scan_warnings)} 条路径提示（悬停查看）。"
        optional_skip_hint = self._optional_skip_hint(result.analysis.sort_result)
        if optional_skip_hint:
            status += " " + optional_skip_hint
        source_label = ""
        source_detail = ""
        if scan_result.workshop_path:
            origin_source, origin_detail = self._current_workshop_origin(
                scan_result.workshop_path
            )
            source_label = self._workshop_source_label(
                origin_source or "手动指定"
            )
            source_detail = origin_detail
            status += f" 工坊来源：{source_label}。"
        self._set_status(status, "ok" if count else "info")
        tooltip_lines = list(scan_warnings)
        if source_label:
            tooltip_lines.append(f"工坊来源：{source_label}")
            if source_detail:
                tooltip_lines.append(source_detail)
        skipped_optional = list(result.analysis.sort_result.skipped_optional_rules)
        if skipped_optional:
            tooltip_lines.append(
                f"已跳过 {len(skipped_optional)} 条可选顺序约束："
            )
            tooltip_lines.extend(skipped_optional)
        if tooltip_lines:
            self.status_label.setToolTip("\n".join(tooltip_lines))
        if count == 0:
            self.empty_title.setText("没有发现可分析的 MOD")
            self.empty_subtitle.setText(
                "没有扫描到带 mod.info 或 B42 版本层的目录。\n"
                "请确认工坊路径以 108600 结尾、本地路径为 Zomboid/mods 根目录，然后重试。"
            )
        else:
            self.empty_title.setText("还没有扫描任何 MOD")
            self.empty_subtitle.setText(
                "填入工坊 108600 和本地 mods 目录，或让工具自动探测。\n"
                "扫描只读取源目录；排序、忽略与规则编辑都先在内存中预览。"
            )
        if self._auto_state and count > 0:
            self._auto_state_pending = True
            self._auto_load_after_save = False
            self._begin_auto_state_load()

    def _on_scan_failed(self, job_id: str, error_type: str, message: str) -> None:
        if job_id != self._scan_job:
            return
        self._scan_job = ""
        self.source_bar.set_scan_running(False)
        self._hide_progress_if_idle()
        self._update_toolbar_state()
        self._set_status(f"扫描失败：{message}", "error")
        self._show_error("扫描或分析失败", message)

    # ================================================================== 分析提交、提交态与回滚
    def _start_analysis(
        self,
        *,
        mode: str,
        base_order_uids: list[str],
        status_text: str,
        selected_uid: str | None = None,
        disabled_uids: list[str] | None = None,
    ) -> None:
        self._cancel_order_debounce()
        if self._scan_result is None or self._rules is None:
            return
        if self._analysis_job:
            self.manager.cancel(self._analysis_job)
            self._analysis_job = ""
        if selected_uid is not None:
            self._selected_uid = selected_uid
        self._pending_disabled_uids = (
            list(disabled_uids) if disabled_uids is not None else []
        )
        enabled = [uid for uid in self._enabled_uids if any(mod.uid == uid for mod in self._scan_result.mods)]
        enabled_set = set(enabled)
        self._enabled_uids = enabled
        self._locked_uids = [uid for uid in self._locked_uids if uid in enabled_set]
        ignored = list(self._ignored_keys)
        function = reanalysis_task(
            self._scan_result.mods,
            self._rules,
            enabled,
            ignored,
            mode=mode,
            base_order_uids=list(base_order_uids),
            locked_uids=list(self._locked_uids),
            overlap_cache=self._overlap_cache,
        )
        self._analysis_job = self.manager.submit("analysis", function)
        self.busy_bar.setValue(1)
        self.busy_bar.show()
        self._set_status(status_text, "busy")
        self._update_toolbar_state()

    def _commit_analysis(self, result: AnalysisResult) -> None:
        """把成功结果应用到模型/面板，并记录可回滚的已提交状态。"""
        pending_disabled = list(self._pending_disabled_uids)
        self._pending_disabled_uids = []
        self._analysis = result
        self._enabled_uids = list(result.enabled_uids)
        self._order_uids = list(result.order_uids)
        self._ignored_keys = list(result.ignored_keys)
        self._locked_uids = [uid for uid in self._locked_uids if uid in set(self._enabled_uids)]
        layer_result = result.sort_result
        selection_model = self.table.selectionModel()
        selection_model.blockSignals(True)
        try:
            self.mod_model.apply_analysis(
                self._enabled_uids,
                self._order_uids,
                self._locked_uids,
                layer_result,
                self._layer_names,
                disabled_uids=pending_disabled,
            )
            self._select_uid_inner(self._selected_uid)
        finally:
            selection_model.blockSignals(False)
        self._committed = {
            "analysis": result,
            "enabled_uids": list(self._enabled_uids),
            "order_uids": list(self._order_uids),
            "ignored_keys": list(self._ignored_keys),
            "locked_uids": list(self._locked_uids),
        }
        self.conflict_view.set_result(result.check_result)
        self._refresh_export_drawer()
        self._update_tab_labels()
        self._update_footer_summary()
        self._update_toolbar_state()
        self.table_stack.setCurrentIndex(1 if self.mod_model.rowCount() else 0)
        self._update_detail_for_selected()

    def _refresh_export_drawer(self) -> None:
        analysis = self._analysis
        if analysis is None or self._scan_result is None:
            self.export_drawer.set_preview("", False, "", enabled_count=0, has_mods=False)
            self.export_drawer.set_manifest_previews({}, False, "尚未扫描。")
            return
        sort_result = analysis.sort_result
        blockers = server_export_blockers(
            sort_result, analysis.check_result, analysis.config_text
        )
        reason = "；".join(blockers[:2])
        if len(blockers) > 2:
            reason += f"；等共 {len(blockers)} 项"
        self.export_drawer.set_preview(
            analysis.config_text,
            not blockers,
            reason,
            enabled_count=len(self._enabled_uids),
            has_mods=len(self._scan_result.mods) > 0,
        )
        manifest_blockers = order_export_blockers(
            sort_result, analysis.check_result
        )
        manifest_reason = "；".join(manifest_blockers[:2])
        if len(manifest_blockers) > 2:
            manifest_reason += f"；等共 {len(manifest_blockers)} 项"
        self.export_drawer.set_manifest_previews(
            analysis.manifest_texts,
            not manifest_blockers,
            manifest_reason or "当前排序或诊断未通过导出校验。",
        )

    def _restore_committed_after_failure(self) -> None:
        committed = self._committed
        if committed is None:
            return
        prior: AnalysisResult = committed["analysis"]
        self._analysis = prior
        self._enabled_uids = list(committed["enabled_uids"])
        self._order_uids = list(committed["order_uids"])
        self._ignored_keys = list(committed["ignored_keys"])
        self._locked_uids = [
            uid for uid in committed["locked_uids"] if uid in set(self._enabled_uids)
        ]
        selection_model = self.table.selectionModel()
        selection_model.blockSignals(True)
        try:
            self.mod_model.apply_analysis(
                self._enabled_uids,
                self._order_uids,
                self._locked_uids,
                prior.sort_result,
                self._layer_names,
            )
            self._select_uid_inner(self._selected_uid)
        finally:
            selection_model.blockSignals(False)
        self.conflict_view.set_result(prior.check_result)
        self._refresh_export_drawer()
        self._update_tab_labels()
        self._update_footer_summary()
        self._update_toolbar_state()
        self.table_stack.setCurrentIndex(1 if self.mod_model.rowCount() else 0)
        self._update_detail_for_selected()

    def _on_analysis_finished(self, job_id: str, result: object) -> None:
        if job_id != self._analysis_job:
            return
        self._analysis_job = ""
        if not isinstance(result, AnalysisResult):
            self._hide_progress_if_idle()
            self._set_status("分析任务返回了意外结果。", "error")
            return
        self._commit_analysis(result)
        self._hide_progress_if_idle()
        self._update_toolbar_state()
        blockers = server_export_blockers(
            result.sort_result, result.check_result, result.config_text
        )
        optional_skip_hint = self._optional_skip_hint(result.sort_result)
        skip_suffix = f" {optional_skip_hint}" if optional_skip_hint else ""
        if result.sort_result.ok:
            if blockers:
                self._set_status(
                    "硬约束已满足，但导出仍被锁定：" + "；".join(blockers[:2])
                    + ("…" if len(blockers) > 2 else "")
                    + skip_suffix,
                    "info",
                )
            elif result.sort_result.strategy == "manual":
                self._set_status(
                    "手动顺序通过全部硬约束；可以继续拖拽、或点击“智能排序”按分层权重重排。"
                    + skip_suffix,
                    "ok",
                )
            else:
                self._set_status(
                    "智能排序完成：全部硬约束满足，服务端配置片段已更新。"
                    + skip_suffix,
                    "ok",
                )
        else:
            self._set_status(
                "硬约束尚未满足：" + (result.sort_result.messages[0] if result.sort_result.messages else "存在排序冲突")
                + (" 等" if len(result.sort_result.messages) > 1 else "")
                + "。导出已锁定，详见“冲突诊断”。"
                + skip_suffix,
                "error",
            )
        notice = self._pending_order_notice
        notice_missing = self._pending_order_notice_missing
        self._pending_order_notice = ""
        self._pending_order_notice_missing = False
        if notice:
            tone = "error" if not result.sort_result.ok else ("info" if notice_missing else "ok")
            self._set_status(notice + " " + self.status_label.text(), tone)
        if optional_skip_hint:
            # 状态栏只显示数量；悬停查看逐条跳过原因（也以 INFO 显示在冲突诊断中）。
            skipped_details = list(result.sort_result.skipped_optional_rules)
            self.status_label.setToolTip(
                self.status_label.text()
                + "\n"
                + f"已跳过 {len(skipped_details)} 条可选顺序约束：\n"
                + "\n".join(skipped_details)
            )
        self._schedule_auto_state_save()

    def _on_analysis_failed(self, job_id: str, error_type: str, message: str) -> None:
        if job_id != self._analysis_job:
            return
        self._analysis_job = ""
        self._pending_order_notice = ""
        self._pending_order_notice_missing = False
        self._pending_disabled_uids = []
        self._hide_progress_if_idle()
        self._restore_committed_after_failure()
        self._set_status(f"分析失败，已恢复上一次有效预览：{message}", "error")
        self._show_error("重新分析失败", message)

    # ================================================================== 表格、勾选、锁定与拖动
    def _on_table_clicked(self, index: Any) -> None:
        # 自绘委托的 editorEvent 返回 False，因此勾选/锁定只在点击处理里切换一次；
        # 详见 ModTableDelegate.editorEvent 与 ModTableView.keyPressEvent。
        if not index.isValid():
            return
        uid = self.mod_model.uid_at(index.row())
        mod = self.mod_model.mod_by_uid(uid)
        if mod is None:
            return
        if index.column() == COL_ENABLED:
            if not mod.selectable:
                self._set_status(f"不可启用：{mod.unavailable_reason or '缺少模组 ID'}", "info")
                return
            self.mod_model.setData(
                index,
                Qt.CheckState.Unchecked if self.mod_model.is_enabled(uid) else Qt.CheckState.Checked,
                Qt.ItemDataRole.CheckStateRole,
            )
        elif index.column() == COL_LOCK:
            if self.mod_model.is_enabled(uid):
                self.mod_model.toggle_lock(uid)

    def _on_current_row_changed(self, current: Any, _previous: Any) -> None:
        if not current.isValid():
            return
        uid = self.mod_model.uid_at(current.row())
        if not uid:
            return
        self._selected_uid = uid
        self._update_detail_for_selected()
        self.detail_panel.scroll_to_top()

    def _select_uid_inner(self, uid: str) -> None:
        """调用方必须已阻塞 selectionModel 信号；这里只做选中/滚动。"""
        self.table.clearSelection()
        row = self.mod_model.row_of_uid(uid) if uid else -1
        if row < 0:
            return
        index = self.mod_model.index(row, COL_MOD)
        self.table.selectionModel().setCurrentIndex(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows,
        )
        self.table.scrollTo(index, QAbstractItemView_PositionAtCenter)

    def _restore_selection(self) -> None:
        selection_model = self.table.selectionModel()
        selection_model.blockSignals(True)
        try:
            self._select_uid_inner(self._selected_uid)
        finally:
            selection_model.blockSignals(False)
        self._update_detail_for_selected()

    def _on_enabled_changed(self, uid: str, enabled: bool) -> None:
        if self._scan_result is None or self._rules is None:
            return
        self._selected_uid = uid
        if enabled:
            if uid not in self._enabled_uids:
                self._enabled_uids.append(uid)
        else:
            self._enabled_uids = [item for item in self._enabled_uids if item != uid]
            self._locked_uids = [item for item in self._locked_uids if item != uid]
        enabled_set = set(self._enabled_uids)
        self._locked_uids = [item for item in self._locked_uids if item in enabled_set]
        base_order = self.mod_model.enabled_uids_in_order()
        self._order_uids = list(base_order)
        self._start_analysis(
            mode="auto",
            base_order_uids=base_order,
            selected_uid=uid,
            status_text="正在重新排序并检查依赖、文件覆盖与地图重叠…",
        )
        self._schedule_auto_state_save()

    def _on_lock_changed(self, uid: str, locked: bool) -> None:
        mod = self.mod_model.mod_by_uid(uid)
        if locked:
            if uid not in self._locked_uids:
                self._locked_uids.append(uid)
        else:
            self._locked_uids = [item for item in self._locked_uids if item != uid]
        if self._committed is not None:
            enabled_set = set(self._committed["enabled_uids"])
            self._committed["locked_uids"] = [
                item for item in self._committed["locked_uids"] if item in enabled_set and item != uid
            ]
            if locked and uid in enabled_set:
                self._committed["locked_uids"].append(uid)
        self._selected_uid = uid
        self._restore_selection()
        name = mod.display_name if mod else uid
        if locked:
            self._set_status(
                f"已锁定 {name} 的当前顺序位置：现在不会立即重排；下次点击“智能排序”时才固定"
                "该位置，硬约束仍优先。",
                "info",
            )
        else:
            self._set_status(
                f"已解除 {name} 的顺序锁定：当前顺序保持不变；下次“智能排序”起不再固定该位置。",
                "info",
            )
        self._schedule_auto_state_save()

    def _cancel_order_debounce(self) -> None:
        timer = getattr(self, "_order_debounce_timer", None)
        if timer is not None:
            timer.stop()
        self._pending_order_uids = None

    def _on_order_changed(self, uids: list[str]) -> None:
        if self._scan_result is None or self._rules is None:
            return
        # 拖拽期间只更新模型的行序预览；短防抖后再提交 manual 重分析，
        # 连续拖动只触发一次后台校验（松手/停止拖动后）。
        self._order_uids = list(uids)
        self._pending_order_uids = list(uids)
        self._order_debounce_timer.start(self._order_debounce_ms)

    def _on_order_debounce_timeout(self) -> None:
        uids = self._pending_order_uids
        self._pending_order_uids = None
        if self._closing or uids is None or self._scan_result is None or self._rules is None:
            return
        self._start_analysis(
            mode="manual",
            base_order_uids=list(uids),
            selected_uid=self._selected_uid,
            status_text="正在验证拖拽后的顺序是否满足全部硬约束…",
        )

    def _on_smart_sort_requested(self) -> None:
        if self._scan_result is None or self._rules is None:
            return
        base_order = self.mod_model.enabled_uids_in_order()
        self._start_analysis(
            mode="auto",
            base_order_uids=base_order,
            selected_uid=self._selected_uid,
            status_text="正在按硬约束、手动覆盖与分层权重智能排序…",
        )

    def _on_enable_all(self) -> None:
        if self._scan_result is None or self._rules is None:
            return
        current = list(self._enabled_uids)
        for mod in self._scan_result.mods:
            if mod.selectable and mod.uid not in current:
                current.append(mod.uid)
        self._enabled_uids = current
        self._locked_uids = [uid for uid in self._locked_uids if uid in set(current)]
        self._start_analysis(
            mode="auto",
            base_order_uids=current,
            selected_uid=self._selected_uid,
            status_text="正在启用全部可用模组并重新分析…",
        )

    def _on_disable_all(self) -> None:
        if self._scan_result is None or self._rules is None:
            return
        self._enabled_uids = []
        self._locked_uids = []
        self._selected_uid = ""
        self._start_analysis(
            mode="auto",
            base_order_uids=[],
            selected_uid="",
            status_text="正在停用全部模组并重新分析…",
        )

    def _on_restore_defaults(self) -> None:
        if self._scan_result is None or self._rules is None:
            return
        enabled = default_enabled_uids(self._scan_result.mods)
        self._enabled_uids = list(enabled)
        self._locked_uids = []
        self._ignored_keys = []
        self._order_uids = list(enabled)
        if self._selected_uid and not any(mod.uid == self._selected_uid for mod in self._scan_result.mods):
            self._selected_uid = ""
        self._start_analysis(
            mode="auto",
            base_order_uids=enabled,
            selected_uid=self._selected_uid,
            status_text="正在恢复默认启用集合、解锁并清除忽略项…",
        )

    # ================================================================== 冲突忽略 / 定位 / 详情
    def _on_ignore_requested(self, group_key: str) -> None:
        if not group_key or group_key in self._ignored_keys:
            return
        self._ignored_keys.append(group_key)
        base_order = self.mod_model.enabled_uids_in_order()
        self._start_analysis(
            mode="manual",
            base_order_uids=base_order,
            selected_uid=self._selected_uid,
            status_text="已忽略该诊断组（仅隐藏提示，不解除硬约束），正在刷新…",
        )
        self._schedule_auto_state_save()

    def _on_unignore_requested(self, group_key: str) -> None:
        if group_key not in self._ignored_keys:
            return
        self._ignored_keys = [item for item in self._ignored_keys if item != group_key]
        base_order = self.mod_model.enabled_uids_in_order()
        self._start_analysis(
            mode="manual",
            base_order_uids=base_order,
            selected_uid=self._selected_uid,
            status_text="已恢复显示该诊断，正在刷新…",
        )
        self._schedule_auto_state_save()

    def _locate_mod_uid(self, uid: str, path: str = "") -> None:
        if self.mod_model.mod_by_uid(uid) is None:
            self._set_status("该条目在当前扫描结果中不存在，可能已停用或被移除。", "info")
            return
        self._selected_uid = uid
        self.tabs.setCurrentIndex(0)
        self._restore_selection()
        mod = self.mod_model.mod_by_uid(uid)
        suffix = f"  ·  {path}" if path else ""
        self._set_status(f"已定位到模组：{mod.display_name if mod else uid}{suffix}", "info")

    def _update_detail_for_selected(self) -> None:
        analysis = self._analysis
        check = analysis.check_result if analysis is not None else None
        sort_result = analysis.sort_result if analysis is not None else SortResult()
        mod = self.mod_model.mod_by_uid(self._selected_uid) if self._selected_uid else None
        if mod is None:
            if self._scan_result is None:
                self.detail_panel.show_empty()
            else:
                overview_check = check if check is not None else CheckResult()
                overview_sort = sort_result
                blockers = server_export_blockers(
                    overview_sort,
                    overview_check,
                    analysis.config_text if analysis is not None else "",
                )
                self.detail_panel.show_overview(
                    self._scan_result.mods,
                    self._enabled_uids,
                    overview_sort,
                    overview_check,
                    self._layer_names,
                    export_blockers=blockers,
                )
            return
        layer_id = sort_result.layer_by_mod.get(mod.mod_id, "")
        if not layer_id and self._rules is not None:
            layer_id = self._rules.default_layer_id
        layer_name = self._layer_names.get(layer_id, layer_id or "未分层")
        priority = sort_result.priority_by_mod.get(mod.mod_id)
        reason = sort_result.reasons.get(mod.mod_id, "")
        issues: list[Any] = []
        if check is not None:
            issues = [issue for issue in check.issues if mod.uid in issue.mod_uids]
            issues.sort(key=lambda issue: (issue.ignored, SEVERITY_ORDER.get(issue.severity, 9), issue.code, issue.title))
        row = self.mod_model.row_of_uid(mod.uid)
        enabled = mod.uid in set(self._enabled_uids) and row >= 0 and self.mod_model.is_enabled(mod.uid)
        self.detail_panel.show_mod(
            mod,
            layer_id=layer_id,
            layer_name=layer_name,
            priority=priority,
            reason=reason,
            enabled=enabled,
            locked=mod.uid in set(self._locked_uids),
            position=row + 1 if enabled else None,
            issue_count=len(issues),
            issues=issues,
        )
        self.detail_panel.scroll_to_top()

    # ================================================================== 规则对话框
    def _open_rules_dialog(self) -> None:
        if self._rules is None:
            self._set_status("规则尚未加载完成，请稍候。", "info")
            return
        dialog = RulesDialog(self._rules, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.rules_result is None:
            return
        self._rules = dialog.rules_result
        self._rules_modified = True
        self._overlap_cache = {}
        self._apply_rules_to_ui()
        self._set_status("规则已更新到内存（尚未写盘）：重新分层并排序…", "info")
        if self._scan_result is not None:
            base_order = self.mod_model.enabled_uids_in_order()
            self._start_analysis(
                mode="auto",
                base_order_uids=base_order,
                selected_uid=self._selected_uid,
                status_text="正在应用内存规则：重新分层、排序并检查冲突…",
            )

    # ================================================================== 日志
    def _browse_log_directory(self) -> None:
        start = self.log_view.log_path() or str(Path.home())
        selected = QFileDialog.getExistingDirectory(self, "选择包含 console.txt / coop-console.txt 的目录", start)
        if selected:
            self.log_view.set_log_path(selected)

    def _browse_log_file(self) -> None:
        start = self.log_view.log_path() or str(Path.home())
        files, _filter = QFileDialog.getOpenFileNames(
            self,
            "选择 console.txt 或 coop-console.txt",
            start,
            "Project Zomboid 控制台 (console.txt coop-console.txt);;文本文件 (*.txt);;所有文件 (*)",
        )
        if not files:
            return
        names = {Path(item).name.casefold() for item in files}
        if len(files) > 1 and names.issubset({"console.txt", "coop-console.txt"}):
            parents = {str(Path(item).parent) for item in files}
            self.log_view.set_log_path(parents.pop() if len(parents) == 1 else files[0])
        else:
            self.log_view.set_log_path(files[0])

    def _on_log_parse_requested(self) -> None:
        if not self._bootstrap_ready or self._rules is None:
            self._set_status("规则仍在加载，请稍候再解析日志。", "info")
            return
        target = self.log_view.log_path()
        if not target:
            # 没有填写时使用启动时探测到的 Zomboid 目录。
            detected_log = getattr(self, "_default_log_dir", "")
            if not detected_log:
                self._show_error("请选择日志位置", "请填写日志目录（例如 C:\\Users\\你\\Zomboid）或直接选择 console.txt / coop-console.txt。")
                return
            target = detected_log
            self.log_view.set_log_path(target)
        if self._log_job:
            self.manager.cancel(self._log_job)
            self._log_job = ""
        mods = list(self._scan_result.mods) if self._scan_result else []
        enabled = list(self._enabled_uids)
        function = log_parse_task(target, self._rules, mods, enabled)
        self._log_job = self.manager.submit("logs", function)
        self.log_view.set_busy(True)
        self.busy_bar.setValue(1)
        self.busy_bar.show()
        self._set_status("正在后台解析控制台日志并反查已安装 MOD…", "busy")

    def _on_log_finished(self, job_id: str, result: object) -> None:
        if job_id != self._log_job:
            return
        self._log_job = ""
        self.log_view.set_busy(False)
        if not isinstance(result, LogParseResult):
            self._hide_progress_if_idle()
            self._set_status("日志任务返回了意外结果。", "error")
            return
        self._log_result = result
        self.log_view.set_result(result)
        self._update_tab_labels()
        self._update_footer_summary()
        self._hide_progress_if_idle()
        if result.missing_files:
            self._set_status(
                f"日志解析完成：{len(result.issues)} 条命中；{len(result.missing_files)} 个文件无法读取。",
                "info",
            )
        elif result.issues:
            self._set_status(
                f"日志解析完成：扫描 {len(result.scanned_files)} 个文件，命中 {len(result.issues)} 条（ERROR {result.error_count} / WARN {result.warn_count}）。",
                "ok",
            )
        else:
            self._set_status(
                f"日志解析完成：扫描 {len(result.scanned_files)} 个文件，未匹配到规则中的报错。",
                "ok",
            )

    def _on_log_failed(self, job_id: str, error_type: str, message: str) -> None:
        if job_id != self._log_job:
            return
        self._log_job = ""
        self.log_view.set_busy(False)
        self._hide_progress_if_idle()
        self._set_status(f"日志解析失败：{message}", "error")
        self._show_error("日志解析失败", message)

    # ================================================================== 自动探测 / 路径预设
    def _on_auto_detect_requested(self) -> None:
        if self._detect_job:
            self.manager.cancel(self._detect_job)
            self._detect_job = ""
        current_log_path = self.log_view.log_path()
        function = lambda _progress, _cancel: autodetect_game_directories(  # noqa: E731
            log_path=current_log_path
        )
        self._detect_job = self.manager.submit("detect", function)
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("正在后台探测本机工坊 108600、Zomboid/mods、日志目录与游戏版本…", "busy")

    def _on_detect_finished(self, job_id: str, result: object) -> None:
        if job_id != self._detect_job:
            return
        self._detect_job = ""
        self._hide_progress_if_idle()
        detected = result if isinstance(result, dict) else {}
        if detected.get("workshop"):
            self.source_bar.set_paths(workshop=detected["workshop"])
        if detected.get("local"):
            self.source_bar.set_paths(local=detected["local"])
        if not self.log_view.log_path() and detected.get("logs"):
            self.log_view.set_log_path(detected["logs"])
        self._default_log_dir = detected.get("zomboid_dir") or detected.get("logs", "")
        detected_version, detected_source, detected_path = self._detected_version_fields(detected)
        if not self._cli_version_pinned and detected_version:
            self.source_bar.set_paths(target_version=detected_version)
        self._set_detected_version_hint(detected_version, detected_source, detected_path)
        if self._cli_version_pinned:
            version_message = (
                f"保留 --version 指定的目标版本 {self.source_bar.target_version()}"
            )
        elif detected_version:
            version_message = f"已自动识别游戏版本 {detected_version}（{detected_source or '本机'}）"
        else:
            version_message = "未自动识别游戏版本，请手动确认目标版本"
        workshop_source = str(detected.get("workshop_source", "") or "")
        workshop_detail = str(detected.get("workshop_detail", "") or "")
        if detected.get("workshop"):
            self._remember_workshop_origin(
                detected["workshop"],
                workshop_source or "自动探测",
                workshop_detail,
                detected_path=detected["workshop"],
            )
            source_label = self._workshop_source_label(workshop_source or "自动探测")
            hint = "自动探测完成：已填入工坊 108600 与本地 MOD 目录"
            if workshop_source:
                hint += f"（{source_label}）"
            self.source_bar.source_hint.setText(hint)
            self.source_bar.source_hint.setToolTip(
                (
                    f"工坊来源：{source_label}\n{workshop_detail}"
                    if workshop_source
                    else workshop_detail
                )
            )
            source_suffix = f" 工坊来源：{source_label}。" if workshop_source else ""
            self._set_status(
                f"自动探测完成：已更新路径；{version_message}。{source_suffix}"
                "点击“扫描并检查”开始只读分析。",
                "ok" if detected_version or self._cli_version_pinned else "info",
            )
        else:
            self._remember_workshop_origin(
                "",
                workshop_source or "not-found",
                workshop_detail,
                detected_path="",
            )
            self.source_bar.source_hint.setText("自动探测完成：未找到工坊 108600，可手动选择或保留留空")
            source_label = self._workshop_source_label(workshop_source or "not-found")
            self.source_bar.source_hint.setToolTip(
                f"工坊来源：{source_label}\n{workshop_detail}" if workshop_detail else ""
            )
            self._set_status(
                f"未自动找到 Steam 工坊 108600；本地默认路径已填入；{version_message}。",
                "info",
            )

    def _on_aux_failed(self, job_id: str, title: str, message: str) -> None:
        if job_id == self._detect_job:
            self._detect_job = ""
        if job_id == self._preset_job:
            self._preset_job = ""
        self._hide_progress_if_idle()
        self._set_status(f"{title}：{message}", "error")
        self._show_error(title, message)

    def _on_load_preset_requested(self) -> None:
        filename, _filter = QFileDialog.getOpenFileName(
            self,
            "载入路径预设",
            str(Path.home()),
            "路径预设 (*.json);;所有文件 (*)",
        )
        if not filename:
            return
        if self._preset_job:
            self.manager.cancel(self._preset_job)
            self._preset_job = ""
        self._preset_job = self.manager.submit("preset_load", load_preset_task(filename))
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("正在后台读取路径预设…", "busy")

    def _on_preset_finished(self, job_id: str, result: object) -> None:
        if job_id != self._preset_job:
            return
        self._preset_job = ""
        self._hide_progress_if_idle()
        if not isinstance(result, dict):
            self._set_status("路径预设内容无效。", "error")
            return
        self.source_bar.set_paths(
            result.get("workshop", ""),
            result.get("local", ""),
            result.get("target_version") or self.source_bar.target_version(),
        )
        self.log_view.set_log_path(result.get("log_path", ""))
        self.source_bar.source_hint.setText("已载入路径预设；点击“扫描并检查”开始只读分析。")
        self._set_status("路径预设已载入：工坊、本地目录、目标版本与日志位置已更新（不会自动扫描）。", "ok")

    def _on_save_preset_requested(self) -> None:
        if not self._bootstrap_ready or self._rules is None:
            self._set_status("规则仍在加载，请稍候。", "info")
            return
        default_name = "pz-mod-manager-preset.json"
        path = self._ask_save_path("保存路径预设", default_name, "路径预设 (*.json)", ".json")
        if not path:
            return
        preset = {
            "schema": "pz-mod-manager-preset/1",
            "workshop": self.source_bar.workshop_path(),
            "local": self.source_bar.local_path(),
            "target_version": self.source_bar.target_version(),
            "log_path": self.log_view.log_path(),
        }
        self._start_aux_export("preset", path, preset)

    # ------------------------------------------------------------------ 统一状态快照 / 自动持久化
    def _enabled_mod_ids_in_ui_order(self) -> list[str]:
        if self._scan_result is None:
            return []
        by_uid = {mod.uid: mod for mod in self._scan_result.mods}
        return [
            by_uid[uid].mod_id
            for uid in self.mod_model.enabled_uids_in_order()
            if uid in by_uid and by_uid[uid].mod_id
        ]

    def _locked_mod_ids_in_ui_order(self) -> list[str]:
        if self._scan_result is None:
            return []
        by_uid = {mod.uid: mod for mod in self._scan_result.mods}
        locked = set(self._locked_uids)
        return [
            by_uid[uid].mod_id
            for uid in self.mod_model.enabled_uids_in_order()
            if uid in locked and uid in by_uid and by_uid[uid].mod_id
        ]

    def _disabled_mod_ids_in_ui_order(self) -> list[str]:
        if self._scan_result is None:
            return []
        by_uid = {mod.uid: mod for mod in self._scan_result.mods}
        enabled_uids = set(self.mod_model.enabled_uids_in_order())
        result: list[str] = []
        for row in range(self.mod_model.rowCount()):
            uid = self.mod_model.uid_at(row)
            mod = by_uid.get(uid)
            if mod is None or not mod.selectable or not mod.mod_id:
                continue
            if uid not in enabled_uids:
                result.append(mod.mod_id)
        return result

    def _current_state_snapshot(self) -> OrderSnapshot | None:
        if self._scan_result is None or self._analysis is None:
            return None
        try:
            target_version = normalize_version_text(self.source_bar.target_version())
        except ValueError:
            target_version = self._scan_result.target_version
        try:
            return build_order_snapshot(
                target_version,
                self._enabled_mod_ids_in_ui_order(),
                self._locked_mod_ids_in_ui_order(),
                self._ignored_keys,
                disabled_mod_ids=self._disabled_mod_ids_in_ui_order(),
            )
        except ValueError:
            return None

    @staticmethod
    def _snapshot_notice(plan: Any, origin: str) -> str:
        prefix = "已自动恢复上次状态" if origin == "auto" else "已载入状态快照"
        parts = [
            f"{prefix}：启用 {len(plan.enabled_uids)}、禁用 {len(plan.disabled_uids)}、"
            f"锁定 {len(plan.locked_uids)}。"
        ]
        if plan.new_mod_ids:
            names = "、".join(plan.new_mod_ids[:6])
            if len(plan.new_mod_ids) > 6:
                names += "…"
            parts.append(
                f"检测到 {len(plan.new_mod_ids)} 个新 MOD，已保留原有排序与启用状态"
                f"（默认未启用）：{names}。"
            )
        if plan.removed_mod_ids:
            names = "、".join(plan.removed_mod_ids[:6])
            if len(plan.removed_mod_ids) > 6:
                names += "…"
            parts.append(
                f"已跳过 {len(plan.removed_mod_ids)} 个已移除或不可用的 MOD：{names}。"
            )
        parts.extend(plan.warnings)
        return " ".join(parts)

    def _apply_snapshot_to_current_scan(
        self, snapshot: OrderSnapshot, *, origin: str
    ) -> bool:
        if self._scan_result is None or self._rules is None:
            self._set_status("当前没有可用于匹配的扫描结果，请先扫描并检查。", "error" if origin == "manual" else "info")
            return False
        try:
            current_target = normalize_version_text(self.source_bar.target_version())
        except ValueError:
            current_target = self._scan_result.target_version
        try:
            plan = apply_order_snapshot(snapshot, self._scan_result.mods, current_target)
        except ValueError as exc:
            if origin == "manual":
                self._set_status(f"载入状态快照失败：{exc}", "error")
                self._show_error("载入状态快照失败", str(exc))
            else:
                self._set_status(f"未能自动恢复上次状态：{exc}；已按默认顺序继续。", "info")
            return False
        self._enabled_uids = list(plan.enabled_uids)
        self._locked_uids = list(plan.locked_uids)
        self._ignored_keys = list(plan.ignored_keys)
        self._order_uids = list(plan.order_uids)
        selected = (
            self._selected_uid
            if self._selected_uid in set(plan.enabled_uids)
            else (plan.enabled_uids[0] if plan.enabled_uids else "")
        )
        self._selected_uid = selected
        self._pending_order_notice = self._snapshot_notice(plan, origin)
        self._pending_order_notice_missing = bool(
            plan.new_mod_ids or plan.removed_mod_ids or plan.warnings
        )
        self._start_analysis(
            mode="manual",
            base_order_uids=list(plan.order_uids),
            selected_uid=selected,
            disabled_uids=list(plan.disabled_uids),
            status_text=(
                "正在自动恢复上次状态并重新校验硬约束…"
                if origin == "auto"
                else "正在按状态快照恢复启用 / 顺序 / 锁定并重新校验硬约束…"
            ),
        )
        return True

    def _begin_auto_state_load(self) -> None:
        if not self._auto_state or not self._auto_state_pending:
            return
        if self._scan_result is None or not self._scan_result.mods:
            self._auto_state_pending = False
            return
        if self._pending_autosave is not None:
            self._drain_auto_save()
        if self._autosave_job:
            self._auto_load_after_save = True
            return
        self._auto_state_pending = False
        self._auto_load_after_save = False
        self._auto_state_job = self.manager.submit(
            "state_autoload", load_auto_state_task(str(self._state_path))
        )
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("扫描完成，正在读取上次状态并增量合并…", "busy")
        self._update_toolbar_state()

    def _schedule_auto_state_save(self) -> None:
        if not self._auto_state or self._closing:
            return
        if self._auto_state_job or self._auto_state_pending or self._auto_load_after_save:
            return
        snapshot = self._current_state_snapshot()
        if snapshot is None:
            return
        self._pending_autosave = snapshot.to_dict()
        self._drain_auto_save()

    def _drain_auto_save(self) -> None:
        if self._autosave_job or self._pending_autosave is None:
            return
        payload = self._pending_autosave
        self._pending_autosave = None
        self._autosave_job = self.manager.submit(
            "state_autosave", save_auto_state_task(str(self._state_path), payload)
        )

    def _on_auto_state_finished(self, job_id: str, result: object) -> None:
        if job_id != self._auto_state_job:
            return
        self._auto_state_job = ""
        self._hide_progress_if_idle()
        self._update_toolbar_state()
        if result is None:
            # 首次运行没有上次状态：为当前默认状态建立基线（仅当扫描到 MOD）。
            if self._auto_state and self._scan_result is not None and self._scan_result.mods:
                self._schedule_auto_state_save()
            return
        if not isinstance(result, OrderSnapshot):
            self._set_status("上次状态返回意外结果，已按默认顺序继续。", "info")
            return
        self._apply_snapshot_to_current_scan(result, origin="auto")

    def _on_auto_state_failed(self, job_id: str, message: str) -> None:
        if job_id != self._auto_state_job:
            return
        self._auto_state_job = ""
        self._auto_state_pending = False
        self._auto_load_after_save = False
        self._hide_progress_if_idle()
        self._update_toolbar_state()
        if not self._closing:
            self._set_status(
                "扫描完成；未能自动恢复上次状态：" + message + "；已按默认顺序继续。",
                "info",
            )

    def _on_auto_save_finished(self, job_id: str) -> None:
        if job_id != self._autosave_job:
            return
        self._autosave_job = ""
        if self._pending_autosave is not None:
            self._drain_auto_save()
            return
        if self._auto_load_after_save:
            self._auto_load_after_save = False
            if self._auto_state_pending:
                self._begin_auto_state_load()

    def _on_auto_save_failed(self, job_id: str, message: str) -> None:
        if job_id != self._autosave_job:
            return
        self._autosave_job = ""
        self._pending_autosave = None
        if self._auto_load_after_save:
            self._auto_load_after_save = False
            if self._auto_state_pending:
                self._begin_auto_state_load()
        if not self._closing:
            self._set_status("自动保存状态失败：" + message, "info")

    def _save_state_on_exit(self) -> None:
        if not self._auto_state:
            return
        if self._auto_state_job or self._auto_state_pending or self._auto_load_after_save:
            return
        snapshot = self._current_state_snapshot()
        if snapshot is None:
            return
        for job in (
            self._bootstrap_job,
            self._scan_job,
            self._analysis_job,
            self._log_job,
            self._export_job,
            self._detect_job,
            self._preset_job,
            self._diff_job,
            self._order_job,
            self._auto_state_job,
            self._autosave_job,
        ):
            if job:
                self.manager.cancel(job)
        self._autosave_job = ""
        self._pending_autosave = None
        self.manager.pool.waitForDone(1000)
        self.manager.submit(
            "state_exit_save",
            save_auto_state_task(str(self._state_path), snapshot.to_dict()),
        )
        self.manager.pool.waitForDone(1500)

    def _on_save_order_requested(self) -> None:
        if not self._bootstrap_ready or self._rules is None:
            self._set_status("规则仍在加载，请稍候。", "info")
            return
        if self._scan_result is None or self._analysis is None:
            self._set_status("请先完成扫描并检查，再保存状态快照。", "info")
            return
        if self._scan_job or self._analysis_job or self._order_job or self._auto_state_job:
            self._set_status("分析任务尚未完成，请等待结束后再保存状态快照。", "info")
            return
        if self._export_job:
            self._set_status("已有导出任务正在进行，请等待其完成后再试。", "info")
            return
        try:
            target_version = normalize_version_text(self.source_bar.target_version())
        except ValueError as exc:
            self._show_error("目标版本无效", str(exc))
            return
        path = self._ask_save_path(
            "保存当前 MOD 状态快照",
            STATE_SNAPSHOT_FILENAME,
            "MOD 状态快照 (*.json)",
            ".json",
        )
        if not path:
            return
        try:
            snapshot = build_order_snapshot(
                target_version,
                self._enabled_mod_ids_in_ui_order(),
                self._locked_mod_ids_in_ui_order(),
                self._ignored_keys,
                disabled_mod_ids=self._disabled_mod_ids_in_ui_order(),
            )
        except ValueError as exc:
            self._show_error("无法保存状态快照", str(exc))
            return
        self._start_aux_export(
            "order_snapshot", path, order_snapshot=snapshot.to_dict()
        )

    def _on_load_order_requested(self) -> None:
        if self._scan_result is None or self._analysis is None or self._rules is None:
            self._set_status("请先完成扫描并检查，再载入状态快照。", "info")
            return
        if self._scan_job or self._analysis_job or self._order_job or self._auto_state_job:
            self._set_status("分析任务尚未完成，请等待结束后再载入状态快照。", "info")
            return
        filename, _selected = QFileDialog.getOpenFileName(
            self,
            "载入状态快照",
            str(Path(self._default_save_start(STATE_SNAPSHOT_FILENAME)).parent),
            "MOD 状态快照 (*.json);;所有文件 (*)",
        )
        if not filename:
            return
        self._order_job = self.manager.submit(
            "order_load", load_order_snapshot_task(filename)
        )
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("正在后台读取状态快照…", "busy")
        self._update_toolbar_state()

    def _on_order_load_finished(self, job_id: str, result: object) -> None:
        if job_id != self._order_job:
            return
        self._order_job = ""
        self._hide_progress_if_idle()
        if not isinstance(result, OrderSnapshot):
            self._set_status("状态快照任务返回了意外结果。", "error")
            self._update_toolbar_state()
            return
        self._apply_snapshot_to_current_scan(result, origin="manual")
        self._update_toolbar_state()

    def _on_order_load_failed(self, job_id: str, message: str) -> None:
        if job_id != self._order_job:
            return
        self._order_job = ""
        self._pending_order_notice = ""
        self._pending_order_notice_missing = False
        self._hide_progress_if_idle()
        self._update_toolbar_state()
        self._set_status(f"载入状态快照失败：{message}", "error")
        self._show_error("载入状态快照失败", message)

    def _start_aux_export(
        self,
        kind: str,
        path: str,
        preset: dict[str, str] | None = None,
        order_snapshot: dict[str, Any] | None = None,
    ) -> None:
        if self._rules is None:
            return
        if self._export_job:
            self._set_status("已有导出任务正在进行，请等待其完成后再试。", "info")
            return
        mods = list(self._scan_result.mods) if self._scan_result else []
        request = ExportRequest(
            kind=kind,
            destination=path,
            mods=mods,
            rules=self._rules,
            target_version=self.source_bar.target_version(),
            workshop_path=self.source_bar.workshop_path(),
            local_path=self.source_bar.local_path(),
            preset=preset,
            order_snapshot=order_snapshot,
        )
        self._export_kind_for_job = kind
        self._export_format_for_job = ""
        self._export_job = self.manager.submit("export", export_task(request))
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("正在后台显式写出文件…", "busy")

    # ================================================================== 导出抽屉与显式保存
    def _sync_export_button(self) -> None:
        self.export_button.setText("收起导出" if self.export_drawer.isVisible() else "导出中心")

    def _position_export_drawer(self) -> None:
        if not hasattr(self, "export_drawer"):
            return
        width = 390
        margin = 10
        x = max(margin, self.width() - width - margin)
        y = 86
        height = max(280, self.height() - y - margin)
        self.export_drawer.setGeometry(QRect(x, y, width, height))

    def _toggle_export_drawer(self) -> None:
        if self.export_drawer.isVisible():
            self._close_export_drawer()
        else:
            self._refresh_export_drawer()
            self._position_export_drawer()
            self.export_drawer.show()
            self.export_drawer.raise_()
            self._sync_export_button()

    def _close_export_drawer(self) -> None:
        self.export_drawer.hide()
        self._sync_export_button()

    def _on_escape(self) -> None:
        if self.export_drawer.isVisible():
            self._close_export_drawer()

    def _copy_config(self) -> None:
        if self._analysis is None or not self._analysis.config_available:
            self._set_status("当前没有可复制的有效服务端配置片段。", "info")
            return
        QApplication.clipboard().setText(self._analysis.config_text.rstrip("\n") + "\n")
        self.export_drawer.show_saved("已复制 Mods= / WorkshopItems= 片段到剪贴板。")
        self._set_status("已复制服务端配置片段到剪贴板（没有写入任何文件）。", "ok")

    def _copy_manifest(self, manifest_format: str) -> None:
        analysis = self._analysis
        if (
            analysis is None
            or not analysis.manifest_available
            or manifest_format not in SINGLEPLAYER_MANIFEST_LABELS
        ):
            self._set_status("当前没有可复制的有效单机纯 ID 清单。", "info")
            return
        text = analysis.manifest_texts.get(manifest_format, "")
        QApplication.clipboard().setText(text)
        label = SINGLEPLAYER_MANIFEST_LABELS.get(manifest_format, manifest_format)
        if not text:
            count = 0
        elif manifest_format == "newline":
            count = len([line for line in text.splitlines() if line.strip()])
        else:
            count = len(text.split(";" if manifest_format == "semicolon" else ","))
        self.export_drawer.show_saved(
            f"已复制单机纯 ID 清单（{label}）到剪贴板。\n未写入任何文件。"
        )
        self._set_status(
            f"已复制单机纯 ID 清单（{label}）到剪贴板，共 {count} 个 MOD；没有写入任何文件。",
            "ok",
        )

    def _default_save_start(self, filename: str) -> str:
        try:
            from PySide6.QtCore import QStandardPaths

            base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        except Exception:
            base = ""
        return str(Path(base or str(Path.home())) / filename)

    def _ask_save_path(self, title: str, default_name: str, file_filter: str, suffix: str) -> str:
        filename, _selected = QFileDialog.getSaveFileName(
            self, title, self._default_save_start(default_name), file_filter
        )
        if not filename:
            return ""
        path = Path(filename)
        if not path.suffix:
            path = Path(str(path) + suffix)
        return str(path)

    def _request_export(self, kind: str, manifest_format: str = "newline") -> None:
        if self._scan_result is None or self._analysis is None or self._rules is None:
            self._set_status("请先完成扫描并等待分析结束。", "info")
            return
        if self._analysis_job or self._scan_job:
            self._set_status("分析任务尚未完成，请等待其结束再导出，避免写出过期顺序。", "info")
            return
        if self._export_job:
            self._set_status("已有导出任务正在进行，请等待其完成后再试。", "info")
            return
        if kind in ("manifest", "default_backup"):
            blockers = order_export_blockers(
                self._analysis.sort_result, self._analysis.check_result
            )
            if blockers:
                detail = "；".join(blockers[:2])
                if len(blockers) > 2:
                    detail += f"；等共 {len(blockers)} 项"
                display = "单机纯 ID 清单" if kind == "manifest" else "default.txt 备份副本"
                self._set_status(f"{display}暂不可导出：{detail}", "error")
                self._show_error(
                    f"{display}已锁定",
                    "当前排序或诊断未通过导出校验，尚未写出任何文件。\n"
                    "请先处理“冲突诊断”中的阻断项，或调整启用项后再试。\n\n" + detail,
                )
                return
        if kind in ("server", "markdown", "json", "manifest", "default_backup") and not self.export_drawer.isVisible():
            self._toggle_export_drawer()
        if kind == "manifest" and manifest_format not in SINGLEPLAYER_MANIFEST_LABELS:
            self._set_status(f"未知的单机清单格式：{manifest_format}", "error")
            return
        specs = {
            "server": ("保存服务端配置片段（显式保存，仅 .txt）", "server-settings-snippet.txt", "服务端配置片段 (*.txt)", ".txt"),
            "markdown": ("导出 Markdown 诊断报告", "pz-mod-report.md", "Markdown 报告 (*.md)", ".md"),
            "json": ("导出 JSON 诊断报告", "pz-mod-report.json", "JSON 报告 (*.json)", ".json"),
            "default_backup": (
                "导出 default.txt 备份副本（仅另存为，不写入游戏目录）",
                "default-backup.txt",
                "default.txt 备份副本 (*.txt)",
                ".txt",
            ),
        }
        if kind == "manifest":
            manifest_names = {
                "newline": "singleplayer-mods-newline.txt",
                "semicolon": "singleplayer-mods-semicolon.txt",
                "comma": "singleplayer-mods-comma.txt",
            }
            manifest_label = SINGLEPLAYER_MANIFEST_LABELS[manifest_format]
            specs["manifest"] = (
                f"保存单机纯 ID 清单（{manifest_label}）",
                manifest_names[manifest_format],
                "纯 ID 清单 (*.txt)",
                ".txt",
            )
        title, default_name, file_filter, suffix = specs[kind]
        path = self._ask_save_path(title, default_name, file_filter, suffix)
        if not path:
            return
        request = ExportRequest(
            kind=kind,
            destination=path,
            mods=list(self._scan_result.mods),
            rules=self._rules,
            target_version=self._scan_result.target_version,
            workshop_path=self._scan_result.workshop_path,
            local_path=self._scan_result.local_path,
            enabled_uids=list(self._enabled_uids),
            order_uids=self.mod_model.enabled_uids_in_order(),
            ignored_keys=list(self._ignored_keys),
            log_result=self._log_result,
            manifest_format=manifest_format,
        )
        self._export_kind_for_job = kind
        self._export_format_for_job = manifest_format if kind == "manifest" else ""
        self._export_job = self.manager.submit("export", export_task(request))
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("正在后台复核硬约束并显式写出导出文件…", "busy")

    def _on_save_rules_requested(self) -> None:
        if self._rules is None:
            self._set_status("规则尚未加载完成，请稍候。", "info")
            return
        if self._export_job:
            self._set_status("已有导出任务正在进行，请等待其完成后再试。", "info")
            return
        path = self._ask_save_path("保存 rules.json", "rules.json", "规则文件 (*.json)", ".json")
        if path:
            self._start_aux_export("rules", path)

    def _on_export_finished(self, job_id: str, result: object) -> None:
        if job_id != self._export_job:
            return
        self._export_job = ""
        kind = self._export_kind_for_job
        self._export_kind_for_job = ""
        manifest_format = self._export_format_for_job
        self._export_format_for_job = ""
        self._hide_progress_if_idle()
        path = getattr(result, "path", "")
        labels = {
            "server": "服务端配置片段",
            "markdown": "Markdown 诊断报告",
            "json": "JSON 诊断报告",
            "rules": "rules.json",
            "preset": "路径预设",
            "manifest": "单机纯 ID 清单",
            "default_backup": "default.txt 备份副本",
            "order_snapshot": "MOD 状态快照",
        }
        label = labels.get(kind, "导出文件")
        if kind == "order_snapshot":
            message = (
                f"已保存 MOD 状态快照：\n{path}\n"
                "包含目标版本、启用/禁用、当前顺序、锁定项与忽略项；"
                "不会修改游戏 MOD、存档或路径预设。"
            )
            if self._analysis is not None and not self._analysis.sort_result.ok:
                message += "\n提示：保存时当前排序仍有未满足的硬约束；载入后仍会重新校验。"
        elif kind == "default_backup":
            label = "default.txt 备份副本"
            message = (
                f"已保存 default.txt 备份副本：\n{path}\n"
                "结构：VERSION = 1 / mods / maps；mods 含当前启用且已排序的 MOD，"
                "maps 含这些 MOD 的 media/maps 文件夹。\n"
                "未写入或覆盖游戏目录中的 Zomboid\\mods\\default.txt。"
            )
        elif kind == "manifest":
            format_label = SINGLEPLAYER_MANIFEST_LABELS.get(manifest_format, manifest_format)
            format_hint = {
                "newline": "每行一个 mod_id，先加载的在前。",
                "semicolon": "分隔符格式：以 ; 连接的纯 mod_id，按加载顺序排列。",
                "comma": "分隔符格式：以 , 连接的纯 mod_id，按加载顺序排列。",
            }.get(manifest_format, "")
            label = f"单机纯 ID 清单（{format_label}）"
            message = (
                f"已保存 {label}：\n{path}\n{format_hint}"
                "仅含 mod_id，不含 Mods= 前缀，也不修改任何游戏文件。"
            )
        elif kind == "rules" and path and self._rules is not None:
            if self._rules.source_path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(self._rules.source_path)):
                self._rules_modified = False
                self.source_bar.set_rules_hint(self._rules_hint_text())
                message = f"已保存 {label}：\n{path}\n内存规则已与源文件同步。"
            else:
                message = f"已保存 {label} 副本：\n{path}\n当前内存规则仍保持“已修改”状态，不会自动覆盖源规则文件。"
        else:
            message = f"已保存 {label}：\n{path}"
        if self.export_drawer.isVisible():
            self.export_drawer.show_saved(message)
        elif kind in ("markdown", "json", "server", "rules", "manifest", "default_backup", "order_snapshot"):
            self._refresh_export_drawer()
            self._position_export_drawer()
            self.export_drawer.show()
            self.export_drawer.raise_()
            self.export_drawer.show_saved(message)
            self._sync_export_button()
        self._set_status(f"已显式保存{label}：{path}", "ok")

    def _on_export_failed(self, job_id: str, error_type: str, message: str) -> None:
        if job_id != self._export_job:
            return
        self._export_job = ""
        self._export_kind_for_job = ""
        self._export_format_for_job = ""
        self._hide_progress_if_idle()
        if isinstance(error_type, str) and error_type in ("ExportBlockedError", "Blocked"):
            self._set_status(message, "error")
        else:
            self._set_status(f"导出失败：{message}", "error")
        self._show_error("导出未完成", message)

    # ================================================================== 参考清单 / 存档 Diff（只读）
    def _on_compare_reference_requested(self) -> None:
        if self._scan_result is None or self._analysis is None or self._rules is None:
            self._set_status("请先完成扫描并等待分析结束，再对比参考清单。", "info")
            return
        if self._scan_job or self._analysis_job:
            self._set_status("分析任务尚未完成，请等待结束后再对比参考清单。", "info")
            return
        blockers = order_export_blockers(
            self._analysis.sort_result, self._analysis.check_result
        )
        if blockers:
            detail = "；".join(blockers[:2])
            if len(blockers) > 2:
                detail += f"；等共 {len(blockers)} 项"
            self._set_status(
                "当前排序或诊断未通过导出校验，无法确定正式启用顺序：" + detail,
                "error",
            )
            self._show_error(
                "暂时无法对比参考清单",
                "当前排序或诊断尚未通过导出校验，无法确定正式启用顺序。\n"
                "请先处理“冲突诊断”中的阻断项后再进行对比。\n\n" + detail,
            )
            return
        filename, _selected = QFileDialog.getOpenFileName(
            self,
            "选择参考清单 / 存档配置（只读）",
            str(Path(self._default_save_start("placeholder")).parent),
            "参考清单 (*.json *.txt *.ini);;所有文件 (*)",
        )
        if not filename:
            return
        if self._diff_job:
            self.manager.cancel(self._diff_job)
            self._diff_job = ""
        function = diff_task(filename, list(self._analysis.sort_result.order))
        self._diff_job = self.manager.submit("diff", function)
        self.busy_bar.setValue(2)
        self.busy_bar.show()
        self._set_status("正在后台只读解析参考清单并对比当前启用顺序…", "busy")

    def _on_diff_finished(self, job_id: str, result: object) -> None:
        if job_id != self._diff_job:
            return
        self._diff_job = ""
        self._hide_progress_if_idle()
        if not isinstance(result, ModListDiff):
            self._set_status("参考清单对比任务返回了意外结果。", "error")
            return
        if self._diff_dialog is not None:
            try:
                self._diff_dialog.close()
            except RuntimeError:
                pass
        dialog = DiffDialog(result, self)
        dialog.copied.connect(lambda message: self._set_status(message, "ok"))
        self._diff_dialog = dialog
        dialog.show()
        dialog.raise_()
        if result.identical:
            self._set_status(
                "参考清单对比完成：当前启用顺序与参考文件完全一致（只读，未修改参考文件）。",
                "ok",
            )
        else:
            self._set_status(
                f"参考清单对比完成：新增 {len(result.added)} · 缺失/移除 {len(result.removed)} · "
                f"顺序变化 {len(result.order_changed)}（只读，未修改参考文件）。",
                "ok",
            )

    def _on_diff_failed(self, job_id: str, message: str) -> None:
        if job_id != self._diff_job:
            return
        self._diff_job = ""
        self._hide_progress_if_idle()
        self._set_status(f"参考清单对比失败：{message}", "error")
        self._show_error("参考清单对比失败", message)

    # ================================================================== 窗口生命周期
    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._position_export_drawer()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._position_export_drawer()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._save_state_on_exit()
        self._closing = True
        self._cancel_order_debounce()
        for job in (
            self._bootstrap_job,
            self._scan_job,
            self._analysis_job,
            self._log_job,
            self._export_job,
            self._detect_job,
            self._preset_job,
            self._diff_job,
            self._order_job,
        ):
            if job:
                self.manager.cancel(job)
        self.manager.shutdown()
        super().closeEvent(event)


QAbstractItemView_PositionAtCenter = QAbstractItemView.ScrollHint.PositionAtCenter
