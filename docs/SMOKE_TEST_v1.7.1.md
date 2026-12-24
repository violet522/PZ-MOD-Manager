# v1.7.1 便携版 onedir 构建与冒烟记录

日期：2026-12-24

## 构建产物

| 项目 | 结果 |
| --- | --- |
| 构建命令 | `.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath dist --workpath build\_pyinstaller build\pz_mod_manager.spec` |
| 便携目录 | `dist\PZModManager\`（`PZModManager.exe` + `_internal\`） |
| 便携目录文件/体积 | **38 个文件 / 60,269,358 B（57.48 MiB）**（v1.7.0 为 162 文件 / 108.5 MiB） |
| EXE | 1,984,396 B；SHA-256 `1d3b0abe6205fbb287c0ef5568bcf95902a772ad0aaa5e8352e3077120525382` |
| ZIP | `dist\PZModManager-windows-x64.zip`；38 个条目，23,847,365 B（22.74 MiB），CRC 校验通过；SHA-256 `c3a7480cafbbf72ad6ae0ff2ef4ecefb05678165304447f20f55bcda8ab7e484` |
| 发布包内排除项 | `last_state.json`、`debug.log`、`__pycache__`、`.pytest_cache`、测试、示例、截图、文档、spec、`.venv` |
| 内置规则 | `_internal\rules.json` 与源码 `rules.json` SHA-256 一致 |

### 精简项（spec 内可复现过滤）

构建日志：`[trim] removed 119 optional PySide6/Qt files`。

| 类别 | 移除内容（约） | 说明 |
| --- | --- | --- |
| 软件 OpenGL | `opengl32sw.dll` 19.68 MB、`Qt6OpenGL.dll` 1.88 MB | 应用仅用 Qt Widgets 栅格/D2D 绘制，无 QOpenGLWidget/QtQuick；反向依赖检查仅 Quick 引用 Qt6OpenGL |
| QML / Quick / 虚拟键盘 | `Qt6Quick.dll`、`Qt6Qml*.dll`、`Qt6VirtualKeyboard.dll` | 应用未导入 QtQml/QtQuick/QtVirtualKeyboard；无 QML 界面 |
| PDF / Network / SVG | `Qt6Pdf.dll`、`Qt6Network.dll`、`QtNetwork.pyd`、`Qt6Svg.dll`（含 qpdf/qsvg 插件） | 无网络、PDF 或 SVG 功能；应用图标自绘 QPixmap |
| 翻译 | `PySide6\translations\` 94 个 `.qm`（5.99 MB） | 未安装 QTranslator / 未加载 Qt 翻译；应用中文为自绘文案 |
| 非必需插件 | `imageformats`（10 个）、`tls`、`generic`、`networkinformation`、`iconengines`、`platforminputcontexts`、`platforms\qoffscreen.dll` | 无外部图片/网络/TLS/虚拟键盘/触屏需求；offscreen 仅测试用 |

**保留**：`PySide6\Qt6Core/Gui/Widgets`（DLL 与 `.pyd`）、`platforms\qwindows.dll` + `qdirect2d.dll` + `qminimal.dll`、`styles\qmodernwindowsstyle.dll`、`shiboken6`、Python 3.12 运行库、`libcrypto`/`libffi`/`_hashlib`/`_ctypes`、`rules.json`。

## 冒烟环境

- 真实 Windows 桌面，C 盘与副盘 **D:**；本机无 Steam 注册表项/Steam 安装目录。
- 临时构造真实多盘符层级（验证不存在后创建，测试后删除并复核不存在）：
  - `C:\SteamLibrary\steamapps\workshop\content\108600\`：**空目录残留**
  - `D:\SteamLibrary\steamapps\workshop\content\108600\`：复制 `sample_data\valid\workshop\108600` 的 3 个工坊 MOD（CoreFramework / WeaponPack / MapExpansion）
- 本地 MOD 目录：`sample_data\valid\local\mods`（MechanicsTweaks / ChineseAlt / ChineseWeapons）；共 6 个 MOD。
- 导出目标：`smoke_exports\`（与便携目录分离）。
- CUA 无法直接通过 `getApp(exe)` 启动本机未签名新 EXE（会触发 Windows“打开文件 - 安全警告”，未通过/未操作该提示）；改用本地 Python `subprocess.Popen`（CreateProcess）启动同一最终 EXE，再由 CUA `getApp` 附着已运行窗口完成全部 UI 交互。`getScreenshot` 对 PZModManager 窗口持续返回 `WINDOW_CHANGED`，因此视觉截图未能留存；以下 UI 断言来自实时 UIA 树、进程响应状态与落盘文件。

## 冒烟逐项结果

### 1. 冷启动与界面渲染 — PASS（UIA 树与交互验证）

- 去掉 119 个可选 Qt 文件后，直接启动最终 `dist\PZModManager\PZModManager.exe`，进程 `Responding=True`，主窗口标题正常。
- 启动后 UIA 树完整：规则提示 `规则 v1.0 · 6 层 · 4 条日志模式`、版本提示、自动探测/保存状态/载入状态/扫描并检查等按钮、导出中心、Tab（模组与排序、冲突诊断、日志诊断）均存在；启动 bootstrap 自动探测成功。
- 扫描后 6 行表格与详情渲染：行 01–06 顺序、名称、分层、文件数、锁定与禁用状态均可在 UIA 树读取；Tab 计数 `6/6`；详情显示 `CoreFramework` 及 D 盘工坊真实路径。无崩溃、无缺失模块报错。
- 视觉截图未取得（CUA `WINDOW_CHANGED`），但窗口可交互、控件与表格数据完整，说明 QtCore/Gui/Widgets 与平台/样式依赖保留正确。

### 2. 多盘符自动探测 — PASS

- 启动 bootstrap：工坊路径 `D:\SteamLibrary\steamapps\workshop\content\108600`；来源提示 `（工坊来源：drive_fallback）`；状态栏 `… 工坊来源：drive_fallback。`；空 C 残留未被选中。
- 点击「自动探测」后：来源提示 `自动探测完成：已填入工坊 108600 与本地 MOD 目录（drive_fallback）`；状态 `自动探测完成：已更新路径；… 工坊来源：drive_fallback。`；`workshopPathEdit` 仍为 D 盘正确路径。

### 3. 启用/排序状态保存与重开恢复 — PASS

1. 首次扫描后，同级 `dist\PZModManager\last_state.json` 自动创建（基线：6 启用、0 禁用）。
2. 通过表格勾选（UIA 元素点击）停用 `ChineseWeapons`：Tab `5/6`，同级 `last_state.json` 立即更新为 `enabled_mod_ids` 5 项、`disabled_mod_ids: ["ChineseWeapons"]`。
3. 通过「载入状态」UI 加载 `smoke_exports\smoke_state.json`（启用顺序 `CoreFramework → WeaponPack → MechanicsTweaks → ChineseAlt → MapExpansion`、禁用 ChineseWeapons、锁定 ChineseAlt），状态 `已载入状态快照：启用 5、禁用 1、锁定 1。手动顺序通过全部硬约束…`；`last_state.json` 同步为上述顺序、禁用与锁定。
4. 正常关闭窗口后读取 `last_state.json`：内容保持，见 `smoke_exports\last_state.after_reopen_close.json`。
5. 重新启动最终 EXE → 自动探测 D 工坊；设回本地 MOD 目录并点击「扫描并检查」→ 状态 `已自动恢复上次状态：启用 5、禁用 1、锁定 1。手动顺序通过全部硬约束；可以继续拖拽、或点击“智能排序”按分层权重重排。`
6. 重开后表格核对：01 CoreFramework、02 WeaponPack、03 MechanicsTweaks、04 为锁定状态 `已锁定` 的 ChineseAlt、05 MapExpansion、06 为禁用（行号 `—`）的 ChineseWeapons；Tab `5/6`。再次正常关闭，`last_state.json` 保持相同内容。

> 说明：启用状态由表格勾选修改；顺序/锁定由「载入状态」快照修改（CUA 截图不可用使坐标拖拽无法执行；拖拽防抖/缓存已有自动化测试覆盖）。重开自动恢复通过同级 `last_state.json` 实际验证。

### 4. 另存为导出纯 ID 清单与 default.txt 备份 — PASS

- 导出中心显示 `排序有效 · 可以导出`，清单预览为当前 5 个启用 MOD，顺序 `CoreFramework / WeaponPack / MechanicsTweaks / MapExpansion / ChineseAlt`。
- 点击「保存为 .txt…」→ 原生「保存单机纯 ID 清单（换行…）」对话框 → 指定 `smoke_exports\manifest-newline.txt` → 保存成功（65 B）：

```text
CoreFramework
WeaponPack
MechanicsTweaks
MapExpansion
ChineseAlt
```

- 点击「导出 default.txt 备份副本…」→ 原生「导出 default.txt 备份副本（仅另存为，不写入游戏目录）」对话框 → 指定 `smoke_exports\default-backup.txt` → 保存成功（177 B）：

```text
VERSION = 1,

