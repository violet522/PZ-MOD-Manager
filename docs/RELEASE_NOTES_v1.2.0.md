# PZ Mod Manager v1.2.0

发布日期：2026-12-23

本次新增 **`default.txt` 单机 MOD 清单备份副本** 导出：按《僵尸毁灭工程》单机 `Zomboid/mods/default.txt` 的标准结构生成文件，只通过“另存为”保存到用户自定义位置，绝不默认覆盖游戏目录中的原始清单。

## 下载

| 发布资产 | 大小 | 用途 |
| --- | ---: | --- |
| [PZModManager-windows-x64.zip](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.2.0/PZModManager-windows-x64.zip) | 约 42.3 MB | **推荐下载**。完整解压后运行 `PZModManager\PZModManager.exe` |
| [PZModManager.exe](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.2.0/PZModManager.exe) | 约 1.9 MB | 仅用于替换/更新已解压目录版的主程序；必须与 `_internal` 文件夹同级，不能单独运行 |
| [SHA256SUMS.txt](https://github.com/violet522/PZ-MOD-Manager/releases/download/v1.2.0/SHA256SUMS.txt) | SHA-256 校验值 |

`PZModManager-windows-x64.zip` 包含 `PZModManager.exe` 与完整 `_internal/` 运行库、内置 `rules.json`，共 160 个文件。发布包采用 onedir 模式，不依赖 PyInstaller onefile 运行时解压到系统临时目录。

## v1.2.0 新增：`default.txt` 单机 MOD 清单备份

- 导出中心的“单机纯 ID 清单”区域新增 **“导出 default.txt 备份副本…”** 按钮。
- 生成文件遵循单机 `Zomboid/mods/default.txt` 实际结构：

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

  - `mods` 严格按当前 `SortResult.order`（先加载的在前），只包含已启用且已排序的 `mod_id`；
  - `maps` 按同一加载顺序从启用 MOD 的有效层 `media/maps/<文件夹>` 收集（大小写不敏感去重）；示例数据中 `MapExpansion/media/maps/OverTheRiver` → `map = OverTheRiver,`；不凭空添加原版地图，也不读取/猜测旧 `mapOrder`；
  - 没有地图时仍保留 `maps { }` 区块；输出采用 4 空格缩进与结尾换行。
- **只读安全与显式另存**：
  - 点击按钮**只弹出“另存为”**，默认文件名 `default-backup.txt`，起始位置为用户文档目录，而非游戏目录；未确认目标路径前不写任何文件。
  - 即使手动在另存为对话框选中游戏原始路径，`export_default_backup()` 也会在写盘前拒绝任何以 `Zomboid/mods/default.txt` 结尾的目标（匹配 `%userprofile%\Zomboid\mods\default.txt` 及任意盘符的同类路径），并提示改存到桌面或独立备份目录。
  - 继续受现有只读保护：拒绝 `.ini`、`console.txt`、`coop-console.txt` 与已扫描 MOD / 工坊 / 本地 mods 目录；使用临时文件 + `os.replace` 原子写入。
  - 保存成功后抽屉底部显示完整路径、`VERSION = 1 / mods / maps` 结构说明与“未写入或覆盖游戏目录中的 default.txt”提示。
- **校验口径与 `Mods=` 一致**：
  - 硬约束失败（循环依赖、缺前置等）或仍有未忽略的阻断性 ERROR 时，按钮禁用；直接调用导出入口会在弹出另存为前显示原因；Worker 写盘前还会重算并验证。
  - 明确忽略互斥 ERROR 且硬约束有效后，`default.txt` 备份与服务端片段同步放行。

## 全部功能（累计）

- 单机纯 ID 清单：换行 / `;` / `,`，支持剪贴板复制与 `.txt` 另存。
- `default.txt` 备份副本：标准 `VERSION / mods / maps` 结构，仅另存为并防误覆盖游戏原文件。
- 参考清单 / 存档 Diff：支持 JSON 报告、纯 ID 清单与只读 INI 的 `Mods=`，后台解析，新增/缺失移除/相对顺序变化可视化并一键复制 Markdown 摘要。
- MOD 冲突检查、依赖硬约束、智能分层排序与锁定、Build 42 选层、日志诊断与 MOD 反查、Markdown / JSON 报告、`Mods=` / `WorkshopItems=` 服务端片段、路径预设与规则文件导出。

## 安装与使用

1. 下载并完整解压 `PZModManager-windows-x64.zip`（不要只复制 EXE）。
2. 双击 `PZModManager\PZModManager.exe`。首次在未签名环境下启动可能触发 Windows SmartScreen，请确认文件来源后按系统提示选择“更多信息 → 仍要运行”。
3. 填写或自动探测工坊目录（Steam `steamapps\workshop\content\108600`）与本地 MOD 目录（`C:\Users\<你>\Zomboid\mods`），选择目标版本，点击“扫描并检查”。
4. 打开 **导出中心**（`Ctrl+E`），在“单机纯 ID 清单”区域点击 **“导出 default.txt 备份副本…”**，选择桌面或独立备份目录保存。
5. 备份文件不会自动应用；如将来需要恢复，请自行核对后手动复制到游戏目录的 `Zomboid\mods\default.txt`（建议先保留原文件备份）。

## 校验值

```text
SHA256 (PZModManager-windows-x64.zip) = 3B8967793E3DAF83B165DC8B5D520FEA34E2BF6CB3465FE79A31D3EB64E5F6C4
SHA256 (PZModManager.exe)             = CCD9EA65209E5323ED2AEE9FC192A09D739E5C97144029E5DF54614780622CAF
```

PowerShell：

```powershell
Get-FileHash .\PZModManager-windows-x64.zip -Algorithm SHA256
Get-FileHash .\PZModManager.exe -Algorithm SHA256
```

## 验收记录

- 自动化测试：**82 passed**（v1.1.0 的 76 项 + v1.2.0 新增 6 项）。
  - 核心新增 4 项：`default.txt` 标准结构/`mods` 顺序/`maps` 收集去重/空 maps 区块；Worker 写出、循环依赖与缺前置阻断；互斥 ERROR 阻断与忽略后放行；`Zomboid/mods/default.txt` 目标保护、MOD 根目录与 `.ini` 拒绝。
  - GUI 新增 2 项：真实按钮只弹一次另存为、保存路径/内容/底部提示，手动选择游戏路径被 Worker 拒绝且不产生文件；排序失败时按钮禁用、直接调用在另存为之前被拦截。
- Mock 回归：**4/4 PASS**（循环依赖、缺必需前置、高风险文件覆盖 + `translate/` 不误报、锁定后智能排序），见 [docs/regression_results.json](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/regression_results.json)。
- 打包版实测：Windows 原生启动最终 onedir EXE 并完成有效示例只读扫描（6 个 MOD / 8 个待检文件）；打开导出中心后，可访问性树确认“导出 default.txt 备份副本…”按钮、提示“另存为备份副本（VERSION / mods / maps），不会覆盖游戏目录的原始 default.txt。”以及页脚 `PZ Mod Manager 1.2.0 · PySide6`。
- 发布包：目录版 160 个文件 / 约 108.3 MB（exe 1,926,499 B）；ZIP 160 个文件条目 / 44,347,785 B（约 42.3 MB），CRC 校验通过；目录与 ZIP 内均无 `debug.log`、`__pycache__`、测试、示例数据、截图、文档、spec 或 `.venv`。

说明：`debug.log` 是本机搜狗输入法在窗口获得焦点时写入启动目录的第三方诊断日志，不是本程序生成，也不随包分发。若重新启动后出现，重新压缩前删除即可。

## 已知边界

- `default.txt` 备份只生成当前启用且排序通过的 MOD 与它们的地图文件夹；不会自动替换、同步或修复游戏目录中的 `default.txt`，也不会读取旧存档的 `mods.txt`。
- `maps` 由启用 MOD 的 `media/maps/<文件夹>` 推导，不包含原版地图条目，也不保留旧 `mapOrder`；如你的游戏版本需要额外地图条目，请手动核对后再使用。
- 参考 `.ini` 仅解析含 `Mods=...` 文本行的配置；纯二进制存档或没有 `Mods=` 行的文件不支持，会明确报错而不会写回。
- Diff 仅比较当前已启用、已排序的模组列表与参考文件的 MOD 列表，不比较工坊号、文件内容或存档世界数据。
- 发布包未做代码签名，跨机器分发时可能触发 Windows SmartScreen。

完整文档：[README](https://github.com/violet522/PZ-MOD-Manager/blob/main/README.md) · [架构与线程边界](https://github.com/violet522/PZ-MOD-Manager/blob/main/docs/ARCHITECTURE.md) · [v1.1.0 发布说明](https://github.com/violet522/PZ-MOD-Manager/releases/tag/v1.1.0)
