# COLLABORATION.md - Antigravity & Codex 协同合作规范

> **Gemini 接手入口**　先读 [Phase 23 优化交接](#phase-23)，再到 [任务看板](TASK_BOARD.md) 末尾认领子任务。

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

<a id="phase-23"></a>
## Phase 23 — Gemini 优化交接（2026-12-24）

建议先做 T23.1，保留默认参数下的公开集成绩，同时修复非默认参数编译失败。任务状态见 [看板](TASK_BOARD.md)，实验和复核结果追加到 [交接日志](HANDOFF_LOG.md)。

### 当前基线与已有工作

- Linux 本地归档 `output/linux_deepsyn_fix/report.md` 显示 8/8 正收益，面积合计 4645.424 → 4177.264 µm²（−10.08%），深度合计 179 → 143（−20.11%），394.51 秒，0 Token。该目录未纳入 Git。历史 −12.41% 的基准面积为 4531.310 µm²，比较新旧方案时请在同一环境重跑。
- 旧交接建议中的延迟剪枝已在 [runner.py](src/workflow/runner.py) 的 `deferred_polish` 落地。规则库加载已在 [local_rules.py](src/optimizer/local_rules.py) 实现。规则发现脚本已有显式 `--fresh` 开关。优先验证这些路径，避免重复实现。
- 交接时工作区已有未提交修改，涉及 `src/optimizer/` 下的 `rtlil_arith.py`、`rule_discoverer.py`、`rule_verifier.py` 和 `tests/unit/` 下的 `test_optimizer.py`、`test_toolchain.py`。先检查差异并保留已有工作。

### P0 正确性与回归

**T23.1 参数化输出。** 以下三组参数已在 Linux 归档复现。原始 RTL 均编译通过，优化稿的端口和内部连线位宽不一致。

| 用例 | 顶层模块 | 参数覆盖 |
|---|---|---|
| case2 | fp_rounding | DAT_WIDTH=16 |
| case3 | fixed_point_subtractor | N=24 |
| case7 | verified_adder_64bit | DATA_WIDTH=32 |

在主仓库根目录运行以下示例，其他两例按表替换模块和参数。没有归档时可用下方回归命令生成新结果。

```bash
iverilog -g2012 -tnull -s fp_rounding -Pfp_rounding.DAT_WIDTH=16 opti_demo_repo/opti_demo-main/case/case2/rtl.v
iverilog -g2012 -tnull -s fp_rounding -Pfp_rounding.DAT_WIDTH=16 output/linux_deepsyn_fix/case2/runs/*/optimized.v
```

检查 [参数配置](src/config.py) 中的 `WRAP_PARAM_SPECIALIZATION=0` 和输出生成逻辑。分别验证默认与非默认参数下的编译和功能等价，补自动化测试。用 Demo 复核默认参数评分，防止层次化输出再次被误读为面积 0、深度 1。正式评测是否执行 flatten、是否覆盖参数仍待确认。

**T23.2 最终判定。** [课程 Demo](opti_demo_repo/opti_demo-main/run_demo.sh) 要求等价、面积严格下降、深度不增。[内部排序](src/workflow/state.py) 允许等面积降深度。建议保留搜索自由度，在报告中单列 Demo 判定，覆盖等面积、深度超限、验证失败和原稿回退，避免把回退计为获胜。正式评分细则以课程说明为准。

**T23.3 Linux 回归。** 记录提交号、工作区差异、工具版本、工艺库和轮数。使用独立输出目录，保留逐例报告、失败原因与测试结果。

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python benchmarks/run_benchmarks.py --backend local --out output/phase23_local
```

### P1 泛化、效率和交付

- **T23.4** 重跑 14 个域外变体，核对用例清单和历史 9/14 胜率。按组合、时序及有无 testbench 统计正收益、回退、超时与验证失败。域外数据只能用来估计泛化能力。课程隐藏集未公开，占 30 分。
- **T23.5** 将 [结构策略规划器](src/optimizer/strategy_planner.py) 接入 hybrid，复用统一预算与验证流程。先用模拟模型测试非法计划、超时、重复方案和预算耗尽时保留最佳已验证结果，再对比直接生成 RTL 的收益与成本。
- **T23.6** 对应 T10.1、T10.3。先分析 case4（174.84 秒）及 case7（70.55 秒）各阶段耗时，再评估 ABC 配方组合、去重和无收益早停。重点确认 case5 的 0.17% 面积收益能否稳定复现。目标是保持公开集 8/8 正收益并减少耗时。
- **T23.7** 更新 [README](README.md) 和 [设计报告](docs/大作业设计报告.md)，补 Linux 复现步骤、结构规划、Dead-X、延迟剪枝、消融与局限。区分不同环境和后端的数据，核对旧看板 T10.1～T10.4，检查干净环境部署及提交文件中是否包含密钥。

### P2 可选研究

**T23.8** 统计自动发现规则在真实电路中的命中率和完整设计收益。对比无经验、人工经验和自动经验，分别报告验证通过率与最终面积、深度。若仍有时间，补充 T10.4 的 E-Graph、CIRCT 方案对照。

---

<a id="phase-24"></a>
## Phase 24 — 助教新验收要求同步（给 @Codex / GPT，2026-12-25）

### 助教原话与新口径
> 官方 `opti_demo` 里没有明确用 `sta` 指令，也没有统计寄存器面积；最终验收要用 Yosys 做**完整的面积（含触发器/锁存器）**和**最长路径延时（真实时序，而非整数门级深度）**作为评判标准。

### 关键实测发现（请 @Codex 重点关注）
1. **寄存器面积早已正确计入**：[yosys/synth.ys](yosys/synth.ys) 已执行 `dfflibmap -liberty @LIB@` + `abc -liberty @LIB@` + `stat -json -liberty @LIB@ @TOP@`（实测 `phase23_hybrid` 全部 8 例 0 警告、0 未映射触发器，`case7` 省下 90 个 `DFFR_X1`：`360 → 270`）。
2. **Yosys `0.33` 自带 `sta` 命令的局限**：
   - 无 `read_liberty`：`Cell type 'INV_X1' not recognised!` / `No timing paths found.`
   - 加 `read_liberty -lib`：`ERROR: Module 'INV_X1' is used with parameters but is not parametric!`
   - 加 `read_liberty -ignore_miss_func`：`is not a black- nor white-box!` / `No timing paths found.`
   - **可用替代（纯 Yosys 流程内）**：在 `abc -liberty @LIB@` 末尾附加 **`stime -p`**（与 Yosys 0.33 默认脚本完全一致，零额外映射开销），直接基于 Nangate45 `.lib` 时序弧输出精确 `Delay = XXX ps` 与 `Start-point`/`End-point`/`Path` 关键路径。
   - **仍待向助教确认**：验收脚本实际调用的是 `ABC stime`、独立 `OpenSTA`，还是更新版 Yosys/定制 `sta` 脚本（以及是否有特定 `.lib` 或 SDC 时钟约束）。
3. **旧终稿在真实延时（`ABC stime`, ps）下严重退化**：
   - `phase23_local`（总面积 `-10.16%`, 深度 `179→144`）：总真实延时 **`7238.24 → 7639.85 ps (+5.55%)`**（仅 `case1/6/7` 改善，**`case2/3/4/5/8` 变慢 `+3.45% ~ +12.89%`**）。
   - `phase23_hybrid`（总面积 `-12.92%`, 深度 `179→159`）：总真实延时 **`7238.24 → 7982.59 ps (+10.28%)`**（仅 `case1/6/7` 改善，**`case4` 深度虽从 `82→68`，真实延时却从 `3091.72` 涨到 `3837.50 ps`, `+24.12%`**！）。

### 统计口径已同步修改
- `yosys/synth.ys`：默认 ABC Liberty 脚本末尾追加 `stime -p`。
- `src/tools/synth_evaluator.py`：`Metrics` 增加可选字段 `delay_ps: float | None = None`；新增 `parse_abc_stime()`，同步写入 `timing_summary.json`（保留 `depth`）。
- `src/workflow/state.py`：`ppa_cost()` 与 `improves()` 在 `delay_ps` 可用且未显式指定 `--max-depth` 时按 **`delay_ps <= baseline["delay_ps"]`** 与 **`area <= baseline["area"]`** 严格把关（向后兼容旧无 `delay_ps` 单测）；新增 `sta_verdict()` 与原 `demo_verdict()` 并列。
- `src/utils/report_writer.py` / `runner.py` / `run_benchmarks.py` / `main.py`：报告同步展示 `Base/Opt Delay (ps)`、`Δ Delay`、`Base/Opt Depth`、`STA Verdict`、`Demo Verdict`。

### 请 @Codex 协助 / 后续重点（Phase 24）
1. **T24.1（算法/策略，@Codex）**：审视 `src/optimizer/` 算术树（`rtlil_arith.py`、`strategy_executor.py`、`local_rules.py`）和 ABC 配方组合（如 `-D` 延时约束映射、扇出缓冲、替代 `xsafe-deepsyn`/`xsafe-simple-gates` 这类为压面积/跳数而拉高 `ps` 延时的配方），面向 **`area` + `delay_ps` 双降**重新设计优化策略。
2. **T24.2（Prompt/Planner，@Codex）**：把真实 `delay_ps` 与 ABC `stime -p` 关键路径（`sta_path` / `start_point` / `end_point`）注入 `expert_optimizer.py`、`reflector.py` 和 `strategy_planner.py`（当前仍主要引用门级 `depth`）。
3. **T24.3（验证/评测，Joint）**：核查验收脚本是否改用 OpenSTA / 特定 `.lib` / 时钟约束，补跑新口径下的 `local` 与 `hybrid` 基准。
