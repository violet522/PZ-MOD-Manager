"""生成 PZ Mod Manager 的合成测试数据（不包含任何真实工坊内容）。

用法::

    python tests/generate_mock_mods.py --output sample_data --scenario all

场景：

* ``valid``  ：硬约束可满足的完整排序演示，包含跨来源依赖、反向层约束与纯翻译文件重叠；
* ``issues`` ：循环依赖、缺少硬前置、缺失可选顺序目标（仅 INFO）、互斥、高风险覆盖、地图重叠、重复 ID
  （两个重复副本还提供内容不同的同路径文件，用于验证“覆盖胜负/排名不确定”提示）；
* ``b42``    ：common / 42 / 42.13 / 42.25 多层目录、旧结构回退与未来版本层。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Iterable, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _write_bytes(path: Path, content: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(content)


def _info_text(
    mod_id: str,
    name: str,
    *,
    description: str = "Synthetic fixture for PZ Mod Manager tests.",
    authors: str = "PZ Mod Lab",
    version: str = "1.0.0",
    require: Sequence[str] = (),
    after: Sequence[str] = (),
    before: Sequence[str] = (),
    incompatible: Sequence[str] = (),
) -> str:
    lines = [
        f"name={name}",
        f"id={mod_id}",
        f"description={description}",
        f"authors={authors}",
        f"version={version}",
    ]
    if require:
        lines.append("require=" + ",".join(require))
    if after:
        lines.append("loadModAfter=" + ",".join(after))
    if before:
        lines.append("loadModBefore=" + ",".join(before))
    if incompatible:
        lines.append("incompatible=" + ",".join(incompatible))
    return "\n".join(lines) + "\n"


def _write_mod(
    root: Path,
    mod_id: str,
    name: str,
    files: Mapping[str, bytes | str],
    *,
    description: str = "Synthetic fixture for PZ Mod Manager tests.",
    version: str = "1.0.0",
    require: Sequence[str] = (),
    after: Sequence[str] = (),
    before: Sequence[str] = (),
    incompatible: Sequence[str] = (),
    with_info: bool = True,
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    if with_info:
        _write_bytes(
            root / "mod.info",
            _info_text(
                mod_id,
                name,
                description=description,
                version=version,
                require=require,
                after=after,
                before=before,
                incompatible=incompatible,
            ),
        )
    for relative, content in files.items():
        _write_bytes(root / relative, content)


def _workshop_mod(root: Path, workshop_id: str, folder: str) -> Path:
    return root / "workshop" / "108600" / workshop_id / "mods" / folder


def _local_mod(root: Path, folder: str) -> Path:
    return root / "local" / "mods" / folder


def _build_valid(base: Path) -> None:
    core = _workshop_mod(base, "9000000001", "CoreFramework")
    _write_mod(
        core,
        "CoreFramework",
        "Core Framework Library",
        {
            "media/lua/shared/lib/core.lua": (
                "-- CoreFramework fixture\nCore = Core or {}\n"
                "function Core.version() return '1.0.0' end\n"
            ),
            "media/lua/shared/api/registry.lua": (
                "CoreRegistry = CoreRegistry or {}\n"
                "function CoreRegistry.register(name) return name end\n"
            ),
            "README.md": "# Core Framework Library\nSynthetic fixture.\n",
            "poster.png": b"PNG-NOT-A-REAL-IMAGE\x00\x01",
        },
        description="Shared framework with lib/ and api/ paths.",
    )

    weapons = _workshop_mod(base, "9000000002", "WeaponPack")
    _write_mod(
        weapons,
        "WeaponPack",
        "Frostline Weapon Pack",
        {
            "media/scripts/FrostlineWeapons.txt": (
                "module Frostline\n{\n"
                "    item FrostlineRifle\n    {\n        DisplayName = Frostline Rifle,\n"
                "        Type = Weapon,\n        Weight = 3.2,\n    }\n}\n"
            ),
            "media/lua/shared/FrostlineWeapons.lua": (
                "FrostlineWeapons = FrostlineWeapons or {}\n"
                "function FrostlineWeapons.init() return true end\n"
            ),
        },
        description="Weapon content layer, deliberately ordered before MechanicsTweaks by a hard rule.",
        require=["CoreFramework"],
        after=["CoreFramework"],
        before=["MechanicsTweaks"],
    )

    mechanics = _local_mod(base, "MechanicsTweaks")
    _write_mod(
        mechanics,
        "MechanicsTweaks",
        "Combat & Loot Mechanics",
        {
            "media/lua/server/items/distributions.lua": (
                "-- MechanicsTweaks fixture\n"
                "function MechanicsTweaks.applyDistributions() return 'valid' end\n"
            ),
            # 这个路径与两个“纯汉化”模组重合，但整个 translate 目录必须被忽略。
            "media/lua/shared/translate/CN/IG_UI_CN.txt": "IGUI_Test=机制文本（来自 MechanicsTweaks）\n",
        },
        description="Server item distributions: mechanics layer, must load after WeaponPack.",
        require=["CoreFramework"],
        after=["CoreFramework"],
    )

    map_mod = _workshop_mod(base, "9000000003", "MapExpansion")
    _write_mod(
        map_mod,
        "MapExpansion",
        "Over the River Map Expansion",
        {
            "media/maps/OverTheRiver/map.info": "title=OverTheRiver\n",
            "media/maps/OverTheRiver/44_20.lotheader": "MAP OVER THE RIVER HEADER 44_20\n",
            "media/maps/OverTheRiver/44_20.lotpack": b"LOTPACK-FIXTURE-44-20",
            "media/maps/OverTheRiver/44_20.world": b"WORLD-FIXTURE-44-20",
            "media/lua/shared/translate/CN/Map_CN.txt": "MapName_OverTheRiver=河对岸\n",
        },
        description="Map layer with lotheader/lotpack; requires mechanics and weapon content.",
        require=["CoreFramework"],
        after=["CoreFramework", "MechanicsTweaks"],
    )

    cn_alt = _local_mod(base, "ChineseAlt")
    _write_mod(
        cn_alt,
        "ChineseAlt",
        "Combat Mechanics 汉化补丁",
        {
            "media/lua/shared/translate/CN/IG_UI_CN.txt": (
                "IGUI_Test=机制文本（Combat Mechanics 汉化补丁）\n"
            ),
        },
        description="Pure translation: contains no checkable files after ignore_path_substrings.",
        require=["CoreFramework"],
        after=["CoreFramework", "MechanicsTweaks"],
    )

    cn_weapons = _local_mod(base, "ChineseWeapons")
    _write_mod(
        cn_weapons,
        "ChineseWeapons",
        "Weapon Pack 汉化补丁",
        {
            "media/lua/shared/translate/CN/IG_UI_CN.txt": (
                "IGUI_Test=机制文本（Weapon Pack 汉化补丁）\n"
            ),
            "media/lua/shared/translate/CN/ItemName_CN.txt": (
                "ItemName_FrostlineRifle=霜线步枪\n"
            ),
        },
        description="Pure translation for weapons, maps and mechanics; final overlay layer.",
        require=["WeaponPack"],
        after=["WeaponPack", "MechanicsTweaks", "MapExpansion"],
    )


def _build_issues(base: Path) -> None:
    (base / "workshop" / "108600").mkdir(parents=True, exist_ok=True)
    _write_mod(
        _local_mod(base, "LoopAlpha"),
        "LoopAlpha",
        "Loop Alpha Content",
        {"media/lua/shared/LoopAlpha.lua": "LoopAlpha = true\n"},
        require=["LoopBeta"],
        after=["LoopBeta"],
        description="Part of a two-node hard constraint cycle.",
    )
    _write_mod(
        _local_mod(base, "LoopBeta"),
        "LoopBeta",
        "Loop Beta Framework",
        {"media/lua/shared/LoopBeta.lua": "LoopBeta = true\n"},
        require=["LoopAlpha"],
        after=["LoopAlpha"],
        description="Second half of the cycle.",
    )
    _write_mod(
        _local_mod(base, "NeedsMissing"),
        "NeedsMissing",
        "Orphan Mechanics",
        {
            "media/lua/server/items/distributions.lua": (
                "function OrphanMechanics() return 'orphan' end\n"
            )
        },
        require=["CoreNotInstalled"],
        description="Requires a mod that does not exist in either scan root.",
    )
    _write_mod(
        _local_mod(base, "StrayOrder"),
        "StrayOrder",
        "HUD Rebalance Fix",
        {"media/lua/shared/StrayHUD.lua": "StrayHUD = true\n"},
        after=["NotInstalled"],
        description="loadModAfter references a missing optional-order target (INFO only).",
    )
    _write_mod(
        _local_mod(base, "ConflictCoreA"),
        "ConflictCoreA",
        "Loot Table Rework",
        {
            "media/lua/server/items/distributions.lua": (
                "-- ConflictCoreA (different content)\n"
                "DISTRIBUTIONS_VARIANT = 'loot-table-rework'\n"
            )
        },
        description="Shares a high-risk server item path with ConflictCoreB.",
    )
    _write_mod(
        _local_mod(base, "ConflictCoreB"),
        "ConflictCoreB",
        "Zombie Loot Overhaul",
        {
            "media/lua/server/items/distributions.lua": (
                "-- ConflictCoreB (different content)\n"
                "DISTRIBUTIONS_VARIANT = 'zombie-loot-overhaul'\n"
            )
        },
        description="Loaded after ConflictCoreA in the stable tie-break order.",
    )
    _write_mod(
        _local_mod(base, "MapNorth"),
        "MapNorth",
        "North County Map",
        {
            "media/maps/NorthCounty/map.info": "title=NorthCounty\n",
            "media/maps/NorthCounty/40_20.lotheader": "NORTH COUNTY HEADER v1\n",
        },
        description="Provides media/maps/NorthCounty/.",
    )
    _write_mod(
        _local_mod(base, "MapNorthPatch"),
        "MapNorthPatch",
        "North County Map Patch",
        {
            "media/maps/NorthCounty/map.info": "title=NorthCounty\n# patched by fixture\n",
            "media/maps/NorthCounty/40_20.lotheader": "NORTH COUNTY HEADER v2-patched\n",
        },
        description="Same map folder with different bytes.",
    )
    _write_mod(
        _local_mod(base, "RivalA"),
        "RivalA",
        "Combat Rival Pack Alpha",
        {"media/lua/shared/RivalAlpha.lua": "RIVAL = 'alpha'\n"},
        incompatible=["RivalB"],
        description="Explicit one-sided incompatible declaration against RivalB.",
    )
    _write_mod(
        _local_mod(base, "RivalB"),
        "RivalB",
        "Combat Rival Pack Beta",
        {"media/lua/shared/RivalBeta.lua": "RIVAL = 'beta'\n"},
        incompatible=["RivalA"],
        description="Mutual incompatibility with RivalA.",
    )
    _write_mod(
        _local_mod(base, "TwinInstallationAlpha"),
        "TwinMod",
        "Twin Installation Alpha",
        {
            "media/lua/shared/TwinAlpha.lua": "TWIN = 'alpha'\n",
            "media/lua/shared/TwinShared.lua": "-- TwinInstallationAlpha\nTWIN_SHARED = 'alpha'\n",
        },
        description="First duplicate folder with id TwinMod; shares TwinShared.lua with Beta.",
    )
    _write_mod(
        _local_mod(base, "TwinInstallationBeta"),
        "TwinMod",
        "Twin Installation Beta",
        {
            "media/lua/shared/TwinBeta.lua": "TWIN = 'beta'\n",
            "media/lua/shared/TwinShared.lua": "-- TwinInstallationBeta\nTWIN_SHARED = 'beta'\n",
        },
        description="Second duplicate folder with id TwinMod; shares TwinShared.lua with Alpha.",
    )


def _build_b42(base: Path) -> None:
    overhaul = _workshop_mod(base, "9000000042", "B42Overhaul")
    # 旧结构根（B41 fallback）。
    _write_mod(
        overhaul,
        "B42Overhaul",
        "B42 Overhaul Legacy Root",
        {
            "media/lua/shared/B42OverhaulLegacy.lua": "return 'legacy-root'\n",
        },
        version="41.78.0",
        description="Legacy B41 fallback root that must be ignored when a B42 layer is selected.",
    )
    for layer_name, version, core_text, extra in (
        (
            "common",
            "1.0.0",
            "return 'common-base'\n",
            {"media/lua/shared/translate/EN/B42_EN.txt": "IGUI_B42=Base English text\n"},
        ),
        ("42", "1.0.1", "return '42-base'\n", {"media/scripts/B42BaseItems.txt": "module Base {}\n"}),
        (
            "42.13",
            "1.1.0",
            "return '42.13-selected'\n",
            {"media/scripts/B42Items.txt": "module B42Items { item FixtureItem {} }\n"},
        ),
        (
            "42.25",
            "2.0.0",
            "return '42.25-future'\n",
            {
                "media/scripts/B42FutureItems.txt": "module Future {}\n",
                "media/scripts/FutureOnly.txt": "this file must not be chosen for 42.13.1\n",
            },
        ),
    ):
        layer = overhaul / layer_name
        files: dict[str, bytes | str] = {
            "media/lua/shared/B42Core.lua": core_text,
            **extra,
        }
        _write_mod(
            layer,
            "B42Overhaul",
            "B42 Overhaul",
            files,
            version=version,
            description=f"B42Overhaul layer {layer_name}.",
        )

    local_b42 = _local_mod(base, "B42Local")
    _write_mod(
        local_b42 / "common",
        "B42Local",
        "B42 Local Carparts",
        {
            "media/lua/shared/B42Local.lua": "return 'common-local'\n",
        },
        require=["B42Overhaul"],
        version="0.5.0",
    )
    _write_mod(
        local_b42 / "42.13",
        "B42Local",
        "B42 Local Carparts",
        {"media/scripts/B42LocalCarparts.txt": "module B42Local { item CarDoor {} }\n"},
        require=["B42Overhaul"],
        version="0.5.1",
    )

    _write_mod(
        _local_mod(base, "LegacySafehouse"),
        "LegacySafehouse",
        "Legacy Safehouse Pack",
        {"media/lua/shared/LegacySafehouse.lua": "return 'legacy-for-b42'\n"},
        description="Legacy root only: B42 target falls back to the root layout.",
    )
    only_next = _local_mod(base, "OnlyNext")
    _write_mod(
        only_next / "42.25",
        "OnlyNext",
        "Next B42 Only",
        {"media/lua/shared/NextOnly.lua": "return 'only-42.25'\n"},
        version="2.0.0",
        description="No common layer and no numeric layer <= 42.13.1, so unavailable for that target.",
    )


def _write_logs(base: Path) -> None:
    logs = base / "logs"
    console = "\n".join(
        [
            "LOG  : General f:0> PZ Mod Manager synthetic console.txt",
            "LOG  : General f:12> Loading 12 mods",
            "ERROR: General f:1234> mod NeedsMissing requires CoreNotInstalled",
            "ERROR: General f:1300> attempted index: getDistribution of non-table",
            "STACK TRACE",
            "-----------------------------------------",
            "function: applyLootTable",
            "\tmedia/lua/server/items/distributions.lua:42",
            "-----------------------------------------",
            "java.lang.RuntimeException: KahluaException",
            "\tat se.krka.kahlua.vm.KahluaThread.call(KahluaThread.java:123)",
            "",
            "ERROR: General f:1500> Script cannot find item Base.FrostlineAmmo",
            "WARN  : General f:1700> Map NorthCounty not found",
            "ERROR: General f:1800> LoopAlpha: KahluaException while loading LoopAlpha",
            "ERROR: General f:1900> STACK TRACE while resolving RivalA / RivalB",
            "function: resolveRival",
            "\tmedia/lua/shared/RivalAlpha.lua:7",
            "",
            "LOG  : General f:2000> Scanning finished",
            "",
        ]
    )
    coop = "\n".join(
        [
            "LOG  : General f:1> PZ Mod Manager synthetic coop-console.txt",
            "ERROR: General f:33> Recipe FrostlineAmmo not found",
            "\tat media/scripts/FrostlineWeapons.txt:10",
            "WARN  : General f:40> Invalid map entry NorthCounty at 40_20",
            "",
        ]
    )
    _write_bytes(logs / "console.txt", console)
    _write_bytes(logs / "coop-console.txt", coop)


def _write_presets(base: Path) -> None:
    presets = base / "presets"
    presets.mkdir(parents=True, exist_ok=True)
    for scenario in ("valid", "issues", "b42"):
        scenario_dir = base / scenario
        if not scenario_dir.is_dir():
            continue
        payload = {
            "schema": "pz-mod-manager-preset/1",
            "workshop": f"../{scenario}/workshop/108600",
            "local": f"../{scenario}/local/mods",
            "target_version": (
                "41.78.16" if scenario == "b42" else "42.13.1"
            ),
            "log_path": "../issues/logs" if (base / "issues" / "logs").is_dir() else "",
        }
        _write_bytes(
            presets / f"{scenario}.json",
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )


def generate_mock_data(
    output: str | Path,
    scenarios: Iterable[str] = ("valid", "issues", "b42"),
    *,
    include_presets: bool = True,
) -> dict[str, Path]:
    """在 output 下生成场景，返回 ``{scenario: 目录}`` 与 ``presets``。"""
    base = Path(output).expanduser().resolve()
    base.mkdir(parents=True, exist_ok=True)
    requested = list(dict.fromkeys(scenarios))
    valid_scenarios = {"valid", "issues", "b42"}
    unknown = [name for name in requested if name not in valid_scenarios]
    if unknown:
        raise ValueError("未知场景：" + "、".join(unknown))
    builders = {"valid": _build_valid, "issues": _build_issues, "b42": _build_b42}
    result: dict[str, Path] = {}
    for name in requested:
        scenario_dir = base / name
        scenario_dir.mkdir(parents=True, exist_ok=True)
        builders[name](scenario_dir)
        result[name] = scenario_dir
    if "issues" in requested:
        _write_logs(base / "issues")
    if include_presets:
        _write_presets(base)
        result["presets"] = base / "presets"
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 PZ Mod Manager 合成测试 MOD 数据")
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "sample_data"),
        help="输出目录（默认：项目根目录/sample_data）",
    )
    parser.add_argument(
        "--scenario",
        choices=("all", "valid", "issues", "b42"),
        default="all",
        help="要生成的场景（默认全部）",
    )
    parser.add_argument("--no-presets", action="store_true", help="不写入路径预设 JSON")
    args = parser.parse_args(argv)
    scenarios = ("valid", "issues", "b42") if args.scenario == "all" else (args.scenario,)
    result = generate_mock_data(args.output, scenarios, include_presets=not args.no_presets)
    for name, path in result.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
