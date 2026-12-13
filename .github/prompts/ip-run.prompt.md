---
description: 对一个文件夹里的 ERP 导出跑完整计划，并按顺序转述 intake、质量门、运行健康和行动清单
agent: agent
argument-hint: 导出文件所在的文件夹路径，可选 --tenant 名称
---

# 跑一次库存计划

输入：`${input:folder:导出文件所在的文件夹或文件路径}`。**全程用中文回复。** 先读
`.claude/skills/inventory-planning/SKILL.md` —— 那是完整的工作流，本提示只是入口和顺序。

## 1. 先确认三件事，再动手

- **工作区（租户）**：真实数据用 `--tenant prod`（或用户指定的名字）；没 `--setup` 过就先
  `inventory-plan --setup --tenant <名字>`。不给 `--tenant` 时写进默认工作区，用的是仓库里的 `config/`。
- **必需的信息**：需求（销售历史 **或** 预编时间序列）、库存快照、主数据（item master **或**
  计划员工作表，且要带产品族）。缺什么就按"信息"问，不要按文件名问；**不要问哪个文件是哪个** —— 路由会自己识别。
- **EXW 供应商**：问一句"有没有 EXW/工厂交货的供应商？" 有就写进租户 config 的
  `supplier_incoterm.json`；不知道就默认 FOB，并在总结里写明。

## 2. 运行

```
.venv\Scripts\inventory-plan "<folder>" --tenant <名字> --no-interactive
```

（macOS 用 `.venv/bin/inventory-plan`。）销售回填过的 S&OP 表加 `--sales-plan <文件>`；
要做库存目标分析加 `--target 5000000 --target-by 2026-12-31`。

输出很长，保存成文件再分段读。Windows 上重定向前**先设 UTF-8**，否则控制台里的 ✓ ⚠ 等符号
在 GBK/cp1252 下会让 Python 报 `UnicodeEncodeError`：

```
$env:PYTHONUTF8 = "1"
.venv\Scripts\inventory-plan "<folder>" --tenant <名字> --no-interactive *> run.log
```

`run.log` 放在仓库外（如 `$env:TEMP`）或确认它被 git 忽略 —— 它含真实 SKU 和金额。

## 3. 按这个顺序转述（顺序本身就是规则）

1. **Intake**：每个文件被识别成什么、置信度。出现 `⚠ Routed on a thin margin` 或文件类型不对 →
   先跑 `python -m inventory_planning.explain <文件>` 再继续。`OK` 不等于路由正确。
2. **键警告**：`keyed on only N distinct item number(s)` 或 "keys on something the other documents do not use" →
   **停下**，这会产出一份全是零却不报错的报告。转到 `/ip-adapt` 修映射。
3. **质量门**：BLOCK 会抛 `DataQualityError` 并停止 —— **原文转述**它的三句话（错在哪、会造成什么、怎么修）。
   **不要**建议 `--allow-degraded`，也不要改 `config/quality_gates.json` 的阈值。
4. **RUN HEALTH**："Do not rely on these"（SEVERE，含 "Not affected" 那行）放在任何数字之前；
   "Noted" 概括；"What this run could not measure" 列出缺失输入的具体后果。
5. **行动**：先点名每一个 `EXPEDITE-INBOUND`（货架在下一批到货前就空了 —— 要的是供应商确认船期和空运报价，不是下新 PO），
   再给 PURCHASE RECOMMENDATIONS SUMMARY，再给金额最大的 5 个动作。
6. **产物位置**：`planning_<run_id>.xlsx`（会议用的工作簿）和 `kpi_review_<run_id>.html`（带图的复盘）。
   需要深入解读就用 `/ip-interpret`。

## 4. 结束时

- 第一次接入的数据源：提议冻结 adapter（见 `/ip-adapt`），这样下次导入不用再猜。
- 用户对建议有接受/拒绝，提议用 `DecisionLog` 记录（尤其是拒绝及原因）—— 见 SKILL.md Step 4c。

## 不要做

- 不要在 `load_all` 之后手改 DataFrame 来绕过任何检查。
- 不要把真实导出文件复制进仓库、`tests/` 或 `sample_data/`；它们含未脱敏的客户/供应商/价格。
- 不要用 `date.today()` 解释"逾期" —— 运行以数据里最新日期为"现在"。
