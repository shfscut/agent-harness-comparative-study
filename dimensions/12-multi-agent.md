# 维度 12：多智能体（Subagent 任务委派）

> 对应课程：17｜任务委派：引入 Subagent 隔离复杂探索任务的上下文瓶颈
> 课程代码：`ch17/py-tiny-claw/src/tiny_claw/tools/subagent.py`、`engine/loop.py`、`main.py`；最终版：[`tools/subagent.py`](../harness/src/tiny_claw/tools/subagent.py)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)（`run_sub`）
> 来源说明：依据第 17 讲正文和 ch16 → ch17 的 Python 代码 diff 整理。

## 一句话结论

**多智能体的本质是上下文隔离。子智能体就是 Registry 里一个普通工具 `spawn_subagent`：执行时在一份全新的上下文里跑一个受限的 ReAct 子循环（只读工具、最多 10 轮、不走 Thinking），主 Agent 阻塞等待，最后只拿回一段文字总结，作为工具结果。探索过程中的试错和大量文件内容都留在子循环里，不会污染主 Agent 的上下文。**

## 12.1 要解决的问题：探索把主上下文弄脏

“读完 5 万行代码，理解权限逻辑，再翻译成 Go”这类任务，主 Agent 要用 read_file / grep 翻成百上千个文件。上下文会被尝试、报错、无关代码塞满，等真正开始写代码时，已经忘了最初的要求。Compactor（[维度 7](07-context-compaction.md)）只能删减，不能让上下文变干净。

作者的解法是学企业管理：**委派（Delegation）**。

- **主 Agent（架构师）**：保持上下文干净，维护目标和 PLAN.md / TODO.md（[维度 8](08-persistent-memory-plan.md)）。遇到脏活，派出探路者。
- **子 Agent（探路者）**：拿一份全新的 `context_history` 去探索。看了多少文件、触发几次压缩、出了多少错，都不影响主 Agent。最后把内容浓缩成几百字的总结交回。

## 12.2 设计观点：Subagent 就是一个普通工具

作者明确反对 AutoGen 那种把多 Agent 包装成对话图（Chat Graph）的做法。按 OpenClaw / pi 的极简哲学，**子智能体只是 Registry 里注册的一个工具**：执行时跑一个子循环，阻塞等它结束，把输出作为 ToolResult 返回。用作者的话说就是“主调，子做，子总结，主继续”。

## 12.3 SubagentTool（`tools/subagent.py`）

```python
class AgentRunner(Protocol):                 # 引擎对外只暴露这一个能力
    def run_sub(self, task_prompt, read_only_registry, reporter) -> str: ...

class SubagentTool(BaseTool):
    name = "spawn_subagent"                  # 参数只有 task_prompt
    def __init__(self, runner, read_only_registry, reporter): ...

    def execute(self, args):
        task_prompt = json.loads(args)["task_prompt"]
        try:
            summary = self.runner.run_sub(task_prompt, self.read_only_registry, self.reporter)
        except Exception as e:
            return f"子智能体执行失败: {e}"       # 作为正常输出返回，不是 is_error
        return f"【子智能体探索报告】:\n{summary}"
```

- **打破循环依赖**：tools 包要调用引擎，engine 包又 import tools。Go 用 `AgentRunner` 接口，Python 用 `typing.Protocol`，tools 包不需要 import engine。
- **构造时注入**：引擎（runner）、只读注册表、reporter。
- 工具描述引导模型使用：“当你需要阅读大量代码、跨文件查找逻辑时请调用此工具”。

## 12.4 子循环 `run_sub()`（`engine/loop.py`）

```python
MAX_SUB_TURNS = 10
SUBAGENT_SYSTEM_PROMPT = "你是探路者……必须、且只能依靠工具找答案，绝不允许猜；没找到就继续搜；找到确切线索后停止调用工具，输出纯文本汇报"

context_history = [system(探路者提示词), user(task_prompt)]   # 全新上下文，不经过 Session
while True:
    超过 10 轮 → raise（被 SubagentTool 捕获，变成“执行失败”文本）
    resp = provider.generate(compactor.compact(context_history), 只读工具)   # 不走 Thinking
    if 没有 tool_calls: return resp.content                     # 退出条件：不再调用工具，就是汇报完了
    并发执行工具（只读注册表）+ Recovery 报错提示；reporter 显示时工具名加 "[Subagent]" 前缀
```

| | 主循环 `run()` | 子循环 `run_sub()` |
|---|---|---|
| 上下文 | Session，持久保存 | 局部变量，跑完就丢 |
| System Prompt | Composer 组装（AGENTS.md / Skills / Plan Mode） | 写死的探路者提示词 |
| 工具 | 全功能 + spawn_subagent | 只读注册表（read_file + bash） |
| Thinking 阶段 | 可选 | 强制关闭，追求速度 |
| 轮数上限 | 无 | 10 轮 |
| Reminder（[维度 10](10-system-reminders.md)） | 有 | **没有** |
| Recovery / Compactor | 有 | 有，复用同一个实例 |

作者特别提到，子智能体“极其容易偷懒”（不调工具直接编答案），所以提示词里要严厉要求必须用工具找证据。

## 12.5 装配：两套注册表（`main.py`）

```python
read_only_registry = Registry(): read_file + bash            # 给子智能体，限制“爆炸半径”
main_registry      = Registry(): read + write + bash + edit  # 给主智能体
engine = AgentEngine(llm_provider, main_registry, ...)
main_registry.register(SubagentTool(engine, read_only_registry, reporter))   # 先建引擎，再注册这个工具
```

