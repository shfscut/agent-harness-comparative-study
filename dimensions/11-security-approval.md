# 维度 11：安全与人工审批（Middleware / HITL）

> 对应课程：16｜防御纵深：利用 Middleware 实现高危命令拦截与飞书人工审批（规则按第 22 讲的最终版）
> 代码：[`tools/__init__.py`](../harness/src/tiny_claw/tools/__init__.py)、[`feishu/approval.py`](../harness/src/tiny_claw/feishu/approval.py)、[`agentops.py`](../harness/src/tiny_claw/agentops.py)

## 一句话结论

**在 Registry 执行工具之前加一层 Middleware。遇到高危操作就挂起线程，等人在飞书回复同意或拒绝；其他操作直接执行。**

## 为什么需要

本地改坏了代码可以用 git 回滚，但 Agent 能操作服务器或生产数据库后，一条 `rm -rf` 就无法挽回。安全不能指望模型自觉，也不能只靠 System Prompt 里的一句话，必须在执行前有一道代码防线。

## 为什么放在 Registry 层

所有工具调用都经过 `Registry.execute()`，拦一次就全覆盖，工具和引擎都不用改。安全策略由入口注入，不同场景可以用不同策略：最终版只有飞书入口挂了审批，本地 CLI 仍然直接执行。

## 怎么实现

```mermaid
flowchart LR
    A["工具调用"] --> B{"高危？"}
    B -->|"否"| E["执行工具"]
    B -->|"是"| C["发飞书审批<br/>线程挂起"]
    C -->|"approve ID"| E
    C -->|"reject ID"| D["返回拒绝理由<br/>is_error=True"]
```

1. **执行前检查**：任何一个 Middleware 拒绝，就不执行工具。

   ```python
   for mw in self._middlewares:
       allowed, reason = mw(call)
       if not allowed:
           return ToolResult(call.id, f"执行被系统拦截。原因: {reason}", is_error=True)
   ```

2. **判断高危**：`write_file` 和 `edit_file` 一律要审批；`bash` 用正则黑名单匹配 `rm -r`、`sudo`、`systemctl`、`kill` 等；`read_file` 直接放行。
3. **挂起等待**：`wait_for_approval()` 发出审批消息，然后阻塞在一个队列上。
4. **唤醒**：机器人先识别 `approve <id>` / `reject <id>`，把结果放进队列，不会当成普通对话。拒绝理由会返回给模型，让它换方案。

## 主要局限

- **黑名单很容易绕过**：`rm -fr`、`find -delete`、大写的 `DROP TABLE` 都匹配不到。用 bash 重定向写文件，通常也能避开写文件审批。
- **没有沙箱**：命令以当前用户的权限在宿主机上执行，工作区不是隔离边界。
- **审批没有超时，也不验证身份**：没人回复就一直挂着；能给机器人发消息、知道任务 ID 的人都能批准。

## 学习其他 Agent 时的对比问题

1. 默认是放行、询问还是拒绝？规则能否由用户配置？
2. 怎么识别危险命令：正则、解析 shell，还是模型判断？
3. 有没有沙箱，还是只靠审批？
