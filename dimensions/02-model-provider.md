# 维度 2：模型适配层（Provider）

> 对应课程：04｜大脑接入：抽象 Provider 接口，适配 Claude 与 OpenAI 兼容大模型
> 代码：[`provider/`](../harness/src/tiny_claw/provider)、[`schema.py`](../harness/src/tiny_claw/schema.py)

## 一句话结论

**Harness 内部只用一种自己定义的消息格式，每家协议写一个适配器负责来回翻译。引擎因此不需要知道背后是哪个模型。**

## 为什么需要

[主循环](01-agent-loop.md)每一轮都要把对话历史发给模型，而 Claude 和 OpenAI 规定的格式不一样。同样是“把文件内容告诉模型”，两边要这样写：

```python
# Claude：放在 user 消息里的 tool_result 块
{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "id1", "content": "文件内容"}]}

# OpenAI：一条 role=tool 的消息
{"role": "tool", "tool_call_id": "id1", "content": "文件内容"}
```

如果引擎直接使用其中一家的格式，换模型时，引擎里所有拼消息、读回复的代码都要改。所以要在中间加一层，把差异挡在外面。

## 怎么实现

**第一步，定义自己的消息格式。** 它只保留各家都有的概念：

```python
Message(role, content: str, tool_calls, tool_call_id, usage)
ToolCall(id, name, arguments: str)      # 参数保留原始 JSON 字符串
```

角色只有系统、用户、模型三种。工具结果没有单独的角色，而是一条带 `tool_call_id` 的用户消息，这个 ID 说明它是哪次调用的结果。

**第二步，定义引擎唯一会用到的方法。** 给它历史和工具，它返回模型的回复：

```python
class LLMProvider(ABC):
    def generate(self, messages, available_tools) -> Message: ...
```

`available_tools` 传 `None` 表示这次不给工具，第 3 讲的 Thinking 就是靠它实现的。

**第三步，每种协议写一个适配器。** 它做三件事：把内部格式翻译成厂商格式，发请求，再把回复翻译回内部格式。主要的差异有三处：

| 内容 | Claude 协议 | OpenAI 兼容协议 |
|---|---|---|
| 系统提示词 | 单独的 `system` 参数 | 一条 `role=system` 消息 |
| 工具结果 | `user` 消息里的 `tool_result` 块 | `role=tool` 消息 |
| 模型的工具调用 | `tool_use` 块，参数是字典 | `tool_calls`，参数是 JSON 字符串 |

课程用的智谱 GLM 同时支持这两种协议，所以同一个模型可以走任意一个适配器，引擎完全感觉不到区别。

这一层还带来一个好处：所有模型调用都经过 `generate()`，想统计费用，在它外面包一层就行，见[可观测性](13-observability.md)。

## 主要局限

- **没有重试，也没有流式输出**：Harness 自己不处理限流或网络错误，SDK 抛出异常，整个任务就终止；用户也只能等整段回复生成完。
- **丢了错误标记**：内部的 `Message` 没有“这次工具失败了”的字段，Claude 适配器固定告诉模型“没有出错”，模型只能从文字内容里判断。
- **输出上限写死**：Claude 适配器最多输出 4096 Token，也不检查回复是否被截断，写长文件时内容可能不完整。

## 学习其他 Agent 时的对比问题

1. 内部消息用中立格式，还是直接用某一家的格式？
2. 限流、超时、上下文超长时怎么处理？
3. 是否利用流式输出、prompt caching、原生 thinking 等能力？
