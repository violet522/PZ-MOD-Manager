# PZ Mod Manager v1.5.0

发布日期：2026-12-24

本次修复 **Windows 多盘符 Steam 库环境下工坊 `108600` 自动探测**：Steam 本体在 C 盘、工坊/库位于 D/E/F 等副盘时，程序可通过注册表、`libraryfolders.vdf` 新旧格式、实际库遍历与盘符兜底找到有效的工坊目录，跳过空残留目录，并记录命中来源。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.5.0/PZModManager-windows-x64.zip) | 约 42.3 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.5.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.5.0/SHA256SUMS.txt) | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 包含 `PZModManager.exe` 与完整 `_internal/` 运行库、内置 `rules.json`，共 160 个文件；不包含 `last_state.json`、`debug.log` 等运行态文件。

## v1.5.0 修复内容

### 1. Steam 根目录探测（只读）

- 按优先级收集并去重/规范化候选 Steam 根：
  1. Windows 注册表：
     - `HKCU\Software\Valve\Steam` 的 `SteamPath`
     - `HKLM\SOFTWARE\WOW6432Node\Valve\Steam` 的 `InstallPath`
     - `HKLM\SOFTWARE\Valve\Steam` 的 `InstallPath`
     - 注册表缺失、无权限、值异常均静默跳过并继续后续来源。
  2. 常见默认路径：`%ProgramFiles(x86)%\Steam`、`%ProgramFiles%\Steam`、`C:\Program Files (x86)\Steam`、`C:\Program Files\Steam`、`C:\Steam`。
  3. 兼容原有用户目录 Steam 根：`.steam/steam`、`.local/share/Steam`、`Library/Application Support/Steam`、`~/Steam`。

### 2. 健壮解析 `libraryfolders.vdf`

- 读取各 Steam 根下 `steamapps/libraryfolders.vdf`（并兼容 `config/libraryfolders.vdf` 等旧位置），UTF-8 `errors="ignore"`。
- 支持：
  - **新版块**：`"1" { "path" "D:\\SteamLibrary" "apps" { "108600" "..." } }`；
  - **旧版数字键**：`"1" "D:\\SteamLibrary"`。
