"""内存态规则编辑对话框：分层优先级与 manual_overrides。"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.models import RuleError, RulesConfig, parse_rules
from .theme import APP_STYLESHEET


class RulesDialog(QDialog):
    def __init__(self, rules: RulesConfig, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("rulesDialog")
        # 对话框通常继承主窗口样式；这里显式设置，保证作为独立顶层窗口或测试时也一致。
        self.setStyleSheet(APP_STYLESHEET)
        self.setWindowTitle("规则与硬约束")
        self.setModal(True)
        self.resize(820, 790)
        self.setMinimumSize(740, 680)
        self._original = rules.clone()
        self.rules_result: RulesConfig | None = None
        self._priority_spins: dict[str, QSpinBox] = {}
        self._editor_by_name: dict[str, QPlainTextEdit] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(11)

        title = QLabel("规则与硬约束")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(
            "require 是硬前置；loadModAfter / loadModBefore 与 force_after / force_before 是"
            "条件顺序约束，仅双方均启用时生效。"
            "这里的改动先进入内存，只有显式保存 rules.json 才会写盘。"
        )
        subtitle.setObjectName("dialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        precedence = QFrame()
        precedence.setObjectName("dialogNotice")
        precedence_layout = QVBoxLayout(precedence)
        precedence_layout.setContentsMargins(12, 9, 12, 9)
        precedence_text = QLabel(
            "约束优先级：require（硬前置，缺失/未启用阻断）→ 条件顺序（loadModAfter / loadModBefore、"
            "force_after / force_before、optional_*；缺失/未启用一方时仅跳过记 INFO）→ "
            "force_layer（硬覆盖）→ 分层 priority\n"
            "分层分类同时参考关键词与路径特征；纯翻译目录仍由 ignore_path_substrings 排除，不参与文件覆盖检查。"
        )
        precedence_text.setObjectName("dialogNoticeText")
        precedence_text.setWordWrap(True)
        precedence_layout.addWidget(precedence_text)
        root.addWidget(precedence)

        section_layers = QLabel("分层权重")
        section_layers.setObjectName("dialogSectionTitle")
        root.addWidget(section_layers)
        layer_hint = QLabel("priority 数值越小越早加载。只能修改权重；层 id、关键词与路径模式请直接编辑 rules.json。")
        layer_hint.setObjectName("dialogHint")
        layer_hint.setWordWrap(True)
        root.addWidget(layer_hint)

        self.layer_table = QTableWidget(len(self._original.layers), 3)
        self.layer_table.setObjectName("layerTable")
        self.layer_table.setHorizontalHeaderLabels(["层（id）", "关键词 / 路径特征", "priority"])
        self.layer_table.verticalHeader().setVisible(False)
        self.layer_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.layer_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.layer_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.layer_table.setShowGrid(False)
        self.layer_table.setAlternatingRowColors(False)
        self.layer_table.setFixedHeight(min(306, 34 + 44 * len(self._original.layers)))
        header = self.layer_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.layer_table.setColumnWidth(0, 214)
        self.layer_table.setColumnWidth(2, 106)
        self.layer_table.verticalHeader().setDefaultSectionSize(43)
        for row, layer in enumerate(self._original.layers):
            name_item = QTableWidgetItem(f"{layer.name}\n{layer.id}")
            name_item.setToolTip(f"{layer.name}（{layer.id}）")
            features_parts = []
            if layer.keywords:
                features_parts.append("关键词：" + "、".join(layer.keywords[:7]) + (" …" if len(layer.keywords) > 7 else ""))
            if layer.file_patterns:
                features_parts.append("路径：" + " · ".join(layer.file_patterns))
            features_item = QTableWidgetItem("\n".join(features_parts) or "仅作为默认层候选")
            features_item.setToolTip(
                "关键词：" + "、".join(layer.keywords) + "\n路径：" + "\n".join(layer.file_patterns)
            )
            self.layer_table.setItem(row, 0, name_item)
            self.layer_table.setItem(row, 1, features_item)
            spin = QSpinBox()
            spin.setObjectName(f"prioritySpin_{layer.id}")
            spin.setRange(0, 999)
            spin.setValue(layer.priority)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setMinimumWidth(88)
            spin.setToolTip("数值越小越早；硬约束不受此数值影响")
            spin.setAccessibleName(f"{layer.name} 的 priority")
            wrapper = QWidget()
            wrapper_layout = QHBoxLayout(wrapper)
            wrapper_layout.setContentsMargins(7, 4, 7, 4)
            wrapper_layout.addWidget(spin)
            self.layer_table.setCellWidget(row, 2, wrapper)
            self._priority_spins[layer.id] = spin
            self.layer_table.setRowHeight(row, 43)
        root.addWidget(self.layer_table)

        section_overrides = QLabel("手动覆盖 · force_layer 为硬约束；顺序覆盖按条件约束")
        section_overrides.setObjectName("dialogSectionTitle")
        root.addWidget(section_overrides)

        self.override_tabs = QTabWidget()
        self.override_tabs.setObjectName("overrideTabs")
        self.override_tabs.setMinimumHeight(265)
        overrides = self._original.manual_overrides
        tabs_data = [
            (
                "force_layer",
                "强制分层",
                "对象：{\"模组ID\": \"层ID\"}。例：{\"WeaponPack\": \"patches_and_translations\"}。\n"
                "被强制的模组优先按指定层计权；仍然不能违反 require / loadModAfter / loadModBefore。",
                overrides.force_layer,
            ),
            (
                "force_after",
                "强制在后",
                "对象：{\"模组ID\": [\"必须先加载的模组ID\", ...]}。例：{\"ChineseAlt\": [\"MechanicsTweaks\"]}。\n"
                "键名不区分大小写；目标不存在或未启用时仅跳过并记 INFO，不阻断导出；"
                "双方均启用后若形成环仍会使排序无效。",
                overrides.force_after,
            ),
            (
                "force_before",
                "强制在前",
                "对象：{\"模组ID\": [\"必须后加载的模组ID\", ...]}。例：{\"CoreFramework\": [\"WeaponPack\"]}。\n"
                "目标不存在或未启用时仅跳过并记 INFO；force_after / force_before 也接受成对数组写法："
                "[[\"模组A\", \"模组B\"], ...]。",
                overrides.force_before,
            ),
        ]
        for name, label, help_text, value in tabs_data:
            page = QWidget()
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(12, 12, 12, 12)
            page_layout.setSpacing(7)
            help_label = QLabel(help_text)
            help_label.setObjectName("dialogTabHint")
            help_label.setWordWrap(True)
            page_layout.addWidget(help_label)
            editor = QPlainTextEdit()
            editor.setObjectName(f"overrideEditor_{name}")
            editor.setPlaceholderText("{}")
            editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            font = QFont("Consolas")
            font.setPointSize(10)
            editor.setFont(font)
            editor.setPlainText(json.dumps(value, ensure_ascii=False, indent=2))
            editor.setAccessibleName(label)
            page_layout.addWidget(editor, 1)
            self.override_tabs.addTab(page, label)
            self._editor_by_name[name] = editor
        root.addWidget(self.override_tabs, 1)

        self.error_label = QLabel("")
        self.error_label.setObjectName("dialogError")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        note = QLabel("应用后将以当前内存规则重新分析，尚不会写盘。")
        note.setObjectName("dialogFooterNote")
        footer.addWidget(note, 1)
        cancel = QPushButton("取消")
        cancel.setObjectName("ghostButton")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        apply_button = QPushButton("应用到内存")
        apply_button.setObjectName("accentButton")
        apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_button.clicked.connect(self._apply)
        footer.addWidget(apply_button)
        root.addLayout(footer)

    def _show_error(self, message: str, tab_name: str | None = None) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        if tab_name is not None:
            for index in range(self.override_tabs.count()):
                editor = self.override_tabs.widget(index)
                if editor is self._editor_by_name.get(tab_name):
                    self.override_tabs.setCurrentIndex(index)
                    break

    def _apply(self) -> None:
        raw_overrides: dict[str, Any] = {}
        labels = {
            "force_layer": "强制分层（force_layer）",
            "force_after": "强制在后（force_after）",
            "force_before": "强制在前（force_before）",
        }
        for name, editor in self._editor_by_name.items():
            text = editor.toPlainText().strip()
            if not text:
                raw_overrides[name] = {}
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                self._show_error(
                    f"{labels[name]} 不是有效 JSON：{exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）",
                    name,
                )
                return
            allowed = (dict,) if name == "force_layer" else (dict, list)
            if not isinstance(parsed, allowed):
                expected = "JSON 对象" if name == "force_layer" else "JSON 对象或成对数组"
                self._show_error(f"{labels[name]} 必须是{expected}，例如 {{}}。", name)
                return
            raw_overrides[name] = parsed

        raw_data = self._original.to_dict()
        layer_priorities = {layer_id: spin.value() for layer_id, spin in self._priority_spins.items()}
        for layer_data in raw_data["layers"]:
            layer_data["priority"] = layer_priorities[layer_data["id"]]
        raw_data["manual_overrides"] = raw_overrides
        try:
            candidate = parse_rules(raw_data, source_path=self._original.source_path)
        except RuleError as exc:
            self._show_error(f"规则未应用：{exc}")
            return
        self.rules_result = candidate
        self.accept()
