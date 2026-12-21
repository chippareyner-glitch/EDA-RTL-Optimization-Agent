# TASK_BOARD.md - 双 Agent 任务进度与认领看板

> **说明**：任务状态遵循 `[TODO]` -> `[IN_PROGRESS: Agent]` -> `[REVIEW: Agent]` -> `[DONE: Agent]`。任何 Agent 开始工作前先认领，完成后更新状态。

---

## 📊 阶段里程碑总览

| 阶段 | 阶段目标 | 主导 Agent | 进度状态 |
| :--- | :--- | :--- | :--- |
| **Phase 1** | 项目骨架、双 Agent 协作规范与基础设施 | Joint | 🟢 100% 完成 |
| **Phase 2** | Yosys 综合评估与等价性验证流水线 | Antigravity | 🟢 100% 完成 |
| **Phase 3** | RTL 优化算法、Prompt 策略库与 LLM 客户端 | Codex / Joint | 🟢 实现完成（待 @Codex 复核跨域增强） |
| **Phase 4** | 全自动闭环工作流控制引擎与状态机 | Antigravity | 🟢 100% 完成 |
| **Phase 5** | 8个公开测试用例端到端评测与参数调优 | Joint | 🟢 8/8 全部正收益 & OOD 泛化验证通过 |
| **Phase 6** | 期末大作业方案报告（10分）撰写与最终打包 | Antigravity | 🟢 100% 完成 |
| **Phase 7** | 修复效率、反例定位与容错闭环专项优化 | Joint | 🟢 `[DONE: Antigravity / REVIEW: Codex]` |

---

## 📝 详细任务分解清单

### Phase 1: 基础设施与骨架搭建 (Scaffolding & Config)
- [x] **T1.1**: 创建双 Agent 协作规范与专职手册 (`COLLABORATION.md`, `AGENT_*.md`) `[DONE: Antigravity]`
- [x] **T1.2**: 建立项目标准目录树结构 (`src/`, `yosys/`, `benchmarks/`, `docs/`) `[DONE: Antigravity]`
- [x] **T1.3**: 编写全局通用配置文件 `src/config.py` (API配置、评分公式权重、超时时间) `[DONE: Antigravity]`
- [x] **T1.4**: 下载/整理课程公开演示代码与 Public Cases 1~8 至 `benchmarks/public/` `[DONE: Antigravity]`

### Phase 2: Yosys 自动化工具链 (Yosys Toolchain & Verification) - 主导: Antigravity
- [x] **T2.1**: 编写 Yosys/Iverilog 形式与仿真等价性验证核心包装器 `src/tools/equiv_checker.py` & `src/tools/formal_checker.py` `[DONE: Antigravity]`
- [x] **T2.2**: 编写 Yosys 逻辑综合与 ABC 延迟分析脚本 `yosys/synth.ys` 与包装器 `src/tools/synth_evaluator.py` `[DONE: Antigravity]`
- [x] **T2.3**: 实现综合报告结构化解析器（准确提取 Cell 面积、逻辑深度与关键路径 `timing_summary.json`） `[DONE: Antigravity]`
- [x] **T2.4**: 实现综合效益得分计算器与课程加权 PPA 代价函数 (`src/workflow/state.py`) `[DONE: Antigravity]`

### Phase 3: RTL 优化大脑与 Prompt 工程 (Optimizer & Prompts) - 主导: Codex
- [x] **T3.1**: 实现多兼容 LLM 交互客户端 `src/optimizer/llm_client.py` (含 429/5xx 重试、Token 统计与熔断) `[REVIEW: Codex]`
- [x] **T3.2**: 实现 Verilog 语法辅助器 `src/utils/verilog_helper.py` (提取模块名、端口列表、代码块抽取) `[REVIEW: Codex]`
- [x] **T3.3**: 设计专用于组合逻辑与时序逻辑的 Prompt 模板库 `src/prompts/expert_optimizer.py` 与策略库 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T3.4**: 实现等价性失败反思修正器 `src/optimizer/reflector.py`、字级算术引擎 `src/optimizer/rtlil_arith.py` 与局部规则引擎 `src/optimizer/local_rules.py` `[REVIEW: Codex]`
- [x] **T3.5**: 编写优化器核心单测 `tests/unit/test_optimizer.py` (含课程权重折中与 ElitePool 测试) `[REVIEW: Codex]`

