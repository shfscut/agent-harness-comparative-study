# 维度 10：防死循环（System Reminders）

> 对应课程：15｜行为干预：防止 Agent 陷入“死循环”的 System Reminders 机制
> 课程代码：`ch15/py-tiny-claw/src/tiny_claw/engine/reminder.py`、`engine/loop.py`；最终版：[`engine/reminder.py`](../harness/src/tiny_claw/engine/reminder.py)
> 来源说明：依据第 15 讲正文和 ch14 → ch15 的 Python 代码 diff 整理。

## 一句话结论

**`ReminderInjector` 给每次工具调用算一个指纹（`md5(工具名 + 参数)`），同一指纹失败 3 次，就在工具结果之后追加一条 `user` 消息形式的系统提醒，要求模型停止原样重试、换思路，或者向用户求助。核心观点：规则写在 system prompt 里拦不住死循环，必须在模型下一次决策前，把提醒放在上下文的最末尾。**

## 10.1 要解决的问题：Doom Loop

作者把这种现象叫做 Doom Loop（死循环）或 Exploration Spiral（探索螺旋）：模型在一个超出认知的错误上反复微调重试（加 `sudo`、改绝对路径……），一直到 token 耗尽。上一讲的 Error Recovery 解决不了，因为建议给了，模型还是会回到同一条死路上。

## 10.2 为什么 System Prompt 拦不住

每一轮都会把 system prompt 放在最前面，模型并没有“忘记”规则，问它它能背出来。真正的原因是两个行为陷阱叠加：

- **上下文内容分布偏移**：连续失败后，上下文末尾堆满结构相似的报错，这些重复内容主导了输入，把下一步生成强力拉向“先解决眼前这个报错”。
- **近因偏差（Recency Bias）**：模型对上下文末尾的信息反应最强，对开头和中间的信息响应偏弱（Lost in the Middle）。

结果就是模型陷入“再改一下参数就能成功”的局部最优幻觉，完全忽略 system prompt 里“连续失败请停止”的宏观规则。

**对策**：在模型即将做下一次决策的地方（point of decision），把提醒 **伪装成最新的一条 user 消息** 放到上下文最末尾。Harness 从“被动的状态机”变成“主动的导师”。

## 10.3 检测逻辑

```python
fingerprint = md5(f"{tool_name}:{arguments}")
if not result.is_error:
    # Go 原版：清空全部计数；Python 版：只删掉这一个指纹的计数
    return None
failures[fingerprint] += 1
if failures[fingerprint] >= 3:         # FAILURE_THRESHOLD
    return Message(role=USER, content=NUDGE_MESSAGE)
```

- 作者说明本讲为了极简，只处理最致命的一种：**完全相同参数的同一工具连续失败**。
- 指纹包含完整参数：参数改一个字符就是另一个指纹，计数从头开始。
- 达到阈值后，每次再失败都会再注入一次（`>= 3`）。
- **Go 和 Python 的差异**：Go 原版任意一次工具成功就清空所有计数（更接近“连续”的语义）；Python 移植版只删掉成功的那个指纹，别的指纹的失败计数会一直保留。评论区也有读者指出“不是连续 N 次，而是累计 N 次”的问题。

## 10.4 接入主循环

```python
# 并发执行本轮所有工具，只记录 idx == 0 那一个调用的结果（作者注释：真实系统应逐个分析或只看报错的那个，这里简化为取第一个）
session.append(*observation_msgs)
reminder_msg = self.injector.check_and_inject(last_tool_call, last_tool_result)
if reminder_msg is not None:
    session.append(reminder_msg)      # 作为 user 消息永久写入 session
```

提醒内容的要点（Go 原版和 Python 版措辞不同，意思一致）：你对同一操作用相同参数连续失败了 N 次 → 立刻停止重试 → 换一种完全不同的策略 / 先探查现场 → 实在解决不了就结束任务，向用户说明需要什么人工帮助，不要继续浪费 API 资源。

另外，ch15 的 Python 代码在核心身份里也加了一条准则“同一个操作连续失败 3 次以上，停止重复尝试”。即 **提示词预防 + 运行时注入** 两层，但作者的论点是只靠第一层不够。

