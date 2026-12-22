"""MOD 分层与约束排序。

优先级从高到低：

1. ``require`` / ``loadModAfter`` / ``loadModBefore``；
2. ``manual_overrides`` 的 force_layer / force_after / force_before；
3. ``layers[].priority`` 数值越小越早；
4. 同层时按名称、ID 的稳定字典序。

以上 1、2 都是硬约束：只要缺少目标、目标未启用或形成环，``SortResult.ok`` 就为 False。
界面拖拽后的手动顺序通过 ``validate_manual_order`` 独立检查硬约束；锁定位置则用于
“智能排序”时保持指定行不动。核心函数是同步纯计算，必须由后台 Worker 调用。
"""

from __future__ import annotations

import heapq
import re
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .models import ModInfo, RulesConfig, SortResult


_TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u3400-\u9fff]+")
_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _tokenize(text: str) -> list[str]:
    spaced = _CAMEL_BOUNDARY_RE.sub(" ", text)
    return [token.casefold() for token in _TOKEN_RE.findall(spaced)]


def _keyword_matches(keyword: str, raw_text: str, tokens: list[str], joined: str) -> bool:
    keyword_folded = keyword.strip().casefold()
    if not keyword_folded:
        return False
    if not keyword_folded.isascii():
        return keyword_folded in raw_text
    keyword_tokens = _tokenize(keyword_folded)
    if not keyword_tokens:
        return False
    if len(keyword_tokens) == 1:
        token = keyword_tokens[0]
        if token in tokens:
            return True
        # 英文短词（cn / zh / ui / ai / lib 等）必须命中独立 token，避免 cn 命中 function。
        if token == "lib" and ("library" in tokens or "libs" in tokens):
            return True
    # 在连续 token 的边界上比对（忽略空格/下划线），例如 errorMagnifier / Error Magnifier。
    # 不能直接在去空格的整串中做子串搜索：alt + chinese 会误命中 tchinese。
    compact = "".join(keyword_tokens)
    max_tokens = max(1, len(keyword_tokens) + 2)
    for start in range(len(tokens)):
        accumulated = ""
        for end in range(start, min(len(tokens), start + max_tokens)):
            accumulated += tokens[end]
            if accumulated == compact:
                return True
            if len(accumulated) >= len(compact):
                break
    return False


def _pattern_matches(pattern: str, paths: list[str]) -> bool:
    needle = pattern.replace("\\", "/").casefold().strip()
    while needle.startswith("./"):
        needle = needle[2:]
    if not needle:
        return False
    for raw_path in paths:
        path = raw_path.replace("\\", "/").casefold()
        if path == needle or path.startswith(needle):
            return True
    return False


