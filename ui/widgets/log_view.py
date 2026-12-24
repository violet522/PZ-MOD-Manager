"""日志报错面板：筛选列表、完整堆栈、MOD 反查与一键复制摘要。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.log_parser import format_log_summary
from core.models import (
    LOG_SEVERITY_ERROR,
    LOG_SEVERITY_INFO,
    LOG_SEVERITY_WARN,
    LogIssue,
    LogParseResult,
)


_LOG_SEVERITY_COLORS = {
    LOG_SEVERITY_ERROR: QColor("#B7474B"),
    LOG_SEVERITY_WARN: QColor("#B37722"),
    LOG_SEVERITY_INFO: QColor("#3B7EA1"),
}
_LOG_SEVERITY_ORDER = {LOG_SEVERITY_ERROR: 0, LOG_SEVERITY_WARN: 1, LOG_SEVERITY_INFO: 2}


class _StatCard(QFrame):
    def __init__(self, caption: str, value: str = "0", tone: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("statCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 9, 14, 9)
        layout.setSpacing(1)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("statValue")
        self.value_label.setProperty("tone", tone)
        caption_label = QLabel(caption)
        caption_label.setObjectName("statCaption")
        layout.addWidget(self.value_label)
        layout.addWidget(caption_label)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class LogView(QWidget):
    browseDirectoryRequested = Signal()
    browseFileRequested = Signal()
    parseRequested = Signal()
    locateModRequested = Signal(str, str)
    copied = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._result = LogParseResult()
        self._visible: list[LogIssue] = []
        self._has_result = False
        self._data_version = 0
        self._data_signature: tuple | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(12)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("日志诊断")
        title.setObjectName("pageTitle")
        subtitle = QLabel("解析 console.txt / coop-console.txt，把堆栈错误反查到已安装的 MOD。")
        subtitle.setObjectName("pageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        root.addLayout(header)

        path_frame = QFrame()
        path_frame.setObjectName("filterBar")
        path_layout = QHBoxLayout(path_frame)
        path_layout.setContentsMargins(12, 9, 12, 9)
        path_layout.setSpacing(8)
        field_label = QLabel("日志位置")
        field_label.setObjectName("fieldLabel")
        path_layout.addWidget(field_label)
        self.path_edit = QLineEdit()
        self.path_edit.setObjectName("logPathEdit")
        self.path_edit.setClearButtonEnabled(True)
        self.path_edit.setPlaceholderText(
            r"选择目录（如 C:\Users\你\Zomboid）或直接选择日志文件…"
        )
        self.path_edit.returnPressed.connect(self.parseRequested)
        path_layout.addWidget(self.path_edit, 1)
        self.browse_dir_button = QPushButton("选择目录…")
        self.browse_dir_button.setObjectName("ghostButton")
        self.browse_dir_button.clicked.connect(lambda _checked=False: self.browseDirectoryRequested.emit())
        path_layout.addWidget(self.browse_dir_button)
        self.browse_file_button = QPushButton("选择文件…")
        self.browse_file_button.setObjectName("ghostButton")
        self.browse_file_button.clicked.connect(lambda _checked=False: self.browseFileRequested.emit())
        path_layout.addWidget(self.browse_file_button)
        self.parse_button = QPushButton("解析日志")
        self.parse_button.setObjectName("accentButton")
        self.parse_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.parse_button.clicked.connect(lambda _checked=False: self.parseRequested.emit())
        path_layout.addWidget(self.parse_button)
        root.addWidget(path_frame)

        stats = QHBoxLayout()
        stats.setSpacing(8)
        self.stat_total = _StatCard("规则命中", "0", "accent")
        self.stat_error = _StatCard("错误 ERROR", "0", "error")
        self.stat_warn = _StatCard("警告 WARN", "0", "warn")
        self.stat_related = _StatCard("已反查到 MOD", "0", "accent")
        self.stat_files = _StatCard("已扫描日志文件", "0", "")
        for card in (
            self.stat_total,
            self.stat_error,
            self.stat_warn,
            self.stat_related,
            self.stat_files,
        ):
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            stats.addWidget(card)
        root.addLayout(stats)

        filter_frame = QFrame()
        filter_frame.setObjectName("filterBar")
        filter_layout = QHBoxLayout(filter_frame)
        filter_layout.setContentsMargins(12, 9, 12, 9)
        filter_layout.setSpacing(8)
        self.severity_combo = QComboBox()
        self.severity_combo.setObjectName("filterCombo")
        self.severity_combo.setMinimumWidth(128)
        self.severity_combo.addItem("全部级别", "ALL")
        self.severity_combo.addItem("错误 ERROR", LOG_SEVERITY_ERROR)
        self.severity_combo.addItem("警告 WARN", LOG_SEVERITY_WARN)
        self.severity_combo.addItem("提示 INFO", LOG_SEVERITY_INFO)
        self.severity_combo.addItem("仅已关联 MOD", "RELATED")
        self.severity_combo.currentIndexChanged.connect(self._refresh_tree)
        filter_layout.addWidget(self.severity_combo)
        self.category_combo = QComboBox()
        self.category_combo.setObjectName("filterCombo")
        self.category_combo.setMinimumWidth(154)
        self.category_combo.addItem("全部分类", "ALL")
        self.category_combo.currentIndexChanged.connect(self._refresh_tree)
        filter_layout.addWidget(self.category_combo)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("filterSearch")
        self.search_edit.setPlaceholderText("搜索报错文本、分类或相关 MOD…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_tree)
        filter_layout.addWidget(self.search_edit, 1)
        self.copy_summary_button = QPushButton("复制摘要")
        self.copy_summary_button.setObjectName("ghostButton")
        self.copy_summary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_summary_button.setToolTip("复制当前筛选结果的可读文本摘要（含相关 MOD）")
        self.copy_summary_button.clicked.connect(self.copy_summary)
        self.copy_summary_button.setEnabled(False)
        filter_layout.addWidget(self.copy_summary_button)
        self.copy_stack_button = QPushButton("复制堆栈")
        self.copy_stack_button.setObjectName("ghostButton")
        self.copy_stack_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_stack_button.clicked.connect(self.copy_stack)
        self.copy_stack_button.setEnabled(False)
        filter_layout.addWidget(self.copy_stack_button)
        root.addWidget(filter_frame)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("logSplitter")
        splitter.setChildrenCollapsible(False)

        self.tree = QTreeWidget()
        self.tree.setObjectName("logTree")
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["级别", "行", "规则分类", "报错摘要"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self.tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tree.setColumnWidth(0, 66)
        self.tree.setColumnWidth(1, 58)
        self.tree.setColumnWidth(2, 132)
        self.tree.currentItemChanged.connect(self._on_current_changed)
        self.tree.itemDoubleClicked.connect(self.copy_stack)
        splitter.addWidget(self.tree)

        detail = QFrame()
        detail.setObjectName("logDetailPane")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(16, 13, 16, 14)
        detail_layout.setSpacing(8)
        top_row = QHBoxLayout()
        self.detail_title = QLabel("堆栈与 MOD 反查")
        self.detail_title.setObjectName("logDetailTitle")
        top_row.addWidget(self.detail_title)
        top_row.addStretch(1)
        self.detail_badge = QLabel("等待解析")
        self.detail_badge.setObjectName("countPill")
        top_row.addWidget(self.detail_badge)
        detail_layout.addLayout(top_row)
        self.detail_source = QLabel("选择左侧报错查看完整堆栈。")
        self.detail_source.setObjectName("logDetailSource")
        self.detail_source.setWordWrap(True)
        self.detail_source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self.detail_source)
        self.stack_view = QPlainTextEdit()
        self.stack_view.setObjectName("stackView")
        self.stack_view.setReadOnly(True)
        self.stack_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.stack_view.setPlaceholderText("解析后，这里会显示匹配行及随后的堆栈片段…")
        stack_font = QFont("Consolas")
        stack_font.setPointSize(10)
        self.stack_view.setFont(stack_font)
        detail_layout.addWidget(self.stack_view, 1)
        related_row = QHBoxLayout()
        related_row.setSpacing(8)
        self.related_label = QLabel("尚未反查相关 MOD")
        self.related_label.setObjectName("relatedLabel")
        self.related_label.setWordWrap(True)
        self.related_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        related_row.addWidget(self.related_label, 1)
        self.locate_button = QPushButton("定位相关 MOD")
        self.locate_button.setObjectName("ghostButton")
        self.locate_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.locate_button.clicked.connect(self._emit_locate)
        self.locate_button.setVisible(False)
        related_row.addWidget(self.locate_button, 0, Qt.AlignmentFlag.AlignBottom)
        detail_layout.addLayout(related_row)
        splitter.addWidget(detail)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 5)
        splitter.setSizes([560, 580])
        root.addWidget(splitter, 1)

        self._current_issue: LogIssue | None = None
        self._refresh_tree()

    # ------------------------------------------------------------------ 数据与筛选
    def set_log_path(self, path: str) -> None:
        self.path_edit.setText(path)

    def log_path(self) -> str:
        return self.path_edit.text().strip()

    def set_busy(self, busy: bool) -> None:
        self.parse_button.setEnabled(not busy)
        self.parse_button.setText("解析中…" if busy else "解析日志")
        self.browse_dir_button.setEnabled(not busy)
        self.browse_file_button.setEnabled(not busy)
        self.path_edit.setEnabled(not busy)

    def set_result(self, result: LogParseResult) -> None:
        self._result = result
        self._has_result = True
        signature = self._result_signature(result)
        if signature == self._data_signature:
            # 数据未变化（例如切 Tab 再次同步）：跳过统计/分类/树重建。
            return
        self._data_signature = signature
        self._data_version += 1
        self.stat_total.set_value(str(len(result.issues)))
        self.stat_error.set_value(str(result.error_count))
        self.stat_warn.set_value(str(result.warn_count))
        self.stat_related.set_value(str(result.related_count))
        self.stat_files.set_value(str(len(result.scanned_files)))
        self.copy_summary_button.setEnabled(True)

        categories: list[str] = []
        for issue in result.issues:
            if issue.category not in categories:
                categories.append(issue.category)
        current = self.category_combo.currentData()
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("全部分类", "ALL")
        for category in categories:
            self.category_combo.addItem(category, category)
        index = self.category_combo.findData(current)
        self.category_combo.setCurrentIndex(index if index >= 0 else 0)
        self.category_combo.blockSignals(False)
        self._refresh_tree()

    @property
    def data_version(self) -> int:
        return self._data_version

    @staticmethod
    def _result_signature(result: LogParseResult) -> tuple:
        return (
            tuple(
                (
                    issue.source_file,
                    issue.line_no,
                    issue.severity,
                    issue.category,
                    issue.message,
                    issue.matched_text,
                    issue.stack_trace,
                    tuple(issue.related_mod_ids),
                    tuple(issue.related_mod_uids),
                )
                for issue in result.issues
            ),
            tuple(result.scanned_files),
            tuple(result.missing_files),
        )

    def clear_result(self) -> None:
        """新扫描开始后清空旧日志结果，避免把旧日志关联到新的 MOD 清单。"""
        if not self._has_result and self._data_signature is None:
            return
        self._result = LogParseResult()
        self._has_result = False
        self._data_signature = None
        self._data_version += 1
        self._current_issue = None
        self.stat_total.set_value("0")
        self.stat_error.set_value("0")
        self.stat_warn.set_value("0")
        self.stat_related.set_value("0")
        self.stat_files.set_value("0")
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("全部分类", "ALL")
        self.category_combo.blockSignals(False)
        self.copy_summary_button.setEnabled(False)
        self._refresh_tree()

    def _compute_visible(self) -> list[LogIssue]:
        issues = self._result.issues
        severity = self.severity_combo.currentData()
        category = self.category_combo.currentData()
        query = self.search_edit.text().strip().casefold()
        tokens = query.split()
        visible: list[LogIssue] = []
        for issue in issues:
            if severity == "RELATED":
                if not issue.related_mod_ids:
                    continue
            elif severity != "ALL" and issue.severity != severity:
                continue
            if category != "ALL" and issue.category != category:
                continue
            if tokens:
                haystack = " ".join(
                    [
                        issue.category,
                        issue.message,
                        issue.stack_trace,
                        " ".join(issue.related_mod_ids),
                    ]
                ).casefold()
                if not all(token in haystack for token in tokens):
                    continue
            visible.append(issue)
        visible.sort(
            key=lambda issue: (
                _LOG_SEVERITY_ORDER.get(issue.severity, 9),
                issue.category,
                Path(issue.source_file).name.casefold(),
                issue.line_no,
            )
        )
        return visible

    def _refresh_tree(self, *_args: object) -> None:
        current_issue = self._current_issue
        self.tree.blockSignals(True)
        self.tree.clear()
        self._visible = self._compute_visible()
        for issue in self._visible:
            item = QTreeWidgetItem(
                [
                    issue.severity,
                    str(issue.line_no),
                    issue.category,
                    issue.summary_line,
                ]
            )
            item.setData(0, int(Qt.ItemDataRole.UserRole), issue)
            item.setForeground(0, QBrush(_LOG_SEVERITY_COLORS.get(issue.severity, QColor("#425466"))))
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            item.setToolTip(0, f"来源：{Path(issue.source_file).name} 第 {issue.line_no} 行")
            item.setToolTip(3, issue.message)
            self.tree.addTopLevelItem(item)
        self.tree.blockSignals(False)

        if not self._visible:
            self._show_issue(None)
            return
        target_row = 0
        if current_issue is not None:
            for index, issue in enumerate(self._visible):
                if issue is current_issue:
                    target_row = index
                    break
        self.tree.setCurrentItem(self.tree.topLevelItem(target_row))

    def visible_issues(self) -> list[LogIssue]:
        return list(self._visible)

    # ------------------------------------------------------------------ 详情与复制
    def _on_current_changed(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        issue = current.data(0, int(Qt.ItemDataRole.UserRole)) if current is not None else None
        self._show_issue(issue if isinstance(issue, LogIssue) else None)

    def _show_issue(self, issue: LogIssue | None) -> None:
        self._current_issue = issue
        if issue is None:
            self.detail_title.setText("堆栈与 MOD 反查")
            self.detail_badge.setText("等待命中" if self._has_result else "等待解析")
            if self._has_result:
                self.detail_source.setText("当前筛选下没有日志命中。")
                self.stack_view.setPlainText("")
                self.stack_view.setPlaceholderText("调整筛选条件，或选择其他日志继续解析。")
            else:
                self.detail_source.setText("选择左侧报错查看完整堆栈。")
                self.stack_view.setPlainText("")
                self.stack_view.setPlaceholderText("解析后，这里会显示匹配行及随后的堆栈片段…")
            self.related_label.setText("尚未反查相关 MOD")
            self.locate_button.setVisible(False)
            self.copy_stack_button.setEnabled(False)
            return
        source_name = Path(issue.source_file).name
        self.detail_title.setText(issue.category)
        self.detail_badge.setText(issue.severity)
        self.detail_source.setText(
            f"{source_name}  ·  第 {issue.line_no} 行  ·  匹配文本：{issue.matched_text or '—'}"
        )
        self.stack_view.setPlainText(issue.stack_trace or issue.message)
        if issue.related_mod_ids:
            self.related_label.setText(
                "可能相关的已安装 MOD：" + "  /  ".join(issue.related_mod_ids)
            )
            self.locate_button.setVisible(bool(issue.related_mod_uids))
        else:
            issue_lower = issue.message.casefold()
            mentions = "missing" in issue_lower or "missingmod" in issue_lower
            self.related_label.setText(
                "未反查到已安装 MOD。"
                + (" 日志可能提到了未安装的依赖 ID。" if mentions else " 可尝试扫描更多来源或检查堆栈路径是否属于本地 MOD。")
            )
            self.locate_button.setVisible(False)
        self.copy_stack_button.setEnabled(bool(issue.stack_trace))

    def _emit_locate(self) -> None:
        if self._current_issue is not None and self._current_issue.related_mod_uids:
            self.locateModRequested.emit(self._current_issue.related_mod_uids[0], "")

    def copy_summary(self) -> None:
        text = format_log_summary(self._result, self._visible)
        QGuiApplication.clipboard().setText(text)
        self.copied.emit("已复制当前筛选结果的日志摘要")

    def copy_stack(self, *_args: object) -> None:
        if self._current_issue is None:
            return
        text = self._current_issue.stack_trace or self._current_issue.message
        if self._current_issue.related_mod_ids:
            text += "\n\n可能相关 MOD：" + " / ".join(self._current_issue.related_mod_ids)
        QGuiApplication.clipboard().setText(text)
        self.copied.emit(f"已复制 {Path(self._current_issue.source_file).name}:{self._current_issue.line_no} 的完整堆栈")

    def select_issue_by_index(self, index: int) -> None:
        if 0 <= index < self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(index))
