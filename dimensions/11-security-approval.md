# 维度 11：安全与人工审批（Middleware / HITL）

> 对应课程：16｜防御纵深：利用 Middleware 实现高危命令拦截与飞书人工审批
> 课程代码：`ch16/py-tiny-claw/src/tiny_claw/tools/__init__.py`、`feishu/approval.py`、`feishu/bot.py`、`main.py`；最终版：[`tools/__init__.py`](../harness/src/tiny_claw/tools/__init__.py)、[`feishu/approval.py`](../harness/src/tiny_claw/feishu/approval.py)
> 来源说明：依据第 16 讲正文和 ch15 → ch16 的 Python 代码 diff 整理。

## 一句话结论

**在 `Registry.execute` 里加一层 Middleware 链：每次真正执行工具前，依次调用所有 Middleware，任何一个拒绝就直接返回 `is_error=True` 的“执行被系统拦截，原因：…”。安全 Middleware 用正则黑名单识别高危 bash 命令，命中后把当前执行线程挂起，往飞书发审批请求，等人回复 `approve <id>` / `reject <id>` 才继续。默认仍是 YOLO，只有命中黑名单才需要人审批。**

## 11.1 要解决的问题

本地开发用 YOLO 没问题，改坏了 `git checkout` 就能回滚。但 Agent 一旦接入飞书群、能操作远端服务器或生产数据库，一条 `rm -rf /var/log/*` 就是不可逆的事故。作者的立场：**安全不能依赖模型的“理智”，也不能指望 system prompt 里写一句“别删库”**，必须在执行节点设一道物理防线。上一讲的 Reminder 也防不住，因为它只在失败之后才干预。

## 11.2 为什么是 Middleware

最糟的做法是去改 `bash`、`edit_file` 的内部代码，到处写 `if command == "rm"`，污染工具逻辑，破坏第 05 讲 Registry 的低耦合设计。Middleware / Hook 模式：

1. **统一拦截点**：Registry 收到 ToolCall 之后、真正调 `tool.execute()` 之前。
2. **审批通道**：命中高危规则时，Middleware 阻塞当前执行协程 / 线程。
3. **人工介入**：通过第 09 讲的 Reporter 通道往飞书发审批消息。
4. **放行或阻断**：人回复后，Webhook 回调通过 channel（Python 用 queue）唤醒挂起的执行；同意就执行，拒绝就把理由作为错误回给模型。

作者的形容：模型急切的“行动冲动”被锁在了 channel 里，它甚至不知道自己被挂起了，只觉得这次工具调用慢了一点。

## 11.3 和 YOLO 矛盾吗：按环境做折中

作者认为不矛盾，驾驭工程就是按物理环境动态平衡安全和效率：

| 场景 | 推荐方案 |
|---|---|
| 本地单机开发（CLI） | **沙箱 + YOLO**：把 Agent 跑在 Docker / 轻量沙箱 / MicroVM 里，环境隔离、可随时重置，里面 `rm -rf /` 也无所谓。频繁弹审批会打断开发者心流。（课程没有实现沙箱） |
| 云端自动化运维（AgentOps） | **细粒度权限 + 人工审批**：操作后果真实且不可逆，沙箱不够。用 Middleware 模拟 `allow / ask / deny` 三态：白名单（如 `git status`）直接放行；敏感操作（如 `git push`）挂起等审批（飞书或 TUI 选项）；黑名单直接拦截报错 |

两种场景底层依赖的都是 Middleware 这个支点。本讲只实现了“黑名单 → ask”这一种。

## 11.4 Middleware 机制（工具层）

```python
MiddlewareFunc = Callable[[ToolCall], tuple[bool, str]]   # (是否放行, 拦截理由)

registry.use(mw)                      # 按注册顺序执行

def execute(call):
    tool = lookup(call.name)          # 1. 路由
    for mw in middlewares:            # 2. 全部放行才继续
        allowed, reason = mw(call)
        if not allowed:
            return ToolResult(output=f"执行被系统拦截。原因: {reason}", is_error=True)
    return tool.execute(call.arguments)   # 3. 真正执行
```

- 拦截结果用 **is_error=True** 返回，让模型必须读拒绝理由并调整（会经过第 14 讲 Recovery 和第 15 讲 Reminder）。
- Middleware 只能“放行 / 拒绝”，不能改写参数。
- 工具本身和引擎主循环都不用改；安全策略在 `main.py` 里组装、注入。

## 11.5 高危识别（ch16 版本）

```python
_DANGEROUS_BASH_PATTERNS = [r"rm\s+-r", r"sudo\s+", r"drop\s+", r">.*\.go"]
# 只检查 bash；write_file / edit_file 进入了检查范围，但还没有规则（直接放行）
```

正则直接匹配工具参数的 **原始 JSON 字符串**。作者在思考题里承认，把黑名单写死在源码里“显然不及格”（加一条 `kubectl delete` 就要改代码、重新编译、重启），应改成外部配置文件 + 热加载，参考 Claude Code 的 allow / ask / deny 三态。

## 11.6 审批流程（飞书 HITL）