- 正确反转义 `\\` → `\`；路径经 `normpath` 规范化，非法/相对/空路径跳过，重复库去重。
- 若某库的 `apps` 字段含 `"108600"`，该库排为高优先级候选；**即使 `apps` 未记录 108600（索引未刷新），仍会检查该库下真实工坊目录**。
- 损坏/截断 VDF 尽量返回已解析部分或空列表，绝不抛出到探测流程；随后仍可盘符兜底。

### 3. 库遍历与非空校验

- 对每个 Steam 根与 VDF 库检查 `<lib>/steamapps/workshop/content/108600`。
- 仅当该目录存在且**包含非空子目录或文件**时才选中；空目录、仅空子目录的残留会被跳过。
- 若 C 盘 Steam 本体有空的 `108600` 残留、D 盘库有非空 `108600`，会继续选中 D 盘有效目录。

### 4. 盘符兜底（轻量、不做递归）

- 当注册表/默认根/VDF 库均未命中有效工坊目录时，枚举 C:–Z: 可用盘符，仅检查每盘顶层：
  - `SteamLibrary\steamapps\workshop\content\108600`
  - `Steam\steamapps\workshop\content\108600`
  - `Games\Steam\steamapps\workshop\content\108600`
  - `Program Files (x86)\Steam\steamapps\workshop\content\108600`
- 因此即使 `libraryfolders.vdf` 缺失或损坏，只要副盘存在上述常见路径的真实工坊目录，也能自动命中。

### 5. 可观测性与只读

- `detect_steam_workshop()` 返回：
  - `source`：`registry` / `libraryfolders.vdf` / `drive-fallback` / `default-steam-root` / `home-steam-root` / `not-found`；
  - `source_detail`、`steam_root`、`vdf_path`、`vdf_files`；
  - `candidates`：每个已检查候选的 `exists` / `nonempty` / 来源 / `apps_has_108600` 等。
- `autodetect_game_directories()` 增加 `workshop_source` / `workshop_detail` / `workshop_vdf` / `steam_root`。
- 界面“自动探测”在找到工坊时状态栏/提示显示来源（如 `libraryfolders.vdf` 或 `drive-fallback`），详细诊断放入悬停提示。
- **严格只读**：只读取注册表值、VDF 和目录项，不写注册表、`libraryfolders.vdf`、Steam 或游戏目录。
- 测试/诊断注入：`detect_steam_workshop()` 与 `autodetect_game_directories()` 支持 `registry_roots`、`registry_reader`、`default_steam_roots`、`drive_roots`；`parse_libraryfolders_vdf()` 可独立解析 VDF。`home=None` 的生产调用启用注册表/全局默认/真实盘符；显式 `home` 默认隔离，不访问真实注册表或盘符。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`（不要只复制 EXE）。
2. 双击 `PZModManager\PZModManager.exe`；首次在未签名环境下启动可能触发 Windows SmartScreen，请确认来源后按提示选择“更多信息 → 仍要运行”。
3. 点击“自动探测”（或直接启动初始化）；若 Steam/工坊位于副盘，会自动检查注册表 Steam 根与库、VDF、库目录及盘符兜底，填入检测到的 `108600` 工坊路径。提示中会显示命中来源。
4. 确认目标版本与本地 MOD 目录，点击“扫描并检查”。
5. 若工坊在非常规自定义路径（不在 VDF 且不在盘符兜底常见顶层目录），请用“浏览…”手动指定。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 53B6FBBE921A20D090D6B96ED76C8C30E121FC862D93377399DBDDBE21CA5A96
SHA256 (PZModManager.exe)             = A58090BA1E085EA2F3266C2EC84CF5F9AC95C6A0C5F9F5C7330212202D60262D
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**110 passed**（v1.4.0 的 101 项 + v1.5.0 新增 9 项 `tests/test_steam_detection.py`）；`pyflakes main.py core ui tests` 无告警。
  - 新旧 VDF 解析：新版 `"path"` 块、旧版数字键、`D:\SteamLibrary` 双反斜杠还原、apps 含 108600 优先、非数字元数据键忽略、空/损坏输入不抛错。
  - C 盘 Steam 本体 + VDF 指向副盘库：注册表根 C 下 VDF 指向非空 D 库，选择 D，`source=libraryfolders.vdf`，记录 VDF 路径与候选检查结果。
  - apps 未记录 108600：仍检查 VDF 库并选中非空副盘库。
  - VDF 缺失/损坏：盘符兜底命中副盘 `SteamLibrary/.../108600`，`source=drive-fallback`；C 盘空残留被跳过。
  - 空 C 残留 + 非空 D 目录：C 的空目录/空子目录标记 `nonempty=false` 并跳过，D 被选中（含旧版数字键 VDF 场景）。
  - 注册表/默认/home 优先级与异常容忍：注册表根优先；注册表读取抛 `PermissionError` 时回退默认根，再回退 home 根；路径不同斜杠形式去重。
  - `not-found`、`autodetect_game_directories()` 的 `workshop_source` / `workshop_detail` / `steam_root`、模拟 `winreg` 的键读取/异常吞掉。
- 四项 Mock 回归：**4/4 PASS**；见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包版实测：Windows 原生启动最终 onedir EXE；本机无 Steam/工坊配置时点击“自动探测”安全返回“未找到工坊 108600，可手动选择或保留留空”，无崩溃/无弹窗；`v1.5.0` 页脚与保存/载入状态按钮正常。多盘符命中逻辑由上述 9 项注入式自动化测试覆盖。
- 发布包：目录版 160 个文件 / 约 108.3 MB（exe 1,961,042 B）；ZIP 160 个文件条目 / 44,382,352 B（约 42.3 MB），CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试、示例数据、截图、文档、spec 或 `.venv`。

## 已知边界

- 盘符兜底只检查 C:–Z: 顶层的 4 类常见目录，不做全盘递归；非常规自定义 Steam 库位置请手动“浏览…”或通过 VDF 正确记录。
- 注册表读取在无权限/损坏时安全跳过；若 Steam 未注册且 VDF 也不存在，只能依赖默认/用户目录与盘符兜底。
- `libraryfolders.vdf` 结构严重损坏时可能无法提取任何库；此时仍尝试盘符兜底，否则提示未找到。
- 工坊 `108600` 目录必须存在且含至少一个非空子目录或文件；纯空目录会被视为无效残留。
- 探测全程只读；不写注册表/VDF/Steam 目录。测试用假盘符根为临时目录注入，不修改本机真实盘符。
- 其余功能/边界与前版相同（未签名 SmartScreen、版本识别启发式、快照不绕过硬约束等）。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.4.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.4.0)
