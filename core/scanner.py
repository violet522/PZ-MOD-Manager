"""只读扫描工坊 108600、本地 mods 目录与 Build 41 / Build 42 目录结构。"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable

from .models import (
    LAYOUT_B42,
    LAYOUT_LEGACY,
    ConflictDetectionRules,
    FileInfo,
    ModInfo,
    OperationCancelled,
    RulesConfig,
)


ProgressCallback = Callable[[str, float], None]
CancelCallback = Callable[[], bool]

_VERSION_RE = re.compile(r"^\s*[vVbB]?\s*(\d+(?:\.\d+){0,3})\s*$")
_LAYER_VERSION_RE = re.compile(r"^\d+(?:\.\d+){0,3}$")
_MOD_INFO_LINE_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_.-]*)\s*=\s*(.*)$")
_HASH_CHUNK_SIZE = 1024 * 1024
_SKIP_WALK_DIRS = {
    ".git",
    ".svn",
    ".hg",
    "__pycache__",
    "node_modules",
    ".idea",
    ".vscode",
    # 只在确认“当前目录不是模组根”后才会进入遍历；这些通常是大体积资源目录。
    "media",
    "textures",
    "models",
    "models_x",
    "sound",
}
_LIST_META_KEYS = {"require", "loadmodafter", "loadmodbefore", "incompatible"}
_SCALAR_META_ALIASES = {
    "modid": "id",
    "modversion": "version",
    "mod_version": "version",
}
_TARGET_DEFAULT_VERSION = "42.13.1"
_VERSION_MAJORS = {40, 41, 42}
_LOG_VERSION_RE = re.compile(
    r"(?i)\bversion(?:number)?\s*[:=]\s*(?:IWBUMS\s*[-–—]\s*)?(?:[vVbB]\s*)?"
    r"(\d+(?:\.\d+){1,3})\b"
)
_MARKER_VERSION_RE = re.compile(
    r"(?i)\b(?:version|gameversion|game_version|buildversion|build_version)\b"
    r"\s*[\"']?\s*[:=]\s*[\"']?(?:[vVbB]\s*)?(\d+(?:\.\d+){1,3})\b"
)
_PLAIN_VERSION_RE = re.compile(
    r"(?<![0-9A-Za-z.])(4[0-2](?:\.\d+){1,3})(?![0-9A-Za-z.])"
)


@dataclass
class ScanResult:
    mods: list[ModInfo]
    warnings: list[str]
    workshop_path: str = ""
    local_path: str = ""
    target_version: str = _TARGET_DEFAULT_VERSION
    scanned_roots: list[str] | None = None

    def __post_init__(self) -> None:
        if self.scanned_roots is None:
            self.scanned_roots = []

    @property
    def total_files(self) -> int:
        return sum(mod.total_file_count for mod in self.mods)

    @property
    def checkable_files(self) -> int:
        return sum(len(mod.files) for mod in self.mods)


def _noop_progress(_message: str, _fraction: float) -> None:
    return


def normalize_version(value: str) -> tuple[int, ...]:
    """把 ``42.13.1`` / ``b42.13`` 规范化为可比较的整数元组。"""
    match = _VERSION_RE.match(str(value or ""))
    if not match:
        raise ValueError(f"无效的游戏版本号：{value!r}（示例：42.13.1 或 41.78.16）")
    return tuple(int(part) for part in match.group(1).split("."))


def normalize_version_text(value: str) -> str:
    return ".".join(str(part) for part in normalize_version(value))


def _padded_version(version: tuple[int, ...]) -> tuple[int, int, int, int]:
    padded = list(version[:4]) + [0, 0, 0, 0]
    return tuple(padded[:4])  # type: ignore[return-value]


def version_leq(left: tuple[int, ...], right: tuple[int, ...]) -> bool:
    return _padded_version(left) <= _padded_version(right)


def _read_text_best_effort(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _split_ids(value: str) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,;]", value):
        cleaned = part.strip().strip("\\/\"' \t")
        if not cleaned:
            continue
        folded = cleaned.casefold()
        if folded not in seen:
            seen.add(folded)
            result.append(cleaned)
    return result


def _split_people(value: str) -> list[str]:
    result: list[str] = []
    for part in value.split(","):
        cleaned = part.strip().strip("\"'")
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def parse_mod_info_text(text: str) -> dict[str, Any]:
    """解析 PZ 的 ``key=value`` 风格 mod.info。

    依赖与冲突字段可重复出现，值用逗号或分号分隔；键名不区分大小写。
    返回的键均为小写，列表字段总是 ``list[str]``，标量字段总是 ``str``。
    """
    scalars: dict[str, str] = {}
    lists: dict[str, list[str]] = {key: [] for key in _LIST_META_KEYS}
    last_key: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip("\ufeff")
        if not line.strip():
            last_key = None
            continue
        if line.lstrip().startswith(("#", "//")):
            continue
        match = _MOD_INFO_LINE_RE.match(line)
        if not match:
            # PZ 允许描述等标量值折行：没有 key=value 的续行归入上一个键。
            if last_key and raw_line[:1].isspace():
                if last_key in _LIST_META_KEYS:
                    lists[last_key].extend(_split_ids(line))
                else:
                    scalars[last_key] = (scalars.get(last_key, "") + "\n" + line.strip()).strip()
            continue
        key = match.group(1).strip().lower()
        key = _SCALAR_META_ALIASES.get(key, key)
        value = match.group(2).strip()
        last_key = key
        if key in _LIST_META_KEYS:
            seen = {item.casefold() for item in lists[key]}
            for item in _split_ids(value):
                if item.casefold() not in seen:
                    seen.add(item.casefold())
                    lists[key].append(item)
        else:
            scalars[key] = value.replace("\\n", "\n") if key == "description" else value

    result: dict[str, Any] = {}
    result.update(scalars)
    result.update(lists)
    # 统一暴露驼峰键，便于 JSON 报告阅读；内部仍只用小写键。
    result["loadModAfter"] = list(lists["loadmodafter"])
    result["loadModBefore"] = list(lists["loadmodbefore"])
    if not result.get("authors"):
        author_text = scalars.get("author", "") or scalars.get("authors", "")
        result["authors"] = _split_people(author_text)
    else:
        result["authors"] = _split_people(scalars.get("authors", ""))
    return result


def _layer_dir_usable(directory: Path) -> bool:
    try:
        return (directory / "mod.info").is_file() or (directory / "media").is_dir()
    except OSError:
        return False


def _looks_like_mod_root(directory: Path) -> bool:
    try:
        if (directory / "mod.info").is_file():
            return True
        for child in directory.iterdir():
            if not child.is_dir():
                continue
            name = child.name.casefold()
            if name == "common" or _LAYER_VERSION_RE.match(name):
                if _layer_dir_usable(child):
                    return True
    except OSError:
        return False
    return False


def _find_mod_roots(
    base: Path,
    *,
    max_depth: int = 7,
    warnings: list[str] | None = None,
    cancel: CancelCallback | None = None,
) -> list[Path]:
    if not base.exists():
        if warnings is not None:
            warnings.append(f"目录不存在：{base}")
        return []
    if not base.is_dir():
        if warnings is not None:
            warnings.append(f"不是目录，已忽略：{base}")
        return []

    roots: list[Path] = []
    base = base.resolve()

    def on_walk_error(error: OSError) -> None:
        if warnings is not None:
            warnings.append(f"无法读取目录：{getattr(error, 'filename', '')}（{error}）")

    for current, dir_names, _file_names in os.walk(
        base, topdown=True, onerror=on_walk_error, followlinks=False
    ):
        if cancel is not None and cancel():
            raise OperationCancelled()
        current_path = Path(current)
        if _looks_like_mod_root(current_path):
            try:
                roots.append(current_path.resolve())
            except OSError:
                roots.append(current_path)
            dir_names[:] = []
            continue
        relative = current_path.relative_to(base)
        if len(relative.parts) >= max_depth:
            dir_names[:] = []
            continue
        dir_names[:] = sorted(
            (
                name
                for name in dir_names
                if name.casefold() not in _SKIP_WALK_DIRS
                and not (current_path / name).is_symlink()
            ),
            key=str.casefold,
        )
    return roots


def _infer_workshop_id(mod_root: Path, workshop_base: Path) -> str:
    try:
        relative_parts = mod_root.relative_to(workshop_base).parts
    except ValueError:
        relative_parts = ()
    # 常见结构：108600/<workshopId>/mods/<mod>
    if relative_parts and relative_parts[0].isdigit():
        return relative_parts[0]
    parts = mod_root.parts
    for index, part in enumerate(parts[:-1]):
        if part == "108600" and parts[index + 1].isdigit():
            return parts[index + 1]
    for part in parts:
        if part.isdigit() and len(part) >= 6:
            return part
    return ""


def _normalize_rel_pattern(value: str) -> str:
    normalized = value.replace("\\", "/").casefold().strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def is_conflict_candidate(rel_path: str, rules: RulesConfig) -> bool:
    """根据 rules.json 判断文件是否参与覆盖/地图冲突检查。

    ``ignore_path_substrings`` 在路径规范化（统一斜杠、大小写）后按字面子串匹配，
    因此 ``media/lua/shared/translate/`` 会完整排除整个翻译目录树。
    """
    detection: ConflictDetectionRules = rules.conflict_detection
    normalized = rel_path.replace("\\", "/").casefold()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    name = PurePosixPath(normalized).name
    ignored_names = {item.replace("\\", "/").casefold() for item in detection.ignore_filenames}
    if name in ignored_names:
        return False
    for raw in detection.ignore_path_substrings:
        needle = _normalize_rel_pattern(raw)
        if needle and needle in normalized:
            return False
    extensions = {ext.casefold() for ext in detection.check_extensions}
    if PurePosixPath(normalized).suffix not in extensions:
        return False
    return True


def is_high_risk_path(rel_path: str, rules: RulesConfig) -> bool:
    normalized = rel_path.replace("\\", "/").casefold()
    for raw in rules.conflict_detection.high_risk_paths:
        needle = _normalize_rel_pattern(raw)
        if needle and needle in normalized:
            return True
    return False


def _hash_file(path: Path, cancel: CancelCallback | None = None) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            if cancel is not None and cancel():
                raise OperationCancelled()
            chunk = handle.read(_HASH_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _inventory_layer(
    layer_root: Path,
    layer_name: str,
    rules: RulesConfig,
    warnings: list[str],
    cancel: CancelCallback | None = None,
    exclude_b42_layer_dirs: bool = False,
) -> tuple[list[FileInfo], list[str], int, int]:
    """返回 (候选文件, 全部相对路径, 原始文件总数, 被忽略/未纳入检查的文件数)。"""
    files: list[FileInfo] = []
    all_paths: list[str] = []
    total = 0
    ignored = 0
    if not layer_root.is_dir():
        return files, all_paths, total, ignored

    def on_walk_error(error: OSError) -> None:
        warnings.append(f"无法读取目录：{getattr(error, 'filename', '')}（{error}）")

    for current, dir_names, file_names in os.walk(
        layer_root, topdown=True, onerror=on_walk_error, followlinks=False
    ):
        if cancel is not None and cancel():
            raise OperationCancelled()
        current_path = Path(current)
        if exclude_b42_layer_dirs and current_path == layer_root:
            # 读取旧结构根目录时，common / 42.x 是 B42 的同模组版本层，不是 B41 资源。
            dir_names[:] = [
                name
                for name in dir_names
                if not (
                    (
                        name.casefold() == "common"
                        or _LAYER_VERSION_RE.match(name.casefold()) is not None
                    )
                    and _layer_dir_usable(current_path / name)
                )
            ]
        dir_names[:] = sorted(
            (
                name
                for name in dir_names
                if name.casefold() not in {".git", ".svn", ".hg", "__pycache__"}
                and not (current_path / name).is_symlink()
            ),
            key=str.casefold,
        )
        for filename in sorted(file_names, key=str.casefold):
            if cancel is not None and cancel():
                raise OperationCancelled()
            full_path = current_path / filename
            try:
                rel_path = full_path.relative_to(layer_root).as_posix()
            except ValueError:
                continue
            total += 1
            all_paths.append(rel_path)
            if not is_conflict_candidate(rel_path, rules):
                ignored += 1
                continue
            try:
                if full_path.is_symlink():
                    # 不跟随符号链接，避免把 MOD 目录外的文件悄悄纳入扫描。
                    ignored += 1
                    continue
                size = full_path.stat().st_size
                digest = _hash_file(full_path, cancel)
            except OperationCancelled:
                raise
            except OSError as exc:
                warnings.append(f"无法读取文件：{full_path}（{exc}）")
                continue
            files.append(
                FileInfo(
                    rel_path=rel_path,
                    abs_path=str(full_path),
                    size=size,
                    sha256=digest,
                    layer=layer_name,
                )
            )
    return files, all_paths, total, ignored


@dataclass
class _LayerPlan:
    metadata_layers: list[tuple[str, Path]]
    content_layers: list[tuple[str, Path]]
    layout: str
    available: bool
    reason: str


def _plan_layers(mod_root: Path, target_version: tuple[int, ...]) -> _LayerPlan:
    """决定此模组在目标版本下使用的目录层。

    官方 B42 结构为 ``common`` 加上一个不高于目标版本的最高数字版本层。
    数字层覆盖 common；目标为 B41 时只读取根目录旧结构。
    """
    root_has_legacy = _layer_dir_usable(mod_root)
    layer_dirs: dict[str, tuple[str, Path]] = {}
    try:
        children = sorted(mod_root.iterdir(), key=lambda path: path.name.casefold())
    except OSError:
        children = []
    for child in children:
        try:
            if not child.is_dir() or child.is_symlink():
                continue
        except OSError:
            continue
        name_lower = child.name.casefold()
        if name_lower == "common":
            key = "common"
        elif _LAYER_VERSION_RE.match(name_lower):
            key = name_lower
        else:
            continue
        if _layer_dir_usable(child):
            layer_dirs[key] = (child.name, child)

    legacy_layers = [("legacy", mod_root)] if root_has_legacy else []
    common = layer_dirs.get("common")
    numeric_layers = [
        (key, display, path)
        for key, (display, path) in layer_dirs.items()
        if key != "common"
    ]

    if target_version[0] < 42:
        if legacy_layers:
            return _LayerPlan(legacy_layers, legacy_layers, LAYOUT_LEGACY, True, "")
        if layer_dirs:
            versions = "、".join(display for display, _ in layer_dirs.values())
            return _LayerPlan(
                list(layer_dirs.values()),
                [],
                LAYOUT_B42,
                False,
                f"仅有 Build 42 版本层（{versions}），不适用于目标版本 {'.'.join(map(str, target_version))}",
            )
        return _LayerPlan([], [], LAYOUT_LEGACY, False, "缺少 mod.info 或 media 目录")

    # Build 42 或更高：优先使用分层结构，也允许回退到旧结构根目录。
    if layer_dirs:
        eligible_numeric = [
            (key_tuple, len(key_tuple), key, display, path)
            for key, display, path in numeric_layers
            for key_tuple in [normalize_version(key)]
            if version_leq(key_tuple, target_version)
        ]
        selected: list[tuple[str, Path]] = []
        if common is not None:
            selected.append(("common", common[1]))
        best_numeric: tuple[str, Path] | None = None
        if eligible_numeric:
            _key_tuple, _length, _key, display, path = max(
                eligible_numeric, key=lambda item: (_padded_version(item[0]), item[1])
            )
            best_numeric = (display, path)
            selected.append(best_numeric)
        if selected:
            return _LayerPlan(selected, selected, LAYOUT_B42, True, "")
        if legacy_layers:
            return _LayerPlan(legacy_layers, legacy_layers, LAYOUT_LEGACY, True, "")
        versions = "、".join(display for display, _ in layer_dirs.values())
        return _LayerPlan(
            list(layer_dirs.values()),
            [],
            LAYOUT_B42,
            False,
            f"现有 Build 42 层（{versions}）均高于目标版本 {'.'.join(map(str, target_version))}",
        )

    if legacy_layers:
        return _LayerPlan(legacy_layers, legacy_layers, LAYOUT_LEGACY, True, "")
    return _LayerPlan([], [], LAYOUT_LEGACY, False, "缺少 mod.info 或 media 目录")


def _merge_metadata(
    layers: list[tuple[str, Path]], warnings: list[str]
) -> tuple[dict[str, Any], list[str]]:
    merged: dict[str, Any] = {
        "id": "",
        "name": "",
        "description": "",
        "authors": [],
        "version": "",
        "require": [],
        "loadmodafter": [],
        "loadmodbefore": [],
        "incompatible": [],
    }
    info_files: list[str] = []
    for _layer_name, layer_root in layers:
        info_path = layer_root / "mod.info"
        if not info_path.is_file():
            continue
        info_files.append(str(info_path))
        try:
            parsed = parse_mod_info_text(_read_text_best_effort(info_path))
        except OSError as exc:
            warnings.append(f"无法读取 mod.info：{info_path}（{exc}）")
            continue
        for key in ("id", "name", "description", "version"):
            value = parsed.get(key, "")
            if isinstance(value, str) and value.strip():
                merged[key] = value.strip()
        authors = parsed.get("authors", [])
        if isinstance(authors, list):
            for author in authors:
                if author not in merged["authors"]:
                    merged["authors"].append(author)
        for key in ("require", "loadmodafter", "loadmodbefore", "incompatible"):
            values = parsed.get(key, [])
            if isinstance(values, list):
                seen = {item.casefold() for item in merged[key]}
                for value in values:
                    if value.casefold() not in seen:
                        seen.add(value.casefold())
                        merged[key].append(value)
    return merged, info_files


def _build_mod_info(
    mod_root: Path,
    *,
    source: str,
    workshop_id: str,
    target_version: str,
    rules: RulesConfig,
    warnings: list[str],
    cancel: CancelCallback | None = None,
) -> ModInfo:
    target_tuple = normalize_version(target_version)
    plan = _plan_layers(mod_root, target_tuple)
    metadata, info_files = _merge_metadata(plan.metadata_layers, warnings)

    effective: dict[str, FileInfo] = {}
    effective_paths: dict[str, str] = {}
    total_files = 0
    ignored_files = 0
    content_roots = [str(path.resolve()) for _name, path in plan.content_layers]
    layer_names = [name for name, _ in plan.content_layers]
    for layer_name, layer_root in plan.content_layers:
        files, layer_paths, layer_total, layer_ignored = _inventory_layer(
            layer_root,
            layer_name,
            rules,
            warnings,
            cancel,
            exclude_b42_layer_dirs=(
                plan.layout == LAYOUT_LEGACY and layer_root == mod_root
            ),
        )
        total_files += layer_total
        ignored_files += layer_ignored
        for rel_path in layer_paths:
            effective_paths[rel_path.casefold()] = rel_path
        for file_info in files:
            # common 先扫描、数字版本层后扫描；同路径以后者为准（模组内部覆盖不算冲突）。
            effective[file_info.rel_path.casefold()] = file_info

    layer_label = "legacy"
    if plan.layout == LAYOUT_B42 and plan.content_layers:
        layer_label = " + ".join(layer_names)
    elif plan.layout == LAYOUT_B42 and plan.metadata_layers:
        layer_label = " + ".join(name for name, _ in plan.metadata_layers)
    content_root = content_roots[-1] if content_roots else str(mod_root)

    return ModInfo(
        mod_id=metadata["id"],
        name=metadata["name"],
        description=metadata["description"],
        authors=list(metadata["authors"]),
        version=metadata["version"],
        require=list(metadata["require"]),
        load_mod_after=list(metadata["loadmodafter"]),
        load_mod_before=list(metadata["loadmodbefore"]),
        incompatible=list(metadata["incompatible"]),
        folder_name=mod_root.name,
        mod_root=str(mod_root),
        content_root=content_root,
        content_roots=content_roots,
        layer_label=layer_label,
        layers=layer_names,
        layout=plan.layout,
        source=source,
        workshop_id=workshop_id,
        target_version=normalize_version_text(target_version),
        files=sorted(effective.values(), key=lambda item: item.rel_path.casefold()),
        all_paths=sorted(effective_paths.values(), key=str.casefold),
        total_file_count=total_files,
        ignored_file_count=ignored_files,
        available=plan.available,
        unavailable_reason=plan.reason,
        info_files=info_files,
    )


def _format_progress(progress: ProgressCallback | None, message: str, fraction: float) -> None:
    if progress is not None:
        progress(message, max(0.0, min(1.0, fraction)))


def scan_mods(
    workshop_path: str = "",
    local_path: str = "",
    rules: RulesConfig | None = None,
    target_version: str = _TARGET_DEFAULT_VERSION,
    progress: ProgressCallback | None = None,
    cancel: CancelCallback | None = None,
) -> ScanResult:
    """扫描两个来源并返回模组清单。本函数为同步核心，必须由后台线程调用。"""
    if rules is None:
        raise ValueError("scan_mods 需要 RulesConfig")
    progress = progress or _noop_progress
    normalized_version = normalize_version_text(target_version)
    warnings: list[str] = []
    scanned_roots: list[str] = []
    discovered: list[tuple[Path, str, str, Path]] = []
    seen_roots: set[str] = set()

    _format_progress(progress, "正在定位 MOD 目录…", 0.03)
    for raw_path, source in ((workshop_path, "workshop"), (local_path, "local")):
        if not str(raw_path).strip():
            continue
        base = Path(str(raw_path).strip()).expanduser()
        if not base.exists():
            warnings.append(f"{'工坊目录' if source == 'workshop' else '本地 MOD 目录'}不存在：{base}")
            continue
        try:
            base_resolved = base.resolve()
        except OSError:
            base_resolved = base
        scanned_roots.append(str(base_resolved))
        for mod_root in _find_mod_roots(base_resolved, warnings=warnings, cancel=cancel):
            key = os.path.normcase(str(mod_root.resolve())).casefold()
            if key in seen_roots:
                continue
            seen_roots.add(key)
            workshop_id = (
                _infer_workshop_id(mod_root, base_resolved) if source == "workshop" else ""
            )
            discovered.append((mod_root, source, workshop_id, base_resolved))
            _format_progress(
                progress,
                f"发现 {len(discovered)} 个 MOD…",
                0.05 + min(0.08, len(discovered) * 0.002),
            )

    _format_progress(progress, f"发现 {len(discovered)} 个 MOD，开始读取元数据与文件清单…", 0.13)
    mods: list[ModInfo] = []
    total = len(discovered)
    for index, (mod_root, source, workshop_id, _base) in enumerate(discovered):
        if cancel is not None and cancel():
            raise OperationCancelled()
        label = mod_root.name
        _format_progress(
            progress,
            f"扫描 MOD {index + 1}/{total} · {label}",
            0.13 + (0.82 * index / max(total, 1)),
        )
        try:
            mod = _build_mod_info(
                mod_root,
                source=source,
                workshop_id=workshop_id,
                target_version=normalized_version,
                rules=rules,
                warnings=warnings,
                cancel=cancel,
            )
        except OperationCancelled:
            raise
        except OSError as exc:
            warnings.append(f"扫描 {mod_root} 失败：{exc}")
            continue
        mods.append(mod)

    mods.sort(
        key=lambda mod: (
            0 if mod.available else 1,
            mod.display_name.casefold(),
            mod.mod_id.casefold(),
            mod.mod_root.casefold(),
        )
    )
    _format_progress(progress, f"扫描完成：{len(mods)} 个 MOD，{sum(len(m.files) for m in mods)} 个待检文件", 1.0)
    return ScanResult(
        mods=mods,
        warnings=warnings,
        workshop_path=workshop_path,
        local_path=local_path,
        target_version=normalized_version,
        scanned_roots=scanned_roots,
    )


_WORKSHOP_APP_ID = "108600"
_DRIVE_FALLBACK_TEMPLATES = (
    Path("SteamLibrary"),
    Path("Steam"),
    Path("Games") / "Steam",
    Path("Games") / "SteamLibrary",
    Path("Program Files (x86)") / "Steam",
    Path("Program Files") / "Steam",
)


def _normalize_path_candidate(raw: str | os.PathLike[str] | None) -> Path | None:
    """规范化候选目录：去引号/空白、展开用户目录并 normpath；空或相对路径跳过。"""
    if raw is None:
        return None
    text = str(raw).strip().strip('"').strip("'").strip()
    if not text:
        return None
    try:
        candidate = Path(os.path.normpath(os.path.expanduser(text)))
    except (OSError, ValueError):
        return None
    if not candidate.is_absolute():
        return None
    return candidate


def _path_key(path: Path) -> str:
    try:
        return os.path.normcase(os.path.abspath(str(path)))
    except OSError:
        return os.path.normcase(str(path))


def _windows_registry_steam_roots() -> list[Path]:
    """只读查询 Windows 注册表的 Steam 根目录；异常/无权限静默跳过。"""
    if os.name != "nt":
        return []
    try:
        import winreg  # type: ignore[import-not-found]
    except Exception:
        return []
    queries = (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    )
    roots: list[Path] = []
    for hive, subkey, value_name in queries:
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
                value, _kind = winreg.QueryValueEx(key, value_name)
        except Exception:
            continue
        candidate = _normalize_path_candidate(value if isinstance(value, str) else None)
        if candidate is not None and candidate not in roots:
            roots.append(candidate)
    return roots


def _default_steam_root_candidates() -> list[Path]:
    """常见 Windows Steam 根目录；非 Windows 只使用 home Steam 路径。"""
    if os.name != "nt":
        return []
    candidates: list[Path] = []
    for env_name in ("ProgramFiles(x86)", "ProgramFiles"):
        env_value = os.environ.get(env_name)
        if env_value:
            candidate = _normalize_path_candidate(Path(env_value) / "Steam")
            if candidate is not None and candidate not in candidates:
                candidates.append(candidate)
    for raw in (
        Path("C:/Program Files (x86)/Steam"),
        Path("C:/Program Files/Steam"),
        Path("C:/Steam"),
    ):
        candidate = _normalize_path_candidate(raw)
        if candidate is not None and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def _home_steam_roots(home: Path) -> list[Path]:
    return [
        home / ".steam" / "steam",
        home / ".local" / "share" / "Steam",
        home / "Library" / "Application Support" / "Steam",
        home / "Steam",
    ]


def _steam_root_entries(
    home: Path,
    *,
    registry_roots: Iterable[str | os.PathLike[str]] | None = None,
    registry_reader: Any = None,
    default_steam_roots: Iterable[str | os.PathLike[str]] | None = None,
    include_global_defaults: bool = False,
) -> list[tuple[Path, str]]:
    """按 注册表 → 常见默认路径 → home 目录 的顺序收集 Steam 根（去重）。"""
    entries: list[tuple[Path, str]] = []
    seen: set[str] = set()

    def add(raw: Any, source: str) -> None:
        path = _normalize_path_candidate(raw)
        if path is None:
            return
        key = _path_key(path)
        if key in seen:
            return
        seen.add(key)
        entries.append((path, source))

    registry_values: list[Any] = []
    if registry_roots is not None:
        registry_values = list(registry_roots)
    elif registry_reader is not None or include_global_defaults:
        try:
            if registry_reader is not None:
                registry_values = list(registry_reader())
            else:
                registry_values = list(_windows_registry_steam_roots())
        except Exception:
            registry_values = []
    for raw in registry_values:
        add(raw, "registry")

    default_values: list[Any] = []
    if default_steam_roots is not None:
        default_values = list(default_steam_roots)
    elif include_global_defaults:
        default_values = list(_default_steam_root_candidates())
    for raw in default_values:
        add(raw, "default")

    for raw in _home_steam_roots(home):
        add(raw, "home")
    return entries


def _vdf_tokens(text: str) -> Iterable[str]:
    """最小 VDF 词法分析：带引号字符串（处理 \\\\ / \\" 转义）、大括号、裸 token。"""
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
            continue
        if text.startswith("//", index):
            newline = text.find("\n", index)
            index = length if newline < 0 else newline + 1
            continue
        if char == "{":
            yield "{"
            index += 1
            continue
        if char == "}":
            yield "}"
            index += 1
            continue
        if char == '"':
            index += 1
            buffer: list[str] = []
            while index < length:
                current = text[index]
                if current == "\\" and index + 1 < length:
                    nxt = text[index + 1]
                    if nxt in ("\\", '"'):
                        buffer.append(nxt)
                    elif nxt == "n":
                        buffer.append("\n")
                    elif nxt == "t":
                        buffer.append("\t")
                    else:
                        # 非法/未知转义保留原字符，避免吞掉 Windows 单反斜杠路径。
                        buffer.append("\\")
                        buffer.append(nxt)
                    index += 2
                    continue
                if current == '"':
                    index += 1
                    break
                buffer.append(current)
                index += 1
            yield "".join(buffer)
            continue
        end = index
        while end < length and not text[end].isspace() and text[end] not in '{}"':
            end += 1
        if end == index:
            index += 1
            continue
        yield text[index:end]
        index = end


