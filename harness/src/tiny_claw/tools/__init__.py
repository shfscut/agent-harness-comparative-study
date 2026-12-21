"""对应 internal/tools/registry.go"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

from tiny_claw.observability.trace import start_span
from tiny_claw.schema import ToolCall, ToolDefinition, ToolResult

# 对应 Go 的 MiddlewareFunc：接收 ToolCall，返回 (是否放行, 拦截理由)
MiddlewareFunc = Callable[[ToolCall], tuple[bool, str]]


class BaseTool(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def definition(self) -> ToolDefinition:
        raise NotImplementedError

    @abstractmethod
    def execute(self, args: str) -> str:
        """执行工具。参数是原始 JSON 字符串；失败时应抛出异常。"""
        raise NotImplementedError


class Registry:
    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}
        self._middlewares: list[MiddlewareFunc] = []

    def register(self, tool: BaseTool) -> None:
        if tool.name in self._tools:
            print(f"[Warning] 工具 '{tool.name}' 已经被注册，将被覆盖。")
        self._tools[tool.name] = tool
        print(f"[Registry] 成功挂载工具: {tool.name}")

    def use(self, mw: MiddlewareFunc) -> None:
        """挂载全局 Middleware，会在 execute 真正调用工具前按注册顺序依次执行。"""
        self._middlewares.append(mw)

    def get_available_tools(self) -> list[ToolDefinition]:
        return [tool.definition() for tool in self._tools.values()]

    def execute(self, call: ToolCall) -> ToolResult:
        # 【埋点 5】：开启工具执行的 Span（with 块保证无论成功失败都会结束）
        with start_span("Tool.Execute") as span:
            span.add_attribute("tool_name", call.name)
            # 将 JSON 参数存入以备调试
            span.add_attribute("arguments", call.arguments)

            # 1. 路由查找
            tool = self._tools.get(call.name)
            if tool is None:
                return ToolResult(
                    tool_call_id=call.id,
                    output=f"Error: 系统中不存在名为 '{call.name}' 的工具。",
                    is_error=True,
                )

            # 2. 【核心防御】在执行底层逻辑前，依次运行所有的 Middleware
            for mw in self._middlewares:
                allowed, reason = mw(call)
                if not allowed:
                    print(f"[Registry] ⚠️ 工具 {call.name} 被 Middleware 拦截: {reason}")
                    span.add_attribute("intercepted", True)
                    span.add_attribute("reject_reason", reason)
                    return ToolResult(
                        tool_call_id=call.id,
                        output=f"执行被系统拦截。原因: {reason}",
                        is_error=True,  # 必须返回 Error，强制大模型阅读拒绝理由
                    )

            # 3. 执行工具逻辑（如果所有 Middleware 都放行了）
            try:
                output = tool.execute(call.arguments)
            except Exception as e:  # noqa: BLE001
                return ToolResult(
                    tool_call_id=call.id,
                    output=f"Error executing {call.name}: {e}",
                    is_error=True,
                )

            # 只截取输出的前 100 字符放入 Trace，防止 Trace 文件过度膨胀
            span.add_attribute("output_preview", _truncate(output, 100))

            return ToolResult(tool_call_id=call.id, output=output, is_error=False)


def _truncate(s: str, max_len: int) -> str:
    if len(s) > max_len:
        return s[:max_len] + "..."
    return s
