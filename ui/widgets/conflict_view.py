"""冲突诊断面板：严重级别筛选、搜索、一键忽略与定位 MOD。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import (
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    CheckResult,
    ConflictIssue,
)


_SEVERITY_LABELS = {
    SEVERITY_ERROR: "错误",
    SEVERITY_WARNING: "警告",
    SEVERITY_INFO: "提示",
}
_SEVERITY_CLASS = {
    SEVERITY_ERROR: "error",
    SEVERITY_WARNING: "warning",
    SEVERITY_INFO: "info",
}


class ConflictCard(QFrame):
    locateRequested = Signal(str, str)
    ignoreRequested = Signal(str)
    unignoreRequested = Signal(str)

    def __init__(self, issue: ConflictIssue, parent: QWidget | None = None):
        super().__init__(parent)
        self.issue = issue
        self.setObjectName("conflictCard")
        self.setProperty("severity", _SEVERITY_CLASS.get(issue.severity, "info"))
        self.setProperty("ignored", issue.ignored)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 16, 14)
        layout.setSpacing(7)

        top = QHBoxLayout()
        top.setSpacing(8)
        severity_badge = QLabel(_SEVERITY_LABELS.get(issue.severity, issue.severity))
        severity_badge.setObjectName("severityBadge")
        severity_badge.setProperty("severity", _SEVERITY_CLASS.get(issue.severity, "info"))
        severity_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(severity_badge)
        code_label = QLabel(issue.code.replace("_", " "))
        code_label.setObjectName("issueCode")
        top.addWidget(code_label)
        if issue.ignored:
            ignored_label = QLabel("已忽略")
            ignored_label.setObjectName("ignoredBadge")
            top.addWidget(ignored_label)
        if issue.ranking_uncertain:
            uncertain_label = QLabel("排名不确定")
            uncertain_label.setObjectName("uncertainBadge")
            uncertain_label.setToolTip(
                "同时启用了重复 mod_id：排序无唯一解，文件/地图覆盖的胜负与排名仅为预览估算。"
            )
            top.addWidget(uncertain_label)
        top.addStretch(1)

        if issue.group_key:
            action = QPushButton("恢复显示" if issue.ignored else "忽略此项")
            action.setObjectName("ghostButton")
            action.setCursor(Qt.CursorShape.PointingHandCursor)
            action.setToolTip("忽略只影响诊断可见性，不会满足硬约束，也不会启用被禁用的依赖。")
            action.clicked.connect(lambda _checked=False: self._emit_ignore_toggle())
            top.addWidget(action)
        if issue.locus_uid:
            locate = QPushButton("定位 MOD")
            locate.setObjectName("ghostButton")
            locate.setCursor(Qt.CursorShape.PointingHandCursor)
            locate.setToolTip("切换到“模组与排序”页并选中相关 MOD")
            locate.clicked.connect(
                lambda _checked=False: self.locateRequested.emit(issue.locus_uid, issue.location)
            )
            top.addWidget(locate)
        layout.addLayout(top)

        title = QLabel(issue.title)
        title.setObjectName("conflictTitle")
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(title)

        message = QLabel(issue.message)
        message.setObjectName("conflictMessage")
        message.setWordWrap(True)
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(message)

        meta_parts: list[str] = []
        if issue.mod_ids:
            meta_parts.append("涉及：" + "  ·  ".join(issue.mod_ids[:6]))
            if len(issue.mod_ids) > 6:
                meta_parts[-1] += f"  … +{len(issue.mod_ids) - 6}"
        if issue.paths:
            path_text = issue.paths[0]
            if len(path_text) > 86:
                path_text = "…" + path_text[-85:]
            meta_parts.append("位置：" + path_text)
        if meta_parts:
            meta = QLabel("\n".join(meta_parts))
            meta.setObjectName("conflictMeta")
            meta.setWordWrap(True)
            meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(meta)

        if issue.details:
            details = QLabel(issue.details)
            details.setObjectName("conflictDetails")
            details.setWordWrap(True)
            details.setTextFormat(Qt.TextFormat.PlainText)
            details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lines = issue.details.splitlines()
            if len(lines) > 9:
                details.setText("\n".join(lines[:9]) + f"\n… 另有 {len(lines) - 9} 行，完整内容见 Markdown/JSON 报告")
            layout.addWidget(details)

    def _emit_ignore_toggle(self) -> None:
        if self.issue.ignored:
            self.unignoreRequested.emit(self.issue.group_key)
        else:
            self.ignoreRequested.emit(self.issue.group_key)


class ConflictView(QWidget):
    ignoreRequested = Signal(str)
    unignoreRequested = Signal(str)
    locateRequested = Signal(str, str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._result = CheckResult()
        self._issues: list[ConflictIssue] = []
        self._cards: list[ConflictCard] = []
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
        title = QLabel("冲突诊断")
        title.setObjectName("pageTitle")
        subtitle = QLabel("硬约束缺失、显式互斥、文件覆盖与地图重叠都在这里定位。")
        subtitle.setObjectName("pageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        self.count_label = QLabel("尚未检查")
        self.count_label.setObjectName("countPill")
        header.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(header)

        filter_frame = QFrame()
        filter_frame.setObjectName("filterBar")
        filter_layout = QHBoxLayout(filter_frame)
        filter_layout.setContentsMargins(12, 9, 12, 9)
        filter_layout.setSpacing(10)
        filter_layout.addWidget(self._field_label("严重级别"))
        self.severity_combo = QComboBox()
        self.severity_combo.setObjectName("filterCombo")
        self.severity_combo.setMinimumWidth(152)
        self.severity_combo.addItem("全部级别", "ALL")
        self.severity_combo.addItem("错误 ERROR", SEVERITY_ERROR)
        self.severity_combo.addItem("警告 WARNING", SEVERITY_WARNING)
        self.severity_combo.addItem("提示 INFO", SEVERITY_INFO)
        self.severity_combo.addItem("已忽略", "IGNORED")
        self.severity_combo.currentIndexChanged.connect(self._refresh_cards)
        filter_layout.addWidget(self.severity_combo)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("filterSearch")
        self.search_edit.setPlaceholderText("搜索模组 ID、标题、路径或问题代码…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_cards)
        filter_layout.addWidget(self.search_edit, 1)
        hint = QLabel("“忽略”只隐藏诊断，不解除依赖或硬约束")
        hint.setObjectName("filterHint")
        filter_layout.addWidget(hint)
        root.addWidget(filter_frame)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("conflictScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.container = QWidget()
        self.container.setObjectName("conflictContainer")
        self.cards_layout = QVBoxLayout(self.container)
        self.cards_layout.setContentsMargins(0, 2, 6, 10)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch(1)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("fieldLabel")
        return label

    def set_result(self, result: CheckResult) -> None:
        signature = self._result_signature(result)
        if signature == self._data_signature:
            # 数据未变化（例如切 Tab 再次同步）：跳过清空/重建卡片等重绘开销。
            self._result = result
            return
        self._result = result
        self._data_signature = signature
        self._data_version += 1
        self._issues = result.sorted_issues()
        self._update_count_label()
        self._refresh_cards()

    @property
    def data_version(self) -> int:
        return self._data_version

    @staticmethod
    def _result_signature(result: CheckResult) -> tuple:
        return tuple(
            (
                issue.code,
                issue.severity,
                issue.title,
                issue.message,
                issue.group_key,
                tuple(issue.mod_ids),
                tuple(issue.mod_uids),
                tuple(issue.paths),
                issue.details,
                issue.ignored,
                issue.winner_uid,
                issue.ranking_uncertain,
            )
            for issue in result.sorted_issues()
        )

    def set_issues(self, issues: list[ConflictIssue]) -> None:
        result = CheckResult(issues=list(issues))
        self.set_result(result)

    def _update_count_label(self) -> None:
        result = self._result
        if not result.issues:
            self.count_label.setText("未发现问题")
            return
        self.count_label.setText(
            f"{result.error_count} 错误  ·  {result.warning_count} 警告  ·  "
            f"{result.info_count} 提示  ·  {result.ignored_count} 已忽略"
            f"（其中 {result.ignored_error_count} 个错误）"
            if result.ignored_count
            else f"{result.error_count} 错误  ·  {result.warning_count} 警告  ·  "
            f"{result.info_count} 提示  ·  0 已忽略"
        )

    def _visible_issues(self) -> list[ConflictIssue]:
        severity = self.severity_combo.currentData()
        if severity == "IGNORED":
            issues = [issue for issue in self._issues if issue.ignored]
        elif severity == "ALL":
            issues = [issue for issue in self._issues if not issue.ignored]
        else:
            issues = [
                issue
                for issue in self._issues
                if not issue.ignored and issue.severity == severity
            ]
        query = self.search_edit.text().strip().casefold()
        if query:
            tokens = query.split()

            def matches(issue: ConflictIssue) -> bool:
                haystack = " ".join(
                    [
                        issue.code,
                        issue.title,
                        issue.message,
                        issue.details,
                        " ".join(issue.mod_ids),
                        " ".join(issue.paths),
                    ]
                ).casefold()
                return all(token in haystack for token in tokens)

            issues = [issue for issue in issues if matches(issue)]
        return issues

    def _clear_cards(self) -> None:
        self._cards.clear()
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _refresh_cards(self, *_args: object) -> None:
        self._clear_cards()
        visible = self._visible_issues()
        if not visible:
            empty = QWidget()
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(20, 60, 20, 20)
            empty_layout.setSpacing(8)
            icon = QLabel("✓")
            icon.setObjectName("emptyCheckIcon")
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(icon)
            if self._result.issues:
                title_text = "这一筛选下没有诊断项"
                sub_text = "试试切换严重级别、清空搜索词，或查看“已忽略”。"
            else:
                title_text = "没有发现冲突或依赖问题"
                sub_text = "硬约束与文件覆盖检查通过。导出中心会提供 Mods= 与 WorkshopItems= 预览。"
            title = QLabel(title_text)
            title.setObjectName("emptyTitle")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sub = QLabel(sub_text)
            sub.setObjectName("emptySubtitle")
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sub.setWordWrap(True)
            empty_layout.addWidget(title)
            empty_layout.addWidget(sub)
            self.cards_layout.addWidget(empty)
            self.cards_layout.addStretch(1)
            return

        for issue in visible:
            card = ConflictCard(issue)
            card.ignoreRequested.connect(lambda key: self.ignoreRequested.emit(key))
            card.unignoreRequested.connect(lambda key: self.unignoreRequested.emit(key))
            card.locateRequested.connect(lambda uid, path: self.locateRequested.emit(uid, path))
            self.cards_layout.addWidget(card)
            self._cards.append(card)
        self.cards_layout.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)

    def visible_count(self) -> int:
        return len(self._cards)

    def set_severity_filter(self, value: str) -> None:
        index = self.severity_combo.findData(value)
        if index >= 0:
            self.severity_combo.setCurrentIndex(index)
