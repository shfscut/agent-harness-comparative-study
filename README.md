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
| | 08 并发提效：单轮并行调用多个工具 | [工具系统](dimensions/03-tools.md) | ✅ |
| | 09 飞书集成：接入飞书机器人事件流 | [交互渠道](dimensions/04-channels.md) | ✅ |
| 第三章 上下文工程体系 | 10 提示词组装：AGENTS.md 与 Skills | [提示词组装](dimensions/05-prompt-composer.md) | ✅ |
| | 11 会话管理：Session 隔离与 Working Memory | [会话与工作记忆](dimensions/06-session-memory.md) | ✅ |
| | 12 突破内存：阶梯降级的 Context Compaction | [上下文压缩](dimensions/07-context-compaction.md) | ✅ |
| | 13 记忆沉淀：基于文件系统的持久化记忆与待办 | [持久化记忆与计划](dimensions/08-persistent-memory-plan.md) | ✅ |
| | 14 错误自愈：Error Recovery 提示模板注入 | [错误自愈](dimensions/09-error-recovery.md) | ✅ |
| 第四章 稳定性控制与多智能体 | 15 行为干预：防死循环的 System Reminders | [防死循环](dimensions/10-system-reminders.md) | ✅ |
| | 16 防御纵深：Middleware 高危命令拦截与人工审批 | [安全与审批](dimensions/11-security-approval.md) | ✅ |
| | 17 任务委派：Subagent 隔离上下文 | [多智能体](dimensions/12-multi-agent.md) | ✅ |
| 第五章 可观测性与科学度量 | 18 成本与状态追踪：Token 与耗时 | [可观测性](dimensions/13-observability.md) | ✅ |
| | 19 洞察黑盒：Tracing 复盘决策路径 | [可观测性](dimensions/13-observability.md) | ✅ |
| | 20 科学度量：Benchmark 自动化评估 | [评估](dimensions/14-evaluation.md) | ✅ |
| 第六章 端到端实战串讲 | 21 拼装完整 CLI 引擎 | [装配与端到端运行](dimensions/15-assembly.md) | ✅ |
| | 22 AgentOps 小助手：飞书中的日志分析与故障修复审批 | [服务端运行](dimensions/16-agentops.md) | ✅ |

## 课程基准速览（随学习进度更新）

| 维度 | tiny-claw 的做法 |
|---|---|
| 架构 | Harness = 微型 OS：模型是 CPU，上下文是 RAM，本地操作是外设；分为 Provider / Registry / Context / Engine 四大模块 |
| 主循环 | 原生 Tool Calling 的 ReAct `while True`，退出条件只有“没有 tool_calls”；可选的 Thinking 阶段（去掉工具再调一次） |
| 模型适配 | 中立的内部 Message + 每种协议一个适配器（Claude / OpenAI 兼容）；同步调用，不流式、不重试 |
| 工具 | 字典式 Registry，所有错误都转成 Observation；极简原语 read / write / bash / edit；YOLO 直接执行；edit 用 4 级模糊匹配（精确 → 换行归一 → Trim → 逐行去缩进），并强制唯一；同一轮的多个工具 Fork-Join 并发执行，按原顺序回填（独立性假设，不区分读写，无并发上限） |
| 交互渠道 | 引擎只调 `Reporter` 接口的 4 个回调（思考 / 工具调用 / 工具结果 / 文字回复），终端和飞书是不同实现；飞书每条消息开一个线程，按 chat_id 取回会话，用新建的引擎接着跑 |
| 提示词组装 | `PromptComposer` 每次 `run` 拼出 system prompt：代码里的核心身份和纪律 + 工作区 `AGENTS.md` + `.claw/skills/**/SKILL.md` 全部技能（全量注入，由模型按 description 自行判断何时适用） |
| 会话与工作记忆 | 引擎无状态，历史存在 `Session`，全局 `SessionManager` 按 ID 管理（飞书用 chat_id），只在内存中；每轮只取最近 N 条（按条数截窗），并剔除窗口开头的孤儿工具结果 |
| 上下文压缩 | 请求前按字符数估算，超阈值就用规则压缩：最近 6 条不动，更早的长工具输出和模型文字超过 1000 字符时掐头去尾（首尾各 500），写回 Session；不调模型 |
| 持久化记忆与计划 | 状态外部化：可选的 Plan Mode 只注入一段提示词（引擎不加代码），模型自己建 `PLAN.md` / `TODO.md`，每完成一步用 edit 打勾；文件已存在就续跑不覆盖。Harness 不校验、不提醒，没有跨任务的长期记忆 |
| 错误自愈 | 工具 `is_error` 时按“工具名 + 报错关键字”匹配规则，在报错后追加 `[系统救援指南]`；不调模型、不自动重试（bash 非零退出不算 error，规则实际不触发） |
| 防死循环 | 利用近因偏差，在决策前把提醒放到上下文末尾：`md5(工具名:参数)` 指纹，同一调用失败 3 次就追加一条 user 消息；只看每轮第一个调用，只提醒不刹车，没有最大轮次上限 |
| 安全与审批 | Registry 上的 Middleware 链，拒绝即返回 is_error 的拦截理由；本地 CLI 直接执行，飞书入口对写文件、改文件和命中正则黑名单的 bash 挂起线程，等人回复 `approve/reject <id>`（无超时、无审批人鉴权、无沙箱） |
| 多智能体 | Subagent 就是一个普通工具 `spawn_subagent`：在全新上下文里跑受限子循环（只读注册表 read_file + bash、最多 10 轮、不走 Thinking），主 Agent 阻塞等待，只拿回文字总结；同一轮多个委派会被线程池并行执行，但没有异步、取消和汇报长度限制 |
| 可观测性 | `CostTracker` 装饰 Provider：每次调用记录耗时、Token 和费用，累加到 Session，引擎无感知，子智能体自动并入；只记录不限额。Tracing 用 `contextvars` 把任务 → 轮次 → 模型 / 工具记成 Span 树，结束时存成 JSON；不含提示词、回复和 Token |
| 评估 | 每道题 = 准备脚本 + 任务指令 + 校验脚本；在新目录里用真实引擎跑，校验脚本退出码为 0 才算通过，汇总成功率和成本；每题只跑一次，不看过程 |
| 装配 | 引擎只管循环，模型、工具、审批、输出都由入口传入；CLI、Benchmark、飞书三个入口共用同一个引擎。CLI 默认开 Plan 模式、无审批；会话只在内存里，跨进程续跑只能靠 `PLAN.md` / `TODO.md` |
| 服务端运行 | 飞书机器人常驻服务器：模型和工具共用，Session 按群隔离，引擎和 Reporter 每条消息新建；用 `contextvars` 把审批请求送回发起的群。查看类操作直接执行，改动类操作等人批准；运维知识写在 `AGENTS.md` 和 Skill 里 |
