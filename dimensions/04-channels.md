# 维度 4：交互渠道与 Reporter

> 对应课程：09｜飞书集成：打通真实世界，将 go-tiny-claw 接入飞书机器人的事件流（21、22 讲学完后补充）
> 课程代码：最终版 [`engine/reporter.py`](../harness/src/tiny_claw/engine/reporter.py)、[`engine/terminal_reporter.py`](../harness/src/tiny_claw/engine/terminal_reporter.py)、[`feishu/bot.py`](../harness/src/tiny_claw/feishu/bot.py)
> 来源说明：依据第 09 讲正文整理。正文里飞书 SDK 接入代码那几段（事件分发器、消息解析）读取时被页面安全过滤拦截，这部分改用 Python 最终版代码对照，并在文中标注。

## 一句话结论

**引擎不再直接 `print`，而是通过 `Reporter` 接口（4 个回调）把过程汇报出去；终端、飞书都只是 Reporter 的不同实现。飞书 Webhook 每收到一条消息，就开一个 goroutine 跑一次全新的 `Run`。**

## 4.1 Reporter：把 I/O 从引擎里剥离

问题：第 02、03 讲的主循环用 `fmt.Printf` / `log.Println` 输出。引擎部署在服务器上后，飞书里的用户什么都看不到。

做法：定义 `Reporter` 接口，`Run(ctx, prompt, reporter)` 多一个参数，主循环里所有输出都改成调用接口：

```go
type Reporter interface {
    OnThinking(ctx)                                   // 进入慢思考
    OnToolCall(ctx, toolName, args)                   // 即将执行工具（并发时在各自 goroutine 里调用）
    OnToolResult(ctx, toolName, result, isError)      // 工具执行完
    OnMessage(ctx, content)                           // 模型给出最终回复
}
```

设计要点：

- **给人看的和给模型看的分开**：`OnToolResult` 只传前 200 个字符（“已截断”），交给模型的 Observation 仍是完整输出。
- **Reporter 可以为 nil**：引擎里每次调用前判空。
- 换钉钉、Slack、WebUI，只需要新写一个 Reporter，引擎不动。
- 终端版 `TerminalReporter`（参数超过 150 字符截断）本讲先预留，第 21 讲 CLI 才用上。

## 4.2 飞书接入（ChatOps）

**整体结构**：`main.go` 从“跑一次任务”变成 HTTP 服务，监听 `/webhook/event`（端口 48080），用飞书官方 Go SDK（`oapi-sdk-go/v3`）的事件分发器处理回调。

**FeishuReporter**：每个回调都调用飞书发消息 API，把状态推回发消息的那个会话：

| 回调 | 发到飞书的内容 |
|---|---|
| OnThinking | “🤔 模型正在慢思考”（只发一条短提示，避免刷屏） |
| OnToolCall | 工具名 + 参数 |
| OnToolResult | 失败：报错内容；成功：**只发“执行成功”**，不发输出 |
| OnMessage | 模型的最终回答 |

**并发模型**：收到消息后 `go b.handleAgentRun(...)`。课程原话的意思是：群里同时发三条指令，服务器就拉起三个完全独立的 ReAct 循环，各干各的。这样 Webhook 回调能立即返回，不被长任务阻塞。

**部署**：飞书要求 Webhook 是公网地址，本地测试需要 ngrok 之类的内网穿透；在飞书开放平台创建企业自建应用并开启机器人能力；需要 APP_ID、APP_SECRET、VERIFY_TOKEN，开了请求体加密的话还要 ENCRYPT_KEY。

**Python 版的简化**（最终版代码，非本讲正文）：不用官方 SDK，直接用 `requests` 调飞书 REST API，**省略了回调的签名校验和解密**；`tenant_access_token` 自己缓存，提前 60 秒刷新；每条消息开一个线程。

## 4.3 课程自己点出的两个致命问题（后续讲次解决）

