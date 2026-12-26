"""对应 internal/tools/bash.go"""

from __future__ import annotations

import json
import subprocess

from tiny_claw.schema import ToolDefinition
from tiny_claw.tools import BaseTool

TIMEOUT_SECONDS = 30
MAX_LEN = 8000


class BashTool(BaseTool):
    def __init__(self, work_dir: str) -> None:
        self.work_dir = work_dir

    @property
    def name(self) -> str:
        return "bash"

    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description="在当前工作区执行任意的 bash 命令。支持链式命令(如 &&)。返回标准输出(stdout)和标准错误(stderr)。",
            input_schema={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的 bash 命令"},
                },
                "required": ["command"],
            },
        )

    def execute(self, args: str) -> str:
        try:
            input_data = json.loads(args)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"参数解析失败: {e}") from e

        command = input_data["command"]

        try:
            proc = subprocess.run(
                ["bash", "-c", command],
                cwd=self.work_dir,
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as e:
            # 即使 text=True，TimeoutExpired 里的输出也可能是 bytes，需要先解码
            partial = _to_text(e.stdout) + _to_text(e.stderr)
            return f"{partial}\n[警告: 命令执行超时({TIMEOUT_SECONDS}s)，已被系统强制终止。]"

        output_str = proc.stdout + proc.stderr

        if proc.returncode != 0:
            return f"执行报错: exit status {proc.returncode}\n输出:\n{output_str}"

        if output_str == "":
            return "命令执行成功，无终端输出。"

        if len(output_str) > MAX_LEN:
            return f"{output_str[:MAX_LEN]}\n\n...[终端输出过长，已截断至前 {MAX_LEN} 字节]..."

        return output_str


def _to_text(data: str | bytes | None) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