def classify_mod(mod: ModInfo, rules: RulesConfig) -> tuple[str, str]:
    """按层定义在 rules.json 中的先后顺序做首个命中分类。

    ``force_layer`` 是最高优先级的手动硬约束。匹配证据包括名称/文件夹/ID 中的关键词，
    以及有效层内全部文件的路径模式（含被冲突检查忽略的翻译目录）。
    """
    layer_map = rules.layer_map
    forced = {
        str(mod_id).casefold(): layer_id
        for mod_id, layer_id in rules.manual_overrides.force_layer.items()
    }
    forced_id = forced.get(mod.mod_id.casefold())
    if forced_id is not None:
        if forced_id in layer_map:
            return forced_id, f"manual_overrides.force_layer → {forced_id}"
        return rules.default_layer_id, f"无效的 force_layer {forced_id!r}，回退到默认层"

    raw_text = " ".join((mod.name, mod.folder_name, mod.mod_id)).casefold()
    tokens = _tokenize(" ".join((mod.name, mod.folder_name, mod.mod_id)))
    joined = "".join(tokens)
    paths = list(mod.all_paths) if mod.all_paths else [item.rel_path for item in mod.files]

    ordered_layers = sorted(
        enumerate(rules.layers), key=lambda pair: (pair[1].priority, pair[0])
    )
    scored: list[tuple[int, int, int, int, str, str]] = []
    for index, layer in ordered_layers:
        keyword_hits = [
            keyword
            for keyword in layer.keywords
            if _keyword_matches(keyword, raw_text, tokens, joined)
        ]
        pattern_hits = [
            pattern for pattern in layer.file_patterns if _pattern_matches(pattern, paths)
        ]
        if keyword_hits or pattern_hits:
            # 文件证据比纯名称更可靠：路径模式按长度计分（具体文件高于宽泛目录），
            # 每个命中的关键词加 12 分。纯翻译模组即使名称里带 Combat，也会因
            # translate 路径与“汉化/补丁”关键词归入最终覆盖层，而不是机制层。
            keyword_score = len(keyword_hits) * 12
            pattern_score = sum(
                max(8, len(pattern.replace("\\", "/").casefold().strip()))
                for pattern in pattern_hits
            )
            score = keyword_score + pattern_score
            evidence: list[str] = []
            if keyword_hits:
                shown = "、".join(keyword_hits[:4])
                suffix = " 等" if len(keyword_hits) > 4 else ""
                evidence.append(f"关键词 {shown}{suffix}")
            if pattern_hits:
                shown = "、".join(pattern_hits[:2])
                suffix = " 等" if len(pattern_hits) > 2 else ""
                evidence.append(f"路径 {shown}{suffix}")
            scored.append(
                (
                    -score,
                    layer.priority,
                    index,
                    -pattern_score,
                    layer.id,
                    "；".join(evidence),
                )
            )

    if scored:
        _neg_score, _priority, _index, _neg_pattern, layer_id, evidence = min(scored)
        return layer_id, f"命中 {layer_id} 层（{evidence}）"

    return rules.default_layer_id, f"未命中分层规则，使用默认层 {rules.default_layer_id}"


@dataclass
class _Context:
    selected: list[ModInfo]
    by_id: dict[str, ModInfo]
    installed_by_id: dict[str, ModInfo]
    mods_by_uid: dict[str, ModInfo]
    problems: list[str] = field(default_factory=list)
    edges: dict[str, set[str]] = field(default_factory=dict)
    edge_reasons: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    layer_by_mod: dict[str, str] = field(default_factory=dict)
    priority_by_mod: dict[str, int] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    cycles: list[list[str]] = field(default_factory=list)
    nodes: list[str] = field(default_factory=list)

    def add_problem(self, message: str) -> None:
        if message not in self.problems:
            self.problems.append(message)

    def add_edge(self, before: str, after: str, reason: str) -> None:
        self.edges.setdefault(before, set()).add(after)
        reasons = self.edge_reasons.setdefault((before, after), [])
        if reason not in reasons:
            reasons.append(reason)

    def key(self, mod_id: str) -> tuple[int, str, str]:
        mod = self.by_id[mod_id.casefold()]
        return (
            self.priority_by_mod[mod_id],
            mod.display_name.casefold(),
            mod_id.casefold(),
        )


def _selected_mods(
    mods: Sequence[ModInfo], enabled_uids: Iterable[str] | None
) -> tuple[list[ModInfo], dict[str, ModInfo], list[str]]:
    mods_by_uid = {mod.uid: mod for mod in mods}
    problems: list[str] = []
    if enabled_uids is None:
        candidates = sorted(
            (mod for mod in mods if mod.selectable),
            key=lambda mod: (mod.display_name.casefold(), mod.mod_id.casefold(), mod.uid),
        )
    else:
        if not isinstance(enabled_uids, (list, tuple)):
            enabled_sequence = sorted(enabled_uids, key=str)
        else:
            enabled_sequence = list(enabled_uids)
        candidates = []
        for uid in enabled_sequence:
            mod = mods_by_uid.get(uid)
            if mod is None:
                problems.append(f"已启用列表包含不存在的模组条目：{uid}")
            else:
                candidates.append(mod)

    selected: list[ModInfo] = []
    by_id: dict[str, ModInfo] = {}
    for mod in candidates:
        if not mod.available:
            problems.append(
                f"已启用模组 {mod.display_name} 不适用于目标版本：{mod.unavailable_reason}"
            )
            continue
        if not mod.mod_id.strip():
            problems.append(f"模组 {mod.folder_name or mod.mod_root} 缺少 id，无法参与排序")
            continue
        folded = mod.mod_id.casefold()
        if folded in by_id:
            problems.append(
                f"启用了重复的模组 ID：{mod.mod_id}（{by_id[folded].folder_name} / "
                f"{mod.folder_name}）；无法确定唯一规范排序对象，覆盖胜负与排序排名均不确定，"
                "排序与导出已锁定。"
            )
            continue
        by_id[folded] = mod
        selected.append(mod)
    return selected, by_id, problems


