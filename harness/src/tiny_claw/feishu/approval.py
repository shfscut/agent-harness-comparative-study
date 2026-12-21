"""对应 internal/feishu/approval.go

Go 版本用一个带缓冲的 channel 挂起协程等待人工审批结果；Python 里线程没有 channel，
用 queue.Queue(maxsize=1) 达到同样的"阻塞等待一个值"效果。
"""

from __future__ import annotations

import queue
import re
import threading
from dataclasses import dataclass


@dataclass
class ApprovalResult:
    allowed: bool
    reason: str


class ApprovalManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending_tasks: dict[str, "queue.Queue[ApprovalResult]"] = {}

    def wait_for_approval(
        self, task_id: str, tool_name: str, args: str, reporter
    ) -> tuple[bool, str]:
        pending: "queue.Queue[ApprovalResult]" = queue.Queue(maxsize=1)
        with self._lock:
            self._pending_tasks[task_id] = pending

        notice_msg = (
            "⚠️ **高危操作审批请求**\n"
            "Agent 试图执行以下动作:\n"
            f"- 工具: {tool_name}\n"
            f"- 参数: {args}\n\n"
            f"任务 ID: **{task_id}**\n\n"
            f'👉 请回复 "approve {task_id}" 或 "reject {task_id}" 决定是否放行。'
        )

        if reporter is not None:
            reporter.on_message(notice_msg)
        else:
            print(f"\n\033[31m[需要审批 TaskID: {task_id}]\033[0m {notice_msg}\n")

        print(f"[Approval] 发送审批请求 (TaskID: {task_id})，线程挂起等待...")

        # 阻塞当前线程，直到 resolve_approval 从另一个线程放入结果
        result = pending.get()

        with self._lock:
            self._pending_tasks.pop(task_id, None)

        return result.allowed, result.reason

    def resolve_approval(self, task_id: str, allowed: bool, reason: str) -> None:
        with self._lock:
            pending = self._pending_tasks.get(task_id)

        if pending is not None:
            print(f"[Approval] 收到飞书审批结果 (TaskID: {task_id}, Allowed: {allowed})")
            pending.put(ApprovalResult(allowed=allowed, reason=reason))


GLOBAL_APPROVAL_MGR = ApprovalManager()

# 危险指令特征库 (模拟真实的运维黑名单)
_DANGEROUS_BASH_PATTERNS = [
    re.compile(r"rm\s+-r"),  # 级联删除
    re.compile(r"sudo\s+"),  # 提权操作
    re.compile(r"drop\s+"),  # 数据库危险命令
    re.compile(r">.*\.go"),  # 恶意覆盖源代码
    re.compile(r"nginx\s+-s"),  # 【针对第 22 讲剧本】：拦截 Nginx 服务重启或停止
    re.compile(r"systemctl\s+"),  # 拦截系统级服务管理
    re.compile(r"kill\s+"),  # 拦截杀进程操作
]


def is_dangerous_command(tool_name: str, args: str) -> bool:
    """简单的正则检查黑名单，判断该工具调用是否需要触发人类审批（ch22 局部修正）"""
    # 白名单放行：对于纯读取工具，默认 YOLO 模式，全部放行
    if tool_name == "read_file":
        return False

    # 【剧本设定】：在生产服务器的 AgentOps 场景下，修改任何文件都是高危操作！
    # 不允许 Agent 擅自使用 write_file 覆写文件，或使用 edit_file 篡改代码。
    if tool_name in ("write_file", "edit_file"):
        return True

    # 针对 bash 的高危模式匹配
    if tool_name == "bash":
        # 命中任何一条黑名单，必须挂起审批
        return any(p.search(args) for p in _DANGEROUS_BASH_PATTERNS)

    # 如果没有命中高危特征，默认放行 (例如简单的 ls -la, tail -n 50 等探测命令)
    return False
