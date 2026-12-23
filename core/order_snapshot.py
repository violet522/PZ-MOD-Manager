"""统一状态快照（pz-mod-state/1）：启用/禁用、顺序、锁定与忽略状态。

快照只保存 ``mod_id``，载入或扫描后按当前结果做大小写不敏感匹配：

* 快照中的 MOD 恢复其 enabled/disabled、locked 与启用项相对顺序；
* 当前新发现的 MOD 默认未启用（进入 disabled 集合与 ``new_mod_ids``），不清空/重排既有顺序；
* 快照中有但当前没有的 MOD 进入 ``removed_mod_ids`` 并温和跳过；
* 兼容读取 v1.3.0 的 legacy ``pz-mod-order/1``（无 disabled 列表，其余当前 MOD 视为新发现）。

所有读写都只针对用户显式选择的快照或程序自身的自动状态文件，不会接触游戏本体、
MOD 或存档。
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from .exporter import ensure_safe_destination, write_text_atomic
from .models import ModInfo
from .scanner import normalize_version_text


STATE_SNAPSHOT_SCHEMA = "pz-mod-state/1"
LEGACY_ORDER_SNAPSHOT_SCHEMA = "pz-mod-order/1"
# 兼容旧导入名：现在指向统一状态 schema。
ORDER_SNAPSHOT_SCHEMA = STATE_SNAPSHOT_SCHEMA
AUTO_STATE_FILENAME = "last_state.json"
STATE_SNAPSHOT_FILENAME = "pz-mod-state.json"
_SUPPORTED_SCHEMAS = {STATE_SNAPSHOT_SCHEMA, LEGACY_ORDER_SNAPSHOT_SCHEMA}


class OrderSnapshotError(ValueError):
    """状态快照格式无效、字段缺失或类型错误。"""


@dataclass
class OrderSnapshot:
    schema: str
    target_version: str
    enabled_mod_ids: list[str]
    locked_mod_ids: list[str]
    ignored_keys: list[str] = field(default_factory=list)
    disabled_mod_ids: list[str] = field(default_factory=list)

    @property
    def is_legacy(self) -> bool:
        return self.schema == LEGACY_ORDER_SNAPSHOT_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "target_version": self.target_version,
            "enabled_mod_ids": list(self.enabled_mod_ids),
            "disabled_mod_ids": list(self.disabled_mod_ids),
            "locked_mod_ids": list(self.locked_mod_ids),
            "ignored_keys": list(self.ignored_keys),
        }


@dataclass
class SnapshotApplyPlan:
    enabled_uids: list[str]
    disabled_uids: list[str]
    locked_uids: list[str]
    order_uids: list[str]
    ignored_keys: list[str]
    new_mod_ids: list[str] = field(default_factory=list)
    removed_mod_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def missing_mod_ids(self) -> list[str]:
        """向后兼容别名：v1.3.0 的 ``missing_mod_ids`` 现在就是 removed。"""
        return self.removed_mod_ids


def _clean_ids(value: Any, field_name: str, *, required: bool = True) -> list[str]:
    if value is None and not required:
        return []
    if not isinstance(value, list):
        raise OrderSnapshotError(f"状态快照字段 {field_name} 必须是字符串数组")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise OrderSnapshotError(f"状态快照字段 {field_name} 第 {index + 1} 项必须是字符串")
        cleaned = item.strip()
        if not cleaned or "\n" in cleaned or "\r" in cleaned:
            raise OrderSnapshotError(f"状态快照字段 {field_name} 第 {index + 1} 项为空或包含换行")
        result.append(cleaned)
    return result


def _clean_ignored(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise OrderSnapshotError("状态快照字段 ignored_keys 必须是字符串数组")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise OrderSnapshotError(f"状态快照字段 ignored_keys 第 {index + 1} 项必须是字符串")
        if item.strip():
            result.append(item)
    return list(dict.fromkeys(result))


def order_snapshot_from_dict(data: Any) -> OrderSnapshot:
    if not isinstance(data, dict):
        raise OrderSnapshotError("状态快照必须是 JSON 对象")
    schema = data.get("schema")
    if schema not in _SUPPORTED_SCHEMAS:
        raise OrderSnapshotError(
            f"不支持的状态快照 schema：{schema!r}（需要 {STATE_SNAPSHOT_SCHEMA}；"
            f"仍兼容旧的 {LEGACY_ORDER_SNAPSHOT_SCHEMA}）"
        )
    version = data.get("target_version")
    if not isinstance(version, str):
        raise OrderSnapshotError("状态快照字段 target_version 必须是字符串")
    try:
        target_version = normalize_version_text(version)
    except ValueError as exc:
        raise OrderSnapshotError(str(exc)) from exc
    for key in ("enabled_mod_ids", "locked_mod_ids"):
        if key not in data:
            raise OrderSnapshotError(f"状态快照缺少必需字段 {key}")
    return OrderSnapshot(
        schema=schema,
        target_version=target_version,
        enabled_mod_ids=_clean_ids(data["enabled_mod_ids"], "enabled_mod_ids"),
        locked_mod_ids=_clean_ids(data["locked_mod_ids"], "locked_mod_ids"),
        ignored_keys=_clean_ignored(data.get("ignored_keys", [])),
        # 新 schema 要求保存 disabled 列表；读取时为兼容 legacy/手工文件允许缺省。
        disabled_mod_ids=_clean_ids(data.get("disabled_mod_ids", []), "disabled_mod_ids"),
    )


def build_order_snapshot(
    target_version: str,
    enabled_mod_ids: Iterable[str],
    locked_mod_ids: Iterable[str],
    ignored_keys: Iterable[str] = (),
    *,
    disabled_mod_ids: Iterable[str] = (),
) -> OrderSnapshot:
    return order_snapshot_from_dict(
        {
            "schema": STATE_SNAPSHOT_SCHEMA,
            "target_version": target_version,
            "enabled_mod_ids": list(enabled_mod_ids),
            "disabled_mod_ids": list(disabled_mod_ids),
            "locked_mod_ids": list(locked_mod_ids),
            "ignored_keys": list(ignored_keys),
        }
    )


def render_order_snapshot(snapshot: OrderSnapshot) -> str:
    return json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2) + "\n"


def default_state_path(
    *,
    frozen: bool | None = None,
    executable: str | os.PathLike[str] | None = None,
    app_root: str | os.PathLike[str] | None = None,
) -> Path:
    """自动状态文件路径：冻结版在 exe 同级；源码运行在项目根目录。"""
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    if is_frozen:
        exe_path = Path(executable if executable is not None else sys.executable).expanduser()
        try:
            base = exe_path.resolve().parent
        except OSError:
            base = exe_path.parent
    elif app_root is not None:
        base = Path(app_root).expanduser()
    else:
        base = Path(__file__).resolve().parent.parent
    return base / AUTO_STATE_FILENAME


def export_order_snapshot_file(
    destination: str | os.PathLike[str],
    snapshot: OrderSnapshot,
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    """显式另存状态快照；与其它导出共用目标保护与原子写。"""
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, render_order_snapshot(snapshot)))


def load_order_snapshot_file(path: str | os.PathLike[str]) -> OrderSnapshot:
    snapshot_path = Path(path).expanduser()
    try:
        text = snapshot_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise OrderSnapshotError(f"无法读取状态快照 {snapshot_path}：{exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise OrderSnapshotError(f"状态快照不是有效 JSON：{exc}") from exc
    return order_snapshot_from_dict(data)


def apply_order_snapshot(
    snapshot: OrderSnapshot,
    mods: Sequence[ModInfo],
    current_target_version: str = "",
) -> SnapshotApplyPlan:
    """把快照做增量合并到当前扫描结果（大小写不敏感、按出现次数映射）。

    - enabled / disabled 分别按列表顺序匹配当前可启用 MOD；同 ID 多副本按
      出现顺序逐个占用，不会重复使用同一个 UID；
    - 当前可用但未被快照任一列表占用的 MOD 是新发现项：默认未启用，记入
      ``new_mod_ids``，并且绝不改变由快照恢复的 enabled 顺序；
    - 快照任一列表中有、当前没有的 ID 进入 ``removed_mod_ids``（按 ID 去重）；
    - 锁定项只在已恢复启用的 MOD 中匹配；其余异常写入 ``warnings``。
    """
    selectable = [mod for mod in mods if mod.selectable]
    candidates: dict[str, list[ModInfo]] = {}
    for mod in selectable:
        candidates.setdefault(mod.mod_id.casefold(), []).append(mod)

    claimed: set[str] = set()

    def claim(raw_id: str) -> ModInfo | None:
        for candidate in candidates.get(raw_id.casefold(), []):
            if candidate.uid not in claimed:
                claimed.add(candidate.uid)
                return candidate
        return None

    enabled_uids: list[str] = []
    enabled_mods: list[ModInfo] = []
    disabled_uids: list[str] = []
    removed: list[str] = []
    removed_folded: set[str] = set()
    for raw_id in snapshot.enabled_mod_ids:
        matched = claim(raw_id)
        if matched is None:
            folded = raw_id.casefold()
            if folded not in removed_folded:
                removed_folded.add(folded)
                removed.append(raw_id)
            continue
        enabled_uids.append(matched.uid)
        enabled_mods.append(matched)
    for raw_id in snapshot.disabled_mod_ids:
        matched = claim(raw_id)
        if matched is None:
            folded = raw_id.casefold()
            if folded not in removed_folded:
                removed_folded.add(folded)
                removed.append(raw_id)
            continue
        disabled_uids.append(matched.uid)

    new_mods = [mod for mod in selectable if mod.uid not in claimed]
    new_mod_ids = [mod.mod_id for mod in new_mods]
    disabled_uids.extend(mod.uid for mod in new_mods)

    enabled_by_folded: dict[str, list[str]] = {}
    for mod in enabled_mods:
        enabled_by_folded.setdefault(mod.mod_id.casefold(), []).append(mod.uid)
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
            if folded not in removed_folded and folded not in ignored_locked_folded:
                ignored_locked_folded.add(folded)
                ignored_locked.append(raw_id)
            continue
        consumed_locked.add(match)
        locked_uids.append(match)

    warnings: list[str] = []
    if ignored_locked:
        warnings.append(
            "快照中的部分锁定项未对应已启用 MOD，已忽略："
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
                f"状态快照保存于目标版本 {snapshot.target_version}，当前为 {current_normalized}；"
                "未更改当前目标版本，硬约束与 B42 分层可能不同，请核对后扫描或重新排序。"
            )
    return SnapshotApplyPlan(
        enabled_uids=enabled_uids,
        disabled_uids=disabled_uids,
        locked_uids=locked_uids,
        order_uids=list(enabled_uids),
        ignored_keys=list(snapshot.ignored_keys),
        new_mod_ids=new_mod_ids,
        removed_mod_ids=removed,
        warnings=warnings,
    )
