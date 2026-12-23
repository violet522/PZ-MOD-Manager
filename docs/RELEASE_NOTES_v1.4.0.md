# PZ Mod Manager v1.4.0

发布日期：2026-12-23

本次将原有“排序快照”升级为 **统一状态快照（启用/禁用 + 排序 + 锁定 + 忽略）**，并加入 **增量合并** 与 **默认开启的自动保存/恢复**：新增 MOD 不会清空既有顺序和启用状态，已移除 MOD 温和跳过，正常退出会保存 `last_state.json`，下次扫描自动恢复。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.4.0/PZModManager-windows-x64.zip) | 约 42.3 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.4.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.4.0/SHA256SUMS.txt) | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 包含 `PZModManager.exe` 与完整 `_internal/` 运行库、内置 `rules.json`，共 160 个文件。发布包采用 onedir 模式，不依赖 PyInstaller onefile 运行时解压到系统临时目录；不包含用户状态文件 `last_state.json`。

## v1.4.0 变更

### 1. 统一状态快照 `pz-mod-state/1`

手动“保存状态/载入状态”现在记录完整的启用、禁用、顺序、锁定、忽略状态；默认文件 `pz-mod-state.json`：

```json
{
  "schema": "pz-mod-state/1",
  "target_version": "42.13.1",
  "enabled_mod_ids": ["CoreFramework", "WeaponPack", "MechanicsTweaks"],
  "disabled_mod_ids": ["ChineseWeapons"],
  "locked_mod_ids": ["ChineseAlt"],
  "ignored_keys": ["..."]
}
```

- `enabled_mod_ids`：已启用模组，按当前界面顺序（先加载的在前）。
- `disabled_mod_ids`：明确禁用且当前扫描到的可启用模组；**新装但未记录的 MOD 不在其中**，只在合并时识别为“新 MOD”并默认未启用。
- `locked_mod_ids`：被锁定且在启用列表中的 `mod_id`。
- `ignored_keys`：已忽略诊断 `group_key` 列表。
- `target_version`：保存时顶栏目标版本。
- 工具栏按钮由“保存排序/载入排序”升级为 **“保存状态/载入状态”**（属性名兼容）；路径预设 schema 不变。
- 兼容读取 v1.3.0 的 `pz-mod-order/1`（无 `disabled_mod_ids`；未在旧启用列表中的当前 MOD 视为新 MOD 默认未启用）。

### 2. 增量合并（手动载入与重新扫描自动套用共用）

- 快照中已记录的 MOD：按 `mod_id` **大小写不敏感**匹配（同 ID 多副本按出现次数逐个占用），恢复启用/禁用、相对顺序、锁定与忽略项；随后仍在后台 `reanalysis_task(mode="manual", ...)` 重新校验硬约束。
- **新发现 MOD**（当前有、快照中没有）：默认设为未启用；**不清空、不重排**既有启用顺序；状态栏显示“**检测到 N 个新 MOD，已保留原有排序与启用状态**（默认未启用）：…”；新 MOD 随后进入自动保存的 `disabled_mod_ids`。
- **已移除 MOD**（快照中有、当前没有）：跳过并提示数量与名称“已跳过 N 个已移除或不可用的 MOD：…”；不报错崩溃，其余项继续恢复。
- 若快照顺序违反当前硬约束：保留顺序并明确显示错误/锁定导出；快照不绕过校验。目标版本不同只警告，不修改当前版本。异常的锁定项温和忽略。

### 3. 自动保存与恢复（默认开启）

