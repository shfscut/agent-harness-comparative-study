# 维度 1：Agent 主循环（Main Loop）

> 对应课程：02｜核心心脏：手写 Agent 的 Main Loop；03｜慢思考与自省：在 ReAct 循环中剥离独立的 Thinking 阶段
> 代码：[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)

## 一句话结论

**一个 `while True`：调模型 → 有工具调用就执行，把结果放回上下文 → 没有工具调用就结束。** 可选在每轮前面多调一次“不给工具”的模型，强制它先想再做。

## 为什么需要

- **循环**：模型调用一次只能给出一步，看不到执行结果。Harness 要把结果送回去，它才能决定下一步。
- **独立的 Thinking**：带着工具时，模型容易急着动手。复杂任务先想清楚，规划成功率更高。

## 为什么这样设计

- **下一步完全由模型决定**，Harness 不做规划、不写状态机。
- **Thinking 靠“拿走工具”实现**，不依赖任何厂商的原生 thinking 参数，所以换模型也能用。

## 怎么实现

```python
while True:
    if enable_thinking:
        think = provider.generate(history, None)          # 传 None：没有工具，只能输出文字
        history.append(think)
    action = provider.generate(history, available_tools)  # 挂回工具，开始行动
    history.append(action)
    if not action.tool_calls:                             # 唯一的正常退出条件
        return action.content
    history.extend(执行所有工具(action.tool_calls))         # 结果放回上下文，进入下一轮
```

1. **用原生 Tool Calling**：不靠解析 `Thought / Action` 文本。
2. **工具报错不中断循环**：错误文本作为结果交给模型，让它自己纠正。
3. **模型 API 报错会终止循环**：异常直接抛出，引擎不重试。

最终版骨架不变，历史改存在 [Session](06-session-memory.md) 里。`enable_thinking` 是开关，最终版的 CLI 和飞书入口都关闭了它。

## 主要局限

- **没有硬性上限**：没有最大轮数，也没有 Token 预算。防死循环只靠[提醒](10-system-reminders.md)。
- **Thinking 每轮都触发**：开启后模型调用次数翻倍，延迟和成本随之上升。

## 学习其他 Agent 时的对比问题

1. 退出条件是什么？除了“没有工具调用”，有没有最大轮数、预算上限或用户中断？
2. 有没有单独的思考阶段？用模型原生能力，还是由 Harness 实现？
3. 工具报错和模型 API 报错分别怎么处理？