- 只读注册表里没有 `spawn_subagent`，子智能体不能再派子智能体，不会无限嵌套。
- 本讲入口回到终端：飞书服务端和第 16 讲的审批 Middleware 都没接上。

## 12.6 演示

`workspace/` 里有干扰文件 `fake1.go`、`fake2.go`，真密码放在 `legacy/v1/auth/config.txt`。提示词要求主 Agent 必须派子智能体去找，拿到汇报后再亲自用 write_file 写进 `answer.txt`。

作者的运行记录：主 Agent 调用 `spawn_subagent`，自己写好了 5 步探索指令 → 子智能体 `find . -name config.txt` → `read_file` → 汇报 → 主 Agent 执行 write_file。主 Agent 的上下文里只多了“一次工具调用 + 一份报告”。

## 12.7 延伸讨论

**作者介绍的前沿形态**（本讲只实现了最简单的“委派并等待结果”模型）：

- **黑板架构 + 共享任务列表**：主 Agent 把拆好的任务写进共享任务板，不同专长的子智能体各自认领。作者在评论区补充：黑板架构源自 20 世纪 70 年代的分布式 AI 研究。
- **点对点协商**：子智能体之间直接互相请求（前端找后端补接口），请求方挂起等事件唤醒，需要更强的协程调度。
- **多模型投票**：用多个不同模型驱动的 Reviewer 子智能体先各自 Review，再互相审查，取多数意见，减少幻觉。
- 文中以 Claude Code 的 Agent Teams（实验阶段）作为这一类形态的例子。

**思考题：模型一次发出 3 个 `spawn_subagent`，能并行吗？**
能并行，但主 Agent 还是要等全部结束。主循环用线程池并发执行同一轮的所有工具（[维度 3](03-tools.md) 第 8 讲），3 个 `run_sub` 会同时跑，各自的上下文是局部变量，互不干扰。但这一轮要等所有工具都结束，所以主 Agent 不能“趁机干别的”。评论区的方案：`spawn_subagent` 立即返回 job_id，再用 `check_subagent(job_id)` 之类的工具取结果，变成异步任务模型。

**评论区其他补充**：按任务难度给子智能体选不同的模型（作者认可，说很多前沿 harness 都这么做）；多 Agent 的部署和编排目前没有最佳实践，多数仍沿用 MQ / 微服务 / 事件驱动那一套。

## 12.8 最终版

- `run_sub` 和 `SubagentTool` 的逻辑与 ch17 基本相同。工具并发改为 `_run_tools_concurrently`，会复制 `contextvars`，让 Tracing 的 span（第 19 讲）能挂到父 span 下。
- **最终版的 CLI（第 21 讲）和 AgentOps（第 22 讲）入口都没有注册 `spawn_subagent`**，这个能力只在第 17 讲的演示里用到。

## 12.9 局限（对比时重点关注）

- **“只读”不是真的只读**：子智能体有 `bash`，`rm`、`echo > file` 都能执行。只读只是约定，没有 Middleware 拦截（本讲 main 也没挂第 16 讲的审批）。
- **超过 10 轮，前面的工作全丢**：抛异常后只返回“执行失败”，已经查到的线索都没了。而且这条失败信息**不是 is_error**，主 Agent 的 Recovery 和 Reminder 都感知不到。
- **只有轮数上限，没有防死循环**：子循环没接 ReminderInjector，同一个错误会一直重试到 10 轮用完。
- **汇报长度不受控制**：提示词要求“精炼”，代码里没有限制。子智能体把整段文件贴回来，照样污染主 Agent 的上下文。
- **只能同步阻塞**：没有后台运行、取消、进度查询；并行时终端输出交错，前缀都是 `[Subagent]`，分不清是哪一个。
- **reporter 在构造时就固定了**：接到飞书多群场景，会有和第 16 讲 `bot.reporter` 一样的串台问题。
- **只有一种子智能体**：同一个模型、同一套提示词和工具，不能按任务类型选择不同角色或模型。
- **主 Agent 什么时候委派全靠模型判断**：演示里是提示词明确要求“务必派出子智能体”，没有任何自动触发机制。

## 学习其他 Agent 时的对比问题

1. **形态**：子智能体是一个工具（委派并等待结果）、独立进程，还是团队协作（共享任务板、点对点通信）？
2. **上下文**：子智能体从空白上下文开始，还是继承父 Agent 的部分上下文（system prompt、项目规则、最近消息）？父 Agent 怎么把背景信息传下去？
3. **角色定义**：有没有多种预定义的子智能体（探索 / 规划 / 审查），能否由用户自定义（提示词、工具集、模型）？
4. **权限**：子智能体的工具集怎么限制？是真正的权限控制（沙箱、只读模式），还是只靠少给工具？
5. **结果回传**：返回的是自由文本、结构化结果，还是文件？有没有长度限制或格式要求？
6. **失败处理**：超过轮数或预算时，部分结果能否保留？失败怎么告诉父 Agent？
7. **并发与异步**：能否并行派出多个子智能体？能否后台运行，父 Agent 继续工作，之后再取结果？能否取消？
8. **嵌套**：子智能体能否再派子智能体？有没有深度限制？
9. **可观测与成本**：用户能否看到子智能体在做什么？token 和费用是单独统计还是并入父 Agent？
10. **触发**：什么时候委派由模型自己判断，还是有规则或用户命令触发？
