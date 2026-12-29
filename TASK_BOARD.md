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
- [x] **T10.1**：映射器在环 (mapper-in-the-loop) 扩展 ABC 配方组合与工艺感知回映射（ESyn / Emorphic 思路）余量实测（已并入 Phase 14/15，7 组 X-safe 配方胜出） `[DONE: Antigravity]`
- [x] **T10.2**：课程 demo 口径双指标守卫 + 终稿单模块展平输出（已并入 Phase 14/16，`WRAP_PARAM_SPECIALIZATION=0` 默认可逆；衔接 T23.1 / T23.2） `[DONE: Antigravity]`
- [x] **T10.3**：将胜出配方接入 Phase 4 并支持多轮组合直至不动点，公开集回归（已并入 Phase 14/15/21；耗时优化衔接 T23.6） `[DONE: Antigravity]`
- [ ] **T10.4**：后续优化策略文档（ROVER / ESyn / Emorphic / EqMap / egglog / CIRCT 映射到本项目；衔接 T23.8） `[TODO]`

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

### Phase 23 — Gemini 优化交接
- [x] **T23.0** 整理 Linux 实测、问题复现和分阶段验收清单 `[DONE: Codex]`
- [x] **T23.1** P0 修复 case2、3、7 参数覆盖并补等价与评分回归（`_emit_inline_generate_netlist` 单模块内联 `generate if`：`iv_def=0`/`iv_ovr=0`/`mods=1` 真实 Demo 面积与深度，且 Yosys `chparam` 非默认参数形式等价 3/3 `SUCCESS`） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.2** P0 区分内部排序与课程 Demo 最终判定（`demo_verdict()` + 报告 `Demo Verdict` 列，覆盖等面积/深度超限/验证失败/原稿回退） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.3** P0 复核工作区修改，完成 Linux `Yosys 0.33` `abc.rc` / `rule_discoverer` 修复、**44/44 全量单测**与 `output/phase23_local` 公开集回归（**8/8 WIN、8/8 Demo `ACCEPT`**，`4645.424 → 4173.274 µm² -10.16%`, `d: 179 → 144 -19.55%`, `382.94s`, `0` 段错误） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.4** P1 域外泛化与无 testbench 测试（11 个有激励变体 `10/11 WIN, 1 HOLD`；无 TB 实测 `addsubz_v3` `68.894/11 → 58.786/9 ACCEPT`、`popcount3_v1` `6.384/2 → 5.586/2 ACCEPT`；记录 `mac8_v1` 基准 RTL `always @(*) done = 1'b1;` 导致 Icarus 12 `done` 保持 `1'bx`） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.5** P1 hybrid 接入结构策略规划器并验证回退（`runner.py` + `--no-planner`，共享 `client` 预算与去重/签名/验证；Mock 测试覆盖合法/非法 JSON/重复计划/Yosys 超时/`ModelUnavailable` 全部保留最优已验证结果） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.6** P1 ABC 组合搜索与耗时优化（剖析 `case4` 174.84s 中 `deferred_polish` 占 89.78s；上限 `3→2` 并按 `ppa_cost` 排序后 `case4` 降至 **`145.71s (-16.7%)`**，总面积反降至 `4173.274 µm² (-10.16%)`） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.7** P1 更新 `README.md`、`docs/大作业设计报告.md`、`TASK_BOARD.md`、`HANDOFF_LOG.md`，并扫描已跟踪文件确认无硬编码密钥 `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T23.8** P2 在线 `hybrid` + `planner` + 增量规则发现实测（`deepseek-flash`, `reasoning_effort=none`, 合计 **`48,822` tokens**：`10` 冒烟 + `44,439` `phase23_hybrid` + `4,373` `rule_discoverer`）。`phase23_hybrid` 刷新 Linux 最优 **`4645.424 → 4045.328 µm² (-12.92%, 均值 -7.52%) / 8/8 Demo ACCEPT`**（`case4` `planner:slack_sklansky_tail` 仅 `739` tokens 达 `653.296/d=68`, `-19.02%`；`case2` `87.780/d=11`；`case8` `414.162/d=12`）；`rule_discoverer` 增量发现 4 条正收益新规则（`mul7 -45.45%/d-1`、`mul9 -21.93%`、`mul10 -21.93%`、`mul5 -21.53%`）并拦截 3 条错误提案。因 `benchmark_hits=[]`，未盲跑 D 组消融以节省 Token；`T10.4` 论文映射文档仍可选 `[DONE: Antigravity]` `[REVIEW: Codex]`

### Phase 24 — TA 新验收口径：完整面积（含 FF）+ ABC `stime` 真实延时（`ps`）
- [x] **T24.0** 升级统计口径（`synth.ys` + `synth_evaluator.py` + `state.py` + `runner.py` + `report_writer.py`），**45/45 单测通过（82.153s）**并重跑 `output/phase24_sta_local`（**6/8 STA & Demo 双 ACCEPT、0 退化**，总面积 **`-8.34%`**、总真实延时 **`7238.24 → 6901.28 ps (-4.66%, 均值 -9.70%)`**，`case3`/`case4` 安全回退待 T24.1 突破） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T24.1** 针对 `delay_ps` 退化新增 2 组通用延时平衡 X-safe 配方（`xsafe-gates-bal`、`xsafe-aig-rw-rf-bal`），并将 `sklansky-arith` 纳入 `deferred_polish`（补 `xsafe-simple-bal`、`xsafe-aig-rw-rf-bal`）；**45/45 单测通过（82.574s）**，`output/phase24_sta_local_v2`（0 API）达成 **`8/8 STA ACCEPT`、`8/8 Demo ACCEPT`、`0` 退化**：总面积 **`4645.424 → 4243.498 µm² (-8.65%, 均值 -4.69%)`**、总真实延时 **`7238.24 → 6672.91 ps (-7.81%, 均值 -11.69%)`**、总深度 `179 → 143`（`case3`: `-2.92% / -10.61%`, `case4`: `-0.13% / -2.97%, d: 82→52`, `case6`: `-9.16% / -31.90%`, `case7`: `-14.61% / -20.27%`） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [x] **T24.2** 在 `expert_optimizer.py` / `reflector.py` / `strategy_planner.py` / `runner.py` 注入 `delay_ps` 与 ABC `stime -p` 关键路径摘要，并完成 `output/phase24_sta_hybrid` 实测（`16` 次 / **`36,242` tokens** / `526.71s`，**6/8 STA & Demo 双 ACCEPT、0 退化**，总面积 **`-8.34%`**、总真实延时 **`-4.66%` / 均值 `-9.70%`**；持平 `phase24_sta_local`，模型在 `case5` 做到 `364.79ps`（但面积 `+1.9%`），`case6/8` 产出可行解未超局部最优） `[DONE: Antigravity]` `[REVIEW: Codex]`
- [ ] **T24.3** 已确认**无 SDC 约束**（与当前无 SDC 的 `abc -liberty ... stime -p` + `WireLoad="none"` 口径一致）；待与助教最终确认具体延时命令（ABC `stime` vs 新版 Yosys `sta` / OpenSTA） `[TODO]`

### Phase 25 — 有界扇出前缀树（Brent-Kung / Kogge-Stone）+ 嵌套 X-mask + 延迟精炼剪枝（0 API）
- [x] **T25.1** 在 [rtlil_arith.py](src/optimizer/rtlil_arith.py) 为 `PrefixBuilder` 与 `apply_sklansky_arithmetic` 新增有界扇出 `brent-kung-arith` / `kogge-stone-arith` 拓扑，升级 `pmux_valid` 支持嵌套 1-bit X-mask `$mux`/`$pmux` 树（修复 `case2` 漏匹配），在 [local_rules.py](src/optimizer/local_rules.py) 注册并默认 `rounds=19`；补充 4 态形式等价测试 `test_brent_kung_and_nested_xmask_prefix_equivalence` `[DONE: Antigravity]`
- [x] **T25.2** 修复 [verilog_helper.py](src/utils/verilog_helper.py) 转义标识符（如 `\_277_$func$input.v:326$2.b`）干扰非 ANSI 端口解析的问题（解锁 `case6` 剩余 7 组 Phase 4 配方，且验证金字塔精确拦截其中 `EMPTY` 四态 `x` 不匹配的 `xsafe-level-aig` / `xsafe-gates-bal`）；补充回归断言 `[DONE: Antigravity]`
- [x] **T25.3** 在 [runner.py](src/workflow/runner.py) 统一 `ElitePool`/`post_polish` 的 `delay_ps` 时序守卫，将 `deferred_polish` 拆为快速平衡层（Top-2 种子 × 3 配方）与重型 `&deepsyn` 层（双降 ≥10% 时跳过），**46/46 单测通过（83.434s）**。`output/phase25_sta_local_v2`（0 API）刷新最优：**`8/8 STA ACCEPT`、`8/8 Demo ACCEPT`、`100% EQUIV`、`0` 退化**：总面积 **`4645.424 → 4200.140 µm² (-9.59%, 均值 -5.41%)`**、总真实延时 **`7238.24 → 6515.44 ps (-9.99%, 均值 -14.72%)`**、总深度 `179 → 140`、`556.63s`（较 v1 `627.08s` 降 `11.2%`）；`case2/3/7` 参数覆盖编译与 `chparam` 形式等价 3/3 通过 `[DONE: Antigravity]`
- [x] **T25.4** 完成 5 组未见 OOD 变体新口径复测（`output/phase25_sta_ood`，0 API）：**5/5 STA & Demo 双 `ACCEPT`**（`addsubz_v3`: `-16.60% / -24.01%`, `mult8_e2`: `-17.68% / -12.80%`, `popcount3_v1`: `-8.33% / -12.62%`, `gcd_v4`: `-13.86% / -1.54%`, `gcd_v5`: `-2.28% / -1.08%`） `[DONE: Antigravity]`
- [x] **T25.5** 在无 SDC 新口径 Phase 25 底座上复测 `hybrid`（`output/phase25_sta_hybrid/summary-8901abaf2a1d.json`, `deepseek-flash`, `DEEPSEEK_REASONING_EFFORT=none`, `--model-rounds 2`, `--token-limit 24000`, `18` 次 / **`47,889` tokens** / `744.80s`）：持平 `phase25_sta_local_v2`（**8/8 STA & Demo 双 `ACCEPT`、0 退化**，`4200.140 µm² / 6515.44 ps`）；`planner:prefix_chain_bal` 较 Phase 24 显著压低 `case4` 延时（`3650.46 → 3184.54 ps`），`case6` `post-polish` 得 `204.288 µm² / 233.36 ps`，但均未全面超越本地最优 `[DONE: Antigravity]`

详见 [Phase 24 要求同步](COLLABORATION.md#phase-24)。

复现命令及验收要点见 [Gemini 优化交接](COLLABORATION.md#phase-23)。

### 独立实验 codex/rtl-limits
- [x] **L1** 公开八题 RTL 架构探索、同口径复测与等价验证。交付[五套 RTL 与报告](experiments/limits/README.md)，主流程优先版平均面积下降 14.34%，延时下降 34.16%，跨版本版 32/32 组双降 [DONE: Codex]
- [x] **L2** [双流程 Yosys STA 与八题面积优先搜索](experiments/limits/sta/README.md)。原始基线平均绝对相对误差为面积 0.55%、延时 5.30%。dense 平均降 18.65% / 9.97%，joint 平均降 17.05% / 20.04%。尚未同时达到截图两项降幅 [DONE: Codex]
- [x] **L3** [八题逐流程约束搜索](experiments/limits/sta/l3/README.md)。面积优先版合并降幅 18.56% / 16.47%，两条综合流程面积均超过 18.5% 降幅。联合版 17.75% / 20.24%，仍未同时达到截图两项数字 [DONE: Codex]
- [x] **L4** [关键路径优化与 28 种综合流程组合对照](experiments/limits/sta/l4/README.md)。l4_area 面积和延时平均降 18.56% / 20.18%，l4_compact 平均降 19.03% / 17.11%。五套各八题均通过等价验证，尚未同时达到截图的两项降幅 [DONE: Codex]
- [x] **L5** [八题统一加权搜索与复测](experiments/limits/sta/l5/README.md)。l5_best 按面积 0.5、时序 0.3 计算平均收益 17.4845 个百分点，比 L4 最高值提高 1.2249 个百分点。八题功能验证均通过 [DONE: Codex]
- [x] **L6** [八题统一加权搜索与流程敏感性分析](experiments/limits/sta/l6/README.md)。l6_best 平均收益 18.4634 个百分点，比 L5 提高 0.9788 个百分点，八题功能验证通过。28 种流程组合均高于 L5 [DONE: Codex]
- [x] **L7** [公开八题统一加权复测与八块流水加法器](experiments/limits/sta/l7/README.md)。l7_best 平均收益 18.6079 个百分点，较 L6 提高 0.1446，八题全部通过验证。28 种流程组合均超过 L6 [DONE: Codex]
- [x] **L8** [Agent 经验与实测](experiments/limits/AGENT_PLAYBOOK.md)和[八题第八轮复验](experiments/limits/sta/l8/README.md)。接入通用共享译码规则，公开移位器本地 Agent 加权收益提高 4.6809 个百分点。独立双流程实验达到 18.8395，较 L7 提高 0.2316，八题验证通过 [DONE: Codex]
- [x] **L9** [逐组经验及八题复验](experiments/limits/sta/l9/README.md)与[四条条件加减规则](experiments/limits/AGENT_PLAYBOOK.md)。八题双流程加权均值 18.9789，较 L8 提高 0.1393。公开减法器本地 Agent 的 ABC 收益由 4.6446 提至 18.1073，同次生成的候选经独立双流程复选达 22.6024 [DONE: Codex]
- [x] **L10** [第十轮逐组经验和八题验证](experiments/limits/sta/l10/README.md)。固定双流程 19.2566，较 L9 提高 0.2778。NativeStaEvaluator 复算一致，补充[余数界与复位反例](experiments/limits/sta/l10/test_bounds.py) [DONE: Codex]
- [x] **L11** [关键路径与写回联合搜索](experiments/limits/sta/l11/README.md)及[四态候选检查](experiments/limits/sta/l11/smoke11.py)。固定双流程八题均值 19.364241，较 L10 提高 0.107607，3,171 份不同候选通过短测试，八题最终文件通过独立验证 [DONE: Codex]
- [x] **L12** [移位反馈与局部进位优化](experiments/limits/sta/l12/README.md)及[逐组经验](experiments/limits/results/l12_lessons.json)。八题固定双流程均分 19.558734，较 L11 提高 0.194493。4,976 份源码完成四态短测，八题交付独立复验及 NativeStaEvaluator 复算通过 [DONE: Codex]
- [x] **L13** [输出寄存极性与除法写回](experiments/limits/sta/l13/README.md)及[逐组经验](experiments/limits/results/l13_lessons.json)。固定双流程八题均分 19.639838，较 L12 提高 0.081104。所有交付通过独立验证和外部复算 [DONE: Codex]
- [x] **L14** [高位差值选择、寄存器极性与进位复用](experiments/limits/sta/l14/README.md)及[逐组经验](experiments/limits/results/l14_lessons.json)。固定双流程八题均分 19.895872，较 L13 提高 0.256034。四题刷新，八题交付验证与外部复算通过 [DONE: Codex]