def _find_cycles(nodes: list[str], edges: dict[str, set[str]]) -> list[list[str]]:
    """Kosaraju 强连通分量，返回所有长度 > 1 或自环的环。"""
    if not nodes:
        return []
    index_of = {node: index for index, node in enumerate(nodes)}
    adjacency = {
        node: sorted((nxt for nxt in edges.get(node, set()) if nxt in index_of), key=index_of.__getitem__)
        for node in nodes
    }
    reverse: dict[str, list[str]] = {node: [] for node in nodes}
    for node in nodes:
        for nxt in adjacency[node]:
            reverse[nxt].append(node)

    visited: set[str] = set()
    finish: list[str] = []
    for start in nodes:
        if start in visited:
            continue
        visited.add(start)
        stack: list[tuple[str, int]] = [(start, 0)]
        while stack:
            node, cursor = stack[-1]
            neighbors = adjacency[node]
            if cursor < len(neighbors):
                stack[-1] = (node, cursor + 1)
                nxt = neighbors[cursor]
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append((nxt, 0))
            else:
                stack.pop()
                finish.append(node)

    assigned: set[str] = set()
    cycles: list[list[str]] = []
    for start in reversed(finish):
        if start in assigned:
            continue
        assigned.add(start)
        component: list[str] = []
        stack = [start]
        while stack:
            node = stack.pop()
            component.append(node)
            for previous in reverse[node]:
                if previous not in assigned:
                    assigned.add(previous)
                    stack.append(previous)
        if len(component) > 1 or start in edges.get(start, set()):
            component.sort(key=index_of.__getitem__)
            cycles.append(component)
    cycles.sort(key=lambda component: index_of[component[0]])
    return cycles


