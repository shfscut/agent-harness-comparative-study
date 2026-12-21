# py-tiny-claw：完整的 Python Harness 实现

这是课程最终版（第 22 讲）`go-tiny-claw` 的 Python 实现，包含全部 22 讲的能力。

> 代码基于极客时间《从 0 开始构建 Agent Harness》（Tony Bai）的课程代码改写而来，仅供学习交流。

## 模块地图（按讲次）

| 模块 | 作用 | 引入讲次 |
|---|---|---|
| `schema.py` | 统一的 Message / ToolCall / ToolResult / Usage 数据结构 | 02 |
| `engine/loop.py` | ReAct 主循环：Thinking 阶段 + Action 阶段、工具并发、Subagent 子循环 | 02 / 03 / 08 / 17 |
| `provider/` | `LLMProvider` 接口，以及 Claude 和 OpenAI 兼容两种协议的适配器 | 04 |
| `tools/__init__.py` | `BaseTool` + `Registry`（分发、错误兜底、Middleware 链） | 05 / 16 |
| `tools/read_file.py` `write_file.py` `bash.py` | 原语工具 | 05 / 06 |
| `tools/edit_file.py` | 多级模糊匹配的 Edit 工具 | 07 |
| `engine/reporter.py` `feishu/bot.py` | Reporter 接口与飞书机器人 | 09 |
| `context/composer.py` `skill.py` | System Prompt 动态组装（AGENTS.md + Skills），以及 Plan Mode 提示词 | 10 / 13 |
| `context/session.py` | Session 隔离与工作记忆 | 11 |
| `context/compactor.py` | 阶梯降级的上下文压缩 | 12 |
| `context/recovery.py` | 报错时注入恢复提示 | 14 |
| `engine/reminder.py` | 防死循环的 System Reminders | 15 |
| `feishu/approval.py` | 高危命令拦截与人工审批 | 16 |
| `tools/subagent.py` | 只读子智能体 | 17 |
| `observability/tracker.py` | Token、耗时和成本追踪（装饰器包裹 Provider） | 18 |
| `observability/trace.py` | Span 树链路追踪 | 19 |
| `eval/benchmark.py` `bench.py` | 自动化 Benchmark | 20 |
| `main.py` | CLI 入口 | 21 |
| `agentops.py` `workspace/` | AgentOps 飞书运维机器人 | 22 |

## 运行

```bash
cd harness
cp .env.example .env   # 填入 ZHIPU_API_KEY

# CLI
uv run --env-file .env tiny-claw -prompt "帮我看看这个目录是做什么的" -dir /path/to/project

# Benchmark
uv run --env-file .env tiny-claw-bench

# AgentOps 飞书机器人（需要 FEISHU_APP_ID / FEISHU_APP_SECRET），监听 :48080/webhook/event
uv run --env-file .env tiny-claw-agentops
```

默认走智谱的官方地址，可以用 `ZHIPU_OPENAI_BASE_URL` / `ZHIPU_ANTHROPIC_BASE_URL` 换成任何兼容网关。
