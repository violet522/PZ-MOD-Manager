"""右侧 MOD 详情 / 扫描概览面板。"""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import (
    CheckResult,
    ConflictIssue,
    ModInfo,
    SortResult,
)


_LAYER_COLOR_DEFAULT = "#6D7C8B"
_LAYER_COLORS = {
    "framework": "#26856B",
    "compatibility_tools": "#3479A8",
    "mechanics": "#C27A24",
    "content": "#B45768",
    "maps": "#7760B3",
    "patches_and_translations": "#16818A",
}


class ModDetailPanel(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("detailHost")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("detailScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("detailPanel")
        self.content.setMinimumWidth(0)
        self.content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.layout_ = QVBoxLayout(self.content)
        self.layout_.setContentsMargins(18, 17, 18, 18)
        self.layout_.setSpacing(9)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll)
        self.show_empty()

    # ------------------------------------------------------------------ 基础组件
    def _clear(self) -> None:
        self._clear_layout(self.layout_)

    def _clear_layout(self, layout: QVBoxLayout | QHBoxLayout) -> None:
        """递归移除子布局里的控件；只 takeAt 顶层会留下之前概览/详情的幽灵控件。"""
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            child_layout = item.layout()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif child_layout is not None:
                self._clear_layout(child_layout)  # type: ignore[arg-type]

    def _label(
        self,
        text: str,
        object_name: str,
        *,
        wrap: bool = True,
        selectable: bool = False,
        parent: QWidget | None = None,
    ) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName(object_name)
        label.setWordWrap(wrap)
        if selectable:
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if wrap:
            # 长路径/长层名不能把 QScrollArea 的内容撑宽；始终允许在面板宽度内折行。
            # 注意：这里必须保留 Preferred 的水平策略，让 heightForWidth 正常工作；
            # 若用 Ignored，QLabel 的行高计算会失效并导致文字重叠。
            label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            label.setMinimumWidth(0)
        return label

    def _section(self, title: str) -> None:
        if self.layout_.count():
            spacer = QFrame()
            spacer.setObjectName("detailDivider")
            spacer.setFrameShape(QFrame.Shape.HLine)
            spacer.setFixedHeight(1)
            self.layout_.addSpacing(3)
            self.layout_.addWidget(spacer)
            self.layout_.addSpacing(3)
        self.layout_.addWidget(self._label(title, "detailSectionTitle"))

    def _eyebrow(self, text: str) -> None:
        self.layout_.addWidget(self._label(text, "detailEyebrow", wrap=False))

    def _pill(self, text: str, tone: str = "neutral") -> QLabel:
        label = self._label(text, "detailPill", wrap=False)
        label.setProperty("tone", tone)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        return label

    def _kv(self, key: str, value: str) -> None:
        row = QVBoxLayout()
        row.setSpacing(1)
        key_label = self._label(key, "kvLabel", wrap=False)
        # 路径可能没有空格；插入不可见换行点，避免水平滚动或裁切（复制纯值见 tooltip）。
        wrapped_value = value.replace("/", "/\u200b").replace("\\", "\\\u200b")
        value_label = self._label(wrapped_value, "kvValue", selectable=True)
        value_label.setToolTip(value)
        row.addWidget(key_label)
        row.addWidget(value_label)
        self.layout_.addLayout(row)

    # ------------------------------------------------------------------ 空态 / 概览
    def show_empty(self) -> None:
        self._clear()
        self._eyebrow("MOD 详情")
        self.layout_.addWidget(self._label("还没有扫描任何 MOD", "detailTitle"))
        self.layout_.addWidget(
            self._label(
                "在上方填入工坊 108600 与本地 mods 目录，或点击“自动探测”，然后开始扫描。"
                "本工具只读取源目录，排序与修改都先在内存中预览。",
                "detailDescription",
            )
        )
        self._section("你会在这里看到")
        for text in (
            "所选 MOD 的 ID、版本、来源与有效层目录",
            "命中的分层规则、权重与当前排序位置",
            "require / loadModAfter / loadModBefore 等硬约束",
            "与该 MOD 相关的冲突、文件清单统计",
        ):
            self.layout_.addWidget(self._label("·  " + text, "detailHintLine"))
        self.layout_.addStretch(1)

    def show_overview(
        self,
        mods: list[ModInfo],
        enabled_uids: Iterable[str],
        sort_result: SortResult,
        check_result: CheckResult,
        layer_names: dict[str, str],
        export_blockers: list[str] | None = None,
    ) -> None:
        self._clear()
        enabled_set = set(enabled_uids)
        enabled_mods = [mod for mod in mods if mod.uid in enabled_set]
        self._eyebrow("本次扫描概览")
        self.layout_.addWidget(
            self._label("内存预览已就绪" if mods else "没有发现可分析的 MOD", "detailTitle")
        )
        if not mods:
            self.layout_.addWidget(
                self._label(
                    "没有扫描到带 mod.info 或 B42 版本层的目录。请检查路径是否为工坊 108600 或 Zomboid/mods 根目录。",
                    "detailDescription",
                )
            )
            self.layout_.addStretch(1)
            return
        if export_blockers is not None:
            export_ready = not export_blockers
        else:
            export_ready = sort_result.ok and check_result.error_count == 0
        if export_ready:
            status_tone = "ok"
            status_text = "硬约束与错误诊断均通过 · 可导出"
        elif not sort_result.ok:
            status_tone = "error"
            status_text = "硬约束尚未满足 · 导出锁定"
        else:
            status_tone = "warn"
            status_text = (
                f"硬约束已满足 · 仍有 {check_result.error_count} 个未忽略错误，导出锁定"
            )
        self.layout_.addWidget(self._pill("●  " + status_text, status_tone))
        description = (
            f"已发现 {len(mods)} 个 MOD，当前启用 {len(enabled_mods)} 个待启用条目；"
            f"其中 {sum(1 for mod in mods if mod.available)} 个适用于目标版本。"
            f"共检查 {sum(len(mod.files) for mod in mods)} 个有效待检文件。"
        )
        self.layout_.addWidget(self._label(description, "detailDescription"))

        self._section("分层分布（已启用）")
        counts = Counter(
            sort_result.layer_by_mod.get(mod.mod_id, "unknown") for mod in enabled_mods
        )
        priority_by_layer: dict[str, int] = {}
        for mod in enabled_mods:
            layer_id = sort_result.layer_by_mod.get(mod.mod_id, "unknown")
            priority = sort_result.priority_by_mod.get(mod.mod_id, 999)
            priority_by_layer[layer_id] = min(priority, priority_by_layer.get(layer_id, 999))
        if counts:
            for layer_id, count in sorted(
                counts.items(),
                key=lambda pair: (priority_by_layer.get(pair[0], 999), pair[0]),
            ):
                row = QHBoxLayout()
                row.setSpacing(8)
                dot = QLabel("●")
                dot.setObjectName("overviewDot")
                dot.setStyleSheet(f"color: {_LAYER_COLORS.get(layer_id, _LAYER_COLOR_DEFAULT)};")
                row.addWidget(dot)
                name = QLabel(layer_names.get(layer_id, layer_id))
                name.setObjectName("overviewLayerName")
                name.setWordWrap(True)
                row.addWidget(name, 1)
                value = QLabel(f"{count} 个")
                value.setObjectName("overviewLayerCount")
                row.addWidget(value)
                self.layout_.addLayout(row)
        else:
            self.layout_.addWidget(self._label("尚未启用任何模组。", "detailHintLine"))

        self._section("诊断计数")
        count_row = QHBoxLayout()
        count_row.setSpacing(6)
        for label_text, value, tone in (
            ("错误", check_result.error_count, "error"),
            ("警告", check_result.warning_count, "warn"),
            ("提示", check_result.info_count, "info"),
            ("已忽略", check_result.ignored_count, "neutral"),
        ):
            card = QFrame()
            card.setObjectName("miniStat")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 9)
            card_layout.setSpacing(0)
            value_label = QLabel(str(value))
            value_label.setObjectName("miniStatValue")
            value_label.setProperty("tone", tone)
            caption = QLabel(label_text)
            caption.setObjectName("miniStatCaption")
            card_layout.addWidget(value_label)
            card_layout.addWidget(caption)
            count_row.addWidget(card, 1)
        self.layout_.addLayout(count_row)

        self._section("下一步")
        steps = [
            "点击左侧任意行查看该 MOD 的详细排序依据。",
            "取消勾选可停用模组；依赖它的模组会出现硬约束错误。",
            "拖动启用行可手动排序，随后会立即验证硬约束。",
            "锁定行后点击“智能排序”，可固定这些行的位置。",
            "切到“冲突诊断”忽略噪声项，或到“日志诊断”反查报错。",
        ]
        for step in steps:
            self.layout_.addWidget(self._label("·  " + step, "detailHintLine"))
        self.layout_.addStretch(1)

    # ------------------------------------------------------------------ 单个 MOD 详情
    def show_mod(
        self,
        mod: ModInfo,
        *,
        layer_id: str,
        layer_name: str,
        priority: int | None,
        reason: str,
        enabled: bool,
        locked: bool,
        position: int | None,
        issue_count: int,
        issues: list[ConflictIssue],
    ) -> None:
        self._clear()
        self._eyebrow("MOD 详情")
        self.layout_.addWidget(self._label(mod.display_name, "detailTitle", selectable=True))
        self.layout_.addWidget(
            self._label(mod.mod_id or "缺少模组 ID", "detailId", wrap=False, selectable=True)
        )
        if not mod.available:
            self.layout_.addWidget(self._pill("●  不适用于目标版本", "error"))
        elif enabled:
            self.layout_.addWidget(
                self._pill(
                    f"●  已启用 · 顺序 #{position:02d}" if position else "●  已启用",
                    "ok",
                )
            )
        else:
            self.layout_.addWidget(self._pill("○  当前未启用", "neutral"))
        if locked:
            self.layout_.addWidget(self._pill("已锁定当前顺序位置", "warn"))

        description = mod.description.strip() or "这个 MOD 没有填写 description。"
        self.layout_.addWidget(self._label(description, "detailDescription", selectable=True))
        if not mod.available and mod.unavailable_reason:
            notice = self._label("不可用原因：" + mod.unavailable_reason, "detailWarning")
            self.layout_.addWidget(notice)

        self._section("排序信息")
        self._kv(
            "有效层 / 权重",
            f"{layer_name}（{layer_id}） · priority {priority if priority is not None else '—'}",
        )
        self._kv("排序依据", reason or "尚未计算——点击“扫描并检查”或“智能排序”。")
        source_text = mod.source_label + (f" · v{mod.version}" if mod.version else "")
        self._kv("来源 / 版本", source_text)
        if mod.authors:
            self._kv("作者", "、".join(mod.authors))
        self._kv("目录结构", layer_description(mod))
        self._kv("MOD 根目录", mod.mod_root)
        if mod.content_root and mod.content_root != mod.mod_root:
            self._kv("生效内容目录", mod.content_root)

        self._section("硬约束声明")
        self._constraint_line("require（必需前置）", mod.require)
        self._constraint_line("loadModAfter（在…之后）", mod.load_mod_after)
        self._constraint_line("loadModBefore（在…之前）", mod.load_mod_before)
        self._constraint_line("incompatible（显式互斥）", mod.incompatible)
        self.layout_.addWidget(
            self._label(
                "这些声明与 rules.json 的 manual_overrides 都是硬约束，优先于分层权重。",
                "detailFootnote",
            )
        )

        self._section("文件与诊断")
        stats = QHBoxLayout()
        stats.setSpacing(6)
        for caption, value in (
            ("原始文件", mod.total_file_count),
            ("待检文件", len(mod.files)),
            ("被忽略", mod.ignored_file_count),
        ):
            card = QFrame()
            card.setObjectName("miniStat")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 9)
            card_layout.setSpacing(0)
            value_label = QLabel(str(value))
            value_label.setObjectName("miniStatValue")
            value_label.setProperty("tone", "neutral")
            caption_label = QLabel(caption)
            caption_label.setObjectName("miniStatCaption")
            card_layout.addWidget(value_label)
            card_layout.addWidget(caption_label)
            stats.addWidget(card, 1)
        self.layout_.addLayout(stats)
        note = self._label(
            "仅列出通过扩展名 / 忽略文件名 / ignore_path_substrings 筛选的文件；"
            "纯翻译目录不会成为文件覆盖冲突。",
            "detailFootnote",
        )
        self.layout_.addWidget(note)
        if issue_count:
            self.layout_.addWidget(
                self._label(f"与此 MOD 相关的问题 · {issue_count} 项", "detailSubTitle")
            )
            for issue in issues[:6]:
                line = self._label(
                    f"[{issue.severity}] {issue.title}" + ("  · 已忽略" if issue.ignored else ""),
                    "detailIssue",
                    wrap=True,
                )
                line.setProperty("severity", issue.severity.lower())
                line.setToolTip(issue.message)
                self.layout_.addWidget(line)
            if issue_count > 6:
                self.layout_.addWidget(
                    self._label(f"… 另有 {issue_count - 6} 项，见“冲突诊断”页。", "detailFootnote")
                )
        else:
            ok_text = (
                "当前没有与该 MOD 直接相关的诊断项。"
                if not mod.available
                else "当前没有与该 MOD 直接相关的冲突或依赖问题。"
            )
            self.layout_.addWidget(self._label(ok_text, "detailOkLine"))
        self.layout_.addStretch(1)

    def _constraint_line(self, label: str, values: list[str]) -> None:
        value = "、".join(values) if values else "—"
        breakable_value = value.replace("/", "/\u200b").replace("\\", "\\\u200b").replace(",", ",\u200b")
        line = self._label(f"{label}：{breakable_value}", "detailConstraint", selectable=True)
        line.setToolTip(f"{label}：{value}")
        self.layout_.addWidget(line)

    def scroll_to_top(self) -> None:
        self.scroll.verticalScrollBar().setValue(0)


def layer_description(mod: ModInfo) -> str:
    if mod.layout == "b42":
        layers = " → ".join(mod.layers) if mod.layers else "（无可用内容层）"
        return f"Build 42 分层 · {layers}"
    return "旧结构根目录 · legacy"
