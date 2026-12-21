"""对应 internal/provider/interface.go"""

from __future__ import annotations

from abc import ABC, abstractmethod

from tiny_claw.schema import Message, ToolDefinition


class LLMProvider(ABC):
    """统一的大模型交互接口"""

    @abstractmethod
    def generate(
        self,
        messages: list[Message],
        available_tools: list[ToolDefinition] | None,
    ) -> Message:
        """接收当前上下文历史与可用工具列表，返回模型响应"""
        raise NotImplementedError
