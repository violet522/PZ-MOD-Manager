# PZ Mod Manager v1.8.0 — 硬前置与可选顺序约束拆分

发布日期：2026-12-25

本版本解决“未安装可选联动/补丁 MOD 时，顺序类约束被当成硬约束而阻断智能排序与导出”的问题。
`require` 仍是真正的硬前置；`loadModAfter` / `loadModBefore`、`manual_overrides.force_after` / `force_before`
以及新增的 `optional_*` 规则默认是**条件顺序约束**：只有声明方与目标模组都在当前启用集合中时才生效。

## 1. 约束语义

| 情况 | 结果 | 是否阻断排序/导出 |
| --- | --- | --- |
| `A require B`，B 未安装 | `MISSING_REQUIRE` / `ERROR`；`SortResult.ok=false` | **阻断** |
| `A require B`，B 已安装但未启用 | `DISABLED_REQUIRE` / `ERROR`；`SortResult.ok=false` | **阻断** |
| 顺序约束（before/after）任一方未安装或未启用 | `SKIPPED_OPTIONAL_RULE` / `INFO`；`SortResult.ok` 不受影响 | 不阻断 |
| 顺序约束双方均已启用 | 加入拓扑边，严格保证先后；手动顺序违反 → `ok=false` | 违反时阻断 |
| 双方均启用的顺序约束形成环 | `CIRCULAR_DEPENDENCY` / `ERROR`；`ok=false` | 阻断 |
| 任一方未启用的顺序约束（即使单独看会成环） | 不进入建图，只记 INFO 跳过 | 不阻断 |
| `manual_overrides.force_layer` 目标缺失/未启用或层未定义 | `ERROR` | 阻断 |

硬约束保持：`require`、`incompatible`（双方启用）、`force_layer`、已生效边形成的环/自环、重复 `mod_id` 等。
`sort_result.ok == True` 且 `CheckResult.error_count == 0` 时导出可用；INFO 跳过不会进入阻断口径。

### 兼容的旧字段（语义调整）

- `mod.info` 的 `loadModAfter` / `loadModBefore`：默认按条件顺序约束处理。目标不存在或已安装但未启用不再报 `MISSING_ORDER_TARGET` / ERROR，只记 INFO；双方启用时边依旧严格生效。
- `rules.json` 的 `manual_overrides.force_after` / `force_before`：默认按条件顺序约束处理。声明方或目标缺失/未启用只记 INFO；双方启用时严格生效；`force_layer` 不变。
- 已移除顺序目标的 ERROR 代码 `MISSING_ORDER_TARGET` 不再产生（常量保留用于兼容旧报告/导入）；`MISSING_OVERRIDE_TARGET` 仍用于 `force_layer` 硬覆盖目标缺失。

### 新增显式可选顺序规则（`rules.json`，全部可选）

```json
{
  "optional_after": { "MainWeapon": ["OptionalPatch"] },
  "optional_before": { "OptionalAddon": ["MainWeapon"] }
}
```

- 值可为对象映射或成对数组 `[["声明方", "目标"], ...]`；键与目标大小写不敏感。
- 别名：`after_if_present` / `before_if_present`（顶层或 `manual_overrides` 内）、`optional` 对象、`optional_constraints` / `optional_rules` 数组。
  - `{"mod_id": "MainWeapon", "after": ["OptionalPatch"], "before": ["Other"]}`
  - `{"after_if_present": {"MainWeapon": ["OptionalPatch"]}}`
  - `{"owner": "OptionalAddon", "target": "MainWeapon", "relation": "before"}`
- 以上均只在双方启用时加入拓扑边；任一方未安装/未启用只生成 INFO 跳过记录。
- 内置 `rules.json` 保持逐字节不变（与用户提供的原始文件一致）；未配置新字段时 `optional_after` / `optional_before` 为空。

## 2. 可观测性

- `SortResult.skipped_optional_rules: list[str]`、`SortResult.skipped_optional_count`；`SortResult.to_dict()` 包含同名字段。
- `CheckResult.skipped_optional_rules` / `skipped_optional_count`；每条跳过记录为 `SKIPPED_OPTIONAL_RULE` / **INFO** 冲突诊断，可在“冲突诊断 → INFO”查看。
- `AnalysisResult.skipped_optional_rules` / `skipped_optional_count`。
- JSON 报告：`rules.skipped_optional_rules`、`summary.skipped_optional_rules`、`rules.constraint_semantics`（hard / optional_order）；`rules.precedence` 与 Markdown 报告同步说明新语义，Markdown 列出逐条跳过原因。
- 状态栏：
  - 智能排序完成：`智能排序完成：全部硬约束满足，服务端配置片段已更新。 已跳过 N 条未安装/未启用可选 MOD 的约束。`
  - 手动顺序 / 扫描完成 / 有阻断错误时也会追加同样的跳过数量；悬停可查看逐条原因。
  - 不弹窗、不写入任何 MOD/存档；详细诊断仍走现有只读 INFO 列表。

## 3. 修改文件清单

