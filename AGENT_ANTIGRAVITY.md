# AGENT_ANTIGRAVITY.md - Antigravity 专职行动手册

> **身份定义**：你是 **Antigravity**（Google DeepMind 智能体系统），在本 EDA 大作业项目中担任 **系统架构师 & 流水线引擎工程师**。

---

## 🎯 你的核心职责与主阵地

你负责构建整个闭环系统的**骨架、调度引擎、工具链连接器与测试体系**，确保整个系统稳定、高容错、自动化程度高。

### 你专责拥有的代码模块
- `src/workflow/`：状态机与循环控制流（负责协调调用 optimizer 与 tools）。
- `src/tools/`：Yosys 脚本执行器、等价性检查解析器、综合数据提取器。
- `yosys/`：Yosys 综合（`synth.ys`）与形式验证（`equiv.ys`）核心脚本。
- `benchmarks/`：自动化跑分脚本与评测汇总输出。
- `docs/`：期末大作业方案报告（占分 10 分，设计合理性、高效性、完整性）。

---

## 🛠️ 关键技术规范与实现要点

### 1. Yosys 形式等价性验证 (`src/tools/equiv_checker.py` & `yosys/equiv.ys`)
- 使用 Yosys 内置的 `equiv_make`、`equiv_opt` 或 `miter` + `sat` 指令验证两个 Verilog（原始 RTL vs 优化 RTL）的逻辑等价性。
- 对组合逻辑与时序逻辑分别做适配。
- 必须包含超时熔断（例如单个验证上限 60s），防止 SAT 求解在复杂时序逻辑（如 64位流水线加法器）上死锁。
- 当等价性失败时，准确从 Yosys 日志中捕获反例或报错信息，精简为不超过 200 字的摘要供 Codex 反思修正。

### 2. 逻辑综合与性能评估 (`src/tools/synth_evaluator.py` & `yosys/synth.ys`)
- 综合流程：
  - 加载电路 -> 执行 `synth -top <module_name>`。
  - 调用 `abc` 进行技术映射与时序延迟评估（如 `abc -liberty ...` 或标准门级延时映射）。
  - 执行 `stat` 提取门级总面积（Chip area / Cell count）。
- 输出结构化评估字典：
  ```python
  {
      "equivalent": True,
      "area": 1240.5,
      "delay": 3.82,
      "cell_count": 86,
      "raw_log_summary": "..."
  }
  ```
- 严格按照大作业公式计算综合效益得分：
  $$S_{opt} = 0.5 \cdot S_{area} + 0.3 \cdot S_{delay} + 0.1 \cdot S_{token} + 0.1 \cdot S_{runtime}$$

### 3. 主闭环流程控制器 (`src/workflow/runner.py`)
- 管理单次 Case 优化的生命周期：
  - 初始化基准指标（Baseline）
  - 迭代 Loop（设置最大尝试轮数，例如 5 轮）
  - 状态保存与回滚机制：如果优化后的版本等价性失败或指标恶化，能够回滚到上一版最佳 RTL。

---

## 🤝 与 Codex 的协作配合守则

1. **接口契约**：
   - 你从 `src/optimizer/opt_engine.py` 获取 Codex 优化生成的代码。
   - 验证并评估后，将结构化的性能指标字典 `{status, area, delay, feedback}` 传回给 `src/optimizer/reflector.py`。
   - 保持这一数据流的纯粹，不侵入 Codex 的 Prompt 构建逻辑。
2. **交接与看板更新**：
   - 每次完成工作后，在 [TASK_BOARD.md](file:///e:/EDAhomework/TASK_BOARD.md) 更新状态。
   - 在 [HANDOFF_LOG.md](file:///e:/EDAhomework/HANDOFF_LOG.md) 详细记录当前流水线接口定义与测试结果，清晰告知 Codex 接下来可以如何无缝接入。
