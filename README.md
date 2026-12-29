# EDA-RTL-Optimization-Agent

全自动大模型辅助 Verilog / SystemVerilog RTL 闭环优化系统（基于 **LangGraph** + **Yosys / ABC** + **Mockturtle / egglog** + **Icarus Verilog**，融合华为 **RTLScout** `arXiv:2606.06530v3`、**Dr. RTL** `ICCAD'26` 与 **ASPEN** `MLCAD'25` 思想）。

> **汇报与文档入口**：[逐页汇报大纲与讲稿](docs/PRESENTATION.md) · [大作业设计报告（完整技术与实验）](docs/大作业设计报告.md) · [任务看板](TASK_BOARD.md) · [交接日志](HANDOFF_LOG.md)

---

## 核心特性

1. **跨层可组合优化流水线**（[src/workflow/runner.py](src/workflow/runner.py)）
   - **Phase 1 — 通用源码级微架构重写**：[local_rules.py](src/optimizer/local_rules.py)、[fsm_min.py](src/optimizer/fsm_min.py)、[structural_rules.py](src/optimizer/structural_rules.py)（移位级序重组、$2^k$ 计数器自然回卷、条件补码链、紧凑 MSB 指针、两拍输入寄存器重定时、FSM 等价状态合并与重编码、分时存储折叠与写入预计算、跨分支部分和共享，以及经 Yosys SAT 验证的 ASPEN 规则）。
   - **Phase 2 & 3 — RTLIL 字级算术与等式饱和**：[rtlil_arith.py](src/optimizer/rtlil_arith.py)、[mux_sharing.py](src/optimizer/mux_sharing.py)、[mcm_opt.py](src/optimizer/mcm_opt.py)、[egglog_eqsat.py](src/optimizer/egglog_eqsat.py) 及并行前缀/算术模块（交换律加减/宽 MUX 算子共享、奇数核 MCM DAG 共享、Sklansky/Brent-Kung/Kogge-Stone 前缀树、混合借位减法树、原生乘法识别与 `egglog` 等式饱和）。
   - **Phase 4 & Beam Search — 四态污点隔离门级精炼**：[beam_search.py](src/optimizer/beam_search.py) + [mockturtle_opt.py](src/optimizer/mockturtle_opt.py)，仅对静态隔离出的纯二值（2-State）核心施加 `xsafe-*` ABC 与可选 `Mockturtle` 配方组合，严守显式 `'x'/'z'` 语义。
   - **LLM 协同后端**：支持 `local`（0 API）、`deepseek`、`hybrid`（先本地再模型 + `strategy_planner.py` JSON 规划 + `post_polish`）和 `agent`（[tool_agent.py](src/optimizer/tool_agent.py) + [playbook.py](src/optimizer/playbook.py) + [experience.py](src/optimizer/experience.py) Dr. RTL 跨电路长期经验库）。

2. **四级 Fail-Fast 验证金字塔与跨流程稳健选稿**
   - **多层等价验证**（[formal_checker.py](src/tools/formal_checker.py)、[equiv_checker.py](src/tools/equiv_checker.py)）：静态签名与 50ms `iverilog -t null` 探针 → 双随机种子四态 VCD 对齐比对 → 三路自适应形式证明（纯二值 `&fraig -y`、四态精确 Miter、保守 Dead-X 可达性监控器加速、$2^N$ 位并行 IEEE 1364 四态穷举、`clk2fflogic` + `async2sync` $k$-归纳），并在已有已证明严格种子时对反复不收敛的门级归纳提前停止。
   - **双轨严格选稿与跨流程 Top-3 复测**：探索期保留最佳加权稿 `weighted_best`，交付期独立维护严格达标稿 `strict_best`（等价、面积严格下降且延时不增加）；配置 `STA_YOSYS` 后自动对前 3 个已证明严格候选（固定保留 1 席给前序未展平 RTL）复测 [NativeStaEvaluator](src/tools/sta_evaluator.py)（Yosys 0.72+113 双流程均值），优先交付双流程共同达标终稿。
   - **参数化兼容性**：`_emit_inline_generate_netlist` 在默认参数保持单模块 `mods=1` 综合，非默认 `-P` 参数回退通用分支并通过 `chparam` 形式等价检查。

---

## 实验结果总览（按口径严格区分）

> 严格通过 = 默认参数形式等价、面积严格下降、延时不增加。ABC 口径为 `Yosys 0.33 + Nangate45 + ABC stime -p`（含 FF 面积、无 SDC）；原生 STA 口径为 `Yosys 0.72+113 + cell33` 的 `synth` / `generic` 双流程算术均值。加权收益 = `0.5 × ΔArea% + 0.3 × ΔDelay%`（不含耗时与 Token）。

### 1. 公开 8 题基准（Base: 4645.424 µm² / 7238.24 ps / depth 179）

