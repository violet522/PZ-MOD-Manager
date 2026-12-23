"""顶部路径、目标版本与路径预设栏。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class SourceBar(QFrame):
    browseWorkshopRequested = Signal()
    browseLocalRequested = Signal()
    scanRequested = Signal()
    autoDetectRequested = Signal()
    loadPresetRequested = Signal()
    savePresetRequested = Signal()
    saveOrderRequested = Signal()
    loadOrderRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("sourceBar")
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 13)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel("扫描来源")
        title.setObjectName("sourceBarTitle")
        top.addWidget(title)
        self.source_hint = QLabel("只读扫描 · 工坊 108600 与本地 mods 可同时载入")
        self.source_hint.setObjectName("sourceBarHint")
        top.addWidget(self.source_hint)
        top.addStretch(1)
        self.rules_hint = QLabel("规则加载中…")
        self.rules_hint.setObjectName("rulesHint")
        top.addWidget(self.rules_hint)
        layout.addLayout(top)

        paths = QHBoxLayout()
        paths.setSpacing(14)
        paths.addLayout(self._path_block("工坊目录", "Steam 创意工坊 108600", "workshop"), 1)
        paths.addLayout(self._path_block("本地 MOD 目录", "Zomboid/mods", "local"), 1)
        layout.addLayout(paths)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        version_label = QLabel("目标版本")
        version_label.setObjectName("fieldLabel")
        controls.addWidget(version_label)
        self.version_combo = QComboBox()
        self.version_combo.setObjectName("versionCombo")
        self.version_combo.setEditable(True)
        self.version_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.version_combo.setMinimumWidth(124)
        for version in ("42.13.1", "42.0.0", "41.78.16"):
            self.version_combo.addItem(version)
        self.version_combo.setCurrentText("42.13.1")
        self.version_combo.setToolTip("可输入任意 41.x / 42.x 版本号。B42 使用 common + 不高于目标的最高版本层。")
        self.version_combo.lineEdit().setPlaceholderText("42.13.1")
        controls.addWidget(self.version_combo)
        self.version_hint = QLabel("B42 自动选层：common + 不高于目标的最高版本层")
        self.version_hint.setObjectName("versionHint")
        self.version_hint.setToolTip(
            "B42 自动选层：common + 不高于目标的最高版本层。\n"
            "启动/自动探测会只读读取本机游戏版本；可用 --version 固定目标版本。"
        )
        controls.addWidget(self.version_hint)
        controls.addStretch(1)

        self.auto_detect_button = QPushButton("自动探测")
        self.auto_detect_button.setObjectName("ghostButton")
        self.auto_detect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_detect_button.setToolTip("探测本机 Zomboid/mods 与 Steam libraryfolders.vdf 中的 108600 目录")
        self.auto_detect_button.clicked.connect(lambda _checked=False: self.autoDetectRequested.emit())
        controls.addWidget(self.auto_detect_button)

        self.preset_button = QPushButton("路径预设 ▾")
        self.preset_button.setObjectName("ghostButton")
        self.preset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preset_button.setToolTip("把工坊目录、本地目录、目标版本与日志位置保存为 JSON 预设，或载入已有预设")
        preset_menu = QMenu(self.preset_button)
        load_action = QAction("载入路径预设…", preset_menu)
        save_action = QAction("保存当前为路径预设…", preset_menu)
        load_action.triggered.connect(lambda _checked=False: self.loadPresetRequested.emit())
        save_action.triggered.connect(lambda _checked=False: self.savePresetRequested.emit())
        preset_menu.addAction(load_action)
        preset_menu.addAction(save_action)
        self.preset_button.setMenu(preset_menu)
        controls.addWidget(self.preset_button)

        self.save_order_button = QPushButton("保存状态")
        self.save_order_button.setObjectName("ghostButton")
        self.save_order_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_order_button.setEnabled(False)
        self.save_order_button.setToolTip(
            "把当前启用/禁用、顺序、锁定项、忽略项与目标版本另存为状态快照 pz-mod-state.json；\n"
            "只写入你显式选择的位置，不修改游戏 MOD、存档或路径预设。\n"
            "程序还会把当前状态自动保存为同级 last_state.json（可用 --no-auto-state 关闭）。"
        )
        self.save_order_button.clicked.connect(
            lambda _checked=False: self.saveOrderRequested.emit()
        )
        controls.addWidget(self.save_order_button)
        self.load_order_button = QPushButton("载入状态")
        self.load_order_button.setObjectName("ghostButton")
        self.load_order_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_order_button.setEnabled(False)
        self.load_order_button.setToolTip(
            "打开 MOD 状态快照，按 mod_id 大小写不敏感合并到当前扫描结果；\n"
            "恢复启用/禁用、顺序与锁定状态并后台重新校验硬约束。新 MOD 默认未启用，已移除的温和跳过。"
        )
        self.load_order_button.clicked.connect(
            lambda _checked=False: self.loadOrderRequested.emit()
        )
        controls.addWidget(self.load_order_button)

        self.scan_button = QPushButton("扫描并检查")
        self.scan_button.setObjectName("accentButton")
        self.scan_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_button.setMinimumWidth(124)
        self.scan_button.setToolTip("在后台线程扫描 MOD、计算哈希、排序并检查冲突（Ctrl+Enter）")
        self.scan_button.clicked.connect(lambda _checked=False: self.scanRequested.emit())
        controls.addWidget(self.scan_button)
        layout.addLayout(controls)

    def _path_block(self, label_text: str, placeholder: str, name: str) -> QVBoxLayout:
        block = QVBoxLayout()
        block.setSpacing(5)
        label = QLabel(label_text)
        label.setObjectName("fieldLabel")
        block.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(6)
        edit = QLineEdit()
        edit.setObjectName(f"{name}PathEdit")
        edit.setPlaceholderText(placeholder)
        edit.setClearButtonEnabled(True)
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button = QPushButton("浏览…")
        button.setObjectName("browseButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if name == "workshop":
            self.workshop_edit = edit
            self.workshop_browse_button = button
            button.clicked.connect(lambda _checked=False: self.browseWorkshopRequested.emit())
        else:
            self.local_edit = edit
            self.local_browse_button = button
            button.clicked.connect(lambda _checked=False: self.browseLocalRequested.emit())
        row.addWidget(edit, 1)
        row.addWidget(button)
        block.addLayout(row)
        return block

    # ------------------------------------------------------------------ 状态读写
    def workshop_path(self) -> str:
        return self.workshop_edit.text().strip()

    def local_path(self) -> str:
        return self.local_edit.text().strip()

    def target_version(self) -> str:
        return self.version_combo.currentText().strip()

    def set_paths(
        self,
        workshop: str | None = None,
        local: str | None = None,
        target_version: str | None = None,
    ) -> None:
        if workshop is not None:
            self.workshop_edit.setText(workshop)
        if local is not None:
            self.local_edit.setText(local)
        if target_version:
            self.version_combo.setCurrentText(target_version)

    def set_rules_hint(self, text: str) -> None:
        self.rules_hint.setText(text)

    def set_version_hint(self, text: str, tooltip: str = "") -> None:
        self.version_hint.setText(text)
        if tooltip:
            self.version_hint.setToolTip(tooltip)

    def set_scan_running(self, running: bool) -> None:
        self.scan_button.setEnabled(not running)
        self.scan_button.setText("后台扫描中…" if running else "扫描并检查")
        for widget in (
            self.auto_detect_button,
            self.preset_button,
            self.save_order_button,
            self.load_order_button,
            self.workshop_browse_button,
            self.local_browse_button,
        ):
            widget.setEnabled(not running)
        self.workshop_edit.setEnabled(not running)
        self.local_edit.setEnabled(not running)
        self.version_combo.setEnabled(not running)
