"""依赖、显式互斥、循环、文件覆盖与地图重叠检查。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable, MutableMapping, Sequence

from .models import (
    ISSUE_CYCLE,
    ISSUE_DISABLED_REQUIRE,
    ISSUE_DUPLICATE_ID,
    ISSUE_FILE_OVERWRITE,
    ISSUE_INCOMPATIBLE,
    ISSUE_INVALID_MOD,
    ISSUE_INVALID_OVERRIDE_LAYER,
    ISSUE_MAP_OVERLAP,
    ISSUE_MISSING_ORDER_TARGET,
    ISSUE_MISSING_OVERRIDE_TARGET,
    ISSUE_MISSING_REQUIRE,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    CheckResult,
    ConflictIssue,
    ModInfo,
    RulesConfig,
)
from .scanner import is_conflict_candidate, is_high_risk_path


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _build_overlap_indexes(
    valid_enabled: Sequence[ModInfo], rules: RulesConfig
) -> dict[str, Any]:
    """一次性整理文件/地图重叠检查所需的元数据索引（只读、无排序结果依赖）。

    索引仅取决于“启用的 MOD 列表及其文件元数据 + 规则”。调序（order_ids）
    只影响 ``ranks`` 与胜负/顺序文案，不改变这些分组；因此 ``check_mods`` 可按
    enabled 列表缓存本索引，避免每次拖拽排序都重新遍历所有 ``mod.files``。
    """
    by_path: dict[str, list[tuple[str, str, str, int]]] = defaultdict(list)
    for mod in valid_enabled:
        for file_info in mod.files:
            # 再次按当前规则过滤：纯翻译目录等 ignore_path_substrings 永远不参与覆盖冲突。
            if not is_conflict_candidate(file_info.rel_path, rules):
                continue
            by_path[file_info.rel_path.casefold()].append(
                (mod.uid, file_info.rel_path, file_info.sha256, file_info.size)
            )
    file_groups = tuple(
        (folded_path, tuple(entries))
        for folded_path, entries in sorted(by_path.items())
        if len(entries) >= 2
    )

    map_folders: dict[str, list[tuple[str, tuple[str, ...]]]] = defaultdict(list)
    lot_headers: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for mod in valid_enabled:
        per_folder: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for file_info in mod.files:
            rel_path = file_info.rel_path.replace("\\", "/")
            if not is_conflict_candidate(rel_path, rules):
                continue
            parts = rel_path.split("/")
            lowered = [part.casefold() for part in parts]
            if len(lowered) >= 4 and lowered[0] == "media" and lowered[1] == "maps":
                map_name = parts[2]
                per_folder[map_name.casefold()].append((map_name, rel_path))
            if lowered and lowered[-1].endswith(".lotheader") and len(parts) >= 2:
                stem = PureStem.from_path(parts[-1])
                lot_headers[stem.casefold()].append((mod.uid, rel_path))
        for folder_key, items in per_folder.items():
            map_folders[folder_key].append(
                (mod.uid, tuple(path for _name, path in items))
            )
    return {
        "file_groups": file_groups,
        "map_folders": tuple(
            (folder_key, tuple(entries))
            for folder_key, entries in sorted(map_folders.items())
            if len(entries) >= 2
        ),
        "lot_headers": tuple(
            (stem, tuple(entries))
            for stem, entries in sorted(lot_headers.items())
            if len({uid for uid, _path in entries}) >= 2
        ),
    }


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _rank_mods(mods: list[ModInfo], order_ids: Sequence[str] | None) -> dict[str, int]:
    """按“先加载 → 后加载”的次序给启用模组排名；同 ID 的额外副本排在末尾。"""
    ranks: dict[str, int] = {}
    if order_ids:
        positions = {mod_id: index for index, mod_id in enumerate(order_ids)}
        for mod in mods:
            if mod.mod_id in positions and mod.uid not in ranks:
                ranks[mod.uid] = positions[mod.mod_id] * 10
    tail = len(order_ids or []) * 10 + 1
    for mod in mods:
        if mod.uid not in ranks:
            ranks[mod.uid] = tail
            tail += 1
    return ranks


def _cycle_issue(cycle: list[str], uids: list[str]) -> ConflictIssue:
    path_text = " → ".join(cycle + [cycle[0]]) if cycle else ""
    return ConflictIssue(
        code=ISSUE_CYCLE,
        severity=SEVERITY_ERROR,
        title="循环依赖 / 排序矛盾",
        message=(
            f"硬约束形成环：{path_text}。require、loadModAfter、loadModBefore 与 "
            "manual_overrides 无法同时满足。"
        ),
        group_key="cycle:" + "|".join(sorted(item.casefold() for item in cycle)),
        mod_ids=list(cycle),
        mod_uids=uids,
        details="环中的 MOD：" + " / ".join(cycle),
    )


def check_mods(
    mods: Sequence[ModInfo],
    rules: RulesConfig,
    enabled_uids: Iterable[str] | None = None,
    ignored_keys: Iterable[str] | None = None,
    order_ids: Sequence[str] | None = None,
    *,
    overlap_cache: MutableMapping[tuple[Any, ...], dict[str, Any]] | None = None,
) -> CheckResult:
    """对已启用模组运行全部静态检查并返回问题列表。

    这是后台线程使用的纯计算；为计算“后者覆盖前者”的胜者，会按 ``order_ids`` 排名
    （通常传入 SortResult.order）。若未传入，则按 enabled_uids 的顺序排名。
    """
    from .sorter import sort_mods  # 延迟导入，保持模块依赖方向简单

    mods_source = mods
    mods = list(mods)
    mods_by_uid = {mod.uid: mod for mod in mods}
    if enabled_uids is None:
        ordered_enabled = [
            mod
            for mod in sorted(
                mods,
                key=lambda item: (item.display_name.casefold(), item.mod_id.casefold(), item.uid),
            )
            if mod.selectable
        ]
        enabled_uid_list = [mod.uid for mod in ordered_enabled]
    else:
        if not isinstance(enabled_uids, (list, tuple)):
            enabled_sequence = sorted(enabled_uids, key=str)
        else:
            enabled_sequence = list(enabled_uids)
        enabled_uid_list = list(enabled_sequence)
        ordered_enabled = [
            mods_by_uid[uid] for uid in enabled_sequence if uid in mods_by_uid
        ]

    installed_by_id: dict[str, ModInfo] = {}
    all_by_id: dict[str, list[ModInfo]] = defaultdict(list)
    for mod in sorted(
        (item for item in mods if item.selectable),
        key=lambda item: (item.display_name.casefold(), item.mod_id.casefold(), item.uid),
    ):
        installed_by_id.setdefault(mod.mod_id.casefold(), mod)
        all_by_id[mod.mod_id.casefold()].append(mod)
    enabled_by_id: dict[str, ModInfo] = {}
    for mod in ordered_enabled:
        if mod.selectable:
            enabled_by_id.setdefault(mod.mod_id.casefold(), mod)
    valid_enabled = [mod for mod in ordered_enabled if mod.selectable]
    enabled_uid_set = set(enabled_uid_list)
    duplicate_enabled_ids: set[str] = set()
    ranks = _rank_mods(valid_enabled, order_ids)

    issues: list[ConflictIssue] = []

    # ------------------------------------------------------------------ 元数据
    for mod in ordered_enabled:
        if not mod.available:
            issues.append(
                ConflictIssue(
                    code=ISSUE_INVALID_MOD,
                    severity=SEVERITY_ERROR,
                    title="模组不适用于当前目标版本",
                    message=(
                        f"{mod.display_name}：{mod.unavailable_reason or '版本层不可用'}。"
                        "请停用它或切换目标游戏版本。"
                    ),
                    group_key=f"unavailable:{mod.uid}",
                    mod_ids=[mod.mod_id] if mod.mod_id else [],
                    mod_uids=[mod.uid],
                )
            )
        elif not mod.mod_id.strip():
            issues.append(
                ConflictIssue(
                    code=ISSUE_INVALID_MOD,
                    severity=SEVERITY_ERROR,
                    title="mod.info 缺少模组 ID",
                    message=(
                        f"{mod.folder_name} 没有可用的 id 字段，无法参与排序或依赖解析。"
                    ),
                    group_key=f"no-id:{mod.uid}",
                    mod_uids=[mod.uid],
                    details=f"检查 mod.info：{mod.mod_root}",
                )
            )
        elif not mod.name.strip():
            issues.append(
                ConflictIssue(
                    code=ISSUE_INVALID_MOD,
                    severity=SEVERITY_WARNING,
                    title="模组缺少显示名称",
                    message=f"{mod.mod_id} 的 mod.info 没有 name 字段，界面将使用文件夹名。",
                    group_key=f"no-name:{mod.uid}",
                    mod_ids=[mod.mod_id],
                    mod_uids=[mod.uid],
                )
            )

    for folded, copies in all_by_id.items():
        enabled_copies = [mod for mod in copies if mod.uid in enabled_uid_set]
        if not enabled_copies:
            continue
        if len(copies) > 1:
            block = len(enabled_copies) > 1
            if block:
                duplicate_enabled_ids.add(folded)
            issues.append(
                ConflictIssue(
                    code=ISSUE_DUPLICATE_ID,
                    severity=SEVERITY_ERROR if block else SEVERITY_WARNING,
                    title=(
                        "重复模组 ID · 覆盖胜负与排名不确定"
                        if block
                        else "存在重复的模组安装"
                    ),
                    message=(
                        f"{len(enabled_copies)} 个已启用 MOD 共用 ID {copies[0].mod_id}，"
                        "无法确定唯一规范排序对象：覆盖胜负与排序排名均不确定，"
                        "排序和导出已锁定。请只启用其中一个副本。"
                        if block
                        else f"发现 {len(copies)} 个目录共用 ID {copies[0].mod_id}，"
                        "当前仅启用其中一个；请避免同时启用重复副本。"
                    ),
                    group_key=f"duplicate-id:{folded}",
                    mod_ids=[copies[0].mod_id],
                    mod_uids=[mod.uid for mod in copies],
                    details=(
                        "排名不确定：以下副本同时启用，无法判定哪一个代表该 ID 参与排序；"
                        "请只保留一个。\n" if block else ""
                    )
                    + "\n".join(
                        f"{'启用' if mod.uid in enabled_uid_set else '未启用'} · "
                        f"{mod.folder_name} — {mod.mod_root}"
                        for mod in copies
                    ),
                )
            )

    # ------------------------------------------------------------------ 硬依赖与顺序目标
    def target_state(raw_target: str) -> tuple[str, ModInfo | None]:
        folded = raw_target.casefold()
        if folded in enabled_by_id:
            return "enabled", enabled_by_id[folded]
        if folded in installed_by_id:
            return "disabled", installed_by_id[folded]
        return "missing", None

    for mod in valid_enabled:
        for raw_target in mod.require:
            state, target = target_state(raw_target)
            if state == "enabled":
                continue
            key = f"require:{mod.uid}:{raw_target.casefold()}"
            if state == "disabled":
                issues.append(
                    ConflictIssue(
                        code=ISSUE_DISABLED_REQUIRE,
                        severity=SEVERITY_ERROR,
                        title="必需前置被停用",
                        message=(
                            f"{mod.mod_id} 必需的前置 {raw_target} 已安装但未启用。"
                        ),
                        group_key=key,
                        mod_ids=[mod.mod_id, raw_target],
                        mod_uids=[mod.uid] + ([target.uid] if target else []),
                    )
                )
            else:
                issues.append(
                    ConflictIssue(
                        code=ISSUE_MISSING_REQUIRE,
                        severity=SEVERITY_ERROR,
                        title="缺少必需前置",
                        message=(
                            f"{mod.mod_id} 的 require 指定了 {raw_target}，"
                            "但两个扫描来源中均未找到该 MOD。"
                        ),
                        group_key=key,
                        mod_ids=[mod.mod_id, raw_target],
                        mod_uids=[mod.uid],
                        details=f"声明位置：{mod.mod_root}",
                    )
                )

        for field_name, label, values in (
            ("after", "loadModAfter", mod.load_mod_after),
            ("before", "loadModBefore", mod.load_mod_before),
        ):
            for raw_target in values:
                state, target = target_state(raw_target)
                if state == "enabled":
                    continue
                key = f"order:{field_name}:{mod.uid}:{raw_target.casefold()}"
                condition = "之后" if field_name == "after" else "之前"
                suffix = "已安装但未启用" if state == "disabled" else "不存在"
                issues.append(
                    ConflictIssue(
                        code=ISSUE_MISSING_ORDER_TARGET,
                        severity=SEVERITY_ERROR,
                        title="加载顺序硬约束缺失目标",
                        message=(
                            f"{mod.mod_id} 通过 {label} 要求在 {raw_target} {condition}加载，"
                            f"但目标{suffix}。"
                        ),
                        group_key=key,
                        mod_ids=[mod.mod_id, raw_target],
                        mod_uids=[mod.uid] + ([target.uid] if target else []),
                        details=f"声明位置：{mod.mod_root}（{label} 是硬约束）",
                    )
                )

    # ------------------------------------------------------------------ 手动覆盖
    overrides = rules.manual_overrides
    layer_map = rules.layer_map
    for raw_mod_id, layer_id in overrides.force_layer.items():
        folded = str(raw_mod_id).casefold()
        if layer_id not in layer_map:
            issues.append(
                ConflictIssue(
                    code=ISSUE_INVALID_OVERRIDE_LAYER,
                    severity=SEVERITY_ERROR,
                    title="手动覆盖引用了未知分层",
                    message=(
                        f"manual_overrides.force_layer[{raw_mod_id}] 指定了 {layer_id!r}，"
                        "该层不在 layers 中。"
                    ),
                    group_key=f"override-layer:{folded}:{layer_id}",
                    mod_ids=[raw_mod_id],
                    mod_uids=[enabled_by_id[folded].uid] if folded in enabled_by_id else [],
                )
            )
        if folded not in enabled_by_id:
            installed = installed_by_id.get(folded)
            suffix = "已安装但未启用" if installed else "不存在"
            issues.append(
                ConflictIssue(
                    code=ISSUE_MISSING_OVERRIDE_TARGET,
                    severity=SEVERITY_ERROR,
                    title="手动覆盖目标未启用",
                    message=(
                        f"manual_overrides.force_layer 指向的 {raw_mod_id} {suffix}，"
                        "硬约束无法满足。"
                    ),
                    group_key=f"override-owner:force_layer:{folded}",
                    mod_ids=[raw_mod_id],
                    mod_uids=[installed.uid] if installed else [],
                )
            )

    for field_name, values_by_owner in (
        ("force_after", overrides.force_after),
        ("force_before", overrides.force_before),
    ):
        for raw_owner, raw_targets in values_by_owner.items():
            owner_folded = str(raw_owner).casefold()
            owner = enabled_by_id.get(owner_folded)
            if owner is None:
                installed = installed_by_id.get(owner_folded)
                suffix = "已安装但未启用" if installed else "不存在"
                issues.append(
                    ConflictIssue(
                        code=ISSUE_MISSING_OVERRIDE_TARGET,
                        severity=SEVERITY_ERROR,
                        title="手动顺序覆盖目标未启用",
                        message=(
                            f"manual_overrides.{field_name} 指向的 {raw_owner} {suffix}。"
                        ),
                        group_key=f"override-owner:{field_name}:{owner_folded}",
                        mod_ids=[str(raw_owner)],
                        mod_uids=[installed.uid] if installed else [],
                    )
                )
                continue
            targets = [raw_targets] if isinstance(raw_targets, str) else list(raw_targets)
            for raw_target in targets:
                target_folded = str(raw_target).casefold()
                if target_folded in enabled_by_id:
                    continue
                installed = installed_by_id.get(target_folded)
                suffix = "已安装但未启用" if installed else "不存在"
                issues.append(
                    ConflictIssue(
                        code=ISSUE_MISSING_OVERRIDE_TARGET,
                        severity=SEVERITY_ERROR,
                        title="手动顺序硬约束缺失目标",
                        message=(
                            f"manual_overrides.{field_name}[{raw_owner}] 的目标 "
                            f"{raw_target} {suffix}。"
                        ),
                        group_key=(
                            f"override-target:{field_name}:{owner_folded}:{target_folded}"
                        ),
                        mod_ids=[owner.mod_id, str(raw_target)],
                        mod_uids=[owner.uid] + ([installed.uid] if installed else []),
                    )
                )

    # ------------------------------------------------------------------ 显式互斥
    incompatible_pairs: dict[tuple[str, str], dict[str, object]] = {}
    for mod in valid_enabled:
        for raw_other in mod.incompatible:
            other = enabled_by_id.get(raw_other.casefold())
            if other is None or other.uid == mod.uid:
                continue
            pair = tuple(sorted((mod.mod_id.casefold(), other.mod_id.casefold())))
            entry = incompatible_pairs.setdefault(
                pair,
                {
                    "mods": [mod.mod_id, other.mod_id],
                    "uids": [mod.uid, other.uid],
                    "declarers": [],
                },
            )
            declarers = entry["declarers"]
            assert isinstance(declarers, list)
            if mod.mod_id not in declarers:
                declarers.append(mod.mod_id)
    for (left, right), entry in sorted(incompatible_pairs.items()):
        mod_ids = list(entry["mods"])  # type: ignore[arg-type]
        mod_ids_sorted = sorted(mod_ids, key=lambda value: value.casefold())
        declarers = list(entry["declarers"])  # type: ignore[arg-type]
        uids_by_id = {
            mod.mod_id.casefold(): mod.uid
            for mod in valid_enabled
            if mod.mod_id.casefold() in {left, right}
        }
        issues.append(
            ConflictIssue(
                code=ISSUE_INCOMPATIBLE,
                severity=SEVERITY_ERROR,
                title="显式不兼容",
                message=(
                    f"{mod_ids_sorted[0]} 与 {mod_ids_sorted[1]} 被声明为互斥，"
                    "不能同时启用。"
                ),
                group_key=f"incompatible:{left}:{right}",
                mod_ids=mod_ids_sorted,
                mod_uids=[uids_by_id.get(left, ""), uids_by_id.get(right, "")],
                details="incompatible 声明方：" + "、".join(declarers),
            )
        )

    # ------------------------------------------------------------------ 文件覆盖 / 翻译忽略
    ranking_uncertain = bool(duplicate_enabled_ids)
    uncertainty_note = (
        " 同时启用了重复 mod_id，加载顺序与排名无唯一解；本项的覆盖胜负（胜者）"
        "与“最后加载”判断均不确定，请先只保留一个重复副本。"
        if ranking_uncertain
        else ""
    )
    uncertainty_details = (
        "排名不确定：存在同时启用的重复 mod_id，以下“最后加载 / 生效”仅按无效预览顺序估算，"
        "不代表实际生效者。\n"
        if ranking_uncertain
        else ""
    )
    # 文件覆盖/地图重叠的原始分组只依赖启用列表与文件元数据，按启用 UID 列表缓存；
    # 每次调序只重算 ranks、胜者与顺序文案，不再遍历 mod.files。
    overlap_indexes: dict[str, Any]
    if overlap_cache is not None:
        cache_key = (
            id(mods_source),
            id(rules),
            tuple(mod.uid for mod in valid_enabled),
        )
        cached = overlap_cache.get(cache_key)
        if cached is None:
            cached = _build_overlap_indexes(valid_enabled, rules)
            # 持有源对象引用，避免 id() 复用造成误命中；限制缓存条目数。
            cached["_mods_ref"] = mods_source
            cached["_rules_ref"] = rules
            if len(overlap_cache) >= 32:
                overlap_cache.pop(next(iter(overlap_cache)), None)
            overlap_cache[cache_key] = cached
        overlap_indexes = cached
    else:
        overlap_indexes = _build_overlap_indexes(valid_enabled, rules)

    for _folded_path, raw_entries in overlap_indexes["file_groups"]:
        entries = [
            (mods_by_uid[uid], rel_path, sha256, size)
            for uid, rel_path, sha256, size in raw_entries
            if uid in mods_by_uid
        ]
        if len(entries) < 2:
            continue
        entries.sort(key=lambda entry: (ranks.get(entry[0].uid, 10**9), entry[0].uid))
        rel_path = entries[0][1]
        hashes = {entry[2] for entry in entries}
        identical = len(hashes) == 1
        if identical:
            severity = SEVERITY_INFO
            title = "相同文件内容（仅提示）"
            message = (
                f"{len(entries)} 个已启用 MOD 提供同一路径 {rel_path}，"
                "内容哈希相同，不会改变行为；仅提示重复分发。"
            )
        elif is_high_risk_path(rel_path, rules):
            severity = SEVERITY_ERROR
            title = "高风险文件覆盖"
            message = (
                f"{len(entries)} 个已启用 MOD 提供同一路径 {rel_path}，内容不同且位于"
                "高风险目录；加载在最后的 MOD 会覆盖前者。"
            )
        else:
            severity = SEVERITY_WARNING
            title = "文件覆盖"
            message = (
                f"{len(entries)} 个已启用 MOD 提供同一路径 {rel_path}，内容不同；"
                "加载在最后的 MOD 会覆盖前者。"
            )
        if ranking_uncertain:
            title += " · 排名不确定"
            message += uncertainty_note
        ranked_entries = sorted(
            entries,
            key=lambda entry: (
                ranks.get(entry[0].uid, 10**9),
                entry[0].display_name.casefold(),
            ),
        )
        winner = ranked_entries[-1]
        lines: list[str] = []
        for mod, _path, sha256, size in ranked_entries:
            mark = " ← 最后加载 / 生效" if mod.uid == winner[0].uid else ""
            lines.append(
                f"{mod.mod_id} · {mod.display_name} — {_human_size(size)} · "
                f"SHA-256 {sha256[:12]}…{mark}"
            )
        issues.append(
            ConflictIssue(
                code=ISSUE_FILE_OVERWRITE,
                severity=severity,
                title=title,
                message=message,
                group_key=f"file:{_folded_path}",
                mod_ids=[entry[0].mod_id for entry in ranked_entries],
                mod_uids=[entry[0].uid for entry in ranked_entries],
                paths=[rel_path],
                details=uncertainty_details + "\n".join(lines),
                winner_uid=winner[0].uid,
                ranking_uncertain=ranking_uncertain,
            )
        )

    # ------------------------------------------------------------------ 地图重叠
    folder_overlap_mods: dict[str, set[str]] = {}
    for folder_key, raw_entries in overlap_indexes["map_folders"]:
        entries = [
            (mods_by_uid[uid], list(paths))
            for uid, paths in raw_entries
            if uid in mods_by_uid
        ]
        if len(entries) < 2:
            continue
        ranked_entries = sorted(
            entries,
            key=lambda entry: (ranks.get(entry[0].uid, 10**9), entry[0].uid),
        )
        winner = ranked_entries[-1][0]
        map_name = PureStem.from_path(ranked_entries[0][1][0].split("/")[2])
        folder_overlap_mods[folder_key] = {entry[0].uid for entry in ranked_entries}
        folder_lines = []
        for entry_mod, entry_paths in ranked_entries:
            marker = " ← 最后加载" if entry_mod.uid == winner.uid else ""
            folder_lines.append(
                f"{entry_mod.mod_id} · {entry_mod.display_name} — "
                f"{len(entry_paths)} 个文件{marker}"
            )
        issues.append(
            ConflictIssue(
                code=ISSUE_MAP_OVERLAP,
                severity=SEVERITY_ERROR,
                title="地图目录重叠" + (" · 排名不确定" if ranking_uncertain else ""),
                message=(
                    f"{len(ranked_entries)} 个已启用 MOD 都提供地图目录 "
                    f"media/maps/{map_name}/，可能修改同一地图并互相覆盖。"
                    + uncertainty_note
                ),
                group_key=f"map-folder:{folder_key}",
                mod_ids=[entry[0].mod_id for entry in ranked_entries],
                mod_uids=[entry[0].uid for entry in ranked_entries],
                paths=[f"media/maps/{map_name}/"],
                details=uncertainty_details + "\n".join(folder_lines),
                winner_uid=winner.uid,
                ranking_uncertain=ranking_uncertain,
            )
        )

    for stem, raw_entries in overlap_indexes["lot_headers"]:
        entries = [
            (mods_by_uid[uid], rel_path)
            for uid, rel_path in raw_entries
            if uid in mods_by_uid
        ]
        mods_in_cell = {mod.uid: mod for mod, _path in entries}
        if len(mods_in_cell) < 2:
            continue
        # 同一个地图目录内的单元格重叠已由目录重叠问题覆盖。
        if any(set(mods_in_cell).issubset(uids) for uids in folder_overlap_mods.values()):
            continue
        mods_sorted = sorted(
            mods_in_cell.values(),
            key=lambda mod: (ranks.get(mod.uid, 10**9), mod.uid),
        )
        winner = mods_sorted[-1]
        cell_paths = _unique(path for _mod, path in entries)
        issues.append(
            ConflictIssue(
                code=ISSUE_MAP_OVERLAP,
                severity=SEVERITY_ERROR,
                title="地图单元重叠" + (" · 排名不确定" if ranking_uncertain else ""),
                message=(
                    f"{len(mods_sorted)} 个已启用 MOD 提供同名地图单元 "
                    f"{stem}.lotheader，可能占据同一世界坐标并造成地图错乱。"
                    + uncertainty_note
                ),
                group_key=f"map-cell:{stem}",
                mod_ids=[mod.mod_id for mod in mods_sorted],
                mod_uids=[mod.uid for mod in mods_sorted],
                paths=cell_paths,
                details=uncertainty_details
                + "\n".join(f"{mod.mod_id} — {path}" for mod, path in entries),
                winner_uid=winner.uid,
                ranking_uncertain=ranking_uncertain,
            )
        )

    # ------------------------------------------------------------------ 循环依赖（复用 sorter 的硬约束图）
    try:
        sorted_result = sort_mods(mods, rules, enabled_uid_list)
        for cycle in sorted_result.cycles:
            cycle_uids = [
                enabled_by_id[mod_id.casefold()].uid
                for mod_id in cycle
                if mod_id.casefold() in enabled_by_id
            ]
            issues.append(_cycle_issue(cycle, cycle_uids))
    except Exception as exc:  # pragma: no cover - 防御性兜底；正常纯函数不会走到
        issues.append(
            ConflictIssue(
                code=ISSUE_CYCLE,
                severity=SEVERITY_ERROR,
                title="循环依赖检测失败",
                message=f"排序约束图无法构建：{exc}",
                group_key="cycle:graph-error",
            )
        )

    ignored = set(ignored_keys or [])
    for issue in issues:
        issue.ignored = issue.group_key in ignored

    result = CheckResult(issues=issues)
    result.issues = result.sorted_issues()
    return result


class PureStem:
    """轻量取文件名主干，避免在热路径里反复构造 Path。"""

    @staticmethod
    def from_path(name: str) -> str:
        leaf = name.replace("\\", "/").rsplit("/", 1)[-1]
        if "." in leaf and not leaf.startswith("."):
            return leaf.rsplit(".", 1)[0]
        return leaf
