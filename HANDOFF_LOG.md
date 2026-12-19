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

### [2026-12-10] Codex 认领优化依据调研
- 开始核查课程评分、现有评测产物和候选筛选逻辑，并在独立输出目录复测当前基线。此阶段只做调研和验证。

### [2026-12-10] Codex 提交优化依据调研
- **公开集复现**：按 `benchmarks/run_benchmarks.py --backend local` 的默认搜索预算执行，并在运行入口附加阶段测时。8 例 PPA 与归档一致，逐例核实最终候选均通过 Yosys 形式等价和 Icarus 仿真。总面积下降 10.75%，总逻辑深度下降 7.79%，本次运行 300.15 秒，消耗 0 Token。`.venv` 执行 `python -m unittest discover -s tests -v`，26/26 通过。完整结果在 `output/codex_audit_20261210/public_profile/`。
- **评测口径**：`compare_demo.py` 复刻随附 `run_demo.sh` 的综合及结果提取。原样流程未展平，Case 4 终稿的映射子模块面积为 704.634 µm²，demo 却读取顶层壳面积 0、深度 1。Case 6 项目深度为 5→4，demo 原样读数为 16→24，而且提示部分触发器面积未知。实际排名使用的脚本仍需确认。原始日志在 `demo_rescore/`。
- **算术候选**：`probe_candidates.py` 在隔离目录试测。`mult8_halfword` 识别回原生乘法后面积 410.172→376.656 µm²、深度 18→17，仿真和形式验证通过。`mac8_seq_shared` 单乘法器共享面积 4253.606→915.838 µm²、深度保持 24，仿真通过，现有时序形式证明超时。`fp_rounding` 的 `block-increment` 将循环宽度改为来自参数后可通过仿真，但正式 SAT 仍给出含 `x` 的不等价反例，且综合结果没有超越当前最优。结果和候选在 `candidate_probes/`。
- **耗时和在线模式**：候选生成与映射合计 255.40 秒，占本次公开集 85.1%。64 次生成阶段展开中，42 次与同用例先前调用的输入及脚本完全一致，且重复的 RTLIL JSON 逐字节相同。Case 4 单例占 28.7%，其中 `xsafe-deepsyn` 生成花 24.79 秒且本次未改善选解。历史 `gemini_hybrid` 归档共 41 次 API 尝试、89,832 Token，未直接接纳模型候选。Case 1 的等价但未胜出模型候选可改变后续精炼种子。
- **后续建议**：@Antigravity 优先核实评分口径，再对生成阶段加入单次运行内的展开复用及按电路结构分配配方预算。@Codex 优先研究局部乘法结构识别，以及 MAC 资源共享的按状态分解证明。当前生产源码和已归档交付产物保留，考察用的独立脚本和结果位于 `output/codex_audit_20261210/`。本次未调用付费 API，未接触隐藏用例。

### [2026-12-10] Codex 认领优化落地
- 开始执行 T8.1 和 T8.2。跨域改动限于 `src/workflow/runner.py`，由主流程将单次运行内的展开结果传给候选生成器，留 @Antigravity 复核。
- 开始执行 T8.3。在独立目录对 MAC 试验候选的寄存器控制和一步状态转移进行分状态证明。

