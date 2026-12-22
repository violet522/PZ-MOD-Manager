"""右侧导出抽屉：服务端配置预览、显式保存、报告与规则文件导出。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ExportDrawer(QFrame):
    closeRequested = Signal()
    copyConfigRequested = Signal()
    saveServerRequested = Signal()
    exportMarkdownRequested = Signal()
    exportJsonRequested = Signal()
    saveRulesRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("exportDrawer")
        self.setMinimumWidth(374)
        self.setMaximumWidth(398)
        self._available = False
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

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

        layout.addWidget(section_title("服务端配置片段"))
        layout.addWidget(hint("只生成两行，粘贴到服务端配置；不会修改或覆盖任何 .ini。"))
        self.config_view = QPlainTextEdit()
        self.config_view.setObjectName("configView")
        self.config_view.setReadOnly(True)
        self.config_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.config_view.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.config_view.setFixedHeight(112)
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

        layout.addWidget(section_title("报告与规则"))
        layout.addWidget(hint("Markdown 便于阅读；JSON 保留完整堆栈、文件哈希与约束详情。"))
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
        )
        safety_text.setObjectName("safetyText")
        safety_text.setWordWrap(True)
        safety_layout.addWidget(safety_title)
        safety_layout.addWidget(safety_text)
        layout.addWidget(safety)
        footer = QLabel("PZ Mod Manager 1.0.0  ·  PySide6")
        footer.setObjectName("drawerFooter")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(footer)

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
