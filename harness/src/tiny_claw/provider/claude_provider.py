"""对应 internal/provider/claude.go"""

from __future__ import annotations

import json
import os

from anthropic import Anthropic

from tiny_claw.provider import LLMProvider
from tiny_claw.schema import Message, Role, ToolCall, ToolDefinition, Usage

ZHIPU_ANTHROPIC_BASE_URL = os.environ.get("ZHIPU_ANTHROPIC_BASE_URL", "https://open.bigmodel.cn/api/anthropic")


class ZhipuClaudeProvider(LLMProvider):
    def __init__(self, model: str) -> None:
        api_key = os.environ.get("ZHIPU_API_KEY")
        if not api_key:
            raise RuntimeError("请设置 ZHIPU_API_KEY 环境变量")
        self.client = Anthropic(api_key=api_key, base_url=ZHIPU_ANTHROPIC_BASE_URL)
        self.model = model

    def generate(
        self,
        messages: list[Message],
        available_tools: list[ToolDefinition] | None,
    ) -> Message:
        anthropic_msgs: list[dict] = []
        system_prompt = ""

        for msg in messages:
            if msg.role == Role.SYSTEM:
                system_prompt = msg.content
            elif msg.role == Role.USER:
                if msg.tool_call_id:
                    anthropic_msgs.append(
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "tool_result",
                                    "tool_use_id": msg.tool_call_id,
                                    "content": msg.content,
                                    "is_error": False,
                                }
                            ],
                        }
                    )
                else:
                    anthropic_msgs.append(
                        {"role": "user", "content": [{"type": "text", "text": msg.content}]}
                    )
            elif msg.role == Role.ASSISTANT:
                # 即使 content 是空字符串，也要填充一个空的 text block，否则会触发 1214 错误
                blocks: list[dict] = [{"type": "text", "text": msg.content}]
                for tc in msg.tool_calls:
                    try:
                        input_map = json.loads(tc.arguments) if tc.arguments else {}
                    except json.JSONDecodeError:
                        input_map = {}
                    blocks.append(
                        {"type": "tool_use", "id": tc.id, "name": tc.name, "input": input_map}
                    )
                if blocks:
                    anthropic_msgs.append({"role": "assistant", "content": blocks})

        anthropic_tools = None
        if available_tools:
            anthropic_tools = []
            for tool_def in available_tools:
                schema = tool_def.input_schema or {}
                properties = schema.get("properties")
                required = schema.get("required")
                input_schema: dict = {"type": "object"}
                if properties is not None:
                    input_schema["properties"] = properties
                if required is not None:
                    input_schema["required"] = required
                anthropic_tools.append(
                    {
                        "name": tool_def.name,
                        "description": tool_def.description,
                        "input_schema": input_schema,
                    }
                )

        kwargs: dict = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": anthropic_msgs,
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools

        try:
            resp = self.client.messages.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"Claude/Zhipu API 请求失败: {e}") from e

        result_msg = Message(role=Role.ASSISTANT)

        for block in resp.content:
            if block.type == "text":
                result_msg.content += block.text
            elif block.type == "tool_use":
                result_msg.tool_calls.append(
                    ToolCall(id=block.id, name=block.name, arguments=json.dumps(block.input))
                )

        # 【新增】提取并封装 Token 消耗 (Claude 特有的 Usage 字段名)
        usage = resp.usage
        if usage is not None and (usage.input_tokens > 0 or usage.output_tokens > 0):
            result_msg.usage = Usage(
                prompt_tokens=usage.input_tokens,
                completion_tokens=usage.output_tokens,
            )

        return result_msg
