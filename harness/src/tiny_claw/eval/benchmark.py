"""对应 internal/eval/benchmark.go"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass

from tiny_claw.context.session import Session
from tiny_claw.engine.loop import AgentEngine
from tiny_claw.observability.tracker import CostTracker
from tiny_claw.provider.openai_provider import ZhipuOpenAIProvider
from tiny_claw.tools import Registry
from tiny_claw.tools.bash import BashTool
from tiny_claw.tools.edit_file import EditFileTool
from tiny_claw.tools.read_file import ReadFileTool
from tiny_claw.tools.write_file import WriteFileTool


@dataclass
class TestCase:
    """定义了一个需要 Agent 去完成并验证的独立任务"""

    __test__ = False  # 防止被 pytest 误当成测试类收集

    id: str  # 用例唯一标识
    name: str  # 用例名称
    task_prompt: str  # 发送给 Agent 的任务指令
    validate_script: str  # 【核心】Agent 运行结束后执行的 bash 校验脚本。exit 0 视为成功，其他视为失败
    setup_script: str = ""  # 【可选】在 Agent 运行前执行的 bash 脚本 (用于初始化靶机代码)
    max_turns: int = 0  # 允许 Agent 尝试的最大轮数 (超时算失败)；与 Go 一致，目前仅作占位


@dataclass
class TestResult:
    """存放单次跑分结果"""

    __test__ = False

    test_case_id: str
    passed: bool
    total_cost_cny: float = 0.0
    duration_ms: int = 0
    error_msg: str = ""


class BenchmarkRunner:
    def __init__(self, model: str) -> None:
        self.model_name = model

    def run_suite(self, testcases: list[TestCase]) -> list[TestResult]:
        """执行一组评测集，并打印跑分报告"""
        print("==================================================")
        print(f"🚀 启动自动化 Harness Benchmark 评估... | 模型: {self.model_name}")
        print("==================================================")

        results: list[TestResult] = []
        passed_count = 0
        total_cost = 0.0

        for tc in testcases:
            print(f"\n>>> ⏳ 正在执行用例 [{tc.id}]: {tc.name}")

            res = self._run_single_test(tc)
            results.append(res)

            if res.passed:
                passed_count += 1
                print(
                    f">>> ✅ 用例 [{tc.id}] 测试通过! | 耗时: {res.duration_ms}ms | 花费: ¥{res.total_cost_cny:.6f}"
                )
            else:
                print(f">>> ❌ 用例 [{tc.id}] 测试失败! | 错误: {res.error_msg}")
            total_cost += res.total_cost_cny

        # 打印终极报表
        print("\n================ 🏆 跑分终极报告 ================")
        rate = passed_count / len(testcases) * 100 if testcases else 0.0
        print(f"总用例数: {len(testcases)} | 成功数: {passed_count} | 成功率: {rate:.2f}%")
        print(f"总消耗成本: ¥{total_cost:.6f}")
        print("==================================================")

        return results

    def _build_engine(self, session: Session, work_dir: str) -> AgentEngine:
        """组装具备打点能力 (Tracker) 的引擎"""
        real_provider = ZhipuOpenAIProvider(self.model_name)  # 使用真实的 GLM API
        tracked_provider = CostTracker(real_provider, self.model_name, session)

        registry = Registry()
        registry.register(ReadFileTool(work_dir))
        registry.register(WriteFileTool(work_dir))
        registry.register(BashTool(work_dir))
        registry.register(EditFileTool(work_dir))

        return AgentEngine(tracked_provider, registry, enable_thinking=False, plan_mode=False)

    def _run_single_test(self, tc: TestCase) -> TestResult:
        start_time = time.monotonic()

        # 1. 为每个用例创建一个绝对干净的沙箱目录 (物理隔离)
        work_dir = os.path.join(os.getcwd(), "workspace", f"{tc.id}_{int(time.time())}")
        os.makedirs(work_dir, exist_ok=True)

        # 2. (可选) 执行 Setup 脚本准备靶机代码
        if tc.setup_script:
            proc = subprocess.run(["bash", "-c", tc.setup_script], cwd=work_dir, capture_output=True)
            if proc.returncode != 0:
                return TestResult(test_case_id=tc.id, passed=False, error_msg="靶机 Setup 失败")

        # 3. 组装引擎；为本次跑分单独建一个 Session 记账
        session = Session(tc.id, work_dir)
        try:
            engine = self._build_engine(session, work_dir)
            # 4. 让 Agent 开始干活。传入 None 作为 reporter 屏蔽普通日志，防止刷屏
            engine.run(tc.task_prompt, session, None)
        except Exception as e:  # noqa: BLE001
            return TestResult(test_case_id=tc.id, passed=False, error_msg=f"Agent 崩溃: {e}")

        # 5. 【核心断言】Agent 跑完了，我们来验收成果！
        ok, out = run_validate_script(tc.validate_script, work_dir)
        duration = int((time.monotonic() - start_time) * 1000)

        if not ok:
            return TestResult(
                test_case_id=tc.id,
                passed=False,
                total_cost_cny=session.total_cost_cny,
                duration_ms=duration,
                error_msg=f"验证脚本执行失败: {out}",
            )

        return TestResult(
            test_case_id=tc.id,
            passed=True,
            total_cost_cny=session.total_cost_cny,
            duration_ms=duration,
        )


def run_validate_script(script: str, work_dir: str) -> tuple[bool, str]:
    """在沙箱目录里执行判卷脚本，返回 (是否 exit 0, 合并后的 stdout+stderr)。对应 Go 的 CombinedOutput。"""
    proc = subprocess.run(
        ["bash", "-c", script], cwd=work_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    return proc.returncode == 0, proc.stdout
