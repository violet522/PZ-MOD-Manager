"""单机纯 ID 清单与参考清单 Diff 的核心测试。"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.exporter import (
    build_report_data,
    export_default_backup,
    export_singleplayer_manifest,
    is_game_default_txt_path,
    order_export_blockers,
    render_default_backup,
    render_singleplayer_manifest,
    server_export_blockers,
)
from core.models import ExportBlockedError, ExportError
from core.reference import (
    ModListDiff,
    ReferenceParseError,
    ReferenceSnapshot,
    diff_against_reference,
    load_reference_file,
    parse_reference_text,
    render_diff_markdown,
)
from tests.test_core import FixtureBase
from ui.workers import (
    ExportRequest,
    analysis_core,
    default_enabled_uids,
    diff_task,
    export_task,
)


class ManifestExportTests(FixtureBase):
    def _valid_analysis(self):
        scan = self.scan("valid", "42.13.1")
        enabled = default_enabled_uids(scan.mods)
        result = analysis_core(scan.mods, self.rules, enabled)
        return scan, enabled, result

    def test_rendered_manifests_follow_sort_result_order_exactly(self) -> None:
        scan, _enabled, result = self._valid_analysis()
        order = result.sort_result.order
        self.assertEqual(
            order,
            [
                "CoreFramework",
                "WeaponPack",
                "MechanicsTweaks",
                "MapExpansion",
                "ChineseAlt",
                "ChineseWeapons",
            ],
        )
        newline = render_singleplayer_manifest(scan.mods, order, "newline")
        semicolon = render_singleplayer_manifest(scan.mods, order, "semicolon")
        comma = render_singleplayer_manifest(scan.mods, order, "comma")
        self.assertEqual(newline.splitlines(), order)
        self.assertEqual(semicolon, ";".join(order))
        self.assertEqual(comma, ",".join(order))
        for text in (newline, semicolon, comma):
            self.assertNotIn("Mods=", text)
            self.assertNotIn("WorkshopItems=", text)
        # Worker 预览与独立渲染一致；首项先加载、末项最后加载。
        self.assertEqual(result.manifest_texts["newline"], newline)
        self.assertEqual(result.manifest_texts["semicolon"], semicolon)
        self.assertEqual(result.manifest_texts["comma"], comma)
        self.assertTrue(result.manifest_available)
        self.assertEqual(order[0], "CoreFramework")
        self.assertEqual(order[-1], "ChineseWeapons")
        # 顺序/ID 校验与 server config 一样严格。
        with self.assertRaises(ExportError):
            render_singleplayer_manifest(scan.mods, list(order) + ["UnknownMod"], "newline")
        with self.assertRaises(ExportError):
            render_singleplayer_manifest(scan.mods, [order[0], order[0]], "comma")
        with self.assertRaises(ExportError):
            render_singleplayer_manifest(scan.mods, order, "pipe")

    def test_worker_writes_manifest_in_three_formats_without_extra_content(self) -> None:
        scan, enabled, result = self._valid_analysis()
        order_ids = result.sort_result.order
        uid_by_id = {mod.mod_id: mod.uid for mod in scan.mods}
        order_uids = [uid_by_id[mod_id] for mod_id in order_ids]
        world = self.root / "manifest_exports"
        world.mkdir(exist_ok=True)
        for manifest_format, delimiter in (("newline", "\n"), ("semicolon", ";"), ("comma", ",")):
            with self.subTest(format=manifest_format):
                target = world / f"singleplayer-{manifest_format}.txt"
                request = ExportRequest(
                    kind="manifest",
                    destination=str(target),
                    mods=scan.mods,
                    rules=self.rules,
                    target_version="42.13.1",
                    enabled_uids=enabled,
                    order_uids=order_uids,
                    manifest_format=manifest_format,
                )
                outcome = export_task(request)(lambda _m, _f: None, lambda: False)
                self.assertEqual(outcome.kind, "manifest")
                self.assertEqual(Path(outcome.path), target)
                content = target.read_text(encoding="utf-8")
                self.assertEqual(content, delimiter.join(order_ids) + "\n")
                if delimiter == "\n":
                    self.assertEqual(content.splitlines(), order_ids)
                else:
                    self.assertEqual(content.splitlines(), [delimiter.join(order_ids)])

    def test_manifest_export_blocked_for_cycle_and_missing_require(self) -> None:
        scan = self.scan("issues", "42.13.1")
        mods_by_id = {mod.mod_id: mod for mod in scan.mods}
        # 仅启用循环依赖对：SortResult 无效，单机清单必须同时锁定。
        cyclic = [mods_by_id["LoopAlpha"].uid, mods_by_id["LoopBeta"].uid]
        cycle_analysis = analysis_core(scan.mods, self.rules, cyclic)
        self.assertFalse(cycle_analysis.sort_result.ok)
        self.assertFalse(cycle_analysis.manifest_available)
        self.assertEqual(cycle_analysis.manifest_texts, {})
        self.assertTrue(order_export_blockers(cycle_analysis.sort_result, cycle_analysis.check_result))
        # 仅启用缺必需前置的 NeedsMissing：同样锁定。
        missing = [mods_by_id["NeedsMissing"].uid]
        missing_analysis = analysis_core(scan.mods, self.rules, missing)
        self.assertFalse(missing_analysis.sort_result.ok)
        self.assertFalse(missing_analysis.manifest_available)
        self.assertEqual(missing_analysis.manifest_texts, {})
        reasons = "\n".join(order_export_blockers(missing_analysis.sort_result, missing_analysis.check_result))
        self.assertIn("CoreNotInstalled", reasons)
        # Worker 侧也不能被绕过；ExportBlockedError 在写盘前抛出。
        target = self.root / "manifest_exports" / "blocked.txt"
        request = ExportRequest(
            kind="manifest",
            destination=str(target),
            mods=scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=missing,
            order_uids=missing,
            manifest_format="newline",
        )
        with self.assertRaises(ExportBlockedError) as ctx:
            export_task(request)(lambda _m, _f: None, lambda: False)
        self.assertIn("单机清单导出已锁定", str(ctx.exception))
        self.assertIn("NeedsMissing", str(ctx.exception))
        self.assertFalse(target.exists())

    def test_manifest_gate_matches_server_for_active_and_ignored_errors(self) -> None:
        scan = self.scan("issues", "42.13.1")
        rivals = [mod for mod in scan.mods if mod.mod_id in {"RivalA", "RivalB"}]
        enabled = [mod.uid for mod in rivals]
        active = analysis_core(scan.mods, self.rules, enabled)
        self.assertTrue(active.sort_result.ok)
        self.assertFalse(active.manifest_available)
        self.assertFalse(active.config_available)
        self.assertTrue(order_export_blockers(active.sort_result, active.check_result))
        self.assertTrue(server_export_blockers(active.sort_result, active.check_result, active.config_text))
        incompatible = next(issue for issue in active.check_result.issues if issue.code == "INCOMPATIBLE_MODS")
        ignored = analysis_core(scan.mods, self.rules, enabled, ignored_keys=[incompatible.group_key])
        self.assertTrue(ignored.sort_result.ok)
        self.assertTrue(ignored.manifest_available)
        self.assertTrue(ignored.config_available)
        self.assertEqual(ignored.manifest_texts["newline"], "RivalA\nRivalB")
        self.assertEqual(ignored.manifest_texts["semicolon"], "RivalA;RivalB")
        self.assertEqual(order_export_blockers(ignored.sort_result, ignored.check_result), [])

    def test_explicit_manifest_file_export_respects_read_only_guard(self) -> None:
        _scan, _enabled, result = self._valid_analysis()
        text = result.manifest_texts["semicolon"]
        world = self.root / "manifest_exports"
        world.mkdir(exist_ok=True)
        out = world / "explicit.txt"
        export_singleplayer_manifest(out, text)
        self.assertEqual(out.read_text(encoding="utf-8"), text + "\n")
        for dangerous in (
            world / "mods.ini",
            world / "console.txt",
            self.sample / "valid" / "local" / "mods" / "MechanicsTweaks" / "singleplayer.txt",
        ):
            with self.subTest(destination=str(dangerous)):
                with self.assertRaises(ExportError):
                    export_singleplayer_manifest(
                        dangerous,
                        text,
                        [str(self.sample / "valid" / "local" / "mods")],
                    )
                self.assertFalse(dangerous.exists())


def _parse_default_backup(text: str) -> tuple[list[str], list[str]]:
    """测试辅助：按 VERSION / mods / maps 结构提取两类条目。"""
    lines = text.splitlines()
    if lines[0] != "VERSION = 1,":
        raise AssertionError("VERSION header missing")
    if "mods" not in lines or "maps" not in lines:
        raise AssertionError("mods/maps blocks missing")
    if text.count("{") != 2 or text.count("}") != 2:
        raise AssertionError("expected exactly two blocks")

    def block(name: str, key: str) -> list[str]:
        start = lines.index(name)
        if lines[start + 1] != "{":
            raise AssertionError(f"{name} block opening brace missing")
        end = lines.index("}", start + 2)
        entries: list[str] = []
        for line in lines[start + 2 : end]:
            prefix = f"    {key} = "
            if not line.startswith(prefix) or not line.endswith(","):
                raise AssertionError(f"invalid {name} entry: {line!r}")
            entries.append(line[len(prefix) : -1])
        return entries

    return block("mods", "mod"), block("maps", "map")


class DefaultBackupExportTests(FixtureBase):
    def _valid_analysis(self):
        scan = self.scan("valid", "42.13.1")
        enabled = default_enabled_uids(scan.mods)
        return scan, enabled, analysis_core(scan.mods, self.rules, enabled)

    def test_render_default_backup_standard_structure_and_map_order(self) -> None:
        scan, _enabled, result = self._valid_analysis()
        order = result.sort_result.order
        text = render_default_backup(scan.mods, order)
        mods, maps = _parse_default_backup(text)
        self.assertEqual(mods, order)
        self.assertEqual(
            maps,
            ["OverTheRiver"],
            "maps 应来自启用 MOD 的 media/maps/<文件夹>，而不是凭空生成",
        )
        self.assertTrue(text.startswith("VERSION = 1,\n\nmods\n{\n"))
        self.assertTrue(text.endswith("}\n"))
        self.assertNotIn("Mods=", text)
        self.assertNotIn("WorkshopItems=", text)
        self.assertNotIn("Muldraugh, KY", text)

        # 多个地图 MOD 时按加载顺序收集，并按文件夹名大小写不敏感去重。
        fake_mods = [
            SimpleNamespace(
                mod_id="MapEarlier",
                all_paths=[
                    "media/maps/MapB/one.lotheader",
                    "media/maps/MapA/one.lotheader",
                ],
            ),
            SimpleNamespace(
                mod_id="MapLater",
                all_paths=[
                    "media/maps/mapb/two.lotheader",
                    "media/maps/MapC/two.lotheader",
                    "media/lua/shared/NotAMap.lua",
                ],
            ),
            SimpleNamespace(mod_id="NoMap", all_paths=["media/lua/shared/NoMap.lua"]),
        ]
        mixed = render_default_backup(
            fake_mods, ["MapLater", "MapEarlier", "NoMap"]
        )
        mixed_mods, mixed_maps = _parse_default_backup(mixed)
        self.assertEqual(mixed_mods, ["MapLater", "MapEarlier", "NoMap"])
        self.assertEqual(mixed_maps, ["mapb", "MapC", "MapA"])
        # 无地图的清单仍保留空的 maps 区块。
        empty_maps, empty_list = _parse_default_backup(
            render_default_backup(fake_mods, ["NoMap"])
        )
        self.assertEqual(empty_maps, ["NoMap"])
        self.assertEqual(empty_list, [])
        # 与纯 ID 清单一样的顺序/ID 校验证。
        with self.assertRaises(ExportError):
            render_default_backup(scan.mods, list(order) + ["Unknown"])
        with self.assertRaises(ExportError):
            render_default_backup(scan.mods, [order[0], order[0]])
        bad = SimpleNamespace(mod_id="BadMap", all_paths=["media/maps/ Oops/a.lotheader"])
        with self.assertRaises(ExportError):
            render_default_backup([bad], ["BadMap"])

    def test_worker_exports_default_backup_and_blocks_hard_constraints(self) -> None:
        scan, enabled, result = self._valid_analysis()
        order_ids = result.sort_result.order
        uid_by_id = {mod.mod_id: mod.uid for mod in scan.mods}
        order_uids = [uid_by_id[mod_id] for mod_id in order_ids]
        out_dir = self.root / "default_backup_exports"
        out_dir.mkdir(exist_ok=True)
        target = out_dir / "default-backup.txt"
        request = ExportRequest(
            kind="default_backup",
            destination=str(target),
            mods=scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=enabled,
            order_uids=order_uids,
        )
        outcome = export_task(request)(lambda _m, _f: None, lambda: False)
        self.assertEqual(outcome.kind, "default_backup")
        self.assertEqual(Path(outcome.path), target)
        content = target.read_text(encoding="utf-8")
        self.assertEqual(content, render_default_backup(scan.mods, order_ids))
        mods, maps = _parse_default_backup(content)
        self.assertEqual(mods, order_ids)
        self.assertEqual(maps, ["OverTheRiver"])

        # 循环依赖与缺前置：Worker 与 Mods= 一样在写盘前拒绝。
        issue_scan = self.scan("issues", "42.13.1")
        mods_by_id = {mod.mod_id: mod for mod in issue_scan.mods}
        for label, enabled_ids in (
            ("cycle", ["LoopAlpha", "LoopBeta"]),
            ("missing", ["NeedsMissing"]),
        ):
            with self.subTest(case=label):
                enabled_uids = [mods_by_id[mod_id].uid for mod_id in enabled_ids]
                blocked_target = out_dir / f"blocked-{label}.txt"
                blocked_request = ExportRequest(
                    kind="default_backup",
                    destination=str(blocked_target),
                    mods=issue_scan.mods,
                    rules=self.rules,
                    target_version="42.13.1",
                    enabled_uids=enabled_uids,
                    order_uids=enabled_uids,
                )
                with self.assertRaises(ExportBlockedError) as ctx:
                    export_task(blocked_request)(lambda _m, _f: None, lambda: False)
                self.assertIn("default.txt 备份导出已锁定", str(ctx.exception))
                self.assertFalse(blocked_target.exists())

    def test_default_backup_gate_matches_server_for_active_and_ignored_errors(self) -> None:
        scan = self.scan("issues", "42.13.1")
        rivals = [mod for mod in scan.mods if mod.mod_id in {"RivalA", "RivalB"}]
        enabled = [mod.uid for mod in rivals]
        active = analysis_core(scan.mods, self.rules, enabled)
        self.assertTrue(active.sort_result.ok)
        self.assertFalse(active.manifest_available)
        self.assertFalse(active.config_available)
        self.assertTrue(order_export_blockers(active.sort_result, active.check_result))
        incompatible = next(
            issue for issue in active.check_result.issues if issue.code == "INCOMPATIBLE_MODS"
        )
        target = self.root / "default_backup_exports" / "rivals-backup.txt"
        target.parent.mkdir(exist_ok=True)
        blocked_request = ExportRequest(
            kind="default_backup",
            destination=str(target),
            mods=scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=enabled,
            order_uids=enabled,
        )
        with self.assertRaises(ExportBlockedError):
            export_task(blocked_request)(lambda _m, _f: None, lambda: False)
        self.assertFalse(target.exists())
        # 明确忽略该互斥 ERROR 后：与 Mods= 同步放行，生成备份写入。
        ignored = analysis_core(
            scan.mods, self.rules, enabled, ignored_keys=[incompatible.group_key]
        )
        self.assertTrue(ignored.sort_result.ok)
        self.assertEqual(ignored.check_result.error_count, 0)
        self.assertTrue(ignored.manifest_available)
        ignored_request = ExportRequest(
            kind="default_backup",
            destination=str(target),
            mods=scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=enabled,
            order_uids=enabled,
            ignored_keys=[incompatible.group_key],
        )
        export_task(ignored_request)(lambda _m, _f: None, lambda: False)
        mods, maps = _parse_default_backup(target.read_text(encoding="utf-8"))
        self.assertEqual(mods, ["RivalA", "RivalB"])
        self.assertEqual(maps, [])

    def test_default_backup_refuses_game_directory_and_protected_paths(self) -> None:
        text = render_default_backup([SimpleNamespace(mod_id="Only", all_paths=[])], ["Only"])
        game_path = self.root / "Zomboid" / "mods" / "default.txt"
        self.assertTrue(is_game_default_txt_path(game_path))
        with self.assertRaises(ExportError) as ctx:
            export_default_backup(game_path, text)
        self.assertIn("不会直接写入或覆盖游戏目录", str(ctx.exception))
        self.assertIn("Zomboid\\mods\\default.txt", str(ctx.exception))
        self.assertFalse(game_path.exists())
        # 备份目录里同样可以命名为 default.txt；只拒绝 Zomboid/mods 下的游戏原文件路径。
        backup_path = self.root / "safe-backups" / "default.txt"
        self.assertFalse(is_game_default_txt_path(backup_path))
        export_default_backup(backup_path, text)
        self.assertEqual(backup_path.read_text(encoding="utf-8"), text)
        # 继续遵守现有只读保护：MOD 根目录内与 .ini 均拒绝。
        protected_target = (
            self.sample / "valid" / "local" / "mods" / "MechanicsTweaks" / "default-backup.txt"
        )
        with self.assertRaises(ExportError):
            export_default_backup(
                protected_target,
                text,
                [str(self.sample / "valid" / "local" / "mods")],
            )
        self.assertFalse(protected_target.exists())
        with self.assertRaises(ExportError):
            export_default_backup(self.root / "backup.ini", text)
        # 直接构造真实默认路径也命中同一保护（只做判断/拒绝，不尝试写入）。
        self.assertTrue(
            is_game_default_txt_path(Path.home() / "Zomboid" / "mods" / "default.txt")
        )


class ReferenceParserAndDiffTests(FixtureBase):
    def test_manifest_formats_report_json_and_ini_parse_to_same_order(self) -> None:
        scan = self.scan("valid", "42.13.1")
        enabled = default_enabled_uids(scan.mods)
        analysis = analysis_core(scan.mods, self.rules, enabled)
        order = analysis.sort_result.order
        report = build_report_data(
            mods=scan.mods,
            rules=self.rules,
            target_version="42.13.1",
            enabled_uids=enabled,
            sort_result=analysis.sort_result,
            check_result=analysis.check_result,
            config_text=analysis.config_text,
        )
        json_snapshot = parse_reference_text(json.dumps(report, ensure_ascii=False), format_hint="json")
        self.assertEqual(json_snapshot.format, "pz-report-json")
        self.assertEqual(json_snapshot.mod_ids, order)
        self.assertEqual(json_snapshot.format_label, "PZ Mod Manager JSON 报告")

        for delimiter, expected_format in (("\n", "id-list-newline"), (";", "id-list-delimited"), (",", "id-list-delimited")):
            snapshot = parse_reference_text(delimiter.join(order))
            self.assertEqual(snapshot.mod_ids, order)
            self.assertEqual(snapshot.format, expected_format)

        ini_text = "\ufeff[Server]\r\n# comment\r\nMods=" + ";".join(order) + ";\r\nWorkshopItems=9000000001;\r\n"
        ini_snapshot = parse_reference_text(ini_text, format_hint="ini")
        self.assertEqual(ini_snapshot.format, "ini-mods")
        self.assertEqual(ini_snapshot.mod_ids, order)
        # 小型 JSON 顺序列表 / 对象也支持。
        self.assertEqual(parse_reference_text('["A", "B"]').mod_ids, ["A", "B"])
        self.assertEqual(parse_reference_text('{"order": ["A", "B"]}').mod_ids, ["A", "B"])
        self.assertEqual(
            parse_reference_text('{"mods":[{"mod_id":"A","enabled":false},{"mod_id":"B","enabled":true}]}').mod_ids,
            ["B"],
        )

    def test_reference_file_loader_reads_report_txt_and_ini_and_rejects_bad_input(self) -> None:
        world = self.root / "references"
        world.mkdir(exist_ok=True)
        ref_txt = world / "old.txt"
        ref_txt.write_text("CoreFramework;WeaponPack;MechanicsTweaks\n", encoding="utf-8")
        snapshot = load_reference_file(ref_txt)
        self.assertEqual(snapshot.mod_ids, ["CoreFramework", "WeaponPack", "MechanicsTweaks"])
        self.assertEqual(Path(snapshot.source_path), ref_txt.resolve())

        ref_ini = world / "server.ini"
        ref_ini.write_bytes(b"[Server]\r\nMods=Alpha,Beta,Gamma\r\n")
        self.assertEqual(load_reference_file(ref_ini).mod_ids, ["Alpha", "Beta", "Gamma"])
        bad_ini = world / "no-mods.ini"
        bad_ini.write_text("[Server]\nWorkshopItems=1;2\n", encoding="utf-8")
        with self.assertRaisesRegex(ReferenceParseError, "Mods="):
            load_reference_file(bad_ini)
        bad_json = world / "broken.json"
        bad_json.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ReferenceParseError):
            load_reference_file(bad_json)
        missing = world / "missing.txt"
        with self.assertRaises(ReferenceParseError):
            load_reference_file(missing)
        # 重复 ID 只保留首次出现并给出警告。
        dup = parse_reference_text("A;B;A;C;B")
        self.assertEqual(dup.mod_ids, ["A", "B", "C"])
        self.assertEqual(dup.duplicate_ids, ["A", "B"])
        self.assertTrue(dup.warnings)

    def test_diff_accurately_reports_added_removed_and_relative_order_changes(self) -> None:
        reference = ReferenceSnapshot(
            source_path="old-list.txt",
            format="id-list-newline",
            format_label="纯 ID 清单（换行分隔）",
            mod_ids=["A", "B", "C", "X"],
        )
        diff = diff_against_reference(["A", "C", "D", "B", "E"], reference)
        self.assertEqual(diff.added, ["D", "E"])
        self.assertEqual(diff.removed, ["X"])
        self.assertEqual([change.mod_id for change in diff.order_changed], ["C", "B"])
        self.assertEqual(diff.common, ["A", "C", "B"])
        self.assertFalse(diff.identical)
        mapping = {change.mod_id: change for change in diff.order_changed}
        self.assertEqual(
            (mapping["C"].reference_position, mapping["C"].current_position, mapping["C"].reference_common_position, mapping["C"].current_common_position),
            (3, 2, 3, 2),
        )
        self.assertEqual(
            (mapping["B"].reference_position, mapping["B"].current_position, mapping["B"].reference_common_position, mapping["B"].current_common_position),
            (2, 4, 2, 3),
        )
        self.assertEqual(diff.to_dict()["summary"]["order_changed"], 2)
        self.assertEqual(diff.to_dict()["summary"]["added"], 2)
        self.assertEqual(diff.to_dict()["summary"]["removed"], 1)

        markdown = render_diff_markdown(diff)
        for expected in (
            "# PZ Mod Manager 清单 Diff 摘要",
            "## 新增 MOD（当前有、参考没有，2）",
            "- `D`",
            "## 缺失 / 移除 MOD（参考有、当前没有，1）",
            "- `X`",
            "## 顺序变化（双方都有但相对先后改变，2）",
            "`C`：共同项相对位次 参考 #3 → 当前 #2",
            "`B`：共同项相对位次 参考 #2 → 当前 #3",
            "只读分析",
        ):
            self.assertIn(expected, markdown)

        # 单纯新增在头部导致共有项目的绝对位置后移，不算“顺序变化”。
        prepend = diff_against_reference(
            ["New", "A", "B"],
            ReferenceSnapshot("r", "id-list-newline", "纯 ID 清单", ["A", "B"]),
        )
        self.assertEqual(prepend.added, ["New"])
        self.assertEqual(prepend.removed, [])
        self.assertEqual(prepend.order_changed, [])
        self.assertFalse(prepend.identical)
        self.assertTrue(prepend.notes)
        # 仅移除也不影响共有项相对顺序。
        removed_only = diff_against_reference(
            ["A", "C"],
            ReferenceSnapshot("r", "id-list-newline", "纯 ID 清单", ["A", "B", "C"]),
        )
        self.assertEqual(removed_only.removed, ["B"])
        self.assertEqual(removed_only.order_changed, [])
        identical = diff_against_reference(
            ["A", "B"],
            ReferenceSnapshot("r", "id-list-newline", "纯 ID 清单", ["A", "B"]),
        )
        self.assertTrue(identical.identical)
        self.assertIn("完全一致", render_diff_markdown(identical))

    def test_diff_task_is_read_only_and_runs_in_background_worker_shape(self) -> None:
        world = self.root / "references"
        world.mkdir(exist_ok=True)
        reference_file = world / "previous.txt"
        reference_file.write_text("A;C;X", encoding="utf-8")
        before = hashlib.sha256(reference_file.read_bytes()).hexdigest()
        stat_before = reference_file.stat().st_mtime_ns
        progress: list[tuple[str, float]] = []
        result = diff_task(str(reference_file), ["A", "B", "C"])(
            lambda message, fraction: progress.append((message, fraction)),
            lambda: False,
        )
        self.assertIsInstance(result, ModListDiff)
        self.assertEqual(result.added, ["B"])
        self.assertEqual(result.removed, ["X"])
        self.assertEqual([change.mod_id for change in result.order_changed], [])
        self.assertEqual(hashlib.sha256(reference_file.read_bytes()).hexdigest(), before)
        self.assertEqual(reference_file.stat().st_mtime_ns, stat_before)
        self.assertEqual(len(progress), 3)
        self.assertEqual(progress[-1][1], 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
