# 维度 15：装配与端到端运行

> 对应课程：21｜实战串讲（上）：拼装完整 CLI 引擎
> 代码：[`main.py`](../harness/src/tiny_claw/main.py)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)

## 一句话结论

**前 20 讲做的是零件，这一讲写一个入口 `main.py`，把它们按依赖顺序接起来，变成一条能用的命令。引擎的逻辑几乎不用改，因为每个零件都是从外面传进去的。**

## 为什么需要单独的“装配”

到第 20 讲为止，模型适配、工具、会话、成本追踪、Tracing 都已经写好，但它们互相不知道对方存在。总得有一个地方决定：这次用哪个模型、给哪些工具、要不要审批、输出到哪里。

这些决定不能写进引擎，因为不同的使用场景答案不一样。所以引擎只管循环，由入口来做选择。同一个引擎，换一种装配就是另一个产品：

| 入口 | 输出到哪 | Plan 模式 | 人工审批 |
|---|---|---|---|
| CLI（本讲） | 终端 | 开 | 无，直接执行 |
| [Benchmark](14-evaluation.md) | 不输出 | 关 | 无，直接执行 |
| [飞书](16-agentops.md)（第 22 讲） | 飞书消息 | 关 | 有 |

## 怎么装配

```mermaid
flowchart LR
    ARG["命令行参数<br/>-prompt / -dir / -session"] --> S["Session<br/>历史 + 账本"]
    P["真实 Provider"] --> T["CostTracker"]
    S -->|"记账到这里"| T
    ARG -->|"工作目录"| R["Registry<br/>read / write / bash / edit"]
    T --> E["AgentEngine"]
    R --> E
    E --> RUN["engine.run(prompt, session, reporter)"]
```

顺序由依赖关系决定：`CostTracker` 要把费用记进 Session，所以先有 Session；引擎要用模型和工具，所以最后才创建它。对应的代码（简化）：

```python
work_dir = os.path.abspath(args.dir)
session  = GLOBAL_SESSION_MANAGER.get_or_create(args.session, work_dir)
provider = CostTracker(ZhipuOpenAIProvider(model), model, session)   # 带记账的模型

registry = Registry()
for Tool in (ReadFileTool, WriteFileTool, BashTool, EditFileTool):
    registry.register(Tool(work_dir))                                # 工具都以工作目录为起点

engine = AgentEngine(provider, registry, enable_thinking=False, plan_mode=True)

with start_span("CLI.TaskRun"):                                      # 整个任务的根 Span
    engine.run(args.prompt, session, TerminalReporter())
```

提示词组装、上下文压缩、错误自愈和防死循环没有出现在这里，因为它们由引擎内部创建，每个入口都一样，不需要选择。

## 跑起来是什么样

任务只有一句模糊的话：“这个项目好像有并发安全问题，请自行探索、修复并验证。”没有告诉它是哪个文件、该用什么命令。下面是我本地一次真实运行的 Trace，共 10 轮、63 秒：

| 轮次 | Agent 做了什么 | 靠的是哪个零件 |
|---|---|---|
| 1–2 | `ls` 看目录，确认没有旧计划，再读 `main.go` | bash、read_file |
| 3 | 写出 `PLAN.md` 和 `TODO.md` | [Plan 模式](08-persistent-memory-plan.md) |
| 4 | 先跑 3 次原程序，得到 946、954、962，确认确实有问题 | bash |
| 5 | 给 `count++` 加上互斥锁 | edit_file |
| 6–7 | `go build .` 报错，下一轮改成 `go build main.go`，通过 | 报错原样返回给模型 |
| 8–9 | 用 `go run -race` 连跑 10 次，结果都是 1000，逐项打勾 | bash、edit_file |
| 10 | 不再调用工具，输出总结，循环结束 | [主循环](01-agent-loop.md)的退出条件 |

具体查哪个文件、怎么改、用什么命令验证，都是模型自己决定的，引擎代码里没有这些步骤；Plan 模式的提示词也只要求“先写计划，做完一步验证一步”。Harness 真正做的是两件事：给模型能动手的工具，并把每次执行的真实结果送回去。模型看到 946，才知道问题存在；看到 build 报错，才会换一种命令；看到 1000，才敢说修好了。**这个“行动 → 真实反馈 → 再行动”的闭环，就是前面所有零件合起来的作用。**

## 装起来后才需要的两处改动

单独测试零件时任务都很短，拼成完整 CLI 后要跑长任务，引擎因此改了两处：

1. **压缩阈值从 20,000 字符提高到 200,000**：长任务要读很多代码，阈值太低会过早压掉还有用的内容。
2. **补一条占位的用户消息**：每轮只取最近 30 条历史，截断后第一条可能变成模型的回复，而有些模型 API 会因此报错。所以发送前检查一下，第一条不是用户消息，就在前面补一条。它只用于这次发送，不写回 Session。

## 主要局限

- **`-session` 不能真正续跑**：参数说明写着“支持断点续传”，但 Session 只存在内存里，而 CLI 跑完一个任务就退出。我用同一个会话 ID 跑了两次，第二次的首轮仍然只有 2 条消息，没有带上历史。真正能跨进程续跑的只有 `PLAN.md` 和 `TODO.md`。
- **`-dir` 不是沙箱**：它只是命令和相对路径的起点。上面第 6 轮，Agent 就把编译结果写到了工作目录外的 `/tmp`。CLI 又没有审批，所以只适合在信得过的环境里跑。
- **没有最大轮数或费用上限**：模型一直调用工具，任务就一直跑，只能手动中断。

## 学习其他 Agent 时的对比问题

1. 引擎和入口是否分开？CLI、IDE、服务端用的是不是同一个引擎？
2. 重启后能恢复什么：完整对话，还是只有计划文件？
3. 命令行模式默认给多大权限，靠审批还是沙箱来限制？
