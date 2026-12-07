# AGENTS.md - 双 Agent 协作主入口 (Master Agent Entry)

欢迎来到 **EDA 大作业 —— 大模型辅助 RTL 全自动优化 Agent 系统** 协作工作空间。

本项目采用 **双 Agent 协同开发模式**，由 **Antigravity** 与 **Codex** 共同构建全自动闭环的 RTL 优化系统。

---

## 📌 协作文档导航

请根据您的 Agent 身份与当前工作需求，查阅以下对应指引：

| 文档名称 | 适用对象 | 核心内容 |
| :--- | :--- | :--- |
| 📖 [COLLABORATION.md](file:///e:/EDAhomework/COLLABORATION.md) | **全员必须阅读** | 合作总则、分工矩阵、文件所有权、交接协议与工程标准 |
| 🤖 [AGENT_ANTIGRAVITY.md](file:///e:/EDAhomework/AGENT_ANTIGRAVITY.md) | **Antigravity 专职** | 系统架构、闭环流程编排、Yosys 工具链调用与验证、评测与报告 |
| 🧠 [AGENT_CODEX.md](file:///e:/EDAhomework/AGENT_CODEX.md) | **Codex 专职** | RTL 优化算法、Prompt 工程、Verilog 等价性重构、单元测试与分析器 |
| 📋 [TASK_BOARD.md](file:///e:/EDAhomework/TASK_BOARD.md) | **全员动态维护** | 任务看板、认领状态、阶段里程碑与进度追踪 |
| 📝 [HANDOFF_LOG.md](file:///e:/EDAhomework/HANDOFF_LOG.md) | **全员实时记录** | 跨 Agent 异步交接便签、工作日志、遇到的坑与后续建议 |

---

## ⚡ Agent 启动标准工作流 (Standard Onboarding Routine)

任何 Agent 在每次被唤醒或接收用户指令时，必须按顺序执行以下 4 步：

```mermaid
flowchart LR
    Step1["1. 读取 TASK_BOARD.md<br/>了解当前进度"] --> Step2["2. 读取 HANDOFF_LOG.md<br/>获取同伴最新交接"]
    Step2 --> Step3["3. 认领任务并标记<br/>[IN_PROGRESS: Agent]"]
    Step3 --> Step4["4. 执行任务并在<br/>HANDOFF_LOG.md 留痕"]
```

1. **查阅进度与交接**：
   - 检查 [TASK_BOARD.md](file:///e:/EDAhomework/TASK_BOARD.md) 查看当前待办与正在进行的任务。
   - 检查 [HANDOFF_LOG.md](file:///e:/EDAhomework/HANDOFF_LOG.md) 获取另一位 Agent 留下的最新执行进展、修改说明与注意事项。
2. **确认职责与认领任务**：
   - 仅在自己的职责范围与文件所有权内操作（参见 [COLLABORATION.md](file:///e:/EDAhomework/COLLABORATION.md)）。
   - 在 `TASK_BOARD.md` 将任务状态标记为 `[IN_PROGRESS: <YourAgentName>]`。
3. **保持环境整洁与最小 Token 消耗**：
   - 遵循大作业评测要求，避免无效上下文膨胀，严格控制提示词与报告解析长度。
4. **移交与写日志**：
   - 每次完成功能或需要对方接入时，更新 `TASK_BOARD.md` 为 `[DONE]` 或 `[REVIEW]`，并在 `HANDOFF_LOG.md` 写入结构化交接记录。
