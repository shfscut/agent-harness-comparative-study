"""对应 internal/engine/loop.go"""

from __future__ import annotations

import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from tiny_claw.context.compactor import Compactor
from tiny_claw.context.composer import PromptComposer
from tiny_claw.context.recovery import RecoveryManager
from tiny_claw.context.session import Session
from tiny_claw.engine.reminder import ReminderInjector
from tiny_claw.engine.reporter import Reporter
from tiny_claw.observability.trace import Span, export_trace_to_file, start_span
from tiny_claw.provider import LLMProvider
from tiny_claw.schema import Message, Role, ToolCall, ToolResult
from tiny_claw.tools import Registry

WORKING_MEMORY_LIMIT = 30
TOOL_RESULT_DISPLAY_TRUNCATE = 200

# 限制子智能体最多只能跑 10 个 Turn，防止它自己卡死
MAX_SUB_TURNS = 10

SUBAGENT_SYSTEM_PROMPT = """你是一个专门负责深度探索的探路者 (Explorer Subagent)。
你的任务是根据主架构师的指令，在当前工作区内仔细阅读代码、查阅日志，搜集足够的信息。

【核心纪律】
1. 你必须、且只能依靠内置工具（如 bash 的 find/grep，或 read_file）去寻找答案。绝对不允许凭空捏造或猜测！
2. 如果你没有找到确切的答案，你必须继续使用工具深入搜索。
3. 当且仅当你找到了确切的线索后，停止调用工具，直接输出一段纯文本作为你的终极汇报。主架构师会根据你的汇报来做下一步决策。"""