| 方案 | 评估口径 | API / Token | 严格通过 | 面积变化（均值） | 延时变化（均值） | 加权收益 | 原生 STA 复测 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Phase 25 本地引擎 | ABC `stime` | 0 | 8/8 | -9.59% (-5.41%) | -9.99% (-14.72%) | — | — |
| **G2 本地 Beam** | ABC `stime` | 0 | **8/8** | **-11.60%** (-10.47%) | **-18.30%** (-24.46%) | **12.57 pp** | 6/8 (8.63 pp) |
| **G2 Tool Agent** | ABC `stime` | `deepseek-flash` / 432,624 | **8/8** | **-20.40%** (-17.90%) | **-22.98%** (-32.73%) | **18.77 pp** | **7/8 (14.39 pp)** |
| `codex/rtl-limits` (`l14_best`, 离线独立) | 原生 STA 双流程 | 0 dsapi | 7/8 (`case2` +1.79%) | 均值 **-17.40%** | 均值 **-37.31%** | **19.90 pp** | 28 配对 18.28~20.18 pp |

> 注：早期 Phase 23 使用整数深度（LTP）口径，切换到真实延时 `ABC stime -p` 后 `local`/`hybrid` 延时反而退化 `+5.55%` / `+10.28%`。G2 Tool Agent 中 `case6`/`case8` 使用项目专用归纳验证 + 仿真复核通过。

### 2. 外部 31 题开发集泛化演进（0 API 本地搜索）

| 版本 | ABC 严格通过 | 原生 STA 严格通过 | **双流程均通过** | ABC / `synth` / `generic` 三过 | ABC 均值 A / D（中位 A） | 原生 STA 均值 A / D（中位 A） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| G1 (`results_verified_31`) | 18/31 | 11/31 | 8/31 | — | 6.27% / 16.98% (0.38%) | 2.97% / 4.10% |
| G2 (`v-g2-20261229`) | 24/31 | 12/31 | 11/31 | 8/31 | 11.54% / 17.83% (3.09%) | 9.97% / 3.83% (1.63%) |
| **G3.1（当前 `main`）** | **26/31** | **20/31** | **19/31** | **15/31** | **18.71% / 21.38% (9.26%)** | **15.54% / 8.04% (5.60%)** |

> 31 题已用于定位瓶颈与沉淀规则，属**开发集**（剔除 Icarus 编译缺陷题 `10_add3` 后分母为 30：ABC `25/30`、STA `20/30`、双过 `19/30`）。

### 3. 家族隔离冻结盲测 `blind_test_28`（G3.1，0 API，零泄露）

- **数据集**：28 题（9 组合 / 19 时序，16 参数化，7 `signed`，7 多模块），来源 `logikbench` (16)、`dr_rtl` (5)、`icrtl` (6)、`realbench_aes` (1)，严格按电路家族隔离；**测试前未修改任何优化器代码**（360s/题限时）。
- **汇总**：`ACCEPT=5`、`REJECT=1`、`FALLBACK=15`、`TIMEOUT(360s)=7`、**`ERROR=0`**。
  - ABC / 原生 STA / **双流程共同通过**：**`5/28` / `5/28` / `5/28`**（ABC 胜出稿 **100% 同步通过原生 STA**，`3/28` 三流程全过）。
  - **分层表现**：组合逻辑 **`4/9 (44.4%)`**（`clz` `-50.00%/-69.85%`、`argmax` `-40.02%/-6.59%`、`clamp` `-6.39%/-23.67%`、`aes_sbox` `-2.48%/-12.68%`）；时序逻辑 **`1/19 (5.3%)`**（3 模块 `codec8b10b` `-6.88%/-52.44%`）。
  - **安全性**：6 份改写终稿（含 `08_arbiter`）独立 `FormalChecker` 全部 `pass`，15 份回退与原稿逐字节一致（`identity`），**0 坏证明**。
  - 全 28 题均值（超时按 0% 计）：ABC `3.78% / 6.21%`（`3.75 pp`），原生 STA `3.16% / 4.56%`（`2.95 pp`），中位数 `0.0% / 0.0%`。

### 4. 专项消融与对照

- **Dr. RTL 经验库 A/B/C 消融**（6 域外家族，`93,943` tokens）：通过轮次 **`44.4% (8/18)` → `55.6% (10/18)` → `66.7% (12/18)`**，耗时 **`-34.5%`**。
- **精简版 ASPEN 规则验证与 LLM 自动发现**：种子 12 条（2 正收益、8 等价无收益、2 陷阱 SAT 拦截）；LLM 2 轮发现 `mul15` (`-58.80%`)、`mul7` (`-38.59%/-45.45%`)、`mul9` (`-21.93%`)、`mul10` (`-21.93%`)、`mul5` (`-21.53%`) 并拦截 3 条错误提案。
- **Tool Agent 外部专项**：5 道外部题（`209,129` tok，无经验库）ABC **`2/5 → 4/5`**、STA **`0/5 → 2/5`**；Phase 44 自建 4 题（`330,994` tok，带经验库）ABC `4/4`（`17.97%/19.92%` vs 本地 `7.22%/10.87%`）。
- **MCP 配方对照**（归档分支 `codex/mcp-rtl-search`）：`fixed` 7/8、`ai` 5/8、`guided` 7/8、`prior` **8/8**（`-9.63%/-7.37%`, `120.93s`, 0 tok）。

