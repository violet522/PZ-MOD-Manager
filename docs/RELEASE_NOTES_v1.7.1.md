# PZ Mod Manager v1.7.1

发布日期：2026-12-24

本版本为 **批次 3：便携版 onedir 打包与冒烟验证**。在功能代码（v1.7.0）不变的前提下，精简了 PySide6/Qt6 打包内容，并对最终便携版 EXE 做了多盘符自动探测、同级 `last_state.json` 恢复和「另存为」导出冒烟。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.7.1/PZModManager-windows-x64.zip) | **约 22.7 MB**（较 v1.7.0 减少约 46%） | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.7.1/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.7.1/SHA256SUMS.txt) | SHA-256 校验值 |

## 构建产物与精简

| 项目 | v1.7.0 | v1.7.1 | 变化 |
| --- | ---: | ---: | ---: |
| 便携目录文件数 | 162 | **38** | -124 |
| 便携目录体积 | 108.5 MiB | **57.48 MiB**（60,269,358 B） | **-51.0 MiB（约 -47%）** |
| ZIP 大小 | 44,488,377 B | **23,847,365 B（22.74 MiB）** | **约 -46.4%** |
| EXE | 1,984,397 B | 1,984,396 B | 基本不变 |

构建日志：`[trim] removed 119 optional PySide6/Qt files`。精简规则写在 `build/pz_mod_manager.spec` 的 Analysis 后过滤段，可复现：

- 删除软件 OpenGL：`opengl32sw.dll`（19.68 MB）+ `Qt6OpenGL.dll`（1.88 MB）；
- 删除 QML/Quick/VirtualKeyboard：`Qt6Quick.dll`、`Qt6Qml*.dll`、`Qt6VirtualKeyboard.dll`；
- 删除 PDF/Network/SVG：`Qt6Pdf.dll`、`Qt6Network.dll`、`QtNetwork.pyd`、`Qt6Svg.dll`；
- 删除 `PySide6\translations\`（94 个 `.qm`，5.99 MB）；
- 删除非必需插件：`imageformats`（10 个）、`tls`、`generic`、`networkinformation`、`iconengines`、`platforminputcontexts`、`platforms\qoffscreen.dll`。

**保留**：`Qt6Core/Gui/Widgets`、`QtCore/Gui/Widgets.pyd`、`platforms\qwindows.dll` / `qdirect2d.dll` / `qminimal.dll`、`styles\qmodernwindowsstyle.dll`、`shiboken6`、Python 3.12 运行库、`libcrypto`/`libffi`/`_hashlib`/`_ctypes`、`rules.json`。反向依赖检查确认被移除的 Qt 模块只被其它被移除模块/插件引用，未被保留的 QtCore/Gui/Widgets 静态依赖。

最终便携目录 38 文件 / 60,269,358 B；ZIP 38 条目 / 23,847,365 B，CRC 校验通过；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`；内置规则与源码一致。

## 冒烟验证（最终便携版）

详细记录、原始 UI 断言与导出文件见 [docs/SMOKE_TEST_v1.7.1.md](SMOKE_TEST_v1.7.1.md)。

| 项目 | 结果 | 关键证据 |
| --- | --- | --- |
| 冷启动与界面渲染 | **PASS**（UIA 树/交互；无视觉截图） | 精简后 EXE 正常启动、`Responding=True`；规则提示、版本提示、全部按钮/Tab/导出中心与 6 行自绘表格在 UIA 树中完整可读，扫描后详情显示 CoreFramework 与 D 盘路径；无缺失模块/崩溃 |
| 多盘符自动探测 | **PASS** | 临时构造 `C:\SteamLibrary\...\108600` 空残留 + `D:\SteamLibrary\...\108600` 非空工坊（3 个示例 MOD）；启动页与点击「自动探测」后均选中 **D 盘**路径，提示 `（drive_fallback）`、状态 `工坊来源：drive_fallback`；空 C 未误选；夹具已删除并复核不存在 |
| 同级 `last_state.json` 恢复 | **PASS** | 表格勾选停用 `ChineseWeapons` → 同级文件立即写 `disabled_mod_ids`；经「载入状态」设置自定义顺序（ChineseAlt 在 MapExpansion 前）与锁定 ChineseAlt → 文件同步；正常退出后保持；重开扫描显示 `已自动恢复上次状态：启用 5、禁用 1、锁定 1。手动顺序通过全部硬约束…`，表格行序/锁定/禁用行与文件一致；再次退出状态不变 |
| 另存为纯 ID 清单 / default.txt | **PASS** | 经原生「另存为」保存 `smoke_exports\manifest-newline.txt`（65 B，5 行纯 ID 按序）与 `smoke_exports\default-backup.txt`（177 B：`VERSION = 1,` / `mods` 5 项 / `maps OverTheRiver`）；默认名为 `singleplayer-mods-newline.txt` 与 `default-backup.txt`，起始目录非游戏目录；夹具与本地样本无任何新增/修改文件 |

说明：

- CUA 直接 `getApp(exe)` 启动本机未签名新 EXE 会触发 Windows“打开文件 - 安全警告”；未通过/未操作该安全提示。冒烟改用本地 CreateProcess 启动同一最终 EXE，再由 CUA 附着窗口完成全部交互。
- CUA `getScreenshot` 对该窗口持续返回 `WINDOW_CHANGED`，未能留存视觉截图；渲染/界面由实时 UIA 树、进程响应与表格/按钮实际交互验证。拖拽本身的防抖与缓存由自动化测试覆盖；本次状态顺序修改通过「载入状态」完成。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = C3A7480CAFBBF72AD6AE0FF2EF4ECEFB05678165304447F20F55BCDA8AB7E484
SHA256 (PZModManager.exe)             = 1D3B0ABE6205FBB287C0EF5568BCF95902A772AD0AAA5E8352E3077120525382
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 最终自动化检查

- **`pytest -q`：125 passed**（本地与 GitHub 克隆副本）
- **`pyflakes main.py core ui tests`：exit 0，无告警**
- **四项 Mock 回归**：4/4 PASS；见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)
- 本轮仅修改 `build/pz_mod_manager.spec`（缩减包体）、版本号/文案与文档；功能代码自 v1.7.0 未变。

## 已知边界

- 精简后的包仅支持 Qt Widgets 桌面渲染（本项目唯一使用的模式）；不包含 QML/Quick、QtNetwork/TLS、PDF、SVG 图片插件、Qt 翻译和软件 OpenGL 回退。若未来引入网络、SVG/图片文件加载、PDF 或 QML 功能，需同步移除相应 trim 规则并重新冒烟。
- `platforms\qwindows.dll`、`qdirect2d.dll`、`styles\qmodernwindowsstyle.dll` 与 QtCore/Gui/Widgets 必须保留；不要删除 `_internal\PySide6` 或 `shiboken6`。
- `debug.log` 仍可能由本机搜狗 IME 在窗口获得焦点时生成（0 字节或 IMK 诊断内容），非本程序写入；压缩前已删除，不应视为发布文件。
- 未签名 EXE 首次运行可能触发 Windows SmartScreen/安全警告；本轮未绕过系统安全提示。视觉截图与坐标拖拽受 CUA 窗口捕获 `WINDOW_CHANGED` 限制，已用 UIA/落盘文件与自动化测试交叉验证。
- 其余边界同 v1.7.0。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [冒烟记录](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/SMOKE_TEST_v1.7.1.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.7.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.7.0)