mods
{
    mod = CoreFramework,
    mod = WeaponPack,
    mod = MechanicsTweaks,
    mod = MapExpansion,
    mod = ChineseAlt,
}

maps
{
    map = OverTheRiver,
}
```

- 默认另存为名分别为 `singleplayer-mods-newline.txt` 与 `default-backup.txt`，起始目录非 `Zomboid` 游戏目录；导出仅在 `smoke_exports` 落盘。
- 只读核对：D 盘工坊夹具仍为 3 个 `mod.info`，无新增/修改文件；`sample_data\valid\local\mods` 无新增 `last_state.json`/`debug.log` 或其它文件；游戏目录/存档未被访问或修改（本机无游戏目录）。导出后 `dist\PZModManager` 只新增允许的 `last_state.json`（已随清理移除）与 0 字节系统 IME `debug.log`。

## 清理与最终状态

- 临时夹具 `C:\SteamLibrary`、`D:\SteamLibrary` 已删除并复核 `Exists=False`。
- `dist\PZModManager\last_state.json`、`debug.log` 已删除；便携目录最终 38 文件 / 60,269,358 B；ZIP 38 条目 / 23,847,365 B。
- 冒烟证据保留于工作区 `smoke_exports\`（不进入发布包）：`manifest-newline.txt`、`default-backup.txt`、`smoke_state.json`、`last_state.after_reopen_close.json`。

## 最终自动化检查

- `pytest -q`：**125 passed**（本地与 GitHub 克隆副本）
- `pyflakes main.py core ui tests`：**exit 0，无告警**
- `tests\run_regression_checks.py`：**4/4 PASS**