def _parse_vdf_tree(text: str) -> dict[str, Any]:
    tokens = iter(_vdf_tokens(text))

    def parse_block() -> dict[str, Any]:
        result: dict[str, Any] = {}
        while True:
            try:
                token = next(tokens)
            except StopIteration:
                return result
            if token == "}":
                return result
            if token == "{":
                continue
            key = token
            try:
                nxt = next(tokens)
            except StopIteration:
                result[key] = ""
                return result
            if nxt == "{":
                result[key] = parse_block()
            elif nxt == "}":
                result[key] = ""
                return result
            else:
                result[key] = nxt

    try:
        return parse_block()
    except Exception:
        return {}


def _ci_get(mapping: Any, key: str) -> Any:
    if not isinstance(mapping, dict):
        return None
    folded = key.casefold()
    for item_key, value in mapping.items():
        if str(item_key).casefold() == folded:
            return value
    return None


def parse_libraryfolders_vdf(text: str) -> list[dict[str, Any]]:
    """解析新旧 libraryfolders.vdf；返回按“apps 含 108600”优先排序的库列表。

    新版块：``"1" { "path" "D:\\SteamLibrary" "apps" { "108600" "..." } }``
    旧版：``"1" "D:\\SteamLibrary"``（数字键直接映射路径）。
    解析失败/损坏尽量返回已解析部分或空列表，绝不抛出到探测流程。
    """
    try:
        tree = _parse_vdf_tree(text)
        container = _ci_get(tree, "libraryfolders")
        if not isinstance(container, dict):
            return []
        libraries: dict[str, dict[str, Any]] = {}
        for key, value in container.items():
            path_raw: Any = None
            has_app = False
            if isinstance(value, str) and str(key).strip().isdigit():
                path_raw = value
            elif isinstance(value, dict):
                path_raw = _ci_get(value, "path")
                apps = _ci_get(value, "apps")
                if isinstance(apps, dict):
                    has_app = any(str(app_key).strip() == _WORKSHOP_APP_ID for app_key in apps.keys())
            if not isinstance(path_raw, str):
                continue
            path = _normalize_path_candidate(path_raw)
            if path is None:
                continue
            path_key = _path_key(path)
            existing = libraries.get(path_key)
            if existing is None:
                libraries[path_key] = {
                    "path": path,
                    "apps_has_108600": bool(has_app),
                    "library_key": str(key),
                }
            elif has_app:
                existing["apps_has_108600"] = True
        ordered = list(libraries.values())
        ordered.sort(key=lambda item: (0 if item["apps_has_108600"] else 1))
        return ordered
    except Exception:
        return []


