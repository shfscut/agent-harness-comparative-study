"""对应 internal/tools/read_file.go"""

from __future__ import annotations

import json
import os

from tiny_claw.schema import ToolDefinition
from tiny_claw.tools import BaseTool

MAX_LEN = 8000


class ReadFileTool(BaseTool):
    def __init__(self, work_dir: str) -> None:
        self.work_dir = work_dir

    @property
    def name(self) -> str:
        return "read_file"

    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description="读取指定路径的文件内容。请提供相对工作区的路径。",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "要读取的文件路径，如 cmd/claw/main.go",
                    },
                },
                "required": ["path"],
            },
        )

    def execute(self, args: str) -> str:
        try:
            input_data = json.loads(args)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"参数解析失败: {e}") from e

        full_path = os.path.join(self.work_dir, input_data["path"])

        try:
            with open(full_path, encoding="utf-8") as f:
                content = f.read()
        except OSError as e:
            raise RuntimeError(f"打开文件失败: {e}") from e

        if len(content) > MAX_LEN:
            return f"{content[:MAX_LEN]}\n\n...[由于内容过长，已被系统截断至前 {MAX_LEN} 字节]..."

        return content
