# Agent Harness 对比学习

通过学习极客时间专栏 [《从 0 开始构建 Agent Harness》](https://time.geekbang.org/column/intro/101132501)（作者 Tony Bai），建立一套 **按设计维度划分的基准**，再用它对比学习其他 Agent（Claude Code、Codex、OpenCode、Aider……）的设计。

> **声明**：`harness/` 中的代码基于该课程的 `go-tiny-claw` 课程代码，改写为 Python，仅供个人学习交流。课程内容版权归原作者和极客时间所有，如需系统学习请订阅原课程。

## 仓库结构

```
harness/       完整的 Python Harness 实现（py-tiny-claw，对应课程最终版，覆盖全部 22 讲）
dimensions/    按设计维度整理的课程总结，以及每个维度的对比问题清单
comparisons/   按 Agent 分目录的对比笔记，文件名和 dimensions/ 对应（如 claude-code/03-tools.md）
```

## 怎么用

1. 学完一讲 → 在 [`dimensions/`](dimensions) 对应的维度文件中补充课程的做法
2. 学习其他 Agent 时 → 打开同一个维度文件，按文末的“对比问题”去读对方的代码或文档

## 学习进度

| 章节 | 讲次 | 维度 | 状态 |
|---|---|---|---|
| 第一章 认知与核心引擎 | 01 架构演进：从 Framework 到 Harness | [整体架构](dimensions/00-architecture.md) | ✅ |
| | 02 核心心脏：手写 Agent 的 Main Loop | [主循环](dimensions/01-agent-loop.md) | ✅ |
| | 03 慢思考与自省：剥离独立的 Thinking 阶段 | [主循环](dimensions/01-agent-loop.md) | ✅ |
| | 04 大脑接入：抽象 Provider 接口 | [模型适配层](dimensions/02-model-provider.md) | ✅ |
| 第二章 极简工具与物理交互 | 05 构建 Tool Registry 与分发机制 | [工具系统](dimensions/03-tools.md) | ✅ |
| | 06 大道至简：最简工具集法则与 YOLO 执行 | [工具系统](dimensions/03-tools.md) | ✅ |
| | 07 容错艺术：多级模糊匹配的 Edit 工具 | [工具系统](dimensions/03-tools.md) | ✅ |
| | 08 并发提效：单轮并行调用多个工具 | 工具系统 / 主循环 | ⏳ |
| | 09 飞书集成：接入飞书机器人事件流 | 交互渠道 | ⏳ |
| 第三章 上下文工程体系 | 10 提示词组装：AGENTS.md 与 Skills | 提示词组装 | ⏳ |
| | 11 会话管理：Session 隔离与 Working Memory | 会话与工作记忆 | ⏳ |
| | 12 突破内存：阶梯降级的 Context Compaction | 上下文压缩 | ⏳ |
| | 13 记忆沉淀：基于文件系统的持久化记忆与待办 | 持久化记忆与计划 | ⏳ |
| | 14 错误自愈：Error Recovery 提示模板注入 | 错误自愈 | ⏳ |
| 第四章 稳定性控制与多智能体 | 15 行为干预：防死循环的 System Reminders | 防死循环 | ⏳ |
| | 16 防御纵深：Middleware 高危命令拦截与人工审批 | 安全与审批 | ⏳ |
| | 17 任务委派：Subagent 隔离上下文 | 多智能体 | ⏳ |
| 第五章 可观测性与科学度量 | 18 成本与状态追踪：Token 与耗时 | 可观测性 | ⏳ |
| | 19 洞察黑盒：Tracing 复盘决策路径 | 可观测性 | ⏳ |
| | 20 科学度量：Benchmark 自动化评估 | 评估 | ⏳ |
| 第六章 端到端实战串讲 | 21 拼装完整 CLI 引擎 | 交互渠道 | ⏳ |
| | 22 AgentOps 小助手：飞书中的日志分析与故障修复审批 | 交互渠道 / 安全与审批 | ⏳ |

## 课程基准速览（随学习进度更新）

| 维度 | tiny-claw 的做法 |
|---|---|
| 架构 | Harness = 微型 OS：模型是 CPU，上下文是 RAM，本地操作是外设；分为 Provider / Registry / Context / Engine 四大模块 |
| 主循环 | 原生 Tool Calling 的 ReAct `while True`，退出条件只有“没有 tool_calls”；可选的 Thinking 阶段（去掉工具再调一次） |
| 模型适配 | 中立的内部 Message + 每种协议一个适配器（Claude / OpenAI 兼容）；同步调用，不流式、不重试 |
| 工具 | 字典式 Registry，所有错误都转成 Observation；极简原语 read / write / bash / edit；YOLO 直接执行；edit 用 4 级模糊匹配（精确 → 换行归一 → Trim → 逐行去缩进），并强制唯一 |
