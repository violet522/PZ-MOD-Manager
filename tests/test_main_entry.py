"""入口辅助测试：冻结版外部规则优先、Qt 参数与跨平台字体回退。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import main


class MainEntryHelpersTests(unittest.TestCase):
    def test_frozen_rules_prefer_sibling_then_fallback_to_bundled(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_rules_") as temp:
            base = Path(temp)
            executable = base / "bundle" / "PZModManager.exe"
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"fake exe")
            bundled = base / "bundle" / "_internal" / "rules.json"
            bundled.parent.mkdir(parents=True)
            bundled.write_text('{"bundled": true}', encoding="utf-8")
            external = executable.parent / "rules.json"

            # 冻结版：exe 同级 rules.json 尚不存在时先回退到随包内置规则。
            self.assertEqual(
                main.default_rules_path(
                    frozen=True, executable=executable, resource_fallback=bundled
                ),
                bundled,
            )
            external.write_text('{"external": true}', encoding="utf-8")
            # 同级文件出现后优先于内置规则。
            self.assertEqual(
                main.default_rules_path(
                    frozen=True, executable=executable, resource_fallback=bundled
                ),
                external,
            )
            # 非同级的其他位置不算；删除后回退到 resource_root()/rules.json。
            nested = executable.parent / "config" / "rules.json"
            nested.parent.mkdir()
            nested.write_text('{"nested": true}', encoding="utf-8")
            external.unlink()
            self.assertEqual(
                main.default_rules_path(
                    frozen=True, executable=executable, resource_fallback=bundled
                ),
                bundled,
            )
            # 源码运行不读取 exe 同级文件（这里 exe 目录只是模拟目录）。
            self.assertEqual(
                main.default_rules_path(
                    frozen=False, executable=executable, resource_fallback=bundled
                ),
                bundled,
            )
            # 连内置文件都不存在时仍返回回退路径，由后台 load_rules 生成可读错误。
            missing_fallback = base / "missing-rules.json"
            self.assertEqual(
                main.default_rules_path(
                    frozen=True, executable=executable, resource_fallback=missing_fallback
                ),
                missing_fallback,
            )

    def test_frozen_detection_uses_sys_executable_when_not_injected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pzmm_rules_sys_") as temp:
            base = Path(temp)
            executable = base / "PZModManager.exe"
            executable.write_bytes(b"fake")
            fallback = base / "_internal" / "rules.json"
            fallback.parent.mkdir()
            fallback.write_text("{}", encoding="utf-8")
            external = base / "rules.json"
            external.write_text("{}", encoding="utf-8")
            old_frozen = getattr(sys, "frozen", None)
            old_executable = sys.executable
            try:
                sys.frozen = True  # type: ignore[attr-defined]
                sys.executable = str(executable)
                self.assertEqual(
                    main.default_rules_path(resource_fallback=fallback), external
                )
            finally:
                sys.executable = old_executable
                if old_frozen is None:
                    delattr(sys, "frozen")
                else:
                    sys.frozen = old_frozen  # type: ignore[attr-defined]

    def test_qt_argv_only_forwards_program_name(self) -> None:
        self.assertEqual(
            main.qt_argv(["PZModManager.exe", "--workshop", "C:/x", "--auto-scan"]),
            ["PZModManager.exe"],
        )
        self.assertEqual(main.qt_argv(["PZModManager.exe"]), ["PZModManager.exe"])
        self.assertEqual(main.qt_argv([]), ["PZModManager"])
        self.assertEqual(main.qt_argv([""]), ["PZModManager"])
        # 不修改传入列表。
        source = ["app", "--rules", "x.json"]
        self.assertEqual(main.qt_argv(source), ["app"])
        self.assertEqual(source, ["app", "--rules", "x.json"])

    def test_ui_font_selection_follows_platform_candidate_order(self) -> None:
        self.assertEqual(
            main.pick_ui_font_family(["Segoe UI", "Microsoft YaHei UI", "Arial"]),
            "Microsoft YaHei UI",
        )
        self.assertEqual(
            main.pick_ui_font_family(["Arial", "PingFang SC"]), "PingFang SC"
        )
        self.assertEqual(
            main.pick_ui_font_family(["DejaVu Sans", "Arial"]), "DejaVu Sans"
        )
        self.assertEqual(
            main.pick_ui_font_family(["Noto Sans CJK SC", "Unknown"]),
            "Noto Sans CJK SC",
        )
        self.assertIsNone(main.pick_ui_font_family(["Some Other Font", ""]))
        self.assertIsNone(main.pick_ui_font_family([]))
        # 字体名大小写不同也能命中，返回系统实际注册名。
        self.assertEqual(
            main.pick_ui_font_family(["microsoft yahei ui"]), "microsoft yahei ui"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
