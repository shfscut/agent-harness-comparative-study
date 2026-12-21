"""对应 internal/feishu/bot.go

简化说明：Go 版本使用官方 Lark SDK (github.com/larksuite/oapi-sdk-go/v3) 处理事件订阅、
签名校验与加解密。为了便于理解核心逻辑，这里用 requests 直接调用飞书开放平台的 REST API，
省略了事件回调的签名验证/加密解密。生产环境请使用官方 SDK 以保证安全性。

ch22 变化：
1. 不再"一个 Bot 绑定一个 Engine + 一个 Session"，而是通过 AgentEngineFactory，
   每收到一条消息就按 chat_id 取出物理隔离的 Session，并动态组装一个挂好专属 CostTracker 的新引擎；
2. 去掉 bot.reporter 这个共享字段（并发群聊时会互相覆盖），改为把每个请求专属的 Reporter
   塞进"上下文"：Go 用 context.WithValue，Python 用 contextvars.ContextVar。
   引擎并发执行工具时会 copy_context，所以 Registry 里的 Middleware 能取到发起请求的那个群的 Reporter。
"""

from __future__ import annotations

import contextvars
import threading
import time
from typing import Callable

import requests

from tiny_claw.context.session import GLOBAL_SESSION_MANAGER, Session
from tiny_claw.engine.loop import AgentEngine
from tiny_claw.engine.reporter import Reporter
from tiny_claw.feishu.approval import GLOBAL_APPROVAL_MGR

FEISHU_HOST = "https://open.feishu.cn"

# ==========================================
# 1. Context 传递机制：解决并发 Reporter 的提取
# ==========================================

# 对应 Go 的 reporterKey{}：上下文中存放 Reporter 的专属键
_reporter_var: contextvars.ContextVar[Reporter | None] = contextvars.ContextVar(
    "tiny_claw_reporter", default=None
)


def context_with_reporter(r: Reporter) -> contextvars.Token:
    """将专属的 Reporter 封入当前上下文（当前线程的 contextvars）"""
    return _reporter_var.set(r)


def reporter_from_context() -> Reporter | None:
    """供底层的 Middleware 提取专属的 Reporter 发送审批卡片"""
    return _reporter_var.get()


# ==========================================
# 2. 飞书 Bot 核心调度器
# ==========================================

# 允许每次收到消息时，根据 Session 动态创建引擎
AgentEngineFactory = Callable[[Session], AgentEngine]


class FeishuReporter(Reporter):
    """把 Agent 的思考/工具调用/结果/最终消息，格式化后发回飞书聊天。"""

    def __init__(self, tenant_access_token: str, chat_id: str) -> None:
        self.tenant_access_token = tenant_access_token
        self.chat_id = chat_id

    def _send(self, text: str) -> None:
        url = f"{FEISHU_HOST}/open-apis/im/v1/messages?receive_id_type=chat_id"
        headers = {
            "Authorization": f"Bearer {self.tenant_access_token}",
            "Content-Type": "application/json; charset=utf-8",
        }
        payload = {
            "receive_id": self.chat_id,
            "msg_type": "text",
            "content": _text_content(text),
        }
        try:
            requests.post(url, headers=headers, json=payload, timeout=10)
        except requests.RequestException as e:
            print(f"[FeishuReporter] 发送消息失败: {e}")

    def on_thinking(self) -> None:
        self._send("🤔 模型正在慢思考 (Thinking)...")

    def on_tool_call(self, tool_name: str, args: str) -> None:
        self._send(f"🛠️ **正在执行工具**：`{tool_name}`\n参数：`{args}`")

    def on_tool_result(self, tool_name: str, result: str, is_error: bool) -> None:
        if is_error:
            self._send(f"⚠️ **执行报错** ({tool_name})：\n{result}")
        else:
            self._send(f"✅ **执行成功** ({tool_name})")

    def on_message(self, content: str) -> None:
        self._send(content)


def _text_content(text: str) -> str:
    import json

    return json.dumps({"text": text}, ensure_ascii=False)


class FeishuBot:
    """飞书 Bot 调度中心（对应 Go 的 NewFeishuBotWithFactory(factory, workDir)）。"""

    def __init__(
        self, app_id: str, app_secret: str, factory: AgentEngineFactory, work_dir: str
    ) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self.work_dir = work_dir  # 保存从入口传来的工作区路径
        self.factory = factory  # 替换掉原来的单一 engine 引用

        self._token_lock = threading.Lock()
        self._tenant_access_token = ""
        self._token_expire_at = 0.0

    def _get_tenant_access_token(self) -> str:
        with self._token_lock:
            if self._tenant_access_token and time.time() < self._token_expire_at:
                return self._tenant_access_token

            url = f"{FEISHU_HOST}/open-apis/auth/v3/tenant_access_token/internal"
            resp = requests.post(
                url,
                json={"app_id": self.app_id, "app_secret": self.app_secret},
                timeout=10,
            )
            data = resp.json()
            if data.get("code") != 0:
                raise RuntimeError(f"获取 tenant_access_token 失败: {data}")

            self._tenant_access_token = data["tenant_access_token"]
            self._token_expire_at = time.time() + data.get("expire", 7200) - 60
            return self._tenant_access_token

    def handle_event(self, chat_id: str, text: str) -> None:
        """收到一条飞书消息事件时调用，对应 Go 版本 OnP2MessageReceiveV1 回调的核心逻辑。"""
        text = text.strip()

        # 拦截人工审批的特殊口令，并唤醒挂起的 Registry 线程
        if text.startswith("approve "):
            task_id = text[len("approve "):].strip()
            GLOBAL_APPROVAL_MGR.resolve_approval(task_id, True, "人类管理员已批准操作")
            print(f"[Feishu] 会话 {chat_id}: ✅ 已为您批准任务 {task_id}")
            return

        if text.startswith("reject "):
            task_id = text[len("reject "):].strip()
            GLOBAL_APPROVAL_MGR.resolve_approval(
                task_id, False, "人类管理员认为该操作存在极高风险，已无情拒绝"
            )
            print(f"[Feishu] 会话 {chat_id}: 🚫 已拒绝任务 {task_id}")
            return

        # 如果是普通对话，新开一个线程去启动 Agent，防止阻塞 Webhook
        threading.Thread(target=self._handle_agent_run, args=(chat_id, text), daemon=True).start()

    def _handle_agent_run(self, chat_id: str, prompt: str) -> None:
        # 为当前并发请求实例化一个专属的 Reporter
        token = self._get_tenant_access_token()
        reporter = FeishuReporter(token, chat_id)

        # 1. 获取物理隔离的 Session（按群聊 ID 区分）
        session = GLOBAL_SESSION_MANAGER.get_or_create(chat_id, self.work_dir)

        # 2. 通过工厂模式，为当前会话生成一个挂好了专属 CostTracker 的新引擎
        engine = self.factory(session)

        # 3. 【驾驭核心】：将专属的 reporter 塞入上下文再交给引擎！
        #    这是一个新线程，contextvars 是线程独立的，不会和其他群聊互相干扰。
        context_with_reporter(reporter)

        try:
            engine.run(prompt, session, reporter)
        except Exception as e:  # noqa: BLE001
            reporter._send(f"❌ Agent 运行崩溃: {e}")
