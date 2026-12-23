"""排序快照（pz-mod-order/1）：显式保存/载入启用顺序、锁定与忽略状态。

快照仅保存 ``mod_id``，载入时按当前扫描结果做大小写不敏感匹配；当前未安装的
MOD 会被温和跳过，不会报错。所有读写都只针对用户显式选择的快照 JSON 文件，
不会接触游戏本体、MOD 或存档。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from .exporter import ensure_safe_destination, write_text_atomic
from .models import ModInfo
from .scanner import normalize_version_text


ORDER_SNAPSHOT_SCHEMA = "pz-mod-order/1"


class OrderSnapshotError(ValueError):
    """排序快照格式无效、字段缺失或类型错误。"""


@dataclass
class OrderSnapshot:
    schema: str
    target_version: str
    enabled_mod_ids: list[str]
    locked_mod_ids: list[str]
    ignored_keys: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "target_version": self.target_version,
            "enabled_mod_ids": list(self.enabled_mod_ids),
            "locked_mod_ids": list(self.locked_mod_ids),
            "ignored_keys": list(self.ignored_keys),
        }


@dataclass
class SnapshotApplyPlan:
    enabled_uids: list[str]
    locked_uids: list[str]
    order_uids: list[str]
    ignored_keys: list[str]
    missing_mod_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _clean_ids(value: Any, field_name: str, *, required: bool = True) -> list[str]:
    if value is None and not required:
        return []
    if not isinstance(value, list):
        raise OrderSnapshotError(f"排序快照字段 {field_name} 必须是字符串数组")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise OrderSnapshotError(f"排序快照字段 {field_name} 第 {index + 1} 项必须是字符串")
        cleaned = item.strip()
        if not cleaned or "\n" in cleaned or "\r" in cleaned:
            raise OrderSnapshotError(f"排序快照字段 {field_name} 第 {index + 1} 项为空或包含换行")
        result.append(cleaned)
    return result


def _clean_ignored(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise OrderSnapshotError("排序快照字段 ignored_keys 必须是字符串数组")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise OrderSnapshotError(f"排序快照字段 ignored_keys 第 {index + 1} 项必须是字符串")
        if item.strip():
            result.append(item)
    return list(dict.fromkeys(result))


def order_snapshot_from_dict(data: Any) -> OrderSnapshot:
    if not isinstance(data, dict):
        raise OrderSnapshotError("排序快照必须是 JSON 对象")
    schema = data.get("schema")
    if schema != ORDER_SNAPSHOT_SCHEMA:
        raise OrderSnapshotError(
            f"不支持的排序快照 schema：{schema!r}（需要 {ORDER_SNAPSHOT_SCHEMA}）；"
            "请用“保存排序”生成的 pz-mod-order.json"
        )
    version = data.get("target_version")
    if not isinstance(version, str):
        raise OrderSnapshotError("排序快照字段 target_version 必须是字符串")
    try:
        target_version = normalize_version_text(version)
    except ValueError as exc:
        raise OrderSnapshotError(str(exc)) from exc
    for key in ("enabled_mod_ids", "locked_mod_ids"):
        if key not in data:
            raise OrderSnapshotError(f"排序快照缺少必需字段 {key}")
    return OrderSnapshot(
        schema=ORDER_SNAPSHOT_SCHEMA,
        target_version=target_version,
        enabled_mod_ids=_clean_ids(data["enabled_mod_ids"], "enabled_mod_ids"),
        locked_mod_ids=_clean_ids(data["locked_mod_ids"], "locked_mod_ids"),
        ignored_keys=_clean_ignored(data.get("ignored_keys", [])),
    )


def build_order_snapshot(
    target_version: str,
    enabled_mod_ids: Iterable[str],
    locked_mod_ids: Iterable[str],
    ignored_keys: Iterable[str] = (),
) -> OrderSnapshot:
    return order_snapshot_from_dict(
        {
            "schema": ORDER_SNAPSHOT_SCHEMA,
            "target_version": target_version,
            "enabled_mod_ids": list(enabled_mod_ids),
            "locked_mod_ids": list(locked_mod_ids),
            "ignored_keys": list(ignored_keys),
        }
    )


def render_order_snapshot(snapshot: OrderSnapshot) -> str:
    return json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2) + "\n"


def export_order_snapshot_file(
    destination: str | os.PathLike[str],
    snapshot: OrderSnapshot,
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    """显式另存排序快照；与其它导出共用目标保护与原子写。"""
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, render_order_snapshot(snapshot)))


def load_order_snapshot_file(path: str | os.PathLike[str]) -> OrderSnapshot:
    snapshot_path = Path(path).expanduser()
    try:
        text = snapshot_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise OrderSnapshotError(f"无法读取排序快照 {snapshot_path}：{exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise OrderSnapshotError(f"排序快照不是有效 JSON：{exc}") from exc
    return order_snapshot_from_dict(data)


def apply_order_snapshot(
    snapshot: OrderSnapshot,
    mods: Sequence[ModInfo],
    current_target_version: str = "",
) -> SnapshotApplyPlan:
    """把快照的 mod_id 列表映射到当前扫描结果（大小写不敏感）。

    出现多次的同名 ID 按顺序逐个匹配（支持同时启用重复安装副本的快照）；
    无法匹配的 ID 记入 ``missing_mod_ids`` 并跳过。锁定项只在已恢复启用的
    MOD 中匹配；锁定项缺失或未在启用列表中的情况写入 ``warnings``。
    """
    candidates: dict[str, list[ModInfo]] = {}
    for mod in mods:
        if mod.selectable:
            candidates.setdefault(mod.mod_id.casefold(), []).append(mod)
    used: set[str] = set()
    enabled_uids: list[str] = []
    missing: list[str] = []
    missing_folded: set[str] = set()
    for raw_id in snapshot.enabled_mod_ids:
        folded = raw_id.casefold()
        match = next(
            (mod for mod in candidates.get(folded, []) if mod.uid not in used),
            None,
        )
        if match is None:
            if folded not in missing_folded:
                missing_folded.add(folded)
                missing.append(raw_id)
            continue
        used.add(match.uid)
        enabled_uids.append(match.uid)

    mod_by_uid = {mod.uid: mod for mod in mods}
    enabled_by_folded: dict[str, list[str]] = {}
    for uid in enabled_uids:
        mod = mod_by_uid[uid]
        enabled_by_folded.setdefault(mod.mod_id.casefold(), []).append(uid)
    locked_uids: list[str] = []
    consumed_locked: set[str] = set()
    ignored_locked: list[str] = []
    ignored_locked_folded: set[str] = set()
    for raw_id in snapshot.locked_mod_ids:
        folded = raw_id.casefold()
        match = next(
            (uid for uid in enabled_by_folded.get(folded, []) if uid not in consumed_locked),
            None,
        )
        if match is None:
            if folded not in missing_folded and folded not in ignored_locked_folded:
                ignored_locked_folded.add(folded)
                ignored_locked.append(raw_id)
            continue
        consumed_locked.add(match)
        locked_uids.append(match)

    warnings: list[str] = []
    if ignored_locked:
        warnings.append(
            "快照中的部分锁定项未对应快照中的已启用 MOD，已忽略："
            + "、".join(ignored_locked[:6])
            + ("…" if len(ignored_locked) > 6 else "")
        )
    if current_target_version:
        try:
            current_normalized = normalize_version_text(current_target_version)
        except ValueError:
            current_normalized = str(current_target_version)
        if current_normalized != snapshot.target_version:
            warnings.append(
                f"排序快照保存于目标版本 {snapshot.target_version}，当前为 {current_normalized}；"
                "未更改当前目标版本，硬约束与 B42 分层可能不同，请核对后扫描或重新排序。"
            )
    return SnapshotApplyPlan(
        enabled_uids=enabled_uids,
        locked_uids=locked_uids,
        order_uids=list(enabled_uids),
        ignored_keys=list(snapshot.ignored_keys),
        missing_mod_ids=missing,
        warnings=warnings,
    )
