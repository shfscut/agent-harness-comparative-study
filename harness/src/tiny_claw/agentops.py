"""对应 cmd/agentops/main.go

AgentOps 飞书服务端：Agent 作为运维机器人驻守在 workspace（模拟线上环境），
所有写文件 / 改文件 / 重启服务类命令都会被安全 Middleware 拦下，向发起请求的群聊发审批请求。

与 ch16 的 main.py 一样，Go 借助官方 Lark SDK 的 httpserverext 把事件分发器包装成 HandlerFunc；
Python 用标准库 ThreadingHTTPServer 手工解析 webhook JSON（省略签名校验，见 feishu/bot.py 顶部说明）。
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tiny_claw.context.session import Session
from tiny_claw.engine.loop import AgentEngine
from tiny_claw.feishu.approval import GLOBAL_APPROVAL_MGR, is_dangerous_command
from tiny_claw.feishu.bot import FeishuBot, FeishuReporter, reporter_from_context
from tiny_claw.observability.tracker import CostTracker
from tiny_claw.provider.openai_provider import ZhipuOpenAIProvider
from tiny_claw.schema import ToolCall
from tiny_claw.tools import Registry
from tiny_claw.tools.bash import BashTool
from tiny_claw.tools.edit_file import EditFileTool
from tiny_claw.tools.read_file import ReadFileTool
from tiny_claw.tools.write_file import WriteFileTool

PORT = 48080


def _make_webhook_handler(bot: FeishuBot) -> type[BaseHTTPRequestHandler]:
    class WebhookHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:  # noqa: A002
            pass  # 关闭默认的访问日志，交给业务日志自己打印

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/webhook/event":
                self.send_response(404)
                self.end_headers()
                return

            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""

            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                body = {}

            # 飞书事件订阅的 URL 校验请求：原样回传 challenge
            if body.get("type") == "url_verification":
                self._reply_json({"challenge": body.get("challenge", "")})
                return

            event = body.get("event", {})
            message = event.get("message", {})
            chat_id = message.get("chat_id", "")
            content_raw = message.get("content", "")

            try:
                text = json.loads(content_raw).get("text", content_raw)
            except (json.JSONDecodeError, AttributeError):
                text = content_raw

            if chat_id and text:
                print(f"[Feishu] 收到会话 {chat_id} 消息: {text}")
                bot.handle_event(chat_id, text)

            self._reply_json({})

        def _reply_json(self, payload: dict) -> None:
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return WebhookHandler


def main() -> None:
    print("🚀 正在启动 py-tiny-claw AgentOps 飞书服务端...")

    app_id = os.environ.get("FEISHU_APP_ID")
    app_secret = os.environ.get("FEISHU_APP_SECRET")
    if not os.environ.get("ZHIPU_API_KEY") or not app_id or not app_secret:
        raise SystemExit("❌ 请先导出 ZHIPU_API_KEY 和 飞书相关的环境变量")

    # 1. 设定监控的物理工作区
    work_dir = os.path.join(os.getcwd(), "workspace")
    os.makedirs(work_dir, exist_ok=True)

    # 2. 初始化底层大脑与注册表
    model_name = os.environ.get("ZHIPU_MODEL", "glm-5.3-flash")
    llm_provider = ZhipuOpenAIProvider(model_name)

    registry = Registry()
    registry.register(ReadFileTool(work_dir))
    registry.register(WriteFileTool(work_dir))
    registry.register(EditFileTool(work_dir))
    registry.register(BashTool(work_dir))  # 必备的运维工具

    # 3. 【核心防御】：注入安全拦截 Middleware
    def security_middleware(call: ToolCall) -> tuple[bool, str]:
        args_str = call.arguments

        # 检查是否命中危险命令黑名单
        if is_dangerous_command(call.name, args_str):
            task_id = call.id
            print(f"[Middleware] 拦截到高危操作: {call.name}，触发飞书审批挂起...")

            # 【驾驭魔术】：从上下文中优雅地取出专属于发起该请求群聊的 Reporter！
            current_reporter = reporter_from_context()
            if not isinstance(current_reporter, FeishuReporter):
                current_reporter = None

            # 当前线程死死挂起，向飞书发送审批请求，等待人类决定
            allowed, reason = GLOBAL_APPROVAL_MGR.wait_for_approval(
                task_id, call.name, args_str, current_reporter
            )

            if not allowed:
                return False, reason  # 拒绝，将理由作为 ToolResult 喂回给大模型
            return True, ""  # 同意，放行底层物理执行

        # 普通读取命令，YOLO 放行
        return True, ""

    registry.use(security_middleware)
    print("🛡️ 安全防御 Middleware 已挂载。")

    # 4. 动态 Factory 组装器：保证高并发调用的物理独立性与账单准确追踪
    def engine_factory(session: Session) -> AgentEngine:
        # 让 Tracker 绑定当前特定用户的 Session 账本
        tracked_provider = CostTracker(llm_provider, model_name, session)
        # 返回一个新组装的 Engine 实例
        return AgentEngine(tracked_provider, registry, enable_thinking=False, plan_mode=False)

    # 5. 初始化飞书 Bot 调度中心
    bot = FeishuBot(app_id, app_secret, engine_factory, work_dir)

    # 6. 注册 Webhook 路由并启动 HTTP Server
    server = ThreadingHTTPServer(("", PORT), _make_webhook_handler(bot))
    print(f"📡 Webhook 服务已启动，正在监听端口 :{PORT}...")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
