"""排序快照（pz-mod-order/1）的保存、映射与恢复测试。"""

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
    ORDER_SNAPSHOT_SCHEMA,
    OrderSnapshotError,
    apply_order_snapshot,
    build_order_snapshot,
    export_order_snapshot_file,
    load_order_snapshot_file,
    order_snapshot_from_dict,
    render_order_snapshot,
)
from tests.test_core import FixtureBase
from ui.workers import (
    ExportRequest,
    analysis_core,
    default_enabled_uids,
    export_task,
    load_order_snapshot_task,
)


class OrderSnapshotCoreTests(FixtureBase):
    def test_snapshot_schema_roundtrip_and_validation(self) -> None:
        snapshot = build_order_snapshot(
            "42.13.1",
            ["CoreFramework", "WeaponPack", "MechanicsTweaks"],
            ["WeaponPack"],
            ["group-b", "group-a", "group-b"],
        )
        self.assertEqual(snapshot.schema, ORDER_SNAPSHOT_SCHEMA)
        self.assertEqual(
            snapshot.to_dict(),
            {
                "schema": "pz-mod-order/1",
                "target_version": "42.13.1",
                "enabled_mod_ids": ["CoreFramework", "WeaponPack", "MechanicsTweaks"],
                "locked_mod_ids": ["WeaponPack"],
                "ignored_keys": ["group-b", "group-a"],
            },
        )
        payload = json.loads(render_order_snapshot(snapshot))
        self.assertEqual(order_snapshot_from_dict(payload), snapshot)
        out_dir = self.root / "order_snapshot_exports"
        out_dir.mkdir(exist_ok=True)
        target = out_dir / "pz-mod-order.json"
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
        # 缺省的 ignored_keys 兼容为空列表。
        no_ignored = {key: value for key, value in good.items() if key != "ignored_keys"}
        self.assertEqual(order_snapshot_from_dict(no_ignored).ignored_keys, [])
        # 只接受字符串 ID；target_version 经 normalize_version_text() 规范化。
        normalized = order_snapshot_from_dict({**good, "target_version": "b42.13"})
        self.assertEqual(normalized.target_version, "42.13")

    def test_apply_snapshot_matches_case_insensitively_skips_missing_and_validates_manual(self) -> None:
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
        self.assertEqual(plan.missing_mod_ids, ["LegacyRemovedMod"])
        self.assertEqual(plan.warnings, [])
        # 快照中出现但当前未安装的 ID 被跳过；其余按原顺序继续匹配。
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
        # 恢复后走后台手动校验：硬约束通过，顺序不变。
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
        self.assertEqual(plan.missing_mod_ids, [])
        self.assertEqual(len(plan.enabled_uids), 2)
        self.assertEqual(len(set(plan.enabled_uids)), 2)
        self.assertEqual(len(plan.locked_uids), 2)
        self.assertEqual(set(plan.locked_uids), set(plan.enabled_uids))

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
        warnings = "\n".join(mismatch_plan.warnings)
        self.assertIn("41.78.16", warnings)
        self.assertIn("42.13.1", warnings)
        self.assertIn("ChineseAlt", warnings)
        self.assertIn("未更改当前目标版本", warnings)
        # 启用列表为空也能生成合法计划（全部停用）。
        empty_plan = apply_order_snapshot(
            build_order_snapshot("42.13.1", [], [], []), scan.mods, "42.13.1"
        )
        self.assertEqual(empty_plan.enabled_uids, [])
        self.assertEqual(empty_plan.locked_uids, [])
        self.assertEqual(empty_plan.missing_mod_ids, [])

    def test_snapshot_worker_export_load_and_path_guards(self) -> None:
        scan = self.scan("valid", "42.13.1")
        enabled = default_enabled_uids(scan.mods)
        baseline = analysis_core(scan.mods, self.rules, enabled)
        snapshot = build_order_snapshot(
            "42.13.1", baseline.sort_result.order, ["ChineseAlt"], ["g1"]
        )
        out_dir = self.root / "order_snapshot_exports"
        out_dir.mkdir(exist_ok=True)
        target = out_dir / "worker-order.json"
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
                / "pz-mod-order.json",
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
                        / "pz-mod-order.json"
                    ),
                    mods=scan.mods,
                    rules=self.rules,
                    target_version="42.13.1",
                    local_path=str(self.sample / "valid" / "local" / "mods"),
                    order_snapshot=snapshot.to_dict(),
                )
            )(lambda _m, _f: None, lambda: False)

    def test_snapshot_export_rejects_ini_and_allows_custom_json_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_snapshot_guard_") as temp:
            temp_path = Path(temp)
            snapshot = build_order_snapshot("42.13.1", ["A"], ["A"], [])
            allowed = temp_path / "snapshots" / "my-order.json"
            export_order_snapshot_file(allowed, snapshot)
            self.assertTrue(allowed.is_file())
            with self.assertRaises(ExportError):
                export_order_snapshot_file(temp_path / "snapshots" / "my-order.ini", snapshot)
            self.assertFalse((temp_path / "snapshots" / "my-order.ini").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
