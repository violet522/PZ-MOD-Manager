"""数据模型与规则加载。

本模块只包含纯数据结构和纯函数，不依赖 Qt，也不执行任何界面操作。
所有磁盘读取都在后台任务中调用这里提供的函数。
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


SEVERITY_ERROR = "ERROR"
SEVERITY_WARNING = "WARNING"
SEVERITY_INFO = "INFO"
SEVERITY_ORDER = {SEVERITY_ERROR: 0, SEVERITY_WARNING: 1, SEVERITY_INFO: 2}

LOG_SEVERITY_ERROR = "ERROR"
LOG_SEVERITY_WARN = "WARN"
LOG_SEVERITY_INFO = "INFO"

LAYOUT_LEGACY = "legacy"
LAYOUT_B42 = "b42"


class RuleError(ValueError):
    """rules.json 无法读取或不符合要求。"""


class ExportError(ValueError):
    """导出目标或导出内容不安全/不合法。"""


class ExportBlockedError(ExportError):
    """硬约束未满足，禁止导出可执行的加载顺序。"""


class OperationCancelled(RuntimeError):
    """后台任务被更新的任务取代；调用方不应把此异常展示成错误。"""


def _string_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise RuleError(f"{field_name} 必须是字符串数组")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise RuleError(f"{field_name} 只能包含字符串")
        if item.strip():
            result.append(item.strip())
    return result


def _normalize_ordering_override(value: Any, field_name: str) -> dict[str, list[str]]:
    """把 force_after / force_before 规范成 ``{模组: [目标模组, ...]}``。

    支持两种写法：

    * ``{"ModA": ["ModB", "ModC"]}``（UI 默认写法）
    * ``[["ModA", "ModB"], ...]``（成对写法）

    对 force_after 而言，每一对表示 ``ModA 在 ModB 之后``；
    对 force_before 而言，每一对表示 ``ModA 在 ModB 之前``。
    """
    if value is None:
        return {}
    result: dict[str, list[str]] = {}
    if isinstance(value, dict):
        for mod_id, targets in value.items():
            if not isinstance(mod_id, str) or not mod_id.strip():
                raise RuleError(f"{field_name} 的键必须是非空模组 ID")
            if isinstance(targets, str):
                items = [targets]
            elif isinstance(targets, (list, tuple)):
                items = list(targets)
            else:
                raise RuleError(f"{field_name}[{mod_id}] 必须是模组 ID 或 ID 数组")
            cleaned: list[str] = []
            for target in items:
                if not isinstance(target, str) or not target.strip():
                    raise RuleError(f"{field_name}[{mod_id}] 包含无效目标")
                cleaned.append(target.strip())
            _append_unique(result.setdefault(mod_id.strip(), []), cleaned)
        return result
    if isinstance(value, (list, tuple)):
        for pair in value:
            if (
                not isinstance(pair, (list, tuple))
                or len(pair) != 2
                or not all(isinstance(part, str) and part.strip() for part in pair)
            ):
                raise RuleError(f"{field_name} 的成对写法必须是 [模组ID, 目标ID]")
            source, target = pair[0].strip(), pair[1].strip()
            _append_unique(result.setdefault(source, []), [target])
        return result
    raise RuleError(f"{field_name} 必须是对象或成对数组")


def _append_unique(target: list[Any], values: Iterable[Any]) -> None:
    for item in values:
        if item not in target:
            target.append(item)


def _merge_order_map(target: dict[str, list[str]], extra: dict[str, list[str]]) -> None:
    for owner, targets in extra.items():
        _append_unique(target.setdefault(owner, []), targets)


def _normalize_optional_targets(value: Any, field_name: str) -> list[str]:
    if isinstance(value, str):
        items: list[Any] = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise RuleError(f"{field_name} 必须是模组 ID 或 ID 数组")
    cleaned: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise RuleError(f"{field_name} 包含无效目标")
        cleaned.append(item.strip())
    if not cleaned:
        raise RuleError(f"{field_name} 不能为空")
    return cleaned


def _collect_optional_order_rules(
    root: dict[str, Any], overrides_data: dict[str, Any]
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """收集条件顺序约束（after_if_present / optional_* / optional_constraints）。

    兼容多种写法：
    - 顶层或 manual_overrides 下 ``optional_after`` / ``after_if_present`` /
      ``optional_before`` / ``before_if_present``（对象映射或成对数组）；
    - 顶层 ``optional`` 对象：含 after/before 键的束，或直接 ``{声明方: [目标...]}``
      （视为可选 after）；
    - ``optional_constraints`` / ``optional_rules`` 数组：每项可写
      ``{"mod_id"/"owner": "声明方", "after"/"after_if_present": [...], "before": [...]}``，
      或无 owner 的 ``{"after": {声明方: [目标...]}, "before": {...}}``。
    - 旧 ``manual_overrides.force_after`` / ``force_before`` 保留原字段，由
      constraints 层按条件顺序语义解析（不在本函数返回中重复）。
    """
    after: dict[str, list[str]] = {}
    before: dict[str, list[str]] = {}

    def add_map(relation: str, raw: Any, field_name: str) -> None:
        normalized = _normalize_ordering_override(raw, field_name)
        _merge_order_map(after if relation == "after" else before, normalized)

    def add_owner_targets(owner: Any, value: Any, relation: str, field_name: str) -> None:
        if not isinstance(owner, str) or not owner.strip():
            raise RuleError(f"{field_name} 的声明方必须是非空模组 ID")
        targets = _normalize_optional_targets(value, field_name)
        _merge_order_map(
            after if relation == "after" else before,
            {owner.strip(): targets},
        )

    aliases = (
        ("optional_after", "after"),
        ("after_if_present", "after"),
        ("optional_before", "before"),
        ("before_if_present", "before"),
    )
    for container, prefix in ((overrides_data, "manual_overrides."), (root, "")):
        for key, relation in aliases:
            if key in container and container[key] not in (None, {}, []):
                add_map(relation, container[key], prefix + key)

    raw_optional = root.get("optional")
    if raw_optional is not None:
        if not isinstance(raw_optional, dict):
            raise RuleError("optional 必须是 JSON 对象")
        bundle_keys = [key for key, _relation in aliases if key in raw_optional]
        if bundle_keys:
            for key, relation in aliases:
                if key in raw_optional and raw_optional[key] not in (None, {}, []):
                    add_map(relation, raw_optional[key], f"optional.{key}")
        else:
            # 直接 {声明方: 目标...}：视为可选 after（若目标是对象则报错）。
            add_map("after", raw_optional, "optional")

    for key in ("optional_constraints", "optional_rules"):
        raw = root.get(key)
        if raw is None:
            continue
        field_name = key
        if isinstance(raw, dict):
            if any(
                sub in raw
                for sub in ("after", "after_if_present", "before", "before_if_present")
            ):
                for sub, relation in (
                    ("after", "after"),
                    ("after_if_present", "after"),
                    ("before", "before"),
                    ("before_if_present", "before"),
                ):
                    if sub in raw and raw[sub] not in (None, {}, []):
                        add_map(relation, raw[sub], f"{field_name}.{sub}")
            else:
                add_map("after", raw, field_name)
            continue
        if not isinstance(raw, (list, tuple)):
            raise RuleError(f"{field_name} 必须是数组或对象")
        for index, item in enumerate(raw):
            item_field = f"{field_name}[{index}]"
            if not isinstance(item, dict):
                raise RuleError(f"{item_field} 必须是 JSON 对象")
            owner = item.get("mod_id", item.get("owner"))
            if owner is None:
                handled = False
                for sub, relation in (
                    ("after", "after"),
                    ("after_if_present", "after"),
                    ("before", "before"),
                    ("before_if_present", "before"),
                ):
                    if sub in item and item[sub] not in (None, {}, []):
                        add_map(relation, item[sub], f"{item_field}.{sub}")
                        handled = True
                if not handled:
                    raise RuleError(
                        f"{item_field} 缺少 mod_id/owner 或 after/before 映射"
                    )
                continue
            handled = False
            for sub, relation in (
                ("after", "after"),
                ("after_if_present", "after"),
                ("before", "before"),
                ("before_if_present", "before"),
            ):
                if sub in item and item[sub] is not None:
                    add_owner_targets(owner, item[sub], relation, f"{item_field}.{sub}")
                    handled = True
            if "relation" in item and ("targets" in item or "target" in item):
                relation = str(item.get("relation", "")).strip().casefold()
                if relation not in ("after", "before"):
                    raise RuleError(f"{item_field}.relation 只能是 after 或 before")
                value = item.get("targets", item.get("target"))
                add_owner_targets(owner, value, relation, f"{item_field}.target")
                handled = True
            if not handled:
                raise RuleError(f"{item_field} 缺少 after/before 目标")
    return after, before


@dataclass
class LayerRule:
    id: str
    name: str
    priority: int
    keywords: list[str] = field(default_factory=list)
    file_patterns: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "priority": self.priority,
            "name": self.name,
            "keywords": list(self.keywords),
            "file_patterns": list(self.file_patterns),
        }


@dataclass
class ConflictDetectionRules:
    check_extensions: list[str] = field(default_factory=list)
    ignore_filenames: list[str] = field(default_factory=list)
    ignore_path_substrings: list[str] = field(default_factory=list)
    high_risk_paths: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_extensions": list(self.check_extensions),
            "ignore_filenames": list(self.ignore_filenames),
            "ignore_path_substrings": list(self.ignore_path_substrings),
            "high_risk_paths": list(self.high_risk_paths),
        }


@dataclass
class ConsolePattern:
    name: str
    regex: str
    severity: str = LOG_SEVERITY_ERROR

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "regex": self.regex, "severity": self.severity}


@dataclass
class ManualOverrides:
    """手动覆盖。

    ``force_layer`` 是硬覆盖；``force_after`` / ``force_before`` 是条件顺序约束：
    仅当声明方与目标模组都已启用时生效（缺失/未启用目标只记录 INFO 跳过）。
    """

    force_layer: dict[str, str] = field(default_factory=dict)
    force_after: dict[str, list[str]] = field(default_factory=dict)
    force_before: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "force_layer": dict(self.force_layer),
            "force_after": copy.deepcopy(self.force_after),
            "force_before": copy.deepcopy(self.force_before),
        }

    def is_empty(self) -> bool:
        return not (self.force_layer or self.force_after or self.force_before)


@dataclass
class RulesConfig:
    version: str
    description: str
    layers: list[LayerRule]
    default_layer_id: str
    conflict_detection: ConflictDetectionRules
    console_error_patterns: list[ConsolePattern]
    manual_overrides: ManualOverrides = field(default_factory=ManualOverrides)
    # 可选/条件顺序约束（after_if_present / optional）：仅双方均已启用时加入排序边。
    optional_after: dict[str, list[str]] = field(default_factory=dict)
    optional_before: dict[str, list[str]] = field(default_factory=dict)
    source_path: str = ""

    @property
    def layer_map(self) -> dict[str, LayerRule]:
        return {layer.id: layer for layer in self.layers}

    def layer(self, layer_id: str) -> LayerRule:
        return self.layer_map[layer_id]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "description": self.description,
            "layers": [layer.to_dict() for layer in self.layers],
            "default_layer_id": self.default_layer_id,
            "conflict_detection": self.conflict_detection.to_dict(),
            "console_error_patterns": [
                pattern.to_dict() for pattern in self.console_error_patterns
            ],
            "manual_overrides": self.manual_overrides.to_dict(),
            "optional_after": copy.deepcopy(self.optional_after),
            "optional_before": copy.deepcopy(self.optional_before),
        }

    def clone(self) -> "RulesConfig":
        return copy.deepcopy(self)


def _require_mapping(value: Any, field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RuleError(f"{field_name} 必须是 JSON 对象")
    return value


def parse_rules(data: Any, source_path: str = "") -> RulesConfig:
    """校验并规范化 rules.json 内容。"""
    root = _require_mapping(data, "rules.json")
    raw_layers = root.get("layers")
    if not isinstance(raw_layers, list) or not raw_layers:
        raise RuleError("layers 必须是非空数组")

    layers: list[LayerRule] = []
    seen_layer_ids: set[str] = set()
    for index, raw_layer in enumerate(raw_layers):
        layer_data = _require_mapping(raw_layer, f"layers[{index}]")
        layer_id = layer_data.get("id")
        if not isinstance(layer_id, str) or not layer_id.strip():
            raise RuleError(f"layers[{index}].id 必须是非空字符串")
        layer_id = layer_id.strip()
        if layer_id in seen_layer_ids:
            raise RuleError(f"layers 中存在重复的 id：{layer_id}")
        seen_layer_ids.add(layer_id)
        priority = layer_data.get("priority")
        if isinstance(priority, bool) or not isinstance(priority, (int, float)):
            raise RuleError(f"layers[{layer_id}].priority 必须是数字")
        name = layer_data.get("name", layer_id)
        if not isinstance(name, str):
            raise RuleError(f"layers[{layer_id}].name 必须是字符串")
        keywords = _string_list(layer_data.get("keywords", []), f"layers[{layer_id}].keywords")
        patterns = _string_list(
            layer_data.get("file_patterns", []), f"layers[{layer_id}].file_patterns"
        )
        layers.append(
            LayerRule(
                id=layer_id,
                name=name,
                priority=int(priority),
                keywords=keywords,
                file_patterns=patterns,
            )
        )

    default_layer_id = root.get("default_layer_id", layers[-1].id)
    if not isinstance(default_layer_id, str) or default_layer_id not in seen_layer_ids:
        raise RuleError("default_layer_id 必须引用已定义的层")

    detection_data = _require_mapping(root.get("conflict_detection", {}), "conflict_detection")
    extensions = _string_list(
        detection_data.get("check_extensions", []), "conflict_detection.check_extensions"
    )
    extensions = [
        extension.lower() if extension.startswith(".") else "." + extension.lower()
        for extension in extensions
    ]
    detection = ConflictDetectionRules(
        check_extensions=extensions or [".lua", ".txt", ".xml", ".info"],
        ignore_filenames=_string_list(
            detection_data.get("ignore_filenames", []),
            "conflict_detection.ignore_filenames",
        ),
        ignore_path_substrings=_string_list(
            detection_data.get("ignore_path_substrings", []),
            "conflict_detection.ignore_path_substrings",
        ),
        high_risk_paths=_string_list(
            detection_data.get("high_risk_paths", []),
            "conflict_detection.high_risk_paths",
        ),
    )

    raw_patterns = root.get("console_error_patterns", [])
    if not isinstance(raw_patterns, list):
        raise RuleError("console_error_patterns 必须是数组")
    patterns: list[ConsolePattern] = []
    seen_pattern_names: set[str] = set()
    for index, raw_pattern in enumerate(raw_patterns):
        pattern_data = _require_mapping(raw_pattern, f"console_error_patterns[{index}]")
        name = pattern_data.get("name")
        regex = pattern_data.get("regex")
        if not isinstance(name, str) or not name.strip():
            raise RuleError(f"console_error_patterns[{index}].name 必须是非空字符串")
        if not isinstance(regex, str) or not regex:
            raise RuleError(f"console_error_patterns[{index}].regex 必须是非空字符串")
        try:
            re.compile(regex)
        except re.error as exc:
            raise RuleError(f"日志正则无效（{name}）：{exc}") from exc
        severity = str(pattern_data.get("severity", LOG_SEVERITY_ERROR)).upper()
        if severity == "WARNING":
            severity = LOG_SEVERITY_WARN
        if severity not in {LOG_SEVERITY_ERROR, LOG_SEVERITY_WARN, LOG_SEVERITY_INFO}:
            raise RuleError(f"日志规则 {name} 的 severity 只能是 ERROR / WARN / INFO")
        if name in seen_pattern_names:
            raise RuleError(f"console_error_patterns 中存在重复名称：{name}")
        seen_pattern_names.add(name)
        patterns.append(ConsolePattern(name=name, regex=regex, severity=severity))

    overrides_data = _require_mapping(
        root.get("manual_overrides", {}), "manual_overrides"
    )
    force_layer_raw = overrides_data.get("force_layer", {}) or {}
    if not isinstance(force_layer_raw, dict):
        raise RuleError("manual_overrides.force_layer 必须是对象")
    force_layer: dict[str, str] = {}
    for mod_id, layer_id in force_layer_raw.items():
        if not isinstance(mod_id, str) or not mod_id.strip():
            raise RuleError("manual_overrides.force_layer 的键必须是非空模组 ID")
        if not isinstance(layer_id, str) or layer_id not in seen_layer_ids:
            raise RuleError(
                f"manual_overrides.force_layer[{mod_id}] 引用了未定义的层：{layer_id!r}"
            )
        force_layer[mod_id.strip()] = layer_id

    overrides = ManualOverrides(
        force_layer=force_layer,
        force_after=_normalize_ordering_override(
            overrides_data.get("force_after", {}), "manual_overrides.force_after"
        ),
        force_before=_normalize_ordering_override(
            overrides_data.get("force_before", {}), "manual_overrides.force_before"
        ),
    )
    optional_after, optional_before = _collect_optional_order_rules(root, overrides_data)

    return RulesConfig(
        version=str(root.get("version", "1.0")),
        description=str(root.get("description", "")),
        layers=layers,
        default_layer_id=default_layer_id,
        conflict_detection=detection,
        console_error_patterns=patterns,
        manual_overrides=overrides,
        optional_after=optional_after,
        optional_before=optional_before,
        source_path=source_path,
    )


def load_rules(path: str | os.PathLike[str]) -> RulesConfig:
    """读取 rules.json。调用方必须位于后台线程。"""
    rules_path = Path(path)
    try:
        text = rules_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise RuleError(f"无法读取规则文件 {rules_path}：{exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuleError(
            f"规则文件不是有效 JSON（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}"
        ) from exc
    return parse_rules(data, source_path=str(rules_path.resolve()))


@dataclass
class FileInfo:
    """一个参与冲突检查的文件。"""

    rel_path: str
    abs_path: str
    size: int = 0
    sha256: str = ""
    layer: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "rel_path": self.rel_path,
            "abs_path": self.abs_path,
            "size": self.size,
            "sha256": self.sha256,
            "layer": self.layer,
        }


@dataclass
class ModInfo:
    """扫描得到的模组描述。

    ``files`` 为合并 B42 版本层后、经过忽略规则筛选的“有效待检文件清单”。
    ``total_file_count`` / ``ignored_file_count`` 则是原始文件统计。
    ``content_roots`` 按覆盖优先级从低到高排列（例如 common → 42.13）。
    """

    mod_id: str = ""
    name: str = ""
    description: str = ""
    authors: list[str] = field(default_factory=list)
    version: str = ""
    require: list[str] = field(default_factory=list)
    load_mod_after: list[str] = field(default_factory=list)
    load_mod_before: list[str] = field(default_factory=list)
    incompatible: list[str] = field(default_factory=list)
    folder_name: str = ""
    mod_root: str = ""
    content_root: str = ""
    content_roots: list[str] = field(default_factory=list)
    layer_label: str = "legacy"
    layers: list[str] = field(default_factory=list)
    layout: str = LAYOUT_LEGACY
    source: str = "local"
    workshop_id: str = ""
    target_version: str = ""
    files: list[FileInfo] = field(default_factory=list)
    # 有效层内的全部相对路径（包含被忽略的翻译等），仅用于分层特征匹配。
    all_paths: list[str] = field(default_factory=list)
    total_file_count: int = 0
    ignored_file_count: int = 0
    available: bool = True
    unavailable_reason: str = ""
    info_files: list[str] = field(default_factory=list)
    uid: str = field(init=False, default="")

    def __post_init__(self) -> None:
        normalized_root = os.path.normcase(os.path.abspath(self.mod_root)).replace("\\", "/")
        self.uid = "mod:" + normalized_root
        self.files.sort(key=lambda item: item.rel_path.casefold())
        self.info_files = list(dict.fromkeys(self.info_files))

    @property
    def selectable(self) -> bool:
        return bool(self.mod_id) and self.available

    @property
    def display_name(self) -> str:
        return self.name.strip() or self.folder_name or self.mod_id or "未命名模组"

    @property
    def source_label(self) -> str:
        if self.source == "workshop":
            return f"工坊 {self.workshop_id}" if self.workshop_id else "创意工坊"
        return "本地 MOD"

    @property
    def checkable_count(self) -> int:
        return len(self.files)

    def rel_paths(self) -> list[str]:
        return [item.rel_path for item in self.files]

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "id": self.mod_id,
            "name": self.display_name,
            "version": self.version,
            "authors": list(self.authors),
            "description": self.description,
            "require": list(self.require),
            "loadModAfter": list(self.load_mod_after),
            "loadModBefore": list(self.load_mod_before),
            "incompatible": list(self.incompatible),
            "folder": self.folder_name,
            "mod_root": self.mod_root,
            "content_root": self.content_root,
            "content_roots": list(self.content_roots),
            "layer_label": self.layer_label,
            "layers": list(self.layers),
            "layout": self.layout,
            "source": self.source,
            "workshop_id": self.workshop_id,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
            "total_file_count": self.total_file_count,
            "ignored_file_count": self.ignored_file_count,
            "checkable_file_count": len(self.files),
            "info_files": list(self.info_files),
        }


ISSUE_INVALID_MOD = "INVALID_MOD_INFO"
ISSUE_DUPLICATE_ID = "DUPLICATE_MOD_ID"
ISSUE_MISSING_REQUIRE = "MISSING_REQUIRE"
ISSUE_DISABLED_REQUIRE = "DISABLED_REQUIRE"
ISSUE_MISSING_ORDER_TARGET = "MISSING_ORDER_TARGET"
ISSUE_MISSING_OVERRIDE_TARGET = "MISSING_OVERRIDE_TARGET"
ISSUE_SKIPPED_OPTIONAL_RULE = "SKIPPED_OPTIONAL_RULE"
ISSUE_INVALID_OVERRIDE_LAYER = "INVALID_OVERRIDE_LAYER"
ISSUE_CYCLE = "CIRCULAR_DEPENDENCY"
ISSUE_INCOMPATIBLE = "INCOMPATIBLE_MODS"
ISSUE_FILE_OVERWRITE = "FILE_OVERWRITE"
ISSUE_MAP_OVERLAP = "MAP_OVERLAP"
ISSUE_SCAN_WARNING = "SCAN_WARNING"


@dataclass
class ConflictIssue:
    code: str
    severity: str
    title: str
    message: str
    group_key: str = ""
    mod_ids: list[str] = field(default_factory=list)
    mod_uids: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    details: str = ""
    ignored: bool = False
    winner_uid: str = ""
    # 同时启用重复 mod_id 时排序无唯一解：文件/地图覆盖的“胜者”只是预览估算。
    ranking_uncertain: bool = False

    @property
    def is_active(self) -> bool:
        return not self.ignored

    @property
    def location(self) -> str:
        return self.paths[0] if self.paths else ""

    @property
    def locus_uid(self) -> str:
        return self.winner_uid or (self.mod_uids[0] if self.mod_uids else "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "title": self.title,
            "message": self.message,
            "group_key": self.group_key,
            "mod_ids": list(self.mod_ids),
            "mod_uids": list(self.mod_uids),
            "paths": list(self.paths),
            "details": self.details,
            "ignored": self.ignored,
            "winner_uid": self.winner_uid,
            "ranking_uncertain": self.ranking_uncertain,
        }


@dataclass
class CheckResult:
    """检查结果。严重级别计数（error/warning/info_count）默认只统计**未忽略**项。

    被忽略的条目单独计入 ``ignored_count`` / ``ignored_error_count`` 等；它们只退出
    诊断与“错误级诊断阻断导出”的门槛，不会改变 ``SortResult.ok`` 所代表的硬约束结论。
    """

    issues: list[ConflictIssue] = field(default_factory=list)

    @property
    def active_issues(self) -> list[ConflictIssue]:
        return [issue for issue in self.issues if not issue.ignored]

    @property
    def ignored_issues(self) -> list[ConflictIssue]:
        return [issue for issue in self.issues if issue.ignored]

    def count(self, severity: str, include_ignored: bool = False) -> int:
        return sum(
            1
            for issue in self.issues
            if issue.severity == severity and (include_ignored or not issue.ignored)
        )

    def ignored_count_for(self, severity: str) -> int:
        return sum(1 for issue in self.ignored_issues if issue.severity == severity)

    @property
    def error_count(self) -> int:
        """未忽略的 ERROR 数（即仍阻断 Mods= 导出的错误级诊断数）。"""
        return self.count(SEVERITY_ERROR)

    @property
    def warning_count(self) -> int:
        return self.count(SEVERITY_WARNING)

    @property
    def info_count(self) -> int:
        return self.count(SEVERITY_INFO)

    @property
    def ignored_count(self) -> int:
        return len(self.ignored_issues)

    @property
    def ignored_error_count(self) -> int:
        return self.ignored_count_for(SEVERITY_ERROR)

    @property
    def ignored_warning_count(self) -> int:
        return self.ignored_count_for(SEVERITY_WARNING)

    @property
    def ignored_info_count(self) -> int:
        return self.ignored_count_for(SEVERITY_INFO)

    @property
    def active_error_count(self) -> int:
        """与 ``error_count`` 同义，名称强调“未忽略”。"""
        return self.error_count

    @property
    def skipped_optional_rules(self) -> list[str]:
        """未安装/未启用可选 MOD 而被跳过的条件顺序约束（仅 INFO 诊断）。"""
        return [
            issue.message
            for issue in self.active_issues
            if issue.code == ISSUE_SKIPPED_OPTIONAL_RULE
        ]

    @property
    def skipped_optional_count(self) -> int:
        return len(self.skipped_optional_rules)

    def sorted_issues(self) -> list[ConflictIssue]:
        return sorted(
            self.issues,
            key=lambda issue: (
                issue.ignored,
                SEVERITY_ORDER.get(issue.severity, 9),
                issue.code,
                issue.paths[0].casefold() if issue.paths else "",
                issue.title,
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "errors": self.error_count,
            "blocking_errors": self.error_count,
            "warnings": self.warning_count,
            "infos": self.info_count,
            "ignored": self.ignored_count,
            "ignored_errors": self.ignored_error_count,
            "ignored_warnings": self.ignored_warning_count,
            "ignored_infos": self.ignored_info_count,
            "skipped_optional_rules": self.skipped_optional_rules,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class SortResult:
    """拓扑排序结果。``order`` 始终只包含启用的模组 ID。"""

    order: list[str] = field(default_factory=list)
    ok: bool = True
    strategy: str = "auto"
    messages: list[str] = field(default_factory=list)
    cycles: list[list[str]] = field(default_factory=list)
    layer_by_mod: dict[str, str] = field(default_factory=dict)
    priority_by_mod: dict[str, int] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    locked_ids: list[str] = field(default_factory=list)
    # 未安装/未启用可选 MOD 导致跳过的条件顺序约束（仅 INFO，不阻断）。
    skipped_optional_rules: list[str] = field(default_factory=list)

    @property
    def skipped_optional_count(self) -> int:
        return len(self.skipped_optional_rules)

    def to_dict(self) -> dict[str, Any]:
        return {
            "order": list(self.order),
            "ok": self.ok,
            "strategy": self.strategy,
            "messages": list(self.messages),
            "cycles": [list(cycle) for cycle in self.cycles],
            "layer_by_mod": dict(self.layer_by_mod),
            "priority_by_mod": dict(self.priority_by_mod),
            "reasons": dict(self.reasons),
            "locked_ids": list(self.locked_ids),
            "skipped_optional_rules": list(self.skipped_optional_rules),
        }


@dataclass
class LogIssue:
    source_file: str
    line_no: int
    severity: str
    category: str
    message: str
    matched_text: str = ""
    stack_trace: str = ""
    related_mod_ids: list[str] = field(default_factory=list)
    related_mod_uids: list[str] = field(default_factory=list)

    @property
    def summary_line(self) -> str:
        text = self.message.strip().replace("\r", "")
        return text if len(text) <= 180 else text[:177] + "..."

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_file": self.source_file,
            "line_no": self.line_no,
            "severity": self.severity,
            "category": self.category,
            "message": self.message,
            "matched_text": self.matched_text,
            "stack_trace": self.stack_trace,
            "related_mod_ids": list(self.related_mod_ids),
            "related_mod_uids": list(self.related_mod_uids),
        }


@dataclass
class LogParseResult:
    issues: list[LogIssue] = field(default_factory=list)
    scanned_files: list[str] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0

    def count(self, severity: str) -> int:
        return sum(1 for issue in self.issues if issue.severity == severity)

    @property
    def error_count(self) -> int:
        return self.count(LOG_SEVERITY_ERROR)

    @property
    def warn_count(self) -> int:
        return self.count(LOG_SEVERITY_WARN)

    @property
    def info_count(self) -> int:
        return self.count(LOG_SEVERITY_INFO)

    @property
    def related_count(self) -> int:
        return sum(1 for issue in self.issues if issue.related_mod_ids)

    def sorted_issues(self) -> list[LogIssue]:
        order = {LOG_SEVERITY_ERROR: 0, LOG_SEVERITY_WARN: 1, LOG_SEVERITY_INFO: 2}
        return sorted(
            self.issues,
            key=lambda issue: (
                order.get(issue.severity, 9),
                issue.category,
                issue.source_file.casefold(),
                issue.line_no,
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "files": list(self.scanned_files),
            "missing_files": list(self.missing_files),
            "errors": self.error_count,
            "warnings": self.warn_count,
            "infos": self.info_count,
            "related": self.related_count,
            "issues": [issue.to_dict() for issue in self.issues],
        }
