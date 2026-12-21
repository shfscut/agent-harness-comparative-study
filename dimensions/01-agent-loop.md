# 维度 1：Agent 主循环（Main Loop）

> 对应课程：02｜核心心脏：手写 Agent 的 Main Loop；03｜慢思考与自省：在 ReAct 循环中剥离独立的 Thinking 阶段
> 课程代码：`ch02/…/engine.py`、`ch03/…/engine.py`；最终版：[`harness/src/tiny_claw/engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)

## 一句话结论

**一个原生 Tool Calling 的 ReAct 循环：`while True` → 调模型 → 有 tool_calls 就执行，再把结果塞回上下文 → 没有 tool_calls 就结束。** 第 3 讲在每一轮前面加了一次“不给工具”的调用，强制模型先规划（Thinking），再行动（Action）。

## 2.1 基础循环（第 2 讲）

```python
context = [system, user]
while True:
    resp = provider.generate(context, registry.get_available_tools())
    context.append(resp)                       # 模型回复（可能带 tool_calls）
    if not resp.tool_calls:                    # ← 唯一的退出条件
        break
    for call in resp.tool_calls:               # 第 2 讲是串行执行
        result = registry.execute(call)
        context.append(Message(role=USER, content=result.output, tool_call_id=call.id))
```

关键设计点：

| 设计点 | 课程做法 |
|---|---|
| 循环形态 | 原生 Tool Calling 版的 ReAct，不是靠 Prompt 解析 `Thought/Action/Observation` 文本 |
| 退出条件 | **模型不再请求工具** 就算完成。没有 max_turns，也没有 token 预算上限 |
| 由谁决定下一步 | 完全交给模型，Harness 不做规划、不写状态机 |
| Observation 的角色 | 统一用 `Role.USER` 加上 `tool_call_id`，由 Provider 层翻译成各家协议（Anthropic 的 `tool_result` block，OpenAI 的 `role=tool`） |
| 工具报错 | 不中断循环。错误文本作为 Observation 回给模型，让模型自己纠正 |
| 模型调用报错 | 直接抛异常，整个循环终止（没有重试） |
| 上下文 | 一个只增不减的 `list[Message]`，存在进程内存里 |

## 2.2 Thinking 与 Action 分离（第 3 讲）

```python
while True:
    if enable_thinking:
        think = provider.generate(context, None)     # ← 传 None：剥夺工具
        if think.content:
            context.append(think)                    # 规划结果作为 assistant 消息留在上下文中
    action = provider.generate(context, tools)       # 挂回工具，执行动作
    ...
```

- **做法**：每轮调用两次模型。第一次不挂工具，模型只能输出文字，因此被迫先推理、规划；第二次带上工具，模型照着刚才的规划行动。
- **动机**：避免模型急着调工具。复杂任务先想清楚再动手，可以提高规划成功率。
- **实现特点**：与具体模型无关，不依赖任何厂商的原生 thinking 或 reasoning 参数，纯粹在 Harness 层实现。用一个 `enable_thinking` 开关控制。
- **代价**：每轮 LLM 调用次数翻倍，延迟和成本都会上升；上下文里还会出现连续两条 assistant 消息（思考 + 行动）。

## 2.3 演进到最终版（供参考，后面的讲次再细看）

最终版 `engine/loop.py` 仍然是同一个 `while True` 骨架，在下面几处加了扩展：

- 08 讲：同一轮里的多个工具 **并发** 执行（结果按原顺序回填）
- 11 讲：历史从局部变量移到 `Session`，引擎本身变成无状态
- 12 讲：每轮调用前先对 working memory 做 compaction
- 14 / 15 讲：工具出错时注入恢复提示；检测死循环并注入 reminder
- 17 讲：`run_sub` 跑一个只读的子循环
- 18 / 19 讲：Provider 外面包一层成本追踪；每个 Turn、LLM 调用、工具调用都记一个 Span

**一直保留的特征**：退出条件仍然只有“没有 tool_calls”，没有硬性的 max_turns。死循环的问题交给 Reminder 机制处理，而不是靠硬性截断。

## 学习其他 Agent 时的对比问题

1. **循环形态**：原生 Tool Calling 循环，还是基于文本解析的 ReAct、Plan-and-Execute、状态机或图（如 LangGraph）？
2. **退出条件**：只看“没有工具调用”，还是另有 max_turns、token 或成本预算、显式的 `finish` / `attempt_completion` 工具、用户中断？
3. **思考阶段**：有没有单独的 planning 或 thinking 阶段？用的是模型原生 extended thinking / reasoning，还是像本课程这样“去掉工具再调一次”？
4. **一轮的定义**：一轮里调用几次 LLM？工具是串行还是并行执行？并行时结果如何排序？
5. **错误处理**：工具报错、模型 API 报错（限流、超时、上下文超长）分别怎么处理？有没有重试或退避？
6. **人在环路中**：循环能否被用户中途打断，或者插入新消息（steering）？是否支持流式输出？
7. **状态归属**：历史放在 Engine 内部还是外部的 Session？引擎能否同时服务多个会话？
8. **扩展点**：在循环的哪些位置能挂钩子（调用模型前后、调用工具前后、结束时）？
