"""对应 internal/engine/reporter.go"""

from __future__ import annotations

from abc import ABC, abstractmethod


class Reporter(ABC):
    """可插拔的输出接口，用于观测 Agent 的思考、工具调用、工具结果与最终回复。"""

    @abstractmethod
    def on_thinking(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def on_tool_call(self, tool_name: str, args: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def on_tool_result(self, tool_name: str, result: str, is_error: bool) -> None:
        raise NotImplementedError

    @abstractmethod
    def on_message(self, content: str) -> None:
        raise NotImplementedError
