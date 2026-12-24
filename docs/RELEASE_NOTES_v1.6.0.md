# PZ Mod Manager v1.6.0

发布日期：2026-12-24

本次在 v1.5.0 多盘符 Steam 工坊探测基础上，增强 **盘符轻量遍历兜底**：完整覆盖常见盘符顶层 Steam/SteamLibrary/Program Files 路径模板，候选统一去重，多个非空候选中按子目录数量择优，并对未挂载、无权限、光驱未就绪、断开的网络盘等异常安全跳过。仍严格只读、不递归整盘、不阻塞 UI 主线程。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.6.0/PZModManager-windows-x64.zip) | 约 42.4 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.6.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.6.0/SHA256SUMS.txt) | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 共 162 个文件（比 v1.5.0 增加 `_ctypes.pyd` 与 `libffi-8.dll`，用于只读 `GetLogicalDrives()` 盘符枚举）。ZIP/目录版均不含 `last_state.json`、`debug.log`、测试、示例、截图、文档或 spec。

## v1.6.0 变更

### 1. 盘符枚举（仅 Windows 轻量探测）

- `_windows_drive_roots()` 优先调用 `ctypes.windll.kernel32.GetLogicalDrives()` 获取已挂载盘符（仅取 C:–Z:，跳过未分配盘符）；`GetLogicalDrives()` 不可用时才回退逐盘 `Path.exists()`。
- 盘符存在性/可访问性检查中的 `PermissionError`、`OSError` 静默跳过；不访问不存在的盘符。
- **不递归整盘**：不调用 `os.walk`/`rglob` 扫描磁盘；每个盘符只检查固定顶层模板及可选盘符根，单层目录统计最多读取直接子项。

### 2. 完整候选路径模板

对每个可用盘符 `<drive>` 依次检查：

1. `<drive>\SteamLibrary\steamapps\workshop\content\108600`
2. `<drive>\Steam\steamapps\workshop\content\108600`
3. `<drive>\Games\Steam\steamapps\workshop\content\108600`
4. `<drive>\Games\SteamLibrary\steamapps\workshop\content\108600`
5. `<drive>\Program Files (x86)\Steam\steamapps\workshop\content\108600`
6. `<drive>\Program Files\Steam\steamapps\workshop\content\108600`
7. 可选：`<drive>\steamapps\workshop\content\108600`（盘符根本身就是内容根）

（v1.5.0 缺少的 `Games\SteamLibrary`、`Program Files\Steam` 与可选盘符根均已补齐。）

### 3. 去重、非空判断与多个命中择优

- 所有库候选、盘符兜底候选统一按 `os.path.normcase(os.path.abspath(...))` 去重（大小写、斜杠、重复盘符注入均只检查一次）。
- `_workshop_dir_info()` 只读统计 `exists` / `nonempty` / `subdir_count` / `file_count` / `error`：
  - `nonempty` 仅当目录下有文件或至少一个非空直接子目录时为真；空 `108600` 或只含空子目录的残留不计有效。
  - `subdir_count` 为直接子目录数量，用于多个有效候选的择优。
- 若库候选已有有效命中：在全部库候选中择优；若库候选均无效，才枚举盘符并以同样规则在兜底候选中择优。
- **选择规则**：优先返回直接子目录数量最多的非空候选；并列时依次比较文件数、`apps` 是否含 108600、发现顺序（靠前优先）。
- 探测结果 `matches` 按同一顺序列出**全部非空命中**（含 `selected` 标记、路径、来源、子目录/文件数），`candidates` 保留所有已检查候选（含空目录与错误），方便排查或用户确认。

### 4. 容错、来源与只读

