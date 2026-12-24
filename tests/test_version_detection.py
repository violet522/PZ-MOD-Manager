"""只读自动读取 Project Zomboid 版本号的单元测试。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.scanner import (
    autodetect_game_directories,
    autodetect_game_version,
    normalize_version_text,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class GameVersionDetectionTests(unittest.TestCase):
    def test_console_and_coop_console_headers_are_parsed_and_normalized(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_console_") as temp:
            home = Path(temp)
            console = home / "Zomboid" / "console.txt"
            _write(
                console,
                "LOG  : General , 1733847878030> -----LOG : General , 1733847878031> "
                "version=41.78.16 demo=false\n"
                "LOG  : General , 1733847878032> LightingFPS set to 15\n",
            )
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "41.78.16")
            self.assertIn("console.txt", info["source"])
            self.assertEqual(Path(info["source_path"]), console)
            self.assertEqual(normalize_version_text(info["version"]), "41.78.16")
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_coop_") as temp:
            home = Path(temp)
            coop = home / "Zomboid" / "coop-console.txt"
            _write(
                coop,
                "LOG  : General , 1700000000000> version=42.13.1 demo=false\n"
                "server name is \"coop\"\n",
            )
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.13.1")
            self.assertIn("coop-console.txt", info["source"])
            self.assertEqual(Path(info["source_path"]), coop)
            self.assertEqual(normalize_version_text(info["version"]), "42.13.1")

    def test_explicit_log_path_has_priority_and_can_be_a_file_or_directory(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_explicit_") as temp:
            home = Path(temp) / "home"
            _write(
                home / "Zomboid" / "console.txt",
                "version=41.78.16 demo=false\n",
            )
            external_log = Path(temp) / "other-logs" / "console.txt"
            _write(external_log, "LOG Header\nversion=42.0.0 demo=false\n")
            self.assertEqual(
                autodetect_game_version(home, log_path=str(external_log))["version"],
                "42.0.0",
            )
            directory = external_log.parent
            self.assertEqual(
                autodetect_game_version(home, log_path=str(directory))["version"],
                "42.0.0",
            )
            # 用户目录的 console.txt 仍作为默认来源被识别。
            self.assertEqual(autodetect_game_version(home)["version"], "41.78.16")

    def test_user_version_marker_and_install_version_marker(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_user_") as temp:
            home = Path(temp)
            marker = home / "Zomboid" / "version.txt"
            _write(marker, "42.20.3\n")
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.20.3")
            self.assertEqual(info["source"], "Zomboid/version.txt")
            self.assertEqual(Path(info["source_path"]), marker)
            self.assertEqual(normalize_version_text(info["version"]), "42.20.3")

        with tempfile.TemporaryDirectory(prefix="pzmm_ver_install_") as temp:
            home = Path(temp)
            _write(home / "Zomboid" / "mods" / ".keep", "")
            install = (
                home
                / ".steam"
                / "steam"
                / "steamapps"
                / "common"
                / "ProjectZomboid"
            )
            _write(install / "version.txt", "version=42.13.1\n")
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.13.1")
            self.assertIn("ProjectZomboid/version.txt", info["source"])
            self.assertEqual(Path(info["source_path"]), install / "version.txt")
            # 安装目录的 JSON 版本标识也能识别（只读 JSON 字段，不整段猜数字）。
            info_json = autodetect_game_version(home, install_roots=[install])
            self.assertEqual(info_json["version"], "42.13.1")
            (install / "version.txt").unlink()
            _write(
                install / "ProjectZomboid64.json",
                '{"mainClass": "zombie.GameWindow", "version": "42.13.1", "java": 17}',
            )
            info_json = autodetect_game_version(home)
            self.assertEqual(info_json["version"], "42.13.1")
            self.assertIn("ProjectZomboid64.json", info_json["source"])

    def test_appmanifest_auxiliary_installdir_and_buildid_is_not_a_version(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_acf_") as temp:
            home = Path(temp)
            steamapps = home / ".steam" / "steam" / "steamapps"
            manifest = steamapps / "appmanifest_108600.acf"
            _write(
                manifest,
                '"AppState"\n{\n'
                '\t"appid"\t\t"108600"\n'
                '\t"name"\t\t"Project Zomboid"\n'
                '\t"buildid"\t\t"17345678"\n'
                '\t"installdir"\t\t"ProjectZomboid"\n'
                "}\n",
            )
            # 只有 buildid 时不能把它误当游戏版本。
            self.assertEqual(autodetect_game_version(home)["version"], "")
            install = steamapps / "common" / "ProjectZomboid"
            _write(install / "version.txt", "42.13.1\n")
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.13.1")
            self.assertIn("ProjectZomboid/version.txt", info["source"])
            # manifest 中显式版本字段可作辅助；没有字段时静默跳过。
            (install / "version.txt").unlink()
            _write(
                manifest,
                '"AppState"\n{\n'
                '\t"appid"\t\t"108600"\n'
                '\t"buildid"\t\t"17345678"\n'
                '\t"version"\t\t"42.13.1"\n'
                '\t"installdir"\t\t"ProjectZomboid"\n'
                "}\n",
            )
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.13.1")
            self.assertEqual(info["source"], "appmanifest_108600.acf")
            # 删除 manifest 后，没有安装版本标记则继续静默返回空。
            manifest.unlink()
            self.assertEqual(autodetect_game_version(home)["version"], "")

    def test_unrelated_or_invalid_versions_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_invalid_") as temp:
            home = Path(temp)
            console = home / "Zomboid" / "console.txt"
            _write(
                console,
                "LOG  : General > java.version=1.8.0_411\n"
                "LOG  : General > version=0.2.0 demo=false\n"
                "LOG  : General > old versionNumber=IWBUMS - 35.17b demo=false\n"
                "LOG  : General > version=b42.13.1 demo=false\n",
            )
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.13.1")
            self.assertEqual(normalize_version_text(info["version"]), "42.13.1")
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_none_") as temp:
            home = Path(temp)
            _write(home / "Zomboid" / "console.txt", "version=0.1.0\njava=17\n")
            self.assertEqual(autodetect_game_version(home)["version"], "")
            _write(home / "Zomboid" / "version.txt", "not a game version\n")
            self.assertEqual(autodetect_game_version(home)["version"], "")
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_corrupt_") as temp:
            home = Path(temp)
            corrupt = home / "Zomboid" / "console.txt"
            corrupt.parent.mkdir(parents=True)
            corrupt.write_bytes(b"\xff\xfe\x00\x00broken\x00" + bytes(range(128)))
            info = autodetect_game_version(home)
            self.assertEqual(set(info), {"version", "source", "source_path"})
            self.assertEqual(info["version"], "")

    def test_autodetect_directories_includes_version_fields_and_never_raises(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_dirs_") as temp:
            home = Path(temp)
            (home / "Zomboid" / "mods").mkdir(parents=True)
            _write(home / "Zomboid" / "version.txt", "42.20.3\n")
            detected = autodetect_game_directories(home)
            self.assertEqual(detected["local"], str(home / "Zomboid" / "mods"))
            self.assertEqual(detected["game_version"], "42.20.3")
            self.assertIn("version.txt", detected["game_version_source"])
            self.assertEqual(
                Path(detected["game_version_path"]),
                home / "Zomboid" / "version.txt",
            )
            self.assertIsInstance(detected["workshop"], str)
            self.assertEqual(normalize_version_text(detected["game_version"]), "42.20.3")
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_dirs_empty_") as temp:
            home = Path(temp)
            (home / "Zomboid" / "mods").mkdir(parents=True)
            detected = autodetect_game_directories(home)
            self.assertEqual(detected["game_version"], "")
            self.assertEqual(detected["game_version_source"], "")
            self.assertEqual(detected["game_version_path"], "")

    def test_logs_coop_console_and_secondary_library_appmanifest_are_read_only(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_ver_logs_coop_") as temp:
            home = Path(temp)
            coop = home / "Zomboid" / "Logs" / "coop-console.txt"
            _write(coop, "LOG  : General , 1700000000000> version=42.13.1 demo=false\n")
            before = coop.read_bytes()
            info = autodetect_game_version(home)
            self.assertEqual(info["version"], "42.13.1")
            self.assertIn("coop-console.txt", info["source"])
            self.assertEqual(Path(info["source_path"]), coop)
            self.assertEqual(coop.read_bytes(), before)

        with tempfile.TemporaryDirectory(prefix="pzmm_ver_vdf_manifest_") as temp:
            case = Path(temp)
            home = case / "home"
            (home / "Zomboid" / "mods").mkdir(parents=True)
            c_steam = home / ".steam" / "steam"
            d_library = case / "D" / "SteamLibrary"
            manifest = d_library / "steamapps" / "appmanifest_108600.acf"
            _write(
                manifest,
                '"AppState"\n{\n'
                '\t"appid"\t\t"108600"\n'
                '\t"buildid"\t\t"999999"\n'
                '\t"version"\t\t"42.20.2"\n'
                '\t"installdir"\t\t"ProjectZomboid"\n'
                "}\n",
            )
            escaped_library = str(d_library).replace("\\", "\\\\")
            _write(
                c_steam / "steamapps" / "libraryfolders.vdf",
                '"libraryfolders"\n{\n'
                f'\t"1" {{ "path" "{escaped_library}" "apps" {{ "108600" "1" }} }}\n'
                "}\n",
            )
            before = manifest.read_bytes()
            info = autodetect_game_version(home)
            # 副盘库通过 VDF 发现后，读取其 appmanifest 的显式 version 字段（不把 buildid 当版本）。
            self.assertEqual(info["version"], "42.20.2")
            self.assertEqual(info["source"], "appmanifest_108600.acf")
            self.assertEqual(Path(info["source_path"]), manifest)
            self.assertEqual(manifest.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
