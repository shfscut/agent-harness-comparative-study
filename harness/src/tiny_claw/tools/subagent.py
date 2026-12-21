"""对应 internal/tools/subagent.go"""

from __future__ import annotations

import json
from typing import Any, Protocol

from tiny_claw.schema import ToolDefinition
from tiny_claw.tools import BaseTool, Registry


class AgentRunner(Protocol):
    """引擎向外部工具暴露的特定执行能力接口（对应 Go 的 AgentRunner）。

    用 Protocol 做结构化类型，避免 tools 包反向 import engine 包造成循环依赖。
    """

    def run_sub(self, task_prompt: str, read_only_registry: Registry, reporter: Any) -> str: ...


class SubagentTool(BaseTool):
    def __init__(self, runner: AgentRunner, read_only_registry: Registry, reporter: Any) -> None:
        self.runner = runner
        self.read_only_registry = read_only_registry
        self.reporter = reporter  # 与 Go 一致，用 Any 规避包依赖

    @property
    def name(self) -> str:
        return "spawn_subagent"

    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=(
                "派出一个专门用于深度探索（Exploration）的子智能体。当你需要阅读大量代码、跨文件查找逻辑时请调用此工具。"
                "它在探索完毕后，会给你返回一份极度精炼的摘要报告。"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "task_prompt": {
                        "type": "string",
                        "description": "给子智能体下达的明确探索指令。",
                    },
                },
                "required": ["task_prompt"],
            },
        )

    def execute(self, args: str) -> str:
        try:
            input_data = json.loads(args)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"解析参数失败: {e}") from e

        task_prompt = input_data["task_prompt"]
        print(f"[Subagent] 🚀 主 Agent 发起委派！正在拉起探路者: [{task_prompt}]...")

        # 将工具持有的 reporter 透传下去
        try:
            summary = self.runner.run_sub(task_prompt, self.read_only_registry, self.reporter)
        except Exception as e:  # noqa: BLE001
            # 与 Go 一致：子智能体失败不作为工具错误，而是把错误文本作为正常输出返回给主 Agent
            return f"子智能体执行失败: {e}"

        print("[Subagent] ✅ 子智能体任务结束。报告返回给主干...")
        return f"【子智能体探索报告】:\n{summary}"
