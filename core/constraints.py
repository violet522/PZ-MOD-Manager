"""约束语义：硬前置 require 与条件/可选顺序约束的解析。

分类：

* **硬约束**：``mod.info`` 的 ``require``（缺失或已安装但未启用 → ERROR 阻断）、
  ``incompatible``（双方启用 → ERROR）、``force_layer``（目标缺失/未启用或层无效 →
  ERROR）、以及已启用约束形成的循环依赖。
* **可选/条件顺序约束**：``loadModAfter`` / ``loadModBefore``、
  ``manual_overrides.force_after`` / ``force_before``、``optional_after`` /
  ``optional_before`` / ``after_if_present`` / ``before_if_present`` /
  ``optional_constraints``。仅当声明方与目标模组都在当前启用集合中时，才加入
  拓扑排序边并参与手动顺序校验；否则跳过并记录为 INFO（不阻断排序/导出）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from .models import ModInfo, RulesConfig


@dataclass(frozen=True)
class ResolvedOrderEdge:
    """已满足触发条件、需要加入排序图的条件顺序边。"""

    before: ModInfo
    after: ModInfo
    relation: str  # "after" | "before"
    source: str
    owner: str
    target: str


@dataclass(frozen=True)
class SkippedOptionalRule:
    """因任一方未安装/未启用而跳过（仅 INFO）的条件顺序约束。"""

    source: str
    relation: str
    owner: str
    target: str
    owner_state: str  # "enabled" | "disabled" | "missing"
    target_state: str
    message: str
    group_key: str


@dataclass
class ConditionalOrderResolution:
    edges: list[ResolvedOrderEdge] = field(default_factory=list)
    skipped: list[SkippedOptionalRule] = field(default_factory=list)


def _state_text(raw_id: str, state: str) -> str:
    if state == "disabled":
        return f"{raw_id} 已安装但未启用"
    return f"{raw_id} 未安装"


def resolve_conditional_order_constraints(
    enabled_by_id: Mapping[str, ModInfo],
    installed_by_id: Mapping[str, ModInfo],
    rules: RulesConfig,
) -> ConditionalOrderResolution:
    """按当前启用集合解析全部条件顺序约束。

    键统一 casefold 匹配；只有声明方与目标都出现在 ``enabled_by_id`` 时才生成边。
    任何一方未安装/未启用都生成 ``SkippedOptionalRule``（用于 INFO 诊断与状态栏
    计数），但不会进入 ``SortResult.messages`` / 问题列表，也不阻断导出。
    """
    resolution = ConditionalOrderResolution()

    def add(raw_owner: str, raw_target: str, relation: str, source: str) -> None:
        owner_text = str(raw_owner).strip()
        target_text = str(raw_target).strip()
        owner_key = owner_text.casefold()
        target_key = target_text.casefold()
        owner = enabled_by_id.get(owner_key)
        target = enabled_by_id.get(target_key)
        if owner is not None and target is not None:
            before, after = (target, owner) if relation == "after" else (owner, target)
            resolution.edges.append(
                ResolvedOrderEdge(
                    before=before,
                    after=after,
                    relation=relation,
                    source=source,
                    owner=owner.mod_id,
                    target=target.mod_id,
                )
            )
            return

        if owner is not None:
            owner_state = "enabled"
        elif owner_key in installed_by_id:
            owner_state = "disabled"
        else:
            owner_state = "missing"
        if target is not None:
            target_state = "enabled"
        elif target_key in installed_by_id:
            target_state = "disabled"
        else:
            target_state = "missing"

        reasons: list[str] = []
        if owner_state != "enabled":
            reasons.append("声明方 " + _state_text(owner_text, owner_state))
        if target_state != "enabled":
            reasons.append("目标 " + _state_text(target_text, target_state))
        relation_text = "之后" if relation == "after" else "之前"
        display_owner = owner.mod_id if owner is not None else owner_text
        display_target = target.mod_id if target is not None else target_text
        message = (
            f"{source}：{display_owner} 在 {display_target} {relation_text}"
            f" — {'；'.join(reasons)}；可选约束已跳过"
        )
        resolution.skipped.append(
            SkippedOptionalRule(
                source=source,
                relation=relation,
                owner=display_owner,
                target=display_target,
                owner_state=owner_state,
                target_state=target_state,
                message=message,
                group_key=(
                    f"{source.casefold()}:{owner_key}:{relation}:{target_key}"
                ),
            )
        )

    # 1) mod.info 的 loadModAfter / loadModBefore（旧字段，默认条件顺序语义）。
    #    遍历所有已安装可启用 MOD：若声明方或目标未启用，也记录为跳过的可选约束。
    for mod in installed_by_id.values():
        for raw_target in mod.load_mod_after:
            add(mod.mod_id, raw_target, "after", "loadModAfter")
        for raw_target in mod.load_mod_before:
            add(mod.mod_id, raw_target, "before", "loadModBefore")

    # 2) rules.json manual_overrides 的 force_after / force_before（旧字段，默认条件语义）。
    for field_name, relation in (
        ("force_after", "after"),
        ("force_before", "before"),
    ):
        mapping = getattr(rules.manual_overrides, field_name)
        for raw_owner, raw_targets in mapping.items():
            targets = (
                [raw_targets] if isinstance(raw_targets, str) else list(raw_targets)
            )
            for raw_target in targets:
                add(
                    str(raw_owner),
                    str(raw_target),
                    relation,
                    f"manual_overrides.{field_name}",
                )

    # 3) 显式 optional/after_if_present 条件顺序规则。
    for attribute, relation in (
        ("optional_after", "after"),
        ("optional_before", "before"),
    ):
        mapping = getattr(rules, attribute)
        for raw_owner, raw_targets in mapping.items():
            targets = (
                [raw_targets] if isinstance(raw_targets, str) else list(raw_targets)
            )
            for raw_target in targets:
                add(str(raw_owner), str(raw_target), relation, attribute)
    return resolution


def skipped_optional_messages(
    resolution: ConditionalOrderResolution,
) -> list[str]:
    return [item.message for item in resolution.skipped]
