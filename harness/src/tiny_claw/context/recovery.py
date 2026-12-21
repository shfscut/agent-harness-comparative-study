"""对应 internal/context/recovery.go"""

from __future__ import annotations


class RecoveryManager:
    """针对常见工具错误，注入可执行的中文修复建议。"""

    def analyze_and_inject(self, tool_name: str, raw_error: str) -> str:
        hint = ""

        if tool_name == "edit_file":
            if "匹配到了" in raw_error and "处" in raw_error:
                hint = "请提供更长、更独特的 old_text 上下文(比如多包含几行相邻代码)，以确保只能唯一匹配到一处。"
            elif "未找到 old_text" in raw_error or "找不到该代码片段" in raw_error:
                hint = "old_text 与文件内容不完全一致。建议先用 read_file 重新读取该文件的最新内容，再复制真实存在的文本进行编辑。"
        elif tool_name == "read_file":
            lowered = raw_error.lower()
            if "no such file" in lowered or "cannot find" in lowered:
                hint = "文件路径不存在。请检查路径拼写，或先用 bash 工具执行 ls / find 确认文件的真实位置。"
        elif tool_name == "write_file":
            lowered = raw_error.lower()
            if "permission denied" in lowered:
                hint = "没有写入权限，请检查目标路径是否在工作区之外，或改用其他路径。"
        elif tool_name == "bash":
            lowered = raw_error.lower()
            if "command not found" in lowered:
                hint = "命令不存在，请确认命令名是否拼写正确，或该工具是否已在环境中安装。"
            elif "permission denied" in lowered:
                hint = "权限不足，请检查文件权限或改用有权限的路径执行。"

        if hint:
            return f"{raw_error}\n\n[系统救援指南]: {hint}"

        return raw_error