### Phase 4: 主闭环控制引擎 (Closed-Loop Engine) - 主导: Antigravity
- [x] **T4.1**: 实现优化状态、RTLScout 精英池与经验记忆跟踪器 `src/workflow/state.py` `[DONE: Antigravity]`
- [x] **T4.2**: 实现四阶段可组合闭环驱动器与 PPA 快速预筛 `src/workflow/runner.py` `[DONE: Antigravity]`
- [x] **T4.3**: 实现主入口 CLI `src/main.py`（支持 `local`/`deepseek`/`hybrid`）与批量评测脚本 `benchmarks/run_benchmarks.py` `[DONE: Antigravity]`

### Phase 5: 评测基准运行与性能调优 (Benchmark & Tuning) - 协作: Joint
- [x] **T5.1**: 运行组合逻辑公开用例 (Case 1~4) 并记录收益（4/4 全部正收益，100% 等价） `[DONE: Antigravity]`
- [x] **T5.2**: 运行时序逻辑公开用例 (Case 5~8) 并记录收益（4/4 全部正收益，100% 等价） `[DONE: Antigravity]`
- [x] **T5.3**: 针对时序逻辑与四态语义调优算术/重定时/污点隔离 ABC 与 Prompt 策略 `[REVIEW: Codex]`
- [x] **T5.4**: 引入 `&fraig` 组合 SAT 加速与 RTLIL PPA 1s 预筛，总耗时从 609.23s 降至 239.52s `[DONE: Antigravity]`

### Phase 6: 期末大作业方案报告与交付 (Report & Finalization) - 主导: Antigravity
- [x] **T6.1**: 整理公开用例 1~8 与跨电路族 OOD 泛化评测性能对比表格 `[DONE: Antigravity]`
- [x] **T6.2**: 撰写期末大作业方案报告 `docs/大作业设计报告.md` (融合华为 RTLScout 架构思想与实验全景) `[DONE: Antigravity]`
- [x] **T6.3**: 最终工程交付前全流程回归测试（23/23 单测与集成测试全部通过）与归档 `[DONE: Antigravity]`

### Phase 7: 修复效率与容错闭环专项优化 (Repair & Debug Efficiency) - 协作: Joint
- [x] **T7.1**: SAT 精确反例与输出差异 Witness 提取 + 内部寄存器分歧定位 `[DONE: Antigravity]` `[Lead: Antigravity]`
- [x] **T7.2**: Fail-Fast 四级验证金字塔（静态 -> 50ms 编译探针 & 行号报错 -> 快速仿真 -> 形式化证明） `[DONE: Antigravity]` `[Lead: Antigravity]`
- [x] **T7.3**: 轮内即时微修、局部 `SEARCH/REPLACE` 补丁模式、精细端口差异诊断与 `hybrid` 闭环 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T7.4**: 全套闭环回归测试（26/26 通过）与公开集速度/稳定性验证（202.96s, 8/8 WIN） `[DONE: Antigravity]`

### 优化依据调研

- [x] **当前项目优化依据**：复现公开集，核对课程 demo 口径，定位运行瓶颈，试测算术候选 `[DONE: Codex]`
- [x] **T8.1**：无符号部分积乘法识别与四态保护已接入，域外样本面积下降 8.82% `[DONE: Codex]`
- [x] **T8.2**：同次运行内复用 Yosys 展开，公开集 8/8 双验证通过且最终 RTL 字节一致 `[REVIEW: Antigravity]`
- [x] **T8.3**：MAC 隔离候选的 8 个已定义控制状态单步证明全部通过 `[DONE: Codex]`
- [x] **T9.1**：离线复现 Agent 的本地预算被挤占、精炼起点被改写、跨用例重复重试和失败指标串轮 `[DONE: Codex]`
- [x] **T9.2**：公开 Case 1 的 Gemini 单次真实请求及混合闭环复测完成 `[DONE: Codex]`

### Phase 10: 论文驱动的后续优化 (E-Graph / Tech-Aware / 口径鲁棒) - 主导: Antigravity
- [ ] **T10.1**：映射器在环 (mapper-in-the-loop) 扩展 ABC 配方组合与工艺感知回映射（ESyn / Emorphic 思路）余量实测 `[IN_PROGRESS: Antigravity]`
- [ ] **T10.2**：课程 demo 口径双指标守卫 + 终稿单模块展平输出，消除层次化外壳导致的面积 0 / 深度 1 误读 `[IN_PROGRESS: Antigravity]`
- [ ] **T10.3**：将胜出配方接入 Phase 4 并支持多轮组合直至不动点，公开集回归 `[IN_PROGRESS: Antigravity]`
- [ ] **T10.4**：后续优化策略文档（ROVER / ESyn / Emorphic / EqMap / egglog / CIRCT 映射到本项目） `[IN_PROGRESS: Antigravity]`

