"""对应 internal/context/session.go"""

from __future__ import annotations

import threading
from datetime import datetime

from tiny_claw.schema import Message, Role


class Session:
    def __init__(self, session_id: str, work_dir: str) -> None:
        self.id = session_id
        self.work_dir = work_dir
        self.created_at = datetime.now()
        self.updated_at = datetime.now()
        self._history: list[Message] = []

        # 【新增】用于统计该 Session 累计消耗的资源
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.total_cost_cny = 0.0
        self._lock = threading.RLock()

    def append(self, *messages: Message) -> None:
        with self._lock:
            self._history.extend(messages)
            self.updated_at = datetime.now()

    def set_history(self, messages: list[Message]) -> None:
        with self._lock:
            self._history = list(messages)
            self.updated_at = datetime.now()

    def get_working_memory(self, limit: int) -> list[Message]:
        """返回最近 limit 条消息的拷贝，并剔除开头孤立的工具结果消息(其对应的 tool_use 已被裁剪掉)。"""
        with self._lock:
            if limit <= 0 or limit >= len(self._history):
                window = list(self._history)
            else:
                window = list(self._history[-limit:])

        start = 0
        while start < len(window) and window[start].role == Role.USER and window[start].tool_call_id:
            start += 1

        return window[start:]

    def record_usage(self, prompt: int, completion: int, cost: float) -> None:
        """给外部 Tracker 调用的辅助方法，用于累加账单"""
        with self._lock:
            self.total_prompt_tokens += prompt
            self.total_completion_tokens += completion
            self.total_cost_cny += cost


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = threading.RLock()

    def get_or_create(self, session_id: str, work_dir: str) -> Session:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                session = Session(session_id, work_dir)
                self._sessions[session_id] = session
            return session


GLOBAL_SESSION_MANAGER = SessionManager()
