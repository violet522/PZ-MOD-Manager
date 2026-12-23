"""统一状态快照（pz-mod-state/1）的保存、增量合并与自动持久化测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import ExportError
from core.order_snapshot import (
    AUTO_STATE_FILENAME,
    LEGACY_ORDER_SNAPSHOT_SCHEMA,
    STATE_SNAPSHOT_SCHEMA,
    OrderSnapshotError,
    apply_order_snapshot,
    build_order_snapshot,
    default_state_path,
    export_order_snapshot_file,
    load_order_snapshot_file,
    order_snapshot_from_dict,
    render_order_snapshot,
)
from tests.test_core import FixtureBase, _fake_mod
from ui.workers import (
    ExportRequest,
    analysis_core,
    default_enabled_uids,
    export_task,
    load_auto_state_task,
    load_order_snapshot_task,
    save_auto_state_task,
)


class OrderSnapshotCoreTests(FixtureBase):
    def test_snapshot_schema_roundtrip_and_validation(self) -> None:
        snapshot = build_order_snapshot(
            "42.13.1",
            ["CoreFramework", "WeaponPack", "MechanicsTweaks"],
            ["WeaponPack"],
            ["group-b", "group-a", "group-b"],
            disabled_mod_ids=["LegacyDisabled", "WeaponPack"],
        )
        self.assertEqual(snapshot.schema, STATE_SNAPSHOT_SCHEMA)
        self.assertEqual(
            snapshot.to_dict(),
            {
                "schema": "pz-mod-state/1",
                "target_version": "42.13.1",
                "enabled_mod_ids": ["CoreFramework", "WeaponPack", "MechanicsTweaks"],
                "disabled_mod_ids": ["LegacyDisabled", "WeaponPack"],
                "locked_mod_ids": ["WeaponPack"],
                "ignored_keys": ["group-b", "group-a"],
            },
        )
        payload = json.loads(render_order_snapshot(snapshot))
        self.assertEqual(order_snapshot_from_dict(payload), snapshot)
        out_dir = self.root / "order_snapshot_exports"
        out_dir.mkdir(exist_ok=True)
        target = out_dir / "pz-mod-state.json"
        self.assertEqual(export_order_snapshot_file(target, snapshot), str(target))
        self.assertEqual(load_order_snapshot_file(target), snapshot)
        self.assertEqual(target.read_text(encoding="utf-8"), render_order_snapshot(snapshot))

        good = snapshot.to_dict()
        bad_cases = [
            ({**good, "schema": "pz-mod-order/2"}, "schema"),
            ({**good, "target_version": "not-a-version"}, "版本"),
            ({**good, "enabled_mod_ids": "CoreFramework"}, "enabled_mod_ids"),
            ({**good, "enabled_mod_ids": [1]}, "enabled_mod_ids"),
            ({**good, "enabled_mod_ids": [""]}, "enabled_mod_ids"),
            ({**good, "disabled_mod_ids": "LegacyDisabled"}, "disabled_mod_ids"),
            ({**good, "disabled_mod_ids": [42]}, "disabled_mod_ids"),
            ({key: value for key, value in good.items() if key != "locked_mod_ids"}, "locked_mod_ids"),
            ({**good, "locked_mod_ids": "WeaponPack"}, "locked_mod_ids"),
            ({**good, "ignored_keys": "group-a"}, "ignored_keys"),
            ({**good, "ignored_keys": [42]}, "ignored_keys"),
        ]
        for bad, expected in bad_cases:
            with self.subTest(expected=expected, bad=bad):
                with self.assertRaisesRegex(OrderSnapshotError, expected):
                    order_snapshot_from_dict(bad)
        with self.assertRaises(OrderSnapshotError):
            order_snapshot_from_dict([])
        bad_json = out_dir / "bad.json"
        bad_json.write_text("{bad json", encoding="utf-8")
        with self.assertRaisesRegex(OrderSnapshotError, "JSON"):
            load_order_snapshot_file(bad_json)
        with self.assertRaisesRegex(OrderSnapshotError, "无法读取"):
            load_order_snapshot_file(out_dir / "missing.json")
        # 缺省的 disabled / ignored 兼容为空列表。
        no_disabled = {key: value for key, value in good.items() if key != "disabled_mod_ids"}
        self.assertEqual(order_snapshot_from_dict(no_disabled).disabled_mod_ids, [])
        no_ignored = {key: value for key, value in good.items() if key != "ignored_keys"}
        self.assertEqual(order_snapshot_from_dict(no_ignored).ignored_keys, [])
        # 只接受字符串 ID；target_version 经 normalize_version_text() 规范化。
        normalized = order_snapshot_from_dict({**good, "target_version": "b42.13"})
        self.assertEqual(normalized.target_version, "42.13")

    def test_legacy_order_snapshot_is_still_readable(self) -> None:
        legacy = {
            "schema": LEGACY_ORDER_SNAPSHOT_SCHEMA,
            "target_version": "42.13.1",
            "enabled_mod_ids": ["CoreFramework", "WeaponPack"],
            "locked_mod_ids": ["WeaponPack"],
            "ignored_keys": ["legacy-key"],
        }
        snapshot = order_snapshot_from_dict(legacy)
        self.assertTrue(snapshot.is_legacy)
        self.assertEqual(snapshot.disabled_mod_ids, [])
        self.assertEqual(snapshot.enabled_mod_ids, ["CoreFramework", "WeaponPack"])
        self.assertEqual(snapshot.locked_mod_ids, ["WeaponPack"])
        self.assertEqual(snapshot.ignored_keys, ["legacy-key"])
        with tempfile.TemporaryDirectory(prefix="pzmm_legacy_snapshot_") as temp:
            path = Path(temp) / "old-order.json"
            path.write_text(json.dumps(legacy), encoding="utf-8")
            self.assertEqual(load_order_snapshot_file(path), snapshot)

    def test_apply_snapshot_is_incremental_for_new_removed_and_disabled(self) -> None:
        scan = self.scan("valid", "42.13.1")
        new_mod = _fake_mod("NewArrival", "New Arrival", folder="NewArrival")
        snapshot = build_order_snapshot(
            "42.13.1",
            [
                "coreframework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
            ],
            ["chinesealt"],
            ["preserve-me"],
            disabled_mod_ids=["chineseweapons", "RetiredMod"],
        )
        current_mods = [*scan.mods, new_mod]
        by_uid = {mod.uid: mod for mod in current_mods}
        plan = apply_order_snapshot(snapshot, current_mods, "42.13.1")
        self.assertEqual(
            [by_uid[uid].mod_id for uid in plan.enabled_uids],
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
            ],
        )
        self.assertEqual(plan.removed_mod_ids, ["RetiredMod"])
        self.assertEqual(plan.missing_mod_ids, ["RetiredMod"])
        self.assertEqual(plan.new_mod_ids, ["NewArrival"])
        self.assertEqual(plan.ignored_keys, ["preserve-me"])
        self.assertEqual(
            [by_uid[uid].mod_id for uid in plan.locked_uids],
            ["ChineseAlt"],
        )
        # 禁用集合：快照中显式 disabled 的 ChineseWeapons + 新发现默认未启用的 NewArrival。
        self.assertEqual(
            [by_uid[uid].mod_id for uid in plan.disabled_uids],
            ["ChineseWeapons", "NewArrival"],
        )
        self.assertEqual(plan.order_uids, plan.enabled_uids)
        self.assertEqual(plan.warnings, [])
        # 新 MOD 不会清空/重排既有启用顺序；manual 校验在既有顺序上通过。
        result = analysis_core(
            current_mods,
            self.rules,
            plan.enabled_uids,
            plan.ignored_keys,
            mode="manual",
            base_order_uids=plan.order_uids,
            locked_uids=plan.locked_uids,
        )
        self.assertTrue(result.sort_result.ok)
        self.assertEqual(result.sort_result.strategy, "manual")
        self.assertEqual(
            result.sort_result.order,
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
            ],
        )

        # 旧版 pz-mod-order/1 没有 disabled 列表：未出现的现有 MOD 都作为新 MOD 默认未启用。
        legacy = order_snapshot_from_dict(
            {
                "schema": LEGACY_ORDER_SNAPSHOT_SCHEMA,
                "target_version": "42.13.1",
                "enabled_mod_ids": ["CoreFramework", "WeaponPack"],
                "locked_mod_ids": ["WeaponPack"],
            }
        )
        legacy_plan = apply_order_snapshot(legacy, scan.mods, "42.13.1")
        self.assertEqual(
            [by_uid[uid].mod_id for uid in legacy_plan.enabled_uids],
            ["CoreFramework", "WeaponPack"],
        )
        self.assertEqual(
            set(legacy_plan.new_mod_ids),
            {"MechanicsTweaks", "MapExpansion", "ChineseAlt", "ChineseWeapons"},
        )
        self.assertEqual(legacy_plan.removed_mod_ids, [])
        self.assertEqual(
            {by_uid[uid].mod_id for uid in legacy_plan.disabled_uids},
            {"MechanicsTweaks", "MapExpansion", "ChineseAlt", "ChineseWeapons"},
        )

    def test_apply_snapshot_matches_case_insensitively_and_validates_manual(self) -> None:
        scan = self.scan("valid", "42.13.1")
        snapshot = build_order_snapshot(
            "42.13.1",
            [
                "coreframework",
                "LegacyRemovedMod",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
                "ChineseWeapons",
            ],
            ["WeaponPack", "LegacyRemovedMod", "chinesealt"],
            ["demo-ignored-key"],
        )
        plan = apply_order_snapshot(snapshot, scan.mods, "42.13.1")
        self.assertEqual(plan.removed_mod_ids, ["LegacyRemovedMod"])
        self.assertEqual(plan.missing_mod_ids, ["LegacyRemovedMod"])
        self.assertEqual(plan.new_mod_ids, [])
        self.assertEqual(plan.disabled_uids, [])
        self.assertEqual(plan.warnings, [])
        by_uid = {mod.uid: mod for mod in scan.mods}
        self.assertEqual(
            [by_uid[uid].mod_id for uid in plan.enabled_uids],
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
            [by_uid[uid].mod_id for uid in plan.locked_uids],
            ["WeaponPack", "ChineseAlt"],
        )
        self.assertEqual(plan.order_uids, plan.enabled_uids)
        self.assertEqual(plan.ignored_keys, ["demo-ignored-key"])
        result = analysis_core(
            scan.mods,
            self.rules,
            plan.enabled_uids,
            plan.ignored_keys,
            mode="manual",
            base_order_uids=plan.order_uids,
            locked_uids=plan.locked_uids,
        )
        self.assertTrue(result.sort_result.ok)
        self.assertEqual(result.sort_result.strategy, "manual")
        self.assertEqual(
            result.sort_result.order,
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
                "ChineseWeapons",
            ],
        )
        self.assertEqual(result.ignored_keys, ["demo-ignored-key"])

    def test_snapshot_duplicate_ids_map_by_occurrence_and_invalid_locks_warn(self) -> None:
        scan = self.scan("issues", "42.13.1")
        twin_ids = [mod.mod_id for mod in scan.mods if mod.mod_id.casefold() == "twinmod"]
        self.assertEqual(len(twin_ids), 2)
        snapshot = build_order_snapshot(
            "42.13.1",
            ["TwinMod", "twinmod"],
            ["TwinMod", "TwinMod"],
            [],
        )
        plan = apply_order_snapshot(snapshot, scan.mods, "42.13.1")
        self.assertEqual(plan.removed_mod_ids, [])
        self.assertEqual(len(plan.enabled_uids), 2)
        self.assertEqual(len(set(plan.enabled_uids)), 2)
        self.assertEqual(len(plan.locked_uids), 2)
        self.assertEqual(set(plan.locked_uids), set(plan.enabled_uids))
        # 其余当前 MOD 不在快照里：全部作为新 MOD 默认未启用。
        self.assertGreater(len(plan.new_mod_ids), 0)
        self.assertEqual(
            set(plan.disabled_uids) & set(plan.enabled_uids),
            set(),
        )

        # 锁定项不在快照启用列表、且目标版本不同：分别给出温和警告。
        valid_scan = self.scan("valid", "42.13.1")
        mismatch = build_order_snapshot(
            "41.78.16", ["CoreFramework"], ["ChineseAlt"], []
        )
        mismatch_plan = apply_order_snapshot(mismatch, valid_scan.mods, "42.13.1")
        valid_by_uid = {mod.uid: mod for mod in valid_scan.mods}
        self.assertEqual(
            [valid_by_uid[uid].mod_id for uid in mismatch_plan.enabled_uids],
            ["CoreFramework"],
        )
        self.assertEqual(mismatch_plan.locked_uids, [])
        self.assertEqual(
            set(mismatch_plan.new_mod_ids),
            {"WeaponPack", "MechanicsTweaks", "MapExpansion", "ChineseAlt", "ChineseWeapons"},
        )
        warnings = "\n".join(mismatch_plan.warnings)
        self.assertIn("41.78.16", warnings)
        self.assertIn("42.13.1", warnings)
        self.assertIn("ChineseAlt", warnings)
        self.assertIn("未更改当前目标版本", warnings)
        # 启用/禁用列表都为空：所有当前 MOD 作为新 MOD 默认未启用。
        empty_plan = apply_order_snapshot(
            build_order_snapshot("42.13.1", [], [], []), valid_scan.mods, "42.13.1"
        )
        self.assertEqual(empty_plan.enabled_uids, [])
        self.assertEqual(empty_plan.locked_uids, [])
        self.assertEqual(empty_plan.removed_mod_ids, [])
        self.assertEqual(len(empty_plan.new_mod_ids), len(valid_scan.mods))
        self.assertEqual(len(empty_plan.disabled_uids), len(valid_scan.mods))

    def test_snapshot_worker_export_load_and_path_guards(self) -> None:
        scan = self.scan("valid", "42.13.1")
        enabled = default_enabled_uids(scan.mods)
        baseline = analysis_core(scan.mods, self.rules, enabled)
        snapshot = build_order_snapshot(
            "42.13.1",
            baseline.sort_result.order,
            ["ChineseAlt"],
            ["g1"],
            disabled_mod_ids=[],
        )
        out_dir = self.root / "order_snapshot_exports"
        out_dir.mkdir(exist_ok=True)
        target = out_dir / "worker-state.json"
        request = ExportRequest(
            kind="order_snapshot",
            destination=str(target),
            mods=scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            order_snapshot=snapshot.to_dict(),
        )
        outcome = export_task(request)(lambda _m, _f: None, lambda: False)
        self.assertEqual(outcome.kind, "order_snapshot")
        self.assertEqual(Path(outcome.path), target)
        self.assertEqual(target.read_text(encoding="utf-8"), render_order_snapshot(snapshot))
        loaded = load_order_snapshot_task(str(target))(
            lambda _m, _f: None, lambda: False
        )
        self.assertEqual(loaded, snapshot)
        # 只读保护沿用导出层：MOD 根目录内与 .ini 不得写入。
        with self.assertRaises(ExportError):
            export_order_snapshot_file(
                self.sample
                / "valid"
                / "local"
                / "mods"
                / "MechanicsTweaks"
                / "pz-mod-state.json",
                snapshot,
                [str(self.sample / "valid" / "local" / "mods")],
            )
        with self.assertRaises(ExportError):
            export_order_snapshot_file(self.root / "order.ini", snapshot)
        with self.assertRaises(ExportError):
            export_task(
                ExportRequest(
                    kind="order_snapshot",
                    destination=str(
                        self.sample
                        / "valid"
                        / "local"
                        / "mods"
                        / "MechanicsTweaks"
                        / "pz-mod-state.json"
                    ),
                    mods=scan.mods,
                    rules=self.rules,
                    target_version="42.13.1",
                    local_path=str(self.sample / "valid" / "local" / "mods"),
                    order_snapshot=snapshot.to_dict(),
                )
            )(lambda _m, _f: None, lambda: False)

    def test_auto_state_tasks_missing_is_none_and_roundtrip(self) -> None:
        snapshot = build_order_snapshot(
            "42.13.1", ["CoreFramework"], [], [], disabled_mod_ids=["WeaponPack"]
        )
        with tempfile.TemporaryDirectory(prefix="pzmm_auto_state_") as temp:
            state = Path(temp) / AUTO_STATE_FILENAME
            loaded = load_auto_state_task(str(state))(
                lambda _m, _f: None, lambda: False
            )
            self.assertIsNone(loaded)
            saved = save_auto_state_task(str(state), snapshot.to_dict())(
                lambda _m, _f: None, lambda: False
            )
            self.assertEqual(saved, snapshot)
            self.assertEqual(state.read_text(encoding="utf-8"), render_order_snapshot(snapshot))
            loaded = load_auto_state_task(str(state))(
                lambda _m, _f: None, lambda: False
            )
            self.assertEqual(loaded, snapshot)
            progress: list[tuple[str, float]] = []
            load_auto_state_task(str(state))(
                lambda message, fraction: progress.append((message, fraction)),
                lambda: False,
            )
            self.assertEqual(progress[-1][1], 1.0)

    def test_default_state_path_and_export_ini_guard(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_state_path_") as temp:
            base = Path(temp)
            exe = base / "bundle" / "PZModManager.exe"
            self.assertEqual(
                default_state_path(frozen=True, executable=exe),
                base / "bundle" / AUTO_STATE_FILENAME,
            )
            self.assertEqual(
                default_state_path(frozen=False, app_root=base),
                base / AUTO_STATE_FILENAME,
            )
            snapshot = build_order_snapshot("42.13.1", ["A"], ["A"], [])
            allowed = base / "snapshots" / "my-state.json"
            export_order_snapshot_file(allowed, snapshot)
            self.assertTrue(allowed.is_file())
            with self.assertRaises(ExportError):
                export_order_snapshot_file(base / "snapshots" / "my-state.ini", snapshot)
            self.assertFalse((base / "snapshots" / "my-state.ini").exists())
            # 默认源码/打包路径的文件名必须都是 last_state.json（不写游戏目录）。
            self.assertEqual(default_state_path().name, AUTO_STATE_FILENAME)


if __name__ == "__main__":
    unittest.main(verbosity=2)
