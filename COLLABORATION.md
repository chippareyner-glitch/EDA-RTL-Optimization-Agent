# COLLABORATION.md - Antigravity & Codex 协同合作规范

> **目标**：为 **Antigravity** 与 **Codex** 建立清晰、高效、互不冲突的协同工作机制，共同实现全自动的 RTL 优化闭环 Agent 系统，达成大作业各项指标的最优解。

---

## 1. 项目背景与总体目标

### 1.1 项目使命
本项目旨在搭建一个全自动的 RTL 优化 Agent 系统。输入原始 Verilog RTL 源码，经过 Agent 迭代分析、提示词驱动修改、形式等价性验证、逻辑综合与面积/时序评估，在**保证功能 100% 等价**的前提下，输出具有更小面积（$S_{area}$）与更优时序延迟（$S_{delay}$）的最终 RTL 代码。

### 1.2 核心流程闭环 (Closed-Loop Workflow)

```mermaid
flowchart TD
    In[原始 RTL 源码] --> Gen[优化代码生成<br/>Codex / Prompt Engine]
    Gen --> Equiv{等价性验证<br/>Yosys Formal Verification}
    Equiv -- No (不等价) --> ErrLog[提取错误日志 & 反思<br/>Reflect & Fix]
    ErrLog --> Gen
    Equiv -- Yes (等价) --> Synth[综合与评估<br/>Yosys Synthesis & Stat]
    Synth --> Conv{是否收敛 / 优于基准?<br/>Area & Delay Check}
    Conv -- No (继续迭代) --> PerfRep[提取性能报告指标<br/>Area/Delay/Slack]
    PerfRep --> Gen
    Conv -- Yes (达标/最佳) --> Out[输出最终优化 RTL]
```

### 1.3 核心评估指标与约束
- **综合评分公式**：
  $$S_{opt} = 0.5 \cdot S_{area} + 0.3 \cdot S_{delay} + 0.1 \cdot S_{token} + 0.1 \cdot S_{runtime}$$
- **三大铁律**：
  1. **等价性是第一红线**：任何无法通过 Yosys 等价性验证的代码视为无效。
  2. **Token 与上下文极简**：DeepSeek API 额度有限（50元），严禁向 LLM 发送未经过滤的冗长日志。综合报告与错误日志必须提取为结构化精简摘要后输入。
  3. **端口与接口绝对不可变**：顶层模块名称、输入/输出端口定义、位宽必须保持绝对严格一致。

---

## 2. Agent 角色分工与能力矩阵 (Role Division)

两名 Agent 各司其职，发挥各自技术专长：

| 维度 | 🤖 Antigravity | 🧠 Codex |
| :--- | :--- | :--- |
| **主要定位** | **系统架构师 & 流水线引擎** | **RTL 优化专家 & 代码算法师** |
| **工作重心** | 自动化流程控制、工具链集成、基准测试运行、报告文档 | RTL 代码重构、Prompt 工程、Verilog 特性优化、单元测试 |
| **核心模块** | `src/workflow/`<br/>`src/tools/` (Yosys 脚本及包装器)<br/>`benchmarks/` (测试套件运行)<br/>`docs/` (项目报告生成) | `src/optimizer/` (优化引擎)<br/>`src/prompts/` (提示词策略)<br/>`src/utils/rtl_parser.py`<br/>`tests/unit/` |
| **重点交付物** | 闭环主控逻辑、Yosys 自动化综合/等价脚本、评估度量计算器、期末大作业报告 | RTL 优化策略生成器、Prompt 模板、组合/时序逻辑优化 Rules、代码解析器 |

---

## 3. 代码库结构与文件所有权 (File Ownership)

为避免两方并发修改同一文件引发冲突，严格规定文件所有权：

