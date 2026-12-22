# 架构与线程边界

## 线程模型

```text
主线程（Qt 事件循环）
  MainWindow / widgets / QAbstractTableModel / 剪贴板 / 绘制
        │  TaskManager.submit(kind, callable)
        ▼
QThreadPool (max 4)
  FunctionWorker(QRunnable).run()
    ├─ scan_task: 读取规则 → 扫描目录 → 解 mod.info → 哈希 → 排序 → 冲突检查 → 片段预览
    ├─ reanalysis_task: 拓扑排序 / 手动顺序验证 → 检查 → 重新预览
    ├─ log_parse_task: 发现日志 → 解码 → 正则/堆栈 → MOD 反查
    ├─ export_task: 重检当前顺序与错误 → 构建报告 → 原子写文件
    ├─ bootstrap / detect / preset_load
    └─ WorkerSignals.progress / finished / failed / cancelled
        │ 显式 QueuedConnection 到 TaskManager 的槽
        ▼
主线程槽：只更新状态、模型、面板与 Signal
```

- `FunctionWorker` 是 `QRunnable`，持有 `threading.Event` 取消令牌；核心循环在扫描文件、哈希分块、分析前后检查取消。被新任务取代的旧任务结果因 `job_id` 不匹配被主线程丢弃。
- `TaskManager` 的 Qt 信号只从主线程发出。进度信号按百分比/时间节流；异常转为 `failed(job_id, kind, error_type, message)`，取消转为 `cancelled`，不会杀死线程池。
- `core/` 不导入 Qt。它可被独立单元测试，仅通过调用方提供的 `progress(message, fraction)` 与 `cancel()` 协作。
- 写盘（包括规则与预设）只发生在 `export_task` 的后台线程；`_confirm` 文件对话框、剪贴板复制与 UI 状态属于主线程。

## 数据流

1. `bootstrap_task` 读规则、探测路径；`MainWindow` 填路径栏与日志位置。`main.default_rules_path()` 在冻结版先找 exe 同级 `rules.json`，缺失才用 `resource_root()`（`_MEIPASS`，onedir 即 `_internal`）内置规则；显式 `--rules` 优先。
2. `scan_task` 将 `ScanResult`、`RulesConfig`、首轮 `AnalysisResult` 一起回传。
3. `MainWindow._commit_analysis` 原子地更新：`ModTableModel`（带层元数据）、冲突视图、导出抽屉预览、Tab 计数、底部状态、当前选中行详情，并记录“已提交状态”以便 Worker 失败时回滚。
4. 后续用户操作产生 `reanalysis_task`（自动排序 / 手动顺序验证）并在 `analysis` 完成槽提交。锁定只改内存与界面的锁定标记，下次自动排序作为输入。
5. 导出 Worker 独立重算 `validate_manual_order` + `check_mods`，不信任界面缓存，然后才写文件。界面总览/抽屉/底部统计、`analysis_core`、报告构建与导出 Worker 都调用 `core.exporter.server_export_blockers(sort_result, check_result, config_text)`：唯一阻断条件是 `SortResult.ok=false` 或未忽略 ERROR（`CheckResult.error_count`）或未生成片段；忽略只降低 active 计数，不改变硬约束结论。
6. 表格自绘委托 `ModTableDelegate.editorEvent()` 固定返回 `False`，勾选/锁定只由 `MainWindow._on_table_clicked` 触发一次；键盘切换由 `ModTableView.keyPressEvent` 提前处理。锁定点击不启动分析，只有随后的“智能排序”读取锁定下标。

## 只读边界

`ensure_safe_destination` 拒绝：

- 路径落在 `protected_roots`（工坊/本地根、每个 MOD 根和内容层）内部；
- 后缀 `.ini`（工具只导出两行片段到 `.txt`，从不写完整服务端 INI）；
- 文件名 `console.txt` / `coop-console.txt`。

`write_text_atomic` 先写同目录 `.<name>.*.tmp`，`flush + fsync` 后 `os.replace`；失败清理临时文件。目标父目录在显式保存后由导出层创建。

## 测试策略

- `tests/test_core.py`：规则、扫描、排序、锁定、检查、B42、日志、报告和导出约束，使用 `tempfile` 生成隔离数据。
- `tests/test_gui.py`：使用 `QT_QPA_PLATFORM=offscreen`；验证线程身份、模型勾选/锁定/MIME 拖放、主窗口完整扫描流程、硬约束停用后的回滚、拖拽后的手动验证与锁定排序、真实卡片按钮忽略链路、日志复制/定位、显式导出落盘、规则对话框校验。
- `tests/test_main_entry.py`：冻结规则同级优先/回退、Qt 参数清理、字体候选选择。
- `tests/run_regression_checks.py` + `tests/test_regression_checks.py`：四项重点 Mock 回归；结果写入 `docs/regression_results.json`。
- `tests/test_core.py` / `tests/test_gui.py` 新增锁定失败提示、忽略统计与统一导出阻断、重复 `mod_id` 排名不确定、真实鼠标勾选单触发与锁定提示文案回归。
- 原生 Windows 截图为人工抓图（非自动化测试依赖）；离屏平台只用于行为测试，不用于视觉验收。
