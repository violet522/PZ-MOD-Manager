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
    ├─ export_task: 重检当前顺序与错误 → 单机纯 ID 清单 / default.txt 备份 / 状态快照 / 报告 → 原子写文件
    ├─ diff_task: 只读解析参考清单（JSON/TXT/INI） → 对比当前排序后的启用清单
    ├─ load_order_snapshot_task / state_autoload: 只读读取 pz-mod-state/1 或 legacy 快照
    ├─ state_autosave / state_exit_save: 合并写入程序自身状态（last_state.json）
    ├─ bootstrap / detect / preset_load（bootstrap/detect 做只读版本探测与多盘符 Steam 工坊探测）
    └─ WorkerSignals.progress / finished / failed / cancelled
        │ 显式 QueuedConnection 到 TaskManager 的槽
        ▼
主线程槽：只更新状态、模型、面板与 Signal
```

- `FunctionWorker` 是 `QRunnable`，持有 `threading.Event` 取消令牌；核心循环在扫描文件、哈希分块、分析前后检查取消。被新任务取代的旧任务结果因 `job_id` 不匹配被主线程丢弃。
- `TaskManager` 的 Qt 信号只从主线程发出。进度信号按百分比/时间节流；异常转为 `failed(job_id, kind, error_type, message)`，取消转为 `cancelled`，不会杀死线程池。
- `core/` 不导入 Qt。它可被独立单元测试，仅通过调用方提供的 `progress(message, fraction)` 与 `cancel()` 协作。
- 写盘（包括规则、路径预设、单机纯 ID 清单、`default.txt` 备份、手动状态快照与自动 `last_state.json`）只发生在后台 Worker；`diff_task`、`load_order_snapshot_task` 与 `state_autoload` 只读参考/快照文件，不写盘。正常退出时先取消其他任务并把最终快照交给后台 `state_exit_save`，主线程只做短暂等待，不在主线程直接做文件 I/O。文件选择对话框、剪贴板复制、Diff 结果弹窗与 UI 状态属于主线程。

## 数据流

1. `bootstrap_task` 读规则、探测路径与游戏版本（`autodetect_game_version()`）；`MainWindow` 填路径栏、日志位置与目标版本（有 CLI `--version` 时固定 CLI 值；否则采用识别版本或默认值并给出“未自动识别版本”提示）。工坊 108600 由 `detect_steam_workshop()` 只读探测：注册表 SteamPath/InstallPath → 常见默认根 → home 根 → 各根 `steamapps/libraryfolders.vdf`（新旧格式，apps 含 108600 优先）→ 库下 `steamapps/workshop/content/108600` 非空校验（跳过空残留）；若库候选无有效命中，则通过 `GetLogicalDrives()`（失败回退 `Path.exists()`）枚举已挂载 C–Z 盘符，仅检查 6 类顶层常见目录模板 + 可选盘符根 `steamapps/...`（不递归）；候选按规范化路径去重，所有非空候选按直接子目录数量最多优先（并列比较文件数、apps-108600、发现顺序），`matches` 列出全部命中，`candidates` 记录逐项统计与异常。返回并记录 `source`（盘符命中为 `drive_fallback`）/ `source_detail` / `steam_root` / `vdf_path` / 候选检查记录。`main.default_rules_path()` 在冻结版先找 exe 同级 `rules.json`，缺失才用 `resource_root()`（`_MEIPASS`，onedir 即 `_internal`）内置规则；显式 `--rules` 优先。
2. `scan_task` 将 `ScanResult`、`RulesConfig`、首轮 `AnalysisResult` 一起回传。
3. `MainWindow._commit_analysis` 原子地更新：`ModTableModel`（带层元数据）、冲突视图、导出抽屉预览、Tab 计数、底部状态、当前选中行详情，并记录“已提交状态”以便 Worker 失败时回滚。
4. 后续用户操作产生 `reanalysis_task`（自动排序 / 手动顺序验证）并在 `analysis` 完成槽提交。锁定只改内存与界面的锁定标记，下次自动排序作为输入。`ModTableModel` 分别维护 `_enabled_order` 与 `_disabled_order`：用户主动禁用/重新启用分别追加到禁用区/启用区末尾；快照恢复时 `MainWindow` 把 `plan.disabled_uids`（旧禁用顺序 + 新 MOD 追加）经 `_pending_disabled_uids` 传给 `apply_analysis(disabled_uids=...)`，保证老禁用 MOD 相对顺序严格恢复且新 MOD 位于禁用区底部。**拖拽**时 `_on_order_changed` 只更新模型行序预览并重启 150ms 单次 `QTimer`；停止拖动后 `_on_order_debounce_timeout` 才提交一次 `reanalysis_task(mode="manual")`。其它分析入口/新扫描/关闭会取消待触发定时器。`check_mods(..., overlap_cache=...)` 按启用 UID 列表缓存 `_build_overlap_indexes()` 的文件/地图原始分组（key 含当前扫描清单与规则对象）；调序只重算 ranks/胜者/文案，不重新遍历 `mod.files`。`MainWindow._overlap_cache` 在重新扫描或应用内存规则时重置，容量上限 32；`scan_task`/`reanalysis_task`/`analysis_core` 透传。
5. 导出 Worker 独立重算 `validate_manual_order` + `check_mods`，不信任界面缓存，然后才写文件。界面总览/抽屉/底部统计、`analysis_core`、报告构建与导出 Worker 都调用 `core.exporter.server_export_blockers(sort_result, check_result, config_text)`；它由 `order_export_blockers()`（`SortResult.ok=false` 或未忽略 ERROR）加“是否已生成片段”组成。单机纯 ID 清单、`default.txt` 备份与 Diff 入口直接使用 `order_export_blockers()`；忽略只降低 active 计数，不改变硬约束结论。
6. **单机纯 ID 清单**：`analysis_core` 在 `order_export_blockers()` 为空时用 `render_singleplayer_manifest()` 为 `newline` / `semicolon` / `comma` 生成预览；`MainWindow._refresh_export_drawer` 把预览与锁定原因传给 `ExportDrawer`，复制仅写剪贴板，保存通过 `ExportRequest.manifest_format` 进入 `export_task(kind="manifest")`。Worker 重新验证顺序与诊断后调用 `export_singleplayer_manifest()`（只写 `.txt`、共用 `ensure_safe_destination` 与原子写）；一旦阻断则抛 `ExportBlockedError`，不产生文件。
7. **参考清单 / 存档 Diff**：`MainWindow._on_compare_reference_requested` 先检查 `order_export_blockers()`，再让用户选择参考文件；`diff_task` 用 `load_reference_file()` 在后台只读解析，`diff_against_reference()` 按双方共有 MOD 的相对位次识别顺序变化，产出 `ModListDiff`。完成槽只打开 `DiffDialog` 并由其“复制 Markdown 摘要”写剪贴板；参考文件不经过任何写路径，也不进入 `protected_roots` 逻辑。
8. **`default.txt` 备份副本**：`MainWindow._request_export("default_backup")` 在弹出另存为前先核对 `order_export_blockers()`；`export_task(kind="default_backup")` 重算并验证后调用 `render_default_backup()`（标准 `VERSION = 1,` / `mods { mod = … }` / `maps { map = … }`；mods 严格按顺序，maps 从启用 MOD 的 `media/maps/<文件夹>` 按加载顺序去重）和 `export_default_backup()`。后者在任何写盘前先经 `is_game_default_txt_path()` 拒绝任何以 `Zomboid/mods/default.txt` 结尾的目标，再走 `ensure_safe_destination()` 与原子写；界面只通过“另存为”取得目标，不提供默认游戏路径。
9. **统一状态快照**：`MainWindow._on_save_order_requested` 从当前界面读取启用顺序、禁用项、锁定项、忽略项与目标版本，经 `build_order_snapshot()` 生成 `pz-mod-state/1`（`enabled_mod_ids` / `disabled_mod_ids` / `locked_mod_ids` / `ignored_keys` / `target_version`），通过 `export_task(kind="order_snapshot")` 后台原子写入用户显式选择的 JSON。`apply_order_snapshot()` 做增量合并：按 `mod_id` 大小写不敏感且按出现次数依次占用当前可启用模组；快照启用/禁用项恢复并保持启用顺序；当前未被快照占用的 MOD 记入 `new_mod_ids`（默认未启用、进入 `disabled_uids`，不改变既有顺序）；快照任一列表有但当前没有的 ID 记入 `removed_mod_ids` 跳过；锁定只匹配启用项。旧 `pz-mod-order/1` 可读（无 disabled 列表，其余当前 MOD 视为新 MOD）。`_apply_snapshot_to_current_scan()` 写入运行时状态并调用 `_start_analysis(mode="manual", base_order_uids=..., locked_uids=...)` 后台重校验；`_snapshot_notice()` 产生“检测到 N 个新 MOD，已保留原有排序与启用状态 / 已跳过 N 个已移除或不可用的 MOD”等提示。
10. **自动持久化与恢复**：`MainWindow` 默认 `auto_state=True`，`default_state_path()` 在冻结版指向 exe 同级、源码指向项目根，文件名 `last_state.json`。`_schedule_auto_state_save()` 在启用/禁用、锁定、忽略及分析完成（含拖拽防抖后的 manual 分析）时捕获最新快照，经单飞 `state_autosave` Worker 原子写入并合并待写项（只落最新状态）；关闭时 `_save_state_on_exit()` 取消当前任务、等待并在后台 `state_exit_save` 写最终快照（覆盖尚未触发防抖的当前行序）。扫描完成且存在 MOD 时 `_begin_auto_state_load()` 先等待在途 autosave 再启动 `state_autoload`；有状态则按第 9 条增量合并，无状态则建立基线自动保存，读取失败只在状态栏温和提示并保留默认顺序。`--no-auto-state` 关闭、`--state-file PATH` 改路径。
11. **自动版本探测**：`autodetect_game_version()` 只读显式日志、用户 `Zomboid/version.txt`、用户 console/coop 日志头部（≤128 KB）、Steam 安装目录标记与 `appmanifest_108600.acf`（`installdir` 辅助定位、显式版本字段备用、忽略 `buildid`）；每个候选经 `normalize_version_text()` 校验并只接受 40–42 主版本。`autodetect_game_directories()` 附加版本字段；`bootstrap_task` 与“自动探测”后台任务均调用它，主线程只负责填入版本框与提示文字，不弹窗。
12. 表格自绘委托 `ModTableDelegate.editorEvent()` 固定返回 `False`，勾选/锁定只由 `MainWindow._on_table_clicked` 触发一次；键盘切换由 `ModTableView.keyPressEvent` 提前处理。锁定点击不启动分析，只有随后的“智能排序”读取锁定下标。`ModTableView` 通过 `setUniformRowHeights(True)` 兼容接口 + 固定 64px 垂直 section 实现等行高（Qt `QTableView` 无原生该属性）；委托绘制复用模块级 `QColor` 常量、按字体 key 缓存 `QFont`/`QFontMetrics`、预构建对勾 `QPainterPath`（平移绘制），减少每帧分配。
13. **状态栏/Tab 刷新策略**：`_set_status` 总是更新文字/tooltip，但只在 `tone` 变化时设置属性并 `unpolish`/`polish` 状态点。`ConflictView`/`LogView` 用内容签名维护 `data_version`：`set_result` 对相同数据直接返回（不重建 ConflictCard / Log tree / 分类下拉），数据变化才递增版本并重建；`MainWindow._on_tab_changed` 切到冲突/日志 Tab 时按当前 `_analysis.check_result` / `_log_result` 调用 `set_result`，由版本签名跳过未变化的数据。
14. **探测来源可观测性**：`MainWindow` 记录 `_workshop_source` / `_workshop_detail` / `_detected_workshop_path`；启动初始化、自动探测及扫描完成后的状态栏均包含“工坊来源：…”，tooltip 保留完整来源详情（注册表根/VDF 路径/盘符候选）。工坊路径被手动修改后标记为“手动指定”。

## 约束语义（硬前置 vs 条件顺序）

- `core/constraints.py` 的 `resolve_conditional_order_constraints()` 统一解析所有顺序类规则，返回 `edges`（可加入拓扑图的边）与 `skipped`（仅 INFO 的跳过项）。
- **硬约束**：`require`（缺失/已安装但未启用 → ERROR）、`incompatible`（双方启用）、`manual_overrides.force_layer`（目标未启用/层未定义）、启用边形成的环/自环、重复 ID 等。`SortResult.ok` 与 `CheckResult.error_count` 保持现有导出阻断口径。
- **条件/可选顺序约束**：`loadModAfter` / `loadModBefore`（mod.info 旧字段）、`manual_overrides.force_after` / `force_before`（rules.json 旧字段）、`optional_after` / `optional_before` / `after_if_present` / `before_if_present` / `optional_constraints` / `optional`（rules.json 新字段）。仅当声明方与目标都在当前启用集合（casefold 匹配）时，才把边加入 `sorter._prepare` 的拓扑图；任一方未安装或未启用则跳过，不进入 `ctx.problems`，只写入 `SortResult.skipped_optional_rules`，并由 `check_mods` 生成 `SKIPPED_OPTIONAL_RULE` / INFO 诊断（`CheckResult.skipped_optional_rules`）。
- 已激活的条件顺序边仍参与 Kahn 拓扑与 `validate_manual_order`（双方启用时严格按规则先后，违反 → `SortResult.ok=false` → 导出锁定；双方均启用形成环 → 阻断）；任一方未启用的边不建图，不会产生假环或误阻断。
- `build_report_data()` 的 `rules.precedence` / `constraint_semantics`、`rules.skipped_optional_rules` 与 `summary.skipped_optional_rules` 记录语义与跳过数量；Markdown 报告列出跳过项。UI 状态栏/悬停提示显示“已跳过 N 条未安装/未启用可选 MOD 的约束”，不弹窗；详细逐条原因以 INFO 显示在冲突诊断页。

## 只读边界

`ensure_safe_destination` 拒绝：

- 路径落在 `protected_roots`（工坊/本地根、每个 MOD 根和内容层）内部；
- 后缀 `.ini`（工具只导出两行片段到 `.txt`，从不写完整服务端 INI）；
- 文件名 `console.txt` / `coop-console.txt`。
- `default.txt` 备份目标若以 `Zomboid/mods/default.txt` 结尾（任意盘符/用户目录），`export_default_backup()` 在写盘前直接拒绝，因此不会覆盖 `%userprofile%\Zomboid\mods\default.txt`；游戏目录外的备份目录可正常命名为 `default.txt`。
- 参考清单 / 存档对比只调用 `Path.read_bytes()` 一次，不写回、不修复文件、不改 mtime；`.ini` 只是只读参考，导出仍默认写 `.txt`（纯 ID 清单/服务端片段）。
- 状态快照读取同样只读；手动保存走显式“另存为”、`ensure_safe_destination()` 与原子写，不写路径预设/游戏文件。自动 `last_state.json` 只写入程序自身目录（或 `--state-file` 指定处），不在游戏 `Zomboid`/MOD/存档内；`--no-auto-state` 可完全关闭。版本探测只读版本标记/日志头部/manifest，不写任何文件。
- 多盘符工坊探测只读注册表值、`libraryfolders.vdf`（UTF-8 errors=ignore）、Steam 根/库/候选目录（`is_dir`/`iterdir`/文件读取）及 `GetLogicalDrives()`；不写注册表、VDF、Steam 或游戏目录。盘符兜底仅检查 C–Z 已挂载盘符顶层 6 类常见路径 + 可选盘符根（不递归）；未挂载/无权限/光驱未就绪等异常静默跳过，候选按规范化路径去重，空目录不计有效，非空候选按子目录数择优。

`write_text_atomic` 先写同目录 `.<name>.*.tmp`，`flush + fsync` 后 `os.replace`；失败清理临时文件。目标父目录在显式保存后由导出层创建。

## 测试策略

- `tests/test_core.py`：规则、扫描、排序、锁定、检查、B42、日志、报告和导出约束，使用 `tempfile` 生成隔离数据；`OptionalConstraintSemanticsTests` 覆盖：可选顺序目标未安装/未启用/声明方未启用时排序通过且仅 INFO；双方启用时严格排序（含与分层相反）且手动违反仍阻断；rules.json `optional_after` / `optional_before` 大小写不敏感；硬 `require` 缺失仍 ERROR 并阻断清单/default/片段导出；双方启用的可选环阻断、任一方未启用的可选环跳过；`test_optional_ordering_rules_aliases_and_roundtrip` 覆盖 after_if_present/optional_constraints/optional 等解析与往返；`test_overlap_index_cache_reused_across_reorder_and_recomputed_on_enabled_change` 验证按启用列表缓存文件/地图分组、调序仅重算胜者、缓存结果与无缓存完全一致、启用集变化重建索引。
- `tests/test_manifest_diff.py`：单机清单三格式顺序严格等于 `SortResult.order`、Worker 文件写出与路径保护、循环/缺前置/阻断 ERROR 的锁定、忽略 ERROR 后放行、JSON 报告/TXT/INI/JSON 列表解析、新增/移除/相对顺序变化、Diff 只读与 Markdown 摘要；`DefaultBackupExportTests` 验证 `default.txt` 标准结构/顺序/maps 来源与去重、Worker 导出/阻断、忽略 ERROR 放行与 `Zomboid/mods/default.txt` 目标保护。
- `tests/test_order_snapshot.py`：`pz-mod-state/1` schema/字段校验/JSON 往返、legacy `pz-mod-order/1` 兼容、增量合并（新 MOD 默认未启用且保持旧顺序、已移除跳过、显式禁用恢复、新 MOD 进入 disabled）、大小写不敏感映射、重复 ID 按出现次数映射、锁定/忽略恢复、目标版本差异警告、`default_state_path()`、`state_autosave`/`state_autoload` 任务、Worker 保存/载入与只读路径保护。
- `tests/test_version_detection.py`：console/coop 头部（含 `Logs/coop-console.txt`）、显式日志优先级、用户 `version.txt`、安装目录 `version.txt`/JSON 标记、appmanifest 的 `installdir` 辅助与 `buildid` 忽略、副盘 VDF 库的 appmanifest 显式 version 字段、无关/非法版本跳过、畸形文件不抛错、只读不改参考/日志文件、目录探测附带版本字段。
- `tests/test_steam_detection.py`（15 项）：新旧 `libraryfolders.vdf`（含 `D:\SteamLibrary` 双反斜杠）解析、C 盘 Steam 根 + 副盘库、apps 缺 108600 仍检查、VDF 缺失/损坏时盘符兜底、空 C 残留 vs 非空 D 目录、旧版数字键、注册表/默认/home 优先级与异常容忍、`not-found`、`autodetect_game_directories()` 来源字段、模拟 `winreg` 键读取；v1.6.0 新增全部 7 类盘符模板（含可选盘符根）、多非空库/盘符候选按子目录数量择优与 `matches` 全命中记录、库/盘符候选去重、`PermissionError`/`OSError` 候选静默跳过、`GetLogicalDrives()` 枚举与回退、未挂载/无权限盘符跳过；假盘符根用注入，不写真实盘符。
- `tests/test_gui.py`：使用 `QT_QPA_PLATFORM=offscreen`；验证线程身份、模型勾选/锁定/MIME 拖放、禁用区相对顺序与新禁用追加底部、主窗口完整扫描流程、硬约束停用后的回滚、拖拽后的手动验证与锁定排序、真实卡片按钮忽略链路、日志复制/定位、显式导出落盘、规则对话框校验；`ManifestAndDiffUiTests` 验证单机清单预览/复制/保存与锁定恢复、真实按钮触发、`default.txt` 仅一次另存为与游戏路径拒绝、INI 后台对比、Diff 弹窗 Markdown 复制、参考文件只读与无效排序拦截；`OrderSnapshotAndVersionUiTests` 验证“保存状态→重新扫描→载入状态”手动流程（启用/禁用、启用与禁用区顺序、锁定、忽略恢复；缺失 MOD 跳过提示）、CLI `--version` 优先、启动自动版本读取、自动探测更新版本与失败静默提示、探测来源跨启动/扫描保留，以及自动持久化端到端流程（初次扫描基线 → 停用/拖拽/锁定/忽略自动保存 → 新增名称靠前但默认未启用的 MOD 重新扫描自动合并并追加禁用区底部 → 删除已禁用 MOD 跳过提示 → 正常退出后新窗口扫描自动恢复禁用区顺序）。`test_missing_optional_order_target_keeps_export_available_and_shows_gentle_hint` 验证缺失可选顺序目标时导出仍可用、状态栏/智能排序完成提示显示跳过数量且无错误弹窗；`test_hard_dependency_toggle...` 验证真正硬前置被停用时仍 ERROR 并锁定导出，可选跳过仅为 INFO。`UiPerformanceAndObservabilityTests` 验证 tone 去重、ConflictView/LogView 数据版本与切 Tab 跳过、等行高/字体缓存、两次快速拖动防抖为一次分析且复用重叠索引缓存。
- `tests/test_main_entry.py`：冻结规则同级优先/回退、Qt 参数清理、字体候选选择。
- `tests/run_regression_checks.py` + `tests/test_regression_checks.py`：四项重点 Mock 回归；结果写入 `docs/regression_results.json`。
- 当前全量 **131 项**用例（v1.0.0 原有 63 项 + v1.1.0 新增 13 项 + v1.2.0 新增 6 项 + v1.3.0 新增 15 项 + v1.4.0 扩展 4 项 + v1.5.0 新增 9 项 + v1.6.0 新增 6 项 + v1.6.1 新增 3 项 + v1.7.0 新增 6 项 + v1.8.0 新增 6 项）；`tests/test_core.py` / `tests/test_gui.py` 还包含锁定失败提示、忽略统计与统一导出阻断、重复 `mod_id` 排名不确定、真实鼠标勾选单触发与锁定提示文案回归。
- 原生 Windows 截图为人工抓图（非自动化测试依赖）；离屏平台只用于行为测试，不用于视觉验收。
