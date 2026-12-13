---
description: 接入一个新 ERP 导出或修正错误映射：诊断路由，写声明或冻结 adapter，不改代码
agent: agent
argument-hint: 出问题的导出文件路径
---

# 适配数据（新导出 / 错误路由 / 错误映射）

文件：`${input:file:需要适配的导出文件路径}`。**全程用中文回复。**

核心原则：**支持新 ERP 是数据改动，不是代码改动。** 如果你发现自己想在 `.py` 里为某个客户的列名加 `if`，
停下 —— 它属于下面某个文件。

## 知识放在哪里（按优先级从高到低）

| 位置 | 作用 | 什么时候改 |
|---|---|---|
| 租户 config 的 `declarations.yaml`（默认工作区是仓库的 `config/declarations.yaml`） | 人说过的话：某字段取哪一列、门禁豁免（必须带到期日） | 一个导出的某列映射错了，且要可审阅、可追溯 |
| 本地 adapter 库 `~/.local/share/inventory-planning/adapters/`（Windows 上是 `%USERPROFILE%\.local\share\inventory-planning\adapters\`；可用 `INVENTORY_PLANNING_ADAPTERS` 改） | 某个具体导出如何满足契约；首次运行自动起草，审阅后冻结 | 一个数据源整体固定下来 |
| `inventory_planning/ingest/contracts/*.yaml` | 每个规范字段**是什么意思**：别名、`never`、断言、取值域 | 一个别名对**所有** ERP 都成立时才加 |
| `inventory_planning/ingest/adapters/`（仓库内） | **只读**的通用模板 | 几乎不改 |

优先级：`declaration > frozen adapter > inferred mapping > config default`。

## 步骤

1. **诊断，不改任何东西**：
   ```
   .venv\Scripts\python -m inventory_planning.explain "<file>"
   ```
   读最后两段：哪些必需字段映射不上、哪些源列什么都没匹配上。通常答案就在那里。
2. **判断属于哪一类**：
   - 路由错了（PO 历史被当成 open PO 等）→ 多半是缺别名或判别列；看 explain 里输掉的契约为什么输。
   - 路由对、某字段映射错 → 写一条 `declarations.yaml` 的 `scope: mapping` 声明（按 `target.headers` 匹配，
     这样下个月同一报表的新文件也适用）；字段 `reason`、`by`、`at` 必填。
   - 主数据有产品族列但没映射上（`product_dimension` 报错）→ 有多个候选列（BU、产品线、物料组）时，
     **问用户哪一列才是"产品族"**，这是口径决定，不要替他选。
3. **SAP 的陷阱**：`Item` 在 SAP 里是行号（VBAP-POSNR、EKPO-EBELP…），**绝不要**把 `sku` 映射到 `Item`
   来消除 `required_field:sku` 错误 —— 那会产出一份全零且不报错的报告。找真正的物料号列。
4. **冻结**（数据源稳定后）：
   ```python
   from inventory_planning.ingest.registry import AdapterRegistry
   reg = AdapterRegistry()
   adapter = planner._intake.get("<doc_type>").adapter
   adapter.column_map["sku"] = "Material"   # 修正
   adapter.status = "verified"
   print(reg.save(adapter))                  # 打印写到的本地路径
   ```
   改已冻结的 adapter 时**升 `version`**，不要原地改。
5. **契约新增字段后**：已冻结的 adapter **不会**自动拿到新字段（冻结的 adapter 就是完整列映射）。
   检查每个可能服务该 doc_type 的冻结 adapter，补上映射并升版本。
6. **重跑验证**：用 `/ip-run`，确认 intake 行、键警告消失、对应 capability 变成 ✓。

## 物料替代（改号）

只有**替代清单**（两列：旧号、新号；可选 relation / ratio / effective_date / rationale）会合并物料。
item master 的后继物料列（SAP `MARC-NFMAT`）只会被**提议**、不会被应用。**不要**从数据里推断替代对。
包装/单位变了一定要问 `ratio`。

## 不要做

- 不要把真实导出或从中截取的行放进仓库；回归测试的夹具要**合成**出同样的"形状"
  （参考 `tests/test_mixed_formats.py` 的 `excel_mangled()`）。
- 不要把本地冻结的 adapter 复制进 `inventory_planning/ingest/adapters/` —— 它描述的是客户的业务，进 git 就等于发布。
- 不要把 `from material` / `to material` 加回 `substitution.yaml` 的别名（SAP 309 移库会被误当作替代）。