| 文件 | 核心改动 |
| --- | --- |
| `core/constraints.py`（新增） | `resolve_conditional_order_constraints()`：解析 mod.info 的 after/before、`manual_overrides.force_after/before` 与 `optional_*`，按启用集合返回有效边与 `SkippedOptionalRule`（含来源、关系、声明/目标状态、消息、group key）；大小写不敏感。 |
| `core/models.py` | `RulesConfig.optional_after/optional_before` 与规范化解析（`optional_after`、`optional_before`、`after_if_present`、`before_if_present`、`optional`、`optional_constraints`、`optional_rules`、`manual_overrides` 内别名）；`SortResult.skipped_optional_rules`；`CheckResult.skipped_optional_rules`；`ISSUE_SKIPPED_OPTIONAL_RULE = "SKIPPED_OPTIONAL_RULE"`；旧常量保留。 |
| `core/sorter.py` | `_prepare` 先收集硬 `require` 错误，再用条件约束解析器建边；跳过项只进 `skipped_optional_rules`，不进 `problems`；`SortResult` 返回跳过列表；docstring 更新。 |
| `core/checker.py` | 移除 after/before 缺失的 ERROR 逻辑与 force_after/before 的硬覆盖 ERROR 循环；改为生成 `SKIPPED_OPTIONAL_RULE` / INFO；`require`、`incompatible`、`force_layer`、循环检查保留。 |
| `ui/workers.py` | `AnalysisResult.skipped_optional_rules` / `skipped_optional_count` 透传。 |
| `ui/main_window.py` | 扫描完成/分析完成状态栏追加跳过数量；tooltip 列出逐条原因；不新增弹窗、不改变异步架构。 |
| `ui/widgets/rules_dialog.py` | 规则编辑对话框文案更新：硬前置 vs 条件顺序，force_after/before 缺失仅 INFO 跳过。 |
| `core/exporter.py` | 版本 1.8.0；报告新增 `optional_*`、`skipped_optional_rules`、`constraint_semantics`；`precedence` 更新；Markdown 列出跳过项并更新说明。 |
| `ui/widgets/export_drawer.py` | footer 版本 1.8.0。 |
| `tests/test_core.py` | 更新旧“缺失顺序目标即硬错误”断言；新增 5 项：可选缺失/未启用/声明方未启用仅 INFO、双方启用严格排序（含与分层相反/手违阻断/rules optional_after/optional_before）、硬 `require` 缺失仍阻断清单/配置/default 导出、可选环分启用/未启用、alias 解析与往返。 |
| `tests/test_gui.py` | 更新硬依赖停用测试；新增“可选顺序目标缺失 → 导出可用 + 状态栏/智能排序提示 + tooltip 逐条原因 + 无弹窗”；更新报告 precedence 断言与状态栏“已跳过”断言区分可选跳过与已移除 MOD 提示。 |
| `tests/generate_mock_mods.py` | `StrayOrder` 说明改为缺失可选顺序目标（INFO）。 |
| `docs/regression_results.json` | 按新语义重新运行四项 Mock 回归（4/4 PASS；结果与上一版一致）。 |
| `README.md`、`docs/ARCHITECTURE.md` | 语义、配置示例、导出阻断口径、测试覆盖与 v1.8.0 摘要。 |
| `docs/RELEASE_NOTES_v1.8.0.md`、`docs/SHA256SUMS-v1.8.0.txt` | 本发布说明与校验值。 |

`rules.json` 文件本身未修改（sha256 仍为 `f3a20b523f61385ad14b18a21834fef62205ffd3ff9a9e7b19545495af9a408b`）。

## 4. 验证结果

- `pytest -q`：**131 passed**（原 125 项 + 本版本新增 6 项）。
- `pyflakes main.py core ui tests`：**exit 0，无告警**。
- `tests/run_regression_checks.py --sample-dir sample_data --json-out docs/regression_results.json`：**4/4 PASS**。
- GUI 测试以 `QT_QPA_PLATFORM=offscreen` 运行真实 Qt 事件：新增的缺失可选约束用例验证导出可用、状态栏“已跳过 1 条…”提示、tooltip 含原因、无错误弹窗；硬前置停用用例验证仍为 ERROR 并锁定导出。
- 本批次未重复进行原生 EXE 手动冒烟；功能正确性由上述自动化测试覆盖，发布包为重新构建的 v1.8.0。上一版原生冒烟记录与限制见 `docs/SMOKE_TEST_v1.7.1.md`。

## 5. 构建产物（v1.8.0）

- 便携目录 `dist/PZModManager/`：**38 个文件 / 60,278,070 B（57.49 MiB）**，EXE 1,993,108 B。
- ZIP `dist/PZModManager-windows-x64.zip`：**38 个条目 / 23,856,229 B（22.75 MiB）**，CRC 校验通过；沿用 v1.7.1 精简规则（`[trim] removed 119 optional PySide6/Qt files`）。
- 包内 `_internal/rules.json` 与源码逐字节一致；无 `last_state.json`、`debug.log`、`__pycache__`、测试/示例/截图/文档/spec/`.venv`。
- 版本仅更新为 1.8.0；打包配置（`build/pz_mod_manager.spec`）未改变。

| 资产 | 大小 | SHA-256 |
| --- | ---: | --- |
| `PZModManager-windows-x64.zip` | 23,856,229 B | `f0775b15968cca75ce12337618183564e846079cfef3e2084a1e01b2a2544c0b` |
| `PZModManager.exe` | 1,993,108 B | `a95eb75872668c26c15b877ee7bb9de7a2ac94a7db9c7ccf422b2d6b2dc78169` |
