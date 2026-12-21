"""对应 internal/provider/openai.go"""

from __future__ import annotations

import os

from openai import OpenAI

from tiny_claw.provider import LLMProvider
from tiny_claw.schema import Message, Role, ToolCall, ToolDefinition, Usage

ZHIPU_OPENAI_BASE_URL = os.environ.get("ZHIPU_OPENAI_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/")


class OpenAIProvider(LLMProvider):
    """通用 OpenAI 兼容 Provider。

    api_key / base_url 留空时，openai SDK 会自动读取标准的
    OPENAI_API_KEY / OPENAI_BASE_URL 环境变量，适用于任何 OpenAI 兼容网关
    （如智谱等）。
    """

    def __init__(
        self,
        model: str,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def generate(
        self,
        messages: list[Message],
        available_tools: list[ToolDefinition] | None,
    ) -> Message:
        openai_msgs: list[dict] = []

        for msg in messages:
            if msg.role == Role.SYSTEM:
                openai_msgs.append({"role": "system", "content": msg.content})
            elif msg.role == Role.USER:
                if msg.tool_call_id:
                    openai_msgs.append(
                        {
                            "role": "tool",
                            "content": msg.content,
                            "tool_call_id": msg.tool_call_id,
                        }
                    )
                else:
                    openai_msgs.append({"role": "user", "content": msg.content})
            elif msg.role == Role.ASSISTANT:
                # 即使是空字符串 ""，也要发给智谱，否则会触发 1214 错误码
                ast_msg: dict = {"role": "assistant", "content": msg.content}
                if msg.tool_calls:
                    ast_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.name, "arguments": tc.arguments},
                        }
                        for tc in msg.tool_calls
                    ]
                openai_msgs.append(ast_msg)

        openai_tools = None
        if available_tools:
            openai_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool_def.name,
                        "description": tool_def.description,
                        "parameters": tool_def.input_schema,
                    },
                }
                for tool_def in available_tools
            ]

        kwargs: dict = {"model": self.model, "messages": openai_msgs}
        if openai_tools:
            kwargs["tools"] = openai_tools

        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"OpenAI/Zhipu API 请求失败: {e}") from e

        if not resp.choices:
            raise RuntimeError("API 返回了空的 Choices")

        choice = resp.choices[0].message
        result_msg = Message(role=Role.ASSISTANT, content=choice.content or "")

        for tc in choice.tool_calls or []:
            if tc.type == "function":
                result_msg.tool_calls.append(
                    ToolCall(id=tc.id, name=tc.function.name, arguments=tc.function.arguments)
                )

        # 【新增】提取 Usage 信息
        usage = resp.usage
        if usage is not None and (usage.prompt_tokens > 0 or usage.completion_tokens > 0):
            result_msg.usage = Usage(
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
            )

        return result_msg


class ZhipuOpenAIProvider(OpenAIProvider):
    def __init__(self, model: str) -> None:
        api_key = os.environ.get("ZHIPU_API_KEY")
        if not api_key:
            raise RuntimeError("请设置 ZHIPU_API_KEY 环境变量")
        super().__init__(model, api_key=api_key, base_url=ZHIPU_OPENAI_BASE_URL)