1. **失忆**：每条消息都是一次全新的 `Run(context.Background(), ...)`，上下文不保存。用户接着说“在刚才那个文件末尾加一行”，Agent 做不到 → 第 11 讲 Session。
2. **上下文撑爆**：让它读一个 50MB 的日志，上下文窗口瞬间溢出 → 第 12 讲 Context Compaction。

**思考题**：10 个人同时在群里发指令，就有 10 个主循环在**同一个工作区**里并发跑 bash、覆写同一个文件，这是“物理世界的数据竞争”。如何在 Dispatcher 层或引擎初始化层加工作区锁或任务队列，保证同一目录同一时刻只有一个任务在改文件？

> 我的思路：按 `work_dir`（或 chat_id → work_dir）维护一个任务队列，同一工作区的任务串行，不同工作区并行；或者每个会话一个独立工作区（git worktree / 临时目录），从根上避免共享。注意第 8 讲的“只读并发”只解决了**一轮之内**的竞争，这里是**多个任务之间**的竞争，层级不同。

## 4.4 演进到最终版（供参考，22 讲再细看）

`feishu/bot.py` 最终版已经变成：

- 按 `chat_id` 取出隔离的 Session（第 11 讲），用工厂函数每次组装一个挂好专属 CostTracker 的新引擎（第 18 讲）。
- Reporter 不再存在 Bot 的共享字段里（并发群聊会互相覆盖），而是放进请求上下文（Go 的 `context.WithValue`，Python 的 `contextvars`），这样 Registry 里的 Middleware 能拿到当前群的 Reporter，发审批卡片（第 16 讲）。
- 消息以 `approve <id>` / `reject <id>` 开头时，不启动 Agent，而是唤醒挂起的审批（第 16 讲）。

## 4.5 从代码里能看到的局限（对比时重点关注）

- **只有 4 个事件，粒度很粗**：没有流式文本（模型边生成边推送），没有“开始/结束/取消”事件，没有 token 用量和耗时。
- **每个事件发一条新消息**：工具多时会刷屏，不会更新同一条消息或卡片。
- **工具成功时用户看不到输出**，只能等模型的最终回答。
- **不能中途打断**：用户无法在飞书里取消一个正在跑的任务；`context.Background()` 也没有超时。
- **没有并发上限和排队**：消息一来就开 goroutine / 线程，同一工作区的多个任务会互相踩（见思考题）。
- **Webhook 的可靠性没处理**（依据 Python 版和本讲能读到的正文）：飞书在回调没有及时返回成功时会重试推送（这是我对飞书事件订阅机制的了解，未查证当前文档），代码里没看到按 event_id 去重，同一条消息可能触发两次 Run。Go 版官方 SDK 是否处理了去重，本讲被拦截的那部分正文没能确认。
- **Python 版省略了签名校验**，任何人知道地址都能伪造消息让 Agent 执行 bash。

## 学习其他 Agent 时的对比问题

1. **输出抽象**：引擎和展示层之间是什么接口？回调、事件流（stream of events）、还是消息总线？事件有哪些种类？
2. **流式**：模型的文本和思考过程是边生成边推送，还是整段推送？工具的输出是否流式（长命令的实时日志）？
3. **多前端**：同一个引擎支持哪些前端（CLI / TUI、IDE、Web、IM、SDK / headless）？是同一套事件协议吗？
4. **人看的 vs 模型看的**：展示给用户的内容和放进上下文的内容是否分开处理（截断、折叠、diff 渲染）？
5. **打断与取消**：用户能否中途打断（Esc / Ctrl+C / IM 里发指令）？打断后引擎怎么收尾（正在跑的工具怎么办、上下文怎么记录）？
6. **中途插话**：任务运行中用户追加的消息会排队、合并进下一轮，还是打断当前任务？
7. **会话路由**：IM / 多用户场景下，消息怎么映射到会话？同一会话的并发消息怎么处理？
8. **多任务隔离**：多个任务同时跑时，工作区、权限、成本统计是否隔离？
9. **远程与无头运行**：能否在服务器、CI 里无交互运行？输出格式（JSON / stream-json）是否方便被程序消费？
