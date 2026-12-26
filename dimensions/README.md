# 设计维度索引

每个维度一个文件，只讲核心：一句话结论 → 为什么需要 → 怎么实现 → 主要局限 → 对比问题。

写作规则见 [`CLAUDE.md`](../CLAUDE.md)，样板是 [维度 15](15-assembly.md)。

> 本目录只放 **课程总结**（作为基准）。学习其他 agent 时，按这些维度和问题去对比。

| # | 维度 | 课程讲次 | 状态 |
|---|---|---|---|
| 0 | [整体架构](00-architecture.md) | 01 | ✅ |
| 1 | [Agent 主循环](01-agent-loop.md) | 02, 03 | ✅ |
| 2 | [模型适配层](02-model-provider.md) | 04 | ✅ |
| 3 | [工具系统](03-tools.md) | 05, 06, 07, 08 | ✅ |
| 4 | [交互渠道与 Reporter](04-channels.md) | 09 | ✅ |
| 5 | [提示词组装（AGENTS.md / Skills）](05-prompt-composer.md) | 10 | ✅ |
| 6 | [会话与工作记忆](06-session-memory.md) | 11 | ✅ |
| 7 | [上下文压缩](07-context-compaction.md) | 12 | ✅ |
| 8 | [持久化记忆与计划（PLAN.md / TODO.md）](08-persistent-memory-plan.md) | 13 | ✅ |
| 9 | [错误自愈](09-error-recovery.md) | 14 | ✅ |
| 10 | [防死循环（System Reminders）](10-system-reminders.md) | 15 | ✅ |
| 11 | [安全与人工审批（Middleware / HITL）](11-security-approval.md) | 16（22 有调整） | ✅ |
| 12 | [多智能体（Subagent）](12-multi-agent.md) | 17 | ✅ |
| 13 | [可观测性（成本、Tracing）](13-observability.md) | 18, 19 | ✅ |
| 14 | [评估（Benchmark）](14-evaluation.md) | 20 | ✅ |
| 15 | [装配与端到端运行](15-assembly.md) | 21 | ✅ |
| 16 | [服务端运行（AgentOps）](16-agentops.md) | 22 | ✅ |

✅ 已完成　🟡 部分完成　⏳ 待学习
