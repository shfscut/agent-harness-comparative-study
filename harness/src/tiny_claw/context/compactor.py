"""对应 internal/context/compactor.go"""

from __future__ import annotations

import dataclasses

from tiny_claw.schema import Message, Role

COLLAPSE_THRESHOLD = 200
MAX_KEEP_LEN = 1000
HEAD_LEN = 500
TAIL_LEN = 500


class Compactor:
    def __init__(self, max_chars: int, retain_last_msgs: int) -> None:
        self.max_chars = max_chars
        self.retain_last_msgs = retain_last_msgs

    def compact(self, messages: list[Message]) -> list[Message]:
        if estimate_length(messages) <= self.max_chars:
            return messages

        protect_from = max(0, len(messages) - self.retain_last_msgs)
        result: list[Message] = []

        for i, msg in enumerate(messages):
            if i >= protect_from:
                result.append(msg)
                continue

            is_tool_observation = msg.role == Role.USER and bool(msg.tool_call_id)
            is_assistant_thinking = msg.role == Role.ASSISTANT and bool(msg.content)

            if is_tool_observation or is_assistant_thinking:
                if len(msg.content) > COLLAPSE_THRESHOLD:
                    result.append(dataclasses.replace(msg, content=_collapse(msg.content)))
                    continue

            result.append(msg)

        return result


def _collapse(content: str) -> str:
    if len(content) <= MAX_KEEP_LEN:
        return content

    head = content[:HEAD_LEN]
    tail = content[-TAIL_LEN:]
    omitted = len(content) - HEAD_LEN - TAIL_LEN
    return f"{head}\n\n...[内容过长，中间 {omitted} 字符已被系统压缩省略]...\n\n{tail}"


def estimate_length(messages: list[Message]) -> int:
    total = 0
    for msg in messages:
        total += len(msg.content)
        for tc in msg.tool_calls:
            total += len(tc.arguments)
    return total