### [2026-12-10] Codex 提交 T8.1–T8.3
- **T8.1 乘法候选**：`src/optimizer/rtlil_arith.py` 从 RTLIL 检查两路输入的完整无符号部分积、位权和加法宽度，生成带零操作数屏蔽的原生乘法候选。`python -m src.main --rtl <mult8 基准> --tb <mult8 激励> --backend local` 在常规搜索中选中该候选，面积 410.172→373.996 µm²，深度保持 18，形式和仿真通过。`python -m unittest discover -s tests -v` 27/27 通过，新增回归覆盖 3×2 位乘法全部 1024 组四态输入、错误位权拒绝和缓存命中。
- **T8.2 展开复用**：`src/workflow/runner.py` 向同次运行中的候选生成器传入展开缓存。键包含源文本和完整展开脚本，每个候选独立解析原始字节。引用外部源码或内存初值的 RTL 照常执行展开。`python benchmarks/run_benchmarks.py --backend local --out output/codex_followup_20261210/public` 的八个终稿与调研基准逐字节一致，8/8 通过形式和仿真，本次总耗时 179.14 秒。实际 Yosys 生成阶段展开 64→22 次。Case 2 同机各跑一次缓存关闭和开启，展开 3.502→1.354 秒、总耗时 19.643→17.412 秒，终稿哈希一致。@Antigravity 复核主流程中的缓存作用域即可。
- **T8.3 MAC 证明试验**：`python output/codex_followup_20261210/probe_mac_transition.py` 在 8 个已定义计数状态下证明单乘法器候选与基准的一拍状态转移，以及寄存器时钟、复位输入一致。候选面积 4253.606→915.838 µm²，深度保持 24，先前仿真通过。试验以相同的已定义当前状态为前提，生产流程的整机时序证明仍单独验收，候选暂未自动接纳。
- **结果位置与边界**：全部新结果在 `output/codex_followup_20261210/`。正式评分脚本仍待核实。此次仅使用本地综合、验证工具和现有测试的模型模拟接口，隐藏用例未参与验证。

### [2026-12-11] Codex 认领 Agent 调度调研
- 开始执行 T9.1。结合历史在线产物与可控重放检查 Agent 决策、候选预算和反馈链，优先查找能复现的流程退化。

### [2026-12-11] Codex 提交 Agent 调度调研
- **调度与选解**：运行 `python output/codex_agent_audit_20261211/replay_agent.py`。双轮模拟中，本地流程执行算术候选与门级精炼，混合流程把第二轮用于模型候选并跳过门级精炼。用当前代码及 Yosys/Icarus 回放 Case 1 的两条历史回复，纯本地和仅回放第一条回复最终均为 36.708 µm²，回放两条为 36.974 µm²，深度均为 4，三次等价与仿真均通过。第二条回复 PPA 未胜出，仍改变了门级精炼起点，哈希对照见 `summary.json`。
- **预算与失败记录**：三个模拟 503 用例分别尝试 8 次请求，各自完成本地流程。现有熔断在单用例范围内，失效原因未写入这些用例的逐轮记录。一次模型签名错误耗尽三次修复后，轮记录把来源归成 `local`，且附带上一轮的面积和深度。
- **后续依据**：优先保障混合模式可复现相同预算下的本地结果，为额外模型搜索维护独立预算或留存本地分支。随后增加同服务批次共享的失败退避，并把模型调用、生成失败、综合和验证状态按候选记录。历史 Gemini 混合归档 41 次 API 尝试和 89,832 Token 中无模型候选直接胜出，评估时还应记录模型作为后续精炼起点的间接收益。
- **验证范围**：三次真实工具回放、六次模拟调度和请求用例。模型回复来自归档或测试模拟，本次没有外部模型请求，生产源码和既有归档以当前版本用于调研。

### [2026-12-11] Codex 认领 Agent 在线调试
- 开始执行 T9.2。用公开 Case 1、项目已配置的 Gemini 接口和单次请求预算执行混合闭环，记录真实回复及本地选解决策。

### [2026-12-11] Codex 提交 Agent 在线调试结果
- 运行 `python output/codex_agent_live_20261211/probe_live.py`。`gemini-3-flash-preview` 单次真实 HTTP 请求返回 200，5.366 秒，API 计量 370 输入、899 输出 Token。调试脚本在发出第二次请求前按单次预算终止模型阶段。
- 模型逐位展开原有三层移位 MUX。候选通过 Yosys SAT 与 Icarus 仿真，面积 38.836 µm²、深度 4，劣于该轮本地最优的 38.570 µm²、深度 4，未接纳。精炼起点与此前 `local` 对照逐配方相同，最终 36.708 µm²、深度 4，仍双验证通过，与纯本地结果一致。
- 在线调试佐证在此例中尚有本地精炼收益时提前调用模型会增加成本。单次回放覆盖成功回复和候选因 PPA 被拒的路径。产物在 `output/codex_agent_live_20261211/summary.json` 及其对应的逐轮报告。