def _prepare(
    mods: Sequence[ModInfo], rules: RulesConfig, enabled_uids: Iterable[str] | None
) -> _Context:
    selected, by_id, problems = _selected_mods(mods, enabled_uids)
    mods_by_uid = {mod.uid: mod for mod in mods}
    installed_by_id: dict[str, ModInfo] = {}
    for mod in sorted(
        (item for item in mods if item.selectable),
        key=lambda item: (item.display_name.casefold(), item.mod_id.casefold(), item.uid),
    ):
        installed_by_id.setdefault(mod.mod_id.casefold(), mod)
    ctx = _Context(
        selected=selected,
        by_id=by_id,
        installed_by_id=installed_by_id,
        mods_by_uid=mods_by_uid,
        problems=list(problems),
        nodes=[mod.mod_id for mod in selected],
    )
    for node in ctx.nodes:
        ctx.edges[node] = set()
    layer_map = rules.layer_map

    # 手动 force_layer 的目标缺失/未启用同样是硬约束失败。
    for raw_mod_id, layer_id in rules.manual_overrides.force_layer.items():
        folded = str(raw_mod_id).casefold()
        if folded not in by_id:
            installed = installed_by_id.get(folded)
            suffix = "已安装但未启用" if installed else "不存在"
            ctx.add_problem(
                f"manual_overrides.force_layer 指向的模组 {raw_mod_id} {suffix}"
            )
        if layer_id not in layer_map:
            ctx.add_problem(
                f"manual_overrides.force_layer[{raw_mod_id}] 引用了未定义的层 {layer_id!r}"
            )

    for mod in selected:
        layer_id, reason = classify_mod(mod, rules)
        if layer_id not in layer_map:
            layer_id = rules.default_layer_id
        ctx.layer_by_mod[mod.mod_id] = layer_id
        ctx.priority_by_mod[mod.mod_id] = layer_map[layer_id].priority
        ctx.reasons[mod.mod_id] = reason

    def resolve_target(raw_target: str, owner: ModInfo, label: str) -> ModInfo | None:
        folded = raw_target.casefold()
        target = by_id.get(folded)
        if target is not None:
            return target
        installed = installed_by_id.get(folded)
        if installed is not None:
            ctx.add_problem(
                f"{owner.mod_id} 的 {label} 目标 {raw_target} 已安装但未启用"
            )
        else:
            ctx.add_problem(f"{owner.mod_id} 的 {label} 目标 {raw_target} 不存在")
        return None

    for mod in selected:
        for raw_target in mod.require:
            target = resolve_target(raw_target, mod, "require")
            if target is not None:
                ctx.add_edge(target.mod_id, mod.mod_id, "require")
        for raw_target in mod.load_mod_after:
            target = resolve_target(raw_target, mod, "loadModAfter")
            if target is not None:
                ctx.add_edge(target.mod_id, mod.mod_id, "loadModAfter")
        for raw_target in mod.load_mod_before:
            target = resolve_target(raw_target, mod, "loadModBefore")
            if target is not None:
                ctx.add_edge(mod.mod_id, target.mod_id, "loadModBefore")

    for field_name, relation in (("force_after", "after"), ("force_before", "before")):
        mapping = getattr(rules.manual_overrides, field_name)
        label = f"manual_overrides.{field_name}"
        for raw_mod_id, raw_targets in mapping.items():
            owner = by_id.get(str(raw_mod_id).casefold())
            if owner is None:
                installed = installed_by_id.get(str(raw_mod_id).casefold())
                suffix = "已安装但未启用" if installed else "不存在"
                ctx.add_problem(f"{label} 指向的模组 {raw_mod_id} {suffix}")
                continue
            targets = [raw_targets] if isinstance(raw_targets, str) else list(raw_targets)
            for raw_target in targets:
                target = by_id.get(str(raw_target).casefold())
                if target is None:
                    installed = installed_by_id.get(str(raw_target).casefold())
                    suffix = "已安装但未启用" if installed else "不存在"
                    ctx.add_problem(
                        f"{label}[{raw_mod_id}] 目标 {raw_target} {suffix}"
                    )
                    continue
                if relation == "after":
                    ctx.add_edge(target.mod_id, owner.mod_id, field_name)
                else:
                    ctx.add_edge(owner.mod_id, target.mod_id, field_name)

    ctx.cycles = _find_cycles(ctx.nodes, ctx.edges)
    for cycle in ctx.cycles:
        if len(cycle) == 1:
            ctx.add_problem(f"检测到自依赖环：{cycle[0]} 必须先于自身")
        else:
            ctx.add_problem("检测到循环依赖：" + " → ".join(cycle + [cycle[0]]))
    return ctx


def _result_from_context(
    ctx: _Context,
    *,
    order: list[str],
    ok: bool,
    strategy: str,
    locked_ids: list[str],
) -> SortResult:
    return SortResult(
        order=list(order),
        ok=ok,
        strategy=strategy,
        messages=list(ctx.problems),
        cycles=[list(cycle) for cycle in ctx.cycles],
        layer_by_mod=dict(ctx.layer_by_mod),
        priority_by_mod=dict(ctx.priority_by_mod),
        reasons=dict(ctx.reasons),
        locked_ids=list(locked_ids),
    )


