"""Qt 线程基础设施与只读后台任务。

所有磁盘 I/O、哈希、拓扑排序、冲突比对与日志解析都在 ``QThreadPool`` 的
``QRunnable`` 中执行；主线程只接收 Signal、更新模型和绘制界面。
"""

from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from core.checker import check_mods
from core.exporter import (
    build_report_data,
    collect_protected_roots,
    export_default_backup,
    export_json_report,
    export_markdown_report,
    export_preset_file,
    export_rules_file,
    export_server_config,
    export_singleplayer_manifest,
    load_preset_file,
    order_export_blockers,
    render_default_backup,
    render_singleplayer_manifest,
    render_server_config,
    server_export_blockers,
    SINGLEPLAYER_MANIFEST_FORMATS,
)
from core.log_parser import parse_logs_from_path
from core.models import (
    CheckResult,
    ExportBlockedError,
    LogParseResult,
    ModInfo,
    OperationCancelled,
    RulesConfig,
    SortResult,
    load_rules,
)
from core.scanner import (
    ScanResult,
    autodetect_game_directories,
    normalize_version_text,
    scan_mods,
)
from core.reference import diff_against_reference, load_reference_file
from core.order_snapshot import (
    OrderSnapshot,
    export_order_snapshot_file,
    load_order_snapshot_file,
    order_snapshot_from_dict,
)
from core.sorter import sort_mods, validate_manual_order


WorkerFunction = Callable[[Callable[[str, float], None], Callable[[], bool]], Any]


@dataclass
class AnalysisResult:
    sort_result: SortResult
    check_result: CheckResult
    config_text: str
    enabled_uids: list[str]
    order_uids: list[str]
    ignored_keys: list[str]
    mode: str = "auto"
    manifest_texts: dict[str, str] = field(default_factory=dict)

    @property
    def config_available(self) -> bool:
        return not server_export_blockers(
            self.sort_result, self.check_result, self.config_text
        )

    @property
    def manifest_available(self) -> bool:
        """单机纯 ID 清单与服务端片段共用 order_export_blockers 口径。"""
        return not order_export_blockers(self.sort_result, self.check_result)

    @property
    def skipped_optional_rules(self) -> list[str]:
        return list(self.sort_result.skipped_optional_rules)

    @property
    def skipped_optional_count(self) -> int:
        return len(self.sort_result.skipped_optional_rules)


@dataclass
class ScanAnalysis:
    scan_result: ScanResult
    rules: RulesConfig
    analysis: AnalysisResult


@dataclass
class ExportOutcome:
    kind: str
    path: str
    bytes_written: int = 0


@dataclass
class ExportRequest:
    kind: str
    destination: str
    mods: list[ModInfo]
    rules: RulesConfig
    target_version: str
    workshop_path: str = ""
    local_path: str = ""
    enabled_uids: list[str] = field(default_factory=list)
    order_uids: list[str] = field(default_factory=list)
    ignored_keys: list[str] = field(default_factory=list)
    log_result: LogParseResult | None = None
    preset: dict[str, str] | None = None
    manifest_format: str = "newline"
    order_snapshot: dict[str, Any] | None = None


def default_enabled_uids(mods: list[ModInfo]) -> list[str]:
    """默认启用所有可用模组；重复 ID 只启用排序在前的第一个目录。"""
    result: list[str] = []
    seen_ids: set[str] = set()
    for mod in mods:
        if not mod.selectable:
            continue
        folded = mod.mod_id.casefold()
        if folded in seen_ids:
            continue
        seen_ids.add(folded)
        result.append(mod.uid)
    return result


