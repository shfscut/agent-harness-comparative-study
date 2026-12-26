# 维度 10：防死循环（System Reminders）

> 对应课程：15｜行为干预：防止 Agent 陷入“死循环”的 System Reminders 机制
> 代码：[`engine/reminder.py`](../harness/src/tiny_claw/engine/reminder.py)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)

## 一句话结论

**同一个工具用相同参数失败 3 次，就在上下文末尾追加一条提醒，要求模型停止重试、换思路或向用户求助。**

## 为什么需要

模型会在同一个错误上反复重试，直到 Token 耗尽。[错误自愈](09-error-recovery.md)每次只看单次报错，给了建议，模型仍可能走回老路。

## 为什么放在上下文末尾，而不是 System Prompt

模型并没有忘记 System Prompt 里的规则，但有两个因素让它不起作用：

- **重复报错主导了上下文**：末尾堆满相似的报错，把模型拉向“再试一次”。
- **近因偏差**：模型对末尾的内容反应最强，对开头和中间较弱。

所以提醒要在模型**下一次决策之前**，放在离决策最近的位置。

## 怎么实现

```python
fingerprint = md5(f"{tool_name}:{arguments}")
if not result.is_error:
    failures.pop(fingerprint, None)          # 成功就清掉这个调用的计数
    return None
failures[fingerprint] += 1
if failures[fingerprint] >= 3:               # FAILURE_THRESHOLD
    return Message(role=USER, content=提醒)
```

1. **算指纹**：工具名和参数完全相同，才算同一个操作。
2. **计数**：Python 版是累计失败次数，中间其他工具成功不会清零。
3. **注入**：引擎把提醒作为一条 `user` 消息写入 Session，排在工具结果之后。

## 主要局限

- **最常见的死循环检测不到**：bash 命令失败时 `is_error=False`，不会计数。
- **容易绕过**：参数改一个字符就是新指纹；一轮有多个调用时，也只检查第一个。
- **只提醒，不刹车**：模型不听就继续跑，没有最大轮数或预算这样的硬上限。

## 学习其他 Agent 时的对比问题

1. 检测什么：完全相同的调用、相似调用，还是“没有进展”？
2. 有没有硬上限？触发后怎么收尾？
3. 提醒用什么形式注入？模型能否把它和用户的真实输入区分开？
