# PZ Mod Manager v1.0.0

发布日期：2026-12-22

面向《僵尸毁灭工程》（Project Zomboid）的 Windows 本地桌面工具：MOD 冲突检查、依赖校验、硬约束与分层排序、`console.txt` / `coop-console.txt` 报错解析、服务端配置片段导出。基于 Python 3.12 与 **PySide6 6.8.3**；界面只用 QtWidgets / QtCore / QtGui，没有 tkinter、PyQt 或 WebView。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.0.0/PZModManager-windows-x64.zip) | 约 42.4 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.0.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.0.0/SHA256SUMS.txt) | 约 160 B | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 包含 `PZModManager.exe` 与完整的 `_internal/` 运行库、内置 `rules.json`。发布包采用 onedir 模式，不依赖 PyInstaller onefile 运行时解压到系统临时目录。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`（不要只解压或只复制 EXE）。
2. 双击 `PZModManager\PZModManager.exe`。首次在未签名环境下启动可能触发 Windows SmartScreen，请确认文件来源后按系统提示选择“更多信息 → 仍要运行”。
3. 填写或自动探测：
   - 工坊目录：Steam `steamapps\workshop\content\108600`
   - 本地 MOD 目录：`C:\Users\<你>\Zomboid\mods`
4. 选择目标版本（如 `42.13.1` 或 `41.78.16`），点击“扫描并检查”。
5. 在“模组与排序”页查看/勾选/拖动/锁定，在“冲突诊断”页处理错误，在“日志诊断”页解析 `console.txt` / `coop-console.txt`。
6. 导出中心（`Ctrl+E`）可复制服务端片段，或显式保存 `.txt` 片段、Markdown/JSON 报告、规则文件。

不需要真实 MOD 即可体验：源码仓库自带 `sample_data/` 合成数据与预设，不包含真实工坊内容。

## 核心特性

- **严格规则优先级**：`require`、`loadModAfter`、`loadModBefore` 与 `manual_overrides` 是硬约束，优先于 `layers.priority`。
- **翻译目录不误报**：`media/lua/shared/translate/` 等路径按 `ignore_path_substrings` 完全排除在文件覆盖检查之外；纯翻译模组仍凭原始路径分类到最终覆盖层。
- **智能排序与锁定**：Kahn 最小堆拓扑排序；拖拽手动顺序会独立验证硬约束；锁定行列明精确下标，失败时列出卡住的锁定模组、未满足前置（含约束原因）与可解锁/前移候选。
- **完整诊断**：缺前置、停用前置、缺失顺序目标、循环依赖、显式互斥、高风险/普通文件覆盖、相同文件提示、地图目录/单元重叠、重复 `mod_id`（同时启用时标记覆盖胜负与排名不确定）。
- **导出阻断口径统一**：`server_export_blockers()` 同时驱动总览、导出抽屉、后台分析、报告与导出 Worker。忽略 ERROR 诊断可放行由它导致的阻断，但忽略硬约束错误或重复 ID 仍不能导出。
- **Build 42 分层**：支持 `common` + 不高于目标版本的最高数字层、旧结构回退与版本不适用标记。
- **日志诊断**：读取两种控制台日志，按规则正则分类并收集堆栈，通过文件路径、模组 ID、名称、文件夹与工坊号反查相关 MOD。
- **只读安全与异步**：扫描、哈希、排序、检查、日志解析、导出重检与写盘全部在 `QThreadPool` / `QRunnable` 中执行；主线程只更新界面。默认绝不写入 MOD/存档/服务端 INI；导出仅显式保存，并拒绝 `.ini`、实时日志文件名和 MOD 根目录内路径。

## 规则文件

`rules.json` 是随包内置的规则版本（SHA-256 `F3A20B523F61385AD14B18A21834FEF62205FFD3FF9A9E7B19545495AF9A408B`）。打包版的规则加载优先级：

1. 命令行 `--rules PATH`。
2. 可执行文件同级 `rules.json`（便于直接自定义规则与白名单）。
3. 内置 `_internal/rules.json`。

完整规则字段、手动覆盖写法与 B42 选层说明见仓库 [README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md)。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 93EA762ECD814F665F16DCFEA376BB4F80E9D44F0790ECD3E65C4FD4F622057F
SHA256 (PZModManager.exe)             = 505584F747735110D7152258783635BEA0A854C5A588DA9AB7F05A41BF39F124
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**63 passed**（含核心逻辑、GUI/线程集成、入口辅助与四项 Mock 回归）。
- Mock 回归：**4/4 PASS** —— 循环依赖、缺必需前置、高风险文件覆盖（同时确认 `translate/` 不误报）、锁定后智能排序。结果见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包版实测：已用 Windows 原生桌面启动最终 onedir EXE，完成示例目录只读扫描（6 个 MOD / 8 个待检文件）；在 EXE 同级放入临时外部 `rules.json` 时优先加载该外部版本，移除后回退内置规则 v1.0。
- 发布包：目录版 160 个文件 / 约 108.3 MB；ZIP 161 个条目 / 约 42.4 MB，CRC 校验通过；发布目录和 ZIP 内均无 `debug.log`、`__pycache__`、测试、示例数据、截图、文档、spec 或 `.venv`。

说明：`debug.log` 是本机搜狗输入法在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不随包分发；重新压缩前可删除。

## 已知边界

- 工具做静态扫描与规则推理，不启动游戏；不覆盖 PZ 运行时脚本语义或所有版本差异。
- 文件覆盖仅比较 `check_extensions` 内、未被忽略规则排除的文件；报告哈希针对这些待检文件。
- 地图单元识别基于 `.lotheader` 同名；目录名重叠另行报告。
- 日志反查是“可能相关”的静态启发式；同一路径被多个 MOD 覆盖时会列出全部候选。
- 当前不会跨启动保存界面会话（上次路径、忽略组）；规则/预设仅显式保存。
- 发布包未做代码签名，跨机器分发时可能触发 Windows SmartScreen。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md)
