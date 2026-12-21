"""对应 internal/engine/reminder.go"""

from __future__ import annotations

import hashlib

from tiny_claw.schema import Message, Role, ToolCall, ToolResult

FAILURE_THRESHOLD = 3

NUDGE_MESSAGE = """[系统监控提醒]: 检测到你对同一个操作("{tool_name}"，相同参数)已连续失败 {count} 次。

请立即停止重复相同的尝试，并从以下几种方式中选择一种：
1. 换一种完全不同的思路或方法来解决这个问题；
2. 使用 bash 工具先探查现场(如 ls、cat、pwd)，确认你的假设是否正确；
3. 如果确实无法自行解决，向用户说明情况并请求人工帮助。

不要再次使用完全相同的参数重试这个操作。"""


class ReminderInjector:
    def __init__(self) -> None:
        self._consecutive_failures: dict[str, int] = {}

    def check_and_inject(self, last_tool_call: ToolCall | None, last_tool_result: ToolResult | None) -> Message | None:
        if last_tool_call is None or last_tool_result is None:
            return None

        fingerprint = _generate_fingerprint(last_tool_call.name, last_tool_call.arguments)

        if not last_tool_result.is_error:
            self._consecutive_failures.pop(fingerprint, None)
            return None

        count = self._consecutive_failures.get(fingerprint, 0) + 1
        self._consecutive_failures[fingerprint] = count

        if count >= FAILURE_THRESHOLD:
            nudge = NUDGE_MESSAGE.format(tool_name=last_tool_call.name, count=count)
            return Message(role=Role.USER, content=nudge)

        return None


def _generate_fingerprint(tool_name: str, arguments: str) -> str:
    digest = hashlib.md5(f"{tool_name}:{arguments}".encode("utf-8")).hexdigest()
    return digest
