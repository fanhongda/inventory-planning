---
description: 解读一次运行的产物（工作簿、KPI 复盘、运行健康），给出采购/库存/服务结论和可执行清单
agent: agent
argument-hint: 运行输出目录（含 planning_*.xlsx 的那个），留空则用最新一次
---

# 解读运行结果

输出目录：`${input:output:运行输出目录；留空用最近一次}`。**全程用中文回复。** 留空时，找最新的
`planning_*.xlsx`（默认工作区 `output/`；租户在 `%USERPROFILE%\.local\share\inventory-planning\tenants\<名字>\output\`）。

## 读什么、按什么顺序读

1. `run_health_<run_id>.md` —— **先读**。SEVERE 项（"Do not rely on these"）必须出现在你给的任何数字之前，
   连同它的 "Not affected" 那行（否则读者会以为整份报告都不可信）。
2. `quality_gates_<run_id>.json` —— 结构化的同一内容，`impacts` / `affected_outputs` 告诉你哪些表受影响。
3. `planning_<run_id>.xlsx` —— 用 openpyxl/pandas 读（`sheet_name=None`）。六个表：
   - **Forecast**：历史 + 6 个月预测，`model_used`、`vs_naive`（≥1.00 表示没赢过"重复上月"，别过度信任）。
   - **Parameters**：每个参数和它的来源（`*_source` 列：measured / item_master / planning_master / config）。
   - **Purchase**：`recommended_action`、`suggested_po_qty`、`pushout_open_po_qty`、`supply_gap_days`。
   - **Inventory**：实际 vs 应有（should-be）、`gap_value`、`days_of_supply`、`inventory_status`。
   - **S&IOP**：每个 SKU 一行，按月 demand/supply/closing/gap；`first_short_period` 是第一个低于安全库存的月份。
   - **How to read this**：每个表的说明，引用它而不是自己编。
4. `kpi_review_<run_id>.html` —— 服务（OTD 四分法）、库存 vs 策略、下单行为、补货节奏、前瞻风险、行动清单。
5. 需要时：`source_crosscheck_*.csv`（两个来源差 >25%）、`suggested_rules_*.md`（参数建议，**只是提议**）、
   `sop_worksheet_*.xlsx`（给销售填的表，不是报告）、`runs/<run_id>.json`（这次读了什么、用了什么配置）。

## 解读规则（每条都曾产出过"自信的错误数字"）

- **EXPEDITE-INBOUND 第一个说、逐个点名**：在下一批到货前就断货；要的是船期确认和空运报价。
- **过剩是毛额**，不与短缺相抵。
- **杠杆按年净收益排序**，不是按释放的库存；周度 review 常常订货成本比释放的现金更贵。
  降低交期**波动**通常比缩短交期**均值**更有效 —— 对供应商的诉求是"稳定"，不是"更快"。
- **OTD**：标题值只算已完成交付；"逾期但有库存"**不是**供应失败（是收货/催收问题，owner 不同）。两个读数都要报。
  按月 OTD 按**请求日期**分桶、含未完成行，所以比标题值低，这是设计如此。
- **"现在"是数据里最新的日期**，不是今天。
- **汇总一律按金额加权**：DIOH 是产品线库存金额 / 日 COGS，不是 SKU DIOH 的平均；预测准确度给**最大的金额偏差排名**，
  不给平均 MAPE。第一次运行时准确度"还无法衡量"，直说，**不要拿回测分数顶替**。
- S&IOP 的需求按**成本**计价，S&OP 工作表按**售价**计价 —— 两个都对，不能互相比较。
- 库龄只有在库存导出带 `inventory_age_days` / `last_movement_date` 时才是真库龄，否则是覆盖天数 —— 说明这个差别。
- 安全库存不会因为销售上调预测而下降（σ 仍用统计模型误差）—— 这是设计。
- 金额汇总前先确认**口径**（哪些物料、哪些业务单元）：库存导出可能是整个法人实体，计划只覆盖有需求的 SKU。
  和用户已知数字对不上时，先比较两边覆盖的人口，再怀疑计算。

## 输出格式

```
✅ 计划完成 — <N> 个 SKU
⚠️ 不要依赖：<SEVERE 项，各带 "不受影响" 的范围>
🚨 需加急到货：<每个 EXPEDITE-INBOUND：SKU、剩余覆盖天数、断货天数、已逾期数量>
🛒 行动汇总：采购 <N>（<qty>）｜为积压下单 <N>｜推迟在途 PO <N>（<qty>）｜保持 <N>
💰 库存：实际 <$> vs 应有 <$>（cycle/safety/pipeline），过剩 <$>（毛额），前 5 个驱动 SKU
📦 服务：OTD <x%>（公平口径）vs 朴素口径 <y%>，差额 = 有货未提的逾期
📈 预测：模型分布；vs_naive ≥ 1 的 SKU 数
📐 参数建议：<suggested_rules 路径>（仅提议，未应用）
❓ 这次无法衡量：<缺失输入及后果>
```

最后给 3–5 条本周可执行的动作，每条写明 owner（计划/采购/销售/仓库/主数据）。
