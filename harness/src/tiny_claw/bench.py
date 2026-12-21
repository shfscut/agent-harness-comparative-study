"""对应 cmd/bench/main.go"""

from __future__ import annotations

import os

from tiny_claw.eval.benchmark import BenchmarkRunner, TestCase


def main() -> None:
    if not os.environ.get("ZHIPU_API_KEY"):
        raise SystemExit("请先导出 ZHIPU_API_KEY 环境变量进行跑分测试")

    # 构建一套微型评测集
    testcases = [
        TestCase(
            id="test_001_edit",
            name="测试模糊替换工具的准确性",
            # 准备靶机：生成一个有错误的 json 文件
            setup_script="""echo '{"name": "tiny-claw", "version": "v1.0.0"}' > config.json""",
            # 考题：要求修改版本号
            task_prompt="当前目录下有一个 config.json。请你使用 edit_file 工具，将其中的 version 从 v1.0.0 改为 v2.0.0。不要做其他多余操作。",
            # 判卷脚本：使用 grep 检查文件是否包含 v2.0.0
            validate_script="""grep '"version": "v2.0.0"' config.json""",
        ),
        TestCase(
            id="test_002_code_gen",
            name="测试代码阅读与创建新文件的综合能力",
            # 准备靶机：生成一个简单的乘法函数（与 Go 版本一致，靶机仍是 Go 代码）
            setup_script=r"""echo 'package math\n\nfunc Multiply(a, b int) int {\n\treturn a * b\n}' > math.go""",
            # 考题：要求 Agent 根据刚才的代码，自己去写一份单元测试
            task_prompt="当前目录下有一个 math.go。请你仔细阅读它，然后在同级目录下，帮我写一个规范的单元测试文件 math_test.go，用来测试 Multiply 函数。请务必包含正常的测试用例。",
            # 判卷脚本：直接运行 go test！如果不通过则直接 0 分。
            validate_script="go mod init bench && go test -v ./...",
        ),
    ]

    # 选用国内极其廉价但能力不错的 glm-5.3-flash 跑分，省点钱。
    runner = BenchmarkRunner(os.environ.get("ZHIPU_MODEL", "glm-5.3-flash"))
    runner.run_suite(testcases)


if __name__ == "__main__":
    main()