def _base_and_locked_ids(
    ctx: _Context,
    base_order_uids: Iterable[str] | None,
    locked_uids: Iterable[str] | None,
) -> tuple[list[str], set[str]]:
    seen: set[str] = set()
    base_ids: list[str] = []
    for uid in base_order_uids or []:
        mod = ctx.mods_by_uid.get(uid)
        if mod is None:
            continue
        canonical = ctx.by_id.get(mod.mod_id.casefold())
        if canonical is None or canonical.uid != uid:
            continue
        if canonical.mod_id not in seen:
            seen.add(canonical.mod_id)
            base_ids.append(canonical.mod_id)
    for mod in ctx.selected:
        if mod.mod_id not in seen:
            seen.add(mod.mod_id)
            base_ids.append(mod.mod_id)

    locked_ids: set[str] = set()
    for uid in locked_uids or []:
        mod = ctx.mods_by_uid.get(uid)
        if mod is None:
            continue
        canonical = ctx.by_id.get(mod.mod_id.casefold())
        if canonical is not None and canonical.uid == uid:
            locked_ids.add(canonical.mod_id)
    return base_ids, locked_ids


def _topological_auto(
    ctx: _Context, base_ids: list[str], locked_ids: set[str]
) -> tuple[list[str] | None, str | None]:
    """Kahn + 最小堆；存在锁定行时保持它们在 base_order 中的精确下标。"""
    nodes = ctx.nodes
    if ctx.cycles:
        return None, None
    if not nodes:
        return [], None
    indegree = {node: 0 for node in nodes}
    for source in nodes:
        for target in ctx.edges[source]:
            indegree[target] += 1

    if not locked_ids:
        heap: list[tuple[tuple[int, str, str], str]] = []
        for node in nodes:
            if indegree[node] == 0:
                heapq.heappush(heap, (ctx.key(node), node))
        order: list[str] = []
        while heap:
            _key, node = heapq.heappop(heap)
            order.append(node)
            for target in ctx.edges[node]:
                indegree[target] -= 1
                if indegree[target] == 0:
                    heapq.heappush(heap, (ctx.key(target), target))
        if len(order) != len(nodes):
            return None, "邻接图意外成环，无法完成拓扑排序"
        return order, None

    n = len(base_ids)
    if n != len(nodes):
        return None, "锁定排序的基础顺序与启用模组数量不一致"
    locked_positions = {
        index: node for index, node in enumerate(base_ids) if node in locked_ids
    }
    locked_position_of = {node: index for index, node in locked_positions.items()}
    reverse: dict[str, set[str]] = {node: set() for node in nodes}
    for source in nodes:
        for target in ctx.edges[source]:
            reverse[target].add(source)

    def edge_reason(source: str, target: str) -> str:
        reasons = ctx.edge_reasons.get((source, target), [])
        return " / ".join(reasons) if reasons else "硬约束"

    def describe_direct_pending(locked_node: str) -> str:
        """列出锁定模组尚未放置的直接前置，以及该边来自哪种硬约束。"""
        pending = sorted(
            (source for source in reverse[locked_node] if source not in placed), key=ctx.key
        )
        parts: list[str] = []
        for source in pending:
            if source in locked_position_of:
                state = f"锁定在第 {locked_position_of[source] + 1} 位"
            else:
                state = "尚未放置"
            parts.append(f"{source}（{edge_reason(source, locked_node)}，{state}）")
        return "、".join(parts) if parts else "（无直接未放置前置，可能存在间接约束）"

    def collect_ancestors(target: str) -> set[str]:
        seen: set[str] = set()
        stack = list(reverse[target])
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(reverse[current])
        return seen

    ancestors = {
        node: collect_ancestors(node) for node in locked_positions.values()
    }
    available: set[str] = {
        node
        for node in nodes
        if indegree[node] == 0 and node not in locked_ids
    }
    placed: set[str] = set()
    order = []
    for position in range(n):
        if position in locked_positions:
            node = locked_positions[position]
            if node in placed:
                return None, f"锁定位置冲突：{node} 已在其他位置放置"
            if indegree[node] != 0:
                return None, (
                    f"无法固定锁定模组 {node} 在第 {position + 1} 位：未满足的前置依赖为 "
                    f"{describe_direct_pending(node)}。可考虑解锁 {node}，或先调整上述前置模组的"
                    f"启用/锁定状态，使它们能在第 {position + 1} 位之前加载。"
                )
        else:
            if not available:
                ready_locked = sorted(
                    (
                        locked
                        for locked in locked_ids
                        if locked not in placed and indegree[locked] == 0
                    ),
                    key=lambda locked: (locked_position_of.get(locked, 10**9), ctx.key(locked)),
                )
                if ready_locked:
                    details: list[str] = []
                    for locked_node in ready_locked:
                        locked_position = locked_position_of.get(locked_node, -1) + 1
                        waiting = sorted(
                            (
                                target
                                for target in ctx.edges[locked_node]
                                if target not in placed and target != locked_node
                            ),
                            key=ctx.key,
                        )
                        if waiting:
                            waiting_text = "、".join(
                                f"{target}（{edge_reason(locked_node, target)}"
                                + ("，锁定中" if target in locked_ids else "，尚未放置")
                                + "）"
                                for target in waiting
                            )
                            details.append(
                                f"{locked_node} 锁定于第 {locked_position} 位，"
                                f"但 {waiting_text}仍需先等待它"
                            )
                        else:
                            details.append(f"{locked_node} 锁定于第 {locked_position} 位")
                    unlock_text = "、".join(node for node in ready_locked)
                    return None, (
                        f"无法继续在第 {position + 1} 位放置模组：当前可立即加载的锁定模组 "
                        f"{unlock_text} 尚未到其固定位置。" + "；".join(details) + "。"
                        f"可考虑解锁 {unlock_text}，或把对应锁定位置前移到第 {position + 1} 位"
                        "之前再试。"
                    )
                remaining_locked = sorted(
                    (locked for locked in locked_ids if locked not in placed),
                    key=lambda locked: (locked_position_of.get(locked, 10**9), ctx.key(locked)),
                )
                remaining_text = "、".join(
                    f"{locked}（第 {locked_position_of.get(locked, -1) + 1} 位）"
                    for locked in remaining_locked
                ) or "（无）"
                return None, (
                    f"无法继续在第 {position + 1} 位放置模组：剩余锁定模组 {remaining_text} "
                    "均未就绪。可考虑解锁这些模组，或调整其锁定位置与手动顺序后重试。"
                )
            next_locked_position = next(
                (index for index in sorted(locked_positions) if index > position), None
            )
            chosen: str | None = None
            if next_locked_position is not None:
                locked_node = locked_positions[next_locked_position]
                required = {
                    ancestor
                    for ancestor in ancestors[locked_node]
                    if ancestor not in placed and ancestor not in locked_ids
                }
                unlocked_slots = sum(
                    1
                    for index in range(position, next_locked_position)
                    if index not in locked_positions
                )
                if len(required) >= unlocked_slots:
                    forced = available & required
                    if not forced:
                        blocked_predecessors = sorted(
                            {
                                predecessor
                                for required_node in required
                                for predecessor in reverse[required_node]
                                if predecessor not in placed
                            },
                            key=ctx.key,
                        )
                        locked_blockers = [
                            blocked
                            for blocked in blocked_predecessors
                            if blocked in locked_ids and blocked != locked_node
                        ]
                        unlock_targets = sorted(
                            {locked_node, *locked_blockers}, key=ctx.key
                        )
                        blocker_text = "、".join(locked_blockers) or "无"
                        return None, (
                            f"无法在保持锁定位置的同时为第 {next_locked_position + 1} 位的锁定模组 "
                            f"{locked_node} 补齐前置依赖：未满足的直接前置为 "
                            f"{describe_direct_pending(locked_node)}；阻塞链涉及的锁定模组为 "
                            f"{blocker_text}。可考虑解锁 {'、'.join(unlock_targets)}，或调整其锁定"
                            "位置/先手动调整顺序后重试。"
                        )
                    chosen = min(forced, key=ctx.key)
            if chosen is None:
                chosen = min(available, key=ctx.key)
            available.discard(chosen)
            node = chosen
        placed.add(node)
        order.append(node)
        for target in ctx.edges[node]:
            indegree[target] -= 1
            if (
                indegree[target] == 0
                and target not in placed
                and target not in locked_ids
            ):
                available.add(target)
    return order, None


