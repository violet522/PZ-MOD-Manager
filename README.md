# PZ Mod Manager

面向《僵尸毁灭工程》（Project Zomboid）的本地桌面工具：**MOD 冲突检查、依赖校验、智能分层排序、`console.txt` / `coop-console.txt` 报错解析、服务端配置片段导出、单机纯 ID 清单与 `default.txt` 备份导出、存档/参考清单 Diff、统一状态快照（启用/禁用 + 排序 + 锁定）与自动恢复、游戏版本自动读取**。仅使用 Python 3.10+ 与 PySide6（QtWidgets / QtCore / QtGui），没有 tkinter、PyQt、WebView 或网络请求。

![模组与加载顺序](screenshots/01-mods-and-order.png)

> 排序是建议，不是保证。修改加载顺序或规则前，请先备份存档、MOD 与服务端配置。本工具不会代你修改游戏文件。

GitHub 仓库：<https://github.com/violet522/PZ-MOD-Manager>

## 下载发布版（GitHub Releases）

- [最新发布](https://github.com/violet522/PZ-MOD-Manager/releases/latest) · [v1.8.0 发布页](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.8.0)
- **推荐**：[PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.8.0/PZModManager-windows-x64.zip)（约 **22.7 MB**，已精简）。下载后**完整解压**，双击 `PZModManager\PZModManager.exe`；必须保留同级 `_internal` 文件夹。
- [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.8.0/PZModManager.exe)（约 1.9 MB）：仅用于更新已经解压的目录版主程序，**不能单独运行**；替换 EXE 后请保留原有 `_internal`。
- [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.8.0/SHA256SUMS.txt)：发布资产校验值。PowerShell 可用 `Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256` 本地核对。
- 发布资产附在 GitHub Release 中，不提交到 Git 历史；`dist/`、`.venv/`、缓存与临时日志已写入 `.gitignore`，请勿从源码仓库直接寻找可执行文件。

本版本发布说明见 [docs/RELEASE_NOTES_v1.8.0.md](docs/RELEASE_NOTES_v1.8.0.md)；v1.7.1 便携版打包/冒烟记录见 [docs/SMOKE_TEST_v1.7.1.md](docs/SMOKE_TEST_v1.7.1.md)；历史版本见 [v1.7.1](docs/RELEASE_NOTES_v1.7.1.md)、[v1.7.0](docs/RELEASE_NOTES_v1.7.0.md)、[v1.6.1](docs/RELEASE_NOTES_v1.6.1.md)、[v1.6.0](docs/RELEASE_NOTES_v1.6.0.md)、[v1.5.0](docs/RELEASE_NOTES_v1.5.0.md)、[v1.4.0](docs/RELEASE_NOTES_v1.4.0.md)、[v1.3.0](docs/RELEASE_NOTES_v1.3.0.md)、[v1.2.0](docs/RELEASE_NOTES_v1.2.0.md)、[v1.1.0](docs/RELEASE_NOTES_v1.1.0.md) 与 [v1.0.0](docs/RELEASE_NOTES_v1.0.0.md)。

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

1. 顶部“工坊目录”填 Steam `steamapps\workshop\content\108600`，“本地 MOD 目录”填 `C:\Users\<你>\Zomboid\mods`；也可以点“自动探测”或“路径预设 ▾”。启动与自动探测会只读识别本机游戏版本并填入目标版本，除非你通过 CLI `--version` 显式指定。
2. 确认目标版本（可输入任意 `41.x` / `42.x`，内置 `42.13.1` / `42.0.0` / `41.78.16` 快捷值；自动识别失败时提示“未自动识别版本，请手动确认”），点 **扫描并检查**（`Ctrl+Enter`）。
3. 在 **模组与排序** 页查看顺序、勾选/停用、拖动启用行、切换“锁定”、点“智能排序”；可用“保存状态”另存统一状态快照，“载入状态”从快照恢复启用/禁用、顺序与锁定并重新校验硬约束。程序默认把状态自动保存为同级 `last_state.json`，下次扫描自动做增量合并（新增 MOD 默认未启用，已移除 MOD 跳过）。选中任一行可在右侧看硬约束与分层依据。
4. 在 **冲突诊断** 页按 ERROR / WARNING / INFO 筛选或搜索；可“忽略此项”或“定位 MOD”。
5. 在 **日志诊断** 页选择 Zomboid 目录（或其下的 `logs`）或单个日志文件，点“解析日志”，选中的报错会展示完整堆栈与可能相关的 MOD。
6. 顶部 **导出中心**（`Ctrl+E`）打开右侧抽屉（可滚动）：复制服务端片段、导出单机纯 ID 清单（换行 / `;` / `,`）、**导出 `default.txt` 备份副本**（仅另存为）、打开“对比现有清单 / 存档…”，或显式导出 Markdown / JSON 报告与规则文件。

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
| **单机纯 ID 清单（可滚动导出抽屉）** | **参考清单 / 存档 Diff 弹窗** |
| ![单机纯 ID 清单](screenshots/07-singleplayer-manifest.png) | ![清单对比](screenshots/09-diff-dialog.png) |
| **保存/载入状态按钮 + 自动识别游戏版本** | |
| ![排序快照与自动版本](screenshots/10-order-snapshot-and-version.png) | |

截图是在 Windows 原生平台用 Qt 直接抓取的，不是浏览器或 WebView。

## 规则：严格以 `rules.json` 为准

项目根目录的 [rules.json](rules.json) 与用户提供的规则逐字节一致（SHA-256：`F3A20B523F61385AD14B18A21834FEF62205FFD3FF9A9E7B19545495AF9A408B`）。规则解释器会校验层 id 唯一、默认层存在、优先级为数字、日志正则可编译、`force_layer` 引用真实层，并规范化手动覆盖写法。

规则文件的加载优先级（`main.py`）：

1. 显式 `--rules PATH`（最高）。
2. **冻结打包版**：优先读取可执行文件同级目录的 `rules.json`，方便直接替换外部规则与白名单；该文件不存在才回退到 `resource_root() / "rules.json"`（onedir 即 `_internal/rules.json`，onefile 即 `_MEIPASS/rules.json`）。
3. **源码运行**：默认读取项目根目录的 `rules.json`。

外部规则与内置规则共用同一套校验；即使外部文件存在但非法，也会直接报告规则错误而不会静默回退到旧规则。`QApplication` 只接收程序名（业务参数由 argparse 处理，不透传），UI 字体会按 Windows / macOS / Linux 候选顺序回退到已安装字体（如 Microsoft YaHei UI → Segoe UI → PingFang SC → Noto Sans CJK SC → DejaVu Sans）。

### 硬前置与条件顺序约束（优先于分层权重）

排序的严格优先级：

```text
require（硬前置；缺失/未启用 → ERROR 阻断）
        ↓
条件顺序约束（仅声明方与目标均启用时生效，加入拓扑边）
  loadModAfter / loadModBefore
  manual_overrides.force_after / force_before
  optional_after / optional_before / after_if_present / optional_constraints
        ↓
manual_overrides.force_layer（硬分层覆盖） → layers[].priority（数值越小越早）
        ↓
同层按显示名、ID 稳定字典序
```

- `A require B`：**硬前置**。B 必须先于 A；B 不存在或已安装但未启用 → `MISSING_REQUIRE` / `DISABLED_REQUIRE` 的 `ERROR`，`SortResult.ok=false`，排序与导出阻断。
- `A loadModAfter B` / `A loadModBefore B`：**条件顺序约束（默认行为）**。仅当 A 与 B 都在当前已启用集合中时加入排序边（B 先于 A / A 先于 B）；若任一方未安装或未启用，跳过该约束，不报 ERROR、不阻断排序与导出，仅记录 `INFO` 诊断（`SKIPPED_OPTIONAL_RULE`）并计入 `skipped_optional_rules`。旧规则中只表达 before/after 的字段按此语义处理。
- `manual_overrides.force_after` / `force_before`：旧字段保留，按同样的**条件顺序约束**处理（双方启用 → 严格生效；目标/声明方缺失或未启用 → 仅 INFO 跳过）。`force_layer` 仍是硬覆盖（目标未启用/层未定义 → ERROR）。
- `incompatible`：显式互斥；两个已启用模组互斥时形成 ERROR 诊断，并在处理/明确忽略前不允许导出 `Mods=`。
- 环：包括 `require` 与**已生效**的条件顺序边（双方启用）混合形成的环；`SortResult.ok=false`，绝不输出可执行配置。任一方未启用的条件边不参与建图，因此不会制造假环。
- 可选/条件顺序约束同时记录在 `SortResult.skipped_optional_rules`、`CheckResult.skipped_optional_rules`（并作为 INFO 冲突诊断显示在“冲突诊断”页），方便排查；状态栏温和显示“已跳过 N 条未安装/未启用可选 MOD 的约束”。

`rules.json` 支持显式可选顺序规则（均为可选，不影响旧文件解析；旧 `force_after`/`force_before` 仍兼容）：

```json
{
  "optional_after": { "MainWeapon": ["OptionalPatch"] },
  "optional_before": { "OptionalAddon": ["MainWeapon"] }
}
```

- 值接受对象映射 `{ "声明方": ["目标", ...] }` 或成对数组 `[["声明方", "目标"], ...]`；键与目标不区分大小写。
- 也支持别名 `after_if_present` / `before_if_present`（顶层或 `manual_overrides` 内）、`optional` 对象（`{"after_if_present": {...}, "before_if_present": {...}}` 或直接 `{声明方: [目标...]}`，后者视为可选 after），以及 `optional_constraints` / `optional_rules`：
  - `{"mod_id": "MainWeapon", "after": ["OptionalPatch"], "before": ["Other"]}`；
  - `{"after_if_present": {"MainWeapon": ["OptionalPatch"]}}`；
  - `{"owner": "OptionalAddon", "target": "MainWeapon", "relation": "before"}`。
- 这些规则同样只在声明方与目标均启用时加入拓扑边；任一方未安装/未启用仅 INFO 跳过。

`manual_overrides` 的规范写法：

```json
{
  "force_layer": { "WeaponPack": "patches_and_translations" },
  "force_after": { "ChineseAlt": ["MechanicsTweaks"] },
  "force_before": { "CoreFramework": ["WeaponPack"] }
}
```

- `force_layer`：`{ "模组ID": "层ID" }`。只改权重，**不能**让模组越过 `require` 等硬前置。
- `force_after`：`{ "模组ID": ["必须先加载的模组ID", ...] }`；双方启用时严格；缺失/未启用仅 INFO 跳过。
- `force_before`：`{ "模组ID": ["必须后加载的模组ID", ...] }`；同上。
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

- **智能排序**：在硬前置（`require`）与**已生效的条件顺序约束**（双方均启用的 before/after）图上运行 Kahn 拓扑排序；无可用约束时用最小堆按键 `(层 priority, 显示名, ID)` 选择。硬前置缺失/未启用、已生效约束成环等使 `ok=false`，此时仍给出可展示的预览顺序，但导出已锁定。未安装/未启用可选 MOD 的条件约束不进入图，仅记录 INFO 与 `skipped_optional_rules`，不阻断。
- **拖拽手动排序**：拖动启用行后不重新按权重排，而是调用 `validate_manual_order` 检查当前拖出的顺序是否仍满足硬前置与已生效条件顺序约束。违反时仍保留预览并把错误写入诊断；排序和导出均无效，直到修正或点“智能排序”。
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
| 单机纯 ID 清单 | `singleplayer-mods-newline.txt` / `singleplayer-mods-semicolon.txt` / `singleplayer-mods-comma.txt` | 只含已启用且排好序的 `mod_id`（先加载的在前）；支持换行（每行一个）、分号 `;`、逗号 `,`；可复制到剪贴板或显式另存 `.txt`。 |
| `default.txt` 备份副本 | `default-backup.txt` | 按单机 `Zomboid/mods/default.txt` 标准结构生成 `VERSION = 1,`、`mods { mod = … }`、`maps { map = … }`；仅通过“另存为”保存到自定义位置，不覆盖游戏目录的原始 `default.txt`。 |
| Markdown 报告 | `pz-mod-report.md` | 人类可读：总览、加载顺序、两行配置（有效时）、每条诊断与详情、日志摘要、规则摘要。 |
| JSON 报告 | `pz-mod-report.json` | `pz-mod-manager-report/1` schema：完整堆栈、约束、文件哈希详情、忽略组、报告时间等。 |
| 当前规则 | `rules.json` | 把内存中的层 priority 与 manual_overrides 显式写出；保存到源文件同路径才清除“内存已修改”。 |
| 路径预设 | `pz-mod-manager-preset.json` | 工坊、本地目录、目标版本、日志位置；相对路径按预设文件所在目录解析。 |
| 统一状态快照 | `pz-mod-state.json` | `pz-mod-state/1` schema：目标版本、启用/禁用 `mod_id`、锁定项与忽略诊断 `group_key`；用于手动保存多套方案。自动状态另存为程序同级 `last_state.json`。 |

只读安全是硬编码行为，不只是提示：

- 扫描只读；哈希、比对、拓扑排序、冲突检查、日志解析、导出重检与写盘都在 `TaskManager` 的 `QThreadPool` / `QRunnable` 中。
- 排序、勾选、拖拽、锁定、忽略、规则编辑都只更新内存预览。
- 写盘必须由你通过“保存…”文件对话框明确选路径；后台 Worker 在写盘前再次验证当前手动顺序和错误级诊断，不复用可能过期的界面预览。
- 导出拒绝写入任何已扫描 MOD 根目录 / 工坊目录 / 本地 mods 目录内；拒绝写入或覆盖 `.ini`、`console.txt`、`coop-console.txt`；**`default.txt` 备份导出还额外拒绝目标路径以 `Zomboid/mods/default.txt` 结尾**（无论位于哪个盘符或用户目录）；不会写出完整服务端 INI，也不修改存档。写文件用同目录临时文件 + `os.replace` 原子替换；显式选择已有目标文件时才可能替换它。
- 报告即使排序无效也能显式导出，供排查；但报告中的 `server_config.available` 为 `false`，Markdown 中显示锁定而不会给出可粘贴的 `Mods=` 配置。
- 工具不联网、不上传路径/日志/内容；界面显示“本地只读 · 无网络请求”。

**导出就绪条件（统一口径）**：`core.exporter.order_export_blockers()` 是所有“可执行加载顺序”导出（服务端片段、单机纯 ID 清单、`default.txt` 备份副本与参考清单 Diff 入口）的共同阻断口径；`server_export_blockers()` 在它之上仅追加“是否已生成片段”的检查。界面抽屉、后台分析、导出 Worker 与报告构建都调用同一口径：`sort_result.ok == True` 并且没有未忽略的 ERROR 级诊断（`CheckResult.error_count`）时才允许导出。`WARNING`（普通文件覆盖、仅发现重复安装目录）和 `INFO`（包括 `SKIPPED_OPTIONAL_RULE` 可选约束跳过）不会阻止导出。循环依赖、缺硬前置、停用必需前置、重复 `mod_id`、已生效条件顺序被违反或任何阻断性未忽略 ERROR 都会让纯 ID 清单、`default.txt` 备份副本与服务端片段一起锁定。

- `CheckResult.error_count` / `warning_count` / `info_count` **只统计未忽略项**；`ignored_count` 统计全部已忽略项，另有 `ignored_error_count`、`ignored_warning_count`、`ignored_info_count`。JSON 中同时给出 `errors`（未忽略）、`blocking_errors`、`ignored`、`ignored_errors` 等字段，避免“把已忽略错误也算进阻断”的口径混淆。
- 在冲突页明确忽略一个 ERROR 诊断，会使其退出 `error_count`，从而在硬约束仍有效时同步放行抽屉与 Worker；忽略硬约束类错误（循环、缺前置、重复 ID 等）不会改变 `SortResult.ok=false`，因此始终不能导出。
- 界面上的总览状态、导出抽屉、底部统计、报告 `server_config.available` 与 Worker 拒绝日志都随同一个 `blockers` 列表变化：例如 `SortResult.ok=true` 但仍有互斥 ERROR 时，总览显示“仍有未忽略错误，导出锁定”，抽屉按钮禁用，Worker 同样拒绝；忽略该互斥 ERROR 后三处同时放行。报告构建即使被误传入旧 `config_text`，只要仍有未忽略错误就会清空配置文本并标记 `available=false`。
- 单机清单的 `manifest_available`、导出抽屉里的复制/保存/`default.txt` 备份/Diff 按钮与 `export_task(kind="manifest"|"default_backup")` 的 Worker 重检也使用 `order_export_blockers()`；界面被绕过时 Worker 仍会在写盘前抛出 `ExportBlockedError`。

## 单机纯 ID 清单与参考清单 Diff（v1.1.0）

### 单机纯 ID 清单

- 在导出中心“单机纯 ID 清单”区域选择格式：
  - **换行**：每行一个 `mod_id`，文件末尾含一个换行；剪贴板为 `\n` 连接的纯 ID。
  - **分号**：`ModA;ModB;ModC`；复制或保存 `.txt` 均为纯 ID 单行（写盘时补文件结尾换行）。
  - **逗号**：`ModA,ModB,ModC`；同样可复制或保存。
- 顺序严格取自当前 **`SortResult.order`**（先加载的在前），与已启用的排序预览完全一致；不包含 `Mods=`、`WorkshopItems=`、工坊号或注释。未启用/不可用模组不会进入清单。
- 保存/复制前必须通过 `order_export_blockers()`：界面的复制/保存按钮与 Diff 按钮会一起禁用并显示具体原因；Worker 写出前会再次验证当前手动顺序、硬约束与错误级诊断，并继续受只读目标保护（拒绝 `.ini`、实时日志文件名与 MOD 根目录内部）。保存成功后抽屉底部显示完整路径、所选格式与“仅含 `mod_id`”提示；复制只写剪贴板，不创建任何文件。
- 空清单（没有任何启用排序项且无阻断）会生成空文本/空文件，界面以占位提示说明。

### 参考清单 / 存档 Diff（只读）

- 入口：导出抽屉“报告、规则与现有清单对比”区域中的 **“对比现有清单 / 存档…”** 按钮（仅在当前 `order_export_blockers()` 为空时可用；排序无效或仍有阻断 ERROR 时会先提示先处理，而不会用无效预览顺序误导对比）。
- 支持手动选择参考文件（不修改、不覆盖，仅 `load_reference_file()` 在后台读取）：
  - 之前的 `pz-mod-report.json`：优先读 `load_order[].mod_id`，其次 `sort.order`；无法识别时给出明确错误。
  - 纯 ID 清单 `.txt`：支持换行、分号或逗号分隔；`#` / `//` 开头的注释行忽略；重复 ID 仅保留首次出现并显示警告。
  - 只读的存档/预设/服务端 `.ini`：读取最后一个 `Mods=...` 行（大小写不敏感，值可为 `;` 或 `,` 分隔）；未找到 `Mods=` 时报告解析失败，不会写回或“修复”该文件。
  - 也支持简单 JSON 顺序数组或 `{"order":[...]}` / `{"mod_ids":[...]}` / `{"mods":[{"mod_id":...}]}`（`mods` 中 `enabled=false` 的项跳过）。
- 解析与对比通过 `TaskManager` 的 `diff_task`（`QThreadPool` / `QRunnable`）执行；完成后打开非模态 **清单对比结果** 弹窗，显示：
  - **新增 MOD**：当前有、参考没有（按当前顺序）；
  - **缺失 / 移除 MOD**：参考有、当前没有（按参考顺序）；
  - **顺序变化**：双方都有但相对加载先后改变的项。以“双方共有 MOD 的相对位次”判断，避免新增/移除导致所有后续项的绝对下标变化而产生噪声；同时列出完整清单位置参考第 n 位 → 当前第 m 位，便于核对。例：参考 `[Core, Map, Weapon, Mechanics, ChineseWeapons, LegacyOld]`，当前 `[Core, Weapon, Mechanics, Map, ChineseAlt, ChineseWeapons]` → 新增 `ChineseAlt`、移除 `LegacyOld`、顺序变化 `WeaponPack / MechanicsTweaks / MapExpansion`。
- 弹窗内“复制 Markdown 摘要”一键复制到剪贴板（不写文件）；摘要包含参考文件名/格式/数量/三类差异与说明。参考文件仅只读打开，不写入、不更新 mtime；工具也不写回游戏存档或 `.ini`。

## `default.txt` 单机 MOD 清单备份（v1.2.0）

- 导出中心“单机纯 ID 清单”区域新增 **“导出 default.txt 备份副本…”** 按钮（与复制/保存/Diff 受同一个 `order_export_blockers()` 门禁控制）。点击后**只弹出“另存为”**，默认文件名 `default-backup.txt`，起始位置是用户文档目录，而不是游戏目录；未确认路径前不写任何文件。
- 生成内容遵循《僵尸毁灭工程》单机 `Zomboid/mods/default.txt` 的标准结构（缩进 4 空格，文件结尾换行）：

  ```text
  VERSION = 1,

  mods
  {
      mod = CoreFramework,
      mod = WeaponPack,
      mod = MechanicsTweaks,
      mod = MapExpansion,
      mod = ChineseAlt,
      mod = ChineseWeapons,
  }

  maps
  {
      map = OverTheRiver,
  }
  ```

  - `mods` 条目按当前 `SortResult.order`（先加载的在前），只含已启用且排好序的 `mod_id`；
  - `maps` 条目按同一加载顺序，从这些启用 MOD 的有效层路径中收集 `media/maps/<文件夹>` 并大小写不敏感去重（例：`sample_data/valid` 的 `MapExpansion/media/maps/OverTheRiver` → `map = OverTheRiver,`）；不凭空加入原版地图，也不读取或猜测旧 `mapOrder`；
  - 空 `maps` 仍保留标准 `maps { }` 区块；没有任何启用 MOD 时生成空 `mods` / `maps` 区块。
- **只读原则与路径保护**：
  - 仅显式另存，绝不默认写入 `%userprofile%\Zomboid\mods\default.txt`。
  - 即使用户在另存为对话框里手动选中了游戏原始路径，`core.exporter.export_default_backup()` 也拒绝写入任何以 `Zomboid/mods/default.txt` 结尾的目标，并提示改存到桌面或独立备份目录（防止误覆盖游戏原始启用列表）；检查发生在任何文件创建/替换之前。
  - 继续使用 `ensure_safe_destination()`：拒绝 `.ini`、`console.txt`、`coop-console.txt` 与已扫描 MOD/工坊/本地 mods 目录；仍使用临时文件 + `os.replace` 原子写入。
  - 保存成功后抽屉底部显示完整保存路径、结构提示与“未写入或覆盖游戏目录中的 default.txt”说明。
- 校验口径与 `Mods=` 完全一致：硬约束失败（循环依赖、缺前置等）或仍有未忽略的阻断性 ERROR 时，按钮禁用；直接调用导出入口会在弹出另存为之前显示阻断原因，Worker 还会重检并在写盘前拒绝。明确忽略互斥 ERROR 且硬约束有效后可正常导出。

## 统一状态快照、自动恢复与版本读取（v1.4.0）

### 统一状态快照（启用 / 禁用 + 顺序 + 锁定 + 忽略）

- 顶部工具栏、路径预设旁保留 **“保存状态”** / **“载入状态”** 按钮（原“保存排序/载入排序”升级而来；扫描分析完成前禁用；不改变路径预设 schema），手动保存默认文件名 `pz-mod-state.json`。
- 快照 schema 为 `pz-mod-state/1`，保存内容严格包含：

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

  - `enabled_mod_ids`：已启用模组，按当前界面顺序（先加载的在前）；
  - `disabled_mod_ids`：明确禁用的已扫描可启用模组，按当前界面禁用区顺序；**新安装但尚未记录的 MOD 不在此列表**，只在增量合并时识别为“新 MOD”并默认未启用、追加到禁用区底部；
  - `locked_mod_ids`：被锁定且在启用列表中的 `mod_id`，按界面顺序；
  - `ignored_keys`：当前已忽略诊断的 `group_key` 列表（无则空数组）；
  - `target_version`：保存时顶栏的目标版本（经 `normalize_version_text()` 规范化）。
- **增量合并**（手动“载入状态”与每次重新扫描自动套用同一逻辑）：
  - 快照已记录的启用/禁用 MOD 按 `mod_id` 大小写不敏感匹配（同 ID 多副本按出现次数逐个占用），恢复启用/禁用状态、**启用区与禁用区的相对顺序**以及锁定状态；然后触发后台 `reanalysis_task(mode="manual", base_order_uids=快照启用顺序, locked_uids=锁定项)` 重新校验硬约束。
  - **新发现的 MOD**（当前有、快照没有）：默认设为未启用，不改动/不清空原有启用区与禁用区顺序，并**追加到表格禁用区底部**；状态栏显示“**检测到 N 个新 MOD，已保留原有排序与启用状态**（默认未启用）：…”；新 MOD 会进入之后的自动保存 `disabled_mod_ids`。
  - 用户主动禁用的 MOD 同样追加到禁用区底部；重新启用时从禁用区移除并追加到启用区末尾。
  - **已移除的 MOD**（快照有、当前没有）：跳过并在状态栏提示数量与名称“已跳过 N 个已移除或不可用的 MOD：…”；不报错崩溃，其余项继续恢复。
  - 若快照顺序违反当前硬约束，保留快照顺序但明确显示硬约束错误并锁定导出；快照本身不替代校验。载入旧版 v1.3.0 `pz-mod-order/1`（没有 `disabled_mod_ids`）仍兼容：未在旧快照启用列表里的当前 MOD 视为新 MOD 默认未启用。
  - 目标版本不同：不修改当前目标版本，但警告并提示核对硬约束/B42 分层；锁定项不在启用列表等异常会温和提示并忽略。
- 只读：手动保存/载入只经显式文件对话框，写出在后台 Worker（`ensure_safe_destination()` + 原子写，拒绝 `.ini`、实时日志文件名与 MOD/工坊/本地 mods 根目录），不修改游戏本体、存档或路径预设；载入只读取快照。

### 自动保存与启动后自动恢复（默认开启）

- 默认把当前状态自动写到**程序同级 `last_state.json`**：源码运行为项目根目录，打包版为 `PZModManager.exe` 同级目录（不会写到游戏 `Zomboid`、MOD 或存档目录）。该文件写入 `.gitignore`，也不随 ZIP 分发；不保存路径/日志内容，只保存上述状态字段。
- 自动写入时机：用户修改启用/禁用、拖拽排序、锁定/解锁、忽略诊断后，以及每次分析完成与正常退出时；全部经 `TaskManager` 后台 `state_autosave` Worker 原子写入并合并高频写入（只落最新状态，不阻塞主线程）。正常退出时由后台 Worker 完成最终写入后关闭（`closeEvent` 短暂等待，不在主线程直接做磁盘 I/O）。
- 下次启动或重新扫描完成后，自动读取 `last_state.json` 并按上述**增量合并**逻辑套用：已有 MOD 恢复状态/顺序/锁定/忽略；新增 MOD 默认未启用并提示；已移除 MOD 跳过并提示。首次运行没有 `last_state.json` 时会按默认分析结果建立基线状态。
- 无上次状态/状态文件损坏/无法读取：不弹错误框；未找到时按默认顺序继续，损坏或无法读取时在状态栏温和提示后按默认顺序继续。
- 多套整合包仍用手动“保存状态/载入状态”管理不同 JSON（默认 `pz-mod-state.json`）；手动载入后的合并结果也会自动写回 `last_state.json`。
- CLI：`--no-auto-state` 关闭自动读取/保存；`--state-file PATH` 指定其他自动状态文件（默认程序同级 `last_state.json`）。

### 自动读取游戏版本号

- 程序启动（`bootstrap_task`）与点击 **“自动探测”** 时，在后台只读调用 `autodetect_game_directories()` → `autodetect_game_version()`，支持：

  1. **安装目录版本标识**：Steam 游戏安装目录（`steamapps/common/ProjectZomboid`）的 `version.txt` / `version` / `gameversion.txt` / `game-version.txt` / `buildversion.txt` / `ProjectZomboid64.json` / `ProjectZomboid.json`，以及用户 `Zomboid/version.txt`（B42 常见）；
  2. **启动日志头部**：用户 Zomboid 目录（含 `Logs`）或用户当前日志输入框指定的 `console.txt` / `coop-console.txt`，只读取头部（最多 128 KB）；识别 `version=41.78.16 demo=false`、`version=42.13.1`、`version = b42.13.1` 等常见格式，忽略 Java 版本/构建号等无关数字；
  3. **Steam `appmanifest_108600.acf`**：仅辅助——用 `installdir` 定位安装目录，或读取其中显式的 `version` / `gameversion` / `game_version` / `buildversion` 字段；**不把 `buildid` 当作游戏版本**，解析不到就静默跳过。

  - 所有候选都经 `normalize_version_text()` 校验并只接受 40–42 主版本；失败静默回退到当前默认目标版本，不弹窗；目标版本提示变为“未自动识别版本，请手动确认”，状态栏说明“未自动识别游戏版本，请手动确认目标版本”。
  - 若未通过 CLI `--version` 显式指定版本，启动自动识别成功时直接把版本填入目标版本下拉框，提示与状态栏显示来源；点击“自动探测”同样会更新版本输入框。
  - 若 CLI 给了 `--version`，则始终保留该版本，不被自动识别覆盖（状态栏注明“保留 --version 指定的目标版本”）。
  - 读取顺序（找到即返回）：显式日志输入框 → 用户 `Zomboid/version.txt` → 用户日志头部 → 安装目录标记 → appmanifest 显式字段；全程只读、失败不抛错。

## Steam 多盘符库与工坊 108600 探测（v1.6.0）

- Windows 下 Steam 本体在 C 盘、`108600` 工坊目录位于 D/E/F 等副盘时，自动探测会按以下只读流程寻找工坊目录：

  1. **Steam 根目录候选（按优先级去重并规范化）**：
     - 注册表 `HKCU\Software\Valve\Steam\SteamPath`、`HKLM\SOFTWARE\WOW6432Node\Valve\Steam\InstallPath`、`HKLM\SOFTWARE\Valve\Steam\InstallPath`；
     - 常见默认路径：`ProgramFiles(x86)/Steam`、`ProgramFiles/Steam`、`C:\Program Files (x86)\Steam`、`C:\Program Files\Steam`、`C:\Steam`；
     - 兼容原有用户目录 Steam 根（`.steam/steam`、`.local/share/Steam`、`Library/Application Support/Steam`、`~/Steam`）。
     注册表异常/无权限会安全吞掉并继续后续来源。

  2. **健壮解析 `libraryfolders.vdf`**：读取各候选根的 `steamapps/libraryfolders.vdf`（并兼容 `config/` 与根目录旧位置），UTF-8 `errors="ignore"`；同时支持：
     - 新版块 `"1" { "path" "D:\\SteamLibrary" "apps" { "108600" "..." } }`；
     - 旧版数字键映射 `"1" "D:\\SteamLibrary"`。
     双反斜杠 `\\` 会正确还原为单 `\`；若某库的 `apps` 含 `"108600"`，该库排在高优先级；**即使 `apps` 没有 108600，也仍会检查该库下的真实工坊目录**。

  3. **候选库遍历**：对每个 Steam 根与 VDF 库检查 `<lib>/steamapps/workshop/content/108600`；仅当目录存在且含**非空子目录或文件**时才为有效工坊目录（空目录或只含空子目录的残留会被跳过）。所有候选按规范化路径去重。

  4. **盘符轻量遍历兜底**：若注册表/VDF 缺失、损坏，或上述库候选均无有效目录，则仅检查已挂载且可访问的 C:–Z: 盘符顶层（`GetLogicalDrives()` 获取已挂载盘符，失败才回退逐盘 `Path.exists()`；**不做任何递归搜索**），依次检查：
     - `<drive>\SteamLibrary\steamapps\workshop\content\108600`
     - `<drive>\Steam\steamapps\workshop\content\108600`
     - `<drive>\Games\Steam\steamapps\workshop\content\108600`
     - `<drive>\Games\SteamLibrary\steamapps\workshop\content\108600`
     - `<drive>\Program Files (x86)\Steam\steamapps\workshop\content\108600`
     - `<drive>\Program Files\Steam\steamapps\workshop\content\108600`
     - 可选：`<drive>\steamapps\workshop\content\108600`（盘符根本身就是内容根）
     遍历中遇到 `PermissionError` / `OSError`（光驱未就绪、无权限、断开的网络盘/移动盘等）静默跳过该候选，不崩溃、不弹窗。
     候选统一按规范化大小写/分隔符去重；C 盘空残留、D 盘真实目录时跳过 C 并命中 D。

  5. **优先级与多个命中**：所有有效（非空）候选都评估并记录；优先返回**直接子目录数量最多**的候选（并列时依次比较文件数、`apps` 是否含 108600、发现顺序）。`matches` 按相同顺序列出全部非空命中及 `selected` 标记，`candidates` 保留每个候选的 `exists`/`nonempty`/`subdir_count`/`file_count`/`error` 等只读检查结果，便于排查或让用户确认。

- **可观测性**：`detect_steam_workshop()` 返回 `source`（`registry` / `libraryfolders.vdf` / `drive_fallback` / `default-steam-root` / `home-steam-root` / `not-found`）、`source_detail`、`steam_root`、`vdf_path`、`subdir_count`、`matches` 与 `candidates` 检查记录；`autodetect_game_directories()` 把 `workshop_source` / `workshop_detail` / `workshop_vdf` / `steam_root` 写入探测结果。界面“自动探测”在找到工坊时于提示与状态栏显示来源（如 `libraryfolders.vdf` 或 `drive_fallback`），并将详细诊断放入悬停提示。
- **测试注入**：`detect_steam_workshop()` / `autodetect_game_directories()` 支持 `registry_roots`、`registry_reader`、`default_steam_roots`、`drive_roots` 关键字参数，便于隔离测试；`home=None` 的生产调用会启用注册表、全局默认路径与实际盘符兜底，显式传入 `home` 默认不访问真实注册表/全局盘符。`parse_libraryfolders_vdf()` 可独立解析新旧 VDF。
- **严格只读**：仅用 `open/read/is_dir/iterdir` 及只读 `GetLogicalDrives()` 探测注册表值、VDF、盘符与目录项；不创建/修改任何目录、文件、注册表项，不写 `libraryfolders.vdf`、Steam 或游戏目录。

## UI 流畅度与探测可观测性（v1.7.0）

- **拖拽防抖**：`MainWindow._on_order_changed` 不再每次行序变化立刻提交分析，而是更新模型行序预览并启动 150 ms 单次 `QTimer`；连续拖动只保留最新行序，停止拖动 150 ms 后提交一次 `reanalysis_task(mode="manual")`。切换智能排序/启用/载入快照、重新扫描等会取消待触发防抖；正常退出会保存当前行序（`closeEvent` 停止定时器）。分析完成后再触发自动状态保存，避免未校验的中间顺序落盘。
- **按启用集缓存重叠索引**：`check_mods(..., overlap_cache=...)` 按 `enabled_uids` 列表顺序（键含当前扫描清单、规则对象与启用 UID 序列）缓存文件覆盖/地图重叠的原始分组索引（`file_groups` / `map_folders` / `lot_headers`）；调序只重算 `ranks`、胜者、严重级别与顺序文案，不再重新遍历所有 `mod.files` 元数据。`analysis_core`/`reanalysis_task`/`scan_task` 透传缓存；`MainWindow._overlap_cache` 在重新扫描或应用内存规则时重置，最多保留 32 个启用集条目。启用/禁用集合变化会使用新 key 重建，不会误用旧索引。
- **状态栏 tone 去重**：`_set_status` 始终更新文字/提示，但仅当 `tone` 变化时才设置 `tone` 属性并调用 `unpolish`/`polish` 与重绘；同色状态切换不再触发 QSS 重算。
- **ConflictView / LogView 数据版本**：两视图记录 `data_version`（及内部内容签名）。`set_result` 对相同数据直接返回，跳过清空卡片、分类下拉/tree 重建等昂贵操作；数据变化才递增版本并重建。`MainWindow._on_tab_changed` 在切到冲突/日志 Tab 时按当前数据调用 `set_result`，由版本签名决定是否重建，因此数据未变更的 Tab 往返不再产生重建开销。
- **等行高与绘制优化**：`QTableView` 本身没有 `QTreeView` 的 `setUniformRowHeights`；`ModTableView` 提供同名兼容接口并在构造时开启，以固定 64px 的垂直 section 高度实现等价等行高（`uniformRowHeights()` 可查询，`rowHeight` 全表一致）。委托绘制将重复的 `QColor` 提升为模块常量，按字体 key 复用 `QFont`/`QFontMetrics`，勾选对勾使用预构建的单位 `QPainterPath` + 平移绘制，移除无效分支，降低每帧对象分配。
- **探测来源可观测性**：`MainWindow` 记录 `_workshop_source` / `_workshop_detail` / `_detected_workshop_path`。启动初始化与“自动探测”在状态栏/来源提示中显示来源（`registry` → 注册表 registry、`libraryfolders.vdf`、`drive_fallback`、默认/用户目录 Steam 根或 `not-found`）；**扫描完成后的状态文本仍保留“工坊来源：…”，详细诊断（如注册表根/VDF 路径/盘符兜底候选）保留在状态栏与来源提示的悬停提示中**。若用户手动改了工坊路径，则标为“手动指定”。
- 测试：新增 `UiPerformanceAndObservabilityTests` 4 项（tone 去重、视图版本/切 Tab 跳过、等行高与字体缓存、拖拽防抖+缓存复用）与 `test_workshop_source_persists_across_bootstrap_and_scan`、`test_overlap_index_cache_reused_across_reorder_and_recomputed_on_enabled_change`。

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
  --no-auto-state          关闭 last_state.json 的自动读取/保存（仍可手动保存/载入状态）
  --state-file PATH        指定其他自动状态文件（默认：程序同级 last_state.json）
  --auto-scan             加载后自动只读扫描；未提供路径时先自动探测
```

工坊不一定非要命名为 `108600` 才能扫描，但工坊号（`WorkshopItems=` 与日志反查）从相对路径首段或路径中的 `108600/<数字>` 推断，因此真实 Steam 路径应保持 `…\workshop\content\108600\<id>\…`。

## 代码结构

```text
pz_mod_manager/
├── main.py
├── rules.json
├── requirements.txt
├── .gitignore             # 忽略 .venv、dist、缓存、last_state.json、debug.log 等本地产物
├── core/
│   ├── __init__.py
│   ├── models.py          # RulesConfig、ModInfo、FileInfo、ConflictIssue、SortResult、LogIssue 等
│   ├── scanner.py         # 多盘符 Steam/工坊探测（注册表+VDF+盘符兜底）、扫描、B42 选层、只读版本识别
│   ├── checker.py         # 硬前置、互斥、可选约束 INFO 跳过、循环、覆盖、地图重叠
│   ├── constraints.py     # 约束语义：require 硬前置 vs 条件顺序（after_if_present/optional）解析
│   ├── sorter.py          # 条件顺序边 + 硬前置图、分层评分、Kahn/最小堆、锁定下标、手动顺序验证
│   ├── log_parser.py      # 两条日志解析、堆栈分组、反查、摘要
│   ├── exporter.py        # Mods=/WorkshopItems=、单机纯 ID 清单、default.txt 备份、Markdown/JSON、rules、预设、只读保护、原子写
│   ├── reference.py       # 参考清单解析（报告/JSON/TXT/INI）与新增/移除/顺序变化 Diff、Markdown 摘要
│   └── order_snapshot.py  # pz-mod-state/1 统一快照、增量合并（新/移除/禁用）、legacy 兼容、last_state 路径
├── ui/
│   ├── __init__.py
│   ├── main_window.py     # 顶栏/路径栏/三页 Tab/悬浮导出抽屉/后台任务整合
│   ├── workers.py         # QRunnable + QThreadPool + TaskManager QueuedConnection 管道
│   └── widgets/
│       ├── mod_table.py   # QAbstractTableModel、拖拽 MIME、QStyledItemDelegate、锁定
│       ├── conflict_view.py
│       ├── log_view.py
│       ├── export_drawer.py
│       ├── diff_dialog.py # 只读清单对比弹窗与一键复制 Markdown
│       ├── rules_dialog.py
│       ├── source_bar.py
│       ├── mod_detail.py
│       └── theme.py       # 纯 Qt Style Sheet 主题
├── tests/
│   ├── generate_mock_mods.py  # 生成 valid / issues / b42 三类合成数据（含日志、相对路径预设）
│   ├── test_core.py
│   ├── test_gui.py
│   ├── test_main_entry.py     # 冻结规则优先级、Qt 参数、字体回退
│   ├── test_manifest_diff.py   # 单机清单顺序/阻断、default.txt 备份结构与保护、Diff 解析/分类测试
│   ├── test_order_snapshot.py  # 统一状态 snapshot schema/增量合并/自动状态任务/路径保护/Worker 读写
│   ├── test_version_detection.py  # console/coop/version.txt/安装目录/appmanifest 版本读取
│   ├── test_steam_detection.py    # 多盘符 VDF 新旧格式/空目录过滤/盘符兜底/来源记录
│   ├── test_regression_checks.py
│   └── run_regression_checks.py  # 四项 Mock 回归命令行入口
├── sample_data/           # 已生成的演示数据
├── screenshots/           # Windows 原生 Qt 抓图
├── build/pz_mod_manager.spec
├── dist/PZModManager/     # 本地 onedir 构建产物（不入库；发布到 GitHub Releases）
├── dist/PZModManager-windows-x64.zip  # 本地发布 ZIP（不入库；发布到 GitHub Releases）
├── docs/ARCHITECTURE.md
├── docs/RELEASE_NOTES_v1.0.0.md  # v1.0.0 发布说明与校验值（历史）
├── docs/RELEASE_NOTES_v1.1.0.md  # v1.1.0 发布说明与校验值
├── docs/SHA256SUMS-v1.1.0.txt    # v1.1.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.2.0.md  # v1.2.0 发布说明与校验值
├── docs/SHA256SUMS-v1.2.0.txt    # v1.2.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.3.0.md  # v1.3.0 发布说明与校验值
├── docs/SHA256SUMS-v1.3.0.txt    # v1.3.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.4.0.md  # v1.4.0 发布说明与校验值
├── docs/SHA256SUMS-v1.4.0.txt    # v1.4.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.5.0.md  # v1.5.0 发布说明与校验值
├── docs/SHA256SUMS-v1.5.0.txt    # v1.5.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.6.0.md  # v1.6.0 发布说明与校验值
├── docs/SHA256SUMS-v1.6.0.txt    # v1.6.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.6.1.md  # v1.6.1 发布说明与校验值
├── docs/SHA256SUMS-v1.6.1.txt    # v1.6.1 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.7.0.md  # v1.7.0 发布说明与校验值
├── docs/SHA256SUMS-v1.7.0.txt    # v1.7.0 ZIP / EXE 的 SHA-256
├── docs/RELEASE_NOTES_v1.7.1.md  # v1.7.1 发布说明与校验值
├── docs/SHA256SUMS-v1.7.1.txt    # v1.7.1 ZIP / EXE 的 SHA-256
├── docs/SMOKE_TEST_v1.7.1.md     # 便携版精简、冷启动、多盘符/状态恢复/导出冒烟记录
├── docs/RELEASE_NOTES_v1.8.0.md  # v1.8.0 发布说明（硬前置 vs 可选顺序约束）与校验值
├── docs/SHA256SUMS-v1.8.0.txt    # v1.8.0 ZIP / EXE 的 SHA-256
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
# 构建日志应出现 [trim] removed 119 optional PySide6/Qt files；
# v1.8.0 精简后产物为 38 文件 / 约 57.49 MiB，ZIP 约 22.75 MiB。
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath dist --workpath build\_pyinstaller build\pz_mod_manager.spec
```

测试覆盖 **131 个用例**：v1.8.0 在 v1.7.1 的 125 项之上新增 6 项：`test_optional_order_missing_or_disabled_party_is_info_not_error`（可选顺序目标缺失/已安装未启用/声明方未启用 → 排序与导出通过、仅 INFO 跳过）、`test_optional_order_enforced_when_both_enabled`（双方启用时严格按条件边排序，含与分层相反和 `optional_after`/`optional_before` 大小写不敏感；手动违反仍阻断）、`test_hard_require_missing_still_blocks_export`（真正硬前置缺失仍 ERROR 并锁定清单/default/片段导出）、`test_active_optional_cycle_blocks_but_inactive_optional_cycle_is_skipped`（启用边成环阻断、未启用边不造假环）、`test_optional_ordering_rules_aliases_and_roundtrip`（`after_if_present` / `optional_constraints` / `optional` 等解析与往返）、`test_missing_optional_order_target_keeps_export_available_and_shows_gentle_hint`（GUI：可选跳过时导出可用、状态栏/智能排序提示数量、tooltip 逐条原因、无弹窗）。v1.6.1 的 119 项之外，批次 2 UI 流畅度与可观测性原有 6 项：`test_tone_dedupe_skips_restyle_but_updates_text`（同 tone 不重复 polish、不同 tone 才重刷）、`test_view_data_versions_skip_unchanged_and_refresh_on_change`（ConflictView/LogView 相同数据跳过、切 Tab 不重建、数据变化/清空递增版本）、`test_uniform_row_heights_and_delegate_paint_caches`（等行高与字体缓存复用）、`test_order_change_debounces_and_reuses_overlap_cache`（两次快速拖动仅一次 manual 分析、150ms 防抖、同启用集复用重叠索引）、`test_workshop_source_persists_across_bootstrap_and_scan`（启动/扫描后状态与 tooltip 保留来源）、`test_overlap_index_cache_reused_across_reorder_and_recomputed_on_enabled_change`（core 级：同启用列表跨顺序复用、结果与无缓存一致、启用集变化重建）。批次 1 的禁用区顺序、手动快照、版本只读等测试继续通过。

## v1.8.0 硬前置与可选顺序约束拆分（2026-12-25）

1. **约束语义拆分**：`require` 仍为硬前置（缺失/未启用 → ERROR 阻断）；`loadModAfter` / `loadModBefore`、`manual_overrides.force_after` / `force_before` 默认改为**条件顺序约束**：仅声明方与目标都在已启用集合时加入拓扑边，任一方未安装/未启用则跳过并记 `SKIPPED_OPTIONAL_RULE` / INFO，不阻断智能排序与导出。双方启用时仍严格要求先后，手违/成环仍阻断。新增 `optional_after` / `optional_before` / `after_if_present` / `before_if_present` / `optional_constraints` / `optional`（`rules.json`，全部可选、大小写不敏感；内置 `rules.json` 字节不变）。
2. **排序器与检查器**：新增 `core/constraints.py::resolve_conditional_order_constraints()` 统一在建图/校验前过滤条件约束；`sorter._prepare` 只把有效边加入图、跳过项不进入 `problems`；`check_mods` 改为 INFO 诊断；`force_layer`、硬 `require`、互斥、启用边环与既有阻断口径不变。
3. **可观测性**：`SortResult` / `CheckResult` / `AnalysisResult` 均提供 `skipped_optional_rules`（及 count），JSON/Markdown 报告记录 `constraint_semantics`、precedence 与跳过详情；状态栏与“智能排序完成”提示追加“已跳过 N 条未安装/未启用可选 MOD 的约束”，悬停可看逐条原因，不弹窗；冲突诊断页以 INFO 展示。
4. **验证与交付**：`pytest -q` → **131 passed**；`pyflakes main.py core ui tests` → exit 0；Mock 回归 4/4；新增 6 项测试覆盖可选缺失、双方启用严格排序、硬前置缺失阻断导出、可选环与解析 alias。重新构建 v1.8.0：便携目录 38 文件 / 60,278,070 B（57.49 MiB），EXE 1,993,108 B；ZIP 38 条目 / 23,856,229 B（22.75 MiB），CRC 通过。详见 [docs/RELEASE_NOTES_v1.8.0.md](docs/RELEASE_NOTES_v1.8.0.md)。

   v1.8.0 校验值：ZIP `f0775b15968cca75ce12337618183564e846079cfef3e2084a1e01b2a2544c0b`；EXE `a95eb75872668c26c15b877ee7bb9de7a2ac94a7db9c7ccf422b2d6b2dc78169`（同 [docs/SHA256SUMS-v1.8.0.txt](docs/SHA256SUMS-v1.8.0.txt)）。

## v1.7.1 便携版 onedir 精简与冒烟（2026-12-24）

1. **打包精简**：`build/pz_mod_manager.spec` 在 Analysis 后过滤 119 个可选 PySide6/Qt 文件（软件 OpenGL、QML/Quick/VirtualKeyboard、Pdf/Network/Svg、94 个 Qt 翻译、非必需插件），保留 QtCore/Gui/Widgets、qwindows/qdirect2d/qminimal、样式、shiboken6、Python 运行库、libcrypto/libffi 与 rules.json。目录版 162→**38 文件**、108.5→**57.48 MiB**；ZIP 44.49→**23.85 MB（约 -46%）**。
2. **全新构建与冒烟**：重新执行 PyInstaller onedir 构建并实测：冷启动/界面渲染（UIA 树完整、6 行表格与详情可交互）、真实 C 空残留 + D 非空工坊的多盘符「自动探测」命中 D 并显示 `drive_fallback`、`last_state.json` 同级保存/重开自动恢复（启用 5、禁用 1、锁定 1、自定义顺序）、经原生「另存为」导出纯 ID 清单与 `default.txt` 备份且夹具/样本无写入。详见 [docs/SMOKE_TEST_v1.7.1.md](docs/SMOKE_TEST_v1.7.1.md)。
3. **限制说明**：CUA 直接启动新 EXE 会弹系统“打开文件 - 安全警告”（未操作），改用本地 CreateProcess 启动最终 EXE 后由 CUA 附着；`getScreenshot` 持续 `WINDOW_CHANGED`，未取得视觉截图，渲染/交互由 UIA 树、进程响应与实际按钮/文件结果验证；状态顺序通过「载入状态」修改，拖拽防抖/缓存由 125 项自动化测试覆盖。

## v1.7.0 UI 流畅度与探测可观测性摘要（2026-12-24）

1. **拖拽防抖**：`_on_order_changed` 更新行序预览并启动 150 ms 单次 `QTimer`；连续拖动只保留最新行序，停止后仅提交一次 `reanalysis_task(mode="manual")`；其他分析入口/新扫描/关闭会取消待触发定时器。
2. **重叠索引缓存**：`core/checker.py` 拆分 `_build_overlap_indexes()`（文件/地图元数据分组）；`check_mods(..., overlap_cache=...)` 按启用 UID 序列缓存，调序只重算 ranks/胜者/文案；`MainWindow._overlap_cache` 在扫描/规则变更时重置，启用集变化重建；`analysis_core`/`reanalysis_task`/`scan_task` 透传。
3. **重绘/Tab 优化**：`_set_status` 仅 tone 变化时 unpolish/polish；`ConflictView`/`LogView` 记录数据版本与签名，相同数据跳过重建，主窗口切 Tab 时按数据版本判断；`ModTableView` 通过兼容 `setUniformRowHeights(True)` + 固定 64px section 保证等行高；委托复用 QColor 常量、缓存 QFont/QFontMetrics、预构建对勾路径并移除无效分支。
4. **来源保留**：`MainWindow` 记录 `_workshop_source` / `_workshop_detail` / `_detected_workshop_path`；启动初始化、自动探测与**扫描完成后的状态栏**均显示“工坊来源：…”，tooltip 保留完整诊断；手动改路径标为“手动指定”。

## v1.6.1 核心功能闭环审计（2026-12-24）

本版本对批次 1 三个模块做逐项验证，并补齐“新 MOD 追加到底部”与“禁用区相对顺序恢复”的实现缺口：

1. **统一增量快照**：`pz-mod-state/1` 含 `enabled_mod_ids`（当前启用顺序）、`disabled_mod_ids`（当前禁用区顺序）、`locked_mod_ids`、`ignored_keys`、`target_version`；大小写不敏感匹配；老 MOD 恢复启用/禁用、启用区与禁用区相对顺序、锁定；新 MOD 默认未启用并**追加到禁用区底部**（`ModTableModel._disabled_order`、`apply_analysis(disabled_uids=...)`、`MainWindow._pending_disabled_uids`）；已移除 MOD 跳过并提示数量；自动 `last_state.json` 与手动“保存状态/载入状态”均保留。用户主动禁用追加禁用区底部，重新启用追加启用区末尾。
2. **自动读取游戏版本**：只读探测显式日志、用户 `Zomboid/console.txt` / `coop-console.txt`（含 `Logs/` 子目录）头部、用户 `version.txt`、Steam 安装目录标记与 `appmanifest_108600.acf` 显式 version 字段（副盘 VDF 库同样生效）；经 `normalize_version_text()` 校验，仅接受 40–42；启动/自动探测在未 CLI `--version` 时填入 `version_combo`，失败静默回退并温和提示、CLI 优先。
3. **单机清单 / default.txt / Diff**：纯 ID 清单支持换行、`;`、`,`（剪贴板/`.txt`）且严格按 `SortResult.order`；`default.txt` 仅显式另存为，结构为 `VERSION = 1,` / `mods` / `maps`，拒绝 `%userprofile%/Zomboid/mods/default.txt` 及保护目录；仅 `sort_result.ok` 且无未忽略阻断 ERROR（`order_export_blockers`）允许导出；只读 Diff 支持 report JSON、纯 ID TXT、只读 INI，输出新增/移除/相对顺序变化并可复制 Markdown；导出写盘、Diff 解析、快照读写与自动状态均在 `TaskManager` 后台 Worker。

## v1.6.0 盘符轻量遍历兜底增强摘要（2026-12-24）

1. **盘符枚举更贴近系统**：`_windows_drive_roots()` 优先调用 `ctypes.windll.kernel32.GetLogicalDrives()` 获取已挂载盘符（仅 C–Z），失败才回退逐盘 `Path.exists()`；读取盘符/检查存在性时的 `PermissionError`/`OSError` 静默跳过，未挂载盘符不会进入候选。
2. **完整候选模板**：盘符兜底新增 `Games\SteamLibrary`、`Program Files\Steam` 两个必需模板，并支持可选 `<drive>\steamapps\workshop\content\108600`；共 6 个常见顶层模板 + 1 个盘符根候选，全部只检查固定层级，不递归。
3. **统一去重与择优**：所有库候选与盘符候选按 `normcase(abspath(...))` 去重；`_workshop_dir_info()` 返回 `exists` / `nonempty` / `subdir_count` / `file_count` / `error`；`detect_steam_workshop()` 收集全部非空候选并按**子目录数量最多**优先选择（并列比较文件数、apps 含 108600、发现顺序），`matches` 列出全部有效命中（含 `selected`），`candidates` 保留逐项统计；未命中时 `source="not-found"` 保持不变。
4. **来源命名**：盘符命中 `source="drive_fallback"`（界面状态栏/提示同步显示 `工坊来源：drive_fallback`）。
5. **异常与只读**：候选检查中的 `PermissionError`/`OSError` 记入该候选 `error` 并静默跳过；枚举/检查不写任何目录、文件或注册表；不递归整盘。

## v1.5.0 Steam 多盘符工坊探测摘要（2026-12-24）

1. **Steam 根目录**：`core/scanner.py` 新增 `_windows_registry_steam_roots()`（只读 HKCU SteamPath / HKLM WOW6432Node InstallPath / HKLM InstallPath，异常静默）、`_default_steam_root_candidates()`、`_home_steam_roots()`，按注册表 → 默认路径 → home 收集并去重/规范化。
2. **VDF 健壮解析**：新增 VDF 词法/语法解析与 `parse_libraryfolders_vdf()`；支持新版 `"path"` 块与旧版数字键映射，正确还原 `\\` 转义；`apps` 含 `"108600"` 的库高优先级，未记录 108600 的库仍检查。
3. **候选校验与兜底**：新增 `_discover_steam_libraries()`、`_workshop_dir_state()`（仅非空的子目录/文件有效）、`_windows_drive_roots()` 与 `detect_steam_workshop()`；按库遍历 `steamapps/workshop/content/108600`，空残留跳过；未命中时 C–Z 顶层常见目录轻量兜底（不做递归）。
4. **可观测/测试**：`detect_steam_workshop()` 返回 `source` / `source_detail` / `steam_root` / `vdf_path` / 候选检查记录；`autodetect_game_directories()` 暴露 `workshop_source` / `workshop_detail` / `workshop_vdf` / `steam_root`；UI“自动探测”显示来源与详细 tooltip。支持注入 `registry_roots` / `registry_reader` / `default_steam_roots` / `drive_roots` 做隔离测试；全程只读注册表/VDF/目录。

## v1.4.0 统一状态快照摘要（2026-12-23）

1. **统一快照**：`core/order_snapshot.py` 升级为 `pz-mod-state/1`，新增 `disabled_mod_ids`；`build_order_snapshot()` 保存当前所有启用与禁用项，兼容读取 legacy `pz-mod-order/1`；`apply_order_snapshot()` 现在区分并返回 `new_mod_ids` / `removed_mod_ids` / `disabled_uids`，新 MOD 默认未启用、已移除 MOD 跳过、不重排既有启用项。
2. **自动保存与恢复**：`MainWindow` 默认启用 `auto_state=True`；自动状态文件默认程序同级 `last_state.json`（`default_state_path()`），可用 `--no-auto-state` / `--state-file PATH` 控制；新增后台 `state_autosave` / `state_autoload` / `state_exit_save` 任务，变更/分析完成/正常退出自动写入，扫描完成自动读取并增量合并。写入高频合并、只落最新状态；无状态时建立基线，损坏时不弹窗并温和回退。
3. **界面**：工具栏按钮升级为“保存状态”“载入状态”，手动默认文件 `pz-mod-state.json`；状态提示改为“启用 X、禁用 Y、锁定 Z”，并显示“检测到 N 个新 MOD，已保留原有排序与启用状态”“已跳过 N 个已移除或不可用的 MOD”等轻提示。
4. **测试与文档**：扩展 `tests/test_order_snapshot.py` 与 `OrderSnapshotAndVersionUiTests`（总 101 项），新增端到端自动持久化/增量合并 GUI 测试，更新截图 `01` / `10`、README、架构文档、发布说明。

## v1.3.0 新增功能摘要（2026-12-23）

1. **排序快照**：新增 `core/order_snapshot.py`（schema `pz-mod-order/1`、`build_order_snapshot()`、`load_order_snapshot_file()`、`export_order_snapshot_file()`、`apply_order_snapshot()`）；`ui/workers.py` 新增 `load_order_snapshot_task` 与 `export_task(kind="order_snapshot")`；`ui/widgets/source_bar.py` 在路径预设旁新增“保存排序”“载入排序”按钮；`ui/main_window.py` 接入显式另存/打开文件、缺失 MOD 温和跳过提示、锁定/忽略恢复与后台 `reanalysis_task(mode="manual")` 重新校验。
2. **自动读取游戏版本**：`core/scanner.py` 新增 `autodetect_game_version()`，并让 `autodetect_game_directories()` 返回 `game_version` / `game_version_source` / `game_version_path`；读取用户 `version.txt`、安装目录版本标记、`console.txt` / `coop-console.txt` 头部（只用头部 128 KB）与 `appmanifest_108600.acf` 辅助（buildid 不当作版本）；所有结果经 `normalize_version_text()` 校验。`bootstrap_task` 与“自动探测”后台任务接入；未通过 CLI `--version` 指定时自动填入目标版本，失败静默回退并提示“未自动识别版本，请手动确认”，CLI 显式版本始终优先。
3. **界面与文档**：SourceBar 新增版本探测提示与两个排序按钮；“自动探测”会更新版本输入框；新增截图 `10-order-snapshot-and-version.png`；README/架构文档/发布说明与测试说明同步更新。

## v1.2.0 新增功能摘要（2026-12-23）

1. **`default.txt` 备份副本**：`core/exporter.py` 新增 `render_default_backup()`、`_map_folders_in_order()`、`export_default_backup()` 与 `is_game_default_txt_path()`；生成标准 `VERSION = 1,` / `mods { mod = … }` / `maps { map = … }` 结构，`mods` 严格按 `SortResult.order`，`maps` 取启用 MOD 的 `media/maps/<文件夹>`（按加载顺序去重）。
2. **只读保护**：`export_default_backup()` 在任何写盘前拒绝目标路径以 `Zomboid/mods/default.txt` 结尾，防止直接覆盖 `%userprofile%\Zomboid\mods\default.txt`；继续使用 `ensure_safe_destination()`（拒绝 `.ini`、日志文件名、MOD 根目录等）与原子写入。主窗口只弹“另存为”，默认文件名为 `default-backup.txt`，不默认写入游戏目录。
3. **统一阻断与后台写出**：`ui/workers.py` 的 `export_task(kind="default_backup")` 在 Worker 中重算并检查 `order_export_blockers()`；`ui/main_window.py` 在弹出另存为之前先检查阻断原因；`ui/widgets/export_drawer.py` 新增“导出 default.txt 备份副本…”按钮与提示，随同一门禁启用/禁用，并在保存后显示路径、结构与不覆盖游戏目录的提示。
4. **测试与文档**：`tests/test_manifest_diff.py` 新增 `DefaultBackupExportTests`（4 项），`tests/test_gui.py` 新增 2 项 `ManifestAndDiffUiTests`；更新截图 `07` / `08`、README、架构文档和 v1.2.0 发布说明。

## Windows 打包版验收

- 旧版 onefile 在受限的 Windows 临时目录策略下，由 PyInstaller 引导器报 `Could not create temporary directory!`，应用代码当时尚未开始执行。现在 spec 已改为 **onedir**：`PZModManager.exe` 与 `_internal/` 一起分发，启动时无需解压到系统临时目录。
- **规则加载已在打包版实测**：v1.0.0 曾在 `dist\PZModManager\rules.json` 放一份版本为 `1.0-external-priority-check`、framework priority=7 的临时外部规则后启动 EXE，界面 `rulesHint` 显示该外部版本并正常完成示例扫描；删除外部文件后再次启动，界面回退显示内置 `规则 v1.0`。该加载逻辑在后续版本未改动，临时外部规则已移除。
- **v1.5.0 打包版实测**：Windows 原生启动最终 `dist\PZModManager\PZModManager.exe`（页脚 `PZ Mod Manager 1.5.0 · PySide6`；初始保存/载入状态禁用、版本提示“未自动识别版本，请手动确认”）。本机没有 Steam/工坊配置，点击“自动探测”安全返回“未找到工坊 108600，可手动选择或保留留空”，无崩溃/无弹窗；多盘符命中由 9 项注入式自动化测试覆盖（测试不写真实盘符/注册表）。验证用 `debug.log` 已删除。
- **发布包清理**：已删除构建/启动验证残留的 `debug.log`、`last_state.json`；最终 v1.5.0 目录版 160 个文件、约 108.3 MB（exe 本体 1,961,042 B，其余为 `_internal` 中的 Qt/Python 运行库与内置 `rules.json`）；最终 ZIP 160 个文件条目、44,382,352 B（约 42.3 MB），CRC 校验通过。ZIP 与发布目录中均无 `last_state.json`、`debug.log`、`__pycache__`、`.pytest_cache`、测试、示例数据、截图、文档、spec 或 `.venv`。
- **v1.6.0 构建与验收**：PyInstaller onedir 重建成功；因新增只读 `GetLogicalDrives()` 盘符枚举，`_internal` 新增 `_ctypes.pyd` 与 `libffi-8.dll`，目录版/ZIP 共 **162 个文件**（约 108.4 MB / 42.4 MB；exe 本体 1,976,074 B）。ZIP 162 个条目、44,480,216 B，CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`。**本轮 CUA 桌面服务在启动打包版时多次超时（桌面存在既有系统“打开文件 - 安全警告”对话框），未完成 v1.6.0 原生 GUI 交互冒烟**；因此没有宣称原生运行通过。探测/去重/择优/异常跳过逻辑由 116 项自动化测试（15 项 Steam 探测测试）覆盖，EXE 构建与哈希已校验，可在后续桌面会话复验。
- **v1.6.1 构建与验收**：PyInstaller onedir 重建成功；目录版/ZIP 共 **162 个文件**，EXE 1,976,916 B；ZIP 162 个条目、44,481,075 B（约 42.4 MB），CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`；内置 `rules.json` 与源码一致。**CUA 桌面服务仍超时（既有系统“打开文件 - 安全警告”对话框未触碰），未完成 v1.6.1 原生 GUI 交互冒烟**；行为由 119 项自动化测试覆盖，不宣称原生运行实测通过。
- **v1.7.0 构建与验收**：PyInstaller onedir 重建成功；目录版/ZIP 共 **162 个文件**，EXE 1,984,397 B；ZIP 162 个条目、44,488,377 B（约 42.4 MB），CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`；内置 `rules.json` 与源码一致。**CUA 桌面服务仍不可用，未完成 v1.7.0 原生 GUI 交互冒烟**（未绕过系统安全提示）；拖拽防抖、缓存、数据版本与来源保留由 125 项自动化测试（含 Qt offscreen 真实按钮/事件流程）覆盖，不宣称原生运行实测通过。
- **v1.7.1 构建与冒烟**：全新精简 onedir 构建成功（`[trim] removed 119 optional PySide6/Qt files`）；便携目录 **38 文件 / 57.48 MiB**（60,269,358 B），EXE 1,984,396 B；ZIP 38 条目 / 23,847,365 B（22.74 MiB），CRC 通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`。冒烟逐项 PASS：冷启动/UIA 渲染、多盘符自动探测（C 空残留跳过→D `drive_fallback`）、同级 `last_state.json` 保存/关闭/重开自动恢复、`另存为` 纯 ID 清单与 `default.txt` 备份且无源目录写入。CUA 启动安全提示未操作（以 CreateProcess 启动后附着）；`getScreenshot` 报 `WINDOW_CHANGED`，未留存视觉截图；详见 `docs/SMOKE_TEST_v1.7.1.md`、`smoke_exports\` 证据与发布说明。
- **v1.8.0 构建与验收**：精简 onedir 重新构建成功（`[trim] removed 119 optional PySide6/Qt files`）；便携目录 **38 文件 / 57.49 MiB**（60,278,070 B），EXE 1,993,108 B；ZIP 38 条目 / 23,856,229 B（22.75 MiB），CRC 通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`；内置 `rules.json` 与源码逐字节一致，源码 `rules.json` 保持用户原文件 SHA-256 不变。`pytest -q` → **131 passed**，`pyflakes main.py core ui tests` → exit 0，Mock 回归 4/4；新增 GUI offscreen 用例覆盖可选约束缺失时导出可用、状态栏/智能排序提示与 tooltip。本批次未重复进行原生 EXE 手动冒烟（自动化 offscreen Qt 测试已覆盖界面状态与导出按钮）；上一版原生冒烟限制见 `docs/SMOKE_TEST_v1.7.1.md`。
- `debug.log` 是当前系统输入法（搜狗 IME）在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不参与运行；若你本机再次启动后它出现在 `dist\PZModManager\`，重新压缩前删除即可，不要把它当作发布文件。
- `build/pz_mod_manager.spec` 只定义 onedir 构建；不再分发会触发临时目录解压问题的 onefile exe。修改代码后按上面的 PyInstaller 命令重建，再整体分发 `dist/PZModManager/` 文件夹或重新压缩。

## v1.1.0 新增功能摘要（2026-12-23）

1. **单机纯 ID 清单**：`core/exporter.py` 新增 `render_singleplayer_manifest()`（`newline` / `semicolon` / `comma`，严格按 `SortResult.order`）、`export_singleplayer_manifest()` 与 `order_export_blockers()`；`workers.py` 的 `analysis_core` 预生成三种格式，`export_task(kind="manifest")` 在 Worker 中重新验证顺序与阻断后写 `.txt`。`export_drawer.py` 新增可滚动抽屉、“单机纯 ID 清单”区域、格式下拉、预览、复制与保存按钮；复制仅写剪贴板，保存后显示完整路径与格式提示。
2. **参考清单 / 存档 Diff（只读）**：新增 `core/reference.py`，解析 `pz-mod-report.json`、纯 ID `.txt`、只读 `.ini` 的 `Mods=` 行与简单 JSON 顺序列表；新增 `diff_against_reference()` 与 Markdown 摘要。`ui/workers.py` 新增 `diff_task` 在后台读取/解析；`ui/widgets/diff_dialog.py` 展示新增、缺失/移除、顺序变化并一键复制 Markdown。Diff 不写回参考文件、存档或 `.ini`，解析/对比受当前“顺序可导出”门禁约束。
3. **界面接入**：`ui/main_window.py` 连接清单复制/保存与“对比现有清单 / 存档…”按钮，管理 `diff` 后台任务、错误提示和结果弹窗；`ExportRequest` 增加清单格式字段。
4. **测试与文档**：新增 `tests/test_manifest_diff.py` 与 `ManifestAndDiffUiTests`，以及 README 新章节、截图 `07`–`09`、v1.1.0 发布说明与校验文件。

## v1.0.0 定向修复摘要（2026-12-22）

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

v1.0.0 验收记录：`pytest -q` → **63 passed**；`tests/run_regression_checks.py` → **4/4 PASS**。当前 v1.8.0 全量测试结果见上方“测试与构建”和发布说明（131 passed；硬前置与可选顺序约束拆分，新增 6 项测试）。

## 已知边界

- 工具做静态扫描与规则推理，不启动游戏、不模拟 PZ 运行时；同名脚本定义语义、版本兼容范围（`versionMin/versionMax`）等更细的运行时行为不在本次规则范围内。
- 文件覆盖只比较 `check_extensions` 中、且未被忽略规则排除的文件；图片/音频等由规则明确排除。报告中的文件哈希仅对参与检查的文件计算。
- 地图单元识别基于 `.lotheader` 同名；如果地图只提供其他格式或单元格坐标命名非常规，仍会通过目录名重叠检查发现同地图目录共用。
- 日志反查是“可能相关”的静态启发式，不执行 Lua；同一路径被多个 MOD 覆盖时会列出所有候选，路径只有 basename 时也可能出现多候选。没有安装清单时只分类、不强猜关联。
- 自动探测只读本机常见 Steam 路径与 `libraryfolders.vdf`；非标准安装位置请用“浏览…”或路径预设显式指定。
- 当前不会把界面会话状态（上次路径、忽略组）跨启动持久化；持久化预设 / 规则均为显式 JSON 保存。源 `rules.json` 不会被自动覆盖。

---

PZ Mod Manager 1.8.0 · PySide6 · 全程本地离线




你都看到这了，证明你也不简单。该软件是由Gemini监工，大肥鱼实施所完成的。有BUG建议直接问肥鱼。
