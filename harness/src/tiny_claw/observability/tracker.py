"""对应 internal/observability/tracker.go

CostTracker 是一个 Provider 装饰器：它自己也实现 LLMProvider 接口，
把真实的 Provider 包裹起来，在每次调用前后统计耗时、Token 与费用，Engine 对此毫不知情。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from tiny_claw.context.session import Session
from tiny_claw.provider import LLMProvider
from tiny_claw.schema import Message, ToolDefinition


@dataclass(frozen=True)
class Price:
    input_price: float  # 每百万输入 Token 的价格 (CNY)
    output_price: float  # 每百万输出 Token 的价格 (CNY)


PRICING_MODEL: dict[str, Price] = {
    "glm-4.5-air": Price(input_price=0.15, output_price=0.15),
    # 实际使用的模型；价格未核实，暂沿用 glm-4.5-air 的价目占位
    "glm-5.3-flash": Price(input_price=0.15, output_price=0.15),
}


def _fmt_latency(seconds: float) -> str:
    return f"{seconds * 1000:.2f}ms" if seconds < 1 else f"{seconds:.3f}s"


class CostTracker(LLMProvider):
    def __init__(self, next_provider: LLMProvider, model_name: str, session: Session | None) -> None:
        self.next_provider = next_provider
        self.model_name = model_name
        self.session = session

    def generate(
        self,
        messages: list[Message],
        available_tools: list[ToolDefinition] | None,
    ) -> Message:
        start_time = time.monotonic()

        try:
            resp_msg = self.next_provider.generate(messages, available_tools)
        except Exception:
            latency = time.monotonic() - start_time
            print(f"[Tracker] ❌ API 调用失败，耗时: {_fmt_latency(latency)}")
            raise

        latency = time.monotonic() - start_time

        if resp_msg.usage is not None:
            prompt_tokens = resp_msg.usage.prompt_tokens
            completion_tokens = resp_msg.usage.completion_tokens

            cost = 0.0
            price = PRICING_MODEL.get(self.model_name)
            if price is not None:
                cost = (
                    prompt_tokens * price.input_price + completion_tokens * price.output_price
                ) / 1_000_000.0

            print(
                f"[Tracker] 📊 API 调用完成 | 耗时: {_fmt_latency(latency)} | 输入: {prompt_tokens} tk"
                f" | 输出: {completion_tokens} tk | 花费: ¥{cost:.6f}"
            )

            if self.session is not None:
                self.session.record_usage(prompt_tokens, completion_tokens, cost)
                print(f"[Tracker] 💰 当前会话 ({self.session.id}) 累计花费: ¥{self.session.total_cost_cny:.6f}")
        else:
            print(f"[Tracker] ⚠️ API 调用完成，但未返回 Usage 数据 | 耗时: {_fmt_latency(latency)}")

        return resp_msg
