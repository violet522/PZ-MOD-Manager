"""服务端配置、Markdown/JSON 报告、rules.json 与路径预设的显式导出。"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from .log_parser import LOG_FILENAMES
from .models import (
    LOG_SEVERITY_ERROR,
    LOG_SEVERITY_WARN,
    CheckResult,
    ExportError,
    LogParseResult,
    ModInfo,
    RulesConfig,
    SortResult,
)
from .scanner import normalize_version_text


TOOL_NAME = "PZ Mod Manager"
TOOL_VERSION = "1.8.0"
REPORT_SCHEMA = "pz-mod-manager-report/1"
PRESET_SCHEMA = "pz-mod-manager-preset/1"
SINGLEPLAYER_MANIFEST_FORMATS = ("newline", "semicolon", "comma")
SINGLEPLAYER_MANIFEST_LABELS = {
    "newline": "换行（每行一个 mod_id）",
    "semicolon": "分号分隔（;）",
    "comma": "逗号分隔（,）",
}


def collect_protected_roots(
    workshop_path: str = "",
    local_path: str = "",
    mods: Iterable[ModInfo] = (),
    extra: Iterable[str] = (),
) -> list[str]:
    roots: list[str] = []
    for value in (workshop_path, local_path):
        if str(value).strip():
            roots.append(str(Path(value).expanduser()))
    for mod in mods:
        roots.extend([mod.mod_root, *mod.content_roots])
    roots.extend(str(value) for value in extra if str(value).strip())
    return list(dict.fromkeys(roots))


def order_export_blockers(
    sort_result: SortResult,
    check_result: CheckResult,
) -> list[str]:
    """任何“可执行加载顺序”导出的共同阻断口径（服务端片段、单机纯 ID 清单）。

    阻断只来自
    （1）``SortResult.ok == False`` 的硬约束/重复 ID，（2）``CheckResult.error_count``
    统计的未忽略 ERROR。被忽略条目不再计入 error_count，因此“忽略错误”可放行由它
    引起的阻断；但硬约束失败与重复 ID 不因忽略而恢复可导出。
    """
    blockers: list[str] = []
    if not sort_result.ok:
        messages = [message for message in sort_result.messages if message]
        if messages:
            details = "；".join(messages[:2])
            if len(messages) > 2:
                details += f"；等共 {len(messages)} 项"
            blockers.append("硬约束未满足：" + details)
        else:
            blockers.append("硬约束未满足：存在未解决的排序约束")
    active_errors = check_result.error_count
    if active_errors > 0:
        blockers.append(
            f"仍有 {active_errors} 个未忽略的错误级诊断；请在“冲突诊断”中处理，"
            "或明确忽略后再导出"
        )
    return blockers


def server_export_blockers(
    sort_result: SortResult,
    check_result: CheckResult,
    config_text: str = "",
) -> list[str]:
    """服务端片段导出的阻断口径 = 顺序阻断 + 是否已生成片段文本。"""
    blockers = order_export_blockers(sort_result, check_result)
    if not blockers and not str(config_text).strip():
        blockers.append("尚未生成服务端配置片段")
    return blockers


def server_export_ready(
    sort_result: SortResult,
    check_result: CheckResult,
    config_text: str = "",
) -> bool:
    return not server_export_blockers(sort_result, check_result, config_text)


def _mods_in_order(mods: Sequence[ModInfo], order: Sequence[str]) -> list[ModInfo]:
    """按已校验顺序返回 ModInfo；重复/未知 ID 统一报 ExportError。"""
    by_id: dict[str, ModInfo] = {}
    for mod in mods:
        if mod.mod_id:
            by_id.setdefault(mod.mod_id, mod)
    seen: set[str] = set()
    entries: list[ModInfo] = []
    for mod_id in order:
        if mod_id in seen:
            raise ExportError(f"加载顺序包含重复的模组 ID：{mod_id}")
        seen.add(mod_id)
        mod = by_id.get(mod_id)
        if mod is None:
            raise ExportError(f"加载顺序引用了未知的模组 ID：{mod_id}")
        entries.append(mod)
    return entries


def render_server_config(mods: Sequence[ModInfo], order: Sequence[str]) -> str:
    """仅生成两行片段，绝不读取或重写完整 server .ini。"""
    entries = _mods_in_order(mods, order)
    mod_ids: list[str] = []
    workshop_ids: list[str] = []
    seen_workshop: set[str] = set()
    for mod in entries:
        mod_ids.append(mod.mod_id)
        if mod.workshop_id and mod.workshop_id not in seen_workshop:
            seen_workshop.add(mod.workshop_id)
            workshop_ids.append(mod.workshop_id)
    return "Mods=" + ";".join(mod_ids) + "\nWorkshopItems=" + ";".join(workshop_ids) + "\n"


def render_singleplayer_manifest(
    mods: Sequence[ModInfo],
    order: Sequence[str],
    manifest_format: str = "newline",
) -> str:
    """按当前加载顺序（先加载的在前）输出纯 mod_id 单机清单。

    返回文本不含用于写盘的结尾换行；``export_singleplayer_manifest`` 写非空文件时
    统一补一个结尾换行。``order`` 必须与 ``SortResult.order`` 一致且不含未知/重复 ID。
    """
    if manifest_format not in SINGLEPLAYER_MANIFEST_FORMATS:
        raise ExportError(
            f"未知的单机清单格式：{manifest_format!r}（支持 newline / semicolon / comma）"
        )
    mod_ids = [mod.mod_id for mod in _mods_in_order(mods, order)]
    if manifest_format == "newline":
        for mod_id in mod_ids:
            if "\n" in mod_id or "\r" in mod_id:
                raise ExportError(f"mod_id 含换行符，无法生成换行清单：{mod_id!r}")
        return "\n".join(mod_ids)
    delimiter = ";" if manifest_format == "semicolon" else ","
    for mod_id in mod_ids:
        if delimiter in mod_id or "\n" in mod_id or "\r" in mod_id:
            raise ExportError(
                f"mod_id 含分隔符 {delimiter!r} 或换行符，无法生成 {manifest_format} 清单：{mod_id!r}"
            )
    return delimiter.join(mod_ids)


def _map_folders_in_order(mods: Sequence[ModInfo], order: Sequence[str]) -> list[str]:
    """按加载顺序收集启用 MOD 的 media/maps/<文件夹>，大小写不敏感去重。"""
    map_names: list[str] = []
    seen: set[str] = set()
    for mod in _mods_in_order(mods, order):
        for rel_path in mod.all_paths:
            parts = rel_path.replace("\\", "/").split("/")
            if (
                len(parts) >= 4
                and parts[0].casefold() == "media"
                and parts[1].casefold() == "maps"
            ):
                map_name = parts[2].strip()
                if not map_name:
                    continue
                if "\n" in map_name or "\r" in map_name or map_name != parts[2]:
                    raise ExportError(f"地图文件夹名包含非法空白或换行，无法生成 default.txt：{parts[2]!r}")
                key = map_name.casefold()
                if key not in seen:
                    seen.add(key)
                    map_names.append(map_name)
    return map_names


def render_default_backup(mods: Sequence[ModInfo], order: Sequence[str]) -> str:
    """生成单机 Zomboid/mods/default.txt 结构的备份副本文本。

    结构遵循游戏实际格式::

        VERSION = 1,

        mods
        {
            mod = ModA,
            mod = ModB,
        }

        maps
        {
            map = SomeMapFolder,
        }

    ``mods`` 严格按 ``order``（先加载的在前）；``maps`` 按相同加载顺序收集启用
    MOD 有效层中的 ``media/maps/<文件夹>`` 并去重。本函数只生成文本，不读取或
    改写游戏目录；默认不凭空加入原版地图。
    """
    entries = _mods_in_order(mods, order)
    mod_ids = [mod.mod_id for mod in entries]
    for mod_id in mod_ids:
        if (
            not mod_id
            or mod_id != mod_id.strip()
            or "\n" in mod_id
            or "\r" in mod_id
        ):
            raise ExportError(
                f"mod_id 含换行或首尾空白，无法生成 default.txt：{mod_id!r}"
            )
    map_names = _map_folders_in_order(mods, order)
    lines = ["VERSION = 1,", "", "mods", "{"]
    lines.extend(f"    mod = {mod_id}," for mod_id in mod_ids)
    lines.extend(("}", "", "maps", "{"))
    lines.extend(f"    map = {map_name}," for map_name in map_names)
    lines.extend(("}", ""))
    return "\n".join(lines)


def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def build_report_data(
    *,
    mods: Sequence[ModInfo],
    rules: RulesConfig,
    target_version: str,
    workshop_path: str = "",
    local_path: str = "",
    enabled_uids: Iterable[str] = (),
    sort_result: SortResult | None = None,
    check_result: CheckResult | None = None,
    ignored_keys: Iterable[str] = (),
    log_result: LogParseResult | None = None,
    config_text: str = "",
    generated_at: str | None = None,
) -> dict[str, Any]:
    sort_result = sort_result or SortResult()
    check_result = check_result or CheckResult()
    enabled_set = set(enabled_uids)
    layer_map = rules.layer_map
    by_id: dict[str, ModInfo] = {}
    for mod in mods:
        if mod.mod_id:
            by_id.setdefault(mod.mod_id, mod)

    mod_entries: list[dict[str, Any]] = []
    for mod in mods:
        layer_id = sort_result.layer_by_mod.get(mod.mod_id, rules.default_layer_id)
        layer_rule = layer_map.get(layer_id)
        entry = mod.to_summary_dict()
        entry.update(
            {
                "enabled": mod.uid in enabled_set,
                "layer_id": layer_id,
                "layer_name": layer_rule.name if layer_rule else layer_id,
                "priority": layer_rule.priority if layer_rule else None,
                "layer_reason": sort_result.reasons.get(mod.mod_id, ""),
            }
        )
        mod_entries.append(entry)

    load_order: list[dict[str, Any]] = []
    for position, mod_id in enumerate(sort_result.order, 1):
        mod = by_id.get(mod_id)
        if mod is None:
            continue
        layer_id = sort_result.layer_by_mod.get(mod_id, rules.default_layer_id)
        layer_rule = layer_map.get(layer_id)
        load_order.append(
            {
                "position": position,
                "uid": mod.uid,
                "mod_id": mod.mod_id,
                "name": mod.display_name,
                "layer_id": layer_id,
                "layer_name": layer_rule.name if layer_rule else layer_id,
                "priority": layer_rule.priority if layer_rule else None,
                "source": mod.source,
                "workshop_id": mod.workshop_id,
                "version": mod.version,
                "folder": mod.folder_name,
                "layer_reason": sort_result.reasons.get(mod.mod_id, ""),
            }
        )

    logs_data = (
        log_result.to_dict()
        if log_result is not None
        else LogParseResult().to_dict()
    )
    export_blockers = server_export_blockers(sort_result, check_result, config_text)
    config_available = not export_blockers
    blocked_reason = "；".join(export_blockers)

    log_issues = list(log_result.issues) if log_result is not None else []
    return {
        "schema": REPORT_SCHEMA,
        "generated_at": generated_at or _iso_now(),
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "read_only_analysis": True,
        "export_blockers": list(export_blockers),
        "target_version": target_version,
        "paths": {"workshop": workshop_path, "local": local_path},
        "rules": {
            "version": rules.version,
            "source_path": rules.source_path,
            "layers": [
                {
                    "id": layer.id,
                    "name": layer.name,
                    "priority": layer.priority,
                    "keywords": list(layer.keywords),
                    "file_patterns": list(layer.file_patterns),
                }
                for layer in sorted(rules.layers, key=lambda layer: layer.priority)
            ],
            "default_layer_id": rules.default_layer_id,
            "manual_overrides": rules.manual_overrides.to_dict(),
            "optional_after": copy.deepcopy(rules.optional_after),
            "optional_before": copy.deepcopy(rules.optional_before),
            "skipped_optional_rules": list(sort_result.skipped_optional_rules),
            "ignore_path_substrings": list(
                rules.conflict_detection.ignore_path_substrings
            ),
            "high_risk_paths": list(rules.conflict_detection.high_risk_paths),
            "ignored_conflict_keys": sorted(set(ignored_keys)),
            "precedence": [
                "require (hard)",
                "loadModAfter / loadModBefore (conditional: both enabled)",
                "manual_overrides.force_layer (hard)",
                "manual_overrides.force_after / force_before (conditional: both enabled)",
                "optional_after / optional_before / after_if_present (conditional: both enabled)",
                "layers.priority",
            ],
            "constraint_semantics": {
                "hard": [
                    "require",
                    "incompatible (both enabled)",
                    "manual_overrides.force_layer",
                    "active order cycles",
                ],
                "optional_order": [
                    "loadModAfter",
                    "loadModBefore",
                    "manual_overrides.force_after",
                    "manual_overrides.force_before",
                    "optional_after",
                    "optional_before",
                ],
            },
        },
        "summary": {
            "mods_total": len(mods),
            "mods_enabled": len(enabled_set),
            "files_total": sum(mod.total_file_count for mod in mods),
            "files_checked": sum(len(mod.files) for mod in mods),
            "sort_ok": bool(sort_result.ok),
            "sort_strategy": sort_result.strategy,
            "config_available": config_available,
            "errors": check_result.error_count,
            "blocking_errors": check_result.error_count,
            "warnings": check_result.warning_count,
            "infos": check_result.info_count,
            "ignored_conflicts": check_result.ignored_count,
            "ignored_errors": check_result.ignored_error_count,
            "skipped_optional_rules": len(sort_result.skipped_optional_rules),
            "log_errors": sum(1 for issue in log_issues if issue.severity == LOG_SEVERITY_ERROR),
            "log_warnings": sum(1 for issue in log_issues if issue.severity == LOG_SEVERITY_WARN),
            "log_issues": len(log_issues),
        },
        "sort": sort_result.to_dict(),
        "load_order": load_order,
        "mods": mod_entries,
        "issues": [issue.to_dict() for issue in check_result.issues],
        "logs": logs_data,
        "server_config": {
            "available": config_available,
            "blocked_reason": blocked_reason,
            "blocked_reasons": list(export_blockers),
            "text": config_text if config_available else "",
        },
    }


def _md_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")


def _md_code(value: str) -> str:
    text = value.replace("`", "'")
    return f"`{text}`" if "\n" not in text else "```text\n" + text + "\n```"


def render_markdown_report(data: dict[str, Any]) -> str:
    """把 build_report_data 的结果呈现为可读 Markdown。"""
    summary = data.get("summary", {})
    sort = data.get("sort", {})
    sort_ok = bool(summary.get("sort_ok"))
    lines: list[str] = [
        "# Project Zomboid MOD 体检报告",
        "",
        f"- 生成时间：{data.get('generated_at', '')}",
        f"- 工具：{TOOL_NAME} {TOOL_VERSION}",
        f"- 目标游戏版本：{data.get('target_version', '')}",
        "- 分析方式：只读扫描 + 内存预览；本报告不会修改 MOD、存档或服务端 INI。",
        "",
        "## 总览",
        "",
        "| 指标 | 数值 |",
        "| --- | ---: |",
        f"| 已发现 MOD | {summary.get('mods_total', 0)} |",
        f"| 已启用 MOD | {summary.get('mods_enabled', 0)} |",
        f"| 原始文件 | {summary.get('files_total', 0)} |",
        f"| 纳入冲突检查的文件 | {summary.get('files_checked', 0)} |",
        f"| 硬约束排序 | {'通过' if sort_ok else '未通过'}（{_md_cell(sort.get('strategy', ''))}）|",
        f"| 错误 / 警告 / 提示 | {summary.get('errors', 0)} / {summary.get('warnings', 0)} / {summary.get('infos', 0)} |",
        f"| 已忽略项（其中错误） | {summary.get('ignored_conflicts', 0)}（{summary.get('ignored_errors', 0)}）|",
        f"| 日志命中（ERROR / WARN） | {summary.get('log_errors', 0)} / {summary.get('log_warnings', 0)} |",
        "",
    ]
    paths = data.get("paths", {})
    if paths.get("workshop") or paths.get("local"):
        lines.append(f"- 工坊目录：{_md_code(str(paths.get('workshop') or '未设置'))}")
        lines.append(f"- 本地 MOD 目录：{_md_code(str(paths.get('local') or '未设置'))}")
        lines.append("")

    lines.append("## 加载顺序")
    lines.append("")
    if not sort_ok:
        lines.append("> **硬约束尚未满足。** 下表顺序仅用于预览，`Mods=` / `WorkshopItems=` 导出已锁定。")
        lines.append("")
        for message in sort.get("messages", []):
            lines.append(f"- {message}")
        if sort.get("messages"):
            lines.append("")
    else:
        lines.append(
            "硬前置 `require` 缺失/未启用会阻断；`loadModAfter` / `loadModBefore`、"
            "`manual_overrides.force_after` / `force_before` 与 `optional_*` 是条件顺序约束，"
            "仅当声明方与目标均启用时生效。分层权重用于其余排序；未命中任何层的 MOD 使用默认层。"
        )
        lines.append("")
    if data.get("load_order"):
        lines += [
            "| # | MOD | ID | 分层 · 优先级 | 来源 | 分层依据 |",
            "| ---: | --- | --- | --- | --- | --- |",
        ]
        for entry in data["load_order"]:
            source = (
                f"工坊 {entry.get('workshop_id')}"
                if entry.get("source") == "workshop"
                else "本地 MOD"
            )
            layer = f"{entry.get('layer_name', '')} · {entry.get('priority', '')}"
            lines.append(
                "| {pos} | {name} | `{id}` | {layer} | {source} | {reason} |".format(
                    pos=entry.get("position", ""),
                    name=_md_cell(entry.get("name", "")),
                    id=_md_cell(entry.get("mod_id", "")),
                    layer=_md_cell(layer),
                    source=_md_cell(source),
                    reason=_md_cell(entry.get("layer_reason", "")),
                )
            )
        lines.append("")
    else:
        lines.extend(["当前没有可列出加载顺序的已启用 MOD。", ""])

    skipped_optional = list(data.get("rules", {}).get("skipped_optional_rules", []))
    if skipped_optional:
        lines.append(
            f"> 已跳过 {len(skipped_optional)} 条未安装/未启用可选 MOD 的约束"
            "（仅 INFO，不阻断排序与导出）："
        )
        lines.append("")
        for message in skipped_optional:
            lines.append(f"- {message}")
        lines.append("")

    lines += ["## 服务端配置片段", ""]
    config = data.get("server_config", {})
    if config.get("available") and config.get("text"):
        lines += [
            "仅包含两行片段，请手动粘贴到服务端配置；工具不会写入或覆盖任何 `.ini`。",
            "",
            "```ini",
            str(config["text"]).rstrip("\n"),
            "```",
            "",
        ]
    else:
        lines += [
            f"> 已锁定：{config.get('blocked_reason') or '硬约束未满足或未生成片段'}",
            "",
        ]

    lines += ["## 冲突与诊断", ""]
    issues = data.get("issues", [])
    if not issues:
        lines += ["未发现冲突或依赖问题。", ""]
    else:
        for index, issue in enumerate(issues, 1):
            ignored = " · 已忽略" if issue.get("ignored") else ""
            lines.append(
                f"### {index}. [{issue.get('severity', '')}] {issue.get('title', '')}{ignored}"
            )
            lines.append("")
            lines.append(str(issue.get("message", "")))
            lines.append("")
            if issue.get("mod_ids"):
                lines.append("- 涉及 MOD：" + "、".join(f"`{item}`" for item in issue["mod_ids"]))
            if issue.get("paths"):
                lines.append("- 位置：" + "、".join(_md_code(str(item)) for item in issue["paths"][:8]))
            if issue.get("details"):
                lines.append("- 详情：")
                lines.append("")
                lines.append("```text")
                lines.append(str(issue["details"]))
                lines.append("```")
            lines.append("")

    lines += ["## 日志诊断", ""]
    logs = data.get("logs", {})
    log_issues = logs.get("issues", [])
    if not log_issues:
        lines += ["未解析到匹配规则的日志报错（或尚未运行日志解析）。", ""]
    else:
        lines.append(
            f"扫描 {len(logs.get('files', []))} 个文件，命中 {len(log_issues)} 条；"
            "完整堆栈见 JSON 报告。"
        )
        lines.append("")
        for index, issue in enumerate(log_issues, 1):
            related = (
                " · 可能相关 MOD：" + " / ".join(issue.get("related_mod_ids", []))
                if issue.get("related_mod_ids")
                else " · 未反查到已安装 MOD"
            )
            lines.append(
                f"{index}. **{issue.get('severity', '')} · {issue.get('category', '')}** — "
                f"`{Path(str(issue.get('source_file', ''))).name}:{issue.get('line_no', '')}`  \n"
                f"   {issue.get('message', '')}{related}"
            )
        lines.append("")

    rules = data.get("rules", {})
    lines += [
        "## 规则摘要",
        "",
        f"- rules.json 版本：{rules.get('version', '')}",
        "- 硬约束优先级：require → loadModAfter → loadModBefore → manual_overrides → layers.priority。",
        "- 默认层：" + str(rules.get("default_layer_id", "")),
    ]
    layer_text = " → ".join(
        f"{layer.get('name', '')}（{layer.get('priority', '')}）"
        for layer in rules.get("layers", [])
    )
    if layer_text:
        lines.append("- 分层权重（数值越小越早）：" + layer_text)
    if rules.get("ignore_path_substrings"):
        lines.append(
            "- 冲突检查忽略路径（纯翻译目录不会报文件覆盖）："
            + "、".join(f"`{item}`" for item in rules["ignore_path_substrings"])
        )
    if rules.get("ignored_conflict_keys"):
        lines.append(
            "- 本次内存中忽略的诊断组："
            + "、".join(f"`{item}`" for item in rules["ignored_conflict_keys"])
        )
    lines.append("")
    lines += [
        "---",
        "本报告由本地桌面工具生成；建议在修改加载顺序前备份存档与配置。",
        "",
    ]
    return "\n".join(lines)


def render_json_report(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render_rules_json(rules: RulesConfig) -> str:
    return json.dumps(rules.to_dict(), ensure_ascii=False, indent=2) + "\n"


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        return os.path.commonpath(
            [os.path.normcase(str(candidate)), os.path.normcase(str(root))]
        ) == os.path.normcase(str(root))
    except (ValueError, OSError):
        return False


def ensure_safe_destination(
    destination: str | os.PathLike[str],
    protected_roots: Iterable[str | os.PathLike[str]] = (),
    *,
    allow_ini: bool = False,
) -> Path:
    """校验显式导出目标不落入被扫描的 MOD 根目录，并拒绝覆盖实时日志/INI。"""
    path = Path(destination).expanduser()
    if not str(path.name).strip() or str(path.name) in {".", ".."}:
        raise ExportError("导出文件名无效")
    try:
        resolved = path.resolve(strict=False)
    except OSError as exc:
        raise ExportError(f"无法解析导出路径 {path}：{exc}") from exc
    if resolved.exists() and resolved.is_dir():
        raise ExportError(f"导出目标是目录而不是文件：{resolved}")
    if not allow_ini and resolved.suffix.casefold() == ".ini":
        raise ExportError(
            "为保护服务端配置，本工具不会写出或覆盖 .ini。"
            "请导出为 .txt 片段，再手动粘贴到服务端配置文件。"
        )
    if resolved.name.casefold() in {name.casefold() for name in LOG_FILENAMES}:
        raise ExportError(
            f"不会写出或覆盖实时日志文件名 {resolved.name}；请换一个导出文件名。"
        )
    for raw_root in protected_roots:
        if not str(raw_root).strip():
            continue
        try:
            root = Path(raw_root).expanduser().resolve(strict=False)
        except OSError:
            continue
        if _is_within(resolved, root):
            raise ExportError(
                f"为保持只读安全，不能写入被扫描的 MOD 根目录：{root}"
            )
    return resolved


def write_text_atomic(destination: str | os.PathLike[str], text: str) -> Path:
    """先写同目录临时文件，再原子替换；调用方负责任务已在后台线程。"""
    path = Path(destination).expanduser()
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(parent)
        )
        try:
            with os.fdopen(file_descriptor, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
        except BaseException:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise ExportError(f"写入导出文件失败 {path}：{exc}") from exc
    return path


def _validate_server_config_text(text: str) -> None:
    lines = text.splitlines()
    if (
        len(lines) != 2
        or not lines[0].startswith("Mods=")
        or not lines[1].startswith("WorkshopItems=")
    ):
        raise ExportError("服务端配置片段格式无效，必须恰好包含 Mods= 与 WorkshopItems= 两行")


def export_server_config(
    destination: str | os.PathLike[str],
    config_text: str,
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    _validate_server_config_text(config_text)
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, config_text if config_text.endswith("\n") else config_text + "\n"))


def export_singleplayer_manifest(
    destination: str | os.PathLike[str],
    manifest_text: str,
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    """显式保存纯 ID 清单为 .txt；与其它导出共用只读保护与原子写入。"""
    path = ensure_safe_destination(destination, protected_roots)
    text = str(manifest_text)
    if text and not text.endswith("\n"):
        text += "\n"
    return str(write_text_atomic(path, text))


def is_game_default_txt_path(destination: str | os.PathLike[str]) -> bool:
    """目标是否为游戏原始单机列表（任何 .../Zomboid/mods/default.txt）。"""
    try:
        resolved = Path(destination).expanduser().resolve(strict=False)
    except OSError:
        return False
    parts = [part.casefold() for part in resolved.parts]
    return len(parts) >= 3 and parts[-3:] == ["zomboid", "mods", "default.txt"]


def export_default_backup(
    destination: str | os.PathLike[str],
    backup_text: str,
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    """显式另存 default.txt 备份副本；绝不直接覆盖游戏目录的原始 default.txt。"""
    if is_game_default_txt_path(destination):
        raise ExportError(
            "为保护游戏原始 MOD 清单，不会直接写入或覆盖游戏目录中的 "
            "Zomboid\\mods\\default.txt。请将备份副本另存到桌面或独立备份目录。"
        )
    path = ensure_safe_destination(destination, protected_roots)
    text = str(backup_text)
    if text and not text.endswith("\n"):
        text += "\n"
    return str(write_text_atomic(path, text))


def export_markdown_report(
    destination: str | os.PathLike[str],
    report_data: dict[str, Any],
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, render_markdown_report(report_data)))


def export_json_report(
    destination: str | os.PathLike[str],
    report_data: dict[str, Any],
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, render_json_report(report_data)))


def export_rules_file(
    destination: str | os.PathLike[str],
    rules: RulesConfig,
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, render_rules_json(rules)))


def preset_from_dict(data: Any) -> dict[str, str]:
    if not isinstance(data, dict):
        raise ExportError("路径预设必须是 JSON 对象")
    preset: dict[str, str] = {
        "schema": PRESET_SCHEMA,
        "workshop": "",
        "local": "",
        "target_version": "42.13.1",
        "log_path": "",
    }
    for key in ("workshop", "local", "log_path"):
        value = data.get(key, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise ExportError(f"预设字段 {key} 必须是字符串")
        preset[key] = value
    version = data.get("target_version", preset["target_version"])
    if not isinstance(version, str):
        raise ExportError("预设字段 target_version 必须是字符串")
    try:
        preset["target_version"] = normalize_version_text(version)
    except ValueError as exc:
        raise ExportError(str(exc)) from exc
    return preset


def preset_to_json(preset: dict[str, str]) -> str:
    normalized = preset_from_dict(preset)
    return json.dumps(normalized, ensure_ascii=False, indent=2) + "\n"


def export_preset_file(
    destination: str | os.PathLike[str],
    preset: dict[str, str],
    protected_roots: Iterable[str | os.PathLike[str]] = (),
) -> str:
    path = ensure_safe_destination(destination, protected_roots)
    return str(write_text_atomic(path, preset_to_json(preset)))


def load_preset_file(path: str | os.PathLike[str]) -> dict[str, str]:
    preset_path = Path(path).expanduser()
    try:
        data = json.loads(preset_path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ExportError(f"无法读取路径预设 {preset_path}：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise ExportError(f"路径预设不是有效 JSON：{exc}") from exc
    preset = preset_from_dict(data)
    # 相对路径以预设文件所在目录为基准，方便随示例数据一起移动。
    base_dir = preset_path.resolve().parent
    for key in ("workshop", "local", "log_path"):
        value = preset[key]
        if value and not Path(value).expanduser().is_absolute():
            preset[key] = str((base_dir / value).resolve())
    return preset