- [x] **T10.5**：评估下一步选题与最小对照实验 [DONE: Codex]
- [x] **T10.6**：核对课程要求与自动规则发现论文、代码 [DONE: Codex]
- [x] **T11.1**：接入可复用经验与可离线验证的 DeepSeek Agent（已完成 `deepseek-flash` / V4.1-Flash-1214 全量公开集联调，8/8 生成候选、28/28 单测通过） `[DONE: Joint]`

### Phase 12: P0 诊断与后置精炼 + P1 Dr. RTL 长期经验库升级 - 主导: Antigravity
- [x] **T12.1**：修复 `reflector.py` 成功轮误报 `[REJECTED]`、区分 `UNINTENDED_X` 与 `FOUR_STATE_X`，以及 `runner.py` 避免 `Repeated RTL` 同轮空转重试 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T12.2**：在 `runner.py` 接入模型后轻量 Phase 4 门级精炼（`xsafe-*`），并离线验证 `case5` 创新高 `147.896 µm², d=10`、`case6` 保住 `222.642 µm², d=5` `[DONE: Antigravity]`
- [x] **T12.3**：升级 `experience.py` 支持 Dr. RTL 四档置信度（`low`/`medium`/`high`/`do_not_use`）、动态晋升/降级、失败反模式与轻量结构特征 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T12.4**：构建离线经验提取器 `experience_seed.py`（Public Cases 1~8 生成 `17 skill + 7 do_not_use` 种子库）并完成 6 个域外电路族 A/B/C 线上消融（C 组通过率 `66.7%` vs A `44.4%` / B `55.6%`，总耗时降 `34.5%`，实耗 `93,943` tokens） `[DONE: Antigravity]` `[REVIEW: Codex]`

