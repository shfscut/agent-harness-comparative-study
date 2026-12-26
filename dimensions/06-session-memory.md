# 维度 6：会话与工作记忆（Session / Working Memory）

> 对应课程：11｜会话管理：Session 隔离与 Working Memory
> 代码：[`context/session.py`](../harness/src/tiny_claw/context/session.py)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)
> 来源：仅依据 Python 代码整理，没有读到本讲正文，课程的设计意图待补充。

## 一句话结论

**对话历史从引擎移到 `Session`，按 ID 隔离；每一轮只取最近 30 条消息（工作记忆）发给模型。**

## 为什么需要

- 历史原本是 `run` 里的局部变量，跑完就丢，用户没法接着上一句聊。
- 多个用户同时使用时，各自的历史不能混在一起。
- 历史越来越长，不能每次全部发给模型。

## 怎么实现

```mermaid
flowchart LR
    M["SessionManager<br/>按 ID 查找或新建"] --> S["Session<br/>历史 + 工作区"]
    S -->|"最近 30 条"| E["AgentEngine"]
    E -->|"追加新消息"| S
```

1. **按 ID 取会话**：`GLOBAL_SESSION_MANAGER.get_or_create(id, work_dir)`。飞书用 `chat_id` 当 ID，每个群各有一份历史。
2. **截取窗口**：每轮调用 `get_working_memory(30)`。System Prompt 不存进 Session，每次拼在最前面。
3. **剔除孤儿工具结果**：截断后，窗口开头可能是一条工具结果，而对应的工具调用已被截掉，模型 API 会报错，所以要去掉。

   ```python
   window = history[-limit:]
   while window 开头是工具结果:
       去掉这一条
   ```

4. **写回历史**：最终版把截取并[压缩](07-context-compaction.md)后的结果写回 Session，所以窗口外的消息会**永久丢失**。

## 主要局限

- **按条数截断**：没有摘要也没有检索，长任务里连用户最初的要求都可能被挤掉。
- **只在内存里**：进程重启就清空。CLI 的 `-session` 参数虽然写着“支持断点续传”，实际不能跨进程恢复。
- **只隔离历史**：不同会话仍可能共用工作区；同一会话同时跑两个任务，消息也会交错。

## 学习其他 Agent 时的对比问题

1. 会话存在哪里？重启后能否恢复？
2. 发给模型的历史怎么选：按条数、按 Token，还是全量？
3. 任务运行中用户又发消息，是排队、合并还是并发执行？
