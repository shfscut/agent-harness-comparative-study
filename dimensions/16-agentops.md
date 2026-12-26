# 维度 16：服务端运行（AgentOps 运维机器人）

> 对应课程：22｜实战串讲（下）：打造 AgentOps 小助手
> 代码：[`agentops.py`](../harness/src/tiny_claw/agentops.py)、[`feishu/bot.py`](../harness/src/tiny_claw/feishu/bot.py)、[`feishu/approval.py`](../harness/src/tiny_claw/feishu/approval.py)

## 一句话结论

**把 Agent 从“我自己用的命令”变成“服务器上大家共用的飞书机器人”。零件还是原来那些，但要多解决两件事：多个群同时使用时不能互相串，危险操作必须有人点头才能执行。**

## 为什么需要

[上一讲的 CLI](15-assembly.md) 是一个人在自己电脑上用。但线上服务半夜报 502 时，问题在远端服务器上，总不能每次都先登录服务器，再敲命令启动 Agent。更方便的方式是在飞书群里说一句“Nginx 起不来了，帮我看看”，由服务器上一直运行的 Agent 去查。

运行环境变了，CLI 的两个前提也就不成立了：

| | CLI | 飞书机器人 | 带来的问题 |
|---|---|---|---|
| 谁在用 | 一个人，一次一个任务 | 多个群，可能同时发消息 | 对话、账单、消息会不会串到别的群 |
| 在哪里跑 | 自己的电脑，改坏了能回滚 | 生产服务器，操作可能无法撤销 | 不能让 Agent 什么都直接执行 |

下面分别看这两个问题怎么解决。

## 一、多个群同时用，怎么不串

第 16 讲的机器人只有一个引擎、一个会话，并且把“当前用哪个 Reporter 发消息”存在机器人自己身上。两个群同时发消息时，后来的会把前面的覆盖掉，结果 A 群的审批请求可能发到 B 群。

解决办法是分清哪些能共用、哪些必须每次单独创建：

- **共用**：模型连接、工具和安全检查。它们不保存某个群的信息，创建一份就够了。
- **每个群一份**：[Session](06-session-memory.md)，用 `chat_id` 区分，保存对话历史和账单。
- **每条消息一份**：引擎、`CostTracker` 和 Reporter。

所以机器人不再持有一个现成的引擎，而是拿到一个**创建引擎的函数**（工厂），收到消息时才现场组装：

```python
def engine_factory(session):                                         # 入口提供
    tracked = CostTracker(llm_provider, model_name, session)         # 费用记到这个群
    return AgentEngine(tracked, registry, enable_thinking=False, plan_mode=False)

def _handle_agent_run(self, chat_id, prompt):                        # 每条消息在新线程里执行
    reporter = FeishuReporter(token, chat_id)                        # 只往这个群发消息
    session  = GLOBAL_SESSION_MANAGER.get_or_create(chat_id, self.work_dir)
    engine   = self.factory(session)
    context_with_reporter(reporter)                                  # 见下文
    engine.run(prompt, session, reporter)
```

**最后还剩一个难点：审批请求该发给哪个群？** 安全检查挂在共用的 Registry 上，它只收到“要执行什么工具”，不知道是哪个群发起的。

课程的办法是把 Reporter 放进“随执行流程走的变量”里，也就是 [Tracing](13-observability.md) 用过的 `contextvars`。每条消息在自己的线程里存入自己的 Reporter，引擎并发执行工具时会把它一起复制过去。安全检查需要发消息时，用 `reporter_from_context()` 取出来的，就是发起这次请求的那个群。

我用假模型模拟两个群同时排查故障，审批请求都发回了各自的群，账单也分别累计。

## 二、哪些直接做，哪些要人批准

如果每一步都要审批，人会被烦死，Agent 也快不起来；如果都不审批，风险又太大。课程的划分标准是**会不会改变系统**：

- **只是查看**：读文件、`tail` 日志，直接执行，让它快速找到问题。
- **会改变系统**：写文件、改文件，以及 `nginx -s`、`systemctl`、`kill` 这类命令，停下来等人批准。

审批本身用的是第 16 讲的机制：执行工具的线程停住，直到有人回复 `approve <id>` 或 `reject <id>`，细节见[安全与人工审批](11-security-approval.md)。

## 三、怎么让它懂运维

引擎里没有一行关于 Nginx 的代码。运维知识都写在工作区的文件里，由[提示词组装](05-prompt-composer.md)自动加载：

- `AGENTS.md` 写一直要遵守的规则，例如“修改配置前必须先阅读”“被拒绝就说明原因并停止”。
- `SKILL.md` 写排查步骤：先看日志最后 50 行 → 再检查 `nginx.conf` → 用 `edit_file` 修改 → 最后重新加载。

换成数据库运维，只需要换这两个文件，代码不用动。

## 连起来看：一次 502 排查

课程准备了一个写错的配置（`location` 写成了 `locat`），和一份 2000 多行的日志，真正的报错只在最后两行。过程如下：

| 步骤 | Agent 做什么 | 是否审批 |
|---|---|---|
| 1 | 收到群消息，查看日志末尾，发现 `unknown directive "locat"` | 否，直接执行 |
| 2 | 读取 `nginx.conf`，找到写错的那一行 | 否，直接执行 |
| 3 | 用 `edit_file` 改成 `location` | 是，有人批准，修改生效 |
| 4 | 执行 `nginx -s reload` | 是，被拒绝 |
| 5 | 看到拒绝理由，不再执行，在群里汇报结果 | — |

第 4、5 步最能说明审批的作用：拒绝不会让任务崩溃，理由会作为工具结果交给模型，它据此收尾。人掌握决定权，Agent 负责其余的工作。

第 1 步也值得注意。`read_file` 只保留前 8000 个字符，用它读这份日志，恰好看不到最后的报错（实测）。能一步找到问题，靠的是 `SKILL.md` 里写明了“看最后 50 行”。

## 主要局限

- **审批能被绕过**：改文件的工具要审批，但用 bash 执行 `sed -i` 改同一个文件就不用；`service nginx restart` 也不会被拦（实测）。
- **不检查是谁批准的**：只核对任务 ID。实测在 B 群回复，也能批准 A 群的操作。
- **群里每句话都会启动一次任务**：没有判断是不是在叫它，闲聊也会花钱；同一个工作目录也没有加锁，两个任务可能同时修改同一个文件。

## 学习其他 Agent 时的对比问题

1. 多个用户同时使用时，哪些东西共用，哪些按会话或请求隔离？
2. 哪些操作自动执行，哪些要审批？按工具划分，还是按实际影响划分？
3. 审批人的身份和权限怎么验证？