def analysis_core(
    mods: list[ModInfo],
    rules: RulesConfig,
    enabled_uids: list[str],
    ignored_keys: list[str] | None = None,
    *,
    mode: str = "auto",
    base_order_uids: list[str] | None = None,
    locked_uids: list[str] | None = None,
    overlap_cache: dict | None = None,
    progress: Callable[[str, float], None] | None = None,
) -> AnalysisResult:
    """排序/验证 + 冲突检查 + 服务端片段预览（纯计算 + 可能的重算）。"""
    progress = progress or (lambda _message, _fraction: None)
    ignored_list = list(ignored_keys or [])
    if mode == "manual":
        if base_order_uids is None:
            raise ValueError("手动顺序验证需要 base_order_uids")
        progress("正在验证手动顺序的硬约束…", 0.04)
        sort_result = validate_manual_order(mods, rules, enabled_uids, base_order_uids)
    else:
        progress("正在按硬约束与分层权重拓扑排序…", 0.04)
        sort_result = sort_mods(
            mods,
            rules,
            enabled_uids,
            base_order_uids=base_order_uids,
            locked_uids=locked_uids,
        )

    progress("正在检查依赖、文件覆盖与地图重叠…", 0.38)
    check_result = check_mods(
        mods,
        rules,
        enabled_uids,
        ignored_keys=ignored_list,
        order_ids=sort_result.order,
        overlap_cache=overlap_cache,
    )
    progress("正在生成服务端配置预览…", 0.78)
    config_text = ""
    # 预览与导出共用同一个阻断口径：硬约束通过，且没有未忽略的错误级诊断。
    # 先渲染纯文本，再仅在没有阻断时保留；硬约束失败不因“忽略”而解禁。
    preview_text = (
        render_server_config(mods, sort_result.order) if sort_result.ok else ""
    )
    if not server_export_blockers(sort_result, check_result, preview_text):
        config_text = preview_text
    manifest_texts: dict[str, str] = {}
    if not order_export_blockers(sort_result, check_result):
        for manifest_format in SINGLEPLAYER_MANIFEST_FORMATS:
            manifest_texts[manifest_format] = render_singleplayer_manifest(
                mods, sort_result.order, manifest_format
            )

    # SortResult.order 只含实际进入约束图的规范 ID；把重复/无效但被勾选的 UID 排到末尾，
    # 以保留用户勾选状态和完整诊断，直到用户取消多余副本。
    enabled_set = set(enabled_uids)
    order_uids: list[str] = []
    used_uids: set[str] = set()
    for mod_id in sort_result.order:
        candidates = [
            mod
            for mod in mods
            if mod.uid in enabled_set and mod.mod_id == mod_id and mod.uid not in used_uids
        ]
        if not candidates:
            continue
        # 同 ID 时优先使用与排序规范对象相同的目录。
        canonical = next((mod for mod in candidates if mod.uid not in used_uids), candidates[0])
        order_uids.append(canonical.uid)
        used_uids.add(canonical.uid)
    for uid in enabled_uids:
        if uid not in used_uids and any(mod.uid == uid for mod in mods):
            order_uids.append(uid)
            used_uids.add(uid)
    progress("分析完成", 1.0)
    return AnalysisResult(
        sort_result=sort_result,
        check_result=check_result,
        config_text=config_text,
        enabled_uids=list(enabled_uids),
        order_uids=order_uids,
        ignored_keys=ignored_list,
        mode=mode,
        manifest_texts=manifest_texts,
    )


def bootstrap_task(
    rules_path: str,
    detect: bool = True,
    log_path: str = "",
) -> dict[str, Any]:
    """读取规则并探测游戏目录。"""
    rules = load_rules(rules_path)
    detected = autodetect_game_directories(log_path=log_path) if detect else {}
    return {"rules": rules, "detected": detected}