- 默认状态文件：**程序同级 `last_state.json`**（源码运行为项目根；打包版为 `PZModManager.exe` 同级）。只保存上述状态字段，不含路径/日志内容，也不会写游戏 `Zomboid`、MOD 或存档目录。
- 自动写入时机：启用/禁用变更、拖拽排序、锁定/解锁、忽略诊断、分析完成与**正常退出**。写盘全部在 `TaskManager` 后台 `state_autosave` / `state_exit_save` Worker 中原子完成；多次变更合并为只落最新状态，不阻塞主线程；正常退出先取消其他任务、后台写最终快照后关闭。
- 自动恢复：**下次启动或重新扫描完成**后自动读取 `last_state.json` 并按增量合并套用（已有 MOD 恢复，新增默认未启用并提示，已移除跳过并提示）。首次运行没有状态时按默认分析结果建立基线。
- 状态文件缺失：静默按默认顺序继续；损坏/无法读取：不弹错误框，状态栏温和提示后按默认顺序继续。空扫描目录（0 个 MOD）不自动套用/覆盖状态，避免路径填错导致状态丢失。
- CLI：`--no-auto-state` 关闭自动读取/保存；`--state-file PATH` 指定其他状态文件（默认程序同级 `last_state.json`）。手动保存/载入的多套方案仍可用。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`（不要只复制 EXE）。
2. 双击 `PZModManager\PZModManager.exe`；首次在未签名环境下启动可能触发 Windows SmartScreen，请确认来源后按提示选择“更多信息 → 仍要运行”。
3. 填好工坊与本地 MOD 目录（或自动探测），确认目标版本，点击“扫描并检查”。窗口标题下方/状态栏会显示自动恢复与新增/移除提示。
4. 调整启用/禁用、拖拽、锁定后，改动会自动保存到 `last_state.json`；也可用 **“保存状态”** 显式另存 `pz-mod-state.json` 管理多套方案，用 **“载入状态”** 恢复。
5. 下次启动/重新扫描若无自动状态则按默认分析；检测到新 MOD 时保持旧顺序并默认未启用。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 0D348233A41F0F318EB60753768426C8F333A04FF6DC7E2CB4FE0E157542AD84
SHA256 (PZModManager.exe)             = F289DA6C9BBB54DBCE37D57C0D3FB4DC61220D83FA48E1DD1AEDEBF1F9D8224E
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**101 passed**（v1.3.0 的 97 项基础上新增/扩展 4 项，覆盖统一快照、增量合并、legacy 兼容、自动状态任务/GUI 自动持久化全链路）。
  - `tests/test_order_snapshot.py`：`pz-mod-state/1` schema/disabled 校验/JSON 往返、legacy `pz-mod-order/1` 兼容、`apply_order_snapshot()` 新 MOD 默认未启用且不改旧顺序、已移除跳过、disabled/locked/ignored 恢复、重复 ID 按出现次数映射、`default_state_path()`、`state_autosave`/`state_autoload` 任务、路径保护。
  - `tests/test_gui.py::OrderSnapshotAndVersionUiTests`：手动保存/载入状态（含 disabled）；新增的自动持久化端到端测试验证：初次扫描建立 `last_state.json` 基线 → 停用/拖拽/锁定/忽略自动保存 → 新增 `NewArrival` 重新扫描自动合并并显示“检测到 1 个新 MOD，已保留原有排序与启用状态”且新 MOD 默认未启用 → 删除已禁用 `ChineseWeapons` 后重新扫描显示“已跳过 1 个已移除或不可用的 MOD”且不破坏顺序/锁定 → 正常退出后重开窗口扫描自动恢复。
- Mock 回归：**4/4 PASS**；见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包版实测：预置 `dist\PZModManager\last_state.json`（启用 5、禁用 `ChineseWeapons`、锁定 `ChineseAlt`）后原生启动 EXE 并扫描示例目录；状态栏显示“已自动恢复上次状态：启用 5、禁用 1、锁定 1。 手动顺序通过全部硬约束…”，保存/载入状态按钮可用。正常关闭后再次读取状态文件：仍为 `pz-mod-state/1`、启用 5（`ChineseAlt` 在 `MapExpansion` 前）、禁用 `ChineseWeapons`、锁定 `ChineseAlt`，证明退出自动保存生效。验证用 `last_state.json` 与 IME 的 `debug.log` 已删除，不随包分发。
- 发布包：目录版 160 个文件 / 约 108.3 MB（exe 1,951,259 B）；ZIP 160 个文件条目 / 44,372,372 B（约 42.3 MB），CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试、示例数据、截图、文档、spec 或 `.venv`。

说明：`debug.log` 是本机搜狗输入法在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不随包分发。

## 已知边界

- 自动状态只保存管理工具自身状态；不保存路径/日志内容，不替代游戏存档、预设或整合包本体。程序目录不可写或 `--state-file` 不可写时自动保存会静默/状态栏提示失败，手动保存仍可用。
- 自动状态与手动快照都不修改当前目标版本；目标版本不同会警告，B42 分层可能不同。
- 新 MOD 默认未启用（不清空旧顺序）；如果你希望新 MOD 自动参与排序，可手动启用后点“智能排序”，状态会被自动保存。
- 快照不绕过硬约束；顺序违反约束时仍保留顺序但导出锁定。
- 空扫描不自动恢复/覆盖旧状态，避免路径错误导致记录丢失。
- 版本自动识别为只读启发式（完整来源见 v1.3.0 说明）；识别失败请手动确认或用 `--version`。
- 发布包未做代码签名，跨机器分发时可能触发 Windows SmartScreen。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.3.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.3.0)
