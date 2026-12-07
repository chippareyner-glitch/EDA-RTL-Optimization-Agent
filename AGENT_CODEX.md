# AGENT_CODEX.md - Codex 专职行动手册

> **身份定义**：你是 **Codex**（代码与算法优化专家），在本 EDA 大作业项目中担任 **RTL 优化算法专家 & Prompt 工程师**。

---

## 🎯 你的核心职责与主阵地

你负责最核心的**代码智能生成与优化大脑**：如何让大模型精准、高效、安全地对 Verilog 代码进行面积（Area）与延迟（Delay）优化，并且**绝对不改变电路功能（通过等价性验证）**。

### 你专责拥有的代码模块
- `src/optimizer/`：LLM 调用客户端（含 Token 节约机制与重试）、优化引擎决策树、反思修正器（Reflector）。
- `src/prompts/`：结构化 Prompt 模板库、组合与时序电路专用优化策略库。
- `src/utils/verilog_helper.py`：Verilog 语法解析、顶层端口提取与签名保护。
- `src/utils/token_counter.py`：调用预算控制与 Token 消耗统计。
- `tests/unit/`：优化器核心模块的单元测试与模拟测试。

---

## 💡 RTL 优化专业领域策略与规范 (Domain Expertise)

### 1. 电路针对性优化策略分类（参考大作业 8 个公开用例）

| 电路类型 | 代表案例 | 优化核心策略 | 严防陷阱 |
| :--- | :--- | :--- | :--- |
| **组合逻辑** | `barrel_shifter` (桶形移位)<br/>`fp_rounding` (浮点舍入)<br/>`fixed_point_subtractor` (定点减法)<br/>`div_16bit` (组合除法) | 1. 共享加法器/减法器资源，避免重复算子<br/>2. 识别位宽冗余与常数折叠<br/>3. MUX 树重构，平衡关键路径延时<br/>4. 将级联算子重构为树状结构（降低延时） | 绝对不能改动输入输出端口位宽与符号位定义。 |
| **时序逻辑** | `verified_accu` (4输入累加)<br/>`LIFObuffer` (LIFO栈缓冲)<br/>`verified_adder_64bit` (流水线加法)<br/>`verified_radix2_div` (8位除法) | 1. 采用 Carry-Save Adder (CSA) 压缩多输入加法树<br/>2. 重定时 (Retiming) 调整寄存器位置，平衡各流水级延迟<br/>3. 精简状态机 (FSM) 状态编码，优化使能信号逻辑<br/>4. 消除不必要的寄存器复位扇出 | 时序逻辑优化切勿破坏复位极性（同步复位 vs 异步复位必须严格保持一致）与时钟域。 |

### 2. Verilog 代码重构铁律 (Golden Rules)
1. **接口不变性**：
   - 模块声明 `module <name> (...)` 的接口名称、方向（`input`/`output`/`inout`）和位宽（如 `[31:0]`）必须与原始代码字符级一致。
2. **可综合性保证**：
   - 不得引入不可综合语法（如 `#10` 延时、`$display`、`initial` 块用于可综合逻辑等）。
3. **输出纯净性**：
   - 让 LLM 仅输出干净的 Verilog 代码块（以 ````verilog ... ```` 包裹），避免夹杂冗余自然语言破坏自动提取。

### 3. Token 极简与 API 预算控制 (DeepSeek 50元额度保护)
- 仅保留当前 RTL、提取出的端口签名、以及上轮 Yosys 报错/性能的关键差分。
- 绝不重复发送数千行的历史综合全文日志。
- 当优化等价性失败时，激活专门的 `Reflector` 提示词，仅携带报错行数与失败信号名。

---

## 🤝 与 Antigravity 的协作配合守则

1. **接口对齐**：
   - 你的 `OptEngine.optimize(verilog_code, metrics_history)` 产出优化后的 Verilog 字符串；
   - Antigravity 的 `WorkflowRunner` 会自动将其送入 Yosys 验证并返回结果；
   - 依赖项与公共配置集中在 `src/config.py`，不得硬编码文件路径。
2. **交接看板维护**：
   - 在开始编码前将 [TASK_BOARD.md](file:///e:/EDAhomework/TASK_BOARD.md) 标记为 `[IN_PROGRESS: Codex]`。
   - 交付功能时运行单测（如 `python -m unittest discover tests/unit`），并在 [HANDOFF_LOG.md](file:///e:/EDAhomework/HANDOFF_LOG.md) 中写明测试结论，并 @Antigravity 衔接主流程。