def scan_task(
    workshop_path: str,
    local_path: str,
    target_version: str,
    rules_path: str,
    rules_override: RulesConfig | None = None,
    *,
    auto_detect_empty: bool = False,
    overlap_cache: dict | None = None,
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], ScanAnalysis]:
    """返回可交给 TaskManager 的扫描闭包（内部完成 load→scan→sort→check）。"""

    def run(progress: Callable[[str, float], None], cancel: Callable[[], bool]) -> ScanAnalysis:
        normalized_version = normalize_version_text(target_version)
        rules = rules_override or load_rules(rules_path)
        workshop = workshop_path.strip()
        local = local_path.strip()
        if auto_detect_empty and not workshop and not local:
            detected = autodetect_game_directories()
            workshop = workshop or detected.get("workshop", "")
            local = local or detected.get("local", "")
            progress("已自动探测游戏目录，准备扫描…", 0.01)
        if cancel():
            raise OperationCancelled()

        def scan_progress(message: str, fraction: float) -> None:
            progress(message, 0.03 + 0.91 * fraction)

        scan_result = scan_mods(
            workshop,
            local,
            rules,
            normalized_version,
            progress=scan_progress,
            cancel=cancel,
        )
        progress("正在构建硬约束并检查冲突…", 0.95)
        enabled = default_enabled_uids(scan_result.mods)

        def analysis_progress(message: str, fraction: float) -> None:
            progress(message, 0.95 + 0.05 * fraction)

        analysis = analysis_core(
            scan_result.mods,
            rules,
            enabled,
            mode="auto",
            overlap_cache=overlap_cache,
            progress=analysis_progress,
        )
        return ScanAnalysis(scan_result=scan_result, rules=rules, analysis=analysis)

    return run


def reanalysis_task(
    mods: list[ModInfo],
    rules: RulesConfig,
    enabled_uids: list[str],
    ignored_keys: list[str],
    *,
    mode: str = "auto",
    base_order_uids: list[str] | None = None,
    locked_uids: list[str] | None = None,
    overlap_cache: dict | None = None,
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], AnalysisResult]:
    def run(progress: Callable[[str, float], None], cancel: Callable[[], bool]) -> AnalysisResult:
        if cancel():
            raise OperationCancelled()

        def inner(message: str, fraction: float) -> None:
            progress(message, 0.02 + 0.97 * fraction)

        result = analysis_core(
            mods,
            rules,
            enabled_uids,
            ignored_keys,
            mode=mode,
            base_order_uids=base_order_uids,
            locked_uids=locked_uids,
            overlap_cache=overlap_cache,
            progress=inner,
        )
        if cancel():
            raise OperationCancelled()
        return result

    return run


def log_parse_task(
    log_path: str,
    rules: RulesConfig,
    mods: list[ModInfo],
    enabled_uids: list[str],
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], LogParseResult]:
    def run(progress: Callable[[str, float], None], cancel: Callable[[], bool]) -> LogParseResult:
        return parse_logs_from_path(
            log_path,
            rules,
            mods,
            enabled_uids,
            progress=progress,
            cancel=cancel,
        )

    return run


