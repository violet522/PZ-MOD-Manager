"""PySide6 界面/线程集成测试（离屏平台，不访问真实游戏目录）。"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtCore import QEventLoop, QModelIndex, QPoint, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QHeaderView,
    QPushButton,
    QStyleOptionViewItem,
)

from core.checker import _build_overlap_indexes
from core.models import (
    ISSUE_INCOMPATIBLE,
    CheckResult,
    ConflictIssue,
    LogIssue,
    LogParseResult,
    load_rules,
)
from core.exporter import render_default_backup
from core.order_snapshot import build_order_snapshot
from core.reference import render_diff_markdown
from core.scanner import scan_mods
from core.sorter import sort_mods
from tests.generate_mock_mods import generate_mock_data
from ui.main_window import MainWindow
from ui.widgets.diff_dialog import DiffDialog
from ui.widgets.log_view import LogView
from ui.widgets.mod_table import (
    COL_ENABLED,
    COL_LOCK,
    COL_MOD,
    ROW_DATA_ROLE,
    ModTableDelegate,
    ModTableModel,
)
from ui.widgets.rules_dialog import RulesDialog
from ui.workers import TaskManager, default_enabled_uids, load_preset_task


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if not isinstance(app, QApplication):
        raise RuntimeError("QApplication 不可用")
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei UI")
    font.setPointSize(10)
    app.setFont(font)
    return app


def _wait_until(app: QApplication, condition, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
    return bool(condition())


def _settle(app: QApplication, milliseconds: int = 120) -> None:
    deadline = time.monotonic() + milliseconds / 1000.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 25)
        time.sleep(0.008)


class GuiFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _app()
        cls._tmp = tempfile.TemporaryDirectory(prefix="pzmm_gui_")
        cls.tmp = Path(cls._tmp.name)
        cls.sample = cls.tmp / "sample"
        generate_mock_data(cls.sample)
        cls.rules = load_rules(PROJECT_ROOT / "rules.json")
        cls.valid = cls.sample / "valid"
        cls.issues = cls.sample / "issues"

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def make_window(self, scenario: str = "valid", log_path: str | None = None) -> MainWindow:
        base = self.sample / scenario
        window = MainWindow(
            initial_paths={
                "workshop": str(base / "workshop" / "108600"),
                "local": str(base / "local" / "mods"),
                "target_version": "42.13.1",
                "log_path": str(self.issues / "logs") if log_path is None else log_path,
            },
            auto_state=False,
        )
        window._ui_errors = []  # type: ignore[attr-defined]
        window._show_error = lambda title, message: window._ui_errors.append((title, message))  # type: ignore[attr-defined]
        window.show()
        self.assertTrue(_wait_until(self.app, lambda: window._bootstrap_ready and not window._bootstrap_job, 6.0))
        return window

    def scan_window(self, window: MainWindow) -> None:
        window.source_bar.scan_button.click()
        ok = _wait_until(
            self.app,
            lambda: not window._scan_job
            and not window._analysis_job
            and window._scan_result is not None
            and window._analysis is not None,
            20.0,
        )
        self.assertTrue(ok, window.status_label.text())
        _settle(self.app, 120)

    def wait_analysis(self, window: MainWindow) -> None:
        ok = _wait_until(
            self.app,
            lambda: not window._analysis_job
            and not window._scan_job
            and not window._order_debounce_timer.isActive()
            and window._pending_order_uids is None,
            15.0,
        )
        self.assertTrue(ok, window.status_label.text())
        _settle(self.app, 60)

    def tearDown(self) -> None:
        _settle(self.app, 20)


class TaskManagerTests(GuiFixture):
    def test_worker_runs_on_threadpool_and_result_returns_on_main_thread(self) -> None:
        manager = TaskManager(max_threads=2)
        main_ident = threading.get_ident()
        finished: list[tuple] = []
        progress: list[tuple] = []
        failed: list[tuple] = []
        manager.finished.connect(lambda job, kind, result: finished.append((job, kind, result)))
        manager.progress.connect(lambda job, kind, percent, message: progress.append((percent, message)))
        manager.failed.connect(lambda job, kind, etype, message: failed.append((job, kind, etype, message)))

        def work(report, cancel):
            report("first", 0.25)
            report("second", 0.85)
            return {
                "thread": threading.get_ident(),
                "cancelled": cancel(),
                "result_thread": threading.get_ident(),
            }

        manager.submit("unit", work)
        self.assertTrue(_wait_until(self.app, lambda: len(finished) == 1, 5.0))
        _job, kind, result = finished[0]
        self.assertEqual(kind, "unit")
        self.assertNotEqual(result["thread"], main_ident)
        self.assertFalse(result["cancelled"])
        self.assertEqual(result["result_thread"], result["thread"])
        # 槽函数（lambda 连接）在事件循环里由主线程调用；记录线程校验。
        self.assertEqual(threading.get_ident(), main_ident)
        self.assertGreaterEqual(len(progress), 2)
        self.assertTrue(any(message == "first" for _percent, message in progress))
        self.assertEqual(failed, [])

        def broken(_report, _cancel):
            raise RuntimeError("explicit test failure")

        manager.submit("broken", broken)
        self.assertTrue(_wait_until(self.app, lambda: len(failed) == 1, 5.0))
        self.assertEqual(failed[0][2], "RuntimeError")
        self.assertIn("explicit test failure", failed[0][3])
        manager.shutdown()

    def test_cancelled_job_reports_cancelled_not_finished(self) -> None:
        manager = TaskManager(max_threads=2)
        finished: list[object] = []
        cancelled: list[str] = []
        manager.finished.connect(lambda _job, _kind, result: finished.append(result))
        manager.cancelled.connect(lambda _job, kind: cancelled.append(kind))

        def looping(report, cancel):
            for _ in range(2000):
                report("working", 0.3)
                if cancel():
                    # 核心函数会抛 OperationCancelled；这里验证 worker 自己的取消分支。
                    from core.models import OperationCancelled

                    raise OperationCancelled()
                time.sleep(0.005)
            return "never"

        job = manager.submit("loop", looping)
        manager.cancel(job)
        self.assertTrue(_wait_until(self.app, lambda: len(cancelled) == 1, 5.0))
        self.assertEqual(cancelled, ["loop"])
        self.assertEqual(finished, [])
        manager.shutdown()


class ModTableModelTests(GuiFixture):
    def setUp(self) -> None:
        self.scan = scan_mods(
            str(self.valid / "workshop" / "108600"),
            str(self.valid / "local" / "mods"),
            self.rules,
            "42.13.1",
        )
        self.enabled = default_enabled_uids(self.scan.mods)
        self.sort = sort_mods(self.scan.mods, self.rules, self.enabled)
        self.ordered_uids = [
            next(mod.uid for mod in self.scan.mods if mod.mod_id == mod_id)
            for mod_id in self.sort.order
        ]
        self.model = ModTableModel()
        self.model.set_mods(
            self.scan.mods,
            self.enabled,
            self.ordered_uids,
            [],
            self.sort,
            {layer.id: layer.name for layer in self.rules.layers},
        )

    def test_columns_check_state_and_display_roles(self) -> None:
        self.assertEqual(self.model.columnCount(), 6)
        self.assertEqual(self.model.rowCount(), 6)
        self.assertEqual(self.model.uid_at(0), self.ordered_uids[0])
        index = self.model.index(0, COL_ENABLED)
        self.assertEqual(self.model.data(index, Qt.ItemDataRole.CheckStateRole), Qt.CheckState.Checked)
        self.assertTrue(self.model.flags(index) & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertTrue(self.model.flags(index) & Qt.ItemFlag.ItemIsDragEnabled)
        self.assertEqual(self.model.data(self.model.index(0, COL_MOD), Qt.ItemDataRole.DisplayRole), "Core Framework Library")
        self.assertIn("framework", self.model.data(self.model.index(0, 3), Qt.ItemDataRole.ToolTipRole))
        self.assertEqual(self.model.data(self.model.index(0, 4), Qt.ItemDataRole.DisplayRole), "2")
        self.assertEqual(self.model.headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole), "模组")
        self.assertEqual(self.model.data(self.model.index(0, COL_MOD), ROW_DATA_ROLE).mod_id, "CoreFramework")

    def test_check_toggle_emits_signal_and_reorders_rows(self) -> None:
        events: list[tuple[str, bool]] = []
        self.model.enabledChanged.connect(lambda uid, enabled: events.append((uid, enabled)))
        core_uid = self.ordered_uids[0]
        row = self.model.row_of_uid(core_uid)
        ok = self.model.setData(self.model.index(row, COL_ENABLED), Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
        self.assertTrue(ok)
        self.assertEqual(events, [(core_uid, False)])
        self.assertFalse(self.model.is_enabled(core_uid))
        self.assertEqual(self.model.rowCount(), 6)
        self.assertNotEqual(self.model.uid_at(0), core_uid)
        # 再次勾选会追加到启用区末尾，并重新触发 signal。
        new_row = self.model.row_of_uid(core_uid)
        self.model.setData(self.model.index(new_row, COL_ENABLED), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
        self.assertEqual(events[-1], (core_uid, True))
        self.assertTrue(self.model.is_enabled(core_uid))
        self.assertEqual(self.model.enabled_uids_in_order()[-1], core_uid)

    def test_lock_toggle_and_click_roles(self) -> None:
        events: list[tuple[str, bool]] = []
        self.model.lockChanged.connect(lambda uid, locked: events.append((uid, locked)))
        uid = self.ordered_uids[0]
        row = self.model.row_of_uid(uid)
        self.model.toggle_lock(uid)
        self.assertTrue(self.model.is_locked(uid))
        self.assertEqual(events, [(uid, True)])
        self.assertTrue(self.model.data(self.model.index(row, COL_LOCK), ROW_DATA_ROLE) is not None)
        self.assertIn("锁定", self.model.data(self.model.index(row, COL_LOCK), Qt.ItemDataRole.DisplayRole))
        # 通过 setData 也能切换锁定。
        self.assertTrue(self.model.setData(self.model.index(row, COL_LOCK), True, Qt.ItemDataRole.EditRole))
        self.assertFalse(self.model.is_locked(uid))
        self.assertEqual(events[-1], (uid, False))

    def test_drag_drop_reorders_enabled_rows_and_never_drags_disabled(self) -> None:
        order_events: list[list[str]] = []
        self.model.orderChanged.connect(lambda uids: order_events.append(list(uids)))
        cn_uid = next(mod.uid for mod in self.scan.mods if mod.mod_id == "ChineseAlt")
        source_row = self.model.row_of_uid(cn_uid)
        self.assertEqual(source_row, 4)
        mime = self.model.mimeData([self.model.index(source_row, COL_MOD)])
        self.assertIsNotNone(mime)
        self.assertTrue(self.model.canDropMimeData(mime, Qt.DropAction.MoveAction, 3, 0, QModelIndex()))
        self.assertTrue(self.model.dropMimeData(mime, Qt.DropAction.MoveAction, 3, 0, QModelIndex()))
        self.assertEqual(self.model.enabled_uids_in_order()[3], cn_uid)
        self.assertEqual(order_events[-1][3], cn_uid)
        self.assertEqual(self.model.enabled_uids_in_order()[:3], self.ordered_uids[:3])
        self.assertTrue(self.model.dropMimeData(mime, Qt.DropAction.MoveAction, 4, 0, QModelIndex()) is False)
        # 停用的行不能被拖拽：取消勾选后 mimeData 返回 None。
        row = self.model.row_of_uid(cn_uid)
        self.model.setData(self.model.index(row, COL_ENABLED), Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
        self.assertIsNone(
            self.model.mimeData([self.model.index(self.model.row_of_uid(cn_uid), COL_MOD)])
        )
        # Core 是启用区第一行；停用区只接受拖放追加，不能把启用行拖成 disabled。
        self.assertEqual(self.model.rowCount(), 6)
        self.assertTrue(all(self.model.is_enabled(uid) for uid in self.model.enabled_uids_in_order()))

    def test_unavailable_mod_is_not_checkable(self) -> None:
        b42 = self.sample / "b42"
        scan = scan_mods(str(b42 / "workshop" / "108600"), str(b42 / "local" / "mods"), self.rules, "42.13.1")
        enabled = default_enabled_uids(scan.mods)
        sort = sort_mods(scan.mods, self.rules, enabled)
        model = ModTableModel()
        model.set_mods(scan.mods, enabled, [mod.uid for mod in scan.mods if mod.uid in set(enabled)], [], sort, {})
        only_next = next(mod for mod in scan.mods if mod.mod_id == "OnlyNext")
        row = model.row_of_uid(only_next.uid)
        self.assertGreaterEqual(row, 0)
        self.assertFalse(model.is_enabled(only_next.uid))
        self.assertFalse(model.flags(model.index(row, COL_ENABLED)) & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertFalse(model.setData(model.index(row, COL_ENABLED), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole))
        # 不可用行没有启用行号，但仍可选中查看原因。
        self.assertEqual(model.data(model.index(row, 1), Qt.ItemDataRole.DisplayRole), "—")
        self.assertIn("不适用于目标版本", model.data(model.index(row, COL_MOD), Qt.ItemDataRole.ToolTipRole))

    def test_disabled_order_preserved_and_newly_disabled_appended_bottom(self) -> None:
        model = self.model
        by_id = {mod.mod_id: mod for mod in self.scan.mods}
        core_uid = by_id["CoreFramework"].uid
        weapon_uid = by_id["WeaponPack"].uid
        layer_names = {layer.id: layer.name for layer in self.rules.layers}

        for uid in (core_uid, weapon_uid):
            row = model.row_of_uid(uid)
            self.assertTrue(
                model.setData(
                    model.index(row, COL_ENABLED),
                    Qt.CheckState.Unchecked,
                    Qt.ItemDataRole.CheckStateRole,
                )
            )
        # 后禁用的 MOD 追加到禁用区底部。
        self.assertEqual(model.disabled_uids_in_order(), [core_uid, weapon_uid])
        self.assertEqual(model.uid_at(4), core_uid)
        self.assertEqual(model.uid_at(5), weapon_uid)

        # 重新启用会从禁用区移除并追加到启用区末尾。
        row = model.row_of_uid(core_uid)
        model.setData(
            model.index(row, COL_ENABLED),
            Qt.CheckState.Checked,
            Qt.ItemDataRole.CheckStateRole,
        )
        self.assertEqual(model.enabled_uids_in_order()[-1], core_uid)
        self.assertEqual(model.disabled_uids_in_order(), [weapon_uid])

        # 再次禁用 core：位于 weapon 之后（底部）。
        row = model.row_of_uid(core_uid)
        model.setData(
            model.index(row, COL_ENABLED),
            Qt.CheckState.Unchecked,
            Qt.ItemDataRole.CheckStateRole,
        )
        self.assertEqual(model.disabled_uids_in_order(), [weapon_uid, core_uid])
        self.assertEqual(model.uid_at(model.rowCount() - 1), core_uid)

        # apply_analysis 收到计划中的禁用顺序时，优先按该顺序恢复，
        # 其余既有禁用项保持相对顺序；这里故意用与当前相反的顺序。
        enabled_now = model.enabled_uids_in_order()
        model.apply_analysis(
            enabled_now,
            enabled_now,
            [],
            self.sort,
            layer_names,
            disabled_uids=[core_uid, weapon_uid],
        )
        self.assertEqual(model.disabled_uids_in_order(), [core_uid, weapon_uid])
        self.assertEqual(model.uid_at(4), core_uid)
        self.assertEqual(model.uid_at(5), weapon_uid)


class MainWindowWorkflowTests(GuiFixture):
    def test_valid_scan_updates_all_tabs_and_exports_preview(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        expected = ["CoreFramework", "WeaponPack", "MechanicsTweaks", "MapExpansion", "ChineseAlt", "ChineseWeapons"]
        self.assertEqual(window.mod_model.rowCount(), 6)
        self.assertEqual(window._analysis.sort_result.order, expected)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual([window.tabs.tabText(i) for i in range(3)], ["模组与排序  6/6", "冲突诊断", "日志诊断"])
        self.assertTrue(window.export_drawer.is_available())
        self.assertIn("Mods=CoreFramework;WeaponPack;MechanicsTweaks", window.export_drawer.config_view.toPlainText())
        self.assertEqual(window.conflict_view.visible_count(), 0)
        self.assertEqual(window.footer_summary.text(), "6 个 MOD  ·  6 启用  ·  0 未忽略错误  ·  0 未忽略警告")
        self.assertIn("规则 v1.0", window.source_bar.rules_hint.text())
        # 选中第二行，右侧详情应从概览切换成 WeaponPack 的详情。
        window.table.selectRow(1)
        _settle(self.app, 150)
        labels = [label.text() for label in window.detail_panel.content.findChildren(type(window.empty_title))]
        self.assertIn("Frostline Weapon Pack", labels)
        self.assertTrue(any("content" in text and "priority 40" in text for text in labels))
        self.assertTrue(any("WeaponPack 必须先于" in text or "loadModBefore" in text for text in labels))
        self.assertTrue(any("weapon" in text and "pack" in text for text in labels))
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_hard_dependency_toggle_blocks_export_and_rolls_back_when_reenabled(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        core = next(mod for mod in window._scan_result.mods if mod.mod_id == "CoreFramework")
        row = window.mod_model.row_of_uid(core.uid)
        window.mod_model.setData(window.mod_model.index(row, COL_ENABLED), Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
        self.wait_analysis(window)
        self.assertFalse(window._analysis.sort_result.ok)
        self.assertFalse(window.export_drawer.is_available())
        self.assertFalse(window.export_drawer.copy_button.isEnabled())
        self.assertFalse(window.export_drawer.save_server_button.isEnabled())
        codes = {issue.code for issue in window._analysis.check_result.issues}
        self.assertIn("DISABLED_REQUIRE", codes)
        self.assertIn("SKIPPED_OPTIONAL_RULE", codes)
        self.assertNotIn("MISSING_ORDER_TARGET", codes)
        self.assertIn("已跳过", window.status_label.text())
        self.assertIn("可选 MOD 的约束", window.status_label.text())
        self.assertTrue(
            all(
                issue.severity == "INFO"
                for issue in window._analysis.check_result.issues
                if issue.code == "SKIPPED_OPTIONAL_RULE"
            )
        )
        self.assertTrue(window._analysis.sort_result.skipped_optional_rules)
        self.assertEqual(window._selected_uid, core.uid)
        self.assertEqual(window.mod_model.mod_by_uid(window._selected_uid).mod_id, "CoreFramework")
        self.assertIn("导出已锁定", window.status_label.text())
        # 在冲突页筛选错误级别可以看到硬约束错误。
        window.conflict_view.set_severity_filter("ERROR")
        self.assertGreaterEqual(window.conflict_view.visible_count(), 1)
        # 再勾选恢复：顺序、依赖与导出都恢复有效。
        row = window.mod_model.row_of_uid(core.uid)
        window.mod_model.setData(window.mod_model.index(row, COL_ENABLED), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertTrue(window.export_drawer.is_available())
        self.assertEqual(window._analysis.check_result.error_count, 0)
        self.assertEqual(window.detail_panel.scroll.verticalScrollBar().value(), 0)
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_missing_optional_order_target_keeps_export_available_and_shows_gentle_hint(self) -> None:
        source = self.sample / "valid"
        base = self.tmp / "optional_gui_case" / "valid"
        shutil.copytree(source, base)
        info_path = base / "local" / "mods" / "MechanicsTweaks" / "mod.info"
        info_path.write_text(
            info_path.read_text(encoding="utf-8") + "\nloadModAfter=OptionalPatch\n",
            encoding="utf-8",
        )
        window = MainWindow(
            initial_paths={
                "workshop": str(base / "workshop" / "108600"),
                "local": str(base / "local" / "mods"),
                "target_version": "42.13.1",
                "log_path": "",
            },
            auto_state=False,
        )
        window._ui_errors = []  # type: ignore[attr-defined]
        window._show_error = lambda title, message: window._ui_errors.append((title, message))  # type: ignore[attr-defined]
        try:
            window.show()
            self.assertTrue(
                _wait_until(
                    self.app,
                    lambda: window._bootstrap_ready and not window._bootstrap_job,
                    6.0,
                )
            )
            self.scan_window(window)
            self.assertTrue(window._analysis.sort_result.ok)
            self.assertTrue(window.export_drawer.is_available())
            self.assertEqual(window._analysis.check_result.error_count, 0)
            self.assertEqual(len(window._analysis.sort_result.skipped_optional_rules), 1)
            self.assertIn(
                "OptionalPatch", window._analysis.sort_result.skipped_optional_rules[0]
            )
            self.assertIn("OptionalPatch 未安装", window._analysis.sort_result.skipped_optional_rules[0])
            self.assertIn("已跳过 1 条未安装/未启用可选 MOD 的约束", window.status_label.text())
            self.assertIn("扫描完成", window.status_label.text())
            self.assertNotIn("导出已锁定", window.status_label.text())
            # 智能排序完成提示同样追加跳过数量，不弹窗。
            window._on_smart_sort_requested()
            self.wait_analysis(window)
            self.assertTrue(window._analysis.sort_result.ok)
            self.assertIn("智能排序完成", window.status_label.text())
            self.assertIn("已跳过 1 条未安装/未启用可选 MOD 的约束", window.status_label.text())
            self.assertIn("OptionalPatch", window.status_label.toolTip())
            self.assertTrue(window.export_drawer.is_available())
            self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        finally:
            window.close()

    def test_manual_drag_validation_locking_and_smart_sort(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        model = window.mod_model
        cn_uid = next(mod.uid for mod in window._scan_result.mods if mod.mod_id == "ChineseAlt")
        wp_uid = next(mod.uid for mod in window._scan_result.mods if mod.mod_id == "WeaponPack")

        def drag(uid: str, target_row: int) -> None:
            row = model.row_of_uid(uid)
            mime = model.mimeData([model.index(row, COL_MOD)])
            self.assertIsNotNone(mime)
            self.assertTrue(model.dropMimeData(mime, Qt.DropAction.MoveAction, target_row, 0, QModelIndex()))

        # 把 ChineseAlt 拖到 MapExpansion 之前：仍满足全部硬约束。
        drag(cn_uid, 3)
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.strategy, "manual")
        self.assertEqual(window._analysis.sort_result.order[3:5], ["ChineseAlt", "MapExpansion"])
        self.assertIn("Mods=CoreFramework;WeaponPack;MechanicsTweaks;ChineseAlt;MapExpansion", window._analysis.config_text)

        # 把 WeaponPack 拖到末尾：违反其 loadModBefore / 被依赖关系，顺序保留为预览但导出锁定。
        drag(wp_uid, 6)
        self.wait_analysis(window)
        self.assertFalse(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.strategy, "manual")
        self.assertEqual(window._analysis.sort_result.order[-1], "WeaponPack")
        self.assertTrue(any("WeaponPack 必须先于" in msg for msg in window._analysis.sort_result.messages))
        self.assertFalse(window.export_drawer.is_available())
        self.assertEqual(window._analysis.config_text, "")

        # 智能排序（无锁）恢复满足硬约束且按层权重的最优顺序。
        window._on_smart_sort_requested()
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.order, ["CoreFramework", "WeaponPack", "MechanicsTweaks", "MapExpansion", "ChineseAlt", "ChineseWeapons"])

        # 手动把 ChineseAlt 放到 MapExpansion 之前，锁定该位置，再智能排序：锁定位置保持。
        drag(cn_uid, 3)
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        model.toggle_lock(cn_uid)
        self.assertTrue(model.is_locked(cn_uid))
        window._on_smart_sort_requested()
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.order[3:5], ["ChineseAlt", "MapExpansion"])
        self.assertEqual(window._analysis.sort_result.locked_ids, ["ChineseAlt"])
        self.assertEqual(window.export_drawer.status_label.text(), "排序有效 · 可以导出")

        # 解锁后再次智能排序，恢复层权重优先的 MapExpansion → ChineseAlt。
        model.toggle_lock(cn_uid)
        self.assertFalse(model.is_locked(cn_uid))
        window._on_smart_sort_requested()
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.order[3:5], ["MapExpansion", "ChineseAlt"])
        self.assertEqual(window._analysis.sort_result.locked_ids, [])
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_actual_mouse_checkbox_click_toggles_once_and_lock_only_applies_on_next_smart_sort(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        model = window.mod_model
        table = window.table
        core = next(mod for mod in window._scan_result.mods if mod.mod_id == "CoreFramework")
        enabled_events: list[tuple[str, bool]] = []
        lock_events: list[tuple[str, bool]] = []
        model.enabledChanged.connect(lambda uid, enabled: enabled_events.append((uid, enabled)))
        model.lockChanged.connect(lambda uid, locked: lock_events.append((uid, locked)))

        def click_cell(uid: str, column: int) -> None:
            row = model.row_of_uid(uid)
            self.assertGreaterEqual(row, 0)
            index = model.index(row, column)
            table.scrollTo(index)
            _settle(self.app, 60)
            rect = table.visualRect(index)
            self.assertTrue(rect.isValid())
            point = QPoint(rect.center())
            QTest.mouseClick(
                table.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                point,
            )
            _settle(self.app, 40)

        # 若委托默认 editorEvent 与 clicked 处理同时切换，这里会收到两次 enabledChanged 或状态不变。
        click_cell(core.uid, COL_ENABLED)
        self.wait_analysis(window)
        self.assertEqual(enabled_events, [(core.uid, False)])
        self.assertFalse(model.is_enabled(core.uid))
        self.assertFalse(window._analysis.sort_result.ok)
        # 重新启用同样只触发一次。
        click_cell(core.uid, COL_ENABLED)
        self.wait_analysis(window)
        self.assertEqual(enabled_events, [(core.uid, False), (core.uid, True)])
        self.assertTrue(model.is_enabled(core.uid))
        self.assertTrue(window._analysis.sort_result.ok)

        # 锁定点击立即更新标记与提示，但不启动分析、不改变顺序；下次智能排序才固定位置。
        weapon = next(mod for mod in window._scan_result.mods if mod.mod_id == "WeaponPack")
        order_before_lock = list(window._analysis.sort_result.order)
        job_before_lock = window._analysis_job
        click_cell(weapon.uid, COL_LOCK)
        self.assertEqual(lock_events, [(weapon.uid, True)])
        self.assertTrue(model.is_locked(weapon.uid))
        self.assertEqual(window._analysis_job, job_before_lock)
        self.assertEqual(window._analysis.sort_result.order, order_before_lock)
        self.assertIn("现在不会立即重排", window.status_label.text())
        self.assertIn("下次点击“智能排序”时才固定", window.status_label.text())
        self.assertIn("点击后当前不会立即重排", model.data(model.index(model.row_of_uid(weapon.uid), COL_LOCK), Qt.ItemDataRole.ToolTipRole))
        # 再点一次解除锁定，同样只发一次信号并说明当前顺序不变。
        click_cell(weapon.uid, COL_LOCK)
        self.assertEqual(lock_events, [(weapon.uid, True), (weapon.uid, False)])
        self.assertFalse(model.is_locked(weapon.uid))
        self.assertIn("当前顺序保持不变", window.status_label.text())
        self.assertEqual(window._analysis.sort_result.order, order_before_lock)
        window.close()

    def test_sort_valid_but_active_error_is_consistent_between_overview_drawer_and_worker(self) -> None:
        window = self.make_window("issues")
        self.scan_window(window)
        rivals = [mod for mod in window._scan_result.mods if mod.mod_id in {"RivalA", "RivalB"}]
        enabled = [mod.uid for mod in rivals]
        window._enabled_uids = list(enabled)
        window._locked_uids = []
        window._ignored_keys = []
        window._selected_uid = ""
        window._start_analysis(
            mode="auto",
            base_order_uids=enabled,
            selected_uid="",
            status_text="test: rivals only",
        )
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.check_result.error_count, 1)
        self.assertFalse(window._analysis.config_available)
        self.assertFalse(window.export_drawer.is_available())
        self.assertEqual(window.export_drawer.status_label.text(), "导出已锁定")
        self.assertIn("1 个未忽略的错误级诊断", window.export_drawer.status_reason.text())
        self.assertIn("导出仍被锁定", window.status_label.text())
        self.assertIn("未忽略错误", window.footer_summary.text())
        overview_labels = [label.text() for label in window.detail_panel.content.findChildren(type(window.empty_title))]
        self.assertTrue(
            any("硬约束已满足 · 仍有 1 个未忽略错误，导出锁定" in text for text in overview_labels)
        )
        self.assertFalse(any("可导出" in text and "均通过" in text for text in overview_labels))
        incompatible = next(
            issue for issue in window._analysis.check_result.issues if issue.code == ISSUE_INCOMPATIBLE
        )
        out = self.tmp / "rivals-export.txt"
        window._ask_save_path = lambda *_args: str(out)
        window._request_export("server")
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 80)
        self.assertFalse(out.exists())
        self.assertTrue(any("服务端配置导出已锁定" in message for _title, message in window._ui_errors))  # type: ignore[attr-defined]
        window._ui_errors.clear()  # type: ignore[attr-defined]

        # 通过界面忽略这条 ERROR 级诊断后：排序仍 ok、未忽略错误归零，抽屉/Worker 同步放行。
        window._on_ignore_requested(incompatible.group_key)
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.check_result.error_count, 0)
        self.assertEqual(window._analysis.check_result.ignored_error_count, 1)
        self.assertTrue(window._analysis.config_available)
        self.assertEqual(window.export_drawer.status_label.text(), "排序有效 · 可以导出")
        self.assertTrue(window.export_drawer.is_available())
        self.assertIn("已忽略 1（错误 1）", window.footer_summary.text())
        ignored_overview = [label.text() for label in window.detail_panel.content.findChildren(type(window.empty_title))]
        self.assertTrue(any("硬约束与错误诊断均通过 · 可导出" in text for text in ignored_overview))
        window._request_export("server")
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 100)
        self.assertTrue(out.exists())
        self.assertIn("Mods=RivalA;RivalB", out.read_text(encoding="utf-8"))
        self.assertEqual(window._analysis.config_text, out.read_text(encoding="utf-8"))
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_conflict_filters_ignore_and_restore_without_unlocking_hard_constraints(self) -> None:
        window = self.make_window("issues")
        self.scan_window(window)
        self.assertFalse(window._analysis.sort_result.ok)
        self.assertFalse(window.export_drawer.is_available())
        initial = window._analysis.check_result
        self.assertGreaterEqual(initial.error_count, 5)
        window.tabs.setCurrentIndex(1)
        _settle(self.app, 100)
        cards_all = window.conflict_view.visible_count()
        self.assertEqual(cards_all, len(initial.active_issues))
        window.conflict_view.set_severity_filter("ERROR")
        self.assertEqual(window.conflict_view.visible_count(), initial.error_count)
        window.conflict_view.search_edit.setText("distributions.lua")
        self.assertEqual(window.conflict_view.visible_count(), 1)
        window.conflict_view.search_edit.clear()
        window.conflict_view.set_severity_filter("ALL")

        self.assertTrue(any(issue.code == ISSUE_INCOMPATIBLE for issue in initial.active_issues))
        error_before = initial.error_count
        # 通过卡片上的真实按钮触发，验证 卡片 → ConflictView → MainWindow 的信号链路。
        card = next(card for card in window.conflict_view._cards if card.issue.code == ISSUE_INCOMPATIBLE)
        ignore_button = next(button for button in card.findChildren(QPushButton) if button.text() == "忽略此项")
        ignore_button.click()
        self.wait_analysis(window)
        after = window._analysis.check_result
        self.assertEqual(after.ignored_count, 1)
        self.assertEqual(after.error_count, error_before - 1)
        self.assertTrue(next(issue for issue in after.issues if issue.code == ISSUE_INCOMPATIBLE).ignored)
        # 忽略只隐藏诊断；循环依赖等硬约束仍让排序无效，导出继续锁定。
        self.assertFalse(window._analysis.sort_result.ok)
        self.assertFalse(window.export_drawer.is_available())
        window.conflict_view.set_severity_filter("IGNORED")
        self.assertEqual(window.conflict_view.visible_count(), 1)
        ignored_card = window.conflict_view._cards[0]
        restore_button = next(button for button in ignored_card.findChildren(QPushButton) if button.text() == "恢复显示")
        restore_button.click()
        self.wait_analysis(window)
        self.assertEqual(window._analysis.check_result.ignored_count, 0)
        self.assertEqual(window._analysis.check_result.error_count, error_before)
        window.conflict_view.set_severity_filter("ALL")
        self.assertEqual(window.conflict_view.visible_count(), len(window._analysis.check_result.active_issues))
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_log_view_parse_filter_stack_copy_and_locate(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        window.tabs.setCurrentIndex(2)
        _settle(self.app, 100)
        window._on_log_parse_requested()
        self.assertTrue(_wait_until(self.app, lambda: not window._log_job, 15.0))
        _settle(self.app, 150)
        self.assertIsInstance(window._log_result, LogParseResult)
        self.assertEqual(len(window._log_result.issues), 8)
        self.assertEqual(window.log_view.stat_total.value_label.text(), "8")
        self.assertEqual(window.log_view.stat_error.value_label.text(), "6")
        self.assertEqual(window.log_view.stat_warn.value_label.text(), "2")
        self.assertEqual(window.tabs.tabText(2), "日志诊断  8")
        self.assertEqual(window.footer_summary.text(), "6 个 MOD  ·  6 启用  ·  0 未忽略错误  ·  0 未忽略警告  ·  日志 8 条")
        window.log_view.severity_combo.setCurrentIndex(window.log_view.severity_combo.findData("WARN"))
        _settle(self.app, 100)
        self.assertEqual(len(window.log_view.visible_issues()), 2)
        self.assertTrue(all(issue.severity == "WARN" for issue in window.log_view.visible_issues()))
        window.log_view.copy_summary()
        copied = QApplication.clipboard().text()
        self.assertIn("Project Zomboid 日志诊断摘要", copied)
        self.assertIn("命中 2 条（ERROR 0 / WARN 2 / INFO 0）", copied)
        self.assertIn("NorthCounty", copied)
        # 回到全部，选择第一条，复制完整堆栈。
        window.log_view.severity_combo.setCurrentIndex(window.log_view.severity_combo.findData("ALL"))
        _settle(self.app, 100)
        window.log_view.select_issue_by_index(0)
        _settle(self.app, 80)
        window.log_view.copy_stack()
        copied_stack = QApplication.clipboard().text()
        self.assertIn("STACK TRACE", copied_stack)
        self.assertIn("KahluaException", copied_stack)
        # 选择一条能反查到 MOD 的报错并点击定位：切回模组页并选中相关 MOD。
        for index, issue in enumerate(window.log_view.visible_issues()):
            if issue.related_mod_ids:
                window.log_view.select_issue_by_index(index)
                _settle(self.app, 80)
                break
        related_uids = list(window.log_view._current_issue.related_mod_uids)
        self.assertTrue(related_uids)
        window.log_view._emit_locate()
        _settle(self.app, 120)
        self.assertEqual(window.tabs.currentIndex(), 0)
        self.assertIn(window._selected_uid, related_uids)
        self.assertGreaterEqual(window.table.currentIndex().row(), 0)
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_explicit_exports_run_in_worker_and_write_only_selected_files(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        out = self.tmp / "ui_exports"
        out.mkdir(exist_ok=True)
        paths = iter([out / "server.txt", out / "report.md", out / "report.json", out / "rules-copy.json"])
        window._ask_save_path = lambda *_args: str(next(paths))
        expected = window._analysis.config_text
        window.export_drawer.copy_button.click()
        self.assertEqual(QApplication.clipboard().text(), expected)
        self.assertIn("已复制", window.export_drawer.saved_label.text())

        window._request_export("server")
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 15.0))
        _settle(self.app, 100)
        self.assertEqual((out / "server.txt").read_text(encoding="utf-8"), expected)
        self.assertTrue(window.export_drawer.saved_label.isVisible())
        self.assertIn("已保存 服务端配置片段", window.export_drawer.saved_label.text())
        self.assertIn("已显式保存服务端配置片段", window.status_label.text())
        # MOD 源目录没有被写入任何文件。
        self.assertFalse(any(True for _ in self.valid.rglob("server.txt")))

        window._request_export("markdown")
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 15.0))
        _settle(self.app, 100)
        md = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn("# Project Zomboid MOD 体检报告", md)
        self.assertIn("Weapon Pack 汉化补丁", md)
        self.assertIn("Mods=CoreFramework;WeaponPack;MechanicsTweaks", md)

        window._request_export("json")
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 15.0))
        _settle(self.app, 100)
        payload = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], "pz-mod-manager-report/1")
        self.assertTrue(payload["summary"]["sort_ok"])
        self.assertEqual(payload["summary"]["mods_total"], 6)
        self.assertTrue(payload["rules"]["precedence"][0].startswith("require"))
        self.assertEqual(payload["summary"]["skipped_optional_rules"], 0)

        # 在内存中改规则，再显式保存副本；原 rules.json 不应被自动改掉。
        window._rules.layers[0].priority = 7
        window._rules_modified = True
        window._apply_rules_to_ui()
        self.assertIn("内存已修改", window.source_bar.rules_hint.text())
        source_rules = PROJECT_ROOT / "rules.json"
        source_hash_before = source_rules.read_bytes()
        window._on_save_rules_requested()
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 15.0))
        _settle(self.app, 100)
        saved = json.loads((out / "rules-copy.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["layers"][0]["priority"], 7)
        self.assertEqual(source_rules.read_bytes(), source_hash_before)
        self.assertIn("内存已修改", window.source_bar.rules_hint.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_export_buttons_disabled_when_hard_constraints_fail(self) -> None:
        window = self.make_window("issues")
        self.scan_window(window)
        self.assertFalse(window.export_drawer.is_available())
        self.assertFalse(window.export_drawer.copy_button.isEnabled())
        self.assertFalse(window.export_drawer.save_server_button.isEnabled())
        self.assertTrue(window.export_drawer.markdown_button.isEnabled())
        self.assertTrue(window.export_drawer.json_button.isEnabled())
        self.assertEqual(window.export_drawer.status_label.text(), "导出已锁定")
        self.assertIn("硬约束", window.export_drawer.status_reason.text())
        # 报告仍可导出，并明确标记排序未通过；这只写报告，不写顺序配置。
        report = self.tmp / "blocked-report.md"
        window._ask_save_path = lambda *_args: str(report)
        window._request_export("markdown")
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 15.0))
        _settle(self.app, 100)
        text = report.read_text(encoding="utf-8")
        self.assertIn("导出已锁定", text)
        self.assertNotIn("```ini\nMods=", text)
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_path_preset_worker_loads_relative_preset_into_fields(self) -> None:
        window = self.make_window("valid", log_path="")
        preset_path = self.sample / "presets" / "b42.json"
        window._preset_job = window.manager.submit("preset_load", load_preset_task(str(preset_path)))
        _settle(self.app, 50)
        self.assertTrue(_wait_until(self.app, lambda: not window._preset_job, 6.0))
        _settle(self.app, 80)
        self.assertEqual(Path(window.source_bar.workshop_path()), (self.sample / "b42" / "workshop" / "108600").resolve())
        self.assertEqual(Path(window.source_bar.local_path()), (self.sample / "b42" / "local" / "mods").resolve())
        self.assertEqual(window.source_bar.target_version(), "41.78.16")
        self.assertEqual(Path(window.log_view.log_path()), (self.issues / "logs").resolve())
        self.assertIn("路径预设已载入", window.status_label.text())
        window.close()


class ManifestAndDiffUiTests(GuiFixture):
    def test_manifest_drawer_preview_copy_and_save_three_formats(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        self.assertTrue(window._analysis.manifest_available)
        window._toggle_export_drawer()
        _settle(self.app, 180)
        drawer = window.export_drawer
        expected = window._analysis.sort_result.order
        self.assertTrue(drawer.is_manifest_available())
        self.assertTrue(drawer.copy_manifest_button.isEnabled())
        self.assertTrue(drawer.save_manifest_button.isEnabled())
        self.assertTrue(drawer.diff_button.isEnabled())
        self.assertEqual(drawer.manifest_format(), "newline")
        self.assertEqual(drawer.manifest_view.toPlainText().splitlines(), expected)

        # 换行格式剪贴板复制：不写任何文件。
        QApplication.clipboard().setText("sentinel")
        drawer.copy_manifest_button.click()
        _settle(self.app, 80)
        self.assertEqual(QApplication.clipboard().text(), "\n".join(expected))
        self.assertIn("已复制单机纯 ID 清单（换行", drawer.saved_label.text())
        self.assertIn("没有写入任何文件", window.status_label.text())
        self.assertIn("共 6 个 MOD", window.status_label.text())

        out_dir = self.tmp / "ui_manifest_exports"
        out_dir.mkdir(exist_ok=True)
        # 分号格式：通过真实按钮触发保存，检查文件内容与格式提示。
        drawer.set_manifest_format("semicolon")
        _settle(self.app, 80)
        self.assertEqual(drawer.manifest_view.toPlainText(), ";".join(expected))
        semicolon_path = out_dir / "manifest-semicolon.txt"
        window._ask_save_path = lambda *_args: str(semicolon_path)
        drawer.save_manifest_button.click()
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 100)
        self.assertEqual(semicolon_path.read_text(encoding="utf-8"), ";".join(expected) + "\n")
        self.assertIn("单机纯 ID 清单（分号分隔（;））", drawer.saved_label.text())
        self.assertIn(str(semicolon_path), drawer.saved_label.text())
        self.assertIn("以 ; 连接", drawer.saved_label.text())
        self.assertIn("已显式保存单机纯 ID 清单（分号分隔（;））", window.status_label.text())

        # 逗号格式剪贴板复制。
        drawer.set_manifest_format("comma")
        _settle(self.app, 80)
        self.assertEqual(drawer.manifest_view.toPlainText(), ",".join(expected))
        drawer.copy_manifest_button.click()
        _settle(self.app, 80)
        self.assertEqual(QApplication.clipboard().text(), ",".join(expected))
        self.assertIn("逗号分隔（,）", drawer.saved_label.text())

        # 换行格式显式保存；内容不含 Mods= 前缀，顺序与 SortResult.order 一致。
        drawer.set_manifest_format("newline")
        _settle(self.app, 80)
        newline_path = out_dir / "manifest-newline.txt"
        window._ask_save_path = lambda *_args: str(newline_path)
        drawer.save_manifest_button.click()
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 100)
        newline_text = newline_path.read_text(encoding="utf-8")
        self.assertEqual(newline_text.splitlines(), expected)
        self.assertNotIn("Mods=", newline_text)
        self.assertNotIn("WorkshopItems=", newline_text)
        self.assertIn("每行一个 mod_id", drawer.saved_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_manifest_controls_lock_when_order_becomes_invalid_and_unlock_when_fixed(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        window._toggle_export_drawer()
        _settle(self.app, 150)
        drawer = window.export_drawer
        core = next(mod for mod in window._scan_result.mods if mod.mod_id == "CoreFramework")
        row = window.mod_model.row_of_uid(core.uid)
        window.mod_model.setData(
            window.mod_model.index(row, COL_ENABLED),
            Qt.CheckState.Unchecked,
            Qt.ItemDataRole.CheckStateRole,
        )
        self.wait_analysis(window)
        self.assertFalse(window._analysis.manifest_available)
        self.assertFalse(drawer.is_manifest_available())
        self.assertFalse(drawer.copy_manifest_button.isEnabled())
        self.assertFalse(drawer.save_manifest_button.isEnabled())
        self.assertFalse(drawer.default_backup_button.isEnabled())
        self.assertFalse(drawer.diff_button.isEnabled())
        self.assertIn("单机清单已锁定", drawer.manifest_view.toPlainText())
        self.assertIn("单机清单已锁定", drawer.manifest_hint.text())
        self.assertIn("CoreFramework", drawer.manifest_hint.text())
        QApplication.clipboard().setText("unchanged-sentinel")
        window._copy_manifest("newline")
        self.assertEqual(QApplication.clipboard().text(), "unchanged-sentinel")
        self.assertIn("当前没有可复制的有效单机纯 ID 清单", window.status_label.text())
        # 恢复前置后，清单预览与复制/保存/Diff 控件随分析结果一起恢复。
        row = window.mod_model.row_of_uid(core.uid)
        window.mod_model.setData(
            window.mod_model.index(row, COL_ENABLED),
            Qt.CheckState.Checked,
            Qt.ItemDataRole.CheckStateRole,
        )
        self.wait_analysis(window)
        self.assertTrue(window._analysis.manifest_available)
        self.assertTrue(drawer.is_manifest_available())
        self.assertTrue(drawer.copy_manifest_button.isEnabled())
        self.assertTrue(drawer.save_manifest_button.isEnabled())
        self.assertTrue(drawer.default_backup_button.isEnabled())
        self.assertTrue(drawer.diff_button.isEnabled())
        self.assertEqual(
            drawer.manifest_view.toPlainText().splitlines(),
            window._analysis.sort_result.order,
        )
        window.close()

    def test_default_backup_uses_save_as_and_never_writes_game_path(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        window._toggle_export_drawer()
        _settle(self.app, 150)
        drawer = window.export_drawer
        self.assertTrue(drawer.default_backup_button.isEnabled())
        self.assertEqual(drawer.default_backup_button.text(), "导出 default.txt 备份副本…")
        self.assertIn("不会覆盖游戏目录的原始 default.txt", drawer.default_backup_hint.text())
        out_dir = self.tmp / "default_backup_exports"
        out_dir.mkdir(exist_ok=True)
        target = out_dir / "default-backup.txt"
        ask_calls: list[tuple[str, str, str, str]] = []

        def fake_ask(title: str, default_name: str, file_filter: str, suffix: str) -> str:
            ask_calls.append((title, default_name, file_filter, suffix))
            return str(target)

        window._ask_save_path = fake_ask
        drawer.default_backup_button.click()
        self.assertEqual(len(ask_calls), 1, "必须且只弹一次显式另存为")
        title, default_name, _file_filter, suffix = ask_calls[0]
        self.assertIn("default.txt 备份副本", title)
        self.assertEqual(default_name, "default-backup.txt")
        self.assertEqual(suffix, ".txt")
        default_start = window._default_save_start(default_name)
        self.assertNotIn("Zomboid", default_start)
        self.assertNotEqual(
            Path(default_start).resolve(strict=False),
            (Path.home() / "Zomboid" / "mods" / "default.txt").resolve(strict=False),
        )
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 100)
        expected = render_default_backup(
            window._scan_result.mods, window._analysis.sort_result.order
        )
        self.assertEqual(target.read_text(encoding="utf-8"), expected)
        self.assertTrue(expected.startswith("VERSION = 1,\n\nmods\n{\n"))
        self.assertIn("    mod = CoreFramework,\n", expected)
        self.assertIn("maps\n{\n    map = OverTheRiver,\n}", expected)
        self.assertIn("已保存 default.txt 备份副本", drawer.saved_label.text())
        self.assertIn(str(target), drawer.saved_label.text())
        self.assertIn("未写入或覆盖游戏目录", drawer.saved_label.text())
        self.assertIn("已显式保存default.txt 备份副本", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]

        # 即使用户在另存为里手动选择了游戏原始路径，也拒绝写盘并保持文件不变。
        game_target = self.tmp / "Zomboid" / "mods" / "default.txt"
        window._ask_save_path = lambda *_args: str(game_target)
        drawer.default_backup_button.click()
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 100)
        self.assertFalse(game_target.exists())
        self.assertTrue(window._ui_errors)  # type: ignore[attr-defined]
        self.assertEqual(window._ui_errors[-1][0], "导出未完成")  # type: ignore[attr-defined]
        self.assertIn("不会直接写入或覆盖游戏目录", window._ui_errors[-1][1])  # type: ignore[attr-defined]
        self.assertIn("导出失败：", window.status_label.text())
        window.close()

    def test_default_backup_is_blocked_when_order_invalid(self) -> None:
        window = self.make_window("issues")
        self.scan_window(window)
        window._toggle_export_drawer()
        _settle(self.app, 150)
        drawer = window.export_drawer
        self.assertFalse(drawer.default_backup_button.isEnabled())
        self.assertIn("不会覆盖游戏目录的原始 default.txt", drawer.default_backup_hint.text())
        with patch.object(
            window,
            "_ask_save_path",
            side_effect=AssertionError("blocked default backup must not open save dialog"),
        ):
            window._request_export("default_backup")
        self.assertFalse(window._export_job)
        self.assertTrue(window._ui_errors)  # type: ignore[attr-defined]
        self.assertEqual(window._ui_errors[-1][0], "default.txt 备份副本已锁定")  # type: ignore[attr-defined]
        self.assertIn("尚未写出任何文件", window._ui_errors[-1][1])  # type: ignore[attr-defined]
        self.assertIn("硬约束未满足", window._ui_errors[-1][1])  # type: ignore[attr-defined]
        self.assertIn("default.txt 备份副本暂不可导出", window.status_label.text())
        self.assertIn("硬约束未满足", window.status_label.text())
        window.close()

    def test_compare_reference_ini_runs_in_worker_and_dialog_copies_markdown(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        window._toggle_export_drawer()
        _settle(self.app, 150)
        ref_dir = self.tmp / "ui_diff_reference"
        ref_dir.mkdir(exist_ok=True)
        reference = ref_dir / "server-save.ini"
        reference.write_bytes(
            (
                "\ufeff[Server]\r\n"
                "Mods=CoreFramework;MapExpansion;WeaponPack;MechanicsTweaks;ChineseWeapons;LegacyOld;\r\n"
                "WorkshopItems=9000000001;9000000002;9000000003\r\n"
            ).encode("utf-8")
        )
        before_bytes = reference.read_bytes()
        before_mtime = reference.stat().st_mtime_ns
        with patch(
            "ui.main_window.QFileDialog.getOpenFileName",
            return_value=(str(reference), "参考清单 (*.ini)"),
        ):
            window.export_drawer.diff_button.click()
        self.assertTrue(window._diff_job)
        self.assertTrue(_wait_until(self.app, lambda: not window._diff_job, 12.0))
        _settle(self.app, 180)
        # 参考文件严格只读。
        self.assertEqual(reference.read_bytes(), before_bytes)
        self.assertEqual(reference.stat().st_mtime_ns, before_mtime)
        dialog = window._diff_dialog
        self.assertIsInstance(dialog, DiffDialog)
        self.assertTrue(dialog.isVisible())
        result = dialog.diff
        self.assertEqual(result.added, ["ChineseAlt"])
        self.assertEqual(result.removed, ["LegacyOld"])
        self.assertEqual(
            [change.mod_id for change in result.order_changed],
            ["WeaponPack", "MechanicsTweaks", "MapExpansion"],
        )
        self.assertEqual(result.reference.format, "ini-mods")
        self.assertEqual(dialog.status_title.text(), "发现差异")
        self.assertIn("新增 1 个", dialog.status_summary.text())
        self.assertIn("缺失 / 移除 1 个", dialog.status_summary.text())
        self.assertIn("顺序变化 3 个", dialog.status_summary.text())
        self.assertIn("新增 1 · 缺失/移除 1 · 顺序变化 3", window.status_label.text())
        self.assertIn("只读", window.status_label.text())

        expected_markdown = render_diff_markdown(result)
        QApplication.clipboard().setText("sentinel")
        dialog.copy_button.click()
        _settle(self.app, 80)
        self.assertEqual(QApplication.clipboard().text(), expected_markdown)
        self.assertEqual(dialog.markdown, expected_markdown)
        self.assertIn("## 新增 MOD（当前有、参考没有，1）", expected_markdown)
        self.assertIn("- `ChineseAlt`", expected_markdown)
        self.assertIn("## 缺失 / 移除 MOD（参考有、当前没有，1）", expected_markdown)
        self.assertIn("- `LegacyOld`", expected_markdown)
        self.assertIn("`MapExpansion`：共同项相对位次 参考 #2 → 当前 #4", expected_markdown)
        self.assertEqual(dialog.copy_button.text(), "已复制 Markdown 摘要")
        self.assertIn("已复制清单对比 Markdown 摘要到剪贴板", window.status_label.text())
        dialog.close()
        _settle(self.app, 50)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_compare_reference_is_blocked_while_order_is_invalid(self) -> None:
        window = self.make_window("issues")
        self.scan_window(window)
        window._toggle_export_drawer()
        _settle(self.app, 150)
        self.assertFalse(window.export_drawer.diff_button.isEnabled())
        with patch(
            "ui.main_window.QFileDialog.getOpenFileName",
            side_effect=AssertionError("blocked compare must not open file dialog"),
        ):
            window._on_compare_reference_requested()
        self.assertFalse(window._diff_job)
        self.assertTrue(window._ui_errors)  # type: ignore[attr-defined]
        self.assertEqual(window._ui_errors[-1][0], "暂时无法对比参考清单")  # type: ignore[attr-defined]
        self.assertIn("当前排序或诊断未通过导出校验", window.status_label.text())
        self.assertIn("请先处理", window._ui_errors[-1][1])  # type: ignore[attr-defined]
        window.close()


class OrderSnapshotAndVersionUiTests(GuiFixture):
    def _wait_order_state(self, window: MainWindow) -> None:
        ok = _wait_until(
            self.app,
            lambda: not window._order_job
            and not window._analysis_job
            and not window._scan_job
            and window._analysis is not None,
            20.0,
        )
        self.assertTrue(ok, window.status_label.text())
        _settle(self.app, 160)

    def _make_window_without_cli_version(
        self,
        detected: dict[str, str],
        *,
        target_version: str | None = None,
        explicit_workshop: bool = True,
    ) -> MainWindow:
        base = self.sample / "valid"
        initial = (
            {
                "workshop": str(base / "workshop" / "108600"),
                "local": str(base / "local" / "mods"),
                "log_path": "",
            }
            if explicit_workshop
            else {"log_path": ""}
        )
        if target_version is not None:
            initial["target_version"] = target_version
        with patch("ui.workers.autodetect_game_directories", return_value=detected):
            window = MainWindow(initial_paths=initial, auto_state=False)
            window._ui_errors = []  # type: ignore[attr-defined]
            window._show_error = lambda title, message: window._ui_errors.append((title, message))  # type: ignore[attr-defined]
            window.show()
            self.assertTrue(
                _wait_until(
                    self.app,
                    lambda: window._bootstrap_ready and not window._bootstrap_job,
                    6.0,
                )
            )
        _settle(self.app, 80)
        return window

    def _make_persistent_window(
        self, base: Path, state_path: Path
    ) -> MainWindow:
        window = MainWindow(
            initial_paths={
                "workshop": str(base / "workshop" / "108600"),
                "local": str(base / "local" / "mods"),
                "target_version": "42.13.1",
                "log_path": "",
            },
            auto_state=True,
            state_path=str(state_path),
        )
        window._ui_errors = []  # type: ignore[attr-defined]
        window._show_error = lambda title, message: window._ui_errors.append((title, message))  # type: ignore[attr-defined]
        window.show()
        self.assertTrue(
            _wait_until(
                self.app,
                lambda: window._bootstrap_ready and not window._bootstrap_job,
                6.0,
            )
        )
        _settle(self.app, 80)
        return window

    def _wait_state_idle(
        self, window: MainWindow, state_path: Path | None = None, timeout: float = 20.0
    ) -> None:
        ok = _wait_until(
            self.app,
            lambda: not window._scan_job
            and not window._analysis_job
            and not window._order_job
            and not window._auto_state_job
            and not window._autosave_job
            and window._pending_autosave is None
            and not window._order_debounce_timer.isActive()
            and window._pending_order_uids is None
            and window._analysis is not None
            and (state_path is None or state_path.is_file()),
            timeout,
        )
        self.assertTrue(ok, window.status_label.text())
        _settle(self.app, 160)

    def _wait_autosave(self, window: MainWindow, timeout: float = 10.0) -> None:
        ok = _wait_until(
            self.app,
            lambda: not window._autosave_job
            and window._pending_autosave is None
            and not window._auto_state_job,
            timeout,
        )
        self.assertTrue(ok, window.status_label.text())
        _settle(self.app, 100)

    def test_save_load_order_snapshot_restores_enabled_order_locks_and_ignored(self) -> None:
        window = self.make_window("valid")
        self.assertFalse(window.source_bar.save_order_button.isEnabled())
        self.assertFalse(window.source_bar.load_order_button.isEnabled())
        self.scan_window(window)
        self.assertTrue(window.source_bar.save_order_button.isEnabled())
        self.assertTrue(window.source_bar.load_order_button.isEnabled())
        model = window.mod_model
        by_id = {mod.mod_id: mod for mod in window._scan_result.mods}
        expected_order = [
            "CoreFramework",
            "WeaponPack",
            "MechanicsTweaks",
            "ChineseAlt",
            "MapExpansion",
        ]

        # 先停用 ChineseWeapons，测试启用集合也能被快照恢复。
        weapons = by_id["ChineseWeapons"]
        model.setData(
            model.index(model.row_of_uid(weapons.uid), COL_ENABLED),
            Qt.CheckState.Unchecked,
            Qt.ItemDataRole.CheckStateRole,
        )
        self.wait_analysis(window)
        self.assertFalse(model.is_enabled(weapons.uid))
        # 把 ChineseAlt 拖到 MapExpansion 前：合法的手动顺序。
        cn_uid = by_id["ChineseAlt"].uid
        row = model.row_of_uid(cn_uid)
        mime = model.mimeData([model.index(row, COL_MOD)])
        self.assertIsNotNone(mime)
        self.assertTrue(
            model.dropMimeData(
                mime, Qt.DropAction.MoveAction, 3, 0, QModelIndex()
            )
        )
        self.wait_analysis(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.order, expected_order)
        # 锁定 ChineseAlt 与 MapExpansion；并保留一个诊断忽略 key。
        model.toggle_lock(cn_uid)
        map_uid = by_id["MapExpansion"].uid
        model.toggle_lock(map_uid)
        window._ignored_keys = ["demo-ignored-key"]
        self.assertTrue(model.is_locked(cn_uid))
        self.assertTrue(model.is_locked(map_uid))

        snapshots = self.tmp / "order_snapshots"
        snapshots.mkdir(exist_ok=True)
        snapshot_path = snapshots / "my-order.json"
        window._ask_save_path = lambda *_args: str(snapshot_path)
        window.source_bar.save_order_button.click()
        self.assertTrue(_wait_until(self.app, lambda: not window._export_job, 12.0))
        _settle(self.app, 100)
        saved = json.loads(snapshot_path.read_text(encoding="utf-8"))
        self.assertEqual(
            saved,
            {
                "schema": "pz-mod-state/1",
                "target_version": "42.13.1",
                "enabled_mod_ids": expected_order,
                "disabled_mod_ids": ["ChineseWeapons"],
                "locked_mod_ids": ["ChineseAlt", "MapExpansion"],
                "ignored_keys": ["demo-ignored-key"],
            },
        )
        self.assertIn("状态快照", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]

        # 重新扫描：恢复默认启用集合/自动顺序，并清空锁定与忽略。
        self.scan_window(window)
        self.assertTrue(model.is_enabled(weapons.uid))
        self.assertEqual(
            window._analysis.sort_result.order,
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
                "ChineseWeapons",
            ],
        )
        self.assertEqual(window._locked_uids, [])
        self.assertEqual(window._ignored_keys, [])

        with patch(
            "ui.main_window.QFileDialog.getOpenFileName",
            return_value=(str(snapshot_path), "排序快照 (*.json)"),
        ):
            window.source_bar.load_order_button.click()
        self._wait_order_state(window)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.sort_result.strategy, "manual")
        expected_uids = [by_id[mod_id].uid for mod_id in expected_order]
        self.assertEqual(model.enabled_uids_in_order(), expected_uids)
        self.assertEqual(window._analysis.sort_result.order, expected_order)
        self.assertFalse(model.is_enabled(weapons.uid))
        self.assertEqual(window._locked_uids, [cn_uid, map_uid])
        self.assertTrue(model.is_locked(cn_uid))
        self.assertTrue(model.is_locked(map_uid))
        self.assertFalse(model.is_locked(by_id["CoreFramework"].uid))
        self.assertEqual(window._ignored_keys, ["demo-ignored-key"])
        self.assertEqual(window._analysis.ignored_keys, ["demo-ignored-key"])
        self.assertIn("已载入状态快照：启用 5、禁用 1、锁定 2", window.status_label.text())
        self.assertNotIn("已移除或不可用", window.status_label.text())
        self.assertNotIn("新 MOD", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        self.assertTrue(window.source_bar.save_order_button.isEnabled())
        self.assertTrue(window.source_bar.load_order_button.isEnabled())
        window.close()

    def test_load_order_snapshot_skips_missing_mods_with_gentle_notice(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        snapshots = self.tmp / "order_snapshots"
        snapshots.mkdir(exist_ok=True)
        snapshot_path = snapshots / "with-missing.json"
        snapshot = {
            "schema": "pz-mod-state/1",
            "target_version": "42.13.1",
            # 大小写混合/小写用于验证大小写不敏感匹配；LegacyRemovedMod 不存在。
            "enabled_mod_ids": [
                "coreframework",
                "LegacyRemovedMod",
                "weaponpack",
                "mechanicstweaks",
                "mapexpansion",
                "chinesealt",
                "chineseweapons",
            ],
            "disabled_mod_ids": [],
            "locked_mod_ids": ["weaponpack", "LegacyRemovedMod", "chinesealt"],
            "ignored_keys": [],
        }
        snapshot_path.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        with patch(
            "ui.main_window.QFileDialog.getOpenFileName",
            return_value=(str(snapshot_path), "排序快照 (*.json)"),
        ):
            window.source_bar.load_order_button.click()
        self._wait_order_state(window)
        self.assertTrue(window._analysis.sort_result.ok)
        by_id = {mod.mod_id: mod for mod in window._scan_result.mods}
        by_uid = {mod.uid: mod for mod in window._scan_result.mods}
        self.assertEqual(
            [
                by_uid[uid].mod_id
                for uid in window.mod_model.enabled_uids_in_order()
            ],
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
                "ChineseWeapons",
            ],
        )
        self.assertEqual(
            set(window._locked_uids),
            {by_id["WeaponPack"].uid, by_id["ChineseAlt"].uid},
        )
        self.assertIn("已跳过 1 个已移除或不可用的 MOD：LegacyRemovedMod", window.status_label.text())
        self.assertIn("已载入状态快照：启用 6、禁用 0、锁定 2", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        self.assertEqual(window.status_dot.property("tone"), "info")
        window.close()

    def test_manual_state_load_restores_disabled_order_and_rows(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        expected_enabled = [
            "CoreFramework",
            "WeaponPack",
            "MechanicsTweaks",
            "MapExpansion",
        ]
        # 禁用顺序故意与扫描结果的名称顺序相反：快照应严格恢复该顺序并置于启用区之后。
        snapshot = build_order_snapshot(
            "42.13.1",
            expected_enabled,
            [],
            [],
            disabled_mod_ids=["ChineseWeapons", "ChineseAlt"],
        )
        self.assertTrue(
            window._apply_snapshot_to_current_scan(snapshot, origin="manual")
        )
        self.wait_analysis(window)
        by_id = {mod.mod_id: mod for mod in window._scan_result.mods}
        by_uid = {mod.uid: mod for mod in window._scan_result.mods}
        model = window.mod_model
        self.assertEqual(
            [by_uid[uid].mod_id for uid in model.enabled_uids_in_order()],
            expected_enabled,
        )
        self.assertEqual(
            [by_uid[uid].mod_id for uid in model.disabled_uids_in_order()],
            ["ChineseWeapons", "ChineseAlt"],
        )
        self.assertEqual(
            window._disabled_mod_ids_in_ui_order(),
            ["ChineseWeapons", "ChineseAlt"],
        )
        # 启用区 4 行之后，按快照禁用顺序排两行且保持可勾选状态为未启用。
        self.assertEqual(model.rowCount(), 6)
        self.assertEqual(model.uid_at(4), by_id["ChineseWeapons"].uid)
        self.assertEqual(model.uid_at(5), by_id["ChineseAlt"].uid)
        self.assertFalse(model.is_enabled(by_id["ChineseWeapons"].uid))
        self.assertFalse(model.is_enabled(by_id["ChineseAlt"].uid))
        self.assertIn("已载入状态快照：启用 4、禁用 2、锁定 0", window.status_label.text())
        self.assertNotIn("新 MOD", window.status_label.text())
        self.assertNotIn("已移除或不可用", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_bootstrap_auto_detects_version_but_cli_pin_wins(self) -> None:
        base = self.sample / "valid"
        detected = {
            "workshop": str(base / "workshop" / "108600"),
            "local": str(base / "local" / "mods"),
            "logs": str(base / "local" / "mods"),
            "zomboid_dir": str(base / "local" / "mods"),
            "game_version": "41.78.16",
            "game_version_source": "console.txt 启动日志头部",
            "game_version_path": "C:/fake/Zomboid/console.txt",
        }
        window = self._make_window_without_cli_version(detected)
        self.assertEqual(window.source_bar.target_version(), "41.78.16")
        self.assertIn("自动识别版本 41.78.16", window.source_bar.version_hint.text())
        self.assertIn("console.txt", window.source_bar.version_hint.text())
        self.assertIn("游戏版本已自动探测", window.status_label.text())
        self.assertIn("41.78.16", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

        pinned = self._make_window_without_cli_version(detected, target_version="42.13.1")
        self.assertEqual(pinned.source_bar.target_version(), "42.13.1")
        self.assertIn("保留 --version 指定的目标版本 42.13.1", pinned.status_label.text())
        self.assertNotIn("自动识别版本 41.78.16", pinned.source_bar.version_hint.text())
        self.assertEqual(pinned._ui_errors, [])  # type: ignore[attr-defined]
        pinned.close()

    def test_auto_state_persists_and_incrementally_merges_new_and_removed_mods(self) -> None:
        case_root = self.tmp / "auto_state_case"
        base = case_root / "sample" / "valid"
        shutil.copytree(self.sample / "valid", base)
        state_path = case_root / "state" / "last_state.json"
        window = self._make_persistent_window(base, state_path)
        try:
            window.source_bar.scan_button.click()
            self._wait_state_idle(window, state_path)
            first_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(first_state["schema"], "pz-mod-state/1")
            self.assertEqual(
                first_state["enabled_mod_ids"],
                [
                    "CoreFramework",
                    "WeaponPack",
                    "MechanicsTweaks",
                    "MapExpansion",
                    "ChineseAlt",
                    "ChineseWeapons",
                ],
            )
            self.assertEqual(first_state["disabled_mod_ids"], [])
            self.assertEqual(first_state["locked_mod_ids"], [])
            self.assertEqual(window.source_bar.save_order_button.text(), "保存状态")
            self.assertEqual(window.source_bar.load_order_button.text(), "载入状态")

            model = window.mod_model
            by_id = {mod.mod_id: mod for mod in window._scan_result.mods}
            weapons = by_id["ChineseWeapons"]
            model.setData(
                model.index(model.row_of_uid(weapons.uid), COL_ENABLED),
                Qt.CheckState.Unchecked,
                Qt.ItemDataRole.CheckStateRole,
            )
            self.wait_analysis(window)
            self._wait_autosave(window)
            disabled_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertNotIn("ChineseWeapons", disabled_state["enabled_mod_ids"])
            self.assertEqual(disabled_state["disabled_mod_ids"], ["ChineseWeapons"])

            # 把 ChineseAlt 拖到 MapExpansion 前并锁定；手动忽略 key 一并持久化。
            cn_uid = by_id["ChineseAlt"].uid
            mime = model.mimeData([model.index(model.row_of_uid(cn_uid), COL_MOD)])
            self.assertIsNotNone(mime)
            self.assertTrue(
                model.dropMimeData(
                    mime, Qt.DropAction.MoveAction, 3, 0, QModelIndex()
                )
            )
            self.wait_analysis(window)
            expected_order = [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "ChineseAlt",
                "MapExpansion",
            ]
            self.assertEqual(window._analysis.sort_result.order, expected_order)
            window._ignored_keys = ["auto-ignore-key"]
            model.toggle_lock(cn_uid)
            self._wait_autosave(window)
            locked_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(locked_state["enabled_mod_ids"], expected_order)
            self.assertEqual(locked_state["disabled_mod_ids"], ["ChineseWeapons"])
            self.assertEqual(locked_state["locked_mod_ids"], ["ChineseAlt"])
            self.assertEqual(locked_state["ignored_keys"], ["auto-ignore-key"])

            # 新增一个本地 MOD：重新扫描后旧状态自动套用，新 MOD 默认未启用、旧顺序不变。
            new_root = base / "local" / "mods" / "NewArrival"
            (new_root / "media" / "lua" / "shared").mkdir(parents=True)
            (new_root / "mod.info").write_text(
                # 名称刻意排在旧禁用 MOD 之前，用来证明“新 MOD 追加到底部”不是按名称排序。
                "name=AAA New Arrival\nid=NewArrival\nversion=1.0.3\n", encoding="utf-8"
            )
            (new_root / "media" / "lua" / "shared" / "NewArrival.lua").write_text(
                "-- new arrival\n", encoding="utf-8"
            )
            window.source_bar.scan_button.click()
            self._wait_state_idle(window, state_path)
            self.assertIn("已自动恢复上次状态：启用 5、禁用 2、锁定 1", window.status_label.text())
            self.assertIn("检测到 1 个新 MOD，已保留原有排序与启用状态", window.status_label.text())
            self.assertIn("NewArrival", window.status_label.text())
            self.assertEqual(window._analysis.sort_result.ok, True)
            self.assertEqual(window._analysis.sort_result.order, expected_order)
            by_id = {mod.mod_id: mod for mod in window._scan_result.mods}
            new_uid = by_id["NewArrival"].uid
            self.assertFalse(model.is_enabled(new_uid))
            self.assertFalse(model.is_locked(new_uid))
            self.assertFalse(model.is_enabled(by_id["ChineseWeapons"].uid))
            self.assertEqual(model.enabled_uids_in_order(), [by_id[mid].uid for mid in expected_order])
            self.assertEqual(
                model.disabled_uids_in_order(),
                [by_id["ChineseWeapons"].uid, new_uid],
            )
            self.assertEqual(model.uid_at(model.rowCount() - 1), new_uid)
            self.assertEqual(window._locked_uids, [cn_uid])
            self.assertEqual(window._ignored_keys, ["auto-ignore-key"])
            self.assertEqual(window._analysis.ignored_keys, ["auto-ignore-key"])
            self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
            merged_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(merged_state["enabled_mod_ids"], expected_order)
            self.assertEqual(
                merged_state["disabled_mod_ids"], ["ChineseWeapons", "NewArrival"]
            )
            self.assertEqual(merged_state["locked_mod_ids"], ["ChineseAlt"])
            self.assertEqual(merged_state["ignored_keys"], ["auto-ignore-key"])

            # 删除已禁用的 ChineseWeapons：重新扫描时温和跳过，不破坏排序/锁定。
            weapons_root = Path(weapons.mod_root)
            self.assertTrue(weapons_root.is_dir())
            shutil.rmtree(weapons_root)
            window.source_bar.scan_button.click()
            self._wait_state_idle(window, state_path)
            self.assertIn("已自动恢复上次状态：启用 5、禁用 1、锁定 1", window.status_label.text())
            self.assertIn("已跳过 1 个已移除或不可用的 MOD：ChineseWeapons", window.status_label.text())
            self.assertNotIn("新 MOD", window.status_label.text())
            self.assertEqual(window._analysis.sort_result.ok, True)
            self.assertEqual(window._analysis.sort_result.order, expected_order)
            self.assertEqual(window._locked_uids, [cn_uid])
            self.assertFalse(model.is_enabled(by_id["NewArrival"].uid))
            self.assertEqual(
                model.disabled_uids_in_order(), [by_id["NewArrival"].uid]
            )
            self.assertEqual(
                model.uid_at(model.rowCount() - 1), by_id["NewArrival"].uid
            )
            self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
            removed_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(removed_state["enabled_mod_ids"], expected_order)
            self.assertEqual(removed_state["disabled_mod_ids"], ["NewArrival"])
            self.assertEqual(removed_state["locked_mod_ids"], ["ChineseAlt"])
            self.assertEqual(removed_state["ignored_keys"], ["auto-ignore-key"])
        finally:
            window.close()

        # 正常退出后再开一个窗口：扫描完成自动恢复 last_state.json，状态保持一致。
        reopened = self._make_persistent_window(base, state_path)
        try:
            self.assertTrue(state_path.is_file())
            reopened.source_bar.scan_button.click()
            self._wait_state_idle(reopened, state_path)
            self.assertIn("已自动恢复上次状态：启用 5、禁用 1、锁定 1", reopened.status_label.text())
            self.assertNotIn("新 MOD", reopened.status_label.text())
            self.assertNotIn("已跳过", reopened.status_label.text())
            reopened_by_id = {mod.mod_id: mod for mod in reopened._scan_result.mods}
            self.assertEqual(
                reopened._analysis.sort_result.order,
                expected_order,
            )
            self.assertEqual(
                reopened.mod_model.enabled_uids_in_order(),
                [reopened_by_id[mid].uid for mid in expected_order],
            )
            self.assertFalse(reopened.mod_model.is_enabled(reopened_by_id["NewArrival"].uid))
            self.assertEqual(
                reopened.mod_model.disabled_uids_in_order(),
                [reopened_by_id["NewArrival"].uid],
            )
            self.assertEqual(
                reopened.mod_model.uid_at(reopened.mod_model.rowCount() - 1),
                reopened_by_id["NewArrival"].uid,
            )
            self.assertEqual(reopened._locked_uids, [reopened_by_id["ChineseAlt"].uid])
            self.assertEqual(reopened._ignored_keys, ["auto-ignore-key"])
            self.assertEqual(reopened._analysis.ignored_keys, ["auto-ignore-key"])
            self.assertEqual(reopened._ui_errors, [])  # type: ignore[attr-defined]
        finally:
            reopened.close()

    def test_auto_detect_button_fills_version_and_failure_hint_is_silent(self) -> None:
        base = self.sample / "valid"
        detected_none = {
            "workshop": str(base / "workshop" / "108600"),
            "local": str(base / "local" / "mods"),
            "logs": str(base / "local" / "mods"),
            "zomboid_dir": str(base / "local" / "mods"),
            "game_version": "",
            "game_version_source": "",
            "game_version_path": "",
        }
        window = self._make_window_without_cli_version(detected_none)
        # 未探测到版本：保持默认值，不弹窗；仅在提示与状态栏说明。
        self.assertEqual(window.source_bar.target_version(), "42.13.1")
        self.assertIn("未自动识别版本，请手动确认", window.source_bar.version_hint.text())
        self.assertIn("未自动识别游戏版本，请手动确认目标版本", window.status_label.text())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]

        detected = {
            **detected_none,
            "game_version": "41.78.16",
            "game_version_source": "Zomboid/version.txt",
            "game_version_path": "C:/fake/Zomboid/version.txt",
            "workshop_source": "drive_fallback",
            "workshop_detail": "盘符兜底：D:\\SteamLibrary\\steamapps\\workshop\\content\\108600",
        }
        with patch("ui.main_window.autodetect_game_directories", return_value=detected):
            window.source_bar.auto_detect_button.click()
            self.assertTrue(_wait_until(self.app, lambda: not window._detect_job, 10.0))
            _settle(self.app, 100)
        self.assertEqual(window.source_bar.target_version(), "41.78.16")
        self.assertIn("自动识别版本 41.78.16", window.source_bar.version_hint.text())
        self.assertIn("已自动识别游戏版本 41.78.16", window.status_label.text())
        self.assertIn("自动探测完成", window.status_label.text())
        self.assertIn("工坊来源：drive_fallback", window.status_label.text())
        self.assertIn("drive_fallback", window.source_bar.source_hint.text())
        self.assertIn("D:\\SteamLibrary", window.source_bar.source_hint.toolTip())
        self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        window.close()

    def test_workshop_source_persists_across_bootstrap_and_scan(self) -> None:
        base = self.sample / "valid"
        detail = (
            "注册表 Steam 根目录 C:\\Program Files (x86)\\Steam 的 "
            "libraryfolders.vdf（C:\\Program Files (x86)\\Steam\\steamapps\\libraryfolders.vdf）"
            " → D:\\SteamLibrary\\steamapps\\workshop\\content\\108600"
        )
        detected = {
            "workshop": str(base / "workshop" / "108600"),
            "workshop_source": "libraryfolders.vdf",
            "workshop_detail": detail,
            "local": str(base / "local" / "mods"),
            "logs": str(base / "local" / "mods"),
            "zomboid_dir": str(base / "local" / "mods"),
            "game_version": "",
            "game_version_source": "",
            "game_version_path": "",
        }
        window = self._make_window_without_cli_version(
            detected, explicit_workshop=False
        )
        try:
            self.assertEqual(window._workshop_source, "libraryfolders.vdf")
            self.assertIn("工坊来源：libraryfolders.vdf", window.status_label.text())
            self.assertIn("libraryfolders.vdf", window.source_bar.source_hint.text())
            self.assertIn(detail, window.source_bar.source_hint.toolTip())
            window.source_bar.scan_button.click()
            ok = _wait_until(
                self.app,
                lambda: not window._scan_job
                and not window._analysis_job
                and window._analysis is not None,
                20.0,
            )
            self.assertTrue(ok, window.status_label.text())
            _settle(self.app, 140)
            # 扫描完成后的状态与悬停诊断仍保留来源，不会因刷新状态而丢失。
            self.assertIn("扫描完成", window.status_label.text())
            self.assertIn("工坊来源：libraryfolders.vdf", window.status_label.text())
            self.assertIn(detail, window.status_label.toolTip())
            self.assertEqual(window._ui_errors, [])  # type: ignore[attr-defined]
        finally:
            window.close()


class UiPerformanceAndObservabilityTests(GuiFixture):
    def test_tone_dedupe_skips_restyle_but_updates_text(self) -> None:
        window = self.make_window("valid")
        before = window._status_tone_polish_count
        window._set_status("状态文字一", "busy")
        after_busy = window._status_tone_polish_count
        self.assertEqual(after_busy, before + 1)
        self.assertEqual(window.status_dot.property("tone"), "busy")
        window._set_status("状态文字二", "busy")
        self.assertEqual(window._status_tone_polish_count, after_busy)
        self.assertEqual(window.status_label.text(), "状态文字二")
        window._set_status("状态文字三", "error")
        self.assertEqual(window._status_tone_polish_count, after_busy + 1)
        self.assertEqual(window.status_dot.property("tone"), "error")
        self.assertEqual(window.status_label.text(), "状态文字三")
        window.close()

    def test_view_data_versions_skip_unchanged_and_refresh_on_change(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        conflict_version = window.conflict_view.data_version
        self.assertGreaterEqual(conflict_version, 1)
        # 切到冲突页再切回：数据未变化，不重建卡片。
        window.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(window.conflict_view.data_version, conflict_version)
        window.tabs.setCurrentIndex(0)
        window.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(window.conflict_view.data_version, conflict_version)
        self.assertEqual(
            window.conflict_view.visible_count(),
            len(window._analysis.check_result.active_issues),
        )
        # 相同内容的新对象也不重建；内容变化才递增版本。
        window.conflict_view.set_result(window._analysis.check_result)
        self.assertEqual(window.conflict_view.data_version, conflict_version)
        window.conflict_view.set_result(
            CheckResult(
                issues=[
                    ConflictIssue(
                        code=ISSUE_INCOMPATIBLE,
                        severity="ERROR",
                        title="测试诊断",
                        message="数据版本变化时应重建",
                        group_key="test:version-change",
                    )
                ]
            )
        )
        self.assertEqual(window.conflict_view.data_version, conflict_version + 1)
        window.conflict_view.set_result(window._analysis.check_result)
        self.assertEqual(window.conflict_view.data_version, conflict_version + 2)

        log_issue = LogIssue(
            source_file="console.txt",
            line_no=12,
            severity="ERROR",
            category="Lua",
            message="attempted index nil",
            related_mod_ids=["CoreFramework"],
        )
        log_result = LogParseResult(issues=[log_issue], scanned_files=["console.txt"])
        log_view = LogView()
        log_view.set_result(log_result)
        log_version = log_view.data_version
        self.assertEqual(log_version, 1)
        log_view.set_result(log_result)
        self.assertEqual(log_view.data_version, log_version)
        changed_result = LogParseResult(
            issues=[
                LogIssue(
                    source_file="console.txt",
                    line_no=12,
                    severity="ERROR",
                    category="Lua",
                    message="attempted index nil (changed)",
                    related_mod_ids=["CoreFramework"],
                )
            ],
            scanned_files=["console.txt"],
        )
        log_view.set_result(changed_result)
        self.assertEqual(log_view.data_version, log_version + 1)
        # 主窗口日志 Tab 复用同样的数据版本：相同结果切 Tab 不重建。
        window._log_result = changed_result
        window.log_view.set_result(changed_result)
        before_tab = window.log_view.data_version
        window.tabs.setCurrentIndex(2)
        self.app.processEvents()
        window.tabs.setCurrentIndex(0)
        window.tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertEqual(window.log_view.data_version, before_tab)
        log_view.clear_result()
        self.assertEqual(log_view.data_version, log_version + 2)
        log_view.clear_result()
        self.assertEqual(log_view.data_version, log_version + 2)
        log_view.close()
        window.close()

    def test_uniform_row_heights_and_delegate_paint_caches(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        view = window.table
        self.assertTrue(view.uniformRowHeights())
        header = view.verticalHeader()
        self.assertEqual(header.sectionResizeMode(0), QHeaderView.ResizeMode.Fixed)
        self.assertEqual(header.defaultSectionSize(), 64)
        heights = [view.rowHeight(row) for row in range(view.model().rowCount())]
        self.assertTrue(heights)
        self.assertEqual(len(set(heights)), 1)

        option = QStyleOptionViewItem()
        option.font = QFont("Microsoft YaHei UI", 10)
        first = ModTableDelegate._base_font(option, 10.0, QFont.Weight.DemiBold)
        second = ModTableDelegate._base_font(option, 10.0, QFont.Weight.DemiBold)
        other = ModTableDelegate._base_font(option, 8.4, QFont.Weight.Normal)
        self.assertIs(first, second)
        self.assertIsNot(first, other)
        window.close()

    def test_order_change_debounces_and_reuses_overlap_cache(self) -> None:
        window = self.make_window("valid")
        self.scan_window(window)
        self.assertEqual(window._order_debounce_ms, 150)
        # 初始 scan_task 已用默认启用集填充重叠索引缓存。
        self.assertEqual(len(window._overlap_cache), 1)
        initial_keys = set(window._overlap_cache)
        initial_analysis = window._analysis
        model = window.mod_model
        by_id = {mod.mod_id: mod for mod in window._scan_result.mods}
        calls: list[list[str]] = []
        original_start = window._start_analysis

        def counted_start(**kwargs):
            calls.append(list(kwargs.get("base_order_uids", [])))
            return original_start(**kwargs)

        window._start_analysis = counted_start  # type: ignore[method-assign]
        # 第一次拖动：ChineseAlt 移到 MapExpansion 前（合法手动顺序）。
        cn_uid = by_id["ChineseAlt"].uid
        mime = model.mimeData([model.index(model.row_of_uid(cn_uid), COL_MOD)])
        self.assertIsNotNone(mime)
        self.assertTrue(
            model.dropMimeData(mime, Qt.DropAction.MoveAction, 3, 0, QModelIndex())
        )
        self.assertTrue(window._order_debounce_timer.isActive())
        self.assertEqual(window._analysis_job, "")
        self.assertEqual(window._pending_order_uids, model.enabled_uids_in_order())
        # 第二次拖动（仍在防抖窗口内）：ChineseAlt 移到末尾；只保留最新行序。
        mime2 = model.mimeData([model.index(model.row_of_uid(cn_uid), COL_MOD)])
        self.assertIsNotNone(mime2)
        self.assertTrue(
            model.dropMimeData(mime2, Qt.DropAction.MoveAction, 6, 0, QModelIndex())
        )
        expected_order = model.enabled_uids_in_order()
        self.assertEqual(
            expected_order,
            [
                by_id["CoreFramework"].uid,
                by_id["WeaponPack"].uid,
                by_id["MechanicsTweaks"].uid,
                by_id["MapExpansion"].uid,
                by_id["ChineseWeapons"].uid,
                by_id["ChineseAlt"].uid,
            ],
        )
        self.assertEqual(calls, [])
        self.assertTrue(window._order_debounce_timer.isActive())
        self.assertEqual(window._pending_order_uids, expected_order)
        # 150ms 后仅提交一次 manual reanalysis；同 enabled_uids 复用重叠索引缓存。
        with patch(
            "core.checker._build_overlap_indexes", wraps=_build_overlap_indexes
        ) as builder:
            ok = _wait_until(
                self.app,
                lambda: not window._order_debounce_timer.isActive()
                and not window._analysis_job
                and window._pending_order_uids is None
                and window._analysis is not initial_analysis,
                20.0,
            )
            self.assertTrue(ok, window.status_label.text())
            _settle(self.app, 120)
            self.assertEqual(builder.call_count, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], expected_order)
        self.assertIsNotNone(window._analysis)
        self.assertTrue(window._analysis.sort_result.ok)
        self.assertEqual(window._analysis.order_uids, expected_order)
        self.assertEqual(set(window._overlap_cache), initial_keys)
        window.close()


class RulesDialogTests(GuiFixture):
    def test_edit_priorities_and_overrides_apply_in_memory_and_validate(self) -> None:
        dialog = RulesDialog(self.rules)
        self.assertEqual(dialog._priority_spins["framework"].value(), 10)
        self.assertEqual(json.loads(dialog._editor_by_name["force_after"].toPlainText()), {})
        dialog._priority_spins["framework"].setValue(7)
        dialog._editor_by_name["force_after"].setPlainText(json.dumps({"ContentA": ["MechB"]}, ensure_ascii=False))
        dialog._editor_by_name["force_layer"].setPlainText(json.dumps({"ContentA": "patches_and_translations"}))
        dialog._apply()
        self.assertIsNotNone(dialog.rules_result)
        result = dialog.rules_result
        self.assertEqual(result.layer("framework").priority, 7)
        self.assertEqual(result.manual_overrides.force_after, {"ContentA": ["MechB"]})
        self.assertEqual(result.manual_overrides.force_layer, {"ContentA": "patches_and_translations"})
        # 原 RulesConfig 不被就地修改（内存编辑也是 copy-on-apply）。
        self.assertEqual(self.rules.layer("framework").priority, 10)
        self.assertTrue(self.rules.manual_overrides.is_empty())
        dialog.close()

        invalid = RulesDialog(self.rules)
        invalid._editor_by_name["force_layer"].setPlainText('{"ContentA": "not_a_layer"}')
        invalid._apply()
        self.assertIsNone(invalid.rules_result)
        self.assertTrue(invalid.error_label.isVisibleTo(invalid))
        self.assertIn("未定义的层", invalid.error_label.text())
        invalid._editor_by_name["force_layer"].setPlainText("{not json")
        invalid._apply()
        self.assertIsNone(invalid.rules_result)
        self.assertIn("不是有效 JSON", invalid.error_label.text())
        invalid.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
