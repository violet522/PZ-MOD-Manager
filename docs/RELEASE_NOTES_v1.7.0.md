# PZ Mod Manager v1.7.0

发布日期：2026-12-24

本版本为 **批次 2：UI 流畅度与探测可观测性**：为拖拽调序加入 150ms 防抖与按启用集缓存的文件覆盖/地图重叠索引，减少状态栏样式重算、Tab 重建与表格绘制分配，并让多盘符探测来源在启动、自动探测与扫描完成后持续可见。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.7.0/PZModManager-windows-x64.zip) | 约 42.4 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.7.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.7.0/SHA256SUMS.txt) | SHA-256 校验值 |

ZIP 共 162 个文件（与 v1.6.x 相同）；不含 `last_state.json`、`debug.log`、测试、示例、截图、文档或 spec。

## 修改文件与核心改动

| 文件 | 修改 |
| --- | --- |
| `ui/main_window.py` | 新增 150ms 单次拖拽防抖 `QTimer`、`_pending_order_uids`、`_on_order_debounce_timeout`、`_cancel_order_debounce`；`_on_order_changed` 仅更新预览并重启定时器，停止后只提交一次 manual 重分析；其它分析入口/新扫描/关闭取消待触发防抖。新增 `_overlap_cache`（重新扫描、应用内存规则时重置；`scan_task`/`reanalysis_task` 透传）。`_set_status` 增加 tone 去重与 `_status_tone_polish_count` 诊断计数。`_on_tab_changed` 切 Tab 时按数据版本同步 ConflictView/LogView。记录 `_workshop_source`/`_workshop_detail`/`_detected_workshop_path`，在启动、自动探测及扫描完成后的状态/tooltip 保留来源。 |
| `core/checker.py` | 拆分 `_build_overlap_indexes(valid_enabled, rules)`，一次整理 `file_groups` / `map_folders` / `lot_headers`；`check_mods(..., *, overlap_cache=None)` 按 `(id(mods), id(rules), tuple(enabled 顺序))` 缓存原始分组，调序只重算 ranks、胜者、严重级别与文案；缓存结果与无缓存完全一致；容量上限 32。 |
| `ui/workers.py` | `analysis_core` / `scan_task` / `reanalysis_task` 增加并透传 `overlap_cache`，首次扫描即可填充默认启用集的缓存。 |
| `ui/widgets/mod_table.py` | `ModTableView` 开启 `setUniformRowHeights(True)` 兼容接口（Qt `QTableView` 无原生属性；用固定 64px 垂直 section 实现并可用 `uniformRowHeights()` 查询）；新增 `_ROW_HEIGHT`。委托绘制复用模块级 `QColor` 常量、按字体 key 缓存 `QFont`/`QFontMetrics`、预构建勾选 `QPainterPath` 并用平移绘制、移除无效分支。 |
| `ui/widgets/conflict_view.py` | 新增 `data_version`、内容签名、`_result_signature()`；`set_result` 相同数据直接返回，跳过卡片重建；数据变化才递增版本与重建。 |
| `ui/widgets/log_view.py` | 新增 `data_version`、内容签名；`set_result` 相同数据跳过统计/分类下拉/tree 重建；`clear_result` 幂等且在有数据时递增版本。 |
| `tests/test_core.py` | 新增 `test_overlap_index_cache_reused_across_reorder_and_recomputed_on_enabled_change`：同启用列表跨顺序仅构建一次索引、胜者随顺序变化、与无缓存结果相等、启用集变化重建且不误用旧缓存。 |
| `tests/test_gui.py` | 新增 `UiPerformanceAndObservabilityTests` 4 项与 `test_workshop_source_persists_across_bootstrap_and_scan`；`wait_analysis`/`_wait_state_idle` 等待防抖定时器与待处理行序；`_make_window_without_cli_version` 支持 `explicit_workshop=False`。 |
| `core/exporter.py`、`ui/widgets/export_drawer.py` | 版本号升至 `1.7.0`。 |
| `README.md`、`docs/ARCHITECTURE.md` | 新增 UI 流畅度与可观测性说明、测试 125 项、缓存/防抖/视图版本/来源保留记录。 |
| `docs/RELEASE_NOTES_v1.7.0.md`、`docs/SHA256SUMS-v1.7.0.txt` | 本发布说明与校验值。 |

## 模块验收说明

### 1. 拖拽防抖与增量缓存

- **防抖**：`_order_debounce_ms = 150`（位于建议 120–200ms 内）。连续两次快速拖动期间 `_analysis_job` 保持为空，仅模型行序预览更新；`_pending_order_uids` 始终为最新行序；150ms 定时器到期后只调用一次 `_start_analysis(mode="manual", ...)`。其它任何 `_start_analysis`、新扫描、关闭都会 `_cancel_order_debounce()`，不会补跑陈旧顺序。自动状态保存改由分析完成触发（关闭时仍保存当前行序），避免把未校验的中间行序抢先落盘。
- **缓存**：`check_mods` 的 `_build_overlap_indexes()` 只遍历一次 `mod.files` 建立 `file_groups` / `map_folders` / `lot_headers`；缓存 key 为 `(id(扫描 mod 列表), id(rules), tuple(当前启用 UID 列表))`。同启用集下拖拽、智能排序、锁定、忽略变化复用索引，仅按 `ranks` 重算胜者/文案；结果与无缓存逐项相等（dataclass 全等断言）。启用/禁用集合或顺序变化、重新扫描、应用内存规则时使用新 key 或重置缓存，不误用旧元数据；最多 32 个条目。
- 测试：`test_order_change_debounces_and_reuses_overlap_cache`（GUI 两次真实 `dropMimeData` 仅触发一次分析，`core.checker._build_overlap_indexes` 调用次数 0，缓存 key 集合不变）；`test_overlap_index_cache_reused_across_reorder_and_recomputed_on_enabled_change`（core 级缓存正确性）。