def export_task(
    request: ExportRequest,
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], ExportOutcome]:
    """导出前在 Worker 内重新验证当前顺序，绝不复用可能过期的可执行预览。"""

    def run(progress: Callable[[str, float], None], cancel: Callable[[], bool]) -> ExportOutcome:
        if cancel():
            raise OperationCancelled()
        protected = collect_protected_roots(
            request.workshop_path, request.local_path, request.mods
        )
        kind = request.kind
        if kind == "preset":
            if request.preset is None:
                raise ValueError("缺少预设内容")
            progress("正在保存路径预设…", 0.25)
            path = export_preset_file(request.destination, request.preset, protected)
            return ExportOutcome(kind=kind, path=path, bytes_written=Path(path).stat().st_size)
        if kind == "rules":
            progress("正在保存规则文件…", 0.25)
            path = export_rules_file(request.destination, request.rules, protected)
            return ExportOutcome(kind=kind, path=path, bytes_written=Path(path).stat().st_size)
        if kind == "order_snapshot":
            if request.order_snapshot is None:
                raise ValueError("缺少排序快照内容")
            snapshot = order_snapshot_from_dict(request.order_snapshot)
            progress("正在保存排序快照…", 0.25)
            path = export_order_snapshot_file(request.destination, snapshot, protected)
            return ExportOutcome(
                kind=kind, path=path, bytes_written=Path(path).stat().st_size
            )

        progress("正在复核硬约束并重新生成导出数据…", 0.12)
        checked = analysis_core(
            request.mods,
            request.rules,
            request.enabled_uids,
            request.ignored_keys,
            mode="manual",
            base_order_uids=request.order_uids,
            progress=lambda _m, f: progress("正在复核硬约束并重新生成导出数据…", 0.12 + 0.45 * f),
        )
        if cancel():
            raise OperationCancelled()
        if kind == "server":
            blockers = server_export_blockers(
                checked.sort_result, checked.check_result, checked.config_text
            )
            if blockers:
                raise ExportBlockedError(
                    "服务端配置导出已锁定：" + "；".join(blockers[:4])
                )
            progress("正在写入服务端配置片段…", 0.78)
            path_text = export_server_config(
                request.destination, checked.config_text, protected
            )
            return ExportOutcome(
                kind=kind,
                path=path_text,
                bytes_written=len(checked.config_text.encode("utf-8")),
            )
        if kind == "manifest":
            blockers = order_export_blockers(
                checked.sort_result, checked.check_result
            )
            if blockers:
                raise ExportBlockedError(
                    "单机清单导出已锁定：" + "；".join(blockers[:4])
                )
            manifest_format = request.manifest_format
            if manifest_format not in SINGLEPLAYER_MANIFEST_FORMATS:
                raise ValueError(f"未知的单机清单格式：{manifest_format}")
            manifest_text = checked.manifest_texts.get(manifest_format)
            if manifest_text is None:
                manifest_text = render_singleplayer_manifest(
                    request.mods, checked.sort_result.order, manifest_format
                )
            progress("正在写入单机纯 ID 清单…", 0.78)
            path_text = export_singleplayer_manifest(
                request.destination, manifest_text, protected
            )
            return ExportOutcome(
                kind=kind,
                path=path_text,
                bytes_written=Path(path_text).stat().st_size,
            )
        if kind == "default_backup":
            blockers = order_export_blockers(
                checked.sort_result, checked.check_result
            )
            if blockers:
                raise ExportBlockedError(
                    "default.txt 备份导出已锁定：" + "；".join(blockers[:4])
                )
            progress("正在生成 default.txt 备份副本…", 0.78)
            backup_text = render_default_backup(
                request.mods, checked.sort_result.order
            )
            path_text = export_default_backup(
                request.destination, backup_text, protected
            )
            return ExportOutcome(
                kind=kind,
                path=path_text,
                bytes_written=Path(path_text).stat().st_size,
            )
        if kind not in {"markdown", "json"}:
            raise ValueError(f"未知导出类型：{kind}")

        progress("正在组装诊断报告…", 0.72)
        report_data = build_report_data(
            mods=request.mods,
            rules=request.rules,
            target_version=normalize_version_text(request.target_version),
            workshop_path=request.workshop_path,
            local_path=request.local_path,
            enabled_uids=request.enabled_uids,
            sort_result=checked.sort_result,
            check_result=checked.check_result,
            ignored_keys=request.ignored_keys,
            log_result=request.log_result,
            config_text=checked.config_text,
        )
        progress("正在写入报告文件…", 0.86)
        if kind == "markdown":
            path_text = export_markdown_report(request.destination, report_data, protected)
            size = Path(path_text).stat().st_size
        else:
            path_text = export_json_report(request.destination, report_data, protected)
            size = Path(path_text).stat().st_size
        return ExportOutcome(kind=kind, path=path_text, bytes_written=size)

    return run


