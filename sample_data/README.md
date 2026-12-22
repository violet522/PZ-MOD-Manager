# 合成示例数据

本目录全部由 [`tests/generate_mock_mods.py`](../tests/generate_mock_mods.py) 生成，不包含真实工坊模组、游戏资源或用户数据。

| 目录 | 用途 |
| --- | --- |
| `valid/` | 6 个可满足全部硬约束的模组：框架 → 内容（被 `loadModBefore` 强制排在机制层前）→ 机制 → 地图 → 两个纯汉化覆盖层；三份汉化共享翻译文件路径但不产生文件冲突；`ChineseAlt` 只含被忽略路径，待检文件数为 0。 |
| `issues/` | 循环依赖、缺必需前置、缺 `loadModAfter` 目标、显式互斥、高风险文件覆盖、同一地图目录重叠、重复 `ID` 的副本。两个 `TwinMod` 副本还提供内容不同的同路径 `media/lua/shared/TwinShared.lua`，用于验证“重复 ID 同时启用时覆盖胜负/排名不确定”的提示。默认只启用重复 ID 的第一个目录，因此重复项是警告；同时勾选两个副本才会变成错误并阻止排序。 |
| `b42/` | `B42Overhaul` 同时有旧结构根、`common`、`42`、`42.13`、`42.25`；`B42Local` 有 `common` + `42.13`；还有只含未来 `42.25` 的无 `common` 模组、仅有旧结构的模组。 |
| `logs/` | `issues` 场景的合成 `console.txt` 与 `coop-console.txt`，覆盖规则中的 4 类报错与堆栈。 |
| `presets/` | 三个路径预设（JSON）。路径相对于预设文件本身；`valid` 与 `b42` 的日志位置指向 `issues/logs`。 |

重新生成：

```powershell
python tests\generate_mock_mods.py --output sample_data --scenario all
```

加载示例：启动程序 → “路径预设 ▾” → “载入路径预设…” → 选择 `presets/valid.json` → “扫描并检查”。想直接看报错，载入 `presets/issues.json` 后扫描即可（默认结果包含 8 个错误与 1 个重复安装警告）；在该场景的模组页点“全部启用”会同时激活重复 ID 的两个副本，把重复警告升级为错误，并使 `TwinShared.lua` 的文件覆盖胜负与排序排名标记为不确定。
