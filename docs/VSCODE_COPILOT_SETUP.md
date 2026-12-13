# 在 VS Code + GitHub Copilot 里使用 inventory-planning

这份是给人看的安装和使用指南。Copilot 读的那套说明都已经在仓库里了，**拉下代码就装好了**，
不需要往 VS Code 里复制任何东西。

## 这套东西由什么组成

| 文件 | Copilot 怎么用它 |
|---|---|
| `.github/copilot-instructions.md` | **每次对话自动加载**。仓库是什么、怎么跑、所有不能破坏的不变量 |
| `.github/prompts/ip-*.prompt.md` | **斜杠命令**。在 Chat 里输入 `/ip-` 就能看到 |
| `.github/instructions/*.instructions.md` | **按路径自动加载**。改 `ingest/` 或 `tests/` 下文件时附带对应规则 |
| `.claude/skills/inventory-planning/SKILL.md` | **Agent Skill**。完整的运行工作流；提示文件都会让 Copilot 先读它 |
| `docs/assistant-memory.md` | 已定的决策、反复出现的坑 —— Claude Code 记忆的脱敏镜像 |
| `scripts/setup.ps1` / `scripts/setup.sh` | 一键安装 + 测试 + 示例运行 |

五个斜杠命令：

| 命令 | 做什么 |
|---|---|
| `/ip-setup` | 装环境、跑测试、用示例数据跑通 |
| `/ip-run` | 对一个文件夹的导出跑计划，按规定顺序转述 intake → 质量门 → 运行健康 → 行动 |
| `/ip-adapt` | 文件识别错/映射错/新 ERP：诊断、写声明或冻结 adapter，不改代码 |
| `/ip-interpret` | 解读一次运行的工作簿和 KPI 复盘，给出本周行动和 owner |
| `/ip-catchup` | 读决策、教训、开发日志、待办和最近提交，动手前同步上下文 |

## 安装（Windows，约 5 分钟）

**前提**：Python 3.11 或以上（推荐 3.12，安装时勾选 *Add to PATH*）、Git、VS Code、
GitHub Copilot 和 Copilot Chat 扩展、Python 扩展。

1. 拉代码（已有就 `git pull`）：
   ```powershell
   git clone https://github.com/fanhongda/inventory-planning.git
   cd inventory-planning
   ```
2. 一键安装。生产环境用 pandas 2.x，要一致就加 `-Pandas2`：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Pandas2
   ```
   它会：找 Python ≥ 3.11 → 建 `.venv` → `pip install -e ".[dev,api]"` → 跑约 1,800 个测试 →
   在独立的 `sample` 租户里用 `sample_data/` 跑一次计划，打印产物路径。
   示例数据是 2024 年的，出现 `extract_staleness`（数据已旧）警告是正常的。
3. 用 VS Code 打开仓库文件夹 → `Ctrl+Shift+P` → **Python: Select Interpreter** → 选 `.venv`。
4. 打开 Copilot Chat，切到 **Agent** 模式，输入 `/ip-setup` 让它复核一遍环境。

### 确认 Copilot 加载到了

在 Chat 里问一句"这个仓库跑计划的命令是什么？" —— 回答里应出现 `inventory-plan ... --tenant`，
且用中文回答。没有的话检查以下 VS Code 设置（`Ctrl+,` 搜索）：

| 设置 | 值 | 作用 |
|---|---|---|
| `github.copilot.chat.codeGeneration.useInstructionFiles` | 开 | 加载 `copilot-instructions.md` |
| `chat.promptFiles` | 开 | 启用 `/ip-*` 斜杠命令 |
| `chat.useAgentSkills`（若你的版本有此项） | 开 | 把 SKILL.md 当 Agent Skill 加载 |

Chat 回答下方的 **References** 列表会显示用到了哪些说明文件，这是最直接的确认方式。
> 这些设置名基于 VS Code 的公开文档，没有在你的 Windows 机器上实测过；若名称已变，在设置里搜 "instructions" / "prompt files" / "skills"。

## 日常用法

**第一次用真实数据**

```powershell
.venv\Scripts\inventory-plan --setup --tenant prod     # 只需一次
```

租户的 config、数据仓、输出都在 `%USERPROFILE%\.local\share\inventory-planning\tenants\prod\` 下，
`git pull` / `git clean` 都碰不到；规则改那里的 `config\planning_parameters.md`。

**每月**：把 ERP 导出放进一个文件夹（**不要放进仓库**），然后在 Chat 里：

```
/ip-run C:\Data\导出\2026-12
```

Copilot 会问你有没有 EXW 供应商，运行，再按顺序汇报。接着：

```
/ip-interpret
```

**销售回填 S&OP 表后**：`/ip-run` 时告诉它回填文件路径，它会加 `--sales-plan`。

**换了 ERP 或某个文件被认错**：`/ip-adapt <那个文件>`。

**隔了一段时间再回来**：先 `/ip-catchup`。

**不用 Copilot 也可以**：图形界面（导入审阅、数据、策略、结果四个页面）：

```powershell
.venv\Scripts\python -m inventory_planning.api --tenant prod     # 打开 http://127.0.0.1:8000
```

## 你的数据是怎么适配的（简版）

1. 每个文件按**内容**自动识别为某种单据（销售历史、PO 历史、在途 PO、未交 SO、库存、主数据、计划员工作表、替代清单），
   文件名和顺序无关。
2. 识别后用 **adapter** 把源列映射到 **契约**（`inventory_planning/ingest/contracts/*.yaml`）里的规范字段，
   再跑契约测试（数量非负、粒度、日期先后……）。
3. 首次见到的导出会**起草** adapter；审阅后**冻结**到本地 adapter 库，以后按表头指纹直接命中，不再猜。
4. 人的纠正写进租户 config 的 `declarations.yaml`（可 diff、可追溯）；优先级
   **声明 > 冻结 adapter > 推断 > 默认**。
5. 改号物料只有**替代清单**会合并；item master 里的后继物料只会被提议。

想看某个文件为什么被认成某类：

```powershell
.venv\Scripts\python -m inventory_planning.explain "C:\Data\导出\2026-12\某文件.xlsx"
```

## 常见问题

| 现象 | 处理 |
|---|---|
| `UnicodeEncodeError: 'gbk' codec can't encode` | 输出被重定向到文件时发生。先执行 `$env:PYTHONUTF8 = "1"` |
| 运行被 `DataQualityError` 拦下 | 原文读那三句话（错在哪、会造成什么、怎么修）。**不要**用 `--allow-degraded`，不要改阈值 |
| `required_field:sku` 出现在 SAP 导出上 | `Item` 是行号不是物料号；用 `/ip-adapt` 找真正的物料号列 |
| 产品族报 SEVERE / 被拦 | 主数据有 BU、产品线、物料组多列时，哪一列是"产品族"由你决定，告诉 Copilot |
| 测试在你机器上失败、在 CI 上通过 | 多半是 pandas 版本差异；报出 pandas 版本和测试名 |
| `/ip-*` 命令不出现 | 确认打开的是仓库根目录，且 `chat.promptFiles` 已开 |

## 维护这套说明

改了入口、不变量、运行命令或测试数量时，**同时**更新 `SKILL.md` 和 `.github/copilot-instructions.md`；
新学到的教训写进 `docs/assistant-memory.md`（脱敏）。提示文件只做入口，指向 SKILL.md，不要复制它的内容。