---

## 目录结构

```text
├── src/
│   ├── config.py                  # 全局配置（API / 超时 / 评分权重 / 开关）
│   ├── main.py                    # CLI 入口（local | deepseek | hybrid | agent）
│   ├── workflow/
│   │   ├── runner.py              # LangGraph 闭环调度、Beam 衔接与跨流程复测
│   │   └── state.py               # PPA 目标函数、strict/weighted 判据与 ElitePool
│   ├── optimizer/
│   │   ├── beam_search.py         # 并行多架构 Pareto Beam Search + Top-3 跨流程选稿
│   │   ├── structural_rules.py    # 跨分支部分和共享与分时存储折叠/预计算 (G3.1)
│   │   ├── fsm_min.py             # Mealy/Moore Hopcroft 状态合并与重编码
│   │   ├── mcm_opt.py             # 多常数乘法移位加减 DAG 共享
│   │   ├── mux_sharing.py         # 宽 MUX 加减/乘法算子共享
│   │   ├── rtlil_arith.py         # 前缀树、借位减法树与四态污点隔离 ABC 引擎
│   │   ├── mockturtle_opt.py      # 可选 EPFL mockturtle (aigverse) 算子封装
│   │   ├── egglog_eqsat.py        # egglog 等式饱和算术优化
│   │   ├── local_rules.py         # 源码级结构重写、ASPEN 规则接入与输入寄存器重定时
│   │   ├── playbook.py            # 结构诊断与优化策略路由卡片库
│   │   ├── tool_agent.py          # 工具调用型大模型 Agent 闭环
│   │   ├── experience.py / experience_seed.py   # Dr. RTL 跨电路 SQLite 经验库
│   │   ├── rule_dsl.py / rule_verifier.py / rule_engine.py / rule_discoverer.py  # 精简版 ASPEN
│   │   ├── structure_analyzer.py / strategy_executor.py / strategy_planner.py    # 结构引导规划
│   │   ├── opt_engine.py / reflector.py / llm_client.py                          # 生成、反例反思与 API 客户端
│   │   └── accum_opt.py / carry_borrow.py / comb_div_opt.py / pipe_adder.py / radix_div_opt.py / round_opt.py / shift_decode.py / stack_opt.py
│   ├── prompts/expert_optimizer.py
│   ├── tools/                     # formal_checker, equiv_checker, synth_evaluator, sta_evaluator, yosys_runner
│   └── utils/                     # verilog_helper, report_writer
├── yosys/                         # synth.ys, equiv.ys, NangateOpenCellLibrary_typical.lib
├── benchmarks/                    # 公开测试集与批量评测脚本
├── tests/                         # 104 项单元/集成测试 + G3 专项回归
└── docs/
    ├── PRESENTATION.md            # 10 页汇报大纲与逐页讲稿
    ├── 大作业设计报告.md          # 完整设计与实验报告
    └── papers/                    # 参考论文资料
```

---

## 快速开始

```bash
# 1. 运行全量测试（104 项通过 + 9 项 G3 专项）
.venv/bin/python -m unittest discover -s tests/unit -v

# 2. 单题运行（推荐 local + --beam，0 API）
.venv/bin/python -m src.main --public 3 --backend local --beam --out output/demo

# 3. 启用双流程跨流程 Top-3 复测（需 OSS CAD Suite Yosys 0.72+113）
STA_YOSYS=/path/to/oss-cad-suite/bin/yosys \
  .venv/bin/python -m src.main --public 3 --backend local --beam --out output/demo_dual

# 4. 接入 LLM（.env 配置 DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL）
.venv/bin/python -m src.main --public 3 --backend agent --evaluator abc --select-mode strict --out output/demo_agent
.venv/bin/python -m src.main --public 3 --backend hybrid --model-rounds 2 --experience output/rtl_skills.sqlite3 --out output/demo_hybrid

# 5. 公开集 1~8 批量评测
.venv/bin/python benchmarks/run_benchmarks.py --backend local --out output/public_local
```

> 切换 API 服务商时请在 `.env` 中同步更新 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL` 并清空旧服务商的 `DEEPSEEK_FALLBACK_MODELS`；DeepSeek 官方接口推荐 `DEEPSEEK_BASE_URL=https://api.deepseek.com`、`DEEPSEEK_MODEL=deepseek-flash`、`DEEPSEEK_REASONING_EFFORT=none`。

---

## 分支与版本标签导航

| 分支 / Tag | 说明 |
| :--- | :--- |
| `main`（`v-g3.1-20261229`, `v-report-20261229`） | 最新主交付系统（含 G3.1 跨流程选稿、结构 Pass、最新文档与汇报材料） |
| `tuned/public-sopt`（`v-g2-20261229`） | G2/G3 开发迭代线 |
| `codex/rtl-limits`（`archive/codex-rtl-limits-l14`） | 公开 8 题 `l14_best`（原生 STA 双流程 `19.90 pp`）离线极限探索归档 |
| `codex/mcp-rtl-search`（`archive/codex-mcp-rtl-search`） | MCP stdio 四策略配方选择对照实验归档 |