def diff_task(
    reference_path: str,
    current_mod_ids: list[str],
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], Any]:
    """后台只读解析参考清单并与当前有序启用清单对比（不写任何文件）。"""

    def run(
        progress: Callable[[str, float], None], cancel: Callable[[], bool]
    ) -> Any:
        if cancel():
            raise OperationCancelled()
        progress("正在只读解析参考清单…", 0.15)
        snapshot = load_reference_file(reference_path)
        if cancel():
            raise OperationCancelled()
        progress("正在对比当前启用清单…", 0.7)
        diff = diff_against_reference(current_mod_ids, snapshot)
        progress("参考清单对比完成", 1.0)
        return diff

    return run


def load_order_snapshot_task(
    path: str,
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], OrderSnapshot]:
    """后台只读载入排序快照。"""

    def run(
        progress: Callable[[str, float], None], cancel: Callable[[], bool]
    ) -> OrderSnapshot:
        if cancel():
            raise OperationCancelled()
        progress("正在读取排序快照…", 0.25)
        snapshot = load_order_snapshot_file(path)
        if cancel():
            raise OperationCancelled()
        progress("排序快照读取完成", 1.0)
        return snapshot

    return run


def load_auto_state_task(
    path: str,
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], OrderSnapshot | None]:
    """后台只读读取自动状态文件；不存在返回 None（不是错误）。"""

    def run(
        progress: Callable[[str, float], None], cancel: Callable[[], bool]
    ) -> OrderSnapshot | None:
        if cancel():
            raise OperationCancelled()
        state_path = Path(path).expanduser()
        if not state_path.is_file():
            return None
        progress("正在读取上次状态并增量合并…", 0.25)
        snapshot = load_order_snapshot_file(state_path)
        if cancel():
            raise OperationCancelled()
        progress("上次状态读取完成", 1.0)
        return snapshot

    return run


def save_auto_state_task(
    path: str,
    snapshot: dict[str, Any],
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], OrderSnapshot]:
    """后台自动保存当前状态到程序自有的 last_state.json（不经用户对话框）。"""

    def run(
        progress: Callable[[str, float], None], cancel: Callable[[], bool]
    ) -> OrderSnapshot:
        if cancel():
            raise OperationCancelled()
        state_snapshot = order_snapshot_from_dict(snapshot)
        progress("正在自动保存状态…", 0.35)
        export_order_snapshot_file(path, state_snapshot)
        progress("状态已自动保存", 1.0)
        return state_snapshot

    return run


def load_preset_task(
    path: str,
) -> Callable[[Callable[[str, float], None], Callable[[], bool]], dict[str, str]]:
    def run(_progress: Callable[[str, float], None], _cancel: Callable[[], bool]) -> dict[str, str]:
        return load_preset_file(path)

    return run


# --------------------------------------------------------------------------- Qt Worker 管道


class WorkerSignals(QObject):
    started = Signal(str, str)
    progress = Signal(str, str, int, str)
    finished = Signal(str, str, object)
    failed = Signal(str, str, str, str)
    cancelled = Signal(str, str)


class FunctionWorker(QRunnable):
    """在线程池里运行任意闭包，并通过 Signals 回传。异常不会杀死线程池。"""

    def __init__(self, job_id: str, kind: str, function: WorkerFunction):
        super().__init__()
        self.job_id = job_id
        self.kind = kind
        self.function = function
        self.signals = WorkerSignals()
        self._cancel_event = threading.Event()
        self._last_progress_percent = -1
        self._last_progress_time = 0.0
        self.setAutoDelete(True)

    def cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def _report(self, message: str, fraction: float) -> None:
        percent = int(round(max(0.0, min(1.0, float(fraction))) * 100))
        now = time.monotonic()
        if percent == self._last_progress_percent and now - self._last_progress_time < 0.12:
            return
        self._last_progress_percent = percent
        self._last_progress_time = now
        self.signals.progress.emit(self.job_id, self.kind, percent, str(message))

    @Slot()
    def run(self) -> None:  # noqa: D401 - QRunnable callback
        self.signals.started.emit(self.job_id, self.kind)
        try:
            result = self.function(self._report, self._cancel_event.is_set)
        except OperationCancelled:
            self.signals.cancelled.emit(self.job_id, self.kind)
        except Exception as exc:  # 所有后台异常都转成 UI 可展示的信息
            details = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            self.signals.failed.emit(self.job_id, self.kind, type(exc).__name__, str(exc) or details)
        else:
            if self._cancel_event.is_set():
                self.signals.cancelled.emit(self.job_id, self.kind)
            else:
                self.signals.finished.emit(self.job_id, self.kind, result)