```
模型调用 bash "rm -rf *"
  └─ security_middleware 命中黑名单
       └─ ApprovalManager.wait_for_approval(task_id=call.id, ...)
            ├─ 通过 bot.reporter 往飞书发审批消息（工具、参数、任务 ID、回复格式）
            └─ 阻塞等待（Go: 容量 1 的 channel；Python: queue.Queue(maxsize=1)）
飞书用户回复 "approve call_xxx"
  └─ FeishuBot.handle_event 先拦截审批口令 → resolve_approval(task_id, True, ...)
       └─ 往 channel / queue 放入结果 → 执行被唤醒 → 放行
回复 "reject call_xxx" → 返回 (False, "人类管理员认为该操作存在极高风险…") → 模型收到拒绝理由
```

- 任务 ID 直接用模型生成的 `tool_call_id`。
- `ApprovalManager` 是全局单例，在 Middleware 和飞书 Webhook 之间共享状态。
- 审批口令在进入 Agent 之前被拦截，不会作为对话内容进 session。
- Bot 结构变化：从“每条消息临时建 session”改为 **一个 Bot 绑定一个 session**；Bot 记住当前这一轮的 FeishuReporter，供 Middleware 发审批消息（Middleware 签名里没有 reporter，只能这样传）。
- 没有 reporter 时退回到终端打印（兼容本地 CLI）。
- Python 版 `main.py` 用 `ThreadingHTTPServer` 起 `:48080/webhook/event`，处理 `url_verification` 和消息事件，省略了签名校验（Go 版用官方 SDK）。

**演示**：在飞书里强行要求 Agent 执行 `rm -rf *` 清理当前目录 → 被拦截，飞书收到审批请求，服务端日志显示线程挂起 → 回复 `approve call_...` → 唤醒并执行。

## 11.7 评论区的补充（作者回复）

- **没人审批会怎样**：没有超时控制时，用户失联或消息丢失会导致协程永久泄漏；生产环境要加超时（超时视为拒绝）。
- **取消能力**：用户既不批也不拒、转而聊别的，可以给每个 session 维护一个 cancel 函数，收到新的非审批消息时取消挂起的那次运行。
- **多实例部署**：全局单例只在单进程内有效；多实例需要把审批状态放到外部存储 / 消息队列。
- **抽象层级**：`is_dangerous_command` 放在 `feishu/` 下抽象层级偏低，支持多个 IM 时应剥离成和渠道无关的独立模块。

## 11.8 最终版（第 22 讲调整）

- `read_file` 白名单直接放行。
- **`write_file` / `edit_file` 一律视为高危**，都要审批（AgentOps 场景：生产服务器上不允许擅自改文件）。
- bash 黑名单增加 `nginx -s`、`systemctl`、`kill`。
- Registry 的执行过程包进 Tracing span（第 19 讲），拦截时记录 `intercepted` 和 `reject_reason`。

## 11.9 局限（对比时重点关注）

- **黑名单很容易绕过**：大小写（`DROP TABLE` 匹配不到 `drop\s+`）、`rm -f -r`、`find -delete`、`python -c "shutil.rmtree(...)"`、写脚本再执行……正则对 shell 语义无能为力。默认 YOLO + 黑名单，本质是“已知危险才拦”。
- **没有沙箱 / 路径限制**：命令仍在宿主机上以当前用户执行，`work_dir` 只是 cwd，不是隔离边界（作者明确说沙箱不在课程范围内）。
- **审批无超时**：等待没有超时，没人回复就永远挂着（评论区已指出）。
- **审批人不鉴权**：群里任何人回复 `approve <id>` 都能放行；任务 ID 在审批消息里明文展示。
- **reporter 是 Bot 上的共享字段**：两个请求并发跑时，后来的会覆盖前面的，审批消息可能发错地方。
- **一个 Bot 一个 session**：所有聊天共享同一段对话历史，相比第 11 讲按 chat_id 隔离是倒退（作者注释为“假设一个 bot 一个 session”）。
- **并发调用时的阻塞**：同一轮多个高危调用会各自发审批、各自阻塞；一个不批，整轮都卡住。
- **审批只有“是 / 否”**：不能“批准并修改参数”，也不能“本会话内同类操作都允许”。

## 学习其他 Agent 时的对比问题

1. **默认策略**：默认放行（YOLO）、默认询问，还是按模式切换（只读 / 自动编辑 / 全自动）？
2. **规则粒度**：按工具名、按命令前缀、按路径、按参数模式？规则写在哪（配置文件、用户 / 项目 / 组织级）、是否 allow / deny / ask 三态、能否热加载？
3. **识别方式**：正则黑名单、shell 解析（拆分 `&&`、管道、子命令），还是让一个模型做安全分类？
4. **隔离**：有没有沙箱（文件系统、网络限制），还是只靠审批？
5. **审批交互**：在哪审批（终端、IDE、IM、Web）？有没有超时、取消、“本次会话总是允许”、批准时修改参数？
6. **拒绝后怎么办**：拒绝理由是否回传给模型？模型怎么继续（换方案 / 停止 / 询问用户）？
7. **挂载点**：拦截做在 Registry / 工具层、引擎层，还是用 hooks 让用户自己写脚本（PreToolUse 之类）？Middleware / hook 能不能改写参数？
8. **审计**：被拦截和被批准的操作是否有记录可查？