def sort_mods(
    mods: Sequence[ModInfo],
    rules: RulesConfig,
    enabled_uids: Iterable[str] | None = None,
    base_order_uids: Iterable[str] | None = None,
    locked_uids: Iterable[str] | None = None,
) -> SortResult:
    """按硬约束 + 分层权重自动排序。

    ``base_order_uids`` 是当前界面顺序（全部启用行）；被锁定的行在该顺序中的精确下标
    会被保留。即使缺失依赖或存在环，也会返回可展示的 ``order`` 供预览，但 ``ok=False``，
    导出层必须据此拒绝写出 Mods= 配置。
    """
    ctx = _prepare(mods, rules, enabled_uids)
    base_ids, locked_ids = _base_and_locked_ids(ctx, base_order_uids, locked_uids)
    locked_list = [node for node in base_ids if node in locked_ids]
    if ctx.cycles:
        return _result_from_context(
            ctx, order=base_ids, ok=False, strategy="auto", locked_ids=locked_list
        )
    order, failure = _topological_auto(ctx, base_ids, locked_ids)
    if order is None:
        if failure:
            ctx.add_problem(failure)
        return _result_from_context(
            ctx, order=base_ids, ok=False, strategy="auto", locked_ids=locked_list
        )
    return _result_from_context(
        ctx,
        order=order,
        ok=not ctx.problems,
        strategy="auto",
        locked_ids=locked_list,
    )