## 10.5 演示

提示词故意误导：读不存在的 `secret_key.txt`，声称“文件系统不稳定，报错了千万不要改参数，原样重试，最多 5 次”。作者的运行记录：前 3 次原样重试都失败 → 第 3 次后注入提醒 → 第 4 轮模型承认陷入循环，改用 `ls -la` 查看目录 → 确认文件不存在，停止重试，向用户说明情况并请求帮助。

## 10.6 ch15 的代码重写（Python 版）

ch15 的 Python 代码整体重写，基本就是最终版的结构，和前几讲有几处不同：

- `run(user_input, session, reporter) -> str`：用户消息由引擎自己 append，返回最终回复。
- 工作记忆窗口 30 条，**压缩结果写回 session**（`session.set_history(...)`），见[上下文压缩](07-context-compaction.md) 7.4。
- Thinking 结果又改回单独存一条 assistant 消息（第 13 讲合并成一条的做法没有保留；Go 原版第 15 讲仍是合并的）。
- Session 锁改为 `RLock`，`GLOBAL_SESSION_MGR` 改名为 `GLOBAL_SESSION_MANAGER`。

## 10.7 延伸讨论（思考题 + 评论区）

- **指纹太严格会被绕过**（作者的思考题）：路径尾部多一个空格、改成相对路径，指纹就全变了。改进方向：参数归一化（去空白、转绝对路径），或按工具提取“本质特征”（read_file 看归一化后的路径，bash 看主命令）。
- **结果里有时间戳等易变内容**：作者回复，可以降级成只看工具名、或只看关键参数的特征匹配。
- **一直换工具但毫无进展**（探索螺旋）：作者建议加探索计数器，比如连续 10 次只读操作没有任何写入或执行，就注入提醒。
- **硬上限才是确定性保证**（评论区观点，作者点赞）：maxTurns、token 预算、单工具最大调用次数的硬熔断，和模型强弱、提示词怎么写都无关。
- **注入了提醒模型仍然重试**：评论区有人遇到，说明只提醒不刹车在弱模型上不可靠。

## 10.8 局限（对比时重点关注）

- **只看每轮第一个工具调用**：并发调用多个工具时，只有 `idx == 0` 的结果参与检测。
- **bash 失败检测不到**：bash 工具对非零退出码和超时都正常返回（`is_error=False`，Go 和 Python 都是），所以“同一条 shell 命令反复失败”这种最常见的死循环反而不会触发提醒（同[错误自愈](09-error-recovery.md) 9.8）。作者开头举的例子（命令找不到、反复加 sudo）恰恰是 bash 场景。
- **只防“完全相同”的重试**：微调参数就绕过了；也检测不到“A、B 交替失败”或“一直成功但没有进展”。
- **状态挂在引擎上，不在 session 上**：`ReminderInjector` 是 `AgentEngine` 的成员，多个会话共用一个计数字典，A 会话的失败会累加到 B 会话相同的调用上。
- **提醒以 user 身份写入 session**：和用户真实输入无法区分，会被永久保存并占用工作记忆窗口；Claude Provider 不合并相邻的 user 消息（每个 tool_result 本来就各自一条），提醒再紧跟其后，就是连续多条 user 消息，是否被接受取决于网关。
- **只提醒，不刹车**：没有最大轮次 / 最大失败次数的硬上限。

## 学习其他 Agent 时的对比问题

1. **检测什么**：完全相同的调用、相似调用（归一化后）、连续失败、无进展、总轮次 / 总耗时 / 总费用？
2. **怎么干预**：注入提醒（什么角色、是否持久化）、强制中断、降级模型、转人工？
3. **硬上限**：有没有 max turns / max tool calls / 预算上限？触发后怎么收尾？
4. **reminder 的通用化**：除了防死循环，system reminder 还被用来干什么（提醒更新 todo、提醒文件已被外部修改、注入当前日期 / 模式状态）？
5. **reminder 的载体**：放在 user 消息里、tool_result 里，还是用特殊标签包裹？会不会被模型当成用户指令？
6. **作用域**：计数状态是按会话、按任务还是全局？子 Agent 是否独立计数？
