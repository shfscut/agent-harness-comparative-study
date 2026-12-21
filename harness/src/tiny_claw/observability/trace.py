"""对应 internal/observability/trace.go

Go 借助 context.Context 层层传递"当前父 Span"；Python 用 contextvars.ContextVar 达到同样效果。
注意：线程池里的工作线程不会自动继承调用方的 contextvars，因此并发执行工具时需要用
contextvars.copy_context().run(...) 把当前上下文（即当前 Turn 的 Span）带进子线程，
这样多个并发工具的 Span 才会平行地挂在同一个 Turn 节点下。
"""

from __future__ import annotations

import contextvars
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

# 对应 Go 的 traceKey{}：Context 中存放当前 Span 的专属 Key
_current_span: contextvars.ContextVar["Span | None"] = contextvars.ContextVar(
    "tiny_claw_current_span", default=None
)


class Span:
    """链路追踪中的一个时间跨度和操作节点"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.start_time = datetime.now().astimezone()
        self.end_time: datetime | None = None
        self.duration_ms = 0
        self.attributes: dict[str, Any] = {}  # 存放元数据 (如消耗的 Token, 执行的命令)
        self.children: list[Span] = []  # 子跨度
        self._start_mono = time.monotonic()
        self._lock = threading.Lock()  # 保护 children / attributes 的并发写入

    def end_span(self) -> None:
        """结束跨度，计算耗时"""
        self.end_time = datetime.now().astimezone()
        self.duration_ms = int((time.monotonic() - self._start_mono) * 1000)

    def add_attribute(self, key: str, value: Any) -> None:
        """为当前 Span 记录关键的元数据"""
        with self._lock:
            self.attributes[key] = value

    def _add_child(self, child: Span) -> None:
        with self._lock:
            self.children.append(child)

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "name": self.name,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_ms": self.duration_ms,
        }
        # 与 Go 的 omitempty 保持一致
        if self.attributes:
            data["attributes"] = self.attributes
        if self.children:
            data["children"] = [c.to_dict() for c in self.children]
        return data


@contextmanager
def start_span(name: str) -> Iterator[Span]:
    """开启一个新的追踪跨度，并将其设为当前上下文的父节点。

    对应 Go 的 StartSpan + defer span.EndSpan()：离开 with 块时自动结束 Span，
    并把"当前 Span"恢复为父节点。
    """
    span = Span(name)

    # 从上下文中尝试获取父 Span
    parent = _current_span.get()
    if parent is not None:
        parent._add_child(span)

    # 将当前新创建的 Span 作为最新的父节点
    token = _current_span.set(span)
    try:
        yield span
    finally:
        span.end_span()
        _current_span.reset(token)


def export_trace_to_file(root_span: Span, work_dir: str, session_id: str) -> str:
    """当整个根 Span 结束时，将其序列化并保存为本地 JSON 文件"""
    trace_dir = os.path.join(work_dir, ".claw", "traces")
    os.makedirs(trace_dir, exist_ok=True)

    # 使用纳秒时间戳避免同一秒内多次运行导致文件碰撞
    filename = os.path.join(trace_dir, f"trace_{session_id}_{time.time_ns()}.json")

    # 美化输出 JSON，便于人类和工具阅读
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(root_span.to_dict(), f, ensure_ascii=False, indent=2)
    return filename
