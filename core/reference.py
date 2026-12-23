"""参考清单解析与 MOD 列表 Diff（纯只读核心）。

支持：

* PZ Mod Manager 的 JSON 报告（优先 ``load_order``，其次 ``sort.order``）；
* 简单 JSON 顺序列表（字符串数组或带 ``order`` / ``mod_ids`` / ``mods`` 的对象）；
* 纯 ID 清单 ``.txt``（换行、分号或逗号分隔）；
* 只读的存档/服务端/预设 ``.ini``（读取 ``Mods=...`` 行）。

参考清单中的重复 ID 只保留第一次出现。Diff 的“顺序变化”按双方共有 MOD 的
相对先后判断，不把单纯由新增/移除造成的绝对下标位移算作顺序变化。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence


DIFF_SCHEMA = "pz-mod-manager-diff/1"
REFERENCE_SCHEMA = "pz-mod-manager-reference/1"

_FORMAT_LABELS = {
    "pz-report-json": "PZ Mod Manager JSON 报告",
    "json-list": "JSON MOD 顺序列表",
    "ini-mods": "INI / 存档配置（Mods=）",
    "id-list-delimited": "纯 ID 清单（分号 / 逗号分隔）",
    "id-list-newline": "纯 ID 清单（换行分隔）",
}
_INI_MODS_RE = re.compile(r"^\s*Mods\s*=\s*(.*?)\s*$", re.IGNORECASE | re.MULTILINE)


class ReferenceParseError(ValueError):
    """参考文件为空、格式不符、结构损坏或找不到 MOD 列表。"""


@dataclass
class ReferenceSnapshot:
    source_path: str
    format: str
    format_label: str
    mod_ids: list[str]
    duplicate_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": REFERENCE_SCHEMA,
            "source_path": self.source_path,
            "format": self.format,
            "format_label": self.format_label,
            "mod_ids": list(self.mod_ids),
            "duplicate_ids": list(self.duplicate_ids),
            "warnings": list(self.warnings),
        }


@dataclass
class OrderChange:
    mod_id: str
    reference_position: int
    current_position: int
    reference_common_position: int
    current_common_position: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "mod_id": self.mod_id,
            "reference_position": self.reference_position,
            "current_position": self.current_position,
            "reference_common_position": self.reference_common_position,
            "current_common_position": self.current_common_position,
        }


@dataclass
class ModListDiff:
    reference: ReferenceSnapshot
    current_mod_ids: list[str]
    added: list[str]
    removed: list[str]
    order_changed: list[OrderChange]
    common: list[str]
    identical: bool
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": DIFF_SCHEMA,
            "reference": self.reference.to_dict(),
            "current_mod_ids": list(self.current_mod_ids),
            "summary": {
                "current_count": len(self.current_mod_ids),
                "reference_count": len(self.reference.mod_ids),
                "added": len(self.added),
                "removed": len(self.removed),
                "order_changed": len(self.order_changed),
                "identical": self.identical,
            },
            "added": list(self.added),
            "removed": list(self.removed),
            "order_changed": [change.to_dict() for change in self.order_changed],
            "common": list(self.common),
            "identical": self.identical,
            "notes": list(self.notes),
        }


def _decode_reference_bytes(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _unique_ids(values: Iterable[str]) -> tuple[list[str], list[str]]:
    unique: list[str] = []
    duplicates: list[str] = []
    seen: set[str] = set()
    for value in values:
        mod_id = str(value).strip()
        if not mod_id:
            continue
        if mod_id in seen:
            if mod_id not in duplicates:
                duplicates.append(mod_id)
            continue
        seen.add(mod_id)
        unique.append(mod_id)
    return unique, duplicates


def _snapshot(
    format_name: str,
    raw_ids: Iterable[str],
    *,
    source_path: str = "",
) -> ReferenceSnapshot:
    ids, duplicates = _unique_ids(raw_ids)
    warnings: list[str] = []
    if duplicates:
        warnings.append(
            "参考清单包含重复 mod_id，已按首次出现保留，后续重复项已忽略："
            + "、".join(duplicates)
        )
    return ReferenceSnapshot(
        source_path=source_path,
        format=format_name,
        format_label=_FORMAT_LABELS[format_name],
        mod_ids=ids,
        duplicate_ids=duplicates,
        warnings=warnings,
    )


def _json_entries_to_ids(raw: Any, *, skip_disabled: bool = False) -> list[str]:
    if not isinstance(raw, list):
        raise ReferenceParseError("JSON 中的 MOD 列表必须是数组")
    result: list[str] = []
    for index, entry in enumerate(raw):
        if isinstance(entry, str):
            value = entry.strip()
            if value:
                result.append(value)
            continue
        if isinstance(entry, dict):
            if skip_disabled and entry.get("enabled") is False:
                continue
            value = entry.get("mod_id", entry.get("id"))
            if isinstance(value, str) and value.strip():
                result.append(value.strip())
                continue
        raise ReferenceParseError(f"JSON MOD 列表第 {index + 1} 项不是有效的 mod_id 或对象")
    return result


def _parse_json_reference(text: str, source_path: str) -> ReferenceSnapshot:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReferenceParseError(
            f"参考 JSON 无效（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}"
        ) from exc

    if isinstance(data, list):
        ids = _json_entries_to_ids(data)
        return _snapshot("json-list", ids, source_path=source_path)
    if not isinstance(data, dict):
        raise ReferenceParseError("参考 JSON 必须是报告对象或 mod_id 数组")

    schema = str(data.get("schema", ""))
    if "load_order" in data:
        ids = _json_entries_to_ids(data["load_order"])
        format_name = (
            "pz-report-json"
            if schema.startswith("pz-mod-manager-report/")
            else "json-list"
        )
        return _snapshot(format_name, ids, source_path=source_path)
    sort_data = data.get("sort")
    if isinstance(sort_data, dict) and "order" in sort_data:
        ids = _json_entries_to_ids(sort_data["order"])
        format_name = (
            "pz-report-json"
            if schema.startswith("pz-mod-manager-report/")
            else "json-list"
        )
        return _snapshot(format_name, ids, source_path=source_path)
    for key in ("order", "mod_ids"):
        if key in data:
            ids = _json_entries_to_ids(data[key])
            return _snapshot("json-list", ids, source_path=source_path)
    if "mods" in data:
        ids = _json_entries_to_ids(data["mods"], skip_disabled=True)
        return _snapshot("json-list", ids, source_path=source_path)
    raise ReferenceParseError(
        "参考 JSON 中未找到 load_order / sort.order / order / mod_ids / mods 字段"
    )


def _parse_ini_reference(text: str, source_path: str) -> ReferenceSnapshot:
    found = list(_INI_MODS_RE.finditer(text.replace("\ufeff", "")))
    if not found:
        raise ReferenceParseError("参考 INI / 存档配置中未找到 Mods=... 行")
    # INI 同名键按最后一次赋值生效。
    value = found[-1].group(1).strip().strip("\"'")
    ids = [
        part.strip().strip("\"'")
        for part in re.split(r"[;,]", value)
        if part.strip().strip("\"'")
    ]
    return _snapshot("ini-mods", ids, source_path=source_path)


def _parse_id_list_reference(text: str, source_path: str) -> ReferenceSnapshot:
    normalized = text.replace("\ufeff", "")
    lines = [
        line.strip()
        for line in normalized.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "//"))
    ]
    if not lines:
        return _snapshot("id-list-newline", [], source_path=source_path)
    if any(";" in line or "," in line for line in lines):
        raw = re.split(r"[;,\r\n]+", "\n".join(lines))
        return _snapshot("id-list-delimited", raw, source_path=source_path)
    return _snapshot("id-list-newline", lines, source_path=source_path)


def parse_reference_text(
    text: str,
    *,
    source_path: str = "",
    format_hint: str | None = None,
) -> ReferenceSnapshot:
    """解析一段参考文本；``format_hint`` 可为 ``json`` / ``ini`` / ``None``（自动）。"""
    cleaned = text.replace("\ufeff", "")
    stripped = cleaned.strip()
    if format_hint == "json":
        return _parse_json_reference(cleaned, source_path)
    if format_hint == "ini":
        return _parse_ini_reference(cleaned, source_path)
    if format_hint not in (None, "", "auto", "txt"):
        raise ReferenceParseError(f"未知的参考文件格式提示：{format_hint!r}")
    if stripped.startswith(("{", "[")):
        return _parse_json_reference(cleaned, source_path)
    if _INI_MODS_RE.search(cleaned):
        return _parse_ini_reference(cleaned, source_path)
    return _parse_id_list_reference(cleaned, source_path)


def load_reference_file(path: str | Path) -> ReferenceSnapshot:
    """在后台线程读取参考文件；只读，不存在/无法读取会抛 ReferenceParseError。"""
    reference_path = Path(path).expanduser()
    try:
        raw = reference_path.read_bytes()
    except OSError as exc:
        raise ReferenceParseError(f"无法读取参考文件 {reference_path}：{exc}") from exc
    text = _decode_reference_bytes(raw)
    suffix = reference_path.suffix.casefold()
    hint = "json" if suffix == ".json" else "ini" if suffix == ".ini" else None
    try:
        snapshot = parse_reference_text(
            text, source_path=str(reference_path.resolve()), format_hint=hint
        )
    except ReferenceParseError:
        raise
    except Exception as exc:  # pragma: no cover - 防御性兜底
        raise ReferenceParseError(f"解析参考文件失败：{exc}") from exc
    return snapshot


def diff_against_reference(
    current_ids: Sequence[str],
    reference: ReferenceSnapshot,
) -> ModListDiff:
    """对比当前排序后的启用清单与参考清单。"""
    current, current_duplicates = _unique_ids(current_ids)
    ref_ids = list(reference.mod_ids)
    current_set = set(current)
    reference_set = set(ref_ids)
    added = [mod_id for mod_id in current if mod_id not in reference_set]
    removed = [mod_id for mod_id in ref_ids if mod_id not in current_set]
    common_current = [mod_id for mod_id in current if mod_id in reference_set]
    common_reference = [mod_id for mod_id in ref_ids if mod_id in current_set]
    ref_common_rank = {mod_id: index + 1 for index, mod_id in enumerate(common_reference)}
    cur_common_rank = {mod_id: index + 1 for index, mod_id in enumerate(common_current)}
    ref_full_position = {mod_id: index + 1 for index, mod_id in enumerate(ref_ids)}
    cur_full_position = {mod_id: index + 1 for index, mod_id in enumerate(current)}
    order_changed = [
        OrderChange(
            mod_id=mod_id,
            reference_position=ref_full_position[mod_id],
            current_position=cur_full_position[mod_id],
            reference_common_position=ref_common_rank[mod_id],
            current_common_position=cur_common_rank[mod_id],
        )
        for mod_id in common_current
        if ref_common_rank[mod_id] != cur_common_rank[mod_id]
    ]
    notes: list[str] = []
    if added or removed:
        notes.append(
            "“顺序变化”只比较双方共有 MOD 的相对先后；新增/移除造成的绝对位置移动不计入。"
        )
    if current_duplicates:
        notes.append(
            "当前清单包含重复 mod_id，已按首次出现保留："
            + "、".join(current_duplicates)
        )
    return ModListDiff(
        reference=reference,
        current_mod_ids=current,
        added=added,
        removed=removed,
        order_changed=order_changed,
        common=common_current,
        identical=not added and not removed and not order_changed,
        notes=notes,
    )


def _markdown_mod_list(ids: Sequence[str]) -> list[str]:
    if not ids:
        return ["- 无"]
    return [f"- `{mod_id.replace('`', chr(39))}`" for mod_id in ids]


def render_diff_markdown(diff: ModListDiff) -> str:
    """生成可一键复制的纯 Markdown Diff 摘要。"""
    source_name = Path(diff.reference.source_path).name or "参考清单"
    status = (
        "完全一致"
        if diff.identical
        else f"新增 {len(diff.added)} · 移除 {len(diff.removed)} · 顺序变化 {len(diff.order_changed)}"
    )
    lines = [
        "# PZ Mod Manager 清单 Diff 摘要",
        "",
        f"- 参考文件：`{source_name.replace('`', chr(39))}`",
        f"- 参考格式：{diff.reference.format_label}",
        f"- 当前清单（启用且已排序）：{len(diff.current_mod_ids)} 个；参考清单：{len(diff.reference.mod_ids)} 个",
        f"- 对比结论：{status}",
        "",
        f"## 新增 MOD（当前有、参考没有，{len(diff.added)}）",
        "",
        *_markdown_mod_list(diff.added),
        "",
        f"## 缺失 / 移除 MOD（参考有、当前没有，{len(diff.removed)}）",
        "",
        *_markdown_mod_list(diff.removed),
        "",
        f"## 顺序变化（双方都有但相对先后改变，{len(diff.order_changed)}）",
        "",
    ]
    if diff.order_changed:
        for change in diff.order_changed:
            lines.append(
                f"- `{change.mod_id.replace('`', chr(39))}`：共同项相对位次 "
                f"参考 #{change.reference_common_position} → 当前 #{change.current_common_position}"
                f"（完整清单：参考第 {change.reference_position} 位 → 当前第 {change.current_position} 位）"
            )
    else:
        lines.append("- 无（双方共有的 MOD 保持相同相对先后）")
    if diff.notes or diff.reference.warnings:
        lines += ["", "## 说明", ""]
        for note in [*diff.reference.warnings, *diff.notes]:
            lines.append(f"- {note}")
    lines += [
        "",
        "> 本对比为只读分析；未修改参考文件、存档、MOD 或 .ini。",
        "",
    ]
    return "\n".join(lines)
