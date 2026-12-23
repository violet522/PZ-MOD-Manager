# PZ Mod Manager v1.3.0

发布日期：2026-12-23

本次新增 **保存 / 载入现有排序快照** 与 **自动读取本机游戏版本号**：排序状态可显式备份并在重新扫描后恢复，启停与版本探测仍严格遵守只读安全、后台线程与硬约束校验。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.3.0/PZModManager-windows-x64.zip) | 约 42.3 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.3.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.3.0/SHA256SUMS.txt) | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 包含 `PZModManager.exe` 与完整 `_internal/` 运行库、内置 `rules.json`，共 160 个文件。发布包采用 onedir 模式，不依赖 PyInstaller onefile 运行时解压到系统临时目录。

## v1.3.0 新增

### 保存 / 载入现有排序

- 顶部工具栏、路径预设旁新增 **“保存排序”** 与 **“载入排序”** 按钮；路径预设 schema 保持 `pz-mod-manager-preset/1` 不变，排序使用独立快照 JSON（默认文件名 `pz-mod-order.json`）。
- 快照 schema 为 `pz-mod-order/1`：

  ```json
  {
    "schema": "pz-mod-order/1",
    "target_version": "42.13.1",
    "enabled_mod_ids": ["CoreFramework", "WeaponPack", "MechanicsTweaks"],
    "locked_mod_ids": ["ChineseAlt"],
    "ignored_keys": ["..."]
  }
  ```

  - `enabled_mod_ids` 按当前界面启用顺序排列；`locked_mod_ids` 为当前锁定的启用模组；`ignored_keys` 为已忽略诊断的 `group_key` 列表；`target_version` 为保存时的目标版本（经 `normalize_version_text()` 规范化）。
- 载入时：
  - 通过“打开文件”显式选择快照，读取在后台 `load_order_snapshot_task` 执行；
  - 按 `mod_id` **大小写不敏感**匹配当前扫描结果（同 ID 多副本按出现次数映射）；
  - 恢复启用集合、排列顺序、锁定状态与忽略项，并触发一次后台 `reanalysis_task(mode="manual", ...)` 重新校验全部硬约束；若顺序违反约束，保留快照顺序并明确显示硬约束错误与导出锁定；
  - 快照有、当前未安装或不可用的 MOD 会被**温和跳过**，状态栏显示“已温和跳过当前未安装或不可用的 MOD（N）：…”；不报错弹窗、不影响其余项恢复；
  - 快照目标版本与当前不同时，不改动当前目标版本，但给出警告提示核对硬约束/B42 分层；锁定项不在快照启用列表也会温和提示并忽略。
- 只读：快照只写入用户显式选择的位置（后台 Worker + `ensure_safe_destination()` 原子写，拒绝 `.ini`、实时日志文件名与 MOD/工坊/本地 mods 根目录）；载入只读快照，不修改游戏 MOD、存档或路径预设。按钮在扫描并分析完成前禁用。

### 自动读取游戏版本号

- 启动初始化与“自动探测”在后台只读识别游戏版本，填入目标版本框（除非通过 CLI `--version` 显式指定）：

  1. 用户 `Zomboid/version.txt`（Build 42 常见）与安装目录版本标记（`version.txt`、`ProjectZomboid64.json` 等）；
  2. `console.txt` / `coop-console.txt` 启动日志头部（最多读取前 128 KB），识别 `version=41.78.16 demo=false`、`version=42.13.1`、`version=b42.13.1` 等常见格式；
  3. Steam `appmanifest_108600.acf` 仅作辅助：用 `installdir` 定位安装目录，或读取显式版本字段；**不会把 `buildid` 当成游戏版本**，解析不到就跳过。

- 显式日志输入框路径优先；之后依次尝试用户 `version.txt`、用户日志头部、安装目录标记、appmanifest 显式字段。所有候选最终经 `normalize_version_text()` 校验，并只接受 40–42 主版本；无关 Java 版本、旧 `versionNumber` 或非法数字会被跳过，畸形文件不抛错。
- 若 CLI 没有 `--version`：识别成功时自动更新目标版本框，版本提示与状态栏显示识别值与来源；失败时**静默回退**当前默认版本，不弹窗，仅在版本提示中显示“未自动识别版本，请手动确认”、状态栏说明“未自动识别游戏版本，请手动确认目标版本”。
- 若 CLI 指定了 `--version`：始终保留 CLI 版本，不被自动识别覆盖，状态栏注明“保留 --version 指定的目标版本”。
- 点击“自动探测”在无 CLI 固定版本时同样会更新目标版本；提示与状态显示“自动识别版本 42.13.1 · Zomboid/version.txt”等来源。

## 全部功能（累计）