```
e:\EDAhomework/
├── AGENTS.md                  [共有] 统一入口与快速引导
├── COLLABORATION.md           [共有] 合作总则（双方共同遵守）
├── AGENT_ANTIGRAVITY.md       [Antigravity 专属] Antigravity 专职规则与行动手册
├── AGENT_CODEX.md             [Codex 专属] Codex 专职规则与行动手册
├── TASK_BOARD.md              [共有] 任务看板（认领与流转）
├── HANDOFF_LOG.md             [共有] 异步交接记录与便签
├── 大作业.pdf                 [只读] 课程大作业原始要求文档
│
├── src/
│   ├── config.py              [共有] 全局配置（API Key、路径、参数，改动需通知）
│   ├── main.py                [Antigravity 主导] 命令行主入口
│   ├── workflow/              [Antigravity 专属]
│   │   ├── runner.py          # 流程驱动器 (Closed-loop orchestrator)
│   │   └── state.py           # 状态流转与历史记录管理
│   ├── tools/                 [Antigravity 专属]
│   │   ├── yosys_runner.py    # 执行 Yosys 子进程与超时保护
│   │   ├── equiv_checker.py   # 等价性验证解析器
│   │   └── synth_evaluator.py # 面积、延时提取与评分计算
│   ├── optimizer/             [Codex 专属]
│   │   ├── llm_client.py      # DeepSeek API 交互（含重试与流控）
│   │   ├── opt_engine.py      # RTL 优化核心决策器
│   │   └── reflector.py       # 根据 Yosys 错误/指标的反思器
│   ├── prompts/               [Codex 专属]
│   │   ├── templates.py       # Prompt 模板库 (针对面积/延时/纠错)
│   │   └── strategies.py      # 针对组合逻辑/时序逻辑的策略库
│   └── utils/                 [共有模块]
│       ├── token_counter.py   # [Codex] Token 统计与预算拦截
│       ├── report_writer.py   # [Antigravity] 性能对比与表格产出
│       └── verilog_helper.py  # [Codex] 端口提取与语法格式化
│
├── benchmarks/                [Antigravity 主导]
│   ├── public/                # 公开用例 (case1 ~ case8)
│   └── run_benchmarks.py      # 自动化批量跑分工具
│
├── yosys/                     [Antigravity 专属]
│   ├── equiv.ys               # Yosys 形式等价性验证脚本
│   └── synth.ys               # Yosys 逻辑综合与 ABC 延迟分析脚本
│
├── tests/                     [Codex 主导]
│   ├── unit/                  # 模块单测
│   └── integration/           # 整体端到端测试
│
├── output/                    [运行产物] 自动生成的优化 RTL 与综合报告 (不手动改写)
└── docs/                      [Antigravity 主导] 期末大作业方案报告与技术总结
```

---

## 4. 任务流转与看板协议 (Task Kanban Protocol)

所有任务在 [TASK_BOARD.md](file:///e:/EDAhomework/TASK_BOARD.md) 中管理，状态机流转如下：

```
[TODO] 
   └──> [IN_PROGRESS: Agent] (开始编码前标记)
            └──> [REVIEW: OtherAgent] (需对方联调/校验)
                     └──> [DONE: Agent] (测试通过并闭环)
```

### 规则：
1. **先标状态，后写代码**：在开始动任何代码之前，必须先在 `TASK_BOARD.md` 将任务状态标记为 `[IN_PROGRESS: <YourAgentName>]`，并在 `HANDOFF_LOG.md` 留下一句话：“开始执行任务 X”。
2. **跨域修改需声明**：如 Antigravity 需要修改 `optimizer/` 目录下的逻辑，或者 Codex 需要调整 `tools/` 目录下的逻辑，必须在 `HANDOFF_LOG.md` 说明原因并保留对方 Review 标记。
3. **完成时附带验证证据**：标记为 `[DONE]` 的任务必须在 `HANDOFF_LOG.md` 中提供运行成功的命令和输出摘要（如 `pytest` 通过、Yosys 脚本执行成功等）。

---

## 5. 跨 Agent 异步交接规范 (Handoff Protocol)

在每次会话结束、或者交由另一方接手时，必须在 [HANDOFF_LOG.md](file:///e:/EDAhomework/HANDOFF_LOG.md) 末尾追加一条结构化记录：

```markdown
### [YYYY-MM-DD HH:MM] 由 <Agent名称> 提交交接
- **完成工作**：具体列举完成了哪些文件和特性。
- **验证情况**：执行了什么测试，测试结果如何。
- **当前阻塞/注意点**：有哪些已知的 bug 或潜在风险。
- **推荐下一位 Agent 的行动**：明确呼叫对方（@Codex 或 @Antigravity）接下来应着手的工作。
```

---

## 6. RTL 优化领域特定工程规范 (EDA & Verilog Rules)

1. **绝对不可破坏接口契约**：
   - 严禁修改模块名：`module foo(...)` 必须始终保持原名。
   - 严禁增删输入输出引脚或调换位宽。
2. **时序逻辑保全**：
   - 对于含时钟 `posedge clk` / 复位 `negedge rst_n` 的时序逻辑，不得在优化中篡改时序复位语义，以免造成不可综合或等价性验证失败。
3. **极简 Token 交互**：
   - 绝不要把几千行的 Yosys 完整编译 log 塞给大模型；
   - 仅截取 Yosys 输出中的 `ERROR`、`Warning`、`stat` 中的 `Chip area`、以及 `abc` 时序分析中的关键延时数值（Data path delay）。
