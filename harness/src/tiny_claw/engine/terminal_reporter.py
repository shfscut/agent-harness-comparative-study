"""对应 internal/engine/terminal_reporter.go"""

from __future__ import annotations

from tiny_claw.engine.reporter import Reporter

ARGS_TRUNCATE_LEN = 150


class TerminalReporter(Reporter):
    def on_thinking(self) -> None:
        print("\n[思考中...]")

    def on_tool_call(self, tool_name: str, args: str) -> None:
        display_args = args
        if len(display_args) > ARGS_TRUNCATE_LEN:
            display_args = display_args[:ARGS_TRUNCATE_LEN] + "..."
        print(f"[工具调用] {tool_name}({display_args})")

    def on_tool_result(self, tool_name: str, result: str, is_error: bool) -> None:
        status = "❌ 失败" if is_error else "✅ 成功"
        print(f"[工具结果] {tool_name} {status}: {result}")

    def on_message(self, content: str) -> None:
        print(f"\n[Agent] {content}")