### Phase 13: 归因修复、报告更新与精简版 ASPEN 规则验证引擎（0 API） - 主导: Antigravity
- [x] **T13.1**：修复 `experience.py` 的 `record_outcome` 按独立电路族去重统计（消除单电路 2 次失败连坐降级），更新 [docs/大作业设计报告.md](file:///e:/EDAhomework/docs/大作业设计报告.md) 第 5 节 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T13.2**：构建精简版 ASPEN 受限表达式 DSL（`rule_dsl.py`）、多宽 Yosys SAT + `&fraig -y` 形式验证与 Nangate45 筛选器（`rule_verifier.py`）及种子规则库（`rule_engine.py`），验证 12 条规则（2 条 `verified:ppa=1`、8 条 `verified:ppa=0`、2 条陷阱 `rejected`），33/33 测试通过 `[DONE: Antigravity]` `[REVIEW: Codex]`

### Phase 14: 跑分导向的通用 ABC 串联配方与单模块兼容优化（0 API） - 主导: Antigravity
- [x] **T14.1**：审计 `run_demo.sh` 评分口径并修复非参数化设计纯单模块输出（消除 `case1/4/5/6/8` 的 `0.000000, d=1` 误读）及 `verilog_helper.py` 内联 `function` 非 ANSI 解析 bug `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T14.2**：新增 7 组通用 X-safe ABC 与 `share + ABC` 串联配方，公开集 8/8 总面积刷新至 **`4016.600 µm²` (`-11.36%`, 均值 `-6.85%`)**，`case4` `-8.05%`、`case5` `-3.87%/d-1`、`case7` `-14.96%`；域外 `addsubz_dual` 刷新至 **`52.934 µm²` (`-24.05%`)**、`mult8_halfword` 刷新至 **`347.662 µm², d=16` (`-15.24%/d-2`)**；33/33 单测通过 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T15.1**：基于胜率裁剪 4 个零胜出冗余 Phase 4 配方（11→7）并加入单用例 2 次形式超时熔断；公开集保持 **`4016.600 µm²` (`-11.36%`)** 零退化且耗时 **`304.42s → 235.39s` (`-22.7%`)**，`gcd_v4` **`436.39s → 157.38s` (`-63.9%` / `2.77×`)**，34/34 单测通过 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T16.1（可逆临时开关，待问老师口径）**：默认 `WRAP_PARAM_SPECIALIZATION=0`，保留原参数头 `#(...)` + 符号位宽声明并拆掉 `<top>__mapped`/`generic_design` 保护壳出纯单模块；**8/8** 在 `run_demo.sh` 下均不再读出 `0.000000, d=1`，公开集刷新至 **`4009.152 µm²` (`-11.52%`, 均值 `-7.05%`) / `d=144` / `217.40s` / 0 Token**，34/34 单测通过。若老师确认带 `flatten` 且测非默认参数，设 `WRAP_PARAM_SPECIALIZATION=1` 一键恢复 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T17.1（第三阶段 LLM 自动规则发现闭环）**：新增 `src/optimizer/rule_discoverer.py` 并实测调用 `deepseek-flash` 2 轮（`2` 次调用 / **`4,225` tokens** / `56.9s`），`20/20` 通过 Yosys SAT 形式证明并筛出 **3 条真 PPA 正收益新规则**：`mul15_sub_shift`（`-58.80%`, d-2）、`mul7_sub_shift`（`-38.59%`, d-1）、`mul9_add_shift`（`-21.93%`, d+0） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T18.1（全量 8 例最新版 `hybrid` 闭环实测）**：将 5 条 `verified:ppa=1` ASPEN 规则接入 Phase 1，跑完 Case 1~8 `hybrid --model-rounds 2`（`19` 次调用 / **`49,676` tokens** / `384.32s`）；总面积刷新至 **`4006.226 µm²` (`-11.59%`, 均值 `-7.21%`)** / `d=144`，其中 **`case6` 由大模型结合跨电路经验击败本地引擎至 `227.164 µm², d=4`** 并实时入库新经验且将 `natural-counter-wrap` 晋升 `medium` `[DONE: Antigravity]` `[REVIEW: Codex]`

### Phase 19–22: Structure-Guided RTL Optimization & Sound Dead-X Formal Acceleration（0 API） - 主导: Antigravity
- [x] **T19.1**：构建 `src/optimizer/structure_analyzer.py`，从 RTLIL 拓扑提取 `cmp_sub_chain` / `mux_mul_bank` / `addsub_branch` / `partial_product_tree` / `pipeline_adder` / `dup_reg_accum` 与每级位宽/拓扑深度/是否需 `$ne` 极简摘要 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T21.1**：构建 `src/optimizer/strategy_executor.py` 并接入 `rtlil_arith.py`/`local_rules.py`（参数化 `cmp_sub` 逐级架构、`lt`/`ge` 免 `$ne`、`opt -full` 无显式 X/Z 安全自动升级）。**0 API** 公开集创新高 **`4531.310 → 3968.986 µm²` (`-12.41%`, 均值 `-7.72%`) / `d=154 → 143` (`-7.14%`) / 231.43s**（`case4` `689.472/61 → 649.306/60`），`DemoEvaluator` 8/8 `mods=1` `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T22.1（0 API 形式验证加速）**：定位 `gcd_v4`/`gcd_v5` SAT 超时根因（`proc` 对过程式局部变量生成 120 个不可达 `'x'` `$procmux`，迫使 `formal_checker.py` 禁用 `&fraig -y`），在 [formal_checker.py](file:///e:/EDAhomework/src/tools/formal_checker.py) 新增符合 IEEE 1364 四态严谨性的保守 X 可达性监控器（含 `_has_undriven_bits` 拦截未驱动线与 5 项四态陷阱回归测试）。**37/37 单测通过**；`gcd_v4` 从 `baseline_fallback (216.14s)` 翻转为 **`1701.868/d=267 → 1483.482/d=245` (`-12.83%`, `d-22`, `verified_candidate`)**、`gcd_v5` 翻转为 **`1990.744/d=141 → 1969.198/d=141` (`-1.08%`, `87.83s`, 提速 `2.01×`)**，14 个未见变体胜率提升至 **`9/14 WIN`** `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T20.1（DeepSeek `arch_plan` 策略规划器，共 14 次调用 / `11,205` tokens）**：构建 [strategy_planner.py](file:///e:/EDAhomework/src/optimizer/strategy_planner.py)（含 `POST_RECIPE_HINTS` 与 Mock 单测通过）。盲测 `gcd_v5` R3 自主发明「22 `native` + 2 `sklansky` + `xsafe-deepsyn`」，**`1990.744/d=141 → 1859.872/d=124` (`-6.57%`, `d-17`)** 碾压固定 Phase 22；`gcd_v4` R2 达 **`1505.826/d=249` (`-11.52%`, `95.4s`)**；跨电路复用延迟剪枝（0 API）刷新 **`gcd_v4` `1414.056/d=250` (`-16.91%`)**、**`gcd_v5` `1823.962/d=130` (`-8.38%`)**；`case4` 补跑（5 次调用 / `4,146` tokens）在提示后切到 `xsafe-level-aig` 并独立提出 `alt_even`/`alt_odd`（配 `simple-bal` 得 `667.394/d=64`），未超 `649.306/d=60` `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T16.2**：核对现状，复核 34 项测试、Phase 16 归档及 Phase 17 规则匹配，复现 3 个非默认位宽编译失败 [DONE: Codex]
- [x] **T17.2**：确定基于真实 RTLIL 结构定向发现并复用优化策略的方向与验收标准 [DONE: Codex]