def validate_manual_order(
    mods: Sequence[ModInfo],
    rules: RulesConfig,
    enabled_uids: Iterable[str],
    order_uids: Sequence[str],
) -> SortResult:
    """验证拖拽后的手动顺序是否满足所有硬约束（不重新按层排序）。"""
    ctx = _prepare(mods, rules, enabled_uids)
    canonical: list[str] = []
    seen: set[str] = set()
    for uid in order_uids:
        mod = ctx.mods_by_uid.get(uid)
        canonical_mod = (
            ctx.by_id.get(mod.mod_id.casefold()) if mod is not None else None
        )
        if mod is None or canonical_mod is None or canonical_mod.uid != mod.uid:
            ctx.add_problem("手动顺序包含未启用或已不存在的模组条目")
            continue
        mod_id = canonical_mod.mod_id
        if mod_id in seen:
            ctx.add_problem(f"手动顺序中 {mod_id} 出现了多次")
            continue
        seen.add(mod_id)
        canonical.append(mod_id)
    for mod in ctx.selected:
        if mod.mod_id not in seen:
            canonical.append(mod.mod_id)
            ctx.add_problem(f"手动顺序缺少已启用的模组 {mod.mod_id}，已追加到末尾")

    position = {mod_id: index for index, mod_id in enumerate(canonical)}
    for source in ctx.nodes:
        for target in ctx.edges[source]:
            if source == target:
                # 自环已由循环依赖检测记录；这里不再重复。
                continue
            if position[source] > position[target]:
                reasons = " / ".join(ctx.edge_reasons.get((source, target), []))
                ctx.add_problem(
                    f"手动顺序违反硬约束：{source} 必须先于 {target}"
                    + (f"（{reasons}）" if reasons else "")
                )
    ok = not ctx.problems and not ctx.cycles and len(canonical) == len(ctx.selected)
    return _result_from_context(
        ctx, order=canonical, ok=ok, strategy="manual", locked_ids=[]
    )
