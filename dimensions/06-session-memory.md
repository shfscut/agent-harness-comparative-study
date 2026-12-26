# 维度 6：会话与工作记忆（Session / Working Memory）

> 对应课程：11｜会话管理：Session 隔离与 Working Memory
> 课程代码：`ch11/py-tiny-claw/src/tiny_claw/context/session.py`、`engine/loop.py`；最终版：[`context/session.py`](../harness/src/tiny_claw/context/session.py)
> 来源说明：**依据 ch10 → ch11 的 Python 代码 diff 整理，没有读到本讲正文。** 课程的设计意图待补充。

## 一句话结论

**引擎变成无状态的“CPU”：对话历史和工作区搬进 `Session`，由全局 `SessionManager` 按 ID 管理。`run(session, reporter)` 每一轮只取最近 N 条消息（工作记忆）发给模型，新产生的消息全部写回 session。多个会话共用一个引擎并发运行，互不串台。**

## 6.1 引擎去状态化

| | ch10 | ch11 |
|---|---|---|
| 引擎持有 | provider、registry、**work_dir、composer** | 只有 provider、registry、enable_thinking |
| 入口 | `run(user_prompt, reporter)` | `run(session, reporter)`，用户消息由调用方先 `session.append` |
| 对话历史 | `run` 里的局部变量，跑完就丢 | 存在 `session._history`，跨多次 `run` 保留 |
| System Prompt | 引擎初始化时绑定 work_dir | 每次 `run` 按 `session.work_dir` 现场组装 |

主循环每一轮：

```python
working_memory = session.get_working_memory(6)          # 只取最近 6 条
context_history = [system_msg, *working_memory]          # system 不存进 session，每次拼在最前面
... think_resp / action_resp → session.append(...)       # 思考、行动都写回 session
... 工具 Observation → session.append(*observations)      # 下一轮重新从 session 取窗口
```

## 6.2 Session 与 SessionManager

```python
class Session:
    id, work_dir, created_at, updated_at
    _history: list[Message]
    _lock: threading.Lock          # Go 用 RWMutex；Python 用普通互斥锁
    def append(*msgs)
    def get_working_memory(limit)  # 返回最近 limit 条的拷贝

class SessionManager:
    def get_or_create(session_id, work_dir)   # 加锁的 dict，没有就新建
GLOBAL_SESSION_MGR = SessionManager()         # 进程级单例
```

**孤儿工具结果**：窗口按条数截断时，开头可能是一条工具结果，而它对应的 `tool_call`（在上一条 assistant 消息里）已经被截掉，API 会报错。所以 `get_working_memory` 会把窗口开头的 `role=USER 且有 tool_call_id` 的消息一直剔除，直到第一条不是工具结果。

**飞书接入**：Python 版把 `chat_id` 当 SessionID，`get_or_create(chat_id, work_dir)` 后再 `run`，群聊有了连续对话能力。（Go 版本讲的 `bot.go` 没有同步改，仍是旧签名，因为 main 没引用才能编译。）

## 6.3 演示（`main.py`）

- **Session A**：先让 Agent 读 README.md 里的密钥，然后塞 6 轮“闲聊”，把第一轮的工具结果挤出 6 条的窗口，再问刚才的密钥是什么 → **想不起来**（短期记忆被刷掉）。
- **Session B**：与 A 并发，问“别人查到的密钥你能看到吗” → **看不到**（会话隔离）。

## 6.4 演进到最终版（供参考）

- 窗口从 6 → 20（第 12 讲）→ 30。
- Session 增加 token 用量和费用累计字段、`record_usage()`（第 18 讲），锁换成 `RLock`。
- 新增 `set_history()`：最终版每轮会把“截窗 + 压缩”之后的结果**写回 session**（见[维度 7](07-context-compaction.md)），历史从此变成有损的。
- 截窗后第一条可能是 assistant 消息，最终版会在发给模型的上下文前插一条占位 user 消息来满足协议要求（不写回 session）。

## 6.5 从代码里能看到的局限（对比时重点关注）

- **按条数截窗，不按 token**：一条 5 万字的工具输出和一句“好的”都算 1 条，窗口大小和真实上下文体积没有关系（第 12 讲用 Compactor 补）。
- **窗口外的内容直接遗忘**：没有摘要，也没有检索，连用户最初的任务描述都可能被挤掉。
- **只存在内存里**：进程重启，所有会话就丢了；没有落盘、恢复、列表、删除，也没有过期清理，`SessionManager` 会一直增长。
- **同一会话的并发没有保护**：锁只保护 `append` 和读窗口这两个操作。同一个群里连发两条消息，会有两个 `run` 同时读写同一个 session，消息会交错写入。
- **工作区仍然共享**：会话隔离的只是对话历史，不同 session 指向同一个 `work_dir` 时照样互相改文件。
- **孤儿处理只管开头**：只剔除窗口开头孤立的工具结果；如果窗口截在 assistant 的 tool_call 和对应结果中间的其他位置，就依赖消息顺序本来就是成对连续的。

## 学习其他 Agent 时的对比问题

1. **会话模型**：会话的边界是什么（一次进程、一个终端标签页、一个 IM 会话、一个任务）？会话 ID 怎么生成？
2. **持久化**：会话历史存在哪里（内存、JSONL 文件、数据库）？能否 `--resume` / `--continue` 恢复？
3. **上下文窗口**：发给模型的历史怎么选？按条数、按 token，还是全量？
4. **协议完整性**：截断历史时，怎么保证 tool_call 和 tool_result 成对出现？
5. **同一会话的并发**：任务运行中用户又发了消息，会排队、合并，还是开新的执行？
6. **多会话隔离**：对话历史之外，工作区、权限、费用是否也按会话隔离？
7. **分叉与回退**：能否从某条消息分叉出新会话、回退到之前的状态（rewind / checkpoint）？
8. **生命周期**：会话什么时候过期、清理？有没有上限？
