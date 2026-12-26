# 维度 13：可观测性（成本与耗时、Tracing）

> 对应课程：18｜成本与状态追踪、19｜Tracing 复盘决策路径
> 代码：[`observability/tracker.py`](../harness/src/tiny_claw/observability/tracker.py)、[`observability/trace.py`](../harness/src/tiny_claw/observability/trace.py)

## 一句话结论

- **成本追踪（18 讲）回答“花了多少”**：给 Provider 套一层 `CostTracker`，每次调用模型都记下耗时、Token 和费用，累加到 Session。
- **Tracing（19 讲）回答“过程是怎样的”**：把一次任务记成一棵树（任务 → 轮次 → 模型调用 / 工具执行），结束时存成 JSON，供事后复盘。

两者互相补充：前者只有总数，知道贵了但不知道贵在哪一步；后者能看到每一步，但不记录费用。

## 一、成本追踪

### 为什么需要

用户只说了一句话，Agent 却可能在背后调用模型几十次，而且每一轮都要重发之前的历史，越往后每次越贵。不记录，就不知道钱和时间花在哪，也无法判断上下文压缩这类优化到底有没有用。

### 为什么放在 Provider 层

引擎里有 3 处会调用模型：Thinking、Action 和子智能体。如果在每一处都写一遍计时和计费，既重复，以后新增调用时又容易漏掉。

而这 3 处最终都调用同一个 `self.provider.generate()`。所以**在这里拦一次就全覆盖**，引擎的代码一行都不用改。

### 怎么实现

做法是写一个 `CostTracker`，它和真实的 Provider 有同样的 `generate()` 方法。引擎以为自己在调用模型，实际上先经过了它：

```mermaid
flowchart LR
    A["AgentEngine"] -->|"generate()"| B["CostTracker<br/>计时、算钱"]
    B -->|"原样转发"| C["真实 Provider<br/>提取 usage"]
    C -->|"Message + usage"| B
    B -->|"record_usage()"| D["Session<br/>累计账本"]
    B -->|"原样返回"| A
```

1. **真实 Provider 提取用量**。模型 API 的回复里带有这次用了多少 Token，但各家字段名不同，所以由 Provider 统一成 `Usage(输入, 输出)`，挂在返回的 `Message` 上。
2. **CostTracker 计时并算钱**，然后把回复原样交还给引擎：

   ```python
   def generate(self, messages, tools):
       start = time.monotonic()
       resp = self.next_provider.generate(messages, tools)    # 调用真实模型
       latency = time.monotonic() - start
       cost = (输入 * 输入单价 + 输出 * 输出单价) / 1_000_000    # 单价按每百万 Token 计
       self.session.record_usage(输入, 输出, cost)
       return resp                                            # 原样返回
   ```

3. **Session 累加**。一次任务的多次调用要加在一起，才知道总共花了多少。累加时要加锁，因为并发的子智能体会同时记账。
4. **装配时套上**：`AgentEngine(CostTracker(real_provider, model_name, session), ...)`。不想统计，直接传真实的 Provider 即可。

### 主要局限

- **只记录，不限额**：任务跑飞时不会自动停。
- **不区分缓存 Token**：缓存部分单价不同，开启缓存后费用不准。
- **只存会话总额，且只在内存里**：查不到每一轮的明细，重启就清零。

## 二、Tracing

### 为什么需要

假设 Agent 跑了 15 轮，最后说“我修不好”。想知道它从哪一步开始走偏，只能翻终端日志，但日志是一行行平铺的，并发执行的工具输出还会混在一起，很难看出哪条属于哪一轮。所以需要一份**带层级和耗时的记录**。

### 为什么是树

Agent 的执行本来就是一层套一层：一个任务包含多轮，每一轮包含一次模型调用和若干次工具执行。记成树，正好能还原这个结构。每个节点叫一个 **Span**，记录名称、起止时间、属性和子节点。

下面是第 21 讲一次真实运行的一部分：

```
Agent.Run                  63312 ms
├── ……
├── Turn-8                 18102 ms   context_message_count=18
│   ├── LLM.Action          3330 ms
│   ├── Tool.Execute           3 ms   edit_file，更新 TODO.md
│   └── Tool.Execute       14770 ms   bash，连跑 10 次 go run -race
└── ……
```

一眼就能看出：这一轮的 18 秒，大部分花在跑测试上，不是模型慢。

### 怎么实现

难点在于，每个新节点要知道自己该挂在谁下面。最直接的办法是把父节点当参数一层层传下去，但这样从引擎到工具，每个函数都要多一个参数。

**1. 用“当前 Span”自动找到父节点。** 课程用 `contextvars` 保存当前所在的节点，它类似一个随执行流程走的变量，不用传参也能读到。新建节点时，先挂到当前节点下面，再把自己设为当前节点；结束时恢复成原来的：

```python
@contextmanager
def start_span(name):
    span = Span(name)
    parent = _current_span.get()
    if parent is not None:
        parent._add_child(span)          # 加锁，因为并发工具会同时挂载
    token = _current_span.set(span)
    try:
        yield span
    finally:                             # 出错也会记录耗时
        span.end_span()
        _current_span.reset(token)
```

使用时只要写 `with start_span("Turn-8"):`，里面发生的事就会自动成为它的子节点。

**2. 只在关键位置记录**：任务、轮次、Thinking、Action 和工具执行。记得太细，反而看不清。

**3. 并发工具要额外处理。** 线程池里的线程不会自动带上 `contextvars`，它们不知道当前是哪一轮。所以提交任务时用 `copy_context().run(...)` 把当前状态复制过去，工具节点才能挂到正确的轮次下。

**4. 结束时导出。** 写入 `.claw/traces/trace_<会话>_<时间戳>.json`。这一步放在 `finally` 里，因为失败的任务往往才最需要复盘。

### 主要局限

- **看不到模型的输入和输出**：模型节点只有耗时，没有提示词、回复和 Token。能看出在哪一步出错，但很难看出为什么。
- **工具失败没有标记**：工具报错时，节点里没有错误信息，只是少了输出预览。
- **子智能体记录不全**：只有它的工具执行，没有轮次和模型调用。

## 学习其他 Agent 时的对比问题

1. 用量和过程记录能细到哪一级？是否包含提示词、回复和子智能体？
2. 是否区分缓存 Token？有没有预算上限，超限后怎么处理？
3. 记录存在哪里？能否回放，或导出到 OpenTelemetry 等外部系统？
