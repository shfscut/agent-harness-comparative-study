"""对应 cmd/claw/main.go

ch21：把 Harness 包装成一个真正可用的 CLI：
    tiny-claw -prompt "你的任务描述" [-dir /path/to/workdir] [-session session_id]
"""

from __future__ import annotations

import argparse
import os
import sys
import time

from tiny_claw.context.session import GLOBAL_SESSION_MANAGER
from tiny_claw.engine.loop import AgentEngine
from tiny_claw.engine.terminal_reporter import TerminalReporter
from tiny_claw.observability.trace import export_trace_to_file, start_span
from tiny_claw.observability.tracker import CostTracker
from tiny_claw.provider import LLMProvider
from tiny_claw.provider.openai_provider import ZhipuOpenAIProvider
from tiny_claw.tools import Registry
from tiny_claw.tools.bash import BashTool
from tiny_claw.tools.edit_file import EditFileTool
from tiny_claw.tools.read_file import ReadFileTool
from tiny_claw.tools.write_file import WriteFileTool


def main() -> None:
    # 1. 命令行参数解析（与 Go flag 保持一致的单横线参数名）
    parser = argparse.ArgumentParser(prog="py-tiny-claw", add_help=True)
    parser.add_argument("-prompt", default="", help="要交给 Agent 执行的任务描述")
    parser.add_argument("-dir", default=".", help="Agent 运行的工作区目录路径 (默认为当前目录)")
    parser.add_argument("-session", default="cli_default_session", help="指定会话 ID，支持断点续传")
    args = parser.parse_args()

    if not args.prompt:
        print('用法: py-tiny-claw -prompt "你的任务描述" [-dir /path/to/workdir] [-session session_id]')
        sys.exit(1)

    # 解析工作区绝对路径
    work_dir = os.path.abspath(args.dir)

    print("==================================================")
    print("🚀 启动 py-tiny-claw CLI 引擎...")
    print(f"📁 锁定工作区: {work_dir}")
    print("==================================================")

    # 2. 初始化核心基础服务
    model_name = os.environ.get("ZHIPU_MODEL", "glm-5.3-flash")
    real_provider: LLMProvider = ZhipuOpenAIProvider(model_name)

    # 获取持久化 Session
    session = GLOBAL_SESSION_MANAGER.get_or_create(args.session, work_dir)

    # 【全息监控装配】：用 Cost Tracker 将真实大脑包裹起来
    tracked_provider = CostTracker(real_provider, model_name, session)

    # 3. 初始化工具与执行层
    registry = Registry()
    registry.register(ReadFileTool(work_dir))
    registry.register(WriteFileTool(work_dir))
    registry.register(BashTool(work_dir))
    registry.register(EditFileTool(work_dir))

    # 在 CLI 模式下，默认开启 YOLO 模式（全权信任本地执行），
    # 因此这里暂时不挂载 Feishu 审批 Middleware。

    # 4. 初始化核心引擎 (组装器内部会自动加载 Composer, Compactor, Recovery, Reminders)
    # 与 Go 保持一致：enable_thinking=False，plan_mode=True
    engine = AgentEngine(tracked_provider, registry, enable_thinking=False, plan_mode=True)

    # 5. 初始化终端输出器
    reporter = TerminalReporter()

    # 【全息追踪装配】：初始化链路追踪 Root Span（引擎内部的 Agent.Run 会自动挂在它下面）
    start = time.monotonic()
    root_span = None
    try:
        with start_span("CLI.TaskRun") as root_span:
            root_span.add_attribute("Prompt", args.prompt)

            print(f"\n🎯 收到任务: {args.prompt}\n")

            # 6. 发起冲锋：启动 Main Loop！（run 内部会把 Prompt 压入 Session 记忆）
            try:
                engine.run(args.prompt, session, reporter)
            except Exception as e:  # noqa: BLE001
                raise SystemExit(f"\n💥 引擎运行崩溃: {e}") from e
    finally:
        if root_span is not None:
            try:
                export_trace_to_file(root_span, work_dir, session.id)
            except OSError:
                pass

    print("\n==================================================")
    print(f"✨ 任务圆满结束。总耗时: {time.monotonic() - start:.3f}s")
    print(
        f"💰 Session 累计消耗: ¥{session.total_cost_cny:.6f} | Token: Input "
        f"{session.total_prompt_tokens}, Output {session.total_completion_tokens}"
    )
    print("==================================================")


if __name__ == "__main__":
    main()
