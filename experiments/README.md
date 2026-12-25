# MCP 配方选择对照实验

在分支 `codex/mcp-rtl-search` 运行。基准提交 `1c85965` 保存了分支创建时主工作区已有的 Phase 25 代码与文档。主流水线保持原样。实验只覆盖仓库内 8 个公开电路和默认参数。

## 实验设计

四组统一通过 MCP stdio 完成工具发现和调用。每例两批，每批两个操作，重复和失败也消耗一次机会。模型输出由客户端解析后调用 MCP，模型没有 shell 权限。客户端只发送电路统计、结构标签、配方、指标和精简状态。模型不接收 RTL 和测试平台源码。

| 策略 | 前两步 | 后两步 |
|---|---|---|
| fixed | 首个匹配源码重写，缺省用 Sklansky，再做 simple-gates | 对同一候选尝试 gates-bal 和 aig-rw-rf-bal |
| ai | 模型选择两对父候选与配方 | 根据指标、候选状态再选两对 |
| guided | 首个匹配重写或 Sklansky，比较减法链优先做 gates-bal | 模型根据实测指标选择本地列出的一个双操作组合 |
| prior | 多路器专用分支，其他结构同 guided | 按加法器、减法器、寄存器与选择器数量选配方组合 |

fixed 是本次实验的短流程对照。prior 参考了 Phase 25 公开集轨迹，含针对纯多路器的特殊处理。guided 与 prior 是观察初次结果后追加的探索组。各组都未按用例编号选择配方。既有公开集知识会影响挑选，不能据此推断隐藏集收益。

服务端的 inspect_design 给出结构和基线，try_recipe 生成候选并测量，verify_candidate 对原稿做仿真和形式验证。允许临时退化的候选继续探索。最终只考虑接口一致、面积严格下降且 ABC 延时不增加的候选，依照 0.5 × 面积比 + 0.3 × 延时比升序逐一验证。没有通过者原样回退，计入总面积与总延时。评估使用项目 Nangate45 映射面积和 ABC stime，门级深度仅供诊断。指标缺失或非正值时本实验拒绝测量结果。完整时序约束仍需与助教脚本核对。

## 复现

从该工作树根目录运行，准备 Python 3.12、Yosys/ABC 和 Icarus Verilog。实测复用项目虚拟环境并从临时目录加载 MCP Python SDK 1.30.0。新环境可按下面命令准备。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r experiments/requirements.txt
python -m unittest experiments.test_mcp -v
python -m experiments.mcp_search --policy fixed --cases 1 2 3 4 5 6 7 8 --out output/repro
python -m experiments.mcp_search --policy prior --cases 1 2 3 4 5 6 7 8 --out output/repro
```

下面两组使用项目配置的外部模型并消耗 Token。本次使用 deepseek-flash、reasoning_effort=none，每例预算 3500 Token。通过环境变量或本地 .env 提供 DEEPSEEK_API_KEY、DEEPSEEK_BASE_URL 和 DEEPSEEK_MODEL。

```bash
python -m experiments.mcp_search --policy ai --cases 1 2 3 4 5 6 7 8 --out output/repro
python -m experiments.mcp_search --policy guided --cases 1 2 3 4 5 6 7 8 --out output/repro
python -m experiments.audit_mcp output/repro/{fixed,ai,guided,prior} --csv output/repro/comparison.csv
```

每组每例的输出目录必须为新目录，内含 result.json、optimized.v 和 run 目录下的工具日志。审计脚本核对基线、候选指标、仿真和证明记录，以及实际输出文件与入选候选的一致性。请使用正常 Python 模式以启用断言。CSV 的 trace 记录实际父候选、配方及结果 ID，gold 代表原始 RTL，failed 表示该操作没有生成指标。

单独启动服务器可运行 `python -m experiments.rtl_server --case 4 --out output/manual4`，连接支持 stdio 的 MCP 客户端。一次会话只处理一个用例。

## 2026-12-25 实测结果

基线合计 4645.424 µm²、7238.24 ps。所有回退例按原始指标计入。每组各运行一次，部分任务重叠，时间为逐例墙钟时间之和，包含工具启动、模型请求和验证。模型及限时综合可能波动。详见 [32 条逐例记录与输出摘要](comparison.csv)。

| 策略 | 合格例 | 总面积变化 | 总延时变化 | 时间 | Token | 无指标操作 |
|---|---:|---:|---:|---:|---:|---:|
| fixed | 7/8 | −9.62% | −5.02% | 144.84 s | 0 | 0/32 |
| ai | 5/8 | −8.29% | −3.05% | 90.26 s | 6757 | 12/32 |
| guided | 7/8 | −9.68% | −5.20% | 205.28 s | 2819 | 0/32 |
| prior | 8/8 | −9.63% | −7.37% | 120.93 s | 0 | 0/32 |

- ai 回退 case1、3、4。8 次重复、2 次源码重写父节点错误、2 次比较减法链不匹配，减少了实际综合次数。guided 和 fixed 均回退 case1。全部四组使用同一套 MCP 工具，结果只比较选配方策略，无法估计协议本身的加速或减速。
- guided 在 case5 选中 Kogge-Stone + simple-bal，面积/延时从前两步的 152.418/393.93 降至 149.758/380.92。其他七例最终都没有选中模型追加的候选。case7 的 c4 仿真通过，但 SAT 在第 5 拍找到反例，最终使用已证明的 c2。
- prior 的合计为 4198.278 µm²、6704.97 ps。Phase 25 历史全搜索为 4200.140 µm²、6515.44 ps、556.63 秒。短流程节省搜索时间，但总延时增加 189.53 ps，主要来自 case2。不同预算、不同运行时段，仅作参考。建议用 prior 启动，检测到面积或延时收益不足时扩大搜索，在独立域外电路上复核。
- 24 次正式请求消耗 9576 Token。另一次预跑输出截断，消耗 603 Token，未产生候选。含预跑共 10179 Token。原始运行目录为 output/mcp26/fixed、output/mcp26_v2/{ai,guided,prior}，预跑位于 output/mcp26/ai/case2。这些目录遵循项目约定不入 Git。
- 逐项审计了 32 个终稿的来源，27 个入选候选均有 Icarus 和形式证明，5 个回退与原稿逐字节相同。四组 case2、3、7 分别覆盖 DAT_WIDTH=16、N=24、DATA_WIDTH=32 的编译检查共 12 项通过，参数覆盖未另做形式证明。
