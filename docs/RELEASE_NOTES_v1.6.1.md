# PZ Mod Manager v1.6.1

发布日期：2026-12-24

本版本是 **批次 1：核心功能闭环** 的审计与收尾版本：统一增量快照、自动读取游戏版本、单机清单/`default.txt` 备份/只读 Diff 三个模块均已具备并逐项验证；同时补齐“新 MOD 追加到禁用区底部”和“老禁用 MOD 相对顺序恢复”的实现缺口，使“新发现 MOD 不打乱现有顺序、追加到底部”的语义在表格中严格成立。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.6.1/PZModManager-windows-x64.zip) | 约 42.4 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.6.1/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.6.1/SHA256SUMS.txt) | SHA-256 校验值 |

ZIP 共 162 个文件（与 v1.6.0 相同，含 ctypes 所需 `_ctypes.pyd`/`libffi-8.dll`）；不含 `last_state.json`、`debug.log`、测试、示例、截图、文档或 spec。

## 本版本实际修改

| 文件 | 修改 |
| --- | --- |
| `ui/widgets/mod_table.py` | 新增 `_disabled_order`：分别维护启用区与禁用区顺序；`set_mods(..., disabled_uids=...)` / `apply_analysis(..., disabled_uids=...)` 接收计划顺序；`_rebuild_disabled_order()` 先按计划/首选顺序、再沿用旧禁用顺序、最后补全扫描顺序；用户主动禁用追加禁用区底部、重新启用从禁用区移除并追加启用区末尾；`_uid_at_row`/`_row_of_uid`/`rowCount` 改用禁用区顺序；新增 `disabled_uids_in_order()`。 |
| `ui/main_window.py` | 新增 `_pending_disabled_uids`：`_apply_snapshot_to_current_scan()` 把 `plan.disabled_uids`（快照老禁用顺序 + 新 MOD）传给 `_start_analysis(disabled_uids=...)`，由 `_commit_analysis()` 传给 `apply_analysis(disabled_uids=...)`；任何普通分析、扫描/分析失败、取消/新扫描都清空该临时顺序，避免陈旧状态串入。 |
| `tests/test_gui.py` | 新增 `test_disabled_order_preserved_and_newly_disabled_appended_bottom`（模型级禁用区顺序/追加底部/重新启用/计划顺序恢复）；新增 `test_manual_state_load_restores_disabled_order_and_rows`（手动载入快照严格恢复禁用区顺序）；强化自动持久化端到端测试：新 MOD 名称改为 `AAA New Arrival`（按名称会排最前），仍被追加到禁用区底部，并断言自动保存/移除/重开后的禁用顺序；导入 `build_order_snapshot`。 |
| `tests/test_version_detection.py` | 新增 `test_logs_coop_console_and_secondary_library_appmanifest_are_read_only`：`Zomboid/Logs/coop-console.txt` 头部版本解析；VDF 指向的副盘库中 `appmanifest_108600.acf` 显式 `version` 字段解析（忽略 `buildid`），并确认文件字节只读未改。 |
| `core/exporter.py`、`ui/widgets/export_drawer.py` | 版本号升至 `1.6.1`。 |
| `README.md`、`docs/ARCHITECTURE.md` | 更新禁用区顺序与新 MOD 追加底部语义、测试总数 119、v1.6.1 摘要与验证记录。 |
| `docs/RELEASE_NOTES_v1.6.1.md`、`docs/SHA256SUMS-v1.6.1.txt` | 本发布说明与校验值。 |

## 批次 1 三个模块逐项验收

### 1. 统一增量快照（`last_state.json` + 手动预设）

- **结构**：`pz-mod-state/1`，字段 `schema` / `target_version` / `enabled_mod_ids`（启用区顺序）/ `disabled_mod_ids`（禁用区顺序）/ `locked_mod_ids` / `ignored_keys`；`mod_id` 大小写不敏感、同 ID 多副本按出现次数映射；旧版 `pz-mod-order/1` 可读。
- **增量合并**：
  - 老 MOD 严格恢复启用/禁用状态、**启用区与禁用区相对顺序**、锁定；恢复后仍由后台 `reanalysis_task(mode="manual", ...)` 重新验证硬约束。
  - 新 MOD 默认未启用，**不改动原有启用区/禁用区顺序，并追加到禁用区底部**；状态栏轻提示“检测到 N 个新 MOD，已保留原有排序与启用状态（默认未启用）：…”。
  - 已移除 MOD：静默跳过，不崩溃/不弹窗；状态栏提示“已跳过 N 个已移除或不可用的 MOD：…”并继续恢复其余项。
- **持久化**：默认自动保存/恢复程序同级 `last_state.json`（源码为项目根，打包版为 exe 同级；只保存自身状态，绝不写游戏/存档目录）；`--no-auto-state` / `--state-file` 可控制；保留手动“保存状态/载入状态”入口与默认 `pz-mod-state.json`；正常退出后台写最终快照。
- **本版补齐的验证**：`ModTableModel` 禁用区顺序（`_disabled_order`）与 `MainWindow._pending_disabled_uids` 接线；新增模型/GUI 测试；自动持久化测试中新 MOD 显示名排在所有旧 MOD 之前仍位于最后一行。

