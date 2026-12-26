# 维度 13：可观测性（成本与耗时、Tracing）

> 对应课程：18｜成本与状态追踪、19｜Tracing 复盘决策路径
> 代码：[`observability/tracker.py`](../harness/src/tiny_claw/observability/tracker.py)、[`observability/trace.py`](../harness/src/tiny_claw/observability/trace.py)

## 一句话结论

- **成本追踪（18 讲）回答“花了多少”**：给 Provider 套一层 `CostTracker`，每次调用模型都记下耗时、Token 和费用，累加到 Session。
- **Tracing（19 讲）回答“过程是怎样的”**：把一次任务记成一棵树（任务 → 轮次 → 模型调用 / 工具执行），结束时存成 JSON，供事后复盘。

## 一、成本追踪

### 为什么需要

Agent 会自己循环，一个任务要调很多次模型，而且每一轮都重发历史，越跑越贵。不记录，就不知道钱和时间花在哪，也无法判断上下文压缩等优化有没有用。

### 为什么放在 Provider 层

引擎里有 3 处调用模型：Thinking、Action、子智能体。它们都走同一个 `self.provider`，所以**在这里拦一次就全覆盖**，不用在每处重复写计时和计费代码。

### 怎么实现

```mermaid
flowchart LR
    A["AgentEngine"] -->|"generate()"| B["CostTracker<br/>计时、算钱"]
    B -->|"原样转发"| C["真实 Provider<br/>提取 usage"]
    C -->|"Message + usage"| B
    B -->|"record_usage()"| D["Session<br/>累计账本"]
    B -->|"原样返回"| A
```

1. **Provider 提取用量**：把各家 API 的 `usage` 统一成 `Usage(输入, 输出)`，挂在返回的 `Message` 上。
2. **CostTracker 计算**：它也实现 `LLMProvider` 接口，所以能直接替换真实 Provider。

   ```python
   def generate(self, messages, tools):
       start = time.monotonic()
       resp = self.next_provider.generate(messages, tools)    # 调用真实模型
       latency = time.monotonic() - start
       cost = (输入 * 输入单价 + 输出 * 输出单价) / 1_000_000
       self.session.record_usage(输入, 输出, cost)
       return resp                                            # 原样返回
   ```

3. **Session 记账**：加锁累加，因为并发的子智能体会同时记账。
4. **装配时套上**：`AgentEngine(CostTracker(real_provider, model_name, session), ...)`。

### 主要局限

- **只记录，不限额**：任务跑飞时不会自动停。
- **不区分缓存 Token**：缓存部分单价不同，开启缓存后费用不准。
- **只存会话总额，且只在内存里**：查不到每一轮的明细，重启就清零。

## 二、Tracing

### 为什么需要

Agent 跑了 15 轮后说“我修不好”。终端日志是平铺的，并发工具的输出还会交错，看不出它从哪一步跑偏、哪个工具拖慢了整体。需要一份**带层级和耗时的记录**。

### 为什么是树

Agent 的执行本来就是一层套一层，记成树就能直接还原过程。每个节点叫一个 **Span**，记录名称、起止时间、属性和子节点：

```
Agent.Run                    1365 ms
├── Turn-1                   1100 ms   context_message_count=2
│   ├── LLM.Action             55 ms
│   ├── Tool.Execute         1045 ms   bash，参数，输出前 100 字
│   └── Tool.Execute            0 ms   read_file（和 bash 并发执行）
└── Turn-2 ...
```

一眼能看出：这一轮慢在 `bash`，不在模型。（用假模型实跑的结果，模型耗时不代表真实情况。）

### 怎么实现

1. **自动找到父节点**：用 `contextvars` 存“当前 Span”。新 Span 挂到它下面，再把自己设为当前；结束时恢复。这样不用层层传参数。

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

2. **只在关键边界埋点**：任务、轮次、Thinking、Action（`engine/loop.py`）和工具执行（`Registry.execute`）。
3. **并发工具要带上上下文**：线程池的线程不会继承 `contextvars`，所以提交任务时用 `copy_context().run(...)`，工具的 Span 才能挂到所属轮次下。
4. **结束时导出**：`finally` 里写入 `.claw/traces/trace_<会话>_<时间戳>.json`，任务失败也会留下记录。

### 主要局限

- **看不到模型的输入和输出**：模型节点只有耗时，没有提示词、回复和 Token。能看出在哪一步出错，但很难看出为什么。
- **工具失败没有标记**：工具报错时，节点里没有错误信息，只是少了输出预览。
- **子智能体记录不全**：只有它的工具执行，没有轮次和模型调用。

## 学习其他 Agent 时的对比问题

1. 用量和过程记录能细到哪一级？是否包含提示词、回复和子智能体？
2. 是否区分缓存 Token？有没有预算上限，超限后怎么处理？
3. 记录存在哪里？能否回放，或导出到 OpenTelemetry 等外部系统？
