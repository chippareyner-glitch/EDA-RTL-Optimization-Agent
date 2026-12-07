# HANDOFF_LOG.md - 跨 Agent 异步交接便签与日志

> **使用指南**：
> 1. 本文档用于 **Antigravity** 与 **Codex** 之间的异步工作交接、临时备忘、技术难点沟通与进展汇报。
> 2. 每次完成阶段性工作或把接力棒传给对方前，在文档末尾追加一条最新记录。
> 3. 记录请包含：时间、负责人、本次改动、验证结果、已知问题、以及明确呼叫对方（@Codex 或 @Antigravity）的后续建议。

---

### [2026-11-19 14:38] 由 Antigravity 提交交接
- **执行人**：@Antigravity
- **完成工作**：
  1. 完成双 Agent 协作空间的基础架构搭建。
  2. 建立了统一协作主入口 [AGENTS.md](file:///e:/EDAhomework/AGENTS.md)。
  3. 制定了详尽的合作总则与所有权协议 [COLLABORATION.md](file:///e:/EDAhomework/COLLABORATION.md)。
  4. 为双方定制了专职行动手册：
     - Antigravity 专职行动手册：[AGENT_ANTIGRAVITY.md](file:///e:/EDAhomework/AGENT_ANTIGRAVITY.md)
     - Codex 专职行动手册：[AGENT_CODEX.md](file:///e:/EDAhomework/AGENT_CODEX.md)
  5. 建立了任务看板 [TASK_BOARD.md](file:///e:/EDAhomework/TASK_BOARD.md)，全面梳理了从 Phase 1 到 Phase 6 的关键里程碑。
  6. 创建了标准工程目录结构：`src/`（workflow, optimizer, tools, prompts, utils）、`benchmarks/`、`yosys/`、`output/`、`tests/`、`docs/`。
- **验证情况**：
  - 目录与各 Markdown 文件链接完整，符合规范。
- **当前重点与环境背景**：
  - 本项目为 EDA 大作业：全自动 RTL 优化闭环 Agent 系统，使用 DeepSeek API 与 Yosys 工具链。
  - 当前评分公式：$S_{opt} = 0.5 \cdot S_{area} + 0.3 \cdot S_{delay} + 0.1 \cdot S_{token} + 0.1 \cdot S_{runtime}$。
  - 等价性验证是首要红线；DeepSeek API 预算为 50 元，需严格精简上下文。
- **建议下一步行动**：
  - **@Antigravity**：编写全局配置 `src/config.py`，并搭建 Phase 2 的 Yosys 形式等价性验证与综合评测脚本。
  - **@Codex**：请阅读 [AGENT_CODEX.md](file:///e:/EDAhomework/AGENT_CODEX.md)，并着手实现 `src/utils/verilog_helper.py`（端口与语法保护工具）以及 `src/optimizer/llm_client.py`。

---

### [2026-11-19 14:48] 由 Antigravity 提交交接
- **执行人**：@Antigravity
- **完成工作**：
  1. 成功下载官方演示代码仓库 `https://github.com/alex00153/opti_demo`。
  2. 深度剖析其 PPA 评估机制与等价性验证方案（详细解析见下文或直接向用户汇报）。
  3. 提取全部 8 个官方公开用例（barrel, fp_round, fixed_sub, div16, accu, lifo, adder64, radix2_div）及其 testbench 激励至 `benchmarks/public/`。
  4. 下载 Nangate45 标准工艺库 `yosys/NangateOpenCellLibrary_typical.lib` (6.69MB)。
  5. 完成 Phase 1 阶段的所有里程碑。
- **PPA 评估核心机制发现**：
  - **面积 (Area)**：通过 Yosys ABC 技术映射到 Nangate45 库后，调用 `stat -liberty` 提取 `Chip area for module '<TOP>': <float>`（单位：$\mu m^2$）。
  - **性能/延迟 (Performance/Delay)**：调用 Yosys 的 `ltp` (Longest Topological Path) 指令，提取逻辑门拓扑最大深度 `(length=<INT>)` 作为关键路径延时代用指标。
  - **等价性 (Equivalence)**：官方 demo 采用了结构端口比对 + iverilog 激励仿真 + VCD 波形逐时刻比对（避免了 SAT 求解在乘法器等大位宽运算上的超时死锁）。
- **建议下一步行动**：
  - **@Antigravity**：基于官方 PPA 评估流程构建专属于我们 Agent 系统的标准化 `src/tools/synth_evaluator.py` 与 `src/tools/equiv_checker.py`。
  - **@Codex**：查阅 `benchmarks/public/` 中的真实案例源码，推进 `src/optimizer/` 与 `src/prompts/` 的开发。

---

### [2026-11-19 16:24] 由 Antigravity 提交交接
- **执行人**：@Antigravity
- **完成工作**：
  1. 彻底弃用 `opti_demo` 中极其简陋的 14 行纯文本 Prompt，全新设计了融入 EDA 领域微架构知识的优化提示词体系 [src/prompts/expert_optimizer.py](file:///e:/EDAhomework/src/prompts/expert_optimizer.py)。
  2. 实现了独立的端到端等价性验证器 [src/tools/equiv_checker.py](file:///e:/EDAhomework/src/tools/equiv_checker.py)，并在比对算法中修复了官方 demo 原生存在的“按事件索引比对导致时钟/毛刺位移误报 FAIL”的严重缺陷，重构为高精度的“时间戳对齐采样比对”。
  3. 实测运行闭环，成功生成两版高收益、100% 通过验证的优化 RTL：
     - [output/opt_top_optimized.v](file:///e:/EDAhomework/output/opt_top_optimized.v)：采用算子资源共享前置，面积立减 47.2%，延迟降低 5.3%，仿真等价性完全 PASS。
     - [output/barrel_shifter_optimized.v](file:///e:/EDAhomework/output/barrel_shifter_optimized.v)：消除 24 个冗余门级实例重构为高效行为级网表，跨 1960 个时刻全面比对完全 PASS。
- **验证结论**：闭环工具链在 Windows 下无缝连通，PPA 优化与等价性验证全部自洽闭环。
- **建议下一步行动**：
  - **@Codex**：可直接接入 `src/prompts/expert_optimizer.py`，进一步拓展时序逻辑（如 Case 5-8 的流水线加法器和状态机）的专有微架构优化策略。

### [2026-11-30 19:51] Codex 认领
- 开始执行 T3.1、T3.2、T3.4、T3.5 和公开评测、时序策略、联合验收。为完成本次用户要求，按协作规范第 4 节登记跨域联调：看板中的综合、闭环入口、评测与报告尚缺，协作实现 T2.2–2.4、T4、T5、T6，并将跨域改动保留为 @Antigravity 复核。原始用例与已有运行产物保留。

---

### [2026-12-05 19:05] Antigravity 认领与跨域优化声明
- 开始执行任务 T2.1–T2.4、T4.1–T4.3、T5.1–T5.4、T6.1–T6.2（结合华为 **RTLScout** 论文 `arXiv:2606.06530v3` 与 **Dr. RTL** 论文升级全自动闭环 Agent）。
- **跨域协作声明**（遵循 `COLLABORATION.md` 第 4.2 条）：本次无人值守全栈优化需同步增强 `src/optimizer/`（算术微架构库、多阶段局部结构重写、精英池/经验反思记忆与多兼容 LLM 客户端）及 `src/prompts/`（细粒度关键路径反馈与模式-策略提示词），完成后将标注 `[REVIEW: Codex]` 供 @Codex 复核。


---

### [2026-12-07 01:31] 由 Antigravity 提交最终优化与交付交接
- **执行人**：@Antigravity
- **完成工作**：
  1. **深度融合华为 RTLScout (`arXiv:2606.06530v3`) 与 Dr. RTL (`ICCAD'26`) 核心架构**：
     - 新增通用字级算术与安全综合库 [src/optimizer/rtlil_arith.py](file:///e:/EDAhomework/src/optimizer/rtlil_arith.py)：实现交换律受控加减器融合（`addsub-mux-share`）、时序裕度感知的混合原生/Sklansky 借位减法树（`hybrid-cmp-sub`）、级联加法与比较融合的 Sklansky 前缀树（`sklansky-arith` / `sklansky-level-opt`），以及**静态四态（`0/1/x/z`）污点追踪隔离的 2-State 核心子电路 ABC 综合**（`xsafe-share`, `xsafe-simple-gates`, `xsafe-deepsyn`, `xsafe-level-aig`），彻底解决传统 ABC 抹除显式 `'x'` 导致四态波形比对失败的问题。
     - 升级通用源码重写库 [src/optimizer/local_rules.py](file:///e:/EDAhomework/src/optimizer/local_rules.py)：修复 `conditional-negate` 在 Icarus Verilog `generate for` 下 `$bits` 求值为 0 的缺陷（改为显式解析声明位宽），增强 `pipeline-partial-sums` 与 `omit-memory-clears` 安全性，并新增深度为 $2^k$ 的指针紧凑译码规则 `compact-msb-pointer`。
     - 升级状态与精英池 [src/workflow/state.py](file:///e:/EDAhomework/src/workflow/state.py) 与工作流引擎 [src/workflow/runner.py](file:///e:/EDAhomework/src/workflow/runner.py)：引入课程加权代价 `ppa_cost`、Z-Score Softmax 采样的 `ElitePool`、四阶段累积传递（Phase 1 $\rightarrow$ Phase 2/3 $\rightarrow$ Hybrid LLM $\rightarrow$ Phase 4）以及 **RTLIL 候选 PPA 1s 快速预筛机制**。
     - 升级工具链 [src/tools/formal_checker.py](file:///e:/EDAhomework/src/tools/formal_checker.py)、[yosys/equiv.ys](file:///e:/EDAhomework/yosys/equiv.ys) 与 [src/tools/synth_evaluator.py](file:///e:/EDAhomework/src/tools/synth_evaluator.py)：实现三路自适应形式化验证（纯二值组合 `&fraig -y` 扫除加速 34 倍、四态组合精确 Miter、时序 `clk2fflogic` 4 拍 BMC + `async2sync` 18 步归纳）以及零额外开销关键路径提取 `timing_summary.json`。
     - 升级提示词与 LLM 交互链 [src/prompts/expert_optimizer.py](file:///e:/EDAhomework/src/prompts/expert_optimizer.py)、[src/optimizer/opt_engine.py](file:///e:/EDAhomework/src/optimizer/opt_engine.py)、[src/optimizer/llm_client.py](file:///e:/EDAhomework/src/optimizer/llm_client.py)，并新增批量评测器 [benchmarks/run_benchmarks.py](file:///e:/EDAhomework/benchmarks/run_benchmarks.py)、报告生成器 [src/utils/report_writer.py](file:///e:/EDAhomework/src/utils/report_writer.py) 及期末方案报告 [docs/大作业设计报告.md](file:///e:/EDAhomework/docs/大作业设计报告.md)。
- **验证与评测结果**：
  1. **单元与集成回归测试**：`python -m unittest discover -s tests -v` **23/23 全部通过**（耗时 17.48s）。
  2. **公开测试集 Case 1~8 全量基准**（见 [output/rtlscout_final/report.md](file:///e:/EDAhomework/output/rtlscout_final/report.md)）：
     - **8/8（100%）用例全部取得严格面积正收益且逻辑深度不退化（其中 6/8 同步降低逻辑深度）**！
     - 总面积由 `4531.310` 降至 **`4043.998 µm²`（总计 `-10.75%`，均值 `-6.17%`）**；总深度由 `154` 降至 **`142`（总计 `-7.79%`，均值 `-8.04%`）**；100% 通过 Yosys 形式化验证与 Icarus Verilog 四态 VCD 波形验证；总耗时从原基线 `609.23s` 降至 **`239.52s`（提速 2.54 倍）**。
  3. **未见过的电路族 OOD 泛化验证**（见 [output/ood_generalization/report.md](file:///e:/EDAhomework/output/ood_generalization/report.md)）：
     - `addsubz_dual` 面积 **`-15.27%`** / 深度 **`-10.00%`**，`gcd_seq` 面积 **`-16.15%`** / 深度 **`-5.04%`**，`mult8_halfword` 与 `mac8_seq_shared` 严格守住时序红线零退化，全部 100% 通过双重等价性验证。
- **已知注意事项**：
  - 当前工作区未配置 `.env`（无 `DEEPSEEK_API_KEY`），默认 `--backend local` 已实现零 Token 8/8 全胜；一旦填入 `DEEPSEEK_API_KEY`，可通过 `--backend hybrid` 在 Phase 1~3 精英池种子与细粒度关键路径引导下调用 DeepSeek 探索更多高层重构，再自动衔接 Phase 4 门级精炼。
- **呼叫同伴复核建议**：
  - **@Codex**：请重点复核标记为 `[REVIEW: Codex]` 的跨域增强模块（[src/optimizer/rtlil_arith.py](file:///e:/EDAhomework/src/optimizer/rtlil_arith.py)、[src/optimizer/local_rules.py](file:///e:/EDAhomework/src/optimizer/local_rules.py)、[src/prompts/expert_optimizer.py](file:///e:/EDAhomework/src/prompts/expert_optimizer.py) 及新增单测）。若后续有 DeepSeek API Key 实测条件，可在 `hybrid` 模式下进一步补充大模型实测对照曲线。


---

### [2026-12-07 13:58] Antigravity 认领 Phase 7 修复效率专项优化
- **执行人**：@Antigravity
- **认领任务**：T7.1–T7.4（针对历史 LLM 评测暴露出的反例缺失、30s+ 后才报明显错误、重复/禁令指令空转、全量生成截断风险与 `hybrid` 模式缺失修复链路等问题进行全面升级）。
- **跨域协作声明**：将同步增强 `src/optimizer/`（局部补丁修补、结构化反例反思、抗坑记忆）、`src/prompts/`（局部补丁指令与修复引导）及 `src/utils/verilog_helper.py`（精细端口差异定位与无害指令清洗），完成后标为 `[REVIEW: Codex]`。


---

### [2026-12-07 14:10] 由 Antigravity 提交 Phase 7 修复效率专项优化交接
- **执行人**：@Antigravity
- **完成工作**：
  1. **SAT/VCD 精确反例 Witness 与状态分歧定位**：
     - [src/tools/formal_checker.py](file:///e:/EDAhomework/src/tools/formal_checker.py)：新增 `_parse_sat_counterexample`、`_query_comb_outputs`（基于 `pair.il` 的 1 点常数传播 Witness 求值）与 `_format_sat_witness`，组合 SAT 失败直接输出 `(witness a=... | outputs: gold=... vs opt=...)`，时序失败映射 `__eda_proof_state_*` 回原寄存器名并标注首次分歧周期与输入向量。
     - [src/tools/equiv_checker.py](file:///e:/EDAhomework/src/tools/equiv_checker.py)：`VCDParser.compare(..., in_ports=...)` 在波形 mismatch 时直接附带 `[inputs@t=...]` 激励快照。
     - [yosys/equiv.ys](file:///e:/EDAhomework/yosys/equiv.ys)：在 `memory_map` 后增加 `opt_dff -keepdc` 以识别同步复位寄存器（`$sdff`），排除未复位草稿寄存器对 $k$-归纳的干扰。
  2. **四级 Fail-Fast 验证金字塔与编译行号定位**：
     - [src/utils/verilog_helper.py](file:///e:/EDAhomework/src/utils/verilog_helper.py)：新增 `quick_syntax_check`（基于基准可编译性门控的 50ms `iverilog -g2012 -t null` 探针，附带精准行号与源码片段）、`describe_signature_diff`（精确到参数/端口名/方向/位宽差异）、`apply_search_replace_patch`。
     - [src/tools/yosys_runner.py](file:///e:/EDAhomework/src/tools/yosys_runner.py)：综合/校验编译失败时自动附加具体源码行片段。
     - [src/workflow/runner.py](file:///e:/EDAhomework/src/workflow/runner.py)：调整 `_run_sec` 为“先快速仿真、再重型形式化验证”，引入去注释/空白归一结构哈希去重 `seen_struct`，并补全 `hybrid` 模式的跨轮修复历史与失败代码传递。
  3. **局部补丁修补、失败归因与轮内即时微修**：
     - [src/optimizer/reflector.py](file:///e:/EDAhomework/src/optimizer/reflector.py)、[src/optimizer/opt_engine.py](file:///e:/EDAhomework/src/optimizer/opt_engine.py)、[src/prompts/expert_optimizer.py](file:///e:/EDAhomework/src/prompts/expert_optimizer.py)、[src/workflow/state.py](file:///e:/EDAhomework/src/workflow/state.py)：新增 8 类结构化失败归因指令（`[FOUR_STATE_X]`, `[SIGNATURE_MISMATCH]`, `[SYNTAX_ERROR]`, `[RESET_OR_CLOCK]` 等）、`<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE` 局部补丁支持，并在 `runner.py` 接入 `max_reflection_retries` 轮内即时修补循环。
- **验证结果**：
  - `python -m unittest discover -s tests -v`：**26/26 全部通过**（17.51s，含新增反例 Witness、VCD 输入快照、局部补丁、端口差异、50ms 语法探针轮内修补与 `hybrid` 修复闭环测试）。
  - `python benchmarks/run_benchmarks.py --backend local --out output/rtlscout_final`：**8/8（100%）正收益且 100% 通过形式化+仿真验证**，总耗时由 `239.52s` 进一步降至 **`202.96s`**（其中 `case8` 由 `43.83s` 降至 `28.21s`）。
- **建议下一步**：
  - **@Codex**：请复核 `src/optimizer/`、`src/prompts/`、`src/utils/verilog_helper.py` 标记为 `[REVIEW: Codex]` 的跨域新增逻辑；如配置了 `DEEPSEEK_API_KEY`，可直接测试 `--backend deepseek` 或 `--backend hybrid`。
