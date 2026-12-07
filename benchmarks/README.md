# Benchmarks 用例说明与基准测试集

本项目依据大作业规范，测试用例划分为 **Public Cases（公开测试用例，共8个）** 与 **Hidden Cases（隐藏评测用例，共4个）**。

---

## 📋 公开测试用例清单 (Public Cases)

| 编号 | 模块名 (`top_module`) | 电路类型 | 参考行数 | 端口数 | 功能描述 | 优化重点与难点 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Case 1** | `barrel_shifter` | 组合逻辑 | 44 | 3 | 桶形移位器 | MUX 结构优化、位宽精简、算子映射 |
| **Case 2** | `fp_rounding` | 组合逻辑 | 46 | 8 | 浮点舍入 | 进位链预判、冗余位截断、减少加法器资源 |
| **Case 3** | `fixed_point_subtractor` | 组合逻辑 | 50 | 3 | 定点减法器 | 补码运算共享、消除冗余位扩展 |
| **Case 4** | `div_16bit` | 组合逻辑 | 92 | 4 | 组合除法器 | 非恢复余数除法树、面积与时序折中 |
| **Case 5** | `verified_accu` | 时序逻辑 | 76 | 6 | 4输入累加器 | CSA (Carry-Save Adder) 压缩树代替级联加法 |
| **Case 6** | `LIFObuffer` | 时序逻辑 | 51 | 7 | LIFO栈缓冲 | 栈指针逻辑精简、空满标志位预测 |
| **Case 7** | `verified_adder_64bit` | 时序逻辑 | 194 | 7 | 64位流水线加法器 | 平衡各流水级延迟、Carry-Lookahead 结构 |
| **Case 8** | `verified_radix2_div` | 时序逻辑 | 83 | 7 | 8位除法器 | 状态机编码精简、中间比较器资源复用 |

---

## 🔒 隐藏测试用例说明 (Hidden Cases)

根据大作业说明，课程方评测系统将使用 4 个隐藏用例：
- `hidden_001` (91行, 7端口)
- `hidden_002` (146行, 10端口)
- `hidden_003` (155行, 21端口)
- `hidden_004` (234行, 8端口)

**注意**：Agent 系统必须具有通用的 Verilog 优化与自适应能力，不能对 public case 进行特化硬编码（Overfitting）。

---

## 🎯 官方 Demo 参考
官方最小闭环演示代码仓库：
- 地址：[https://github.com/alex00153/opti_demo](https://github.com/alex00153/opti_demo)
- 包含基础的 API 调用、RTL 优化代码生成、等价性验证、性能与面积评估参考。
