# 维度 12：多智能体（Subagent 任务委派）

> 对应课程：17｜任务委派：引入 Subagent 隔离复杂探索任务的上下文瓶颈
> 代码：[`tools/subagent.py`](../harness/src/tiny_claw/tools/subagent.py)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py) 的 `run_sub`

## 一句话结论

**子智能体就是一个普通工具 `spawn_subagent`：在全新的上下文里跑一个受限的小循环，最后只交回一段总结。它的核心价值是隔离上下文。**

## 为什么需要

探索大型代码库要翻很多文件。试错、报错和无关代码会塞满主 Agent 的上下文，等到真正动手时，它已经忘了最初的要求。[压缩](07-context-compaction.md)只能删减，不能让上下文变干净。

## 为什么做成工具

主循环本来就会“调用工具，等结果，继续”。把子智能体做成工具，就能直接复用这套流程，不需要另做一套多智能体编排。

## 怎么实现

```mermaid
flowchart LR
    M["主 Agent"] -->|"spawn_subagent(task_prompt)"| S["run_sub()<br/>全新上下文，最多 10 轮"]
    S <-->|"反复探索"| T["read_file / bash"]
    S -->|"只返回总结"| M
```

```python
def run_sub(self, task_prompt, read_only_registry, reporter):
    context_history = [system(探路者提示词), user(task_prompt)]   # 不用 Session，跑完就丢
    while True:
        超过 MAX_SUB_TURNS（10）轮 → 抛异常
        resp = self.provider.generate(压缩后的上下文, 只读工具)      # 不走 Thinking
        context_history.append(resp)
        if not resp.tool_calls:
            return resp.content                                  # 不再调用工具，就是汇报
        执行工具，结果追加到 context_history
```

1. **单独的工具集**：第 17 讲只给子智能体 `read_file` 和 `bash`，没有 `spawn_subagent`，所以不会无限嵌套。
2. **严格的提示词**：要求必须用工具找证据、不许猜，因为子智能体容易偷懒直接编答案。
3. **可以并行**：主 Agent 同一轮委派多个，会[并发执行](03-tools.md)，但要等全部结束才能继续。

最终版的 CLI 和飞书入口都没有注册这个工具，只在第 17 讲的演示里使用。

## 主要局限

- **“只读”不是真的只读**：子智能体有 `bash`，照样能删改文件，演示中也没有审批拦截。
- **超过 10 轮，成果全丢**：只返回一句“执行失败”，已经找到的线索不会带回，而且不标记为错误。
- **总结长度没有限制**：如果它把整段文件贴回来，主上下文照样会被污染。

## 学习其他 Agent 时的对比问题

1. 子智能体从空白上下文开始，还是继承一部分？
2. 权限是真正受限，还是只少给几个工具？
3. 能否后台运行、取消？失败时能否保留部分结果？
