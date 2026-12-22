"""用合成 Mock 数据执行四项重点回归验证，并输出可读结果。

用法::

    python tests/run_regression_checks.py --sample-dir sample_data

四项：循环依赖、缺前置、高风险文件覆盖（+ translate 不误报）、锁定后智能排序。
每个检查只读取 Mock 数据与规则文件，不写盘（除可选的 --json-out 结果文件）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.checker import check_mods
from core.models import (
    ISSUE_CYCLE,
    ISSUE_FILE_OVERWRITE,
    ISSUE_MISSING_REQUIRE,
    SEVERITY_ERROR,
    RulesConfig,
    load_rules,
)
from core.scanner import ScanResult, is_conflict_candidate, scan_mods
from core.sorter import sort_mods, validate_manual_order
from tests.generate_mock_mods import generate_mock_data
from ui.workers import default_enabled_uids


_TRANSLATE_SHARED = "media/lua/shared/translate/CN/IG_UI_CN.txt"


def _scan(sample_dir: Path, scenario: str, rules: RulesConfig) -> ScanResult:
    base = sample_dir / scenario
    return scan_mods(
        str(base / "workshop" / "108600"),
        str(base / "local" / "mods"),
        rules,
        "42.13.1",
    )


def _outcome(key: str, title: str, passed: bool, details: str) -> dict[str, Any]:
    return {"key": key, "title": title, "passed": bool(passed), "details": details}


def check_circular_dependency(sample_dir: Path, rules: RulesConfig) -> dict[str, Any]:
    scan = _scan(sample_dir, "issues", rules)
    enabled = default_enabled_uids(scan.mods)
    sort_result = sort_mods(scan.mods, rules, enabled)
    check = check_mods(scan.mods, rules, enabled, order_ids=sort_result.order)
    pair = {"LoopAlpha", "LoopBeta"}
    cycles = [cycle for cycle in sort_result.cycles if set(cycle) == pair]
    cycle_issues = [
        issue
        for issue in check.issues
        if issue.code == ISSUE_CYCLE and pair.issubset(set(issue.mod_ids))
    ]
    passed = (
        not sort_result.ok
        and len(cycles) == 1
        and len(cycle_issues) == 1
        and cycle_issues[0].severity == SEVERITY_ERROR
        and any("LoopAlpha" in message and "LoopBeta" in message for message in sort_result.messages)
    )
    edge = " ↔ ".join(cycles[0]) if cycles else "（未识别）"
    details = (
        f"{edge}；SortResult.ok={sort_result.ok}；"
        f"{len(cycle_issues)} 条 CIRCULAR_DEPENDENCY / ERROR；"
        "硬约束成环，导出必须锁定"
    )
    return _outcome("circular_dependency", "循环依赖", passed, details)


def check_missing_prerequisite(sample_dir: Path, rules: RulesConfig) -> dict[str, Any]:
    scan = _scan(sample_dir, "issues", rules)
    enabled = default_enabled_uids(scan.mods)
    sort_result = sort_mods(scan.mods, rules, enabled)
    check = check_mods(scan.mods, rules, enabled, order_ids=sort_result.order)
    missing = [
        issue
        for issue in check.issues
        if issue.code == ISSUE_MISSING_REQUIRE
        and "NeedsMissing" in issue.mod_ids
        and "CoreNotInstalled" in issue.message
    ]
    sort_mentions = any(
        "NeedsMissing" in message and "CoreNotInstalled" in message
        for message in sort_result.messages
    )
    passed = (
        not sort_result.ok
        and len(missing) == 1
        and missing[0].severity == SEVERITY_ERROR
        and sort_mentions
    )
    details = (
        f"NeedsMissing require CoreNotInstalled；SortResult.ok={sort_result.ok}；"
        f"排序问题包含缺前置={sort_mentions}；MISSING_REQUIRE 诊断={len(missing)} 条 / "
        f"{missing[0].severity if missing else '—'}"
    )
    return _outcome("missing_prerequisite", "缺少必需前置", passed, details)


def check_high_risk_overwrite_and_translate(sample_dir: Path, rules: RulesConfig) -> dict[str, Any]:
    # (a) issues：高风险目录中的真实内容差异必须报 ERROR。
    issue_scan = _scan(sample_dir, "issues", rules)
    issue_enabled = default_enabled_uids(issue_scan.mods)
    issue_sort = sort_mods(issue_scan.mods, rules, issue_enabled)
    issue_check = check_mods(issue_scan.mods, rules, issue_enabled, order_ids=issue_sort.order)
    high_risk = [
        issue
        for issue in issue_check.issues
        if issue.code == ISSUE_FILE_OVERWRITE
        and issue.severity == SEVERITY_ERROR
        and any("media/lua/server/items/distributions.lua" in path for path in issue.paths)
    ]
    high_risk_ok = (
        len(high_risk) == 1
        and {"ConflictCoreA", "ConflictCoreB", "NeedsMissing"}.issubset(
            set(high_risk[0].mod_ids)
        )
        and "高风险" in high_risk[0].title
        and not high_risk[0].ranking_uncertain
    )

    # (b) valid：同一翻译路径被 3 个启用模组提供，但原始路径只用于分类，
    #     经过 ignore_path_substrings 过滤后没有进入待检文件或覆盖冲突。
    valid_scan = _scan(sample_dir, "valid", rules)
    valid_enabled = default_enabled_uids(valid_scan.mods)
    valid_sort = sort_mods(valid_scan.mods, rules, valid_enabled)
    valid_check = check_mods(valid_scan.mods, rules, valid_enabled, order_ids=valid_sort.order)
    raw_holders = [
        mod.mod_id
        for mod in valid_scan.mods
        if _TRANSLATE_SHARED in mod.all_paths and mod.uid in set(valid_enabled)
    ]
    checked_holders = [
        mod.mod_id
        for mod in valid_scan.mods
        if _TRANSLATE_SHARED in [item.rel_path for item in mod.files]
    ]
    translate_conflicts = [
        issue
        for issue in valid_check.issues
        if issue.code == ISSUE_FILE_OVERWRITE
        and any("translate" in path.casefold() for path in issue.paths)
    ]
    candidates_ignored = not any(
        is_conflict_candidate(path, rules)
        for path in (
            _TRANSLATE_SHARED,
            "Media/Lua/Shared/Translate/CH/Map.txt",
            "media/lua/shared/translate/en/UI_EN.txt",
        )
    )
    translate_ok = (
        {"MechanicsTweaks", "ChineseAlt", "ChineseWeapons"}.issubset(set(raw_holders))
        and checked_holders == []
        and candidates_ignored
        and translate_conflicts == []
        and valid_check.issues == []
        and valid_sort.ok
    )
    passed = high_risk_ok and translate_ok
    details = (
        f"高风险覆盖：{high_risk[0].paths[0] if high_risk else '（未报）'} 为 "
        f"{high_risk[0].severity if high_risk else '—'}，涉及 "
        f"{'/'.join(high_risk[0].mod_ids) if high_risk else '—'}；"
        f"translate：原始共享者 {len(raw_holders)} 个（{'/'.join(raw_holders) or '—'}），"
        f"进入待检清单={len(checked_holders)}，翻译类 FILE_OVERWRITE={len(translate_conflicts)}，"
        f"candidate=false={candidates_ignored}"
    )
    return _outcome("high_risk_overwrite_translate", "高风险文件覆盖 + translate 不误报", passed, details)


def check_lock_then_smart_sort(sample_dir: Path, rules: RulesConfig) -> dict[str, Any]:
    scan = _scan(sample_dir, "valid", rules)
    enabled = default_enabled_uids(scan.mods)
    auto = sort_mods(scan.mods, rules, enabled)
    uid_by_id = {mod.mod_id: mod.uid for mod in scan.mods}
    expected_auto = [
        "CoreFramework",
        "WeaponPack",
        "MechanicsTweaks",
        "MapExpansion",
        "ChineseAlt",
        "ChineseWeapons",
    ]
    manual_order = [uid_by_id[mod_id] for mod_id in expected_auto]
    # 模拟手动把 ChineseAlt 拖到 MapExpansion 之前（仍满足硬约束）。
    manual_order[3], manual_order[4] = manual_order[4], manual_order[3]
    manual = validate_manual_order(scan.mods, rules, enabled, manual_order)
    chinese_uid = uid_by_id["ChineseAlt"]
    locked = sort_mods(
        scan.mods,
        rules,
        enabled,
        base_order_uids=manual_order,
        locked_uids=[chinese_uid],
    )
    unlocked = sort_mods(
        scan.mods,
        rules,
        enabled,
        base_order_uids=manual_order,
        locked_uids=[],
    )
    manual_expected = [
        "CoreFramework",
        "WeaponPack",
        "MechanicsTweaks",
        "ChineseAlt",
        "MapExpansion",
        "ChineseWeapons",
    ]
    passed = (
        auto.ok
        and auto.order == expected_auto
        and manual.ok
        and manual.order == manual_expected
        and locked.ok
        and locked.order == manual_expected
        and locked.locked_ids == ["ChineseAlt"]
        and unlocked.ok
        and unlocked.order == expected_auto
        and not unlocked.locked_ids
    )
    details = (
        f"auto={' → '.join(auto.order)}；手动顺序通过={manual.ok}；"
        f"锁定 ChineseAlt 后智能排序={' → '.join(locked.order)} "
        f"（ok={locked.ok}，locked_ids={locked.locked_ids}）；"
        f"解除锁定后恢复={' → '.join(unlocked.order)}"
    )
    return _outcome("lock_then_smart_sort", "锁定后智能排序", passed, details)


def run_all_checks(sample_dir: Path, rules_path: Path | None = None) -> list[dict[str, Any]]:
    rules = load_rules(rules_path or (PROJECT_ROOT / "rules.json"))
    return [
        check_circular_dependency(sample_dir, rules),
        check_missing_prerequisite(sample_dir, rules),
        check_high_risk_overwrite_and_translate(sample_dir, rules),
        check_lock_then_smart_sort(sample_dir, rules),
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PZ Mod Manager 四项 Mock 回归验证")
    parser.add_argument(
        "--sample-dir",
        default=str(PROJECT_ROOT / "sample_data"),
        help="sample_data 根目录（默认项目自带示例数据）",
    )
    parser.add_argument("--rules", help="规则文件（默认项目 rules.json）")
    parser.add_argument("--json-out", help="可选：把结果写入 JSON 文件")
    args = parser.parse_args(argv)
    sample_dir = Path(args.sample_dir).expanduser().resolve()
    if not (sample_dir / "valid").is_dir() or not (sample_dir / "issues").is_dir():
        # 允许空目录首次运行：现场生成所需 Mock 数据。
        generate_mock_data(sample_dir)
    outcomes = run_all_checks(sample_dir, Path(args.rules) if args.rules else None)
    for index, outcome in enumerate(outcomes, 1):
        flag = "PASS" if outcome["passed"] else "FAIL"
        print(f"[{flag}] {index}. {outcome['title']}")
        print(f"       {outcome['details']}")
    passed = sum(1 for outcome in outcomes if outcome["passed"])
    print(f"\n{passed}/{len(outcomes)} 项 Mock 回归验证通过")
    if args.json_out:
        out_path = Path(args.json_out).expanduser()
        payload = {
            "schema": "pz-mod-manager-regression/1",
            "sample_dir": str(sample_dir),
            "passed": passed,
            "total": len(outcomes),
            "checks": outcomes,
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"结果已写入：{out_path}")
    return 0 if passed == len(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
