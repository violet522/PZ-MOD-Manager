"""只读的参考清单 / 存档配置 Diff 结果弹窗（支持一键复制 Markdown 摘要）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.reference import ModListDiff, render_diff_markdown
from .theme import APP_STYLESHEET


class DiffDialog(QDialog):
    copied = Signal(str)

    def __init__(self, diff: ModListDiff, parent: QWidget | None = None):
        super().__init__(parent)
        self.diff = diff
        self.markdown = render_diff_markdown(diff)
        self.setObjectName("diffDialog")
        self.setStyleSheet(APP_STYLESHEET)
        self.setWindowTitle("清单对比结果 · PZ Mod Manager")
        self.setModal(False)
        self.resize(780, 680)
        self.setMinimumSize(620, 500)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(11)

        title = QLabel("清单对比结果")
        title.setObjectName("dialogTitle")
        reference = self.diff.reference
        ref_name = Path(reference.source_path).name or "参考清单"
        subtitle = QLabel(
            f"参考文件：{ref_name}  ·  {reference.format_label}  ·  只读对比，不修改参考文件或存档"
        )
        subtitle.setObjectName("dialogSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        subtitle.setToolTip(reference.source_path)
        root.addWidget(title)
        root.addWidget(subtitle)

        identical = self.diff.identical
        self.status_card = QFrame()
        self.status_card.setObjectName("diffStatusCard")
        self.status_card.setProperty("state", "ok" if identical else "changed")
        status_layout = QHBoxLayout(self.status_card)
        status_layout.setContentsMargins(14, 11, 14, 11)
        status_layout.setSpacing(11)
        self.status_dot = QLabel("✓" if identical else "≠")
        self.status_dot.setObjectName("diffStatusDot")
        self.status_dot.setProperty("state", "ok" if identical else "changed")
        self.status_dot.setFixedSize(34, 34)
        self.status_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_layout.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignTop)
        status_text = QVBoxLayout()
        status_text.setSpacing(2)
        self.status_title = QLabel("完全一致" if identical else "发现差异")
        self.status_title.setObjectName("diffStatusTitle")
        self.status_summary = QLabel(
            (
                f"当前 {len(self.diff.current_mod_ids)} 个启用 MOD 与参考清单的 ID 和顺序完全相同。"
                if identical
                else f"新增 {len(self.diff.added)} 个  ·  缺失 / 移除 {len(self.diff.removed)} 个  ·  "
                f"顺序变化 {len(self.diff.order_changed)} 个（当前 {len(self.diff.current_mod_ids)} 个 / "
                f"参考 {len(self.diff.reference.mod_ids)} 个）"
            )
        )
        self.status_summary.setObjectName("diffStatusSummary")
        self.status_summary.setWordWrap(True)
        status_text.addWidget(self.status_title)
        status_text.addWidget(self.status_summary)
        status_layout.addLayout(status_text, 1)
        root.addWidget(self.status_card)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("diffScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("diffScrollContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(2, 2, 8, 8)
        self.content_layout.setSpacing(7)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

        self._add_plain_section(
            f"新增 MOD（当前有、参考没有） · {len(self.diff.added)}",
            self.diff.added,
            "diffAddedItem",
            "+",
        )
        self._add_plain_section(
            f"缺失 / 移除 MOD（参考有、当前没有） · {len(self.diff.removed)}",
            self.diff.removed,
            "diffRemovedItem",
            "−",
        )
        self._add_order_section()
        self.content_layout.addStretch(1)

        notes = [*self.diff.reference.warnings, *self.diff.notes]
        if notes:
            notes_label = QLabel("\n".join("· " + note for note in notes))
            notes_label.setObjectName("diffNotes")
            notes_label.setWordWrap(True)
            notes_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            root.addWidget(notes_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer_hint = QLabel("仅展示对比结果；复制 Markdown 不会写入任何文件。")
        footer_hint.setObjectName("dialogFooterNote")
        footer.addWidget(footer_hint, 1)
        self.copy_button = QPushButton("复制 Markdown 摘要")
        self.copy_button.setObjectName("accentButton")
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.clicked.connect(self.copy_markdown)
        footer.addWidget(self.copy_button)
        close_button = QPushButton("关闭")
        close_button.setObjectName("ghostButton")
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        root.addLayout(footer)

    def _section_title(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("dialogSectionTitle")
        label.setWordWrap(True)
        return label

    def _empty_line(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("diffEmptyLine")
        label.setWordWrap(True)
        return label

    def _add_plain_section(
        self, title: str, ids: list[str], item_object_name: str, prefix: str
    ) -> None:
        self.content_layout.addWidget(self._section_title(title))
        if not ids:
            self.content_layout.addWidget(self._empty_line("无"))
            return
        for mod_id in ids:
            item = QLabel(f"{prefix}  {mod_id}")
            item.setObjectName(item_object_name)
            item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            item.setWordWrap(True)
            self.content_layout.addWidget(item)

    def _add_order_section(self) -> None:
        title = (
            "顺序变化（双方都有但加载先后改变） · "
            f"{len(self.diff.order_changed)}"
        )
        self.content_layout.addWidget(self._section_title(title))
        if not self.diff.order_changed:
            self.content_layout.addWidget(
                self._empty_line("无（双方共有的 MOD 保持相同相对先后）")
            )
            return
        for change in self.diff.order_changed:
            row = QFrame()
            row.setObjectName("diffChangeRow")
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(13, 8, 13, 9)
            row_layout.setSpacing(2)
            mod_label = QLabel(change.mod_id)
            mod_label.setObjectName("diffChangeId")
            mod_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            detail = QLabel(
                f"共同项相对位次：参考 #{change.reference_common_position} → "
                f"当前 #{change.current_common_position}  ·  完整清单位置：参考第 "
                f"{change.reference_position} 位 → 当前第 {change.current_position} 位"
            )
            detail.setObjectName("diffChangeDetail")
            detail.setWordWrap(True)
            detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row_layout.addWidget(mod_label)
            row_layout.addWidget(detail)
            self.content_layout.addWidget(row)

    def copy_markdown(self, *_args: object) -> None:
        QGuiApplication.clipboard().setText(self.markdown)
        self.copy_button.setText("已复制 Markdown 摘要")
        self.copied.emit("已复制清单对比 Markdown 摘要到剪贴板")