class TaskManager(QObject):
    """集中管理线程池任务，确保最终结果只在主线程通过 Signal 回到界面。"""

    started = Signal(str, str)
    progress = Signal(str, str, int, str)
    finished = Signal(str, str, object)
    failed = Signal(str, str, str, str)
    cancelled = Signal(str, str)

    def __init__(self, parent: QObject | None = None, max_threads: int = 4):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, max_threads))
        self._jobs: dict[str, FunctionWorker] = {}
        self._sequence = 0

    def submit(self, kind: str, function: WorkerFunction) -> str:
        self._sequence += 1
        job_id = f"{kind}-{self._sequence}"
        worker = FunctionWorker(job_id, kind, function)
        self._jobs[job_id] = worker
        # 明确用 QueuedConnection：即使信号从工作线程 emit，也只会在主线程事件循环执行槽。
        worker.signals.started.connect(self._relay_started, Qt_ConnectionQueued)
        worker.signals.progress.connect(self._relay_progress, Qt_ConnectionQueued)
        worker.signals.finished.connect(self._relay_finished, Qt_ConnectionQueued)
        worker.signals.failed.connect(self._relay_failed, Qt_ConnectionQueued)
        worker.signals.cancelled.connect(self._relay_cancelled, Qt_ConnectionQueued)
        self.pool.start(worker)
        return job_id

    def cancel(self, job_id: str) -> None:
        worker = self._jobs.get(job_id)
        if worker is not None:
            worker.cancel()

    def cancel_kind(self, kind: str) -> None:
        for worker in list(self._jobs.values()):
            if worker.kind == kind:
                worker.cancel()

    def active_count(self) -> int:
        return len(self._jobs)

    def kind_of(self, job_id: str) -> str:
        worker = self._jobs.get(job_id)
        return worker.kind if worker is not None else ""

    def shutdown(self, timeout_ms: int = 2500) -> None:
        for worker in list(self._jobs.values()):
            worker.cancel()
        self.pool.clear()
        self.pool.waitForDone(timeout_ms)
        self._jobs.clear()

    @Slot(str, str)
    def _relay_started(self, job_id: str, kind: str) -> None:
        self.started.emit(job_id, kind)

    @Slot(str, str, int, str)
    def _relay_progress(self, job_id: str, kind: str, percent: int, message: str) -> None:
        self.progress.emit(job_id, kind, percent, message)

    @Slot(str, str, object)
    def _relay_finished(self, job_id: str, kind: str, result: object) -> None:
        self._jobs.pop(job_id, None)
        self.finished.emit(job_id, kind, result)

    @Slot(str, str, str, str)
    def _relay_failed(self, job_id: str, kind: str, error_type: str, message: str) -> None:
        self._jobs.pop(job_id, None)
        self.failed.emit(job_id, kind, error_type, message)

    @Slot(str, str)
    def _relay_cancelled(self, job_id: str, kind: str) -> None:
        self._jobs.pop(job_id, None)
        self.cancelled.emit(job_id, kind)


# PySide6 的 Connection 枚举可被 Signal.connect 直接接受；单独取别名便于阅读。
from PySide6.QtCore import Qt as _Qt  # noqa: E402  (放在类定义后避免顶部行过长)

Qt_ConnectionQueued = _Qt.ConnectionType.QueuedConnection