### 2. 减少重绘与切 Tab 开销

- `_set_status`：文字/tooltip 总是更新；`tone` 与状态点属性未变化时直接返回，不 `unpolish`/`polish`/`update`。`_status_tone_polish_count` 仅用于可测性。
- `ConflictView` / `LogView`：`data_version` 仅在内容签名变化时递增；相同数据（包括内容相同的新对象）不重建卡片/tree/分类；`_on_tab_changed` 切 Tab 时调用 `set_result`，数据未变直接跳过。`LogView.clear_result` 对空数据幂等。
- `ModTableView`：Qt `QTableView` 并没有 `QTreeView.setUniformRowHeights` 原生方法；本类提供同名兼容方法并在构造时 `setUniformRowHeights(True)`，用固定 64px 垂直 section 实现等价等行高（`rowHeight` 全表一致、`uniformRowHeights()` 返回 True）。
- 委托绘制：重复 `QColor` 改为模块常量；`QFont`/`QFontMetrics` 按字体 key 复用；勾选对勾使用模块级单位 `QPainterPath` + `translate` 绘制；移除无效 `pass` 分支。
- 测试：`test_tone_dedupe_skips_restyle_but_updates_text`、`test_view_data_versions_skip_unchanged_and_refresh_on_change`、`test_uniform_row_heights_and_delegate_paint_caches`。

### 3. 探测来源可观测性

- 新增 `_workshop_source` / `_workshop_detail` / `_detected_workshop_path` 与 `_remember_workshop_origin` / `_current_workshop_origin` / `_workshop_source_label`。
- **启动初始化**：状态栏与来源提示显示“工坊来源：…”（如 `注册表 registry`、`libraryfolders.vdf`、`drive_fallback`、默认/用户目录 Steam 根），tooltip 含完整诊断。
- **自动探测**：原有来源提示保留，并更新内部来源记录。
- **扫描完成后**：状态栏仍保留“工坊来源：…”；tooltip 同时保留来源详情与扫描路径提示，不会因“扫描完成”覆盖而丢失。
- 若工坊路径被手动修改，扫描后标记为“手动指定”。
- 测试：`test_workshop_source_persists_across_bootstrap_and_scan`；原有 `test_auto_detect_button_fills_version_and_failure_hint_is_silent` 继续验证 `drive_fallback` 来源。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 27AEED02EA751FFDBAD0E6276D5AA73FC76B13AA5CB5EB7ABE85C7A6E5AE8AAB
SHA256 (PZModManager.exe)             = 0DAAABAA67C9763BA541C58A2CA67C41CB3DED9248B6E223F936633915394F1F
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- **`pytest -q`：125 passed**（v1.6.1 的 119 项 + 本版新增 6 项）；GitHub 克隆副本再次运行 **125 passed**。
- **`pyflakes main.py core ui tests`**：无告警（exit 0）。
- **四项 Mock 回归**：4/4 PASS；见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包：PyInstaller onedir 重建成功；目录版/ZIP 162 个文件；EXE 1,984,397 B；ZIP 44,488,377 B（约 42.4 MB），162 个条目，CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`；内置 `rules.json` 与源码一致。
- **原生交互冒烟说明**：CUA 桌面服务仍不可用（前次既有系统安全提示未触碰）；本轮未完成 v1.7.0 原生 GUI 交互冒烟，不宣称原生运行实测通过。拖拽防抖、缓存、数据版本与来源保留由 125 项自动化测试（含真实 Qt offscreen 拖放与按钮链路）覆盖；EXE 已构建并校验哈希，可在桌面服务恢复后复验。

## 已知边界

- 防抖窗口为 150ms；若拖拽/行序变更后立刻点击“智能排序”、切换启用或载入快照，待触发的 manual 分析会被取消，由新操作直接提交（不重复分析）。关闭窗口时保存当前行序。
- 重叠索引缓存仅按启用 UID 列表顺序命中；启用集/顺序变化或规则/扫描变化会重建（不使用陈旧元数据）。缓存只保存文件路径/哈希/大小等元数据，不写盘、不修改 ModInfo。
- `QTableView` 无原生 `uniformRowHeights`；本项目的兼容接口以固定 64px 行高实现，行高变化需同步调整 `_ROW_HEIGHT`。
- 来源显示为技术来源 token（如 `drive_fallback`、`libraryfolders.vdf`、`registry`）；`registry` 带中文前缀“注册表”。手动改路径后来源为“手动指定”，不再追踪原自动探测来源。
- 其余边界与前版相同（未签名 SmartScreen、探测不递归整盘、快照不绕过硬约束等）。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.6.1 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.6.1)
