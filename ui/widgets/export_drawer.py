"""右侧导出抽屉：服务端配置、单机纯 ID 清单、报告/规则导出与参考清单 Diff 入口。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QTextOption
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.exporter import (
    SINGLEPLAYER_MANIFEST_FORMATS,
    SINGLEPLAYER_MANIFEST_LABELS,
)


_MANIFEST_BASE_HINT = (
    "按当前加载顺序（先加载的在前）输出已启用 MOD 的纯 mod_id，不含 Mods= 前缀。"
    "校验口径与服务端片段一致；锁定条件不满足时不可导出。"
)


class ExportDrawer(QFrame):
    closeRequested = Signal()
    copyConfigRequested = Signal()
    saveServerRequested = Signal()
    exportMarkdownRequested = Signal()
    exportJsonRequested = Signal()
    saveRulesRequested = Signal()
    manifestFormatChanged = Signal(str)
    copyManifestRequested = Signal(str)
    saveManifestRequested = Signal(str)
    exportDefaultBackupRequested = Signal()
    compareReferenceRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("exportDrawer")
        self.setMinimumWidth(374)
        self.setMaximumWidth(398)
        self._available = False
        self._manifest_texts: dict[str, str] = {}
        self._manifest_available = False
        self._manifest_reason = "尚未扫描。"
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("exportScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("exportScrollContent")
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("导出中心")
        title.setObjectName("drawerTitle")
        subtitle = QLabel("只读分析 · 显式保存")
        subtitle.setObjectName("drawerEyebrow")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        close_button = QPushButton("×")
        close_button.setObjectName("drawerCloseButton")
        close_button.setFixedSize(30, 30)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.setToolTip("收起导出抽屉")
        close_button.clicked.connect(lambda _checked=False: self.closeRequested.emit())
        header.addWidget(close_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        self.status_card = QFrame()
        self.status_card.setObjectName("exportStatusCard")
        self.status_card.setProperty("state", "idle")
        status_layout = QHBoxLayout(self.status_card)
        status_layout.setContentsMargins(12, 10, 12, 10)
        status_layout.setSpacing(10)
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("exportStatusDot")
        self.status_dot.setProperty("state", "idle")
        status_layout.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignTop)
        status_text = QVBoxLayout()
        status_text.setSpacing(2)
        self.status_label = QLabel("尚未扫描")
        self.status_label.setObjectName("exportStatusLabel")
        self.status_reason = QLabel("扫描后会在这里显示硬约束状态与导出开关。")
        self.status_reason.setObjectName("exportStatusReason")
        self.status_reason.setWordWrap(True)
        status_text.addWidget(self.status_label)
        status_text.addWidget(self.status_reason)
        status_layout.addLayout(status_text, 1)
        layout.addWidget(self.status_card)

        def section_title(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("drawerSectionTitle")
            return label

        def hint(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("drawerHint")
            label.setWordWrap(True)
            return label

        # ---------------------------------------------------------- 服务端片段
        layout.addWidget(section_title("服务端配置片段"))
        layout.addWidget(hint("只生成两行，粘贴到服务端配置；不会修改或覆盖任何 .ini。"))
        self.config_view = QPlainTextEdit()
        self.config_view.setObjectName("configView")
        self.config_view.setReadOnly(True)
        self.config_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.config_view.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.config_view.setFixedHeight(102)
        font = QFont("Consolas")
        font.setPointSize(10)
        self.config_view.setFont(font)
        self.config_view.setPlaceholderText("扫描完成后显示 Mods= 与 WorkshopItems= 预览")
        layout.addWidget(self.config_view)

        self.copy_button = QPushButton("复制配置片段")
        self.copy_button.setObjectName("accentButton")
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(lambda _checked=False: self.copyConfigRequested.emit())
        layout.addWidget(self.copy_button)
        self.save_server_button = QPushButton("保存为 .txt 片段…")
        self.save_server_button.setObjectName("ghostButton")
        self.save_server_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_server_button.setEnabled(False)
        self.save_server_button.clicked.connect(lambda _checked=False: self.saveServerRequested.emit())
        layout.addWidget(self.save_server_button)

        divider = QFrame()
        divider.setObjectName("drawerDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        # ---------------------------------------------------------- 单机纯 ID 清单
        layout.addWidget(section_title("单机纯 ID 清单"))
        self.manifest_hint = QLabel(_MANIFEST_BASE_HINT)
        self.manifest_hint.setObjectName("manifestHint")
        self.manifest_hint.setWordWrap(True)
        layout.addWidget(self.manifest_hint)
        format_row = QHBoxLayout()
        format_row.setSpacing(8)
        format_label = QLabel("格式")
        format_label.setObjectName("fieldLabel")
        format_row.addWidget(format_label)
        self.manifest_format_combo = QComboBox()
        self.manifest_format_combo.setObjectName("manifestFormatCombo")
        for manifest_format in SINGLEPLAYER_MANIFEST_FORMATS:
            self.manifest_format_combo.addItem(
                SINGLEPLAYER_MANIFEST_LABELS[manifest_format], manifest_format
            )
        self.manifest_format_combo.setToolTip(
            "换行：每行一个 mod_id；分号/逗号：纯 ID 单行列表。"
            "也可直接复制预览文本；复制不会写入任何文件。"
        )
        self.manifest_format_combo.currentIndexChanged.connect(self._on_manifest_format_changed)
        format_row.addWidget(self.manifest_format_combo, 1)
        layout.addLayout(format_row)
        self.manifest_view = QPlainTextEdit()
        self.manifest_view.setObjectName("manifestView")
        self.manifest_view.setReadOnly(True)
        self.manifest_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.manifest_view.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.manifest_view.setFixedHeight(86)
        manifest_font = QFont("Consolas")
        manifest_font.setPointSize(9)
        self.manifest_view.setFont(manifest_font)
        self.manifest_view.setPlaceholderText("扫描并满足导出条件后显示纯 mod_id 清单预览")
        layout.addWidget(self.manifest_view)
        manifest_buttons = QHBoxLayout()
        manifest_buttons.setSpacing(8)
        self.copy_manifest_button = QPushButton("复制纯 ID 清单")
        self.copy_manifest_button.setObjectName("ghostButton")
        self.copy_manifest_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_manifest_button.clicked.connect(
            lambda _checked=False: self.copyManifestRequested.emit(self.manifest_format())
        )
        manifest_buttons.addWidget(self.copy_manifest_button)
        self.save_manifest_button = QPushButton("保存为 .txt…")
        self.save_manifest_button.setObjectName("ghostButton")
        self.save_manifest_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_manifest_button.clicked.connect(
            lambda _checked=False: self.saveManifestRequested.emit(self.manifest_format())
        )
        manifest_buttons.addWidget(self.save_manifest_button)
        layout.addLayout(manifest_buttons)
        self.default_backup_button = QPushButton("导出 default.txt 备份副本…")
        self.default_backup_button.setObjectName("defaultBackupButton")
        self.default_backup_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.default_backup_button.setToolTip(
            "按单机 Zomboid/mods/default.txt 的 VERSION / mods / maps 标准结构生成备份副本。\n"
            "只弹出“另存为”，不会默认写入或覆盖 %userprofile%\\Zomboid\\mods\\default.txt。"
        )
        self.default_backup_button.clicked.connect(
            lambda _checked=False: self.exportDefaultBackupRequested.emit()
        )
        layout.addWidget(self.default_backup_button)
        self.default_backup_hint = QLabel(
            "另存为备份副本（VERSION / mods / maps），不会覆盖游戏目录的原始 default.txt。"
        )
        self.default_backup_hint.setObjectName("manifestHint")
        self.default_backup_hint.setWordWrap(True)
        layout.addWidget(self.default_backup_hint)

        divider2 = QFrame()
        divider2.setObjectName("drawerDivider")
        divider2.setFrameShape(QFrame.Shape.HLine)
        divider2.setFixedHeight(1)
        layout.addWidget(divider2)

        # ---------------------------------------------------------- 报告 / 规则 / Diff
        layout.addWidget(section_title("报告、规则与现有清单对比"))
        layout.addWidget(
            hint("Markdown 便于阅读；JSON 保留完整堆栈、哈希与约束。对比仅只读参考文件，不会写回。")
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.markdown_button = QPushButton("Markdown 报告…")
        self.markdown_button.setObjectName("ghostButton")
        self.markdown_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.markdown_button.clicked.connect(lambda _checked=False: self.exportMarkdownRequested.emit())
        grid.addWidget(self.markdown_button, 0, 0)
        self.json_button = QPushButton("JSON 报告…")
        self.json_button.setObjectName("ghostButton")
        self.json_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.json_button.clicked.connect(lambda _checked=False: self.exportJsonRequested.emit())
        grid.addWidget(self.json_button, 0, 1)
        self.rules_button = QPushButton("保存 rules.json…")
        self.rules_button.setObjectName("ghostButton")
        self.rules_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rules_button.setToolTip("把当前内存中的分层优先级与手动覆盖显式写出；不会自动写盘")
        self.rules_button.clicked.connect(lambda _checked=False: self.saveRulesRequested.emit())
        grid.addWidget(self.rules_button, 1, 0, 1, 2)
        self.diff_button = QPushButton("对比现有清单 / 存档…")
        self.diff_button.setObjectName("diffButton")
        self.diff_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.diff_button.setToolTip(
            "选择 pz-mod-report.json、纯 ID 清单 .txt 或只读 .ini，后台解析后对比生效顺序；"
            "不会修改参考文件或存档。仅在当前排序可导出时可用。"
        )
        self.diff_button.clicked.connect(lambda _checked=False: self.compareReferenceRequested.emit())
        grid.addWidget(self.diff_button, 2, 0, 1, 2)
        layout.addLayout(grid)

        self.saved_label = QLabel("")
        self.saved_label.setObjectName("savedLabel")
        self.saved_label.setWordWrap(True)
        self.saved_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.saved_label.setVisible(False)
        layout.addWidget(self.saved_label)
        layout.addStretch(1)

        safety = QFrame()
        safety.setObjectName("safetyNote")
        safety_layout = QVBoxLayout(safety)
        safety_layout.setContentsMargins(12, 10, 12, 11)
        safety_layout.setSpacing(4)
        safety_title = QLabel("只读保护")
        safety_title.setObjectName("safetyTitle")
        safety_text = QLabel(
            "不写入 MOD 根目录、console.txt、coop-console.txt 或 .ini。"
            "排序、忽略与规则编辑仅保存在内存，直到你在这里显式保存。"
            "参考清单 / 存档对比只读，不会写回原文件。"
        )
        safety_text.setObjectName("safetyText")
        safety_text.setWordWrap(True)
        safety_layout.addWidget(safety_title)
        safety_layout.addWidget(safety_text)
        layout.addWidget(safety)
        footer = QLabel("PZ Mod Manager 1.7.0  ·  PySide6")
        footer.setObjectName("drawerFooter")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(footer)
        self.set_manifest_previews({}, False, "扫描并满足导出条件后显示纯 ID 清单预览。")

    # ------------------------------------------------------------------ 服务端配置预览
    def set_preview(
        self,
        config_text: str,
        available: bool,
        reason: str,
        *,
        enabled_count: int = 0,
        has_mods: bool = False,
    ) -> None:
        self._available = bool(available)
        self.copy_button.setEnabled(available)
        self.save_server_button.setEnabled(available)
        self.markdown_button.setEnabled(has_mods)
        self.json_button.setEnabled(has_mods)
        self.rules_button.setEnabled(True)
        state = "ok" if available else ("blocked" if has_mods else "idle")
        self._set_status_state(state)
        if available:
            self.status_label.setText("排序有效 · 可以导出")
            self.status_reason.setText(
                f"已启用 {enabled_count} 个 MOD。写盘前 Worker 会再次复核全部硬约束。"
            )
            self.config_view.setPlainText(config_text.rstrip("\n"))
            self.config_view.setProperty("blocked", False)
        elif has_mods:
            self.status_label.setText("导出已锁定")
            self.status_reason.setText(
                reason or "硬约束尚未满足。请先处理冲突诊断中的错误，或调整启用项。"
            )
            self.config_view.setPlainText(
                "// 硬约束尚未满足，无法生成安全的加载顺序。\n"
                "// 请先到“冲突诊断”处理错误。\n"
                "Mods=（已锁定）\nWorkshopItems=（已锁定）"
            )
            self.config_view.setProperty("blocked", True)
        else:
            self.status_label.setText("尚未扫描")
            self.status_reason.setText("扫描后会在这里显示硬约束状态与导出开关。")
            self.config_view.setPlainText("")
            self.config_view.setProperty("blocked", False)
        self._repolish(self.config_view)

    # ------------------------------------------------------------------ 单机纯 ID 清单预览
    def manifest_format(self) -> str:
        value = self.manifest_format_combo.currentData()
        return str(value) if value else "newline"

    def set_manifest_format(self, manifest_format: str) -> None:
        index = self.manifest_format_combo.findData(manifest_format)
        if index >= 0:
            self.manifest_format_combo.setCurrentIndex(index)

    def _on_manifest_format_changed(self, *_args: object) -> None:
        self._update_manifest_view()
        self.manifestFormatChanged.emit(self.manifest_format())

    def set_manifest_previews(
        self,
        texts: dict[str, str],
        available: bool,
        reason: str,
    ) -> None:
        self._manifest_texts = dict(texts)
        self._manifest_available = bool(available)
        self._manifest_reason = reason or "当前排序或诊断未通过导出校验。"
        self._update_manifest_view()

    def _update_manifest_view(self) -> None:
        available = self._manifest_available
        self.copy_manifest_button.setEnabled(available)
        self.save_manifest_button.setEnabled(available)
        self.default_backup_button.setEnabled(available)
        self.diff_button.setEnabled(available)
        if available:
            text = self._manifest_texts.get(self.manifest_format(), "")
            self.manifest_view.setPlainText(text)
            self.manifest_view.setPlaceholderText("当前没有已启用的 MOD，单机清单为空。")
            self.manifest_view.setProperty("blocked", False)
            self.manifest_hint.setText(_MANIFEST_BASE_HINT)
            self.manifest_hint.setProperty("blocked", False)
            self.manifest_hint.setToolTip("")
            self.diff_button.setToolTip(
                "选择 pz-mod-report.json、纯 ID 清单 .txt 或只读 .ini，后台解析后对比生效顺序；"
                "不会修改参考文件或存档。"
            )
        else:
            self.manifest_view.setPlainText("// 单机清单已锁定：" + self._manifest_reason)
            self.manifest_view.setPlaceholderText("扫描并满足导出条件后显示纯 mod_id 清单预览")
            self.manifest_view.setProperty("blocked", True)
            self.manifest_hint.setText("单机清单已锁定：" + self._manifest_reason)
            self.manifest_hint.setProperty("blocked", True)
            self.manifest_hint.setToolTip(_MANIFEST_BASE_HINT)
            self.diff_button.setToolTip("当前排序/诊断未通过导出校验，无法确定正式启用顺序。")
        self._repolish(self.manifest_view)
        self._repolish(self.manifest_hint)

    def is_manifest_available(self) -> bool:
        return self._manifest_available

    def manifest_text_for_current_format(self) -> str:
        return self._manifest_texts.get(self.manifest_format(), "")

    # ------------------------------------------------------------------ 状态与样式
    def _set_status_state(self, state: str) -> None:
        self.status_card.setProperty("state", state)
        self.status_dot.setProperty("state", state)
        self._repolish(self.status_card)
        self._repolish(self.status_dot)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
        widget.update()

    def show_saved(self, message: str) -> None:
        self.saved_label.setText(message)
        self.saved_label.setVisible(True)

    def clear_saved(self) -> None:
        self.saved_label.clear()
        self.saved_label.setVisible(False)

    def is_available(self) -> bool:
        return self._available
