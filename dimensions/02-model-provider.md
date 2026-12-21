# 维度 2：模型适配层（Provider）

> 对应课程：04｜大脑接入：抽象 Provider 接口，适配 Claude 与 OpenAI 兼容大模型
> 课程代码：`ch04/…/provider/`；最终版：[`harness/src/tiny_claw/provider/`](../harness/src/tiny_claw/provider)、[`schema.py`](../harness/src/tiny_claw/schema.py)

## 一句话结论

**内部只有一套中立的消息格式，每家协议写一个适配器负责双向翻译；Engine 只依赖 `generate(messages, tools) -> Message` 这一个方法。**

## 课程的做法

### 1. 极简接口

```python
class LLMProvider(ABC):
    def generate(self, messages: list[Message], available_tools: list[ToolDefinition] | None) -> Message: ...
```

- 只有一个同步方法，没有流式输出，也没有其他配置项。
- `available_tools=None` 有特殊含义：不给模型工具。第 3 讲的 Thinking 阶段就是靠这个实现的。

### 2. 中立的内部 Schema（`schema.py`）

```python
Role = SYSTEM | USER | ASSISTANT          # 只有三种角色，没有单独的 TOOL 角色
Message(role, content: str, tool_calls: list[ToolCall], tool_call_id: str | None)
ToolCall(id, name, arguments: str)        # arguments 保留原始 JSON 字符串
ToolDefinition(name, description, input_schema: dict)   # JSON Schema
```

- 工具结果 = `USER` 消息 + `tool_call_id`。由适配器决定把它翻译成什么。
- `content` 只是纯文本，不支持多模态（图片、文档等 block）。

### 3. 两个适配器

| 关注点 | Claude 协议（`claude_provider.py`） | OpenAI 兼容（`openai_provider.py`） |
|---|---|---|
| System Prompt | 从消息中取出，放进顶层 `system` 参数 | 保留为 `role=system` 消息 |
| 工具结果 | `user` 消息里的 `tool_result` block | `role=tool` 消息 |
| 模型的工具调用 | `tool_use` block（`input` 是 dict，需要 json.loads 和 dumps） | `tool_calls[].function.arguments`（JSON 字符串直接透传） |
| 工具定义 | `input_schema` | `{"type":"function","function":{parameters}}` |
| 其他 | `max_tokens=4096` 写死 | 取 `choices[0]` |

- 用的模型是智谱 GLM，它同时提供 OpenAI 和 Anthropic 两种兼容端点，所以同一个模型可以从两种协议进入。
- 最终版新增了 `Usage`（prompt / completion tokens），供第 18 讲的成本追踪使用。

## 从代码里能看到的取舍和局限

- **有意保持极简**：没有流式输出、没有重试和退避、不处理 `stop_reason`、不保存原生 thinking block、不做 prompt caching。
- Claude 适配器把 `tool_result.is_error` 固定写成 `False`，因为内部 Message 没有携带错误标记，只能依靠错误文本本身让模型知道出错了。
- 只保留了最后一条 system 消息。
- 输出 token 上限写死在代码里，长文件写入可能会被截断。

## 学习其他 Agent 时的对比问题

1. **内部消息模型**：用自定义的中立格式，还是直接用某一家的格式（很多 agent 以 Anthropic 或 OpenAI 格式为准）？有没有用 LiteLLM、Vercel AI SDK 这类统一层？
2. **多模态**：消息 content 是纯字符串还是 block 列表？能否传图片、PDF？
3. **流式输出**：是否流式？工具调用参数是否支持流式解析？UI 怎么展示？
4. **健壮性**：限流、超时、5xx 怎么重试？上下文超长报错后会不会自动触发压缩？
5. **原生能力**：是否使用 extended thinking、reasoning effort、prompt caching、并行工具调用开关、`tool_choice`？
6. **成本和用量**：usage 从哪里获取，在哪一层统计？
7. **模型路由**：主 agent、子 agent、压缩摘要是否使用不同的模型（大小模型搭配）？