- 排序快照保存/载入（启用、顺序、锁定、忽略项，后台手动校验）。
- 自动读取游戏版本号（用户 version.txt、安装标记、console/coop 头部、appmanifest 辅助）。
- 单机纯 ID 清单（换行 / `;` / `,`、剪贴板复制 / `.txt` 另存）。
- `default.txt` 备份副本（标准 `VERSION / mods / maps`，仅另存为并防误覆盖游戏原文件）。
- 参考清单 / 存档 Diff（JSON/TXT/INI，新增/缺失移除/相对顺序变化，只读 + Markdown 摘要）。
- MOD 冲突检查、依赖硬约束、智能分层排序与锁定、Build 42 选层、日志诊断与 MOD 反查、Markdown / JSON 报告、`Mods=` / `WorkshopItems=` 服务端片段、路径预设与规则文件导出。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`（不要只复制 EXE）。
2. 双击 `PZModManager\PZModManager.exe`。首次在未签名环境下启动可能触发 Windows SmartScreen，请确认文件来源后按系统提示选择“更多信息 → 仍要运行”。
3. 程序会自动读取本机游戏版本并填入目标版本；如提示未识别，请手动选择 `42.x` / `41.x`。可用 `--version 42.13.1` 固定目标版本。
4. 填好工坊与本地 MOD 目录，点击“扫描并检查”。
5. 调整顺序/锁定后，用 **“保存排序”** 显式另存 `pz-mod-order.json`；重新扫描后点 **“载入排序”** 选择快照即可恢复并后台重新校验。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 93E0CC7D0E7F8BEBC2097661726EA4310C132CF51D65E2325AC110FD0A4DE9BB
SHA256 (PZModManager.exe)             = 64739185C5F62481D5225EC86FC576FB765239CADFE1A8948BF2533709A03352
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**97 passed**（v1.2.0 的 82 项 + v1.3.0 新增 15 项）。
  - `tests/test_order_snapshot.py`（5 项）：快照 schema/字段校验/JSON 往返；大小写不敏感映射、缺失跳过、手动校验顺序与锁定/忽略恢复；重复 `mod_id` 按出现次数映射、目标版本差异与异常锁定警告；Worker 保存/载入与 MOD 根目录/`.ini` 保护。
  - `tests/test_version_detection.py`（6 项）：console/coop 头部与规范化、显式日志优先级、用户/安装目录版本标记、appmanifest 辅助（buildid 忽略）、无关/非法版本跳过、`autodetect_game_directories()` 附带版本字段。
  - `tests/test_gui.py::OrderSnapshotAndVersionUiTests`（4 项）：真实按钮“保存排序”→ 重新扫描 →“载入排序”完整恢复启用/顺序/锁定/忽略并后台 manual 校验；缺失 `LegacyRemovedMod` 被温和跳过且不弹错误；CLI `--version` 优先于自动识别；启动自动识别版本与“自动探测”按钮更新版本、失败静默提示。
- Mock 回归：**4/4 PASS**（循环依赖、缺必需前置、高风险文件覆盖 + `translate/` 不误报、锁定后智能排序），见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包版实测：Windows 原生启动最终 onedir EXE；未检测到本机 PZ 版本时版本提示与状态栏显示“未自动识别版本，请手动确认”，不弹窗；初始“保存排序”“载入排序”禁用，完成示例扫描（6 个 MOD / 8 个待检文件）后两者启用，页脚 `PZ Mod Manager 1.3.0 · PySide6`；关闭进程正常退出。
- 发布包：目录版 160 个文件 / 约 108.3 MB（exe 1,944,747 B）；ZIP 160 个文件条目 / 44,366,041 B（约 42.3 MB），CRC 校验通过；目录与 ZIP 内均无 `debug.log`、`__pycache__`、测试、示例数据、截图、文档、spec 或 `.venv`。

说明：`debug.log` 是本机搜狗输入法在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不随包分发。若重新启动后出现，重新压缩前删除即可。

## 已知边界

- 排序快照只恢复启用集合、顺序、锁定与忽略项，**不修改当前目标版本**；目标版本不同会警告，B42 分层结果可能不同。
- 载入快照不绕过硬约束：若快照顺序违反当前规则/依赖，界面保留该顺序但排序无效、导出锁定。
- 版本自动识别为只读启发式：只读取已知标记/日志头部/appmanifest；非标准安装路径、无版本标记或旧版本日志 `versionNumber=IWBUMS - 35.17b` 可能无法识别，此时请手动确认版本或用 CLI `--version`。不会根据 Steam `buildid` 猜测游戏版本。
- 参考 `.ini` 仅解析含 `Mods=...` 文本行的配置；纯二进制存档不支持。
- 发布包未做代码签名，跨机器分发时可能触发 Windows SmartScreen。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.2.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.2.0)
