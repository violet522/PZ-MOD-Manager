# PZ Mod Manager

面向《僵尸毁灭工程》（Project Zomboid）的本地桌面工具：**MOD 冲突检查、依赖校验、智能分层排序、`console.txt` / `coop-console.txt` 报错解析、服务端配置片段导出**。仅使用 Python 3.10+ 与 PySide6（QtWidgets / QtCore / QtGui），没有 tkinter、PyQt、WebView 或网络请求。

![模组与加载顺序](screenshots/01-mods-and-order.png)

> 排序是建议，不是保证。修改加载顺序或规则前，请先备份存档、MOD 与服务端配置。本工具不会代你修改游戏文件。

GitHub 仓库：<https://github.com/violet522/PZ-MOD-Manager>

## 下载发布版（GitHub Releases）

- [最新发布](https://github.com/violet522/PZ-MOD-Manager/releases/latest) · [v1.0.0 发布页](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.0.0)
- **推荐**：[PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.0.0/PZModManager-windows-x64.zip)（约 42.4 MB）。下载后**完整解压**，双击 `PZModManager\PZModManager.exe`；必须保留同级 `_internal` 文件夹。
- [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.0.0/PZModManager.exe)（约 1.9 MB）：仅用于更新已经解压的目录版主程序，**不能单独运行**；替换 EXE 后请保留原有 `_internal`。
- [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.0.0/SHA256SUMS.txt)：发布资产校验值。PowerShell 可用 `Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256` 本地核对。
- 发布资产附在 GitHub Release 中，不提交到 Git 历史；`dist/`、`.venv/`、缓存与临时日志已写入 `.gitignore`，请勿从源码仓库直接寻找可执行文件。

本版本发布说明见 [docs/RELEASE_NOTES_v1.0.0.md](docs/RELEASE_NOTES_v1.0.0.md)。

## 源码运行（快速开始）

需要 **Python 3.10 或更高版本**（在 Windows 上用 Python 3.12 与 PySide6 6.8.3 实测）。

```powershell
cd pz_mod_manager
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

自行构建后，Windows 免安装版在 `dist\PZModManager\PZModManager.exe`，发布 ZIP 在 `dist\PZModManager-windows-x64.zip`。**必须保留 exe 同目录的 `_internal` 文件夹，不要只复制 exe。** 打包版采用 onedir（依赖直接在 exe 旁加载），不依赖 PyInstaller onefile 每次启动向系统临时目录解压，因此不会出现 onefile 引导器的 `Could not create temporary directory!`。该 exe 未做代码签名，首次在其他电脑启动仍可能触发 Windows SmartScreen；请按系统提示确认来源后选择“更多信息 → 仍要运行”。本仓库已实际启动该 onedir 打包版并完成示例目录扫描（界面显示 6 个 MOD），详见下方“Windows 打包版验收”。

启动后：

1. 顶部“工坊目录”填 Steam `steamapps\workshop\content\108600`，“本地 MOD 目录”填 `C:\Users\<你>\Zomboid\mods`；也可以点“自动探测”或“路径预设 ▾”。
2. 选择目标版本（可输入任意 `41.x` / `42.x`，内置 `42.13.1` / `42.0.0` / `41.78.16` 快捷值），点 **扫描并检查**（`Ctrl+Enter`）。
3. 在 **模组与排序** 页查看顺序、勾选/停用、拖动启用行、切换“锁定”、点“智能排序”；选中任一行可在右侧看硬约束与分层依据。
4. 在 **冲突诊断** 页按 ERROR / WARNING / INFO 筛选或搜索；可“忽略此项”或“定位 MOD”。
5. 在 **日志诊断** 页选择 Zomboid 目录（或其下的 `logs`）或单个日志文件，点“解析日志”，选中的报错会展示完整堆栈与可能相关的 MOD。
6. 顶部 **导出中心**（`Ctrl+E`）打开右侧抽屉：复制服务端片段、保存 `.txt` 片段，或显式导出 Markdown / JSON 报告与规则文件。

没有真实 MOD 也可直接体验：仓库自带 `sample_data/` 合成数据与 `sample_data/presets/*.json` 预设，不含任何真实工坊内容。重新生成：

```powershell
python tests\generate_mock_mods.py --output sample_data --scenario all
```

预设里的路径是相对预设文件的，整个项目移动后仍可载入。也可用命令行预填并自动扫描：

```powershell
python main.py --workshop ".\sample_data\valid\workshop\108600" --local ".\sample_data\valid\local\mods" --version 42.13.1 --auto-scan
```

## 界面一览

| 导出抽屉（服务端片段 / 报告 / 规则） | 冲突诊断 |
| --- | --- |
| ![导出抽屉](screenshots/02-export-drawer.png) | ![冲突诊断](screenshots/03-conflicts.png) |
| **日志诊断与堆栈反查** | **B42 分层识别** |
| ![日志诊断](screenshots/04-log-diagnostics.png) | ![B42 分层](screenshots/05-b42-layers.png) |
| **规则与硬约束编辑（仅内存）** | |
| ![规则对话框](screenshots/06-rules-dialog.png) | |

截图是在 Windows 原生平台用 Qt 直接抓取的，不是浏览器或 WebView。

## 规则：严格以 `rules.json` 为准

项目根目录的 [rules.json](rules.json) 与用户提供的规则逐字节一致（SHA-256：`F3A20B523F61385AD14B18A21834FEF62205FFD3FF9A9E7B19545495AF9A408B`）。规则解释器会校验层 id 唯一、默认层存在、优先级为数字、日志正则可编译、`force_layer` 引用真实层，并规范化手动覆盖写法。

规则文件的加载优先级（`main.py`）：

1. 显式 `--rules PATH`（最高）。
2. **冻结打包版**：优先读取可执行文件同级目录的 `rules.json`，方便直接替换外部规则与白名单；该文件不存在才回退到 `resource_root() / "rules.json"`（onedir 即 `_internal/rules.json`，onefile 即 `_MEIPASS/rules.json`）。
3. **源码运行**：默认读取项目根目录的 `rules.json`。

外部规则与内置规则共用同一套校验；即使外部文件存在但非法，也会直接报告规则错误而不会静默回退到旧规则。`QApplication` 只接收程序名（业务参数由 argparse 处理，不透传），UI 字体会按 Windows / macOS / Linux 候选顺序回退到已安装字体（如 Microsoft YaHei UI → Segoe UI → PingFang SC → Noto Sans CJK SC → DejaVu Sans）。

### 硬约束优先于分层权重

排序的严格优先级：

```text
require  /  loadModAfter  /  loadModBefore
        ↓
manual_overrides.force_layer / force_after / force_before
        ↓
layers[].priority（数值越小越早）
        ↓
同层按显示名、ID 稳定字典序
```

- `A require B`：B 必须先于 A；B 不存在或未启用 → 错误，排序无效。
- `A loadModAfter B`：B 必须先于 A；目标不存在/未启用 → 错误。
- `A loadModBefore B`：A 必须先于 B；目标不存在/未启用 → 错误。
- `incompatible`：显式互斥。两个已启用模组被声明互斥时形成 ERROR 诊断，并且在处理/明确忽略前不允许导出 `Mods=`。
- 环（包括 `require`、加载顺序与 `manual_overrides` 混合形成的环）会被报告；`SortResult.ok = false`，绝不输出可执行配置。

`manual_overrides` 的规范写法：

```json
{
  "force_layer": { "WeaponPack": "patches_and_translations" },
  "force_after": { "ChineseAlt": ["MechanicsTweaks"] },
  "force_before": { "CoreFramework": ["WeaponPack"] }
}
```

- `force_layer`：`{ "模组ID": "层ID" }`。只改权重，**不能**让模组越过 `require` 等硬约束。
- `force_after`：`{ "模组ID": ["必须先加载的模组ID", ...] }`。
- `force_before`：`{ "模组ID": ["必须后加载的模组ID", ...] }`。
- `force_after` / `force_before` 也接受成对数组 `[["模组A","模组B"], ...]`；键与目标不区分大小写。
- “规则与硬约束”对话框可以调整层 priority 并编辑三个手动覆盖对象；应用后先改内存并重新分析。点“保存 rules.json…”或导出中心的同名按钮才写盘，未保存的修改不会自动覆盖源文件。

### 分层分类

每个模组按名称/文件夹/ID 中的关键词，以及**有效版本层的全部文件路径**评分（文件名或路径模式越具体，路径得分越高；每个关键词命中 +12）。分数最高者入选，平局时更早的层优先，未命中任何规则则使用 `default_layer_id`（`content`）。

一个关键点：纯翻译目录虽然在冲突检查中被忽略，但仍会参与“路径特征”的分类证据。因此名为 “Combat Mechanics 汉化补丁” 的纯翻译模组仍会进入 `patches_and_translations`（最终覆盖层），不会被关键词 “Combat” 误分到 `mechanics`。

### 纯翻译 / 忽略路径

`conflict_detection` 的三个筛选共同决定一个文件是否进入覆盖检查：

1. 扩展名在 `check_extensions` 中；
2. 纯文件名不在 `ignore_filenames` 中；
3. 统一斜杠并转小写后的相对路径不包含任何 `ignore_path_substrings`。

因此 `media/lua/shared/translate/`、`media/sound/`、`media/textures/ui/` 下的文件**不会**被哈希纳入覆盖清单，也不会形成 `FILE_OVERWRITE`。示例 `valid` 中 `MechanicsTweaks`、`ChineseAlt`、`ChineseWeapons` 都包含 `media/lua/shared/translate/CN/IG_UI_CN.txt`，检查结果为零文件覆盖冲突。原始路径仍保存在模组清单里，用于分类与详情展示；不会跟随符号链接读取 MOD 根目录之外的文件。

### 文件覆盖与地图重叠

- 同一相对路径被 2 个及以上已启用模组提供：
  - 内容不同且路径命中 `high_risk_paths` → `FILE_OVERWRITE` / **ERROR**；
  - 内容不同且为普通路径 → `FILE_OVERWRITE` / **WARNING**；
  - SHA-256 完全相同 → `FILE_OVERWRITE` / **INFO**（仅提示重复分发）。
  卡片显示大小、哈希前缀与加载顺序中的“最后加载 / 生效”者；`winner_uid` 随顺序变化。
- 地图重叠是独立的结构检查：多个启用模组提供同一 `media/maps/<地图名>/` → `MAP_OVERLAP` / ERROR；不同地图目录但拥有同名 `.lotheader` 单元也会报“地图单元重叠”。同一地图目录内的文件覆盖同时保留为独立高风险管理项。
- `incompatible`、地图重叠、高风险覆盖等 ERROR 级诊断同样会阻止服务端片段导出；“忽略此项”只在当前内存会话中将其标为已忽略（可见于“已忽略”筛选与报告中），不代表硬约束被满足。忽略硬约束类错误（如循环、缺前置）后 `SortResult.ok` 仍为 `false`，导出仍被锁定。
- **同时启用重复 `mod_id`**：Checker 仍按预览顺序估算文件/地图覆盖的“最后加载者”，但会把重复 ID 报为 ERROR，明确说明“覆盖胜负与排序排名均不确定”；排序器同时令 `SortResult.ok=false`。所有因此受影响的文件/地图覆盖项会带“排名不确定”徽标与说明，`winner_uid` 只是估算。忽略这条 ERROR 只能清零未忽略错误计数，**不会**让排序恢复有效或解锁导出。

### Build 42 选层

目录结构支持：

```text
MyMod/
├─ mod.info                 # 旧结构（B41），B42 有分层时不会与分层混用
├─ media/...                # 旧结构内容
├─ common/mod.info          # B42 公共基座
├─ media/...
├─ 42/mod.info              # 可选数字版本层
├─ 42.13/mod.info
└─ 42.25/mod.info           # 高于目标版本的层被忽略
```

- 目标版本主版本 ≥ 42 且存在 B42 层：选择 `common`（若存在）+ **不高于目标版本的最高数字层**；若没有任何可用数字层但存在 `common`，可只用 `common`；若 B42 层全部高于目标且没有 `common`/旧结构，模组标记为“不适用”且不可勾选。
- 数字层覆盖 `common` 的同路径文件，模组内部覆盖不算跨 MOD 冲突。元数据从低优先级层向高优先级层合并（数字层优先），文件清单只保留有效版本；`mod.info`、`meta`、`name` 等按层合并。
- 目标 42.x 但只有旧结构根目录：回退为 legacy（旧结构）；目标 41.x：只读旧结构根目录，**不会**把 `common/42/...` 当成 B41 文件。B41 根目录没有旧结构时，仅含 B42 层的模组不可用。
- 在有效层内被忽略的文件仍保留 `all_paths` 证据；`files` 只列参与冲突检查的有效文件。

示例 `sample_data/b42` 在 `42.13.1` 下会把 `B42Overhaul` 识别为 `common + 42.13` 并忽略 `42.25` 与 legacy 根；把目标切到 `42.0.0` 会变为 `common + 42`，切到 `41.78.16` 只读 legacy 根；`42.25.0` 才会选入 `42.25`。

## 排序、拖动与锁定

- **智能排序**：在硬约束图上运行 Kahn 拓扑排序；无可用约束时用最小堆按键 `(层 priority, 显示名, ID)` 选择。硬约束成环、缺失目标等使 `ok=false`，此时仍给出可展示的预览顺序，但导出已锁定。
- **拖拽手动排序**：拖动启用行后不重新按权重排，而是调用 `validate_manual_order` 检查当前拖出的顺序是否仍满足全部硬约束。违反时仍保留预览并把错误写入诊断；排序和导出均无效，直到修正或点“智能排序”。
- **锁定标记**：点击某启用行的“未锁”切换成“已锁定”。**当前不会立即重排**，状态栏会明确说明“现在不会立即重排；下次点击‘智能排序’时才固定该位置”；下次“智能排序”时，被锁定行在基础顺序中的**精确下标**保持不变，其余行在剩余位置按硬约束与权重填充。解锁同样不改变当前顺序，只在下次“智能排序”起生效。
- **锁定失败提示**：如果锁定位置让某个硬约束无法满足，不会悄悄解锁或挪走它，而是指出卡住的锁定模组、未满足的直接前置（含原因与“尚未放置/锁定在第 N 位”状态）、阻塞链涉及的锁定模组，以及建议解锁/前移的目标。例如：`无法固定锁定模组 X 在第 1 位：未满足的前置依赖为 Z（require，尚未放置）。可考虑解锁 X，或先调整上述前置模组的启用/锁定状态…`；`无法继续在第 1 位放置模组：当前可立即加载的锁定模组 Z 尚未到其固定位置。Z 锁定于第 2 位，但 X（require，尚未放置）仍需先等待它。可考虑解锁 Z，或把对应锁定位置前移到第 1 位之前再试。` 若前置链被更靠后的锁定阻塞，还会列出“阻塞链涉及的锁定模组”并给出解锁候选。
- 停用模组、全部启用/停用、恢复默认（重置启用集合、锁定、忽略与手动顺序）、规则变更或忽略切换都会在后台重新分析。硬约束始终不能被“全部启用”或分层覆盖绕过；启用重复 ID 的两个副本会明确报错并锁定导出。

## 日志解析

- 支持直接选择一个文件，或一个目录（查找目录自身及其 `logs` / `Logs` 子目录中的 `console.txt`、`coop-console.txt`）。日志以二进制读入：UTF-16 BOM、UTF-8 BOM/UTF-8，失败回退 cp1252。
- 使用 `rules.json` 的 `console_error_patterns` 正则（大小写不敏感）逐行匹配；首个命中的规则决定分类与级别（`ERROR` / `WARN` / `INFO`）。从命中行向下收集连续的非空堆栈块（最多 70 行），下一条新的日志记录会开始新条目；因此同一条 `attempted index` + `STACK TRACE` 不会被拆成两条。
- **MOD 反查**：对堆栈块同时匹配（1）有效文件相对路径及 `media/...` 后缀、basename、原始绝对路径片段；（2）模组 ID、名称、文件夹名、工坊号（带 ASCII 边界，避免把普通英文片段误当 ID）。一个栈帧命中多个覆盖同路径的模组时，会把它们都列为“可能相关”。
- 条目列表支持严重级别、规则分类和文本搜索；“仅已关联 MOD”可快速筛出能反查到安装项的错误。右侧显示完整堆栈、来源与行号；可复制完整堆栈，或“复制摘要”（当前筛选结果，含相关 MOD、最多预览 6 行堆栈/条）。双击条目也可复制堆栈；有相关项时“定位相关 MOD”切回模组页并选中第一个候选。
- 重新扫描会清空旧日志结果，防止旧日志关联到新的 MOD 集合；再次点“解析日志”即可刷新反查。日志匹配依赖规则，不对未列入规则的普通 LOG 行做告警。

## 导出与只读安全

| 导出物 | 默认文件名 | 说明 |
| --- | --- | --- |
| 服务端配置片段 | `server-settings-snippet.txt` | 恰好两行 `Mods=…`、`WorkshopItems=…`；`WorkshopItems` 按加载顺序去重工坊号。仅可复制或另存 `.txt`。 |
| Markdown 报告 | `pz-mod-report.md` | 人类可读：总览、加载顺序、两行配置（有效时）、每条诊断与详情、日志摘要、规则摘要。 |
| JSON 报告 | `pz-mod-report.json` | `pz-mod-manager-report/1` schema：完整堆栈、约束、文件哈希详情、忽略组、报告时间等。 |
| 当前规则 | `rules.json` | 把内存中的层 priority 与 manual_overrides 显式写出；保存到源文件同路径才清除“内存已修改”。 |
| 路径预设 | `pz-mod-manager-preset.json` | 工坊、本地目录、目标版本、日志位置；相对路径按预设文件所在目录解析。 |

只读安全是硬编码行为，不只是提示：

- 扫描只读；哈希、比对、拓扑排序、冲突检查、日志解析、导出重检与写盘都在 `TaskManager` 的 `QThreadPool` / `QRunnable` 中。
- 排序、勾选、拖拽、锁定、忽略、规则编辑都只更新内存预览。
- 写盘必须由你通过“保存…”文件对话框明确选路径；后台 Worker 在写盘前再次验证当前手动顺序和错误级诊断，不复用可能过期的界面预览。
- 导出拒绝写入任何已扫描 MOD 根目录 / 工坊目录 / 本地 mods 目录内；拒绝写入或覆盖 `.ini`、`console.txt`、`coop-console.txt`；不会写出完整服务端 INI，也不修改存档。写文件用同目录临时文件 + `os.replace` 原子替换；显式选择已有目标文件时才可能替换它。
- 报告即使排序无效也能显式导出，供排查；但报告中的 `server_config.available` 为 `false`，Markdown 中显示锁定而不会给出可粘贴的 `Mods=` 配置。
- 工具不联网、不上传路径/日志/内容；界面显示“本地只读 · 无网络请求”。

**导出就绪条件（统一口径）**：`core.exporter.server_export_blockers()` 是界面抽屉、后台分析、导出 Worker 与报告构建共用的唯一判定函数。排序硬约束全部通过，并且没有未忽略的 ERROR 级诊断（`CheckResult.error_count`）时，`Mods=` / `WorkshopItems=` 才可导出。`WARNING`（普通文件覆盖、仅发现重复安装目录）和 `INFO` 不会阻止导出。

- `CheckResult.error_count` / `warning_count` / `info_count` **只统计未忽略项**；`ignored_count` 统计全部已忽略项，另有 `ignored_error_count`、`ignored_warning_count`、`ignored_info_count`。JSON 中同时给出 `errors`（未忽略）、`blocking_errors`、`ignored`、`ignored_errors` 等字段，避免“把已忽略错误也算进阻断”的口径混淆。
- 在冲突页明确忽略一个 ERROR 诊断，会使其退出 `error_count`，从而在硬约束仍有效时同步放行抽屉与 Worker；忽略硬约束类错误（循环、缺前置、重复 ID 等）不会改变 `SortResult.ok=false`，因此始终不能导出。
- 界面上的总览状态、导出抽屉、底部统计、报告 `server_config.available` 与 Worker 拒绝日志都随同一个 `blockers` 列表变化：例如 `SortResult.ok=true` 但仍有互斥 ERROR 时，总览显示“仍有未忽略错误，导出锁定”，抽屉按钮禁用，Worker 同样拒绝；忽略该互斥 ERROR 后三处同时放行。报告构建即使被误传入旧 `config_text`，只要仍有未忽略错误就会清空配置文本并标记 `available=false`。

## 规则文件与默认值

原始规则的关键内容（保持未改动）：

| 层 id | priority | 典型关键词 / 路径 |
| --- | ---: | --- |
| `framework` | 10 | lib、api、framework、core、tsarslib…；`media/lua/shared/lib/`、`api/` |
| `compatibility_tools` | 20 | sorter、load order、fix、hotfix、b41、b42、debug、profiler… |
| `mechanics` | 30 | loot、spawn、sandbox、trait、profession、skill、zombie、ai、combat、ui、hud…；`distributions.lua`、`proceduraldistributions.lua` |
| `content` | 40 | gun、weapon、vehicle、item、food、recipe…；`media/scripts/`、`media/models_x/`、`textures/vehicles/` |
| `maps` | 50 | map、town、city、county、island、bunker、base…；`media/maps/` |
| `patches_and_translations` | 60 | cn、zh、chs、cht、chinese、translation、loc、patch、compat、override、汉化、补丁…；`translate/cn/`、`translate/ch/` |

`default_layer_id = content`。忽略文件名含 `mod.info`、图标/海报/预览 PNG、README、LICENSE、changelog、`.DS_Store`、`Thumbs.db`；忽略路径含 `media/lua/shared/translate/`、`media/sound/`、`media/textures/ui/`；高风险目录含服务端物品分发、地图与 `media/scripts/recipes|items`；日志规则为 4 条（Lua 运行时异常 / 脚本解析失败 / 缺失前置依赖 / 地图加载告警）。没有修改关键词、忽略列表或日志正则。

直接在文本编辑器改 `rules.json` 也可；重新启动程序（或把修改后的 JSON 通过 `--rules` 传入）即可加载。打包版可以把自定义 `rules.json` 放在 `PZModManager.exe` 同级目录，软件会优先读取它；删掉后自动回到 `_internal/rules.json`。非法 JSON、重复层、无效正则、`force_layer` 指向未知层都会让加载失败并给出具体错误，不会带病继续。

## 命令行参数

```text
python main.py
  --rules PATH            显式指定 rules.json（未指定时：冻结版先找 exe 同级，再回退内置规则）
  --workshop PATH         预填工坊目录
  --local PATH            预填本地 MOD 目录
  --version VERSION       目标版本（规范化后预填）
  --log-path PATH         预填日志文件或目录
  --auto-scan             加载后自动只读扫描；未提供路径时先自动探测
```

工坊不一定非要命名为 `108600` 才能扫描，但工坊号（`WorkshopItems=` 与日志反查）从相对路径首段或路径中的 `108600/<数字>` 推断，因此真实 Steam 路径应保持 `…\workshop\content\108600\<id>\…`。

## 代码结构

```text
pz_mod_manager/
├── main.py
├── rules.json
├── requirements.txt
├── .gitignore             # 忽略 .venv、dist、缓存、debug.log 等本地产物
├── core/
│   ├── __init__.py
│   ├── models.py          # RulesConfig、ModInfo、FileInfo、ConflictIssue、SortResult、LogIssue 等
│   ├── scanner.py         # 探测/扫描 108600 与本地 mods、mod.info、文件清单与 SHA-256、B42 选层
│   ├── checker.py         # 依赖、缺失/停用目标、手动覆盖、循环、互斥、覆盖、地图重叠
│   ├── sorter.py          # 硬约束图、分层评分、Kahn/最小堆、锁定下标、手动顺序验证
│   ├── log_parser.py      # 两条日志解析、堆栈分组、反查、摘要
│   └── exporter.py        # Mods=/WorkshopItems=、Markdown/JSON、rules、预设、只读保护、原子写
├── ui/
│   ├── __init__.py
│   ├── main_window.py     # 顶栏/路径栏/三页 Tab/悬浮导出抽屉/后台任务整合
│   ├── workers.py         # QRunnable + QThreadPool + TaskManager QueuedConnection 管道
│   └── widgets/
│       ├── mod_table.py   # QAbstractTableModel、拖拽 MIME、QStyledItemDelegate、锁定
│       ├── conflict_view.py
│       ├── log_view.py
│       ├── export_drawer.py
│       ├── rules_dialog.py
│       ├── source_bar.py
│       ├── mod_detail.py
│       └── theme.py       # 纯 Qt Style Sheet 主题
├── tests/
│   ├── generate_mock_mods.py  # 生成 valid / issues / b42 三类合成数据（含日志、相对路径预设）
│   ├── test_core.py
│   ├── test_gui.py
│   ├── test_main_entry.py     # 冻结规则优先级、Qt 参数、字体回退
│   ├── test_regression_checks.py
│   └── run_regression_checks.py  # 四项 Mock 回归命令行入口
├── sample_data/           # 已生成的演示数据
├── screenshots/           # Windows 原生 Qt 抓图
├── build/pz_mod_manager.spec
├── dist/PZModManager/     # 本地 onedir 构建产物（不入库；发布到 GitHub Releases）
├── dist/PZModManager-windows-x64.zip  # 本地发布 ZIP（不入库；发布到 GitHub Releases）
├── docs/ARCHITECTURE.md
├── docs/RELEASE_NOTES_v1.0.0.md  # v1.0.0 发布说明与校验值
└── docs/regression_results.json  # 最近一次 4/4 Mock 回归结果
```

核心模块不依赖 Qt，可独立导入；`ui/workers.py` 中所有函数都是后台线程入口。主线程只处理文件对话框、剪贴板、Signal 槽、模型更新与绘制。`main.py` 在冻结打包下优先读取 exe 同级的 `rules.json`，不存在时从 `_MEIPASS/rules.json`（onedir 即 `_internal/rules.json`）解析内置资源。

## 测试与构建

```powershell
# 全部测试（Windows 原生为主，GUI 测试使用 Qt offscreen 平台）
.\.venv\Scripts\python.exe -m pytest -q

# 也可以只用标准库 unittest
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v

# 四项 Mock 回归（可写入 docs/regression_results.json）
.\.venv\Scripts\python.exe tests\run_regression_checks.py --sample-dir sample_data --json-out docs\regression_results.json

# 重新构建 onedir 打包版（在工作目录用 PyInstaller）
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath dist --workpath build\_pyinstaller build\pz_mod_manager.spec
```

测试覆盖 **63 个用例**：在原有 52 项基础上新增冻结规则同级优先/内置回退、Qt 参数清理、跨平台字体回退、三类锁定失败的可读提示、忽略统计口径、`server_export_blockers` 在抽屉/总览/Worker/报告之间的对齐、重复 `mod_id` 的胜负与排名不确定提示、真实鼠标点击勾选只切换一次、锁定后“不立即重排/下次智能排序生效”提示、互斥 ERROR 忽略前后导出放行与阻断的端到端校验，以及四项 Mock 回归。

## Windows 打包版验收

- 旧版 onefile 在受限的 Windows 临时目录策略下，由 PyInstaller 引导器报 `Could not create temporary directory!`，应用代码当时尚未开始执行。现在 spec 已改为 **onedir**：`PZModManager.exe` 与 `_internal/` 一起分发，启动时无需解压到系统临时目录。
- **规则加载已在打包版实测**：在 `dist\PZModManager\rules.json` 放一份版本为 `1.0-external-priority-check`、framework priority=7 的临时外部规则后启动 EXE，界面 `rulesHint` 显示该外部版本并正常完成示例扫描；删除外部文件后再次启动，界面回退显示内置 `规则 v1.0`。临时外部规则已移除。
- 已在 Windows 原生桌面实际启动最终 `dist\PZModManager\PZModManager.exe`，通过打包界面的路径输入与“扫描并检查”按钮完成只读扫描：状态栏显示“扫描完成：发现 6 个 MOD，共 8 个待检文件。”，模组列表与详情面板均正常出现；关闭窗口后进程正常退出。
- **发布包清理**：已删除构建/启动验证残留的 `debug.log`；最终目录版 160 个文件、约 108.3 MB（exe 本体约 1.9 MB，其余为 `_internal` 中的 Qt/Python 运行库与内置 `rules.json`）；最终 ZIP 161 个条目、约 42.4 MB，CRC 校验通过。ZIP 与发布目录中均无 `debug.log`、`__pycache__`、`.pytest_cache`、测试、示例数据、截图、文档、spec 或 `.venv`。
- `debug.log` 是当前系统输入法（搜狗 IME）在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不参与运行；若你本机再次启动后它出现在 `dist\PZModManager\`，重新压缩前删除即可，不要把它当作发布文件。
- `build/pz_mod_manager.spec` 只定义 onedir 构建；不再分发会触发临时目录解压问题的 onefile exe。修改代码后按上面的 PyInstaller 命令重建，再整体分发 `dist/PZModManager/` 文件夹或重新压缩。

## 本轮定向修复摘要（2026-12-22）

1. **规则加载 / 启动**：`main.py` 新增 `default_rules_path()`，冻结版优先 exe 同级外部 `rules.json`，不存在才回退 `resource_root()/rules.json`；`--rules` 仍最高优先。新增 `qt_argv()` 只把程序名交给 `QApplication`、`pick_ui_font_family()` / `configure_application_font()` 做跨平台字体回退并更新帮助文字。
2. **锁定拓扑**：`_topological_auto` 的失败提示现在区分并详细说明“被锁定的模组尚未满足前置”“可立即加载的锁定模组被放在更后位置”“补齐前置的阻塞链涉及后续锁定模组”，列出具体模组、`require/loadModAfter/loadModBefore` 等边原因、锁定位置或尚未放置状态，并给出可解锁/可前移的候选。
3. **忽略、重复 ID 与导出一致性**：`CheckResult` 明确 active 计数与 ignored 错误/警告/提示计数；`core.exporter.server_export_blockers()` 统一服务端片段阻断口径，`workers.py`、界面总览/抽屉/底部状态、报告构建与导出 Worker 都使用它；重复 `mod_id` 同时启用时，排序提示、重复诊断、文件/地图覆盖诊断（`ranking_uncertain`）与卡片“排名不确定”徽标均明确说明覆盖胜负与排名不确定，忽略重复错误仍不能解锁导出。
4. **UI 交互与清理**：`ModTableDelegate.editorEvent()` 返回 `False`，启用勾选只由 `MainWindow._on_table_clicked → setData` 切换一次（真实 `QTest.mouseClick` 回归验证 `enabledChanged` 恰好一次）；锁定点击不启动分析、不立即重排，状态栏与新 Tooltip 明示“当前不会立即重排、下次智能排序才生效”；删除 `_on_scan_finished` 重复的 warnings/提示处理。
5. **打包与验收**：Mock 数据补充重复副本共享文件；四项回归全部通过（见下表与 [docs/regression_results.json](docs/regression_results.json)）；重建 onedir EXE 与 ZIP，清理 `debug.log` 并核验发布目录/ZIP 无冗余文件。

| 回归项（Mock 数据） | 结果 | 关键证据 |
| --- | --- | --- |
| 循环依赖 | PASS | `issues/LoopAlpha ↔ LoopBeta`，`CIRCULAR_DEPENDENCY` / ERROR，`SortResult.ok=false` |
| 缺必需前置 | PASS | `NeedsMissing require CoreNotInstalled`，`MISSING_REQUIRE` / ERROR，排序信息包含缺前置 |
| 高风险文件覆盖 + `translate/` 不误报 | PASS | `issues` 的 `media/lua/server/items/distributions.lua` 报 ERROR（ConflictCoreA / NeedsMissing / ConflictCoreB）；`valid` 的 3 个模组共享原始翻译路径，但待检清单 0、翻译类 FILE_OVERWRITE 0 |
| 锁定后智能排序 | PASS | 手动把 ChineseAlt 移到 MapExpansion 前；锁定 ChineseAlt 后智能排序保持其在第 4 位（`locked_ids=['ChineseAlt']`）；解锁后恢复 MapExpansion → ChineseAlt |

完整测试命令结果以本轮输出为准：`pytest -q` → **63 passed**；`tests/run_regression_checks.py` → **4/4 PASS**。

## 已知边界

- 工具做静态扫描与规则推理，不启动游戏、不模拟 PZ 运行时；同名脚本定义语义、版本兼容范围（`versionMin/versionMax`）等更细的运行时行为不在本次规则范围内。
- 文件覆盖只比较 `check_extensions` 中、且未被忽略规则排除的文件；图片/音频等由规则明确排除。报告中的文件哈希仅对参与检查的文件计算。
- 地图单元识别基于 `.lotheader` 同名；如果地图只提供其他格式或单元格坐标命名非常规，仍会通过目录名重叠检查发现同地图目录共用。
- 日志反查是“可能相关”的静态启发式，不执行 Lua；同一路径被多个 MOD 覆盖时会列出所有候选，路径只有 basename 时也可能出现多候选。没有安装清单时只分类、不强猜关联。
- 自动探测只读本机常见 Steam 路径与 `libraryfolders.vdf`；非标准安装位置请用“浏览…”或路径预设显式指定。
- 当前不会把界面会话状态（上次路径、忽略组）跨启动持久化；持久化预设 / 规则均为显式 JSON 保存。源 `rules.json` 不会被自动覆盖。

---

PZ Mod Manager 1.0.0 · PySide6 · 全程本地离线



你都看到这了，证明你也不简单。该软件是由Gemini建工，大肥鱼实施所完成的。有BUG建议直接问肥鱼。
