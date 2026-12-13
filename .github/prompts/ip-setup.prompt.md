---
description: 安装 inventory-planning 环境，跑测试，并用示例数据跑通一次（隔离在 sample 租户）
agent: agent
---

# 安装并验证 inventory-planning

你在 `inventory-planning` 仓库根目录工作。目标：在这台机器上建好可用的 Python 环境，并证明它能跑出完整产物。**全程用中文回复。**

## 做法

1. **检查 Python 版本**：需要 3.11 或以上（`pyproject.toml` 的 `requires-python = ">=3.11"`，CI 只测 3.11/3.12）。
   - Windows：`py -0p` 列出已装版本；没有 ≥3.11 就停下，让用户先装 Python 3.12，不要尝试降级仓库要求。
2. **优先用安装脚本**，它把下面的步骤全做了：
   - Windows：`powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`
     （生产环境是 pandas 2.x —— 要和生产一致就加 `-Pandas2`）
   - macOS/Linux：`bash scripts/setup.sh`（同样支持 `--pandas2`）
3. 脚本失败时，按它停下的那一步手动补：
   - 建虚拟环境：`py -3.12 -m venv .venv`（mac：`python3 -m venv .venv`）
   - 安装：`.venv\Scripts\python -m pip install -e ".[dev,api]"`
   - 测试：`.venv\Scripts\python -m pytest tests -q`
   - 示例运行（**必须用 `--tenant sample`**，否则示例数据会写进默认数据仓，和真实数据的历史混在一起）：
     ```
     .venv\Scripts\inventory-plan --setup --tenant sample
     .venv\Scripts\inventory-plan sample_data --tenant sample --no-interactive
     ```
4. **汇报**：Python 和 pandas 版本、测试通过数、示例运行的输出目录、以及控制台最后的 `RUN HEALTH` 块。
   示例数据是 2024 年的合成数据，`extract_staleness`（数据已旧）警告是**预期内**的，说明一句即可。

## 不要做

- 不要为了让测试过而改测试或放宽 `config/quality_gates.json`。
- 不要 `pip install` 仓库没声明的依赖来"修"导入错误 —— 先看是不是虚拟环境没激活。
- 测试在 pandas 2 和 3 上都应通过；如果只在一个版本上失败，把失败的测试名和 pandas 版本报出来，这是已知的高风险区（见 `docs/assistant-memory.md` 的 pandas 一节）。
