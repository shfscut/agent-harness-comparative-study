# 维度 2：模型适配层（Provider）

> 对应课程：04｜大脑接入：抽象 Provider 接口，适配 Claude 与 OpenAI 兼容大模型
> 代码：[`provider/`](../harness/src/tiny_claw/provider)、[`schema.py`](../harness/src/tiny_claw/schema.py)

## 一句话结论

**内部只用一套中立的消息格式，每家协议写一个适配器负责双向翻译。引擎只依赖 `generate(messages, tools) -> Message` 这一个方法。**

## 为什么需要

Claude 和 OpenAI 的协议不一样：系统提示词、工具结果、工具参数的写法都不同。如果引擎直接用某一家的格式，换模型就要改引擎。

## 怎么实现

```python
class LLMProvider(ABC):
    def generate(self, messages, available_tools) -> Message: ...   # tools=None 表示不给工具

Message(role, content: str, tool_calls, tool_call_id, usage)
ToolCall(id, name, arguments: str)      # arguments 保留原始 JSON 字符串
```

内部只有 `SYSTEM / USER / ASSISTANT` 三种角色。工具结果用“`USER` 消息 + `tool_call_id`”表示，再由适配器翻译：

| 内容 | Claude 协议 | OpenAI 兼容协议 |
|---|---|---|
| 系统提示词 | 顶层 `system` 参数 | `role=system` 消息 |
| 工具结果 | `user` 消息里的 `tool_result` block | `role=tool` 消息 |
| 模型的工具调用 | `tool_use` block，参数是 dict | `tool_calls`，参数是 JSON 字符串 |

课程用的智谱 GLM 同时提供这两种端点，所以同一个模型可以走任一协议。

## 主要局限

- **Harness 自己不做重试，也没有流式输出**：SDK 一旦抛出异常，整个任务就终止。
- **错误标记丢失**：内部 `Message` 没有 `is_error` 字段，Claude 适配器固定传 `False`，模型只能从文字判断工具是否失败。
- **Claude 适配器把输出上限写死为 4096 Token**，也不检查是否被截断，写长文件时可能不完整。

## 学习其他 Agent 时的对比问题

1. 内部消息用中立格式，还是直接用某一家的格式？
2. 限流、超时、上下文超长时怎么处理？
3. 是否利用流式输出、prompt caching、原生 thinking 等能力？