- 盘符枚举失败、候选目录 `PermissionError`/`OSError`（无权限、光驱未就绪、断开的网络盘/移动盘等）均静默跳过该候选/盘符；错误记录在该候选的 `error` 字段，不崩溃、不弹窗。
- 盘符命中来源统一为 **`source="drive_fallback"`**；`source_detail="盘符兜底：<候选路径>"`；`steam_root` 为命中盘符根。`autodetect_game_directories()` 的 `workshop_source` 同为 `drive_fallback`，界面“自动探测”状态栏/提示会显示该来源。
- 原有 `registry` / `libraryfolders.vdf` / `default-steam-root` / `home-steam-root` / `not-found` 来源保持不变；`parse_libraryfolders_vdf()` 与库候选优先不回归。
- **严格只读**：仅读取注册表值、VDF、目录项与 `GetLogicalDrives()`；不创建/修改任何目录、文件或注册表项，不写 Steam/游戏目录。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`。
2. 运行 `PZModManager\PZModManager.exe`；首次运行如遇 SmartScreen，请确认来源后按系统提示操作。
3. 点击“自动探测”。若 VDF/注册表未给出有效工坊目录，会检查各可用盘符的常见顶层路径；命中副盘时状态栏/提示显示 `工坊来源：drive_fallback`。
4. 如存在多个非空候选，工具选择子目录数量最多的一个；本轮详细命中列表保存在探测结果 `matches`（界面 tooltip 显示来源详情）。
5. 非常规自定义路径请使用“浏览…”手动指定。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 2F44F259B6BCD6F865587B70013034D9BFF3B068F6FA129A7CAE8E47BDCB3E14
SHA256 (PZModManager.exe)             = B182F4EE2A494319EA680FFBBF489F5782EA3332F357EF10020333360CEA6A7D
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**116 passed**（v1.5.0 的 110 项 + 本次新增 6 项）；`pyflakes main.py core ui tests` 无告警。
  - `tests/test_steam_detection.py` 现为 **15 项**，本次新增：
    - `test_multiple_nonempty_library_candidates_prefers_most_subdirectories`：C 库 1 个工坊项、D 库 3 个工坊项（apps 未记 108600）→ 选 D（3 个子目录），`matches` 含两个有效命中且 D `selected=true`。
    - `test_drive_fallback_prefers_candidate_with_most_subdirectories`：三个非空盘符候选分别 1/2/4 个子目录 → 选 4 个子目录的候选，`matches` 按子目录数降序包含全部 3 个。
    - `test_drive_fallback_checks_all_required_templates_and_optional_root`：逐个验证 6 个模板 + 可选盘符根共 7 种路径都能命中；重复/不同斜杠盘符注入时同一候选只检查一次。
    - `test_candidate_dedup_between_library_and_drive_fallback`：同一空候选同时来自注册表库与盘符模板时只记录一次。
    - `test_permission_and_oserror_on_drive_candidates_are_skipped`：模拟无权限/未就绪盘符候选抛 `PermissionError`/`OSError`，静默跳过并继续命中正常盘符；错误写入 `candidates[].error`。
    - `test_windows_drive_enumeration_skips_missing_and_permission_denied_drives`：模拟 `GetLogicalDrives()` 仅 C/D/E/F 已挂载，C 不存在、E 抛 `PermissionError` → 只返回 D/F；`GetLogicalDrives` 失败时回退 `Path.exists()` 也正确跳过异常盘。
  - 原有必测场景仍通过：VDF 缺失/损坏时盘符兜底命中副盘（`test_missing_or_corrupt_vdf_falls_back_to_drive_scan_skipping_empty_c`）；空 `108600` 与非空 `108600` 共存时优先非空（VDF/旧格式/兜底多场景）；双反斜杠 `D:\SteamLibrary` 解析、apps 缺 108600 仍检查库、注册表异常容忍、来源字段等。
- 四项 Mock 回归：**4/4 PASS**；见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包：PyInstaller onedir 重建成功；因使用 `ctypes`，`_internal` 新增 `_ctypes.pyd` 与 `libffi-8.dll`，目录版/ZIP 共 162 个文件（约 108.4 MB / 42.4 MB），ZIP 44,480,216 B、CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`。
- **原生交互冒烟说明**：本轮 CUA 桌面服务在启动打包版时多次超时（桌面存在既有系统“打开文件 - 安全警告”对话框），因此 **v1.6.0 未完成原生 GUI 交互冒烟**；没有据此宣称原生运行通过。探测/去重/择优/异常跳过逻辑由 116 项自动化测试（含 15 项 Steam 探测测试）覆盖；EXE 已构建完成并可通过后续桌面会话复验。

## 已知边界

- 盘符兜底只检查 C:–Z: 已挂载盘符顶层的 7 类固定位置，不做递归；其他自定义目录请在 `libraryfolders.vdf` 中记录或手动“浏览…”。
- 多个非空候选按**直接子目录数量最多**选择；这是轻量启发式，不保证每个工坊项内容完整。若选中的不是期望目录，请查看 `matches` 或手动指定。
- 空目录/仅空子目录的 `108600` 不视为有效；只有文件或空的空残留不会被选中。
- `GetLogicalDrives()` 不可用时回退逐盘 `Path.exists()`（仅 C–Z）；异常盘符静默跳过。
- 无权限/光驱未就绪/断开的网络盘不会弹窗或崩溃；可能会额外产生一次轻微存在性检查开销，但不做递归 I/O。
- 其余边界与前版相同：快照不绕过硬约束、版本识别为只读启发式、未签名包可能触发 SmartScreen 等。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.5.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.5.0)