def _read_libraryfolders_vdf(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    return parse_libraryfolders_vdf(text)


def _discover_steam_libraries(
    home: Path,
    *,
    registry_roots: Iterable[str | os.PathLike[str]] | None = None,
    registry_reader: Any = None,
    default_steam_roots: Iterable[str | os.PathLike[str]] | None = None,
    include_global_defaults: bool = False,
) -> dict[str, Any]:
    """发现 Steam 根与其库（含 VDF）；库按 apps 含 108600 优先排序。"""
    roots = _steam_root_entries(
        home,
        registry_roots=registry_roots,
        registry_reader=registry_reader,
        default_steam_roots=default_steam_roots,
        include_global_defaults=include_global_defaults,
    )
    libraries: dict[str, dict[str, Any]] = {}
    vdf_files: list[str] = []

    def add_library(
        raw_path: Any,
        source: str,
        steam_root: Path,
        steam_root_source: str,
        vdf_path: str = "",
        apps_has: bool = False,
    ) -> None:
        path = _normalize_path_candidate(raw_path)
        if path is None:
            return
        key = _path_key(path)
        existing = libraries.get(key)
        if existing is None:
            libraries[key] = {
                "path": path,
                "source": source,
                "steam_root": steam_root,
                "steam_root_source": steam_root_source,
                "vdf_path": vdf_path,
                "apps_has_108600": bool(apps_has),
            }
            return
        existing["apps_has_108600"] = existing["apps_has_108600"] or bool(apps_has)
        if source == "libraryfolders.vdf" and existing["source"] != "libraryfolders.vdf":
            existing.update(
                source=source,
                steam_root=steam_root,
                steam_root_source=steam_root_source,
                vdf_path=vdf_path,
            )

    for root, root_source in roots:
        add_library(root, root_source, root, root_source)
        for relative in (
            "steamapps/libraryfolders.vdf",
            "config/libraryfolders.vdf",
            "libraryfolders.vdf",
        ):
            vdf_path = root / Path(relative)
            try:
                if not vdf_path.is_file():
                    continue
                text = vdf_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            vdf_files.append(str(vdf_path))
            for item in parse_libraryfolders_vdf(text):
                add_library(
                    item["path"],
                    "libraryfolders.vdf",
                    root,
                    root_source,
                    str(vdf_path),
                    item["apps_has_108600"],
                )
    ordered = list(libraries.values())
    ordered.sort(key=lambda item: (0 if item["apps_has_108600"] else 1))
    return {
        "steam_roots": [{"path": root, "source": source} for root, source in roots],
        "libraries": ordered,
        "vdf_files": list(dict.fromkeys(vdf_files)),
    }


def _steam_library_roots(home: Path, *, include_global_env: bool = True) -> list[Path]:
    """版本探测用：返回发现的 Steam/库根（库路径去重，高优先级在前）。"""
    discovery = _discover_steam_libraries(
        home, include_global_defaults=include_global_env
    )
    return [entry["path"] for entry in discovery["libraries"]]


def _steam_workshop_candidates(home: Path) -> list[Path]:
    discovery = _discover_steam_libraries(
        home, include_global_defaults=home is None
    )
    return [
        entry["path"] / "steamapps" / "workshop" / "content" / _WORKSHOP_APP_ID
        for entry in discovery["libraries"]
    ]


def _windows_drive_roots() -> list[Path]:
    """轻量枚举 C:–Z: 已挂载且可访问的盘符根；不做任何递归扫描。

    优先用 ``GetLogicalDrives()`` 获取已挂载盘符（跳过未挂载/未分配盘符）；
    失败时回退为逐盘符 ``Path.exists()``。任一盘符的权限/IO 异常静默跳过。
    """
    if os.name != "nt":
        return []
    letters: list[str] = []
    try:
        import ctypes

        mask = ctypes.windll.kernel32.GetLogicalDrives()
        if isinstance(mask, int) and mask > 0:
            letters = [chr(65 + index) for index in range(2, 26) if mask & (1 << index)]
    except Exception:
        letters = []
    if not letters:
        letters = list("CDEFGHIJKLMNOPQRSTUVWXYZ")
    roots: list[Path] = []
    for letter in letters:
        candidate = Path(f"{letter}:/")
        try:
            if candidate.exists():
                roots.append(candidate)
        except OSError:
            continue
    return roots


def _workshop_dir_info(path: Path) -> dict[str, Any]:
    """只读统计一个候选 108600 目录（单层 iterdir，不递归）。

    ``nonempty`` 仅在存在文件或至少一个非空直接子目录时为真；空目录与只含空
    子目录的残留不算有效。``subdir_count`` 为直接子目录数量，用于在多个有效
    候选中优先选择内容更多的那个。所有权限/IO 异常转为空统计，不向外抛出。
    """
    info: dict[str, Any] = {
        "exists": False,
        "nonempty": False,
        "subdir_count": 0,
        "file_count": 0,
        "error": "",
    }
    try:
        if not path.is_dir():
            return info
        info["exists"] = True
        entries = list(path.iterdir())
    except OSError as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
        return info
    has_nonempty_child = False
    for entry in entries:
        try:
            if entry.is_file():
                info["file_count"] += 1
                has_nonempty_child = True
            elif entry.is_dir():
                info["subdir_count"] += 1
                if any(entry.iterdir()):
                    has_nonempty_child = True
        except OSError:
            continue
    info["nonempty"] = has_nonempty_child
    return info


def _workshop_dir_state(path: Path) -> tuple[bool, bool]:
    """兼容辅助：返回 (目录存在, 含有效非空内容)。"""
    info = _workshop_dir_info(path)
    return bool(info["exists"]), bool(info["nonempty"])


def _steam_source_label(source: str) -> str:
    return {
        "registry": "注册表",
        "default": "默认安装路径",
        "home": "用户目录",
        "libraryfolders.vdf": "libraryfolders.vdf",
    }.get(source, source)


def detect_steam_workshop(
    home: str | os.PathLike[str] | None = None,
    *,
    registry_roots: Iterable[str | os.PathLike[str]] | None = None,
    registry_reader: Any = None,
    default_steam_roots: Iterable[str | os.PathLike[str]] | None = None,
    drive_roots: Iterable[str | os.PathLike[str]] | None = None,
    include_global_defaults: bool | None = None,
) -> dict[str, Any]:
    """只读探测 Project Zomboid 工坊 108600 目录并记录命中来源。

    流程：注册表 Steam 根 → 默认安装根 → home Steam 根 → 各根
    ``steamapps/libraryfolders.vdf``（新旧格式，apps 含 108600 优先）→ 检查所有
    库下 ``steamapps/workshop/content/108600``；如无有效库候选，则轻量枚举盘符
    检查常见顶层目录（不递归）。候选按规范化路径去重；空目录/仅空子目录的残留
    视为无效。若有多个非空候选，选择直接子目录数量最多者（并列时文件数多者、
    apps 含 108600 者、发现顺序靠前者优先），并在 ``matches`` 列出全部有效命中。

    返回 ``source`` 为 registry / libraryfolders.vdf / drive_fallback /
    default-steam-root / home-steam-root / not-found 之一，并含
    ``source_detail``、``matches`` 与 ``candidates`` 检查记录。
    """
    explicit_home = home is not None
    home_path = Path(home).expanduser() if explicit_home else Path.home()
    include_global = (
        (not explicit_home) if include_global_defaults is None else bool(include_global_defaults)
    )
    discovery = _discover_steam_libraries(
        home_path,
        registry_roots=registry_roots,
        registry_reader=registry_reader,
        default_steam_roots=default_steam_roots,
        include_global_defaults=include_global,
    )
    candidates_report: list[dict[str, Any]] = []
    candidate_by_key: dict[str, dict[str, Any]] = {}
    matches: list[dict[str, Any]] = []

    def probe_candidate(
        candidate: Path,
        *,
        source: str,
        detail: str,
        library_source: str,
        steam_root: Path | str,
        steam_root_source: str,
        apps_has_108600: bool = False,
        vdf_path: str = "",
    ) -> None:
        try:
            key = _path_key(candidate)
        except OSError:
            key = os.path.normcase(str(candidate))
        if key in candidate_by_key:
            return
        try:
            info = _workshop_dir_info(candidate)
        except OSError as exc:
            # 权限不足、光驱未就绪、断开的网络盘/移动盘等：静默跳过该候选。
            info = {
                "exists": False,
                "nonempty": False,
                "subdir_count": 0,
                "file_count": 0,
                "error": f"{type(exc).__name__}: {exc}",
            }
        report = {
            "path": str(candidate),
            "exists": bool(info.get("exists", False)),
            "nonempty": bool(info.get("nonempty", False)),
            "subdir_count": int(info.get("subdir_count", 0)),
            "file_count": int(info.get("file_count", 0)),
            "error": str(info.get("error", "")),
            "library_source": library_source,
            "source": source,
            "source_detail": detail,
            "steam_root": str(steam_root),
            "steam_root_source": steam_root_source,
            "apps_has_108600": bool(apps_has_108600),
            "vdf_path": vdf_path,
            "order": len(candidates_report),
        }
        candidates_report.append(report)
        candidate_by_key[key] = report
        if report["nonempty"]:
            matches.append(report)

    for library in discovery["libraries"]:
        candidate = library["path"] / "steamapps" / "workshop" / "content" / _WORKSHOP_APP_ID
        if library["source"] == "libraryfolders.vdf":
            root_source = library["steam_root_source"]
            source = "libraryfolders.vdf"
            library_source = "libraryfolders.vdf"
            root_label = _steam_source_label(root_source)
            detail = (
                f"{root_label} Steam 根目录 {library['steam_root']} 的 "
                f"libraryfolders.vdf（{library['vdf_path']}）"
                + ("，apps 含 108600（高优先级）" if library["apps_has_108600"] else "")
                + f" → {candidate}"
            )
        else:
            root_source = library["source"]
            source = {
                "registry": "registry",
                "default": "default-steam-root",
                "home": "home-steam-root",
            }.get(root_source, "steam-root")
            library_source = root_source
            detail = (
                f"{_steam_source_label(root_source)} Steam 根目录 {library['path']} → {candidate}"
            )
        probe_candidate(
            candidate,
            source=source,
            detail=detail,
            library_source=library_source,
            steam_root=library["steam_root"],
            steam_root_source=root_source,
            apps_has_108600=library["apps_has_108600"],
            vdf_path=library["vdf_path"],
        )

    def ordered_matches() -> list[dict[str, Any]]:
        return sorted(
            matches,
            key=lambda item: (
                -int(item["subdir_count"]),
                -int(item["file_count"]),
                0 if item["apps_has_108600"] else 1,
                int(item["order"]),
            ),
        )

    def result_for(chosen: dict[str, Any]) -> dict[str, Any]:
        ordered = ordered_matches()
        return {
            "workshop": chosen["path"],
            "source": chosen["source"],
            "source_detail": chosen["source_detail"],
            "steam_root": chosen["steam_root"],
            "steam_root_source": chosen["steam_root_source"],
            "vdf_path": chosen["vdf_path"],
            "subdir_count": chosen["subdir_count"],
            "file_count": chosen["file_count"],
            "matches": [
                {
                    "path": item["path"],
                    "source": item["source"],
                    "nonempty": item["nonempty"],
                    "subdir_count": item["subdir_count"],
                    "file_count": item["file_count"],
                    "apps_has_108600": item["apps_has_108600"],
                    "steam_root": item["steam_root"],
                    "selected": item is chosen,
                }
                for item in ordered
            ],
            "candidates": candidates_report,
            "vdf_files": discovery["vdf_files"],
        }

    # 库候选若已有有效命中，先在这些候选中择优，不触发盘符遍历。
    if matches:
        return result_for(ordered_matches()[0])

    fallback_roots: list[Path] = []
    seen_roots: set[str] = set()
    raw_drives = (
        list(drive_roots)
        if drive_roots is not None
        else (_windows_drive_roots() if include_global else [])
    )
    for raw_root in raw_drives:
        try:
            root = _normalize_path_candidate(raw_root)
        except Exception:
            root = None
        if root is None:
            continue
        key = _path_key(root)
        if key in seen_roots:
            continue
        seen_roots.add(key)
        fallback_roots.append(root)
    for drive_root in fallback_roots:
        for template in _DRIVE_FALLBACK_TEMPLATES:
            candidate = (
                drive_root
                / template
                / "steamapps"
                / "workshop"
                / "content"
                / _WORKSHOP_APP_ID
            )
            probe_candidate(
                candidate,
                source="drive_fallback",
                detail=f"盘符兜底：{candidate}",
                library_source="drive_fallback",
                steam_root=drive_root,
                steam_root_source="drive_fallback",
            )
        # 可选：盘符根本身就含 steamapps/workshop/content/108600。
        root_candidate = (
            drive_root / "steamapps" / "workshop" / "content" / _WORKSHOP_APP_ID
        )
        probe_candidate(
            root_candidate,
            source="drive_fallback",
            detail=f"盘符兜底：{root_candidate}",
            library_source="drive_fallback",
            steam_root=drive_root,
            steam_root_source="drive_fallback",
        )
    if matches:
        return result_for(ordered_matches()[0])

    detail = f"未找到有效的 108600 工坊目录（已检查 {len(candidates_report)} 个候选）"
    return {
        "workshop": "",
        "source": "not-found",
        "source_detail": detail,
        "steam_root": "",
        "steam_root_source": "",
        "vdf_path": "",
        "subdir_count": 0,
        "file_count": 0,
        "matches": [],
        "candidates": candidates_report,
        "vdf_files": discovery["vdf_files"],
    }


def _decode_text_prefix(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _read_text_prefix(path: Path, limit: int = 131072) -> str:
    """只读文件头部（日志可能很大）；失败返回空字符串，不向外抛错。"""
    try:
        with path.open("rb") as stream:
            return _decode_text_prefix(stream.read(limit))
    except OSError:
        return ""


def _normalize_detected_version(raw: str) -> str:
    try:
        normalized = normalize_version_text(raw)
    except (TypeError, ValueError):
        return ""
    major = normalized.split(".", 1)[0]
    if major.isdigit() and int(major) in _VERSION_MAJORS:
        return normalized
    return ""


def _detect_version_from_log_text(text: str) -> str:
    """从 console/coop-console 头部匹配 ``version=41.78.16`` 等常见行。"""
    for match in _LOG_VERSION_RE.finditer(text):
        normalized = _normalize_detected_version(match.group(1))
        if normalized:
            return normalized
    return ""


def _json_version_value(value: Any, depth: int = 0) -> str:
    if depth > 4:
        return ""
    if isinstance(value, dict):
        for key, item in value.items():
            if key.casefold() in {
                "version",
                "gameversion",
                "game_version",
                "buildversion",
                "build_version",
            } and isinstance(item, (str, int, float)):
                normalized = _normalize_detected_version(str(item))
                if normalized:
                    return normalized
        for item in value.values():
            found = _json_version_value(item, depth + 1)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _json_version_value(item, depth + 1)
            if found:
                return found
    return ""


def _detect_version_from_marker_text(text: str, *, json_only: bool = False) -> str:
    cleaned = text.replace("\ufeff", "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith(("{", "[")):
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            if json_only:
                return ""
        else:
            found = _json_version_value(data)
            if found:
                return found
            if json_only:
                return ""
    for match in _MARKER_VERSION_RE.finditer(cleaned):
        normalized = _normalize_detected_version(match.group(1))
        if normalized:
            return normalized
    if json_only:
        return ""
    match = _PLAIN_VERSION_RE.search(cleaned)
    if match:
        return _normalize_detected_version(match.group(1))
    return ""


def _acf_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in re.findall(r'"([^"]+)"\s+"([^"]*)"', text):
        values.setdefault(key.casefold(), value)
    return values


def _user_zomboid_dirs(home: Path) -> list[Path]:
    return [
        home / "Zomboid",
        home / "Library" / "Application Support" / "Zomboid",
        home / ".zomboid",
    ]


def autodetect_game_version(
    home: str | os.PathLike[str] | None = None,
    *,
    log_path: str = "",
    install_roots: list[str | os.PathLike[str]] | None = None,
) -> dict[str, str]:
    """只读探测本机 Project Zomboid 版本号；失败返回空字段，不抛异常。

    读取顺序（找到即返回）：
    1. 显式给出的日志文件/目录（如当前日志输入框）的头部；
    2. 用户 Zomboid 目录的 ``version.txt``（Build 42 玩家目录常见）；
    3. 用户 Zomboid 目录下 ``console.txt`` / ``coop-console.txt``（含 Logs 子目录）头部；
    4. Steam 游戏安装目录的版本标记（version.txt、ProjectZomboid64.json 等）；
    5. Steam ``appmanifest_108600.acf`` 中显式可解析的版本字段（buildid 不当作版本）。

    ``appmanifest_108600.acf`` 的 ``installdir`` 也会辅助定位安装目录。所有候选
    最后都经 ``normalize_version_text()`` 校验，仅接受 40–42 主版本。
    """
    explicit_home = home is not None
    home_path = Path(home).expanduser() if explicit_home else Path.home()
    library_roots = _steam_library_roots(
        home_path, include_global_env=not explicit_home
    )

    # 1) 显式日志文件/目录
    if str(log_path).strip():
        explicit = Path(log_path).expanduser()
        log_candidates: list[Path] = []
        if explicit.is_file():
            log_candidates.append(explicit)
        elif explicit.is_dir():
            for name in ("console.txt", "coop-console.txt"):
                log_candidates.append(explicit / name)
            for name in ("console.txt", "coop-console.txt"):
                log_candidates.append(explicit / "Logs" / name)
        for candidate in log_candidates:
            version = _detect_version_from_log_text(_read_text_prefix(candidate))
            if version:
                return {
                    "version": version,
                    "source": f"{candidate.name} 启动日志头部",
                    "source_path": str(candidate),
                }

    data_dirs = _user_zomboid_dirs(home_path)

    # 2) 用户目录 version.txt（Build 42 常见）
    for data_dir in data_dirs:
        for name in ("version.txt", "game-version.txt"):
            candidate = data_dir / name
            if not candidate.is_file():
                continue
            version = _detect_version_from_marker_text(
                _read_text_prefix(candidate, 16384)
            )
            if version:
                return {
                    "version": version,
                    "source": f"{data_dir.name}/{name}",
                    "source_path": str(candidate),
                }

    # 3) 用户目录的 console.txt / coop-console.txt 头部
    for data_dir in data_dirs:
        for relative in (
            "console.txt",
            "coop-console.txt",
            "Logs/console.txt",
            "Logs/coop-console.txt",
        ):
            candidate = data_dir / relative
            if not candidate.is_file():
                continue
            version = _detect_version_from_log_text(_read_text_prefix(candidate))
            if version:
                return {
                    "version": version,
                    "source": f"{candidate.name} 启动日志头部",
                    "source_path": str(candidate),
                }

    # 4) Steam 安装目录（appmanifest 的 installdir 与显式 version 字段仅作辅助）
    install_candidates: list[Path] = []
    manifest_version: tuple[str, Path] | None = None
    if install_roots is not None:
        for raw_root in install_roots:
            path = Path(raw_root).expanduser()
            if path not in install_candidates:
                install_candidates.append(path)
    else:
        for library in library_roots:
            manifest = library / "steamapps" / "appmanifest_108600.acf"
            if not manifest.is_file():
                continue
            values = _acf_values(_read_text_prefix(manifest, 65536))
            install_dir = values.get("installdir", "").strip()
            if install_dir:
                candidate = library / "steamapps" / "common" / install_dir
                if candidate not in install_candidates:
                    install_candidates.append(candidate)
            if manifest_version is None:
                for key in ("version", "gameversion", "game_version", "buildversion"):
                    version = _normalize_detected_version(values.get(key, ""))
                    if version:
                        manifest_version = (version, manifest)
                        break
        for library in library_roots:
            candidate = library / "steamapps" / "common" / "ProjectZomboid"
            if candidate not in install_candidates:
                install_candidates.append(candidate)
        if not explicit_home:
            for candidate in (
                Path("C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid"),
                Path("C:/Program Files/Steam/steamapps/common/ProjectZomboid"),
                Path("D:/SteamLibrary/steamapps/common/ProjectZomboid"),
                Path("E:/SteamLibrary/steamapps/common/ProjectZomboid"),
            ):
                if candidate not in install_candidates:
                    install_candidates.append(candidate)

    for install_root in install_candidates:
        if not install_root.is_dir():
            continue
        for name in (
            "version.txt",
            "version",
            "gameversion.txt",
            "game-version.txt",
            "buildversion.txt",
            "ProjectZomboid64.json",
            "ProjectZomboid.json",
        ):
            candidate = install_root / name
            if not candidate.is_file():
                continue
            version = _detect_version_from_marker_text(
                _read_text_prefix(candidate, 32768),
                json_only=candidate.suffix.casefold() == ".json",
            )
            if version:
                return {
                    "version": version,
                    "source": f"{install_root.name}/{name}",
                    "source_path": str(candidate),
                }

    # 5) appmanifest 显式版本字段（没有则跳过；绝不把 buildid 当游戏版本）。
    if manifest_version is not None:
        version, manifest = manifest_version
        return {
            "version": version,
            "source": "appmanifest_108600.acf",
            "source_path": str(manifest),
        }
    return {"version": "", "source": "", "source_path": ""}


def autodetect_game_directories(
    home: str | os.PathLike[str] | None = None,
    log_path: str = "",
    *,
    registry_roots: Iterable[str | os.PathLike[str]] | None = None,
    registry_reader: Any = None,
    default_steam_roots: Iterable[str | os.PathLike[str]] | None = None,
    drive_roots: Iterable[str | os.PathLike[str]] | None = None,
    include_global_defaults: bool | None = None,
) -> dict[str, str]:
    """尽力探测本机工坊、本地 mods、默认日志目录与游戏版本；失败均不抛错。

    工坊 108600 由 :func:`detect_steam_workshop` 负责（注册表 → 默认 Steam 根 →
    libraryfolders.vdf 新旧格式/多盘符库 → 盘符兜底 → 跳过空目录），并在返回中
    记录 ``workshop_source`` / ``workshop_detail`` / ``steam_root``。``home`` 显式
    传入时默认不读取真实注册表/全局盘符，可用 ``registry_roots`` / ``drive_roots``
    等注入测试环境；生产调用 ``home=None`` 会启用注册表与盘符兜底。
    """
    home_path = Path(home).expanduser() if home is not None else Path.home()
    local_candidates = [
        home_path / "Zomboid" / "mods",
        home_path / "Library" / "Application Support" / "Zomboid" / "mods",
        home_path / ".zomboid" / "mods",
    ]
    local = next((path for path in local_candidates if path.is_dir()), local_candidates[0])
    zomboid_dir = local.parent

    workshop_info = detect_steam_workshop(
        home,
        registry_roots=registry_roots,
        registry_reader=registry_reader,
        default_steam_roots=default_steam_roots,
        drive_roots=drive_roots,
        include_global_defaults=include_global_defaults,
    )
    logs = zomboid_dir if zomboid_dir.is_dir() else home_path / "Zomboid"
    detected = {
        "workshop": str(workshop_info.get("workshop", "")),
        "workshop_source": str(workshop_info.get("source", "not-found")),
        "workshop_detail": str(workshop_info.get("source_detail", "")),
        "workshop_vdf": str(workshop_info.get("vdf_path", "")),
        "steam_root": str(workshop_info.get("steam_root", "")),
        "local": str(local),
        "logs": str(logs),
        "zomboid_dir": str(zomboid_dir),
    }
    # home=None 时保留生产模式的全局探测；显式 home 仅作隔离测试。
    version_info = autodetect_game_version(home if home is not None else None, log_path=log_path)
    detected["game_version"] = version_info["version"]
    detected["game_version_source"] = version_info["source"]
    detected["game_version_path"] = version_info["source_path"]
    return detected