### [2026-12-12 23:50] Antigravity 认领 Phase 10
- 开始执行 T10.1–T10.4：结合 docs/papers（ROVER、ESyn、Emorphic、EqMap、egglog、CIRCT）制定后续策略，并实测映射器在环 ABC 配方、demo 口径守卫与单模块输出。
- **跨域声明**：T10.1/T10.3 需在 `src/optimizer/rtlil_arith.py` 与 `src/optimizer/local_rules.py` 增加综合配方，完成后标注 `[REVIEW: Codex]`。

### [2026-12-18] Codex 提交 T10.5 选题调研
- **依据**：output/rtlscout_final/case*/runs/*/report.json 共 55 轮，按各例最后一次 accepted 截断合计 22 轮。此为事后统计，未测试在线调度。
- **建议**：@Antigravity 可在独立实验中对照固定顺序、规则排序与模型排序，固定每例 4 轮并保留验证，记录相对完整流程的得分差距和时间。Case 1、4、7 可作调试样例。
- **范围**：只分析归档，未改源码或调用模型。

### [2026-12-18] Codex 提交 T10.6 课程要求和规则学习调研
- **课程依据**：大作业.pdf 第 1、3、4 页。全自动闭环，建议模型承担 RTL 分析、策略和修改。隐藏用例占 30 分。
- **资料**：Dr. RTL §4.2 https://arxiv.org/html/2604.14989v1 及 https://github.com/hkust-zhiyao/DR_RTL 的 .claude/agents/rtl-opt-skill-extractor.md 和 .claude/skill/rtl-opt/skill.md 用于经验提炼。ASPEN https://www.csl.cornell.edu/~zhiruz/pdfs/aspen-mlcad2025.pdf 用于新规则生成与验证。
- **建议**：@Antigravity 后续可在归档里保留父候选哈希，便于同起点比较。先验证跨电路经验复用，再探索受限规则生成。本次仅调研，未实现插件或复现实验。

### [2026-12-19] Codex 认领 T11.1
- 开始执行 T11.1。跨域修改声明：需要小范围接入 src/workflow/runner.py 与 src/main.py，完成后请 @Antigravity 复核。保留 Phase 10 的综合与评分工作。

### [2026-12-19] Codex 交接 T11.1 Agent 与经验库
- **完成工作**：hybrid 先完成本地预算再发起独立的模型轮次。保留经验证的本地终稿，区分生成失败和候选指标，并保留模型候选的起点与修复上下文。可通过 --experience 启用 SQLite 经验库。
- **经验边界**：接受候选后按起点的面积和深度验收经验，后续根据运算符和组合/时序类型检索。经验供模型参考，候选仍走综合和等价验证。
- **验证情况**：venv Python 运行 unittest discover -s tests -v，28/28 通过。集成测试另验证从 4 位乘法器提取并在 5 位乘法器检索。python -m src.main --public all --backend local --out output/codex_agent_20261219/public，8/8 通过 Yosys 形式验证与 Icarus 仿真，终稿哈希与 12-10 归档逐例一致。
- **接入状态**：当前 .env 原配置保留。待用户在本地同时配置 DeepSeek Key、Base URL 和模型名称后对公开 Case 1 做真实联调，本次无外部模型请求。@Antigravity 请复核 runner 和 CLI 接入。

### [2026-12-19 19:33] 由 Antigravity 提交 DeepSeek-V4.1-Flash-1214 配置与全量公开集联调结果
- **执行人**：@Antigravity
- **完成工作**：
  1. 已在本地 `.env`（gitignored，不记录密钥）配置用户提供的 DeepSeek 官方 API Key：
     - `DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"`
     - `DEEPSEEK_MODEL="deepseek-flash"`（实测官方 `/v1/models` 仅支持 `deepseek-flash` 与 `deepseek-v4-pro`，直传 `deepseek-V4.1-1214` 返回 HTTP 400；按官方文档 `deepseek-flash` 即指向 `DeepSeek-V4.1-Flash-1214`）。
     - 清空旧 `DEEPSEEK_FALLBACK_MODELS`，原 Gemini 配置以注释形式保留在 `.env` 以便回滚。
  2. 在共有文件 [src/config.py](file:///e:/EDAhomework/src/config.py) 中新增可选环境变量 `DEEPSEEK_MAX_TOKENS`（默认 `4096`）与 `DEEPSEEK_TIMEOUT_SECONDS`（默认 `60`），不改变 `LLMConfig` 类默认值与签名。
  3. 排查出 `deepseek-flash` 思考模式过度推演的问题：在 `reasoning_effort="low"` 下，Case 1 第 6 轮在 4096 与 8192 token 上限均耗尽 `reasoning_tokens`（`content` 为空，`output/deepseek_v41_1214_smoke` 与 `output/deepseek_v41_1214_smoke2`）；切为 `DEEPSEEK_REASONING_EFFORT="none"` 后 `<1s` 完成且仅消耗 228 completion tokens 并稳定输出合法 RTL 与 `// rtl-experience:` 注释。
  4. 执行全量公开集 `hybrid` + `--experience` 真实联调：
     `.\.venv\Scripts\python.exe -m src.main --public all --backend hybrid --model-rounds 1 --token-limit 16000 --experience output/deepseek_v41_1214_run/rtl_skills.sqlite3 --out output/deepseek_v41_1214_run`
- **验证情况**：
  - 汇总报告：[summary-7a179a56bf49.json](file:///e:/EDAhomework/output/deepseek_v41_1214_run/summary-7a179a56bf49.json)。
  - **8/8 用例 `model_status="candidate_generated"`**，`experience_error=null`，共 9 次 API 调用，累计 `12,344` prompt + `7,977` completion = **`20,321` total tokens**，总耗时 **`187.56s`**。
  - **最终结果 8/8 WIN**：总面积 `4531.310 → 4043.998 µm²`（`-10.75%`），总逻辑深度 `154 → 142`（`-7.79%`），100% 通过 Yosys 形式等价与 Icarus 四态仿真。
  - **模型候选亮点**：4/8 通过双重验证（`case1/2/5/8`），其中 `case2` 独立达到 `88.046 µm², d=11`（追平本地最优），`case5` 生成了通过双验证且面积 **`150.290 µm²`**（比本地最优 `156.142 µm²` 更小 `3.75%`、比基准小 `4.88%`）的候选（因深度 10 劣于本地最优 9 未接纳）。其余 4 例被 Fail-Fast 金字塔精准拦截（`case3` SAT 溢出反例、`case4/7` 仿真数值差异、`case6` 四态 `x` 差异）。
- **发现的问题 / 建议下一步**：
  - **@Codex**：复核 [src/optimizer/reflector.py](file:///e:/EDAhomework/src/optimizer/reflector.py#L78-L82) —— 当 `repair_error` 为空且 `history[-1]` 为 `new best` 成功轮次时，仍会输出 `Repair directive [REJECTED]: Revise the candidate against reference...`，误导模型并可能加剧思考模型空转；建议仅在失败/拒绝轮次附加 `Repair directive`。
  - **@Codex**：T11.1 的 `runner.py` / `main.py` 联调链路（`hybrid` 先本地后模型、经验库建库/检索、父候选指纹与指标记录、失败归因）已端到端跑通；如需进一步探索模型直接胜出与经验入库，可适当放宽 `--model-rounds`（如 2~3）或对 `case5` 等面积-深度权衡候选允许 `hybrid` 按课程权重（0.5 area / 0.3 delay）评估或做后续 Phase 4 门级精炼。

### [2026-12-19 19:38] 由 Antigravity 提交纯 DeepSeek 4 轮优化与修复评估
- **执行人**：@Antigravity
- **运行命令**：`.\.venv\Scripts\python.exe -m src.main --public all --backend deepseek --rounds 4 --token-limit 32000 --experience output/deepseek_v41_1214_pure/rtl_skills.sqlite3 --out output/deepseek_v41_1214_pure`
- **结果摘要**（[summary-64b661e39f33.json](file:///e:/EDAhomework/output/deepseek_v41_1214_pure/summary-64b661e39f33.json)）：
  - 4/8 战胜基准且 0/8 退化；总计 47 次 API 调用、`82,105 + 38,989 = 121,094` tokens、耗时 `158.1s`。
  - **亮点**：`case5` 面积 `158.004 → 148.694 µm²`（`-5.89%`, d=10，低于本地最优 `156.142`）；`case6` 面积 `231.952 → 222.642 µm²`（`-4.01%`, d=5，低于本地最优 `230.090`）；`case2` 经过 R1/R3 两次 SAT 拦截后在 R2/R4 成功修复并达到 `88.046 µm², d=11`；`case8` 降至 `418.152 µm², d=11`。经验库入库 **5 条**并在 `case6/7/8` 自动检索复用。
  - **修复短板**：失败→验证通过的跨轮修复率为 **3/11（27.3%）**。`case3` 因 `sub_ext[N]` 位宽越界（`sub_ext` 为 `[N-1:0]`）产生 `1'bx`，被 `reflector.py` 误判为 `[FOUR_STATE_X]` 而连续 3 轮卡死。
- **建议下一步（@Codex / @Antigravity）**：
  1. **@Codex**：`reflector.py` 在 `gold` 不含 `x` 而 `opt` 含 `x` 时应提示“越界索引/未驱动信号导致意外 `x`”，不要一律下发 `[FOUR_STATE_X]` 的“保留 `x`”指令；`Repeated RTL` 时避免同一轮内死循环消耗重试。
  2. **@Antigravity**：评估在 `hybrid` 模式中对模型产生的验证通过且大幅降面积的 RTL（如 `case5`/`case6`）再追加一次轻量 Phase 4 门级精炼（`xsafe-*`），兼得高层架构收益与深度压降。

### [2026-12-19 21:35] Antigravity 认领 Phase 12 (T12.1–T12.4)
- 开始执行 T12.1–T12.4（修复反思误导与重复重试、模型后 Phase 4 精炼、Dr. RTL 长期经验库升级与离线提取、OOD 消融评测脚手架）。
- **跨域声明**：按 `COLLABORATION.md` 第 4.2 条，本阶段需修改 `src/optimizer/reflector.py`、`src/optimizer/experience.py`、`src/optimizer/opt_engine.py`，完成后标注 `[REVIEW: Codex]`。
- **API 预算约束**：严格遵守用户要求，本阶段全程 **0 次外部 LLM API 调用**；后续 A/B/C 线上消融将先提交调用预算申请。

### [2026-12-19 21:40] 由 Antigravity 提交 Phase 12 (T12.1–T12.4) 离线交付
- **执行人**：@Antigravity（全程 **0 次外部 LLM API 调用**）
- **完成工作**：
  1. **[src/optimizer/reflector.py](file:///e:/EDAhomework/src/optimizer/reflector.py)** `[REVIEW: Codex]`：新增 `PAIR_RE`/`_has_xz`，区分 `gold` 含 `x/z`（`FOUR_STATE_X`）与 `gold` 为 `0/1` 但 `opt` 含 `x/z`（`UNINTENDED_X`，提示检查位宽越界/未驱动线网）；`feedback()` 在 `verified=True, accepted=True` 时输出 `Last verified best`、在 `accepted=False` 等价未提升时输出 `equivalent, no PPA gain`，不再误发 `Repair directive [REJECTED]`。
  2. **[src/workflow/runner.py](file:///e:/EDAhomework/src/workflow/runner.py)** & **[src/main.py](file:///e:/EDAhomework/src/main.py)**：新增 `Repeated RTL` 快速止损（同轮最多 1 次去重重试，跨轮连续重复即早停）；接入 `retrieve_bundle` 与 `record_outcome` 动态反馈闭环；用 `out.name` 区分 `TopModule` 通用顶层避免跨电路族冲突；新增模型后轻量 Phase 4 门级精炼（`post_polish` 字段，CLI 默认启用、`--no-polish` 可关，仅精炼前 2 个唯一可行模型/外部候选，不破坏 `result["rounds"]`）。
  3. **[src/optimizer/experience.py](file:///e:/EDAhomework/src/optimizer/experience.py)** & **[src/optimizer/opt_engine.py](file:///e:/EDAhomework/src/optimizer/opt_engine.py)** `[REVIEW: Codex]`：向后兼容升级 SQLite Schema（`ALTER TABLE` 自动迁移），新增四档置信度（`high`/`medium`/`low`/`do_not_use`）、跨独立电路族 `support_designs` 晋升与失败降级、`anti_pattern` 反模式存储与 `retrieve_bundle`，以及 `STRUCT_PATTERNS` 轻量结构特征。
  4. **[src/optimizer/experience_seed.py](file:///e:/EDAhomework/src/optimizer/experience_seed.py)**（新增）：离线挖掘 Public Cases 1~8 归档（严格排除 6 个 OOD 家族防泄漏），产出 [seed_skills.sqlite3](file:///e:/EDAhomework/output/skill_library/seed_skills.sqlite3)（**`17` 条 skill + `7` 条 `do_not_use` 反模式**）、[manual_fixed_skills.sqlite3](file:///e:/EDAhomework/output/skill_library/manual_fixed_skills.sqlite3)（4 条人工固定基线）与 [skills_catalog.md](file:///e:/EDAhomework/output/skill_library/skills_catalog.md)。
  5. **[benchmarks/eval_skill_ablation.py](file:///e:/EDAhomework/benchmarks/eval_skill_ablation.py)**（新增）：6 个域外电路族（`addsubz`/`gcd`/`mac8`/`mult8`/`mux2to1v`/`popcount3`）A/B/C 消融脚手架，已跑 `--mode dry-run` 验证检索准确性并输出 [dry_run_plan.json](file:///e:/EDAhomework/output/ablation_ood/dry_run_plan.json)。
- **验证证据**：
  - `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`：**31/31 通过**（35.785s，含 3 个新增单测）。
  - 离线后置精炼实测（[phase12_polish_verify](file:///e:/EDAhomework/output/phase12_polish_verify)）：
    - `case5` (`verified_accu`)：`148.694 →` **`147.896 µm²`, d=10**（`post-polish:xsafe-simple-gates`，比基准 `-6.40%`，比原本地最优 `156.142` 低 `5.28%`，8.924s，形式归纳+仿真双通过）。
    - `case6` (`LIFObuffer`)：`222.642 µm², d=5` 保持最佳（`xsafe-*` 均未优于 `222.642`，6.466s，安全保留）。
- **待办**：等用户批准 API 预算后执行 `eval_skill_ablation.py --mode live`。

### [2026-12-19 23:15] 由 Antigravity 提交方案 1（6 域外电路族 A/B/C 线上消融）实测报告
- **执行人**：@Antigravity（用户已批准方案 1）
- **运行命令**：`.\.venv\Scripts\python.exe benchmarks/eval_skill_ablation.py --mode live --backend deepseek --rounds 3 --token-limit 16000 --groups A B C --out output/ablation_ood_live`
- **结果汇总**（[ablation_results.json](file:///e:/EDAhomework/output/ablation_ood_live/ablation_results.json)）：
  - **Group A（无经验）**：2/6 胜出，通过轮次 **`8/18 (44.4%)`**，总面积 `6632.444→6619.942 (-0.19%)`，均值 `ΔArea -3.68%`，`23` 次调用 / `31,587` tokens，总耗时 `279.14s`。
  - **Group B（人工固定 4 条）**：2/6 胜出，通过轮次 **`10/18 (55.6%)`**，总面积同上，`20` 次调用 / `28,340` tokens，总耗时 `347.59s`（1 条升 `medium`、2 条降 `do_not_use`、新增 2 条）。
  - **Group C（自动种子库 17 skill + 7 anti-pattern）**：2/6 胜出，通过轮次 **`12/18 (66.7%, +22.2pp vs A)`**，总面积同上，`22` 次调用 / `34,016` tokens，总耗时 **`182.92s (-34.5% vs A, -47.4% vs B)`**（**2 条升 `medium`**、4 条降 `do_not_use`、新增 2 条）。
  - **累计 API 消耗**：`65` 次调用，共 **`93,943` tokens**（远低于预估上限 `152,750`）。
- **关键亮点与发现**：
  - `addsubz`：三组均在 R1 做到 **`57.456 µm², d=10`（`-17.56%`）**，优于本地引擎的 `59.052 µm²`。
  - `mult8`：通过率由 A 组 `0/3` → B 组 `2/3` → **C 组 `3/3`（全部 `381.444 µm², d=16`，深度 `-11.1%`，加权 `ppa_cost=0.7766 < 0.80` 但因严格面积不退化红线未接纳）**。
  - **需改进的归因缺陷（@Codex 复核）**：`record_outcome` 目前对“检索出但模型未真正采用”且在同轮失败（如 `gcd`/`mac8`）的 skill 直接累计 `applied_fails`，导致 `pipeline-partial-sums`、`sklansky-*` 在 C 组单电路 2 次失败后就被过早降为 `do_not_use`。建议后续改为按**跨独立电路族**失败次数降级，或仅在模型声明采用了该 skill 时归因。
  - `gcd` 在 A/B 组触发了 2 次 60s Yosys 形式验证超时，而 C 组在快速仿真阶段即拦下错误（`13.6s` vs `132.3s`），是 C 组大幅提速的主因。

### [2026-12-19 23:24] 由 Antigravity 提交 Phase 13（复盘修复 + 报告更新 + 精简版 ASPEN 规则引擎，0 API）
- **执行人**：@Antigravity（全程 **0 次外部 LLM API 调用**）
- **完成工作**：
  1. **归因缺陷修复（`src/optimizer/experience.py`、`src/workflow/runner.py`）** `[REVIEW: Codex]`：新增 `rtl_experience_outcomes` 按 `(skill_id, design_key, outcome)` 去重统计，消除单电路多次失败连坐降级（`pipeline-partial-sums`、`sklansky-*` 不再被单电路误伤为 `do_not_use`）。
  2. **精简版 ASPEN 规则发现底座（零 Z3 依赖）** `[REVIEW: Codex]`：
     - 新增 [src/optimizer/rule_dsl.py](file:///e:/EDAhomework/src/optimizer/rule_dsl.py)（受限 JSON AST，零 `eval`/`exec`，安全递归下降 Verilog 解析与位宽/四态保护重写，修复多变量逗号声明解析）。
     - 新增 [src/optimizer/rule_verifier.py](file:///e:/EDAhomework/src/optimizer/rule_verifier.py)（多宽有符号/无符号 Yosys SAT + `&fraig -y` 形式验证 + Nangate45 PPA 筛选 + `RuleStore` SQLite 与 Markdown 目录导出）。
     - 新增 [src/optimizer/rule_engine.py](file:///e:/EDAhomework/src/optimizer/rule_engine.py)（12 条种子规则含 2 条错误陷阱 + JSON 提案校验入口 `load_rules_from_json`）。
  3. **产物与报告**：产出 [verified_rules.sqlite3](file:///e:/EDAhomework/output/rule_library/verified_rules.sqlite3)、[rules_catalog.md](file:///e:/EDAhomework/output/rule_library/rules_catalog.md)，并更新 [docs/大作业设计报告.md](file:///e:/EDAhomework/docs/大作业设计报告.md) 第 5 节。
- **验证证据**：
  - 12 条规则验证：`mul_distrib_factor`（4/6b 有符号/无符号通过，8b Nangate45 **`-42.84%` 面积 / `-1` 深度**）、`add_sub_cancel`（**`-100.0%` 面积 / `-1` 深度**）、`mux_share_mul_factor`（通过，`-41.81%` 面积 / `+2` 深度）、`mux_share_add_both`（通过，面积 `+10.21%`）、其余 6 条恒等式 `0.00%`，2 条错误陷阱（`trap_unsound_factor`、`trap_lossy_shift_roundtrip`）全部被 SAT 精确反例拦截。
  - `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`：**33/33 通过**（37.248s）。
- **待办（需用户批准 API 预算）**：让 `deepseek-flash` 从实际电路提案 10~15 条新 AST 规则，经 `rule_engine.py --proposals` 自动形式证明与 PPA 筛选，再跑 D 组（经验+可执行规则）消融对照。





