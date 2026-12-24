"""Windows 多盘符 Steam 库与工坊 108600 只读探测测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.scanner import (
    _workshop_dir_info as real_workshop_dir_info,
    _windows_registry_steam_roots,
    _windows_drive_roots,
    autodetect_game_directories,
    detect_steam_workshop,
    parse_libraryfolders_vdf,
)


def _make_workshop(
    base_root: Path,
    *,
    nonempty: bool = True,
    empty_child: bool = False,
) -> Path:
    """在 base_root/steamapps/workshop/content/108600 创建测试工坊目录。"""
    workshop = base_root / "steamapps" / "workshop" / "content" / "108600"
    workshop.mkdir(parents=True, exist_ok=True)
    if nonempty:
        item = workshop / "9000000001" / "mods"
        item.mkdir(parents=True, exist_ok=True)
        (item / "mod.info").write_text("id=DetectedSteamMod\nname=Detected\n", encoding="utf-8")
    elif empty_child:
        (workshop / "empty_item").mkdir(exist_ok=True)
    return workshop


def _write_vdf(steam_root: Path, content: str) -> Path:
    path = steam_root / "steamapps" / "libraryfolders.vdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _make_workshop_with_items(base_root: Path, item_count: int) -> Path:
    """创建含指定数量非空子目录（工坊物品目录）的 108600 目录。"""
    workshop = _make_workshop(base_root, nonempty=False)
    for index in range(item_count):
        item = workshop / f"900001{index:04d}" / "mods"
        item.mkdir(parents=True, exist_ok=True)
        (item / "mod.info").write_text(
            f"id=DetectedSteamMod{index}\nname=Detected {index}\n", encoding="utf-8"
        )
    return workshop


class SteamDetectionTests(unittest.TestCase):
    def test_parse_new_and_old_vdf_with_escaped_double_backslashes(self) -> None:
        new_text = (
            '"libraryfolders"\n'
            '{\n'
            '\t"0"\n'
            '\t{\n'
            '\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n'
            '\t\t"apps"\n'
            '\t\t{\n'
            '\t\t\t"228980"\t\t"1"\n'
            '\t\t}\n'
            '\t}\n'
            '\t"1"\n'
            '\t{\n'
            '\t\t"path"\t\t"D:\\\\SteamLibrary"\n'
            '\t\t"label"\t\t""\n'
            '\t\t"apps"\n'
            '\t\t{\n'
            '\t\t\t"108600"\t\t"123456"\n'
            '\t\t}\n'
            '\t}\n'
            '}\n'
        )
        self.assertIn("D:\\\\SteamLibrary", new_text)
        parsed = parse_libraryfolders_vdf(new_text)
        self.assertEqual(len(parsed), 2)
        # apps 含 108600 的 D 库优先；双反斜杠正确还原为单个 Windows 分隔符。
        self.assertEqual(parsed[0]["path"], Path("D:\\SteamLibrary"))
        self.assertTrue(parsed[0]["apps_has_108600"])
        self.assertEqual(parsed[1]["path"], Path("C:\\Program Files (x86)\\Steam"))
        self.assertFalse(parsed[1]["apps_has_108600"])

        old_text = (
            '"LibraryFolders"\n'
            '{\n'
            '\t"TimeNextStatsReport"\t"1700000000"\n'
            '\t"ContentStatsID"\t"123456789"\n'
            '\t"1"\t"D:\\\\SteamLibrary"\n'
            '\t"2"\t"E:\\\\SteamLibrary"\n'
            '}\n'
        )
        old = parse_libraryfolders_vdf(old_text)
        self.assertEqual(
            [entry["path"] for entry in old],
            [Path("D:\\SteamLibrary"), Path("E:\\SteamLibrary")],
        )
        self.assertTrue(all(not entry["apps_has_108600"] for entry in old))
        self.assertEqual(parse_libraryfolders_vdf("this is not a vdf {{{"), [])
        self.assertEqual(parse_libraryfolders_vdf(""), [])

    def test_c_steam_body_vdf_points_to_d_library_with_double_backslashes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_multi_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            c_drive = case / "drive_C"
            d_drive = case / "drive_D"
            c_steam = c_drive / "Program Files (x86)" / "Steam"
            d_library = d_drive / "SteamLibrary"
            c_steam.mkdir(parents=True)
            # C 盘 Steam 本体下有一个空的 108600 残留；D 盘库有真实内容。
            empty_c = _make_workshop(c_steam, nonempty=False)
            d_workshop = _make_workshop(d_library, nonempty=True)
            self.assertTrue(empty_c.is_dir())
            escaped_d = str(d_library).replace("\\", "\\\\")
            escaped_c = str(c_steam).replace("\\", "\\\\")
            _write_vdf(
                c_steam,
                '"libraryfolders"\n{\n'
                f'\t"0" {{ "path" "{escaped_c}" "apps" {{ "228980" "1" }} }}\n'
                f'\t"1" {{ "path" "{escaped_d}" "apps" {{ "108600" "123456" }} }}\n'
                "}\n",
            )
            info = detect_steam_workshop(
                home=home,
                registry_roots=[c_steam],
                default_steam_roots=[],
                drive_roots=[c_drive, d_drive],
            )
            self.assertEqual(info["workshop"], str(d_workshop))
            self.assertEqual(info["source"], "libraryfolders.vdf")
            self.assertEqual(Path(info["steam_root"]), c_steam)
            self.assertIn("libraryfolders.vdf", info["source_detail"])
            self.assertIn("apps 含 108600", info["source_detail"])
            self.assertEqual(Path(info["vdf_path"]), c_steam / "steamapps" / "libraryfolders.vdf")
            # apps 含 108600 的 D 库优先；D 是非空有效目录（C 的空残留被跳过，
            # 该场景在 fallback / 旧格式测试中另有明确断言）。
            d_report = next(
                item for item in info["candidates"] if Path(item["path"]) == d_workshop
            )
            self.assertTrue(d_report["nonempty"])
            self.assertTrue(d_report["apps_has_108600"])

    def test_vdf_without_apps_108600_still_checks_and_uses_secondary_library(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_noapps_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            c_steam = case / "C" / "Steam"
            d_library = case / "D" / "SteamLibrary"
            c_steam.mkdir(parents=True)
            _make_workshop(c_steam, nonempty=False)
            d_workshop = _make_workshop(d_library, nonempty=True)
            escaped = str(d_library).replace("\\", "\\\\")
            escaped_c = str(c_steam).replace("\\", "\\\\")
            _write_vdf(
                c_steam,
                '"libraryfolders"\n{\n'
                f'\t"0" {{ "path" "{escaped_c}" "apps" {{ "228980" "1" }} }}\n'
                f'\t"1" {{ "path" "{escaped}" "label" "" }}\n'
                "}\n",
            )
            info = detect_steam_workshop(
                home=home,
                registry_roots=[c_steam],
                default_steam_roots=[],
                drive_roots=[],
            )
            self.assertEqual(info["workshop"], str(d_workshop))
            self.assertEqual(info["source"], "libraryfolders.vdf")
            self.assertNotIn("apps 含 108600", info["source_detail"])

    def test_missing_or_corrupt_vdf_falls_back_to_drive_scan_skipping_empty_c(self) -> None:
        for variant in ("missing", "corrupt"):
            with self.subTest(variant=variant):
                with tempfile.TemporaryDirectory(prefix="pzmm_steam_fallback_") as temp:
                    case = Path(temp)
                    home = case / "home"
                    home.mkdir()
                    c_drive = case / "drive_C"
                    d_drive = case / "drive_D"
                    c_steam = c_drive / "Program Files (x86)" / "Steam"
                    c_steam.mkdir(parents=True)
                    # C 盘有空的 108600 残留；D 盘 SteamLibrary 有真实 108600。
                    empty_c = _make_workshop(c_drive / "SteamLibrary", nonempty=False)
                    d_workshop = _make_workshop(d_drive / "SteamLibrary", nonempty=True)
                    if variant == "corrupt":
                        _write_vdf(c_steam, '"libraryfolders" {{{ "1" { "path" "unterminated')
                    info = detect_steam_workshop(
                        home=home,
                        registry_roots=[c_steam],
                        default_steam_roots=[],
                        drive_roots=[c_drive, d_drive],
                    )
                    self.assertEqual(info["workshop"], str(d_workshop))
                    self.assertEqual(info["source"], "drive_fallback")
                    self.assertIn("盘符兜底", info["source_detail"])
                    self.assertEqual(Path(info["steam_root"]), d_drive)
                    empty_report = next(
                        item for item in info["candidates"] if Path(item["path"]) == empty_c
                    )
                    self.assertTrue(empty_report["exists"])
                    self.assertFalse(empty_report["nonempty"])
                    self.assertTrue(
                        any(
                            Path(item["path"]) == d_workshop and item["nonempty"]
                            for item in info["candidates"]
                        )
                    )

    def test_old_vdf_numeric_mapping_and_explicit_empty_c_residual_prefers_d(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_old_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            c_steam = case / "C" / "Steam"
            d_library = case / "D" / "SteamLibrary"
            c_steam.mkdir(parents=True)
            empty_c = _make_workshop(c_steam, nonempty=False, empty_child=True)
            d_workshop = _make_workshop(d_library, nonempty=True)
            escaped_d = str(d_library).replace("\\", "\\\\")
            escaped_c = str(c_steam).replace("\\", "\\\\")
            _write_vdf(
                c_steam,
                '"LibraryFolders"\n{\n'
                '\t"TimeNextStatsReport"\t"1700000000"\n'
                f'\t"1"\t"{escaped_c}"\n'
                f'\t"2"\t"{escaped_d}"\n'
                "}\n",
            )
            info = detect_steam_workshop(
                home=home,
                registry_roots=[c_steam],
                default_steam_roots=[],
                drive_roots=[],
            )
            self.assertEqual(info["workshop"], str(d_workshop))
            self.assertEqual(info["source"], "libraryfolders.vdf")
            empty_report = next(
                item for item in info["candidates"] if Path(item["path"]) == empty_c
            )
            self.assertTrue(empty_report["exists"])
            self.assertFalse(empty_report["nonempty"])

    def test_registry_roots_priority_error_tolerance_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_roots_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            registry_root = case / "registry_steam"
            default_root = case / "default_steam"
            home_root = home / ".steam" / "steam"
            for root in (registry_root, default_root, home_root):
                root.mkdir(parents=True, exist_ok=True)
                _make_workshop(root, nonempty=True)
            info = detect_steam_workshop(
                home=home,
                registry_roots=[registry_root],
                default_steam_roots=[default_root],
                drive_roots=[],
            )
            self.assertEqual(info["workshop"], str(registry_root / "steamapps" / "workshop" / "content" / "108600"))
            self.assertEqual(info["source"], "registry")
            self.assertIn("注册表", info["source_detail"])

            def broken_registry():
                raise PermissionError("registry access denied")

            info = detect_steam_workshop(
                home=home,
                registry_reader=broken_registry,
                default_steam_roots=[default_root],
                drive_roots=[],
            )
            self.assertEqual(
                info["workshop"],
                str(default_root / "steamapps" / "workshop" / "content" / "108600"),
            )
            self.assertEqual(info["source"], "default-steam-root")

            info = detect_steam_workshop(
                home=home,
                registry_reader=broken_registry,
                default_steam_roots=[],
                drive_roots=[],
            )
            self.assertEqual(
                info["workshop"],
                str(home_root / "steamapps" / "workshop" / "content" / "108600"),
            )
            self.assertEqual(info["source"], "home-steam-root")

            # 路径去重/规范化：同一根以不同斜杠形式出现在注册表与默认列表，只算一个。
            info = detect_steam_workshop(
                home=home,
                registry_roots=[str(registry_root).replace("\\", "/")],
                default_steam_roots=[registry_root],
                drive_roots=[],
            )
            registry_candidates = [
                item for item in info["candidates"] if Path(item["path"]) == registry_root / "steamapps" / "workshop" / "content" / "108600"
            ]
            self.assertEqual(len(registry_candidates), 1)

    def test_not_found_returns_empty_and_source(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_none_") as temp:
            home = Path(temp) / "home"
            home.mkdir()
            info = detect_steam_workshop(
                home=home,
                registry_roots=[],
                default_steam_roots=[],
                drive_roots=[],
            )
            self.assertEqual(info["workshop"], "")
            self.assertEqual(info["source"], "not-found")
            self.assertIn("未找到", info["source_detail"])

    def test_autodetect_game_directories_exposes_workshop_source_and_uses_secondary_drive(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_autodetect_drive_") as temp:
            case = Path(temp)
            home = case / "home"
            (home / "Zomboid" / "mods").mkdir(parents=True)
            c_drive = case / "drive_C"
            d_drive = case / "drive_D"
            c_steam = c_drive / "Steam"
            c_steam.mkdir(parents=True)
            d_workshop = _make_workshop(d_drive / "SteamLibrary", nonempty=True)
            detected = autodetect_game_directories(
                home,
                registry_roots=[c_steam],
                default_steam_roots=[],
                drive_roots=[c_drive, d_drive],
            )
            self.assertEqual(detected["workshop"], str(d_workshop))
            self.assertEqual(detected["workshop_source"], "drive_fallback")
            self.assertIn("盘符兜底", detected["workshop_detail"])
            self.assertEqual(Path(detected["steam_root"]), d_drive)
            self.assertEqual(Path(detected["local"]), home / "Zomboid" / "mods")
            self.assertEqual(detected["game_version"], "")

    @unittest.skipUnless(os.name == "nt", "Windows registry probe")
    def test_windows_registry_helper_reads_keys_and_swallows_errors(self) -> None:
        class _FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def fake_open_key(hive, subkey, _reserved, _access):
            if hive == 1 and subkey == r"Software\Valve\Steam":
                return _FakeKey()
            raise PermissionError("denied")

        def fake_query(key, name):
            if name == "SteamPath":
                return ("  C:/FakeSteam  ", 1)
            raise OSError("no value")

        fake_winreg = types.SimpleNamespace(
            HKEY_CURRENT_USER=1,
            HKEY_LOCAL_MACHINE=2,
            KEY_READ=1,
            OpenKey=fake_open_key,
            QueryValueEx=fake_query,
        )
        with patch.dict(sys.modules, {"winreg": fake_winreg}):
            roots = _windows_registry_steam_roots()
        self.assertEqual(roots, [Path("C:/FakeSteam")])

    def test_multiple_nonempty_library_candidates_prefers_most_subdirectories(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_best_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            c_steam = case / "C" / "Steam"
            d_library = case / "D" / "SteamLibrary"
            # C 盘（注册表根）有 1 个工坊项；D 盘（VDF 库，apps 未记录 108600）有 3 个。
            c_workshop = _make_workshop_with_items(c_steam, 1)
            d_workshop = _make_workshop_with_items(d_library, 3)
            escaped_d = str(d_library).replace("\\", "\\\\")
            _write_vdf(
                c_steam,
                '"libraryfolders"\n{\n'
                f'\t"0" {{ "path" "{escaped_d}" "label" "" }}\n'
                "}\n",
            )
            info = detect_steam_workshop(
                home=home,
                registry_roots=[c_steam],
                default_steam_roots=[],
                drive_roots=[],
            )
            self.assertEqual(info["workshop"], str(d_workshop))
            self.assertEqual(info["source"], "libraryfolders.vdf")
            self.assertEqual(info["subdir_count"], 3)
            self.assertEqual(len(info["matches"]), 2)
            self.assertEqual(info["matches"][0]["path"], str(d_workshop))
            self.assertTrue(info["matches"][0]["selected"])
            self.assertEqual(info["matches"][0]["subdir_count"], 3)
            self.assertFalse(info["matches"][0]["apps_has_108600"])
            self.assertEqual(info["matches"][1]["path"], str(c_workshop))
            self.assertFalse(info["matches"][1]["selected"])
            self.assertEqual(info["matches"][1]["subdir_count"], 1)
            self.assertTrue(
                {str(c_workshop), str(d_workshop)}.issubset(
                    {item["path"] for item in info["candidates"]}
                )
            )

    def test_drive_fallback_prefers_candidate_with_most_subdirectories(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_best_drive_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            c_drive = case / "drive_C"
            d_drive = case / "drive_D"
            e_drive = case / "drive_E"
            c_workshop = _make_workshop_with_items(
                c_drive / "SteamLibrary", 1
            )
            d_workshop = _make_workshop_with_items(
                d_drive / "SteamLibrary", 2
            )
            e_workshop = _make_workshop_with_items(
                e_drive / "SteamLibrary", 4
            )
            info = detect_steam_workshop(
                home=home,
                registry_roots=[],
                default_steam_roots=[],
                drive_roots=[c_drive, d_drive, e_drive],
            )
            self.assertEqual(info["workshop"], str(e_workshop))
            self.assertEqual(info["source"], "drive_fallback")
            self.assertEqual(info["subdir_count"], 4)
            self.assertEqual(len(info["matches"]), 3)
            self.assertEqual(
                [entry["path"] for entry in info["matches"]],
                [str(e_workshop), str(d_workshop), str(c_workshop)],
            )
            self.assertEqual(
                [entry["selected"] for entry in info["matches"]],
                [True, False, False],
            )
            self.assertIn("盘符兜底", info["source_detail"])

    def test_drive_fallback_checks_all_required_templates_and_optional_root(self) -> None:
        templates = (
            ("SteamLibrary",),
            ("Steam",),
            ("Games", "Steam"),
            ("Games", "SteamLibrary"),
            ("Program Files (x86)", "Steam"),
            ("Program Files", "Steam"),
            (),  # optional <drive>\steamapps\workshop\content\108600
        )
        for parts in templates:
            with self.subTest(parts=parts or ("<drive root>",)):
                with tempfile.TemporaryDirectory(prefix="pzmm_steam_tpl_") as temp:
                    case = Path(temp)
                    home = case / "home"
                    home.mkdir()
                    drive = case / "drive_X"
                    base = drive.joinpath(*parts)
                    workshop = _make_workshop_with_items(base, 1)
                    # 同一盘符以不同斜杠/重复形式注入，只检查一次候选。
                    info = detect_steam_workshop(
                        home=home,
                        registry_roots=[],
                        default_steam_roots=[],
                        drive_roots=[
                            drive,
                            str(drive).replace("\\", "/"),
                            drive,
                        ],
                    )
                    self.assertEqual(info["workshop"], str(workshop))
                    self.assertEqual(info["source"], "drive_fallback")
                    self.assertEqual(
                        sum(
                            1
                            for item in info["candidates"]
                            if Path(item["path"]) == workshop
                        ),
                        1,
                    )
                    self.assertEqual(info["workshop"], info["matches"][0]["path"])
                    self.assertTrue(info["matches"][0]["selected"])

    def test_candidate_dedup_between_library_and_drive_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_steam_dedup_") as temp:
            case = Path(temp)
            home = case / "home"
            home.mkdir()
            c_drive = case / "drive_C"
            d_drive = case / "drive_D"
            c_library = c_drive / "SteamLibrary"
            empty_c = _make_workshop(c_library, nonempty=False)
            d_workshop = _make_workshop_with_items(d_drive / "SteamLibrary", 1)
            info = detect_steam_workshop(
                home=home,
                registry_roots=[c_library],
                default_steam_roots=[],
                drive_roots=[c_drive, d_drive],
            )
            self.assertEqual(info["workshop"], str(d_workshop))
            self.assertEqual(info["source"], "drive_fallback")
            # 同一个空 C 候选既来自注册表库也来自盘符模板，仅检查/记录一次。
            self.assertEqual(
                sum(
                    1
                    for item in info["candidates"]
                    if Path(item["path"]) == empty_c
                ),
                1,
            )

    def test_permission_and_oserror_on_drive_candidates_are_skipped(self) -> None:
        for error in (PermissionError("access denied"), OSError(21, "drive not ready")):
            with self.subTest(error=type(error).__name__):
                with tempfile.TemporaryDirectory(prefix="pzmm_steam_denied_") as temp:
                    case = Path(temp)
                    home = case / "home"
                    home.mkdir()
                    bad_drive = case / "drive_BAD"
                    good_drive = case / "drive_GOOD"
                    good_steam = good_drive / "Steam"
                    good_steam.mkdir(parents=True)
                    good_workshop = _make_workshop_with_items(good_steam, 2)
                    bad_prefix = str(bad_drive).casefold()

                    def flaky_probe(path: Path):
                        if str(path).casefold().startswith(bad_prefix):
                            raise error
                        return real_workshop_dir_info(path)

                    with patch(
                        "core.scanner._workshop_dir_info", side_effect=flaky_probe
                    ):
                        info = detect_steam_workshop(
                            home=home,
                            registry_roots=[bad_drive / "Steam"],
                            default_steam_roots=[],
                            drive_roots=[bad_drive, good_drive],
                        )
                    self.assertEqual(info["workshop"], str(good_workshop))
                    self.assertEqual(info["source"], "drive_fallback")
                    bad_reports = [
                        item
                        for item in info["candidates"]
                        if str(item["path"]).casefold().startswith(bad_prefix)
                    ]
                    self.assertGreater(len(bad_reports), 0)
                    self.assertTrue(
                        all(
                            not item["nonempty"]
                            and type(error).__name__ in item["error"]
                            for item in bad_reports
                        )
                    )

    @unittest.skipUnless(os.name == "nt", "Windows drive enumeration")
    def test_windows_drive_enumeration_skips_missing_and_permission_denied_drives(self) -> None:
        mask = (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)  # C:, D:, E:, F:
        real_exists = Path.exists

        def fake_exists(self: Path) -> bool:
            text = str(self).upper()
            if text == "C:\\":
                return False
            if text == "D:\\":
                return True
            if text == "E:\\":
                raise PermissionError("simulated inaccessible drive")
            if text == "F:\\":
                return True
            return real_exists(self)

        with patch(
            "ctypes.windll.kernel32.GetLogicalDrives", return_value=mask
        ), patch.object(Path, "exists", fake_exists):
            roots = _windows_drive_roots()
        self.assertEqual(roots, [Path("D:/"), Path("F:/")])

        # GetLogicalDrives 不可用时回退到 C–Z 逐盘存在性检查（异常盘安全跳过）。
        with patch(
            "ctypes.windll.kernel32.GetLogicalDrives",
            side_effect=OSError("kernel32 unavailable"),
        ), patch.object(Path, "exists", fake_exists):
            roots = _windows_drive_roots()
        self.assertEqual(roots, [Path("D:/"), Path("F:/")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