class AgentEngine:
    def __init__(
        self,
        provider: LLMProvider,
        registry: Registry,
        enable_thinking: bool,
        plan_mode: bool,
    ) -> None:
        self.provider = provider
        self.registry = registry
        self.enable_thinking = enable_thinking
        self.plan_mode = plan_mode
        self.compactor = Compactor(200000, 6)
        self.recovery = RecoveryManager()
        self.injector = ReminderInjector()

    def run(self, user_input: str, session: Session, reporter: Reporter | None) -> str:
        print(
            f"[Engine] 唤醒会话 [{session.id}]，锁定工作区: {session.work_dir} (PlanMode: {self.plan_mode})"
        )

        # 【埋点 1】：开启 Root Span，记录整个任务的生命周期
        root_span: Span | None = None
        # try/finally 对应 Go 的 defer：无论成功失败，都能结束根 Span 并导出 Trace 报告
        try:
            with start_span("Agent.Run") as root_span:
                root_span.add_attribute("SessionID", session.id)
                root_span.add_attribute("WorkDir", session.work_dir)
                return self._run_loop(user_input, session, reporter)
        finally:
            if root_span is not None:
                try:
                    export_trace_to_file(root_span, session.work_dir, session.id)
                except OSError as e:
                    print(f"[Tracing] 导出 Trace 失败: {e}")
                print("📊 [Tracing] 本次任务的执行回放链路已保存至工作区的 .claw/traces 目录下")

    def _run_loop(self, user_input: str, session: Session, reporter: Reporter | None) -> str:
        composer = PromptComposer(session.work_dir, self.plan_mode)
        system_prompt = composer.build()

        session.append(Message(role=Role.USER, content=user_input))

        available_tools = self.registry.get_available_tools()

        turn_count = 0
        while True:
            turn_count += 1
            # 【埋点 2】：记录单次 Turn 循环（with 块保证哪怕 return/异常也会计算耗时）
            with start_span(f"Turn-{turn_count}") as turn_span:
                final_content = self._run_turn(
                    system_prompt, available_tools, session, reporter, turn_span
                )
            if final_content is not None:
                return final_content

    def _run_turn(
        self,
        system_prompt: str,
        available_tools: list,
        session: Session,
        reporter: Reporter | None,
        turn_span: Span,
    ) -> str | None:
        """执行一个 Turn。返回 None 表示需要继续下一轮；返回字符串表示任务结束。"""
        working_memory = session.get_working_memory(WORKING_MEMORY_LIMIT)
        working_memory = self.compactor.compact(working_memory)
        session.set_history(working_memory)

        # 由于 WorkingMemory 截断可能导致首条变成了 Assistant，
        # 我们必须在它前面强行插入一条占位的 User 消息来“稳住协议”。
        # （与 Go 一致，只插入到本轮发给模型的上下文中，不写回 Session）
        if working_memory and working_memory[0].role != Role.USER:
            dummy_user = Message(
                role=Role.USER,
                content="[系统占位符] 这是为了保持上下文连贯性而注入的断点标记。请继续执行你刚才的任务。",
            )
            working_memory = [dummy_user, *working_memory]

        history = [Message(role=Role.SYSTEM, content=system_prompt), *working_memory]

        # 记录发给模型的实际上下文大小，非常有助于排查幻觉
        turn_span.add_attribute("context_message_count", len(history))

        if self.enable_thinking:
            if reporter is not None:
                reporter.on_thinking()
            # 【埋点 3】：记录 Thinking 调用
            with start_span("LLM.Thinking"):
                thinking_resp = self.provider.generate(history, None)
            if thinking_resp.content:
                session.append(Message(role=Role.ASSISTANT, content=thinking_resp.content))
                history.append(Message(role=Role.ASSISTANT, content=thinking_resp.content))

        # 【埋点 4】：记录 Action 调用
        with start_span("LLM.Action"):
            action_resp = self.provider.generate(history, available_tools)

        session.append(
            Message(
                role=Role.ASSISTANT,
                content=action_resp.content,
                tool_calls=action_resp.tool_calls,
            )
        )

        if action_resp.content and reporter is not None:
            reporter.on_message(action_resp.content)

        if not action_resp.tool_calls:
            return action_resp.content

        observation_msgs: list[Message | None] = [None] * len(action_resp.tool_calls)
        last_tool_call: ToolCall | None = None
        last_tool_result: ToolResult | None = None

        def run_one(idx: int, call: ToolCall) -> None:
            nonlocal last_tool_call, last_tool_result
            if reporter is not None:
                reporter.on_tool_call(call.name, call.arguments)

            # 此时 registry 所在的上下文带有当前 Turn 的 Span；
            # 由于是并发执行，多个工具的 Span 会平行地挂在 Turn 节点下！
            result = self.registry.execute(call)
            final_output = result.output
            if result.is_error:
                final_output = self.recovery.analyze_and_inject(call.name, result.output)

            display_output = final_output
            if len(display_output) > TOOL_RESULT_DISPLAY_TRUNCATE:
                display_output = display_output[:TOOL_RESULT_DISPLAY_TRUNCATE] + "..."
            if reporter is not None:
                reporter.on_tool_result(call.name, display_output, result.is_error)

            observation_msgs[idx] = Message(
                role=Role.USER, content=final_output, tool_call_id=call.id
            )

            if idx == 0:
                last_tool_call = call
                last_tool_result = ToolResult(
                    tool_call_id=result.tool_call_id,
                    output=final_output,
                    is_error=result.is_error,
                )

        _run_tools_concurrently(run_one, action_resp.tool_calls)

        session.append(*[msg for msg in observation_msgs if msg is not None])

        reminder_msg = self.injector.check_and_inject(last_tool_call, last_tool_result)
        if reminder_msg is not None:
            session.append(reminder_msg)

        return None

    def run_sub(self, task_prompt: str, read_only_registry: Registry, reporter: Reporter | None) -> str:
        """专为 Subagent 拉起的一次性受限循环。

        它不依赖外部 Session，打完就跑。
        Reporter：为了让用户在终端看到子智能体的工作轨迹，将主线程的 Reporter 透传进来，并打上特殊标记。
        """
        # 【核心优化】：子智能体极其容易偷懒，必须在 System Prompt 中严厉警告它必须使用工具！
        context_history: list[Message] = [
            Message(role=Role.SYSTEM, content=SUBAGENT_SYSTEM_PROMPT),
            Message(role=Role.USER, content=task_prompt),
        ]

        turn_count = 0
        while True:
            turn_count += 1
            if turn_count > MAX_SUB_TURNS:
                raise RuntimeError(
                    f"子智能体探索过于深入，超过 {MAX_SUB_TURNS} 轮被强制召回，请主 Agent 给它更明确的指令"
                )

            # 【驾驭底线】：子智能体仅能获取传入的只读工具注册表
            available_tools = read_only_registry.get_available_tools()

            compacted_context = self.compactor.compact(context_history)

            # 子任务要求急速响应，强制关闭主体的慢思考，直接预测行动
            try:
                action_resp = self.provider.generate(compacted_context, available_tools)
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"子智能体推理失败: {e}") from e

            context_history.append(action_resp)

            # 【核心退出条件】：子智能体一旦不调用工具了，说明它做好了总结汇报
            if not action_resp.tool_calls:
                return action_resp.content

            observation_msgs: list[Message | None] = [None] * len(action_resp.tool_calls)

            def run_one(idx: int, call: ToolCall) -> None:
                # 【可视化的关键】：让终端用户看到 Subagent 正在干嘛
                if reporter is not None:
                    reporter.on_tool_call(f"[Subagent] {call.name}", call.arguments)

                result = read_only_registry.execute(call)

                final_output = result.output
                if result.is_error:
                    final_output = self.recovery.analyze_and_inject(call.name, result.output)

                if reporter is not None:
                    display = final_output
                    if len(display) > TOOL_RESULT_DISPLAY_TRUNCATE:
                        display = display[:TOOL_RESULT_DISPLAY_TRUNCATE] + "... (已截断)"
                    reporter.on_tool_result(f"[Subagent] {call.name}", display, result.is_error)

                observation_msgs[idx] = Message(
                    role=Role.USER, content=final_output, tool_call_id=call.id
                )

            _run_tools_concurrently(run_one, action_resp.tool_calls)

            context_history.extend(msg for msg in observation_msgs if msg is not None)


def _run_tools_concurrently(run_one: Callable[[int, ToolCall], None], calls: list[ToolCall]) -> None:
    """并发执行本轮所有工具调用（对应 Go 的 goroutine + WaitGroup）。

    每个任务都在提交时 copy 一份当前 contextvars 上下文，使工具执行的 Span 能挂到当前父 Span 下。
    """
    with ThreadPoolExecutor(max_workers=len(calls)) as executor:
        futures = [
            executor.submit(contextvars.copy_context().run, run_one, idx, call)
            for idx, call in enumerate(calls)
        ]
        for f in futures:
            f.result()
