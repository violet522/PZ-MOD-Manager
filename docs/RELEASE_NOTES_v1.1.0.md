# PZ Mod Manager v1.1.0

发布日期：2026-12-23

本次新增 **单机纯 ID 清单导出** 与 **只读的参考清单 / 存档 MOD Diff**，并保持 v1.0.0 的排序硬约束、统一导出阻断、只读安全与 PySide6 异步架构。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.1.0/PZModManager-windows-x64.zip) | 约 42.3 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.1.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.1.0/SHA256SUMS.txt) | 约 160 B | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 包含 `PZModManager.exe` 与完整 `_internal/` 运行库、内置 `rules.json`，共 160 个文件。发布包采用 onedir 模式，不依赖 PyInstaller onefile 运行时解压到系统临时目录。

## v1.1.0 新增

### 单机纯 ID 清单

- 导出中心新增“单机纯 ID 清单”区域（抽屉现可整体滚动，避免窄屏截断）。支持：
  - **换行**（`.txt` / 剪贴板）：每行一个 `mod_id`，先加载的在前；
  - **分号分隔**（`;`）：`ModA;ModB;ModC`；
  - **逗号分隔**（`,`）：`ModA,ModB,ModC`。
- 顺序严格等于当前 `SortResult.order`；只包含已启用、通过排序的模组，不含 `Mods=`、`WorkshopItems=`、工坊号或注释。
- 校验与服务端 `Mods=` 片段共用 `order_export_blockers()`：`SortResult.ok=False` 或无阻断性未忽略 ERROR 才允许复制/保存。循环依赖、缺前置、重复 `mod_id` 与阻断 ERROR 会同时锁定清单、服务端片段与 Diff 入口；Worker 在写盘前重新验证，并继续拒绝写入 `.ini`、实时日志文件名或 MOD 根目录。
- 成功保存后在抽屉底部显示完整路径、所选格式与“仅含 mod_id”提示；复制只写剪贴板，不写任何文件。

### 参考清单 / 存档 Diff（只读）

- 导出中心新增 **“对比现有清单 / 存档…”** 按钮，可手动选择此前导出的 `pz-mod-report.json`、纯 ID 清单 `.txt`，或只读的 `.ini`（读取 `Mods=...` 行）。
- 后台 `diff_task` 通过 `TaskManager` 线程池解析并对比；结果在非模态弹窗展示：
  - **新增 MOD**（当前有、参考没有）；
  - **缺失 / 移除 MOD**（参考有、当前没有）；
  - **顺序变化**（双方都有、相对加载先后改变的项，附共同项相对位次与完整清单位置）。
- “顺序变化”按双方共有 MOD 的相对顺序判断，不把单纯新增/移除导致的绝对位置移动误报为顺序变化。
- “复制 Markdown 摘要”一键复制到剪贴板（不写文件）；参考文件仅只读读取，不写入、不修改 mtime，也不会写回游戏存档或 `.ini`。
- 支持 JSON 报告 `load_order` / `sort.order`、简单 JSON 顺序列表、纯 ID 换行/`;`/`,` 清单、INI 的 `Mods=`（大小写不敏感）。重复参考 ID 只保留首次并给出警告。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`（不要只复制 EXE）。
2. 双击 `PZModManager\PZModManager.exe`。首次在未签名环境下启动可能触发 Windows SmartScreen，请确认文件来源后按系统提示选择“更多信息 → 仍要运行”。
3. 填写或自动探测工坊目录（Steam `steamapps\workshop\content\108600`）与本地 MOD 目录（`C:\Users\<你>\Zomboid\mods`）。
4. 选择目标版本（如 `42.13.1`），点击“扫描并检查”。
5. 打开 **导出中心**（`Ctrl+E`）：在“单机纯 ID 清单”选择格式并复制/保存；或点“对比现有清单 / 存档…”选择参考文件。

不需要真实 MOD 即可体验：源码仓库自带 `sample_data/` 合成数据与预设，不包含真实工坊内容。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 98DE84EC06742C21B376F3526CC8A2E23A1A3491F2A6548113CF609523F0EB0E
SHA256 (PZModManager.exe)             = 95258466B11EEDB5C4D376890AB2C8DB832C41CEDBE7CC2667066778DA780C1D
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**76 passed**（原有 63 项 + v1.1.0 新增 13 项），覆盖清单顺序与 `SortResult.order` 一致性、三格式与 Worker 写出、循环依赖/缺前置/阻断 ERROR 下清单锁定、忽略 ERROR 后的放行、只读路径保护、报告/JSON/TXT/INI 参考解析、新增/移除/相对顺序变化、只读不变性、界面复制/保存/锁定/恢复、INI 后台对比与 Markdown 复制。
- Mock 回归：**4/4 PASS**（循环依赖、缺必需前置、高风险文件覆盖 + `translate/` 不误报、锁定后智能排序），见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包版实测：Windows 原生启动最终 onedir EXE 并完成有效示例只读扫描（6 个 MOD / 8 个待检文件）；导出中心可打开，界面显示“单机纯 ID 清单”、格式下拉、预览（换行顺序与 `SortResult.order` 一致）、“复制纯 ID 清单”“保存为 .txt…”与“对比现有清单 / 存档…”，页脚显示 `PZ Mod Manager 1.1.0 · PySide6`。
- 发布包：目录版 160 个文件 / 约 108.3 MB；ZIP 160 个文件条目 / 约 42.3 MB，CRC 校验通过；目录与 ZIP 内均无 `debug.log`、`__pycache__`、测试、示例数据、截图、文档、spec 或 `.venv`。

说明：`debug.log` 是本机搜狗输入法在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不随包分发。若重新启动后出现，重新压缩前删除即可。

## 已知边界

- 工具做静态扫描与规则推理，不启动游戏；不覆盖 PZ 运行时脚本语义或所有版本差异。
- 文件覆盖仅比较 `check_extensions` 内、未被忽略规则排除的文件；报告哈希针对这些待检文件。
- 地图单元识别基于 `.lotheader` 同名；目录名重叠另行报告。
- 日志反查是“可能相关”的静态启发式；同一路径被多个 MOD 覆盖时会列出全部候选。
- 参考 `.ini` 仅解析含 `Mods=...` 文本行的配置；纯二进制存档或没有 `Mods=` 行的文件不支持，会明确报错而不会写回。
- Diff 仅比较当前已启用、已排序的模组列表与参考文件的 MOD 列表，不比较工坊号、文件内容或存档世界数据。
- 当前不会跨启动保存界面会话（上次路径、忽略组）；规则/预设仅显式保存。
- 发布包未做代码签名，跨机器分发时可能触发 Windows SmartScreen。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md)
