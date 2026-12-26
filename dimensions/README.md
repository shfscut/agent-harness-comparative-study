# 设计维度索引

每个维度一个文件，结构都一样：

1. **一句话结论**：课程在这个维度上的核心做法
2. **课程的做法**：关键代码和设计要点
3. **取舍和局限**：从代码里看出来的权衡和限制
4. **学习其他 Agent 时的对比问题**：一份问题清单，用来带着问题去读其他 agent

> 本目录只放 **课程总结**（作为基准）。学习其他 agent 时，按这些维度和问题去对比。

| # | 维度 | 课程讲次 | 状态 |
|---|---|---|---|
| 0 | [整体架构](00-architecture.md) | 01 | ✅ |
| 1 | [Agent 主循环](01-agent-loop.md) | 02, 03 | ✅ |
| 2 | [模型适配层](02-model-provider.md) | 04 | ✅ |
| 3 | [工具系统](03-tools.md) | 05, 06, 07, 08 | ✅ |
| 4 | [交互渠道与 Reporter](04-channels.md) | 09（21, 22 待补充） | 🟡 |
| 5 | [提示词组装（AGENTS.md / Skills）](05-prompt-composer.md) | 10 | ✅ |
| 6 | [会话与工作记忆](06-session-memory.md) | 11 | ✅ |
| 7 | [上下文压缩](07-context-compaction.md) | 12 | ✅ |
| 8 | [持久化记忆与计划（PLAN.md / TODO.md）](08-persistent-memory-plan.md) | 13 | ✅ |
| 9 | [错误自愈](09-error-recovery.md) | 14 | ✅ |
| 10 | [防死循环（System Reminders）](10-system-reminders.md) | 15 | ✅ |
| 11 | [安全与人工审批（Middleware / HITL）](11-security-approval.md) | 16（22 有调整） | ✅ |
| 12 | [多智能体（Subagent）](12-multi-agent.md) | 17 | ✅ |
| 13 | 可观测性（成本、Tracing） | 18, 19 | ⏳ |
| 14 | 评估（Benchmark） | 20 | ⏳ |

✅ 已完成　🟡 部分完成　⏳ 待学习
