"""console.txt / coop-console.txt 报错解析与已安装 MOD 反查。"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Sequence

from .models import (
    LOG_SEVERITY_ERROR,
    LOG_SEVERITY_INFO,
    LOG_SEVERITY_WARN,
    LogIssue,
    LogParseResult,
    ModInfo,
    OperationCancelled,
    RulesConfig,
)


ProgressCallback = Callable[[str, float], None]
CancelCallback = Callable[[], bool]
LOG_FILENAMES = ("console.txt", "coop-console.txt")
_PATH_TOKEN_RE = re.compile(r"[A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+")
_STACKISH_PREFIXES = (
    "at ",
    "caused by",
    "java.",
    "javax.",
    "stack trace",
    "---",
    "function:",
    "callframe",
    "file:",
    "lua",
    "traceback",
)
_NEW_RECORD_RE = re.compile(
    r"^(?:LOG|WARN|WARNING|ERROR|INFO|DEBUG|TRACE|FATAL)\s*:|"
    r"^\[?\d{4}[-/]\d{2}[-/]\d{2}|^\[?\d{2}:\d{2}:\d{2}",
    re.IGNORECASE,
)
_MAX_STACK_LINES = 70


def _decode_log_bytes(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _noop_progress(_message: str, _fraction: float) -> None:
    return


def _normalize_line_path(value: str) -> str:
    normalized = value.replace("\\", "/").strip().strip("\"'")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/")
    return normalized.casefold()


class ModResolver:
    """按文件相对路径、绝对目录片段、ID、名称、工坊号把日志文本反查到 MOD。"""

    def __init__(self, mods: Iterable[ModInfo], enabled_uids: Iterable[str] | None = None):
        mods = [mod for mod in mods if mod.mod_id]
        enabled_set = set(enabled_uids or [])
        self.mods = sorted(
            mods,
            key=lambda mod: (
                0 if mod.uid in enabled_set else 1,
                mod.display_name.casefold(),
                mod.mod_id.casefold(),
                mod.uid,
            ),
        )
        self._mod_by_uid = {mod.uid: mod for mod in self.mods}
        self._order = {mod.uid: index for index, mod in enumerate(self.mods)}
        self._path_to_uids: dict[str, set[str]] = {}
        self._basename_to_uids: dict[str, set[str]] = {}
        self._alias_to_uids: dict[str, set[str]] = {}

        for mod in self.mods:
            paths: set[str] = set()
            for rel in mod.all_paths:
                paths.add(rel.replace("\\", "/"))
            for file_info in mod.files:
                paths.add(file_info.rel_path.replace("\\", "/"))
            for rel in paths:
                normalized = _normalize_line_path(rel)
                self._path_to_uids.setdefault(normalized, set()).add(mod.uid)
                basename = PurePosixPath(normalized).name
                self._basename_to_uids.setdefault(basename, set()).add(mod.uid)

            aliases = {
                mod.mod_id.strip().casefold(),
                mod.folder_name.strip().casefold(),
            }
            if len(mod.name.strip()) >= 4:
                aliases.add(mod.name.strip().casefold())
            if mod.workshop_id and len(mod.workshop_id) >= 5:
                aliases.add(mod.workshop_id.casefold())
            for alias in aliases:
                if len(alias) >= 2:
                    self._alias_to_uids.setdefault(alias, set()).add(mod.uid)

        self._alias_pattern: re.Pattern[str] | None = None
        if self._alias_to_uids:
            ordered_aliases = sorted(self._alias_to_uids, key=lambda item: (-len(item), item))
            alternation = "|".join(re.escape(alias) for alias in ordered_aliases)
            self._alias_pattern = re.compile(
                rf"(?<![A-Za-z0-9_])(?:{alternation})(?![A-Za-z0-9_])",
                re.IGNORECASE,
            )

    def _path_uids(self, normalized_line: str) -> set[str]:
        matched: set[str] = set()
        basename_fallbacks: set[str] = set()
        for raw_token in _PATH_TOKEN_RE.findall(normalized_line):
            token = _normalize_line_path(raw_token)
            if not token:
                continue
            candidates = {token}
            # 控制台常打印绝对路径或 media/... 相对路径；取 media/ 起的后缀即可命中。
            start = 0
            while True:
                index = token.find("media/", start)
                if index < 0:
                    break
                candidates.add(token[index:])
                start = index + 1
            exact_matches: set[str] = set()
            for candidate in candidates:
                exact_matches.update(self._path_to_uids.get(candidate, set()))
            if exact_matches:
                matched.update(exact_matches)
            elif "/" in token or "\\" in raw_token:
                basename = PurePosixPath(token).name
                basename_fallbacks.update(self._basename_to_uids.get(basename, set()))
            else:
                matched.update(self._basename_to_uids.get(token, set()))
        matched.update(basename_fallbacks)
        return matched

    def resolve_uids(self, text: str) -> list[str]:
        normalized_line = text.replace("\\", "/").casefold()
        matched = self._path_uids(normalized_line)
        if self._alias_pattern is not None:
            for match in self._alias_pattern.finditer(normalized_line):
                matched.update(self._alias_to_uids.get(match.group(0).casefold(), set()))
        return sorted(matched, key=lambda uid: self._order.get(uid, 10**9))

    def resolve(self, text: str) -> list[ModInfo]:
        return [self._mod_by_uid[uid] for uid in self.resolve_uids(text)]


def _compile_patterns(rules: RulesConfig) -> list[tuple[str, str, re.Pattern[str]]]:
    return [
        (pattern.name, pattern.severity, re.compile(pattern.regex, re.IGNORECASE))
        for pattern in rules.console_error_patterns
    ]


def _match_line(
    line: str, compiled: list[tuple[str, str, re.Pattern[str]]]
) -> tuple[str, str, re.Pattern[str], re.Match[str]] | None:
    for name, severity, regex in compiled:
        match = regex.search(line)
        if match is not None:
            return name, severity, regex, match
    return None


def _is_stackish(line: str) -> bool:
    stripped = line.lstrip().casefold()
    return stripped.startswith(_STACKISH_PREFIXES) or line[:1].isspace()


def _collect_stack(
    lines: list[str],
    start: int,
    compiled: list[tuple[str, str, re.Pattern[str]]],
) -> tuple[str, int]:
    """返回（堆栈文本, 下一个未消费行下标）。遇到下一条报错记录即停止。"""
    block = [lines[start]]
    cursor = start + 1
    while cursor < len(lines) and len(block) < _MAX_STACK_LINES:
        current = lines[cursor]
        if not current.strip():
            break
        is_match = _match_line(current, compiled) is not None
        if is_match and not _is_stackish(current):
            break
        if _NEW_RECORD_RE.match(current.lstrip()) and not _is_stackish(current):
            break
        block.append(current)
        cursor += 1
    return "\n".join(block), cursor


def parse_console_text(
    text: str,
    rules: RulesConfig,
    resolver: ModResolver | None = None,
    source_name: str = "console.txt",
) -> list[LogIssue]:
    """解析一段控制台文本；返回按出现顺序排列的 LogIssue。纯计算。"""
    lines = text.splitlines()
    compiled = _compile_patterns(rules)
    issues: list[LogIssue] = []
    cursor = 0
    while cursor < len(lines):
        line = lines[cursor]
        matched = _match_line(line, compiled)
        if matched is None:
            cursor += 1
            continue
        name, severity, regex, match = matched
        stack, next_cursor = _collect_stack(lines, cursor, compiled)
        related_uids = resolver.resolve_uids(stack) if resolver is not None else []
        related = (
            [resolver._mod_by_uid[uid] for uid in related_uids if uid in resolver._mod_by_uid]
            if resolver is not None
            else []
        )
        related_ids: list[str] = []
        for mod in related:
            if mod.mod_id not in related_ids:
                related_ids.append(mod.mod_id)
        issues.append(
            LogIssue(
                source_file=source_name,
                line_no=cursor + 1,
                severity=severity,
                category=name,
                message=line.strip(),
                matched_text=match.group(0),
                stack_trace=stack,
                related_mod_ids=related_ids,
                related_mod_uids=related_uids,
            )
        )
        cursor = max(next_cursor, cursor + 1)
    return issues


def discover_log_files(target: str | os.PathLike[str]) -> list[Path]:
    """把目录或文件路径解析成 console.txt / coop-console.txt 列表。

    目录会检查自身以及其 ``logs`` / ``Logs`` 子目录。调用方必须位于后台线程。
    """
    path = Path(target).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"日志路径不存在：{path}")
    if path.is_file():
        return [path.resolve()]
    if not path.is_dir():
        raise FileNotFoundError(f"日志路径既不是文件也不是目录：{path}")
    discovered: list[Path] = []
    seen: set[str] = set()
    for base in (path, path / "logs", path / "Logs"):
        if not base.is_dir():
            continue
        for filename in LOG_FILENAMES:
            candidate = base / filename
            try:
                if not candidate.is_file():
                    continue
                resolved = candidate.resolve()
            except OSError:
                continue
            key = os.path.normcase(str(resolved)).casefold()
            if key not in seen:
                seen.add(key)
                discovered.append(resolved)
    return discovered


def parse_log_files(
    paths: Sequence[str | os.PathLike[str]],
    rules: RulesConfig,
    mods: Iterable[ModInfo] = (),
    enabled_uids: Iterable[str] | None = None,
    progress: ProgressCallback | None = None,
    cancel: CancelCallback | None = None,
) -> LogParseResult:
    """逐文件读取并解析日志。同步核心，必须由后台 Worker 调用。"""
    started = time.perf_counter()
    progress = progress or _noop_progress
    resolver = ModResolver(list(mods), enabled_uids)
    result = LogParseResult()
    files = [Path(path) for path in paths]
    total = len(files)
    for index, path in enumerate(files):
        if cancel is not None and cancel():
            raise OperationCancelled()
        progress(f"解析日志 {index + 1}/{max(total, 1)} · {path.name}", index / max(total, 1))
        try:
            raw = path.read_bytes()
        except OSError:
            result.missing_files.append(str(path))
            continue
        text = _decode_log_bytes(raw)
        issues = parse_console_text(text, rules, resolver, source_name=path.name)
        result.issues.extend(issues)
        result.scanned_files.append(str(path))
    result.elapsed_seconds = time.perf_counter() - started
    progress(f"日志解析完成：{len(result.issues)} 条命中", 1.0)
    return result


def parse_logs_from_path(
    target: str | os.PathLike[str],
    rules: RulesConfig,
    mods: Iterable[ModInfo] = (),
    enabled_uids: Iterable[str] | None = None,
    progress: ProgressCallback | None = None,
    cancel: CancelCallback | None = None,
) -> LogParseResult:
    """解析用户指定的日志文件或目录（目录只查找两种约定的文件名）。"""
    files = discover_log_files(target)
    if not files:
        raise FileNotFoundError(
            f"在 {target} 中未找到 console.txt 或 coop-console.txt"
        )
    return parse_log_files(files, rules, mods, enabled_uids, progress, cancel)


def format_log_summary(
    result: LogParseResult,
    issues: Sequence[LogIssue] | None = None,
    max_items: int | None = None,
) -> str:
    """生成可直接粘贴到论坛/群聊的纯文本摘要。"""
    selected = list(result.issues if issues is None else issues)
    errors = sum(1 for issue in selected if issue.severity == LOG_SEVERITY_ERROR)
    warnings = sum(1 for issue in selected if issue.severity == LOG_SEVERITY_WARN)
    infos = sum(1 for issue in selected if issue.severity == LOG_SEVERITY_INFO)
    lines = [
        "Project Zomboid 日志诊断摘要",
        f"扫描文件：{len(result.scanned_files)} 个 · 命中 {len(selected)} 条"
        f"（ERROR {errors} / WARN {warnings} / INFO {infos}）",
    ]
    if result.scanned_files:
        lines.append("日志：" + "、".join(Path(path).name for path in result.scanned_files))
    lines.append("")
    if not selected:
        lines.append("未匹配到 console_error_patterns 中的报错。")
        return "\n".join(lines)
    shown = selected if max_items is None else selected[:max_items]
    for index, issue in enumerate(shown, 1):
        lines.append(
            f"[{index}] {issue.severity} · {issue.category} · "
            f"{Path(issue.source_file).name}:{issue.line_no}"
        )
        message_lines = issue.stack_trace.splitlines() or [issue.message]
        lines.append("    " + message_lines[0].strip())
        for extra in message_lines[1:6]:
            lines.append("    " + extra.rstrip())
        if len(message_lines) > 6:
            lines.append(f"    … 其余 {len(message_lines) - 6} 行见完整堆栈")
        if issue.related_mod_ids:
            lines.append("    可能相关 MOD：" + " / ".join(issue.related_mod_ids))
        lines.append("")
    if max_items is not None and len(selected) > max_items:
        lines.append(f"… 另有 {len(selected) - max_items} 条未列出。")
    return "\n".join(lines).rstrip()