### 2. 自动读取游戏版本号

- 只读探测顺序：显式日志 → 用户 `Zomboid/version.txt` → 用户 `Zomboid/console.txt` / `coop-console.txt`（含 `Logs/`）头部 → Steam 安装目录版本标记 → `appmanifest_108600.acf` 显式版本字段；`appmanifest` 的 `installdir` 辅助定位安装目录，`buildid` 绝不当作游戏版本；副盘 VDF 库中的 manifest 同样被读取。
- 所有候选经 `normalize_version_text()` 校验，仅接受 40–42 主版本；无关/非法/畸形内容静默跳过，不抛错。
- 启动初始化与“自动探测”在未 CLI `--version` 时自动填入 `source_bar.version_combo`；探测失败回退默认目标版本并温和提示，不弹窗；CLI `--version` 始终优先（提示“保留 --version 指定的目标版本”）。
- 本版新增 `Zomboid/Logs/coop-console.txt` 与 VDF 副盘 manifest 的只读测试；原有 6 项测试继续通过。

### 3. 单机清单、`default.txt` 备份与只读 Diff

- **纯 ID 清单**：换行、`;`、`,` 三种格式；剪贴板复制与 `.txt` 保存；严格按 `SortResult.order`，只包含 `mod_id`、无额外格式化内容。
- **`default.txt` 备份**：`VERSION = 1,` / `mods { mod = … }` / `maps { map = … }`，mods 按顺序、maps 从启用 MOD 的 `media/maps` 按加载顺序去重；**只走“另存为”**，默认文件名/起始目录不含 `Zomboid`；`export_default_backup()` 明确拒绝任何以 `Zomboid/mods/default.txt` 结尾的目标及保护目录内部。
- **统一校验口径**：`order_export_blockers()` = `SortResult.ok == False` 或 `CheckResult.error_count > 0`（未忽略阻断 ERROR）；被忽略的 ERROR 不计入 `error_count`；硬约束失败/重复 ID 不因忽略恢复。界面按钮、直接入口、Worker 重检三处一致；服务端片段另加 `config_text` 可用性。
- **只读 Diff**：参考文件支持 `pz-mod-report.json`、纯 ID `.txt`、只读 `.ini`；解析在后台 `diff_task`，输出新增/移除/顺序变化；`DiffDialog` 支持一键复制 Markdown；不写回参考文件。
- **后台架构**：导出写盘、Diff 解析、快照读写、自动状态保存/恢复均在 `TaskManager` 后台 Worker；UI 主线程只处理对话框/槽/模型/剪贴板。
- 本版复跑并保留全部既有测试：清单三格式、default.txt 格式与阻断、只读保护、报告/TXT/INI 解析、Diff 新增/移除/顺序变化、Worker 形状与只读性、GUI 真实按钮/另存为/拒绝游戏路径/Markdown 复制。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 21733AE9DC1ABB9592A3566A3F0279BF27A47FCFFAF899C23AA42FE509E8C4CB
SHA256 (PZModManager.exe)             = BF2863EAB34C57BF66D8C5BEA6CA5D38469F5780E2F04AE41421C6BF0DE1E6A0
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- **`pytest -q`：119 passed**（v1.6.0 的 116 项 + 本版新增 3 项）；GitHub 克隆副本再次运行 **119 passed**。
- **`pyflakes main.py core ui tests`**：无告警（exit 0）。
- **四项 Mock 回归**：4/4 PASS；见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包：PyInstaller onedir 重建成功；目录版/ZIP 162 个文件；EXE 1,976,916 B；ZIP 44,481,075 B（约 42.4 MB），162 条目，CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`；内置 `rules.json` 与源码一致。
- **原生交互冒烟说明**：CUA 桌面服务仍超时（桌面存在既有系统“打开文件 - 安全警告”对话框），本轮未完成 v1.6.1 原生 GUI 交互冒烟，也未绕过该系统提示；不宣称原生运行实测通过。全部功能逻辑由 119 项自动化测试（含真实 Qt offscreen 界面流程）覆盖；EXE 已构建并校验哈希，可在桌面服务恢复后复验。

## 已知边界

- 新 MOD 默认未启用并位于禁用区底部；若希望新 MOD 参与排序，请手动启用（会追加启用区末尾）后点“智能排序”。
- 快照恢复不会修改当前 `target_version`；目标版本不同只警告，硬约束/B42 分层可能不同，需重新核对。
- `disabled_mod_ids` 按界面禁用区顺序保存；界面中不可启用的条目（缺 mod_id/不适用版本）不进入快照。
- 快照不绕过硬约束；仅 `sort_result.ok == True` 且无未忽略阻断 ERROR 才能导出；被忽略的 ERROR 不阻断，但硬约束/重复 ID 仍阻断。
- 版本识别为只读启发式；失败请手动确认或 `--version`。
- 其余边界同前版（不递归盘符、未签名 SmartScreen 等）。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.6.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.6.0)
