"""对应 internal/schema/message.go"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Role(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # 原始 JSON 字符串，对应 Go 的 json.RawMessage


@dataclass
class ToolResult:
    tool_call_id: str
    output: str
    is_error: bool = False


@dataclass
class ToolDefinition:
    name: str
    description: str
    input_schema: dict


@dataclass
class Usage:
    """记录了单次大模型 API 调用的 Token 消耗"""

    prompt_tokens: int = 0  # 输入的 Token 数量
    completion_tokens: int = 0  # 产生的 Token 数量


@dataclass
class Message:
    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    # 【新增】如果这是大模型 (Assistant) 的回复，此字段存放本次调用的 Token 消耗
    usage: Usage | None = None
