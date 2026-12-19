# EDA-RTL-Optimization-Agent

全自动大模型辅助 Verilog RTL 闭环优化 Agent 系统（基于 **LangGraph** + **Yosys / ABC** + **Icarus Verilog**，融合华为 **RTLScout** `arXiv:2606.06530v3` 与 **Dr. RTL** `ICCAD'26` 核心思想）。

---

## 核心特性

1. **四阶段跨层可组合流水线**（[src/workflow/runner.py](src/workflow/runner.py)）
   - **Phase 1 — 通用源码级微架构重写**（[src/optimizer/local_rules.py](src/optimizer/local_rules.py)）：桶形移位器级序规范化、$2^k$ 计数器自然回卷、无多路器条件补码链、紧凑 MSB 指针译码、流水线操作数前置求和重定时。
   - **Phase 2 & 3 — RTLIL 字级算术微架构探索**（[src/optimizer/rtlil_arith.py](src/optimizer/rtlil_arith.py)）：交换律受控加减器融合（`addsub-mux-share`）、裕度感知混合原生/Sklansky 借位减法树（`hybrid-cmp-sub`）、级联加法与 Sklansky 并行前缀树（`sklansky-arith` / `sklansky-level-opt`）。
   - **Phase 4 — 四态污点隔离 ABC 深度综合**：静态分析并隔离显式 `'x'/'z'` 语义，仅对纯二值（2-State）核心子电路施加 `xsafe-share`、`xsafe-simple-gates`、`xsafe-deepsyn`、`xsafe-level-aig` 综合优化，100% 保护四态语义。
   - **Hybrid — 大模型探索**：先完成本地优化，再用独立轮数预算让模型继续搜索。模型根据已验证的候选和对应的指标、关键路径以及上一轮失败原因生成修改。

2. **四级 Fail-Fast 验证金字塔与精准反例修复**
   - **三路自适应形式化验证**（[src/tools/formal_checker.py](src/tools/formal_checker.py)、[yosys/equiv.ys](yosys/equiv.ys)）：纯二值组合 `&fraig -y` 扫除、精确四态 Miter SAT、时序 `clk2fflogic` 4 拍 BMC + `async2sync` $k$-归纳（自动识别 `$sdff` 复位寄存器）。
   - **SAT/VCD 精确反例 Witness 提取**：自动抽取失败输入向量与 `gold vs opt` 输出对照，并在波形失败时附带 `[inputs@t=...]` 快照（[src/tools/equiv_checker.py](src/tools/equiv_checker.py)）。
   - **毫秒级防线与局部补丁修补**：50ms `iverilog -t null` 语法探针 + 精准端口/参数差异提示 + `SEARCH/REPLACE` 局部补丁与轮内即时重试（[src/optimizer/opt_engine.py](src/optimizer/opt_engine.py)、[src/optimizer/reflector.py](src/optimizer/reflector.py)）。

---

## 目录结构

```text
├── src/
│   ├── config.py                  # 全局配置（API / 超时 / 评分权重）
│   ├── main.py                    # CLI 入口（支持 --backend local|deepseek|hybrid）
│   ├── workflow/
│   │   ├── runner.py              # LangGraph 四阶段闭环调度与 Fail-Fast 验证金字塔
│   │   └── state.py               # 课程加权 PPA 判据、ElitePool 与经验记忆
│   ├── optimizer/
│   │   ├── rtlil_arith.py         # 字级算术树重构与四态污点隔离 ABC 引擎
│   │   ├── local_rules.py         # 通用源码级重写规则与多参数配置壳
│   │   ├── opt_engine.py          # 候选生成、接口签名强校验与 SEARCH/REPLACE 补丁
│   │   ├── reflector.py           # 失败分类归因与精简反例诊断
│   │   └── llm_client.py          # OpenAI/Gemini/DeepSeek 兼容客户端与多模型降级链
│   ├── prompts/
│   │   └── expert_optimizer.py    # 关键路径感知与模式-策略提示词构建器
│   ├── tools/
│   │   ├── formal_checker.py      # 三路形式化等价检查器与 SAT Witness 解析
│   │   ├── equiv_checker.py       # Icarus Verilog 仿真与四态 VCD 对齐比对器
│   │   ├── synth_evaluator.py     # Nangate45 映射面积/逻辑深度/关键路径提取器
│   │   └── yosys_runner.py        # Yosys 执行器（含源码行号报错定位）
│   └── utils/
│       ├── verilog_helper.py      # 端口/参数解析、差异定位与 50ms 语法探针
│       └── report_writer.py       # Markdown & JSON 评测报告生成
├── yosys/                         # Yosys 综合与形式验证脚本及 Nangate45 工艺库
├── benchmarks/                    # 基准数据集与批量跑分脚本 run_benchmarks.py
├── tests/                         # 26 项单元与集成回归测试
└── docs/                          # 期末大作业设计方案报告
```

---

## 快速开始

```powershell
# 1. 配置环境变量（可选，local 模式无需 API Key）
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 2. 运行单元与集成回归测试
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 3. 运行单个用例（local / deepseek / hybrid）
.\.venv\Scripts\python.exe -m src.main --public 3 --backend local --out output/demo
.\.venv\Scripts\python.exe -m src.main --public 3 --backend hybrid --out output/demo_hybrid

# 4. 运行 Public Cases 1~8 全量基准评测
.\.venv\Scripts\python.exe benchmarks/run_benchmarks.py --backend local --out output/rtlscout_final
```

### 接入 DeepSeek 与跨电路经验

在项目的 `.env` 里配置课程提供的 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、
`DEEPSEEK_MODEL`。环境变量优先于 `.env`。切换服务商时，请同步更新这三项并清空旧服务商的
`DEEPSEEK_FALLBACK_MODELS` 和 `DEEPSEEK_REASONING_EFFORT`。
使用 DeepSeek 官方接口时，可配置 `DEEPSEEK_BASE_URL=https://api.deepseek.com` 和
`DEEPSEEK_MODEL=deepseek-flash`。[DeepSeek API 文档](https://api-docs.deepseek.com/)

```powershell
.\.venv\Scripts\python.exe -m src.main --public 1 --backend hybrid --model-rounds 1 --token-limit 8000 --experience output/rtl_skills.sqlite3 --out output/deepseek_trial
```

`--rounds` 控制本地候选的数量，`--model-rounds` 控制混合模式额外的模型轮数。一轮内可以进行有限次修复。
`--backend deepseek` 用 `--rounds` 控制整段搜索。混合模式在服务不可用或没有更好的模型方案时会保留
已经通过验证的最佳结果。报告记录 `model_status`、`api_attempts`、Token 和每轮的验证结果。

启用 `--experience` 后，模型可在候选中附带一条优化经验。候选经过等价验证、被接纳且相对自己的起点有
面积或深度收益，同时另一项指标没有退化时，Agent 将经验写入指定的 SQLite 文件。对其他设计运行时，
Agent 根据组合或时序类型和运算符匹配检索至多两条经验。经验作为提示，每次生成的 RTL 都走原有验证流程。
报告的 `experience_used` 和 `experience_recorded` 分别记录检索与入库的经验编号。

---

## 公开测试集评测摘要（Public Cases 1~8, `local`）

在 Nangate45 标准工艺库与严格形式化+四态仿真双重验证下，实现 **8/8（100%）全部正收益**，总面积下降 **10.75%**（均值 `-6.17%`），总逻辑深度下降 **7.79%**（均值 `-8.04%`），全量总耗时 **202.96s**。
