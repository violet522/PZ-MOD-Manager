"""核心测试：规则、扫描、B42、硬约束、冲突、日志、导出与只读保护。"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.checker import _build_overlap_indexes, check_mods
from core.exporter import (
    build_report_data,
    collect_protected_roots,
    ensure_safe_destination,
    export_json_report,
    export_markdown_report,
    export_preset_file,
    export_rules_file,
    export_server_config,
    load_preset_file,
    render_markdown_report,
    render_server_config,
    order_export_blockers,
    server_export_blockers,
    server_export_ready,
)
from core.log_parser import (
    ModResolver,
    discover_log_files,
    format_log_summary,
    parse_console_text,
    parse_logs_from_path,
)
from core.models import (
    ISSUE_CYCLE,
    ISSUE_DISABLED_REQUIRE,
    ISSUE_DUPLICATE_ID,
    ISSUE_FILE_OVERWRITE,
    ISSUE_INCOMPATIBLE,
    ISSUE_INVALID_OVERRIDE_LAYER,
    ISSUE_MAP_OVERLAP,
    ISSUE_MISSING_ORDER_TARGET,
    ISSUE_MISSING_OVERRIDE_TARGET,
    ISSUE_MISSING_REQUIRE,
    ISSUE_SKIPPED_OPTIONAL_RULE,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    ConflictIssue,
    ExportBlockedError,
    ExportError,
    ManualOverrides,
    ModInfo,
    RulesConfig,
    load_rules,
    parse_rules,
)
from core.scanner import (
    autodetect_game_directories,
    is_conflict_candidate,
    normalize_version_text,
    parse_mod_info_text,
    scan_mods,
)
from core.sorter import classify_mod, sort_mods, validate_manual_order
from tests.generate_mock_mods import generate_mock_data
from ui.workers import ExportRequest, analysis_core, default_enabled_uids, export_task


def _fake_mod(
    mod_id: str,
    name: str,
    *,
    require: tuple[str, ...] = (),
    after: tuple[str, ...] = (),
    before: tuple[str, ...] = (),
    incompatible: tuple[str, ...] = (),
    folder: str | None = None,
) -> ModInfo:
    return ModInfo(
        mod_id=mod_id,
        name=name,
        require=list(require),
        load_mod_after=list(after),
        load_mod_before=list(before),
        incompatible=list(incompatible),
        folder_name=folder or mod_id,
        mod_root=f"C:/PZMM_FakeMods/{folder or mod_id}",
        content_root=f"C:/PZMM_FakeMods/{folder or mod_id}",
        source="local",
    )


class FixtureBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="pzmm_core_")
        cls.root = Path(cls._tmp.name)
        cls.sample = cls.root / "sample"
        generate_mock_data(cls.sample)
        cls.rules = load_rules(PROJECT_ROOT / "rules.json")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def scan(self, scenario: str, version: str):
        base = self.sample / scenario
        return scan_mods(
            str(base / "workshop" / "108600"),
            str(base / "local" / "mods"),
            self.rules,
            version,
        )

    @staticmethod
    def by_id(mods, mod_id: str) -> ModInfo:
        return next(mod for mod in mods if mod.mod_id == mod_id)


class RulesAndParsingTests(FixtureBase):
    def test_provided_rules_are_preserved(self) -> None:
        packaged = PROJECT_ROOT / "rules.json"
        desktop = Path(r"C:\Users\sdalh\Desktop\rules.json")
        if desktop.exists():
            self.assertEqual(
                hashlib.sha256(packaged.read_bytes()).hexdigest(),
                hashlib.sha256(desktop.read_bytes()).hexdigest(),
            )
        self.assertEqual(self.rules.version, "1.0")
        self.assertEqual(
            [(layer.id, layer.priority) for layer in self.rules.layers],
            [
                ("framework", 10),
                ("compatibility_tools", 20),
                ("mechanics", 30),
                ("content", 40),
                ("maps", 50),
                ("patches_and_translations", 60),
            ],
        )
        self.assertEqual(self.rules.default_layer_id, "content")
        self.assertEqual(len(self.rules.console_error_patterns), 4)
        self.assertTrue(self.rules.manual_overrides.is_empty())
        self.assertIn(
            "media/lua/shared/translate/",
            self.rules.conflict_detection.ignore_path_substrings,
        )
        self.assertIn("media/lua/shared/translate/cn/", self.rules.layer("patches_and_translations").file_patterns)

    def test_parse_rules_normalizes_overrides_and_rejects_bad_regex(self) -> None:
        raw = self.rules.to_dict()
        raw["manual_overrides"] = {
            "force_layer": {"ContentA": "patches_and_translations"},
            "force_after": {"ContentA": "MechB"},
            "force_before": [["PatchC", "Core"]],
        }
        parsed = parse_rules(raw)
        self.assertEqual(parsed.manual_overrides.force_layer, {"ContentA": "patches_and_translations"})
        self.assertEqual(parsed.manual_overrides.force_after, {"ContentA": ["MechB"]})
        self.assertEqual(parsed.manual_overrides.force_before, {"PatchC": ["Core"]})
        bad = copy.deepcopy(raw)
        bad["console_error_patterns"][0]["regex"] = "("
        with self.assertRaisesRegex(Exception, "日志正则无效"):
            parse_rules(bad)
        bad_layer = copy.deepcopy(raw)
        bad_layer["manual_overrides"]["force_layer"] = {"ContentA": "missing_layer"}
        with self.assertRaisesRegex(Exception, "未定义的层"):
            parse_rules(bad_layer)

    def test_mod_info_parser_supports_bom_repeated_keys_and_continuations(self) -> None:
        text = (
            "\ufeffname = Demo Mod\n"
            "id = DemoId\n"
            "description = line one\n"
            "    continued line\n"
            "require = \\Core, ModB\n"
            "require = ModC, modb\n"
            "loadModAfter = ModB; ModC\n"
            "loadModBefore = ModD\n"
            "incompatible = Rival\n"
            "authors = Alice, Bob\n"
            "version = 2.1\n"
        )
        parsed = parse_mod_info_text(text)
        self.assertEqual(parsed["id"], "DemoId")
        self.assertEqual(parsed["name"], "Demo Mod")
        self.assertIn("continued line", parsed["description"])
        self.assertEqual(parsed["require"], ["Core", "ModB", "ModC"])
        self.assertEqual(parsed["loadModAfter"], ["ModB", "ModC"])
        self.assertEqual(parsed["loadModBefore"], ["ModD"])
        self.assertEqual(parsed["incompatible"], ["Rival"])
        self.assertEqual(parsed["authors"], ["Alice", "Bob"])

    def test_optional_ordering_rules_aliases_and_roundtrip(self) -> None:
        raw = self.rules.to_dict()
        raw["optional_after"] = {"MainWeapon": ["OptionalAddon"]}
        raw["manual_overrides"] = {
            "force_layer": {},
            "force_after": {},
            "force_before": {},
            "after_if_present": {"Owner": ["Target"]},
            "before_if_present": [["BeforeOwner", "BeforeTarget"]],
        }
        raw["optional_constraints"] = [
            {
                "mod_id": "OwnerC",
                "after_if_present": ["TargetC"],
                "before": ["TargetD"],
            },
            {"before": {"OwnerE": ["TargetE"]}},
            {"owner": "OwnerF", "target": "TargetF", "relation": "before"},
        ]
        parsed = parse_rules(raw)
        self.assertEqual(
            parsed.optional_after,
            {
                "MainWeapon": ["OptionalAddon"],
                "Owner": ["Target"],
                "OwnerC": ["TargetC"],
            },
        )
        self.assertEqual(
            parsed.optional_before,
            {
                "BeforeOwner": ["BeforeTarget"],
                "OwnerC": ["TargetD"],
                "OwnerE": ["TargetE"],
                "OwnerF": ["TargetF"],
            },
        )
        # 旧的 force_after/force_before 保持原字段；可选别名不写回 manual_overrides。
        self.assertEqual(parsed.manual_overrides.force_after, {})
        self.assertEqual(parsed.manual_overrides.force_before, {})
        reparsed = parse_rules(parsed.to_dict())
        self.assertEqual(reparsed.optional_after, parsed.optional_after)
        self.assertEqual(reparsed.optional_before, parsed.optional_before)

        bundle = self.rules.to_dict()
        bundle["optional"] = {
            "after_if_present": {"Alpha": ["Beta"]},
            "before_if_present": {"Gamma": ["Delta"]},
        }
        bundle_parsed = parse_rules(bundle)
        self.assertEqual(bundle_parsed.optional_after, {"Alpha": ["Beta"]})
        self.assertEqual(bundle_parsed.optional_before, {"Gamma": ["Delta"]})

        bad = copy.deepcopy(raw)
        bad["optional_constraints"] = [{"mod_id": "OwnerG", "after": [123]}]
        with self.assertRaises(Exception):
            parse_rules(bad)
        bad_relation = copy.deepcopy(raw)
        bad_relation["optional_constraints"] = [
            {"owner": "OwnerH", "target": "TargetH", "relation": "during"}
        ]
        with self.assertRaises(Exception):
            parse_rules(bad_relation)

    def test_version_normalization_and_rejection(self) -> None:
        self.assertEqual(normalize_version_text(" v42.13.1 "), "42.13.1")
        self.assertEqual(normalize_version_text("b41.78.16"), "41.78.16")
        with self.assertRaises(ValueError):
            normalize_version_text("42.x")
        with self.assertRaises(ValueError):
            normalize_version_text("")


class ValidScenarioTests(FixtureBase):
    def test_scan_inventory_classification_and_auto_order(self) -> None:
        scan = self.scan("valid", "42.13.1")
        self.assertEqual(scan.warnings, [])
        self.assertEqual(len(scan.mods), 6)
        mods = {mod.mod_id: mod for mod in scan.mods}
        self.assertEqual(mods["CoreFramework"].source, "workshop")
        self.assertEqual(mods["CoreFramework"].workshop_id, "9000000001")
        self.assertEqual(mods["MechanicsTweaks"].source, "local")
        self.assertEqual(mods["MechanicsTweaks"].workshop_id, "")
        self.assertEqual(len(mods["CoreFramework"].files), 2)
        self.assertEqual(mods["CoreFramework"].ignored_file_count, 3)
        self.assertEqual(classify_mod(mods["CoreFramework"], self.rules)[0], "framework")
        self.assertEqual(classify_mod(mods["WeaponPack"], self.rules)[0], "content")
        self.assertEqual(classify_mod(mods["MechanicsTweaks"], self.rules)[0], "mechanics")
        self.assertEqual(classify_mod(mods["MapExpansion"], self.rules)[0], "maps")
        # 即使名称里有 Combat，纯翻译仍归入最终覆盖层。
        self.assertEqual(
            classify_mod(mods["ChineseAlt"], self.rules)[0], "patches_and_translations"
        )
        self.assertEqual(classify_mod(mods["ChineseWeapons"], self.rules)[0], "patches_and_translations")
        self.assertEqual(mods["ChineseAlt"].files, [])
        self.assertEqual(mods["ChineseWeapons"].files, [])
        self.assertTrue(
            any("translate/" in path for path in mods["ChineseAlt"].all_paths)
        )

        enabled = default_enabled_uids(scan.mods)
        self.assertEqual(len(enabled), 6)
        result = sort_mods(scan.mods, self.rules, enabled)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(
            result.order,
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
                "ChineseWeapons",
            ],
        )
        # loadModBefore 让 content(priority 40) 排在 mechanics(priority 30) 之前：硬约束优先于权重。
        self.assertLess(result.order.index("WeaponPack"), result.order.index("MechanicsTweaks"))
        check = check_mods(scan.mods, self.rules, enabled, order_ids=result.order)
        self.assertEqual(check.issues, [])
        self.assertEqual(render_server_config(scan.mods, result.order), (
            "Mods=CoreFramework;WeaponPack;MechanicsTweaks;MapExpansion;ChineseAlt;ChineseWeapons\n"
            "WorkshopItems=9000000001;9000000002;9000000003\n"
        ))
        analysis = analysis_core(scan.mods, self.rules, enabled)
        self.assertTrue(analysis.config_available)
        self.assertEqual(analysis.check_result.issues, [])

    def test_translation_paths_are_excluded_from_file_conflicts(self) -> None:
        scan = self.scan("valid", "42.13.1")
        by_id = {mod.mod_id: mod for mod in scan.mods}
        raw_translation_path = "media/lua/shared/translate/CN/IG_UI_CN.txt"
        # 原始文件确实存在于多个模组，但经过规则筛选后不应出现在待检清单或冲突中。
        for mod_id in ("MechanicsTweaks", "ChineseAlt", "ChineseWeapons"):
            self.assertIn(raw_translation_path, by_id[mod_id].all_paths)
            self.assertNotIn(raw_translation_path, [item.rel_path for item in by_id[mod_id].files])
        self.assertFalse(is_conflict_candidate(raw_translation_path, self.rules))
        self.assertFalse(is_conflict_candidate("Media/Lua/Shared/Translate/EN/UI_EN.txt", self.rules))
        self.assertFalse(is_conflict_candidate("media/lua/shared/translate/ch/Map.txt", self.rules))
        self.assertFalse(is_conflict_candidate("media/lua/server/items/Readme.MD", self.rules))
        self.assertFalse(is_conflict_candidate("media/lua/server/items/Icon.PNG", self.rules))
        self.assertTrue(is_conflict_candidate("media/lua/server/items/distributions.lua", self.rules))
        enabled = default_enabled_uids(scan.mods)
        check = check_mods(scan.mods, self.rules, enabled)
        self.assertFalse(any("translate" in path.casefold() for issue in check.issues for path in issue.paths))
        self.assertFalse(any(issue.code == ISSUE_FILE_OVERWRITE for issue in check.issues))

    def test_disabling_hard_dependency_blocks_and_is_reported(self) -> None:
        scan = self.scan("valid", "42.13.1")
        enabled = [uid for mod in scan.mods if mod.mod_id != "CoreFramework" for uid in [mod.uid]]
        result = sort_mods(scan.mods, self.rules, enabled)
        self.assertFalse(result.ok)
        joined = "\n".join(result.messages)
        self.assertIn("CoreFramework", joined)
        self.assertIn("已安装但未启用", joined)
        check = check_mods(scan.mods, self.rules, enabled, order_ids=result.order)
        codes = {issue.code for issue in check.issues}
        self.assertIn(ISSUE_DISABLED_REQUIRE, codes)
        self.assertIn(ISSUE_SKIPPED_OPTIONAL_RULE, codes)
        self.assertNotIn(ISSUE_MISSING_ORDER_TARGET, codes)
        self.assertTrue(result.skipped_optional_rules)
        self.assertTrue(
            all(
                issue.severity == SEVERITY_INFO
                for issue in check.issues
                if issue.code == ISSUE_SKIPPED_OPTIONAL_RULE
            )
        )
        self.assertTrue(any("已安装但未启用" in issue.message for issue in check.issues))
        analysis = analysis_core(scan.mods, self.rules, enabled)
        self.assertFalse(analysis.config_available)
        self.assertEqual(analysis.config_text, "")

    def test_hard_require_still_errors_while_missing_order_target_is_optional_info(self) -> None:
        scan = self.scan("valid", "42.13.1")
        mods = []
        for mod in scan.mods:
            if mod.mod_id == "WeaponPack":
                mods.append(replace(mod, require=["MissingReq"], load_mod_after=["MissingAfter"]))
            else:
                mods.append(mod)
        enabled = default_enabled_uids(mods)
        result = sort_mods(mods, self.rules, enabled)
        self.assertFalse(result.ok)
        joined = "\n".join(result.messages)
        self.assertIn("MissingReq 不存在", joined)
        self.assertNotIn("MissingAfter", joined)
        self.assertTrue(
            any(
                "MissingAfter" in message and "可选约束已跳过" in message
                for message in result.skipped_optional_rules
            )
        )
        check = check_mods(mods, self.rules, enabled)
        missing_require = [issue for issue in check.issues if issue.code == ISSUE_MISSING_REQUIRE]
        skipped_order = [
            issue for issue in check.issues if issue.code == ISSUE_SKIPPED_OPTIONAL_RULE
        ]
        self.assertEqual(len(missing_require), 1)
        self.assertEqual(len(skipped_order), 1)
        self.assertIn("MissingReq", missing_require[0].message)
        self.assertIn("MissingAfter", skipped_order[0].message)
        self.assertEqual(missing_require[0].severity, SEVERITY_ERROR)
        self.assertEqual(skipped_order[0].severity, SEVERITY_INFO)
        self.assertFalse(any(issue.code == ISSUE_MISSING_ORDER_TARGET for issue in check.issues))
        self.assertEqual(check.error_count, 1)


class ManualOverrideAndSortingTests(FixtureBase):
    def setUp(self) -> None:
        self.mods = [
            _fake_mod("Core", "Core Framework"),
            _fake_mod("ContentA", "Weapon Pack", require=("Core",)),
            _fake_mod("MechB", "Combat Mechanics", require=("Core",)),
            _fake_mod("PatchC", "Compat Patch", require=("Core",)),
        ]
        self.enabled = [mod.uid for mod in self.mods]

    def rules_with(self, **overrides) -> RulesConfig:
        rules = self.rules.clone()
        rules.manual_overrides = ManualOverrides(**overrides)
        return rules

    def test_layer_priority_and_deterministic_tie_break(self) -> None:
        result = sort_mods(self.mods, self.rules, self.enabled)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(result.order, ["Core", "MechB", "ContentA", "PatchC"])
        self.assertEqual(result.layer_by_mod["Core"], "framework")
        self.assertEqual(result.layer_by_mod["ContentA"], "content")
        self.assertEqual(result.layer_by_mod["MechB"], "mechanics")
        self.assertEqual(result.layer_by_mod["PatchC"], "patches_and_translations")

    def test_force_after_overrides_layers(self) -> None:
        rules = self.rules_with(force_after={"ContentA": ["MechB"]})
        result = sort_mods(self.mods, rules, self.enabled)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(result.order, ["Core", "MechB", "ContentA", "PatchC"])
        # 反向覆盖：force_before 把一个补丁层模组推到框架之前，仍优先于 priority。
        independent_mods = [replace(mod, require=[]) for mod in self.mods]
        rules2 = self.rules_with(force_before={"PatchC": ["Core"]})
        result2 = sort_mods(independent_mods, rules2, self.enabled)
        self.assertTrue(result2.ok, result2.messages)
        self.assertLess(result2.order.index("PatchC"), result2.order.index("Core"))
        # 其余节点仍按层权重排，说明只改变了被覆盖那一对约束。
        self.assertEqual(result2.order[:2], ["MechB", "ContentA"])

    def test_force_layer_changes_weight_but_not_hard_constraints(self) -> None:
        rules = self.rules_with(force_layer={"ContentA": "patches_and_translations"})
        result = sort_mods(self.mods, rules, self.enabled)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(result.layer_by_mod["ContentA"], "patches_and_translations")
        self.assertEqual(result.priority_by_mod["ContentA"], 60)
        self.assertEqual(result.order[0], "Core")
        # 强制层只改变权重，不能让 ContentA 越过其必需前置 Core。
        self.assertGreater(result.order.index("ContentA"), result.order.index("Core"))

    def test_manual_ordering_overrides_can_create_cycles(self) -> None:
        rules = self.rules_with(force_after={"Core": ["ContentA"]})
        result = sort_mods(self.mods, rules, self.enabled)
        self.assertFalse(result.ok)
        self.assertTrue(any(set(cycle) == {"Core", "ContentA"} for cycle in result.cycles), result.cycles)
        check = check_mods(self.mods, rules, self.enabled)
        cycle_issues = [issue for issue in check.issues if issue.code == ISSUE_CYCLE]
        self.assertEqual(len(cycle_issues), 1)
        self.assertEqual(cycle_issues[0].severity, SEVERITY_ERROR)
        self.assertEqual(set(cycle_issues[0].mod_ids), {"Core", "ContentA"})

    def test_optional_manual_order_skips_while_invalid_force_layer_blocks(self) -> None:
        missing_after = self.rules_with(force_after={"ContentA": ["Ghost"]})
        res = sort_mods(self.mods, missing_after, self.enabled)
        self.assertTrue(res.ok, res.messages)
        self.assertEqual(res.messages, [])
        self.assertTrue(
            any("Ghost" in message and "可选约束已跳过" in message for message in res.skipped_optional_rules)
        )
        check = check_mods(self.mods, missing_after, self.enabled)
        self.assertEqual(check.error_count, 0)
        self.assertFalse(any(issue.code == ISSUE_MISSING_OVERRIDE_TARGET for issue in check.issues))
        self.assertEqual(
            len([i for i in check.issues if i.code == ISSUE_SKIPPED_OPTIONAL_RULE]), 1
        )

        unknown_layer = self.rules_with(force_layer={"ContentA": "no_such_layer"})
        res2 = sort_mods(self.mods, unknown_layer, self.enabled)
        self.assertFalse(res2.ok)
        self.assertTrue(any("未定义的层" in message for message in res2.messages))
        check2 = check_mods(self.mods, unknown_layer, self.enabled)
        self.assertTrue(any(issue.code == ISSUE_INVALID_OVERRIDE_LAYER for issue in check2.issues))

        # 顺序覆盖指向一个已安装但未启用的模组：跳过记 INFO，不阻断。
        disabled_enabled = [mod.uid for mod in self.mods if mod.mod_id != "MechB"]
        res3 = sort_mods(self.mods, self.rules_with(force_after={"ContentA": ["MechB"]}), disabled_enabled)
        self.assertTrue(res3.ok, res3.messages)
        self.assertTrue(
            any("MechB 已安装但未启用" in message for message in res3.skipped_optional_rules)
        )
        check3 = check_mods(
            self.mods, self.rules_with(force_after={"ContentA": ["MechB"]}), disabled_enabled
        )
        self.assertEqual(check3.error_count, 0)
        self.assertEqual(
            len([i for i in check3.issues if i.code == ISSUE_SKIPPED_OPTIONAL_RULE]), 1
        )

    def test_locking_pins_exact_position_and_reports_unsatisfiable_pin(self) -> None:
        mods = [
            _fake_mod("A", "Weapon Alpha"),
            _fake_mod("B", "Map Bravo"),
            _fake_mod("C", "Weapon Charlie"),
            _fake_mod("D", "Weapon Delta"),
        ]
        enabled = [mod.uid for mod in mods]
        base = enabled  # A, B, C, D
        b_uid = mods[1].uid
        auto = sort_mods(mods, self.rules, enabled)
        self.assertEqual(auto.order, ["A", "C", "D", "B"])
        pinned = sort_mods(mods, self.rules, enabled, base_order_uids=base, locked_uids=[b_uid])
        self.assertTrue(pinned.ok, pinned.messages)
        self.assertEqual(pinned.order, ["A", "B", "C", "D"])
        self.assertEqual(pinned.locked_ids, ["B"])
        # 另一个锁定位置也保持。
        d_uid = mods[3].uid
        pinned2 = sort_mods(mods, self.rules, enabled, base_order_uids=base, locked_uids=[b_uid, d_uid])
        self.assertTrue(pinned2.ok, pinned2.messages)
        self.assertEqual(pinned2.order, ["A", "B", "C", "D"])

        dependent = [
            _fake_mod("X", "Weapon X", require=("Z",)),
            _fake_mod("Z", "Map Z"),
            _fake_mod("Y", "Weapon Y"),
        ]
        dep_enabled = [mod.uid for mod in dependent]
        # 将依赖别人的 X 锁在第一位，不可满足。
        blocked = sort_mods(
            dependent,
            self.rules,
            dep_enabled,
            base_order_uids=dep_enabled,
            locked_uids=[dependent[0].uid],
        )
        self.assertFalse(blocked.ok)
        self.assertTrue(any("无法固定" in message for message in blocked.messages))
        self.assertEqual(blocked.order, ["X", "Z", "Y"])
        # 同样的基础顺序，没有锁时硬约束可满足。
        unlocked = sort_mods(dependent, self.rules, dep_enabled, base_order_uids=dep_enabled)
        self.assertTrue(unlocked.ok, unlocked.messages)
        self.assertEqual(unlocked.order, ["Y", "Z", "X"])
        self.assertEqual(unlocked.cycles, [])

    def test_locking_does_not_override_hard_constraints(self) -> None:
        # X 必须排在 Z 后；基础顺序 [X,Z] 且锁 Z=第 2 位，可行：Z 被迫先于锁定位置？Z 的锁定位置是 2，
        # 第 1 位是未锁的 X，但 X 仍依赖 Z，故不可行；错误必须显式报告，不能悄悄满足层权重。
        dependent = [
            _fake_mod("X", "Weapon X", require=("Z",)),
            _fake_mod("Z", "Map Z"),
        ]
        enabled = [mod.uid for mod in dependent]
        result = sort_mods(
            dependent, self.rules, enabled, base_order_uids=enabled, locked_uids=[dependent[1].uid]
        )
        self.assertFalse(result.ok)
        self.assertTrue(any("无法" in message for message in result.messages))
        self.assertEqual(result.order, ["X", "Z"])

    def test_locked_sort_failures_name_blocked_mod_dependency_and_unlock_targets(self) -> None:
        # 情况 1：被锁定的 X 本身还有未放置的直接前置 Z。
        dependent = [
            _fake_mod("X", "Weapon X", require=("Z",)),
            _fake_mod("Z", "Map Z"),
            _fake_mod("Y", "Weapon Y"),
        ]
        enabled = [mod.uid for mod in dependent]
        fixed_first = sort_mods(
            dependent,
            self.rules,
            enabled,
            base_order_uids=enabled,
            locked_uids=[dependent[0].uid],
        )
        self.assertFalse(fixed_first.ok)
        message = fixed_first.messages[-1]
        self.assertIn("无法固定锁定模组 X 在第 1 位", message)
        self.assertIn("未满足的前置依赖", message)
        self.assertIn("Z（require，尚未放置）", message)
        self.assertIn("可考虑解锁 X", message)

        # 情况 2：当前第一位没有可放置项，因为唯一可用的 Z 被锁定在第二位，而 X 仍在等 Z。
        pair = [
            _fake_mod("X", "Weapon X", require=("Z",)),
            _fake_mod("Z", "Map Z"),
        ]
        pair_enabled = [mod.uid for mod in pair]
        late_pin = sort_mods(
            pair,
            self.rules,
            pair_enabled,
            base_order_uids=pair_enabled,
            locked_uids=[pair[1].uid],
        )
        self.assertFalse(late_pin.ok)
        message = late_pin.messages[-1]
        self.assertIn("无法继续在第 1 位放置模组", message)
        self.assertIn("Z 锁定于第 2 位", message)
        self.assertIn("X（require，尚未放置）仍需先等待它", message)
        self.assertIn("可考虑解锁 Z", message)
        self.assertIn("前移", message)

        # 情况 3：在 L 的锁定位置前，必须补完的未锁前置 A 需要 B，而 B 又被锁在 L 之后。
        chain = [
            _fake_mod("X", "Weapon X"),
            _fake_mod("L", "Map L", require=("A",)),
            _fake_mod("B", "Combat B", before=("A",)),
            _fake_mod("A", "Weapon A", require=("B",)),
        ]
        chain_enabled = [mod.uid for mod in chain]
        blocked_chain = sort_mods(
            chain,
            self.rules,
            chain_enabled,
            base_order_uids=chain_enabled,
            locked_uids=[chain[1].uid, chain[2].uid],
        )
        self.assertFalse(blocked_chain.ok)
        message = blocked_chain.messages[-1]
        self.assertIn("锁定模组 L", message)
        self.assertIn("未满足的直接前置为 A（require，尚未放置）", message)
        self.assertIn("阻塞链涉及的锁定模组为 B", message)
        self.assertIn("可考虑解锁", message)
        self.assertIn("B、L", message)
        self.assertIn("调整其锁定位置", message)

    def test_manual_order_validation(self) -> None:
        auto = sort_mods(self.mods, self.rules, self.enabled)
        self.assertTrue(auto.ok)
        id_to_uid = {mod.mod_id: mod.uid for mod in self.mods}
        auto_uids = [id_to_uid[mod_id] for mod_id in auto.order]
        good = validate_manual_order(self.mods, self.rules, self.enabled, auto_uids)
        self.assertTrue(good.ok, good.messages)
        self.assertEqual(good.strategy, "manual")
        # MechB 在必需前置 Core 之前。
        bad_uids = [id_to_uid[name] for name in ("MechB", "Core", "ContentA", "PatchC")]
        bad = validate_manual_order(self.mods, self.rules, self.enabled, bad_uids)
        self.assertFalse(bad.ok)
        self.assertTrue(any("手动顺序违反硬约束" in message and "Core" in message for message in bad.messages))
        self.assertIn("ContentA", bad.order)
        rules = self.rules_with(force_before={"PatchC": ["Core"]})
        valid = validate_manual_order(self.mods, rules, self.enabled, auto_uids)
        self.assertFalse(valid.ok)
        self.assertTrue(any("PatchC 必须先于 Core" in message for message in valid.messages))
        missing = validate_manual_order(self.mods, self.rules, self.enabled, auto_uids[:-1])
        self.assertFalse(missing.ok)


class OptionalConstraintSemanticsTests(FixtureBase):
    def test_optional_order_missing_or_disabled_party_is_info_not_error(self) -> None:
        main = _fake_mod("MainWeapon", "Weapon Main")
        main.load_mod_after = ["OptionalAddon"]
        optional = _fake_mod("OptionalAddon", "Over the River Map Addon")

        # 仅安装主 MOD，可选联动 MOD 不存在：排序通过、无 ERROR、导出可用。
        result = sort_mods([main], self.rules, [main.uid])
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(result.order, ["MainWeapon"])
        self.assertEqual(len(result.skipped_optional_rules), 1)
        self.assertIn("loadModAfter", result.skipped_optional_rules[0])
        self.assertIn("OptionalAddon 未安装", result.skipped_optional_rules[0])
        self.assertIn("可选约束已跳过", result.skipped_optional_rules[0])
        check = check_mods([main], self.rules, [main.uid], order_ids=result.order)
        self.assertEqual(check.error_count, 0)
        self.assertEqual(check.warning_count, 0)
        skipped_issues = [
            issue for issue in check.issues if issue.code == ISSUE_SKIPPED_OPTIONAL_RULE
        ]
        self.assertEqual(len(skipped_issues), 1)
        self.assertEqual(skipped_issues[0].severity, SEVERITY_INFO)
        self.assertEqual(check.skipped_optional_count, 1)
        self.assertEqual(check.skipped_optional_rules, result.skipped_optional_rules)
        analysis = analysis_core([main], self.rules, [main.uid])
        self.assertTrue(analysis.sort_result.ok)
        self.assertTrue(analysis.config_available)
        self.assertTrue(analysis.manifest_available)
        self.assertIn("MainWeapon", analysis.manifest_texts.get("newline", ""))
        self.assertEqual(
            order_export_blockers(analysis.sort_result, analysis.check_result), []
        )

        # 可选 MOD 已安装但未启用：同样只记 INFO。
        result_disabled = sort_mods([main, optional], self.rules, [main.uid])
        self.assertTrue(result_disabled.ok, result_disabled.messages)
        self.assertEqual(result_disabled.order, ["MainWeapon"])
        self.assertEqual(len(result_disabled.skipped_optional_rules), 1)
        self.assertIn(
            "OptionalAddon 已安装但未启用", result_disabled.skipped_optional_rules[0]
        )
        check_disabled = check_mods([main, optional], self.rules, [main.uid])
        self.assertEqual(check_disabled.error_count, 0)
        self.assertEqual(check_disabled.skipped_optional_count, 1)
        self.assertEqual(
            len([i for i in check_disabled.issues if i.code == ISSUE_SKIPPED_OPTIONAL_RULE]), 1
        )

        # 声明方（主 MOD）未启用时，其可选约束也跳过；只保留可选 MOD。
        result_owner_off = sort_mods([main, optional], self.rules, [optional.uid])
        self.assertTrue(result_owner_off.ok, result_owner_off.messages)
        self.assertEqual(result_owner_off.order, ["OptionalAddon"])
        self.assertTrue(
            any(
                "MainWeapon 已安装但未启用" in msg
                for msg in result_owner_off.skipped_optional_rules
            )
        )
        check_owner_off = check_mods([main, optional], self.rules, [optional.uid])
        self.assertEqual(check_owner_off.error_count, 0)
        self.assertTrue(
            all(
                issue.severity == SEVERITY_INFO
                for issue in check_owner_off.issues
                if issue.code == ISSUE_SKIPPED_OPTIONAL_RULE
            )
        )

    def test_optional_order_enforced_when_both_enabled(self) -> None:
        main = _fake_mod("MainWeapon", "Weapon Main")
        main.load_mod_after = ["OptionalAddon"]
        optional = _fake_mod("OptionalAddon", "Over the River Map Addon")
        mods = [main, optional]
        enabled = [main.uid, optional.uid]

        # 自然分层为 content(40) 在 maps(50) 之前；条件边强制 maps 可选件先加载。
        result = sort_mods(mods, self.rules, enabled)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(result.order, ["OptionalAddon", "MainWeapon"])
        self.assertEqual(result.skipped_optional_rules, [])
        check = check_mods(mods, self.rules, enabled, order_ids=result.order)
        self.assertEqual(check.error_count, 0)
        self.assertEqual(check.info_count, 0)
        self.assertEqual(check.skipped_optional_count, 0)

        # 双方启用时边生效：手动顺序违反它仍使 sort_result.ok=False 并阻断导出。
        bad = validate_manual_order(mods, self.rules, enabled, [main.uid, optional.uid])
        self.assertFalse(bad.ok)
        self.assertTrue(
            any(
                "OptionalAddon 必须先于 MainWeapon" in message
                for message in bad.messages
            ),
            bad.messages,
        )
        self.assertTrue(order_export_blockers(bad, check))

        # rules.json 的 optional_after / 大小写不敏感同样生效；缺失时仅 INFO 跳过。
        rules = self.rules.clone()
        rules.optional_after = {"mainweapon": ["OPTIONALADDON"]}
        main_rules = _fake_mod("MainWeapon", "Weapon Main")
        ordered = sort_mods([main_rules, optional], rules, enabled)
        self.assertTrue(ordered.ok, ordered.messages)
        self.assertEqual(ordered.order, ["OptionalAddon", "MainWeapon"])
        self.assertEqual(ordered.skipped_optional_rules, [])
        missing = sort_mods([main_rules], rules, [main_rules.uid])
        self.assertTrue(missing.ok, missing.messages)
        self.assertEqual(len(missing.skipped_optional_rules), 1)
        self.assertIn("optional_after", missing.skipped_optional_rules[0])
        self.assertIn("OPTIONALADDON 未安装", missing.skipped_optional_rules[0])
        # optional_before 对称：OptionalAddon 必须在 MainWeapon 之前。
        rules_before = self.rules.clone()
        rules_before.optional_before = {"OptionalAddon": ["MainWeapon"]}
        ordered_before = sort_mods([main_rules, optional], rules_before, enabled)
        self.assertTrue(ordered_before.ok, ordered_before.messages)
        self.assertEqual(ordered_before.order, ["OptionalAddon", "MainWeapon"])

    def test_hard_require_missing_still_blocks_export(self) -> None:
        hard = _fake_mod("HardMain", "Weapon Hard Main", require=("MissingHard",))
        hard.load_mod_after = ["MissingOptional"]
        result = sort_mods([hard], self.rules, [hard.uid])
        self.assertFalse(result.ok)
        joined = "\n".join(result.messages)
        self.assertIn("MissingHard", joined)
        self.assertNotIn("MissingOptional", joined)
        self.assertTrue(
            any("MissingOptional" in msg for msg in result.skipped_optional_rules)
        )
        check = check_mods([hard], self.rules, [hard.uid])
        self.assertEqual(check.error_count, 1)
        self.assertTrue(
            any(issue.code == ISSUE_MISSING_REQUIRE for issue in check.issues)
        )
        self.assertTrue(
            any(issue.code == ISSUE_SKIPPED_OPTIONAL_RULE for issue in check.issues)
        )
        analysis = analysis_core([hard], self.rules, [hard.uid])
        self.assertFalse(analysis.config_available)
        self.assertFalse(analysis.manifest_available)
        self.assertEqual(analysis.config_text, "")
        self.assertEqual(analysis.manifest_texts, {})
        self.assertTrue(
            order_export_blockers(analysis.sort_result, analysis.check_result)
        )

    def test_active_optional_cycle_blocks_but_inactive_optional_cycle_is_skipped(self) -> None:
        first = _fake_mod("CycleA", "Weapon Cycle A")
        second = _fake_mod("CycleB", "Weapon Cycle B")
        first.load_mod_after = ["CycleB"]
        second.load_mod_after = ["CycleA"]
        both = [first, second]
        active = sort_mods(both, self.rules, [first.uid, second.uid])
        self.assertFalse(active.ok)
        self.assertTrue(
            any(set(cycle) == {"CycleA", "CycleB"} for cycle in active.cycles)
        )
        inactive = sort_mods(both, self.rules, [first.uid])
        self.assertTrue(inactive.ok, inactive.messages)
        self.assertEqual(inactive.order, ["CycleA"])
        self.assertEqual(inactive.cycles, [])
        self.assertEqual(len(inactive.skipped_optional_rules), 2)
        check = check_mods(both, self.rules, [first.uid])
        self.assertEqual(check.error_count, 0)
        self.assertFalse(any(issue.code == ISSUE_CYCLE for issue in check.issues))
        self.assertEqual(check.skipped_optional_count, 2)


class IssueDetectionTests(FixtureBase):
    def setUp(self) -> None:
        self.scan = self.scan("issues", "42.13.1")
        self.enabled = [mod.uid for mod in self.scan.mods]
        self.sort = sort_mods(self.scan.mods, self.rules, self.enabled)
        self.check = check_mods(self.scan.mods, self.rules, self.enabled, order_ids=self.sort.order)
        self.issues_by_code: dict[str, list[ConflictIssue]] = {}
        for issue in self.check.issues:
            self.issues_by_code.setdefault(issue.code, []).append(issue)

    def test_all_issue_families_are_detected(self) -> None:
        self.assertFalse(self.sort.ok)
        self.assertTrue(self.sort.cycles)
        expected = {
            ISSUE_CYCLE,
            ISSUE_MISSING_REQUIRE,
            ISSUE_SKIPPED_OPTIONAL_RULE,
            ISSUE_INCOMPATIBLE,
            ISSUE_FILE_OVERWRITE,
            ISSUE_MAP_OVERLAP,
            ISSUE_DUPLICATE_ID,
        }
        self.assertTrue(expected.issubset(self.issues_by_code), sorted(self.issues_by_code))
        self.assertEqual(len(self.issues_by_code[ISSUE_INCOMPATIBLE]), 1)
        self.assertEqual(len(self.issues_by_code[ISSUE_SKIPPED_OPTIONAL_RULE]), 1)
        self.assertEqual(
            self.issues_by_code[ISSUE_SKIPPED_OPTIONAL_RULE][0].severity,
            SEVERITY_INFO,
        )
        self.assertIn(
            "StrayOrder",
            self.issues_by_code[ISSUE_SKIPPED_OPTIONAL_RULE][0].message,
        )
        self.assertEqual(len(self.issues_by_code[ISSUE_CYCLE]), 1)
        self.assertIn("LoopAlpha", self.issues_by_code[ISSUE_CYCLE][0].mod_ids)
        self.assertIn("LoopBeta", self.issues_by_code[ISSUE_CYCLE][0].mod_ids)
        self.assertTrue(self.issues_by_code[ISSUE_DUPLICATE_ID][0].severity == SEVERITY_ERROR)
        self.assertFalse(self.sort.ok)
        analysis = analysis_core(self.scan.mods, self.rules, self.enabled)
        self.assertFalse(analysis.config_available)
        self.assertEqual(analysis.config_text, "")

    def test_high_risk_file_overwrite_and_winner_depends_on_order(self) -> None:
        overwrite = [issue for issue in self.issues_by_code[ISSUE_FILE_OVERWRITE] if "distributions.lua" in issue.paths[0]]
        self.assertEqual(len(overwrite), 1)
        issue = overwrite[0]
        self.assertEqual(issue.severity, SEVERITY_ERROR)
        self.assertIn("ConflictCoreA", issue.mod_ids)
        self.assertIn("ConflictCoreB", issue.mod_ids)
        self.assertIn("NeedsMissing", issue.mod_ids)
        core_b = self.by_id(self.scan.mods, "ConflictCoreB")
        core_a = self.by_id(self.scan.mods, "ConflictCoreA")
        self.assertEqual(issue.winner_uid, core_b.uid)  # 稳定按名称：ConflictCoreB 在后
        # 反转两者的加载顺序后，胜者随之变为 A。
        order = list(self.sort.order)
        order.remove("ConflictCoreA")
        order.remove("ConflictCoreB")
        order.extend(["ConflictCoreB", "ConflictCoreA"])
        check2 = check_mods(self.scan.mods, self.rules, self.enabled, order_ids=order)
        overwrite2 = [item for item in check2.issues if item.code == ISSUE_FILE_OVERWRITE and "distributions.lua" in item.paths[0]][0]
        self.assertEqual(overwrite2.winner_uid, core_a.uid)
        self.assertIn("最后加载 / 生效", overwrite2.details)
        self.assertTrue(overwrite2.details.count("SHA-256") >= 2)
        self.assertGreater(len(overwrite2.details), 20)
        self.assertIsNotNone(issue.locus_uid)

    def test_overlap_index_cache_reused_across_reorder_and_recomputed_on_enabled_change(self) -> None:
        cache: dict = {}
        order1 = list(self.sort.order)
        order2 = list(reversed(order1))
        with patch(
            "core.checker._build_overlap_indexes", wraps=_build_overlap_indexes
        ) as builder:
            cached1 = check_mods(
                self.scan.mods,
                self.rules,
                self.enabled,
                order_ids=order1,
                overlap_cache=cache,
            )
            cached2 = check_mods(
                self.scan.mods,
                self.rules,
                self.enabled,
                order_ids=order2,
                overlap_cache=cache,
            )
        # 同一 enabled 列表下仅首次构建文件/地图索引；调序只重算 ranks/胜者/文案。
        self.assertEqual(builder.call_count, 1)
        self.assertEqual(len(cache), 1)
        cache_key = next(iter(cache))
        self.assertEqual(cache_key[0], id(self.scan.mods))
        self.assertEqual(cache_key[1], id(self.rules))
        self.assertEqual(cache_key[2], tuple(self.enabled))
        self.assertIn("file_groups", cache[cache_key])
        self.assertIn("map_folders", cache[cache_key])
        self.assertIn("lot_headers", cache[cache_key])

        uncached1 = check_mods(
            self.scan.mods, self.rules, self.enabled, order_ids=order1
        )
        uncached2 = check_mods(
            self.scan.mods, self.rules, self.enabled, order_ids=order2
        )
        self.assertEqual(cached1, uncached1)
        self.assertEqual(cached2, uncached2)

        def winner(check, code: str, path_fragment: str) -> str:
            issue = next(
                item
                for item in check.issues
                if item.code == code and path_fragment in item.paths[0]
            )
            return issue.winner_uid

        self.assertNotEqual(
            winner(cached1, ISSUE_FILE_OVERWRITE, "distributions.lua"),
            winner(cached2, ISSUE_FILE_OVERWRITE, "distributions.lua"),
        )
        self.assertEqual(
            winner(cached2, ISSUE_FILE_OVERWRITE, "distributions.lua"),
            winner(uncached2, ISSUE_FILE_OVERWRITE, "distributions.lua"),
        )

        # enabled 集合变化（例如停用一个 MOD）必须重建索引，不能误用旧缓存。
        removed_uid = self.by_id(self.scan.mods, "MapNorthPatch").uid
        subset = [uid for uid in self.enabled if uid != removed_uid]
        subset_order = [mod_id for mod_id in order1 if mod_id != "MapNorthPatch"]
        with patch(
            "core.checker._build_overlap_indexes", wraps=_build_overlap_indexes
        ) as subset_builder:
            cached_subset = check_mods(
                self.scan.mods,
                self.rules,
                subset,
                order_ids=subset_order,
                overlap_cache=cache,
            )
        self.assertEqual(subset_builder.call_count, 1)
        self.assertEqual(len(cache), 2)
        uncached_subset = check_mods(
            self.scan.mods, self.rules, subset, order_ids=subset_order
        )
        self.assertEqual(cached_subset, uncached_subset)

    def test_map_overlap_reports_folder_and_real_cell_overlap(self) -> None:
        overlap = self.issues_by_code[ISSUE_MAP_OVERLAP]
        folders = [issue for issue in overlap if issue.group_key == "map-folder:northcounty"]
        self.assertEqual(len(folders), 1)
        self.assertTrue(folders[0].paths[0].casefold().startswith("media/maps/northcounty"))
        self.assertIn("MapNorth", folders[0].mod_ids)
        self.assertIn("MapNorthPatch", folders[0].mod_ids)
        # 两个不同地图目录拥有同名 .lotheader 单元时也要报告（不能只靠目录名）。
        mods = [
            _fake_mod("MapOne", "County Map One"),
            _fake_mod("MapTwo", "County Map Two"),
        ]
        from core.models import FileInfo
        mods[0].files = [FileInfo("media/maps/Alpha/40_20.lotheader", "C:/x/a", 10, "a" * 64)]
        mods[1].files = [FileInfo("media/maps/Beta/40_20.lotheader", "C:/x/b", 11, "b" * 64)]
        check = check_mods(mods, self.rules, [mod.uid for mod in mods], order_ids=["MapTwo", "MapOne"])
        cell_issues = [issue for issue in check.issues if issue.group_key == "map-cell:40_20"]
        self.assertEqual(len(cell_issues), 1)
        self.assertEqual(cell_issues[0].severity, SEVERITY_ERROR)
        self.assertEqual(cell_issues[0].winner_uid, mods[0].uid)  # MapOne 最后加载

    def test_ignore_hides_only_visibility_not_hard_constraint(self) -> None:
        cycle = self.issues_by_code[ISSUE_CYCLE][0]
        analyzed = analysis_core(
            self.scan.mods, self.rules, self.enabled, ignored_keys=[cycle.group_key]
        )
        self.assertTrue(next(issue for issue in analyzed.check_result.issues if issue.code == ISSUE_CYCLE).ignored)
        self.assertFalse(analyzed.sort_result.ok)
        self.assertFalse(analyzed.config_available)
        self.assertEqual(analyzed.config_text, "")
        # 忽略组不影响 checker 对每个 issue 的 ignored 标记。
        ignored_count = sum(1 for issue in analyzed.check_result.issues if issue.ignored)
        self.assertGreaterEqual(ignored_count, 1)

    def test_duplicate_id_error_only_when_two_copies_enabled(self) -> None:
        twin_a = self.by_id(self.scan.mods, "TwinMod")
        other = next(mod for mod in self.scan.mods if mod.mod_id == "TwinMod" and mod.uid != twin_a.uid)
        only_one = [mod.uid for mod in self.scan.mods if mod.mod_id != "TwinMod"] + [twin_a.uid]
        dup = [issue for issue in check_mods(self.scan.mods, self.rules, only_one).issues if issue.code == ISSUE_DUPLICATE_ID]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0].severity, SEVERITY_WARNING)
        one_check = check_mods(self.scan.mods, self.rules, only_one)
        self.assertFalse(
            any(issue.code == ISSUE_FILE_OVERWRITE and any("TwinShared.lua" in path for path in issue.paths) for issue in one_check.issues)
        )
        both_enabled = only_one + [other.uid]
        both_check = check_mods(self.scan.mods, self.rules, both_enabled)
        both = [issue for issue in both_check.issues if issue.code == ISSUE_DUPLICATE_ID]
        self.assertEqual(both[0].severity, SEVERITY_ERROR)
        self.assertIn("覆盖胜负与排序排名均不确定", both[0].message)
        self.assertFalse(sort_mods(self.scan.mods, self.rules, both_enabled).ok)
        # 取消启用另一对互斥项后，显式不兼容问题消失。
        no_rival_b = [mod.uid for mod in self.scan.mods if mod.mod_id != "RivalB"]
        check = check_mods(self.scan.mods, self.rules, no_rival_b)
        self.assertFalse(any(issue.code == ISSUE_INCOMPATIBLE for issue in check.issues))

    def test_duplicate_id_marks_overwrite_ranking_uncertain_and_ignore_cannot_unlock(self) -> None:
        twins = [mod for mod in self.scan.mods if mod.mod_id == "TwinMod"]
        self.assertEqual(len(twins), 2)
        enabled = [mod.uid for mod in twins]
        sort_result = sort_mods(self.scan.mods, self.rules, enabled)
        self.assertFalse(sort_result.ok)
        self.assertTrue(any("覆盖胜负与排序排名均不确定" in message for message in sort_result.messages))
        check = check_mods(self.scan.mods, self.rules, enabled, order_ids=sort_result.order)
        duplicate = next(issue for issue in check.issues if issue.code == ISSUE_DUPLICATE_ID)
        self.assertEqual(duplicate.severity, SEVERITY_ERROR)
        self.assertEqual(duplicate.title, "重复模组 ID · 覆盖胜负与排名不确定")
        shared = next(
            issue
            for issue in check.issues
            if issue.code == ISSUE_FILE_OVERWRITE and any("TwinShared.lua" in path for path in issue.paths)
        )
        self.assertTrue(shared.ranking_uncertain)
        self.assertEqual(shared.title, "文件覆盖 · 排名不确定")
        self.assertIn("覆盖胜负", shared.message)
        self.assertIn("排名不确定", shared.details)
        self.assertEqual(set(shared.mod_ids), {"TwinMod"})
        # 忽略诊断可把“未忽略错误数”降为 0，但硬约束（重复 ID 无法唯一排序）仍锁定导出。
        analyzed = analysis_core(self.scan.mods, self.rules, enabled)
        self.assertFalse(analyzed.config_available)
        ignored = analysis_core(
            self.scan.mods,
            self.rules,
            enabled,
            ignored_keys=[duplicate.group_key, shared.group_key],
        )
        self.assertEqual(ignored.check_result.error_count, 0)
        self.assertEqual(ignored.check_result.ignored_error_count, 1)
        self.assertEqual(ignored.check_result.ignored_count, 2)
        self.assertFalse(ignored.sort_result.ok)
        self.assertFalse(ignored.config_available)
        self.assertEqual(ignored.config_text, "")
        self.assertTrue(server_export_blockers(ignored.sort_result, ignored.check_result, ""))

    def test_check_counts_and_report_export_readiness_share_one_definition(self) -> None:
        only_rivals = [mod.uid for mod in self.scan.mods if mod.mod_id in {"RivalA", "RivalB"}]
        sort_result = sort_mods(self.scan.mods, self.rules, only_rivals)
        self.assertTrue(sort_result.ok, sort_result.messages)
        active = check_mods(self.scan.mods, self.rules, only_rivals, order_ids=sort_result.order)
        incompatible = next(issue for issue in active.issues if issue.code == ISSUE_INCOMPATIBLE)
        self.assertEqual(active.error_count, 1)
        self.assertEqual(active.active_error_count, 1)
        self.assertEqual(active.ignored_count, 0)
        self.assertEqual(active.ignored_error_count, 0)
        stale_config = "Mods=RivalA;RivalB\nWorkshopItems=\n"
        blockers = server_export_blockers(sort_result, active, stale_config)
        self.assertEqual(len(blockers), 1)
        self.assertIn("1 个未忽略的错误级诊断", blockers[0])
        self.assertFalse(server_export_ready(sort_result, active, stale_config))
        # 即使调用方误传了配置文本，报告构建也必须按同一口径清空并标记不可用。
        report = build_report_data(
            mods=self.scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=only_rivals,
            sort_result=sort_result,
            check_result=active,
            config_text=stale_config,
        )
        self.assertFalse(report["server_config"]["available"])
        self.assertEqual(report["server_config"]["text"], "")
        self.assertFalse(report["summary"]["config_available"])
        self.assertEqual(report["summary"]["blocking_errors"], 1)
        self.assertTrue(report["server_config"]["blocked_reasons"])
        self.assertIn("未忽略的错误级诊断", report["server_config"]["blocked_reason"])

        ignored_check = check_mods(
            self.scan.mods,
            self.rules,
            only_rivals,
            ignored_keys=[incompatible.group_key],
            order_ids=sort_result.order,
        )
        self.assertEqual(ignored_check.error_count, 0)
        self.assertEqual(ignored_check.active_error_count, 0)
        self.assertEqual(ignored_check.ignored_count, 1)
        self.assertEqual(ignored_check.ignored_error_count, 1)
        self.assertEqual(ignored_check.ignored_warning_count, 0)
        self.assertEqual(ignored_check.to_dict()["errors"], 0)
        self.assertEqual(ignored_check.to_dict()["ignored_errors"], 1)
        ignored = analysis_core(
            self.scan.mods, self.rules, only_rivals, ignored_keys=[incompatible.group_key]
        )
        self.assertTrue(ignored.config_available)
        self.assertEqual(server_export_blockers(ignored.sort_result, ignored.check_result, ignored.config_text), [])
        report_ok = build_report_data(
            mods=self.scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=only_rivals,
            sort_result=ignored.sort_result,
            check_result=ignored.check_result,
            ignored_keys=ignored.ignored_keys,
            config_text=ignored.config_text,
        )
        self.assertTrue(report_ok["server_config"]["available"])
        self.assertEqual(report_ok["summary"]["ignored_errors"], 1)
        self.assertEqual(report_ok["summary"]["blocking_errors"], 0)
        self.assertEqual(report_ok["export_blockers"], [])
        self.assertIn("Mods=RivalA;RivalB", report_ok["server_config"]["text"])

    def test_ignored_error_can_unlock_config_but_hard_failure_stays_blocked(self) -> None:
        only_rivals = [mod.uid for mod in self.scan.mods if mod.mod_id in {"RivalA", "RivalB"}]
        analyzed = analysis_core(self.scan.mods, self.rules, only_rivals)
        self.assertTrue(analyzed.sort_result.ok, analyzed.sort_result.messages)
        incompatible = next(issue for issue in analyzed.check_result.issues if issue.code == ISSUE_INCOMPATIBLE)
        self.assertFalse(analyzed.config_available)
        self.assertEqual(analyzed.config_text, "")
        unlocked = analysis_core(
            self.scan.mods, self.rules, only_rivals, ignored_keys=[incompatible.group_key]
        )
        self.assertTrue(unlocked.config_available)
        self.assertIn("Mods=RivalA;RivalB", unlocked.config_text)
        self.assertEqual(unlocked.check_result.error_count, 0)
        self.assertEqual(unlocked.check_result.ignored_count, 1)


class Build42Tests(FixtureBase):
    def test_target_42131_selects_common_and_highest_not_newer_numeric_layer(self) -> None:
        scan = self.scan("b42", "42.13.1")
        self.assertEqual(scan.warnings, [])
        mods = {mod.mod_id: mod for mod in scan.mods}
        overhaul = mods["B42Overhaul"]
        self.assertEqual(overhaul.layout, "b42")
        self.assertEqual(overhaul.layers, ["common", "42.13"])
        self.assertEqual(overhaul.layer_label, "common + 42.13")
        self.assertEqual(overhaul.name, "B42 Overhaul")
        self.assertEqual(overhaul.version, "1.1.0")
        rels = [item.rel_path for item in overhaul.files]
        self.assertEqual(rels, ["media/lua/shared/B42Core.lua", "media/scripts/B42Items.txt"])
        self.assertFalse(any("Legacy" in rel or "Future" in rel or "42.25" in rel for rel in rels))
        core_item = next(item for item in overhaul.files if item.rel_path.endswith("B42Core.lua"))
        expected = hashlib.sha256(b"return '42.13-selected'\n").hexdigest()
        self.assertEqual(core_item.sha256, expected)
        self.assertIn("42.13", core_item.abs_path.replace("\\", "/"))
        self.assertNotIn("common", core_item.abs_path.replace("\\", "/").rsplit("/media/", 1)[0].rsplit("/", 1)[-1])
        self.assertEqual(mods["B42Local"].layers, ["common", "42.13"])
        self.assertEqual(mods["LegacySafehouse"].layout, "legacy")
        self.assertTrue(mods["LegacySafehouse"].available)
        self.assertFalse(mods["OnlyNext"].available)
        self.assertFalse(mods["OnlyNext"].selectable)
        self.assertEqual(mods["OnlyNext"].files, [])
        self.assertIn("高于目标版本", mods["OnlyNext"].unavailable_reason)
        enabled = default_enabled_uids(scan.mods)
        self.assertNotIn(mods["OnlyNext"].uid, enabled)
        result = sort_mods(scan.mods, self.rules, enabled)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(result.order, ["B42Overhaul", "B42Local", "LegacySafehouse"])
        check = check_mods(scan.mods, self.rules, enabled, order_ids=result.order)
        self.assertEqual(check.issues, [])
        self.assertTrue(analysis_core(scan.mods, self.rules, enabled).config_available)

    def test_target_420_selects_common_plus_42_and_skips_4213(self) -> None:
        scan = self.scan("b42", "42.0.0")
        overhaul = self.by_id(scan.mods, "B42Overhaul")
        self.assertEqual(overhaul.layers, ["common", "42"])
        rels = [item.rel_path for item in overhaul.files]
        self.assertIn("media/scripts/B42BaseItems.txt", rels)
        self.assertNotIn("media/scripts/B42Items.txt", rels)
        core_item = next(item for item in overhaul.files if item.rel_path.endswith("B42Core.lua"))
        self.assertEqual(core_item.sha256, hashlib.sha256(b"return '42-base'\n").hexdigest())
        local = self.by_id(scan.mods, "B42Local")
        self.assertEqual(local.layers, ["common"])
        self.assertEqual([item.rel_path for item in local.files], ["media/lua/shared/B42Local.lua"])

    def test_b41_target_uses_legacy_root_and_does_not_mix_b42_layers(self) -> None:
        scan = self.scan("b42", "41.78.16")
        overhaul = self.by_id(scan.mods, "B42Overhaul")
        self.assertTrue(overhaul.available)
        self.assertEqual(overhaul.layout, "legacy")
        self.assertEqual(overhaul.layer_label, "legacy")
        self.assertEqual(overhaul.name, "B42 Overhaul Legacy Root")
        self.assertEqual(
            [item.rel_path for item in overhaul.files],
            ["media/lua/shared/B42OverhaulLegacy.lua"],
        )
        self.assertFalse(self.by_id(scan.mods, "B42Local").available)
        self.assertFalse(self.by_id(scan.mods, "OnlyNext").available)
        self.assertTrue(self.by_id(scan.mods, "LegacySafehouse").available)

    def test_newer_target_accepts_4225(self) -> None:
        scan = self.scan("b42", "42.25.0")
        overhaul = self.by_id(scan.mods, "B42Overhaul")
        self.assertEqual(overhaul.layers, ["common", "42.25"])
        self.assertIn("media/scripts/FutureOnly.txt", [item.rel_path for item in overhaul.files])
        only_next = self.by_id(scan.mods, "OnlyNext")
        self.assertTrue(only_next.available)
        self.assertEqual(only_next.layers, ["42.25"])
        self.assertTrue(only_next.selectable)


class LogParserTests(FixtureBase):
    def setUp(self) -> None:
        self.scan = self.scan("issues", "42.13.1")
        self.enabled = default_enabled_uids(self.scan.mods)
        self.log_dir = self.sample / "issues" / "logs"

    def test_discover_files_directory_and_single_file(self) -> None:
        found = discover_log_files(self.log_dir)
        self.assertEqual([path.name for path in found], ["console.txt", "coop-console.txt"])
        only_file = discover_log_files(self.log_dir / "console.txt")
        self.assertEqual([path.name for path in only_file], ["console.txt"])
        with self.assertRaises(FileNotFoundError):
            discover_log_files(self.log_dir / "no-such-file.txt")

    def test_parse_both_logs_groups_stack_and_maps_back_mods(self) -> None:
        result = parse_logs_from_path(self.log_dir, self.rules, self.scan.mods, self.enabled)
        self.assertEqual(len(result.scanned_files), 2)
        self.assertEqual(result.missing_files, [])
        self.assertEqual(len(result.issues), 8)
        self.assertEqual(result.error_count, 6)
        self.assertEqual(result.warn_count, 2)
        self.assertEqual(result.info_count, 0)
        categories = {issue.category for issue in result.issues}
        self.assertEqual(
            categories,
            {"Lua 运行时异常", "脚本解析失败", "缺失前置依赖", "地图加载告警"},
        )
        lua = next(issue for issue in result.issues if issue.line_no == 4 and issue.source_file == "console.txt")
        self.assertEqual(lua.severity, "ERROR")
        self.assertIn("STACK TRACE", lua.stack_trace)
        self.assertIn("KahluaException", lua.stack_trace)
        self.assertIn("media/lua/server/items/distributions.lua:42", lua.stack_trace)
        self.assertEqual(len(lua.stack_trace.splitlines()), 8)
        self.assertTrue({"NeedsMissing", "ConflictCoreA", "ConflictCoreB"}.issubset(lua.related_mod_ids))
        missing = next(issue for issue in result.issues if issue.category == "缺失前置依赖")
        self.assertEqual(missing.related_mod_ids, ["NeedsMissing"])
        self.assertEqual(missing.line_no, 3)
        loop_issue = next(issue for issue in result.issues if issue.line_no == 15)
        self.assertIn("LoopAlpha", loop_issue.related_mod_ids)
        self.assertIn("KahluaException", loop_issue.message)
        # 栈里的路径必须能反查到对应 MOD；Rival 的日志同时提到两个互斥模组。
        rival_issue = next(issue for issue in result.issues if issue.line_no == 16)
        self.assertEqual(set(rival_issue.related_mod_ids), {"RivalA", "RivalB"})
        coop = [issue for issue in result.issues if issue.source_file == "coop-console.txt"]
        self.assertEqual(len(coop), 2)
        self.assertTrue(any("Recipe FrostlineAmmo not found" in issue.message for issue in coop))
        # 没有已安装清单时不臆测关联，但正则分类与堆栈仍正常。
        unlinked = parse_logs_from_path(self.log_dir, self.rules, [], [])
        self.assertEqual(len(unlinked.issues), 8)
        self.assertTrue(all(not issue.related_mod_ids for issue in unlinked.issues))

    def test_resolver_uses_file_path_id_folder_name_and_workshop_id(self) -> None:
        resolver = ModResolver(self.scan.mods, self.enabled)
        core_text = "STACK at media/lua/server/items/distributions.lua:42 in LoopAlpha"
        related = resolver.resolve_uids(core_text)
        ids = [resolver._mod_by_uid[uid].mod_id for uid in related]
        self.assertIn("LoopAlpha", ids)
        self.assertIn("ConflictCoreA", ids)
        resolver_valid = ModResolver(FixtureBase.scan(self, "valid", "42.13.1").mods, [])
        ids_valid = [mod.mod_id for mod in resolver_valid.resolve("failed in 9000000002/mod media/scripts/FrostlineWeapons.txt")]
        self.assertIn("WeaponPack", ids_valid)
        self.assertIn("CoreFramework", [mod.mod_id for mod in resolver_valid.resolve("CoreFramework: error")])

    def test_crlf_blank_lines_and_no_duplicate_for_stack_header(self) -> None:
        text = (
            "LOG : start\r\n"
            "ERROR: General f:1> attempted index: foo\r\n"
            "STACK TRACE\r\n"
            "function: bar\r\n"
            "\tmedia/lua/shared/X.lua:12\r\n"
            "\r\n"
            "WARN : General f:2> Map TestMap not found\r\n"
        )
        issues = parse_console_text(text, self.rules, None, "x.txt")
        self.assertEqual(len(issues), 2)
        self.assertEqual(issues[0].line_no, 2)
        self.assertIn("STACK TRACE", issues[0].stack_trace)
        self.assertEqual(issues[1].severity, "WARN")
        self.assertEqual(issues[1].category, "地图加载告警")

    def test_summary_can_copy_filtered_subset(self) -> None:
        result = parse_logs_from_path(self.log_dir, self.rules, self.scan.mods, self.enabled)
        only_warnings = [issue for issue in result.sorted_issues() if issue.severity == "WARN"]
        summary = format_log_summary(result, only_warnings)
        self.assertIn("Project Zomboid 日志诊断摘要", summary)
        self.assertIn("命中 2 条（ERROR 0 / WARN 2 / INFO 0）", summary)
        self.assertIn("NorthCounty", summary)
        self.assertNotIn("attempted index", summary)
        full = format_log_summary(result, max_items=3)
        self.assertIn("… 另有 5 条未列出", full)


class ExporterAndWorkflowTests(FixtureBase):
    def setUp(self) -> None:
        self.valid_scan = self.scan("valid", "42.13.1")
        self.valid_enabled = default_enabled_uids(self.valid_scan.mods)
        self.valid_analysis = analysis_core(self.valid_scan.mods, self.rules, self.valid_enabled)
        self.report_data = build_report_data(
            mods=self.valid_scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            workshop_path=str(self.sample / "valid" / "workshop" / "108600"),
            local_path=str(self.sample / "valid" / "local" / "mods"),
            enabled_uids=self.valid_enabled,
            sort_result=self.valid_analysis.sort_result,
            check_result=self.valid_analysis.check_result,
            config_text=self.valid_analysis.config_text,
        )

    def test_report_data_and_markdown_contain_order_rules_and_config(self) -> None:
        data = self.report_data
        self.assertEqual(data["schema"], "pz-mod-manager-report/1")
        self.assertTrue(data["read_only_analysis"])
        self.assertEqual(data["summary"]["mods_total"], 6)
        self.assertTrue(data["summary"]["sort_ok"])
        self.assertTrue(data["server_config"]["available"])
        self.assertIn("Mods=CoreFramework;WeaponPack", data["server_config"]["text"])
        self.assertEqual(
            data["rules"]["precedence"],
            [
                "require (hard)",
                "loadModAfter / loadModBefore (conditional: both enabled)",
                "manual_overrides.force_layer (hard)",
                "manual_overrides.force_after / force_before (conditional: both enabled)",
                "optional_after / optional_before / after_if_present (conditional: both enabled)",
                "layers.priority",
            ],
        )
        self.assertEqual(data["rules"]["skipped_optional_rules"], [])
        self.assertEqual(data["summary"]["skipped_optional_rules"], 0)
        self.assertIn("require", data["rules"]["constraint_semantics"]["hard"])
        self.assertIn("loadModAfter", data["rules"]["constraint_semantics"]["optional_order"])
        self.assertIn("media/lua/shared/translate/", data["rules"]["ignore_path_substrings"])
        self.assertEqual([entry["mod_id"] for entry in data["load_order"]][:3], ["CoreFramework", "WeaponPack", "MechanicsTweaks"])
        markdown = render_markdown_report(data)
        self.assertIn("# Project Zomboid MOD 体检报告", markdown)
        self.assertIn("## 服务端配置片段", markdown)
        self.assertIn("```ini\nMods=CoreFramework;WeaponPack", markdown)
        self.assertIn("纯翻译目录不会报文件覆盖", markdown)
        self.assertIn("Weapon Pack 汉化补丁", markdown)
        self.assertNotIn("export_rules_file", markdown)
        # 报告数据与 Markdown 都能表示被锁定的无效顺序，且绝不给出可误粘贴的配置。
        issue_scan = self.scan("issues", "42.13.1")
        issue_enabled = [mod.uid for mod in issue_scan.mods]
        bad = analysis_core(issue_scan.mods, self.rules, issue_enabled)
        bad_data = build_report_data(
            mods=issue_scan.mods, rules=self.rules, target_version="42.13.1",
            enabled_uids=issue_enabled, sort_result=bad.sort_result,
            check_result=bad.check_result, config_text=bad.config_text,
        )
        self.assertFalse(bad_data["server_config"]["available"])
        self.assertEqual(bad_data["server_config"]["text"], "")
        bad_md = render_markdown_report(bad_data)
        self.assertIn("导出已锁定", bad_md)
        self.assertNotIn("```ini\nMods=", bad_md)

    def test_explicit_exports_use_atomic_write_and_respect_protected_roots(self) -> None:
        world = self.root / "exports"
        world.mkdir(exist_ok=True)
        protected = collect_protected_roots(
            str(self.sample / "valid" / "workshop" / "108600"),
            str(self.sample / "valid" / "local" / "mods"),
            self.valid_scan.mods,
        )
        server_path = world / "server-settings-snippet.txt"
        written = export_server_config(server_path, self.valid_analysis.config_text, protected)
        self.assertEqual(Path(written).read_text(encoding="utf-8"), self.valid_analysis.config_text)
        md_path = world / "report.md"
        export_markdown_report(md_path, self.report_data, protected)
        md_text = md_path.read_text(encoding="utf-8")
        self.assertIn("Mods=CoreFramework", md_text)
        json_path = world / "report.json"
        export_json_report(json_path, self.report_data, protected)
        loaded = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["schema"], "pz-mod-manager-report/1")
        self.assertEqual(loaded["summary"]["warnings"], 0)
        # 规则文件导出后可重新按同一个 schema 加载，优先级与手动覆盖不丢失。
        modified = self.rules.clone()
        modified.layers[0].priority = 7
        modified.manual_overrides.force_after = {"ContentA": ["MechB"]}
        rules_path = world / "custom-rules.json"
        export_rules_file(rules_path, modified, protected)
        reloaded = load_rules(rules_path)
        self.assertEqual(reloaded.layer("framework").priority, 7)
        self.assertEqual(reloaded.manual_overrides.force_after, {"ContentA": ["MechB"]})

        # 绝不覆盖 INI、实时日志文件名，或写入任何被扫描的 MOD 根目录内部。
        for dangerous in (
            world / "server.ini",
            world / "console.txt",
            world / "coop-console.txt",
            self.sample / "valid" / "local" / "mods" / "MechanicsTweaks" / "export.txt",
        ):
            with self.subTest(destination=str(dangerous)):
                with self.assertRaises(ExportError):
                    export_server_config(dangerous, self.valid_analysis.config_text, protected)
                self.assertFalse(dangerous.exists())
        # 未传 protected_roots 时仍拒绝 .ini / 实时日志文件名。
        with self.assertRaises(ExportError):
            ensure_safe_destination(world / "server.ini")
        with self.assertRaises(ExportError):
            ensure_safe_destination(world / "console.txt")
        with self.assertRaises(ExportError):
            export_server_config(world / "bad.txt", "Mods=A\n", protected)
        self.assertFalse((world / "bad.txt").exists())

    def test_export_worker_rechecks_order_and_blocks_incompatible_export(self) -> None:
        issue_scan = self.scan("issues", "42.13.1")
        rivals = [mod for mod in issue_scan.mods if mod.mod_id in {"RivalA", "RivalB"}]
        enabled = [mod.uid for mod in rivals]
        auto = sort_mods(issue_scan.mods, self.rules, enabled)
        self.assertTrue(auto.ok, auto.messages)
        analysis = analysis_core(issue_scan.mods, self.rules, enabled)
        self.assertFalse(analysis.config_available)
        target = self.root / "exports" / "should-not-exist.txt"
        request = ExportRequest(
            kind="server",
            destination=str(target),
            mods=issue_scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            workshop_path=str(self.sample / "issues" / "workshop" / "108600"),
            local_path=str(self.sample / "issues" / "local" / "mods"),
            enabled_uids=enabled,
            order_uids=enabled,
        )
        with self.assertRaises(ExportBlockedError):
            export_task(request)(lambda _m, _f: None, lambda: False)
        self.assertFalse(target.exists())
        # 硬约束被手动顺序违反时，Worker 同样拒绝写盘，而不是信任界面预览。
        swapped = list(reversed(self.valid_enabled))
        request2 = ExportRequest(
            kind="server",
            destination=str(self.root / "exports" / "invalid-order.txt"),
            mods=self.valid_scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=self.valid_enabled,
            order_uids=swapped,
        )
        with self.assertRaises(ExportBlockedError):
            export_task(request2)(lambda _m, _f: None, lambda: False)
        self.assertFalse((self.root / "exports" / "invalid-order.txt").exists())
        # 合法顺序则成功写出，Worker 写出的正是重新渲染的两行片段。
        good_target = self.root / "exports" / "good.txt"
        sorted_uids = [
            next(mod.uid for mod in self.valid_scan.mods if mod.mod_id == mod_id)
            for mod_id in self.valid_analysis.sort_result.order
        ]
        valid_request = ExportRequest(
            kind="server",
            destination=str(good_target),
            mods=self.valid_scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=self.valid_enabled,
            order_uids=sorted_uids,
            workshop_path=str(self.sample / "valid" / "workshop" / "108600"),
            local_path=str(self.sample / "valid" / "local" / "mods"),
        )
        outcome = export_task(valid_request)(lambda _m, _f: None, lambda: False)
        self.assertEqual(Path(outcome.path), good_target)
        self.assertEqual(good_target.read_text(encoding="utf-8"), self.valid_analysis.config_text)

    def test_preset_relative_paths_and_validation(self) -> None:
        presets = self.sample / "presets"
        valid = load_preset_file(presets / "valid.json")
        self.assertEqual(Path(valid["workshop"]), (self.sample / "valid" / "workshop" / "108600").resolve())
        self.assertEqual(Path(valid["local"]), (self.sample / "valid" / "local" / "mods").resolve())
        self.assertEqual(Path(valid["log_path"]), (self.sample / "issues" / "logs").resolve())
        self.assertEqual(valid["target_version"], "42.13.1")
        with tempfile.TemporaryDirectory(prefix="pzmm_preset_") as temp:
            dest = Path(temp) / "custom-preset.json"
            export_preset_file(dest, valid)
            loaded = load_preset_file(dest)
            self.assertEqual(loaded["target_version"], "42.13.1")
            bad = json.loads(dest.read_text(encoding="utf-8"))
            bad["target_version"] = "not-a-version"
            dest.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ExportError):
                load_preset_file(dest)

    def test_autodetect_is_best_effort_and_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_home_") as temp:
            home = Path(temp)
            (home / "Zomboid" / "mods").mkdir(parents=True)
            detected = autodetect_game_directories(home)
            self.assertEqual(Path(detected["local"]), home / "Zomboid" / "mods")
            self.assertEqual(Path(detected["zomboid_dir"]), home / "Zomboid")
            self.assertIsInstance(detected["workshop"], str)


if __name__ == "__main__":
    unittest.main(verbosity=2)
